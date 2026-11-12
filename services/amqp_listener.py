from __future__ import annotations

import asyncio
import json
import logging
import os
from contextlib import nullcontext
from datetime import UTC, datetime
from typing import Any

from azure.eventhub.aio import EventHubConsumerClient

from agent_graph import logistics_agent_graph
from state_store import (
    get_partition_checkpoint,
    save_hitl_dossier,
    save_partition_checkpoint,
)

logger = logging.getLogger("ControlTower-AMQP")

CONNECTION_STR = os.getenv("FABRIC_CONSUMER_CONNECTION_STRING") or os.getenv(
    "FABRIC_EVENTSTREAM_CONNECTION_STRING"
)
EVENTHUB_NAME = os.getenv("FABRIC_CONSUMER_EVENTHUB_NAME") or os.getenv(
    "FABRIC_EVENTSTREAM_NAME"
)
CONSUMER_GROUP = os.getenv("FABRIC_CONSUMER_GROUP", "$Default")
BLOB_CONN_STR = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
BLOB_CONTAINER = os.getenv(
    "AZURE_STORAGE_CHECKPOINT_CONTAINER", "eventhub-checkpoints"
)

# Initialisation défensive du tracer OpenTelemetry pour englober les simulations Web
_listener_tracer = None
try:
    from opentelemetry import trace

    _listener_tracer = trace.get_tracer("tourcontrole.amqp.listener")
except Exception:  # noqa: BLE001
    _listener_tracer = None


def _start_span(name: str):
    if _listener_tracer is not None:
        return _listener_tracer.start_as_current_span(name)
    return nullcontext()


# -----------------------------------------------------------------------------
# Moteur d'arbitrage cognitif multi-agents (LangGraph + Azure OpenAI)
# -----------------------------------------------------------------------------
async def run_multi_agent_arbitration(data: dict[str, Any]) -> dict[str, Any]:
    truck_id = str(data.get("truck_id") or data.get("TruckId") or "INCONNU")
    license_plate = str(
        data.get("license_plate") or data.get("LicensePlate") or "XX-000-XX"
    )
    voice_transcript = str(
        data.get("driver_voice_transcript")
        or data.get("DriverVoiceTranscript")
        or ""
    )
    warehouse_note = str(
        data.get("warehouse_text_note") or data.get("WarehouseTextNote") or ""
    )
    priority = int(data.get("priority") or data.get("Priority") or 1)
    delay_minutes = int(data.get("delay_minutes") or data.get("DelayMinutes") or 0)
    current_axis = str(
        data.get("axis") or data.get("CurrentAxis") or "Axe standard"
    )
    incident_reason = str(
        data.get("incident_reason")
        or data.get("IncidentReason")
        or "Trafic nominal"
    )
    cargo = str(
        data.get("cargo_type")
        or data.get("CargoType")
        or "Marchandise standard"
    )
    token = str(
        data.get("driver_token") or data.get("DriverToken") or "DRV-UNKNOWN"
    )

    initial_state = {
        "truck_id": truck_id,
        "license_plate": license_plate,
        "driver_token": token,
        "delay_minutes": delay_minutes,
        "current_axis": current_axis,
        "warehouse_id": data.get("warehouse_id")
        or data.get("WarehouseId")
        or "WH-LIL",
        "incident_reason": incident_reason,
        "priority": priority,
        "cargo_type": cargo,
        "driver_voice_transcript": voice_transcript,
        "warehouse_text_note": warehouse_note,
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

    try:
        with _start_span(f"Arbitrage_Simulation_{truck_id}") as span:
            if span is not None:
                span.set_attribute("gen_ai.system", "langgraph.tourcontrole")
                span.set_attribute("logistics.truck_id", truck_id)
                span.set_attribute("logistics.priority", priority)
                span.set_attribute("logistics.delay_minutes", delay_minutes)
                span.set_attribute("logistics.axis", current_axis)
                span.set_attribute("logistics.incident_reason", incident_reason)

            final_state = await logistics_agent_graph.ainvoke(initial_state)
            dock_info = final_state.get("dock_status") or {}
            cost = float(
                final_state.get("effective_cost_eur")
                if final_state.get("effective_cost_eur") is not None
                else dock_info.get("overtime_cost_eur", 0.0)
            )
            requires_hitl = bool(final_state.get("requires_hitl", False))
            decision_txt = str(
                final_state.get("arbitration_summary")
                or final_state.get("final_decision")
                or "Arbitrage finalisé."
            )
            p_tok = int(final_state.get("prompt_tokens", 0))
            c_tok = int(final_state.get("completion_tokens", 0))
            t_tok = int(final_state.get("total_tokens") or (p_tok + c_tok))
            model_used = str(
                final_state.get("model_name") or "Filtre local (0 token)"
            )

            if span is not None:
                span.set_attribute("logistics.requires_hitl", requires_hitl)
                span.set_attribute("logistics.cost_eur", cost)
                span.set_attribute("logistics.decision", decision_txt)
                span.set_attribute("gen_ai.request.model", model_used)
                span.set_attribute("gen_ai.usage.input_tokens", p_tok)
                span.set_attribute("gen_ai.usage.output_tokens", c_tok)

            return {
                "cost": cost,
                "cost_eur": cost,
                "effective_cost_eur": cost,
                "requires_hitl": requires_hitl,
                "requires_human": requires_hitl,
                "decision": decision_txt,
                "arbitration_summary": decision_txt,
                "rse_status": final_state.get("rse_status"),
                "dock_status": dock_info,
                "model_name": model_used,
                "prompt_tokens": p_tok,
                "completion_tokens": c_tok,
                "total_tokens": t_tok,
            }
    except Exception as e:  # noqa: BLE001
        logger.error(f"❌ Erreur LangGraph : {e}")
        return {
            "cost": 0.0,
            "cost_eur": 0.0,
            "effective_cost_eur": 0.0,
            "requires_hitl": True,
            "requires_human": True,
            "decision": f"Erreur d'exécution du graphe d'agents : {e!s}",
            "arbitration_summary": f"Erreur d'exécution du graphe d'agents : {e!s}",
            "rse_status": None,
            "dock_status": None,
            "model_name": "Erreur",
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        }


def get_fabric_listener_task(manager):
    # -----------------------------------------------------------------------------
    # Callback de réception des événements streaming
    # -----------------------------------------------------------------------------
    async def on_event(partition_context, event):
        if event is None:
            return

        raw_body = event.body_as_str(encoding="UTF-8")
        try:
            data = json.loads(raw_body)
            if isinstance(data, list) and len(data) > 0:
                data = data[0]
        except (json.JSONDecodeError, TypeError, IndexError):
            data = {"raw": raw_body}

        pid = str(partition_context.partition_id)
        seq_num = int(event.sequence_number)

        delay = int(data.get("delay_minutes") or data.get("DelayMinutes") or 0)
        truck_id = str(data.get("truck_id") or data.get("TruckId") or "INCONNU")
        license_plate = str(
            data.get("license_plate")
            or data.get("LicensePlate")
            or "XX-000-XX"
        )
        driver_token = str(
            data.get("driver_token") or data.get("DriverToken") or "DRV-INDET"
        )
        axis = str(data.get("axis") or data.get("CurrentAxis") or "--")
        incident = str(
            data.get("incident_reason")
            or data.get("IncidentReason")
            or "Trafic nominal"
        )
        priority = int(data.get("priority") or data.get("Priority") or 1)
        cargo = str(
            data.get("cargo_type")
            or data.get("CargoType")
            or "Marchandise standard"
        )
        latitude = float(data.get("latitude") or data.get("Latitude") or 46.6033)
        longitude = float(
            data.get("longitude") or data.get("Longitude") or 1.8883
        )
        eta_initial = str(
            data.get("initial_eta") or data.get("InitialEta") or "--:--"
        )
        delayed_eta = str(
            data.get("delayed_eta") or data.get("DelayedEta") or "--:--"
        )
        voice_transcript = str(
            data.get("driver_voice_transcript")
            or data.get("DriverVoiceTranscript")
            or ""
        )
        warehouse_note = str(
            data.get("warehouse_text_note")
            or data.get("WarehouseTextNote")
            or ""
        )

        event_id = f"EVT-{truck_id}-P{pid}-{seq_num}"

        logger.info(
            f"📥 [FABRIC EVENTSTREAM - P{pid} | Seq #{seq_num}] {truck_id} [{license_plate}] "
            f"(Token: {driver_token}) | P{priority} | Retard : +{delay} min"
        )

        now_dt = datetime.now(UTC)
        now_str = now_dt.isoformat()
        epoch_ms = int(now_dt.timestamp() * 1000)

        # Qualification FinOps : nominal si retard < 15 min, sans alerte radio et motif standard
        has_incident = incident.strip().lower() not in {
            "",
            "ras",
            "trafic nominal",
            "nominal",
        }
        is_nominal = (
            (delay < 15)
            and not voice_transcript
            and not has_incident
            and not (priority >= 3 and delay >= 15)
        )

        payload: dict[str, Any] = {
            "id": event_id,
            "timestamp": now_str,
            "epoch_ms": epoch_ms,
            "status_type": "NOMINAL" if is_nominal else "ALERT",
            "truck_id": truck_id,
            "license_plate": license_plate,
            "driver_token": driver_token,
            "axis": axis,
            "incident": incident,
            "incident_reason": incident,
            "priority": priority,
            "cargo_type": cargo,
            "cargo": cargo,
            "latitude": latitude,
            "longitude": longitude,
            "delay": delay,
            "delay_minutes": delay,
            "eta_initial": eta_initial,
            "eta_calculated": delayed_eta,
            "driver_voice_transcript": voice_transcript,
            "warehouse_text_note": warehouse_note,
            "cost": 0.0,
            "cost_eur": 0.0,
            "requires_hitl": False,
            "requires_human": False,
            "decision": "Trafic nominal. Aucune dérive signalée.",
            "rse_status": None,
            "dock_status": None,
            "model_name": "Filtre local (0 token)",
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        }

        # -------------------------------------------------------------------------
        # BARRIÈRE FINOPS : COURT-CIRCUIT STRICT POUR LES ÉVÉNEMENTS NOMINAUX
        # -------------------------------------------------------------------------
        if is_nominal:
            await asyncio.to_thread(
                save_partition_checkpoint, pid, seq_num, str(event.offset)
            )
            if BLOB_CONN_STR:
                try:
                    await partition_context.update_checkpoint(event)
                except Exception as chk_err:  # noqa: BLE001
                    logger.error(f"⚠️ Échec mise à jour checkpoint: {chk_err}")

            await manager.broadcast(payload)
            return

        # -------------------------------------------------------------------------
        # ARBITRAGE COGNITIF LLM : UNIQUEMENT SI DÉRIVE DÉTECTÉE
        # -------------------------------------------------------------------------
        try:
            arbitration = await asyncio.wait_for(
                run_multi_agent_arbitration(data), timeout=30.0
            )
        except TimeoutError:
            logger.warning(f"⚠️ [TIMEOUT] Arbitrage cloud bloqué pour {truck_id}.")
            arbitration = {
                "cost": 0.0,
                "cost_eur": 0.0,
                "requires_hitl": True,
                "requires_human": True,
                "decision": "Alerte système : Temps de réponse cloud dépassé.",
                "rse_status": None,
                "dock_status": None,
                "model_name": "Timeout",
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
            }

        payload.update(arbitration)

        if payload["requires_hitl"]:
            await asyncio.to_thread(save_hitl_dossier, event_id, truck_id, payload)

        await asyncio.to_thread(
            save_partition_checkpoint, pid, seq_num, str(event.offset)
        )
        if BLOB_CONN_STR:
            try:
                await partition_context.update_checkpoint(event)
            except Exception as chk_err:  # noqa: BLE001
                logger.error(f"⚠️ Échec mise à jour checkpoint: {chk_err}")

        await manager.broadcast(payload)

    async def on_error(partition_context, error):
        if error:
            pid = getattr(partition_context, "partition_id", "?")
            logger.error(
                f"⚠️ [ERREUR PARTITION {pid}] : {type(error).__name__} -> {error}"
            )

    async def on_partition_initialize(partition_context):
        logger.info(
            f"🟢 Écoute active démarrée sur la Partition {partition_context.partition_id}"
        )

    # -----------------------------------------------------------------------------
    # Tâche d'écoute en arrière-plan (AMQP / Eventstream)
    # -----------------------------------------------------------------------------
    async def fabric_listener_task():
        if not CONNECTION_STR:
            logger.warning(
                "⚠️ Aucune chaîne de connexion Fabric trouvée. Écoute désactivée."
            )
            return

        logger.info(
            f"🔄 Initialisation de la connexion AMQP vers Event Hub: {EVENTHUB_NAME}"
        )
        logger.info(f"🔄 Groupe de consommateurs (Consumer Group): {CONSUMER_GROUP}")

        while True:
            try:
                checkpoint_store = None
                if BLOB_CONN_STR:
                    try:
                        from azure.eventhub.extensions.checkpointstoreblobaio import (
                            BlobCheckpointStore,
                        )

                        checkpoint_store = (
                            BlobCheckpointStore.from_connection_string(
                                BLOB_CONN_STR, BLOB_CONTAINER
                            )
                        )
                        logger.info("✅ Checkpoint Store (Blob) configuré.")
                    except Exception as store_err:  # noqa: BLE001
                        logger.info(
                            f"ℹ️ Blob checkpoint non configuré, mode in-memory: {store_err}"
                        )

                client = EventHubConsumerClient.from_connection_string(
                    conn_str=CONNECTION_STR,
                    consumer_group=CONSUMER_GROUP,
                    eventhub_name=EVENTHUB_NAME,
                    checkpoint_store=checkpoint_store,
                )

                async with client:
                    partitions = await client.get_partition_ids()
                    logger.info(
                        f"📡 Connecté ! Écoute active sur {len(partitions)} partition(s)."
                    )

                    tasks = []
                    for p in partitions:
                        props = await client.get_partition_properties(p)
                        last_seq = props["last_enqueued_sequence_number"]
                        is_empty = props["is_empty"]
                        saved_seq = await asyncio.to_thread(
                            get_partition_checkpoint, p
                        )

                        if saved_seq is not None and saved_seq >= 0:
                            start_pos = saved_seq
                            inclusive = False
                            logger.info(
                                f"   ↳ Partition {p} : Reprise au checkpoint {start_pos}"
                            )
                        elif not is_empty and last_seq >= 0:
                            start_pos = max(0, last_seq)
                            inclusive = True
                            logger.info(
                                f"   ↳ Partition {p} : Démarrage à la fin du flux (seq {start_pos})"
                            )
                        else:
                            start_pos = "-1"
                            inclusive = False
                            logger.info(
                                f"   ↳ Partition {p} : Flux vide ou initialisation standard."
                            )

                        tasks.append(
                            asyncio.create_task(
                                client.receive(
                                    on_event=on_event,
                                    on_error=on_error,
                                    on_partition_initialize=on_partition_initialize,
                                    partition_id=p,
                                    starting_position=start_pos,
                                    starting_position_inclusive=inclusive,
                                    max_wait_time=5,
                                )
                            )
                        )
                    await asyncio.gather(*tasks)

            except asyncio.CancelledError:
                logger.info("🛑 Tâche d'écoute AMQP annulée proprement.")
                break
            except Exception as e:  # noqa: BLE001
                logger.error(
                    f"❌ ERREUR AMQP FABRIC (Tentative de reconnexion dans 5s) : {type(e).__name__} -> {e}"
                )
                await asyncio.sleep(5)

    return fabric_listener_task