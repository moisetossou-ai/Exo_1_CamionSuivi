from __future__ import annotations

import json
import os
import random
import time
from datetime import datetime, timedelta

from azure.eventhub import EventData, EventHubProducerClient
from dotenv import load_dotenv

load_dotenv()

EVENT_HUB_CONNECTION_STR = os.getenv("FABRIC_EVENTSTREAM_CONNECTION_STRING")
EVENT_HUB_NAME = os.getenv("FABRIC_EVENTSTREAM_NAME")

FLEET = [
    {"id": "TRUCK-75", "driver": "Marc Dubois", "axis": "A1 - Paris-Lille"},
    {"id": "TRUCK-13", "driver": "Sophie Martin", "axis": "A7 - Lyon-Marseille"},
    {"id": "TRUCK-33", "driver": "Yassine Benali", "axis": "A10 - Tours-Bordeaux"},
    {"id": "TRUCK-59", "driver": "Thomas Leroy", "axis": "A25 - Dunkerque-Lille"},
]

WAREHOUSES = [
    {
        "name": "Carrefour Entrepôt Lille",
        "id": "WH-LIL",
        "email": "quai@carrefour-lille.fr",
    },
    {
        "name": "Plateforme Amazon Corbas",
        "id": "WH-LYO",
        "email": "dock-ops@amazon-corbas.com",
    },
    {"name": "Hub Cdiscount Cestas", "id": "WH-BDX", "email": "reception@cdiscount.fr"},
]

INCIDENTS = [
    {
        "type": "Bouchon accidentel",
        "delay": 25,
        "reason": "Ralentissement 15 km suite collision mineure",
    },
    {
        "type": "Chantier autoroutier",
        "delay": 35,
        "reason": "Circulation sur une seule voie",
    },
    {
        "type": "Panne mécanique / Pneu",
        "delay": 110,
        "reason": "Remplacement de roue d'urgence sur bande d'arrêt",
    },
]


def generate_telematics_payload():
    truck = random.choice(FLEET)
    warehouse = random.choice(WAREHOUSES)
    incident = random.choice(INCIDENTS)

    now = datetime.now()
    initial_eta = now + timedelta(minutes=45)
    delayed_eta = initial_eta + timedelta(minutes=incident["delay"])

    return {
        "event_id": f"EVT-{random.randint(10000, 99999)}",
        "timestamp": now.isoformat(),
        "trip_id": f"TRIP-{random.randint(1000, 9999)}",
        "truck_id": truck["id"],
        "driver_name": truck["driver"],
        "axis": truck["axis"],
        "warehouse_id": warehouse["id"],
        "warehouse_email": warehouse["email"],
        "delay_minutes": incident["delay"],
        "incident_reason": incident["reason"],
        "initial_eta": initial_eta.strftime("%H:%M"),
        "delayed_eta": delayed_eta.strftime("%H:%M"),
    }


def main():
    if not EVENT_HUB_CONNECTION_STR:
        print("Erreur : FABRIC_EVENTSTREAM_CONNECTION_STRING non définie dans le .env")
        return

    producer = EventHubProducerClient.from_connection_string(
        conn_str=EVENT_HUB_CONNECTION_STR, eventhub_name=EVENT_HUB_NAME
    )
    print("Démarrage du producteur télématique vers Microsoft Fabric Eventstream…")

    try:
        with producer:
            while True:
                payload = generate_telematics_payload()
                event_data = EventData(json.dumps(payload))

                batch = producer.create_batch()
                batch.add(event_data)
                producer.send_batch(batch)

                print(
                    f"[FABRIC HUB INGESTION] Événement envoyé pour {payload['truck_id']} (+{payload['delay_minutes']}m)"
                )
                time.sleep(15)
    except KeyboardInterrupt:
        print("\nArrêt du simulateur.")


if __name__ == "__main__":
    main()
