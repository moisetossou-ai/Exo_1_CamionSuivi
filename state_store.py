from __future__ import annotations

"""state_store.py

Persistance Enterprise-Grade Cloud Native via Azure Cosmos DB.
Alignée sur la clé de partition '/id' de main.bicep pour garantir la haute disponibilité,
la scalabilité horizontale (ACA) et la conservation des états (AMQP, HITL, RBAC).
"""

import os
from datetime import timezone, datetime
from typing import Any

from azure.cosmos import CosmosClient, PartitionKey
from azure.cosmos.exceptions import CosmosResourceNotFoundError

COSMOS_ENDPOINT = os.environ.get("COSMOS_ENDPOINT")
COSMOS_KEY = os.environ.get("COSMOS_KEY")
DATABASE_NAME = os.environ.get("COSMOS_DATABASE", "TourDeControleDB")
CONTAINER_NAME = os.environ.get("COSMOS_CONTAINER", "production_state")

_cosmos_client = None


def get_container():
    """Fournit le client du conteneur Cosmos DB (Singleton pattern)."""
    global _cosmos_client
    endpoint = os.environ.get("COSMOS_ENDPOINT") or COSMOS_ENDPOINT
    key = os.environ.get("COSMOS_KEY") or COSMOS_KEY
    if not endpoint or not key:
        raise RuntimeError(
            "Variables COSMOS_ENDPOINT / COSMOS_KEY manquantes dans l'environnement."
        )

    if not _cosmos_client:
        _cosmos_client = CosmosClient(endpoint, credential=key)

    database = _cosmos_client.get_database_client(DATABASE_NAME)
    return database.get_container_client(CONTAINER_NAME)


def init_state_store():
    """Initialise la base Cosmos DB, le conteneur (/id), et amorce la sécurité RBAC."""
    global _cosmos_client
    endpoint = os.environ.get("COSMOS_ENDPOINT") or COSMOS_ENDPOINT
    key = os.environ.get("COSMOS_KEY") or COSMOS_KEY
    if not endpoint or not key:
        print(
            "⚠️ [STATE STORE] Variables Cosmos DB manquantes. Vérifiez le pipeline CI/CD."
        )
        return

    _cosmos_client = CosmosClient(endpoint, credential=key)

    database = _cosmos_client.create_database_if_not_exists(id=DATABASE_NAME)

    # Aligné sur main.bicep : clé de partition '/id' en mode Serverless
    container = database.create_container_if_not_exists(
        id=CONTAINER_NAME, partition_key=PartitionKey(path="/id")
    )

    # Seeding initial de sécurité (RBAC)
    query = "SELECT VALUE COUNT(1) FROM c WHERE c.type = 'rbac_assignment'"
    count_result = list(
        container.query_items(query=query, enable_cross_partition_query=True)
    )

    if not count_result or count_result[0] == 0:
        now_iso = datetime.now(timezone.utc).isoformat()

        # Base 100% Vierge : groupe administrateur par défaut uniquement
        default_seeds = [
            {
                "id": "rbac_sg-fleet-globaladmins",
                "type": "rbac_assignment",
                "identifier": "sg-fleet-globaladmins",
                "entity_type": "GROUP",
                "roles": ["Admin.All"],
                "updated_at": now_iso,
            }
        ]
        for seed in default_seeds:
            container.upsert_item(seed)

    print(f"☁️ [STATE STORE] Cosmos DB '{DATABASE_NAME}/{CONTAINER_NAME}' initialisé.")


# -----------------------------------------------------------------------------
# Checkpoints AMQP Event Hub
# -----------------------------------------------------------------------------
def get_partition_checkpoint(partition_id: str) -> int | None:
    container = get_container()
    doc_id = f"amqp_{partition_id}"
    try:
        item = container.read_item(item=doc_id, partition_key=doc_id)
        return int(item.get("sequence_number"))
    except CosmosResourceNotFoundError:
        return None


def save_partition_checkpoint(
    partition_id: str, sequence_number: int, offset: str = ""
):
    container = get_container()
    now_iso = datetime.now(timezone.utc).isoformat()
    doc = {
        "id": f"amqp_{partition_id}",
        "type": "amqp_checkpoint",
        "partition_id": str(partition_id),
        "sequence_number": int(sequence_number),
        "offset": str(offset),
        "updated_at": now_iso,
    }
    container.upsert_item(doc)


# -----------------------------------------------------------------------------
# Arbitrage HITL (Human-in-the-Loop)
# -----------------------------------------------------------------------------
def save_hitl_dossier(event_id: str, truck_id: str, payload: dict[str, Any]):
    container = get_container()
    now_iso = datetime.now(timezone.utc).isoformat()
    enriched_payload = {
        **payload,
        "last_signal_at": payload.get("last_signal_at") or now_iso,
    }
    doc = {
        "id": f"hitl_{event_id}",
        "type": "hitl_arbitration",
        "event_id": event_id,
        "truck_id": truck_id,
        "payload": enriched_payload,
        "status": "PENDING",
        "operator_choice": None,
        "created_at": now_iso,
        "last_signal_at": now_iso,
        "resolved_at": None,
    }
    container.upsert_item(doc)


def get_pending_hitl_dossiers() -> list[dict[str, Any]]:
    container = get_container()
    # Tri effectué côté Python pour éviter l'exigence d'un index composite Cosmos DB
    query = "SELECT * FROM c WHERE c.type = 'hitl_arbitration' AND c.status = 'PENDING'"
    items = list(container.query_items(query=query, enable_cross_partition_query=True))

    dossiers: list[dict[str, Any]] = []
    for item in items:
        payload = item.get("payload")
        if isinstance(payload, dict):
            signal_ts = (
                payload.get("last_signal_at")
                or item.get("last_signal_at")
                or item.get("created_at")
                or ""
            )
            dossiers.append({**payload, "last_signal_at": signal_ts})

    dossiers.sort(
        key=lambda d: str(d.get("last_signal_at") or d.get("timestamp") or ""),
        reverse=True,
    )
    return dossiers


def resolve_hitl_dossier(event_id: str, choice: str) -> dict[str, Any] | None:
    container = get_container()
    doc_id = f"hitl_{event_id}"
    try:
        item = container.read_item(item=doc_id, partition_key=doc_id)
        now_iso = datetime.now(timezone.utc).isoformat()
        item["status"] = "RESOLVED"
        item["operator_choice"] = choice
        item["resolved_at"] = now_iso
        item["last_signal_at"] = now_iso
        payload = item.get("payload")
        if isinstance(payload, dict):
            payload["last_signal_at"] = now_iso
            item["payload"] = payload
        container.upsert_item(item)
        return item.get("payload")
    except CosmosResourceNotFoundError:
        return None


def get_last_100_resolutions() -> list[dict[str, Any]]:
    container = get_container()
    query = "SELECT TOP 100 * FROM c WHERE c.type = 'hitl_arbitration' AND c.status = 'RESOLVED'"
    items = list(container.query_items(query=query, enable_cross_partition_query=True))

    results = []
    for item in items:
        payload = item.get("payload", {})
        results.append(
            {
                "id": item.get("event_id"),
                "truck_id": item.get("truck_id"),
                "license_plate": payload.get("license_plate", "XX-000-XX"),
                "driver_token": payload.get(
                    "driver_token", payload.get("driver", "Chauffeur")
                ),
                "delay": payload.get("delay", 0),
                "cost": payload.get("cost", 0.0),
                "choice": item.get("operator_choice"),
                "decision": payload.get("decision", "Arbitrage finalisé"),
                "resolved_at": item.get("resolved_at"),
                "timestamp": item.get("resolved_at"),
            }
        )

    results.sort(key=lambda r: str(r.get("resolved_at") or ""), reverse=True)
    return results


def get_token_usage_history() -> list[dict[str, Any]]:
    container = get_container()
    query = "SELECT * FROM c WHERE c.type = 'hitl_arbitration' AND c.status = 'RESOLVED'"
    items = list(container.query_items(query=query, enable_cross_partition_query=True))

    results = []
    for item in items:
        payload = item.get("payload", {})

        try:
            prompt_tok = int(payload.get("prompt_tokens") or 320)
        except (TypeError, ValueError):
            prompt_tok = 320

        try:
            comp_tok = int(payload.get("completion_tokens") or 95)
        except (TypeError, ValueError):
            comp_tok = 95

        results.append(
            {
                "timestamp": item.get("resolved_at"),
                "iso_time": item.get("resolved_at"),
                "truck_id": item.get("truck_id"),
                "model_name": payload.get("model_name") or "gpt-5-mini",
                "prompt_tokens": prompt_tok,
                "completion_tokens": comp_tok,
                "total_tokens": prompt_tok + comp_tok,
                "requires_hitl": bool(payload.get("requires_hitl", True)),
            }
        )

    results.sort(key=lambda r: str(r.get("timestamp") or ""), reverse=True)
    return results


# -----------------------------------------------------------------------------
# Gouvernance RBAC (Utilisateurs et Groupes Entra ID)
# -----------------------------------------------------------------------------
def get_all_rbac_assignments() -> list[dict[str, Any]]:
    container = get_container()
    query = "SELECT * FROM c WHERE c.type = 'rbac_assignment'"
    items = list(container.query_items(query=query, enable_cross_partition_query=True))

    return [
        {
            "identifier": item.get("identifier"),
            "type": item.get("entity_type"),
            "roles": item.get("roles", []),
        }
        for item in items
    ]


def save_rbac_assignment(identifier: str, entity_type: str, roles: list[str]):
    container = get_container()
    clean_id = identifier.strip().lower()
    doc = {
        "id": f"rbac_{clean_id}",
        "type": "rbac_assignment",
        "identifier": clean_id,
        "entity_type": entity_type.strip().upper(),
        "roles": roles,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    container.upsert_item(doc)


def delete_rbac_assignment(identifier: str) -> bool:
    container = get_container()
    clean_id = identifier.strip().lower()
    doc_id = f"rbac_{clean_id}"
    try:
        container.delete_item(item=doc_id, partition_key=doc_id)
        return True
    except CosmosResourceNotFoundError:
        return False