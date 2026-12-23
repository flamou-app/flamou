// L'intérieur d'une tente scoute, la nuit : toile, perches, tapis, matériel, et l'entrée ouverte sur le campement.
// C'est le décor de l'établi (etabli.js), dessiné d'un bloc et immobile : ce qui bouge est posé par-dessus.
// Et la sortie : quand on rentre au campement, on traverse la tente jusqu'au feu (quitter, en bas).
// Tout est en unités depuis le milieu du bord arrière de la table (0, 0) ; k donne les pixels par unité.
// La toile fuit vers un point de l'entrée : les lés, les coutures et le sol en rayonnent, quelle que soit la fenêtre.
import { FLAMME_NUE } from "/s/campement.js";

const FUITE = [0, -102], LARGE = 690, SOL = 58, LAMPE = [125, -52];
const LOIN = 12;      // jusqu'où la tente avance vers nous : bien au-delà des bords de la fenêtre
const n = (x) => (+x).toFixed(1), pt = (p) => n(p[0]) + " " + n(p[1]);
const pres = ([x, y], c) => [FUITE[0] + (x - FUITE[0]) * c, FUITE[1] + (y - FUITE[1]) * c];

// Où l'on voit le feu de camp, par l'entrée : [x, y (sa base), taille]. Le vrai campement s'y place derrière la toile (etabli.js).
export const FEU_LOIN = [0, -88, 68];
// La perche de droite (ou de gauche) à une hauteur donnée : on y attache la guirlande.
export const perche = (y, faite) => LARGE * (y - faite) / (SOL - faite);

// Une bande sombre aux bords doux, sans filtre : quatre traits superposés, du plus large au plus fin, dont les opacités
// s'additionnent en une rampe proche d'un flou gaussien d'écart f (et au milieu, exactement l'opacité voulue). Un feGaussianBlur
// se repeignait à chaque échelle de la traversée, sur toute la toile : c'est lui qui faisait saccader le téléphone.
function bande(d, couleur, l, op, f) {
  const traits = [[1.5, 0.16], [0.5, 0.34], [-0.5, 0.34], [-1.5, 0.16]].map(([o, p]) => [l + 2 * o * f, p]).filter(([w]) => w >= 0.5), somme = traits.reduce((s, [, p]) => s + p, 0);
  return traits.map(([w, p]) => `<path d="${d}" stroke="${couleur}" stroke-width="${n(w)}" fill="none" opacity="${(1 - (1 - op) ** (p / somme)).toFixed(3)}"/>`).join("");
}

const bois = (a, b, l) => `<path d="M${pt(a)}L${pt(b)}" stroke="#5A3826" stroke-width="${l}" stroke-linecap="round"/><path d="M${n(a[0] - l * 0.16)} ${n(a[1])}L${n(b[0] - l * 0.16)} ${n(b[1])}" stroke="#A9653D" stroke-width="${n(l * 0.5)}" stroke-linecap="round"/>`;

function toile(faite, k) {
  const bord = (t, s) => [s * LARGE * t, faite + (SOL - faite) * t], plans = [1, 1.28, 1.7, 2.35, 3.6, 6, LOIN];
  let pans = "", coutures = "";
  for (const s of [-1, 1]) {
    for (let i = 0; i < plans.length - 1; i++) {
      const [c, d] = [plans[i], plans[i + 1]], a = pres(bord(0, s), c), b = pres(bord(1, s), c), m = (c + d) / 2, creux = pres(bord(0.5, s), m);
      pans += `<path d="M${pt(a)}L${pt(b)}L${pt(pres(bord(1, s), d))}L${pt(pres(bord(0, s), d))}Z" fill="${i % 2 ? "#3C5E40" : "#426647"}"/>
        ${bande(`M${pt(pres(bord(0.04, s), m))}Q${n(creux[0] + s * 26)} ${n(creux[1] - 20)} ${pt(pres(bord(1, s), m))}`, "#20382A", 30 * m, 0.2, 14 * k)}`;
      if (i) coutures += `<path d="M${pt(a)}L${pt(b)}" stroke="#24402D" stroke-width="${n(3 * c)}" fill="none"/><path d="M${n(a[0] + 5 * c)} ${n(a[1])}L${n(b[0] + 5 * c)} ${n(b[1])}" stroke="#7C9A6A" stroke-width="1.3" stroke-dasharray="7 6" fill="none" opacity=".4"/>`;
    }
    for (const t of [0.36, 0.7]) coutures += `<path d="M${pt(bord(t, s))}L${pt(pres(bord(t, s), LOIN))}" stroke="#24402D" stroke-width="2" opacity=".55"/>`;
  }
  let plisG = "", plisD = "";
  for (const x of [-520, -330, 350, 540]) (x < 0 ? (v) => { plisG += v; } : (v) => { plisD += v; })(bande(`M0 ${n(faite)}Q${x * 0.42} ${n(faite / 2)} ${x} ${SOL}`, "#1F3727", 26, 0.26, 14 * k));
  const sol = [-1, 1].map((s) => bord(1, s));
  return { pans: `<rect x="-6000" y="-6000" width="12000" height="12000" fill="#2B4632"/>${pans}${coutures}<g class="toile-porte gauche"><path d="M0 ${n(faite)}L${-LARGE} ${SOL}L0 ${SOL}Z" fill="#486E49"/>${plisG}</g><g class="toile-porte droit"><path d="M0 ${n(faite)}L${LARGE} ${SOL}L0 ${SOL}Z" fill="#486E49"/>${plisD}</g>
      <path d="M${pt(sol[0])}L${pt(sol[1])}L${pt(pres(sol[1], LOIN))}L${pt(pres(sol[0], LOIN))}Z" fill="url(#t-sol)"/>
      ${[-0.8, -0.4, 0, 0.4, 0.8].map((x) => `<path d="M${x * LARGE} ${SOL}L${pt(pres([x * LARGE, SOL], LOIN))}" stroke="#2E2422" stroke-width="3" opacity=".6"/>`).join("")}`,
    perches: bois(pres([0, faite], 1.2), [0, faite], 15) + bois(bord(-0.02, -1), bord(1, -1), 19) + bois(bord(-0.02, 1), bord(1, 1), 19) };
}

// L'entrée : sa pointe monte ou descend avec la place libre, ses pans restent noués à la même hauteur.
const etirer = (haut) => (y) => (y < -118 ? -118 - (-118 - y) * (-118 - haut) / 280 : y);
const contour = (Y) => `M0 ${n(Y(-398))}C-34 ${n(Y(-318))} -182 ${n(Y(-232))} -214 -118C-214 -62 -228 8 -240 60L240 60C228 8 214 -62 214 -118C182 ${n(Y(-232))} 34 ${n(Y(-318))} 0 ${n(Y(-398))}Z`;

function rabat(s, Y) {
  const p = (x, y) => n(s * x) + " " + n(Y(y)), l = (...q) => "M" + p(...q[0]) + "C" + q.slice(1).map((c) => p(...c)).join(" ");
  return `<path d="${l([0, -398], [34, -318], [182, -232], [214, -118])}L${p(266, -114)}C${p(256, -226)} ${p(94, -332)} ${p(0, -398)}Z" fill="#567F52"/>
    <path d="${l([7, -384], [52, -318], [212, -234], [238, -118])}" stroke="#34553A" stroke-width="5" fill="none"/><path d="${l([11, -386], [70, -328], [238, -232], [254, -118])}" stroke="#7FA56F" stroke-width="3" fill="none" opacity=".6"/>
    <path d="${l([214, -118], [212, -62], [228, 8], [240, 60])}L${p(332, 60)}C${p(310, -12)} ${p(278, -62)} ${p(266, -114)}Z" fill="#4E774C"/><path d="M${p(230, -108)}Q${p(238, -22)} ${p(266, 58)}M${p(250, -108)}Q${p(264, -22)} ${p(304, 58)}" stroke="#34553A" stroke-width="5" fill="none"/>
    <path d="M${p(208, -122)}Q${p(240, -104)} ${p(272, -120)}" stroke="#E2C79A" stroke-width="8" fill="none" stroke-linecap="round"/><path d="M${p(240, -112)}q${s * 5} 16 ${s * 2} 30M${p(244, -112)}q${s * 14} 12 ${s * 16} 24" stroke="#E2C79A" stroke-width="4" fill="none" stroke-linecap="round"/>`;
}

const TAPIS = `<path d="M-408 80H408L550 280H-550Z" fill="#7A3230"/><path d="M-408 80H408L414 88H-414ZM-540 266H540L550 280H-550Z" fill="#E2B36B"/><path d="M-428 108H428L440 126H-440ZM-510 224H510L526 248H-526Z" fill="#B5533E"/>
  ${Array.from({ length: 19 }, (_, i) => `<path d="M${n((i * 53.3 - 480) * 0.93)} 168l17-15 17 15-17 15z" fill="#E2B36B" opacity=".75"/>`).join("")}${Array.from({ length: 34 }, (_, i) => `<path d="M${i * 33 - 544} 280l-2 9" stroke="#E2B36B" stroke-width="3" stroke-linecap="round"/>`).join("")}`;
const SAC = `<ellipse cx="56" cy="152" rx="74" ry="11" fill="#000" opacity=".35"/><rect x="-6" y="4" width="124" height="34" rx="17" fill="#C9743B"/><path d="M18 5v32M94 5v32" stroke="#6E3B22" stroke-width="6"/><ellipse cx="114" cy="21" rx="7" ry="16" fill="#8C4A28"/>
  <path d="M8 46Q8 34 24 34H88Q104 34 104 46V132Q104 150 88 150H24Q8 150 8 132Z" fill="#8A5238"/><path d="M8 46Q8 34 24 34H88Q104 34 104 46V80Q56 100 8 80Z" fill="#A9653D"/><path d="M34 40V112M78 40V112" stroke="#E2C79A" stroke-width="6"/><rect x="28" y="98" width="13" height="13" rx="3" fill="#FFD27A"/><rect x="72" y="98" width="13" height="13" rx="3" fill="#FFD27A"/><path d="M22 120H90V142Q56 150 22 142Z" fill="#74432D"/>`;
const roule = (x, y, l, h, teinte, bout, fil) => `<rect x="${x}" y="${y}" width="${l}" height="${h}" rx="${h / 2}" fill="${teinte}"/><ellipse cx="${x + l - 7}" cy="${y + h / 2}" rx="11" ry="${h / 2}" fill="${bout}"/><path d="M${x + l - 13} ${y + h / 2}q6-12 12 0t-4 8" stroke="${fil}" stroke-width="3" fill="none"/><path d="M${x + l * 0.34} ${y + 1}v${h - 2}M${x + l * 0.7} ${y + 1}v${h - 2}" stroke="#E2C79A" stroke-width="6"/>`;
const COUCHAGES = `<ellipse cx="60" cy="92" rx="92" ry="12" fill="#000" opacity=".35"/>${roule(-30, 42, 150, 46, "#3A68AD", "#274A80", "#9CC0FF")}${roule(-30, 2, 126, 42, "#E8384F", "#A31E33", "#FFB4A0")}`;
const COFFRE = `<ellipse cx="84" cy="146" rx="108" ry="12" fill="#000" opacity=".35"/><g stroke-linecap="round" stroke-width="13"><path d="M52 60L34 4" stroke="#E8D9C3"/><path d="M76 60L80 -8" stroke="#9CC0FF"/><path d="M98 60L116 8" stroke="#FFF3E2"/></g>
  <path d="M4 52H164V138Q164 144 158 144H10Q4 144 4 138Z" fill="#7F4C32"/><path d="M4 52H164V72H4ZM4 80H164V102H4ZM4 110H164V130H4Z" fill="#A0623F"/><path d="M18 52V144M150 52V144" stroke="#5A3826" stroke-width="9"/><path d="M62 86h44v24H62z" fill="#E2C79A"/><path d="M70 94h28M70 102h18" stroke="#7F4C32" stroke-width="3" stroke-linecap="round"/>`;
const TASSES = `<path d="M-78 -18Q20 30 122 -20" stroke="#E2C79A" stroke-width="3.500" fill="none"/><path d="M-84 -20l10 5M128 -24l-10 6" stroke="#E2C79A" stroke-width="7" stroke-linecap="round"/>${[[-34, 4, "#E8384F"], [20, 10, "#FFF3E2"], [76, 2, "#3A68AD"]].map(([a, b, c]) => `<g transform="translate(${a} ${b})"><path d="M0 -4v10" stroke="#C9CED6" stroke-width="3"/><path d="M-13 8H13V30Q13 36 7 36H-7Q-13 36 -13 30Z" fill="${c}"/><path d="M-13 8H13V12H-13Z" fill="#1A1826" opacity=".35"/><path d="M13 14q9 1 8 8t-8 6" stroke="${c}" stroke-width="3.500" fill="none"/></g>`).join("")}`;
const FANION = `<path d="M-4 -6V84" stroke="#A9653D" stroke-width="7" stroke-linecap="round"/><path d="M0 0L104 34L0 68Z" fill="#E8A13A"/><path d="M0 0L12 4V64L0 68Z" fill="#B5533E"/><svg x="16" y="13" width="31" height="42" viewBox="16 6 68 92">${FLAMME_NUE.replaceAll("url(#f-flamme)", "#E8384F")}</svg>`;

// L'ombre floue d'un agent assis, sans filtre : un dégradé qui suit le profil d'une ellipse floutée (écart f), jusqu'à 2 f au-delà de son bord.
const ombre = (i, a, f) => { const R = a + 2 * f, o = (x) => Math.max(0, x / R).toFixed(3);
  return `<radialGradient id="t-ombre${i}">${[[a - 2 * f, 0.98], [a - f, 0.84], [a, 0.5], [a + f, 0.16], [R, 0]].map(([x, v]) => `<stop offset="${o(x)}" stop-color="#0A160F" stop-opacity="${v}"/>`).join("")}</radialGradient>`; };

// L'entrée, en pixels du dessin : l'établi y ouvre la toile, et l'on voit le campement derrière.
export const ouverture = (l) => contour(etirer(l.haut)).replace(/(-?[\d.]+) (-?[\d.]+)/g, (_, x, y) => `${n(l.cx + x * l.k)} ${n(l.ty + y * l.k)}`);

// l : { w, h, cx, ty, k, faite, haut (pointe de l'entrée), gauche, droite (place prise par l'équipe), ombres, dy }
export function interieur(l) {
  const Y = etirer(l.haut), { pans, perches } = toile(l.faite, l.k), aG = l.cx / l.k, aD = (l.w - l.cx) / l.k, objet = (dessin, x, y, plus = "", cls = "") => `<g transform="translate(${n(x)} ${y})${plus}">${cls ? `<g class="${cls}">${dessin}</g>` : dessin}</g>`;
  const xs = -l.gauche - 130, xc = l.droite + 46, tout = '<rect x="-6000" y="-6000" width="12000" height="12000" fill=';
  return `<svg width="${l.w}" height="${l.h}" viewBox="0 0 ${l.w} ${l.h}"><defs>
      ${l.ombres.map(([, , a], i) => ombre(i, a, 8 * l.k)).join("")}
      <linearGradient id="f-flamme" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FF6A3D"/><stop offset="1" stop-color="#FFB03A"/></linearGradient>
      <linearGradient id="t-sol" gradientUnits="userSpaceOnUse" x1="0" y1="${SOL}" x2="0" y2="430"><stop offset="0" stop-color="#4A3A30"/><stop offset="1" stop-color="#241D1E"/></linearGradient>
      <radialGradient id="t-lampe" gradientUnits="userSpaceOnUse" cx="${l.lampe}" cy="${LAMPE[1]}" r="880"><stop offset="0" stop-color="#FFC061" stop-opacity=".62"/><stop offset=".28" stop-color="#FFA646" stop-opacity=".3"/><stop offset=".62" stop-color="#FF9A40" stop-opacity=".07"/><stop offset="1" stop-color="#FF9A40" stop-opacity="0"/></radialGradient>
      <radialGradient id="t-nuit" gradientUnits="userSpaceOnUse" cx="${l.lampe}" cy="${LAMPE[1]}" r="1080"><stop offset=".2" stop-color="#070C14" stop-opacity="0"/><stop offset=".62" stop-color="#070C14" stop-opacity=".46"/><stop offset="1" stop-color="#070C14" stop-opacity=".86"/></radialGradient></defs>
    <g transform="translate(${n(l.cx)} ${n(l.ty)}) scale(${l.k.toFixed(4)})">${pans}
      <g opacity=".3">${l.ombres.map(([x, y, a, b], i) => `<ellipse cx="${n(x)}" cy="${n(y)}" rx="${n(a + 2 * 8 * l.k)}" ry="${n(b + 2 * 8 * l.k)}" fill="url(#t-ombre${i})"/>`).join("")}</g>
      ${TAPIS}${tout}"url(#t-nuit)"/>${tout}"url(#t-lampe)"/><g class="rabat-porte droit">${rabat(1, Y)}</g><g class="rabat-porte gauche">${rabat(-1, Y)}</g>${perches}
      ${xs > -aG - 4 ? objet(COUCHAGES, xs - 114, 28, "", "sacs-couchage") + objet(`<g transform="translate(56 145)"><g class="sac-dos"><g transform="translate(-56 -145)">${SAC}</g></g></g>`, xs, -46) : ""}${xc + 138 < aD ? objet(COFFRE, xc, -32) : ""}
      ${!l.etroit && aD > 600 ? objet(TASSES, perche(-218, l.faite) + 82, -200) : ""}${!l.etroit && aD > 770 ? objet(FANION, Math.max(640, perche(-218, l.faite) + 240), -214, " rotate(-5)") : ""}</g></svg>`;
}


// --- sortir de la tente -----------------------------------------------------------------------------------------
// Par l'entrée, on voit le vrai campement (etabli.js le pose derrière la toile, réduit). En sortant, on avance vers lui : la
// tente, toute proche, grandit vite et nous dépasse ; le campement, loin, grandit moins vite (une perspective vraie), jusqu'à
// devenir la page : c'est le même, rien n'est remplacé. L'équipe de la tente sort avec nous et va s'asseoir à sa place au feu.
// quitter(vue) mesure avant que rien ne change ; arriver() lance tout une fois la page du campement prête (app.js) ; annuler().
// Seulement transform et opacity : le compositeur s'en charge, fluide même si la page travaille, et sur téléphone.
const DUREE = 1100;
let sortie = null, entree = null;
const doux = (t) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2);
const fondre = (els, de, a, debut, fin) => els.map((el) => el.animate([{ opacity: de }, { opacity: de, offset: debut }, { opacity: a, offset: fin }, { opacity: a }], { duration: DUREE, fill: "both" }));

export const couper = () => { sortie?.annuler(); entree?.annuler(); };
// Pendant la traversée, la page grandit très vite : body.traversee arrête les petites animations dessinées dans les SVG (app.css).
const traversee = (oui) => document.body.classList.toggle("traversee", oui);      // on va ailleurs entre-temps : tout se range d'un coup

// La traversée, commune à la sortie et à l'entrée. mesurer(vue) : l'établi est là, le campement au loin derrière son entrée.
// trajet(m) : chaque pas de la caméra, du dedans de la tente jusqu'au feu ; la sortie le suit dans l'ordre, l'entrée à rebours.
function mesurer(vue) {
  const etabli = vue.querySelector(":scope > .campement.etabli"), cadre = vue.querySelector(":scope > .portail-cadre"), po = cadre?.firstElementChild;
  const camp = po?.querySelector(".campement"), feu = camp?.querySelector("#feu"), svg = etabli?.querySelector(".scene > svg");
  const rv = vue.getBoundingClientRect(), rf = feu?.getBoundingClientRect(), rp = po?.getBoundingClientRect(), rs = svg?.getBoundingClientRect();
  const nombres = (svg?.dataset.ouverture || "").match(/-?[\d.]+/g)?.map(Number) || [];
  if (!rf?.width || !rv.height || nombres.length < 4) return null;
  const P = { x: rf.left + rf.width / 2, y: rf.top + rf.height / 2 };      // le feu au loin : c'est vers lui qu'on avance
  const s0 = rp.width / po.offsetWidth, F = { x: (P.x - rp.left) / s0, y: (P.y - rp.top) / s0 };      // F : où est le feu dans le campement, à sa vraie taille
  const xs = nombres.filter((_, i) => i % 2 === 0), ys = nombres.filter((_, i) => i % 2);
  const trou = { g: rs.left + Math.min(...xs), d: rs.left + Math.max(...xs), h: rs.top + Math.min(...ys), b: rs.top + Math.max(...ys) };
  return { etabli, cadre, po, camp, rv, rp, P, s0, F, trou };
}

function trajet({ cadre, po, rv, P, s0, F, trou }) {
  const rc = cadre.getBoundingClientRect(), A = { x: P.x - rc.left, y: P.y - rc.top }, o = { x: po.offsetLeft, y: po.offsetTop };
  // On avance de x : le feu est à 1/s0, la tente à a ; on la dépasse quand son entrée couvre tout l'écran (un peu plus : elle est pointue).
  const V = { x: P.x - rv.left, y: P.y - rv.top }, T = { g: trou.g - rv.left, d: trou.d - rv.left, h: trou.h - rv.top, b: trou.b - rv.top };
  const passe = Math.min(14, Math.max(2, 1.35 * Math.max(V.x / Math.max(1, V.x - T.g), (rv.width - V.x) / Math.max(1, T.d - V.x), V.y / Math.max(1, V.y - T.h), (rv.height - V.y) / Math.max(1, T.b - V.y))));
  const D0 = 1 / s0, chemin = D0 - 1, a = 0.55 * chemin * passe / (passe - 1);
  const N = 36, tente = [], loin = [], pas = [];
  for (let i = 0; i <= N; i++) {
    const t = i / N, x = chemin * doux(t), z = x < a ? Math.min(passe, a / (a - x)) : passe, c = 1 / (D0 - x), w = chemin > 0.01 ? (c - s0) / (1 - s0) : 1;
    tente.push({ transform: `scale(${z.toFixed(4)})`, opacity: Math.max(0, Math.min(1, 2.2 - 2.2 * z / passe)).toFixed(3) });
    const fx = A.x + (o.x + F.x - A.x) * w, fy = A.y + (o.y + F.y - A.y) * w, tx = fx - o.x - F.x * c, ty = fy - o.y - F.y * c;
    loin.push({ transform: `translate(${n(tx)}px, ${n(ty)}px) scale(${c.toFixed(4)})` });
    pas.push({ t, c, tx, ty });
  }
  return { rc, o, tente, pas, loin };
}

export function quitter(vue) {
  couper();
  const m = mesurer(vue);
  if (!m) return null;
  const { etabli, cadre, po, camp, rv, rp, P, s0 } = m;
  // Ceux de la tente qui ont une place au feu : où ils sont, où ils vont (à la vraie taille du campement).
  // Ceux de la tente : ils y restent pendant qu'elle recule, puis sortent de la petite tente du salon, une fois le campement en place.
  const marcheurs = [...etabli.querySelectorAll("#gens .autour")].map((el) => el.dataset.agent)
    .filter((id) => camp.querySelector(`.autour[data-agent="${CSS.escape(id)}"]`));
  const fil = etabli.querySelector("#atelier")?.dataset.fil || "";
  const maTente = [...po.querySelectorAll(".tente")].filter((t) => getComputedStyle(t).visibility === "hidden");

  // La tente passe par-dessus, à la même place.
  const voile = document.createElement("div"), avance = document.createElement("div"), dedans = document.createElement("div"), st = getComputedStyle(vue);
  voile.className = "sortie-tente"; voile.setAttribute("aria-hidden", "true"); voile.inert = true;
  voile.style.cssText = `left:${rv.left}px;top:${rv.top}px;width:${rv.width}px;height:${rv.height}px`;
  avance.style.cssText = `position:absolute;inset:0;will-change:transform,opacity;transform-origin:${n(P.x - rv.left)}px ${n(P.y - rv.top)}px`;
  dedans.style.cssText = `position:absolute;left:0;top:${-vue.scrollTop}px;width:${vue.clientWidth}px;height:${vue.clientHeight}px;box-sizing:border-box;padding:${st.padding}`;
  etabli.querySelector(".place-avis-ia")?.classList.replace("place-avis-ia", "avis-ia-parti");      // le campement a la sienne
  dedans.append(etabli); avance.append(dedans); voile.append(avance);
  vue.after(voile);
  traversee(true);

  let fin = 0, marche = null, anims = [], suite = [], rendus = [];
  const finir = () => {
    clearTimeout(fin);
    document.removeEventListener("visibilitychange", veille);
    if (cadre.isConnected) cadre.replaceWith(camp);      // le campement devient la page, tel quel
    for (const a of anims) a.cancel();
    for (const a of suite) a.cancel();
    for (const r of rendus) r();      // chacun reprend sa place, son z-index et sa visibilité
    voile.remove(); marche?.remove(); sortie = null; traversee(false);
    for (const id of marcheurs) camp.querySelector(`.autour[data-agent="${CSS.escape(id)}"] .nom-feu`)?.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 350, easing: "ease-out" });
  };
  // Onglet caché (body.cachee) : rien ne bouge, les animations attendent le retour.
  const veille = () => { for (const a of [...anims, ...suite]) document.hidden ? a.pause() : a.play(); };
  document.addEventListener("visibilitychange", veille);

  // Une fois le campement en place : ceux du salon qu'on vient de quitter sortent de la petite tente de ce salon, l'un après
  // l'autre (75 ms), à petits bonds, et rejoignent leur place autour du feu. Chacun sort par la porte, descend devant sa tente,
  // longe le bas du campement puis remonte par le côté, en dehors de ceux qui sont déjà assis : personne ne traverse personne.
  const sortirDeLaPetiteTente = () => {
    const petite = camp.querySelector('.tente[data-fil="' + CSS.escape(fil) + '"]'), dessin = petite?.querySelector("svg");
    const gens = marcheurs.map((id) => camp.querySelector('.autour[data-agent="' + CSS.escape(id) + '"]')).filter((el) => el?.offsetWidth);
    if (!dessin || !gens.length) return finir();
    const rt = dessin.getBoundingClientRect(), rc = camp.getBoundingClientRect();
    const D = { x: rt.left + rt.width * (dessin.querySelector(":scope > g[transform]") ? 0.67 : 0.33), y: rt.bottom - rt.height * 0.04 };
    const PAS = 80; let finSuite = 0;
    // ce qui est déjà là et qu'on contourne : les autres agents, le feu, les autres tentes
    const autres = [...camp.querySelectorAll(".autour")].filter((o) => !gens.includes(o) && o.offsetWidth).map((o) => o.getBoundingClientRect());
    const genes = [...autres, ...[...camp.querySelectorAll("#feu, .tente")].filter((o) => o !== petite && o.offsetWidth).map((o) => o.getBoundingClientRect())];
    // le bas du passage : sous la tente et sous tout ce qui descend plus bas qu'elle (panneau, forge), pour passer devant sans rien couvrir
    const basGenes = Math.max(rt.bottom, ...genes.filter((q) => q.bottom > rt.top).map((q) => q.bottom));
    const yBas = Math.min(rc.bottom - 6, Math.max(rt.bottom, basGenes) + 14);
    const bords = autres.length ? autres : [rt];
    // à droite, il y a de la place : on remonte par là. À gauche, la forge occupe le bord : ceux de gauche passent donc
    // aussi par la droite, puis longent le haut, au-dessus de ceux qui sont assis et du feu, avant de descendre à leur place.
    const vxD = Math.min(rc.right - 4, Math.max(rt.right, ...bords.map((q) => q.right)) + 10);
    const hauts = [...bords, ...[...camp.querySelectorAll("#feu")].map((o) => o.getBoundingClientRect())];
    const yHaut = Math.max(rc.top + 4, Math.min(...hauts.map((q) => q.top), ...gens.map((g) => g.getBoundingClientRect().top)) - 8);
    const ordre = gens.map((el) => { const r = el.getBoundingClientRect(); return { el, r, cx: r.left + r.width / 2 }; });
    // ceux de droite d'abord (leur chemin est court), du plus à droite au plus près du milieu ; puis ceux de gauche, du plus
    // proche du milieu au plus à gauche : chacun suit le précédent sans le rattraper
    const cxT = rt.left + rt.width / 2;
    ordre.forEach((o) => { o.cote = o.cx < cxT ? "g" : "d"; });
    ordre.sort((x, y) => y.cx - x.cx);
    // chacun sur sa propre voie, décalée vers l'extérieur : même en file, deux voisins ne se chevauchent jamais, où qu'ils en soient
    const voies = Math.max(...ordre.map((o) => o.r.width));
    ordre.forEach((o, k) => { o.voie = k * voies * 0.42; });
    ordre.forEach((o, k) => {
      const { el, r } = o, z0 = el.style.zIndex, nom = el.querySelector(".nom-feu");
      rendus.push(() => { el.style.zIndex = z0; el.style.transformOrigin = ""; el.style.pointerEvents = ""; if (nom) nom.style.opacity = ""; });
      const E = { x: r.left + r.width / 2, y: r.bottom }, sg = 1;
      // ceux de gauche, qui continuent par le haut, montent un peu plus au large que ceux de droite, qui s'arrêtent à leur place
      const demi = r.width / 2, vx = Math.min(rc.right - demi, vxD + demi + o.voie);
      const yb = Math.min(rc.bottom - 2, yBas + demi * 0.3 + o.voie * 0.5), yh = Math.max(rc.top + r.height, yHaut - o.voie * 0.45);
      // on remonte tout droit par la droite ; ceux de gauche continuent par le haut puis descendent à leur place
      const pts = o.cote === "d" ? [D, { x: D.x + rt.width * 0.12, y: yb }, { x: vx, y: yb }, { x: vx, y: E.y }, E]
        : [D, { x: D.x + rt.width * 0.12, y: yb }, { x: vx, y: yb }, { x: vx, y: yh }, { x: E.x, y: yh }, E];
      // longueur cumulée, pour avancer à vitesse régulière le long de la ligne brisée
      const L = [0]; for (let i = 1; i < pts.length; i++) L.push(L[i - 1] + Math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y));
      const sur = (s) => { let i = 1; while (i < L.length - 1 && L[i] < s) i++; const f = L[i] > L[i - 1] ? (s - L[i - 1]) / (L[i] - L[i - 1]) : 0; return { x: pts[i - 1].x + (pts[i].x - pts[i - 1].x) * f, y: pts[i - 1].y + (pts[i].y - pts[i - 1].y) * f }; };
      const bonds = Math.max(3, Math.round(L[L.length - 1] / 64)), haut = r.width * 0.16, petit = Math.min(1, Math.max(0.42, rt.width * 0.28 / r.width));
      const cles = [];
      for (let j = 0; j <= 40; j++) {
        const u = j / 40, w = doux(u), p = sur(w * L[L.length - 1]);
        const saut = Math.abs(Math.sin(w * Math.PI * bonds)) * haut * (1 - 0.4 * w) * (u < 1 ? 1 : 0);
        const e = petit + (1 - petit) * Math.min(1, w * 1.8), penche = sg * 5 * Math.sin(Math.PI * Math.min(1, w * 1.3)) * (1 - w);
        cles.push({ transform: "translate(" + n(p.x - E.x) + "px, " + n(p.y - E.y - saut) + "px) rotate(" + penche.toFixed(2) + "deg) scale(" + e.toFixed(4) + ")",
          opacity: Math.min(1, w / 0.06).toFixed(3) });
      }
      el.style.transformOrigin = "50% 100%"; el.style.pointerEvents = "none"; el.style.zIndex = 400;
      if (nom) nom.style.opacity = "0";
      // même vitesse de marche pour tous (environ 0,62 px/ms) : personne ne rattrape celui qui est sorti avant
      const duree = Math.round(Math.min(1150, Math.max(620, L[L.length - 1] / 0.62)));
      suite.push(el.animate(cles, { duration: duree, delay: 60 + k * PAS, fill: "both", easing: "linear" }));
      finSuite = Math.max(finSuite, 60 + k * PAS + duree);
    });
    if (document.hidden) suite.forEach((a) => a.pause());
    Promise.all(suite.map((a) => a.finished)).then(finir, () => {});
    fin = setTimeout(finir, finSuite + 3000);
  };
  sortie = { campement: camp, annuler: finir, arriver() {
    vue.scrollTop = 0;
    const { rc, o, tente, pas, loin } = trajet(m);
    po.classList.remove("loin", "sans-tente");
    anims = [avance.animate(tente, { duration: DUREE, fill: "both" }), po.animate(loin, { duration: DUREE, fill: "both" })];
    anims.push(...fondre([...dedans.querySelectorAll(".bienvenue, .porte-tableau, .bas-feu")], 1, 0, 0, 0.18));
    // La table et la lanterne sortent franchement par le bas dès le début du recul, et s'effacent vite : jamais de table en
    // transparence par-dessus la petite tente ou la forge du campement.
    for (const el of dedans.querySelectorAll(".pose-table, #lanterne, .halo-table"))
      anims.push(el.animate([{ transform: "none", opacity: 1 }, { transform: "translateY(26vh)", opacity: 0, offset: 0.55 }, { transform: "translateY(80vh)", opacity: 0 }], { duration: DUREE * 0.12, easing: "ease-in", fill: "both" }));
    // L'équipe de la tente reste dedans et part avec son décor.
    const restent = [...dedans.querySelectorAll(".place-etabli > :not(#decor-etabli):not(#gens):not(.pose-table):not(#lanterne), #gens > *, #decor-etabli > :not(.pose-table):not(.halo-table), .scene .lueur")];
    anims.push(...fondre(restent, 1, 0, 0.1, 0.4));
    anims.push(...fondre(maTente, 0, 1, 0.45, 0.9));
    // Les deux pans du rabat s'écartent pour nous laisser passer : une main tire la toile, elle file vers le bord en se ramassant,
    // puis se pose, grande ouverte, avant que la caméra traverse l'entrée. À la fin, la tente est déjà effacée : rien ne se voit.
    // La toile vert clair de chaque côté de la porte s'écarte avec son rabat, au même rythme : tout le pan devient un rideau.
    // Son bord intérieur part vers l'extérieur (scaleX autour du bord extérieur), et l'entrée découpée s'ouvre largement avec lui :
    // le fond vert qui borde l'arche s'écarte aussi, et l'on voit le campement par une ouverture bien plus grande.
    const toile = dedans.querySelector("#scene-tente > svg"), pans = [...dedans.querySelectorAll("#scene-tente .toile-porte")];
    for (const g of [...dedans.querySelectorAll("#scene-tente .rabat-porte"), ...pans]) {
      const s = g.classList.contains("droit") ? 1 : -1;
      if (pans.includes(g) && toile) {
        const rs = toile.getBoundingClientRect(), rp = g.getBoundingClientRect(), k = rs.width / (toile.viewBox.baseVal.width || rs.width) || 1;
        g.style.transformBox = "view-box";
        g.style.transformOrigin = ((s < 0 ? rp.left : rp.right) - rs.left) / k + "px " + (rp.bottom - rs.top) / k + "px";
      }
      anims.push(g.animate([
        { transform: "none", offset: 0 },
        { transform: "translate(" + (s * 3) + "px, 0) scaleX(1.02)", offset: 0.1, easing: "cubic-bezier(.4, 0, .7, .4)" },
        { transform: "translate(" + (s * 120) + "px, -4px) scaleX(.8) rotate(" + (s * 2) + "deg)", offset: 0.36, easing: "cubic-bezier(.2, .7, .3, 1)" },
        { transform: "translate(" + (s * 215) + "px, -6px) scaleX(.58) rotate(" + (s * 4) + "deg)", offset: 0.56, easing: "ease-out" },
        { transform: "translate(" + (s * 235) + "px, -6px) scaleX(.54) rotate(" + (s * 4.5) + "deg)", offset: 1 },
      ], { duration: DUREE, fill: "both" }));
    }
    if (toile?.dataset.ouverture && pans.length === 2) {
      const porte = toile.dataset.ouverture, nb = porte.match(/-?[\d.]+/g).map(Number), xs = nb.filter((_, i) => i % 2 === 0);
      const cx = toile.viewBox.baseVal.x + toile.viewBox.baseVal.width / 2, demi = Math.max(...xs.map((x) => Math.abs(x - cx)));
      const large = (f) => 'path(evenodd, "M-9999 -9999H9999V9999H-9999Z' + porte.replace(/(-?[\d.]+) (-?[\d.]+)/g, (_, x, y) => n(cx + (x - cx) * (1 + (f - 1) * Math.min(1, Math.abs(x - cx) / demi))) + " " + y) + '")';
      anims.push(toile.animate([
        { clipPath: large(1), offset: 0 },
        { clipPath: large(1.25), offset: 0.1, easing: "cubic-bezier(.4, 0, .7, .4)" },
        { clipPath: large(2.6), offset: 0.36, easing: "cubic-bezier(.2, .7, .3, 1)" },
        { clipPath: large(3.6), offset: 0.56, easing: "ease-out" },
        { clipPath: large(4.2), offset: 1 },
      ], { duration: DUREE, fill: "both" }));
    }
    for (const el of camp.querySelectorAll(".bienvenue, .bas-feu, .equipe-tel"))
      anims.push(el.animate([{ opacity: 0, transform: "translateY(12px)" }, { opacity: 0, transform: "translateY(12px)", offset: 0.66, easing: "ease-out" }, { opacity: 1, transform: "none" }], { duration: DUREE, fill: "both" }));
    // Ceux du salon restent cachés au campement (sans-equipe) jusqu'à la fin du recul ; ils en sortiront par la petite tente.
    Promise.all(anims.map((a) => a.finished)).then(() => {      // à la fin exacte de l'animation, pas d'une minuterie
      clearTimeout(fin);
      if (cadre.isConnected) cadre.replaceWith(camp);      // le campement devient la page, tel quel
      for (const a of anims) a.cancel();
      voile.remove(); anims = [];
      traversee(false);      // le campement est en place : il reprend vie pendant que ceux du salon sortent
      sortirDeLaPetiteTente();
    }, () => {});
    fin = setTimeout(finir, DUREE + 3000);      // (un onglet caché suspend l'animation : on range quand même)
  } };
  return sortie;
}

// --- l'entrée ---------------------------------------------------------------------------------------------------
// Du campement à l'établi d'un projet, comme dans un jeu. L'équipe du projet part devant : chacun se ramasse, se lève et file à
// petits bonds vers la tente, en contournant le feu, puis passe sous le rabat ; la porte s'éclaire à chaque arrivée. La caméra suit :
// elle avance vers l'entrée et s'y aligne, le ciel et la forêt grandissent moins vite que le campement (et se brouillent un peu sur
// grand écran), la lueur du feu passe sur le côté. La toile remplit la vue, le rabat s'écarte sur une lumière chaude, et l'on
// s'installe dans la tente par l'inverse exact de la sortie (trajet, à rebours) : le campement recule jusqu'au feu au loin, la toile
// se pose autour de nous, l'équipe est déjà à sa place.
// entrer(vue, fil, equipe) prend le campement dans un calque (la page se construit dessous) et lance la première moitié tout de suite ;
// arriver() la seconde, une fois l'établi construit (app.js). Une seule horloge, celle du document : couper() range tout, à tout instant.
const ENTREE = { textes: [0, 240], equipe: [60, 1360], lueur: [280, 1630], camera: [750, 1780], ferme: [1460, 1730], chaude: [1650, 1890],
  ouvre: [1730, 2150], eteint: [1890, 2430], dedans: [1630, 2530] };
const CINE = "cubic-bezier(.65, 0, .35, 1)", PLONGE = "cubic-bezier(.5, .05, .8, .45)";
const cloche = (x) => Math.exp(-x * x);

export function entrer(vue, fil, equipe = []) {
  couper();
  const camp = vue.querySelector(":scope > .campement:not(.etabli)"), tente = camp?.querySelector(`.tente[data-fil="${CSS.escape(fil)}"]`), dessin = tente?.querySelector("svg");
  const rv = vue.getBoundingClientRect(), rt = dessin?.getBoundingClientRect();
  if (!rt?.width || !rv.height || rt.bottom < rv.top || rt.top > rv.bottom || rt.right < rv.left || rt.left > rv.right) return null;
  const t0 = document.timeline.currentTime, large = rv.width >= 800, anims = [];
  const ecoule = () => document.timeline.currentTime - t0;
  // (la suite d'une animation déjà posée sur le même élément ne la remplace qu'à son tour : fill "forwards")
  const jouer = (el, cles, [a, b], easing = "linear", decal = 0, fill = "both") => { const x = el.animate(cles, { duration: b - a, delay: a + decal - ecoule(), fill, easing }); anims.push(x); return x; };

  // Le campement passe dans un calque par-dessus, à la même place. Au-dessus : la lumière chaude du dedans, puis les deux pans du rabat.
  const voile = document.createElement("div"), dedans = document.createElement("div"), chaude = document.createElement("div"), st = getComputedStyle(vue);
  voile.className = "entree-tente"; voile.setAttribute("aria-hidden", "true"); voile.inert = true;
  voile.style.cssText = `left:${rv.left}px;top:${rv.top}px;width:${rv.width}px;height:${rv.height}px`;
  dedans.style.cssText = `position:absolute;left:0;top:${-vue.scrollTop}px;width:${vue.clientWidth}px;height:${vue.clientHeight}px;box-sizing:border-box;padding:${st.padding}`;
  chaude.className = "entree-chaude";
  const rabats = [-1, 1].map((s) => { const r = document.createElement("i"); r.className = `entree-rabat ${s < 0 ? "gauche" : "droit"}`; return r; });
  dedans.append(camp); voile.append(dedans, chaude, ...rabats);
  vue.after(voile);
  traversee(true);
  // L'établi sera construit sous ce calque : il reste invisible (visibility : il se mesure quand même) jusqu'à ce que sa propre animation le cache.
  vue.classList.add("entree-en-cours");

  // La porte de la tente (au tiers, du côté de l'entrée), puis ce qui bouge avec la caméra : le décor du fond, et le campement lui-même.
  const D = { x: rt.left + rt.width * (dessin.querySelector(":scope > g[transform]") ? 0.67 : 0.33), y: rt.top + rt.height * 0.8 }, seuil = rt.top + rt.height * 0.93;
  const C = { x: rv.left + rv.width / 2 - D.x, y: rv.top + rv.height * 0.52 - D.y };      // la caméra s'aligne sur la porte en avançant
  const Z = Math.min(18, Math.max(5, 2.1 * rv.height / rt.height)), N = 30;
  const feu = camp.querySelector("#feu")?.getBoundingClientRect();
  const camera = (el, poids, glisse, flou) => {
    const r = el.getBoundingClientRect();
    el.style.transformOrigin = `${n(D.x - r.left)}px ${n(D.y - r.top)}px`; el.style.willChange = "transform";
    jouer(el, Array.from({ length: N + 1 }, (_, i) => {
      const u = i / N, v = 1 - (1 - u) ** 2, k = { transform: `translate(${n(C.x * v * glisse)}px, ${n(C.y * v * glisse)}px) scale(${(Z ** (poids * u)).toFixed(4)})` };
      if (flou) k.filter = `blur(${(4 * u * u).toFixed(2)}px)`;
      return k;
    }), ENTREE.camera, PLONGE);
  };
  const fond = camp.querySelector(".scene"), devant = [camp.querySelector("#place-feu"), camp.querySelector(".bande-tentes")].filter(Boolean);
  if (fond) camera(fond, 0.42, 0.55, large);
  for (const el of devant) camera(el, 1, 1, false);

  // Les mots du campement s'effacent ; la tente s'éclaire peu à peu.
  for (const el of camp.querySelectorAll(".bienvenue, .bas-feu, .equipe-tel")) jouer(el, [{ opacity: 1 }, { opacity: 0 }], ENTREE.textes, "ease-out");

  // L'équipe part devant. Chacun : se ramasse (anticipation), se lève, file à bonds sur une courbe qui évite le feu, rapetisse en
  // s'éloignant, se baisse sous le rabat et disparaît dans la tente. Décalés, le premier part tout de suite.
  const marcheurs = equipe.map((id) => camp.querySelector(`.autour[data-agent="${CSS.escape(id)}"]`)).filter((el) => el?.offsetWidth);
  const pasDe = Math.min(143, 462 / Math.max(1, marcheurs.length - 1)), arrivees = [], zt = +tente.style.zIndex || 0;      // décalages +10 %
  marcheurs.forEach((el, k) => {
    const r = el.getBoundingClientRect(), S = { x: r.left + r.width / 2, y: r.bottom }, E = { x: D.x + (k % 2 ? 1 : -1) * rt.width * 0.03, y: seuil };
    const M = { x: (S.x + E.x) / 2, y: (S.y + E.y) / 2 - Math.hypot(E.x - S.x, E.y - S.y) * 0.12 };
    if (feu) {      // on ne traverse pas le feu : la courbe s'en écarte
      const f = { x: feu.left + feu.width / 2, y: feu.top + feu.height * 0.7 }, R = feu.width * 1.5, d = Math.hypot(M.x - f.x, M.y - f.y);
      if (d < R) { const ux = d > 1 ? (M.x - f.x) / d : 0, uy = d > 1 ? (M.y - f.y) / d : 1; M.x = f.x + ux * R * 1.25; M.y = f.y + uy * R * 1.25; }
    }
    const loin = Math.hypot(E.x - S.x, E.y - S.y), bonds = Math.max(3, Math.round(loin / 70)), haut = r.width * 0.2, fin = Math.min(1, Math.max(0.4, rt.width * 0.24 / r.width));
    const sens = Math.sign(E.x - S.x) || 1, debut = ENTREE.equipe[0] + k * pasDe, duree = 968, A = 0.16, cles = [];      // marche +10 %
    for (let i = 0; i <= 40; i++) {
      const u = i / 40, w = u < A ? 0 : doux((u - A) / (1 - A)), q = u < A ? u / A : 0, b = 1 - w;
      const X = b * b * S.x + 2 * b * w * M.x + w * w * E.x - S.x, Y = b * b * S.y + 2 * b * w * M.y + w * w * E.y - S.y;
      const onde = Math.sin(w * Math.PI * bonds), saut = Math.abs(onde) * haut * (1 - 0.45 * w), atterrit = w > 0 && w < 1 ? Math.max(0, 1 - Math.abs(onde) * 6) : 0;
      const tasse = Math.sin(Math.PI * q) * 0.12 + atterrit * 0.07 + (w > 0.84 ? (w - 0.84) / 0.16 * 0.18 : 0), e = 1 + (fin - 1) * w;
      const penche = u < A ? -sens * 5 * Math.sin(Math.PI * q) : sens * 7 * Math.sin(Math.PI * Math.min(1, w * 1.3)) + 3 * Math.cos(w * Math.PI * bonds);
      cles.push({ transform: `translate(${n(X)}px, ${n(Y - saut)}px) rotate(${penche.toFixed(2)}deg) scale(${(e * (1 + tasse * 0.5)).toFixed(4)}, ${(e * (1 - tasse)).toFixed(4)})`,
        opacity: w > 0.86 ? Math.max(0, 1 - (w - 0.86) / 0.12).toFixed(3) : 1 });
    }
    el.style.transformOrigin = "50% 100%"; el.style.willChange = "transform, opacity"; el.style.pointerEvents = "none";
    if (zt) el.style.zIndex = zt - 1;      // derrière la toile de sa tente
    const nom = el.querySelector(".nom-feu");
    if (nom) jouer(nom, [{ opacity: 0 }], [debut, debut + 160], "ease-out", 0, "forwards");
    jouer(el, cles, [debut, debut + duree]);
    arrivees.push(debut + duree * (A + (1 - A) * 0.9));
  });

  // La porte s'allume : une lueur qui monte, et un battement à chaque arrivée.
  const lueur = document.createElement("span"), ra = tente.getBoundingClientRect(), l = rt.width * 0.95;
  lueur.className = "entree-lueur";
  lueur.style.cssText = `left:${n(D.x - ra.left - l / 2)}px;top:${n(D.y - ra.top - l * 0.42)}px;width:${n(l)}px;height:${n(l * 0.75)}px`;
  tente.append(lueur);
  const [la, lb] = ENTREE.lueur;
  jouer(lueur, Array.from({ length: 49 }, (_, i) => {
    const t = la + (lb - la) * i / 48, monte = Math.min(1, Math.max(0, (t - la) / 600));
    return { opacity: Math.min(1, 0.55 * monte + arrivees.reduce((s, x) => s + 0.45 * cloche((t - x) / 120), 0)).toFixed(3) };
  }), ENTREE.lueur);
  jouer(dessin, [{ filter: "brightness(1)" }, { filter: "brightness(1.22)" }], [la, la + 700], "ease-out");

  // La lueur du feu passe à côté de nous : elle suit le feu dans le mouvement de la caméra, grandit et s'efface.
  if (feu) {
    const halo = document.createElement("span"), h = feu.width * 3, f = { x: feu.left + feu.width / 2 - rv.left, y: feu.top + feu.height * 0.55 - rv.top }, d = { x: D.x - rv.left, y: D.y - rv.top };
    halo.className = "entree-halo"; halo.style.cssText = `left:${n(f.x - h / 2)}px;top:${n(f.y - h / 2)}px;width:${n(h)}px;height:${n(h)}px`;
    voile.insertBefore(halo, chaude);
    jouer(halo, Array.from({ length: N + 1 }, (_, i) => {
      const u = i / N, v = 1 - (1 - u) ** 2, s = Z ** u, x = d.x + C.x * v + (f.x - d.x) * s - f.x, y = d.y + C.y * v + (f.y - d.y) * s - f.y;
      return { transform: `translate(${n(x)}px, ${n(y)}px) scale(${(1 + u * 2.4).toFixed(3)})`, opacity: (0.75 * Math.sin(Math.PI * Math.min(1, u * 1.25))).toFixed(3) };
    }), ENTREE.camera, PLONGE);
  }

  // Devant la porte : le rabat se referme sur la vue, la lumière du dedans monte derrière lui.
  rabats.forEach((r, i) => jouer(r, [{ transform: `translateX(${i ? 101 : -101}%)` }, { transform: "none" }], ENTREE.ferme, "cubic-bezier(.3, 0, .2, 1)"));
  jouer(chaude, [{ opacity: 0 }, { opacity: 1 }], ENTREE.chaude, "ease-in");

  let fini = false;
  const finir = () => {
    if (fini) return;
    fini = true;
    for (const a of anims) a.cancel();
    voile.remove(); traversee(false);
    vue.classList.remove("entree-en-cours");
    for (const el of document.querySelectorAll("#vue > .campement.etabli, #vue > .portail-cadre > .portail")) { el.style.transformOrigin = ""; el.style.willChange = ""; }
    if (entree === moi) entree = null;
  };
  // L'établi doit être dans son état définitif avant qu'on le mesure : polices prêtes, et la mise en page stable trois images de
  // suite (le tableau, le campement au loin, l'équipe). Au plus 900 ms : pendant ce temps, le rabat reste fermé sur la vue.
  const pret = (vue) => new Promise((ok) => {
    const limite = performance.now() + 900, image = (f) => requestAnimationFrame(f);
    const cle = () => ["#porte-tableau", "#place-etabli", "#decor-etabli .camp-loin", "#vue > .portail-cadre > .portail", "#gens"].map((s) => {
      const el = vue.querySelector(s.replace("#vue > ", ":scope > ")), r = el?.getBoundingClientRect();
      return r ? [r.left, r.top, r.width, r.height].map((x) => x.toFixed(1)).join() : "";
    }).join("|") + (vue.querySelector(":scope > .portail-cadre > .portail")?.style.transform || "");
    let avant = "", stables = 0;
    const voir = () => {
      if (fini || performance.now() > limite) return ok();
      const c = cle();
      stables = c === avant ? stables + 1 : 0; avant = c;
      if (stables >= 3) return ok();
      image(voir);
    };
    Promise.race([document.fonts?.ready, new Promise((r) => setTimeout(r, 400))]).then(() => image(voir));
    setTimeout(ok, 1000);      // sans images (onglet en arrière-plan) : on n'attend pas plus
  });
  const moi = { annuler: finir, async arriver(vue) {
    if (fini) return;
    vue.scrollTop = 0;
    await pret(vue);
    if (fini) return;
    const decal = Math.max(0, ecoule() - ENTREE.dedans[0]);      // la page a mis du temps : la suite attend derrière le rabat fermé
    jouer(dedans, [{ opacity: 1 }, { opacity: 0 }], [ENTREE.ferme[1] - 1, ENTREE.ferme[1]], "linear", decal, "forwards");
    rabats.forEach((r, i) => jouer(r, [{ transform: "none" }, { transform: `translateX(${i ? 20 : -20}%) scaleX(.88)`, offset: 0.3 },
      { transform: `translateX(${i ? 104 : -104}%) scaleX(.5)` }], ENTREE.ouvre, CINE, decal, "forwards"));
    let derniere = jouer(chaude, [{ opacity: 1, transform: "none" }, { opacity: 0, transform: "scale(1.18)" }], ENTREE.eteint, "cubic-bezier(.3, 0, .2, 1)", decal, "forwards");
    // Mesuré sur l'établi définitif : la dernière image de l'inverse de la sortie est exactement la page immobile.
    const m = mesurer(vue);
    if (m) {      // l'inverse exact de la sortie : mêmes pas, à rebours
      const { tente: toile, loin } = trajet(m), re = m.etabli.getBoundingClientRect();
      m.etabli.style.transformOrigin = `${n(m.P.x - re.left)}px ${n(m.P.y - re.top)}px`; m.etabli.style.willChange = "transform, opacity";
      derniere = jouer(m.etabli, [...toile].reverse(), ENTREE.dedans, "linear", decal);
      jouer(m.po, [...loin].reverse(), ENTREE.dedans, "linear", decal);
      for (const el of m.etabli.querySelectorAll(".bienvenue, .porte-tableau, .bas-feu"))
        jouer(el, [{ opacity: 0 }, { opacity: 0, offset: 0.62 }, { opacity: 1 }], ENTREE.dedans, "ease-out", decal);
    }
    // Sa première image est posée (opacité 0, sous le rabat fermé) : l'établi peut redevenir visible, dans la même tâche, avant toute peinture.
    vue.classList.remove("entree-en-cours");
    derniere.finished.then(finir, () => {});      // (un onglet caché la suspend : elle reprend avec lui)
  } };
  entree = moi;
  return moi;
}
