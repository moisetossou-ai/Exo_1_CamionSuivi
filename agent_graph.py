from __future__ import annotations

"""
agent_graph.py - VERSION CONFORME RGPD & EU AI ACT
===============================================================================
GRAPHE MULTI-AGENTS D'ARBITRAGE LOGISTIQUE TEMPS RÉEL ALIMENTÉ PAR FABRIC KQL
===============================================================================

🎯 PRINCIPES D'ARCHITECTURE :
1. Confidentialité RGPD (Art. 5.1.c) :
   - Traitement exclusif de données pseudonymisées (DriverToken opaque).
   - Aucune transmission d'identité civile (nom/prénom) dans les prompts ou les logs.
2. Conformité EU AI Act (Système d'IA à haut risque - Annexe III) :
   - Zéro profilage ou scoring de performance RH du personnel roulant.
   - Surveillance humaine obligatoire (Human-in-the-Loop - HITL) sur fret sensible P3.
3. Résilience Cloud Enterprise-Grade :
   - Initialisation LLM tolérante aux pannes : bascule sans crash si les identifiants
     Azure OpenAI sont absents au démarrage du conteneur.
   - FinOps : Le nœud vigie (Monitor) filtre les cas simples en local à 0 token consommé.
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

DEPLOYMENT_NAME = (
    os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME")
    or os.getenv("AZURE_OPENAI_DEPLOYMENT")
    or "gpt-5-mini"
)


# =============================================================================
# INITIALISATION RÉSILIENTE DU MODÈLE DE LANGAGE (AZURE OPENAI / APIM)
# =============================================================================
def _init_resilient_llm() -> AzureChatOpenAI | None:
    """Instancie le client AzureChatOpenAI sans bloquer l'import en cas d'absence

    de clés ou d'identité gérée (Managed Identity).
    Garantit que le serveur FastAPI/Uvicorn démarre toujours sur le port 8000.
    """
    endpoint = os.getenv("AZURE_OPENAI_ENDPOINT") or os.getenv("AZURE_APIM_ENDPOINT")
    api_key = os.getenv("AZURE_OPENAI_API_KEY") or os.getenv(
        "AZURE_APIM_SUBSCRIPTION_KEY"
    )
    api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-08-01-preview")

    if not endpoint:
        print("ℹ️ [LLM INIT] Aucun endpoint configuré. Mode arbitrage local actif.")
        return None

    # Cas 1 : Authentification par Clé d'API (Azure OpenAI direct ou APIM)
    if api_key:
        try:
            return AzureChatOpenAI(
                azure_endpoint=endpoint,
                api_key=api_key,
                azure_deployment=DEPLOYMENT_NAME,
                api_version=api_version,
                temperature=1.0,  # Obligatoire pour gpt-5-mini (évite erreur 400)
            )
        except Exception as e:  # noqa: BLE001
            print(f"⚠️ [LLM INIT KEY ERROR] Repli sur simulation : {e}")
            return None

    # Cas 2 : Authentification sans secret via Managed Identity / Entra ID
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
    """Contrat d'état strict circulant entre les nœuds du graphe LangGraph.

    Tous les champs sont typés pour garantir la conformité aux schémas d'évaluation.
    """

    truck_id: str
    driver_token: str  # Pseudonyme RGPD (ex: DRV-901)
    delay_minutes: int
    current_axis: str
    warehouse_id: str
    incident_reason: str
    priority: int  # 1 (Standard), 2 (Prioritaire), 3 (Critique / Froid)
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
    """Filtre les dérives mineures directement en mémoire Python sans appeler de LLM.

    Économise 100% des tokens pour les retards < 15 min sans alerte vocale.
    """
    delay = state.get("delay_minutes", 0)
    voice = state.get("driver_voice_transcript") or ""
    priority = int(state.get("priority") or 1)

    if priority < 3 and delay < 15 and not voice:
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
    return {}


# =============================================================================
# 3. AGENT 2 : DISPATCHER (CONFORMITÉ RÉGLEMENTAIRE RSE TACHYGRAPHE)
# =============================================================================
async def dispatcher_node(state: LogisticsState) -> dict[str, Any]:
    """Interroge la fonction KQL 'CheckDriverRSE' sur Microsoft Fabric

    pour contrôler les temps de conduite légaux (Règlement CE 561/2006).
    """
    token = state["driver_token"]
    delay = state["delay_minutes"]
    rse_info = await query_driver_rse_fabric(token, delay)
    return {"rse_status": rse_info}


# =============================================================================
# 4. AGENT 3 : ROUTER (CAPACITÉ DES QUAIS & CRÉNEAUX WMS VIA FABRIC KQL)
# =============================================================================
async def router_node(state: LogisticsState) -> dict[str, Any]:
    """Interroge la fonction KQL 'CheckWarehouseDock' pour vérifier l'ouverture

    de l'entrepôt à l'heure d'arrivée estimée (ETA) et les surcoûts éventuels.
    """
    wh_id = state["warehouse_id"]
    projected_eta = datetime.now(UTC).replace(hour=17, minute=30, second=0)
    dock_info = await query_dock_availability_fabric(wh_id, projected_eta)
    return {"dock_status": dock_info}


# =============================================================================
# 5. AGENT 4 : SUPERVISEUR COGNITIF (ARBITRAGE LLM & CONFORMITÉ AI ACT)
# =============================================================================
async def supervisor_node(state: LogisticsState) -> dict[str, Any]:
    """Arbitre les situations complexes via Azure OpenAI ou le moteur de secours local.

    - Analyse l'impact opérationnel (fret / quais / chaîne du froid).
    - Respecte l'interdiction de profilage RH individuel (EU AI Act).
    - Enregistre la décision auditée dans Fabric Eventhouse.
    """
    rse = state.get("rse_status") or {}
    dock = state.get("dock_status") or {}

    theoretical_fee = float(dock.get("overtime_cost_eur", 0.0))
    break_needed = bool(rse.get("is_break_mandatory", False))
    break_min = int(rse.get("mandatory_break_minutes", 0))

    priority = int(state.get("priority") or 1)
    cargo = state.get("cargo_type") or "Marchandise standard"
    voice_msg = state.get("driver_voice_transcript") or "Aucun message audio transmis."
    wh_note = (
        state.get("warehouse_text_note") or "Aucune note transmise par l'entrepôt."
    )

    prompt = f"""Tu es le Superviseur IA d'une Tour de Contrôle Fret et Logistique.
Ton rôle est d'analyser EXCLUSIVEMENT la faisabilité opérationnelle de livraison (gestion des quais et chaîne du froid),
SANS porter de jugement d'évaluation de performance sur le travail du personnel roulant (Conformité EU AI Act).

1. TÉLÉMÉTRIE MATÉRIELLE & PSEUDONYMISÉE :
- Véhicule : {state["truck_id"]} (Réf Conducteur : {state["driver_token"]}) sur {state["current_axis"]}
- Niveau de priorité fret : NIVEAU {priority}/3 {"(CRITIQUE - TOLÉRANCE ZÉRO)" if priority == 3 else "(PRIORITAIRE)" if priority == 2 else "(STANDARD)"}
- Type de chargement : {cargo}
- Retard constaté : +{state["delay_minutes"]} min | Motif incident : {state["incident_reason"]}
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

    used_model = DEPLOYMENT_NAME
    p_tokens = 0
    c_tokens = 0
    t_tokens = 0

    # Inférence via Azure OpenAI si disponible
    if llm is not None:
        try:
            response = await llm.ainvoke(prompt)
            raw_content = response.content.strip()
            clean_json = raw_content.replace("```json", "").replace("```", "").strip()
            parsed = json.loads(clean_json)

            needs_hitl = bool(parsed.get("requires_hitl", True))
            effective_cost = float(parsed.get("effective_cost_eur", theoretical_fee))
            summary_text = str(parsed.get("arbitration_summary", raw_content))

            usage_meta = getattr(response, "usage_metadata", None) or {}
            resp_meta = getattr(response, "response_metadata", {}).get(
                "token_usage", {}
            )
            p_tokens = int(
                usage_meta.get("input_tokens") or resp_meta.get("prompt_tokens", 0)
            )
            c_tokens = int(
                usage_meta.get("output_tokens") or resp_meta.get("completion_tokens", 0)
            )
            t_tokens = int(
                usage_meta.get("total_tokens")
                or resp_meta.get("total_tokens", (p_tokens + c_tokens))
            )
        except Exception as e:  # noqa: BLE001
            print(
                f"⚠️ [SUPERVISOR FALLBACK] Inférence distante échouée ({e}), passage en arbitrage local."
            )
            needs_hitl = (
                (priority == 3)
                or ("panne" in voice_msg.lower())
                or (theoretical_fee > 100.0)
                or break_needed
            )
            effective_cost = (
                0.0
                if "dérogation" in wh_note.lower() and not break_needed
                else theoretical_fee
            )
            summary_text = f"[Secours local] Arbitrage déterministe suite à indisponibilité du LLM cloud ({e})."
            used_model = "Moteur de secours local (Résilience)"
    else:
        # Mode déterministe local direct si aucune clé API n'a été injectée
        has_critical = (priority == 3) or ("panne" in voice_msg.lower()) or break_needed
        has_derogation = "dérogation" in wh_note.lower()
        needs_hitl = has_critical or (theoretical_fee > 100.0 and not has_derogation)
        effective_cost = 0.0 if has_derogation and not break_needed else theoretical_fee
        summary_text = (
            "Arbitrage calculé par le moteur de règles autonome. "
            f"Escalade requise: {needs_hitl}, surcoût validé: {effective_cost} €."
        )
        used_model = "Moteur de règles autonome (Hors ligne)"

    decision = "ESCALATE_TO_HUMAN" if needs_hitl else "AUTO_RESOLVED"

    updated_dock = dict(dock)
    updated_dock["overtime_cost_eur"] = effective_cost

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
        "effective_cost_eur": effective_cost,
        "dock_status": updated_dock,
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
    """Détermine si le workflow continue vers les agents spécialisés

    ou s'arrête immédiatement après le filtre local du Monitor.
    """
    if state.get("final_decision") == "MAINTAIN_ROUTE":
        return END
    return "dispatcher"


# Construction du graphe
builder = StateGraph(LogisticsState)
builder.add_node("monitor", monitor_node)
builder.add_node("dispatcher", dispatcher_node)
builder.add_node("router", router_node)
builder.add_node("supervisor", supervisor_node)

# Définition des flux
builder.set_entry_point("monitor")
builder.add_conditional_edges(
    "monitor", should_continue, {END: END, "dispatcher": "dispatcher"}
)
builder.add_edge("dispatcher", "router")
builder.add_edge("router", "supervisor")
builder.add_edge("supervisor", END)

# Compilation du graphe multi-agents
logistics_agent_graph = builder.compile()
