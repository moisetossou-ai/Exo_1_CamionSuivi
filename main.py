from __future__ import annotations

import logging
import os
import sys
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from azure.cosmos import CosmosClient, exceptions
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from api.routes import router
from state_store import init_state_store

load_dotenv(override=True)
logger = logging.getLogger("ControlTower-API")

ENTRA_CLIENT_ID = os.getenv("ENTRA_CLIENT_ID")
ENTRA_TENANT_ID = os.getenv("ENTRA_TENANT_ID")

COSMOS_ENDPOINT = os.getenv("COSMOS_ENDPOINT")
COSMOS_KEY = os.getenv("COSMOS_KEY")
DB_NAME = os.getenv("COSMOS_DATABASE", "TourDeControleDB")
CONTAINER_NAME = os.getenv("COSMOS_CONTAINER", "production_state")

cosmos_client = None
container = None

if COSMOS_ENDPOINT and COSMOS_KEY:
    try:
        cosmos_client = CosmosClient(COSMOS_ENDPOINT, credential=COSMOS_KEY)
        db = cosmos_client.get_database_client(DB_NAME)
        container = db.get_container_client(CONTAINER_NAME)
        logger.info(f"✅ Connecté à Cosmos DB : {DB_NAME}/{CONTAINER_NAME}")
    except exceptions.CosmosHttpResponseError as e:
        logger.error(f"❌ Erreur HTTP Cosmos DB : {e}")
    except Exception as e:  # noqa: BLE001
        logger.error(f"❌ Erreur inattendue Cosmos DB : {e}")

class HitlResolvePayload(BaseModel):
    event_id: str | None = None
    truck_id: str | None = None
    choice: str

class AiTogglePayload(BaseModel):
    enabled: bool
    allowed_priorities: list[int] | None = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_state_store()
    yield

app = FastAPI(
    title="Tour de Contrôle Logistique - Enterprise Edition", lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/css", StaticFiles(directory="css"), name="css")
app.mount("/js", StaticFiles(directory="js"), name="js")

app.include_router(router)

@app.get("/")
def get_dashboard():
    return FileResponse("index.html")

@app.get("/health")
def health():
    eventhub_name = os.getenv("FABRIC_CONSUMER_EVENTHUB_NAME") or os.getenv("FABRIC_EVENTSTREAM_NAME")
    consumer_group = os.getenv("FABRIC_CONSUMER_GROUP", "$Default")
    cosmos_status = "connected" if container else "disconnected"
    return {
        "status": "ok",
        "hub": eventhub_name,
        "group": consumer_group,
        "cosmos_db": cosmos_status,
    }

@app.get("/api/fleet")
def get_fleet_state():
    if not container:
        raise HTTPException(status_code=500, detail="Cosmos DB non connecté.")

    try:
        # 1. Lecture de l'état actuel de l'IA (pour ne pas écraser le bouton Pause ni les priorités)
        ai_status = True
        allowed = [1, 2, 3]
        try:
            hb = container.read_item(item="SYSTEM_HEARTBEAT", partition_key="SYSTEM_HEARTBEAT")
            ai_status = hb.get("ai_enabled", True)
            allowed = hb.get("allowed_priorities", [1, 2, 3])
        except exceptions.CosmosResourceNotFoundError:
            pass

        # 2. Enregistrement du signal de vie AVEC la clé de partition "truck_id"
        container.upsert_item(
            {
                "id": "SYSTEM_HEARTBEAT",
                "truck_id": "SYSTEM_HEARTBEAT",
                "last_seen_epoch": datetime.now(UTC).timestamp(),
                "ai_enabled": ai_status,
                "allowed_priorities": allowed,
            }
        )

        query = (
            "SELECT * FROM c WHERE IS_DEFINED(c.truck_id) "
            "AND c.truck_id != 'undefined' "
            "AND NOT STARTSWITH(c.id, 'RBAC') "
            "AND NOT STARTSWITH(c.id, 'SYSTEM')"
        )
        items = list(container.query_items(query=query, enable_cross_partition_query=True))
        return {"status": "success", "count": len(items), "trucks": items}
    except exceptions.CosmosHttpResponseError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e

@app.post("/api/fleet/resolve-cosmos")
def resolve_truck_in_cosmos(payload: HitlResolvePayload):
    if not container or not payload.truck_id:
        return {"status": "ignored"}

    try:
        doc = container.read_item(item=payload.truck_id, partition_key=payload.truck_id)
        doc["requires_human"] = False
        doc["delay_minutes"] = 0
        doc["cost_eur"] = 0
        doc["incident_reason"] = "Arbitrage traité par l'exploitant"
        doc["decision"] = f"Dossier résolu manuellement ({payload.choice})."
        container.upsert_item(doc)
        return {"status": "resolved", "truck_id": payload.truck_id}
    except exceptions.CosmosHttpResponseError:
        return {"status": "not_found"}

@app.post("/api/ai-toggle")
def toggle_ai_analysis(payload: AiTogglePayload):
    if not container:
        return {"status": "disconnected"}

    try:
        # Récupération de l'existant pour ne pas écraser les priorités si le bouton Pause est cliqué seul
        existing_doc = {}
        try:
            existing_doc = container.read_item(item="SYSTEM_HEARTBEAT", partition_key="SYSTEM_HEARTBEAT")
        except exceptions.CosmosResourceNotFoundError:
            pass

        allowed = payload.allowed_priorities if payload.allowed_priorities is not None else existing_doc.get("allowed_priorities", [1, 2, 3])

        container.upsert_item(
            {
                "id": "SYSTEM_HEARTBEAT",
                "truck_id": "SYSTEM_HEARTBEAT",
                "last_seen_epoch": datetime.now(UTC).timestamp(),
                "ai_enabled": payload.enabled,
                "allowed_priorities": allowed,
            }
        )
        return {"status": "ok", "ai_enabled": payload.enabled, "allowed_priorities": allowed}
    except exceptions.CosmosHttpResponseError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e

@app.get("/api/auth-config")
def get_auth_config():
    return {
        "clientId": ENTRA_CLIENT_ID,
        "authority": f"https://login.microsoftonline.com/{ENTRA_TENANT_ID}" if ENTRA_TENANT_ID else None,
    }