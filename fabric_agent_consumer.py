from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from typing import Any

from dotenv import load_dotenv

# Charger .env sans écraser les variables injectées par Azure Container Apps
load_dotenv(override=False)

FOUNDRY_AGENT_ID = "tourcontrole-langgraph-supervisor"
FOUNDRY_AGENT_NAME = "TourDeControle-Supervisor"

# =============================================================================
# 0. INITIALISATION DU TRACING OPENTELEMETRY (MICROSOFT FOUNDRY & APP INSIGHTS)
# =============================================================================
tracer = None
APPINSIGHTS_CONN_STR = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING")

try:
    from opentelemetry import trace
    from opentelemetry.sdk.trace import SpanProcessor

    class FoundryAgentSpanProcessor(SpanProcessor):
        """Injecte automatiquement l'identité d'agent Nouveau Foundry sur tous les spans du worker."""

        def on_start(self, span: Any, parent_context: Any = None) -> None:
            span.set_attribute("gen_ai.agent.id", FOUNDRY_AGENT_ID)
            span.set_attribute("gen_ai.agent.name", FOUNDRY_AGENT_NAME)
            span.set_attribute("gen_ai.provider.name", "azure.ai.openai")

        def on_end(self, span: Any) -> None:
            pass

        def shutdown(self) -> None:
            pass

        def force_flush(self, timeout_millis: int = 30000) -> bool:
            return True

    if APPINSIGHTS_CONN_STR:
        os.environ.setdefault(
            "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", "true"
        )
        os.environ.setdefault("OTEL_SERVICE_NAME", "worker-agent-ia-langgraph")

        if not getattr(trace, "_tourcontrole_otel_configured", False):
            from azure.monitor.opentelemetry import configure_azure_monitor

            configure_azure_monitor(
                connection_string=APPINSIGHTS_CONN_STR,
                logger_name="tourcontrole.langgraph.agent",
            )
            trace._tourcontrole_otel_configured = True  # type: ignore[attr-defined]
            print(
                "✅ [TRACING] OpenTelemetry connecté à Microsoft Foundry & Application Insights."
            )

        provider = trace.get_tracer_provider()
        if hasattr(provider, "add_span_processor") and not getattr(
            provider, "_foundry_agent_processor_added", False
        ):
            provider.add_span_processor(FoundryAgentSpanProcessor())
            provider._foundry_agent_processor_added = True  # type: ignore[attr-defined]

    tracer = trace.get_tracer("tourcontrole.langgraph.agent")
except Exception as e:  # noqa: BLE001
    print(f"⚠️ [TRACING] OpenTelemetry non actif ({e}). Mode autonome activé.")

from azure.cosmos import CosmosClient, PartitionKey
from azure.eventhub.aio import EventHubConsumerClient

from agent_graph import logistics_agent_graph, normalize_model_name


def start_span(name: str):
    """Ouvre un span OpenTelemetry si le tracer est actif, sinon un contexte neutre."""
    if tracer is not None:
        return tracer.start_as_current_span(name)
    return nullcontext()


def _apply_foundry_agent_attributes(
    span: Any, operation_name: str = "invoke_agent"
) -> None:
    """Renseigne les attributs sémantiques GenAI exigés par l'onglet Traces du Nouveau Foundry."""
    if span is None:
        return
    span.set_attribute("gen_ai.system", "az.ai.openai")
    span.set_attribute("gen_ai.provider.name", "azure.ai.openai")
    span.set_attribute("gen_ai.operation.name", operation_name)
    span.set_attribute("gen_ai.agent.id", FOUNDRY_AGENT_ID)
    span.set_attribute("gen_ai.agent.name", FOUNDRY_AGENT_NAME)


def _compute_eta_fields(
    raw_eta: Any, now_dt: datetime, delay_minutes: int
) -> tuple[str, str]:
    """
    Formate l'ETA en heure locale lisible (HH:MM) et horodatage ISO 8601.
    Si aucune ETA n'est fournie par le graphe ou la trame, calcule une projection
    déterministe basée sur un temps de trajet résiduel moyen (120 min) + retard.
    """
    if raw_eta:
        eta_str = str(raw_eta).strip()
        try:
            parsed_dt = datetime.fromisoformat(eta_str)
            return parsed_dt.strftime("%H:%M"), parsed_dt.isoformat()
        except Exception:  # noqa: BLE001
            if len(eta_str) >= 5 and ":" in eta_str[:5]:
                return eta_str[:5], now_dt.isoformat()

    projected_dt = now_dt + timedelta(minutes=120 + max(0, delay_minutes))
    return projected_dt.strftime("%H:%M"), projected_dt.isoformat()


# =============================================================================
# CONFIGURATIONS
# =============================================================================
# 1. Zero-Trust APIM & Azure OpenAI
APIM_ENDPOINT = os.getenv("AZURE_APIM_ENDPOINT")
DEPLOYMENT_NAME = (
    os.getenv("AZURE_OPENAI_DEPLOYMENT")
    or os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME")
    or "gpt-4o-mini"
)

# 2. Microsoft Fabric Eventstream / Azure Event Hubs (Entrée)
CONNECTION_STR = os.getenv("FABRIC_CONSUMER_CONNECTION_STRING") or os.getenv(
    "FABRIC_EVENTSTREAM_CONNECTION_STRING"
)
EVENTHUB_NAME = os.getenv("FABRIC_CONSUMER_EVENTHUB_NAME") or os.getenv(
    "FABRIC_EVENTSTREAM_NAME"
)
CONSUMER_GROUP = os.getenv("FABRIC_CONSUMER_GROUP", "$Default")

# 3. Azure Cosmos DB (Sortie / État de la carte & Audit)
COSMOS_ENDPOINT = os.getenv("COSMOS_ENDPOINT")
COSMOS_KEY = os.getenv("COSMOS_KEY")
COSMOS_DATABASE = os.getenv("COSMOS_DATABASE", "TourDeControleDB")
COSMOS_CONTAINER = os.getenv("COSMOS_CONTAINER", "production_state")

# Référentiels métiers par défaut (Fret, TaxiTour, CarVisite)
DEFAULT_DOMAIN_CONFIGS: dict[str, dict[str, Any]] = {
    "FRET": {
        "domain_key": "FRET",
        "brand_name": "Tour de Contrôle",
        "travel_mode": "truck",
        "sla_matrix": {
            "3": {"tolerance": 0.0, "per_min": 15.0, "fixed": 500.0},
            "2": {"tolerance": 30.0, "per_min": 5.0, "fixed": 150.0},
            "1": {"tolerance": 120.0, "per_min": 1.5, "fixed": 50.0},
        },
        "critical_keywords": {
            "accident",
            "panne",
            "crevaison",
            "température",
            "temperature",
            "frigo",
            "chaine du froid",
            "chaîne du froid",
            "douane",
            "blessé",
            "incendie",
            "fuite",
            "vol",
            "urgence",
            "rse",
            "infraction",
        },
        "always_escalate_keywords": (
            "frigo",
            "température",
            "temperature",
            "chaîne du froid",
            "chaine du froid",
            "accident",
            "panne",
            "incendie",
            "blessé",
        ),
    },
    "TAXITOUR": {
        "domain_key": "TAXITOUR",
        "brand_name": "TaxiTour Dispatch",
        "travel_mode": "car",
        "sla_matrix": {
            "3": {"tolerance": 0.0, "per_min": 12.0, "fixed": 250.0},
            "2": {"tolerance": 15.0, "per_min": 4.0, "fixed": 80.0},
            "1": {"tolerance": 30.0, "per_min": 1.0, "fixed": 25.0},
        },
        "critical_keywords": {
            "accident",
            "panne",
            "crevaison",
            "vol",
            "avion",
            "aéroport",
            "aeroport",
            "cdg",
            "orly",
            "tgv",
            "embarquement",
            "vip",
            "amplitude",
            "relève",
            "releve",
            "urgence",
        },
        "always_escalate_keywords": (
            "vol",
            "avion",
            "cdg",
            "orly",
            "embarquement",
            "vip",
            "accident",
            "panne",
        ),
    },
    "CARVISITE": {
        "domain_key": "CARVISITE",
        "brand_name": "CarVisite Circuits",
        "travel_mode": "bus",
        "sla_matrix": {
            "3": {"tolerance": 0.0, "per_min": 18.0, "fixed": 400.0},
            "2": {"tolerance": 20.0, "per_min": 6.0, "fixed": 120.0},
            "1": {"tolerance": 45.0, "per_min": 2.0, "fixed": 40.0},
        },
        "critical_keywords": {
            "accident",
            "panne",
            "crevaison",
            "coupe-file",
            "coupe file",
            "louvre",
            "eiffel",
            "croisière",
            "croisiere",
            "groupe",
            "passagers",
            "climatisation",
            "manifestation",
            "rse",
            "urgence",
        },
        "always_escalate_keywords": (
            "coupe-file",
            "coupe file",
            "louvre",
            "eiffel",
            "croisière",
            "croisiere",
            "passagers",
            "accident",
            "panne",
            "crevaison",
        ),
    },
}

CRITICAL_KEYWORDS = DEFAULT_DOMAIN_CONFIGS["FRET"]["critical_keywords"]

# Délai de grâce par véhicule (15 min) pour éviter de re-déclencher l'IA en boucle
# sur le même incident télémétrique toutes les 30 secondes
TRUCK_AI_COOLDOWN_SECONDS = int(os.getenv("TRUCK_AI_COOLDOWN_SECONDS", "900"))
_TRUCK_LAST_AI_TS: dict[str, float] = {}

# Cache local pour la gouvernance runtime (Pause IA, Seuil HITL €, Modèle LLM validé)
_PAUSE_STATE: dict[str, Any] = {
    "last_check": 0.0,
    "ai_enabled": True,
    "hitl_threshold_eur": float(os.getenv("HITL_THRESHOLD_EUR", "300.0")),
    "llm_model": DEPLOYMENT_NAME,
}

# Cache local (15 s) pour le profil métier actif DOMAIN_PROFILE dans Cosmos DB
_DOMAIN_STATE: dict[str, Any] = {
    "last_check": 0.0,
    "profile": None,
}

# =============================================================================
# INITIALISATION AUTO-RÉPARATRICE DE COSMOS DB
# =============================================================================
container_client = None
if COSMOS_ENDPOINT and COSMOS_KEY:
    try:
        cosmos_client = CosmosClient(COSMOS_ENDPOINT, credential=COSMOS_KEY)
        db_client = cosmos_client.create_database_if_not_exists(id=COSMOS_DATABASE)
        container_client = db_client.create_container_if_not_exists(
            id=COSMOS_CONTAINER,
            partition_key=PartitionKey(path="/id"),
            default_ttl=-1,
        )
        print(
            f"✅ Connecté et initialisé sur Cosmos DB : {COSMOS_DATABASE}/{COSMOS_CONTAINER}"
        )
    except Exception as e:  # noqa: BLE001
        try:
            cosmos_client = CosmosClient(COSMOS_ENDPOINT, credential=COSMOS_KEY)
            db_client = cosmos_client.get_database_client(COSMOS_DATABASE)
            container_client = db_client.get_container_client(COSMOS_CONTAINER)
            print(f"✅ Connecté à Cosmos DB : {COSMOS_DATABASE}/{COSMOS_CONTAINER}")
        except Exception as inner_e:  # noqa: BLE001
            print(f"⚠️ Cosmos DB non initialisé : {e} / {inner_e}")


def get_runtime_governance() -> tuple[bool, float, str]:
    """
    Lit l'état du bouton Pause IA, le seuil HITL (€) et le modèle LLM validé
    depuis SYSTEM_HEARTBEAT avec cache de 5 secondes.
    """
    now = time.time()
    if now - float(_PAUSE_STATE["last_check"]) < 5.0:
        return (
            bool(_PAUSE_STATE["ai_enabled"]),
            float(_PAUSE_STATE["hitl_threshold_eur"]),
            str(_PAUSE_STATE["llm_model"]),
        )

    _PAUSE_STATE["last_check"] = now
    if not container_client:
        return (
            True,
            float(_PAUSE_STATE["hitl_threshold_eur"]),
            str(_PAUSE_STATE["llm_model"]),
        )

    try:
        hb = container_client.read_item(
            item="SYSTEM_HEARTBEAT", partition_key="SYSTEM_HEARTBEAT"
        )
        _PAUSE_STATE["ai_enabled"] = bool(hb.get("ai_enabled", True))
        if hb.get("hitl_threshold_eur") is not None:
            _PAUSE_STATE["hitl_threshold_eur"] = float(hb["hitl_threshold_eur"])
        if hb.get("llm_model"):
            _PAUSE_STATE["llm_model"] = normalize_model_name(str(hb["llm_model"]))
    except Exception:  # noqa: BLE001
        _PAUSE_STATE["ai_enabled"] = True

    return (
        bool(_PAUSE_STATE["ai_enabled"]),
        float(_PAUSE_STATE["hitl_threshold_eur"]),
        str(_PAUSE_STATE["llm_model"]),
    )


def get_active_domain_profile(ttl_seconds: float = 15.0) -> dict[str, Any]:
    """
    Lit le profil métier actif (DOMAIN_PROFILE) et ses franchises SLA depuis Cosmos DB
    avec cache TTL de 15 secondes et repli vers les barèmes par défaut du métier.
    """
    now = time.time()
    cached = _DOMAIN_STATE.get("profile")
    if cached is not None and (now - float(_DOMAIN_STATE["last_check"])) < ttl_seconds:
        return cached

    _DOMAIN_STATE["last_check"] = now
    doc: dict[str, Any] = {}
    if container_client is not None:
        try:
            raw = container_client.read_item(
                item="DOMAIN_PROFILE", partition_key="DOMAIN_PROFILE"
            )
            if isinstance(raw, dict):
                doc = raw
        except Exception:  # noqa: BLE001
            doc = {}

    domain_key = str(doc.get("domain_key") or "FRET").upper().strip()
    base = DEFAULT_DOMAIN_CONFIGS.get(domain_key, DEFAULT_DOMAIN_CONFIGS["FRET"])

    raw_matrix = doc.get("sla_matrix") if isinstance(doc.get("sla_matrix"), dict) else {}
    merged_matrix: dict[str, dict[str, float]] = {}
    for prio_key in ("1", "2", "3"):
        default_cfg = base["sla_matrix"][prio_key]
        custom_cfg = (
            raw_matrix.get(prio_key) if isinstance(raw_matrix.get(prio_key), dict) else {}
        )
        merged_matrix[prio_key] = {
            "tolerance": float(custom_cfg.get("tolerance", default_cfg["tolerance"])),
            "per_min": float(custom_cfg.get("per_min", default_cfg["per_min"])),
            "fixed": float(custom_cfg.get("fixed", default_cfg["fixed"])),
        }

    raw_depots = doc.get("depots") if isinstance(doc.get("depots"), list) else []
    clean_depots: list[dict[str, Any]] = []
    for dep in raw_depots:
        if not isinstance(dep, dict) or not dep.get("id"):
            continue
        clean_depots.append(
            {
                "id": str(dep.get("id") or "").upper().strip(),
                "name": str(dep.get("name") or "").strip(),
                "priority": int(float(dep.get("priority", 1))),
                "tolerance": float(dep.get("tolerance", 30.0)),
                "per_min": float(dep.get("per_min", 5.0)),
            }
        )

    profile = {
        "domain_key": domain_key,
        "brand_name": str(doc.get("brand_name") or base["brand_name"]),
        "travel_mode": str(doc.get("travel_mode") or base["travel_mode"]),
        "sla_matrix": merged_matrix,
        "depots": clean_depots,
        "critical_keywords": set(base["critical_keywords"]),
        "always_escalate_keywords": tuple(base["always_escalate_keywords"]),
        "llm_system_prompt": str(doc.get("llm_system_prompt") or "").strip(),
    }
    _DOMAIN_STATE["profile"] = profile
    return profile


def _get_priority_sla_tier(
    priority: int,
    domain_profile: dict[str, Any] | None = None,
    warehouse_id: str | None = None,
) -> dict[str, float]:
    """Retourne le palier SLA (tolerance, per_min, fixed) surchargé par le dépôt cible le cas échéant."""
    profile = domain_profile or get_active_domain_profile()
    matrix = profile.get("sla_matrix") or DEFAULT_DOMAIN_CONFIGS["FRET"]["sla_matrix"]
    key = "3" if priority >= 3 else ("2" if priority == 2 else "1")
    tier = matrix.get(key) or DEFAULT_DOMAIN_CONFIGS["FRET"]["sla_matrix"][key]
    resolved = {
        "tolerance": float(tier.get("tolerance", 0.0)),
        "per_min": float(tier.get("per_min", 1.5)),
        "fixed": float(tier.get("fixed", 50.0)),
    }

    clean_wh = str(warehouse_id or "").upper().strip()
    depots = profile.get("depots") if isinstance(profile.get("depots"), list) else []
    if clean_wh and depots:
        for dep in depots:
            if not isinstance(dep, dict):
                continue
            if str(dep.get("id") or "").upper().strip() == clean_wh:
                if dep.get("tolerance") is not None:
                    resolved["tolerance"] = float(dep["tolerance"])
                if dep.get("per_min") is not None:
                    resolved["per_min"] = float(dep["per_min"])
                break

    return resolved


def _estimate_deterministic_sla_cost(
    priority: int,
    delay: int,
    domain_profile: dict[str, Any] | None = None,
    warehouse_id: str | None = None,
) -> float:
    """Calcule le surcoût SLA déterministe selon la matrice métier et le contrat du dépôt cible."""
    tier = _get_priority_sla_tier(priority, domain_profile, warehouse_id=warehouse_id)
    tol = int(tier["tolerance"])
    per_min = tier["per_min"]
    fixed = tier["fixed"]

    if priority >= 3:
        billable = max(0, delay - tol)
        return round(billable * per_min + (fixed if delay > tol else 0.0), 2)

    billable = max(0, delay - tol)
    return round(billable * per_min + (fixed if billable > 0 else 0.0), 2)


def should_trigger_llm(
    event_data: dict[str, Any], domain_profile: dict[str, Any] | None = None
) -> tuple[bool, str, float]:
    """
    Filtre FinOps (Edge Gating) dynamique piloté par DOMAIN_PROFILE (Cosmos DB) :
    - Lit les franchises SLA (P1/P2/P3) et mots-clés critiques du métier actif (FRET, TAXITOUR, CARVISITE).
    - Résout 90 à 95 % des trames nominales ou sous franchise SLA à 0 token.
    - Applique un cooldown de 15 min par véhicule sur les incidents déjà analysés.
    Retourne : (trigger_ai: bool, reason_or_decision: str, deterministic_cost: float)
    """
    profile = domain_profile or get_active_domain_profile()
    domain_key = profile["domain_key"]
    domain_keywords = profile["critical_keywords"]

    truck_id = (
        str(event_data.get("TruckId") or event_data.get("truck_id") or "")
        .upper()
        .strip()
    )
    is_sim = "SIM" in truck_id or bool(event_data.get("is_simulation"))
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

    wh_id = str(
        event_data.get("WarehouseId")
        or event_data.get("warehouse_id")
        or event_data.get("destination")
        or ""
    ).strip()
    tier = _get_priority_sla_tier(priority, profile, warehouse_id=wh_id)
    tol_min = int(tier["tolerance"])
    det_cost = _estimate_deterministic_sla_cost(priority, delay, profile, warehouse_id=wh_id)

    # 0. Simulations manuelles depuis l'IHM ("Simuler Mon Camion / Taxi / Car")
    if is_sim and (delay >= 15 or incident not in {"ras", "nominal", ""}):
        return (
            True,
            f"[{domain_key}] Simulation opérateur déclenchée sur {truck_id} (+{delay} min)",
            det_cost,
        )

    # 0b. Cooldown anti-spam : évite de relancer l'agent IA à chaque trame GPS de 30s
    now = time.time()
    last_ai = _TRUCK_LAST_AI_TS.get(truck_id, 0.0)
    if not is_sim and (now - last_ai) < TRUCK_AI_COOLDOWN_SECONDS:
        return (
            False,
            f"[{domain_key}] Suivi continu post-analyse IA (cooldown actif sur {truck_id}, +{delay} min, 0 token).",
            det_cost,
        )

    # 1. Détection d'avaries critiques majeures propres au métier actif
    for kw in domain_keywords:
        if kw in combined_text:
            # Sur mission P1 standard avec retard modéré (<= min(30, franchise P1)), le moteur déterministe suffit
            p1_grace = min(30, max(15, tol_min))
            if priority == 1 and delay <= p1_grace and kw not in {"incendie", "blessé", "fuite", "vol"}:
                return (
                    False,
                    f"[{domain_key}] Incident mineur ('{kw}', +{delay} min) sur P1 absorbé automatiquement (0 token).",
                    det_cost,
                )
            return True, f"[{domain_key}] Avarie critique détectée ('{kw}')", det_cost

    # 2. Mission P3 (Sensible / VIP) : appel IA au-delà de la franchise P3 (min 20 min si franchise = 0)
    p3_trigger_min = max(20, tol_min + 1)
    if priority >= 3 and delay >= p3_trigger_min:
        return (
            True,
            f"[{domain_key}] Mission P3 Sensible hors franchise (+{delay} min, seuil {p3_trigger_min} min)",
            det_cost,
        )

    # 3. Mission P2 (Prioritaire) : appel IA au-delà de la franchise SLA dynamique
    if priority == 2 and delay > tol_min:
        return (
            True,
            f"[{domain_key}] Mission P2 Prioritaire hors franchise SLA (+{delay} min > {tol_min} min)",
            det_cost,
        )

    # 4. Mission P1 (Standard) : appel IA uniquement au-delà de la franchise SLA dynamique
    if priority == 1 and delay > tol_min:
        return (
            True,
            f"[{domain_key}] Retard majeur dépassant la franchise P1 (+{delay} min > {tol_min} min)",
            det_cost,
        )

    # --- CHEMIN COURT : RÉSOLUTION DÉTERMINISTE GRATUITE (0 TOKEN) ---
    if delay <= 15:
        return (
            False,
            f"[{domain_key}] Trafic nominal ou retard négligeable (<= 15 min). Validation automatique Rules Engine (0 token).",
            0.0,
        )

    return (
        False,
        f"[{domain_key}] Retard (+{delay} min) dans la franchise contractuelle P{priority} (<= {tol_min} min). Résolution autonome (0 token).",
        det_cost,
    )


def _should_escalate_to_human(
    *,
    priority: int,
    delay: int,
    cost_eur: float,
    hitl_threshold: float,
    is_sim: bool,
    llm_requested_hitl: bool,
    combined_text: str,
    domain_profile: dict[str, Any] | None = None,
) -> bool:
    """
    Garde-fou décisionnel HITL adapté au métier actif :
    - Escalade humaine si l'enjeu financier dépasse le seuil HITL (> 300 €),
      ou en cas d'alerte critique P3 propre au métier actif,
      ou lors d'une simulation critique manuelle.
    - Tous les dossiers P1/P2 <= seuil HITL sont résolus automatiquement par l'IA.
    """
    profile = domain_profile or get_active_domain_profile()
    escalate_kws = profile.get("always_escalate_keywords") or (
        "frigo",
        "température",
        "chaîne du froid",
        "chaine du froid",
        "accident",
        "panne",
    )

    if is_sim and (delay >= 45 or cost_eur > hitl_threshold or priority >= 3):
        return True

    if cost_eur > hitl_threshold:
        return True

    severe_p3_alert = priority >= 3 and (
        delay >= 30 or any(k in combined_text for k in escalate_kws)
    )
    if severe_p3_alert:
        return True

    if llm_requested_hitl and cost_eur <= hitl_threshold and priority < 3:
        return False

    return False


# === INTÉGRATION LANGGRAPH (RGPD + AZURE MAPS + KQL + TRACING FOUNDRY) ===


async def evaluate_and_arbitrate_async(
    event_data: dict[str, Any],
    selected_model: str | None = None,
    domain_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Exécute le graphe LangGraph complet (avec Azure Maps, KQL, RSE et Tracing Foundry)."""
    profile = domain_profile or get_active_domain_profile()
    truck_id = str(event_data.get("TruckId") or event_data.get("truck_id") or "INCONNU")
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
    lat_raw = event_data.get("Latitude") or event_data.get("latitude")
    lng_raw = event_data.get("Longitude") or event_data.get("longitude")
    target_model = normalize_model_name(
        selected_model
        or str(event_data.get("selected_model") or "")
        or str(_PAUSE_STATE.get("llm_model") or DEPLOYMENT_NAME)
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
        "selected_model": target_model,
        "latitude": float(lat_raw) if lat_raw is not None else None,
        "longitude": float(lng_raw) if lng_raw is not None else None,
        "cargo_type": event_data.get("CargoType") or event_data.get("cargo_type"),
        "driver_voice_transcript": event_data.get("DriverVoiceTranscript")
        or event_data.get("driver_voice_transcript"),
        "warehouse_text_note": event_data.get("WarehouseTextNote")
        or event_data.get("warehouse_text_note"),
        "domain_key": profile["domain_key"],
        "travel_mode": profile["travel_mode"],
        "sla_matrix": profile["sla_matrix"],
        "depots": profile.get("depots") or [],
        "domain_system_prompt": profile.get("llm_system_prompt") or None,
        "rse_status": None,
        "dock_status": None,
        "projected_eta": None,
        "eta_breakdown": None,
        "route_points": None,
        "final_decision": None,
        "requires_hitl": False,
        "effective_cost_eur": 0.0,
        "arbitration_summary": None,
        "model_name": target_model,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }

    with start_span(f"invoke_agent {FOUNDRY_AGENT_NAME}") as span:
        if span is not None:
            _apply_foundry_agent_attributes(span, operation_name="invoke_agent")
            span.set_attribute("gen_ai.conversation.id", truck_id)
            span.set_attribute("gen_ai.request.model", target_model)
            span.set_attribute("logistics.domain_key", profile["domain_key"])
            span.set_attribute("logistics.truck_id", truck_id)
            span.set_attribute("logistics.priority", priority)
            span.set_attribute("logistics.delay_minutes", delay_minutes)
            span.set_attribute("logistics.axis", current_axis)
            span.set_attribute("logistics.incident_reason", incident_reason)

        final_state = await logistics_agent_graph.ainvoke(initial_state)

        requires_human = bool(final_state.get("requires_hitl", False))
        cost_eur = float(final_state.get("effective_cost_eur", 0.0))
        decision_summary = str(
            final_state.get("arbitration_summary")
            or final_state.get("final_decision")
            or "Arbitrage terminé."
        )
        prompt_tokens = int(final_state.get("prompt_tokens", 0))
        completion_tokens = int(final_state.get("completion_tokens", 0))
        model_used = str(final_state.get("model_name") or target_model)
        dock_status = final_state.get("dock_status")
        projected_eta = final_state.get("projected_eta") or (
            dock_status.get("projected_eta") if isinstance(dock_status, dict) else None
        )
        eta_breakdown = final_state.get("eta_breakdown") or (
            dock_status.get("eta_breakdown") if isinstance(dock_status, dict) else None
        )
        route_points = final_state.get("route_points") or (
            dock_status.get("route_points") if isinstance(dock_status, dict) else None
        )

        if span is not None:
            span.set_attribute("logistics.requires_human", requires_human)
            span.set_attribute("logistics.cost_eur", cost_eur)
            span.set_attribute("logistics.decision", decision_summary)
            if eta_breakdown:
                span.set_attribute("logistics.eta_breakdown", str(eta_breakdown))
            span.set_attribute("gen_ai.request.model", model_used)
            span.set_attribute("gen_ai.response.model", model_used)
            span.set_attribute("gen_ai.usage.input_tokens", prompt_tokens)
            span.set_attribute("gen_ai.usage.output_tokens", completion_tokens)

        return {
            "requires_human": requires_human,
            "cost": cost_eur,
            "decision": decision_summary,
            "projected_eta": projected_eta,
            "eta_breakdown": eta_breakdown,
            "route_points": route_points,
            "effective_delay": int(final_state.get("delay_minutes") or delay_minutes),
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "model_name": model_used,
            "llm_prompt_sent": final_state.get("llm_prompt_sent") or "",
            "llm_raw_response": final_state.get("llm_raw_response") or decision_summary,
            "llm_latency_ms": int(final_state.get("llm_latency_ms") or 0),
            "llm_endpoint_used": str(final_state.get("llm_endpoint_used") or "Foundry / APIM"),
            "compliance_audit": final_state.get("compliance_audit") or {},
        }


async def on_event(partition_context, event):
    """Callback déclenché à chaque trame GPS reçue de Fabric Eventstream / Event Hubs."""
    raw_body = event.body_as_str(encoding="UTF-8")
    try:
        data = json.loads(raw_body)
    except Exception:  # noqa: BLE001
        data = {"raw": raw_body}

    truck_id = str(data.get("TruckId") or data.get("truck_id") or "INCONNU")
    if truck_id in {"INCONNU", "undefined"}:
        await partition_context.update_checkpoint(event)
        return

    delay = int(data.get("DelayMinutes") or data.get("delay_minutes") or 0)
    priority = int(data.get("Priority") or data.get("priority") or 1)
    is_sim = "SIM" in truck_id.upper() or bool(data.get("is_simulation"))
    incident_raw = str(
        data.get("IncidentReason") or data.get("incident_reason") or "RAS"
    )
    voice_raw = str(
        data.get("DriverVoiceTranscript") or data.get("driver_voice_transcript") or ""
    )
    combined_lower = f"{incident_raw} {voice_raw}".lower()

    with start_span(f"EventHub_Telemetry_{truck_id}") as root_span:
        if root_span is not None:
            _apply_foundry_agent_attributes(root_span, operation_name="invoke_agent")
            root_span.set_attribute("gen_ai.conversation.id", truck_id)

        ai_active, hitl_threshold, active_llm_model = await asyncio.to_thread(
            get_runtime_governance
        )
        domain_profile = await asyncio.to_thread(get_active_domain_profile)
        active_domain_key = domain_profile["domain_key"]

        # 1. Filtrage FinOps : Vérifier selon DOMAIN_PROFILE si l'événement justifie des tokens IA
        trigger_ai, filter_reason, rule_cost = should_trigger_llm(
            data, domain_profile=domain_profile
        )

        # 1b. Vérification du bouton Pause IA (les simulations manuelles passent toujours)
        if trigger_ai and not is_sim and not ai_active:
            trigger_ai = False
            filter_reason = f"⏸️ [PAUSE OPÉRATEUR] Arbitrage IA mis en pause manuellement ({filter_reason})."
            print(f"⏸️ [PAUSE IA] {truck_id} : Appel IA ignoré (Pause active).")

        ai_res = None
        if trigger_ai:
            _TRUCK_LAST_AI_TS[truck_id] = time.time()
            print(
                f"\n🤖 [AGENT IA • {active_domain_key} • {active_llm_model}] Anomalie détectée sur {truck_id} (P{priority}, +{delay} min) -> {filter_reason}"
            )
            try:
                ai_res = await evaluate_and_arbitrate_async(
                    data,
                    selected_model=active_llm_model,
                    domain_profile=domain_profile,
                )
                calibrated_hitl = _should_escalate_to_human(
                    priority=priority,
                    delay=delay,
                    cost_eur=float(ai_res["cost"]),
                    hitl_threshold=hitl_threshold,
                    is_sim=is_sim,
                    llm_requested_hitl=bool(ai_res["requires_human"]),
                    combined_text=combined_lower,
                    domain_profile=domain_profile,
                )
                ai_res["requires_human"] = calibrated_hitl
                if not calibrated_hitl:
                    ai_res["decision"] = (
                        f"[AUTO-RÉSOLU IA] {ai_res['decision']} "
                        f"(Enjeu {ai_res['cost']:.0f} € <= seuil HITL {hitl_threshold:.0f} €)."
                    )
                label = "HITL 🔴" if calibrated_hitl else "AUTO 🟢"
                tot_tok = ai_res["prompt_tokens"] + ai_res["completion_tokens"]
                print(
                    f"   => Décision IA : {label} (Coût: {ai_res['cost']}€ | ETA: {ai_res.get('projected_eta')} | Tokens: {tot_tok})"
                )
            except Exception as e:  # noqa: BLE001
                print(
                    f"❌ Erreur lors de l'appel Agentique (Fallback règles activé) : {e}"
                )
                fallback_hitl = _should_escalate_to_human(
                    priority=priority,
                    delay=delay,
                    cost_eur=float(rule_cost),
                    hitl_threshold=hitl_threshold,
                    is_sim=is_sim,
                    llm_requested_hitl=False,
                    combined_text=combined_lower,
                    domain_profile=domain_profile,
                )
                ai_res = {
                    "requires_human": fallback_hitl,
                    "cost": float(rule_cost),
                    "decision": (
                        f"[ALERTE SÉCURITÉ FALLBACK] {filter_reason} — Validation superviseur requise (enjeu {rule_cost:.0f} €)."
                        if fallback_hitl
                        else f"[AUTO-RÉSOLU FALLBACK] {filter_reason} — Traitement autonome sans escalade (enjeu {rule_cost:.0f} € <= {hitl_threshold:.0f} €)."
                    ),
                    "projected_eta": None,
                    "eta_breakdown": None,
                    "route_points": None,
                    "effective_delay": delay,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "model_name": active_llm_model,
                }
        else:
            print(
                f"⚡ [FINOPS 0-TOKEN] {truck_id} (P{priority}, +{delay} min) traité sans LLM."
            )

        # 2. Protection anti-écrasement : lecture de l'état précédent dans Cosmos DB
        existing_doc: dict[str, Any] = {}
        if container_client and not is_sim:
            try:
                existing_doc = await asyncio.to_thread(
                    container_client.read_item,
                    item=truck_id,
                    partition_key=truck_id,
                )
            except Exception:  # noqa: BLE001
                existing_doc = {}

        keep_existing_hitl = bool(
            existing_doc.get("requires_human")
            and not existing_doc.get("hitl_resolved", False)
            and ai_res is None
        )

        requires_human_val = (
            True
            if keep_existing_hitl
            else (ai_res["requires_human"] if ai_res else False)
        )
        cost_val = (
            float(existing_doc.get("cost_eur", rule_cost))
            if keep_existing_hitl
            else (ai_res["cost"] if ai_res else rule_cost)
        )
        decision_val = (
            str(existing_doc.get("decision", filter_reason))
            if keep_existing_hitl
            else (ai_res["decision"] if ai_res else filter_reason)
        )
        prompt_tok_val = (
            int(existing_doc.get("prompt_tokens", 0))
            if keep_existing_hitl
            else (ai_res["prompt_tokens"] if ai_res else 0)
        )
        comp_tok_val = (
            int(existing_doc.get("completion_tokens", 0))
            if keep_existing_hitl
            else (ai_res["completion_tokens"] if ai_res else 0)
        )
        model_val = (
            str(existing_doc.get("model_name", active_llm_model))
            if keep_existing_hitl
            else (ai_res["model_name"] if ai_res else "rules-engine-0-token")
        )

        # 3. Calcul de l'ETA et modélisation de l'état complet du camion
        now_dt = datetime.now(UTC)
        now_iso = now_dt.isoformat()
        effective_delay = (
            max(delay, int(existing_doc.get("delay_minutes", 0)))
            if keep_existing_hitl
            else (int(ai_res["effective_delay"]) if ai_res else delay)
        )
        raw_eta = (
            (ai_res.get("projected_eta") if ai_res else None)
            or data.get("ProjectedEta")
            or data.get("projected_eta")
            or data.get("Eta")
            or data.get("eta")
            or (existing_doc.get("projected_eta") if keep_existing_hitl else None)
        )
        eta_hhmm, eta_iso = _compute_eta_fields(raw_eta, now_dt, effective_delay)
        cur_lat = float(
            data.get("Latitude")
            or data.get("latitude")
            or existing_doc.get("latitude")
            or 46.603354
        )
        cur_lng = float(
            data.get("Longitude")
            or data.get("longitude")
            or existing_doc.get("longitude")
            or 1.888334
        )

        # Suivi dynamique de la polyligne Azure Maps pendant le cooldown :
        # - Si un dossier HITL est en attente (keep_existing_hitl), on préserve intégralement
        #   l'itinéraire Azure Maps et la justification ETA d'origine sans jamais les écraser.
        # - Sinon, si le véhicule avance le long du tracé (<= ~15 km), on tronque la portion parcourue.
        existing_route = existing_doc.get("route_points")
        existing_breakdown = existing_doc.get("eta_breakdown")
        if (
            ai_res is None
            and not keep_existing_hitl
            and isinstance(existing_route, list)
            and len(existing_route) >= 2
        ):
            valid_pts = [
                [float(pt[0]), float(pt[1])]
                for pt in existing_route
                if isinstance(pt, (list, tuple)) and len(pt) >= 2
            ]
            if len(valid_pts) >= 2:
                closest_idx = min(
                    range(len(valid_pts)),
                    key=lambda idx: (valid_pts[idx][0] - cur_lat) ** 2
                    + (valid_pts[idx][1] - cur_lng) ** 2,
                )
                d_lat = abs(valid_pts[closest_idx][0] - cur_lat)
                d_lng = abs(valid_pts[closest_idx][1] - cur_lng)
                if d_lat > 0.15 or d_lng > 0.15:
                    existing_route = None
                    existing_breakdown = None
                elif len(valid_pts) > 2:
                    remaining_pts = valid_pts[closest_idx:]
                    if len(remaining_pts) >= 2:
                        existing_route = [[cur_lat, cur_lng], *remaining_pts[1:]]

        eta_breakdown = (
            (ai_res.get("eta_breakdown") if ai_res else None)
            or existing_breakdown
            or f"Projection déterministe : {eta_hhmm} (+{effective_delay} min)"
        )
        route_points = (
            (ai_res.get("route_points") if ai_res else None)
            or existing_route
        )

        document = {
            "id": truck_id,
            "truck_id": truck_id,
            "license_plate": data.get("LicensePlate")
            or data.get("license_plate")
            or existing_doc.get("license_plate")
            or "XX-000-XX",
            "driver_token": data.get("DriverToken")
            or data.get("driver_token")
            or existing_doc.get("driver_token")
            or "--",
            "timestamp": data.get("Timestamp") or data.get("timestamp") or now_iso,
            "latitude": data.get("Latitude")
            or data.get("latitude")
            or existing_doc.get("latitude")
            or 46.603354,
            "longitude": data.get("Longitude")
            or data.get("longitude")
            or existing_doc.get("longitude")
            or 1.888334,
            "domain_key": active_domain_key,
            "priority": priority,
            "cargo": data.get("CargoType")
            or data.get("cargo_type")
            or existing_doc.get("cargo")
            or "Fret",
            "axis": data.get("CurrentAxis")
            or data.get("axis")
            or existing_doc.get("axis")
            or "Axe Principal",
            "warehouse_id": str(
                data.get("WarehouseId")
                or data.get("warehouse_id")
                or existing_doc.get("warehouse_id")
                or "WH-GEN"
            ),
            "delay_minutes": effective_delay,
            "eta": eta_hhmm,
            "projected_eta": eta_iso,
            "eta_calculated": eta_hhmm,
            "delayed_eta": eta_hhmm,
            "eta_breakdown": eta_breakdown,
            "route_points": route_points,
            "incident_reason": incident_raw
            if incident_raw != "RAS"
            else (existing_doc.get("incident_reason") or "RAS"),
            "requires_human": requires_human_val,
            "requires_hitl": requires_human_val,
            "hitl_resolved": not requires_human_val,
            "status": "PENDING_HITL"
            if requires_human_val
            else ("AUTO_RESOLVED" if ai_res else "NOMINAL"),
            "cost_eur": cost_val,
            "effective_cost_eur": cost_val,
            "decision": decision_val,
            "arbitration_summary": decision_val,
            "prompt_tokens": prompt_tok_val,
            "completion_tokens": comp_tok_val,
            "total_tokens": prompt_tok_val + comp_tok_val,
            "model_name": model_val,
            "llm_prompt_sent": str(ai_res.get("llm_prompt_sent") or "")
            if ai_res
            else str(existing_doc.get("llm_prompt_sent") or ""),
            "llm_raw_response": str(ai_res.get("llm_raw_response") or decision_val)
            if ai_res
            else str(existing_doc.get("llm_raw_response") or decision_val),
            "llm_latency_ms": int(ai_res.get("llm_latency_ms") or 0)
            if ai_res
            else int(existing_doc.get("llm_latency_ms") or 0),
            "llm_endpoint_used": str(
                ai_res.get("llm_endpoint_used") or "Foundry / APIM"
            )
            if ai_res
            else str(existing_doc.get("llm_endpoint_used") or "Foundry / APIM"),
            "compliance_audit": (ai_res.get("compliance_audit") or {})
            if ai_res
            else (existing_doc.get("compliance_audit") or {}),
        }

        if root_span is not None:
            root_span.set_attribute("logistics.truck_id", truck_id)
            root_span.set_attribute("logistics.priority", priority)
            root_span.set_attribute("logistics.delay_minutes", effective_delay)
            root_span.set_attribute("logistics.projected_eta", eta_iso)
            root_span.set_attribute(
                "finops.mode", "llm-langgraph" if ai_res else "0-token-rules"
            )
            root_span.set_attribute("gen_ai.request.model", str(document["model_name"]))
            root_span.set_attribute(
                "gen_ai.response.model", str(document["model_name"])
            )
            root_span.set_attribute("gen_ai.usage.input_tokens", prompt_tok_val)
            root_span.set_attribute("gen_ai.usage.output_tokens", comp_tok_val)

        # 4. Persistance dans Cosmos DB
        if container_client:
            try:
                await asyncio.to_thread(container_client.upsert_item, document)
                print(
                    f"💾 [COSMOS] État mis à jour pour {truck_id} (HITL={requires_human_val}, ETA={eta_hhmm})"
                )

                # Auto-archivage de la consommation de tokens et de l'historique d'arbitrage (TTL 90j)
                if ai_res is not None and (
                    document["prompt_tokens"] > 0
                    or document["completion_tokens"] > 0
                    or requires_human_val
                ):
                    usage_doc = {
                        "id": f"HIST-USAGE-{uuid.uuid4().hex[:10]}",
                        "truck_id": truck_id,
                        "driver_token": document["driver_token"],
                        "axis": document["axis"],
                        "warehouse_id": str(
                            data.get("WarehouseId")
                            or data.get("warehouse_id")
                            or existing_doc.get("warehouse_id")
                            or "WH-GEN"
                        ),
                        "incident_reason": document["incident_reason"],
                        "type": "HISTORY_USAGE",
                        "ttl": 7776000,
                        "model_name": document["model_name"],
                        "prompt_tokens": document["prompt_tokens"],
                        "completion_tokens": document["completion_tokens"],
                        "total_tokens": document["total_tokens"],
                        "requires_hitl": requires_human_val,
                        "requires_human": requires_human_val,
                        "cost_eur": cost_val,
                        "decision": decision_val,
                        "llm_prompt_sent": str(ai_res.get("llm_prompt_sent") or ""),
                        "llm_raw_response": str(ai_res.get("llm_raw_response") or decision_val),
                        "llm_latency_ms": int(ai_res.get("llm_latency_ms") or 0),
                        "llm_endpoint_used": str(ai_res.get("llm_endpoint_used") or "Foundry / APIM"),
                        "compliance_audit": ai_res.get("compliance_audit") or {},
                        "domain_key": active_domain_key,
                        "priority": priority,
                        "delay_minutes": effective_delay,
                        "eta": eta_hhmm,
                        "projected_eta": eta_iso,
                        "eta_calculated": eta_hhmm,
                        "delayed_eta": eta_hhmm,
                        "eta_breakdown": eta_breakdown,
                        "iso_time": now_iso,
                    }
                    await asyncio.to_thread(container_client.upsert_item, usage_doc)

            except Exception as e:  # noqa: BLE001
                print(f"❌ [COSMOS] Échec de l'enregistrement pour {truck_id} : {e}")

    # 5. Validation de la lecture sur l'Event Hub
    await partition_context.update_checkpoint(event)


async def main():
    if not CONNECTION_STR or not EVENTHUB_NAME:
        print("❌ ERREUR : Chaîne de connexion Event Hub manquante.")
        return

    print(f"🎧 Agent Consommateur connecté au Hub : {EVENTHUB_NAME}")
    print(
        "   En attente des trames télématiques (Filtrage FinOps & Arbitrage LangGraph actifs)...\n"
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
