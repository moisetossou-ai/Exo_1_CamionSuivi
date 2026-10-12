import json
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from langchain_core.messages import SystemMessage, HumanMessage

from agent_core import dispatch_agent, SYSTEM_PROMPT

app = FastAPI(title="Dispatch Agent Transport Gateway")

# CORS ouvert pour autoriser l'appel depuis le fichier HTML local
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

class TelematicsInput(BaseModel):
    trip_id: str
    truck_id: str
    driver_name: str
    warehouse_id: str
    warehouse_email: str
    axis: str
    delay_minutes: int
    incident_reason: str
    initial_eta: str
    delayed_eta: str

@app.post("/api/telematics-event")
async def process_event(event: TelematicsInput):
    prompt_content = f"""
    ALERTE TÉLÉMATIQUE EN DIRECT :
    - Camion : {event.truck_id} (Chauffeur : {event.driver_name})
    - Position : {event.axis}
    - Tournée : {event.trip_id}
    - Destination : {event.warehouse_id} (Contact : {event.warehouse_email})
    - Retard estimé : +{event.delay_minutes} minutes ({event.incident_reason})
    - Arrivée initiale : {event.initial_eta} -> Nouvel ETA estimé : {event.delayed_eta}

    Applique les règles de gestion des créneaux et les plafonds financiers.
    """

    state = {
        "messages": [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=prompt_content)
        ]
    }

    logs = []
    requires_human = False
    final_output = ""

    # Streaming des étapes du graphe LangGraph
    for step in dispatch_agent.stream(state, stream_mode="values"):
        latest = step["messages"][-1]
        
        # Le LLM décide d'appeler un outil
        if latest.type == "ai" and hasattr(latest, "tool_calls") and latest.tool_calls:
            for call in latest.tool_calls:
                logs.append({
                    "step": "reasoning",
                    "action": f"Appel outil : {call['name']}",
                    "args": call["args"]
                })
        # L'outil s'est exécuté et renvoie son résultat
        elif latest.type == "tool":
            payload = json.loads(latest.content) if isinstance(latest.content, str) else latest.content
            logs.append({
                "step": "tool_execution",
                "result": payload
            })
            if isinstance(payload, dict) and payload.get("penalty_cost", 0) > 200:
                requires_human = True
        # Conclusion textuelle de l'agent
        elif latest.type == "ai" and latest.content:
            final_output = latest.content

    return {
        "status": "arbitrage_required" if requires_human else "auto_resolved",
        "requires_human": requires_human,
        "logs": logs,
        "agent_decision": final_output
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)