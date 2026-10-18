from __future__ import annotations
"""stream_generator.py

Générateur de télématique en direct injectant dans Microsoft Fabric KQL.
Cadence bridée : 2 événements par minute (pause de 30s) avec incidents garantis (> 15 min).
"""

import os
import random
import time
from datetime import datetime, timezone
UTC = timezone.utc

from azure.core.exceptions import AzureError
from azure.kusto.data import KustoClient, KustoConnectionStringBuilder
from azure.kusto.data.exceptions import KustoError
from dotenv import load_dotenv

load_dotenv()

KQL_INGEST_URI = os.getenv("FABRIC_KQL_QUERY_URI")
KQL_DATABASE = os.getenv("FABRIC_KQL_DATABASE_NAME", "CamionSuivi_Eventhouse")

kcsb = KustoConnectionStringBuilder.with_interactive_login(KQL_INGEST_URI)
client = KustoClient(kcsb)

DRIVERS = [
    {
        "name": "Marc Dubois",
        "truck": "TRUCK-75",
        "axis": "A1 - Paris-Lille",
        "wh": "WH-LIL",
        "drive_min": 190,
    },
    {
        "name": "Sophie Martin",
        "truck": "TRUCK-13",
        "axis": "A7 - Lyon-Marseille",
        "wh": "WH-LYO",
        "drive_min": 245,
    },
    {
        "name": "Thomas Leroy",
        "truck": "TRUCK-59",
        "axis": "A25 - Dunkerque-Lille",
        "wh": "WH-LIL",
        "drive_min": 110,
    },
    {
        "name": "Yassine Benali",
        "truck": "TRUCK-33",
        "axis": "A10 - Tours-Bordeaux",
        "wh": "WH-BDX",
        "drive_min": 170,
    },
]

INCIDENTS = [
    "Ralentissement travaux",
    "Accident léger voie de droite",
    "Météo dégradée",
]

print("🛰️ Démarrage du générateur télématique bridé (2 pings/min avec incidents) vers Fabric...")

driver_index = 0

while True:
    # 1. Rotation équitable de la flotte
    d = DRIVERS[driver_index]
    driver_index = (driver_index + 1) % len(DRIVERS)

    # 2. Progression mesurée du temps de conduite
    d["drive_min"] += 1

    # 3. 100 % d'incidents déclencheurs (> 15 min) pour activer le nœud d'arbitrage LLM
    delay = random.randint(25, 55)
    incident = random.choice(INCIDENTS)
    speed = random.uniform(40.0, 65.0)
    now_utc = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 4. Ingestion unitaire dans la table Fabric KQL
    query = f"""
    .ingest inline into table TelemetrieChauffeursStream <|
    {now_utc},{d['truck']},{d['name']},{speed:.1f},{d['drive_min']},{delay},{d['axis']},{d['wh']},{incident}
    """
    try:
        client.execute(KQL_DATABASE, query)
        print(
            f"[{datetime.now().strftime('%H:%M:%S')}] Ping émis : {d['truck']} ({d['name']}) "
            f"| Conduite : {d['drive_min']} min | ⚠️ Retard +{delay} min ({incident})"
        )
    except (KustoError, AzureError) as e:
        print(f"⚠️ Erreur d'ingestion KQL / Azure : {e}")
    except Exception as e:  # noqa: BLE001
        print(f"⚠️ Erreur inattendue d'ingestion : {e}")

    # 5. Pause exacte de 30 secondes = 2 événements par minute maximum
    time.sleep(30)

