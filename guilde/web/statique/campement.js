import { t, trad, traduireDOM } from "./i18n.js";
// Le campement : toute l'équipe autour du feu, et une tente par projet.
// - Chaque agent a son nom sur un micro-écriteau planté près de lui. Un écriteau qui en gênerait un autre, ou le décor, se décale autour de son agent : tous restent lisibles.
// - Jusqu'à douze agents, tout le monde est autour du feu. Au-delà, une dizaine : ceux qui t'attendent, travaillent, t'ont
//   écrit ou à qui tu parles le plus ; les autres sont devant la tente de leur projet.
// - Une tente est un projet (ses salons) : éclairée quand on y travaille, elle mène à l'établi du projet (etabli.js). Tant qu'il y en a moins de deux, une tente libre invite à créer un groupe.
// - Le Majordome est le feu lui-même, au centre : on le touche pour lui parler. Le Forgeron n'est pas autour du feu : il est à sa forge, en bas à gauche (forge.js).
// app.js prête ses outils (o) ; la flamme vit dans flamme.js, les avatars en relief dans avatars3d.js.
import { forge } from "/s/forge.js";
import { fondForet, alentoursForet, defsAlentours, decorSol, phaseLuneActive } from "/s/decor.js";
import { titrePancarte } from "/s/pancarte.js";
import { tournerVers, faireGeste } from "/s/avatars3d.js";

// --- le bois du feu : une écorce, un bout coupé clair avec ses cernes, rougi vers la flamme qui l'éclaire ---------
const cernes = (x, y, rx, ry) => `<ellipse cx="${x}" cy="${y}" rx="${rx}" ry="${ry}" fill="#8A5238"/><ellipse cx="${x}" cy="${y}" rx="${rx * 0.86}" ry="${ry * 0.88}" fill="#E6B884"/>
  <g fill="none" stroke="#B57C4E" stroke-width="${(Math.max(rx, ry) * 0.085).toFixed(2)}"><ellipse cx="${x}" cy="${y}" rx="${rx * 0.57}" ry="${ry * 0.6}"/><ellipse cx="${x}" cy="${y}" rx="${rx * 0.27}" ry="${ry * 0.3}"/></g>`;
function buche(x1, y1, x2, y2, r) {
  const l = Math.hypot(x2 - x1, y2 - y1), a = Math.atan2(y2 - y1, x2 - x1) * 180 / Math.PI;
  return `<g transform="translate(${x1} ${y1}) rotate(${a.toFixed(1)})${Math.abs(a) > 90 ? " scale(1 -1)" : ""}"><path d="M0 ${-r}H${l}q${r * 0.8} ${r} 0 ${2 * r}H0Z" fill="url(#f-buche)"/><path d="M0 ${r}H${l}" stroke="#8A4526" stroke-width="${r * 0.2}"/>
    <path d="M${r * 0.4} ${-r * 0.66}H${l * 0.46}" stroke="#D08A58" stroke-width="${r * 0.26}" stroke-linecap="round"/><path d="M${l * 0.17} ${-r * 0.1}h${l * 0.14}M${l * 0.24} ${r * 0.5}h${l * 0.13}" stroke="#5E3722" stroke-width="${r * 0.2}" stroke-linecap="round"/>
    <path d="M${l * 0.45} ${r * 0.14}h${l * 0.09}M${l * 0.6} ${r * 0.55}h${l * 0.07}" stroke="#FFD978" stroke-width="${r * 0.24}" stroke-linecap="round"/>${cernes(0, 0, r * 0.62, r)}</g>`;
}
const galets = (l) => l.map(([x, y, a, b]) => `<ellipse cx="${x}" cy="${y}" rx="${a}" ry="${b}" fill="#3D3F54"/><ellipse cx="${x + (50 - x) * 0.02}" cy="${y - b * 0.2}" rx="${a * 0.86}" ry="${b * 0.74}" fill="#5B5D75"/><path d="M${x - a * 0.42} ${y - b * 0.52}q${a * 0.42} ${-b * 0.34} ${a * 0.84} 0" stroke="#C98A6B" stroke-width="1.1" stroke-linecap="round" fill="none"/>`).join("");
const BOIS = `<defs><linearGradient id="f-buche"><stop offset=".12" stop-color="#8A5238"/><stop offset=".5" stop-color="#C9622F"/><stop offset=".8" stop-color="#FF8A3D"/></linearGradient></defs>${buche(79, 90.5, 31, 79.5, 6.4)}${buche(21, 90.5, 69, 79.5, 6.4)}`;

// La flamme seule (dans la lanterne, sur le fanion), puis sur ses bûches, puis dans son cercle de galets que le feu éclaire.
export const FLAMME_NUE = `<g class="flamou-taille"><g class="flamou-pose"><g class="flamou-vie"><ellipse class="lueur-parole" cx="50" cy="56" rx="30" ry="32" fill="#FFD978"/><g class="flamme"><path d="M52 11C55 25 77 33 77 56C77 71 66 80 50 80C34 80 23 71 23 56C23 45 29 39 33 30C35 37 39 41 43 41C49 33 47 20 52 11Z" fill="url(#f-flamme)"/>
  <path d="M50 44C53 51 64 55 64 66C64 74 58 78 50 78C42 78 36 74 36 66C36 57 47 52 50 44Z" fill="#FFD978"/></g>
</g></g>
  <g class="flamou-yeux">${[43.5, 56.5].map((x) => `<g class="oeil-feu" data-x="${x}"><ellipse cx="${x}" cy="64" rx="3.6" ry="6.2" fill="#1A1826"/><circle cx="${x + 1.08}" cy="61.5" r="1.37" fill="#fff"/></g>`).join("")}</g><g class="etincelles-flamou"><circle class="etincelle-flamou" cx="40" cy="30" r="2.6" fill="#FFD978"/><circle class="etincelle-flamou" cx="59" cy="34" r="2.3" fill="#FFB03A"/><circle class="etincelle-flamou" cx="47" cy="24" r="2" fill="#FFF1B8"/><circle class="etincelle-flamou" cx="54" cy="27" r="2.4" fill="#FFD978"/></g></g>`;
export const FLAMME = BOIS + FLAMME_NUE;
export const FOYER = `<g class="lueur-foyer"><ellipse cx="50" cy="91" rx="46" ry="11" fill="#FF8A3D" opacity=".16"/><ellipse cx="50" cy="90" rx="31" ry="7.5" fill="#FFB03A" opacity=".3"/></g><g class="large">${galets([[13, 82, 6.5, 4.6], [87, 82, 6.5, 4.6], [4.5, 89, 7.4, 5.4], [95.5, 89, 7.4, 5.4]])}</g>${FLAMME}${galets([[35, 98, 7.6, 5.2], [51, 99.5, 7.2, 5], [66, 98, 7.8, 5.4]])}`;


// Le décor (decor.js) : une clairière en forêt par une nuit bleue. Le dégradé de la flamme reste défini ici, à l'identique, et la lueur
// du feu aussi : le décor ne pose rien sur le feu ni dessous.
export function dessinerScene(w, h, sol, e, titreBas) {
  const cx = w / 2;
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><defs>
      <linearGradient id="f-flamme" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FF6A3D"/><stop offset="1" stop-color="#FFB03A"/></linearGradient></defs>
    ${fondForet(w, h, sol, e, titreBas)}
  </svg><div class="lueur" style="left:${cx - 430 * e}px;top:${sol - 230 * e}px;width:${860 * e}px;height:${500 * e}px"></div>`;
}

// Autour du campement, au-delà des bords : le même ciel, la même forêt, le même sol, pour qu'on puisse le voir de loin (par
// l'entrée d'une tente, etabli.js) sans jamais voir où il s'arrête. Trois fois sa taille ; le campement se dessine par-dessus.
export function dessinerAlentours(w, h, sol, e) {
  return `<svg width="${3 * w}" height="${3 * h}" viewBox="${-w} ${-h} ${3 * w} ${3 * h}" style="position:absolute;left:${-w}px;top:${-h}px" aria-hidden="true"><defs>${defsAlentours()}</defs>
    ${alentoursForet(w, h, sol, e)}</svg>`;
}

// Où s'assoit un côté du cercle selon le nombre d'agents de ce côté, de l'arrière vers l'avant : [écart au feu, hauteur, taille].
// Les places sont assez écartées pour qu'un nom tienne sous chacun.
const PLACES = { large: [[], [[150, 64, 2]], [[215, -4, 1.5], [108, 112, 1.95]], [[118, -10, 1.3], [215, 40, 1.6], [112, 110, 1.95]],
    [[112, -14, 1.2], [228, -2, 1.4], [218, 114, 1.65], [104, 120, 1.95]],
    [[100, -18, 1.15], [200, -18, 1.25], [304, 16, 1.4], [206, 114, 1.65], [98, 122, 1.9]],
    [[100, -20, 1.1], [180, -20, 1.2], [264, -6, 1.3], [334, 48, 1.45], [218, 116, 1.65], [98, 124, 1.9]]] };
PLACES.etroit = [...PLACES.large.slice(0, 3), [[118, -4, 1.35], [190, 42, 1.7], [112, 100, 2]], [[100, -12, 1.2], [185, 12, 1.4], [235, 78, 1.6], [112, 108, 1.9]],
  [[92, -18, 1.1], [168, -10, 1.2], [238, 28, 1.35], [200, 92, 1.55], [98, 118, 1.8]],
  [[88, -20, 1.05], [158, -22, 1.1], [232, 0, 1.2], [245, 62, 1.35], [178, 108, 1.55], [92, 122, 1.75]]];
const TOUS = 12, AU_FEU = 10;      // jusqu'à TOUS agents, personne n'est à part ; au-delà, AU_FEU autour du feu
const TRAVAIL = ["reflechit", "ecrit", "navigue", "range"], CALMES = ["repos", "pause", "dort"];

let numero = 0;
// La tente scoute, vue de trois quarts ; retournee : l'entrée de l'autre côté.
export function tente(largeur, allumee, retournee) {
  const id = `f-tente-${++numero}`;
  return `<svg width="${largeur}" height="${Math.round(largeur * 0.62)}" viewBox="0 0 200 124" aria-hidden="true"><defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="${allumee ? "#FFD98A" : "#131A20"}"/><stop offset="1" stop-color="${allumee ? "#F08A3C" : "#0C1116"}"/></linearGradient></defs>
    <g${retournee ? ' transform="translate(200 0) scale(-1 1)"' : ""}><ellipse cx="100" cy="119" rx="102" ry="8" fill="#000" opacity=".35"/>
    <path d="M166 22L196 112M66 10L-6 116" stroke="#8C8577" stroke-width="1.6"/><path d="M194 106l3 10M-5 110l-3 8" stroke="#B87349" stroke-width="4" stroke-linecap="round"/>
    <path d="M66 12Q116 26 164 22Q172 66 190 112Q150 120 118 120Q98 62 66 12Z" fill="#37593A"/><path d="M66 12Q116 26 164 22L166 30Q118 36 71 22Z" fill="#4E7A4B" opacity=".75"/>
    <path d="M113 20Q132 66 152 118" stroke="#2A4530" stroke-width="2" fill="none"/><path d="M66 12Q44 62 12 118Q66 124 118 120Q98 62 66 12Z" fill="#4E7A4B"/>
    <path d="M66 34Q54 76 38 120Q66 122 92 121Q82 76 66 34Z" fill="url(#${id})"/>
    <path d="M66 34Q50 70 26 119L40 120Q50 96 50 84Q60 60 66 34ZM66 34Q84 72 106 120L92 121Q84 98 82 84Q72 60 66 34Z" fill="#2A4530"/>
    <path d="M66 13V3" stroke="#B87349" stroke-width="5" stroke-linecap="round"/><path d="M164 23V14" stroke="#8A5238" stroke-width="4" stroke-linecap="round"/></g></svg>`;
}
const BUCHE = (l) => `<svg width="${l}" height="${Math.round(l * 0.2)}" viewBox="0 0 120 24" aria-hidden="true"><ellipse cx="60" cy="22" rx="60" ry="4" fill="#000" opacity=".35"/><rect x="2" y="3" width="116" height="18" rx="9" fill="#6E4630"/>
  <rect x="8" y="5" width="98" height="4" rx="2" fill="#8F5E40"/><ellipse cx="111" cy="12" rx="7" ry="9" fill="#C08A5C"/><ellipse cx="111" cy="12" rx="3.4" ry="4.6" fill="none" stroke="#8A5238" stroke-width="1.4"/></svg>`;


const CLE_DOSSIERS = "flamou.dossiers-tentes.v1";

function chargerDossiers() {
  try {
    const brut = JSON.parse(localStorage.getItem(CLE_DOSSIERS) || "[]");
    if (!Array.isArray(brut)) return [];
    return brut
      .filter((d) => d && typeof d.id === "string" && typeof d.nom === "string" && Array.isArray(d.tentes))
      .map((d) => ({ id: d.id, nom: d.nom.trim() || t("camp.dossier", "Dossier"), tentes: [...new Set(d.tentes.filter((x) => typeof x === "string"))] }))
      .filter((d) => d.tentes.length >= 2);
  } catch {
    return [];
  }
}

function sauverDossiers(liste) {
  try {
    const propres = liste.filter((d) => d && Array.isArray(d.tentes) && d.tentes.length >= 2);
    localStorage.setItem(CLE_DOSSIERS, JSON.stringify(propres));
  } catch { /* stockage indisponible */ }
}

function nomDossierSuivant(liste) {
  const pris = new Set(liste.map((d) => d.nom));
  let k = 1;
  while (pris.has(t("camp.dossier_n", "Dossier {n}", { n: k }))) k++;
  return t("camp.dossier_n", "Dossier {n}", { n: k });
}

// Réconcilie les dossiers sauvegardés avec les tentes réellement affichées dans la bande du bas.
// Un dossier n'apparaît que s'il réunit au moins deux tentes présentes dans la bande ; sinon la tente restante s'affiche seule.
export function reconcilierDossiers(bande, dossiers) {
  const parFil = new Map(bande.map((t) => [t.fil, t]));
  const utilises = new Set();
  const actifs = new Map();
  for (const d of dossiers || []) {
    const presentes = [];
    for (const fil of d.tentes || []) {
      if (parFil.has(fil) && !utilises.has(fil)) presentes.push(parFil.get(fil));
    }
    if (presentes.length >= 2) {
      for (const t of presentes) utilises.add(t.fil);
      actifs.set(presentes[0].fil, { dossier: d, tentes: presentes });
    }
  }
  const elements = [];
  for (const t of bande) {
    if (actifs.has(t.fil)) {
      const { dossier, tentes } = actifs.get(t.fil);
      elements.push({ type: "dossier", id: dossier.id, nom: dossier.nom, tentes });
    } else if (!utilises.has(t.fil)) {
      elements.push({ type: "tente", tente: t });
    }
  }
  return elements;
}

export function campement(o) {
  const { E, esc, av, etatDe, activites, LISTE, calme } = o;
  const $ = (s) => document.querySelector(s);
  let pose = null;       // ce qui est dessiné : { scene, tentes, cercle (clés), obs }
  let assis = null;      // qui est autour du feu quand l'équipe est trop grande ; ils gardent leur place tant qu'on regarde
  let attendu = 0, dernierE = 1;
  const enDescente = new Set(), pretsAMarcher = new Map(), marches = new Map();
  const enPause = () => document.hidden || document.body.classList.contains("cachee") || document.body.classList.contains("traversee");

  const prive = (id) => E.fils.find((f) => f.id === "prive:" + id);
  const neuf = (id) => !!prive(id)?.non_lus;
  const note = (id) => { const e = etatDe(id); return e === "attend" ? 4 : TRAVAIL.includes(e) ? 3 : neuf(id) ? 2 : e === "dort" || LISTE.cache("prive:" + id) ? 0 : 1; };
  const FORGE = forge({ E, etatDe, place: (...x) => place(...x), surCreation: preparerArrivee, surDescente: demarrerMarche });
  const equipe = () => Object.values(E.agents).filter((a) => a.id !== "forgeron" && a.id !== "majordome").sort((a, b) => (b.id === "majordome") - (a.id === "majordome")).map((a) => a.id);

  function autourDuFeu() {
    const tous = equipe();
    if (tous.length <= TOUS) { assis = null; return tous; }
    if (!assis || assis.some((id) => !E.agents[id])) {
      const vu = (id) => prive(id)?.dernier?.id || 0;
      assis = [...tous].sort((a, b) => (b === "majordome") - (a === "majordome") || note(b) - note(a) || vu(b) - vu(a)).slice(0, AU_FEU);
    }
    // Quelqu'un t'attend dans sa tente : il vient au feu, à la place du moins occupé.
    for (const id of tous) if (etatDe(id) === "attend" && !assis.includes(id)) {
      const moins = assis.filter((x) => x !== "majordome").sort((a, b) => note(a) - note(b))[0];
      if (note(moins) < 4) assis[assis.indexOf(moins)] = id;
    }
    return assis;
  }

  // Les projets : un salon, ou tous les salons d'un même projet. Les masqués n'ont pas de tente.
  function projets(auFeu) {
    const par = new Map();
    for (const f of E.fils) {
      if (f.type !== "salon" || LISTE.cache(f.id)) continue;
      const cle = f.projet ? "projet:" + f.projet : f.id, p = par.get(cle) || { cle, salons: [], membres: new Set() };
      p.salons.push(f); f.membres.forEach((m) => E.agents[m] && p.membres.add(m));
      par.set(cle, p);
    }
    const actifs = new Set(E.inst.chantiers || []), pris = new Set([...auFeu, "majordome", "forgeron"]);      // Flamou est le feu, le Forgeron sa forge : jamais en double devant une tente
    const l = [...par.values()].sort((a, b) => (a.cle < b.cle ? -1 : 1)).map((p) => {
      const principal = p.salons.find((f) => "projet:" + f.nom === p.cle) || p.salons[0];
      const ici = (f) => p.salons.includes(f) || (f.projet && "projet:" + f.projet === p.cle);
      const reste = [...p.membres].filter((id) => !pris.has(id)).sort((a, b) => note(b) - note(a));
      reste.forEach((id) => pris.add(id));      // un agent de deux projets n'est dessiné qu'une fois
      return { fil: principal.id, nom: principal.titre || o.joli(p.cle.slice(p.cle.indexOf(":") + 1)), n: p.membres.size, dehors: reste.slice(0, 4),
        allumee: E.fils.some((f) => actifs.has(f.id) && ici(f)), neuf: p.salons.some((f) => f.non_lus), epingle: p.salons.some((f) => E.rangement?.epingles?.includes(f.id)) };
    });
    return l.sort((a, b) => b.epingle - a.epingle);
  }

  // --- le dessin ------------------------------------------------------------------------------------------

  // Le nom au sol : ce que fait l'agent s'affiche avec s'il est occupé, sinon au survol.
  function nom(id, fait = "") {
    const e = etatDe(id), n = e === "repos" && neuf(id);
    return `<b>${titrePancarte(E.agents[id]?.nom || id, { hauteur: 11 })}</b><small>${esc(fait || (n ? t("camp.t_a_ecrit", "t'a écrit") : t("app.act." + e, activites[e] || "")))}</small>`;
  }
  const classes = (id) => (etatDe(id) === "attend" ? " attend" : "") + (!CALMES.includes(etatDe(id)) || neuf(id) ? " occupe" : "");
  const place = (id, x, y, t, z, plus = "") => `<a class="autour discret${plus}${classes(id)}${enDescente.has(id) || pretsAMarcher.has(id) ? " forge-attente" : ""}" href="#/fil/${encodeURIComponent("prive:" + id)}" data-agent="${esc(id)}" data-taille="${t}"
      style="left:${x}px;top:${y}px;width:${t}px;z-index:${z}">${av("agent:" + id, t)}<span class="nom-feu">${nom(id)}</span></a>`;
  const panneau = (p) => `<span class="ecriteau"><b>${titrePancarte(p.nom, { hauteur: 12 })}</b><small>${esc(p.allumee ? t("camp.au_travail", "au travail") : p.neuf ? t("camp.du_nouveau", "du nouveau") : (p.n > 1 ? t("camp.agent_plus", "{n} agents", { n: p.n }) : t("camp.agent_un", "{n} agent", { n: p.n })))}</small></span>`;
  const etatTente = (p) => (p.allumee ? " allumee" : "") + (p.neuf ? " neuve" : "");

  // Combien de tentes tiennent de chaque côté : d'après la fenêtre seulement, pour ne jamais hésiter entre deux dessins.
  const parCote = (w, h) => (w < 860 ? 0 : h < 740 ? 1 : w < 1400 ? 2 : 3);
  // Où elles se plantent : [part de la place libre, pied (px sous l'horizon), largeur]. Celle de devant laisse voir les panneaux derrière elle.
  function emplacements(libre, e, n, panorama) {
    const l = Math.min(215 * e / 1.2, libre * 0.82), sous = (k) => l * k * 0.2 + (panorama ? 34 : 52), devant = (pied, k, kd) => pied + sous(k) + l * kd * 0.62;
    if (n <= 1) return [[panorama ? 0.26 : 0.46, (panorama ? 34 : 52) * e, l]];
    if (n === 2) return panorama
      ? [[0.26, 4 * e, l * 0.68], [0.42, devant(4 * e, 0.68, 0.94), l * 0.94]]
      : [[0.5, 4 * e, l * 0.62], [0.52, devant(4 * e, 0.62, 0.96), l * 0.96]];
    return panorama
      ? [[0.2, 2 * e, l * 0.56], [0.68, 40 * e, l * 0.62], [0.38, devant(40 * e, 0.62, 0.84), l * 0.84]]
      : [[0.24, 2 * e, l * 0.52], [0.74, 40 * e, l * 0.6], [0.42, devant(40 * e, 0.6, 0.82), l * 0.82]];
  }

  // --- dossiers de tentes dans la bande du bas (verre liquide squircle) ----------------------------------
  let dossiers = chargerDossiers();
  let derniereBande = [];
  let dossierOuvert = null;
  let ignorerClic = false;
  let gliss = null;
  let ecouteEchap = null;

  function elaguerDossiers(tous) {
    const valides = new Set(tous.map((t) => t.fil));
    let modifie = false;
    const suivants = [];
    for (const d of dossiers) {
      const tentes = d.tentes.filter((fil) => valides.has(fil));
      if (tentes.length !== d.tentes.length) modifie = true;
      if (tentes.length >= 2) suivants.push({ ...d, tentes });
      else modifie = true;
    }
    if (modifie) { dossiers = suivants; sauverDossiers(dossiers); }
  }

  function retirerDeTous(fils) {
    const aRetirer = new Set(fils);
    const suivants = [];
    for (const d of dossiers) {
      const tentes = d.tentes.filter((f) => !aRetirer.has(f));
      if (tentes.length >= 2) suivants.push({ ...d, tentes });
    }
    dossiers = suivants;
  }

  function creerDossier(cibleFil, glisseFil) {
    if (!cibleFil || !glisseFil || cibleFil === glisseFil) return;
    retirerDeTous([cibleFil, glisseFil]);
    const id = "dossier-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 6);
    dossiers.push({ id, nom: nomDossierSuivant(dossiers), tentes: [cibleFil, glisseFil] });
    sauverDossiers(dossiers);
    rendreBande(derniereBande);
    nommer();
  }

  function ajouterAuDossier(dossierId, glisseFil) {
    const cible = dossiers.find((d) => d.id === dossierId);
    if (!cible || !glisseFil || cible.tentes.includes(glisseFil)) return;
    retirerDeTous([glisseFil]);
    const retrouve = dossiers.find((d) => d.id === dossierId);
    if (!retrouve) return;
    retrouve.tentes.push(glisseFil);
    sauverDossiers(dossiers);
    rendreBande(derniereBande);
    nommer();
  }

  function sortirDuDossier(dossierId, fil) {
    const suivants = [];
    for (const d of dossiers) {
      if (d.id !== dossierId) { suivants.push(d); continue; }
      const tentes = d.tentes.filter((f) => f !== fil);
      if (tentes.length >= 2) suivants.push({ ...d, tentes });
    }
    dossiers = suivants;
    sauverDossiers(dossiers);
    rendreBande(derniereBande);
    nommer();
  }

  function renommerDossier(dossierId, nouveauNom) {
    const d = dossiers.find((x) => x.id === dossierId);
    const propre = (nouveauNom || "").trim();
    if (!d || !propre || d.nom === propre) return;
    d.nom = propre;
    sauverDossiers(dossiers);
    rendreBande(derniereBande);
  }

  const htmlTenteBande = (t) => `<a class="tente${etatTente(t)}" href="#/projet/${encodeURIComponent(t.fil)}" data-fil="${esc(t.fil)}" draggable="false">${tente(76, t.allumee)}${panneau(t)}</a>`;

  function htmlDossierFerme(el) {
    const n = el.tentes.length;
    const allumee = el.tentes.some((t) => t.allumee), neuve = el.tentes.some((t) => t.neuf);
    const etat = (allumee ? " allumee" : "") + (neuve ? " neuve" : "");
    const apercus = n <= 4 ? el.tentes : el.tentes.slice(0, 3);
    const grille = apercus.map((t) => `<span class="dossier-mini">${tente(24, t.allumee)}</span>`).join("")
      + (n > 4 ? `<span class="dossier-plus">+${n - 3}</span>` : "");
    const ouvert = dossierOuvert === el.id;
    return `<button type="button" class="dossier-tentes${etat}" data-dossier="${esc(el.id)}" aria-haspopup="dialog" aria-expanded="${ouvert ? "true" : "false"}" aria-label="${esc(el.nom)}, ${n} groupes">
      <span class="dossier-tuile"><span class="dossier-grille">${grille}</span></span>
      <span class="ecriteau dossier-ecriteau"><b>${titrePancarte(el.nom, { hauteur: 12 })}</b><small>${esc(t("camp.groupes_nb", "{n} groupes", { n }))}</small></span>
    </button>`;
  }

  function fermerDossier() {
    dossierOuvert = null;
    document.querySelector(".dossier-voile")?.remove();
    if (ecouteEchap) { document.removeEventListener("keydown", ecouteEchap); ecouteEchap = null; }
    document.querySelectorAll("#bande-tentes .dossier-tentes[aria-expanded='true']").forEach((b) => b.setAttribute("aria-expanded", "false"));
  }

  function positionnerBulle(bulle, dossierId) {
    const ancre = document.querySelector(`#bande-tentes .dossier-tentes[data-dossier="${CSS.escape(dossierId)}"]`) || $("#bande-tentes");
    const bande = $("#bande-tentes");
    const marge = 12;
    const bw = bulle.offsetWidth || 320, bh = bulle.offsetHeight || 220;
    const rAncre = ancre ? ancre.getBoundingClientRect() : { left: window.innerWidth / 2, width: 0, top: window.innerHeight - 120 };
    const rBande = bande ? bande.getBoundingClientRect() : rAncre;
    const cx = rAncre.left + rAncre.width / 2;
    const gauche = Math.max(marge, Math.min(window.innerWidth - bw - marge, Math.round(cx - bw / 2)));
    const hautMax = Math.max(marge, Math.round(rBande.top - bh - 12));
    const haut = hautMax < marge ? Math.max(marge, Math.round((window.innerHeight - bh) / 2)) : hautMax;
    bulle.style.left = gauche + "px";
    bulle.style.top = haut + "px";
  }

  function mettreAJourBulleDossier(el) {
    let voile = document.querySelector(".dossier-voile");
    if (!voile) {
      voile = document.createElement("div");
      voile.className = "dossier-voile";
      document.body.appendChild(voile);
      voile.addEventListener("click", (e) => { if (e.target === voile) fermerDossier(); });
    }
    const contenu = el.tentes.map((t) => `<div class="dossier-item">
      <a class="tente dossier-tente${etatTente(t)}" href="#/projet/${encodeURIComponent(t.fil)}" data-fil="${esc(t.fil)}" draggable="false">${tente(76, t.allumee)}${panneau(t)}</a>
      <button type="button" class="dossier-sortir" data-sortir="${esc(t.fil)}" aria-label="${esc(trad("camp.sortir_dossier", "Sortir du dossier"))}" title="${esc(trad("camp.sortir_dossier", "Sortir du dossier"))}">&times;</button>
    </div>`).join("");
    voile.innerHTML = `<div class="dossier-bulle" role="dialog" aria-modal="true" aria-label="${esc(el.nom)}" data-dossier="${esc(el.id)}">
      <div class="dossier-entete">
        <input type="text" class="dossier-titre" value="${esc(el.nom)}" maxlength="40" aria-label="${esc(t("camp.nom_dossier", "Nom du dossier"))}">
        <button type="button" class="dossier-fermer" aria-label="${esc(t("camp.fermer_dossier", "Fermer le dossier"))}" title="${esc(t("rc.fermer", "Fermer"))}">&times;</button>
      </div>
      <div class="dossier-contenu">${contenu}</div>
    </div>`;
    const bulle = voile.querySelector(".dossier-bulle");
    const titre = bulle.querySelector(".dossier-titre");
    bulle.querySelector(".dossier-fermer").addEventListener("click", fermerDossier);
    titre.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); titre.blur(); }
      else if (e.key === "Escape") { e.stopPropagation(); titre.value = el.nom; titre.blur(); }
    });
    titre.addEventListener("blur", () => {
      const v = titre.value.trim();
      if (v && v !== el.nom) renommerDossier(el.id, v);
      else titre.value = el.nom;
    });
    bulle.addEventListener("dragstart", (e) => { if (e.target.closest(".dossier-tente")) e.preventDefault(); });
    bulle.addEventListener("click", (e) => {
      const sortir = e.target.closest(".dossier-sortir");
      if (sortir) { e.preventDefault(); e.stopPropagation(); sortirDuDossier(el.id, sortir.dataset.sortir); return; }
      const lien = e.target.closest(".dossier-tente");
      if (lien) {
        if (ignorerClic) { e.preventDefault(); e.stopPropagation(); return; }
        fermerDossier();
      }
    });
    bulle.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      if (e.target.closest(".dossier-sortir")) return;
      const a = e.target.closest(".dossier-tente[data-fil]");
      if (!a) return;
      demarrerSuiviGliss(e, a, "dossier", el.id, bulle);
    });
    positionnerBulle(bulle, el.id);
    if (!ecouteEchap) {
      ecouteEchap = (e) => { if (e.key === "Escape") fermerDossier(); };
      document.addEventListener("keydown", ecouteEchap);
    }
  }

  function ouvrirDossier(dossierId) {
    const elements = reconcilierDossiers(derniereBande, dossiers);
    const el = elements.find((x) => x.type === "dossier" && x.id === dossierId);
    if (!el) return;
    dossierOuvert = dossierId;
    document.querySelectorAll("#bande-tentes .dossier-tentes").forEach((b) => b.setAttribute("aria-expanded", b.dataset.dossier === dossierId ? "true" : "false"));
    mettreAJourBulleDossier(el);
  }

  function creerFantome(el, x, y) {
    const f = document.createElement("div");
    f.className = "tente-fantome";
    f.innerHTML = el.innerHTML;
    f.style.width = Math.max(88, Math.round(el.getBoundingClientRect().width)) + "px";
    f.style.transform = `translate3d(${Math.round(x)}px, ${Math.round(y)}px, 0) translate(-50%, -50%) scale(1.06)`;
    document.body.appendChild(f);
    return f;
  }

  function nettoyerGliss() {
    if (!gliss) return;
    window.removeEventListener("pointermove", surGlissMove);
    window.removeEventListener("pointerup", surGlissFin);
    window.removeEventListener("pointercancel", surGlissFin);
    clearTimeout(gliss.minuteur);
    gliss.fantome?.remove();
    gliss.el?.classList.remove("en-glissement");
    gliss.cible?.classList.remove("cible-fusion");
    gliss.bulle?.classList.remove("hors-bulle");
    document.body.classList.remove("glisser-tente");
    gliss = null;
  }

  function chercherCibleBande(x, y, filGlisse) {
    const sous = document.elementsFromPoint(x, y);
    for (const n of sous) {
      const d = n.closest?.("#bande-tentes .dossier-tentes[data-dossier]");
      if (d) return d;
      const t = n.closest?.("#bande-tentes .tente[data-fil]");
      if (t && t.dataset.fil !== filGlisse) return t;
    }
    return null;
  }

  function estHorsRect(x, y, r) {
    return x < r.left || x > r.right || y < r.top || y > r.bottom;
  }

  // Au doigt, un appui long attrape la tente (la bande garde son défilement) ; à la souris, un déplacement de plus de 8 px.
  function activerGliss(x, y) {
    if (!gliss || gliss.actif) return;
    gliss.actif = true;
    document.body.classList.add("glisser-tente");
    gliss.el.classList.add("en-glissement");
    gliss.fantome = creerFantome(gliss.el, x, y);
  }

  function surGlissMove(e) {
    if (!gliss || e.pointerId !== gliss.pointerId) return;
    if (!gliss.actif) {
      const loin = Math.hypot(e.clientX - gliss.startX, e.clientY - gliss.startY) >= 8;
      if (gliss.tactile) { if (loin) nettoyerGliss(); return; }      // le doigt défile : pas de glisser
      if (!loin) return;
      activerGliss(e.clientX, e.clientY);
    }
    gliss.fantome.style.transform = `translate3d(${Math.round(e.clientX)}px, ${Math.round(e.clientY)}px, 0) translate(-50%, -50%) scale(1.06)`;
    if (gliss.source === "bande") {
      const nouvelle = chercherCibleBande(e.clientX, e.clientY, gliss.fil);
      if (nouvelle !== gliss.cible) {
        gliss.cible?.classList.remove("cible-fusion");
        gliss.cible = nouvelle;
        gliss.cible?.classList.add("cible-fusion");
      }
    } else if (gliss.source === "dossier" && gliss.bulle) {
      const hors = estHorsRect(e.clientX, e.clientY, gliss.bulle.getBoundingClientRect());
      gliss.horsBulle = hors;
      gliss.bulle.classList.toggle("hors-bulle", hors);
    }
  }

  function surGlissFin(e) {
    if (!gliss || e.pointerId !== gliss.pointerId) return;
    const etat = gliss;
    const valide = e.type === "pointerup";
    nettoyerGliss();
    if (!etat.actif) return;
    ignorerClic = true;
    setTimeout(() => { ignorerClic = false; }, 60);
    if (!valide) return;
    if (etat.source === "bande" && etat.cible) {
      if (etat.cible.dataset.dossier) ajouterAuDossier(etat.cible.dataset.dossier, etat.fil);
      else if (etat.cible.dataset.fil) creerDossier(etat.cible.dataset.fil, etat.fil);
    } else if (etat.source === "dossier" && etat.horsBulle) {
      sortirDuDossier(etat.dossierId, etat.fil);
    }
  }

  function demarrerSuiviGliss(e, el, source, dossierId = null, bulle = null) {
    nettoyerGliss();
    gliss = { source, el, fil: el.dataset.fil, dossierId, bulle, startX: e.clientX, startY: e.clientY, pointerId: e.pointerId, actif: false, fantome: null, cible: null, horsBulle: false, tactile: e.pointerType === "touch", minuteur: 0 };
    if (gliss.tactile) gliss.minuteur = setTimeout(() => activerGliss(gliss.startX, gliss.startY), 320);
    window.addEventListener("pointermove", surGlissMove);
    window.addEventListener("pointerup", surGlissFin);
    window.addEventListener("pointercancel", surGlissFin);
  }

  function initialiserBande(nav) {
    if (nav.dataset.dossiersInit) return;
    nav.dataset.dossiersInit = "1";
    nav.addEventListener("dragstart", (e) => { if (e.target.closest(".tente")) e.preventDefault(); });
    nav.addEventListener("contextmenu", (e) => { if (gliss?.tactile) { e.preventDefault(); e.stopPropagation(); } });
    // Une tente attrapée au doigt : la page ne défile plus sous elle.
    document.addEventListener("touchmove", (e) => { if (gliss?.actif && e.cancelable) e.preventDefault(); }, { passive: false });
    window.addEventListener("hashchange", () => { if (dossierOuvert) fermerDossier(); });
    nav.addEventListener("click", (e) => {
      if (ignorerClic) { e.preventDefault(); e.stopPropagation(); return; }
      const d = e.target.closest(".dossier-tentes[data-dossier]");
      if (d) { e.preventDefault(); ouvrirDossier(d.dataset.dossier); }
    });
    nav.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      const a = e.target.closest(".tente[data-fil]");
      if (!a) return;
      demarrerSuiviGliss(e, a, "bande");
    });
  }

  function rendreBande(bande, tous) {
    derniereBande = bande;
    if (tous) elaguerDossiers(tous);
    const nav = $("#bande-tentes");
    if (!nav) return;
    initialiserBande(nav);
    const elements = reconcilierDossiers(bande, dossiers);
    nav.innerHTML = elements.map((el) => el.type === "dossier" ? htmlDossierFerme(el) : htmlTenteBande(el.tente)).join("");
    if (dossierOuvert) {
      const actif = elements.find((el) => el.type === "dossier" && el.id === dossierOuvert);
      if (actif) mettreAJourBulleDossier(actif);
      else fermerDossier();
    }
  }

  // Téléphone : le paysage devient un panorama large, que l'on fait glisser au doigt de gauche à droite. Le titre, la bande
  // du bas et la saisie restent dans la fenêtre. À l'ouverture, le panorama est centré sur le feu.
  const PANORAMA = 700, TEL = "(max-width: 799px)";
  const surTelephone = () => matchMedia(TEL).matches;
  let panoramaCentre = null, centrePose = null;      // centrePose : défilement du dernier centrage, pour recentrer si la piste s'allonge ensuite
  function preparerPanorama(v) {
    const scene = v.querySelector("#scene"), place = v.querySelector("#place-feu");
    if (!scene || !place) return false;
    let pano = v.querySelector(":scope > .panorama");
    const veut = surTelephone() && !v.closest(".portail");
    if (veut && !pano) {
      pano = document.createElement("div");
      pano.className = "panorama";
      const piste = document.createElement("div");
      piste.className = "panorama-piste";
      pano.appendChild(piste);
      v.insertBefore(pano, v.firstChild);
      piste.appendChild(scene);
      piste.appendChild(place);
      v.classList.add("panorama-actif");
    } else if (!veut && pano) {
      const piste = pano.querySelector(".panorama-piste");
      v.insertBefore(scene, pano);
      const bande = v.querySelector("#bande-tentes");
      v.insertBefore(place, bande || null);
      pano.remove();
      v.classList.remove("panorama-actif");
      panoramaCentre = null; centrePose = null;
    }
    return veut;
  }
  // Panorama du téléphone : à l'ouverture, centrée sur le feu, la lune est en haut à droite, entière, à droite du titre.
  // On mesure sa place à l'écran, comme si le paysage était centré, et on la décale juste ce qu'il faut. Elle fait partie du ciel,
  // donc elle suit ensuite le paysage quand on le fait glisser.
  const MARGE_LUNE = 12;
  function calerLune(v) {
    const lune = v.querySelector("#decor-lune"), pano = v.querySelector(":scope > .panorama");
    if (!lune || !pano) return;
    lune.removeAttribute("transform");
    const disque = [...lune.querySelectorAll("circle")].map((c) => c.getBoundingClientRect()).find((r) => r.width > 40 && r.width < 90);
    if (!disque) return;
    const ref = centrePose ?? pano.scrollLeft;                          // le défilement réellement posé à l'ouverture, centré sur le feu
    const commeAuCentre = pano.scrollLeft - ref;                        // écart si le paysage a été glissé depuis
    const droite = disque.right + commeAuCentre;
    const dx = Math.round(document.documentElement.clientWidth - MARGE_LUNE - droite);
    if (dx) lune.setAttribute("transform", "translate(" + dx + " 0)");
  }

  function centrerPanorama(v) {
    const pano = v.querySelector(":scope > .panorama");
    if (!pano || panoramaCentre === pano) return;
    panoramaCentre = pano;
    paysageTouche = false;
    for (const ev of ["pointerdown", "touchstart", "wheel"]) pano.addEventListener(ev, () => { paysageTouche = true; }, { passive: true });
    pano.scrollLeft = centreDuFeu(pano);
    centrePose = pano.scrollLeft;
    // Le navigateur ramène parfois le panorama un peu vers la gauche juste après l'ouverture : tant que personne n'y a touché,
    // on remet le feu au centre, pour que la lune reste entière en haut à droite.
    for (const delai of [250, 450]) setTimeout(() => {
      if (paysageTouche || !pano.isConnected || panoramaCentre !== pano) return;
      const cible = centreDuFeu(pano);
      if (Math.abs(pano.scrollLeft - cible) > 2) { pano.scrollLeft = cible; centrePose = pano.scrollLeft; }
    }, delai);
  }
  let paysageTouche = false;
  const centreDuFeu = (pano) => Math.max(0, (pano.scrollWidth - pano.clientWidth) / 2 + decalageForge / 2);
  // La piste s'allonge parfois après le premier centrage (écriteaux mesurés plus tard) : si personne n'a fait glisser le paysage, on recentre le feu.
  function recentrerSiAllonge(v) {
    const pano = v.querySelector(":scope > .panorama");
    if (!pano || panoramaCentre !== pano || centrePose === null) return;
    const cible = centreDuFeu(pano);
    if (Math.abs(cible - centrePose) < 1 || Math.abs(pano.scrollLeft - centrePose) > 2) return;
    pano.scrollLeft = cible;
    centrePose = pano.scrollLeft;
  }

  // Panorama du téléphone : la forge reste entière dans la piste, soufflet compris, et au-dessus du bas de la place du feu.
  function garderForgeVisible(p) {
    const fg = p.querySelector("#forge");
    if (!fg || !fg.offsetWidth) return;
    const nom = fg.querySelector(".nom-feu");
    const rf = fg.getBoundingClientRect(), rn = nom && nom.offsetWidth ? nom.getBoundingClientRect() : null;
    const basNom = rn ? Math.max(fg.offsetHeight, Math.ceil(rn.bottom - rf.top) + 8) : fg.offsetHeight;
    const maxTop = p.clientHeight - basNom - 6;
    let top = parseFloat(fg.style.top) || 0, left = parseFloat(fg.style.left) || 0;
    if (top > maxTop) top = Math.max(0, maxTop);
    if (left < 40) left = 40;      // le soufflet dépasse à gauche du cadre de la forge
    fg.style.top = Math.round(top) + "px";
    fg.style.left = Math.round(left) + "px";
  }

  // Panorama du téléphone : la forge et le Forgeron se posent sous la tente de gauche, là où on les cherche en glissant vers la gauche.
  // S'il n'y a pas la place dessous (une tente plus basse, un agent), ils restent en bas à gauche, et le campement s'écarte d'eux.
  function poserForgeSousTente(v) {
    const p = v.querySelector("#place-feu"), fg = p?.querySelector("#forge");
    if (!fg) return;
    fg.style.removeProperty("transform"); fg.style.removeProperty("transform-origin");
    fg.classList.remove("forge-sous-tente");
    if (!fg.offsetWidth) return;
    const tente = p.querySelector("#tentes > .tente.cote-gauche:not(.vide)");
    if (!tente) return;
    const rp = p.getBoundingClientRect(), k = rp.width / (p.clientWidth || 1) || 1;
    const Q = (n) => { const r = n.getBoundingClientRect(); return { g: (r.left - rp.left) / k, d: (r.right - rp.left) / k, h: (r.top - rp.top) / k, b: (r.bottom - rp.top) / k }; };
    const T = Q(tente), F = Q(fg), nom = fg.querySelector(".nom-feu");
    const basNom = nom && nom.offsetWidth ? Math.max(F.b, Q(nom).b) : F.b;
    const hautDessin = F.h + (F.b - F.h) * 0.12;
    const dessous = T.b + 6, basDispo = p.clientHeight - 8;
    const echelle = Math.min(1, (basDispo - dessous) / (basNom - hautDessin));
    if (!(echelle >= 0.58)) return;
    const larg = (F.d - F.g) * echelle, cx = (T.g + T.d) / 2;
    const obstacles = [...p.querySelectorAll("#tentes > .tente, #tentes > .buche, #tentes > .autour, #cercle > .autour")].map((el) => {
      const b = Q(el), et = el.querySelector(":scope > .ecriteau, :scope > .nom-feu");
      if (et && et.offsetWidth) { const l = Q(et); b.g = Math.min(b.g, l.g); b.d = Math.max(b.d, l.d); b.h = Math.min(b.h, l.h); b.b = Math.max(b.b, l.b); }
      return b;
    });
    const basCible = dessous + (basNom - F.h) * echelle;
    const libre = (g) => !obstacles.some((b) => b.g < g + larg + 6 && b.d > g - 6 && b.h < basCible + 6 && b.b > dessous - 6);
    // Centrée sous la tente ; sinon décalée vers la gauche, tant qu'elle reste sous la tente (au moins la moitié de la tente couverte).
    let g = null;
    for (let essai = cx - larg / 2; essai >= T.g - larg / 2; essai -= 6) { if (libre(essai)) { g = essai; break; } }
    if (g === null) return;
    const cadreCentre = (F.g + F.d) / 2;
    fg.style.left = Math.round((parseFloat(fg.style.left) || 0) + (g - (cadreCentre - larg / 2))) + "px";
    fg.style.top = Math.round((parseFloat(fg.style.top) || 0) + (dessous - hautDessin)) + "px";
    if (echelle < 0.999) { fg.style.transformOrigin = "50% 12%"; fg.style.transform = "scale(" + echelle.toFixed(3) + ")"; }
    fg.classList.add("forge-sous-tente");
  }

  // Panorama du téléphone : la forge et le Forgeron restent dégagés, en bas à gauche. Si une tente ou un agent (étiquettes
  // comprises) entre dans leur zone, tout le campement (tentes, agents, feu) glisse vers la droite juste ce qu'il faut,
  // et la piste s'allonge d'autant : on fait glisser le paysage pour retrouver le feu au centre.
  const AIR_FORGE = 16;
  let decalageForge = 0;
  const decales = new Map();      // élément -> [décalage appliqué, left écrit]
  const mobiles = (p) => [...p.querySelectorAll("#tentes > *, #cercle > *, :scope > .feu-majordome")];
  function rendreDecalage(p) {
    for (const el of mobiles(p)) {
      const d = decales.get(el);
      if (!d) continue;
      // Toujours décalé : on revient à la position d'avant. Déjà revenu (agents replacés par la mise en place) : on n'y touche pas.
      if (el.style.left === d[1]) el.style.left = Math.round(parseFloat(d[2]) || 0) + "px";
    }
    decales.clear();
  }
  function appliquerDecalage(p, dx) {
    if (!dx) return;
    for (const el of mobiles(p)) {
      const avant = el.style.left;
      el.style.left = Math.round((parseFloat(el.style.left) || 0) + dx) + "px";
      decales.set(el, [dx, el.style.left, avant]);
    }
  }
  function degagerForge(v) {
    const piste = v.querySelector(".panorama-piste"), p = v.querySelector("#place-feu");
    if (!piste || !p) return;
    rendreDecalage(p);
    piste.style.width = PANORAMA + "px";
    decalageForge = 0;
    const fg = p.querySelector("#forge");
    if (fg && fg.offsetWidth) {
      // Tout en coordonnées de la place du feu, lues à l'écran (les conteneurs ne comptent pas).
      const rp = p.getBoundingClientRect(), k = rp.width / (p.clientWidth || 1) || 1;
      const Q = (n) => { const r = n.getBoundingClientRect(); return { g: (r.left - rp.left) / k, d: (r.right - rp.left) / k, h: (r.top - rp.top) / k, b: (r.bottom - rp.top) / k }; };
      const zone = Q(fg);
      zone.g -= 22;                                   // le soufflet dépasse à gauche
      const fp = fg.querySelector(".forge-perso"), nom = fg.querySelector(".nom-feu");
      if (fp && fp.offsetWidth) zone.d = Math.max(zone.d, Q(fp).d);
      if (nom && nom.offsetWidth) zone.b = Math.max(zone.b, Q(nom).b);
      let dx = 0;
      for (const el of p.querySelectorAll("#tentes > .tente, #tentes > .buche, #tentes > .autour, #cercle > .autour")) {
        const b = Q(el), et = el.querySelector(":scope > .ecriteau, :scope > .nom-feu");
        if (et && et.offsetWidth) { const l = Q(et); b.g = Math.min(b.g, l.g); b.d = Math.max(b.d, l.d); b.h = Math.min(b.h, l.h); b.b = Math.max(b.b, l.b); }
        if (b.h < zone.b + AIR_FORGE && b.b > zone.h - AIR_FORGE && b.d > zone.g - AIR_FORGE && b.g < zone.d + AIR_FORGE) dx = Math.max(dx, zone.d + AIR_FORGE - b.g);
      }
      dx = Math.ceil(dx);
      if (dx > 0) { appliquerDecalage(p, dx); piste.style.width = PANORAMA + dx + "px"; decalageForge = dx; }
    }
    // Le décor du fond : la piste s'allonge à gauche, le décor glisse d'autant vers la droite sans s'étirer, et la bande ajoutée
    // à gauche reprend le ciel et le sol du décor (les collines et les sapins débordent déjà à gauche).
    const dx = decalageForge;
    for (const svg of piste.querySelectorAll(":scope > .scene > svg")) {
      svg.removeAttribute("preserveAspectRatio");
      svg.setAttribute("width", String(PANORAMA + dx));
      const vb = (svg.getAttribute("viewBox") || "0 0 1040 626").split(/\s+/).map(Number);
      const h = vb[3] || 626;
      svg.setAttribute("viewBox", `${-dx} 0 ${PANORAMA + dx} ${h}`);
      svg.querySelectorAll(":scope > .prolongement-forge").forEach((n) => n.remove());
      if (!dx) continue;
      // La bande ajoutée à gauche reprend le décor de gauche, retourné en miroir : le raccord en x = 0 est continu.
      const g = document.createElementNS("http://www.w3.org/2000/svg", "g");
      g.setAttribute("class", "prolongement-forge");
      g.setAttribute("transform", "scale(-1 1)");
      for (const c of [...svg.children]) {
        if (c.tagName === "defs" || c.id === "decor-lune" || c.classList.contains("ciel-filantes") || c.classList.contains("prolongement-forge")) continue;
        const k = c.cloneNode(true);
        k.removeAttribute("id"); k.querySelectorAll("[id]").forEach((n) => n.removeAttribute("id"));
        g.appendChild(k);
      }
      svg.appendChild(g);
    }
  }

  // Panorama du téléphone : après le rangement, si un écriteau touche encore un avatar, on le passe sous son agent,
  // ou au-dessus si le dessous est pris.
  function degagerEcriteaux(v) {
    const piste = v.querySelector(".panorama-piste");
    if (!piste) return;
    const rp = piste.getBoundingClientRect(), z = rp.width / (piste.clientWidth || 1) || 1;
    const R = (n) => { const r = n.getBoundingClientRect(); return { g: (r.left - rp.left) / z, d: (r.right - rp.left) / z, h: (r.top - rp.top) / z, b: (r.bottom - rp.top) / z }; };
    const chev = (a, b) => Math.min(a.d, b.d) - Math.max(a.g, b.g) > 1 && Math.min(a.b, b.b) - Math.max(a.h, b.h) > 1;
    const agents = [...v.querySelectorAll("#place-feu .autour")];
    for (let passe = 0; passe < 3; passe++) {
      let souci = false;
      for (const a of agents) {
        const n = a.querySelector(".nom-feu");
        if (!n || !n.offsetWidth) continue;
        const autres = agents.filter((o) => o !== a).map(R);
        const gene = (box) => autres.some((o) => chev(box, o)) || agents.some((o) => o !== a && chev(box, R(o.querySelector(".nom-feu"))));
        if (!gene(R(n))) continue;
        souci = true;
        const avant = n.className, style = n.getAttribute("style");
        let ok = false;
        for (const pose of ["bas", "haut"]) {
          n.className = "nom-feu" + (pose === "haut" ? " ecriteau-haut" : "");
          n.style.removeProperty("--dx"); n.style.removeProperty("--dy");
          if (!gene(R(n))) { ok = true; n.dataset.pose = pose; break; }
        }
        if (!ok) { n.className = avant; if (style === null) n.removeAttribute("style"); else n.setAttribute("style", style); }
      }
      if (!souci) break;
    }
  }

  function placer() {
    const v = $("#veillee");
    if (v && pose) preparerPanorama(v);
    const p = $("#place-feu"), s = $("#scene");
    if (!v || !pose) { fermerDossier(); return pose?.obs.disconnect(); }
    if (prise?.actif || chutes) { placerEnAttente = true; return; }
    if (!v.clientWidth) return;      // caché (téléphone) : rien à dessiner ; l'observateur rappelle quand il revient
    const panorama = v.classList.contains("panorama-actif"), piste = panorama ? v.querySelector(".panorama-piste") : null;
    const w = panorama && piste ? Math.min(PANORAMA, piste.clientWidth) : v.clientWidth, agents = autourDuFeu(), large = w >= 700, haut = large ? 294 : 262;      // panorama allongé pour dégager la forge : la mise en place garde la largeur de base
    const cotes = [PLACES[large && !panorama ? "large" : "etroit"][Math.ceil(agents.length / 2)], PLACES[large && !panorama ? "large" : "etroit"][agents.length >> 1]];
    const rayon = Math.max(150, ...cotes.flat().map(([x, , t]) => x + 23 * t)), MARGE = panorama ? 14 : 34;      // le cercle, puis de l'air avant les tentes
    const cotesLibres = w >= 860 ? (w / 2 - MARGE - 165) / rayon : 9;                            // on garde 165 px de chaque côté pour les tentes
    // L'échelle par pas de 5 % : une ligne de plus dans la saisie déplace la scène sans redessiner les avatars. Sur téléphone, on dézoome pour voir les côtés (tentes, forge).
    const eMax = panorama ? 0.6 : 1.25;
    const e = Math.round(20 * Math.max(0.5, Math.min(eMax, w / (large ? 860 : 600), p.clientHeight / haut, cotesLibres))) / 20;
    dernierE = e;
    const sol = Math.round(p.offsetTop + Math.max(0, p.clientHeight - (haut - 12) * e) / 2 + 72 * e), h = large ? v.clientHeight : Math.round(sol + 275 * e);
    const cleScene = [w, h, sol, e, phaseLuneActive()].join(), dy = sol - p.offsetTop, bouge = cleScene !== pose.scene;
    if (bouge) { pose.scene = cleScene; s.innerHTML = dessinerScene(w, h, sol, e, p.offsetTop); }
    const loin = $("#alentours");      // vu de loin : ce qu'il y a autour
    if (loin && (bouge || !loin.firstChild)) loin.innerHTML = dessinerAlentours(w, h, sol, e);

    // Les tentes, de part et d'autre du cercle (PC). S'il y en a plus que la place, celles qui tiennent restent autour du feu
    // et seules les suivantes passent dans la bande sous le feu ; sur un écran étroit, toutes y vont.
    const bord = rayon * e + MARGE, libre = w / 2 - bord;
    const tous = projets(agents.concat("forgeron")), capacite = panorama ? 6 : parCote(w, $("#vue").clientHeight) * 2;      // panorama du téléphone : 6 tentes autour du feu, le surplus dès la 7e
    const autour = capacite ? tous.slice(0, capacite) : [], n = Math.ceil(autour.length / 2);
    const cote = emplacements(libre, e, n, panorama), bande = capacite ? tous.slice(capacite) : [...tous].sort((a, b) => b.allumee - a.allumee || b.neuf - a.neuf);
    const cleTentes = JSON.stringify([cleScene, agents.length > 1, capacite, autour, bande, !!E.agents.forgeron]);
    if (cleTentes !== pose.tentes) {
      pose.tentes = cleTentes;
      rendreBande(bande, tous);
      let html = "";
      const poser = (i, donnee, dedans, plus) => {
        const droite = i % 2, [k, pied, l0] = cote[Math.min(i >> 1, cote.length - 1)], l = Math.round(l0), x = Math.round(w / 2 + (droite ? 1 : -1) * (bord + libre * k));
        const bas = Math.min(Math.round(dy + pied), v.clientHeight - p.offsetTop - Math.round(l * 0.2) - 64), z = Math.round(pied / e) + 30, t = Math.round(l * 0.2);
        const dehors = donnee.dehors || [];
        const att = donnee.fil ? ` data-tente-fil="${esc(donnee.fil)}"` : "";
        html += `${donnee.allumee ? `<span class="lueur-tente"${att} style="left:${x - l * 0.75}px;top:${bas - l * 0.4}px;width:${l * 1.5}px;height:${l * 0.7}px"></span>` : ""}
          <a class="tente${etatTente(donnee)}${plus}${droite ? " cote-droit" : " cote-gauche"}" ${dedans} style="left:${x - l / 2}px;top:${bas - Math.round(l * 0.62)}px;width:${l}px;z-index:${z};--sous:${dehors.length ? Math.round(t * 1.15) : 2}px">${tente(l, donnee.allumee, droite)}${panneau(donnee)}</a>`
          + dehors.map((id, q) => place(id, Math.round(x + (q - (dehors.length - 1) / 2) * t * 1.14 - t / 2), Math.round(bas - t * (q % 2 ? 0.1 : 0.32)), t, z + 2 + (q % 2), " mini").replace("<a ", `<a${att} `)).join("");
      };
      if (capacite) {
        autour.forEach((t, i) => poser(i, t, `href="#/projet/${encodeURIComponent(t.fil)}" data-fil="${esc(t.fil)}"`, ""));
        // Moins de deux projets : la tente libre, en face, invite à en former un.
        if (tous.length < 2 && agents.length > 1) poser(1, { nom: t("camp.creer_groupe", "Créer un groupe"), n: 0 }, 'href="#/nouveau-salon"', " vide");
        if (tous.length < 3) html += [[-1, 196], [1, 186]].filter(([c]) => c > 0 || !E.agents.forgeron).map(([c, y]) => { const l = Math.round(100 * e); return `<span class="buche" style="left:${Math.round(w / 2 + c * (bord + libre * 0.3) - l / 2)}px;top:${Math.round(dy + y * e)}px;transform:rotate(${c * 5}deg)">${BUCHE(l)}</span>`; }).join("");
      }
      $("#tentes").innerHTML = html;
    }

    const ronde = agents.map((id, i) => {
      // Les agents autour du feu sont 22 % plus petits (46 × 0,78) ; leur boîte reste centrée sur la même place.
      // Le Forgeron (forge.js), le feu de Flamou et les agents devant les tentes gardent leur taille.
      const c = cotes[i % 2], [x, y, t] = c[c.length - 1 - (i >> 1)], taille = Math.round(46 * 0.78 * t * e);
      return { id, taille, y, gauche: Math.round(w / 2 + (i % 2 ? x : -x) * e - taille / 2), haut: Math.round(dy + y * e - taille / 2) };
    });
    const cleCercle = ronde.map((x) => x.id + x.taille).join(), memes = [...$("#cercle").children];
    if (cleCercle === pose.cercle) ronde.forEach((x, i) => { memes[i].style.left = x.gauche + "px"; memes[i].style.top = x.haut + "px"; });
    else {
      for (const [id, m] of [...marches]) if (m.el.closest("#cercle")) finirMarche(id);
      pose.cercle = cleCercle;
      $("#cercle").innerHTML = ronde.map((x) => place(x.id, x.gauche, x.haut, x.taille, Math.round(x.y) + 40)).join("");
    }

    const f = $("#feu");
    // Le feu est Flamou : il montre son vrai état (celui de d.agents.majordome, « écrit » quand son texte arrive).
    const sien = E.agents.majordome ? etatDe("majordome") : "repos";
    for (const c of [...f.classList]) if (c.startsWith("fl-")) f.classList.remove(c);
    if (sien !== "repos") f.classList.add("fl-" + sien);
    f.classList.toggle("serre", !large);      // téléphone : le cercle de galets s'ouvre sur les côtés, pour les noms voisins
    poserTaille(f);
    if (bouge) f.parentElement.style.cssText = `left:${Math.round(w / 2 - 52 * e)}px;top:${Math.round(dy - 64 * e)}px;width:${Math.round(104 * e)}px;height:${Math.round(141 * e)}px`;
    if (!f.closest(".portail.loin")) o.flamme.then((m) => f.isConnected && m?.animer(f, AUTOUR));      // vu de la tente : la flamme est dans la lanterne
    FORGE.placer($("#forge"), { w, dy, e, large: panorama ? false : large, z: 150 });
    pose.geom = { v, s, w, h, sol, e };
    appliquerPositions(p);
    if (panorama) garderForgeVisible(p);
    if (panorama) { degagerForge(v); poserForgeSousTente(v); degagerForge(v); }
    else { const f0 = v.querySelector("#forge"); if (f0) { f0.style.removeProperty("transform"); f0.style.removeProperty("transform-origin"); f0.classList.remove("forge-sous-tente"); }
      if (decales.size) { const p0 = v.querySelector("#place-feu"); if (p0) rendreDecalage(p0); decalageForge = 0; } }
    const lien = $("#lien-agents"), total = Object.keys(E.agents).length;
    if (lien) { const lbl = lien.querySelector(".lf-lbl") || lien; lbl.textContent = total > TOUS ? t("app.camp.les_n_agents", "Les {n} agents", { n: total }) : t("app.camp.tous_agents", "Tous les agents"); }
    nommer();
    // Le décor vivant au sol (decor.js), une fois chacun à sa place : redessiné quand la scène, les tentes ou le cercle changent.
    const fg = $("#forge"), cleForge = fg ? [fg.offsetLeft, fg.offsetTop, fg.offsetWidth, fg.offsetHeight].join(",") : "";      // la forge bouge : le chemin vers elle se redessine
    // Les écriteaux ont pris leur place finale dans nommer() : si l'un d'eux bouge, le décor se redessine pour l'éviter.
    const cleNoms = [...v.querySelectorAll("#place-feu .nom-feu")].map((n) => [n.dataset.pose || "", n.style.getPropertyValue("--dx"), n.style.getPropertyValue("--dy"), n.offsetWidth].join(",")).join(";");
    const cleDecor = [pose.tentes, pose.cercle, cleForge, cleNoms].join("|");
    if (cleDecor !== pose.decor) {
      const d = decorSol(v, w, h, sol, e);
      if (d !== null) { pose.decor = cleDecor; s.querySelector(".decor-sol")?.remove(); s.querySelector(".lueur")?.insertAdjacentHTML("beforebegin", d); }
    }
    if (pretsAMarcher.size) for (const id of [...pretsAMarcher.keys()]) lancerMarche(id);
    if (panorama) { degagerEcriteaux(v); centrerPanorama(v); recentrerSiAllonge(v); calerLune(v); }
  }

  // Les noms sont des micro-écriteaux (bois sombre, petit piquet : app.css). Chacun reste attaché à son agent, et aucun ne
  // recouvre un autre écriteau, un avatar voisin, le feu, une tente, la forge ni le bas de l'écran : quand sa place par défaut
  // (dessous, centré) gêne, il essaie d'autres places propres autour de SON agent, puis une petite séparation bornée écarte les paires.
  const POSES = ["ecriteau-haut", "pose-gauche", "pose-droite"];
  function nommer() {
    const v = $("#veillee");
    if (!v) return;
    const tous = [...v.querySelectorAll("#place-feu .autour")].filter((el) => el.querySelector(".nom-feu"));
    for (const el of tous) {
      const id = el.dataset.agent, n = el.querySelector(".nom-feu"), h = nom(id);
      if (n.dataset.vu !== h) { n.dataset.vu = h; n.innerHTML = h; }
      const c = classes(id);
      el.classList.toggle("attend", c.includes("attend")); el.classList.toggle("occupe", c.includes("occupe"));
      n.classList.remove(...POSES); n.style.removeProperty("--dx"); n.style.removeProperty("--dy");
    }
    if (!v.clientWidth || v.closest(".portail")) return;      // vu de loin depuis une tente, le campement est réduit : rien à mesurer
    for (const el of tous) el.classList.remove("discret");      // plus aucun nom ne s'efface : il se décale plutôt
    ranger(v, tous);
  }

  function ranger(v, tous) {
    if (!tous.length) return;
    // Panorama du téléphone : on mesure dans la piste large, pas dans la fenêtre, pour que les écriteaux suivent leur agent
    // même quand il est hors de l'écran.
    const piste = v.classList.contains("panorama-actif") ? v.querySelector(".panorama-piste") : null;
    const ref = piste || v;
    const rv = ref.getBoundingClientRect(), z = rv.width / ref.clientWidth || 1;
    const R = (n) => { const r = n.getBoundingClientRect(); return { g: (r.left - rv.left) / z, d: (r.right - rv.left) / z, h: (r.top - rv.top) / z, b: (r.bottom - rv.top) / z }; };
    const W = ref.clientWidth;
    const aire = (a, b, m = 2) => Math.max(0, Math.min(a.d, b.d + m) - Math.max(a.g, b.g - m)) * Math.max(0, Math.min(a.b, b.b + m) - Math.max(a.h, b.h - m));
    // Les obstacles : corps des agents (sans leur nom), le feu, les tentes et leurs écriteaux, la forge, le titre et le bas de l'écran.
    const fixes = [...tous.map((el) => ({ ...R(el), el, corps: true })),
      ...[...v.querySelectorAll(".feu-majordome, #tentes .tente svg, #tentes .ecriteau, #tentes .buche, #bande-tentes .tente, #forge, .bienvenue, .bas-feu, .bande-tentes")]
        .filter((n) => n.getClientRects().length && n.offsetWidth).map((n) => ({ ...R(n), feu: n.classList.contains("feu-majordome"), forge: n.id === "forge" }))];
    const bienvenue = v.querySelector(".bienvenue"), haut = bienvenue ? R(bienvenue).b + 2 : 2;
    // Le bas de l'écran : la veillée elle-même. Le panneau du bas et la bande de tentes ne barrent que leur propre largeur (ce sont des obstacles) :
    // la forge descendue dans l'herbe en bas à gauche garde ainsi son écriteau sous le Forgeron, à côté du panneau.
    const bas = v.clientHeight - 2;
    const dessous = 9, dessus = 7, cote = 5;                   // mêmes écarts que dans app.css
    const items = tous.map((el) => {
      const n = el.querySelector(".nom-feu"), a = R(el), s = R(n);
      return { el, n, a, mini: el.classList.contains("mini"), w: s.d - s.g, h: s.b - s.h, cx: (a.g + a.d) / 2, cy: (a.h + a.b) / 2 };
    });
    // La place par défaut d'abord (dessous, centré), puis dessous décalé, au-dessus, sur les côtés, puis posé devant les pieds.
    const candidats = (it) => {
      const l = [], { a, w, h } = it, ecarts = [0, 10, -10, 20, -20, 32, -32, 46, -46];
      const boite = (pose, g, t, rang) => ({ pose, rang, g, d: g + w, h: t, b: t + h });
      ecarts.forEach((dx, i) => l.push(boite("bas", it.cx + dx - w / 2, a.b + dessous, i * 0.3)));
      ecarts.slice(0, 7).forEach((dx, i) => l.push(boite("haut", it.cx + dx - w / 2, a.h - dessus - h, 1.2 + i * 0.3)));
      // Les pancartes lisibles sont plus larges : on essaie aussi plus bas et plus haut, et sur les côtés plus loin.
      [16, 30].forEach((bas2, j) => ecarts.slice(0, 5).forEach((dx, i) => l.push(boite("bas", it.cx + dx - w / 2, a.b + dessous + bas2, 2.2 + j + i * 0.3))));
      [-60, 60, -80, 80].forEach((dx, i) => { l.push(boite("bas", it.cx + dx - w / 2, a.b + dessous, 2.6 + i * 0.2)); l.push(boite("haut", it.cx + dx - w / 2, a.h - dessus - h, 2.8 + i * 0.2)); });
      for (const pose of ["gauche", "droite"]) [0.5, 0.25, 0.75, 0.95, 0.05, 1.15].forEach((k, i) => {
        l.push(boite(pose, pose === "gauche" ? a.g - cote - w : a.d + cote, a.h + (a.b - a.h) * k - h / 2, 3.4 + i * 0.3));
      });
      if (!it.mini) [0, 12, -12].forEach((dx, i) => l.push(boite("devant", it.cx + dx - w / 2, a.b - h + 8, 5 + i * 0.3)));
      return l;
    };
    const poses = [];
    const gene = (it, c) => {
      let s = c.rang;
      for (const o of fixes) {
        if (o.el === it.el) continue;
        if (o.forge && it.el.closest("#forge")) continue;      // le Forgeron est dans sa forge : elle ne gêne pas son propre écriteau
        if (c.pose === "devant" && o.corps && o.b > it.a.b + 2) continue;      // posé devant ses pieds : ceux qui sont devant lui ne comptent pas
        s += aire(c, o, o.feu ? 0 : 2) * (o.feu ? 3 : 1);
      }
      for (const p of poses) s += aire(c, p.boite, 3) * 2;
      s += (Math.max(0, 2 - c.g) + Math.max(0, c.d - (W - 2)) + Math.max(0, haut - c.h) + Math.max(0, c.b - bas)) * Math.max(c.d - c.g, 10) * 2;
      return s;
    };
    // Du fond vers l'avant : les écriteaux du fond ont moins de place, ils choisissent d'abord.
    for (const it of [...items].sort((x, y) => x.a.b - y.a.b)) {
      let best = null;
      for (const c of candidats(it)) { const s = gene(it, c); if (!best || s < best.s - 1e-6) best = { c, s }; }
      it.c = best.c; it.boite = { g: best.c.g, d: best.c.d, h: best.c.h, b: best.c.b }; poses.push(it);
    }
    // Séparation bornée : deux écriteaux qui se touchent encore s'écartent, sans jamais quitter leur agent ni sortir de la scène.
    const borne = (it) => {
      const b = it.boite, { a } = it, cotePose = it.c.pose === "gauche" || it.c.pose === "droite";
      let g = b.g, t = b.h;
      if (cotePose) {
        t = Math.max(a.h - 12 - it.h, Math.min(a.b + 12, t));
        g = it.c.pose === "gauche" ? Math.max(it.c.g - 14, Math.min(it.c.g, g)) : Math.max(it.c.g, Math.min(it.c.g + 14, g));
      } else {
        const m = Math.max(16, it.w * 0.55);
        g = Math.max(it.cx - m - it.w / 2, Math.min(it.cx + m - it.w / 2, g));
        if (it.c.pose === "haut") t = Math.max(it.c.h - 12, Math.min(it.c.h, t));
        else if (it.c.pose === "devant") t = Math.max(it.c.h - 4, Math.min(it.c.h + 6, t));
        else t = Math.max(it.c.h, Math.min(it.c.h + 14, t));
      }
      g = Math.max(2, Math.min(W - 2 - it.w, g));
      t = Math.max(haut, Math.min(bas - it.h, t));
      b.g = g; b.d = g + it.w; b.h = t; b.b = t + it.h;
    };
    for (let passe = 0; passe < 8; passe++) {
      let bouge = false;
      for (let i = 0; i < poses.length; i++) for (let j = i + 1; j < poses.length; j++) {
        const A = poses[i].boite, B = poses[j].boite;
        const ox = Math.min(A.d, B.d) - Math.max(A.g, B.g) + 3, oy = Math.min(A.b, B.b) - Math.max(A.h, B.h) + 3;
        if (ox <= 0 || oy <= 0) continue;
        bouge = true;
        if (ox < oy) { const s = ((A.g + A.d) <= (B.g + B.d) ? -1 : 1) * ox / 2; A.g += s; A.d += s; B.g -= s; B.d -= s; }
        else { const s = ((A.h + A.b) <= (B.h + B.b) ? -1 : 1) * oy / 2; A.h += s; A.b += s; B.h -= s; B.b -= s; }
      }
      for (const it of poses) borne(it);
      if (!bouge) break;
    }
    // On applique : décalage depuis la place de la pose choisie.
    for (const it of poses) {
      const { c, boite: b, n } = it;
      let dx, dy;
      if (c.pose === "gauche") { n.classList.add("pose-gauche"); dx = b.d - (it.a.g - cote); dy = (b.h + b.b) / 2 - it.cy; }
      else if (c.pose === "droite") { n.classList.add("pose-droite"); dx = b.g - (it.a.d + cote); dy = (b.h + b.b) / 2 - it.cy; }
      else if (c.pose === "haut") { n.classList.add("ecriteau-haut"); dx = (b.g + b.d) / 2 - it.cx; dy = b.b - (it.a.h - dessus); }
      else { dx = (b.g + b.d) / 2 - it.cx; dy = b.h - (it.a.b + dessous); }
      dx = Math.round(dx); dy = Math.round(dy);
      if (dx) n.style.setProperty("--dx", dx + "px");
      if (dy) n.style.setProperty("--dy", dy + "px");
      n.dataset.pose = c.pose;
    }
  }

  // --- Déplacement libre des éléments du campement (avatars, tentes autour du feu, forge) et effet Mii ----------
  // Positions mémorisées en coordonnées normalisées (rx, ry dans [0, 1]) par rapport à #place-feu, conservées au rechargement.
  // Sans position personnalisée, chaque élément reste exactement à sa place par défaut.
  const CLE_POSITIONS = "flamou.positions-campement.v1";
  const SEUIL_GLISSER = 8;
  const ANGLE_MII_MAX = 24;
  const borner = (v, min, max) => Math.max(min, Math.min(max, v));
  const videPositions = () => ({ avatars: {}, tentes: {}, forge: null });
  const aDesPositions = (pos) => Object.keys(pos.avatars).length > 0 || Object.keys(pos.tentes).length > 0 || !!pos.forge;

  function lirePositions() {
    const res = videPositions();
    try {
      const brut = localStorage.getItem(CLE_POSITIONS);
      if (!brut) return res;
      const d = JSON.parse(brut);
      const ok = (p) => p && Number.isFinite(p.rx) && Number.isFinite(p.ry);
      if (d?.avatars && typeof d.avatars === "object") {
        for (const [k, v] of Object.entries(d.avatars)) if (ok(v)) res.avatars[k] = { rx: borner(v.rx, 0, 1), ry: borner(v.ry, 0, 1) };
      }
      if (d?.tentes && typeof d.tentes === "object") {
        for (const [k, v] of Object.entries(d.tentes)) if (ok(v)) res.tentes[k] = { rx: borner(v.rx, 0, 1), ry: borner(v.ry, 0, 1) };
      }
      if (ok(d?.forge)) res.forge = { rx: borner(d.forge.rx, 0, 1), ry: borner(d.forge.ry, 0, 1) };
    } catch {}
    return res;
  }

  function sauverPositions(pos) {
    try {
      if (aDesPositions(pos)) localStorage.setItem(CLE_POSITIONS, JSON.stringify(pos));
      else localStorage.removeItem(CLE_POSITIONS);
    } catch {}
  }

  let positions = lirePositions();
  let prise = null;
  let placerEnAttente = false;
  let ignorerClicDeplacement = 0;
  let decorRaf = 0;

  function limites(type, p, elW, elH) {
    const pw = p.clientWidth || 1, ph = p.clientHeight || 1;
    const margeX = 12, margeHaut = 8, margeBas = type === "forge" ? 10 : 34;
    return {
      minX: margeX, maxX: Math.max(margeX, pw - elW - margeX),
      minY: margeHaut, maxY: Math.max(margeHaut, ph - elH - margeBas),
      pw, ph,
    };
  }

  let chutes = 0;      // avatars en train de retomber du ciel : on ne redessine pas le campement avant l'atterrissage

  // La ligne de sol (l'horizon, entre les sapins et la clairière), dans les coordonnées de #place-feu.
  function ligneSol(p) {
    const sol = pose?.geom?.sol;
    return Number.isFinite(sol) ? sol - p.offsetTop : 0;
  }

  // Le pied d'un élément : le bas de sa boîte ; pour la forge, le sol de son dessin (y = 186 sur 245, haut à -50).
  const piedDe = (type, elH) => (type === "forge" ? elH * (236 / 245) : elH);

  // Le haut minimal pour que le pied touche l'herbe, juste sous la ligne de sol. Jamais sous la limite basse de l'écran.
  function topAuSol(type, p, elH) {
    const b = limites(type, p, 0, elH), sol = ligneSol(p);
    if (!(sol > 0)) return b.minY;
    return Math.min(b.maxY, Math.max(b.minY, Math.round(sol + 4 - piedDe(type, elH))));
  }

  // Une position posée : si le pied serait dans le ciel, on le ramène sur l'herbe.
  const surLeSol = (type, p, elH, top) => Math.max(top, topAuSol(type, p, elH));

  // --- perspective : plus loin (vers l'horizon, en haut), plus petit ; plus près (en bas), plus grand ---
  // Courbe calée sur les places par défaut du cercle (facteur t de PLACES selon y) : environ +0,47 % de taille par unité de y.
  const PENTE_PERSPECTIVE = 0.0047;
  const perspective = (y) => Math.max(0.8, 1.29 + PENTE_PERSPECTIVE * y);
  function memoriserDefautAvatar(el) {
    if (el.dataset.defautY === undefined) {
      el.dataset.defautY = String(parseFloat(el.style.top) || 0);
      el.dataset.defautH = String(el.offsetHeight || parseFloat(el.style.width) || 46);
    }
    return { y: parseFloat(el.dataset.defautY) || 0, h: parseFloat(el.dataset.defautH) || 46 };
  }
  // Facteur de taille d'un élément déplacé, relatif à sa taille par défaut (1 à sa place d'origine).
  function facteurPerspective(type, p, el) {
    const e = pose?.geom?.e || 1, sol = ligneSol(p);
    let pied, piedDefaut;
    if (type === "avatar") {
      const d = memoriserDefautAvatar(el), h = el.offsetHeight || d.h;
      pied = (parseFloat(el.style.top) || 0) + h;
      piedDefaut = d.y + d.h;
    } else {
      const d = memoriserDefaut(el), h = el.offsetHeight || Math.round((parseFloat(el.style.width) || 140) * 0.72);
      pied = (parseFloat(el.style.top) || 0) + h;
      piedDefaut = d.y + h;
    }
    const k = perspective((pied - sol) / e) / perspective((piedDefaut - sol) / e);
    return +borner(k, 0.6, 1.4).toFixed(3);
  }
  function appliquerPerspective(type, p, el) {
    const k = facteurPerspective(type, p, el);
    if (Math.abs(k - 1) < 0.005) el.style.removeProperty("scale");
    else el.style.setProperty("scale", String(k));
    el.classList.add("perspective-camp");
  }

  // --- profondeur : ce qui a les pieds plus bas passe devant ---
  const piedEcran = (type, el) => {
    const h = el.offsetHeight || parseFloat(el.style.height) || 46;
    return (parseFloat(el.style.top) || el.offsetTop || 0) + piedDe(type, h);
  };
  function trierProfondeur(p) {
    if (!p || !aDesPositions(positions)) return;      // rien de déplacé : la profondeur par défaut reste telle quelle
    const elements = [
      ...[...p.querySelectorAll("#cercle > .autour[data-agent]")].map((el) => ({ el, type: "avatar" })),
      ...[...p.querySelectorAll("#tentes > .tente")].map((el) => ({ el, type: "tente" })),
    ];
    const fg = p.querySelector("#forge");
    if (fg && fg.offsetWidth > 0) elements.push({ el: fg, type: "forge" });
    for (const { el, type } of elements) el.style.zIndex = String(Math.round(20 + piedEcran(type, el)));
    for (const el of p.querySelectorAll("#tentes > .tente[data-fil]")) {
      const z = parseInt(el.style.zIndex, 10) || 30;
      for (const c of compagnonTente(el.dataset.fil || "")) if (c.classList.contains("autour")) c.style.zIndex = String(z + 1);
    }
  }

  // --- un avatar lâché sur une tente ou la forge, pieds au-dessus de leur base : il retombe devant, à leur base ---
  function baseDevant(p, el, left, top, w, h) {
    let cible = surLeSol("avatar", p, h, top);      // jamais dans le ciel : au moins juste sous l'horizon
    const pieds = top + h, cx = left + w / 2;
    const obstacles = [...p.querySelectorAll("#tentes > .tente")];
    const fg = p.querySelector("#forge");
    if (fg && fg.offsetWidth > 0) obstacles.push(fg);
    const rp = p.getBoundingClientRect(), k = rp.width / (p.clientWidth || 1);
    for (const o of obstacles) {
      const type = o.id === "forge" ? "forge" : "tente";
      const r = o.getBoundingClientRect();
      const ol = (r.left - rp.left) / k, orr = (r.right - rp.left) / k, ot = (r.top - rp.top) / k;
      const oh = r.height / k;
      const base = (parseFloat(o.style.top) || 0) + piedDe(type, o.offsetHeight || oh) + (type === "tente" ? Math.round(oh * 0.04) : 0);
      const dessus = cx > ol - w * 0.1 && cx < orr + w * 0.1 && pieds > ot && top < base;
      if (dessus && pieds < base + 3) cible = Math.max(cible, Math.round(base + 6 - h));
    }
    const b = limites("avatar", p, w, h);
    return Math.min(b.maxY, cible);
  }

  function versPixels(type, p, elW, elH, pos) {
    const b = limites(type, p, elW, elH);
    return {
      left: Math.round(borner(pos.rx * b.pw - elW / 2, b.minX, b.maxX)),
      top: Math.round(borner(pos.ry * b.ph - elH / 2, b.minY, b.maxY)),
    };
  }

  function versRatios(p, left, top, elW, elH) {
    const pw = Math.max(1, p.clientWidth), ph = Math.max(1, p.clientHeight);
    return {
      rx: +borner((left + elW / 2) / pw, 0, 1).toFixed(4),
      ry: +borner((top + elH / 2) / ph, 0, 1).toFixed(4),
    };
  }

  function compagnonTente(fil) {
    return [...document.querySelectorAll("#tentes [data-tente-fil]")].filter((n) => n.dataset.tenteFil === fil);
  }

  function memoriserDefaut(el) {
    if (el.dataset.defautX === undefined) el.dataset.defautX = String(parseFloat(el.style.left) || 0);
    if (el.dataset.defautY === undefined) el.dataset.defautY = String(parseFloat(el.style.top) || 0);
    return { x: parseFloat(el.dataset.defautX) || 0, y: parseFloat(el.dataset.defautY) || 0 };
  }

  function deplacerTenteAvecSuite(el, left, top) {
    const def = memoriserDefaut(el), dx = left - def.x, dy = top - def.y;
    el.style.left = left + "px";
    el.style.top = top + "px";
    for (const c of compagnonTente(el.dataset.fil || "")) {
      const cd = memoriserDefaut(c);
      c.style.left = Math.round(cd.x + dx) + "px";
      c.style.top = Math.round(cd.y + dy) + "px";
    }
  }

  function appliquerPositions(p) {
    if (!p) return;
    const ph = Math.max(1, p.clientHeight);
    for (const el of p.querySelectorAll("#cercle > .autour[data-agent]")) {
      memoriserDefautAvatar(el);
      const saved = positions.avatars[el.dataset.agent];
      if (!saved) { el.style.removeProperty("scale"); continue; }
      const w = el.offsetWidth || parseFloat(el.style.width) || 46, h = el.offsetHeight || w;
      const { left, top: brut } = versPixels("avatar", p, w, h, saved), top = surLeSol("avatar", p, h, brut);
      el.style.left = left + "px";
      el.style.top = top + "px";
      el.style.zIndex = String(Math.round(40 + (top / ph) * 120));
      appliquerPerspective("avatar", p, el);
    }
    for (const el of p.querySelectorAll("#tentes > .tente[data-fil]")) {
      memoriserDefaut(el);
      for (const c of compagnonTente(el.dataset.fil || "")) memoriserDefaut(c);
      const saved = positions.tentes[el.dataset.fil];
      if (!saved) continue;
      const w = el.offsetWidth || parseFloat(el.style.width) || 140, h = el.offsetHeight || Math.round(w * 0.72);
      const { left, top: brut } = versPixels("tente", p, w, h, saved), top = surLeSol("tente", p, h, brut);
      deplacerTenteAvecSuite(el, left, top);
      el.style.zIndex = String(Math.round(30 + (top / ph) * 120));
      appliquerPerspective("tente", p, el);
    }
    const fg = p.querySelector("#forge");
    if (fg && fg.offsetWidth > 0 && positions.forge) {
      const w = fg.offsetWidth || parseFloat(fg.style.width) || 200, h = fg.offsetHeight || parseFloat(fg.style.height) || 140;
      const { left, top: brut } = versPixels("forge", p, w, h, positions.forge), top = surLeSol("forge", p, h, brut);
      fg.style.left = left + "px";
      fg.style.top = top + "px";
    }
    trierProfondeur(p);
    majBoutonReinit();
  }

  function rafraichirDecor(force = false) {
    const g = pose?.geom;
    if (!g?.v?.isConnected) return;
    const lancer = () => {
      decorRaf = 0;
      const { v, s, w, h, sol, e } = g;
      if (typeof decorSol === "function") {
        const d = decorSol(v, w, h, sol, e);
        if (d !== null) {
          pose.decor = "";
          s.querySelector(".decor-sol")?.remove();
          s.querySelector(".lueur")?.insertAdjacentHTML("beforebegin", d);
        }
      }
      v.dispatchEvent(new CustomEvent("flamou:decor-a-jour", { detail: { w, h, sol, e } }));
    };
    if (force) {
      if (decorRaf) { cancelAnimationFrame(decorRaf); decorRaf = 0; }
      lancer();
    } else if (!decorRaf) {
      decorRaf = requestAnimationFrame(lancer);
    }
  }

  function majBoutonReinit() {
    const barre = $("#veillee .liens-feu");
    if (!barre) return;
    let btn = barre.querySelector("#reinit-campement");
    if (!btn) {
      btn = document.createElement("button");
      btn.type = "button";
      btn.id = "reinit-campement";
      btn.className = "lien-reinit-camp";
      btn.textContent = t("camp.reinitialiser", "Réinitialiser le campement");
      btn.addEventListener("click", reinitialiserPositions);
      barre.appendChild(btn);
    }
    btn.hidden = !aDesPositions(positions);
  }

  function reinitialiserPositions() {
    positions = videPositions();
    sauverPositions(positions);
    if (pose) { pose.tentes = ""; pose.cercle = ""; pose.decor = ""; }
    placer();
    rafraichirDecor(true);
    majBoutonReinit();
  }

  function cibleDeplacable(target) {
    if (!target || target.closest("[inert], .portail.loin")) return null;
    const avatar = target.closest("#cercle > .autour[data-agent]");
    if (avatar) return { type: "avatar", id: avatar.dataset.agent, el: avatar };
    const tenteEl = target.closest("#tentes > .tente[data-fil]");
    if (tenteEl) return { type: "tente", id: tenteEl.dataset.fil, el: tenteEl };
    const forgeEl = target.closest("#forge");
    if (forgeEl && forgeEl.offsetWidth > 0) return { type: "forge", id: "forge", el: forgeEl };
    return null;
  }

  function brancherDeplacement(p) {
    if (!p || p.dataset.deplacementPret) return;
    p.dataset.deplacementPret = "1";

    p.addEventListener("dragstart", (ev) => {
      if (cibleDeplacable(ev.target)) ev.preventDefault();
    });

    p.addEventListener("click", (ev) => {
      if (ignorerClicDeplacement && Date.now() < ignorerClicDeplacement) {
        ev.preventDefault();
        ev.stopPropagation();
        ignorerClicDeplacement = 0;
      }
    }, true);

    p.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0 && ev.pointerType === "mouse") return;
      const cible = cibleDeplacable(ev.target);
      if (!cible) return;
      const { type, id, el } = cible;
      if (type === "tente") {
        memoriserDefaut(el);
        for (const c of compagnonTente(id)) memoriserDefaut(c);
      }
      // Téléphone : le doigt qui glisse sur un avatar, une tente ou la forge fait défiler le panorama. On n'attrape
      // l'élément qu'après un appui long, sans bouger.
      if (ev.pointerType !== "mouse" && surTelephone()) {
        prise = null;
        const attente = { el, x: ev.clientX, y: ev.clientY, id: ev.pointerId };
        const annuler = () => { clearTimeout(attente.minuteur); p.removeEventListener("pointermove", bouger); p.removeEventListener("pointerup", annuler); p.removeEventListener("pointercancel", annuler); };
        const bouger = (m) => { if (m.pointerId === attente.id && Math.hypot(m.clientX - attente.x, m.clientY - attente.y) > SEUIL_GLISSER) annuler(); };
        attente.minuteur = setTimeout(() => {
          annuler();
          demarrerPrise(ev, type, id, el);
          if (prise) { prise.actif = true; prise.tactile = true;
            try { el.setPointerCapture(ev.pointerId); } catch {}
            document.body.classList.add("camp-en-prise");
            if (type === "avatar") { el.classList.remove("mii-pose"); el.classList.add("en-prise"); el.dispatchEvent(new CustomEvent("flamou:avatar-pris", { bubbles: true, detail: { id } })); }
            else { el.classList.add("deplacement-decor"); el.dataset.enPrise = "1"; }
          }
        }, 380);
        p.addEventListener("pointermove", bouger);
        p.addEventListener("pointerup", annuler);
        p.addEventListener("pointercancel", annuler);
        return;
      }
      demarrerPrise(ev, type, id, el);
    });

    function demarrerPrise(ev, type, id, el) {
      interrompreVieCamp(type === "avatar" ? id : null, true);
      prise = {
        type, id, el, pointerId: ev.pointerId,
        departX: ev.clientX, departY: ev.clientY, dernierX: ev.clientX,
        origLeft: parseFloat(el.style.left) || el.offsetLeft || 0,
        origTop: parseFloat(el.style.top) || el.offsetTop || 0,
        w: el.offsetWidth || parseFloat(el.style.width) || 46,
        h: el.offsetHeight || parseFloat(el.style.height) || 46,
        actif: false, angle: 0, cibleAngle: 0, raf: 0,
      };
    }

    function animerBalancement() {
      if (!prise?.actif || prise.type !== "avatar") return;
      prise.angle += (prise.cibleAngle - prise.angle) * 0.22;
      prise.cibleAngle *= 0.82;
      prise.el.style.setProperty("--mii-angle", prise.angle.toFixed(1) + "deg");
      prise.raf = requestAnimationFrame(animerBalancement);
    }

    p.addEventListener("pointermove", (ev) => {
      if (!prise || ev.pointerId !== prise.pointerId) return;
      const dx = ev.clientX - prise.departX, dy = ev.clientY - prise.departY;
      if (!prise.actif) {
        if (Math.hypot(dx, dy) < SEUIL_GLISSER) return;
        prise.actif = true;
        try { prise.el.setPointerCapture(ev.pointerId); } catch {}
        document.body.classList.add("camp-en-prise");
        if (prise.type === "avatar") {
          prise.el.classList.remove("mii-pose");
          prise.el.classList.add("en-prise");
          prise.el.dispatchEvent(new CustomEvent("flamou:avatar-pris", { bubbles: true, detail: { id: prise.id } }));
          if (!calme()) prise.raf = requestAnimationFrame(animerBalancement);
        } else {
          prise.el.classList.add("deplacement-decor");
          prise.el.dataset.enPrise = "1";
        }
      }
      ev.preventDefault();
      const vx = ev.clientX - prise.dernierX;
      prise.dernierX = ev.clientX;
      if (prise.type === "avatar" && !calme()) {
        prise.cibleAngle = borner(vx * 1.15, -ANGLE_MII_MAX, ANGLE_MII_MAX);
      }
      const b = limites(prise.type, p, prise.w, prise.h);
      const left = Math.round(borner(prise.origLeft + dx, b.minX, b.maxX));
      let top = Math.round(borner(prise.origTop + dy, b.minY, b.maxY));
      if (prise.type !== "avatar") top = surLeSol(prise.type, p, prise.h, top);      // tentes et forge : jamais posées dans le ciel
      if (prise.type === "tente") deplacerTenteAvecSuite(prise.el, left, top);
      else { prise.el.style.left = left + "px"; prise.el.style.top = top + "px"; }
      if (prise.type !== "forge") appliquerPerspective(prise.type, p, prise.el);
      trierProfondeur(p);
      if (prise.type === "tente" || prise.type === "forge") rafraichirDecor(false);
    });

    function terminerPrise(ev) {
      if (!prise || ev.pointerId !== prise.pointerId) return;
      const fin = prise;
      prise = null;
      if (fin.raf) cancelAnimationFrame(fin.raf);
      if (!fin.actif) return;
      try { if (fin.el.hasPointerCapture(fin.pointerId)) fin.el.releasePointerCapture(fin.pointerId); } catch {}
      document.body.classList.remove("camp-en-prise");
      ignorerClicDeplacement = Date.now() + 400;
      const left = parseFloat(fin.el.style.left) || 0;
      let top = parseFloat(fin.el.style.top) || 0;
      if (fin.type === "avatar") {
        fin.el.classList.remove("en-prise");
        fin.el.style.removeProperty("--mii-angle");
        const solTop = baseDevant(p, fin.el, left, top, fin.w, fin.h), chute = solTop - top;
        const poser = () => {
          top = solTop;
          fin.el.style.top = top + "px";
          positions.avatars[fin.id] = versRatios(p, left, top, fin.w, fin.h);      // toujours la position finale, au sol
          appliquerPerspective("avatar", p, fin.el);
          trierProfondeur(p);
          fin.el.style.zIndex = fin.el.style.zIndex || String(Math.round(40 + (top / Math.max(1, p.clientHeight)) * 120));
          if (!calme()) {
            fin.el.classList.remove("mii-pose");
            void fin.el.offsetWidth;
            fin.el.classList.add("mii-pose");
            setTimeout(() => fin.el.classList.remove("mii-pose"), 400);
          }
          fin.el.dispatchEvent(new CustomEvent("flamou:avatar-pose", { bubbles: true, detail: { id: fin.id } }));
          finirPose();
        };
        if (chute > 1 && !calme() && fin.el.animate) {
          chutes++;
          fin.el.classList.add("mii-chute");
          const duree = Math.round(Math.min(650, 160 + Math.sqrt(chute) * 22));      // plus il tombe de haut, plus la chute dure
          const anim = fin.el.animate([{ top: top + "px" }, { top: solTop + "px" }], { duration: duree, easing: "cubic-bezier(0.55, 0.05, 0.85, 0.25)", fill: "forwards" });
          let fini = false;
          const atterrir = () => {
            if (fini) return;
            fini = true;
            fin.el.style.top = solTop + "px";
            try { anim.cancel(); } catch {}
            fin.el.classList.remove("mii-chute");
            chutes--;
            poser();
          };
          anim.onfinish = anim.oncancel = atterrir;

        }
        poser();
        return;
      }
      const ratio = versRatios(p, left, top, fin.w, fin.h);
      if (fin.type === "tente") {
        positions.tentes[fin.id] = ratio;
        fin.el.classList.remove("deplacement-decor");
        delete fin.el.dataset.enPrise;
        appliquerPerspective("tente", p, fin.el);
        trierProfondeur(p);
      } else {
        positions.forge = ratio;
        fin.el.classList.remove("deplacement-decor");
        delete fin.el.dataset.enPrise;
        trierProfondeur(p);
      }
      finirPose();
    }

    function finirPose() {
      sauverPositions(positions);
      majBoutonReinit();
      nommer();
      rafraichirDecor(true);
      if (placerEnAttente && !chutes) { placerEnAttente = false; placer(); }
    }

    p.addEventListener("pointerup", terminerPrise);
    p.addEventListener("pointercancel", terminerPrise);
  }

  // Ce que la flamme sait de l'équipe réunie autour d'elle.
  const AUTOUR = { relief: o.relief, calme, etat: etatDe, arrete: () => !!E.inst.arret_global,
    agents: () => [...document.querySelectorAll("#place-feu .autour")].map((x) => ({ id: x.dataset.agent, el: x.querySelector(".avatar") })).filter((x) => x.el) };

  // --- Flamou chef d'orchestre et gardien du foyer --------------------------------------------------------------
  // Sur les vrais événements du flux (app.js les passe à evenement) : une étincelle part du feu vers l'agent à qui une tâche
  // est confiée (delegation) et revient quand elle est rendue (tache_rendue) ; un souvenir noté ajoute une bûche, corrigé un
  // crépitement, périmé ou oublié une volute. Le feu grandit un peu avec le nombre de souvenirs. Rien onglet caché ni en mode calme.
  const ETINCELLES = 4, MEMOIRES = 3;      // au plus tant d'étincelles, et tant d'effets de mémoire, en même temps
  let souvenirs = null, vols = 0, memoires = 0;
  const immobile = () => document.hidden || document.body.classList.contains("cachee") || calme();
  // Le campement qu'on regarde : pas celui, inerte, qu'on voit au loin depuis une tente.
  const campVu = () => [...document.querySelectorAll("#veillee")].find((v) => !v.closest("[inert]") && v.querySelector("#feu"));
  // Un point à l'écran, ramené dans la place du feu (qui peut être vue de loin, réduite).
  function point(place, x, y) {
    const r = place.getBoundingClientRect(), k = r.width / place.offsetWidth || 1;
    return { x: (x - r.left) / k, y: (y - r.top) / k };
  }
  const milieu = (el) => { const b = el.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; };
  // Où est un agent au campement : autour du feu, devant la tente de son projet, ou le Forgeron à sa forge. Sinon, rien.
  function agentVu(place, id) {
    if (!id || id === "majordome") return null;
    return [...place.querySelectorAll('.autour[data-agent="' + CSS.escape(id) + '"]')].find((x) => x.getClientRects().length && getComputedStyle(x).visibility !== "hidden") || null;
  }
  const fini = (a, f) => a.finished.then(f, f);

  // Une étincelle vole en arc de a vers b ; celles qui partent ensemble prennent des arcs un peu différents.
  function voler(place, a, b, retour, rang) {
    const s = document.createElement("i");
    s.className = "etincelle-deleguee" + (retour ? " retour" : ""); s.setAttribute("aria-hidden", "true");
    s.style.cssText = "left:" + a.x + "px;top:" + a.y + "px";
    place.append(s);
    const dx = b.x - a.x, dy = b.y - a.y, l = Math.hypot(dx, dy), arc = Math.min(110, 26 + l * 0.22) * (1 + 0.28 * (rang % 3));
    const n = 18, cles = Array.from({ length: n + 1 }, (_, i) => { const u = i / n; return { offset: u,
      opacity: u < 0.1 ? u * 10 : u > 0.92 ? (1 - u) * 12.5 : 1,
      transform: "translate(-50%, -50%) translate(" + (dx * u).toFixed(1) + "px, " + (dy * u - Math.sin(u * Math.PI) * arc).toFixed(1) + "px) scale(" + (0.6 + 0.6 * Math.sin(u * Math.PI)).toFixed(2) + ")" }; });
    vols++;
    return fini(s.animate(cles, { duration: Math.max(750, Math.min(1150, 560 + l * 1.2)), easing: "ease-in-out" }), () => { s.remove(); vols--; });
  }
  // L'agent qui reçoit la tâche s'allume brièvement.
  function allumerAgent(el) {
    const g = document.createElement("span");
    g.className = "lueur-arrivee"; g.setAttribute("aria-hidden", "true");
    el.append(g);
    fini(g.animate([{ opacity: 0, transform: "scale(.6)" }, { opacity: 1, transform: "scale(1)", offset: 0.3 }, { opacity: 0, transform: "scale(1.2)" }], { duration: 700, easing: "ease-out" }), () => g.remove());
  }
  // Le feu fait un petit sursaut joyeux : seulement translate, qui se combine avec la taille des souvenirs et les poses des états.
  function sursaut(feu) {
    feu.querySelector(".flamou-taille")?.animate([{ translate: "0 0" }, { translate: "0 -7px", offset: 0.3 }, { translate: "0 1px", offset: 0.62 },
      { translate: "0 -2px", offset: 0.82 }, { translate: "0 0" }], { duration: 620, easing: "ease-out" });
  }

  async function deleguer(d) {
    const v = campVu(), place = v?.querySelector("#place-feu"), feu = v?.querySelector("#feu"), cible = place && agentVu(place, d.vers);
    if (!cible || vols >= ETINCELLES) return;
    const rang = vols;
    await voler(place, point(place, ...milieu(feu)), point(place, ...milieu(cible.querySelector(".avatar") || cible)), false, rang);
    if (cible.isConnected && !immobile()) allumerAgent(cible);
  }
  async function rendre(d) {
    const v = campVu(), place = v?.querySelector("#place-feu"), feu = v?.querySelector("#feu"), de = place && agentVu(place, d.par);
    if (!de || vols >= ETINCELLES) return;
    const rang = vols;
    await voler(place, point(place, ...milieu(de.querySelector(".avatar") || de)), point(place, ...milieu(feu)), true, rang);
    if (feu.isConnected && !immobile()) sursaut(feu);
  }

  // La même bûche que celles du feu (#feu) : le tracé de buche(), ses couleurs et son dégradé, repris tels quels.
  const BUCHETTE = '<svg viewBox="22 70 66 30" aria-hidden="true"><defs><linearGradient id="f-buche-memoire"><stop offset=".12" stop-color="#8A5238"/><stop offset=".5" stop-color="#C9622F"/><stop offset=".8" stop-color="#FF8A3D"/></linearGradient></defs>'
    + buche(79, 90.5, 31, 79.5, 6.4).replace('url(#f-buche)', 'url(#f-buche-memoire)') + '</svg>';
  // Un souvenir noté : une bûche, dessinée comme celles du feu, arrive du côté et se pose dans le tas, où elle se fond.
  function bucheMemoire(place, feu) {
    const b = document.createElement("span"), c = point(place, ...milieu(feu)), cote = memoires % 2 ? 1 : -1, k = feu.getBoundingClientRect().width / 68 || 1;
    b.className = "buche-memoire"; b.setAttribute("aria-hidden", "true"); b.innerHTML = BUCHETTE;
    // le tas : le milieu des deux bûches du feu, vers (50, 85) dans le dessin ; la bûche garde leur inclinaison
    const dx = 0, dy = (85 - 52) * k;
    b.style.cssText = "left:" + (c.x + dx) + "px;top:" + (c.y + dy) + "px;width:" + 66 * k + "px";
    place.append(b);
    const loin = cote * 80 * k, T = (x, y, r) => "translate(-50%, -50%) translate(" + x.toFixed(1) + "px, " + y.toFixed(1) + "px) rotate(" + r + "deg)";
    // easing par segment : avec un ease-in-out global, la bûche commençait à s'effacer avant de toucher le tas
    const doux = "ease-in-out";
    fini(b.animate([{ transform: T(loin, -34 * k, -cote * 18), opacity: 0, easing: "ease-out" },
      { transform: T(loin, -22 * k, -cote * 12), opacity: 1, offset: 0.2, easing: doux },
      { transform: T(loin * 0.4, -10 * k, -cote * 4), opacity: 1, offset: 0.58, easing: "ease-out" },
      { transform: T(0, 0, 0), opacity: 1, offset: 0.76 },
      { transform: T(0, 0, 0), opacity: 1, offset: 0.86, easing: "ease-in" },
      { transform: T(0, 0, 0), opacity: 0 }], { duration: 1700 }), () => { b.remove(); memoires--; });
  }

  // Un souvenir corrigé : un bref crépitement, trois petites étincelles qui sautent du feu.
  function crepiter(place, feu) {
    const c = point(place, ...milieu(feu)), k = Math.max(0.8, feu.getBoundingClientRect().width / 68 || 1);
    let reste = 3;
    for (let i = 0; i < 3; i++) {
      const s = document.createElement("i"), dx = (i - 1) * 16 + (i === 1 ? 4 : 0);
      s.className = "crepitement-memoire"; s.setAttribute("aria-hidden", "true"); s.style.cssText = "left:" + (c.x + dx * 0.3) + "px;top:" + (c.y - 44 * k) + "px";
      place.append(s);
      fini(s.animate([{ transform: "translate(-50%, -50%) scale(.4)", opacity: 0 }, { transform: "translate(-50%, -50%) translate(" + dx * 0.5 + "px, -12px) scale(1.2)", opacity: 1, offset: 0.3 },
        { transform: "translate(-50%, -50%) translate(" + dx + "px, " + (-32 - i * 7) + "px) scale(.3)", opacity: 0 }], { duration: 560 + i * 90, delay: i * 80, easing: "ease-out" }),
        () => { s.remove(); if (!--reste) memoires--; });
    }
  }
  // Un souvenir périmé ou oublié : une petite volute de fumée monte et s'efface.
  function volute(place, feu) {
    const c = point(place, ...milieu(feu)), f = document.createElement("span");
    f.className = "fumee-memoire"; f.setAttribute("aria-hidden", "true"); const k = Math.max(0.8, feu.getBoundingClientRect().width / 68 || 1);
    f.style.cssText = "left:" + (c.x + 3) + "px;top:" + (c.y - 50 * k) + "px";
    place.append(f);
    fini(f.animate([{ transform: "translate(-50%, -50%) scale(.5)", opacity: 0 }, { transform: "translate(-50%, -50%) translate(6px, -20px) scale(1)", opacity: 0.9, offset: 0.35 },
      { transform: "translate(-50%, -50%) translate(-4px, -42px) scale(1.35)", opacity: 0.6, offset: 0.7 }, { transform: "translate(-50%, -50%) translate(5px, -64px) scale(1.7)", opacity: 0 }],
      { duration: 1700, easing: "ease-out" }), () => { f.remove(); memoires--; });
  }

  // La taille du feu suit le nombre de souvenirs actifs : de 1 à 1,15 environ, en échelle logarithmique.
  function grandir(n) {
    if (typeof n !== "number" || !Number.isFinite(n)) return;
    souvenirs = Math.max(0, n);
    for (const feu of document.querySelectorAll("#feu")) poserTaille(feu);
  }
  function poserTaille(feu) {
    if (souvenirs === null) return;
    feu.style.setProperty("--souvenirs", Math.min(1.15, 1 + 0.15 * Math.log1p(souvenirs) / Math.log1p(200)).toFixed(4));
  }

  // --- Arrivée d'un nouvel agent forgé : il descend de l'enclume à côté du Forgeron puis marche à petits pas jusqu'à sa place. ---
  function preparerArrivee(ids) {
    if (immobile()) return;
    const v = campVu(), placeEl = v?.querySelector("#place-feu");
    for (const id of ids) {
      if (!id || id === "?" || TRAVAIL.includes(etatDe(id)) || etatDe(id) === "attend") continue;
      enDescente.add(id);
      const el = placeEl && agentVu(placeEl, id);
      if (el) el.classList.add("forge-attente");
    }
  }
  function finirMarche(id) {
    const m = marches.get(id);
    if (!m) return;
    marches.delete(id);
    m.anim.cancel();
    m.el.style.zIndex = m.z;
    m.el.classList.remove("marche", "forge-marche", "forge-attente");
  }
  function interrompreArrivee(id) {
    enDescente.delete(id);
    pretsAMarcher.delete(id);
    finirMarche(id);
    const el = campVu()?.querySelector(`.autour[data-agent="${CSS.escape(id)}"]`);
    if (el) el.classList.remove("forge-attente", "marche", "forge-marche");
  }
  function demarrerMarche(id, depart) {
    enDescente.delete(id);
    if (!id || id === "?") return;
    if (!depart || immobile() || TRAVAIL.includes(etatDe(id)) || etatDe(id) === "attend") {
      interrompreArrivee(id);
      nommer();
      return;
    }
    pretsAMarcher.set(id, { ...depart, t: Date.now() });
    lancerMarche(id);
  }
  // Teste si le segment [a, b] entre dans la zone interdite Z = { g, d, h, b } (Liang-Barsky).
  function coupeZone(a, b, Z) {
    let t0 = 0, t1 = 1;
    const dx = b.x - a.x, dy = b.y - a.y;
    for (const [p, q] of [[-dx, a.x - Z.g], [dx, Z.d - a.x], [-dy, a.y - Z.h], [dy, Z.b - a.y]]) {
      if (Math.abs(p) < 1e-6) { if (q <= 0) return false; }
      else {
        const t = q / p;
        if (p < 0) { if (t > t1) return false; if (t > t0) t0 = t; }
        else { if (t < t0) return false; if (t < t1) t1 = t; }
      }
    }
    return t0 < t1;
  }
  // Construit un chemin de marche qui contourne franchement le Forgeron (zéro chevauchement de boîtes).
  function cheminContourne(p0, p1, obs, rx, ry, limiteBas) {
    if (!obs) return [p0, p1];
    const marge = 12 * dernierE;
    const Z = { g: obs.g - rx - marge, d: obs.d + rx + marge, h: obs.h - marge, b: obs.b + ry + marge };
    if (!coupeZone(p0, p1, Z)) return [p0, p1];
    const debutX = Math.min(p0.x, Z.g - 4), finX = Math.max(p1.x, Z.d + 4);
    const haut = [{ x: debutX, y: p0.y }, { x: debutX, y: Z.h - 4 }, { x: Math.min(p1.x, Z.d + 4) < Z.d ? Z.d + 4 : p1.x, y: Z.h - 4 }];
    const candidats = [[p0, ...haut, p1]];
    if (Z.b + 4 <= limiteBas) {
      const bas = [{ x: debutX, y: Z.b + 4 }, { x: finX, y: Z.b + 4 }];
      candidats.push([p0, ...bas, p1]);
    }
    const longueur = (pts) => pts.slice(1).reduce((s, p, i) => s + Math.hypot(p.x - pts[i].x, p.y - pts[i].y), 0);
    const brut = candidats.sort((a, b) => longueur(a) - longueur(b))[0];
    // Lissage léger des coins tout en garantissant de rester strictement hors de Z.
    const lisse = [brut[0]];
    for (let i = 1; i < brut.length - 1; i++) {
      const a = brut[i - 1], m = brut[i], b = brut[i + 1];
      const da = Math.hypot(m.x - a.x, m.y - a.y) || 1, db = Math.hypot(b.x - m.x, b.y - m.y) || 1;
      const r = Math.min(22 * dernierE, da * 0.35, db * 0.35);
      const q1 = { x: m.x + (a.x - m.x) * (r / da), y: m.y + (a.y - m.y) * (r / da) };
      const q2 = { x: m.x + (b.x - m.x) * (r / db), y: m.y + (b.y - m.y) * (r / db) };
      if (!coupeZone(q1, q2, Z)) lisse.push(q1, q2); else lisse.push(m);
    }
    lisse.push(brut[brut.length - 1]);
    return lisse;
  }
  function lancerMarche(id) {
    const depart = pretsAMarcher.get(id);
    if (!depart) return;
    if (Date.now() - depart.t > 8000) { pretsAMarcher.delete(id); return; }
    const v = campVu(), placeEl = v?.querySelector("#place-feu"), el = placeEl && agentVu(placeEl, id);
    if (!el) return;
    pretsAMarcher.delete(id);
    if (immobile() || TRAVAIL.includes(etatDe(id)) || etatDe(id) === "attend") {
      el.classList.remove("forge-attente");
      nommer();
      return;
    }
    const p0 = point(placeEl, depart.x, depart.y);
    const r1 = el.getBoundingClientRect(), p1 = point(placeEl, r1.left + r1.width / 2, r1.bottom);
    el.classList.remove("forge-attente");
    if (Math.hypot(p0.x - p1.x, p0.y - p1.y) < 8) { nommer(); return; }
    const fgEl = placeEl.querySelector("#forge .forge-perso .avatar") || placeEl.querySelector("#forge .forge-perso");
    let obs = null;
    if (fgEl) {
      const rf = fgEl.getBoundingClientRect(), tl = point(placeEl, rf.left, rf.top), br = point(placeEl, rf.right, rf.bottom);
      obs = { g: tl.x, h: tl.y, d: br.x, b: br.y };
    }
    const s0 = depart.largeur && r1.width ? Math.max(0.42, Math.min(1.0, depart.largeur / r1.width)) : 0.72;
    const echPassage = Math.max(s0, 0.76);
    const rx = (r1.width * echPassage) * 0.52, ry = (r1.height * echPassage) * 0.92;
    const pts = cheminContourne(p0, p1, obs, rx, ry, placeEl.offsetHeight - 8);
    const segs = pts.slice(1).map((p, i) => Math.hypot(p.x - pts[i].x, p.y - pts[i].y));
    const total = segs.reduce((a, b) => a + b, 0) || 1;
    const pas = Math.max(4, Math.round(total / (36 * dernierE))), n = pas * 6;
    const cles = [];
    for (let i = 0; i <= n; i++) {
      const u = i / n;
      if (i === n) { cles.push({ transform: "none" }); break; }
      let d = total * u, k = 0;
      while (k < segs.length - 1 && d > segs[k]) d -= segs[k++];
      const w = segs[k] ? Math.min(1, d / segs[k]) : 1;
      const px = pts[k].x + (pts[k + 1].x - pts[k].x) * w;
      const py = pts[k].y + (pts[k + 1].y - pts[k].y) * w;
      const sens = pts[k + 1].x >= pts[k].x ? 1 : -1;
      // Garde une taille compacte pendant le contournement puis grandit en approchant du spot.
      const ech = s0 + (1 - s0) * (u < 0.65 ? u * 0.55 : 0.3575 + ((u - 0.65) / 0.35) * 0.6425);
      const saut = Math.abs(Math.sin(u * pas * Math.PI));
      const tx = px - p1.x, ty = py - p1.y - saut * 5.5 * dernierE;
      const rot = Math.sin(u * pas * Math.PI) * 4.2 + sens * 2 * Math.sin(u * Math.PI);
      const sx = ech * (1 - 0.03 * saut + 0.03 * (1 - saut) * Math.sin(u * Math.PI));
      const sy = ech * (1 + 0.04 * saut - 0.03 * (1 - saut) * Math.sin(u * Math.PI));
      cles.push({ transform: `translate(${tx.toFixed(1)}px, ${ty.toFixed(1)}px) rotate(${rot.toFixed(1)}deg) scale(${sx.toFixed(3)}, ${sy.toFixed(3)})` });
    }
    const duree = Math.max(1600, Math.min(3000, total / (0.14 * dernierE))), z = el.style.zIndex;
    finirMarche(id);
    el.classList.add("marche", "forge-marche");
    el.style.zIndex = 160;
    const anim = el.animate(cles, { duration: duree, easing: "linear", fill: "none" });
    if (enPause()) anim.pause();
    const entree = { el, anim, z };
    marches.set(id, entree);
    fini(anim, () => {
      if (marches.get(id) !== entree) return;
      marches.delete(id);
      el.style.zIndex = z;
      el.classList.remove("marche", "forge-marche", "forge-attente");
      if (el.isConnected) nommer();
    });
  }
  function synchroniserMarches() {
    if (calme()) { interrompreVieCamp(null, true); }
    else if (vieCamp.marche) { if (enPause()) vieCamp.marche.anim.pause(); else vieCamp.marche.anim.play(); }
    if (!marches.size) return;
    if (calme()) { for (const id of [...marches.keys()]) finirMarche(id); nommer(); return; }
    const pause = enPause();
    for (const m of marches.values()) { if (pause) m.anim.pause(); else m.anim.play(); }
  }
  document.addEventListener("visibilitychange", synchroniserMarches);
  new MutationObserver(synchroniserMarches).observe(document.body, { attributes: true, attributeFilter: ["class"] });

  // --- vie d'attente autour du feu (lucioles/étoiles filantes, souches/bûches, feu/tas, visite devant sa tente) ---
  const vieCamp = { marche: null, interrompre: null, minuteur: 0, repos: 0, etoileEcoute: false };
  const auSortCamp = (t) => t[Math.floor(Math.random() * t.length)];
  const estLibreCamp = (id) => {
    if (!id || immobile() || prise?.actif) return false;
    const st = etatDe(id);
    if (TRAVAIL.includes(st) || st === "attend" || st === "dort") return false;
    if (enDescente.has(id) || pretsAMarcher.has(id) || marches.has(id)) return false;
    const v = campVu(), p = v?.querySelector("#place-feu");
    return !!(p && p.querySelector(`#cercle > .autour[data-agent="${CSS.escape(id)}"]`));
  };
  const libresCamp = () => {
    const v = campVu(), p = v?.querySelector("#place-feu");
    if (!p) return [];
    return [...p.querySelectorAll("#cercle > .autour[data-agent]")].map((e) => e.dataset.agent).filter(estLibreCamp);
  };
  function finirVieMarche(m) {
    if (!m) return;
    m.anim.cancel();
    if (m.luc) m.luc.finir();
    m.el.style.zIndex = m.z;
    m.el.classList.remove("vie-marche", "vie-assis", "vie-chaud", "vie-ciel", "vie-luciole");
    if (vieCamp.marche === m) vieCamp.marche = null;
  }
  function creerLucioleSVG(sens = 1) {
    const uid = Math.random().toString(36).slice(2, 8);
    const gid = `ll-g-${uid}`, bid = `ll-b-${uid}`;
    return `<svg viewBox="0 0 120 120" width="32" height="32" aria-hidden="true" style="transform:rotate(${sens * 7}deg)"><defs><radialGradient id="${gid}" cx="50%" cy="62%" r="50%"><stop offset="0%" stop-color="#fff7bf" stop-opacity=".95"/><stop offset="40%" stop-color="#ffc845" stop-opacity=".45"/><stop offset="100%" stop-color="#ff9f1c" stop-opacity="0"/></radialGradient><radialGradient id="${bid}" cx="45%" cy="40%" r="60%"><stop offset="0%" stop-color="#fffef0"/><stop offset="45%" stop-color="#ffe169"/><stop offset="100%" stop-color="#f59e0b"/></radialGradient></defs><circle cx="60" cy="68" r="52" fill="url(#${gid})"/><g transform="translate(56 54)"><g class="luciole-aile-g"><ellipse cx="-14" cy="-6" rx="18" ry="11" transform="rotate(-28 -14 -6)" fill="#f7f4e9" fill-opacity=".62" stroke="#fff7d6" stroke-width="1.2"/></g></g><g transform="translate(64 54)"><g class="luciole-aile-d"><ellipse cx="14" cy="-6" rx="18" ry="11" transform="rotate(28 14 -6)" fill="#f7f4e9" fill-opacity=".62" stroke="#fff7d6" stroke-width="1.2"/></g></g><ellipse cx="60" cy="74" rx="19" ry="17" fill="url(#${bid})"/><ellipse cx="54" cy="69" rx="6" ry="4" transform="rotate(-20 54 69)" fill="#ffffff" fill-opacity=".7"/><circle cx="60" cy="52" r="15" fill="#4a372c"/><ellipse cx="55" cy="47" rx="5" ry="3.5" fill="#6b5142" fill-opacity=".55"/><path d="M53 39 Q48 29 43 31" fill="none" stroke="#4a372c" stroke-width="2.4" stroke-linecap="round"/><circle cx="43" cy="31" r="2.6" fill="#ffe169"/><path d="M67 39 Q72 29 77 31" fill="none" stroke="#4a372c" stroke-width="2.4" stroke-linecap="round"/><circle cx="77" cy="31" r="2.6" fill="#ffe169"/><ellipse cx="54.5" cy="52.5" rx="2.7" ry="3.8" fill="#18120f"/><ellipse cx="65.5" cy="52.5" rx="2.7" ry="3.8" fill="#18120f"/><circle cx="53.7" cy="51" r="1.1" fill="#fff"/><circle cx="64.7" cy="51" r="1.1" fill="#fff"/><ellipse cx="49" cy="56" rx="2.6" ry="1.5" fill="#ff9e80" fill-opacity=".55"/><ellipse cx="71" cy="56" rx="2.6" ry="1.5" fill="#ff9e80" fill-opacity=".55"/></svg>`;
  }
  function etincelleLuciole(p, x, y, bag) {
    const sp = document.createElement("span");
    sp.className = "luciole-etincelle";
    sp.style.left = `${x.toFixed(1)}px`;
    sp.style.top = `${y.toFixed(1)}px`;
    p.appendChild(sp);
    if (bag) bag.push(sp);
    sp.animate([{ opacity: .95, transform: "scale(1.05)" }, { opacity: 0, transform: "translateY(5px) scale(.25)" }], { duration: 1150, easing: "ease-out", fill: "forwards" }).finished.then(() => sp.remove(), () => sp.remove());
  }
  function lancerLucioleGuide(p, pts, duree, rH, e) {
    const p0 = pts[0], pFin = pts[pts.length - 1];
    const sens = pFin.x >= p0.x ? 1 : -1;
    const ox = sens * 26 * e, oy = -Math.max(46, rH * 0.72) * e;
    const luc = document.createElement("div");
    luc.className = "luciole-vol";
    luc.style.left = `${(p0.x + ox - 16).toFixed(1)}px`;
    luc.style.top = `${Math.max(8, p0.y + oy - 16).toFixed(1)}px`;
    luc.innerHTML = creerLucioleSVG(sens);
    p.appendChild(luc);
    const segs = pts.slice(1).map((q, i) => Math.hypot(q.x - pts[i].x, q.y - pts[i].y));
    const total = segs.reduce((a, b) => a + b, 0) || 1;
    const n = 20, cles = [], bag = [], timers = [];
    for (let i = 0; i <= n; i++) {
      const t = i / n;
      let d = total * t, k = 0;
      while (k < segs.length - 1 && d > segs[k]) d -= segs[k++];
      const w = segs[k] ? Math.min(1, d / segs[k]) : 1;
      const px = pts[k].x + (pts[k + 1].x - pts[k].x) * w;
      const py = pts[k].y + (pts[k + 1].y - pts[k].y) * w;
      const dx = (px - p0.x) + Math.sin(t * Math.PI * 2) * 8 * e;
      const dy = (py - p0.y) - Math.sin(t * Math.PI * 3) * 12 * e;
      const op = i === 0 ? 0 : i === n ? 0.95 : 1;
      const sc = i === 0 ? 0.75 : 1.06;
      cles.push({ transform: `translate(${dx.toFixed(1)}px, ${dy.toFixed(1)}px) scale(${sc})`, opacity: op });
      if (i === 4 || i === 9 || i === 14 || i === 18) {
        timers.push(setTimeout(() => {
          if (luc.isConnected) etincelleLuciole(p, p0.x + ox + dx - 3, Math.max(8, p0.y + oy + dy), bag);
        }, Math.round(t * duree)));
      }
    }
    const anim = luc.animate(cles, { duration: duree, easing: "ease-in-out", fill: "forwards" });
    let fini = false;
    const finir = () => {
      if (fini) return; fini = true;
      timers.forEach((t) => clearTimeout(t));
      try { anim.cancel(); } catch {}
      luc.remove();
      bag.forEach((s) => s.remove());
    };
    return { el: luc, anim, finir, envoler() {
      if (fini || !luc.isConnected) return;
      const last = cles[cles.length - 1];
      const m = /translate\(([-\d.]+)px, ([-\d.]+)px\)/.exec(last.transform);
      const lx = m ? parseFloat(m[1]) : 0, ly = m ? parseFloat(m[2]) : 0;
      const a2 = luc.animate([{ transform: `translate(${lx}px, ${ly}px) scale(1.06)`, opacity: 0.95 }, { transform: `translate(${(lx + sens * 26 * e).toFixed(1)}px, ${(ly - 28 * e).toFixed(1)}px) scale(0.6)`, opacity: 0 }], { duration: 750, easing: "ease-out", fill: "forwards" });
      a2.finished.then(finir, finir);
    } };
  }
  function interrompreVieCamp(id = null, brutal = false) {
    if (vieCamp.interrompre && (!id || vieCamp.marche?.id === id)) {
      const f = vieCamp.interrompre; vieCamp.interrompre = null; f();
    }
    if (brutal && vieCamp.marche && (!id || vieCamp.marche.id === id)) finirVieMarche(vieCamp.marche);
  }
  function attendreVieCamp(ms, id) {
    return new Promise((res) => {
      let fait = false;
      const fin = (ok) => { if (fait) return; fait = true; clearTimeout(t); if (vieCamp.interrompre === stop) vieCamp.interrompre = null; res(ok); };
      const stop = () => fin(false);
      const t = setTimeout(() => fin(!immobile() && !prise?.actif && (!id || estLibreCamp(id))), ms);
      vieCamp.interrompre = stop;
    });
  }
  function obstaclesCamp(p, idExclu, rAgentW, rAgentH) {
    const e = pose?.geom?.e || dernierE || 1, obs = [];
    const feu = p.querySelector(".feu-majordome");
    if (feu) {
      const r = feu.getBoundingClientRect(), tl = point(p, r.left, r.top), br = point(p, r.right, r.bottom);
      obs.push({ g: tl.x - 14 * e, h: tl.y + (br.y - tl.y) * 0.35, d: br.x + 14 * e, b: br.y + 12 * e });
    }
    for (const a of p.querySelectorAll("#cercle > .autour[data-agent]")) {
      if (a.dataset.agent === idExclu) continue;
      const r = a.getBoundingClientRect(), cx = point(p, r.left + r.width / 2, r.bottom);
      const rx = Math.max(38 * e, r.width * 0.56 + rAgentW * 0.48), ry = Math.max(28 * e, r.height * 0.44 + rAgentH * 0.28);
      obs.push({ g: cx.x - rx - 8 * e, h: cx.y - ry, d: cx.x + rx + 8 * e, b: cx.y + ry * 0.85 + 38 * e });
    }
    return obs;
  }
  function cheminSansCollision(p0, p1, obs, limiteHaut, limiteBas) {
    let pts = [p0, p1];
    for (let passe = 0; passe < 3; passe++) {
      let modifie = false;
      const suiv = [pts[0]];
      for (let i = 0; i < pts.length - 1; i++) {
        const a = pts[i], b = pts[i + 1];
        const touche = obs.find((Z) => coupeZone(a, b, Z));
        if (!touche) { suiv.push(b); continue; }
        modifie = true;
        const yHaut = Math.max(limiteHaut, touche.h - 12), yBas = Math.min(limiteBas, touche.b + 12);
        const mx = (touche.g + touche.d) / 2;
        const dHaut = Math.hypot(mx - a.x, yHaut - a.y) + Math.hypot(b.x - mx, b.y - yHaut);
        const dBas = Math.hypot(mx - a.x, yBas - a.y) + Math.hypot(b.x - mx, b.y - yBas);
        const hautOk = touche.h - 12 >= limiteHaut, basOk = touche.b + 12 <= limiteBas;
        const y = (basOk && (!hautOk || dBas <= dHaut)) ? yBas : yHaut;
        suiv.push({ x: mx, y }, b);
      }
      pts = suiv;
      if (!modifie) break;
    }
    if (pts.length <= 2) return pts;
    const lisse = [pts[0]];
    for (let i = 1; i < pts.length - 1; i++) {
      const a = pts[i - 1], m = pts[i], b = pts[i + 1];
      lisse.push({ x: a.x * 0.25 + m.x * 0.5 + b.x * 0.25, y: a.y * 0.25 + m.y * 0.5 + b.y * 0.25 });
    }
    lisse.push(pts[pts.length - 1]);
    return lisse;
  }
  const VITESSE_CALME = 70;      // px/s (à l'échelle du décor) pour toute marche de vie d'attente
  function clesMarcheCamp(pts, p0, kFin) {
    const e = pose?.geom?.e || dernierE || 1;
    const segs = pts.slice(1).map((q, i) => Math.hypot(q.x - pts[i].x, q.y - pts[i].y));
    const total = segs.reduce((a, b) => a + b, 0) || 1;
    const duree = Math.round(Math.max(1400, Math.min(6000, (total / e) / VITESSE_CALME * 1000)));      // vitesse calme constante, jamais une course
    const pas = Math.max(4, Math.round(duree / 420)), n = pas * 6, cles = [];      // ~2,4 petits pas par seconde
    for (let i = 0; i <= n; i++) {
      const t = i / n;
      const ease = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      const u = t * 0.55 + ease * 0.45;
      let d = total * u, k = 0;
      while (k < segs.length - 1 && d > segs[k]) d -= segs[k++];
      const w = segs[k] ? Math.min(1, d / segs[k]) : 1;
      const px = pts[k].x + (pts[k + 1].x - pts[k].x) * w;
      const py = pts[k].y + (pts[k + 1].y - pts[k].y) * w;
      const sens = pts[k + 1].x >= pts[k].x ? 1 : -1;
      const ech = 1 + (kFin - 1) * u;
      const env = Math.sin(t * Math.PI);
      const saut = i === 0 || i === n ? 0 : Math.abs(Math.sin(t * pas * Math.PI));
      const tx = px - p0.x, ty = py - p0.y - saut * 7.2 * e * (0.45 + 0.55 * env);
      const rot = i === 0 || i === n ? 0 : (Math.sin(t * pas * Math.PI) * 6.2 + sens * 2.2) * env;
      const sx = ech * (1 + 0.05 * (1 - saut) * env - 0.035 * saut * env);
      const sy = ech * (1 - 0.05 * (1 - saut) * env + 0.055 * saut * env);
      cles.push({ transform: `translate(${tx.toFixed(1)}px, ${ty.toFixed(1)}px) rotate(${rot.toFixed(1)}deg) scale(${sx.toFixed(3)}, ${sy.toFixed(3)})` });
    }
    return { cles, duree, total };
  }
  async function promenerCamp(id, cibleX, cibleY, opts = {}) {
    const v = campVu(), p = v?.querySelector("#place-feu");
    const el = p && p.querySelector(`#cercle > .autour[data-agent="${CSS.escape(id)}"]`);
    if (!p || !el || vieCamp.marche || !estLibreCamp(id)) return false;
    const r0 = el.getBoundingClientRect(), p0 = point(p, r0.left + r0.width / 2, r0.bottom);
    const sol = ligneSol(p), e = pose?.geom?.e || dernierE || 1;
    const cy = Math.max(sol + 10 * e, Math.min(p.offsetHeight - 10, cibleY));
    const cx = Math.max(28 * e, Math.min(p.offsetWidth - 28 * e, cibleX));
    const p1 = { x: cx, y: cy };
    if (Math.hypot(p1.x - p0.x, p1.y - p0.y) < 10) return false;
    const kFin = borner(perspective((cy - sol) / e) / perspective((p0.y - sol) / e), 0.65, 1.35);
    const obs = obstaclesCamp(p, id, r0.width, r0.height);
    const pts = cheminSansCollision(p0, p1, obs, sol + 10 * e, p.offsetHeight - 10);
    const { cles, duree, total } = clesMarcheCamp(pts, p0, kFin);
    el.dataset.vieMarche = Math.round(total) + "/" + duree;
    const zOrig = el.style.zIndex;
    const zCible = opts.z !== undefined ? opts.z : Math.round(20 + cy);
    el.classList.add("vie-marche");
    el.style.zIndex = String(zCible);
    const luc = opts.luciole === false ? null : lancerLucioleGuide(p, pts, duree, r0.height, e);
    const anim = el.animate(cles, { duration: duree, fill: "forwards", easing: "linear" });
    const m = { id, el, z: zOrig, cles, duree, anim, luc };
    vieCamp.marche = m;
    const rp = p.getBoundingClientRect();
    tournerVers(el, { x: rp.left + p1.x, y: rp.top + p1.y - r0.height * 0.68 }, duree / 1000);
    const arrive = await anim.finished.then(() => true, () => false);
    if (!arrive || vieCamp.marche !== m || !el.isConnected) { finirVieMarche(m); return false; }
    if (luc) setTimeout(() => luc.envoler(), Math.min(900, Math.round((opts.pause || 2200) * 0.35)));
    if (opts.classe) el.classList.add(opts.classe);
    if (opts.regard) tournerVers(el, opts.regard, (opts.pause || 2200) / 1000);
    if (opts.geste) faireGeste(id, opts.geste, opts.cote || 1);
    const calmeOk = await attendreVieCamp(opts.pause || 2400, id);
    if (opts.classe) el.classList.remove(opts.classe);
    if (vieCamp.marche !== m || !el.isConnected) { finirVieMarche(m); return false; }
    if (calmeOk && opts.gesteFin) { faireGeste(id, opts.gesteFin); await attendreVieCamp(420, id); }
    if (vieCamp.marche !== m || !el.isConnected) { finirVieMarche(m); return false; }
    const durRet = calmeOk ? duree : Math.min(520, duree * 0.55);
    const ret = el.animate([...cles].reverse(), { duration: durRet, fill: "forwards", easing: "linear" });
    m.anim.cancel(); m.anim = ret;
    tournerVers(el, { x: rp.left + p0.x, y: rp.top + p0.y - r0.height * 0.5 }, durRet / 1000);
    await ret.finished.catch(() => {});
    finirVieMarche(m);
    return true;
  }
  async function suivreLuciole(id) {
    const v = campVu(), p = v?.querySelector("#place-feu");
    const el = p && p.querySelector(`#cercle > .autour[data-agent="${CSS.escape(id)}"]`);
    if (!p || !el || vieCamp.marche || !estLibreCamp(id)) return false;
    const r = el.getBoundingClientRect(), rp = p.getBoundingClientRect(), e = pose?.geom?.e || 1;
    const sx = r.left + r.width / 2 - rp.left, sy = r.top - rp.top;
    const sens = sx > p.offsetWidth / 2 ? -1 : 1;
    const x0 = sx - sens * 70 * e, y0 = Math.max(12, sy - 24 * e);
    const luc = document.createElement("div");
    luc.className = "luciole-vol";
    luc.style.left = `${x0.toFixed(1)}px`;
    luc.style.top = `${y0.toFixed(1)}px`;
    luc.innerHTML = creerLucioleSVG(sens);
    p.appendChild(luc);
    const etincelles = [];
    const cles = [
      { transform: "translate(0px, 0px) scale(0.8)", opacity: 0 },
      { transform: `translate(${(sens * 48 * e).toFixed(1)}px, ${(-26 * e).toFixed(1)}px) scale(1.14)`, opacity: 1, offset: 0.16 },
      { transform: `translate(${(sens * 102 * e).toFixed(1)}px, ${(-6 * e).toFixed(1)}px) scale(1.06)`, opacity: 1, offset: 0.50 },
      { transform: `translate(${(sens * 148 * e).toFixed(1)}px, ${(-32 * e).toFixed(1)}px) scale(1.12)`, opacity: 0.98, offset: 0.80 },
      { transform: `translate(${(sens * 184 * e).toFixed(1)}px, ${(-50 * e).toFixed(1)}px) scale(0.68)`, opacity: 0 },
    ];
    const anim = luc.animate(cles, { duration: 3800, easing: "ease-in-out", fill: "forwards" });
    const pas = el.animate([
      { transform: "translate(0px, 0px) rotate(0deg)" },
      { transform: `translate(${(sens * 14 * e).toFixed(1)}px, ${(-5 * e).toFixed(1)}px) rotate(${(sens * 4).toFixed(1)}deg)`, offset: 0.25 },
      { transform: `translate(${(sens * 30 * e).toFixed(1)}px, 0px) rotate(${(-sens * 2).toFixed(1)}deg)`, offset: 0.50 },
      { transform: `translate(${(sens * 34 * e).toFixed(1)}px, ${(-4 * e).toFixed(1)}px) rotate(${(sens * 3).toFixed(1)}deg)`, offset: 0.72 },
      { transform: "translate(0px, 0px) rotate(0deg)" },
    ], { duration: 3800, easing: "ease-in-out", fill: "forwards" });
    el.classList.add("vie-marche", "vie-luciole");
    const etapes = [[48, -26], [102, -6], [148, -32], [176, -46]];
    for (let i = 0; i < etapes.length; i++) {
      const [dx, dy] = etapes[i];
      tournerVers(el, { x: rp.left + x0 + sens * dx * e, y: rp.top + y0 + dy * e }, 0.95);
      etincelleLuciole(p, x0 + sens * (dx - 16) * e + 10, y0 + (dy + 6) * e + 12, etincelles);
      const ok = await attendreVieCamp(800, id);
      if (!ok) { el.classList.remove("vie-marche", "vie-luciole"); pas.cancel(); anim.cancel(); luc.remove(); etincelles.forEach((s) => s.remove()); return false; }
    }
    el.classList.remove("vie-marche", "vie-luciole");
    faireGeste(id, "content");
    await Promise.all([anim.finished.catch(() => {}), pas.finished.catch(() => {})]);
    pas.cancel(); luc.remove();
    return true;
  }
  async function reagirEtoileFilante(det) {
    if (!det || immobile() || prise?.actif) return;
    const v = campVu(), scene = v?.querySelector("#scene"), p = v?.querySelector("#place-feu");
    if (!scene || !p) return;
    const rs = scene.getBoundingClientRect();
    const cands = libresCamp().slice(0, 2);
    for (const id of cands) {
      const el = p.querySelector(`#cercle > .autour[data-agent="${CSS.escape(id)}"]`);
      if (!el) continue;
      el.classList.add("vie-ciel");
      tournerVers(el, { x: rs.left + det.x0, y: rs.top + det.y0 }, 0.65);
      setTimeout(() => estLibreCamp(id) && tournerVers(el, { x: rs.left + (det.x0 + det.x1) / 2, y: rs.top + (det.y0 + det.y1) / 2 }, 0.85), 420);
      setTimeout(() => estLibreCamp(id) && (tournerVers(el, { x: rs.left + det.x1, y: rs.top + det.y1 }, 0.95), faireGeste(id, "content")), 920);
      setTimeout(() => el.classList.remove("vie-ciel"), 2100);
    }
  }
  async function poserSurBois(id) {
    const v = campVu(), p = v?.querySelector("#place-feu");
    const el = p && p.querySelector(`#cercle > .autour[data-agent="${CSS.escape(id)}"]`);
    if (!p || !el || vieCamp.marche || !estLibreCamp(id)) return false;
    const rp = p.getBoundingClientRect(), rs = v.querySelector("#scene")?.getBoundingClientRect() || rp, e = pose?.geom?.e || 1;
    const r0 = el.getBoundingClientRect(), ax = r0.left + r0.width / 2 - rp.left, ay = r0.bottom - rp.top;
    const autres = [...p.querySelectorAll("#cercle > .autour[data-agent]")].filter((n) => n.dataset.agent !== id).map((n) => { const rr = n.getBoundingClientRect(); return { x: rr.left + rr.width / 2 - rp.left, y: rr.bottom - rp.top }; });
    const occupe = (px, py) => autres.some((o) => Math.hypot(o.x - px, o.y - py) < 52 * e);
    const cibles = [];
    for (const b of p.querySelectorAll("#tentes > .buche")) {
      const rb = b.getBoundingClientRect(), px = rb.left + rb.width * 0.5 - rp.left, py = rb.top + rb.height * 0.62 - rp.top;
      if (px > 42 && px < p.offsetWidth - 42 && py > ligneSol(p) + 12 && !occupe(px, py)) {
        cibles.push({ x: px, y: py, z: Math.round(24 + (rb.bottom - rp.top)), score: Math.hypot(px - ax, py - ay) * 0.18 });
      }
    }
    for (const g of v.querySelectorAll("#scene .decor-souche")) {
      const sx = parseFloat(g.dataset.x), sy = parseFloat(g.dataset.y), sk = parseFloat(g.dataset.k) || 1;
      if (sk < 0.95) continue;
      const px = sx + (rs.left - rp.left), py = sy + (rs.top - rp.top) - 10 * sk;
      if (px > 42 && px < p.offsetWidth - 42 && py > ligneSol(p) + 28 * e) {
        cibles.push({ x: px, y: py, z: Math.round(22 + py), score: Math.hypot(px - ax, py - ay) });
      }
    }
    if (!cibles.length) return false;
    cibles.sort((a, b) => a.score - b.score);
    const c = cibles[0], feu = p.querySelector(".feu-majordome"), rf = feu?.getBoundingClientRect();
    return promenerCamp(id, c.x, c.y, {
      z: c.z, classe: "vie-assis", pause: 2600, geste: "penche", gesteFin: "hoche",
      regard: rf ? { x: rf.left + rf.width / 2, y: rf.top + rf.height * 0.6 } : null,
    });
  }
  async function presDuFeuOuTas(id, mode = "feu") {
    const v = campVu(), p = v?.querySelector("#place-feu");
    const el = p && p.querySelector(`#cercle > .autour[data-agent="${CSS.escape(id)}"]`);
    if (!p || !el || vieCamp.marche || !estLibreCamp(id)) return false;
    const rp = p.getBoundingClientRect(), rs = v.querySelector("#scene")?.getBoundingClientRect() || rp, e = pose?.geom?.e || 1;
    const feu = p.querySelector(".feu-majordome"), rf = feu?.getBoundingClientRect();
    if (mode === "tas") {
      const tas = [...v.querySelectorAll("#scene .decor-tas")];
      if (tas.length) {
        const g = tas[0], sx = parseFloat(g.dataset.x) + (rs.left - rp.left), sy = parseFloat(g.dataset.y) + (rs.top - rp.top);
        const cote = sx > p.offsetWidth / 2 ? -1 : 1;
        return promenerCamp(id, sx + cote * 38 * e, sy + 6 * e, {
          pause: 2100, geste: "penche", cote: -cote,
          regard: { x: rp.left + sx, y: rp.top + sy - 8 * e },
        });
      }
    }
    if (!rf) return false;
    const fx = rf.left + rf.width / 2 - rp.left, fy = rf.bottom - rp.top - 10 * e;
    const r0 = el.getBoundingClientRect(), ax = r0.left + r0.width / 2 - rp.left, ay = r0.bottom - rp.top;
    const ang = Math.atan2(ay - fy, ax - fx);
    const tx = fx + Math.cos(ang) * 98 * e, ty = fy + Math.sin(ang) * 56 * e;
    return promenerCamp(id, tx, ty, {
      classe: "vie-chaud", pause: 2500, geste: "content",
      regard: { x: rf.left + rf.width / 2, y: rf.top + rf.height * 0.55 },
    });
  }
  async function visiteTente(id) {
    const v = campVu(), p = v?.querySelector("#place-feu");
    if (!p || vieCamp.marche || !estLibreCamp(id)) return false;
    const tentes = [...p.querySelectorAll("#tentes > .tente[data-fil]")];
    if (!tentes.length) return false;
    const sesFils = new Set(E.fils.filter((f) => f.type === "salon" && (f.membres || []).includes(id)).map((f) => f.id));
    const tenteEl = tentes.find((t) => sesFils.has(t.dataset.fil)) || tentes[0];
    const svgT = tenteEl.querySelector("svg") || tenteEl;
    const rp = p.getBoundingClientRect(), rt = svgT.getBoundingClientRect(), e = pose?.geom?.e || 1;
    const feu = p.querySelector(".feu-majordome"), rf = feu?.getBoundingClientRect();
    const fx = rf ? rf.left + rf.width / 2 : rp.left + rp.width / 2;
    const ecT = tenteEl.querySelector(".ecriteau")?.getBoundingClientRect();
    const basVisuel = Math.max(rt.bottom, ecT ? ecT.bottom : rt.bottom) - rp.top;
    const cxT = rt.left + rt.width / 2 - rp.left, coteFeu = (rt.left + rt.width / 2 < fx) ? 1 : -1;
    const gene = [...p.querySelectorAll("#cercle > .autour[data-agent], #tentes .ecriteau, #cercle .nom-feu")].filter((n) => n.dataset?.agent !== id).map((n) => n.getBoundingClientRect());
    const cands = [
      [cxT + coteFeu * (rt.width * 0.34), basVisuel + 56 * e],
      [cxT + coteFeu * 12 * e, basVisuel + 64 * e],
      [cxT + coteFeu * (rt.width * 0.52), basVisuel + 48 * e],
    ];
    const libreSpot = ([x, y]) => {
      const sx = rp.left + x, sy = rp.top + y;
      return gene.every((r) => !(sx + 34 * e > r.left && sx - 34 * e < r.right && sy > r.top && sy - 60 * e < r.bottom));
    };
    const [tx, ty] = cands.find(libreSpot) || cands[1];
    const zTente = parseInt(tenteEl.style.zIndex, 10) || Math.round(20 + (rt.bottom - rp.top));
    return promenerCamp(id, tx, ty, {
      z: Math.max(zTente + 4, Math.round(20 + ty)), pause: 2300, geste: "penche", cote: tx > cxT ? -1 : 1,
      regard: { x: rt.left + rt.width * 0.5, y: rt.top + rt.height * 0.65 },
    });
  }
  function lancerVieCamp(nom, id) {
    const libre = id || auSortCamp(libresCamp());
    if (!libre) return Promise.resolve(false);
    vieCamp.repos = Date.now() + 9500 + Math.random() * 8000;
    const choix = nom || auSortCamp(["luciole", "bois", "feu", "tas", "tente"]);
    if (choix === "luciole") return suivreLuciole(libre);
    if (choix === "bois") return poserSurBois(libre);
    if (choix === "feu" || choix === "tas") return presDuFeuOuTas(libre, choix);
    if (choix === "tente") return visiteTente(libre);
    return Promise.resolve(false);
  }
  function demarrerVieCamp() {
    const v = $("#veillee");
    if (v) v.__vieCamp = (nom, id) => lancerVieCamp(nom, id);
    if (!vieCamp.etoileEcoute) {
      vieCamp.etoileEcoute = true;
      window.addEventListener("flamou:etoile", (ev) => reagirEtoileFilante(ev.detail));
    }
    clearTimeout(vieCamp.minuteur);
    const battre = () => {
      vieCamp.minuteur = setTimeout(() => {
        if (campVu() && !immobile() && !prise?.actif && !vieCamp.marche && Date.now() > vieCamp.repos && Math.random() < 0.45) {
          lancerVieCamp();
        }
        battre();
      }, 6500 + Math.random() * 5500);
    };
    battre();
  }

  function evenementFeu(d) {
    if (d.type === "etat") {
      if (d.agents) {
        for (const id of new Set([...enDescente, ...pretsAMarcher.keys(), ...marches.keys()])) {
          if (TRAVAIL.includes(d.agents[id]) || d.agents[id] === "attend") interrompreArrivee(id);
        }
        for (const [id, st] of Object.entries(d.agents)) {
          if (TRAVAIL.includes(st) || st === "attend") interrompreVieCamp(id);
        }
      }
      return grandir(d.souvenirs);
    }
    if (d.type === "memoire") grandir(d.total_actifs);
    if (immobile()) return;                                   // onglet caché ou mode calme : rien ne bouge
    if (d.type === "delegation") return deleguer(d);
    if (d.type === "tache_rendue") return rendre(d);
    if (d.type !== "memoire" || memoires >= MEMOIRES) return;
    const v = campVu(), place = v?.querySelector("#place-feu"), feu = v?.querySelector("#feu");
    if (!place) return;
    const effet = { note: bucheMemoire, corrige: crepiter, perime: volute, oublie: volute }[d.action];
    if (effet) { memoires++; effet(place, feu); }
  }
  return { place, nom, classes, projets: () => projets([]),      // les établis de la colonne = les tentes ; l'établi assoit son équipe avec les mêmes noms
    allumer() {
      if (pose && pose.v === $("#veillee") && pose.v) return placer();      // déjà là (on le voyait par l'entrée de la tente) : il continue
      pose?.obs.disconnect();
      assis = null;
      $("#place-feu").innerHTML = `<div id="tentes"></div><div id="cercle"></div><div id="forge"></div><a class="feu-majordome" href="#/fil/${encodeURIComponent("prive:majordome")}" aria-label="Flamou"><svg class="feu" id="feu" viewBox="16 6 68 92" aria-hidden="true">${FOYER}</svg></a>`;
      pose = { v: $("#veillee"), scene: "", tentes: "", cercle: "", decor: "", geom: null, obs: new ResizeObserver(() => placer()) };
      brancherDeplacement($("#place-feu"));
      pose.obs.observe($("#veillee"));
      pose.obs.observe($("#place-feu"));      // la bande de tentes ou une carte de plus lui prend de la hauteur
      placer();
      demarrerVieCamp();
    },
    // Un état a changé, un message est arrivé : les noms, les tentes et les places suivent (une fois par image au plus).
    poser() { if (pose && $("#veillee")) placer(); },
    evenement: (d) => { FORGE.evenement(d); evenementFeu(d); },      // les outils du Forgeron et l'état de l'équipe (app.js)      // tout de suite (l'établi cadre ensuite la vue lointaine)
    suivre() {
      if (attendu || !$("#veillee")) return;
      attendu = requestAnimationFrame(() => { attendu = 0; placer(); });
    },
  };

}
