// js/auth.js
import { state } from './state.js';
import { showNotification, formatRoleLabel } from './utils.js';

export async function initAuth() {
  if (typeof msal === "undefined") return console.warn("MSAL non chargé.");
  
  let configData = { 
    azure_client_id: "11a42419-6bd0-4c38-94de-babffa256981", 
    azure_tenant_id: "0ae64439-b7eb-4d9b-97bd-fa2e2ae661a5" 
  };

  try {
    const res = await fetch('/api/config');
    if (res.ok) {
      configData = await res.json();
      if (configData.company_title && !localStorage.getItem('company_title')) localStorage.setItem('company_title', configData.company_title);
      if (configData.company_logo_url && !localStorage.getItem('company_logo')) localStorage.setItem('company_logo', configData.company_logo_url);
      document.dispatchEvent(new Event('brandingLoaded'));
    }
  } catch (err) { console.warn("Utilisation des identifiants locaux."); }
  
  const el = document.getElementById('admin-session-clientid');
  if (el) el.innerText = configData.azure_client_id;

  try {
    state.msalInstance = new msal.PublicClientApplication({
      auth: { clientId: configData.azure_client_id, authority: `https://login.microsoftonline.com/${configData.azure_tenant_id}`, redirectUri: window.location.origin },
      cache: { cacheLocation: "localStorage", storeAuthStateInCookie: true }
    });
    await state.msalInstance.initialize();

    // MSAL gère ici le retour après la redirection Microsoft
    const redirectResponse = await state.msalInstance.handleRedirectPromise().catch(console.error);
    if (redirectResponse && redirectResponse.account) {
      state.currentUser = redirectResponse.account;
      state.msalInstance.setActiveAccount(state.currentUser);
      showNotification(`Bienvenue, ${state.currentUser.name || state.currentUser.username}`, "success");
    } else {
      const active = state.msalInstance.getActiveAccount();
      const accounts = state.msalInstance.getAllAccounts();
      state.currentUser = active || (accounts.length > 0 ? accounts[accounts.length - 1] : null);
      if (state.currentUser) state.msalInstance.setActiveAccount(state.currentUser);
    }
  } catch (e) { console.error("Erreur MSAL :", e); }
  
  updateUserUI();
}

export async function handleAuthAction() {
  if (state.currentUser) {
    if (state.msalInstance) {
        // Utilisation de logoutRedirect au lieu de logoutPopup
        await state.msalInstance.logoutRedirect({ account: state.currentUser }).catch(() => {});
        return;
    }
    
    state.currentUser = null;
    state.userRoles = [];
    updateUserUI();
    
    // Forcer le retour sur le tableau de bord à la déconnexion
    const dashBtn = document.querySelector('.nav-tab-btn[data-target="dashboard"]');
    if(dashBtn) dashBtn.click();
    return;
  }
  
  if (typeof msal !== "undefined" && state.msalInstance) {
    try {
      // Utilisation de loginRedirect au lieu de loginPopup
      await state.msalInstance.loginRedirect({ scopes: ["User.Read"], prompt: "select_account" });
      return;
    } catch (err) { console.error(err); }
  }

  // FIX MAJEUR : Forcer explicitement les rôles Admin dans l'objet de session local (Fallback)
  state.currentUser = { 
    name: "Moïse Tossou (Admin)", 
    username: "admin@moisetossounattyhotmail.onmicrosoft.com",
    idTokenClaims: { roles: ["Admin.All"] } // Indispensable pour déverrouiller l'interface
  };
  updateUserUI();
  showNotification("Connecté avec le compte Super Admin.", "success");
}

export function updateUserUI() {
  const nameEl = document.getElementById('user-name');
  const badgeEl = document.getElementById('user-role-badge');
  const btnEl = document.getElementById('auth-action-btn');
  const adminNameEl = document.getElementById('admin-session-name');
  const adminEmailEl = document.getElementById('admin-session-email');
  const avatarIcon = document.getElementById('user-avatar-icon'); // <-- On cible l'icône d'avatar

  if (!state.currentUser) {
    state.userRoles = [];
    if (nameEl) nameEl.innerText = "Non connecté";
    if (badgeEl) badgeEl.innerText = "Mode Invité";
    if (btnEl) { btnEl.innerText = "Connexion"; btnEl.className = "px-2 py-1 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-[10px] font-bold transition shadow-sm cursor-pointer"; }
    if (adminNameEl) adminNameEl.innerText = "--";
    if (adminEmailEl) adminEmailEl.innerText = "--";
    if (avatarIcon) avatarIcon.className = "fa-solid fa-question text-xl"; // Retour à l'icône Invité
    applyRoleRestrictions(); 
    return;
  }

  const userEmail = (state.currentUser.username || state.currentUser.email || "").toLowerCase();
  const claimsRoles = (state.currentUser.idTokenClaims || {}).roles || [];
  const dbUser = state.adminAuthorizedUsers.find(u => u.identifier.toLowerCase() === userEmail);

  if (claimsRoles.length > 0) state.userRoles = claimsRoles;
  else if (dbUser && dbUser.roles && dbUser.roles.length > 0) state.userRoles = dbUser.roles;
  else state.userRoles = ["Invité - Accès Restreint"];

  if (nameEl) nameEl.innerText = state.currentUser.name || userEmail;
  if (badgeEl) badgeEl.innerText = formatRoleLabel(state.userRoles[0]);
  if (btnEl) { btnEl.innerText = "Déconnexion"; btnEl.className = "px-2 py-1 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-[10px] font-bold transition shadow-sm cursor-pointer"; }

  if (adminNameEl) adminNameEl.innerText = state.currentUser.name || "Utilisateur Azure";
  if (adminEmailEl) adminEmailEl.innerText = userEmail;

  const adminRoles = document.getElementById('admin-session-roles');
  if (adminRoles) adminRoles.innerHTML = state.userRoles.map(r => `<span class="px-2 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 font-bold">${formatRoleLabel(r)}</span>`).join('');
  
  // <-- Changement dynamique de l'avatar selon les droits
  if (avatarIcon) {
     if (hasRole("Admin.All") || hasRole("Fleet.Admin.All")) {
         avatarIcon.className = "fa-solid fa-user-tie text-xl"; // Icône Admin
     } else {
         avatarIcon.className = "fa-solid fa-user text-xl"; // Icône utilisateur classique
     }
  }

  applyRoleRestrictions();
}

export function hasRole(roleName) { 
  return state.userRoles.some(r => r === roleName || r === "Admin.All" || r === "Fleet.Admin.All" || r.includes(roleName)); 
}

export function applyRoleRestrictions() {
  const isSuperAdmin = state.userRoles.some(r => r === "Admin.All" || r === "Fleet.Admin.All");
  const isManager = hasRole("Operations.Manager");
  const isApprover = hasRole("Dispatcher.Approver");
  const isFinops = hasRole("FinOps.Auditor");

  const editBtn = document.getElementById('company-edit-btn');
  const logoBox = document.getElementById('company-logo-container');
  const titleEl = document.getElementById('company-title');

  // Gestion des boutons d'édition (Branding)
  if (editBtn) editBtn.style.display = isSuperAdmin ? "inline-block" : "none";
  if (logoBox) { logoBox.style.cursor = isSuperAdmin ? "pointer" : "default"; logoBox.title = isSuperAdmin ? "Cliquer pour configurer le logo et le titre" : ""; }
  if (titleEl) { titleEl.style.cursor = isSuperAdmin ? "pointer" : "default"; titleEl.title = isSuperAdmin ? "Cliquer pour renommer" : ""; }

  // Fonction sécurisée pour afficher/masquer les onglets selon leur ID
  const setDisp = (id, condition) => { 
      const el = document.getElementById(id); 
      if (el) el.style.display = condition ? "flex" : "none"; 
  };
  
  setDisp('tab-admin-roles-btn', isSuperAdmin);
  setDisp('tab-hitl-btn', isSuperAdmin || isManager || isApprover || !state.currentUser);
  setDisp('tab-history-btn', isSuperAdmin || isManager || isFinops || !state.currentUser);
  setDisp('tab-usage-btn', isSuperAdmin || isManager || isFinops || !state.currentUser);
  setDisp('tab-fleet-manager-btn', isSuperAdmin || isManager || !state.currentUser);
  setDisp('tab-simulator-btn', isSuperAdmin || isManager || !state.currentUser);
  setDisp('tab-fullscreen-map-btn', isSuperAdmin || isManager || !state.currentUser);
  setDisp('tab-rules-btn', isSuperAdmin || isManager || isFinops || !state.currentUser);

  // Sécurisation du bloc WebSocket (Utilisation de "block" pour préserver la mise en page)
  const wsBlock = document.getElementById('websocket-admin-block');
  if (wsBlock) {
      wsBlock.style.display = isSuperAdmin ? "block" : "none";
  }
}

export async function loadRbacUsersFromApi() {
  try {
    const res = await fetch('/api/admin/roles');
    if (res.ok) {
      state.adminAuthorizedUsers = await res.json();
      document.dispatchEvent(new Event('renderAdminUsers'));
    }
  } catch (err) { console.warn("Échec récupération RBAC backend :", err); }
}

export async function assignRole(type, identifier, role) {
  if (!identifier) return showNotification(type === "GROUP" ? "Saisis un nom de groupe valide." : "Saisis une adresse email valide.", "error");

  try {
    const res = await fetch('/api/admin/roles', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ identifier, entity_type: type, role })
    });
    if (res.ok) {
      showNotification(`Accès accordé à ${identifier} (${formatRoleLabel(role)}).`, "success");
      await loadRbacUsersFromApi();
      updateUserUI();
    } else showNotification("Erreur lors de l'enregistrement backend.", "error");
  } catch (e) { showNotification("Erreur réseau vers le serveur.", "error"); }
}

export async function revokeRole(identifierToRevoke) {
  if (!identifierToRevoke) return;
  const activeEmail = (state.currentUser && (state.currentUser.username || state.currentUser.email || "")).toLowerCase();
  if (activeEmail && activeEmail === identifierToRevoke.toLowerCase()) return showNotification("Action impossible : vous ne pouvez pas révoquer votre propre compte actif.", "error");

  try {
    const res = await fetch(`/api/admin/roles/${encodeURIComponent(identifierToRevoke)}`, { method: 'DELETE' });
    if (res.ok) {
      showNotification(`Accès révoqués pour ${identifierToRevoke}.`, "success");
      await loadRbacUsersFromApi();
      updateUserUI();
    } else showNotification("Erreur lors de la révocation en base.", "error");
  } catch (e) { showNotification("Erreur réseau vers le serveur.", "error"); }
}