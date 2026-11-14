from __future__ import annotations

import json
import os
import random
import threading
import time
from datetime import datetime

from azure.eventhub import EventData, EventHubProducerClient
from dotenv import load_dotenv

load_dotenv(override=True)

EVENTSTREAM_CONNECTION_STRING = os.getenv(
    "FABRIC_EVENTSTREAM_CONNECTION_STRING"
) or os.getenv("FABRIC_CONSUMER_CONNECTION_STRING")
EVENTSTREAM_NAME = os.getenv("FABRIC_EVENTSTREAM_NAME") or os.getenv(
    "FABRIC_CONSUMER_EVENTHUB_NAME"
)

# Paramètres FinOps & cadence réaliste pour 30 camions (surchargeables via variables d'environnement)
SIMULATOR_INTERVAL_SECONDS = max(5, int(os.getenv("SIMULATOR_INTERVAL_SECONDS", "30")))
INCIDENT_RATE = min(1.0, max(0.0, float(os.getenv("INCIDENT_RATE", "0.04"))))

CORRIDOR_COORDS = {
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
}

# Flotte de 30 camions - 100% conforme RGPD (Matricule tokenisé au lieu du nom en clair)
FLEET = [
    {
        "truck_id": "TRUCK-01",
        "driver_token": "DRV-901",
        "axis": "A1 - Paris-Lille",
        "warehouse_id": "WH-LIL",
        "priority": 3,
        "cargo": "Vaccins & Produits Frais (Frigo)",
        "progress": 0.15,
    },
    {
        "truck_id": "TRUCK-02",
        "driver_token": "DRV-902",
        "axis": "A7 - Lyon-Marseille",
        "warehouse_id": "WH-MRS",
        "priority": 1,
        "cargo": "Marchandise Générale (Palette)",
        "progress": 0.40,
    },
    {
        "truck_id": "TRUCK-03",
        "driver_token": "DRV-903",
        "axis": "A10 - Tours-Bordeaux",
        "warehouse_id": "WH-BDX",
        "priority": 2,
        "cargo": "Pièces Aéronautiques (JIT)",
        "progress": 0.60,
    },
    {
        "truck_id": "TRUCK-04",
        "driver_token": "DRV-904",
        "axis": "A25 - Dunkerque-Lille",
        "warehouse_id": "WH-LIL",
        "priority": 1,
        "cargo": "Textile & Électroménager",
        "progress": 0.25,
    },
    {
        "truck_id": "TRUCK-05",
        "driver_token": "DRV-905",
        "axis": "A4 - Paris-Strasbourg",
        "warehouse_id": "WH-STR",
        "priority": 2,
        "cargo": "Composants Automobiles",
        "progress": 0.50,
    },
    {
        "truck_id": "TRUCK-06",
        "driver_token": "DRV-906",
        "axis": "A6 - Paris-Lyon",
        "warehouse_id": "WH-LYO",
        "priority": 3,
        "cargo": "Produits Chimiques Réglementés",
        "progress": 0.35,
    },
    {
        "truck_id": "TRUCK-07",
        "driver_token": "DRV-907",
        "axis": "A13 - Paris-Rouen",
        "warehouse_id": "WH-ROU",
        "priority": 1,
        "cargo": "Papeterie & Emballage",
        "progress": 0.70,
    },
    {
        "truck_id": "TRUCK-08",
        "driver_token": "DRV-908",
        "axis": "A71 - Orléans-Clermont",
        "warehouse_id": "WH-CLE",
        "priority": 2,
        "cargo": "Pneus & Pièces Usine",
        "progress": 0.10,
    },
    {
        "truck_id": "TRUCK-09",
        "driver_token": "DRV-909",
        "axis": "A62 - Bordeaux-Toulouse",
        "warehouse_id": "WH-TLS",
        "priority": 3,
        "cargo": "Composants Spatial & Défense",
        "progress": 0.45,
    },
    {
        "truck_id": "TRUCK-10",
        "driver_token": "DRV-910",
        "axis": "A31 - Metz-Nancy",
        "warehouse_id": "WH-MET",
        "priority": 1,
        "cargo": "Matériaux de Construction",
        "progress": 0.80,
    },
    {
        "truck_id": "TRUCK-11",
        "driver_token": "DRV-911",
        "axis": "A11 - Paris-Nantes",
        "warehouse_id": "WH-NTE",
        "priority": 2,
        "cargo": "Agroalimentaire Sec",
        "progress": 0.30,
    },
    {
        "truck_id": "TRUCK-12",
        "driver_token": "DRV-912",
        "axis": "A9 - Montpellier-Perpignan",
        "warehouse_id": "WH-MPL",
        "priority": 3,
        "cargo": "Fruits & Légumes Primeurs",
        "progress": 0.55,
    },
    {
        "truck_id": "TRUCK-13",
        "driver_token": "DRV-913",
        "axis": "A8 - Aix-Nice",
        "warehouse_id": "WH-NCE",
        "priority": 1,
        "cargo": "Boissons & Conserves",
        "progress": 0.65,
    },
    {
        "truck_id": "TRUCK-14",
        "driver_token": "DRV-914",
        "axis": "A20 - Vierzon-Limoges",
        "warehouse_id": "WH-LMG",
        "priority": 2,
        "cargo": "Céramique Industrielle",
        "progress": 0.20,
    },
    {
        "truck_id": "TRUCK-15",
        "driver_token": "DRV-915",
        "axis": "A28 - Rouen-Le Mans",
        "warehouse_id": "WH-LMS",
        "priority": 1,
        "cargo": "Mobilier & Décoration",
        "progress": 0.75,
    },
    {
        "truck_id": "TRUCK-16",
        "driver_token": "DRV-916",
        "axis": "A36 - Beaune-Mulhouse",
        "warehouse_id": "WH-MLH",
        "priority": 3,
        "cargo": "Sérums & Équipements Médicaux",
        "progress": 0.40,
    },
    {
        "truck_id": "TRUCK-17",
        "driver_token": "DRV-917",
        "axis": "A89 - Lyon-Bordeaux",
        "warehouse_id": "WH-BDX",
        "priority": 1,
        "cargo": "Bouteilles & Verre",
        "progress": 0.85,
    },
    {
        "truck_id": "TRUCK-18",
        "driver_token": "DRV-918",
        "axis": "A84 - Caen-Rennes",
        "warehouse_id": "WH-RNS",
        "priority": 2,
        "cargo": "Produits Laitiers Frais",
        "progress": 0.15,
    },
    {
        "truck_id": "TRUCK-19",
        "driver_token": "DRV-919",
        "axis": "A43 - Lyon-Chambéry",
        "warehouse_id": "WH-CHM",
        "priority": 1,
        "cargo": "Équipements de Sport",
        "progress": 0.50,
    },
    {
        "truck_id": "TRUCK-20",
        "driver_token": "DRV-920",
        "axis": "A64 - Bayonne-Pau",
        "warehouse_id": "WH-PAU",
        "priority": 3,
        "cargo": "Turbines & Moteurs Hélico",
        "progress": 0.30,
    },
    {
        "truck_id": "TRUCK-21",
        "driver_token": "DRV-921",
        "axis": "A1 - Senlis-Arras",
        "warehouse_id": "WH-LIL",
        "priority": 2,
        "cargo": "Grande Distribution J+1",
        "progress": 0.60,
    },
    {
        "truck_id": "TRUCK-22",
        "driver_token": "DRV-922",
        "axis": "A6 - Chalon-Mâcon",
        "warehouse_id": "WH-LYO",
        "priority": 1,
        "cargo": "Vins & Spiritueux",
        "progress": 0.70,
    },
    {
        "truck_id": "TRUCK-23",
        "driver_token": "DRV-923",
        "axis": "A10 - Blois-Poitiers",
        "warehouse_id": "WH-BDX",
        "priority": 2,
        "cargo": "Matériel Électronique",
        "progress": 0.25,
    },
    {
        "truck_id": "TRUCK-24",
        "driver_token": "DRV-924",
        "axis": "A7 - Valence-Avignon",
        "warehouse_id": "WH-MRS",
        "priority": 3,
        "cargo": "Organes & Greffons Médicaux",
        "progress": 0.45,
    },
    {
        "truck_id": "TRUCK-25",
        "driver_token": "DRV-925",
        "axis": "A26 - Reims-Calais",
        "warehouse_id": "WH-LIL",
        "priority": 1,
        "cargo": "Bazar & Colis E-commerce",
        "progress": 0.90,
    },
    {
        "truck_id": "TRUCK-26",
        "driver_token": "DRV-926",
        "axis": "A4 - Reims-Metz",
        "warehouse_id": "WH-STR",
        "priority": 2,
        "cargo": "Quincaillerie Industrielle",
        "progress": 0.35,
    },
    {
        "truck_id": "TRUCK-27",
        "driver_token": "DRV-927",
        "axis": "A29 - Amiens-Le Havre",
        "warehouse_id": "WH-HAV",
        "priority": 3,
        "cargo": "Conteneur Sous Douane Express",
        "progress": 0.50,
    },
    {
        "truck_id": "TRUCK-28",
        "driver_token": "DRV-928",
        "axis": "A75 - Clermont-Béziers",
        "warehouse_id": "WH-MPL",
        "priority": 1,
        "cargo": "Alimentation Animale",
        "progress": 0.10,
    },
    {
        "truck_id": "TRUCK-29",
        "driver_token": "DRV-929",
        "axis": "A61 - Toulouse-Narbonne",
        "warehouse_id": "WH-TLS",
        "priority": 2,
        "cargo": "Pièces Usinées Aéro",
        "progress": 0.65,
    },
    {
        "truck_id": "TRUCK-30",
        "driver_token": "DRV-930",
        "axis": "A81 - Le Mans-Laval",
        "warehouse_id": "WH-RNS",
        "priority": 3,
        "cargo": "Produits Surgelés (-20°C)",
        "progress": 0.40,
    },
]

# Scénarios nominaux (résolus à 0 token par le filtrage déterministe Edge FinOps)
NOMINAL_SCENARIOS = [
    {
        "incident": "RAS",
        "delay": 0,
        "voice": "Trafic fluide sur l'axe autoroutier, vitesse de croisière nominale.",
        "note": "Réception quai prête à l'heure prévue.",
    },
    {
        "incident": "RAS",
        "delay": 0,
        "voice": "Progression normale, aucun ralentissement constaté.",
        "note": "RAS.",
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
]

# Scénarios d'aléas pondérés :
# - 75 % d'aléas courants (résolus automatiquement par l'agent IA / moteur SLA)
# - 25 % d'avaries majeures (susceptibles de déclencher une escalade HITL)
INCIDENT_SCENARIOS = [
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
]

stop_event = threading.Event()


def wait_for_enter():
    input()
    stop_event.set()


def calculate_dynamic_gps(truck: dict) -> tuple[float, float]:
    axis = truck["axis"]
    corridor = CORRIDOR_COORDS.get(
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
    print("🔒 SIMULATEUR CONFORME RGPD & AI ACT (DONNÉES PSEUDONYMISÉES)")
    print("   • Zéro nom en clair dans le streaming : utilisation de DriverToken")
    print(
        f"   • Cadence FinOps : 1 trame / {SIMULATOR_INTERVAL_SECONDS}s | Taux incidents : {int(INCIDENT_RATE * 100)}%"
    )
    print("==========================================================================")

    # Gestion du mode Headless pour le cloud (évite le plantage dû à input() dans Container Apps)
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

    with producer:
        while not stop_event.is_set():
            is_incident = random.random() < INCIDENT_RATE
            if is_incident:
                weights = [s["weight"] for s in INCIDENT_SCENARIOS]
                scenario = random.choices(INCIDENT_SCENARIOS, weights=weights, k=1)[0]
                if scenario["allow_p3"]:
                    truck = random.choice(FLEET)
                else:
                    standard_trucks = [t for t in FLEET if t["priority"] in (1, 2)]
                    truck = random.choice(standard_trucks or FLEET)
            else:
                # Les 30 camions progressent normalement sur la carte (0 token côté Edge FinOps)
                truck = random.choice(FLEET)
                scenario = random.choice(NOMINAL_SCENARIOS)

            delay = scenario["delay"]
            now = datetime.now()
            lat, lng = calculate_dynamic_gps(truck)
            delayed_eta = format_delayed_eta(18, 0, delay)

            payload = {
                "TruckId": truck["truck_id"],
                "DriverToken": truck["driver_token"],
                "CurrentAxis": truck["axis"],
                "WarehouseId": truck["warehouse_id"],
                "Priority": truck["priority"],
                "CargoType": truck["cargo"],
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
                f"[{now.strftime('%H:%M:%S')}] 📡 {flow_tag} | {truck['truck_id']} (Token: {truck['driver_token']}) | {priority_label}"
            )
            print(
                f"   📍 GPS : ({lat}, {lng}) -> Avancement : {payload['ProgressPct']}%"
            )
            print(
                f"   📦 Fret : {truck['cargo']} | Retard : +{delay} min (ETA: {delayed_eta})"
            )

            for _ in range(SIMULATOR_INTERVAL_SECONDS):
                if stop_event.is_set():
                    break
                time.sleep(1)

    print("\n🛑 Simulateur arrêté proprement.")


if __name__ == "__main__":
    main()