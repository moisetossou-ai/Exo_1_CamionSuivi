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

SIMULATOR_INTERVAL_SECONDS = max(5, int(os.getenv("SIMULATOR_INTERVAL_SECONDS", "30")))
INCIDENT_RATE = min(1.0, max(0.0, float(os.getenv("INCIDENT_RATE", "0.04"))))

# =============================================================================
# 1. CIRCUITS MULTI-ÉTAPES RÉELS PAR DOMAINE MÉTIER
#    Chaque trajet est une polyligne de points GPS réels (rues, avenues, monuments)
# =============================================================================
ROUTES_BY_DOMAIN: dict[str, dict[str, list[tuple[float, float]]]] = {
    "FRET": {
        "A1 - Paris-Lille": [(48.9000, 2.3500), (49.4170, 2.8260), (50.2910, 2.7775), (50.6292, 3.0573)],
        "A7 - Lyon-Marseille": [(45.7200, 4.8300), (44.9334, 4.8924), (43.9493, 4.8055), (43.2965, 5.3698)],
        "A10 - Tours-Bordeaux": [(47.3900, 0.6900), (46.5802, 0.3404), (45.6484, 0.1562), (44.8378, -0.5792)],
        "A25 - Dunkerque-Lille": [(51.0300, 2.3700), (50.7420, 2.5360), (50.6292, 3.0573)],
        "A4 - Paris-Strasbourg": [(48.8800, 2.4500), (49.2583, 4.0317), (49.1193, 6.1757), (48.5734, 7.7521)],
        "A6 - Paris-Lyon": [(48.7500, 2.3600), (47.7982, 3.5738), (46.7806, 4.8539), (45.7640, 4.8357)],
        "A13 - Paris-Rouen": [(48.8900, 2.2200), (48.9930, 1.7140), (49.4432, 1.0999)],
        "A71 - Orléans-Clermont": [(47.9000, 1.9000), (47.0810, 2.3988), (45.7772, 3.0870)],
        "A62 - Bordeaux-Toulouse": [(44.8400, -0.5800), (44.2031, 0.6164), (43.6047, 1.4442)],
        "A31 - Metz-Nancy": [(49.1200, 6.1700), (48.9040, 6.0540), (48.6921, 6.1844)],
        "A11 - Paris-Nantes": [(48.4000, 1.5000), (48.0061, 0.1996), (47.4784, -0.5632), (47.2184, -1.5536)],
        "A9 - Montpellier-Perpignan": [(43.6100, 3.8700), (43.3442, 3.2158), (43.1839, 3.0031), (42.6887, 2.8948)],
        "A8 - Aix-Nice": [(43.5300, 5.4500), (43.4670, 6.4670), (43.5528, 7.0174), (43.7102, 7.2620)],
        "A20 - Vierzon-Limoges": [(47.2200, 2.0700), (46.8103, 1.6911), (45.8336, 1.2611)],
        "A28 - Rouen-Le Mans": [(49.4400, 1.0900), (48.4329, 0.0913), (48.0061, 0.1996)],
        "A36 - Beaune-Mulhouse": [(47.0200, 4.8400), (47.2378, 6.0241), (47.7508, 7.3359)],
        "A89 - Lyon-Bordeaux": [(45.7500, 4.8500), (45.7772, 3.0870), (45.1840, 0.7210), (44.8378, -0.5792)],
        "A84 - Caen-Rennes": [(49.1800, -0.3700), (48.8380, -1.2010), (48.1173, -1.6778)],
        "A43 - Lyon-Chambéry": [(45.7500, 4.8500), (45.5880, 5.2740), (45.5646, 5.9178)],
        "A64 - Bayonne-Pau": [(43.4900, -1.4700), (43.4830, -0.7740), (43.2951, -0.3708)],
    },
    "TAXITOUR": {
        "Paris Opéra -> Roissy-CDG T2E (via A1)": [
            (48.8719, 2.3316),  # Opéra Garnier
            (48.8842, 2.3553),  # Gare du Nord
            (48.9012, 2.3595),  # Porte de la Chapelle
            (48.9362, 2.3574),  # Saint-Denis Stade de France
            (48.9810, 2.4950),  # Parc des Expositions Villepinte
            (49.0097, 2.5479),  # Aéroport Paris-CDG Terminal 2E
        ],
        "Châtelet -> Aéroport Paris-Orly (via A6b)": [
            (48.8584, 2.3470),  # Châtelet
            (48.8339, 2.3557),  # Place d'Italie
            (48.8180, 2.3570),  # Porte d'Italie
            (48.7760, 2.3590),  # Chevilly-Larue / A6b
            (48.7262, 2.3652),  # Aéroport Paris-Orly Ouest
        ],
        "République -> Gare de Lyon (via Bd Beaumarchais / Bastille)": [
            (48.8676, 2.3638),  # Place de la République
            (48.8530, 2.3692),  # Place de la Bastille
            (48.8475, 2.3718),  # Rue de Lyon
            (48.8443, 2.3744),  # Gare de Lyon
        ],
        "Étoile / Champs-Élysées -> La Défense (Axe Historique)": [
            (48.8738, 2.2950),  # Arc de Triomphe
            (48.8780, 2.2825),  # Porte Maillot
            (48.8845, 2.2620),  # Avenue Charles de Gaulle (Neuilly)
            (48.8918, 2.2384),  # La Défense - Grande Arche
        ],
        "Roissy-CDG -> La Défense (via A86 Nord)": [
            (49.0097, 2.5479),  # Roissy-CDG
            (48.9480, 2.4160),  # Le Bourget
            (48.9360, 2.3280),  # Gennevilliers A86
            (48.8918, 2.2384),  # La Défense
        ],
        "Porte Maillot -> Château de Versailles (via A13)": [
            (48.8780, 2.2825),  # Porte Maillot
            (48.8520, 2.2320),  # Pont de Saint-Cloud
            (48.8280, 2.1720),  # Vaucresson A13
            (48.8049, 2.1204),  # Château de Versailles
        ],
    },
    "CARVISITE": {
        "Paris Circuit Royal (Opéra -> Louvre -> Concorde -> Champs-Élysées -> Tour Eiffel)": [
            (48.8719, 2.3316),  # 1. Opéra Garnier
            (48.8675, 2.3294),  # 2. Place Vendôme
            (48.8606, 2.3376),  # 3. Musée du Louvre
            (48.8656, 2.3212),  # 4. Place de la Concorde
            (48.8698, 2.3075),  # 5. Avenue des Champs-Élysées
            (48.8738, 2.2950),  # 6. Arc de Triomphe
            (48.8629, 2.2876),  # 7. Place du Trocadéro
            (48.8584, 2.2945),  # 8. Tour Eiffel / Quai Branly
        ],
        "Paris Rive Gauche & Montmartre (Notre-Dame -> Hôtel de Ville -> Pigalle -> Sacré-Cœur)": [
            (48.8530, 2.3499),  # 1. Cathédrale Notre-Dame de Paris
            (48.8566, 2.3522),  # 2. Hôtel de Ville
            (48.8676, 2.3638),  # 3. Place de la République
            (48.8822, 2.3372),  # 4. Boulevard de Clichy / Pigalle
            (48.8867, 2.3431),  # 5. Basilique du Sacré-Cœur (Montmartre)
        ],
        "Lyon Patrimoine (Bellecour -> Opéra -> Parc Tête d'Or -> Confluences)": [
            (45.7578, 4.8320),  # 1. Place Bellecour
            (45.7676, 4.8357),  # 2. Hôtel de Ville / Opéra de Lyon
            (45.7772, 4.8552),  # 3. Parc de la Tête d'Or
            (45.7536, 4.8270),  # 4. Quais du Rhône / Perrache
            (45.7329, 4.8183),  # 5. Musée des Confluences
        ],
        "Marseille Littoral (Vieux-Port -> Corniche Kennedy -> Notre-Dame -> Mucem)": [
            (43.2951, 5.3744),  # 1. Vieux-Port (Quai des Belges)
            (43.2845, 5.3560),  # 2. Corniche Président John Fitzgerald Kennedy
            (43.2840, 5.3712),  # 3. Basilique Notre-Dame de la Garde
            (43.2967, 5.3610),  # 4. Mucem / Esplanade du J4
        ],
        "Bordeaux Grand Tour (Quinconces -> Miroir d'Eau -> Pont de Pierre -> Cité du Vin)": [
            (44.8453, -0.5736),  # 1. Place des Quinconces
            (44.8412, -0.5698),  # 2. Place de la Bourse & Miroir d'Eau
            (44.8380, -0.5635),  # 3. Pont de Pierre
            (44.8624, -0.5506),  # 4. La Cité du Vin (Bassins à Flot)
        ],
        "Nice Côte d'Azur (Promenade des Anglais -> Place Masséna -> Vieux-Nice -> Port)": [
            (43.6942, 7.2530),  # 1. Promenade des Anglais (Negresco)
            (43.6969, 7.2700),  # 2. Place Masséna
            (43.6960, 7.2762),  # 3. Cours Saleya (Vieux-Nice)
            (43.6961, 7.2852),  # 4. Port Lympia
        ],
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
]

TAXITOUR_TEMPLATES = [
    {"axis": "Paris Opéra -> Roissy-CDG T2E (via A1)", "warehouse_id": "HUB_CDG", "priority": 3, "cargo": "Transfert VIP Aéroport"},
    {"axis": "Châtelet -> Aéroport Paris-Orly (via A6b)", "warehouse_id": "HUB_ORLY", "priority": 3, "cargo": "Transfert VIP Aéroport"},
    {"axis": "République -> Gare de Lyon (via Bd Beaumarchais / Bastille)", "warehouse_id": "GARE_LYON", "priority": 2, "cargo": "Navette Gare TGV"},
    {"axis": "Étoile / Champs-Élysées -> La Défense (Axe Historique)", "warehouse_id": "LA_DEFENSE", "priority": 2, "cargo": "Berline Affaires"},
    {"axis": "Roissy-CDG -> La Défense (via A86 Nord)", "warehouse_id": "LA_DEFENSE", "priority": 3, "cargo": "Berline Affaires"},
    {"axis": "Porte Maillot -> Château de Versailles (via A13)", "warehouse_id": "LA_DEFENSE", "priority": 2, "cargo": "Voiture PMR (Mobilité Réduite)"},
]

CARVISITE_TEMPLATES = [
    {"axis": "Paris Circuit Royal (Opéra -> Louvre -> Concorde -> Champs-Élysées -> Tour Eiffel)", "warehouse_id": "ESCALE_EIFFEL", "priority": 3, "cargo": "Paris Grand Tour (Eiffel - Louvre)"},
    {"axis": "Paris Rive Gauche & Montmartre (Notre-Dame -> Hôtel de Ville -> Pigalle -> Sacré-Cœur)", "warehouse_id": "ESCALE_LOUVRE", "priority": 3, "cargo": "Paris Rive Gauche & Montmartre"},
    {"axis": "Lyon Patrimoine (Bellecour -> Opéra -> Parc Tête d'Or -> Confluences)", "warehouse_id": "ESCALE_LYON", "priority": 2, "cargo": "Lyon Patrimoine (Bellecour - Fourvière)"},
    {"axis": "Marseille Littoral (Vieux-Port -> Corniche Kennedy -> Notre-Dame -> Mucem)", "warehouse_id": "ESCALE_MARSEILLE", "priority": 2, "cargo": "Marseille Littoral (Vieux-Port - Mucem)"},
    {"axis": "Bordeaux Grand Tour (Quinconces -> Miroir d'Eau -> Pont de Pierre -> Cité du Vin)", "warehouse_id": "ESCALE_BORDEAUX", "priority": 1, "cargo": "Bordeaux Vignobles & Place de la Bourse"},
    {"axis": "Nice Côte d'Azur (Promenade des Anglais -> Place Masséna -> Vieux-Nice -> Port)", "warehouse_id": "ESCALE_NICE", "priority": 2, "cargo": "Nice Côte d'Azur (Promenade des Anglais)"},
]


def _build_domain_fleets() -> dict[str, list[dict[str, Any]]]:
    fret_fleet: list[dict[str, Any]] = []
    for idx in range(1, 31):
        tpl = FRET_BASE_FLEET[(idx - 1) % len(FRET_BASE_FLEET)]
        fret_fleet.append(
            {
                "truck_id": f"TRUCK-{idx:02d}",
                "driver_token": f"DRV-{900 + idx}",
                "axis": tpl["axis"],
                "warehouse_id": tpl["warehouse_id"],
                "priority": tpl["priority"],
                "cargo": tpl["cargo"],
                "progress": round(((idx * 0.11) % 0.85) + 0.05, 2),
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


def calculate_dynamic_gps(
    truck: dict[str, Any], domain_key: str
) -> tuple[float, float, list[list[float]]]:
    """
    Interpole la position GPS réelle le long des segments multi-étapes du circuit urbain
    et retourne (latitude, longitude, route_points_restants).
    """
    axis = truck["axis"]
    domain_routes = ROUTES_BY_DOMAIN.get(domain_key, ROUTES_BY_DOMAIN["FRET"])
    waypoints = domain_routes.get(axis) or [(48.8584, 2.2945), (48.8606, 2.3376)]

    step = random.uniform(0.03, 0.06)
    truck["progress"] = (truck.get("progress", 0.0) + step) % 1.0
    p = truck["progress"]

    if len(waypoints) < 2:
        lat, lng = waypoints[0]
        return round(lat, 5), round(lng, 5), [[lat, lng]]

    num_segments = len(waypoints) - 1
    scaled = p * num_segments
    seg_idx = min(num_segments - 1, int(scaled))
    seg_t = scaled - seg_idx

    start_lat, start_lng = waypoints[seg_idx]
    end_lat, end_lng = waypoints[seg_idx + 1]

    # Micro-variation routière réaliste (~15 m) pour rester strictement sur l'avenue
    noise_lat = random.uniform(-0.00015, 0.00015)
    noise_lng = random.uniform(-0.00015, 0.00015)

    current_lat = round(start_lat + (end_lat - start_lat) * seg_t + noise_lat, 5)
    current_lng = round(start_lng + (end_lng - start_lng) * seg_t + noise_lng, 5)

    remaining_route = [[current_lat, current_lng]] + [
        [round(pt[0], 5), round(pt[1], 5)] for pt in waypoints[seg_idx + 1 :]
    ]
    return current_lat, current_lng, remaining_route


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
    print("   • Circuits urbains réels intra-muros & synchronisation DOMAIN_PROFILE")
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

            base_num = truck["truck_id"].split("-")[-1]
            vehicle_id = f"{custom_prefix}-{base_num}"

            delay = scenario["delay"]
            now = datetime.now(UTC)
            lat, lng, route_points = calculate_dynamic_gps(truck, domain_key)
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
                "RoutePoints": route_points,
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