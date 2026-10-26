// js/state.js

export const state = {
  // Données métiers
  FLEET_MAP: {},
  usageHistory: [],
  pendingArbitrations: [],
  resolvedHistory: [],
  adminAuthorizedUsers: [],
  
  // Compteurs
  stats: { total: 0, auto: 0 },
  tokenStats: { prompt: 0, completion: 0, total: 0, model: "gpt-5-mini" },

  // Métriques de débit temps réel (Eventstream / WebSocket)
  streamMetrics: {
    eventTimestamps: [], // Tampon des horodatages (ms) sur fenêtre glissante de 60s
    eventsPerMinute: 0,
    maxGaugeRate: 120    // Échelle haute de référence pour la jauge (120 trames/min)
  },
  
  // Utilisateur et Auth
  userRoles: [],
  currentUser: null,
  msalInstance: null,
  
  // Cartographie (références des objets Leaflet)
  maps: { main: null, fullscreen: null, hitl: null },
  markers: {},
  fsMarkers: {},
  hitlMarkers: {},
  
  // WebSocket et application
  ws: null,
  isPaused: false,
  
  // Paramètres de tri persistants
  sortParams: {
    hitl: { col: 'date', desc: true },
    history: { col: 'date', desc: true },
    usage: { col: 'date', desc: true },
    fleet: { col: 'id', desc: false }
  },

  // Constantes de référence
  AXES: [
    "A1 - Paris-Lille", 
    "A7 - Lyon-Marseille", 
    "A10 - Tours-Bordeaux", 
    "A6 - Paris-Lyon", 
    "A4 - Paris-Strasbourg", 
    "A13 - Paris-Rouen"
  ],
  CORRIDOR_CENTERS: { 
    "A1 - Paris-Lille": [49.80, 2.70], 
    "A7 - Lyon-Marseille": [44.55, 4.80], 
    "A10 - Tours-Bordeaux": [46.10, 0.15], 
    "A6 - Paris-Lyon": [47.10, 4.30], 
    "A4 - Paris-Strasbourg": [48.95, 4.80], 
    "A13 - Paris-Rouen": [49.20, 1.40] 
  },

  // ---------------------------------------------------------------------------
  // Fonctions de calcul pour le débit glissant (Throughput)
  // ---------------------------------------------------------------------------
  recordStreamEvent(epochMs = Date.now()) {
    this.streamMetrics.eventTimestamps.push(epochMs);
    return this.purgeStaleStreamEvents();
  },

  purgeStaleStreamEvents() {
    const now = Date.now();
    const cutoff = now - 60000;
    while (
      this.streamMetrics.eventTimestamps.length > 0 &&
      this.streamMetrics.eventTimestamps[0] < cutoff
    ) {
      this.streamMetrics.eventTimestamps.shift();
    }

    const count = this.streamMetrics.eventTimestamps.length;
    if (count <= 1) {
      this.streamMetrics.eventsPerMinute = count;
    } else {
      // Calcul du débit instantané extrapolant l'intervalle réel entre les trames
      const first = this.streamMetrics.eventTimestamps[0];
      const spanSeconds = Math.max(1, (now - first) / 1000);
      this.streamMetrics.eventsPerMinute = Math.round((count / spanSeconds) * 60);
    }

    return this.streamMetrics.eventsPerMinute;
  },

  // ---------------------------------------------------------------------------
  // Gouvernance Mémoire Client (Protection fuite RAM sur sessions longues)
  // ---------------------------------------------------------------------------
  pushWithLimit(targetArray, item, maxItems = 500) {
    if (!Array.isArray(targetArray)) return;
    targetArray.unshift(item);
    if (targetArray.length > maxItems) {
      targetArray.pop();
    }
  }
};