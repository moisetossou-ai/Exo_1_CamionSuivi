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
  }
};