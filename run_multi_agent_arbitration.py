from __future__ import annotations

"""run_multi_agent_arbitration.py

Point d'entrée du flux d'arbitrage multi-agents pour la gestion d'incidents logistiques.
"""

from typing import Any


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
        "incident_reason": data.get("incident_reason")
        or data.get("IncidentReason", "Trafic nominal"),
        "driver_voice_transcript": data.get("driver_voice_transcript", ""),
        "warehouse_text_note": data.get("warehouse_text_note", ""),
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

    # Retourne l'état initial (ou invoque ton graphe compilé ici)
    return initial_state
