// Le décor du campement : une clairière en forêt, par une nuit bleue. Le ciel, la lune voilée, trois plans de collines et de sapins
// dans la brume, un sol d'herbe sombre au grain discret ; puis, une fois chacun à sa place, les sentiers vers les tentes et la forge
// et le décor vivant (souches, tas de bûches, buissons, touffes, cailloux plats, lucioles), jamais sous un avatar, un nom, une tente, la
// forge ou le feu. Le feu n'est pas dessiné ici et rien ne se pose sur lui : ni halo, ni aire de terre, il reste tel quel (campement.js).
// Tout est en pixels de la scène, à l'échelle e de campement.js : le décor suit la largeur, du téléphone au grand écran.
const R = (n) => { const x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };
const f = (x) => String(Math.round(x * 10) / 10), P = (x, y) => f(x) + " " + f(y), cl = (x) => Math.max(0, Math.min(1, x));
const el = (t, o, dedans) => { let s = "<" + t; for (const k in o) if (o[k] != null) s += " " + k + '="' + (typeof o[k] === "number" ? f(o[k]) : o[k]) + '"'; return dedans === undefined ? s + "/>" : s + ">" + dedans + "</" + t + ">"; };
const arrets = (l) => l.map(([o, c, a]) => el("stop", { offset: o, "stop-color": c, "stop-opacity": a })).join("");
const lin = (id, l) => el("linearGradient", { id, x1: 0, y1: 0, x2: 0, y2: 1 }, arrets(l));
const rad = (id, l) => el("radialGradient", { id }, arrets(l));
function lisse(pts) {
  let d = "M" + P(...pts[0]);
  for (let i = 0; i < pts.length - 1; i++) { const a = pts[i - 1] || pts[i], b = pts[i], c = pts[i + 1], g = pts[i + 2] || c; d += "C" + P(b[0] + (c[0] - a[0]) / 6, b[1] + (c[1] - a[1]) / 6) + " " + P(c[0] - (g[0] - b[0]) / 6, c[1] - (g[1] - b[1]) / 6) + " " + P(...c); }
  return d;
}
const ferme = (pts, bas) => lisse(pts) + "L" + P(pts.at(-1)[0], bas) + "L" + P(pts[0][0], bas) + "Z";
// Une crête de colline de x0 à x1 : un point par pas, toujours le même pour un même rang, pour que les alentours la continuent sans marche.
function crete(x0, x1, base, amp, pas, g) {
  const pts = [];
  for (let i = Math.floor(x0 / pas) - 1; i <= Math.ceil(x1 / pas) + 1; i++) pts.push([i * pas + (R(g + i) - 0.5) * pas * 0.5, base - amp * (0.3 + 0.7 * R(g + i * 3))]);
  return pts;
}
const bruit = (id, freq, oct, graine, [r, v, b], a, z) => el("filter", { id, x: 0, y: 0, width: "100%", height: "100%" }, el("feTurbulence", { type: "fractalNoise", baseFrequency: freq, numOctaves: oct, seed: graine, stitchTiles: "stitch" })
  + el("feColorMatrix", { values: `0 0 0 0 ${r} 0 0 0 0 ${v} 0 0 0 0 ${b} ${a} 0 0 0 ${z}` }));
const flou = (id, sd) => el("filter", { id, x: "-50%", y: "-100%", width: "200%", height: "300%" }, el("feGaussianBlur", { stdDeviation: sd }));
function pin(x, base, H) {
  let d = "";
  for (let k = 0; k < 3; k++) { const haut = base - H + k * H * 0.27, bas = haut + H * (0.38 + k * 0.05), l = H * 0.3 * (0.48 + k * 0.27);
    d += "M" + P(x, haut) + "Q" + P(x + l * 0.3, bas - H * 0.12) + " " + P(x + l, bas) + "Q" + P(x, bas - H * 0.06) + " " + P(x - l, bas) + "Q" + P(x - l * 0.3, bas - H * 0.12) + " " + P(x, haut) + "Z"; }
  return d + "M" + P(x - H * 0.025, base - H * 0.14) + "h" + f(H * 0.05) + "V" + f(base + 1) + "h" + f(-H * 0.05) + "Z";
}
function rangee(x0, x1, base, hmin, hmax, pas, g, garde, ondule = 0, w = x1 - x0) {
  let d = "", i = 0;
  for (let x = x0 - pas; x < x1 + pas; x += pas * (0.55 + 0.9 * R(g + i * 3.1))) { i++; if (garde && !garde(x / w)) continue; d += pin(x, base + ondule * Math.sin(x / w * 6.3 + g), hmin + (hmax - hmin) * R(g + i * 1.7)); }
  return d;
}
const brume = (id, y, hh, couleur, op, x0, l) => lin(id, [[0, couleur, 0], [0.5, couleur, op], [1, couleur, 0]]) + el("rect", { x: x0 - 10, y, width: l + 20, height: hh, fill: `url(#${id})` });
function nuage(x, y, L, H, couleur, op) {
  let s = "";
  for (let i = 0; i < 4; i++) s += el("ellipse", { cx: x + (i - 1.5) * L * 0.28 + (R(x + i) - 0.5) * L * 0.1, cy: y + (R(y + i) - 0.5) * H * 0.6, rx: L * (0.25 + 0.15 * R(x * i + 3)), ry: H * (0.5 + 0.4 * R(y * i + 1)) });
  return el("g", { fill: couleur, opacity: op, filter: "url(#d-flou)" }, s);
}
function etoiles(n, x0, l, ymin, ymax, garde, g) {
  let s = "";
  for (let i = 0; i < n; i++) {
    const x = x0 + R(g + i) * l, y = ymin + R(g + i + 500) * (ymax - ymin), r = 0.5 + R(g + i + 77) ** 3 * 1.3, op = (0.18 + R(g + i + 33) * 0.6).toFixed(2);
    if (!garde(x, y)) continue;
    s += r > 1.45 ? el("path", { d: "M" + P(x, y - r * 3) + "Q" + P(x, y) + " " + P(x + r * 3, y) + "Q" + P(x, y) + " " + P(x, y + r * 3) + "Q" + P(x, y) + " " + P(x - r * 3, y) + "Q" + P(x, y) + " " + P(x, y - r * 3) + "Z", opacity: op })
      : el("circle", { cx: x, cy: y, r, opacity: op });
  }
  return el("g", { fill: "#FFF4E4" }, s);
}

// La palette de la nuit bleue.
const C = { ciel: [[0, "#0A1029"], [0.5, "#131F45"], [0.85, "#22345F"], [1, "#2F4272"]], sol: ["#1B2E36", "#0A1018"], strate: "#4A706C", clair: [0.624, 0.753, 0.69],
  chemin: "#4A3B37", cheminC: "#76594A", herbe: "#2F4D4C", herbeClair: "#4F7262", feuillage: "#1A332F", feuillage2: "#24443D", feuillageClair: "#3D6653",
  ecorce: "#3B2B27", ecorceSombre: "#241A19", coupe: "#8E6C50", cerne: "#664B38", roche: "#323B4E", rocheClair: "#515C76", chaud: "#FFA25A", plan1: "#2B3C6C", plan2: "#1B294D", plan3: "#0F1730", bas: "#0D111D" };
const RACCORD = 46;      // téléphone : le bas de la scène se fond dans le fond de la page

// Les trois plans de la forêt, de x0 à x1 (la scène, ou ses alentours, qui les prolongent).
function plans(x0, x1, sol, e, devant) {
  const w = x1 - x0;
  return el("path", { d: ferme(crete(x0, x1, sol - 62 * e, 42 * e, 160 * e, 11), sol + 2), fill: C.plan1 }) + el("path", { d: rangee(x0, x1, sol - 58 * e, 12 * e, 26 * e, 9 * e, 13 + x0, null, 10 * e, w), fill: C.plan1 })
    + brume("d-brume1", sol - 66 * e, 64 * e, "#A7BBE8", 0.24, x0, w)
    + el("path", { d: ferme(crete(x0, x1, sol - 14 * e, 20 * e, 230 * e, 23), sol + 2), fill: C.plan2 }) + el("path", { d: rangee(x0, x1, sol - 10 * e, 46 * e, 92 * e, 19 * e, 31 + x0, null, 7 * e, w), fill: C.plan2 })
    + brume("d-brume2", sol - 30 * e, 42 * e, "#93A9DA", 0.16, x0, w)
    + el("path", { d: rangee(x0, x1, sol + 5, 92 * e, 165 * e, 28 * e, 41 + x0, devant, 0, w), fill: C.plan3 });
}

// Le sol : herbe sombre, strates douces en perspective et grain fin, de x0 sur une largeur l (points des strates tous les pas, au
// même rang d'un SVG à l'autre) ; le SVG imbriqué le coupe à l'horizon. Les alentours portent la même matière que la scène, pour qu'on
// ne voie pas où elle s'arrête quand on sort d'une tente.
function texture(x0, l, h, sol, e, pas) {
  const H = h - sol, zone = { x: x0, y: sol - 10 * e, width: l, height: H + 12 * e };
  let tex = el("rect", { ...zone, filter: "url(#d-strates)", opacity: 0.34 }) + el("rect", { ...zone, filter: "url(#d-taches)", opacity: 0.2 });
  for (let k = 0; k < 7; k++) {
    const t = ((k + 0.6) / 7) ** 1.5, yy = sol + H * t, pts = [];
    for (let q = Math.round(x0 / pas) - 1; q <= Math.round((x0 + l) / pas) + 1; q++) pts.push([q * pas, yy + (R(k * 13 + q) - 0.5) * 10 * e * (0.4 + t)]);
    tex += el("path", { d: ferme(pts, yy + (14 + 30 * t) * e), fill: k % 2 ? C.strate : "#000", opacity: k % 2 ? 0.1 : 0.12 });
  }
  tex += el("rect", { ...zone, filter: "url(#d-grain-c)", opacity: 0.09 }) + el("rect", { ...zone, filter: "url(#d-grain-s)", opacity: 0.16 });
  return el("svg", { x: x0, y: sol, width: l, height: H, viewBox: `${x0} ${sol} ${l} ${H}` }, tex);
}

// --- la lune : grande, détaillée (mers lunaires et cratères en relief), qui suit toute seule le cycle des jours ---
// Quatre belles formes, jamais la demi-lune droite du quartier. Par défaut, la date du jour choisit la forme (et le côté éclairé) ;
// ?lune=<phase> permet seulement de forcer une forme pour un aperçu.
export const PHASES_LUNE = {
  pleine:    { nom: "pleine lune",       fraction: 1 },
  gibbeuse:  { nom: "lune gibbeuse",     fraction: 0.76 },
  croissant: { nom: "croissant de lune", fraction: 0.27 },
  fin:       { nom: "croissant fin",     fraction: 0.13 },
};
const REF_NOUVELLE_LUNE = Date.UTC(2000, 0, 6, 18, 14, 0);
const MOIS_SYNODIQUE = 29.53058867;

// Où en est la lune dans son mois (0 = nouvelle lune, 0,5 = pleine lune) et de quel côté elle est éclairée.
export function calculPhaseReelle(date = new Date()) {
  const age = (((date.getTime() - REF_NOUVELLE_LUNE) / 86400000) % MOIS_SYNODIQUE + MOIS_SYNODIQUE) % MOIS_SYNODIQUE;
  const cycle = age / MOIS_SYNODIQUE;
  return { cycle, fraction: (1 - Math.cos(2 * Math.PI * cycle)) / 2, croissante: cycle < 0.5 };
}

// La forme du jour : pleine autour de la pleine lune, gibbeuse entre pleine et croissant, croissant, puis fin près de la nouvelle lune.
export function formeLuneDuJour(date = new Date()) {
  const { cycle, croissante } = calculPhaseReelle(date);
  const d = Math.abs(cycle - 0.5);      // distance à la pleine lune, en part de mois
  const forme = d < 0.08 ? "pleine" : d < 0.29 ? "gibbeuse" : d < 0.42 ? "croissant" : "fin";
  return { forme, croissante };
}

function phaseLuneUrl() {
  try {
    if (typeof location === "undefined") return null;
    const direct = new URLSearchParams(location.search).get("lune");
    if (direct && PHASES_LUNE[direct]) return direct;
    const q = location.hash.indexOf("?");
    if (q >= 0) {
      const viaHash = new URLSearchParams(location.hash.slice(q + 1)).get("lune");
      if (viaHash && PHASES_LUNE[viaHash]) return viaHash;
    }
  } catch (e) { /* hors navigateur */ }
  return null;
}

// La forme affichée : celle demandée par l'URL si elle existe, sinon celle du jour.
export function phaseLuneActive(date = new Date()) {
  return phaseLuneUrl() || formeLuneDuJour(date).forme;
}

export function geometrieLune(w, sol, e) {
  const tel = w < 700;
  let mr = (tel ? 30 : 34) * e;
  let mx = w * (tel ? 0.85 : 0.83);
  let my = Math.max(mr + 14 * e, sol * (tel ? 0.37 : 0.27));
  // Panorama du téléphone : à l'ouverture, centrée sur le feu, la lune est en haut à droite, sous l'en-tête et à droite du titre.
  // Elle fait partie du ciel : elle suit le paysage quand on le fait glisser.
  if (!tel && typeof window !== "undefined" && window.innerWidth < 800 && w >= 700) {
    const vue = window.innerWidth;
    mr = 30;
    mx = (w + vue) / 2 - mr - 8;
    my = mr + 18;
  }
  return { mx, my, mr };
}

// Mers lunaires : [dx, dy, rx, ry, rotDeg, opacité] en fractions du rayon.
const MERS_LUNAIRES = [
  [-0.24, -0.22, 0.36, 0.28, -18, 0.25],
  [ 0.16, -0.24, 0.26, 0.22,  14, 0.24],
  [ 0.36,  0.04, 0.28, 0.22, -12, 0.27],
  [ 0.56, -0.18, 0.15, 0.12,   8, 0.24],
  [-0.46,  0.14, 0.26, 0.32,  20, 0.22],
  [ 0.22,  0.32, 0.22, 0.16,  16, 0.20],
  [-0.08,  0.18, 0.20, 0.15, -10, 0.18],
];

// Cratères variés (grands, moyens, petits) répartis sur tout le disque, y compris côté croissant.
const CRATERES_LUNAIRES = [
  [-0.18,  0.46, 0.165, 1.00],
  [-0.36, -0.06, 0.145, 0.95],
  [ 0.42,  0.26, 0.135, 0.95],
  [ 0.58, -0.04, 0.105, 0.90],
  [ 0.22, -0.46, 0.105, 0.85],
  [-0.52, -0.42, 0.095, 0.85],
  [ 0.08,  0.06, 0.090, 0.80],
  [ 0.68,  0.22, 0.080, 0.85],
  [ 0.48, -0.42, 0.068, 0.80],
  [ 0.28,  0.58, 0.068, 0.80],
  [-0.64,  0.26, 0.065, 0.75],
  [-0.08, -0.58, 0.062, 0.75],
  [-0.40,  0.54, 0.058, 0.75],
  [ 0.72, -0.22, 0.055, 0.80],
  [ 0.14,  0.34, 0.052, 0.70],
];

function cheminTerminateur(mx, my, mr, frac, croissante) {
  const fCl = Math.max(0.02, Math.min(0.995, frac));
  const rx = Math.abs(1 - 2 * fCl) * mr;
  const term = fCl > 0.5 ? (croissante ? 1 : 0) : (croissante ? 0 : 1);
  return rx < 0.4 ? "M" + P(mx, my + mr) + "L" + P(mx, my - mr) : "M" + P(mx, my + mr) + "A" + P(rx, mr) + " 0 0 " + term + " " + P(mx, my - mr);
}

function cheminPhase(mx, my, mr, frac, croissante) {
  if (frac >= 0.995) return null;
  const fCl = Math.max(0.02, Math.min(0.995, frac));
  const rx = Math.abs(1 - 2 * fCl) * mr;
  const ext = croissante ? 1 : 0;
  const term = fCl > 0.5 ? (croissante ? 1 : 0) : (croissante ? 0 : 1);
  return "M" + P(mx, my - mr) + "A" + P(mr, mr) + " 0 0 " + ext + " " + P(mx, my + mr)
    + (rx < 0.4 ? "L" + P(mx, my - mr) + "Z" : "A" + P(rx, mr) + " 0 0 " + term + " " + P(mx, my - mr) + "Z");
}

function dessinCratere(mx, my, mr, [dx, dy, rRel, prof], lx, ly) {
  const cx = mx + dx * mr, cy = my + dy * mr, cr = rRel * mr;
  const dist = Math.hypot(dx, dy);
  const aplat = Math.max(0.58, Math.sqrt(Math.max(0, 1 - dist * dist * 0.78)));
  const ang = Math.atan2(dy, dx) * 180 / Math.PI;
  const n = Math.hypot(lx, ly), ux = lx / n, uy = ly / n;
  const rArc = cr * 0.94, aCentre = Math.atan2(-uy, -ux);
  const a1 = aCentre - 1.05, a2 = aCentre + 1.05;
  const arc = "M" + P(Math.cos(a1) * rArc, Math.sin(a1) * rArc) + "A" + P(rArc, rArc) + " 0 0 1 " + P(Math.cos(a2) * rArc, Math.sin(a2) * rArc);
  let g = "";
  if (rRel >= 0.09) g += el("circle", { cx: 0, cy: 0, r: cr * 1.13, fill: "#FFFDF6", opacity: (0.17 * prof).toFixed(2) });
  g += el("circle", { cx: 0, cy: 0, r: cr, fill: "#6D7690", opacity: (0.52 * prof).toFixed(2) });
  g += el("circle", { cx: -ux * cr * 0.19, cy: -uy * cr * 0.19, r: cr * 0.85, fill: "#D4CEBC", opacity: (0.62 * prof).toFixed(2) });
  g += el("path", { d: arc, fill: "none", stroke: "#FFFDF5", "stroke-width": Math.max(0.75, cr * 0.16), "stroke-linecap": "round", opacity: (0.72 * prof).toFixed(2) });
  return el("g", { class: "cratere-lunaire", transform: "translate(" + f(cx) + " " + f(cy) + ") rotate(" + f(ang) + ") scale(" + f(aplat) + " 1) rotate(" + f(-ang) + ")" }, g);
}

export function contenuLune(mx, my, mr, phase = phaseLuneActive(), e = 1, date = new Date()) {
  const p = PHASES_LUNE[phase] ? phase : formeLuneDuJour(date).forme;
  const frac = PHASES_LUNE[p].fraction, croissante = formeLuneDuJour(date).croissante;
  const lx = croissante ? 1 : -1, ly = -0.32;
  const haloR = mr * (3.1 + 2.9 * frac);
  const haloOp = 0.28 + 0.72 * frac;
  const chemin = cheminPhase(mx, my, mr, frac, croissante);
  const rot = "rotate(-12 " + f(mx) + " " + f(my) + ")";

  let defs = el("radialGradient", { id: "d-halo-lune" }, arrets([[0, "#DCE6FF", (0.38 * haloOp).toFixed(3)], [0.32, "#9DB4F0", (0.14 * haloOp).toFixed(3)], [1, "#9DB4F0", 0]]))
    + el("radialGradient", { id: "d-lune-surface", cx: croissante ? "64%" : "36%", cy: "36%", r: "68%" },
      arrets([[0, "#FBF6E8", 1], [0.58, "#ECE4CD", 1], [0.88, "#D5D0C0", 1], [1, "#B8B8BA", 1]]))
    + el("radialGradient", { id: "d-lune-cendree", cx: croissante ? "68%" : "32%", cy: "46%", r: "74%" },
      arrets([[0, "#2A3B66", 0.92], [0.65, "#1C294E", 0.94], [1, "#131D3B", 0.96]]))
    + el("clipPath", { id: "d-lune-disque" }, el("circle", { cx: mx, cy: my, r: mr }))
    + el("clipPath", { id: "d-lune-phase" }, chemin ? el("path", { d: chemin }) : el("circle", { cx: mx, cy: my, r: mr }));

  let mers = "";
  for (const [dx, dy, rx, ry, rotM, op] of MERS_LUNAIRES) {
    mers += el("ellipse", { cx: mx + dx * mr, cy: my + dy * mr, rx: rx * mr, ry: ry * mr,
      transform: "rotate(" + rotM + " " + f(mx + dx * mr) + " " + f(my + dy * mr) + ")", fill: "#8E98B2", opacity: op });
  }
  let crateres = "";
  for (const c of CRATERES_LUNAIRES) crateres += dessinCratere(mx, my, mr, c, lx, ly);

  let cendree = "";
  if (frac < 0.995) {
    cendree = el("g", { class: "lune-cendree", "clip-path": "url(#d-lune-disque)" },
      el("circle", { cx: mx, cy: my, r: mr, fill: "url(#d-lune-cendree)" })
      + el("g", { opacity: 0.14 }, mers)
      + el("circle", { cx: mx, cy: my, r: mr - 0.5, fill: "none", stroke: "#7C93C8", "stroke-width": Math.max(0.6, 0.75 * e), opacity: 0.15 }));
  }

  let terminateur = "";
  if (frac < 0.995) {
    terminateur = el("path", { d: cheminTerminateur(mx, my, mr, frac, croissante), fill: "none", stroke: "#182344",
      "stroke-width": mr * 0.13, opacity: 0.42, filter: "url(#d-flou-s)" });
  }
  const eclairee = el("g", { class: "lune-eclairee", "clip-path": "url(#d-lune-phase)" },
    el("circle", { cx: mx, cy: my, r: mr, fill: "url(#d-lune-surface)" })
    + el("g", { class: "mers-lunaires" }, mers)
    + el("g", { class: "crateres-lunaires" }, crateres)
    + terminateur
    + el("circle", { cx: mx, cy: my, r: mr - 0.4, fill: "none", stroke: "#FFFDF6", "stroke-width": Math.max(0.7, 0.9 * e), opacity: 0.32 }));

  const halo = el("circle", { cx: mx, cy: my, r: haloR, fill: "url(#d-halo-lune)" });
  const voile = el("ellipse", { cx: mx - mr * 0.35, cy: my + mr * 0.84, rx: mr * 2.2, ry: mr * 0.2, fill: "#4F649A", opacity: 0.28, filter: "url(#d-flou-s)" });
  return "<defs>" + defs + "</defs>" + halo + el("g", { transform: rot }, cendree + eclairee) + voile;
}

export function dessinerLune(mx, my, mr, phase = phaseLuneActive(), e = 1, date = new Date()) {
  const p = PHASES_LUNE[phase] ? phase : formeLuneDuJour(date).forme;
  return el("g", { id: "decor-lune", class: "decor-lune", "data-phase-lune": p }, contenuLune(mx, my, mr, p, e, date));
}

// Le fond de la scène (campement.js l'enveloppe dans son SVG) : ciel, lune, nuages, forêt, sol texturé.
export function fondForet(w, h, sol, e, titreBas, phase = phaseLuneActive()) {
  const tel = w < 700, cx = w / 2, { mx, my, mr } = geometrieLune(w, sol, e);
  const loinDuTitre = (x, y) => !(Math.abs(x - cx) < Math.min(w * 0.36, 330) && y < titreBas) && Math.hypot(x - mx, y - my) > mr * 1.9;
  let s = "<defs>" + flou("d-flou", 9 * e) + flou("d-flou-s", 3 * e) + lin("d-ciel", C.ciel) + lin("d-sol", [[0, C.sol[0]], [1, C.sol[1]]])
    + lin("d-raccord", [[0, C.bas, 0], [1, C.bas, 1]])
    + bruit("d-strates", "0.0022 0.055", 3, 4, [0.29, 0.439, 0.424], 2.2, -1.08) + bruit("d-taches", "0.012 0.02", 2, 9, [0, 0, 0], 2.2, -1)
    + bruit("d-grain-c", "0.85", 2, 7, C.clair, 3, -1.62) + bruit("d-grain-s", "0.9", 2, 3, [0, 0, 0], -3, 1.38) + "</defs>";
  s += el("rect", { width: w, height: sol + 6, fill: "url(#d-ciel)" }) + etoiles(tel ? 40 : 90, 0, w, 0, sol * 0.8, loinDuTitre, 7);
  s += nuage(w * 0.18, sol * 0.36, 300 * e, 16 * e, "#6E84BC", 0.16) + nuage(w * 0.62, sol * 0.2, 260 * e, 12 * e, "#6E84BC", 0.13) + nuage(w * 0.45, sol * 0.55, 380 * e, 14 * e, "#5A6EA4", 0.14);
  s += dessinerLune(mx, my, mr, phase, e);
  s += '<g class="ciel-filantes"></g>';      // les étoiles filantes passent ici : au-dessus des étoiles, sous les collines et les sapins
  s += plans(0, w, sol, e, (u) => u < 0.25 || u > 0.75);
  const H = h - sol;
  s += el("rect", { y: sol, width: w, height: H, fill: "url(#d-sol)" }) + texture(0, w, h, sol, e, w / 8);
  if (tel) s += el("rect", { y: h - RACCORD * e, width: w, height: RACCORD * e + 1, fill: "url(#d-raccord)" });
  return s;
}

// Au-delà des bords : le même ciel, la même forêt et le même sol, pour qu'on voie le campement de loin (par l'entrée d'une tente).
export function alentoursForet(w, h, sol, e) {
  const garde = (x, y) => x < 0 || x > w || y < 0;
  return el("rect", { x: -w, y: -h, width: 3 * w, height: h, fill: C.ciel[0][1] }) + el("rect", { x: -w, y: 0, width: 3 * w, height: sol + 6, fill: "url(#d-ciel-loin)" })
    + etoiles(120, -w, 3 * w, -h * 0.8, sol * 0.8, garde, 300) + plans(-w, 2 * w, sol, e, null)
    + el("rect", { x: -w, y: sol, width: 3 * w, height: h - sol, fill: "url(#d-sol-loin)" }) + texture(-w, 3 * w, h, sol, e, w / 8)
    + (w < 700 ? el("rect", { x: -w, y: h - RACCORD * e, width: 3 * w, height: RACCORD * e + 1, fill: "url(#d-raccord-loin)" }) : "")
    + el("rect", { x: -w, y: h, width: 3 * w, height: h, fill: w < 700 ? C.bas : C.sol[1] });
}
export const defsAlentours = () => lin("d-ciel-loin", C.ciel) + lin("d-sol-loin", [[0, C.sol[0]], [1, C.sol[1]]]) + lin("d-raccord-loin", [[0, C.bas, 0], [1, C.bas, 1]])
  + flou("d-flou", 9) + flou("d-flou-s", 3);

// --- le décor vivant, posé au sol ---
const ombre = (x, y, rx, ry, op = 0.34) => el("ellipse", { cx: x, cy: y, rx, ry, fill: "#03050B", opacity: op });
const OBJ = {
  souche(x, y, k, lx) { const W = 14 * k, H = 12 * k;
    return ombre(x - lx * 4 * k, y + 1.5 * k, W * 1.7, 4.5 * k)
      + el("path", { d: "M" + P(x - W - 5 * k, y + k) + "Q" + P(x - W, y - k) + " " + P(x - W, y - H) + "H" + f(x + W) + "Q" + P(x + W, y - k) + " " + P(x + W + 5 * k, y + k) + "Q" + P(x, y + 4 * k) + " " + P(x - W - 5 * k, y + k) + "Z", fill: C.ecorce })
      + el("path", { d: "M" + P(x - W * 0.55, y - H * 0.85) + "v" + f(H * 0.75) + "M" + P(x + W * 0.15, y - H * 0.9) + "v" + f(H * 0.85) + "M" + P(x + W * 0.6, y - H * 0.7) + "v" + f(H * 0.5), stroke: C.ecorceSombre, "stroke-width": 1.3 * k, "stroke-linecap": "round" })
      + el("path", { d: "M" + P(x + lx * W * 0.92, y - H) + "V" + f(y - 1.5 * k), stroke: C.chaud, "stroke-width": 1.8 * k, opacity: 0.5, "stroke-linecap": "round" })
      + el("ellipse", { cx: x, cy: y - H, rx: W, ry: 5 * k, fill: C.coupe }) + el("ellipse", { cx: x, cy: y - H, rx: W * 0.62, ry: 3 * k, fill: "none", stroke: C.cerne, "stroke-width": k })
      + el("ellipse", { cx: x, cy: y - H, rx: W * 0.28, ry: 1.4 * k, fill: "none", stroke: C.cerne, "stroke-width": k })
      + el("path", { d: "M" + P(x - W * 0.8, y - H - 2.2 * k) + "q" + P(W * 0.8, -3.4 * k) + " " + P(W * 1.6, 0), stroke: C.chaud, "stroke-width": k, fill: "none", opacity: 0.35 }); },
  tas(x, y, k, lx) { const r = 6 * k, pos = [[-2.1, 0], [0, 0], [2.1, 0], [-1.05, -1.75], [1.05, -1.75], [0, -3.5]];
    let s = ombre(x + 6 * k, y + 2 * k, 26 * k, 5 * k);
    for (const [a, b] of pos) { const cx = x + a * r, cy = y - r + b * r; s += el("path", { d: "M" + P(cx, cy - r) + "l" + P(13 * k, -5 * k) + "v" + f(2 * r) + "l" + P(-13 * k, 5 * k) + "Z", fill: C.ecorceSombre }); }
    for (const [a, b] of pos) { const cx = x + a * r, cy = y - r + b * r;
      s += el("ellipse", { cx, cy, rx: r * 0.96, ry: r, fill: C.ecorce }) + el("ellipse", { cx, cy, rx: r * 0.76, ry: r * 0.8, fill: C.coupe }) + el("ellipse", { cx, cy, rx: r * 0.4, ry: r * 0.42, fill: "none", stroke: C.cerne, "stroke-width": 0.9 * k });
      if (lx * a >= 0) s += el("path", { d: "M" + P(cx + lx * r * 0.2, cy - r * 0.7) + "a" + P(r * 0.75, r * 0.8) + " 0 0 " + (lx > 0 ? 1 : 0) + " " + P(lx * r * 0.5, r * 1.2), stroke: C.chaud, "stroke-width": 1.1 * k, fill: "none", opacity: 0.45 }); }
    return s; },
  buisson(x, y, k, lx) { const L = [[-12, -8, 10], [12, -7, 10], [0, -13, 13], [-5, -4, 9], [6, -4, 9]];
    let s = ombre(x, y + k, 24 * k, 5 * k);
    for (const [a, b, r] of L) s += el("circle", { cx: x + a * k, cy: y + b * k, r: r * k, fill: C.feuillage });
    for (const [a, b, r] of L.slice(0, 3)) s += el("circle", { cx: x + (a - 1.5) * k, cy: y + (b - 3) * k, r: r * 0.62 * k, fill: C.feuillage2 });
    return s + el("circle", { cx: x - 2.5 * k, cy: y - 18 * k, r: 5 * k, fill: C.feuillageClair, opacity: 0.8 })
      + el("path", { d: "M" + P(x + lx * 21 * k, y - 4 * k) + "Q" + P(x + lx * 24 * k, y - 14 * k) + " " + P(x + lx * 12 * k, y - 20 * k), stroke: C.chaud, "stroke-width": 1.8 * k, fill: "none", opacity: 0.4, "stroke-linecap": "round" }); },
  touffe(x, y, k, lx) { let s = "";
    for (let i = -2; i <= 2; i++) { const hh = (8 + 3 * (2 - Math.abs(i))) * k; s += el("path", { d: "M" + P(x + i * 1.6 * k, y) + "q" + P(i * 1.2 * k, -hh * 0.6) + " " + P(i * 3.4 * k + (R(x + i) - 0.5) * 3 * k, -hh), stroke: i * lx > 0 ? C.herbeClair : C.herbe, "stroke-width": 1.5 * k, fill: "none", "stroke-linecap": "round" }); }
    return s; },
  caillou(x, y, k, lx) { const a = 11 * k, b = 4.4 * k;
    return ombre(x, y + 1.2 * k, a * 1.1, b * 0.9) + el("ellipse", { cx: x, cy: y, rx: a, ry: b, fill: C.roche }) + el("ellipse", { cx: x - lx * a * 0.04, cy: y - b * 0.25, rx: a * 0.86, ry: b * 0.68, fill: C.rocheClair })
      + el("path", { d: "M" + P(x + lx * a * 0.1, y - b * 0.7) + "q" + P(lx * a * 0.4, -b * 0.15) + " " + P(lx * a * 0.75, b * 0.25), stroke: C.chaud, "stroke-width": 1.1 * k, fill: "none", opacity: 0.5, "stroke-linecap": "round" }); },
  galets(x, y, k) { let s = "";
    for (const [a, b, r] of [[0, 0, 4], [7, 1.5, 2.8], [-6, 2, 2.4], [3, 3.5, 2]]) s += el("ellipse", { cx: x + a * k, cy: y + b * k, rx: r * k, ry: r * 0.6 * k, fill: C.roche }) + el("ellipse", { cx: x + a * k, cy: y + (b - 0.6) * k, rx: r * 0.7 * k, ry: r * 0.35 * k, fill: C.rocheClair });
    return s; },
};
const TAILLE = { souche: [20, 20], tas: [24, 26], buisson: [24, 30], touffe: [9, 13], caillou: [12, 6], galets: [10, 6], luciole: [5, 5] };
// [objet, x (part de la largeur), profondeur (0 : l'horizon, 1 : le bas de la scène), taille]
const OBJETS = [["tas", 0.05, 0.2, 1.1], ["souche", 0.16, 0.4, 1.05], ["buisson", 0.02, 0.5, 1.35], ["caillou", 0.35, 0.22, 1], ["souche", 0.8, 0.22, 0.9], ["buisson", 0.965, 0.47, 1.4],
  ["tas", 0.88, 0.62, 1.2], ["souche", 0.72, 0.58, 1.1], ["buisson", 0.09, 0.93, 1.6], ["caillou", 0.24, 0.72, 1.2], ["caillou", 0.8, 0.9, 1.3], ["buisson", 0.63, 0.3, 0.9], ["galets", 0.42, 0.42, 1],
  ["galets", 0.9, 0.36, 1], ["buisson", 0.97, 0.8, 1.5], ["souche", 0.96, 0.98, 1.3], ["caillou", 0.67, 0.44, 0.9], ["tas", 0.3, 0.9, 1.3], ["buisson", 0.86, 0.12, 0.8], ["galets", 0.12, 0.66, 1.1],
  ["buisson", 0.5, 0.08, 0.7], ["souche", 0.33, 0.05, 0.75]];
const REMPLIR = ["caillou", "galets", "buisson", "souche", "galets", "tas"];

// Une dalle plate posée au sol : ombre dessous, forme irrégulière aux coins arrondis, teinte minérale variée, reflet sur le bord
// du haut (chaud près du feu, lunaire plus loin). k : échelle de perspective ; rot : légère rotation.
const DALLES = ["#3B4459", "#434B5E", "#4A4A58", "#3F4756", "#4E4C55"];
function dalle(x, y, k, rot, g, chaleur) {
  const a = 15.5 * k, b = 5.5 * k, cs = Math.cos(rot), sn = Math.sin(rot), n = 7, pts = [];
  for (let i = 0; i < n; i++) { const t = i / n * Math.PI * 2, r = 0.86 + R(g + i * 2.3) * 0.22, px = Math.cos(t) * a * r, py = Math.sin(t) * b * r; pts.push([x + px * cs - py * sn, y + px * sn + py * cs]); }
  const arrondi = (q) => { let d = "M" + P((q[n - 1][0] + q[0][0]) / 2, (q[n - 1][1] + q[0][1]) / 2); for (let i = 0; i < n; i++) { const p = q[i], s = q[(i + 1) % n]; d += "Q" + P(...p) + " " + P((p[0] + s[0]) / 2, (p[1] + s[1]) / 2); } return d + "Z"; };
  const ton = DALLES[Math.floor(R(g + 40) * DALLES.length)];
  let s = el("ellipse", { cx: x + 0.6 * k, cy: y + 2.4 * k, rx: a * 1.08, ry: b * 0.95, fill: "#03050B", opacity: 0.34 });
  s += el("path", { d: arrondi(pts), fill: "#23283A", transform: "translate(0 " + f(1.6 * k) + ")" });      // la petite épaisseur de la dalle, sous la face du dessus
  s += el("path", { d: arrondi(pts), fill: ton });
  const haut = pts.filter((p) => p[1] < y - b * 0.25).sort((p, q) => p[0] - q[0]);
  if (haut.length > 1) s += el("path", { d: "M" + haut.map((p) => P(p[0], p[1] + 0.7 * k)).join("L"), stroke: chaleur > 0.45 ? "#D8A278" : "#A9B8DA", "stroke-width": 1 * k, fill: "none", opacity: 0.35 + 0.25 * chaleur, "stroke-linecap": "round" });
  return s;
}

// Un sentier de terre de A à B, qui s'élargit en approchant (perspective) et naît en douceur au bord du feu.
function sentier(A, B, courbe, large, g) {
  const dx = B[0] - A[0], dy = B[1] - A[1], L = Math.hypot(dx, dy) || 1, mx = (A[0] + B[0]) / 2 - dy / L * courbe * L, my = (A[1] + B[1]) / 2 + dx / L * courbe * L;
  const pt = (t) => [(1 - t) ** 2 * A[0] + 2 * (1 - t) * t * mx + t * t * B[0], (1 - t) ** 2 * A[1] + 2 * (1 - t) * t * my + t * t * B[1]];
  const G = [], D = [], N = 26;
  for (let i = 0; i <= N; i++) {
    const t = i / N, p = pt(t), a = pt(Math.min(1, t + 0.01)), b = pt(Math.max(0, t - 0.01)), l = Math.hypot(a[1] - b[1], a[0] - b[0]) || 1, nx = -(a[1] - b[1]) / l, ny = (a[0] - b[0]) / l;
    const wv = large(p[1]) * (1 + 0.16 * Math.sin(t * 9 + g)) * Math.min(1, t / 0.18) * (t > 0.9 ? 1 - (t - 0.9) * 4 : 1);
    G.push([p[0] + nx * wv, p[1] + ny * wv * 0.55]); D.push([p[0] - nx * wv, p[1] - ny * wv * 0.55]);
  }
  return { d: lisse(G.concat(D.reverse())) + "Z", bords: G.concat(D) };
}

// Ce qui se pose au sol une fois chacun à sa place (campement.js le redessine quand les places changent). v : la veillée.
// Rend un SVG, ou null si la veillée n'est pas encore mesurable.
export function decorSol(v, w, h, sol, e) {
  const rv = v.getBoundingClientRect(), z = rv.width / (v.clientWidth || 1);
  if (!rv.width || !rv.height) return null;
  const bx = (n) => { const r = n.getBoundingClientRect(); return { x: (r.left - rv.left) / z, y: (r.top - rv.top) / z, w: r.width / z, h: r.height / z }; };
  const obs = [], noms = [];
  for (const n of v.querySelectorAll(".autour, .tente svg, #forge, .feu-majordome, .buche, :scope > :not(.scene):not(.place-feu):not(.bienvenue)")) { const b = bx(n); if (b.w > 2 && b.h > 2) obs.push(b); }
  for (const n of v.querySelectorAll(".nom-feu, .ecriteau")) { const b = bx(n); if (b.w > 2 && b.h > 2) { b.h += 16; obs.push(b); noms.push(b); } }      // un nom peut gagner une ligne
  const feu = v.querySelector(".feu-majordome"), fb = feu ? bx(feu) : { x: w / 2 - 52 * e, y: sol - 64 * e, w: 104 * e, h: 141 * e };
  const fx = fb.x + fb.w / 2, fy = fb.y + fb.h * 0.9, H = Math.max(1, h - sol);
  const persp = (y) => e * (0.5 + 0.78 * cl((y - sol) / H));
  // Les sentiers : du bord du feu (jamais dessous) vers chaque tente, la forge et le bas de la scène.
  const cibles = [];
  for (const n of v.querySelectorAll(".place-feu .tente svg")) { const b = bx(n); if (b.y + b.h < h - 4) cibles.push([b.x + b.w * 0.5, b.y + b.h * 0.96]); }
  // Vers la forge, descendue en bas à gauche : le sentier arrive devant le Forgeron, juste à sa droite (côté feu), sans passer derrière le four.
  const fo = v.querySelector("#forge");
  if (fo?.offsetWidth) {
    const b = bx(fo), fp = fo.querySelector(".forge-perso"), pb = fp?.offsetWidth ? bx(fp) : null;
    // Forge déplacée : le sentier arrive toujours du côté du feu (à droite du Forgeron quand elle est à gauche, comme par défaut ;
    // à sa gauche quand elle est passée à droite du feu ; devant lui quand elle est sous le feu ou au-dessus).
    if (pb) {
      const pcx = pb.x + pb.w / 2, pcy = pb.y + pb.h * 0.8, ecart = fx - pcx;
      if (Math.abs(ecart) >= 30 * e) cibles.push([ecart > 0 ? pb.x + pb.w + 12 * e : pb.x - 12 * e, pcy]);
      else cibles.push([pcx, fy > pcy ? pb.y + pb.h + 10 * e : pb.y - 10 * e]);
    } else {
      const bcx = b.x + b.w / 2, bcy = b.y + b.h * 0.88, ecart = fx - bcx;
      if (Math.abs(ecart) >= 30 * e) cibles.push([ecart > 0 ? b.x + b.w * 0.62 : b.x + b.w * 0.38, bcy]);
      else cibles.push([bcx, fy > bcy ? b.y + b.h + 10 * e : b.y - 10 * e]);
    }
  }
  cibles.push([w / 2 + 40 * e, h + 30]);
  const large = (y) => e * (5 + 22 * cl((y - sol) / H * 1.3)), chemins = [];
  let s = "";
  // Les chemins pavés : un lit de terre battue discret et fondu, puis des dalles plates posées le long, en perspective.
  const lit = [];
  cibles.forEach((b, i) => {
    const a = Math.atan2((b[1] - fy) / (28 * e), (b[0] - fx) / (70 * e)), depart = [fx + Math.cos(a) * 70 * e, fy + Math.sin(a) * 28 * e], sens = (b[0] < fx ? 1 : -1) * 0.1;
    const ch = sentier(depart, b, sens, large, i * 3 + 1); chemins.push({ ...ch, depart, b, sens, i });
    lit.push(el("path", { d: sentier(depart, b, sens, (y) => large(y) * 1.25, i * 3 + 1).d, fill: C.chemin, opacity: 0.16 })
      + el("path", { d: ch.d, fill: C.chemin, opacity: 0.22 }) + el("path", { d: sentier(depart, b, sens, (y) => large(y) * 0.5, i * 3 + 1).d, fill: C.cheminC, opacity: 0.1 }));
  });
  s += flou("d-lit", 2.2 * e) + el("g", { filter: "url(#d-lit)" }, lit.join(""));
  const dallesPosees = [];
  let dalles = "";
  chemins.forEach(({ depart, b, sens, i }) => {
    const dx = b[0] - depart[0], dy = b[1] - depart[1], L = Math.hypot(dx, dy) || 1, mx = (depart[0] + b[0]) / 2 - dy / L * sens * L, my = (depart[1] + b[1]) / 2 + dx / L * sens * L;
    const pt = (t) => [(1 - t) ** 2 * depart[0] + 2 * (1 - t) * t * mx + t * t * b[0], (1 - t) ** 2 * depart[1] + 2 * (1 - t) * t * my + t * t * b[1]];
    let t = 0.02, pas = 0;
    while (t < 0.99 && pas < 60) {
      const p = pt(t), q = pt(Math.min(1, t + 0.01)), g = i * 97 + pas * 3.1, k = persp(p[1]) * (0.9 + R(g) * 0.25), ang = Math.atan2(q[1] - p[1], q[0] - p[0]);
      const cote = large(p[1]) * 0.42 * (R(g + 1) - 0.5) * 2, x = p[0] - Math.sin(ang) * cote, y = p[1] + Math.cos(ang) * cote * 0.55 + (R(g + 2) - 0.5) * 3 * k;
      const doublon = dallesPosees.some(([px, py, pk]) => Math.hypot(px - x, (py - y) * 1.6) < 7.5 * Math.max(pk, k));
      if (!doublon && y > sol + 2) {      // les dalles passent aussi sous les noms : le chemin reste continu
        dallesPosees.push([x, y, k]);
        const chaleur = cl(1 - Math.hypot(x - fx, (y - fy) * 2) / (190 * e));
        dalles += dalle(x, y, k, (R(g + 3) - 0.5) * 0.16, g, chaleur);      // grand axe presque horizontal : une dalle posée à plat
        if (R(g + 5) > 0.45) { const c2 = (R(g + 6) < 0.5 ? -1 : 1) * 17 * k; dalles += el("ellipse", { cx: x + c2, cy: y + 2.4 * k, rx: 2.2 * k, ry: 1.2 * k, fill: C.rocheClair, opacity: 0.5 }); }
        if (R(g + 7) > 0.55) { const c3 = (R(g + 8) < 0.5 ? -1 : 1) * 16 * k; dalles += OBJ.touffe(x + c3, y + 3 * k, k * 0.55, c3 < 0 ? 1 : -1); }
      }
      t += (12 * k + 5 * e * (0.8 + R(g + 4) * 0.4)) / L; pas++;
    }
  });
  s += dalles;
  s = el("svg", { y: sol, width: w, height: H, viewBox: `0 ${sol} ${w} ${H}` }, s);      // coupés à l'horizon
  // Les objets : aucun sous un nom, un avatar, une tente, la forge ou le feu, ni l'un sur l'autre.
  const poses = [], liste = [];
  const libre = (b, seulNoms) => (seulNoms ? noms : obs.concat(poses)).every((o) => !(b.x < o.x + o.w + 4 && b.x + b.w > o.x - 4 && b.y < o.y + o.h + 4 && b.y + b.h > o.y - 4))
    && b.x > -b.w * 0.4 && b.x + b.w < w + b.w * 0.4 && b.y + b.h < h - 2;
  const poser = (type, x, y, taille, seulNoms) => {
    const k = persp(y) * taille, [a, c] = TAILLE[type], b = { x: x - a * k, y: y - c * k, w: a * 2 * k, h: c * k + 4 * k };
    if (!libre(b, seulNoms)) return false;
    poses.push(b); liste.push([y, type, x, k]); return true;
  };
  for (const [type, x, p, t] of OBJETS) poser(type, x * w, sol + p * H, t);
  for (let i = 0; i < 26; i++) poser("buisson", (i + 0.5 * R(i + 3)) / 26 * w, sol + (2 + R(i) * 8) * e, 0.55 + R(i + 8) * 0.35, true);      // la lisière
  for (let i = 1, n = 0; i < 260 && n < (w < 700 ? 5 : 14); i++) if (poser(REMPLIR[i % REMPLIR.length], R(i * 7 + 1000) * w, sol + (0.08 + 0.92 * R(i * 11 + 2000)) * H, 0.8 + 0.5 * R(i + 3000))) n++;
  for (let i = 0; i < 70; i++) poser("touffe", R(i + 300) * w, sol + (0.03 + 0.97 * R(i + 400) ** 0.9) * H, 0.9 + R(i + 5) * 0.5);
  liste.sort((a, b) => a[0] - b[0]);
  s += liste.map(([y, type, x, k]) => { const d = OBJ[type](x, y, k, x < fx ? 1 : -1); return type === "souche" || type === "tas" ? el("g", { class: "decor-" + type, "data-x": x, "data-y": y, "data-k": k }, d) : d; }).join("");
  // Les lucioles, sur les côtés : elles clignent doucement (pas en mode calme, app.css).
  for (let i = 0; i < 14; i++) {
    const x = (R(i + 800) < 0.5 ? R(i + 810) * 0.3 : 0.7 + R(i + 810) * 0.3) * w, y = sol - 30 * e + R(i + 820) * H * 0.55, b = { x: x - 5 * e, y: y - 5 * e, w: 10 * e, h: 10 * e };
    if (!libre(b)) continue;
    poses.push(b);
    s += el("g", { class: "luciole-camp", "data-x": x, "data-y": y, style: `animation-delay:-${f(R(i + 830) * 6)}s` }, el("circle", { cx: x, cy: y, r: 4.5 * e, fill: "#FFD978", opacity: 0.16, filter: "url(#d-flou-s)" }) + el("circle", { cx: x, cy: y, r: 1.2 * e, fill: "#FFE7A3", opacity: 0.85 }));
  }
  return `<svg class="decor-sol" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">${s}</svg>`;
}

// --- l'étoile filante : rare (une chance sur cinq toutes les heures), discrète, tout au fond du ciel ---
// Elle traverse le haut du ciel en diagonale douce, derrière les collines, les sapins, le titre et le campement, puis s'efface.
// Rien en mode calme, rien quand l'onglet est caché, rien si le campement n'est plus à l'écran.
// Aperçu sans attendre : ?etoile=1 dans l'adresse, ou window.flamouEtoileFilante() dans la console.
export const CHANCE_ETOILE_FILANTE = 0.2;
export const PERIODE_ETOILE_FILANTE = 3600000;
const DELAI_APERCU_ETOILE = 1200;
let minuteurEtoile = 0, apercuEtoile = 0, etoileEnVol = false;

const calmeEtoile = () => document.body.classList.contains("moins-animations") || matchMedia("(prefers-reduced-motion: reduce)").matches;

// La couche du ciel de la scène à l'écran (pas celle d'un campement vu de loin, caché derrière une tente).
function coucheCiel() {
  const scene = document.getElementById("scene");
  if (!scene || !scene.isConnected || scene.closest("[inert]")) return null;
  const couche = scene.querySelector(":scope > svg > g.ciel-filantes");
  return couche ? { scene, couche } : null;
}

export function etoileFilante() {
  if (typeof document === "undefined" || document.hidden || calmeEtoile() || etoileEnVol) return false;
  const ou = coucheCiel();
  if (!ou) return false;
  const { scene, couche } = ou, svg = couche.parentNode;
  const w = Number(svg.getAttribute("width")) || scene.clientWidth, h = Number(svg.getAttribute("height")) || scene.clientHeight;
  const ciel = svg.querySelector("rect");
  const sol = ciel ? Math.max(80, Number(ciel.getAttribute("height")) - 6) : h * 0.6;
  const L = 180 + Math.random() * 100, duree = 900 + Math.random() * 200;
  const droite = Math.random() < 0.5, pente = 0.16 + Math.random() * 0.2;      // diagonale douce vers le bas, à droite ou à gauche
  const ux = (droite ? 1 : -1) / Math.hypot(1, pente), uy = pente / Math.hypot(1, pente), deg = Math.atan2(uy, ux) * 180 / Math.PI;
  const x0 = droite ? w * (0.05 + Math.random() * 0.4) : w * (0.55 + Math.random() * 0.4), y0 = sol * (0.03 + Math.random() * 0.28);
  const ep = w < 700 ? 1.6 : 2.3;
  // La traînée : un fuseau effilé, transparent à la queue, blanc bleuté vers la tête, avec un petit halo autour de la tête.
  const trainee = "M0 0Q" + P(L * 0.62, -ep * 0.55) + " " + P(L, 0) + "Q" + P(L * 0.62, ep * 0.55) + " 0 0Z";
  const g = document.createElementNS("http://www.w3.org/2000/svg", "g");
  g.setAttribute("class", "etoile-filante");
  g.setAttribute("opacity", "0");
  g.innerHTML = `<defs><linearGradient id="d-filante" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="${f(L)}" y2="0">`
    + arrets([[0, "#DCECFF", 0], [0.55, "#DCECFF", 0.28], [0.9, "#DCECFF", 0.8], [1, "#FFFDF5", 1]]) + "</linearGradient>"
    + rad("d-filante-tete", [[0, "#FFFDF5", 0.9], [0.35, "#DCECFF", 0.35], [1, "#DCECFF", 0]]) + "</defs>"
    + el("path", { d: trainee, fill: "url(#d-filante)" })
    + el("circle", { cx: L, r: 11, fill: "url(#d-filante-tete)" }) + el("circle", { cx: L, r: 2.8, fill: "#FFFDF5" });
  couche.appendChild(g);
  etoileEnVol = true;
  window.dispatchEvent(new CustomEvent("flamou:etoile", { detail: { x0, y0, x1: x0 + ux * L, y1: y0 + uy * L, duree } }));
  const debut = performance.now();
  const fin = () => { g.remove(); etoileEnVol = false; };
  const image = (t) => {
    if (!g.isConnected) { etoileEnVol = false; return; }      // la scène a été redessinée entre-temps
    const u = Math.min(1, (t - debut) / duree), avance = 1 - (1 - u) ** 1.6;
    const x = x0 + ux * L * avance, y = y0 + uy * L * avance;
    g.setAttribute("transform", `translate(${f(x - ux * L)} ${f(y - uy * L)}) rotate(${f(deg)})`);
    g.setAttribute("opacity", f(u < 0.18 ? u / 0.18 : u > 0.68 ? (1 - u) / 0.32 : 1));
    if (u < 1 && !document.hidden) requestAnimationFrame(image); else fin();
  };
  requestAnimationFrame(image);
  return true;
}

function apercuEtoileDemande() {
  try {
    if (new URLSearchParams(location.search).get("etoile") === "1") return true;
    const q = location.hash.indexOf("?");
    return q >= 0 && new URLSearchParams(location.hash.slice(q + 1)).get("etoile") === "1";
  } catch (e) { return false; }
}

// Un seul minuteur horaire, même si le campement est redessiné ou rouvert : le module n'est chargé qu'une fois, et on ne le relance pas.
export function veillerEtoilesFilantes() {
  if (typeof document === "undefined" || minuteurEtoile) return;
  minuteurEtoile = setInterval(() => { if (Math.random() < CHANCE_ETOILE_FILANTE) etoileFilante(); }, PERIODE_ETOILE_FILANTE);
  if (apercuEtoileDemande()) {
    let essais = 8;
    const tenter = () => { apercuEtoile = 0; if (!etoileFilante() && essais-- > 0 && coucheCiel() === null && !document.hidden) apercuEtoile = setTimeout(tenter, 500); };
    apercuEtoile = setTimeout(tenter, DELAI_APERCU_ETOILE);
  }
}
if (typeof window !== "undefined" && typeof document !== "undefined") { window.flamouEtoileFilante = etoileFilante; veillerEtoilesFilantes(); }
