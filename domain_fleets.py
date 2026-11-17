from __future__ import annotations

import random
from typing import Any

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
        "A11 - Paris-Nantes": [(48.4000, 1.5000), (48.0061, 0.1996), (47.4784, -0.5632), (47.2184, -1.5536)],
    },
    "TAXITOUR": {
        "Paris Opéra -> Roissy-CDG T2E (via A1)": [
            (48.8719, 2.3316), (48.8842, 2.3553), (48.9012, 2.3595), (48.9362, 2.3574), (49.0097, 2.5479)
        ],
        "Châtelet -> Aéroport Paris-Orly (via A6b)": [
            (48.8584, 2.3470), (48.8339, 2.3557), (48.8180, 2.3570), (48.7262, 2.3652)
        ],
        "République -> Gare de Lyon (via Bastille)": [
            (48.8676, 2.3638), (48.8530, 2.3692), (48.8443, 2.3744)
        ],
        "Champs-Élysées -> La Défense (Axe Historique)": [
            (48.8738, 2.2950), (48.8780, 2.2825), (48.8845, 2.2620), (48.8918, 2.2384)
        ],
        "Roissy-CDG -> La Défense (via A86 Nord)": [
            (49.0097, 2.5479), (48.9480, 2.4160), (48.9360, 2.3280), (48.8918, 2.2384)
        ],
        "Porte Maillot -> Château de Versailles (via A13)": [
            (48.8780, 2.2825), (48.8520, 2.2320), (48.8049, 2.1204)
        ],
    },
    "CARVISITE": {
        "Paris Circuit Royal (Opéra -> Louvre -> Concorde -> Champs-Élysées -> Tour Eiffel)": [
            (48.8719, 2.3316), (48.8675, 2.3294), (48.8606, 2.3376), (48.8656, 2.3212),
            (48.8698, 2.3075), (48.8738, 2.2950), (48.8629, 2.2876), (48.8584, 2.2945)
        ],
        "Paris Rive Gauche & Montmartre (Notre-Dame -> Hôtel de Ville -> Pigalle -> Sacré-Cœur)": [
            (48.8530, 2.3499), (48.8566, 2.3522), (48.8676, 2.3638), (48.8822, 2.3372), (48.8867, 2.3431)
        ],
        "Paris Quartier Latin & Invalides (Bastille -> Panthéon -> Saint-Germain -> Invalides)": [
            (48.8530, 2.3692), (48.8462, 2.3464), (48.8539, 2.3338), (48.8565, 2.3127)
        ],
        "Lyon Patrimoine (Bellecour -> Opéra -> Parc Tête d'Or -> Confluences)": [
            (45.7578, 4.8320), (45.7676, 4.8357), (45.7772, 4.8552), (45.7536, 4.8270), (45.7329, 4.8183)
        ],
        "Marseille Littoral (Vieux-Port -> Corniche Kennedy -> Notre-Dame -> Mucem)": [
            (43.2951, 5.3744), (43.2845, 5.3560), (43.2840, 5.3712), (43.2967, 5.3610)
        ],
        "Bordeaux Grand Tour (Quinconces -> Miroir d'Eau -> Pont de Pierre -> Cité du Vin)": [
            (44.8453, -0.5736), (44.8412, -0.5698), (44.8380, -0.5635), (44.8624, -0.5506)
        ],
        "Nice Côte d'Azur (Promenade des Anglais -> Place Masséna -> Vieux-Nice -> Port)": [
            (43.6942, 7.2530), (43.6969, 7.2700), (43.6960, 7.2762), (43.6961, 7.2852)
        ],
        "Strasbourg Grande Île (Place Kléber -> Cathédrale -> Petite France -> Parlement)": [
            (48.5833, 7.7458), (48.5818, 7.7509), (48.5800, 7.7405), (48.5975, 7.7689)
        ],
        "Nantes Cité des Ducs (Château -> Île de Nantes Machines -> Place Royale)": [
            (47.2162, -1.5497), (47.2063, -1.5643), (47.2144, -1.5583)
        ],
        "Toulouse Ville Rose (Capitole -> Saint-Sernin -> Pont Neuf -> Cité de l'Espace)": [
            (43.6043, 1.4438), (43.6084, 1.4420), (43.6001, 1.4392), (43.5868, 1.4932)
        ],
    },
}

CARVISITE_TEMPLATES = [
    # 10 cars à Paris répartis sur 3 circuits
    {"axis": "Paris Circuit Royal (Opéra -> Louvre -> Concorde -> Champs-Élysées -> Tour Eiffel)", "warehouse_id": "ESCALE_EIFFEL", "priority": 3, "cargo": "Paris Grand Tour (Opéra - Louvre - Eiffel)"},
    {"axis": "Paris Circuit Royal (Opéra -> Louvre -> Concorde -> Champs-Élysées -> Tour Eiffel)", "warehouse_id": "ESCALE_EIFFEL", "priority": 3, "cargo": "Paris Grand Tour (Opéra - Louvre - Eiffel)"},
    {"axis": "Paris Circuit Royal (Opéra -> Louvre -> Concorde -> Champs-Élysées -> Tour Eiffel)", "warehouse_id": "ESCALE_EIFFEL", "priority": 2, "cargo": "Paris Grand Tour (Opéra - Louvre - Eiffel)"},
    {"axis": "Paris Circuit Royal (Opéra -> Louvre -> Concorde -> Champs-Élysées -> Tour Eiffel)", "warehouse_id": "ESCALE_EIFFEL", "priority": 3, "cargo": "Paris Grand Tour (Opéra - Louvre - Eiffel)"},
    {"axis": "Paris Rive Gauche & Montmartre (Notre-Dame -> Hôtel de Ville -> Pigalle -> Sacré-Cœur)", "warehouse_id": "ESCALE_LOUVRE", "priority": 3, "cargo": "Paris Rive Gauche & Montmartre"},
    {"axis": "Paris Rive Gauche & Montmartre (Notre-Dame -> Hôtel de Ville -> Pigalle -> Sacré-Cœur)", "warehouse_id": "ESCALE_LOUVRE", "priority": 2, "cargo": "Paris Rive Gauche & Montmartre"},
    {"axis": "Paris Rive Gauche & Montmartre (Notre-Dame -> Hôtel de Ville -> Pigalle -> Sacré-Cœur)", "warehouse_id": "ESCALE_LOUVRE", "priority": 2, "cargo": "Paris Rive Gauche & Montmartre"},
    {"axis": "Paris Quartier Latin & Invalides (Bastille -> Panthéon -> Saint-Germain -> Invalides)", "warehouse_id": "ESCALE_EIFFEL", "priority": 1, "cargo": "Paris Quartier Latin & Invalides"},
    {"axis": "Paris Quartier Latin & Invalides (Bastille -> Panthéon -> Saint-Germain -> Invalides)", "warehouse_id": "ESCALE_EIFFEL", "priority": 2, "cargo": "Paris Quartier Latin & Invalides"},
    {"axis": "Paris Quartier Latin & Invalides (Bastille -> Panthéon -> Saint-Germain -> Invalides)", "warehouse_id": "ESCALE_EIFFEL", "priority": 1, "cargo": "Paris Quartier Latin & Invalides"},
    # 4 cars à Lyon
    {"axis": "Lyon Patrimoine (Bellecour -> Opéra -> Parc Tête d'Or -> Confluences)", "warehouse_id": "ESCALE_LYON", "priority": 2, "cargo": "Lyon Patrimoine (Bellecour - Confluences)"},
    {"axis": "Lyon Patrimoine (Bellecour -> Opéra -> Parc Tête d'Or -> Confluences)", "warehouse_id": "ESCALE_LYON", "priority": 3, "cargo": "Lyon Patrimoine (Bellecour - Confluences)"},
    {"axis": "Lyon Patrimoine (Bellecour -> Opéra -> Parc Tête d'Or -> Confluences)", "warehouse_id": "ESCALE_LYON", "priority": 1, "cargo": "Lyon Patrimoine (Bellecour - Confluences)"},
    {"axis": "Lyon Patrimoine (Bellecour -> Opéra -> Parc Tête d'Or -> Confluences)", "warehouse_id": "ESCALE_LYON", "priority": 2, "cargo": "Lyon Patrimoine (Bellecour - Confluences)"},
    # 4 cars à Marseille
    {"axis": "Marseille Littoral (Vieux-Port -> Corniche Kennedy -> Notre-Dame -> Mucem)", "warehouse_id": "ESCALE_MARSEILLE", "priority": 2, "cargo": "Marseille Littoral (Vieux-Port - Mucem)"},
    {"axis": "Marseille Littoral (Vieux-Port -> Corniche Kennedy -> Notre-Dame -> Mucem)", "warehouse_id": "ESCALE_MARSEILLE", "priority": 3, "cargo": "Marseille Littoral (Vieux-Port - Mucem)"},
    {"axis": "Marseille Littoral (Vieux-Port -> Corniche Kennedy -> Notre-Dame -> Mucem)", "warehouse_id": "ESCALE_MARSEILLE", "priority": 1, "cargo": "Marseille Littoral (Vieux-Port - Mucem)"},
    {"axis": "Marseille Littoral (Vieux-Port -> Corniche Kennedy -> Notre-Dame -> Mucem)", "warehouse_id": "ESCALE_MARSEILLE", "priority": 2, "cargo": "Marseille Littoral (Vieux-Port - Mucem)"},
    # 3 cars à Bordeaux
    {"axis": "Bordeaux Grand Tour (Quinconces -> Miroir d'Eau -> Pont de Pierre -> Cité du Vin)", "warehouse_id": "ESCALE_BORDEAUX", "priority": 2, "cargo": "Bordeaux Vignobles & Cité du Vin"},
    {"axis": "Bordeaux Grand Tour (Quinconces -> Miroir d'Eau -> Pont de Pierre -> Cité du Vin)", "warehouse_id": "ESCALE_BORDEAUX", "priority": 1, "cargo": "Bordeaux Vignobles & Cité du Vin"},
    {"axis": "Bordeaux Grand Tour (Quinconces -> Miroir d'Eau -> Pont de Pierre -> Cité du Vin)", "warehouse_id": "ESCALE_BORDEAUX", "priority": 3, "cargo": "Bordeaux Vignobles & Cité du Vin"},
    # 3 cars à Nice
    {"axis": "Nice Côte d'Azur (Promenade des Anglais -> Place Masséna -> Vieux-Nice -> Port)", "warehouse_id": "ESCALE_NICE", "priority": 2, "cargo": "Nice Côte d'Azur (Promenade - Port)"},
    {"axis": "Nice Côte d'Azur (Promenade des Anglais -> Place Masséna -> Vieux-Nice -> Port)", "warehouse_id": "ESCALE_NICE", "priority": 3, "cargo": "Nice Côte d'Azur (Promenade - Port)"},
    {"axis": "Nice Côte d'Azur (Promenade des Anglais -> Place Masséna -> Vieux-Nice -> Port)", "warehouse_id": "ESCALE_NICE", "priority": 1, "cargo": "Nice Côte d'Azur (Promenade - Port)"},
    # 2 cars à Strasbourg, 2 à Nantes, 2 à Toulouse
    {"axis": "Strasbourg Grande Île (Place Kléber -> Cathédrale -> Petite France -> Parlement)", "warehouse_id": "ESCALE_STRASBOURG", "priority": 2, "cargo": "Strasbourg Grande Île & Europe"},
    {"axis": "Strasbourg Grande Île (Place Kléber -> Cathédrale -> Petite France -> Parlement)", "warehouse_id": "ESCALE_STRASBOURG", "priority": 1, "cargo": "Strasbourg Grande Île & Europe"},
    {"axis": "Nantes Cité des Ducs (Château -> Île de Nantes Machines -> Place Royale)", "warehouse_id": "ESCALE_NANTES", "priority": 2, "cargo": "Nantes Cité des Ducs & Machines"},
    {"axis": "Nantes Cité des Ducs (Château -> Île de Nantes Machines -> Place Royale)", "warehouse_id": "ESCALE_NANTES", "priority": 1, "cargo": "Nantes Cité des Ducs & Machines"},
    {"axis": "Toulouse Ville Rose (Capitole -> Saint-Sernin -> Pont Neuf -> Cité de l'Espace)", "warehouse_id": "ESCALE_TOULOUSE", "priority": 2, "cargo": "Toulouse Ville Rose & Espace"},
    {"axis": "Toulouse Ville Rose (Capitole -> Saint-Sernin -> Pont Neuf -> Cité de l'Espace)", "warehouse_id": "ESCALE_TOULOUSE", "priority": 1, "cargo": "Toulouse Ville Rose & Espace"},
]

TAXITOUR_TEMPLATES = [
    {"axis": "Paris Opéra -> Roissy-CDG T2E (via A1)", "warehouse_id": "HUB_CDG", "priority": 3, "cargo": "Transfert VIP Aéroport"},
    {"axis": "Châtelet -> Aéroport Paris-Orly (via A6b)", "warehouse_id": "HUB_ORLY", "priority": 3, "cargo": "Transfert VIP Aéroport"},
    {"axis": "République -> Gare de Lyon (via Bastille)", "warehouse_id": "GARE_LYON", "priority": 2, "cargo": "Navette Gare TGV"},
    {"axis": "Champs-Élysées -> La Défense (Axe Historique)", "warehouse_id": "LA_DEFENSE", "priority": 2, "cargo": "Berline Affaires"},
    {"axis": "Roissy-CDG -> La Défense (via A86 Nord)", "warehouse_id": "LA_DEFENSE", "priority": 3, "cargo": "Berline Affaires"},
    {"axis": "Porte Maillot -> Château de Versailles (via A13)", "warehouse_id": "LA_DEFENSE", "priority": 2, "cargo": "Voiture PMR (Mobilité Réduite)"},
]

FRET_TEMPLATES = [
    {"axis": "A1 - Paris-Lille", "warehouse_id": "WH-LIL", "priority": 3, "cargo": "Vaccins & Produits Frais (Frigo)"},
    {"axis": "A7 - Lyon-Marseille", "warehouse_id": "WH-MRS", "priority": 1, "cargo": "Marchandise Générale (Palette)"},
    {"axis": "A10 - Tours-Bordeaux", "warehouse_id": "WH-BDX", "priority": 2, "cargo": "Pièces Aéronautiques (JIT)"},
    {"axis": "A25 - Dunkerque-Lille", "warehouse_id": "WH-LIL", "priority": 1, "cargo": "Textile & Électroménager"},
    {"axis": "A4 - Paris-Strasbourg", "warehouse_id": "WH-STR", "priority": 2, "cargo": "Composants Automobiles"},
    {"axis": "A6 - Paris-Lyon", "warehouse_id": "WH-LYO", "priority": 3, "cargo": "Produits Chimiques Réglementés"},
    {"axis": "A13 - Paris-Rouen", "warehouse_id": "WH-ROU", "priority": 1, "cargo": "Papeterie & Emballage"},
    {"axis": "A71 - Orléans-Clermont", "warehouse_id": "WH-CLE", "priority": 2, "cargo": "Pneus & Pièces Usine"},
    {"axis": "A62 - Bordeaux-Toulouse", "warehouse_id": "WH-TLS", "priority": 3, "cargo": "Composants Spatial & Défense"},
    {"axis": "A11 - Paris-Nantes", "warehouse_id": "WH-NTE", "priority": 2, "cargo": "Agroalimentaire Sec"},
]


def interpolate_route_position(
    domain_key: str, axis: str, progress: float
) -> tuple[float, float, list[list[float]]]:
    domain_routes = ROUTES_BY_DOMAIN.get(domain_key, ROUTES_BY_DOMAIN["FRET"])
    waypoints = domain_routes.get(axis) or [(48.8584, 2.2945), (48.8606, 2.3376)]
    if len(waypoints) < 2:
        lat, lng = waypoints[0]
        return round(lat, 5), round(lng, 5), [[round(lat, 5), round(lng, 5)]]

    p = max(0.0, min(0.99, progress))
    num_segments = len(waypoints) - 1
    scaled = p * num_segments
    seg_idx = min(num_segments - 1, int(scaled))
    seg_t = scaled - seg_idx

    s_lat, s_lng = waypoints[seg_idx]
    e_lat, e_lng = waypoints[seg_idx + 1]
    noise_lat = random.uniform(-0.0002, 0.0002)
    noise_lng = random.uniform(-0.0002, 0.0002)

    lat = round(s_lat + (e_lat - s_lat) * seg_t + noise_lat, 5)
    lng = round(s_lng + (e_lng - s_lng) * seg_t + noise_lng, 5)
    remaining = [[lat, lng]] + [[round(pt[0], 5), round(pt[1], 5)] for pt in waypoints[seg_idx + 1 :]]
    return lat, lng, remaining


def generate_initial_30_vehicles(domain_key: str, prefix_override: str | None = None) -> list[dict[str, Any]]:
    key = str(domain_key or "FRET").upper()
    if key == "CARVISITE":
        templates = CARVISITE_TEMPLATES
        prefix = (prefix_override or "BUS").upper()
    elif key == "TAXITOUR":
        templates = TAXITOUR_TEMPLATES
        prefix = (prefix_override or "TAXI").upper()
    else:
        templates = FRET_TEMPLATES
        prefix = (prefix_override or "TRUCK").upper()

    vehicles: list[dict[str, Any]] = []
    for idx in range(1, 31):
        tpl = templates[(idx - 1) % len(templates)]
        # Répartit les 30 véhicules à différents avancements sur chaque circuit
        progress = round(((idx * 0.19) % 0.88) + 0.04, 2)
        lat, lng, route_points = interpolate_route_position(key, tpl["axis"], progress)
        vehicles.append(
            {
                "vehicle_id": f"{prefix}-{idx:02d}",
                "driver_token": f"DRV-{900 + idx}",
                "axis": tpl["axis"],
                "warehouse_id": tpl["warehouse_id"],
                "priority": tpl["priority"],
                "cargo": tpl["cargo"],
                "progress": progress,
                "latitude": lat,
                "longitude": lng,
                "route_points": route_points,
            }
        )
    return vehicles