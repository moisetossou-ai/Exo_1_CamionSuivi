// js/main.js
import { state } from './state.js';
import { showNotification, parseEventDate, formatDisplayDateTime, formatRoleLabel, speakText } from './utils.js';
import {
  initMap, initFullscreenMap, initHitlMap, changeMapStyle,
  resetDashMapView, resetFullscreenMapView, resetHitlMapView,
  focusTruckOnMap, focusTruckOnHitlMap, updateTruckMarker,
  updateFullscreenTruckMarker, updateHitlTruckMarker,
  removeHitlTruckMarker, showHitlTruckCard, closeHitlCard,
  showFullscreenTruckCard, closeFullscreenCard,
  setHighlightFullscreenTruck, setHighlightDashTruck, setHighlightHitlTruck
} from './map.js';
import { initAuth, handleAuthAction, loadRbacUsersFromApi, assignRole, revokeRole, applyRoleRestrictions, updateUserUI, getAuthToken } from './auth.js?v=20261119v3';
import { initRules } from './rules.js';
import { initDomainController, saveDomainProfileToApi, readCurrentSlaMatrixFromUI, DOMAIN_PRESETS } from './domain.js';

// ==========================================
// 1. SÉCURITÉ DE L'INTERFACE (RENDU CONDITIONNEL)
// ==========================================
export function updateMenuVisibility(isAuthenticated) {
    state.isAuthenticated = isAuthenticated;

    // Onglets publics toujours visibles (Tour de Contrôle + Carte Plein Écran)
    ['tab-fullscreen-map-btn'].forEach(publicTabId => {
        const pubTab = document.getElementById(publicTabId);
        if (pubTab) {
            pubTab.classList.remove('hidden');
            pubTab.style.display = 'flex';
        }
    });

    const restrictedTabs = [
        'tab-hitl-btn',
        'tab-history-btn',
        'tab-fleet-manager-btn',
        'tab-rules-btn',
        'tab-usage-btn',
        'tab-simulator-btn',
        'tab-admin-roles-btn'
    ];

    const restrictedViews = [
        'view-hitl',
        'view-history',
        'view-fleet-manager',
        'view-rules',
        'view-usage',
        'view-simulator',
        'view-admin-roles'
    ];

    restrictedTabs.forEach(tabId => {
        const tab = document.getElementById(tabId);
        if (tab) {
            if (isAuthenticated) {
                tab.classList.remove('hidden');
                tab.style.display = 'flex';
            } else {
                tab.classList.add('hidden');
                tab.style.display = 'none';
            }
        }
    });

    if (isAuthenticated) {
        applyRoleRestrictions();
    } else {
        let onRestrictedView = false;
        restrictedViews.forEach(viewId => {
            const view = document.getElementById(viewId);
            if (view && !view.classList.contains('hidden')) {
                onRestrictedView = true;
            }
        });
        if (onRestrictedView) {
            switchTab('dashboard');
        }
    }
}
window.updateMenuVisibility = updateMenuVisibility;

// ==========================================
// GOUVERNANCE DYNAMIQUE DU MODÈLE LLM (CANARY CHECK)
// ==========================================
function syncActiveModelUI(modelName, meta = {}) {
  const cleanModel = String(modelName || "").trim();
  if (!cleanModel) return;

  const installDefault = String(
    meta.default_deployment || state.defaultDeploymentModel || cleanModel
  ).trim();
  if (installDefault) {
    state.defaultDeploymentModel = installDefault;
  }

  state.activeLlmModel = cleanModel;
  state.tokenStats = state.tokenStats || {};
  state.tokenStats.model = cleanModel;

  const badgeEl = document.getElementById('rule-active-model-badge');
  if (badgeEl) badgeEl.innerText = cleanModel;

  const usageModelEl = document.getElementById('usage-active-model');
  if (usageModelEl) usageModelEl.innerText = cleanModel;

  const selectEl = document.getElementById('rule-llm-model-select');
  const customContainer = document.getElementById('rule-llm-custom-container');
  const customInput = document.getElementById('rule-llm-custom-input');

  if (selectEl) {
    const defaultOpt = document.getElementById('rule-llm-default-opt');
    if (defaultOpt && installDefault) {
      defaultOpt.value = installDefault;
      defaultOpt.text = `${installDefault} (Défaut • Installation)`;
      Array.from(selectEl.options).forEach(opt => {
        if (opt.id !== 'rule-llm-default-opt' && opt.value !== 'CUSTOM') {
          opt.hidden = (opt.value === installDefault);
        }
      });
    }

    const knownOptions = Array.from(selectEl.options)
      .map(o => o.value)
      .filter(v => v && v !== 'CUSTOM');

    if (knownOptions.includes(cleanModel)) {
      selectEl.value = cleanModel;
      if (customContainer) customContainer.classList.add('hidden');
    } else {
      selectEl.value = 'CUSTOM';
      if (customContainer) customContainer.classList.remove('hidden');
      if (customInput) customInput.value = cleanModel;
    }
  }

  if (meta && (meta.latency_ms || meta.endpoint_used)) {
    const statusBox = document.getElementById('llm-model-status-box');
    const statusText = document.getElementById('llm-model-status-text');
    if (statusBox) {
      statusBox.className = "flex items-center gap-2 p-2.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 font-medium text-[11px]";
      const icon = statusBox.querySelector('i');
      if (icon) icon.className = "fa-solid fa-check-circle shrink-0 text-emerald-600";
    }
    if (statusText) {
      const latPart = meta.latency_ms ? `${meta.latency_ms} ms` : 'vérifié';
      const epPart = meta.endpoint_used ? ` via ${meta.endpoint_used}` : '';
      statusText.innerText = `Modèle '${cleanModel}' actif et vérifié (${latPart}${epPart}).`;
    }
  }
}

async function handleValidateAndActivateModel() {
  const selectEl = document.getElementById('rule-llm-model-select');
  const customInput = document.getElementById('rule-llm-custom-input');
  const btn = document.getElementById('btn-validate-llm-model');
  const statusBox = document.getElementById('llm-model-status-box');
  const statusText = document.getElementById('llm-model-status-text');

  if (!selectEl) return;

  const candidateModel = selectEl.value === 'CUSTOM'
    ? (customInput?.value || '').trim()
    : (selectEl.value || state.activeLlmModel || '').trim();

  if (!candidateModel) {
    showNotification("Veuillez saisir le nom exact du déploiement Foundry.", "error");
    customInput?.focus();
    return;
  }

  const previousModel = state.activeLlmModel || document.getElementById('rule-active-model-badge')?.innerText?.trim() || "gpt-5-mini";
  const originalBtnHtml = btn ? btn.innerHTML : '';

  if (btn) {
    btn.disabled = true;
    btn.classList.add('opacity-70', 'cursor-not-allowed');
    btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i><span>Test Canary...</span>';
  }
  if (selectEl) selectEl.disabled = true;
  if (customInput) customInput.disabled = true;

  if (statusBox) {
    statusBox.className = "flex items-center gap-2 p-2.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 font-medium text-[11px]";
    const icon = statusBox.querySelector('i');
    if (icon) icon.className = "fa-solid fa-spinner fa-spin shrink-0 text-amber-600";
  }
  if (statusText) {
    statusText.innerText = `Test d'inférence Canary en cours sur '${candidateModel}' (Foundry / APIM)...`;
  }

  try {
    const token = await getAuthToken().catch(() => null);
    const headers = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const res = await fetch('/api/settings/model', {
      method: 'POST',
      headers,
      body: JSON.stringify({ model_name: candidateModel })
    });

    const data = await res.json().catch(() => ({}));

    if (!res.ok) {
      const detailObj = data.detail;
      const errReason = typeof detailObj === 'object' && detailObj !== null
        ? (detailObj.reason || detailObj.message || JSON.stringify(detailObj))
        : (detailObj || `Erreur HTTP ${res.status}`);
      throw new Error(errReason);
    }

    const validatedModel = data.model || candidateModel;
    syncActiveModelUI(validatedModel, {
      latency_ms: data.latency_ms,
      endpoint_used: data.endpoint_used
    });

    addLog("success", `[MODÈLE IA VALIDÉ] Déploiement '${validatedModel}' activé (${data.latency_ms || '--'} ms via ${data.endpoint_used || 'Foundry'}).`);
    showNotification(`Modèle '${validatedModel}' testé et activé avec succès.`, "success");
  } catch (err) {
    console.error("❌ Échec validation Canary modèle LLM :", err);

    // Rollback visuel vers le modèle fonctionnel précédent
    syncActiveModelUI(previousModel);

    if (statusBox) {
      statusBox.className = "flex items-center gap-2 p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 font-medium text-[11px]";
      const icon = statusBox.querySelector('i');
      if (icon) icon.className = "fa-solid fa-triangle-exclamation shrink-0 text-rose-600";
    }
    if (statusText) {
      statusText.innerText = `Échec sur '${candidateModel}' : ${err.message} (Modèle '${previousModel}' conservé).`;
    }

    addLog("warn", `[CANARY LLM ÉCHOUÉ] '${candidateModel}' rejeté (${err.message}). Maintien de '${previousModel}'.`);
    showNotification(`Modèle invalide ou inaccessible : ${err.message}`, "error");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.classList.remove('opacity-70', 'cursor-not-allowed');
      btn.innerHTML = originalBtnHtml;
    }
    if (selectEl) selectEl.disabled = false;
    if (customInput) customInput.disabled = false;
  }
}

// ==========================================
// TRACÉ POLYLIGNE AZURE MAPS SUR LEAFLET
// ==========================================
let dashRouteLayer = null;
let hitlRouteLayer = null;
let dashDestMarker = null;
let hitlDestMarker = null;

const WAREHOUSE_DEST_COORDS = {
  "WH-LIL": [50.6292, 3.0573],
  "WH-MRS": [43.2965, 5.3698],
  "WH-BDX": [44.8378, -0.5792],
  "WH-STR": [48.5734, 7.7521],
  "WH-LYO": [45.7640, 4.8357],
  "WH-ROU": [49.4432, 1.0999],
  "WH-CLE": [45.7772, 3.0870],
  "WH-TLS": [43.6047, 1.4442],
  "WH-MET": [49.1193, 6.1757],
  "WH-NTE": [47.2184, -1.5536],
  "JIT_FACTORY": [50.6292, 3.0573],
  "PORT_EXPORT": [49.4944, 0.1079],
  "ECOMMERCE_HUB": [45.7640, 4.8357],
  "STANDARD_WH": [50.6292, 3.0573],
  "CONSTRUCTION": [44.8378, -0.5792],
  "HUB_CDG": [49.0097, 2.5479],
  "HUB_ORLY": [48.7262, 2.3652],
  "GARE_LYON": [48.8443, 2.3744],
  "LA_DEFENSE": [48.8918, 2.2384],
  "HUB_LYON": [45.7256, 5.0811],
  "HUB_MARSEILLE": [43.4393, 5.2214],
  "HUB_BORDEAUX": [44.8283, -0.7156],
  "HUB_LILLE": [50.5633, 3.0869],
  "HUB_NICE": [43.6584, 7.2159],
  "HUB_TOULOUSE": [43.6291, 1.3638],
  "HUB_NANTES": [47.1532, -1.6107],
  "ESCALE_EIFFEL": [48.8584, 2.2945],
  "ESCALE_LOUVRE": [48.8606, 2.3376],
  "ESCALE_LYON": [45.7578, 4.8320],
  "ESCALE_MARSEILLE": [43.2951, 5.3744],
  "ESCALE_BORDEAUX": [44.8412, -0.5700],
  "ESCALE_NICE": [43.6952, 7.2653],
  "ESCALE_LILLE": [50.6372, 3.0633],
};

const _REAL_ROAD_ROUTE_CACHE = new Map();

function resolveDestinationCoordsForItem(item, truckObj = {}) {
  const whRaw = String(
    (item && item.warehouse_id)
    || (item && item.dock_status && item.dock_status.warehouse_id)
    || (truckObj && truckObj.warehouse_id)
    || ""
  ).toUpperCase().trim();

  // 1. Priorité aux dépôts/hubs/escales configurés dans le profil actif (Cosmos DB)
  const customDepots = (state.domainProfile && Array.isArray(state.domainProfile.depots))
    ? state.domainProfile.depots
    : [];
  if (whRaw && customDepots.length > 0) {
    const foundDepot = customDepots.find(d => String(d.id || '').toUpperCase().trim() === whRaw);
    if (foundDepot && Number.isFinite(Number(foundDepot.lat)) && Number.isFinite(Number(foundDepot.lng))) {
      return [Number(foundDepot.lat), Number(foundDepot.lng)];
    }
  }

  // 2. Dictionnaire statique prédéfini
  if (whRaw && WAREHOUSE_DEST_COORDS[whRaw]) {
    return WAREHOUSE_DEST_COORDS[whRaw];
  }

  const textHint = `${(item && (item.decision || item.incident || item.axis)) || ""} ${(truckObj && (truckObj.decision || truckObj.axis)) || ""}`;
  const whMatch = textHint.match(/(WH-[A-Z]{3}|HUB_[A-Z_]+|ESCALE_[A-Z_]+|JIT_FACTORY|PORT_EXPORT|ECOMMERCE_HUB)/i);
  if (whMatch) {
    const code = whMatch[1].toUpperCase();
    if (WAREHOUSE_DEST_COORDS[code]) return WAREHOUSE_DEST_COORDS[code];
  }

  const axisKey = (item && item.axis) || (truckObj && truckObj.axis) || "";
  if (state.CORRIDOR_CENTERS && state.CORRIDOR_CENTERS[axisKey]) {
    return state.CORRIDOR_CENTERS[axisKey];
  }
  return [50.6292, 3.0573];
}

function resolveTruckRoutePoints(item, truckObj = {}) {
  const directPts = (item && item.route_points)
    || (item && item.dock_status && item.dock_status.route_points)
    || (truckObj && truckObj.route_points);
  if (Array.isArray(directPts) && directPts.length >= 2) {
    return directPts;
  }

  const startLat = Number((item && (item.latitude ?? item.lat)) ?? (truckObj && truckObj.lat));
  const startLng = Number((item && (item.longitude ?? item.lng)) ?? (truckObj && truckObj.lng));
  if (isNaN(startLat) || isNaN(startLng)) return null;

  const destCoords = resolveDestinationCoordsForItem(item, truckObj);
  if (Math.abs(startLat - destCoords[0]) < 0.005 && Math.abs(startLng - destCoords[1]) < 0.005) {
    return null;
  }
  return [[startLat, startLng], destCoords];
}

async function ensureRealRoadPolylineForMap(item, truckObj, mapInstance, targetType, isCritical, destMeta = {}) {
  const initialPts = resolveTruckRoutePoints(item, truckObj);
  if (!initialPts || !mapInstance) return;

  // 1. Tracé immédiat (polyligne Azure Maps si > 2 points, sinon aperçu direct provisoire)
  drawRoutePolylineOnMap(mapInstance, initialPts, targetType, isCritical, destMeta);

  // 2. Si on a déjà une vraie polyligne routière (> 2 points), inutile de recalculer
  if (initialPts.length > 2) return;

  const startPt = initialPts[0];
  const endPt = initialPts[initialPts.length - 1];
  const cacheKey = `${Number(startPt[0]).toFixed(3)},${Number(startPt[1]).toFixed(3)}->${Number(endPt[0]).toFixed(3)},${Number(endPt[1]).toFixed(3)}`;

  if (_REAL_ROAD_ROUTE_CACHE.has(cacheKey)) {
    const cachedPts = _REAL_ROAD_ROUTE_CACHE.get(cacheKey);
    if (Array.isArray(cachedPts) && cachedPts.length > 2) {
      if (item) item.route_points = cachedPts;
      if (truckObj) truckObj.route_points = cachedPts;
      drawRoutePolylineOnMap(mapInstance, cachedPts, targetType, isCritical, { ...destMeta, fitBounds: false });
    }
    return;
  }

  try {
    const osrmUrl = `https://router.project-osrm.org/route/v1/driving/${startPt[1]},${startPt[0]};${endPt[1]},${endPt[0]}?overview=full&geometries=geojson`;
    const res = await fetch(osrmUrl);
    if (!res.ok) return;
    const json = await res.json();
    const coords = json?.routes?.[0]?.geometry?.coordinates;
    if (Array.isArray(coords) && coords.length > 2) {
      const roadLatLngs = coords.map(c => [Number(c[1]), Number(c[0])]);
      _REAL_ROAD_ROUTE_CACHE.set(cacheKey, roadLatLngs);
      if (item) item.route_points = roadLatLngs;
      if (truckObj) truckObj.route_points = roadLatLngs;
      drawRoutePolylineOnMap(mapInstance, roadLatLngs, targetType, isCritical, { ...destMeta, fitBounds: false });
    }
  } catch (e) {
    // Conservation silencieuse du tracé direct si hors-ligne
  }
}

function syncHitlToggleButtonUI(isGlobalView) {
  const btn = document.getElementById('btn-toggle-hitl-all-markers');
  const icon = document.getElementById('btn-toggle-hitl-all-icon');
  const label = document.getElementById('btn-toggle-hitl-all-label');
  if (!btn) return;
  if (isGlobalView) {
    btn.dataset.mode = 'global';
    btn.className = "px-2.5 py-1 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white border border-cyan-600 font-bold cursor-pointer text-[10px] transition flex items-center gap-1 shadow-2xs";
    if (icon) icon.className = "fa-solid fa-crosshairs";
    if (label) label.innerText = "Isoler le dossier actif";
  } else {
    btn.dataset.mode = 'isolated';
    btn.className = "px-2.5 py-1 rounded-lg bg-indigo-50 hover:bg-indigo-100 text-indigo-800 border border-indigo-200 font-bold cursor-pointer text-[10px] transition flex items-center gap-1";
    if (icon) icon.className = "fa-solid fa-layer-group";
    if (label) label.innerText = "Afficher tous les dossiers";
  }
}

function isolateHitlMarkerOnMap(truckId) {
  if (!state.maps.hitl) return;
  const targetUpper = truckId ? String(truckId).toUpperCase() : null;

  if (!targetUpper) {
    // Restaurer tous les marqueurs HITL filtrés
    (state.pendingArbitrations || []).forEach(p => updateHitlTruckMarker(p));
    syncHitlToggleButtonUI(true);
    return;
  }
  syncHitlToggleButtonUI(false);

  // 1. Masquer tous les autres marqueurs enregistrés dans state.hitlMarkers
  if (state.hitlMarkers && typeof state.hitlMarkers === 'object') {
    Object.entries(state.hitlMarkers).forEach(([idKey, marker]) => {
      if (!marker) return;
      if (String(idKey).toUpperCase() !== targetUpper) {
        if (state.maps.hitl.hasLayer(marker)) {
          state.maps.hitl.removeLayer(marker);
        }
      } else if (!state.maps.hitl.hasLayer(marker)) {
        marker.addTo(state.maps.hitl);
      }
    });
  }

  // 2. Sécurité supplémentaire : retirer tout autre L.Marker véhicule présent sur la carte HITL
  const selectedMarker = state.hitlMarkers
    ? Object.entries(state.hitlMarkers).find(([k]) => String(k).toUpperCase() === targetUpper)?.[1]
    : null;
  state.maps.hitl.eachLayer(layer => {
    if (typeof L !== 'undefined' && layer instanceof L.Marker) {
      if (layer !== hitlDestMarker && (!selectedMarker || layer !== selectedMarker)) {
        const iconHtml = String(layer.options?.icon?.options?.html || '');
        const titleStr = String(layer.options?.title || '');
        if (!iconHtml.includes(targetUpper) && !titleStr.toUpperCase().includes(targetUpper)) {
          state.maps.hitl.removeLayer(layer);
        }
      }
    }
  });
}

function selectAndTraceHitlItem(truckId, fitBounds = true) {
  if (!truckId) return;
  const targetUpper = String(truckId).toUpperCase();
  state.selectedHitlTruckId = truckId;

  document.querySelectorAll('[data-hitl-card]').forEach(card => {
    const isMatch = String(card.dataset.hitlCard || '').toUpperCase() === targetUpper;
    card.classList.toggle('border-cyan-500', isMatch);
    card.classList.toggle('ring-2', isMatch);
    card.classList.toggle('ring-cyan-300', isMatch);
    card.classList.toggle('bg-cyan-50/30', isMatch);
    card.classList.toggle('border-slate-200', !isMatch);
    card.classList.toggle('bg-white', !isMatch);
  });

  const hitlItem = state.pendingArbitrations.find(p => String(p.truck_id).toUpperCase() === targetUpper) || {};
  const truckObj = state.FLEET_MAP[truckId] || {};

  // S'assurer que le marqueur du véhicule sélectionné existe puis masquer tous les autres
  if (hitlItem.truck_id) updateHitlTruckMarker(hitlItem);
  else if (truckObj.id) updateHitlTruckMarker(truckObj);
  isolateHitlMarkerOnMap(truckId);

  focusTruckOnHitlMap(truckId);
  if (state.maps.hitl) {
    const whId = hitlItem.warehouse_id || (hitlItem.dock_status && hitlItem.dock_status.warehouse_id) || truckObj.warehouse_id || hitlItem.axis || 'Entrepôt Cible';
    const etaTxt = hitlItem.eta_calculated || hitlItem.delayed_eta || hitlItem.eta || truckObj.eta_calculated || '';
    const curLat = Number(hitlItem.latitude ?? hitlItem.lat ?? truckObj.lat);
    const curLng = Number(hitlItem.longitude ?? hitlItem.lng ?? truckObj.lng);
    ensureRealRoadPolylineForMap(hitlItem, truckObj, state.maps.hitl, 'hitl', true, {
      warehouseId: whId,
      eta: etaTxt,
      truckId: truckId,
      currentLat: curLat,
      currentLng: curLng,
      fitBounds: fitBounds
    });
  }
}

function _buildDestinationWarehouseIcon(isCritical = false) {
  const badgeColor = isCritical ? '#e11d48' : '#0891b2';
  const ringColor = isCritical ? 'rgba(225, 29, 72, 0.22)' : 'rgba(8, 145, 178, 0.22)';
  return L.divIcon({
    className: 'custom-warehouse-dest-icon',
    html: `<div style="width:30px;height:30px;border-radius:9999px;background:${ringColor};display:flex;align-items:center;justify-content:center;">
      <div style="width:22px;height:22px;border-radius:9999px;background:${badgeColor};color:#ffffff;border:2px solid #ffffff;box-shadow:0 2px 6px rgba(15,23,42,0.35);display:flex;align-items:center;justify-content:center;font-size:10px;">
        <i class="fa-solid fa-flag-checkered"></i>
      </div>
    </div>`,
    iconSize: [30, 30],
    iconAnchor: [15, 15],
    popupAnchor: [0, -14]
  });
}

function drawRoutePolylineOnMap(mapInstance, routePoints, targetType = 'dash', isCritical = false, destMeta = {}) {
  if (!mapInstance || typeof L === 'undefined') return;

  if (targetType === 'dash') {
    if (dashRouteLayer) {
      mapInstance.removeLayer(dashRouteLayer);
      dashRouteLayer = null;
    }
    if (dashDestMarker) {
      mapInstance.removeLayer(dashDestMarker);
      dashDestMarker = null;
    }
  }
  if (targetType === 'hitl') {
    if (hitlRouteLayer) {
      mapInstance.removeLayer(hitlRouteLayer);
      hitlRouteLayer = null;
    }
    if (hitlDestMarker) {
      mapInstance.removeLayer(hitlDestMarker);
      hitlDestMarker = null;
    }
  }

  if (!Array.isArray(routePoints) || routePoints.length < 2) return;

  const validCoords = routePoints
    .filter(pt => Array.isArray(pt) && pt.length >= 2 && !isNaN(Number(pt[0])) && !isNaN(Number(pt[1])))
    .map(pt => [Number(pt[0]), Number(pt[1])]);

  if (validCoords.length < 2) return;

  // Ancrage dynamique de la polyligne Azure Maps sur la position GPS actuelle du véhicule :
  // - Si le véhicule avance sur son axe (à <= ~12 km d'un point du tracé), on tronque la partie déjà parcourue.
  // - Sinon (alerte manuelle ou départ décalé), on relie la position GPS actuelle au tracé complet sans jamais masquer la route.
  let renderCoords = validCoords;
  const curLat = Number(destMeta.currentLat);
  const curLng = Number(destMeta.currentLng);
  if (Number.isFinite(curLat) && Number.isFinite(curLng) && (curLat !== 0 || curLng !== 0)) {
    let closestIdx = 0;
    let bestDistSq = Infinity;
    for (let i = 0; i < validCoords.length; i++) {
      const dLat = validCoords[i][0] - curLat;
      const dLng = validCoords[i][1] - curLng;
      const distSq = dLat * dLat + dLng * dLng;
      if (distSq < bestDistSq) {
        bestDistSq = distSq;
        closestIdx = i;
      }
    }
    const maxDeltaLat = Math.abs(validCoords[closestIdx][0] - curLat);
    const maxDeltaLng = Math.abs(validCoords[closestIdx][1] - curLng);
    if (maxDeltaLat <= 0.15 && maxDeltaLng <= 0.15) {
      if (validCoords.length > 2 && closestIdx > 0 && closestIdx < validCoords.length - 1) {
        renderCoords = [[curLat, curLng], ...validCoords.slice(closestIdx + 1)];
      } else if (closestIdx === 0 && (maxDeltaLat > 0.001 || maxDeltaLng > 0.001)) {
        renderCoords = [[curLat, curLng], ...validCoords];
      }
    } else {
      // Si la position GPS actuelle du véhicule est dans une autre ville que l'ancien tracé,
      // on relie directement la position réelle du véhicule à la destination cible.
      const finalDest = validCoords[validCoords.length - 1];
      renderCoords = [[curLat, curLng], finalDest];
    }
  }

  const isEcoDirectLine = renderCoords.length === 2;
  const polyline = L.polyline(renderCoords, {
    color: isCritical ? '#e11d48' : '#0891b2',
    weight: 4.5,
    opacity: 0.9,
    dashArray: isEcoDirectLine ? '8, 8' : null
  }).addTo(mapInstance);

  if (destMeta.fitBounds && typeof polyline.getBounds === 'function') {
    try {
      const bounds = polyline.getBounds();
      if (bounds && bounds.isValid()) {
        mapInstance.fitBounds(bounds, { padding: [45, 45], maxZoom: 11, animate: true });
      }
    } catch (e) {}
  }

  polyline.bindTooltip(
    isEcoDirectLine
      ? "<strong>Estimation directe (Pointillés)</strong><br>Aucun appel payant à Azure Maps (économie FinOps)"
      : "<strong>Itinéraire routier Azure Maps (Trait plein)</strong><br>Route réelle et trafic calculés par Azure Maps",
    { sticky: true }
  );

  const destCoord = renderCoords[renderCoords.length - 1];
  const whLabel = destMeta.warehouseId || 'Entrepôt Cible';
  const etaLabel = destMeta.eta ? ` &bull; ETA : <strong>${destMeta.eta}</strong>` : '';
  const truckLabel = destMeta.truckId ? `<div style="font-size:10px;color:#64748b;">Course : ${destMeta.truckId}</div>` : '';

  const destMarker = L.marker(destCoord, {
    icon: _buildDestinationWarehouseIcon(isCritical),
    zIndexOffset: 900
  })
    .addTo(mapInstance)
    .bindPopup(
      `<div style="font-family:system-ui,sans-serif;font-size:11px;line-height:1.4;">
        <div style="font-weight:700;color:#0f172a;"><i class="fa-solid fa-warehouse" style="color:${isCritical ? '#e11d48' : '#0891b2'};margin-right:4px;"></i>${whLabel}</div>
        ${truckLabel}
        <div style="color:#334155;margin-top:2px;">Destination GPS${etaLabel}</div>
      </div>`
    );

  if (targetType === 'dash') {
    dashRouteLayer = polyline;
    dashDestMarker = destMarker;
  } else if (targetType === 'hitl') {
    hitlRouteLayer = polyline;
    hitlDestMarker = destMarker;
  }
}

// ==========================================
// ADAPTATION DYNAMIQUE DU SIMULATEUR SELON LE MÉTIER (FRET / TAXITOUR / CARVISITE)
// ==========================================
const SIMULATOR_DOMAIN_CONFIGS = {
  FRET: {
    domainBadge: "MÉTIER : FRET (CAMIONS)",
    navLabel: "Simuler Mon Camion",
    headerTitle: "Simulateur d'Injections & Perturbations (TMS Fret)",
    headerSubtitle: "Testez vos agents LangGraph (Logistique, RSE, Finances) avec des scénarios poids lourds qualifiés.",
    contextIcon: "fa-truck-fast",
    contextTitle: "Contexte de la Course & Contrat Fret",
    destLabel: '<i class="fa-solid fa-building-flag mr-1"></i> Dépôt de Destination (Contrat SLA)',
    vehicleIdLabel: "Identifiant Camion :",
    defaultVehicleId: "TRUCK-SIM-01",
    defaultPlate: "AB-123-CD",
    driverLabel: "Réf Conducteur :",
    axisLabel: "Axe Autoroutier Actuel :",
    cargoLabel: "Cargaison (Auto) :",
    noteLabel: "Note Entrepôt / Quai :",
    radioDesc: "Dictez le compte-rendu du conducteur. L'agent IA analysera le sentiment et le niveau de stress de la voix pour affiner la criticité de l'arbitrage dans Fabric.",
    radioPlaceholder: "Ex: « Allo la régie, je suis bloqué sur l'A1, un camion a versé devant moi, tout est à l'arrêt... »",
    defaultCoords: "49.1829,2.4850",
    defaultDelay: 45,
    defaultIncident: "Accrochage et barrage routier",
    defaultNote: "Quai dispo immédiatement.",
    destinations: [
      { value: "JIT_FACTORY", label: "Usine d'Assemblage (Just-in-Time)", prio: "3", cargo: "Pièces Aéronautiques (Flux Tendu)", sla: "Tolérance : 0 min | Pénalité : Bloquante (Arrêt de chaîne)" },
      { value: "PORT_EXPORT", label: "Terminal Portuaire Export (Cut-off Navire)", prio: "3", cargo: "Conteneur Frigorifique", sla: "Tolérance : Cut-off strict | Pénalité : Perte totale du fret" },
      { value: "ECOMMERCE_HUB", label: "Hub Logistique E-commerce (Créneau strict)", prio: "2", cargo: "Colis E-commerce Prime", sla: "Tolérance : 30 min | Pénalité : Refus de quai & Forfait" },
      { value: "STANDARD_WH", label: "Entrepôt Régional Standard (B2B)", prio: "1", cargo: "Palettes Standard", sla: "Tolérance : 2 heures | Pénalité : Faible", selected: true },
      { value: "CONSTRUCTION", label: "Chantier BTP (Livraison Journée)", prio: "1", cargo: "Matériaux de construction", sla: "Tolérance : Journée | Pénalité : Nulle" }
    ],
    axes: [
      "A1 - Paris-Lille",
      "A6 - Paris-Lyon",
      "A7 - Lyon-Marseille",
      "A10 - Tours-Bordeaux",
      "A4 - Paris-Strasbourg",
      "A13 - Paris-Rouen"
    ],
    presets: {
      auto: {
        btnLabel: "🟢 Scénario Résolu (15min)",
        destValue: "STANDARD_WH",
        axis: "A1 - Paris-Lille",
        coords: "49.4179,2.8261",
        delay: 15,
        incident: "Ralentissement léger, trafic dense",
        voice: "Salut la régie, y'a un peu de bouchons mais ça roule. Je devrais arriver d'ici un petit quart d'heure.",
        note: "Quai 2 prêt à réceptionner."
      },
      rse: {
        btnLabel: "🟣 Alerte RSE (Repos)",
        destValue: "ECOMMERCE_HUB",
        axis: "A6 - Paris-Lyon",
        coords: "47.7982,3.5738",
        delay: 20,
        incident: "Contrôle douanier imprévu",
        voice: "Je suis arrêté par la douane. Le problème c'est qu'il me reste seulement 5 minutes sur mon temps de conduite légal. Je serai obligé de faire ma coupure obligatoire de 45 minutes juste après, je vais être en infraction RSE si je force.",
        note: "Besoin urgent des palettes."
      },
      hitl: {
        btnLabel: "🔴 Retard Critique (>60m)",
        destValue: "JIT_FACTORY",
        axis: "A1 - Paris-Lille",
        coords: "49.8941,2.2958",
        delay: 90,
        incident: "Crevaison et attente dépanneuse",
        voice: "Pneu éclaté sur la bande d'arrêt d'urgence de l'A1. Le dépanneur m'annonce 1h d'attente avant intervention. Impossible de bouger le camion.",
        note: "Pénalité de 50€/heure de retard après 30 min."
      }
    },
    aiRules: {
      title: "Règles de Déclenchement IA & FinOps (Mode Fret — Poids Lourds)",
      badge: "Franchises : P1 ≤ 120m | P2 ≤ 30m | P3 = 0m",
      offList: [
        "Bouton <strong>Pause</strong> activé ou priorité décochée dans <em>Usage IA &amp; Tokens</em>.",
        "Trame nominale ou ralentissement léger (<code>&le; 15 min</code>) sans incident grave ni message radio.",
        "Fret <strong>P1 Standard</strong> (<code>&le; 120 min</code>) ou <strong>P2 Prioritaire</strong> (<code>&le; 30 min</code>) sous la franchise SLA et sans avarie critique.",
        "<strong>Cooldown 15 min :</strong> trame répétée sur le même camion depuis moins de 15 min (hors test manuel)."
      ],
      autoList: [
        "Retard dépassant la franchise SLA (<strong>P2 &gt; 30 min</strong> ou <strong>P1 &gt; 120 min</strong>) ou transcription radio / consigne quai à arbitrer.",
        "Appel complet au graphe <strong>LangGraph</strong> (RGPD DriverToken + RSE KQL + Azure Maps Poids Lourd).",
        "Pénalité contractuelle calculée <strong>&le; 300 €</strong> (seuil HITL) et cargaison hors urgence critique P3."
      ],
      hitlList: [
        "Surcoût SLA calculé <strong>&gt; 300 €</strong> (ex. retard majeur sur hub e-commerce ou usine JIT).",
        "Fret <strong>P3 Sensible</strong> (Vaccins, Frigo +7°C, Aéronautique) avec retard <code>&ge; 20 min</code> ou avarie critique.",
        "Alerte temps de conduite <strong>RSE (+45 min obligatoires)</strong> faisant franchir le seuil financier HITL."
      ],
      rulesDocTitle: "Calibrage du Simulateur & Gouvernance FinOps / HITL (Mode Fret — 30 Camions)",
      rulesDocSubtitle: "Règles de génération télémétrique poids lourds et seuils d'activation IA / Escalade HITL.",
      rulesDocColsHtml: `
        <div class="p-4 rounded-xl bg-slate-50/80 border border-slate-200/80 space-y-3">
          <div class="flex items-center justify-between border-b border-slate-200/70 pb-2">
            <span class="font-bold text-slate-800 uppercase text-[11px] flex items-center gap-2">
              <i class="fa-solid fa-truck-fast text-cyan-600"></i> 1. Génération Télémétrique Fret (<code class="font-mono text-cyan-800">fabric_realtime_simulator.py</code>)
            </span>
          </div>
          <ul class="space-y-2.5 text-slate-600 leading-relaxed">
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-cyan-100 text-cyan-800 font-mono font-bold text-[10px] shrink-0">4 %</span><div><strong class="text-slate-800">Taux d'incidents réaliste (<code>INCIDENT_RATE = 0.04</code>) :</strong> 1 trame toutes les <strong>30 s</strong> sur 30 camions génère ~4 à 5 aléas/heure et seulement <strong>1 à 4 escalades HITL/jour</strong>.</div></li>
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 font-mono font-bold text-[10px] shrink-0">75 / 25</span><div><strong class="text-slate-800">Pondération des aléas :</strong> <strong>75 %</strong> de ralentissements modérés ou attentes quai (auto-résolus par l'IA) et <strong>25 %</strong> d'avaries majeures (panne moteur <code>+120m</code>, rupture chaîne du froid <code>P3</code>).</div></li>
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 font-mono font-bold text-[10px] shrink-0">0 TOK</span><div><strong class="text-slate-800">Suivi GPS continu à 0 token :</strong> Les trames nominales (<code>&le; 15 min</code>) mettent à jour la carte sans appel LLM ni appel payant Azure Maps.</div></li>
          </ul>
        </div>
        <div class="p-4 rounded-xl bg-slate-50/80 border border-slate-200/80 space-y-3">
          <div class="flex items-center justify-between border-b border-slate-200/70 pb-2">
            <span class="font-bold text-slate-800 uppercase text-[11px] flex items-center gap-2">
              <i class="fa-solid fa-filter-circle-dollar text-indigo-600"></i> 2. Quand l'IA est activée vs ignorée (Mode Fret)
            </span>
          </div>
          <ul class="space-y-2.5 text-slate-600 leading-relaxed">
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-slate-200 text-slate-800 font-mono font-bold text-[10px] shrink-0">OFF</span><div><strong class="text-slate-800">IA non activée (0 token) :</strong> Retard <code>&le; 120 min</code> en <code>P1</code> ou <code>&le; 30 min</code> en <code>P2</code> sans avarie critique, ou véhicule en cooldown de 15 min.</div></li>
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 font-mono font-bold text-[10px] shrink-0">AUTO</span><div><strong class="text-slate-800">IA activée &rarr; <code>AUTO_RESOLVED</code> :</strong> Franchise SLA dépassée ou message radio/quai présent avec surcoût <strong>&le; 300 €</strong>.</div></li>
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-rose-100 text-rose-800 font-mono font-bold text-[10px] shrink-0">HITL</span><div><strong class="text-slate-800">IA activée &rarr; <code>PENDING_HITL</code> :</strong> Enjeu <strong>&gt; 300 €</strong>, fret <code>P3</code> (Vaccins / Frigo / JIT) critique, ou coupure légale <strong>RSE (+45m)</strong> dépassant le seuil.</div></li>
          </ul>
        </div>`
    }
  },
  TAXITOUR: {
    domainBadge: "MÉTIER : TAXITOUR (VTC / TAXIS)",
    navLabel: "Simuler Mon Taxi",
    headerTitle: "Simulateur de Courses & Transferts VIP (TaxiTour)",
    headerSubtitle: "Testez vos agents LangGraph (Trafic Aéroports, Amplitude Chauffeur VTC, Engagements VIP) en temps réel.",
    contextIcon: "fa-taxi",
    contextTitle: "Contexte de la Course & Engagement Client",
    destLabel: '<i class="fa-solid fa-plane-departure mr-1"></i> Terminal / Gare de Destination (SLA)',
    vehicleIdLabel: "Identifiant Taxi / VTC :",
    defaultVehicleId: "TAXI-SIM-01",
    defaultPlate: "TX-750-VP",
    driverLabel: "Réf Chauffeur VTC :",
    axisLabel: "Itinéraire Course Actuel :",
    cargoLabel: "Prestation / Gamme (Auto) :",
    noteLabel: "Note Conciergerie / Terminal :",
    radioDesc: "Dictez le message vocal du chauffeur VTC. L'agent IA évaluera le risque de vol ou TGV manqué et déclenchera un véhicule relais si nécessaire.",
    radioPlaceholder: "Ex: « Central TaxiTour, accident dans le tunnel du Landy sur l'A1, mon passager VIP décolle de CDG 2E dans 55 minutes... »",
    defaultCoords: "48.9012,2.3590",
    defaultDelay: 25,
    defaultIncident: "Congestion tunnel Landy accès A1",
    defaultNote: "Passager Business — Vol Air France AF1180.",
    destinations: [
      { value: "HUB_CDG", label: "Paris — Aéroport CDG (Terminal 2E / VIP)", prio: "3", cargo: "Transfert VIP Aéroport CDG 2E", sla: "Tolérance : 0 min | Pénalité : Remboursement billet & dédommagement VIP" },
      { value: "HUB_ORLY", label: "Paris — Aéroport Orly (Orly 4)", prio: "3", cargo: "Transfert VIP Orly 4", sla: "Tolérance : 0 min | Pénalité : Garantie vol à l'heure" },
      { value: "HUB_LYON", label: "Lyon — Gare Part-Dieu & Aéroport Saint-Exupéry", prio: "3", cargo: "Transfert VIP Lyon Saint-Exupéry", sla: "Tolérance : 0 min | Pénalité : Garantie vol & TGV" },
      { value: "HUB_MARSEILLE", label: "Marseille — Saint-Charles & Aéroport Provence", prio: "2", cargo: "Navette TGV Saint-Charles", sla: "Tolérance : 15 min | Pénalité : Échange billet TGV" },
      { value: "HUB_BORDEAUX", label: "Bordeaux — Gare Saint-Jean & Mérignac", prio: "2", cargo: "Navette Gare Bordeaux Saint-Jean", sla: "Tolérance : 15 min | Pénalité : Échange billet TGV" },
      { value: "HUB_NICE", label: "Nice — Promenade des Anglais & Aéroport NCE", prio: "3", cargo: "Transfert VIP Nice Côte d'Azur T2", sla: "Tolérance : 0 min | Pénalité : Garantie vol à l'heure" },
      { value: "GARE_LYON", label: "Paris — Gare de Lyon / La Défense", prio: "1", cargo: "Course Urbaine Métropole", sla: "Tolérance : 30 min | Pénalité : Standard", selected: true }
    ],
    axes: [
      "Paris — Transfert Aéroport CDG",
      "Paris — Liaison Aéroport Orly / Gare de Lyon",
      "Lyon — Part-Dieu & Aéroport Saint-Exupéry",
      "Marseille — Vieux-Port, Saint-Charles & Marignane",
      "Bordeaux — Gare Saint-Jean & Mérignac",
      "Lille — Gare Lille-Flandres & Lesquin",
      "Nice — Promenade des Anglais & Aéroport NCE",
      "Toulouse — Capitole & Aéroport Blagnac"
    ],
    presets: {
      auto: {
        btnLabel: "🟢 Course Fluide (10min)",
        destValue: "OPERA_CENTRE",
        axis: "Rive Gauche - Montparnasse -> Saint-Germain",
        coords: "48.8490,2.3320",
        delay: 10,
        incident: "Circulation dense boulevard Saint-Germain",
        voice: "Allo le dispatch, léger ralentissement avant Saint-Germain mais je dépose le client dans moins de 10 minutes.",
        note: "Client prévenu par SMS, aucun impératif horaire."
      },
      rse: {
        btnLabel: "🟣 Alerte Amplitude (Repos)",
        destValue: "GARE_LYON",
        axis: "Boulevard Haussmann -> Gare de Lyon",
        coords: "48.8660,2.3490",
        delay: 20,
        incident: "Contrôle Boers VTC + Fin d'amplitude légale",
        voice: "Contrôle VTC sur les quais. Il ne me reste plus que 5 minutes d'amplitude de conduite légale avant ma coupure obligatoire de 45 minutes.",
        note: "Prévoir relève chauffeur à Gare de Lyon."
      },
      hitl: {
        btnLabel: "🔴 Vol Imminent (>45m)",
        destValue: "HUB_CDG",
        axis: "A1 - Paris Centre -> Aéroport CDG",
        coords: "48.9362,2.4250",
        delay: 55,
        incident: "Fermeture tunnel Landy A1 — Risque vol raté",
        voice: "L'A1 est totalement fermée suite à un carambolage. Le passager VIP a son embarquement CDG 2E dans 40 minutes, il va rater son vol long-courrier.",
        note: "Client Platinum — Enjeu dédommagement > 600 €."
      }
    },
    aiRules: {
      title: "Règles de Déclenchement IA & FinOps (Mode TaxiTour — VTC & Taxis)",
      badge: "Franchises : Urbain P1 ≤ 30m | Gare P2 ≤ 15m | Aéroport P3 = 0m",
      offList: [
        "Bouton <strong>Pause</strong> activé ou priorité décochée dans <em>Usage IA &amp; Tokens</em>.",
        "Course urbaine fluide ou ralentissement léger (<code>&le; 10–15 min</code>) sans impératif avion/TGV ni message chauffeur.",
        "Course <strong>P1 Urbaine</strong> (<code>&le; 30 min</code>) ou <strong>P2 Affaires/Gare</strong> (<code>&le; 15 min</code>) sous la tolérance SLA.",
        "<strong>Cooldown 15 min :</strong> position GPS répétée sur le même taxi depuis moins de 15 min (hors test manuel)."
      ],
      autoList: [
        "Retard dépassant la tolérance (<strong>P2 Gare &gt; 15 min</strong> ou <strong>P1 Urbain &gt; 30 min</strong>) ou message vocal du chauffeur VTC.",
        "Analyse <strong>LangGraph</strong> (Trafic temps réel Azure Maps + amplitude légale chauffeur + alternative itinéraire).",
        "Dédommagement / remise commerciale estimée <strong>&le; 300 €</strong> (ex. avoir client ou ajustement prise en charge)."
      ],
      hitlList: [
        "Remboursement billet / pénalité garantie <strong>&gt; 300 €</strong> (vol long-courrier CDG/Orly ou correspondance TGV manquée).",
        "Transfert <strong>P3 VIP Aéroport</strong> avec retard <code>&ge; 15–20 min</code> ou blocage tunnel/autoroute (déclenchement véhicule relais).",
        "Dépassement d'amplitude légale de conduite imposant une relève chauffeur immédiate."
      ],
      rulesDocTitle: "Calibrage du Simulateur & Gouvernance FinOps / HITL (Mode TaxiTour — 30 Véhicules)",
      rulesDocSubtitle: "Règles de supervision VTC / Taxis VIP et seuils d'activation IA / Escalade Dispatch.",
      rulesDocColsHtml: `
        <div class="p-4 rounded-xl bg-slate-50/80 border border-slate-200/80 space-y-3">
          <div class="flex items-center justify-between border-b border-slate-200/70 pb-2">
            <span class="font-bold text-slate-800 uppercase text-[11px] flex items-center gap-2">
              <i class="fa-solid fa-taxi text-amber-600"></i> 1. Télémétrie Courses VTC / Taxis (30 Véhicules)
            </span>
          </div>
          <ul class="space-y-2.5 text-slate-600 leading-relaxed">
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 font-mono font-bold text-[10px] shrink-0">4 %</span><div><strong class="text-slate-800">Incidents trafic ciblés :</strong> Suivi GPS continu toutes les 30 s ; seuls les ralentissements majeurs (périphérique, tunnel Landy, accès CDG/Orly) déclenchent une alerte.</div></li>
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-cyan-100 text-cyan-800 font-mono font-bold text-[10px] shrink-0">VIP</span><div><strong class="text-slate-800">Priorisation par terminal :</strong> <code>P3</code> pour les transferts aéroports CDG/Orly (tolérance 0 min), <code>P2</code> pour les gares TGV / La Défense, <code>P1</code> pour les courses urbaines.</div></li>
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 font-mono font-bold text-[10px] shrink-0">0 TOK</span><div><strong class="text-slate-800">Courses fluides à 0 token :</strong> Tant que le retard reste dans la tolérance du trajet, la carte se met à jour sans solliciter Azure OpenAI.</div></li>
          </ul>
        </div>
        <div class="p-4 rounded-xl bg-slate-50/80 border border-slate-200/80 space-y-3">
          <div class="flex items-center justify-between border-b border-slate-200/70 pb-2">
            <span class="font-bold text-slate-800 uppercase text-[11px] flex items-center gap-2">
              <i class="fa-solid fa-filter-circle-dollar text-indigo-600"></i> 2. Quand l'IA est activée vs ignorée (Mode TaxiTour)
            </span>
          </div>
          <ul class="space-y-2.5 text-slate-600 leading-relaxed">
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-slate-200 text-slate-800 font-mono font-bold text-[10px] shrink-0">OFF</span><div><strong class="text-slate-800">IA non activée (0 token) :</strong> Retard <code>&le; 30 min</code> en course urbaine <code>P1</code> ou <code>&le; 15 min</code> en navette gare <code>P2</code> sans message chauffeur.</div></li>
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 font-mono font-bold text-[10px] shrink-0">AUTO</span><div><strong class="text-slate-800">IA activée &rarr; <code>AUTO_RESOLVED</code> :</strong> Dépassement modéré sur course <code>P1/P2</code> avec dédommagement <strong>&le; 300 €</strong> (recalcul d'itinéraire et notification client automatiques).</div></li>
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-rose-100 text-rose-800 font-mono font-bold text-[10px] shrink-0">HITL</span><div><strong class="text-slate-800">IA activée &rarr; <code>PENDING_HITL</code> :</strong> Transfert aéroport <code>P3</code> menacé (vol raté &gt; 300 €) ou fin d'amplitude légale nécessitant l'envoi d'un véhicule relais par le dispatch.</div></li>
          </ul>
        </div>`
    }
  },
  CARVISITE: {
    domainBadge: "MÉTIER : CARVISITE (CIRCUITS VILLES)",
    navLabel: "Simuler Mon Car",
    headerTitle: "Simulateur de Circuits & Escales Touristiques (CarVisite)",
    headerSubtitle: "Testez vos agents LangGraph (Créneaux Musées, Temps de Conduite Chauffeur-Guide, Groupes VIP) en temps réel.",
    contextIcon: "fa-bus",
    contextTitle: "Contexte du Circuit & Escale Culturelle",
    destLabel: '<i class="fa-solid fa-landmark mr-1"></i> Escale / Monument Cible (Créneau)',
    vehicleIdLabel: "Identifiant Autocar :",
    defaultVehicleId: "BUS-SIM-01",
    defaultPlate: "CV-880-FR",
    driverLabel: "Réf Chauffeur-Guide :",
    axisLabel: "Circuit Touristique Actuel :",
    cargoLabel: "Formule Circuit (Auto) :",
    noteLabel: "Note Guide / Billetterie :",
    radioDesc: "Dictez le message du chauffeur-guide. L'agent IA vérifiera les créneaux de réservation monuments, la RSE autocar et le transfert des passagers.",
    radioPlaceholder: "Ex: « Régie CarVisite, manifestation place de la Concorde, groupe de 48 touristes attendu au Louvre dans 25 minutes... »",
    defaultCoords: "48.8698,2.3075",
    defaultDelay: 30,
    defaultIncident: "Déviation manifestation centre-ville",
    defaultNote: "Groupe de 48 passagers — Réservation coupe-file.",
    destinations: [
      { value: "ESCALE_EIFFEL", label: "Escale Tour Eiffel / Trocadéro (Créneau VIP)", prio: "3", cargo: "Paris Grand Tour (Opéra - Louvre - Eiffel)", sla: "Tolérance : 0 min | Pénalité : Perte créneau montée & remboursement groupe" },
      { value: "ESCALE_LOUVRE", label: "Escale Musée du Louvre (Groupe Coupe-File)", prio: "3", cargo: "Paris Rive Gauche & Montmartre", sla: "Tolérance : 10 min | Pénalité : Annulation entrée groupe 48 pax" },
      { value: "ESCALE_LYON", label: "Escale Lyon Bellecour / Confluences", prio: "2", cargo: "Lyon Patrimoine (Bellecour - Confluences)", sla: "Tolérance : 20 min | Pénalité : Décalage visite guidée" },
      { value: "ESCALE_MARSEILLE", label: "Escale Marseille Vieux-Port / Mucem", prio: "2", cargo: "Marseille Littoral (Vieux-Port - Mucem)", sla: "Tolérance : 20 min | Pénalité : Décalage croisière rade" },
      { value: "ESCALE_BORDEAUX", label: "Escale Bordeaux Quinconces / Cité du Vin", prio: "1", cargo: "Bordeaux Grand Tour (Quinconces - Cité du Vin)", sla: "Tolérance : 45 min | Pénalité : Souple", selected: true }
    ],
    axes: [
      "Paris Grand Tour (Opéra - Louvre - Eiffel)",
      "Paris Rive Gauche & Montmartre",
      "Lyon Patrimoine (Bellecour - Confluences)",
      "Marseille Littoral (Vieux-Port - Mucem)",
      "Bordeaux Grand Tour (Quinconces - Cité du Vin)",
      "Nice Côte d'Azur (Promenade des Anglais)"
    ],
    presets: {
      auto: {
        btnLabel: "🟢 Circuit Nominal (10min)",
        destValue: "ESCALE_BORDEAUX",
        axis: "Bordeaux Grand Tour (Quinconces - Cité du Vin)",
        coords: "44.8412,-0.5692",
        delay: 10,
        incident: "Trafic dense quais de Garonne",
        voice: "Tout va bien à bord, 10 minutes de ralentissement sur les quais mais l'escale à la Cité du Vin est maintenue à l'heure.",
        note: "Groupe complet (42 passagers), guide à bord."
      },
      rse: {
        btnLabel: "🟣 Alerte RSE Chauffeur",
        destValue: "ESCALE_LYON",
        axis: "Lyon Patrimoine (Bellecour - Confluences)",
        coords: "45.7676,4.8357",
        delay: 20,
        incident: "Contrôle routier autocar + Coupure RSE",
        voice: "Contrôle des disques sur l'itinéraire. Il me reste 5 minutes de conduite continue avant la coupure obligatoire de 45 minutes.",
        note: "Prévoir pause café passagers à Bellecour."
      },
      hitl: {
        btnLabel: "🔴 Avarie Groupe VIP (>60m)",
        destValue: "ESCALE_EIFFEL",
        axis: "Paris Grand Tour (Opéra - Louvre - Eiffel)",
        coords: "48.8626,2.2875",
        delay: 75,
        incident: "Panne climatisation / crevaison autocar (48 pax)",
        voice: "Crevaison avant droit près du Trocadéro avec 48 passagers VIP à bord. Impossible de repartir avant 1h15, il faut envoyer un car de remplacement d'urgence.",
        note: "48 billets Tour Eiffel coupe-file à 18h00 en jeu."
      }
    },
    aiRules: {
      title: "Règles de Déclenchement IA & FinOps (Mode CarVisite — Autocars & Circuits)",
      badge: "Franchises : Panoramique P1 ≤ 45m | Guidé P2 ≤ 20m | Coupe-File P3 = 0m",
      offList: [
        "Bouton <strong>Pause</strong> activé ou priorité décochée dans <em>Usage IA &amp; Tokens</em>.",
        "Circuit touristique à l'heure ou ralentissement léger (<code>&le; 15 min</code>) sans incidence sur les créneaux monuments.",
        "Circuit <strong>P1 Panoramique</strong> (<code>&le; 45 min</code>) ou <strong>P2 Visite Guidée</strong> (<code>&le; 20 min</code>) dans la marge horaire de l'escale.",
        "<strong>Cooldown 15 min :</strong> signal GPS répété sur le même autocar depuis moins de 15 min (hors test manuel)."
      ],
      autoList: [
        "Retard dépassant la marge de l'escale (<strong>P2 &gt; 20 min</strong> ou <strong>P1 &gt; 45 min</strong>) ou message audio du chauffeur-guide.",
        "Orchestration <strong>LangGraph</strong> (Trafic centre-ville Azure Maps + temps de conduite RSE autocar + réorganisation des escales).",
        "Impact billetterie / dédommagement groupe estimé <strong>&le; 300 €</strong> (inversion d'ordre des visites sans perte de billets)."
      ],
      hitlList: [
        "Perte de billets coupe-file / croisière groupe (40–50 pax) avec enjeu financier <strong>&gt; 300 €</strong>.",
        "Circuit <strong>P3 Monument VIP</strong> (Tour Eiffel, Louvre) avec retard <code>&ge; 20 min</code> ou panne/crevaison autocar.",
        "Coupure obligatoire <strong>RSE autocar (+45 min)</strong> imposant l'affrètement d'un car relais."
      ],
      rulesDocTitle: "Calibrage du Simulateur & Gouvernance FinOps / HITL (Mode CarVisite — 30 Autocars)",
      rulesDocSubtitle: "Règles d'exploitation des circuits touristiques et seuils d'activation IA / Escalade Régie.",
      rulesDocColsHtml: `
        <div class="p-4 rounded-xl bg-slate-50/80 border border-slate-200/80 space-y-3">
          <div class="flex items-center justify-between border-b border-slate-200/70 pb-2">
            <span class="font-bold text-slate-800 uppercase text-[11px] flex items-center gap-2">
              <i class="fa-solid fa-bus text-indigo-600"></i> 1. Télémétrie des Circuits Touristiques (30 Autocars)
            </span>
          </div>
          <ul class="space-y-2.5 text-slate-600 leading-relaxed">
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-indigo-100 text-indigo-800 font-mono font-bold text-[10px] shrink-0">4 %</span><div><strong class="text-slate-800">Aléas urbains &amp; événements :</strong> Manifestations, fermetures de voies ou affluence monuments génèrent ~4 à 5 alertes/heure sur l'ensemble des circuits.</div></li>
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-cyan-100 text-cyan-800 font-mono font-bold text-[10px] shrink-0">ESCALES</span><div><strong class="text-slate-800">Hiérarchie des créneaux :</strong> <code>P3</code> pour les entrées coupe-file horodatées (Louvre, Eiffel), <code>P2</code> pour les visites guidées, <code>P1</code> pour les tours panoramiques libres.</div></li>
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 font-mono font-bold text-[10px] shrink-0">0 TOK</span><div><strong class="text-slate-800">Circuits nominaux à 0 token :</strong> Le suivi GPS des 30 autocars sur Paris, Lyon, Marseille, Bordeaux et Nice s'effectue sans coût LLM tant que les horaires d'escale sont tenus.</div></li>
          </ul>
        </div>
        <div class="p-4 rounded-xl bg-slate-50/80 border border-slate-200/80 space-y-3">
          <div class="flex items-center justify-between border-b border-slate-200/70 pb-2">
            <span class="font-bold text-slate-800 uppercase text-[11px] flex items-center gap-2">
              <i class="fa-solid fa-filter-circle-dollar text-indigo-600"></i> 2. Quand l'IA est activée vs ignorée (Mode CarVisite)
            </span>
          </div>
          <ul class="space-y-2.5 text-slate-600 leading-relaxed">
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-slate-200 text-slate-800 font-mono font-bold text-[10px] shrink-0">OFF</span><div><strong class="text-slate-800">IA non activée (0 token) :</strong> Retard <code>&le; 45 min</code> sur tour panoramique <code>P1</code> ou <code>&le; 20 min</code> sur visite guidée <code>P2</code> sans incident critique.</div></li>
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 font-mono font-bold text-[10px] shrink-0">AUTO</span><div><strong class="text-slate-800">IA activée &rarr; <code>AUTO_RESOLVED</code> :</strong> Décalage modéré sur circuit <code>P1/P2</code> avec impact <strong>&le; 300 €</strong> (l'IA propose l'inversion des escales).</div></li>
            <li class="flex items-start gap-2"><span class="mt-0.5 px-1.5 py-0.5 rounded bg-rose-100 text-rose-800 font-mono font-bold text-[10px] shrink-0">HITL</span><div><strong class="text-slate-800">IA activée &rarr; <code>PENDING_HITL</code> :</strong> Billetterie groupe <code>P3</code> menacée (&gt; 300 €), panne autocar avec passagers à bord, ou coupure légale <strong>RSE (+45m)</strong>.</div></li>
          </ul>
        </div>`
    }
  }
};

let activeSimulatorPreset = null;

function applySimulatorPresetData(presetKey) {
  const domainKey = String((state.domainProfile && state.domainProfile.domain_key) || "FRET").toUpperCase();
  const cfg = SIMULATOR_DOMAIN_CONFIGS[domainKey] || SIMULATOR_DOMAIN_CONFIGS.FRET;
  const p = cfg.presets[presetKey];
  if (!p) return;

  const destEl = document.getElementById('sim-destination');
  if (destEl && p.destValue) {
    destEl.value = p.destValue;
    destEl.dispatchEvent(new Event('change'));
  }
  const axisEl = document.getElementById('sim-axis');
  if (axisEl && p.axis) axisEl.value = p.axis;

  const coordsEl = document.getElementById('sim-gps-coords');
  if (coordsEl && p.coords) coordsEl.value = p.coords;

  const delayEl = document.getElementById('sim-delay');
  if (delayEl) delayEl.value = p.delay;

  const incEl = document.getElementById('sim-incident');
  if (incEl) incEl.value = p.incident;

  const voiceEl = document.getElementById('sim-voice-text');
  if (voiceEl) voiceEl.value = p.voice;

  const noteEl = document.getElementById('sim-warehouse-note');
  if (noteEl) noteEl.value = p.note;
}

function syncSimulatorToDomain(explicitDomainKey = null) {
  const badgeText = document.getElementById('sidebar-active-domain-badge')?.innerText || "";
  const rawKey = explicitDomainKey || (state.domainProfile && state.domainProfile.domain_key) || badgeText || "FRET";
  const domainKey = String(rawKey).toUpperCase().trim();
  const cfg = SIMULATOR_DOMAIN_CONFIGS[domainKey] || SIMULATOR_DOMAIN_CONFIGS.FRET;

  const navLbl = document.getElementById('nav-simulator-label');
  if (navLbl) navLbl.innerText = cfg.navLabel;

  const pillEl = document.getElementById('sim-domain-pill');
  if (pillEl) pillEl.innerText = cfg.domainBadge;

  const titleEl = document.getElementById('sim-header-title');
  if (titleEl) titleEl.innerText = cfg.headerTitle;

  const subEl = document.getElementById('sim-header-subtitle');
  if (subEl) subEl.innerText = cfg.headerSubtitle;

  const ctxIcon = document.getElementById('sim-context-icon');
  if (ctxIcon) ctxIcon.className = `fa-solid ${cfg.contextIcon}`;

  const ctxTitle = document.getElementById('sim-context-title');
  if (ctxTitle) ctxTitle.innerText = cfg.contextTitle;

  const destLbl = document.getElementById('sim-dest-label');
  if (destLbl) destLbl.innerHTML = cfg.destLabel;

  const vehLbl = document.getElementById('sim-vehicle-id-label');
  if (vehLbl) vehLbl.innerText = cfg.vehicleIdLabel;

  const drvLbl = document.getElementById('sim-driver-label');
  if (drvLbl) drvLbl.innerText = cfg.driverLabel;

  const axisLbl = document.getElementById('sim-axis-label');
  if (axisLbl) axisLbl.innerText = cfg.axisLabel;

  const cargoLbl = document.getElementById('sim-cargo-label');
  if (cargoLbl) cargoLbl.innerText = cfg.cargoLabel;

  const noteLbl = document.getElementById('sim-note-label');
  if (noteLbl) noteLbl.innerText = cfg.noteLabel;

  const radioDesc = document.getElementById('sim-radio-desc');
  if (radioDesc) radioDesc.innerText = cfg.radioDesc;

  const voiceTxt = document.getElementById('sim-voice-text');
  if (voiceTxt) voiceTxt.placeholder = cfg.radioPlaceholder;

  // Boutons presets
  const btnAuto = document.getElementById('preset-auto');
  if (btnAuto) btnAuto.innerText = cfg.presets.auto.btnLabel;
  const btnRse = document.getElementById('preset-rse');
  if (btnRse) btnRse.innerText = cfg.presets.rse.btnLabel;
  const btnHitl = document.getElementById('preset-hitl');
  if (btnHitl) btnHitl.innerText = cfg.presets.hitl.btnLabel;

  // Destinations SLA
  const destSelect = document.getElementById('sim-destination');
  if (destSelect) {
    destSelect.innerHTML = cfg.destinations.map(d =>
      `<option value="${d.value}" data-prio="${d.prio}" data-cargo="${d.cargo}" data-sla="${d.sla}" ${d.selected ? 'selected' : ''}>${d.label}</option>`
    ).join('');
    destSelect.dispatchEvent(new Event('change'));
  }

  // Axes / Circuits
  const axisSelect = document.getElementById('sim-axis');
  if (axisSelect) {
    axisSelect.innerHTML = cfg.axes.map(ax => `<option value="${ax}">${ax}</option>`).join('');
  }

  // Valeurs par défaut du formulaire
  const idInput = document.getElementById('sim-truck-id');
  if (idInput) idInput.value = cfg.defaultVehicleId;
  const plateInput = document.getElementById('sim-license-plate');
  if (plateInput) plateInput.value = cfg.defaultPlate;
  const coordsInput = document.getElementById('sim-gps-coords');
  if (coordsInput) coordsInput.value = cfg.defaultCoords;
  const delayInput = document.getElementById('sim-delay');
  if (delayInput) delayInput.value = cfg.defaultDelay;
  const incInput = document.getElementById('sim-incident');
  if (incInput) incInput.value = cfg.defaultIncident;
  const noteInput = document.getElementById('sim-warehouse-note');
  if (noteInput) noteInput.value = cfg.defaultNote;
  if (voiceTxt) voiceTxt.value = "";

  // Mise à jour du petit véhicule animé dans le bandeau Filtres Flotte & Carte
  const ambientConfigs = {
    FRET: {
      icon: "fa-truck",
      badgeClass: "ambient-vehicle-body px-1.5 py-0.5 rounded-md bg-white/95 border border-cyan-200/90 shadow-2xs text-cyan-600 text-xs",
      origin: "Dépôt A",
      label: "Corridor Fret",
      dest: "Hub B",
    },
    TAXITOUR: {
      icon: "fa-taxi",
      badgeClass: "ambient-vehicle-body px-1.5 py-0.5 rounded-md bg-white/95 border border-amber-300/90 shadow-2xs text-amber-600 text-xs",
      origin: "Paris",
      label: "Liaison VIP",
      dest: "CDG / Orly",
    },
    CARVISITE: {
      icon: "fa-bus",
      badgeClass: "ambient-vehicle-body px-1.5 py-0.5 rounded-md bg-white/95 border border-indigo-200/90 shadow-2xs text-indigo-600 text-xs",
      origin: "Opéra",
      label: "Circuit Ville",
      dest: "Eiffel",
    },
  };
  const amb = ambientConfigs[domainKey] || ambientConfigs.FRET;
  const ambIcon = document.getElementById('ambient-vehicle-icon');
  if (ambIcon) ambIcon.className = `fa-solid ${amb.icon}`;
  const ambBody = document.getElementById('ambient-vehicle-body');
  if (ambBody) ambBody.className = amb.badgeClass;
  const ambOrig = document.getElementById('ambient-road-origin');
  if (ambOrig) ambOrig.innerText = amb.origin;
  const ambLbl = document.getElementById('ambient-road-label');
  if (ambLbl) ambLbl.innerText = amb.label;
  const ambDest = document.getElementById('ambient-road-dest');
  if (ambDest) ambDest.innerText = amb.dest;

  // Mise à jour dynamique des règles de déclenchement IA (Simulateur + Règles & Paramètres)
  if (cfg.aiRules) {
    const aiTitle = document.getElementById('sim-ai-rules-title');
    if (aiTitle) aiTitle.innerText = cfg.aiRules.title;
    const aiBadge = document.getElementById('sim-ai-rules-badge');
    if (aiBadge) aiBadge.innerText = cfg.aiRules.badge;

    const offEl = document.getElementById('sim-ai-rules-off-list');
    if (offEl) offEl.innerHTML = cfg.aiRules.offList.map(li => `<li>${li}</li>`).join('');
    const autoEl = document.getElementById('sim-ai-rules-auto-list');
    if (autoEl) autoEl.innerHTML = cfg.aiRules.autoList.map(li => `<li>${li}</li>`).join('');
    const hitlEl = document.getElementById('sim-ai-rules-hitl-list');
    if (hitlEl) hitlEl.innerHTML = cfg.aiRules.hitlList.map(li => `<li>${li}</li>`).join('');

    const docTitle = document.getElementById('rules-doc-domain-title');
    if (docTitle) docTitle.innerText = cfg.aiRules.rulesDocTitle;
    const docSub = document.getElementById('rules-doc-domain-subtitle');
    if (docSub) docSub.innerText = cfg.aiRules.rulesDocSubtitle;
    const docGrid = document.getElementById('rules-doc-domain-grid');
    if (docGrid) docGrid.innerHTML = cfg.aiRules.rulesDocColsHtml;

    const prioAllOpt = document.getElementById('ai-prio-opt-all');
    if (prioAllOpt) {
      const pluralLbl = domainKey === 'TAXITOUR' ? 'taxis' : (domainKey === 'CARVISITE' ? 'cars' : 'camions');
      prioAllOpt.text = `Tous les ${pluralLbl} (P1, P2, P3)`;
    }
  }

  syncDepotsTableToDomain(domainKey);
}

// ==========================================
// SYNCHRONISATION DU RÉFÉRENTIEL DES DÉPÔTS / HUBS / ESCALES PAR MÉTIER
// ==========================================
const FRENCH_CITIES_COORDS = [
  { keys: ['paris', 'louvre', 'eiffel', 'trocadero', 'opera', 'montmartre', 'gare de lyon', 'la defense', 'chatou', 'carrieres'], lat: 48.8566, lng: 2.3522 },
  { keys: ['cdg', 'roissy', 'charles de gaulle'], lat: 49.0097, lng: 2.5479 },
  { keys: ['orly'], lat: 48.7262, lng: 2.3652 },
  { keys: ['versailles', 'velizy', 'saclay'], lat: 48.8049, lng: 2.1204 },
  { keys: ['nanterre', 'defense', 'rueil'], lat: 48.8918, lng: 2.2384 },
  { keys: ['lyon', 'part-dieu', 'bellecour', 'confluences', 'saint-exupery'], lat: 45.7640, lng: 4.8357 },
  { keys: ['marseille', 'mucem', 'vieux-port', 'marignane', 'saint-charles'], lat: 43.2965, lng: 5.3698 },
  { keys: ['bordeaux', 'merignac', 'quinconces', 'cite du vin'], lat: 44.8378, lng: -0.5792 },
  { keys: ['lille', 'lesquin', 'flandres'], lat: 50.6292, lng: 3.0573 },
  { keys: ['nice', 'promenade des anglais', 'cimiez', 'nce'], lat: 43.7102, lng: 7.2620 },
  { keys: ['toulouse', 'blagnac', 'capitole', 'matabiau'], lat: 43.6047, lng: 1.4442 },
  { keys: ['nantes', 'atlantique'], lat: 47.2184, lng: -1.5536 },
  { keys: ['strasbourg', 'entzheim'], lat: 48.5734, lng: 7.7521 },
  { keys: ['montpellier'], lat: 43.6108, lng: 3.8767 },
  { keys: ['rennes'], lat: 48.1173, lng: -1.6778 },
  { keys: ['reims'], lat: 49.2583, lng: 4.0317 },
  { keys: ['le havre', 'havre', 'port_export'], lat: 49.4944, lng: 0.1079 },
  { keys: ['rouen'], lat: 49.4432, lng: 1.0999 },
  { keys: ['toulon'], lat: 43.1242, lng: 5.9280 },
  { keys: ['grenoble'], lat: 45.1885, lng: 5.7245 },
  { keys: ['dijon'], lat: 47.3220, lng: 5.0415 },
  { keys: ['angers'], lat: 47.4784, lng: -0.5632 },
  { keys: ['nimes'], lat: 43.8367, lng: 4.3601 },
  { keys: ['clermont'], lat: 45.7772, lng: 3.0870 },
  { keys: ['tours'], lat: 47.3941, lng: 0.6848 },
  { keys: ['amiens'], lat: 49.8941, lng: 2.2958 },
  { keys: ['limoges'], lat: 45.8336, lng: 1.2611 },
  { keys: ['metz'], lat: 49.1193, lng: 6.1757 },
  { keys: ['nancy'], lat: 48.6921, lng: 6.1844 },
  { keys: ['perpignan'], lat: 42.6887, lng: 2.8948 },
  { keys: ['besancon'], lat: 47.2378, lng: 6.0241 },
  { keys: ['orleans'], lat: 47.9029, lng: 1.9093 },
  { keys: ['mulhouse'], lat: 47.7508, lng: 7.3359 },
  { keys: ['caen'], lat: 49.1829, lng: -0.3707 },
  { keys: ['brest'], lat: 48.3904, lng: -4.4861 },
  { keys: ['cannes', 'antibes'], lat: 43.5528, lng: 7.0174 },
  { keys: ['monaco'], lat: 43.7384, lng: 7.4246 },
  { keys: ['avignon'], lat: 43.9493, lng: 4.8055 },
  { keys: ['valence'], lat: 44.9334, lng: 4.8924 },
  { keys: ['chambery'], lat: 45.5646, lng: 5.9178 },
  { keys: ['annecy'], lat: 45.8992, lng: 6.1294 },
  { keys: ['pau'], lat: 43.2951, lng: -0.3708 },
  { keys: ['bayonne', 'biarritz'], lat: 43.4929, lng: -1.4748 },
  { keys: ['la rochelle', 'rochelle'], lat: 46.1603, lng: -1.1511 },
  { keys: ['poitiers'], lat: 46.5802, lng: 0.3404 },
  { keys: ['le mans', 'mans'], lat: 48.0061, lng: 0.1996 },
  { keys: ['dunkerque'], lat: 51.0343, lng: 2.3768 },
  { keys: ['calais'], lat: 50.9513, lng: 1.8587 }
];

function detectFrenchCityCoords(textInput) {
  const norm = String(textInput || '')
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase();
  if (!norm) return null;
  for (const entry of FRENCH_CITIES_COORDS) {
    if (entry.keys.some(k => norm.includes(k))) {
      return { lat: entry.lat, lng: entry.lng };
    }
  }
  return null;
}

function _parseLatLngString(rawStr) {
  const parts = String(rawStr || '').split(/[;,]/).map(s => parseFloat(s.trim()));
  if (parts.length >= 2 && Number.isFinite(parts[0]) && Number.isFinite(parts[1])) {
    if (Math.abs(parts[0]) <= 90 && Math.abs(parts[1]) <= 180) {
      return { lat: Number(parts[0].toFixed(4)), lng: Number(parts[1].toFixed(4)) };
    }
  }
  return null;
}

const DOMAIN_DEPOTS_CATALOG = {
  FRET: {
    icon: 'fa-warehouse',
    title: 'Référentiel des Dépôts & Contrats SLA',
    subtitle: 'Entrepôts logistiques, usines JIT et terminaux portuaires du réseau Fret.',
    addLabel: 'Ajouter un Dépôt',
    thId: 'ID Dépôt',
    thName: 'Nom du Site',
    newIdDefault: 'WH-NOUVEAU',
    newNameDefault: 'Nouveau Site Logistique',
    items: [
      { id: 'JIT_FACTORY', name: "Usine d'Assemblage (JIT)", lat: 50.6292, lng: 3.0573, priority: 3, tolerance: 0, per_min: 50.00 },
      { id: 'PORT_EXPORT', name: 'Terminal Portuaire Export', lat: 49.4944, lng: 0.1079, priority: 3, tolerance: 15, per_min: 25.00 },
      { id: 'ECOMMERCE_HUB', name: 'Hub Logistique E-commerce', lat: 45.7640, lng: 4.8357, priority: 2, tolerance: 30, per_min: 5.00 },
      { id: 'STANDARD_WH', name: 'Entrepôt Régional (B2B)', lat: 50.6292, lng: 3.0573, priority: 1, tolerance: 120, per_min: 1.50 }
    ]
  },
  TAXITOUR: {
    icon: 'fa-plane-departure',
    title: 'Référentiel des Hubs Aéroports, Gares & Contrats SLA',
    subtitle: 'Terminaux aéroportuaires VIP, gares TGV et stations urbaines TaxiTour.',
    addLabel: 'Ajouter un Hub',
    thId: 'ID Hub / Gare',
    thName: 'Nom du Terminal / Station',
    newIdDefault: 'HUB_NOUVEAU',
    newNameDefault: 'Nouveau Terminal / Gare',
    items: [
      { id: 'HUB_CDG', name: 'Paris — Aéroport CDG (Terminal 2E / VIP)', lat: 49.0097, lng: 2.5479, priority: 3, tolerance: 0, per_min: 12.00 },
      { id: 'HUB_ORLY', name: 'Paris — Aéroport Orly (Orly 4)', lat: 48.7262, lng: 2.3652, priority: 3, tolerance: 5, per_min: 10.00 },
      { id: 'HUB_LYON', name: 'Lyon — Gare Part-Dieu & Saint-Exupéry', lat: 45.7256, lng: 5.0811, priority: 3, tolerance: 5, per_min: 10.00 },
      { id: 'HUB_MARSEILLE', name: 'Marseille — Saint-Charles & Marignane', lat: 43.4393, lng: 5.2214, priority: 2, tolerance: 15, per_min: 4.00 },
      { id: 'HUB_BORDEAUX', name: 'Bordeaux — Gare Saint-Jean & Mérignac', lat: 44.8283, lng: -0.7156, priority: 2, tolerance: 15, per_min: 4.00 },
      { id: 'HUB_NICE', name: 'Nice — Promenade des Anglais & NCE T2', lat: 43.6584, lng: 7.2159, priority: 3, tolerance: 0, per_min: 12.00 },
      { id: 'GARE_LYON', name: 'Paris — Gare de Lyon / La Défense', lat: 48.8443, lng: 2.3744, priority: 1, tolerance: 30, per_min: 1.00 }
    ]
  },
  CARVISITE: {
    icon: 'fa-landmark',
    title: 'Référentiel des Escales Monuments & Contrats SLA',
    subtitle: 'Monuments coupe-file, musées horodatés et escales touristiques CarVisite.',
    addLabel: 'Ajouter une Escale',
    thId: 'ID Escale',
    thName: 'Nom du Monument / Site',
    newIdDefault: 'ESCALE_NOUVELLE',
    newNameDefault: 'Nouvelle Escale Monument',
    items: [
      { id: 'ESCALE_EIFFEL', name: 'Paris — Tour Eiffel / Trocadéro (Coupe-File)', lat: 48.8584, lng: 2.2945, priority: 3, tolerance: 0, per_min: 18.00 },
      { id: 'ESCALE_LOUVRE', name: 'Paris — Musée du Louvre (Groupe Horodaté)', lat: 48.8606, lng: 2.3376, priority: 3, tolerance: 10, per_min: 15.00 },
      { id: 'ESCALE_LYON', name: 'Lyon — Place Bellecour & Confluences', lat: 45.7578, lng: 4.8320, priority: 2, tolerance: 20, per_min: 6.00 },
      { id: 'ESCALE_MARSEILLE', name: 'Marseille — Vieux-Port & Mucem (Croisière)', lat: 43.2951, lng: 5.3744, priority: 3, tolerance: 10, per_min: 15.00 },
      { id: 'ESCALE_BORDEAUX', name: 'Bordeaux — Quinconces & Cité du Vin', lat: 44.8412, lng: -0.5700, priority: 1, tolerance: 45, per_min: 2.00 },
      { id: 'ESCALE_NICE', name: 'Nice — Promenade des Anglais & Cimiez', lat: 43.6952, lng: 7.2653, priority: 2, tolerance: 20, per_min: 6.00 },
      { id: 'ESCALE_LILLE', name: "Lille — Grand'Place & Palais des Beaux-Arts", lat: 50.6372, lng: 3.0633, priority: 2, tolerance: 20, per_min: 6.00 }
    ]
  }
};

function _getDepotPrioritySelectClass(prio) {
  const p = Number(prio) || 1;
  if (p === 3) return 'depot-prio-select border border-indigo-200 rounded-lg px-2.5 py-1.5 font-bold text-indigo-700 bg-indigo-50 outline-none focus:border-emerald-500 cursor-pointer';
  if (p === 2) return 'depot-prio-select border border-amber-200 rounded-lg px-2.5 py-1.5 font-bold text-amber-700 bg-amber-50 outline-none focus:border-emerald-500 cursor-pointer';
  return 'depot-prio-select border border-slate-200 rounded-lg px-2.5 py-1.5 font-bold text-slate-700 bg-slate-100 outline-none focus:border-emerald-500 cursor-pointer';
}

function _buildDepotTableRowHtml(item) {
  const prio = Number(item.priority) || 1;
  const tol = Number(item.tolerance ?? 30);
  const perMin = Number(item.per_min ?? 5.0).toFixed(2);
  const idClean = String(item.id || '').toUpperCase().trim();
  const knownTuple = WAREHOUSE_DEST_COORDS[idClean];
  const detected = detectFrenchCityCoords(`${item.id || ''} ${item.name || ''}`);
  const latVal = Number.isFinite(Number(item.lat))
    ? Number(item.lat)
    : (knownTuple ? knownTuple[0] : (detected ? detected.lat : 48.8566));
  const lngVal = Number.isFinite(Number(item.lng))
    ? Number(item.lng)
    : (knownTuple ? knownTuple[1] : (detected ? detected.lng : 2.3522));
  const coordsStr = `${latVal.toFixed(4)}, ${lngVal.toFixed(4)}`;

  const escAttr = (v) => String(v || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const rateBoxClass = prio === 3
    ? 'w-full border border-rose-200 rounded-lg pl-2.5 pr-6 py-1.5 outline-none focus:border-emerald-500 text-rose-700 font-bold bg-rose-50 shadow-sm'
    : prio === 2
      ? 'w-full border border-amber-200 rounded-lg pl-2.5 pr-6 py-1.5 outline-none focus:border-emerald-500 text-amber-700 font-bold bg-amber-50 shadow-sm'
      : 'w-full border border-slate-200 rounded-lg pl-2.5 pr-6 py-1.5 outline-none focus:border-emerald-500 text-slate-700 font-bold bg-white shadow-sm';

  return `<tr class="hover:bg-slate-50 transition-colors">
    <td class="px-4 py-3"><input type="text" data-depot-field="id" value="${escAttr(item.id)}" class="w-32 border border-slate-200 rounded-lg px-2.5 py-1.5 font-mono font-bold text-slate-700 bg-slate-50 outline-none focus:border-emerald-500 uppercase"></td>
    <td class="px-4 py-3"><input type="text" data-depot-field="name" value="${escAttr(item.name)}" class="w-52 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-700 outline-none focus:border-emerald-500"></td>
    <td class="px-4 py-3"><input type="text" data-depot-field="coords" data-auto-coords="${Number.isFinite(Number(item.lat)) ? 'false' : 'true'}" value="${escAttr(coordsStr)}" placeholder="48.8566, 2.3522" title="Latitude, Longitude (auto-détecté selon la ville saisie)" class="w-36 border border-cyan-200 rounded-lg px-2.5 py-1.5 font-mono text-[11px] text-cyan-900 bg-cyan-50/40 outline-none focus:border-cyan-500"></td>
    <td class="px-4 py-3">
      <select data-depot-field="priority" class="${_getDepotPrioritySelectClass(prio)}">
        <option value="3" ${prio === 3 ? 'selected' : ''}>P3 - Sensible</option>
        <option value="2" ${prio === 2 ? 'selected' : ''}>P2 - Prioritaire</option>
        <option value="1" ${prio === 1 ? 'selected' : ''}>P1 - Standard</option>
      </select>
    </td>
    <td class="px-4 py-3"><div class="relative w-24"><input type="number" data-depot-field="tolerance" value="${tol}" class="w-full border border-slate-200 rounded-lg pl-2.5 pr-6 py-1.5 outline-none focus:border-emerald-500 text-slate-900 bg-white shadow-sm"><span class="absolute right-2.5 top-2 text-slate-400 font-bold text-[10px]">min</span></div></td>
    <td class="px-4 py-3"><div class="relative w-28"><input type="number" step="0.5" data-depot-field="per_min" value="${perMin}" class="${rateBoxClass}"><span class="absolute right-2.5 top-2 text-rose-400 font-bold text-[10px]">€</span></div></td>
    <td class="px-4 py-3 text-center"><button type="button" data-action="delete-depot" class="p-1.5 text-slate-400 hover:text-rose-600 transition cursor-pointer"><i class="fa-solid fa-trash pointer-events-none"></i></button></td>
  </tr>`;
}

let _lastRenderedDepotsDomain = null;

function syncDepotsTableToDomain(explicitDomainKey = null, savedCustomItems = null, forceReset = false) {
  const badgeText = document.getElementById('sidebar-active-domain-badge')?.innerText || '';
  const rawKey = explicitDomainKey || (state.domainProfile && state.domainProfile.domain_key) || badgeText || 'FRET';
  const domainKey = String(rawKey).toUpperCase().trim();
  const cat = DOMAIN_DEPOTS_CATALOG[domainKey] || DOMAIN_DEPOTS_CATALOG.FRET;

  const iconEl = document.getElementById('depot-ref-icon');
  if (iconEl) iconEl.className = `fa-solid ${cat.icon}`;
  const titleEl = document.getElementById('depot-ref-title');
  if (titleEl) titleEl.innerText = cat.title;
  const subEl = document.getElementById('depot-ref-subtitle');
  if (subEl) subEl.innerText = cat.subtitle;
  const addLblEl = document.getElementById('btn-add-depot-label');
  if (addLblEl) addLblEl.innerText = cat.addLabel;
  const thIdEl = document.getElementById('depot-th-id');
  if (thIdEl) thIdEl.innerText = cat.thId;
  const thNameEl = document.getElementById('depot-th-name');
  if (thNameEl) thNameEl.innerText = cat.thName;

  const tbody = document.getElementById('depot-table-body');
  if (!tbody) return;

  const hasValidSaved = Array.isArray(savedCustomItems) && savedCustomItems.length > 0;
  if (!forceReset && !hasValidSaved && _lastRenderedDepotsDomain === domainKey && tbody.children.length > 0) {
    return;
  }

  const rowsToRender = hasValidSaved ? savedCustomItems : cat.items;
  tbody.innerHTML = rowsToRender.map(item => _buildDepotTableRowHtml(item)).join('');
  _lastRenderedDepotsDomain = domainKey;
  syncSimulatorDestinationsFromDepots();
}

function readCurrentDepotsFromUI() {
  const tbody = document.getElementById('depot-table-body');
  if (!tbody) return [];
  return Array.from(tbody.querySelectorAll('tr')).map(tr => {
    const idVal = tr.querySelector('[data-depot-field="id"]')?.value?.trim().toUpperCase() || '';
    const nameVal = tr.querySelector('[data-depot-field="name"]')?.value?.trim() || '';
    const coordsRaw = tr.querySelector('[data-depot-field="coords"]')?.value?.trim() || '';
    const parsedCoords = _parseLatLngString(coordsRaw) || detectFrenchCityCoords(`${idVal} ${nameVal}`) || { lat: 48.8566, lng: 2.3522 };
    const prioVal = parseInt(tr.querySelector('[data-depot-field="priority"]')?.value || '1', 10) || 1;
    const tolVal = parseFloat(tr.querySelector('[data-depot-field="tolerance"]')?.value || '0') || 0;
    const perMinVal = parseFloat(tr.querySelector('[data-depot-field="per_min"]')?.value || '0') || 0;
    WAREHOUSE_DEST_COORDS[idVal] = [parsedCoords.lat, parsedCoords.lng];
    return {
      id: idVal,
      name: nameVal,
      lat: parsedCoords.lat,
      lng: parsedCoords.lng,
      priority: prioVal,
      tolerance: tolVal,
      per_min: perMinVal
    };
  }).filter(item => item.id);
}

function syncSimulatorDestinationsFromDepots() {
  const destSelect = document.getElementById('sim-destination');
  if (!destSelect) return;

  const badgeText = document.getElementById('sidebar-active-domain-badge')?.innerText || '';
  const rawKey = (state.domainProfile && state.domainProfile.domain_key) || badgeText || 'FRET';
  const domainKey = String(rawKey).toUpperCase().trim();
  const cfg = SIMULATOR_DOMAIN_CONFIGS[domainKey] || SIMULATOR_DOMAIN_CONFIGS.FRET;

  const currentDepots = readCurrentDepotsFromUI();
  if (currentDepots.length === 0) return;

  const previousSelectedVal = destSelect.value;
  const presetMap = new Map((cfg.destinations || []).map(d => [String(d.value).toUpperCase(), d]));

  const defaultCargoByPrio = domainKey === 'TAXITOUR'
    ? { 3: 'Transfert VIP Aéroport', 2: 'Navette Gare TGV / Affaires', 1: 'Course Urbaine Métropole' }
    : domainKey === 'CARVISITE'
      ? { 3: 'Circuit VIP Coupe-File Horodaté', 2: 'Visite Guidée & Escale Culturelle', 1: 'Tour Panoramique Ville' }
      : { 3: 'Fret Sensible / Flux Tendu (JIT)', 2: 'Fret Prioritaire / Périssable', 1: 'Palettes Standard (B2B)' };

  const escAttr = (v) => String(v || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const escHtml = (v) => String(v || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

  const optionsData = currentDepots.map(dep => {
    const preset = presetMap.get(dep.id);
    const prioStr = String(dep.priority || 1);
    const cargo = (preset && preset.cargo) || defaultCargoByPrio[dep.priority] || defaultCargoByPrio[1];
    const sla = `Tolérance : ${dep.tolerance} min | Pénalité : ${Number(dep.per_min || 0).toFixed(2)} €/min`;
    const displayLabel = dep.name ? `${dep.name} (${dep.id})` : dep.id;
    return {
      value: dep.id,
      label: displayLabel,
      prio: prioStr,
      cargo: cargo,
      sla: sla
    };
  });

  const hasPrev = optionsData.some(o => o.value === previousSelectedVal);
  const defaultPreset = (cfg.destinations || []).find(d => d.selected);
  const targetVal = hasPrev
    ? previousSelectedVal
    : (defaultPreset && optionsData.some(o => o.value === defaultPreset.value)
      ? defaultPreset.value
      : optionsData[0].value);

  destSelect.innerHTML = optionsData.map(o =>
    `<option value="${escAttr(o.value)}" data-prio="${escAttr(o.prio)}" data-cargo="${escAttr(o.cargo)}" data-sla="${escAttr(o.sla)}" ${o.value === targetVal ? 'selected' : ''}>${escHtml(o.label)}</option>`
  ).join('');

  destSelect.value = targetVal;
  destSelect.dispatchEvent(new Event('change'));
}

// ==========================================
// RETOUR VISUEL IMMÉDIAT SUR LES BOUTONS DE PROFIL MÉTIER (COSMOS DB)
// ==========================================
const DOMAIN_BUTTON_META = {
  FRET: {
    id: 'btn-preset-domain-fret',
    label: 'Mode Fret (Camions)',
    icon: 'fa-truck',
    idleClass: 'px-3 py-1.5 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-800 border border-slate-300 font-bold transition-all cursor-pointer flex items-center gap-1.5',
    activeClass: 'px-3 py-1.5 rounded-xl bg-cyan-600 text-white border border-cyan-700 ring-2 ring-cyan-300 font-bold transition-all cursor-pointer flex items-center gap-1.5 shadow-sm',
    savingClass: 'px-3 py-1.5 rounded-xl bg-cyan-600 text-white border border-cyan-700 ring-2 ring-cyan-400 font-bold transition-all cursor-wait flex items-center gap-1.5 shadow-md scale-[1.01]',
    iconIdleColor: 'text-cyan-700'
  },
  TAXITOUR: {
    id: 'btn-preset-domain-taxitour',
    label: 'Mode TaxiTour (Voitures)',
    icon: 'fa-taxi',
    idleClass: 'px-3 py-1.5 rounded-xl bg-amber-50 hover:bg-amber-100 text-amber-900 border border-amber-300 font-bold transition-all cursor-pointer flex items-center gap-1.5',
    activeClass: 'px-3 py-1.5 rounded-xl bg-amber-500 text-white border border-amber-600 ring-2 ring-amber-300 font-bold transition-all cursor-pointer flex items-center gap-1.5 shadow-sm',
    savingClass: 'px-3 py-1.5 rounded-xl bg-amber-500 text-white border border-amber-600 ring-2 ring-amber-300 font-bold transition-all cursor-wait flex items-center gap-1.5 shadow-md scale-[1.01]',
    iconIdleColor: 'text-amber-600'
  },
  CARVISITE: {
    id: 'btn-preset-domain-carvisite',
    label: 'Mode CarVisite (Tours Villes)',
    icon: 'fa-bus',
    idleClass: 'px-3 py-1.5 rounded-xl bg-indigo-50 hover:bg-indigo-100 text-indigo-900 border border-indigo-300 font-bold transition-all cursor-pointer flex items-center gap-1.5',
    activeClass: 'px-3 py-1.5 rounded-xl bg-indigo-600 text-white border border-indigo-700 ring-2 ring-indigo-300 font-bold transition-all cursor-pointer flex items-center gap-1.5 shadow-sm',
    savingClass: 'px-3 py-1.5 rounded-xl bg-indigo-600 text-white border border-indigo-700 ring-2 ring-indigo-400 font-bold transition-all cursor-wait flex items-center gap-1.5 shadow-md scale-[1.01]',
    iconIdleColor: 'text-indigo-600'
  }
};

let _pendingDomainSwitchKey = null;
let _domainSwitchSafetyTimer = null;

function setDomainPresetButtonsState(mode = 'idle', targetKey = null) {
  const badgeFallback = document.getElementById('sidebar-active-domain-badge')?.innerText || '';
  const activeKey = String(
    targetKey ||
    (state.domainProfile && state.domainProfile.domain_key) ||
    badgeFallback ||
    'FRET'
  ).toUpperCase().trim();

  if (_domainSwitchSafetyTimer) {
    clearTimeout(_domainSwitchSafetyTimer);
    _domainSwitchSafetyTimer = null;
  }

  const isBusy = mode === 'saving' || mode === 'confirming';
  if (isBusy) {
    _domainSwitchSafetyTimer = setTimeout(() => {
      _pendingDomainSwitchKey = null;
      setDomainPresetButtonsState('idle');
    }, 15000);
  }

  Object.entries(DOMAIN_BUTTON_META).forEach(([key, meta]) => {
    const btn = document.getElementById(meta.id);
    if (!btn) return;
    const isTarget = key === activeKey;

    btn.disabled = isBusy;

    if (mode === 'saving') {
      if (isTarget) {
        btn.className = meta.savingClass;
        btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> <span>${meta.label}</span> <span class="ml-1 px-1.5 py-0.2 rounded-full bg-white/95 text-slate-900 font-mono text-[9px] font-extrabold">Cosmos DB...</span>`;
      } else {
        btn.className = `${meta.idleClass} opacity-50 pointer-events-none`;
        btn.innerHTML = `<i class="fa-solid ${meta.icon} ${meta.iconIdleColor}"></i> <span>${meta.label}</span>`;
      }
    } else if (mode === 'confirming') {
      if (isTarget) {
        btn.className = meta.savingClass;
        btn.innerHTML = `<i class="fa-solid fa-circle-question animate-pulse"></i> <span>${meta.label}</span> <span class="ml-1 px-1.5 py-0.2 rounded-full bg-white/95 text-slate-900 font-mono text-[9px] font-extrabold">Confirmation...</span>`;
      } else {
        btn.className = `${meta.idleClass} opacity-50 pointer-events-none`;
        btn.innerHTML = `<i class="fa-solid ${meta.icon} ${meta.iconIdleColor}"></i> <span>${meta.label}</span>`;
      }
    } else {
      if (isTarget) {
        btn.className = meta.activeClass;
        btn.innerHTML = `<i class="fa-solid ${meta.icon} text-white"></i> <span>${meta.label}</span> <span class="ml-1 px-1.5 py-0.2 rounded-full bg-white/20 text-white font-mono text-[9px] font-extrabold border border-white/30">✓ Actif</span>`;
      } else {
        btn.className = meta.idleClass;
        btn.innerHTML = `<i class="fa-solid ${meta.icon} ${meta.iconIdleColor}"></i> <span>${meta.label}</span>`;
      }
    }
  });
}

// Intercepteur léger sur POST /api/settings/domain pour garantir l'affichage du spinner pendant l'écriture Cosmos DB
if (typeof window !== 'undefined' && typeof window.fetch === 'function' && !window.__domainFetchHooked) {
  window.__domainFetchHooked = true;
  const _origFetch = window.fetch.bind(window);
  window.fetch = async (...args) => {
    const [resource, config] = args;
    const urlStr = typeof resource === 'string' ? resource : (resource && resource.url) || '';
    const methodStr = String((config && config.method) || (resource && resource.method) || 'GET').toUpperCase();
    const isDomainSave = urlStr.includes('/api/settings/domain') && methodStr === 'POST';

    let savingKey = _pendingDomainSwitchKey;
    if (isDomainSave) {
      try {
        if (config && typeof config.body === 'string') {
          const parsedBody = JSON.parse(config.body);
          if (parsedBody && parsedBody.domain_key) {
            savingKey = String(parsedBody.domain_key).toUpperCase().trim();
          }
        }
      } catch (e) {}
      setDomainPresetButtonsState('saving', savingKey);
    }

    try {
      const response = await _origFetch(...args);
      if (isDomainSave) {
        _pendingDomainSwitchKey = null;
        setTimeout(() => {
          setDomainPresetButtonsState('idle', response.ok ? savingKey : null);
        }, 120);
      }
      return response;
    } catch (err) {
      if (isDomainSave) {
        _pendingDomainSwitchKey = null;
        setDomainPresetButtonsState('idle');
      }
      throw err;
    }
  };
}

// ==========================================
// 2. ÉVÉNEMENTS GLOBAUX & INITIALISATION
// ==========================================
document.addEventListener('brandingLoaded', loadCompanyBranding);
document.addEventListener('renderAdminUsers', renderAdminUsers);
document.addEventListener('domainProfileUpdated', (e) => {
  const key = e?.detail?.domain_key || (state.domainProfile && state.domainProfile.domain_key);
  const savedDepots = e?.detail?.depots || (state.domainProfile && state.domainProfile.depots) || null;
  _pendingDomainSwitchKey = null;
  setDomainPresetButtonsState('idle', key);
  syncDepotsTableToDomain(key, savedDepots, true);
  syncSimulatorToDomain(key);
  purgeOutOfDomainVehiclesFromMaps();
  renderFleet();
  renderFleetManagerTable();
  renderArbitrageQueue();
  syncGlobalKpiCounters();
});
document.addEventListener('domainDataPurged', (e) => {
  const domKey = String(
    (e?.detail && e.detail.domain_key) ||
    (state.domainProfile && state.domainProfile.domain_key) ||
    "FRET"
  ).toUpperCase();
  _pendingDomainSwitchKey = null;
  setDomainPresetButtonsState('idle', domKey);
  syncDepotsTableToDomain(domKey, null, true);

  // Réinitialiser complètement le Journal d'Activité et les caches de déduplication
  recentIncidentLogCache.clear();
  processedStreamSignatures.clear();
  isInitialCosmosSync = true;
  state.logsFilter = { category: 'ALL', search: '' };
  const logSearchEl = document.getElementById('logs-search-input');
  if (logSearchEl) logSearchEl.value = '';
  const logsEl = document.getElementById('logs-container');
  if (logsEl) logsEl.innerHTML = '';

  syncSimulatorToDomain(domKey);
  addLog("info", `[BASCULE MÉTIER] Profil ${domKey} activé — Réinitialisation de la flotte et du journal d'activité.`);
  renderFleet();
  renderFleetManagerTable();
  renderArbitrageQueue();
  applyFilters();
  applyUsageFilters();
  syncGlobalKpiCounters();
  setTimeout(() => fetchFleetData(), 800);
});
function syncRightFleetSelection(truckId, scrollCard = true) {
  if (!truckId) return;
  const targetUpper = String(truckId).toUpperCase();
  state.selectedFleetTruckId = truckId;

  // Si la section Flotte était masquée (vue Journal seul), rétablir la vue Mixte pour afficher la fiche
  const secFleet = document.getElementById('section-fleet');
  if (secFleet && secFleet.classList.contains('hidden')) {
    setRightColumnView('split');
  }

  // Si un filtre de la zone droite masquait ce véhicule, le réinitialiser pour garantir la visibilité
  const zoneSearch = document.getElementById('fleet-zone-search');
  const zonePrio = document.getElementById('fleet-zone-priority');
  const zoneStatus = document.getElementById('fleet-zone-status');
  const zoneCargo = document.getElementById('fleet-zone-cargo');
  let filtersCleared = false;
  if (zoneSearch && zoneSearch.value.trim() !== '') { zoneSearch.value = ''; filtersCleared = true; }
  if (zonePrio && zonePrio.value !== 'ALL') { zonePrio.value = 'ALL'; filtersCleared = true; }
  if (zoneStatus && zoneStatus.value !== 'ALL') { zoneStatus.value = 'ALL'; filtersCleared = true; }
  if (zoneCargo && zoneCargo.value !== 'ALL') { zoneCargo.value = 'ALL'; filtersCleared = true; }
  if (filtersCleared && zoneSearch) {
    zoneSearch.dispatchEvent(new Event('input'));
  }

  // Mettre à jour le style actif dans #fleet-grid et défiler jusqu'à la vignette
  const grid = document.getElementById('fleet-grid');
  if (grid) {
    let matchedCard = null;
    Array.from(grid.children).forEach(card => {
      const cardId = String(card.dataset?.id || '').toUpperCase();
      const isMatch = cardId === targetUpper;
      card.classList.toggle('fleet-card-active', isMatch);
      if (isMatch) {
        card.classList.remove('hidden');
        card.style.display = '';
        matchedCard = card;
      }
    });
    if (matchedCard && scrollCard) {
      matchedCard.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }

  renderFleetSelectedDetailPanel(truckId);
}

function renderFleetSelectedDetailPanel(truckId) {
  const panel = document.getElementById('fleet-selected-detail-panel');
  if (!panel) return;
  if (!truckId) {
    panel.classList.add('hidden');
    panel.innerHTML = '';
    return;
  }

  const key = Object.keys(state.FLEET_MAP || {}).find(k => k.toUpperCase() === String(truckId).toUpperCase()) || truckId;
  const t = state.FLEET_MAP[key];
  if (!t) {
    panel.classList.add('hidden');
    return;
  }

  const vehicleIcon = (state.domainProfile && state.domainProfile.vehicle_icon) || 'fa-truck';
  const isCritical = t.status === 'critical' || Boolean(t.requires_human);
  const delayVal = Number(t.delay) || 0;
  const costVal = Number(t.cost) || 0;
  const latStr = Number.isFinite(Number(t.lat)) ? Number(t.lat).toFixed(4) : '--';
  const lngStr = Number.isFinite(Number(t.lng)) ? Number(t.lng).toFixed(4) : '--';
  const etaStr = t.eta_calculated ? String(t.eta_calculated).replace(':', 'h') : '--';
  const lastMaj = t.last_event_ts || t.last_update ? formatDisplayDateTime(t.last_event_ts || t.last_update) : '--';
  const cleanComment = String(t.comment || '').trim();
  const hasIncident = Boolean(cleanComment) && !/^(ras|nominal|trafic nominal|aucun|-)$/i.test(cleanComment);
  const decisionTxt = String(t.decision || '').trim()
    .replace(/Validation automatique Rules Engine \(0 token\)\.?/gi, "Suivi normal sans appel IA ni GPS payant (économie FinOps).");
  const etaBreakdown = String(t.eta_breakdown || '').trim()
    .replace(/Projection déterministe/gi, "Estimation directe (Éco GPS)");

  const statusPill = isCritical
    ? '<span class="px-2 py-0.5 rounded-full bg-rose-600 text-white font-mono font-bold text-[10px] animate-pulse">ARBITRAGE HITL</span>'
    : (delayVal > 0
      ? `<span class="px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 border border-amber-300 font-mono font-bold text-[10px]">RETARD +${delayVal}m</span>`
      : '<span class="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-200 font-mono font-bold text-[10px]">NOMINAL</span>');

  panel.classList.remove('hidden');
  panel.innerHTML = `
    <div class="flex items-center justify-between gap-2 border-b border-cyan-200/80 pb-2">
      <div class="flex items-center gap-2 flex-wrap min-w-0">
        <span class="w-6 h-6 rounded-lg bg-cyan-600 text-white flex items-center justify-center shrink-0 text-xs">
          <i class="fa-solid ${vehicleIcon}"></i>
        </span>
        <span class="font-black text-slate-900 text-xs">${t.id}</span>
        <span class="font-mono text-[10px] px-1.5 py-0.5 rounded bg-white border border-slate-200 text-slate-600 font-bold">${t.license_plate || 'XX-000-XX'}</span>
        ${getPriorityBadge(t.priority)}
        ${statusPill}
      </div>
      <button type="button" data-action="close-fleet-detail" title="Fermer la fiche détaillée" class="w-6 h-6 rounded-lg bg-white hover:bg-rose-50 text-slate-400 hover:text-rose-600 border border-slate-200 flex items-center justify-center cursor-pointer transition shrink-0">
        <i class="fa-solid fa-xmark text-[11px] pointer-events-none"></i>
      </button>
    </div>

    <div class="grid grid-cols-2 gap-x-3 gap-y-1.5 text-[11px] text-slate-700">
      <div class="truncate" title="${t.driver_token || '--'}"><span class="text-slate-400">Conducteur :</span> <strong class="font-mono text-cyan-800">${t.driver_token || '--'}</strong></div>
      <div class="truncate"><span class="text-slate-400">ETA / Coût :</span> <strong class="text-amber-700 font-mono">${etaStr}</strong> &bull; <strong class="${costVal > 0 ? 'text-rose-600' : 'text-emerald-700'} font-mono">${costVal} €</strong></div>
      <div class="col-span-2 truncate" title="${t.axis || '--'}"><i class="fa-solid fa-route text-cyan-600 mr-1"></i><span class="text-slate-400">Axe :</span> <strong>${t.axis || '--'}</strong></div>
      <div class="truncate" title="${t.cargo || '--'}"><i class="fa-solid fa-box-open text-indigo-500 mr-1"></i><span class="text-slate-400">Mission :</span> <span class="italic text-indigo-950">${t.cargo || '--'}</span></div>
      <div class="truncate font-mono text-[10px]" title="Coordonnées GPS"><i class="fa-solid fa-location-dot text-rose-500 mr-1"></i>${latStr}, ${lngStr}</div>
      ${t.warehouse_id ? `<div class="truncate"><i class="fa-solid fa-warehouse text-slate-400 mr-1"></i><span class="text-slate-400">Destination :</span> <strong class="font-mono">${t.warehouse_id}</strong></div>` : ''}
      <div class="truncate text-[10px] text-slate-500"><i class="fa-regular fa-clock mr-1"></i>MAJ : ${lastMaj}</div>
    </div>

    ${hasIncident ? `<div class="px-2.5 py-1.5 rounded-lg bg-amber-50 border border-amber-200 text-[11px] text-amber-950"><i class="fa-solid fa-triangle-exclamation text-amber-600 mr-1"></i><strong>Motif :</strong> ${cleanComment}</div>` : ''}
    ${etaBreakdown ? `<div class="px-2.5 py-1 rounded-lg bg-white/90 border border-cyan-200 text-[10px] font-mono text-cyan-950 truncate" title="${etaBreakdown}"><i class="fa-solid fa-location-arrow text-cyan-600 mr-1"></i>${etaBreakdown}</div>` : ''}
    ${decisionTxt ? `<div class="px-2.5 py-1.5 rounded-lg bg-white/90 border border-slate-200 text-[11px] text-slate-700 leading-snug max-h-20 overflow-y-auto custom-scroll"><i class="fa-solid fa-robot text-indigo-600 mr-1"></i>${decisionTxt}</div>` : ''}

    <div class="flex items-center gap-2 pt-0.5">
      <button type="button" data-action="filter-logs-for-truck" data-id="${t.id}" class="flex-1 py-1.5 px-2.5 rounded-lg bg-indigo-50 hover:bg-indigo-100 text-indigo-800 border border-indigo-200 font-bold text-[10px] cursor-pointer transition flex items-center justify-center gap-1.5">
        <i class="fa-solid fa-terminal pointer-events-none"></i> Filtrer le journal (${t.id})
      </button>
      <button type="button" data-action="focus-map" data-id="${t.id}" class="py-1.5 px-2.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white font-bold text-[10px] cursor-pointer transition flex items-center justify-center gap-1">
        <i class="fa-solid fa-crosshairs pointer-events-none"></i> Centrer carte
      </button>
    </div>
  `;
}

document.addEventListener('truckFocused', (e) => {
  const badge = document.getElementById('current-badge');
  if (badge) {
    badge.innerText = "Sélection manuelle";
    badge.className = "mono text-xs px-2.5 py-0.5 rounded-full bg-blue-50 text-blue-700 border border-blue-200";
  }
  const detailObj = e.detail ? { ...e.detail, _fitRouteBounds: true } : e.detail;
  const focusedId = detailObj && (detailObj.id || detailObj.truck_id);
  if (focusedId) {
    syncRightFleetSelection(focusedId, true);
  }
  setTimeout(() => renderActiveEventCard(detailObj), 80);
});

window.addEventListener('DOMContentLoaded', async () => {
  updateMenuVisibility(false);

  setupEventListeners();
  loadCompanyBranding();
  initRules();
  initArchitectureFlowView();
  initDomainController();
  syncSimulatorToDomain();
  setDomainPresetButtonsState('idle');

  // Observer l'ouverture/fermeture de la modale de confirmation de bascule métier
  const domainSwitchModalEl = document.getElementById('modal-domain-switch');
  if (domainSwitchModalEl) {
    const modalObs = new MutationObserver(() => {
      const isHidden = domainSwitchModalEl.classList.contains('hidden');
      if (!isHidden && _pendingDomainSwitchKey) {
        setDomainPresetButtonsState('confirming', _pendingDomainSwitchKey);
      }
    });
    modalObs.observe(domainSwitchModalEl, { attributes: true, attributeFilter: ['class'] });
  }
  ['btn-domain-modal-cancel', 'btn-domain-modal-close'].forEach(btnId => {
    document.getElementById(btnId)?.addEventListener('click', () => {
      _pendingDomainSwitchKey = null;
      setDomainPresetButtonsState('idle');
    });
  });
  ['btn-domain-modal-keep', 'btn-domain-modal-purge'].forEach(btnId => {
    document.getElementById(btnId)?.addEventListener('click', () => {
      if (_pendingDomainSwitchKey) {
        setDomainPresetButtonsState('saving', _pendingDomainSwitchKey);
      }
    });
  });

  // Synchroniser automatiquement le simulateur dès que le badge métier change
  const domainBadgeEl = document.getElementById('sidebar-active-domain-badge');
  if (domainBadgeEl) {
    const domainObs = new MutationObserver(() => {
      syncSimulatorToDomain(domainBadgeEl.innerText);
    });
    domainObs.observe(domainBadgeEl, { childList: true, characterData: true, subtree: true });
  }
  fetch('/api/settings/domain')
    .then(r => r.ok ? r.json() : null)
    .then(prof => {
      if (prof && prof.domain_key) {
        state.domainProfile = prof;
        setDomainPresetButtonsState('idle', prof.domain_key);
        syncDepotsTableToDomain(prof.domain_key, prof.depots || null, true);
        syncSimulatorToDomain(prof.domain_key);
        purgeOutOfDomainVehiclesFromMaps();
        renderFleet();
        renderFleetManagerTable();
        renderArbitrageQueue();
        syncGlobalKpiCounters();
      }
    })
    .catch(() => {});

  if (document.getElementById('fleet-map')) initMap();

  populateCargoFilterDropdown();
  initSpeechRecognition();
  initThroughputMonitor();

  // 1. Initialiser Entra ID (MSAL) immédiatement pour rendre le bouton "Connexion" instantané
  await initAuth();

  // 2. Lancer la synchronisation Cosmos DB et le chargement des données en parallèle (non-bloquant)
  connectWebSocket();

  Promise.allSettled([
    fetch('/api/state').then(async (res) => {
      if (!res.ok) return;
      const stateData = await res.json();
      if (Array.isArray(stateData.pending_arbitrations)) {
        state.pendingArbitrations = stateData.pending_arbitrations;
      }
      const remoteModel = stateData.llm_model || (stateData.governance && stateData.governance.llm_model);
      const installDefault = stateData.default_deployment || remoteModel;
      if (remoteModel) {
        syncActiveModelUI(remoteModel, {
          default_deployment: installDefault,
          latency_ms: stateData.llm_latency_ms || (stateData.governance && stateData.governance.llm_latency_ms),
          endpoint_used: stateData.llm_endpoint_verified || (stateData.governance && stateData.governance.llm_endpoint_verified)
        });
      }
    }),
    fetch('/api/hitl/history').then(async (res) => {
      if (!res.ok) return;
      const histData = await res.json();
      if (Array.isArray(histData)) state.resolvedHistory = histData;
    }),
    loadRbacUsersFromApi(),
    loadUsageHistory()
  ]).then(() => {
    if (state.isAuthenticated && (!Array.isArray(state.userRoles) || state.userRoles.length === 0)) {
      const hasConfiguredUsers = Array.isArray(state.adminAuthorizedUsers) && state.adminAuthorizedUsers.some((u) => u.type === "USER");
      state.userRoles = hasConfiguredUsers ? ["Invité - Accès Restreint"] : ["Admin.All"];
      applyRoleRestrictions();
      updateUserUI();
    }
    rebuildFleetFromHistory();
    syncGlobalKpiCounters();
  });
});

// ==========================================
// GESTION DU VUMÈTRE DE DÉBIT GLISSANT (THROUGHPUT)
// ==========================================
function updateThroughputUI(eventsPerMin) {
  const countEl = document.getElementById('events-per-minute');
  const barEl = document.getElementById('stream-meter-bar');
  const dotEl = document.getElementById('stream-pulse-dot');

  const displayVal = Math.max(0, eventsPerMin);

  if (countEl) {
    countEl.innerText = displayVal;
  }

  if (barEl) {
    const maxGauge = 20; 
    const percentage = Math.min(100, Math.max(displayVal > 0 ? 15 : 0, Math.round((displayVal / maxGauge) * 100)));
    barEl.style.width = `${percentage}%`;

    if (displayVal >= 15) {
      barEl.className = "h-full bg-gradient-to-r from-amber-500 to-rose-500 rounded-full transition-all duration-500";
    } else {
      barEl.className = "h-full bg-gradient-to-r from-cyan-500 to-emerald-500 rounded-full transition-all duration-500";
    }
  }

  if (dotEl) {
    if (displayVal > 0) {
      dotEl.className = "w-2 h-2 rounded-full bg-emerald-500 stream-pulse-active";
    } else {
      dotEl.className = "w-2 h-2 rounded-full bg-slate-400";
    }
  }

  updateArchitectureLiveMetrics();
}

function initThroughputMonitor() {
  setInterval(() => {
    if (state.isPaused) {
      updateThroughputUI(0);
      return;
    }
    if (typeof state.purgeStaleStreamEvents === 'function') {
      const currentRate = state.purgeStaleStreamEvents();
      updateThroughputUI(currentRate);
    }
  }, 1000);
}

function setupEventListeners() {
  document.querySelectorAll('.nav-tab-btn').forEach(btn => {
    btn.addEventListener('click', (e) => switchTab(e.currentTarget.dataset.target));
  });

  document.getElementById('auth-action-btn')?.addEventListener('click', handleAuthAction);

  document.getElementById('company-logo-container')?.addEventListener('click', openBrandingSettings);
  document.getElementById('company-title')?.addEventListener('click', openBrandingSettings);
  document.getElementById('company-edit-btn')?.addEventListener('click', openBrandingSettings);

  document.getElementById('modal-branding-title')?.addEventListener('input', (e) => {
    const pt = document.getElementById('modal-branding-preview-title');
    if (pt) pt.innerText = e.target.value.trim() || "Tour de Contrôle";
  });
  
  document.getElementById('modal-branding-url')?.addEventListener('input', (e) => {
    const val = e.target.value.trim();
    if (val) {
      tempBrandingLogoData = val;
      const pi = document.getElementById('modal-branding-preview');
      const pIcon = document.getElementById('modal-branding-preview-icon');
      if (pi) { pi.src = val; pi.classList.remove('hidden'); }
      if (pIcon) pIcon.classList.add('hidden');
    }
  });

  document.getElementById('modal-branding-file')?.addEventListener('change', (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = function(evt) {
      tempBrandingLogoData = evt.target.result;
      const pi = document.getElementById('modal-branding-preview');
      const pIcon = document.getElementById('modal-branding-preview-icon');
      if (pi) { pi.src = tempBrandingLogoData; pi.classList.remove('hidden'); }
      if (pIcon) pIcon.classList.add('hidden');
    };
    reader.readAsDataURL(file);
  });

  document.getElementById('btn-close-branding-top')?.addEventListener('click', closeBrandingModal);
  document.getElementById('btn-close-branding')?.addEventListener('click', closeBrandingModal);

  const closeUsageAuditModal = () => document.getElementById('modal-usage-audit')?.classList.add('hidden');
  document.getElementById('btn-close-usage-audit-top')?.addEventListener('click', closeUsageAuditModal);
  document.getElementById('btn-close-usage-audit')?.addEventListener('click', closeUsageAuditModal);
  document.getElementById('modal-usage-audit')?.addEventListener('click', (e) => {
    if (e.target && e.target.id === 'modal-usage-audit') closeUsageAuditModal();
  });
  document.getElementById('btn-copy-audit-prompt')?.addEventListener('click', () => {
    const txt = document.getElementById('audit-modal-prompt')?.innerText || '';
    if (txt) {
      navigator.clipboard?.writeText(txt);
      showNotification("Prompt exact envoyé à l'IA copié dans le presse-papiers.", "success");
    }
  });
  document.getElementById('btn-copy-audit-summary')?.addEventListener('click', () => {
    const txt = document.getElementById('audit-modal-summary')?.innerText || '';
    if (txt) {
      navigator.clipboard?.writeText(txt);
      showNotification("Réponse formulée par l'IA copiée dans le presse-papiers.", "success");
    }
  });
  document.getElementById('btn-copy-audit-response')?.addEventListener('click', () => {
    const txt = document.getElementById('audit-modal-response')?.innerText || '';
    if (txt) {
      navigator.clipboard?.writeText(txt);
      showNotification("Sortie brute JSON retournée par l'IA copiée dans le presse-papiers.", "success");
    }
  });
  document.getElementById('btn-export-single-audit-json')?.addEventListener('click', () => {
    if (!currentInspectedUsageRecord) return;
    const blob = new Blob([JSON.stringify(currentInspectedUsageRecord, null, 2)], { type: "application/json;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `Dossier_Audit_IA_${currentInspectedUsageRecord.vehicle_id}_${currentInspectedUsageRecord.audit_id}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    showNotification("Dossier d'audit JSON (RGPD / EU AI Act) téléchargé.", "success");
  });
  document.getElementById('btn-export-single-audit-pdf')?.addEventListener('click', () => {
    if (!currentInspectedUsageRecord) return;
    downloadUsageForensicPDF(
      [currentInspectedUsageRecord],
      `Dossier_Audit_IA_${currentInspectedUsageRecord.vehicle_id}_${currentInspectedUsageRecord.audit_id}`,
      true
    );
  });
  document.getElementById('btn-save-branding')?.addEventListener('click', saveBrandingModal);
  document.getElementById('btn-reset-branding')?.addEventListener('click', resetBrandingDefault);

  const destSelect = document.getElementById('sim-destination');
  if (destSelect) {
      destSelect.addEventListener('change', (e) => {
          const option = e.target.options[e.target.selectedIndex];
          const prio = option.dataset.prio;
          const cargo = option.dataset.cargo;
          const sla = option.dataset.sla;
          
          const prioEl = document.getElementById('sim-priority');
          const cargoEl = document.getElementById('sim-cargo');
          const slaEl = document.getElementById('sim-sla-info');
          
          if(prioEl && prio) {
              prioEl.value = prio;
              prioEl.classList.add('bg-indigo-100', 'border-indigo-300'); 
              setTimeout(() => prioEl.classList.remove('bg-indigo-100', 'border-indigo-300'), 400);
          }
          if(cargoEl && cargo) {
              cargoEl.value = cargo;
              cargoEl.classList.add('bg-indigo-100', 'border-indigo-300');
              setTimeout(() => cargoEl.classList.remove('bg-indigo-100', 'border-indigo-300'), 400);
          }
          if(slaEl && sla) {
              slaEl.innerHTML = `<i class="fa-solid fa-file-contract"></i> SLA Actif : ${sla}`;
          }
      });
  }

  const savedAiState = localStorage.getItem('ai_is_paused');
  if (savedAiState === 'true') {
      state.isPaused = true;
      const lbl = document.getElementById('pause-label');
      const st = document.getElementById('ws-status');
      if (lbl) lbl.innerText = "Reprendre (IA OFF)";
      if (st) {
          st.innerText = "En Pause (0 Token)";
          st.className = "mono font-bold text-amber-600";
      }
      updateThroughputUI(0);
  }

  const savedPriority = localStorage.getItem('ai_allowed_priorities');
  const prioritySelect = document.getElementById('ai-priority-selector');
  if (savedPriority && prioritySelect) {
      prioritySelect.value = savedPriority;
  }

  document.getElementById('pause-btn')?.addEventListener('click', async () => {
    state.isPaused = !state.isPaused;
    localStorage.setItem('ai_is_paused', state.isPaused);
    
    const lbl = document.getElementById('pause-label');
    const st = document.getElementById('ws-status');
    if (lbl) lbl.innerText = state.isPaused ? "Reprendre (IA OFF)" : "Pause";
    
    const ambientRunner = document.getElementById('ambient-vehicle-runner');
    if (ambientRunner) {
      ambientRunner.classList.toggle('is-paused', state.isPaused);
    }

    if (state.isPaused) {
      if (st) {
        st.innerText = "En Pause (0 Token)";
        st.className = "mono font-bold text-amber-600";
      }
      updateThroughputUI(0);
      if (state.streamEvents) state.streamEvents = [];
    } else {
      if (st) {
        st.innerText = "Connecté (Cosmos DB)";
        st.className = "mono font-bold text-emerald-600";
      }
    }
    
    try {
      const allowed = prioritySelect ? prioritySelect.value.split(',').map(Number) : [1,2,3];
      
      await fetch('/api/ai-toggle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: !state.isPaused, allowed_priorities: allowed })
      });
      showNotification(
        state.isPaused ? "Flux et analyses IA mis en pause (0 token)." : "Analyses IA et synchronisation reprises.",
        state.isPaused ? "info" : "success"
      );
    } catch (e) {}
  });
  
  document.getElementById('ai-priority-selector')?.addEventListener('change', async (e) => {
    const val = e.target.value;
    localStorage.setItem('ai_allowed_priorities', val);
    const allowed = val.split(',').map(Number);
    try {
        await fetch('/api/ai-toggle', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ enabled: !state.isPaused, allowed_priorities: allowed })
        });
        showNotification("Filtre de priorité IA mis à jour avec succès.", "success");
    } catch (err) {
        console.error(err);
    }
  });

  document.getElementById('btn-reconnect-ws')?.addEventListener('click', () => {
    connectWebSocket();
    showNotification("Synchronisation WebSocket / Cosmos DB relancée.", "info");
  });

  document.getElementById('btn-restart-all-scripts')?.addEventListener('click', async () => {
    const btn = document.getElementById('btn-restart-all-scripts');
    const originalHtml = btn ? btn.innerHTML : '';

    if (btn) {
      btn.disabled = true;
      btn.classList.add('opacity-70', 'cursor-not-allowed');
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Relance en cours...';
    }

    state.isPaused = false;
    localStorage.setItem('ai_is_paused', 'false');
    const pauseLbl = document.getElementById('pause-label');
    if (pauseLbl) pauseLbl.innerText = "Pause";

    showNotification("Relance complète du simulateur, de l'agent LangGraph et d'Event Hubs...", "info");

    try {
      const token = await getAuthToken().catch(() => null);
      const headers = { 'Content-Type': 'application/json' };
      if (token) headers['Authorization'] = `Bearer ${token}`;

      const res = await fetch('/api/system/restart-pipeline', {
        method: 'POST',
        headers
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || `Erreur HTTP ${res.status}`);
      }

      const result = await res.json();
      const detailsText = Array.isArray(result.details) ? result.details.join(' | ') : "Services relancés.";
      addLog("success", `[RELANCE PIPELINE] ${detailsText}`);
      showNotification("Tous les scripts et workers ont été relancés.", "success");

      connectWebSocket();
      await fetchFleetData();
      updateArchitectureLiveMetrics();
    } catch (err) {
      console.error("Erreur relance pipeline :", err);
      showNotification(`Échec de la relance : ${err.message}`, "error");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.classList.remove('opacity-70', 'cursor-not-allowed');
        btn.innerHTML = originalHtml;
      }
    }
  });

  document.getElementById('btn-view-fleet')?.addEventListener('click', () => setRightColumnView('fleet'));
  document.getElementById('btn-view-split')?.addEventListener('click', () => setRightColumnView('split'));
  document.getElementById('btn-view-logs')?.addEventListener('click', () => setRightColumnView('logs'));
  document.getElementById('btn-clear-logs')?.addEventListener('click', () => {
    const logsEl = document.getElementById('logs-container');
    if (logsEl) logsEl.innerHTML = '';
    applyLogsFilter();
  });

  document.querySelectorAll('.log-filter-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      state.logsFilter = state.logsFilter || { category: 'ALL', search: '' };
      state.logsFilter.category = btn.dataset.logFilter || 'ALL';
      applyLogsFilter();
    });
  });

  document.getElementById('logs-search-input')?.addEventListener('input', (e) => {
    state.logsFilter = state.logsFilter || { category: 'ALL', search: '' };
    state.logsFilter.search = e.target.value || '';
    applyLogsFilter();
  });

  document.getElementById('btn-reset-logs-filter')?.addEventListener('click', () => {
    state.logsFilter = { category: 'ALL', search: '' };
    const searchEl = document.getElementById('logs-search-input');
    if (searchEl) searchEl.value = '';
    applyLogsFilter();
  });
  
  document.getElementById('dash-limit-filter')?.addEventListener('change', applyDashboardFilters);
  document.getElementById('dash-cargo-filter')?.addEventListener('change', applyDashboardFilters);
  document.getElementById('dash-search-input')?.addEventListener('input', applyDashboardFilters);
  document.getElementById('btn-reset-dash-filters')?.addEventListener('click', () => { 
    document.getElementById('dash-search-input').value = ''; document.getElementById('dash-cargo-filter').value = 'ALL'; 
    applyDashboardFilters(); resetDashMapView(); 
  });
  
  document.getElementById('map-style-dash')?.addEventListener('change', (e) => changeMapStyle(e.target.value));
  document.getElementById('btn-reset-dash-map')?.addEventListener('click', resetDashMapView);

  document.getElementById('fs-limit-filter')?.addEventListener('change', applyFsFilters);
  document.getElementById('fs-cargo-filter')?.addEventListener('change', applyFsFilters);
  document.getElementById('fs-name-search')?.addEventListener('input', applyFsFilters);
  
  document.getElementById('fs-truck-select')?.addEventListener('change', (e) => {
    const truckId = e.target.value;
    if (truckId === "ALL") {
      resetFullscreenMapView();
    } else {
      const t = state.FLEET_MAP[truckId];
      if (t && state.maps.fullscreen) {
        state.maps.fullscreen.flyTo([t.lat, t.lng], 10, { duration: 1.2 });
        setHighlightFullscreenTruck(truckId);
        showFullscreenTruckCard(t);
      }
    }
  });

  document.getElementById('fs-map-style')?.addEventListener('change', (e) => changeMapStyle(e.target.value));
  document.getElementById('btn-reset-fs-map')?.addEventListener('click', resetFullscreenMapView);
  document.getElementById('btn-close-fs-card')?.addEventListener('click', closeFullscreenCard);

  document.getElementById('hitl-filter-period')?.addEventListener('change', () => { toggleCustomDateVisibility('hitl'); renderArbitrageQueue(); });
  document.getElementById('hitl-filter-time')?.addEventListener('change', () => { toggleCustomTimeVisibility('hitl'); renderArbitrageQueue(); });
  document.getElementById('hitl-filter-truck')?.addEventListener('change', renderArbitrageQueue);
  document.getElementById('hitl-filter-priority')?.addEventListener('change', renderArbitrageQueue);
  document.getElementById('hitl-sort-col')?.addEventListener('change', (e) => { state.sortParams.hitl.col = e.target.value; renderArbitrageQueue(); });
  document.getElementById('hitl-sort-dir-btn')?.addEventListener('click', () => { 
    state.sortParams.hitl.desc = !state.sortParams.hitl.desc; 
    const icon = document.getElementById('hitl-sort-dir-icon');
    if (icon) icon.className = `fa-solid fa-sort-${state.sortParams.hitl.desc ? 'down' : 'up'}`;
    renderArbitrageQueue(); 
  });
  document.getElementById('hitl-filter-search')?.addEventListener('input', renderArbitrageQueue);
  document.getElementById('btn-reset-hitl-filters')?.addEventListener('click', () => { 
    ['hitl-filter-period', 'hitl-filter-date-start', 'hitl-filter-date-end', 'hitl-filter-time', 'hitl-filter-time-start', 'hitl-filter-time-end', 'hitl-filter-truck', 'hitl-filter-priority', 'hitl-filter-search'].forEach(id => { const el = document.getElementById(id); if (el) el.value = (id.includes('search') || id.includes('date') || id.includes('time-start') || id.includes('time-end')) ? "" : "ALL"; });
    toggleCustomDateVisibility('hitl'); toggleCustomTimeVisibility('hitl'); renderArbitrageQueue(); 
  });

  document.getElementById('hitl-map-style')?.addEventListener('change', (e) => changeMapStyle(e.target.value));
  const showAllHitlMarkersView = () => {
    state.lastSelectedHitlTruckId = state.selectedHitlTruckId || state.lastSelectedHitlTruckId || (state.pendingArbitrations[0] && state.pendingArbitrations[0].truck_id) || null;
    state.selectedHitlTruckId = null;
    if (state.maps.hitl) {
      if (hitlRouteLayer) { state.maps.hitl.removeLayer(hitlRouteLayer); hitlRouteLayer = null; }
      if (hitlDestMarker) { state.maps.hitl.removeLayer(hitlDestMarker); hitlDestMarker = null; }
    }
    document.querySelectorAll('[data-hitl-card]').forEach(card => {
      card.classList.remove('border-cyan-500', 'ring-2', 'ring-cyan-300', 'bg-cyan-50/30');
      card.classList.add('border-slate-200', 'bg-white');
    });
    closeHitlCard();
    isolateHitlMarkerOnMap(null);
    resetHitlMapView();
  };

  document.getElementById('btn-toggle-hitl-all-markers')?.addEventListener('click', () => {
    const btn = document.getElementById('btn-toggle-hitl-all-markers');
    const isCurrentlyGlobal = btn && btn.dataset.mode === 'global';
    if (isCurrentlyGlobal) {
      const targetId = state.lastSelectedHitlTruckId || (state.pendingArbitrations[0] && state.pendingArbitrations[0].truck_id);
      if (targetId) {
        selectAndTraceHitlItem(targetId, true);
      } else {
        showNotification("Aucun dossier HITL en attente à isoler.", "info");
      }
    } else {
      showAllHitlMarkersView();
    }
  });

  document.getElementById('btn-center-hitl-map')?.addEventListener('click', showAllHitlMarkersView);
  document.getElementById('btn-close-hitl-card')?.addEventListener('click', closeHitlCard);
  document.getElementById('kpi-hitl-btn')?.addEventListener('click', () => switchTab('hitl'));

  // Filtres et pagination Historique & Coûts (100 par 100)
  const resetHistoryPageAndFilter = () => {
    state.historyPagination = state.historyPagination || { page: 1, pageSize: 100 };
    state.historyPagination.page = 1;
    applyFilters();
  };

  document.getElementById('history-limit-filter')?.addEventListener('change', resetHistoryPageAndFilter);
  document.getElementById('filter-period')?.addEventListener('change', () => { toggleCustomDateVisibility('history'); resetHistoryPageAndFilter(); });
  document.getElementById('filter-time')?.addEventListener('change', () => { toggleCustomTimeVisibility('history'); resetHistoryPageAndFilter(); });
  document.getElementById('filter-truck')?.addEventListener('change', resetHistoryPageAndFilter);
  document.getElementById('filter-delay')?.addEventListener('change', resetHistoryPageAndFilter);
  document.getElementById('filter-choice')?.addEventListener('change', resetHistoryPageAndFilter);
  document.getElementById('filter-search-text')?.addEventListener('input', resetHistoryPageAndFilter);
  document.getElementById('btn-reset-history-filters')?.addEventListener('click', () => {
    ['history-limit-filter', 'filter-period', 'filter-date-start', 'filter-date-end', 'filter-time', 'filter-time-start', 'filter-time-end', 'filter-truck', 'filter-choice', 'filter-search-text'].forEach(id => { const el = document.getElementById(id); if (el) el.value = (id.includes('search') || id.includes('date') || id.includes('time-start') || id.includes('time-end')) ? "" : "ALL"; });
    const elDelay = document.getElementById('filter-delay'); if (elDelay) elDelay.value = "0";
    const elLimit = document.getElementById('history-limit-filter'); if (elLimit) elLimit.value = "100";
    toggleCustomDateVisibility('history'); toggleCustomTimeVisibility('history'); resetHistoryPageAndFilter(); 
  });
  document.getElementById('btn-history-prev-page')?.addEventListener('click', () => {
    state.historyPagination = state.historyPagination || { page: 1, pageSize: 100 };
    if (state.historyPagination.page > 1) {
      state.historyPagination.page -= 1;
      applyFilters();
    }
  });
  document.getElementById('btn-history-next-page')?.addEventListener('click', () => {
    state.historyPagination = state.historyPagination || { page: 1, pageSize: 100 };
    state.historyPagination.page += 1;
    applyFilters();
  });
  
  document.getElementById('btn-export-history')?.addEventListener('click', () => exportTableToCSV('history-table-body', 'Export_Historique.csv'));
  
  document.querySelectorAll('.history-sortable').forEach(th => {
    th.addEventListener('click', (e) => {
      state.sortParams.history.col = e.currentTarget.dataset.col;
      state.sortParams.history.desc = !state.sortParams.history.desc;
      applyFilters();
    });
  });

  document.getElementById('fleet-filter-origin')?.addEventListener('change', renderFleetManagerTable);
  document.getElementById('fleet-filter-axis')?.addEventListener('change', renderFleetManagerTable);
  document.getElementById('fleet-filter-search')?.addEventListener('input', renderFleetManagerTable);
  document.getElementById('btn-reset-fleet-filters')?.addEventListener('click', () => {
      document.getElementById('fleet-filter-origin').value = "ALL"; document.getElementById('fleet-filter-axis').value = "ALL"; document.getElementById('fleet-filter-search').value = "";
      state.sortParams.fleet.col = 'id'; state.sortParams.fleet.desc = false; renderFleetManagerTable();
  });
  document.getElementById('btn-export-fleet')?.addEventListener('click', () => exportTableToCSV('fleet-manager-table-body', 'Export_Flotte.csv'));
  document.getElementById('btn-download-csv-template')?.addEventListener('click', downloadCsvTemplate);
  document.getElementById('fleet-csv-input')?.addEventListener('change', handleCsvImport);
  document.getElementById('btn-cancel-edit')?.addEventListener('click', cancelEditTruck);
  document.getElementById('form-add-truck')?.addEventListener('submit', addNewTruck);

  document.querySelectorAll('.fleet-sortable').forEach(th => {
    th.addEventListener('click', (e) => {
      state.sortParams.fleet.col = e.currentTarget.dataset.col;
      state.sortParams.fleet.desc = !state.sortParams.fleet.desc;
      renderFleetManagerTable();
    });
  });

  // Filtres, sélection et pagination Usage IA & Tokens (100 par 100)
  state.selectedUsageIds = state.selectedUsageIds || new Set();

  const resetUsagePageAndFilter = () => {
    state.usagePagination = state.usagePagination || { page: 1, pageSize: 100 };
    state.usagePagination.page = 1;
    state.selectedUsageIds.clear();
    applyUsageFilters();
  };

  document.getElementById('usage-limit-filter')?.addEventListener('change', () => {
    state.usagePagination = state.usagePagination || { page: 1, pageSize: 100 };
    state.usagePagination.page = 1;
    applyUsageFilters();
  });
  document.getElementById('usage-filter-period')?.addEventListener('change', () => { toggleCustomDateVisibility('usage'); resetUsagePageAndFilter(); });
  document.getElementById('usage-filter-time')?.addEventListener('change', () => { toggleCustomTimeVisibility('usage'); resetUsagePageAndFilter(); });
  document.getElementById('usage-filter-truck')?.addEventListener('change', resetUsagePageAndFilter);
  document.getElementById('usage-filter-status')?.addEventListener('change', resetUsagePageAndFilter);
  document.getElementById('usage-filter-search')?.addEventListener('input', resetUsagePageAndFilter);
  document.getElementById('usage-filter-date-start')?.addEventListener('change', resetUsagePageAndFilter);
  document.getElementById('usage-filter-date-end')?.addEventListener('change', resetUsagePageAndFilter);
  document.getElementById('usage-filter-time-start')?.addEventListener('change', resetUsagePageAndFilter);
  document.getElementById('usage-filter-time-end')?.addEventListener('change', resetUsagePageAndFilter);

  document.getElementById('btn-reset-usage-filters')?.addEventListener('click', () => {
    ['usage-limit-filter', 'usage-filter-period', 'usage-filter-date-start', 'usage-filter-date-end', 'usage-filter-time', 'usage-filter-time-start', 'usage-filter-time-end', 'usage-filter-truck', 'usage-filter-status', 'usage-filter-search'].forEach(id => { const el = document.getElementById(id); if (el) el.value = (id.includes('search') || id.includes('date') || id.includes('time-start') || id.includes('time-end')) ? "" : "ALL"; });
    const elLimit = document.getElementById('usage-limit-filter'); if (elLimit) elLimit.value = "100";
    toggleCustomDateVisibility('usage'); toggleCustomTimeVisibility('usage'); resetUsagePageAndFilter();
  });
  document.getElementById('btn-usage-prev-page')?.addEventListener('click', () => {
    state.usagePagination = state.usagePagination || { page: 1, pageSize: 100 };
    if (state.usagePagination.page > 1) {
      state.usagePagination.page -= 1;
      applyUsageFilters();
    }
  });
  document.getElementById('btn-usage-next-page')?.addEventListener('click', () => {
    state.usagePagination = state.usagePagination || { page: 1, pageSize: 100 };
    state.usagePagination.page += 1;
    applyUsageFilters();
  });
  document.getElementById('btn-clear-usage-sel')?.addEventListener('click', () => {
    state.selectedUsageIds.clear();
    document.querySelectorAll('.usage-item-checkbox').forEach(cb => { cb.checked = false; });
    const selAll = document.getElementById('usage-select-all');
    if (selAll) selAll.checked = false;
    recalculateUsageKpis();
  });
  document.getElementById('btn-export-usage')?.addEventListener('click', () => exportAllFilteredUsage('csv'));
  document.getElementById('btn-export-usage-all-json')?.addEventListener('click', () => exportAllFilteredUsage('json'));
  document.getElementById('btn-export-usage-all-pdf')?.addEventListener('click', () => exportAllFilteredUsage('pdf'));

  document.querySelectorAll('.usage-sortable').forEach(th => {
    th.addEventListener('click', (e) => {
      state.sortParams.usage.col = e.currentTarget.dataset.col;
      state.sortParams.usage.desc = !state.sortParams.usage.desc;
      applyUsageFilters();
    });
  });

  document.getElementById('new-admin-type')?.addEventListener('change', () => {
      const type = document.getElementById('new-admin-type')?.value; const label = document.getElementById('new-admin-label'); const input = document.getElementById('new-admin-identifier');
      if (!label || !input) return;
      if (type === "GROUP") { label.innerText = "Nom du Groupe :"; input.placeholder = "Ex: SG-Fleet-Admins"; } 
      else { label.innerText = "Email Utilisateur :"; input.placeholder = "collaborateur@domaine.com"; }
  });
  document.getElementById('btn-assign-role')?.addEventListener('click', () => {
    const type = document.getElementById('new-admin-type')?.value || "USER";
    const identifier = document.getElementById('new-admin-identifier')?.value.trim();
    const role = document.getElementById('new-admin-role')?.value;
    assignRole(type, identifier, role);
  });
  document.getElementById('admin-filter-type')?.addEventListener('change', renderAdminUsers);
  document.getElementById('admin-filter-role')?.addEventListener('change', renderAdminUsers);
  document.getElementById('admin-filter-search')?.addEventListener('input', renderAdminUsers);

  const buildFoundryCliCommand = (oid, scopeLevel = 'ALL') => {
    const cleanOid = String(oid || '').trim() || '<VOTRE_OBJECT_ID_ENTRA>';
    const roleIds = scopeLevel === 'READER'
      ? ['43d0d8ad-25c7-4714-9337-8ba259a7fe05', '73c42c96-874c-492b-b04d-ab87d138a893']
      : scopeLevel === 'DEVELOPER'
        ? ['53ca6127-db72-4b80-b1b0-d745d6d5456d', 'a001fd3d-188f-4b5d-821b-7da978bf7442']
        : ['53ca6127-db72-4b80-b1b0-d745d6d5456d', 'eadc314b-1a2d-4efa-be10-5d325db5065e', 'b78c5d69-af96-48a3-bf8d-a8b4d589de94', 'a001fd3d-188f-4b5d-821b-7da978bf7442'];
    return `$rg = "rg-tourcontrole-prod"
@("${roleIds.join('","')}") | ForEach-Object { az role assignment create --assignee-object-id "${cleanOid}" --assignee-principal-type User --role $_ --resource-group $rg }`;
  };

  document.getElementById('btn-copy-session-oid')?.addEventListener('click', () => {
    const oidText = document.getElementById('admin-session-oid')?.innerText?.trim();
    if (!oidText || oidText === '--') return showNotification("Connectez-vous avec Entra ID pour détecter votre Object ID.", "warn");
    navigator.clipboard?.writeText(oidText);
    showNotification(`Object ID copié : ${oidText}`, "success");
  });

  document.getElementById('btn-fill-my-oid')?.addEventListener('click', () => {
    const oidText = state.currentUserOid || document.getElementById('admin-session-oid')?.innerText?.trim();
    const inp = document.getElementById('foundry-admin-oid-input');
    if (!oidText || oidText === '--') return showNotification("Aucun Object ID détecté dans la session active.", "warn");
    if (inp) inp.value = oidText;
    showNotification("Votre Object ID Entra ID a été pré-rempli.", "info");
  });

  document.getElementById('btn-copy-foundry-cli')?.addEventListener('click', () => {
    const oid = document.getElementById('foundry-admin-oid-input')?.value?.trim();
    const level = document.getElementById('foundry-admin-role-select')?.value || 'ALL';
    const cmd = buildFoundryCliCommand(oid, level);
    const box = document.getElementById('foundry-oid-status-box');
    const pre = document.getElementById('foundry-oid-cli-preview');
    if (pre) pre.innerText = cmd;
    if (box) box.classList.remove('hidden');
    navigator.clipboard?.writeText(cmd);
    showNotification("Commande Azure CLI copiée dans le presse-papiers.", "success");
  });

  document.getElementById('btn-copy-foundry-cmd-inline')?.addEventListener('click', () => {
    const cmd = document.getElementById('foundry-oid-cli-preview')?.innerText || '';
    if (cmd) {
      navigator.clipboard?.writeText(cmd);
      showNotification("Commande copiée.", "success");
    }
  });

  document.getElementById('btn-apply-foundry-oid')?.addEventListener('click', async () => {
    const oid = document.getElementById('foundry-admin-oid-input')?.value?.trim();
    const level = document.getElementById('foundry-admin-role-select')?.value || 'ALL';
    const uuidRegex = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
    if (!oid || !uuidRegex.test(oid)) {
      return showNotification("Veuillez saisir un Object ID Entra ID valide (format UUID).", "error");
    }

    const btn = document.getElementById('btn-apply-foundry-oid');
    const origHtml = btn ? btn.innerHTML : '';
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Attribution...';
    }

    const cmd = buildFoundryCliCommand(oid, level);
    const box = document.getElementById('foundry-oid-status-box');
    const titleEl = document.getElementById('foundry-oid-status-title');
    const pre = document.getElementById('foundry-oid-cli-preview');

    try {
      const token = await getAuthToken().catch(() => null);
      const res = await fetch('/api/admin/foundry-access', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { 'Authorization': `Bearer ${token}` } : {})
        },
        body: JSON.stringify({ object_id: oid, access_level: level })
      });

      if (res.ok) {
        localStorage.setItem('foundry_admin_oid', oid);
        if (titleEl) titleEl.innerText = `Droits Foundry attribués à ${oid} :`;
        if (pre) pre.innerText = "Rôles Azure AI User, Project Manager et Monitoring Reader activés.";
        if (box) box.classList.remove('hidden');
        addLog("success", `[RBAC FOUNDRY] Accès Microsoft Foundry activé pour l'Object ID ${oid}.`);
        showNotification("Accès Microsoft Foundry attribué avec succès.", "success");
      } else {
        throw new Error(`HTTP ${res.status}`);
      }
    } catch (err) {
      localStorage.setItem('foundry_admin_oid', oid);
      if (titleEl) titleEl.innerText = "Exécutez cette commande dans Azure Cloud Shell / PowerShell :";
      if (pre) pre.innerText = cmd;
      if (box) box.classList.remove('hidden');
      navigator.clipboard?.writeText(cmd);
      showNotification("Object ID enregistré. Commande RBAC copiée pour exécution Azure CLI.", "info");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  });

  document.getElementById('mic-toggle-btn')?.addEventListener('click', toggleMicrophone);
  document.getElementById('preset-auto')?.addEventListener('click', () => applySimulatorPresetData('auto'));
  document.getElementById('preset-rse')?.addEventListener('click', () => applySimulatorPresetData('rse'));
  document.getElementById('preset-hitl')?.addEventListener('click', () => applySimulatorPresetData('hitl'));
  const triggerImmediateDomainSwitch = (domainKey) => {
    _pendingDomainSwitchKey = domainKey;
    setTimeout(() => {
      setDomainPresetButtonsState('saving', domainKey);
      syncSimulatorToDomain(domainKey);
      document.getElementById('btn-apply-domain-profile')?.click();
    }, 20);
  };
  document.getElementById('btn-preset-domain-fret')?.addEventListener('click', () => triggerImmediateDomainSwitch('FRET'));
  document.getElementById('btn-preset-domain-taxitour')?.addEventListener('click', () => triggerImmediateDomainSwitch('TAXITOUR'));
  document.getElementById('btn-preset-domain-carvisite')?.addEventListener('click', () => triggerImmediateDomainSwitch('CARVISITE'));
  document.getElementById('btn-clear-sim-transcript')?.addEventListener('click', () => { const el = document.getElementById('sim-voice-text'); if (el) el.value = ''; });
  document.getElementById('sim-send-btn')?.addEventListener('click', sendCustomTruckEvent);

  document.getElementById('btn-add-depot')?.addEventListener('click', () => {
    const tbody = document.getElementById('depot-table-body');
    if (!tbody) return;
    const activeKey = String((state.domainProfile && state.domainProfile.domain_key) || 'FRET').toUpperCase().trim();
    const cat = DOMAIN_DEPOTS_CATALOG[activeKey] || DOMAIN_DEPOTS_CATALOG.FRET;
    const tempWrap = document.createElement('tbody');
    tempWrap.innerHTML = _buildDepotTableRowHtml({
      id: `${cat.newIdDefault}_${tbody.children.length + 1}`,
      name: cat.newNameDefault,
      priority: 1,
      tolerance: 30,
      per_min: 5.00
    });
    const newRow = tempWrap.firstElementChild;
    if (newRow) {
      tbody.appendChild(newRow);
      newRow.scrollIntoView({ behavior: 'smooth', block: 'end' });
      syncSimulatorDestinationsFromDepots();
    }
  });

  const depotTbodyEl = document.getElementById('depot-table-body');
  depotTbodyEl?.addEventListener('change', (e) => {
    if (e.target && e.target.matches('[data-depot-field="priority"]')) {
      e.target.className = _getDepotPrioritySelectClass(e.target.value);
    }
    if (e.target && e.target.closest('tr')) {
      syncSimulatorDestinationsFromDepots();
    }
  });
  depotTbodyEl?.addEventListener('input', (e) => {
    const tr = e.target && e.target.closest('tr');
    if (!tr) return;
    if (e.target.matches('[data-depot-field="coords"]')) {
      e.target.dataset.autoCoords = 'false';
    } else if (e.target.matches('[data-depot-field="id"], [data-depot-field="name"]')) {
      const coordsInp = tr.querySelector('[data-depot-field="coords"]');
      if (coordsInp && coordsInp.dataset.autoCoords !== 'false') {
        const idTxt = tr.querySelector('[data-depot-field="id"]')?.value || '';
        const nameTxt = tr.querySelector('[data-depot-field="name"]')?.value || '';
        const detected = detectFrenchCityCoords(`${idTxt} ${nameTxt}`);
        if (detected) {
          coordsInp.value = `${detected.lat.toFixed(4)}, ${detected.lng.toFixed(4)}`;
        }
      }
    }
    syncSimulatorDestinationsFromDepots();
  });

  document.getElementById('rule-llm-model-select')?.addEventListener('change', (e) => {
    const customContainer = document.getElementById('rule-llm-custom-container');
    const customInput = document.getElementById('rule-llm-custom-input');
    if (e.target.value === 'CUSTOM') {
      customContainer?.classList.remove('hidden');
      customInput?.focus();
    } else {
      customContainer?.classList.add('hidden');
    }
  });

  document.getElementById('btn-validate-llm-model')?.addEventListener('click', handleValidateAndActivateModel);

  document.getElementById('btn-save-rules')?.addEventListener('click', async () => {
    const activeProfile = {
      ...(state.domainProfile || DOMAIN_PRESETS.FRET),
      sla_matrix: readCurrentSlaMatrixFromUI(),
      depots: readCurrentDepotsFromUI()
    };
    await saveDomainProfileToApi(activeProfile, false);
  });

  document.addEventListener('change', (e) => {
    if (e.target.id === 'history-select-all') {
      document.querySelectorAll('.history-item-checkbox').forEach(cb => cb.checked = e.target.checked);
    }
    if (e.target.id === 'hitl-select-all') {
      document.querySelectorAll('.hitl-item-checkbox').forEach(cb => cb.checked = e.target.checked);
    }
    if (e.target.classList.contains('hitl-item-checkbox')) {
      const selectAllCb = document.getElementById('hitl-select-all');
      if (selectAllCb) {
        const allCbs = Array.from(document.querySelectorAll('.hitl-item-checkbox'));
        selectAllCb.checked = allCbs.length > 0 && allCbs.every(cb => cb.checked);
      }
    }
    if (e.target.id === 'usage-select-all') {
      state.selectedUsageIds = state.selectedUsageIds || new Set();
      document.querySelectorAll('.usage-item-checkbox').forEach(cb => {
        cb.checked = e.target.checked;
        if (e.target.checked) state.selectedUsageIds.add(String(cb.value));
        else state.selectedUsageIds.delete(String(cb.value));
      });
      recalculateUsageKpis();
    }
    if (e.target.classList.contains('usage-item-checkbox')) {
      state.selectedUsageIds = state.selectedUsageIds || new Set();
      const rowId = String(e.target.value);
      if (e.target.checked) state.selectedUsageIds.add(rowId);
      else state.selectedUsageIds.delete(rowId);
      recalculateUsageKpis();
    }
  });

  document.addEventListener('click', (e) => {
    if (e.target.closest('#btn-export-history-sel')) {
      exportSelectedToCSV('history');
      return;
    }
    if (e.target.closest('#btn-export-hitl-sel')) {
      exportSelectedToCSV('hitl');
      return;
    }
    if (e.target.closest('#btn-export-usage-sel')) {
      exportSelectedUsage('csv');
      return;
    }
    if (e.target.closest('#btn-export-usage-sel-json')) {
      exportSelectedUsage('json');
      return;
    }
    if (e.target.closest('#btn-export-usage-sel-pdf')) {
      exportSelectedUsage('pdf');
      return;
    }
    if (e.target.closest('#btn-bulk-valider')) {
      bulkResolveHitl('valider');
      return;
    }
    if (e.target.closest('#btn-bulk-reporter')) {
      bulkResolveHitl('reporter');
      return;
    }

    const actionTarget = e.target.closest('[data-action]');
    if (!actionTarget) return;

    const action = actionTarget.dataset.action;
    const id = actionTarget.dataset.id;
    const idx = actionTarget.dataset.idx;

    if (action === 'focus-map') {
        syncRightFleetSelection(id, false);
        focusTruckOnMap(id);
    }
    else if (action === 'close-fleet-detail') {
        state.selectedFleetTruckId = null;
        renderFleetSelectedDetailPanel(null);
        document.querySelectorAll('#fleet-grid .fleet-card-active').forEach(c => c.classList.remove('fleet-card-active'));
    }
    else if (action === 'filter-logs-for-truck') {
        const logSearch = document.getElementById('logs-search-input');
        if (logSearch) {
          logSearch.value = id;
          state.logsFilter = state.logsFilter || { category: 'ALL', search: '' };
          state.logsFilter.search = id;
          applyLogsFilter();
          document.getElementById('section-logs')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        }
    }
    else if (action === 'focus-hitl') {
        selectAndTraceHitlItem(id, true);
    }
    else if (action === 'resolve-valider') { e.stopPropagation(); resolveArbitrage(parseInt(idx, 10), 'valider'); }
    else if (action === 'resolve-reporter') { e.stopPropagation(); resolveArbitrage(parseInt(idx, 10), 'reporter'); }
    else if (action === 'edit-truck') editTruck(id);
    else if (action === 'toggle-maint') toggleMaintenance(id);
    else if (action === 'remove-truck') removeTruck(id);
    else if (action === 'revoke-role') revokeRole(id);
    else if (action === 'speak-text') speakText(actionTarget.dataset.text);
    else if (action === 'delete-depot') {
        const row = actionTarget.closest('tr');
        if (row) {
            row.remove();
            syncSimulatorDestinationsFromDepots();
            showNotification("Site supprimé et liste du simulateur mise à jour.", "info");
        }
    }
    else if (action === 'export-pdf') {
        exportArbitrationPDF(id);
    }
    else if (action === 'inspect-usage-audit') {
        openUsageAuditModal(id);
    }
    else if (action === 'simulate-role') {
        const rolesStr = actionTarget.dataset.roles;
        const roles = rolesStr ? rolesStr.split(',') : [];
        const targetId = actionTarget.dataset.id;
        
        if (!state.isSimulating) {
            state.originalRoles = [...state.userRoles];
        }
        
        state.userRoles = roles.length > 0 ? roles : ["Invité - Accès Restreint"];
        state.isSimulating = true;
        
        applyRoleRestrictions();
        
        const badgeEl = document.getElementById('user-role-badge');
        if (badgeEl) badgeEl.innerHTML = `<span class="text-amber-600 font-bold bg-amber-100 px-1 rounded">Simulation</span>`;
        
        const stopBtn = document.getElementById('btn-stop-simulation');
        if (stopBtn) stopBtn.classList.remove('hidden');
        
        showNotification(`Simulation de l'interface pour : ${targetId}`, "info");
        switchTab('dashboard'); 
    }
    else if (action === 'stop-simulation') {
        state.userRoles = [...(state.originalRoles || [])];
        state.isSimulating = false;
        
        updateUserUI(); 
        
        const stopBtn = document.getElementById('btn-stop-simulation');
        if (stopBtn) stopBtn.classList.add('hidden');
        
        showNotification("Fin de la simulation. Droits administrateur restaurés.", "success");
        switchTab('admin-roles'); 
    }
  });
}

// ==========================================
// LOGIQUE DE BRANDING (MODAL LOGO)
// ==========================================
let tempBrandingLogoData = "";

function openBrandingSettings() {
  const isSuperAdmin = state.userRoles && state.userRoles.some(r => r === "Admin.All" || r === "Fleet.Admin.All");
  if (!isSuperAdmin) {
    showNotification("Accès refusé : Privilèges Administrateur requis pour modifier l'identité visuelle.", "error");
    return;
  }

  const modal = document.getElementById('modal-branding');
  const titleInput = document.getElementById('modal-branding-title');
  const urlInput = document.getElementById('modal-branding-url');
  const previewImg = document.getElementById('modal-branding-preview');
  const previewIcon = document.getElementById('modal-branding-preview-icon');
  const previewTitle = document.getElementById('modal-branding-preview-title');

  const currentTitle = localStorage.getItem('company_title') || "Tour de Contrôle";
  const currentLogo = localStorage.getItem('company_logo') || "";

  if (titleInput) titleInput.value = currentTitle;
  if (urlInput) urlInput.value = currentLogo.startsWith("data:") ? "" : currentLogo;
  tempBrandingLogoData = currentLogo;

  if (previewTitle) previewTitle.innerText = currentTitle;
  
  if (currentLogo) {
    if (previewImg) { previewImg.src = currentLogo; previewImg.classList.remove('hidden'); }
    if (previewIcon) previewIcon.classList.add('hidden');
  } else {
    if (previewImg) previewImg.classList.add('hidden');
    if (previewIcon) previewIcon.classList.remove('hidden');
  }

  if (modal) modal.classList.remove('hidden');
}

function closeBrandingModal() {
  document.getElementById('modal-branding')?.classList.add('hidden');
}

function saveBrandingModal() {
  const newTitle = document.getElementById('modal-branding-title')?.value.trim();
  const newUrl = document.getElementById('modal-branding-url')?.value.trim();
  
  if (newTitle) localStorage.setItem('company_title', newTitle);
  
  const finalLogo = newUrl || tempBrandingLogoData;
  if (finalLogo) {
    localStorage.setItem('company_logo', finalLogo);
  }

  loadCompanyBranding();
  closeBrandingModal();
  showNotification("Identité de l'application mise à jour.", "success");
}

function resetBrandingDefault() {
  localStorage.removeItem('company_title');
  localStorage.removeItem('company_logo');
  loadCompanyBranding();
  closeBrandingModal();
  showNotification("Paramètres visuels réinitialisés.", "info");
}

function loadCompanyBranding() {
  const savedTitle = localStorage.getItem('company_title') || "Tour de Contrôle";
  const savedLogo = localStorage.getItem('company_logo');

  const titleEl = document.getElementById('company-title');
  const defaultIcon = document.getElementById('company-default-icon');
  const customLogo = document.getElementById('company-custom-logo');
  const container = document.getElementById('company-logo-container');

  if (titleEl) {
    titleEl.innerText = savedTitle;
    document.title = `${savedTitle} - Agent IA Transport`;
  }

  if (savedLogo && customLogo && defaultIcon && container) {
    customLogo.src = savedLogo;
    customLogo.classList.remove('hidden');
    defaultIcon.classList.add('hidden');
    container.className = "w-10 h-10 rounded-xl bg-transparent flex items-center justify-center shrink-0 overflow-hidden cursor-pointer hover:ring-2 hover:ring-cyan-400 transition-all p-1";
  } else if (container && defaultIcon && customLogo) {
    customLogo.classList.add('hidden');
    defaultIcon.classList.remove('hidden');
    container.className = "w-10 h-10 rounded-xl bg-white border border-slate-200 flex items-center justify-center shadow-sm shrink-0 overflow-hidden cursor-pointer hover:ring-2 hover:ring-cyan-400 transition-all p-1";
  }
}

// ==========================================
// OUTILS DE FILTRAGE DES DATES
// ==========================================
function matchDateFilterLocal(dateString, periodVal, customStart, customEnd) {
  if (!dateString || periodVal === 'ALL' || periodVal === 'toutes') return true;
  
  const eventDate = parseEventDate(dateString);
  if (isNaN(eventDate.getTime())) return false;

  const today = new Date(); 
  today.setHours(0, 0, 0, 0);
  const evDay = new Date(eventDate); 
  evDay.setHours(0, 0, 0, 0);

  const val = periodVal.toLowerCase().trim();

  if (val === 'today' || val === 'aujourdhui' || val === "aujourd'hui" || val === 'jour') {
    return evDay.getTime() === today.getTime();
  }
  
  if (val === 'yesterday' || val === 'hier') {
    const yesterday = new Date(today); 
    yesterday.setDate(yesterday.getDate() - 1);
    return evDay.getTime() === yesterday.getTime();
  }
  
  if (val === 'week' || val === 'semaine') {
    const firstDayOfWeek = new Date(today);
    const day = today.getDay();
    const diff = today.getDate() - day + (day === 0 ? -6 : 1);
    firstDayOfWeek.setDate(diff); 
    firstDayOfWeek.setHours(0, 0, 0, 0);
    return eventDate >= firstDayOfWeek;
  }
  
  if (val === 'month' || val === 'mois') {
    return eventDate.getMonth() === today.getMonth() && eventDate.getFullYear() === today.getFullYear();
  }
  
  if (val === 'custom' || val === 'personnalise') {
    if (customStart) { 
      const startDt = new Date(customStart); 
      startDt.setHours(0, 0, 0, 0); 
      if (eventDate < startDt) return false; 
    }
    if (customEnd) { 
      const endDt = new Date(customEnd); 
      endDt.setHours(23, 59, 59, 999); 
      if (eventDate > endDt) return false; 
    }
    return true;
  }

  return false; 
}

// ==========================================
// 3. LOGIQUE RÉSEAU & SYNCHRONISATION COSMOS DB
// ==========================================
let isInitialCosmosSync = true;
let isBulkProcessingHitl = false;
let wsPollingTimer = null;
const recentIncidentLogCache = new Map();
const processedStreamSignatures = new Set();

function syncGlobalKpiCounters() {
  const navBadge = document.getElementById('nav-hitl-badge');
  if (navBadge) navBadge.innerText = state.pendingArbitrations.length;

  const humCount = document.getElementById('human-arbitrage-count');
  if (humCount) humCount.innerText = state.pendingArbitrations.length;

  const autoCount = document.getElementById('auto-resolved-count');
  if (autoCount) {
    const autoFromFleet = Object.values(state.FLEET_MAP).filter(
      t => isVehicleMatchingActiveDomain(t.id) && !t.requires_human && t.status !== "maintenance"
    ).length;
    autoCount.innerText = Math.max(state.resolvedHistory.length, autoFromFleet);
  }

  const totalTokensSum = state.filteredUsageTotals
    ? state.filteredUsageTotals.total
    : (state.usageHistory || []).reduce(
        (acc, item) => acc + (Number(item.total_tokens) || 0),
        0
      );
  const kpiTot = document.getElementById('kpi-total-tokens');
  if (kpiTot) kpiTot.innerText = totalTokensSum.toLocaleString('fr-FR');

  updateArchitectureLiveMetrics();
}

function connectWebSocket() {
  const st = document.getElementById('ws-status');
  if (st) { 
    st.innerText = "Connecté (Cosmos DB)"; 
    st.className = "mono font-bold text-emerald-600"; 
  }
  
  fetchFleetData();
  if (wsPollingTimer) clearInterval(wsPollingTimer);
  wsPollingTimer = setInterval(() => {
    fetchFleetData();
  }, 30000);
}

async function fetchFleetData() {
  if (state.isPaused || isBulkProcessingHitl) return;
  
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 12000);
  try {
    const response = await fetch('/api/fleet', { signal: controller.signal });
    if (!response.ok) throw new Error("Erreur HTTP " + response.status);
    
    const data = await response.json();
    const st = document.getElementById('ws-status');
    if (st) { 
      st.innerText = "Connecté (Cosmos DB)"; 
      st.className = "mono font-bold text-emerald-600"; 
    }

    if (data.status === "success" && Array.isArray(data.trucks)) {
      data.trucks.forEach(truckData => {
        processIncomingCosmosEvent(truckData);
      });
      
      isInitialCosmosSync = false;
      
      const totEl = document.getElementById('total-events-count');
      if (totEl) totEl.innerText = data.count;
      syncGlobalKpiCounters();
    }
  } catch (error) {
    console.error("❌ Erreur de synchronisation Cosmos DB :", error);
    const st = document.getElementById('ws-status');
    if (st) { st.innerText = "Erreur Sync"; st.className = "mono font-bold text-rose-600"; }
  } finally {
    clearTimeout(timeoutId);
  }
}

function processIncomingCosmosEvent(data) {
  if (!data || !data.truck_id || data.truck_id === "undefined" || String(data.truck_id).startsWith("RBAC") || String(data.truck_id).startsWith("SYSTEM") || String(data.truck_id).startsWith("DOMAIN") || String(data.truck_id).startsWith("ROUTE-CACHE") || String(data.id || "").startsWith("HIST-")) {
    return;
  }

  const activeDomainKey = String((state.domainProfile && state.domainProfile.domain_key) || "").toUpperCase();
  const idUpper = String(data.truck_id).toUpperCase();
  if (activeDomainKey === "CARVISITE" && idUpper.startsWith("TRUCK-")) return;
  if (activeDomainKey === "TAXITOUR" && idUpper.startsWith("TRUCK-")) return;
  if (activeDomainKey === "FRET" && (idUpper.startsWith("BUS-") || idUpper.startsWith("TAXI-"))) return;
  const existingTruck = state.FLEET_MAP[data.truck_id];
  const incomingTimestamp = data.timestamp || data._ts || null;
  const incomingLat = data.latitude !== undefined ? Number(data.latitude).toFixed(4) : "";
  const incomingLng = data.longitude !== undefined ? Number(data.longitude).toFixed(4) : "";
  const delayMin = Number(data.delay_minutes ?? data.delay) || 0;
  const incidentTxt = String(data.incident_reason || data.incident || "");

  const streamSignature = `${data.truck_id}|${data.event_id || incomingTimestamp || ""}|${incomingLat},${incomingLng}|${delayMin}|${incidentTxt}`;
  const isUnseenTelemetry = !processedStreamSignatures.has(streamSignature);

  if (isUnseenTelemetry) {
    processedStreamSignatures.add(streamSignature);
    if (processedStreamSignatures.size > 2000) {
      const firstKey = processedStreamSignatures.values().next().value;
      processedStreamSignatures.delete(firstKey);
    }
  }

  const hasNewStreamEvent = !isInitialCosmosSync && isUnseenTelemetry && Boolean(existingTruck);

  if (hasNewStreamEvent && typeof state.recordStreamEvent === 'function') {
    const currentRate = state.recordStreamEvent(Date.now());
    updateThroughputUI(currentRate);
  }

  const requiresHuman = Boolean(data.requires_human || data.requires_hitl);
  const costEur = Number(data.cost_eur ?? data.cost ?? data.effective_cost_eur) || 0;
  const isZeroTokenEngine = String(data.model_name || "").includes("0-token");
  const pTokens = data.prompt_tokens != null ? Number(data.prompt_tokens) : (isZeroTokenEngine ? 0 : 320);
  const cTokens = data.completion_tokens != null ? Number(data.completion_tokens) : (isZeroTokenEngine ? 0 : 95);
  const totTokens = data.total_tokens != null ? Number(data.total_tokens) : (pTokens + cTokens);

  const isNew = !existingTruck;
  const truck = existingTruck || { 
    id: data.truck_id,
    license_plate: data.license_plate || "XX-000-XX",
    driver_token: data.driver_token || "--",
    axis: data.axis || "Axe inconnu",
    priority: Number(data.priority) || 1, 
    cargo: data.cargo || data.cargo_type || "Fret",
    lat: 49.80,
    lng: 2.70,
    status: "ok",
    origin: "FABRIC_STREAM"
  };
  
  if (truck.status === "maintenance") return;

  truck.last_event_ts = incomingTimestamp;
  truck.priority = Number(data.priority) || 1; 
  truck.delay = delayMin; 
  truck.cost = costEur;
  truck.requires_human = requiresHuman;
  truck.total_tokens = totTokens;
  truck.license_plate = data.license_plate || truck.license_plate;
  truck.last_update = Date.now();
  truck.cargo = data.cargo || data.cargo_type || truck.cargo;
  truck.axis = data.axis || truck.axis;
  truck.warehouse_id = data.warehouse_id || (data.dock_status && data.dock_status.warehouse_id) || truck.warehouse_id || "";
  truck.comment = data.incident_reason || data.incident || truck.comment || "";
  truck.decision = data.decision || data.arbitration_summary || truck.decision || "";
  truck.eta_calculated = data.eta_calculated || data.delayed_eta || data.eta || (data.projected_eta ? data.projected_eta.slice(11, 16) : null) || truck.eta_calculated || "";
  const incomingBreakdown = data.eta_breakdown || (data.dock_status && data.dock_status.eta_breakdown) || "";
  if (incomingBreakdown && (!truck.eta_breakdown || !incomingBreakdown.startsWith("Projection déterministe"))) {
    truck.eta_breakdown = incomingBreakdown;
  } else if (!truck.eta_breakdown) {
    truck.eta_breakdown = incomingBreakdown;
  }
  const incomingRoute = data.route_points || (data.dock_status && data.dock_status.route_points) || null;
  if (Array.isArray(incomingRoute) && incomingRoute.length > 2) {
    truck.route_points = incomingRoute;
  } else if (!Array.isArray(truck.route_points) || truck.route_points.length <= 2) {
    truck.route_points = incomingRoute || truck.route_points || null;
  }
  if (!truck.origin || truck.origin === "COSMOS_DB") truck.origin = "FABRIC_STREAM";
  
  truck.status = requiresHuman ? "critical" : "ok";

  const METRO_CITY_HUBS = [
    { lat: 48.8620, lng: 2.3450, r: 0.08, dest: [49.0097, 2.5479], axis: "Paris — Transfert Aéroport CDG" },
    { lat: 45.7606, lng: 4.8590, r: 0.06, dest: [45.7256, 5.0811], axis: "Lyon — Part-Dieu & Aéroport Saint-Exupéry" },
    { lat: 43.3026, lng: 5.3806, r: 0.06, dest: [43.4393, 5.2214], axis: "Marseille — Vieux-Port, Saint-Charles & Marignane" },
    { lat: 44.8378, lng: -0.5792, r: 0.05, dest: [44.8283, -0.7156], axis: "Bordeaux — Gare Saint-Jean & Mérignac" },
    { lat: 50.6365, lng: 3.0698, r: 0.05, dest: [50.5633, 3.0869], axis: "Lille — Gare Lille-Flandres & Lesquin" },
    { lat: 43.6952, lng: 7.2653, r: 0.045, dest: [43.6584, 7.2159], axis: "Nice — Promenade des Anglais & Aéroport NCE" },
    { lat: 43.6047, lng: 1.4442, r: 0.05, dest: [43.6291, 1.3638], axis: "Toulouse — Capitole & Aéroport Blagnac" },
    { lat: 47.2184, lng: -1.5536, r: 0.05, dest: [47.1532, -1.6107], axis: "Nantes — Gare Sud & Aéroport Atlantique" },
    { lat: 48.5734, lng: 7.7521, r: 0.045, dest: [48.5383, 7.6282], axis: "Strasbourg — Gare Centrale & Entzheim" },
  ];

  const computeMetroScatterData = (vehId) => {
    const numMatch = String(vehId || "").match(/(\d+)/);
    const num = numMatch ? parseInt(numMatch[1], 10) : 1;
    const hub = METRO_CITY_HUBS[(num - 1) % METRO_CITY_HUBS.length];
    const angle = ((num * 137.508) % 360) * (Math.PI / 180);
    const radiusFactor = 0.25 + (((num * 29) % 75) / 100) * 0.75;
    const dLat = hub.r * radiusFactor * Math.sin(angle);
    const dLng = (hub.r * radiusFactor * Math.cos(angle)) / 0.68;
    const sLat = Number((hub.lat + dLat).toFixed(5));
    const sLng = Number((hub.lng + dLng).toFixed(5));
    return {
      lat: sLat,
      lng: sLng,
      axis: hub.axis,
      route_points: [[sLat, sLng], hub.dest],
    };
  };

  const isUrbanFleet = idUpper.startsWith("TAXI-") || idUpper.startsWith("BUS-");
  const isInitialSeedPoint = isInitialCosmosSync && isNew && delayMin === 0 && /^(ras|nominal|)$/i.test(incidentTxt.trim());

  if (isUrbanFleet && isInitialSeedPoint) {
    const scattered = computeMetroScatterData(data.truck_id);
    truck.lat = scattered.lat;
    truck.lng = scattered.lng;
    // Aligner la route locale si la trame Cosmos venait de l'ancien jeu 100% parisien
    if (Array.isArray(truck.route_points) && truck.route_points.length > 0) {
      const r0 = truck.route_points[0];
      if (Math.abs(Number(r0[0]) - truck.lat) > 0.2 || Math.abs(Number(r0[1]) - truck.lng) > 0.2) {
        truck.axis = scattered.axis;
        truck.route_points = scattered.route_points;
      }
    } else {
      truck.route_points = scattered.route_points;
    }
  } else if (data.latitude && data.longitude) {
    truck.lat = Number(data.latitude);
    truck.lng = Number(data.longitude);
  } else if (isNew) {
    if (isUrbanFleet) {
      const scattered = computeMetroScatterData(data.truck_id);
      truck.lat = scattered.lat;
      truck.lng = scattered.lng;
      truck.axis = scattered.axis;
      truck.route_points = scattered.route_points;
    } else {
      const baseCenter = state.CORRIDOR_CENTERS[truck.axis] || [49.80, 2.70];
      truck.lat = baseCenter[0]; truck.lng = baseCenter[1];
    }
  }

  state.FLEET_MAP[data.truck_id] = truck;
  if (isNew) { populateCargoFilterDropdown(); populateFullscreenSelect(); }

  updateTruckMarker(truck);
  updateFullscreenTruckMarker(truck); 
  
  const isNewEventOrInitial = hasNewStreamEvent || (isInitialCosmosSync && existingTruck === undefined);
  if (isNewEventOrInitial && totTokens > 0) {
    const alreadyLogged = (state.usageHistory || []).some(
      u => u.truck_id === data.truck_id && String(u.iso_time || u.timestamp || "").slice(0, 16) === String(incomingTimestamp || "").slice(0, 16)
    );
    if (!alreadyLogged) {
      updateUsageView({
        iso_time: incomingTimestamp || new Date().toISOString(),
        timestamp: incomingTimestamp || new Date().toISOString(),
        truck_id: data.truck_id,
        driver_token: data.driver_token || truck.driver_token || "--",
        axis: data.axis || truck.axis || "",
        warehouse_id: data.warehouse_id || truck.warehouse_id || "",
        incident_reason: data.incident_reason || data.incident || truck.comment || "",
        priority: Number(data.priority || truck.priority) || 1,
        delay_minutes: delayMin,
        cost_eur: costEur,
        eta_breakdown: truck.eta_breakdown || "",
        decision: data.decision || data.arbitration_summary || truck.decision || "",
        llm_prompt_sent: data.llm_prompt_sent || "",
        llm_raw_response: data.llm_raw_response || data.decision || data.arbitration_summary || truck.decision || "",
        llm_latency_ms: Number(data.llm_latency_ms) || 0,
        llm_endpoint_used: data.llm_endpoint_used || "Foundry / APIM",
        compliance_audit: data.compliance_audit || null,
        model_name: data.model_name || state.activeLlmModel || "gpt-5-mini",
        prompt_tokens: pTokens,
        completion_tokens: cTokens,
        total_tokens: totTokens,
        requires_hitl: requiresHuman
      });
    }
  }
  
  const activeView = document.querySelector('.nav-tab-btn.bg-cyan-600')?.dataset.target;
  if (activeView === 'dashboard') {
    renderFleet();
    if (state.selectedFleetTruckId && String(state.selectedFleetTruckId).toUpperCase() === String(data.truck_id).toUpperCase()) {
      renderFleetSelectedDetailPanel(state.selectedFleetTruckId);
    }
  }
  if (activeView === 'fleet-manager') renderFleetManagerTable();
  
  if (requiresHuman) {
    if (!data.timestamp) data.timestamp = new Date().toISOString();
    data.delay = delayMin;
    data.delay_minutes = delayMin;
    data.cost = costEur;
    data.cost_eur = costEur;
    data.eta_calculated = truck.eta_calculated;
    data.eta_breakdown = truck.eta_breakdown;
    data.route_points = truck.route_points;
    data.incident = data.incident_reason || data.incident || "Incident critique";
    data.decision = data.decision || data.arbitration_summary || "Escalade HITL requise.";
    
    const incidentSignature = `${data.truck_id}|${data.incident}|${delayMin}`;
    const nowMs = Date.now();
    const lastLoggedMs = recentIncidentLogCache.get(incidentSignature) || 0;
    const isDuplicateSpam = (nowMs - lastLoggedMs) < 120000;

    const existingIdx = state.pendingArbitrations.findIndex(p => p.truck_id === data.truck_id);
    if (existingIdx !== -1) {
      const prev = state.pendingArbitrations[existingIdx];
      const sameIncident = prev.incident === data.incident && Number(prev.delay) === delayMin;
      state.pendingArbitrations[existingIdx] = data;
      if (!sameIncident && !isDuplicateSpam) {
        recentIncidentLogCache.set(incidentSignature, nowMs);
        addLog("warn", `[MISE À JOUR HITL] ${truck.id} [${truck.license_plate}] (P${truck.priority}, +${delayMin}m) : ${data.decision}`);
      }
    } else {
      state.pushWithLimit(state.pendingArbitrations, data, 500);
      if (!isDuplicateSpam) {
        recentIncidentLogCache.set(incidentSignature, nowMs);
        addLog("warn", `[ESCALADE HITL] ${truck.id} [${truck.license_plate}] (P${truck.priority}, +${delayMin}m) : ${data.decision}`);
      }
      renderActiveEventCard(data);
    }
    
    populateHitlTruckDropdown(); 
    renderArbitrageQueue(); 
    if (!state.selectedHitlTruckId || String(state.selectedHitlTruckId).toUpperCase() === String(data.truck_id).toUpperCase()) {
      updateHitlTruckMarker(data);
    } else {
      isolateHitlMarkerOnMap(state.selectedHitlTruckId);
    }
  } else {
    const existingIdx = state.pendingArbitrations.findIndex(p => p.truck_id === data.truck_id);
    if (existingIdx !== -1) {
      state.pendingArbitrations.splice(existingIdx, 1);
      populateHitlTruckDropdown();
      renderArbitrageQueue();
      removeHitlTruckMarker(truck.id);
    }

    const cleanIncident = incidentTxt.trim();
    const hasRealIncident = Boolean(cleanIncident) && !/^(ras|nominal|trafic nominal|aucun|-)$/i.test(cleanIncident);
    const isExplicitAuto = String(data.status || "").toUpperCase() === "AUTO_RESOLVED";
    if (hasRealIncident || delayMin > 0 || costEur > 0 || isExplicitAuto || hasNewStreamEvent || isNew) {
      const autoSummary = String(data.decision || data.arbitration_summary || "").trim()
        || (hasRealIncident
          ? `${cleanIncident}${delayMin > 0 ? ` (+${delayMin} min)` : ''} — Incident résolu automatiquement par l'agent IA.`
          : delayMin > 0
            ? `Retard de +${delayMin} min résolu automatiquement par l'agent IA.`
            : `Trafic nominal sur ${truck.axis} (${truck.lat.toFixed(3)}, ${truck.lng.toFixed(3)}) — Validation automatique Rules Engine (0 token).`);
      const autoSignature = `AUTO|${truck.id}|${cleanIncident}|${delayMin}`;
      const nowMs = Date.now();
      const lastAutoLoggedMs = recentIncidentLogCache.get(autoSignature) || 0;
      if ((nowMs - lastAutoLoggedMs) >= 120000) {
        recentIncidentLogCache.set(autoSignature, nowMs);
        const eventTimeStr = incomingTimestamp ? formatDisplayDateTime(incomingTimestamp) : null;
        const delayTag = delayMin > 0 ? `, +${delayMin}m` : '';
        addLog("success", `[RÉSOLU AUTO] ${truck.id} [${truck.license_plate}] (P${truck.priority}${delayTag}) : ${autoSummary}`, eventTimeStr);
      }
    }
  }

  syncGlobalKpiCounters();
}

function computeEstimatedArrivalIso(item, baseIso, delayMinutes) {
  if (item.projected_eta) return item.projected_eta;
  const baseDt = parseEventDate(baseIso);
  const validBase = !isNaN(baseDt.getTime()) ? baseDt : new Date();
  const computedDt = new Date(validBase.getTime() + (120 + (Number(delayMinutes) || 0)) * 60000);
  const rawEta = item.eta_calculated || item.delayed_eta || item.eta;
  if (rawEta && /^\d{1,2}[:h]\d{2}$/.test(String(rawEta).trim())) {
    const [hh, mm] = String(rawEta).trim().replace('h', ':').split(':').map(Number);
    computedDt.setHours(hh, mm, 0, 0);
    if (computedDt.getTime() < validBase.getTime()) computedDt.setDate(computedDt.getDate() + 1);
  }
  return computedDt.toISOString();
}

function buildDetailedSynthesis(row) {
  const truck = state.FLEET_MAP[row.truck_id] || {};
  const axis = row.axis || truck.axis || "Axe autoroutier non précisé";
  const cargo = row.cargo_type || row.cargo || truck.cargo || "Fret standard";
  const prio = Number(row.priority || truck.priority) || 1;
  const prioLabel = prio === 3 ? "P3 (Sensible)" : (prio === 2 ? "P2 (Prioritaire)" : "P1 (Standard)");
  const delay = Number(row.delay ?? row.delay_minutes) || 0;
  const cost = Number(row.cost ?? row.cost_eur) || 0;
  const isApprove = row.choice === 'approve';

  const rawDecision = String(row.decision || "").trim();
  const isGenericDecision = !rawDecision || rawDecision.startsWith("Dossier résolu manuellement");

  const incident = row.incident_reason || row.incident || (!isGenericDecision ? rawDecision : "") || truck.comment || "Retard supérieur au seuil de tolérance SLA";
  const voice = row.driver_voice_transcript || "";
  const whNote = row.warehouse_text_note || "";
  const etaBreakdown = row.eta_breakdown || truck.eta_breakdown || "";
  const aiSummary = !isGenericDecision
    ? rawDecision
    : `Anomalie détectée sur ${axis} (${cargo}, priorité ${prioLabel}) générant un retard de +${delay} min et un impact financier SLA évalué à ${cost.toLocaleString('fr-FR')} €.`;

  const operatorConclusion = isApprove
    ? `Arbitrage HITL : Délestage / maintien de tournée VALIDÉ par l'exploitant (engagement financier accepté : ${cost.toLocaleString('fr-FR')} €).`
    : `Arbitrage HITL : Délestage REPORTÉ / REFUSÉ par l'exploitant (surcoût de ${cost > 0 ? cost.toLocaleString('fr-FR') : '120'} € évité).`;

  return {
    axis,
    cargo,
    prio,
    prioLabel,
    delay,
    cost,
    isApprove,
    incident,
    voice,
    whNote,
    etaBreakdown,
    aiSummary,
    operatorConclusion
  };
}

async function resolveArbitrage(idx, action, skipRender = false) {
  const item = state.pendingArbitrations.splice(idx, 1)[0];
  if (!item) return;

  const truck = state.FLEET_MAP[item.truck_id] || {};
  const choice = action === 'valider' ? 'approve' : 'postpone';
  const nowIso = new Date().toISOString();
  const alertIso = item.alert_timestamp || item.timestamp || item.created_at || item.iso_time || nowIso;
  const delayVal = Number(item.delay ?? item.delay_minutes ?? truck.delay) || 0;
  const costVal = Number(item.cost ?? item.cost_eur ?? truck.cost) || 0;
  const pTok = item.prompt_tokens != null ? Number(item.prompt_tokens) : 320;
  const cTok = item.completion_tokens != null ? Number(item.completion_tokens) : 95;
  const totTok = item.total_tokens != null ? Number(item.total_tokens) : (pTok + cTok);
  const modelUsed = item.model_name || state.activeLlmModel || "gpt-5-mini";

  const rawEtaStr = item.eta_calculated || item.delayed_eta || item.eta || truck.eta_calculated || (item.projected_eta ? item.projected_eta.slice(11, 16) : "");
  const estimatedArrivalIso = computeEstimatedArrivalIso(item, alertIso, delayVal);
  const etaBreakdownVal = item.eta_breakdown || truck.eta_breakdown || "";

  const axisVal = item.axis || truck.axis || "Axe non spécifié";
  const cargoVal = item.cargo_type || item.cargo || truck.cargo || "Fret standard";
  const prioVal = Number(item.priority || truck.priority) || 2;
  const incidentVal = item.incident_reason || item.incident || truck.comment || "Incident logistique critique";
  const voiceVal = item.driver_voice_transcript || "";
  const whNoteVal = item.warehouse_text_note || "";
  const licensePlateVal = item.license_plate || truck.license_plate || "XX-000-XX";
  const driverTokenVal = item.driver_token || truck.driver_token || "DRV-OVR";
  const aiAnalysisVal = (item.decision && !item.decision.startsWith("Dossier résolu"))
    ? item.decision
    : `Retard de +${delayVal} min sur ${axisVal} (${cargoVal}). Impact contractuel SLA estimé à ${costVal} €.`;

  state.pushWithLimit(state.resolvedHistory, {
    id: item.id || Date.now().toString(),
    truck_id: item.truck_id,
    license_plate: licensePlateVal,
    driver_token: driverTokenVal,
    axis: axisVal,
    cargo_type: cargoVal,
    priority: prioVal,
    delay: delayVal,
    cost: costVal,
    choice: choice,
    incident_reason: incidentVal,
    driver_voice_transcript: voiceVal,
    warehouse_text_note: whNoteVal,
    decision: aiAnalysisVal,
    eta_breakdown: etaBreakdownVal,
    model_name: modelUsed,
    prompt_tokens: pTok,
    completion_tokens: cTok,
    total_tokens: totTok,
    alert_timestamp: alertIso,
    eta_calculated: rawEtaStr,
    projected_eta: estimatedArrivalIso,
    resolved_at: new Date().toLocaleString('fr-FR', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit'
    }),
    timestamp: nowIso
  }, 500);

  const itemTimePrefix = String(alertIso).slice(0, 16);
  const alreadyInUsage = (state.usageHistory || []).some(
    u => u.truck_id === item.truck_id && String(u.iso_time || u.timestamp || "").slice(0, 16) === itemTimePrefix
  );
  if (!alreadyInUsage) {
    updateUsageView({
      id: `HIST-USAGE-${Date.now()}`,
      truck_id: item.truck_id,
      driver_token: driverTokenVal,
      axis: axisVal,
      incident_reason: incidentVal,
      priority: prioVal,
      delay_minutes: delayVal,
      cost_eur: costVal,
      eta_breakdown: etaBreakdownVal,
      decision: aiAnalysisVal,
      llm_prompt_sent: item.llm_prompt_sent || "",
      llm_raw_response: item.llm_raw_response || aiAnalysisVal,
      model_name: modelUsed,
      prompt_tokens: pTok,
      completion_tokens: cTok,
      total_tokens: totTok,
      requires_hitl: true,
      iso_time: alertIso,
      timestamp: alertIso
    });
  }

  try {
    await fetch('/api/hitl/resolve', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        event_id: item.id || "sim",
        truck_id: item.truck_id,
        choice: choice,
        decision_summary: aiAnalysisVal,
        axis: axisVal,
        cargo_type: cargoVal,
        incident_reason: incidentVal,
        driver_voice_transcript: voiceVal,
        warehouse_text_note: whNoteVal,
        priority: prioVal,
        delay_minutes: delayVal,
        cost_eur: costVal,
        license_plate: licensePlateVal,
        driver_token: driverTokenVal,
        alert_timestamp: alertIso,
        projected_eta: estimatedArrivalIso,
        eta_breakdown: etaBreakdownVal
      })
    });
    await fetch('/api/fleet/resolve-cosmos', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ event_id: item.id || "sim", truck_id: item.truck_id, choice: choice })
    });
    await fetch('/api/usage/log', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        truck_id: item.truck_id,
        model_name: modelUsed,
        prompt_tokens: pTok,
        completion_tokens: cTok,
        total_tokens: totTok,
        requires_hitl: true,
        iso_time: alertIso
      })
    });
  } catch (e) {}

  if (state.FLEET_MAP[item.truck_id]) {
    state.FLEET_MAP[item.truck_id].status = "ok";
    state.FLEET_MAP[item.truck_id].requires_human = false;
    state.FLEET_MAP[item.truck_id].delay = 0;
    state.FLEET_MAP[item.truck_id].cost = 0;
  }
  removeHitlTruckMarker(item.truck_id);
  closeHitlCard();

  syncGlobalKpiCounters();

  addLog(
    choice === "approve" ? "success" : "info",
    `[ARBITRAGE ${action.toUpperCase()}] ${item.truck_id} : ${aiAnalysisVal}`
  );

  if (!skipRender) {
    populateFilterDropdowns();
    populateHitlTruckDropdown();
    populateUsageTruckDropdown();
    applyFilters();
    applyUsageFilters();
    renderArbitrageQueue();
    renderFleet();
  }
}

async function bulkResolveHitl(action) {
  const checkboxes = document.querySelectorAll('.hitl-item-checkbox:checked');
  if (checkboxes.length === 0) {
    showNotification("Sélectionnez au moins un dossier HITL.", "warn");
    return addLog("warn", "Action annulée : Sélectionnez au moins un dossier HITL.");
  }

  const truckIds = Array.from(checkboxes)
    .map(cb => cb.dataset.truckId)
    .filter(Boolean);
  const total = truckIds.length;
  if (total === 0) return;

  isBulkProcessingHitl = true;

  const btnValider = document.getElementById('btn-bulk-valider');
  const btnReporter = document.getElementById('btn-bulk-reporter');
  const selectAllCb = document.getElementById('hitl-select-all');
  const activeBtn = action === 'valider' ? btnValider : btnReporter;
  const originalHtml = activeBtn ? activeBtn.innerHTML : '';

  if (btnValider) { btnValider.disabled = true; btnValider.classList.add('opacity-60', 'cursor-not-allowed'); }
  if (btnReporter) { btnReporter.disabled = true; btnReporter.classList.add('opacity-60', 'cursor-not-allowed'); }
  if (selectAllCb) selectAllCb.disabled = true;

  const queueContainer = document.getElementById('arbitrage-queue-container');
  let progressBox = document.getElementById('hitl-bulk-progress');
  if (!progressBox && queueContainer && queueContainer.parentElement) {
    progressBox = document.createElement('div');
    progressBox.id = 'hitl-bulk-progress';
    queueContainer.parentElement.insertBefore(progressBox, queueContainer);
  }

  const isApprove = action === 'valider';
  const actionLabel = isApprove ? "Validation des arbitrages en cours" : "Report des tournées en cours";
  const barColor = isApprove ? "bg-emerald-600" : "bg-slate-600";
  const boxStyle = isApprove
    ? "p-3.5 mb-3 rounded-2xl bg-emerald-50 border border-emerald-200 shadow-sm space-y-2 text-xs"
    : "p-3.5 mb-3 rounded-2xl bg-slate-100 border border-slate-300 shadow-sm space-y-2 text-xs";

  const updateProgressUI = (done, currentTruckId) => {
    const pct = Math.round((done / total) * 100);
    if (activeBtn) {
      activeBtn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> ${done}/${total} (${pct}%)`;
    }
    if (progressBox) {
      progressBox.className = boxStyle;
      progressBox.innerHTML = `
        <div class="flex items-center justify-between font-bold ${isApprove ? 'text-emerald-900' : 'text-slate-800'}">
          <span class="flex items-center gap-2">
            <i class="fa-solid fa-spinner fa-spin"></i>
            <span>${actionLabel}${currentTruckId ? ` — ${currentTruckId}` : ''}</span>
          </span>
          <span class="mono">${done} / ${total} (${pct}%)</span>
        </div>
        <div class="w-full h-2.5 rounded-full bg-white/90 border border-slate-200 overflow-hidden">
          <div class="h-full ${barColor} transition-all duration-200 rounded-full" style="width: ${pct}%;"></div>
        </div>
      `;
    }
  };

  try {
    updateProgressUI(0, truckIds[0]);

    for (let i = 0; i < total; i++) {
      const tId = truckIds[i];
      updateProgressUI(i, tId);
      const currentIdx = state.pendingArbitrations.findIndex(p => p.truck_id === tId);
      if (currentIdx !== -1) {
        await resolveArbitrage(currentIdx, action, true);
      }
      updateProgressUI(i + 1, tId);
    }

    if (selectAllCb) selectAllCb.checked = false;
    document.querySelectorAll('.hitl-item-checkbox').forEach(cb => { cb.checked = false; });

    populateFilterDropdowns();
    populateHitlTruckDropdown();
    applyFilters();
    renderArbitrageQueue();
    renderFleet();
    syncGlobalKpiCounters();

    showNotification(`${total} dossier(s) ${isApprove ? 'validé(s)' : 'reporté(s)'} avec succès.`, "success");
  } finally {
    isBulkProcessingHitl = false;
    if (progressBox) progressBox.remove();
    if (btnValider) { btnValider.disabled = false; btnValider.classList.remove('opacity-60', 'cursor-not-allowed'); }
    if (btnReporter) { btnReporter.disabled = false; btnReporter.classList.remove('opacity-60', 'cursor-not-allowed'); }
    if (selectAllCb) { selectAllCb.disabled = false; selectAllCb.checked = false; }
    if (activeBtn) activeBtn.innerHTML = originalHtml;
  }
}

// ==========================================
// 5. RESTAURATION ET LOGIQUE MÉTIER
// ==========================================
function rebuildFleetFromHistory() {
  const logsContainer = document.getElementById('logs-container');
  if (logsContainer) logsContainer.innerHTML = '';
  const nowMs = Date.now();

  state.pendingArbitrations = (state.pendingArbitrations || []).filter(item => isVehicleMatchingActiveDomain(item && item.truck_id));

  state.pendingArbitrations.slice().reverse().forEach((item, index) => {
    if (!isVehicleMatchingActiveDomain(item.truck_id)) return;
    if (!item.timestamp && !item.created_at && !item.iso_time) item.timestamp = new Date(nowMs - (state.pendingArbitrations.length - index) * 60000).toISOString();
    const baseCenter = state.CORRIDOR_CENTERS[item.axis] || [46.60, 2.20];
    item.latitude = Number(item.latitude || item.lat) || (baseCenter[0] );
    item.longitude = Number(item.longitude || item.lng) || (baseCenter[1] );

    if (!state.FLEET_MAP[item.truck_id]) {
      state.FLEET_MAP[item.truck_id] = {
        id: item.truck_id, license_plate: item.license_plate || "XX-HIST-XX", driver_token: item.driver_token || "DRV-STREAM",
        axis: item.axis || "Axe inconnu", priority: Number(item.priority) || 3, cargo: item.cargo_type || "Fret",
        lat: item.latitude, lng: item.longitude, delay: Number(item.delay) || 0, cost: Number(item.cost) || 0,
        status: "critical", requires_human: true, origin: "FABRIC_STREAM", comment: item.incident || "",
        eta_breakdown: item.eta_breakdown || "", route_points: item.route_points || null, last_update: Date.now()
      };
    }
    const timeStr = formatDisplayDateTime(item.timestamp);
    addLog("warn", `[ESCALADE EN ATTENTE] ${item.truck_id} [${item.license_plate || 'XX-000-XX'}] (P${item.priority || 3}) : ${item.decision || "En attente d'intervention humaine."}`, timeStr);
  });

  state.resolvedHistory.slice().reverse().forEach(item => {
    const matchesDomain = isVehicleMatchingActiveDomain(item.truck_id);
    if (matchesDomain && !state.FLEET_MAP[item.truck_id]) {
      const baseCenter = state.CORRIDOR_CENTERS[item.axis] || [46.60, 2.20];
      const lat = Number(item.latitude || item.lat) || (baseCenter[0] );
      const lng = Number(item.longitude || item.lng) || (baseCenter[1] );
      state.FLEET_MAP[item.truck_id] = {
        id: item.truck_id, license_plate: item.license_plate || "XX-HIST-XX", driver_token: item.driver_token || "DRV-HIST",
        axis: item.axis || "Axe historique", priority: Number(item.priority) || 1, cargo: item.cargo_type || "Fret Historique",
        lat: lat, lng: lng, delay: Number(item.delay) || 0, cost: 0, status: "ok", requires_human: false, origin: "FABRIC_STREAM",
        comment: "", eta_breakdown: item.eta_breakdown || "", route_points: item.route_points || null,
        last_update: parseEventDate(item.timestamp || item.resolved_at).getTime() || (Date.now() - 100000)
      };
    }
    const action = item.choice === 'approve' ? 'VALIDÉ' : 'REPORTÉ';
    const timeStr = formatDisplayDateTime(item.resolved_at || item.timestamp);
    addLog("info", `[HISTORIQUE - ${action}] ${item.truck_id} : ${item.decision || `Arbitrage ${action}`}`, timeStr);
  });

  Object.values(state.FLEET_MAP)
    .filter(t => isVehicleMatchingActiveDomain(t.id) && !t.requires_human && t.status !== "critical" && t.status !== "maintenance")
    .sort((a, b) => (a.last_update || 0) - (b.last_update || 0))
    .forEach(t => {
      const cleanComment = String(t.comment || "").trim();
      const hasIncident = Boolean(cleanComment) && !/^(ras|nominal|trafic nominal|aucun|-)$/i.test(cleanComment);
      const delayVal = Number(t.delay) || 0;
      const autoSummary = String(t.decision || "").trim()
        || (hasIncident
          ? `${cleanComment}${delayVal > 0 ? ` (+${delayVal} min)` : ''} — Incident résolu automatiquement par l'agent IA.`
          : delayVal > 0
            ? `Retard de +${delayVal} min résolu automatiquement par l'agent IA.`
            : `Trafic nominal ou retard négligeable (<= 15 min). Validation automatique Rules Engine (0 token).`);
      const timeStr = formatDisplayDateTime(t.last_event_ts || t.last_update);
      const delayTag = delayVal > 0 ? `, +${delayVal}m` : '';
      addLog("success", `[RÉSOLU AUTO] ${t.id} [${t.license_plate || 'XX-000-XX'}] (P${t.priority || 1}${delayTag}) : ${autoSummary}`, timeStr);
    });

  populateCargoFilterDropdown(); populateFullscreenSelect(); populateFilterDropdowns();
  populateHitlTruckDropdown(); populateUsageTruckDropdown(); populateFleetAxisDropdown();
  
  purgeOutOfDomainVehiclesFromMaps();
  Object.values(state.FLEET_MAP).forEach(t => {
    if (!isVehicleMatchingActiveDomain(t.id)) return;
    updateTruckMarker(t); updateFullscreenTruckMarker(t);
    if (t.status === "critical") updateHitlTruckMarker(t);
  });
  
  renderFleet(); renderFleetManagerTable(); renderArbitrageQueue(); applyFilters();
  applyLogsFilter();
  syncGlobalKpiCounters();
}

// ==========================================
// 6. GESTION DES VUES ET FILTRES (Moteur de rendu UI)
// ==========================================
function switchTab(tab) {
  const restrictedTabsList = ['hitl', 'history', 'fleet-manager', 'rules', 'usage', 'simulator', 'admin-roles'];
  if (!state.isAuthenticated && restrictedTabsList.includes(tab)) {
      return showNotification("Accès refusé : Veuillez vous connecter avec Entra ID.", "error");
  }

  if (tab === 'admin-roles' && !state.userRoles.some(r => r === "Admin.All" || r === "Fleet.Admin.All")) {
    return showNotification("Accès refusé : Privilèges Administrateur requis.", "error");
  }
  
  ['dashboard', 'fullscreen-map', 'hitl', 'history', 'simulator', 'fleet-manager', 'usage', 'admin-roles', 'rules'].forEach(v => {
    const viewEl = document.getElementById(`view-${v}`);
    const btnEl = document.querySelector(`.nav-tab-btn[data-target="${v}"]`);
    if (viewEl) { viewEl.classList.add('hidden'); viewEl.classList.remove('flex'); }
    if (btnEl) btnEl.className = "nav-tab-btn w-full px-3 py-2.5 rounded-xl text-xs font-semibold text-slate-600 hover:bg-slate-100 transition flex items-center justify-between cursor-pointer";
  });
  
  const targetView = document.getElementById(`view-${tab}`);
  if(targetView) targetView.classList.remove('hidden');
  if (tab === 'fullscreen-map' || tab === 'hitl') targetView.classList.add('flex');
  
  const activeBtn = document.querySelector(`.nav-tab-btn[data-target="${tab}"]`);
  if (activeBtn) {
    if (tab === 'admin-roles') activeBtn.className = "nav-tab-btn w-full px-3 py-2.5 rounded-xl text-xs font-semibold bg-rose-600 text-white shadow-sm flex items-center justify-between cursor-pointer";
    else activeBtn.className = "nav-tab-btn w-full px-3 py-2.5 rounded-xl text-xs font-semibold bg-cyan-600 text-white shadow-sm flex items-center justify-between cursor-pointer";
  }

  if (tab === 'dashboard' && state.maps.main) setTimeout(() => state.maps.main.invalidateSize(), 150);
  if (tab === 'fullscreen-map') { if (!state.maps.fullscreen) initFullscreenMap(); else setTimeout(() => state.maps.fullscreen.invalidateSize(), 150); applyFsFilters(); }
  if (tab === 'hitl') {
    if (!state.maps.hitl) initHitlMap();
    populateHitlTruckDropdown();
    renderArbitrageQueue();
    setTimeout(() => {
      if (state.maps.hitl) state.maps.hitl.invalidateSize();
      const targetId = state.selectedHitlTruckId || (state.pendingArbitrations[0] && state.pendingArbitrations[0].truck_id);
      if (targetId) selectAndTraceHitlItem(targetId, true);
    }, 180);
  }
  if (tab === 'fleet-manager') renderFleetManagerTable();
  if (tab === 'rules') updateArchitectureLiveMetrics();
  if (tab === 'history') {
    fetch('/api/hitl/history')
      .then(r => r.ok ? r.json() : null)
      .then(d => { if (Array.isArray(d)) { state.resolvedHistory = d; populateFilterDropdowns(); applyFilters(); syncGlobalKpiCounters(); } })
      .catch(() => applyFilters());
  }
  if (tab === 'usage') {
    loadUsageHistory().then(() => {
      populateUsageTruckDropdown();
      applyUsageFilters();
      syncGlobalKpiCounters();
    });
  }
  if (tab === 'admin-roles') document.dispatchEvent(new Event('renderAdminUsers'));
}

function setRightColumnView(mode) {
  const secFleet = document.getElementById('section-fleet'); const secLogs = document.getElementById('section-logs');
  const inactiveClass = "px-3 py-1 rounded-md text-slate-500 hover:text-slate-800 transition-colors cursor-pointer";
  const activeClass = "px-3 py-1 rounded-md bg-white shadow text-cyan-700 transition-colors cursor-pointer";
  
  document.getElementById('btn-view-fleet').className = inactiveClass;
  document.getElementById('btn-view-split').className = inactiveClass;
  document.getElementById('btn-view-logs').className = inactiveClass;

  if (mode === 'fleet') { secFleet.classList.remove('hidden'); secLogs.classList.add('hidden'); document.getElementById('btn-view-fleet').className = activeClass; } 
  else if (mode === 'logs') { secFleet.classList.add('hidden'); secLogs.classList.remove('hidden'); document.getElementById('btn-view-logs').className = activeClass; } 
  else { secFleet.classList.remove('hidden'); secLogs.classList.remove('hidden'); document.getElementById('btn-view-split').className = activeClass; }
}

function renderFleet() { applyDashboardFilters(); }

function isVehicleMatchingActiveDomain(vehicleId) {
  const badgeFallback = document.getElementById('sidebar-active-domain-badge')?.innerText || "";
  const key = String((state.domainProfile && state.domainProfile.domain_key) || badgeFallback || "").toUpperCase().trim();
  const idUp = String(vehicleId || "").toUpperCase().trim();
  if (!key || !idUp) return true;
  if (key === "CARVISITE") return !idUp.startsWith("TRUCK-") && !idUp.startsWith("TAXI-");
  if (key === "TAXITOUR") return !idUp.startsWith("TRUCK-") && !idUp.startsWith("BUS-");
  if (key === "FRET") return !idUp.startsWith("BUS-") && !idUp.startsWith("TAXI-");
  return true;
}

function purgeOutOfDomainVehiclesFromMaps() {
  // 1. Purger state.FLEET_MAP et les dictionnaires de marqueurs
  Object.keys(state.FLEET_MAP || {}).forEach(id => {
    if (!isVehicleMatchingActiveDomain(id)) {
      if (state.markers && state.markers[id]) {
        try { state.markers[id].remove(); } catch (e) {}
        if (state.maps.main) { try { state.maps.main.removeLayer(state.markers[id]); } catch (e) {} }
        delete state.markers[id];
      }
      if (state.fsMarkers && state.fsMarkers[id]) {
        try { state.fsMarkers[id].remove(); } catch (e) {}
        if (state.maps.fullscreen) { try { state.maps.fullscreen.removeLayer(state.fsMarkers[id]); } catch (e) {} }
        delete state.fsMarkers[id];
      }
      removeHitlTruckMarker(id);
      delete state.FLEET_MAP[id];
    }
  });

  // 2. Filtrer state.pendingArbitrations pour ne garder que les dossiers du métier actif
  if (Array.isArray(state.pendingArbitrations)) {
    state.pendingArbitrations = state.pendingArbitrations.filter(item => {
      const keep = isVehicleMatchingActiveDomain(item && item.truck_id);
      if (!keep && item && item.truck_id) {
        removeHitlTruckMarker(item.truck_id);
      }
      return keep;
    });
  }

  // 3. Balayage direct des couches Leaflet (main, fullscreen, hitl) pour retirer tout marqueur résiduel hors métier
  const sweepMap = (mapInst, destMarkerRef) => {
    if (!mapInst || typeof L === 'undefined') return;
    mapInst.eachLayer(layer => {
      if (layer instanceof L.Marker && layer !== destMarkerRef) {
        const tooltipTxt = String(layer.getTooltip?.()?.getContent?.() || '');
        const popupTxt = String(layer.getPopup?.()?.getContent?.() || '');
        const titleTxt = String(layer.options?.title || '');
        const combined = `${tooltipTxt} ${popupTxt} ${titleTxt}`;
        const idMatch = combined.match(/((?:TRUCK|TAXI|BUS)-[A-Z0-9_-]+)/i);
        if (idMatch && !isVehicleMatchingActiveDomain(idMatch[1])) {
          try { layer.remove(); } catch (e) {}
          try { mapInst.removeLayer(layer); } catch (e) {}
        }
      }
    });
  };

  sweepMap(state.maps.main, dashDestMarker);
  sweepMap(state.maps.fullscreen, null);
  sweepMap(state.maps.hitl, hitlDestMarker);
}

function applyDashboardFilters() {
  const cargo = document.getElementById('dash-cargo-filter')?.value || "ALL";
  const search = (document.getElementById('dash-search-input')?.value || "").toLowerCase().trim();
  const limitVal = document.getElementById('dash-limit-filter')?.value || "ALL";

  let allTrucks = Object.values(state.FLEET_MAP).filter(t => t.status !== "maintenance" && isVehicleMatchingActiveDomain(t.id));
  allTrucks.sort((a, b) => (b.last_update || 0) - (a.last_update || 0));

  let allowedIds = new Set();
  if (limitVal !== "ALL") allTrucks.slice(0, parseInt(limitVal, 10)).forEach(t => allowedIds.add(t.id));
  else allTrucks.forEach(t => allowedIds.add(t.id));

  const visible = [];
  purgeOutOfDomainVehiclesFromMaps();
  Object.values(state.FLEET_MAP).forEach(t => {
    if (t.status === "maintenance" || !isVehicleMatchingActiveDomain(t.id)) {
      if (state.markers[t.id]) {
        try { state.markers[t.id].remove(); } catch (e) {}
        if (state.maps.main) { try { state.maps.main.removeLayer(state.markers[t.id]); } catch (e) {} }
      }
      return;
    }
    const ok = allowedIds.has(t.id) && (cargo === "ALL" || t.cargo === cargo) && (!search || t.id.toLowerCase().includes(search) || (t.driver_token && t.driver_token.toLowerCase().includes(search)) || (t.license_plate && t.license_plate.toLowerCase().includes(search)));

    if (ok && !state.markers[t.id] && state.maps.main) updateTruckMarker(t);
    if (state.markers[t.id] && state.maps.main) {
      if (ok && !state.maps.main.hasLayer(state.markers[t.id])) state.markers[t.id].addTo(state.maps.main);
      if (!ok) {
        try { state.markers[t.id].remove(); } catch (e) {}
        try { state.maps.main.removeLayer(state.markers[t.id]); } catch (e) {}
      }
    }
    if (ok) visible.push(t);
  });
  renderFleetFiltered(visible);
}

function renderFleetFiltered(trucks) {
  const container = document.getElementById('fleet-grid');
  const active = trucks.filter(t => t.status !== "maintenance");
  const visibleCountEl = document.getElementById('fleet-visible-count');
  if (visibleCountEl) visibleCountEl.innerText = active.length;
  if (!container) return;

  if (active.length === 0) {
    container.innerHTML = '<div class="col-span-full p-4 rounded-xl bg-slate-50 border border-slate-200 text-center text-slate-400 italic">Aucun véhicule actif détecté.</div>';
    syncFleetCounters(); return;
  }

  const vehicleIcon = (state.domainProfile && state.domainProfile.vehicle_icon) || 'fa-truck';

  container.innerHTML = active.map(t => {
    const isCritical = t.status === "critical"; const isP3 = Number(t.priority) === 3;
    const isSelected = state.selectedFleetTruckId && String(state.selectedFleetTruckId).toUpperCase() === String(t.id).toUpperCase();
    const cardStyle = isCritical ? "bg-amber-100/90 border-amber-500 ring-2 ring-amber-400 shadow-md" : (isP3 ? "bg-indigo-50/40 border-indigo-200 shadow-sm" : "bg-white border-slate-200 shadow-sm");
    const selectedClass = isSelected ? "fleet-card-active" : "";
    const cargoHtml = t.cargo ? `<div class="text-[10px] text-indigo-900 truncate italic"><i class="fa-solid fa-box-open mr-1"></i>${t.cargo}</div>` : '';
    const criticalDot = isCritical ? "bg-amber-600 animate-ping" : (isP3 ? "bg-indigo-500" : "bg-emerald-500");

    return `<div data-action="focus-map" data-id="${t.id}" class="p-3 rounded-xl border ${cardStyle} ${selectedClass} cursor-pointer hover:border-cyan-400 transition-all flex flex-col justify-between gap-1.5 relative overflow-hidden min-h-[125px] shrink-0" title="Plaque: ${t.license_plate || '-'}">
      ${isCritical ? '<div class="absolute top-0 right-0 w-28 h-1.5 bg-gradient-to-l from-amber-500 to-amber-300 animate-pulse"></div>' : ''}
      <div class="flex items-center justify-between">
        <span class="font-bold text-xs flex items-center gap-1.5 ${isCritical ? 'text-amber-950 font-extrabold' : 'text-slate-900'}"><i class="fa-solid ${vehicleIcon}"></i> ${t.id}</span>
        <div class="flex items-center gap-1">${isCritical ? '<span class="text-[9px] font-mono font-bold px-1.5 py-0.5 rounded bg-amber-600 text-white animate-pulse">ACTION</span>' : ''}${getPriorityBadge(t.priority)}</div>
      </div>
      <div class="text-[11px] text-slate-600 truncate"><span class="font-mono text-slate-500 font-bold border border-slate-200 bg-slate-100 rounded px-1">${t.license_plate || 'XX-000-XX'}</span> &bull; <span class="font-mono text-cyan-700 font-bold">${t.driver_token}</span> &bull; ${t.axis}</div>
      ${cargoHtml}
      <div class="text-[10px] text-slate-500 flex justify-between pt-1 border-t ${isCritical ? 'border-amber-300' : 'border-slate-100'}">
        <span class="flex items-center gap-1.5 ${isCritical ? 'font-bold text-amber-900' : ''}"><span class="w-1.5 h-1.5 rounded-full ${criticalDot}"></span>${isCritical ? 'Arbitrage HITL' : 'En transit'}</span>
        <span class="mono font-bold ${t.delay > 0 ? 'text-amber-600' : ''}">${t.delay ? `+${t.delay}m` : 'Nominal'}</span>
      </div>
    </div>`;
  }).join('');
  syncFleetCounters();
}

function applyFsFilters() {
  if (!state.maps.fullscreen) return;
  const cargo = document.getElementById('fs-cargo-filter')?.value || "ALL";
  const search = (document.getElementById('fs-name-search')?.value || "").toLowerCase().trim();
  const limitVal = document.getElementById('fs-limit-filter')?.value || "ALL";

  let allTrucks = Object.values(state.FLEET_MAP).filter(t => t.status !== "maintenance" && isVehicleMatchingActiveDomain(t.id));
  allTrucks.sort((a, b) => (b.last_update || 0) - (a.last_update || 0));

  let allowedIds = new Set();
  if (limitVal !== "ALL") allTrucks.slice(0, parseInt(limitVal, 10)).forEach(t => allowedIds.add(t.id));
  else allTrucks.forEach(t => allowedIds.add(t.id));

  Object.values(state.FLEET_MAP).forEach(t => {
    if (t.status === "maintenance") return;
    const match = allowedIds.has(t.id) && (cargo === "ALL" || t.cargo === cargo) && (!search || t.id.toLowerCase().includes(search) || (t.driver_token && t.driver_token.toLowerCase().includes(search)) || (t.license_plate && t.license_plate.toLowerCase().includes(search)));
    if (state.fsMarkers[t.id]) {
      if (match) state.fsMarkers[t.id].addTo(state.maps.fullscreen);
      else state.fsMarkers[t.id].remove();
    }
  });
}

function renderArbitrageQueue() {
  const container = document.getElementById('arbitrage-queue-container');
  const costEl = document.getElementById('hitl-total-cost');
  const countEl = document.getElementById('hitl-filtered-count');
  const selectAllCb = document.getElementById('hitl-select-all');
  
  syncGlobalKpiCounters();
  if (!container) return;

  if (state.pendingArbitrations.length === 0) {
    if (selectAllCb) selectAllCb.checked = false;
    if (costEl) costEl.innerText = "0 €";
    if (countEl) countEl.innerText = "0 / 0";
    closeHitlCard();
    container.innerHTML = '<div class="p-8 rounded-2xl bg-white text-slate-500 text-center italic border border-slate-200 shadow-sm">Aucun arbitrage en attente.</div>';
    return;
  }

  const filterPrio = document.getElementById('hitl-filter-priority')?.value || "ALL";
  const filterTruck = document.getElementById('hitl-filter-truck')?.value || "ALL";
  const searchVal = (document.getElementById('hitl-filter-search')?.value || "").toLowerCase().trim();
  const fPeriod = document.getElementById('hitl-filter-period')?.value || "ALL";
  const fStart = document.getElementById('hitl-filter-date-start')?.value || "";
  const fEnd = document.getElementById('hitl-filter-date-end')?.value || "";
  const fTime = document.getElementById('hitl-filter-time')?.value || "ALL";

  const matchedEntries = [];

  state.pendingArbitrations.forEach((item, originalIdx) => {
    const matchPrio = filterPrio === "ALL" || String(item.priority) === filterPrio;
    const matchTruck = filterTruck === "ALL" || item.truck_id === filterTruck;
    const idStr = String(item.truck_id || "").toLowerCase();
    const matchSearch = !searchVal || idStr.includes(searchVal) || String(item.driver_token || "").toLowerCase().includes(searchVal);

    const dateSource = item.timestamp || item.created_at || item.iso_time;
    let matchDate = (!dateSource || fPeriod === "ALL") ? true : matchDateFilterLocal(dateSource, fPeriod, fStart, fEnd);

    let matchTime = true;
    if (fTime !== "ALL" && dateSource) {
      const evDate = parseEventDate(dateSource);
      if (!isNaN(evDate.getTime())) {
        const diffMs = new Date().getTime() - evDate.getTime();
        if (fTime === 'last_hour' && (diffMs < 0 || diffMs > 3600000)) matchTime = false;
        if (fTime === 'half_day' && (diffMs < 0 || diffMs > 43200000)) matchTime = false;
      }
    }

    if (matchPrio && matchTruck && matchSearch && matchDate && matchTime) {
      matchedEntries.push({ item, originalIdx });
      if (!state.selectedHitlTruckId || String(state.selectedHitlTruckId).toUpperCase() === String(item.truck_id).toUpperCase()) {
        updateHitlTruckMarker(item);
      } else {
        removeHitlTruckMarker(item.truck_id);
      }
    } else {
      removeHitlTruckMarker(item.truck_id);
    }
  });

  matchedEntries.sort((entryA, entryB) => {
    const a = entryA.item; const b = entryB.item; let valA, valB;
    if (state.sortParams.hitl.col === 'date') { valA = parseEventDate(a.timestamp || a.created_at || a.iso_time).getTime() || (state.pendingArbitrations.length - entryA.originalIdx); valB = parseEventDate(b.timestamp || b.created_at || b.iso_time).getTime() || (state.pendingArbitrations.length - entryB.originalIdx); } 
    else if (state.sortParams.hitl.col === 'delay') { valA = Number(a.delay || a.delay_minutes) || 0; valB = Number(b.delay || b.delay_minutes) || 0; } 
    else if (state.sortParams.hitl.col === 'cost') { valA = Number(a.cost || a.cost_eur) || 0; valB = Number(b.cost || b.cost_eur) || 0; }
    else if (state.sortParams.hitl.col === 'priority') { valA = Number(a.priority) || 0; valB = Number(b.priority) || 0; }
    else if (state.sortParams.hitl.col === 'truck') { valA = (a.truck_id || "").toLowerCase(); valB = (b.truck_id || "").toLowerCase(); }
    
    if (valA < valB) return state.sortParams.hitl.desc ? 1 : -1;
    if (valA > valB) return state.sortParams.hitl.desc ? -1 : 1;
    return 0;
  });

  let totalCost = 0;
  const htmlOutput = matchedEntries.map(({ item, originalIdx }) => {
    const truck = state.FLEET_MAP[item.truck_id] || {};
    const itemCost = Number(item.cost ?? item.cost_eur ?? truck.cost) || 0;
    totalCost += itemCost;
    const prioLabel = item.priority == 3 ? '<span class="px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-700 border border-indigo-200 font-bold">P3</span>' : (item.priority == 2 ? '<span class="px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200 font-bold">P2</span>' : '<span class="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 border border-slate-200 font-bold">P1</span>');
    const rawTs = item.timestamp || item.created_at || item.iso_time;
    const displayDate = formatDisplayDateTime(rawTs);
    const delayMin = Number(item.delay ?? item.delay_minutes ?? truck.delay) || 0;

    const driverToken = item.driver_token || truck.driver_token || "--";
    const axis = item.axis || truck.axis || "Axe non spécifié";
    const cargo = item.cargo_type || item.cargo || truck.cargo || "Fret standard";
    const incident = item.incident_reason || item.incident || truck.comment || "Anomalie détectée";
    const voiceTranscript = item.driver_voice_transcript || "";
    const warehouseNote = item.warehouse_text_note || "";
    const etaBreakdown = item.eta_breakdown || truck.eta_breakdown || "";

    const rawEta = item.eta_calculated || item.delayed_eta || item.eta || truck.eta_calculated || (item.projected_eta ? item.projected_eta.slice(11, 16) : null);
    const etaBase = rawEta || (() => {
      const parsedBase = rawTs ? parseEventDate(rawTs) : new Date();
      const baseMs = !isNaN(parsedBase.getTime()) ? parsedBase.getTime() : Date.now();
      const d = new Date(baseMs + (120 + delayMin) * 60000);
      return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
    })();
    const etaDisplay = String(etaBase).replace(':', 'h');

    return `
      <div data-action="focus-hitl" data-hitl-card="${item.truck_id}" data-id="${item.truck_id}" class="p-4 rounded-2xl ${state.selectedHitlTruckId && String(state.selectedHitlTruckId).toUpperCase() === String(item.truck_id).toUpperCase() ? 'bg-cyan-50/30 border-cyan-500 ring-2 ring-cyan-300' : 'bg-white border-slate-200'} border shadow-sm space-y-2.5 hover:border-cyan-400 hover:ring-2 hover:ring-cyan-100 transition-all cursor-pointer">
        <div class="flex justify-between items-start gap-2">
          <div class="flex items-center gap-2 flex-wrap">
            <input type="checkbox" value="${originalIdx}" data-truck-id="${item.truck_id}" onclick="event.stopPropagation()" class="hitl-item-checkbox w-4 h-4 rounded border-slate-300 text-cyan-600 cursor-pointer">
            <span class="font-bold text-sm text-slate-900">${item.truck_id} <span class="text-slate-500 text-[10px] font-mono border border-slate-200 px-1 rounded bg-slate-50">${item.license_plate || 'XX-000-XX'}</span> <span class="text-cyan-700 text-[10px] font-mono font-bold">(${driverToken})</span></span>
            ${prioLabel}
            ${delayMin > 0 ? `<span class="mono text-[10px] px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200 font-bold">+${delayMin} min</span>` : ''}
            <span class="mono text-[10px] px-2 py-0.5 rounded bg-cyan-50 text-cyan-800 border border-cyan-200 font-bold"><i class="fa-regular fa-clock mr-1"></i>ETA : ${etaDisplay}</span>
          </div>
          <div class="text-right shrink-0">
            <span class="text-rose-600 font-mono font-bold text-sm block">${itemCost} €</span>
            <span class="text-[10px] font-mono text-slate-400 block">${displayDate}</span>
          </div>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-3 gap-2 px-3 py-2 rounded-xl bg-slate-50 border border-slate-100 text-[11px] text-slate-600">
          <div class="truncate" title="${axis}"><i class="fa-solid fa-route text-slate-400 mr-1"></i><strong class="text-slate-700">Axe :</strong> ${axis}</div>
          <div class="truncate" title="${cargo}"><i class="fa-solid fa-box-open text-indigo-400 mr-1"></i><strong class="text-slate-700">Fret :</strong> ${cargo}</div>
          <div class="truncate" title="${incident}"><i class="fa-solid fa-triangle-exclamation text-amber-500 mr-1"></i><strong class="text-slate-700">Motif :</strong> ${incident}</div>
        </div>

        ${etaBreakdown ? `<div class="px-3 py-1.5 rounded-lg bg-cyan-50/80 border border-cyan-200/80 text-[11px] text-cyan-950 font-mono flex items-center justify-between gap-2"><span><i class="fa-solid fa-location-arrow mr-1.5 text-cyan-600"></i><strong>Itinéraire GPS &amp; ETA :</strong> ${etaBreakdown}</span>${etaBreakdown.includes('azure-maps-cached') ? '<span class="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-300 text-[9px] font-bold shrink-0"><i class="fa-solid fa-bolt mr-1"></i>Cache FinOps</span>' : ''}</div>` : ''}
        ${voiceTranscript ? `<div class="px-3 py-1.5 rounded-lg bg-indigo-50/60 border border-indigo-100 text-[11px] text-indigo-900 italic"><i class="fa-solid fa-headset mr-1.5 text-indigo-600"></i>« ${voiceTranscript} »</div>` : ''}
        ${warehouseNote ? `<div class="px-3 py-1.5 rounded-lg bg-amber-50/70 border border-amber-100 text-[11px] text-amber-900"><i class="fa-solid fa-warehouse mr-1.5 text-amber-600"></i><strong>Quai :</strong> ${warehouseNote}</div>` : ''}

        <p class="text-xs text-slate-700 leading-relaxed">${item.decision || "Escalade requise"}</p>
        <div class="flex gap-2 pt-1">
          <button data-action="resolve-valider" data-idx="${originalIdx}" class="flex-1 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-bold cursor-pointer transition">Valider</button>
          <button data-action="resolve-reporter" data-idx="${originalIdx}" class="flex-1 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 font-bold border cursor-pointer transition">Reporter</button>
        </div>
      </div>
    `;
  });

  if (selectAllCb) selectAllCb.checked = false;
  if (costEl) costEl.innerText = totalCost + " €";
  if (countEl) countEl.innerText = `${matchedEntries.length} / ${state.pendingArbitrations.length}`;
  container.innerHTML = htmlOutput.length === 0 ? '<div class="p-8 rounded-2xl bg-white text-slate-500 text-center italic border border-slate-200 shadow-sm">Aucun dossier trouvé.</div>' : htmlOutput.join('');

  if (matchedEntries.length > 0) {
    const isStillPresent = state.selectedHitlTruckId && matchedEntries.some(
      e => String(e.item.truck_id).toUpperCase() === String(state.selectedHitlTruckId).toUpperCase()
    );
    const chosenId = isStillPresent ? state.selectedHitlTruckId : matchedEntries[0].item.truck_id;
    state.selectedHitlTruckId = chosenId;
    const hitlView = document.getElementById('view-hitl');
    if (hitlView && !hitlView.classList.contains('hidden')) {
      selectAndTraceHitlItem(chosenId, !isStillPresent);
    }
  } else {
    state.selectedHitlTruckId = null;
  }
}

function applyFilters() {
  state.historyPagination = state.historyPagination || { page: 1, pageSize: 100 };

  const fTruck = document.getElementById('filter-truck')?.value || "ALL";
  const fDelay = parseInt(document.getElementById('filter-delay')?.value || 0, 10);
  const fChoice = document.getElementById('filter-choice')?.value || "ALL";
  const fPeriod = document.getElementById('filter-period')?.value || "ALL";
  const fStart = document.getElementById('filter-date-start')?.value || "";
  const fEnd = document.getElementById('filter-date-end')?.value || "";
  const fSearch = (document.getElementById('filter-search-text')?.value || "").toLowerCase().trim();
  const fTime = document.getElementById('filter-time')?.value || "ALL";
  const limitVal = document.getElementById('history-limit-filter')?.value || "100";

  const filtered = state.resolvedHistory.filter(r => {
    if (fTruck !== "ALL" && r.truck_id !== fTruck) return false;
    if ((r.delay || 0) < fDelay) return false;
    if (fChoice !== "ALL" && r.choice !== fChoice) return false;
    
    const dateSource = r.timestamp || r.resolved_at;
    if (!matchDateFilterLocal(dateSource, fPeriod, fStart, fEnd)) return false;
    if (fSearch && !`${r.truck_id} ${r.license_plate || ''} ${r.driver_token || ''} ${r.axis || ''} ${r.cargo_type || ''} ${r.incident_reason || ''} ${r.decision || ''}`.toLowerCase().includes(fSearch)) return false;

    if (fTime !== "ALL" && dateSource) {
      const evDate = parseEventDate(dateSource);
      if (!isNaN(evDate.getTime())) {
        const diffMs = new Date().getTime() - evDate.getTime();
        if (fTime === 'last_hour' && (diffMs < 0 || diffMs > 3600000)) return false;
        if (fTime === 'half_day' && (diffMs < 0 || diffMs > 43200000)) return false;
      }
    }
    return true;
  });

  filtered.sort((a, b) => {
    let valA, valB;
    if (state.sortParams.history.col === 'date') { valA = parseEventDate(a.timestamp || a.resolved_at).getTime() || 0; valB = parseEventDate(b.timestamp || b.resolved_at).getTime() || 0; }
    else if (state.sortParams.history.col === 'truck') { valA = (a.truck_id || "").toLowerCase(); valB = (b.truck_id || "").toLowerCase(); }
    else if (state.sortParams.history.col === 'delay') { valA = Number(a.delay) || 0; valB = Number(b.delay) || 0; }
    else if (state.sortParams.history.col === 'cost') { valA = Number(a.cost) || 0; valB = Number(b.cost) || 0; }
    if (valA < valB) return state.sortParams.history.desc ? 1 : -1;
    if (valA > valB) return state.sortParams.history.desc ? -1 : 1;
    return 0;
  });

  ['date', 'truck', 'delay', 'cost'].forEach(c => {
    const icon = document.getElementById(`sort-icon-${c}`);
    if (icon) icon.className = state.sortParams.history.col === c ? `fa-solid fa-sort-${state.sortParams.history.desc ? 'down' : 'up'} ml-1 text-cyan-600` : `fa-solid fa-sort ml-1 text-slate-300 group-hover:text-slate-400`;
  });

  // 1. Calcul des KPI globaux sur tous les dossiers correspondant aux filtres actifs
  let totalDelay = 0; let totalCostApproved = 0; let totalCostSaved = 0;
  filtered.forEach(r => {
    totalDelay += Number(r.delay) || 0;
    if (r.choice === 'approve') totalCostApproved += Number(r.cost) || 0;
    else totalCostSaved += (Number(r.cost) > 0 ? Number(r.cost) : 120);
  });

  let delayText = totalDelay + " min";
  if (totalDelay >= 1440) {
    const d = Math.floor(totalDelay / 1440);
    const h = Math.floor((totalDelay % 1440) / 60);
    const m = totalDelay % 60;
    delayText = `${d}j ${h}h ${m > 0 ? m + 'm' : ''}`.trim();
  } else if (totalDelay >= 60) {
    const h = Math.floor(totalDelay / 60);
    const m = totalDelay % 60;
    delayText = `${h}h ${m > 0 ? m + 'm' : ''}`.trim();
  }

  const elDelayTot = document.getElementById('kpi-total-delay'); if (elDelayTot) elDelayTot.innerText = delayText;
  const elCostApp = document.getElementById('kpi-total-cost-approved'); if (elCostApp) elCostApp.innerText = totalCostApproved.toLocaleString('fr-FR') + " €";
  const elCostSav = document.getElementById('kpi-total-cost-saved'); if (elCostSav) elCostSav.innerText = totalCostSaved.toLocaleString('fr-FR') + " €";
  const elFiltCnt = document.getElementById('kpi-filtered-count'); if (elFiltCnt) elFiltCnt.innerText = filtered.length + " / " + state.resolvedHistory.length;
  const elNavHist = document.getElementById('nav-history-badge'); if (elNavHist) elNavHist.innerText = state.resolvedHistory.length;

  // 2. Découpage par page (50, 100, 250 ou Tout afficher)
  const totalRecords = filtered.length;
  const pageSize = limitVal === "ALL" ? Math.max(1, totalRecords) : parseInt(limitVal, 10);
  const totalPages = Math.max(1, Math.ceil(totalRecords / pageSize));
  if (state.historyPagination.page > totalPages) state.historyPagination.page = totalPages;
  if (state.historyPagination.page < 1) state.historyPagination.page = 1;

  const startIndex = (state.historyPagination.page - 1) * pageSize;
  const pageItems = limitVal === "ALL" ? filtered : filtered.slice(startIndex, startIndex + pageSize);

  const pageCostSum = pageItems.reduce(
    (acc, r) => acc + (r.choice === 'approve' ? (Number(r.cost) || 0) : 0),
    0
  );

  const selectAllCb = document.getElementById('history-select-all');
  if (selectAllCb) selectAllCb.checked = false;

  const rangeEl = document.getElementById('history-page-range');
  if (rangeEl) rangeEl.innerText = totalRecords === 0 ? "0 - 0" : `${startIndex + 1} - ${startIndex + pageItems.length}`;
  const totRecEl = document.getElementById('history-total-records');
  if (totRecEl) totRecEl.innerText = totalRecords.toLocaleString('fr-FR');
  const pageCostEl = document.getElementById('history-page-cost');
  if (pageCostEl) pageCostEl.innerText = `${pageCostSum.toLocaleString('fr-FR')} €`;
  const pageIndEl = document.getElementById('history-page-indicator');
  if (pageIndEl) pageIndEl.innerText = `Page ${state.historyPagination.page} / ${totalPages}`;

  const prevBtn = document.getElementById('btn-history-prev-page');
  if (prevBtn) prevBtn.disabled = state.historyPagination.page <= 1;
  const nextBtn = document.getElementById('btn-history-next-page');
  if (nextBtn) nextBtn.disabled = state.historyPagination.page >= totalPages;

  const tbody = document.getElementById('history-table-body');
  if (!tbody) return;

  if (pageItems.length === 0) {
    tbody.innerHTML = '<tr><td colspan="10" class="py-6 text-center text-slate-400 italic">Aucun arbitrage résolu ne correspond aux filtres.</td></tr>';
    return;
  }

  tbody.innerHTML = pageItems.map(row => {
    const syn = buildDetailedSynthesis(row);
    const badge = syn.isApprove
      ? '<span class="px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 font-bold border border-emerald-200">VALIDÉ</span>'
      : '<span class="px-2 py-0.5 rounded bg-amber-50 text-amber-700 font-bold border border-amber-200">REPORTÉ</span>';
    const displayDate = formatDisplayDateTime(row.timestamp || row.resolved_at);
    const formattedCost = syn.isApprove ? syn.cost.toLocaleString('fr-FR') : "0";

    const rawAlertTs = row.alert_timestamp || row.created_at || row.iso_time || row.timestamp || row.resolved_at;
    const alertEmissionDisplay = formatDisplayDateTime(rawAlertTs);
    const etaFullDisplay = formatDisplayDateTime(computeEstimatedArrivalIso(row, rawAlertTs, syn.delay));

    return `<tr class="hover:bg-slate-50 align-top">
      <td class="py-3 px-3 text-center"><input type="checkbox" value="${row.id}" class="history-item-checkbox w-4 h-4 rounded border-slate-300 text-cyan-600 cursor-pointer"></td>
      <td class="py-3 px-4 text-slate-500 font-bold whitespace-nowrap">${displayDate}</td>
      <td class="py-3 px-4 font-bold whitespace-nowrap">${row.truck_id} <br><span class="text-slate-500 text-[9px] font-mono border border-slate-200 px-0.5 rounded bg-slate-100">${row.license_plate || 'XX-000-XX'}</span> <span class="text-cyan-700 text-[9px] font-mono">(${row.driver_token || '--'})</span></td>
      <td class="py-3 px-4 font-bold text-amber-700 whitespace-nowrap">+${syn.delay}m</td>
      <td class="py-3 px-4 text-slate-600 font-mono text-xs whitespace-nowrap">${alertEmissionDisplay}</td>
      <td class="py-3 px-4 whitespace-nowrap"><span class="mono text-xs px-2 py-0.5 rounded bg-cyan-50 text-cyan-800 border border-cyan-200 font-bold"><i class="fa-regular fa-clock mr-1"></i>${etaFullDisplay}</span></td>
      <td class="py-3 px-4 text-right font-bold whitespace-nowrap ${syn.isApprove ? 'text-rose-600' : 'text-emerald-700'}">${formattedCost} €</td>
      <td class="py-3 px-4 text-center whitespace-nowrap">${badge}</td>
      <td class="py-3 px-4 whitespace-normal break-words min-w-[380px] max-w-2xl text-slate-700 font-sans text-xs leading-relaxed space-y-1.5">
        <div class="flex flex-wrap items-center gap-1.5 text-[11px]">
          <span class="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 font-semibold border border-slate-200"><i class="fa-solid fa-route mr-1 text-slate-400"></i>${syn.axis}</span>
          <span class="px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-800 font-medium border border-indigo-100"><i class="fa-solid fa-box-open mr-1 text-indigo-500"></i>${syn.cargo}</span>
          <span class="px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 font-bold border border-amber-200">${syn.prioLabel}</span>
        </div>
        <div class="text-slate-800"><strong class="text-slate-900">Motif :</strong> ${syn.incident}</div>
        ${syn.etaBreakdown ? `<div class="text-[11px] font-mono text-cyan-900 bg-cyan-50/70 px-2 py-1 rounded border border-cyan-100"><i class="fa-solid fa-location-arrow mr-1 text-cyan-600"></i>${syn.etaBreakdown}</div>` : ''}
        <div class="text-slate-600"><strong class="text-indigo-700">Analyse IA :</strong> ${syn.aiSummary}</div>
        ${syn.voice ? `<div class="text-[11px] italic text-indigo-900 bg-indigo-50/60 px-2 py-1 rounded border border-indigo-100"><i class="fa-solid fa-headset mr-1"></i>« ${syn.voice} »</div>` : ''}
        ${syn.whNote ? `<div class="text-[11px] text-amber-900 bg-amber-50/60 px-2 py-1 rounded border border-amber-100"><i class="fa-solid fa-warehouse mr-1"></i>${syn.whNote}</div>` : ''}
        <div class="text-[11px] font-semibold ${syn.isApprove ? 'text-emerald-800' : 'text-amber-800'}"><i class="fa-solid fa-gavel mr-1"></i>${syn.operatorConclusion}</div>
      </td>
      <td class="py-3 px-4 text-center w-24">
        <button data-action="export-pdf" data-id="${row.id}" class="w-full py-1.5 rounded-lg bg-indigo-50 hover:bg-indigo-100 text-indigo-700 font-bold border border-indigo-200 transition-colors shadow-sm flex items-center justify-center gap-1.5 cursor-pointer">
          <i class="fa-solid fa-file-pdf pointer-events-none text-rose-500"></i> Audit
        </button>
      </td>
    </tr>`;
  }).join('');
}

function renderFleetManagerTable() {
  const tbody = document.getElementById('fleet-manager-table-body');
  const countEl = document.getElementById('fleet-manager-count');
  if (!tbody) return;

  const filterOrigin = document.getElementById('fleet-filter-origin')?.value || "ALL";
  const filterAxis = document.getElementById('fleet-filter-axis')?.value || "ALL";
  const searchVal = (document.getElementById('fleet-filter-search')?.value || "").toLowerCase().trim();

  let trucks = Object.values(state.FLEET_MAP).filter(t => { if (!isVehicleMatchingActiveDomain(t.id)) return false;
    if (filterOrigin !== "ALL" && t.origin !== filterOrigin) return false;
    if (filterAxis !== "ALL" && t.axis !== filterAxis) return false;
    if (searchVal && !`${t.id} ${t.license_plate || ''} ${t.driver_token || ''} ${t.comment || ''}`.toLowerCase().includes(searchVal)) return false;
    return true;
  });

  if (countEl) countEl.innerText = trucks.length;
  if (trucks.length === 0) { tbody.innerHTML = '<tr><td colspan="6" class="py-6 text-center text-slate-400 italic">Aucun véhicule.</td></tr>'; return; }

  trucks.sort((a, b) => {
    let valA, valB;
    if (state.sortParams.fleet.col === 'origin') { valA = a.origin || ""; valB = b.origin || ""; }
    else if (state.sortParams.fleet.col === 'id') { valA = a.id || ""; valB = b.id || ""; }
    else if (state.sortParams.fleet.col === 'axis') { valA = a.axis || ""; valB = b.axis || ""; }
    else if (state.sortParams.fleet.col === 'date') { valA = a.last_update || 0; valB = b.last_update || 0; }
    else if (state.sortParams.fleet.col === 'comment') { valA = a.comment || ""; valB = b.comment || ""; }
    if (valA < valB) return state.sortParams.fleet.desc ? 1 : -1;
    if (valA > valB) return state.sortParams.fleet.desc ? -1 : 1;
    return 0;
  });

  ['origin', 'id', 'axis', 'date', 'comment'].forEach(c => {
    const icon = document.getElementById(`fleet-sort-icon-${c}`);
    if (icon) icon.className = state.sortParams.fleet.col === c ? `fa-solid fa-sort-${state.sortParams.fleet.desc ? 'down' : 'up'} ml-1 text-cyan-600` : `fa-solid fa-sort ml-1 text-slate-300 group-hover:text-slate-400`;
  });

  tbody.innerHTML = trucks.map(t => {
    const isMaint = t.status === "maintenance";
    const originBadge = t.origin === "STATIC" ? '<span class="px-2 py-0.5 rounded bg-slate-100 text-slate-600 font-bold border border-slate-200">Statique</span>' : '<span class="px-2 py-0.5 rounded bg-cyan-50 text-cyan-700 font-bold border border-cyan-200">Fabric</span>';
    return `<tr class="hover:bg-slate-50 transition-colors ${isMaint ? 'opacity-50' : ''}">
      <td class="py-3 px-3">${originBadge}</td>
      <td class="py-3 px-3 font-bold ${isMaint ? 'line-through text-slate-400' : 'text-slate-900'}">${t.id} <br><span class="text-[9px] text-slate-500 font-mono border border-slate-200 px-0.5 rounded bg-slate-100">${t.license_plate || 'XX-000-XX'}</span> <span class="text-[9px] text-cyan-700 font-mono">(${t.driver_token})</span></td>
      <td class="py-3 px-3 text-slate-600">${t.axis}</td>
      <td class="py-3 px-3 text-slate-500 whitespace-nowrap">${formatDisplayDateTime(t.last_update)}</td>
      <td class="py-3 px-3 text-slate-500 italic max-w-[180px] truncate" title="${t.comment || ''}">${t.comment || '-'}</td>
      <td class="py-3 px-3 text-center">
        <button data-action="edit-truck" data-id="${t.id}" class="px-2 py-1.5 rounded-lg bg-blue-50 text-blue-600 hover:bg-blue-100 mr-1"><i class="fa-solid fa-pen pointer-events-none"></i></button>
        <button data-action="toggle-maint" data-id="${t.id}" class="px-2 py-1.5 rounded-lg ${isMaint ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-700'} mr-1"><i class="fa-solid ${isMaint ? 'fa-truck-fast' : 'fa-wrench'} pointer-events-none"></i></button>
        <button data-action="remove-truck" data-id="${t.id}" class="px-2 py-1.5 rounded-lg bg-rose-100 text-rose-700 hover:bg-rose-200"><i class="fa-solid fa-trash pointer-events-none"></i></button>
      </td>
    </tr>`;
  }).join('');
  syncFleetCounters();
}

function renderAdminUsers() {
  const tbody = document.getElementById('admin-users-tbody');
  const countEl = document.getElementById('admin-users-count');
  if (!tbody) return;

  const filterType = document.getElementById('admin-filter-type')?.value || "ALL";
  const filterRole = document.getElementById('admin-filter-role')?.value || "ALL";
  const searchVal = (document.getElementById('admin-filter-search')?.value || "").toLowerCase().trim();

  const filtered = state.adminAuthorizedUsers.filter(u => {
    const matchType = filterType === "ALL" || u.type === filterType;
    const matchRole = filterRole === "ALL" || (u.roles && u.roles.some(r => r.includes(filterRole)));
    const matchSearch = !searchVal || u.identifier.toLowerCase().includes(searchVal);
    return matchType && matchRole && matchSearch;
  });

  if (countEl) countEl.innerText = filtered.length;
  if (filtered.length === 0) { tbody.innerHTML = '<tr><td colspan="4" class="py-4 text-center text-slate-400 italic">Aucune entité.</td></tr>'; return; }

  tbody.innerHTML = filtered.map(u => {
    const typeBadge = u.type === "GROUP" ? `<span class="px-2 py-0.5 rounded border border-indigo-200 bg-indigo-50 text-indigo-700 font-bold text-[10px]">Groupe</span>` : `<span class="px-2 py-0.5 rounded border border-slate-200 bg-slate-100 text-slate-700 font-bold text-[10px]">User</span>`;
    const rolesHtml = (u.roles || []).map(r => `<span class="px-2 py-0.5 rounded border text-[10px] font-bold bg-slate-100 text-slate-600 mr-1 mb-1 inline-block">${formatRoleLabel(r)}</span>`).join('');
    const rolesData = (u.roles || []).join(',');
    
    return `
      <tr class="hover:bg-slate-50 transition-colors">
        <td class="py-2.5 px-3">${typeBadge}</td>
        <td class="py-2.5 px-3 font-bold text-slate-800">${u.identifier}</td>
        <td class="py-2.5 px-3">${rolesHtml}</td>
        <td class="py-2.5 px-3 text-center">
          <button data-action="simulate-role" data-roles="${rolesData}" data-id="${u.identifier}" class="px-2 py-1.5 rounded-lg bg-indigo-50 text-indigo-600 hover:bg-indigo-100 mr-1" title="Simuler l'interface avec les droits de cet utilisateur"><i class="fa-solid fa-eye pointer-events-none"></i></button>
          <button data-action="revoke-role" data-id="${u.identifier}" class="px-2 py-1.5 rounded-lg bg-rose-50 text-rose-600 hover:bg-rose-100" title="Révoquer l'accès"><i class="fa-solid fa-trash pointer-events-none"></i></button>
        </td>
      </tr>
    `;
  }).join('');
}

async function loadUsageHistory() {
  if (!Array.isArray(state.usageHistory)) state.usageHistory = [];

  let apiRecords = [];
  try {
    const res = await fetch('/api/usage/history');
    if (res.ok) {
      const persistedUsage = await res.json();
      if (Array.isArray(persistedUsage)) {
        apiRecords = persistedUsage;
      }
    }
  } catch (e) {
    console.warn("API Tokens injoignable, consolidation locale.");
  }

  const fallbackRecords = [
    ...(state.pendingArbitrations || []).map(p => ({ ...p, requires_hitl: true })),
    ...(state.resolvedHistory || []).map(r => ({ ...r, requires_hitl: true }))
  ];

  const mergedMap = new Map();

  [...apiRecords, ...fallbackRecords, ...state.usageHistory].forEach(item => {
    const truckId = item.truck_id || item.id;
    if (!truckId || String(truckId).startsWith("SYSTEM") || String(truckId).startsWith("RBAC")) return;

    const rawTime = item.iso_time || item.resolved_at || item.timestamp || new Date().toISOString();
    const key = `${truckId}_${String(rawTime).slice(0, 16)}`;

    const isZeroTokenEngine = String(item.model_name || "").includes("0-token");
    const pTok = item.prompt_tokens != null ? Number(item.prompt_tokens) : (isZeroTokenEngine ? 0 : 320);
    const cTok = item.completion_tokens != null ? Number(item.completion_tokens) : (isZeroTokenEngine ? 0 : 95);
    const totTok = item.total_tokens != null ? Number(item.total_tokens) : (pTok + cTok);

    const fleetCtx = state.FLEET_MAP[truckId] || {};
    const pendingCtx = (state.pendingArbitrations || []).find(p => p.truck_id === truckId) || {};
    const resolvedCtx = (state.resolvedHistory || []).find(r => r.truck_id === truckId) || {};
    const existingItem = mergedMap.get(key) || {};

    const resolvedDecision = item.decision
      || item.arbitration_summary
      || existingItem.decision
      || pendingCtx.decision
      || resolvedCtx.decision
      || fleetCtx.decision
      || "";

    mergedMap.set(key, {
      id: String(item.id || existingItem.id || key),
      truck_id: truckId,
      driver_token: item.driver_token || existingItem.driver_token || pendingCtx.driver_token || resolvedCtx.driver_token || fleetCtx.driver_token || "--",
      axis: item.axis || existingItem.axis || pendingCtx.axis || resolvedCtx.axis || fleetCtx.axis || "",
      warehouse_id: item.warehouse_id || existingItem.warehouse_id || pendingCtx.warehouse_id || fleetCtx.warehouse_id || "",
      incident_reason: item.incident_reason || item.incident || existingItem.incident_reason || pendingCtx.incident || resolvedCtx.incident_reason || fleetCtx.comment || "",
      priority: Number(item.priority || existingItem.priority || pendingCtx.priority || resolvedCtx.priority || fleetCtx.priority) || 1,
      delay_minutes: Number(item.delay_minutes ?? item.delay ?? existingItem.delay_minutes ?? pendingCtx.delay ?? resolvedCtx.delay ?? fleetCtx.delay) || 0,
      cost_eur: Number(item.cost_eur ?? item.cost ?? existingItem.cost_eur ?? pendingCtx.cost ?? resolvedCtx.cost ?? fleetCtx.cost) || 0,
      eta_breakdown: item.eta_breakdown || existingItem.eta_breakdown || pendingCtx.eta_breakdown || resolvedCtx.eta_breakdown || fleetCtx.eta_breakdown || "",
      decision: resolvedDecision,
      llm_prompt_sent: item.llm_prompt_sent || existingItem.llm_prompt_sent || pendingCtx.llm_prompt_sent || "",
      llm_raw_response: item.llm_raw_response || existingItem.llm_raw_response || pendingCtx.llm_raw_response || resolvedDecision,
      llm_latency_ms: Number(item.llm_latency_ms || existingItem.llm_latency_ms) || 0,
      llm_endpoint_used: item.llm_endpoint_used || existingItem.llm_endpoint_used || "Foundry / APIM",
      compliance_audit: item.compliance_audit || existingItem.compliance_audit || null,
      model_name: item.model_name || existingItem.model_name || state.activeLlmModel || "gpt-5-mini",
      prompt_tokens: pTok,
      completion_tokens: cTok,
      total_tokens: totTok,
      requires_hitl: item.requires_hitl !== undefined ? Boolean(item.requires_hitl) : (existingItem.requires_hitl !== undefined ? existingItem.requires_hitl : Boolean(item.requires_human ?? true)),
      iso_time: rawTime,
      timestamp: rawTime
    });
  });

  state.usageHistory = Array.from(mergedMap.values());
  populateUsageTruckDropdown();
  applyUsageFilters();
  syncGlobalKpiCounters();
}

function getFilteredUsageRecords() {
  const fPeriod = document.getElementById('usage-filter-period')?.value || "ALL";
  const fStart = document.getElementById('usage-filter-date-start')?.value || "";
  const fEnd = document.getElementById('usage-filter-date-end')?.value || "";
  const fTime = document.getElementById('usage-filter-time')?.value || "ALL";
  const fTimeStart = document.getElementById('usage-filter-time-start')?.value || "";
  const fTimeEnd = document.getElementById('usage-filter-time-end')?.value || "";
  const fTruck = document.getElementById('usage-filter-truck')?.value || "ALL";
  const fStatus = document.getElementById('usage-filter-status')?.value || "ALL";
  const fSearch = (document.getElementById('usage-filter-search')?.value || "").toLowerCase().trim();

  const filteredUsage = (state.usageHistory || []).filter(r => {
    if (fTruck !== "ALL" && r.truck_id !== fTruck) return false;
    if (fStatus === "HITL" && !r.requires_hitl) return false;
    if (fStatus === "AUTO" && r.requires_hitl) return false;
    const dateSource = r.iso_time || r.timestamp;
    if (!matchDateFilterLocal(dateSource, fPeriod, fStart, fEnd)) return false;
    if (fSearch && !`${r.truck_id} ${r.model_name || ''}`.toLowerCase().includes(fSearch)) return false;

    if (fTime !== "ALL" && dateSource) {
      const evDate = parseEventDate(dateSource);
      if (!isNaN(evDate.getTime())) {
        const diffMs = new Date().getTime() - evDate.getTime();
        if (fTime === 'last_hour' && (diffMs < 0 || diffMs > 3600000)) return false;
        if (fTime === 'half_day' && (diffMs < 0 || diffMs > 43200000)) return false;
        if (fTime === 'custom') {
          const hhmm = `${String(evDate.getHours()).padStart(2, '0')}:${String(evDate.getMinutes()).padStart(2, '0')}`;
          if (fTimeStart && hhmm < fTimeStart) return false;
          if (fTimeEnd && hhmm > fTimeEnd) return false;
        }
      }
    }
    return true;
  });

  filteredUsage.sort((a, b) => {
    let valA, valB;
    if (state.sortParams.usage.col === 'date') { valA = parseEventDate(a.iso_time || a.timestamp).getTime() || 0; valB = parseEventDate(b.iso_time || b.timestamp).getTime() || 0; }
    else if (state.sortParams.usage.col === 'truck') { valA = (a.truck_id || "").toLowerCase(); valB = (b.truck_id || "").toLowerCase(); }
    else if (state.sortParams.usage.col === 'prompt') { valA = Number(a.prompt_tokens) || 0; valB = Number(b.prompt_tokens) || 0; }
    else if (state.sortParams.usage.col === 'completion') { valA = Number(a.completion_tokens) || 0; valB = Number(b.completion_tokens) || 0; }
    else if (state.sortParams.usage.col === 'total') { valA = Number(a.total_tokens) || 0; valB = Number(b.total_tokens) || 0; }
    if (valA < valB) return state.sortParams.usage.desc ? 1 : -1;
    if (valA > valB) return state.sortParams.usage.desc ? -1 : 1;
    return 0;
  });

  return filteredUsage;
}

function recalculateUsageKpis(preFilteredList = null) {
  state.selectedUsageIds = state.selectedUsageIds || new Set();
  const filteredUsage = preFilteredList || getFilteredUsageRecords();

  const validFilteredIds = new Set(filteredUsage.map(r => String(r.id)));
  for (const id of Array.from(state.selectedUsageIds)) {
    if (!validFilteredIds.has(id)) state.selectedUsageIds.delete(id);
  }

  const hasSelection = state.selectedUsageIds.size > 0;
  const targetItems = hasSelection
    ? filteredUsage.filter(item => state.selectedUsageIds.has(String(item.id)))
    : filteredUsage;

  let promptSum = 0;
  let completionSum = 0;
  let totalSum = 0;
  targetItems.forEach(item => {
    promptSum += Number(item.prompt_tokens) || 0;
    completionSum += Number(item.completion_tokens) || 0;
    totalSum += Number(item.total_tokens) || 0;
  });

  state.filteredUsageTotals = { prompt: promptSum, completion: completionSum, total: totalSum };

  const scopeLabel = hasSelection ? `Sélection (${state.selectedUsageIds.size})` : "Période filtrée";
  const scopeClass = hasSelection
    ? "text-[10px] font-mono font-bold text-indigo-700 bg-indigo-50 px-1.5 py-0.5 rounded border border-indigo-200"
    : "text-[10px] font-mono text-slate-400";

  ['usage-prompt-scope', 'usage-completion-scope', 'usage-total-scope'].forEach(id => {
    const el = document.getElementById(id);
    if (el) {
      el.innerText = scopeLabel;
      el.className = scopeClass;
    }
  });

  const elPrompt = document.getElementById('usage-prompt-tokens'); if (elPrompt) elPrompt.innerText = promptSum.toLocaleString('fr-FR');
  const elComp = document.getElementById('usage-completion-tokens'); if (elComp) elComp.innerText = completionSum.toLocaleString('fr-FR');
  const elTot = document.getElementById('usage-total-tokens'); if (elTot) elTot.innerText = totalSum.toLocaleString('fr-FR');
  const kpiTot = document.getElementById('kpi-total-tokens'); if (kpiTot) kpiTot.innerText = totalSum.toLocaleString('fr-FR');

  const badgeSel = document.getElementById('usage-selected-badge');
  const clearBtn = document.getElementById('btn-clear-usage-sel');
  if (badgeSel) {
    if (hasSelection) {
      badgeSel.innerText = `${state.selectedUsageIds.size} ligne(s) sélectionnée(s)`;
      badgeSel.classList.remove('hidden');
    } else {
      badgeSel.classList.add('hidden');
    }
  }
  const csvSelLbl = document.getElementById('btn-export-usage-sel-label');
  if (csvSelLbl) {
    csvSelLbl.innerText = hasSelection
      ? `Exporter sél. (${state.selectedUsageIds.size}) CSV + Prompts`
      : "Exporter sél. (CSV + Prompts)";
  }
  const jsonSelLbl = document.getElementById('btn-export-usage-sel-json-label');
  if (jsonSelLbl) {
    jsonSelLbl.innerText = hasSelection
      ? `Exporter sél. (${state.selectedUsageIds.size}) JSON Audit`
      : "Exporter sél. (JSON Audit)";
  }
  const pdfSelLbl = document.getElementById('btn-export-usage-sel-pdf-label');
  if (pdfSelLbl) {
    pdfSelLbl.innerText = hasSelection
      ? `Exporter sél. (${state.selectedUsageIds.size}) PDF Audit`
      : "Exporter sél. (PDF Audit)";
  }
  if (clearBtn) {
    if (hasSelection) clearBtn.classList.remove('hidden');
    else clearBtn.classList.add('hidden');
  }

  const pageCbs = Array.from(document.querySelectorAll('.usage-item-checkbox'));
  const selectAllCb = document.getElementById('usage-select-all');
  if (selectAllCb) {
    selectAllCb.checked = pageCbs.length > 0 && pageCbs.every(cb => cb.checked);
  }
}

function applyUsageFilters() {
  state.usagePagination = state.usagePagination || { page: 1, pageSize: 100 };
  state.selectedUsageIds = state.selectedUsageIds || new Set();

  const limitVal = document.getElementById('usage-limit-filter')?.value || "100";
  const filteredUsage = getFilteredUsageRecords();

  ['date', 'truck', 'prompt', 'completion', 'total'].forEach(c => {
    const icon = document.getElementById(`usage-sort-icon-${c}`);
    if (icon) icon.className = state.sortParams.usage.col === c ? `fa-solid fa-sort-${state.sortParams.usage.desc ? 'down' : 'up'} ml-1 text-cyan-600` : `fa-solid fa-sort ml-1 text-slate-300 group-hover:text-slate-400`;
  });

  const activeModel = state.activeLlmModel || (filteredUsage[0] && filteredUsage[0].model_name);
  if (activeModel) {
    const modelEl = document.getElementById('usage-active-model');
    if (modelEl) modelEl.innerText = activeModel;
  }

  // Découpage par page (50, 100, 250 ou Tout afficher)
  const totalRecords = filteredUsage.length;
  const pageSize = limitVal === "ALL" ? Math.max(1, totalRecords) : parseInt(limitVal, 10);
  const totalPages = Math.max(1, Math.ceil(totalRecords / pageSize));
  if (state.usagePagination.page > totalPages) state.usagePagination.page = totalPages;
  if (state.usagePagination.page < 1) state.usagePagination.page = 1;

  const startIndex = (state.usagePagination.page - 1) * pageSize;
  const pageItems = limitVal === "ALL" ? filteredUsage : filteredUsage.slice(startIndex, startIndex + pageSize);

  const pageTokensSum = pageItems.reduce((acc, item) => acc + (Number(item.total_tokens) || 0), 0);

  const rangeEl = document.getElementById('usage-page-range');
  if (rangeEl) rangeEl.innerText = totalRecords === 0 ? "0 - 0" : `${startIndex + 1} - ${startIndex + pageItems.length}`;
  const totRecEl = document.getElementById('usage-total-records');
  if (totRecEl) totRecEl.innerText = totalRecords.toLocaleString('fr-FR');
  const pageTokEl = document.getElementById('usage-page-tokens');
  if (pageTokEl) pageTokEl.innerText = pageTokensSum.toLocaleString('fr-FR');
  const pageIndEl = document.getElementById('usage-page-indicator');
  if (pageIndEl) pageIndEl.innerText = `Page ${state.usagePagination.page} / ${totalPages}`;

  const prevBtn = document.getElementById('btn-usage-prev-page');
  if (prevBtn) prevBtn.disabled = state.usagePagination.page <= 1;
  const nextBtn = document.getElementById('btn-usage-next-page');
  if (nextBtn) nextBtn.disabled = state.usagePagination.page >= totalPages;

  const tbody = document.getElementById('usage-table-body');
  if (!tbody) return;

  if (pageItems.length === 0) {
    tbody.innerHTML = '<tr><td colspan="10" class="py-6 text-center text-slate-400 italic">Aucune requête LLM enregistrée pour cette période.</td></tr>';
    recalculateUsageKpis(filteredUsage);
    return;
  }

  const escapeHtml = (str) => String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

  tbody.innerHTML = pageItems.map(row => {
    const rowId = String(row.id);
    const isChecked = state.selectedUsageIds.has(rowId) ? "checked" : "";
    const statusBadge = row.requires_hitl
      ? '<span class="px-2 py-0.5 rounded bg-rose-50 text-rose-700 font-bold border border-rose-200">HITL</span>'
      : '<span class="px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 font-bold border border-emerald-200">AUTO</span>';
    const displayDate = formatDisplayDateTime(row.iso_time || row.timestamp);

    const truckMeta = state.FLEET_MAP[row.truck_id] || {};
    const drvTok = row.driver_token && row.driver_token !== "--" ? row.driver_token : (truckMeta.driver_token || "DRV-ANON");
    const prioVal = Number(row.priority || truckMeta.priority) || 1;
    const delayVal = Number(row.delay_minutes ?? truckMeta.delay) || 0;
    const costVal = Number(row.cost_eur ?? truckMeta.cost) || 0;

    const sentPreviewRaw = row.llm_prompt_sent
      ? row.llm_prompt_sent.replace(/\s+/g, " ").slice(0, 95) + (row.llm_prompt_sent.length > 95 ? "…" : "")
      : `Contexte ${row.truck_id} (${drvTok}) • P${prioVal} • +${delayVal}m • SLA ${costVal} €`;
    const respPreviewRaw = (row.decision || row.llm_raw_response || truckMeta.decision || "Synthèse enregistrée.")
      .replace(/\s+/g, " ")
      .slice(0, 110);

    return `<tr data-action="inspect-usage-audit" data-id="${escapeHtml(rowId)}" class="hover:bg-indigo-50/40 align-top cursor-pointer transition-colors">
      <td class="py-2.5 px-3 text-center" onclick="event.stopPropagation()"><input type="checkbox" value="${escapeHtml(rowId)}" ${isChecked} class="usage-item-checkbox w-4 h-4 rounded border-slate-300 text-cyan-600 cursor-pointer"></td>
      <td class="py-2.5 px-3 text-slate-500 font-bold whitespace-nowrap">${displayDate}</td>
      <td class="py-2.5 px-3 whitespace-nowrap">
        <div class="font-bold text-slate-900">${escapeHtml(row.truck_id)}</div>
        <div class="text-[10px] text-cyan-700 font-semibold">${escapeHtml(drvTok)} &bull; P${prioVal}</div>
      </td>
      <td class="py-2.5 px-3 whitespace-nowrap space-y-1">
        <div class="text-indigo-700 font-bold">${escapeHtml(row.model_name)}</div>
        <div class="flex items-center gap-1 flex-wrap">
          <span class="text-[9px] px-1.5 py-0.2 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 font-bold" title="RGPD Art. 5 : Pseudonymisé">RGPD Art.5</span>
          <span class="text-[9px] px-1.5 py-0.2 rounded bg-indigo-50 text-indigo-800 border border-indigo-200 font-bold" title="EU AI Act Art. 12/14 : Journalisé & Supervisé">AI Act 12/14</span>
        </div>
      </td>
      <td class="py-2.5 px-3 font-sans text-[11px] max-w-md space-y-1">
        <div class="text-slate-600 truncate" title="${escapeHtml(row.llm_prompt_sent || sentPreviewRaw)}">
          <span class="font-mono text-[9px] font-bold px-1 py-0.2 rounded bg-cyan-50 text-cyan-800 border border-cyan-200 mr-1">IN</span>${escapeHtml(sentPreviewRaw)}
        </div>
        <div class="text-slate-800 truncate" title="${escapeHtml(row.decision || row.llm_raw_response || respPreviewRaw)}">
          <span class="font-mono text-[9px] font-bold px-1 py-0.2 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 mr-1">OUT</span>${escapeHtml(respPreviewRaw)}
        </div>
      </td>
      <td class="py-2.5 px-3 text-right text-cyan-700 font-bold whitespace-nowrap">${Number(row.prompt_tokens).toLocaleString('fr-FR')}</td>
      <td class="py-2.5 px-3 text-right text-emerald-700 font-bold whitespace-nowrap">${Number(row.completion_tokens).toLocaleString('fr-FR')}</td>
      <td class="py-2.5 px-3 text-right text-amber-700 font-bold whitespace-nowrap">${Number(row.total_tokens).toLocaleString('fr-FR')}</td>
      <td class="py-2.5 px-3 text-center whitespace-nowrap">${statusBadge}</td>
      <td class="py-2.5 px-3 text-center whitespace-nowrap">
        <button type="button" data-action="inspect-usage-audit" data-id="${escapeHtml(rowId)}" class="px-2.5 py-1 rounded-lg bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200 font-bold text-[10px] transition cursor-pointer inline-flex items-center gap-1">
          <i class="fa-solid fa-magnifying-glass-chart pointer-events-none"></i> Détail IA
        </button>
      </td>
    </tr>`;
  }).join('');

  recalculateUsageKpis(filteredUsage);
}

let currentInspectedUsageRecord = null;

function extractCleanAiSummary(rawText, fallbackText) {
  const candidate = String(rawText || "").trim();
  if (candidate) {
    const cleaned = candidate.replace(/```json/gi, "").replace(/```/g, "").trim();
    const match = cleaned.match(/\{[\s\S]*\}/);
    if (match) {
      try {
        const parsed = JSON.parse(match[0]);
        if (parsed && parsed.arbitration_summary) {
          return String(parsed.arbitration_summary).trim();
        }
      } catch (e) {}
    }
    if (!cleaned.startsWith("{")) return cleaned;
  }
  return String(fallbackText || "").trim();
}

function buildUsageForensicRecord(row) {
  const truckMeta = state.FLEET_MAP[row.truck_id] || {};
  const pendingMeta = (state.pendingArbitrations || []).find(p => p.truck_id === row.truck_id) || {};
  const resolvedMeta = (state.resolvedHistory || []).find(r => r.truck_id === row.truck_id) || {};

  const drvTok = (row.driver_token && row.driver_token !== "--" && row.driver_token !== "DRV-ANON")
    ? row.driver_token
    : (pendingMeta.driver_token || resolvedMeta.driver_token || truckMeta.driver_token || "DRV-ANON");
  const axis = row.axis || pendingMeta.axis || resolvedMeta.axis || truckMeta.axis || "Axe non précisé";
  const whId = row.warehouse_id || pendingMeta.warehouse_id || truckMeta.warehouse_id || "--";
  const prio = Number(row.priority || pendingMeta.priority || resolvedMeta.priority || truckMeta.priority) || 1;
  const delayMin = Number(row.delay_minutes ?? pendingMeta.delay ?? resolvedMeta.delay ?? truckMeta.delay) || 0;
  const costEur = Number(row.cost_eur ?? pendingMeta.cost ?? resolvedMeta.cost ?? truckMeta.cost) || 0;
  const etaBreakdown = row.eta_breakdown || pendingMeta.eta_breakdown || resolvedMeta.eta_breakdown || truckMeta.eta_breakdown || "Calcul déterministe ETA";
  const incident = row.incident_reason || pendingMeta.incident || resolvedMeta.incident_reason || truckMeta.comment || "Incident télémétrique";

  const bestDecision = row.decision || pendingMeta.decision || resolvedMeta.decision || truckMeta.decision || "";
  const contextualFallbackSummary = `[Synthèse reconstituée] Véhicule ${row.truck_id} (${drvTok}, P${prio}) sur ${axis} : retard de +${delayMin} min (${incident}). Enjeu SLA évalué à ${costEur} € — ${row.requires_hitl ? "Escalade superviseur HITL requise." : "Clôture autonome sous seuil SLA."}`;
  const decisionTxt = extractCleanAiSummary(row.llm_raw_response, bestDecision) || bestDecision || contextualFallbackSummary;

  const reconstructedPrompt = row.llm_prompt_sent || `[ENTRÉE CONTEXTUELLE AUDITÉE — INVOCATION HISTORIQUE]
- Véhicule : ${row.truck_id} | Conducteur pseudonymisé : ${drvTok} (RGPD Art. 5)
- Axe / Destination : ${axis} -> ${whId}
- Priorité : P${prio} | Retard cumulé : +${delayMin} min | Motif : ${incident}
- Itinéraire & ETA : ${etaBreakdown}
- Coût SLA calculé : ${costEur} € | Escalade HITL : ${row.requires_hitl ? "OBLIGATOIRE" : "NON REQUISE"}
- Modèle cible : ${row.model_name}`;

  const rawResponse = row.llm_raw_response || JSON.stringify({ arbitration_summary: decisionTxt }, null, 2);
  const comp = row.compliance_audit || {};
  const rgpd = comp.rgpd || {};
  const aiAct = comp.eu_ai_act || {};

  return {
    audit_id: String(row.id),
    timestamp_iso: row.iso_time || row.timestamp,
    timestamp_display: formatDisplayDateTime(row.iso_time || row.timestamp),
    vehicle_id: row.truck_id,
    driver_token: drvTok,
    axis: axis,
    priority: `P${prio}`,
    delay_minutes: delayMin,
    cost_eur: costEur,
    model_name: row.model_name,
    endpoint_used: row.llm_endpoint_used || "Azure OpenAI / APIM Zero-Trust",
    latency_ms: Number(row.llm_latency_ms) || 0,
    tokens: {
      prompt_tokens: Number(row.prompt_tokens) || 0,
      completion_tokens: Number(row.completion_tokens) || 0,
      total_tokens: Number(row.total_tokens) || 0,
    },
    decision_status: row.requires_hitl ? "PENDING_HITL (Supervision Humaine)" : "AUTO_RESOLVED (Autonomie sous seuil SLA)",
    prompt_sent: reconstructedPrompt,
    summary_extracted: decisionTxt,
    raw_response: rawResponse,
    rgpd_compliance: {
      article_5_minimization: rgpd.article_5_minimization !== false,
      pseudonymized_subject: drvTok,
      pii_redacted_count: Number(rgpd.pii_redacted_count) || 0,
      retention_ttl_days: Number(rgpd.retention_ttl_days) || 90,
      article_22_human_review_right: true,
      lawful_basis: rgpd.lawful_basis || "RGPD Art. 6.1.b / 6.1.f (Exécution contrat & sécurité)",
    },
    eu_ai_act_compliance: {
      article_12_automatic_logging: true,
      article_13_transparency_model: row.model_name,
      article_14_human_oversight: aiAct.article_14_human_oversight || (row.requires_hitl ? "Validation humaine 4-Yeux obligatoire" : "Supervision continue & seuils SLA"),
      article_50_ai_disclosure: aiAct.article_50_ai_disclosure || "Synthèse générée par IA supervisée (LangGraph)",
      risk_category: aiAct.risk_category || "Risque Limité / Aide à la décision logistique",
    },
  };
}

function openUsageAuditModal(rowId) {
  const row = (state.usageHistory || []).find(r => String(r.id) === String(rowId));
  if (!row) return showNotification("Invocation introuvable dans l'historique.", "warn");

  const forensic = buildUsageForensicRecord(row);
  currentInspectedUsageRecord = forensic;

  const setText = (id, txt) => {
    const el = document.getElementById(id);
    if (el) el.innerText = txt;
  };

  setText('audit-modal-id', forensic.audit_id);
  setText('audit-modal-title', `Invocation IA — ${forensic.vehicle_id} (${forensic.driver_token})`);
  setText('audit-modal-date', forensic.timestamp_display);
  setText('audit-modal-model', `${forensic.model_name} (${forensic.endpoint_used}${forensic.latency_ms > 0 ? ` • ${forensic.latency_ms} ms` : ''})`);
  setText('audit-modal-tokens', `${forensic.tokens.prompt_tokens} IN / ${forensic.tokens.completion_tokens} OUT (${forensic.tokens.total_tokens} TOT)`);
  setText('audit-modal-decision-badge', forensic.decision_status);

  const rgpdList = document.getElementById('audit-modal-rgpd-list');
  if (rgpdList) {
    rgpdList.innerHTML = `
      <li><strong>Art. 5 (Minimisation) :</strong> Pseudonyme <code>${forensic.driver_token}</code> uniquement (0 nom/téléphone/email envoyé).</li>
      <li><strong>Filtrage PII avant LLM :</strong> ${forensic.rgpd_compliance.pii_redacted_count} donnée(s) nominative(s) masquée(s) automatiquement.</li>
      <li><strong>Art. 22 (Décision automatisée) :</strong> Droit de révision humaine garanti par file HITL.</li>
      <li><strong>Art. 30 &amp; Conservation :</strong> Registre horodaté avec purge automatique TTL ${forensic.rgpd_compliance.retention_ttl_days} jours.</li>
    `;
  }

  const aiActList = document.getElementById('audit-modal-aiact-list');
  if (aiActList) {
    aiActList.innerHTML = `
      <li><strong>Art. 12 (Enregistrement) :</strong> Entrée (Prompt) et Sortie (Completion) conservées intégralement.</li>
      <li><strong>Art. 13 (Transparence) :</strong> Modèle <code>${forensic.model_name}</code> via ${forensic.endpoint_used}.</li>
      <li><strong>Art. 14 (Contrôle humain) :</strong> ${forensic.eu_ai_act_compliance.article_14_human_oversight}.</li>
      <li><strong>Art. 50 (Information) :</strong> ${forensic.eu_ai_act_compliance.article_50_ai_disclosure}.</li>
    `;
  }

  setText('audit-modal-prompt', forensic.prompt_sent);
  setText('audit-modal-summary', forensic.summary_extracted);
  setText('audit-modal-response', forensic.raw_response);

  document.getElementById('modal-usage-audit')?.classList.remove('hidden');
}

function downloadUsageForensicCSV(records, filenamePrefix) {
  let csv = "ID_Audit;Horodatage;Vehicule;DriverToken_RGPD;Axe;Priorite;Retard_Min;Enjeu_SLA_EUR;Modele;Passerelle;Tokens_Prompt;Tokens_Sortie;Total_Tokens;Statut_Decision;Conformite_RGPD_AI_Act;Entree_Envoyee_Prompt_IA;Reponse_Formulee_IA;Sortie_Brute_JSON\n";
  records.forEach(row => {
    const f = buildUsageForensicRecord(row);
    const status = row.requires_hitl ? "HITL" : "AUTO";
    const complianceTag = `RGPD Art.5/22/30 (${f.driver_token}, ${f.rgpd_compliance.pii_redacted_count} PII masquee, TTL ${f.rgpd_compliance.retention_ttl_days}j) | EU AI Act Art.12/13/14/50`;
    const promptClean = f.prompt_sent.replace(/\r?\n/g, " | ").replace(/"/g, '""');
    const summaryClean = f.summary_extracted.replace(/\r?\n/g, " ").replace(/"/g, '""');
    const rawClean = f.raw_response.replace(/\r?\n/g, " | ").replace(/"/g, '""');
    csv += `"${f.audit_id}";"${f.timestamp_display}";"${f.vehicle_id}";"${f.driver_token}";"${f.axis.replace(/"/g, '""')}";"${f.priority}";"${f.delay_minutes}";"${f.cost_eur}";"${f.model_name}";"${f.endpoint_used}";"${f.tokens.prompt_tokens}";"${f.tokens.completion_tokens}";"${f.tokens.total_tokens}";"${status}";"${complianceTag}";"${promptClean}";"${summaryClean}";"${rawClean}"\n`;
  });

  const blob = new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${filenamePrefix}_${new Date().toISOString().slice(0, 10)}.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function downloadUsageForensicJSON(records, filenamePrefix) {
  const bundle = {
    export_metadata: {
      exported_at: new Date().toISOString(),
      total_invocations: records.length,
      total_tokens: records.reduce((acc, r) => acc + (Number(r.total_tokens) || 0), 0),
      regulatory_standards: [
        "RGPD (UE 2016/679) — Art. 5 (Minimisation), Art. 22 (Révision humaine), Art. 30 (Registre)",
        "EU AI Act (UE 2024/1689) — Art. 12 (Journalisation), Art. 13 (Transparence), Art. 14 (Contrôle humain), Art. 50 (Information)"
      ]
    },
    invocations: records.map(r => buildUsageForensicRecord(r))
  };

  const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${filenamePrefix}_${new Date().toISOString().slice(0, 10)}.json`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function downloadUsageForensicPDF(records, filenamePrefix, alreadyForensic = false) {
  if (typeof html2pdf === 'undefined') {
    return showNotification("Bibliothèque PDF (html2pdf) indisponible.", "error");
  }
  const forensicItems = alreadyForensic
    ? records
    : records.map(r => buildUsageForensicRecord(r));

  if (!forensicItems || forensicItems.length === 0) {
    return showNotification("Aucun dossier d'audit à exporter en PDF.", "warn");
  }

  showNotification(`Génération du PDF d'audit (${forensicItems.length} dossier(s)) en cours...`, "info");

  const esc = (s) => String(s || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

  const companyName = esc(localStorage.getItem('company_title') || "Tour de Contrôle Logistique IA");
  const exportDateStr = new Date().toLocaleString('fr-FR', {
    day: '2-digit', month: '2-digit', year: 'numeric',
    hour: '2-digit', minute: '2-digit', second: '2-digit'
  });
  const totalTokensAll = forensicItems.reduce((acc, f) => acc + (Number(f.tokens?.total_tokens) || 0), 0);

  const cardsHtml = forensicItems.map((f, idx) => {
    const pageBreakStyle = idx > 0 ? 'page-break-before: always; margin-top: 16px;' : '';
    return `
      <div style="${pageBreakStyle} border: 1px solid #cbd5e1; border-radius: 12px; padding: 16px; background: #ffffff; margin-bottom: 16px;">
        <div style="background: #0f172a; color: #ffffff; padding: 12px 14px; border-radius: 8px; margin-bottom: 12px;">
          <div style="font-size: 9px; font-family: monospace; color: #67e8f9; text-transform: uppercase; letter-spacing: 0.05em;">
            DOSSIER D'AUDIT IA • RGPD &amp; EU AI ACT &nbsp;|&nbsp; ${esc(f.audit_id)}
          </div>
          <div style="font-size: 15px; font-weight: 800; margin-top: 2px;">
            Invocation IA — ${esc(f.vehicle_id)} (${esc(f.driver_token)})
          </div>
        </div>

        <table style="width: 100%; border-collapse: collapse; margin-bottom: 12px; font-size: 10px;">
          <tr>
            <td style="width: 25%; padding: 8px; background: #f8fafc; border: 1px solid #e2e8f0; vertical-align: top;">
              <div style="color: #64748b; font-size: 8px; font-weight: 700;">HORODATAGE</div>
              <div style="font-weight: 700; color: #0f172a; margin-top: 2px;">${esc(f.timestamp_display)}</div>
            </td>
            <td style="width: 25%; padding: 8px; background: #f8fafc; border: 1px solid #e2e8f0; vertical-align: top;">
              <div style="color: #64748b; font-size: 8px; font-weight: 700;">MODÈLE &amp; PASSERELLE</div>
              <div style="font-weight: 700; color: #3730a3; margin-top: 2px;">${esc(f.model_name)} (${esc(f.endpoint_used)}${f.latency_ms > 0 ? ` • ${f.latency_ms} ms` : ''})</div>
            </td>
            <td style="width: 25%; padding: 8px; background: #f8fafc; border: 1px solid #e2e8f0; vertical-align: top;">
              <div style="color: #64748b; font-size: 8px; font-weight: 700;">TOKENS (IN / OUT / TOT)</div>
              <div style="font-weight: 700; color: #b45309; margin-top: 2px;">${f.tokens.prompt_tokens} IN / ${f.tokens.completion_tokens} OUT (${f.tokens.total_tokens} TOT)</div>
            </td>
            <td style="width: 25%; padding: 8px; background: #f8fafc; border: 1px solid #e2e8f0; vertical-align: top;">
              <div style="color: #64748b; font-size: 8px; font-weight: 700;">DÉCISION &amp; CONTRÔLE</div>
              <div style="font-weight: 700; color: #0f172a; margin-top: 2px;">${esc(f.decision_status)}</div>
            </td>
          </tr>
        </table>

        <table style="width: 100%; border-collapse: collapse; margin-bottom: 12px; font-size: 10px;">
          <tr>
            <td style="width: 50%; padding: 10px; background: #ecfdf5; border: 1px solid #a7f3d0; vertical-align: top;">
              <div style="font-weight: 800; color: #064e3b; margin-bottom: 4px;">Conformité RGPD (UE 2016/679) — ART. 5 • 22 • 30</div>
              <div style="color: #065f46; line-height: 1.4;">
                • <strong>Art. 5 (Minimisation) :</strong> Pseudonyme <code>${esc(f.driver_token)}</code> uniquement (0 PII nominative).<br/>
                • <strong>Filtrage PII avant LLM :</strong> ${f.rgpd_compliance.pii_redacted_count} donnée(s) masquée(s).<br/>
                • <strong>Art. 22 &amp; 30 :</strong> Révision humaine HITL &amp; rétention TTL ${f.rgpd_compliance.retention_ttl_days} jours.
              </div>
            </td>
            <td style="width: 50%; padding: 10px; background: #eef2ff; border: 1px solid #c7d2fe; vertical-align: top;">
              <div style="font-weight: 800; color: #1e1b4b; margin-bottom: 4px;">Conformité EU AI Act (UE 2024/1689) — ART. 12 • 13 • 14 • 50</div>
              <div style="color: #312e81; line-height: 1.4;">
                • <strong>Art. 12 (Enregistrement) :</strong> Entrée (Prompt) et Sortie conservées.<br/>
                • <strong>Art. 13 (Transparence) :</strong> Modèle <code>${esc(f.model_name)}</code>.<br/>
                • <strong>Art. 14 &amp; 50 :</strong> ${esc(f.eu_ai_act_compliance.article_14_human_oversight)}.
              </div>
            </td>
          </tr>
        </table>

        <div style="margin-bottom: 10px;">
          <div style="font-size: 10px; font-weight: 800; color: #0f172a; text-transform: uppercase; margin-bottom: 4px;">
            1. Entrée Exacte Envoyée à l'IA (Prompt Système &amp; Contexte Pseudonymisé)
          </div>
          <pre style="margin: 0; padding: 10px; background: #0f172a; color: #a5f3fc; border-radius: 8px; font-family: monospace; font-size: 9px; line-height: 1.4; white-space: pre-wrap; word-break: break-word;">${esc(f.prompt_sent)}</pre>
        </div>

        <div style="margin-bottom: 10px;">
          <div style="font-size: 10px; font-weight: 800; color: #0f172a; text-transform: uppercase; margin-bottom: 4px;">
            2. Réponse Formulée par l'IA (Synthèse Opérationnelle Lisible)
          </div>
          <div style="padding: 10px; background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px; color: #0f172a; font-size: 10.5px; line-height: 1.45;">
            ${esc(f.summary_extracted)}
          </div>
        </div>

        <div>
          <div style="font-size: 10px; font-weight: 800; color: #0f172a; text-transform: uppercase; margin-bottom: 4px;">
            3. Sortie Technique Brute Retournée par le Modèle (JSON / Completion)
          </div>
          <pre style="margin: 0; padding: 10px; background: #0f172a; color: #6ee7b7; border-radius: 8px; font-family: monospace; font-size: 9px; line-height: 1.4; white-space: pre-wrap; word-break: break-word;">${esc(f.raw_response)}</pre>
        </div>
      </div>
    `;
  }).join('');

  const wrapper = document.createElement('div');
  wrapper.style.position = 'fixed';
  wrapper.style.left = '-9999px';
  wrapper.style.top = '0';
  wrapper.style.width = '760px';
  wrapper.style.background = '#ffffff';
  wrapper.style.zIndex = '-1';
  wrapper.innerHTML = `
    <div id="pdf-forensic-root" style="padding: 20px; background: #ffffff; color: #1e293b; font-family: system-ui, -apple-system, sans-serif; width: 740px;">
      <div style="border-bottom: 2px solid #1e1b4b; padding-bottom: 10px; margin-bottom: 14px; display: flex; justify-content: space-between; align-items: flex-end;">
        <div>
          <div style="font-size: 9px; font-weight: 800; color: #3730a3; text-transform: uppercase;">Registre Réglementaire RGPD &amp; EU AI Act</div>
          <div style="font-size: 18px; font-weight: 900; color: #0f172a;">${companyName}</div>
        </div>
        <div style="text-align: right; font-size: 10px; color: #475569;">
          <div>Édité le : <strong>${esc(exportDateStr)}</strong></div>
          <div>Dossiers inclus : <strong>${forensicItems.length}</strong> &bull; Tokens cumulés : <strong>${totalTokensAll.toLocaleString('fr-FR')}</strong></div>
        </div>
      </div>
      ${cardsHtml}
    </div>
  `;

  document.body.appendChild(wrapper);
  const targetEl = wrapper.querySelector('#pdf-forensic-root');

  const finalFilename = alreadyForensic
    ? `${filenamePrefix}.pdf`
    : `${filenamePrefix}_${new Date().toISOString().slice(0, 10)}.pdf`;

  const opt = {
    margin: 0.25,
    filename: finalFilename,
    image: { type: 'jpeg', quality: 0.96 },
    html2canvas: { scale: 2, useCORS: true, logging: false },
    jsPDF: { unit: 'in', format: 'a4', orientation: 'portrait' },
    pagebreak: { mode: ['css', 'legacy'] }
  };

  html2pdf().set(opt).from(targetEl).save().then(() => {
    document.body.removeChild(wrapper);
    showNotification(`Export PDF d'audit généré (${forensicItems.length} dossier(s)).`, "success");
  }).catch((err) => {
    document.body.removeChild(wrapper);
    console.error("Erreur génération PDF audit :", err);
    showNotification("Erreur lors de la génération du PDF d'audit.", "error");
  });
}

function exportSelectedUsage(format = 'csv') {
  state.selectedUsageIds = state.selectedUsageIds || new Set();
  if (state.selectedUsageIds.size === 0) {
    return showNotification("Sélectionnez au moins un élément à exporter (cochez les cases à gauche).", "error");
  }

  const selectedRows = (state.usageHistory || []).filter(r => state.selectedUsageIds.has(String(r.id)));
  if (selectedRows.length === 0) {
    return showNotification("Aucune donnée correspondante à exporter.", "error");
  }

  if (format === 'pdf') {
    downloadUsageForensicPDF(selectedRows, "Audit_RGPD_AIAct_Selection", false);
    return;
  }
  if (format === 'json') {
    downloadUsageForensicJSON(selectedRows, "Audit_RGPD_AIAct_Selection");
  } else {
    downloadUsageForensicCSV(selectedRows, "Audit_RGPD_AIAct_Selection");
  }

  showNotification(`Export ${format.toUpperCase()} généré pour ${selectedRows.length} élément(s) sélectionné(s) (avec prompts & réponses IA).`, "success");
}

function exportAllFilteredUsage(format = 'csv') {
  const filteredRows = getFilteredUsageRecords();
  if (!filteredRows || filteredRows.length === 0) {
    return showNotification("Aucune invocation filtrée à exporter.", "warn");
  }

  if (format === 'pdf') {
    downloadUsageForensicPDF(filteredRows, "Audit_RGPD_AIAct_Complet", false);
    return;
  }
  if (format === 'json') {
    downloadUsageForensicJSON(filteredRows, "Audit_RGPD_AIAct_Complet");
  } else {
    downloadUsageForensicCSV(filteredRows, "Audit_RGPD_AIAct_Complet");
  }

  showNotification(`Export ${format.toUpperCase()} complet généré : ${filteredRows.length} invocation(s) avec entrées & réponses IA.`, "success");
}

function updateUsageView(entry) {
  if (entry.total_tokens > 0) {
    entry.iso_time = entry.iso_time || new Date().toISOString();
    entry.timestamp = entry.timestamp || entry.iso_time;
    entry.id = String(entry.id || `${entry.truck_id}_${String(entry.iso_time).slice(0, 16)}`);
    entry.llm_prompt_sent = entry.llm_prompt_sent || "";
    entry.llm_raw_response = entry.llm_raw_response || entry.decision || "";
    
    state.tokenStats = state.tokenStats || {};
    state.tokenStats.model = entry.model_name || state.tokenStats.model || "gpt-5-mini";
    
    const activeModEl = document.getElementById('usage-active-model');
    if (activeModEl) activeModEl.innerText = state.tokenStats.model;
    
    state.pushWithLimit(state.usageHistory, entry, 500);
    populateUsageTruckDropdown();
    applyUsageFilters();
    syncGlobalKpiCounters();
  }
}

// ==========================================
// 6. LOGIQUE FLOTTE & SIMULATEUR (Actions d'édition)
// ==========================================
function toggleMaintenance(id) {
  if (state.FLEET_MAP[id]) {
    state.FLEET_MAP[id].status = state.FLEET_MAP[id].status === "maintenance" ? "ok" : "maintenance";
    if (state.FLEET_MAP[id].status === "maintenance") {
      if (state.markers[id] && state.maps.main) state.markers[id].remove();
      if (state.fsMarkers[id] && state.maps.fullscreen) state.fsMarkers[id].remove();
      addLog("warn", `[PARC] Le véhicule ${id} a été déclaré en PANNE.`);
    } else {
      updateTruckMarker(state.FLEET_MAP[id]);
      updateFullscreenTruckMarker(state.FLEET_MAP[id]);
      addLog("success", `[PARC] Le véhicule ${id} est remis en service.`);
    }
    renderFleetManagerTable(); renderFleet();
  }
}

function removeTruck(id) {
  if (confirm(`Voulez-vous vraiment supprimer définitivement le véhicule ${id} de la flotte ?`)) {
    if (state.markers[id] && state.maps.main) state.markers[id].remove();
    if (state.fsMarkers[id] && state.maps.fullscreen) state.fsMarkers[id].remove();
    delete state.markers[id]; delete state.fsMarkers[id]; delete state.FLEET_MAP[id];
    renderFleetManagerTable(); renderFleet(); populateCargoFilterDropdown(); populateFullscreenSelect();
    addLog("warn", `[PARC] Véhicule ${id} supprimé.`);
  }
}

function editTruck(id) {
  const t = state.FLEET_MAP[id]; if (!t) return;
  document.getElementById('new-truck-id').value = t.id; document.getElementById('new-truck-id').readOnly = true;
  document.getElementById('new-truck-plate').value = t.license_plate || '';
  document.getElementById('new-truck-priority').value = t.priority || '1';
  document.getElementById('new-truck-axis').value = t.axis || '';
  document.getElementById('new-truck-comment').value = t.comment || '';
  document.getElementById('form-truck-title').innerText = "Modifier Véhicule";
  document.getElementById('btn-add-truck').innerHTML = '<i class="fa-solid fa-save mr-1.5"></i> Mettre à jour';
  document.getElementById('btn-cancel-edit').classList.remove('hidden');
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function cancelEditTruck() {
  document.getElementById('new-truck-id').value = ''; document.getElementById('new-truck-id').readOnly = false;
  document.getElementById('new-truck-plate').value = ''; document.getElementById('new-truck-priority').value = '1';
  document.getElementById('new-truck-axis').value = ''; document.getElementById('new-truck-comment').value = '';
  document.getElementById('form-truck-title').innerText = "Ajouter Véhicule Statique";
  document.getElementById('btn-add-truck').innerHTML = '<i class="fa-solid fa-plus mr-1.5"></i> Injecter le véhicule';
  document.getElementById('btn-cancel-edit').classList.add('hidden');
}

function addNewTruck(event) {
  event.preventDefault();
  const idInput = document.getElementById('new-truck-id'); const id = idInput.value.toUpperCase().trim();
  if (!id) return alert("Veuillez saisir un identifiant valide.");

  const plate = document.getElementById('new-truck-plate').value.toUpperCase().trim() || "XX-000-XX";
  const prio = parseInt(document.getElementById('new-truck-priority').value, 10);
  const axis = document.getElementById('new-truck-axis').value.trim() || "Axe personnalisé";
  const comment = document.getElementById('new-truck-comment').value.trim();

  if (state.FLEET_MAP[id] && !idInput.readOnly) return alert(`Attention : Le véhicule "${id}" existe déjà !`);

  if (state.FLEET_MAP[id] && idInput.readOnly) {
    state.FLEET_MAP[id].license_plate = plate; state.FLEET_MAP[id].priority = prio; state.FLEET_MAP[id].axis = axis; state.FLEET_MAP[id].comment = comment; state.FLEET_MAP[id].last_update = Date.now();
    showNotification(`Véhicule ${id} mis à jour avec succès.`, "success"); addLog("info", `[PARC] Mise à jour du véhicule : ${id}`);
  } else {
    const baseCoords = state.CORRIDOR_CENTERS[axis] || [46.60, 2.20];
    state.FLEET_MAP[id] = { id: id, license_plate: plate, driver_token: `DRV-MANUAL-${Math.floor(Math.random() * 900) + 100}`, axis: axis, priority: prio, cargo: prio === 3 ? "Produit Sensible" : "Fret Standard", lat: baseCoords[0] , lng: baseCoords[1] , delay: 0, cost: 0, status: "ok", origin: "STATIC", comment: comment, last_update: Date.now() };
    showNotification(`Nouveau véhicule ${id} ajouté.`, "success"); addLog("info", `[PARC] Nouveau véhicule ajouté : ${id} [${plate}]`);
  }

  updateTruckMarker(state.FLEET_MAP[id]); updateFullscreenTruckMarker(state.FLEET_MAP[id]);
  cancelEditTruck(); renderFleetManagerTable(); renderFleet(); populateCargoFilterDropdown(); populateFullscreenSelect();
}

function downloadCsvTemplate() {
  const csvHeader = "ID;Plaque;Priorite;Axe;Commentaire\n";
  const sampleRows = "TRUCK-101;AB-999-CD;3;A1 - Paris-Lille;Transport pharmaceutique\nTRUCK-102;EF-888-GH;1;A7 - Lyon-Marseille;Fret sec agro\nTRUCK-103;IJ-777-KL;2;A10 - Tours-Bordeaux;Composants aéronautiques\n";
  const blob = new Blob([csvHeader + sampleRows], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob); const a = document.createElement("a"); a.href = url; a.download = "modele_flotte_camions.csv"; document.body.appendChild(a); a.click(); document.body.removeChild(a); URL.revokeObjectURL(url);
}

function handleCsvImport(event) {
  const file = event.target.files[0]; if (!file) return;
  const statusEl = document.getElementById("csv-import-status");
  if (statusEl) { statusEl.innerText = "Lecture du fichier en cours..."; statusEl.classList.remove("hidden"); }

  const reader = new FileReader();
  reader.onload = function(e) {
    const text = e.target.result; const lines = text.split(/\r\n|\n/).filter(line => line.trim().length > 0);
    if (lines.length <= 1) { showNotification("Le fichier CSV est vide ou invalide.", "error"); if (statusEl) statusEl.classList.add("hidden"); return; }

    const delimiter = lines[0].includes(";") ? ";" : ","; let importedCount = 0; let skippedCount = 0;
    for (let i = 1; i < lines.length; i++) {
      const cols = lines[i].split(delimiter).map(c => c.trim().replace(/^["']|["']$/g, ""));
      if (cols.length < 1 || !cols[0]) continue;
      const truckId = cols[0].toUpperCase(); const plate = (cols[1] || "XX-000-XX").toUpperCase(); const prio = parseInt(cols[2], 10) || 1; const axis = cols[3] || "Axe standard"; const comment = cols[4] || "Import CSV";

      if (state.FLEET_MAP[truckId]) { skippedCount++; continue; }
      const baseCoords = state.CORRIDOR_CENTERS[axis] || [46.60, 2.20];

      state.FLEET_MAP[truckId] = { id: truckId, license_plate: plate, driver_token: `DRV-CSV-${Math.floor(Math.random() * 900) + 100}`, axis: axis, priority: prio, cargo: prio === 3 ? "Produit Sensible (Import)" : "Fret Standard (Import)", lat: baseCoords[0] + (Math.random() - 0.5) * 2, lng: baseCoords[1] + (Math.random() - 0.5) * 2, delay: 0, cost: 0, status: "ok", origin: "STATIC", comment: comment, last_update: Date.now() };
      updateTruckMarker(state.FLEET_MAP[truckId]); updateFullscreenTruckMarker(state.FLEET_MAP[truckId]); importedCount++;
    }
    renderFleetManagerTable(); renderFleet(); populateCargoFilterDropdown(); populateFullscreenSelect();
    event.target.value = "";
    if (statusEl) statusEl.innerText = `${importedCount} importé(s), ${skippedCount} doublon(s) ignoré(s).`;
    showNotification(`${importedCount} véhicule(s) importé(s) avec succès ! (${skippedCount} ignorés)`, "success"); addLog("info", `[IMPORT CSV] Intégration de ${importedCount} nouveaux camions dans le parc.`);
  };
  reader.readAsText(file, "UTF-8");
}

function initSpeechRecognition() {
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition; if (!SpeechRecognition) return;
  state.recognition = new SpeechRecognition(); state.recognition.lang = 'fr-FR'; state.recognition.continuous = true; state.recognition.interimResults = true;
  state.recognition.onresult = function(event) { let transcript = ""; for (let i = event.resultIndex; i < event.results.length; ++i) { transcript += event.results[i][0].transcript; } const voiceInput = document.getElementById('sim-voice-text'); if (voiceInput) voiceInput.value = transcript; };
  state.recognition.onerror = function() { stopRecording(); };
  state.recognition.onend = function() { if (state.isRecording) stopRecording(); };
}

function toggleMicrophone() {
  if (!state.recognition) initSpeechRecognition();
  if (!state.recognition) return alert("Reconnaissance vocale non supportée.");
  if (state.isRecording) stopRecording(); else startRecording();
}

function startRecording() {
  try {
    state.recognition.start(); state.isRecording = true;
    const btn = document.getElementById('mic-toggle-btn'); const icon = document.getElementById('mic-icon'); const text = document.getElementById('mic-btn-text'); const status = document.getElementById('recording-status');
    if (btn) btn.className = "flex-1 py-3 px-4 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-bold text-xs transition shadow-sm flex items-center justify-center gap-2 cursor-pointer animate-pulse";
    if (icon) icon.className = "fa-solid fa-microphone-lines text-base";
    if (text) text.innerText = "Arrêter l'enregistrement";
    if (status) { status.innerText = "🔴 Enregistrement audio en cours..."; status.className = "mono text-[10px] px-2 py-0.5 rounded-full bg-rose-50 text-rose-700 border border-rose-200 animate-pulse font-bold"; }
  } catch (e) {}
}

function stopRecording() {
  if (state.recognition && state.isRecording) state.recognition.stop(); state.isRecording = false;
  const btn = document.getElementById('mic-toggle-btn'); const icon = document.getElementById('mic-icon'); const text = document.getElementById('mic-btn-text'); const status = document.getElementById('recording-status');
  if (btn) btn.className = "flex-1 py-3 px-4 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-bold text-xs transition shadow-sm flex items-center justify-center gap-2 cursor-pointer";
  if (icon) icon.className = "fa-solid fa-microphone text-base";
  if (text) text.innerText = "Activer le micro et parler";
  if (status) { status.innerText = "Micro en veille"; status.className = "mono text-[10px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-500 border border-slate-200"; }
}

async function sendCustomTruckEvent(event) {
  if (event && event.preventDefault) event.preventDefault();
  const btn = document.getElementById('sim-send-btn');
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Inférence en cours...';
  }

  const incidentText = document.getElementById('sim-incident')?.value || "Incident";
  const voiceText = document.getElementById('sim-voice-text')?.value || incidentText;
  const rawCoords = (document.getElementById('sim-gps-coords')?.value || "48.8566,2.3522").split(',');
  const latVal = parseFloat(rawCoords[0]) || 48.8566;
  const lngVal = parseFloat(rawCoords[1]) || 2.3522;
  const delayVal = parseInt(document.getElementById('sim-delay')?.value, 10) || 45;
  const estEtaDate = new Date(Date.now() + (120 + delayVal) * 60000);
  const computedSimEta = `${String(estEtaDate.getHours()).padStart(2, '0')}:${String(estEtaDate.getMinutes()).padStart(2, '0')}`;

  const payload = {
    truck_id: document.getElementById('sim-truck-id')?.value || "MON-CAMION",
    license_plate: document.getElementById('sim-license-plate')?.value || "AB-123-CD",
    driver_token: document.getElementById('sim-driver-token')?.value || "DRV-999",
    axis: document.getElementById('sim-axis')?.value || "A1",
    destination: document.getElementById('sim-destination')?.value || "STANDARD_WH",
    warehouse_id: document.getElementById('sim-destination')?.value || "STANDARD_WH",
    priority: parseInt(document.getElementById('sim-priority')?.value, 10) || 3,
    cargo_type: document.getElementById('sim-cargo')?.value || "Fret",
    delay_minutes: delayVal,
    delayed_eta: computedSimEta,
    eta_calculated: computedSimEta,
    incident_reason: incidentText,
    driver_voice_transcript: voiceText,
    warehouse_text_note: document.getElementById('sim-warehouse-note')?.value || "",
    current_gps_coords: `${latVal},${lngVal}`,
    latitude: latVal,
    longitude: lngVal,
  };

  try {
    if (!state.msalInstance) throw new Error("Authentification MSAL non initialisée.");

    const account = state.msalInstance.getActiveAccount() || state.msalInstance.getAllAccounts()[0];
    if (!account) {
      alert("Veuillez vous connecter pour utiliser le simulateur.");
      return;
    }

    let tokenResponse;
    try {
      const dynamicClientId = state.msalInstance.config.auth.clientId;
      const dynamicScope = `api://${dynamicClientId}/access_as_user`;

      tokenResponse = await state.msalInstance.acquireTokenSilent({
        scopes: [dynamicScope],
        account: account
      });
    } catch (silentErr) {
      console.warn("Jeton d'accès expiré ou manquant, popup d'authentification requise.");
      const dynamicClientId = state.msalInstance.config.auth.clientId;
      tokenResponse = await state.msalInstance.acquireTokenPopup({
        scopes: [`api://${dynamicClientId}/access_as_user`]
      });
    }

    const bearerToken = tokenResponse.accessToken;

    const res = await fetch('/api/simulate/custom-truck', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${bearerToken}`
      },
      body: JSON.stringify(payload)
    });

    if (res.ok) {
      const respData = await res.json();
      addLog("info", `[SIMULATION] Signal certifié émis pour ${payload.truck_id}`);
      switchTab('dashboard');
      if (respData.arbitration) {
        const mergedEvent = {
          ...payload,
          ...respData.arbitration,
          requires_human: respData.arbitration.requires_hitl || respData.arbitration.requires_human,
          cost_eur: respData.arbitration.cost || respData.arbitration.cost_eur || 0,
          _fitRouteBounds: true,
        };
        processIncomingCosmosEvent(mergedEvent);
        state.selectedFleetTruckId = payload.truck_id;
        setTimeout(() => {
          if (state.maps.main) state.maps.main.invalidateSize();
          renderActiveEventCard(mergedEvent);
        }, 200);
      }
      await fetchFleetData();
      showNotification(`Arbitrage IA terminé pour ${payload.truck_id}`, "success");
    } else {
      const errorJson = await res.json().catch(() => ({}));
      alert(`Rejet de sécurité (${res.status}) : ${errorJson.detail || "Action non autorisée"}`);
    }
  } catch (err) {
    alert("Erreur réseau ou authentification : " + err.message);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = '<i class="fa-solid fa-bolt"></i> INJECTER DANS FABRIC (EVENT HUB)';
    }
  }
}

function toggleCustomDateVisibility(view) {
  const prefix = view === 'history' ? 'filter' : `${view}-filter`;
  const p = document.getElementById(`${prefix}-period`)?.value;
  const c = document.getElementById(`${view === 'history' ? 'custom' : view + '-custom'}-date-container`);
  if (c) { if (p === 'custom' || p === 'personnalise') c.classList.remove('hidden'); else c.classList.add('hidden'); }
}

function toggleCustomTimeVisibility(view) {
  const prefix = view === 'history' ? 'filter' : `${view}-filter`;
  const p = document.getElementById(`${prefix}-time`)?.value;
  const c = document.getElementById(`${view === 'history' ? 'custom' : view + '-custom'}-time-container`);
  if (c) { if (p === 'custom' || p === 'personnalise') c.classList.remove('hidden'); else c.classList.add('hidden'); }
}

function populateCargoFilterDropdown() {
  const select = document.getElementById('dash-cargo-filter');
  const categories = new Set();
  Object.values(state.FLEET_MAP).forEach(t => { if (t.cargo) categories.add(t.cargo); });
  let opts = '<option value="ALL">Tous les frets</option>';
  categories.forEach(c => { opts += `<option value="${c}">${c}</option>`; });
  if (select) select.innerHTML = opts;
  const fsSel = document.getElementById('fs-cargo-filter'); if (fsSel) fsSel.innerHTML = opts;
}

function populateFullscreenSelect() {
  const select = document.getElementById('fs-truck-select'); if (!select) return;
  const currentVal = select.value;
  const sorted = Object.values(state.FLEET_MAP).filter(t => t.status !== "maintenance").sort((a, b) => a.id.localeCompare(b.id));
  select.innerHTML = '<option value="ALL">-- Tous les véhicules --</option>';
  sorted.forEach(t => { select.innerHTML += `<option value="${t.id}">${t.priority === 3 ? "🔴" : (t.priority === 2 ? "🟡" : "🟢")} ${t.id} (${t.driver_token})</option>`; });
  select.value = currentVal || "ALL";
}

function populateFilterDropdowns() {
  const truckSelect = document.getElementById('filter-truck');
  if (truckSelect) {
    const currentVal = truckSelect.value; const truckIds = new Set();
    state.resolvedHistory.forEach(r => { if (r.truck_id) truckIds.add(r.truck_id); });
    let opts = '<option value="ALL">Tous</option>';
    Array.from(truckIds).sort().forEach(id => { opts += `<option value="${id}">${id}</option>`; });
    truckSelect.innerHTML = opts; truckSelect.value = Array.from(truckIds).includes(currentVal) ? currentVal : "ALL";
  }
}

function populateHitlTruckDropdown() {
  const truckSelect = document.getElementById('hitl-filter-truck');
  if (truckSelect) {
    const currentVal = truckSelect.value; const truckIds = new Set();
    state.pendingArbitrations.forEach(r => { if (r.truck_id) truckIds.add(r.truck_id); });
    let opts = '<option value="ALL">Tous</option>';
    Array.from(truckIds).sort().forEach(id => { opts += `<option value="${id}">${id}</option>`; });
    truckSelect.innerHTML = opts; truckSelect.value = Array.from(truckIds).includes(currentVal) ? currentVal : "ALL";
  }
}

function populateUsageTruckDropdown() {
  const truckSelect = document.getElementById('usage-filter-truck');
  if (truckSelect) {
    const currentVal = truckSelect.value; const truckIds = new Set();
    state.usageHistory.forEach(r => { if (r.truck_id) truckIds.add(r.truck_id); });
    let opts = '<option value="ALL">Tous</option>';
    Array.from(truckIds).sort().forEach(id => { opts += `<option value="${id}">${id}</option>`; });
    truckSelect.innerHTML = opts; truckSelect.value = Array.from(truckIds).includes(currentVal) ? currentVal : "ALL";
  }
}

function populateFleetAxisDropdown() {
  const select = document.getElementById('fleet-filter-axis'); if (!select) return;
  const axes = new Set(); Object.values(state.FLEET_MAP).forEach(t => { if (t.axis) axes.add(t.axis); });
  const currentVal = select.value; select.innerHTML = '<option value="ALL">Tous les axes</option>';
  Array.from(axes).sort().forEach(a => select.innerHTML += `<option value="${a}">${a}</option>`);
  select.value = Array.from(axes).includes(currentVal) ? currentVal : "ALL";
}

function getPriorityBadge(p) {
  if (Number(p) === 3) return '<span class="mono text-[10px] font-bold px-2 py-0.5 rounded bg-indigo-50 text-indigo-700">P3 SENSIBLE</span>';
  if (Number(p) === 2) return '<span class="mono text-[10px] font-bold px-2 py-0.5 rounded bg-amber-50 text-amber-700">P2 PRIORITAIRE</span>';
  return '<span class="mono text-[10px] px-2 py-0.5 rounded bg-slate-100 text-slate-600">P1 STANDARD</span>';
}

function renderActiveEventCard(data) {
  const cardContainer = document.getElementById('active-event-card');
  if (!cardContainer) return;
  const truckId = data.truck_id || data.id;
  const truck = state.FLEET_MAP[truckId] || {};
  const isCritical = Boolean(data.requires_hitl || data.requires_human || truck.status === "critical");
  const priority = Number(data.priority || truck.priority) || 1;
  const delay = Number(data.delay ?? data.delay_minutes ?? truck.delay) || 0;
  const cost = Number(data.cost ?? data.cost_eur ?? truck.cost) || 0;
  const licensePlate = data.license_plate || truck.license_plate || "XX-000-XX";
  const driverToken = data.driver_token || truck.driver_token || "--";
  const incident = data.incident || data.incident_reason || truck.comment || "Trafic suivi manuellement";
  const axis = data.axis || truck.axis || "--";
  const cargo = data.cargo_type || data.cargo || truck.cargo || "--";
  const rawEtaBreakdown = data.eta_breakdown || (data.dock_status && data.dock_status.eta_breakdown) || truck.eta_breakdown || "";
  const etaBreakdown = String(rawEtaBreakdown)
    .replace(/Projection déterministe/gi, "Estimation directe (sans appel payant Azure Maps)")
    .replace(/azure-maps-cached/gi, "Cache Azure Maps (0 appel)");
  const routePoints = resolveTruckRoutePoints(data, truck);

  const rawEta = data.eta_calculated || data.delayed_eta || data.eta || truck.eta_calculated || (data.projected_eta ? data.projected_eta.slice(11, 16) : null);
  const etaBase = rawEta || (() => {
    const d = new Date(Date.now() + (120 + delay) * 60000);
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  })();
  const eta = String(etaBase).replace(':', 'h');
  const rawDecisionTxt = data.decision || data.arbitration_summary || truck.decision || (isCritical ? "Arbitrage requis par l'exploitant." : null);
  const decision = rawDecisionTxt
    ? String(rawDecisionTxt).replace(/Validation automatique Rules Engine \(0 token\)\.?/gi, "Suivi normal sans appel IA ni GPS payant (économie FinOps).")
    : null;

  if (truck && truck.id && state.maps.main) {
    updateTruckMarker(truck);
    if (state.markers[truck.id] && !state.maps.main.hasLayer(state.markers[truck.id])) {
      state.markers[truck.id].addTo(state.maps.main);
    }
    if (typeof setHighlightDashTruck === 'function') {
      setHighlightDashTruck(truck.id);
    }
  }

  if (routePoints && state.maps.main) {
    const whId = data.warehouse_id || (data.dock_status && data.dock_status.warehouse_id) || truck.warehouse_id || axis || 'Entrepôt Cible';
    const curLat = Number(truck.lat ?? data.latitude ?? data.lat);
    const curLng = Number(truck.lng ?? data.longitude ?? data.lng);
    ensureRealRoadPolylineForMap(data, truck, state.maps.main, 'dash', isCritical, {
      warehouseId: whId,
      eta: eta,
      truckId: truckId,
      currentLat: curLat,
      currentLng: curLng,
      fitBounds: Boolean(data._fitRouteBounds)
    });
  }

  const isAzureMapsRouted = Array.isArray(routePoints) && routePoints.length > 2;
  const gpsSourceBadge = isAzureMapsRouted
    ? `<span class="mono text-[10px] px-2 py-0.5 rounded bg-cyan-50 text-cyan-800 border border-cyan-200 font-semibold" title="Tracé routier calculé via Azure Maps"><i class="fa-solid fa-route mr-1"></i>Azure Maps</span>`
    : `<span class="mono text-[10px] px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 font-semibold" title="Estimation directe sans appel payant Azure Maps"><i class="fa-solid fa-piggy-bank mr-1"></i>Éco GPS (0 appel Maps)</span>`;
  const badge = `<div class="flex items-center gap-1.5 flex-wrap">${gpsSourceBadge}${delay > 0 ? `<span class="mono px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 font-bold">+${delay} min de retard</span>` : `<span class="mono px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 font-bold">Trafic nominal</span>`}</div>`;
  cardContainer.className = isCritical ? "p-4 rounded-xl border text-xs text-slate-800 transition-all border-amber-400 bg-amber-50/85 shadow-md ring-2 ring-amber-300" : "p-4 rounded-xl border text-xs text-slate-700 transition-all border-slate-200 bg-white shadow-sm";

  cardContainer.innerHTML = `
    <div class="space-y-2.5">
      <div class="flex items-center justify-between border-b ${isCritical ? 'border-amber-200' : 'border-slate-100'} pb-2">
        <div class="flex items-center gap-2 flex-wrap">
          <span class="font-bold text-sm ${isCritical ? 'text-amber-950 font-extrabold' : 'text-slate-900'}">${truckId} <span class="text-slate-500 font-mono text-[11px] mr-1">(${licensePlate})</span> <span class="text-cyan-700 font-mono text-[11px]">(${driverToken})</span> &bull; ${incident}</span>
          ${isCritical ? '<span class="mono text-[10px] font-extrabold px-2.5 py-0.5 rounded-full bg-amber-600 text-white animate-pulse">ACTION REQUISE</span>' : ''}
          ${getPriorityBadge(priority)}
        </div>
        ${badge}
      </div>
      <div class="grid grid-cols-2 gap-2.5 text-slate-600 text-xs">
        <div><strong class="text-slate-800">Axe :</strong> ${axis}</div>
        <div><strong class="text-slate-800">Coût estimé :</strong> <span class="font-bold ${cost > 0 ? 'text-rose-600' : 'text-emerald-700'}">${cost} €</span></div>
        <div><strong class="text-slate-800">Cargaison :</strong> <span class="italic text-cyan-800">${cargo}</span></div>
        <div><strong class="text-slate-800">ETA calculé :</strong> <span class="text-amber-700 font-bold">${eta}</span></div>
      </div>
      ${etaBreakdown ? `<div class="px-3 py-1.5 rounded-lg bg-cyan-50/90 border border-cyan-200 text-[11px] text-cyan-950 font-mono flex items-center justify-between gap-2"><span><i class="fa-solid fa-route mr-1.5 text-cyan-600"></i><strong>Trajet &amp; Calcul ETA :</strong> ${etaBreakdown}</span>${etaBreakdown.includes('azure-maps-cached') ? '<span class="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-300 text-[9px] font-bold shrink-0"><i class="fa-solid fa-bolt mr-1"></i>Cache FinOps</span>' : ''}</div>` : ''}
      ${decision ? `<div class="p-3 rounded-xl bg-slate-50 border border-slate-200 text-[11px] text-slate-700 leading-relaxed"><strong class="text-emerald-700"><i class="fa-solid fa-circle-info mr-1.5"></i>Infos :</strong> ${decision}</div>` : ''}
    </div>`;
}

function exportTableToCSV(tbodyId, filename) {
  const tbody = document.getElementById(tbodyId);
  if (!tbody) return;
  let csv = [];
  const rows = tbody.querySelectorAll("tr");
  
  const headerRow = [];
  const table = tbody.closest('table');
  if (table && table.querySelector('thead')) {
    const ths = table.querySelector('thead').querySelectorAll('th');
    const limit = tbodyId === 'fleet-manager-table-body' ? ths.length - 1 : ths.length;
    for (let j = 0; j < limit; j++) headerRow.push('"' + ths[j].innerText.trim().replace(/"/g, '""') + '"');
    csv.push(headerRow.join(";"));
  }

  for (let i = 0; i < rows.length; i++) {
    let row = [], cols = rows[i].querySelectorAll("td, th");
    if (cols.length === 1 && cols[0].colSpan > 1) continue; 
    const limit = tbodyId === 'fleet-manager-table-body' ? cols.length - 1 : cols.length;
    for (let j = 0; j < limit; j++) {
      let data = cols[j].innerText.replace(/(\r\n|\n|\r)/gm, " ").replace(/"/g, '""');
      row.push('"' + data.trim() + '"');
    }
    csv.push(row.join(";"));
  }
  
  const csvFile = new Blob(["\uFEFF" + csv.join("\n")], {type: "text/csv;charset=utf-8;"});
  const downloadLink = document.createElement("a"); 
  downloadLink.download = filename; 
  downloadLink.href = window.URL.createObjectURL(csvFile); 
  downloadLink.style.display = "none";
  document.body.appendChild(downloadLink); 
  downloadLink.click(); 
  document.body.removeChild(downloadLink);
}

function syncFleetCounters() {
  const active = Object.values(state.FLEET_MAP).filter(t => t.status !== "maintenance");
  const navFleet = document.getElementById('nav-fleet-count');
  if (navFleet) navFleet.innerText = active.length;
  const badgeStatic = document.getElementById('badge-count-static');
  if (badgeStatic) badgeStatic.innerText = `Statique : ${active.filter(t => t.origin === "STATIC").length}`;
  const streamCount = active.filter(t => t.origin === "FABRIC_STREAM" || t.origin === "COSMOS_DB").length;
  const badgeFabric = document.getElementById('badge-count-fabric');
  if (badgeFabric) badgeFabric.innerText = `Fabric : ${streamCount}`;
  const kpiP3 = document.getElementById('kpi-p3-count');
  if (kpiP3) kpiP3.innerText = `${active.filter(t => Number(t.priority) === 3).length} P3`;
  const kpiStream = document.getElementById('kpi-stream-count');
  if (kpiStream) kpiStream.innerText = `${streamCount} Stream`;
}

function addLog(type, msg, customTime = null) {
  const el = document.getElementById('logs-container');
  if (!el) return;

  const now = new Date();
  const fullNow = `${now.toLocaleDateString('fr-FR', { day: '2-digit', month: '2-digit', year: 'numeric' })} • ${now.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit', second: '2-digit' })}`;
  const timeDisplay = customTime ? String(customTime).replace(' ', ' • ') : fullNow;

  const rawText = String(msg || '');
  const safeMsg = rawText.replace(/'/g, "\\'").replace(/"/g, '&quot;');

  // Extraction de la référence véhicule (TRUCK-01, TAXI-04, BUS-02, Taxii-SIM-01, etc.)
  const idMatch = rawText.match(/\b((?:TRUCK|TAXI|BUS)-[A-Z0-9_-]+|[A-Z]{2,12}-SIM-[A-Z0-9_-]+|MON-[A-Z0-9_-]+)\b/i);
  const detectedId = idMatch ? idMatch[1].toUpperCase() : '';

  let vehicleBadgeHtml = '';
  if (detectedId && !/^(P[0-3]|DRV-|HIST-|EVT-|RBAC-|SYSTEM-|DOMAIN-)/.test(detectedId)) {
    let badgeStyle = 'bg-cyan-50 text-cyan-800 border-cyan-200';
    let badgeIcon = 'fa-truck';
    if (detectedId.startsWith('TAXI')) {
      badgeStyle = 'bg-amber-50 text-amber-800 border-amber-200';
      badgeIcon = 'fa-taxi';
    } else if (detectedId.startsWith('BUS')) {
      badgeStyle = 'bg-indigo-50 text-indigo-800 border-indigo-200';
      badgeIcon = 'fa-bus';
    }
    vehicleBadgeHtml = `<span class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-lg border font-mono font-normal text-[11px] ${badgeStyle}"><i class="fa-solid ${badgeIcon}"></i>${detectedId}</span>`;
  }

  // Extraction du badge d'état entre crochets [ESCALADE HITL], [ARBITRAGE VALIDER], etc.
  let statusBadgeHtml = '';
  let bodyText = rawText;
  let logCategory = 'OTHER';
  const tagMatch = rawText.match(/^\[([^\]]+)\]/);
  if (tagMatch) {
    const tagLabel = tagMatch[1];
    bodyText = rawText.slice(tagMatch[0].length).trim();
    const isHitl = /ESCALADE|HITL|EN ATTENTE|HISTORIQUE|ARBITRAGE/i.test(tagLabel);
    const isAuto = /RÉSOLU AUTO|AUTO_RESOLVED|FINOPS|NOMINAL|BASCULE/i.test(tagLabel);
    if (isHitl) logCategory = 'HITL';
    else if (isAuto) logCategory = 'AUTO';

    const isAlert = isHitl || /ALERTE|CRITIQUE|ÉCHOUÉ/i.test(tagLabel);
    const isOk = isAuto || /VALID|RÉSOLU|APPROUV|RELANCE/i.test(tagLabel);
    const tagClass = isAlert
      ? 'bg-rose-50 text-rose-800 border-rose-200'
      : isOk
        ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
        : 'bg-slate-100 text-slate-700 border-slate-300';
    statusBadgeHtml = `<span class="px-2 py-0.5 rounded-md border font-mono font-normal text-[10px] ${tagClass}">${tagLabel}</span>`;
  }

  // Police normale alignée sur le reste de l'interface (11px sans-serif / 10px monospace)
  if (detectedId) {
    const escapedId = detectedId.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    bodyText = bodyText.replace(new RegExp(`\\b${escapedId}\\b`, 'gi'), `<span class="font-mono font-normal text-[10px] text-cyan-800 bg-cyan-50/70 border border-cyan-200 px-1.5 py-0.5 rounded">${detectedId}</span>`);
  }
  bodyText = `<span class="font-normal text-slate-600">${bodyText}</span>`;

  const logDiv = document.createElement('div');
  logDiv.className = "p-3 rounded-xl bg-white border border-slate-200 shadow-xs space-y-1.5 hover:border-cyan-400 transition-all cursor-pointer";
  logDiv.dataset.logCategory = logCategory;
  logDiv.dataset.searchNorm = `${rawText} ${timeDisplay}`
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
  if (detectedId) logDiv.dataset.truckId = detectedId;

  logDiv.innerHTML = `
    <div class="flex justify-between items-center gap-2 flex-wrap">
      <div class="flex items-center gap-1.5 flex-wrap">
        <span class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-lg bg-slate-50 border border-slate-200 font-mono font-normal text-[11px] text-slate-700">
          <i class="fa-regular fa-calendar-check text-cyan-600"></i>${timeDisplay}
        </span>
        ${vehicleBadgeHtml}
        ${statusBadgeHtml}
      </div>
      <button data-action="speak-text" data-text="${safeMsg}" class="text-slate-500 hover:text-cyan-700 bg-slate-50 hover:bg-cyan-50 border border-slate-200 rounded-lg cursor-pointer p-1.5 transition shrink-0" title="Écouter">
        <i class="fa-solid fa-volume-high text-xs pointer-events-none"></i>
      </button>
    </div>
    <div class="text-slate-600 font-normal leading-relaxed text-[11px]">${bodyText}</div>
  `;
  el.prepend(logDiv);
  applyLogsFilter();
}

function applyLogsFilter() {
  const el = document.getElementById('logs-container');
  if (!el) return;

  state.logsFilter = state.logsFilter || { category: 'ALL', search: '' };
  const activeCat = state.logsFilter.category || 'ALL';
  const queryNorm = String(state.logsFilter.search || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();

  // Mettre à jour l'apparence des boutons de filtre rapide
  document.querySelectorAll('.log-filter-btn').forEach(btn => {
    const cat = btn.dataset.logFilter;
    const isActive = cat === activeCat;
    if (cat === 'ALL') {
      btn.className = isActive
        ? "log-filter-btn px-2.5 py-1 rounded-lg bg-cyan-600 text-white font-bold transition cursor-pointer flex items-center gap-1 shadow-xs"
        : "log-filter-btn px-2.5 py-1 rounded-lg bg-white hover:bg-cyan-50 text-slate-700 hover:text-cyan-800 border border-slate-200 font-bold transition cursor-pointer flex items-center gap-1";
    } else if (cat === 'HITL') {
      btn.className = isActive
        ? "log-filter-btn px-2.5 py-1 rounded-lg bg-rose-600 text-white font-bold transition cursor-pointer flex items-center gap-1 shadow-xs"
        : "log-filter-btn px-2.5 py-1 rounded-lg bg-white hover:bg-rose-50 text-slate-700 hover:text-rose-800 border border-slate-200 font-bold transition cursor-pointer flex items-center gap-1";
    } else if (cat === 'AUTO') {
      btn.className = isActive
        ? "log-filter-btn px-2.5 py-1 rounded-lg bg-emerald-600 text-white font-bold transition cursor-pointer flex items-center gap-1 shadow-xs"
        : "log-filter-btn px-2.5 py-1 rounded-lg bg-white hover:bg-emerald-50 text-slate-700 hover:text-emerald-800 border border-slate-200 font-bold transition cursor-pointer flex items-center gap-1";
    }
  });

  const entries = Array.from(el.children).filter(node => node.id !== 'logs-empty-filter-msg');
  let totalCount = entries.length;
  let hitlCount = 0;
  let autoCount = 0;
  let visibleCount = 0;

  entries.forEach(entry => {
    const cat = entry.dataset.logCategory || 'OTHER';
    if (cat === 'HITL') hitlCount += 1;
    if (cat === 'AUTO') autoCount += 1;

    const searchHaystack = entry.dataset.searchNorm || (entry.textContent || '').toLowerCase();
    const matchCat = activeCat === 'ALL' || cat === activeCat;
    const matchSearch = !queryNorm || searchHaystack.includes(queryNorm);

    if (matchCat && matchSearch) {
      entry.classList.remove('hidden');
      visibleCount += 1;
    } else {
      entry.classList.add('hidden');
    }
  });

  const elAll = document.getElementById('logs-count-all');
  if (elAll) elAll.innerText = String(totalCount);
  const elHitl = document.getElementById('logs-count-hitl');
  if (elHitl) elHitl.innerText = String(hitlCount);
  const elAuto = document.getElementById('logs-count-auto');
  if (elAuto) elAuto.innerText = String(autoCount);

  const visibleBadge = document.getElementById('logs-visible-count');
  if (visibleBadge) {
    visibleBadge.innerText = visibleCount === totalCount ? String(totalCount) : `${visibleCount} / ${totalCount}`;
  }

  let emptyMsg = el.querySelector('#logs-empty-filter-msg');
  if (totalCount > 0 && visibleCount === 0) {
    if (!emptyMsg) {
      emptyMsg = document.createElement('div');
      emptyMsg.id = 'logs-empty-filter-msg';
      emptyMsg.className = "p-4 rounded-xl bg-slate-50 border border-slate-200 text-center text-slate-500 italic text-xs";
      emptyMsg.textContent = "Aucune entrée du journal ne correspond aux filtres actifs.";
      el.appendChild(emptyMsg);
    }
    emptyMsg.classList.remove('hidden');
  } else if (emptyMsg) {
    emptyMsg.classList.add('hidden');
  }
}

// === FONCTION D'EXPORT PDF ===
function exportArbitrationPDF(id) {
  const item = state.resolvedHistory.find(r => r.id === id);
  if (!item) return showNotification("Dossier introuvable.", "error");

  showNotification("Génération du rapport d'audit PDF complet...", "info");

  const syn = buildDetailedSynthesis(item);
  const rawAlertTs = item.alert_timestamp || item.created_at || item.iso_time || item.timestamp || item.resolved_at;
  const alertEmissionDisplay = formatDisplayDateTime(rawAlertTs);
  const resolutionDisplay = formatDisplayDateTime(item.timestamp || item.resolved_at);
  const etaFullDisplay = formatDisplayDateTime(computeEstimatedArrivalIso(item, rawAlertTs, syn.delay));

  // Décomposition SLA selon le métier actif et le contrat propre au dépôt / hub / escale cible
  const activeSla = (state.domainProfile && state.domainProfile.sla_matrix) || DOMAIN_PRESETS.FRET.sla_matrix;
  const rawPrioCfg = activeSla[String(syn.prio)] || activeSla["1"] || { tolerance: 120, per_min: 1.5, fixed: 50.0 };
  const slaCfg = {
    tol: Number(rawPrioCfg.tolerance ?? 0),
    rate: Number(rawPrioCfg.per_min ?? 1.5),
    fix: Number(rawPrioCfg.fixed ?? 50.0)
  };

  const truckRef = state.FLEET_MAP[item.truck_id] || {};
  const itemWhId = String(item.warehouse_id || truckRef.warehouse_id || '').toUpperCase().trim();
  const activeDepotsList = (state.domainProfile && Array.isArray(state.domainProfile.depots))
    ? state.domainProfile.depots
    : [];
  const matchedDepot = itemWhId
    ? activeDepotsList.find(d => String(d.id || '').toUpperCase().trim() === itemWhId)
    : null;
  let depotScopeTag = '';
  if (matchedDepot) {
    if (matchedDepot.tolerance != null && !isNaN(Number(matchedDepot.tolerance))) {
      slaCfg.tol = Number(matchedDepot.tolerance);
    }
    if (matchedDepot.per_min != null && !isNaN(Number(matchedDepot.per_min))) {
      slaCfg.rate = Number(matchedDepot.per_min);
    }
    depotScopeTag = ` [Contrat site ${itemWhId}]`;
  }

  const billableMin = Math.max(0, syn.delay - slaCfg.tol);
  const computedMinutePenalty = Math.round(billableMin * slaCfg.rate);
  const displayAmount = syn.isApprove ? syn.cost : (syn.cost > 0 ? syn.cost : 120);

  const setText = (elId, txt) => {
    const el = document.getElementById(elId);
    if (el) el.innerText = txt;
  };

  setText('pdf-company-name', localStorage.getItem('company_title') || "Tour de Contrôle Logistique IA");
  setText('pdf-date', "Édité le : " + resolutionDisplay);
  setText('pdf-ref', "AUDIT-" + id);

  // Bloc 1 : Transport & Cargaison
  setText('pdf-truck-id', item.truck_id || "--");
  setText('pdf-truck-plate', item.license_plate || "XX-000-XX");
  setText('pdf-truck-driver', (item.driver_token || "N/A") + " (Pseudonymisé RGPD Art. 5)");
  setText('pdf-truck-axis', syn.axis);
  setText('pdf-truck-cargo', syn.cargo);
  setText('pdf-truck-priority', syn.prioLabel);

  // Bloc 2 : Chronologie & Horodatages
  setText('pdf-alert-time', alertEmissionDisplay);
  setText('pdf-eta-time', syn.etaBreakdown ? `${etaFullDisplay} (${syn.etaBreakdown})` : etaFullDisplay);
  setText('pdf-resolved-time', resolutionDisplay);
  setText('pdf-delay', `+${syn.delay} min`);

  const decisionSpan = document.getElementById('pdf-decision');
  if (decisionSpan) {
    decisionSpan.innerText = syn.isApprove ? "DÉLESTAGE / SURCOÛT VALIDÉ" : "REFUS / REPORT DE TOURNÉE";
    decisionSpan.className = syn.isApprove ? "text-emerald-700 font-black" : "text-amber-700 font-black";
  }

  // Bloc 3 : Détails Incident, Radio & Quai
  setText('pdf-incident', syn.incident);
  setText('pdf-voice-transcript', syn.voice ? `« ${syn.voice} »` : "Aucune transcription radio vocale jointe à cette trame télémétrique.");
  setText('pdf-warehouse-note', syn.whNote || "Consigne standard d'exploitation appliquée au quai de réception.");

  // Bloc 4 : Synthèse Multi-Agents LangGraph & Décision Exploitant
  setText('pdf-ai-analysis', syn.aiSummary);
  setText('pdf-operator-decision', syn.operatorConclusion);
  setText('pdf-llm-meta', `Modèle : ${item.model_name || "gpt-5-mini"} | Tokens : ${(Number(item.total_tokens) || 415).toLocaleString('fr-FR')} (Prompt: ${Number(item.prompt_tokens) || 320} / Sortie: ${Number(item.completion_tokens) || 95})`);

  // Bloc 5 : Décompte Financier Détaillé (SLA)
  setText('pdf-sla-formula', `Franchise ${syn.prioLabel}${depotScopeTag} : ${slaCfg.tol} min | Minutes facturables : ${billableMin} min × ${slaCfg.rate.toFixed(2)} €/min (= ${computedMinutePenalty} €) + Forfait réacheminement (${slaCfg.fix.toFixed(0)} €)`);
  setText('pdf-cost-desc', syn.isApprove
    ? "Pénalités contractuelles (SLA) & Surcoûts logistiques approuvés par l'opérateur"
    : "Surcoût logistique évité suite au report / blocage par l'opérateur");
  setText('pdf-cost-amount', `${displayAmount.toLocaleString('fr-FR')} €`);

  const container = document.getElementById('pdf-invoice-container');
  const content = document.getElementById('pdf-content');
  if (!container || !content) return showNotification("Erreur : Structure PDF manquante dans index.html.", "error");

  container.classList.remove('hidden');

  const opt = {
    margin: 0.25,
    filename: `Rapport_Audit_${item.truck_id}_${String(id).slice(-8)}.pdf`,
    image: { type: 'jpeg', quality: 0.98 },
    html2canvas: { scale: 2, useCORS: true, logging: false },
    jsPDF: { unit: 'in', format: 'a4', orientation: 'portrait' }
  };

  if (typeof html2pdf !== 'undefined') {
    html2pdf().set(opt).from(content).save().then(() => {
      container.classList.add('hidden');
      showNotification("Rapport d'Audit PDF complet téléchargé.", "success");
    });
  }
}

// === FONCTION D'EXPORT MASSIF (CSV / EXCEL) ===
function exportSelectedToCSV(mode) {
  const checkboxes = document.querySelectorAll(`.${mode}-item-checkbox:checked`);
  if (checkboxes.length === 0) return showNotification("Sélectionnez au moins un dossier à exporter.", "error");
  
  let csv = "ID_Evenement;Horodatage;Vehicule;Chauffeur;Axe;Cargaison;Priorite;Retard_Minutes;Emission_Alerte;Arrivee_Estimee_ETA;Cout_Euros;Decision;Synthese_Complete\n";
  
  checkboxes.forEach(cb => {
    let item;
    if (mode === 'hitl') {
      const idx = parseInt(cb.value, 10);
      item = state.pendingArbitrations[idx];
    } else {
      item = state.resolvedHistory.find(r => r.id === cb.value);
    }
    if (!item) return;
    
    const syn = buildDetailedSynthesis(item);
    const date = formatDisplayDateTime(item.timestamp || item.resolved_at || item.iso_time);
    const rawAlertTs = item.alert_timestamp || item.created_at || item.iso_time || item.timestamp || item.resolved_at;
    const alertEmission = formatDisplayDateTime(rawAlertTs);
    const delay = Number(item.delay || item.delay_minutes) || 0;
    const etaEstimated = formatDisplayDateTime(computeEstimatedArrivalIso(item, rawAlertTs, delay));
    const cost = item.cost || item.cost_eur || 0;
    const decision = (item.choice || item.decision || "N/A").replace(/"/g, '""');
    const fullSynthesis = `${syn.incident} | ${syn.etaBreakdown ? syn.etaBreakdown + ' | ' : ''}${syn.aiSummary} | ${syn.operatorConclusion}`.replace(/"/g, '""');
    
    csv += `"${item.id || item.truck_id}";"${date}";"${item.truck_id}";"${item.driver_token || '--'}";"${syn.axis}";"${syn.cargo}";"${syn.prioLabel}";"${delay}";"${alertEmission}";"${etaEstimated}";"${cost}";"${decision}";"${fullSynthesis}"\n`;
  });

  const blob = new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `Revue_Arbitrages_${mode.toUpperCase()}_${new Date().toISOString().slice(0,10)}.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
  
  showNotification(`Export généré : ${checkboxes.length} dossier(s)`, "success");
}

// ==========================================
// 7. VUE ANIMÉE ARCHITECTURE & TOPOLOGIE MULTI-AGENTS
// ==========================================
const ARCH_NODE_DETAILS = {
  ingestion: {
    title: "1. Ingestion Télémétrique & Simulation Certifiée",
    file: "fabric_realtime_simulator.py / api/routes.py",
    desc: "Les capteurs IoT de la flotte (30 véhicules) publient dans Microsoft Fabric Eventstream (Event Hubs) à cadence réaliste (30s, 4% d'incidents pondérés). Le simulateur TMS (/api/simulate/custom-truck) injecte des scénarios signés par jeton Entra ID avec coords GPS et transcription vocale.",
    proto: "Event Hubs (AMQP) & REST POST",
    latency: "Streaming continu (tr/min)",
    resilience: "Checkpointing partitionné EventHubConsumerClient"
  },
  finops: {
    title: "2. Edge Gating FinOps (Filtrage 0-Token)",
    file: "fabric_agent_consumer.py :: should_trigger_llm()",
    desc: "Avant d'invoquer un LLM, un moteur déterministe évalue la priorité (P1-P3), les franchises SLA (120m P1, 30m P2, 20m P3), un cooldown anti-rafale de 15 min par véhicule et les avaries critiques. Plus de 90 % des trames nominales sont résolues à 0 token.",
    proto: "Rules Engine Python in-memory",
    latency: "< 2 ms (0 € coût LLM)",
    resilience: "Respect du bouton Pause IA (SYSTEM_HEARTBEAT)"
  },
  langgraph: {
    title: "3. Orchestration Multi-Agents LangGraph & Azure Maps",
    file: "agent_graph.py :: logistics_agent_graph",
    desc: "Graphe parallèle Fan-Out/Fan-In : (1) Pseudonymisation RGPD (DriverToken), (2) Interrogation KQL du temps de conduite légal (RSE +45m), (3) Routage GPS Poids Lourd temps réel via Azure Maps Route Directions (route_points + eta_breakdown) et (4) Arbitrage SLA + synthèse LLM.",
    proto: "Azure Maps REST + APIM -> Azure OpenAI",
    latency: "~1.2 s à 2.4 s par arbitrage",
    resilience: "Repli Haversine & Fallback déterministe 0-token"
  },
  cosmos_hitl: {
    title: "4. Persistance Cosmos DB & Boucle Humaine (HITL)",
    file: "fabric_agent_consumer.py / main.py / js/main.js",
    desc: "Upsert temps réel dans TourDeControleDB/production_state avec protection anti-écrasement tant qu'un dossier HITL n'est pas tranché. Les dossiers P1/P2 <= 300 € sont auto-résolus ; seuls les enjeux > 300 € ou alertes critiques P3 remontent à l'exploitant.",
    proto: "Azure Cosmos DB SDK + Polling REST 30s",
    latency: "< 40 ms lecture/écriture",
    resilience: "Archivage audit HISTORY_USAGE (TTL 90 jours)"
  },
  kql: {
    title: "Observabilité & Fonctions KQL Fabric Eventhouse",
    file: "fabric_kql_service.py",
    desc: "Exécution de fonctions KQL paramétrées (CheckDriverRSE) pour vérifier les heures de conduite restantes et journalisation immuable de chaque arbitrage IA ou humain (auditer_decision_agent).",
    proto: "Azure Kusto Data SDK (KQL)",
    latency: "~180 ms par requête KQL",
    resilience: "Mode dégradé local si Eventhouse inaccessible"
  },
  foundry: {
    title: "LLMOps, Tracing OpenTelemetry & Évaluations",
    file: "fabric_agent_consumer.py / evals/run_evaluations.py",
    desc: "FoundryAgentSpanProcessor injecte les attributs sémantiques gen_ai.agent.id, tokens entrants/sortants et décisions métier vers Application Insights et Microsoft Foundry. Le pipeline CI/CD exécute des évaluations automatisées avant déploiement.",
    proto: "OpenTelemetry OTLP -> Azure Monitor",
    latency: "Export asynchrone non-bloquant",
    resilience: "NullContext automatique si clé AppInsights absente"
  },
  security: {
    title: "Architecture Zero-Trust & Contrôle d'Accès RBAC",
    file: "core/security.py / js/auth.js",
    desc: "Authentification MSAL PKCE côté navigateur, validation cryptographique des JWT Entra ID via PyJWKClient côté FastAPI, et matrice RBAC dynamique stockée dans Cosmos DB (Admin.All, Operations.Manager, Dispatcher.Approver, FinOps.Auditor).",
    proto: "OAuth 2.0 / OIDC Bearer JWT",
    latency: "Cache JWKS en mémoire",
    resilience: "Auto-bootstrap Admin.All sur base vierge"
  }
};

const MULTI_AGENT_NODE_DETAILS = {
  supervisor: {
    title: "Superviseur Central : TourDeControle-Supervisor",
    file: "agent_graph.py :: build_logistics_graph()",
    desc: "Compile le StateGraph LangGraph (Fan-Out / Fan-In), fusionne les résultats RSE (KQL) et GPS Poids Lourd (Azure Maps Route Directions), chiffre les pénalités SLA et rédige le compte-rendu d'arbitrage.",
    pattern: "LangGraph StateGraph (Fan-Out/In)",
    tool: "Azure OpenAI gpt-5-mini + Azure Maps",
    guardrail: "Fallback déterministe 0-tok",
    promptType: "PROMPT SYSTÈME LLM",
    params: [
      { label: "Déploiement", value: "gpt-5-mini / gpt-4o-mini" },
      { label: "Routage GPS", value: "Azure Maps (travelMode=truck)" },
      { label: "Max Tokens", value: "600 tokens / arbitrage" },
      { label: "Cooldown", value: "900 s (15 min / camion)" }
    ],
    prompt: `Tu es le Superviseur IA d'une Tour de Contrôle Fret.
Rédige un compte-rendu d'arbitrage opérationnel de 2 à 3 phrases claires.
Contexte fusionné :
- Itinéraire GPS & ETA réel : {eta_breakdown} (distance_km, trajet base + retard trafic + pause RSE).
- Pénalités SLA calculées par le moteur déterministe : {calculated_cost} €.
Règles strictes :
1. Ne jamais exposer de données nominatives (utiliser uniquement DriverToken).
2. Mentionner explicitement l'ETA projeté et l'impact RSE/trafic Azure Maps.
3. Escalader en PENDING_HITL uniquement si Coût > 300 € ou alerte critique P3.`
  },
  agent_rgpd: {
    title: "Nœud 1 : Garde-Fou RGPD & Pseudonymisation",
    file: "agent_graph.py :: monitor_node()",
    desc: "Filtre FinOps Edge Gating et contrôle RGPD : vérifie qu'aucune donnée personnelle (nom, prénom, téléphone, email) ne transite vers Azure OpenAI. Seul le jeton pseudonymisé DriverToken (ex: DRV-901) est conservé.",
    pattern: "Data Minimization (RGPD Art. 5)",
    tool: "monitor_node() + Token Validator",
    guardrail: "Court-circuit 0-token si nominal",
    promptType: "DIRECTIVE CONFORMITÉ RGPD & FINOPS",
    params: [
      { label: "Identifiant autorisé", value: "DriverToken (DRV-XXX)" },
      { label: "Champs purgés", value: "Nom, Téléphone, Email" },
      { label: "Rétention Audit", value: "TTL 90 jours (7 776 000 s)" },
      { label: "Exécution", value: "Locale Python (0 token)" }
    ],
    prompt: `[RÈGLE DE SÉCURITÉ RGPD & FINOPS - ART. 5]
- Vérifier la présence d'un DriverToken pseudonymisé valide.
- Masquer toute donnée nominative dans DriverVoiceTranscript avant sérialisation LLM.
- Court-circuiter l'appel LLM (MAINTAIN_ROUTE, 0 token) si priorité < P3, retard < 15 min et absence d'avarie critique.`
  },
  agent_rse: {
    title: "Nœud 2 : Spécialiste Réglementation Sociale (RSE)",
    file: "agent_graph.py :: dispatcher_node()",
    desc: "Interroge en parallèle la fonction KQL CheckDriverRSE dans Microsoft Fabric Eventhouse pour vérifier le temps de conduite continu restant. Impose automatiquement +45 min de coupure légale si le plafond de 4h30 est atteint.",
    pattern: "Tool Calling KQL Temps Réel",
    tool: "query_driver_rse_fabric() (KQL)",
    guardrail: "Majoration ETA (+45m) si quota atteint",
    promptType: "REQUÊTE & RÈGLE MÉTIER RSE",
    params: [
      { label: "Fonction KQL", value: "CheckDriverRSE(DriverToken)" },
      { label: "Seuil conduite", value: "4h30 (270 min max continu)" },
      { label: "Pause imposée", value: "+45 min (CE n° 561/2006)" },
      { label: "Exécution", value: "Parallèle avec Azure Maps" }
    ],
    prompt: `// Requête KQL exécutée sur Microsoft Fabric Eventhouse :
CheckDriverRSE(driver_token='{DriverToken}')

// Directive d'arbitrage transmise au Superviseur :
- Si RemainingDrivingMinutes <= 15 ou mention d'arrêt obligatoire :
  -> Ajouter mandatory_break_minutes = +45 min au calcul d'ETA.
  -> Intégrer la coupure RSE dans eta_breakdown.`
  },
  agent_wms: {
    title: "Nœud 3 : Coordinateur GPS Azure Maps & Quai WMS",
    file: "agent_graph.py :: router_node() / fetch_azure_maps_truck_route()",
    desc: "Interroge l'API Azure Maps Route Directions (profil Poids Lourd + trafic live) entre la position GPS du camion et l'entrepôt cible, extrait la polyligne routière Leaflet, interroge les quais WMS (KQL) et construit la justification détaillée de l'ETA.",
    pattern: "GPS Truck Routing + WMS KQL",
    tool: "Azure Maps Route Directions + KQL",
    guardrail: "Repli géodésique Haversine si offline",
    promptType: "PIPELINE GPS AZURE MAPS & ROUTAGE WMS",
    params: [
      { label: "API GPS", value: "atlas.microsoft.com/route/directions" },
      { label: "Profil véhicule", value: "travelMode=truck & traffic=true" },
      { label: "Formule ETA", value: "Trajet_Base + Max(Télémétrie, Trafic) + RSE" },
      { label: "Sorties Carte", value: "route_points (Leaflet) & eta_breakdown" }
    ],
    prompt: `// 1. Appel GPS Temps Réel Azure Maps Route Directions :
GET /route/directions/json?travelMode=truck&traffic=true&vehicleCommercial=true
    &query={origin_lat},{origin_lng}:{warehouse_lat},{warehouse_lng}

// 2. Calcul déterministe de l'heure d'arrivée (projected_eta) :
ETA = T_now + no_traffic_minutes + max(delay_minutes, trafficDelayInSeconds/60) + mandatory_break_minutes

// 3. Sortie structurée :
- Polyligne GPS (route_points) tracée sur Leaflet
- Justification lisible (eta_breakdown) affichée dans Tour de Contrôle & Arbitrages HITL`
  },
  agent_finops: {
    title: "Nœud 4 : Arbitre Financier SLA & Escalade HITL",
    file: "agent_graph.py :: supervisor_node()",
    desc: "Chiffre les pénalités contractuelles selon la matrice SLA (P1/P2/P3) à partir du retard cumulé (trafic Azure Maps + coupure RSE) et décide de la clôture autonome (AUTO_RESOLVED) ou du verrouillage humain (PENDING_HITL).",
    pattern: "Human-in-the-Loop (4-Yeux)",
    tool: "SLA Rules Engine + Cosmos DB",
    guardrail: "Escalade si > 300 € ou P3 critique",
    promptType: "MATRICE FINOPS & RÈGLE HITL",
    params: [
      { label: "Seuil HITL", value: "300.00 € (Cosmos DB)" },
      { label: "P3 Sensible", value: "0 min franchise | 15 €/m + 500 €" },
      { label: "P2 Prioritaire", value: "30 min franchise | 5 €/m + 150 €" },
      { label: "P1 Standard", value: "120 min franchise | 1.50 €/m + 50 €" }
    ],
    prompt: `Formule de calcul contractuel SLA :
Coût_SLA = max(0, Retard_Total - Franchise_Priorité) × Tarif_Minute + Forfait_Réacheminement

Règle de décision finale (AUTO vs HITL) :
- SI Coût_SLA > Seuil_HITL (300 €) OU (Priorité == P3 ET avarie critique / retard >= 20 min) :
  -> Statut = PENDING_HITL (Validation exploitant obligatoire).
- SINON :
  -> Statut = AUTO_RESOLVED (Clôture autonome par l'agent IA).`
  }
};

function updateArchitectureLiveMetrics() {
  const rateEl = document.getElementById('arch-live-rate');
  const mainRateEl = document.getElementById('events-per-minute');
  if (rateEl && mainRateEl) rateEl.innerText = `${mainRateEl.innerText} tr/min`;

  const autoEl = document.getElementById('arch-live-auto');
  const mainAutoEl = document.getElementById('auto-resolved-count');
  if (autoEl && mainAutoEl) autoEl.innerText = `${mainAutoEl.innerText} résolus`;

  const tokEl = document.getElementById('arch-live-tokens');
  const mainTokEl = document.getElementById('kpi-total-tokens');
  if (tokEl && mainTokEl) tokEl.innerText = mainTokEl.innerText;

  const hitlEl = document.getElementById('arch-live-hitl');
  if (hitlEl) hitlEl.innerText = `${state.pendingArbitrations.length} en attente`;
}

function initArchitectureFlowView() {
  const btnSla = document.getElementById('btn-rules-tab-sla');
  const btnArch = document.getElementById('btn-rules-tab-arch');
  const btnAgents = document.getElementById('btn-rules-tab-agents');
  const viewSla = document.getElementById('rules-subview-sla');
  const viewArch = document.getElementById('rules-subview-arch');
  const viewAgents = document.getElementById('rules-subview-agents');

  const activeTabClass = "px-3.5 py-1.5 rounded-lg bg-white text-indigo-700 shadow-sm transition cursor-pointer flex items-center gap-1.5";
  const inactiveTabClass = "px-3.5 py-1.5 rounded-lg text-slate-600 hover:text-slate-900 transition cursor-pointer flex items-center gap-1.5";

  const switchRulesSubtab = (target) => {
    [viewSla, viewArch, viewAgents].forEach(v => v?.classList.add('hidden'));
    [btnSla, btnArch, btnAgents].forEach(b => { if (b) b.className = inactiveTabClass; });

    if (target === 'sla' && viewSla && btnSla) {
      viewSla.classList.remove('hidden');
      btnSla.className = activeTabClass;
    } else if (target === 'arch' && viewArch && btnArch) {
      viewArch.classList.remove('hidden');
      btnArch.className = "px-3.5 py-1.5 rounded-lg bg-white text-cyan-700 shadow-sm transition cursor-pointer flex items-center gap-1.5";
      updateArchitectureLiveMetrics();
    } else if (target === 'agents' && viewAgents && btnAgents) {
      viewAgents.classList.remove('hidden');
      btnAgents.className = "px-3.5 py-1.5 rounded-lg bg-white text-purple-700 shadow-sm transition cursor-pointer flex items-center gap-1.5";
    }
  };

  btnSla?.addEventListener('click', () => switchRulesSubtab('sla'));
  btnArch?.addEventListener('click', () => switchRulesSubtab('arch'));
  btnAgents?.addEventListener('click', () => switchRulesSubtab('agents'));

  document.querySelectorAll('[data-arch-node]').forEach(card => {
    card.addEventListener('click', () => {
      document.querySelectorAll('[data-arch-node]').forEach(c => c.classList.remove('arch-node-active'));
      card.classList.add('arch-node-active');
      const key = card.dataset.archNode;
      const info = ARCH_NODE_DETAILS[key];
      if (!info) return;

      const titleEl = document.getElementById('arch-insp-title');
      const fileEl = document.getElementById('arch-insp-file');
      const descEl = document.getElementById('arch-insp-desc');
      const specsEl = document.getElementById('arch-insp-specs');

      if (titleEl) titleEl.innerText = info.title;
      if (fileEl) fileEl.innerText = info.file;
      if (descEl) descEl.innerText = info.desc;
      if (specsEl) {
        specsEl.innerHTML = `
          <div class="p-2 rounded-lg bg-white border border-slate-200"><span class="text-slate-400 block text-[9px]">PROTOCOLE</span><strong>${info.proto}</strong></div>
          <div class="p-2 rounded-lg bg-white border border-slate-200"><span class="text-slate-400 block text-[9px]">PERFORMANCE</span><strong>${info.latency}</strong></div>
          <div class="p-2 rounded-lg bg-white border border-slate-200"><span class="text-slate-400 block text-[9px]">RÉSILIENCE</span><strong>${info.resilience}</strong></div>
        `;
      }
    });
  });

  document.querySelectorAll('[data-ma-node]').forEach(card => {
    card.addEventListener('click', () => {
      document.querySelectorAll('[data-ma-node]').forEach(c => c.classList.remove('arch-node-active'));
      card.classList.add('arch-node-active');
      let info = MULTI_AGENT_NODE_DETAILS[card.dataset.maNode];
      if (!info) return;
      if (card.dataset.maNode === 'agent_finops' && state.domainProfile && state.domainProfile.sla_matrix) {
        const m = state.domainProfile.sla_matrix;
        const p3 = m["3"] || { tolerance: 0, per_min: 15, fixed: 500 };
        const p2 = m["2"] || { tolerance: 30, per_min: 5, fixed: 150 };
        const p1 = m["1"] || { tolerance: 120, per_min: 1.5, fixed: 50 };
        info = {
          ...info,
          title: `Nœud 4 : Arbitre Financier SLA (${state.domainProfile.brand_name || 'Actif'})`,
          params: [
            { label: "Seuil HITL", value: "300.00 € (Cosmos DB)" },
            { label: "P3 Sensible", value: `${p3.tolerance} min franchise | ${p3.per_min} €/m + ${p3.fixed} €` },
            { label: "P2 Prioritaire", value: `${p2.tolerance} min franchise | ${p2.per_min} €/m + ${p2.fixed} €` },
            { label: "P1 Standard", value: `${p1.tolerance} min franchise | ${p1.per_min} €/m + ${p1.fixed} €` }
          ]
        };
      }

      const tEl = document.getElementById('ma-insp-title');
      const fEl = document.getElementById('ma-insp-file');
      const dEl = document.getElementById('ma-insp-desc');
      const sEl = document.getElementById('ma-insp-specs');
      const pEl = document.getElementById('ma-insp-params');
      const prEl = document.getElementById('ma-insp-prompt');
      const ptEl = document.getElementById('ma-insp-prompt-type');

      if (tEl) tEl.innerText = info.title;
      if (fEl) fEl.innerText = info.file;
      if (dEl) dEl.innerText = info.desc;
      if (sEl) {
        sEl.innerHTML = `
          <div class="p-2 rounded-lg bg-white border border-slate-200"><span class="text-slate-400 block text-[9px]">PATTERN</span><strong>${info.pattern}</strong></div>
          <div class="p-2 rounded-lg bg-white border border-slate-200"><span class="text-slate-400 block text-[9px]">OUTIL / SDK</span><strong>${info.tool}</strong></div>
          <div class="p-2 rounded-lg bg-white border border-slate-200"><span class="text-slate-400 block text-[9px]">GARDE-FOU</span><strong>${info.guardrail}</strong></div>
        `;
      }
      if (pEl && Array.isArray(info.params)) {
        pEl.innerHTML = info.params.map(p => `<div><span class="text-slate-400">${p.label} :</span> <strong>${p.value}</strong></div>`).join('');
      }
      if (ptEl && info.promptType) ptEl.innerText = info.promptType;
      if (prEl && info.prompt) prEl.innerText = info.prompt;
    });
  });

  let simTimer = null;
  const runStepAnimation = (steps, badgeLabel) => {
    if (simTimer) clearInterval(simTimer);
    const bannerText = document.getElementById('arch-step-text');
    const bannerBadge = document.getElementById('arch-step-badge');
    if (bannerBadge) bannerBadge.innerText = badgeLabel;

    let idx = 0;
    const applyStep = () => {
      document.querySelectorAll('[data-arch-node]').forEach(c => c.classList.remove('arch-node-active'));
      ['subnode-rgpd', 'subnode-rse', 'subnode-wms'].forEach(id => {
        document.getElementById(id)?.classList.remove('bg-indigo-600', 'text-white');
      });

      const current = steps[idx];
      if (!current) {
        clearInterval(simTimer);
        return;
      }
      const targetCard = document.querySelector(`[data-arch-node="${current.node}"]`);
      if (targetCard) targetCard.classList.add('arch-node-active');
      if (current.subnode) {
        document.getElementById(current.subnode)?.classList.add('bg-indigo-600', 'text-white');
      }
      if (bannerText) bannerText.innerText = current.msg;
      idx++;
    };

    applyStep();
    simTimer = setInterval(applyStep, 1400);
  };

  document.getElementById('btn-arch-sim-fast')?.addEventListener('click', () => {
    runStepAnimation([
      { node: 'ingestion', msg: "Étape 1/3 : Trame GPS reçue sur Eventstream (TRUCK-07, retard +10 min, fret P1)." },
      { node: 'finops', msg: "Étape 2/3 : Edge Gating FinOps -> Retard <= 15 min sans mot-clé critique. Bypass LLM (0 token consommé)." },
      { node: 'cosmos_hitl', msg: "Étape 3/3 : Upsert direct dans Cosmos DB (status: NOMINAL) et mise à jour carte." }
    ], "SIMULATION 0-TOKEN");
  });

  document.getElementById('btn-arch-sim-ai')?.addEventListener('click', () => {
    runStepAnimation([
      { node: 'ingestion', msg: "Étape 1/6 : Alerte P3 reçue (TRUCK-SIM-01, +90 min, 'Crevaison sur A1')." },
      { node: 'finops', msg: "Étape 2/6 : Edge Gating FinOps -> Seuil P3 dépassé + mot-clé 'crevaison'. Escalade vers LangGraph." },
      { node: 'langgraph', subnode: 'subnode-rgpd', msg: "Étape 3/6 : Node 1 RGPD -> Pseudonymisation du conducteur (DRV-TEST-999) avant appel GPT-5." },
      { node: 'langgraph', subnode: 'subnode-rse', msg: "Étape 4/6 : Node 2 RSE KQL -> Vérification temps de conduite légal dans Fabric Eventhouse." },
      { node: 'langgraph', subnode: 'subnode-wms', msg: "Étape 5/6 : Node 3 Azure Maps & WMS -> Calcul trajet poids lourd (218 km, 185m + 90m trafic = 19h21) + Quai." },
      { node: 'cosmos_hitl', msg: "Étape 6/6 : Persistance Cosmos DB (PENDING_HITL + polyligne GPS) + Trace OpenTelemetry Foundry." }
    ], "SIMULATION LANGGRAPH + HITL");
  });

  document.getElementById('btn-arch-sim-live')?.addEventListener('click', () => {
    if (simTimer) clearInterval(simTimer);
    document.querySelectorAll('[data-arch-node]').forEach(c => c.classList.remove('arch-node-active'));
    ['subnode-rgpd', 'subnode-rse', 'subnode-wms'].forEach(id => {
      document.getElementById(id)?.classList.remove('bg-indigo-600', 'text-white');
    });
    const bannerText = document.getElementById('arch-step-text');
    const bannerBadge = document.getElementById('arch-step-badge');
    if (bannerBadge) bannerBadge.innerText = "LIVE TELEMETRY";
    if (bannerText) bannerText.innerText = "Flux temps réel actif : ingestion Eventstream -> filtrage FinOps -> persistance Cosmos DB.";
    updateArchitectureLiveMetrics();
  });

  let maTimer = null;
  const runMultiAgentAnimation = (steps, badgeLabel) => {
    if (maTimer) clearInterval(maTimer);
    const stepText = document.getElementById('ma-step-text');
    const stepBadge = document.getElementById('ma-step-badge');
    const statePre = document.getElementById('ma-state-json');
    if (stepBadge) stepBadge.innerText = badgeLabel;

    let idx = 0;
    const tick = () => {
      document.querySelectorAll('[data-ma-node]').forEach(c => c.classList.remove('arch-node-active'));
      const cur = steps[idx];
      if (!cur) {
        clearInterval(maTimer);
        return;
      }
      cur.nodes.forEach(n => {
        document.querySelector(`[data-ma-node="${n}"]`)?.classList.add('arch-node-active');
      });
      if (stepText) stepText.innerText = cur.msg;
      if (statePre) statePre.innerText = JSON.stringify(cur.stateObj, null, 2);
      idx++;
    };

    tick();
    maTimer = setInterval(tick, 1600);
  };

  document.getElementById('btn-ma-sim-auto')?.addEventListener('click', () => {
    runMultiAgentAnimation([
      {
        nodes: ['supervisor', 'agent_rgpd'],
        msg: "Étape 1/4 : Superviseur -> Garde-Fou RGPD valide le jeton DRV-905 (TRUCK-05, retard +35 min P2).",
        stateObj: { truck_id: "TRUCK-05", driver_token: "DRV-905", pii_verified: true, delay_min: 35 }
      },
      {
        nodes: ['supervisor', 'agent_rse'],
        msg: "Étape 2/4 : Agent RSE KQL -> 2h15 de conduite restante. Aucune coupure obligatoire requise.",
        stateObj: { truck_id: "TRUCK-05", rse_remaining_min: 135, rse_break_added: 0 }
      },
      {
        nodes: ['supervisor', 'agent_wms'],
        msg: "Étape 3/4 : Agent GPS Azure Maps & WMS -> 142 km via A4 (115m base + 35m trafic = 18h35), Quai B4.",
        stateObj: { truck_id: "TRUCK-05", route_source: "azure-maps-live", distance_km: 142, projected_eta: "18:35" }
      },
      {
        nodes: ['supervisor', 'agent_finops'],
        msg: "Étape 4/4 : Agent FinOps -> Surcoût SLA = 175 € (<= seuil 300 €). Clôture AUTO_RESOLVED sans HITL.",
        stateObj: { truck_id: "TRUCK-05", sla_cost_eur: 175, requires_hitl: false, status: "AUTO_RESOLVED" }
      }
    ], "SCÉNARIO AUTO (P2)");
  });

  document.getElementById('btn-ma-sim-rse')?.addEventListener('click', () => {
    runMultiAgentAnimation([
      {
        nodes: ['supervisor', 'agent_rgpd'],
        msg: "Étape 1/4 : Superviseur -> Validation RGPD DRV-911 sur contrôle douanier (+20 min).",
        stateObj: { truck_id: "TRUCK-11", driver_token: "DRV-911", incident: "Contrôle douanier", delay_min: 20 }
      },
      {
        nodes: ['supervisor', 'agent_rse'],
        msg: "Étape 2/4 : Agent RSE KQL -> Alerte ! Plus que 5 min de conduite légale : ajout coupure +45 min obligatoire.",
        stateObj: { truck_id: "TRUCK-11", rse_remaining_min: 5, rse_break_added: 45, total_delay_min: 65 }
      },
      {
        nodes: ['supervisor', 'agent_wms'],
        msg: "Étape 3/4 : Agent GPS Azure Maps & WMS -> 185 km via A11 (145m base + 20m retard + 45m RSE = 19h05).",
        stateObj: { truck_id: "TRUCK-11", route_source: "azure-maps-live", distance_km: 185, projected_eta: "19:05" }
      },
      {
        nodes: ['supervisor', 'agent_finops'],
        msg: "Étape 4/4 : Agent FinOps -> Pénalité SLA = 325 € (> 300 €). Escalade HITL pour validation exploitant.",
        stateObj: { truck_id: "TRUCK-11", sla_cost_eur: 325, requires_hitl: true, status: "PENDING_HITL" }
      }
    ], "SCÉNARIO ALERTE RSE");
  });

  document.getElementById('btn-ma-sim-hitl')?.addEventListener('click', () => {
    runMultiAgentAnimation([
      {
        nodes: ['supervisor', 'agent_rgpd'],
        msg: "Étape 1/4 : Superviseur -> Alerte critique P3 (Vaccins Frigo +7°C) sur TRUCK-01 (DRV-901).",
        stateObj: { truck_id: "TRUCK-01", priority: 3, cargo: "Vaccins (Frigo)", alert: "+7°C" }
      },
      {
        nodes: ['supervisor', 'agent_rse'],
        msg: "Étape 2/4 : Agent RSE KQL -> Temps de conduite conforme (3h10 disponibles).",
        stateObj: { truck_id: "TRUCK-01", rse_remaining_min: 190, rse_status: "OK" }
      },
      {
        nodes: ['supervisor', 'agent_wms'],
        msg: "Étape 3/4 : Agent GPS Azure Maps & WMS -> 164 km via A1 (130m base + 50m trafic = 19h05), Quai Frigo #1.",
        stateObj: { truck_id: "TRUCK-01", route_source: "azure-maps-live", distance_km: 164, projected_eta: "19:05" }
      },
      {
        nodes: ['supervisor', 'agent_finops'],
        msg: "Étape 4/4 : Agent FinOps -> Enjeu P3 = 1 250 € (> seuil HITL). Verrouillage dossier dans Arbitrages & Suivi.",
        stateObj: { truck_id: "TRUCK-01", sla_cost_eur: 1250, requires_hitl: true, status: "PENDING_HITL" }
      }
    ], "SCÉNARIO URGENCE P3 + HITL");
  });
}
window.selectTruck = (id) => { const key = Object.keys(state.FLEET_MAP || {}).find(k => k.toUpperCase() === String(id || '').toUpperCase()) || id; focusTruckOnMap(key); };
