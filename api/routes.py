import asyncio
import io
import logging
import os
import wave
from datetime import datetime
from urllib.parse import unquote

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
    print("ℹ️ [TTS LOCAL] Modèles Piper introuvables dans models/. Mode fallback activé.")

# -----------------------------------------------------------------------------
# Gestionnaire de connexions WebSocket
# -----------------------------------------------------------------------------
import json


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
                await connection.send_text(json.dumps(message, ensure_ascii=False))
            except Exception:  # noqa: BLE001
                self.disconnect(connection)

manager = ConnectionManager()


@router.get("/api/config")
def get_public_config():
    return JSONResponse(
        {
            "azure_client_id": os.getenv("AZURE_CLIENT_ID", "11a42419-6bd0-4c38-94de-babffa256981"),
            "azure_tenant_id": os.getenv("AZURE_TENANT_ID", "0ae64439-b7eb-4d9b-97bd-fa2e2ae661a5"),
        }
    )

@router.get("/api/state")
async def get_persisted_state():
    pending = await asyncio.to_thread(get_pending_hitl_dossiers)
    return JSONResponse({"pending_arbitrations": pending})

@router.get("/api/hitl/history")
async def get_hitl_history_endpoint():
    history = await asyncio.to_thread(get_last_100_resolutions)
    return JSONResponse(history)

@router.get("/api/usage/history")
async def get_usage_history_endpoint():
    usage_list = await asyncio.to_thread(get_token_usage_history)
    return JSONResponse(usage_list)

@router.post("/api/tts")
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
    user: dict = Depends(verify_azure_token)  # noqa: B008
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
        payload.update(arbitration)

    if payload["requires_hitl"]:
        await asyncio.to_thread(save_hitl_dossier, event_id, req.truck_id, payload)

    await manager.broadcast(payload)
    return JSONResponse({"status": "ok", "event_id": event_id})

@router.get("/api/admin/roles")
async def get_roles_endpoint():
    assignments = await asyncio.to_thread(get_all_rbac_assignments)
    return JSONResponse(assignments)

@router.post("/api/admin/roles")
async def save_role_endpoint(req: RbacAssignmentRequest):
    identifier = req.identifier.strip().lower()
    current_list = await asyncio.to_thread(get_all_rbac_assignments)
    existing = next((item for item in current_list if item["identifier"].lower() == identifier), None)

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