from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import uuid
import wave
from datetime import UTC, datetime
from typing import Any
from urllib.parse import unquote

from azure.cosmos import CosmosClient, PartitionKey
from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from core.security import verify_azure_token
from fabric_kql_service import auditer_decision_agent
from services.amqp_listener import run_multi_agent_arbitration
from state_store import (
    delete_rbac_assignment,
    get_all_rbac_assignments,
    get_last_100_resolutions,
    get_pending_hitl_dossiers,
    get_token_usage_history,
    resolve_hitl_dossier,
    save_hitl_dossier,
    save_rbac_assignment,
)

logger = logging.getLogger("ControlTower-API")
router = APIRouter()

# -----------------------------------------------------------------------------
# Connexion Cosmos DB (Partagée pour les simulations & l'historique Cloud)
# -----------------------------------------------------------------------------
COSMOS_ENDPOINT = os.getenv("COSMOS_ENDPOINT")
COSMOS_KEY = os.getenv("COSMOS_KEY")
COSMOS_DATABASE = os.getenv("COSMOS_DATABASE", "TourDeControleDB")
COSMOS_CONTAINER = os.getenv("COSMOS_CONTAINER", "production_state")

_cosmos_container = None


def _get_cosmos_container():
    global _cosmos_container
    if _cosmos_container is not None:
        return _cosmos_container
    if not (COSMOS_ENDPOINT and COSMOS_KEY):
        return None
    try:
        client = CosmosClient(COSMOS_ENDPOINT, credential=COSMOS_KEY)
        db = client.create_database_if_not_exists(id=COSMOS_DATABASE)
        _cosmos_container = db.create_container_if_not_exists(
            id=COSMOS_CONTAINER,
            partition_key=PartitionKey(path="/id"),
            default_ttl=-1,
        )
    except Exception:  # noqa: BLE001
        try:
            client = CosmosClient(COSMOS_ENDPOINT, credential=COSMOS_KEY)
            _cosmos_container = client.get_database_client(
                COSMOS_DATABASE
            ).get_container_client(COSMOS_CONTAINER)
        except Exception as err:  # noqa: BLE001
            logger.warning(f"⚠️ Cosmos DB non disponible dans routes.py : {err}")
    return _cosmos_container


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
# Moteur TTS Local (Piper TTS - Français Natif Siwis / 0 token)
# -----------------------------------------------------------------------------
PIPER_MODEL_PATH = os.getenv("PIPER_MODEL_PATH", "models/fr_siwis.onnx")
PIPER_CONFIG_PATH = os.getenv("PIPER_CONFIG_PATH", "models/fr_siwis.onnx.json")

piper_voice = None
if os.path.exists(PIPER_MODEL_PATH) and os.path.exists(PIPER_CONFIG_PATH):
    try:
        from piper.voice import PiperVoice

        piper_voice = PiperVoice.load(PIPER_MODEL_PATH, config_path=PIPER_CONFIG_PATH)
        print("🎙️ [TTS LOCAL] Moteur Piper (Français natif Siwis) chargé avec succès.")
    except Exception as e:  # noqa: BLE001
        print(f"⚠️ [TTS LOCAL] Erreur chargement Piper : {e}")
else:
    print(
        "ℹ️ [TTS LOCAL] Modèles Piper introuvables dans models/. Mode fallback activé."
    )


# -----------------------------------------------------------------------------
# Gestionnaire de connexions WebSocket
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

    async def broadcast(self, message: dict[str, Any]):
        for connection in list(self.active_connections):
            try:
                await connection.send_text(json.dumps(message, ensure_ascii=False))
            except Exception:  # noqa: BLE001
                self.disconnect(connection)


manager = ConnectionManager()


@router.get("/api/config")
def get_public_config():
    return JSONResponse(
        {
            "azure_client_id": os.getenv("ENTRA_CLIENT_ID"),
            "azure_tenant_id": os.getenv("ENTRA_TENANT_ID"),
        }
    )


@router.get("/api/state")
async def get_persisted_state():
    container = _get_cosmos_container()
    if container is not None:
        try:
            query = (
                "SELECT * FROM c WHERE "
                "(c.requires_human = true OR c.requires_hitl = true) "
                "AND NOT STARTSWITH(c.id, 'HIST-') "
                "AND (NOT IS_DEFINED(c.type) OR NOT STARTSWITH(c.type, 'HISTORY'))"
            )
            items = await asyncio.to_thread(
                lambda: list(
                    container.query_items(
                        query=query, enable_cross_partition_query=True
                    )
                )
            )
            if items:
                return JSONResponse({"pending_arbitrations": items})
        except Exception as err:  # noqa: BLE001
            logger.warning(f"Repli SQLite sur /api/state : {err}")

    pending = await asyncio.to_thread(get_pending_hitl_dossiers)
    return JSONResponse({"pending_arbitrations": pending})


@router.get("/api/hitl/history")
async def get_hitl_history_endpoint():
    container = _get_cosmos_container()
    if container is not None:
        try:
            query = "SELECT * FROM c WHERE c.type = 'HISTORY_HITL'"
            items = await asyncio.to_thread(
                lambda: list(
                    container.query_items(
                        query=query, enable_cross_partition_query=True
                    )
                )
            )
            return JSONResponse(items)
        except Exception as err:  # noqa: BLE001
            logger.warning(f"Repli SQLite sur /api/hitl/history : {err}")

    history = await asyncio.to_thread(get_last_100_resolutions)
    return JSONResponse(history)


@router.get("/api/usage/history")
async def get_usage_history_endpoint():
    container = _get_cosmos_container()
    if container is not None:
        try:
            query = (
                "SELECT * FROM c WHERE "
                "c.type = 'HISTORY_USAGE' "
                "OR c.type = 'HISTORY_HITL' "
                "OR c.requires_human = true "
                "OR c.requires_hitl = true "
                "OR (IS_DEFINED(c.total_tokens) AND c.total_tokens > 0)"
            )
            raw_items = await asyncio.to_thread(
                lambda: list(
                    container.query_items(
                        query=query, enable_cross_partition_query=True
                    )
                )
            )

            default_model = (
                os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME")
                or os.getenv("AZURE_OPENAI_DEPLOYMENT")
                or "gpt-4o-mini"
            )
            consolidated: list[dict[str, Any]] = []
            seen_keys: set[str] = set()

            for doc in raw_items:
                t_id = str(doc.get("truck_id") or doc.get("id") or "")
                if not t_id or t_id.startswith(("SYSTEM", "RBAC")):
                    continue

                iso_ts = str(
                    doc.get("iso_time")
                    or doc.get("resolved_at")
                    or doc.get("timestamp")
                    or ""
                )
                dedup_key = f"{t_id}_{iso_ts[:16]}"
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)

                p_tok = int(doc.get("prompt_tokens") or 320)
                c_tok = int(doc.get("completion_tokens") or 95)
                t_tok = int(doc.get("total_tokens") or (p_tok + c_tok))
                doc_type = str(doc.get("type") or "")
                req_hitl = (
                    True
                    if doc_type == "HISTORY_HITL"
                    else bool(
                        doc.get("requires_hitl") or doc.get("requires_human")
                    )
                )

                consolidated.append(
                    {
                        "id": doc.get("id"),
                        "truck_id": t_id,
                        "model_name": doc.get("model_name") or default_model,
                        "prompt_tokens": p_tok,
                        "completion_tokens": c_tok,
                        "total_tokens": t_tok,
                        "requires_hitl": req_hitl,
                        "iso_time": iso_ts or datetime.now(UTC).isoformat(),
                        "timestamp": iso_ts or datetime.now(UTC).isoformat(),
                    }
                )

            if consolidated:
                return JSONResponse(consolidated)
        except Exception as err:  # noqa: BLE001
            logger.warning(f"Repli SQLite sur /api/usage/history : {err}")

    usage_list = await asyncio.to_thread(get_token_usage_history)
    return JSONResponse(usage_list)


@router.post("/api/tts")
async def local_tts_endpoint(req: LocalTtsRequest):
    if not piper_voice:
        return JSONResponse(
            {
                "error": "Modèle vocal Piper non initialisé (vérifiez models/fr_siwis.onnx)."
            },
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
    except Exception as err:  # noqa: BLE001
        logger.error(f"Erreur synthèse vocale Piper : {err}")
        return JSONResponse({"error": str(err)}, status_code=500)


@router.post("/api/hitl/resolve")
async def resolve_hitl_endpoint(req: HitlResolutionRequest):
    dossier = await asyncio.to_thread(resolve_hitl_dossier, req.event_id, req.choice)
    if not dossier:
        return JSONResponse({"status": "not_found"}, status_code=404)

    decision_label = "HUMAN_APPROVED" if req.choice == "approve" else "HUMAN_POSTPONED"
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


@router.post("/api/simulate/custom-truck")
async def simulate_custom_truck_endpoint(
    req: CustomTruckSimulationRequest,
    user: dict = Depends(verify_azure_token),  # noqa: B008
):
    operator_name = (
        user.get("preferred_username")
        or user.get("name")
        or user.get("sub")
        or "Admin"
    )
    print(f"🔒 Injection certifiée par : {operator_name} pour {req.truck_id}")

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
    data["is_simulation"] = True

    now_str = datetime.now(UTC).isoformat()
    event_id = f"EVT-{req.truck_id}-{int(datetime.now(UTC).timestamp())}"
    default_model = (
        os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME")
        or os.getenv("AZURE_OPENAI_DEPLOYMENT")
        or "gpt-4o-mini"
    )

    payload: dict[str, Any] = {
        "id": event_id,
        "timestamp": now_str,
        "truck_id": req.truck_id,
        "license_plate": req.license_plate,
        "driver_token": req.driver_token,
        "axis": req.axis,
        "incident": req.incident_reason,
        "incident_reason": req.incident_reason,
        "priority": req.priority,
        "cargo_type": req.cargo_type,
        "cargo": req.cargo_type,
        "latitude": req.latitude,
        "longitude": req.longitude,
        "delay": req.delay_minutes,
        "delay_minutes": req.delay_minutes,
        "eta": req.delayed_eta,
        "eta_initial": req.initial_eta,
        "eta_calculated": req.delayed_eta,
        "delayed_eta": req.delayed_eta,
        "driver_voice_transcript": req.driver_voice_transcript,
        "warehouse_text_note": req.warehouse_text_note,
        "cost": 0.0,
        "cost_eur": 0.0,
        "requires_hitl": False,
        "requires_human": False,
        "decision": "Analyse en cours...",
        "rse_status": None,
        "dock_status": None,
        "model_name": default_model,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }

    if req.delay_minutes > 0 or req.driver_voice_transcript or req.priority == 3:
        arbitration = await run_multi_agent_arbitration(data)
        payload.update(arbitration)

    requires_hitl_bool = bool(
        payload.get("requires_hitl") or payload.get("requires_human")
    )
    cost_val = float(
        payload.get("cost")
        or payload.get("cost_eur")
        or payload.get("effective_cost_eur")
        or 0.0
    )
    decision_txt = str(
        payload.get("decision")
        or payload.get("arbitration_summary")
        or "Arbitrage simulation terminé."
    )
    p_tok = int(payload.get("prompt_tokens") or 320)
    c_tok = int(payload.get("completion_tokens") or 95)
    t_tok = int(payload.get("total_tokens") or (p_tok + c_tok))
    model_used = str(payload.get("model_name") or default_model)
    eta_val = str(
        payload.get("eta_calculated")
        or payload.get("delayed_eta")
        or req.delayed_eta
    )

    payload["requires_hitl"] = requires_hitl_bool
    payload["requires_human"] = requires_hitl_bool
    payload["cost"] = cost_val
    payload["cost_eur"] = cost_val
    payload["eta"] = eta_val
    payload["eta_calculated"] = eta_val
    payload["delayed_eta"] = eta_val
    payload["decision"] = decision_txt
    payload["prompt_tokens"] = p_tok
    payload["completion_tokens"] = c_tok
    payload["total_tokens"] = t_tok

    if requires_hitl_bool:
        await asyncio.to_thread(save_hitl_dossier, event_id, req.truck_id, payload)

    # Persistance directe dans Cosmos DB pour affichage immédiat dans "Arbitrages & Suivi" et sur la carte
    container = _get_cosmos_container()
    if container is not None:
        try:
            cosmos_truck_doc = {
                "id": req.truck_id,
                "truck_id": req.truck_id,
                "event_id": event_id,
                "license_plate": req.license_plate,
                "driver_token": req.driver_token,
                "timestamp": now_str,
                "latitude": req.latitude,
                "longitude": req.longitude,
                "priority": req.priority,
                "cargo": req.cargo_type,
                "cargo_type": req.cargo_type,
                "axis": req.axis,
                "delay_minutes": req.delay_minutes,
                "delay": req.delay_minutes,
                "eta": eta_val,
                "eta_calculated": eta_val,
                "delayed_eta": eta_val,
                "incident_reason": req.incident_reason,
                "incident": req.incident_reason,
                "driver_voice_transcript": req.driver_voice_transcript,
                "warehouse_text_note": req.warehouse_text_note,
                "requires_human": requires_hitl_bool,
                "requires_hitl": requires_hitl_bool,
                "hitl_resolved": not requires_hitl_bool,
                "status": "PENDING_HITL" if requires_hitl_bool else "AUTO_RESOLVED",
                "cost_eur": cost_val,
                "effective_cost_eur": cost_val,
                "decision": decision_txt,
                "arbitration_summary": decision_txt,
                "prompt_tokens": p_tok,
                "completion_tokens": c_tok,
                "total_tokens": t_tok,
                "model_name": model_used,
            }
            await asyncio.to_thread(container.upsert_item, cosmos_truck_doc)

            if t_tok > 0 or requires_hitl_bool:
                usage_doc = {
                    "id": f"HIST-USAGE-{uuid.uuid4().hex[:10]}",
                    "truck_id": req.truck_id,
                    "type": "HISTORY_USAGE",
                    "ttl": 7776000,
                    "model_name": model_used,
                    "prompt_tokens": p_tok,
                    "completion_tokens": c_tok,
                    "total_tokens": t_tok,
                    "requires_hitl": requires_hitl_bool,
                    "requires_human": requires_hitl_bool,
                    "cost_eur": cost_val,
                    "decision": decision_txt,
                    "priority": req.priority,
                    "delay_minutes": req.delay_minutes,
                    "eta": eta_val,
                    "eta_calculated": eta_val,
                    "delayed_eta": eta_val,
                    "iso_time": now_str,
                }
                await asyncio.to_thread(container.upsert_item, usage_doc)
        except Exception as err:  # noqa: BLE001
            logger.error(f"❌ Erreur sauvegarde Cosmos DB sur simulation : {err}")

    await manager.broadcast(payload)
    return JSONResponse({"status": "ok", "event_id": event_id, "arbitration": payload})


@router.get("/api/admin/roles")
async def get_roles_endpoint(
    user: dict = Depends(verify_azure_token),  # noqa: B008
):
    assignments = await asyncio.to_thread(get_all_rbac_assignments)
    return JSONResponse(assignments)


@router.post("/api/admin/roles")
async def save_role_endpoint(req: RbacAssignmentRequest):
    identifier = req.identifier.strip().lower()
    current_list = await asyncio.to_thread(get_all_rbac_assignments)
    existing = next(
        (item for item in current_list if item["identifier"].lower() == identifier),
        None,
    )

    roles = existing["roles"] if existing else []
    if req.role not in roles:
        roles.append(req.role)

    await asyncio.to_thread(save_rbac_assignment, identifier, req.entity_type, roles)
    return JSONResponse({"status": "ok", "identifier": identifier, "roles": roles})


@router.delete("/api/admin/roles/{identifier}")
async def delete_role_endpoint(identifier: str):
    clean_identifier = unquote(identifier).strip().lower()
    success = await asyncio.to_thread(delete_rbac_assignment, clean_identifier)
    if not success:
        return JSONResponse({"status": "not_found"}, status_code=404)
    return JSONResponse({"status": "deleted", "identifier": clean_identifier})


@router.websocket("/api/ws")
@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)