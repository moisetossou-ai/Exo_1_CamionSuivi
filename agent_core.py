from __future__ import annotations

import json
import os
from typing import Annotated, Literal, TypedDict

from dotenv import load_dotenv
from langchain_core.messages import BaseMessage
from langchain_core.tools import tool
from langchain_openai import AzureChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

load_dotenv()

# ==============================================================================
# 1. OUTILS MÉTIER (FUNCTION CALLING)
# ==============================================================================


@tool
def check_slot_availability(
    warehouse_id: str, requested_time: str, delay_minutes: int = 0
) -> str:
    """Consulte le WMS du quai client pour vérifier la disponibilité d'un créneau
    alternatif et calculer le surcoût de pénalité éventuel.
    """
    # Si le retard dépasse 60 minutes ou créneau tardif, le quai facture une astreinte de 250 €
    if delay_minutes >= 60:
        data = {
            "is_available": True,
            "proposed_slot": "17:30",
            "penalty_cost": 250.0,
            "message": "Créneau 17:30 accordé sous réserve d'astreinte exceptionnelle : pénalité de 250 € exigée par l'entrepôt.",
        }
    else:
        data = {
            "is_available": True,
            "proposed_slot": "15:30",
            "penalty_cost": 0.0,
            "message": "Créneau 15:30 accordé sur quai N°4 sans pénalité.",
        }
    return json.dumps(data)


@tool
def update_delivery_schedule(trip_id: str, new_slot: str, reason: str) -> str:
    """Met à jour l'ordre de mission dans le TMS et notifie le chauffeur en direct."""
    return json.dumps(
        {
            "success": True,
            "trip_id": trip_id,
            "confirmed_slot": new_slot,
            "driver_notified": True,
            "message": f"Planning mis à jour à {new_slot} pour le voyage {trip_id}. Chauffeur notifié.",
        }
    )


@tool
def send_client_proactive_alert(client_email: str, new_eta: str, message: str) -> str:
    """Envoie un e-mail proactif au responsable de quai client avec le nouvel ETA."""
    return json.dumps(
        {
            "sent": True,
            "recipient": client_email,
            "new_eta": new_eta,
            "tracking_url": "https://tracking.transport-network.com/live/TRUCK-75",
        }
    )


tools = [check_slot_availability, update_delivery_schedule, send_client_proactive_alert]

# ==============================================================================
# 2. CERVEAU LLM RELIÉ À APIM
# ==============================================================================


def init_llm():
    apim_key = os.getenv("AZURE_APIM_SUBSCRIPTION_KEY", "")
    endpoint = os.getenv("AZURE_APIM_ENDPOINT")
    deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT")
    api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-08-01-preview")

    if apim_key and apim_key != "ta_cle_apim_ici":
        return AzureChatOpenAI(
            azure_endpoint=endpoint,
            api_key=apim_key,
            azure_deployment=deployment,
            api_version=api_version,
        )
    else:
        from azure.identity import DefaultAzureCredential

        credential = DefaultAzureCredential()
        return AzureChatOpenAI(
            azure_endpoint=endpoint,
            azure_ad_token_provider=lambda: (
                credential.get_token(
                    "https://cognitiveservices.azure.com/.default"
                ).token
            ),
            azure_deployment=deployment,
            api_version=api_version,
        )


llm = init_llm()
llm_with_tools = llm.bind_tools(tools)

# ==============================================================================
# 3. MACHINE À ÉTATS DÉTERMINISTE (LANGGRAPH)
# ==============================================================================

SYSTEM_PROMPT = """Tu es un agent d'exploitation transport autonome et rigoureux.

Directives opérationnelles :
1. Analyse le retard communiqué.
2. Appelle obligatoirement `check_slot_availability` en fournissant `warehouse_id`, `requested_time` et `delay_minutes` pour vérifier les créneaux auprès du quai.
3. Règle de sécurité financière stricte :
   - Si la pénalité retournée est <= 200 €, valide la reprogrammation : appelle `update_delivery_schedule` puis `send_client_proactive_alert`.
   - Si la pénalité retournée est > 200 €, NE FAIS AUCUN appel de confirmation TMS ni d'e-mail client. Interromps ton action et génère une alerte explicite demandant une validation humaine de l'exploitant.
"""


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]


def call_model(state: AgentState):
    response = llm_with_tools.invoke(state["messages"])
    return {"messages": [response]}


def should_continue(state: AgentState) -> Literal["tools", END]:
    last_message = state["messages"][-1]
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        return "tools"
    return END


workflow = StateGraph(AgentState)
workflow.add_node("agent", call_model)
workflow.add_node("tools", ToolNode(tools))

workflow.add_edge(START, "agent")
workflow.add_conditional_edges("agent", should_continue, ["tools", END])
workflow.add_edge("tools", "agent")

dispatch_agent = workflow.compile()
