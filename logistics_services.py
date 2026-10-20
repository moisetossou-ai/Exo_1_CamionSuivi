from __future__ import annotations

"""
logistics_services.py
Services d'intégration externes (TMS, WMS, Routing) sans aucune valeur en dur.
"""
import os
from datetime import datetime
from typing import Any

import httpx

# Endpoints et clés d'API (configurés via variables d'environnement)
TMS_API_BASE_URL = os.getenv("TMS_API_BASE_URL")
TMS_API_KEY = os.getenv("TMS_API_KEY")

WMS_API_BASE_URL = os.getenv("WMS_API_BASE_URL")
WMS_API_KEY = os.getenv("WMS_API_KEY")

AZURE_MAPS_KEY = os.getenv("AZURE_MAPS_SUBSCRIPTION_KEY")


async def fetch_driver_tachograph_data(driver_id: str) -> dict[str, Any]:
    """
    Interroge l'API du TMS / Chronotachygraphe pour récupérer le statut réglementaire réel.
    """
    if not TMS_API_BASE_URL:
        raise ValueError(
            "L'URL de l'API TMS (TMS_API_BASE_URL) n'est pas configurée dans l'environnement."
        )

    headers = {"Authorization": f"Bearer {TMS_API_KEY}"} if TMS_API_KEY else {}

    async with httpx.AsyncClient(timeout=5.0) as client:
        response = await client.get(
            f"{TMS_API_BASE_URL}/drivers/{driver_id}/tachograph", headers=headers
        )
        response.raise_for_status()
        return response.json()


async def check_warehouse_dock_slot(
    warehouse_id: str, requested_eta: datetime
) -> dict[str, Any]:
    """
    Interroge l'API du WMS pour valider la disponibilité réelle du quai et le coût de décalage.
    """
    if not WMS_API_BASE_URL:
        raise ValueError(
            "L'URL de l'API WMS (WMS_API_BASE_URL) n'est pas configurée dans l'environnement."
        )

    headers = {"X-API-Key": WMS_API_KEY} if WMS_API_KEY else {}
    params = {"eta": requested_eta.isoformat()}

    async with httpx.AsyncClient(timeout=5.0) as client:
        response = await client.get(
            f"{WMS_API_BASE_URL}/warehouses/{warehouse_id}/docks/check-availability",
            headers=headers,
            params=params,
        )
        response.raise_for_status()
        return response.json()


async def compute_live_reroute(
    origin_coords: str, destination_coords: str
) -> dict[str, Any]:
    """
    Appelle l'API Azure Maps Routing pour calculer les itinéraires alternatifs réels avec trafic et péages.
    """
    if not AZURE_MAPS_KEY:
        raise ValueError(
            "La clé Azure Maps (AZURE_MAPS_SUBSCRIPTION_KEY) n'est pas configurée."
        )

    url = "https://atlas.microsoft.com/route/directions/json"
    params = {
        "api-version": "1.0",
        "subscription-key": AZURE_MAPS_KEY,
        "query": f"{origin_coords}:{destination_coords}",
        "traffic": "true",
        "computeBestOrder": "true",
        "maxAlternatives": 2,
    }

    async with httpx.AsyncClient(timeout=6.0) as client:
        response = await client.get(url, params=params)
        response.raise_for_status()
        return response.json()
