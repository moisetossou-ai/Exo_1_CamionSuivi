import os
import sys

import pytest

# Ajoute le dossier racine au chemin Python pour pouvoir importer l'agent
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from agent_graph import LogisticsState, supervisor_node


@pytest.mark.asyncio
async def test_sla_priority_3_critical_delay():
    """Test le calcul SLA pour un fret P3 (tolérance 0, 15€/min, 500€ fixe)."""
    state: LogisticsState = {
        "truck_id": "TRUCK-TEST-1",
        "driver_token": "DRV-123",
        "current_axis": "A1",
        "warehouse_id": "WH-TEST",
        "priority": 3,
        "delay_minutes": 40,
        "incident_reason": "Test incident",
        "cargo_type": "Fret",
        "driver_voice_transcript": "",
        "warehouse_text_note": "",
        "rse_status": None,
        "dock_status": {"overtime_cost_eur": (40 * 15.0) + 500.0},
        "final_decision": None,
        "requires_hitl": False,
        "effective_cost_eur": 0.0,
        "arbitration_summary": None,
        "model_name": None,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }

    # Bloquer l'appel réel au LLM pour le test unitaire
    os.environ["USE_DEFAULT_AZURE_CREDENTIAL"] = "false"
    if "AZURE_OPENAI_API_KEY" in os.environ:
        del os.environ["AZURE_OPENAI_API_KEY"]

    result = await supervisor_node(state)
    expected_cost = (40 * 15.0) + 500.0  # 1100.0 €

    assert result["effective_cost_eur"] == expected_cost, (
        f"Erreur de calcul P3. Attendu: {expected_cost}"
    )
    assert result["requires_hitl"] is True, (
        "Un coût de 1100€ doit déclencher le HITL (>300€)"
    )


@pytest.mark.asyncio
async def test_sla_priority_1_nominal():
    """Test le calcul SLA pour un fret P1 sous la tolérance de 120 minutes."""
    state: LogisticsState = {
        "truck_id": "TRUCK-TEST-2",
        "driver_token": "DRV-123",
        "current_axis": "A1",
        "warehouse_id": "WH-TEST",
        "priority": 1,
        "delay_minutes": 45,
        "incident_reason": "Bouchon classique",
        "cargo_type": "Fret",
        "driver_voice_transcript": "",
        "warehouse_text_note": "",
        "rse_status": None,
        "dock_status": {"overtime_cost_eur": 0.0},
        "final_decision": None,
        "requires_hitl": False,
        "effective_cost_eur": 0.0,
        "arbitration_summary": None,
        "model_name": None,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }

    os.environ["USE_DEFAULT_AZURE_CREDENTIAL"] = "false"
    if "AZURE_OPENAI_API_KEY" in os.environ:
        del os.environ["AZURE_OPENAI_API_KEY"]

    result = await supervisor_node(state)
    assert result["effective_cost_eur"] == 0.0, (
        "Le coût doit être de 0€ car < 120min de retard"
    )
    assert result["requires_hitl"] is False
