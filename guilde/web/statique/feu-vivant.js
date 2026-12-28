// L'avatar du Majordome est le feu du campement : partout où il se dessine, sa flamme ondule, il cligne des yeux et regarde autour
// de lui, même quand il ne fait rien. avatars.js pose une image fixe ; ce module la remplace par le même dessin, vivant.
// L'état vient de la classe av-<état> de l'avatar : app.css a déjà les poses du feu (fl-<état>). Sans ce module, l'image reste.

import { bruit, onduler, poser, tracer } from "/s/flamme.js";

const PETIT = 22;        // plus petit que ça, le mouvement ne se voit pas
const feux = new Map();
let source = null, ips = 24, calme = () => false, boucle = 0, minuteur = 0, compte = 0, vus = null;

export async function animerFeux(options = {}) {
  ({ ips = 24, calme = () => false } = options);
  try {
    const r = await fetch("/s/flamou-avatar.svg");
    if (!r.ok) return;
    source = await r.text();
  } catch { return; }
  vus = new IntersectionObserver((l) => { for (const e of l) { const f = feux.get(e.target); if (f) f.visible = e.isIntersecting; } relancer(); }, { rootMargin: "40px" });
  new MutationObserver(chercher).observe(document.body, { childList: true, subtree: true });      // avant l'image suivante : aucun clignotement
  document.addEventListener("visibilitychange", relancer);
  chercher();
}

function chercher() {
  for (const [el] of feux) if (!el.isConnected) { feux.delete(el); vus.unobserve(el); }
  for (const img of document.querySelectorAll(".feu-avatar > img")) {
    const el = img.parentElement, n = ++compte;
    // Chaque dessin a ses propres dégradés : ceux d'un avatar caché ne se peignent pas chez les autres.
    img.insertAdjacentHTML("afterend", source.replace(/(id="|url\(#)(f-[a-z]+)/g, `$1$2-${n}`));
    const svg = img.nextElementSibling;
    svg.classList.add("feu-vif"); svg.setAttribute("aria-hidden", "true");
    img.remove();
    const [dehors, dedans] = svg.querySelectorAll(".flamme path");
    feux.set(el, { svg, dehors: tracer(dehors), dedans: tracer(dedans), visible: true, etat: "", graine: n * 7.3, cligne: 1 + Math.random() * 3,
      yeux: [...svg.querySelectorAll(".oeil-feu")].map((g) => ({ blanc: g.querySelector("circle"), noir: g.querySelector("ellipse"), x: +g.dataset.x })) });
    vus.observe(el);
  }
  relancer();
}

function relancer() {
  if (boucle || minuteur || document.hidden || !feux.size) return;
  boucle = requestAnimationFrame(image);
}

// Un minuteur entre deux images, plutôt que 60 demandes par seconde : la fenêtre transparente du PC redessine tout l'écran à chaque fois.
function image(maintenant) {
  boucle = 0;
  if (document.hidden) return;
  const t = maintenant / 1000, fixe = calme();
  let encore = false;
  for (const [el, f] of feux) {
    if (!f.visible) continue;
    const etat = /\bav-(\S+)/.exec(el.className)?.[1] || "repos";
    if (etat !== f.etat) { f.svg.classList.remove("fl-" + f.etat); f.svg.classList.add("fl-" + etat); f.etat = etat; }
    encore = true;
    if (fixe || el.clientWidth < PETIT) continue;
    dessiner(f, t, etat);
  }
  if (encore) minuteur = setTimeout(() => { minuteur = 0; relancer(); }, Math.max(0, 1000 / ips - 6));
}

function dessiner(f, t, etat) {
  if (etat === "pause" || etat === "dort") return;
  const haut = 1 + 0.035 * bruit(t * 0.9, f.graine), h = 1.1 * Math.max(-1, Math.min(1, 1.6 * bruit(t * 0.33, f.graine + 3))), p = 0.5 * h;
  const vie = { t: t + f.graine, large: Math.min(1.06, haut) };
  onduler(f.dehors, 80, 69, 11, 1.25, 6.5, haut, p * 7, 0, vie);
  onduler(f.dedans, 78, 34, 23, 1.6, 2.2, 1 + (haut - 1) * 0.8, p * 3, p * 3.4, vie);
  if (t > f.cligne + 0.2) f.cligne = t + 1.8 + Math.random() * 4;
  const v = t - f.cligne, ouvert = v < 0 || etat === "attend" ? 1 : v < 0.07 ? 1 - v / 0.07 : Math.min(1, (v - 0.07) / 0.13);
  for (const y of f.yeux) poser(y, y.x + h * 2.6 + p * 4.6, 64 - (haut - 1) * 14, Math.max(0.6, 6.2 * ouvert));
}
