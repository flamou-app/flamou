// Page transparente plein écran pour la fenêtre secondaire Tauri (overlay-pc).
// Se branche directement sur /api/evenements et monte le vrai avatar 3D de l'agent qui contrôle le PC.

import { demarrer3D, faireGeste } from "/s/avatars3d.js";
import { controlePC } from "/s/controle-pc.js";

const E = { agents: {} };
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const calme = () => document.body.classList.contains("moins-animations") || matchMedia("(prefers-reduced-motion: reduce)").matches;

try { if (localStorage.getItem("moins-animations") === "1") document.body.classList.add("moins-animations"); } catch { /* rien */ }
demarrer3D();

const ctrl = controlePC({
  E,
  esc,
  calme,
  relief: () => ({ faireGeste }),
  modeOverlay: true,
  surVisibilite(visible) {
    // Signal lu par Tauri (on_document_title_changed) pour montrer/masquer la fenêtre transparente sans IPC.
    document.title = visible ? "flamou-overlay:actif" : "flamou-overlay:repos";
  },
});

window.CONTROLE_PC = ctrl;

// Jeton local de l'overlay (fenêtre bureau) : gardé en mémoire pour les reconnexions, retiré de l'adresse.
const PARAMS = new URLSearchParams(location.search);
const JETON = PARAMS.get("overlay") || "";
if (JETON) {
  const propre = new URLSearchParams(location.search);
  propre.delete("overlay");
  const q = propre.toString();
  try { history.replaceState(null, "", location.pathname + (q ? "?" + q : "")); } catch { /* rien */ }
}

async function chargerAgents() {
  try {
    const r = await fetch("/api/agents", { credentials: "same-origin", headers: JETON ? { "X-Guilde-Overlay": JETON } : {} });
    if (!r.ok) return;
    const d = await r.json();
    E.agents = Object.fromEntries((d.agents || []).map((a) => [a.id, a]));
  } catch { /* repli sur identifiant de l'événement */ }
}

function ecouter() {
  const es = new EventSource(JETON ? "/api/evenements?overlay=" + encodeURIComponent(JETON) : "/api/evenements");
  es.onmessage = (ev) => {
    let d;
    try { d = JSON.parse(ev.data); } catch { return; }
    if (d.type === "equipe") chargerAgents();
    ctrl.evenement(d);
  };
  es.onerror = () => {
    if (es.readyState === EventSource.CLOSED) {
      setTimeout(() => chargerAgents().finally(ecouter), 8000);
    }
  };
}

chargerAgents().finally(() => {
  ecouter();
  const params = PARAMS;
  const mode = params.get("apercu-controle");
  if (mode) {
    ctrl.simuler({
      agent: params.get("agent") || undefined,
      outil: mode === "terminal" ? "terminal" : "bureau_agir",
      guide: mode === "guide" || mode === "1",
    });
  }
});
