import pytest
from core.agent_graph import LogisticsState, supervisor_node


def _build_base_state(
    *,
    truck_id: str,
    priority: int,
    delay_minutes: int,
    overtime_cost_eur: float,
    incident_reason: str = "Incident test",
) -> LogisticsState:
    """Construit un état LogisticsState complet pour les tests unitaires SLA."""
    return {
        "truck_id": truck_id,
        "driver_token": "DRV-123",
        "current_axis": "A1",
        "warehouse_id": "WH-TEST",
        "priority": priority,
        "delay_minutes": delay_minutes,
        "incident_reason": incident_reason,
        "cargo_type": "Fret",
        "driver_voice_transcript": "",
        "warehouse_text_note": "",
        "rse_status": None,
        "dock_status": {"overtime_cost_eur": overtime_cost_eur},
        "final_decision": None,
        "requires_hitl": False,
        "effective_cost_eur": 0.0,
        "arbitration_summary": None,
        "model_name": None,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }


@pytest.fixture(autouse=True)
def disable_azure_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    """Empêche tout appel réel à Azure OpenAI et isole les variables d'environnement."""
    monkeypatch.setenv("USE_DEFAULT_AZURE_CREDENTIAL", "false")
    monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)


@pytest.mark.asyncio
async def test_sla_priority_3_critical_delay() -> None:
    """Vérifie le calcul SLA P3 (0 min tolérance, 15€/min + 500€) et le déclenchement HITL."""
    expected_cost = (40 * 15.0) + 500.0  # 1100.0 €
    state = _build_base_state(
        truck_id="TRUCK-TEST-P3",
        priority=3,
        delay_minutes=40,
        overtime_cost_eur=expected_cost,
        incident_reason="Panne essieu sur fret critique",
    )

    result = await supervisor_node(state)

    assert result["effective_cost_eur"] == expected_cost
    assert result["requires_hitl"] is True


@pytest.mark.asyncio
async def test_sla_priority_1_nominal_under_tolerance() -> None:
    """Vérifie qu'un fret P1 sous les 120 min de tolérance coûte 0€ sans HITL."""
    state = _build_base_state(
        truck_id="TRUCK-TEST-P1",
        priority=1,
        delay_minutes=45,
        overtime_cost_eur=0.0,
        incident_reason="Ralentissement trafic A1",
    )

    result = await supervisor_node(state)

    assert result["effective_cost_eur"] == 0.0
    assert result["requires_hitl"] is False


@pytest.mark.asyncio
async def test_sla_hitl_threshold_boundary() -> None:
    """Vérifie la frontière exacte du seuil HITL à 300€ (<= 300€ auto, > 300€ HITL)."""
    state_at_limit = _build_base_state(
        truck_id="TRUCK-TEST-LIMIT-300",
        priority=2,
        delay_minutes=60,
        overtime_cost_eur=300.0,
    )
    state_above_limit = _build_base_state(
        truck_id="TRUCK-TEST-LIMIT-301",
        priority=2,
        delay_minutes=61,
        overtime_cost_eur=305.0,
    )

    res_at = await supervisor_node(state_at_limit)
    res_above = await supervisor_node(state_above_limit)

    assert res_at["requires_hitl"] is False
    assert res_above["requires_hitl"] is True