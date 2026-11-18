from __future__ import annotations

"""
fabric_realtime_simulator.py - SIMULATEUR TÉLÉMÉTRIQUE MULTI-MÉTIERS TEMPS RÉEL
================================================================================
Lit dynamiquement DOMAIN_PROFILE (FRET, TAXITOUR, CARVISITE) et SYSTEM_HEARTBEAT
depuis Azure Cosmos DB et publie des trames GPS / incidents pondérés vers
Microsoft Fabric Eventstream (Azure Event Hubs).
================================================================================
"""

import asyncio
import json
import math
import os
import random
import time
from datetime import UTC, datetime
from typing import Any

from azure.cosmos import CosmosClient
from azure.eventhub import EventData
from azure.eventhub.aio import EventHubProducerClient
from dotenv import load_dotenv

# Charger .env sans écraser les variables injectées par Azure Container Apps
load_dotenv(override=False)

# =============================================================================
# CONFIGURATIONS ENVIRONNEMENT
# =============================================================================
EVENTSTREAM_CONN_STR = os.getenv("FABRIC_EVENTSTREAM_CONNECTION_STRING") or os.getenv(
    "FABRIC_CONSUMER_CONNECTION_STRING"
)
EVENTHUB_NAME = os.getenv("FABRIC_EVENTSTREAM_NAME") or os.getenv(
    "FABRIC_CONSUMER_EVENTHUB_NAME"
)

COSMOS_ENDPOINT = os.getenv("COSMOS_ENDPOINT")
COSMOS_KEY = os.getenv("COSMOS_KEY")
COSMOS_DATABASE = os.getenv("COSMOS_DATABASE", "TourDeControleDB")
COSMOS_CONTAINER = os.getenv("COSMOS_CONTAINER", "production_state")

SIM_INTERVAL_SECONDS = float(os.getenv("SIM_INTERVAL_SECONDS", "30.0"))
INCIDENT_RATE = float(os.getenv("SIM_INCIDENT_RATE", "0.04"))
CLOUD_HEADLESS_MODE = os.getenv("CLOUD_HEADLESS_MODE", "false").lower() == "true"

# =============================================================================
# RÉFÉRENTIELS PAR MÉTIER (FRET, TAXITOUR, CARVISITE)
# - FRET : Corridors autoroutiers inter-régionaux
# - TAXITOUR : Dispersion urbaine aléatoire dans les grandes métropoles de France
# - CARVISITE : Circuits touristiques répartis sur les grandes villes & monuments
# =============================================================================
DOMAIN_FLEET_SPECS: dict[str, dict[str, Any]] = {
    "FRET": {
        "prefix": "TRUCK",
        "plate_prefix": "FR",
        "driver_prefix": "DRV",
        "urban_scatter": False,
        "routes": [
            {
                "axis": "A1 - Paris-Lille",
                "warehouse_id": "WH-LIL",
                "waypoints": [(48.95, 2.45), (49.42, 2.78), (49.89, 2.85), (50.29, 2.78), (50.6292, 3.0573)],
                "cargos": [
                    ("Vaccins Thermosensibles (Frigo)", 3),
                    ("Pièces Aéronautiques (Flux Tendu)", 3),
                    ("Produits Frais Retail", 2),
                    ("Palettes Marchandise Générale", 1),
                ],
            },
            {
                "axis": "A6 - Paris-Lyon",
                "warehouse_id": "WH-LYO",
                "waypoints": [(48.72, 2.38), (48.20, 2.95), (47.80, 3.57), (47.02, 4.84), (46.31, 4.83), (45.7640, 4.8357)],
                "cargos": [
                    ("Sérums & Matériel Médical", 3),
                    ("Denrées Périssables Grande Distri.", 2),
                    ("Colis E-commerce Prime", 2),
                    ("Messagerie Industrielle", 1),
                ],
            },
            {
                "axis": "A7 - Lyon-Marseille",
                "warehouse_id": "WH-MRS",
                "waypoints": [(45.65, 4.85), (44.93, 4.89), (44.13, 4.81), (43.64, 5.09), (43.2965, 5.3698)],
                "cargos": [
                    ("Conteneur Frigorifique Export", 3),
                    ("Composants Électroniques", 2),
                    ("Matériaux BTP Palettisés", 1),
                ],
            },
            {
                "axis": "A10 - Tours-Bordeaux",
                "warehouse_id": "WH-BDX",
                "waypoints": [(47.39, 0.69), (46.58, 0.34), (46.32, -0.46), (45.75, -0.63), (44.8378, -0.5792)],
                "cargos": [
                    ("Produits Pharmaceutiques", 3),
                    ("Vins & Spiritueux Export", 2),
                    ("Fret Sec Agroalimentaire", 1),
                ],
            },
            {
                "axis": "A4 - Paris-Strasbourg",
                "warehouse_id": "WH-STR",
                "waypoints": [(48.86, 2.65), (49.25, 4.03), (49.12, 6.17), (48.74, 7.06), (48.5734, 7.7521)],
                "cargos": [
                    ("Équipements Industriels Critiques", 3),
                    ("Pièces Détachées Auto", 2),
                    ("Emballages & Papier", 1),
                ],
            },
            {
                "axis": "A13 - Paris-Rouen-Le Havre",
                "warehouse_id": "PORT_EXPORT",
                "waypoints": [(48.92, 2.15), (49.10, 1.48), (49.44, 1.10), (49.4944, 0.1079)],
                "cargos": [
                    ("Conteneur Frigorifique Export", 3),
                    ("Fret Maritime Conteneurisé", 2),
                    ("Palettes Marchandise Générale", 1),
                ],
            },
            {
                "axis": "A11 - Paris-Le Mans-Nantes",
                "warehouse_id": "WH-NTE",
                "waypoints": [(48.75, 2.10), (48.44, 1.49), (48.01, 0.20), (47.47, -0.56), (47.2184, -1.5536)],
                "cargos": [
                    ("Composants Aéronautiques", 3),
                    ("Produits Frais Agroalimentaires", 2),
                    ("Colis E-commerce Prime", 1),
                ],
            },
            {
                "axis": "A20 - Vierzon-Limoges-Toulouse",
                "warehouse_id": "WH-TLS",
                "waypoints": [(47.22, 2.07), (46.81, 1.69), (45.83, 1.26), (44.45, 1.44), (43.6047, 1.4442)],
                "cargos": [
                    ("Pièces Aéronautiques (Flux Tendu)", 3),
                    ("Matériel Médical", 2),
                    ("Fret Sec Régional", 1),
                ],
            },
            {
                "axis": "A89 - Lyon-Clermont-Bordeaux",
                "warehouse_id": "WH-CLE",
                "waypoints": [(45.76, 4.83), (45.92, 4.07), (45.7772, 3.0870), (45.27, 1.77), (44.84, -0.58)],
                "cargos": [
                    ("Pneumatiques & Équipements Auto", 2),
                    ("Produits Pharmaceutiques", 3),
                    ("Messagerie Industrielle", 1),
                ],
            },
            {
                "axis": "A9 - Orange-Montpellier-Perpignan",
                "warehouse_id": "WH-MPL",
                "waypoints": [(44.13, 4.81), (43.84, 4.36), (43.6108, 3.8767), (43.18, 3.00), (42.69, 2.89)],
                "cargos": [
                    ("Fruits & Primeurs Sous Froid", 3),
                    ("Boissons & Retail", 2),
                    ("Palettes Standard", 1),
                ],
            },
            {
                "axis": "A8 - Aix-Toulon-Nice",
                "warehouse_id": "WH-NCE",
                "waypoints": [(43.53, 5.45), (43.42, 6.06), (43.55, 7.01), (43.7102, 7.2620)],
                "cargos": [
                    ("Produits Cosmétiques & Luxe", 3),
                    ("Produits Frais Retail", 2),
                    ("Fret Commercial", 1),
                ],
            },
            {
                "axis": "A31 - Metz-Nancy-Dijon",
                "warehouse_id": "WH-MET",
                "waypoints": [(47.32, 5.04), (48.05, 5.45), (48.69, 6.18), (49.1193, 6.1757)],
                "cargos": [
                    ("Acier & Pièces Industrielles", 2),
                    ("Vins de Bourgogne Export", 2),
                    ("Messagerie Régionale", 1),
                ],
            },
            {
                "axis": "A81 - Le Mans-Rennes-Brest",
                "warehouse_id": "WH-RNS",
                "waypoints": [(48.01, 0.20), (48.07, -0.77), (48.1173, -1.6778), (48.51, -2.76), (48.39, -4.48)],
                "cargos": [
                    ("Produits Laitiers & Surgelés", 3),
                    ("Agroalimentaire Bretagne", 2),
                    ("Palettes Standard", 1),
                ],
            },
            {
                "axis": "A62 - Bordeaux-Agen-Toulouse",
                "warehouse_id": "WH-TLS",
                "waypoints": [(44.84, -0.58), (44.41, 0.17), (44.20, 0.62), (43.92, 1.15), (43.6047, 1.4442)],
                "cargos": [
                    ("Pièces Aéronautiques", 3),
                    ("Fruits & Produits Frais", 2),
                    ("Fret Sec", 1),
                ],
            },
        ],
        "minor_incidents": [
            (22, "Ralentissement dense sur rocade", "", "Quai standard disponible."),
            (35, "Attente affectation quai de déchargement", "", "Régulation quai en cours."),
            (40, "Déviation travaux chaussée", "", "Itinéraire bis autorisé."),
        ],
        "severe_incidents": [
            (
                95,
                "Alerte température groupe frigo (+7°C)",
                "Allo la régie, alarme sonde frigo sur la semi-remorque, température en hausse.",
                "Priorité absolue quai réfrigéré.",
            ),
            (
                130,
                "Panne moteur / crevaison bande d'arrêt d'urgence",
                "Pneu éclaté sur l'axe principal, dépanneuse poids lourd requise.",
                "Pénalité arrêt chaîne JIT en jeu.",
            ),
        ],
    },
    "TAXITOUR": {
        "prefix": "TAXI",
        "plate_prefix": "TX",
        "driver_prefix": "VTC",
        "urban_scatter": True,
        "routes": [
            {
                "axis": "Paris — Transfert Aéroport CDG",
                "warehouse_id": "HUB_CDG",
                "center": (48.8738, 2.3450),
                "radius_deg": 0.085,
                "end": (49.0097, 2.5479),
                "cargos": [
                    ("Transfert VIP Aéroport CDG 2E", 3),
                    ("Passager Business Première", 3),
                    ("Course Urbaine Paris Centre", 1),
                ],
            },
            {
                "axis": "Paris — Liaison Aéroport Orly / Gare de Lyon",
                "warehouse_id": "HUB_ORLY",
                "center": (48.8443, 2.3522),
                "radius_deg": 0.075,
                "end": (48.7262, 2.3652),
                "cargos": [
                    ("Transfert VIP Orly 4", 3),
                    ("Navette Gare de Lyon TGV", 2),
                    ("Berline Affaires La Défense", 2),
                ],
            },
            {
                "axis": "Lyon — Part-Dieu & Aéroport Saint-Exupéry",
                "warehouse_id": "HUB_LYON",
                "center": (45.7606, 4.8590),
                "radius_deg": 0.065,
                "end": (45.7256, 5.0811),
                "cargos": [
                    ("Transfert VIP Lyon Saint-Exupéry", 3),
                    ("Navette Gare Lyon Part-Dieu", 2),
                    ("Course Urbaine Presqu'île", 1),
                ],
            },
            {
                "axis": "Marseille — Vieux-Port, Saint-Charles & Marignane",
                "warehouse_id": "HUB_MARSEILLE",
                "center": (43.3026, 5.3806),
                "radius_deg": 0.065,
                "end": (43.4393, 5.2214),
                "cargos": [
                    ("Transfert Aéroport Marseille-Provence", 3),
                    ("Navette TGV Saint-Charles", 2),
                    ("Course Urbaine Prado / Vieux-Port", 1),
                ],
            },
            {
                "axis": "Bordeaux — Gare Saint-Jean & Mérignac",
                "warehouse_id": "HUB_BORDEAUX",
                "center": (44.8378, -0.5792),
                "radius_deg": 0.055,
                "end": (44.8283, -0.7156),
                "cargos": [
                    ("Transfert VIP Bordeaux-Mérignac", 3),
                    ("Navette Gare Bordeaux Saint-Jean", 2),
                    ("Course Urbaine Quinconces", 1),
                ],
            },
            {
                "axis": "Lille — Gare Lille-Flandres & Lesquin",
                "warehouse_id": "HUB_LILLE",
                "center": (50.6365, 3.0698),
                "radius_deg": 0.050,
                "end": (50.5633, 3.0869),
                "cargos": [
                    ("Transfert Eurostar Lille-Europe", 3),
                    ("Navette Aéroport Lille-Lesquin", 2),
                    ("Course Urbaine Vieux-Lille", 1),
                ],
            },
            {
                "axis": "Nice — Promenade des Anglais & Aéroport NCE",
                "warehouse_id": "HUB_NICE",
                "center": (43.6952, 7.2653),
                "radius_deg": 0.045,
                "end": (43.6584, 7.2159),
                "cargos": [
                    ("Transfert VIP Nice Côte d'Azur T2", 3),
                    ("Liaison Monaco / Croisette", 2),
                    ("Course Urbaine Nice Centre", 1),
                ],
            },
            {
                "axis": "Toulouse — Capitole & Aéroport Blagnac",
                "warehouse_id": "HUB_TOULOUSE",
                "center": (43.6047, 1.4442),
                "radius_deg": 0.050,
                "end": (43.6291, 1.3638),
                "cargos": [
                    ("Transfert VIP Toulouse-Blagnac", 3),
                    ("Navette Gare Matabiau", 2),
                    ("Course Urbaine Toulouse", 1),
                ],
            },
            {
                "axis": "Nantes & Strasbourg — Hubs Métropolitains",
                "warehouse_id": "HUB_NANTES",
                "center": (47.2184, -1.5536),
                "radius_deg": 0.050,
                "end": (47.1532, -1.6107),
                "cargos": [
                    ("Transfert Aéroport Nantes Atlantique", 2),
                    ("Course Urbaine Centre-Ville", 1),
                ],
            },
        ],
        "minor_incidents": [
            (18, "Congestion hypercentre & couloir bus", "", "Client informé par SMS."),
            (25, "Ralentissement accès rocade / périphérique", "", "Dépose minute maintenue."),
            (20, "Contrôle Boers VTC en gare TGV", "", "Documents conformes."),
        ],
        "severe_incidents": [
            (
                55,
                "Blocage axe aéroport — Risque vol raté",
                "Central TaxiTour, axe aéroport bloqué, mon passager VIP décolle dans 40 min.",
                "Client Platinum — Prévoir véhicule relais.",
            ),
            (
                45,
                "Fin d'amplitude légale chauffeur VTC",
                "Il me reste 5 minutes d'amplitude avant coupure obligatoire de 45 min.",
                "Relève chauffeur requise.",
            ),
        ],
    },
    "CARVISITE": {
        "prefix": "BUS",
        "plate_prefix": "CV",
        "driver_prefix": "GDE",
        "urban_scatter": True,
        "routes": [
            {
                "axis": "Paris Grand Tour (Opéra - Louvre - Eiffel)",
                "warehouse_id": "ESCALE_EIFFEL",
                "center": (48.8620, 2.3220),
                "radius_deg": 0.045,
                "end": (48.8584, 2.2945),
                "cargos": [
                    ("Circuit VIP Tour Eiffel Coupe-File (48 pax)", 3),
                    ("Excursion Groupe Louvre & Seine", 2),
                    ("Tour Panoramique Paris Libre", 1),
                ],
            },
            {
                "axis": "Lyon Patrimoine (Bellecour - Fourvière - Confluences)",
                "warehouse_id": "ESCALE_LYON",
                "center": (45.7620, 4.8320),
                "radius_deg": 0.040,
                "end": (45.7578, 4.8320),
                "cargos": [
                    ("Groupe Musée des Confluences (45 pax)", 3),
                    ("Circuit Gastronomique Vieux-Lyon", 2),
                    ("Tour Panoramique Presqu'île", 1),
                ],
            },
            {
                "axis": "Marseille Littoral (Vieux-Port - Notre-Dame - Mucem)",
                "warehouse_id": "ESCALE_MARSEILLE",
                "center": (43.2951, 5.3744),
                "radius_deg": 0.040,
                "end": (43.2968, 5.3611),
                "cargos": [
                    ("Escale Croisière & Mucem Horodaté (50 pax)", 3),
                    ("Circuit Corniche Kennedy", 2),
                    ("Tour Panoramique Pharo", 1),
                ],
            },
            {
                "axis": "Bordeaux Grand Tour (Quinconces - Cité du Vin)",
                "warehouse_id": "ESCALE_BORDEAUX",
                "center": (44.8456, -0.5736),
                "radius_deg": 0.035,
                "end": (44.8626, -0.5504),
                "cargos": [
                    ("Dégustation VIP Cité du Vin (40 pax)", 3),
                    ("Visite Guidée Saint-Émilion / Quais", 2),
                    ("Circuit Quais de Garonne", 1),
                ],
            },
            {
                "axis": "Nice Côte d'Azur (Promenade des Anglais - Cimiez)",
                "warehouse_id": "ESCALE_NICE",
                "center": (43.6980, 7.2680),
                "radius_deg": 0.035,
                "end": (43.6952, 7.2653),
                "cargos": [
                    ("Excursion VIP Riviera & Villa Ephrussi (44 pax)", 3),
                    ("Circuit Colline du Château", 2),
                    ("Tour Panoramique Baie des Anges", 1),
                ],
            },
            {
                "axis": "Lille & Strasbourg — Circuits Historiques",
                "warehouse_id": "ESCALE_LILLE",
                "center": (50.6330, 3.0635),
                "radius_deg": 0.035,
                "end": (50.6372, 3.0633),
                "cargos": [
                    ("Visite Guidée Palais des Beaux-Arts (42 pax)", 2),
                    ("Circuit Grand'Place & Citadelle", 1),
                ],
            },
        ],
        "minor_incidents": [
            (25, "Déviation manifestation centre-ville", "", "Inversion ordre des escales possible."),
            (30, "Affluence parking autocars monument", "", "Dépose groupe autorisée zone B."),
            (20, "Trafic dense quais touristiques", "", "Guide à bord prévenu."),
        ],
        "severe_incidents": [
            (
                75,
                "Crevaison / panne climatisation autocar (48 pax)",
                "Régie CarVisite, crevaison près de l'escale avec 48 passagers VIP à bord.",
                "48 billets coupe-file horodatés en jeu — Car relais urgent.",
            ),
            (
                65,
                "Coupure obligatoire RSE chauffeur autocar (+45m)",
                "Plafond de 4h30 de conduite atteint, pause réglementaire de 45 min obligatoire.",
                "Créneau réservation groupe menacé.",
            ),
        ],
    },
}

# =============================================================================
# CONNEXION COSMOS DB & CACHE PROFIL MÉTIER (TTL 15s)
# =============================================================================
container_client = None
if COSMOS_ENDPOINT and COSMOS_KEY:
    try:
        cosmos_client = CosmosClient(COSMOS_ENDPOINT, credential=COSMOS_KEY)
        container_client = cosmos_client.get_database_client(
            COSMOS_DATABASE
        ).get_container_client(COSMOS_CONTAINER)
        print(f"✅ [SIMULATEUR] Connecté à Cosmos DB ({COSMOS_DATABASE}/{COSMOS_CONTAINER})")
    except Exception as exc:  # noqa: BLE001
        print(f"⚠️ [SIMULATEUR] Cosmos DB non accessible ({exc}), mode FRET par défaut.")

_RUNTIME_CACHE: dict[str, Any] = {
    "last_check": 0.0,
    "domain_key": "FRET",
    "ai_enabled": True,
}


def get_active_domain_and_state(ttl_seconds: float = 15.0) -> tuple[str, bool]:
    """Lit DOMAIN_PROFILE et SYSTEM_HEARTBEAT depuis Cosmos DB avec cache de 15 s."""
    now = time.monotonic()
    if (now - float(_RUNTIME_CACHE["last_check"])) < ttl_seconds:
        return str(_RUNTIME_CACHE["domain_key"]), bool(_RUNTIME_CACHE["ai_enabled"])

    _RUNTIME_CACHE["last_check"] = now
    if container_client is None:
        return str(_RUNTIME_CACHE["domain_key"]), bool(_RUNTIME_CACHE["ai_enabled"])

    try:
        dom_doc = container_client.read_item(
            item="DOMAIN_PROFILE", partition_key="DOMAIN_PROFILE"
        )
        if isinstance(dom_doc, dict) and dom_doc.get("domain_key"):
            key = str(dom_doc["domain_key"]).upper().strip()
            if key in DOMAIN_FLEET_SPECS:
                _RUNTIME_CACHE["domain_key"] = key
    except Exception as exc:  # noqa: BLE001
        print(f"ℹ️ [SIMULATEUR] Lecture DOMAIN_PROFILE ignorée : {exc}")

    try:
        hb_doc = container_client.read_item(
            item="SYSTEM_HEARTBEAT", partition_key="SYSTEM_HEARTBEAT"
        )
        if isinstance(hb_doc, dict):
            _RUNTIME_CACHE["ai_enabled"] = bool(hb_doc.get("ai_enabled", True))
    except Exception as exc:  # noqa: BLE001
        print(f"ℹ️ [SIMULATEUR] Lecture SYSTEM_HEARTBEAT ignorée : {exc}")

    return str(_RUNTIME_CACHE["domain_key"]), bool(_RUNTIME_CACHE["ai_enabled"])


def _random_urban_point(center: tuple[float, float], radius_deg: float) -> tuple[float, float]:
    """Génère une position GPS urbaine organique (dispersion polaire 2D, jamais alignée)."""
    angle = random.uniform(0.0, 2.0 * math.pi)
    distance = radius_deg * math.sqrt(random.uniform(0.05, 1.0))
    # Correction longitude selon la latitude française (~cos(47°))
    d_lat = distance * math.sin(angle)
    d_lng = (distance * math.cos(angle)) / 0.68
    return round(center[0] + d_lat, 5), round(center[1] + d_lng, 5)


def _interpolate_waypoints(
    waypoints: list[tuple[float, float]], progress: float
) -> tuple[float, float]:
    """Interpole la position GPS le long d'une chaîne de waypoints autoroutiers réels."""
    if not waypoints:
        return 46.60335, 1.88833
    if len(waypoints) == 1:
        return waypoints[0]

    clamped = max(0.0, min(1.0, progress))
    seg_count = len(waypoints) - 1
    scaled = clamped * seg_count
    seg_idx = min(seg_count - 1, int(scaled))
    local_t = scaled - seg_idx

    p1 = waypoints[seg_idx]
    p2 = waypoints[seg_idx + 1]
    lat = p1[0] + (p2[0] - p1[0]) * local_t
    lng = p1[1] + (p2[1] - p1[1]) * local_t
    return lat, lng


def build_domain_fleet(domain_key: str, count: int = 30) -> list[dict[str, Any]]:
    """Construit une flotte de 30 véhicules calibrée pour le métier actif."""
    spec = DOMAIN_FLEET_SPECS.get(domain_key, DOMAIN_FLEET_SPECS["FRET"])
    routes = spec["routes"]
    is_urban = bool(spec.get("urban_scatter"))
    vehicles: list[dict[str, Any]] = []

    for idx in range(1, count + 1):
        route = routes[(idx - 1) % len(routes)]
        cargo_name, prio = route["cargos"][(idx - 1) % len(route["cargos"])]

        if is_urban and "center" in route:
            center = route["center"]
            radius_deg = float(route.get("radius_deg", 0.05))
            lat, lng = _random_urban_point(center, radius_deg)
            vehicles.append(
                {
                    "domain_key": domain_key,
                    "truck_id": f"{spec['prefix']}-{idx:02d}",
                    "license_plate": f"{spec['plate_prefix']}-{100 + idx:03d}-{(idx % 89) + 10:02d}",
                    "driver_token": f"{spec['driver_prefix']}-{900 + idx:03d}",
                    "axis": route["axis"],
                    "warehouse_id": route["warehouse_id"],
                    "cargo_type": cargo_name,
                    "priority": prio,
                    "urban_scatter": True,
                    "center": center,
                    "radius_deg": radius_deg,
                    "end": route["end"],
                    "heading": random.uniform(0.0, 2.0 * math.pi),
                    "lat": lat,
                    "lng": lng,
                }
            )
        else:
            waypoints = list(route.get("waypoints") or [route["start"], route["end"]])
            progress = round(random.uniform(0.05, 0.90), 4)
            speed_factor = round(random.uniform(0.65, 1.45), 3)
            lat_offset = round(random.uniform(-0.035, 0.035), 5)
            lng_offset = round(random.uniform(-0.045, 0.045), 5)
            base_lat, base_lng = _interpolate_waypoints(waypoints, progress)
            lat = round(base_lat + lat_offset, 5)
            lng = round(base_lng + lng_offset, 5)
            vehicles.append(
                {
                    "domain_key": domain_key,
                    "truck_id": f"{spec['prefix']}-{idx:02d}",
                    "license_plate": f"{spec['plate_prefix']}-{100 + idx:03d}-{(idx % 89) + 10:02d}",
                    "driver_token": f"{spec['driver_prefix']}-{900 + idx:03d}",
                    "axis": route["axis"],
                    "warehouse_id": route["warehouse_id"],
                    "cargo_type": cargo_name,
                    "priority": prio,
                    "urban_scatter": False,
                    "waypoints": waypoints,
                    "start": waypoints[0],
                    "end": waypoints[-1],
                    "progress": progress,
                    "speed_factor": speed_factor,
                    "lat_offset": lat_offset,
                    "lng_offset": lng_offset,
                    "lat": lat,
                    "lng": lng,
                }
            )
    return vehicles


def step_vehicle_telemetry(
    vehicle: dict[str, Any], domain_key: str, incident_rate: float = INCIDENT_RATE
) -> dict[str, Any]:
    """Fait progresser le véhicule (marche aléatoire urbaine ou corridor) et génère la trame."""
    spec = DOMAIN_FLEET_SPECS.get(domain_key, DOMAIN_FLEET_SPECS["FRET"])

    if vehicle.get("urban_scatter") and "center" in vehicle:
        # Déplacement urbain réaliste (marche aléatoire lissée dans le périmètre de la métropole)
        heading = float(vehicle.get("heading", 0.0)) + random.uniform(-0.65, 0.65)
        vehicle["heading"] = heading
        step_deg = random.uniform(0.0025, 0.0075)
        new_lat = float(vehicle["lat"]) + step_deg * math.sin(heading)
        new_lng = float(vehicle["lng"]) + (step_deg * math.cos(heading)) / 0.68

        c_lat, c_lng = vehicle["center"]
        max_r = float(vehicle.get("radius_deg", 0.055))
        if math.hypot(new_lat - c_lat, (new_lng - c_lng) * 0.68) > max_r:
            new_lat, new_lng = _random_urban_point((c_lat, c_lng), max_r * 0.75)

        lat = round(new_lat, 5)
        lng = round(new_lng, 5)
    else:
        speed_factor = float(vehicle.get("speed_factor", 1.0))
        step_delta = random.uniform(0.012, 0.032) * speed_factor
        new_progress = float(vehicle.get("progress", 0.2)) + step_delta
        if new_progress > 0.95:
            new_progress = random.uniform(0.03, 0.18)
            vehicle["lat_offset"] = round(random.uniform(-0.035, 0.035), 5)
            vehicle["lng_offset"] = round(random.uniform(-0.045, 0.045), 5)
        vehicle["progress"] = new_progress

        waypoints = vehicle.get("waypoints") or [vehicle["start"], vehicle["end"]]
        base_lat, base_lng = _interpolate_waypoints(waypoints, new_progress)
        lat_offset = float(vehicle.get("lat_offset", 0.0)) + random.uniform(-0.004, 0.004)
        lng_offset = float(vehicle.get("lng_offset", 0.0)) + random.uniform(-0.005, 0.005)
        lat = round(base_lat + lat_offset, 5)
        lng = round(base_lng + lng_offset, 5)

    vehicle["lat"] = lat
    vehicle["lng"] = lng

    # ~96 % nominal/faible retard, ~4 % incident (75 % modéré / 25 % sévère)
    if random.random() < incident_rate:
        if random.random() < 0.75:
            delay_min, incident_reason, voice_txt, wh_note = random.choice(
                spec["minor_incidents"]
            )
        else:
            delay_min, incident_reason, voice_txt, wh_note = random.choice(
                spec["severe_incidents"]
            )
    else:
        delay_min = random.choice([0, 0, 0, 5, 10])
        incident_reason = "RAS"
        voice_txt = ""
        wh_note = ""

    now_iso = datetime.now(UTC).isoformat()
    return {
        "DomainKey": domain_key,
        "TruckId": vehicle["truck_id"],
        "LicensePlate": vehicle["license_plate"],
        "DriverToken": vehicle["driver_token"],
        "CurrentAxis": vehicle["axis"],
        "WarehouseId": vehicle["warehouse_id"],
        "CargoType": vehicle["cargo_type"],
        "Priority": vehicle["priority"],
        "DelayMinutes": delay_min,
        "IncidentReason": incident_reason,
        "DriverVoiceTranscript": voice_txt,
        "WarehouseTextNote": wh_note,
        "Latitude": lat,
        "Longitude": lng,
        "Timestamp": now_iso,
    }


async def run_simulator() -> None:
    if not EVENTSTREAM_CONN_STR or not EVENTHUB_NAME:
        print(
            "❌ [SIMULATEUR] FABRIC_EVENTSTREAM_CONNECTION_STRING ou FABRIC_EVENTSTREAM_NAME manquant."
        )
        return

    current_domain, _ = await asyncio.to_thread(get_active_domain_and_state, 0.0)
    fleet = build_domain_fleet(current_domain, count=30)
    vehicle_cursor = 0

    print(
        f"🚀 [SIMULATEUR] Démarré sur {EVENTHUB_NAME} | Métier actif : {current_domain} "
        f"| Cadence : {SIM_INTERVAL_SECONDS}s | Taux incidents : {INCIDENT_RATE * 100:.1f}%"
    )

    producer = EventHubProducerClient.from_connection_string(
        conn_str=EVENTSTREAM_CONN_STR,
        eventhub_name=EVENTHUB_NAME,
    )

    async with producer:
        while True:
            try:
                latest_domain, ai_enabled = await asyncio.to_thread(
                    get_active_domain_and_state
                )
                if latest_domain != current_domain:
                    print(
                        f"🔄 [SIMULATEUR] Bascule métier détectée : {current_domain} -> {latest_domain}. "
                        "Régénération de la flotte de 30 véhicules."
                    )
                    current_domain = latest_domain
                    fleet = build_domain_fleet(current_domain, count=30)
                    vehicle_cursor = 0

                if not ai_enabled and not CLOUD_HEADLESS_MODE:
                    await asyncio.sleep(SIM_INTERVAL_SECONDS)
                    continue

                vehicle = fleet[vehicle_cursor % len(fleet)]
                vehicle_cursor += 1

                payload = step_vehicle_telemetry(vehicle, current_domain)
                batch = await producer.create_batch()
                batch.add(EventData(json.dumps(payload, ensure_ascii=False)))
                await producer.send_batch(batch)

                status_tag = (
                    f"⚠️ {payload['IncidentReason']} (+{payload['DelayMinutes']}m)"
                    if payload["IncidentReason"] != "RAS"
                    else f"✅ Nominal (+{payload['DelayMinutes']}m)"
                )
                print(
                    f"📡 [{current_domain}] {payload['TruckId']} ({payload['WarehouseId']}) -> {status_tag}"
                )
            except Exception as exc:  # noqa: BLE001
                print(f"⚠️ [SIMULATEUR] Erreur d'envoi Event Hub : {exc}")

            await asyncio.sleep(SIM_INTERVAL_SECONDS)


if __name__ == "__main__":
    try:
        asyncio.run(run_simulator())
    except KeyboardInterrupt:
        print("\n🛑 Arrêt du Simulateur Télémétrique.")
