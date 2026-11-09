from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime
from typing import Any

from azure.cosmos import CosmosClient
from azure.eventhub.aio import EventHubConsumerClient
from dotenv import load_dotenv
from openai import AzureOpenAI

load_dotenv(override=True)

# =============================================================================
# CONFIGURATIONS
# =============================================================================
# 1. Zero-Trust APIM & Azure OpenAI
APIM_ENDPOINT = os.getenv("AZURE_APIM_ENDPOINT")
DEPLOYMENT_NAME = os.getenv("AZURE_OPENAI_DEPLOYMENT")
API_VERSION = os.getenv("AZURE_OPENAI_API_VERSION", "2024-08-01-preview")
SUBSCRIPTION_KEY = os.getenv("AZURE_APIM_SUBSCRIPTION_KEY")

# 2. Microsoft Fabric Eventstream (Entrée)
CONNECTION_STR = os.getenv("FABRIC_CONSUMER_CONNECTION_STRING") or os.getenv("FABRIC_EVENTSTREAM_CONNECTION_STRING")
EVENTHUB_NAME = os.getenv("FABRIC_CONSUMER_EVENTHUB_NAME") or os.getenv("FABRIC_EVENTSTREAM_NAME")
CONSUMER_GROUP = os.getenv("FABRIC_CONSUMER_GROUP", "$Default")

# 3. Azure Cosmos DB (Sortie / État de la carte)
COSMOS_ENDPOINT = os.getenv("COSMOS_ENDPOINT")
COSMOS_KEY = os.getenv("COSMOS_KEY")
COSMOS_DATABASE = os.getenv("COSMOS_DATABASE", "TourDeControleDB")
COSMOS_CONTAINER = os.getenv("COSMOS_CONTAINER", "production_state")

# =============================================================================
# INITIALISATION DES CLIENTS
# =============================================================================
container_client = None
if COSMOS_ENDPOINT and COSMOS_KEY:
    try:
        cosmos_client = CosmosClient(COSMOS_ENDPOINT, credential=COSMOS_KEY)
        db_client = cosmos_client.get_database_client(COSMOS_DATABASE)
        container_client = db_client.get_container_client(COSMOS_CONTAINER)
        print(f"✅ Connecté à Cosmos DB : {COSMOS_DATABASE}/{COSMOS_CONTAINER}")
    except Exception as e:  # noqa: BLE001
        print(f"⚠️ Cosmos DB non initialisé (les écritures seront ignorées) : {e}")

def get_openai_client() -> AzureOpenAI:
    return AzureOpenAI(
        azure_endpoint=APIM_ENDPOINT,
        api_key=SUBSCRIPTION_KEY,
        api_version=API_VERSION,
        default_headers={"Ocp-Apim-Subscription-Key": SUBSCRIPTION_KEY},
    )

def evaluate_and_arbitrate(event_data: dict[str, Any]) -> dict[str, Any]:
    """Règles métier & FinOps (Appel synchrone à exécuter dans un thread)"""
    delay = event_data.get("DelayMinutes", 0)
    truck_id = event_data.get("TruckId", "INCONNU")
    driver = event_data.get("DriverToken", "Chauffeur")
    incident = event_data.get("IncidentReason", "RAS")
    axis = event_data.get("CurrentAxis", "Axe standard")
    warehouse = event_data.get("WarehouseId", "WH-GEN")
    delayed_eta = event_data.get("DelayedEta", "--:--")

    if delay <= 15:
        cost = 0
    elif delay <= 60:
        cost = 80
    else:
        cost = 250

    requires_hitl = cost > 200

    prompt = f"""Tu es un superviseur logistique IA connecté à Microsoft Fabric Real-Time Intelligence.
Voici un incident télématique reçu en streaming :
- Camion : {truck_id} (Token: {driver})
- Axe : {axis}
- Motif : {incident}
- Retard constaté : +{delay} minutes (Nouvelle ETA : {delayed_eta})
- Entrepôt destinataire : {warehouse}
- Coût financier estimé du décalage : {cost} € (Seuil critique HITL = 200 €)

Rédige une décision claire et structurée :
1. Diagnostic et impact immédiat.
2. Action prise (Replanification de quai, avertissement client).
3. Statut de gouvernance : {"🚨 ALERTE HITL REQUISE (Coût supérieur à 200 €)" if requires_hitl else "✅ VALIDATION AUTONOME (Coût sous contrôle)"}.
"""

    client = get_openai_client()
    response = client.chat.completions.create(
        model=DEPLOYMENT_NAME,
        messages=[
            {"role": "system", "content": "Tu es un agent d'arbitrage de transport autonome et concis."},
            {"role": "user", "content": prompt},
        ],
        max_completion_tokens=800,
    )

    return {
        "requires_human": requires_hitl,
        "cost": cost,
        "decision": response.choices[0].message.content,
    }

async def on_event(partition_context, event):
    """Callback déclenché à chaque trame GPS reçue de Fabric Eventstream"""
    raw_body = event.body_as_str(encoding="UTF-8")
    try:
        data = json.loads(raw_body)
    except Exception:  # noqa: BLE001
        data = {"raw": raw_body}

    truck_id = data.get("TruckId", "INCONNU")
    delay = data.get("DelayMinutes", 0)

    # 1. Arbitrage IA uniquement en cas d'anomalie
    ai_res = None
    if delay > 0:
        print(f"\n🤖 [AGENT] Analyse de l'incident pour {truck_id} (+{delay} min)...")
        try:
            # Exécution non-bloquante pour ne pas figer le flux streaming
            ai_res = await asyncio.to_thread(evaluate_and_arbitrate, data)
            label = "HITL 🔴" if ai_res["requires_human"] else "AUTO 🟢"
            print(f"   => Décision générée : {label} (Coût estimé: {ai_res['cost']}€)")
        except Exception as e:  # noqa: BLE001
            print(f"❌ Erreur lors de l'appel Agentique : {e}")

    # 2. Modélisation de l'état du camion (Map State)
    document = {
        "id": truck_id, # Clé primaire (écrase l'ancienne position lors du Upsert)
        "truck_id": truck_id,
        "timestamp": data.get("Timestamp", datetime.now(UTC).isoformat()),
        "latitude": data.get("Latitude", 0.0),
        "longitude": data.get("Longitude", 0.0),
        "priority": data.get("Priority", 1),
        "cargo": data.get("CargoType", ""),
        "axis": data.get("CurrentAxis", ""),
        "delay_minutes": delay,
        "incident_reason": data.get("IncidentReason", "RAS"),
        "requires_human": ai_res["requires_human"] if ai_res else False,
        "cost_eur": ai_res["cost"] if ai_res else 0,
        "decision": ai_res["decision"] if ai_res else "Trafic nominal. RAS.",
    }

    # 3. Persistance dans Cosmos DB
    if container_client:
        try:
            # Exécution non-bloquante de la requête HTTP vers Cosmos
            await asyncio.to_thread(container_client.upsert_item, document)
            print(f"💾 [COSMOS] État mis à jour pour {truck_id} (Lat: {document['latitude']}, Lng: {document['longitude']})")
        except Exception as e:  # noqa: BLE001
            print(f"❌ [COSMOS] Échec de l'enregistrement pour {truck_id} : {e}")

    # 4. Validation de la lecture sur l'Event Hub
    await partition_context.update_checkpoint(event)

async def main():
    if not CONNECTION_STR or not EVENTHUB_NAME:
        print("❌ ERREUR : Chaîne de connexion Event Hub manquante.")
        return

    print(f"🎧 Agent Consommateur connecté au Hub : {EVENTHUB_NAME}")
    print("   En attente des trames télématiques...\n")

    client = EventHubConsumerClient.from_connection_string(
        conn_str=CONNECTION_STR,
        consumer_group=CONSUMER_GROUP,
        eventhub_name=EVENTHUB_NAME,
    )

    async with client:
        await client.receive(on_event=on_event, starting_position="-1")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n🛑 Arrêt du Consommateur Agentique.")
