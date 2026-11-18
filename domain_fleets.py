from __future__ import annotations

import math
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
        "axis": "Paris — Transfert Aéroport CDG",
        "warehouse_id": "HUB_CDG",
        "cargo": "Transfert VIP Aéroport CDG 2E",
        "priority": 3,
        "urban_center": [48.8738, 2.3450],
        "scatter_radius": 0.085,
        "points": [
            [48.8698, 2.3075],
            [48.9362, 2.4250],
            [49.0097, 2.5479],
        ],
    },
    {
        "axis": "Paris — Liaison Aéroport Orly / Gare de Lyon",
        "warehouse_id": "HUB_ORLY",
        "cargo": "Transfert VIP Orly 4",
        "priority": 3,
        "urban_center": [48.8443, 2.3522],
        "scatter_radius": 0.075,
        "points": [
            [48.8708, 2.3322],
            [48.7905, 2.3560],
            [48.7262, 2.3652],
        ],
    },
    {
        "axis": "Lyon — Part-Dieu & Aéroport Saint-Exupéry",
        "warehouse_id": "HUB_LYON",
        "cargo": "Transfert VIP Lyon Saint-Exupéry",
        "priority": 3,
        "urban_center": [45.7606, 4.8590],
        "scatter_radius": 0.065,
        "points": [
            [45.7606, 4.8590],
            [45.7430, 4.9700],
            [45.7256, 5.0811],
        ],
    },
    {
        "axis": "Marseille — Vieux-Port, Saint-Charles & Marignane",
        "warehouse_id": "HUB_MARSEILLE",
        "cargo": "Navette TGV Saint-Charles",
        "priority": 2,
        "urban_center": [43.3026, 5.3806],
        "scatter_radius": 0.065,
        "points": [
            [43.3026, 5.3806],
            [43.3710, 5.3010],
            [43.4393, 5.2214],
        ],
    },
    {
        "axis": "Bordeaux — Gare Saint-Jean & Mérignac",
        "warehouse_id": "HUB_BORDEAUX",
        "cargo": "Navette Gare Bordeaux Saint-Jean",
        "priority": 2,
        "urban_center": [44.8378, -0.5792],
        "scatter_radius": 0.055,
        "points": [
            [44.8378, -0.5792],
            [44.8330, -0.6474],
            [44.8283, -0.7156],
        ],
    },
    {
        "axis": "Lille — Gare Lille-Flandres & Lesquin",
        "warehouse_id": "HUB_LILLE",
        "cargo": "Transfert Eurostar Lille-Europe",
        "priority": 3,
        "urban_center": [50.6365, 3.0698],
        "scatter_radius": 0.050,
        "points": [
            [50.6365, 3.0698],
            [50.5999, 3.0783],
            [50.5633, 3.0869],
        ],
    },
    {
        "axis": "Nice — Promenade des Anglais & Aéroport NCE",
        "warehouse_id": "HUB_NICE",
        "cargo": "Transfert VIP Nice Côte d'Azur T2",
        "priority": 3,
        "urban_center": [43.6952, 7.2653],
        "scatter_radius": 0.045,
        "points": [
            [43.6952, 7.2653],
            [43.6768, 7.2406],
            [43.6584, 7.2159],
        ],
    },
    {
        "axis": "Toulouse — Capitole & Aéroport Blagnac",
        "warehouse_id": "HUB_TOULOUSE",
        "cargo": "Navette Gare Matabiau",
        "priority": 2,
        "urban_center": [43.6047, 1.4442],
        "scatter_radius": 0.050,
        "points": [
            [43.6047, 1.4442],
            [43.6169, 1.4040],
            [43.6291, 1.3638],
        ],
    },
    {
        "axis": "Nantes & Strasbourg — Hubs Métropolitains",
        "warehouse_id": "HUB_NANTES",
        "cargo": "Course Urbaine Métropole",
        "priority": 1,
        "urban_center": [47.2184, -1.5536],
        "scatter_radius": 0.050,
        "points": [
            [47.2184, -1.5536],
            [47.1858, -1.5821],
            [47.1532, -1.6107],
        ],
    },
]

CARVISITE_ROUTES: list[dict] = [
    {
        "axis": "Paris Grand Tour (Opéra - Louvre - Eiffel)",
        "warehouse_id": "ESCALE_EIFFEL",
        "cargo": "Circuit VIP Tour Eiffel Coupe-File (48 pax)",
        "priority": 3,
        "urban_center": [48.8620, 2.3220],
        "scatter_radius": 0.045,
        "points": [
            [48.8719, 2.3316],
            [48.8606, 2.3376],
            [48.8584, 2.2945],
        ],
    },
    {
        "axis": "Paris Rive Gauche & Montmartre",
        "warehouse_id": "ESCALE_LOUVRE",
        "cargo": "Groupe Musée du Louvre Horodaté (45 pax)",
        "priority": 3,
        "urban_center": [48.8680, 2.3410],
        "scatter_radius": 0.045,
        "points": [
            [48.8530, 2.3499],
            [48.8867, 2.3431],
            [48.8606, 2.3376],
        ],
    },
    {
        "axis": "Lyon Patrimoine (Bellecour - Fourvière - Confluences)",
        "warehouse_id": "ESCALE_LYON",
        "cargo": "Circuit Gastronomique Vieux-Lyon",
        "priority": 2,
        "urban_center": [45.7620, 4.8320],
        "scatter_radius": 0.040,
        "points": [
            [45.7772, 4.8552],
            [45.7676, 4.8357],
            [45.7578, 4.8320],
        ],
    },
    {
        "axis": "Marseille Littoral (Vieux-Port - Notre-Dame - Mucem)",
        "warehouse_id": "ESCALE_MARSEILLE",
        "cargo": "Escale Croisière & Mucem Horodaté (50 pax)",
        "priority": 3,
        "urban_center": [43.2951, 5.3744],
        "scatter_radius": 0.040,
        "points": [
            [43.2951, 5.3744],
            [43.2840, 5.3520],
            [43.2968, 5.3610],
        ],
    },
    {
        "axis": "Bordeaux Grand Tour (Quinconces - Cité du Vin)",
        "warehouse_id": "ESCALE_BORDEAUX",
        "cargo": "Circuit Quais de Garonne",
        "priority": 1,
        "urban_center": [44.8456, -0.5736],
        "scatter_radius": 0.035,
        "points": [
            [44.8453, -0.5736],
            [44.8412, -0.5692],
            [44.8622, -0.5504],
        ],
    },
    {
        "axis": "Nice Côte d'Azur (Promenade des Anglais - Cimiez)",
        "warehouse_id": "ESCALE_NICE",
        "cargo": "Excursion VIP Riviera & Villa Ephrussi (44 pax)",
        "priority": 2,
        "urban_center": [43.6980, 7.2680],
        "scatter_radius": 0.035,
        "points": [
            [43.6947, 7.2543],
            [43.6960, 7.2656],
            [43.6952, 7.2653],
        ],
    },
    {
        "axis": "Lille & Strasbourg — Circuits Historiques",
        "warehouse_id": "ESCALE_LILLE",
        "cargo": "Visite Guidée Palais des Beaux-Arts (42 pax)",
        "priority": 2,
        "urban_center": [50.6330, 3.0635],
        "scatter_radius": 0.035,
        "points": [
            [50.6310, 3.0580],
            [50.6372, 3.0633],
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


def _scatter_urban_coordinate(
    center: list[float], radius_deg: float, rng: random.Random
) -> tuple[float, float]:
    """Répartit organiquement un véhicule en 2D dans le périmètre d'une métropole."""
    angle = rng.uniform(0.0, 2.0 * math.pi)
    distance = radius_deg * math.sqrt(rng.uniform(0.08, 1.0))
    d_lat = distance * math.sin(angle)
    d_lng = (distance * math.cos(angle)) / 0.68
    return (round(float(center[0]) + d_lat, 5), round(float(center[1]) + d_lng, 5))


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

        if "urban_center" in route:
            lat, lng = _scatter_urban_coordinate(
                route["urban_center"],
                float(route.get("scatter_radius", 0.05)),
                rng,
            )
            dest_pt = points[-1] if points else [lat, lng]
            vehicle_route_points = [[lat, lng], [float(dest_pt[0]), float(dest_pt[1])]]
        else:
            lat, lng = _interpolate_position(points, progress)
            vehicle_route_points = points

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
                "route_points": vehicle_route_points,
                "progress": progress,
            }
        )

    return vehicles
