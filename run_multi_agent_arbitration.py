from __future__ import annotations

import json
import os
from collections.abc import Sequence
from typing import Annotated, Any, TypedDict

from langchain_core.messages import BaseMessage, HumanMessage
from langchain_openai import AzureChatOpenAI
from langgraph.graph import END, StateGraph


# ==========================================
# 1. DÉFINITION DU STATE (CONTEXTE MÉMOIRE)
# ==========================================
class AgentState(TypedDict):
    truck_id: str
    driver_name: str
    delay_minutes: int
    current_axis: str
    warehouse_id: str
    incident_reason: str
    driver_voice_transcript: str
    warehouse_text_note: str
    rse_status: Any
    dock_status: Any
    final_decision: str
    requires_hitl: bool
    effective_cost_eur: float
    arbitration_summary: str
    model_name: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    messages: Annotated[Sequence[BaseMessage], "add_messages"]

# ==========================================
# 2. CONFIGURATION DU MODÈLE AZURE AI FOUNDRY
# ==========================================
llm = AzureChatOpenAI(
    azure_deployment=os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-5o-mini"),
    api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-15-preview"),
    temperature=0.1,
)

# ==========================================
# 3. NŒUDS DE TRAITEMENT (NODES)
# ==========================================
def analyze_incident(state: AgentState):
    """Demande au LLM d'analyser l'impact de l'incident et de statuer sur le HITL."""
    prompt = f"""Tu es l'agent d'arbitrage logistique de la Tour de Contrôle.
    Analyse ce signal télématique :
    - Camion : {state['truck_id']}
    - Chauffeur : {state['driver_name']}
    - Axe : {state['current_axis']}
    - Incident : {state['incident_reason']}
    - Retard déclaré : {state['delay_minutes']} min
    - Message vocal transcrit : {state['driver_voice_transcript']}
    - Note entrepôt : {state['warehouse_text_note']}
    
    Règles d'escalade strictes :
    - Si Retard > 60 min, tu DOIS exiger un arbitrage humain (requires_hitl: true).
    - Sinon, tente de résoudre l'incident de manière autonome (requires_hitl: false).
    - Estime un surcoût logique (effective_cost_eur) en euros lié au retard (ex: 50€/heure de retard).
    
    Réponds UNIQUEMENT avec un objet JSON valide contenant les clés:
    "final_decision" (chaîne expliquant l'action recommandée),
    "requires_hitl" (booléen),
    "effective_cost_eur" (nombre)."""

    response = llm.invoke([HumanMessage(content=prompt)])

    usage = response.response_metadata.get("token_usage", {})
    prompt_tokens = usage.get("prompt_tokens", 0)
    completion_tokens = usage.get("completion_tokens", 0)
    total_tokens = usage.get("total_tokens", 0)
    model_name = response.response_metadata.get("model_name", "gpt-5o-mini")

    try:
        # FIX B005: Utilisation de replace au lieu de strip pour éviter les faux nettoyages
        clean_content = response.content.replace("```json", "").replace("```", "").strip()
        result = json.loads(clean_content)

        return {
            "final_decision": result.get("final_decision", "Analyse terminée."),
            "requires_hitl": result.get("requires_hitl", True),
            "effective_cost_eur": float(result.get("effective_cost_eur", state["effective_cost_eur"])),
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "model_name": model_name,
        }
    except Exception as e:  # noqa: BLE001
        print(f"Erreur de parsing LLM: {e}")
        return {
            "final_decision": "Erreur de formatage IA - Escalade de sécurité.",
            "requires_hitl": True,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "model_name": model_name,
        }

def format_for_hitl(state: AgentState):
    """Prépare les métadonnées pour l'affichage dans la file d'attente manuelle (UI)."""
    return {"arbitration_summary": f"🔴 [ESCALADE REQUISE] {state.get('final_decision', '')}"}

def auto_resolve(state: AgentState):
    """Valide et clôture silencieusement l'incident sans intervention humaine."""
    return {"arbitration_summary": f"🟢 [RÉSOLUTION AUTO] {state.get('final_decision', '')}"}

# ==========================================
# 4. LOGIQUE DE ROUTAGE (CONDITIONAL EDGES)
# ==========================================
def route_arbitration(state: AgentState):
    if state.get("requires_hitl", False):
        return "hitl_queue"
    return "auto_resolve"

# ==========================================
# 5. ASSEMBLAGE DU GRAPHE LANGGRAPH
# ==========================================
workflow = StateGraph(AgentState)

workflow.add_node("analyzer", analyze_incident)
workflow.add_node("hitl_queue", format_for_hitl)
workflow.add_node("auto_resolve", auto_resolve)

workflow.set_entry_point("analyzer")
workflow.add_conditional_edges("analyzer", route_arbitration)

workflow.add_edge("hitl_queue", END)
workflow.add_edge("auto_resolve", END)

arbitration_agent = workflow.compile()

# ==========================================
# 6. POINT D'ENTRÉE PRINCIPAL
# ==========================================
def run_arbitration(data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Exécute l'arbitrage multi-agents à partir des données de télémétrie fournies."""
    if data is None:
        data = {}

    initial_state = {
        "truck_id": data.get("truck_id") or data.get("TruckId", "INCONNU"),
        "driver_name": data.get("driver_name") or data.get("DriverName", "Chauffeur"),
        "delay_minutes": int(data.get("delay_minutes") or data.get("DelayMinutes", 0)),
        "current_axis": data.get("axis") or data.get("CurrentAxis", "Axe standard"),
        "warehouse_id": data.get("warehouse_id") or data.get("WarehouseId", "WH-LIL"),
        "incident_reason": data.get("incident_reason") or data.get("IncidentReason", "Trafic nominal"),
        "driver_voice_transcript": data.get("driver_voice_transcript", ""),
        "warehouse_text_note": data.get("warehouse_text_note", ""),
        "rse_status": None,
        "dock_status": None,
        "final_decision": "",
        "requires_hitl": False,
        "effective_cost_eur": 0.0,
        "arbitration_summary": "",
        "model_name": "",
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "messages": [],
    }

    # Exécution synchrone du graphe LangGraph
    final_state = arbitration_agent.invoke(initial_state)

    # Nettoyage de l'historique des messages internes avant le renvoi JSON
    if "messages" in final_state:
        del final_state["messages"]

    return final_state
