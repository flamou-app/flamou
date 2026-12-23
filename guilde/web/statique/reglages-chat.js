import { t } from "./i18n.js";
// Réglages de la conversation, à droite du champ de saisie : autonomie de l'agent, recherche en ligne, raisonnement.
// Les trois viennent de l'API /api/fils/<fil>/reglages-chat. Mise à jour optimiste, puis le serveur a le dernier mot.
// Même vocabulaire que l'accueil guidé (Prudent / Équilibré / Autonome, mêmes cartes à pastille).

export const NIVEAUX = {
  prudent: { libelle: "Prudent", barres: 1 },
  equilibre: { libelle: "Équilibré", barres: 2 },
  autonome: { libelle: "Autonome", barres: 3 },
  mixte: { libelle: "Selon l'agent", barres: 0 },
};
const ORDRE = ["prudent", "equilibre", "autonome"];
const COURT = { prudent: "Prudent", equilibre: "Équilibré", autonome: "Autonome" };

const libelleDe = (etat, niveau) => (etat?.autonomie?.choix || []).find((c) => c.id === niveau)?.libelle || NIVEAUX[niveau]?.libelle || "";

// Le réglage tel qu'il serait si le serveur acceptait la demande (affiché tout de suite, corrigé par la réponse).
export function appliquer(etat, patch) {
  if (!etat) return etat;
  const suite = { ...etat, autonomie: { ...etat.autonomie }, recherche_en_ligne: { ...etat.recherche_en_ligne }, raisonnement: { ...etat.raisonnement } };
  if (patch.autonomie) {
    const n = patch.autonomie;
    suite.autonomie.agents = (etat.autonomie.agents || []).map((a) => (!patch.agent || a.id === patch.agent ? { ...a, niveau: n, libelle: libelleDe(etat, n) } : a));
    const niveaux = new Set(suite.autonomie.agents.map((a) => a.niveau));
    suite.autonomie.niveau = niveaux.size === 1 ? [...niveaux][0] : suite.autonomie.agents.length ? "mixte" : n;
    suite.autonomie.libelle = suite.autonomie.niveau === "mixte" ? NIVEAUX.mixte.libelle : libelleDe(etat, suite.autonomie.niveau);
  }
  if (typeof patch.recherche_en_ligne === "boolean") suite.recherche_en_ligne.actif = patch.recherche_en_ligne;
  if (typeof patch.raisonnement === "boolean") suite.raisonnement.actif = patch.raisonnement;
  return suite;
}

const barres = (niveau) => {
  const n = NIVEAUX[niveau]?.barres ?? 0;
  return '<span class="rc-barres n' + n + ' ' + (NIVEAUX[niveau] ? niveau : "") + '" aria-hidden="true"><i></i><i></i><i></i></span>';
};

const SOUS = {
  recherche_en_ligne: "L'agent s'informe en ligne avant de répondre",
  raisonnement: "L'agent réfléchit plus avant de répondre",
};

const etatBascule = (r) => (!r.disponible ? t("rc.indisponible", "Indisponible : {raison}", { raison: r.raison || t("rc.pas_pour_le_moment", "pas pour le moment") }) : r.actif ? t("rc.activee", "Activée") : t("rc.desactivee", "Désactivée"));

// Les deux bascules (globe, ampoule), à gauche du micro.
export function barreHtml(etat, { esc, ico }) {
  const bascule = (cle, icone, nom, r) => {
    const indispo = !r.disponible, sous = cle === "recherche_en_ligne" ? t("rc.aide.recherche", SOUS.recherche_en_ligne) : cle === "raisonnement" ? t("rc.aide.raisonnement", SOUS.raisonnement) : SOUS[cle], etatTxt = etatBascule(r);
    return '<button type="button" class="rc-bascule rc-' + cle + (r.actif && !indispo ? " actif" : "") + (indispo ? " indispo" : "") + '" data-rc="' + cle + '"' +
      ' data-tip="' + esc(nom) + '" data-tip-sous="' + esc(sous) + '" data-tip-etat="' + esc(etatTxt) + '" data-tip-id="rc-' + cle + '"' +
      ' aria-pressed="' + (r.actif && !indispo ? "true" : "false") + '"' + (indispo ? ' aria-disabled="true"' : "") +
      ' aria-label="' + esc(nom + (indispo ? ". " + etatTxt : "")) + '">' + ico(icone, 20) +
      (indispo ? '<span class="rc-badge" aria-hidden="true">' + ico("cadenas", 10) + "</span>" : r.actif ? '<span class="rc-badge" aria-hidden="true">' + ico("coche", 10) + "</span>" : "") + "</button>";
  };
  return bascule("recherche_en_ligne", "globe", t("rc.recherche_web", "Recherche sur le web"), etat.recherche_en_ligne) +
    bascule("raisonnement", "ampoule", t("rc.raisonnement", "Raisonnement"), etat.raisonnement);
}

// La pastille d'autonomie, tout à droite après le bouton d'envoi.
export function puceHtml(etat, { esc, ico }) {
  const niv = etat.autonomie.niveau, lib = t("rc." + niv, etat.autonomie.libelle || NIVEAUX[niv]?.libelle || "");
  return '<button type="button" class="rc-puce" data-rc="autonomie" aria-haspopup="dialog" aria-expanded="false" aria-label="' + esc(t("rc.autonomie_label", "Autonomie : {lib}", { lib })) + '"' +
    ' data-tip="' + esc(t("rc.autonomie_label", "Autonomie : {lib}", { lib })) + '" data-tip-sous="' + esc(t("rc.autonomie_sous", "Ce que l'agent fait sans te demander")) + '" data-tip-id="rc-autonomie">' +
    barres(niv) + '<span class="rc-lib">' + esc(lib) + "</span>" + ico("chevron", 11, "chevron") + "</button>";
}

export function menuHtml(etat, { esc, ico, av, salon, nomFil }) {
  const a = etat.autonomie, choix = a.choix || [], agents = a.agents || [];
  const niv = (c) => '<button type="button" role="radio" aria-checked="' + (a.niveau === c.id) + '" class="pp-option rc-niveau' + (a.niveau === c.id ? " actif" : "") + '" data-niveau="' + esc(c.id) + '">' +
    '<span class="pp-radio-cercle" aria-hidden="true"><i></i></span><span class="pp-option-corps"><span class="pp-option-tete"><b>' + esc(c.libelle) + "</b>" +
    '<span class="rc-etiquettes">' + (c.id === "equilibre" ? '<span class="pp-badge accent">' + esc(t("rc.recommande", "Recommandé")) + '</span>' : "") +
    (c.id === "autonome" ? '<span class="pp-badge rc-expres">' + esc(t("rc.avance", "Avancé")) + '</span>' : "") + "</span></span>" +
    '<span class="pp-option-detail">' + esc(c.resume) + "</span></span></button>";
  const parAgent = '<p class="rc-sous">' + esc(t("rc.agent_par_agent", "Agent par agent")) + '</p><div class="rc-agents">' + agents.map((x) =>
    '<div class="rc-agent"><span class="rc-agent-qui">' + av("agent:" + x.id, 32) + "<b>" + esc(x.nom) + "</b></span>" +
    '<div class="rc-segment" role="group" aria-label="' + esc(t("rc.autonomie_de", "Autonomie de {nom}", { nom: x.nom })) + '">' + ORDRE.map((id) =>
      '<button type="button" data-agent="' + esc(x.id) + '" data-niveau="' + id + '" aria-pressed="' + (x.niveau === id) + '" class="' + (x.niveau === id ? "actif " : "") + id + '">' + t("rc." + id, COURT[id]) + "</button>").join("") + "</div></div>").join("") + "</div>";
  const tous = '<div class="rc-segment rc-niveaux" role="radiogroup" aria-label="' + esc(t("rc.autonomie_tous_aria", "Autonomie pour tous les membres")) + '">' + choix.map((c) =>
    '<button type="button" role="radio" aria-checked="' + (a.niveau === c.id) + '" data-niveau="' + esc(c.id) + '" class="' + (a.niveau === c.id ? "actif" : "") + '">' + esc(c.libelle) + "</button>").join("") + "</div>" +
    '<dl class="rc-legende">' + choix.map((c) => "<dt>" + esc(c.libelle) + "</dt><dd>" + esc(c.resume) + "</dd>").join("") + "</dl>";
  const titre = salon ? esc(t("rc.autonomie_salon", "Autonomie dans ce salon")) : esc(t("rc.autonomie_de", "Autonomie de {nom}", { nom: agents[0]?.nom || nomFil || t("rc.l_agent", "l'agent") }));
  return '<div class="rc-tete"><b>' + titre + '</b><button type="button" class="rond" data-rc-fermer aria-label="' + esc(t("rc.fermer", "Fermer")) + '">' + ico("croix", 16) + "</button></div>" +
    (salon ? '<p class="rc-sous">' + esc(t("rc.pour_tous", "Pour tous les membres")) + (a.niveau === "mixte" ? ' <span class="pp-badge">' + esc(t("rc.mixte", "Selon l\'agent")) + '</span>' : "") + "</p>" : "") +
    (salon ? tous : '<div class="rc-niveaux" role="radiogroup" aria-label="' + esc(t("rc.niveau_autonomie", "Niveau d'autonomie")) + '">' + choix.map(niv).join("") + "</div>") +
    (salon && agents.length > 1 ? parAgent : "") +
    (a.note ? '<p class="rc-note">' + ico("bouclier", 16) + "<span>" + esc(a.note) + "</span></p>" : "");
}

// Infobulles : un seul bandeau pour tout élément portant data-tip (+ data-tip-sous, data-tip-etat, data-tip-actif).
// Souris (court délai), clavier (focus visible), appui long sur tactile ; Échap ferme ; se retourne en bas s'il manque de la place.
export function infobulles() {
  let el = null, cible = null, delai = 0, fin = 0, longAppui = 0, avaleClic = false;
  // Si l'élément change pendant que sa bulle est là (le micro devient « Arrêter la dictée »), la bulle suit.
  const suivi = new MutationObserver(() => { if (cible?.isConnected) montrer(cible); });
  const cibleDe = (n) => n?.closest?.("[data-tip]");
  const ligne = (cls, txt) => { const s = document.createElement("span"); s.className = cls; s.textContent = txt; return s; };
  function placer() {
    const r = cible.getBoundingClientRect(), w = el.offsetWidth, h = el.offsetHeight;
    let haut = r.top - h - 10; if (haut < 8) haut = r.bottom + 10;
    el.style.top = Math.round(Math.max(8, Math.min(innerHeight - h - 8, haut))) + "px";
    el.style.left = Math.round(Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2))) + "px";
  }
  function montrer(c) {
    if (document.body.classList.contains("rc-ouvert") || !c?.isConnected) return;
    if (!el) { el = document.createElement("div"); el.id = "infobulle"; el.className = "infobulle"; el.setAttribute("role", "tooltip"); document.body.append(el); }
    if (cible && cible !== c) cible.removeAttribute("aria-describedby");
    cible = c;
    suivi.disconnect(); suivi.observe(c, { attributes: true, attributeFilter: ["class", "data-tip", "data-tip-sous", "data-tip-etat"] });
    const actif = c.dataset.tipActif && c.classList.contains("enregistre");
    el.replaceChildren(ligne("ib-titre", actif ? c.dataset.tipActif : c.dataset.tip));
    const sous = actif ? "" : c.dataset.tipSous;
    if (sous && (!c.dataset.tipFin || matchMedia("(pointer: fine)").matches)) el.append(ligne("ib-sous", sous));
    if (c.dataset.tipEtat) el.append(ligne("ib-etat" + (/^(Indispo|Unavail)/.test(c.dataset.tipEtat) ? " indispo" : ""), c.dataset.tipEtat));
    el.hidden = false; c.setAttribute("aria-describedby", "infobulle");
    placer();
  }
  function cacher() {
    clearTimeout(delai); clearTimeout(fin); clearTimeout(longAppui); suivi.disconnect();
    if (el) el.hidden = true;
    cible?.removeAttribute("aria-describedby"); cible = null;
  }
  const mettreAJour = () => {
    if (!cible) return;
    const id = cible.dataset.tipId, nv = cible.isConnected ? cible : id && document.querySelector('[data-tip-id="' + id + '"]');
    nv ? montrer(nv) : cacher();
  };
  document.addEventListener("pointerover", (e) => {
    if (e.pointerType !== "mouse") return;
    const c = cibleDe(e.target); if (!c || c === cible) return;
    clearTimeout(delai); delai = setTimeout(() => montrer(c), 260);
  });
  document.addEventListener("pointerout", (e) => {
    if (e.pointerType !== "mouse") return;
    const c = cibleDe(e.target); if (c && !c.contains(e.relatedTarget)) cacher();
  });
  document.addEventListener("pointerdown", (e) => {
    const c = cibleDe(e.target);
    if (e.pointerType === "mouse") { cacher(); return; }
    clearTimeout(longAppui);
    if (!c) { cacher(); return; }
    longAppui = setTimeout(() => { avaleClic = true; montrer(c); fin = setTimeout(cacher, 2800); }, 450);
  });
  for (const t of ["pointerup", "pointercancel", "pointermove"]) document.addEventListener(t, (e) => { if (e.pointerType !== "mouse" && (t !== "pointermove" || Math.abs(e.movementX) + Math.abs(e.movementY) > 6)) clearTimeout(longAppui); });
  document.addEventListener("click", (e) => { if (avaleClic) { avaleClic = false; if (cibleDe(e.target)) { e.preventDefault(); e.stopPropagation(); } } }, true);
  document.addEventListener("contextmenu", (e) => { if (cibleDe(e.target) && matchMedia("(pointer: coarse)").matches) e.preventDefault(); });
  document.addEventListener("focusin", (e) => { const c = cibleDe(e.target); if (c && c.matches(":focus-visible")) montrer(c); });
  document.addEventListener("focusout", (e) => { if (cibleDe(e.target)) cacher(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") cacher(); });
  addEventListener("scroll", cacher, true); addEventListener("resize", cacher);
  return { maj: mettreAJour, cacher };
}

export function reglagesChat({ E, api, esc, ico, av, toast, erreur, confirmer = (t) => confirm(t) }) {
  const $ = (s, r = document) => r.querySelector(s);
  let S = null;          // { fil, type, etat, attente, file }
  let ouvert = null;     // le menu ouvert : { bouton }
  const url = (fil) => "/api/fils/" + encodeURIComponent(fil) + "/reglages-chat";
  const infos = infobulles();
  const petit = () => matchMedia("(max-width: 799px)").matches;

  function dessiner() {
    const z = $("#rc-barre");
    if (!z || !S?.etat) return;
    z.innerHTML = barreHtml(S.etat, { esc, ico });
    z.removeAttribute("aria-busy");
    const p = $("#rc-auto"); if (p) p.innerHTML = puceHtml(S.etat, { esc, ico });
    if (ouvert) { $("#rc-auto .rc-puce")?.setAttribute("aria-expanded", "true"); ouvert.bouton = $("#rc-auto .rc-puce"); redessinerMenu(); }
    infos?.maj();
  }

  async function monter(f) {
    fermer();
    S = { fil: f.id, type: f.type, etat: null, attente: 0, file: Promise.resolve() };
    const mien = S;
    const z = $("#rc-barre");
    if (!z) { S = null; return; }
    const surClic = (e) => { const b = e.target.closest("[data-rc]"); if (b) clic(b); };
    z.addEventListener("click", surClic); $("#rc-auto")?.addEventListener("click", surClic);
    try {
      const d = await api(url(f.id));
      if (S !== mien || !$("#rc-barre")) return;
      S.etat = d; dessiner();
    } catch { if (S === mien) { $("#rc-barre")?.remove(); $("#rc-auto")?.remove(); $("#saisie")?.classList.remove("avec-reglages"); } }
  }

  function clic(b) {
    const cle = b.dataset.rc;
    if (cle === "autonomie") { if (ouvert) fermer(); else ouvrirMenu(b); return; }
    const r = S?.etat?.[cle];
    if (!r) return;
    if (!r.disponible) { toast(r.raison || t("rc.indispo_moment", "Indisponible pour le moment.")); return; }
    envoyer({ [cle]: !r.actif });
  }

  // Affiche tout de suite, envoie, puis garde la réponse du serveur ; en cas d'échec, on relit l'état réel et on le dit.
  function envoyer(patch) {
    const moi = S; if (!moi?.etat) return;
    const avant = moi.etat;
    moi.etat = appliquer(avant, patch); moi.attente++; dessiner();
    moi.file = moi.file.then(async () => {
      try {
        const r = await api(url(moi.fil), { methode: "PATCH", corps: patch });
        if (S === moi) moi.etat = r;
      } catch (er) {
        erreur(er);
        if (S === moi) moi.etat = await api(url(moi.fil)).catch(() => avant);
      } finally { moi.attente--; if (S === moi) dessiner(); }
    });
  }

  function choisir(niveau, agent) {
    const a = S?.etat?.autonomie; if (!a) return;
    const nom = agent ? (a.agents.find((x) => x.id === agent)?.nom || agent) : null;
    const dejaTous = !agent && a.niveau === niveau, deja = agent && a.agents.find((x) => x.id === agent)?.niveau === niveau;
    if (dejaTous || deja) return;
    if (niveau === "autonome" && !confirmer(t("rc.confirmer_autonome", "{nom} : lancer des commandes sans ton accord, même hors de son dossier protégé ?", { nom: nom || t("rc.l_agent", "L'agent") }))) return;
    envoyer(agent ? { autonomie: niveau, agent } : { autonomie: niveau });
    if (S.type !== "salon") fermer(true);
  }

  // --- menu : petite fenêtre au-dessus du champ (PC) ou feuille du bas (téléphone) ---
  function ouvrirMenu(bouton) {
    if (!S?.etat) return;
    let v = $("#rc-voile");
    if (!v) { v = document.createElement("div"); v.id = "rc-voile"; v.className = "rc-voile"; v.addEventListener("click", () => fermer(true)); document.body.append(v); }
    let m = $("#rc-menu");
    if (!m) {
      m = document.createElement("div"); m.id = "rc-menu"; m.className = "rc-menu verre"; m.setAttribute("role", "dialog"); m.setAttribute("aria-modal", "false");
      m.setAttribute("aria-label", t("rc.autonomie_agent_aria", "Autonomie de l'agent"));
      m.addEventListener("click", (e) => {
        if (e.target.closest("[data-rc-fermer]")) { fermer(true); return; }
        const b = e.target.closest("[data-niveau]"); if (b) choisir(b.dataset.niveau, b.dataset.agent || null);
      });
      m.addEventListener("keydown", (e) => {
        if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
        const liste = [...m.querySelectorAll(".rc-niveaux [role=radio]")], i = liste.indexOf(document.activeElement);
        if (i < 0) return;
        e.preventDefault(); liste[(i + (e.key === "ArrowDown" ? 1 : liste.length - 1)) % liste.length].focus();
      });
      document.body.append(m);
    }
    infos.cacher();
    ouvert = { bouton };
    bouton.setAttribute("aria-expanded", "true");
    redessinerMenu(); placer(bouton);
    m.hidden = false; v.hidden = false;
    document.body.classList.add("rc-ouvert");
    (m.querySelector('[role=radio][aria-checked="true"]') || m.querySelector("[role=radio]"))?.focus({ preventScroll: true });
    document.addEventListener("keydown", surTouche, true);
    addEventListener("resize", surTaille);
  }

  function redessinerMenu() {
    const m = $("#rc-menu"); if (!m || !S?.etat || !ouvert) return;
    const f = document.activeElement, cle = m.contains(f) ? (f.dataset.agent ? "[data-agent=\"" + CSS.escape(f.dataset.agent) + "\"][data-niveau=\"" + f.dataset.niveau + "\"]" : f.dataset.niveau ? ".rc-niveaux [data-niveau=\"" + f.dataset.niveau + "\"]" : null) : null;
    m.innerHTML = menuHtml(S.etat, { esc, ico, av, salon: S.type === "salon", nomFil: E.filInfo?.nom });
    if (cle) m.querySelector(cle)?.focus({ preventScroll: true });
  }

  function placer(bouton) {
    const m = $("#rc-menu"); if (!m) return;
    const r = bouton.getBoundingClientRect();
    m.style.setProperty("--rc-bas", Math.round(innerHeight - r.top + 10) + "px");
    m.style.setProperty("--rc-gauche", Math.round(Math.max(12, Math.min(innerWidth - 392 - 12, r.right - 392))) + "px");   // aligné à droite sur la pastille
  }

  const surTouche = (e) => { if (e.key === "Escape" && ouvert) { e.stopPropagation(); fermer(true); } };
  const surTaille = () => { if (ouvert) { petit() ? null : placer(ouvert.bouton); } };

  function fermer(rendreLeFocus = false) {
    if (!ouvert) return;
    const b = ouvert.bouton; ouvert = null;
    $("#rc-menu") && ($("#rc-menu").hidden = true); $("#rc-voile") && ($("#rc-voile").hidden = true);
    document.body.classList.remove("rc-ouvert");
    $("#rc-auto .rc-puce")?.setAttribute("aria-expanded", "false");
    document.removeEventListener("keydown", surTouche, true);
    removeEventListener("resize", surTaille);
    if (rendreLeFocus) ($("#rc-auto .rc-puce") || b)?.focus({ preventScroll: true });
  }

  // Un autre appareil (ou cette conversation, côté serveur) a changé un réglage.
  function recevoir(d) {
    if (!S?.etat) return;
    const { type, ...etat } = d;
    if (d.fil === S.fil) { if (!S.attente) { S.etat = etat; dessiner(); } return; }
    // L'autonomie est celle de l'agent : un salon qui l'a pour membre se relit.
    const id = String(d.fil || "").startsWith("prive:") ? d.fil.slice(6) : null;
    if (id && S.type !== "prive" && (S.etat.autonomie.agents || []).some((x) => x.id === id) && !S.attente) {
      const moi = S; api(url(S.fil)).then((r) => { if (S === moi && !moi.attente) { moi.etat = r; dessiner(); } }).catch(() => {});
    }
  }

  return { monter, recevoir, fermer, _etat: () => S?.etat };
}

export const _pour_tests = { appliquer, barreHtml, puceHtml, menuHtml, NIVEAUX };

