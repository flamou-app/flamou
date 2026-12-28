// La flamme du campement, en 2D : un feu qui ne boucle jamais, et une petite mascotte qui mène sa vie.
// Elle ne s'occupe pas de la souris. Elle regarde un agent, puis un autre, ou toi ; elle échange des regards avec eux (ils se
// tournent vers elle, l'un fait un signe, l'autre répond) et suit la vie de l'équipe : quelqu'un se met au travail,
// attend ta décision ou termine. Et quelques moments rares : elle s'allume et t'accueille, raconte une histoire à la
// veillée, éternue une braise, plie sous un coup de vent, et s'assoupit quand il ne se passe plus rien. app.js lui donne le dessin, les agents et leur état ; avatars3d.js fait tourner les
// agents (sans lui, la flamme vit seule). Mode calme : elle reste comme elle est dessinée.

const IPS = 30, NS = "http://www.w3.org/2000/svg";
const hasard = (a, b) => a + Math.random() * (b - a);
const auSort = (l) => l[Math.floor(Math.random() * l.length)];
const borne = (x, m) => Math.max(-m, Math.min(m, x));
export function bruit(x, graine) {   // bruit doux entre -1 et 1 (jamais périodique)
  const i = Math.floor(x), u = x - i, h = (n) => { const s = Math.sin(n * 127.1 + graine * 311.7) * 43758.5453; return s - Math.floor(s); };
  return (h(i) + (h(i + 1) - h(i)) * u * u * (3 - 2 * u)) * 2 - 1;
}

const TRAVAIL = ["reflechit", "ecrit", "navigue"], ABSENT = ["dort", "pause"];
const genre = (etat) => (TRAVAIL.includes(etat) ? "travail" : etat === "attend" ? "attend" : ABSENT.includes(etat) ? "absent" : "libre");

let o = null;        // { agents(), etat(id), relief(), calme(), arrete() } donnés par app.js ; abritee : dans sa lanterne, ni vent ni braise perdue
let svg = null, parts = null, boucle = 0, dernier = 0, F = null;
let partie = -1e9;   // la dernière fois qu'on l'a vue (ms) : elle ne refait pas tout son accueil à chaque passage

// Les moments rares, en secondes. Une histoire ou une surprise demande que l'équipe soit tranquille.
const RARE = { recit: [80, 150], recitApres: [420, 780], surprise: [45, 110], surpriseApres: [120, 260], nuit: [240, 330] };

// --- mise en route --------------------------------------------------------------------------------------------

// Appelée chaque fois que le campement est dessiné ; la même flamme continue si seule la place a changé.
export function animer(dessin, options) {
  o = options;
  etatFlamou(dessin);
  if (dessin !== svg) {
    const nouvelle = !svg || !svg.isConnected;      // on revient au campement : elle repart de zéro
    svg = dessin; parts = preparer(svg);
    if (nouvelle || !F) { F = naitre(); if (!o.calme()) arriver(); }
  }
  parts.lueur = o.lueur ? o.lueur() : document.querySelector("#scene .lueur");      // la scène a pu être redessinée
  if (!o.calme()) { if (!F.pret) dessiner(0); relancer(); }
}

export const tracer = (p) => ({ p, d: p.getAttribute("d").split(/(-?[\d.]+)/) });
function preparer(s) {
  const [dehors, dedans] = s.querySelectorAll(".flamme path");
  const braises = document.createElementNS(NS, "g");
  s.append(braises);
  return { dehors: tracer(dehors), dedans: tracer(dedans), braises, lueur: null,
    yeux: [...s.querySelectorAll(".oeil-feu")].map((g) => ({ blanc: g.querySelector("circle"), noir: g.querySelector("ellipse"), x: +g.dataset.x })) };
}

function naitre() {
  return { t: hasard(0, 100), h: 0, v: 0, ch: 0, cv: 0, pench: { x: 0, v: 0 }, force: 1, coup: 0, saut: -9, clins: [], cligne: 0, sourire: 0,
    file: [], prochain: 0, echange: 0, rappel: 0, sondage: 0, vus: new Map(), attente: [], occupee: false, braises: [], braise: 0, pret: false,
    moment: "", nuit: 0, dort: false, calme: 0, recit: 0, surprise: 0, conte: 0, vent: 0, ventVise: 0, retenue: 0, allume: 1, plisse: 0, ecrit: -99 };
}

// Elle vient d'apparaître. La première fois (ou après une longue absence), elle s'allume, te regarde, et les agents se tournent
// vers toi ; si tu reviens vite, un simple regard.
function arriver() {
  const longue = performance.now() - partie > 600000;
  F.occupee = true; F.moment = "accueil"; F.h = 0; F.v = 0.1;
  if (longue) F.allume = 0.22;
  dans(longue ? 1.7 : 0.6, () => {
    if (longue) { F.saut = F.t; for (let i = 0; i < 6; i++) braise(true); }
    signe();
    const tous = o.agents();
    for (const a of tous) tourner(a, null, hasard(1.8, 2.8), hasard(0, 0.6));
    const a = tous.length && auSort(tous);
    if (a) dans(1, () => faire(a, "content"));
  });
  finir(longue ? 4.2 : 2.6, longue ? 6 : 5);
}

// Il se passe quelque chose : elle se ranime si elle s'était assoupie, et les moments rares attendent leur tour.
function reveiller() {
  if (!F) return;
  F.calme = F.t;
  F.recit = Math.max(F.recit, F.t + hasard(...RARE.recit)); F.surprise = Math.max(F.surprise, F.t + hasard(30, 60));
  if (!F.dort) return;
  F.dort = false; F.coup = 0.2; F.saut = F.t + 0.15; F.clins.push({ a: F.t + 0.1, deux: true }, { a: F.t + 0.45, deux: true });
  for (let i = 0; i < 6; i++) braise(true);
}

// Tu écris à l'équipe : elle se ranime et jette un œil vers ta phrase.
document.addEventListener("input", (e) => {
  if (!F || !svg?.isConnected || !["texte-equipe", "texte-atelier"].includes(e.target.id) || o.calme()) return;
  if (F.moment === "recit" || F.moment === "surprise") interrompre();
  reveiller();
  if (F.occupee || F.t - F.ecrit < 9) return;
  F.ecrit = F.t; viser({ el: e.target }); F.prochain = F.t + hasard(2, 3.5);
});

const relancer = () => { if (!boucle && svg && !document.hidden) { dernier = performance.now(); boucle = requestAnimationFrame(image); } };
document.addEventListener("visibilitychange", relancer);

function image(maintenant) {
  boucle = 0;
  if (!svg || document.hidden) return;
  if (!svg.isConnected) { svg = parts = F = null; partie = maintenant; return; }
  boucle = requestAnimationFrame(image);
  if (maintenant - dernier < 1000 / IPS - 2) return;
  const dt = Math.min((maintenant - dernier) / 1000, 0.1);
  dernier = maintenant;
  F.t += dt;
  if (!F.pret) { F.pret = true; F.prochain = F.t + hasard(1, 2); F.echange = F.t + hasard(4, 8); F.cligne = F.t + hasard(1, 4); F.rappel = F.t + hasard(3, 5); F.braise = F.t + 1;
    F.calme = F.t; F.recit = F.t + hasard(...RARE.recit); F.surprise = F.t + hasard(...RARE.surprise); F.nuitA = hasard(...RARE.nuit); }
  if (F.t >= F.sondage) {
    F.sondage = F.t + 0.4;
    if (o.calme()) { cancelAnimationFrame(boucle); boucle = 0; return reposer(); }
    observer();
  }
  vivre();
  // Le feu est Flamou : quand il écrit (il parle), il te regarde, même si sa vie lui donnait un autre regard.
  if (svg.classList.contains("fl-ecrit")) { F.h = 0; F.v = 0.1; }
  etatFlamou(svg);      // la lanterne suit aussi l'état de Flamou
  if (!F.cachee) dessiner(dt);
}

function reposer() {   // mode calme : le dessin d'origine
  svg.classList.remove("vive");
  for (const k of ["dehors", "dedans"]) parts[k].p.setAttribute("d", parts[k].d.join(""));
  for (const y of parts.yeux) { poser(y, y.x, 64, 6.2); }
  parts.braises.replaceChildren(); F.braises = [];
  if (parts.lueur) parts.lueur.style.cssText += ";opacity:1;transform:none";
}

// --- ce qu'elle fait ------------------------------------------------------------------------------------------

const centre = (el) => { const r = el.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2, l: r.width }; };
function moi() { const r = svg.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height * 0.62, l: r.width }; }   // ses yeux
const dans = (delai, f) => F.file.push({ a: F.t + delai, f });

function viser(a) {   // un agent, ou toi (null)
  if (!a) { F.h = 0; F.v = 0.1; }
  else if (a.el.isConnected) { const c = centre(a.el), m = moi(); F.h = borne((c.x - m.x) / (m.l * 1.3), 1); F.v = borne((c.y - m.y) / (m.l * 1.1), 1); }
  if (Math.random() < 0.4) F.clins.push({ a: F.t, deux: true });
}
const tourner = (a, vers, duree, delai = 0) => { if (a.el.isConnected) o.relief()?.tournerVers(a.el, vers, duree, delai); };
const faire = (a, geste, cote) => o.relief()?.faireGeste(a.id, geste, cote);

// Son signe à elle : deux clignements, un clin d'œil ou un petit bond, toujours avec un regard content.
function signe() {
  F.sourire = F.t + 0.9;
  const s = auSort(["deux", "clin", "bond"]);
  if (s === "deux") F.clins.push({ a: F.t, deux: true }, { a: F.t + 0.28, deux: true });
  else if (s === "clin") F.clins.push({ a: F.t, cote: F.h > 0 ? 0 : 1, long: true });
  else F.saut = F.t;
}

function finir(min, max) { dans(min, () => { F.occupee = false; F.moment = ""; F.prochain = F.t + hasard(0.5, max - min); }); }

// Un échange de regards : l'un commence, l'autre le remarque, ils se fixent, un signe, une réponse.
function echanger(a) {
  F.occupee = true;
  const parElle = Math.random() < 0.6, remarque = hasard(0.6, 1.2), duree = hasard(2.6, 3.6);
  if (parElle) { viser(a); dans(remarque, () => tourner(a, moi(), duree)); }
  else { tourner(a, moi(), duree + remarque); dans(remarque, () => viser(a)); }
  const s = remarque + hasard(0.7, 1.2), geste = () => faire(a, auSort(["hoche", "content", "saut", "cligne"]));
  const [un, deux] = Math.random() < 0.5 ? [signe, geste] : [geste, signe];
  dans(s, un);
  if (Math.random() < 0.75) dans(s + hasard(0.6, 0.9), deux);
  finir(s + 1.6, s + 4);
  F.echange = F.t + hasard(11, 24);
}

// Quelqu'un attend ta décision : elle le regarde, puis toi, puis lui. « Tu as vu ? »
function signaler(a) {
  F.occupee = true;
  viser(a); tourner(a, moi(), 1.4, 0.4);
  dans(1.5, () => { viser(null); F.saut = F.t; });
  dans(3.2, () => viser(a));
  dans(4.1, () => viser(null));
  finir(5.4, 8);
  F.rappel = F.t + hasard(35, 60);
}

function encourager(a) {   // il se met au travail : elle se tourne vers lui et monte un peu
  F.occupee = true;
  viser(a); F.coup = 0.13;
  dans(0.8, signe);
  finir(2.4, 5);
}

function feter(a) {   // il a fini : des étincelles, et tout le monde se tourne vers lui
  F.occupee = true;
  viser(a); F.coup = 0.2; F.sourire = F.t + 2;
  dans(0.25, () => { F.saut = F.t; for (let i = 0; i < 14; i++) braise(true); });
  dans(0.6, () => {
    const c = centre(a.el);
    for (const b of o.agents()) if (b.id !== a.id) tourner(b, c, hasard(1.8, 2.8), hasard(0, 0.5));
    faire(a, "content");
  });
  finir(3.2, 6);
}

// Les états de l'équipe, relevés toutes les 0,4 s ; un changement compte s'il tient un peu (un agent qui passe de
// « réfléchit » à « écrit » n'a rien commencé de nouveau).
function observer() {
  const ici = o.agents(), r = svg.getBoundingClientRect();
  F.cachee = r.bottom < 0 || r.top > innerHeight;      // plus bas dans la page : elle vit, sans être dessinée
  for (const a of ici) {
    const g = genre(o.etat(a.id)), s = F.vus.get(a.id);
    if (!s) { F.vus.set(a.id, { sur: g, vu: g, t: F.t }); continue; }
    if (g !== s.vu) { s.vu = g; s.t = F.t; }
    if (g === s.sur || F.t - s.t < (s.sur === "travail" ? 1.5 : 0.7)) continue;
    const avant = s.sur; s.sur = g;
    const f = g === "attend" ? signaler : g === "travail" ? encourager : avant === "travail" && g === "libre" && !o.arrete() ? feter : null;
    F.attente = F.attente.filter((x) => x.id !== a.id);
    reveiller();
    if (f && F.attente.length < 3) {
      F.attente.push({ id: a.id, f });
      if (F.moment === "recit" || F.moment === "surprise") interrompre();      // la vraie vie passe avant les histoires
    }
  }
}

// --- moments rares --------------------------------------------------------------------------------------------

function interrompre() { F.file = []; F.occupee = false; F.moment = ""; F.conte = F.ventVise = F.retenue = F.plisse = 0; F.prochain = F.t; }

// La veillée : elle baisse la voix, tous se tournent vers elle ; l'histoire monte, ils sursautent, et elle finit en douceur.
function raconter(public_) {
  F.occupee = true; F.moment = "recit";
  const duree = hasard(13, 17), chute = duree * 0.68;
  viser(null); F.conte = -0.6;
  for (const a of public_) tourner(a, moi(), duree - 1, hasard(0.5, 1.6));
  for (let t = 2; t < chute - 1.4; t += hasard(1.3, 2.1)) {
    const a = auSort(public_);
    dans(t, () => { viser(a); F.conte = -0.6 + 1.5 * t / chute; });
    if (Math.random() < 0.5) dans(t + 0.7, () => faire(a, auSort(["hoche", "cligne", "penche"])));
  }
  dans(chute - 1.1, () => { F.conte = -1.2; F.retenue = 0.1; F.plisse = 0.35; viser(null); });      // … et soudain
  dans(chute, () => {
    F.conte = 1; F.retenue = F.plisse = 0; F.coup = 0.38; F.saut = F.t;
    for (let i = 0; i < 16; i++) braise(true);
    for (const a of public_) dans(hasard(0.05, 0.35), () => faire(a, "saut"));
  });
  dans(chute + 1.5, () => { F.conte = 0; signe(); });
  for (const a of public_) if (Math.random() < 0.6) dans(chute + hasard(1.9, 2.8), () => faire(a, auSort(["hoche", "content", "cligne"])));
  finir(duree, duree + 3);
}

// Elle éternue : la braise part vers un voisin, qui sursaute. Elle est un peu gênée.
function eternuer(a) {
  F.occupee = true; F.moment = "surprise";
  F.h = 0; F.v = -0.8; F.plisse = 0.45; F.retenue = -0.05;
  dans(0.5, () => { F.plisse = 0.7; F.retenue = -0.11; });
  dans(1.1, () => { F.plisse = 1; F.retenue = -0.16; });
  dans(1.6, () => {
    viser(a); F.retenue = 0.24;
    const c = centre(a.el), m = moi(), e = 68 / m.l, d = Math.hypot(c.x - m.x, c.y - m.y) || 1;
    for (let i = 0; i < 7; i++) { const b = braise(true); if (b) { const v = hasard(0.75, 1.15); b.x = 50; b.y = 56; b.vx = (c.x - m.x) * e * v; b.vy = (c.y - m.y) * e * v - 14; b.vie = hasard(0.8, 1.2); b.n = d > 400 ? -0.1 : 0; } }
  });
  dans(1.85, () => { F.retenue = F.plisse = 0; F.clins.push({ a: F.t, deux: true }, { a: F.t + 0.3, deux: true }); });
  dans(2.2, () => { faire(a, "saut"); tourner(a, moi(), 2.6, 0.3); for (const b of o.agents()) if (b.id !== a.id && Math.random() < 0.6) tourner(b, moi(), 1.8, hasard(0.1, 0.6)); });
  dans(3.4, () => { F.h = F.h > 0 ? -0.5 : 0.5; F.v = 0.7; });      // elle regarde ailleurs, l'air de rien
  dans(4.6, () => { viser(a); signe(); });
  finir(6, 9);
}

// Un coup de vent la couche ; les agents plient avec elle, puis elle se secoue.
function bourrasque() {
  F.occupee = true; F.moment = "surprise";
  const cote = Math.random() < 0.5 ? -1 : 1;
  F.ventVise = cote; F.plisse = 0.5; F.h = cote * 0.5; F.v = 0.2;
  const m = moi();
  for (const a of o.agents()) dans(0.25 + 0.5 * (0.5 + cote * borne((centre(a.el).x - m.x) / (m.l * 5), 0.5)), () => faire(a, "vent", cote));      // le vent traverse le camp
  for (let i = 0; i < 12; i++) dans(hasard(0.2, 2), () => braise(false));
  dans(2.3, () => { F.ventVise = 0; F.plisse = 0; });
  dans(2.9, () => { F.coup = 0.16; F.saut = F.t; signe(); viser(null); });
  finir(4.2, 7);
}

// Pour les essais : joue un moment tout de suite (« recit », « eternuer », « vent », « nuit »).
export function jouer(nom) {
  if (!F) return;
  const tous = o.agents();
  interrompre();
  if (nom === "nuit") { F.dort = true; F.calme = -1e9; } else if (nom === "vent") bourrasque(); else if (nom === "recit") raconter(tous); else eternuer(auSort(tous));
}

function vivre() {
  const t = F.t;
  for (const x of F.file.filter((y) => y.a <= t).sort((x, y) => x.a - y.a)) { F.file.splice(F.file.indexOf(x), 1); x.f(); }
  if (t >= F.cligne) { F.clins.push({ a: t, deux: true }); if (Math.random() < 0.15) F.clins.push({ a: t + 0.27, deux: true }); F.cligne = t + hasard(2.2, 6.5); }
  if (t >= F.braise) { braise(false); F.braise = t + hasard(0.7, 3) * (F.dort ? 3 : 1); }
  if (F.occupee) return;
  const tous = o.agents();
  if (F.attente.length) {
    const x = F.attente.shift(), a = tous.find((b) => b.id === x.id);
    if (a) x.f(a);
    return;
  }
  if (t < F.prochain) return;
  if (F.dort) {      // assoupie : elle entrouvre un œil de temps en temps
    if (Math.random() < 0.3 && tous.length) viser(auSort(tous)); else { F.h = hasard(-0.2, 0.2); F.v = 0.7; }
    F.prochain = t + hasard(5, 11);
    return;
  }
  const attend = tous.filter((a) => o.etat(a.id) === "attend");
  if (attend.length && t >= F.rappel) return signaler(auSort(attend));
  // Les moments rares : seulement si personne ne travaille ni n'attend.
  const genres = tous.map((a) => genre(o.etat(a.id))), tranquille = !genres.includes("travail") && !genres.includes("attend");
  const eveilles = tous.filter((a, i) => genres[i] === "libre");
  if (tranquille && t - F.calme > F.nuitA) { F.dort = true; F.nuitA = hasard(...RARE.nuit); F.prochain = t + 4; F.h = 0; F.v = 0.7; return; }
  if (tranquille && eveilles.length > 1 && t >= F.recit) { F.recit = t + hasard(...RARE.recitApres); return raconter(eveilles); }
  if (tranquille && !o.abritee && eveilles.length && t >= F.surprise) { F.surprise = t + hasard(...RARE.surpriseApres); return Math.random() < 0.5 ? bourrasque() : eternuer(auSort(eveilles)); }
  // Elle dérange peu ceux qui travaillent, et pas du tout ceux qui dorment.
  const libres = tous.filter((a) => { const g = genre(o.etat(a.id)); return g === "libre" || (g === "travail" && Math.random() < 0.25); });
  if (libres.length && t >= F.echange) return echanger(auSort(libres));
  const r = Math.random();
  if (r < 0.55 && tous.length) viser(auSort(tous));
  else if (r < 0.78) viser(null);
  else { F.h = hasard(-0.7, 0.7); F.v = hasard(-1, -0.3); }      // le ciel, ses braises
  F.prochain = t + hasard(1.8, 5.5);
}

// --- dessin ---------------------------------------------------------------------------------------------------

// Déplace chaque point du tracé : rien au pied, de plus en plus vers la pointe ; chaque langue a son mouvement.
export function onduler({ p, d }, pied, hauteur, graine, vif, ampleur, etire, pousse, glisse = 0, vie = F) {
  const t = vie.t;
  let x = 0;
  p.setAttribute("d", d.map((m, i) => {
    if (i % 2 === 0) return m;
    if (i % 4 === 1) { x = +m; return ""; }
    const y = +m, k = Math.max(0, (pied - y) / hauteur), k2 = k ** 1.6;
    const dx = k2 * ampleur * (bruit(t * vif - k * 1.1 + x * 0.012, graine) + 0.35 * bruit(t * vif * 2.7 - k * 2, graine + 1)) + pousse * k;
    const l = 1 + 0.03 * bruit(t * vif * 0.8 + y * 0.05, graine + 2) * k;
    const dy = (pied - y) * (etire - 1 + 0.07 * k2 * bruit(t * vif * 1.3 + x * 0.06, graine + 3));
    return `${(50 + (x - 50) * l * vie.large + dx + glisse).toFixed(2)} ${(y - dy).toFixed(2)}`;
  }).join("").replace(/ {2,}/g, " "));
}

export function poser(y, x, haut, ry) {
  y.noir.setAttribute("cx", x.toFixed(2)); y.noir.setAttribute("cy", haut.toFixed(2)); y.noir.setAttribute("ry", ry.toFixed(2));
  y.blanc.setAttribute("cx", (x + 1.08).toFixed(2)); y.blanc.setAttribute("cy", (haut - 2.5 * ry / 6.2).toFixed(2));
  y.blanc.setAttribute("r", ry < 2.4 ? 0 : 1.37);
}

// Le feu est Flamou : la lanterne (et le feu) portent la classe de son vrai état, comme le campement la pose.
function etatFlamou(s) {
  const sien = o.etat?.("majordome") || "repos";
  for (const c of [...s.classList]) if (c.startsWith("fl-") && c !== "fl-" + sien) s.classList.remove(c);
  if (sien !== "repos") s.classList.add("fl-" + sien);
}

function dessiner(dt) {
  const fige = svg.classList.contains("fl-pause") || svg.classList.contains("fl-dort");      // en pause ou endormi, la flamme n'ondule plus
  const t = F.t, occupes = [...F.vus.values()].filter((s) => s.sur === "travail").length;
  svg.classList.add("vive");
  // Les yeux sautent vers ce qu'elle regarde ; la tête se penche après, sur un ressort.
  const vite = 1 - Math.exp(-dt / 0.06);
  F.ch += (F.h - F.ch) * vite; F.cv += (F.v - F.cv) * vite;
  for (let pas = dt; pas > 1e-4; pas -= 1 / 60) { const s = F.pench, h = Math.min(pas, 1 / 60); s.v += (45 * (F.h - s.x) - 8 * s.v) * h; s.x += s.v * h; }
  // Plus l'équipe travaille, plus le feu est haut ; les coups de chaud retombent doucement.
  F.coup *= Math.exp(-dt / 1.3);
  F.allume += (1 - F.allume) * (1 - Math.exp(-dt / 0.75));
  F.nuit += ((F.dort ? 1 : 0) - F.nuit) * (1 - Math.exp(-dt / (F.dort ? 5 : 0.5)));
  F.vent += (F.ventVise - F.vent) * (1 - Math.exp(-dt / (F.ventVise ? 0.28 : 0.5)));
  F.ton = (F.ton || 0) + (F.conte - (F.ton || 0)) * (1 - Math.exp(-dt / 0.6));
  F.tient = (F.tient || 0) + (F.retenue - (F.tient || 0)) * (1 - Math.exp(-dt / 0.09));
  F.mi = (F.mi || 0) + (F.plisse - (F.mi || 0)) * (1 - Math.exp(-dt / 0.1));
  F.force += (1 + 0.025 * Math.min(occupes, 4) - F.force) * (1 - Math.exp(-dt / 1.5));
  const u = (t - F.saut) / 0.55, bond = u > 0 && u < 1 ? Math.sin(u * Math.PI) : 0, tasse = u > 1 && u < 1.5 ? Math.sin((u - 1) * 2 * Math.PI) : 0;
  const souffle = bruit(t * 0.9, 5), p = F.pench.x;
  // Quand elle raconte, sa voix la fait tressauter ; le vent la couche, la nuit la fait baisser.
  const voix = F.moment === "recit" ? 0.035 * bruit(t * 5.5, 31) * (1 + Math.max(0, F.ton)) : 0;
  const haut = Math.min(1.2, Math.max(0.2, (F.force + F.coup + 0.025 * souffle + 0.1 * bond - 0.05 * tasse + 0.11 * F.ton + voix - F.tient - 0.2 * Math.abs(F.vent)) * (1 - 0.3 * F.nuit) * F.allume));      // pas plus haut : elle toucherait le texte
  F.large = Math.min(1.06, 0.45 + 0.55 * Math.min(1, haut)) + 0.25 * Math.max(0, F.tient);
  const vent = F.vent * (30 + 5 * bruit(t * 7, 40));
  if (fige) { for (const k of ["dehors", "dedans"]) if (parts[k].p.getAttribute("d") !== parts[k].d.join("")) parts[k].p.setAttribute("d", parts[k].d.join("")); }
  else {
    onduler(parts.dehors, 80, 69, 11, 1.25, 6.5, haut, p * 7 + vent);
    onduler(parts.dedans, 78, 34, 23, 1.6, 2.2, 1 + (haut - 1) * 0.8, p * 3 + vent * 0.22, p * 3.4 + vent * 0.07);
  }      // son visage glisse du côté où elle regarde
  // Yeux
  F.clins = F.clins.filter((c) => t - c.a < (c.long ? 0.5 : 0.22));
  if (svg.classList.contains("fl-attend")) F.clins = [];      // il t'attend : seuls ses clignements patients, en CSS
  const ferme = (i) => F.clins.reduce((m, c) => {
    const v = t - c.a; if (v < 0 || (!c.deux && c.cote !== i)) return m;
    const f = c.long ? (v < 0.08 ? 1 - v / 0.08 : v < 0.36 ? 0 : (v - 0.36) / 0.14) : v < 0.07 ? 1 - v / 0.07 : (v - 0.07) / 0.15;
    return Math.min(m, 0.1 + 0.9 * Math.max(0, Math.min(1, f)));
  }, 1);
  const content = (t < F.sourire ? 0.72 : 1) * Math.max(0.1, 1 - F.mi) * (1 - 0.62 * F.nuit) * borne((F.allume - 0.3) / 0.5, 1);
  parts.yeux.forEach((y, i) => poser(y, 50 + (y.x - 50) * (1 - 0.12 * Math.abs(p)) * Math.min(1, F.large) + F.ch * 2.6 + p * 4.6 + vent * 0.14,
    64 + F.cv * 3 * Math.min(1, haut) - (haut - 1) * 14, Math.max(0.5, 6.2 * ferme(i) * content)));
  // La lueur suit le feu (une couche à part : seule son opacité et sa taille changent, rien n'est redessiné).
  if (parts.lueur) {
    const l = 0.86 + 0.07 * souffle + 0.04 * bruit(t * 4, 8) + F.coup * 0.6 + 0.2 * Math.min(0, F.ton) + 0.1 * Math.max(0, F.ton) - 0.38 * F.nuit - 0.15 * Math.abs(F.vent) - 0.8 * (1 - F.allume);
    parts.lueur.style.opacity = Math.max(0, Math.min(1, l)).toFixed(3); parts.lueur.style.transform = `scale(${(0.97 + (haut - 1) * 0.5).toFixed(4)})`;
  }
  volerBraises(dt);
}

function braise(vive) {
  if (svg.classList.contains("fl-pause") || svg.classList.contains("fl-dort")) return null;
  if (F.braises.length > 24) return null;
  const c = document.createElementNS(NS, "circle");
  c.setAttribute("fill", auSort(["#FFD978", "#FFB03A", "#FF8A3D"]));
  parts.braises.append(c);
  const b = { c, x: 50 + hasard(-14, 14), y: vive ? hasard(28, 52) : hasard(20, 45), vx: vive ? hasard(-46, 46) : hasard(-4, 4), vy: vive ? -hasard(30, 62) : -hasard(11, 20),
    r: vive ? hasard(1.3, 2.7) : hasard(0.8, 1.5), n: 0, vie: vive ? hasard(0.9, 1.7) : hasard(2, 3.6), g: hasard(0, 50) };
  F.braises.push(b);
  return b;
}

function volerBraises(dt) {
  F.braises = F.braises.filter((b) => {
    b.n += dt;
    if (b.n >= b.vie || !b.c.isConnected) { b.c.remove(); return false; }
    b.vx += (26 * bruit(b.n * 1.6, b.g) + 150 * F.vent) * dt; b.vx *= Math.exp(-dt * 0.9); b.vy *= Math.exp(-dt * 0.35);
    b.x += b.vx * dt; b.y += b.vy * dt;
    const u = b.n / b.vie;
    b.c.setAttribute("cx", b.x.toFixed(2)); b.c.setAttribute("cy", b.y.toFixed(2)); b.c.setAttribute("r", (b.r * (1 - 0.6 * u)).toFixed(2));
    b.c.setAttribute("opacity", (Math.min(1, u * 8) * (1 - u) * (0.8 + 0.2 * bruit(b.n * 9, b.g))).toFixed(2));
    return true;
  });
}
