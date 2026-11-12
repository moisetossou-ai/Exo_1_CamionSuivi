from __future__ import annotations

"""
agent_graph.py - VERSION CONFORME RGPD & EU AI ACT & SLA PRO (AVEC TRACING AUTO)
===============================================================================
GRAPHE MULTI-AGENTS D'ARBITRAGE LOGISTIQUE TEMPS RÉEL ALIMENTÉ PAR FABRIC KQL
===============================================================================
"""

import asyncio
import json
import os
from contextlib import nullcontext
from datetime import UTC, datetime
from typing import Any, TypedDict

from dotenv import load_dotenv
from langchain_openai import AzureChatOpenAI
from langgraph.graph import END, StateGraph

from fabric_kql_service import (
    auditer_decision_agent,
    query_dock_availability_fabric,
    query_driver_rse_fabric,
)

load_dotenv(override=True)

# =============================================================================
# 0. INITIALISATION AUTONOME D'OPENTELEMETRY (POUR FASTAPI & SIMULATIONS WEB)
# =============================================================================
_graph_tracer = None
APPINSIGHTS_CONN_STR = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING")

try:
    from opentelemetry import trace

    if APPINSIGHTS_CONN_STR:
        try:
            from azure.monitor.opentelemetry import configure_azure_monitor
            from opentelemetry.instrumentation.openai_v2 import OpenAIInstrumentor

            os.environ.setdefault(
                "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", "true"
            )
            os.environ.setdefault("OTEL_SERVICE_NAME", "app-tourcontrole-web")
            configure_azure_monitor(
                connection_string=APPINSIGHTS_CONN_STR,
                logger_name="tourcontrole.langgraph.graph",
            )
            OpenAIInstrumentor().instrument()
        except Exception as e:  # noqa: BLE001
            print(f"ℹ️ [TRACING] OpenTelemetry déjà initialisé ou ignoré : {e}")

    _graph_tracer = trace.get_tracer("tourcontrole.langgraph.nodes")
except Exception as e:  # noqa: BLE001
    print(f"⚠️ [TRACING] Tracer LangGraph non actif : {e}")
    _graph_tracer = None


def _node_span(name: str):
    """Crée un sous-span OpenTelemetry par nœud LangGraph si disponible."""
    if _graph_tracer is not None:
        return _graph_tracer.start_as_current_span(name)
    return nullcontext()


DEPLOYMENT_NAME = (
    os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME")
    or os.getenv("AZURE_OPENAI_DEPLOYMENT")
    or "gpt-5-mini"
)


# =============================================================================
# INITIALISATION RÉSILIENTE DU MODÈLE DE LANGAGE (AZURE OPENAI / APIM)
# =============================================================================
def _init_resilient_llm() -> AzureChatOpenAI | None:
    endpoint = os.getenv("AZURE_OPENAI_ENDPOINT") or os.getenv("AZURE_APIM_ENDPOINT")
    api_key = os.getenv("AZURE_OPENAI_API_KEY") or os.getenv(
        "AZURE_APIM_SUBSCRIPTION_KEY"
    )
    api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-08-01-preview")

    if not endpoint:
        print("ℹ️ [LLM INIT] Aucun endpoint configuré. Mode arbitrage local actif.")
        return None

    if api_key:
        try:
            return AzureChatOpenAI(
                azure_endpoint=endpoint,
                api_key=api_key,
                azure_deployment=DEPLOYMENT_NAME,
                api_version=api_version,
                temperature=1.0,
                default_headers={"Ocp-Apim-Subscription-Key": api_key},
            )
        except Exception as e:  # noqa: BLE001
            print(f"⚠️ [LLM INIT KEY ERROR] Repli sur simulation : {e}")
            return None

    if (
        os.getenv("AZURE_CLIENT_ID")
        or os.getenv("USE_DEFAULT_AZURE_CREDENTIAL") == "true"
    ):
        try:
            from azure.identity import DefaultAzureCredential, get_bearer_token_provider

            token_provider = get_bearer_token_provider(
                DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default"
            )
            return AzureChatOpenAI(
                azure_endpoint=endpoint,
                azure_ad_token_provider=token_provider,
                azure_deployment=DEPLOYMENT_NAME,
                api_version=api_version,
                temperature=1.0,
            )
        except Exception as e:  # noqa: BLE001
            print(f"⚠️ [LLM INIT OIDC ERROR] Managed Identity indisponible : {e}")
            return None

    print("ℹ️ [LLM INIT] Identifiants cloud absents. Repli sur le moteur local.")
    return None


llm = _init_resilient_llm()


# =============================================================================
# 1. ÉTAT PARTAGÉ DU GRAPHE (CONTRAT DE DONNÉES LOGISTICS_STATE)
# =============================================================================
class LogisticsState(TypedDict):
    truck_id: str
    driver_token: str
    delay_minutes: int
    current_axis: str
    warehouse_id: str
    incident_reason: str
    priority: int
    cargo_type: str | None
    driver_voice_transcript: str | None
    warehouse_text_note: str | None
    rse_status: dict[str, Any] | None
    dock_status: dict[str, Any] | None
    final_decision: str | None
    requires_hitl: bool
    effective_cost_eur: float
    arbitration_summary: str | None
    model_name: str | None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


# =============================================================================
# 2. AGENT 1 : LA VIGIE (MONITOR NODE) - OPTIMISATION FINOPS
# =============================================================================
def monitor_node(state: LogisticsState) -> dict[str, Any]:
    with _node_span("Node_1_Monitor_FinOps") as span:
        delay = state.get("delay_minutes", 0)
        voice = state.get("driver_voice_transcript") or ""
        priority = int(state.get("priority") or 1)
        truck_id = str(state.get("truck_id") or "INCONNU")

        if span is not None:
            span.set_attribute("langgraph.node", "monitor")
            span.set_attribute("logistics.truck_id", truck_id)
            span.set_attribute("logistics.priority", priority)
            span.set_attribute("logistics.delay_minutes", delay)
            span.set_attribute("logistics.has_voice_alert", bool(voice))

        if priority < 3 and delay < 15 and not voice:
            if span is not None:
                span.set_attribute("finops.short_circuit", True)
                span.set_attribute("logistics.decision", "MAINTAIN_ROUTE")
            return {
                "final_decision": "MAINTAIN_ROUTE",
                "requires_hitl": False,
                "effective_cost_eur": 0.0,
                "arbitration_summary": (
                    f"Retard mineur (+{delay} min, P{priority}) sans anomalie vocale. "
                    "Trajet maintenu sans surcoût."
                ),
                "model_name": "Filtre local FinOps (0 token)",
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
            }

        if span is not None:
            span.set_attribute("finops.short_circuit", False)
        return {}


# =============================================================================
# 3. AGENT 2 : DISPATCHER (CONFORMITÉ RÉGLEMENTAIRE RSE TACHYGRAPHE)
# =============================================================================
async def dispatcher_node(state: LogisticsState) -> dict[str, Any]:
    with _node_span("Node_2_Dispatcher_RSE") as span:
        token = state["driver_token"]
        delay = state["delay_minutes"]
        rse_info = await query_driver_rse_fabric(token, delay)

        if span is not None:
            span.set_attribute("langgraph.node", "dispatcher")
            span.set_attribute("logistics.driver_token", str(token))
            span.set_attribute("logistics.rse_result", json.dumps(rse_info, default=str))

        return {"rse_status": rse_info}


# =============================================================================
# 4. AGENT 3 : ROUTER (CAPACITÉ DES QUAIS & CRÉNEAUX WMS VIA FABRIC KQL)
# =============================================================================
async def router_node(state: LogisticsState) -> dict[str, Any]:
    with _node_span("Node_3_Router_Dock_WMS") as span:
        wh_id = state["warehouse_id"]
        projected_eta = datetime.now(UTC).replace(hour=17, minute=30, second=0)
        dock_info = await query_dock_availability_fabric(wh_id, projected_eta)

        if span is not None:
            span.set_attribute("langgraph.node", "router")
            span.set_attribute("logistics.warehouse_id", str(wh_id))
            span.set_attribute("logistics.projected_eta", projected_eta.isoformat())
            span.set_attribute(
                "logistics.dock_result", json.dumps(dock_info, default=str)
            )

        return {"dock_status": dock_info}


# =============================================================================
# 5. AGENT 4 : SUPERVISEUR COGNITIF (ARBITRAGE DÉTERMINISTE + SYNTHÈSE LLM)
# =============================================================================
async def supervisor_node(state: LogisticsState) -> dict[str, Any]:
    with _node_span("Node_4_Supervisor_Arbitrage") as span:
        priority = int(state.get("priority") or 1)
        delay = state.get("delay_minutes", 0)
        voice_msg = (
            state.get("driver_voice_transcript") or "Aucun message audio transmis."
        )

        # 1. CALCUL DÉTERMINISTE DES RÈGLES SLA (Hors LLM pour garantir la fiabilité)
        sla_matrix = {
            3: {"tol": 0, "min": 15.0, "fix": 500.0},
            2: {"tol": 30, "min": 5.0, "fix": 150.0},
            1: {"tol": 120, "min": 1.5, "fix": 50.0},
        }
        hitl_threshold = 300.0
        refusal_threshold = 120
        overnight_fee = 250.0

        rules = sla_matrix.get(priority, sla_matrix[1])
        calculated_cost = 0.0
        is_refused = False

        billable_delay = delay - rules["tol"]
        if billable_delay > 0:
            calculated_cost += (billable_delay * rules["min"]) + rules["fix"]

        if delay >= refusal_threshold:
            calculated_cost += overnight_fee
            is_refused = True

        needs_hitl = calculated_cost >= hitl_threshold or is_refused

        # 2. PROMPT LLM POUR L'ANALYSE QUALITATIVE ET LA SYNTHÈSE
        prompt = f"""Tu es le Superviseur IA d'une Tour de Contrôle Fret.
Ton rôle est de rédiger un compte-rendu d'arbitrage de 2 à 3 phrases claires.

CONTEXTE DE L'INCIDENT :
- Véhicule : {state["truck_id"]}
- Priorité : P{priority} | Retard : +{delay} min | Motif : {state["incident_reason"]}
- Transcription Radio : "{voice_msg}"

DÉCISION FINANCIÈRE (DÉJÀ CALCULÉE PAR LE MOTEUR DE RÈGLES) :
- Pénalités calculées : {calculated_cost} €
- Statut de Refus de Quai : {"OUI (Frais de découché appliqués)" if is_refused else "NON"}
- L'escalade vers un opérateur humain (HITL) est : {"OBLIGATOIRE" if needs_hitl else "NON REQUISE"}.

INSTRUCTION :
Rédige uniquement le résumé d'arbitrage ("arbitration_summary"). N'invente pas de chiffres. Analyse la détresse du chauffeur si la radio l'exige.
Format de réponse JSON strict :
{{
  "arbitration_summary": "Ton texte ici..."
}}"""

        used_model = DEPLOYMENT_NAME
        p_tokens, c_tokens, t_tokens = 0, 0, 0

        if llm is not None:
            try:
                response = await llm.ainvoke(prompt)
                clean_json = (
                    response.content.strip()
                    .replace("```json", "")
                    .replace("```", "")
                    .strip()
                )
                parsed = json.loads(clean_json)
                summary_text = parsed.get("arbitration_summary", "Arbitrage validé.")

                resp_meta = getattr(response, "response_metadata", {}).get(
                    "token_usage", {}
                )
                p_tokens = int(resp_meta.get("prompt_tokens", 350))
                c_tokens = int(resp_meta.get("completion_tokens", 80))
                t_tokens = p_tokens + c_tokens

            except Exception as e:  # noqa: BLE001
                print(f"⚠️ [SUPERVISOR FALLBACK] Inférence échouée ({e}).")
                summary_text = (
                    f"[Secours local] Coût estimé : {calculated_cost}€. "
                    f"Escalade requise : {needs_hitl}."
                )
                used_model = "Moteur déterministe (Fallback)"
        else:
            summary_text = f"Analyse locale. Coût calculé : {calculated_cost}€."
            used_model = "Moteur Hors-Ligne"

        decision = "ESCALATE_TO_HUMAN" if needs_hitl else "AUTO_RESOLVED"

        if span is not None:
            span.set_attribute("langgraph.node", "supervisor")
            span.set_attribute("logistics.calculated_cost_eur", calculated_cost)
            span.set_attribute("logistics.dock_refused", is_refused)
            span.set_attribute("logistics.requires_hitl", needs_hitl)
            span.set_attribute("logistics.final_decision", decision)
            span.set_attribute("gen_ai.request.model", used_model)
            span.set_attribute("gen_ai.usage.input_tokens", p_tokens)
            span.set_attribute("gen_ai.usage.output_tokens", c_tokens)

        # Audit télémétrique dans Fabric Eventhouse
        await asyncio.to_thread(
            auditer_decision_agent,
            truck_id=state["truck_id"],
            driver_name=state["driver_token"],
            delay_minutes=state["delay_minutes"],
            incident_reason=f"[P{priority}] {state['incident_reason']}",
            prompt_tokens=p_tokens,
            completion_tokens=c_tokens,
            decision_agent=decision,
            justification=summary_text,
        )

        return {
            "final_decision": decision,
            "requires_hitl": needs_hitl,
            "effective_cost_eur": calculated_cost,
            "arbitration_summary": summary_text,
            "model_name": used_model,
            "prompt_tokens": p_tokens,
            "completion_tokens": c_tokens,
            "total_tokens": t_tokens,
        }


# =============================================================================
# 6. ROUTAGE CONDITIONNEL & COMPILATION DU GRAPHE LANGGRAPH
# =============================================================================
def should_continue(state: LogisticsState) -> str:
    if state.get("final_decision") == "MAINTAIN_ROUTE":
        return END
    return "dispatcher"


builder = StateGraph(LogisticsState)
builder.add_node("monitor", monitor_node)
builder.add_node("dispatcher", dispatcher_node)
builder.add_node("router", router_node)
builder.add_node("supervisor", supervisor_node)

builder.set_entry_point("monitor")
builder.add_conditional_edges(
    "monitor", should_continue, {END: END, "dispatcher": "dispatcher"}
)
builder.add_edge("dispatcher", "router")
builder.add_edge("router", "supervisor")
builder.add_edge("supervisor", END)

logistics_agent_graph = builder.compile()