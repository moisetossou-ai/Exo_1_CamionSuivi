from __future__ import annotations

"""main.py

API FastAPI et Tour de Contrôle Logistique en temps réel.
Écoute Eventstream / AMQP Fabric, diffusion WebSocket, arbitrage multi-agents HITL,
gouvernance RBAC d'entreprise et synthèse vocale locale Piper TTS (0 token).
"""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
import io
import json
import logging
import os
import wave
from urllib.parse import unquote

from azure.eventhub.aio import EventHubConsumerClient
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends, Security, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt
from jwt import PyJWKClient
from pydantic import BaseModel

from agent_graph import logistics_agent_graph
from fabric_kql_service import auditer_decision_agent
from state_store import (
    delete_rbac_assignment,
    get_all_rbac_assignments,
    get_last_100_resolutions,
    get_partition_checkpoint,
    get_pending_hitl_dossiers,
    init_state_store,
    resolve_hitl_dossier,
    save_hitl_dossier,
    save_partition_checkpoint,
    save_rbac_assignment,
    get_token_usage_history,
)

logger = logging.getLogger("ControlTower-API")
load_dotenv(override=True)

# -----------------------------------------------------------------------------
# Sécurité OAuth2 & Validation Cryptographique JWKS (Microsoft Entra ID)
# -----------------------------------------------------------------------------
security = HTTPBearer(auto_error=False)

TENANT_ID = os.getenv("AZURE_TENANT_ID", "0ae64439-b7eb-4d9b-97bd-fa2e2ae661a5")
CLIENT_ID = os.getenv("AZURE_CLIENT_ID", "11a42419-6bd0-4c38-94de-babffa256981")

JWKS_URL = f"https://login.microsoftonline.com/{TENANT_ID}/discovery/v2.0/keys"
jwks_client = PyJWKClient(JWKS_URL)

def verify_azure_token(credentials: HTTPAuthorizationCredentials | None = Security(security)):
    """
    Validation stricte de production (Zero-Trust). Aucun fallback autorisé.
    1. Validation cryptographique via JWKS Microsoft (RS256, Audience, Issuer, Exp).
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="En-tête d'autorisation manquant. Connexion requise."
        )

    token = credentials.credentials
    
    try:
        signing_key = jwks_client.get_signing_key_from_jwt(token)
        valid_issuers = [
            f"https://login.microsoftonline.com/{TENANT_ID}/v2.0",
            f"https://sts.windows.net/{TENANT_ID}/"
        ]
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=[CLIENT_ID, f"api://{CLIENT_ID}"],
            issuer=valid_issuers,
            options={
                "verify_signature": True,
                "verify_aud": True,
                "verify_iss": True,
                "verify_exp": True,
            }
        )
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Le jeton Microsoft Entra ID a expiré. Veuillez vous reconnecter."
        )
    except (jwt.InvalidAudienceError, jwt.InvalidIssuerError) as e:
        logger.warning(f"Rejet strict JWKS ({type(e).__name__}): {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton invalide (émetteur ou audience non reconnue)."
        )
    except Exception as e:
        logger.error(f"Rejet de sécurité : {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton invalide, expiré ou falsifié."
        )

def require_admin_or_manager(payload: dict = Depends(verify_azure_token)):
    """Contrôle RBAC serveur : Vérifie que l'utilisateur possède les droits d'injection."""
    roles = payload.get("roles", [])
    if "Fleet.Admin.All" not in roles and "Fleet.Operations.Manager" not in roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="Privilèges insuffisants. Rôle Administrateur ou Manager requis."
        )
    return payload
# -----------------------------------------------------------------------------
# Configuration des accès Azure Event Hubs / Microsoft Fabric Eventstream
# -----------------------------------------------------------------------------
CONNECTION_STR = os.getenv("FABRIC_CONSUMER_CONNECTION_STRING") or os.getenv(
    "FABRIC_EVENTSTREAM_CONNECTION_STRING"
)
EVENTHUB_NAME = os.getenv("FABRIC_CONSUMER_EVENTHUB_NAME") or os.getenv(
    "FABRIC_EVENTSTREAM_NAME"
)
CONSUMER_GROUP = os.getenv("FABRIC_CONSUMER_GROUP", "$Default")
BLOB_CONN_STR = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
BLOB_CONTAINER = os.getenv(
    "AZURE_STORAGE_CHECKPOINT_CONTAINER", "eventhub-checkpoints"
)

# -----------------------------------------------------------------------------
# Moteur TTS Local (Piper TTS - Français Natif Siwis / 0 token)
# -----------------------------------------------------------------------------
PIPER_MODEL_PATH = os.getenv("PIPER_MODEL_PATH", "models/fr_siwis.onnx")
PIPER_CONFIG_PATH = os.getenv("PIPER_CONFIG_PATH", "models/fr_siwis.onnx.json")

piper_voice = None
if os.path.exists(PIPER_MODEL_PATH) and os.path.exists(PIPER_CONFIG_PATH):
    try:
        from piper.voice import PiperVoice

        piper_voice = PiperVoice.load(
            PIPER_MODEL_PATH, config_path=PIPER_CONFIG_PATH
        )
        print(
            "🎙️ [TTS LOCAL] Moteur Piper (Français natif Siwis) chargé avec succès."
        )
    except Exception as e:
        print(f"⚠️ [TTS LOCAL] Erreur chargement Piper : {e}")
else:
    print(
        "ℹ️ [TTS LOCAL] Modèles Piper introuvables dans models/. Mode fallback navigateur activé."
    )


# -----------------------------------------------------------------------------
# Modèles Pydantic pour les requêtes entrantes
# -----------------------------------------------------------------------------
class HitlResolutionRequest(BaseModel):
    event_id: str
    choice: str  


class CustomTruckSimulationRequest(BaseModel):
    truck_id: str = "MON-CAMION"
    license_plate: str = "AB-123-CD"
    driver_token: str = "DRV-TEST-999"
    axis: str = "A1 - Paris-Lille"
    delay_minutes: int = 40
    incident_reason: str = "Incident signalé par radio"
    priority: int = 3
    cargo_type: str = "Vaccins & Produits Frais (Frigo)"
    latitude: float = 49.5000
    longitude: float = 2.6500
    driver_voice_transcript: str = ""
    warehouse_text_note: str = ""
    initial_eta: str = "18:00"
    delayed_eta: str = "18:40"


class RbacAssignmentRequest(BaseModel):
    identifier: str
    entity_type: str  
    role: str


class LocalTtsRequest(BaseModel):
    text: str


# -----------------------------------------------------------------------------
# Gestionnaire de connexions WebSocket actives (Hub de diffusion temps réel)
# -----------------------------------------------------------------------------
class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        for connection in list(self.active_connections):
            try:
                await connection.send_text(
                    json.dumps(message, ensure_ascii=False)
                )
            except Exception: 
                self.disconnect(connection)


manager = ConnectionManager()


# -----------------------------------------------------------------------------
# Moteur d'arbitrage cognitif multi-agents (LangGraph + Azure OpenAI)
# -----------------------------------------------------------------------------
async def run_multi_agent_arbitration(data: dict) -> dict:
    voice_transcript = (
        data.get("driver_voice_transcript")
        or data.get("DriverVoiceTranscript")
        or ""
    )
    warehouse_note = (
        data.get("warehouse_text_note")
        or data.get("WarehouseTextNote")
        or ""
    )
    priority = int(data.get("priority") or data.get("Priority") or 1)
    cargo = (
        data.get("cargo_type")
        or data.get("CargoType")
        or "Marchandise standard"
    )
    token = (
        data.get("driver_token")
        or data.get("DriverToken")
        or "DRV-UNKNOWN"
    )

    initial_state = {
        "truck_id": data.get("truck_id") or data.get("TruckId", "INCONNU"),
        "license_plate": data.get("license_plate")
        or data.get("LicensePlate", "XX-000-XX"),
        "driver_token": token,
        "delay_minutes": int(
            data.get("delay_minutes") or data.get("DelayMinutes", 0)
        ),
        "current_axis": data.get("axis")
        or data.get("CurrentAxis", "Axe standard"),
        "warehouse_id": data.get("warehouse_id")
        or data.get("WarehouseId", "WH-LIL"),
        "incident_reason": data.get("incident_reason")
        or data.get("IncidentReason", "Trafic nominal"),
        "priority": priority,
        "cargo_type": cargo,
        "driver_voice_transcript": voice_transcript,
        "warehouse_text_note": warehouse_note,
        "rse_status": None,
        "dock_status": None,
        "final_decision": None,
        "requires_hitl": False,
        "effective_cost_eur": 0.0,
        "arbitration_summary": None,
        "model_name": None,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }

    try:
        final_state = await logistics_agent_graph.ainvoke(initial_state)
        dock_info = final_state.get("dock_status") or {}
        cost = float(
            final_state.get("effective_cost_eur")
            if final_state.get("effective_cost_eur") is not None
            else dock_info.get("overtime_cost_eur", 0.0)
        )

        return {
            "cost": cost,
            "requires_hitl": bool(final_state.get("requires_hitl", False)),
            "decision": final_state.get(
                "arbitration_summary", "Arbitrage finalisé."
            ),
            "rse_status": final_state.get("rse_status"),
            "dock_status": dock_info,
            "model_name": final_state.get(
                "model_name", "Filtre local (0 token)"
            ),
            "prompt_tokens": int(final_state.get("prompt_tokens", 0)),
            "completion_tokens": int(final_state.get("completion_tokens", 0)),
            "total_tokens": int(final_state.get("total_tokens", 0)),
        }
    except Exception as e:
        print(f"❌ Erreur LangGraph : {e}")
        return {
            "cost": 0.0,
            "requires_hitl": True,
            "decision": f"Erreur d'exécution du graphe d'agents : {e!s}",
            "rse_status": None,
            "dock_status": None,
            "model_name": "Erreur",
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        }


# -----------------------------------------------------------------------------
# Callback de réception des événements streaming
# -----------------------------------------------------------------------------
async def on_event(partition_context, event):
    if event is None:
        return

    raw_body = event.body_as_str(encoding="UTF-8")
    try:
        data = json.loads(raw_body)
        if isinstance(data, list) and len(data) > 0:
            data = data[0]
    except (json.JSONDecodeError, TypeError, IndexError):
        data = {"raw": raw_body}

    pid = str(partition_context.partition_id)
    seq_num = int(event.sequence_number)

    delay = int(data.get("delay_minutes") or data.get("DelayMinutes", 0))
    truck_id = data.get("truck_id") or data.get("TruckId", "INCONNU")
    license_plate = data.get("license_plate") or data.get(
        "LicensePlate", "XX-000-XX"
    )
    driver_token = data.get("driver_token") or data.get(
        "DriverToken", "DRV-INDET"
    )
    axis = data.get("axis") or data.get("CurrentAxis", "--")
    incident = data.get("incident_reason") or data.get(
        "IncidentReason", "Trafic nominal"
    )
    priority = int(data.get("priority") or data.get("Priority") or 1)
    cargo = (
        data.get("cargo_type")
        or data.get("CargoType")
        or "Marchandise standard"
    )
    latitude = float(data.get("latitude") or data.get("Latitude") or 46.6033)
    longitude = float(data.get("longitude") or data.get("Longitude") or 1.8883)
    eta_initial = data.get("initial_eta") or data.get("InitialEta", "--:--")
    delayed_eta = data.get("delayed_eta") or data.get("DelayedEta", "--:--")
    voice_transcript = (
        data.get("driver_voice_transcript")
        or data.get("DriverVoiceTranscript")
        or ""
    )
    warehouse_note = (
        data.get("warehouse_text_note")
        or data.get("WarehouseTextNote")
        or ""
    )
    
    now_str = datetime.now().isoformat()

    event_id = f"EVT-{truck_id}-P{pid}-{seq_num}"

    print(
        f"📥 [FABRIC EVENTSTREAM - P{pid} | Seq #{seq_num}] {truck_id} [{license_plate}] "
        f"(Token: {driver_token}) | P{priority} | Retard : +{delay} min"
    )

    payload = {
        "id": event_id,
        "timestamp": now_str,
        "truck_id": truck_id,
        "license_plate": license_plate,
        "driver_token": driver_token,
        "axis": axis,
        "incident": incident,
        "priority": priority,
        "cargo_type": cargo,
        "latitude": latitude,
        "longitude": longitude,
        "delay": delay,
        "eta_initial": eta_initial,
        "eta_calculated": delayed_eta,
        "driver_voice_transcript": voice_transcript,
        "warehouse_text_note": warehouse_note,
        "cost": 0.0,
        "requires_hitl": False,
        "decision": "Trafic nominal. Aucune dérive signalée.",
        "rse_status": None,
        "dock_status": None,
        "model_name": "Filtre local (0 token)",
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }

    if delay > 0 or voice_transcript or priority == 3:
        try:
            arbitration = await asyncio.wait_for(run_multi_agent_arbitration(data), timeout=15.0)
        except asyncio.TimeoutError:
            print(f"⚠️ [TIMEOUT] Arbitrage cloud bloqué pour {truck_id}.")
            arbitration = {
                "cost": 0.0, "requires_hitl": True,
                "decision": "Alerte système : Temps de réponse cloud dépassé.",
                "rse_status": None, "dock_status": None, "model_name": "Timeout",
                "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
            }
        
        payload["cost"] = arbitration.get("cost", 0.0)
        payload["requires_hitl"] = arbitration.get("requires_hitl", True)
        payload["decision"] = arbitration.get("decision", "Erreur d'arbitrage")
        payload["rse_status"] = arbitration.get("rse_status")
        payload["dock_status"] = arbitration.get("dock_status")
        payload["model_name"] = arbitration.get("model_name", "Timeout")
        payload["prompt_tokens"] = arbitration.get("prompt_tokens", 0)
        payload["completion_tokens"] = arbitration.get("completion_tokens", 0)
        payload["total_tokens"] = arbitration.get("total_tokens", 0)

    if payload["requires_hitl"]:
        await asyncio.to_thread(save_hitl_dossier, event_id, truck_id, payload)

    await asyncio.to_thread(
        save_partition_checkpoint, pid, seq_num, str(event.offset)
    )
    if BLOB_CONN_STR:
        try:
            await partition_context.update_checkpoint(event)
        except Exception as chk_err:
            print(f"⚠️ Échec mise à jour checkpoint: {chk_err}")

    await manager.broadcast(payload)


async def on_error(partition_context, error):
    if error:
        print(
            f"⚠️ [ERREUR PARTITION {partition_context.partition_id}] : "
            f"{type(error).__name__} -> {error}"
        )


async def on_partition_initialize(partition_context):
    print(
        f"🟢 Écoute active démarrée sur la Partition {partition_context.partition_id}"
    )


# -----------------------------------------------------------------------------
# Tâche d'écoute en arrière-plan (AMQP / Eventstream)
# -----------------------------------------------------------------------------
async def fabric_listener_task():
    if not CONNECTION_STR:
        print("⚠️ Aucune chaîne de connexion Fabric trouvée. Écoute désactivée.")
        return

    print(f"🔄 Initialisation de la connexion AMQP vers Event Hub: {EVENTHUB_NAME}")
    print(f"🔄 Groupe de consommateurs (Consumer Group): {CONSUMER_GROUP}")

    while True:
        try:
            checkpoint_store = None
            if BLOB_CONN_STR:
                try:
                    from azure.eventhub.extensions.checkpointstoreblobaio import (
                        BlobCheckpointStore,
                    )
                    checkpoint_store = (
                        BlobCheckpointStore.from_connection_string(
                            BLOB_CONN_STR, BLOB_CONTAINER
                        )
                    )
                    print("✅ Checkpoint Store (Blob) configuré.")
                except Exception as store_err:
                    print(
                        f"ℹ️ Blob checkpoint non configuré, mode in-memory: {store_err}"
                    )

            client = EventHubConsumerClient.from_connection_string(
                conn_str=CONNECTION_STR,
                consumer_group=CONSUMER_GROUP,
                eventhub_name=EVENTHUB_NAME,
                checkpoint_store=checkpoint_store,
            )
            
            async with client:
                partitions = await client.get_partition_ids()
                print(f"📡 Connecté ! Écoute active sur {len(partitions)} partition(s).")
                
                tasks = []
                for p in partitions:
                    props = await client.get_partition_properties(p)
                    last_seq = props["last_enqueued_sequence_number"]
                    is_empty = props["is_empty"]
                    saved_seq = await asyncio.to_thread(
                        get_partition_checkpoint, p
                    )

                    if saved_seq is not None and saved_seq >= 0:
                        start_pos = saved_seq
                        inclusive = False
                        print(f"   ↳ Partition {p} : Reprise au checkpoint {start_pos}")
                    elif not is_empty and last_seq >= 0:
                        start_pos = max(0, last_seq)
                        inclusive = True
                        print(f"   ↳ Partition {p} : Démarrage à la fin du flux (seq {start_pos})")
                    else:
                        start_pos = "-1"
                        inclusive = False
                        print(f"   ↳ Partition {p} : Flux vide ou initialisation standard.")

                    tasks.append(
                        asyncio.create_task(
                            client.receive(
                                on_event=on_event,
                                on_error=on_error,
                                on_partition_initialize=on_partition_initialize,
                                partition_id=p,
                                starting_position=start_pos,
                                starting_position_inclusive=inclusive,
                                max_wait_time=5,
                            )
                        )
                    )
                await asyncio.gather(*tasks)
                
        except asyncio.CancelledError:
            print("🛑 Tâche d'écoute AMQP annulée proprement.")
            break
        except Exception as e:
            print(f"❌ ERREUR AMQP FABRIC (Tentative de reconnexion dans 5s) : {type(e).__name__} -> {e}")
            await asyncio.sleep(5)


# -----------------------------------------------------------------------------
# Cycle de vie et initialisation de l'application FastAPI
# -----------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_state_store()
    task = asyncio.create_task(fabric_listener_task())
    yield
    task.cancel()


app = FastAPI(
    title="Tour de Contrôle Logistique - Enterprise Edition", lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "https://app-camion-suivi.kindstone-4b0f2cd7.swedencentral.azurecontainerapps.io",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/css", StaticFiles(directory="css"), name="css")
app.mount("/js", StaticFiles(directory="js"), name="js")

# -----------------------------------------------------------------------------
# Endpoints REST & Configuration Publique
# -----------------------------------------------------------------------------
@app.get("/")
def get_dashboard():
    return FileResponse("index.html")


@app.get("/api/config")
def get_public_config():
    return JSONResponse(
        {
            "azure_client_id": os.getenv(
                "AZURE_CLIENT_ID", "11a42419-6bd0-4c38-94de-babffa256981"
            ),
            "azure_tenant_id": os.getenv(
                "AZURE_TENANT_ID", "0ae64439-b7eb-4d9b-97bd-fa2e2ae661a5"
            ),
        }
    )


@app.get("/api/state")
async def get_persisted_state():
    pending = await asyncio.to_thread(get_pending_hitl_dossiers)
    return JSONResponse({"pending_arbitrations": pending})


@app.get("/api/hitl/history")
async def get_hitl_history_endpoint():
    history = await asyncio.to_thread(get_last_100_resolutions)
    return JSONResponse(history)


@app.get("/api/usage/history")
async def get_usage_history_endpoint():
    usage_list = await asyncio.to_thread(get_token_usage_history)
    return JSONResponse(usage_list)


@app.post("/api/tts")
async def local_tts_endpoint(req: LocalTtsRequest):
    if not piper_voice:
        return JSONResponse(
            {"error": "Modèle vocal Piper non initialisé (vérifiez models/fr_siwis.onnx)."},
            status_code=503,
        )

    try:
        def _synthesize():
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as wav_file:
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)
                wav_file.setframerate(piper_voice.config.sample_rate)
                piper_voice.synthesize(req.text, wav_file)
            
            buffer.seek(0)
            return buffer.read()

        audio_bytes = await asyncio.to_thread(_synthesize)
        return Response(content=audio_bytes, media_type="audio/wav")
    except Exception as err:
        logger.error(f"Erreur synthèse vocale Piper : {err}")
        return JSONResponse({"error": str(err)}, status_code=500)


@app.post("/api/hitl/resolve")
async def resolve_hitl_endpoint(req: HitlResolutionRequest):
    dossier = await asyncio.to_thread(
        resolve_hitl_dossier, req.event_id, req.choice
    )
    if not dossier:
        return JSONResponse({"status": "not_found"}, status_code=404)

    decision_label = (
        "HUMAN_APPROVED" if req.choice == "approve" else "HUMAN_POSTPONED"
    )
    operator_note = (
        f"[VALIDATION EXPLOITANT : SURCOÛT {dossier.get('cost', 0)} € ACCEPTÉ] Quai réouvert."
        if req.choice == "approve"
        else "[REPORT EXPLOITANT : 0 €] Tournée reportée au lendemain matin sans pénalité."
    )

    await asyncio.to_thread(
        auditer_decision_agent,
        truck_id=dossier.get("truck_id", "TRUCK"),
        driver_name=dossier.get("driver_token", "DRV-TOKEN"),
        delay_minutes=int(dossier.get("delay", 0)),
        incident_reason=f"[P{dossier.get('priority', 1)}] {dossier.get('incident', 'Validation HITL')}",
        prompt_tokens=0,
        completion_tokens=0,
        decision_agent=decision_label,
        justification=operator_note,
    )

    return JSONResponse({"status": "ok", "decision_logged": decision_label})


@app.post("/api/simulate/custom-truck")
async def simulate_custom_truck_endpoint(
    req: CustomTruckSimulationRequest,
    user: dict = Depends(verify_azure_token)
):
    print(f"🔒 Injection certifiée par : {user.get('preferred_username') or user.get('name') or user.get('sub') or 'Admin'}")
    
    data = req.model_dump() if hasattr(req, "model_dump") else req.dict()
    data["TruckId"] = data["truck_id"]
    data["LicensePlate"] = data.get("license_plate", "XX-000-XX")
    data["DriverToken"] = data["driver_token"]
    data["CurrentAxis"] = data["axis"]
    data["DelayMinutes"] = data["delay_minutes"]
    data["IncidentReason"] = data["incident_reason"]
    data["Priority"] = data["priority"]
    data["CargoType"] = data["cargo_type"]
    data["Latitude"] = data["latitude"]
    data["Longitude"] = data["longitude"]
    data["DriverVoiceTranscript"] = data["driver_voice_transcript"]
    data["WarehouseTextNote"] = data["warehouse_text_note"]
    
    now_str = datetime.now().isoformat()
    event_id = f"EVT-{req.truck_id}-{int(datetime.now().timestamp())}"

    payload = {
        "id": event_id,
        "timestamp": now_str,
        "truck_id": req.truck_id,
        "license_plate": req.license_plate,
        "driver_token": req.driver_token,
        "axis": req.axis,
        "incident": req.incident_reason,
        "priority": req.priority,
        "cargo_type": req.cargo_type,
        "latitude": req.latitude,
        "longitude": req.longitude,
        "delay": req.delay_minutes,
        "eta_initial": req.initial_eta,
        "eta_calculated": req.delayed_eta,
        "driver_voice_transcript": req.driver_voice_transcript,
        "warehouse_text_note": req.warehouse_text_note,
        "cost": 0.0,
        "requires_hitl": False,
        "decision": "Analyse en cours...",
        "rse_status": None,
        "dock_status": None,
        "model_name": "gpt-5-mini",
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }

    if req.delay_minutes > 0 or req.driver_voice_transcript or req.priority == 3:
        arbitration = await run_multi_agent_arbitration(data)
        payload["cost"] = arbitration["cost"]
        payload["requires_hitl"] = arbitration["requires_hitl"]
        payload["decision"] = arbitration["decision"]
        payload["rse_status"] = arbitration["rse_status"]
        payload["dock_status"] = arbitration["dock_status"]
        payload["model_name"] = arbitration["model_name"]
        payload["prompt_tokens"] = arbitration["prompt_tokens"]
        payload["completion_tokens"] = arbitration["completion_tokens"]
        payload["total_tokens"] = arbitration["total_tokens"]

    if payload["requires_hitl"]:
        await asyncio.to_thread(save_hitl_dossier, event_id, req.truck_id, payload)

    await manager.broadcast(payload)
    return JSONResponse({"status": "ok", "event_id": event_id})


# -----------------------------------------------------------------------------
# Endpoints REST RBAC de Production (Gouvernance Entra ID / SQLite)
# -----------------------------------------------------------------------------
@app.get("/api/admin/roles")
async def get_roles_endpoint():
    assignments = await asyncio.to_thread(get_all_rbac_assignments)
    return JSONResponse(assignments)


@app.post("/api/admin/roles")
async def save_role_endpoint(req: RbacAssignmentRequest):
    identifier = req.identifier.strip().lower()
    current_list = await asyncio.to_thread(get_all_rbac_assignments)
    existing = next(
        (
            item
            for item in current_list
            if item["identifier"].lower() == identifier
        ),
        None,
    )

    roles = existing["roles"] if existing else []
    if req.role not in roles:
        roles.append(req.role)

    await asyncio.to_thread(
        save_rbac_assignment, identifier, req.entity_type, roles
    )
    return JSONResponse(
        {"status": "ok", "identifier": identifier, "roles": roles}
    )


@app.delete("/api/admin/roles/{identifier}")
async def delete_role_endpoint(identifier: str):
    clean_identifier = unquote(identifier).strip().lower()
    success = await asyncio.to_thread(delete_rbac_assignment, clean_identifier)
    if not success:
        return JSONResponse({"status": "not_found"}, status_code=404)
    return JSONResponse({"status": "deleted", "identifier": clean_identifier})


# -----------------------------------------------------------------------------
# Point de terminaison WebSocket bi-directionnel (/api/ws et /ws supportés)
# -----------------------------------------------------------------------------
@app.websocket("/api/ws")
@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)


@app.get("/health")
def health():
    return {"status": "ok", "hub": EVENTHUB_NAME, "group": CONSUMER_GROUP}