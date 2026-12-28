// Guilde — interface PC et téléphone. Sans bibliothèque ni compilation : une page, des vues.
import { avatar, avatarUtilisateur, apparence, changerEtat, ETATS, FORMES, nomForme, nomYeux, PALETTE, YEUX } from "/s/avatars.js";
import { campement, dessinerScene, FLAMME } from "/s/campement.js";
import { etabli } from "/s/etabli.js";
import { ico } from "/s/icones.js";
import { menuListe } from "/s/menu.js";
import { couper as couperSortie, quitter as sortirDeLaTente } from "/s/tente.js";
import { entrer as entrerDansLaTente } from "/s/tente.js";
import { parcours } from "/s/parcours.js";
import { misesAJour } from "/s/maj.js";
import { rappels } from "/s/rappels.js";
import { bulleDialogue } from "/s/bulle.js";
import { controlePC } from "/s/controle-pc.js";
import { capacites } from "/s/capacites.js";
import { bibliotheque } from "/s/bibliotheque.js";
import { medias, lienSeul, lierTexte, typeDeFichier, icone3d, taille as tailleFichier } from "/s/medias.js";
import { reglagesChat } from "/s/reglages-chat.js";
import { decider } from "/s/decider.js";
import { installations } from "/s/installations.js";
import { dictee } from "/s/dictee.js";
import { mainsLibres } from "/s/mains-libres.js";
import { solidite } from "/s/solidite.js";
import { visuels, morceaux } from "/s/visuels.js";
import { htmlEtapes, htmlSites, noterEtape, noterTexte, poserEtapes } from "/s/etapes.js";
import { annoncerBarre, barreReglages } from "/s/barre-reglages.js";
import { nouveautes } from "/s/nouveautes.js";
import { selecteurModele } from "/s/selecteur-modele.js";
import { initI18n, chargerLangue, definirLangue, langueActuelle, langueLocale, onChangementLangue, t, trad, traduireDOM, unites, LANGUES_SUPPORTEES, NOMS_LANGUES } from "./i18n.js";
// La 3D est un plus : chargée à part, son absence (serveur pas encore redémarré, fichier manquant) laisse les avatars en 2D.
let M3D = null;
const avec3D = import("/s/avatars3d.js").then((m) => (M3D = m)).catch(() => null);
import("/s/feu-vivant.js").then((m) => m.animerFeux({ calme })).catch(() => null);      // l'avatar du Majordome vit ; sans lui, son image
const avecFlamme = import("/s/flamme.js").catch(() => null);      // de même : sans lui, la flamme ondule seulement (app.css)
// Les sons aussi (sons.js) : sans eux, l'application reste muette.
const MUET = { absent() {}, rappel() {}, coupe: () => true, volume: () => 0, couper() {}, validation() {}, message() {}, babiller() {}, tente() {}, couperTente() {}, sortirTente() {}, erreur() {}, envoi() {}, etats() {}, pas() {} };
let SONS = MUET;
import("/s/sons.js").then((m) => (SONS = m)).catch(() => null);

const $ = (s, r = document) => r.querySelector(s);
const E = {
  moi: null, agents: {}, fils: [], inst: {}, fil: null, messages: [], direct: {}, dernierEtat: null,
};

// --- outils -------------------------------------------------------------------------------

async function api(chemin, { methode = "GET", corps } = {}) {
  const entetes = methode === "GET" ? {} : { "X-Guilde": "1" };
  if (corps !== undefined) entetes["Content-Type"] = "application/json";
  const r = await fetch(chemin, { method: methode, headers: entetes, credentials: "same-origin",
    body: corps !== undefined ? JSON.stringify(corps) : undefined }).catch(() => { throw new Error(t("app.err.injoignable", "{{PRODUIT}} ne répond pas. S'il redémarre, attends quelques secondes et réessaie.")); });
  const version = r.headers.get("X-Guilde-Version");
  if (version) { E.version ??= version; if (version !== E.version) E.perimee = true; }
  if (r.status === 401) { pageAppairage(); throw new Error(t("app.err.non_appaire", "Cet appareil n'est pas appairé.")); }
  if (r.status === 423) { pageVerrou(); throw new Error(t("app.err.verrouille", "{{PRODUIT}} est verrouillé.")); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.erreur || d.detail || t("app.err.http", "Ça n'a pas marché. Réessaie dans un instant (erreur {code}).", { code: r.status }));
  return d;
}

const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// Mise en forme légère (gras, code, listes), toujours APRÈS échappement : aucun HTML d'un agent ne passe.
const celluleMd = (l) => l.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
const separateurMd = (l) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(l) && l.includes("-");
const VIS = visuels({ esc, ico, langue: () => langueActuelle() });
// Les blocs entre ``` à part (graphique, schéma, frise, quiz, code : visuels.js), le reste en texte.
// Un « : » ou un « ? » ne part jamais seul à la ligne : son espace devient insécable, sauf dans le code.
const insecable = (x) => x.replace(/`[^`\n]*`| ([:;?!»])(?=\s|$)/gm, (tout, signe) => (signe ? "\u00a0" + signe : tout));
const md = (texte) => morceaux(texte).map((m) => (m.texte === undefined ? VIS.bloc(m) : mdTexte(insecable(m.texte)))).join("");
function mdTexte(texte) {
  const lignes = esc(texte).split("\n");
  let html = "", liste = false;
  for (let i = 0; i < lignes.length; i++) {
    const l = lignes[i];
    if (l.includes("|") && i + 1 < lignes.length && separateurMd(lignes[i + 1])) {      // un tableau : une ligne d'en-têtes, une ligne de tirets, puis les lignes
      if (liste) { html += "</ul>"; liste = false; }
      const tete = celluleMd(l), corps = [];
      for (i += 2; i < lignes.length && lignes[i].includes("|") && lignes[i].trim(); i++) corps.push(celluleMd(lignes[i]));
      i--;
      html += `<div class="tableau-md" tabindex="0" role="region" aria-label="${t("app.x.tableau", "Tableau")}"><table><thead><tr>${tete.map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${
        corps.map((r) => `<tr>${tete.map((_, k) => `<td>${inline(r[k] ?? "")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
      continue;
    }
    const puce = l.match(/^\s*[-*•]\s+(.*)$/);
    const lien = lienSeul(puce ? puce[1] : l);
    if (lien) { if (liste) { html += "</ul>"; liste = false; } html += MED.carteLien(lien); continue; }
    if (puce) { if (!liste) { html += "<ul>"; liste = true; } html += `<li>${inline(puce[1])}</li>`; continue; }
    if (liste) { html += "</ul>"; liste = false; }
    const titre = l.match(/^\s{0,3}#{1,6}\s+(.+?)\s*#*$/);
    html += titre ? `<p class="titre-md"><strong>${inline(titre[1].replace(/\*\*/g, ""))}</strong></p>` : l.trim() ? `<p>${inline(l)}</p>` : "";
  }
  return html + (liste ? "</ul>" : "");
}
const inline = (t) => lierTexte(t).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, "<code>$1</code>")
  .replace(/(^|\s)@([\w-]+)/g, '$1<strong>@$2</strong>');

// « aujourd'hui à 14:51 », « hier à 18:48 », « 5 déc. à 09:12 » : le jour et l'heure, toujours.
function quand(iso) {
  if (!iso) return "";
  const d = new Date(iso), j = new Date(), h = d.toLocaleTimeString(langueLocale(), { hour: "2-digit", minute: "2-digit" });
  const hier = new Date(j); hier.setDate(j.getDate() - 1);
  if (d.toDateString() === j.toDateString()) return t("app.temps.aujourd_hui_a_min", "aujourd'hui à {h}", { h });
  if (d.toDateString() === hier.toDateString()) return t("app.temps.hier_a_min", "hier à {h}", { h });
  return t("app.temps.date_a", "{d} à {h}", { d: d.toLocaleDateString(langueLocale(), { day: "numeric", month: "short" }), h });
}

function heure(iso) {
  if (!iso) return "";
  const d = new Date(iso), maint = new Date();
  return d.toDateString() === maint.toDateString()
    ? d.toLocaleTimeString(langueLocale(), { hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString(langueLocale(), { day: "numeric", month: "short" });
}

function toast(texte, lien, genre) {
  const t = document.createElement("div");
  t.className = "toast" + (genre ? " " + genre : ""); t.textContent = texte;
  if (genre === "erreur") {
    t.innerHTML = `${ico("attention", 16)}<span class="grandit">${esc(texte)}</span><button type="button" class="evt-fermer" aria-label="${esc(trad("medias.fermer", "Fermer"))}">${ico("croix", 16)}</button>`;
    t.querySelector("button").onclick = (e) => { e.stopPropagation(); t.remove(); };
  }
  t.addEventListener("click", () => { if (lien) location.hash = lien; t.remove(); });
  $("#toasts").append(t);
  setTimeout(() => t.remove(), Math.min(6000, 2000 + texte.length * 25));       // le temps de le lire, pas plus
}

function erreur(e) { toast(e.message || String(e), null, "erreur"); SONS.erreur(); }

function modale(html) {
  $("#modale").classList.remove("large");
  $("#modale-corps").innerHTML = html + `<div class="actions"><button class="bouton" data-action="fermer">${t("medias.fermer", "Fermer")}</button></div>`;
  $("#modale").showModal();
}

const avatarMoi = (taille) => avatarUtilisateur(E.moi?.utilisateur?.nom, taille);
function montrerMoi() {
  $("#avatar-moi").innerHTML = avatarMoi(32); $("#avatar-moi-menu").innerHTML = avatarMoi(22);
  const ent = $("#avatar-moi-entete"); if (ent) ent.innerHTML = avatarMoi(34);
  $("#nom-moi").textContent = E.moi.utilisateur.nom || t("nav.toi", "Toi");
}

// Qui es-tu ? Au premier lancement, puis dans Profil. Les agents n'apprennent rien d'autre ici, et ne devinent rien.
function formulaireMoi(u, premier) {
  return `${premier ? '<img class="logo-page" src="/s/flamou-avatar.svg" alt="" width="66" height="89">' : ""}<h3 style="margin-top:0">${esc(premier ? t("app.moi.bienvenue", "Bienvenue dans {{PRODUIT}}") : t("app.moi.comment_adresse", "Comment les agents s'adressent à toi"))}</h3>
    ${premier ? `<p class="doux">${esc(t("app.moi.intro", "Trois questions pour que tes agents sachent à qui ils parlent. Tu pourras tout changer dans Profil."))}</p>` : ""}
    <label for="moi-nom">${esc(t("app.moi.nom_label", "Ton nom, ou un surnom"))}</label><input type="text" id="moi-nom" maxlength="40" autocomplete="nickname" value="${esc(u.nom)}">
    <label for="moi-adresse">${esc(t("app.moi.adresse_label", "Les agents te disent"))}</label><select id="moi-adresse">
      <option value="tu" ${u.adresse === "tu" ? "selected" : ""}>${esc(t("adresse.tu", "tu"))}</option><option value="vous" ${u.adresse === "vous" ? "selected" : ""}>${esc(t("adresse.vous", "vous"))}</option></select>
    <label for="moi-pronoms">${esc(t("app.moi.pronoms_label", "Tes pronoms (facultatif)"))}</label><input type="text" id="moi-pronoms" maxlength="40" list="liste-pronoms" placeholder="${esc(t("app.moi.pronoms_placeholder", "elle, il, iel…"))}" value="${esc(u.pronoms)}">
    <datalist id="liste-pronoms">${["elle", "il", "iel"].map((x) => `<option value="${esc(t("pronoms." + x, x))}">`).join("")}</datalist>
    <div class="actions"><button class="bouton principal" data-action="moi-enregistrer">${esc(premier ? t("app.moi.commencer", "Commencer") : t("app.moi.enregistrer", "Enregistrer"))}</button></div>`;
}

const agentDe = (auteur) => E.agents[(auteur || "").replace(/^agent:/, "")];
const ACTIVITES_FR = { repos: "disponible", reflechit: "réfléchit…", ecrit: "écrit…", navigue: "navigue…", attend: "attend ta décision",
  en_file: "a du travail en attente", range: "range sa mémoire", pause: "en pause", dort: "désactivé" };
const ACTIVITES = new Proxy(ACTIVITES_FR, { get: (o, k) => (typeof k === "string" && k in o ? t("app.act." + k, o[k]) : o[k]) });
const libelleActivite = (etat) => t("app.act." + etat, ACTIVITES_FR[etat] || "");
const libelleStatut = (etat) => t("app.statut." + etat, STATUT_TEXTE[etat] || etat);
const nomAgentAffiche = (id, nom) => (id === "forgeron" && (!nom || nom === "Forgeron") ? t("agent.forgeron", "Forgeron") : (nom || id));
function normaliserNomsAgents() {
  for (const [id, a] of Object.entries(E.agents || {})) {
    if (!a) continue;
    if (a._nomOrig === undefined) a._nomOrig = a.nom;
    a.nom = nomAgentAffiche(id, a._nomOrig);
  }
}

// État affiché d'un agent : « écrit » tant que son texte arrive en direct, sinon l'état donné par le serveur.
E.ecrit = {};
const etatDe = (id) => (E.ecrit[id] ? "ecrit" : (E.inst.agents || {})[id] || E.agents[id]?.activite || "repos");

function montrerEtat(id) {
  const etat = etatDe(id);
  changerEtat(id, etat);
  document.querySelectorAll(`.ligne-agent[data-agent="${CSS.escape(id)}"]`).forEach((x) => {
    x.classList.toggle("attend", etat === "attend"); x.querySelector(".apercu").innerHTML = sousAgent(id);
  });
  CAMP.suivre(); ATELIER.suivre();
  document.querySelectorAll(`.etat-conv[data-agent="${CSS.escape(id)}"]`).forEach((x) => { x.textContent = t("app.act." + etat, ACTIVITES[etat] || ""); });
  document.querySelectorAll(`#panneau .statut[data-agent="${CSS.escape(id)}"]`).forEach((x) => {
    x.className = `statut ${etat}`; x.lastChild.textContent = libelleStatut(etat);
  });
}


function commenceAEcrire(id) {
  const avant = E.ecrit[id];
  E.ecrit[id] = Date.now();
  if (!avant) montrerEtat(id);
}

function aFiniDEcrire(id) {
  if (!E.ecrit[id]) return;
  delete E.ecrit[id];
  montrerEtat(id);
}

setInterval(() => {       // plus de texte depuis 2 s : l'agent n'écrit plus (il réfléchit ou utilise un outil)
  for (const [id, t] of Object.entries(E.ecrit)) if (Date.now() - t > 2000) aFiniDEcrire(id);
}, 700);
const STATUTS = { a_faire: t("app.statut.a_faire", "À faire"), en_cours: t("app.statut.en_cours", "En cours"), relecture: t("app.statut.relecture", "Relecture"), bloquee: t("app.x.bloquees", "Bloquées"), terminee: t("app.x.terminees", "Terminées"), annulee: t("app.x.annulees", "Annulées") };

function av(auteur, taille = 32) {
  if (auteur === "utilisateur") return avatarMoi(taille);
  const a = agentDe(auteur);
  return avatar(a || { id: auteur }, a ? etatDe(a.id) : "repos", taille);
}

// Moins d'animations : réglage du système, ou de l'application (Profil).
const calme = () => document.body.classList.contains("moins-animations") || matchMedia("(prefers-reduced-motion: reduce)").matches;
// Ceux qui entrent dans la tente d'un projet : les membres de ses salons.
function equipeDuProjet(fil) {
  const f = E.fils.find((x) => x.id === fil), salons = f ? E.fils.filter((x) => x.type === "salon" && (x.id === fil || (f.projet && x.projet === f.projet))) : [];
  return [...new Set(salons.flatMap((x) => x.membres || []))].filter((id) => E.agents[id]);
}

// --- navigation ---------------------------------------------------------------------------

// Premier lancement, « Créer un agent » et Connexions (parcours.js) : ils se servent des outils de cette page.
const CHEMIN = parcours({ E, api, esc, toast, erreur, av, modale, titre, quand, zoneQuiGrandit, chargerAgents, chargerFils, montrerMoi, router, relief: () => M3D, avec3D,
  avisIA: () => avisIA(), carteConseil: (x, d) => carteConseil(x, d), flamme: () => `<defs><linearGradient id="f-flamme-pas" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FF6A3D"/><stop offset="1" stop-color="#FFB03A"/></linearGradient></defs>${FLAMME.replace("#f-flamme", "#f-flamme-pas")}`,
  scene: (w, h) => dessinerScene(w, h, h - 24, 0.8, h) });

// Clic droit (ou appui long) sur un agent, un salon ou une tâche (menu.js), et l'ordre de la liste.
const LISTE = menuListe({ E, api, esc, toast, erreur, av, modale, chargerAgents, chargerFils, router, nomFil, etatDe, editerAvatar, estFavori, basculerFavori,
  action: (nom, d) => ACTIONS[nom](d),
  async ouvrirInfos(fil) {
    const h = `#/fil/${encodeURIComponent(fil)}`;
    if (location.hash !== h) location.hash = h;
    for (let i = 0; i < 30 && !(E.fil === fil && $("#messages")); i++) await new Promise((r) => setTimeout(r, 100));      // la conversation s'ouvre
    if (E.fil === fil) ouvrirPanneau(fil, true);
  } });

const CAPS = capacites({ E, api, esc, ico, av, toast, erreur, titre, chargerAgents });
const BIB = bibliotheque({ E, api, esc, ico, av, toast, erreur, titre, chargerAgents });
// Photos, vidéos, liens et fichiers des messages (medias.js) : mosaïque, cartes, aperçu en grand.
const MED = medias({ ico });
const SELECTEUR_MODELE = selecteurModele({ api, esc, ico, toast, iaLocale: () => iaLocale(), inst: () => E.inst, erreur });
MED.brancher();
VIS.brancher(document);
// « Me les faire expliquer », à la fin d'un quiz : la demande arrive dans la saisie, à relire et envoyer.
document.addEventListener("visuel-ecrire", (e) => {
  const z = $("#texte"); if (!z) return;
  z.value = (z.value.trim() ? z.value.trimEnd() + "\n" : "") + e.detail; z.dispatchEvent(new Event("input")); z.focus();
});
// Réglages de la conversation à droite du champ : autonomie, recherche en ligne, raisonnement (reglages-chat.js).
const RC = reglagesChat({ E, api, esc, ico, av, toast, erreur });
const DICT = dictee({ esc, toast });
// Conversation à la voix qui continue toute seule (mains-libres.js) : son panneau reste visible sur toutes les pages.
const ML = mainsLibres({ api, esc, av, toast, texteParle: (x) => texteParle(x), langue: () => langueActuelle(), etatVoix: () => etatVoix(), dictee: DICT });
const BARRE = barreReglages({ esc, api, toast, interrupteur: (...a) => interrupteur(...a) });
const MONTRE = barreReglages({ esc, api, toast, interrupteur: (...a) => interrupteur(...a), montre: true });
// Page « À décider » (decider.js) : la page et ses sections ; le contenu des cartes est plus bas (htmlValidation, htmlPR…).
const DEC = decider({ E, api, esc, ico, av, toast, erreur, titre, chargerAgents, agentDe, calme, $, router: () => router(), PR: () => PR,
  brancher: (racine, apres, options) => brancherValidations(racine, apres, options),
  cartes: { validation: (v) => htmlValidation(v), pr: () => htmlPR(), retour: (x, d) => htmlRetour(x, d), proposition: (l) => htmlProposition(l), installations: () => INST.actives() } });
// Carte « installer un outil » (installations.js) : la proposition, le suivi du téléchargement, la reprise.
const INST = installations({ E, api, esc, ico, av, toast, erreur, calme, tete: (v, phrase) => DEC.tete(v, phrase) });

const VUES = {
  ...CHEMIN.VUES, fils: vueFils, projet: (a) => ATELIER.ouvrir(a), messages: vueMessages, fil: vueFil, agents: vueAgents, agent: vueAgent, memoire: vueMemoire, identite: vueIdentite, taches: vueTaches,
  tache: vueTache, cartes: vueCartes, plus: (a) => vueReglages(a), appareils: () => vueReglages("appareils"),
  regles: () => vueReglages("regles"), audit: () => vueReglages("audit"),
  "nouveau-salon": vueNouveauSalon, "nouvelle-tache": vueNouvelleTache, routines: () => vueReglages("routines"), rappels: () => vueReglages("rappels"), capacites: () => CAPS.vue(),
  routine: (a) => vueReglages("routines", a, () => vueRoutine(a)),
  "nouvelle-routine": (a) => vueReglages("routines", a, () => vueRoutine("", a)),
  activite: () => vueReglages("activite"), permissions: () => vueReglages("permissions"), competences: () => vueReglages("competences"),
  competence: (a) => vueReglages("competences", a, () => vueCompetence(a)),
  "ajouter-competence": () => vueReglages("competences", "ajout", () => SOL.vueAjout()), rapport: () => vueReglages("rapport"),
  direct: vueDirect, avatar: vueAvatar,
};
const RACINES = { capacites: "plus", fil: "messages", projet: "fils", agent: "fils", agents: "fils", memoire: "fils", identite: "fils", avatar: "fils", tache: "taches", "nouvelle-tache": "taches",
  "nouveau-salon": "fils", appareils: "plus", regles: "plus", audit: "plus",
  "creer-agent": "fils", connexions: "plus", connexion: "plus", connecter: "plus",
  routine: "routines", "nouvelle-routine": "routines", rappels: "plus", activite: "plus", permissions: "plus", competences: "plus", competence: "plus", "ajouter-competence": "plus", rapport: "plus", direct: "plus" };
const grandEcran = () => matchMedia("(min-width: 800px)").matches;
matchMedia("(min-width: 800px)").addEventListener("change", () => { if (grandEcran() && $("#veillee")) CAMP.allumer(); });

const POSITIONS = new Map();      // où l'on en était dans chaque vue : une vue neuve commence en haut, revenir en arrière retrouve sa place
let vueOuverte = "";
let vueDite = false;

async function router() {
  if (!E.moi || CHEMIN.enPremier()) return;
  fermerChoixIA();
  if (E.perimee) { location.reload(); return; }      // l'interface a changé sur le PC : on prend la nouvelle
  const [nom, ...reste] = (location.hash.replace(/^#\/?/, "") || "fils").split("/");
  const arg = decodeURIComponent(reste.join("/"));
  const vue = VUES[nom] || vueFils;
  const onglet = RACINES[nom] || nom;
  // De l'établi au campement : on traverse la tente (tente.js). Mesuré ici, avant que rien ne change.
  couperSortie();
  SONS.couperTente();
  const sortie = vue === vueFils && $("#atelier") && !calme() && !document.hidden ? sortirDeLaTente($("#vue")) : null;
  const sortDeLaTente = vue === vueFils && !!$("#atelier");      // on quitte l'établi pour le campement, avec ou sans animation
  if (sortie) ATELIER.quitter();
  // Du campement à l'établi : l'équipe part devant et on la suit dans la tente (tente.js). Mode calme : un simple fondu.
  const auCamp = nom === "projet" && !!$("#veillee") && !$("#atelier") && !document.hidden;
  const entree = auCamp && !calme() ? entrerDansLaTente($("#vue"), arg, equipeDuProjet(arg)) : null;
  if (entree) SONS.tente();      // le rabat se ferme dans un zip, la toile s'écarte : mêmes instants que ENTREE (tente.js)
  document.querySelectorAll("[data-onglet]").forEach((a) => a.classList.toggle("actif", a.dataset.onglet === onglet && !(nom === "agent" && arg.endsWith("/bibliotheque")) && !(nom === "projet" && a.closest("#cote"))));      // la Bibliothèque n'est pas le campement ; dans un établi, seul l'établi est allumé à gauche
  $("#retour").hidden = !RACINES[nom] && !(nom === "plus" && arg) || (grandReglages() && !CHEMIN.VUES[nom] && (nom === "plus" || RACINES[nom] === "plus"));
  E.fil = null;
  document.body.classList.toggle("conversation-ouverte", nom === "fil");
  document.body.classList.toggle("avec-panneau", nom === "fil");
  document.body.classList.toggle("au-feu", vue === vueFils || nom === "projet");
  document.body.classList.toggle("accueil-tel", vue === vueFils);
  fermerFeuille(); RC.fermer();
  $("#info-panneau").hidden = nom !== "fil";
  if (nom !== "fil") $("#panneau").innerHTML = "";
  marquerFilActif(nom === "fil" || nom === "projet" ? arg : null);
  deLaTente = sortie;
  const cleVue = location.hash || "#/fils";
  if (vueOuverte && vueOuverte !== cleVue) POSITIONS.set(vueOuverte, $("#vue").scrollTop);
  try {
    await vue(arg); sortie?.arriver($("#vue")); entree?.arriver($("#vue")); if (grandEcran()) CAMP.suivre();
    if (vueOuverte !== cleVue) $("#vue").scrollTop = POSITIONS.get(cleVue) || 0;
    vueOuverte = cleVue;
    if (!vueDite) { vueDite = true; affichee(); }       // une première vue s'est dessinée sans erreur
    if (sortDeLaTente) SONS.sortirTente(!!sortie);      // le zip de la sortie, la toile quand la tente nous dépasse, l'ambiance qui revient
    if (auCamp && !entree) $("#vue").animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200, easing: "ease-out" });
  } catch (e) { sortie?.annuler(); entree?.annuler(); $("#vue").innerHTML = `<p class="vide">${esc(e.message)}</p>`; }
  deLaTente = null;
}

function titre(t) { if (!$("#porte").hidden) return; $("#titre").textContent = t; document.title = t === "{{PRODUIT}}" ? "{{PRODUIT}}" : `${t} · {{PRODUIT}}`; }

// --- vues : fils --------------------------------------------------------------------------

// Accueil : l'équipe réunie autour du feu, ce qui attend l'utilisateur, la zone pour écrire.
// Sur téléphone, la liste de l'équipe suit (sur PC, elle est dans la colonne de gauche).
// Depuis la tente d'un projet, le campement est déjà là : on le voyait par l'entrée (etabli.js), il devient la page.
let deLaTente = null;
async function vueFils() {
  titre("{{PRODUIT}}");
  if (!deLaTente) $("#vue").innerHTML = await htmlCampement();
  montrerAvisIA();
  if (grandEcran()) CAMP.allumer();
  brancherHubTelephone();
  const zone = $("#texte-equipe");
  if (!zone) return;
  zoneQuiGrandit(zone, $("#saisie-equipe"));
  $("#saisie-equipe").addEventListener("submit", async (e) => {
    e.preventDefault();
    const texte = zone.value.trim(), a = accueillant();
    if (!texte || !a) return;
    zone.value = "";
    try {
      await api(`/api/fils/${encodeURIComponent("prive:" + a.id)}/messages`, { methode: "POST", corps: { texte } });
      SONS.envoi();
      location.hash = `#/fil/${encodeURIComponent("prive:" + a.id)}`;
    } catch (er) { erreur(er); zone.value = texte; }
  });
}

async function htmlCampement() {
  const [attente] = await Promise.all([cartesAttente(), chargerFils()]);
  const h = new Date().getHours(), equipe = Object.values(E.agents), seul = equipe.length === 1 ? equipe[0].nom : null;
  const nom = E.moi.utilisateur.nom ? " " + esc(E.moi.utilisateur.nom) : "", hote = accueillant();
  return `<div class="campement"><section class="veillee" id="veillee"><div class="scene" id="scene" aria-hidden="true"></div>
      <div class="bienvenue"><h2>${esc(h < 5 || h >= 18 ? t("app.camp.bonsoir", "Bonsoir") : t("app.camp.bonjour", "Bonjour"))}${nom}, ${seul ? esc(t("app.camp.seul_la", "{nom} est là", { nom: seul })) : esc(t("app.camp.equipe_la", "l'équipe est là"))}.</h2>
        <p id="mot-feu">${motDuFeu()}</p></div>
      <div class="place-feu" id="place-feu"></div><nav class="bande-tentes" id="bande-tentes" aria-label="${esc(t("app.camp.projets_aria", "Projets"))}"></nav>
      <div class="bas-feu"><div class="place-avis-ia"></div><div class="attente" id="attente">${attente}</div>
        ${hote ? `<form class="saisie" id="saisie-equipe"><textarea id="texte-equipe" rows="1" aria-label="${esc(t("app.camp.ecrire_equipe_aria", "Écrire à ton équipe"))}"
          title="${esc(t("app.camp.recoit_message", "{nom} reçoit ton message", { nom: hote.nom }))}" placeholder="${esc(seul ? t("app.camp.ecris_a", "Écris à {nom}…", { nom: seul }) : t("app.camp.ecris_equipe", "Écris à ton équipe…"))}"></textarea>
          <button type="submit" class="rond envoyer" aria-label="${t("app.dec.envoyer", "Envoyer")}">${ico("envoyer", 20)}</button></form>` : ""}
        <div class="liens-feu" role="navigation" aria-label="${t("app.camp.actions_rapides", "Actions rapides du campement")}" data-i18n-aria-label="app.camp.actions_rapides"><a class="lf-btn lf-accent" href="#/nouveau-salon" title="${esc(t("app.camp.creer_etabli_titre", "Créer un établi avec plusieurs agents"))}"><span class="lf-ic" aria-hidden="true"><svg class="ic" viewBox="0 0 24 24"><path fill="currentColor" fill-opacity=".16" d="M3.5 19.5L12 5l8.5 14.5z"/><path d="M12 5l-2.3-2M12 5l2.3-2M9.3 19.5l2.7-5.3 2.7 5.3"/></svg></span><span class="lf-lbl">${esc(t("app.camp.plus_etabli", "+ Un établi"))}</span></a><a class="lf-btn" href="#/nouvelle-tache" title="${esc(t("etabli.confier_nouvelle_tache", "Confier une nouvelle tâche"))}"><span class="lf-ic" aria-hidden="true"><svg class="ic" viewBox="0 0 24 24"><rect x="3.5" y="3.5" width="17" height="17" rx="5" fill="currentColor" fill-opacity=".16"/><path d="M8.5 12.2l2.5 2.5 4.8-5.2"/></svg></span><span class="lf-lbl">${esc(t("etabli.plus_tache", "+ Tâche"))}</span></a><a class="lf-btn" href="#/agents" id="lien-agents" title="${esc(t("app.camp.voir_equipe_titre", "Voir toute l'équipe d'agents"))}"><span class="lf-ic" aria-hidden="true"><svg class="ic" viewBox="0 0 24 24"><circle cx="9.2" cy="8.5" r="3.2" fill="currentColor" fill-opacity=".16"/><path fill="currentColor" fill-opacity=".16" d="M3.4 19.5c.7-3.3 2.9-5.1 5.8-5.1s5.1 1.8 5.8 5.1"/><circle cx="16.8" cy="9.4" r="2.3"/><path d="M16.2 14.5c2.1.3 3.7 1.8 4.4 4.4"/></svg></span><span class="lf-lbl">${esc(t("app.camp.tous_agents", "Tous les agents"))}</span></a></div></div></section>
    <section class="equipe-tel hub-tel" id="equipe-tel" aria-label="${esc(t("app.camp.hub_aria", "Tes agents et établis"))}">${htmlHubTelephone()}</section></div>`;
}

const motDuFeu = () => E.inst.arret_global ? t("etabli.arret_global", "Tout est arrêté. L'équipe reprendra quand tu le décideras.") : t("app.camp.mot_defaut", "Dis ce qu'il te faut, le bon agent s'en charge.");

// Le campement (campement.js) : l'équipe autour du feu, les noms au sol, une tente par projet.
const joli = (nom) => (nom.charAt(0).toUpperCase() + nom.slice(1)).replace(/[-_]+/g, " ");
const CAMP = campement({ E, esc, av, etatDe, activites: ACTIVITES, LISTE, calme, joli, relief: () => M3D, flamme: avecFlamme });

// L'établi d'un projet (etabli.js) : on y arrive par sa tente.
const BULLE = bulleDialogue({ E, api, esc, calme });      // la bulle de dialogue de Flamou et du Forgeron, au campement
const CONTROLE_PC = controlePC({ E, esc, calme, relief: () => M3D });  // présence 3D quand un agent contrôle le PC
window.CONTROLE_PC = CONTROLE_PC;
const ATELIER = etabli({ E, api, esc, av, etatDe, calme, ico, joli, titre, erreur, chargerFils, zoneQuiGrandit, libelleEtape, apercu: apercuFil, relief: () => M3D, flamme: avecFlamme, campement: htmlCampement }, CAMP);

// Qui reçoit un message écrit à toute l'équipe : Majordome (il répond ou confie le travail), sinon le premier agent disponible.
function accueillant() {
  const tous = Object.values(E.agents), prets = tous.filter((a) => !["pause", "dort"].includes(etatDe(a.id)));
  return prets.find((a) => a.id === "majordome") || prets[0] || tous[0];
}

// Les cartes au-dessus de la saisie : ce qui attend l'utilisateur d'abord, puis ce qui avance et la prochaine routine (trois au plus).
const CARTES_ATTENTE = { mail_envoyer: ["app.attente.mail", "Un mail à valider"], nav_envoyer_message: ["app.attente.msg", "Un message à valider"], achat: ["app.attente.achat", "Un achat à valider"], publication: ["app.attente.pub", "Une publication à valider"], telephone: ["app.attente.tel", "Le téléphone demandé"], telephone_secret: ["app.attente.tel_secret", "Un mot de passe demandé"] };
async function cartesAttente() {
  const [{ validations }, { taches }, { routines }] = await Promise.all([api("/api/validations"), api("/api/taches"), api("/api/routines")]);
  const carte = (lien, titre, sous, presse) => `<a class="carte-attente${presse ? " presse" : ""}" href="${lien}"><b>${esc(titre)}</b><span>${esc(sous)}</span></a>`;
  const nomA = (id) => E.agents[id]?.nom || id, cartes = [], { sonnes, prevus } = RAP.donnees();
  if (sonnes.length) cartes.push(carte("#/rappels", sonnes.length > 1 ? t("rappels.ui.plusieurs", "{n} rappels t'attendent", { n: sonnes.length }) : sonnes[0].texte, sonnes[0].quand, true));
  if (validations.length) {
    const noms = [...new Set(validations.map((v) => v.nom))], v = validations[0];
    const ca = CARTES_ATTENTE[v.details?.genre || v.outil];
    cartes.push(carte("#/cartes", validations.length > 1 ? t("app.attente.cartes_plus", "{n} cartes à valider", { n: validations.length }) : (ca ? t(ca[0], ca[1]) : t("app.attente.carte_un", "Une carte à valider")),
      noms.length > 2 ? t("app.attente.attendent_nb", "{n} agents attendent ton accord", { n: noms.length }) : (noms.length > 1 ? t("app.attente.attendent_liste", "{liste} attendent ton accord", { liste: noms.join(" & ") }) : t("app.attente.attend_liste", "{liste} attend ton accord", { liste: noms[0] })), true));
  }
  const bloquees = taches.filter((x) => x.statut === "bloquee"), cours = taches.filter((x) => x.statut === "en_cours");
  const autres = (E.inst.lecons || 0) + (E.inst.prs || 0);
  if (bloquees.length) cartes.push(carte(bloquees.length > 1 ? "#/cartes" : `#/tache/${bloquees[0].id}`, bloquees.length > 1 ? t("app.attente.bloquees_plus", "{n} tâches bloquées", { n: bloquees.length }) : t("app.attente.bloquee_un", "Une tâche bloquée"), bloquees[0].titre, true));
  else if (autres) cartes.push(carte("#/cartes", autres > 1 ? t("app.attente.prop_plus", "{n} propositions à relire", { n: autres }) : t("app.attente.prop_un", "{n} proposition à relire", { n: autres }), t("app.attente.de_tes_agents", "De la part de tes agents"), true));
  if (cours.length) cartes.push(carte(cours.length > 1 ? "#/taches" : `#/tache/${cours[0].id}`, cours.length > 1 ? t("app.attente.cours_plus", "{n} tâches en cours", { n: cours.length }) : cours[0].titre,
    cours.length > 1 ? [...new Set(cours.map((x) => nomA(x.responsable)))].join(", ") : t("app.attente.y_travaille", "{nom} y travaille", { nom: nomA(cours[0].responsable) })));
  if (prevus[0] && prevus[0].instant * 1000 - Date.now() < 864e5) cartes.push(carte("#/rappels", prevus[0].texte, prevus[0].quand));
  const suivante = routines.filter((r) => r.actif && r.prochaine).sort((a, b) => new Date(a.prochaine) - new Date(b.prochaine))[0];
  if (suivante) cartes.push(carte(`#/routine/${encodeURIComponent(suivante.nom)}`, GENRES[suivante.genre] && suivante.genre !== "routine" ? libelleGenreRoutine(suivante.genre) : nomRoutineAffiche(suivante), prochainement(suivante.prochaine)));
  return cartes.slice(0, 3).join("");
}

// « Demain à 07:30 » : l'heure d'une routine à venir.
function prochainement(iso) {
  const d = new Date(iso), j = new Date(), demain = new Date(j); demain.setDate(j.getDate() + 1);
  const h = d.toLocaleTimeString(langueLocale(), { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === j.toDateString() ? t("app.temps.aujourd_hui_a", "Aujourd'hui à {h}", { h }) : d.toDateString() === demain.toDateString() ? t("app.temps.demain_a", "Demain à {h}", { h })
    : t("app.temps.date_a", "{d} à {h}", { d: d.toLocaleDateString(langueLocale(), { weekday: "long", day: "numeric", month: "short" }), h });
}

// L'accueil suit ce qui se passe, sans toucher à ce que l'utilisateur est en train d'écrire.
function rafraichirAccueil() {
  if (!$("#veillee")) return;
  majContenuHubTelephone();
  $("#mot-feu").textContent = motDuFeu();
  if (grandEcran()) CAMP.suivre();
  cartesAttente().then((h) => { if ($("#attente") && $("#attente").innerHTML !== h) $("#attente").innerHTML = h; }).catch(() => {});
}

// Toutes les conversations (téléphone ; sur PC, elles sont dans la colonne de gauche).
async function vueMessages() {
  titre(t("nav.messages", "Messages"));
  await chargerFils();
  $("#vue").innerHTML = `<div class="page messages-liste" id="messages-liste">${listeFils(true)}</div>`;
}

async function chargerFils() {
  const { fils, rangement } = await api("/api/fils");
  E.fils = fils; E.rangement = rangement;
  rendreCote();
  rafraichirAccueil(); ATELIER.suivre();
  if ($("#messages-liste")) $("#messages-liste").innerHTML = listeFils(true);
  return fils;
}

// Nom affiché d'une conversation : l'agent pour un échange privé, sinon le nom du fil.
function nomFil(f) {
  const nomA = (m) => E.agents[m.id || m]?.nom || m.id || m;
  return f.type === "prive" ? nomA(f.membres[0]) : f.type === "salon" ? t("app.routines.salon", "Salon {nom}", { nom: f.nom })
    : f.type === "dm" ? f.membres.map(nomA).join(" ↔ ") : f.nom;
}

// L'équipe, Majordome d'abord (c'est lui qui accueille), puis l'ordre du serveur.
const equipeRangee = () => Object.values(E.agents).sort((a, b) => (b.id === "majordome") - (a.id === "majordome"));

// Une ligne par agent : ce qu'il fait s'il est occupé, sinon votre dernier échange.
function sousAgent(id) {
  const etat = etatDe(id), f = E.fils.find((x) => x.id === "prive:" + id);
  return etat !== "repos" || !f?.dernier ? esc(libelleActivite(etat)) : apercuFil(f);
}

// Un masqué reste dans la page, caché : la recherche le retrouve.
const siMasque = (fil) => (LISTE.cache(fil) ? ` data-masque${E.voirMasques ? "" : " hidden"}` : "");
const masquesEquipe = () => LISTE.ligneMasques(Object.keys(E.agents).map((a) => "prive:" + a));
// Flamou (Majordome) et le Forgeron : les deux agents de base, à part, au-dessus de l'équipe créée.
const BASE = ["majordome", "forgeron"];
const CLE_FAVORIS = "flamou-favoris-agents";
function lireFavoris() {
  try {
    const l = JSON.parse(localStorage.getItem(CLE_FAVORIS) || "[]");
    return Array.isArray(l) ? l.filter((id) => typeof id === "string" && !BASE.includes(id)) : [];
  } catch { return []; }
}
function estFavori(id) { return BASE.includes(id) || lireFavoris().includes(id); }
function basculerFavori(id) {
  if (!id || BASE.includes(id)) return false;
  const liste = lireFavoris();
  const i = liste.indexOf(id);
  const ajoute = i === -1;
  if (ajoute) liste.push(id); else liste.splice(i, 1);
  try { localStorage.setItem(CLE_FAVORIS, JSON.stringify(liste)); } catch {}
  rendreCote();
  majContenuHubTelephone();
  return ajoute;
}
// Liste de gauche défilée : un trait et un fondu sous les pages, pour qu'une ligne ne paraisse jamais tranchée net.
document.querySelector("#cote .defile")?.addEventListener("scroll", (e) => document.getElementById("cote").classList.toggle("defile-haut", e.target.scrollTop > 2), { passive: true });
function heureHub(iso) {
  if (!iso) return "";
  const d = new Date(iso), maint = new Date();
  if (d.toDateString() === maint.toDateString()) return d.toLocaleTimeString(langueLocale(), { hour: "2-digit", minute: "2-digit" });
  const hier = new Date(maint); hier.setDate(maint.getDate() - 1);
  if (d.toDateString() === hier.toDateString()) return t("app.temps.hier", "Hier");
  return d.toLocaleDateString(langueLocale(), { day: "numeric", month: "short" });
}

// Accueil téléphone : grille Favoris & Établis en haut, liste des autres agents dessous, recherche rapide en bas.
function visuelEtabliHub(p) {
  const f = E.fils.find((x) => x.id === p.fil);
  const membres = (f?.membres || []).filter((id) => E.agents[id]);
  if (membres.length >= 2) {
    return `<span class="hub-etabli-visuel duo">${membres.slice(0, 2).map((m, i) => `<span class="hub-duo-item hub-duo-${i}">${av("agent:" + m, 36)}</span>`).join("")}</span>`;
  }
  if (membres.length === 1) {
    return `<span class="hub-etabli-visuel solo">${av("agent:" + membres[0], 46)}<span class="hub-etabli-pastille" aria-hidden="true">${ico("maison", 12)}</span></span>`;
  }
  return `<span class="hub-etabli-visuel vide" aria-hidden="true">${ico("maison", 26)}</span>`;
}

function apercuAgentHub(a, f) {
  const etat = etatDe(a.id);
  if (etat !== "repos" && ACTIVITES[etat]) { const lbl = libelleActivite(etat); return { html: `<span class="hub-etat-vif">${esc(lbl)}</span>`, brut: lbl }; }
  if (f?.dernier) {
    const brut = (f.dernier.auteur === "guilde" ? traduireMessageGuilde((f.dernier.affiche || f.dernier.texte).replace(/^Message de .+? :\n+/, "")) : VIS.enMots(f.dernier.texte)).replace(/\*\*/g, "");
    return { html: apercuFil(f), brut };
  }
  const role = (a.role && t("app.role." + a.role, a.role)) || t("app.x.disponible", "Disponible");
  return { html: `<span class="hub-apercu-doux">${esc(role)}</span>`, brut: role };
}

function contenuHubTelephone() {
  const favExtras = lireFavoris().filter((id) => E.agents[id]);
  const favIds = [...BASE.filter((id) => E.agents[id]), ...favExtras];
  const favSet = new Set(favIds);
  const etablis = CAMP.projets();

  const tuilesFav = favIds.map((id) => {
    const a = E.agents[id], fil = "prive:" + id, f = E.fils.find((x) => x.id === fil);
    const etat = etatDe(id), occupe = !["repos", "pause", "dort"].includes(etat);
    const nonLu = !!(f?.non_lus);
    return `<a class="hub-tuile${nonLu ? " non-lu" : ""}${occupe ? " actif-travail" : ""}${CONTROLE_PC.estEnMission(id) ? " en-mission-pc" : ""}" href="#/fil/${encodeURIComponent(fil)}"
        data-fil="${esc(fil)}" data-agent="${esc(id)}" data-filtre="${esc((a.nom + " " + (a.role || "")).toLowerCase())}">
      <span class="hub-avatar-cadre">${av("agent:" + id, 60)}${nonLu ? `<span class="hub-point-nonlu" aria-label="${t("app.x.nouveau_message", "Nouveau message")}"></span>` : occupe ? '<span class="hub-point-actif" aria-hidden="true"></span>' : ""}</span>
      <span class="hub-tuile-nom">${esc(a.nom)}</span></a>`;
  });

  const tuilesEtablis = etablis.map((p) => {
    return `<a class="hub-tuile hub-tuile-etabli${p.neuf ? " non-lu" : ""}${p.allumee ? " actif-travail" : ""}" href="#/projet/${encodeURIComponent(p.fil)}"
        data-fil="${esc(p.fil)}" data-filtre="${esc((p.nom + " etabli établi").toLowerCase())}">
      <span class="hub-avatar-cadre">${visuelEtabliHub(p)}${p.neuf ? `<span class="hub-point-nonlu" aria-label="${t("app.x.nouveau_message", "Nouveau message")}"></span>` : p.allumee ? '<span class="hub-point-actif" aria-hidden="true"></span>' : ""}</span>
      <span class="hub-tuile-nom">${esc(p.nom)}</span></a>`;
  });

  const tuiles = [...tuilesFav, ...tuilesEtablis];

  // Autres agents (hors favoris du haut), triés par activité récente puis ordre alphabétique.
  const autresBruts = Object.values(E.agents).filter((a) => !favSet.has(a.id));
  autresBruts.sort((a, b) => {
    const fa = E.fils.find((x) => x.id === "prive:" + a.id);
    const fb = E.fils.find((x) => x.id === "prive:" + b.id);
    const ta = fa?.dernier?.cree_le ? Date.parse(fa.dernier.cree_le) || 0 : 0;
    const tb = fb?.dernier?.cree_le ? Date.parse(fb.dernier.cree_le) || 0 : 0;
    if (tb !== ta) return tb - ta;
    return a.nom.localeCompare(b.nom, "fr");
  });
  const autres = LISTE.epinglesDabord(autresBruts, (a) => "prive:" + a.id);

  const lignes = autres.map((a) => {
    const fil = "prive:" + a.id, f = E.fils.find((x) => x.id === fil);
    const etat = etatDe(a.id), occupe = !["repos", "pause", "dort"].includes(etat);
    const nonLus = f?.non_lus || 0;
    const { html: apercuHtml, brut } = apercuAgentHub(a, f);
    const horo = f?.dernier?.cree_le ? heureHub(f.dernier.cree_le) : "";
    const filtre = (a.nom + " " + (a.role || "") + " " + brut).toLowerCase();
    return `<a class="hub-ligne${nonLus ? " non-lu" : ""}${occupe ? " actif-travail" : ""}${CONTROLE_PC.estEnMission(a.id) ? " en-mission-pc" : ""}" href="#/fil/${encodeURIComponent(fil)}"
        data-fil="${esc(fil)}" data-agent="${esc(a.id)}" data-filtre="${esc(filtre)}"${siMasque(fil)}>
      <span class="hub-ligne-av">${av("agent:" + a.id, 48)}${occupe ? '<span class="hub-point-actif" aria-hidden="true"></span>' : ""}</span>
      <span class="hub-ligne-corps">
        <span class="hub-ligne-haut"><span class="hub-ligne-nom">${esc(a.nom)}</span><span class="hub-ligne-meta">${LISTE.marques(fil)}${horo ? `<span class="hub-ligne-heure">${esc(horo)}</span>` : ""}</span></span>
        <span class="hub-ligne-bas"><span class="hub-ligne-apercu">${apercuHtml}</span>${nonLus ? `<span class="hub-badge">${nonLus > 99 ? "99+" : nonLus}</span>` : ""}</span>
      </span></a>`;
  }).join("");

  const sectionGrille = tuiles.length ? `<div class="hub-grille" id="hub-grille" role="list" aria-label="${esc(t("app.hub.favoris_aria", "Favoris et établis"))}">${tuiles.join("")}</div>` : "";
  const sectionListe = lignes
    ? `<div class="hub-liste" id="hub-liste" role="list" aria-label="${esc(t("app.hub.autres_agents_aria", "Autres agents"))}">${lignes}</div>`
    : `<div class="hub-vide-liste"><span>${esc(t("app.hub.tous_epingles", "Tous tes agents sont épinglés en haut."))}</span><a class="hub-lien-creer" href="#/creer-agent">${esc(t("app.hub.creer_agent_plus", "+ Créer un agent"))}</a></div>`;
  return `${sectionGrille}${tuiles.length ? '<div class="hub-separateur" aria-hidden="true"></div>' : ""}${sectionListe}${masquesEquipe()}<p class="hub-aucun" id="hub-aucun" hidden>${esc(t("app.hub.aucun_trouve", "Aucun agent ni établi trouvé."))}</p>`;
}

function htmlHubTelephone() {
  return `<div class="hub-contenu" id="hub-contenu">${contenuHubTelephone()}</div>
    <div class="hub-recherche-barre" role="search">
      <div class="hub-recherche-champ">
        ${ico("loupe", 17)}
        <input type="search" id="hub-filtre" placeholder="${esc(t("app.hub.rechercher_placeholder", "Rechercher un agent ou un établi…"))}" autocomplete="off" aria-label="${esc(t("app.hub.rechercher_aria", "Rechercher un agent ou un établi"))}">
        <button type="button" id="hub-filtre-effacer" class="hub-effacer" aria-label="${esc(t("app.hub.effacer_recherche", "Effacer la recherche"))}" hidden>${ico("croix", 14)}</button>
      </div>
    </div>`;
}

function filtrerHubTelephone() {
  const input = $("#hub-filtre"), contenu = $("#hub-contenu");
  if (!input || !contenu) return;
  const q = input.value.trim().toLowerCase();
  const btn = $("#hub-filtre-effacer");
  if (btn) btn.hidden = !q;
  let visiblesGrille = 0, visiblesListe = 0;
  contenu.querySelectorAll(".hub-tuile[data-filtre]").forEach((el) => {
    const ok = !q || el.dataset.filtre.includes(q);
    el.hidden = !ok;
    if (ok) visiblesGrille++;
  });
  contenu.querySelectorAll(".hub-ligne[data-filtre]").forEach((el) => {
    const ok = q ? el.dataset.filtre.includes(q) : !("masque" in el.dataset && !E.voirMasques);
    el.hidden = !ok;
    if (ok) visiblesListe++;
  });
  const grille = $("#hub-grille"), sep = contenu.querySelector(".hub-separateur"), aucun = $("#hub-aucun");
  if (grille) grille.hidden = visiblesGrille === 0;
  if (sep) sep.hidden = visiblesGrille === 0 || visiblesListe === 0;
  if (aucun) aucun.hidden = !q || (visiblesGrille + visiblesListe) > 0;
}

function majContenuHubTelephone() {
  const contenu = $("#hub-contenu");
  if (!contenu) return;
  contenu.innerHTML = contenuHubTelephone();
  filtrerHubTelephone();
}

function brancherHubTelephone() {
  const input = $("#hub-filtre"), btn = $("#hub-filtre-effacer");
  if (!input || input.dataset.branche) return;
  input.dataset.branche = "1";
  input.addEventListener("input", filtrerHubTelephone);
  btn?.addEventListener("click", () => { input.value = ""; filtrerHubTelephone(); input.focus(); });
}
function sectionsEquipe() {
  const favExtras = lireFavoris().filter((id) => E.agents[id]);
  const favs = [...BASE.filter((id) => E.agents[id]), ...favExtras];
  const autres = Object.keys(E.agents).filter((id) => !favs.includes(id));
  const long = favs.length > 3 ? " bloc-base-long" : "";
  return (favs.length ? `<div class="bloc-base${long}"><div class="etiquette-sec">${ico("etoile", 12)} ${esc(t("app.cote.favoris", "Favoris"))}</div>${lignesEquipe(favs)}</div>` : "")
    + (autres.length ? `<div class="etiquette-sec">${esc(t("app.cote.ton_equipe", "Ton équipe"))}</div>${lignesEquipe(autres)}` : "");
}
function lignesEquipe(ids = null) {
  const tous = LISTE.epinglesDabord(equipeRangee().filter((a) => !ids || ids.includes(a.id)), (a) => "prive:" + a.id);
  return tous.map((a) => {
    const f = E.fils.find((x) => x.id === "prive:" + a.id), fil = "prive:" + a.id;
    return `<a class="fil ligne-agent${E.fil === fil ? " actif" : ""}${etatDe(a.id) === "attend" ? " attend" : ""}${f?.non_lus ? " non-lu" : ""}${CONTROLE_PC.estEnMission(a.id) ? " en-mission-pc" : ""}" href="#/fil/${encodeURIComponent(fil)}"
        data-fil="${esc(fil)}" data-agent="${esc(a.id)}" data-filtre="${esc(a.nom.toLowerCase())}"${siMasque(fil)}>${av("agent:" + a.id, 38)}
      <span class="grandit"><span class="nom"><span>${esc(a.nom)}</span><span class="heure">${LISTE.marques(fil)}${f?.dernier ? heure(f.dernier.cree_le) : ""}</span></span>
      <span class="apercu">${sousAgent(a.id)}</span></span><span class="point"></span></a>`;
  }).join("");
}

const OUVERTES = ["a_faire", "en_cours", "relecture", "bloquee"];

// complet : avec les conversations privées (page Messages) ; sinon elles sont déjà dans la liste de l'équipe, juste au-dessus.
function listeFils(complet = false) {
  const ranges = LISTE.epinglesDabord(E.fils, (f) => f.id);
  const convs = ranges.filter((f) => (complet && f.type === "prive" && f.dernier) || f.type === "salon");
  const taches = ranges.filter((f) => f.type === "tache" && OUVERTES.includes(f.statut));
  const equipe = complet ? [] : Object.keys(E.agents).map((a) => "prive:" + a);      // PC : une seule ligne « Masqués » pour toute la colonne
  const etablis = complet ? [] : CAMP.projets();
  return (complet ? `<div class="etiquette-sec">${esc(t("app.cote.conversations", "Conversations"))}</div>${convs.map(ligneFil).join("")
      || `<p class="vide petit">${esc(t("app.cote.vide_conv", "Touche un agent, au campement, pour lui parler."))}</p>`}` : "")
    + (etablis.length ? `<div class="etiquette-sec">${esc(t("app.cote.etablis", "Établis"))}</div>${etablis.map(ligneEtabli).join("")}` : "")
    + (taches.length ? `<div class="etiquette-sec">${esc(t("app.cote.taches_cours", "Tâches en cours"))}</div>${taches.map(ligneFil).join("")}` : "")
    + LISTE.ligneMasques([...equipe, ...convs.map((f) => f.id), ...taches.map((f) => f.id)]);
}

// Un établi = une tente du campement : le même nom, le même groupe, et on arrive dans la tente.
function ligneEtabli(p) {
  const f = E.fils.find((x) => x.id === p.fil), membres = f ? f.membres : [];
  const etat = p.allumee ? t("app.cote.au_travail", "Au travail") : p.neuf ? t("app.cote.du_nouveau", "Du nouveau") : (p.n > 1 ? t("camp.agent_plus", "{n} agents", { n: p.n }) : t("camp.agent_un", "{n} agent", { n: p.n }));
  return `<a class="fil ligne-etabli${decodeURIComponent(location.hash) === "#/projet/" + p.fil ? " actif" : ""}${p.neuf ? " non-lu" : ""}" href="#/projet/${encodeURIComponent(p.fil)}" data-fil="${esc(p.fil)}"
      data-filtre="${esc(p.nom.toLowerCase())}"><span class="groupe-avatars">${membres.slice(0, 3).map((m) => av("agent:" + m, 24)).join("")}</span>
    <span class="grandit"><span class="nom"><span>${esc(p.nom)}</span><span class="heure">${f?.dernier ? heure(f.dernier.cree_le) : ""}</span></span>
    <span class="apercu">${esc(etat)}</span></span><span class="point"></span></a>`;
}

function ligneFil(f) {
  const seul = f.type === "prive" ? f.membres[0] : f.type === "tache" ? f.responsable || f.membres[0] : null;
  const avs = seul ? av("agent:" + seul, 40)
    : `<span class="groupe-avatars">${f.membres.slice(0, 3).map((m) => av("agent:" + m, 24)).join("")}</span>`;
  return `<a class="fil${E.fil === f.id ? " actif" : ""}${f.non_lus ? " non-lu" : ""}" href="#/fil/${encodeURIComponent(f.id)}" data-fil="${esc(f.id)}"
      data-filtre="${esc(nomFil(f).toLowerCase())}"${siMasque(f.id)}>${avs}
    <span class="grandit"><span class="nom"><span>${esc(nomFil(f))}</span><span class="heure">${LISTE.marques(f.id)}${f.dernier ? heure(f.dernier.cree_le) : ""}</span></span>
    <span class="apercu">${apercuFil(f)}</span></span><span class="point"></span></a>`;
}

// Le corps d'une carte de tâche : les étiquettes écrites par le serveur sont traduites, jamais ce que l'agent a écrit après elles.
const ETIQUETTES_CORPS = [["demande_origine", "Demande d'origine :"], ["criteres_reussite", "Critères de réussite :"], ["criteres", "Critères :"], ["demande", "Demande :"], ["titre", "Titre :"],
  ["importance_normale", "Importance : normale"], ["importance_haute", "Importance : haute"], ["fait", "Fait :"], ["fichiers", "Fichiers :"], ["preuves", "Preuves :"], ["problemes", "Problèmes ouverts :"],
  ["consigne_fin", "Quand c'est fini, appelle passer_la_main (prochain = demandeur). Si tu es bloqué, maj_tache."],
  ["consigne_relire", "Vérifie le résultat (lis les fichiers ; pour du code, tu es dans la même copie), puis appelle relire."]];
function corpsTraduit(txt) {
  if (!txt || langueActuelle() === "fr") return txt;
  return txt.split("\n").map((l) => {
    const p = l.match(/^Passation de (.+) :$/);
    if (p) return t("app.corps.passation", "Passation de {qui} :", { qui: p[1] });
    const tiret = l.startsWith("- ") ? "- " : "", reste = l.slice(tiret.length), e = ETIQUETTES_CORPS.find(([, x]) => reste.startsWith(x));
    return e ? tiret + t("app.corps." + e[0], e[1]) + reste.slice(e[1].length) : l;
  }).join("\n");
}

function traduireMessageGuilde(txt) {
  if (!txt || langueActuelle() === "fr") return txt;
  let r;
  if ((r = txt.match(/^T-(\d+) « (.+?) » confiée à (.+?) par (.+?)\.(?: Elle démarrera quand (.+?) sera terminée\.)?$/))) {
    const base = t("app.tache.msg_confiee_par", "T-{n} « {titre} » confiée à {qui} par {par}.", { n: r[1], titre: r[2], qui: nomAgentAffiche(r[3] === "Forgeron" ? "forgeron" : "", r[3]), par: nomAgentAffiche(r[4] === "Forgeron" ? "forgeron" : "", r[4]) });
    return r[5] ? base + " " + t("app.tache.msg_demarrera_apres", "Elle démarrera quand {apres} sera terminée.", { apres: r[5] }) : base;
  }
  if ((r = txt.match(/^T-(\d+) « (.+?) » confiée à (.+?)\.?$/))) {
    return t("app.tache.msg_confiee", "T-{n} « {titre} » confiée à {qui}.", { n: r[1], titre: r[2], qui: nomAgentAffiche(r[3] === "Forgeron" ? "forgeron" : "", r[3]) });
  }
  if ((r = txt.match(/^(?:ALERTE : )?T-(\d+) « (.+?) » est terminée par (.+?)\.?$/))) {
    return t("app.tache.msg_terminee", "T-{n} « {titre} » est terminée par {qui}.", { n: r[1], titre: r[2], qui: nomAgentAffiche(r[3] === "Forgeron" ? "forgeron" : "", r[3]) });
  }
  if ((r = txt.match(/^(?:ALERTE : )?T-(\d+) « (.+?) » est bloquée \((.*)\)/))) {
    return t("app.tache.msg_bloquee", "T-{n} « {titre} » est bloquée ({raison}).", { n: r[1], titre: r[2], raison: r[3] });
  }
  if ((r = txt.match(/^T-(\d+) « (.+?) » démarre : (.+?)\.?$/))) {
    return t("app.tache.msg_demarre", "T-{n} « {titre} » démarre : {quoi}.", { n: r[1], titre: r[2], quoi: r[3] });
  }
  if ((r = txt.match(/^Nouvelle tâche T-(\d+) pour toi, confiée par [\s\S]*?\nTitre : (.*)/)))
    return t("app.tache.msg_nouvelle", "Nouvelle tâche T-{n} : {titre}", { n: r[1], titre: r[2] });
  return txt;
}

function apercuFil(f) {
  const d = f.dernier;
  // « 📎 nom » (pièce jointe, écrit par le serveur) s'affiche avec l'icône du trombone, comme le reste de l'interface.
  // Un message de Guilde « Message de X (routine…) : … » : l'aperçu montre directement ce qu'il dit.
  const brut0 = d ? (d.auteur === "guilde" ? (d.affiche || d.texte).replace(/^Message de .+? :\n+/, "") : VIS.enMots(d.texte)).replace(/\*\*/g, "") : "";
  const brut = d && d.auteur === "guilde" ? traduireMessageGuilde(brut0) : brut0;
  const texte = d ? esc(brut.slice(0, 120)).replace(/^📎 /, ico("trombone", 13) + " ") : "";
  const nomD = d ? nomAgentAffiche(d.auteur === "agent:forgeron" ? "forgeron" : "", d.nom) : "";
  return d ? `${d.auteur === "utilisateur" ? t("app.cote.toi_prefixe", "Toi : ") : f.type === "prive" ? "" : esc(nomD) + " : "}${texte}` : `<i>${esc(t("app.cote.pas_de_message", "pas encore de message"))}</i>`;
}

function rendreCote() {
  if ($("#cote").hidden) return;
  $("#liste-equipe").innerHTML = sectionsEquipe();
  $("#liste-fils").innerHTML = listeFils();
  filtrer();
  titrerCote();
  CONTROLE_PC.appliquerAbsences();
}

function marquerFilActif(id) {
  document.querySelectorAll("#cote .fil").forEach((x) => x.classList.toggle("actif", x.dataset.fil === id));
}

function filtrer() {
  const q = ($("#filtre")?.value || "").trim().toLowerCase();
  document.querySelectorAll("#cote [data-filtre]").forEach((x) => { x.hidden = q ? !x.dataset.filtre.includes(q) : "masque" in x.dataset && !E.voirMasques; });
}

let rechargement = null;
function rafraichirCote() {      // après un nouveau message : la liste suit, sans recharger à chaque morceau
  clearTimeout(rechargement);
  rechargement = setTimeout(() => chargerFils().catch(() => {}), 400);
}

// --- Qui répond dans une conversation : IA locale (sur ce PC) ou externe (abonnement ou clé d'API) ----------

const NOMS_IA = { claude: "Claude", grok: "Grok", chatgpt: "ChatGPT", gemini: "Gemini", mistral: "Mistral" };

// L'état de l'IA de ce PC vient tel quel du serveur (inst.ia : code, nom, texte, aide, boutons, avance) : rien n'est deviné ici.
const iaLocale = () => E.inst.ia || { code: "", nom: "", court: "", texte: "", aide: "", boutons: [] };
const nomLocal = () => { const n = iaLocale().nom; return (!n || n === "Modèle local") ? t("nav.modele_local", "Modèle local") : n; };
const PASTILLES_IA = { dort: "dort", occupe: "pause", changement: "pause", demarrage: "pause", telechargement: "pause", arrete: "pause", aucune: "coupe", panne: "coupe" };
const pastilleIA = () => E.inst.arret_global ? "coupe" : PASTILLES_IA[iaLocale().code] || "";

// Suivi en direct du téléchargement initial du modèle dans l'application (campement et conversations locales).
const DL_APP = { actif: null, historique: {}, minuteur: null, etaitEnCours: false };

function formaterDureeDLApp(secondes) {
  if (!Number.isFinite(secondes) || secondes <= 0 || secondes >= 86400) return "";
  if (secondes < 45) return t("app.x.moins_min", "moins d'1 min");
  if (secondes < 90) return "~1 min";
  if (secondes < 3600) return `~${Math.round(secondes / 60)} min`;
  const h = Math.floor(secondes / 3600);
  const m = Math.round((secondes % 3600) / 60);
  return m ? `~${h} h ${m} min` : `~${h} h`;
}

function estimerTempsRestantApp(t) {
  if (!t || t.etat !== "en cours") return "";
  const cle = t.id || t.nom || "dl";
  const fait = Number(t.fait || 0), total = Number(t.total || 0);
  if (!total || fait >= total) return "";
  const maintenant = Date.now();
  let hist = DL_APP.historique[cle] || [];
  if (hist.length && fait < hist[hist.length - 1].fait) hist = [];
  if (!hist.length || maintenant - hist[hist.length - 1].t >= 900) {
    hist.push({ t: maintenant, fait });
    if (hist.length > 7) hist.shift();
    DL_APP.historique[cle] = hist;
  }
  if (hist.length < 2) return "";
  const dt = (hist[hist.length - 1].t - hist[0].t) / 1000;
  const df = hist[hist.length - 1].fait - hist[0].fait;
  if (dt < 1.2 || df <= 0) return "";
  const debit = df / dt;
  if (debit < 50_000) return "";
  return formaterDureeDLApp((total - fait) / debit);
}

const estTelechargementInitialApp = () => !E.inst.arret_global && iaLocale().code === "telechargement";

async function rafraichirTelechargementApp() {
  try {
    const d = await api("/api/ia");
    const tels = Array.isArray(d?.telechargements) ? d.telechargements : [];
    DL_APP.actif = tels.find((t) => t.etat === "en cours") || null;
    montrerAvisIA();
  } catch { /* silencieux */ }
}

function suivreTelechargementApp() {
  const code = iaLocale().code;
  if (estTelechargementInitialApp()) {
    DL_APP.etaitEnCours = true;
    if (!DL_APP.minuteur) {
      rafraichirTelechargementApp();
      DL_APP.minuteur = setInterval(() => {
        if (!estTelechargementInitialApp()) {
          clearInterval(DL_APP.minuteur); DL_APP.minuteur = null;
          return;
        }
        rafraichirTelechargementApp();
      }, 1800);
    }
    return;
  }
  if (DL_APP.minuteur) { clearInterval(DL_APP.minuteur); DL_APP.minuteur = null; }
  DL_APP.actif = null;
  if (DL_APP.etaitEnCours && ["pret", "dort", "cle"].includes(code)) {
    DL_APP.etaitEnCours = false;
    toast(t("app.x.ton_modele_est_pret_tu", "Ton modèle est prêt, tu peux discuter avec Flamou !"));
  } else if (DL_APP.etaitEnCours && !["demarrage", "changement"].includes(code)) {
    DL_APP.etaitEnCours = false;
  }
}

function carteTelechargementAppHtml(e) {
  const t = DL_APP.actif;
  const nom = (t && t.nom) || e.nom || trad("sm.modele_ia", "Modèle IA");
  const total = Number(t?.total || 0), fait = Math.max(0, Number(t?.fait || 0));
  const pct = total > 0 ? Math.max(0, Math.min(100, Math.round((fait / total) * 100)))
    : (e.avance !== null && e.avance !== undefined ? Math.max(0, Math.min(100, Math.round(Number(e.avance)))) : 0);
  const volume = total > 0 ? `${enGo(fait)} / ${enGo(total)}` : (fait > 0 ? enGo(fait) : "");
  const eta = t ? estimerTempsRestantApp(t) : "";
  const meta = [volume, eta ? `${trad("app.x.pret_dans", "prêt dans {a}", { a: eta })}` : ""].filter(Boolean).join(" · ");
  return `<div class="carte-dl-ia" role="status" aria-live="polite">
    <div class="carte-dl-ia-haut">
      <span class="carte-dl-ia-ico">${ico("importer", 18)}</span>
      <div class="carte-dl-ia-titre">
        <b>${esc(nom)}</b>
        <span>${trad("app.x.modele_en_cours_installation_flamou", "Modèle en cours d'installation… Flamou sera prêt à répondre dès la fin du téléchargement.")}</span>
      </div>
      <span class="carte-dl-ia-pct">${pct}&nbsp;%</span>
    </div>
    <div class="carte-dl-ia-piste" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}" aria-label="${trad("app.x.installation_de", "Installation de {a}", { a: esc(nom) })}">
      <div class="carte-dl-ia-barre" style="width:${Math.max(2, pct)}%"></div>
    </div>
    ${meta ? `<div class="carte-dl-ia-meta">${esc(meta)}</div>` : ""}
  </div>`;
}

function synchroniserSaisieDL(externe) {
  const bloquer = estTelechargementInitialApp();
  [["#saisie-equipe", false], ["#saisie", Boolean(externe)]].forEach(([sel, estExterne]) => {
    const form = $(sel);
    if (!form) return;
    const zone = form.querySelector("textarea");
    const btn = form.querySelector('button[type="submit"]');
    const doitBloquer = bloquer && !estExterne;
    form.classList.toggle("saisie-attente-ia", doitBloquer);
    if (zone) {
      if (doitBloquer) {
        if (zone.dataset.bloqueDl !== "1") {
          zone.dataset.placeholderOrig = zone.placeholder || "";
          zone.dataset.bloqueDl = "1";
        }
        zone.disabled = true;
        zone.placeholder = t("app.x.installation_du_modele_en_cours", "Installation du modèle en cours…");
      } else if (zone.dataset.bloqueDl === "1") {
        zone.disabled = false;
        zone.placeholder = zone.dataset.placeholderOrig || "";
        delete zone.dataset.bloqueDl;
      }
    }
    if (btn) {
      if (doitBloquer) {
        btn.disabled = true;
        btn.dataset.bloqueDl = "1";
      } else if (btn.dataset.bloqueDl === "1") {
        btn.disabled = false;
        delete btn.dataset.bloqueDl;
      }
    }
  });
}

// Ce qui empêche l'IA de répondre, avec de quoi le régler : sur l'accueil et dans les conversations.
function avisIA(dansConversation = false) {
  const e = iaLocale();
  if (E.inst.arret_global || !["aucune", "telechargement", "demarrage", "changement", "arrete", "panne"].includes(e.code)) return "";
  if (e.code === "telechargement") return carteTelechargementAppHtml(e);
  return `<div class="avis-ia ${e.code === "panne" ? "rouge" : ""}" role="status"><span class="ci-ico">${ico(e.code === "panne" ? "attention" : "puce", 18)}</span>
    <div class="grandit"><b>${esc(e.texte)}</b><small>${esc(SOL.phraseAvis(e, dansConversation) || e.aide)}</small>
      ${e.avance !== null && e.avance !== undefined ? `<div class="jauge"><b style="width:${e.avance}%"></b></div>` : ""}</div>${boutonsIA({ boutons: SOL.boutonsAvis(e, dansConversation) })}</div>`;
}
const boutonsIA = (e) => e.boutons?.length ? `<div class="avis-boutons">${e.boutons.map((b, i) => `<button type="button" class="bouton petit${i ? "" : " principal"}" data-action="${esc(b.action)}"
  ${b.id ? `data-id="${esc(b.id)}"` : ""} ${b.nom ? `data-nom="${esc(b.nom)}"` : ""}>${esc(b.texte)}</button>`).join("")}</div>` : "";
function montrerAvisIA() {
  const m = E.filInfo?.modele, externe = E.fil && m && !["local", "auto"].includes(m) && iaLocale().nom !== NOMS_IA[m.replace("api:", "")];
  document.querySelectorAll(".place-avis-ia").forEach((x) => {
    const ici = Boolean(x.closest(".bas-conv")), voulu = externe && ici ? "" : avisIA(ici);          // une IA externe répond ici : celle du PC n'y change rien
    if (x.dataset.vu !== voulu) { x.dataset.vu = voulu; x.innerHTML = voulu; }
  });
  synchroniserSaisieDL(externe);
}

function libelleModele(m) {
  if (m === "claude") return `${ico("etincelle", 13)}<span class="nom-modele">Claude</span>`;
  if (m === "auto") return `${ico("aiguillage", 13)}<span class="nom-modele">Auto</span>`;
  if (m?.startsWith("api:")) return `${ico("globe", 13)}<span class="nom-modele">${esc(NOMS_IA[m.slice(4)] || m.slice(4))}</span>`;
  return `${ico("puce", 13)}<span class="nom-modele">${esc(nomLocal())}</span><i class="pastille ${pastilleIA()}"></i>`;
}

function majPuceModele() {
  const c = $("#puce-modele");
  if (c && E.filInfo) c.innerHTML = libelleModele(E.filInfo.modele) + ico("chevron", 11, "chevron");
  montrerAvisIA();
}

// État de la fenêtre de choix : étape affichée, dernière lecture de /api/ia, recherche Hugging Face.
const CI = { fil: null, etape: "accueil", fichier: null, trouvees: null, source: null, d: null, f: null, hf: null, modeles: {}, minuteur: null };

// fil : la conversation dont on choisit l'IA ; null depuis la page Intelligence (tout le PC), où elle s'ouvre à l'étape voulue.
async function ouvrirChoixIA(fil, etape = "accueil") {
  CI.fil = fil; CI.etape = etape; CI.hf = null; CI.source = null;
  let p = $("#choix-ia");
  if (!p) {
    p = document.createElement("div"); p.id = "choix-ia"; p.className = "choix-ia verre"; p.setAttribute("role", "dialog");
    p.setAttribute("aria-label", t("etat_ia.btn_choisir_ia", "Choisir une IA"));
    document.body.append(p);
  }
  placerChoixIA();
  p.innerHTML = `<p class="vide">${t("commun.chargement", "Chargement…")}</p>`;
  p.hidden = false;
  $("#puce-modele")?.setAttribute("aria-expanded", "true");
  await relireIA();
}

function placerChoixIA() {
  const p = $("#choix-ia"), puce = $("#puce-modele");
  if (!p) return;
  const large = Math.min(440, innerWidth - 24);
  p.style.width = large + "px";
  if (!puce) { p.style.top = Math.min(90, innerHeight * .1) + "px"; p.style.left = (innerWidth - large) / 2 + "px"; return; }
  const r = puce.getBoundingClientRect();
  p.style.top = r.bottom + 10 + "px";
  p.style.left = Math.max(12, Math.min(innerWidth - large - 12, r.left + r.width / 2 - large / 2)) + "px";
}

function fermerChoixIA() {
  const p = $("#choix-ia");
  if (p) p.hidden = true;
  clearTimeout(CI.minuteur);
  $("#puce-modele")?.setAttribute("aria-expanded", "false");
}

async function relireIA() {
  CI.d = await api("/api/ia");
  if ($("#section-intelligence")) dessinerPageIA();
  CHEMIN.relireIA();
  rendreChoixIA();
  // Pendant un changement de modèle ou un téléchargement, la fenêtre se met à jour toute seule.
  clearTimeout(CI.minuteur);
  if (!$("#choix-ia")?.hidden && (CI.d.bascule || CI.d.telechargements.some((t) => t.etat === "en cours"))) {
    CI.minuteur = setTimeout(() => relireIA().catch(() => {}), 1500);
  }
}

const enteteCI = (titre, retour = "accueil") => `<div class="ci-tete">${!CI.fil && retour === "accueil" ? "" : `<button class="rond" data-action="ci-etape" data-etape="${retour}" aria-label="${t("nav.retour", "Retour")}">${ico("retour", 16)}</button>`}
  <b>${titre}</b><button class="rond" data-action="ci-fermer" aria-label="${t("medias.fermer", "Fermer")}">${ico("croix", 15)}</button></div>`;

function rendreChoixIA() {
  const p = $("#choix-ia");
  if (!p || p.hidden || !CI.d) return;
  const actuel = E.fil === CI.fil ? E.filInfo?.modele : null;
  const v = { accueil: htmlCIAccueil, local: htmlCILocal, telecharger: htmlCITelecharger, externe: htmlCIExterne, reglage: htmlCIReglage, source: htmlCISource }[CI.etape];
  p.innerHTML = v(actuel);
  placerChoixIA();
  p.querySelector("[data-focus]")?.focus();
}

function htmlCIAccueil(actuel) {
  const local = !actuel || actuel === "local";
  const abo = CI.d.abonnement;
  return `<div class="ci-tete"><b>${t("app.x.qui_repond_dans_cette_conversation", "Qui répond dans cette conversation ?")}</b><button class="rond" data-action="ci-fermer" aria-label="${t("medias.fermer", "Fermer")}">${ico("croix", 15)}</button></div>
    <button class="ci-choix${local ? " actif" : ""}" data-action="ci-etape" data-etape="local">
      <span class="ci-ico">${ico("puce", 20)}</span><span class="grandit"><b>${t("app.panneau.ia_locale", "IA locale")}</b>
      <small>${t("app.x.sur_ce_pc_privee_gratuite", "Sur ce PC · privée, gratuite, sans internet{a}", { a: local ? ` ${t("app.x.en_ce_moment", "· en ce moment : {a}", { a: esc(nomLocal()) })}` : "" })}</small></span>${ico("chevron", 14)}</button>
    <button class="ci-choix${!local && actuel !== "auto" ? " actif" : ""}" data-action="ci-etape" data-etape="externe">
      <span class="ci-ico">${ico("globe", 20)}</span><span class="grandit"><b>${t("app.x.ia_externe", "IA externe")}</b>
      <small>${t("app.x.claude_grok_chatgpt_gemini_mistral", "Claude, Grok, ChatGPT, Gemini, Mistral · par {a}clé d'API{b}", { a: abo ? t("app.x.abonnement_ou", "abonnement ou ") : "", b: !local && actuel !== "auto" ? ` ${t("app.x.en_ce_moment", "· en ce moment : {a}", { a: esc(NOMS_IA[actuel.replace("api:", "")] || "Claude") })}` : "" })}</small></span>${ico("chevron", 14)}</button>
    ${abo?.actif ? `<button class="ci-choix petit${actuel === "auto" ? " actif" : ""}" data-action="ci-utiliser" data-modele="auto">
      <span class="ci-ico">${ico("aiguillage", 17)}</span><span class="grandit"><b>${t("app.x.automatique", "Automatique")}</b>
      <small>${t("app.x.ia_locale_repond_claude_abonnement", "L'IA locale répond ; Claude (abonnement) prend le relais quand elle est arrêtée.")}</small></span>${actuel === "auto" ? ico("coche", 16) : ""}</button>` : ""}`;
}

function htmlCILocal(actuel) {
  const d = CI.d, enCours = d.bascule?.startsWith("modele:") ? d.bascule.slice(7) : null;
  const etat = (m) => {
    if (enCours === m.id) return `<span class="etiquette"><span class="tourne"></span>${t("app.x.demarrage", "Démarrage…")}</span>`;
    if (m.actif) return `<span class="etiquette ok">${esc({ dort: t("app.x.en_veille", "En veille"), occupe: t("etat_ia.occupe_court", "Occupé"), panne: t("app.x.en_panne", "En panne"), demarrage: t("etat_ia.demarre_court", "Démarre") }[d.etat.code] || t("app.x.en_service", "En service"))}</span>`;
    return m.complet ? "" : `<span class="etiquette haute">${t("app.x.incomplet", "Incomplet")}</span>`;
  };
  const bouton = (m) => {
    if (d.bascule || !m.complet) return "";
    if (m.actif) return !CI.fil || !actuel || actuel === "local" ? ico("coche", 16) : `<button class="bouton petit" data-action="ci-utiliser" data-modele="local">${t("app.x.utiliser_ici", "Utiliser ici")}</button>`;
    return `${m.principal ? "" : `<button class="rond" data-action="ci-retirer" data-id="${esc(m.id)}" data-nom="${esc(m.nom)}" data-taille="${esc(m.taille)}" aria-label="${t("app.x.supprimer", "Supprimer {a}", { a: esc(m.nom) })}">${ico("corbeille", 14)}</button>`}
      <button class="bouton petit" data-action="ci-local" data-id="${esc(m.id)}" data-nom="${esc(m.nom)}">${t("sm.utiliser", "Utiliser")}</button>`;
  };
  const dejaLa = new Set(d.telechargements.filter((t) => t.etat !== "fini").map((t) => t.nom));
  const locaux = d.locaux.filter((m) => m.complet || !dejaLa.has(m.nom)), telech = d.telechargements.filter((t) => t.etat !== "fini").map(ligneTelechargement).join("");
  const dernier = d.dernier && !d.dernier.ok && d.dernier.mode.startsWith("modele:") ? `<p class="ci-note rouge">${t("app.x.le_dernier_changement_pas_abouti", "{a} Le dernier changement n'a pas abouti : {b}", { a: ico("attention", 14), b: esc(d.dernier.message) })}</p>` : "";
  return `${enteteCI(t("app.panneau.ia_locale", "IA locale"))}
    <div class="ci-liste">${d.source ? `<div class="ci-ligne actif"><span class="ci-ico">${ico("maison", 17)}</span><div class="grandit"><b>${esc(nomLocal())}</b><small>${esc(nomSource(d.source))}</small></div>
      <button class="bouton petit" data-action="ia-source-quitter">${t("app.x.ne_plus_utiliser", "Ne plus utiliser")}</button></div>` : ""}${locaux.length ? locaux.map((m) => `<div class="ci-ligne${m.actif ? " actif" : ""}"><span class="ci-ico">${ico("puce", 17)}</span>
      <div class="grandit"><b>${esc(m.nom)}</b><small>${esc(m.taille)}${m.vision ? t("app.x.voit_les_images", " · voit les images") : ""}</small></div>${etat(m)}${bouton(m)}</div>`).join("")
      : telech || d.source ? "" : `<p class="vide">${t("app.x.aucun_modele_sur_ce_pc", "Aucun modèle sur ce PC pour l’instant.")}</p>`}${telech}</div>
    ${dernier}<p class="ci-note">${t("app.x.ton_pc_fait_tourner_un", "Ton PC fait tourner un modèle à la fois : en changer vaut pour toutes les conversations locales.")}</p>
    <div class="ci-actions"><button class="bouton" data-action="ci-etape" data-etape="telecharger">${t("app.x.telecharger", "{a} Télécharger", { a: ico("importer", 15) })}</button>
      <button class="bouton" data-action="ci-importer">${t("app.x.importer_un_fichier", "{a} Importer un fichier", { a: ico("document", 15) })}</button>
      <button class="bouton" data-action="ci-etape" data-etape="source">${ico("maison", 15)} Ollama, LM Studio…</button>
      <input type="file" id="ci-fichier" accept=".gguf" hidden></div>
    <div class="ci-envoi" id="ci-envoi" hidden><small id="ci-envoi-txt"></small><div class="jauge"><b id="ci-envoi-jauge"></b></div></div>`;
}

const enGo = (o) => unites(o < 1e9 ? `${Math.round(o / 1e6)} Mo` : `${(o / 1e9).toFixed(1).replace(".", ",")} Go`);
const nomSource = (s) => `${t("app.x.par", "Par {a} · {b}", { a: { ollama: "Ollama", lmstudio: "LM Studio" }[s.genre] || t("app.x.une_adresse_compatible", "une adresse compatible"), b: s.url.replace(/^https?:\/\//, "") })}`;
function ligneTelechargement(t) {
  const pct = t.total ? Math.min(100, Math.round(100 * t.fait / t.total)) : 0, coupe = ["interrompu", trad("app.routines.res.echec", "échec")].includes(t.etat);
  const texte = t.etat === "en cours" ? `${enGo(t.fait)}${t.total ? ` ${trad("app.x.sur", "sur {a} · {b} %", { a: enGo(t.total), b: pct })}` : ""}` : t.etat === "fini" ? trad("app.x.telecharge", "Téléchargé")
    : coupe ? `${trad("app.x.arrete", "Arrêté à {a} %{b}", { a: pct, b: t.erreur ? ` : ${esc(t.erreur)}` : trad("app.x.il_peut_reprendre", ", il peut reprendre") })}` : trad("app.x.annule", "Annulé");
  return `<div class="ci-ligne"><span class="ci-ico">${ico("importer", 17)}</span><div class="grandit"><b>${esc(t.nom)}</b><small>${texte}</small>
      ${t.total && t.etat !== "fini" ? `<div class="jauge"><b style="width:${pct}%"></b></div>` : ""}</div>
      ${coupe ? `<button class="bouton petit" data-action="ia-reprendre" data-id="${t.id}">${trad("app.routines.reprendre", "Reprendre")}</button>` : ""}
      <button class="rond" data-action="ci-annuler" data-id="${t.id}" data-etat="${t.etat}" aria-label="${t.etat === "fini" ? trad("app.x.effacer_de_la_liste", "Effacer de la liste") : trad("inst.annuler", "Annuler")}">${ico("croix", 14)}</button></div>`;
}

// Une IA déjà installée (Ollama, LM Studio) ou une adresse au format OpenAI : on cherche, puis on choisit un modèle.
function htmlCISource() {
  const s = CI.source || {}, t = CI.trouvees;
  const listeModeles = (x) => x.modeles.length ? x.modeles.map((m) => `<div class="ci-ligne"><span class="ci-ico">${ico("puce", 17)}</span><div class="grandit"><b>${esc(m.nom)}</b>
      <small class="${m.avis ? "attention" : ""}">${esc(m.avis || trad("app.x.pret_pour_des_agents", "Prêt pour des agents"))}</small></div>
      <button class="bouton petit" data-action="ia-source" data-genre="${x.genre}" data-url="${esc(x.url)}" data-modele="${esc(m.id)}" data-nom="${esc(m.nom)}" data-avis="${esc(m.avis || "")}">${trad("sm.utiliser", "Utiliser")}</button></div>`).join("")
    : `<p class="vide">${trad("app.x.aucun_modele_installes_en_un", "Aucun modèle : installes-en un dans cette application.")}</p>`;
  return `${enteteCI(trad("app.x.une_ia_deja_installee", "Une IA déjà installée"), CI.fil ? "local" : "accueil")}
    ${t === null ? `<p class="vide">${trad("app.x.recherche_ollama_et_de_lm", "Recherche d'Ollama et de LM Studio…")}</p>` : t.length ? t.map((x) => `<h5 class="ci-titre">${esc(x.nom)}</h5><div class="ci-liste">${listeModeles(x)}</div>`).join("")
      : `<p class="ci-note">${trad("app.x.ni_ollama_ni_lm_studio", "Ni Ollama ni LM Studio ne répond sur ce PC. Si tu les as, ouvre-les (dans LM Studio, démarre aussi son serveur), puis cherche de nouveau.")}</p>`}
    <div class="ci-actions"><button class="bouton" data-action="ia-detecter">${trad("app.x.chercher_de_nouveau", "Chercher de nouveau")}</button></div>
    <h5 class="ci-titre">${trad("app.x.une_autre_adresse_compatible_openai", "Une autre adresse, compatible OpenAI")}</h5>
    <form class="ci-adresse" id="ci-adresse"><input type="text" id="ci-url" placeholder="http://192.168.1.20:8000" value="${esc(s.url || "")}" autocomplete="off" spellcheck="false" aria-label="${trad("app.x.adresse", "Adresse")}">
      <input type="password" id="ci-url-cle" placeholder="${trad("app.x.cle_si_elle_en_demande", "Clé, si elle en demande une")}" autocomplete="off" aria-label="${trad("app.x.cle_si_adresse_en_demande", "Clé, si l'adresse en demande une")}">
      <button class="bouton" type="submit">${trad("app.x.voir_ses_modeles", "Voir ses modèles")}</button></form>
    ${s.modeles ? `<div class="ci-liste">${listeModeles({ ...s, genre: "openai" })}</div>` : ""}
    <p class="ci-note">${trad("app.x.ce_modele_repondra_pour_toute", "Ce modèle répondra pour toute l'équipe, à la place de celui de ce PC. À une adresse hors de chez toi, tes messages partent chez elle.")}</p>`;
}

function htmlCITelecharger() {
  const h = CI.hf || {};
  let corps = `<p class="ci-note">${t("app.x.les_modeles_viennent_de_hugging", "Les modèles viennent de Hugging Face, au format GGUF. Cherche par nom : gemma, mistral, qwen, llama…")}</p>`;
  if (h.charge) corps = `<p class="vide">${t("app.x.recherche", "Recherche…")}</p>`;
  else if (h.depot && h.fichiers) {
    corps = `<div class="ci-sous"><button class="lien" data-action="ci-hf-retour">${t("app.x.resultats", "{a} Résultats", { a: ico("retour", 13) })}</button><b>${esc(h.depot)}</b></div>
      <div class="ci-liste">${h.fichiers.length ? h.fichiers.map((f) => `<div class="ci-ligne"><div class="grandit"><b class="mono">${esc(f.fichier.split("/").pop())}</b>
        <small>${esc(f.taille)}${/Q4_K_M/i.test(f.fichier) ? t("app.x.bon_compromis_taille_et_qualite", " · bon compromis taille et qualité") : ""}</small>
        ${f.avis ? `<small class="avis-pc ${f.avis.niveau}">${esc(f.avis.texte)}</small>` : ""}</div>
        <button class="bouton petit" data-action="ci-hf-telecharger" data-fichier="${esc(f.fichier)}" data-niveau="${f.avis?.niveau || ""}" data-avis="${esc(f.avis?.texte || "")}">${t("medias.telecharger", "Télécharger")}</button></div>`).join("")
        : `<p class="vide">${t("app.x.aucun_fichier_gguf_dans_ce", "Aucun fichier .gguf dans ce dépôt.")}</p>`}</div>
      <p class="ci-note">${t("app.x.plus_le_fichier_est_petit", "Plus le fichier est petit, plus il est rapide, au prix d'un peu de qualité. {{PRODUIT}} reprend un téléchargement coupé, et vérifie le fichier à l'arrivée.")}</p>`;
  } else if (h.depots) {
    corps = `<div class="ci-liste">${h.depots.length ? h.depots.map((r) => `<button class="ci-ligne bouton-ligne" data-action="ci-hf-depot" data-depot="${esc(r.depot)}">
      <span class="ci-ico">${ico("boite", 17)}</span><div class="grandit"><b>${esc(r.depot.split("/")[1])}</b><small>${t("app.x.telechargements", "{a} · {b} téléchargements", { a: esc(r.depot.split("/")[0]), b: r.telechargements.toLocaleString(langueLocale()) })}</small></div>${ico("chevron", 14)}</button>`).join("")
      : `<p class="vide">${t("app.x.rien_trouve", "Rien trouvé.")}</p>`}</div>`;
  }
  return `${enteteCI(t("app.x.telecharger_un_modele", "Télécharger un modèle"), "local")}
    <form class="ci-recherche" id="ci-recherche">${ico("globe", 15)}<input type="search" id="ci-q" placeholder="${t("app.x.chercher_un_modele", "Chercher un modèle")}" value="${esc(h.q || "")}" autocomplete="off" data-focus>
      <button class="bouton petit" type="submit">${t("nav.chercher", "Chercher")}</button></form>${corps}`;
}

function htmlCIExterne(actuel) {
  const d = CI.d, abo = d.abonnement;
  const ligne = (e) => {
    const ici = actuel === "api:" + e.id;
    const etat = e.pret ? `${t("app.x.cle_aujourd_hui", "Clé …{a} · {b} · {c}/{d} aujourd'hui{e}", { a: esc(e.indice), b: esc(e.modele), c: e.du_jour, d: e.max_par_jour, e: e.prix ? ` · ${dollars(e.cout_jour)}` : "" })}` : t("app.x.cle_api_ajouter", "Clé d'API à ajouter");
    return `<div class="ci-ligne${ici ? " actif" : ""}"><span class="ci-ico">${ico(e.id === "claude" ? "etincelle" : "globe", 17)}</span>
      <div class="grandit"><b>${esc(e.nom)} <span class="doux">· ${esc(e.societe)}</span></b><small>${etat}</small></div>
      <button class="bouton petit" data-action="ci-etape" data-etape="reglage" data-f="${e.id}">${e.cle ? t("app.x.regler", "Régler") : t("app.x.ajouter_une_cle", "Ajouter une clé")}</button>
      ${e.pret && CI.fil ? (ici ? ico("coche", 16) : `<button class="bouton petit principal" data-action="ci-utiliser" data-modele="api:${e.id}">${t("sm.utiliser", "Utiliser")}</button>`) : ""}</div>`;
  };
  const aboEtat = !abo ? t("app.x.indisponible_sur_ce_pc", "Indisponible sur ce PC.")
    : !abo.connecte ? t("app.x.claude_code_est_pas_connecte", "Claude Code n'est pas connecté : sur le PC, lance claude-code puis /login.")
    : !abo.abonnement ? `${t("app.x.connecte_par_pas_par_un", "Connecté par « {a} », pas par un abonnement.", { a: esc(abo.methode) })}`
    : !abo.actif ? t("app.x.connecte_ton_abonnement_activer", "Connecté à ton abonnement · à activer")
    : `${t("app.x.connecte_ton_abonnement_aujourd_hui", "Connecté à ton abonnement · {a}/{b} aujourd'hui", { a: abo.du_jour, b: abo.max_par_jour })}`;
  const aboBouton = !abo?.abonnement ? "" : !abo.actif ? `<button class="bouton petit" data-action="ci-abonnement">${t("app.agents.activer", "Activer")}</button>`
    : actuel === "claude" ? ico("coche", 16) : `<button class="bouton petit principal" data-action="ci-utiliser" data-modele="claude">${t("sm.utiliser", "Utiliser")}</button>`;
  return `${enteteCI(t("app.x.ia_externe", "IA externe"))}
    ${!abo ? "" : `<h5 class="ci-titre">${t("app.x.par_ton_abonnement_sans_frais", "Par ton abonnement · sans frais en plus")}</h5>
    <div class="ci-liste"><div class="ci-ligne${actuel === "claude" ? " actif" : ""}"><span class="ci-ico">${ico("etincelle", 17)}</span>
      <div class="grandit"><b>Claude <span class="doux">${t("app.x.abonnement_claude", "· abonnement Claude")}</span></b><small>${aboEtat}</small></div>${CI.fil ? aboBouton : ""}</div></div>`}
    <h5 class="ci-titre">${t("app.x.par_une_cle_api_payant", "Par une clé d'API · payant à l'usage")}</h5>
    <div class="ci-liste">${d.externes.map(ligne).join("")}</div>
    <p class="ci-note">${t("app.x.les_messages_une_conversation_confiee", "Les messages d'une conversation confiée à une IA externe partent chez son fournisseur. Les garde-fous et les cartes de validation restent ceux de {{PRODUIT}}.")}</p>`;
}

const dollars = (x) => x > 0 && x < .01 ? t("app.x.moins_de_01", "moins de 0,01 $") : `${(x || 0).toFixed(2).replace(".", ",")} $`;
const prixLisible = (x) => `${String(x).replace(".", ",")} $`;
function htmlCIReglage() {
  const e = CI.d.externes.find((x) => x.id === CI.f);
  if (!e) return enteteCI(t("app.x.ia_externe", "IA externe"), "externe");
  const modeles = CI.modeles[e.id] || (e.modele ? [e.modele] : []);
  const sansAbo = e.id === "claude" || !CI.d.abonnement ? "" : `<p class="ci-note">${t("app.x.ne_propose_pas_de_connexion", "{a} ne propose pas de connexion par abonnement pour les autres applications : il faut une clé d'API.", { a: esc(e.societe) })}</p>`;
  return `${enteteCI(`${esc(e.nom)} · ${esc(e.societe)}`, "externe")}
    <p class="ci-note attention">${t("app.x.payant_usage_chaque_reponse_est", "{a} Payant à l'usage : chaque réponse est facturée par {b} sur ton compte. {{PRODUIT}} s'arrête au plafond du jour, ou à ton budget.", { a: ico("attention", 14), b: esc(e.societe) })}</p>
    ${e.cle ? `<div class="ci-liste">
      <div class="ci-ligne"><span class="ci-ico">${ico("cle", 17)}</span><div class="grandit"><b>${t("app.x.cle_enregistree", "Clé enregistrée")}</b><small>${t("app.x.rangee_dans_le_trousseau_du", "…{a} · rangée dans le trousseau du PC", { a: esc(e.indice) })}</small></div>
        <button class="bouton petit danger" data-action="ci-cle-retirer" data-f="${e.id}">${t("app.appareils.retirer", "Retirer")}</button></div>
      <label class="ci-ligne"><span class="ci-ico">${ico("puce", 17)}</span><div class="grandit"><b>${t("app.x.modele", "Modèle")}</b></div>
        <select id="ci-modele" data-f="${e.id}">${modeles.map((m) => `<option${m === e.modele ? " selected" : ""}>${esc(m)}</option>`).join("")}</select></label>
      <label class="ci-ligne"><span class="ci-ico">${ico("courbe", 17)}</span><div class="grandit"><b>${t("app.x.reponses_par_jour_au_plus", "Réponses par jour, au plus")}</b><small>${t("app.x.reponse_aujourd_hui", "{a} réponse{b} aujourd'hui", { a: e.du_jour, b: e.du_jour > 1 ? "s" : "" })}</small></div>
        <input type="number" id="ci-plafond" data-f="${e.id}" min="1" max="10000" value="${e.max_par_jour}"></label>
      ${e.prix ? `<div class="ci-ligne"><span class="ci-ico">${ico("etiquette", 17)}</span><div class="grandit"><b>${t("app.x.cout_estime", "Coût estimé")}</b><small>${t("app.x.aujourd_hui_ce_modele_par", "{a} aujourd'hui · ce modèle : {b} par million écrits", { a: dollars(e.cout_jour), b: e.prix.map(prixLisible).join(" par million de tokens lus, ") })}</small></div></div>`
        : `<form class="ci-ligne repliable" id="ci-prix" data-f="${e.id}" data-modele="${esc(e.modele)}"><span class="ci-ico">${ico("etiquette", 17)}</span><div class="grandit"><b>${t("app.x.prix_inconnu", "Prix inconnu")}</b>
          <small class="attention">${t("app.x.ne_peut_pas_estimer_le", "{{PRODUIT}} ne peut pas estimer le coût de ce modèle, ni tenir un budget avec lui. Donne ses prix, en dollars par million de tokens :")}</small></div>
          <input type="number" step="any" min="0" id="ci-prix-lu" placeholder="lus" aria-label="${t("app.x.prix_des_tokens_lus", "Prix des tokens lus")}"><input type="number" step="any" min="0" id="ci-prix-ecrit" placeholder="${t("app.x.ecrits", "écrits")}" aria-label="${t("app.x.prix_des_tokens_ecrits", "Prix des tokens écrits")}">
          <button class="bouton petit" type="submit">${t("app.moi.enregistrer", "Enregistrer")}</button></form>`}</div>
      <div class="ci-actions">${e.pret && CI.fil ? `<button class="bouton principal" data-action="ci-utiliser" data-modele="api:${e.id}">${t("app.x.utiliser_ici_2", "Utiliser {a} ici", { a: esc(e.nom) })}</button>` : ""}</div>`
    : `<form class="ci-cle" id="ci-cle" data-f="${e.id}"><input type="password" id="ci-cle-valeur" placeholder="${t("app.x.colle_ta_cle_api", "Colle ta clé d'API {a}", { a: esc(e.nom) })}" autocomplete="off" spellcheck="false" data-focus>
        <button class="bouton principal" type="submit">${t("app.moi.enregistrer", "Enregistrer")}</button></form>
      <p class="ci-note">${t("app.x.la_cle_est_verifiee_aupres", "La clé est vérifiée auprès de {a}, puis rangée dans le trousseau du PC. Elle n'est jamais réaffichée ni montrée aux agents.", { a: esc(e.societe) })}
        <a href="${esc(e.console)}" target="_blank" rel="noopener noreferrer">${t("app.x.creer_une_cle_chez", "Créer une clé chez {a}", { a: esc(e.societe) })}</a></p>`}
    ${sansAbo}`;
}

async function utiliserIA(modele) {
  const fil = CI.fil;
  await api(`/api/fils/${encodeURIComponent(fil)}/modele`, { methode: "POST", corps: { modele } });
  if (E.fil === fil && E.filInfo) { E.filInfo.modele = modele; majPuceModele(); }
  const f = E.fils.find?.((x) => x.fil === fil); if (f) f.modele = modele;
  fermerChoixIA();
  toast(modele === "local" ? `${t("app.x.repondra_ici", "{a} répondra ici.", { a: nomLocal() })}` : modele === "claude" ? t("app.x.claude_abonnement_repondra_ici", "Claude (abonnement) répondra ici.")
    : modele === "auto" ? t("app.x.automatique_ia_locale_et_claude", "Automatique : l'IA locale, et Claude en relais.") : `${t("app.x.repondra_ici", "{a} répondra ici.", { a: NOMS_IA[modele.slice(4)] })}`);
  if (document.body.classList.contains("avec-panneau") || document.body.classList.contains("feuille-ouverte")) ouvrirPanneau(fil, document.body.classList.contains("feuille-ouverte"));
}

function importerModele(fichier) {
  const envoi = $("#ci-envoi"), txt = $("#ci-envoi-txt"), jauge = $("#ci-envoi-jauge");
  envoi.hidden = false; txt.textContent = `${t("app.x.import_de", "Import de {a}…", { a: fichier.name })}`;
  const x = new XMLHttpRequest();
  x.open("POST", `/api/ia/importer?nom=${encodeURIComponent(fichier.name)}`);
  x.setRequestHeader("X-Guilde", "1");
  x.upload.onprogress = (e) => { if (e.lengthComputable) jauge.style.width = Math.round(100 * e.loaded / e.total) + "%"; };
  x.onload = () => {
    let d = {}; try { d = JSON.parse(x.responseText); } catch { /* réponse vide */ }
    if (x.status >= 400) { envoi.hidden = true; toast(d.erreur || d.detail || t("app.x.import_impossible", "Import impossible"), null, "erreur"); return; }
    toast(`${t("app.x.est_importe", "{a} est importé.", { a: fichier.name })}`); relireIA().catch(erreur);
  };
  x.onerror = () => { envoi.hidden = true; toast(t("app.x.import_ete_coupe", "L'import a été coupé."), null, "erreur"); };
  x.send(fichier);
}

// Formulaires et champs de la fenêtre (les clics passent par ACTIONS, ci-dessous).
document.addEventListener("submit", async (e) => {
  if (e.target.id === "ci-recherche") {
    e.preventDefault();
    const q = $("#ci-q").value.trim(); if (!q) return;
    CI.hf = { q, charge: true }; rendreChoixIA();
    try { CI.hf = { q, depots: (await api(`/api/ia/hf/chercher?q=${encodeURIComponent(q)}`)).depots }; }
    catch (er) { CI.hf = { q }; erreur(er); }
    rendreChoixIA();
  } else if (e.target.id === "ci-adresse") {
    e.preventDefault();
    const url = $("#ci-url").value.trim(), cle = $("#ci-url-cle").value, b = e.target.querySelector("button");
    b.disabled = true; b.textContent = t("app.x.connexion", "Connexion…");
    try { CI.source = { url, cle, modeles: (await api("/api/ia/source/modeles", { methode: "POST", corps: { genre: "openai", url, cle } })).modeles }; rendreChoixIA(); }
    catch (er) { b.disabled = false; b.textContent = t("app.x.voir_ses_modeles", "Voir ses modèles"); erreur(er); }
  } else if (e.target.id === "ci-prix") {
    e.preventDefault();
    try {
      await api(`/api/ia/externes/${e.target.dataset.f}`, { methode: "POST", corps: { modele: e.target.dataset.modele, prix: [$("#ci-prix-lu").value || 0, $("#ci-prix-ecrit").value || 0] } });
      toast(t("app.x.enregistre", "Enregistré.")); await relireIA();
    } catch (er) { erreur(er); }
  } else if (e.target.id === "ia-budget") {
    e.preventDefault();
    try { await api("/api/ia/budget", { methode: "POST", corps: { jour: $("#budget-jour").value || 0, mois: $("#budget-mois").value || 0 } }); toast(t("app.x.budget_enregistre", "Budget enregistré.")); await relirePageIA(); }
    catch (er) { erreur(er); }
  } else if (e.target.id === "ci-cle") {
    e.preventDefault();
    const f = e.target.dataset.f, champ = $("#ci-cle-valeur"), b = e.target.querySelector("button");
    b.disabled = true; b.textContent = t("app.x.verification", "Vérification…");
    try {
      const r = await api(`/api/ia/externes/${f}/cle`, { methode: "POST", corps: { cle: champ.value } });
      champ.value = "";
      CI.modeles[f] = r.modeles || [];
      toast(`${t("app.x.cle_verifiee_et_enregistree", "Clé {a} vérifiée et enregistrée.", { a: NOMS_IA[f] })}`);
      await relireIA(); relirePageIA();
    } catch (er) { b.disabled = false; b.textContent = t("app.moi.enregistrer", "Enregistrer"); erreur(er); }
  }
});
document.addEventListener("change", async (e) => {
  const id = e.target.id;
  if (id === "ci-fichier" && e.target.files[0]) importerModele(e.target.files[0]);
  if (id === "ci-modele" || id === "ci-plafond") {
    const corps = id === "ci-modele" ? { modele: e.target.value } : { max_par_jour: Number(e.target.value) };
    try { await api(`/api/ia/externes/${e.target.dataset.f}`, { methode: "POST", corps }); toast(t("app.x.enregistre", "Enregistré.")); await relireIA(); }
    catch (er) { erreur(er); }
  }
});
document.addEventListener("pointerdown", (e) => {
  const p = $("#choix-ia");
  if (p && !p.hidden && !p.contains(e.target) && !e.target.closest("#puce-modele") && !e.target.closest("#toasts")) fermerChoixIA();
});
addEventListener("resize", placerChoixIA);

const ACTIONS_IA = {
  async "choisir-ia"() {
    if (!$("#choix-ia")?.hidden && $("#choix-ia")) { fermerChoixIA(); return; }
    if (E.fil) await ouvrirChoixIA(E.fil);
  },
  "ci-fermer"() { fermerChoixIA(); },
  async "ci-etape"(d) {
    CI.etape = d.etape; if (d.f) CI.f = d.f;
    rendreChoixIA();
    if (d.etape === "source" && !CI.trouvees) await ACTIONS_IA["ia-detecter"]();
    if (d.etape === "reglage") {
      const e = CI.d.externes.find((x) => x.id === d.f);
      if (e?.cle && !CI.modeles[d.f]) {
        try { CI.modeles[d.f] = (await api(`/api/ia/externes/${d.f}/modeles`)).modeles; rendreChoixIA(); } catch (er) { erreur(er); }
      }
    }
  },
  async "ci-utiliser"(d) {
    if (d.modele.startsWith("api:")) {
      const e = CI.d.externes.find((x) => x.id === d.modele.slice(4));
      if (!confirm(`${t("app.x.confier_cette_conversation_ses_messages", "Confier cette conversation à {a} ?\n\nSes messages partent chez {b}, et chaque réponse est facturée sur ton compte (au plus {c} par jour). {d}", { a: e.nom, b: e.societe, c: e.max_par_jour, d: ["aucune", "cle"].includes(iaLocale().code) ? "" : `${t("app.x.si_ne_repond_pas_ia", "Si {a} ne répond pas, l'IA locale prend la main.", { a: e.nom })}` })}`)) return;
    } else if (d.modele === "claude" && !confirm(t("app.x.confier_cette_conversation_claude_ses", "Confier cette conversation à Claude ?\n\nSes messages partent chez Anthropic et comptent dans les limites de ton abonnement. L'IA locale reprend la main si Claude ne répond pas."))) return;
    await utiliserIA(d.modele);
  },
  async "ci-local"(d) {
    const avant = iaLocale(), sert = ["pret", "dort", "occupe"].includes(avant.code);
    if (sert && !confirm(`${t("app.x.mettre_en_service_ce_pc", "Mettre {a} en service ?\n\nCe PC ne fait tourner qu'un modèle à la fois : {b} remplace {c} pour toutes les conversations locales. Les agents attendent pendant le démarrage (de quelques secondes à quelques minutes).", { a: d.nom, b: d.nom, c: nomLocal() })}`)) return;
    await api("/api/ia/local", { methode: "POST", corps: { id: d.id } });
    if (CI.fil && E.fil === CI.fil && E.filInfo && E.filInfo.modele !== "local") await api(`/api/fils/${encodeURIComponent(CI.fil)}/modele`, { methode: "POST", corps: { modele: "local" } })
      .then(() => { E.filInfo.modele = "local"; majPuceModele(); });
    E.inst.mode = { ...(E.inst.mode || {}), bascule: "modele:" + d.id };
    toast(`${t("app.x.demarre", "{a} démarre…", { a: d.nom })}`);
    await relireIA();
  },
  "ci-importer"() { $("#ci-fichier").click(); },
  async "ci-retirer"(d) {
    if (!confirm(`${t("app.x.supprimer_du_disque_seront_liberes", "Supprimer {a} du disque ?\n\n{b} seront libérés. Pour t'en resservir, il faudra le télécharger de nouveau.", { a: d.nom, b: d.taille })}`)) return;
    await api(`/api/ia/locaux/${encodeURIComponent(d.id)}`, { methode: "DELETE" }); toast(`${t("app.x.est_supprime", "{a} est supprimé.", { a: d.nom })}`); await relireIA();
  },
  async "ia-reprendre"(d) { await api(`/api/ia/telechargements/${d.id}/reprendre`, { methode: "POST" }); toast(t("sm.toast_dl_reprend", "Le téléchargement reprend.")); if (CI.d) await relireIA(); },
  async "relancer-moteur"() { await api("/api/ia/moteur/relancer", { methode: "POST" }); toast(t("app.x.le_modele_redemarre", "Le modèle redémarre…")); },
  async "ouvrir-ia"() { if (location.hash === "#/plus/intelligence") $("#section-intelligence")?.scrollIntoView({ behavior: "smooth" }); else location.hash = "#/plus/intelligence"; },
  async "ia-conseil"(d) {
    const c = await api("/api/ia/conseil"), x = [...c.choix, ...c.autres].find((m) => m.id === d.id);
    if (!confirm(`${t("app.x.installer_telecharger_depuis_hugging_face", "Installer {a} ?\n\n{b}, {c} à télécharger depuis Hugging Face (licence {d}).{e}\n\nEnsuite il se met en service tout seul. Tu peux continuer à utiliser {{PRODUIT}}, et même l'arrêter : le téléchargement reprendra.", { a: x.nom, b: x.complet, c: x.taille, d: x.licence, e: x.avis && x.avis.niveau !== "ok" ? `\n\n${x.avis.texte}` : "" })}`)) return;
    await api("/api/ia/conseil", { methode: "POST", corps: { id: d.id } });
    toast(`${t("app.x.arrive_sur_ton_pc", "{a} arrive sur ton PC.", { a: x.nom })}`); await relirePageIA();
  },
  async "ia-fenetre"(d) { await ouvrirChoixIA(null, d.etape); if (d.etape === "source") await ACTIONS_IA["ia-detecter"](); },
  async "ia-detecter"() { CI.trouvees = null; rendreChoixIA(); CI.trouvees = (await api("/api/ia/detecter")).trouvees; rendreChoixIA(); },
  async "ia-source"(d) {
    if (d.avis && !confirm(`${t("app.x.utiliser_quand_meme", "Utiliser {a} quand même ?\n\n{b}", { a: d.nom, b: d.avis })}`)) return;
    await api("/api/ia/source", { methode: "POST", corps: { genre: d.genre, url: d.url, modele: d.modele, cle: d.genre === "openai" ? CI.source?.cle || "" : "" } });
    E.inst.mode = { ...(E.inst.mode || {}), bascule: "modele:" + d.modele };
    toast(`${t("app.x.se_met_en_place", "{a} se met en place…", { a: d.nom })}`); CI.etape = "local"; await relireIA();
  },
  async "ia-source-quitter"() { await api("/api/ia/source", { methode: "DELETE" }); toast(t("app.x.est_fait_choisis_une_autre", "C'est fait : choisis une autre IA quand tu veux.")); await relireIA(); },
  async "ia-defaut"(d) {
    if (d.choix && !confirm(`${t("app.x.pour_toutes_les_conversations_sans", "{a} pour toutes les conversations sans choix ?\n\nLeurs messages partent chez ce fournisseur, et chaque réponse est facturée sur ton compte.", { a: NOMS_IA[d.choix.slice(4)] })}`)) return;
    await api("/api/ia/defaut", { methode: "POST", corps: { choix: d.choix } }); await relirePageIA();
  },
  async "ci-annuler"(d) { if (["interrompu", t("app.routines.res.echec", "échec")].includes(d.etat) && !confirm(t("app.x.abandonner_ce_telechargement_ce_qui", "Abandonner ce téléchargement ?\n\nCe qui est déjà arrivé sera effacé."))) return;
    await api(`/api/ia/telechargements/${d.id}`, { methode: "DELETE" }); await relireIA(); },
  async "ci-hf-depot"(d) {
    CI.hf = { ...CI.hf, charge: true }; rendreChoixIA();
    try { CI.hf = { ...CI.hf, charge: false, depot: d.depot, fichiers: (await api(`/api/ia/hf/fichiers?depot=${encodeURIComponent(d.depot)}`)).fichiers }; }
    catch (er) { CI.hf = { ...CI.hf, charge: false }; erreur(er); }
    rendreChoixIA();
  },
  "ci-hf-retour"() { CI.hf = { q: CI.hf.q, depots: CI.hf.depots }; rendreChoixIA(); },
  async "ci-hf-telecharger"(d) {
    if (["non", "juste"].includes(d.niveau) && !confirm(`${t("app.x.telecharger_quand_meme", "Télécharger quand même ?\n\n{a}", { a: d.avis })}`)) return;
    await api("/api/ia/hf/telecharger", { methode: "POST", corps: { depot: CI.hf.depot, fichier: d.fichier, utiliser: ["aucune", "cle"].includes(iaLocale().code) } });
    toast(t("app.x.telechargement_lance_tu_peux_fermer", "Téléchargement lancé : tu peux fermer cette fenêtre."));
    CI.etape = "local"; await relireIA();
  },
  async "ci-cle-retirer"(d) {
    if (!confirm(`${t("app.x.retirer_la_cle_les_conversations", "Retirer la clé {a} ?\n\nLes conversations qui l'utilisaient repassent sur l'IA de ce PC.", { a: NOMS_IA[d.f] })}`)) return;
    await api(`/api/ia/externes/${d.f}/cle`, { methode: "DELETE" }); delete CI.modeles[d.f];
    if (E.filInfo?.modele === "api:" + d.f) { E.filInfo.modele = "local"; majPuceModele(); }
    toast(t("app.x.cle_retiree", "Clé retirée.")); await relireIA();
  },
  async "ci-abonnement"() {
    if (!confirm(t("app.x.activer_claude_par_ton_abonnement", "Activer Claude par ton abonnement ?\n\nIl ne répondra que dans les conversations où tu le choisis. Leurs messages partent chez Anthropic."))) return;
    await api("/api/claude", { methode: "POST", corps: { actif: true } });
    await relireIA();
  },
};

// Une zone de texte qui grandit avec ce qu'on écrit ; Entrée envoie (au clavier), Maj + Entrée va à la ligne.
function zoneQuiGrandit(zone, formulaire) {
  zone.addEventListener("input", () => { zone.style.height = "auto"; zone.style.height = zone.scrollHeight + "px"; });
  zone.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !matchMedia("(pointer: coarse)").matches) { e.preventDefault(); formulaire.requestSubmit(); } });
}

async function vueFil(id) {
  fermerSelecteurReactions();
  DICT.quitter();
  const d = await api(`/api/fils/${encodeURIComponent(id)}/messages`);
  const f = d.fil;
  E.fil = f.id; E.messages = d.messages; E.filInfo = f;
  marquerFilActif(f.id);
  document.title = `${nomFil(f)} · {{PRODUIT}}`;
  const tete = f.membres.length === 1 ? av("agent:" + f.membres[0], 40)
    : `<span class="groupe-avatars">${f.membres.slice(0, 3).map((m) => av("agent:" + m, 24)).join("")}</span>`;
  const sous = f.type === "prive" ? `<small class="etat-conv" data-agent="${esc(f.membres[0])}">${esc(t("app.act." + etatDe(f.membres[0]), ACTIVITES[etatDe(f.membres[0])] || ""))}</small>`
    : `<small>${esc(f.membres.length > 1 ? t("app.fil.membre_plus", "{n} membres", { n: f.membres.length }) : t("app.fil.membre_un", "{n} membre", { n: f.membres.length }))}</small>`;
  $("#titre").innerHTML = `<span class="pilule-conv" data-action="ouvrir-panneau">${tete}<span class="qui-conv"><b>${esc(nomFil(f))}</b>${sous}</span>
    ${f.type === "prive" ? `<button type="button" class="puce-medias" data-action="medias-agent" data-agent="${esc(f.membres[0])}" aria-label="${esc(t("app.fil.medias_aria", "Photos, liens et fichiers échangés avec {nom}", { nom: nomFil(f) }))}" title="${esc(t("app.fil.medias_titre", "Photos, liens et fichiers"))}">${ico("bibliotheque", 18)}<span class="puce-medias-nb"></span><span class="puce-medias-txt">${esc(t("app.fil.medias_court", "Médias"))}</span></button>` : ""}
    <button class="puce-modele" id="puce-modele" data-action="choisir-ia" aria-haspopup="dialog" aria-expanded="false"
      title="${esc(t("app.fil.changer_ia", "Changer l'IA de cette conversation"))}">${libelleModele(f.modele)}${ico("chevron", 11, "chevron")}</button></span>`;
  if (f.type === "prive") BIB.compteur(f.membres[0], $(".puce-medias-nb"));
  const lecture = f.type === "dm";
  const transcription = (await etatVoix()).transcription;
  $("#vue").innerHTML = `<div class="conversation">
      <div class="messages" id="messages">${d.messages.length >= 60 ? `<button class="bouton petit plus-anciens" data-action="anciens">${esc(t("app.fil.plus_anciens", "Messages plus anciens"))}</button>` : ""}
        ${rendreMessages(d.messages) || `<p class="vide">${esc(t("app.fil.premier_message", "Écris le premier message."))}</p>`}</div>
      <div class="bas-conv"><div class="place-avis-ia"></div>${lecture ? `<p class="lecture-seule verre">${esc(t("app.fil.lecture_seule", "Échange privé entre agents : lecture seule."))}</p>` : `
        <form class="saisie avec-reglages" id="saisie">
          <div class="dict-info" id="dict-info" aria-live="polite" hidden></div>
          <div class="pieces-attente" id="pieces-attente" hidden></div>
          <button type="button" class="rond" data-action="joindre" aria-label="${esc(t("app.fil.joindre_aria", "Joindre une photo ou un fichier"))}" data-tip="${esc(t("app.fil.joindre", "Joindre"))}" data-tip-sous="${esc(t("app.fil.joindre_sous", "Photo, document ou fichier"))}"><svg class="ic" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg></button>
          <input type="file" id="fichier-joint" multiple hidden>
          <div class="champ-texte"><textarea id="texte" rows="1" placeholder="${esc(f.type === "salon" ? t("app.fil.placeholder_salon", "Message au salon (@agent pour interpeller, @tous)") : t("app.camp.ecris_a", "Écris à {nom}…", { nom: nomFil(f) }))}"></textarea><div class="dict-fantome" id="dict-fantome" aria-hidden="true" hidden></div></div>
          <div class="rc-barre" id="rc-barre" role="group" aria-label="${esc(t("app.fil.reglages_conv", "Réglages de la conversation"))}" aria-busy="true"></div>
          ${transcription ? `<button type="button" class="rond dict-annuler" data-action="dicter-annuler" aria-label="${t("app.fil.annuler_dictee", "Annuler la dictée")}" data-tip="${t("inst.annuler", "Annuler")}" data-tip-sous="${t("app.x.remet_ton_texte_comme_avant", "Remet ton texte comme avant (Échap)")}"><svg class="ic" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></svg></button><button type="button" class="rond micro" data-action="dicter" aria-label="${t("app.fil.dicter", "Dicter")}" data-tip="${t("app.fil.dicter", "Dicter")}" data-tip-sous="${t("app.x.parle_sans_ecrire", "Parle, sans écrire")}" data-tip-actif="${t("dictee.arreter", "Arrêter la dictée")}"><svg class="ic" viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0014 0M12 18v3"/></svg></button>` : ""}
          ${transcription && f.type === "prive" && window.isSecureContext && ML.supporte() ? `<button type="button" class="rond mains-libres" data-action="mains-libres" aria-label="${esc(t("ml.titre", "Mains libres"))}" data-tip="${esc(t("ml.titre", "Mains libres"))}" data-tip-sous="${esc(t("ml.bouton_sous", "Une conversation à la voix, sans cliquer"))}"><svg class="ic" viewBox="0 0 24 24"><path d="M4 10v4M8 7v10M12 4v16M16 7v10M20 10v4"/></svg></button>` : ""}
          <button type="submit" class="rond envoyer" aria-label="${t("app.dec.envoyer", "Envoyer")}" data-tip="${esc(t("app.dec.envoyer", "Envoyer"))}" data-tip-sous="${esc(t("app.fil.envoyer_aide", "Ou Entrée au clavier"))}" data-tip-fin="1"><svg class="ic" viewBox="0 0 24 24"><path d="M12 19V5M6 11l6-6 6 6"/></svg></button>
          <div class="rc-auto" id="rc-auto"></div></form>`}</div>
    </div>`;
  montrerAvisIA();
  if (!lecture) RC.monter(f);
  if (!lecture) {
    const mic = $("#saisie .micro");
    if (mic && !window.isSecureContext && matchMedia("(max-width: 799px), (pointer: coarse)").matches) {
      mic.disabled = true;
      mic.setAttribute("aria-disabled", "true");
      mic.title = t("app.profil.necessite_https", "Nécessite HTTPS");
      mic.dataset.tip = t("app.x.micro_indisponible", "Micro indisponible");
      mic.dataset.tipSous = t("app.profil.necessite_https", "Nécessite HTTPS");
      mic.classList.add("sans-https");
    }
  }
  for (const [fil, x] of Object.entries(E.direct)) if (fil === f.id) afficherDirect(x);
  remplirCartes();
  ouvrirPanneau(f.id, false);
  // Les photos arrivent après le texte : une fois chargées, on redescend jusqu'au dernier message.
  $("#messages").querySelectorAll("img").forEach((i) => i.addEventListener("load", () => defiler(true), { once: true }));
  defiler(true);
  resterEnBas($("#messages"));
  const zone = $("#texte");
  if (zone) {
    zoneQuiGrandit(zone, $("#saisie"));
    const attente = [];      // pièces choisies : {nom, type, taille, url (aperçu local), id (une fois envoyée), erreur}
    const libere = (p) => { if (p.url) { URL.revokeObjectURL(p.url); p.url = ""; } };
    const majEnvoi = () => $("#saisie .envoyer")?.classList.toggle("sans-texte", !zone.value.trim() && !attente.some((p) => p.id));
    const dessinerAttente = () => {
      const z = $("#pieces-attente");
      z.hidden = !attente.length;
      z.innerHTML = attente.map(carteAttente).join("");
      $("#messages")?.classList.toggle("avec-pieces", attente.length > 0);
      majEnvoi();
    };
    zone.addEventListener("input", majEnvoi);
    majEnvoi();
    $("#pieces-attente").addEventListener("click", (e) => {
      const retirer = e.target.closest("[data-retirer]"), voir = e.target.closest("[data-voir]"), ouvrir = e.target.closest("[data-ouvrir]");
      if (retirer) { libere(attente[Number(retirer.dataset.retirer)]); attente.splice(Number(retirer.dataset.retirer), 1); dessinerAttente(); zone.focus(); }
      else if (voir) {
        const photos = attente.filter((p) => p.type === "image" && p.url);
        MED.apercuLocal(photos, photos.indexOf(attente[Number(voir.dataset.voir)]));
      } else if (ouvrir) { const p = attente[Number(ouvrir.dataset.ouvrir)]; if (p?.url) window.open(p.url, "_blank", "noopener"); }
    });
    $("#fichier-joint").addEventListener("change", async (e) => {
      const choisis = [...e.target.files];
      e.target.value = "";
      for (const fi of choisis) {
        const type = fi.type.startsWith("image/") ? "image" : fi.type === "application/pdf" ? "pdf" : fi.type.startsWith("text/") ? "texte" : "fichier";
        const p = { nom: fi.name, type, taille: fi.size, url: type === "fichier" ? "" : URL.createObjectURL(fi) };
        attente.push(p); dessinerAttente();
        try { const r = await envoyerPiece(fi); Object.assign(p, { id: r.id, taille: r.taille || p.taille }); } catch (er) { p.erreur = er.message; }
        dessinerAttente();
      }
    });
    $("#saisie").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (DICT.surEnvoi()) return;     // dictée en cours : on la termine, puis l'envoi repart tout seul
      const texte = zone.value.trim();
      if (attente.some((p) => !p.id && !p.erreur)) { toast(t("app.x.attends_la_fin_de_envoi", "Attends la fin de l'envoi des pièces jointes.")); return; }
      const pieces = attente.filter((p) => p.id).map((p) => p.id);
      if (!texte && !pieces.length) return;
      const gardees = attente.splice(0);
      zone.value = ""; zone.style.height = "auto"; dessinerAttente();
      try { await api("/api/fils/" + encodeURIComponent(f.id) + "/messages", { methode: "POST", corps: { texte, pieces } }); SONS.envoi(); gardees.forEach(libere); }
      catch (er) { erreur(er); zone.value = texte; attente.push(...gardees); dessinerAttente(); }
    });
  }
}


// --- messages dans une conversation ------------------------------------------------------------
// Les messages de Guilde ne sont pas des lignes de journal : chacun devient une carte faite pour lui (tâche, routine,
// échange entre agents, carte de validation…). Les événements qui se suivent pour une même tâche forment une seule carte.

const idDeNom = (nom) => Object.values(E.agents).find((a) => a.nom === nom)?.id;
const premiereLigne = (t) => t.split("\n")[0];
const reste = (t) => t.slice(premiereLigne(t).length).trim();

// Un événement de tâche : {n, titre, genre, texte, detail, corps, etiquette} (ou null).
function evtTache(m) {
  if (m.auteur !== "guilde") return null;
  const l = premiereLigne(m.texte), suite = reste(m.texte);
  const dansTache = (E.filInfo?.type === "tache") ? E.filInfo.id.split(":")[1] : null;
  let r;
  if ((r = l.match(/^(?:ALERTE : )?T-(\d+) « (.+) » est bloquée \((.*)\)(?:\. [^.]+ décide :.*|\.)?$/)))
    return { n: r[1], titre: r[2], genre: "bloquee", texte: t("app.tache.evt_bloquee", "Bloquée"), detail: r[3] };
  if ((r = l.match(/^(?:ALERTE : )?T-(\d+) « (.+) » est terminée par (.+?)\.?$/)))
    return { n: r[1], titre: r[2], genre: "terminee", texte: t("app.tache.evt_terminee_par", "Terminée par {qui}", { qui: r[3] }), corps: suite, etiquette: t("app.tache.evt_compte_rendu", "Compte rendu") };
  if ((r = l.match(/^T-(\d+) « (.+) » confiée à (.+?)\. Elle démarrera quand (.+?) sera terminée\.?$/)))
    return { n: r[1], titre: r[2], genre: "attend", texte: t("app.tache.evt_confiee_apres", "Confiée à {qui} : démarrera après {apres}", { qui: r[3], apres: r[4] }) };
  if ((r = l.match(/^T-(\d+) « (.+) » démarre : (.+?)\.?$/)))
    return { n: r[1], titre: r[2], genre: "confiee", texte: t("app.tache.evt_demarre", "Démarre : {quoi}", { quoi: r[3] }) };
  if ((r = l.match(/^T-(\d+) « (.+) » confiée à (.+?) par (.+?)\.?$/)))
    return { n: r[1], titre: r[2], genre: "confiee", texte: t("app.tache.evt_confiee_a_par", "Confiée à {qui} par {par}", { qui: r[3], par: r[4] }) };
  if ((r = l.match(/^T-(\d+) « (.+) » confiée à (.+?)\.?$/)))
    return { n: r[1], titre: r[2], genre: "confiee", texte: t("app.tache.evt_confiee_a", "Confiée à {qui}", { qui: r[3] }) };
  if ((r = l.match(/^Nouvelle tâche T-(\d+) pour toi, confiée par (.+?)\.?$/)))
    return { n: r[1], titre: (suite.match(/^Titre : (.*)$/m) || [])[1], genre: "confiee", texte: t("app.tache.evt_confiee_par", "Confiée par {par}", { par: r[2] }), corps: suite, etiquette: t("app.tache.evt_demande", "Demande") };
  if ((r = l.match(/^T-(\d+) n'est pas terminée/)))
    return { n: r[1], genre: "relance", texte: t("app.tache.evt_relancee", "Relancée : l'agent reprend où il en était") };
  if ((r = l.match(/^Relecture demandée pour T-(\d+) « (.+) »/)))
    return { n: r[1], titre: r[2], genre: "relecture", texte: t("app.tache.evt_relecture", "Relecture demandée"), corps: suite, etiquette: t("app.tache.evt_a_relire", "Ce qui est à relire") };
  if ((r = l.match(/^T-(\d+) te revient, de la part de (.+?)\.?$/)))
    return { n: r[1], genre: "revient", texte: t("app.tache.evt_revient", "Revient de {par}", { par: r[2] }), corps: suite, etiquette: t("app.tache.evt_passation", "Passation") };
  if (dansTache && (r = l.match(/^Relecture de (.+?) : (.+?)\.?$/)))
    return { n: dansTache, genre: r[2].includes("reprendre") ? "relance" : "relecture", texte: `${t("app.x.relue_par", "Relue par {a} : {b}", { a: r[1], b: r[2] })}`, corps: suite, etiquette: t("app.x.remarques", "Remarques") };
  return null;
}

const ETATS_TACHE = { attend: [t("app.panneau.en_attente", "En attente"), ""], confiee: [t("app.statut.en_cours", "En cours"), "bleu"], relance: [t("app.statut.en_cours", "En cours"), "bleu"], revient: [t("app.statut.en_cours", "En cours"), "bleu"],
  relecture: [t("app.x.en_relecture", "En relecture"), "violet"], bloquee: [t("app.statut.bloquee", "Bloquée"), "rouge"], terminee: [t("app.statut.terminee", "Terminée"), "vert"] };

function carteTache(groupe) {
  const evts = groupe.map((m) => ({ ...evtTache(m), m }));
  const n = evts[0].n, titre = evts.find((e) => e.titre)?.titre || t("app.x.tache_sans_titre", "Tâche");
  const dernier = evts[evts.length - 1];
  // L'état vient du dernier événement de la tâche dans toute la conversation, pas seulement de ce groupe :
  // une carte plus haut ne reste pas « En cours » quand la tâche s'est terminée plus bas.
  const [etat, couleur] = ETATS_TACHE[E.etatsTaches?.[n] || dernier.genre] || ["", ""];
  return `<div class="evt" data-id="${groupe.map((m) => m.id).join(" ")}" data-tache="${n}"><div class="evt-carte ${dernier.genre === "bloquee" ? "alerte" : ""}">
    <div class="evt-tete"><span class="ico-section">${ico("tache", 15)}</span><div class="grandit"><b>T-${n} · ${esc(titre)}</b></div>
      <span class="chip ${couleur}">${etat}</span></div>
    <ol class="evt-etapes">${evts.map((e) => `<li class="${e.genre}"><span class="repere"></span><div class="grandit">
      <span>${esc(e.texte)}</span>${e.detail ? `<small>${esc(e.detail)}</small>` : ""}
      ${e.corps ? `<details><summary>${e.etiquette}</summary><div class="corps">${md(corpsTraduit(e.corps))}</div></details>` : ""}</div>
      <time>${heure(e.m.cree_le)}</time></li>`).join("")}</ol>
    <div class="evt-actions">${dernier.genre === "bloquee" ? `<button class="bouton petit principal" data-action="relancer" data-n="${n}">${t("decider.relancer", "Relancer")}</button>
      <button class="bouton petit danger" data-action="annuler-tache" data-n="${n}">${t("inst.annuler", "Annuler")}</button>` : ""}
      ${E.filInfo?.id === "tache:" + n ? "" : `<a class="bouton petit" href="#/fil/${encodeURIComponent("tache:" + n)}">${t("app.x.ouvrir_la_tache", "{a} Ouvrir la tâche", { a: ico("tache", 14) })}</a>`}</div>
  </div></div>`;
}

// Tous les messages d'une conversation : les événements de tâche qui se suivent sont regroupés.
function rendreMessages(msgs) {
  E.etatsTaches = {};
  for (const m of msgs) { const e = evtTache(m); if (e?.genre) E.etatsTaches[e.n] = e.genre; }
  const out = [];
  for (let i = 0; i < msgs.length; i++) {
    const e = evtTache(msgs[i]);
    if (!e) { out.push(bulle(msgs[i])); continue; }
    const groupe = [msgs[i]];
    while (i + 1 < msgs.length && evtTache(msgs[i + 1])?.n === e.n) groupe.push(msgs[++i]);
    out.push(carteTache(groupe));
  }
  return out.join("");
}

// Une petite pastille (information discrète) ou une carte (quelque chose à lire).
const pastille = (m, icone, html, corps) => `<div class="evt" data-id="${m.id}"><div class="evt-pastille">${ico(icone, 14)}<span>${html}</span>
  ${corps ? `<details><summary>${t("app.x.details", "détails")}</summary><div class="corps">${corps}</div></details>` : ""}<time>${heure(m.cree_le)}</time>${croixFermer(m)}</div></div>`;

// La croix des erreurs et des avertissements : le message quitte la conversation, sur tous les appareils.
const croixFermer = (m) => m.fermable ? `<button type="button" class="evt-fermer" data-action="fermer-message" data-id="${m.id}" aria-label="${esc(trad("app.x.fermer_message", "Fermer ce message"))}" title="${esc(trad("medias.fermer", "Fermer"))}">${ico("croix", 16)}</button>` : "";

// « Majordome n'a pas pu répondre » : la cause en clair, quoi faire, et le détail technique replié (pannes.py).
function cartePanne(m) {
  const p = m.panne;
  return `<div class="evt" data-id="${m.id}"><div class="evt-carte panne" role="status">
    <div class="evt-tete"><span class="ico-section">${ico("attention", 16)}</span><div class="grandit"><b>${esc(trad("app.panne.titre", "{qui} n'a pas pu répondre", { qui: p.qui }))}</b></div><time>${heure(m.cree_le)}</time>${croixFermer(m)}</div>
    <div class="corps"><p>${esc(p.erreur)}</p><p class="doux">${esc(p.note)}</p>
      <details><summary>${trad("app.panne.technique", "Détail technique")}</summary><pre class="corps">${esc(p.technique)}</pre></details></div>
    <div class="evt-actions"><button type="button" class="bouton petit principal" data-action="reessayer-message" data-id="${m.id}">${trad("visuel.quiz_reessayer", "Réessayer")}</button></div></div></div>`;
}

function retirerMessage(id) {
  E.messages = E.messages.filter((x) => String(x.id) !== String(id));
  document.querySelector(`#messages > .evt[data-id="${CSS.escape(String(id))}"]`)?.remove();
}

function carteInfo(m, { visage, icone, titre, sous, corps, lien, alerte }) {
  return `<div class="evt" data-id="${m.id}"><div class="evt-carte${alerte ? " alerte" : ""}">
    <div class="evt-tete">${visage ? av("agent:" + visage, 30) : `<span class="ico-section">${ico(icone, 15)}</span>`}
      <div class="grandit"><b>${titre}</b>${sous ? `<small>${sous}</small>` : ""}</div><time>${heure(m.cree_le)}</time>${croixFermer(m)}</div>
    ${corps ? `<div class="corps">${corps}</div>` : ""}
    ${lien ? `<div class="evt-actions"><a class="bouton petit" href="${lien[0]}">${ico(lien[2] || "bulle", 14)} ${lien[1]}</a></div>` : ""}</div></div>`;
}

// Les alertes d'avant donnaient une commande à taper ; aujourd'hui, un bouton.
const sansCommande = (t) => t.replace(/ ?(?:Sur le PC[^:\n]*|L'utilisateur décide|Détails) : guilde [^\n]*/g, (x) => x.includes("compte") ? trad("app.x.reconnecte_la_dans_la_page", " Reconnecte-la dans la page Connexions.") : "");
const LIENS_ALERTE = [[/page Connexions/, ["#/connexions", t("app.x.ouvrir_connexions", "Ouvrir Connexions"), "cle"]], [/Profil › Intelligence/, ["#/plus/intelligence", t("app.x.ouvrir_intelligence", "Ouvrir Intelligence"), "puce"]],
  [/Profil › Journal d'audit/, ["#/plus/audit", t("app.x.voir_les_details", "Voir les détails"), "journal"]]];
const lienAlerte = (t) => (LIENS_ALERTE.find(([motif]) => motif.test(t)) || [])[1];

function bulleGuilde(m) {
  const t = sansCommande(m.texte), l = premiereLigne(t), suite = reste(t);
  const v = t.match(/^Carte de validation V-(\d+)/);
  if (m.panne) return cartePanne(m);
  if (v) return `<div class="carte-v" data-v="${v[1]}" data-id="${m.id}">${pastille(m, "main", m.affiche ? esc(m.affiche) : `${trad("app.x.carte", "Carte V-{a} : {b}", { a: v[1], b: esc(l.split(". En attente")[0].replace(/^Carte de validation V-\d+ : /, "")) })}`)}</div>`;
  if (m.affiche) return pastille(m, / refusée par /.test(l) ? "croix" : "bouclier", esc(premiereLigne(m.affiche)), reste(m.affiche) ? `<pre>${esc(reste(m.affiche))}</pre>` : "");
  let r;
  if ((r = l.match(/^V-(\d+) (.+?) par [^.]+?\. Résultat : (.*)$/)))
    return pastille(m, r[2].startsWith("refusée") ? "croix" : "bouclier", `${trad("app.x.carte_2", "Carte V-{a} {b}", { a: r[1], b: esc(r[2]) })}`, `<pre>${esc(r[3] + (suite ? "\n" + suite : ""))}</pre>`);
  if ((r = t.match(/^Message de (.+?) \(routine « (.+?) »\) :\n?([\s\S]*)$/)))
    return carteInfo(m, { visage: idDeNom(r[1]), icone: "horloge", titre: esc(r[1]), sous: `${trad("app.x.routine", "{a} Routine « {b} »", { a: ico("horloge", 12), b: esc(r[2]) })}`, corps: md(r[3]) });
  if ((r = t.match(/^Message de Guilde : compétence « (.+?) » apprise/)))
    return carteInfo(m, { icone: "diplome", titre: `${trad("app.x.competence_apprise", "Compétence /{a} apprise", { a: esc(r[1]) })}`, sous: trad("app.x.lance_la_en_ecrivant_son", "Lance-la en écrivant son nom précédé de / dans une conversation."),
      lien: [`#/competence/${encodeURIComponent(r[1])}`, trad("app.x.la_relire", "La relire"), "diplome"] });
  if ((r = t.match(/^Message de (.+?)(?: \((.+?)\))? :\n([\s\S]*)$/)))
    return carteInfo(m, { visage: idDeNom(r[1]), icone: "bulle", titre: esc(r[1]), sous: r[2] ? esc(r[2]) : "", corps: md(r[3]) });
  if (m.dm && (r = t.match(/^(.+?) a écrit à (.+?) : « ([\s\S]*) »$/)))
    return carteInfo(m, { visage: idDeNom(r[1]), titre: `${esc(r[1])} ${ico("aiguillage", 12)} ${esc(r[2])}`, sous: trad("app.x.ecrit_un_autre_agent", "a écrit à un autre agent"),
      corps: `<p class="citation">${esc(r[3])}</p>`, lien: [`#/fil/${encodeURIComponent(m.dm)}`, trad("app.x.voir_echange", "Voir l'échange")] });
  if (m.dm && (r = t.match(/^Réponse de (.+?) à ta question « ([\s\S]*?) » :\n([\s\S]*)$/)))
    return carteInfo(m, { visage: idDeNom(r[1]), titre: `${trad("app.x.reponse_de", "Réponse de {a}", { a: esc(r[1]) })}`, sous: `${trad("app.fil.reponse_a", "à « {texte} »", { texte: esc(r[2].slice(0, 90)) })}`, corps: md(r[3]),
      lien: [`#/fil/${encodeURIComponent(m.dm)}`, trad("app.x.voir_echange", "Voir l'échange")] });
  if ((r = t.match(/^Routine « (.+?) »(?: confiée au salon)? \((.+?)\)\.\n([\s\S]*)$/)))
    return pastille(m, "horloge", `${trad("app.x.routine_lancee", "Routine « {a} » lancée", { a: esc(r[1]) })}`, md(r[3]));
  if (/prend le relais|répond à sa place/.test(l)) return pastille(m, "etincelle", esc(l));
  if (/^ALERTE/.test(t)) return carteInfo(m, { icone: "attention", titre: esc(l.replace(/^ALERTE : /, "")), corps: suite ? md(suite) : "", alerte: true, lien: lienAlerte(t) });
  return pastille(m, "bulle", inline(esc(l)), suite ? md(suite) : "");
}

// Une pièce choisie, pas encore envoyée : une vignette (photo réelle) ou une carte (type, nom, taille), avec sa croix pour la retirer.
function carteAttente(p, i) {
  const etat = p.erreur ? '<span class="att-etat err">' + esc(p.erreur) + "</span>" : !p.id ? `<span class="att-etat">${trad("app.x.envoi", "Envoi…")}</span>` : "";
  const retirer = '<button type="button" class="att-retirer" data-retirer="' + i + '" aria-label="' + esc(trad("app.pj.retirer", "Retirer {nom}", { nom: p.nom })) + '">' + ico("croix", 14) + "</button>";
  if (p.type === "image" && p.url)
    return '<div class="att att-photo' + (p.erreur ? " erreur" : "") + '"><button type="button" class="att-voir" data-voir="' + i + '" aria-label="' + esc(trad("app.pj.voir_photo", "Voir la photo {nom} en grand", { nom: p.nom })) + '">' +
      '<img src="' + p.url + '" alt="' + esc(p.nom) + '"></button>' + etat + retirer + "</div>";
  const t = typeDeFichier(p);
  const infos = [t.genre === "autre" && t.extension ? t.extension : t.genre === "pdf" ? t.nom : trad("medias.genre." + t.genre, t.nom), tailleFichier(p.taille)].filter(Boolean).join(" · ");
  const corps = '<span class="pj-fichier-ico ' + t.genre + '" aria-hidden="true">' + icone3d(t, ico, 22) + "</span>" +
    '<span class="att-txt"><strong title="' + esc(p.nom) + '">' + esc(p.nom) + "</strong><small>" + esc(infos) + "</small>" + etat + "</span>";
  const ouvrable = p.url && (p.type === "pdf" || p.type === "texte");
  return '<div class="att att-doc' + (p.erreur ? " erreur" : "") + '">' + (ouvrable
    ? '<button type="button" class="att-ouvrir" data-ouvrir="' + i + '" aria-label="' + esc(trad("app.pj.ouvrir_onglet", "Ouvrir {nom} dans un nouvel onglet", { nom: p.nom })) + '">' + corps + "</button>"
    : '<div class="att-ouvrir">' + corps + "</div>") + retirer + "</div>";
}

// Le texte d'un message tel qu'il s'affiche (sans la consigne ajoutée par Guilde ni la ligne de contexte d'une appli du PC).
function texteVisible(m) {
  const deMoi = m.auteur === "utilisateur";
  let [texte, ajout] = deMoi ? m.texte.split(/\n+\[Guilde\] /) : [m.texte];
  if (m.via) texte = texte.replace(/\n\[[A-Za-zÀ-ÿ]+\] [^\n]*$/, "");
  return [texte, ajout];
}
const texteCopiable = (m) => { const t = texteVisible(m)[0]; return m.pieces && t.startsWith("📎 ") ? "" : t.trim(); };

async function copierTexte(texte) {
  try { if (navigator.clipboard?.writeText) { await navigator.clipboard.writeText(texte); return true; } } catch (e) { /* on passe au repli */ }
  const z = Object.assign(document.createElement("textarea"), { value: texte });
  z.setAttribute("readonly", ""); z.style.cssText = "position:fixed;top:0;left:-9999px;opacity:0";
  document.body.append(z); z.select(); z.setSelectionRange(0, texte.length);
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (e) { /* refusé */ }
  z.remove();
  return ok;
}

async function copierMessage(id, bouton) {
  const m = E.messages.find((x) => String(x.id) === String(id));
  const texte = m ? texteCopiable(m) : (bouton.closest(".msg")?.querySelector(".bulle-texte")?.innerText || "").trim();
  if (!texte) return;
  if (!(await copierTexte(texte))) { toast(t("app.x.copie_impossible_selectionne_le_texte", "Copie impossible : sélectionne le texte à la main."), null, "erreur"); return; }
  let z = $("#copie-statut");
  if (!z) { z = Object.assign(document.createElement("div"), { id: "copie-statut", className: "pancarte-sr" }); z.setAttribute("role", "status"); z.setAttribute("aria-live", "polite"); document.body.append(z); }
  z.textContent = t("app.x.message_copie", "Message copié");
  bouton.dataset.etat = "copie";
  clearTimeout(bouton._t); bouton._t = setTimeout(() => { delete bouton.dataset.etat; z.textContent = ""; }, 1800);
}

const REACTIONS_RAPIDES = ["👍", "❤️", "🎉", "✅", "😂", "👀"];
const REACTION_ETAT = { msgId: null, bouton: null };

function grouperReactions(reactions) {
  const groupes = [];
  const parEmoji = new Map();
  for (const r of reactions || []) {
    if (!r || !r.emoji) continue;
    let g = parEmoji.get(r.emoji);
    if (!g) {
      g = { emoji: r.emoji, count: 0, noms: [], moi: false };
      parEmoji.set(r.emoji, g);
      groupes.push(g);
    }
    g.count += 1;
    const nom = r.nom || (r.par === "utilisateur" ? t("nav.toi", "Toi") : r.par || "");
    if (nom && !g.noms.includes(nom)) g.noms.push(nom);
    if (r.par === "utilisateur") g.moi = true;
  }
  return groupes;
}

function rendrePastillesReactions(msgId, reactions) {
  const groupes = grouperReactions(reactions);
  if (!groupes.length) return "";
  return groupes.map((g) => {
    const qui = g.noms.join(", ");
    const libelle = `${t("app.x.reaction", "Réaction {a}{b}{c}", { a: g.emoji, b: qui ? t("app.x.par_2", " par ") + qui : "", c: g.moi ? t("app.x.cliquer_pour_retirer", " — cliquer pour retirer") : t("app.x.cliquer_pour_reagir", " — cliquer pour réagir") })}`;
    return `<button type="button" class="reaction-pastille${g.moi ? " moi" : ""}" data-action="reagir" data-id="${esc(String(msgId))}" data-emoji="${esc(g.emoji)}" aria-pressed="${g.moi ? "true" : "false"}" title="${esc(qui || g.emoji)}" aria-label="${esc(libelle)}"><span class="reaction-emoji" aria-hidden="true">${esc(g.emoji)}</span>${g.count > 1 ? `<span class="reaction-nb">${g.count}</span>` : ""}</button>`;
  }).join("");
}

function emojiUtilisateurPour(msgId) {
  const m = E.messages.find((x) => String(x.id) === String(msgId));
  const r = (m?.reactions || []).find((x) => x.par === "utilisateur");
  return r ? r.emoji : null;
}

function fermerSelecteurReactions(rendreFocus = false) {
  const pop = $("#reaction-selecteur");
  if (pop) pop.hidden = true;
  if (REACTION_ETAT.bouton) {
    REACTION_ETAT.bouton.setAttribute("aria-expanded", "false");
    if (rendreFocus && REACTION_ETAT.bouton.isConnected) REACTION_ETAT.bouton.focus();
  }
  REACTION_ETAT.msgId = null;
  REACTION_ETAT.bouton = null;
}

function ouvrirSelecteurReactions(msgId, bouton) {
  if (REACTION_ETAT.msgId === String(msgId) && $("#reaction-selecteur") && !$("#reaction-selecteur").hidden) {
    fermerSelecteurReactions();
    return;
  }
  fermerSelecteurReactions();
  let pop = $("#reaction-selecteur");
  if (!pop) {
    pop = document.createElement("div");
    pop.id = "reaction-selecteur";
    pop.className = "reaction-selecteur";
    pop.setAttribute("role", "menu");
    pop.setAttribute("aria-label", t("app.x.choisir_une_reaction", "Choisir une réaction"));
    document.body.append(pop);
  }
  const actif = emojiUtilisateurPour(msgId);
  pop.innerHTML = REACTIONS_RAPIDES.map((em) => {
    const estActif = actif === em;
    return `<button type="button" class="reaction-choix${estActif ? " actif" : ""}" role="menuitem" data-action="reagir" data-id="${esc(String(msgId))}" data-emoji="${esc(em)}" aria-pressed="${estActif ? "true" : "false"}" aria-label="${estActif ? t("app.x.retirer_la_reaction", "Retirer la réaction ") + em : t("app.x.reagir_avec", "Réagir avec ") + em}" title="${estActif ? t("app.x.retirer", "Retirer ") + em : t("app.x.reagir_avec", "Réagir avec ") + em}">${em}</button>`;
  }).join("");
  pop.hidden = false;
  pop.style.visibility = "hidden";
  pop.style.left = "0px";
  pop.style.top = "0px";
  const rect = bouton.getBoundingClientRect();
  const popW = pop.offsetWidth;
  const popH = pop.offsetHeight;
  const marge = 10;
  let left = Math.round(rect.left + rect.width / 2 - popW / 2);
  left = Math.max(marge, Math.min(left, window.innerWidth - popW - marge));
  let top = Math.round(rect.bottom + 8);
  if (top + popH > window.innerHeight - marge) top = Math.max(marge, Math.round(rect.top - popH - 8));
  pop.style.left = `${left}px`;
  pop.style.top = `${top}px`;
  pop.style.visibility = "";
  bouton.setAttribute("aria-expanded", "true");
  REACTION_ETAT.msgId = String(msgId);
  REACTION_ETAT.bouton = bouton;
}

function mettreAJourReactions(msgId, reactions) {
  const liste = Array.isArray(reactions) ? reactions : [];
  const m = E.messages.find((x) => String(x.id) === String(msgId));
  if (m) m.reactions = liste;
  const zone = document.querySelector(`#messages .msg[data-msg-id="${CSS.escape(String(msgId))}"] .msg-reactions`);
  if (zone) zone.innerHTML = rendrePastillesReactions(msgId, liste);
  if (REACTION_ETAT.msgId === String(msgId) && $("#reaction-selecteur") && !$("#reaction-selecteur").hidden) {
    const actif = emojiUtilisateurPour(msgId);
    $("#reaction-selecteur").querySelectorAll(".reaction-choix").forEach((b) => {
      const estActif = b.dataset.emoji === actif;
      b.classList.toggle("actif", estActif);
      b.setAttribute("aria-pressed", estActif ? "true" : "false");
    });
  }
}

async function basculerReaction(msgId, emoji) {
  if (!E.fil || !msgId || !emoji) return;
  fermerSelecteurReactions();
  try {
    const r = await api(`/api/fils/${encodeURIComponent(E.fil)}/messages/${encodeURIComponent(msgId)}/reactions`, {
      methode: "POST",
      corps: { emoji },
    });
    if (r && Array.isArray(r.reactions)) mettreAJourReactions(msgId, r.reactions);
  } catch (er) {
    erreur(er);
  }
}

function bulle(m) {
  if (m.auteur === "guilde") return bulleGuilde(m);
  const deMoi = m.auteur === "utilisateur";
  const seul = E.filInfo && E.filInfo.type === "prive";
  const lecture = E.filInfo && E.filInfo.type === "dm";
  // Une compétence lancée par l'utilisateur : on montre ce qu'il a écrit, pas la consigne ajoutée par Guilde.
  // Écrit depuis une application du PC (Forge) : la ligne de contexte ajoutée pour l'agent ne s'affiche pas.
  const [texte, ajout] = texteVisible(m);
  const copier = texteCopiable(m) ? '<button type="button" class="copier-msg" data-action="copier" data-id="' + m.id + '" aria-label="' + esc(t("app.fil.copier_message", "Copier le message")) + '">' + ico("copier", 16) +
    `<span class="copie-info" aria-hidden="true">${t("app.x.copie", "Copié")}</span></button>` : "";
  const reagir = lecture ? "" : '<button type="button" class="reagir-msg" data-action="ouvrir-reactions" data-id="' + m.id + '" aria-label="' + esc(t("app.fil.reagir_message", "Réagir au message")) + '" aria-haspopup="menu" aria-expanded="false" title="' + esc(t("app.fil.reagir", "Réagir")) + '">' + ico("reagir", 16) + "</button>";
  const competence = ajout && /lance la compétence/.test(ajout);
  return `<div class="msg ${deMoi ? "de-moi" : ""}${seul ? " seul" : ""}" data-id="${m.id}" data-msg-id="${m.id}">${deMoi || seul ? "" : av(m.auteur, 34)}
    <div><div class="bulle-texte${MED.seulementDesMedias(m.pieces) && texte.startsWith("📎 ") ? " medias-seuls" : ""}">${deMoi ? "" : `<div class="qui">${esc(m.nom)}</div>`}${MED.piecesHtml(m.pieces)}${
      m.pieces && texte.startsWith("📎 ") ? "" : md(texte)}${competence ? `<span class="chip-competence">${t("app.x.competence", "{a} compétence", { a: ico("diplome", 12) })}</span>` : ""}${
      m.via ? `<span class="chip-competence">${ico("ordinateur", 12)} depuis ${esc(m.via[0].toUpperCase() + m.via.slice(1))}</span>` : ""}${
      m.sites?.length ? `<div class="sites sources" aria-label="${esc(t("etapes.sites", "Sites consultés"))}"><span class="titre">${esc(t("etapes.sites", "Sites consultés"))}</span>${htmlSites(m.sites, { esc, ico })}</div>` : ""}</div>
    <div class="msg-reactions" aria-label="${t("app.x.reactions", "Réactions")}">${rendrePastillesReactions(m.id, m.reactions)}</div>
    <div class="heure-msg" style="text-align:${deMoi ? "right" : "left"}">${deMoi ? reagir + copier + heure(m.cree_le) : heure(m.cree_le)
      + ` <button class="lire-voix" data-action="lire" data-id="${m.id}" aria-label="${t("app.x.lire_voix_haute", "Lire à voix haute")}">${ico("hautparleur", 14)}</button>` + copier + reagir}</div></div></div>`;
}

// Un quiz où l'agent a oublié des bonnes réponses : le serveur les retrouve, puis le quiz s'affiche.
const quizDemandes = new Set();
async function completerQuiz() {
  for (const z of document.querySelectorAll("#messages .msg[data-msg-id] [data-quiz-incomplet]")) {
    const id = z.closest(".msg").dataset.msgId, m = E.messages.find((x) => String(x.id) === id), fil = E.fil;
    if (!m || quizDemandes.has(id)) continue;
    quizDemandes.add(id);
    const d = await api(`/api/fils/${encodeURIComponent(fil)}/messages/${id}/quiz`, { methode: "POST" }).catch(() => null);
    quizDemandes.delete(id);
    const change = d && d.texte !== m.texte, el = document.querySelector(`#messages .msg[data-msg-id="${CSS.escape(id)}"]`);
    if (change) m.texte = d.texte;
    if (!el || E.fil !== fil) continue;
    if (change) { el.outerHTML = bulle(m); continue; }
    for (const y of el.querySelectorAll("[data-quiz-incomplet]")) {
      y.innerHTML = `<span>${esc(t("visuel.quiz_echec", "Les bonnes réponses de ce quiz n'ont pas pu être retrouvées."))}</span><button type="button" class="bouton petit">${esc(t("visuel.quiz_reessayer", "Réessayer"))}</button>`;
      y.querySelector("button").onclick = () => { el.outerHTML = bulle(m); completerQuiz(); };
    }
  }
}

// Les cartes en attente remplacent leur annonce dans le fil, avec leurs boutons ; une carte déjà décidée
// reste une ligne discrète.
async function remplirCartes() {
  completerQuiz();
  const places = [...document.querySelectorAll(".carte-v:not(.remplie)")];
  if (!places.length) return;
  const { validations } = await api("/api/validations").catch(() => ({ validations: [] }));
  const z = $("#messages"), enBas = !!z && z.scrollHeight - z.scrollTop - z.clientHeight < 160;   // mesuré avant que les cartes ne grandissent
  const anciennes = [];
  for (const el of places) {
    el.classList.add("remplie");
    const v = validations.find((x) => String(x.id) === el.dataset.v);
    if (v && v.details?.genre === "installation") el.innerHTML = htmlValidation(v);      // cette carte se suit toute seule (installations.js)
    else if (v) { el.innerHTML = htmlValidation(v); brancherValidations(el, () => { el.innerHTML = `<p class="decidee">${t("app.x.decidee", "V-{a} : décidée.", { a: v.id })}</p>`; }); }
    else anciennes.push(el);
    // Déjà décidée : la pastille reste (ce que l'agent voulait faire) ; la décision suit dans le fil.
  }
  // Une installation acceptée n'est plus « en attente » : sa carte reprend l'état réel (en cours, à reprendre, installée).
  if (anciennes.length) await INST.reprendre(anciennes.map((el) => {
    const m = E.messages.find((x) => String(x.id) === el.dataset.id), texte = m?.texte || "", n = el.dataset.v;
    return { el, texte, agent: idDeNom((texte.match(/^Carte de validation V-\d+ : (.+?) veut /) || [])[1]), refusee: E.messages.some((x) => (x.texte || "").startsWith("V-" + n + " refusée")) };
  }));
  defiler(enBas);
}

// --- panneau de l'agent (colonne de droite sur grand écran, feuille qui monte du bas ailleurs) -----------------

function fermerFeuille() {
  document.body.classList.remove("feuille-ouverte");
  $("#voile").hidden = true;
}

async function ouvrirPanneau(fil, feuille) {
  const d = await api(`/api/panneau?fil=${encodeURIComponent(fil)}`).catch(() => null);
  if (!d || E.fil !== fil) return;
  $("#panneau").innerHTML = htmlPanneau(d);
  // La miniature de son écran n'apparaît que si Chrome en envoie une (sinon, pas d'image cassée).
  document.querySelectorAll("#panneau .vignette[data-image]").forEach((v) => {
    const img = new Image();
    img.onload = () => { img.className = "vignette"; img.alt = t("app.x.son_ecran", "Son écran"); v.replaceWith(img); };
    img.onerror = () => v.remove();
    img.src = v.dataset.image;
  });
  if (feuille) { document.body.classList.add("feuille-ouverte"); $("#voile").hidden = false; }
}

const STATUT_TEXTE = { repos: "disponible", reflechit: "réfléchit…", ecrit: "écrit…", navigue: t("app.statut.navigue", "navigue sur le web…"),
  attend: "attend ta décision", en_file: "a du travail en attente", range: "range sa mémoire", pause: "en pause", dort: "désactivé" };

function traduireFilRouge(txt) {
  if (!txt || langueActuelle() === "fr") return txt;
  return txt
    .replace(/^Objectif : \(aucun pour l[’']instant\)$/gm, t("app.panneau.objectif_vide", "Objectif : (aucun pour l’instant)"))
    .replace(/^Objectif : /gm, t("app.panneau.objectif_prefixe", "Objectif : "))
    .replace(/^Plan :$/gm, t("app.panneau.plan_prefixe", "Plan :"))
    .replace(/^Avancement : /gm, t("app.panneau.avancement_prefixe", "Avancement : "))
    .replace(/^Décisions prises :$/gm, t("app.panneau.decisions_prefixe", "Décisions prises :"))
    .replace(/^Questions ouvertes :$/gm, t("app.panneau.questions_prefixe", "Questions ouvertes :"))
    .replace(/^Prochaine action : \(à définir\)$/gm, t("app.panneau.prochaine_vide", "Prochaine action : (à définir)"))
    .replace(/^Prochaine action : /gm, t("app.panneau.prochaine_prefixe", "Prochaine action : "));
}

function htmlJournee(heures) {
  const total = (h) => h.q + h.c + h.r;
  const max = Math.max(1, ...heures.map(total));
  const maint = new Date().getHours();
  return `<div class="journee">${heures.map((h, i) => `<i class="${i === maint ? "maintenant-h" : ""}" style="height:${total(h) ? 12 + 88 * total(h) / max : 8}%"
      title="${t("app.x.tokens", "{a} h : {b} tokens", { a: i, b: total(h).toLocaleString(langueLocale()) })}">${["q", "c", "r"].filter((k) => h[k]).map((k) =>
        `<b class="${k}" style="height:${100 * h[k] / total(h)}%"></b>`).join("")}</i>`).join("")}</div>
    <div class="legende"><span style="--c:var(--flamme)">${esc(t("app.panneau.ia_locale", "IA locale"))}</span><span style="--c:var(--violet)">Claude</span><span style="--c:var(--tres-doux)">${esc(t("app.panneau.routines_leg", "routines"))}</span></div>`;
}

function htmlModeleVoix(d) {
  return `<div class="bloc"><h4>${esc(t("app.panneau.modele_et_voix", "Modèle et voix"))}</h4>
    <div class="reglage"><span class="modele-actuel">${libelleModele(d.modele)}</span><button class="bouton petit" data-action="choisir-ia">${esc(t("app.panneau.changer", "Changer"))}</button></div>
    <div class="reglage">${esc(t("app.profil.voix_titre", "Lire les réponses à voix haute"))}<button class="interrupteur${VOIX.auto ? " oui" : ""}" data-action="lecture-auto" aria-label="${esc(t("app.panneau.lecture_voix_aria", "Lecture à voix haute"))}"></button></div></div>`;
}

function htmlPanneau(d) {
  const a = d.agent, ag = a ? E.agents[a.id] : null;
  let h = '<div class="poignee" data-action="fermer-panneau"></div>';
  if (d.type === "salon" || d.type === "dm") {
    const nbMembres = d.membres.length > 1
      ? t("app.fil.membre_plus", "{n} membres", { n: d.membres.length })
      : t("app.fil.membre_un", "{n} membre", { n: d.membres.length });
    h += `<div class="profil"><span class="groupe-avatars" style="width:64px;height:56px;display:inline-block">${d.membres.slice(0, 3).map((m) => av("agent:" + m.id, 38)).join("")}</span>
      <h3>${esc(nomFil(d))}</h3><div class="statut">${esc(nbMembres)}</div></div>
      <div class="bloc"><h4>${esc(t("app.panneau.membres", "Membres"))} <em>${esc(t("app.panneau.toucher_interpeller", "toucher pour interpeller"))}</em></h4>${d.membres.map((m) => `<button class="membre" data-action="mention" data-id="${esc(m.id)}">
        ${av("agent:" + m.id, 26)}<span>${esc(E.agents[m.id]?.nom || m.id)}</span><span class="doux">${esc(libelleStatut(m.activite) || "")}</span></button>`).join("")}</div>`;
    if (d.fil_rouge) h += `<div class="bloc"><h4>${esc(t("app.panneau.fil_rouge", "Fil rouge"))}</h4><pre class="fil-rouge-court">${esc(traduireFilRouge(d.fil_rouge))}</pre></div>`;
    return h + (d.type === "dm" ? "" : htmlTableau(d) + htmlModeleVoix(d));
  }
  if (d.tache) h += `<div class="bloc"><h4>${esc(t("app.panneau.tache", "Tâche"))}</h4><a class="raccourci" href="#/tache/${d.tache.id}">${ico("tache")} T-${d.tache.id} · ${esc(d.tache.titre)}
      <span class="fl">${esc(STATUTS[d.tache.statut] || d.tache.statut)} ›</span></a></div>`;
  if (!a) return h + htmlTableau(d) + htmlModeleVoix(d);
  const etat = E.ecrit[a.id] ? "ecrit" : a.activite;
  h += `<div class="profil">${ag ? avatarModifiable(ag, etat, 76) : ""}<h3>${esc(ag?.nom || a.id)}</h3>
      <div class="statut ${etat}" data-agent="${esc(a.id)}"><i></i><span>${esc(libelleStatut(etat))}</span></div>
      <div class="liens-profil"><a href="#/agent/${a.id}">${esc(t("app.panneau.fiche", "Fiche"))}</a><a href="#/identite/${a.id}">${esc(t("app.panneau.identite", "Identité"))}</a><a href="#/memoire/${a.id}">${esc(t("app.panneau.memoire", "Mémoire"))}</a></div></div>`;
  if (a.depuis.lignes.length) h += `<div class="bloc"><h4>${esc(t("app.panneau.depuis_visite", "Depuis ta visite"))} <span class="nouveau">${quand(a.depuis.depuis)}</span></h4>
      <ul class="depuis">${a.depuis.lignes.map((l) => `<li>${esc(l)}</li>`).join("")}</ul></div>`;
  if (a.echanges?.length) h += `<div class="bloc"><h4>${esc(t("app.panneau.echanges_agents", "Échanges avec les autres agents"))}</h4>${a.echanges.map((e) => `<a class="raccourci echange" href="#/fil/${encodeURIComponent(e.fil)}">
      ${av("agent:" + e.avec, 24)}<span class="grandit"><b>${esc(E.agents[e.avec]?.nom || e.avec)}</b><small>${esc(e.texte)}</small></span>
      <span class="fl">${heure(e.cree_le)}</span></a>`).join("")}</div>`;
  const ta = a.travail, o = a.onglet;
  h += `<div class="bloc"><h4>${esc(t("app.panneau.en_ce_moment", "En ce moment"))}</h4>${ta || o ? `<a class="maintenant" href="${o ? `#/direct/${a.id}/${o.id}` : `#/fil/${encodeURIComponent(ta.fil)}`}">
      ${o && o.connecte ? `<span class="vignette" data-image="/api/direct/${o.id}/image?t=${Date.now()}"></span>` : ""}
      <div style="min-width:0"><div style="font-size:13.5px">${ta ? (ta.tache ? `T-${ta.tache} · ${esc(ta.titre)}` : esc(ta.fil === d.fil ? t("app.panneau.cette_conv", "Cette conversation") : ta.fil)) : esc(t("app.panneau.navigateur", "Navigateur"))}</div>
        <div class="doux etape-agent" data-agent="${esc(a.id)}" style="font-size:12.5px">${o?.action ? esc(o.action) : a.etape ? esc(libelleEtape(a.etape) + (a.etape.etat === "debut" ? "…" : ""))
          : ta ? esc(STATUTS[ta.statut] || libelleStatut(a.activite) || "") : ""}</div></div></a>`
    : `<div class="doux">${esc(t("app.panneau.rien_en_cours", "Rien en cours."))}</div>`}</div>`;
  const actif = a.journee.some((x) => x.q + x.c + x.r);
  h += `<div class="bloc"><h4>${esc(t("app.panneau.sa_journee", "Sa journée"))} <em>${esc(t("app.panneau.tokens_par_heure", "tokens par heure"))}</em></h4>${actif ? htmlJournee(a.journee)
    : `<div class="doux">${esc(t("app.panneau.pas_activite_aujourdhui", "Pas encore d'activité aujourd'hui."))}</div>`}</div>`;
  h += `<div class="bloc"><h4>${esc(t("app.panneau.raccourcis", "Raccourcis"))}</h4>
      <a class="raccourci" href="#/nouvelle-tache/${a.id}">${ico("tache")} ${esc(t("app.panneau.confier_tache", "Lui confier une tâche"))}<span class="fl">›</span></a>
      <a class="raccourci" href="#/routine/">${ico("horloge")} ${esc(t("app.panneau.creer_routine", "Créer une routine"))}<span class="fl">›</span></a>
      <a class="raccourci" href="#/direct/${a.id}">${ico("ecran")} ${esc(t("app.panneau.voir_ecran", "Voir son écran"))}<span class="fl">›</span></a>
      <button class="raccourci" data-action="fil-rouge" data-fil="${esc(d.fil)}">${ico("fil")} ${esc(t("app.panneau.fil_rouge_conv", "Fil rouge de la conversation"))}<span class="fl">›</span></button></div>`;
  const idt = a.identite || {}, cles = Object.keys(RUBRIQUES_ID).filter((k) => idt[k]?.length);
  h += `<div class="bloc"><h4>${esc(t("app.panneau.qui_il_est", "Qui il est"))} <a href="#/identite/${a.id}" >${esc(t("app.panneau.tout_voir", "tout voir"))}</a></h4>
    ${a.propositions ? `<a class="raccourci a-decider" href="#/identite/${a.id}">${ico("main")} ${esc(a.propositions > 1 ? t("app.panneau.ajouts_proposes", "{n} ajouts proposés à son identité", { n: a.propositions }) : t("app.panneau.ajout_propose", "{n} ajout proposé à son identité", { n: a.propositions }))}<span class="fl">›</span></a>` : ""}
    ${cles.map((k) => `<div class="trait-court"><span class="chip ${COULEUR_RUBRIQUE[k]}">${RUBRIQUES_ID[k].nom}</span> ${esc(idt[k][idt[k].length - 1])}</div>`).join("")
      || `<div class="doux">${esc(t("app.panneau.fiche_definit", "Sa fiche définit qui il est ; ce qu'il apprend avec toi s'ajoutera ici."))}</div>`}
    ${idt.experience ? `<div class="doux" style="margin-top:6px">${ico("courbe", 12)} ${esc(idt.experience[idt.experience.length - 1])}</div>` : ""}
    ${a.carnet ? `<a class="raccourci" href="#/identite/${a.id}">${ico("texte")} ${esc(a.carnet > 1 ? t("app.panneau.carnet_plus", "Son carnet : {n} notes", { n: a.carnet }) : t("app.panneau.carnet_un", "Son carnet : {n} note", { n: a.carnet }))}<span class="fl">›</span></a>` : ""}</div>`;
  h += htmlTableau(d);
  h += htmlModeleVoix(d);
  h += `<div class="bloc"><h4>${esc(t("app.panneau.ce_quil_sait", "Ce qu'il sait de toi"))} <a href="#/memoire/${a.id}" >${esc(t("app.panneau.tout_voir", "tout voir"))}</a></h4>${
    a.souvenirs.map((x) => `<div class="souvenir">${esc(x.texte)}<small>${esc(typeSouvenir(x.type))} · ${quand(x.cree_le)}</small></div>`).join("")
    || `<div class="doux">${esc(t("app.panneau.rien_encore", "Rien encore."))}</div>`}</div>`;
  return h;
}

// --- pièces jointes : photos, PDF, fichiers -------------------------------------------------

const ICONES_PIECE = { image: "image", pdf: "document", texte: "texte", fichier: "boite" };
const poids = (n) => unites(n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} Ko` : `${(n / 1024 / 1024).toFixed(1)} Mo`);

// Une photo de téléphone (4 à 8 Mo) est réduite à 2048 px avant l'envoi : assez pour la lire, bien plus léger.
async function reduirePhoto(f) {
  if (!/^image\/(jpeg|png|webp)$/.test(f.type) || f.size < 1.5 * 1024 * 1024) return f;
  try {
    const img = await createImageBitmap(f);
    const k = Math.min(1, 2048 / Math.max(img.width, img.height));
    const c = Object.assign(document.createElement("canvas"), { width: Math.round(img.width * k), height: Math.round(img.height * k) });
    c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
    const b = await new Promise((ok) => c.toBlob(ok, "image/jpeg", 0.85));
    return b ? new File([b], f.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" }) : f;
  } catch (e) { return f; }
}

async function envoyerPiece(f) {
  f = await reduirePhoto(f);
  const r = await fetch("/api/pieces", { method: "POST", credentials: "same-origin", body: f,
    headers: { "X-Guilde": "1", "X-Nom": encodeURIComponent(f.name), "Content-Type": f.type || "application/octet-stream" } });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.erreur || d.detail || `erreur ${r.status}`);
  return d;
}

// --- voix ---------------------------------------------------------------------------------
// Lecture : la voix de Guilde si elle est installée, sinon celle du téléphone (sur l'appareil).
// Dictée : seulement avec le modèle de transcription local (rien n'est envoyé hors du PC).

const VOIX = { etat: null, audio: null, auto: (() => { try { return localStorage.getItem("lecture-auto") === "1"; } catch (e) { return false; } })() };

async function etatVoix() {
  if (!VOIX.etat) VOIX.etat = await api("/api/voix").catch(() => ({}));
  return VOIX.etat;
}

function texteParle(t) {
  return VIS.enMots(t, " (code) ").replace(/[*_`#>]/g, "").replace(/\[(.*?)\]\(.*?\)/g, "$1").slice(0, 3000);
}

async function lireAVoixHaute(id) {
  if (VOIX.audio) { VOIX.audio.pause(); VOIX.audio = null; }
  speechSynthesis?.cancel();
  if ((await etatVoix()).synthese) {
    try {
      const r = await fetch(`/api/voix/lire/${id}`, { credentials: "same-origin" });
      if (r.ok) { VOIX.audio = new Audio(URL.createObjectURL(await r.blob())); VOIX.audio.play(); return; }
    } catch (e) { /* on passe à la voix du téléphone */ }
  }
  const m = (E.messages || []).find((x) => String(x.id) === String(id));
  if (!m || !("speechSynthesis" in window)) { toast(t("app.x.lecture_voix_haute_indisponible_sur", "Lecture à voix haute indisponible sur cet appareil.")); return; }
  const u = new SpeechSynthesisUtterance(texteParle(m.texte));
  u.lang = langueActuelle() === "en" ? "en-US" : "fr-FR";
  const v = speechSynthesis.getVoices().find((x) => x.lang?.startsWith(langueActuelle()) && x.localService);
  if (v) u.voice = v;
  speechSynthesis.speak(u);
}

async function dicter(bouton) {
  if (VOIX.enreg) { VOIX.enreg.stop(); return; }
  if (!navigator.mediaDevices?.getUserMedia) { toast(t("app.x.micro_indisponible_ici_il_faut", "Micro indisponible ici (il faut HTTPS).")); return; }
  const flux = await navigator.mediaDevices.getUserMedia({ audio: true });
  const morceaux = [];
  const rec = new MediaRecorder(flux);
  VOIX.enreg = rec;
  const icone = bouton.innerHTML;
  bouton.classList.add("enregistre"); bouton.textContent = "■";
  rec.ondataavailable = (e) => morceaux.push(e.data);
  rec.onstop = async () => {
    flux.getTracks().forEach((t) => t.stop());
    VOIX.enreg = null; bouton.classList.remove("enregistre"); bouton.innerHTML = icone;
    const blob = new Blob(morceaux, { type: rec.mimeType || "audio/webm" });
    toast(t("app.x.transcription", "Transcription…"));
    try {
      const r = await fetch("/api/voix/transcrire", { method: "POST", credentials: "same-origin", body: blob,
        headers: { "X-Guilde": "1", "Content-Type": blob.type } });
      const d = await r.json();
      if (!r.ok) throw new Error(d.erreur || r.status);
      const z = $("#texte");
      if (z) { z.value = (z.value ? z.value + " " : "") + d.texte; z.dispatchEvent(new Event("input")); z.focus(); }
    } catch (er) { erreur(er); }
  };
  rec.start();
  setTimeout(() => { if (VOIX.enreg === rec) rec.stop(); }, 120000);   // 2 minutes au plus
}

// En bas du fil, on y reste quand un message grandit après coup (graphique, quiz, image). Plus haut, rien ne bouge.
let suiviBas = null;
function resterEnBas(z) {
  suiviBas?.();
  let bas = true;
  const taille = new ResizeObserver(() => { if (bas) z.scrollTop = z.scrollHeight; });
  const ajouts = new MutationObserver((l) => l.forEach((m) => m.addedNodes.forEach((n) => { if (n.nodeType === 1) taille.observe(n); })));
  z.addEventListener("scroll", () => { bas = z.scrollHeight - z.scrollTop - z.clientHeight < 160; }, { passive: true });
  [z, ...z.children].forEach((e) => taille.observe(e)); ajouts.observe(z, { childList: true });
  suiviBas = () => { taille.disconnect(); ajouts.disconnect(); };
}

function defiler(force) {
  const z = $("#messages");
  if (!z) return;
  if (force || z.scrollHeight - z.scrollTop - z.clientHeight < 160) z.scrollTop = z.scrollHeight;
}

// Ce que fait un agent pendant son tour : chaque outil appelé, en mots simples.
const LIBELLES_OUTILS = {
  chercher_souvenirs: t("app.x.cherche_dans_sa_memoire", "Cherche dans sa mémoire"), noter_souvenir: t("app.x.note_un_souvenir", "Note un souvenir"), corriger_souvenir: t("app.x.corrige_un_souvenir", "Corrige un souvenir"),
  marquer_perime: t("app.x.marque_un_souvenir_perime", "Marque un souvenir périmé"), oublier_souvenir: t("app.x.oublie_un_souvenir", "Oublie un souvenir"), chercher_conversations: t("app.x.relit_les_conversations", "Relit les conversations"),
  maj_fil_rouge: t("app.x.met_jour_son_fil_rouge", "Met à jour son fil rouge"), proposer_lecon: t("app.x.propose_une_lecon", "Propose une leçon"), proposer_identite: t("app.x.propose_un_ajout_son_identite", "Propose un ajout à son identité"),
  carnet: t("app.x.utilise_son_carnet", "Utilise son carnet"), annuaire: t("app.x.consulte_annuaire", "Consulte l'annuaire"), consulter_collegue: t("app.x.consulte_un_collegue", "Consulte un collègue"), tableau: t("app.x.regarde_le_tableau_du_projet", "Regarde le tableau du projet"),
  deleguer: t("app.x.confie_une_tache", "Confie une tâche"), passer_la_main: t("app.x.passe_la_main", "Passe la main"), relire: t("app.x.rend_sa_relecture", "Rend sa relecture"), maj_tache: t("app.x.note_avancement", "Note l'avancement"),
  prevenir_utilisateur: t("app.x.te_previent", "Te prévient"), rappel: t("app.x.gere_un_rappel", "S'occupe d'un rappel"), ecrire_a: t("app.x.ecrit_un_collegue", "Écrit à un collègue"), outils_externes: t("app.x.liste_les_outils", "Liste les outils"), utiliser_outil: t("app.x.utilise_un_outil", "Utilise un outil"),
  lister_fichiers: t("app.x.liste_les_fichiers", "Liste les fichiers"), lire_fichier: t("cpc.outil.pc_lire", "Lit un fichier"), ecrire_fichier: t("app.x.ecrit_un_fichier", "Écrit un fichier"),
  forge_lire: t("app.x.lit_la_fiche_de_agent", "Lit la fiche de l'agent"), forge_brouillon: t("app.x.ecrit_le_brouillon_de_agent", "Écrit le brouillon de l'agent"), forge_tester: t("app.x.passe_les_cas_de_test", "Passe les cas de test (long)"),
  web_chercher: t("etapes.web_chercher", "Cherche sur le web"), web_lire: t("etapes.web_lire", "Lit une page web"), calculer: t("presence.genre.calcul", "Calcule"), terminal: t("presence.genre.terminal", "Exécute une commande"),
  forge_comparer: t("app.x.compare_avant_et_apres", "Compare avant et après"), forge_installer: t("app.x.demande_installation", "Demande l'installation"),
};
function libelleEtape(e) {
  if (e.nom.startsWith("forge3d_")) return "Forge · " + e.nom.slice(8).replace(/_/g, " ");   // outil de Forge appelé directement
  const base = LIBELLES_OUTILS[e.nom] || (e.nom.startsWith("nav_") ? t("app.x.navigue_sur_le_web", "Navigue sur le web") : e.nom.startsWith("mail_") ? t("app.x.occupe_des_mails", "S'occupe des mails")
    : e.nom.startsWith("projet_") ? t("app.x.travaille_dans_le_depot_de", "Travaille dans le dépôt de code") : t(`cap.outil.${e.nom}.nom`, e.nom.replace(/_/g, " ")));
  const quoi = e.nom === "utiliser_outil" && e.outil ? `${e.serveur ? e.serveur[0].toUpperCase() + e.serveur.slice(1) + " · " : ""}${e.outil.replace(/_/g, " ")}`
    : e.nom === "outils_externes" && e.serveur ? `de ${e.serveur[0].toUpperCase() + e.serveur.slice(1)}`
    : e.nom === "carnet" && e.action ? `(${e.action})` : e.agent ? `: ${E.agents[e.agent]?.nom || e.agent}` : e.chemin ? `: ${e.chemin}` : "";
  return e.nom === "utiliser_outil" && quoi ? quoi : `${base}${quoi ? " " + quoi : ""}`;
}
function afficherDirect(x) {
  const z = $("#messages");
  if (!z) return;
  let el = z.querySelector(`.msg.direct[data-auteur="${CSS.escape(x.auteur)}"]`);
  if (!el) {
    el = document.createElement("div");
    el.className = "msg direct"; el.dataset.auteur = x.auteur;
    el.innerHTML = `${av(x.auteur, 68)}<div><div class="bulle-texte"><div class="qui">${esc(x.nom)}</div><span class="t"></span><div class="etapes-zone" role="status"><div></div></div></div></div>`;
    z.append(el);
  }
  el.querySelector(".t").innerHTML = x.texte ? md(x.texte)
    : x.reveil ? `<span class="doux">${t("app.x.se_reveille_le_modele_local", "se réveille (le modèle local dormait), jusqu'à une minute…")}</span>` : "";
  poserEtapes(el.querySelector(".etapes-zone"), htmlEtapes(x, { esc, ico, libelle: libelleEtape }));
  defiler();
}

// --- vues : agents et mémoire --------------------------------------------------------------

async function chargerAgents() {
  const { agents } = await api("/api/agents");
  E.agents = Object.fromEntries(agents.map((a) => [a.id, a]));
  normaliserNomsAgents();
}

async function vueAgents() {
  titre(t("nav.agents", "Agents"));
  await chargerAgents();
  const cartes = Object.values(E.agents).map((a) => { const st = (E.inst.agents || {})[a.id] || a.activite; return `<a class="carte agent" href="#/agent/${a.id}" data-agent="${esc(a.id)}">
      ${avatar(a, st, 84)}<div class="nom">${esc(a.nom)}</div>
      <div class="activite">${esc(t("app.act." + st, ACTIVITES[st] || ""))}</div></a>`; }).join("");
  $("#vue").innerHTML = `<div class="page"><div class="grille">${cartes}<a class="carte agent" href="#/creer-agent"><span class="ico-section grand">${ico("plus", 24)}</span><div class="nom">${esc(t("app.agents.creer", "Créer un agent"))}</div></a></div></div>`;
}

async function vueAgent(id) {
  if (id.endsWith("/bibliotheque")) return BIB.vue(id.slice(0, -"/bibliotheque".length));      // #/agent/<id>/bibliotheque
  await chargerAgents();
  const a = E.agents[id];
  if (!a) throw new Error(t("app.agents.inconnu", "agent inconnu"));
  titre(a.nom);
  const act = (E.inst.agents || {})[a.id] || a.activite;
  const btn = (etat, libelle) => a.etat === etat ? "" : `<button class="bouton" data-action="etat-agent" data-id="${a.id}" data-etat="${etat}">${esc(libelle)}</button>`;
  $("#vue").innerHTML = `<div class="page"><div class="carte" style="text-align:center">
      ${avatarModifiable(a, act, 140)}<h3 style="margin:6px 0 0">${esc(a.nom)}</h3><div class="doux">${esc(t("app.act." + act, ACTIVITES[act] || ""))} · ${esc(t("app.agent.etat." + a.etat, a.etat))}</div>
      <p>${esc(a.specialite)}</p>${a.role ? `<span class="etiquette">${esc(t("app.role." + a.role, a.role))}</span>` : ""}
      <div class="actions" style="justify-content:center">
        <a class="bouton principal" href="#/fil/${encodeURIComponent("prive:" + a.id)}">${esc(t("app.agents.discuter", "Discuter"))}</a>
        <a class="bouton" href="#/memoire/${a.id}">${esc(t("app.agents.ce_que_sait", "Ce que sait {nom}", { nom: a.nom }))}</a>
        ${btn("actif", t("app.agents.activer", "Activer"))}${btn("pause", t("app.agents.mettre_en_pause", "Mettre en pause"))}${btn("inactif", t("app.agents.desactiver", "Désactiver"))}</div></div>
    ${BIB.boutonHtml(a.id)}
    <div id="agent-capacites" data-agent="${esc(a.id)}"></div>
    ${a.competences.length ? `<h2>${esc(t("app.agents.competences", "Compétences"))}</h2><div class="carte"><ul>${a.competences.map((c) => `<li>${esc(c)}</li>`).join("")}</ul></div>` : ""}</div>`;
  BIB.compteur(a.id, $("[data-bib-compteur]"));
  CAPS.sectionAgent(a.id, $("#agent-capacites"));
}

// Avatar modifiable : au survol (ou toujours visible sur écran tactile), un crayon ouvre l'éditeur dans une fenêtre.
const avatarModifiable = (a, etat, taille) => `<span class="av-modifiable">${avatar(a, etat, taille)}
  <button type="button" class="av-crayon" data-action="editer-avatar" data-id="${esc(a.id)}" title="${esc(t("app.agents.modifier_avatar", "Modifier l'avatar"))}" aria-label="${esc(t("app.agents.modifier_avatar_de", "Modifier l'avatar de {nom}", { nom: a.nom }))}">${ico("crayon", 18)}</button></span>`;

// L'ancienne adresse #/avatar/<id> ouvre la fiche de l'agent avec l'éditeur par-dessus.
async function vueAvatar(id) {
  await vueAgent(id);
  editerAvatar(id);
}

// Éditeur d'avatar : forme, yeux et couleur ; « Au hasard » revient au tirage d'après l'identifiant.
async function editerAvatar(id) {
  await chargerAgents();
  const a = E.agents[id];
  if (!a) throw new Error(t("app.x.agent_inconnu", "agent inconnu"));
  const b = apparence(a);
  // (aperçus : « agent~x » pour qu'ils vivent chacun leur vie, avec le caractère de l'agent)
  const apercu = (x, t, act = "repos", id = a.id) => avatar({ id, nom: a.nom, avatar: { perso: true, ...x } }, act, t);
  const dessiner = () => {
    $("#av-apercu").innerHTML = `<div class="av-grand">${apercu(b, 130, "repos", a.id + "~grand")}</div><div class="av-etats">${Object.keys(ETATS).map((act) =>
      `<figure>${apercu(b, 56, act, `${a.id}~${act}`)}<figcaption>${esc(libelleActivite(act))}</figcaption></figure>`).join("")}</div>`;
    for (const cle of ["forme", "yeux"])
      document.querySelectorAll(`#modale [data-av-choix="${cle}"]`).forEach((x) => {
        x.classList.toggle("actif", x.dataset.valeur === b[cle]);
        x.querySelector(".mini").innerHTML = apercu({ ...b, [cle]: x.dataset.valeur }, 44, "repos", `${a.id}~${x.dataset.valeur}`);
      });
    document.querySelectorAll("#modale [data-teinte]").forEach((x) => x.classList.toggle("actif", x.dataset.teinte.toLowerCase() === b.couleur.toLowerCase()));
  };
  const choix = (cle, noms, nomDe) => `<div class="av-choix">${Object.keys(noms).map((k) =>
    `<button type="button" class="av-option" data-av-choix="${cle}" data-valeur="${k}"><span class="mini"></span><span>${esc(nomDe(k))}</span></button>`).join("")}</div>`;
  $("#modale").classList.add("large");
  $("#modale-corps").innerHTML = `<div class="editeur-avatar">
      <div class="entete-modale"><h3>${t("app.x.avatar_de", "Avatar de {a}", { a: esc(a.nom) })}</h3><button type="button" class="rond verre" data-action="fermer" aria-label="${t("medias.fermer", "Fermer")}">${ico("croix", 18)}</button></div>
      <div id="av-apercu" class="av-apercu"></div>
      <h2>${t("app.x.forme", "Forme")}</h2>${choix("forme", FORMES, nomForme)}
      <h2>${t("app.x.yeux", "Yeux")}</h2>${choix("yeux", YEUX, nomYeux)}
      <h2>${t("app.x.couleur", "Couleur")}</h2><div class="av-choix">${PALETTE.map((t) => `<button type="button" class="av-teinte" data-teinte="${t}" style="background:${t}" aria-label="${t}"></button>`).join("")}</div>
      <div class="actions"><button class="bouton principal" id="av-garder">${t("app.moi.enregistrer", "Enregistrer")}</button>
        <button class="bouton" id="av-hasard">${t("app.x.au_hasard", "{a} Au hasard", { a: ico("hasard", 16) })}</button><button class="bouton lien-discret" data-action="fermer">${t("inst.annuler", "Annuler")}</button></div></div>`;
  document.querySelectorAll("#modale [data-av-choix]").forEach((x) => x.addEventListener("click", () => { b[x.dataset.avChoix] = x.dataset.valeur; dessiner(); }));
  document.querySelectorAll("#modale [data-teinte]").forEach((x) => x.addEventListener("click", () => { b.couleur = x.dataset.teinte; dessiner(); }));
  const garder = async (corps, msg) => {
    try {
      const r = await api(`/api/agents/${encodeURIComponent(a.id)}/avatar`, { methode: "POST", corps });
      E.agents[a.id].avatar = r.avatar; toast(msg); $("#modale").close(); rendreCote();
      if (location.hash.startsWith("#/avatar/")) location.hash = `#/agent/${a.id}`; else router();
    } catch (er) { erreur(er); }
  };
  $("#av-garder").addEventListener("click", () => garder({ forme: b.forme, couleur: b.couleur, yeux: b.yeux }, t("app.x.avatar_enregistre", "Avatar enregistré.")));
  $("#av-hasard").addEventListener("click", () => garder({ hasard: true }, t("app.x.avatar_tire_au_hasard", "Avatar tiré au hasard.")));
  dessiner();
  if (!$("#modale").open) $("#modale").showModal();
  $("#modale-corps").scrollTop = 0;
}

const LIBELLES_PORTEE = (p, agent) => p === "moi" ? t("app.x.ce_qu_il_sait_de", "Ce qu'il sait de toi (partagé par tous les agents)")
  : p.startsWith("agent:") ? t("app.memoire.privee_de", "Mémoire privée de {nom}", { nom: agent }) : p.startsWith("projet:") ? t("app.memoire.projet_nom", "Projet {nom}", { nom: p.slice(7) }) : t("app.routines.salon", "Salon {nom}", { nom: p.slice(6) });

async function vueMemoire(id, perimes = false) {
  await chargerAgents();
  const a = E.agents[id];
  titre(`${t("app.x.ce_que_sait", "Ce que sait {a}", { a: a ? a.nom : id })}`);
  const d = await api(`/api/agents/${encodeURIComponent(id)}/memoire?perimes=${perimes ? 1 : 0}`);
  let html = `<div class="page"><div class="actions" style="margin-top:0">
      <button class="bouton" data-action="memoire-perimes" data-id="${esc(id)}" data-perimes="${perimes ? 0 : 1}">${t("app.x.les_souvenirs_perimes", "{a} les souvenirs périmés", { a: perimes ? t("app.x.masquer", "Masquer") : t("app.x.montrer", "Montrer") })}</button></div>`;
  for (const p of d.portees) {
    html += `<h2>${esc(LIBELLES_PORTEE(p.portee, a ? a.nom : id))}</h2>`;
    html += p.souvenirs.length ? p.souvenirs.map((s) => `<div class="carte souvenir" data-id="${s.id}">
        <div class="ligne"><div class="grandit">${s.perime_le ? `<s>${esc(s.texte)}</s>` : esc(s.texte)}</div></div>
        <div class="doux">${esc(typeSouvenir(s.type))} · ${s.valide_depuis.slice(0, 10)} · ${esc(((x) => x === "utilisateur" ? t("app.memoire.source.utilisateur", x) : x)(s.source.replace("|externe", "")))}
          ${s.source.includes("externe") ? `<span class="etiquette externe">${t("app.x.contenu_externe", "contenu externe")}</span>` : ""}
          ${s.perime_le ? `<span class="etiquette">${t("app.x.perime_le", "périmé le {a} ({b})", { a: s.perime_le.slice(0, 10), b: esc(s.raison_peremption || "") })}</span>` : ""}</div>
        ${s.perime_le ? "" : `<div class="actions">${s.source.includes("externe") ? `<button class="bouton petit" data-action="confirmer" data-id="${s.id}" title="${t("app.x.ce_fait_vient_un_mail", "Ce fait vient d'un mail ou d'une page : confirmé, il entre dans ton profil")}">${t("app.x.confirmer", "Confirmer")}</button>` : ""}<button class="bouton petit" data-action="corriger" data-id="${s.id}" data-texte="${esc(s.texte)}">${t("app.x.corriger", "Corriger")}</button>
          <button class="bouton petit danger" data-action="oublier" data-id="${s.id}" data-texte="${esc(s.texte)}">${t("app.x.oublier", "Oublier")}</button></div>`}</div>`).join("")
      : `<p class="doux" style="margin:0 4px">${t("app.x.rien_pour_instant", "Rien pour l'instant.")}</p>`;
  }
  const options = d.portees.map((p) => `<option value="${esc(p.portee)}">${esc(LIBELLES_PORTEE(p.portee, a ? a.nom : id))}</option>`).join("");
  html += `<h2>${t("app.x.retenir_quelque_chose", "Retenir quelque chose")}</h2><form class="carte" id="retenir">
      <label>${t("app.x.ou", "Où")}</label><select name="portee">${options}</select>
      <label>Type</label><select name="type"><option value="fait">${esc(typeSouvenir("fait"))}</option><option value="preference">${t("app.x.preference", "préférence")}</option><option value="decision">${t("app.x.decision", "décision")}</option></select>
      <label>${t("app.x.souvenir", "Souvenir")}</label><input type="text" name="texte" placeholder="${t("app.x.une_phrase_claire_par_exemple", "Une phrase claire, par exemple : j'imprime surtout en PETG")}">
      <div class="actions"><button class="bouton principal">${t("app.x.retenir", "Retenir")}</button></div></form></div>`;
  $("#vue").innerHTML = html;
  $("#retenir").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    try { await api("/api/souvenirs", { methode: "POST", corps: Object.fromEntries(f) }); toast(t("app.x.retenu", "Retenu.")); vueMemoire(id, perimes); } catch (er) { erreur(er); }
  });
}

// --- vues : tâches ---------------------------------------------------------------------------

async function vueTaches(arg) {
  titre(t("nav.taches", "Tâches"));
  const toutes = arg === "toutes";
  const { taches } = await api(`/api/taches?toutes=${toutes ? 1 : 0}`);
  await chargerAgents();
  const cols = toutes ? Object.keys(STATUTS) : ["a_faire", "en_cours", "relecture", "bloquee"];
  const html = cols.map((s) => {
    const ts = taches.filter((x) => x.statut === s);
    return `<div class="colonne"><h3>${esc(t("app.statut." + s, STATUTS[s]))} (${ts.length})</h3>${ts.map((x) => `<a class="carte tache" href="#/tache/${x.id}">
        <div class="ligne">${av("agent:" + x.responsable, 30)}<div class="grandit"><div class="titre">T-${x.id} ${esc(x.titre)}</div>
        <div class="doux">${esc(x.nom_responsable)} · ${esc(t("app.taches.pour", "pour {nom}", { nom: x.nom_demandeur }))}</div></div></div>
        ${x.importance === "haute" ? `<span class="etiquette haute">${esc(t("app.taches.importante", "importante"))}</span>` : ""}
        ${x.raison_blocage && s === "bloquee" ? `<div class="doux" style="color:var(--danger)">${esc(x.raison_blocage)}</div>` : ""}</a>`).join("") || `<p class="colonne-vide">${esc(t("app.taches.rien_ici", "Rien ici"))}</p>`}</div>`;
  }).join("");
  $("#vue").innerHTML = `<div class="page large"><div class="actions" style="margin-top:0"><a class="bouton principal" href="#/nouvelle-tache">${esc(t("etabli.plus_tache", "+ Tâche"))}</a>
      <a class="bouton" href="#/taches${toutes ? "" : "/toutes"}">${esc(toutes ? t("app.taches.seulement_ouvertes", "Seulement les ouvertes") : t("app.taches.tout_historique", "Tout l'historique"))}</a></div>
      ${taches.length ? `<div class="colonnes">${html}</div>` : `<div class="etat-vide">${ico("tache", 34)}<b>${esc(toutes ? t("app.taches.aucune", "Aucune tâche") : t("app.taches.aucune_cours", "Aucune tâche en cours"))}</b>
        <span>${esc(t("app.taches.vide_sous", "Confie un travail à un agent : il le suit jusqu'au bout, avec passations et relecture."))}</span></div>`}</div>`;
}

const EVENEMENTS = { creation: "Création", passation: "Passation", relecture_demandee: "Relecture demandée", relecture: t("app.statut.relecture", "Relecture"),
  terminee: t("app.statut.terminee", "Terminée"), bloquee: t("app.statut.bloquee", "Bloquée"), note: "Note", relance: "Relancée par toi", annulee: "Annulée" };

async function vueTache(n) {
  const { tache: t, historique } = await api(`/api/taches/${n}`);
  titre(`T-${t.id}`);
  await chargerAgents();
  const ouverte = ["a_faire", "en_cours", "relecture", "bloquee"].includes(t.statut);
  const hist = historique.map((h) => `<div class="evt"><div><strong>${esc(trad("app.taches.evt." + h.evenement, EVENEMENTS[h.evenement] || h.evenement))}</strong>
      <span class="doux">· ${esc(h.nom)} · ${heure(h.cree_le)}</span></div>
      ${h.texte ? `<pre>${esc(corpsTraduit(h.texte))}</pre>` : h.evenement === "relecture" ? `<pre>${esc(h.details.verdict === "ok" ? trad("app.taches.verdict_ok", "Verdict : OK") : trad("app.taches.verdict_reprendre", "Verdict : à reprendre"))}\n${esc(h.details.remarques || "")}</pre>`
        : h.details.raison ? `<pre>${esc(h.details.raison)}</pre>` : h.details.note ? `<pre>${esc(h.details.note)}</pre>` : ""}</div>`).join("");
  $("#vue").innerHTML = `<div class="page"><div class="carte">
      <div class="ligne">${av("agent:" + t.responsable, 44)}<div class="grandit"><strong>${esc(t.titre)}</strong>
        <div class="doux">${trad("app.x.responsable_pour", "{a} · responsable {b} · pour {c}", { a: STATUTS[t.statut] || t.statut, b: esc(t.nom_responsable), c: esc(t.nom_demandeur) })}</div></div></div>
      ${t.importance === "haute" ? `<span class="etiquette haute">${trad("app.taches.importante_relue", "importante : relue avant de revenir")}</span>` : ""}
      <p>${md(t.demande)}</p>${t.criteres ? `<p class="doux">${trad("app.x.criteres", "Critères : {a}", { a: esc(t.criteres) })}</p>` : ""}
      <div class="doux">${trad("app.x.passation_tokens_echeance", "{a} passation(s) · {b} / {c} tokens · échéance {d}", { a: t.passations, b: t.tokens, c: t.budget_tokens, d: heure(t.echeance) })}</div>
      ${t.raison_blocage ? `<p style="color:var(--danger)">${trad("app.x.bloquee", "Bloquée : {a}", { a: esc(t.raison_blocage) })}</p>` : ""}
      <div class="actions"><a class="bouton" href="#/fil/${encodeURIComponent("tache:" + t.id)}">${trad("app.x.conversation_de_la_tache", "Conversation de la tâche")}</a>
        ${t.statut === "bloquee" ? `<button class="bouton principal" data-action="relancer" data-n="${t.id}">${trad("decider.relancer", "Relancer")}</button>` : ""}
        ${ouverte ? `<button class="bouton danger" data-action="annuler-tache" data-n="${t.id}">${trad("inst.annuler", "Annuler")}</button>` : ""}</div></div>
    <h2>${trad("app.routines.historique", "Historique")}</h2><div class="historique">${hist}</div></div>`;
}

async function vueNouvelleTache(pour) {
  titre(t("app.x.nouvelle_tache", "Nouvelle tâche"));
  await chargerAgents();
  const fil = pour?.startsWith("salon:") ? (await chargerFils()).find((f) => f.id === pour) : null;      // depuis l'établi d'un projet : son équipe seulement
  const options = Object.values(E.agents).filter((a) => a.etat === "actif" && (!fil || fil.membres.includes(a.id))).map((a) => `<option value="${a.id}"${a.id === pour ? " selected" : ""}>${esc(a.nom)} — ${esc(a.specialite)}</option>`).join("");
  $("#vue").innerHTML = `<div class="page"><form class="carte" id="form-tache">
      <label>${t("app.x.titre", "Titre")}</label><input type="text" name="titre" required>
      <label>${t("app.x.pour", "Pour")}</label><select name="pour">${options}</select>
      <label>${t("app.tache.evt_demande", "Demande")}</label><textarea name="demande" rows="4" required></textarea>
      <label>${t("app.x.criteres_de_reussite_facultatif", "Critères de réussite (facultatif)")}</label><input type="text" name="criteres">
      <div class="cases une"><label><input type="checkbox" name="haute"> ${t("app.x.importante_relue_avant_de_revenir", "Importante (relue avant de revenir)")}</label></div>
      <div class="actions"><button class="bouton principal">${t("app.x.confier_la_tache", "Confier la tâche")}</button></div></form></div>`;
  $("#form-tache").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    try {
      const r = await api("/api/taches", { methode: "POST", corps: { ...f, fil: fil?.id, importance: f.haute ? "haute" : "normale" } });
      location.hash = fil ? `#/projet/${encodeURIComponent(fil.id)}` : `#/tache/${r.tache}`;
    } catch (er) { erreur(er); }
  });
}

async function vueNouveauSalon(avec) {
  titre(t("app.x.nouveau_salon", "Nouveau salon"));
  await chargerAgents();
  const cases = Object.values(E.agents).map((a) => `<label class="membre"><input type="checkbox" name="membres" value="${a.id}"${a.id === avec ? " checked" : ""}>${av("agent:" + a.id, 36)}<span>${esc(a.nom)}</span></label>`).join("");
  const anims = Object.values(E.agents).map((a) => `<option value="${a.id}"${a.id === avec ? " selected" : ""}>${esc(a.nom)}</option>`).join("");
  $("#vue").innerHTML = `<div class="page"><form class="carte" id="form-salon">
      <label>${t("app.x.nom_minuscules_sans_espace", "Nom (minuscules, sans espace)")}</label><input type="text" name="nom" pattern="[a-z0-9][a-z0-9_-]*" required placeholder="${esc(t("app.salon.ex_nom", "atelier"))}">
      <label>${t("app.panneau.membres", "Membres")}</label><div class="cases membres">${cases}</div>
      <label>${t("app.x.animateur_repond_quand_personne_est", "Animateur (répond quand personne n'est mentionné, fait les synthèses)")}</label><select name="animateur">${anims}</select>
      <label>${t("app.x.projet_facultatif_memoire_et_dossier", "Projet (facultatif : mémoire et dossier partagés entre salons du même projet)")}</label><input type="text" name="projet" placeholder="drone">
      <div class="actions"><button class="bouton principal">${t("app.x.creer_le_salon", "Créer le salon")}</button></div></form></div>`;
  $("#form-salon").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const membres = fd.getAll("membres");
    let animateur = fd.get("animateur");
    if (!membres.includes(animateur)) animateur = membres[0];
    try {
      const r = await api("/api/salons", { methode: "POST", corps: { nom: fd.get("nom"), membres, animateur, projet: fd.get("projet") || null } });
      location.hash = `#/fil/${encodeURIComponent(r.id)}`;
    } catch (er) { erreur(er); }
  });
}

// --- vues : décisions ------------------------------------------------------------------------

// Cartes en forme de message : tout est modifiable, puis Envoyer (= modifier et confirmer) ou Supprimer (= refuser).
function composeur(v, icone, genre, lignes, texte, note = "") {
  const nomV = nomAgentAffiche(v.agent, v.nom);
  const titreAction = genre === "Mail"
    ? t("app.dec.veut_envoyer_mail", "{nom} veut envoyer ce mail", { nom: `<b>${esc(nomV)}</b>` })
    : t("app.dec.veut_envoyer_msg", "{nom} veut envoyer ce message", { nom: `<b>${esc(nomV)}</b>` });
  return `<form class="carte validation composeur dec-carte" data-n="${v.id}">
    ${DEC.tete(v, titreAction)}
    ${lignes.map(([lib, nom, val, attr]) => `<label class="composeur-ligne"><span>${esc(lib)}</span>${nom
      ? `<input type="text" name="${nom}" value="${esc(val || "")}" ${attr || ""}>` : `<span class="composeur-fixe">${esc(val || "")}</span>`}</label>`).join("")}
    <textarea name="texte" class="composeur-texte" rows="${Math.min(16, Math.max(5, String(texte || "").split("\n").length + 2))}" aria-label="${esc(t("app.dec.texte_modifiable", "Texte (modifiable)"))}">${esc(texte || "")}</textarea>${note}
    ${DEC.actions(t("app.dec.envoyer", "Envoyer"), "", 'data-decision="modifier"', 'type="button" data-supprimer')}</form>`;
}

const COMPOSEURS = {
  mail_envoyer: (v) => composeur(v, ico("enveloppe", 16), t("decider.nature.mail", "Mail"), [
    [t("app.dec.objet", "Objet"), "objet", v.arguments.objet],
    [t("app.dec.de", "De"), null, v.de || v.arguments.compte],
    [t("app.dec.a", "À"), "a", v.arguments.a, 'autocomplete="off"'],
  ], v.arguments.texte),
  nav_envoyer_message: (v) => {
    let site = v.site; try { site = new URL(v.site).hostname.replace(/^www\./, ""); } catch (e) { /* adresse inconnue */ }
    return composeur(v, ico("bulle", 16), "Message", [
      [t("app.dec.site", "Site"), null, site || "?"],
      [t("app.dec.a", "À"), null, v.arguments.destinataire || "—"],
      [t("app.dec.bouton", "Bouton"), null, v.bouton || `[${v.arguments.bouton}]`],
    ], v.arguments.texte, avertirReseau(site));
  },
};

// Réseaux sociaux : leurs règles interdisent ou limitent souvent les comptes automatisés. Dit avant d'envoyer ou de publier.
const RESEAUX = /(^|\.)(facebook|instagram|threads|tiktok|linkedin|twitter|x|reddit|snapchat|pinterest|youtube|discord|whatsapp|bsky|tinder|bumble)\.(com|net|app|co)$/;
const avertirReseau = (site) => (RESEAUX.test(site || "") ? `<p class="note">${esc(t("app.dec.avertir_reseau", "{site} peut interdire les comptes automatisés, et suspendre le tien. Plus sûr : refuse, copie le texte et publie-le toi-même.", { site }))}</p>` : "");

// Clics du navigateur qui paient ou publient : la carte montre le montant lu sur la page ou le texte exact.
// Confirmer ou refuser seulement (jamais « toujours ») ; payer redemande l'empreinte.
function carteClic(v) {
  const d = v.details, achat = d.genre === "achat";
  const total = achat ? (d.total || "") : "";
  const nomV = nomAgentAffiche(v.agent, v.nom);
  let hote = d.site || "?"; try { hote = new URL(d.site).hostname.replace(/^www\./, ""); } catch (e) { /* adresse inconnue : telle quelle */ }
  const corps = achat
    ? `<div class="montant">${total ? esc(total) : `<span style="color:var(--danger)">${esc(t("app.dec.montant_non_trouve", "Montant non trouvé sur la page : regarde l’écran avant de payer."))}</span>`}</div>
       ${d.prix.length ? `<details><summary>${esc(t("app.dec.prix_lus", "Prix lus sur la page ({n})", { n: d.prix.length }))}</summary><pre>${esc(d.prix.join("\n"))}</pre></details>` : ""}`
    : (d.textes.length ? d.textes.map((tx) => `<label>${esc(tx.champ)}</label><pre class="publication">${esc(tx.texte)}</pre>`).join("")
      : `<p class="doux">${esc(t("app.dec.aucun_texte_onglet", "Aucun texte écrit par l’agent dans cet onglet : regarde l’écran pour voir ce qui sera publié."))}</p>`);
  const titreClic = achat
    ? t("app.dec.veut_payer", "{nom} veut payer sur {hote}", { nom: `<b>${esc(nomV)}</b>`, hote: `<b>${esc(hote)}</b>` })
    : t("app.dec.veut_publier", "{nom} veut publier sur {hote}", { nom: `<b>${esc(nomV)}</b>`, hote: `<b>${esc(hote)}</b>` });
  return `<form class="carte validation dec-carte dec-engage" data-n="${v.id}" data-genre="${d.genre}" data-total="${esc(total)}" data-site="${esc(d.site)}">
    ${DEC.tete(v, titreClic)}
    <div class="dec-corps"><p class="dec-bouton-lu">${esc(t("app.dec.bouton_lu", "Bouton « {bouton} »", { bouton: d.bouton }))}</p>${corps}${achat ? "" : avertirReseau(d.site)}
      <a class="lien-ico" href="#/direct/${esc(v.agent)}/${d.onglet}">${ico("ecran", 16)} ${esc(t("app.dec.voir_ecran", "Voir l'écran"))}</a></div>
    ${DEC.actions(achat ? (total ? t("app.dec.payer_montant", "Payer {total}", { total }) : t("app.dec.payer", "Payer")) : t("app.dec.publier", "Publier"))}</form>`;
}

function avantApres(c) {
  if (c.erreur) return `<p class="doux">${esc(c.erreur)}</p>`;
  const score = (r) => r ? `${esc(r.score)}${r.echecs.length ? t("app.x.echecs", " — échecs : ") + r.echecs.map((e) => esc(e.nom)).join(", ") : ""}` : t("app.x.pas_teste", "pas testé");
  return `<div class="historique"><div>Tests ${c.nouvel_agent ? t("app.x.nouvel_agent", "(nouvel agent)") : `${t("app.x.avant", "avant : {a}", { a: score(c.en_service) })}`}</div>
    <div>${t("app.x.tests_apres", "Tests après : {a}", { a: score(c.brouillon) })}</div>
    ${c.outils ? listeOutils(c.outils) : ""}
    <details><summary>${t("app.x.voir_la_fiche_avant_apres", "Voir la fiche (avant / après)")}</summary><pre>${(c.difference || t("app.x.aucune_difference", "(aucune différence)")).split("\n").map((l) =>
      /^[+-](?![+-]{2})/.test(l) ? `<span class="${l[0] === "+" ? "ajout" : "retrait"}">${esc(l)}</span>` : esc(l)).join("\n")}</pre></details></div>`;
}

// La liste d'outils proposée par le Forgeron, outil par outil, avec la raison de chaque retrait ou ajout.
function listeOutils(o) {
  const raisons = (d, signe) => Object.entries(d || {}).map(([n, r]) =>
    `<div><span class="${signe === "+" ? "ajout" : "retrait"}">${signe} ${esc(n)}</span> <span class="doux">— ${esc(r)}</span></div>`).join("");
  return `<details open><summary>${t("app.x.outils_proposes_outils", "Outils proposés : {a} outils", { a: o.nombre })}</summary>
    ${raisons(o.ajoutes, "+")}${raisons(o.retires, "−")}
    <div class="doux">${t("app.x.gardes", "Gardés : {a}", { a: esc((o.autres || []).join(", ") || "aucun") })}</div>
    <div class="doux">${t("app.x.socle_toujours", "Socle (toujours) : {a}", { a: esc((o.socle || []).join(", ")) })}</div></details>`;
}

// --- demandes de fusion (PR) des agents : une ligne par projet, qui se déroule ---------------
const PR = { projets: [], ouverts: new Set(), choisies: new Set(), cours: {} };
const clePR = (projet, n) => `${projet}#${n}`;
const ETATS_PR = { conflit: ["conflit", "externe"], brouillon: ["brouillon", ""], verifications: [t("app.x.verifications_en_echec_ou_en", "vérifications en échec ou en cours"), "haute"], bloquee: [t("app.x.bloquee_par_github", "bloquée par GitHub"), "haute"] };
const fusionnable = (p) => !["conflit", "brouillon"].includes(p.etat) && !["en_cours", "a_reprendre"].includes(p.relecture?.etat);
function etiquetteRelecture(p) {
  const r = p.relecture || {};
  if (r.etat === "relue") return ` <span class="etiquette relue">${t("app.x.relue_par_court", "relue par {a}", { a: esc(r.par) })}</span>`;
  if (r.etat === "a_reprendre") return ` <span class="etiquette haute">${t("app.x.reprendre_dit", "à reprendre, dit {a}", { a: esc(r.par) })}</span>`;
  if (r.etat === "en_cours") return ` <span class="etiquette haute">${r.par ? `${t("app.x.relecture_par_pas_finie", "relecture par {a} pas finie", { a: esc(r.par) })}` : t("app.x.travail_en_cours", "travail en cours")}</span>`;
  return r.etat === "pas_relue" ? ` <span class="etiquette haute">${t("app.x.pas_relue_par", "pas relue par {a}", { a: esc(r.par) })}</span>` : "";
}
const sPR = (n) => (n > 1 ? "s" : "");
const participePR = (quoi, n) => (quoi === "fusionner" ? (n > 1 ? t("app.x.fusionnees", "fusionnées") : t("app.x.fusionnee", "fusionnée")) : (n > 1 ? t("app.x.refusees", "refusées") : t("app.x.refusee_2", "refusée")));

function htmlPR() {
  if (!PR.projets.length) return "";
  return PR.projets.map((x) => {
    const par = {};
    for (const p of x.prs) (par[p.agent] ||= { nom: p.nom || t("app.x.agent_inconnu", "agent inconnu"), n: 0 }).n++;
    const agents = Object.entries(par), ouvert = PR.ouverts.has(x.projet), cours = PR.cours[x.projet];
    const pretes = x.prs.filter(fusionnable).length, choisies = x.prs.filter((p) => PR.choisies.has(clePR(x.projet, p.numero))).length;
    const bloque = cours ? " disabled" : "";
    return `<div class="carte groupe-pr">
      <div class="pr-entete"><button class="pr-tete" data-action="pr-derouler" data-projet="${esc(x.projet)}" aria-expanded="${ouvert}">
        <span class="pr-visages">${agents.filter(([id]) => id).slice(0, 4).map(([id]) => av("agent:" + id, 34)).join("")}</span>
        <span class="grandit"><b>${t("app.x.pr_sur", "{a} PR sur {b}", { a: x.prs.length, b: esc(x.projet) })}</b>
          <small>${cours ? esc(cours) : agents.length ? t("app.x.par_3", "par ") + agents.map(([, a]) => esc(a.nom) + (agents.length > 1 ? ` (${a.n})` : "")).join(", ") : ""}</small></span>
        ${ico("chevron", 16, "chevron")}</button>
        ${pretes ? `<button class="bouton principal" data-action="pr-tout" data-projet="${esc(x.projet)}"${bloque}>${x.prs.length > 1 ? t("app.x.tout_fusionner", "Tout fusionner") : t("app.x.fusionner", "Fusionner")}</button>` : ""}</div>
      ${x.erreur ? `<div class="doux pr-erreur">${esc(x.erreur)}</div>` : ""}
      ${ouvert && x.prs.length ? `<div class="pr-liste">${x.prs.map((p) => lignePR(x, p, bloque)).join("")}</div>
        <div class="actions"><button class="bouton principal" data-action="pr-choisies" data-quoi="fusionner" data-projet="${esc(x.projet)}"${choisies && !cours ? "" : " disabled"}>${t("app.x.fusionner_la_selection", "Fusionner la sélection{a}", { a: choisies ? ` (${choisies})` : "" })}</button>
        <button class="bouton danger" data-action="pr-choisies" data-quoi="refuser" data-projet="${esc(x.projet)}"${choisies && !cours ? "" : " disabled"}>${t("app.x.refuser_la_selection", "Refuser la sélection")}</button></div>` : ""}</div>`;
  }).join("");
}

function lignePR(x, p, bloque) {
  const [texte, genre] = ETATS_PR[p.etat] || [];
  return `<div class="pr-ligne"><input type="checkbox" data-pr="${esc(clePR(x.projet, p.numero))}" aria-label="${t("app.x.choisir_la_pr", "Choisir la PR {a}", { a: p.numero })}"
      ${PR.choisies.has(clePR(x.projet, p.numero)) ? "checked" : ""}${bloque}>
    <span class="pr-numero">#${p.numero}</span>
    <div class="grandit"><details data-lue="${esc(clePR(x.projet, p.numero))}"><summary>${esc(p.titre)}</summary><p>${esc(p.description) || t("app.x.pas_de_description", "Pas de description.")}</p></details>
      <div class="doux">${esc(p.nom || t("app.x.agent_inconnu", "agent inconnu"))} · ${quand(p.cree_le)}${p.fichiers != null ? ` ${t("app.x.fichier", "· {a} fichier{b}", { a: p.fichiers, b: sPR(p.fichiers) })} <span class="plus">+${p.ajouts}</span> <span class="moins">−${p.retraits}</span>` : ""}
        · <a href="${esc(p.lien)}" target="_blank" rel="noopener">${t("app.x.voir_sur_github", "voir sur GitHub")}</a>${texte ? ` <span class="etiquette ${genre}">${texte}</span>` : ""}${etiquetteRelecture(p)}</div></div></div>`;
}

function dessinerPR() {
  const z = $("#prs");
  if (!z) return;
  const lues = new Set([...z.querySelectorAll("details[open]")].map((x) => x.dataset.lue));      // descriptions dépliées : gardées
  if (PR.projets.length) {
    z.innerHTML = htmlPR();
    z.querySelectorAll("details").forEach((x) => { x.open = lues.has(x.dataset.lue); });
  } else if (location.hash.startsWith("#/cartes")) vueCartes();
}

async function relirePR() {
  PR.projets = (await api("/api/pr")).projets;
  if ($("#prs")) dessinerPR(); else if (PR.projets.length && location.hash.startsWith("#/cartes")) vueCartes();
}

// Une par une, dans l'ordre des numéros : chaque fusion change la branche visée, GitHub revérifie la suivante.
async function deciderPR(projet, prs, quoi) {
  const rates = [];
  let faites = 0;
  for (const [i, p] of prs.entries()) {
    PR.cours[projet] = `${t("app.x.de_la_pr_sur", "{a} de la PR #{b} ({c} sur {d})…", { a: quoi === "fusionner" ? t("app.x.fusion", "Fusion") : t("app.x.refus", "Refus"), b: p.numero, c: i + 1, d: prs.length })}`;
    dessinerPR();
    try {
      await api(`/api/pr/${encodeURIComponent(projet)}/${p.numero}`, { methode: "POST", corps: { decision: quoi, sha: p.sha } });
      faites++;
      const x = PR.projets.find((y) => y.projet === projet);
      if (x) x.prs = x.prs.filter((y) => y.numero !== p.numero);
      PR.choisies.delete(clePR(projet, p.numero));
    } catch (er) { rates.push(er.message || String(er)); }
  }
  delete PR.cours[projet];
  PR.projets = PR.projets.filter((x) => x.prs.length || x.erreur);
  if (faites) toast(`${t("app.x.pr_sur_2", "{a} PR {b} sur {c}.", { a: faites, b: participePR(quoi, faites), c: projet })}`);
  if (rates.length) modale(`<h3 style="margin-top:0">${t("app.x.pr_pas", "{a} PR pas {b}", { a: rates.length, b: participePR(quoi, rates.length) })}</h3>${rates.map((r) => `<p>${esc(r)}</p>`).join("")}`);
  dessinerPR();
}

const ACTIONS_PR = {
  "pr-derouler"(d) { PR.ouverts.has(d.projet) ? PR.ouverts.delete(d.projet) : PR.ouverts.add(d.projet); dessinerPR(); },
  async "pr-tout"(d) {
    const x = PR.projets.find((y) => y.projet === d.projet), prs = x.prs.filter(fusionnable), reste = x.prs.length - prs.length;
    await confirmerFusion(x, prs, reste ? `${t("app.x.pr_en_conflit_en_brouillon", "\n\n{a} PR en conflit, en brouillon ou dont la relecture n'est pas passée {b} de côté.", { a: reste, b: reste > 1 ? t("app.x.seront_laissees", "seront laissées") : t("app.x.sera_laissee", "sera laissée") })}` : "");
  },
  async "pr-choisies"(d) {
    const x = PR.projets.find((y) => y.projet === d.projet), prs = x.prs.filter((p) => PR.choisies.has(clePR(d.projet, p.numero)));
    if (d.quoi === "fusionner") return confirmerFusion(x, prs, "");
    if (!confirm(`${t("app.x.refuser_pr_sur_elles_sont", "Refuser {a} PR sur {b} ?\n\nElles sont fermées sans être fusionnées. Tu peux les rouvrir sur GitHub.", { a: prs.length, b: d.projet })}`)) return;
    await deciderPR(d.projet, prs, "refuser");
  },
};

async function confirmerFusion(x, prs, suite) {
  const alertes = prs.filter((p) => p.etat === "verifications").length;
  const nonRelues = prs.filter((p) => ["pas_relue", "en_cours", "a_reprendre"].includes(p.relecture?.etat)).length;
  if (!confirm(`${t("app.x.fusionner_pr_dans_sur", "Fusionner {a} PR dans {b} sur {c} ?\n\n{d}", { a: prs.length, b: [...new Set(prs.map((p) => p.vers))].join(", "), c: x.projet, d: prs.map((p) => `#${p.numero} ${p.titre}`).join("\n") })}`
    + `${t("app.x.si_ce_projet_se_met", "\n\nSi ce projet se met en ligne tout seul, ces changements partent en production.")}`
    + (alertes ? `${t("app.x.attention_pr_avec_des_verifications", "\n\nAttention : {a} PR avec des vérifications en échec ou pas encore finies.", { a: alertes })}` : "")
    + (nonRelues ? `${t("app.x.attention_pr_par_agent_qui", "\n\nAttention : {a} PR {b} par l'agent qui vérifie.", { a: nonRelues, b: nonRelues > 1 ? t("app.x.pas_validees", "pas validées") : t("app.x.pas_validee", "pas validée") })}` : "") + suite)) return;
  await deciderPR(x.projet, prs, "fusionner");
}

document.addEventListener("change", (e) => {
  const cle = e.target.dataset?.pr;
  if (!cle) return;
  e.target.checked ? PR.choisies.add(cle) : PR.choisies.delete(cle);
  dessinerPR();
});

function vueCartes() { return DEC.vue(); }

// Cartes qui changent la liste d'outils d'un agent : confirmer ou refuser, rien d'autre.
const OUTILS_DE_LISTE = ["demander_outil", "reviser_outils"];

// Une carte de validation : faite pour son genre (achat, publication, mail, message), sinon la carte générale.
// --- Téléphone : la fenêtre d'autorisation, le mot de passe masqué, le bandeau Stop -------------------------------
// Contrat (docs/TELEPHONE.md) : la carte a details.genre « telephone » ou « telephone_secret » ; le flux envoie
// telephone_demande (une fenêtre à montrer) et l'état porte « telephone » (la session ouverte, ou null).
const TEL = { vues: new Set() };
const TEL_RIEN = t("app.x.rien_ne_sera_envoye_paye", "Rien ne sera envoyé, payé ou supprimé sans ton accord.");
const estTelephone = (v) => String(v.details?.genre || "").startsWith("telephone");
function htmlTelephone(v) {
  const d = v.details, quoi = d.genre === "telephone_secret" ? t("app.x.besoin_un_mot_de_passe", "a besoin d'un mot de passe sur ton téléphone") : t("app.x.veut_utiliser_ton_telephone", "veut utiliser ton téléphone");
  return `<div class="carte dec-carte dec-engage">${DEC.tete(v, `<b>${esc(d.nom || v.nom)}</b> ${quoi}`)}
    ${d.objectif || d.application ? `<p class="dec-corps-texte">${esc(d.objectif || d.application)}</p>` : ""}
    <div class="dec-actions"><button type="button" class="dec-btn oui" data-tel="ouvrir" data-tel-n="${v.id}">${t("app.x.voir_la_demande", "{a} Voir la demande", { a: ico("telephone", 20) })}</button></div></div>`;
}
function corpsTelephone(v) {
  const d = v.details, nom = esc(d.nom || v.nom);
  const titre = d.genre === "telephone_secret" ? t("app.x.besoin_un_mot_de_passe", "a besoin d'un mot de passe sur ton téléphone")
    : d.origine === "demande" ? t("app.x.va_utiliser_ton_telephone_comme", "va utiliser ton téléphone, comme tu l'as demandé") : t("app.x.propose_utiliser_ton_telephone", "propose d'utiliser ton téléphone");
  const tete = `<div class="tel-tete">${av("agent:" + v.agent, 44)}<div><strong>${nom}</strong> ${titre}</div></div>`;
  if (d.genre === "telephone_secret") return `<form class="tel-corps" data-tel-n="${v.id}" autocomplete="off">${tete}
    <p>${t("app.x.pour", "Pour")} <b>${esc(d.application || t("app.x.application", "l'application"))}</b>${t("app.x.il_va_droit_au_telephone", "{a}. Il va droit au téléphone : ni gardé, ni montré à {b}.", { a: d.objectif ? " — " + esc(d.objectif) : "", b: nom })}</p>
    <input class="tel-secret" type="password" autocomplete="off" aria-label="${t("decider.nature.mot_de_passe", "Mot de passe")}" placeholder="${t("decider.nature.mot_de_passe", "Mot de passe")}">
    <p class="tel-rien">${TEL_RIEN}</p>
    <div class="tel-boutons"><button type="button" data-tel="refuser">${t("decider.refuser", "Refuser")}</button><button type="button" data-tel="deja">${t("app.x.deja_fait", "Déjà fait")}</button><button type="submit" class="tel-oui">${t("app.x.valider", "Valider")}</button></div></form>`;
  return `<div class="tel-corps" data-tel-n="${v.id}">${tete}<p class="tel-objectif">${esc(d.objectif)}</p>
    <ol class="tel-etapes">${(d.etapes || []).map((e) => `<li>${esc(e)}</li>`).join("")}</ol>
    <p class="tel-rien">${TEL_RIEN}</p>
    <div class="tel-boutons"><button type="button" data-tel="refuser">${t("decider.refuser", "Refuser")}</button><button type="button" class="tel-oui" data-tel="autoriser">${t("app.x.autoriser", "Autoriser")}</button></div></div>`;
}
function fenetreTelephone() {
  let f = document.getElementById("tel-fenetre");
  if (!f) { f = document.createElement("dialog"); f.id = "tel-fenetre"; f.className = "tel-fenetre"; document.body.append(f); }
  return f;
}
async function ouvrirTelephone(n) {
  const { validations } = await api("/api/validations");
  const v = validations.find((x) => x.id === n && estTelephone(x));
  if (!v) return;
  TEL.vues.add(n);
  const f = fenetreTelephone();
  f.innerHTML = corpsTelephone(v);
  if (!f.open) f.showModal();
  f.querySelector(".tel-secret")?.focus();
}
async function verifierDemandesTelephone() {
  if (document.getElementById("tel-fenetre")?.open) return;
  const { validations } = await api("/api/validations");
  const v = validations.find((x) => estTelephone(x) && !TEL.vues.has(x.id));
  if (v) await ouvrirTelephone(v.id);
}
async function deciderTelephone(n, corps, quoi) {
  const f = fenetreTelephone();
  try {
    await api(`/api/validations/${n}`, { methode: "POST", corps });
    toast({ autoriser: t("app.x.telephone_autorise_pour_cette_mission", "Téléphone autorisé pour cette mission"), refuser: t("app.x.refuse_rien_est_fait", "Refusé : rien n'est fait"), deja: t("app.x.note_tu_as_tape_toi", "Noté : tu l'as tapé toi-même"), valider: t("app.x.mot_de_passe_transmis_au", "Mot de passe transmis au téléphone") }[quoi]);
    f.close();
  } catch (er) { erreur(er); } finally { const i = f.querySelector(".tel-secret"); if (i) i.value = ""; }
}
function bandeauTelephone(s) {
  let b = document.getElementById("tel-bandeau");
  if (!s) { if (b) b.hidden = true; return; }
  if (!b) { b = document.createElement("div"); b.id = "tel-bandeau"; b.className = "tel-bandeau"; document.body.append(b); }
  b.innerHTML = `<span><b>${esc(E.agents?.[s.agent]?.nom || s.agent)}</b> ${t("app.x.utilise_ton_telephone", "utilise ton téléphone{a}", { a: s.objectif ? " — " + esc(s.objectif) : "" })}</span><button type="button" data-tel="stop">Stop</button>`;
  b.hidden = false;
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-tel]");
  if (!b) return;
  const quoi = b.dataset.tel, n = Number(b.dataset.telN || b.closest("[data-tel-n]")?.dataset.telN);
  if (quoi === "stop") {
    try { await api("/api/telephone/stop", { methode: "POST" }); bandeauTelephone(null); toast(t("app.x.telephone_session_arretee", "Téléphone : session arrêtée")); } catch (er) { erreur(er); }
  } else if (quoi === "ouvrir") ouvrirTelephone(n).catch(erreur);
  else deciderTelephone(n, { decision: quoi === "refuser" ? "refuser" : "confirmer" }, quoi);
});
document.addEventListener("submit", (e) => {
  const f = e.target.closest("form.tel-corps");
  if (!f) return;
  e.preventDefault();
  const i = f.querySelector(".tel-secret"), secret = i.value;
  i.value = "";
  if (!secret) return i.focus();
  deciderTelephone(Number(f.dataset.telN), { decision: "confirmer", secret }, "valider");
});

// Ce qui ne se donne jamais « toujours » : le serveur le refuse (voir validations.py), la carte n'en propose pas le bouton.
const SANS_TOUJOURS = ["demander_outil", "reviser_outils", "telephone_agir", "modeler_3d_local", "mail_envoyer", "forge_installer"];
function htmlValidation(v) {
  if (v.details?.genre === "installation") return INST.html(v);
  if (estTelephone(v)) return htmlTelephone(v);
  if (v.details) return carteClic(v);
  if (COMPOSEURS[v.outil]) return COMPOSEURS[v.outil](v);
  if (v.equipe) return carteEquipe(v);
  const champs = OUTILS_DE_LISTE.includes(v.outil) ? [] : Object.entries(v.arguments);
  const plus = (champs.length ? `<button type="submit" class="dec-lien" data-decision="modifier">${t("app.x.valider_avec_mes_changements", "Valider avec mes changements")}</button>` : "")
    + (SANS_TOUJOURS.includes(v.outil) ? "" : `<button type="submit" class="dec-lien" data-decision="toujours">${t("app.x.toujours_autoriser", "Toujours autoriser")}</button>`);
  return `<form class="carte validation dec-carte${v.avant_apres || v.liste_outils ? " dec-large" : ""}" data-n="${v.id}">
      ${DEC.tete(v, `<b>${esc(v.nom)}</b> ${esc(t("app.dec.veut", "veut"))} ${esc(v.resume)}`)}
      ${v.externe && ["terminal", "projet_commande"].includes(v.outil) ? `<p class="doux">${esc(t("app.dec.pourquoi_externe", "Cette conversation contient un mail, une page ou une pièce jointe : une commande y attend toujours ton accord."))}${v.fil ? ` <button type="button" class="lien" data-action="retirer-externe" data-fil="${esc(v.fil)}">${esc(t("app.x.retirer_ce_contenu_de_la", "Retirer ce contenu de la conversation"))}</button>` : ""}</p>` : ""}
      ${v.avant_apres ? avantApres(v.avant_apres) : ""}
      ${v.liste_outils ? listeOutils(v.liste_outils) : ""}
      ${champs.length ? `<div class="dec-champs">${champs.map(([k, val]) => `<label>${esc(t("app.dec.champ." + k, k))}</label>${String(val).length > 80
        ? `<textarea name="${esc(k)}" rows="4">${esc(val)}</textarea>` : `<input type="text" name="${esc(k)}" value="${esc(val)}">`}`).join("")}</div>` : ""}
      ${DEC.actions(t("app.x.valider", "Valider"), plus)}</form>`;
}

// L'équipe d'un projet à installer : un agent par ligne (rôle, accès, qui vérifie), sa fiche à dérouler.
function carteEquipe(v) {
  const e = v.equipe, nouveaux = e.agents.filter((a) => a.nouveau).length;
  return `<form class="carte validation dec-carte dec-large" data-n="${v.id}">
    ${DEC.tete(v, `<b>${esc(v.nom)}</b> ${t("app.x.veut_installer_equipe", "veut installer l'équipe")} <b>${esc(e.nom)}</b>`)}
    <p class="dec-corps-texte">${esc(e.resume)}</p>
    ${e.agents.map((a) => `<div class="ligne membre-equipe">${avatar({ id: a.id, avatar: a.avatar }, "repos", 44)}<div class="grandit">
      <b>${esc(a.nom)}</b>${a.nouveau ? "" : ` <span class="doux">${t("app.x.deja_en_service", "déjà en service")}</span>`}<div>${esc(a.role)}</div>
      ${a.nouveau ? `<div class="doux">${t("app.x.acces_tests_verifie_par", "Accès : {a} · tests : {b} · vérifié par {c}", { a: esc(a.acces.join(", ") || t("app.x.aucun_en_plus", "aucun en plus")), b: a.tests ? esc(a.tests) : t("app.x.pas_encore_joues", "pas encore joués"), c: esc(a.verifie_par) })}</div>` : ""}
      <details><summary>${t("app.x.voir_sa_fiche", "Voir sa fiche")}</summary><pre>${esc(a.fiche)}</pre></details></div></div>`).join("")}
    ${e.entreprise || e.voix ? `<details><summary>${t("app.x.ce_que_toute_equipe_sait", "Ce que toute l'équipe sait du projet")}</summary><pre>${esc([e.entreprise, e.voix].filter(Boolean).join("\n\n"))}</pre></details>` : ""}
    ${DEC.actions(`${t("app.x.installer", "Installer {a}", { a: nouveaux > 1 ? t("app.x.les_n_agents", "les {n} agents", { n: nouveaux }) : t("app.x.equipe", "l'équipe") })}`)}</form>`;
}

// Les boutons des cartes (page À décider ou fil de la conversation) ; apres() est appelé une fois la décision prise.
function brancherValidations(racine, apres, options = {}) {
  racine.querySelectorAll("form.composeur").forEach((f) => {
    // Entrée dans une ligne (objet, destinataire) n'envoie rien : seul le bouton Envoyer envoie.
    f.querySelectorAll("input").forEach((i) => i.addEventListener("keydown", (e) => { if (e.key === "Enter") e.preventDefault(); }));
    f.querySelector("[data-supprimer]").addEventListener("click", async () => {
      const refuser = () => api(`/api/validations/${f.dataset.n}`, { methode: "POST", corps: { decision: "refuser" } });
      if (options.annuler) return options.annuler(f, refuser, apres, `${t("app.x.refusee_rien_est_parti", "V-{a} refusée : rien n'est parti", { a: f.dataset.n })}`);
      try { await refuser(); toast(`${t("app.x.supprime_rien_est_parti", "V-{a} : supprimé, rien n'est parti", { a: f.dataset.n })}`); apres(); }
      catch (er) { erreur(er); }
    });
  });
  racine.querySelectorAll("form.validation:not(.composeur) input").forEach((i) => i.addEventListener("keydown", (e) => { if (e.key === "Enter") e.preventDefault(); }));
  racine.querySelectorAll("form.validation").forEach((f) => f.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (f.classList.contains("composeur") && !e.submitter) return;
    const decision = e.submitter?.dataset.decision || "confirmer";
    const args = decision === "modifier" ? Object.fromEntries(new FormData(f)) : undefined;
    if (decision === "toujours" && !confirm(t("app.x.autoriser_toujours_cette_action_pour", "Autoriser toujours cette action pour cet agent ? (révocable dans Profil › Règles)"))) return;
    const achat = f.dataset.genre === "achat" && decision !== "refuser";
    if (achat) {
      E.moi ??= await api("/api/moi").catch(() => ({}));
      // Sans clé d'accès, Guilde ne peut pas redemander l'empreinte : une confirmation à la place.
      if (!E.moi.cle && !confirm(`${t("app.x.payer_sur", "Payer {a} sur {b} ?", { a: f.dataset.total || t("app.x.montant_non_trouve", "(montant non trouvé)"), b: f.dataset.site })}`)) return;
    }
    const envoyer = () => api(`/api/validations/${f.dataset.n}`, { methode: "POST", corps: { decision, arguments: args } });
    if (decision === "refuser" && options.annuler) return options.annuler(f, envoyer, apres, `${t("app.x.refusee_rien_est_parti", "V-{a} refusée : rien n'est parti", { a: f.dataset.n })}`);
    try {
      let r;
      try { r = await envoyer(); } catch (er) {
        if (er.message !== "empreinte") throw er;
        toast(t("app.x.pose_ton_doigt_pour_payer", "Pose ton doigt pour payer."));
        await deverrouiller();
        r = await envoyer();
      }
      toast(`V-${f.dataset.n} : ${t("app.dec.etat." + r.etat, r.etat)}`); apres();
    } catch (er) { erreur(er); }
  }));
}

// --- vues : plus ---------------------------------------------------------------------------------

// --- réglages : un menu de sections à gauche, le contenu à droite (sur téléphone : la liste, puis une section) ----

const SECTIONS = [
  { id: "profil", icone: "personne", nom: "Profil", sous: "Cet appareil, notifications, empreinte, préférences" },
  { id: "nouveautes", icone: "enveloppe", nom: "Nouveautés", sous: "Ce qui change, et des astuces", vue: () => NOUV.vue() },
  { id: "intelligence", icone: "puce", nom: "Intelligence", sous: "L'IA de ton PC, ou celle d'un fournisseur" },
  { id: "memoire", icone: "memoire", nom: "Mémoire", sous: "Importer ta mémoire, ce que savent les agents" },
  { id: "connexions", lien: "#/connexions", icone: "fil", nom: "Connexions", sous: "Courrier, services en ligne, navigateur" },
  { groupe: "Automatisation" },
  { id: "rappels", icone: "cloche", nom: "Rappels", sous: "Ce que Flamou te rappelle, et quand", vue: () => RAP.vue() },
  { id: "routines", icone: "horloge", nom: "Routines", sous: "Ce que les agents font d'eux-mêmes", vue: (a) => vueRoutines(a) },
  { id: "capacites", lien: "#/capacites", icone: "etincelle", nom: "Capacités", sous: "Ce que chaque agent peut faire sur ton PC et tes outils" },
  { id: "competences", icone: "diplome", nom: "Compétences", sous: "Tâches apprises en les montrant", vue: () => vueCompetences() },
  { id: "activite", icone: "courbe", nom: "Activité", sous: "Responsabilités et résultats récents", vue: () => vueActivite() },
  { groupe: "Sécurité" },
  { id: "appareils", icone: "telephone", nom: "Appareils", sous: "Téléphone, PC, appairage", vue: () => vueAppareils() },
  { id: "telephone-android", icone: "telephone", nom: t("app.x.telephone_android", "Téléphone Android"), sous: "Piloter ton téléphone Android en Wi-Fi local", vue: () => vueTelephone() },
  { id: "permissions", icone: "cle", nom: "Permissions et comptes", sous: "Accès des agents, comptes, trousseau", vue: () => vuePermissions() },
  { id: "regles", icone: "bouclier", nom: "Règles", sous: "Actions toujours autorisées", vue: () => vueRegles() },
  { id: "sauvegarde", icone: "boite", nom: "Sauvegarde", sous: "Sauvegarder, restaurer, changer de PC, tout effacer", vue: () => vueSauvegarde() },
  { id: "audit", icone: "journal", nom: "Journal d'audit", sous: "Tout ce que les agents ont fait", vue: () => vueAudit() },
  { id: "rapport", icone: "attention", nom: "Rapport de panne", sous: "De quoi te faire aider, sans tes clés ni tes conversations", vue: () => SOL.vueRapport() },
];
const grandReglages = () => matchMedia("(min-width: 1000px)").matches;
const estMobileReglages = () => matchMedia("(max-width: 799px)").matches;
// Le contenu d'une section s'écrit dans la colonne de droite des réglages si elle est affichée, sinon dans la page.
const zone = () => $("#reglages-corps") || $("#vue");

// Ordre épuré des réglages sur téléphone : sans doublon « Écran en direct » ni entrées purement PC.
const GROUPES_REGLAGES_MOBILE = [
  ["Essentiel", [
    ["profil", "Toi, préférences, notifications, urgence, licence"],
    ["nouveautes", null],
    ["intelligence", "Fournisseur d'IA, clés API, dépenses"],
    ["memoire", null],
    ["appareils", "Appareils autorisés et accès"],
  ]],
  ["Équipe et accès", [
    ["rappels", null],
    ["connexions", null],
    ["capacites", "Ce que chaque agent peut faire"],
    ["permissions", "Accès des agents et comptes"],
    ["regles", null],
    ["routines", null],
  ]],
  ["Suivi et infos", [
    ["competences", "Tâches apprises depuis le PC"],
    ["activite", null],
    ["audit", null],
    ["rapport", null],
    ["sauvegarde", "Sauvegarder tes données"],
  ]],
];

function navReglages(actif) {
  return SECTIONS.map((x) => x.groupe ? `<div class="groupe">${esc(nomGroupeSec(x.groupe))}</div>`
    : `<a href="${x.lien || `#/plus/${x.id}`}" class="${x.id === actif ? "actif" : ""}"><span class="ico-section">${ico(x.icone, 15)}</span>${esc(nomSection(x))}${x.id === "nouveautes" ? NOUV.pastille() : ""}</a>`).join("")
    + `<div class="groupe">${esc(t("app.sec.grp_outils", "Outils"))}</div><a href="#/direct"><span class="ico-section">${ico("ecran", 15)}</span>${esc(t("app.sec.ecran_direct", "Écran en direct"))}</a>`;
}

async function vueReglages(section, arg, rendu) {
  section = section || "";
  if (!grandReglages() && !section) {
    titre(t("nav.profil_reglages", "Profil et réglages"));
    const ligne = (href, icone, nom, sous) => `<a class="ligne-section" href="${href}"><span class="ico-section">${ico(icone, 15)}</span>
      <span class="grandit"><b>${esc(nom)}</b><small>${esc(sous)}</small></span>${href === "#/plus/nouveautes" ? NOUV.pastille() : ""}<span class="fl">›</span></a>`;
    let groupes;
    if (estMobileReglages()) {
      groupes = GROUPES_REGLAGES_MOBILE.map(([g, items]) => [g, items.map(([id, sousMobile]) => {
        const x = SECTIONS.find((s) => s.id === id);
        return x ? ligne(x.lien || `#/plus/${x.id}`, x.icone, nomSection(x), langueActuelle() === "fr" ? (sousMobile || x.sous) : sousSection(x)) : "";
      }).filter(Boolean)]);
    } else {
      groupes = [[null, []]];
      for (const x of SECTIONS) {
        if (x.groupe) groupes.push([nomGroupeSec(x.groupe), []]); else groupes[groupes.length - 1][1].push(ligne(x.lien || `#/plus/${x.id}`, x.icone, nomSection(x), sousSection(x)));
      }
      groupes.push([t("app.sec.grp_outils", "Outils"), [ligne("#/direct", "ecran", t("app.sec.ecran_direct", "Écran en direct"), t("app.sec.ecran_direct_sous", "Voir l'écran du PC ou suivre un agent dans Chrome"))]]);
    }
    $("#vue").innerHTML = `<div class="page">${await htmlHeroProfil()}<div class="reglages-liste">${groupes.map(([g, l]) =>
      `${g ? `<h2>${esc(nomGroupeSec(g))}</h2>` : ""}<div class="groupe-reglages verre">${l.join("")}</div>`).join("")}</div></div>`;
    return;
  }
  const s = SECTIONS.find((x) => x.id === (section || "profil")) || SECTIONS[0];
  if (grandReglages()) {
    $("#vue").innerHTML = `<div class="reglages"><nav class="reglages-nav">${navReglages(s.id)}</nav><div class="reglages-corps" id="reglages-corps"></div></div>`;
  }
  titre(s.id === "profil" ? t("nav.profil_reglages", "Profil et réglages") : nomSection(s));
  if (rendu) await rendu();
  else if (s.vue) await s.vue(arg);
  else await SECTIONS_PROPRES[s.id]();
  // Les pages reprises dans les réglages (routines, appareils…) reçoivent le même en-tête que les autres sections.
  if (s.vue && !rendu && grandReglages() && $("#reglages-corps")) $("#reglages-corps").insertAdjacentHTML("afterbegin", enteteSection(s));
  if (s.vue && !rendu) titre(nomSection(s));
}

function enteteSection(s, extra = "") {
  return `<div class="section-tete"><span class="ico-section grand">${ico(s.icone, 24)}</span><div class="grandit"><h1>${esc(nomSection(s))}</h1>
    <p>${esc(sousSection(s))}</p></div>${extra}</div>`;
}
const nomSection = (x) => t("app.sec." + (x.id.startsWith("telephone") ? "telephone" : x.id), x.nom);
const sousSection = (x) => t("app.sec." + (x.id.startsWith("telephone") ? "telephone" : x.id) + "_sous", x.sous);
const nomGroupeSec = (g) => t({ "Automatisation": "app.sec.grp_auto", "Sécurité": "app.sec.grp_secu", "Outils": "app.sec.grp_outils", "Essentiel": "app.sec.mob.essentiel", "Équipe et accès": "app.sec.mob.equipe", "Suivi et infos": "app.sec.mob.suivi" }[g] || g, g);
const section = (id) => SECTIONS.find((x) => x.id === id);
const interrupteur = (oui, action, extra = "") => `<button class="interrupteur${oui ? " oui" : ""}" data-action="${action}" ${extra} role="switch" aria-checked="${oui}"></button>`;

async function htmlHeroProfil() {
  E.moi = await api("/api/moi");
  const nb = Object.keys(E.agents).length;
  const ia = iaLocale();
  const iaNom = (!ia.nom || ia.nom === "Modèle local") ? t("nav.modele_local", "Modèle local") : ia.nom;
  const iaTexte = ia.code === "pret" ? t("etat_ia.pret_texte", "{nom} prêt", { nom: iaNom }) : (ia.texte || iaNom);
  const q = E.inst.arret_global ? t("sm.tout_arrete", "Tout est arrêté") : iaTexte;
  return `<div class="hero-profil verre">${avatarMoi(68)}<div class="grandit"><h1>${esc(E.moi.utilisateur.nom || t("nav.toi", "Toi"))}</h1>
      <p>${esc(t("app.profil.sur_appareil", "Sur cet appareil :"))} <b>${esc(E.moi.appareil.nom)}</b></p>
      <div class="puces"><span class="puce">${esc(nb > 1 ? t("camp.agent_plus", "{n} agents", { n: nb }) : t("camp.agent_un", "{n} agent", { n: nb }))}</span><span class="puce">${esc(q)}</span>
        ${E.moi.cle ? `<span class="puce">${ico("cadenas", 13)} ${esc(t("app.profil.empreinte", "empreinte"))}</span>` : ""}${E.moi.push ? `<span class="puce">${ico("cloche", 13)} ${esc(t("app.profil.notifications", "notifications"))}</span>` : ""}</div></div></div>`;
}

// L'application de bureau, sur son propre PC. Vide dans un navigateur ou sur le téléphone.
function htmlApplication(a) {
  if (!a.version) return "";
  const partir = {
    windows: t("app.profil.desinstaller_win", "Dans les Paramètres de Windows › Applications › {{PRODUIT}}. Tes données sont gardées, sauf si tu demandes de les effacer."),
    deb: t("app.profil.desinstaller_deb", "Dans la logithèque de ton PC. Tes données sont gardées. Pour les effacer aussi, fais-le d'abord ici : Sauvegarde › Tout effacer."),
    appimage: t("app.profil.desinstaller_appimage", "Retire {{PRODUIT}} de ce PC. Tes données sont gardées, sauf si tu choisis de les effacer."),
  }[a.genre] || "";
  return `<h2>${esc(t("app.profil.application", "Application"))}</h2><div class="groupe-reglages verre">
    <div class="rangee"><div class="grandit"><b>${esc(t("app.profil.ouvrir_pc", "Ouvrir avec le PC"))}</b><small>${esc(t("app.profil.ouvrir_pc_aide", "{{PRODUIT}} s'ouvre sans fenêtre, avec son icône près de l'horloge : les routines et le téléphone marchent dès l'allumage."))}</small></div>
      ${interrupteur(a.demarrage, "app-demarrage", `data-actif="${a.demarrage ? "" : "1"}"`)}</div>
    ${a.raccourci === null || a.raccourci === undefined ? "" : `<div class="rangee"><div class="grandit"><b>${esc(t("app.profil.raccourci", "Icône sur le bureau"))}</b><small>${esc(t("app.profil.raccourci_aide", "Un double-clic ouvre {{PRODUIT}}. Il reste aussi dans la recherche de ton PC."))}</small></div>
      ${interrupteur(a.raccourci, "app-raccourci", `data-actif="${a.raccourci ? "" : "1"}"`)}</div>`}
    <div class="rangee"><div class="grandit"><b>${esc(t("app.profil.quitter", "Quitter"))}</b><small>${esc(t("app.profil.quitter_aide", "Fermer la fenêtre laisse tes agents travailler. Quitter arrête tout, jusqu'à la prochaine ouverture."))}</small></div>
      <button class="bouton petit" data-action="app-quitter">${esc(t("app.profil.quitter", "Quitter"))}</button></div>
    ${MAJ.html()}
    <div class="rangee"><div class="grandit"><b>${esc(t("app.profil.desinstaller", "Désinstaller"))}</b><small>${esc(partir)}</small></div>
      ${a.genre === "appimage" ? `<button class="bouton petit" data-action="app-desinstaller">${esc(t("app.profil.desinstaller", "Désinstaller"))}</button>` : ""}</div>
    <div class="rangee"><div class="grandit"><b>${esc(t("app.profil.version", "Version {v}", { v: a.version }))}</b><small>${esc(t("app.profil.tes_donnees", "Tes données : {chemin}", { chemin: a.donnees }))}</small></div></div></div>`;
}

// Montré à tous, même par le réseau : l'AGPL demande que chacun puisse obtenir le code de la version dont il se sert.
// L'adresse se règle dans guilde/produit.py.
function htmlLicence(adresse) {
  const lien = /^https:\/\//.test(adresse || "");
  return `<h2>${esc(t("app.profil.code_licence", "Code source et licence"))}</h2><div class="groupe-reglages verre">
    <div class="rangee"><div class="grandit"><b>${esc(t("app.profil.code_source", "Code source"))}</b><small>${esc(lien ? t("app.profil.code_source_ligne", "Le code de cette version de {{PRODUIT}}, à lire, modifier et partager.")
      : t("app.profil.code_source_hors_ligne", "Pas encore en ligne. En attendant, demande-le à la personne qui t'a donné {{PRODUIT}} ou qui le fait tourner : tu y as droit."))}</small></div>
      ${lien ? `<a class="bouton petit" href="${esc(adresse)}" target="_blank" rel="noopener">${esc(t("app.profil.ouvrir", "Ouvrir"))}</a>` : ""}</div>
    <div class="rangee"><div class="grandit"><b>${esc(t("app.profil.licence_agpl", "Licence AGPL 3.0"))}</b><small>${esc(t("app.profil.licence_agpl_aide", "{{PRODUIT}} est un logiciel libre, fourni sans garantie. © 2026 les auteurs de {{PRODUIT}}."))}</small></div>
      <a class="bouton petit" href="https://www.gnu.org/licenses/agpl-3.0.html" target="_blank" rel="noopener">${esc(t("app.profil.lire", "Lire"))}</a></div></div>`;
}

const SECTIONS_PROPRES = {
  async profil() {
    const hero = await htmlHeroProfil();
    const application = await api("/api/application").catch(() => ({}));
    const securise = Boolean(window.isSecureContext);
    const perm = "Notification" in window ? Notification.permission : "absent";
    const notifOui = securise && E.moi.push && perm === "granted";
    const animOui = !document.body.classList.contains("moins-animations");
    const relief = M3D ? M3D.preference3D() : false;
    const u = E.moi.utilisateur;
    await MAJ.charger();
    const blocApp = htmlApplication(application);
    zone().innerHTML = `<div class="page">${grandReglages() ? hero : ""}
      <h2>${esc(t("nav.toi", "Toi"))}</h2><div class="groupe-reglages verre"><div class="rangee"><div class="grandit"><b>${esc(u.nom || t("app.profil.nom_a_choisir", "Nom à choisir"))}</b>
        <small>${esc(t("app.profil.agents_disent", "Les agents te disent « {adresse} »", { adresse: t("adresse." + u.adresse, u.adresse) }))}${u.pronoms ? esc(t("app.profil.pronoms", " · pronoms : {pronoms}", { pronoms: u.pronoms })) : esc(t("app.profil.pronoms_non", " · pronoms non précisés"))}</small></div>
        <button class="bouton petit" data-action="moi-modifier">${esc(t("app.profil.modifier", "Modifier"))}</button></div></div>
      <h2>${esc(t("app.profil.cet_appareil", "Cet appareil"))}</h2>
      ${securise ? "" : `<div class="bandeau-http verre" role="status">${ico("cadenas", 16)}<span>${t("app.profil.http_bandeau", "<b>Connexion locale HTTP</b> — le micro, l'empreinte et les notifications nécessitent HTTPS.")}</span></div>`}
      <div class="groupe-reglages verre${securise ? "" : " groupe-sans-https"}">
        <div class="rangee"><div class="grandit"><b>${esc(t("app.profil.notifs_titre", "Notifications"))}</b><small>${!securise
          ? esc(t("app.profil.notifs_http", "Indisponibles en HTTP local : passe en HTTPS pour activer les alertes."))
          : perm === "denied"
            ? `<span class="rouge">${esc(t("app.profil.notifs_refusees", "Refusées par le navigateur : autorise-les dans les réglages du site."))}</span>`
            : esc(t("app.profil.notifs_aide", "Un agent t'écrit, une carte t'attend : prévenu même application fermée."))}</small></div>
          ${notifOui ? `<button class="bouton petit" data-action="push-essai">${esc(t("app.profil.essai", "Essai"))}</button>` : ""}
          ${!securise ? `<button class="interrupteur" disabled aria-disabled="true" role="switch" aria-checked="false" title="${esc(t("app.profil.necessite_https", "Nécessite HTTPS"))}"></button>`
            : perm === "denied" ? "" : interrupteur(notifOui, notifOui ? "push-couper" : "notifications")}</div>
        <div class="rangee"><div class="grandit"><b>${esc(t("app.profil.empreinte_titre", "Déverrouillage par empreinte"))}</b><small>${!securise
          ? esc(t("app.profil.empreinte_http", "Indisponible en HTTP local : nécessite une connexion HTTPS."))
          : E.moi.cle
            ? esc(t("app.profil.empreinte_active", "{{PRODUIT}} se verrouille au bout de 12 heures ; ton doigt le rouvre. Payer redemande toujours l'empreinte."))
            : esc(t("app.profil.empreinte_aide", "Personne d'autre ne peut ouvrir {{PRODUIT}} sur cet appareil, même s'il est déverrouillé."))}</small></div>
          ${securise && E.moi.cle ? `<button class="bouton petit" data-action="verrouiller">${esc(t("app.profil.verrouiller", "Verrouiller"))}</button>` : ""}
          ${!securise ? `<button class="interrupteur" disabled aria-disabled="true" role="switch" aria-checked="false" title="${esc(t("app.profil.necessite_https", "Nécessite HTTPS"))}"></button>`
            : interrupteur(!!E.moi.cle, E.moi.cle ? "cle-retirer" : "cle-creer")}</div></div>
      <h2>${esc(t("app.profil.preferences", "Préférences"))}</h2><div class="groupe-reglages verre">
        <div class="rangee"><div class="grandit"><b>${esc(t("langue.titre", "Langue de l'interface"))}</b><small>${esc(t("langue.description", "Choisis la langue affichée dans Flamou."))}</small></div>
          <div class="segment" role="group" aria-label="${esc(t("langue.titre", "Langue de l'interface"))}">${LANGUES_SUPPORTEES.map((code) => `<button type="button" class="${langueActuelle() === code ? "actif" : ""}" data-action="changer-langue" data-lang="${code}" aria-pressed="${langueActuelle() === code}">${esc(NOMS_LANGUES[code] || code)}</button>`).join("")}</div></div>
        <div class="rangee"><div class="grandit"><b>${esc(t("app.profil.voix_titre", "Lire les réponses à voix haute"))}</b><small>${esc(t("app.profil.voix_aide", "Chaque nouvelle réponse d'un agent est lue à voix haute sur cet appareil."))}</small></div>
          ${interrupteur(VOIX.auto, "lecture-auto")}</div>
        <div class="rangee"><div class="grandit"><b>${esc(t("app.profil.anim_titre", "Animations des avatars"))}</b><small>${esc(t("app.profil.anim_aide", "Les agents bougent selon ce qu'ils font : réfléchit, écrit, navigue, attend…"))}</small></div>
          ${interrupteur(animOui, "animations")}</div>
        <div class="rangee"><div class="grandit"><b>${esc(t("app.profil.presence_titre", "Agents sur l'écran du PC"))}</b><small>${esc(t("app.profil.presence_aide", "Quand Flamou est réduit ou derrière une autre fenêtre, ils travaillent en bas de ton écran. Clique sur l'un d'eux pour revenir à sa conversation. Il faut l'application de bureau."))}</small></div>
          <div class="segment" role="group" aria-label="${esc(t("app.profil.presence_titre", "Agents sur l'écran du PC"))}">${[["jamais", "Jamais"], ["travail", "Au travail"], ["toujours", "Toujours"]].map(([k, nom]) => `<button type="button" class="${E.inst.presence_bureau === k ? "actif" : ""}" data-action="presence-bureau" data-quand="${k}" aria-pressed="${E.inst.presence_bureau === k}">${esc(t("app.profil.presence_" + k, nom))}</button>`).join("")}</div></div>
        ${BARRE.html()}
        ${MONTRE.html()}
        ${SONS === MUET ? "" : `<div class="rangee repliable rangee-sons"><div class="grandit"><b>${esc(t("app.profil.sons_titre", "Sons du campement"))}</b><small>${esc(t("app.profil.sons_aide", "Le feu, une carte à valider, un message, les agents qui se parlent. Sans animations, le feu se tait."))}</small></div>
          <div class="controles-sons"><input type="range" class="curseur-sons" min="0" max="100" step="5" value="${Math.round(SONS.volume() * 100)}" data-sons-volume aria-label="${esc(t("app.profil.sons_volume_aria", "Volume des sons"))}"${SONS.coupe() ? " disabled" : ""}>
          ${interrupteur(!SONS.coupe(), "sons")}</div></div>`}
        ${M3D ? `<div class="rangee"><div class="grandit"><b>${esc(t("app.profil.3d_titre", "Avatars en relief (3D)"))}</b><small>${esc(t("app.profil.3d_aide", "Les agents en volume, si l'appareil sait les dessiner ; sinon ils restent à plat."))}</small></div>
          ${interrupteur(relief, "avatars-3d")}</div>` : ""}</div>
      ${blocApp ? `<div class="pc-seulement-reglages">${blocApp}</div>` : ""}
      <h2>${esc(t("app.profil.urgence", "Arrêt d'urgence"))}</h2><div class="groupe-reglages verre">
        <div class="rangee"><div class="grandit"><b>${esc(E.inst.arret_global ? t("app.profil.agents_arretes", "Les agents sont arrêtés") : t("nav.tout_arreter_titre", "Arrêter tous les agents"))}</b>
          <small>${esc(t("app.profil.urgence_aide", "Tout s'arrête tout de suite ; le travail reste en file et reprend quand tu le décides. Aussi en haut à droite, partout."))}</small></div>
          <button class="bouton ${E.inst.arret_global ? "" : "danger"}" data-action="arret-global">${esc(E.inst.arret_global ? t("app.routines.reprendre", "Reprendre") : t("nav.tout_arreter", "Tout arrêter"))}</button></div></div>
      ${htmlLicence(E.moi.code_source)}</div>`;
    BARRE.monter(); MONTRE.monter();
  },

  async intelligence() {
    // L'en-tête et l'état connu tout de suite ; le reste arrive, et seulement si l'on est encore sur cette page.
    zone().innerHTML = `<div class="page">${grandReglages() ? enteteSection(section("intelligence")) : ""}<div id="section-intelligence"></div></div>`;
    dessinerPageIA();
    await relirePageIA();
  },

  async memoire() {
    await chargerAgents();
    zone().innerHTML = `<div class="page">${grandReglages() ? enteteSection(section("memoire")) : ""}
      <h2>${t("app.memoire.importer_titre", "Importer ta mémoire")}</h2>
      <label class="zone-depot verre" id="zone-depot"><input type="file" id="fichier-import" accept=".zip,.json,.js,.txt,.md">
        <span class="ico-depot">${ico("importer", 30)}</span><b id="nom-import">${matchMedia("(pointer: coarse)").matches ? t("app.memoire.depot_tel", "Touche ici pour choisir un fichier") : t("app.x.glisse_un_fichier_ici_ou", "Glisse un fichier ici, ou clique pour le choisir")}</b>
        <small>${t("app.x.export_chatgpt_claude_ou_grok", "Export ChatGPT, Claude ou Grok (.zip ou .json), ou un simple texte (« liste tout ce que tu sais de moi »). Chaque fait te sera proposé avant d'entrer en mémoire.")}</small></label>
      <div class="actions"><button class="bouton principal" data-action="import-envoyer">${t("app.memoire.importer_btn", "Importer")}</button><span class="doux" id="resultat-import"></span></div>
      <h2>${t("app.memoire.ce_que_savent", "Ce que savent les agents")}</h2><div class="tuiles-agents">${Object.values(E.agents).map((a) => `<a class="tuile-agent verre" href="#/memoire/${a.id}">
        ${avatar(a, etatDe(a.id), 48)}<span class="nom">${esc(a.nom)}</span></a>`).join("")}</div></div>`;
    const z = $("#zone-depot"), f = $("#fichier-import");
    f.addEventListener("change", () => { $("#nom-import").textContent = f.files[0]?.name || t("app.x.glisse_un_fichier_ici_ou", "Glisse un fichier ici, ou clique pour le choisir"); });
    z.addEventListener("dragover", (e) => { e.preventDefault(); z.classList.add("survol"); });
    z.addEventListener("dragleave", () => z.classList.remove("survol"));
    z.addEventListener("drop", (e) => {
      e.preventDefault(); z.classList.remove("survol");
      if (e.dataTransfer.files.length) { f.files = e.dataTransfer.files; f.dispatchEvent(new Event("change")); }
    });
  },
};


// --- la page Intelligence : l'IA en service, ce PC, les autres façons d'avoir une IA, le budget --------------

async function relirePageIA() {
  await CHEMIN.relireIA();
  const ici = $("#section-intelligence");
  if (!ici) return;
  const [d, m, conseil] = await Promise.all([api("/api/ia"), api("/api/ia/machine").catch(() => null), api("/api/ia/conseil").catch(() => null)]);
  CI.d = d; CI.machine = m; CI.conseil = conseil;
  if (document.contains(ici)) dessinerPageIA();
  clearTimeout(CI.minuteurPage);
  if (document.contains(ici) && (d.bascule || d.telechargements.some((t) => t.etat === "en cours") || d.abonnement?.verifie === false)) {
    CI.minuteurPage = setTimeout(() => relirePageIA().catch(() => {}), 2000);
  }
}

function dessinerPageIA() {
  const ici = $("#section-intelligence");
  if (!ici || ici.contains(document.activeElement) && /INPUT|SELECT/.test(document.activeElement.tagName)) return;      // pas pendant qu'on y écrit
  for (const x of ["conseils", "autres-modeles"]) CI[x] = ici.querySelector("." + x)?.open;          // ce qui est déplié le reste
  const e = E.inst.arret_global ? { code: "", texte: t("app.x.tout_est_arrete", "Tout est arrêté"), aide: "", boutons: [] } : iaLocale(), m = E.inst.mode, d = CI.d;
  const details = m?.n_ctx && ["pret", "dort"].includes(e.code) ? `${t("app.x.tokens_de_memoire_de_travail", "{a} tokens de mémoire de travail · {b}", { a: m.n_ctx.toLocaleString(langueLocale()), b: m.vision ? t("app.x.voit_les_images_2", "voit les images") : t("app.x.ne_voit_pas_les_images", "ne voit pas les images") })}` : e.aide;
  const modes = !E.inst.modes ? "" : `<div class="rangee"><div class="grandit"><b>${t("app.x.mode", "Mode")}</b><small>${m?.bascule ? t("app.x.changement_en_cours_les_agents", "Changement en cours… les agents attendent puis reprennent.")
      : `${t("app.x.pour_tous_les_agents_changer", "Pour tous les agents. Changer coupe {a} environ 7 s et vide sa mémoire de travail.", { a: esc(nomLocal()) })}`}</small></div>
    ${m && m.mode !== "inconnu" && !m.bascule ? `<div class="segment">${[["normal", t("app.x.normal", "Normal")], ["grand", t("app.x.grand_contexte", "Grand contexte")]].map(([k, n]) =>
      `<button class="${m.mode === k ? "actif" : ""}" ${m.mode === k ? "" : `data-action="mode-local" data-mode="${k}"`}>${n}</button>`).join("")}</div>` : ""}</div>`;
  // Profil « petit modèle » : consignes courtes et outils du métier, pour un modèle de 14 milliards de paramètres ou moins.
  const pm = d?.petit_modele, petit = !pm ? "" : `<div class="rangee rangee-petit-modele"><div class="grandit"><b>${t("app.ia.petit_titre", "Profil petit modèle")}</b><small>${t("app.ia.petit_aide", "Consignes plus courtes et, pour chaque agent, les seuls outils de son métier. Auto : dès que le modèle a 14 milliards de paramètres ou moins, ou une petite mémoire de travail.")}
      <span class="etat-petit-modele${pm.actif ? " ok" : ""}">${pm.actif ? t("app.ia.petit_actif", "En service en ce moment.") : t("app.ia.petit_inactif", "Pas en service en ce moment.")}</span></small></div>
    <div class="segment" role="group" aria-label="${esc(t("app.ia.petit_titre", "Profil petit modèle"))}">${[["auto", t("app.ia.petit_auto", "Auto")], ["oui", t("app.ia.petit_oui", "Oui")], ["non", t("app.ia.petit_non", "Non")]].map(([k, n]) =>
      `<button type="button" class="${pm.choix === k ? "actif" : ""}" data-action="petit-modele" data-choix="${k}" aria-pressed="${pm.choix === k}">${n}</button>`).join("")}</div></div>`;
  const corpsIA = !d ? `<p class="vide">${t("commun.chargement", "Chargement…")}</p>`
    : estMobileReglages()
      ? htmlCleAPIMobile(d) + htmlDefautIA(d) + SOL.htmlSecours(d.secours) + htmlBudgetIA(d) + htmlAbonnement(d.abonnement)
        + `<details class="reglages-pc-avance verre"><summary><b>${t("app.x.modeles_locaux_sur_le_pc", "Modèles locaux sur le PC")}</b><small>${t("app.x.carte_graphique_telechargements_ollama_et", "Carte graphique, téléchargements, Ollama et LM Studio (à gérer plutôt depuis le PC)")}</small></summary><div class="reglages-pc-avance-corps">${htmlCePC(d, CI.machine)}${htmlSourceLocale(d)}</div></details>`
      : htmlCePC(d, CI.machine) + htmlAutresIA(d) + htmlDefautIA(d) + SOL.htmlSecours(d.secours) + htmlBudgetIA(d) + htmlAbonnement(d.abonnement);
  ici.innerHTML = `<h2>${t("app.panneau.en_ce_moment", "En ce moment")}</h2><div class="groupe-reglages verre">
      <div class="rangee repliable"><span class="pastille ${pastilleIA()}"></span><div class="grandit"><b>${esc(e.texte)}</b><small>${esc(details)}</small>
        ${e.avance !== null && e.avance !== undefined ? `<div class="jauge"><b style="width:${e.avance}%"></b></div>` : ""}</div>${boutonsIA({ boutons: e.boutons.filter((b) => !["ouvrir-ia", "secours-accord"].includes(b.action)) })}</div>${modes}${petit}</div>
    ${corpsIA}`;
}

function htmlCePC(d, m) {
  const carte = m?.carte, reste = d.telechargements.filter((t) => t.etat !== "fini" && t.etat !== "annulé"), n = d.locaux.filter((x) => x.complet).length;
  const ligne = (icone, nom, texte) => `<div class="mesure"><span class="ci-ico">${ico(icone, 17)}</span><span><b>${esc(nom)}</b><small>${esc(texte)}</small></span></div>`;
  return `<h2>${t("app.x.sur_ton_pc_privee_gratuite", "Sur ton PC · privée, gratuite")}</h2><div class="groupe-reglages verre">
      ${m ? `<div class="mesures">${ligne("ecran", t("app.x.carte_graphique", "Carte graphique"), carte ? `${carte.nom} · ${enGo2(carte.memoire)}` : t("app.x.aucune_qui_aide_une_ia", "Aucune qui aide une IA"))}
        ${ligne("puce", t("app.x.memoire_du_pc", "Mémoire du PC"), unites(`${memoireVendue(m.memoire)} Go`))}${ligne("boite", t("app.x.place_sur_le_disque", "Place sur le disque"), t("app.x.libres", "{a} libres", { a: enGo2(m.disque_libre) }))}</div>` : ""}
      ${reste.map(ligneTelechargement).join("")}
      ${CI.conseil ? htmlConseil(d, CI.conseil) : ""}
      <div class="rangee repliable"><div class="grandit"><b>${n ? `${t("app.x.modele_sur_ce_pc", "{a} modèle{b} sur ce PC", { a: n, b: n > 1 ? "s" : "" })}` : t("app.x.aucun_modele_pour_instant", "Aucun modèle pour l'instant")}</b>
        <small>${n ? t("app.x.en_changer_en_ajouter_un", "En changer, en ajouter un ou en supprimer.") : t("app.x.un_modele_conseille_ci_dessus", "Un modèle conseillé ci-dessus, un autre de Hugging Face, ou un fichier à toi. Il reste sur ton PC et marche sans internet.")}</small></div>
        <button class="bouton" data-action="ia-fenetre" data-etape="local">${n ? t("app.x.gerer_les_modeles", "Gérer les modèles") : t("app.x.autre_modele", "Autre modèle")}</button></div></div>
    <p class="note">${t("app.x.analyse_se_fait_sur_ce", "L'analyse se fait sur ce PC et n'est envoyée nulle part.")}</p>`;
}
const typeSouvenir = (x) => t("app.memoire.type." + x, x);
const enGo2 = (o) => unites(`${Math.round(o / 2 ** 30)} Go`);
// La mémoire vendue avec le PC : le système en garde un peu pour lui (30 Go annoncés pour 32).
const memoireVendue = (o) => [4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 256].find((n) => o / 2 ** 30 <= n && o / 2 ** 30 > n * .92) ?? Math.round(o / 2 ** 30);

// Les modèles conseillés à ce PC : grands ouverts tant qu'aucune IA n'est là, repliés ensuite.
function carteConseil(x, d) {
  const cle = x.id === "cle", local = d.locaux.find((m) => m.id === x.dossier), niveau = x.avis?.niveau;
  const bouton = cle ? `<button class="bouton petit${x.conseille ? " principal" : ""}" data-action="ia-fenetre" data-etape="externe">${t("app.x.ajouter_une_cle", "Ajouter une clé")}</button>`
    : x.etat === "arrive" ? `<span class="etiquette">${t("app.x.telechargement", "Téléchargement…")}</span>`
    : local?.actif ? `<span class="etiquette ok">${t("app.x.en_service", "En service")}</span>`
    : local ? `<button class="bouton petit" data-action="ci-local" data-id="${esc(local.id)}" data-nom="${esc(local.nom)}">${t("sm.utiliser", "Utiliser")}</button>`
    : niveau === "non" ? "" : `<button class="bouton petit${x.conseille ? " principal" : ""}" data-action="ia-conseil" data-id="${x.id}" data-nom="${esc(x.nom)}">${t("app.x.installer_2", "Installer")}</button>`;
  return `<div class="conseil${x.conseille ? " conseille" : ""}"><div class="grandit"><small class="place">${esc(x.place)}${x.conseille && x.place !== "Conseillé" ? `${t("app.x.conseille", "{a}conseillé", { a: x.place ? " · " : "" })}` : ""}</small>
      <b>${esc(x.nom)}</b><small>${esc(x.pour)}</small>
      ${cle ? "" : `<small class="doux">${t("app.x.telecharger_de_memoire", "{a} à télécharger · {b} de mémoire ·", { a: esc(x.taille), b: esc(x.memoire) })} <a href="${esc(x.page)}" target="_blank" rel="noopener noreferrer">${esc(x.complet)}</a> ${t("app.x.licence", "· licence {a}", { a: esc(x.licence) })}</small>`}
      ${x.avis && x.etat === "absent" && niveau !== "ok" ? `<small class="avis-pc ${niveau}">${esc(x.avis.texte)}</small>` : ""}</div>${bouton}</div>`;
}

function htmlConseil(d, c) {
  const rien = !d.source && !d.locaux.length && !d.telechargements.some((t) => t.etat === "en cours") && d.etat.code !== "cle";
  const carte = (x) => carteConseil(x, d);
  return `<details class="conseils" ${CI.conseils ?? rien ? "open" : ""}><summary><b>${t("app.x.conseille_pour_ce_pc", "Conseillé pour ce PC")}</b><small>${esc(c.phrase)}</small></summary>
    <div class="choix-conseil">${c.choix.map(carte).join("")}</div>
    ${c.autres.length ? `<details class="autres-modeles" ${CI["autres-modeles"] ? "open" : ""}><summary><small>${t("app.x.les_autres_modeles_verifies", "Les autres modèles vérifiés")}</small></summary><div class="choix-conseil">${c.autres.map(carte).join("")}</div></details>` : ""}</details>`;
}

function htmlSourceLocale(d) {
  return `<h2>${t("app.x.ollama_ou_serveur_local", "Ollama ou serveur local")}</h2><div class="groupe-reglages verre">
      <div class="rangee repliable"><span class="ico-section">${ico("maison", 15)}</span><div class="grandit"><b>${t("app.x.ollama_lm_studio_ou_une", "Ollama, LM Studio ou une autre adresse")}</b>
        <small>${d.source ? `${t("app.x.en_service_2", "En service : {a}. {b}", { a: esc(nomLocal()), b: esc(nomSource(d.source)) })}` : t("app.x.si_tu_as_deja_une", "Si tu as déjà une IA installée sur le PC, {{PRODUIT}} peut s'en servir.")}</small></div>
        ${d.source ? `<button class="bouton petit" data-action="ia-source-quitter">${t("app.x.ne_plus_utiliser", "Ne plus utiliser")}</button>` : ""}<button class="bouton petit" data-action="ia-fenetre" data-etape="source">${d.source ? t("app.panneau.changer", "Changer") : t("nav.chercher", "Chercher")}</button></div></div>`;
}

function htmlCleAPIMobile(d) {
  const cles = d.externes.filter((x) => x.pret);
  return `<h2>${t("app.x.fournisseur_et_cle_api", "Fournisseur et clé d'API")}</h2><div class="groupe-reglages verre">
      <div class="rangee repliable"><span class="ico-section">${ico("cle", 15)}</span><div class="grandit"><b>${t("app.x.une_cle_api", "Une clé d'API")}</b>
        <small>${cles.length ? `${t("app.x.pret", "{a} : prêt.", { a: cles.map((x) => esc(x.nom)).join(", ") })}` : t("app.x.claude_chatgpt_gemini_grok_ou", "Claude, ChatGPT, Gemini, Grok ou Mistral. Payant à l'usage, sans rien télécharger.")}</small></div>
        <button class="bouton petit" data-action="ia-fenetre" data-etape="externe">${cles.length ? t("app.x.gerer_les_cles", "Gérer les clés") : t("app.x.ajouter_une_cle", "Ajouter une clé")}</button></div></div>`;
}

function htmlAutresIA(d) {
  const cles = d.externes.filter((x) => x.pret);
  return `<h2>${t("app.x.autres_facons_avoir_une_ia", "Autres façons d'avoir une IA")}</h2><div class="groupe-reglages verre">
      <div class="rangee repliable"><span class="ico-section">${ico("maison", 15)}</span><div class="grandit"><b>${t("app.x.ollama_lm_studio_ou_une", "Ollama, LM Studio ou une autre adresse")}</b>
        <small>${d.source ? `${t("app.x.en_service_2", "En service : {a}. {b}", { a: esc(nomLocal()), b: esc(nomSource(d.source)) })}` : t("app.x.si_tu_as_deja_une_2", "Si tu as déjà une IA installée, {{PRODUIT}} peut s'en servir.")}</small></div>
        ${d.source ? `<button class="bouton petit" data-action="ia-source-quitter">${t("app.x.ne_plus_utiliser", "Ne plus utiliser")}</button>` : ""}<button class="bouton petit" data-action="ia-fenetre" data-etape="source">${d.source ? t("app.panneau.changer", "Changer") : t("nav.chercher", "Chercher")}</button></div>
      <div class="rangee repliable"><span class="ico-section">${ico("cle", 15)}</span><div class="grandit"><b>${t("app.x.une_cle_api", "Une clé d'API")}</b>
        <small>${cles.length ? `${t("app.x.pret", "{a} : prêt.", { a: cles.map((x) => esc(x.nom)).join(", ") })}` : t("app.x.claude_chatgpt_gemini_grok_ou_2", "Claude, ChatGPT, Gemini, Grok ou Mistral. Rien à télécharger : bien pour un PC modeste. Payant à l'usage, et tes messages partent chez le fournisseur.")}</small></div>
        <button class="bouton petit" data-action="ia-fenetre" data-etape="externe">${cles.length ? t("app.x.gerer_les_cles", "Gérer les clés") : t("app.x.ajouter_une_cle", "Ajouter une clé")}</button></div></div>`;
}

function htmlDefautIA(d) {
  const cles = d.externes.filter((x) => x.pret);
  if (!cles.length) return "";
  const choix = [["", iaLocale().code === "cle" || iaLocale().code === "aucune" ? t("app.x.celle_de_ce_pc", "Celle de ce PC") : nomLocal()], ...cles.map((x) => ["api:" + x.id, x.nom])];
  return `<h2>${t("app.x.qui_repond_habitude", "Qui répond d'habitude")}</h2><div class="groupe-reglages verre"><div class="rangee"><div class="grandit"><b>${t("app.x.conversations_sans_choix", "Conversations sans choix")}</b>
      <small>${t("app.x.dans_une_conversation_le_bouton", "Dans une conversation, le bouton du modèle en haut permet d'en choisir une autre.")}</small></div>
      <div class="segment">${choix.map(([k, n]) => `<button class="${d.defaut === k ? "actif" : ""}" ${d.defaut === k ? "" : `data-action="ia-defaut" data-choix="${k}"`}>${esc(n)}</button>`).join("")}</div></div></div>`;
}

function htmlBudgetIA(d) {
  if (!d.externes.some((x) => x.cle)) return "";
  const x = d.depenses, sansPrix = d.externes.filter((e) => e.pret && !e.prix).map((e) => e.nom);
  const ligne = (nom, fait, max) => `<div class="rangee"><div class="grandit"><b>${nom} : ${dollars(fait)}${max ? ` <span class="doux">${t("app.x.sur_max", "sur {a}", { a: dollars(max) })}</span>` : ""}</b>
      ${max ? `<div class="jauge${fait >= max ? " pleine" : ""}"><b style="width:${Math.min(100, Math.round(100 * fait / max))}%"></b></div>` : ""}</div></div>`;
  return `<h2>${t("app.x.depenses_des_ia_par_cle", "Dépenses des IA par clé d'API")}</h2><div class="groupe-reglages verre">${ligne(t("bib.periode.aujourd_hui", "Aujourd'hui"), x.jour, x.budget_jour)}${ligne(t("bib.periode.mois", "Ce mois-ci"), x.mois, x.budget_mois)}
      <form class="rangee budget" id="ia-budget"><div class="grandit"><b>${t("app.x.ton_budget_en_dollars", "Ton budget, en dollars")}</b><small>${t("app.x.te_previent_80_et_arrete", "{{PRODUIT}} te prévient à 80 %, et s'arrête au bout. 0 : pas de limite.")}</small></div>
        <label>${t("app.x.par_jour", "Par jour")}<input type="number" id="budget-jour" min="0" step="any" value="${x.budget_jour}"></label><label>${t("app.x.par_mois", "Par mois")}<input type="number" id="budget-mois" min="0" step="any" value="${x.budget_mois}"></label>
        <button class="bouton" type="submit">${t("app.moi.enregistrer", "Enregistrer")}</button></form></div>
    <p class="note">${t("app.x.estimation_apres_les_prix_publics", "Estimation, d'après les prix publics du {a} : la facture du fournisseur fait foi. Pour être tranquille, règle aussi une limite chez lui.{b}", { a: esc(x.releve), b: sansPrix.length
      ? ` <span class="attention">${t("app.x.prix_inconnu_pour_le_modele", "Prix inconnu pour le modèle choisi chez {a} : ses réponses ne sont pas comptées ici.", { a: sansPrix.map(esc).join(", ") })}</span>` : "" })}</p>`;
}

// Claude par abonnement : seulement chez qui l'avait déjà (claude.yaml « propose »), absent d'une installation neuve.
function htmlAbonnement(c) {
  if (!c) return "";
  const cx = c.verifie === false && !c.connecte ? t("app.x.verification_de_la_connexion", "Vérification de la connexion…")
    : !c.connecte ? `<span class="rouge">${t("app.x.claude_code_est_pas_connecte_2", "Claude Code n'est pas connecté : sur le PC, lance")} <code>claude-code</code> ${t("app.x.puis", "puis")} <code>/login</code>.</span>`
    : !c.abonnement ? `<span class="rouge">${t("app.x.connecte_par_pas_par_ton", "Connecté par « {a} », pas par ton abonnement : {{PRODUIT}} ne s'en servira pas.", { a: esc(c.methode) })}</span>`
    : t("app.x.connecte_ton_abonnement", "Connecté à ton abonnement.");
  const part = Math.min(100, Math.round(100 * c.du_jour / Math.max(1, c.max_par_jour)));
  return `<h2>${t("app.x.claude_ton_abonnement", "Claude · ton abonnement")}</h2><div class="groupe-reglages verre">
      <div class="rangee"><div class="grandit"><b>${t("app.x.utiliser_claude", "Utiliser Claude")}</b><small>${cx}</small></div>${interrupteur(c.actif, "claude-actif", `data-actif="${c.actif ? "" : "1"}"`)}</div>
      ${c.actif ? `<div class="rangee"><div class="grandit"><b>${t("app.x.conversations_sans_choix", "Conversations sans choix")}</b><small>${t("app.x.auto_ia_locale_repond_claude", "Auto : l'IA locale répond ; Claude prend le relais quand elle est arrêtée ou en erreur.")}</small></div>
        <div class="segment etroit">${["local", "auto"].map((x) => `<button class="${c.par_defaut === x ? "actif" : ""}" data-action="claude-defaut" data-defaut="${x}">${x === "auto" ? "Auto" : esc(nomLocal())}</button>`).join("")}</div></div>
      <div class="rangee"><div class="grandit"><b>${t("bib.periode.aujourd_hui", "Aujourd'hui")}</b><small>${t("app.x.reponse_sur_au_plus_modele", "{a} réponse{b} sur {c} au plus · modèle {d}", { a: c.du_jour, b: c.du_jour > 1 ? "s" : "", c: c.max_par_jour, d: esc(c.modele) })}</small>
        <div class="jauge"><b style="width:${part}%"></b></div></div></div>` : ""}</div>
    <p class="note">${t("app.x.par_abonnement_pas_de_cle", "Par l'abonnement, pas de clé API ni de dépense en plus : {{PRODUIT}} passe par Claude Code. Les messages des conversations où Claude répond partent chez Anthropic ; les garde-fous et les cartes de validation restent ceux de {{PRODUIT}}.")}</p>`;
}

// QR code d'un nouvel appareil : par le Wi-Fi de la maison ou par Tailscale. Sert dans Appareils et au premier lancement.
async function afficherQrAppareil(cadre, nom, reseau) {
  const r = await api("/api/appairages", { methode: "POST", corps: { nom, ...(reseau ? { reseau } : {}) } });
  if (!cadre?.isConnected) return;
  const bouton = (m, texte) => `<button type="button" data-reseau="${m}" class="${r.mode === m ? "actif" : ""}" aria-pressed="${r.mode === m}">${esc(texte)}</button>`;
  const choix = r.mode ? `<div class="segment qr-choix" role="group" aria-label="${esc(t("app.qr.par_ou", "Comment se connecter"))}">${bouton("wifi", t("app.qr.wifi", "Même Wi-Fi"))}${bouton("tailscale", t("app.qr.dehors", "Partout"))}</div>` : "";
  const manque = r.raison === "bloque" ? `<p>${esc(t("app.qr.bloque", "{{PRODUIT}} n'arrive pas à ouvrir cette adresse sur ce PC. Redémarre-le, puis réessaie."))}</p>`
    : r.mode === "tailscale" ? `<p>${t("app.qr.tailscale_absent_html", "Pour ouvrir {{PRODUIT}} hors de chez toi, il faut Tailscale : un réseau privé entre tes appareils, gratuit pour un usage personnel.")}</p>
      <ol><li>${t("app.qr.ts_1_html", "Installe <a href=\"https://tailscale.com/download\" target=\"_blank\" rel=\"noopener\">Tailscale</a> sur ce PC et sur ton téléphone.")}</li><li>${esc(t("app.qr.ts_2", "Connecte les deux au même compte."))}</li><li>${esc(t("app.qr.ts_3", "Reviens ici et touche Vérifier."))}</li></ol>
      <button type="button" class="bouton" data-reseau="tailscale">${esc(t("app.tel.verifier", "Vérifier"))}</button>`
      : `<p>${esc(t("app.qr.wifi_absent", "Ce PC n'est relié à aucun réseau local. Connecte-le à ta box, en Wi-Fi ou par câble, puis réessaie."))}</p><button type="button" class="bouton" data-reseau="wifi">${esc(t("app.direct.reessayer", "Réessayer"))}</button>`;
  cadre.innerHTML = choix + (r.url ? `<div class="pp-tel-qr-cadre">${r.qr}</div>
    <p class="pp-tel-qr-validite">${esc(t("parcours.x.valable_10_minutes_une_seule", "Valable 10 minutes, une seule fois."))}</p>
    <code class="pp-tel-qr-url">${esc(r.url)}</code>
    ${r.mode ? `<p class="qr-aide">${esc(r.mode === "wifi" ? (/Windows/.test(navigator.userAgent) ? t("app.qr.aide_wifi_windows", "Le téléphone doit être sur le même Wi-Fi que ce PC. Si Windows demande d'autoriser « Python », accepte : c'est {{PRODUIT}}. Refusé avant ? Ouvre « Autoriser une application via le Pare-feu Windows », clique sur « Modifier les paramètres », puis coche les trois cases de python.exe : devant son nom, Privé et Public.") : "") || t("app.qr.aide_wifi", "Le téléphone doit être sur le même Wi-Fi que ce PC. La page ne s'ouvre pas ? Évite le Wi-Fi « invité » et autorise {{PRODUIT}} dans le pare-feu du PC.")
      : t("app.qr.aide_tailscale", "Tailscale doit être allumé sur le téléphone, avec le même compte que sur ce PC."))}</p>` : ""}` : `<div class="qr-aide qr-manque">${manque}</div>`);
  cadre.querySelectorAll("[data-reseau]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    try { await afficherQrAppareil(cadre, nom, b.dataset.reseau); } catch (e) { b.disabled = false; toast(e.message); }
  }));
}

async function vueAppareils() {
  titre(t("app.sec.appareils", "Appareils"));
  const { appareils, moi, reseau } = await api("/api/appareils");
  zone().innerHTML = `<div class="page"><h2>${esc(t("app.appareils.autorises", "Appareils autorisés"))}</h2><div class="groupe-reglages verre">${appareils.map((a) => `<div class="rangee">
      <span class="ico-section">${ico(/t[ée]l[ée]phone|mobile|android|iphone/i.test(a.nom) ? "telephone" : "ordinateur", 15)}</span><div class="grandit">
      <b>${esc(a.nom)}${a.id === moi ? ` <span class="etiquette">${esc(t("app.appareils.cet_appareil", "cet appareil"))}</span>` : ""}</b>
      <small>${esc(t("app.appareils.appaire_le", "appairé le {d} · vu {v}", { d: new Date(a.cree_le).toLocaleDateString(langueLocale()), v: quand(a.vu_le) }))}</small></div>
      ${a.id === moi ? "" : `<button class="bouton petit danger" data-action="revoquer" data-n="${a.id}">${esc(t("app.appareils.retirer", "Retirer"))}</button>`}</div>`).join("")}</div>
    <div class="pc-seulement-reglages"><h2>${t("app.appareils.nouveau", "Appairer un nouvel appareil")}</h2><div class="groupe-reglages verre"><div class="rangee"><div class="grandit"><b>${esc(t("app.appairage.nom_label", "Nom de l'appareil"))}</b>
      <small>${esc(t("app.appareils.qr_sous", "Un QR code à scanner avec le nouvel appareil, valable 10 minutes et une seule fois."))}</small></div>
      <input type="text" id="nom-appareil" value="${esc(t("app.appairage.telephone", "téléphone"))}" style="max-width:200px"><button class="bouton principal" data-action="appairer">${esc(t("app.appareils.afficher_qr", "Afficher le QR code"))}</button></div>
      <div id="qr" class="qr"></div></div>
      ${reseau?.wifi?.ouvert ? `<div class="groupe-reglages verre"><div class="rangee"><div class="grandit"><b>${esc(t("app.qr.wifi_ouvert", "Accès par le Wi-Fi ouvert"))}</b>
        <small>${esc(t("app.qr.wifi_ouvert_sous", "Les appareils autorisés ci-dessus peuvent ouvrir {{PRODUIT}} depuis ton Wi-Fi."))}</small></div>
        <button class="bouton petit" data-action="wifi-fermer">${esc(t("app.qr.fermer_wifi", "Fermer"))}</button></div></div>` : ""}</div></div>`;
  const h2Qr = zone().querySelector(".pc-seulement-reglages h2"); if (h2Qr) h2Qr.textContent = t("app.appareils.nouveau", "Appairer un nouvel appareil");
}

async function vueRegles() {
  titre(t("app.sec.regles", "Règles"));
  const { regles } = await api("/api/regles");
  await chargerAgents();
  zone().innerHTML = `<div class="page"><p class="note">${esc(t("app.regles.note", "Une règle ne vaut jamais quand du contenu externe est en jeu, ni pour un achat ou une publication."))}</p>
    ${regles.length ? `<div class="groupe-reglages verre">${regles.map((r) => `<div class="rangee">${av("agent:" + r.agent, 32)}<div class="grandit">
      <b>${esc(t("app.regles.peut_toujours", "{agent} peut toujours : {outil}", { agent: E.agents[r.agent]?.nom || r.agent, outil: r.outil }))}</b><small>${esc(t("app.regles.depuis_le", "depuis le {d}", { d: new Date(r.cree_le).toLocaleDateString(langueLocale()) }))}</small></div>
      <button class="bouton petit danger" data-action="retirer-regle" data-n="${r.id}">${esc(t("app.appareils.retirer", "Retirer"))}</button></div>`).join("")}</div>`
    : `<div class="etat-vide">${ico("bouclier", 34)}<b>${esc(t("app.regles.aucune", "Aucune règle"))}</b><span>${esc(t("app.regles.aucune_sous", "Chaque action sensible te sera demandée par une carte."))}</span></div>`}</div>`;
}

const RAISONS = { manuelle: t("app.x.faite_par_toi", "Faite par toi"), "avant-restauration": t("app.sauv.avant_rest", "Avant une restauration") };
const raisonSauvegarde = (r) => r === "manuelle" ? t("app.sauv.manuelle", "Faite par toi") : r === "avant-restauration" ? t("app.sauv.avant_rest", "Avant une restauration") : (r.startsWith("avant-version") ? t("app.sauv.avant_maj", "Avant une mise à jour") : r);

async function vueSauvegarde() {
  titre(t("app.sec.sauvegarde", "Sauvegarde"));
  const { sauvegardes } = await api("/api/sauvegardes");
  const mobile = estMobileReglages();
  const blocDanger = `<h2>${esc(t("app.sauv.tout_effacer", "Tout effacer"))}</h2><div class="groupe-reglages verre"><div class="rangee"><div class="grandit"><b>${esc(t("app.sauv.repartir_zero", "Repartir de zéro"))}</b>
      <small>${esc(t("app.sauv.repartir_sous", "Conversations, mémoire, agents, réglages, mots de passe et sauvegardes de ce PC : rien n'est récupérable."))}</small></div>
      <button class="bouton danger" data-action="tout-effacer">${esc(t("app.sauv.tout_effacer", "Tout effacer"))}</button></div></div>`;
  const blocRestaurerMobile = sauvegardes.length ? `<h2>${esc(t("app.sauv.restaurer_pc", "Restaurer sur le PC"))}</h2><div class="groupe-reglages verre">${sauvegardes.map((x) => `<div class="rangee repliable">
      <div class="grandit"><b>${quandLisible(x.cree_le)}</b><small>${esc(raisonSauvegarde(x.raison))} · ${poids(x.taille)}</small></div>
      <button class="bouton petit" data-action="restaurer" data-nom="${esc(x.fichier)}">${esc(t("app.sauv.restaurer", "Restaurer"))}</button></div>`).join("")}</div>` : "";
  zone().innerHTML = `<div class="page"><div class="groupe-reglages verre"><div class="rangee"><div class="grandit"><b>${esc(t("app.sauv.tout_sauvegarder", "Tout sauvegarder"))}</b>
      <small>${esc(t("app.sauv.tout_sauv_sous", "Conversations, mémoire, agents et réglages, dans un seul fichier. Les mots de passe n'y sont pas : ils restent dans le trousseau du PC."))}</small></div>
      <button class="bouton principal" data-action="sauvegarder">${esc(t("app.sauv.sauvegarder", "Sauvegarder"))}</button></div></div>
    <h2>${esc(t("app.sauv.liste_pc", "Sauvegardes de ce PC"))}</h2>${sauvegardes.length ? `<div class="groupe-reglages verre">${sauvegardes.map((x) => `<div class="rangee repliable">
      <div class="grandit"><b>${quandLisible(x.cree_le)}</b><small>${esc(raisonSauvegarde(x.raison))} · ${poids(x.taille)}</small></div>
      <a class="bouton petit" href="/api/sauvegardes/${encodeURIComponent(x.fichier)}" download>${t("medias.telecharger", "Télécharger")}</a>
      ${mobile ? "" : `<button class="bouton petit" data-action="restaurer" data-nom="${esc(x.fichier)}">${t("app.sauv.restaurer", "Restaurer")}</button>`}
      <button class="bouton petit danger" data-action="retirer-sauvegarde" data-nom="${esc(x.fichier)}">${t("app.x.supprimer_2", "Supprimer")}</button></div>`).join("")}</div>`
    : `<p class="note">${t("app.x.aucune_pour_instant_en_fait", "Aucune pour l'instant. {{PRODUIT}} en fait une toute seule avant chaque mise à jour de tes données.")}</p>`}
    <div class="pc-seulement-reglages"><h2>${t("app.x.changer_de_pc", "Changer de PC")}</h2><div class="groupe-reglages verre"><div class="rangee"><div class="grandit"><b>${t("app.x.apporter_une_sauvegarde", "Apporter une sauvegarde")}</b>
      <small>${t("app.x.sur_ancien_pc_sauvegarde_puis", "Sur l'ancien PC, sauvegarde puis télécharge le fichier. Ici, choisis-le : il rejoint la liste, et tu le restaures. Les mots de passe et les comptes connectés sont à redonner.")}</small></div>
      <label class="bouton">${t("app.x.choisir_le_fichier", "Choisir le fichier")}<input type="file" id="fichier-sauvegarde" accept=".zip" hidden></label></div></div></div>
    ${mobile
      ? `<details class="reglages-pc-avance verre"><summary><b>${t("app.x.actions_risquees_sur_le_pc", "Actions risquées sur le PC")}</b><small>${t("app.x.restaurer_une_sauvegarde_ou_tout", "Restaurer une sauvegarde ou tout effacer sur le PC")}</small></summary><div class="reglages-pc-avance-corps">${blocRestaurerMobile}${blocDanger}</div></details>`
      : blocDanger}</div>`;
  $("#fichier-sauvegarde")?.addEventListener("change", async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    toast(t("app.x.envoi_de_la_sauvegarde", "Envoi de la sauvegarde…"));
    try {
      const r = await fetch("/api/sauvegardes/importer", { method: "POST", headers: { "X-Guilde": "1" }, credentials: "same-origin", body: f });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.erreur || d.detail || t("app.x.envoi_impossible", "Envoi impossible"));
      toast(t("app.x.sauvegarde_verifiee_et_ajoutee_la", "Sauvegarde vérifiée et ajoutée à la liste.")); vueReglages("sauvegarde");
    } catch (er) { erreur(er); }
  });
}

// L'empreinte est redemandée quand le serveur l'exige (remplacer ou effacer les données).
async function avecEmpreinte(appel) {
  try { return await appel(); } catch (e) {
    if (e.message !== "empreinte") throw e;
    await deverrouiller();
    return appel();
  }
}

function attendreRelance(r) {
  if (!r.relance) return modale(`<h3 style="margin-top:0">${t("app.x.est_note", "C'est noté")}</h3><p>${t("app.x.arrete_puis_relance_ce_sera", "Arrête puis relance {{PRODUIT}} : ce sera fait au démarrage.")}</p>`);
  $("#vue").innerHTML = `<div class="page"><div class="etat-vide">${ico("boite", 34)}<b>${t("app.x.redemarre", "{{PRODUIT}} redémarre…")}</b><span>${t("app.x.cette_page_revient_toute_seule", "Cette page revient toute seule.")}</span></div></div>`;
  const essai = () => fetch("/api/moi", { credentials: "same-origin" }).then(() => { location.href = "/"; }).catch(() => setTimeout(essai, 1000));
  setTimeout(essai, 2500);
}

async function vueAudit() {
  titre(t("app.sec.audit", "Journal d'audit"));
  const { audit } = await api("/api/audit?n=150");
  await chargerAgents();
  zone().innerHTML = `<div class="page">${audit.length ? `<div class="groupe-reglages verre">${audit.map((a) => `<details class="rangee audit">
      <summary>${E.agents[a.agent] ? av("agent:" + a.agent, 26) : `<span class="ico-section">${ico("personne", 15)}</span>`}<span class="grandit"><b>${esc(E.agents[a.agent]?.nom || a.agent)} · ${esc(a.outil)}
        ${a.validation ? `<span class="etiquette">V-${a.validation}</span>` : ""}</b><small>${esc(a.resultat.slice(0, 120))}</small></span>
        <span class="doux">${quand(a.cree_le)}</span></summary>
      <pre>${esc(a.arguments.slice(0, 1500))}\n→ ${esc(a.resultat.slice(0, 1500))}</pre></details>`).join("")}</div>`
    : `<div class="etat-vide">${ico("journal", 34)}<b>${t("app.x.rien_encore", "Rien encore")}</b></div>`}</div>`;
}

// --- vues : routines et activité ---------------------------------------------------------

const GENRES = { routine: "Routine", responsabilite: "Responsabilité", matin: "Point du matin", consolidation: "Rangement de la mémoire" };
const RESULTATS = { rien: t("app.routines.res.rien", "rien à signaler"), signale: t("app.x.ecrit", "t'a écrit"), lancee: t("app.routines.res.lancee", "lancée"), echec: t("app.routines.res.echec", "échec") };
const libelleGenreRoutine = (g) => t("app.routines.genre." + g, GENRES[g] || g);
const libelleResultatRoutine = (r) => t("app.routines.res." + r, RESULTATS[r] || r);
function nomRoutineAffiche(r) {
  if (r.nom === "matin" && r.genre === "matin") return t("app.routines.nom.matin", "matin");
  if (r.nom === "consolidation" && r.genre === "consolidation") return t("app.routines.nom.consolidation", "consolidation");
  return r.nom;
}
function traduireHoraireRoutine(q) {
  if (!q || langueActuelle() === "fr") return q;
  let s = String(q);
  s = s.replace(/\bchaque jour\b/gi, "daily")
    .replace(/\btous les jours\b/gi, "daily")
    .replace(/\ben semaine\b/gi, "weekdays")
    .replace(/\btoutes les (\d+) heures?\b/gi, "every $1 hours")
    .replace(/\btoutes les heures\b/gi, "every hour")
    .replace(/\btoutes les (\d+) minutes?\b/gi, "every $1 minutes");
  const jours = { lundi: "Monday", mardi: "Tuesday", mercredi: "Wednesday", jeudi: "Thursday", vendredi: "Friday", samedi: "Saturday", dimanche: "Sunday" };
  for (const [fr, en] of Object.entries(jours)) s = s.replace(new RegExp("\\b" + fr + "\\b", "gi"), en);
  return s;
}

function quandLisible(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return `${heure(iso)}${new Date().toDateString() === d.toDateString() ? "" : " " + d.toLocaleTimeString(langueLocale(), { hour: "2-digit", minute: "2-digit" })}`;
}

function carteRoutine(r) {
  const qui = r.salon ? t("app.routines.salon", "Salon {nom}", { nom: r.salon }) : r.agent ? (E.agents[r.agent]?.nom || r.agent) : "{{PRODUIT}}";
  const visage = r.agent || r.animateur;
  const der = r.historique[0];
  const quand_ = (r.evenement || "").startsWith("page:")
    ? t("app.routines.surveille", "surveille {url} ({rythme})", { url: r.evenement.slice(5), rythme: traduireHoraireRoutine(r.quand || t("app.x.toutes_les_heures", "toutes les heures")) })
    : r.quand ? traduireHoraireRoutine(r.quand) : t("app.routines.sur_evenement", "sur événement : {ev}", { ev: r.evenement });
  return `<div class="rangee">${visage ? av("agent:" + visage, 36) : `<span class="ico-section">${ico("engrenage", 15)}</span>`}
    <a class="grandit lien-rangee" href="#/routine/${r.nom}"><b>${esc(nomRoutineAffiche(r))} <span class="etiquette">${esc(libelleGenreRoutine(r.genre))}</span></b>
      <small>${esc(qui)} · ${esc(quand_)}${r.actif && r.prochaine ? " · " + esc(t("app.routines.prochaine", "prochaine {d}", { d: quandLisible(r.prochaine) })) : ""}</small>
      ${der ? `<small>${esc(t("app.routines.derniere", "dernière {d}", { d: quandLisible(der.debut) }))} · ${esc(libelleResultatRoutine(der.resultat))}</small>` : ""}
      ${r.erreur ? `<small class="rouge">${esc(r.erreur)}</small>` : ""}</a>
    <button class="bouton petit" data-action="routine-lancer" data-nom="${r.nom}" title="${esc(t("app.routines.lancer_maintenant", "Lancer maintenant"))}">${ico("lecture", 13)} ${esc(t("app.routines.lancer", "Lancer"))}</button>
    ${interrupteur(r.actif, "routine-actif", `data-nom="${r.nom}" data-actif="${r.actif ? "" : "1"}" title="${esc(r.actif ? t("app.agents.mettre_en_pause", "Mettre en pause") : t("app.routines.reprendre", "Reprendre"))}"`)}</div>`;
}

async function vueRoutines() {
  titre(t("app.sec.routines", "Routines"));
  await chargerAgents();
  const { routines } = await api("/api/routines");
  zone().innerHTML = `<div class="page"><div class="actions" style="margin-top:0"><a class="bouton principal" href="#/routine/">${esc(t("app.routines.nouvelle", "+ Nouvelle routine"))}</a></div>
    <p class="note">${esc(t("app.routines.note", "Une routine reste silencieuse quand il n'y a rien à signaler. L'interrupteur la met en pause."))}</p>
    ${routines.length ? `<div class="groupe-reglages verre">${routines.map(carteRoutine).join("")}</div>` : `<div class="etat-vide">${ico("horloge", 34)}<b>${esc(t("app.routines.aucune", "Aucune routine"))}</b><span>${esc(t("app.routines.aucune_sous", "Un agent peut faire un point chaque matin, surveiller une page, réagir quand une tâche se termine…"))}</span></div>`}</div>`;
}

async function vueRoutine(nom, pour = "") {
  titre(nom ? t("app.routines.titre_edit", "Routine {nom}", { nom }) : t("app.routines.titre_new", "Nouvelle routine"));
  await chargerAgents();
  const { routines, agents, salons } = await api("/api/routines");
  const r = routines.find((x) => x.nom === nom) || { genre: "routine", actif: true, historique: [], agent: pour };
  const opt = (v, cur, lib) => `<option value="${esc(v)}"${v === cur ? " selected" : ""}>${esc(lib || v)}</option>`;
  zone().innerHTML = `<div class="page"><form class="carte" id="form-routine">
      <label>${esc(t("app.routines.nom", "Nom"))}</label><input type="text" name="nom" value="${esc(nom || "")}" ${nom ? "readonly" : ""} placeholder="${esc(t("app.routines.ex_nom", "ex. suivi-forge"))}">
      <label>${esc(t("app.routines.genre", "Genre"))}</label><select name="genre">${Object.keys(GENRES).map((k) => opt(k, r.genre, libelleGenreRoutine(k))).join("")}</select>
      <label>${esc(t("app.routines.agent", "Agent"))}</label><select name="agent">${opt("", r.agent || "", "—")}${agents.map((a) => opt(a, r.agent, E.agents[a]?.nom || a)).join("")}</select>
      <label>${esc(t("app.routines.ou_salon", "Ou tout un salon"))}</label><select name="salon">${opt("", r.salon || "", "—")}${salons.map((s) => opt(s.nom, r.salon, `${s.nom} (${s.membres.map((m) => E.agents[m]?.nom || m).join(", ")})`)).join("")}</select>
      <p class="doux" style="margin:4px 0">${esc(t("app.routines.salon_aide", "Dans un salon, chaque membre apporte sa part, puis l'animateur conclut. Seule sa conclusion te notifie, et seulement s'il y a quelque chose à te dire."))}</p>
      <label>${esc(t("app.routines.quand_label", "Quand (horaire)"))}</label><input type="text" name="quand" value="${esc(traduireHoraireRoutine(r.quand || ""))}" placeholder="${t("app.x.chaque_jour_07_30_en", "chaque jour 07:30 · en semaine 09:00 · toutes les 2 heures")}">
      <label>${esc(t("app.routines.evenement_label", "Ou sur événement"))}</label><input type="text" name="evenement" value="${esc(r.evenement || "")}" placeholder="tache_terminee · tache_bloquee · fichier:~/chemin · webhook · page:https://…">
      <p class="doux" style="margin:4px 0">${t("app.routines.page_aide", "Page surveillée (<code>page:https://…</code>) : {{PRODUIT}} la relit au rythme de « Quand » (par défaut toutes les heures) et ne lance la routine que si son texte change ; l'agent reçoit ce qui a changé. Les pages qui ont besoin de JavaScript ou d'une connexion ne se lisent pas ainsi.")}</p>
      <label>${esc(t("app.routines.consigne_label", "Consigne"))}</label><textarea name="consigne" rows="5">${esc(r.consigne || "")}</textarea>
      <div class="actions"><button class="bouton principal">${esc(t("app.moi.enregistrer", "Enregistrer"))}</button>
        ${nom ? `<button type="button" class="bouton danger" data-action="routine-retirer" data-nom="${esc(nom)}">${esc(t("app.routines.retirer", "Retirer"))}</button>` : ""}</div></form>
    ${r.historique.length ? `<h2>${esc(t("app.routines.historique", "Historique"))}</h2>${r.historique.map((h) => `<div class="carte"><div><strong>${quandLisible(h.debut)}</strong> · ${esc(libelleResultatRoutine(h.resultat))}</div>
      <div class="doux" style="white-space:pre-wrap">${esc(h.texte.slice(0, 600))}</div></div>`).join("")}` : ""}</div>`;
  $("#form-routine").addEventListener("submit", async (e) => {
    e.preventDefault();
    const d = Object.fromEntries(new FormData(e.target));
    const n = d.nom.trim(); delete d.nom; d.actif = r.actif;
    try { await api(`/api/routines/${encodeURIComponent(n)}`, { methode: "POST", corps: d }); toast(t("app.x.routine_enregistree", "Routine enregistrée.")); location.hash = "#/routines"; }
    catch (er) { erreur(er); }
  });
}

async function vueActivite() {
  titre(t("app.sec.activite", "Activité"));
  await chargerAgents();
  const d = await api("/api/activite");
  const nomA = (id) => esc(E.agents[id]?.nom || id);
  zone().innerHTML = `<div class="page">
    <h2>${t("app.x.responsabilites", "Responsabilités")}</h2>${d.responsabilites.map((r) => `<div class="carte ligne">${av("agent:" + r.agent, 36)}<div class="grandit">
        <strong>${nomA(r.agent)}</strong> : ${esc(r.consigne)}<div class="doux">${esc(r.quand ? traduireHoraireRoutine(r.quand) : r.evenement)}${r.actif ? "" : t("app.x.en_pause", " · en pause")}</div></div>
        <button class="bouton petit danger" data-action="routine-retirer" data-nom="${r.nom}">${t("app.appareils.retirer", "Retirer")}</button></div>`).join("")
      || `<p class="doux" style="margin:4px">${t("app.x.aucune_cree_une_routine_de", "Aucune. Crée une routine de genre « Responsabilité » (ex. « suis l'avancement de Forge »).")}</p>`}
    <h2>${t("app.statut.en_cours", "En cours")}</h2>${d.taches.map((t) => `<a class="carte ligne" href="#/tache/${t.id}">${av("agent:" + t.responsable, 32)}<div class="grandit">
        <strong>T-${t.id} ${esc(t.titre)}</strong><div class="doux">${esc(trad("app.statut." + t.statut, STATUTS[t.statut] || t.statut))} · ${nomA(t.responsable)} · ${heure(t.maj_le)}</div></div></a>`).join("")
      || `<p class="doux" style="margin:4px">${t("app.panneau.rien_en_cours", "Rien en cours.")}</p>`}
    <h2>${t("app.x.resultats_recents", "Résultats récents")}</h2>${d.recents.map((r) => `<div class="carte"><strong>${esc(r.nom)}</strong> · ${esc(libelleResultatRoutine(r.resultat))} · <span class="doux">${quandLisible(r.debut)}</span>
        <div class="doux" style="white-space:pre-wrap">${esc(r.texte.slice(0, 300))}</div></div>`).join("")}
      ${d.finies.map((t) => `<a class="carte" href="#/tache/${t.id}"><strong>T-${t.id} ${esc(t.titre)}</strong> ${trad("app.x.terminee", "· terminée")} <span class="doux">${heure(t.maj_le)}</span></a>`).join("")}
      <p class="doux" style="margin:4px">${t("app.x.execution_silencieuse_ces_dernieres_24", "{a} exécution(s) silencieuse(s) ces dernières 24 h (rien à signaler).", { a: d.silences })}</p></div>`;
}

// --- vue : écran en direct ------------------------------------------------------------------

const ETATS_DIRECT = { reflechit: "au travail", pause: "en pause : à toi", attend: "attend ta décision", en_file: "en attente de son tour",
  repos: "disponible", dort: "désactivé" };
const libelleEtatDirect = (e) => t("app.direct.etat." + e, ETATS_DIRECT[e] || e);

async function vueDirect(arg) {
  titre(t("app.sec.ecran_direct", "Écran en direct"));
  await chargerAgents();
  const d = await api("/api/direct");
  const ecranInfo = d.ecran || { disponible: false, erreur: null };
  // Routes : #/direct, #/direct/ecran, #/direct/agent[/onglet|/ecran], #/direct/123 (ancien lien onglet)
  const [aArg, oArg] = (arg || "").split("/");
  const demandeEcranSeul = aArg === "ecran";
  const demandeEcranAgent = oArg === "ecran";
  const parOnglet = /^\d+$/.test(aArg);
  let ag = demandeEcranSeul ? null
    : parOnglet ? d.agents.find((x) => x.onglets.some((o) => o.id === Number(aArg)))
    : d.agents.find((x) => x.id === aArg);
  if (!demandeEcranSeul) {
    ag ||= d.agents.find((x) => x.id === d.au_travail) || d.agents.find((x) => x.onglets.length) || d.agents[0] || null;
  }
  const voulu = parOnglet ? Number(aArg) : (/^\d+$/.test(oArg || "") ? Number(oArg) : NaN);
  const o = ag && !demandeEcranAgent ? (ag.onglets.find((x) => x.id === voulu) || ag.onglets[0] || null) : null;
  // Source active : "ecran" (bureau complet du PC) ou "chrome" (onglet Chrome d'un agent)
  const modeSource = (demandeEcranSeul || demandeEcranAgent || !o) ? "ecran" : "chrome";
  const nom = (id) => esc(E.agents[id]?.nom || id);
  const signature = (x) => JSON.stringify([
    x.agents.map((a) => [a.id, a.etat === "pause", a.onglets.map((tb) => tb.id)]),
    x.connecte,
    Boolean(x.ecran?.disponible),
  ]);
  const puces = (x) => x.agents.map((a) => `<a class="carte puce-agent${a.id === ag?.id ? " actif" : ""}" href="#/direct/${a.id}">
      ${av("agent:" + a.id, 30)}<span><strong>${nom(a.id)}</strong><span class="doux etat-${a.etat}">${esc(libelleEtatDirect(a.etat))}</span></span></a>`).join("");
  const entete = (a) => {
    const tr = a.travail;
    const sur = !tr ? esc(t("app.direct.aucune_tache", "aucune tâche en cours")) : tr.tache ? `<a href="#/tache/${tr.tache}">T-${tr.tache} ${t("app.direct.titre_tache", "« {titre} »", { titre: esc(tr.titre) })}</a>`
      : `<a href="#/fil/${encodeURIComponent(tr.fil)}">${esc(tr.titre)}</a>`;
    return `<div class="ligne">${av("agent:" + a.id, 36)}<div class="grandit"><strong>${nom(a.id)}</strong>
        <span class="doux etat-${a.etat}"> · ${esc(libelleEtatDirect(a.etat))}</span><div class="doux">${esc(t("app.direct.sur", "Sur :"))} ${sur}</div>
        ${a.action ? `<div class="doux">${esc(t("app.direct.derniere_action", "Dernière action :"))} ${esc(a.action)} · ${quand(new Date(a.quand * 1000).toISOString())}</div>` : ""}</div></div>`;
  };
  const selecteurSources = () => {
    const hrefEcran = ag ? `#/direct/${ag.id}/ecran` : "#/direct/ecran";
    const items = [`<a class="direct-source${modeSource === "ecran" ? " actif" : ""}" href="${hrefEcran}"${modeSource === "ecran" ? ' aria-current="true"' : ""}>${ico("ordinateur", 16)}<span>${esc(t("app.direct.ecran_pc", "Écran du PC"))}</span></a>`];
    if (ag && ag.onglets.length) {
      for (const tb of ag.onglets) {
        const actif = modeSource === "chrome" && o && tb.id === o.id;
        items.push(`<a class="direct-source${actif ? " actif" : ""}" href="#/direct/${ag.id}/${tb.id}"${actif ? ' aria-current="true"' : ""}>${ico("globe", 15)}<span>${esc((tb.titre || tb.url).slice(0, 36))}</span></a>`);
      }
    }
    return `<nav class="direct-sources" aria-label="${esc(t("app.direct.source_aria", "Source de l'écran en direct"))}">${items.join("")}</nav>`;
  };
  const messageEcranIndispo = (detail) => {
    if (detail) return detail;
    return t("app.direct.capture_indispo_aide", "Impossible de capturer l'écran du PC pour l'instant. Sur Ubuntu (GNOME), autorise la capture d'écran une seule fois devant le PC puis réessaie.");
  };
  const blocFlux = (peutAfficher, urlAffichee, msgIndispo, pret = false) => `
    ${urlAffichee ? `<div class="doux direct-url">${esc(urlAffichee)}</div>` : ""}
    <div class="direct-scene" id="direct-scene"${peutAfficher ? "" : " hidden"}>
      <img id="ecran" alt="${esc(modeSource === "ecran" ? t("app.direct.alt_pc", "Écran du PC en direct") : t("app.direct.alt_chrome", "Onglet Chrome de l'agent en direct"))}">
      <div class="direct-barre-etat">
        <span class="direct-statut" id="ecran-mode">${esc(t("app.direct.connexion", "Connexion au direct…"))}</span>
        <div class="direct-boutons">
          ${modeSource === "ecran" ? `<button type="button" class="bouton petit direct-arreter" id="ecran-arreter" aria-label="${esc(t("app.direct.arreter_aria", "Arrêter le direct de l'écran du PC"))}">${ico("croix", 15)}${langueActuelle() === "fr" ? `<span>${t("nav.arreter", "Arrêter")}</span>` : `<span>${esc(t("nav.arreter", "Arrêter"))}</span>`}</button>` : ""}
          <button type="button" class="bouton petit direct-plein-ecran" id="ecran-plein" aria-label="${esc(t("app.direct.plein_ecran_aria", "Afficher en plein écran"))}">${ico("agrandir", 15)}<span>${esc(t("app.direct.plein_ecran", "Plein écran"))}</span></button>
        </div>
      </div>
    </div>
    <div class="direct-pret" id="ecran-pret"${pret ? "" : " hidden"}>
      <span class="direct-pret-ico" aria-hidden="true">${ico("ordinateur", 26)}</span>
      <strong class="direct-pret-titre">${esc(t("app.direct.ecran_pause", "Écran du PC en pause"))}</strong>
      <p>${esc(t("app.direct.ecran_pause_aide", "La capture ne démarre que lorsque tu l'actives et s'arrête dès que tu quittes ou masques l'application."))}</p>
      <button type="button" class="bouton principal direct-lancer" id="ecran-lancer">${esc(t("app.direct.voir_agent", "Voir ce que fait l'agent"))}</button>
    </div>
    <div class="direct-erreur" id="ecran-erreur-bloc"${peutAfficher || pret ? " hidden" : ""}>
      <div class="direct-erreur-tete">${ico("attention", 20)}<strong>${esc(t("app.direct.capture_indispo", "Capture indisponible"))}</strong></div>
      <p class="doux" id="ecran-erreur">${esc(msgIndispo || "")}</p>
      <div class="actions"><button type="button" class="bouton principal" id="ecran-reessayer">${esc(t("app.direct.reessayer", "Réessayer"))}</button></div>
    </div>`;
  const libres = d.libres.length ? `<h2>${esc(t("app.direct.onglets_libres", "Onglets {{PRODUIT}} sans agent"))}</h2>${d.libres.map((tb) =>
    `<div class="carte doux lien-ico">${ico("globe", 16)} ${esc((tb.titre || tb.url).slice(0, 70))}</div>`).join("")}` : "";

  const afficherFluxEcran = modeSource === "ecran" && Boolean(ecranInfo.disponible);
  const afficherFluxChrome = modeSource === "chrome" && Boolean(o);
  const doitDiffuser = afficherFluxEcran || afficherFluxChrome;

  if (!ag) {
    const infoSansAgent = d.agents.length
      ? t("app.direct.choisir_agent", "Choisis un agent ci-dessus pour suivre ses onglets Chrome, ou regarde tout le bureau du PC.")
      : (d.connecte ? t("app.direct.aucun_agent", "Aucun agent actif pour l'instant. Tu peux quand même suivre le bureau du PC en direct.") : t("app.direct.aucun_agent_sans_chrome", "Aucun agent actif pour l'instant (Chrome n'est pas relié). Tu peux quand même suivre le bureau du PC en direct."));
    $("#vue").innerHTML = `<div class="page direct-page">
      ${d.agents.length ? `<div class="puces-agents" id="direct-agents">${puces(d)}</div>` : ""}
      <div class="carte direct-carte">
        ${selecteurSources()}
        <p class="doux direct-note-calme">${esc(infoSansAgent)}</p>
        ${blocFlux(false, null, messageEcranIndispo(ecranInfo.erreur), afficherFluxEcran)}
      </div>
      ${libres}</div>`;
  } else {
    const pause = ag.etat === "pause";
    const infoSansChrome = modeSource === "ecran" && !ag.onglets.length
      ? `<p class="doux direct-note-calme">${esc(d.connecte ? t("app.direct.sans_chrome", "{nom} travaille sans onglet Chrome : affichage du bureau complet du PC.", { nom: E.agents[ag.id]?.nom || ag.id }) : t("app.direct.sans_chrome_deconnecte", "{nom} travaille sans onglet Chrome (Chrome n'est pas relié) : affichage du bureau complet du PC.", { nom: E.agents[ag.id]?.nom || ag.id }))}</p>`
      : "";
    const nomBrut = E.agents[ag.id]?.nom || ag.id;
    $("#vue").innerHTML = `<div class="page direct-page">
      <div class="puces-agents" id="direct-agents">${puces(d)}</div>
      <div class="carte direct-carte">
        <div id="direct-entete">${entete(ag)}</div>
        ${selecteurSources()}
        ${infoSansChrome}
        ${blocFlux(afficherFluxChrome, afficherFluxChrome ? o.url : null, messageEcranIndispo(ecranInfo.erreur), afficherFluxEcran)}
        <div class="actions">${pause
          ? `<button class="bouton principal" data-action="main" data-onglet="${o?.id || 0}" data-agent="${ag.id}">${esc(t("app.direct.rendre_main", "Rendre la main à {nom}", { nom: nomBrut }))}</button>`
          : `<button class="bouton danger" data-action="main" data-onglet="${o?.id || 0}" data-agent="${ag.id}" data-prendre="1">${esc(t("app.direct.prendre_main", "Prendre la main"))}</button>`}</div>
        <p class="doux" style="margin:4px 0 0">${esc(pause
          ? (o ? t("app.direct.en_pause_chrome", "{nom} est en pause : continue dans ton Chrome, puis rends-lui la main.", { nom: nomBrut }) : t("app.direct.en_pause", "{nom} est en pause, puis rends-lui la main.", { nom: nomBrut }))
          : (o ? t("app.direct.met_pause_chrome", "Met {nom} en pause et passe son onglet au premier plan dans Chrome. Les autres agents continuent.", { nom: nomBrut }) : t("app.direct.met_pause", "Met {nom} en pause. Les autres agents continuent.", { nom: nomBrut })))}</p>
        <form id="form-aider" style="margin-top:10px"><label>${esc(t("app.direct.aider", "Aider {nom}", { nom: nomBrut }))}</label>
          <textarea name="texte" rows="2" placeholder="${esc(t("app.direct.aider_placeholder", "Une indication, une correction, la suite à donner…"))}"></textarea>
          <div class="actions"><button class="bouton principal">${esc(t("app.direct.envoyer_a", "Envoyer à {nom}", { nom: nomBrut }))}</button></div></form>
      </div>
      ${libres}</div>`;
    $("#form-aider").addEventListener("submit", async (e) => {
      e.preventDefault();
      const texte = e.target.texte.value.trim();
      if (!texte) return;
      const r = await api("/api/direct/aider", { methode: "POST", corps: { agent: ag.id, texte } });
      e.target.texte.value = "";
      toast(r.pause ? t("app.direct.envoye_pause", "Envoyé. {nom} le lira quand tu lui rendras la main.", { nom: E.agents[ag.id]?.nom || ag.id }) : t("app.direct.envoye_a", "Envoyé à {nom}.", { nom: E.agents[ag.id]?.nom || ag.id }));
    });
  }

  // Bouton plein écran (natif si disponible, sinon surimpression plein cadre)
  const scene = $("#direct-scene");
  const btnPlein = $("#ecran-plein");
  if (scene && btnPlein) {
    const majBtnPlein = () => {
      const actif = document.fullscreenElement === scene || scene.classList.contains("plein-ecran");
      btnPlein.innerHTML = `${ico(actif ? "croix" : "agrandir", 15)}<span>${esc(actif ? t("app.profil.quitter", "Quitter") : t("app.direct.plein_ecran", "Plein écran"))}</span>`;
      btnPlein.setAttribute("aria-label", actif ? t("app.direct.quitter_plein_ecran", "Quitter le plein écran") : t("app.direct.plein_ecran_aria", "Afficher en plein écran"));
    };
    btnPlein.addEventListener("click", async () => {
      if (document.fullscreenElement === scene) {
        await document.exitFullscreen().catch(() => {});
        scene.classList.remove("plein-ecran");
      } else if (scene.classList.contains("plein-ecran")) {
        scene.classList.remove("plein-ecran");
      } else if (scene.requestFullscreen) {
        try { await scene.requestFullscreen(); } catch { scene.classList.add("plein-ecran"); }
      } else {
        scene.classList.add("plein-ecran");
      }
      majBtnPlein();
    });
    document.addEventListener("fullscreenchange", majBtnPlein);
    const surEchap = (ev) => {
      if (ev.key === "Escape" && scene.classList.contains("plein-ecran")) {
        scene.classList.remove("plein-ecran");
        majBtnPlein();
      }
    };
    window.addEventListener("keydown", surEchap);
    window.addEventListener("hashchange", () => {
      document.removeEventListener("fullscreenchange", majBtnPlein);
      window.removeEventListener("keydown", surEchap);
    }, { once: true });
  }

  // Toutes les 3 s : qui travaille, sur quoi. L'image n'est pas touchée ; la page n'est redessinée que si
  // la liste des agents, une pause, la disponibilité écran, ou l'agent à suivre change.
  const hashVue = location.hash, sig = signature(d), suivi = aArg ? null : ag?.id;
  let timerFlux = null;
  let directEcranActif = false;   // écran du PC : uniquement après un clic explicite, jamais relancé tout seul
  const couperFlux = () => {
    if (timerFlux) { clearTimeout(timerFlux); timerFlux = null; }
    const im = $("#ecran");
    if (im) im.src = "";
  };
  const majInfos = async () => {
    if (location.hash !== hashVue) return;
    if (document.hidden) { document.addEventListener("visibilitychange", majInfos, { once: true }); return; }
    let n;
    try { n = await api("/api/direct"); } catch { setTimeout(majInfos, 5000); return; }
    if (location.hash !== hashVue) return;
    const nouveauSuivi = n.agents.find((x) => x.id === n.au_travail && x.onglets.length)?.id;
    if (signature(n) !== sig || (!aArg && nouveauSuivi && nouveauSuivi !== suivi)) {
      if (directEcranActif) {   // ne coupe pas (et ne relance pas) le direct que l'utilisateur regarde
        $("#direct-agents") && ($("#direct-agents").innerHTML = puces(n));
        setTimeout(majInfos, 3000);
        return;
      }
      couperFlux();
      return router();
    }
    $("#direct-agents") && ($("#direct-agents").innerHTML = puces(n));
    const a = n.agents.find((x) => x.id === ag?.id);
    if (a && $("#direct-entete")) $("#direct-entete").innerHTML = entete(a);
    setTimeout(majInfos, 3000);
  };
  setTimeout(majInfos, 3000);

  const btnReessayer = $("#ecran-reessayer");
  if (!doitDiffuser) {
    if (btnReessayer) btnReessayer.addEventListener("click", () => router());
    return;
  }

  // Direct : flux MJPEG (une image à chaque changement à l'écran). Si le flux ne passe pas, repli JPEG toutes les 1,5 s.
  const hash = location.hash, img = $("#ecran");
  const errBloc = $("#ecran-erreur-bloc"), errTexte = $("#ecran-erreur"), modeTexte = $("#ecran-mode");
  const largeur = modeSource === "ecran"
    ? (window.innerWidth <= 799 ? 900 : 1200)
    : Math.max(300, Math.round(Math.min(1600, innerWidth * (devicePixelRatio || 1))));
  let mode = "flux", essais = 0;
  // Cadence conseillée par le serveur : 10 (PipeWire), 5 (Windows), 1 (repli Linux)
  const fpsEcran = Number(ecranInfo.fps_conseille) > 0
    ? Math.min(15, Math.max(0.5, Number(ecranInfo.fps_conseille)))
    : (ecranInfo.mode === "pipewire" ? 10 : 1);
  const delaiImage = modeSource === "ecran" ? Math.max(220, Math.round(1000 / Math.min(fpsEcran, 5))) : 1500;

  const urlDirect = (m) => {
    const t = Date.now();
    if (modeSource === "ecran") {
      return m === "flux"
        ? `/api/direct/ecran/flux?largeur=${largeur}&fps=${fpsEcran}&t=${t}`
        : `/api/direct/ecran/image?largeur=${largeur}&t=${t}`;
    }
    return m === "flux"
      ? `/api/direct/${o.id}/flux?largeur=${largeur}&t=${t}`
      : `/api/direct/${o.id}/image?largeur=${largeur}&t=${t}`;
  };

  const lireDetailErreur = async (url) => {
    try {
      const r = await fetch(url, { credentials: "same-origin" });
      if (r.ok) return t("app.x.image_illisible", "Image illisible.");
      const ct = r.headers.get("content-type") || "";
      if (ct.includes("application/json")) {
        const j = await r.json().catch(() => null);
        if (j?.detail) return String(j.detail);
      }
      const txt = (await r.text()).trim();
      return txt ? `${r.status} — ${txt.slice(0, 180)}` : `${t("app.x.erreur", "Erreur {a}", { a: r.status })}`;
    } catch (e) {
      return e.message || t("app.x.connexion_interrompue", "Connexion interrompue.");
    }
  };

  const afficherErreur = async (url) => {
    const detail = await lireDetailErreur(url);
    if (location.hash !== hash) return;
    if (scene) scene.hidden = true;
    if (errTexte) errTexte.textContent = modeSource === "ecran" ? messageEcranIndispo(detail) : `${t("app.x.direct_impossible", "Direct impossible : {a}", { a: detail })}`;
    if (errBloc) errBloc.hidden = false;
  };

  const suivante = () => {
    if (timerFlux) { clearTimeout(timerFlux); timerFlux = null; }
    if (location.hash !== hash || !img.isConnected) { img.src = ""; return; }
    if (modeSource === "ecran" && !directEcranActif) { img.src = ""; return; }
    if (document.hidden && modeSource === "ecran") { img.src = ""; return; }
    if (document.hidden) { img.src = ""; document.addEventListener("visibilitychange", suivante, { once: true }); return; }
    img.src = urlDirect(mode);
  };

  img.addEventListener("load", () => {
    if (location.hash !== hash) return;
    essais = 0;
    if (scene) scene.hidden = false;
    if (errBloc) errBloc.hidden = true;
    if (modeTexte) {
      modeTexte.textContent = mode === "flux"
        ? (modeSource === "ecran" ? t("app.direct.statut_pc", "● écran du PC en direct") : t("app.direct.statut_live", "● en direct"))
        : (modeSource === "ecran" && delaiImage < 1500 ? t("app.direct.statut_pc_rapide", "● écran du PC (images rapides)") : t("app.direct.statut_images", "images toutes les 1,5 s"));
      modeTexte.classList.toggle("en-direct", mode === "flux");
    }
    if (mode === "image") timerFlux = setTimeout(suivante, delaiImage);
  });

  img.addEventListener("error", async () => {
    if (location.hash !== hash || !img.isConnected || !img.getAttribute("src")) return;
    essais += 1;
    if (mode === "flux" && essais >= 2) {
      mode = "image";
      essais = 0;
      timerFlux = setTimeout(suivante, 400);
      return;
    }
    if (mode === "image") {
      await afficherErreur(urlDirect("image"));
      return;
    }
    timerFlux = setTimeout(suivante, 1200);
  });

  if (btnReessayer) {
    btnReessayer.addEventListener("click", () => {
      if (modeSource === "ecran") { demarrerEcran(); return; }
      mode = "flux";
      essais = 0;
      if (errBloc) errBloc.hidden = true;
      if (scene) scene.hidden = false;
      if (modeTexte) modeTexte.textContent = t("app.x.reconnexion_au_direct", "Reconnexion au direct…");
      suivante();
    });
  }

  // Écran du PC strictement à la demande : bouton « Voir ce que fait l'agent » pour lancer, « Arrêter » pour couper.
  const pretBloc = $("#ecran-pret");
  function demarrerEcran() {
    directEcranActif = true;
    mode = "flux";
    essais = 0;
    if (pretBloc) pretBloc.hidden = true;
    if (errBloc) errBloc.hidden = true;
    if (scene) scene.hidden = false;
    if (modeTexte) { modeTexte.textContent = t("app.direct.connexion", "Connexion au direct…"); modeTexte.classList.remove("en-direct"); }
    suivante();
  }
  const arreterEcran = () => {
    directEcranActif = false;
    couperFlux();
    if (scene) {
      if (document.fullscreenElement === scene) document.exitFullscreen().catch(() => {});
      scene.classList.remove("plein-ecran");
      scene.hidden = true;
    }
    if (errBloc) errBloc.hidden = true;
    if (pretBloc) pretBloc.hidden = false;
    if (modeTexte) { modeTexte.textContent = t("app.direct.connexion", "Connexion au direct…"); modeTexte.classList.remove("en-direct"); }
  };
  const arreter = modeSource === "ecran" ? arreterEcran : couperFlux;
  // App masquée (changement d'app, écran verrouillé, autre onglet) : coupure immédiate, pas de reprise automatique de l'écran du PC.
  const surVisibilite = () => {
    if (document.hidden) arreter();
    else if (modeSource === "chrome" && location.hash === hash) suivante();
  };
  document.addEventListener("visibilitychange", surVisibilite);
  window.addEventListener("pagehide", arreter);
  window.addEventListener("beforeunload", arreter);
  window.addEventListener("hashchange", couperFlux, { once: true });   // quitte la page : coupe le flux MJPEG
  window.addEventListener("hashchange", () => {
    directEcranActif = false;
    document.removeEventListener("visibilitychange", surVisibilite);
    window.removeEventListener("pagehide", arreter);
    window.removeEventListener("beforeunload", arreter);
  }, { once: true });
  $("#ecran-lancer")?.addEventListener("click", demarrerEcran);
  $("#ecran-arreter")?.addEventListener("click", arreterEcran);
  if (modeSource === "ecran") return;   // jamais de démarrage automatique de l'écran du PC
  suivante();
}

// --- vues : compétences --------------------------------------------------------------------

async function vueCompetences() {
  titre(t("app.sec.competences", "Compétences"));
  const { competences } = await api("/api/competences");
  const mobile = estMobileReglages();
  const note = mobile
    ? t("app.x.competences_apprises_depuis_chrome_sur", "Compétences apprises depuis Chrome sur ton PC. Lance-les ici en écrivant /nom dans une conversation.")
    : t("app.x.pour_en_apprendre_une_dans", "Pour en apprendre une : dans Chrome, icône {{PRODUIT}} › « Apprendre une tâche », fais la manipulation, puis Terminer. Lance-la en écrivant /nom dans une conversation.");
  const vide = mobile
    ? t("app.x.apprends_une_tache_depuis_chrome", "Apprends une tâche depuis Chrome sur ton PC : tu pourras ensuite la lancer ici.")
    : t("app.x.montre_une_tache_une_fois", "Montre une tâche une fois dans Chrome : l'agent saura la refaire.");
  zone().innerHTML = `<div class="page"><p class="note">${note}</p>
    <div class="actions"><a class="bouton" href="#/ajouter-competence">${esc(t("solidite.comp.bouton", "Ajouter depuis un fichier ou un lien"))}</a></div>
    ${competences.length ? `<div class="groupe-reglages verre">${competences.map((c) => `<a class="rangee lien-rangee" href="#/competence/${c.nom}">
      <span class="ico-section">${ico("diplome", 15)}</span><span class="grandit"><b>/${esc(c.nom)}</b><small>${esc(c.description)}</small>
      <small>${c.ecrite ? t("solidite.comp.ecrite_le", "Méthode écrite · ajoutée {quand}", { quand: quand(c.creee_le) }) : t("app.x.etapes_apprise", "{a} · {b} étapes · apprise {c}", { a: esc(c.site || ""), b: c.etapes, c: quand(c.creee_le) })}</small></span><span class="fl">›</span></a>`).join("")}</div>`
      : `<div class="etat-vide">${ico("diplome", 34)}<b>${t("app.x.aucune_competence", "Aucune compétence")}</b><span>${vide}</span></div>`}</div>`;
}

async function vueCompetence(nom) {
  titre(`/${nom}`);
  await chargerAgents();
  const c = await api(`/api/competences/${encodeURIComponent(nom)}`);
  zone().innerHTML = `<div class="page"><form class="carte" id="form-comp">
      <label>${t("app.x.nom_commande", "Nom (commande)")}</label><input type="text" name="nom" value="${esc(c.nom)}">
      <label>${t("app.x.ce_qu_elle_fait", "Ce qu'elle fait")}</label><input type="text" name="description" value="${esc(c.description || "")}">
      <div class="actions"><button class="bouton principal">${t("app.moi.enregistrer", "Enregistrer")}</button>
        <button type="button" class="bouton danger" data-action="competence-supprimer" data-nom="${esc(c.nom)}">${t("app.x.supprimer_2", "Supprimer")}</button></div></form>
    <h2>${c.consignes ? t("solidite.comp.methode", "Méthode") : t("app.x.etapes", "Étapes")}</h2><div class="carte"><pre style="white-space:pre-wrap;overflow-wrap:anywhere;margin:0;font:inherit">${esc(c.consignes || c.texte.split("\n").slice(1, -1).join("\n"))}</pre></div>
    ${c.origine ? `<p class="note">${esc(t("solidite.comp.origine", "Vient de {lien}", { lien: c.origine }))}</p>` : ""}
    <h2>${t("app.x.la_lancer", "La lancer")}</h2><form class="carte" id="form-lancer"><label>${t("app.x.avec_quel_agent", "Avec quel agent")}</label>
      <select name="agent">${Object.values(E.agents).map((a) => `<option value="${a.id}">${esc(a.nom)}</option>`).join("")}</select>
      <label>${t("app.x.precisions_facultatif", "Précisions (facultatif)")}</label><input type="text" name="precisions" placeholder="${t("app.x.ex_pour_rayan_proposer_100", "ex. pour Rayan, proposer 100 €")}">
      <div class="actions"><button class="bouton principal">${t("app.routines.lancer", "Lancer")}</button></div></form></div>`;
  $("#form-comp").addEventListener("submit", async (e) => {
    e.preventDefault();
    const d = Object.fromEntries(new FormData(e.target));
    try { const r = await api(`/api/competences/${encodeURIComponent(nom)}`, { methode: "POST", corps: d }); toast(t("app.x.enregistre", "Enregistré.")); location.hash = `#/competence/${r.nom}`; }
    catch (er) { erreur(er); }
  });
  $("#form-lancer").addEventListener("submit", async (e) => {
    e.preventDefault();
    const d = Object.fromEntries(new FormData(e.target));
    const fil = `prive:${d.agent}`;
    try {
      await api(`/api/fils/${encodeURIComponent(fil)}/messages`, { methode: "POST", corps: { texte: `/${c.nom} ${d.precisions || ""}`.trim() } });
      location.hash = `#/fil/${encodeURIComponent(fil)}`;
    } catch (er) { erreur(er); }
  });
}

// --- vue : permissions ---------------------------------------------------------------------

const GENRES_ACCES = { compte: t("app.x.comptes", "Comptes"), serveur: t("app.x.serveurs_outils", "Serveurs d'outils"), projet: t("app.x.depots_de_code", "Dépôts de code"), espace: t("app.x.espaces_de_projet", "Espaces de projet"), famille: t("app.x.outils_en_plus_de_memoire", "Outils (en plus de mémoire et équipe)") };

const AUTONOMIES = { prudent: t("rc.prudent", "Prudent"), equilibre: t("rc.equilibre", "Équilibré"), autonome: t("rc.autonome", "Autonome") };
const segmentAutonomie = (agent, actuel) => `<div class="segment etroit">${Object.entries(AUTONOMIES).map(([k, n]) =>
  `<button class="${k === actuel ? "actif" : ""}" data-action="autonomie" data-agent="${esc(agent)}" data-niveau="${k}">${n}</button>`).join("")}</div>`;

// Bac à sable d'un agent : ce que ses commandes voient du PC. Ce qu'elles ont demandé sans l'avoir s'ouvre d'un clic.
const puceBac = (agent, quoi, oui, texte, aide) => `<label class="puce-acces" title="${esc(aide)}"><input type="checkbox" data-bac="${quoi}"
  data-agent="${esc(agent)}"${oui ? " checked" : ""}><span>${texte}</span></label>`;
const rangeesBac = ({ id, bac: b }, toutLePc) => `<div class="rangee repliable"><div class="grandit"><small>${t("app.x.ses_commandes_voient", "Ses commandes voient")}</small></div><div class="puces-acces">
    ${b.tout_le_pc ? "" : puceBac(id, "internet", b.internet, "Internet", t("app.x.sites_web_seulement_jamais_les", "Sites web seulement : jamais les programmes de ce PC ni le réseau de la maison"))}
    ${toutLePc || b.tout_le_pc ? puceBac(id, "tout_le_pc", b.tout_le_pc, t("app.x.tout_le_pc", "Tout le PC"), t("app.x.hors_du_bac_sable_avec", "Hors du bac à sable, avec tous tes droits")) : ""}</div></div>
  ${b.tout_le_pc ? "" : `${b.dossiers.map((d) => `<div class="rangee"><div class="grandit"><b>${esc(d.chemin)}</b><small>${d.ecrire ? t("app.x.lecture_et_ecriture", "lecture et écriture") : t("app.x.lecture_seule", "lecture seule")}</small></div>
      <button class="bouton petit danger" data-action="bac-fermer" data-agent="${esc(id)}" data-chemin="${esc(d.chemin)}">${t("app.appareils.retirer", "Retirer")}</button></div>`).join("")}
    ${b.refus.map((r) => `<div class="rangee repliable"><div class="grandit"><b>${esc(r.chemin)}</b><small>${t("app.x.demande_pas_accorde", "Demandé, pas accordé{a}", { a: r.raison ? ` : ${esc(r.raison)}` : r.dossier !== r.chemin ? `${t("app.x.ouvrir_donne_tout_le_dossier", ". Ouvrir donne tout le dossier {a}", { a: esc(r.dossier) })}` : "." })}</small></div>
      ${r.dossier ? `<button class="bouton petit pc-seulement-reglages" data-action="bac-ouvrir" data-agent="${esc(id)}" data-chemin="${esc(r.dossier)}">${t("app.x.ouvrir_en_lecture", "Ouvrir en lecture")}</button>` : ""}
      <button class="bouton petit" data-action="bac-oublier" data-agent="${esc(id)}" data-chemin="${esc(r.chemin)}">${t("app.x.ignorer", "Ignorer")}</button></div>`).join("")}
    <form class="rangee repliable pc-seulement-reglages" data-bac-dossier="${esc(id)}"><input type="text" name="chemin" aria-label="${t("app.x.dossier_ouvrir", "Dossier à ouvrir")}" placeholder="${t("app.x.ouvrir_un_dossier_ex_documents", "Ouvrir un dossier (ex. ~/Documents/recettes)")}">
      <label class="puce-acces"><input type="checkbox" name="ecrire"><span>${t("app.x.peut_ecrire", "peut écrire")}</span></label><button class="bouton petit">${t("app.profil.ouvrir", "Ouvrir")}</button></form>`}`;
// Sans terminal ni dépôt de code, un agent ne lance rien : pas la peine d'en parler.
const lanceDesCommandes = (a) => (a.acces.famille || []).some((x) => x.acces && ["code", "systeme"].includes(x.nom))
  || a.bac.refus.length || a.bac.dossiers.length || a.bac.tout_le_pc;
// Windows : installer le bac à sable sans terminal. Windows demande lui-même l'autorisation ; on ne fait que lancer.
const GUIDE_BAC = {
  wsl: `<div class="rangee repliable"><div class="grandit"><b>${t("app.x.installer_le_bac_sable", "Installer le bac à sable")}</b><small>${t("app.x.il_passe_par_wsl_le", "Il passe par WSL, le Linux intégré à Windows. 1. Clique « Installer » : Windows demande l'autorisation (il faut un compte administrateur). 2. Attends la fin, puis redémarre le PC. 3. Une fenêtre Ubuntu demande un nom et un mot de passe : choisis-les. 4. Reviens ici. Sur un compte sans droits d'administrateur, Flamou te proposera ensuite d'installer Ubuntu pour toi.")}</small></div>
    <button class="bouton petit" data-action="bac-installer" data-etape="wsl">${t("app.x.installer_2", "Installer")}</button>
    <button class="bouton petit" data-action="bac-verifier">${t("app.x.reverifier", "Revérifier")}</button></div>`,
  ubuntu: `<div class="rangee repliable"><div class="grandit"><b>${t("app.x.installer_ubuntu_pour_toi", "Installer Ubuntu pour toi")}</b><small>${t("app.x.wsl_est_sur_ce_pc", "WSL est sur ce PC, mais pas encore pour ton compte. Une fenêtre l'installe, sans droits d'administrateur, puis te demande un nom et un mot de passe pour Ubuntu : choisis-les, puis reviens ici.")}</small></div>
    <button class="bouton petit" data-action="bac-installer" data-etape="ubuntu">${t("app.x.installer_2", "Installer")}</button>
    <button class="bouton petit" data-action="bac-verifier">${t("app.x.reverifier", "Revérifier")}</button></div>`,
  bubblewrap: `<div class="rangee repliable"><div class="grandit"><b>${t("app.x.terminer_le_bac_sable", "Terminer le bac à sable")}</b><small>${t("app.x.wsl_est_la_il_manque", "WSL est là ; il manque un petit programme dans Ubuntu. Une fenêtre s'ouvre et l'installe, sans mot de passe.")}</small></div>
    <button class="bouton petit" data-action="bac-installer" data-etape="bubblewrap">${t("app.x.terminer", "Terminer")}</button>
    <button class="bouton petit" data-action="bac-verifier">${t("app.x.reverifier", "Revérifier")}</button></div>`,
};
const reglerBac = (agent, quoi, valeur) => api("/api/permissions/bac", { methode: "POST", corps: { agent, quoi, valeur } });

async function vuePermissions() {
  titre(t("app.sec.permissions", "Permissions et comptes"));
  await chargerAgents();
  const [p, { applications }] = await Promise.all([api("/api/permissions"), api("/api/applications")]);
  // Un bloc par agent : une rangée par genre d'accès, des pastilles qu'on allume ou éteint.
  const agents = p.agents.map((a) => `<div class="groupe-reglages verre"><div class="rangee repliable tete-agent">${av("agent:" + a.id, 34)}
      <div class="grandit"><b>${esc(nomAgentAffiche(a.id, a.nom))}</b></div>${segmentAutonomie(a.id, a.autonomie)}</div>
      ${lanceDesCommandes(a) ? rangeesBac(a, p.autonomie.tout_le_pc) : ""}
      ${Object.entries(GENRES_ACCES).map(([g, lib]) => (a.acces[g] || []).length ? `<div class="rangee"><div class="grandit"><small>${lib}</small></div>
        <div class="puces-acces">${a.acces[g].map((x) => `<label class="puce-acces"><input type="checkbox" data-agent="${a.id}"
          data-genre="${g}" data-nom="${esc(x.nom)}"${x.acces ? " checked" : ""}><span>${esc(x.libelle || x.nom)}</span></label>`).join("")}</div></div>` : "").join("")}
      ${a.regles.map((r) => `<div class="rangee"><div class="grandit"><small>${t("app.x.toujours_autorise", "Toujours autorisé :")} <b>${esc(r.outil)}</b></small></div>
        <button class="bouton petit danger" data-action="retirer-regle" data-n="${r.id}">${t("app.appareils.retirer", "Retirer")}</button></div>`).join("")}</div>`).join("");
  const comptes = p.comptes.length ? `<div class="groupe-reglages verre">${p.comptes.map((c) => `<div class="rangee"><span class="ico-section">${ico("enveloppe", 15)}</span>
      <div class="grandit"><b>${esc(c.nom)}</b><small>${esc(c.adresse || t("app.x.adresse_inconnue", "adresse inconnue"))}</small></div>
      <span class="puce ${c.connecte ? "ok" : "ko"}">${c.connecte ? t("app.x.connecte", "connecté") : t("app.x.reconnecter", "à reconnecter")}</span></div>`).join("")}</div>
      ${p.comptes.some((c) => !c.connecte) ? `<p class="note"><a href="#/connexions">${t("app.x.reconnecter_un_compte", "Reconnecter un compte")}</a></p>` : ""}`
    : `<p class="note">${t("app.x.aucun_compte", "Aucun compte.")}</p>`;
  const secrets = `<div class="groupe-reglages verre">${p.secrets.map((k) => `<div class="rangee"><span class="ico-section">${ico("cadenas", 15)}</span><div class="grandit"><b>${esc(k)}</b></div>
      <button class="bouton petit danger" data-action="secret-retirer" data-cle="${esc(k)}">${t("app.appareils.retirer", "Retirer")}</button></div>`).join("")}
    <form class="rangee" id="form-secret" autocomplete="off"><input type="text" name="cle" placeholder="${t("app.x.nom_ex_google_client_secret", "Nom (ex. google:client_secret)")}">
      <input type="password" name="valeur" placeholder="${t("app.x.valeur", "Valeur")}" autocomplete="new-password"><button class="bouton principal">${t("app.x.ranger", "Ranger")}</button></form></div>`;
  // Chaque application : ses outils, donnés en direct aux agents (« direct ») et ceux qui demandent ton accord.
  const apps = applications.map((x) => `<div class="groupe-reglages verre appli"><div class="rangee"><span class="ico-section">${ico("puce", 15)}</span>
      <div class="grandit"><b>${esc(x.nom[0].toUpperCase() + x.nom.slice(1))}</b><small>${esc(x.description)}</small></div>
      <span class="puce ${x.ouverte ? "ok" : "ko"}">${x.ouverte ? "ouverte" : t("app.x.fermee", "fermée")}</span></div>
    ${x.ouverte ? `<details><summary class="rangee"><small>${t("app.x.outils_en_direct_avec_ton", "{a} outils · {b} en direct · {c} avec ton accord", { a: x.outils.length, b: x.outils.filter((o) => o.direct).length, c: x.outils.filter((o) => o.accord).length })}</small></summary>
      ${x.outils.map((o) => `<div class="rangee outil-appli"><div class="grandit"><b>${esc(o.nom)}</b><small>${esc(o.description)}</small></div>
        <label class="puce-acces" title="${t("app.x.donne_tel_quel_aux_agents", "Donné tel quel aux agents ({a}_{b}) : plus fiable pour un petit modèle", { a: esc(x.prefixe), b: esc(o.nom) })}">
          <input type="checkbox" data-appli="${esc(x.nom)}" data-outil="${esc(o.nom)}" data-quoi="direct"${o.direct ? " checked" : ""}><span>${t("app.x.direct", "direct")}</span></label>
        <label class="puce-acces" title="${o.accord_impose ? t("app.x.toujours_soumis_ton_accord_envoi", "Toujours soumis à ton accord (envoi, suppression…)") : t("app.x.une_carte_te_demande_ton", "Une carte te demande ton accord avant")}">
          <input type="checkbox" data-appli="${esc(x.nom)}" data-outil="${esc(o.nom)}" data-quoi="accord"${o.accord ? " checked" : ""}${o.accord_impose ? " disabled" : ""}><span>${t("app.x.ton_accord", "ton accord")}</span></label></div>`).join("")}</details>`
      : `<div class="rangee"><small>${t("app.x.ouvre_application_pour_regler_ses", "Ouvre l'application pour régler ses outils.")}</small></div>`}</div>`).join("");
  zone().innerHTML = `<div class="page"><h2>${t("app.x.autonomie", "Autonomie")}</h2>
    <div class="groupe-reglages verre"><div class="rangee repliable"><div class="grandit"><b>${t("app.x.nouveaux_agents", "Nouveaux agents")}</b><small>${t("app.x.se_regle_ensuite_agent_par", "Se règle ensuite agent par agent, ci-dessous.")}</small></div>
      ${segmentAutonomie("", p.autonomie.defaut)}</div></div>
    <p class="note"><b>${t("rc.prudent", "Prudent")}</b> ${t("app.x.chaque_commande_depot_ajoute_ou", ": chaque commande, dépôt ajouté ou demande de fusion attend ton accord.")}
      <b>${t("rc.equilibre", "Équilibré")}</b> ${t("app.x.ses_commandes_partent_seules_tant", ": ses commandes partent seules tant qu'elles restent dans le bac à sable.")}
      <b>${t("rc.autonome", "Autonome")}</b> ${t("app.x.elles_partent_seules_quand_un", ": elles partent seules{a}. Quand un mail, une page ou une pièce jointe est dans la conversation, ton accord est toujours demandé.", { a: p.autonomie.tout_le_pc ? t("app.x.meme_avec_tout_le_pc", ", même avec « Tout le PC »") : "" })}</p>
    <p class="note"><b>${t("app.x.bac_sable", "Bac à sable")}</b> ${t("app.x.les_commandes_un_agent_voient", ": les commandes d'un agent voient leur dossier de travail, la copie de leur projet et les outils installés. Pas tes autres fichiers, ni tes mots de passe, ni tes programmes ouverts. Tu ouvres le reste ci-dessous, agent par agent.")}</p>
    ${p.autonomie.bac_a_sable ? "" : `<p class="note"><b>${t("app.x.bac_sable_indisponible_sur_ce", "Bac à sable indisponible sur ce PC")}</b> ${t("app.x.en_attendant_les_commandes_des", ": {a}. En attendant, les commandes des agents sont refusées{b}.", { a: esc(p.autonomie.raison), b: p.autonomie.tout_le_pc ? t("app.x.sauf_pour_ceux_qui_ont", ", sauf pour ceux qui ont « Tout le PC »") : "" })}</p>
      ${GUIDE_BAC[p.autonomie.manque] ? `<div class="pc-seulement-reglages">${GUIDE_BAC[p.autonomie.manque]}</div>` : ""}`}
    <h2>${t("app.x.acces_des_agents", "Accès des agents")}</h2><p class="note">${t("app.x.allume_une_pastille_pour_donner", "Allume une pastille pour donner l'accès, éteins-la pour le retirer. « Outils » : les familles d'outils que l'agent reçoit ; moins il en a, plus il répond vite.")}</p>
    <div class="grille-acces">${agents}</div>
    ${applications.length ? `<h2>${t("app.x.applications", "Applications")}</h2><p class="note">${t("app.x.direct_outil_est_donne_tel", "« Direct » : l'outil est donné tel quel aux agents qui ont accès à l'application. « Ton accord » : une carte te le demande avant chaque utilisation.")}</p>${apps}` : ""}
    <h2>${t("app.x.comptes", "Comptes")}</h2>${comptes}
    <h2>${t("app.x.trousseau", "Trousseau")}</h2><p class="note">${t("app.x.range_dans_le_trousseau_systeme", "Rangé dans le trousseau système du PC. Les agents ne voient jamais ces valeurs.")}</p>${secrets}</div>`;
  document.querySelectorAll("input[data-appli]").forEach((c) => c.addEventListener("change", async () => {
    try {
      await api(`/api/applications/${encodeURIComponent(c.dataset.appli)}/outils/${encodeURIComponent(c.dataset.outil)}`,
        { methode: "POST", corps: { quoi: c.dataset.quoi, oui: c.checked } });
      toast(`${c.dataset.outil} : ${c.dataset.quoi === "direct" ? (c.checked ? t("app.x.donne_en_direct", "donné en direct") : t("app.x.plus_en_direct", "plus en direct"))
        : (c.checked ? t("app.x.demandera_ton_accord", "demandera ton accord") : t("app.x.ne_demandera_plus_ton_accord", "ne demandera plus ton accord"))}`);
    } catch (er) { c.checked = !c.checked; erreur(er); }
  }));
  document.querySelectorAll("input[data-genre]").forEach((c) => c.addEventListener("change", async () => {
    try {
      await api("/api/permissions", { methode: "POST", corps: { agent: c.dataset.agent, genre: c.dataset.genre, nom: c.dataset.nom, acces: c.checked } });
      toast(`${E.agents[c.dataset.agent]?.nom || c.dataset.agent} : ${c.checked ? t("app.x.acces_donne", "accès donné") : t("app.x.acces_retire", "accès retiré")} (${c.dataset.nom})`);
      if (["code", "systeme"].includes(c.dataset.nom)) vueReglages("permissions");
    } catch (er) { c.checked = !c.checked; erreur(er); }
  }));
  document.querySelectorAll("input[data-bac]").forEach((c) => c.addEventListener("change", async () => {
    const { agent, bac } = c.dataset, qui = E.agents[agent]?.nom || agent, tout = bac === "tout_le_pc";
    if (tout && c.checked && !confirm(`${t("app.x.sortir_du_bac_sable_ses", "{a} : sortir du bac à sable ?\n\nSes commandes auront tous tes droits : lire, modifier ou supprimer tes fichiers, atteindre tes mots de passe et tes programmes ouverts.", { a: qui })}`)) { c.checked = false; return; }
    try {
      await reglerBac(agent, bac, c.checked);
      toast(`${qui} : ${tout ? (c.checked ? t("app.x.tout_le_pc_2", "tout le PC") : t("app.x.dans_le_bac_sable", "dans le bac à sable")) : (c.checked ? t("app.x.internet_permis", "Internet permis") : t("app.x.internet_coupe", "Internet coupé"))}.`);
      if (tout) vueReglages("permissions");
    } catch (er) { c.checked = !c.checked; erreur(er); }
  }));
  document.querySelectorAll("form[data-bac-dossier]").forEach((f) => f.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await reglerBac(f.dataset.bacDossier, "ouvrir", { chemin: f.chemin.value, ecrire: f.ecrire.checked });
      toast(t("app.x.dossier_ouvert_sur_le_pc", "Dossier ouvert sur le PC.")); vueReglages("permissions");
    } catch (er) { erreur(er); }
  }));
  $("#form-secret").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target;
    try {
      // Majuscules et espaces : corrigés ici plutôt que refusés.
      const cle = f.cle.value.trim().toLowerCase().replace(/\s+/g, "-");
      await api("/api/secrets", { methode: "POST", corps: { cle, valeur: f.valeur.value } });
      f.valeur.value = ""; toast(`${t("app.x.range_dans_le_trousseau", "Rangé dans le trousseau : {a}", { a: cle })}`); vuePermissions();
    } catch (er) { erreur(er); }
  });
}

// --- actions (boutons) --------------------------------------------------------------------

const ACTIONS = {
  async "fermer-message"(d) { const fil = E.fil; await api(`/api/fils/${encodeURIComponent(fil)}/messages/${d.id}/fermer`, { methode: "POST" }); retirerMessage(d.id); rafraichirCote(); },
  async "reessayer-message"(d, el) {
    el.disabled = true;
    try { await api(`/api/fils/${encodeURIComponent(E.fil)}/messages/${d.id}/reessayer`, { methode: "POST" }); retirerMessage(d.id); }
    finally { el.disabled = false; }
  },
  fermer: () => $("#modale").close(),
  "medias-agent": (d) => { location.hash = "#/agent/" + d.agent + "/bibliotheque"; },
  "editer-avatar": (d) => editerAvatar(d.id),
  async "fil-rouge"(d) {
    const r = await api(`/api/fils/${encodeURIComponent(d.fil)}/fil-rouge`);
    modale(`<h3 style="margin-top:0">${esc(t("app.panneau.fil_rouge", "Fil rouge"))}</h3><pre>${esc(traduireFilRouge(r.rendu))}</pre>`);
  },
  async "changer-langue"(b) {
    const code = b?.dataset?.lang;
    if (!code || code === langueActuelle()) return;
    await definirLangue(code);
    toast(t("langue.modifiee", "Langue mise à jour."));
  },
  async "petit-modele"(d) {
    if (CI.d?.petit_modele?.choix === d.choix) return;
    const r = await api("/api/ia/petit-modele", { methode: "POST", corps: { choix: d.choix } });
    if (CI.d) CI.d.petit_modele = r;
    dessinerPageIA();
    toast(r.actif ? t("app.ia.petit_toast_oui", "Profil petit modèle en service : dès le prochain message.") : t("app.ia.petit_toast_non", "Profil normal : dès le prochain message."));
  },
  async "presence-bureau"(d) {
    const r = await api("/api/presence-bureau", { methode: "POST", corps: { quand: d.quand } });
    E.inst.presence_bureau = r.presence_bureau;
    router();
  },
  animations() {
    const moins = document.body.classList.toggle("moins-animations");
    try { localStorage.setItem("moins-animations", moins ? "1" : "0"); } catch (e) { /* réglage pour cette session */ }
    router();
  },
  sons() {
    SONS.couper(!SONS.coupe());
    router();
  },
  "avatars-3d"() {
    if (!M3D) return;
    const oui = M3D.regler3D(!M3D.preference3D());
    if (!oui && M3D.preference3D()) toast(t("app.x.cet_appareil_ne_sait_pas", "Cet appareil ne sait pas dessiner en 3D : les avatars restent à plat."));
    router();
  },
  "arret-global"() { $("#arret").click(); setTimeout(router, 800); },
  "ouvrir-panneau"() { if (E.fil && !matchMedia("(min-width: 1200px)").matches) ouvrirPanneau(E.fil, true); },
  "fermer-panneau"() { fermerFeuille(); },
  "voir-masques"() {
    E.voirMasques = !E.voirMasques;
    rendreCote(); rafraichirAccueil();
    if ($("#messages-liste")) $("#messages-liste").innerHTML = listeFils(true);
  },
  chercher() {
    const r = $("#recherche"); r.hidden = !r.hidden;
    if (!r.hidden) $("#filtre").focus(); else { $("#filtre").value = ""; filtrer(); }
  },
  nouveau() {
    modale(`<h3 style="margin-top:0">${t("nav.nouveau", "Nouveau")}</h3><div class="actions menu-nouveau" style="flex-direction:column;align-items:stretch">
      <a class="bouton" href="#/creer-agent" data-action="fermer-modale">${t("app.x.un_agent", "{a} Un agent", { a: ico("personne", 16) })}</a>
      <a class="bouton" href="#/nouveau-salon" data-action="fermer-modale">${t("app.x.un_salon_plusieurs_agents", "{a} Un salon (plusieurs agents)", { a: ico("bulle", 16) })}</a>
      <a class="bouton" href="#/nouvelle-tache" data-action="fermer-modale">${t("app.x.une_tache_confier", "{a} Une tâche à confier", { a: ico("tache", 16) })}</a>
      <a class="bouton" href="#/rappels" data-action="fermer-modale">${ico("cloche", 16)} ${esc(t("app.x.un_rappel", "Un rappel"))}</a>
      <a class="bouton" href="#/routine/" data-action="fermer-modale">${t("app.x.une_routine", "{a} Une routine", { a: ico("horloge", 16) })}</a></div>`);
  },
  "fermer-modale"(d, el) { $("#modale").close(); location.hash = el.getAttribute("href"); },
  mention(d) {
    const z = $("#texte");
    if (!z) return;
    z.value = `${z.value}${z.value && !z.value.endsWith(" ") ? " " : ""}@${d.id} `; z.focus();
  },
  async anciens() {
    const premier = E.messages[0];
    if (!premier) return;
    const r = await api(`/api/fils/${encodeURIComponent(E.fil)}/messages?avant=${premier.id}`);
    E.messages = [...r.messages, ...E.messages];
    const z = $("#messages"), h = z.scrollHeight;
    $(".plus-anciens")?.remove();
    z.insertAdjacentHTML("afterbegin", (r.messages.length >= 60 ? `<button class="bouton petit plus-anciens" data-action="anciens">${esc(t("app.fil.plus_anciens", "Messages plus anciens"))}</button>` : "") + rendreMessages(r.messages));
    z.scrollTop = z.scrollHeight - h;
  },
  async "etat-agent"(d) { await api(`/api/agents/${d.id}/etat`, { methode: "POST", corps: { etat: d.etat } }); vueAgent(d.id); },
  async sauvegarder(d, el) {
    el.disabled = true;
    try { await api("/api/sauvegardes", { methode: "POST" }); toast(t("app.x.sauvegarde_faite", "Sauvegarde faite.")); } finally { el.disabled = false; }
    vueReglages("sauvegarde");
  },
  async "retirer-sauvegarde"(d) {
    if (!confirm(t("app.x.supprimer_cette_sauvegarde_elle_ne", "Supprimer cette sauvegarde ? Elle ne sera pas récupérable."))) return;
    await api(`/api/sauvegardes/${encodeURIComponent(d.nom)}`, { methode: "DELETE" }); vueReglages("sauvegarde");
  },
  async restaurer(d) {
    if (!confirm(t("app.x.remplacer_les_donnees_actuelles_sur", "Remplacer les données actuelles sur le PC par cette sauvegarde ?\n\nCe qui est arrivé depuis sort de {{PRODUIT}}, mais une sauvegarde en est faite juste avant. {{PRODUIT}} redémarre sur le PC."))) return;
    attendreRelance(await avecEmpreinte(() => api(`/api/sauvegardes/${encodeURIComponent(d.nom)}/restaurer`, { methode: "POST" })));
  },
  async "tout-effacer"() {
    const mot = prompt(t("app.x.tout_effacer_sur_le_pc", "Tout effacer sur le PC, pour toujours : conversations, mémoire, agents, réglages, mots de passe et sauvegardes de ce PC.\n\nÉcris EFFACER pour confirmer :"));
    if (mot === null) return;
    attendreRelance(await avecEmpreinte(() => api("/api/tout-effacer", { methode: "POST", corps: { confirmation: mot.trim() } })));
  },
  async "app-demarrage"(d, el) {
    const actif = !!d.actif;
    await api("/api/application/demarrage", { methode: "POST", corps: { actif } });
    el.outerHTML = interrupteur(actif, "app-demarrage", `data-actif="${actif ? "" : "1"}"`);      // sans remonter en haut de la page
  },
  async "app-raccourci"(d, el) {
    const actif = (await api("/api/application/raccourci", { methode: "POST", corps: { actif: !!d.actif } })).raccourci === true;
    el.outerHTML = interrupteur(actif, "app-raccourci", `data-actif="${actif ? "" : "1"}"`);
  },
  async "app-quitter"() {
    await api("/api/application/quitter", { methode: "POST" });
    $("#vue").innerHTML = `<div class="page"><div class="etat-vide"><b>${t("app.x.est_arrete", "{{PRODUIT}} est arrêté.")}</b><span>${t("app.x.rouvre_le_depuis_le_menu", "Rouvre-le depuis le menu de ton PC.")}</span></div></div>`;
  },
  "app-desinstaller"() {
    modale(`<h3 style="margin-top:0">${t("app.x.desinstaller", "Désinstaller {{PRODUIT}}")}</h3>
      <p>${t("app.x.application_et_ses_raccourcis_partent", "L'application et ses raccourcis partent de ce PC. Tes conversations, ta mémoire et tes modèles restent : si tu réinstalles {{PRODUIT}}, tu retrouves tout.")}</p>
      <label style="display:flex;gap:10px;align-items:flex-start;cursor:pointer"><input type="checkbox" id="app-tout" style="margin-top:4px">
        <span><b>${t("app.x.effacer_aussi_mes_donnees", "Effacer aussi mes données")}</b><br><small class="doux">${t("app.x.conversations_memoire_agents_modeles_sauvega", "Conversations, mémoire, agents, modèles, sauvegardes et mots de passe : rien n'est récupérable.")}</small></span></label>
      <div class="actions"><button class="bouton danger" data-action="app-desinstaller-oui">${t("app.profil.desinstaller", "Désinstaller")}</button></div>`);
  },
  async "app-desinstaller-oui"() {
    const tout = $("#app-tout").checked;
    const confirmation = tout ? (prompt(t("app.x.toutes_tes_donnees_vont_etre", "Toutes tes données vont être effacées, pour toujours.\n\nÉcris EFFACER pour confirmer :")) || "").trim() : "";
    if (tout && !confirmation) return;
    await avecEmpreinte(() => api("/api/application/desinstaller", { methode: "POST", corps: { tout, confirmation } }));
    $("#modale").close();
  },
  "moi-modifier"() { modale(formulaireMoi(E.moi.utilisateur, false)); },
  async "moi-enregistrer"() {
    const corps = { nom: $("#moi-nom").value.trim(), adresse: $("#moi-adresse").value, pronoms: $("#moi-pronoms").value.trim() };
    if (!corps.nom) { $("#moi-nom").focus(); throw new Error(t("app.x.ecris_un_nom_ou_un", "Écris un nom ou un surnom.")); }
    E.moi.utilisateur = await api("/api/utilisateur", { methode: "POST", corps });
    $("#modale").close(); montrerMoi(); router();
  },
  async autonomie(d, el) {
    if (el.classList.contains("actif")) return;
    const qui = d.agent ? E.agents[d.agent]?.nom || d.agent : t("app.x.les_nouveaux_agents", "Les nouveaux agents");
    if (d.niveau === "autonome" && !confirm(`${t("app.x.lancer_des_commandes_sans_ton", "{a} : lancer des commandes sans ton accord, même hors du bac à sable si tu lui donnes « Tout le PC » ?", { a: qui })}`)) return;
    await api("/api/permissions/autonomie", { methode: "POST", corps: { agent: d.agent || null, niveau: d.niveau } });
    toast(`${qui} : ${AUTONOMIES[d.niveau].toLowerCase()}.`); vueReglages("permissions");
  },
  async "bac-ouvrir"(d) { await reglerBac(d.agent, "ouvrir", { chemin: d.chemin, ecrire: false }); toast(t("app.x.dossier_ouvert_sur_le_pc", "Dossier ouvert sur le PC.")); vueReglages("permissions"); },
  async "bac-fermer"(d) { await reglerBac(d.agent, "fermer", d.chemin); toast(t("app.x.dossier_retire", "Dossier retiré.")); vueReglages("permissions"); },
  async "bac-installer"(d) {
    try { const r = await api("/api/permissions/bac/installer", { methode: "POST", corps: { etape: d.etape } }); toast(r.suite); }
    catch (e) { toast(e.message || String(e)); }
  },
  async "bac-verifier"() {
    const e = await api("/api/permissions/bac/verifier", { methode: "POST" });
    toast(e.pret ? t("app.x.le_bac_sable_est_pret", "Le bac à sable est prêt.") : `${t("app.x.pas_encore", "Pas encore : {a}", { a: e.raison })}`); vueReglages("permissions");
  },
  async "bac-oublier"(d) { await reglerBac(d.agent, "oublier", d.chemin); vueReglages("permissions"); },
  async "retirer-externe"(d) {
    if (!confirm(t("app.x.retirer_le_contenu_externe_les", "Retirer le contenu externe ?\n\nLes agents de cette conversation oublient ce qu'ils ont lu dehors (mail, page, pièce jointe) et ce qu'ils en ont dit. Tes messages restent. Les commandes repassent sans ton accord."))) return;
    await api(`/api/fils/${encodeURIComponent(d.fil || E.fil)}/contenu-externe/retirer`, { methode: "POST" });
    toast(t("app.x.contenu_externe_retire", "Contenu externe retiré."));
  },
  async confirmer(d) {
    await api(`/api/souvenirs/${d.id}/confirmer`, { methode: "POST" }); toast(t("app.x.confirme", "Confirmé.")); router();
  },
  "memoire-perimes"(d) { vueMemoire(d.id, d.perimes === "1"); },
  async corriger(d) {
    const texte = prompt(t("app.x.nouveau_texte_ancien_sera_garde", "Nouveau texte (l'ancien sera gardé, marqué périmé) :"), d.texte);
    if (!texte || texte === d.texte) return;
    await api(`/api/souvenirs/${d.id}`, { methode: "PUT", corps: { texte } }); toast(t("app.x.corrige", "Corrigé.")); router();
  },
  async oublier(d) {
    if (!confirm(`${t("app.x.oublier_ce_souvenir", "Oublier ce souvenir ?\n\n« {a} »", { a: d.texte })}`)) return;
    await api(`/api/souvenirs/${d.id}`, { methode: "DELETE" }); toast(t("app.x.oublie", "Oublié.")); router();
  },
  async relancer(d) {
    const consigne = prompt(t("app.x.consigne_pour_la_relance_facultatif", "Consigne pour la relance (facultatif) :"), "") ?? null;
    if (consigne === null) return;
    await api(`/api/taches/${d.n}/relancer`, { methode: "POST", corps: { consigne } }); toast(`${t("app.x.relancee", "T-{a} relancée.", { a: d.n })}`); router();
  },
  async "annuler-tache"(d) {
    if (!confirm(`${t("app.x.annuler_la_tache", "Annuler la tâche T-{a} ?", { a: d.n })}`)) return;
    await api(`/api/taches/${d.n}/annuler`, { methode: "POST" }); toast(`${t("app.x.annulee", "T-{a} annulée.", { a: d.n })}`); router();
  },
  async lecon(d) { await api(`/api/lecons/${d.id}`, { methode: "POST", corps: { decision: d.decision } }); toast(d.decision === "valider" ? t("app.x.lecon_validee", "Leçon validée.") : t("app.x.lecon_refusee", "Leçon refusée.")); router(); },
  async revoquer(d) {
    if (!confirm(t("app.x.retirer_acces_de_cet_appareil", "Retirer l'accès de cet appareil ? Il devra être appairé de nouveau."))) return;
    await api(`/api/appareils/${d.n}`, { methode: "DELETE" }); router();
  },
  async appairer() {
    await afficherQrAppareil($("#qr"), $("#nom-appareil").value);
  },
  async "wifi-fermer"() {
    if (!confirm(t("app.qr.fermer_wifi_sur", "Fermer l'accès par le Wi-Fi ? Les téléphones qui passent par lui ne pourront plus ouvrir {{PRODUIT}} avant que tu affiches un nouveau QR code."))) return;
    await api("/api/acces-telephone", { methode: "POST", corps: { reseau: "wifi", ouvert: false } }); router();
  },
  async "routine-lancer"(d) { await api(`/api/routines/${d.nom}/lancer`, { methode: "POST", corps: {} }); toast(`${t("app.x.routine_lancee_2", "Routine {a} lancée.", { a: d.nom })}`); },
  async "routine-actif"(d) { await api(`/api/routines/${d.nom}/actif`, { methode: "POST", corps: { actif: !!d.actif } }); router(); },
  async "routine-retirer"(d) {
    if (!confirm(`${t("app.x.retirer_la_routine", "Retirer la routine {a} ?", { a: d.nom })}`)) return;
    await api(`/api/routines/${d.nom}`, { methode: "DELETE" }); toast(t("app.x.retiree", "Retirée.")); location.hash = "#/routines";
  },
  joindre() { $("#fichier-joint")?.click(); },
  async main(d) {
    const r = await api(`/api/direct/${d.onglet}/main`, { methode: "POST", corps: { prendre: !!d.prendre, agent: d.agent || null } });
    toast(d.prendre ? (r.agent ? t("app.x.toi_agent_est_en_pause", "À toi : l'agent est en pause, l'onglet est au premier plan dans Chrome.") : t("app.x.onglet_au_premier_plan_dans", "Onglet au premier plan dans Chrome."))
      : t("app.x.agent_reprend_son_travail", "L'agent reprend son travail."));
    router();
  },
  async "import-un"(d) {
    const t = document.querySelector(`[data-texte="${d.id}"]`);
    await api("/api/import/decider", { methode: "POST", corps: { ids: [d.id], etat: d.etat, textes: t ? { [d.id]: t.value } : {} } });
    document.querySelector(`[data-import="${d.id}"]`)?.remove();
  },
  async "import-tout"(d) {
    const ids = [...document.querySelectorAll("[data-import]")].map((x) => x.dataset.import);
    if (!confirm(`${t("app.x.les_souvenirs_affiches", "{a} les {b} souvenirs affichés ?", { a: d.etat === "validee" ? t("decider.garder", "Garder") : t("decider.refuser", "Refuser"), b: ids.length })}`)) return;
    const textes = Object.fromEntries(ids.map((i) => [i, document.querySelector(`[data-texte="${i}"]`).value]));
    const r = await api("/api/import/decider", { methode: "POST", corps: { ids, etat: d.etat, textes } });
    toast(`${t("app.x.souvenir_2", "{a} souvenir(s) {b}.", { a: r.decides, b: d.etat === "validee" ? t("app.x.garde", "gardé(s)") : t("app.x.refuse", "refusé(s)") })}`); vueCartes();
  },
  async "import-envoyer"() {
    const f = $("#fichier-import").files[0];
    if (!f) { toast(t("app.x.choisis_abord_un_fichier", "Choisis d'abord un fichier.")); return; }
    toast(`${t("app.x.envoi_de", "Envoi de {a}…", { a: f.name })}`);
    const r = await fetch("/api/import", { method: "POST", credentials: "same-origin", body: f,
      headers: { "X-Guilde": "1", "X-Nom-Fichier": f.name, "Content-Type": "application/octet-stream" } });
    const d = await r.json();
    if (!r.ok) { erreur(new Error(d.erreur || r.status)); return; }
    $("#resultat-import").textContent = d.travail
      ? `${t("app.x.export_messages_de_toi_le", "Export {a} : {b} messages de toi. Le modèle local les lit en tâche de fond ({c} morceaux) ; tu seras prévenu.", { a: d.origine, b: d.messages, c: d.morceaux })}`
      : `${t("app.x.fait_propose_va_dans_decider", "{a} fait(s) proposé(s) : va dans « À décider ».", { a: d.proposes })}`;
  },
  lire(d) { lireAVoixHaute(d.id); },
  copier(d, el) { copierMessage(d.id, el); },
  "ouvrir-reactions"(d, el) { ouvrirSelecteurReactions(d.id, el); },
  reagir(d) { basculerReaction(d.id, d.emoji); },
  async dicter(_d, el) {
    const bouton = el || document.querySelector(".micro");
    if (DICT.actif() || ((await etatVoix()).dictee_direct && DICT.supporte())) DICT.bascule();
    else dicter(bouton);                  // sans dictée en direct (ou navigateur trop ancien) : l'ancienne dictée, transcrite à la fin
  },
  "dicter-annuler"() { DICT.annuler(); },
  "mains-libres"() {
    const f = E.filInfo;
    if (ML.actif()) { ML.quitter(); return; }
    speechSynthesis?.cancel(); VOIX.audio?.pause();
    ML.demarrer({ fil: f.id, agent: f.id.replace(/^prive:/, ""), nom: nomFil(f) });
  },
  "lecture-auto"() {
    VOIX.auto = !VOIX.auto;
    try { localStorage.setItem("lecture-auto", VOIX.auto ? "1" : "0"); } catch (e) { /* pas de stockage : réglage pour cette session */ }
    toast(VOIX.auto ? t("app.x.les_reponses_seront_lues_voix", "Les réponses seront lues à voix haute.") : t("app.x.lecture_automatique_coupee", "Lecture automatique coupée."));
    if (!VOIX.auto) { speechSynthesis?.cancel(); VOIX.audio?.pause(); }
    if (E.fil) ouvrirPanneau(E.fil, document.body.classList.contains("feuille-ouverte")); else router();
  },
  async "competence-supprimer"(d) {
    if (!confirm(`${t("app.x.supprimer_la_competence", "Supprimer la compétence /{a} ?", { a: d.nom })}`)) return;
    await api(`/api/competences/${encodeURIComponent(d.nom)}`, { methode: "DELETE" }); toast(t("app.x.supprimee", "Supprimée.")); location.hash = "#/competences";
  },
  async "secret-retirer"(d) {
    if (!confirm(`${t("app.x.retirer_du_trousseau", "Retirer {a} du trousseau ?", { a: d.cle })}`)) return;
    await api(`/api/secrets/${encodeURIComponent(d.cle)}`, { methode: "DELETE" }); toast(t("app.x.retire", "Retiré.")); router();
  },
  async "retirer-regle"(d) { await api(`/api/regles/${d.n}`, { methode: "DELETE" }); router(); },
  async notifications() { await activerPush(); toast(t("app.x.notifications_activees", "Notifications activées.")); router(); },
  async "claude-defaut"(d) {
    if (d.defaut === "auto" && !confirm(`${t("app.x.auto_pour_toutes_les_conversations", "Auto pour toutes les conversations sans choix ?\n\nQuand {a} est arrêté ou en erreur, Claude répond à sa place : ces messages partent chez Anthropic.", { a: nomLocal() })}`)) return;
    await api("/api/claude", { methode: "POST", corps: { par_defaut: d.defaut } });
    router();
  },
  async "claude-actif"(d) {
    if (d.actif && !confirm(t("app.x.activer_claude_il_ne_repondra", "Activer Claude ?\n\nIl ne répondra que dans les conversations où tu le choisis. Les messages de ces conversations partent chez Anthropic."))) return;
    await api("/api/claude", { methode: "POST", corps: { actif: !!d.actif } });
    router();
  },
  async "mode-local"(d) {
    const texte = d.mode === "grand"
      ? `${t("app.x.passer_en_grand_contexte_131", "Passer {a} en grand contexte (131 072 tokens) ?\n\nPour tous les agents. {b} ne verra plus les images : le petit modèle prend le relais, plus lent. Coupure d'environ 7 s.", { a: nomLocal(), b: nomLocal() })}`
      : t("app.x.revenir_au_mode_normal_65", "Revenir au mode normal (65 536 tokens, vision) ?\n\nPour tous les agents. Coupure d'environ 7 s.");
    if (!confirm(texte)) return;
    await api("/api/ia/mode", { methode: "POST", corps: { mode: d.mode } });
    E.inst.mode = { ...(E.inst.mode || {}), bascule: d.mode };
    toast(`${t("app.x.change_de_mode", "{a} change de mode…", { a: nomLocal() })}`);
    router();
  },
  async "push-essai"() { const r = await api("/api/push/essai", { methode: "POST" }); toast(r.envoyes ? t("app.x.essai_envoye", "Essai envoyé.") : t("app.x.aucun_envoi_reussi", "Aucun envoi réussi.")); },
  async "push-couper"() {
    const reg = await navigator.serviceWorker.ready;
    await (await reg.pushManager.getSubscription())?.unsubscribe();
    await api("/api/push", { methode: "DELETE" }); toast(t("app.x.notifications_coupees", "Notifications coupées.")); router();
  },
  async "cle-creer"() { await creerCle(); toast(t("app.x.empreinte_activee", "Empreinte activée.")); router(); },
  async verrouiller() { await api("/api/cle/verrouiller", { methode: "POST" }); location.reload(); },
  async "cle-retirer"() {
    if (!confirm(t("app.x.retirer_empreinte_de_cet_appareil", "Retirer l'empreinte de cet appareil ? Il restera appairé, sans verrouillage."))) return;
    await api("/api/cle", { methode: "DELETE" }); toast(t("app.x.empreinte_retiree", "Empreinte retirée.")); router();
  },
};

// --- Identité d'un agent : ce qui fait sa personnalité (fiche + ce qu'il a appris), son savoir, son carnet ------

const RUBRIQUES_ID = {
  personnalite: { nom: t("app.x.personnalite", "Personnalité"), ico: "etincelle", aide: t("app.x.caractere_ton_style", "Caractère, ton, style"), exemple: t("app.x.un_trait_de_caractere", "un trait de caractère") },
  metier: { nom: t("app.x.metier", "Métier"), ico: "diplome", aide: t("app.x.specialite_mission_limites", "Spécialité, mission, limites"), exemple: t("app.x.une_specialite_ou_une_limite", "une spécialité ou une limite") },
  methode: { nom: t("app.x.facon_de_travailler", "Façon de travailler"), ico: "engrenage", aide: t("app.x.ses_methodes_apprises_avec_le", "Ses méthodes, apprises avec le temps"), exemple: t("app.x.une_methode_de_travail", "une méthode de travail") },
  relation: { nom: t("app.x.relation_avec_toi", "Relation avec toi"), ico: "personne", aide: t("app.x.ce_que_tu_attends_de", "Ce que tu attends de lui"), exemple: t("app.x.ce_que_tu_attends_de_2", "ce que tu attends de lui") },
};
const COULEUR_RUBRIQUE = { personnalite: "violet", metier: "bleu", methode: "vert", relation: "rouge" };

function htmlRetour(x, defauts) {
  const nom = esc(agentDe(x.agent)?.nom || x.agent);
  return `<div class="carte retour dec-carte" data-id="${x.id}">
    ${DEC.entete({ agent: x.agent, icone: "imprimante", genre: t("app.x.impression", "Impression"), date: x.cree_le, ou: x.projet ? `${t("app.x.projet", "Projet {a}", { a: esc(x.projet) })}` : "",
      phrase: `<b>${nom}</b> ${t("app.x.attend_ton_retour_sur", "attend ton retour sur « {a} »", { a: esc(x.piece) })}` })}
    <div>
      <details class="retour-reglages"><summary>${t("app.x.reglages_qu_il_choisis", "Réglages qu'il a choisis")}</summary><pre>${esc(x.reglages)}</pre></details>
      ${x.code ? `<label class="retour-garder"><input type="checkbox" checked> ${t("app.x.si_elle_est_reussie_la", "Si elle est réussie, la garder comme pièce modèle (le Modeleur partira d'elle pour des pièces semblables)")}</label>` : ""}</div>
    <div class="actions"><button class="bouton principal" data-action="retour" data-id="${x.id}" data-v="reussie">${t("app.x.reussie", "Réussie")}</button>
      <button class="bouton" data-action="retour-detail" data-id="${x.id}" data-v="defauts">${t("app.x.avec_des_defauts", "Avec des défauts")}</button>
      <button class="bouton" data-action="retour-detail" data-id="${x.id}" data-v="ratee">${t("app.x.ratee", "Ratée")}</button>
      <button class="bouton" data-action="retour" data-id="${x.id}" data-v="pas_imprimee">${t("app.x.pas_imprimee", "Pas imprimée")}</button></div>
    <div class="retour-detail" hidden>
      <div class="doux">${t("app.x.qu_est_ce_qui_allait", "Qu'est-ce qui n'allait pas ?")}</div>
      <div class="puces">${Object.entries(defauts).map(([k, v]) => `<button type="button" class="puce defaut" data-action="retour-defaut" data-d="${k}" aria-pressed="false">${esc(v)}</button>`).join("")}</div>
      <textarea rows="2" class="retour-note" placeholder="${t("app.x.une_remarque_facultatif_ex_le", "Une remarque ? (facultatif) ex. : le haut a un peu fondu")}" maxlength="500"></textarea>
      <div class="actions"><button class="bouton principal" data-action="retour" data-id="${x.id}" data-v="">${t("app.dec.envoyer", "Envoyer")}</button></div></div></div>`;
}

function htmlProposition(l, avecAgent = true) {
  const r = RUBRIQUES_ID[l.rubrique] || RUBRIQUES_ID.methode, nom = esc(agentDe(l.agent)?.nom || l.agent);
  const tete = avecAgent ? DEC.entete({ agent: l.agent, icone: r.ico, genre: r.nom, date: l.cree_le,
    phrase: `<b>${nom}</b> ${t("app.x.appris_quelque_chose", "a appris quelque chose{a}", { a: l.equipe ? t("app.x.qui_vaudrait_pour_toute_equipe", " qui vaudrait pour toute l'équipe") : "" })}` }) : "";
  return `<div class="carte proposition${avecAgent ? " dec-carte" : ""}" data-id="${l.id}">${tete}
    <div class="ligne"><div class="grandit">
      ${avecAgent ? "" : `<div class="prop-tete"><span class="chip ${COULEUR_RUBRIQUE[l.rubrique] || "vert"}">${ico(r.ico, 12)} ${r.nom}</span>
        ${l.equipe ? `<span class="chip bleu">${t("app.x.propose_pour_toute_equipe", "proposé pour toute l’équipe")}</span>` : ""}<span class="doux">${heure(l.cree_le)}</span></div>`}
      <textarea class="prop-texte" rows="${Math.min(7, Math.ceil(l.texte.length / 95) + 1)}" aria-label="${t("app.x.texte_de_ajout_modifiable", "Texte de l'ajout (modifiable)")}">${esc(l.texte)}</textarea>
      ${l.pourquoi ? `<div class="doux prop-pourquoi">${ico("bulle", 12)} ${esc(l.pourquoi)}</div>` : ""}</div></div>
    <div class="actions"><button class="bouton ${l.equipe ? "" : "principal"}" data-action="ajout-decider" data-id="${l.id}" data-pour="agent">${t("app.x.valider_pour", "Valider pour {a}", { a: nom })}</button>
      <button class="bouton ${l.equipe ? "principal" : ""}" data-action="ajout-decider" data-id="${l.id}" data-pour="equipe">${t("app.x.pour_toute_equipe", "Pour toute l'équipe")}</button>
      <button class="bouton danger" data-action="ajout-decider" data-id="${l.id}" data-pour="refuser">${t("decider.refuser", "Refuser")}</button></div></div>`;
}

async function vueIdentite(id) {
  await chargerAgents();
  const a = E.agents[id], equipe = id === "equipe";
  titre(equipe ? t("app.x.toute_equipe", "Toute l'équipe") : `${t("app.x.identite_de", "Identité de {a}", { a: a ? a.nom : id })}`);
  const d = await api(`/api/agents/${encodeURIComponent(id)}/identite`);
  const ligne = (x, qui) => `<div class="rangee trait-id"><div class="grandit">${esc(x.texte)}<small>${x.source === "utilisateur" ? t("app.x.valide_par_toi", "validé par toi") : t("app.x.ajoute_par", "ajouté par {{PRODUIT}}")} · ${quand(x.cree_le)}</small></div>
    <button class="rond petit-rond" data-action="id-retirer" data-agent="${esc(qui)}" data-id="${x.id}" aria-label="${t("app.appareils.retirer", "Retirer")}" title="${t("app.appareils.retirer", "Retirer")}">${ico("croix", 13)}</button></div>`;
  const rubrique = (k) => {
    const r = RUBRIQUES_ID[k], xs = equipe ? d.equipe.filter((x) => x.rubrique === k) : d.propre[k];
    return `<div class="groupe-reglages verre rubrique-id"><div class="rangee entete-rubrique"><span class="ico-section">${ico(r.ico, 15)}</span>
        <div class="grandit"><b>${r.nom}</b><small>${r.aide}</small></div></div>
      ${xs.map((x) => ligne(x, id)).join("") || `<div class="rangee vide-rubrique"><small>${equipe ? t("app.x.rien_pour_toute_equipe", "Rien pour toute l'équipe.") : t("app.x.rien_appris_pour_instant_sa", "Rien d'appris pour l'instant : sa fiche suffit.")}</small></div>`}
      <form class="rangee ajout-id" data-agent="${esc(id)}" data-rubrique="${k}"><input type="text" placeholder="${t("app.x.ajouter", "Ajouter {a}…", { a: r.exemple })}" maxlength="300">
        <button class="bouton petit" type="submit">${t("app.x.ajouter_2", "Ajouter")}</button></form></div>`;
  };
  const exp = equipe ? [] : d.propre.experience;
  let h = `<div class="page identite">`;
  if (!equipe) h += `<div class="hero-profil verre">${a ? avatar(a, etatDe(id), 64) : ""}<div class="grandit"><h1>${esc(a?.nom || id)}</h1>
      <p>${t("app.x.sa_fiche_ecrite_par_toi", "Sa fiche (écrite par toi) et ce qu'il a appris avec toi forment son identité. Elle est la même quel que soit le modèle qui répond, et ses collègues peuvent la lire. Rien n'y entre sans ton accord, sauf son expérience.")}</p>
      <div class="puces"><a class="puce" href="#/agent/${esc(id)}">${t("app.x.sa_fiche", "{a} Sa fiche", { a: ico("document", 13) })}</a><a class="puce" href="#/identite/equipe">${t("app.x.ce_qui_vaut_pour_toute", "{a} Ce qui vaut pour toute l'équipe", { a: ico("personne", 13) })}</a></div></div></div>`;
  else h += `<p class="note" style="margin-top:0">${t("app.x.ce_qui_est_ici_vaut", "Ce qui est ici vaut pour tous les agents : chacun le reçoit avec sa propre identité.")}</p>`;
  if (d.propositions.length) h += `<h2>${t("app.x.ajouts_proposes", "{a} Ajouts proposés", { a: ico("main", 16) })} <span class="compte">${d.propositions.length}</span></h2>${d.propositions.map((l) => htmlProposition(l, equipe)).join("")}`;
  h += `<h2>${equipe ? t("app.x.pour_toute_equipe", "Pour toute l'équipe") : t("app.panneau.qui_il_est", "Qui il est")}</h2><div class="grille-identite">${Object.keys(RUBRIQUES_ID).map(rubrique).join("")}</div>`;
  if (!equipe) {
    h += `<h2>${t("app.x.experience", "{a} Expérience", { a: ico("courbe", 16) })} <span class="compte">${exp.length}</span></h2><div class="groupe-reglages verre">${exp.slice().reverse().slice(0, 12).map((x) =>
      `<div class="rangee"><span class="ico-section">${ico("tache", 14)}</span><div class="grandit">${esc(x.texte)}</div></div>`).join("")
      || `<div class="rangee"><small class="doux">${t("app.x.chaque_tache_qu_il_mene", "Chaque tâche qu'il mène à bien s'ajoute ici toute seule.")}</small></div>`}</div>`;
    h += `<div class="deux-colonnes"><div><h2>${t("app.x.savoir_de_metier", "{a} Savoir de métier", { a: ico("memoire", 16) })} <span class="compte">${d.savoir.length}</span></h2>
      <div class="groupe-reglages verre">${d.savoir.slice(-12).reverse().map((s) => `<div class="rangee"><div class="grandit">${esc(s.texte)}<small>${esc(typeSouvenir(s.type))} · ${quand(s.cree_le)}</small></div></div>`).join("")
        || `<div class="rangee"><small class="doux">${t("app.x.ce_qu_il_apprend_de", "Ce qu'il apprend de durable sur son métier. Ses collègues peuvent le consulter.")}</small></div>`}
        <a class="rangee lien-rangee" href="#/memoire/${esc(id)}">${t("app.x.toute_sa_memoire", "Toute sa mémoire")}<span class="fl">›</span></a></div></div>
      <div><h2>${t("app.x.carnet_de_notes", "{a} Carnet de notes", { a: ico("texte", 16) })} <span class="compte">${d.carnet.length}</span></h2>
      <div class="groupe-reglages verre">${d.carnet.slice().reverse().map((n) => `<div class="rangee"><div class="grandit">${esc(n.texte)}
          <small>${quand(n.cree_le)}${n.publiee ? ` · <span class="chip bleu">${t("app.x.lisible_par_equipe", "lisible par l’équipe")}</span>` : ""}</small></div>
          <button class="bouton petit" data-action="carnet-note" data-agent="${esc(id)}" data-id="${n.id}" data-quoi="${n.publiee ? "privee" : "publier"}">${n.publiee ? t("app.x.rendre_privee", "Rendre privée") : t("app.x.partager", "Partager")}</button>
          <button class="rond petit-rond" data-action="carnet-note" data-agent="${esc(id)}" data-id="${n.id}" data-quoi="rayer" aria-label="${t("app.x.rayer", "Rayer")}" title="${t("app.x.rayer", "Rayer")}">${ico("croix", 13)}</button></div>`).join("")
        || `<div class="rangee"><small class="doux">${t("app.x.ses_notes_de_travail_faire", "Ses notes de travail : à faire, brouillons, pistes. À part de sa mémoire.")}</small></div>`}</div></div></div>`;
  }
  $("#vue").innerHTML = h + "</div>";
}

document.addEventListener("submit", async (e) => {
  const f = e.target;
  if (!f.classList?.contains("ajout-id")) return;
  e.preventDefault();
  const champ = f.querySelector("input"), texte = champ.value.trim();
  if (!texte) { champ.focus(); return; }
  try {
    await api(`/api/agents/${encodeURIComponent(f.dataset.agent)}/identite`, { methode: "POST", corps: { rubrique: f.dataset.rubrique, texte } });
    toast(t("app.x.ajoute_il_en_tient_compte", "Ajouté : il en tient compte dès son prochain message.")); router();
  } catch (er) { erreur(er); }
});

const ACTIONS_ID = {
  async "id-retirer"(d) {
    if (!confirm(t("app.x.retirer_ce_trait_de_son", "Retirer ce trait de son identité ?"))) return;
    await api(`/api/agents/${encodeURIComponent(d.agent)}/identite/${d.id}`, { methode: "DELETE" }); toast(t("app.x.retire", "Retiré.")); router();
  },
  async "carnet-note"(d) {
    await api(`/api/agents/${encodeURIComponent(d.agent)}/carnet/${d.id}`, { methode: "POST", corps: { action: d.quoi } });
    toast({ rayer: t("app.x.note_rayee", "Note rayée."), publier: t("app.x.ses_collegues_peuvent_la_lire", "Ses collègues peuvent la lire."), privee: t("app.x.note_redevenue_privee", "Note redevenue privée.") }[d.quoi]); router();
  },
  async "ajout-decider"(d, el) {
    const carte = el.closest(".proposition"), texte = carte?.querySelector(".prop-texte")?.value.trim();
    const corps = d.pour === "refuser" ? { decision: "refuser" } : { decision: "valider", pour_equipe: d.pour === "equipe", texte };
    await api(`/api/lecons/${d.id}`, { methode: "POST", corps });
    toast(d.pour === "refuser" ? t("app.x.refuse_2", "Refusé.") : d.pour === "equipe" ? t("app.x.valide_pour_toute_equipe", "Validé pour toute l'équipe.") : t("app.x.valide_il_en_tient_compte", "Validé : il en tient compte dès son prochain message."));
    carte?.remove();
    E.inst.lecons = Math.max(0, (E.inst.lecons || 1) - 1);
    if (!document.querySelector(".proposition")) router();
  },
  async renfort(d, el) { /* réglé par le sélecteur (événement change) */ },
  "retour-detail"(d, el) {
    const carte = el.closest(".retour");
    carte.dataset.verdict = d.v;
    carte.querySelectorAll("[data-action=retour-detail]").forEach((b) => b.classList.toggle("principal", b === el));
    carte.querySelector(".retour-detail").hidden = false;
    carte.querySelector(".retour-note").focus();
  },
  "retour-defaut"(d, el) { el.setAttribute("aria-pressed", el.getAttribute("aria-pressed") === "true" ? "false" : "true"); },
  async retour(d, el) {
    const carte = el.closest(".retour"), verdict = d.v || carte.dataset.verdict;
    const defauts = [...carte.querySelectorAll(".defaut[aria-pressed=true]")].map((b) => b.dataset.d);
    const garder = !!carte.querySelector(".retour-garder input")?.checked;
    const r = await api(`/api/retours-impression/${d.id}`, { methode: "POST",
      corps: { verdict, defauts, note: carte.querySelector(".retour-note").value, garder_modele: garder } });
    toast(verdict === "pas_imprimee" ? t("app.x.note_pas_imprimee", "Noté : pas imprimée.")
      : r.modele?.ok ? t("app.x.merci_est_dans_son_savoir", "Merci : c'est dans son savoir, et la pièce est gardée comme modèle.")
      : r.modele?.erreur ? t("app.x.dans_son_savoir_piece_modele", "Dans son savoir. Pièce modèle non gardée : ") + r.modele.erreur
      : t("app.x.merci_est_dans_son_savoir_2", "Merci : c'est dans son savoir de métier."));
    carte.remove();
    E.inst.lecons = Math.max(0, (E.inst.lecons || 1) - 1);
    if (!document.querySelector(".retour, .proposition")) router();
  },
};

document.addEventListener("change", async (e) => {
  if (e.target.id !== "renfort") return;
  const m = e.target.value;
  if (m && !confirm(t("app.x.confier_les_nouvelles_taches_de", "Confier les nouvelles tâches de ce projet à cette IA externe ?\n\nElles avancent en parallèle du modèle local. Leurs messages partent chez le fournisseur ; avec une clé d'API, chaque réponse est facturée (dans la limite du plafond du jour)."))) {
    e.target.value = e.target.dataset.actuel || ""; return;
  }
  try {
    await api(`/api/fils/${encodeURIComponent(e.target.dataset.fil)}/renfort`, { methode: "POST", corps: { modele: m || null } });
    e.target.dataset.actuel = m;
    toast(m ? t("app.x.les_nouvelles_taches_de_ce", "Les nouvelles tâches de ce projet partiront en renfort externe.") : t("app.x.tout_reste_sur_le_modele", "Tout reste sur le modèle local."));
  } catch (er) { erreur(er); e.target.value = e.target.dataset.actuel || ""; }
});

const STATUT_CHIP = { a_faire: ["bleu", t("app.statut.a_faire", "À faire")], en_cours: ["bleu", t("app.statut.en_cours", "En cours")], relecture: ["violet", t("app.x.en_relecture", "En relecture")],
  bloquee: ["rouge", t("app.statut.bloquee", "Bloquée")], terminee: ["vert", t("app.statut.terminee", "Terminée")], annulee: ["", t("app.statut.annulee", "Annulée")] };

function htmlTableau(d) {
  const tb = d.tableau || [];
  let h = "";
  if (tb.length) h += `<div class="bloc"><h4>${esc(t("app.panneau.tableau_projet", "Tableau du projet"))} <em>${esc(t("app.panneau.qui_fait_quoi", "qui fait quoi"))}</em></h4>${tb.slice(-8).map((x) => {
    const [c, n] = x.attend ? ["", t("app.panneau.en_attente", "En attente")] : STATUT_CHIP[x.statut] || ["", x.statut];
    return `<a class="raccourci ligne-tableau" href="#/tache/${x.tache.slice(2)}">${(x.fait_par || x.responsable) !== "utilisateur" ? av("agent:" + (x.fait_par || x.responsable), 22) : avatarMoi(22)}
      <span class="grandit"><b>${esc(x.tache)} · ${esc(x.titre)}</b><small>${x.attend ? esc(t("app.panneau.attend_dep", "attend {dep}", { dep: x.attend.join(", ") })) : x.blocage ? esc(x.blocage) : x.resultat ? esc(x.resultat) : esc(agentDe(x.responsable)?.nom || (x.responsable === "utilisateur" ? t("nav.toi", "Toi") : x.responsable))}</small></span>
      <span class="chip ${c}">${esc(n)}</span></a>`;
  }).join("")}</div>`;
  const r = d.renfort;
  if (r && d.type !== "dm") h += `<div class="bloc"><h4>${esc(t("app.panneau.renfort_externe", "Renfort externe"))} <em>${esc(t("app.panneau.travail_parallele", "travail en parallèle"))}</em></h4>
    ${r.choix.length ? `<div class="reglage renfort"><span class="doux">${esc(t("app.panneau.renfort_aide_choix", "Les nouvelles tâches de « {nom} » avancent chez une IA externe pendant que le modèle local travaille.", { nom: r.nom }))}</span>
      <select id="renfort" data-fil="${esc(r.fil)}" data-actuel="${esc(r.actuel || "")}"><option value="">${esc(t("app.panneau.renfort_non", "Non : tout en local"))}</option>
        ${r.choix.map((c) => `<option value="${esc(c.modele)}"${c.modele === r.actuel ? " selected" : ""}>${esc(c.nom)}</option>`).join("")}</select></div>`
    : `<div class="doux">${esc(t("app.panneau.renfort_aide_vide", "Pour faire avancer des tâches en parallèle, active Claude ou ajoute une clé d'API (bouton du modèle, puis IA externe)."))}</div>`}</div>`;
  return h;
}

const MAJ = misesAJour({ api, esc, toast, avecEmpreinte, enPremier: () => CHEMIN.enPremier() });
const SOL = solidite({ api, esc, toast, erreur, zone, titre, interrupteur, copier: (x) => copierTexte(x), relire: () => relirePageIA(), filOuvert: () => E.fil });
const NOUV = nouveautes({ api, esc, zone, titre });
const RAP = rappels({ api, esc, toast, erreur, zone, titre, interrupteur, moi: () => E.moi, sonner: () => SONS.rappel(), changer: () => rafraichirAccueil() });
Object.assign(ACTIONS, ACTIONS_IA, ACTIONS_ID, ACTIONS_PR, CHEMIN.ACTIONS, MAJ.ACTIONS, RAP.ACTIONS, SOL.ACTIONS);

document.addEventListener("click", async (e) => {
  const el = e.target.closest("[data-action]");
  if (!el) return;
  e.preventDefault();
  try { await ACTIONS[el.dataset.action]?.(el.dataset, el); } catch (er) { erreur(er); }
});

// --- réglages > Téléphone Android : installer l'appli compagnon, associer le téléphone, suivre et couper le pilotage ----
// Contrat du moteur : GET /api/telephone/etat ; POST /api/telephone/appairage/demarrer, /api/telephone/tester,
// /api/telephone/dissocier, /api/telephone/arreter, /api/telephone/tailscale ; événement « telephone.etat » sur /api/evenements.
// Tant que le moteur n'a pas ces routes (404), la carte le dit calmement, sans erreur.

const TEL_REGLAGES = { etat: null, parcours: 0, appairage: null, test: null, tailscale: null, confirme: false, occupe: false,
  minuteur: 0, sondage: 0, enCours: null };

// Appel qui ne lève pas d'erreur sur un 404 ou une panne réseau : il rend le statut et les données.
async function appelTel(chemin, methode = "GET", corps) {
  const entetes = methode === "GET" ? {} : { "X-Guilde": "1" };
  if (corps !== undefined) entetes["Content-Type"] = "application/json";
  try {
    const r = await fetch(chemin, { method: methode, headers: entetes, credentials: "same-origin",
      body: corps !== undefined ? JSON.stringify(corps) : undefined });
    if (r.status === 401) { pageAppairage(); return { statut: 401, donnees: {} }; }
    if (r.status === 423) { pageVerrou(); return { statut: 423, donnees: {} }; }
    return { statut: r.status, donnees: await r.json().catch(() => ({})) };
  } catch {
    return { statut: 0, donnees: {} };
  }
}

// Un QR code reçu du moteur n'est affiché que si c'est un vrai <svg>, sans script, sans gestionnaire « on… »
// et sans lien externe : sinon rien n'est injecté.
const NS_SVG = "http://www.w3.org/2000/svg";
const SVG_INTERDITS = new Set(["script", "foreignobject", "iframe", "object", "embed", "audio", "video", "image", "use",
  "animate", "animatetransform", "animatemotion", "set", "handler", "a", "style", "link", "meta"]);
function svgQrSur(texte) {
  if (typeof texte !== "string" || !texte.trim() || texte.length > 400000) return null;
  // segno (moteur) écrit <svg> sans xmlns : sans lui, le navigateur ne reconnaît pas l'espace de noms SVG
  // (namespaceURI nul) et ne dessine rien. On le pose sur la balise racine seulement, avant la vérification.
  if (/^\s*<svg[\s>]/.test(texte) && !/\sxmlns\s*=/.test(texte.split(">", 1)[0])) texte = texte.replace(/^(\s*<svg)(?=[\s>])/, '$1 xmlns="' + NS_SVG + '"');
  const doc = new DOMParser().parseFromString(texte, "image/svg+xml");
  const racine = doc.documentElement;
  if (!racine || doc.querySelector("parsererror") || racine.localName !== "svg" || racine.namespaceURI !== NS_SVG) return null;
  for (const el of [racine, ...racine.querySelectorAll("*")]) {
    if (el.namespaceURI !== NS_SVG || SVG_INTERDITS.has(el.localName.toLowerCase())) return null;
    for (const at of el.attributes) {
      const nom = at.name.toLowerCase(), valeur = at.value.replace(/\s+/g, "").toLowerCase();
      if (nom.startsWith("on") || nom === "src" || nom.endsWith("href")) return null;
      if (/javascript:|vbscript:|expression\(|url\((?!#)/.test(valeur)) return null;
    }
  }
  return document.importNode(racine, true);
}

// Lien de téléchargement de l'appli : seulement http(s) ou un chemin de ce serveur.
function lienApkSur(u) {
  if (typeof u !== "string" || !u) return "";
  if (u.startsWith("/") && !u.startsWith("//")) return u;
  try { const x = new URL(u); return x.protocol === "http:" || x.protocol === "https:" ? x.href : ""; } catch { return ""; }
}

const carteTelVisible = () => !!$("#tel-carte");

function arreterSuiviTel() { clearInterval(TEL_REGLAGES.minuteur); clearInterval(TEL_REGLAGES.sondage); TEL_REGLAGES.minuteur = TEL_REGLAGES.sondage = 0; }

function poserQrTel(id, svg) {
  const cadre = $("#" + id);
  if (!cadre) return;
  const noeud = svgQrSur(svg);
  if (noeud) {
    // segno écrit width/height sans viewBox : sans viewBox, le SVG réduit par le CSS n'est pas mis à l'échelle,
    // il est rogné en bas et à droite. On déduit la viewBox de width/height ; une viewBox existante est gardée.
    if (!noeud.hasAttribute("viewBox")) {
      const taille = (n) => { const m = /^\s*(\d+(?:\.\d+)?)(?:px)?\s*$/.exec(noeud.getAttribute(n) || ""); return m ? Number(m[1]) : NaN; };
      const w = taille("width"), h = taille("height");
      if (w > 0 && h > 0) noeud.setAttribute("viewBox", "0 0 " + w + " " + h);
    }
    noeud.removeAttribute("width"); noeud.removeAttribute("height"); noeud.setAttribute("role", "img");
    noeud.setAttribute("aria-label", cadre.dataset.libelle || "QR code"); cadre.replaceChildren(noeud); }
  else cadre.innerHTML = `<p class="doux tel-qr-absent">${t("app.x.qr_code_indisponible_utilise_le", "QR code indisponible. Utilise le lien ou le code ci-dessous.")}</p>`;
}

function expireLe(v) {
  if (v == null || v === "") return NaN;
  if (typeof v === "number") return v < 1e12 ? v * 1000 : v;
  const n = Number(v);
  if (Number.isFinite(n) && /^\d+(\.\d+)?$/.test(String(v))) return n < 1e12 ? n * 1000 : n;
  return new Date(v).getTime();
}

function majCompteTel() {
  const el = $("#tel-compte");
  if (!el || !carteTelVisible()) { clearInterval(TEL_REGLAGES.minuteur); TEL_REGLAGES.minuteur = 0; return; }
  const fin = expireLe(TEL_REGLAGES.appairage?.expire_a);
  if (!Number.isFinite(fin)) { el.textContent = ""; return; }
  const reste = Math.max(0, Math.ceil((fin - Date.now()) / 1000));
  el.classList.toggle("expire", reste === 0);
  el.textContent = reste === 0 ? t("app.x.ce_code_expire_demande_un", "Ce code a expiré. Demande un nouveau code.")
    : t("app.x.ce_code_expire_dans", "Ce code expire dans ") + Math.floor(reste / 60) + ":" + String(reste % 60).padStart(2, "0") + ".";
}

const RESEAUX_TEL = { wifi: t("app.x.wi_fi_local", "Wi-Fi local"), tailscale: t("app.x.distance_tailscale", "Distance · Tailscale") };
const latenceTel = (ms) => (typeof ms === "number" && Number.isFinite(ms) ? Math.round(ms) + " ms" : "");

function htmlTelIndisponible() {
  return `<div class="rangee tel-accueil"><div class="grandit"><b>${t("app.x.pilotage_du_telephone_pas_encore", "Pilotage du téléphone pas encore disponible")}</b>`
    + `<small>${t("app.x.cette_version_de_ne_sait", "Cette version de {{PRODUIT}} ne sait pas encore piloter un téléphone Android.")}</small></div></div>`;
}

function htmlTelNonConnecte() {
  return `<div class="rangee tel-accueil"><div class="grandit"><b>${t("app.x.aucun_telephone_associe", "Aucun téléphone associé")}</b>`
    + `<small>${t("app.x.pilote_ton_telephone_android_depuis", "Pilote ton téléphone Android depuis {{PRODUIT}}, en Wi-Fi local.")}</small></div>`
    + '<button class="bouton principal" data-action="tel-connecter"' + (TEL_REGLAGES.occupe ? " disabled" : "") + ">" + esc(t("app.tel.connecter", "Connecter un téléphone")) + "</button></div>"
    + (TEL_REGLAGES.erreur ? '<p class="tel-message echec" role="alert">' + esc(TEL_REGLAGES.erreur) + "</p>" : "");
}

function etapesTel(n) {
  return `<p class="tel-indice">${esc(t("app.tel.etape_sur_deux", "Étape {n} sur 2", { n }))}</p>`;
}

function htmlTelEtape1() {
  const apk = lienApkSur(TEL_REGLAGES.appairage?.url_apk);
  if (!apk) return `<div class="tel-etape"><h3>${esc(t("app.tel.appli_bientot", "L'appli Android n'est pas encore disponible"))}</h3>`
    + `<p class="tel-consigne">${esc(t("app.tel.appli_bientot_sous", "Les agents ne peuvent pas encore agir sur ton téléphone. Mais tu peux déjà ouvrir {{PRODUIT}} dessus, sans rien installer."))}</p>`
    + `<div class="tel-actions"><a class="bouton principal" href="#/plus/appareils">${esc(t("app.tel.ouvrir_sur_tel", "Ouvrir {{PRODUIT}} sur mon téléphone"))}</a>`
    + `<button class="bouton tel-fantome" data-action="tel-annuler">${t("inst.annuler", "Annuler")}</button></div></div>`;
  return '<div class="tel-etape">' + etapesTel(1) + `<h3>${t("app.x.installer_appli_android", "Installer l'appli Android")}</h3>`
    + `<div class="tel-qr" id="tel-qr-install" data-libelle="${t("app.x.qr_code_pour_telecharger_appli", "QR code pour télécharger l'appli Flamou")}"></div>`
    + `<p class="tel-consigne">${t("app.x.scanne_avec_appareil_photo_du", "Scanne avec l'appareil photo du téléphone pour télécharger l'appli Flamou")}</p>`
    + `<div class="tel-actions"><button class="bouton principal" data-action="tel-etape2">${t("app.x.appli_est_installee", "L'appli est installée")}</button>`
    + `<button class="bouton tel-fantome" data-action="tel-annuler">${t("inst.annuler", "Annuler")}</button></div>`
    + (apk ? '<a class="tel-lien" href="' + esc(apk) + '" download>' + esc(t("app.tel.telecharger_ici", "Télécharger l'appli sur ce PC")) + '</a>' : "")
    + "</div>";
}

function htmlTelEtape2() {
  const code = String(TEL_REGLAGES.appairage?.code_manuel ?? "").replace(/[^A-Za-z0-9-]/g, "").slice(0, 12);
  return '<div class="tel-etape">' + etapesTel(2) + `<h3>${t("app.x.associer_le_telephone", "Associer le téléphone")}</h3>`
    + `<div class="tel-qr" id="tel-qr-appairage" data-libelle="${t("app.x.qr_code_pour_associer_le", "QR code pour associer le téléphone")}"></div>`
    + `<p class="tel-consigne">${t("app.x.ouvre_appli_flamou_sur_le", "Ouvre l'appli Flamou sur le téléphone et scanne ce code.")}</p>`
    + `<p class="tel-meta"><span class="tel-attente" role="status">${t("app.x.en_attente_du_scan", "En attente du scan…")}</span>`
    + '<span class="tel-compte" id="tel-compte"></span></p>'
    + (code ? `<p class="tel-manuel">${t("app.x.code_manuel", "Code manuel")} <code class="tel-code">` + esc(code) + "</code></p>" : "")
    + '<div class="tel-actions"><button class="bouton" data-action="tel-nouveau-code"' + (TEL_REGLAGES.occupe ? " disabled" : "") + ">" + esc(t("app.tel.nouveau_code", "Nouveau code")) + "</button>"
    + `<button class="bouton tel-fantome" data-action="tel-annuler">${t("inst.annuler", "Annuler")}</button></div>`
    + (TEL_REGLAGES.erreur ? '<p class="tel-message echec" role="alert">' + esc(TEL_REGLAGES.erreur) + "</p>" : "") + "</div>";
}

function htmlTelConnecte() {
  const e = TEL_REGLAGES.etat || {};
  const reseau = RESEAUX_TEL[e.reseau] || "";
  const lat = latenceTel(e.latence_ms);
  const diag = e.diagnostic && typeof e.diagnostic === "object" ? e.diagnostic : null;
  let h = '<div class="rangee tel-connecte"><span class="tel-pastille ok" aria-hidden="true"></span><div class="grandit"><b>'
    + esc(e.modele || t("app.x.telephone_android", "Téléphone Android")) + `</b><small class="tel-sous-etat">${t("app.x.connecte_2", "Connecté")}`
    + (reseau ? " · " + esc(reseau) : "") + (lat ? " · " + esc(lat) : "") + "</small></div></div>";
  if (e.session_active) {
    h += `<div class="rangee tel-pilotage" role="status"><div class="grandit"><b>${t("app.x.pilotage_en_cours", "Pilotage en cours")}</b>`
      + `<small>${t("app.x.toucher_ecran_du_telephone_coupe", "Toucher l'écran du téléphone coupe aussi immédiatement.")}</small></div>`
      + `<button class="bouton tel-couper" data-action="tel-arreter">${t("app.x.couper_maintenant", "Couper maintenant")}</button></div>`;
  }
  if (diag && (diag.message_fr || diag.conseil_fr)) h += htmlTelDiagnostic(diag);
  h += `<div class="rangee"><div class="grandit"><b>${t("app.x.connexion_2", "Connexion")}</b></div>`
    + '<button class="bouton petit" data-action="tel-tester"' + (TEL_REGLAGES.occupe ? " disabled" : "") + ">" + esc(t("app.tel.tester", "Tester la connexion")) + "</button></div>";
  if (TEL_REGLAGES.test) h += TEL_REGLAGES.test.ok
    ? `<p class="tel-message succes" role="status">${t("etat_ia.pret_court", "Prêt")}` + (latenceTel(TEL_REGLAGES.test.latence_ms) ? " · " + esc(latenceTel(TEL_REGLAGES.test.latence_ms)) : "") + "</p>"
    : htmlTelDiagnostic(TEL_REGLAGES.test);
  h += '<details class="tel-tailscale"' + (TEL_REGLAGES.tailscale ? " open" : "") + `><summary class="rangee"><div class="grandit"><b>${t("app.x.acces_hors_wi_fi_tailscale", "Accès hors Wi-Fi (Tailscale)")}</b></div></summary>`
    + `<div class="rangee tel-tailscale-corps"><div class="grandit"><small>${t("app.x.installe_tailscale_sur_ce_pc", "Installe Tailscale sur ce PC et sur le téléphone, avec le même compte.")}</small></div>`
    + '<button class="bouton petit" data-action="tel-tailscale"' + (TEL_REGLAGES.occupe ? " disabled" : "") + ">" + esc(t("app.tel.verifier", "Vérifier")) + "</button></div>"
    + (TEL_REGLAGES.tailscale ? (TEL_REGLAGES.tailscale.ok === false ? htmlTelDiagnostic(TEL_REGLAGES.tailscale)
      : '<p class="tel-message succes" role="status">' + esc(TEL_REGLAGES.tailscale.message_fr || t("app.x.acces_distance_pret", "Accès à distance prêt.")) + "</p>") : "")
    + "</details>";
  h += `<div class="rangee"><div class="grandit"><b>${t("app.x.dissocier", "Dissocier")}</b><small>${t("app.x.le_telephone_ne_sera_plus", "Le téléphone ne sera plus pilotable tant que tu ne l'auras pas associé à nouveau.")}</small></div>`
    + (TEL_REGLAGES.confirme
      ? `<span class="tel-actions"><button class="bouton petit" data-action="tel-dissocier-non">${t("decider.garder", "Garder")}</button>`
        + `<button class="bouton petit danger" data-action="tel-dissocier-oui">${t("app.x.oui_dissocier", "Oui, dissocier")}</button></span>`
      : `<button class="bouton petit danger" data-action="tel-dissocier">${t("app.x.dissocier", "Dissocier")}</button>`) + "</div>";
  return h;
}

// Réponse réelle de POST /api/telephone/tailscale : pas de « ok ». Détecté = prêt ; sinon on le dit calmement.
function resultatTailscaleTel(d) {
  if (typeof d.ok === "boolean") return d;
  if (d.tailscale_detecte) return { ...d, ok: true, message_fr: d.actif ? t("app.x.acces_distance_pret_tailscale_est", "Accès à distance prêt : Tailscale est détecté sur ce PC et le mode distance est actif.")
    : t("app.x.tailscale_est_detecte_sur_ce", "Tailscale est détecté sur ce PC. Le téléphone reste piloté en Wi-Fi local tant que le mode distance n'est pas choisi.") };
  return { ...d, ok: false, message_fr: t("app.x.tailscale_est_pas_detecte_sur", "Tailscale n'est pas détecté sur ce PC."),
    conseil_fr: t("app.x.installe_tailscale_sur_ce_pc_2", "Installe Tailscale sur ce PC et sur le téléphone, connecte-les au même compte, puis vérifie à nouveau. En Wi-Fi local, le pilotage marche sans Tailscale.") };
}

function htmlTelDiagnostic(d) {
  return '<div class="tel-message echec" role="status"><b>' + esc(d.message_fr || t("app.x.le_telephone_ne_repond_pas", "Le téléphone ne répond pas.")) + "</b>"
    + (d.conseil_fr ? "<small>" + esc(d.conseil_fr) + "</small>" : "") + "</div>";
}

function dessinerTelephone() {
  const carte = $("#tel-carte");
  if (!carte) { arreterSuiviTel(); return; }
  const e = TEL_REGLAGES.etat;
  let html;
  if (!e) html = htmlTelIndisponible();
  else if (e.connecte) html = htmlTelConnecte();
  else if (TEL_REGLAGES.parcours === 1) html = htmlTelEtape1();
  else if (TEL_REGLAGES.parcours === 2) html = htmlTelEtape2();
  else html = htmlTelNonConnecte();
  const ouvert = carte.querySelector(".tel-tailscale")?.open;
  carte.innerHTML = html;
  if (ouvert) { const d = carte.querySelector(".tel-tailscale"); if (d) d.open = true; }
  if (e && !e.connecte && TEL_REGLAGES.parcours === 1) poserQrTel("tel-qr-install", TEL_REGLAGES.appairage?.qr_install_svg);
  if (e && !e.connecte && TEL_REGLAGES.parcours === 2) {
    poserQrTel("tel-qr-appairage", TEL_REGLAGES.appairage?.qr_appairage_svg);
    majCompteTel();
    if (!TEL_REGLAGES.minuteur) TEL_REGLAGES.minuteur = setInterval(majCompteTel, 1000);
    // Filet si l'événement temps réel n'arrive pas : on relit l'état de temps en temps pendant l'attente.
    if (!TEL_REGLAGES.sondage) TEL_REGLAGES.sondage = setInterval(() => { if (carteTelVisible()) relireEtatTel(); else arreterSuiviTel(); }, 4000);
  } else { clearInterval(TEL_REGLAGES.minuteur); clearInterval(TEL_REGLAGES.sondage); TEL_REGLAGES.minuteur = TEL_REGLAGES.sondage = 0; }
}

async function relireEtatTel() {
  const r = await appelTel("/api/telephone/etat");
  if (r.statut === 401 || r.statut === 423) return;
  if (r.statut === 200 && r.donnees && typeof r.donnees === "object") {
    const avant = TEL_REGLAGES.etat?.connecte;
    TEL_REGLAGES.etat = r.donnees;
    if (TEL_REGLAGES.etat.connecte && !avant) { TEL_REGLAGES.parcours = 0; TEL_REGLAGES.test = null; }
  } else if (r.statut === 404 || r.statut === 405 || r.statut === 501) TEL_REGLAGES.etat = null;
  else if (!TEL_REGLAGES.etat) TEL_REGLAGES.etat = null;
  if (carteTelVisible()) dessinerTelephone();
}

async function vueTelephone() {
  titre(t("app.x.telephone_android", "Téléphone Android"));
  arreterSuiviTel();
  TEL_REGLAGES.confirme = false; TEL_REGLAGES.erreur = "";
  zone().innerHTML = '<div class="page"><div class="groupe-reglages verre tel-reglages" id="tel-carte" aria-live="polite">'
    + `<div class="rangee"><div class="grandit"><small>${t("app.x.lecture_de_etat", "Lecture de l'état…")}</small></div></div></div></div>`;
  await relireEtatTel();
}

// Événement « telephone.etat » : bascule « En attente du scan… » → « Connecté », ou met à jour le pilotage en cours.
function evenementTelephone(d) {
  const e = d && typeof d.etat === "object" && d.etat ? d.etat : d;
  if (!e || typeof e !== "object") return;
  const champs = {};
  for (const k of ["connecte", "modele", "reseau", "session_active", "latence_ms", "diagnostic"]) if (k in e) champs[k] = e[k];
  if (!("connecte" in champs)) { if (carteTelVisible()) relireEtatTel(); return; }
  const avant = TEL_REGLAGES.etat?.connecte;
  TEL_REGLAGES.etat = { ...(TEL_REGLAGES.etat || {}), ...champs };
  if (TEL_REGLAGES.etat.connecte) { TEL_REGLAGES.parcours = 0; if (!avant) TEL_REGLAGES.test = null; }
  if (carteTelVisible()) dessinerTelephone();
}

async function demarrerAppairageTel(etape) {
  TEL_REGLAGES.occupe = true; TEL_REGLAGES.erreur = ""; dessinerTelephone();
  const r = await appelTel("/api/telephone/appairage/demarrer", "POST", {});
  TEL_REGLAGES.occupe = false;
  if (r.statut === 200 && r.donnees && typeof r.donnees === "object") { TEL_REGLAGES.appairage = r.donnees; TEL_REGLAGES.parcours = etape; }
  else TEL_REGLAGES.erreur = r.donnees?.erreur || r.donnees?.message_fr || (r.statut === 0 ? t("app.x.le_pc_ne_repond_pas", "Le PC ne répond pas. Réessaie.") : t("app.x.impossible_de_preparer_le_code", "Impossible de préparer le code pour l'instant."));
  dessinerTelephone();
}

Object.assign(ACTIONS, {
  "tel-connecter": () => demarrerAppairageTel(1),
  "tel-nouveau-code": () => demarrerAppairageTel(2),
  "tel-etape2"() { TEL_REGLAGES.parcours = 2; TEL_REGLAGES.erreur = ""; dessinerTelephone(); },
  "tel-annuler"() { TEL_REGLAGES.parcours = 0; TEL_REGLAGES.appairage = null; TEL_REGLAGES.erreur = ""; dessinerTelephone(); },
  async "tel-tester"() {
    TEL_REGLAGES.occupe = true; dessinerTelephone();
    const r = await appelTel("/api/telephone/tester", "POST", {});
    TEL_REGLAGES.occupe = false;
    TEL_REGLAGES.test = r.statut === 200 ? r.donnees : { ok: false, message_fr: r.donnees?.message_fr || t("app.x.le_test_pas_pu_etre", "Le test n'a pas pu être lancé."), conseil_fr: r.donnees?.conseil_fr };
    dessinerTelephone();
    if (TEL_REGLAGES.etat?.connecte) { const e = await appelTel("/api/telephone/etat"); if (e.statut === 200) { TEL_REGLAGES.etat = e.donnees; dessinerTelephone(); } }
  },
  async "tel-arreter"() {
    const r = await appelTel("/api/telephone/arreter", "POST", {});
    if (r.statut !== 200) toast(r.donnees?.erreur || t("app.x.impossible_de_couper_le_pilotage", "Impossible de couper le pilotage."), null, "erreur");
    if (r.statut === 200 && TEL_REGLAGES.etat) TEL_REGLAGES.etat = { ...TEL_REGLAGES.etat, ...(typeof r.donnees?.connecte === "boolean" ? r.donnees : {}), session_active: false };
    dessinerTelephone();
    relireEtatTel();
  },
  async "tel-tailscale"() {
    TEL_REGLAGES.occupe = true; dessinerTelephone();
    const r = await appelTel("/api/telephone/tailscale", "POST", {});
    TEL_REGLAGES.occupe = false;
    TEL_REGLAGES.tailscale = r.statut === 200 ? resultatTailscaleTel(r.donnees || {}) : { ok: false, message_fr: r.donnees?.message_fr || t("app.x.tailscale_pas_pu_etre_verifie", "Tailscale n'a pas pu être vérifié."), conseil_fr: r.donnees?.conseil_fr };
    dessinerTelephone();
  },
  "tel-dissocier"() { TEL_REGLAGES.confirme = true; dessinerTelephone(); $("#tel-carte [data-action=tel-dissocier-oui]")?.focus(); },
  "tel-dissocier-non"() { TEL_REGLAGES.confirme = false; dessinerTelephone(); $("#tel-carte [data-action=tel-dissocier]")?.focus(); },
  async "tel-dissocier-oui"() {
    const r = await appelTel("/api/telephone/dissocier", "POST", {});
    TEL_REGLAGES.confirme = false;
    if (r.statut !== 200) { toast(r.donnees?.erreur || t("app.x.impossible_de_dissocier_le_telephone", "Impossible de dissocier le téléphone."), null, "erreur"); dessinerTelephone(); return; }
    TEL_REGLAGES.etat = { ...(TEL_REGLAGES.etat || {}), ...(typeof r.donnees?.connecte === "boolean" ? r.donnees : {}), connecte: false };
    TEL_REGLAGES.parcours = 0; TEL_REGLAGES.appairage = null; TEL_REGLAGES.test = null; TEL_REGLAGES.tailscale = null;
    dessinerTelephone();
    relireEtatTel();
  },
});

// --- colonne de gauche rétractable et redimensionnable (PC) --------------------------------
// Trois états : « ouverte » (colonne complète, 210 à 420 px), « compacte » (barre étroite de 68 px : icônes et têtes
// des avatars) et « repliee » (masquée, avec le bouton flottant pour la rouvrir).
const CLE_COLONNE = "flamou.colonne.v1";
const COLONNE_DEFAUT = 288, COLONNE_MIN = 210, COLONNE_MAX = 420;
const COLONNE_COMPACTE = 68, COLONNE_SEUIL_COMPACTE = 165, COLONNE_SEUIL_REPLI = 36;
const MODES_COLONNE = ["ouverte", "compacte", "repliee"];

function lireColonne() {
  try {
    const brut = localStorage.getItem(CLE_COLONNE);
    if (!brut) return { mode: "ouverte", largeur: null };
    const d = JSON.parse(brut);
    const largeur = typeof d?.largeur === "number" && Number.isFinite(d.largeur)
      ? Math.min(COLONNE_MAX, Math.max(COLONNE_MIN, Math.round(d.largeur))) : null;
    // Ancien format ({ repliee, largeur }) : toujours relu tel quel.
    const mode = MODES_COLONNE.includes(d?.mode) ? d.mode : d?.repliee ? "repliee" : "ouverte";
    return { mode, largeur };
  } catch (e) { return { mode: "ouverte", largeur: null }; }
}

const COLONNE = lireColonne();

function sauverColonne() {
  try { localStorage.setItem(CLE_COLONNE, JSON.stringify({ mode: COLONNE.mode, repliee: COLONNE.mode === "repliee", largeur: COLONNE.largeur })); }
  catch (e) { /* réglage pour cette session */ }
}

// Libellé du bouton de la marque : il dit ce que fera le prochain clic.
function libellesColonne() {
  const b = document.querySelector(".btn-colonne-replier");
  if (!b) return;
  const t = COLONNE.mode === "compacte" ? trad("app.x.agrandir_le_panneau_ctrl", "Agrandir le panneau (Ctrl+B)") : trad("nav.reduire_colonne_titre", "Réduire en barre étroite (Ctrl+B)");
  b.title = t;
  b.setAttribute("aria-label", t.replace(" (Ctrl+B)", ""));
}

function appliquerColonne() {
  const racine = document.documentElement.style;
  if (COLONNE.mode === "compacte") racine.setProperty("--largeur-colonne", COLONNE_COMPACTE + "px");
  else if (COLONNE.largeur !== null) racine.setProperty("--largeur-colonne", COLONNE.largeur + "px");
  else racine.removeProperty("--largeur-colonne");
  document.body.classList.toggle("colonne-repliee", COLONNE.mode === "repliee");
  document.body.classList.toggle("colonne-compacte", COLONNE.mode === "compacte");
  const cote = $("#cote");
  if (cote) cote.inert = COLONNE.mode === "repliee";
  const ouvert = String(COLONNE.mode !== "repliee");
  document.querySelector(".btn-colonne-replier")?.setAttribute("aria-expanded", ouvert);
  $("#ouvrir-colonne")?.setAttribute("aria-expanded", ouvert);
  libellesColonne();
  titrerCote();
}

function poserModeColonne(mode, largeur) {
  COLONNE.mode = mode;
  if (largeur !== undefined) COLONNE.largeur = largeur;
  sauverColonne();
  appliquerColonne();
}

// Bouton de la marque et Ctrl+B : ouverte ↔ barre étroite. Le bouton flottant (colonne masquée) rouvre en entier.
function basculerColonne() {
  if (!grandEcran()) return;
  poserModeColonne(COLONNE.mode === "ouverte" ? "compacte" : "ouverte");
}

ACTIONS["basculer-colonne"] = () => {
  const depuis = document.activeElement;
  basculerColonne();
  if (COLONNE.mode !== "repliee" && depuis?.id === "ouvrir-colonne") document.querySelector(".btn-colonne-replier")?.focus();
};

// Barre étroite : chaque ligne de la colonne dit au survol ce qu'elle montre (nom de la page, nom et état de l'agent…).
// En colonne complète, les titres d'origine reviennent.
function titrerCote() {
  const cote = $("#cote");
  if (!cote) return;
  const compacte = COLONNE.mode === "compacte" && grandEcran();
  cote.querySelectorAll(".pages a, #liste-equipe a, #liste-fils a, #liste-fils button, .moi a").forEach((el) => {
    if (!compacte) {
      if ("titreOrigine" in el.dataset) {
        if (el.dataset.titreOrigine) el.title = el.dataset.titreOrigine; else el.removeAttribute("title");
        delete el.dataset.titreOrigine;
      }
      return;
    }
    if (!("titreOrigine" in el.dataset)) el.dataset.titreOrigine = el.getAttribute("title") || "";
    let t = "";
    if (el.matches(".pages a")) t = el.textContent.trim();
    else if (el.dataset.agent && E.agents[el.dataset.agent]) {
      const a = E.agents[el.dataset.agent];
      t = a.nom + " · " + (ACTIVITES[etatDe(a.id)] || "");
    } else if (el.dataset.fil) { const f = E.fils.find((x) => x.id === el.dataset.fil); t = f ? nomFil(f) : ""; }
    else if (el.classList.contains("ligne-masques")) t = el.textContent.trim();
    else if (el.classList.contains("profil-lien")) t = el.dataset.titreOrigine || trad("nav.profil_reglages_titre", "Ton profil et les réglages");
    if (t) el.title = t;
  });
}

function brancherColonne() {
  const poignee = $("#poignee-colonne");
  if (!poignee || poignee.dataset.branchee) return;
  poignee.dataset.branchee = "1";
  let actif = null;

  poignee.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || !grandEcran() || COLONNE.mode === "repliee") return;
    e.preventDefault();
    poignee.setPointerCapture(e.pointerId);
    const cote = $("#cote");
    actif = { id: e.pointerId, largeur: COLONNE.largeur ?? COLONNE_DEFAUT, apercu: COLONNE.mode,
      depart: Math.round(cote?.getBoundingClientRect().width || COLONNE_DEFAUT), bouge: false, x0: e.clientX };
    document.body.classList.add("colonne-redim");
  });

  poignee.addEventListener("pointermove", (e) => {
    if (!actif || e.pointerId !== actif.id) return;
    if (!actif.bouge && Math.abs(e.clientX - actif.x0) < 3) return;
    actif.bouge = true;
    const x = e.clientX - ($("#appli")?.getBoundingClientRect().left || 0);
    const racine = document.documentElement.style;
    // Aperçu pendant le glissement : la colonne suit la souris, devient la barre étroite, puis s'estompe avant de se masquer.
    let apercu;
    if (x < COLONNE_SEUIL_REPLI) {
      apercu = "repliee";
    } else if (x < COLONNE_SEUIL_COMPACTE) {
      apercu = "compacte";
      racine.setProperty("--largeur-colonne", COLONNE_COMPACTE + "px");
    } else {
      apercu = "ouverte";
      const l = Math.min(COLONNE_MAX, Math.max(COLONNE_MIN, Math.round(x)));
      actif.largeur = l;
      racine.setProperty("--largeur-colonne", l + "px");
    }
    actif.apercu = apercu;
    document.body.classList.toggle("colonne-va-replier", apercu === "repliee");
    const compacteAvant = document.body.classList.contains("colonne-compacte");
    if ((apercu === "compacte") !== compacteAvant) {
      document.body.classList.toggle("colonne-compacte", apercu === "compacte");
      const avant = COLONNE.mode;
      COLONNE.mode = apercu === "compacte" ? "compacte" : "ouverte";
      titrerCote();
      COLONNE.mode = avant;
    }
  });

  const finir = (e) => {
    if (!actif || e.pointerId !== actif.id) return;
    const fin = actif;
    actif = null;
    document.body.classList.remove("colonne-redim", "colonne-va-replier");
    if (poignee.hasPointerCapture?.(e.pointerId)) poignee.releasePointerCapture(e.pointerId);
    if (e.type === "pointerup" && fin.bouge) {
      COLONNE.mode = fin.apercu;
      if (fin.apercu === "ouverte") COLONNE.largeur = fin.largeur >= COLONNE_MIN ? fin.largeur : COLONNE.largeur;
      sauverColonne();
    }
    appliquerColonne();
  };
  poignee.addEventListener("pointerup", finir);
  poignee.addEventListener("pointercancel", finir);

  poignee.addEventListener("dblclick", () => {
    if (!grandEcran()) return;
    poserModeColonne("ouverte", null);
  });

  // Clavier sur la poignée : ← rétrécit (puis barre étroite, puis masquée), → élargit dans l'autre sens.
  poignee.addEventListener("keydown", (e) => {
    if (!grandEcran()) return;
    const base = COLONNE.largeur ?? COLONNE_DEFAUT;
    if (e.key === "ArrowLeft") {
      e.preventDefault();
      if (COLONNE.mode === "compacte") poserModeColonne("repliee");
      else if (COLONNE.mode === "ouverte" && base <= COLONNE_MIN) poserModeColonne("compacte");
      else if (COLONNE.mode === "ouverte") poserModeColonne("ouverte", Math.max(COLONNE_MIN, base - 16));
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      if (COLONNE.mode === "repliee") poserModeColonne("compacte");
      else if (COLONNE.mode === "compacte") poserModeColonne("ouverte");
      else poserModeColonne("ouverte", Math.min(COLONNE_MAX, base + 16));
    } else if (e.key === "Home") { e.preventDefault(); poserModeColonne("ouverte", null); }
    else if (e.key === "Enter") { e.preventDefault(); basculerColonne(); }
  });
}

$("#retour").addEventListener("click", () => history.length > 1 ? history.back() : (location.hash = "#/fils"));
document.addEventListener("pointerdown", (e) => {
  const pop = $("#reaction-selecteur");
  if (!pop || pop.hidden) return;
  if (pop.contains(e.target) || e.target.closest?.(".reagir-msg")) return;
  fermerSelecteurReactions();
});
window.addEventListener("resize", () => fermerSelecteurReactions());
document.addEventListener("scroll", (e) => {
  if (e.target && e.target.id === "messages") fermerSelecteurReactions();
}, true);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && $("#reaction-selecteur") && !$("#reaction-selecteur").hidden) { fermerSelecteurReactions(true); return; }
  if (e.key === "Escape" && !$("#choix-ia")?.hidden && $("#choix-ia")) { fermerChoixIA(); return; }
  if (e.key === "Escape") { fermerFeuille(); if (!$("#recherche").hidden) ACTIONS.chercher(); }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k" && grandEcran()) {
    e.preventDefault();
    if (COLONNE.mode !== "ouverte") poserModeColonne("ouverte");
    $("#recherche").hidden = false; $("#filtre").focus(); $("#filtre").select();
  }
  if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "b" && grandEcran()) {
    const t = e.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    if ($("#cote")?.hidden) return;
    e.preventDefault();
    basculerColonne();
  }
});
$("#arret").addEventListener("click", async () => {
  try {
    if (E.inst.arret_global) { await api("/api/reprendre", { methode: "POST" }); toast(t("app.x.les_agents_reprennent", "Les agents reprennent.")); }
    else if (confirm(t("app.x.arret_global_tous_les_agents", "ARRÊT GLOBAL : tous les agents s'arrêtent tout de suite (le travail reste en file). Continuer ?"))) {
      await api("/api/stop", { methode: "POST" }); toast(t("app.x.tout_est_arrete_2", "Tout est arrêté."));
    }
  } catch (er) { erreur(er); }
});

// --- temps réel ----------------------------------------------------------------------------

function appliquerEtat(inst) {
  const avant = E.inst?.mode, avantIA = E.inst?.ia;
  E.inst = inst;
  if (avant?.bascule?.startsWith("modele:") && inst.mode && !inst.mode.bascule) {
    const r = inst.mode.dernier;
    toast(r?.ok ? `${t("app.x.est_en_service", "{a} est en service.", { a: nomLocal() })}` : `${t("app.x.le_changement_de_modele_pas", "Le changement de modèle n'a pas abouti{a}.", { a: r?.message ? " : " + r.message : "" })}`, null, r?.ok ? undefined : "erreur");
    relireIA().catch(() => {});
  } else if (avant?.bascule && inst.mode && !inst.mode.bascule) {
    const reussi = inst.mode.mode === avant.bascule;
    toast(reussi ? `${t("app.x.est_en_mode", "{a} est en mode {b}.", { a: nomLocal(), b: inst.mode.mode === "grand" ? t("app.x.grand_contexte_2", "grand contexte") : "normal" })}`
      : t("app.x.le_changement_de_mode_pas", "Le changement de mode n'a pas abouti (voir le journal d'audit)."), null, reussi ? undefined : "erreur");
  }
  if ($("#section-intelligence") && (JSON.stringify(avant) !== JSON.stringify(inst.mode) || JSON.stringify(avantIA) !== JSON.stringify(inst.ia))) relirePageIA();
  $("#b-fils").textContent = inst.non_lus || "";
  if (inst.finis) navigator.setAppBadge?.(inst.finis)?.catch(() => {}); else navigator.clearAppBadge?.()?.catch(() => {});      // le « 1 » sur l'icône
  document.querySelectorAll(".b-cartes").forEach((b) => { b.textContent = (inst.validations + inst.bloquees + inst.lecons + (inst.prs || 0)) || ""; });
  CHEMIN.etatChange(avantIA);
  SELECTEUR_MODELE.surEtat();
  suivreTelechargementApp();
  majPuceModele();
  const b = $("#arret");
  b.innerHTML = inst.arret_global ? esc(t("app.routines.reprendre", "Reprendre")) : `<span class="long">${esc(t("nav.tout_arreter", "Tout arrêter"))}</span><span class="court">${esc(t("nav.arreter", "Arrêter"))}</span>`;
  b.classList.toggle("repris", !!inst.arret_global);
  // Les avatars visibles suivent l'état de leur agent.
  for (const [id, act] of Object.entries(inst.agents || {})) {
    if (E.agents[id]) E.agents[id].activite = act;
  }
}

function brancherEvenements() {
  const es = new EventSource("/api/evenements?page=" + PAGE);
  es.onopen = presence;
  es.onmessage = (ev) => {
    const d = JSON.parse(ev.data);
    if (d.type === "devant") return;
    if (d.type === "aller") { if (d.page === PAGE) location.hash = "#/fil/" + encodeURIComponent(d.fil); return; }      // un clic sur l'agent à l'écran
    if (d.type === "etat") {
      const avant = JSON.stringify(E.inst.agents || {});
      appliquerEtat(d);
      bandeauTelephone(d.telephone);
      SONS.etats(d.agents);      // sommeil quand un agent s'endort
      if (E.dernierEtat && d.validations > E.dernierEtat.validations) SONS.validation();      // une carte de plus t'attend
      if (Object.keys(d.agents || {}).some((id) => !E.agents[id])) chargerAgents().then(() => { rafraichirCote(); CAMP.suivre(); }).catch(() => {});      // un agent vient d'être installé
      if (avant !== JSON.stringify(d.agents)) {
        // Les avatars changent d'état sur place (les yeux glissent d'une pose à l'autre) ; le panneau se met à jour.
        const anciens = JSON.parse(avant);
        for (const id of Object.keys(d.agents || {})) if (anciens[id] !== d.agents[id]) montrerEtat(id);
        clearTimeout(E.majPanneau);
        if (E.fil) E.majPanneau = setTimeout(() => E.fil && ouvrirPanneau(E.fil, document.body.classList.contains("feuille-ouverte")), 1500);
      }
      if (location.hash.startsWith("#/taches") || location.hash.startsWith("#/cartes")) {
        if (E.dernierEtat && (E.dernierEtat.taches_maj !== d.taches_maj || E.dernierEtat.validations !== d.validations)) router();
      }
      if (location.hash.startsWith("#/cartes") && E.dernierEtat && E.dernierEtat.prs_maj !== d.prs_maj && !Object.keys(PR.cours).length) relirePR().catch(() => {});
      if (E.dernierEtat && ["taches_maj", "validations", "lecons", "prs", "arret_global"].some((k) => E.dernierEtat[k] !== d[k])) rafraichirAccueil();
      if (E.dernierEtat && E.dernierEtat.taches_maj !== d.taches_maj) ATELIER.recharger();
      CAPS.surEtat();
      BIB.surEtat();
      E.dernierEtat = d;
    } else if (d.type === "telephone_demande") {
      verifierDemandesTelephone().catch(() => {});
    } else if (d.type === "message") {
      // Pour toi : le son vient avec l'évènement « fini », quand la conversation est calme ; la carte à valider a déjà sa clochette.
      // Le travail entre agents, qui ne te dérange pas : leur babil.
      const enCours = E.direct[d.fil]?.auteur === d.auteur ? E.direct[d.fil] : null;
      if (!d.notif && d.auteur?.startsWith("agent:") && /^(salon|dm|tache):/.test(d.fil)) SONS.babiller(d.auteur.slice(6), d.texte);
      if (d.auteur?.startsWith("agent:")) aFiniDEcrire(d.auteur.slice(6));
      if (enCours) delete E.direct[d.fil];
      if (E.fil === d.fil) {
        delete E.direct[d.fil];
        $("#messages")?.querySelectorAll(`.msg.direct[data-auteur="${CSS.escape(d.auteur)}"]`).forEach((x) => x.remove());
        if (!document.querySelector(`[data-id~="${d.id}"]`)) {
          const z = $("#messages");
          z.querySelector(".vide")?.remove();
          E.messages.push(d);
          const e = evtTache(d);
          if (e?.genre) {
            (E.etatsTaches ||= {})[e.n] = e.genre;
            const [etat, couleur] = ETATS_TACHE[e.genre] || ["", ""];
            z.querySelectorAll(`.evt[data-tache="${e.n}"] .evt-tete .chip`).forEach((c) => { c.className = `chip ${couleur}`; c.textContent = etat; });
          }
          const derniere = [...z.querySelectorAll(":scope > .msg, :scope > .evt, :scope > .carte-v")].pop();
          if (e && derniere?.dataset.tache === e.n) {
            // Même tâche que la carte juste au-dessus : la carte se complète au lieu d'ajouter une ligne.
            const ids = derniere.dataset.id.split(" ");
            derniere.outerHTML = carteTache(E.messages.filter((x) => ids.includes(String(x.id)) || x.id === d.id));
          } else {
            // Une réponse en cours d'écriture reste sous les messages déjà publiés.
            const direct = z.querySelector(".msg.direct");
            const html = e ? carteTache([d]) : bulle(d);
            if (direct) direct.insertAdjacentHTML("beforebegin", html); else z.insertAdjacentHTML("beforeend", html);
          }
          defiler(d.auteur === "utilisateur");
          if (d.auteur === "guilde") remplirCartes(); else completerQuiz();
          if (VOIX.auto && !ML.actif() && d.auteur.startsWith("agent:") && !document.hidden) lireAVoixHaute(d.id);
        }
        noterLu(d.fil, d.id);
      } else if (ATELIER.voit(d.fil)) noterLu(d.fil, d.id);
      rafraichirCote();
      notifier(d);
      // Les agents à l'écran se tournent vers le nouveau message (ou vers sa conversation dans la liste).
      if (d.auteur !== "utilisateur") setTimeout(() => M3D?.regarder(E.fil === d.fil ? document.querySelector(`#messages [data-id~="${d.id}"]`)
        : document.querySelector(`#cote a.fil[data-fil="${CSS.escape(d.fil)}"]`), (d.auteur || "").replace(/^agent:/, "")), 350);
    } else if (d.type === "fini") {       // une réponse ou une tâche vient de finir : un seul son, même page réduite
      if (d.notif.appareils.includes(E.moi.appareil.id) && !ML.actif()) SONS.fini(d.tache);
    } else if (d.type?.startsWith("installation_")) {       // téléchargement d'un outil : la proposition, la barre, la fin ou l'erreur
      INST.recevoir(d);
    } else if (d.type === "reglages_chat") {       // autonomie, recherche, raisonnement : changés ici ou sur un autre appareil
      RC.recevoir(d);
    } else if (d.type === "equipe") {       // nom, épingle, masque, non lu : changés ici ou sur un autre appareil
      chargerAgents().then(() => { rafraichirCote(); ATELIER.recharger(); }).catch(() => {});
    } else if (d.type === "reveil") {
      E.direct[d.fil] = { auteur: d.auteur, nom: d.nom, texte: "", reveil: true };
      if (E.fil === d.fil) afficherDirect(E.direct[d.fil]);
    } else if (d.type === "outil") {
      const e = JSON.parse(d.texte || "{}"), ancien = E.direct[d.fil];
      const x = ancien && ancien.auteur === d.auteur ? ancien : { auteur: d.auteur, nom: d.nom, texte: "" };
      noterEtape(x, e); x.reveil = false;
      E.direct[d.fil] = x;
      if (E.fil === d.fil) afficherDirect(x);
      const panneau = document.querySelector(`#panneau .etape-agent[data-agent="${CSS.escape(d.auteur.slice(6))}"]`);
      if (panneau) panneau.textContent = libelleEtape(e) + (e.etat === "debut" ? "…" : "");
    } else if (d.type === "debut" || d.type === "texte") {
      if (d.type === "texte" && d.texte && d.auteur?.startsWith("agent:")) commenceAEcrire(d.auteur.slice(6));
      // Dans la conversation ouverte, les autres regardent de temps en temps celui qui est en train de parler.
      if (E.fil === d.fil && d.auteur?.startsWith("agent:") && Date.now() - (E.regardParole || 0) > 2500) {
        E.regardParole = Date.now();
        setTimeout(() => M3D?.regarder(document.querySelector("#messages .msg.direct"), d.auteur.slice(6)), 50);
      }
      const ancien = E.direct[d.fil];
      const x = ancien && ancien.auteur === d.auteur ? ancien : { auteur: d.auteur, nom: d.nom, texte: "" };
      x.reveil = false;
      if (d.type === "texte") noterTexte(x, d.texte);
      E.direct[d.fil] = x;
      if (E.fil === d.fil) afficherDirect(x);
    } else if (d.type === "telephone.etat") {
      evenementTelephone(d);
    } else if (d.type === "mise_a_jour") {
      MAJ.evenement(d.maj);
    } else if (d.type === "rappel" || d.type === "rappel_change") {
      RAP.evenement(d).catch(() => {});
    } else if (d.type === "ia.etalonnage") {
      CHEMIN.surEvenement(d);
    } else if (d.type === "message_ferme") {
      if (E.fil === d.fil) retirerMessage(d.message);
      rafraichirCote();
    } else if (d.type === "reaction") {
      if (E.fil === d.fil) mettreAJourReactions(d.message, d.reactions || []);
    } else if (d.type === "rien") {
      delete E.direct[d.fil];
      if (E.fil === d.fil) $("#messages")?.querySelectorAll(".msg.direct").forEach((x) => x.remove());
    }
    ML.evenement(d);
    ATELIER.evenement(d);
    CAMP.evenement(d);
    BULLE.evenement(d);
    CONTROLE_PC.evenement(d);
  };
  es.onerror = () => {
    $("#serveur .pastille").className = "pastille coupe"; document.querySelectorAll("#serveur .txt").forEach((x) => { x.textContent = t("app.x.hors_ligne", "Hors ligne"); });
    $("#serveur").title = t("app.x.connexion_au_pc_perdue_nouvel", "Connexion au PC perdue, nouvel essai…");
  };
}

// Pas de doublon : le serveur désigne l'appareil à prévenir (celui que l'utilisateur regarde, sinon tous).
async function notifier(d) {
  const n = d.notif;
  if (!n || !n.appareils.includes(E.moi.appareil.id)) return;
  if ((E.fil === d.fil && !document.hidden) || ATELIER.voit(d.fil)) return;
  if (BULLE.suit(d)) return;          // sa bulle de dialogue, au campement, montre déjà cette réponse
  const lien = `#/fil/${encodeURIComponent(d.fil)}`;
  const titreN = d.auteur === "guilde" ? "{{PRODUIT}}" : d.nom;
  if (n.mode === "systeme" && E.moi.push && document.visibilityState !== "visible") return;   // le push s'en charge
  if (n.mode === "discret" || document.visibilityState === "visible" || Notification?.permission !== "granted") {
    toast(`${titreN} : ${VIS.enMots(d.texte).slice(0, 140)}`, lien);
    return;
  }
  const reg = await navigator.serviceWorker?.getRegistration();
  const options = { body: d.texte.slice(0, 240), icon: "/s/icone-192.png", tag: d.fil, data: { url: "/" + lien } };
  if (reg) reg.showNotification(titreN, options); else new Notification(titreN, options);
}

// Flamou est-il devant toi ? Réduit, ou derrière une autre fenêtre : ses sons se taisent et ses agents passent à l'écran du PC.
// Sous Wayland, une fenêtre réduite se dit encore « visible » : perdre le clavier compte aussi, passé un instant.
const PAGE = Math.random().toString(36).slice(2, 12);
let ailleurs = false, minuteurAilleurs = 0, aLire = null;
const devantToi = () => !document.hidden && !ailleurs;
// Lu seulement si Flamou est devant toi : sinon la réponse reste à voir, et l'icône garde son « 1 » jusqu'à ton retour.
function noterLu(fil, id) {
  if (!devantToi()) { aLire = { ...aLire, [fil]: id }; return; }
  api(`/api/fils/${encodeURIComponent(fil)}/lu`, { methode: "POST", corps: { id } }).catch(() => {});
}
function presence() {
  if (aLire && devantToi()) { const l = aLire; aLire = null; for (const [fil, id] of Object.entries(l)) if (E.fil === fil || ATELIER.voit(fil)) noterLu(fil, id); }
  const visible = !document.hidden, agent = E.fil?.startsWith("prive:") ? E.fil.slice(6) : null;
  SONS.absent(!devantToi());
  api("/api/presence", { methode: "POST", corps: { visible, regarde: visible && document.hasFocus(), page: PAGE, devant: devantToi(), agent } }).catch(() => {});
}
function suivrePremierPlan() {
  const souris = matchMedia("(pointer: fine)").matches;      // un téléphone n'a pas d'autre fenêtre par-dessus
  addEventListener("focus", () => { clearTimeout(minuteurAilleurs); ailleurs = false; presence(); });
  addEventListener("blur", () => {
    clearTimeout(minuteurAilleurs);
    minuteurAilleurs = setTimeout(() => { ailleurs = souris && !document.hasFocus(); presence(); }, 700);
  });
  document.addEventListener("visibilitychange", () => { clearTimeout(minuteurAilleurs); ailleurs = false; presence(); });
  addEventListener("hashchange", () => setTimeout(presence, 600));      // l'agent de la conversation ouverte a changé
  addEventListener("pagehide", () => fetch("/api/presence", { method: "POST", keepalive: true, credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-Guilde": "1" }, body: JSON.stringify({ visible: false, page: PAGE, devant: false }) }).catch(() => {}));
}

// --- empreinte (clé d'accès) et notifications push ---------------------------------------------

const versBuf = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4)), (c) => c.charCodeAt(0)).buffer;
const versB64u = (b) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

function identifiantVersJSON(c) {
  const r = c.response;
  const j = { id: c.id, rawId: versB64u(c.rawId), type: c.type, authenticatorAttachment: c.authenticatorAttachment,
    clientExtensionResults: c.getClientExtensionResults ? c.getClientExtensionResults() : {}, response: { clientDataJSON: versB64u(r.clientDataJSON) } };
  if (r.attestationObject) {
    j.response.attestationObject = versB64u(r.attestationObject);
    j.response.transports = r.getTransports ? r.getTransports() : [];
  } else {
    j.response.authenticatorData = versB64u(r.authenticatorData);
    j.response.signature = versB64u(r.signature);
    j.response.userHandle = r.userHandle ? versB64u(r.userHandle) : null;
  }
  return j;
}

async function creerCle() {
  if (!window.PublicKeyCredential) throw new Error(t("app.x.ce_navigateur_ne_gere_pas", "Ce navigateur ne gère pas les clés d'accès."));
  const o = await api("/api/cle/options-creation", { methode: "POST" });
  o.challenge = versBuf(o.challenge); o.user.id = versBuf(o.user.id);
  (o.excludeCredentials || []).forEach((c) => { c.id = versBuf(c.id); });
  const c = await navigator.credentials.create({ publicKey: o });
  await api("/api/cle/creer", { methode: "POST", corps: identifiantVersJSON(c) });
}

async function deverrouiller() {
  const o = await api("/api/cle/options-connexion", { methode: "POST" });
  o.challenge = versBuf(o.challenge);
  (o.allowCredentials || []).forEach((c) => { c.id = versBuf(c.id); });
  const c = await navigator.credentials.get({ publicKey: o });
  await api("/api/cle/verifier", { methode: "POST", corps: identifiantVersJSON(c) });
}

async function activerPush() {
  if (!("PushManager" in window) || !navigator.serviceWorker) throw new Error(t("app.x.ce_navigateur_ne_gere_pas_2", "Ce navigateur ne gère pas les notifications push."));
  const p = await Notification.requestPermission();
  if (p !== "granted") throw new Error(t("app.x.notifications_refusees_dans_le_navigateur", "Notifications refusées dans le navigateur."));
  const reg = await navigator.serviceWorker.ready;
  let abo = await reg.pushManager.getSubscription();
  if (!abo) abo = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: versBuf(E.moi.vapid) });
  await api("/api/push", { methode: "POST", corps: abo.toJSON() });
  E.moi.push = true;
}

// La porte : verrou, appairage, premier lancement. Elle a sa propre place, à côté de la page : une page qui finit de
// se charger (ou son message d'erreur) ne peut plus l'effacer, avec son bouton.
function porte(nom, html) {
  const p = $("#porte");
  if (!p.hidden && p.dataset.nom === nom) return false;         // déjà là : on ne casse pas une saisie en cours
  for (const q of ["#menu", "#cote", "#retour", "#info-panneau", "#premier"]) $(q).hidden = true;
  document.body.classList.remove("conversation-ouverte", "avec-panneau", "au-feu");
  if ($("#modale").open) $("#modale").close();
  fermerFeuille();
  p.hidden = true; titre("{{PRODUIT}}");
  p.dataset.nom = nom; p.innerHTML = html; p.hidden = false; $("#vue").hidden = true; $("#panneau").hidden = true;
  return true;
}

function pageVerrou() {
  if (!porte("verrou", `<div class="page"><div class="carte" style="text-align:center">
      <img class="logo-page" src="/s/flamou-avatar.svg" alt="" width="82" height="111">
      <h3>${esc(t("app.verrou.titre", "{{PRODUIT}} est verrouillé"))}</h3><p class="doux">${esc(t("app.verrou.sous", "Pose ton doigt pour continuer (déverrouillé pour 12 heures)."))}</p>
      <div class="actions" style="justify-content:center"><button class="bouton principal" id="deverrouiller">${esc(t("app.verrou.bouton", "Déverrouiller avec l'empreinte"))}</button></div>
      <p class="doux">${esc(t("app.verrou.arret_note", "Le bouton pour tout arrêter, en haut, reste utilisable même verrouillé."))}</p></div></div>`)) return;
  $("#deverrouiller").addEventListener("click", async () => {
    try { await deverrouiller(); location.reload(); } catch (er) { erreur(er); }
  });
}

// --- appairage et démarrage ------------------------------------------------------------------

async function pageAppairage() {
  const code = location.pathname === "/appairer" ? location.hash.replace(/^#/, "") : "";
  const local = ["127.0.0.1", "localhost"].includes(location.hostname), mobile = matchMedia("(pointer: coarse)").matches;
  const cadre = (titre_, corps) => `<div class="page"><div class="carte" style="text-align:center">
    <img class="logo-page" src="/s/flamou-avatar.svg" alt="" width="82" height="111"><h3>${titre_}</h3>${corps}</div></div>`;
  const entrer = async (nom) => {
    await api("/api/appairer", { methode: "POST", corps: { code, nom } });
    history.replaceState(null, "", "/#/fils"); location.reload();
  };
  if (!porte("appairage", cadre("{{PRODUIT}}", `<p class="doux">${esc(t("app.appairage.instant", "Un instant…"))}</p>`))) return;
  $("#arret").hidden = true;
  const demande = cadre(esc(t("app.appairage.autoriser_titre", "Autoriser cet appareil")), `<p class="doux">${esc(t("app.appairage.autoriser_sous", "Il pourra ensuite parler à tes agents. Tu pourras lui retirer l'accès depuis le PC."))}</p>
      <label for="nom">${esc(t("app.appairage.nom_label", "Nom de l'appareil"))}</label><input type="text" id="nom" value="${esc(mobile ? t("app.appairage.telephone", "téléphone") : "PC")}">
      <div class="actions" style="justify-content:center"><button class="bouton principal" id="go">${esc(t("app.appairage.autoriser", "Autoriser"))}</button></div>`);
  if (code && local) {                 // ouvert par {{PRODUIT}} lui-même, sur ce PC : rien à demander
    if ((await fetch("/api/moi").catch(() => ({}))).ok) { location.replace("/"); return; }        // fenêtre déjà autorisée
    try { return await entrer("PC"); } catch { /* code déjà utilisé, ou trop vieux : on propose d'en ouvrir un autre */ }
  } else if (code) {
    $("#porte").innerHTML = demande;
    $("#go").addEventListener("click", () => entrer($("#nom").value).catch(erreur));
    return;
  }
  const { ici } = await fetch("/api/ici").then((r) => r.json()).catch(() => ({}));
  $("#porte").innerHTML = ici ? cadre(esc(t("app.appairage.nav_non_autorise", "Ce navigateur n'est pas encore autorisé")), `<p class="doux">${esc(t("app.appairage.nav_sous", "{{PRODUIT}} va s'ouvrir dans un nouvel onglet de ton navigateur habituel, sur ce PC."))}</p>
      <div class="actions" style="justify-content:center"><button class="bouton principal" id="ouvrir">${esc(t("app.appairage.ouvrir", "Ouvrir {{PRODUIT}}"))}</button></div>`)
    : cadre(esc(t("app.appairage.appareil_non_autorise", "Cet appareil n'est pas encore autorisé")), `<p>${t("app.appairage.appareil_sous_html", "Sur un appareil déjà autorisé, par exemple le PC, ouvre <b>Profil › Appareils</b> et affiche le QR code. Scanne-le ensuite avec cet appareil.")}</p>`);
  affichee(true);
  $("#ouvrir")?.addEventListener("click", async () => {
    try { await api("/api/ouvrir-ici", { methode: "POST" }); toast(t("app.x.regarde_le_nouvel_onglet_est", "Regarde le nouvel onglet : c'est lui qui est autorisé.")); } catch (er) { erreur(er); }
  });
}

// Après une mise à jour, l'ancienne version n'est effacée que lorsque la nouvelle s'est vraiment affichée (guilde/mise_a_jour.py).
function affichee(porte = false) {
  return fetch("/api/mises-a-jour/affichee", { method: "POST", headers: { "X-Guilde": "1", "Content-Type": "application/json" }, body: JSON.stringify({ porte }) })
    .then(() => porte || MAJ.charger()).catch(() => {});
}

async function demarrer() {
  await initI18n();
  onChangementLangue(() => { normaliserNomsAgents(); traduireDOM(document); try { montrerMoi(); rendreCote(); appliquerEtat(E.inst); } catch {} router(); });
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
  try { if (localStorage.getItem("moins-animations") === "1") document.body.classList.add("moins-animations"); } catch (e) { /* rien */ }
  appliquerColonne();
  brancherColonne();
  avec3D.then((m) => m?.demarrer3D());   // avatars en relief si l'appareil sait les dessiner (sinon, et sans bruit, ils restent en 2D)
  if (location.pathname === "/appairer") return pageAppairage();
  try { E.moi = await api("/api/moi"); } catch { return; }
  if (E.moi?.langue_definie && E.moi.langue_definie !== langueActuelle()) {
    await chargerLangue(E.moi.langue_definie, { memoriser: true, notifier: false });
  }
  if (E.moi.verrouille) { $("#arret").hidden = false; pageVerrou(); return affichee(); }
  let premier = !(await api("/api/agents")).agents.length;               // rien d'installé : la configuration, puis le feu
  if (premier && (await api("/api/bienvenue/etat").catch(() => null))?.termine) {      // déjà configuré : on ne recommence pas, l'équipe de base revient
    await api("/api/bienvenue/terminer", { methode: "POST" }).then(() => { premier = false; }).catch(() => {});
  }
  if (!premier) for (const q of ["#menu", "#cote", "#arret"]) $(q).hidden = false;
  montrerMoi();
  appliquerEtat(await api("/api/etat"));
  await chargerAgents();
  await chargerFils().catch(() => {});
  $("#filtre").addEventListener("input", filtrer);
  $("#info-panneau").addEventListener("click", () => E.fil && ouvrirPanneau(E.fil, true));
  $("#voile").addEventListener("click", fermerFeuille);
  SELECTEUR_MODELE.brancher();
  brancherEvenements();
  const paramsApercu = new URLSearchParams(location.search);
  const modeApercu = paramsApercu.get("apercu-controle");
  if (modeApercu) CONTROLE_PC.simuler({ agent: paramsApercu.get("agent") || undefined, outil: modeApercu === "terminal" ? "terminal" : "bureau_agir", guide: modeApercu === "guide" });
  if (paramsApercu.get("apercu-marche")) setTimeout(() => CONTROLE_PC.simuler({ agent: paramsApercu.get("agent") || undefined, outil: "bureau_agir", duree_ms: 2000, delai_retrait_ms: 450 }), 650);
  verifierDemandesTelephone().catch(() => {});      // une fenêtre téléphone en attente s'ouvre au retour
  suivrePremierPlan(); presence(); setInterval(presence, 30000);
  document.addEventListener("visibilitychange", () => document.body.classList.toggle("cachee", document.hidden));
  // {{PRODUIT}} a été mis à jour : la page se recharge quand tu passes à autre chose ou reviens, jamais au milieu d'un message ou d'une conversation à la voix.
  const rafraichirPage = () => { if (E.perimee && !ML.actif() && !document.querySelector("dialog[open]") && !$("#saisie textarea")?.value.trim() && !$(".pieces-attente")?.children.length) location.reload(); };
  document.addEventListener("visibilitychange", rafraichirPage); addEventListener("blur", rafraichirPage); addEventListener("focus", rafraichirPage);
  window.addEventListener("hashchange", router);
  MAJ.charger();
  RAP.charger().catch(() => {});      // ce qui a sonné pendant l'absence
  if (paramsApercu.get("bienvenue") === "1") return CHEMIN.premierLancement({ apercu: true }).catch(erreur);
  if (premier) {
    await CHEMIN.premierLancement().catch(erreur);
    if ($("#pp-racine button")) affichee();
    return;
  }
  router();
  if (E.moi.utilisateur.nom) annoncerBarre({ esc, api, toast }).then((dite) => NOUV.charger(!dite)).catch(() => {});
  else modale(formulaireMoi(E.moi.utilisateur, true));
}

demarrer();
