from __future__ import annotations

import random

FRET_ROUTES: list[dict] = [
    {
        "axis": "A1 - Paris-Lille",
        "warehouse_id": "JIT_FACTORY",
        "cargo": "Vaccins & Produits Frais (Frigo)",
        "priority": 3,
        "points": [
            [48.8566, 2.3522],
            [49.1829, 2.4850],
            [49.4179, 2.8261],
            [49.8941, 2.2958],
            [50.2910, 2.7775],
            [50.6292, 3.0573],
        ],
    },
    {
        "axis": "A6 - Paris-Lyon",
        "warehouse_id": "ECOMMERCE_HUB",
        "cargo": "Composants Aéronautiques (Flux Tendu)",
        "priority": 3,
        "points": [
            [48.8566, 2.3522],
            [48.4047, 2.7016],
            [47.7982, 3.5738],
            [47.0260, 4.8400],
            [46.3069, 4.8287],
            [45.7640, 4.8357],
        ],
    },
    {
        "axis": "A7 - Lyon-Marseille",
        "warehouse_id": "PORT_EXPORT",
        "cargo": "Conteneur Frigorifique Export",
        "priority": 3,
        "points": [
            [45.7640, 4.8357],
            [45.5240, 4.8780],
            [44.9334, 4.8924],
            [44.5581, 4.7508],
            [43.9493, 4.8055],
            [43.2965, 5.3698],
        ],
    },
    {
        "axis": "A10 - Tours-Bordeaux",
        "warehouse_id": "STANDARD_WH",
        "cargo": "Palettes Standard B2B",
        "priority": 1,
        "points": [
            [47.3941, 0.6848],
            [46.8103, 0.5406],
            [46.5802, 0.3404],
            [45.6484, 0.1562],
            [44.8378, -0.5792],
        ],
    },
    {
        "axis": "A4 - Paris-Strasbourg",
        "warehouse_id": "ECOMMERCE_HUB",
        "cargo": "Denrées Périssables Retail",
        "priority": 2,
        "points": [
            [48.8566, 2.3522],
            [48.9565, 4.3631],
            [49.1193, 6.1757],
            [48.6921, 6.1844],
            [48.5734, 7.7521],
        ],
    },
    {
        "axis": "A13 - Paris-Rouen",
        "warehouse_id": "PORT_EXPORT",
        "cargo": "Matériaux & Fret Industriel",
        "priority": 1,
        "points": [
            [48.8566, 2.3522],
            [48.9936, 1.7145],
            [49.0933, 1.4847],
            [49.4432, 1.0999],
            [49.4944, 0.1079],
        ],
    },
]

TAXITOUR_ROUTES: list[dict] = [
    {
        "axis": "A1 - Paris Centre -> Aéroport CDG",
        "warehouse_id": "HUB_CDG",
        "cargo": "Transfert VIP Aéroport",
        "priority": 3,
        "points": [
            [48.8698, 2.3075],
            [48.9012, 2.3590],
            [48.9362, 2.4250],
            [48.9750, 2.5010],
            [49.0097, 2.5479],
        ],
    },
    {
        "axis": "A6B - Opéra -> Aéroport Orly",
        "warehouse_id": "HUB_ORLY",
        "cargo": "Transfert VIP Aéroport",
        "priority": 3,
        "points": [
            [48.8708, 2.3322],
            [48.8339, 2.3450],
            [48.7905, 2.3560],
            [48.7510, 2.3620],
            [48.7262, 2.3652],
        ],
    },
    {
        "axis": "Boulevard Haussmann -> Gare de Lyon",
        "warehouse_id": "GARE_LYON",
        "cargo": "Navette Gare TGV",
        "priority": 2,
        "points": [
            [48.8752, 2.3264],
            [48.8660, 2.3490],
            [48.8532, 2.3692],
            [48.8443, 2.3744],
        ],
    },
    {
        "axis": "N13 - Étoile -> La Défense Parvis",
        "warehouse_id": "LA_DEFENSE",
        "cargo": "Berline Affaires",
        "priority": 2,
        "points": [
            [48.8738, 2.2950],
            [48.8825, 2.2720],
            [48.8889, 2.2545],
            [48.8924, 2.2360],
        ],
    },
    {
        "axis": "Rive Gauche - Montparnasse -> Saint-Germain",
        "warehouse_id": "GARE_LYON",
        "cargo": "Course Urbaine Immédiate",
        "priority": 1,
        "points": [
            [48.8414, 2.3209],
            [48.8490, 2.3320],
            [48.8540, 2.3338],
            [48.8566, 2.3522],
        ],
    },
]

CARVISITE_ROUTES: list[dict] = [
    {
        "axis": "Paris Grand Tour (Opéra - Louvre - Eiffel)",
        "warehouse_id": "ESCALE_EIFFEL",
        "cargo": "Paris Grand Tour (Opéra - Louvre - Champs-Élysées - Eiffel)",
        "priority": 3,
        "points": [
            [48.8719, 2.3316],
            [48.8606, 2.3376],
            [48.8698, 2.3075],
            [48.8626, 2.2875],
            [48.8584, 2.2945],
        ],
    },
    {
        "axis": "Paris Rive Gauche & Montmartre",
        "warehouse_id": "ESCALE_LOUVRE",
        "cargo": "Paris Rive Gauche & Montmartre (Notre-Dame - Sacré-Cœur)",
        "priority": 3,
        "points": [
            [48.8530, 2.3499],
            [48.8606, 2.3376],
            [48.8842, 2.3324],
            [48.8867, 2.3431],
        ],
    },
    {
        "axis": "Lyon Patrimoine (Bellecour - Confluences)",
        "warehouse_id": "ESCALE_LYON",
        "cargo": "Lyon Patrimoine (Bellecour - Tête d'Or - Confluences)",
        "priority": 2,
        "points": [
            [45.7772, 4.8552],
            [45.7676, 4.8357],
            [45.7578, 4.8320],
            [45.7435, 4.8180],
        ],
    },
    {
        "axis": "Marseille Littoral (Vieux-Port - Mucem)",
        "warehouse_id": "ESCALE_MARSEILLE",
        "cargo": "Marseille Littoral (Vieux-Port - Corniche - Mucem)",
        "priority": 2,
        "points": [
            [43.2951, 5.3744],
            [43.2840, 5.3520],
            [43.2968, 5.3610],
        ],
    },
    {
        "axis": "Bordeaux Grand Tour (Quinconces - Cité du Vin)",
        "warehouse_id": "ESCALE_BORDEAUX",
        "cargo": "Bordeaux Grand Tour (Quinconces - Miroir d'Eau - Cité du Vin)",
        "priority": 1,
        "points": [
            [44.8453, -0.5736],
            [44.8412, -0.5692],
            [44.8622, -0.5504],
        ],
    },
    {
        "axis": "Nice Côte d'Azur (Promenade des Anglais)",
        "warehouse_id": "ESCALE_NICE",
        "cargo": "Nice Côte d'Azur (Promenade des Anglais - Masséna - Port)",
        "priority": 2,
        "points": [
            [43.6947, 7.2543],
            [43.6960, 7.2656],
            [43.6972, 7.2702],
            [43.6956, 7.2852],
        ],
    },
]


def _interpolate_position(points: list[list[float]], progress: float) -> tuple[float, float]:
    """Interpole une coordonnée GPS (lat, lng) le long d'une polyligne."""
    if not points:
        return (48.8566, 2.3522)
    if len(points) == 1 or progress <= 0.0:
        return (float(points[0][0]), float(points[0][1]))
    if progress >= 1.0:
        return (float(points[-1][0]), float(points[-1][1]))

    scaled = progress * (len(points) - 1)
    idx = min(int(scaled), len(points) - 2)
    frac = scaled - idx
    lat = points[idx][0] + (points[idx + 1][0] - points[idx][0]) * frac
    lng = points[idx][1] + (points[idx + 1][1] - points[idx][1]) * frac
    return (round(float(lat), 5), round(float(lng), 5))


def generate_initial_30_vehicles(
    domain_key: str = "FRET",
    prefix_override: str | None = None,
) -> list[dict]:
    """Génère 30 véhicules géolocalisés adaptés au domaine métier (FRET, TAXITOUR, CARVISITE)."""
    clean_domain = str(domain_key or "FRET").upper().strip()
    if clean_domain == "TAXITOUR":
        routes = TAXITOUR_ROUTES
        default_prefix = "TAXI"
    elif clean_domain == "CARVISITE":
        routes = CARVISITE_ROUTES
        default_prefix = "BUS"
    else:
        routes = FRET_ROUTES
        default_prefix = "TRUCK"

    prefix = (prefix_override or default_prefix).upper().strip()
    rng = random.Random(42)
    vehicles: list[dict] = []

    for idx in range(1, 31):
        route = routes[(idx - 1) % len(routes)]
        points = route["points"]
        progress = round(rng.uniform(0.12, 0.85), 3)
        lat, lng = _interpolate_position(points, progress)
        vehicle_id = f"{prefix}-{idx:02d}"
        driver_token = f"DRV-{900 + idx}"

        vehicles.append(
            {
                "vehicle_id": vehicle_id,
                "driver_token": driver_token,
                "axis": route["axis"],
                "warehouse_id": route["warehouse_id"],
                "priority": route["priority"],
                "cargo": route["cargo"],
                "latitude": lat,
                "longitude": lng,
                "route_points": points,
                "progress": progress,
            }
        )

    return vehicles
