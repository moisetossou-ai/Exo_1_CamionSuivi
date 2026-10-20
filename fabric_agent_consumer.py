from __future__ import annotations

"""fabric_agent_consumer.py

Consommateur Eventstream Fabric en temps réel.
Analyse les dérives télématiques et déclenche l'arbitrage agentique via Azure OpenAI.
"""

import asyncio
import json
import os
from typing import Any

from azure.eventhub.aio import EventHubConsumerClient
from dotenv import load_dotenv
from openai import AzureOpenAI

load_dotenv()

# Configuration Azure APIM / OpenAI
APIM_ENDPOINT = os.getenv("AZURE_APIM_ENDPOINT")
DEPLOYMENT_NAME = os.getenv("AZURE_OPENAI_DEPLOYMENT")
API_VERSION = os.getenv("AZURE_OPENAI_API_VERSION", "2024-08-01-preview")
SUBSCRIPTION_KEY = os.getenv("AZURE_APIM_SUBSCRIPTION_KEY")

# Configuration Fabric Eventstream Destination (lecture du endpoint de sortie)
CONNECTION_STR = os.getenv("FABRIC_CONSUMER_CONNECTION_STRING") or os.getenv(
    "FABRIC_EVENTSTREAM_CONNECTION_STRING"
)
EVENTHUB_NAME = os.getenv("FABRIC_CONSUMER_EVENTHUB_NAME") or os.getenv(
    "FABRIC_EVENTSTREAM_NAME"
)
CONSUMER_GROUP = os.getenv(
    "FABRIC_CONSUMER_GROUP", "cg_e36925bf-a8e3-4fc1-9689-b04e043703b1"
)


def get_openai_client() -> AzureOpenAI:
    return AzureOpenAI(
        azure_endpoint=APIM_ENDPOINT,
        api_key=SUBSCRIPTION_KEY,
        api_version=API_VERSION,
        default_headers={"Ocp-Apim-Subscription-Key": SUBSCRIPTION_KEY},
    )


def evaluate_and_arbitrate(event_data: dict[str, Any]) -> dict[str, Any]:
    """Règles métier & FinOps :

    - Retard <= 15 min : 0 € (Tolérance quai)
    - Retard 16 à 60 min : 80 € (Pénalité mineure, seuil <= 200 € -> Résolution autonome)
    - Retard > 60 min : 250 € (Pénalité majeure, seuil > 200 € -> Arbitrage HITL requis)
    """
    delay = event_data.get("delay_minutes", 0)
    truck_id = event_data.get("truck_id", "INCONNU")
    driver = event_data.get("driver_name", "Chauffeur")
    incident = event_data.get("incident_reason", "RAS")
    axis = event_data.get("axis", "Axe standard")
    warehouse = event_data.get("warehouse_id", "WH-GEN")
    warehouse_email = event_data.get("warehouse_email", "ops@hub.fr")
    delayed_eta = event_data.get("delayed_eta", "--:--")

    if delay <= 15:
        cost = 0
    elif delay <= 60:
        cost = 80
    else:
        cost = 250

    requires_hitl = cost > 200

    prompt = f"""Tu es un superviseur logistique IA connecté à Microsoft Fabric Real-Time Intelligence.
Voici un incident télématique reçu en streaming :
- Camion : {truck_id} ({driver})
- Axe : {axis}
- Motif : {incident}
- Retard constaté : +{delay} minutes (Nouvelle ETA : {delayed_eta})
- Entrepôt destinataire : {warehouse} ({warehouse_email})
- Coût financier estimé du décalage : {cost} € (Seuil critique HITL = 200 €)

Rédige une décision claire et structurée :
1. Diagnostic et impact immédiat.
2. Action prise (Replanification de quai, avertissement client).
3. Statut de gouvernance : {"🚨 ALERTE HITL REQUISE (Coût supérieur à 200 €)" if requires_hitl else "✅ VALIDATION AUTONOME (Coût sous contrôle)"}.
"""

    client = get_openai_client()
    response = client.chat.completions.create(
        model=DEPLOYMENT_NAME,
        messages=[
            {
                "role": "system",
                "content": "Tu es un agent d'arbitrage de transport autonome et concis.",
            },
            {"role": "user", "content": prompt},
        ],
        max_completion_tokens=800,
    )

    decision_text = response.choices[0].message.content
    return {
        "requires_human": requires_hitl,
        "cost": cost,
        "decision": decision_text,
    }


async def on_event(partition_context, event):
    raw_body = event.body_as_str(encoding="UTF-8")
    try:
        data = json.loads(raw_body)
    except (json.JSONDecodeError, TypeError):
        data = {"raw": raw_body}

    delay = data.get("delay_minutes", 0)
    truck_id = data.get("truck_id", "INCONNU")
    driver = data.get("driver_name", "Chauffeur")
    reason = data.get("incident_reason", "RAS")

    print("\n" + "=" * 75)
    print(f"📥 [FABRIC EVENTSTREAM REÇU] {truck_id} ({driver})")
    print(f"   Axe : {data.get('axis')} | Retard : +{delay} min | Incident : {reason}")
    print("=" * 75)

    if delay == 0:
        print("🟢 Trafic nominal (0 min). Aucune action requise, aucun jeton consommé.")
    else:
        print("🤖 Analyse agentique en cours (via APIM & Azure OpenAI)...")
        try:
            res = evaluate_and_arbitrate(data)
            if res["requires_human"]:
                print(
                    f"🚨 [GARDE-FOU FINANCIER DÉCLENCHÉ - HITL] Coût calculé : {res['cost']} € (> 200 €)"
                )
                print(f"👉 Décision Agent :\n{res['decision']}")
            else:
                print(
                    f"✅ [RÉSOLU EN AUTONOMIE] Coût calculé : {res['cost']} € (<= 200 €)"
                )
                print(f"👉 Décision Agent :\n{res['decision']}")
        except Exception as err:  # noqa: BLE001
            print(f"❌ Erreur lors de l'appel agentique : {err}")

    await partition_context.update_checkpoint(event)


async def main():
    if not CONNECTION_STR or not APIM_ENDPOINT:
        print("❌ ERREUR : Clés ou chaîne de connexion manquantes dans le .env")
        return

    print("🎧 Agent d'arbitrage autonome connecté à Microsoft Fabric Eventstream...")
    print(f"   Hub cible : {EVENTHUB_NAME}")
    print(f"   Consumer Group : {CONSUMER_GROUP}")
    print("   En attente des messages en streaming... (Ctrl+C pour quitter)\n")

    client = EventHubConsumerClient.from_connection_string(
        conn_str=CONNECTION_STR,
        consumer_group=CONSUMER_GROUP,
        eventhub_name=EVENTHUB_NAME,
    )

    async with client:
        await client.receive(on_event=on_event, starting_position="-1")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n🛑 Arrêt de l'agent consommateur.")
