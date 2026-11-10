from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import UTC, datetime
from typing import Any

from azure.cosmos import CosmosClient
from azure.eventhub.aio import EventHubConsumerClient
from dotenv import load_dotenv
from openai import AzureOpenAI

from agent_graph import logistics_agent_graph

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
CONNECTION_STR = os.getenv("FABRIC_CONSUMER_CONNECTION_STRING") or os.getenv(
    "FABRIC_EVENTSTREAM_CONNECTION_STRING"
)
EVENTHUB_NAME = os.getenv("FABRIC_CONSUMER_EVENTHUB_NAME") or os.getenv(
    "FABRIC_EVENTSTREAM_NAME"
)
CONSUMER_GROUP = os.getenv("FABRIC_CONSUMER_GROUP", "$Default")

# 3. Azure Cosmos DB (Sortie / État de la carte)
COSMOS_ENDPOINT = os.getenv("COSMOS_ENDPOINT")
COSMOS_KEY = os.getenv("COSMOS_KEY")
COSMOS_DATABASE = os.getenv("COSMOS_DATABASE", "TourDeControleDB")
COSMOS_CONTAINER = os.getenv("COSMOS_CONTAINER", "production_state")

# Mots-clés déclenchant systématiquement une analyse sémantique par l'IA
CRITICAL_KEYWORDS = {
    "accident",
    "panne",
    "crevaison",
    "température",
    "frigo",
    "chaine du froid",
    "barrage",
    "manifestation",
    "grève",
    "refus",
    "quai",
    "douane",
    "blessé",
    "incendie",
    "fuite",
    "vol",
    "urgence",
    "bloqué",
}

# Cache local pour la configuration IA
_AI_CONFIG_STATE: dict[str, Any] = {
    "last_check": 0.0,
    "is_active": True, 
    "allowed_priorities": [1, 2, 3] 
}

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


def get_ai_config() -> tuple[bool, list[int]]:
    """
    Récupère le statut du bouton Pause et les niveaux de priorité autorisés.
    La sécurité de déconnexion automatique (inactivité) a été retirée.
    """
    now = time.time()
    if now - float(_AI_CONFIG_STATE["last_check"]) < 10.0:
        return bool(_AI_CONFIG_STATE["is_active"]), _AI_CONFIG_STATE["allowed_priorities"]

    _AI_CONFIG_STATE["last_check"] = now
    if not container_client:
        return True, [1, 2, 3]

    try:
        hb = container_client.read_item(
            item="SYSTEM_HEARTBEAT", partition_key="SYSTEM_HEARTBEAT"
        )
        _AI_CONFIG_STATE["is_active"] = bool(hb.get("ai_enabled", True))
        _AI_CONFIG_STATE["allowed_priorities"] = hb.get("allowed_priorities", [1, 2, 3])
    except Exception as e:  # noqa: BLE001
        print(f"ℹ️ [COSMOS] Profil IA par défaut appliqué (aucun Heartbeat trouvé) : {e}")

    return bool(_AI_CONFIG_STATE["is_active"]), _AI_CONFIG_STATE["allowed_priorities"]


def should_trigger_llm(event_data: dict[str, Any]) -> tuple[bool, str, int]:
    """
    Filtre FinOps (Edge Gating) : Détermine si l'événement nécessite un appel LLM
    ou s'il peut être traité gratuitement par le moteur de règles (0 token).
    Retourne : (trigger_ai: bool, reason_or_decision: str, deterministic_cost: int)
    """
    delay = int(event_data.get("DelayMinutes") or event_data.get("delay_minutes") or 0)
    priority = int(event_data.get("Priority") or event_data.get("priority") or 1)
    incident = (
        str(event_data.get("IncidentReason") or event_data.get("incident_reason") or "RAS")
        .lower()
        .strip()
    )
    voice = (
        str(
            event_data.get("DriverVoiceTranscript")
            or event_data.get("driver_voice_transcript")
            or ""
        )
        .lower()
        .strip()
    )
    combined_text = f"{incident} {voice}"

    # 1. Détection de mots-clés critiques dans le motif ou la transcription vocale
    for kw in CRITICAL_KEYWORDS:
        if kw in combined_text:
            return True, f"Mot-clé critique détecté ('{kw}')", 250 if delay > 60 else 80

    # 2. Fret P3 (Sensible) : tolérance basse, appel IA dès 15 min de retard
    if priority >= 3 and delay >= 15:
        return (
            True,
            f"Fret P3 Sensible avec retard significatif (+{delay} min)",
            250 if delay > 60 else 80,
        )

    # 3. Fret P2 (Prioritaire) : déclenchement IA à partir de 30 min de retard
    if priority == 2 and delay >= 30:
        return (
            True,
            f"Fret P2 Prioritaire hors tolérance SLA (+{delay} min)",
            250 if delay > 60 else 80,
        )

    # 4. Fret P1 (Standard) : déclenchement IA uniquement sur retard critique (> 60 min)
    if delay > 60:
        return True, f"Retard critique dépassant le SLA standard (+{delay} min)", 250

    # --- CHEMIN COURT : RÉSOLUTION DÉTERMINISTE GRATUITE (0 TOKEN) ---
    if delay <= 15:
        msg_nominal = "Trafic nominal ou retard négligeable (<= 15 min). Validation automatique Rules Engine (0 token)."
        return False, msg_nominal, 0

    msg_modere = f"Retard modéré (+{delay} min) sur fret P{priority} sous le seuil d'escalade IA. Absorption automatique par la marge tampon SLA (0 token)."
    return False, msg_modere, 0



# === INTÉGRATION LANGGRAPH (RGPD + HISTORISATION KQL) ===

async def evaluate_and_arbitrate_async(event_data: dict[str, Any]) -> dict[str, Any]:
    """Exécute le graphe LangGraph complet (avec KQL et RSE) de manière asynchrone."""
    initial_state = {
        "truck_id": event_data.get("TruckId") or event_data.get("truck_id") or "INCONNU",
        "driver_token": event_data.get("DriverToken") or event_data.get("driver_token") or "--",
        "delay_minutes": int(event_data.get("DelayMinutes") or event_data.get("delay_minutes") or 0),
        "current_axis": event_data.get("CurrentAxis") or event_data.get("axis") or "Axe standard",
        "warehouse_id": event_data.get("WarehouseId") or event_data.get("warehouse_id") or "WH-GEN",
        "incident_reason": event_data.get("IncidentReason") or event_data.get("incident_reason") or "RAS",
        "priority": int(event_data.get("Priority") or event_data.get("priority") or 1),
        "cargo_type": event_data.get("CargoType") or event_data.get("cargo_type"),
        "driver_voice_transcript": event_data.get("DriverVoiceTranscript") or event_data.get("driver_voice_transcript"),
        "warehouse_text_note": event_data.get("WarehouseTextNote") or event_data.get("warehouse_text_note"),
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
    
    final_state = await logistics_agent_graph.ainvoke(initial_state)
    
    return {
        "requires_human": final_state.get("requires_hitl", False),
        "cost": final_state.get("effective_cost_eur", 0.0),
        "decision": final_state.get("arbitration_summary", "Arbitrage terminé."),
        "prompt_tokens": final_state.get("prompt_tokens", 0),
        "completion_tokens": final_state.get("completion_tokens", 0),
        "model_name": final_state.get("model_name") or DEPLOYMENT_NAME or "gpt-4o-mini",
    }



async def on_event(partition_context, event):
    """Callback déclenché à chaque trame GPS reçue de Fabric Eventstream"""
    raw_body = event.body_as_str(encoding="UTF-8")
    try:
        data = json.loads(raw_body)
    except Exception:  # noqa: BLE001
        data = {"raw": raw_body}

    truck_id = data.get("TruckId") or data.get("truck_id") or "INCONNU"
    if truck_id in {"INCONNU", "undefined"}:
        await partition_context.update_checkpoint(event)
        return

    delay = int(data.get("DelayMinutes") or data.get("delay_minutes") or 0)
    priority = int(data.get("Priority") or data.get("priority") or 1)

    # Récupération de l'état de la pause ET du filtre de priorité défini dans l'UI
    ai_active, allowed_priorities = await asyncio.to_thread(get_ai_config)

    trigger_ai = False
    filter_reason = ""
    rule_cost = 0

    if not ai_active:
        filter_reason = "⏸️ [PAUSE MANUELLE] L'IA a été désactivée par l'opérateur (0 token)."
    elif priority not in allowed_priorities:
        filter_reason = f"⏸️ [FILTRE PRIORITÉ] Véhicule P{priority} exclu par la configuration globale d'analyse (0 token)."
    else:
        # Filtrage FinOps normal (Edge Gating)
        trigger_ai, filter_reason, rule_cost = should_trigger_llm(data)

    ai_res = None
    if trigger_ai:
        print(
            f"\n🤖 [AGENT IA] Anomalie sérieuse sur {truck_id} (P{priority}, +{delay} min) -> {filter_reason}"
        )
        try:
            # Exécution non-bloquante pour ne pas figer le flux streaming
            ai_res = await evaluate_and_arbitrate_async(data)
            label = "HITL 🔴" if ai_res["requires_human"] else "AUTO 🟢"
            tot_tok = ai_res["prompt_tokens"] + ai_res["completion_tokens"]
            print(
                f"   => Décision IA : {label} (Coût: {ai_res['cost']}€ | Tokens: {tot_tok})"
            )
        except Exception as e:  # noqa: BLE001
            print(f"❌ Erreur lors de l'appel Agentique : {e}")
    else:
        print(
            f"⚡ [FINOPS 0-TOKEN] {truck_id} (P{priority}, +{delay} min) traité sans LLM -> {filter_reason}"
        )

    # 2. Modélisation de l'état du camion (Map State)
    document = {
        "id": truck_id,  # Clé primaire (écrase l'ancienne position lors du Upsert)
        "truck_id": truck_id,
        "license_plate": data.get("LicensePlate")
        or data.get("license_plate")
        or "XX-000-XX",
        "driver_token": data.get("DriverToken") or data.get("driver_token") or "--",
        "timestamp": data.get("Timestamp")
        or data.get("timestamp")
        or datetime.now(UTC).isoformat(),
        "latitude": data.get("Latitude") or data.get("latitude") or 0.0,
        "longitude": data.get("Longitude") or data.get("longitude") or 0.0,
        "priority": priority,
        "cargo": data.get("CargoType") or data.get("cargo_type") or "Fret",
        "axis": data.get("CurrentAxis") or data.get("axis") or "",
        "delay_minutes": delay,
        "incident_reason": data.get("IncidentReason")
        or data.get("incident_reason")
        or "RAS",
        "requires_human": ai_res["requires_human"] if ai_res else False,
        "cost_eur": ai_res["cost"] if ai_res else rule_cost,
        "decision": ai_res["decision"] if ai_res else filter_reason,
        "prompt_tokens": ai_res["prompt_tokens"] if ai_res else 0,
        "completion_tokens": ai_res["completion_tokens"] if ai_res else 0,
        "model_name": ai_res["model_name"] if ai_res else "rules-engine-0-token",
    }

    # 3. Persistance dans Cosmos DB
    if container_client:
        try:
            # Exécution non-bloquante de la requête HTTP vers Cosmos
            await asyncio.to_thread(container_client.upsert_item, document)
            print(
                f"💾 [COSMOS] État mis à jour pour {truck_id} (Lat: {document['latitude']}, Lng: {document['longitude']})"
            )
        except Exception as e:  # noqa: BLE001
            print(f"❌ [COSMOS] Échec de l'enregistrement pour {truck_id} : {e}")

    # 4. Validation de la lecture sur l'Event Hub
    await partition_context.update_checkpoint(event)


async def main():
    if not CONNECTION_STR or not EVENTHUB_NAME:
        print("❌ ERREUR : Chaîne de connexion Event Hub manquante.")
        return

    print(f"🎧 Agent Consommateur connecté au Hub : {EVENTHUB_NAME}")
    print(
        "   En attente des trames télématiques (Filtrage FinOps & Veille Auto actifs)...\n"
    )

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