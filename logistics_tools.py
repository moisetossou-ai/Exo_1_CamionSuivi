from __future__ import annotations
"""logistics_tools.py

Outils déterministes pour l'architecture multi-agents logistique.
"""

from typing import Any

# Simulation de la base opérationnelle WMS / Flotte
DRIVERS_DB = {
    "Marc Dubois": {"remaining_driving_minutes": 75, "daily_rest_due": False},
    "Sophie Martin": {"remaining_driving_minutes": 25, "daily_rest_due": True},
    "Thomas Leroy": {"remaining_driving_minutes": 180, "daily_rest_due": False},
    "Yassine Benali": {"remaining_driving_minutes": 50, "daily_rest_due": False},
}

WAREHOUSE_DOCKS = {
    "WH-LIL": {
        "closing_time": "18:00",
        "overtime_cost_per_hour": 120,
        "slots_available": True,
    },
    "WH-LYO": {
        "closing_time": "16:30",
        "overtime_cost_per_hour": 150,
        "slots_available": False,
    },
    "WH-BDX": {
        "closing_time": "19:00",
        "overtime_cost_per_hour": 90,
        "slots_available": True,
    },
    "WH-GEN": {
        "closing_time": "17:00",
        "overtime_cost_per_hour": 100,
        "slots_available": True,
    },
}


def check_driver_compliance(driver_name: str, delay_minutes: int) -> dict[str, Any]:
    """Vérifie la conformité RSE (temps de conduite continu et pause obligatoire)."""
    driver_info = DRIVERS_DB.get(
        driver_name, {"remaining_driving_minutes": 60, "daily_rest_due": False}
    )
    remaining = driver_info["remaining_driving_minutes"]

    # Si le retard consomme le budget de conduite restant
    violation = delay_minutes > remaining
    mandatory_break_needed = violation or driver_info["daily_rest_due"]

    return {
        "driver": driver_name,
        "remaining_conduite_min": remaining,
        "conduite_violation": violation,
        "pause_obligatoire_requise": mandatory_break_needed,
        "penalite_pause_min": 45 if mandatory_break_needed else 0,
    }


def check_dock_availability(
    warehouse_id: str, delayed_eta_str: str
) -> dict[str, Any]:
    """Vérifie si le quai de l'entrepôt peut accueillir le camion à la nouvelle heure d'arrivée."""
    wh = WAREHOUSE_DOCKS.get(warehouse_id, WAREHOUSE_DOCKS["WH-GEN"])
    closing_hour, closing_min = map(int, wh["closing_time"].split(":"))

    try:
        eta_hour, eta_min = map(int, delayed_eta_str.split(":"))
        eta_minutes_total = eta_hour * 60 + eta_min
        closing_minutes_total = closing_hour * 60 + closing_min
        is_after_closing = eta_minutes_total > closing_minutes_total
    except (ValueError, TypeError, AttributeError):
        is_after_closing = False

    dock_fee = 0
    if is_after_closing or not wh["slots_available"]:
        dock_fee = wh["overtime_cost_per_hour"]

    return {
        "warehouse_id": warehouse_id,
        "closing_time": wh["closing_time"],
        "is_after_closing": is_after_closing,
        "quai_disponible": wh["slots_available"] and not is_after_closing,
        "surcout_quai_eur": dock_fee,
    }


def calculate_reroute_options(axis: str, delay_minutes: int) -> dict[str, Any]:
    """Propose deux options de contournement et leur estimation financière."""
    # Option A : Itinéraire de délestage via autoroute à péage
    time_saved_a = min(delay_minutes, 30)
    cost_a = 45  # Péage + surconsommation carburant

    # Option B : Maintien de l'axe nominal avec attente quai
    cost_b = 80 if delay_minutes > 20 else 0

    return {
        "option_a": {
            "name": "Délestage Autoroute Express",
            "gain_temps_min": time_saved_a,
            "cout_carburant_peage_eur": cost_a,
        },
        "option_b": {
            "name": "Maintien itinéraire initial",
            "gain_temps_min": 0,
            "cout_attente_eur": cost_b,
        },
    }
