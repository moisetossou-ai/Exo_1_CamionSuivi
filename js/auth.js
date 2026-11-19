// js/auth.js
import { state } from './state.js';
import { showNotification, formatRoleLabel } from './utils.js';

let authInitPromise = null;

function clearStaleMsalInteractions(clientId = "") {
  try {
    [window.localStorage, window.sessionStorage].forEach((store) => {
      if (!store) return;
      const keysToRemove = [];
      for (let i = 0; i < store.length; i++) {
        const k = store.key(i);
        if (!k) continue;
        if (
          k.includes("interaction.status") ||
          k.includes("request.params") ||
          (clientId && k.includes(clientId) && k.includes("interaction"))
        ) {
          keysToRemove.push(k);
        }
      }
      keysToRemove.forEach((k) => store.removeItem(k));
    });
  } catch (e) {
    console.warn("Nettoyage cache interaction MSAL ignoré :", e);
  }
}

async function fetchJsonWithTimeout(url, options = {}, timeoutMs = 10000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...options, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

// Helper pour récupérer le bon jeton d'API (Access Token valide pour notre backend)
export async function getAuthToken() {
  if (!state.msalInstance || !state.currentUser) return null;
  const clientId = state.msalInstance.config.auth.clientId;
  try {
    const tokenResponse = await state.msalInstance.acquireTokenSilent({
      scopes: [`api://${clientId}/access_as_user`],
      account: state.currentUser
    });
    return tokenResponse.accessToken;
  } catch (e) {
    console.warn("Acquisition de jeton API silencieuse échouée, repli sur openid/profile :", e);
    try {
      const fallbackToken = await state.msalInstance.acquireTokenSilent({
        scopes: ["openid", "profile", "email"],
        account: state.currentUser
      });
      return fallbackToken.idToken || fallbackToken.accessToken || null;
    } catch (e2) {
      console.warn("Acquisition de jeton silencieuse impossible :", e2);
      return null;
    }
  }
}

export async function initAuth(forceRetry = false) {
  if (state.msalInstance && !forceRetry) {
    return state.msalInstance;
  }
  if (authInitPromise && !forceRetry) {
    return authInitPromise;
  }

  authInitPromise = (async () => {
    if (typeof msal === "undefined") {
      console.error("❌ MSAL CDN non chargé. Vérifiez votre connexion internet ou vos bloqueurs de pub.");
      showNotification("Librairie MSAL introuvable (CDN bloqué).", "error");
      return null;
    }

    try {
      const res = await fetchJsonWithTimeout('/api/config', {}, 8000);
      if (res.ok) {
        const brandConfig = await res.json();
        if (brandConfig.company_title && !localStorage.getItem('company_title')) {
          localStorage.setItem('company_title', brandConfig.company_title);
        }
        if (brandConfig.company_logo_url && !localStorage.getItem('company_logo')) {
          localStorage.setItem('company_logo', brandConfig.company_logo_url);
        }
        document.dispatchEvent(new Event('brandingLoaded'));
      }
    } catch (err) {
      console.warn("Configuration visuelle non chargée :", err.message);
    }

    let authConfig = null;
    for (let attempt = 1; attempt <= 2; attempt++) {
      try {
        const response = await fetchJsonWithTimeout('/api/auth-config', {}, 10000);
        if (response.ok) {
          authConfig = await response.json();
          if (authConfig && authConfig.clientId) break;
        } else {
          console.error(`❌ L'API /api/auth-config a renvoyé HTTP ${response.status} (tentative ${attempt}/2)`);
        }
      } catch (err) {
        console.error(`❌ Erreur réseau /api/auth-config (tentative ${attempt}/2) :`, err);
      }
      if (attempt < 2) await new Promise((r) => setTimeout(r, 1200));
    }

    if (!authConfig || !authConfig.clientId) {
      console.error("❌ Configuration Entra ID dynamique manquante (ENTRA_CLIENT_ID vide).");
      if (typeof window.updateMenuVisibility === 'function') {
        window.updateMenuVisibility(false);
      }
      updateUserUI();
      return null;
    }

    const el = document.getElementById('admin-session-clientid');
    if (el) el.innerText = authConfig.clientId;

    try {
      const msalApp = new msal.PublicClientApplication({
        auth: {
          clientId: authConfig.clientId,
          authority: authConfig.authority,
          redirectUri: window.location.origin,
          navigateToLoginRequestUrl: false
        },
        cache: {
          cacheLocation: "localStorage",
          storeAuthStateInCookie: true
        }
      });
      await msalApp.initialize();
      state.msalInstance = msalApp;

      const redirectResponse = await msalApp.handleRedirectPromise().catch((err) => {
        console.error("❌ Erreur lors du retour de redirection MSAL :", err);
        clearStaleMsalInteractions(authConfig.clientId);
        return null;
      });

      if (redirectResponse && redirectResponse.account) {
        state.currentUser = redirectResponse.account;
        msalApp.setActiveAccount(state.currentUser);

        await triggerBackendBootstrap();

        if (typeof window.updateMenuVisibility === 'function') {
          window.updateMenuVisibility(true);
        }
        showNotification(`Bienvenue, ${state.currentUser.name || state.currentUser.username}`, "success");
      } else {
        const active = msalApp.getActiveAccount();
        const accounts = msalApp.getAllAccounts();
        state.currentUser = active || (accounts.length > 0 ? accounts[accounts.length - 1] : null);
        if (state.currentUser) {
          msalApp.setActiveAccount(state.currentUser);
          await triggerBackendBootstrap();

          if (typeof window.updateMenuVisibility === 'function') {
            window.updateMenuVisibility(true);
          }
        } else if (typeof window.updateMenuVisibility === 'function') {
          window.updateMenuVisibility(false);
        }
      }
    } catch (e) {
      console.error("❌ Erreur lors de l'initialisation de MSAL :", e);
      state.msalInstance = null;
      if (typeof window.updateMenuVisibility === 'function') {
        window.updateMenuVisibility(false);
      }
    }

    updateUserUI();
    return state.msalInstance;
  })();

  try {
    return await authInitPromise;
  } finally {
    authInitPromise = null;
  }
}

async function triggerBackendBootstrap() {
  try {
    const token = await getAuthToken();
    if (!token) return;

    const res = await fetchJsonWithTimeout('/api/admin/roles', {
      headers: { 'Authorization': `Bearer ${token}` }
    }, 10000);

    if (res.ok) {
      state.adminAuthorizedUsers = await res.json();
      updateUserUI();
      document.dispatchEvent(new Event('renderAdminUsers'));
    } else {
      console.warn("⚠️ Réponse RBAC backend :", res.status);
    }
  } catch (err) {
    console.warn("⚠️ Bootstrap RBAC différé :", err.message);
  }
}

export async function handleAuthAction() {
  const btnEl = document.getElementById('auth-action-btn');

  if (state.currentUser) {
    if (state.msalInstance) {
      await state.msalInstance.logoutPopup({ account: state.currentUser }).catch((err) => {
        console.error("❌ Erreur logout:", err);
      });
    }
    state.currentUser = null;
    state.userRoles = [];
    state.isSimulating = false;

    if (typeof window.updateMenuVisibility === 'function') {
      window.updateMenuVisibility(false);
    }

    updateUserUI();

    const dashBtn = document.querySelector('.nav-tab-btn[data-target="dashboard"]');
    if (dashBtn) dashBtn.click();
    return;
  }

  if (btnEl) {
    btnEl.disabled = true;
    btnEl.innerText = "Connexion...";
  }

  try {
    // Re-tenter l'initialisation si le backend était en démarrage à froid au chargement
    if (!state.msalInstance) {
      await initAuth(true);
    }

    if (typeof msal === "undefined" || !state.msalInstance) {
      showNotification("Configuration Entra ID indisponible (/api/auth-config). Réessayez dans quelques secondes.", "error");
      return;
    }

    const clientId = state.msalInstance.config.auth.clientId;
    clearStaleMsalInteractions(clientId);

    const loginRequest = {
      scopes: ["openid", "profile", "email", `api://${clientId}/access_as_user`],
      prompt: "select_account"
    };

    try {
      const loginResponse = await state.msalInstance.loginPopup(loginRequest);

      if (loginResponse && loginResponse.account) {
        state.currentUser = loginResponse.account;
        state.msalInstance.setActiveAccount(state.currentUser);
        await triggerBackendBootstrap();

        if (typeof window.updateMenuVisibility === 'function') {
          window.updateMenuVisibility(true);
        }

        updateUserUI();
        showNotification(`Bienvenue, ${state.currentUser.name || state.currentUser.username}`, "success");
      }
    } catch (popupErr) {
      const code = String(popupErr?.errorCode || popupErr?.message || "");
      console.warn("⚠️ Échec loginPopup MSAL :", code, popupErr);

      if (code.includes("user_cancelled")) {
        showNotification("Connexion annulée par l'utilisateur.", "info");
        return;
      }

      // Bascule automatique vers loginRedirect si la popup est bloquée par le navigateur
      if (
        code.includes("popup_window_error") ||
        code.includes("empty_window_error") ||
        code.includes("block") ||
        code.includes("monitor_window_timeout")
      ) {
        clearStaleMsalInteractions(clientId);
        showNotification("Popup bloquée par le navigateur — redirection vers Microsoft Entra ID...", "info");
        await state.msalInstance.loginRedirect(loginRequest);
        return;
      }

      showNotification(`Échec Entra ID (${code || "Erreur auth"}). Vérifiez l'URI de redirection SPA.`, "error");
    }
  } finally {
    if (btnEl && !state.currentUser) {
      btnEl.disabled = false;
      btnEl.innerText = "Connexion";
    }
  }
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
    if (btnEl) {
      btnEl.disabled = false;
      btnEl.innerText = "Connexion";
      btnEl.className = "px-2 py-1 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-[10px] font-bold transition shadow-sm cursor-pointer";
    }
    if (adminNameEl) adminNameEl.innerText = "--";
    if (adminEmailEl) adminEmailEl.innerText = "--";
    const adminOidEl = document.getElementById('admin-session-oid');
    if (adminOidEl) adminOidEl.innerText = "--";
    if (avatarIcon) avatarIcon.className = "fa-solid fa-question text-xl";
    applyRoleRestrictions();
    return;
  }

  const claims = state.currentUser.idTokenClaims || {};
  const claimsRoles = claims.roles || [];

  const userId = (
    claims.preferred_username ||
    claims.upn ||
    claims.email ||
    claims.name ||
    claims.sub ||
    state.currentUser.username ||
    ""
  ).toLowerCase();
  const dbUser = (state.adminAuthorizedUsers || []).find(
    (u) => u.identifier && u.identifier.toLowerCase() === userId
  );

  if (!state.isSimulating) {
    const hasConfiguredUsers = Array.isArray(state.adminAuthorizedUsers) && state.adminAuthorizedUsers.some((u) => u.type === "USER");
    if (claimsRoles.length > 0) state.userRoles = claimsRoles;
    else if (dbUser && dbUser.roles && dbUser.roles.length > 0) state.userRoles = dbUser.roles;
    else state.userRoles = hasConfiguredUsers ? ["Invité - Accès Restreint"] : ["Admin.All"];
  }

  if (nameEl) nameEl.innerText = state.currentUser.name || userId;
  if (badgeEl && !state.isSimulating) badgeEl.innerText = formatRoleLabel(state.userRoles[0]);
  if (btnEl) {
    btnEl.disabled = false;
    btnEl.innerText = "Déconnexion";
    btnEl.className = "px-2 py-1 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-[10px] font-bold transition shadow-sm cursor-pointer";
  }

  const userOid = claims.oid || state.currentUser.localAccountId || "--";
  state.currentUserOid = userOid !== "--" ? userOid : "";

  if (adminNameEl) adminNameEl.innerText = state.currentUser.name || "Utilisateur Azure";
  if (adminEmailEl) adminEmailEl.innerText = userId;

  const adminOidEl = document.getElementById('admin-session-oid');
  if (adminOidEl) adminOidEl.innerText = userOid;

  const foundryOidInput = document.getElementById('foundry-admin-oid-input');
  if (foundryOidInput && !foundryOidInput.value && state.currentUserOid) {
    foundryOidInput.value = state.currentUserOid;
  }

  const adminRoles = document.getElementById('admin-session-roles');
  if (adminRoles) {
    adminRoles.innerHTML = state.userRoles
      .map((r) => `<span class="px-2 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 font-bold">${formatRoleLabel(r)}</span>`)
      .join('');
  }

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
  return state.userRoles.some(
    (r) => r === roleName || r === "Admin.All" || r === "Fleet.Admin.All" || r.includes(roleName)
  );
}

export function applyRoleRestrictions() {
  const isSuperAdmin = state.userRoles.some((r) => r === "Admin.All" || r === "Fleet.Admin.All");
  const isManager = hasRole("Operations.Manager");
  const isApprover = hasRole("Dispatcher.Approver");
  const isFinops = hasRole("FinOps.Auditor");

  const editBtn = document.getElementById('company-edit-btn');
  const logoBox = document.getElementById('company-logo-container');
  const titleEl = document.getElementById('company-title');

  if (editBtn) editBtn.style.display = isSuperAdmin ? "inline-block" : "none";
  if (logoBox) {
    logoBox.style.cursor = isSuperAdmin ? "pointer" : "default";
    logoBox.title = isSuperAdmin ? "Cliquer pour configurer le logo et le titre" : "";
  }
  if (titleEl) {
    titleEl.style.cursor = isSuperAdmin ? "pointer" : "default";
    titleEl.title = isSuperAdmin ? "Cliquer pour renommer" : "";
  }

  const setDisp = (id, condition) => {
    const el = document.getElementById(id);
    if (el) {
      el.style.display = condition ? "flex" : "none";
      el.classList.toggle("hidden", !condition);
    }
  };

  // Carte Plein Écran reste accessible dans tous les modes (Invité & Connecté)
  setDisp('tab-fullscreen-map-btn', true);

  if (state.currentUser) {
    setDisp('tab-admin-roles-btn', isSuperAdmin);
    setDisp('tab-hitl-btn', isSuperAdmin || isManager || isApprover);
    setDisp('tab-history-btn', isSuperAdmin || isManager || isFinops);
    setDisp('tab-usage-btn', isSuperAdmin || isManager || isFinops);
    setDisp('tab-fleet-manager-btn', isSuperAdmin || isManager);
    setDisp('tab-simulator-btn', isSuperAdmin || isManager);
    setDisp('tab-rules-btn', isSuperAdmin || isManager || isFinops);
  } else {
    [
      'tab-admin-roles-btn',
      'tab-hitl-btn',
      'tab-history-btn',
      'tab-usage-btn',
      'tab-fleet-manager-btn',
      'tab-simulator-btn',
      'tab-rules-btn'
    ].forEach((id) => setDisp(id, false));
  }

  const wsBlock = document.getElementById('websocket-admin-block');
  if (wsBlock) {
    wsBlock.style.display = isSuperAdmin ? "flex" : "none";
  }
}

export async function loadRbacUsersFromApi() {
  try {
    const token = await getAuthToken();
    const res = await fetchJsonWithTimeout('/api/admin/roles', {
      headers: token ? { 'Authorization': `Bearer ${token}` } : {}
    }, 10000);
    if (res.ok) {
      state.adminAuthorizedUsers = await res.json();
      document.dispatchEvent(new Event('renderAdminUsers'));
    }
  } catch (err) {
    console.warn("Échec récupération RBAC backend :", err);
  }
}

export async function assignRole(type, identifier, role) {
  if (!identifier) {
    return showNotification(
      type === "GROUP" ? "Saisis un nom de groupe valide." : "Saisis une adresse email valide.",
      "error"
    );
  }

  try {
    const token = await getAuthToken();
    const res = await fetch('/api/admin/roles', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { 'Authorization': `Bearer ${token}` } : {})
      },
      body: JSON.stringify({ identifier, entity_type: type, role })
    });
    if (res.ok) {
      showNotification(`Accès accordé à ${identifier} (${formatRoleLabel(role)}).`, "success");
      await loadRbacUsersFromApi();
      updateUserUI();
    } else {
      showNotification("Erreur lors de l'enregistrement backend.", "error");
    }
  } catch (e) {
    showNotification("Erreur réseau vers le serveur.", "error");
  }
}

export async function revokeRole(identifierToRevoke) {
  if (!identifierToRevoke || !state.currentUser) return;
  const claims = state.currentUser.idTokenClaims || {};
  const activeEmail = (
    claims.preferred_username ||
    claims.upn ||
    claims.email ||
    claims.name ||
    claims.sub ||
    state.currentUser.username ||
    ""
  ).toLowerCase();
  if (activeEmail && activeEmail === identifierToRevoke.toLowerCase()) {
    return showNotification("Action impossible : vous ne pouvez pas révoquer votre propre compte actif.", "error");
  }

  try {
    const token = await getAuthToken();
    const res = await fetch(`/api/admin/roles/${encodeURIComponent(identifierToRevoke)}`, {
      method: 'DELETE',
      headers: token ? { 'Authorization': `Bearer ${token}` } : {}
    });
    if (res.ok) {
      showNotification(`Accès révoqués pour ${identifierToRevoke}.`, "success");
      await loadRbacUsersFromApi();
      updateUserUI();
    } else {
      showNotification("Erreur lors de la révocation en base.", "error");
    }
  } catch (e) {
    showNotification("Erreur réseau vers le serveur.", "error");
  }
}
