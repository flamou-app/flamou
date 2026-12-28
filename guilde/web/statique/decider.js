import { t } from "./i18n.js";
// « À décider » : tout ce qui attend l'accord de l'utilisateur, sur une seule page. Les autorisations des agents d'abord
// (les plus engageantes en tête, puis les plus anciennes), puis les tâches bloquées, les demandes de fusion et les propositions.
// Les cartes elles-mêmes (leur contenu) restent écrites dans app.js : ici, la page, ses sections, l'ancienneté et l'annulation d'un refus.

const MIN = 60000;
const DELAI_ANNULER = 6000;

// « 5 min », « 3 h », « 2 jours » : le temps depuis une date ISO. Vide si la date est illisible.
export function depuis(iso, maintenant = Date.now()) {
  const ts = new Date(iso).getTime();
  if (!iso || Number.isNaN(ts)) return "";
  const min = Math.max(0, Math.round((maintenant - ts) / MIN));
  if (min < 1) return "";
  if (min < 60) return t("decider.temps.min", "{n} min", { n: min });
  const h = Math.round(min / 60);
  if (h < 24) return t("decider.temps.h", "{n} h", { n: h });
  const j = Math.round(h / 24);
  return j > 1 ? t("decider.temps.jours", "{n} jours", { n: j }) : t("decider.temps.jour", "{n} jour", { n: j });
}

// « il y a 5 min » (ou « à l'instant ») et sa gravité : récent, long (plus de 30 min) ou très long (plus de 4 h).
export function age(iso, maintenant = Date.now()) {
  const ts = new Date(iso).getTime();
  if (!iso || Number.isNaN(ts)) return { texte: "", gravite: "recent" };
  const d = depuis(iso, maintenant), min = (maintenant - ts) / MIN;
  return { texte: d ? t("decider.age.il_y_a", "il y a {d}", { d }) : t("decider.age.instant", "à l'instant"), gravite: min > 240 ? "tres-long" : min > 30 ? "long" : "recent" };
}

// Ce qui engage le plus passe devant : argent, publication, téléphone ; puis par ancienneté (la plus ancienne d'abord).
export function urgence(v) {
  const g = v.details?.genre || "";
  return g === "achat" ? 0 : g === "publication" || g.startsWith("telephone") ? 1 : 2;
}
export const trier = (validations) => [...validations].sort((a, b) => urgence(a) - urgence(b) || a.id - b.id);
export const engage = (v) => urgence(v) < 2;

// Le genre de la demande : son icône et son nom, en tête de carte.
const NATURES = {
  mail_envoyer: ["enveloppe", "decider.nature.mail", "Mail"], mail_corbeille: ["corbeille", "decider.nature.suppression", "Suppression"], agenda_supprimer: ["corbeille", "decider.nature.suppression", "Suppression"], agenda_modifier: ["calendrier", "decider.nature.agenda", "Agenda"], nav_envoyer_message: ["bulle", "decider.nature.message", "Message"],
  supprimer_fichier: ["corbeille", "decider.nature.suppression", "Suppression"], forge_installer: ["etincelle", "decider.nature.installation", "Installation"], demander_outil: ["cle", "decider.nature.nouvel_outil", "Nouvel outil"],
  reviser_outils: ["cle", "decider.nature.outils", "Outils"], achat: ["panier", "decider.nature.achat", "Achat"], publication: ["megaphone", "decider.nature.publication", "Publication"],
  installation_3d: ["etincelle", "decider.nature.installation", "Installation"], installation: ["boite", "decider.nature.installation", "Installation"], telephone: ["telephone", "decider.nature.telephone", "Téléphone"], telephone_secret: ["cadenas", "decider.nature.mot_de_passe", "Mot de passe"],
};
export const nature = (v) => { const n = NATURES[v.details?.genre] || NATURES[v.outil] || ["main", "decider.nature.autorisation", "Autorisation"]; return [n[0], t(n[1], n[2])]; };

const pluriel = (n, un, plusieurs) => (n > 1 ? plusieurs : un);
export const phraseTotal = (n) => (n === 0 ? t("decider.total.zero", "Rien ne t'attend") : n === 1 ? t("decider.total.un", "1 chose t'attend") : t("decider.total.plusieurs", "{n} choses t'attendent", { n }));

export const _pour_tests = { depuis, age, urgence, trier, nature, phraseTotal };

export function decider({ E, api, esc, ico, av, toast, erreur, titre, chargerAgents, agentDe, calme, $, cartes, PR, brancher, router }) {
  const enAttente = new Set();         // refus annulables : la carte est cachée, le serveur ne sait encore rien

  // L'en-tête commun de toutes les cartes : genre et ancienneté, l'avatar de l'agent, qui demande quoi, et (facultatif) où.
  function entete({ agent, icone, genre, engage: urgent = false, date, phrase, ou = "" }) {
    const a = age(date);
    return '<div class="dec-haut"><span class="dec-genre' + (urgent ? " engage" : "") + '">' + ico(icone, 16) + " " + genre + "</span>"
      + (a.texte ? '<span class="dec-age ' + a.gravite + '" title="' + esc(date || "") + '">' + ico("horloge", 14) + " " + esc(a.texte) + "</span>" : "") + "</div>"
      + '<div class="dec-qui"><span class="dec-av">' + av("agent:" + agent, 56) + '</span><div class="dec-texte"><p class="dec-phrase">' + phrase + "</p>"
      + (ou ? '<p class="dec-ou">' + ou + "</p>" : "") + "</div></div>";
  }

  // Celui des autorisations : le genre de la demande, la tente concernée, le lien vers la conversation et le numéro.
  function tete(v, phrase) {
    const [icone, nom] = nature(v);
    const f = (E.fils || []).find((x) => x.id === v.fil);
    const racine = f && (f.projet ? (E.fils || []).find((x) => x.id === f.projet) : f);
    const lieu = !f ? "" : racine && racine.type === "salon" ? t("decider.lieu.tente", "Tente « {nom} » · ", { nom: esc(racine.nom) }) : t("decider.lieu.prive", "Conversation privée · ");
    return entete({ agent: v.agent, icone, genre: nom, engage: engage(v), date: v.cree_le, phrase,
      ou: lieu + (f ? '<span class="dec-fil"><a href="#/fil/' + encodeURIComponent(f.id) + '">' + esc(t("decider.ouvrir_conversation", "Ouvrir la conversation")) + '</a> · </span>' : "") + "V-" + v.id });
  }

  // Les deux grands boutons, puis les variantes (petits boutons de texte) si elles existent.
  const actions = (oui, plus = "", attrOui = 'data-decision="confirmer"', attrNon = 'data-decision="refuser"', non = t("decider.refuser", "Refuser")) =>
    '<div class="dec-actions"><button class="dec-btn oui" ' + attrOui + ">" + ico("coche", 20) + " " + oui + "</button>"
    + '<button class="dec-btn non" ' + attrNon + ">" + ico("croix", 20) + " " + non + "</button></div>" + (plus ? '<div class="dec-plus">' + plus + "</div>" : "");

  // Refuser se fait avec 6 secondes pour changer d'avis : la carte disparaît, le serveur n'est prévenu qu'après (ou dès qu'on quitte la page).
  function annuler(carte, envoyer, apres, texte) {
    const n = carte.dataset.n;
    carte.hidden = true; enAttente.add(n);
    const el = document.createElement("div");
    el.className = "toast dec-annuler";
    el.innerHTML = "<span>" + esc(texte) + '</span><button type="button" class="dec-annuler-btn">' + esc(t("decider.annuler", "Annuler")) + '</button>';
    $("#toasts").append(el);
    let fini = false, minuteur;
    const lacher = () => { window.removeEventListener("hashchange", valider); document.removeEventListener("visibilitychange", masque); el.remove(); };
    const valider = async () => {
      if (fini) return; fini = true; clearTimeout(minuteur); lacher();
      try { await envoyer(); enAttente.delete(n); apres(); }
      catch (er) { enAttente.delete(n); carte.hidden = false; erreur(er); }
    };
    const masque = () => { if (document.hidden) valider(); };
    el.querySelector("button").addEventListener("click", () => {
      if (fini) return; fini = true; clearTimeout(minuteur); lacher(); enAttente.delete(n); carte.hidden = false;
      carte.scrollIntoView({ block: "nearest", behavior: calme() ? "auto" : "smooth" });
    });
    minuteur = setTimeout(valider, DELAI_ANNULER);
    window.addEventListener("hashchange", valider); document.addEventListener("visibilitychange", masque);
  }

  const section = (id, icone, nom, nb, sous, corps, extra = "") => '<section class="dec-section" id="dec-' + id + '" aria-labelledby="dec-' + id + '-t">'
    + '<div class="dec-section-tete"><h2 id="dec-' + id + '-t">' + ico(icone, 22) + " " + nom + ' <span class="dec-nb">' + nb + "</span></h2>" + extra + "</div>"
    + (sous ? '<p class="dec-section-sous">' + sous + "</p>" : "") + corps + "</section>";

  function carteBloquee(ta) {
    const nom = esc(agentDe(ta.responsable)?.nom || ta.nom_responsable || ta.responsable), a = age(ta.maj_le);
    return '<div class="carte dec-carte dec-bloquee"><div class="dec-haut"><span class="dec-genre">' + ico("tache", 16) + " " + esc(t("decider.tache_bloquee", "Tâche bloquée")) + "</span>"
      + '<span class="dec-age ' + a.gravite + '">' + ico("horloge", 14) + " " + esc(a.texte) + "</span></div>"
      + '<div class="dec-qui"><span class="dec-av">' + av("agent:" + ta.responsable, 56) + '</span><div class="dec-texte"><p class="dec-phrase"><b>' + nom + "</b> " + esc(t("decider.est_bloque_sur", "est bloqué sur « "))
      + '<a href="#/tache/' + ta.id + '">' + esc(ta.titre) + "</a>" + esc(t("decider.fermer_guillemet", " »")) + "</p>"
      + '<p class="dec-ou">T-' + ta.id + "</p></div></div>"
      + (ta.raison_blocage ? '<p class="dec-raison">' + esc(ta.raison_blocage) + "</p>" : "")
      + actions(t("decider.relancer", "Relancer"), "", 'data-action="relancer" data-n="' + ta.id + '"', 'data-action="annuler-tache" data-n="' + ta.id + '"', t("decider.abandonner", "Abandonner")) + "</div>";
  }

  function carteSouvenir(x) {
    return '<div class="carte dec-carte dec-souvenir" data-import="' + x.id + '"><div class="dec-haut"><span class="dec-genre">' + ico("memoire", 16) + " " + esc(t("decider.souvenir_importe", "Souvenir importé")) + "</span></div>"
      + '<textarea rows="3" data-texte="' + x.id + '" aria-label="' + esc(t("decider.souvenir_texte_aria", "Texte du souvenir (modifiable)")) + '">' + esc(x.texte) + "</textarea>"
      + '<p class="dec-ou">' + esc(x.type) + " · " + esc(t("decider.depuis_source", "depuis {source}", { source: x.source })) + "</p>"
      + actions(t("decider.garder", "Garder"), "", 'data-action="import-un" data-id="' + x.id + '" data-etat="validee"', 'data-action="import-un" data-id="' + x.id + '" data-etat="refusee"') + "</div>";
  }

  const squelette = () => '<div class="page large dec-page" id="decider" aria-busy="true"><div class="dec-hero"><div class="dec-sq dec-sq-titre"></div></div>'
    + '<div class="dec-grille"><div class="dec-sq dec-sq-carte"></div><div class="dec-sq dec-sq-carte"></div></div></div>';

  function vide() {
    const visages = Object.keys(E.agents || {}).slice(0, 5).map((id) => '<span class="dec-visage">' + av("agent:" + id, 64) + "</span>").join("");
    return '<div class="page large dec-page" id="decider"><div class="dec-vide">' + (visages ? '<div class="dec-visages">' + visages + "</div>" : ico("coche", 40))
      + "<h2>" + esc(t("decider.rien_titre", "Rien à décider, tout roule")) + "</h2><p>" + esc(t("decider.rien_texte", "Tes agents avancent sans toi. Quand l'un d'eux aura besoin de ton accord pour payer, publier, envoyer un mail ou supprimer quelque chose, la demande arrivera ici.")) + '</p><a class="bouton principal dec-retour" href="#/fils">' + esc(t("decider.retour_campement", "Retour au campement")) + "</a></div></div>";
  }

  function panne(er) {
    return '<div class="page large dec-page" id="decider"><div class="dec-vide dec-panne">' + ico("attention", 40) + "<h2>" + esc(t("decider.panne_titre", "Impossible de charger tes demandes")) + "</h2><p>" + esc(er?.message || t("decider.panne_serveur", "Le serveur ne répond pas.")) + '</p><button class="bouton principal dec-retour" data-dec-reessayer>' + esc(t("decider.reessayer", "Réessayer")) + "</button></div></div>";
  }

  async function vue() {
    titre(t("nav.a_decider", "À décider"));
    if (!$("#decider")) $("#vue").innerHTML = squelette();
    let d;
    try {
      await chargerAgents();
      const [V, L, T, I, R, P, J] = await Promise.all([api("/api/validations"), api("/api/lecons"), api("/api/taches"), api("/api/import"),
        api("/api/retours-impression"), api("/api/pr"), Promise.resolve(cartes.installations ? cartes.installations() : []).catch(() => [])]);
      d = { validations: trier(V.validations.filter((v) => !enAttente.has(String(v.id)))), lecons: L.lecons, bloquees: T.taches.filter((t) => t.statut === "bloquee"),
        propositions: I.propositions, retours: R.retours, defauts: R.defauts, projets: P.projets, installations: J };
    } catch (er) {
      $("#vue").innerHTML = panne(er);
      $("#vue").querySelector("[data-dec-reessayer]").addEventListener("click", () => { $("#vue").innerHTML = ""; vue(); });
      return;
    }
    PR().projets = d.projets;
    const nbPR = d.projets.reduce((n, x) => n + x.prs.length, 0);
    const total = d.validations.length + d.bloquees.length + nbPR + d.retours.length + d.lecons.length + d.propositions.length;
    if (!total && !d.projets.length && !d.installations.length) { $("#vue").innerHTML = vide(); return; }

    const sections = [];
    if (d.validations.length) sections.push(["autorisations", "cadenas", t("decider.section.autorisations", "Autorisations"), d.validations.length,
      t("decider.section.autorisations_sous", "Ils attendent ton accord avant d'agir. L'argent et les publications d'abord, puis les plus anciennes."),
      '<div class="dec-grille">' + d.validations.map((v) => cartes.validation(v)).join("") + "</div>"]);
    if (d.installations.length) sections.push(["installations", "boite", t("decider.section.installations", "Installations"), d.installations.length,
      t("decider.section.installations_sous", "Des outils en cours d'installation sur ton PC, ou à reprendre."), '<div class="dec-grille">' + d.installations.join("") + "</div>"]);
    if (d.bloquees.length) sections.push(["bloquees", "attention", t("decider.section.bloquees", "Tâches bloquées"), d.bloquees.length, t("decider.section.bloquees_sous", "Un agent n'avance plus : relance-le ou annule la tâche."),
      '<div class="dec-grille">' + d.bloquees.map(carteBloquee).join("") + "</div>"]);
    if (d.projets.length) sections.push(["fusions", "fil", t("decider.section.pr", "Demandes de fusion"), nbPR, t("decider.section.pr_sous", "Des changements de code proposés par tes agents, à fusionner ou refuser."), '<div id="prs">' + cartes.pr() + "</div>"]);
    if (d.retours.length) sections.push(["impressions", "imprimante", t("decider.section.retours", "Tes impressions"), d.retours.length,
      t("decider.section.retours_sous", "Une pièce tranchée par un agent. Dis-lui comment elle est sortie : il le garde avec ses réglages et s'en sert la prochaine fois."),
      '<div class="dec-grille">' + d.retours.map((x) => cartes.retour(x, d.defauts)).join("") + "</div>"]);
    if (d.lecons.length) sections.push(["identite", "main", t("decider.section.lecons", "Ajouts à leur identité"), d.lecons.length,
      t("decider.section.lecons_sous", "Ce qu'un agent a appris, en étant corrigé ou en fin de tâche. Retouche le texte si besoin, puis choisis s'il vaut pour lui ou pour toute l'équipe."),
      '<div class="dec-grille">' + d.lecons.map((l) => cartes.proposition(l)).join("") + "</div>"]);
    if (d.propositions.length) sections.push(["souvenirs", "memoire", t("decider.section.souvenirs", "Souvenirs importés"), d.propositions.length, "",
      '<div class="dec-grille">' + d.propositions.slice(0, 60).map(carteSouvenir).join("") + "</div>"
      + (d.propositions.length > 60 ? '<p class="dec-section-sous">' + esc(t("decider.souvenirs_autres", "… et {n} autres après celles-ci.", { n: d.propositions.length - 60 })) + "</p>" : ""),
      '<div class="dec-section-actions"><button class="bouton" data-action="import-tout" data-etat="refusee">' + esc(t("decider.tout_refuser", "Tout refuser")) + '</button>'
      + '<button class="bouton principal" data-action="import-tout" data-etat="validee">' + esc(t("decider.tout_garder", "Tout garder")) + '</button></div>']);

    const plusAncienne = d.validations.reduce((m, v) => (m && new Date(m) < new Date(v.cree_le) ? m : v.cree_le), "");
    const attente = plusAncienne ? depuis(plusAncienne) : "";
    const sous = d.validations.length
      ? t("decider.sous_accord", "Rien ne part sans ton accord.") + (attente ? t("decider.sous_attente", " La plus ancienne demande attend depuis {attente}.", { attente }) : "")
      : t("decider.sous_defaut", "Ce que tes agents ne peuvent pas décider à ta place.");
    const aller = sections.length > 1 ? '<nav class="dec-aller" aria-label="' + esc(t("decider.aller_section", "Aller à une section")) + '">' + sections.map(([id, icone, nom, nb]) =>
      '<button type="button" class="dec-pastille" data-dec-aller="dec-' + id + '">' + ico(icone, 16) + " " + nom + " <span>" + nb + "</span></button>").join("") + "</nav>" : "";
    $("#vue").innerHTML = '<div class="page large dec-page" id="decider"><header class="dec-hero"><div><h1 class="dec-total">' + phraseTotal(total) + '</h1><p class="dec-sous">'
      + sous + "</p></div>" + aller + "</header>" + sections.map((s) => section(...s)).join("") + "</div>";
    brancher($("#vue"), () => router(), { annuler });
    $("#vue").querySelectorAll("[data-dec-aller]").forEach((b) => b.addEventListener("click", () =>
      document.getElementById(b.dataset.decAller)?.scrollIntoView({ block: "start", behavior: calme() ? "auto" : "smooth" })));
  }

  return { vue, tete, entete, actions, annuler };
}
