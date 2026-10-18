from __future__ import annotations
"""state_store.py

Persistance Enterprise-Grade (Checkpoints AMQP multi-partitions & État HITL / FinOps)
Stockage transactionnel SQLite (WAL mode) résilient aux redémarrages serveur.
"""

import json
import sqlite3
from datetime import datetime, timezone
UTC = timezone.utc
from typing import Any

DB_PATH = "production_state.db"


def init_state_store():
    """Initialise les tables de persistance de production (Offsets EventHub + File HITL + Index de tri)."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")

        # 1. Table des offsets AMQP par partition (persistance locale d'Offsets)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS amqp_checkpoints (
                partition_id TEXT PRIMARY KEY,
                sequence_number INTEGER NOT NULL,
                offset TEXT,
                updated_at TEXT NOT NULL
            )
        """)

        # 2. Table des dossiers d'arbitrage HITL (état PENDING / RESOLVED)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS hitl_arbitrations (
                event_id TEXT PRIMARY KEY,
                truck_id TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING',
                operator_choice TEXT,
                created_at TEXT NOT NULL,
                resolved_at TEXT
            )
        """)

        # Index pour accélérer le filtrage des pending et la lecture de l'historique
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_hitl_status_resolved 
            ON hitl_arbitrations(status, resolved_at DESC)
        """)

    print(
        "💾 [STATE STORE] Base de persistance transactionnelle 'production_state.db' prête."
    )


def get_partition_checkpoint(partition_id: str) -> int | None:
    """Récupère le dernier sequence_number traité pour une partition Event Hub."""
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "SELECT sequence_number FROM amqp_checkpoints WHERE partition_id = ?",
            (str(partition_id),),
        )
        row = cur.fetchone()
        return int(row[0]) if row else None


def save_partition_checkpoint(
    partition_id: str, sequence_number: int, offset: str = ""
):
    """Enregistre de façon atomique l'offset AMQP après traitement complet par LangGraph."""
    now_iso = datetime.now(UTC).isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO amqp_checkpoints (partition_id, sequence_number, offset, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(partition_id) DO UPDATE SET
                sequence_number = excluded.sequence_number,
                offset = excluded.offset,
                updated_at = excluded.updated_at
        """,
            (str(partition_id), int(sequence_number), str(offset), now_iso),
        )


def save_hitl_dossier(event_id: str, truck_id: str, payload: dict[str, Any]):
    """Persiste un dossier en attente de validation humaine (HITL)."""
    now_iso = datetime.now(UTC).isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO hitl_arbitrations (event_id, truck_id, payload_json, status, created_at)
            VALUES (?, ?, ?, 'PENDING', ?)
        """,
            (
                event_id,
                truck_id,
                json.dumps(payload, ensure_ascii=False),
                now_iso,
            ),
        )


def get_pending_hitl_dossiers() -> list[dict[str, Any]]:
    """Retourne tous les dossiers HITL non résolus (survit aux redémarrages d'Uvicorn et du navigateur)."""
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "SELECT payload_json FROM hitl_arbitrations WHERE status = 'PENDING' ORDER BY created_at DESC"
        )
        return [json.loads(r[0]) for r in cur.fetchall()]


def resolve_hitl_dossier(event_id: str, choice: str) -> dict[str, Any] | None:
    """Marque un dossier HITL comme résolu par l'exploitant et retourne ses données pour audit KQL."""
    now_iso = datetime.now(UTC).isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "SELECT payload_json FROM hitl_arbitrations WHERE event_id = ?",
            (event_id,),
        )
        row = cur.fetchone()
        if not row:
            return None

        payload = json.loads(row[0])
        conn.execute(
            """
            UPDATE hitl_arbitrations
            SET status = 'RESOLVED', operator_choice = ?, resolved_at = ?
            WHERE event_id = ?
        """,
            (choice, now_iso, event_id),
        )
        return payload


def get_last_100_resolutions() -> list[dict[str, Any]]:
    """Extrait les 100 dernières décisions d'arbitrage exploitant ('approve' ou 'postpone')

    pour alimenter le 4e onglet de l'historique sur la Tour de Contrôle.
    """
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute("""
            SELECT event_id, truck_id, operator_choice, resolved_at, payload_json
            FROM hitl_arbitrations
            WHERE status = 'RESOLVED'
            ORDER BY resolved_at DESC
            LIMIT 100
        """)

        results = []
        for row in cur.fetchall():
            event_id, truck_id, operator_choice, resolved_at, payload_raw = row
            try:
                payload = json.loads(payload_raw)
            except (json.JSONDecodeError, TypeError):
                payload = {}

            # Formatage de l'heure pour l'affichage (HH:MM:SS) si ISO
            time_display = resolved_at
            if resolved_at and "T" in resolved_at:
                try:
                    dt = datetime.fromisoformat(resolved_at)
                    time_display = dt.strftime("%H:%M:%S")
                except (ValueError, TypeError):
                    pass

            results.append(
                {
                    "id": event_id,
                    "truck_id": truck_id,
                    "driver": payload.get("driver", "Chauffeur"),
                    "delay": payload.get("delay", 0),
                    "cost": payload.get("cost", 0.0),
                    "choice": operator_choice,
                    "decision": payload.get("decision", "Arbitrage finalisé"),
                    "resolved_at": time_display,
                }
            )

        return results

