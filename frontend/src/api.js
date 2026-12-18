const API_URL = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

async function appeler(chemin, options = {}) {
  const r = await fetch(`${API_URL}${chemin}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!r.ok) throw new Error(`Erreur API ${r.status} sur ${chemin}`);
  return r.json();
}

export const api = {
  sante: () => appeler("/health"),
  dashboard: () => appeler("/api/dashboard"),
  alertes: () => appeler("/api/alertes"),
  preDevis: (notes) => appeler("/api/agent/pre-devis", { method: "POST", body: JSON.stringify({ notes }) }),
  question: (question) => appeler("/api/agent/questions", { method: "POST", body: JSON.stringify({ question }) }),
}; 