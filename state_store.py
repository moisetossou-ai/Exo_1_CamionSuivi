from __future__ import annotations

"""state_store.py

Persistance Enterprise-Grade (Checkpoints AMQP multi-partitions, État HITL / FinOps & Gouvernance RBAC).
Stockage transactionnel SQLite (WAL mode) résilient aux redémarrages serveur.
"""

import json
import os
import sqlite3
from datetime import UTC, datetime
from typing import Any

DB_PATH = os.getenv("DB_PATH", "/app/data/production_state.db")


def init_state_store():
    """Initialise les tables de persistance de production (Offsets EventHub + File HITL + RBAC Entra ID)."""
    
    # -------------------------------------------------------------------------
    # CORRECTION CLOUD : Création garantie du dossier parent avant connexion
    # -------------------------------------------------------------------------
    db_dir = os.path.dirname(DB_PATH)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    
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

        # 3. Table de gouvernance RBAC de production (Utilisateurs et Groupes Entra ID)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS rbac_assignments (
                identifier TEXT PRIMARY KEY,
                entity_type TEXT NOT NULL,
                roles_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        # Index pour accélérer le filtrage des pending et la lecture de l'historique
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_hitl_status_resolved 
            ON hitl_arbitrations(status, resolved_at DESC)
        """)

        # Seeding initial de sécurité si la table RBAC est vide
        cur = conn.execute("SELECT COUNT(*) FROM rbac_assignments")
        if cur.fetchone()[0] == 0:
            now_iso = datetime.now(UTC).isoformat()
            default_seeds = [
                (
                    "admin@moisetossounattyhotmail.onmicrosoft.com",
                    "USER",
                    json.dumps(["Admin.All"]),
                    now_iso,
                ),
                (
                    "sg-fleet-globaladmins",
                    "GROUP",
                    json.dumps(["Admin.All"]),
                    now_iso,
                ),
                (
                    "utilisateur01@moisetossounattyhotmail.onmicrosoft.com",
                    "USER",
                    json.dumps(["Dispatcher.Approver"]),
                    now_iso,
                ),
                (
                    "exploitant@easycenter.corp",
                    "USER",
                    json.dumps(["Operations.Manager", "Dispatcher.Approver"]),
                    now_iso,
                ),
            ]
            conn.executemany(
                """
                INSERT INTO rbac_assignments (identifier, entity_type, roles_json, updated_at)
                VALUES (?, ?, ?, ?)
            """,
                default_seeds,
            )

    print(
        "💾 [STATE STORE] Base de persistance transactionnelle prête (AMQP, HITL & RBAC)."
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
    """Extrait l'intégralité des décisions d'arbitrage exploitant."""
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute("""
            SELECT event_id, truck_id, operator_choice, resolved_at, payload_json
            FROM hitl_arbitrations
            WHERE status = 'RESOLVED'
            ORDER BY resolved_at DESC
        """)

        results = []
        for row in cur.fetchall():
            event_id, truck_id, operator_choice, resolved_at, payload_raw = row
            try:
                payload = json.loads(payload_raw)
            except (json.JSONDecodeError, TypeError):
                payload = {}

            results.append(
                {
                    "id": event_id,
                    "truck_id": truck_id,
                    "license_plate": payload.get("license_plate", "XX-000-XX"),
                    "driver_token": payload.get("driver_token", payload.get("driver", "Chauffeur")),
                    "delay": payload.get("delay", 0),
                    "cost": payload.get("cost", 0.0),
                    "choice": operator_choice,
                    "decision": payload.get("decision", "Arbitrage finalisé"),
                    "resolved_at": resolved_at,
                    "timestamp": resolved_at,    
                }
            )

        return results


def get_token_usage_history() -> list[dict[str, Any]]:
    """Extrait l'historique de consommation des tokens depuis les payloads JSON."""
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute("""
            SELECT truck_id, resolved_at, payload_json
            FROM hitl_arbitrations
            WHERE status = 'RESOLVED'
            ORDER BY resolved_at DESC
        """)
        
        results = []
        for row in cur.fetchall():
            truck_id, resolved_at, payload_raw = row
            try:
                payload = json.loads(payload_raw)
            except (json.JSONDecodeError, TypeError):
                payload = {}
                
            try:
                prompt_tok = int(payload.get("prompt_tokens") or 320)
            except (TypeError, ValueError):
                prompt_tok = 320
                
            try:
                comp_tok = int(payload.get("completion_tokens") or 95)
            except (TypeError, ValueError):
                comp_tok = 95
            
            results.append({
                "timestamp": resolved_at,
                "iso_time": resolved_at,
                "truck_id": truck_id,
                "model_name": payload.get("model_name") or "gpt-5-mini",
                "prompt_tokens": prompt_tok,
                "completion_tokens": comp_tok,
                "total_tokens": prompt_tok + comp_tok,
                "requires_hitl": bool(payload.get("requires_hitl", True))
            })
        return results


# -----------------------------------------------------------------------------
# Fonctions de gestion de la gouvernance RBAC (Utilisateurs et Groupes Entra ID)
# -----------------------------------------------------------------------------
def get_all_rbac_assignments() -> list[dict[str, Any]]:
    """Récupère l'intégralité des affectations RBAC persistées en base SQLite."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.execute(
            "SELECT identifier, entity_type, roles_json FROM rbac_assignments ORDER BY identifier ASC"
        )
        rows = cur.fetchall()
        return [
            {
                "identifier": row["identifier"],
                "type": row["entity_type"],
                "roles": json.loads(row["roles_json"]),
            }
            for row in rows
        ]


def save_rbac_assignment(identifier: str, entity_type: str, roles: list[str]):
    """Enregistre ou met à jour de façon atomique les rôles d'une entité (utilisateur ou groupe)."""
    now_iso = datetime.now(UTC).isoformat()
    clean_id = identifier.strip().lower()
    clean_type = entity_type.strip().upper()

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO rbac_assignments (identifier, entity_type, roles_json, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(identifier) DO UPDATE SET
                entity_type = excluded.entity_type,
                roles_json = excluded.roles_json,
                updated_at = excluded.updated_at
        """,
            (clean_id, clean_type, json.dumps(roles, ensure_ascii=False), now_iso),
        )


def delete_rbac_assignment(identifier: str) -> bool:
    """Supprime définitivement une affectation RBAC de la base SQLite."""
    clean_id = identifier.strip().lower()
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "DELETE FROM rbac_assignments WHERE identifier = ?",
            (clean_id,),
        )
        conn.commit()
        return cur.rowcount > 0