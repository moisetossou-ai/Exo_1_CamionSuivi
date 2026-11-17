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
    sla_matrix: {
      "3": { tolerance: 0, per_min: 15.0, fixed: 500.0, desc: "Ex: Flux tendu, Médical, Aéronautique" },
      "2": { tolerance: 30, per_min: 5.0, fixed: 150.0, desc: "Ex: Périssable, Retail, Grande Distri." },
      "1": { tolerance: 120, per_min: 1.5, fixed: 50.0, desc: "Ex: Matériaux, Messagerie classique" }
    },
    extra_fee: {
      threshold_min: 120,
      amount: 250.0,
      label: "Refus de quai & frais de découché"
    },
    cost_pillars: [
      {
        title: "Pénalités de retard contractuelles (per_min)",
        desc: "Indemnités facturées à la minute par le donneur d'ordre dès que le retard dépasse la franchise autorisée (0 min en flux tendu P3, 30 min en distribution P2, 120 min en messagerie P1)."
      },
      {
        title: "Forfait de réacheminement & replanification (fixed)",
        desc: "Coût administratif et opérationnel de réouverture d'un créneau de réception ou de délestage de la cargaison sur un entrepôt secondaire."
      },
      {
        title: "Rupture de chaîne du froid / arrêt de chaîne (P3 Critique)",
        desc: "En transport pharmaceutique, frigorifique ou aéronautique (Just-in-Time), tout dépassement déclenche une escalade humaine immédiate pour sauvegarder la marchandise."
      },
      {
        title: "Refus de quai & frais de découché (extra_fee à +120 min)",
        desc: "Au-delà de 2 heures de retard cumulé (trafic Azure Maps + coupure légale RSE de 45 min), l'entrepôt ferme ses quais et l'exploitant supporte un forfait d'immobilisation nuit (+250,00 €)."
      }
    ],
    worked_example: {
      title: "Exemple chiffré : TRUCK-01 — Vaccins & Produits Frais (P3) avec +50 min de retard",
      steps: [
        "Minutes facturables : 50 min − 0 min (franchise P3) = 50 min",
        "Pénalité proportionnelle : 50 min × 15,00 €/min = 750,00 €",
        "Forfait de réacheminement d'urgence : + 500,00 €"
      ],
      total: "Total calculé : 1 250,00 € (> 300,00 € seuil HITL → Escalade immédiate à l'exploitant)."
    },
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
    sla_matrix: {
      "3": { tolerance: 0, per_min: 5.0, fixed: 80.0, desc: "Ex: Transfert VIP Aéroport CDG/Orly, Gare TGV" },
      "2": { tolerance: 10, per_min: 2.5, fixed: 30.0, desc: "Ex: Berline Affaires, Navette Gare" },
      "1": { tolerance: 15, per_min: 1.0, fixed: 15.0, desc: "Ex: Course urbaine immédiate" }
    },
    extra_fee: {
      threshold_min: 60,
      amount: 60.0,
      label: "Affrètement d'un véhicule partenaire de relais"
    },
    cost_pillars: [
      {
        title: "Perte de correspondance Avion / Train TGV (P3 Sensible)",
        desc: "Sur un transfert vers Roissy-CDG, Orly ou une gare TGV, le créneau d'embarquement est incompressible. Dépasser la tolérance expose la centrale à des frais de dédommagement contractuel auprès des entreprises, hôtels partenaires ou conciergeries VIP."
      },
      {
        title: "Frais de réallocation & approche à vide (fixed)",
        desc: "Lorsqu'un véhicule est immobilisé dans un bouchon (périphérique, travaux voirie), le régulateur doit réaffecter la course en urgence à une autre voiture libre à proximité, entraînant la perte de la course initiale et le coût d'approche à vide du second chauffeur."
      },
      {
        title: "Geste commercial & pénalité d'attente client (per_min)",
        desc: "Au-delà de la franchise d'approche (0 min en VIP, 10 min en Affaires, 15 min en Urbain), chaque minute de retard supplémentaire déclenche une remise tarifaire proportionnelle facturée à l'exploitant."
      },
      {
        title: "Affrètement d'un véhicule partenaire de relais (extra_fee à +60 min)",
        desc: "Si une crevaison, une panne mécanique ou un blocage majeur dépasse 60 minutes, la centrale doit sous-traiter la prise en charge à un partenaire externe au tarif d'urgence (+60,00 €)."
      }
    ],
    worked_example: {
      title: "Exemple chiffré : TAXI-01 — Transfert VIP Aéroport Paris-CDG (P3) avec +50 min de retard",
      steps: [
        "Minutes facturables : 50 min − 0 min (franchise P3) = 50 min",
        "Pénalité proportionnelle : 50 min × 5,00 €/min = 250,00 €",
        "Forfait de réallocation d'urgence : + 80,00 €"
      ],
      total: "Total calculé : 330,00 € (> 300,00 € seuil HITL → Escalade au régulateur pour valider l'envoi d'une berline VIP de relais)."
    },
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
    sla_matrix: {
      "3": { tolerance: 5, per_min: 8.0, fixed: 120.0, desc: "Ex: Monuments horodatés (Tour Eiffel, Louvre)" },
      "2": { tolerance: 15, per_min: 4.0, fixed: 60.0, desc: "Ex: Excursion avec guide-conférencier" },
      "1": { tolerance: 30, per_min: 2.0, fixed: 30.0, desc: "Ex: Circuit panoramique urbain (Hop-On / Hop-Off)" }
    },
    extra_fee: {
      threshold_min: 90,
      amount: 180.0,
      label: "Mobilisation d'un autocar de relais"
    },
    cost_pillars: [
      {
        title: "Perte de créneau horodaté monument / musée (P3 Sensible)",
        desc: "Une entrée de groupe réservée (Tour Eiffel, Musée du Louvre, Cité du Vin, Mucem) a une fenêtre stricte. Dépasser cette tolérance oblige à racheter des billets ou à payer des frais de replanification."
      },
      {
        title: "Dépassement de forfait stationnement autocar (PASS Autocar / FPS)",
        desc: "Les emplacements de dépose/reprise en zone centrale (arrondissements 1 à 11 et Étoile à Paris) sont limités dans le temps, avec un Forfait de Post-Stationnement (FPS « car ») pouvant atteindre 297 € en cas de dépassement non couvert."
      },
      {
        title: "Dédommagement commercial passagers (B2C / Tour-Opérateur)",
        desc: "Remboursement partiel des billets (15 % à 30 %) ou émission de bons d'achat lorsqu'une escale majeure du circuit est annulée ou fortement écourtée."
      },
      {
        title: "Mobilisation d'un autocar de relais (extra_fee à +90 min)",
        desc: "Si une panne, une climatisation HS ou la coupure légale RSE de 45 min bloque le car au-delà du seuil critique (90 min), l'exploitant doit envoyer un autocar de remplacement (+180,00 €)."
      }
    ],
    worked_example: {
      title: "Exemple chiffré : BUS-01 — Paris Circuit Royal / Tour Eiffel (P3) avec +35 min de retard",
      steps: [
        "Minutes facturables : 35 min − 5 min (franchise P3) = 30 min",
        "Pénalité proportionnelle : 30 min × 8,00 €/min = 240,00 €",
        "Forfait de réorganisation d'escale / rebooking : + 120,00 €"
      ],
      total: "Total calculé : 360,00 € (> 300,00 € seuil HITL → Escalade au régulateur pour arbitrer le shunt d'une escale ou le remboursement passagers)."
    },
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

export function readCurrentSlaMatrixFromUI() {
  const readNum = (id, fallback) => {
    const el = document.getElementById(id);
    if (!el) return fallback;
    const val = parseFloat(el.value);
    return Number.isFinite(val) ? val : fallback;
  };
  return {
    "3": {
      tolerance: readNum('rule-tol-p3', 0),
      per_min: readNum('rule-min-p3', 15.0),
      fixed: readNum('rule-fix-p3', 500.0),
      desc: document.getElementById('rule-desc-p3')?.innerText || ""
    },
    "2": {
      tolerance: readNum('rule-tol-p2', 30),
      per_min: readNum('rule-min-p2', 5.0),
      fixed: readNum('rule-fix-p2', 150.0),
      desc: document.getElementById('rule-desc-p2')?.innerText || ""
    },
    "1": {
      tolerance: readNum('rule-tol-p1', 120),
      per_min: readNum('rule-min-p1', 1.5),
      fixed: readNum('rule-fix-p1', 50.0),
      desc: document.getElementById('rule-desc-p1')?.innerText || ""
    }
  };
}

function renderDomainSlaExplanation(preset) {
  const card = document.getElementById('domain-sla-explanation-card');
  if (!card || !preset) return;

  const pillars = Array.isArray(preset.cost_pillars) ? preset.cost_pillars : [];
  const example = preset.worked_example || null;
  const extra = preset.extra_fee || { threshold_min: 120, amount: 250, label: "Surcoût critique" };

  card.innerHTML = `
    <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-indigo-100 pb-3">
      <div class="flex items-center gap-3">
        <div class="w-9 h-9 rounded-xl bg-indigo-50 border border-indigo-200 flex items-center justify-center text-indigo-700 shrink-0">
          <i class="fa-solid ${preset.vehicle_icon || 'fa-scale-balanced'}"></i>
        </div>
        <div>
          <h3 class="font-bold text-slate-900 text-sm">Règles Métier &amp; Méthode de Calcul des Pénalités (${preset.brand_name})</h3>
          <p class="text-[11px] text-slate-500">Comprendre comment l'Agent FinOps chiffre chaque retard et déclenche l'arbitrage humain (HITL).</p>
        </div>
      </div>
      <span class="px-3 py-1 rounded-full bg-indigo-50 text-indigo-800 border border-indigo-200 font-mono font-bold text-[10px] shrink-0">
        Surcoût critique : +${Number(extra.amount).toFixed(0)} € dès +${extra.threshold_min} min
      </span>
    </div>

    <div class="p-3 rounded-xl bg-slate-900 text-cyan-200 font-mono text-xs flex flex-wrap items-center justify-between gap-2">
      <span><strong class="text-white">Formule SLA :</strong> Coût = max(0, Retard_Total − Franchise) × Tarif_Minute + Forfait + Surcoût_Critique</span>
      <span class="text-[10px] text-amber-300">Escalade HITL si Coût &gt; Seuil HITL (300 €)</span>
    </div>

    <div class="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
      ${pillars.map((p, idx) => `
        <div class="p-3.5 rounded-xl bg-slate-50 border border-slate-200/90 space-y-1">
          <div class="font-bold text-slate-900 flex items-center gap-2">
            <span class="w-5 h-5 rounded-full bg-indigo-600 text-white font-mono text-[10px] flex items-center justify-center shrink-0">${idx + 1}</span>
            <span>${p.title}</span>
          </div>
          <p class="text-slate-600 leading-relaxed pl-7">${p.desc}</p>
        </div>
      `).join('')}
    </div>

    ${example ? `
      <div class="p-4 rounded-xl bg-amber-50/70 border border-amber-200 space-y-2 text-xs">
        <div class="font-bold text-amber-950 flex items-center gap-2">
          <i class="fa-solid fa-calculator text-amber-600"></i>
          <span>${example.title}</span>
        </div>
        <ol class="list-decimal list-inside space-y-1 text-slate-700 font-mono text-[11px] pl-1">
          ${example.steps.map(s => `<li>${s}</li>`).join('')}
        </ol>
        <div class="pt-1 border-t border-amber-200/80 font-bold text-rose-700">
          ${example.total}
        </div>
      </div>
    ` : ''}
  `;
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

function updateActiveDomainIndicators(domainKey, preset) {
  const key = String(domainKey || "FRET").toUpperCase();
  const icon = (preset && preset.vehicle_icon) || "fa-truck";

  const themes = {
    FRET: {
      shortLabel: "FRET",
      fullLabel: "MÉTIER : FRET (CAMIONS)",
      badgeClass: "bg-cyan-50 text-cyan-800 border-cyan-200",
      topClass: "bg-cyan-50 border-cyan-200 text-cyan-900",
      activeBtnId: "btn-preset-domain-fret",
      activeBtnClass: "px-3 py-1.5 rounded-xl bg-cyan-600 text-white border-2 border-cyan-700 font-extrabold shadow-md ring-2 ring-cyan-200 transition cursor-pointer flex items-center gap-1.5"
    },
    TAXITOUR: {
      shortLabel: "TAXITOUR",
      fullLabel: "MÉTIER : TAXITOUR (VOITURES)",
      badgeClass: "bg-amber-50 text-amber-800 border-amber-300",
      topClass: "bg-amber-50 border-amber-300 text-amber-950",
      activeBtnId: "btn-preset-domain-taxitour",
      activeBtnClass: "px-3 py-1.5 rounded-xl bg-amber-500 text-white border-2 border-amber-600 font-extrabold shadow-md ring-2 ring-amber-200 transition cursor-pointer flex items-center gap-1.5"
    },
    CARVISITE: {
      shortLabel: "CARVISITE",
      fullLabel: "MÉTIER : CARVISITE (CARS)",
      badgeClass: "bg-indigo-50 text-indigo-800 border-indigo-300",
      topClass: "bg-indigo-50 border-indigo-300 text-indigo-950",
      activeBtnId: "btn-preset-domain-carvisite",
      activeBtnClass: "px-3 py-1.5 rounded-xl bg-indigo-600 text-white border-2 border-indigo-700 font-extrabold shadow-md ring-2 ring-indigo-200 transition cursor-pointer flex items-center gap-1.5"
    }
  };

  const cfg = themes[key] || themes.FRET;

  const sideBadge = document.getElementById("sidebar-active-domain-badge");
  if (sideBadge) {
    sideBadge.innerText = cfg.shortLabel;
    sideBadge.className = `inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-mono font-bold border ${cfg.badgeClass}`;
  }

  const topBadge = document.getElementById("topbar-active-domain-badge");
  const topIcon = document.getElementById("topbar-active-domain-icon");
  const topLabel = document.getElementById("topbar-active-domain-label");
  if (topBadge) topBadge.className = `inline-flex items-center gap-2 px-3 py-1 rounded-xl border font-mono font-bold text-[11px] shrink-0 ${cfg.topClass}`;
  if (topIcon) topIcon.className = `fa-solid ${icon}`;
  if (topLabel) topLabel.innerText = cfg.fullLabel;

  const buttonsMeta = [
    { id: "btn-preset-domain-fret", icon: "fa-truck", iconColor: "text-cyan-700", label: "Mode Fret (Camions)", inactive: "px-3 py-1.5 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 border border-slate-300 font-bold transition cursor-pointer flex items-center gap-1.5 opacity-75 hover:opacity-100" },
    { id: "btn-preset-domain-taxitour", icon: "fa-taxi", iconColor: "text-amber-600", label: "Mode TaxiTour (Voitures)", inactive: "px-3 py-1.5 rounded-xl bg-amber-50 hover:bg-amber-100 text-amber-900 border border-amber-300 font-bold transition cursor-pointer flex items-center gap-1.5 opacity-75 hover:opacity-100" },
    { id: "btn-preset-domain-carvisite", icon: "fa-bus", iconColor: "text-indigo-600", label: "Mode CarVisite (Tours Villes)", inactive: "px-3 py-1.5 rounded-xl bg-indigo-50 hover:bg-indigo-100 text-indigo-900 border border-indigo-300 font-bold transition cursor-pointer flex items-center gap-1.5 opacity-75 hover:opacity-100" }
  ];

  buttonsMeta.forEach((b) => {
    const btn = document.getElementById(b.id);
    if (!btn) return;
    if (b.id === cfg.activeBtnId) {
      btn.className = cfg.activeBtnClass;
      btn.innerHTML = `<i class="fa-solid ${b.icon}"></i> <span>${b.label}</span> <span class="ml-1 px-1.5 py-0.2 rounded bg-white/25 text-[10px]">✓ Actif</span>`;
    } else {
      btn.className = b.inactive;
      btn.innerHTML = `<i class="fa-solid ${b.icon} ${b.iconColor}"></i> <span>${b.label}</span>`;
    }
  });
}

export function applyDomainProfileToUI(profile) {
  if (!profile) return;
  const domainKey = String(profile.domain_key || "FRET").toUpperCase();
  const basePreset = DOMAIN_PRESETS[domainKey] || DOMAIN_PRESETS.FRET;
  const enrichedProfile = {
    ...basePreset,
    ...profile,
    sla_matrix: (profile.sla_matrix && Object.keys(profile.sla_matrix).length > 0)
      ? profile.sla_matrix
      : basePreset.sla_matrix,
    cost_pillars: (Array.isArray(profile.cost_pillars) && profile.cost_pillars.length > 0)
      ? profile.cost_pillars
      : basePreset.cost_pillars,
    worked_example: profile.worked_example || basePreset.worked_example,
    extra_fee: profile.extra_fee || basePreset.extra_fee
  };
  state.domainProfile = enrichedProfile;

  const nextSing = (enrichedProfile.vehicle_singular || "Camion").trim();
  const nextPlur = (enrichedProfile.vehicle_plural || "Camions").trim();
  const nextPrefix = (enrichedProfile.vehicle_prefix || "TRUCK").trim().toUpperCase();
  const nextIcon = enrichedProfile.vehicle_icon || "fa-truck";
  const nextCargo = (enrichedProfile.cargo_label || "Fret").trim();
  const nextHub = (enrichedProfile.hub_label || "Entrepôt / Quai").trim();

  // 1. Titre principal & formulaire
  const titleEl = document.getElementById('company-title');
  if (titleEl && enrichedProfile.brand_name) {
    titleEl.innerText = enrichedProfile.brand_name;
    document.title = `${enrichedProfile.brand_name} - Supervision Temps Réel`;
  }

  const brandInput = document.getElementById('domain-brand-name');
  if (brandInput && enrichedProfile.brand_name) brandInput.value = enrichedProfile.brand_name;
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
  if (promptInput && enrichedProfile.llm_system_prompt) promptInput.value = enrichedProfile.llm_system_prompt;

  // 2. Mise à jour des champs de la Matrice de Pénalités SLA (P3, P2, P1) & fiche explicative
  const sla = enrichedProfile.sla_matrix || {};
  ["3", "2", "1"].forEach((prio) => {
    const row = sla[prio] || basePreset.sla_matrix[prio];
    if (!row) return;
    const tolEl = document.getElementById(`rule-tol-p${prio}`);
    const minEl = document.getElementById(`rule-min-p${prio}`);
    const fixEl = document.getElementById(`rule-fix-p${prio}`);
    const descEl = document.getElementById(`rule-desc-p${prio}`);
    if (tolEl && row.tolerance !== undefined) tolEl.value = row.tolerance;
    if (minEl && row.per_min !== undefined) minEl.value = Number(row.per_min).toFixed(2);
    if (fixEl && row.fixed !== undefined) fixEl.value = Number(row.fixed).toFixed(2);
    if (descEl && (row.desc || basePreset.sla_matrix[prio]?.desc)) {
      descEl.innerText = row.desc || basePreset.sla_matrix[prio].desc;
    }
  });

  renderDomainSlaExplanation(enrichedProfile);
  updateActiveDomainIndicators(domainKey, enrichedProfile);

  // 3. Mise à jour des icônes véhicules dans le DOM
  document.querySelectorAll('i.fa-truck, i.fa-taxi, i.fa-bus').forEach((el) => {
    el.classList.remove('fa-truck', 'fa-taxi', 'fa-bus');
    el.classList.add(nextIcon);
  });

  // 4. Remplacement bidirectionnel basé sur les termes actifs précédents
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
    if (node.parentElement && (node.parentElement.closest('#domain-sla-explanation-card') || node.parentElement.closest('#modal-domain-switch') || node.parentElement.closest('[data-no-domain-replace]'))) continue;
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

  // 5. Mise à jour des dépôts / stations / escales si fournis par le profil
  if (Array.isArray(enrichedProfile.depots) && enrichedProfile.depots.length > 0) {
    const depotTbody = document.getElementById('depot-table-body');
    if (depotTbody) {
      depotTbody.innerHTML = enrichedProfile.depots.map((d) => `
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
      simDest.innerHTML = enrichedProfile.depots.map((d, idx) => `
        <option value="${d.id}" data-prio="${d.priority}" data-cargo="${(enrichedProfile.cargo_types && enrichedProfile.cargo_types[idx]) || nextCargo}" data-sla="Tolérance : ${d.tolerance_min} min | Pénalité : ${d.penalty_per_min} €/min">${d.name}</option>
      `).join('');
    }
  }

  // 6. Redessiner immédiatement les marqueurs GPS sur les 3 cartes avec la nouvelle icône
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

function openDomainSwitchModal(profileObj, counts) {
  return new Promise((resolve) => {
    const modal = document.getElementById('modal-domain-switch');
    if (!modal) {
      resolve('purge');
      return;
    }

    const titleEl = document.getElementById('modal-domain-title');
    const iconEl = document.getElementById('modal-domain-icon');
    const fleetEl = document.getElementById('modal-domain-count-fleet');
    const hitlEl = document.getElementById('modal-domain-count-hitl');
    const histEl = document.getElementById('modal-domain-count-hist');

    if (titleEl) titleEl.innerText = profileObj.brand_name || 'Nouveau Profil';
    if (iconEl) iconEl.className = `fa-solid ${profileObj.vehicle_icon || 'fa-truck'}`;
    if (fleetEl) fleetEl.innerText = String(counts.fleet);
    if (hitlEl) hitlEl.innerText = String(counts.hitl);
    if (histEl) histEl.innerText = String(counts.history);

    const btnPurge = document.getElementById('btn-domain-modal-purge');
    const btnKeep = document.getElementById('btn-domain-modal-keep');
    const btnCancel = document.getElementById('btn-domain-modal-cancel');
    const btnClose = document.getElementById('btn-domain-modal-close');

    const cleanup = (choice) => {
      modal.classList.add('hidden');
      btnPurge?.removeEventListener('click', onPurge);
      btnKeep?.removeEventListener('click', onKeep);
      btnCancel?.removeEventListener('click', onCancel);
      btnClose?.removeEventListener('click', onCancel);
      modal.removeEventListener('click', onBackdrop);
      document.removeEventListener('keydown', onKeydown);
      resolve(choice);
    };

    const onPurge = () => cleanup('purge');
    const onKeep = () => cleanup('keep');
    const onCancel = () => cleanup('cancel');
    const onBackdrop = (e) => { if (e.target === modal) cleanup('cancel'); };
    const onKeydown = (e) => { if (e.key === 'Escape') cleanup('cancel'); };

    btnPurge?.addEventListener('click', onPurge);
    btnKeep?.addEventListener('click', onKeep);
    btnCancel?.addEventListener('click', onCancel);
    btnClose?.addEventListener('click', onCancel);
    modal.addEventListener('click', onBackdrop);
    document.addEventListener('keydown', onKeydown);

    modal.classList.remove('hidden');
  });
}

export async function saveDomainProfileToApi(profileObj, askPurgeConfirmation = true) {
  let purgeRequested = false;

  if (askPurgeConfirmation) {
    const fleetCount = Object.keys(state.FLEET_MAP || {}).length;
    const hitlCount = (state.pendingArbitrations || []).length;
    const historyCount = (state.resolvedHistory || []).length + (state.usageHistory || []).length;

    if (fleetCount + hitlCount + historyCount > 0) {
      const userChoice = await openDomainSwitchModal(profileObj, {
        fleet: fleetCount,
        hitl: hitlCount,
        history: historyCount
      });
      if (userChoice === 'cancel') return;
      purgeRequested = (userChoice === 'purge');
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
  renderDomainSlaExplanation(DOMAIN_PRESETS.FRET);

  document.getElementById('btn-preset-domain-fret')?.addEventListener('click', () => saveDomainProfileToApi(DOMAIN_PRESETS.FRET, true));
  document.getElementById('btn-preset-domain-taxitour')?.addEventListener('click', () => saveDomainProfileToApi(DOMAIN_PRESETS.TAXITOUR, true));
  document.getElementById('btn-preset-domain-carvisite')?.addEventListener('click', () => saveDomainProfileToApi(DOMAIN_PRESETS.CARVISITE, true));

  document.getElementById('btn-apply-domain-profile')?.addEventListener('click', () => {
    const iconVal = document.getElementById('domain-vehicle-icon')?.value || "fa-truck";
    const travelMode = iconVal === "fa-taxi" ? "car" : (iconVal === "fa-bus" ? "bus" : "truck");
    const domainKey = iconVal === "fa-taxi" ? "TAXITOUR" : (iconVal === "fa-bus" ? "CARVISITE" : "FRET");
    const basePreset = DOMAIN_PRESETS[domainKey] || DOMAIN_PRESETS.FRET;
    const customProfile = {
      ...(state.domainProfile || basePreset),
      domain_key: domainKey,
      brand_name: document.getElementById('domain-brand-name')?.value.trim() || "Tour de Contrôle",
      vehicle_singular: document.getElementById('domain-vehicle-singular')?.value.trim() || "Camion",
      vehicle_plural: document.getElementById('domain-vehicle-plural')?.value.trim() || "Camions",
      vehicle_prefix: (document.getElementById('domain-vehicle-prefix')?.value.trim() || "TRUCK").toUpperCase(),
      vehicle_icon: iconVal,
      travel_mode: travelMode,
      cargo_label: document.getElementById('domain-cargo-label')?.value.trim() || "Fret",
      hub_label: document.getElementById('domain-hub-label')?.value.trim() || "Entrepôt / Quai",
      sla_matrix: readCurrentSlaMatrixFromUI(),
      llm_system_prompt: document.getElementById('domain-llm-prompt')?.value.trim() || ""
    };
    saveDomainProfileToApi(customProfile, false);
  });

  try {
    const res = await fetch('/api/settings/domain');
    if (res.ok) {
      const remoteProfile = await res.json();
      applyDomainProfileToUI(remoteProfile);
    }
  } catch (e) {}
}