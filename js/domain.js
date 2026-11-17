// js/domain.js
import { state } from './state.js';
import { showNotification } from './utils.js';
import { getAuthToken } from './auth.js';
import {
  clearAllMapLayers,
  fitMapToActiveDomain,
  updateTruckMarker,
  updateFullscreenTruckMarker,
  updateHitlTruckMarker
} from './map.js';

export const DOMAIN_PRESETS = {
  FRET: {
    domain_key: "FRET",
    brand_name: "Tour de Contrôle",
    vehicle_singular: "Camion",
    vehicle_plural: "Camions",
    vehicle_prefix: "TRUCK",
    vehicle_icon: "fa-truck",
    travel_mode: "truck",
    cargo_label: "Fret",
    hub_label: "Entrepôt / Quai",
    driver_label: "Conducteur",
    cargo_types: [
      "Produits Pharmaceutiques (Frigo)",
      "Pièces Aéronautiques (Flux Tendu)",
      "Palettes Standard B2B",
      "Denrées Périssables"
    ],
    depots: [
      { id: "JIT_FACTORY", name: "Usine d'Assemblage (JIT)", priority: 3, tolerance_min: 0, penalty_per_min: 50.0, fixed_penalty: 500.0 },
      { id: "PORT_EXPORT", name: "Terminal Portuaire Export", priority: 3, tolerance_min: 15, penalty_per_min: 25.0, fixed_penalty: 500.0 },
      { id: "ECOMMERCE_HUB", name: "Hub Logistique E-commerce", priority: 2, tolerance_min: 30, penalty_per_min: 5.0, fixed_penalty: 150.0 },
      { id: "STANDARD_WH", name: "Entrepôt Régional (B2B)", priority: 1, tolerance_min: 120, penalty_per_min: 1.5, fixed_penalty: 50.0 }
    ],
    llm_system_prompt: "Tu es le Superviseur IA d'une Tour de Contrôle Fret. Analyse le retard, le trafic Azure Maps, la conformité RSE (KQL) et les pénalités contractuelles SLA. Ne cite jamais le nom du conducteur (DriverToken uniquement)."
  },

  TAXITOUR: {
    domain_key: "TAXITOUR",
    brand_name: "TaxiTour — Régulation Flotte",
    vehicle_singular: "Voiture",
    vehicle_plural: "Voitures",
    vehicle_prefix: "TAXI",
    vehicle_icon: "fa-taxi",
    travel_mode: "car",
    cargo_label: "Course / Gamme",
    hub_label: "Station / Hub",
    driver_label: "Chauffeur",
    cargo_types: [
      "Transfert VIP Aéroport",
      "Berline Affaires",
      "Voiture PMR (Mobilité Réduite)",
      "Course Urbaine Immédiate",
      "Navette Gare TGV"
    ],
    depots: [
      { id: "HUB_CDG", name: "Aéroport Paris-CDG (Terminal 2E)", priority: 3, tolerance_min: 0, penalty_per_min: 5.0, fixed_penalty: 80.0 },
      { id: "HUB_ORLY", name: "Aéroport Paris-Orly (Ouest)", priority: 3, tolerance_min: 5, penalty_per_min: 4.0, fixed_penalty: 60.0 },
      { id: "GARE_LYON", name: "Gare de Lyon (Dépose Minute)", priority: 2, tolerance_min: 10, penalty_per_min: 2.5, fixed_penalty: 30.0 },
      { id: "LA_DEFENSE", name: "Station La Défense - Parvis", priority: 1, tolerance_min: 15, penalty_per_min: 1.0, fixed_penalty: 15.0 }
    ],
    llm_system_prompt: "Tu es le Régulateur IA de TaxiTour. Analyse le retard d'approche client, l'état du trafic urbain Azure Maps, le temps de conduite légal du chauffeur et les pénalités de prise en charge. Ne cite jamais le nom réel du chauffeur (DriverToken uniquement). Propose la réallocation à une voiture proche ou le maintien de la course."
  },

  CARVISITE: {
    domain_key: "CARVISITE",
    brand_name: "CarVisite — Circuits France",
    vehicle_singular: "Car",
    vehicle_plural: "Cars",
    vehicle_prefix: "BUS",
    vehicle_icon: "fa-bus",
    travel_mode: "bus",
    cargo_label: "Circuit Touristique",
    hub_label: "Escale / Monument",
    driver_label: "Chauffeur-Guide",
    cargo_types: [
      "Paris Grand Tour (Opéra - Louvre - Champs-Élysées - Eiffel)",
      "Paris Rive Gauche & Montmartre (Notre-Dame - Sacré-Cœur)",
      "Lyon Patrimoine (Bellecour - Tête d'Or - Confluences)",
      "Marseille Littoral (Vieux-Port - Corniche - Mucem)",
      "Bordeaux Grand Tour (Quinconces - Miroir d'Eau - Cité du Vin)",
      "Nice Côte d'Azur (Promenade des Anglais - Masséna - Port)"
    ],
    depots: [
      { id: "ESCALE_EIFFEL", name: "Paris — Trocadéro / Tour Eiffel", priority: 3, tolerance_min: 5, penalty_per_min: 8.0, fixed_penalty: 120.0 },
      { id: "ESCALE_LOUVRE", name: "Paris — Musée du Louvre / Rivoli", priority: 3, tolerance_min: 10, penalty_per_min: 6.0, fixed_penalty: 90.0 },
      { id: "ESCALE_LYON", name: "Lyon — Place Bellecour / Confluences", priority: 2, tolerance_min: 15, penalty_per_min: 4.0, fixed_penalty: 60.0 },
      { id: "ESCALE_MARSEILLE", name: "Marseille — Vieux-Port / Mucem", priority: 2, tolerance_min: 15, penalty_per_min: 4.0, fixed_penalty: 60.0 },
      { id: "ESCALE_BORDEAUX", name: "Bordeaux — Quinconces / Cité du Vin", priority: 1, tolerance_min: 15, penalty_per_min: 3.5, fixed_penalty: 50.0 },
      { id: "ESCALE_NICE", name: "Nice — Promenade des Anglais / Port", priority: 2, tolerance_min: 15, penalty_per_min: 4.0, fixed_penalty: 60.0 }
    ],
    llm_system_prompt: "Tu es le Coordinateur IA de CarVisite (circuits touristiques en autocar dans les grandes villes de France). Analyse les retards aux escales monuments, les créneaux de dépose autocar, le trafic Azure Maps et le temps de conduite RSE du chauffeur. Ne cite jamais de données nominatives (DriverToken uniquement)."
  }
};

let activeTerms = {
  singular: "Camion",
  plural: "Camions",
  prefix: "TRUCK",
  cargo: "Fret",
  hub: "Entrepôt / Quai"
};

function escapeRegExp(str) {
  return String(str).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function resetLocalOperationalState() {
  state.FLEET_MAP = {};
  state.pendingArbitrations = [];
  state.resolvedHistory = [];
  state.usageHistory = [];
  state.filteredUsageTotals = { prompt: 0, completion: 0, total: 0 };
  if (state.selectedUsageIds && typeof state.selectedUsageIds.clear === 'function') {
    state.selectedUsageIds.clear();
  }

  clearAllMapLayers();

  const logsContainer = document.getElementById('logs-container');
  if (logsContainer) logsContainer.innerHTML = '';

  const activeCard = document.getElementById('active-event-card');
  if (activeCard) {
    activeCard.className = "p-4 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-500 italic";
    activeCard.innerText = "Base réinitialisée — En attente des signaux du nouveau métier...";
  }

  ['total-events-count', 'auto-resolved-count', 'human-arbitrage-count', 'kpi-total-tokens', 'nav-hitl-badge', 'nav-history-badge', 'nav-fleet-count'].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.innerText = "0";
  });

  document.dispatchEvent(new CustomEvent('domainDataPurged'));
}

export function applyDomainProfileToUI(profile) {
  if (!profile) return;
  state.domainProfile = profile;

  const nextSing = (profile.vehicle_singular || "Camion").trim();
  const nextPlur = (profile.vehicle_plural || "Camions").trim();
  const nextPrefix = (profile.vehicle_prefix || "TRUCK").trim().toUpperCase();
  const nextIcon = profile.vehicle_icon || "fa-truck";
  const nextCargo = (profile.cargo_label || "Fret").trim();
  const nextHub = (profile.hub_label || "Entrepôt / Quai").trim();

  // 1. Titre principal & formulaire
  const titleEl = document.getElementById('company-title');
  if (titleEl && profile.brand_name) {
    titleEl.innerText = profile.brand_name;
    document.title = `${profile.brand_name} - Supervision Temps Réel`;
  }

  const brandInput = document.getElementById('domain-brand-name');
  if (brandInput && profile.brand_name) brandInput.value = profile.brand_name;
  const singInput = document.getElementById('domain-vehicle-singular');
  if (singInput) singInput.value = nextSing;
  const plurInput = document.getElementById('domain-vehicle-plural');
  if (plurInput) plurInput.value = nextPlur;
  const prefInput = document.getElementById('domain-vehicle-prefix');
  if (prefInput) prefInput.value = nextPrefix;
  const iconSelect = document.getElementById('domain-vehicle-icon');
  if (iconSelect) iconSelect.value = nextIcon;
  const cargoInput = document.getElementById('domain-cargo-label');
  if (cargoInput) cargoInput.value = nextCargo;
  const hubInput = document.getElementById('domain-hub-label');
  if (hubInput) hubInput.value = nextHub;
  const promptInput = document.getElementById('domain-llm-prompt');
  if (promptInput && profile.llm_system_prompt) promptInput.value = profile.llm_system_prompt;

  // 2. Mise à jour des icônes véhicules dans le DOM
  document.querySelectorAll('i.fa-truck, i.fa-taxi, i.fa-bus').forEach((el) => {
    el.classList.remove('fa-truck', 'fa-taxi', 'fa-bus');
    el.classList.add(nextIcon);
  });

  // 3. Remplacement bidirectionnel basé sur les termes actifs précédents
  const rules = [
    [new RegExp(`\\bSimuler Mon ${escapeRegExp(activeTerms.singular)}\\b`, 'g'), `Simuler ${nextSing === 'Voiture' ? 'Ma' : 'Mon'} ${nextSing}`],
    [new RegExp(`\\bSimuler Ma ${escapeRegExp(activeTerms.singular)}\\b`, 'g'), `Simuler ${nextSing === 'Voiture' ? 'Ma' : 'Mon'} ${nextSing}`],
    [new RegExp(`\\b${escapeRegExp(activeTerms.plural)}\\b`, 'g'), nextPlur],
    [new RegExp(`\\b${escapeRegExp(activeTerms.plural.toLowerCase())}\\b`, 'g'), nextPlur.toLowerCase()],
    [new RegExp(`\\b${escapeRegExp(activeTerms.singular)}\\b`, 'g'), nextSing],
    [new RegExp(`\\b${escapeRegExp(activeTerms.singular.toLowerCase())}\\b`, 'g'), nextSing.toLowerCase()],
    [new RegExp(`\\b${escapeRegExp(activeTerms.prefix)}-`, 'g'), `${nextPrefix}-`],
    [new RegExp(escapeRegExp(activeTerms.hub), 'g'), nextHub],
    [new RegExp(`\\b${escapeRegExp(activeTerms.cargo)}\\b`, 'g'), nextCargo]
  ];

  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    const parentTag = node.parentElement ? node.parentElement.tagName : '';
    if (parentTag === 'SCRIPT' || parentTag === 'STYLE' || parentTag === 'TEXTAREA') continue;
    if (!node.nodeValue || !node.nodeValue.trim()) continue;
    let updated = node.nodeValue;
    rules.forEach(([regex, replacement]) => {
      updated = updated.replace(regex, replacement);
    });
    if (updated !== node.nodeValue) node.nodeValue = updated;
  }

  document.querySelectorAll('input[placeholder]').forEach((inp) => {
    let ph = inp.getAttribute('placeholder');
    rules.forEach(([regex, replacement]) => {
      ph = ph.replace(regex, replacement);
    });
    inp.setAttribute('placeholder', ph);
  });

  // 4. Mise à jour des dépôts / stations / escales si fournis par le profil
  if (Array.isArray(profile.depots) && profile.depots.length > 0) {
    const depotTbody = document.getElementById('depot-table-body');
    if (depotTbody) {
      depotTbody.innerHTML = profile.depots.map((d) => `
        <tr class="hover:bg-slate-50 transition-colors">
          <td class="px-6 py-3"><input type="text" value="${d.id}" class="w-32 border border-slate-200 rounded-lg px-2.5 py-1.5 font-mono font-bold text-slate-700 bg-slate-50 outline-none focus:border-emerald-500"></td>
          <td class="px-6 py-3"><input type="text" value="${d.name}" class="w-48 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-700 outline-none focus:border-emerald-500"></td>
          <td class="px-6 py-3">
            <select class="border border-slate-200 rounded-lg px-2.5 py-1.5 font-bold text-indigo-700 bg-indigo-50 outline-none focus:border-emerald-500">
              <option value="3" ${Number(d.priority) === 3 ? 'selected' : ''}>P3 - Sensible</option>
              <option value="2" ${Number(d.priority) === 2 ? 'selected' : ''}>P2 - Prioritaire</option>
              <option value="1" ${Number(d.priority) === 1 ? 'selected' : ''}>P1 - Standard</option>
            </select>
          </td>
          <td class="px-6 py-3"><div class="relative w-24"><input type="number" value="${d.tolerance_min}" class="w-full border border-slate-200 rounded-lg pl-2.5 pr-6 py-1.5 outline-none focus:border-emerald-500 text-slate-900 bg-white shadow-sm"><span class="absolute right-2.5 top-2 text-slate-400 font-bold text-[10px]">min</span></div></td>
          <td class="px-6 py-3"><div class="relative w-28"><input type="number" step="0.5" value="${Number(d.penalty_per_min).toFixed(2)}" class="w-full border border-rose-200 rounded-lg pl-2.5 pr-6 py-1.5 outline-none focus:border-emerald-500 text-rose-700 font-bold bg-rose-50 shadow-sm"><span class="absolute right-2.5 top-2 text-rose-400 font-bold text-[10px]">€</span></div></td>
          <td class="px-6 py-3 text-center"><button type="button" data-action="delete-depot" class="p-1.5 text-slate-400 hover:text-rose-600 transition cursor-pointer"><i class="fa-solid fa-trash pointer-events-none"></i></button></td>
        </tr>
      `).join('');
    }

    const simDest = document.getElementById('sim-destination');
    if (simDest) {
      simDest.innerHTML = profile.depots.map((d, idx) => `
        <option value="${d.id}" data-prio="${d.priority}" data-cargo="${(profile.cargo_types && profile.cargo_types[idx]) || nextCargo}" data-sla="Tolérance : ${d.tolerance_min} min | Pénalité : ${d.penalty_per_min} €/min">${d.name}</option>
      `).join('');
    }
  }

  // 5. Redessiner immédiatement les marqueurs GPS sur les 3 cartes avec la nouvelle icône
  if (state.FLEET_MAP) {
    Object.values(state.FLEET_MAP).forEach((t) => {
      if (t.status !== 'maintenance') {
        updateTruckMarker(t);
        updateFullscreenTruckMarker(t);
      }
    });
  }
  if (Array.isArray(state.pendingArbitrations)) {
    state.pendingArbitrations.forEach((item) => updateHitlTruckMarker(item));
  }

  activeTerms = {
    singular: nextSing,
    plural: nextPlur,
    prefix: nextPrefix,
    cargo: nextCargo,
    hub: nextHub
  };
}

export async function saveDomainProfileToApi(profileObj, askPurgeConfirmation = true) {
  let purgeRequested = false;

  if (askPurgeConfirmation) {
    const existingCount = Object.keys(state.FLEET_MAP || {}).length
      + (state.pendingArbitrations || []).length
      + (state.resolvedHistory || []).length
      + (state.usageHistory || []).length;

    if (existingCount > 0) {
      purgeRequested = window.confirm(
        `Vous basculez vers "${profileObj.brand_name}".\n\n` +
        `Voulez-vous effacer l'historique et les véhicules de l'ancien métier dans la base de données et sur tous les onglets pour repartir sur une base propre ?\n\n` +
        `• OK = Oui, tout effacer et repartir à zéro\n` +
        `• Annuler = Non, conserver l'historique existant`
      );
    }
  }

  try {
    const token = await getAuthToken().catch(() => null);
    const headers = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const res = await fetch('/api/settings/domain', {
      method: 'POST',
      headers,
      body: JSON.stringify({ ...profileObj, purge_previous_data: purgeRequested })
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    if (purgeRequested) {
      resetLocalOperationalState();
    }

    applyDomainProfileToUI(data.profile || profileObj);
    fitMapToActiveDomain();

    if (purgeRequested) {
      showNotification(
        `Base purgée (${data.deleted_count || 0} élément(s)) et profil '${profileObj.brand_name}' activé.`,
        "success"
      );
    } else {
      showNotification(`Profil '${profileObj.brand_name}' activé à chaud sur toute la plateforme.`, "success");
    }
  } catch (err) {
    if (purgeRequested) {
      resetLocalOperationalState();
    }
    applyDomainProfileToUI(profileObj);
    fitMapToActiveDomain();
    showNotification(`Profil appliqué localement (API: ${err.message}).`, "warn");
  }
}

export async function initDomainController() {
  document.getElementById('btn-preset-domain-fret')?.addEventListener('click', () => saveDomainProfileToApi(DOMAIN_PRESETS.FRET, true));
  document.getElementById('btn-preset-domain-taxitour')?.addEventListener('click', () => saveDomainProfileToApi(DOMAIN_PRESETS.TAXITOUR, true));
  document.getElementById('btn-preset-domain-carvisite')?.addEventListener('click', () => saveDomainProfileToApi(DOMAIN_PRESETS.CARVISITE, true));

  document.getElementById('btn-apply-domain-profile')?.addEventListener('click', () => {
    const iconVal = document.getElementById('domain-vehicle-icon')?.value || "fa-truck";
    const travelMode = iconVal === "fa-taxi" ? "car" : (iconVal === "fa-bus" ? "bus" : "truck");
    const domainKey = iconVal === "fa-taxi" ? "TAXITOUR" : (iconVal === "fa-bus" ? "CARVISITE" : "FRET");
    const customProfile = {
      ...(state.domainProfile || DOMAIN_PRESETS.FRET),
      domain_key: domainKey,
      brand_name: document.getElementById('domain-brand-name')?.value.trim() || "Tour de Contrôle",
      vehicle_singular: document.getElementById('domain-vehicle-singular')?.value.trim() || "Camion",
      vehicle_plural: document.getElementById('domain-vehicle-plural')?.value.trim() || "Camions",
      vehicle_prefix: (document.getElementById('domain-vehicle-prefix')?.value.trim() || "TRUCK").toUpperCase(),
      vehicle_icon: iconVal,
      travel_mode: travelMode,
      cargo_label: document.getElementById('domain-cargo-label')?.value.trim() || "Fret",
      hub_label: document.getElementById('domain-hub-label')?.value.trim() || "Entrepôt / Quai",
      llm_system_prompt: document.getElementById('domain-llm-prompt')?.value.trim() || ""
    };
    saveDomainProfileToApi(customProfile, true);
  });

  try {
    const res = await fetch('/api/settings/domain');
    if (res.ok) {
      const remoteProfile = await res.json();
      applyDomainProfileToUI(remoteProfile);
    }
  } catch (e) {}
}