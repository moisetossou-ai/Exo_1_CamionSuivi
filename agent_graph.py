from __future__ import annotations

"""
agent_graph.py - VERSION CONFORME RGPD & EU AI ACT & SLA PRO (AVEC TRACING AUTO)
===============================================================================
GRAPHE MULTI-AGENTS PARALLÈLE (FAN-OUT/FAN-IN) D'ARBITRAGE LOGISTIQUE TEMPS RÉEL
===============================================================================
"""

import asyncio
import json
import os
import re
from contextlib import nullcontext
from datetime import UTC, datetime
from typing import Any, TypedDict

from dotenv import load_dotenv

# Ne jamais écraser les variables injectées par Azure Container Apps
load_dotenv(override=False)

# =============================================================================
# 0. INITIALISATION AUTONOME D'OPENTELEMETRY (MICROSOFT FOUNDRY & APP INSIGHTS)
# =============================================================================
_graph_tracer = None
Status = None
StatusCode = None
APPINSIGHTS_CONN_STR = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING")

try:
    from opentelemetry import trace
    from opentelemetry.trace import Status, StatusCode

    if APPINSIGHTS_CONN_STR:
        os.environ.setdefault(
            "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", "true"
        )
        os.environ.setdefault("OTEL_SERVICE_NAME", "app-tourcontrole-web")

        if not getattr(trace, "_tourcontrole_otel_configured", False):
            try:
                from azure.monitor.opentelemetry import configure_azure_monitor

                configure_azure_monitor(
                    connection_string=APPINSIGHTS_CONN_STR,
                    logger_name="tourcontrole.langgraph.graph",
                )
            except Exception as e:  # noqa: BLE001
                print(f"ℹ️ [TRACING] Azure Monitor déjà initialisé : {e}")

            try:
                from opentelemetry.instrumentation.openai_v2 import OpenAIInstrumentor

                instrumentor = OpenAIInstrumentor()
                if not getattr(
                    instrumentor, "_is_instrumented_by_opentelemetry", False
                ):
                    instrumentor.instrument()
            except Exception as e:  # noqa: BLE001
                print(f"ℹ️ [TRACING] OpenAIInstrumentor ignoré : {e}")

            trace._tourcontrole_otel_configured = True  # type: ignore[attr-defined]

    _graph_tracer = trace.get_tracer("tourcontrole.langgraph.nodes")
except Exception as e:  # noqa: BLE001
    print(f"⚠️ [TRACING] Tracer LangGraph non actif : {e}")
    _graph_tracer = None

from langchain_openai import AzureChatOpenAI
from langgraph.graph import END, StateGraph

from fabric_kql_service import (
    auditer_decision_agent,
    query_dock_availability_fabric,
    query_driver_rse_fabric,
)


def _node_span(name: str):
    """Crée un sous-span OpenTelemetry par nœud LangGraph si disponible."""
    if _graph_tracer is not None:
        return _graph_tracer.start_as_current_span(name)
    return nullcontext()


def _mark_span_error(span: Any, message: str, exc: Exception | None = None) -> None:
    """Marque explicitement le span OpenTelemetry en erreur (StatusCode.ERROR)."""
    if span is None:
        return
    if exc is not None:
        span.record_exception(exc)
    if Status is not None and StatusCode is not None:
        span.set_status(Status(StatusCode.ERROR, message))


def _mark_span_ok(span: Any) -> None:
    """Marque explicitement le span OpenTelemetry en succès (StatusCode.OK)."""
    if span is not None and Status is not None and StatusCode is not None:
        span.set_status(Status(StatusCode.OK))


DEPLOYMENT_NAME = (
    os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME")
    or os.getenv("AZURE_OPENAI_DEPLOYMENT")
    or "gpt-4o-mini"
)

CRITICAL_INCIDENT_KEYWORDS = {
    "accident",
    "panne",
    "crevaison",
    "température",
    "frigo",
    "chaine du froid",
    "chaîne du froid",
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
    "critique",
}


def _has_critical_keyword(text: str) -> bool:
    lowered = text.lower()
    return any(kw in lowered for kw in CRITICAL_INCIDENT_KEYWORDS)


# =============================================================================
# INITIALISATION RÉSILIENTE DU MODÈLE DE LANGAGE (FOUNDRY DIRECT + APIM ZERO-TRUST)
# =============================================================================
def _build_chat_client(
    endpoint: str | None, api_key: str | None, api_version: str
) -> AzureChatOpenAI | None:
    if not endpoint or not api_key:
        return None
    try:
        return AzureChatOpenAI(
            azure_endpoint=endpoint,
            api_key=api_key,
            azure_deployment=DEPLOYMENT_NAME,
            api_version=api_version,
            temperature=1.0,
            max_retries=2,
            timeout=25.0,
            default_headers={"Ocp-Apim-Subscription-Key": api_key},
        )
    except Exception as e:  # noqa: BLE001
        print(f"⚠️ [LLM CLIENT INIT] Échec sur {endpoint} : {e}")
        return None


def _init_resilient_llms() -> list[AzureChatOpenAI]:
    """
    Construit la liste ordonnée des clients LLM disponibles :
    1. Endpoint direct Microsoft Foundry AIServices / Azure OpenAI (prioritaire)
    2. Passerelle APIM Zero-Trust (en second)
    3. Authentification Entra ID Managed Identity (si aucune clé n'est fournie)
    """
    api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-12-01-preview")
    direct_ep = os.getenv("AZURE_OPENAI_ENDPOINT")
    direct_key = os.getenv("AZURE_OPENAI_API_KEY")
    apim_ep = os.getenv("AZURE_APIM_ENDPOINT")
    apim_key = os.getenv("AZURE_APIM_SUBSCRIPTION_KEY") or direct_key

    clients: list[AzureChatOpenAI] = []

    direct_client = _build_chat_client(direct_ep, direct_key or apim_key, api_version)
    if direct_client is not None:
        clients.append(direct_client)

    if apim_ep and apim_ep != direct_ep:
        apim_client = _build_chat_client(apim_ep, apim_key, api_version)
        if apim_client is not None:
            clients.append(apim_client)

    if clients:
        return clients

    fallback_ep = direct_ep or apim_ep
    if fallback_ep and (
        os.getenv("AZURE_CLIENT_ID")
        or os.getenv("USE_DEFAULT_AZURE_CREDENTIAL") == "true"
    ):
        try:
            from azure.identity import DefaultAzureCredential, get_bearer_token_provider

            token_provider = get_bearer_token_provider(
                DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default"
            )
            clients.append(
                AzureChatOpenAI(
                    azure_endpoint=fallback_ep,
                    azure_ad_token_provider=token_provider,
                    azure_deployment=DEPLOYMENT_NAME,
                    api_version=api_version,
                    temperature=1.0,
                )
            )
        except Exception as e:  # noqa: BLE001
            print(f"⚠️ [LLM INIT OIDC ERROR] Managed Identity indisponible : {e}")

    if not clients:
        print("ℹ️ [LLM INIT] Aucun client cloud actif. Mode déterministe local activé.")
    return clients


llm_clients = _init_resilient_llms()
llm = llm_clients[0] if llm_clients else None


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
        delay = int(state.get("delay_minutes") or 0)
        voice = str(state.get("driver_voice_transcript") or "").strip()
        incident = str(state.get("incident_reason") or "RAS").strip()
        priority = int(state.get("priority") or 1)
        truck_id = str(state.get("truck_id") or "INCONNU")
        is_sim = "SIM" in truck_id.upper()
        has_critical_incident = _has_critical_keyword(f"{incident} {voice}")

        if span is not None:
            span.set_attribute("langgraph.node", "monitor")
            span.set_attribute("logistics.truck_id", truck_id)
            span.set_attribute("logistics.priority", priority)
            span.set_attribute("logistics.delay_minutes", delay)
            span.set_attribute("logistics.has_voice_alert", bool(voice))
            span.set_attribute("logistics.has_critical_incident", has_critical_incident)

        if (
            priority < 3
            and delay < 15
            and not voice
            and not has_critical_incident
            and not is_sim
        ):
            if span is not None:
                span.set_attribute("finops.short_circuit", True)
                span.set_attribute("logistics.decision", "MAINTAIN_ROUTE")
                _mark_span_ok(span)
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
            _mark_span_ok(span)
        return {}


# =============================================================================
# 3. AGENT 2 : DISPATCHER (CONFORMITÉ RÉGLEMENTAIRE RSE TACHYGRAPHE)
# =============================================================================
async def dispatcher_node(state: LogisticsState) -> dict[str, Any]:
    with _node_span("Node_2_Dispatcher_RSE") as span:
        token = state["driver_token"]
        delay = state["delay_minutes"]
        try:
            rse_info = await query_driver_rse_fabric(token, delay)
            if span is not None:
                span.set_attribute("langgraph.node", "dispatcher")
                span.set_attribute("logistics.driver_token", str(token))
                span.set_attribute(
                    "logistics.rse_result", json.dumps(rse_info, default=str)
                )
                _mark_span_ok(span)
            return {"rse_status": rse_info}
        except Exception as err:
            _mark_span_error(span, f"Erreur requête RSE Fabric : {err}", err)
            raise


# =============================================================================
# 4. AGENT 3 : ROUTER (CAPACITÉ DES QUAIS & CRÉNEAUX WMS VIA FABRIC KQL)
# =============================================================================
async def router_node(state: LogisticsState) -> dict[str, Any]:
    with _node_span("Node_3_Router_Dock_WMS") as span:
        wh_id = state["warehouse_id"]
        projected_eta = datetime.now(UTC).replace(hour=17, minute=30, second=0)
        try:
            dock_info = await query_dock_availability_fabric(wh_id, projected_eta)
            if span is not None:
                span.set_attribute("langgraph.node", "router")
                span.set_attribute("logistics.warehouse_id", str(wh_id))
                span.set_attribute("logistics.projected_eta", projected_eta.isoformat())
                span.set_attribute(
                    "logistics.dock_result", json.dumps(dock_info, default=str)
                )
                _mark_span_ok(span)
            return {"dock_status": dock_info}
        except Exception as err:
            _mark_span_error(span, f"Erreur requête Quais WMS Fabric : {err}", err)
            raise


# =============================================================================
# 5. AGENT 4 : SUPERVISEUR COGNITIF (ARBITRAGE DÉTERMINISTE + SYNTHÈSE LLM)
# =============================================================================
def _extract_summary_and_tokens(response: Any) -> tuple[str, int, int]:
    """Extrait de façon résiliente le résumé JSON (ou texte brut) et l'usage réel des tokens."""
    raw_content = str(getattr(response, "content", "") or "").strip()
    clean_text = raw_content.replace("```json", "").replace("```", "").strip()

    summary_text = ""
    json_match = re.search(r"\{.*\}", clean_text, flags=re.DOTALL)
    if json_match:
        try:
            parsed = json.loads(json_match.group(0))
            summary_text = str(parsed.get("arbitration_summary") or "").strip()
        except Exception:  # noqa: BLE001
            summary_text = ""

    if not summary_text:
        summary_text = clean_text or "Arbitrage validé par le Superviseur IA."

    usage_meta = getattr(response, "usage_metadata", None) or {}
    resp_meta = getattr(response, "response_metadata", {}).get("token_usage", {})

    p_tokens = int(
        usage_meta.get("input_tokens") or resp_meta.get("prompt_tokens") or 0
    )
    c_tokens = int(
        usage_meta.get("output_tokens") or resp_meta.get("completion_tokens") or 0
    )
    return summary_text, p_tokens, c_tokens


async def supervisor_node(state: LogisticsState) -> dict[str, Any]:
    with _node_span("Node_4_Supervisor_Arbitrage") as span:
        priority = int(state.get("priority") or 1)
        delay = int(state.get("delay_minutes") or 0)
        incident = str(state.get("incident_reason") or "RAS")
        voice_msg = (
            state.get("driver_voice_transcript") or "Aucun message audio transmis."
        )

        # 1. CALCUL DÉTERMINISTE DES RÈGLES SLA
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

        has_critical_kw = _has_critical_keyword(f"{incident} {voice_msg}")
        needs_hitl = (
            calculated_cost >= hitl_threshold
            or is_refused
            or (priority >= 3 and delay >= 15)
            or (has_critical_kw and delay >= 30)
        )

        # 2. PROMPT LLM POUR L'ANALYSE QUALITATIVE ET LA SYNTHÈSE
        prompt = f"""Tu es le Superviseur IA d'une Tour de Contrôle Fret.
Ton rôle est de rédiger un compte-rendu d'arbitrage de 2 à 3 phrases claires.

CONTEXTE DE L'INCIDENT :
- Véhicule : {state["truck_id"]}
- Priorité : P{priority} | Retard : +{delay} min | Motif : {incident}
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
        summary_text = ""
        fallback_triggered = False
        error_reason = ""

        if llm_clients:
            last_err: Exception | None = None
            with _node_span(f"chat {DEPLOYMENT_NAME}") as llm_span:
                if llm_span is not None:
                    llm_span.set_attribute("gen_ai.system", "az.ai.openai")
                    llm_span.set_attribute("gen_ai.operation.name", "chat")
                    llm_span.set_attribute("gen_ai.request.model", DEPLOYMENT_NAME)
                    llm_span.set_attribute("gen_ai.prompt.0.role", "user")
                    llm_span.set_attribute("gen_ai.prompt.0.content", prompt[:2000])

                for idx, client in enumerate(llm_clients):
                    try:
                        response = await client.ainvoke(prompt)
                        summary_text, p_tokens, c_tokens = _extract_summary_and_tokens(
                            response
                        )
                        t_tokens = p_tokens + c_tokens
                        last_err = None
                        if llm_span is not None:
                            llm_span.set_attribute("gen_ai.response.model", used_model)
                            llm_span.set_attribute(
                                "gen_ai.usage.input_tokens", p_tokens
                            )
                            llm_span.set_attribute(
                                "gen_ai.usage.output_tokens", c_tokens
                            )
                            llm_span.set_attribute(
                                "gen_ai.completion.0.role", "assistant"
                            )
                            llm_span.set_attribute(
                                "gen_ai.completion.0.content", summary_text[:2000]
                            )
                            _mark_span_ok(llm_span)
                        break
                    except Exception as e:  # noqa: BLE001
                        last_err = e
                        print(
                            f"⚠️ [SUPERVISOR LLM #{idx + 1}] Échec d'appel ({e}), bascule sur client suivant..."
                        )

                if last_err is not None and not summary_text:
                    _mark_span_error(
                        llm_span, f"Échec inférence LLM : {last_err}", last_err
                    )

            if last_err is not None and not summary_text:
                fallback_triggered = True
                error_reason = str(last_err)
                print(
                    f"❌ [SUPERVISOR FALLBACK] Tous les endpoints LLM ont échoué ({error_reason})."
                )
                summary_text = (
                    f"[Secours local - Erreur LLM] Incident {incident} (+{delay} min, P{priority}). "
                    f"Pénalité SLA calculée : {calculated_cost}€. "
                    f"Validation superviseur HITL : {'Requise' if needs_hitl else 'Non requise'}."
                )
                used_model = "Moteur déterministe (Fallback)"
                p_tokens, c_tokens, t_tokens = 0, 0, 0
                _mark_span_error(
                    span, f"Échec inférence LLM : {error_reason}", last_err
                )
        else:
            fallback_triggered = True
            error_reason = "Aucun client LLM cloud configuré"
            summary_text = (
                f"[Hors-ligne] Analyse locale. Coût calculé : {calculated_cost}€."
            )
            used_model = "Moteur Hors-Ligne"
            p_tokens, c_tokens, t_tokens = 0, 0, 0
            _mark_span_error(span, error_reason)

        decision = "ESCALATE_TO_HUMAN" if needs_hitl else "AUTO_RESOLVED"

        if span is not None:
            span.set_attribute("langgraph.node", "supervisor")
            span.set_attribute("logistics.calculated_cost_eur", calculated_cost)
            span.set_attribute("logistics.dock_refused", is_refused)
            span.set_attribute("logistics.requires_hitl", needs_hitl)
            span.set_attribute("logistics.final_decision", decision)
            span.set_attribute("logistics.fallback_triggered", fallback_triggered)
            span.set_attribute("gen_ai.system", "az.ai.openai")
            span.set_attribute("gen_ai.operation.name", "chat")
            span.set_attribute("gen_ai.request.model", used_model)
            span.set_attribute("gen_ai.response.model", used_model)
            span.set_attribute("gen_ai.usage.input_tokens", p_tokens)
            span.set_attribute("gen_ai.usage.output_tokens", c_tokens)
            if fallback_triggered:
                span.set_attribute("logistics.error_reason", error_reason)
            else:
                _mark_span_ok(span)

        # Audit télémétrique dans Fabric Eventhouse
        await asyncio.to_thread(
            auditer_decision_agent,
            truck_id=state["truck_id"],
            driver_name=state["driver_token"],
            delay_minutes=delay,
            incident_reason=f"[P{priority}] {incident}",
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
# 6. ROUTAGE CONDITIONNEL PARALLÈLE (FAN-OUT / FAN-IN) & COMPILATION DU GRAPHE
# =============================================================================
def should_continue(state: LogisticsState) -> str | list[str]:
    if state.get("final_decision") == "MAINTAIN_ROUTE":
        return END
    return ["dispatcher", "router"]


builder = StateGraph(LogisticsState)
builder.add_node("monitor", monitor_node)
builder.add_node("dispatcher", dispatcher_node)
builder.add_node("router", router_node)
builder.add_node("supervisor", supervisor_node)

builder.set_entry_point("monitor")
builder.add_conditional_edges(
    "monitor",
    should_continue,
    {END: END, "dispatcher": "dispatcher", "router": "router"},
)
builder.add_edge(["dispatcher", "router"], "supervisor")
builder.add_edge("supervisor", END)

logistics_agent_graph = builder.compile()
