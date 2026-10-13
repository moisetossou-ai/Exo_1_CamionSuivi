"""agent_graph.py - VERSION CONFORME RGPD & EU AI ACT
Graphe multi-agents pour l'arbitrage logistique temps réel alimenté par Fabric KQL.
- Traitement exclusif de données pseudonymisées (DriverToken)
- Zéro profilage RH individuel (Conformité AI Act Annexe III)
- Auditabilité stricte des décisions et tokens FinOps
"""

import asyncio
import json
import os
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

DEPLOYMENT_NAME = os.getenv(
    "AZURE_OPENAI_DEPLOYMENT", "gpt-5-mini-Agent-arbitrage-auditor"
)

# Configuration compatible gpt-5-mini (temperature fixée à 1 pour éviter l'erreur 400 invalid_request_error)
llm = AzureChatOpenAI(
    azure_endpoint=os.getenv("AZURE_APIM_ENDPOINT"),
    azure_deployment=DEPLOYMENT_NAME,
    api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-08-01-preview"),
    api_key=os.getenv("AZURE_APIM_SUBSCRIPTION_KEY"),
    temperature=1.0,
)


# 1. État partagé pseudonymisé (RGPD Art. 5.1.c)
class LogisticsState(TypedDict):
    truck_id: str
    driver_token: str  # Token pseudonymisé opaque
    delay_minutes: int
    current_axis: str
    warehouse_id: str
    incident_reason: str
    priority: int  # 1 (Standard), 2 (Prioritaire), 3 (Critique)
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


# 2. Agent 1 : Vigie (Monitor)
def monitor_node(state: LogisticsState) -> dict[str, Any]:
    delay = state.get("delay_minutes", 0)
    voice = state.get("driver_voice_transcript") or ""
    priority = int(state.get("priority") or 1)

    if priority < 3 and delay < 15 and not voice:
        return {
            "final_decision": "MAINTAIN_ROUTE",
            "requires_hitl": False,
            "effective_cost_eur": 0.0,
            "arbitration_summary": (
                f"Retard mineur (+{delay} min, P{priority}) sans alerte vocale. Trajet maintenu."
            ),
            "model_name": "Filtre local (0 token)",
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        }
    return {}


# 3. Agent 2 : Dispatcher (Conformité réglementaire tachygraphe RSE)
async def dispatcher_node(state: LogisticsState) -> dict[str, Any]:
    token = state["driver_token"]
    delay = state["delay_minutes"]
    rse_info = await query_driver_rse_fabric(token, delay)
    return {"rse_status": rse_info}


# 4. Agent 3 : Router (Capacité des quais via KQL)
async def router_node(state: LogisticsState) -> dict[str, Any]:
    wh_id = state["warehouse_id"]
    projected_eta = datetime.now(UTC).replace(hour=17, minute=30, second=0)
    dock_info = await query_dock_availability_fabric(wh_id, projected_eta)
    return {"dock_status": dock_info}


# 5. Agent 4 : Superviseur Cognitif (Arbitrage Fret & Quais - Conforme AI Act)
async def supervisor_node(state: LogisticsState) -> dict[str, Any]:
    """Le LLM analyse les contraintes opérationnelles sans aucune évaluation RH
    du salarié, évitant tout biais de notation humaine (AI Act Art. 14).
    """
    rse = state.get("rse_status") or {}
    dock = state.get("dock_status") or {}

    theoretical_fee = float(dock.get("overtime_cost_eur", 0.0))
    break_needed = bool(rse.get("is_break_mandatory", False))
    break_min = int(rse.get("mandatory_break_minutes", 0))

    priority = int(state.get("priority") or 1)
    cargo = state.get("cargo_type") or "Marchandise standard"
    voice_msg = state.get("driver_voice_transcript") or "Aucun message audio transmis."
    wh_note = state.get("warehouse_text_note") or "Aucune note transmise par l'entrepôt."

    prompt = f"""Tu es le Superviseur IA d'une Tour de Contrôle Fret et Logistique.
Ton rôle est d'analyser EXCLUSIVEMENT la faisabilité opérationnelle de livraison (gestion des quais et chaîne du froid),
SANS porter de jugement d'évaluation de performance sur le travail du personnel roulant (Conformité EU AI Act).

1. TÉLÉMÉTRIE MATÉRIELLE & PSEUDONYMISÉE :
- Véhicule : {state['truck_id']} (Réf Conducteur : {state['driver_token']}) sur {state['current_axis']}
- Niveau de priorité fret : NIVEAU {priority}/3 {"(CRITIQUE - TOLÉRANCE ZÉRO)" if priority == 3 else "(PRIORITAIRE)" if priority == 2 else "(STANDARD)"}
- Type de chargement : {cargo}
- Retard constaté : +{state['delay_minutes']} min | Motif incident : {state['incident_reason']}
- Pause réglementaire CE 561/2006 : {break_needed} ({break_min} min de coupure obligatoire)
- Pénalité théorique quai (WMS) : {theoretical_fee} €

2. SIGNAL AUDIO DE BORD (Speech-to-Text) :
"{voice_msg}"

3. NOTE DÉROGATOIRE DE L'ENTREPÔT :
"{wh_note}"

RÈGLES D'ARBITRAGE :
- PRIORITÉ 3 (FRET SENSIBLE / SANTÉ / FRIGO) : Dès que le retard dépasse 10 min ou en cas de signal de température/panne, escalade OBLIGATOIREMENT à l'exploitant humain (`requires_hitl: true`).
- PRIORITÉS 1 ET 2 : Si la note d'entrepôt ou le signal de bord atteste d'une tolérance sans pénalité et qu'aucune pause tachygraphe n'est bloquante, résous en autonomie (`requires_hitl: false`, `effective_cost_eur: 0`).
- Si une pénalité > 100 € demeure due ou si une coupure réglementaire de 45 min est obligatoire, escalade à l'exploitant humain (`requires_hitl: true`).

Format de réponse JSON strict (sans markdown) :
{{
  "requires_hitl": true ou false,
  "effective_cost_eur": nombre,
  "arbitration_summary": "Synthèse opérationnelle en 2 phrases justifiant l'arbitrage quai/fret."
}}"""

    response = await llm.ainvoke(prompt)
    raw_content = response.content.strip()

    clean_json = raw_content.replace("```json", "").replace("```", "").strip()
    try:
        parsed = json.loads(clean_json)
        needs_hitl = bool(parsed.get("requires_hitl", True))
        effective_cost = float(parsed.get("effective_cost_eur", theoretical_fee))
        summary_text = str(parsed.get("arbitration_summary", raw_content))
    except (ValueError, TypeError, AttributeError):
        needs_hitl = (priority == 3) or (theoretical_fee > 100.0) or break_needed
        effective_cost = theoretical_fee
        summary_text = raw_content

    decision = "ESCALATE_TO_HUMAN" if needs_hitl else "AUTO_RESOLVED"

    updated_dock = dict(dock)
    updated_dock["overtime_cost_eur"] = effective_cost

    usage_meta = getattr(response, "usage_metadata", None) or {}
    resp_meta = getattr(response, "response_metadata", {}).get("token_usage", {})
    p_tokens = int(usage_meta.get("input_tokens") or resp_meta.get("prompt_tokens", 0))
    c_tokens = int(usage_meta.get("output_tokens") or resp_meta.get("completion_tokens", 0))
    t_tokens = int(usage_meta.get("total_tokens") or resp_meta.get("total_tokens", (p_tokens + c_tokens)))

    # Audit dans Microsoft Fabric Eventhouse avec token RGPD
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
        "effective_cost_eur": effective_cost,
        "dock_status": updated_dock,
        "arbitration_summary": summary_text,
        "model_name": DEPLOYMENT_NAME,
        "prompt_tokens": p_tokens,
        "completion_tokens": c_tokens,
        "total_tokens": t_tokens,
    }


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
builder.add_conditional_edges("monitor", should_continue, {END: END, "dispatcher": "dispatcher"})
builder.add_edge("dispatcher", "router")
builder.add_edge("router", "supervisor")
builder.add_edge("supervisor", END)

logistics_agent_graph = builder.compile()