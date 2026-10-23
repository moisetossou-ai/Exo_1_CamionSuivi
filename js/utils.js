// js/utils.js

export function showNotification(message, type = "error") {
  const existing = document.getElementById('custom-toast');
  if (existing) existing.remove();

  const bg = type === "error" ? "bg-rose-600" : (type === "success" ? "bg-emerald-600" : "bg-amber-500");
  const icon = type === "error" ? "fa-shield-halved" : (type === "success" ? "fa-check" : "fa-triangle-exclamation");

  const toast = document.createElement('div');
  toast.id = 'custom-toast';
  toast.className = `fixed top-6 right-6 z-[9999] flex items-center gap-3 px-5 py-4 rounded-xl shadow-2xl text-white text-xs font-bold ${bg} transition-all duration-300 transform -translate-y-5 opacity-0 border border-white/20`;
  toast.innerHTML = `<i class="fa-solid ${icon} text-lg"></i> <span>${message}</span>`;
  
  document.body.appendChild(toast);
  requestAnimationFrame(() => toast.classList.remove('-translate-y-5', 'opacity-0'));
  
  setTimeout(() => {
    toast.classList.add('opacity-0', '-translate-y-5');
    setTimeout(() => toast.remove(), 300);
  }, 3500);
}
export function parseEventDate(dateStr) {
  if (!dateStr) return new Date(NaN);
  if (typeof dateStr === 'number') return new Date(dateStr);
  
  const str = String(dateStr); 
  if (str.includes('T')) {
      const d = new Date(str);
      if (!isNaN(d.getTime())) return d;
      return new Date(str.split('.')[0] + 'Z'); 
  } 
  
  const fullMatch = str.match(/(\d{2})[\/\-](\d{2})[\/\-](\d{4})(?:\s+(\d{2}):(\d{2}):(\d{2}))?/);
  if (fullMatch) {
     return new Date(fullMatch[3], fullMatch[2] - 1, fullMatch[1], fullMatch[4] || 0, fullMatch[5] || 0, fullMatch[6] || 0);
  }
  
  const timeMatch = str.match(/^(\d{1,2}):(\d{2}):(\d{2})$/);
  if (timeMatch) {
     const d = new Date();
     d.setHours(timeMatch[1], timeMatch[2], timeMatch[3], 0);
     return d;
  }
  return new Date(str); 
}

export function formatDisplayDateTime(dateSource) {
  const pad = (n) => n.toString().padStart(2, '0');
  let d;

  if (!dateSource) {
    d = new Date();
  } else if (typeof dateSource === 'number') {
    d = new Date(dateSource);
  } else {
    d = parseEventDate(dateSource);
  }

  if (!isNaN(d.getTime())) {
    return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }
  return String(dateSource);
}

export function formatRoleLabel(r) {
  if (r === "Admin.All" || r === "Fleet.Admin.All") return "Administrateur Global";
  if (r === "Operations.Manager" || r === "Fleet.Operations.Manager") return "Responsable des Opérations";
  if (r === "Dispatcher.Approver" || r === "Fleet.Dispatcher.Approver") return "Validateur Logistique";
  if (r === "FinOps.Auditor" || r === "Fleet.FinOps.Auditor") return "Auditeur FinOps";
  return r;
}

export function speakText(text) {
  if (!text || text.trim() === "") return;

  if ('speechSynthesis' in window) {
    window.speechSynthesis.cancel();
    showNotification("Lecture audio en cours...", "info");
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = 'fr-FR'; 
    utterance.rate = 1.0;     
    window.speechSynthesis.speak(utterance);
  } else {
    showNotification("La synthèse vocale n'est pas supportée par votre navigateur.", "error");
  }
}