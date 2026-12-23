import { t, langueLocale, langueActuelle } from "./i18n.js";
// Bibliothèque d'un agent : #/agent/<id>/bibliotheque. Les photos, vidéos, liens et fichiers échangés avec lui,
// regroupés par période, avec favoris (synchronisés entre le PC et le téléphone).

const normaliser = (s) => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
const CATEGORIES = [
  { id: "tout", nom: "Tout" },
  { id: "media", nom: "Médias" },
  { id: "lien", nom: "Liens" },
  { id: "fichier", nom: "Fichiers" },
];
const PERIODES = ["Aujourd'hui", "Cette semaine", "Ce mois-ci", "Plus ancien"];
const JOUR = 86400000;

function taille(octets) {
  const n = Number(octets) || 0;
  if (n <= 0) return "";
  if (n < 1024) return n + " o";
  const en = langueActuelle() === "en";
  if (n < 1048576) return Math.round(n / 1024) + (en ? " KB" : " Ko");
  if (n < 1073741824) return (en ? (n / 1048576).toFixed(n < 10485760 ? 1 : 0) : (n / 1048576).toFixed(n < 10485760 ? 1 : 0).replace(".", ",")) + (en ? " MB" : " Mo");
  return (en ? (n / 1073741824).toFixed(1) : (n / 1073741824).toFixed(1).replace(".", ",")) + (en ? " GB" : " Go");
}

const jourDe = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();

function periode(iso, maintenant = new Date()) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return PERIODES[3];
  const ecart = Math.round((jourDe(maintenant) - jourDe(d)) / JOUR);
  if (ecart <= 0) return PERIODES[0];
  if (ecart < 7) return PERIODES[1];
  if (d.getFullYear() === maintenant.getFullYear() && d.getMonth() === maintenant.getMonth()) return PERIODES[2];
  return PERIODES[3];
}

function dateRelative(iso, maintenant = new Date()) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const ecart = Math.round((jourDe(maintenant) - jourDe(d)) / JOUR);
  if (ecart <= 0) return t("bib.date.aujourdhui", "aujourd'hui");
  if (ecart === 1) return t("bib.date.hier", "hier");
  if (ecart < 7) return t("bib.date.jours", "il y a {n} jours", { n: ecart });
  const opts = d.getFullYear() === maintenant.getFullYear() ? { day: "numeric", month: "short" } : { day: "numeric", month: "short", year: "numeric" };
  return d.toLocaleDateString(langueLocale(), opts);
}

const urlSure = (el) => (el.categorie === "lien" ? /^https?:\/\//i.test(el.url) : String(el.url || "").startsWith("/api/pieces/")) ? el.url : "";
const estVideo = (el) => String(el.mime || "").startsWith("video/");

// Un nom long : le début se tronque, la fin (avec l'extension) reste lisible.
function nomCoupe(nom, esc) {
  nom = String(nom || "");
  if (nom.length <= 44) return esc(nom);
  const cut = nom.length - 16;
  return '<span class="nom-debut">' + esc(nom.slice(0, cut)) + '</span><span class="nom-fin">' + esc(nom.slice(cut)) + "</span>";
}
const icone3d = (t, ico, n) => (t.genre === "modele3d" ? '<b class="ico-3d">3D</b>' : ico(t.icone, n));

function typeFichier(el) {
  const m = String(el.mime || "").toLowerCase();
  const ext = (String(el.nom || "").match(/\.([A-Za-z0-9]{1,5})$/) || [])[1];
  if (/^(glb|gltf|obj|stl|ply|fbx|3mf)$/i.test(ext || "")) return { icone: "boite", nom: t("bib.type.modele3d", "Modèle 3D"), genre: "modele3d" };
  if (m === "application/pdf") return { icone: "texte", nom: "PDF" };
  if (m.startsWith("audio/")) return { icone: "hautparleur", nom: t("bib.type.audio", "Audio") };
  if (m.startsWith("text/")) return { icone: "texte", nom: ext ? ext.toUpperCase() : t("bib.type.texte", "Texte") };
  if (m.includes("zip") || m.includes("compressed") || m.includes("tar")) return { icone: "boite", nom: ext ? ext.toUpperCase() : t("bib.type.archive", "Archive") };
  return { icone: "document", nom: ext ? ext.toUpperCase() : (m.split("/")[1] || t("bib.type.fichier", "Fichier")).toUpperCase().slice(0, 8) };
}

function domaine(url) {
  try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; }
}

export function bibliotheque({ E, api, esc, ico, av, toast, erreur, titre, chargerAgents }) {
  const $ = (s, r = document) => r.querySelector(s);

  let agentId = null;
  let elements = [];
  let etat = "chargement";      // chargement | pret | erreur
  let categorie = "tout";
  let seulementFavoris = false;
  let recherche = "";
  let ouvert = null;            // identifiant de l'élément affiché en grand
  let majTimer = null;
  const enCours = new Set();

  const nomAgent = () => E.agents[agentId]?.nom || agentId;
  const base = () => "/api/agents/" + encodeURIComponent(agentId) + "/bibliotheque";
  const lienFil = (el) => "#/fil/" + encodeURIComponent(el.fil || "prive:" + agentId);
  const par = (el) => (el.auteur === "utilisateur" ? t("medias.toi", "toi") : (E.agents[String(el.auteur).replace(/^agent:/, "")]?.nom || nomAgent()));

  function visibles() {
    const q = normaliser(recherche);
    return elements.filter((el) => {
      if (categorie !== "tout" && el.categorie !== categorie) return false;
      if (seulementFavoris && !el.favori) return false;
      if (!q) return true;
      return normaliser(el.nom).includes(q) || normaliser(el.url).includes(q) || normaliser(el.mime).includes(q);
    });
  }

  const compte = (cat) => elements.filter((el) => cat === "tout" || el.categorie === cat).length;

  // --- le bouton de la fiche agent ------------------------------------------------------------

  function boutonHtml(id) {
    return '<a class="bib-bouton" href="#/agent/' + esc(id) + '/bibliotheque">' +
      '<span class="bib-bouton-ico">' + ico("bibliotheque", 24) + '</span>' +
      '<span class="bib-bouton-txt"><strong>' + esc(t("bib.titre", "Bibliothèque")) + '</strong><small>' + esc(t("bib.bouton_sous", "Photos, vidéos, liens et fichiers échangés avec {nom}", { nom: E.agents[id]?.nom || id })) + '</small></span>' +
      '<span class="bib-bouton-nb" data-bib-compteur="' + esc(id) + '"></span>' +
      '<span class="bib-bouton-chev">' + ico("chevron", 20) + '</span></a>';
  }

  async function compteur(id, zone) {
    if (!zone) return;
    try {
      const r = await api("/api/agents/" + encodeURIComponent(id) + "/bibliotheque?limite=1");
      if (zone.isConnected) zone.textContent = r.total > 0 ? String(r.total) : "";
    } catch {
      // Le compteur est un plus : sans lui, le bouton marche quand même.
    }
  }

  // --- rendu de la vue ------------------------------------------------------------------------

  function etoileHtml(el, classe) {
    return '<button type="button" class="bib-etoile ' + classe + (el.favori ? " oui" : "") + '" data-bib-etoile="' + esc(el.id) + '" aria-pressed="' + (el.favori ? "true" : "false") +
      '" aria-label="' + (el.favori ? t("menu.retirer_favoris", "Retirer des favoris") : t("menu.ajouter_favoris", "Ajouter aux favoris")) + '" title="' + (el.favori ? t("menu.retirer_favoris", "Retirer des favoris") : t("menu.ajouter_favoris", "Ajouter aux favoris")) + '">' + ico("etoile", 20) + '</button>';
  }

  function tuileHtml(el) {
    const src = esc(urlSure(el));
    const vignette = estVideo(el)
      ? '<video src="' + src + '#t=0.1" preload="metadata" muted playsinline tabindex="-1"></video><span class="bib-lecture" aria-hidden="true">' + ico("lecture", 22) + '</span>'
      : '<img src="' + src + '" loading="lazy" alt="' + esc(el.nom) + '">';
    return '<div class="bib-tuile">' +
      '<button type="button" class="bib-tuile-ouvrir" data-bib-ouvrir="' + esc(el.id) + '" aria-label="' + esc(estVideo(el) ? t("bib.lire_video", "Lire la vidéo {nom}", { nom: el.nom }) : t("bib.voir_photo", "Voir la photo {nom}", { nom: el.nom })) + '">' + vignette + '</button>' +
      etoileHtml(el, "bib-etoile-tuile") + '</div>';
  }

  function rangeeHtml(el) {
    const url = esc(urlSure(el));
    const lien = el.categorie === "lien";
    const tf = lien ? { icone: "fil" } : typeFichier(el);
    const infos = lien
      ? [domaine(el.url), dateRelative(el.cree_le)]
      : [tf.nom, taille(el.taille), dateRelative(el.cree_le)];
    const attrs = lien ? 'href="' + url + '" target="_blank" rel="noopener noreferrer"' : 'href="' + url + '" download="' + esc(el.nom) + '"';
    return '<div class="bib-rangee">' +
      '<a class="bib-rangee-lien" ' + (url ? attrs : "") + '>' +
        '<span class="bib-rangee-ico' + (lien ? " lien" : "") + '">' + icone3d(tf, ico, 24) + '</span>' +
        '<span class="bib-rangee-txt"><strong title="' + esc(el.nom) + '">' + nomCoupe(el.nom, esc) + '</strong><small>' + infos.filter(Boolean).map(esc).join(" · ") + '</small></span>' +
        '<span class="bib-rangee-act" aria-hidden="true">' + ico(lien ? "chevron" : "importer", 20) + '</span>' +
      '</a>' + etoileHtml(el, "bib-etoile-rangee") + '</div>';
  }

  function videHtml() {
    const nom = esc(nomAgent());
    const texte = {
      tout: [t("bib.vide.tout_titre", "Rien n'a encore été échangé"), t("bib.vide.tout_texte", "Les photos, vidéos, liens et fichiers que tu enverras à {nom} (ou qu'il t'enverra) apparaîtront ici, classés par date.", { nom })],
      media: [t("bib.vide.media_titre", "Aucune photo ni vidéo"), t("bib.vide.media_texte", "Envoie une image à {nom} dans la conversation : elle s'affichera ici en grand.", { nom })],
      lien: [t("bib.vide.lien_titre", "Aucun lien pour l'instant"), t("bib.vide.lien_texte", "Les adresses web partagées dans vos conversations seront rassemblées ici.")],
      fichier: [t("bib.vide.fichier_titre", "Aucun fichier pour l'instant"), t("bib.vide.fichier_texte", "Les documents échangés avec {nom} seront rangés ici, prêts à être rouverts.", { nom })],
    }[categorie];
    let msg = texte, action = "";
    if (recherche.trim()) {
      msg = [t("bib.vide.recherche_titre", "Rien ne correspond à « {q} »", { q: esc(recherche.trim()) }), t("bib.vide.recherche_texte", "Essaie un autre mot, ou efface la recherche pour tout revoir.")];
      action = '<button type="button" class="bouton" data-bib-effacer>' + esc(t("bib.effacer_recherche", "Effacer la recherche")) + '</button>';
    } else if (seulementFavoris) {
      msg = [t("bib.vide.favoris_titre", "Aucun favori ici"), t("bib.vide.favoris_texte", "Touche l'étoile d'une photo, d'un lien ou d'un fichier pour le retrouver vite.")];
      action = '<button type="button" class="bouton" data-bib-voir-tout>' + esc(t("bib.voir_tout", "Voir tout")) + '</button>';
    } else if (categorie === "tout" || !elements.length) {
      action = '<a class="bouton principal" href="#/fil/' + encodeURIComponent("prive:" + agentId) + '">' + esc(t("bib.discuter_avec", "Discuter avec {nom}", { nom: nomAgent() })) + '</a>';
    }
    const icone = recherche.trim() ? "loupe" : seulementFavoris ? "etoile" : { tout: "bibliotheque", media: "image", lien: "fil", fichier: "document" }[categorie];
    return '<div class="bib-vide"><span class="bib-vide-ico">' + ico(icone, 34) + '</span><h3>' + msg[0] + '</h3><p>' + msg[1] + '</p>' + action + '</div>';
  }

  function listeHtml() {
    if (etat === "chargement") {
      return '<div class="bib-squelette" aria-busy="true" aria-label="' + esc(t("bib.chargement_aria", "Chargement de la bibliothèque")) + '">' + '<i></i>'.repeat(12) + '</div>';
    }
    if (etat === "erreur") {
      return '<div class="bib-vide"><span class="bib-vide-ico">' + ico("attention", 34) + '</span><h3>' + esc(t("bib.erreur_titre", "La bibliothèque ne s'ouvre pas")) + '</h3><p>' + esc(t("bib.erreur_texte", "Flamou n'a pas pu lire les échanges avec {nom}. Vérifie la connexion, puis réessaie.", { nom: nomAgent() })) + '</p><button type="button" class="bouton principal" data-bib-reessayer>' + esc(t("decider.reessayer", "Réessayer")) + '</button></div>';
    }
    const liste = visibles();
    if (!liste.length) return videHtml();
    const groupes = new Map();
    const maintenant = new Date();
    for (const el of liste) {
      const p = periode(el.cree_le, maintenant);
      if (!groupes.has(p)) groupes.set(p, []);
      groupes.get(p).push(el);
    }
    return PERIODES.filter((p) => groupes.has(p)).map((p) => {
      const items = groupes.get(p);
      const medias = items.filter((el) => el.categorie === "media");
      const autres = items.filter((el) => el.categorie !== "media");
      return '<section class="bib-groupe"><h3 class="bib-periode">' + esc(t({ "Aujourd'hui": "bib.periode.aujourd_hui", "Cette semaine": "bib.periode.semaine", "Ce mois-ci": "bib.periode.mois", "Plus ancien": "bib.periode.ancien" }[p] || p, p)) + '<span>' + items.length + '</span></h3>' +
        (medias.length ? '<div class="bib-grille">' + medias.map(tuileHtml).join("") + '</div>' : "") +
        (autres.length ? '<div class="bib-rangees">' + autres.map(rangeeHtml).join("") + '</div>' : "") + '</section>';
    }).join("");
  }

  function pastillesHtml() {
    return CATEGORIES.map((c) => '<button type="button" class="bib-pastille' + (categorie === c.id ? " actif" : "") + '" data-bib-cat="' + c.id + '" aria-pressed="' + (categorie === c.id) + '">' +
      esc(t("bib.cat." + c.id, c.nom)) + (etat === "pret" ? '<span>' + compte(c.id) + '</span>' : "") + '</button>').join("") +
      '<button type="button" class="bib-pastille bib-pastille-fav' + (seulementFavoris ? " actif" : "") + '" data-bib-favoris aria-pressed="' + seulementFavoris + '">' +
      ico("etoile", 16) + esc(t("bib.favoris", "Favoris")) + (etat === "pret" ? '<span>' + elements.filter((el) => el.favori).length + '</span>' : "") + '</button>';
  }

  function rendreListe() {
    const z = $("#bib-liste");
    if (z) z.innerHTML = listeHtml();
    const p = $("#bib-pastilles");
    if (p) p.innerHTML = pastillesHtml();
    const sous = $("#bib-sous");
    if (sous) sous.textContent = etat === "pret" ? (elements.length ? (elements.length > 1 ? t("bib.compteur_plus", "{n} éléments échangés avec {nom}", { n: elements.length, nom: nomAgent() }) : t("bib.compteur_un", "{n} élément échangé avec {nom}", { n: elements.length, nom: nomAgent() })) : t("bib.compteur_vide", "Rien d'échangé avec {nom} pour le moment", { nom: nomAgent() })) : "";
  }

  // --- favoris --------------------------------------------------------------------------------

  async function basculerFavori(id) {
    const el = elements.find((x) => x.id === id);
    if (!el || enCours.has(id)) return;
    const avant = el.favori, apres = !avant;
    enCours.add(id);
    el.favori = apres;
    rendreListe();
    rendreModale();
    try {
      await api(base() + "/favori", { methode: "POST", corps: { element_id: id, favori: apres } });
    } catch (e) {
      el.favori = avant;
      toast(t("bib.favori_erreur", "Le favori n'a pas été enregistré."), null, "erreur");
      rendreListe();
      rendreModale();
    } finally {
      enCours.delete(id);
    }
  }

  // --- aperçu en grand ------------------------------------------------------------------------

  function mediasVisibles() { return visibles().filter((el) => el.categorie === "media"); }

  function rendreModale() {
    const dlg = $("#modale"), corps = $("#modale-corps");
    if (!dlg || !corps || !ouvert) return;
    const el = elements.find((x) => x.id === ouvert);
    if (!el) { if (dlg.open) dlg.close(); return; }
    const liste = mediasVisibles();
    const i = liste.findIndex((x) => x.id === el.id);
    const url = esc(urlSure(el));
    const piece = estVideo(el)
      ? '<video src="' + url + '" controls playsinline preload="metadata" autoplay></video>'
      : '<img src="' + url + '" alt="' + esc(el.nom) + '">';
    const fleches = liste.length > 1 && i >= 0
      ? '<button type="button" class="bib-nav gauche" data-bib-nav="-1" aria-label="' + esc(t("medias.precedent", "Précédent")) + '">' + ico("retour", 26) + '</button>' +
        '<button type="button" class="bib-nav droite" data-bib-nav="1" aria-label="' + esc(t("medias.suivant", "Suivant")) + '">' + ico("chevron", 26) + '</button>'
      : "";
    const existant = corps.querySelector(".bib-apercu");
    const html = '<div class="bib-apercu">' +
      '<div class="bib-scene">' + piece + fleches + '</div>' +
      '<div class="bib-apercu-pied">' +
        '<div class="bib-apercu-info"><strong>' + esc(el.nom) + '</strong><small>' + esc(t("medias.de_qui", "De {qui}", { qui: par(el) })) + ' · ' + esc(dateRelative(el.cree_le)) + (taille(el.taille) ? ' · ' + taille(el.taille) : "") + (i >= 0 && liste.length > 1 ? ' · ' + esc(t("medias.sur_total", "{n} sur {total}", { n: i + 1, total: liste.length })) : "") + '</small></div>' +
        '<div class="bib-apercu-actions">' +
          etoileHtml(el, "bib-etoile-apercu") +
          '<a class="bouton" href="' + url + '" download="' + esc(el.nom) + '">' + ico("importer", 16) + esc(t("medias.telecharger", "Télécharger")) + '</a>' +
          '<a class="bouton" href="' + url + '" target="_blank" rel="noopener noreferrer">' + esc(t("medias.ouvrir", "Ouvrir")) + '</a>' +
          '<a class="bouton" href="' + esc(lienFil(el)) + '" data-action="fermer-modale">' + ico("bulle", 16) + esc(t("bib.voir_conversation", "Voir dans la conversation")) + '</a>' +
          '<button type="button" class="bouton principal" data-bib-fermer>' + esc(t("medias.fermer", "Fermer")) + '</button>' +
        '</div></div></div>';
    // Seule l'étoile change quand on bascule un favori : la vidéo en cours ne redémarre pas.
    if (existant && existant.dataset.id === el.id) {
      existant.querySelector(".bib-etoile-apercu").outerHTML = etoileHtml(el, "bib-etoile-apercu");
      return;
    }
    corps.innerHTML = html.replace('<div class="bib-apercu">', '<div class="bib-apercu" data-id="' + esc(el.id) + '">');
  }

  function ouvrirApercu(id) {
    const el = elements.find((x) => x.id === id);
    if (!el || !urlSure(el)) return;
    ouvert = id;
    const dlg = $("#modale");
    dlg.classList.add("large", "bib-modale");
    rendreModale();
    if (!dlg.open) dlg.showModal();
  }

  function naviguer(sens) {
    const liste = mediasVisibles();
    const i = liste.findIndex((x) => x.id === ouvert);
    if (i < 0 || liste.length < 2) return;
    ouvert = liste[(i + sens + liste.length) % liste.length].id;
    rendreModale();
  }

  function fermerApercu() {
    ouvert = null;
    const dlg = $("#modale");
    dlg?.classList.remove("bib-modale");
    $("#modale-corps")?.querySelectorAll("video").forEach((v) => v.pause());
  }

  // Un média qui ne se charge pas (vidéo d'un format que le navigateur ne lit pas, image abîmée) : on propose le fichier, sans case cassée.
  function mediaCasse(ev) {
    const m = ev.target;
    if (!m || (m.tagName !== "VIDEO" && m.tagName !== "IMG")) return;
    const video = m.tagName === "VIDEO";
    if (m.closest(".bib-scene")) {
      const el = elements.find((x) => x.id === ouvert);
      m.closest(".bib-scene").innerHTML = '<div class="bib-casse">' + ico(video ? "lecture" : "image", 40) + '<p>' + (video ? esc(t("medias.video_erreur", "Cette vidéo ne se lit pas ici.")) : esc(t("medias.image_erreur", "Cette image ne s'affiche pas."))) + '</p>' +
        (el ? '<a class="bouton principal" href="' + esc(urlSure(el)) + '" download="' + esc(el.nom) + '">' + ico("importer", 16) + esc(t("medias.telecharger", "Télécharger")) + '</a>' : "") + '</div>';
    } else if (m.closest(".bib-tuile-ouvrir")) {
      m.insertAdjacentHTML("afterend", '<span class="bib-sans-apercu" aria-hidden="true">' + ico(video ? "lecture" : "image", 40) + '</span>');
      m.remove();
    }
  }

  $("#modale")?.addEventListener("error", mediaCasse, true);
  $("#modale")?.addEventListener("close", () => { if (ouvert) fermerApercu(); });
  $("#modale")?.addEventListener("click", (ev) => {
    if (!ouvert) return;
    const cible = ev.target.closest("[data-bib-fermer],[data-bib-nav],[data-bib-etoile]");
    if (!cible) return;
    if (cible.hasAttribute("data-bib-fermer")) $("#modale").close();
    else if (cible.dataset.bibNav) naviguer(Number(cible.dataset.bibNav));
    else basculerFavori(cible.dataset.bibEtoile);
  });
  document.addEventListener("keydown", (ev) => {
    if (!ouvert || !$("#modale")?.open) return;
    if (ev.key === "ArrowLeft") { ev.preventDefault(); naviguer(-1); }
    else if (ev.key === "ArrowRight") { ev.preventDefault(); naviguer(1); }
  });

  // --- chargement et vue ----------------------------------------------------------------------

  async function lire() {
    const r = await api(base());
    elements = Array.isArray(r.elements) ? r.elements : [];
  }

  async function vue(id) {
    categorie = "tout"; seulementFavoris = false; recherche = ""; elements = [];      // chaque ouverture repart de zéro
    agentId = id;
    await chargerAgents();
    const a = E.agents[id];
    if (!a) throw new Error(t("bib.agent_inconnu", "agent inconnu"));
    titre(t("bib.titre", "Bibliothèque"));
    etat = "chargement";
    const v = $("#vue");
    v.innerHTML = '<div class="page large bib-page">' +
      '<a class="bib-retour" href="#/agent/' + esc(id) + '">' + ico("retour", 18) + esc(a.nom) + '</a>' +
      '<header class="bib-entete"><span class="bib-entete-av">' + av("agent:" + id, 64) + '</span>' +
        '<div><h2 class="bib-titre">' + esc(t("bib.titre", "Bibliothèque")) + '</h2><p class="bib-sous" id="bib-sous"></p></div></header>' +
      '<div class="bib-barre"><div class="bib-pastilles" id="bib-pastilles" role="group" aria-label="' + esc(t("bib.filtrer_aria", "Filtrer la bibliothèque")) + '"></div>' +
        '<div class="bib-recherche"><span>' + ico("loupe", 18) + '</span><input type="search" id="bib-recherche" placeholder="' + esc(t("bib.rechercher_placeholder", "Rechercher un nom, un site, un type…")) + '" value="' + esc(recherche) + '" autocomplete="off" aria-label="' + esc(t("bib.rechercher_aria", "Rechercher dans la bibliothèque")) + '"></div></div>' +
      '<div id="bib-liste"></div></div>';
    rendreListe();
    v.addEventListener("error", mediaCasse, true);
    brancher(v);
    try {
      await lire();
      etat = "pret";
    } catch (e) {
      etat = "erreur";
    }
    if (agentId === id && $("#bib-liste")) rendreListe();
  }

  function brancher(v) {
    const champ = $("#bib-recherche", v);
    champ?.addEventListener("input", () => { recherche = champ.value; rendreListe(); });
    v.addEventListener("click", async (ev) => {
      const t = ev.target.closest("[data-bib-cat],[data-bib-favoris],[data-bib-ouvrir],[data-bib-etoile],[data-bib-effacer],[data-bib-voir-tout],[data-bib-reessayer]");
      if (!t) return;
      if (t.dataset.bibCat) { categorie = t.dataset.bibCat; rendreListe(); }
      else if (t.hasAttribute("data-bib-favoris")) { seulementFavoris = !seulementFavoris; rendreListe(); }
      else if (t.dataset.bibOuvrir) ouvrirApercu(t.dataset.bibOuvrir);
      else if (t.dataset.bibEtoile) basculerFavori(t.dataset.bibEtoile);
      else if (t.hasAttribute("data-bib-effacer")) { recherche = ""; if (champ) champ.value = ""; rendreListe(); }
      else if (t.hasAttribute("data-bib-voir-tout")) { seulementFavoris = false; rendreListe(); }
      else if (t.hasAttribute("data-bib-reessayer")) {
        etat = "chargement"; rendreListe();
        try { await lire(); etat = "pret"; } catch { etat = "erreur"; }
        rendreListe();
      }
    });
  }

  // Un nouveau message peut apporter une photo : on relit discrètement, sans toucher à ce que tu regardes.
  function surEtat() {
    if (!agentId || !$("#bib-liste") || !location.hash.startsWith("#/agent/") || etat !== "pret" || enCours.size) return;
    clearTimeout(majTimer);
    majTimer = setTimeout(async () => {
      if (!$("#bib-liste") || enCours.size) return;
      const avant = elements.map((x) => x.id + (x.favori ? "*" : "")).join("|");
      try {
        await lire();
        if (elements.map((x) => x.id + (x.favori ? "*" : "")).join("|") !== avant) rendreListe();
      } catch {
        // Rafraîchissement discret en arrière-plan : ne pas déranger.
      }
    }, 800);
  }

  return { vue, boutonHtml, compteur, surEtat };
}

export const _pour_tests = { periode, dateRelative, taille };
