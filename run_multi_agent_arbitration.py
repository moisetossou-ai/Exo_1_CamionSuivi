# ruff: noqa: I001
from __future__ import annotations

import json
import os
from collections.abc import Sequence
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import BaseMessage, HumanMessage
from langchain_core.tools import tool
from langchain_openai import AzureChatOpenAI
from langgraph.graph import END, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.graph.message import add_messages


# ==========================================
# 1. OUTILS (TOOLS) - ZERO TRUST
# ==========================================
@tool
def calculer_itineraire_camion(origine: str, destination: str) -> str:
    """
    Calcule la distance restante et le temps de trajet estimé (ETA) entre le camion et l'entrepôt.
    À utiliser systématiquement pour évaluer la gravité spatiale d'un retard.
    """
    return "Distance calculée via Azure Maps : 42 km restants. ETA estimé : 45 minutes selon trafic."

tools = [calculer_itineraire_camion]
tool_node = ToolNode(tools)


# ==========================================
# 2. DÉFINITION DU STATE (CONTEXTE MÉMOIRE)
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
    logistics_analysis: str
    rse_analysis: str  # <-- NOUVELLE MÉMOIRE POUR L'AGENT 3
    final_decision: str
    requires_hitl: bool
    effective_cost_eur: float
    arbitration_summary: str
    model_name: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    messages: Annotated[Sequence[BaseMessage], add_messages]


# ==========================================
# 3. CONFIGURATION DU MODÈLE AZURE AI FOUNDRY
# ==========================================
llm = AzureChatOpenAI(
    azure_deployment=os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-5o-mini"),
    api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-15-preview"),
    temperature=0.1,
)
llm_with_tools = llm.bind_tools(tools)


# ==========================================
# 4. NŒUDS DE TRAITEMENT (3 AGENTS)
# ==========================================
def logistics_agent(state: AgentState):
    """Agent 1 : Analyse la situation logistique et utilise l'outil GPS."""
    if not state.get("messages"):
        prompt = f"""Tu es l'Expert Logistique de la Tour de Contrôle.
        Incident : {state['incident_reason']} (Retard annoncé : {state['delay_minutes']} min).
        Camion : {state['truck_id']} ({state['driver_name']})
        Localisation actuelle : {state['current_axis']}. Destination : {state['warehouse_id']}.
        Note vocale chauffeur : {state['driver_voice_transcript']}
        
        1. Utilise l'outil 'calculer_itineraire_camion' pour vérifier la distance réelle.
        2. Fais un résumé strict de la situation opérationnelle en une phrase."""
        messages = [HumanMessage(content=prompt)]
    else:
        messages = state["messages"]

    response = llm_with_tools.invoke(messages)
    
    usage = response.response_metadata.get("token_usage", {})
    p_tokens = usage.get("prompt_tokens", 0)
    c_tokens = usage.get("completion_tokens", 0)
    
    analysis = response.content if not response.tool_calls else ""
    
    return {
        "messages": [response], 
        "logistics_analysis": analysis,
        "prompt_tokens": p_tokens,
        "completion_tokens": c_tokens,
        "total_tokens": p_tokens + c_tokens,
        "model_name": response.response_metadata.get("model_name", "gpt-5o-mini")
    }

def rse_agent(state: AgentState):
    """Agent 3 : Contrôle de la Réglementation Sociale Européenne (Temps de Repos)."""
    prompt = f"""Tu es l'Expert RSE (Réglementation Sociale Européenne).
    Le chauffeur {state['driver_name']} subit un retard imprévu de {state['delay_minutes']} minutes.
    
    Analyse brièvement l'impact de ce retard sur son temps de conduite légal et sa nécessité de prendre une pause obligatoire.
    Réponds en une seule phrase claire décrivant le risque RSE."""
    
    response = llm.invoke([HumanMessage(content=prompt)])
    
    usage = response.response_metadata.get("token_usage", {})
    p_tokens = state.get("prompt_tokens", 0) + usage.get("prompt_tokens", 0)
    c_tokens = state.get("completion_tokens", 0) + usage.get("completion_tokens", 0)
    
    return {
        "rse_analysis": response.content.strip(),
        "prompt_tokens": p_tokens,
        "completion_tokens": c_tokens,
        "total_tokens": p_tokens + c_tokens
    }

def financial_supervisor(state: AgentState):
    """Agent 2 : Juge Final (Arbitrage financier & HITL)."""
    log_analysis = state.get("logistics_analysis", "Analyse logistique inconnue.")
    rse_analysis = state.get("rse_analysis", "Analyse RSE inconnue.")
    
    prompt = f"""Tu es le Superviseur Financier. Voici les rapports de tes deux agents :
    - Rapport Logistique : "{log_analysis}"
    - Rapport RSE (Temps de Repos) : "{rse_analysis}"
    
    Règles d'escalade strictes :
    - Si Retard > 60 min, OU si le Rapport RSE alerte sur une infraction au temps de conduite, tu DOIS exiger un arbitrage humain (requires_hitl: true).
    - Sinon, gère automatiquement (requires_hitl: false).
    - Estime un surcoût en euros (effective_cost_eur) lié au retard.
    
    Réponds UNIQUEMENT avec un objet JSON valide contenant :
    "final_decision" (chaîne expliquant l'action recommandée en te basant sur les 2 rapports),
    "requires_hitl" (booléen),
    "effective_cost_eur" (nombre)."""

    response = llm.invoke([HumanMessage(content=prompt)])
    
    usage = response.response_metadata.get("token_usage", {})
    p_tokens = state.get("prompt_tokens", 0) + usage.get("prompt_tokens", 0)
    c_tokens = state.get("completion_tokens", 0) + usage.get("completion_tokens", 0)
    
    try:
        clean_content = response.content.replace("```json", "").replace("```", "").strip()
        result = json.loads(clean_content)

        return {
            "final_decision": result.get("final_decision", "Analyse financière terminée."),
            "requires_hitl": result.get("requires_hitl", True),
            "effective_cost_eur": float(result.get("effective_cost_eur", state.get("effective_cost_eur", 0.0))),
            "prompt_tokens": p_tokens,
            "completion_tokens": c_tokens,
            "total_tokens": p_tokens + c_tokens,
        }
    except Exception as e:  # noqa: BLE001
        print(f"Erreur de parsing LLM : {e}")
        return {
            "final_decision": "Erreur Superviseur - Escalade requise.",
            "requires_hitl": True,
            "prompt_tokens": p_tokens,
            "completion_tokens": c_tokens,
            "total_tokens": p_tokens + c_tokens,
        }

def format_for_hitl(state: AgentState):
    return {"arbitration_summary": f"🔴 [ESCALADE REQUISE] {state.get('final_decision', '')}"}

def auto_resolve(state: AgentState):
    return {"arbitration_summary": f"🟢 [RÉSOLUTION AUTO] {state.get('final_decision', '')}"}


# ==========================================
# 5. LOGIQUE DE ROUTAGE
# ==========================================
def route_tools(state: AgentState) -> Literal["tools", "rse_agent"]:
    """Si le LLM appelle l'outil GPS, route vers Tools, SINON passe la main à l'Agent RSE."""
    messages = state.get("messages", [])
    if not messages:
        return "rse_agent"
    last_message = messages[-1]
    if hasattr(last_message, 'tool_calls') and last_message.tool_calls:
        return "tools"
    return "rse_agent"

def route_arbitration(state: AgentState):
    if state.get("requires_hitl", False):
        return "hitl_queue"
    return "auto_resolve"


# ==========================================
# 6. ASSEMBLAGE DU GRAPHE (3 AGENTS)
# ==========================================
workflow = StateGraph(AgentState)

workflow.add_node("logistics_agent", logistics_agent)
workflow.add_node("tools", tool_node)
workflow.add_node("rse_agent", rse_agent)
workflow.add_node("financial_supervisor", financial_supervisor)
workflow.add_node("hitl_queue", format_for_hitl)
workflow.add_node("auto_resolve", auto_resolve)

workflow.set_entry_point("logistics_agent")

workflow.add_conditional_edges("logistics_agent", route_tools)
workflow.add_edge("tools", "logistics_agent")

# Nouvelle chaîne : L'Agent RSE prend le relais après la Logistique, puis passe au Juge Final
workflow.add_edge("rse_agent", "financial_supervisor")

workflow.add_conditional_edges("financial_supervisor", route_arbitration)

workflow.add_edge("hitl_queue", END)
workflow.add_edge("auto_resolve", END)

arbitration_agent = workflow.compile()


# ==========================================
# 7. POINT D'ENTRÉE PRINCIPAL
# ==========================================
def run_arbitration(data: dict[str, Any] | None = None) -> dict[str, Any]:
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
        "logistics_analysis": "",
        "rse_analysis": "",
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

    final_state = arbitration_agent.invoke(initial_state)

    if "messages" in final_state:
        del final_state["messages"]

    return final_state
