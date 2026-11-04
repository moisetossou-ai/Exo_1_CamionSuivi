// js/auth.js
import { state } from './state.js';
import { showNotification, formatRoleLabel } from './utils.js';

// Helper pour récupérer le bon jeton d'API (ID Token valide pour notre backend)
async function getAuthToken() {
    if (!state.msalInstance || !state.currentUser) return null;
    try {
        const clientId = state.msalInstance.config.auth.clientId;
        // CORRECTION : On demande le scope personnalisé que nous avons créé dans l'App Registration
        const tokenResponse = await state.msalInstance.acquireTokenSilent({
            scopes: [`api://${clientId}/access_as_user`],
            account: state.currentUser
        });
        // CORRECTION CRITIQUE : On force l'utilisation de l'Access Token (conçu pour l'API)
        // L'ID Token a pour audience le Frontend, ce qui provoque le 401 sur le Backend.
        return tokenResponse.accessToken;
    } catch(e) {
        console.warn("Acquisition de jeton silencieuse échouée", e);
        return null;
    }
}

export async function initAuth() {
  if (typeof msal === "undefined") {
      console.error("❌ MSAL CDN non chargé. Vérifiez votre connexion internet ou vos bloqueurs de pub.");
      return showNotification("Librairie MSAL introuvable.", "error");
  }
  
  try {
    const res = await fetch('/api/config');
    if (res.ok) {
      const brandConfig = await res.json();
      if (brandConfig.company_title && !localStorage.getItem('company_title')) localStorage.setItem('company_title', brandConfig.company_title);
      if (brandConfig.company_logo_url && !localStorage.getItem('company_logo')) localStorage.setItem('company_logo', brandConfig.company_logo_url);
      document.dispatchEvent(new Event('brandingLoaded'));
    }
  } catch (err) { 
    console.warn("Impossible de charger la configuration visuelle."); 
  }
  
  let authConfig = null;
  try {
    const response = await fetch('/api/auth-config');
    if (response.ok) {
        authConfig = await response.json();
        console.log("✅ Configuration Entra ID reçue :", authConfig);
    } else {
        console.error("❌ L'API /api/auth-config a renvoyé une erreur:", response.status);
    }
  } catch (err) {
    console.error("❌ Erreur réseau lors de l'appel à /api/auth-config :", err);
  }

  if (!authConfig || !authConfig.clientId) {
      console.error("❌ Configuration Entra ID dynamique manquante. Impossible d'initialiser MSAL.");
      updateUserUI();
      return; 
  }

  const el = document.getElementById('admin-session-clientid');
  if (el) el.innerText = authConfig.clientId;

  try {
    state.msalInstance = new msal.PublicClientApplication({
      auth: { 
          clientId: authConfig.clientId, 
          authority: authConfig.authority, 
          redirectUri: window.location.origin 
      },
      cache: { cacheLocation: "localStorage", storeAuthStateInCookie: true }
    });
    await state.msalInstance.initialize();

    const redirectResponse = await state.msalInstance.handleRedirectPromise().catch(err => {
        console.error("❌ Erreur lors du retour de redirection MSAL :", err);
    });
    
    if (redirectResponse && redirectResponse.account) {
      state.currentUser = redirectResponse.account;
      state.msalInstance.setActiveAccount(state.currentUser);
      
      await triggerBackendBootstrap();
      showNotification(`Bienvenue, ${state.currentUser.name || state.currentUser.username}`, "success");
    } else {
      const active = state.msalInstance.getActiveAccount();
      const accounts = state.msalInstance.getAllAccounts();
      state.currentUser = active || (accounts.length > 0 ? accounts[accounts.length - 1] : null);
      if (state.currentUser) {
          state.msalInstance.setActiveAccount(state.currentUser);
          await triggerBackendBootstrap();
      }
    }
  } catch (e) { 
    console.error("❌ Erreur lors de l'initialisation de MSAL :", e); 
  }
  
  updateUserUI();
}

async function triggerBackendBootstrap() {
    try {
        const token = await getAuthToken();
        if (!token) return;
        
        const res = await fetch('/api/admin/roles', {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        
        if (res.ok) {
            state.adminAuthorizedUsers = await res.json();
            document.dispatchEvent(new Event('renderAdminUsers'));
        } else {
            console.error("❌ Échec RBAC backend. Statut:", res.status);
        }
    } catch (err) {
        console.error("❌ Échec du déclenchement du bootstrap backend :", err);
    }
}

export async function handleAuthAction() {
  if (state.currentUser) {
    if (state.msalInstance) {
        await state.msalInstance.logoutPopup({ account: state.currentUser }).catch(err => console.error("❌ Erreur logout:", err));
    }
    state.currentUser = null;
    state.userRoles = [];
    updateUserUI();
    
    const dashBtn = document.querySelector('.nav-tab-btn[data-target="dashboard"]');
    if(dashBtn) dashBtn.click();
    return;
  }
  
  if (typeof msal !== "undefined" && state.msalInstance) {
    try {
      const clientId = state.msalInstance.config.auth.clientId;
      // CORRECTION : On demande le scope personnalisé que nous avons créé dans l'App Registration
      const loginResponse = await state.msalInstance.loginPopup({ scopes: [`api://${clientId}/access_as_user`], prompt: "select_account" });
      
      if (loginResponse && loginResponse.account) {
          state.currentUser = loginResponse.account;
          state.msalInstance.setActiveAccount(state.currentUser);
          await triggerBackendBootstrap();
          updateUserUI();
          showNotification(`Bienvenue, ${state.currentUser.name || state.currentUser.username}`, "success");
      }
      return;
    } catch (err) { 
        console.error("❌ Erreur MSAL Popup :", err); 
        showNotification("Erreur d'authentification (Voir console F12).", "error");
        return; 
    }
  }

  console.error("❌ MSAL non initialisé. state.msalInstance est:", state.msalInstance);
  showNotification("Erreur d'initialisation MSAL. Configuration backend introuvable.", "error");
}

export function updateUserUI() {
  const nameEl = document.getElementById('user-name');
  const badgeEl = document.getElementById('user-role-badge');
  const btnEl = document.getElementById('auth-action-btn');
  const adminNameEl = document.getElementById('admin-session-name');
  const adminEmailEl = document.getElementById('admin-session-email');
  const avatarIcon = document.getElementById('user-avatar-icon'); 

  if (!state.currentUser) {
    state.userRoles = [];
    if (nameEl) nameEl.innerText = "Non connecté";
    if (badgeEl) badgeEl.innerText = "Mode Invité";
    if (btnEl) { btnEl.innerText = "Connexion"; btnEl.className = "px-2 py-1 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-[10px] font-bold transition shadow-sm cursor-pointer"; }
    if (adminNameEl) adminNameEl.innerText = "--";
    if (adminEmailEl) adminEmailEl.innerText = "--";
    if (avatarIcon) avatarIcon.className = "fa-solid fa-question text-xl"; 
    applyRoleRestrictions(); 
    return;
  }

  const claims = state.currentUser.idTokenClaims || {};
  const claimsRoles = claims.roles || [];
  
  const userId = (claims.preferred_username || claims.upn || claims.email || claims.name || claims.sub || state.currentUser.username || "").toLowerCase();
  const dbUser = (state.adminAuthorizedUsers || []).find(u => u.identifier && u.identifier.toLowerCase() === userId);

  if (claimsRoles.length > 0) state.userRoles = claimsRoles;
  else if (dbUser && dbUser.roles && dbUser.roles.length > 0) state.userRoles = dbUser.roles;
  else state.userRoles = ["Invité - Accès Restreint"];

  if (nameEl) nameEl.innerText = state.currentUser.name || userId;
  if (badgeEl) badgeEl.innerText = formatRoleLabel(state.userRoles[0]);
  if (btnEl) { btnEl.innerText = "Déconnexion"; btnEl.className = "px-2 py-1 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-[10px] font-bold transition shadow-sm cursor-pointer"; }

  if (adminNameEl) adminNameEl.innerText = state.currentUser.name || "Utilisateur Azure";
  if (adminEmailEl) adminEmailEl.innerText = userId;

  const adminRoles = document.getElementById('admin-session-roles');
  if (adminRoles) adminRoles.innerHTML = state.userRoles.map(r => `<span class="px-2 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 font-bold">${formatRoleLabel(r)}</span>`).join('');
  
  if (avatarIcon) {
     if (hasRole("Admin.All") || hasRole("Fleet.Admin.All")) {
         avatarIcon.className = "fa-solid fa-user-tie text-xl"; 
     } else {
         avatarIcon.className = "fa-solid fa-user text-xl"; 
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

  if (editBtn) editBtn.style.display = isSuperAdmin ? "inline-block" : "none";
  if (logoBox) { logoBox.style.cursor = isSuperAdmin ? "pointer" : "default"; logoBox.title = isSuperAdmin ? "Cliquer pour configurer le logo et le titre" : ""; }
  if (titleEl) { titleEl.style.cursor = isSuperAdmin ? "pointer" : "default"; titleEl.title = isSuperAdmin ? "Cliquer pour renommer" : ""; }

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

  const wsBlock = document.getElementById('websocket-admin-block');
  if (wsBlock) {
      wsBlock.style.display = isSuperAdmin ? "block" : "none";
  }
}

export async function loadRbacUsersFromApi() {
  try {
    const token = await getAuthToken();
    const res = await fetch('/api/admin/roles', {
        headers: token ? { 'Authorization': `Bearer ${token}` } : {}
    });
    if (res.ok) {
      state.adminAuthorizedUsers = await res.json();
      document.dispatchEvent(new Event('renderAdminUsers'));
    }
  } catch (err) { console.warn("Échec récupération RBAC backend :", err); }
}

export async function assignRole(type, identifier, role) {
  if (!identifier) return showNotification(type === "GROUP" ? "Saisis un nom de groupe valide." : "Saisis une adresse email valide.", "error");

  try {
    const token = await getAuthToken();
    const res = await fetch('/api/admin/roles', {
      method: 'POST',
      headers: { 
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}`
      },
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
  const claims = state.currentUser.idTokenClaims || {};
  const activeEmail = (claims.preferred_username || claims.upn || claims.email || claims.name || claims.sub || state.currentUser.username || "").toLowerCase();
  if (activeEmail && activeEmail === identifierToRevoke.toLowerCase()) return showNotification("Action impossible : vous ne pouvez pas révoquer votre propre compte actif.", "error");

  try {
    const token = await getAuthToken();
    const res = await fetch(`/api/admin/roles/${encodeURIComponent(identifierToRevoke)}`, { 
        method: 'DELETE',
        headers: { 'Authorization': `Bearer ${token}` }
    });
    if (res.ok) {
      showNotification(`Accès révoqués pour ${identifierToRevoke}.`, "success");
      await loadRbacUsersFromApi();
      updateUserUI();
    } else showNotification("Erreur lors de la révocation en base.", "error");
  } catch (e) { showNotification("Erreur réseau vers le serveur.", "error"); }
}
