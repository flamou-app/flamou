// « Montre-moi » (docs/MONTRE.md). Une seule page, trois fenêtres ouvertes par bureau/src/montre.rs :
// - l'écran figé, où l'on entoure une zone pour poser une question ou demander un guide ;
// - ?forme=bulle : l'avatar et sa bulle, qui répondent pendant que l'écran est libre (montre-bulle.js) ;
// - ?forme=panneau : le panneau qui accompagne le guide. Le cadre autour du bouton, lui, est dans la fenêtre transparente (overlay-pc.js).
// Elle parle à sa fenêtre par le titre du document. Aucun texte du modèle n'est écrit sans être échappé.
import { avatar } from "/s/avatars.js";
import { initI18n, t } from "./i18n.js";

const $ = (s) => document.querySelector(s);
const esc = (x) => String(x ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const leger = (x) => esc(x).replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>").replace(/`([^`\n]+)`/g, "<code>$1</code>");
const PARAMS = new URLSearchParams(location.search), PANNEAU = PARAMS.get("forme") === "panneau", BULLE = PARAMS.get("forme") === "bulle", ID = PARAMS.get("id") || "";

const ordres = []; let numero = 0, occupe = false, codeDemande = false;
function ordre(quoi, suite = "") { ordres.push(`flamou-montre:${++numero}:${quoi}:${suite}`); suivant(); }
function suivant() {                          // un titre à la fois : deux de suite, et la fenêtre ne verrait que le dernier
  if (occupe || !ordres.length) return;
  occupe = true; document.title = ordres.shift();
  setTimeout(() => { occupe = false; suivant(); }, 30);
}

async function api(chemin, corps) {
  const r = await fetch(chemin, { method: corps === undefined ? "GET" : "POST", credentials: "same-origin",
    headers: corps === undefined ? {} : { "X-Guilde": "1", "Content-Type": "application/json" }, body: corps === undefined ? undefined : JSON.stringify(corps) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(d.erreur || d.detail || t("app.err.http", "Ça n'a pas marché. Réessaie dans un instant (erreur {code}).", { code: r.status })), { code: r.status });
  return d;
}
const bouton = (faire, texte, classe = "") => `<button type="button" class="bouton petit ${classe}" data-faire="${faire}">${esc(texte)}</button>`;

// --- l'écran figé -------------------------------------------------------------------------------------------
let guides = [], zone = null, depart = null, attente = false, erreur = "", aEffacer = "";
const CLE_AGENT = "montre-agent";
let agents = [], agent = "";                                    // qui répondra dans la bulle : le Majordome, puis le dernier choisi
const nomAgent = () => agents.find((a) => a.id === agent)?.nom || "";

function fermer() { api("/api/montre/oublier", {}).catch(() => {}); ordre("fermer"); }

function dessinerChoix() {
  $("#montre").innerHTML = `<img class="mo-image" alt="" src="/api/montre/image/${encodeURIComponent(ID)}"><div class="mo-voile"></div><div id="mo-dessus"></div>`;
  const v = $(".mo-voile");
  v.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || attente) return;
    depart = [e.clientX, e.clientY]; zone = null; v.setPointerCapture(e.pointerId); tracer(e);
  });
  v.addEventListener("pointermove", (e) => { if (depart) tracer(e); });
  v.addEventListener("pointerup", (e) => {
    if (!depart) return;
    tracer(e); depart = null;
    if (zone && (zone[2] < 8 || zone[3] < 8)) zone = null;          // un simple clic : on recommence
    erreur = ""; dessinerDessus();
  });
  const img = $(".mo-image");
  img.addEventListener("load", () => ordre("prete"));
  img.addEventListener("error", () => panne(t("montre.image_perdue", "L'image de l'écran n'est plus là. Refais le raccourci.")));
  dessinerDessus();
}

function tracer(e) {
  const x = Math.max(0, Math.min(innerWidth, e.clientX)), y = Math.max(0, Math.min(innerHeight, e.clientY));
  zone = [Math.min(x, depart[0]), Math.min(y, depart[1]), Math.abs(x - depart[0]), Math.abs(y - depart[1])];
  $("#mo-dessus").innerHTML = cadre(); $(".mo-voile").classList.add("choisi");
}
const cadre = () => zone ? `<div class="mo-zone" style="left:${zone[0]}px;top:${zone[1]}px;width:${zone[2]}px;height:${zone[3]}px"></div>` : "";

function dessinerDessus() {
  const z = $("#mo-dessus"), texte = $("#mo-question")?.value || "";
  $(".mo-voile").classList.toggle("choisi", Boolean(zone));
  if (!zone) {
    z.innerHTML = `<div class="mo-aide"><h1>${esc(t("montre.titre", "Entoure ce qui t'intéresse"))}</h1>
      <p>${esc(t("montre.aide", "Fais glisser la souris autour d'une zone. Entrée : tout l'écran. Échap : fermer."))}</p>
      ${guides.length ? `<div class="mo-guides" aria-label="${esc(t("montre.mes_guides", "Mes guides"))}">${guides.map((g) => `<span><button type="button" class="bouton petit" data-guide="${esc(g.nom)}" title="${esc(g.but)}">${esc(g.nom)}</button><button type="button" class="bouton petit" data-effacer="${esc(g.nom)}" aria-label="${esc(t("montre.effacer_aria", "Supprimer le guide {nom}", { nom: g.nom }))}">${aEffacer === g.nom ? esc(t("montre.effacer", "Supprimer ?")) : "×"}</button></span>`).join("")}</div>` : ""}
      ${erreur ? `<p class="mo-etat erreur" role="alert">${esc(erreur)}</p>` : ""}</div>`;
    return;
  }
  z.innerHTML = `${cadre()}<form class="mo-carte" id="mo-carte"><button type="button" class="mo-croix" data-faire="fermer" aria-label="${esc(t("montre.fermer", "Fermer"))}">×</button>
    ${agents.length > 1 ? `<fieldset class="mo-agents"><legend>${esc(t("montre.a_qui", "Demander à"))} <b id="mo-qui">${esc(nomAgent())}</b></legend><div>${agents.map((a) =>
      `<label title="${esc(a.nom)}"><input type="radio" name="agent" value="${esc(a.id)}" aria-label="${esc(a.nom)}"${a.id === agent ? " checked" : ""}>${avatar(a, "repos", 34)}</label>`).join("")}</div></fieldset>` : ""}
    <textarea id="mo-question" maxlength="600" aria-label="${esc(t("montre.question", "Ta question"))}" placeholder="${esc(t("montre.placeholder", "C'est quoi ? Comment faire pour… ?"))}"></textarea>
    ${erreur ? `<p class="mo-etat erreur" role="alert">${esc(erreur)}</p>` : ""}
    <div class="mo-actions"><button type="submit" class="bouton petit principal"${attente ? " disabled" : ""}>${esc(t("montre.demander", "Demander"))}</button>
      ${bouton("guider", t("montre.guide_moi", "Guide-moi pas à pas"))}${bouton("recommencer", t("montre.autre_zone", "Autre zone"))}</div></form>`;
  const c = $("#mo-carte"), q = $("#mo-question"), [x, y, l, h] = zone, r = c.getBoundingClientRect();
  // À côté de la zone si la place existe, sinon par-dessus, en bas à droite : jamais hors de l'écran.
  const gauche = x + l + 14 + r.width < innerWidth ? x + l + 14 : x - 14 - r.width > 0 ? x - 14 - r.width : Math.max(12, Math.min(x, innerWidth - r.width - 12));
  const aCote = gauche >= x + l || gauche + r.width <= x;
  const haut = aCote ? y : y + h + 14 + r.height < innerHeight ? y + h + 14 : y - 14 - r.height > 0 ? y - 14 - r.height : innerHeight - r.height - 24;
  c.style.left = gauche + "px"; c.style.top = Math.max(12, Math.min(haut, innerHeight - r.height - 12)) + "px";
  q.value = texte; q.focus();
  c.addEventListener("change", (e) => {
    if (e.target.name !== "agent") return;
    agent = e.target.value; $("#mo-qui").textContent = nomAgent();
    try { localStorage.setItem(CLE_AGENT, agent); } catch { /* le choix ne vaudra que pour cette fois */ }
  });
  c.addEventListener("click", (e) => { if (e.target.name === "agent" && e.detail > 0) q.focus(); });      // à la souris, on continue d'écrire ; au clavier, les flèches passent au suivant
  q.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); c.requestSubmit(); } });
  c.addEventListener("submit", (e) => { e.preventDefault(); demander(); });
}

async function demander() {
  if (attente) return;
  const q = $("#mo-question").value.trim() || t("montre.par_defaut", "C'est quoi, et à quoi ça sert ?");
  const moi = zone; attente = true; erreur = ""; $("#mo-question").value = q; dessinerDessus();
  try {
    await api("/api/montre/question", { id: ID, question: q, agent, zone: [moi[0] / innerWidth, moi[1] / innerHeight, moi[2] / innerWidth, moi[3] / innerHeight].map((v) => Math.round(v * 1000)) });
    ordre("bulle");                                                 // l'écran se libère tout de suite : l'avatar répondra dans son coin
  } catch (e) { attente = false; erreur = e.message; dessinerDessus(); }
}

async function guider(corps) {
  try { await api("/api/montre/guide", corps); ordre("guide"); } catch (e) { erreur = e.message; dessinerDessus(); }
}
function panne(texte) {
  $("#montre").innerHTML = `<div class="mo-aide" role="alert"><h1>${esc(t("montre.impossible", "Impossible de regarder l'écran"))}</h1><p>${esc(texte)}</p><div class="mo-actions" style="justify-content:center">${bouton("fermer", t("montre.fermer", "Fermer"))}</div></div>`;
  ordre("prete");
}

// --- le panneau du guide ------------------------------------------------------------------------------------
let guide = null, flux = null, enregistre = "", place = "";

function dessinerPanneau() {
  const g = guide, e = g?.etape; if (!g || g.etat === "arrete") { ordre("fermer"); return; }
  const titre = g.etat === "fini" ? t("montre.fini", "Guide terminé") : g.etat === "erreur" ? t("montre.arrete", "Le guide s'est arrêté")
    : g.total ? t("montre.etape_sur", "Étape {n} sur {total}", { n: g.numero, total: g.total }) : t("montre.etape", "Étape {n}", { n: g.numero });
  const texte = g.etat === "regarde" ? t("montre.regarde", "{{PRODUIT}} regarde… une dizaine de secondes.")
    : g.etat === "perdu" ? t("montre.perdu", "Je ne trouve pas la suite sur cet écran. {quoi}", { quoi: g.texte })
    : g.etat === "montre" ? e.conseil || e.cible : g.texte;
  const actions = g.etat === "montre" ? bouton("fait", t("montre.fait", "C'est fait"), "principal") + bouton("refaire", t("montre.refaire", "Regarde encore"))
    : g.etat === "perdu" ? bouton("refaire", t("montre.refaire", "Regarde encore"), "principal") + (g.nom ? bouton("autrement", t("montre.autrement", "Cherche autrement")) : "") : "";
  const garde = $("#mo-nom")?.value;
  $("#montre").innerHTML = `<section class="mo-panneau" aria-label="${esc(t("montre.panneau", "Guide de {{PRODUIT}}"))}"><h1>${esc(titre)}${g.but ? " · " + esc(g.but) : ""}</h1>
    <p class="mo-conseil" role="status">${esc(texte)}</p>
    ${e?.alerte ? `<p class="mo-alerte">${esc(t("montre.alerte", "Vérifie avant de le faire : cette étape peut envoyer, payer, supprimer ou toucher un mot de passe."))}</p>` : ""}
    ${enregistre ? `<p class="mo-etat" role="status">${esc(enregistre)}</p>` : ""}
    ${g.etat === "fini" && !g.nom && !enregistre ? `<input id="mo-nom" maxlength="80" aria-label="${esc(t("montre.nom", "Nom du guide"))}" placeholder="${esc(t("montre.nom_exemple", "Un nom, pour le refaire plus tard"))}">` : ""}
    <div class="mo-actions">${actions}${g.etat === "fini" && !g.nom && !enregistre ? bouton("enregistrer", t("montre.enregistrer", "Enregistrer"), "principal") : ""}
      ${bouton("arreter", ["fini", "erreur"].includes(g.etat) ? t("montre.fermer", "Fermer") : t("montre.arreter", "Arrêter"))}</div></section>`;
  if (garde && $("#mo-nom")) $("#mo-nom").value = garde;
  // En bas à droite, sauf si le bouton à montrer est dessous.
  const c = e?.cadre, h = Math.ceil($(".mo-panneau").getBoundingClientRect().height) + 8;
  const couvre = c && (c[0] + c[2]) / 1000 * screen.width > screen.width - 440 && (c[1] + c[3]) / 1000 * screen.height > screen.height - h - 60;
  if (c || !place) place = couvre ? "haut" : "bas";
  ordre("place", h + "-" + place);
}

async function geste(g) {
  try {
    guide = (await api("/api/montre/suite", { geste: g })).guide;
    if (g === "arreter" || !guide) { ordre("fermer"); return; }
    if (g === "fait" || g === "refaire" || g === "autrement") guide = { ...guide, etat: "regarde", etape: null };
    dessinerPanneau();
  } catch (e) { enregistre = e.message; dessinerPanneau(); }
}

function ecouter() {
  flux = new EventSource("/api/evenements");
  let coupe = false;
  flux.onmessage = (ev) => {
    let d; try { d = JSON.parse(ev.data); } catch { return; }
    if (d.type === "montre_cache") cacher(d.cache);
    else if (d.type === "montre") { guide = d; dessinerPanneau(); }
  };
  flux.onerror = () => { coupe = true; };
  flux.onopen = async () => { if (!coupe) return; coupe = false; guide = (await api("/api/montre").catch(() => ({}))).guide; dessinerPanneau(); };
}
let minuteur = 0;
function cacher(oui) {
  clearTimeout(minuteur); document.body.classList.toggle("montre-cache", oui);
  if (oui) minuteur = setTimeout(() => cacher(false), 6000);        // jamais caché pour de bon si la suite n'arrive pas
}

// --- commun -------------------------------------------------------------------------------------------------
document.addEventListener("click", async (e) => {
  const b = e.target.closest("button"); if (!b || BULLE) return;
  const { faire, guide: nom, effacer } = b.dataset;
  if (nom) return guider({ nom });
  if (effacer) {
    if (aEffacer !== effacer) aEffacer = effacer;
    else { aEffacer = ""; try { guides = (await api("/api/montre/guides/supprimer", { nom: effacer })).guides; } catch (x) { erreur = x.message; } }
    return dessinerDessus();
  }
  if (faire === "fermer") fermer();
  else if (faire === "recommencer") { zone = null; erreur = ""; dessinerDessus(); }
  else if (faire === "guider") {
    const but = $("#mo-question").value.trim();
    if (!but) { erreur = t("montre.but", "Écris d'abord ce que tu veux arriver à faire."); return dessinerDessus(); }
    guider({ but });
  } else if (faire === "enregistrer") {
    try { const d = await api("/api/montre/guides", { nom: $("#mo-nom").value }); enregistre = t("montre.enregistre", "« {nom} » est enregistré. Tu le retrouveras en refaisant le raccourci.", { nom: d.nom }); }
    catch (x) { $("#mo-nom").focus(); $("#mo-nom").setAttribute("aria-invalid", "true"); $(".mo-conseil").textContent = x.message; return; }
    dessinerPanneau();
  } else if (["fait", "refaire", "autrement", "arreter"].includes(faire)) geste(faire);
});
document.addEventListener("keydown", (e) => {
  if (e.isComposing) return;
  if (BULLE) return;
  if (PANNEAU) { if (e.key === "Enter" && e.target.id === "mo-nom") $('[data-faire="enregistrer"]')?.click(); return; }
  if (e.key === "Escape") { e.preventDefault(); if (zone && !attente) { zone = null; dessinerDessus(); } else fermer(); }
  else if (e.key === "Enter" && !zone && ID && e.target.tagName !== "BUTTON") { e.preventDefault(); zone = [0, 0, innerWidth, innerHeight]; dessinerDessus(); }
});

async function demarrer() {
  try {
    const moi = await api("/api/moi");
    await initI18n(moi.langue_definie);
    if (BULLE) return (await import("./montre-bulle.js")).ouvrirBulle({ api, esc, leger, ordre, moi });
    if (PARAMS.get("erreur") || (!PANNEAU && !ID)) return panne(PARAMS.get("erreur") || t("montre.sans_reponse", "{{PRODUIT}} n'a pas répondu. Réessaie dans un instant."));
    const [d, tous] = await Promise.all([api("/api/montre"), PANNEAU ? null : api("/api/agents")]);
    agents = tous?.agents || [];
    let garde = ""; try { garde = localStorage.getItem(CLE_AGENT) || ""; } catch { /* rien */ }
    agent = (agents.find((a) => a.id === garde) || agents.find((a) => a.id === "majordome") || agents[0])?.id || "";
    guides = d.guides; guide = d.guide;
    if (PANNEAU) { ecouter(); dessinerPanneau(); } else dessinerChoix();
  } catch (e) {
    if (e.code === 401 && !codeDemande) { codeDemande = true; ordre("code"); }
    else if (PANNEAU || BULLE) ordre("fermer");
    else panne(e.message);
  }
}
window.flamouMontre = { async code(c) { try { await api("/api/appairer", { code: c }); } catch { /* demarrer() le dira */ } demarrer(); } };
document.body.classList.toggle("panneau", PANNEAU || BULLE);
// Fenêtre transparente : WebKitGTK réutilise des morceaux de page sans les vider, et des bandes noires restent autour de ce qui bouge.
// Changer ce fond, invisible, lui fait repeindre toute la page.
if (PANNEAU || BULLE) { let pair = false; setInterval(() => { pair = !pair; $("#montre").style.backgroundColor = pair ? "rgba(255, 255, 255, .004)" : ""; }, 200); }
demarrer();
