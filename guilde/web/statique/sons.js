// Les sons du campement (Flamou Sons) : le hibou, la clochette d'une carte à valider, deux notes de bois pour un message,
// le babil des agents qui se parlent entre eux, le zip de la tente. La clochette, le message et le babil sont synthétisés ici (Web Audio) ;
// le zip est un enregistrement CC0 (sons/zip-tente.ogg), joué tel quel ; le hibou et les pas aussi
// (sons/hibou.ogg, sons/pas-herbe.ogg). Les grillons (sons/grillons.ogg) ne sont plus joués, comme le feu. Sources et licences : la note sur les sons, dans docs.
// Rien ne joue avant le premier geste (règle des navigateurs), ni page réduite ou derrière une autre fenêtre (sauf un rappel), ni coupé (réglage mémorisé sur l'appareil).
// Animations coupées (mode calme) : l'ambiance se tait, les signaux restent. Chaque son varie un peu et ne part jamais en rafale.

const hasard = (a, b) => a + Math.random() * (b - a);
const varie = (x, p) => x * (1 + hasard(-p, p));
const auSort = (l) => l[Math.floor(Math.random() * l.length)];
const calme = () => document.body.classList.contains("moins-animations") || matchMedia("(prefers-reduced-motion: reduce)").matches;
const lire = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
const ecrire = (k, v) => { try { localStorage.setItem(k, v); } catch { /* réglage pour cette session */ } };

// Le niveau de chaque famille, sous le volume général.
// Ambiance baissée de 5 dB (0,32 → 0,18) : les bruits d'ambiance étaient jugés très forts.
export const NIVEAUX = { ambiance: 0.18, agents: 0.5, interface: 0.6 };

// --- la synthèse : chaque son se pose sur un contexte (celui de la page, ou hors ligne pour les essais) à l'instant t ---------

const bruits = new WeakMap();
function bruit(c) {       // 2 s de bruit blanc, une fois par contexte : en boucle, il n'a pas de couture
  let b = bruits.get(c);
  if (!b) {
    b = c.createBuffer(1, c.sampleRate * 2, c.sampleRate);
    const d = b.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    bruits.set(c, b);
  }
  return b;
}
function souffle(c, t, duree) {       // un bout de ce bruit, pris au hasard (au plus 1,5 s)
  const s = c.createBufferSource();
  s.buffer = bruit(c);
  s.start(t, hasard(0, 1.95 - duree), duree);
  return s;
}
function filtre(c, type, f, q = 1) {
  const x = c.createBiquadFilter();
  x.type = type; x.frequency.value = f; x.Q.value = q;
  return x;
}
function enveloppe(c, t, attaque, pic, chute) {
  const g = c.createGain();
  g.gain.setValueAtTime(0.0001, t);
  g.gain.exponentialRampToValueAtTime(Math.max(0.0002, pic), t + attaque);
  g.gain.exponentialRampToValueAtTime(0.0001, t + attaque + chute);
  return g;
}
function relier(...n) { for (let i = 0; i < n.length - 1; i++) n[i].connect(n[i + 1]); return n[n.length - 1]; }
function oscillateur(c, type, f, t, fin) {
  const o = c.createOscillator();
  o.type = type; o.frequency.setValueAtTime(f, t); o.start(t); o.stop(fin);
  return o;
}

// Le feu : l'enregistrement « Campfire 01 » (HECKFRICKER, CC0), coupé par son auteur pour boucler, joué en boucle tel quel.
// Son niveau se règle ici seulement (gain), pour rester discret, à peu près au niveau du feu synthétisé d'avant.
const GAIN_FEU = 3.2;
function jouerFeu(c, tampon, out) {
  const s = c.createBufferSource(), g = c.createGain();
  s.buffer = tampon; s.loop = true; g.gain.value = GAIN_FEU;
  relier(s, g, out);
  s.start();
  return () => { try { s.stop(); } catch { /* déjà arrêté */ } };
}

// La clochette de camp : des partiels inharmoniques (une cloche, pas une note de piano), un léger battement, puis un second coup plus doux.
const PARTIELS = [[1, 1, 1.7], [2.76, 0.42, 0.9], [5.4, 0.2, 0.45], [8.93, 0.07, 0.22]];
function tinter(c, out, t, f, v) {
  for (const [r, a, d] of PARTIELS) relier(oscillateur(c, "sine", f * r * varie(1, 0.002), t, t + d + 0.05), enveloppe(c, t, 0.002, v * a, d), out);
  relier(oscillateur(c, "sine", f * 1.004, t, t + 1.6), enveloppe(c, t, 0.004, v * 0.35, 1.5), out);
  relier(souffle(c, t, 0.02), filtre(c, "highpass", 3500), enveloppe(c, t, 0.0008, v * 0.25, 0.012), out);      // le battant
}
function clochette(c, out, t) {
  const f = varie(1250, 0.02);
  tinter(c, out, t, f, 0.22);
  tinter(c, out, t + varie(0.2, 0.08), f, 0.13);
}

// Le petit carillon de bois : deux notes qui montent d'une quarte, un partiel de lame et le toc du maillet.
function bois(c, out, t, f, v) {
  relier(oscillateur(c, "sine", f, t, t + 0.5), enveloppe(c, t, 0.002, v, 0.42), out);
  relier(oscillateur(c, "sine", f * 3.93, t, t + 0.12), enveloppe(c, t, 0.001, v * 0.3, 0.07), out);
  relier(souffle(c, t, 0.03), filtre(c, "bandpass", f * 2.2, 3), enveloppe(c, t, 0.0008, v * 0.5, 0.015), out);
}
function carillon(c, out, t) {
  const f = varie(700, 0.03);
  bois(c, out, t, f, varie(0.35, 0.1));
  bois(c, out, t + varie(0.11, 0.1), f * 1.335, varie(0.3, 0.1));
}

// Le babil : des syllabes tonales autour d'une hauteur propre à chaque agent (de son identifiant), chacune avec sa voyelle.
export function hauteurDe(id) {
  let h = 2166136261;
  for (const ch of String(id)) { h ^= ch.codePointAt(0); h = Math.imul(h, 16777619); }
  return 190 * 2 ** (((h >>> 0) % 1000) / 1000 * 1.1);      // de 190 à 410 Hz
}
const VOYELLES = [[730, 1090], [300, 2200], [530, 1840], [570, 840], [400, 1000]];
const PAS = [-2, 0, 0, 2, 3, 5, 7];
function babil(c, out, t, base, n) {
  let x = t;
  for (let i = 0; i < n; i++) {
    const d = hasard(0.05, 0.085), f = base * 2 ** ((i === n - 1 ? auSort([-3, 5]) : auSort(PAS)) / 12), [f1, f2] = auSort(VOYELLES);
    const o = oscillateur(c, "sawtooth", f, x, x + d + 0.08), env = c.createGain(), deux = c.createGain(), corps = c.createGain();
    o.frequency.linearRampToValueAtTime(f * varie(1, 0.05), x + d);
    env.gain.setValueAtTime(0, x);
    env.gain.linearRampToValueAtTime(varie(0.5, 0.2), x + 0.008);
    env.gain.setTargetAtTime(0, x + d * 0.7, 0.015);
    deux.gain.value = 0.6; corps.gain.value = 0.12;
    relier(o, filtre(c, "lowpass", 3200, 0.5), env);
    relier(env, filtre(c, "bandpass", f1, 5), out);
    relier(env, filtre(c, "bandpass", f2, 7), deux, out);
    relier(env, corps, out);      // un peu du son direct, sinon la voix est creuse
    x += d + hasard(0.015, 0.045);
  }
  return x - t;
}

// La tente : l'enregistrement « Zipper Weak Pull 01 » (Rudmer_Rotteveel, CC0), joué tel quel, puis la toile qui froisse (synthétisée).
// Mesuré dans le fichier, sans le modifier : le zip commence dès le début (un premier petit bruit dès 12 ms, la traction nette vers
// 100 ms) et ses dernières dents s'éteignent vers 0,80 s ; ensuite, du silence jusqu'à la fin (1,37 s).
const ZIP_FIN = 0.8;
const GAIN_ZIP = 4.8;      // niveau de mixage : le zip enregistré est plus faible que le zip synthétisé d'avant
function froisser(c, out, t, duree = 0.42) {
  const env = c.createGain(), n = 4 + Math.floor(Math.random() * 3);
  env.gain.setValueAtTime(0.0001, t);
  for (let i = 1; i <= n; i++) env.gain.linearRampToValueAtTime(i === n ? 0.0001 : hasard(0.1, 0.4) * (1 - i / n * 0.5), t + duree * i / n);
  relier(souffle(c, t, duree + 0.02), filtre(c, "highpass", 300), filtre(c, "lowpass", hasard(1200, 1800), 0.8), env, out);
}

// --- les sons restants, synthétisés comme la clochette et le carillon ---------------------------------------------------

// Le clic de brindille : un toc de bois très court et sec, discret.
function brindille(c, out, t) {
  const f = varie(1750, 0.08);
  relier(oscillateur(c, "sine", f, t, t + 0.06), enveloppe(c, t, 0.0008, 0.22, 0.035), out);
  relier(souffle(c, t, 0.02), filtre(c, "bandpass", f * 1.6, 2.5), enveloppe(c, t, 0.0005, 0.18, 0.012), out);
}

// L'envoi d'un message : trois propositions, au choix. A est celle de l'application.
// A : un souffle d'air doux, qui monte puis s'éloigne, sans le côté sec de l'ancien « fwip ».
function envoiA(c, out, t) {
  const d = varie(0.2, 0.08), bande = filtre(c, "bandpass", 900, 0.9), env = c.createGain();
  bande.frequency.setValueAtTime(700, t);
  bande.frequency.exponentialRampToValueAtTime(varie(1900, 0.05), t + d * 0.45);
  bande.frequency.exponentialRampToValueAtTime(800, t + d);
  env.gain.setValueAtTime(0.0001, t);
  env.gain.exponentialRampToValueAtTime(0.42, t + d * 0.35);
  env.gain.exponentialRampToValueAtTime(0.0001, t + d);
  relier(souffle(c, t, d + 0.02), bande, filtre(c, "lowpass", 3200, 0.7), env, out);
}
// B : un papier léger qu'on glisse, trois petits froissements très courts qui s'éteignent.
function envoiB(c, out, t) {
  let x = t;
  for (let i = 0; i < 3; i++) {
    const d = hasard(0.025, 0.045), v = 0.34 * (1 - i * 0.25) * varie(1, 0.12);
    relier(souffle(c, x, d + 0.01), filtre(c, "bandpass", hasard(2200, 4200), 1.2), filtre(c, "highpass", 1200), enveloppe(c, x, 0.004, v, d), out);
    x += d + hasard(0.012, 0.03);
  }
}
// C : une toile légère qui claque doucement, un petit « plop » de tissu suivi d'un souffle bref.
function envoiC(c, out, t) {
  const f = varie(520, 0.05), o = oscillateur(c, "sine", f, t, t + 0.12);
  o.frequency.exponentialRampToValueAtTime(f * 0.55, t + 0.09);
  relier(o, enveloppe(c, t, 0.004, 0.3, 0.08), out);
  const bande = filtre(c, "bandpass", varie(1600, 0.08), 1.1);
  bande.frequency.exponentialRampToValueAtTime(900, t + 0.14);
  relier(souffle(c, t + 0.01, 0.15), bande, enveloppe(c, t + 0.01, 0.01, 0.22, 0.13), out);
}
const envoiChoisi = envoiA;

// L'erreur : deux notes graves et douces qui descendent, feutrées, jamais un bip.
function erreurDouce(c, out, t) {
  const f = varie(330, 0.03), doux = filtre(c, "lowpass", 900, 0.7);
  doux.connect(out);
  for (const [k, dt] of [[1, 0], [0.84, 0.17]]) {
    const o = oscillateur(c, "triangle", f * k, t + dt, t + dt + 0.45);
    relier(o, enveloppe(c, t + dt, 0.02, 0.28, 0.38), doux);
  }
}

// La tâche finie : une petite gerbe d'étincelles, et une note de bois qui monte.
function etincelles(c, out, t) {
  const f = varie(784, 0.02);
  for (const [k, dt] of [[1, 0], [1.26, 0.1], [1.5, 0.2]]) {
    const x = t + dt;
    relier(oscillateur(c, "sine", f * k, x, x + 0.5), enveloppe(c, x, 0.004, 0.22, 0.42), out);
    relier(oscillateur(c, "sine", f * k * 3.93, x, x + 0.1), enveloppe(c, x, 0.001, 0.05, 0.06), out);
  }
  for (let i = 0, n = 7 + Math.floor(Math.random() * 5); i < n; i++) {
    const x = t + 0.04 + 0.55 * Math.random() ** 1.4, d = hasard(0.004, 0.014);
    relier(souffle(c, x, d + 0.02), filtre(c, "bandpass", hasard(2500, 6000), hasard(2, 5)), enveloppe(c, x, 0.0006, hasard(0.08, 0.22), d), out);
  }
}

// La réflexion : trois propositions très discrètes, puisqu'elle revient tant qu'un agent travaille. A est celle de l'application.
// A : un fredonnement de bois, deux notes douces et graves, à peine audibles, qui se répondent.
function reflexionA(c, out, t) {
  const f = varie(294, 0.03);
  for (const [k, dt, v] of [[1, 0, 0.09], [1.19, 0.22, 0.07]]) {
    const x = t + dt;
    relier(oscillateur(c, "sine", f * k, x, x + 0.6), enveloppe(c, x, 0.08, v, 0.45), out);
    relier(oscillateur(c, "sine", f * k * 2, x, x + 0.4), enveloppe(c, x, 0.08, v * 0.18, 0.28), out);
  }
}
// B : une plume qui gratte, deux ou trois traits très légers et irréguliers.
function reflexionB(c, out, t) {
  let x = t;
  for (let i = 0, n = 2 + Math.floor(Math.random() * 2); i < n; i++) {
    const d = hasard(0.06, 0.11), env = c.createGain(), m = Math.floor(d / 0.012);
    env.gain.setValueAtTime(0.0001, x);
    for (let k = 1; k <= m; k++) env.gain.linearRampToValueAtTime(k === m ? 0.0001 : hasard(0.015, 0.06), x + k * 0.012);
    relier(souffle(c, x, d + 0.01), filtre(c, "bandpass", hasard(2600, 4200), 1.6), filtre(c, "highpass", 1500), env, out);
    x += d + hasard(0.04, 0.09);
  }
}
// C : un froissement léger, un seul passage de page très doux.
function reflexionC(c, out, t) {
  const d = varie(0.26, 0.1), env = c.createGain(), n = 5;
  env.gain.setValueAtTime(0.0001, t);
  for (let i = 1; i <= n; i++) env.gain.linearRampToValueAtTime(i === n ? 0.0001 : hasard(0.03, 0.07), t + d * i / n);
  relier(souffle(c, t, d + 0.02), filtre(c, "highpass", 900), filtre(c, "lowpass", hasard(2400, 3400), 0.7), env, out);
}
const reflexionChoisie = reflexionA;

// Le sommeil : on garde la seconde moitié de l'enregistrement d'essai (5,2 s), de 2,6 s à la fin.
// À 2,6 s, la seconde respiration est déjà éteinte (vers 2,5 s) : il reste la note douce et grave qui s'éteint.
// Elle commence à 2,9 s ; on la joue dès le début, avec sa montée naturelle de 0,25 s, pour qu'elle ne claque pas.
function sommeil(c, out, t) {
  const f = varie(392, 0.015);
  relier(oscillateur(c, "sine", f, t, t + 2.1), enveloppe(c, t, 0.25, 0.12, 1.8), out);
}
// L'entrée dans la tente (tente.js, ENTREE) : le rabat se ferme sur la vue de 1 460 à 1 730 ms, puis s'écarte jusqu'à 2 150 ms.
const RABAT = { ferme: [1.46, 1.73], ouvre: [1.73, 2.15] };
// Le zip commence quand les deux pans du rabat, qui arrivent des côtés, sont à peu près à mi-course : vers 1 550 ms de l'entrée,
// soit un tiers de leur fermeture (1 460 à 1 730 ms). On suit l'animation du rabat lui-même, pour rester juste si le dessin change.
const RIDEAUX_MI_COURSE = 1 / 3;

// Les grillons (MrFossy, « Outdoors_Night_CricketsLoop.wav », CC0), en boucle, bas. Plus joués dans l'application : retirés à la demande.
// Le fichier et jouerGrillons restent, pour la page d'essai ou pour les remettre.
const GAIN_GRILLONS = 0.2;
function jouerGrillons(c, tampon, out) {
  const s = c.createBufferSource(), g = c.createGain();
  s.buffer = tampon; s.loop = true; g.gain.value = GAIN_GRILLONS;
  relier(s, g, out);
  s.start();
  return () => { try { s.stop(); } catch { /* déjà arrêté */ } };
}
// Le hibou (Breviceps, « Owl Hoot », CC0), un appel lointain : bas, un peu assourdi (passe-bas), hauteur et volume un peu différents à chaque fois.
const GAIN_HIBOU = 0.55;
function jouerHibou(c, tampon, out, t = c.currentTime) {
  const s = c.createBufferSource(), g = c.createGain();
  s.buffer = tampon; s.playbackRate.value = varie(1, 0.05); g.gain.value = GAIN_HIBOU * varie(1, 0.2);
  relier(s, filtre(c, "lowpass", 1600, 0.7), g, out);
  s.start(t);
  return s;
}
// Les pas dans l'herbe (FOSSarts, « walk grass night 1 », CC0), accélérés 1,5 fois dans le code, fichier intact.
// Pas encore appelés : aucun évènement de pas n'existe (voir docs, note sur les sons).
const GAIN_PAS = 1.4, VITESSE_PAS = 1.5;
function jouerPas(c, tampon, out, t = c.currentTime) {
  const s = c.createBufferSource(), g = c.createGain();
  s.buffer = tampon; s.playbackRate.value = VITESSE_PAS; g.gain.value = GAIN_PAS;
  relier(s, g, out);
  s.start(t);
  return s;
}

export const SYNTHESE = { jouerFeu, clochette, carillon, babil, froisser, hauteurDe, RABAT, ZIP_FIN, GAIN_FEU,
  brindille, erreurDouce, etincelles, sommeil,
  envoiA, envoiB, envoiC, reflexionA, reflexionB, reflexionC, jouerGrillons, jouerHibou, jouerPas, GAIN_GRILLONS, GAIN_HIBOU, GAIN_PAS, VITESSE_PAS };

// --- dans la page ----------------------------------------------------------------------------------------------------------

// Les enregistrements, chargés une fois, après le premier geste (le contexte existe alors). Échec : ce son reste muet, sans casser.
const FICHIERS = { zip: "zip-tente.ogg", hibou: "hibou.ogg", pas: "pas-herbe.ogg" };
const F = { feu: null, zip: null, grillons: null, hibou: null, pas: null, demandes: {} };
function charger(nom) {
  F.demandes[nom] ||= fetch(new URL(`./sons/` + FICHIERS[nom], import.meta.url)).then((r) => {
    if (!r.ok) throw new Error(String(r.status));
    return r.arrayBuffer();
  }).then((b) => S.ctx.decodeAudioData(b)).then((tampon) => (F[nom] = tampon)).catch(() => null);
  return F.demandes[nom];
}
// Le zip de la tente, à l'entrée comme à la sortie : il commence doucement et arrive à son niveau normal vers la fin de ses dents utiles.
// Fondu de gain dans le code, le fichier n'est pas touché : départ à 7 % du niveau normal, courbe douce (exponentielle, sans saut),
// niveau normal atteint à ZIP_FONDU (0,85 s dans le fichier), puis constant jusqu'à la fin. Si le zip arrive en retard et démarre
// au milieu du fichier, le fondu reprend à l'endroit où il en serait.
const ZIP_FONDU = 0.85, ZIP_DEPART = 0.07;
function fondreZip(gain, debut, position) {
  if (position >= ZIP_FONDU) { gain.setValueAtTime(GAIN_ZIP, debut); return; }
  gain.setValueAtTime(GAIN_ZIP * ZIP_DEPART ** (1 - position / ZIP_FONDU), debut);
  gain.exponentialRampToValueAtTime(GAIN_ZIP, debut + ZIP_FONDU - position);
}
function jouerFichier(tampon, out, t) {      // joue un enregistrement à l'instant t ; si t est passé, à partir de l'endroit où il en serait
  const s = S.ctx.createBufferSource(), maintenant = S.ctx.currentTime;
  s.buffer = tampon;
  if (tampon === F.zip) { const g = s.context.createGain(); s.connect(g).connect(out); fondreZip(g.gain, Math.max(t, maintenant), Math.max(0, maintenant - t)); } else s.connect(out);
  if (t >= maintenant) s.start(t);
  else if (maintenant - t < tampon.duration) s.start(maintenant, maintenant - t);
  return s;
}

function lireVolume() { const v = parseFloat(lire("sons-volume")); return Number.isFinite(v) ? Math.min(1, Math.max(0, v)) : 0.7; }
const S = { ctx: null, general: null, bus: {}, coupe: lire("sons-coupes") === "1", volume: lireVolume(), feu: null, grillons: null, prochainHibou: 0, feuVoulu: false, arretFeu: 0, etat: null, tente: [] };

function creer() {
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) return null;
  const c = new AC({ latencyHint: "interactive" }), general = c.createGain(), limite = c.createDynamicsCompressor();
  general.gain.value = S.volume;
  limite.threshold.value = -10; limite.ratio.value = 4;
  relier(general, limite, c.destination);
  for (const [nom, v] of Object.entries(NIVEAUX)) {
    const g = c.createGain();
    g.gain.value = nom === "ambiance" ? 0 : v;
    g.connect(general);
    S.bus[nom] = g;
  }
  S.general = general;
  setInterval(veiller, 250);
  return c;
}
// Au premier geste (et aux suivants : Android peut interrompre le son, un appel par exemple), le son s'éveille.
function reveiller() {
  if (S.coupe || document.hidden) return;
  S.absent = false;      // un geste dans la page : elle est devant
  S.ctx ||= creer();
  if (S.ctx && S.ctx.state !== "running") S.ctx.resume().catch(() => {});
  if (S.ctx) for (const nom of Object.keys(FICHIERS)) charger(nom);
}
for (const g of ["pointerdown", "pointerup", "touchend", "keydown", "click"]) addEventListener(g, reveiller, { capture: true, passive: true });
document.addEventListener("visibilitychange", () => {
  absent(document.hidden);
});
// Page réduite ou derrière une autre fenêtre : tout se tait, et reprend au retour (app.js le dit).
export function absent(oui) {
  S.absent = !!oui;
  if (!S.ctx || S.sonneRappel) return;
  if (oui || document.hidden) S.ctx.suspend().catch(() => {});
  else if (!S.coupe) S.ctx.resume().catch(() => {});
}
// Un rappel, ou une réponse finie, sonne même page réduite : c'est ce que tu attends. Puis le silence revient.
function appeler(son, cle, ici) {
  if (!S.ctx || S.coupe || !(S.absent || document.hidden)) return ici();
  if (!libre(cle)) return;
  clearTimeout(S.sonneRappel);
  S.sonneRappel = setTimeout(() => { S.sonneRappel = 0; absent(S.absent || document.hidden); }, 3500);
  S.ctx.resume().then(() => { const [c, g, t] = poser("interface"); son(c, g, t); }).catch(() => {});
}
export const rappel = () => appeler(clochette, ["validation", 4000], validation);
export const fini = (tache) => (tache ? appeler(etincelles, ["tacheFinie", 3000], tacheFinie) : appeler(carillon, ["message", 1500], message));
const actif = () => !!S.ctx && S.ctx.state === "running" && !S.coupe && !document.hidden && !S.absent;

// L'ambiance (le hibou, de temps en temps) tourne tant que le son est là et que le mode calme est éteint ; elle arrive et s'en va en fondu.
// Les grillons (grillons.ogg) ne sont plus lancés : retirés à la demande. Le fichier et jouerGrillons restent.
// Le crépitement du feu (feu-camp.ogg) n'est plus lancé : il restait en fond, et il est retiré à la demande. Le fichier et jouerFeu restent.
function veiller() {
  const c = S.ctx, voulu = actif() && !calme(), t = c.currentTime;
  if (voulu !== S.feuVoulu) {
    S.feuVoulu = voulu;
    S.bus.ambiance.gain.setTargetAtTime(voulu ? NIVEAUX.ambiance : 0, t, voulu ? 0.8 : 0.3);
    clearTimeout(S.arretFeu);
    if (!voulu) S.arretFeu = setTimeout(() => { S.feu?.(); S.feu = null; S.grillons?.(); S.grillons = null; }, 2000);
    if (!voulu) S.prochainHibou = 0;
  }
  // Le hibou : un appel de loin, au hasard, toutes les 2 à 5 minutes ; le premier pas avant 1 à 3 minutes.
  if (voulu && F.hibou) {
    const maintenant = performance.now();
    if (!S.prochainHibou) S.prochainHibou = maintenant + hasard(60000, 180000);
    else if (maintenant >= S.prochainHibou) { jouerHibou(c, F.hibou, S.bus.ambiance); S.prochainHibou = maintenant + hasard(120000, 300000); }
  }
}

// Pas de rafale : un intervalle minimum par son (et par agent pour le babil).
const derniers = new Map();
function libre(...cles) {
  const t = performance.now();
  if (cles.some(([k, ms]) => t - (derniers.get(k) ?? -1e9) < ms)) return false;
  for (const [k] of cles) derniers.set(k, t);
  return true;
}
function poser(famille) {      // une petite variation de volume à chaque fois
  const g = S.ctx.createGain();
  g.gain.value = varie(1, 0.15);
  g.connect(S.bus[famille]);
  return [S.ctx, g, S.ctx.currentTime + 0.01];
}

export function validation() {
  if (!actif() || !libre(["validation", 4000])) return;
  const [c, g, t] = poser("interface");
  clochette(c, g, t);
}
export function message() {
  if (!actif() || !libre(["message", 1500])) return;
  const [c, g, t] = poser("interface");
  carillon(c, g, t);
}
export function babiller(agent, texte = "") {
  if (!actif() || !libre(["babil", 1200], ["babil:" + agent, 3500])) return;
  const [c, g, t] = poser("agents");
  babil(c, g, t, hauteurDe(agent), Math.min(7, 3 + Math.floor(Math.log2(1 + String(texte).length / 40))));
}
export function tente() {
  if (!actif() || !libre(["tente", 1500], ["passage", 700])) return;
  const [c, g] = poser("agents"), t = c.currentTime - (c.outputLatency || c.baseLatency || 0);      // le son sort en même temps que l'image
  S.tente.push(g);
  // Le zip est programmé sur l'horloge audio, en avance, à l'instant où l'animation du rabat atteindra la mi-course :
  // il ne dépend pas du rythme des images. joue(dans) reçoit ce délai en secondes.
  const joue = (dans = 0) => {
    if (!S.tente.includes(g) || !actif()) return;      // on est parti entre-temps, ou l'onglet est caché : pas de zip
    const tc = c.currentTime + Math.max(0, dans) - (c.outputLatency || c.baseLatency || 0);
    if (F.zip) jouerFichier(F.zip, g, tc);
    else charger("zip").then((b) => { if (b && S.tente.includes(g) && actif()) jouerFichier(b, g, tc); });
  };
  S.attenteTente = quandRideauxAMiCourse(joue, RABAT.ferme[0] + (RABAT.ferme[1] - RABAT.ferme[0]) * RIDEAUX_MI_COURSE);
  froisser(c, g, t + RABAT.ouvre[0], RABAT.ouvre[1] - RABAT.ouvre[0]);
}
// Programme le zip pour le moment où la fermeture du rabat d'entrée (.entree-rabat, animée par tente.js) arrive à la part voulue.
// Les animations lancées par script n'envoient pas « animationstart » : on lit le temps de celle du rabat.
// Sans rabat (animation absente), un délai équivalent, compté depuis l'appel. Renvoie de quoi annuler l'attente.
function quandRideauxAMiCourse(joue, secours) {
  let annule = false, id = 0;
  const chercher = () => document.querySelector(".entree-tente .entree-rabat")?.getAnimations()
    .find((a) => a.effect?.getTiming().duration === (RABAT.ferme[1] - RABAT.ferme[0]) * 1000);      // la fermeture dure 270 ms
  const suivre = (fermeture) => {
    const { delay, duration } = fermeture.effect.getTiming();
    const cible = delay + duration * RIDEAUX_MI_COURSE;
    // Pas d'attente de « ready » : en headless, elle peut n'arriver qu'après la fermeture. Tant que l'animation n'a pas démarré,
    // son temps vaut 0, et le délai est celui prévu depuis le début de l'entrée.
    joue((cible - (Number(fermeture.currentTime) || 0)) / 1000 / (fermeture.playbackRate || 1));
  };
  const debut = performance.now();
  const chercherEncore = () => {
    if (annule) return;
    const fermeture = chercher();
    if (fermeture) { suivre(fermeture); return; }
    const passe = (performance.now() - debut) / 1000;
    if (!document.querySelector(".entree-tente") && passe > 0.1) return;      // entrée coupée avant que le rabat soit animé
    if (passe < secours) { id = requestAnimationFrame(chercherEncore); return; }
    joue(0);      // pas de rabat animé : on joue au moment prévu, compté depuis l'appel
  };
  chercherEncore();
  return () => { annule = true; cancelAnimationFrame(id); };
}
// Les sons restants. Chacun : un seul à la fois, et un délai avant le suivant (anti-rafale).
// Mode calme : les sons courts de l'interface restent, les longs (étincelles, réflexion, sommeil) se taisent.
function jouerSon(nom, famille, fonction, delai, long = false) {
  if (!actif() || (long && calme()) || !libre([nom, delai])) return false;
  const [c, g, t] = poser(famille);
  fonction(c, g, t);
  return true;
}
export const clic = () => jouerSon("clic", "interface", brindille, 140);
export const envoi = () => jouerSon("envoi", "interface", envoiChoisi, 400);
export const erreur = () => jouerSon("erreur", "interface", erreurDouce, 1500);
export const tacheFinie = () => jouerSon("tache", "interface", etincelles, 3000, true);
export const ecrit = () => jouerSon("reflexion", "agents", reflexionChoisie, 3000, true);      // il a fini de chercher et écrit sa réponse
export const dort = () => jouerSon("sommeil", "agents", sommeil, 8000, true);

// Le clic de brindille, seulement sur quelques actions qui décident ou lancent quelque chose, jamais sur chaque bouton
// (ni sur la navigation, les fermetures, les réglages). Il écoute lui-même les clics : l'interface n'a pas à l'appeler.
const ACTIONS_BRINDILLE = '[data-decision], [data-action="relancer"], [data-action="routine-lancer"]';
document.addEventListener("click", (e) => {
  if (e.target instanceof Element && e.target.closest(ACTIONS_BRINDILLE)) clic();
}, { capture: true, passive: true });

// Les états des agents, tels que le serveur les donne (évènement « etat ») : le sommeil quand un agent passe à « dort »
// (désactivé : l'avatar se couche et respire lentement). Pendant qu'il cherche ou réfléchit, aucun son.
let avantEtats = null;
export function etats(agents = {}) {
  const avant = avantEtats;
  avantEtats = { ...agents };
  if (avant && Object.keys(agents).some((id) => agents[id] === "dort" && avant[id] && avant[id] !== "dort")) dort();
}

// Les pas d'un agent qui marche : bus des agents, volume général, couper, onglet caché. Muets en mode calme (les avatars sont immobiles).
// Un seul passage à la fois, pas plus d'un toutes les 300 ms. Appelé nulle part pour l'instant.
export function pas() {
  if (!actif() || calme() || !F.pas || !libre(["pas", 300])) return false;
  const [c, g, t] = poser("agents");
  jouerPas(c, F.pas, g, t);
  return true;
}

// La sortie de la tente (tente.js, quitter) : on avance vers le campement, la tente grandit et nous dépasse, en 1 100 ms.
// Pas de rabat à la sortie. Le zip, tel quel (vitesse 1) : ses dents utiles durent 0,8 s, il tient donc dans l'animation ; il part au début.
// Puis la toile froisse quand la tente nous dépasse, vers le milieu (0,42 à 0,74 s : la tente perd la moitié de son opacité vers 0,45 à 0,53). L'ambiance (le hibou), qui jouait déjà,
// redescend un instant puis revient en fondu pendant toute l'animation, pleine quand le campement est en place (1 100 ms).
const SORTIE = { duree: 1.1, toile: [0.42, 0.74] };
export function sortirTente(animee = true) {
  if (!actif() || !libre(["sortie", 1500], ["passage", 700])) return false;
  const [c, g] = poser("agents"), t = c.currentTime - (c.outputLatency || c.baseLatency || 0);
  S.tente.push(g);
  if (F.zip) jouerFichier(F.zip, g, t);
  else charger("zip").then((b) => { if (b && S.tente.includes(g)) jouerFichier(b, g, t); });
  if (!animee) return true;      // mode calme : pas d'animation, un simple fondu ; le zip reste, court, la toile et le fondu d'ambiance non
  froisser(c, g, t + SORTIE.toile[0], SORTIE.toile[1] - SORTIE.toile[0]);
  if (!calme()) {
    const a = S.bus.ambiance.gain;
    a.cancelScheduledValues(t);
    a.setTargetAtTime(NIVEAUX.ambiance * 0.25, t, 0.06);
    a.setTargetAtTime(NIVEAUX.ambiance, t + 0.3, SORTIE.duree / 4);      // à peu près revenu à 1 100 ms
    S.fonduSortie = true;
  }
  return true;
}

export function couperTente() {      // on va ailleurs pendant l'entrée : le son s'arrête avec l'animation
  S.attenteTente?.(); S.attenteTente = null;      // le zip pas encore programmé ne le sera pas
  for (const g of S.tente) g.gain.setTargetAtTime(0, S.ctx.currentTime, 0.02);
  S.tente = [];
  if (S.fonduSortie && S.ctx) {      // une sortie interrompue : l'ambiance revient tout de suite à son niveau
    S.fonduSortie = false;
    const a = S.bus.ambiance.gain;
    a.cancelScheduledValues(S.ctx.currentTime);
    a.setTargetAtTime(S.feuVoulu ? NIVEAUX.ambiance : 0, S.ctx.currentTime, 0.1);
  }
}

// Réglages : couper (mémorisé), volume général (mémorisé).
export const coupe = () => S.coupe;
export const volume = () => S.volume;
export const etat = () => ({ contexte: S.ctx?.state ?? "aucun", feu: !!S.feu, feuCharge: !!F.feu, zipCharge: !!F.zip, grillons: !!S.grillons, grillonsCharge: !!F.grillons, hibouCharge: !!F.hibou, pasCharge: !!F.pas, prochainHibou: S.prochainHibou ? Math.round((S.prochainHibou - performance.now()) / 1000) : null, feuDuree: F.feu?.duration ?? null,
  coupe: S.coupe, volume: S.volume, calme: calme(), ambiance: S.bus.ambiance?.gain.value ?? null });
export function couper(oui) {
  S.coupe = !!oui;
  ecrire("sons-coupes", oui ? "1" : "0");
  if (oui) S.ctx?.suspend().catch(() => {}); else reveiller();
}
export function regler(v) {
  S.volume = Math.min(1, Math.max(0, v));
  ecrire("sons-volume", String(S.volume));
  if (S.ctx) S.general.gain.setTargetAtTime(S.volume, S.ctx.currentTime, 0.05);
}
const curseur = (e) => e.target instanceof HTMLInputElement && e.target.matches("[data-sons-volume]");
document.addEventListener("input", (e) => { if (curseur(e)) regler(e.target.valueAsNumber / 100); });
document.addEventListener("change", (e) => { if (curseur(e)) message(); });      // on entend le niveau choisi
