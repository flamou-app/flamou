import { t, unites } from "./i18n.js";
// Médias des messages : photos en mosaïque, vidéos, liens en cartes, fichiers en rangées, et l'aperçu en grand
// (précédent / suivant, télécharger). Même vocabulaire visuel que la Bibliothèque (bibliotheque.js).
// Tout se dessine ici : aucune requête vers l'extérieur, la lettre d'un lien est calculée sur place.

const EXTENSIONS_VIDEO = new Set(["mp4", "webm", "ogv", "mov"]);      // celles que le serveur laisse lire en direct
const TYPES = [
  { genre: "modele3d", nom: "Modèle 3D", icone: "boite", ext: ["glb", "gltf", "obj", "stl", "ply", "fbx", "3mf"] },
  { genre: "pdf", nom: "PDF", icone: "document", ext: ["pdf"] },
  { genre: "tableur", nom: "Tableur", icone: "courbe", ext: ["xls", "xlsx", "ods", "csv", "tsv"] },
  { genre: "doc", nom: "Document", icone: "texte", ext: ["doc", "docx", "odt", "rtf", "txt", "md"] },
  { genre: "diapo", nom: "Présentation", icone: "ecran", ext: ["ppt", "pptx", "odp", "key"] },
  { genre: "archive", nom: "Archive", icone: "boite", ext: ["zip", "tar", "gz", "tgz", "7z", "rar", "bz2", "xz"] },
  { genre: "audio", nom: "Audio", icone: "hautparleur", ext: ["mp3", "wav", "ogg", "oga", "m4a", "flac", "aac", "opus"] },
  { genre: "code", nom: "Données", icone: "journal", ext: ["json", "py", "js", "ts", "html", "css", "xml", "yml", "yaml", "toml", "ini", "log", "sh"] },
];
const AUTRE = { genre: "autre", nom: "Fichier", icone: "document" };
const VISIBLES_MAX = 4;       // une mosaïque montre 4 cases au plus ; le reste se découvre dans l'aperçu

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const deshtml = (s) => String(s).replace(/&amp;/g, "&");

// Un nom long coupé au milieu : le début se tronque, la fin (avec l'extension) reste lisible. Texte déjà échappé par l'appelant.
export function nomCoupe(nom, esc) {
  nom = String(nom || "");
  if (nom.length <= 44) return esc(nom);
  const cut = nom.length - 16;
  return '<span class="nom-debut">' + esc(nom.slice(0, cut)) + '</span><span class="nom-fin">' + esc(nom.slice(cut)) + "</span>";
}
export const icone3d = (t, ico, n) => (t.genre === "modele3d" ? '<b class="ico-3d">3D</b>' : ico(t.icone, n));
export const extension = (nom) => ((String(nom || "").match(/\.([A-Za-z0-9]{1,5})$/) || [])[1] || "").toLowerCase();
export const estVideo = (p) => EXTENSIONS_VIDEO.has(extension(p && p.nom));
export const estImage = (p) => !!p && p.type === "image";

export function typeDeFichier(p) {
  const e = extension(p && p.nom);
  const t = TYPES.find((x) => x.ext.includes(e)) || (p && p.type === "pdf" ? TYPES[0] : null) || (p && p.type === "texte" ? TYPES[2] : null) || AUTRE;
  return { ...t, extension: e.toUpperCase() };
}

export function taille(octets) {
  const n = Number(octets) || 0;
  if (n <= 0) return "";
  if (n < 1024) return unites(n + " o");
  if (n < 1048576) return unites(Math.round(n / 1024) + " Ko");
  if (n < 1073741824) return unites((n / 1048576).toFixed(n < 10485760 ? 1 : 0).replace(".", ",") + " Mo");
  return unites((n / 1073741824).toFixed(1).replace(".", ",") + " Go");
}

// --- liens ------------------------------------------------------------------------------------
// Le texte arrive déjà échappé (esc) : une adresse y contient ses « &amp; », et s'arrête à tout autre « & ».
const ADRESSE = "https?:\\/\\/(?:[^\\s<>&*" + "\u0060" + "]|&amp;)+";
const MARKDOWN = "\\[([^\\]\\n]{1,200})\\]\\((https?:\\/\\/(?:[^\\s<>&)*" + "\u0060" + "]|&amp;)+)\\)";
const FIN_ADRESSE = /[.,;:!?)\]}]+$/;

export function domaine(url) {
  try { return new URL(deshtml(url)).hostname.replace(/^www\./, ""); } catch { return ""; }
}

// « exemple.org/plan-des-stands » : l'adresse sans protocole, sans www, sans paramètres, raccourcie.
export function adresseCourte(url) {
  let t = deshtml(url).replace(/^https?:\/\/(www\.)?/i, "").replace(/[?#].*$/, "").replace(/\/+$/, "");
  try { t = decodeURIComponent(t); } catch { /* adresse mal encodée : on la garde telle quelle */ }
  return t.length > 56 ? t.slice(0, 55) + "…" : t;
}

const adresseValide = (url) => { try { return /^https?:$/.test(new URL(deshtml(url)).protocol); } catch { return false; } };

function coupeFin(brute) {
  let url = brute, reste = "";
  const m = url.match(FIN_ADRESSE);
  if (m) { url = url.slice(0, -m[0].length); reste = m[0]; }
  // Une parenthèse fermante fait partie de l'adresse si elle en ouvre une : /wiki/Rouen_(ville)
  if (reste.startsWith(")") && url.includes("(") && !url.includes(")")) { url += ")"; reste = reste.slice(1); }
  return [url, reste];
}

// Dans une phrase : un lien devient un mot cliquable, jamais une adresse brute.
export function lierTexte(html) {
  return String(html).replace(new RegExp(MARKDOWN + "|(" + ADRESSE + ")", "gi"), (tout, titre, urlMd, brute) => {
    let url = urlMd, libelle = titre, reste = "";
    if (!url) { [url, reste] = coupeFin(brute); libelle = esc(adresseCourte(url)); }
    if (!adresseValide(url)) return tout;
    return '<a class="lien-texte" href="' + url + '" target="_blank" rel="noopener noreferrer">' + libelle + "</a>" + reste;
  });
}

// Une ligne qui n'est qu'un lien : {url, titre} (titre = texte Markdown, sinon null), sinon null.
export function lienSeul(ligne) {
  const t = String(ligne).trim();
  let m = t.match(new RegExp("^" + MARKDOWN + "[.,;:!?]*$", "i"));
  if (m && adresseValide(m[2])) return { url: m[2], titre: m[1] };
  m = t.match(new RegExp("^(" + ADRESSE + ")$", "i"));
  if (!m) return null;
  const [url, reste] = coupeFin(m[1]);
  return adresseValide(url) && /^[.,;:!?]*$/.test(reste) ? { url, titre: null } : null;
}

// Une couleur par site, stable, assez sombre pour que la lettre blanche reste lisible.
export function teinteDe(nom) {
  let h = 0;
  for (const c of String(nom)) h = (h * 31 + c.charCodeAt(0)) % 360;
  return h;
}

export function lettreDe(nom) {
  const m = String(nom).match(/[A-Za-z0-9À-ÿ]/);
  return m ? m[0].toUpperCase() : "·";
}

export const _pour_tests = { extension, estVideo, typeDeFichier, taille, domaine, adresseCourte, lierTexte, lienSeul, teinteDe, lettreDe };

// --- rendu ------------------------------------------------------------------------------------

export function medias({ ico }) {
  const $ = (s, r = document) => r.querySelector(s);
  let galerie = [];             // les médias du fil ouvert, dans l'ordre d'affichage
  let courant = -1;

  const urlPiece = (p) => "/api/pieces/" + encodeURIComponent(p.id);

  // Un lien seul sur sa ligne : une carte lisible, la lettre du site à gauche, l'adresse restant cliquable.
  function carteLien({ url, titre }) {
    const dom = domaine(url);
    const nom = titre || esc(adresseCourte(url));
    const dessous = titre ? esc(dom) : esc(t("medias.ouvrir_lien", "Ouvrir le lien"));
    return '<a class="lien-carte" href="' + url + '" target="_blank" rel="noopener noreferrer" title="' + url + '"' +
      ' aria-label="' + nom + (dom ? ", " + esc(dom) : "") + '' + esc(t("medias.nouvel_onglet", ", s'ouvre dans un nouvel onglet")) + '">' +
      '<span class="lien-lettre" style="--teinte:' + teinteDe(dom) + '" aria-hidden="true">' + esc(lettreDe(dom)) + "</span>" +
      '<span class="lien-txt"><strong>' + nom + "</strong><small>" + dessous + "</small></span>" +
      '<span class="lien-fleche" aria-hidden="true">' + ico("externe", 20) + "</span></a>";
  }

  function fichierHtml(p) {
    const tf = typeDeFichier(p);
    const ouvrable = tf.genre === "pdf";
    const nomGenre = tf.genre === "pdf" ? tf.nom : t("medias.genre." + tf.genre, tf.nom);
    const infos = [tf.genre === "autre" && tf.extension ? tf.extension : nomGenre, taille(p.taille)].filter(Boolean).join(" · ");
    const url = esc(urlPiece(p));
    return '<div class="pj-fichier">' +
      '<a class="pj-fichier-lien" href="' + url + '"' + (ouvrable ? ' target="_blank" rel="noopener noreferrer"' : ' download="' + esc(p.nom) + '"') + ">" +
        '<span class="pj-fichier-ico ' + tf.genre + '" aria-hidden="true">' + icone3d(tf, ico, 26) + "</span>" +
        '<span class="pj-fichier-txt"><strong title="' + esc(p.nom) + '">' + nomCoupe(p.nom, esc) + "</strong><small>" + esc(infos) + "</small></span></a>" +
      '<a class="pj-telecharger" href="' + url + '" download="' + esc(p.nom) + '" aria-label="' + esc(t("medias.telecharger_nom", "Télécharger {nom}", { nom: p.nom })) + '" title="' + esc(t("medias.telecharger", "Télécharger")) + '">' +
        ico("importer", 20) + "<span>" + esc(t("medias.telecharger", "Télécharger")) + "</span></a></div>";
  }

  function mediaAttrs(p, video) {
    return ' data-med data-med-src="' + esc(urlPiece(p)) + '" data-med-nom="' + esc(p.nom) + '" data-med-taille="' + esc(p.taille || "") + '"' + (video ? ' data-med-video="1"' : "");
  }

  function mosaiqueHtml(images) {
    const n = images.length;
    const montrees = images.slice(0, VISIBLES_MAX), reste = n - montrees.length;
    const case_ = (p, i) => '<button type="button" class="pj-media"' + mediaAttrs(p) + ' aria-label="' + esc(t("medias.voir_photo", "Voir la photo {nom} en grand", { nom: p.nom })) + '">' +
      '<img src="' + esc(urlPiece(p)) + '" alt="' + esc(p.nom) + '" loading="lazy" decoding="async">' +
      (reste > 0 && i === VISIBLES_MAX - 1 ? '<span class="pj-plus" aria-hidden="true">+' + reste + "</span>" : "") + "</button>";
    const cachees = images.slice(VISIBLES_MAX).map((p) => '<button type="button" hidden' + mediaAttrs(p) + "></button>").join("");
    return '<div class="pj-medias n' + Math.min(n, VISIBLES_MAX) + '" role="group" aria-label="' + esc(n > 1 ? t("medias.photos", "{n} photos", { n }) : t("medias.photo", "{n} photo", { n })) + '">' + montrees.map(case_).join("") + cachees + "</div>";
  }

  function videoHtml(p) {
    const url = esc(urlPiece(p));
    return '<div class="pj-video" data-nom="' + esc(p.nom) + '" data-id="' + esc(p.id) + '" data-taille="' + esc(p.taille || "") + '">' +
      '<video src="' + url + '#t=0.1" controls preload="metadata" playsinline aria-label="' + esc(t("medias.video_nom", "Vidéo {nom}", { nom: p.nom })) + '"></video>' +
      '<button type="button" class="pj-agrandir"' + mediaAttrs(p, true) + ' aria-label="' + esc(t("medias.agrandir_video", "Agrandir la vidéo {nom}", { nom: p.nom })) + '" title="' + esc(t("medias.agrandir", "Agrandir")) + '">' + ico("agrandir", 18) + "</button></div>";
  }

  // Les pièces d'un message : photos d'abord (mosaïque), puis vidéos, puis fichiers.
  function piecesHtml(pieces) {
    if (!pieces || !pieces.length) return "";
    const images = pieces.filter(estImage), videos = pieces.filter((p) => !estImage(p) && estVideo(p));
    const fichiers = pieces.filter((p) => !estImage(p) && !estVideo(p));
    return '<div class="pj">' + (images.length ? mosaiqueHtml(images) : "") + videos.map(videoHtml).join("") +
      (fichiers.length ? '<div class="pj-fichiers">' + fichiers.map(fichierHtml).join("") + "</div>" : "") + "</div>";
  }

  // Un message qui n'est que des photos ou des vidéos : la bulle s'efface derrière elles.
  const seulementDesMedias = (pieces) => !!pieces && pieces.length > 0 && pieces.every((p) => estImage(p) || estVideo(p));

  // --- aperçu en grand --------------------------------------------------------------------------

  const infoDe = (el) => {
    const msg = el.closest(".msg");
    const qui = msg ? (msg.classList.contains("de-moi") ? t("medias.toi", "toi") : (msg.querySelector(".qui")?.textContent || "").trim()) : "";
    const heure = msg?.querySelector(".heure-msg")?.cloneNode(true);
    heure?.querySelectorAll("button").forEach((b) => b.remove());
    const quand = (heure?.textContent || "").replace(/\s+/g, " ").trim();
    return [qui ? t("medias.de_qui", "De {qui}", { qui }) : "", quand].filter(Boolean);
  };

  function rendreApercu() {
    const dlg = $("#modale"), corps = $("#modale-corps");
    const el = galerie[courant];
    if (!dlg || !corps || !el) return;
    const url = esc(el.dataset.medSrc), nom = esc(el.dataset.medNom), video = !!el.dataset.medVideo;
    const piece = video ? '<video src="' + url + '" controls playsinline preload="metadata" autoplay></video>' : '<img src="' + url + '" alt="' + nom + '">';
    const fleches = galerie.length > 1
      ? '<button type="button" class="med-nav gauche" data-med-nav="-1" aria-label="' + esc(t("medias.precedent", "Précédent")) + '">' + ico("retour", 26) + "</button>" +
        '<button type="button" class="med-nav droite" data-med-nav="1" aria-label="' + esc(t("medias.suivant", "Suivant")) + '">' + ico("chevron", 26) + "</button>"
      : "";
    const infos = [...infoDe(el), taille(el.dataset.medTaille), galerie.length > 1 ? t("medias.sur_total", "{n} sur {total}", { n: courant + 1, total: galerie.length }) : ""].filter(Boolean);
    corps.innerHTML = '<div class="med-apercu"><div class="med-scene">' + piece + fleches + "</div>" +
      '<div class="med-pied"><div class="med-info"><strong>' + nom + "</strong><small>" + infos.map(esc).join(" · ") + "</small></div>" +
      '<div class="med-actions"><a class="bouton" href="' + url + '" download="' + nom + '">' + ico("importer", 16) + esc(t("medias.telecharger", "Télécharger")) + "</a>" +
      '<a class="bouton" href="' + url + '" target="_blank" rel="noopener noreferrer">' + esc(t("medias.ouvrir", "Ouvrir")) + '</a>' +
      '<button type="button" class="bouton principal" data-med-fermer>' + esc(t("medias.fermer", "Fermer")) + '</button></div></div></div>';
  }

  function ouvrirApercu(el) {
    galerie = [...document.querySelectorAll("#messages [data-med]")];
    courant = galerie.indexOf(el);
    afficherApercu();
  }

  // Les photos choisies dans la zone de saisie (adresses locales « blob: », rien ne part sur le réseau) : même visionneuse.
  function apercuLocal(liste, depart) {
    galerie = liste.map((p) => { const b = document.createElement("button"); Object.assign(b.dataset, { medSrc: p.url, medNom: p.nom, medTaille: p.taille || "" }); return b; });
    courant = depart;
    afficherApercu();
  }

  function afficherApercu() {
    if (courant < 0 || !galerie[courant]) { courant = -1; return; }
    document.querySelectorAll("#messages video").forEach((v) => v.pause());
    const dlg = $("#modale");
    dlg.classList.add("large", "med-modale");
    rendreApercu();
    if (!dlg.open) dlg.showModal();
  }

  function naviguer(sens) {
    if (courant < 0 || galerie.length < 2) return;
    courant = (courant + sens + galerie.length) % galerie.length;
    rendreApercu();
  }

  function fermerApercu() {
    courant = -1;
    const dlg = $("#modale");
    dlg?.classList.remove("med-modale");
    $("#modale-corps")?.querySelectorAll("video").forEach((v) => v.pause());
  }

  // Une photo ou une vidéo qui ne se charge pas : on propose le fichier, sans case cassée.
  function casse(ev) {
    const m = ev.target;
    if (!m || (m.tagName !== "IMG" && m.tagName !== "VIDEO")) return;
    const video = m.tagName === "VIDEO";
    if (m.closest(".med-scene")) {
      const el = galerie[courant];
      m.closest(".med-scene").innerHTML = '<div class="med-casse">' + ico(video ? "lecture" : "image", 40) + "<p>" + (video ? esc(t("medias.video_erreur", "Cette vidéo ne se lit pas ici.")) : esc(t("medias.image_erreur", "Cette image ne s'affiche pas."))) + "</p>" +
        (el ? '<a class="bouton principal" href="' + esc(el.dataset.medSrc) + '" download="' + esc(el.dataset.medNom) + '">' + ico("importer", 16) + esc(t("medias.telecharger", "Télécharger")) + "</a>" : "") + "</div>";
    } else if (video && m.closest(".pj-video")) {
      const b = m.closest(".pj-video");
      b.outerHTML = fichierHtml({ id: b.dataset.id, nom: b.dataset.nom, taille: b.dataset.taille, type: "fichier" });
    } else if (m.closest(".pj-media")) {
      m.insertAdjacentHTML("afterend", '<span class="pj-sans-apercu" aria-hidden="true">' + ico("image", 34) + "</span>");
      m.remove();
    }
  }

  let branche = false;
  function brancher() {
    if (branche) return;
    branche = true;
    document.addEventListener("error", casse, true);
    document.addEventListener("click", (ev) => {
      const ouvrir = ev.target.closest("#messages [data-med]");
      if (ouvrir && !ouvrir.hidden) { ev.preventDefault(); ouvrirApercu(ouvrir); return; }
      if (courant < 0) return;
      const cible = ev.target.closest("[data-med-fermer],[data-med-nav]");
      if (!cible) return;
      if (cible.hasAttribute("data-med-fermer")) $("#modale").close();
      else naviguer(Number(cible.dataset.medNav));
    });
    document.addEventListener("keydown", (ev) => {
      if (courant < 0 || !$("#modale")?.open) return;
      if (ev.key === "ArrowLeft") { ev.preventDefault(); naviguer(-1); }
      else if (ev.key === "ArrowRight") { ev.preventDefault(); naviguer(1); }
    });
    $("#modale")?.addEventListener("close", () => { if (courant >= 0) fermerApercu(); });
    // Au doigt : un glissé horizontal passe à la photo suivante ou précédente.
    let x0 = null;
    $("#modale")?.addEventListener("touchstart", (ev) => { x0 = courant >= 0 && ev.target.closest(".med-scene") ? ev.touches[0].clientX : null; }, { passive: true });
    $("#modale")?.addEventListener("touchend", (ev) => {
      if (x0 === null || courant < 0) return;
      const dx = ev.changedTouches[0].clientX - x0;
      x0 = null;
      if (Math.abs(dx) > 60) naviguer(dx < 0 ? 1 : -1);
    }, { passive: true });
  }

  return { piecesHtml, carteLien, seulementDesMedias, brancher, apercuLocal };
}
