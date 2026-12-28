// Les agents au travail sur le bureau du PC (fenêtre transparente overlay-pc).
// Chaque agent qui travaille arrive à pied en bas de l'écran, s'installe à son établi avec l'accessoire de l'outil dont il
// se sert, va jusqu'à l'élément qu'il touche, porte une feuille au collègue à qui il confie une tâche, puis repart.
// Quand Flamou est devant toi, ils y sont déjà : la scène se vide. Réduit ou derrière une autre fenêtre, ceux qui travaillent
// reviennent, avec l'agent de la conversation ouverte ; un clic sur l'un d'eux y ramène.
// La scène ne montre que de vrais événements (/api/evenements) : rien n'est joué pour faire joli.
// Idée du compagnon visible à l'écran : Roamies (https://github.com/KenKaiii/Roamies, AGPL-3.0) ; aucun code repris.

import { t } from "./i18n.js";
import { avatar } from "/s/avatars.js";

export const MODES_PRESENCE = ["jamais", "travail", "toujours"];
const TAILLE = 84, LARGEUR = 168, HAUTEUR = 132, PLACES_MAX = 6;
const GRACE_MS = 2600;           // sans travail depuis : il a vraiment fini (pas une pause entre deux outils)
const OUTIL_MIN_MS = 1100;       // un outil très rapide reste lisible
const OUTIL_MAX_MS = 90000;      // une fin jamais reçue ne laisse pas un agent travailler pour toujours
const ECRIT_MS = 1600;
const CIBLE_MS = 3200;
const ATTEND_MS = 60000;
const FINI_MS = 6000;            // il a fini : le temps de cliquer sur lui, puis il s'en va (l'icône de Flamou garde le « 1 »)
const VITESSE = 300;             // pixels par seconde
const BATTEMENT_MS = 75;         // images des accessoires : à 60 par seconde, la fenêtre plein écran prend un cœur entier

// --- ce que fait chaque outil -----------------------------------------------------------------

const GENRES = [
  [/^(bureau_|ouvrir_sur_pc|pc_presse_papiers)/, "ecran"],
  [/^(terminal|projet_commande)$/, "terminal"],
  [/^(pc_chercher|pc_lister|lister_fichiers|projet_chercher|projet_lister|chercher_conversations)$/, "loupe"],
  [/^(pc_ecrire|pc_deplacer|ecrire_fichier|supprimer_fichier|creer_document|remplir_pdf)$/, "feuille"],
  [/^(pc_lire|lire_fichier|piece_lire|aide_outil)$/, "livre"],
  [/^(projet_|demander_claude)/, "code"],
  [/^(web_|nav_|competence)/, "globe"],
  [/^mail_/, "enveloppe"],
  [/^telephone_/, "telephone"],
  [/^(chercher_souvenirs|noter_souvenir|corriger_souvenir|marquer_perime|oublier_souvenir|maj_fil_rouge|proposer_|carnet)/, "carnet"],
  [/^(annuaire|consulter_collegue|tableau|deleguer|passer_la_main|relire|maj_tache|reagir|prevenir_utilisateur|rappel|ecrire_a)/, "equipe"],
  [/^calculer$/, "calcul"],
  [/^(transcrire|lire_image)$/, "image"],
  [/^(forge3d_|modeler_|visage_|pieces_imprimees)/, "cube"],
  [/^forge_/, "marteau"],
];
const TITRES = {
  ecran: "Agit sur le bureau", terminal: "Exécute une commande", loupe: "Cherche", feuille: "Écrit un document", livre: "Lit un fichier",
  code: "Travaille sur le code", globe: "Navigue sur le web", enveloppe: "S'occupe des mails", telephone: "Utilise le téléphone",
  carnet: "Consulte sa mémoire", equipe: "Travaille avec l'équipe", calcul: "Calcule", image: "Examine un média", cube: "Modélise en 3D",
  marteau: "Forge un agent", outil: "Utilise un outil",
};
const POSES = { ecran: "navigue", loupe: "navigue", globe: "navigue", livre: "navigue", telephone: "navigue", image: "navigue", carnet: "range" };
const GESTES = { ecran: "clic", loupe: "suit", globe: "suit", livre: "litligne", carnet: "classe", equipe: "curieux", marteau: "hoche" };
// Leur contenu n'a rien à faire sur un écran que d'autres peuvent voir : le titre suffit.
const DISCRETS = new Set(["enveloppe", "carnet", "telephone"]);

export function genreOutil(nom) {
  return GENRES.find(([motif]) => motif.test(nom || ""))?.[1] || "outil";
}

const court = (v, max = 34) => {
  const s = String(v ?? "").replace(/\s+/g, " ").trim();
  return s.length > max ? s.slice(0, max - 1).trimEnd() + "…" : s;
};

/** Ce qui s'écrit dans la bulle : un titre, et un détail sans chemin complet ni contenu privé. */
export function decrireOutil(e = {}) {
  const genre = genreOutil(e.nom);
  const titre = t("presence.genre." + genre, TITRES[genre]);
  if (DISCRETS.has(genre)) return { genre, titre, detail: "" };
  const fichier = e.chemin ? String(e.chemin).split(/[\\/]/).filter(Boolean).pop() : "";
  const detail = e.nom === "utiliser_outil" ? [e.serveur, String(e.outil || "").replace(/_/g, " ")].filter(Boolean).join(" · ")
    : fichier || e.cible || e.requete || "";
  return { genre, titre, detail: court(detail) };
}

// --- accessoires (dessins maison, 64 × 44) ----------------------------------------------------

const portable = (dedans) => `<rect x="12" y="4" width="40" height="28" rx="3.5" fill="#2B3350"/><rect x="15" y="7" width="34" height="22" rx="1.8" fill="#0E1424"/>${dedans}<path d="M7 33h50l3 5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z" fill="#46507A"/>`;
const lignes = (couleurs) => couleurs.map(([c, l], i) => `<rect class="sb-ligne" style="--i:${i}" x="18" y="${10 + i * 4.6}" width="${l}" height="2.2" rx="1.1" fill="${c}"/>`).join("");
const ACCESSOIRES = {
  ecran: portable('<rect x="18" y="10" width="16" height="9" rx="1.5" fill="#33406B"/><rect x="36" y="10" width="10" height="4" rx="1.5" fill="#FFB03A"/><path class="sb-curseur" d="M27 15v9l2.4-2 1.6 3.4 1.8-.9-1.6-3.2h3z" fill="#FFF3E2"/>'),
  terminal: portable(`<path d="M18 11l3 2.4-3 2.4" stroke="#4FD9A0" stroke-width="1.7" fill="none"/>${lignes([["transparent", 0], ["#4FD9A0", 20], ["#8B93B5", 14], ["#4FD9A0", 24]])}`),
  code: portable(lignes([["#F2A65A", 14], ["#7FB4FF", 24], ["#C99BFF", 18], ["#4FD9A0", 22]])),
  outil: portable('<g class="sb-tourne" style="transform-origin:32px 18px"><circle cx="32" cy="18" r="5" fill="none" stroke="#FFB03A" stroke-width="3"/><path d="M32 9.6v3M32 23.4v3M23.6 18h3M37.4 18h3M26 12l2.1 2.1M35.9 21.9L38 24M38 12l-2.1 2.1M28.1 21.9L26 24" stroke="#FFB03A" stroke-width="2.4" stroke-linecap="round"/></g>'),
  ecrit: portable(lignes([["#FFF3E2", 26], ["#FFF3E2", 20], ["#FFF3E2", 24], ["#FFB03A", 10]])),
  loupe: '<path d="M10 14a3 3 0 0 1 3-3h11l4 4h20a3 3 0 0 1 3 3v19a3 3 0 0 1-3 3H13a3 3 0 0 1-3-3z" fill="#E9A34C"/><path d="M10 20h41v17a3 3 0 0 1-3 3H13a3 3 0 0 1-3-3z" fill="#FFC56B"/><g class="sb-balaye"><circle cx="30" cy="22" r="8.5" fill="#BFE3FF" fill-opacity=".75" stroke="#2B3350" stroke-width="3"/><path d="M36.5 28.5l7 7" stroke="#2B3350" stroke-width="4" stroke-linecap="round"/></g>',
  feuille: '<rect x="17" y="3" width="30" height="37" rx="3" fill="#FFF6E4"/><g fill="#A9AFC6"><rect class="sb-ligne" style="--i:0" x="22" y="10" width="20" height="2.4" rx="1.2"/><rect class="sb-ligne" style="--i:1" x="22" y="16" width="15" height="2.4" rx="1.2"/><rect class="sb-ligne" style="--i:2" x="22" y="22" width="19" height="2.4" rx="1.2"/><rect class="sb-ligne" style="--i:3" x="22" y="28" width="11" height="2.4" rx="1.2"/></g><g class="sb-plume"><path d="M38 28l10-13 4 3-10 13-5 2z" fill="#F2A65A"/><path d="M38 28l4 3-5 2z" fill="#2B2F42"/></g>',
  livre: '<path d="M32 10C26 5 16 5 8 7v29c8-2 18-2 24 3 6-5 16-5 24-3V7c-8-2-18-2-24 3z" fill="#C4573F"/><path d="M32 11C27 7 19 7 11 8.6v25C19 32 27 32 32 36z" fill="#FFF6E4"/><path d="M32 11c5-4 13-4 21-2.4v25C45 32 37 32 32 36z" fill="#F4E6CC"/><path class="sb-page" d="M32 11c5-4 13-4 21-2.4v25C45 32 37 32 32 36z" fill="#FFFBF2"/>',
  globe: '<circle cx="32" cy="21" r="17" fill="#3E7BD6"/><g class="sb-derive" fill="#6FD08C"><path d="M20 12q6-4 11-1t-2 7-9 3zM36 20q8-2 9 4t-7 8-2-12zM21 27q5 0 6 4t-4 3z"/></g><circle cx="32" cy="21" r="17" fill="none" stroke="#BFE3FF" stroke-opacity=".55" stroke-width="2"/><path d="M24 40h16" stroke="#46507A" stroke-width="4" stroke-linecap="round"/>',
  enveloppe: '<rect x="10" y="10" width="44" height="29" rx="4" fill="#FFF6E4"/><g class="sb-lettre"><rect x="17" y="6" width="30" height="20" rx="2" fill="#fff"/><path d="M21 11h22M21 16h15" stroke="#A9AFC6" stroke-width="2.2" stroke-linecap="round"/></g><path d="M10 15l22 14 22-14v20a4 4 0 0 1-4 4H14a4 4 0 0 1-4-4z" fill="#F4DDB5"/>',
  telephone: '<rect x="22" y="2" width="21" height="39" rx="4.5" fill="#2B3350"/><rect x="24.5" y="6" width="16" height="29" rx="1.8" fill="#7FB4FF"/><circle class="sb-touche" cx="32.5" cy="22" r="4" fill="#fff"/><circle cx="32.5" cy="38" r="1.4" fill="#8B93B5"/>',
  carnet: '<rect x="15" y="4" width="34" height="36" rx="4" fill="#7B61C9"/><rect x="20" y="4" width="29" height="36" rx="3" fill="#FFF6E4"/><g fill="#B9A9E8"><rect class="sb-ligne" style="--i:0" x="25" y="11" width="19" height="2.4" rx="1.2"/><rect class="sb-ligne" style="--i:1" x="25" y="17" width="14" height="2.4" rx="1.2"/><rect class="sb-ligne" style="--i:2" x="25" y="23" width="17" height="2.4" rx="1.2"/></g><path d="M40 4v11l3-2.6 3 2.6V4z" fill="#F2705A"/>',
  equipe: '<g class="sb-parle"><path d="M8 9a5 5 0 0 1 5-5h20a5 5 0 0 1 5 5v9a5 5 0 0 1-5 5H21l-6 6v-6h-2a5 5 0 0 1-5-5z" fill="#FFF6E4"/><g fill="#46507A"><circle cx="17" cy="13.5" r="2"/><circle cx="23" cy="13.5" r="2"/><circle cx="29" cy="13.5" r="2"/></g></g><g class="sb-parle sb-reponse"><path d="M28 25a5 5 0 0 1 5-5h18a5 5 0 0 1 5 5v5a5 5 0 0 1-5 5v5l-6-5H33a5 5 0 0 1-5-5z" fill="#FFB03A"/><path d="M34 27.5h16" stroke="#7A4A10" stroke-width="2.4" stroke-linecap="round"/></g>',
  calcul: '<rect x="18" y="2" width="28" height="39" rx="4" fill="#46507A"/><rect x="22" y="6" width="20" height="8" rx="1.8" fill="#BFF2D8"/><g fill="#FFF3E2">' + [0, 1, 2].flatMap((l) => [0, 1, 2].map((c) => `<rect class="sb-bouton" style="--i:${(l * 5 + c * 2) % 9}" x="${22 + c * 7.2}" y="${18 + l * 7}" width="5.4" height="5" rx="1.4"/>`)).join("") + "</g>",
  image: '<rect x="9" y="6" width="46" height="34" rx="4" fill="#FFF6E4"/><rect x="13" y="10" width="38" height="26" rx="2" fill="#8EC5FF"/><circle cx="42" cy="17" r="4" fill="#FFD36B"/><path d="M13 36l11-13 8 8 6-6 13 11z" fill="#4FA36B"/><rect class="sb-scan" x="13" y="10" width="38" height="3" fill="#fff" fill-opacity=".8"/>',
  cube: '<g class="sb-cube"><path d="M32 3l17 9-17 9-17-9z" fill="#FFD08A"/><path d="M15 12l17 9v20l-17-9z" fill="#E9A34C"/><path d="M49 12l-17 9v20l17-9z" fill="#C97F2F"/></g>',
  marteau: '<path d="M14 26h36l-6 6v4h5v5H15v-5h5v-4z" fill="#4A4F66"/><g class="sb-frappe"><rect x="30" y="6" width="4" height="20" rx="2" fill="#A8673F" transform="rotate(38 32 24)"/><rect x="36" y="3" width="17" height="9" rx="2" fill="#8C93AD" transform="rotate(38 44 8)"/></g><g class="sb-etincelle" fill="#FFB03A"><circle cx="24" cy="21" r="1.7"/><circle cx="19" cy="17" r="1.3"/><circle cx="29" cy="16" r="1.3"/></g>',
};
const dessin = (genre) => ACCESSOIRES[genre] ? `<svg viewBox="0 0 64 44" aria-hidden="true">${ACCESSOIRES[genre]}</svg>` : "";

/** Coordonnées de l'écran (pixels physiques, ou millièmes) → coordonnées dans la fenêtre, qui commence sous la barre du haut. */
export function versFenetre({ cadre, position }, f = window) {
  const r = f.devicePixelRatio || 1, ox = f.screenX || 0, oy = f.screenY || 0;
  if (Array.isArray(cadre) && cadre[2] > 0 && cadre[3] > 0) return { x: cadre[0] / r - ox, y: cadre[1] / r - oy, l: cadre[2] / r, h: cadre[3] / r };
  if (Array.isArray(position) && Number.isFinite(position[0]) && Number.isFinite(position[1]))
    return { x: position[0] / 1000 * f.screen.width - ox - 14, y: position[1] / 1000 * f.screen.height - oy - 14, l: 28, h: 28 };
  return null;
}

// --- la scène ---------------------------------------------------------------------------------

export function presenceBureau({ E, calme, relief = () => null, surVisibilite = null, surZones = null, ouvrir = null }) {
  const acteurs = new Map();
  const monde = document.createElement("div");
  monde.className = "sb-monde";
  monde.setAttribute("aria-hidden", "true");
  document.body.append(monde);
  const enAttente = new Map();     // l'outil d'un agent qui n'a pas encore de place à l'écran
  let mode = "travail", etats = {}, arret = false, visible = false, horloge = 0, devant = true, zonesDites = "";

  const fiche = (id) => E.agents[id] || { id, nom: id };
  let bulle = "";                 // l'agent qui répond déjà dans la bulle de « Montre-moi » : pas deux fois à l'écran, et ses collègues lui laissent le coin
  const auTravail = (id) => !arret && id !== bulle && ["reflechit", "navigue"].includes(etats[id]);
  // Sans travail, il n'est à l'écran qu'en mode « toujours ».
  const flaneur = (id) => mode === "toujours" && !arret && id !== bulle && E.agents[id] && !["dort", "pause"].includes(etats[id] || "repos");
  // Cachée, la fenêtre Tauri est minuscule jusqu'à son premier affichage : on compte alors avec l'écran.
  const cachee = () => window.innerWidth < 2 * LARGEUR;
  const large = () => (cachee() ? window.screen.availWidth : window.innerWidth);
  const sol = () => (cachee() ? window.screen.availHeight : window.innerHeight) - 6;
  const places = () => Math.max(1, Math.min(PLACES_MAX, Math.floor((large() - 40 - decale()) / LARGEUR)));
  const decale = () => (bulle ? 480 : 0);
  const xPlace = (n) => large() - 24 - decale() - LARGEUR / 2 - n * LARGEUR;

  function signaler() {
    const v = acteurs.size > 0 || monde.childElementCount > 0;
    if (v !== visible) { visible = v; surVisibilite?.(v); }
    zones();
  }

  // Les seuls endroits de la fenêtre qui prennent la souris : les agents arrêtés. Tout le reste laisse passer les clics.
  function zones() {
    if (!surZones) return;
    const l = [...acteurs.values()].filter((a) => !a.anim && ["poste", "flane", "fini"].includes(a.phase))
      .map((a) => [Math.round(a.x - 50), Math.round(a.y - 112), 100, 110]);
    const dit = JSON.stringify(l);
    if (dit !== zonesDites) { zonesDites = dit; surZones(l); }
  }

  function placeLibre() {
    const prises = new Set([...acteurs.values()].map((a) => a.place));
    for (let n = 0; n < places(); n++) if (!prises.has(n)) return n;
    return -1;
  }

  // Plus de place : celui qui flâne laisse la sienne à celui qui travaille.
  function liberer() {
    const oisif = [...acteurs.values()].find((a) => a.phase === "flane");
    if (!oisif) return -1;
    const n = oisif.place;
    retirer(oisif);
    return n;
  }

  // Un pas après l'autre : position tenue par l'acteur, sautillement par la feuille de style.
  function poser(a, x, y) { a.x = x; a.y = y; a.el.style.transform = `translate3d(${Math.round(x - LARGEUR / 2)}px, ${Math.round(y - HAUTEUR)}px, 0)`; }

  function aller(a, x, y = sol()) {
    if (a.anim) {
      const m = new DOMMatrix(getComputedStyle(a.el).transform);
      a.anim.onfinish = null; a.anim.cancel(); a.anim = null;
      poser(a, m.m41 + LARGEUR / 2, m.m42 + HAUTEUR);
      a.arrive?.(false);
    }
    const dist = Math.hypot(x - a.x, y - a.y);
    if (dist < 4 || calme()) { a.el.classList.remove("sb-marche"); poser(a, x, y); zones(); return Promise.resolve(true); }
    const de = a.el.style.transform, duree = Math.max(380, Math.min(4200, dist / VITESSE * 1000));
    a.el.classList.add("sb-marche");
    a.el.style.setProperty("--sens", x > a.x ? 1 : -1);
    try { relief()?.tournerVers?.(a.el.querySelector(".avatar"), { x, y: y - 60 }, duree / 1000); } catch { /* avatar à plat */ }
    poser(a, x, y);
    return new Promise((fini) => {
      a.arrive = (oui) => { a.arrive = null; fini(oui); };
      a.anim = a.el.animate([{ transform: de }, { transform: a.el.style.transform }], { duration: duree, easing: "cubic-bezier(.35,.05,.5,1)" });
      a.anim.onfinish = () => { a.anim = null; a.el.classList.remove("sb-marche"); a.arrive?.(true); zones(); };
      zones();
    });
  }

  function geste(a, nom) { if (!calme()) { try { relief()?.faireGeste?.(a.id, nom); } catch { /* avatar à plat */ } } }

  function montrer(a, { pose = "repos", genre = "", titre = "", detail = "" } = {}) {
    const av = a.el.querySelector(".avatar");
    if (a.pose !== pose) { a.pose = pose; av.className = av.className.replace(/\bav-\S+/, "av-" + pose); }
    if (a.genre !== genre) {
      a.genre = genre;
      a.el.querySelector(".sb-accessoire").innerHTML = dessin(genre);
      a.el.classList.toggle("sb-etabli", Boolean(genre));
    }
    a.el.querySelector(".sb-titre").textContent = titre;
    a.el.querySelector(".sb-detail").textContent = detail;
    a.el.classList.toggle("sb-muet", !titre);
  }

  function entrer(id) {
    if (id === bulle) return null;
    let a = acteurs.get(id);
    if (a) {
      if (a.phase === "sort" || a.phase === "flane") { clearTimeout(a.chronoFlane); a.phase = "poste"; aller(a, xPlace(a.place)); }
      return a;
    }
    let place = placeLibre();
    if (place < 0) place = liberer();
    if (place < 0) return null;
    const f = fiche(id), el = document.createElement("div");
    el.className = "sb-acteur sb-muet";
    el.dataset.agent = id;
    el.innerHTML = `<div class="sb-bulle"><b class="sb-nom"></b><span class="sb-titre"></span><span class="sb-detail"></span></div>
      <div class="sb-ombre"></div><div class="sb-corps">${avatar(f, "repos", TAILLE)}</div>
      <div class="sb-table"><div class="sb-accessoire"></div></div><div class="sb-coche"><svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></div>`;
    el.querySelector(".sb-nom").textContent = f.nom || id;
    if (ouvrir) el.querySelector(".sb-corps").addEventListener("click", () => { geste(a, "clic"); ouvrir(id); });
    monde.append(el);
    a = { id, el, place, x: 0, y: 0, phase: "poste", pose: "repos", genre: "", outil: null, vu: Date.now() };
    acteurs.set(id, a);
    poser(a, calme() ? xPlace(place) : large() + LARGEUR, sol());
    if (enAttente.has(id)) { a.outil = enAttente.get(id); enAttente.delete(id); bornerOutil(a); }
    signaler();
    battre();
    aller(a, xPlace(place));
    return a;
  }

  function retirer(a) {
    for (const c of ["chronoFin", "chronoOutil", "chronoCible", "chronoEcrit", "chronoFlane", "chronoAttend"]) clearTimeout(a[c]);
    a.anim?.cancel(); a.arrive?.(false);
    a.el.remove();
    if (acteurs.get(a.id) === a) acteurs.delete(a.id);
    signaler();
  }

  // Une place se libère : au suivant qui travaille.
  function admettre() {
    const suivant = mode !== "jamais" && Object.keys(etats).find((id) => auTravail(id) && !acteurs.has(id));
    if (suivant) { const a = reveiller(suivant); if (a) rafraichir(a); }
  }

  // Les petites animations (en pause dans la feuille de style) avancent toutes ensemble, à notre rythme.
  function battre() {
    clearTimeout(horloge); horloge = 0;
    if (!acteurs.size || calme()) return;
    const n = performance.now();
    for (const an of monde.getAnimations({ subtree: true })) if (an.playState === "paused") an.currentTime = n;
    horloge = setTimeout(battre, BATTEMENT_MS);
  }

  function bornerOutil(a) {
    clearTimeout(a.chronoOutil);
    a.chronoOutil = setTimeout(() => { a.outil = null; rafraichir(a); }, OUTIL_MAX_MS);
  }

  // Ce qu'il montre à cet instant : l'outil en cours, sinon ce qu'il écrit, sinon sa réflexion.
  function rafraichir(a) {
    if (a.phase === "sort" || a.phase === "fini") return;
    if (a.outil) montrer(a, { pose: POSES[a.outil.genre] || "ecrit", ...a.outil });
    else if (a.ecrit) montrer(a, { pose: "ecrit", genre: "ecrit", titre: t("presence.ecrit", "Écrit sa réponse") });
    else if (auTravail(a.id)) montrer(a, { pose: "reflechit", titre: t("presence.reflechit", "Réfléchit…") });
    else if (a.attend) montrer(a, { pose: "attend", titre: t("presence.attend", "Attend ton accord") });
    else if (a.phase === "flane") montrer(a, repos(a.id));
    else { finirBientot(a); return; }
    clearTimeout(a.chronoFin); a.chronoFin = 0;
  }

  // Sans travail : ce qu'il attend de toi, s'il attend quelque chose.
  function repos(id) {
    if (etats[id] === "attend") return { pose: "attend", titre: t("presence.attend", "Attend ton accord") };
    if (etats[id] === "en_file") return { pose: "en_file", titre: t("presence.en_file", "Attend son tour") };
    return {};
  }

  const occupe = (a) => Boolean(a.outil || a.ecrit || a.attend || auTravail(a.id));

  function finirBientot(a) {
    if (!a.chronoFin) a.chronoFin = setTimeout(() => { a.chronoFin = 0; if (!occupe(a)) finir(a); }, GRACE_MS);
  }

  async function finir(a) {
    clearTimeout(a.chronoCible);
    a.phase = "fini";
    if (a.y !== sol()) await aller(a, xPlace(a.place));
    if (a.phase !== "fini") return;
    montrer(a, { titre: arret ? t("presence.arrete", "Arrêté") : t("presence.repondu", "A fini, clique pour voir") });
    if (!arret) { a.el.classList.add("sb-fini"); geste(a, "content"); }
    await new Promise((r) => setTimeout(r, arret ? 1500 : FINI_MS));
    a.el.classList.remove("sb-fini");
    if (a.phase !== "fini") return;
    if (occupe(a)) { a.phase = "poste"; rafraichir(a); return; }
    if (flaneur(a.id)) { flaner(a); return; }
    partir(a);
  }

  async function partir(a) {
    clearTimeout(a.chronoFlane);
    a.phase = "sort";
    montrer(a);
    if (calme()) { retirer(a); admettre(); return; }
    if (await aller(a, large() + LARGEUR) && a.phase === "sort") { retirer(a); admettre(); }
  }

  // Mode « toujours » : quelques pas de temps en temps, autour de sa place.
  function flaner(a) {
    a.phase = "flane";
    montrer(a, repos(a.id));
    zones();
    clearTimeout(a.chronoFlane);
    a.chronoFlane = setTimeout(async () => {
      if (a.phase !== "flane") return;
      if (!calme()) await aller(a, xPlace(a.place) + (Math.random() - 0.5) * 90);
      if (a.phase === "flane") flaner(a);
    }, 15000 + Math.random() * 25000);
  }

  function reveiller(id) {
    const a = entrer(id);
    if (!a) return null;
    if (a.phase === "fini") { a.phase = "poste"; a.el.classList.remove("sb-fini"); }
    a.vu = Date.now();
    return a;
  }

  // Une feuille vole de l'un à l'autre : la tâche a vraiment été confiée.
  function feuille(de, vers) {
    if (calme() || !de || !vers || de === vers) return;
    const el = document.createElement("div");
    el.className = "sb-feuille";
    el.innerHTML = dessin("feuille");
    monde.append(el);
    const x0 = de.x, y0 = de.y - 62, x1 = xPlace(vers.place), y1 = sol() - 62, haut = Math.min(y0, y1) - 90;
    const cles = Array.from({ length: 13 }, (_, i) => {
      const u = i / 12, v = 1 - u;
      return { transform: `translate3d(${v * v * x0 + 2 * u * v * (x0 + x1) / 2 + u * u * x1 - 20}px, ${v * v * y0 + 2 * u * v * haut + u * u * y1}px, 0) rotate(${Math.round(u * 340 - 10)}deg)`,
        opacity: i === 0 || i === 12 ? 0 : 1 };
    });
    const fini = () => { el.remove(); geste(vers, "hoche"); signaler(); };
    const an = el.animate(cles, { duration: 1150, delay: 250, easing: "ease-in-out", fill: "both" });
    an.onfinish = fini;
    an.oncancel = () => { el.remove(); signaler(); };
  }

  function surOutil(d) {
    let e;
    try { e = typeof d.texte === "string" ? JSON.parse(d.texte || "{}") : (d.texte || {}); } catch { return; }
    const id = String(d.auteur || "").replace(/^agent:/, "");
    if (!id || !e.nom) return;
    if (e.etat === "debut") {
      const outil = { ...decrireOutil(e), id: e.id, debut: Date.now() }, a = devant ? null : reveiller(id);
      if (!a) { enAttente.set(id, outil); return; }
      a.outil = outil;
      a.ecrit = a.attend = false;
      bornerOutil(a);
      rafraichir(a);
      geste(a, GESTES[a.outil.genre] || "hoche");
      if (["deleguer", "ecrire_a", "passer_la_main"].includes(e.nom) && e.agent && E.agents[e.agent]) feuille(a, reveiller(e.agent));
      return;
    }
    if (enAttente.get(id)?.id === e.id) enAttente.delete(id);
    const a = acteurs.get(id);
    if (!a?.outil || (e.id && a.outil.id !== e.id)) return;
    clearTimeout(a.chronoOutil);
    if (e.etat === "erreur") geste(a, "ebroue");
    a.chronoOutil = setTimeout(() => { a.outil = null; rafraichir(a); }, Math.max(0, OUTIL_MIN_MS - (Date.now() - a.outil.debut)));
  }

  function surTexte(d) {
    const id = String(d.auteur || "");
    if (!id.startsWith("agent:") || (d.type === "texte" && !d.texte)) return;
    const a = reveiller(id.slice(6));
    if (!a) return;
    const nouveau = !a.ecrit;
    a.ecrit = d.type === "texte";
    clearTimeout(a.chronoEcrit);
    if (a.ecrit) a.chronoEcrit = setTimeout(() => { a.ecrit = false; rafraichir(a); }, ECRIT_MS);
    if (nouveau) rafraichir(a);        // un morceau de texte arrive plusieurs fois par seconde : rien à redessiner
  }

  // Il va là où il agit. Une position inconnue ou relative à une fenêtre (GTK 4 sous Wayland) : il reste à son établi.
  function surCible(d) {
    if (!d.agent || !["reel", "pilote", "guide"].includes(d.mode) || d.repere === "fenetre") return;
    const c = versFenetre(d);
    if (!c || c.x + c.l < 0 || c.y + c.h < 0 || c.x > window.innerWidth || c.y > window.innerHeight) return;
    const a = reveiller(d.agent);
    if (!a) return;
    const rond = document.createElement("div");
    rond.className = "sb-cible";
    rond.style.cssText = `left:${c.x - 5}px;top:${c.y - 5}px;width:${c.l + 10}px;height:${c.h + 10}px`;
    monde.append(rond);
    setTimeout(() => { rond.remove(); signaler(); }, CIBLE_MS);
    // À côté de l'élément, jamais dessus : à droite, ou à gauche s'il n'y a pas la place.
    const droite = c.x + c.l + TAILLE / 2 + 12, x = droite + LARGEUR / 2 < window.innerWidth ? droite : Math.max(LARGEUR / 2, c.x - TAILLE / 2 - 12);
    a.phase = "cible";
    a.el.classList.add("sb-ailleurs");
    aller(a, x, Math.max(HAUTEUR, Math.min(sol(), c.y + c.h / 2 + TAILLE / 2))).then((oui) => { if (oui && a.phase === "cible") geste(a, "clic"); });
    clearTimeout(a.chronoCible);
    a.chronoCible = setTimeout(() => {
      a.el.classList.remove("sb-ailleurs");
      if (a.phase !== "cible") return;
      a.phase = "poste";
      aller(a, xPlace(a.place));
      rafraichir(a);
    }, CIBLE_MS);
  }

  // Flamou passe devant : la scène se vide tout de suite. Il s'en va : ceux qui travaillent reviennent.
  function surDevant(d) {
    const avant = devant;
    devant = Boolean(d.devant);
    if (devant) { if (!avant) vider(); return; }
    if (avant) surEtat({ agents: etats, arret_global: arret });
  }
  function vider() { [...acteurs.values()].forEach(retirer); monde.replaceChildren(); signaler(); }

  function surEtat(d) {
    const avant = etats;
    etats = d.agents || {};
    arret = Boolean(d.arret_global);
    if (MODES_PRESENCE.includes(d.presence_bureau) && d.presence_bureau !== mode) {
      mode = d.presence_bureau;
      if (mode === "jamais") { enAttente.clear(); vider(); }
    }
    if (mode === "jamais" || devant) return;
    for (const id of Object.keys(etats)) {
      let a = acteurs.get(id);
      if (auTravail(id)) a = reveiller(id);
      else if (!a && flaneur(id) && placeLibre() >= 0) { a = entrer(id); if (a) flaner(a); }
      if (!a) continue;
      if (arret) { a.outil = null; a.ecrit = a.attend = false; }
      // Une carte posée à l'instant se voit ; une vieille carte ne le retient pas à l'écran.
      else if (etats[id] === "attend" && avant[id] && avant[id] !== "attend" && !a.attend) {
        a.attend = true;
        clearTimeout(a.chronoAttend);
        a.chronoAttend = setTimeout(() => { a.attend = false; rafraichir(a); }, ATTEND_MS);
      } else if (etats[id] !== "attend") a.attend = false;
      if (a.phase === "flane" && !flaneur(id) && !occupe(a)) partir(a); else rafraichir(a);
    }
  }

  window.addEventListener("resize", () => { for (const a of acteurs.values()) if (a.phase !== "cible" && a.phase !== "sort") aller(a, xPlace(a.place)); });

  function surBulle(d) {
    const id = d.ouverte ? d.agent || "majordome" : "";
    if (id === bulle) return;
    bulle = id;
    if (acteurs.has(id)) retirer(acteurs.get(id));
    for (const a of acteurs.values()) if (a.phase !== "cible" && a.phase !== "sort") aller(a, xPlace(a.place));
    if (!id) surEtat({ agents: etats, arret_global: arret });
  }

  function evenement(d) {
    if (!d || typeof d !== "object") return;
    if (d.type === "etat") surEtat(d);
    else if (d.type === "bulle") surBulle(d);
    else if (d.type === "devant") surDevant(d);
    else if (mode === "jamais") return;
    else if (d.type === "outil") surOutil(d);
    else if (devant) return;
    else if (d.type === "debut" || d.type === "texte") surTexte(d);
    else if (d.type === "bureau_cible") surCible(d);
  }

  return { evenement, actif: () => visible, mode: () => mode, acteurs: () => [...acteurs.values()].map((a) => ({ id: a.id, phase: a.phase, genre: a.genre, x: a.x, y: a.y })) };
}
