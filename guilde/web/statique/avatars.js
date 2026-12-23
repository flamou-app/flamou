import { t } from "/s/i18n.js";
// Avatars des agents : une forme géométrique d'une couleur unie, avec deux yeux qui montrent l'état
// (repos, réfléchit, attend l'utilisateur, en file, pause, dort).
// Sans choix de l'utilisateur, la forme et la couleur sont tirées de l'identifiant de l'agent (toujours les mêmes) ;
// la couleur vient d'une palette restreinte, un peu adoucie pour reposer l'œil. L'utilisateur les change dans l'application (page de l'agent › Personnaliser) :
// la fiche garde alors « perso: true ». Les noms des formes doivent rester ceux de guilde/fiches.py (FORMES).
// En 3D (avatars3d.js), la même forme est gonflée en volume et les yeux peints dessus ; ce SVG reste le repli 2D
// (pas de WebGL, contexte perdu, réglage coupé) et porte toujours les décors d'état (bulles, pause, zzz…).

export const DESSINS = {
  rond: '<circle cx="50" cy="52" r="40"/>',
  carre: '<rect x="12" y="14" width="76" height="76" rx="24"/>',
  pilule: '<rect x="20" y="8" width="60" height="88" rx="30"/>',
  goutte: '<path d="M14 20 Q14 10 26 12 L84 34 Q94 40 86 50 L40 90 Q30 98 22 88 Q12 70 14 20Z"/>',
  triangle: '<path d="M50 10 Q56 10 60 17 L92 76 Q96 88 84 88 L16 88 Q4 88 8 76 L40 17 Q44 10 50 10Z"/>',
  losange: '<path d="M50 6 Q54 6 58 10 L90 44 Q96 50 90 56 L58 90 Q50 98 42 90 L10 56 Q4 50 10 44 L42 10 Q46 6 50 6Z"/>',
  hexagone: '<path d="M50 6 L88 28 Q92 30 92 35 L92 69 Q92 74 88 76 L50 98 L12 76 Q8 74 8 69 L8 35 Q8 30 12 28Z"/>',
  etoile: '<path d="M50 6 L60 30 L86 22 L74 46 L94 62 L68 66 L66 92 L50 74 L34 92 L32 66 L6 62 L26 46 L14 22 L40 30Z" stroke-linejoin="round" stroke-width="10"/>',
  nuage: '<path d="M28 88 Q8 88 8 70 Q8 54 24 52 Q22 30 42 26 Q60 22 66 38 Q88 34 92 56 Q96 86 72 88Z"/>',
  engrenage: '<path d="M44 6 h12 l3 12 a34 34 0 0 1 9 4 l11 -6 8 8 -6 11 a34 34 0 0 1 4 9 l12 3 v12 l-12 3 a34 34 0 0 1 -4 9 l6 11 -8 8 -11 -6 a34 34 0 0 1 -9 4 l-3 12 h-12 l-3 -12 a34 34 0 0 1 -9 -4 l-11 6 -8 -8 6 -11 a34 34 0 0 1 -4 -9 l-12 -3 v-12 l12 -3 a34 34 0 0 1 4 -9 l-6 -11 8 -8 11 6 a34 34 0 0 1 9 -4Z"/>',
  vague: '<path d="M10 40 Q10 14 36 16 Q50 18 56 10 Q70 0 84 14 Q96 28 88 46 Q84 56 90 66 Q96 90 70 92 Q54 94 46 86 Q34 96 18 88 Q4 78 12 62 Q16 52 10 40Z"/>',
  capsule: '<rect x="6" y="24" width="88" height="58" rx="29"/>',
  coussin: '<path d="M50 9 Q91 9 91 50 Q91 91 50 91 Q9 91 9 50 Q9 9 50 9Z"/>',
  dome: '<path d="M8 82 Q8 16 50 16 Q92 16 92 82 Q92 90 84 90 H16 Q8 90 8 82Z"/>',
  larme: '<path d="M50 5 Q87 44 87 61 A37 33 0 0 1 13 61 Q13 44 50 5Z"/>',
  pentagone: '<path d="M50 9 L91 39 L75 88 H25 L9 39Z" stroke-linejoin="round" stroke-width="10"/>',
  octogone: '<path d="M34 10 H66 L90 34 V66 L66 90 H34 L10 66 V34Z" stroke-linejoin="round" stroke-width="8"/>',
  bouclier: '<path d="M50 7 L87 19 Q89 60 50 93 Q11 60 13 19Z" stroke-linejoin="round" stroke-width="7"/>',
  haricot: '<path d="M30 14 Q52 8 62 26 Q70 38 84 40 Q97 44 92 64 Q86 92 52 90 Q15 88 10 60 Q6 26 30 14Z"/>',
  trefle: '<circle cx="34" cy="35" r="21"/><circle cx="66" cy="35" r="21"/><circle cx="34" cy="67" r="21"/><circle cx="66" cy="67" r="21"/><rect x="30" y="30" width="40" height="42"/>',
  croix: '<path d="M38 7 H62 Q68 7 68 13 V32 H87 Q93 32 93 38 V64 Q93 70 87 70 H68 V87 Q68 93 62 93 H38 Q32 93 32 87 V70 H13 Q7 70 7 64 V38 Q7 32 13 32 H32 V13 Q32 7 38 7Z"/>',
  scintille: '<path d="M50 4 Q61 39 96 50 Q61 61 50 96 Q39 61 4 50 Q39 39 50 4Z"/>',
  festonne: festons(12, 44, 36),
  tesseract: '<rect x="13" y="15" width="74" height="74" rx="22"/><rect x="28" y="30" width="44" height="44" rx="13" fill="none" stroke="rgba(255,255,255,.28)" stroke-width="3"/>',
  cellules16: '<path d="M50 8 Q57 8 62 15 L88 45 Q93 52 88 59 L62 89 Q57 96 50 96 Q43 96 38 89 L12 59 Q7 52 12 45 L38 15 Q43 8 50 8Z"/>',
  cellules24: '<path d="M35 11 H65 Q72 11 76 17 L89 36 Q93 43 93 52 Q93 61 89 68 L76 87 Q72 93 65 93 H35 Q28 93 24 87 L11 68 Q7 61 7 52 Q7 43 11 36 L24 17 Q28 11 35 11Z"/>',
  glome: '<path d="M26 84 Q10 82 10 64 Q10 48 22 44 Q18 22 40 16 Q58 10 68 24 Q88 22 91 44 Q95 66 78 78 Q70 92 48 90 Q34 90 26 84Z"/>',
  cellules5: '<path d="M50 9 Q59 9 65 19 L89 68 Q94 82 81 86 Q66 91 50 91 Q34 91 19 86 Q6 82 11 68 L35 19 Q41 9 50 9Z"/>',
  duocylindre: '<rect x="12" y="16" width="76" height="72" rx="30"/>',
  clifford: '<path d="M50 10 A42 42 0 1 1 49.9 10 Z M50 37 A15 15 0 1 0 50.1 37 Z" fill-rule="evenodd"/>',
  etoile4d: '<path d="M50 8 Q58 8 61 22 Q70 28 84 26 Q94 26 91 36 Q84 48 80 56 Q86 70 84 82 Q82 92 70 88 Q58 82 50 78 Q42 82 30 88 Q18 92 16 82 Q14 70 20 56 Q16 48 9 36 Q6 26 16 26 Q30 28 39 22 Q42 8 50 8Z"/>',
  spheretore: '<ellipse cx="50" cy="52" rx="43" ry="37"/>',
  berlingot4d: '<path d="M50 10 Q66 12 78 26 Q92 44 86 66 Q80 86 58 90 Q36 94 20 80 Q6 66 12 42 Q18 20 36 12 Q44 10 50 10Z"/>',
  hypergoutte: '<path d="M50 7 Q60 18 72 34 Q88 54 84 72 Q80 92 50 92 Q20 92 16 72 Q12 54 28 34 Q40 18 50 7Z"/>',
  haricot4d: '<path d="M24 22 Q40 12 54 26 Q64 34 78 26 Q92 22 92 44 Q92 78 64 88 Q36 96 16 74 Q4 52 12 34 Q16 26 24 22Z"/>',
  baie120: festons(10, 43, 37),
  klein: '<path d="M50 10 Q76 10 86 32 Q94 52 84 74 Q74 92 50 92 Q26 92 16 74 Q6 54 16 32 Q24 14 42 11 Q46 10 50 10Z"/>',
};

// Cercle festonné (n bosses) : calculé une fois au chargement.
function festons(n, r1, r2) {
  let d = "";
  for (let i = 0; i < n; i++) {
    const a = (i / n) * 2 * Math.PI, b = ((i + 0.5) / n) * 2 * Math.PI, c = ((i + 1) / n) * 2 * Math.PI;
    const p = (r, t) => `${(50 + r * Math.cos(t)).toFixed(1)} ${(52 + r * Math.sin(t)).toFixed(1)}`;
    d += `${i ? "" : "M" + p(r2, a)} Q${p(r1 + 10, b)} ${p(r2, c)}`;
  }
  return `<path d="${d}Z"/>`;
}

// Les formes ne remplissent pas leur dessin de la même façon : dans la même boîte, la capsule est basse (58 de haut)
// et large, l'hexagone haut (92). Pour qu'elles aient à peu près la même présence, chaque forme a son
// facteur, la moyenne géométrique de deux corrections : celle qui égalise la surface dessinée et celle qui égalise la
// hauteur, toutes deux par rapport au rond. Il s'applique autour du centre du dessin (50, 52), en 2D comme en relief
// (avatars3d.js), aux yeux et aux atours avec leur forme. Le feu de Flamou (majordome) n'est pas concerné.
export const ECHELLES = { rond: 1, carre: 1.013, pilule: 0.979, goutte: 1.047, triangle: 1.059, losange: 0.987,
  hexagone: 0.904, etoile: 0.966, nuage: 1.187, engrenage: 0.905, vague: 0.922, capsule: 1.215,
  coussin: 0.961, dome: 1.027, larme: 0.979, pentagone: 0.976, octogone: 0.949, bouclier: 0.962, haricot: 1.024,
  trefle: 1.05, croix: 0.966, scintille: 1.076, festonne: 0.949,
  tesseract: 1.01, cellules16: 0.98, cellules24: 0.97, glome: 1.02, cellules5: 1.03, duocylindre: 1.02, clifford: 0.99,
  etoile4d: 1.04, spheretore: 1.12, berlingot4d: 0.93, hypergoutte: 1.03, haricot4d: 1.12, baie120: 0.98, klein: 1.03 };

export const FORMES = { rond: "Rond", carre: "Carré", pilule: "Pilule", capsule: "Capsule", coussin: "Coussin", dome: "Dôme",
  goutte: "Goutte", larme: "Larme", triangle: "Triangle", losange: "Losange", pentagone: "Pentagone", hexagone: "Hexagone",
  octogone: "Octogone", bouclier: "Bouclier", haricot: "Haricot", nuage: "Nuage", vague: "Vague", trefle: "Trèfle", croix: "Croix",
  etoile: "Étoile", scintille: "Scintille", festonne: "Festonné", engrenage: "Engrenage",
  tesseract: "Tesseract", cellules16: "16-cellules", cellules24: "24-cellules", glome: "Glome", cellules5: "5-cellules",
  duocylindre: "Duocylindre", clifford: "Tore de Clifford", etoile4d: "Étoile 4D", spheretore: "Sphère-tore",
  berlingot4d: "Berlingot 4D", hypergoutte: "Hyper-goutte", haricot4d: "Haricot 4D", baie120: "Baie 120-cellules",
  klein: "Boucle de Klein" };
// Couleurs franches et lumineuses : elles ressortent sur le fond sombre.
export const PALETTE = ["#3DB5AA", "#32B562", "#9FD447", "#E3BE2C", "#DE9822", "#EA7441", "#ED7F8F", "#D64A5C",
  "#E77FB5", "#C090F0", "#8D96EC", "#4E86E3", "#4BB6E5", "#F1F1F1"];
export const YEUX = { ovales: "Ovales", ronds: "Ronds", grands: "Grands", points: "Points", ecartes: "Écartés", serres: "Serrés" };

function hachage(s) {
  let h = 2166136261;
  for (const c of String(s)) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return h >>> 0;
}

// Les formes 4D se choisissent seulement à la main : le tirage automatique pioche parmi les formes classiques.
export const FORMES_4D = new Set(["tesseract", "cellules16", "cellules24", "glome", "cellules5", "duocylindre", "clifford",
  "etoile4d", "spheretore", "berlingot4d", "hypergoutte", "haricot4d", "baie120", "klein"]);
const TIRAGE = Object.keys(DESSINS).filter((f) => !FORMES_4D.has(f));

// La forme et la couleur d'un agent : son choix s'il en a fait un, sinon un tirage fixe d'après son identifiant.
export function apparence(agent) {
  const a = (agent && agent.avatar) || {}, h = hachage((agent && agent.id) || "x"), noms = TIRAGE, yeux = Object.keys(YEUX);
  return {
    forme: a.perso && DESSINS[a.forme] ? a.forme : noms[h % noms.length],
    couleur: a.perso && /^#[0-9a-f]{6}$/i.test(a.couleur || "") ? a.couleur : PALETTE[(h >>> 8) % PALETTE.length],
    yeux: a.perso && YEUX[a.yeux] ? a.yeux : yeux[(h >>> 16) % yeux.length],
  };
}

// Tous les décors sont dans le dessin ; la classe av-<état> choisit ce qui se voit et comment ça bouge
// (app.css). Changer d'état ne redessine rien : la classe change et les yeux glissent vers leur nouvelle pose.
const FORMES_YEUX = {
  ovales: (x) => `<ellipse cx="${x}" cy="52" rx="5" ry="8.5" fill="#111"/>`,
  ronds: (x) => `<circle cx="${x}" cy="52" r="6" fill="#111"/>`,
  grands: (x) => `<ellipse cx="${x}" cy="51" rx="6.5" ry="10" fill="#111"/><circle cx="${x + 2.2}" cy="47" r="2.2" fill="#fff"/>`,
  points: (x) => `<circle cx="${x}" cy="53" r="3.8" fill="#111"/>`,
  ecartes: (x) => `<ellipse cx="${x}" cy="52" rx="4.6" ry="7.5" fill="#111"/>`,
  serres: (x) => `<ellipse cx="${x}" cy="52" rx="4.2" ry="9" fill="#111"/>`,
};
const ECARTS = { ovales: [40, 60], ronds: [39, 61], grands: [39, 61], points: [38, 62], ecartes: [33, 67], serres: [44, 56] };
const dessinerYeux = (style) => '<g class="regard">' + ECARTS[style].map((x) =>
  `<g class="oeil"><g class="paupiere">${FORMES_YEUX[style](x)}</g></g>`).join("") + "</g>";
const DECORS = '<g class="deco d-reflexion"><circle class="b1" cx="73" cy="25" r="2.6"/><circle class="b2" cx="79.5" cy="17.5" r="3.8"/><g class="nuage"><path d="M82 13.5a5 5 0 0 1 4.6-6.6a6 6 0 0 1 10.4 0.6a4.6 4.6 0 0 1 1.4 8.8a5 5 0 0 1-6.6 2.4a5.4 5.4 0 0 1-7.6-0.6a4.2 4.2 0 0 1-2.2-4.6z"/><path d="M86 8.6a4 4 0 0 1 4.4-1.4" stroke="#fff" stroke-width="1.4" opacity=".7" fill="none" stroke-linecap="round"/><circle cx="86.5" cy="13" r="1.1" fill="#6E6A80"/><circle cx="90.5" cy="13" r="1.1" fill="#6E6A80"/><circle cx="94.5" cy="13" r="1.1" fill="#6E6A80"/></g></g>'
  + '<g class="deco d-file"><g class="horloge"><circle cx="86" cy="14" r="10.5" fill="#F2A65A"/><circle cx="86" cy="14" r="8.3" fill="#FFF6E4"/><path d="M86 6.8v1.8M86 19.4v1.8M78.8 14h1.8M91.4 14h1.8" stroke="#C98B5A" stroke-width="1.3" stroke-linecap="round"/><path d="M84 4.6a6 3 0 0 1 4 0" stroke="#fff" stroke-width="1.2" opacity=".55" fill="none" stroke-linecap="round"/><line class="aig-h" x1="86" y1="14" x2="86" y2="9.6" stroke="#4A3F3A" stroke-width="1.9" stroke-linecap="round"/><line class="aig-m" x1="86" y1="14" x2="86" y2="7.6" stroke="#4A3F3A" stroke-width="1.3" stroke-linecap="round"/><circle cx="86" cy="14" r="1.4" fill="#E07A5F"/></g></g>'
  + '<g class="deco d-ecriture"><rect class="feuille" x="76" y="56" width="26" height="32" rx="4" transform="rotate(8 89 72)"/>'
  + '<g transform="rotate(8 89 72)"><rect class="l" x="81" y="63" width="16" height="3.2" rx="1.6"/><rect class="l" x="81" y="70" width="12" height="3.2" rx="1.6"/>'
  + '<rect class="l" x="81" y="77" width="14" height="3.2" rx="1.6"/></g></g>'
  + '<g class="deco d-outil"><path d="M86 4 h4 l1 4 3 1.5 3.5-2 3 3-2 3.5 1.5 3 4 1 v4 l-4 1-1.5 3 2 3.5-3 3-3.5-2-3 1.5-1 4 h-4 l-1-4-3-1.5-3.5 2-3-3 2-3.5-1.5-3-4-1 v-4 l4-1 1.5-3-2-3.5 3-3 3.5 2 3-1.5z M88 14 a4 4 0 1 0 0.1 0z" fill-rule="evenodd"/></g>'
  + '<g class="deco d-alerte"><circle cx="88" cy="14" r="11"/><rect x="86.3" y="7" width="3.4" height="9" rx="1.7" fill="#111"/><circle cx="88" cy="20.5" r="1.9" fill="#111"/></g>'
  + '<g class="deco d-range"><ellipse class="lueur-cerveau" cx="50" cy="23" rx="26" ry="15" fill="#FFE4A8"/><g transform="translate(50 23) scale(1.18) translate(-50 -24)"><g class="cerveau"><path d="M50 13.5C47 10.5 42 10.6 39.5 12.6C36 11.6 32.4 13.8 32 17.4C28.8 18.6 28 22.6 30 25.2C29.2 28.8 32 32 35.6 31.8C37.6 34.8 42.6 35.4 45.6 33.4C47.4 34.2 49 33.6 50 32.4C51 33.6 52.6 34.2 54.4 33.4C57.4 35.4 62.4 34.8 64.4 31.8C68 32 70.8 28.8 70 25.2C72 22.6 71.2 18.6 68 17.4C67.6 13.8 64 11.6 60.5 12.6C58 10.6 53 10.5 50 13.5Z" fill="#F6B7C4"/><path d="M50 14.5V31.5" stroke="#D98398" stroke-width="1.6" stroke-linecap="round"/><path d="M37 19.5C34.6 21.4 35.4 25 38.6 25.2M43.6 15.8C41 17.6 41.8 20.6 44.6 20.8M41.6 28.6C43.2 27 45.6 27.4 46.4 29M63 19.5C65.4 21.4 64.6 25 61.4 25.2M56.4 15.8C59 17.6 58.2 20.6 55.4 20.8M58.4 28.6C56.8 27 54.4 27.4 53.6 29" stroke="#D98398" stroke-width="1.5" fill="none" stroke-linecap="round"/><path d="M35.4 16.4C38 14 42 13.6 44.6 14.6M55.4 14.6C58 13.6 62 14 64.6 16.4" stroke="#FFF4F6" stroke-width="1.6" opacity=".6" fill="none" stroke-linecap="round"/></g></g><g class="livre l1"><rect x="41.5" y="17.5" width="17" height="13" rx="2.4" fill="#E8A855"/><rect x="41.5" y="17.5" width="3.6" height="13" rx="1.6" fill="#000" opacity=".2"/><rect x="45.6" y="19.2" width="11.4" height="9.6" rx="1.3" fill="#FFF6E4"/><path d="M51.3 19.6V28.4" stroke="#E6D3B3" stroke-width=".9"/><path d="M47 22.3H50M47 25H49.6M52.6 22.3H55.6M52.6 25H55" stroke="#BFA98A" stroke-width=".8" stroke-linecap="round"/><path d="M54.2 17.5V22.2L55.3 21.2L56.4 22.2V17.5Z" fill="#F4D58A"/></g><g class="livre l2"><rect x="41.5" y="17.5" width="17" height="13" rx="2.4" fill="#68B894"/><rect x="41.5" y="17.5" width="3.6" height="13" rx="1.6" fill="#000" opacity=".2"/><rect x="45.6" y="19.2" width="11.4" height="9.6" rx="1.3" fill="#FFF6E4"/><path d="M51.3 19.6V28.4" stroke="#E6D3B3" stroke-width=".9"/><path d="M47 22.3H50M47 25H49.6M52.6 22.3H55.6M52.6 25H55" stroke="#BFA98A" stroke-width=".8" stroke-linecap="round"/><path d="M54.2 17.5V22.2L55.3 21.2L56.4 22.2V17.5Z" fill="#F4D58A"/></g><g class="livre l3"><rect x="41.5" y="17.5" width="17" height="13" rx="2.4" fill="#6DA8DF"/><rect x="41.5" y="17.5" width="3.6" height="13" rx="1.6" fill="#000" opacity=".2"/><rect x="45.6" y="19.2" width="11.4" height="9.6" rx="1.3" fill="#FFF6E4"/><path d="M51.3 19.6V28.4" stroke="#E6D3B3" stroke-width=".9"/><path d="M47 22.3H50M47 25H49.6M52.6 22.3H55.6M52.6 25H55" stroke="#BFA98A" stroke-width=".8" stroke-linecap="round"/><path d="M54.2 17.5V22.2L55.3 21.2L56.4 22.2V17.5Z" fill="#F4D58A"/></g></g>'
  + '<g class="deco d-pause"><rect x="80" y="4" width="5" height="16" rx="1.5"/><rect x="89" y="4" width="5" height="16" rx="1.5"/></g>'
  + '<g class="deco d-zzz"><text x="74" y="22" font-size="15" font-weight="700">z</text><text x="86" y="11" font-size="11" font-weight="700">z</text></g>';

// Les atours d'un rôle, par-dessus l'avatar (en 2D comme en 3D, à côté des décors) : le Forgeron porte un tablier de cuir
// et ses lunettes de forge relevées sur le front (dans leur groupe .lunettes, que forge.js fait glisser
// sur ses yeux pendant une vraie création). Aplats seulement : un même dessin peut se répéter dans la page.
const ATOURS = {
  forgeron: '<g class="atours"><path d="M27 64Q22 52 16 40M73 64Q78 52 84 40" stroke="#8A5238" stroke-width="3.4" fill="none" stroke-linecap="round"/>'
    + '<path d="M25 63Q50 67 75 63L79 92Q50 98 21 92Z" fill="#A8673F"/><path d="M22.4 84Q50 89 77.7 84L79 92Q50 98 21 92Z" fill="#8A5238"/>'
    + '<path d="M27 66.6Q50 70.4 73 66.6" stroke="#E0B48A" stroke-width="1.1" stroke-dasharray="2 2.2" fill="none"/><path d="M41 72H59V81Q50 83 41 81Z" fill="#8A5238"/>'
    + '<rect x="47" y="69" width="2.6" height="9" rx="1.2" fill="#8C93AD"/>'
    + '<g class="lunettes"><rect class="pont-lunettes" x="23" y="19.5" width="54" height="18.2" rx="9" fill="#2E5A6B"/><path d="M15 34Q50 24 85 34" stroke="#2B2F42" stroke-width="3" fill="none"/><circle cx="38" cy="28.6" r="8.6" fill="#4A4F66"/><circle cx="38" cy="28.6" r="6" fill="#2E5A6B"/>'
    + '<circle cx="62" cy="28.6" r="8.6" fill="#4A4F66"/><circle cx="62" cy="28.6" r="6" fill="#2E5A6B"/><path d="M46 28.6h8" stroke="#4A4F66" stroke-width="2.6"/>'
    + '<path d="M34.5 26a4 4 0 0 1 5 -2M58.5 26a4 4 0 0 1 5 -2" stroke="#fff" stroke-width="1.4" opacity=".55" fill="none" stroke-linecap="round"/></g>'
    + '<ellipse cx="72" cy="58" rx="5" ry="2.6" fill="#1A1826" opacity=".25"/></g>',
};

export const ETATS = { repos: "disponible", reflechit: "réfléchit", ecrit: "écrit", navigue: "navigue sur le web",
  attend: "attend ta réponse", en_file: "a du travail en attente", range: "range sa mémoire", pause: "en pause", dort: "désactivé" };

export function avatar(agent, activite = "repos", taille = 40) {
  const { forme, couleur, yeux } = apparence(agent);
  const titre = (agent && agent.nom ? agent.nom + " : " : "") + t("avatars.etat." + activite, ETATS[activite] || activite);
  const id = (agent && agent.id) || "";
  // Chaque agent a son propre rythme : ils ne clignent pas tous des yeux en même temps.
  const decalage = -(hachage(id || "x") % 5000);
  // L'enveloppe porte l'état (classe av-<état>) et l'apparence (data-*) : avatars3d.js y glisse son dessin en relief
  // sous le SVG, qui garde alors ses décors (bulles, pause, zzz…) ; sans 3D, le SVG seul reste l'avatar 2D d'avant.
  // Le Majordome, c'est le feu : son avatar, partout où il se dessine, est le vrai feu du campement (flamou-avatar.svg :
  // la flamme et son visage sur les bûches réalistes et leurs galets), pas le logo (symbole.svg) aux bûches simplifiées. Pas de relief :
  // avatars3d.js ne prend que les .avatar[data-av-forme]. Ses décors d'état (bulles, pause, zzz…) restent les mêmes.
  if (id === "majordome" || id === "majordome~g") return `<span class="avatar feu-avatar av-${activite}" data-agent="${id}"
    style="--d:${decalage}ms;width:${taille}px;height:${taille}px" role="img" aria-label="${titre}" title="${titre}">
    <img src="/s/flamou-avatar.svg" alt=""><svg width="${taille}" height="${taille}" viewBox="0 0 100 100" aria-hidden="true">${DECORS}</svg></span>`;
  return `<span class="avatar av-${activite} y-${yeux}" data-agent="${id}" data-av-forme="${forme}" data-av-couleur="${couleur}" data-av-yeux="${yeux}"
    style="--c:${couleur};--d:${decalage}ms;width:${taille}px;height:${taille}px" role="img" aria-label="${titre}" title="${titre}">
    <svg width="${taille}" height="${taille}" viewBox="0 0 100 100" aria-hidden="true">
    <g class="gabarit"${ECHELLES[forme] !== 1 ? ` transform="translate(50 52) scale(${ECHELLES[forme]}) translate(-50 -52)"` : ""}><g class="perso"><g class="forme" fill="${couleur}" stroke="${couleur}">${DESSINS[forme]}</g>${dessinerYeux(yeux)}</g>${ATOURS[agent?.role] || ""}</g>${DECORS}</svg></span>`;
}

// Change l'état de tous les avatars visibles d'un agent, sans les redessiner (les yeux glissent d'une pose à l'autre ;
// en 3D, avatars3d.js voit la nouvelle classe à l'image suivante).
export function changerEtat(id, activite) {
  document.querySelectorAll(`.avatar[data-agent="${CSS.escape(id)}"]`).forEach((el) => {
    el.className = el.className.replace(/\bav-\S+/, `av-${activite}`);
    const txt = el.getAttribute("title") || "";
    const titre = (txt.includes(" : ") ? txt.split(" : ")[0] + " : " : "") + t("avatars.etat." + activite, ETATS[activite] || activite);
    el.setAttribute("title", titre); el.setAttribute("aria-label", titre);
  });
}

export function avatarUtilisateur(nom, taille = 32) {
  const n = String(nom || "").replace(/[&<>"]/g, ""), initiale = [...n][0]?.toUpperCase() || "•";
  return `<svg class="avatar" width="${taille}" height="${taille}" viewBox="0 0 100 100" aria-label="${n || t("nav.toi", "Toi")}">
    <circle cx="50" cy="50" r="46" fill="#1E2438"/><text x="50" y="64" text-anchor="middle" font-size="40" font-weight="700" fill="#FFB03A">${initiale}</text></svg>`;
}

export const nomForme = (k) => t("avatars.forme." + k, FORMES[k] || k);
export const nomYeux = (k) => t("avatars.yeux." + k, YEUX[k] || k);
export const nomEtat = (k) => t("avatars.etat." + k, ETATS[k] || k);
