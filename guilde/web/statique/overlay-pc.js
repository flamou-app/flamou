// Page transparente plein écran pour la fenêtre secondaire Tauri (overlay-pc).
// Se branche directement sur /api/evenements : les agents au travail (presence-bureau.js) et le cadre du mode Guide.

import { cadencer3D, demarrer3D, faireGeste, tournerVers } from "/s/avatars3d.js";
import { controlePC, recalerSurEcran } from "/s/controle-pc.js";
import { presenceBureau } from "/s/presence-bureau.js";
import { animerFeux } from "/s/feu-vivant.js";
import { chargerLangue } from "./i18n.js";

const E = { agents: {} };
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const calme = () => document.body.classList.contains("moins-animations") || matchMedia("(prefers-reduced-motion: reduce)").matches;

try { if (localStorage.getItem("moins-animations") === "1") document.body.classList.add("moins-animations"); } catch { /* rien */ }
cadencer3D(14);
demarrer3D();
animerFeux({ ips: 14, calme });

// Signal lu par Tauri (on_document_title_changed) pour montrer/masquer la fenêtre transparente sans IPC.
const vus = { guide: false, scene: false, montre: false };
let zones = [], minuteurTitre = 0;
function visibilite(qui, oui) { vus[qui] = oui; annoncer(); }
// Les rectangles qui prennent la souris suivent l'état : « flamou-overlay:actif|x,y,l,h;… ». Le reste laisse passer les clics.
function annoncer() {
  clearTimeout(minuteurTitre);
  document.title = vus.guide || vus.scene || vus.montre ? "flamou-overlay:actif" + (zones.length ? "|" + zones.map((z) => z.join()).join(";") : "") : "flamou-overlay:repos";
}
// Un clic sur un agent : la page de Flamou va à sa conversation, et l'application de bureau remet sa fenêtre devant.
async function ouvrir(agent) {
  try {
    await fetch("/api/bureau/ouvrir-conversation", { method: "POST", credentials: "same-origin", body: JSON.stringify({ agent }),
      headers: { "Content-Type": "application/json", "X-Guilde": "1", ...(JETON ? { "X-Guilde-Overlay": JETON } : {}) } });
  } catch { /* la fenêtre s'ouvre quand même */ }
  document.title = "flamou-overlay:ouvrir";
  minuteurTitre = setTimeout(annoncer, 400);
}

const scene = presenceBureau({
  E,
  calme,
  relief: () => ({ faireGeste, tournerVers }),
  surVisibilite: (oui) => visibilite("scene", oui),
  surZones: (l) => { zones = l; annoncer(); },
  ouvrir,
});

const ctrl = controlePC({
  E,
  esc,
  calme,
  relief: () => ({ faireGeste }),
  modeOverlay: true,
  surVisibilite: (oui) => visibilite("guide", oui),
});

window.CONTROLE_PC = ctrl;
window.PRESENCE_BUREAU = scene;

// « Montre-moi » (montre.js) : le cadre reste jusqu'à l'étape suivante, et s'efface le temps que Flamou regarde l'écran.
let noeudMontre = null, minuteurMontre = 0;
function montrer(d) {
  const c = d.etat === "montre" && d.etape?.cadre, enCours = ["regarde", "montre", "perdu"].includes(d.etat);
  document.body.classList.toggle("montre-guide", enCours);
  if (!c) { noeudMontre?.remove(); noeudMontre = null; visibilite("montre", enCours); return; }      // pendant un regard aussi : l'écran a peut-être changé dessous
  if (!noeudMontre) { noeudMontre = document.createElement("div"); noeudMontre.className = "controle-guide"; document.body.append(noeudMontre); }
  const x = Math.round(c[0] / 1000 * screen.width - (window.screenX || 0)) - 5, y = Math.round(c[1] / 1000 * screen.height - (window.screenY || 0)) - 5;
  const l = Math.round(c[2] / 1000 * screen.width) + 10, h = Math.round(c[3] / 1000 * screen.height) + 10;
  const sx = window.screenX || 0, sy = window.screenY || 0;
  noeudMontre.innerHTML = `<div class="controle-guide-cadre" style="left:${x}px;top:${y}px;width:${l}px;height:${h}px"></div>`;
  visibilite("montre", true);
  recalerSurEcran(noeudMontre, sx, sy);
}
function cacher(oui) {
  clearTimeout(minuteurMontre); document.body.classList.toggle("montre-cache", oui);
  if (oui) minuteurMontre = setTimeout(() => cacher(false), 6000);
}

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
    // Un agent arrivé après l'ouverture de cette page (premier lancement) : son vrai nom d'abord, jamais son identifiant.
    if (d.type === "etat" && Object.keys(d.agents || {}).some((id) => !E.agents[id])) { chargerAgents().then(() => scene.evenement(d)); return; }
    if (d.type === "montre") montrer(d);
    else if (d.type === "montre_cache") cacher(d.cache);
    else if (d.type === "guide_surligner") ctrl.evenement(d);
    else scene.evenement(d);
  };
  es.onerror = () => {
    if (es.readyState === EventSource.CLOSED) {
      setTimeout(() => chargerAgents().finally(ecouter), 8000);
    }
  };
}

// La langue choisie dans Flamou : cette page n'est pas écrite par le serveur, elle la demande.
async function choisirLangue() {
  try { await chargerLangue((await (await fetch("/api/langue")).json()).langue, { memoriser: false }); } catch { /* textes français */ }
}

Promise.all([choisirLangue(), chargerAgents()]).finally(() => {
  const mode = PARAMS.get("apercu-controle");
  if (!mode) { ecouter(); return; }
  // Aperçu, sans événement réel : ?apercu-controle=terminal | guide | bureau_agir…
  if (mode === "guide" || mode === "1") {
    ctrl.guider({ application: "Éditeur de texte", x: innerWidth * 0.42, y: innerHeight * 0.34, largeur: 168, hauteur: 42, libelle: "Nouveau document",
      conseil: "Clique ici pour ouvrir une nouvelle page", duree_ms: 12000 });
    return;
  }
  scene.evenement({ type: "devant", devant: false });
  const agent = PARAMS.get("agent") || Object.keys(E.agents)[0] || "majordome";
  scene.evenement({ type: "outil", auteur: "agent:" + agent, texte: JSON.stringify({ id: "apercu", nom: mode, etat: "debut" }) });
});
