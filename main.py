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

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from api.routes import router  # noqa: E402
from state_store import init_state_store  # noqa: E402

load_dotenv(override=True)
logger = logging.getLogger("ControlTower-API")

# Récupération des variables Entra ID injectées par GitHub Actions
ENTRA_CLIENT_ID = os.getenv("ENTRA_CLIENT_ID")
ENTRA_TENANT_ID = os.getenv("ENTRA_TENANT_ID")

# -----------------------------------------------------------------------------
# Configuration Cosmos DB (Nouvelle source de vérité pour le temps réel)
# -----------------------------------------------------------------------------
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


# -----------------------------------------------------------------------------
# Cycle de vie et initialisation de l'application FastAPI
# -----------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_state_store()
    yield


app = FastAPI(
    title="Tour de Contrôle Logistique - Enterprise Edition", lifespan=lifespan
)

# Configuration CORS assouplie pour supporter les URLs dynamiques d'Azure Container Apps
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
    eventhub_name = os.getenv("FABRIC_CONSUMER_EVENTHUB_NAME") or os.getenv(
        "FABRIC_EVENTSTREAM_NAME"
    )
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
    """Récupère l'état instantané des camions et enregistre le Heartbeat de présence UI."""
    if not container:
        raise HTTPException(
            status_code=500, detail="Base de données Cosmos DB non connectée."
        )

    try:
        # 1. Enregistrement du signal de vie (Heartbeat) pour autoriser l'IA dans le worker
        container.upsert_item(
            {
                "id": "SYSTEM_HEARTBEAT",
                "last_seen_epoch": datetime.now(UTC).timestamp(),
                "ai_enabled": True,
            }
        )

        # 2. Lecture stricte des camions (exclusion des documents système et RBAC)
        query = (
            "SELECT * FROM c WHERE IS_DEFINED(c.truck_id) "
            "AND c.truck_id != 'undefined' "
            "AND NOT STARTSWITH(c.id, 'RBAC') "
            "AND NOT STARTSWITH(c.id, 'SYSTEM')"
        )
        items = list(
            container.query_items(query=query, enable_cross_partition_query=True)
        )
        return {"status": "success", "count": len(items), "trucks": items}
    except exceptions.CosmosHttpResponseError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/api/auth-config")
def get_auth_config():
    """
    Transmet la configuration Entra ID dynamique au frontend MSAL.js.
    Évite de hardcoder le Client ID ou le Tenant ID côté client.
    """
    return {
        "clientId": ENTRA_CLIENT_ID,
        "authority": f"https://login.microsoftonline.com/{ENTRA_TENANT_ID}"
        if ENTRA_TENANT_ID
        else None,
    }
