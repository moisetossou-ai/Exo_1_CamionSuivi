import os
import sys

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import asyncio
import logging
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from api.routes import manager, router
from services.amqp_listener import get_fabric_listener_task
from state_store import init_state_store

load_dotenv(override=True)
logger = logging.getLogger("ControlTower-API")

# Récupération des variables Entra ID injectées par GitHub Actions
ENTRA_CLIENT_ID = os.getenv("ENTRA_CLIENT_ID")
ENTRA_TENANT_ID = os.getenv("ENTRA_TENANT_ID")

# -----------------------------------------------------------------------------
# Cycle de vie et initialisation de l'application FastAPI
# -----------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_state_store()
    
    # Injection des dépendances pour la tâche d'écoute
    fabric_listener_task = get_fabric_listener_task(manager)
    task = asyncio.create_task(fabric_listener_task())
    
    yield
    
    task.cancel()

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
    eventhub_name = os.getenv("FABRIC_CONSUMER_EVENTHUB_NAME") or os.getenv("FABRIC_EVENTSTREAM_NAME")
    consumer_group = os.getenv("FABRIC_CONSUMER_GROUP", "$Default")
    return {"status": "ok", "hub": eventhub_name, "group": consumer_group}

@app.get("/api/auth-config")
def get_auth_config():
    """
    Transmet la configuration Entra ID dynamique au frontend MSAL.js
    Évite de hardcoder le Client ID ou le Tenant ID côté client.
    """
    return {
        "clientId": ENTRA_CLIENT_ID,
        "authority": f"https://login.microsoftonline.com/{ENTRA_TENANT_ID}" if ENTRA_TENANT_ID else None
    }