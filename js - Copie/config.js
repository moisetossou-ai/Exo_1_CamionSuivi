// Constantes et référentiels statiques de l'application
export const MAP_TILES = {
  light: 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}',
  dark: 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}',
  street: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}'
};

export const AXES = [
  "A1 - Paris-Lille", "A7 - Lyon-Marseille", "A10 - Tours-Bordeaux", 
  "A6 - Paris-Lyon", "A4 - Paris-Strasbourg", "A13 - Paris-Rouen"
];

export const CORRIDOR_CENTERS = { 
  "A1 - Paris-Lille": [49.80, 2.70], 
  "A7 - Lyon-Marseille": [44.55, 4.80], 
  "A10 - Tours-Bordeaux": [46.10, 0.15], 
  "A6 - Paris-Lyon": [47.10, 4.30], 
  "A4 - Paris-Strasbourg": [48.95, 4.80], 
  "A13 - Paris-Rouen": [49.20, 1.40] 
};

export const AZURE_CONFIG = {
  clientId: "11a42419-6bd0-4c38-94de-babffa256981",
  tenantId: "0ae64439-b7eb-4d9b-97bd-fa2e2ae661a5"
};