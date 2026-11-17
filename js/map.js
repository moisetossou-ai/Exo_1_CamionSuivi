// js/map.js
import { state } from './state.js';
import { formatDisplayDateTime } from './utils.js';

const MAP_TILES = {
  light: 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}',
  dark: 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}',
  street: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}'
};

let currentMapStyle = 'light';
let currentDashLayer = null;
let currentFsLayer = null;
let currentHitlLayer = null;

// --- VARIABLES DE SUIVI DES VÉHICULES SÉLECTIONNÉS ---
let activeDashTruckId = null;
let activeFullscreenTruckId = null;
let activeHitlTruckId = null;

function getActiveVehicleIcon() {
  return (state.domainProfile && state.domainProfile.vehicle_icon) || 'fa-truck';
}

function getActiveCargoLabel() {
  return (state.domainProfile && state.domainProfile.cargo_label) || 'Fret';
}

export function clearAllMapLayers() {
  if (state.maps.main) {
    Object.values(state.markers || {}).forEach((m) => state.maps.main.removeLayer(m));
  }
  if (state.maps.fullscreen) {
    Object.values(state.fsMarkers || {}).forEach((m) => state.maps.fullscreen.removeLayer(m));
  }
  if (state.maps.hitl) {
    Object.values(state.hitlMarkers || {}).forEach((m) => state.maps.hitl.removeLayer(m));
  }
  state.markers = {};
  state.fsMarkers = {};
  state.hitlMarkers = {};
  activeDashTruckId = null;
  activeFullscreenTruckId = null;
  activeHitlTruckId = null;
}

export function fitMapToActiveDomain() {
  const domainKey = String((state.domainProfile && state.domainProfile.domain_key) || 'FRET').toUpperCase();
  const activeVehicles = Object.values(state.FLEET_MAP || {}).filter(
    (t) => t.status !== 'maintenance' && Number.isFinite(Number(t.lat)) && Number.isFinite(Number(t.lng))
  );

  if (state.maps.main) {
    if (activeVehicles.length > 0) {
      const bounds = L.latLngBounds(activeVehicles.map((t) => [Number(t.lat), Number(t.lng)]));
      state.maps.main.fitBounds(bounds.pad(0.18), { maxZoom: domainKey === 'TAXITOUR' ? 12 : 11 });
    } else if (domainKey === 'TAXITOUR') {
      state.maps.main.flyTo([48.875, 2.35], 11, { duration: 1.0 });
    } else if (domainKey === 'CARVISITE') {
      state.maps.main.flyTo([46.6033, 2.80], 6, { duration: 1.0 });
    } else {
      state.maps.main.flyTo([46.6033, 2.20], 6, { duration: 1.0 });
    }
  }
}

export function setHighlightDashTruck(truckId) {
  const oldId = activeDashTruckId;
  activeDashTruckId = truckId;
  
  if (oldId && state.FLEET_MAP[oldId]) {
    if (state.markers[oldId]) state.maps.main.removeLayer(state.markers[oldId]);
    delete state.markers[oldId];
    updateTruckMarker(state.FLEET_MAP[oldId]);
  }
  if (truckId && state.FLEET_MAP[truckId]) {
    if (state.markers[truckId]) state.maps.main.removeLayer(state.markers[truckId]);
    delete state.markers[truckId];
    updateTruckMarker(state.FLEET_MAP[truckId]);
  }
}

export function setHighlightFullscreenTruck(truckId) {
  const oldId = activeFullscreenTruckId;
  activeFullscreenTruckId = truckId;

  if (oldId && state.FLEET_MAP[oldId]) {
    if (state.fsMarkers[oldId]) state.maps.fullscreen.removeLayer(state.fsMarkers[oldId]);
    delete state.fsMarkers[oldId];
    updateFullscreenTruckMarker(state.FLEET_MAP[oldId]);
  }
  if (truckId && state.FLEET_MAP[truckId]) {
    if (state.fsMarkers[truckId]) state.maps.fullscreen.removeLayer(state.fsMarkers[truckId]);
    delete state.fsMarkers[truckId];
    updateFullscreenTruckMarker(state.FLEET_MAP[truckId]);
  }
}

export function setHighlightHitlTruck(truckId) {
  const oldId = activeHitlTruckId;
  activeHitlTruckId = truckId;

  const oldTruck = state.pendingArbitrations.find(t => (t.truck_id || t.id) === oldId);
  const newTruck = state.pendingArbitrations.find(t => (t.truck_id || t.id) === truckId);

  if (oldId && oldTruck) {
    if (state.hitlMarkers[oldId]) state.maps.hitl.removeLayer(state.hitlMarkers[oldId]);
    delete state.hitlMarkers[oldId];
    updateHitlTruckMarker(oldTruck);
  }
  if (truckId && newTruck) {
    if (state.hitlMarkers[truckId]) state.maps.hitl.removeLayer(state.hitlMarkers[truckId]);
    delete state.hitlMarkers[truckId];
    updateHitlTruckMarker(newTruck);
  }
}

export function initMap() {
  if (!document.getElementById('fleet-map')) return;
  state.maps.main = L.map('fleet-map', { zoomControl: false, attributionControl: false }).setView([46.6033, 2.20], 6);
  currentDashLayer = L.tileLayer(MAP_TILES[currentMapStyle], { maxZoom: 18 }).addTo(state.maps.main);
}

export function initFullscreenMap() {
  if (!document.getElementById('fullscreen-fleet-map')) return;
  state.maps.fullscreen = L.map('fullscreen-fleet-map', { zoomControl: true, attributionControl: false }).setView([46.6033, 2.20], 6);
  currentFsLayer = L.tileLayer(MAP_TILES[currentMapStyle], { maxZoom: 18 }).addTo(state.maps.fullscreen);
  
  Object.values(state.FLEET_MAP).forEach(t => {
    if (t.status !== "maintenance") updateFullscreenTruckMarker(t);
  });
  setTimeout(() => state.maps.fullscreen.invalidateSize(), 150);
}

export function initHitlMap() {
  if (!document.getElementById('hitl-fleet-map')) return;
  state.maps.hitl = L.map('hitl-fleet-map', { zoomControl: true, attributionControl: false }).setView([46.6033, 2.20], 6);
  currentHitlLayer = L.tileLayer(MAP_TILES[currentMapStyle], { maxZoom: 18 }).addTo(state.maps.hitl);
  
  state.pendingArbitrations.forEach(t => updateHitlTruckMarker(t));
  setTimeout(() => state.maps.hitl.invalidateSize(), 150);
}

export function changeMapStyle(styleKey) {
  currentMapStyle = styleKey;
  if (state.maps.main && currentDashLayer) {
    state.maps.main.removeLayer(currentDashLayer);
    currentDashLayer = L.tileLayer(MAP_TILES[styleKey], { maxZoom: 18 }).addTo(state.maps.main);
  }
  if (state.maps.fullscreen && currentFsLayer) {
    state.maps.fullscreen.removeLayer(currentFsLayer);
    currentFsLayer = L.tileLayer(MAP_TILES[styleKey], { maxZoom: 18 }).addTo(state.maps.fullscreen);
  }
  if (state.maps.hitl && currentHitlLayer) {
    state.maps.hitl.removeLayer(currentHitlLayer);
    currentHitlLayer = L.tileLayer(MAP_TILES[styleKey], { maxZoom: 18 }).addTo(state.maps.hitl);
  }
}

export function resetDashMapView() {
  setHighlightDashTruck(null);
  fitMapToActiveDomain();
}

export function resetFullscreenMapView() {
  if (state.maps.fullscreen) state.maps.fullscreen.flyTo([46.6033, 2.20], 6);
  setHighlightFullscreenTruck(null);
  closeFullscreenCard();
}

export function resetHitlMapView() {
  if (state.maps.hitl) state.maps.hitl.flyTo([46.6033, 2.20], 6, { duration: 1.2 });
}

export function focusTruckOnMap(truckId) {
  const t = state.FLEET_MAP[truckId];
  if (t && state.maps.main) {
    const domainKey = String((state.domainProfile && state.domainProfile.domain_key) || 'FRET').toUpperCase();
    const targetZoom = domainKey === 'CARVISITE' ? 13 : (domainKey === 'TAXITOUR' ? 12 : 9);
    state.maps.main.flyTo([t.lat, t.lng], targetZoom, { duration: 1.2 });
    setHighlightDashTruck(truckId);
    document.dispatchEvent(new CustomEvent('truckFocused', { detail: t }));
  }
}

export function focusTruckOnHitlMap(truckId) {
  if (!state.maps.hitl) initHitlMap();
  const t = state.pendingArbitrations.find(p => (p.truck_id || p.id) === truckId) || state.FLEET_MAP[truckId];
  if (t && state.maps.hitl) {
    const lat = Number(t.lat || t.latitude || (state.FLEET_MAP[truckId] && state.FLEET_MAP[truckId].lat) || 48.8584);
    const lng = Number(t.lng || t.longitude || (state.FLEET_MAP[truckId] && state.FLEET_MAP[truckId].lng) || 2.2945);
    const domainKey = String((state.domainProfile && state.domainProfile.domain_key) || 'FRET').toUpperCase();
    const targetZoom = domainKey === 'CARVISITE' ? 13 : (domainKey === 'TAXITOUR' ? 12 : 10);
    state.maps.hitl.flyTo([lat, lng], targetZoom, { duration: 1.2 });
    setHighlightHitlTruck(truckId);
    showHitlTruckCard(t);
  }
}

export function updateTruckMarker(t) {
  if (!state.maps.main) return;
  const lat = !isNaN(Number(t.lat)) && Number(t.lat) !== 0 ? Number(t.lat) : 48.8584;
  const lng = !isNaN(Number(t.lng)) && Number(t.lng) !== 0 ? Number(t.lng) : 2.2945;
  t.lat = lat; t.lng = lng;

  const isCritical = t.status === "critical";
  let color = t.priority === 3 ? "#4338ca" : (t.priority === 2 ? "#d97706" : "#059669");
  if (isCritical) color = "#ea580c";

  const vehicleIcon = getActiveVehicleIcon();
  const cargoLabel = getActiveCargoLabel();
  const isSelected = t.id === activeDashTruckId;

  const iconHtml = isSelected 
    ? `<div class="flex items-center justify-center bg-cyan-600 text-white rounded-full border-[3px] border-white shadow-[0_0_15px_rgba(8,145,178,0.6)] animate-pulse" style="width: 34px; height: 34px;"><i class="fa-solid ${vehicleIcon} text-xs"></i></div>`
    : `<div class="flex items-center justify-center text-white rounded-full border-2 border-white shadow-md" style="width:24px;height:24px;background-color:${color};"><i class="fa-solid ${vehicleIcon} text-[10px]"></i></div>`;

  const customIcon = L.divIcon({
    className: isSelected ? 'pin-active' : 'pin',
    html: iconHtml,
    iconSize: isSelected ? [34, 34] : [24, 24],
    iconAnchor: isSelected ? [17, 17] : [12, 12]
  });
  const tooltipText = `<div class="text-xs"><b class="text-cyan-700">${t.id}</b> <span class="text-[10px] text-slate-500 font-mono">(${t.license_plate || "XX-000-XX"})</span><br/>${cargoLabel}: ${t.cargo}<br/>Retard: +${t.delay}m</div>`;

  if (state.markers[t.id]) { 
    state.markers[t.id].setLatLng([t.lat, t.lng]); 
    state.markers[t.id].setIcon(customIcon);
    state.markers[t.id].setTooltipContent(tooltipText);
    if (isSelected) state.markers[t.id].setZIndexOffset(1000);
    else state.markers[t.id].setZIndexOffset(0);
  } else { 
    state.markers[t.id] = L.marker([t.lat, t.lng], { icon: customIcon }).bindTooltip(tooltipText, { direction: 'top', offset: [0, -10] }).addTo(state.maps.main); 
    if (isSelected) state.markers[t.id].setZIndexOffset(1000);
  }
}

export function updateFullscreenTruckMarker(t) {
  if (!state.maps.fullscreen) return;
  const lat = !isNaN(Number(t.lat)) && Number(t.lat) !== 0 ? Number(t.lat) : 48.8584;
  const lng = !isNaN(Number(t.lng)) && Number(t.lng) !== 0 ? Number(t.lng) : 2.2945;
  
  const isCritical = t.status === "critical";
  let color = t.priority === 3 ? "#4338ca" : (t.priority === 2 ? "#d97706" : "#059669");
  if (isCritical) color = "#ea580c";

  const vehicleIcon = getActiveVehicleIcon();
  const cargoLabel = getActiveCargoLabel();
  const isSelected = t.id === activeFullscreenTruckId;

  const iconHtml = isSelected
    ? `<div class="flex items-center justify-center bg-cyan-600 text-white rounded-full border-4 border-white shadow-[0_0_15px_rgba(8,145,178,0.6)] animate-pulse" style="width: 44px; height: 44px;"><i class="fa-solid ${vehicleIcon} text-base"></i></div>`
    : `<div class="flex items-center justify-center text-white rounded-full border-2 border-white shadow-md" style="width:28px;height:28px;background-color:${color};"><i class="fa-solid ${vehicleIcon} text-[11px]"></i></div>`;

  const customIcon = L.divIcon({
    className: isSelected ? 'pin-fs-active' : 'pin-fs',
    html: iconHtml,
    iconSize: isSelected ? [44, 44] : [28, 28],
    iconAnchor: isSelected ? [22, 22] : [14, 14]
  });
  const tooltipText = `<div class="text-xs"><b class="text-cyan-700">${t.id}</b> <span class="text-[10px] text-slate-500 font-mono">(${t.license_plate || "XX-000-XX"})</span><br/>${cargoLabel}: ${t.cargo}<br/>Retard: +${t.delay}m</div>`;

  if (state.fsMarkers[t.id]) { 
    state.fsMarkers[t.id].setLatLng([lat, lng]); 
    state.fsMarkers[t.id].setIcon(customIcon);
    state.fsMarkers[t.id].setTooltipContent(tooltipText);
    if (isSelected) state.fsMarkers[t.id].setZIndexOffset(1000);
    else state.fsMarkers[t.id].setZIndexOffset(0);
  } else { 
    const marker = L.marker([lat, lng], { icon: customIcon }).bindTooltip(tooltipText, { direction: 'top', offset: [0, -10] }).addTo(state.maps.fullscreen);
    marker.on('click', () => { 
      const sel = document.getElementById('fs-truck-select'); 
      if (sel) { sel.value = t.id; sel.dispatchEvent(new Event('change')); }
    });
    state.fsMarkers[t.id] = marker;
    if (isSelected) marker.setZIndexOffset(1000);
  }
}

export function updateHitlTruckMarker(t) {
  if (!state.maps.hitl) return;
  const truckId = t.truck_id || t.id;
  const fleetRef = state.FLEET_MAP[truckId] || {};
  const lat = Number(t.lat || t.latitude || fleetRef.lat || 48.8584);
  const lng = Number(t.lng || t.longitude || fleetRef.lng || 2.2945);
  const color = "#e11d48"; 

  const vehicleIcon = getActiveVehicleIcon();
  const isSelected = truckId === activeHitlTruckId;
  const iconHtml = isSelected
    ? `<div class="flex items-center justify-center bg-rose-600 text-white rounded-full border-[3px] border-white shadow-[0_0_15px_rgba(225,29,72,0.8)] animate-pulse" style="width: 38px; height: 38px;"><i class="fa-solid ${vehicleIcon} text-sm"></i></div>`
    : `<div class="flex items-center justify-center text-white rounded-full border-2 border-white shadow-md" style="width:28px;height:28px;background-color:${color};box-shadow: 0 0 10px rgba(225,29,72,0.8);animation:pulse 1.5s infinite;"><i class="fa-solid ${vehicleIcon} text-[11px]"></i></div>`;

  const customIcon = L.divIcon({
    className: isSelected ? 'pin-hitl-active' : 'pin-hitl',
    html: iconHtml,
    iconSize: isSelected ? [38, 38] : [28, 28],
    iconAnchor: isSelected ? [19, 19] : [14, 14]
  });
  const tooltipText = `<div class="text-xs font-sans"><b class="text-rose-700 font-bold">${truckId}</b> (${t.license_plate || 'XX-000-XX'})<br/>Retard: +${t.delay || t.delay_minutes || 0}m<br/>Coût: ${t.cost || 0} €</div>`;

  if (state.hitlMarkers[truckId]) {
    state.hitlMarkers[truckId].setLatLng([lat, lng]);
    state.hitlMarkers[truckId].setIcon(customIcon);
    state.hitlMarkers[truckId].setTooltipContent(tooltipText);
    if (isSelected) state.hitlMarkers[truckId].setZIndexOffset(1000);
    else state.hitlMarkers[truckId].setZIndexOffset(0);
  } else {
    const marker = L.marker([lat, lng], { icon: customIcon }).bindTooltip(tooltipText, { direction: 'top', offset: [0, -10] }).addTo(state.maps.hitl);
    marker.on('click', () => { focusTruckOnHitlMap(truckId); });
    state.hitlMarkers[truckId] = marker;
    if (isSelected) marker.setZIndexOffset(1000);
  }
}

export function removeHitlTruckMarker(truckId) {
  if (state.hitlMarkers[truckId] && state.maps.hitl) {
    state.maps.hitl.removeLayer(state.hitlMarkers[truckId]);
    delete state.hitlMarkers[truckId];
  }
}

export function showHitlTruckCard(t) {
  const card = document.getElementById('hitl-truck-card'); if (!card) return;
  const truckId = t.truck_id || t.id;
  
  document.getElementById('hitl-card-id').innerText = truckId;
  document.getElementById('hitl-card-plate').innerText = t.license_plate || "XX-000-XX";
  document.getElementById('hitl-card-driver').innerText = t.driver_token || "Chauffeur";
  document.getElementById('hitl-card-axis').innerText = t.axis || "--";
  document.getElementById('hitl-card-cargo').innerText = t.cargo_type || t.cargo || getActiveCargoLabel();
  
  const delayMin = t.delay || t.delay_minutes || 0;
  document.getElementById('hitl-card-delay').innerText = delayMin ? `+${delayMin} min` : "Nominal";
  document.getElementById('hitl-card-cost').innerText = t.cost ? `${t.cost} €` : "0 €";
  card.classList.remove('hidden');

  const infoContainer = document.getElementById('hitl-selected-info');
  const defaultTitle = document.getElementById('hitl-map-default-title');
  
  if (infoContainer) {
    const displayDateFormatted = formatDisplayDateTime(t.timestamp || t.created_at || t.iso_time);
    const prioColor = t.priority == 3 ? "text-indigo-700 bg-indigo-50 border-indigo-200" : (t.priority == 2 ? "text-amber-700 bg-amber-50 border-amber-200" : "text-slate-600 bg-slate-100 border-slate-200");
    const prioText = t.priority == 3 ? "P3" : (t.priority == 2 ? "P2" : "P1");

    infoContainer.innerHTML = `
      <span class="font-mono text-rose-700 font-bold bg-rose-50 px-2 py-0.5 rounded border border-rose-200">${truckId}</span>
      <span class="font-mono text-amber-700 font-bold bg-amber-50 px-2 py-0.5 rounded border border-amber-200">+${delayMin} min</span>
      <span class="font-bold text-[10px] px-2 py-0.5 rounded border ${prioColor}">${prioText}</span>
      <span class="font-mono text-[10px] text-slate-600 bg-slate-100 px-2 py-0.5 rounded border border-slate-200"><i class="fa-regular fa-clock text-slate-400 mr-1"></i>${displayDateFormatted}</span>
    `;
    
    infoContainer.classList.remove('hidden');
    if (defaultTitle) defaultTitle.classList.add('hidden');
  }
}

export function closeHitlCard() {
  document.getElementById('hitl-truck-card')?.classList.add('hidden');
  
  const infoContainer = document.getElementById('hitl-selected-info');
  const defaultTitle = document.getElementById('hitl-map-default-title');
  if (infoContainer) infoContainer.classList.add('hidden');
  if (defaultTitle) defaultTitle.classList.remove('hidden');
  
  setHighlightHitlTruck(null);
}

export function showFullscreenTruckCard(t) {
  const card = document.getElementById('fs-truck-card'); if (!card) return;
  document.getElementById('fs-card-id').innerText = t.id;
  document.getElementById('fs-card-plate').innerText = t.license_plate || "XX-000-XX";
  document.getElementById('fs-card-driver').innerText = t.driver_token;
  document.getElementById('fs-card-axis').innerText = t.axis;
  document.getElementById('fs-card-cargo').innerText = t.cargo || getActiveCargoLabel();
  document.getElementById('fs-card-delay').innerText = t.delay ? `+${t.delay} min` : "Nominal";
  document.getElementById('fs-card-cost').innerText = t.cost ? `${t.cost} €` : "0 €";
  card.classList.remove('hidden');
}

export function closeFullscreenCard() { 
  document.getElementById('fs-truck-card')?.classList.add('hidden'); 
  setHighlightFullscreenTruck(null);
}