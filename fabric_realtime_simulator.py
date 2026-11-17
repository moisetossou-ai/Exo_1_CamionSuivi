from __future__ import annotations

import json
import os
import random
import threading
import time
from datetime import UTC, datetime
from typing import Any

from azure.eventhub import EventData, EventHubProducerClient
from dotenv import load_dotenv

load_dotenv(override=True)

EVENTSTREAM_CONNECTION_STRING = os.getenv(
    "FABRIC_EVENTSTREAM_CONNECTION_STRING"
) or os.getenv("FABRIC_CONSUMER_CONNECTION_STRING")
EVENTSTREAM_NAME = os.getenv("FABRIC_EVENTSTREAM_NAME") or os.getenv(
    "FABRIC_CONSUMER_EVENTHUB_NAME"
)

COSMOS_ENDPOINT = os.getenv("COSMOS_ENDPOINT")
COSMOS_KEY = os.getenv("COSMOS_KEY")
COSMOS_DATABASE = os.getenv("COSMOS_DATABASE", "TourDeControleDB")
COSMOS_CONTAINER = os.getenv("COSMOS_CONTAINER", "production_state")

# Paramètres FinOps & cadence réaliste pour 30 véhicules (surchargeables via variables d'environnement)
SIMULATOR_INTERVAL_SECONDS = max(5, int(os.getenv("SIMULATOR_INTERVAL_SECONDS", "30")))
INCIDENT_RATE = min(1.0, max(0.0, float(os.getenv("INCIDENT_RATE", "0.04"))))

# =============================================================================
# 1. CORRIDORS & ITINÉRAIRES PAR DOMAINE MÉTIER
# =============================================================================
CORRIDOR_COORDS_BY_DOMAIN: dict[str, dict[str, dict[str, tuple[float, float]]]] = {
    "FRET": {
        "A1 - Paris-Lille": {"start": (48.900, 2.350), "end": (50.630, 3.060)},
        "A7 - Lyon-Marseille": {"start": (45.720, 4.830), "end": (43.320, 5.370)},
        "A10 - Tours-Bordeaux": {"start": (47.390, 0.690), "end": (44.840, -0.580)},
        "A25 - Dunkerque-Lille": {"start": (51.030, 2.370), "end": (50.630, 3.060)},
        "A4 - Paris-Strasbourg": {"start": (48.880, 2.450), "end": (48.580, 7.740)},
        "A6 - Paris-Lyon": {"start": (48.750, 2.360), "end": (45.780, 4.800)},
        "A13 - Paris-Rouen": {"start": (48.890, 2.220), "end": (49.440, 1.090)},
        "A71 - Orléans-Clermont": {"start": (47.900, 1.900), "end": (45.780, 3.080)},
        "A62 - Bordeaux-Toulouse": {"start": (44.840, -0.580), "end": (43.600, 1.440)},
        "A31 - Metz-Nancy": {"start": (49.120, 6.170), "end": (48.690, 6.180)},
        "A11 - Paris-Nantes": {"start": (48.400, 1.500), "end": (47.220, -1.550)},
        "A9 - Montpellier-Perpignan": {"start": (43.610, 3.870), "end": (42.690, 2.890)},
        "A8 - Aix-Nice": {"start": (43.530, 5.450), "end": (43.700, 7.260)},
        "A20 - Vierzon-Limoges": {"start": (47.220, 2.070), "end": (45.830, 1.260)},
        "A28 - Rouen-Le Mans": {"start": (49.440, 1.090), "end": (48.000, 0.200)},
        "A36 - Beaune-Mulhouse": {"start": (47.020, 4.840), "end": (47.750, 7.340)},
        "A89 - Lyon-Bordeaux": {"start": (45.750, 4.850), "end": (44.840, -0.580)},
        "A84 - Caen-Rennes": {"start": (49.180, -0.370), "end": (48.110, -1.680)},
        "A43 - Lyon-Chambéry": {"start": (45.750, 4.850), "end": (45.570, 5.920)},
        "A64 - Bayonne-Pau": {"start": (43.490, -1.470), "end": (43.300, -0.370)},
        "A1 - Senlis-Arras": {"start": (49.200, 2.580), "end": (50.290, 2.780)},
        "A6 - Chalon-Mâcon": {"start": (46.780, 4.850), "end": (46.300, 4.830)},
        "A10 - Blois-Poitiers": {"start": (47.590, 1.330), "end": (46.580, 0.340)},
        "A7 - Valence-Avignon": {"start": (44.930, 4.890), "end": (43.950, 4.810)},
        "A26 - Reims-Calais": {"start": (49.250, 4.030), "end": (50.950, 1.860)},
        "A4 - Reims-Metz": {"start": (49.250, 4.030), "end": (49.120, 6.170)},
        "A29 - Amiens-Le Havre": {"start": (49.890, 2.300), "end": (49.490, 0.110)},
        "A75 - Clermont-Béziers": {"start": (45.780, 3.080), "end": (43.340, 3.220)},
        "A61 - Toulouse-Narbonne": {"start": (43.600, 1.440), "end": (43.180, 3.000)},
        "A81 - Le Mans-Laval": {"start": (48.000, 0.200), "end": (48.070, -0.770)},
    },
    "TAXITOUR": {
        "A1 - Paris Opera -> Roissy-CDG T2E": {"start": (48.871, 2.332), "end": (49.009, 2.548)},
        "A6b - Châtelet -> Aéroport Orly Ouest": {"start": (48.858, 2.347), "end": (48.726, 2.365)},
        "Boulevard Diderot -> Gare de Lyon": {"start": (48.867, 2.363), "end": (48.844, 2.374)},
        "Avenue Charles de Gaulle -> La Défense": {"start": (48.878, 2.283), "end": (48.892, 2.238)},
        "A86 - Roissy-CDG -> La Défense": {"start": (49.009, 2.548), "end": (48.892, 2.238)},
        "Périphérique Sud -> Gare Montparnasse": {"start": (48.822, 2.338), "end": (48.841, 2.321)},
        "A13 - Porte Maillot -> Versailles": {"start": (48.878, 2.282), "end": (48.804, 2.120)},
        "Rue de Rivoli -> Gare du Nord": {"start": (48.860, 2.341), "end": (48.880, 2.355)},
    },
    "CARVISITE": {
        "Paris Circuit Royal (Louvre -> Tour Eiffel)": {"start": (48.861, 2.338), "end": (48.858, 2.295)},
        "Paris Rive Droite (Opéra -> Montmartre)": {"start": (48.872, 2.332), "end": (48.886, 2.343)},
        "Lyon Presqu'île (Bellecour -> Fourvière)": {"start": (45.758, 4.832), "end": (45.762, 4.822)},
        "Marseille Littoral (Vieux-Port -> Mucem)": {"start": (43.295, 5.374), "end": (43.297, 5.361)},
        "Bordeaux Patrimoine (Quinconces -> Bourse)": {"start": (44.845, -0.574), "end": (44.841, -0.570)},
        "Nice Baie des Anges (Promenade -> Port)": {"start": (43.695, 7.265), "end": (43.696, 7.285)},
    },
}

# =============================================================================
# 2. CATALOGUE DES FLOTTES DE 30 VÉHICULES PAR DOMAINE MÉTIER (100% RGPD)
# =============================================================================
FRET_BASE_FLEET = [
    {"axis": "A1 - Paris-Lille", "warehouse_id": "WH-LIL", "priority": 3, "cargo": "Vaccins & Produits Frais (Frigo)", "progress": 0.15},
    {"axis": "A7 - Lyon-Marseille", "warehouse_id": "WH-MRS", "priority": 1, "cargo": "Marchandise Générale (Palette)", "progress": 0.40},
    {"axis": "A10 - Tours-Bordeaux", "warehouse_id": "WH-BDX", "priority": 2, "cargo": "Pièces Aéronautiques (JIT)", "progress": 0.60},
    {"axis": "A25 - Dunkerque-Lille", "warehouse_id": "WH-LIL", "priority": 1, "cargo": "Textile & Électroménager", "progress": 0.25},
    {"axis": "A4 - Paris-Strasbourg", "warehouse_id": "WH-STR", "priority": 2, "cargo": "Composants Automobiles", "progress": 0.50},
    {"axis": "A6 - Paris-Lyon", "warehouse_id": "WH-LYO", "priority": 3, "cargo": "Produits Chimiques Réglementés", "progress": 0.35},
    {"axis": "A13 - Paris-Rouen", "warehouse_id": "WH-ROU", "priority": 1, "cargo": "Papeterie & Emballage", "progress": 0.70},
    {"axis": "A71 - Orléans-Clermont", "warehouse_id": "WH-CLE", "priority": 2, "cargo": "Pneus & Pièces Usine", "progress": 0.10},
    {"axis": "A62 - Bordeaux-Toulouse", "warehouse_id": "WH-TLS", "priority": 3, "cargo": "Composants Spatial & Défense", "progress": 0.45},
    {"axis": "A31 - Metz-Nancy", "warehouse_id": "WH-MET", "priority": 1, "cargo": "Matériaux de Construction", "progress": 0.80},
    {"axis": "A11 - Paris-Nantes", "warehouse_id": "WH-NTE", "priority": 2, "cargo": "Agroalimentaire Sec", "progress": 0.30},
    {"axis": "A9 - Montpellier-Perpignan", "warehouse_id": "WH-MPL", "priority": 3, "cargo": "Fruits & Légumes Primeurs", "progress": 0.55},
    {"axis": "A8 - Aix-Nice", "warehouse_id": "WH-NCE", "priority": 1, "cargo": "Boissons & Conserves", "progress": 0.65},
    {"axis": "A20 - Vierzon-Limoges", "warehouse_id": "WH-LMG", "priority": 2, "cargo": "Céramique Industrielle", "progress": 0.20},
    {"axis": "A28 - Rouen-Le Mans", "warehouse_id": "WH-LMS", "priority": 1, "cargo": "Mobilier & Décoration", "progress": 0.75},
    {"axis": "A36 - Beaune-Mulhouse", "warehouse_id": "WH-MLH", "priority": 3, "cargo": "Sérums & Équipements Médicaux", "progress": 0.40},
    {"axis": "A89 - Lyon-Bordeaux", "warehouse_id": "WH-BDX", "priority": 1, "cargo": "Bouteilles & Verre", "progress": 0.85},
    {"axis": "A84 - Caen-Rennes", "warehouse_id": "WH-RNS", "priority": 2, "cargo": "Produits Laitiers Frais", "progress": 0.15},
    {"axis": "A43 - Lyon-Chambéry", "warehouse_id": "WH-CHM", "priority": 1, "cargo": "Équipements de Sport", "progress": 0.50},
    {"axis": "A64 - Bayonne-Pau", "warehouse_id": "WH-PAU", "priority": 3, "cargo": "Turbines & Moteurs Hélico", "progress": 0.30},
    {"axis": "A1 - Senlis-Arras", "warehouse_id": "WH-LIL", "priority": 2, "cargo": "Grande Distribution J+1", "progress": 0.60},
    {"axis": "A6 - Chalon-Mâcon", "warehouse_id": "WH-LYO", "priority": 1, "cargo": "Vins & Spiritueux", "progress": 0.70},
    {"axis": "A10 - Blois-Poitiers", "warehouse_id": "WH-BDX", "priority": 2, "cargo": "Matériel Électronique", "progress": 0.25},
    {"axis": "A7 - Valence-Avignon", "warehouse_id": "WH-MRS", "priority": 3, "cargo": "Organes & Greffons Médicaux", "progress": 0.45},
    {"axis": "A26 - Reims-Calais", "warehouse_id": "WH-LIL", "priority": 1, "cargo": "Bazar & Colis E-commerce", "progress": 0.90},
    {"axis": "A4 - Reims-Metz", "warehouse_id": "WH-STR", "priority": 2, "cargo": "Quincaillerie Industrielle", "progress": 0.35},
    {"axis": "A29 - Amiens-Le Havre", "warehouse_id": "WH-HAV", "priority": 3, "cargo": "Conteneur Sous Douane Express", "progress": 0.50},
    {"axis": "A75 - Clermont-Béziers", "warehouse_id": "WH-MPL", "priority": 1, "cargo": "Alimentation Animale", "progress": 0.10},
    {"axis": "A61 - Toulouse-Narbonne", "warehouse_id": "WH-TLS", "priority": 2, "cargo": "Pièces Usinées Aéro", "progress": 0.65},
    {"axis": "A81 - Le Mans-Laval", "warehouse_id": "WH-RNS", "priority": 3, "cargo": "Produits Surgelés (-20°C)", "progress": 0.40},
]

TAXITOUR_TEMPLATES = [
    {"axis": "A1 - Paris Opera -> Roissy-CDG T2E", "warehouse_id": "HUB_CDG", "priority": 3, "cargo": "Transfert VIP Aéroport"},
    {"axis": "A6b - Châtelet -> Aéroport Orly Ouest", "warehouse_id": "HUB_ORLY", "priority": 3, "cargo": "Transfert VIP Aéroport"},
    {"axis": "Boulevard Diderot -> Gare de Lyon", "warehouse_id": "GARE_LYON", "priority": 2, "cargo": "Navette Gare TGV"},
    {"axis": "Avenue Charles de Gaulle -> La Défense", "warehouse_id": "LA_DEFENSE", "priority": 2, "cargo": "Berline Affaires"},
    {"axis": "A86 - Roissy-CDG -> La Défense", "warehouse_id": "LA_DEFENSE", "priority": 3, "cargo": "Berline Affaires"},
    {"axis": "Périphérique Sud -> Gare Montparnasse", "warehouse_id": "GARE_LYON", "priority": 1, "cargo": "Course Urbaine Immédiate"},
    {"axis": "A13 - Porte Maillot -> Versailles", "warehouse_id": "LA_DEFENSE", "priority": 2, "cargo": "Voiture PMR (Mobilité Réduite)"},
    {"axis": "Rue de Rivoli -> Gare du Nord", "warehouse_id": "GARE_LYON", "priority": 1, "cargo": "Course Urbaine Immédiate"},
]

CARVISITE_TEMPLATES = [
    {"axis": "Paris Circuit Royal (Louvre -> Tour Eiffel)", "warehouse_id": "ESCALE_EIFFEL", "priority": 3, "cargo": "Paris Grand Tour (Eiffel - Louvre)"},
    {"axis": "Paris Rive Droite (Opéra -> Montmartre)", "warehouse_id": "ESCALE_LOUVRE", "priority": 3, "cargo": "Paris Grand Tour (Eiffel - Louvre)"},
    {"axis": "Lyon Presqu'île (Bellecour -> Fourvière)", "warehouse_id": "ESCALE_LYON", "priority": 2, "cargo": "Lyon Patrimoine (Bellecour - Fourvière)"},
    {"axis": "Marseille Littoral (Vieux-Port -> Mucem)", "warehouse_id": "ESCALE_MARSEILLE", "priority": 2, "cargo": "Marseille Littoral (Vieux-Port - Mucem)"},
    {"axis": "Bordeaux Patrimoine (Quinconces -> Bourse)", "warehouse_id": "ESCALE_BORDEAUX", "priority": 1, "cargo": "Bordeaux Vignobles & Place de la Bourse"},
    {"axis": "Nice Baie des Anges (Promenade -> Port)", "warehouse_id": "ESCALE_NICE", "priority": 2, "cargo": "Nice Côte d'Azur (Promenade des Anglais)"},
]


def _build_domain_fleets() -> dict[str, list[dict[str, Any]]]:
    fret_fleet: list[dict[str, Any]] = []
    for idx, item in enumerate(FRET_BASE_FLEET, start=1):
        fret_fleet.append(
            {
                "truck_id": f"TRUCK-{idx:02d}",
                "driver_token": f"DRV-{900 + idx}",
                **item,
            }
        )

    taxi_fleet: list[dict[str, Any]] = []
    for idx in range(1, 31):
        tpl = TAXITOUR_TEMPLATES[(idx - 1) % len(TAXITOUR_TEMPLATES)]
        taxi_fleet.append(
            {
                "truck_id": f"TAXI-{idx:02d}",
                "driver_token": f"DRV-{900 + idx}",
                "axis": tpl["axis"],
                "warehouse_id": tpl["warehouse_id"],
                "priority": tpl["priority"],
                "cargo": tpl["cargo"],
                "progress": round(((idx * 0.13) % 0.85) + 0.05, 2),
            }
        )

    bus_fleet: list[dict[str, Any]] = []
    for idx in range(1, 31):
        tpl = CARVISITE_TEMPLATES[(idx - 1) % len(CARVISITE_TEMPLATES)]
        bus_fleet.append(
            {
                "truck_id": f"BUS-{idx:02d}",
                "driver_token": f"DRV-{900 + idx}",
                "axis": tpl["axis"],
                "warehouse_id": tpl["warehouse_id"],
                "priority": tpl["priority"],
                "cargo": tpl["cargo"],
                "progress": round(((idx * 0.17) % 0.85) + 0.05, 2),
            }
        )

    return {
        "FRET": fret_fleet,
        "TAXITOUR": taxi_fleet,
        "CARVISITE": bus_fleet,
    }


FLEETS_BY_DOMAIN = _build_domain_fleets()

# =============================================================================
# 3. SCÉNARIOS NOMINAUX & INCIDENTS PAR DOMAINE MÉTIER
# =============================================================================
NOMINAL_SCENARIOS_BY_DOMAIN: dict[str, list[dict[str, Any]]] = {
    "FRET": [
        {
            "incident": "RAS",
            "delay": 0,
            "voice": "Trafic fluide sur l'axe autoroutier, vitesse de croisière nominale.",
            "note": "Réception quai prête à l'heure prévue.",
        },
        {
            "incident": "Trafic légèrement ralenti",
            "delay": 5,
            "voice": "Léger ralentissement au péage, perte de temps négligeable.",
            "note": "Dans la marge de tolérance SLA.",
        },
        {
            "incident": "Densité habituelle périurbaine",
            "delay": 10,
            "voice": "Trafic dense mais roulant aux abords de la rocade.",
            "note": "Absorption par le tampon horaire standard.",
        },
    ],
    "TAXITOUR": [
        {
            "incident": "RAS",
            "delay": 0,
            "voice": "Progression fluide en voie réservée taxi, arrivée dans les temps au point de prise en charge.",
            "note": "Client prévenu par notification SMS.",
        },
        {
            "incident": "Trafic urbain modéré",
            "delay": 4,
            "voice": "Feux synchronisés sur les grands boulevards, léger ralentissement ponctuel.",
            "note": "Dans la franchise d'approche client.",
        },
    ],
    "CARVISITE": [
        {
            "incident": "RAS",
            "delay": 0,
            "voice": "Circuit panoramique fluide, groupe à bord et horaire d'escale respecté.",
            "note": "Créneau de dépose autocar confirmé au monument.",
        },
        {
            "incident": "Trafic touristique modéré",
            "delay": 6,
            "voice": "Circulation dense près du centre historique mais créneau d'escale maintenu.",
            "note": "Tolérance escale respectée.",
        },
    ],
}

INCIDENT_SCENARIOS_BY_DOMAIN: dict[str, list[dict[str, Any]]] = {
    "FRET": [
        {
            "incident": "Ralentissement important sur chaussée inondée",
            "delay": 35,
            "voice": "Le poste de conduite signale un ralentissement à 35 km/h suite aux intempéries.",
            "note": "Clause météo exceptionnelle : tolérance de 45 minutes accordée sans frais de retard.",
            "weight": 45,
            "allow_p3": False,
        },
        {
            "incident": "Bouchon suite à un accrochage matériel",
            "delay": 45,
            "voice": "Ralentissement important sur deux voies suite à un accrochage, reprise progressive du trafic.",
            "note": "Réaffectation automatique sur un quai secondaire possible sans pénalité majeure.",
            "weight": 30,
            "allow_p3": False,
        },
        {
            "incident": "Panne matérielle sur le tracteur",
            "delay": 120,
            "voice": "Le poste de conduite signale une panne moteur. Dépanneuse en cours d'intervention.",
            "note": "L'entrepôt refuse le déchargement si le retard dépasse 2 heures.",
            "weight": 15,
            "allow_p3": True,
        },
        {
            "incident": "Alerte de température sur groupe frigorifique",
            "delay": 50,
            "voice": "Le poste de conduite signale un voyant frigo orange clignotant avec +7°C sur les palettes de produits frais.",
            "note": "Priorité absolue : déchargement d'urgence requis dès l'arrivée au quai.",
            "weight": 10,
            "allow_p3": True,
        },
    ],
    "TAXITOUR": [
        {
            "incident": "Saturation périphérique parisien",
            "delay": 18,
            "voice": "Bouchon dense entre Porte de Bagnolet et Porte de la Chapelle, déviation par les maréchaux.",
            "note": "Surveiller la correspondance vol du passager VIP.",
            "weight": 50,
            "allow_p3": False,
        },
        {
            "incident": "Travaux voirie et fermeture accès dépose-minute",
            "delay": 25,
            "voice": "Accès dépose-minute saturé à la gare, contournement par l'entrée latérale.",
            "note": "Réaffectation possible à une voiture libre à moins de 4 minutes.",
            "weight": 25,
            "allow_p3": False,
        },
        {
            "incident": "Crevaison pneu avant droit en approche aéroport",
            "delay": 55,
            "voice": "Crevaison sur l'A1 direction Roissy-CDG, passager VIP à transférer d'urgence sur un véhicule de relais.",
            "note": "Escalade régulateur requise : envoi immédiat d'une berline de remplacement.",
            "weight": 25,
            "allow_p3": True,
        },
    ],
    "CARVISITE": [
        {
            "incident": "Manifestation et déviation centre-ville",
            "delay": 25,
            "voice": "Axe principal bloqué par un cortège, déviation par les quais hauts avec 25 minutes de retard.",
            "note": "Décaler le créneau de dépose autocar à l'escale suivante.",
            "weight": 50,
            "allow_p3": False,
        },
        {
            "incident": "Aire de dépose autocar monument saturée",
            "delay": 35,
            "voice": "Toutes les places autocars sont occupées devant le musée, attente en zone tampon.",
            "note": "Contacter l'agent d'escale pour libérer une travée.",
            "weight": 25,
            "allow_p3": False,
        },
        {
            "incident": "Alerte climatisation & coupure RSE chauffeur-guide",
            "delay": 65,
            "voice": "Défaut climatisation sur le circuit touristique et approche de la coupure légale de 45 minutes.",
            "note": "Escalade coordination requise : mobilisation d'un autocar de relais.",
            "weight": 25,
            "allow_p3": True,
        },
    ],
}

# =============================================================================
# 4. LECTURE DU PROFIL MÉTIER ACTIF DANS COSMOS DB (CACHE 15 S)
# =============================================================================
_cosmos_container = None
_domain_cache: dict[str, Any] = {
    "expires_at": 0.0,
    "domain_key": "FRET",
    "vehicle_prefix": "TRUCK",
    "cargo_label": "Fret",
}


def _get_cosmos_container():
    global _cosmos_container
    if _cosmos_container is not None:
        return _cosmos_container
    if not (COSMOS_ENDPOINT and COSMOS_KEY):
        return None
    try:
        from azure.cosmos import CosmosClient

        client = CosmosClient(COSMOS_ENDPOINT, credential=COSMOS_KEY)
        _cosmos_container = client.get_database_client(
            COSMOS_DATABASE
        ).get_container_client(COSMOS_CONTAINER)
    except Exception as err:  # noqa: BLE001
        print(f"⚠️ [SIMULATOR COSMOS] Connexion Cosmos DB indisponible : {err}")
    return _cosmos_container


def get_active_domain_config() -> dict[str, str]:
    """Lit DOMAIN_PROFILE depuis Cosmos DB avec un cache mémoire de 15 s."""
    now_ts = time.monotonic()
    if now_ts < _domain_cache["expires_at"]:
        return {
            "domain_key": _domain_cache["domain_key"],
            "vehicle_prefix": _domain_cache["vehicle_prefix"],
            "cargo_label": _domain_cache["cargo_label"],
        }

    container = _get_cosmos_container()
    if container is not None:
        try:
            doc = container.read_item(
                item="DOMAIN_PROFILE", partition_key="DOMAIN_PROFILE"
            )
            if isinstance(doc, dict):
                raw_key = str(doc.get("domain_key") or "").upper().strip()
                prefix = str(doc.get("vehicle_prefix") or "TRUCK").upper().strip()
                if raw_key in {"FRET", "TAXITOUR", "CARVISITE"}:
                    domain_key = raw_key
                elif prefix == "TAXI":
                    domain_key = "TAXITOUR"
                elif prefix == "BUS":
                    domain_key = "CARVISITE"
                else:
                    domain_key = "FRET"

                _domain_cache["domain_key"] = domain_key
                _domain_cache["vehicle_prefix"] = prefix or (
                    "TAXI"
                    if domain_key == "TAXITOUR"
                    else ("BUS" if domain_key == "CARVISITE" else "TRUCK")
                )
                _domain_cache["cargo_label"] = str(
                    doc.get("cargo_label") or "Fret"
                ).strip()
        except Exception as err:  # noqa: BLE001
            print(f"ℹ️ [SIMULATOR DOMAIN] Profil par défaut maintenu : {err}")

    _domain_cache["expires_at"] = now_ts + 15.0
    return {
        "domain_key": _domain_cache["domain_key"],
        "vehicle_prefix": _domain_cache["vehicle_prefix"],
        "cargo_label": _domain_cache["cargo_label"],
    }


stop_event = threading.Event()


def wait_for_enter():
    input()
    stop_event.set()


def calculate_dynamic_gps(truck: dict[str, Any], domain_key: str) -> tuple[float, float]:
    axis = truck["axis"]
    domain_corridors = CORRIDOR_COORDS_BY_DOMAIN.get(
        domain_key, CORRIDOR_COORDS_BY_DOMAIN["FRET"]
    )
    corridor = domain_corridors.get(
        axis, {"start": (48.856, 2.352), "end": (45.764, 4.835)}
    )

    step = random.uniform(0.03, 0.06)
    truck["progress"] = (truck.get("progress", 0.0) + step) % 1.0
    p = truck["progress"]

    start_lat, start_lng = corridor["start"]
    end_lat, end_lng = corridor["end"]

    noise_lat = random.uniform(-0.0008, 0.0008)
    noise_lng = random.uniform(-0.0008, 0.0008)

    current_lat = round(start_lat + (end_lat - start_lat) * p + noise_lat, 5)
    current_lng = round(start_lng + (end_lng - start_lng) * p + noise_lng, 5)

    return current_lat, current_lng


def format_delayed_eta(base_hour: int, base_minute: int, delay_minutes: int) -> str:
    total_minutes = (base_hour * 60 + base_minute + delay_minutes) % (24 * 60)
    return f"{total_minutes // 60:02d}:{total_minutes % 60:02d}"


def main():
    if not EVENTSTREAM_CONNECTION_STRING or not EVENTSTREAM_NAME:
        print("❌ Chaîne de connexion ou nom du Hub manquant dans le .env.")
        return

    print("==========================================================================")
    print("🔒 SIMULATEUR MULTI-DOMAINES RGPD & AI ACT (FRET / TAXITOUR / CARVISITE)")
    print("   • Zéro nom en clair dans le streaming : utilisation de DriverToken")
    print("   • Synchronisation à chaud avec DOMAIN_PROFILE dans Cosmos DB")
    print(
        f"   • Cadence FinOps : 1 trame / {SIMULATOR_INTERVAL_SECONDS}s | Taux incidents : {int(INCIDENT_RATE * 100)}%"
    )
    print("==========================================================================")

    if os.getenv("CLOUD_HEADLESS_MODE") == "true":
        print(
            "\n☁️ Mode Cloud (Headless) activé : exécution en continu 24/7. Le simulateur ne s'arrêtera pas.\n"
        )
    else:
        print("\n👉 Appuie sur [ENTRÉE] à tout moment pour ARRÊTER le simulateur :\n")
        input_thread = threading.Thread(target=wait_for_enter, daemon=True)
        input_thread.start()

    producer = EventHubProducerClient.from_connection_string(
        conn_str=EVENTSTREAM_CONNECTION_STRING, eventhub_name=EVENTSTREAM_NAME
    )

    last_announced_domain = None

    with producer:
        while not stop_event.is_set():
            domain_cfg = get_active_domain_config()
            domain_key = domain_cfg["domain_key"]
            custom_prefix = domain_cfg["vehicle_prefix"]
            cargo_label = domain_cfg["cargo_label"]

            if domain_key != last_announced_domain:
                print(
                    f"\n🔄 [SIMULATOR HOT-RELOAD] Bascule télémétrique active -> Domaine : {domain_key} (Préfixe : {custom_prefix}-XX)\n"
                )
                last_announced_domain = domain_key

            active_fleet = FLEETS_BY_DOMAIN.get(domain_key, FLEETS_BY_DOMAIN["FRET"])
            nominal_pool = NOMINAL_SCENARIOS_BY_DOMAIN.get(
                domain_key, NOMINAL_SCENARIOS_BY_DOMAIN["FRET"]
            )
            incident_pool = INCIDENT_SCENARIOS_BY_DOMAIN.get(
                domain_key, INCIDENT_SCENARIOS_BY_DOMAIN["FRET"]
            )

            is_incident = random.random() < INCIDENT_RATE
            if is_incident:
                weights = [s["weight"] for s in incident_pool]
                scenario = random.choices(incident_pool, weights=weights, k=1)[0]
                if scenario["allow_p3"]:
                    truck = random.choice(active_fleet)
                else:
                    standard_trucks = [
                        t for t in active_fleet if t["priority"] in (1, 2)
                    ]
                    truck = random.choice(standard_trucks or active_fleet)
            else:
                truck = random.choice(active_fleet)
                scenario = random.choice(nominal_pool)

            # Applique le préfixe personnalisé s'il a été édité manuellement dans l'IHM
            base_num = truck["truck_id"].split("-")[-1]
            vehicle_id = f"{custom_prefix}-{base_num}"

            delay = scenario["delay"]
            now = datetime.now(UTC)
            lat, lng = calculate_dynamic_gps(truck, domain_key)
            delayed_eta = format_delayed_eta(18, 0, delay)

            payload = {
                "TruckId": vehicle_id,
                "DriverToken": truck["driver_token"],
                "CurrentAxis": truck["axis"],
                "WarehouseId": truck["warehouse_id"],
                "Priority": truck["priority"],
                "CargoType": truck["cargo"],
                "DomainKey": domain_key,
                "Latitude": lat,
                "Longitude": lng,
                "ProgressPct": round(truck["progress"] * 100, 1),
                "DelayMinutes": delay,
                "IncidentReason": scenario["incident"],
                "DriverVoiceTranscript": scenario["voice"],
                "WarehouseTextNote": scenario["note"],
                "InitialEta": "18:00",
                "DelayedEta": delayed_eta,
                "Timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
            }

            event_data = EventData(json.dumps(payload, ensure_ascii=False))
            batch = producer.create_batch()
            batch.add(event_data)
            producer.send_batch(batch)

            priority_label = {
                1: "🟢 [P1 - STANDARD]",
                2: "🟡 [P2 - PRIORITAIRE]",
                3: "🔴 [P3 - CRITIQUE]",
            }[truck["priority"]]
            flow_tag = "⚠️ INCIDENT" if is_incident else "✅ NOMINAL (0-Token)"

            print(
                f"[{now.strftime('%H:%M:%S')}] 📡 [{domain_key}] {flow_tag} | {vehicle_id} (Token: {truck['driver_token']}) | {priority_label}"
            )
            print(
                f"   📍 GPS : ({lat}, {lng}) -> Avancement : {payload['ProgressPct']}%"
            )
            print(
                f"   📦 {cargo_label} : {truck['cargo']} | Retard : +{delay} min (ETA: {delayed_eta})"
            )

            for _ in range(SIMULATOR_INTERVAL_SECONDS):
                if stop_event.is_set():
                    break
                time.sleep(1)

    print("\n🛑 Simulateur arrêté proprement.")


if __name__ == "__main__":
    main()