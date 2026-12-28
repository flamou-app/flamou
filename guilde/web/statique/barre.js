// La barre rapide : la petite fenêtre qu'un raccourci clavier global ouvre par-dessus n'importe quelle application (docs/BARRE.md).
// - Une demande part par la même route que dans la conversation (POST /api/fils/…/messages) : mêmes validations, mêmes permissions.
//   Un accord ne se donne pas ici : la barre dit qu'il est attendu, et ouvre la conversation où est la carte.
// - Elle parle à sa fenêtre (bureau/src/barre.rs) par le titre du document, et la fenêtre lui répond par window.flamouBarre.
// - Fermée, elle n'a ni connexion ni minuterie : la réponse en cours est relue à la réouverture.
import { avatar, nomEtat } from "/s/avatars.js";
import { dictee } from "/s/dictee.js";
import { ico } from "/s/icones.js";
import { decrireOutil } from "/s/presence-bureau.js";
import { visuels } from "/s/visuels.js";
import { initI18n, t } from "./i18n.js";

const $ = (s) => document.querySelector(s);
const esc = (x) => String(x ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const CLE_AGENT = "barre-agent";

let agents = [], agent = "", etats = {};      // les agents, celui à qui l'on parle, ce que chacun fait
let liste = null;                             // le choix d'agent ouvert : { filtre, choix }
let envoi = null;                             // la demande suivie : { agent, texte, id, reponse, etat, fini, accord, erreur }
let flux = null, ouverte = false, prete = false, ouverteLe = 0, codeDemande = false;
let ia = null, voix = false, DICT = null;

// --- la fenêtre ---------------------------------------------------------------------------------------------
const ordres = []; let numero = 0, occupe = false;
function ordre(quoi, suite = "") { ordres.push(`flamou-barre:${++numero}:${quoi}:${suite}`); suivant(); }
function suivant() {                          // un titre à la fois : deux de suite, et la fenêtre ne verrait que le dernier
  if (occupe || !ordres.length) return;
  occupe = true; document.title = ordres.shift();
  setTimeout(() => { occupe = false; suivant(); }, 30);
}
let hauteur = 0;
function mesurer() { const h = Math.ceil($("#barre").getBoundingClientRect().height) + 24; if (h !== hauteur) { hauteur = h; ordre("hauteur", h); } }

// --- Guilde -------------------------------------------------------------------------------------------------
async function api(chemin, corps) {
  const r = await fetch(chemin, { method: corps === undefined ? "GET" : "POST", credentials: "same-origin",
    headers: corps === undefined ? {} : { "X-Guilde": "1", "Content-Type": "application/json" }, body: corps === undefined ? undefined : JSON.stringify(corps) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(d.erreur || d.detail || t("app.err.http", "Ça n'a pas marché. Réessaie dans un instant (erreur {code}).", { code: r.status })), { code: r.status });
  return d;
}
const fil = (a) => "prive:" + a;
const infoAgent = (a) => agents.find((x) => x.id === a) || { id: a, nom: a };

// --- dessin -------------------------------------------------------------------------------------------------
function message(texte, bouton = "") {
  $("#barre").innerHTML = `<p class="barre-message" role="status">${esc(texte)}</p>${bouton}`;
  prete = false; mesurer();
}

function dessiner() {
  const mic = voix && DICT.supporte();
  $("#barre").innerHTML = `<form class="saisie" id="saisie" autocomplete="off">
      <div class="dict-info" id="dict-info" aria-live="polite" hidden></div>
      <button type="button" class="barre-agent" id="barre-agent" aria-haspopup="listbox" aria-expanded="false"></button>
      <div class="champ-texte"><textarea id="texte" rows="1" maxlength="8000" spellcheck="true" role="combobox" aria-autocomplete="list" aria-expanded="false"></textarea><div class="dict-fantome" id="dict-fantome" aria-hidden="true" hidden></div></div>
      ${mic ? `<button type="button" class="rond micro" id="barre-micro" aria-label="${esc(t("dictee.dicter", "Dicter"))}" title="${esc(t("barre.dicter_aide", "Dicter (Ctrl+D)"))}"><svg class="ic" viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg></button>` : ""}
      <button type="submit" class="rond envoyer" aria-label="${esc(t("app.dec.envoyer", "Envoyer"))}"><svg class="ic" viewBox="0 0 24 24"><path d="M12 19V5M6 11l6-6 6 6"/></svg></button></form>
    <div id="barre-choix"></div><div id="barre-suite" aria-live="polite"></div>
    <p class="barre-aide">${[["entree", "Entrée", "envoyer"], ["agent", "@", "changer d'agent"], ...(mic ? [["dicter", "Ctrl+D", "dicter"]] : []), ["echap", "Échap", "fermer"]]
      .map(([c, touche, texte]) => `<span><kbd>${esc(t("barre.touche." + c, touche))}</kbd> ${esc(t("barre.aide." + c, texte))}</span>`).join("")}</p>`;
  const z = $("#texte");
  z.addEventListener("input", surTexte);
  z.addEventListener("keydown", surTouche);
  $("#saisie").addEventListener("submit", (e) => { e.preventDefault(); envoyer(); });
  $("#barre-agent").addEventListener("click", () => { liste ? fermerListe() : ouvrirListe(""); z.focus(); });
  $("#barre-micro")?.addEventListener("click", () => DICT.bascule());
  $("#barre-choix").addEventListener("click", (e) => { const li = e.target.closest("[data-id]"); if (li) { choisir(li.dataset.id); z.focus(); } });
  $("#barre-suite").addEventListener("click", (e) => { const b = e.target.closest("[data-faire]"); if (b) gestes[b.dataset.faire]?.(); });
  prete = true;
  dessinerAgent(); dessinerSuite();
}

function dessinerAgent() {
  const a = infoAgent(agent), b = $("#barre-agent"); if (!b) return;
  b.innerHTML = `${avatar(a, etats[agent] || "repos", 34)}<span class="nom">${esc(a.nom)}</span>`;
  b.setAttribute("aria-label", t("barre.agent_aria", "Agent : {nom}. Changer d'agent", { nom: a.nom }));
  $("#texte").placeholder = t("app.camp.ecris_a", "Écris à {nom}…", { nom: a.nom });
}

// Un graphique ou un quiz ne tient pas dans la barre : son titre, et la conversation le montre.
const VIS = visuels({ esc, ico, langue: () => document.documentElement.lang || "fr" });
// Gras et code seulement, toujours après échappement : aucun HTML d'un agent ne passe.
const leger = (x) => esc(x).replace(/^#{1,6}\s+/gm, "").replace(/^\s*[-*]\s+/gm, "•\u2002").replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>").replace(/`([^`\n]+)`/g, "<code>$1</code>");

function dessinerSuite() {
  const z = $("#barre-suite"); if (!z) return;
  if (!envoi) { z.innerHTML = ""; return; }
  const nom = infoAgent(envoi.agent).nom, e = envoi;
  const [classe, icone, etat] = e.erreur ? ["erreur", "attention", e.erreur]
    : e.accord ? ["accord", "main", t("barre.accord", "Ton accord est attendu : {quoi}", { quoi: e.accord })]
    : e.fini ? ["fini", "coche", t("barre.repondu", "{nom} a répondu", { nom })]
    : e.id === null ? ["", "horloge", t("barre.envoi", "Envoi…")]
    : ia && !["pret", "cle"].includes(ia.code) ? ["", "horloge", t("barre.recue_attente", "Demande reçue par {nom}. {ia}", { nom, ia: ia.texte || "" })]
    : e.etape ? ["", "etincelle", t("barre.etape", "{nom} : {etape}", { nom, etape: e.etape })]
    : ["", "coche", t("barre.recue", "Demande reçue par {nom} : {etat}", { nom, etat: nomEtat(e.etat || "en_file") })];
  const defile = z.querySelector(".barre-reponse"), bas = !defile || defile.scrollHeight - defile.scrollTop - defile.clientHeight < 30, haut = defile?.scrollTop || 0;
  z.innerHTML = `<div class="barre-suite"><p class="barre-demande">${esc(e.texte)}</p><p class="barre-etat ${classe}">${ico(icone, 17)}<span>${esc(etat)}</span></p>
    ${e.reponse ? `<div class="barre-reponse" tabindex="0">${leger(VIS.enMots(e.reponse))}</div>` : ""}
    ${e.id ? `<div class="barre-actions"><button type="button" class="bouton petit" data-faire="conversation">${esc(t("barre.conversation", "Ouvrir la conversation (Ctrl+O)"))}</button>
      ${e.reponse && e.fini ? `<button type="button" class="bouton petit" data-faire="copier">${esc(t("barre.copier", "Copier la réponse"))}</button>` : ""}</div>` : ""}</div>`;
  const r = z.querySelector(".barre-reponse"); if (r) r.scrollTop = e.fini && !e.vue ? 0 : bas && !e.fini ? r.scrollHeight : haut;
  if (e.fini) e.vue = true;
}

// --- l'agent ------------------------------------------------------------------------------------------------
const sansAccent = (x) => String(x).normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
const trouves = () => agents.filter((a) => sansAccent(a.nom).includes(sansAccent(liste.filtre)) || a.id.includes(sansAccent(liste.filtre)));

function ouvrirListe(filtre) {
  const avant = liste?.choix;
  liste = { filtre, choix: "" };
  const l = trouves();
  liste.choix = (l.find((a) => a.id === (avant || agent)) || l[0])?.id || "";
  dessinerListe();
}
function fermerListe() { liste = null; dessinerListe(); }
function dessinerListe() {
  const z = $("#barre-choix"), ouvert = Boolean(liste); if (!z) return;
  $("#barre-agent").setAttribute("aria-expanded", ouvert); $("#texte").setAttribute("aria-expanded", ouvert);
  if (!ouvert) { z.innerHTML = ""; $("#texte").removeAttribute("aria-activedescendant"); return; }
  const l = trouves();
  z.innerHTML = `<ul class="barre-liste" role="listbox" id="barre-liste" aria-label="${esc(t("barre.choisir", "Choisir un agent"))}">${l.map((a) => `<li role="option" id="ba-${esc(a.id)}" data-id="${esc(a.id)}" aria-selected="${a.id === liste.choix}">
    ${avatar(a, etats[a.id] || "repos", 32).replace(/ title="[^"]*"/, "")}<span>${esc(a.nom)}</span><small>${esc(nomEtat(etats[a.id] || "repos"))}</small></li>`).join("") || `<li class="vide">${esc(t("barre.aucun_agent", "Aucun agent de ce nom"))}</li>`}</ul>`;
  $("#texte").setAttribute("aria-controls", "barre-liste");
  $("#texte").setAttribute("aria-activedescendant", liste.choix ? "ba-" + liste.choix : "");
  z.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
}
function choisir(id) {
  const z = $("#texte");
  if (/^@\S*$/.test(z.value.trimStart())) z.value = "";      // « @rob » servait à choisir, pas à écrire
  agent = id;
  try { localStorage.setItem(CLE_AGENT, id); } catch { /* pour cette fois seulement */ }
  fermerListe(); dessinerAgent(); ajuster();
}

function ajuster() { const z = $("#texte"); z.style.height = "auto"; z.style.height = Math.min(z.scrollHeight, 168) + "px"; }
function surTexte() {
  ajuster();
  const m = !DICT.actif() && $("#texte").value.match(/^\s*@(\S*)$/);
  if (m) ouvrirListe(m[1]); else if (liste) fermerListe();
}

function surTouche(e) {
  if (e.isComposing) return;
  if (liste && ["ArrowDown", "ArrowUp"].includes(e.key)) {
    e.preventDefault();
    const l = trouves(), i = l.findIndex((a) => a.id === liste.choix);
    if (l.length) { liste.choix = l[(i + (e.key === "ArrowDown" ? 1 : -1) + l.length) % l.length].id; dessinerListe(); }
  } else if (liste && (e.key === "Enter" || (e.key === "Tab" && !e.shiftKey))) {
    e.preventDefault(); if (liste.choix) choisir(liste.choix);
  } else if (e.altKey && ["ArrowDown", "ArrowUp"].includes(e.key)) {
    e.preventDefault(); ouvrirListe("");
  } else if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#saisie").requestSubmit(); }
}

// --- envoyer, suivre ----------------------------------------------------------------------------------------
async function envoyer() {
  if (DICT.surEnvoi()) return;                // on dictait : le texte final arrive, puis l'envoi part tout seul
  const z = $("#texte"), texte = z.value.trim();
  if (!texte || envoi?.id === null) return;
  const moi = envoi = { agent, texte, id: null, reponse: "", etat: "", fini: false, accord: "", erreur: "" };
  dessinerSuite();
  try {
    const r = await api(`/api/fils/${encodeURIComponent(fil(agent))}/messages`, { texte });
    moi.id = r.id || 0;
    if (r.arrete) { moi.reponse = r.reponse || ""; moi.fini = true; }
    if (envoi === moi) { z.value = ""; ajuster(); }
  } catch (e) {
    moi.id = undefined; moi.erreur = t("barre.pas_partie", "La demande n'est pas partie : {e}", { e: e.message });      // le texte reste dans le champ
  }
  dessinerSuite();
  if (moi.id) rattraper();                    // la réponse a pu arriver avant celle de l'envoi
}

const carte = (m) => m.auteur === "guilde" && String(m.texte).startsWith("Carte de validation");
const enUneLigne = (x) => String(x).replace(/^Carte de validation V-\d+\s*:?\s*/, "").split("\n")[0].replace(/\s[^.]*\([^()]*\)\.$/, "").slice(0, 160);

function recevoir(m) {
  if (!envoi?.id || m.id <= envoi.id) return;
  const v = m.auteur === "guilde" && String(m.texte).match(/^(?:Carte de validation )?(V-\d+) /)?.[1];
  // L'agent n'attend pas l'accord pour répondre : la demande d'accord reste affichée jusqu'à la décision.
  if (carte(m)) { envoi.accord = enUneLigne(m.affiche || m.texte); envoi.carte = v; }
  else if (v && v === envoi.carte) { envoi.accord = envoi.carte = ""; envoi.fini = false; envoi.direct = false; }      // décidé : l'agent reprend
  else if (m.auteur === "agent:" + envoi.agent) { envoi.reponse = m.texte; envoi.fini = true; envoi.vue = false; envoi.direct = false; }
}

// Relit la conversation : à la réouverture, ou si la connexion s'est coupée.
async function rattraper() {
  const moi = envoi; if (!moi?.id) return;
  try {
    const d = await api(`/api/fils/${encodeURIComponent(fil(moi.agent))}/messages?n=30`);
    if (envoi !== moi) return;
    d.messages.forEach(recevoir);
    dessinerSuite();
  } catch { /* le direct, ou la prochaine ouverture, le dira */ }
}

function evenement(d) {
  if (d.type === "etat") {
    const avant = JSON.stringify([etats[agent], envoi && etats[envoi.agent], ia?.texte]);
    etats = d.agents || {}; ia = d.ia || null;
    if (envoi && !envoi.fini) envoi.etat = etats[envoi.agent];
    if (prete && avant !== JSON.stringify([etats[agent], envoi && etats[envoi.agent], ia?.texte])) { dessinerAgent(); dessinerSuite(); }
    return;
  }
  if (!envoi?.id || d.fil !== fil(envoi.agent)) return;
  if (d.type === "message") recevoir(d);
  else if (d.type === "outil" && !envoi.fini) {       // ce qu'il fait, comme dans la conversation
    const x = JSON.parse(d.texte || "{}"), o = decrireOutil(x); if (x.etat !== "fin") envoi.etape = [o.titre, o.detail].filter(Boolean).join(" · ");
  }
  else if (d.type === "debut" && !envoi.fini) { envoi.etat = "reflechit"; }
  else if (d.type === "texte" && d.auteur === "agent:" + envoi.agent && !envoi.fini) {
    envoi.reponse = (envoi.direct ? envoi.reponse : "") + d.texte; envoi.direct = true; envoi.etat = "ecrit"; envoi.etape = "";
  } else return;
  dessinerSuite();
}

function ecouter() {
  if (flux) return;
  flux = new EventSource("/api/evenements");
  let coupe = false;
  flux.onmessage = (e) => { try { evenement(JSON.parse(e.data)); } catch { /* message illisible : ignoré */ } };
  flux.onerror = () => { coupe = true; };
  flux.onopen = () => { if (coupe) { coupe = false; rattraper(); } };
}

const gestes = {
  conversation() { if (envoi || agent) { const f = fil(envoi?.agent || agent); fermer({ sans: true }); ordre("fil", f); } },
  async copier() {
    try { await navigator.clipboard.writeText(envoi.reponse); } catch {
      const s = getSelection(); s.selectAllChildren($(".barre-reponse")); document.execCommand("copy"); s.removeAllRanges();
    }
    const b = $('[data-faire="copier"]'); if (b) b.textContent = t("barre.copiee", "Réponse copiée");
    $("#texte").focus();
  },
};

// --- ouvrir, fermer -----------------------------------------------------------------------------------------
async function preparer() {
  try {
    const moi = await api("/api/moi");
    await initI18n(moi.langue_definie);      // la même langue que la fenêtre principale
    const [a, v] = await Promise.all([api("/api/agents"), api("/api/voix").catch(() => ({}))]);
    const change = JSON.stringify(a.agents.map((x) => [x.id, x.nom, x.avatar])) !== JSON.stringify(agents.map((x) => [x.id, x.nom, x.avatar])) || Boolean(v.dictee_direct) !== voix;
    agents = a.agents; voix = Boolean(v.dictee_direct);
    etats = Object.fromEntries(agents.map((x) => [x.id, x.activite]));
    if (!agents.some((x) => x.id === agent)) {
      let garde = ""; try { garde = localStorage.getItem(CLE_AGENT) || ""; } catch { /* rien */ }
      agent = (agents.find((x) => x.id === garde) || agents.find((x) => x.id === "majordome") || agents[0])?.id || "";
    }
    if (!agent) return message(t("barre.sans_agent", "Aucun agent n'est installé pour le moment."));
    if (!prete) dessiner(); else if (change && !$("#texte").value) dessiner(); else dessinerAgent();
    codeDemande = false;
    if (ouverte) { ecouter(); $("#texte").focus(); }
  } catch (e) {
    if (e.code === 401 && !codeDemande) { codeDemande = true; ordre("code"); setTimeout(() => { if (!prete) nonReliee(); }, 6000); }
    else if (e.code === 401) nonReliee();
    else if (e.code === 423) message(t("barre.verrouille", "{{PRODUIT}} est verrouillé : ouvre-le et déverrouille-le, puis reviens."));
    else message(t("barre.injoignable", "{{PRODUIT}} ne répond pas pour le moment. Réessaie dans un instant."));
  }
}
const nonReliee = () => message(t("barre.non_reliee", "Cette barre n'est pas reliée à {{PRODUIT}}. Ferme-la, puis rouvre-la avec ton raccourci."));

async function ouvrir() {
  ouverte = true; ouverteLe = performance.now();
  api("/api/presence", { visible: true }).catch(() => {});      // l'utilisateur est devant : le téléphone n'a pas à sonner
  if (prete) { ecouter(); $("#texte").focus(); rattraper(); }
  await preparer();
}

function fermer({ sans = false } = {}) {
  if (!ouverte && !sans) return;
  ouverte = false;
  const garde = Boolean($("#texte")?.value.trim());
  DICT.quitter(); flux?.close(); flux = null;
  if (liste) fermerListe();
  if (envoi && ((envoi.fini && !envoi.accord) || envoi.erreur)) { envoi = null; dessinerSuite(); }      // lue : la prochaine ouverture repart d'une barre vide
  codeDemande = false;
  api("/api/presence", { visible: false }).catch(() => {});
  if (!sans) ordre(garde ? "garder" : "fermer");
}

async function code(c) {
  if (!c) return nonReliee();
  try { await api("/api/appairer", { code: c }); await preparer(); } catch { nonReliee(); }
}

// Avant la dictée : son propre Échap annule la dictée, et la barre doit alors rester ouverte.
document.addEventListener("keydown", (e) => {
  const ctrl = (e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey, touche = e.key.toLowerCase();
  if (e.key === "Escape") {
    if (DICT.actif()) return;
    e.preventDefault();
    if (liste) { fermerListe(); $("#texte").focus(); } else fermer();
  } else if (ctrl && touche === "d") { e.preventDefault(); if (prete && $("#barre-micro")) DICT.bascule(); }
  else if (ctrl && touche === "o") { e.preventDefault(); if (prete) gestes.conversation(); }
});
DICT = dictee({ esc, toast: () => {} });

// Un clic ailleurs ferme une barre vide. Avec un texte, une dictée ou une demande suivie, elle reste.
addEventListener("blur", () => setTimeout(() => {
  if (ouverte && !document.hasFocus() && performance.now() - ouverteLe > 600 && !envoi && !DICT.actif() && !$("#texte")?.value.trim()) fermer();
}, 120));

window.flamouBarre = { ouvrir, fermer, code };
new ResizeObserver(mesurer).observe($("#barre"));
message("…");
ordre("prete");
