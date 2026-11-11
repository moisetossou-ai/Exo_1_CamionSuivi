from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from contextlib import nullcontext
from datetime import UTC, datetime
from typing import Any

from azure.cosmos import CosmosClient
from azure.eventhub.aio import EventHubConsumerClient
from dotenv import load_dotenv
from openai import AzureOpenAI

load_dotenv(override=True)

# =============================================================================
# 0. INITIALISATION DU TRACING OPENTELEMETRY (MICROSOFT FOUNDRY & APP INSIGHTS)
#    (Exécuté AVANT l'import de agent_graph pour instrumenter les clients LLM)
# =============================================================================
tracer = None
APPINSIGHTS_CONN_STR = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING")

try:
    from opentelemetry import trace

    if APPINSIGHTS_CONN_STR:
        from azure.monitor.opentelemetry import configure_azure_monitor
        from opentelemetry.instrumentation.openai_v2 import OpenAIInstrumentor

        os.environ.setdefault(
            "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", "true"
        )
        os.environ.setdefault("OTEL_SERVICE_NAME", "worker-agent-ia-langgraph")
        configure_azure_monitor(
            connection_string=APPINSIGHTS_CONN_STR,
            logger_name="tourcontrole.langgraph.agent",
        )
        OpenAIInstrumentor().instrument()
        print(
            "✅ [TRACING] OpenTelemetry connecté à Microsoft Foundry & Application Insights."
        )
    tracer = trace.get_tracer("tourcontrole.langgraph.agent")
except Exception as e:  # noqa: BLE001
    print(f"⚠️ [TRACING] OpenTelemetry non actif ({e}). Mode autonome activé.")

from agent_graph import logistics_agent_graph  # noqa: E402


def start_span(name: str):
    """Ouvre un span OpenTelemetry si le tracer est actif, sinon un contexte neutre."""
    if tracer is not None:
        return tracer.start_as_current_span(name)
    return nullcontext()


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

# Cache local pour le Heartbeat UI (évite une lecture Cosmos DB à chaque trame)
_HEARTBEAT_STATE: dict[str, Any] = {
    "last_check": 0.0,
    "is_active": False,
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


def is_ui_active(max_idle_seconds: int = 30) -> bool:
    """
    Vérifie si un opérateur a l'application web ouverte (Heartbeat < 30s).
    Si l'UI est fermée ou en Pause, retourne False pour couper les appels LLM.
    """
    now = time.time()
    if now - float(_HEARTBEAT_STATE["last_check"]) < 10.0:
        return bool(_HEARTBEAT_STATE["is_active"])

    _HEARTBEAT_STATE["last_check"] = now
    if not container_client:
        _HEARTBEAT_STATE["is_active"] = False
        return False

    try:
        hb = container_client.read_item(
            item="SYSTEM_HEARTBEAT", partition_key="SYSTEM_HEARTBEAT"
        )
        last_seen = float(hb.get("last_seen_epoch", 0.0))
        ai_enabled = bool(hb.get("ai_enabled", True))
        _HEARTBEAT_STATE["is_active"] = ai_enabled and (
            (now - last_seen) <= max_idle_seconds
        )
    except Exception:  # noqa: BLE001
        _HEARTBEAT_STATE["is_active"] = False

    return bool(_HEARTBEAT_STATE["is_active"])


def should_trigger_llm(event_data: dict[str, Any]) -> tuple[bool, str, int]:
    """
    Filtre FinOps (Edge Gating) : Détermine si l'événement nécessite un appel LLM
    ou s'il peut être traité gratuitement par le moteur de règles (0 token).
    Retourne : (trigger_ai: bool, reason_or_decision: str, deterministic_cost: int)
    """
    delay = int(event_data.get("DelayMinutes") or event_data.get("delay_minutes") or 0)
    priority = int(event_data.get("Priority") or event_data.get("priority") or 1)
    incident = (
        str(
            event_data.get("IncidentReason")
            or event_data.get("incident_reason")
            or "RAS"
        )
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


# === INTÉGRATION LANGGRAPH (RGPD + HISTORISATION KQL + TRACING FOUNDRY) ===


async def evaluate_and_arbitrate_async(event_data: dict[str, Any]) -> dict[str, Any]:
    """Exécute le graphe LangGraph complet (avec KQL, RSE et Tracing Foundry) de manière asynchrone."""
    truck_id = str(
        event_data.get("TruckId") or event_data.get("truck_id") or "INCONNU"
    )
    delay_minutes = int(
        event_data.get("DelayMinutes") or event_data.get("delay_minutes") or 0
    )
    priority = int(event_data.get("Priority") or event_data.get("priority") or 1)
    current_axis = str(
        event_data.get("CurrentAxis") or event_data.get("axis") or "Axe standard"
    )
    incident_reason = str(
        event_data.get("IncidentReason") or event_data.get("incident_reason") or "RAS"
    )

    initial_state = {
        "truck_id": truck_id,
        "driver_token": event_data.get("DriverToken")
        or event_data.get("driver_token")
        or "--",
        "delay_minutes": delay_minutes,
        "current_axis": current_axis,
        "warehouse_id": event_data.get("WarehouseId")
        or event_data.get("warehouse_id")
        or "WH-GEN",
        "incident_reason": incident_reason,
        "priority": priority,
        "cargo_type": event_data.get("CargoType") or event_data.get("cargo_type"),
        "driver_voice_transcript": event_data.get("DriverVoiceTranscript")
        or event_data.get("driver_voice_transcript"),
        "warehouse_text_note": event_data.get("WarehouseTextNote")
        or event_data.get("warehouse_text_note"),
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

    with start_span(f"Arbitrage_LangGraph_{truck_id}") as span:
        if span is not None:
            span.set_attribute("gen_ai.system", "langgraph.tourcontrole")
            span.set_attribute("logistics.truck_id", truck_id)
            span.set_attribute("logistics.priority", priority)
            span.set_attribute("logistics.delay_minutes", delay_minutes)
            span.set_attribute("logistics.axis", current_axis)
            span.set_attribute("logistics.incident_reason", incident_reason)

        final_state = await logistics_agent_graph.ainvoke(initial_state)

        requires_human = bool(final_state.get("requires_hitl", False))
        cost_eur = float(final_state.get("effective_cost_eur", 0.0))
        decision_summary = str(
            final_state.get("arbitration_summary") or "Arbitrage terminé."
        )
        prompt_tokens = int(final_state.get("prompt_tokens", 0))
        completion_tokens = int(final_state.get("completion_tokens", 0))
        model_used = str(
            final_state.get("model_name") or DEPLOYMENT_NAME or "gpt-4o-mini"
        )

        if span is not None:
            span.set_attribute("logistics.requires_human", requires_human)
            span.set_attribute("logistics.cost_eur", cost_eur)
            span.set_attribute("logistics.decision", decision_summary)
            span.set_attribute("gen_ai.request.model", model_used)
            span.set_attribute("gen_ai.usage.input_tokens", prompt_tokens)
            span.set_attribute("gen_ai.usage.output_tokens", completion_tokens)

        return {
            "requires_human": requires_human,
            "cost": cost_eur,
            "decision": decision_summary,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "model_name": model_used,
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

    with start_span(f"EventHub_Telemetry_{truck_id}") as root_span:
        # 1. Filtrage FinOps : Vérifier si l'événement justifie de consommer des tokens IA
        trigger_ai, filter_reason, rule_cost = should_trigger_llm(data)

        # 1b. Mise en veille automatique si aucun opérateur n'est connecté sur l'application web
        if trigger_ai:
            ui_active = await asyncio.to_thread(is_ui_active)
            if not ui_active:
                trigger_ai = False
                filter_reason = f"⏸️ [VEILLE FINOPS] Aucun opérateur actif sur l'application. Analyse IA mise en pause pour économiser les tokens ({filter_reason})."
                print(
                    f"⏸️ [VEILLE FINOPS] {truck_id} : Appel IA annulé (UI inactive > 30s)."
                )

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
                f"⚡ [FINOPS 0-TOKEN] {truck_id} (P{priority}, +{delay} min) traité sans LLM."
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

        if root_span is not None:
            root_span.set_attribute("logistics.truck_id", str(truck_id))
            root_span.set_attribute("logistics.priority", priority)
            root_span.set_attribute("logistics.delay_minutes", delay)
            root_span.set_attribute(
                "finops.mode", "llm-langgraph" if ai_res else "0-token-rules"
            )
            root_span.set_attribute(
                "gen_ai.request.model", str(document["model_name"])
            )

        # 3. Persistance dans Cosmos DB
        if container_client:
            try:
                # Upsert de l'état de la carte
                await asyncio.to_thread(container_client.upsert_item, document)
                print(f"💾 [COSMOS] État mis à jour pour {truck_id}")

                # --- Auto-archivage de la conso Token dans CosmosDB avec TTL 90j ---
                if document["prompt_tokens"] > 0 or document["completion_tokens"] > 0:
                    usage_doc = {
                        "id": f"HIST-USAGE-{uuid.uuid4().hex[:10]}",
                        "truck_id": truck_id,
                        "type": "HISTORY_USAGE",
                        "ttl": 7776000,
                        "model_name": document["model_name"],
                        "prompt_tokens": document["prompt_tokens"],
                        "completion_tokens": document["completion_tokens"],
                        "total_tokens": document["prompt_tokens"]
                        + document["completion_tokens"],
                        "requires_hitl": document["requires_human"],
                        "iso_time": datetime.now(UTC).isoformat(),
                    }
                    await asyncio.to_thread(container_client.upsert_item, usage_doc)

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