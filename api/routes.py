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

import httpx
from azure.cosmos import CosmosClient, PartitionKey
from azure.eventhub import EventData, EventHubProducerClient
from azure.identity import DefaultAzureCredential
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from agent_graph import DEPLOYMENT_NAME, normalize_model_name, validate_llm_deployment
from core.security import verify_azure_token
from domain_fleets import generate_initial_30_vehicles
from fabric_kql_service import auditer_decision_agent
from fabric_realtime_simulator import build_domain_fleet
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
    event_id: str = "sim"
    truck_id: str | None = None
    choice: str
    decision_summary: str | None = None
    axis: str | None = None
    cargo_type: str | None = None
    incident_reason: str | None = None
    driver_voice_transcript: str | None = None
    warehouse_text_note: str | None = None
    priority: int | None = None
    delay_minutes: int | None = None
    cost_eur: float | None = None
    license_plate: str | None = None
    driver_token: str | None = None
    alert_timestamp: str | None = None
    projected_eta: str | None = None


class CustomTruckSimulationRequest(BaseModel):
    truck_id: str = "MON-CAMION"
    license_plate: str = "AB-123-CD"
    driver_token: str = "DRV-TEST-999"
    axis: str = "A1 - Paris-Lille"
    destination: str = "WH-GEN"
    warehouse_id: str = "WH-GEN"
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


class ModelUpdateRequest(BaseModel):
    model_name: str = Field(..., min_length=2, max_length=64)


class DomainProfileRequest(BaseModel):
    domain_key: str = "FRET"
    brand_name: str = "Tour de Contrôle"
    vehicle_singular: str = "Camion"
    vehicle_plural: str = "Camions"
    vehicle_prefix: str = "TRUCK"
    vehicle_icon: str = "fa-truck"
    travel_mode: str = "truck"
    cargo_label: str = "Fret"
    hub_label: str = "Entrepôt / Quai"
    driver_label: str = "Conducteur"
    cargo_types: list[str] = Field(default_factory=list)
    depots: list[dict[str, Any]] = Field(default_factory=list)
    sla_matrix: dict[str, Any] = Field(default_factory=dict)
    llm_system_prompt: str = ""
    purge_previous_data: bool = False


def _require_admin_user(
    user: dict[str, Any] = Depends(verify_azure_token),  # noqa: B008
) -> dict[str, Any]:
    """Vérifie Admin.All dans le JWT Entra ID, ADMIN_USER_OBJECT_ID ou la matrice RBAC Cosmos DB."""
    raw_roles = user.get("roles") or user.get("app_roles") or []
    roles = [raw_roles] if isinstance(raw_roles, str) else list(raw_roles)

    candidates = {
        str(user.get(k) or "").strip().lower()
        for k in ("preferred_username", "email", "upn", "oid", "sub", "name")
        if user.get(k)
    }

    env_admin_oid = str(os.getenv("ADMIN_USER_OBJECT_ID") or "").strip().lower()
    if env_admin_oid and env_admin_oid in candidates:
        roles.append("Admin.All")

    try:
        assignments = get_all_rbac_assignments()
        if not assignments:
            roles.append("Admin.All")
        for item in assignments:
            ident = str(item.get("identifier") or "").strip().lower()
            if ident and ident in candidates:
                roles.extend(item.get("roles") or [])
    except Exception as err:  # noqa: BLE001
        logger.debug(f"Lecture RBAC Cosmos ignorée : {err}")

    if not any(r in {"Admin.All", "Fleet.Admin.All"} for r in roles):
        raise HTTPException(
            status_code=403,
            detail="Privilèges Administrateur (Admin.All) requis pour modifier ces paramètres.",
        )
    return user


def _read_system_heartbeat_sync() -> dict[str, Any]:
    """Lit le document SYSTEM_HEARTBEAT dans Cosmos DB (ou retourne la configuration par défaut)."""
    container = _get_cosmos_container()
    if container is not None:
        try:
            doc = container.read_item(
                item="SYSTEM_HEARTBEAT", partition_key="SYSTEM_HEARTBEAT"
            )
            if isinstance(doc, dict):
                return doc
        except Exception as err:  # noqa: BLE001
            logger.debug(f"SYSTEM_HEARTBEAT absent ou illisible : {err}")
    return {
        "id": "SYSTEM_HEARTBEAT",
        "truck_id": "SYSTEM_HEARTBEAT",
        "ai_enabled": True,
        "hitl_threshold_eur": float(os.getenv("HITL_THRESHOLD_EUR", "300.0")),
        "llm_model": DEPLOYMENT_NAME,
    }


def _upsert_system_heartbeat_sync(patch: dict[str, Any]) -> dict[str, Any]:
    """Met à jour atomiquement SYSTEM_HEARTBEAT dans Cosmos DB en préservant les autres paramètres."""
    current = _read_system_heartbeat_sync()
    merged = {
        "id": "SYSTEM_HEARTBEAT",
        "truck_id": "SYSTEM_HEARTBEAT",
        "ai_enabled": True,
        "hitl_threshold_eur": float(os.getenv("HITL_THRESHOLD_EUR", "300.0")),
        **current,
        **patch,
    }
    container = _get_cosmos_container()
    if container is not None:
        container.upsert_item(merged)
    return merged


def _read_domain_profile_sync() -> dict[str, Any]:
    """Lit DOMAIN_PROFILE depuis Cosmos DB (ou retourne le profil Fret par défaut)."""
    container = _get_cosmos_container()
    if container is not None:
        try:
            doc = container.read_item(
                item="DOMAIN_PROFILE", partition_key="DOMAIN_PROFILE"
            )
            if isinstance(doc, dict):
                return doc
        except Exception as err:  # noqa: BLE001
            logger.debug(f"DOMAIN_PROFILE absent ou illisible : {err}")
    return {
        "id": "DOMAIN_PROFILE",
        "domain_key": "FRET",
        "brand_name": "Tour de Contrôle",
        "vehicle_singular": "Camion",
        "vehicle_plural": "Camions",
        "vehicle_prefix": "TRUCK",
        "vehicle_icon": "fa-truck",
        "travel_mode": "truck",
        "cargo_label": "Fret",
        "hub_label": "Entrepôt / Quai",
        "driver_label": "Conducteur",
    }


def _purge_operational_cosmos_data_sync() -> int:
    """
    Supprime les données opérationnelles de l'ancien métier dans Cosmos DB
    (véhicules, dossiers HITL, historiques SLA/tokens, caches itinéraires),
    tout en préservant SYSTEM_HEARTBEAT, SYSTEM_AI_CONFIG, DOMAIN_PROFILE et RBAC_*.
    """
    container = _get_cosmos_container()
    if container is None:
        return 0

    query = (
        "SELECT c.id FROM c WHERE "
        "NOT STARTSWITH(c.id, 'SYSTEM') "
        "AND NOT STARTSWITH(c.id, 'RBAC') "
        "AND c.id != 'DOMAIN_PROFILE'"
    )
    items = list(
        container.query_items(query=query, enable_cross_partition_query=True)
    )
    deleted_count = 0
    for item in items:
        doc_id = item.get("id")
        if not doc_id:
            continue
        try:
            container.delete_item(item=doc_id, partition_key=doc_id)
            deleted_count += 1
        except Exception as err:  # noqa: BLE001
            logger.debug(f"Suppression Cosmos ignorée pour {doc_id} : {err}")
    return deleted_count


# -----------------------------------------------------------------------------
# Moteur TTS (Piper TTS - Français Natif Siwis / 0 token)
# -----------------------------------------------------------------------------
PIPER_MODEL_PATH = os.getenv("PIPER_MODEL_PATH", "models/fr_siwis.onnx")
PIPER_CONFIG_PATH = os.getenv("PIPER_CONFIG_PATH", "models/fr_siwis.onnx.json")

piper_voice = None
if os.path.exists(PIPER_MODEL_PATH) and os.path.exists(PIPER_CONFIG_PATH):
    try:
        from piper.voice import PiperVoice

        piper_voice = PiperVoice.load(PIPER_MODEL_PATH, config_path=PIPER_CONFIG_PATH)
        print("🎙️ [TTS] Moteur Piper (Français natif Siwis) chargé avec succès.")
    except Exception as e:  # noqa: BLE001
        print(f"⚠️ [TTS] Erreur chargement Piper : {e}")
else:
    print("ℹ️ [TTS] Modèles Piper absents de models/. Synthèse Web Speech navigateur active.")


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


# -----------------------------------------------------------------------------
# Helpers de relance du pipeline Cloud (Event Hubs + Azure Container Apps)
# -----------------------------------------------------------------------------
def _emit_bootstrap_telemetry_burst(domain_key: str | None = None) -> int:
    """Peuple immédiatement les 30 véhicules du domaine dans Cosmos DB et Event Hubs."""
    profile = _read_domain_profile_sync()
    if not domain_key:
        domain_key = str(profile.get("domain_key") or "FRET").upper()
    prefix_override = str(profile.get("vehicle_prefix") or "").strip() or None

    raw_fleet = build_domain_fleet(domain_key, count=30)
    vehicles = [
        {
            "vehicle_id": (
                f"{prefix_override.upper()}-{idx:02d}"
                if prefix_override
                else v["truck_id"]
            ),
            "driver_token": v["driver_token"],
            "axis": v["axis"],
            "warehouse_id": v["warehouse_id"],
            "priority": v["priority"],
            "cargo": v["cargo_type"],
            "latitude": v["lat"],
            "longitude": v["lng"],
            "route_points": (
                [[float(p[0]), float(p[1])] for p in v["waypoints"]]
                if isinstance(v.get("waypoints"), list)
                else [[v["lat"], v["lng"]], [v["end"][0], v["end"][1]]]
            ),
            "progress": float(v.get("progress", 0.3)),
        }
        for idx, v in enumerate(raw_fleet, 1)
    ] or generate_initial_30_vehicles(domain_key, prefix_override)
    now_iso = datetime.now(UTC).isoformat()
    now_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")

    container = _get_cosmos_container()
    if container is not None:
        for v in vehicles:
            try:
                container.upsert_item(
                    {
                        "id": v["vehicle_id"],
                        "truck_id": v["vehicle_id"],
                        "driver_token": v["driver_token"],
                        "axis": v["axis"],
                        "warehouse_id": v["warehouse_id"],
                        "priority": v["priority"],
                        "cargo": v["cargo"],
                        "cargo_type": v["cargo"],
                        "domain_key": domain_key,
                        "latitude": v["latitude"],
                        "longitude": v["longitude"],
                        "route_points": v["route_points"],
                        "progress_pct": round(v["progress"] * 100, 1),
                        "delay": 0,
                        "delay_minutes": 0,
                        "cost": 0.0,
                        "cost_eur": 0.0,
                        "requires_human": False,
                        "requires_hitl": False,
                        "status": "NOMINAL",
                        "incident_reason": "RAS",
                        "timestamp": now_iso,
                        "last_signal_at": now_iso,
                    }
                )
            except Exception as err:  # noqa: BLE001
                logger.debug(f"Seed Cosmos ignoré pour {v['vehicle_id']} : {err}")

    conn_str = os.getenv("FABRIC_EVENTSTREAM_CONNECTION_STRING") or os.getenv(
        "FABRIC_CONSUMER_CONNECTION_STRING"
    )
    hub_name = os.getenv("FABRIC_EVENTSTREAM_NAME") or os.getenv(
        "FABRIC_CONSUMER_EVENTHUB_NAME"
    )
    if conn_str and hub_name:
        try:
            producer = EventHubProducerClient.from_connection_string(
                conn_str=conn_str, eventhub_name=hub_name
            )
            with producer:
                batch = producer.create_batch()
                for v in vehicles[:6]:
                    evt = {
                        "TruckId": v["vehicle_id"],
                        "DriverToken": v["driver_token"],
                        "CurrentAxis": v["axis"],
                        "WarehouseId": v["warehouse_id"],
                        "Priority": v["priority"],
                        "CargoType": v["cargo"],
                        "DomainKey": domain_key,
                        "Latitude": v["latitude"],
                        "Longitude": v["longitude"],
                        "RoutePoints": v["route_points"],
                        "ProgressPct": round(v["progress"] * 100, 1),
                        "DelayMinutes": 0,
                        "IncidentReason": "RAS",
                        "InitialEta": "18:00",
                        "DelayedEta": "18:00",
                        "Timestamp": now_str,
                    }
                    batch.add(EventData(json.dumps(evt, ensure_ascii=False)))
                producer.send_batch(batch)
        except Exception as err:  # noqa: BLE001
            logger.debug(f"Envoi Event Hubs bootstrap ignoré : {err}")

    return len(vehicles)


async def _restart_azure_container_app(
    token: str, sub_id: str, rg_name: str, app_name: str
) -> str:
    """Assure minReplicas=1 puis redémarre la révision active d'une Azure Container App."""
    base_url = (
        f"https://management.azure.com/subscriptions/{sub_id}"
        f"/resourceGroups/{rg_name}/providers/Microsoft.App/containerApps/{app_name}"
    )
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    async with httpx.AsyncClient(timeout=20.0) as client:
        patch_resp = await client.patch(
            f"{base_url}?api-version=2024-03-01",
            headers=headers,
            json={
                "properties": {
                    "template": {"scale": {"minReplicas": 1, "maxReplicas": 1}}
                }
            },
        )
        if patch_resp.status_code >= 400:
            return f"{app_name}: erreur scale ({patch_resp.status_code})"

        get_resp = await client.get(
            f"{base_url}?api-version=2024-03-01", headers=headers
        )
        if get_resp.status_code == 200:
            rev_name = (
                get_resp.json().get("properties", {}).get("latestReadyRevisionName")
            )
            if rev_name:
                await client.post(
                    f"{base_url}/revisions/{rev_name}/restart?api-version=2024-03-01",
                    headers=headers,
                )
                return f"{app_name}: révision {rev_name} relancée"

    return f"{app_name}: activé (1 réplica)"


# -----------------------------------------------------------------------------
# Endpoints API
# -----------------------------------------------------------------------------
@router.get("/api/config")
def get_public_config():
    return JSONResponse(
        {
            "azure_client_id": os.getenv("ENTRA_CLIENT_ID"),
            "azure_tenant_id": os.getenv("ENTRA_TENANT_ID"),
        }
    )


@router.get("/api/settings/domain")
async def get_domain_profile():
    profile = await asyncio.to_thread(_read_domain_profile_sync)
    return JSONResponse(profile)


@router.post("/api/settings/domain")
async def update_domain_profile(
    req: DomainProfileRequest,
    user: dict[str, Any] = Depends(_require_admin_user),  # noqa: B008
):
    payload = req.model_dump()
    purge_requested = bool(payload.pop("purge_previous_data", False))
    domain_key = str(payload.get("domain_key") or "FRET").upper().strip()
    payload["domain_key"] = domain_key
    payload["id"] = "DOMAIN_PROFILE"
    payload["updated_at"] = datetime.now(UTC).isoformat()

    deleted_count = 0
    if purge_requested:
        deleted_count = await asyncio.to_thread(_purge_operational_cosmos_data_sync)

    container = _get_cosmos_container()
    if container is not None:
        await asyncio.to_thread(container.upsert_item, payload)

    burst_count = 0
    if purge_requested:
        try:
            burst_count = await asyncio.to_thread(
                _emit_bootstrap_telemetry_burst, domain_key
            )
        except Exception as err:  # noqa: BLE001
            logger.warning(f"Bootstrap télémétrique post-purge ignoré : {err}")

    await manager.broadcast(
        {
            "type": "DOMAIN_PROFILE_UPDATED",
            "profile": payload,
            "purged": purge_requested,
            "deleted_count": deleted_count,
        }
    )
    return JSONResponse(
        {
            "status": "updated",
            "profile": payload,
            "purged": purge_requested,
            "deleted_count": deleted_count,
            "bootstrap_emitted": burst_count,
        }
    )


@router.post("/api/settings/domain/purge")
async def purge_domain_operational_data(
    user: dict[str, Any] = Depends(_require_admin_user),  # noqa: B008
):
    deleted_count = await asyncio.to_thread(_purge_operational_cosmos_data_sync)
    burst_count = 0
    try:
        burst_count = await asyncio.to_thread(_emit_bootstrap_telemetry_burst)
    except Exception as err:  # noqa: BLE001
        logger.warning(f"Bootstrap télémétrique post-purge ignoré : {err}")

    return JSONResponse(
        {
            "status": "purged",
            "deleted_count": deleted_count,
            "bootstrap_emitted": burst_count,
        }
    )


@router.get("/api/state")
async def get_persisted_state():
    hb = await asyncio.to_thread(_read_system_heartbeat_sync)
    active_model = normalize_model_name(str(hb.get("llm_model") or DEPLOYMENT_NAME))
    governance_meta = {
        "ai_enabled": bool(hb.get("ai_enabled", True)),
        "hitl_threshold_eur": float(hb.get("hitl_threshold_eur", 300.0)),
        "llm_model": active_model,
        "default_deployment": DEPLOYMENT_NAME,
        "llm_endpoint_verified": hb.get("llm_endpoint_verified"),
        "llm_latency_ms": hb.get("llm_latency_ms"),
        "llm_validated_at": hb.get("llm_validated_at"),
    }

    container = _get_cosmos_container()
    if container is not None:
        try:
            query = (
                "SELECT * FROM c WHERE "
                "(c.requires_human = true OR c.requires_hitl = true) "
                "AND NOT STARTSWITH(c.id, 'HIST-') "
                "AND NOT STARTSWITH(c.id, 'ROUTE-CACHE_') "
                "AND (NOT IS_DEFINED(c.type) OR (NOT STARTSWITH(c.type, 'HISTORY') AND c.type != 'ROUTE_CACHE'))"
            )
            items = await asyncio.to_thread(
                lambda: list(
                    container.query_items(
                        query=query, enable_cross_partition_query=True
                    )
                )
            )
            if items:
                items.sort(
                    key=lambda x: str(
                        x.get("last_signal_at") or x.get("timestamp") or ""
                    ),
                    reverse=True,
                )
                return JSONResponse(
                    {
                        "pending_arbitrations": items,
                        "llm_model": active_model,
                        "llm_endpoint_verified": hb.get("llm_endpoint_verified"),
                        "llm_latency_ms": hb.get("llm_latency_ms"),
                        "llm_validated_at": hb.get("llm_validated_at"),
                        "governance": governance_meta,
                    }
                )
        except Exception as err:  # noqa: BLE001
            logger.warning(f"Repli Cosmos state_store sur /api/state : {err}")

    pending = await asyncio.to_thread(get_pending_hitl_dossiers)
    return JSONResponse(
        {
            "pending_arbitrations": pending,
            "llm_model": active_model,
            "llm_endpoint_verified": hb.get("llm_endpoint_verified"),
            "llm_latency_ms": hb.get("llm_latency_ms"),
            "llm_validated_at": hb.get("llm_validated_at"),
            "governance": governance_meta,
        }
    )


@router.post("/api/settings/model")
async def update_and_validate_llm_model(
    req: ModelUpdateRequest,
    user: dict[str, Any] = Depends(_require_admin_user),  # noqa: B008
):
    check = await validate_llm_deployment(req.model_name)
    if not check.get("valid"):
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Validation Canary échouée : l'ancien modèle reste actif.",
                "reason": check.get("error", "Déploiement inaccessible ou invalide."),
            },
        )

    validated_at = datetime.now(UTC).isoformat()
    updated_by = (
        user.get("preferred_username")
        or user.get("email")
        or user.get("name")
        or "admin"
    )

    await asyncio.to_thread(
        _upsert_system_heartbeat_sync,
        {
            "llm_model": check["model"],
            "llm_endpoint_verified": check["endpoint_used"],
            "llm_latency_ms": check["latency_ms"],
            "llm_validated_at": validated_at,
            "llm_updated_by": updated_by,
        },
    )

    logger.info(
        f"✅ Modèle LLM validé et activé : {check['model']} ({check['latency_ms']} ms) par {updated_by}"
    )
    return JSONResponse(
        {
            "status": "validated",
            "model": check["model"],
            "endpoint_used": check["endpoint_used"],
            "latency_ms": check["latency_ms"],
            "tokens_used": check.get("tokens_used", 0),
            "validated_at": validated_at,
        }
    )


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
            logger.warning(f"Repli Cosmos state_store sur /api/hitl/history : {err}")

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
                or DEPLOYMENT_NAME
            )
            consolidated: list[dict[str, Any]] = []
            seen_keys: set[str] = set()

            for doc in raw_items:
                t_id = str(doc.get("truck_id") or doc.get("id") or "")
                if not t_id or t_id.startswith(
                    ("SYSTEM", "RBAC", "ROUTE-CACHE_", "DOMAIN")
                ):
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

                raw_p = doc.get("prompt_tokens")
                raw_c = doc.get("completion_tokens")
                p_tok = int(raw_p) if raw_p is not None else 0
                c_tok = int(raw_c) if raw_c is not None else 0
                raw_t = doc.get("total_tokens")
                t_tok = int(raw_t) if raw_t is not None else (p_tok + c_tok)
                doc_type = str(doc.get("type") or "")
                req_hitl = (
                    True
                    if doc_type == "HISTORY_HITL"
                    else bool(doc.get("requires_hitl") or doc.get("requires_human"))
                )

                consolidated.append(
                    {
                        "id": doc.get("id"),
                        "truck_id": t_id,
                        "driver_token": doc.get("driver_token") or "--",
                        "axis": doc.get("axis") or "",
                        "warehouse_id": doc.get("warehouse_id") or "",
                        "incident_reason": doc.get("incident_reason") or "",
                        "priority": int(doc.get("priority") or 1),
                        "delay_minutes": int(
                            doc.get("delay_minutes") or doc.get("delay") or 0
                        ),
                        "cost_eur": float(
                            doc.get("cost_eur") or doc.get("cost") or 0.0
                        ),
                        "eta_breakdown": doc.get("eta_breakdown") or "",
                        "decision": doc.get("decision")
                        or doc.get("arbitration_summary")
                        or "",
                        "llm_prompt_sent": doc.get("llm_prompt_sent") or "",
                        "llm_raw_response": doc.get("llm_raw_response") or "",
                        "llm_latency_ms": int(doc.get("llm_latency_ms") or 0),
                        "llm_endpoint_used": doc.get("llm_endpoint_used")
                        or "Foundry / APIM",
                        "compliance_audit": doc.get("compliance_audit") or None,
                        "model_name": doc.get("model_name") or default_model,
                        "prompt_tokens": p_tok,
                        "completion_tokens": c_tok,
                        "total_tokens": t_tok,
                        "requires_hitl": req_hitl,
                        "iso_time": iso_ts or datetime.now(UTC).isoformat(),
                        "timestamp": iso_ts or datetime.now(UTC).isoformat(),
                    }
                )

            return JSONResponse(consolidated)
        except Exception as err:  # noqa: BLE001
            logger.warning(f"Repli Cosmos state_store sur /api/usage/history : {err}")

    usage_list = await asyncio.to_thread(get_token_usage_history)
    return JSONResponse(usage_list)

@router.post("/api/tts")
async def local_tts_endpoint(req: LocalTtsRequest):
    if not piper_voice:
        return JSONResponse(
            {
                "error": "Modèle vocal Piper non initialisé dans le conteneur (vérifiez models/fr_siwis.onnx)."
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
    if req.choice not in ("approve", "postpone"):
        return JSONResponse(
            {
                "status": "error",
                "detail": "Choix invalide (approve ou postpone attendu).",
            },
            status_code=400,
        )

    now_iso = datetime.now(UTC).isoformat()
    stored_dossier = await asyncio.to_thread(
        resolve_hitl_dossier, req.event_id, req.choice
    )
    dossier: dict[str, Any] = dict(stored_dossier) if stored_dossier else {}

    container = _get_cosmos_container()
    truck_id = (
        req.truck_id
        or dossier.get("truck_id")
        or (req.event_id.split("-")[1] if req.event_id.startswith("EVT-") else "TRUCK")
    )

    existing_truck: dict[str, Any] = {}
    if container is not None and truck_id:
        try:
            existing_truck = await asyncio.to_thread(
                lambda: container.read_item(item=truck_id, partition_key=truck_id)
            )
        except Exception:  # noqa: BLE001
            existing_truck = {}

    if not dossier and not existing_truck and not req.truck_id:
        return JSONResponse({"status": "not_found"}, status_code=404)

    axis = (
        req.axis
        or dossier.get("axis")
        or existing_truck.get("axis")
        or "Axe non spécifié"
    )
    cargo_type = (
        req.cargo_type
        or dossier.get("cargo_type")
        or existing_truck.get("cargo_type")
        or existing_truck.get("cargo")
        or "Fret standard"
    )
    incident_reason = (
        req.incident_reason
        or dossier.get("incident_reason")
        or dossier.get("incident")
        or existing_truck.get("incident_reason")
        or existing_truck.get("incident")
        or "Incident critique"
    )
    driver_voice = (
        req.driver_voice_transcript
        or dossier.get("driver_voice_transcript")
        or existing_truck.get("driver_voice_transcript")
        or ""
    )
    warehouse_note = (
        req.warehouse_text_note
        or dossier.get("warehouse_text_note")
        or existing_truck.get("warehouse_text_note")
        or ""
    )
    priority = (
        req.priority
        if req.priority is not None
        else int(dossier.get("priority") or existing_truck.get("priority") or 2)
    )
    delay_minutes = (
        req.delay_minutes
        if req.delay_minutes is not None
        else int(
            dossier.get("delay_minutes")
            or dossier.get("delay")
            or existing_truck.get("delay_minutes")
            or existing_truck.get("delay")
            or 0
        )
    )
    cost_eur = (
        req.cost_eur
        if req.cost_eur is not None
        else float(
            dossier.get("cost_eur")
            or dossier.get("cost")
            or existing_truck.get("cost_eur")
            or existing_truck.get("cost")
            or 0.0
        )
    )
    license_plate = (
        req.license_plate
        or dossier.get("license_plate")
        or existing_truck.get("license_plate")
        or "XX-000-XX"
    )
    driver_token = (
        req.driver_token
        or dossier.get("driver_token")
        or existing_truck.get("driver_token")
        or "DRV-TOKEN"
    )
    alert_timestamp = (
        req.alert_timestamp
        or dossier.get("alert_timestamp")
        or dossier.get("timestamp")
        or existing_truck.get("alert_timestamp")
        or existing_truck.get("timestamp")
        or now_iso
    )
    projected_eta = (
        req.projected_eta
        or dossier.get("projected_eta")
        or existing_truck.get("projected_eta")
        or ""
    )

    raw_summary = (
        req.decision_summary
        or dossier.get("decision_summary")
        or dossier.get("decision")
        or existing_truck.get("decision")
        or existing_truck.get("arbitration_summary")
        or ""
    ).strip()

    if not raw_summary or raw_summary.startswith("Dossier résolu manuellement"):
        decision_summary = (
            f"Retard de +{delay_minutes} min sur {axis} ({cargo_type}). "
            f"Motif : {incident_reason}. Impact SLA estimé à {cost_eur:.0f} €."
        )
    else:
        decision_summary = raw_summary

    history_id = f"HIST-HITL-{uuid.uuid4().hex[:10]}"

    if container is not None:
        try:
            history_doc = {
                "id": history_id,
                "type": "HISTORY_HITL",
                "event_id": req.event_id,
                "truck_id": truck_id,
                "license_plate": license_plate,
                "driver_token": driver_token,
                "axis": axis,
                "cargo_type": cargo_type,
                "priority": priority,
                "delay": delay_minutes,
                "delay_minutes": delay_minutes,
                "cost": cost_eur,
                "cost_eur": cost_eur,
                "choice": req.choice,
                "incident_reason": incident_reason,
                "driver_voice_transcript": driver_voice,
                "warehouse_text_note": warehouse_note,
                "decision_summary": decision_summary,
                "decision": decision_summary,
                "alert_timestamp": alert_timestamp,
                "projected_eta": projected_eta,
                "eta_breakdown": existing_truck.get("eta_breakdown")
                or dossier.get("eta_breakdown")
                or "",
                "resolved_at": now_iso,
                "timestamp": now_iso,
            }
            await asyncio.to_thread(container.upsert_item, history_doc)

            if existing_truck:
                existing_truck["requires_human"] = False
                existing_truck["requires_hitl"] = False
                existing_truck["hitl_resolved"] = True
                existing_truck["status"] = "RESOLVED"
                existing_truck["delay"] = 0
                existing_truck["delay_minutes"] = 0
                existing_truck["cost"] = 0.0
                existing_truck["cost_eur"] = 0.0
                existing_truck["decision"] = decision_summary
                existing_truck["last_resolved_choice"] = req.choice
                existing_truck["timestamp"] = now_iso
                existing_truck["last_signal_at"] = now_iso
                await asyncio.to_thread(container.upsert_item, existing_truck)
        except Exception as err:  # noqa: BLE001
            logger.error(f"❌ Erreur persistance HITL dans Cosmos DB : {err}")

    decision_label = "HUMAN_APPROVED" if req.choice == "approve" else "HUMAN_POSTPONED"
    operator_note = (
        f"[VALIDATION EXPLOITANT : SURCOÛT {cost_eur:.0f} € ACCEPTÉ] {decision_summary}"
        if req.choice == "approve"
        else f"[REPORT EXPLOITANT : 0 €] {decision_summary}"
    )

    await asyncio.to_thread(
        auditer_decision_agent,
        truck_id=truck_id,
        driver_name=driver_token,
        delay_minutes=delay_minutes,
        incident_reason=f"[P{priority}] {incident_reason}",
        prompt_tokens=0,
        completion_tokens=0,
        decision_agent=decision_label,
        justification=operator_note,
    )
    return JSONResponse(
        {
            "status": "ok",
            "history_id": history_id,
            "truck_id": truck_id,
            "decision_logged": decision_label,
            "decision_summary": decision_summary,
        }
    )


@router.post("/api/system/restart-pipeline")
async def restart_full_pipeline():
    actions_report: list[str] = []
    now_iso = datetime.now(UTC).isoformat()

    container = _get_cosmos_container()
    if container is not None:
        try:
            await asyncio.to_thread(
                container.upsert_item,
                {
                    "id": "SYSTEM_AI_CONFIG",
                    "truck_id": "SYSTEM_AI_CONFIG",
                    "enabled": True,
                    "allowed_priorities": [1, 2, 3],
                    "updated_at": now_iso,
                },
            )
            actions_report.append("Gouvernance IA réactivée (P1, P2, P3)")
        except Exception as exc:  # noqa: BLE001
            actions_report.append(f"Config Cosmos DB : {exc}")

    sub_id = os.getenv("AZURE_SUBSCRIPTION_ID")
    rg_name = os.getenv("AZURE_RESOURCE_GROUP", "rg-tourcontrole-prod")

    if sub_id:
        try:
            credential = DefaultAzureCredential()
            arm_token = await asyncio.to_thread(
                lambda: (
                    credential.get_token("https://management.azure.com/.default").token
                )
            )
            for worker in ("worker-simulateur", "worker-agent-ia"):
                status_msg = await _restart_azure_container_app(
                    arm_token, sub_id, rg_name, worker
                )
                actions_report.append(status_msg)
        except Exception as exc:  # noqa: BLE001
            actions_report.append(f"Redémarrage Azure ARM partiel : {exc}")
    else:
        actions_report.append(
            "AZURE_SUBSCRIPTION_ID non défini : redémarrage des révisions ARM ignoré."
        )

    try:
        sent_count = await asyncio.to_thread(_emit_bootstrap_telemetry_burst)
        if sent_count > 0:
            actions_report.append(
                f"{sent_count} trames de démarrage injectées dans Event Hubs"
            )
    except Exception as exc:  # noqa: BLE001
        actions_report.append(f"Event Hubs : {exc}")

    return JSONResponse(
        {
            "status": "success",
            "message": "Pipeline Cloud relancé.",
            "details": actions_report,
        }
    )


@router.post("/api/simulate/custom-truck")
async def simulate_custom_truck_endpoint(
    req: CustomTruckSimulationRequest,
    user: dict = Depends(verify_azure_token),  # noqa: B008
):
    operator_name = (
        user.get("preferred_username") or user.get("name") or user.get("sub") or "Admin"
    )
    print(f"🔒 Injection certifiée par : {operator_name} pour {req.truck_id}")

    data = req.model_dump() if hasattr(req, "model_dump") else req.dict()
    data["TruckId"] = data["truck_id"]
    data["LicensePlate"] = data.get("license_plate", "XX-000-XX")
    data["DriverToken"] = data["driver_token"]
    data["CurrentAxis"] = data["axis"]
    raw_wh = str(data.get("warehouse_id") or "").strip()
    raw_dest = str(data.get("destination") or "").strip()
    resolved_wh = (
        raw_wh if (raw_wh and raw_wh != "WH-GEN") else (raw_dest or raw_wh or "WH-GEN")
    ).upper()
    data["WarehouseId"] = resolved_wh
    data["warehouse_id"] = resolved_wh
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
    hb_state = await asyncio.to_thread(_read_system_heartbeat_sync)
    domain_state = await asyncio.to_thread(_read_domain_profile_sync)
    default_model = normalize_model_name(
        str(hb_state.get("llm_model") or DEPLOYMENT_NAME)
    )
    data["selected_model"] = default_model
    data["domain_key"] = str(domain_state.get("domain_key") or "FRET").upper()
    data["sla_matrix"] = domain_state.get("sla_matrix") or {}
    data["depots"] = domain_state.get("depots") or []

    payload: dict[str, Any] = {
        "id": event_id,
        "timestamp": now_str,
        "last_signal_at": now_str,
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
        "warehouse_id": data["WarehouseId"],
        "eta": req.delayed_eta,
        "eta_initial": req.initial_eta,
        "eta_calculated": req.delayed_eta,
        "delayed_eta": req.delayed_eta,
        "projected_eta": None,
        "eta_breakdown": "",
        "route_points": None,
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
        payload.get("eta_calculated") or payload.get("delayed_eta") or req.delayed_eta
    )

    payload["last_signal_at"] = now_str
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
                "last_signal_at": now_str,
                "latitude": req.latitude,
                "longitude": req.longitude,
                "priority": req.priority,
                "cargo": req.cargo_type,
                "cargo_type": req.cargo_type,
                "axis": req.axis,
                "delay_minutes": req.delay_minutes,
                "delay": req.delay_minutes,
                "warehouse_id": data["WarehouseId"],
                "eta": eta_val,
                "eta_calculated": eta_val,
                "delayed_eta": eta_val,
                "projected_eta": payload.get("projected_eta") or now_str,
                "eta_breakdown": payload.get("eta_breakdown") or "",
                "route_points": payload.get("route_points"),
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
                    "driver_token": req.driver_token,
                    "axis": req.axis,
                    "warehouse_id": resolved_wh,
                    "incident_reason": req.incident_reason,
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
                    "llm_prompt_sent": str(payload.get("llm_prompt_sent") or ""),
                    "llm_raw_response": str(payload.get("llm_raw_response") or decision_txt),
                    "llm_latency_ms": int(payload.get("llm_latency_ms") or 0),
                    "llm_endpoint_used": str(payload.get("llm_endpoint_used") or "Foundry / APIM"),
                    "compliance_audit": payload.get("compliance_audit") or {},
                    "priority": req.priority,
                    "delay_minutes": req.delay_minutes,
                    "eta": eta_val,
                    "eta_calculated": eta_val,
                    "delayed_eta": eta_val,
                    "eta_breakdown": payload.get("eta_breakdown") or "",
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
async def save_role_endpoint(
    req: RbacAssignmentRequest,
    user: dict[str, Any] = Depends(_require_admin_user),  # noqa: B008
):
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
async def delete_role_endpoint(
    identifier: str,
    user: dict[str, Any] = Depends(_require_admin_user),  # noqa: B008
):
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