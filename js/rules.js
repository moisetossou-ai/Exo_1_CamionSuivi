// js/rules.js
import { state } from './state.js';
import { showNotification } from './utils.js';

export function initRules() {
  const btnSave = document.getElementById('btn-save-rules');
  if (btnSave) {
    btnSave.addEventListener('click', saveRulesConfig);
  }
  loadRulesConfig();
}

function loadRulesConfig() {
  const rules = JSON.parse(localStorage.getItem('business_rules_matrix')) || {
    p3: { tol: 0, min: 15.00, fix: 500.00 },
    p2: { tol: 30, min: 5.00, fix: 150.00 },
    p1: { tol: 120, min: 1.50, fix: 50.00 },
    hitlThreshold: 300.00,
    refusalThreshold: 120,
    overnightFee: 250.00
  };
  
  const priorities = ['p3', 'p2', 'p1'];
  priorities.forEach(p => {
    if(document.getElementById(`rule-tol-${p}`)) document.getElementById(`rule-tol-${p}`).value = rules[p].tol;
    if(document.getElementById(`rule-min-${p}`)) document.getElementById(`rule-min-${p}`).value = rules[p].min;
    if(document.getElementById(`rule-fix-${p}`)) document.getElementById(`rule-fix-${p}`).value = rules[p].fix;
  });

  if(document.getElementById('rule-hitl-threshold')) document.getElementById('rule-hitl-threshold').value = rules.hitlThreshold;
  if(document.getElementById('rule-refus-seuil')) document.getElementById('rule-refus-seuil').value = rules.refusalThreshold;
  if(document.getElementById('rule-decouche-cost')) document.getElementById('rule-decouche-cost').value = rules.overnightFee;
}

function saveRulesConfig() {
  const rules = {
    p3: {
      tol: parseInt(document.getElementById('rule-tol-p3')?.value || 0),
      min: parseFloat(document.getElementById('rule-min-p3')?.value || 0),
      fix: parseFloat(document.getElementById('rule-fix-p3')?.value || 0)
    },
    p2: {
      tol: parseInt(document.getElementById('rule-tol-p2')?.value || 30),
      min: parseFloat(document.getElementById('rule-min-p2')?.value || 5),
      fix: parseFloat(document.getElementById('rule-fix-p2')?.value || 150)
    },
    p1: {
      tol: parseInt(document.getElementById('rule-tol-p1')?.value || 120),
      min: parseFloat(document.getElementById('rule-min-p1')?.value || 1.5),
      fix: parseFloat(document.getElementById('rule-fix-p1')?.value || 50)
    },
    hitlThreshold: parseFloat(document.getElementById('rule-hitl-threshold')?.value || 300),
    refusalThreshold: parseInt(document.getElementById('rule-refus-seuil')?.value || 120),
    overnightFee: parseFloat(document.getElementById('rule-decouche-cost')?.value || 250)
  };
  
  localStorage.setItem('business_rules_matrix', JSON.stringify(rules));
  
  const btn = document.getElementById('btn-save-rules');
  const originalHtml = btn.innerHTML;
  btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin mr-1.5"></i> Déploiement...';
  
  setTimeout(() => {
      btn.innerHTML = originalHtml;
      showNotification("Matrice SLA et règles de refus déployées avec succès.", "success");
  }, 600);
}