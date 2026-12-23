import { t, traduireDOM } from "./i18n.js";
// L'établi : le lieu de travail d'un projet, dans sa tente (tente.js). Son équipe autour de la table, ses vraies tâches au tableau,
// la flamme dans une lanterne ; par l'entrée, le vrai campement au loin (campement.js, dessiné là-bas comme sur sa page : mêmes
// agents aux mêmes places, mêmes tentes), sans ceux qui sont ici. On y retourne en traversant la tente (tente.js).
// Ce qu'on y voit arrive vraiment : un agent va chercher sa tâche au tableau quand elle change de colonne, une feuille passe de
// main en main quand l'un confie un travail à l'autre, celui qui écrit parle et les autres l'écoutent, la feuille de celui qui
// travaille se remplit. Entre-temps ils vivent : ils se consultent, regardent le plan, vont voir le tableau.
// Mode calme : tout est là, immobile. Sans la 3D : ils marchent et parlent, sans tourner la tête.
import { FLAMME_NUE } from "/s/campement.js";
import { FEU_LOIN, interieur, ouverture, perche } from "/s/tente.js";
// Les sons (sons.js), chargés à part comme dans app.js : sans eux, l'établi reste muet.
let SONS = { pas() {} };
import("/s/sons.js").then((m) => (SONS = m)).catch(() => null);

const hasard = (a, b) => a + Math.random() * (b - a);
const auSort = (l) => l[Math.floor(Math.random() * l.length)];
const attendre = (ms) => new Promise((r) => setTimeout(r, ms));
const TRAVAIL = ["reflechit", "ecrit", "navigue"], ABSENT = ["dort", "pause"];
const COLONNES = [["a_faire", "À faire"], ["en_cours", "En cours"], ["terminee", "Terminé"]];
const colonne = (t) => (t.statut === "a_faire" || t.statut === "terminee" ? t.statut : "en_cours");
const RANG = { bloquee: 0, en_cours: 1, relecture: 2 };
const NOTES = 3;          // par colonne ; au-delà : « et 4 autres »

// Les places, en unités du dessin, depuis le milieu du bord arrière de la table : [x, y, taille, derrière la table ?].
const D = (x) => [x, -32, 88, true], COTE = [[-344, 64, 112, false], [344, 64, 112, false]];
const PLACES = { large: [[], [D(-70)], [D(-130), D(178)], [D(-130), D(178), COTE[0]], [D(-130), D(178), ...COTE], [D(-190), D(-52), D(184), ...COTE],
    [D(-190), D(-52), D(184), ...COTE, [-452, -14, 84, false]], [D(-190), D(-52), D(184), ...COTE, [-452, -14, 84, false], [452, -14, 84, false]],
    [D(-205), D(-104), D(0), D(190), ...COTE, [-452, -14, 84, false], [452, -14, 84, false]]] };
const COIN = [[-208, 118, 100, false], [208, 118, 100, false]];
PLACES.etroit = [[], [D(-90)], [D(-92), D(92)], [D(-92), D(92), COIN[0]], [D(-92), D(92), ...COIN]];
const SUR_TABLE = { large: [92, 18], etroit: [0, -8] };      // la lanterne et le plan

// --- le dessin ------------------------------------------------------------------------------------------------

const feuille = (x, y, id) => `<g class="feuille" data-agent="${id}" transform="translate(${x} ${y})"><path d="M-21 0H19L23 13H-25Z" fill="#FFF3E2"/><path d="M-25 13H23V15H-25Z" fill="#C9B49B"/>
  <g class="traits" stroke="#8A7768" stroke-width="1.7" stroke-linecap="round" fill="none"><path pathLength="1" d="M-16 3.6H13"/><path pathLength="1" d="M-17 6.8H15"/><path pathLength="1" d="M-18 10H5"/></g>
  <g class="crayon"><path d="M0 8L9 -10" stroke="#FFB03A" stroke-width="3.6" stroke-linecap="round"/><path d="M0 8L1.4 5.2" stroke="#3A2822" stroke-width="3" stroke-linecap="round"/></g></g>`;

function table(assis, [LANTERNE, PLAN]) {
  const pieds = "M84 46L52 142M104 46L130 142M396 46L370 142M416 46L448 142";
  return `<svg class="table" viewBox="0 0 500 150" aria-hidden="true"><defs>
      <linearGradient id="t-bois" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#A9653D"/><stop offset="1" stop-color="#C27E50"/></linearGradient>
      <radialGradient id="t-clair" cx="${(250 + LANTERNE) / 500}" cy=".35" r=".5"><stop offset="0" stop-color="#FFD98A" stop-opacity=".62"/><stop offset=".5" stop-color="#FFB03A" stop-opacity=".2"/><stop offset="1" stop-color="#FFB03A" stop-opacity="0"/></radialGradient></defs>
    <ellipse cx="250" cy="143" rx="246" ry="12" fill="#000" opacity=".38"/>
    <path d="${pieds}" stroke="#5A3826" stroke-width="13" stroke-linecap="round"/><path d="${pieds}" stroke="#74492F" stroke-width="5" stroke-linecap="round" transform="translate(-2.5 0)"/>
    <path d="M66 108H118M382 108H434" stroke="#4C2F21" stroke-width="8" stroke-linecap="round"/>
    <path d="M56 0H444L488 42H12Z" fill="url(#t-bois)"/><path d="M42 13.5H458M28 27.5H472" stroke="#8A5238" stroke-width="1.6"/>
    <path d="M96 6h52M300 5h70M70 20h60M352 21h62M190 35h84M396 34h40" stroke="#8F5636" stroke-width="1.3" stroke-linecap="round" opacity=".75"/><path d="M56 0H444L488 42H12Z" fill="url(#t-clair)"/>
    <path d="M12 42H488V53Q488 59 481 59H19Q12 59 12 53Z" fill="#7F4C32"/><path d="M12 42H488V45H12Z" fill="#D69563"/>
    <g transform="translate(${250 + PLAN} 4)"><path d="M-46 0H30L40 33H-52Z" fill="#3A68AD"/><path d="M-40 4H26L34 29H-46Z" fill="none" stroke="#9CC0FF" stroke-width="1" opacity=".7"/>
      <path d="M-32 9H-6L-5 23H-36ZM-19 9L-20 23M4 10H22M5 16H17M6 22H26" fill="none" stroke="#DCE9FF" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/><path d="M-54 33Q-58 27 -51 24" fill="none" stroke="#7FA6E4" stroke-width="3" stroke-linecap="round"/></g>
    <g class="tasse" transform="translate(${250 + LANTERNE + 44} 2)"><path d="M0 8h17v14q-8.500 5-17 0z" fill="#E8384F"/><ellipse cx="8.500" cy="8" rx="8.500" ry="2.800" fill="#7A1F2C"/><path d="M17 11q8 2 0 8.500" fill="none" stroke="#E8384F" stroke-width="2.600"/>
      <g class="vapeur" stroke="#FFF3E2" stroke-width="1.800" stroke-linecap="round" fill="none" opacity=".4"><path d="M6 3q-3-4 0-8"/><path d="M12 3q3-4 0-8"/></g></g>
    ${assis.map(({ id, x, derriere }) => derriere ? feuille(250 + (Math.abs(x) < 30 ? -52 : Math.max(-176, Math.min(176, x - (x > 60 ? -14 : 12)))), 5, id) : feuille(250 + Math.sign(x) * (Math.abs(x) > 400 ? 150 : 198), 25, id)).join("")}</svg>`;
}

const LANTERNE_HTML = `<svg viewBox="0 0 72 100" aria-hidden="true"><path d="M20 20Q36 -10 52 20" fill="none" stroke="#C98A58" stroke-width="3.500"/><path d="M33 3h6v8h-6z" fill="#8A5238"/><path d="M16 31L25 17H47L56 31Z" fill="#8A5238"/><path d="M25 17H47L49 20H23Z" fill="#C98A58"/>
    <rect x="15" y="30" width="42" height="57" rx="8" fill="#FFCF7A" opacity=".2"/></svg>
  <svg class="feu-lanterne" id="feu-lanterne" viewBox="12 -6 76 92" aria-hidden="true">${FLAMME_NUE}</svg>
  <svg viewBox="0 0 72 100" aria-hidden="true"><path d="M21 36Q19 58 21 80" stroke="#FFF3E2" stroke-width="2.600" stroke-linecap="round" fill="none" opacity=".4"/><rect x="15" y="30" width="42" height="57" rx="8" fill="none" stroke="#7A4931" stroke-width="3.500"/>
    <rect x="10" y="85" width="52" height="12" rx="5" fill="#6E4630"/><rect x="13" y="86.500" width="46" height="3" rx="1.500" fill="#B87349"/></svg>`;

// Une guirlande de lampions, d'une perche à la toile.
function guirlande(x1, y1, x2, y2, creux) {
  const n = Math.max(3, Math.round(Math.abs(x2 - x1) / 44)), mx = (x1 + x2) / 2, my = (y1 + y2) / 2 + creux * 2;
  let d = `<path d="M${x1} ${y1}Q${mx} ${my} ${x2} ${y2}" fill="none" stroke="#1C2E22" stroke-width="2"/>`;
  for (let i = 1; i < n; i++) {
    const t = i / n, x = (1 - t) ** 2 * x1 + 2 * t * (1 - t) * mx + t * t * x2, y = (1 - t) ** 2 * y1 + 2 * t * (1 - t) * my + t * t * y2;
    d += `<g class="lampion" style="--q:${(-hasard(0, 6)).toFixed(1)}s"><circle cx="${x.toFixed(1)}" cy="${(y + 8).toFixed(1)}" r="16" fill="#FFB03A" opacity=".14"/><path d="M${x.toFixed(1)} ${y.toFixed(1)}v4" stroke="#1C2E22" stroke-width="3"/><circle cx="${x.toFixed(1)}" cy="${(y + 9).toFixed(1)}" r="5.200" fill="#FFD27A"/></g>`;
  }
  return d;
}

export function etabli(o, camp) {
  const { E, api, esc, av, etatDe, activites, calme, ico } = o;
  const $ = (s) => document.querySelector(s);
  let P = null;      // { fil, d (équipe et tâches), assis, e, w, large, cles, marche, suite, paroles, outils, horloge }

  const nomDe = (id) => E.agents[id]?.nom || id;
  const ici = () => P && $("#atelier")?.dataset.fil === P.fil;
  const occupe = (id) => TRAVAIL.includes(etatDe(id));
  const gens = () => [...document.querySelectorAll("#gens .autour")];
  const personne = (id) => document.querySelector(`#gens .autour[data-agent="${CSS.escape(id)}"]`);
  const salon = () => E.fils.find((f) => f.id === P.fil);
  const nomProjet = () => salon()?.titre || o.joli(P.d.projet || P.fil.slice(6));

  // --- le tableau : les vraies tâches ---------------------------------------------------------------------------

  function note(ta) {
    const pastille = ta.statut === "bloquee" ? t("etabli.statut.bloquee", "bloquée") : ta.statut === "relecture" ? t("etabli.statut.relecture", "en relecture") : "";
    return `<a class="papier ${ta.statut}" data-t="${ta.id}" href="#/tache/${ta.id}" style="--r:${((ta.id * 37) % 5 - 2) * 0.45}deg" title="${esc(ta.titre)} — ${esc(nomDe(ta.responsable))}">
      ${av("agent:" + ta.responsable, 24)}<span><b>${esc(ta.titre)}</b>${pastille ? `<small>${pastille}</small>` : ""}</span></a>`;
  }
  function dessinerTableau() {
    const z = $("#tableau"), cle = JSON.stringify([P.d.taches, P.d.finies]);
    if (!z || P.cles.tableau === cle) return;
    P.cles.tableau = cle;
    z.innerHTML = COLONNES.map(([c, nom]) => {
      const l = P.d.taches.filter((t) => colonne(t) === c).sort((a, b) => (RANG[a.statut] ?? 0) - (RANG[b.statut] ?? 0));
      const total = c === "terminee" ? P.d.finies : l.length, vus = l.length > NOTES ? l.slice(0, NOTES - (total > NOTES ? 1 : 0)) : l, reste = total - vus.length;
      const ajout = c === "a_faire" && vus.length < NOTES && !reste ? `<a class="papier ajout" href="#/nouvelle-tache/${encodeURIComponent(P.fil)}">${ico("plus", 14)}<span>${esc(t("etabli.confier_tache", "Confier une tâche"))}</span></a>` : "";
      return `<section class="col-t ${c}"><h3>${esc(t("etabli.col." + c, nom))}${total ? ` <i>${total}</i>` : ""}</h3>${vus.map(note).join("")}${ajout}
        ${reste > 0 ? `<a class="suite-t" href="#/taches${c === "terminee" ? "/toutes" : ""}">${esc(reste > 1 ? t("etabli.et_autres", "et {n} autres", { n: reste }) : t("etabli.et_autre", "et {n} autre", { n: reste }))}</a>` : ""}${!l.length && !ajout ? `<p>${esc(c === "terminee" ? t("etabli.vide_terminee", "Les tâches finies arriveront ici") : t("etabli.vide_en_cours", "Personne n'a commencé"))}</p>` : ""}</section>`;
    }).join("");
  }

  // --- le lieu ----------------------------------------------------------------------------------------------------

  function quiEstLa() {      // ceux qui ont une place : les plus occupés d'abord si l'équipe est grande, puis chacun garde la sienne
    const large = P.large, max = PLACES[large ? "large" : "etroit"].length - 1, m = P.d.membres.filter((id) => E.agents[id]);
    const gardes = (P.ids || []).filter((id) => m.includes(id));
    if (gardes.length === Math.min(max, m.length)) return gardes;
    const note_ = (id) => (etatDe(id) === "attend" ? 3 : occupe(id) ? 2 : ABSENT.includes(etatDe(id)) ? 0 : 1);
    return m.length <= max ? m : [...m].sort((a, b) => note_(b) - note_(a)).slice(0, max);
  }

  // Par l'entrée, le vrai campement (campement.js le dessine et le fait vivre, à la taille de sa page) : réduit pour que son feu
  // soit celui qu'on voit au loin. Ceux qui sont ici n'y sont pas, ni cette tente-ci ; on les retrouvera en sortant.
  function poserPortail() {
    const po = $("#vue > .portail-cadre > .portail"), loin = $("#decor-etabli .camp-loin"), vue = $("#vue");
    if (!po || !loin) return;
    const st = getComputedStyle(vue), px = (x) => parseFloat(st[x]) || 0, cadre = po.parentElement;
    const lw = vue.clientWidth - px("paddingLeft") - px("paddingRight"), lh = vue.clientHeight - px("paddingTop") - px("paddingBottom");
    cadre.style.cssText = `width:${vue.clientWidth}px;height:${vue.clientHeight}px`;
    if (po.dataset.taille !== lw + "," + lh) { po.dataset.taille = lw + "," + lh; Object.assign(po.style, { left: px("paddingLeft") + "px", top: px("paddingTop") + "px", width: lw + "px", height: lh + "px" }); }
    camp.poser();
    const feu = po.querySelector("#feu"), rf = feu?.getBoundingClientRect(), rp = po.getBoundingClientRect(), rl = loin.getBoundingClientRect(), rc = cadre.getBoundingClientRect();
    if (!rf?.width) return;
    const avant = rp.width / po.offsetWidth, fw = rf.width / avant, F = [(rf.left + rf.width / 2 - rp.left) / avant, (rf.top + rf.height / 2 - rp.top) / avant];
    const s = rl.width / fw, x = rl.left + rl.width / 2 - rc.left - po.offsetLeft - F[0] * s, y = rl.top + rl.height / 2 - rc.top - po.offsetTop - F[1] * s;
    // Pendant l'entrée (tente.js), la tente est zoomée : on garde la place mesurée avant, qui est la place finale.
    if (!$("#vue > .campement.etabli")?.getAnimations().length) po.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) scale(${s.toFixed(4)})`;
    const caches = P.ids.map((id) => `.sans-equipe .autour[data-agent="${CSS.escape(id)}"]`).concat(P.d.salons.map((f) => `.sans-tente .tente[data-fil="${CSS.escape(f)}"]`));
    const regle = caches.join(",") + "{visibility:hidden}", el = po.querySelector("style");
    if (el.textContent !== regle) el.textContent = regle;
  }

  function placer() {
    const v = $("#atelier"), p = $("#place-etabli"), s = $("#scene-tente"), q = $("#porte-tableau");
    if (!ici()) return P?.obs.disconnect();
    const w = v.clientWidth, borner = (x, a, b) => Math.max(a, Math.min(b, x));
    P.large = w >= 700; P.cote = w >= 900;      // cote : le tableau pend à gauche de l'entrée ; sinon il est au-dessus (téléphone : en dessous)
    v.classList.toggle("a-cote", P.cote);
    const hp = p.clientHeight, dessus = p.offsetTop, genre = P.large ? "large" : "etroit";
    P.ids = quiEstLa(); P.surTable = SUR_TABLE[genre];
    const LANTERNE = P.surTable[0], plan = PLACES[genre][P.ids.length];
    const demi = Math.max(262, ...plan.map(([x, , t]) => Math.abs(x) + t / 2 + 8)), tete = P.cote || q.offsetTop > dessus ? 116 : P.large ? 146 : 178, haut = (P.large ? 182 : 202) + tete;      // tete : la place au-dessus de la table, plus grande si le tableau pend juste au-dessus
    const pied = P.cote ? 8 + q.offsetHeight : 0;      // le bas du tableau, sous lequel les têtes doivent tenir
    const tient = P.cote ? Math.min((hp - pied - 8) / 262, (w - 476) / (demi + 133), (w - 16) / (2 * demi)) : (w / 2 - 4) / demi;
    const e = Math.floor(20 * borner(Math.min(tient, hp / haut), 0.5, 1.35) + 0.01) / 20, k = e / 1.35;
    const ty = Math.round(Math.max(tete * e, pied && pied + 84 * e, (hp - haut * e) * (P.large ? 0.92 : 0.6) + tete * e));
    const cx = P.cote ? Math.max(w / 2, Math.min(w - demi * e - 8, 536 + 180 * k)) : w / 2, h = v.clientHeight, y0 = dessus + ty;
    Object.assign(P, { e, w, ty, cx });
    const cle = [w, h, hp, e, y0, cx, P.ids].join();
    if (cle === P.cles.lieu) { poserPortail(); return vivant(); }
    P.cles.lieu = cle;
    P.assis = P.ids.map((id, i) => { const [x, y, t, derriere] = plan[i]; return { id, x, y, t, derriere }; });
    const droit = cx - 180 * k, lt = P.cote ? Math.min(600, droit - 16) : 0;
    q.style.cssText = P.cote ? `width:${Math.round(lt)}px;left:${Math.round(droit - lt)}px;top:${dessus + 8}px` : "";
    // Fenêtre étroite : l'équipe se décale à droite pour laisser place au tableau, et le nom du projet vient au-dessus de lui, entre ses cordes.
    const decale = P.cote && cx > w / 2 + 4, b = $("#atelier .bienvenue");
    v.classList.toggle("decale", decale);
    b.style.cssText = decale ? `width:${Math.round(lt - 150)}px;transform:translateX(${Math.round(droit - lt / 2 - w / 2)}px)` : "";

    // La tente : son faîte sort de l'écran, son entrée commence sous le titre (ou sous le tableau s'il est au-dessus).
    const faite = -(y0 + 24) / k, pris = (c) => Math.max(430, ...P.assis.filter((a) => a.x * c > 0).map((a) => (Math.abs(a.x) + a.t / 2) * 1.35)), dy = P.large ? 0 : -46;
    const lieu = { w, h, cx, ty: y0, k, faite, haut: Math.min(-250, (dessus + (P.large ? 22 : 4) - y0) / k), gauche: pris(-1), droite: pris(1), etroit: !P.cote, lampe: LANTERNE * 1.35, dy };
    s.innerHTML = interieur({ ...lieu, ombres: P.assis.filter((a) => !a.derriere).map((a) => [a.x * 1.35 + Math.sign(a.x) * 136, a.y * 1.35 - 150, a.t * 0.84, a.t * 0.94]) })
      + `<div class="lueur" style="left:${cx + (LANTERNE - 330) * e}px;top:${y0 - 260 * e}px;width:${660 * e}px;height:${460 * e}px"></div>`;
    const porte = ouverture(lieu); s.firstElementChild.dataset.ouverture = porte;
    s.firstElementChild.style.clipPath = `path(evenodd, "M-9999 -9999H9999V9999H-9999Z${porte}")`;      // l'entrée est ouverte : derrière, le campement
    const boite = ([x, y, t], c, l = 1) => `left:${(cx + x * k - t * k / 2).toFixed(1)}px;top:${(ty + (y + dy) * k - t * k * c).toFixed(1)}px;width:${(t * k).toFixed(1)}px;height:${(t * k * l).toFixed(1)}px`;
    let decor = `<a class="camp-loin" href="#/fils" aria-label="${esc(t("decider.retour_campement", "Retour au campement"))}" style="${boite(FEU_LOIN, 92 / 68, 92 / 68)}"><span class="ecriteau"><b>${esc(t("nav.campement", "Le campement"))}</b></span></a>
      <span class="halo-table" style="left:${cx - 440 * e}px;top:${ty - 60 * e}px;width:${880 * e}px;height:${300 * e}px"></span>`;
    if (P.cote) {      // la guirlande, de la perche au bord de la fenêtre
      const y = -330, x1 = cx + perche(y, faite) * k;
      if (w - x1 > 120) decor += `<svg class="guirlandes" width="${w}" height="10" aria-hidden="true">${guirlande(Math.round(x1), Math.round(ty + y * k), w + 14, Math.round(ty + (y - 34) * k), 30 * k)}</svg>`;
    }
    for (let i = 0; i < 5; i++) decor += `<i class="luciole" style="left:${Math.round(cx + hasard(-150, 130) * k)}px;top:${Math.round(ty + (hasard(-170, -60) + dy) * k)}px;--q:${(-hasard(0, 14)).toFixed(1)}s;--v:${hasard(9, 16).toFixed(1)}s"></i>`;
    $("#decor-etabli").innerHTML = decor + `<div class="pose-table" style="left:${cx - 250 * e}px;top:${ty}px;width:${500 * e}px">${table(P.assis, P.surTable)}</div>`;
    const lan = $("#lanterne"), hl = 122 * e;
    lan.style.cssText = `left:${cx + LANTERNE * e - hl * 0.36}px;top:${ty + 25 * e - hl}px;width:${hl * 0.72}px;height:${hl}px`;

    arreterMarches();
    const cleGens = P.assis.map((a) => a.id + a.x).join() + e;
    const pos = (a) => [Math.round(cx + a.x * e - a.t * e / 2), Math.round(ty + a.y * e - a.t * e / 2), Math.round(a.t * e)];
    if (cleGens === P.cles.gens) gens().forEach((el, i) => { const [x, y] = pos(P.assis[i]); el.style.left = x + "px"; el.style.top = y + "px"; });
    else {
      P.cles.gens = cleGens;
      $("#gens").innerHTML = P.assis.map((a) => { const [x, y, c] = pos(a); return camp.place(a.id, x, y, c, a.derriere ? 20 : a.y < 0 ? 15 : 60, a.derriere ? " derriere" : ""); }).join("");
    }
    const dos = P.assis.filter((a) => a.derriere).length, g_ = $("#gens").style;
    g_.setProperty("--nom", Math.round(Math.max(82, (dos > 3 ? 98 : 128) * e)) + "px"); g_.setProperty("--lettre", dos > 3 && e < 1 ? "12px" : "13px"); g_.setProperty("--table", Math.round(51 * e) + "px");
    for (const id of Object.keys(P.paroles)) poserParole(id);
    o.flamme.then((m) => $("#feu-lanterne") && m?.animer($("#feu-lanterne"), AUTOUR));
    poserPortail();
    vivant();
    // Le titre ou le tableau ont changé de hauteur pendant ce placement : on se recale tout de suite, pas à l'image suivante.
    if ((p.offsetTop !== dessus || p.clientHeight !== hp) && !P.recale) { P.recale = true; try { placer(); } finally { P.recale = false; } }
  }

  // Ce qui change avec l'état de chacun, sans rien redessiner : les noms, les feuilles qui se remplissent, la phrase du haut.
  function vivant() {
    for (const el of gens()) {
      const id = el.dataset.agent, n = el.querySelector(".nom-feu"), outil = occupe(id) && P.outils[id], h = camp.nom(id, outil || "");
      if (n.dataset.vu !== h) { n.dataset.vu = h; n.innerHTML = h; }
      const c = camp.classes(id);
      el.classList.toggle("attend", c.includes("attend")); el.classList.toggle("occupe", c.includes("occupe"));
      if (estOccupeReel(id) && (P.marche?.idle && P.marche.id === id || P.pose?.id === id)) interrompreLibre(id);
      document.querySelector(`#decor-etabli .feuille[data-agent="${CSS.escape(id)}"]`)?.classList.toggle("ecrit", occupe(id));
    }
    for (const n of document.querySelectorAll("#tableau .papier.en_cours")) {
      const t = P.d.taches.find((x) => x.id === Number(n.dataset.t));
      n.classList.toggle("vive", !!t && occupe(t.responsable));
    }
    const r = $("#reste-equipe"), reste = P.d.membres.length - P.ids.length;
    r.hidden = reste < 1; r.textContent = reste > 1 ? t("etabli.et_autres_agents", "et {n} autres agents", { n: reste }) : t("etabli.et_autre_agent", "et {n} autre agent", { n: reste });
    const phrase = motDuProjet(); if ($("#mot-atelier").textContent !== phrase) $("#mot-atelier").textContent = phrase;
    const f = salon(), c = $("#carte-conversation");
    if (c && f) {
      const h = `<b>${f.non_lus ? (f.non_lus > 1 ? t("etabli.nouveaux_msgs", "{n} nouveaux messages", { n: f.non_lus }) : t("etabli.nouveau_msg", "{n} nouveau message", { n: f.non_lus })) : t("etabli.la_conversation", "La conversation")}</b><span>${f.dernier ? o.apercu(f) : t("etabli.rien_encore", "Rien encore : dis-leur bonjour.")}</span>`;
      if (c.dataset.vu !== h) { c.dataset.vu = h; c.innerHTML = h; }
      c.classList.toggle("presse", !!f.non_lus);
    }
  }

  function motDuProjet() {
    if (E.inst.arret_global) return t("etabli.arret_global", "Tout est arrêté. L'équipe reprendra quand tu le décideras.");
    const m = P.d.membres, attend = m.filter((id) => etatDe(id) === "attend"), actifs = m.filter(occupe), liste = (l) => l.map(nomDe).join(t("etabli.et", " et "));
    if (attend.length) return attend.length > 2 ? t("etabli.attendent_nb", "{n} agents attendent ta décision.", { n: attend.length }) : (attend.length > 1 ? t("etabli.attendent_liste", "{liste} attendent ta décision.", { liste: liste(attend) }) : t("etabli.attend_liste", "{liste} attend ta décision.", { liste: liste(attend) }));
    if (actifs.length === 1) {
      const tc = P.d.taches.find((x) => x.responsable === actifs[0] && x.statut === "en_cours");
      return tc ? t("etabli.travaille_sur", "{nom} travaille sur « {titre} ».", { nom: nomDe(actifs[0]), titre: tc.titre }) : t("etabli.est_au_travail", "{nom} est au travail.", { nom: nomDe(actifs[0]) });
    }
    if (actifs.length) return actifs.length > 2 ? t("etabli.sont_au_travail_nb", "{n} agents sont au travail.", { n: actifs.length }) : t("etabli.sont_au_travail_liste", "{liste} sont au travail.", { liste: liste(actifs) });
    const bloque = P.d.taches.find((t) => t.statut === "bloquee");
    if (bloque) return t("etabli.tache_bloquee", "« {titre} » est bloquée : {nom} a besoin de toi.", { titre: bloque.titre, nom: nomDe(bloque.responsable) });
    const restent = P.d.taches.filter((t) => t.statut !== "terminee").length;
    return restent ? (restent > 1 ? t("etabli.tache_attente_plus", "{n} tâches en attente, l'équipe est prête.", { n: restent }) : t("etabli.tache_attente_un", "{n} tâche en attente, l'équipe est prête.", { n: restent })) : (m.length > 1 ? t("etabli.agents_prets_plus", "{n} agents, prêts à s'y mettre.", { n: m.length }) : t("etabli.agents_prets_un", "{n} agent, prêt à s'y mettre.", { n: m.length }));
  }

  // --- leurs gestes ---------------------------------------------------------------------------------------------

  const AUTOUR = { relief: o.relief, calme, etat: etatDe, arrete: () => !!E.inst.arret_global, abritee: true, lueur: () => $("#scene-tente .lueur"),
    agents: () => gens().map((x) => ({ id: x.dataset.agent, el: x.querySelector(".avatar") })).filter((x) => x.el) };
  const centre = (el) => { const r = el.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; };
  const tourner = (id, vers, duree, delai = 0) => { const el = personne(id)?.querySelector(".avatar"); if (el) o.relief()?.tournerVers(el, vers, duree, delai); };
  const geste = (id, nom, cote) => personne(id) && o.relief()?.faireGeste(id, nom, cote);
  const presents = () => (P.assis || []).map((a) => a.id).filter((id) => !ABSENT.includes(etatDe(id)));
  const point = (x, y) => { const r = $("#place-etabli").getBoundingClientRect(); return { x: r.left + P.cx + x * P.e, y: r.top + P.ty + y * P.e }; };
  const lePlan = () => point(P.surTable[1], 30);
  const saFeuille = (id) => { const f = document.querySelector(`#decor-etabli .feuille[data-agent="${CSS.escape(id)}"]`); return f ? centre(f) : lePlan(); };
  const tousRegardent = (point, sauf, duree = 2.4) => presents().filter((id) => id !== sauf).forEach((id) => tourner(id, point, hasard(duree * 0.8, duree * 1.2), hasard(0, 0.5)));

  // Il se déplace à petits bonds, d'un point à l'autre (écarts depuis sa place) ; loin : il rapetisse un peu.
  function bonds_(pts, loin, prof = null) {
    const e = P.e;
    const longs = pts.slice(1).map((p, i) => Math.hypot(p[0] - pts[i][0], p[1] - pts[i][1])), total = longs.reduce((x, z) => x + z, 0) || 1;
    const bonds = Math.max(2, Math.round(total / (52 * e))), n = bonds * 6, cles = [];
    for (let i = 0; i <= n; i++) {
      let d = total * i / n, k = 0;
      while (k < longs.length - 1 && d > longs[k]) d -= longs[k++];
      const u = longs[k] ? Math.min(1, d / longs[k]) : 1, saut = Math.abs(Math.sin((i / n) * bonds * Math.PI));
      const x = pts[k][0] + (pts[k + 1][0] - pts[k][0]) * u, z = pts[k][1] + (pts[k + 1][1] - pts[k][1]) * u;
      const yReel = prof ? prof.y0 + z / e : 0;
      const petit = prof ? tailleProfondeur(yReel) / prof.t0 : 1 - loin * i / n;
      const cle = { transform: `translate(${x.toFixed(1)}px, ${(z - saut * 11 * e).toFixed(1)}px) rotate(${(Math.sin((i / n) * bonds * Math.PI) * 4).toFixed(1)}deg) scale(${(petit * (1 + 0.03 * saut)).toFixed(3)}, ${(petit * (1 - 0.05 * (1 - saut))).toFixed(3)})` };
      if (prof) cle.zIndex = yReel >= 52 ? 60 : yReel >= 8 ? 40 : 20;
      cles.push(cle);
    }
    return { cles, duree: Math.max(650, Math.min(2200, total / (0.24 * e))) };
  }
  const estOccupeReel = (id) => occupe(id) || etatDe(id) === "attend" || etatDe(id) === "range";
  const estLibre = (id) => !estOccupeReel(id) && !ABSENT.includes(etatDe(id)) && (!P.orateur || P.orateur.id !== id) && P.pose?.id !== id;
  const tailleProfondeur = (y) => Math.max(62, Math.min(120, 88 + (y + 32) * (y < -32 ? 0.42 : 0.25)));
  const enUnites = (el, dx = 0, dy = 0) => {
    const rp = $("#place-etabli")?.getBoundingClientRect(), r = el?.getBoundingClientRect();
    if (!rp || !r?.width) return null;
    return [(r.left + r.width / 2 - rp.left - P.cx) / P.e + dx, (r.top + r.height / 2 - rp.top - P.ty) / P.e + dy];
  };
  function partir(id, pts, loin, opts = {}) {
    const el = personne(id);
    if (!el) return Promise.resolve(false);
    const { cles, duree } = bonds_(pts, loin, opts.prof || null), z = el.style.zIndex, fin = pts[pts.length - 1];
    if (opts.z !== undefined) { el.style.zIndex = opts.z; el.classList.add("marche"); }
    else if (loin) { el.style.zIndex = 8; el.classList.add("marche"); }
    P.marche = { id, el, z, cles, duree, idle: !!opts.idle, anim: el.animate(cles, { duration: duree, fill: "forwards", easing: "linear" }) };
    SONS.pas(id);      // il se met en marche : un seul bruit de pas pour tout le trajet
    tourner(id, { x: centre(el).x + fin[0] * 2, y: centre(el).y + fin[1] }, duree / 1000);
    return P.marche.anim.finished.then(() => true, () => false);
  }
  // Jusqu'au tableau, en passant derrière la table. Pendu à gauche, on se place dessous, à côté de la table ; au-dessus, derrière elle.
  async function aller(id, x) {
    const a = P.assis.find((b) => b.id === id), e = P.e, versLaDroite = a?.x > 0;
    if (!personne(id) || !a || P.marche || !P.large) return false;
    const au = (tx, ty) => [(tx - a.x) * e, (ty - a.y) * e], vise = (Math.max(46, Math.min(P.w - 60, x)) - P.cx) / e;
    if (!P.cote) { const fin = au(vise, 50 - P.ty / e); return partir(id, a.derriere ? [[0, 0], fin] : [[0, 0], [-Math.sign(a.x) * 16 * e, fin[1] * 0.72], fin], 0.2); }
    const fin = au(Math.min(-272, vise), 10);
    if (a.derriere) return partir(id, [[0, 0], au(-276, a.y), fin], 0.1);
    return partir(id, versLaDroite ? [[0, 0], au(a.x - 60, -34), au(-276, -34), fin] : [[0, 0], fin], 0.1);
  }
  // Auprès d'un collègue : derrière la table, il longe le plateau jusqu'à lui ; sur le côté, il s'en approche.
  async function rejoindre(id, autre) {
    const a = P.assis.find((b) => b.id === id), b = P.assis.find((c) => c.id === autre), e = P.e;
    if (!a || !b || P.marche) return false;
    const s = Math.sign(b.x - a.x) || 1;
    if (!a.derriere) return partir(id, [[0, 0], [-Math.sign(a.x) * (P.large ? 40 : 14) * e, -16 * e]], 0);
    const devant = P.assis.filter((c) => c.derriere && c.id !== id && (c.x - a.x) * s > 0).map((c) => Math.abs(c.x - a.x) - 92);      // sans bousculer personne
    const feu = (P.surTable[0] - a.x) * s;      // ni se cacher derrière la lanterne
    const pas = Math.min(...devant, feu > 0 ? feu - 76 : 999, s > 0 ? 196 - a.x : a.x + 196);
    return pas < 24 ? false : partir(id, [[0, 0], [s * pas * e, 0]], 0);
  }
  async function revenir(rapide = false) {
    const m = P?.marche;
    if (!m) return;
    m.el.classList.remove("detente");
    SONS.pas(m.id);      // il repart vers sa place
    const dur = rapide ? Math.min(460, m.duree * 0.55) : m.duree;
    const retour = m.el.animate([...m.cles].reverse(), { duration: dur, fill: "forwards", easing: "linear" });
    m.anim.cancel(); m.anim = retour;
    tourner(m.id, lePlan(), dur / 1000);
    await retour.finished.catch(() => {});
    finirMarche(m);
  }
  function nettoyerDecors() {
    document.querySelector("#decor-etabli .tasse")?.classList.remove("chaude");
    $("#lanterne")?.classList.remove("lanterne-clin");
    document.querySelector("#scene-tente .sac-dos")?.classList.remove("tressaille");
    document.querySelector("#decor-etabli .guirlandes")?.classList.remove("balance");
  }
  function finirMarche(m) { m.anim.cancel(); m.el.style.zIndex = m.z; m.el.classList.remove("marche", "detente"); if (P?.marche === m) P.marche = null; }
  function finirPose(p) { if (!p) return; p.anim.cancel(); p.el.style.zIndex = p.z; p.el.classList.remove("marche", "detente"); if (P?.pose === p) P.pose = null; }
  function arreterMarches() { if (P?.interrompre) { const f = P.interrompre; P.interrompre = null; f(); } if (P?.marche) finirMarche(P.marche); if (P?.pose) finirPose(P.pose); nettoyerDecors(); }
  function interrompreLibre(id) {
    if (!P) return;
    if (P.interrompre && (!id || P.marche?.id === id || P.pose?.id === id)) { const f = P.interrompre; P.interrompre = null; f(); }
    if (P.pose && (!id || P.pose.id === id) && !P.marche) {
      const p = P.pose; P.pose = null; P.marche = p;
      revenir(true);
    }
  }
  function attendreLibre(ms, id) {
    const moi = P;
    return new Promise((res) => {
      let fait = false;
      const fin = (ok) => { if (fait) return; fait = true; clearTimeout(t); if (moi && moi.interrompre === stop) moi.interrompre = null; res(ok); };
      const stop = () => fin(false);
      const t = setTimeout(() => fin(P === moi && ici() && (!id || !estOccupeReel(id))), ms);
      if (moi) moi.interrompre = stop;
    });
  }

  // Une feuille (un travail confié) ou un mot plié (un message entre eux) vole de l'un à l'autre.
  async function passer(de, a, mot) {
    const A = personne(de), B = personne(a), r = $("#place-etabli").getBoundingClientRect();
    if (!A || !B || calme() || document.hidden) return;
    const p = centre(A), q = centre(B), f = document.createElement("span"), l = Math.hypot(q.x - p.x, q.y - p.y);
    tourner(de, q, 2.6); tourner(a, p, 2.6, 0.15);
    f.className = "vol" + (mot ? " mot" : "");
    f.innerHTML = mot ? '<svg viewBox="0 0 34 26"><path d="M2 12L32 2L22 24L14 16Z" fill="#FFF3E2"/><path d="M32 2L14 16L13 24L18 19" fill="#D9C7B0"/></svg>'
      : '<svg viewBox="0 0 28 34"><path d="M3 2H20L26 8V32H3Z" fill="#FFF3E2"/><path d="M8 12H20M8 18H21M8 24H16" stroke="#8A7768" stroke-width="2.200" stroke-linecap="round"/></svg>';
    f.style.cssText = `left:${p.x - r.left}px;top:${p.y - r.top - 14}px`;
    $("#paroles").append(f);
    await attendre(280);
    const arc = Math.min(120, 40 + l * 0.2), n = 18, dx = q.x - p.x, dy = q.y - p.y;
    await f.animate(Array.from({ length: n + 1 }, (_, i) => { const u = i / n; return { opacity: u < 0.08 ? u * 12 : u > 0.94 ? (1 - u) * 16 : 1,
      transform: `translate(-50%, -50%) translate(${(dx * u).toFixed(1)}px, ${(dy * u - Math.sin(u * Math.PI) * arc).toFixed(1)}px) rotate(${(mot ? Math.sign(dx) * (-18 + 36 * u) : -14 + 28 * u).toFixed(1)}deg) scaleX(${mot && dx < 0 ? -1 : 1})` }; }),
      { duration: Math.max(700, Math.min(1300, l * 2.4)), easing: "ease-in-out" }).finished.catch(() => {});
    f.remove();
    geste(a, auSort(["hoche", "content"])); geste(de, "cligne");
  }

  // Une tâche finie : des étincelles s'échappent de sa feuille.
  function eclats(n) {
    if (!n) return;
    const r = $("#place-etabli").getBoundingClientRect(), q = n.getBoundingClientRect();
    for (let i = 0; i < 16; i++) {
      const s = document.createElement("i"), a = hasard(-Math.PI, 0), l = hasard(40, 120);
      s.className = "etincelle"; s.style.cssText = `left:${q.left - r.left + hasard(0.1, 0.9) * q.width}px;top:${q.top - r.top + q.height / 2}px;background:${auSort(["#FFD978", "#FFB03A", "#FF8A3D", "#9ED8A8"])}`;
      $("#paroles").append(s);
      s.animate([{ transform: "scale(1)", opacity: 1 }, { transform: `translate(${Math.cos(a) * l}px, ${Math.sin(a) * l}px) scale(.9)`, opacity: 1, offset: 0.5 }, { transform: `translate(${Math.cos(a) * l * 1.2}px, ${Math.sin(a) * l + 50}px) scale(.2)`, opacity: 0 }],
        { duration: hasard(800, 1400), easing: "cubic-bezier(.2,.7,.5,1)" }).finished.then(() => s.remove(), () => s.remove());
    }
  }

  // Ce qu'un agent dit, au-dessus de sa tête. enCours : il est en train de l'écrire.
  const propre = (t) => String(t || "").replace(/```[\s\S]*?(```|$)/g, " ").replace(/[*_`#>]+/g, "").replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").replace(/\s+/g, " ").trim();
  function dire(id, texte, enCours) {
    const el = personne(id), a = P.assis?.find((b) => b.id === id);
    let t = propre(texte);
    if (!el || !a || !t) return;
    if (t.length > 150) t = enCours ? "…" + t.slice(-140).replace(/^\S*\s/, "") : t.slice(0, 148).replace(/\s\S*$/, "") + "…";
    let b = P.paroles[id];
    if (!b?.el.isConnected) {
      b = P.paroles[id] = { el: document.createElement("a") };
      b.el.className = "parole"; b.el.href = `#/fil/${encodeURIComponent(P.fil)}`;
      $("#paroles").append(b.el);
    }
    b.el.textContent = t; b.el.classList.toggle("en-cours", !!enCours);
    poserParole(id);
    clearTimeout(b.fin);
    b.fin = setTimeout(() => { b.el.classList.add("part"); setTimeout(() => b.el.remove(), 260); delete P?.paroles[id]; }, enCours ? 5000 : 3500 + t.length * 45);
  }
  function poserParole(id) {      // au-dessus de sa tête, même si la scène vient de changer de taille
    const a = P.assis.find((b) => b.id === id), b = P.paroles[id];
    if (!a) return b.el.remove();
    const large = Math.min(230, P.w - 24), x = P.cx + a.x * P.e, g = Math.max(12, Math.min(P.w - large - 12, x - large / 2));
    b.el.style.cssText = `left:${g}px;width:${large}px;bottom:calc(100% - ${Math.round(P.ty + (a.y - a.t / 2) * P.e - 8)}px);--bec:${Math.round(x - g)}px`;
  }

  // --- ce qui se passe vraiment -----------------------------------------------------------------------------------

  const duProjet = (fil) => P.d.salons.includes(fil) || (fil.startsWith("tache:") && P.d.taches.some((t) => "tache:" + t.id === fil));
  const entreEux = (fil) => { const m = fil.startsWith("dm:") ? fil.slice(3).split("~") : []; return m.length === 2 && m.every((x) => P.d.membres.includes(x)) ? m : null; };

  function evenement(d) {      // tout ce qui arrive en direct (app.js) : on garde ce qui concerne ce projet
    if (!ici() || !P.assis || !d.fil || document.hidden) return;
    const id = (d.auteur || "").startsWith("agent:") ? d.auteur.slice(6) : null, deux = entreEux(d.fil);
    if (!duProjet(d.fil) && !deux) return;
    if (d.type === "outil" && id) {
      try { P.outils[id] = o.libelleEtape(JSON.parse(d.texte || "{}")); } catch { /* étape illisible : on garde l'état */ }
      vivant();
    } else if (d.type === "texte" && id && !deux) {
      dire(id, P.textes[d.fil] = (P.textes[d.fil] || "") + (d.texte || ""), true);
      if (Date.now() - (P.ecoute || 0) > 2600 && personne(id)) { P.ecoute = Date.now(); P.orateur = { id, a: Date.now() }; tousRegardent(centre(personne(id)), id, 2.6); }
    } else if (d.type === "debut" || d.type === "rien") delete P.textes[d.fil];
    else if (d.type === "message" && id) {
      delete P.outils[id]; delete P.textes[d.fil];
      if (deux) passer(id, deux.find((x) => x !== id), true);
      else { dire(id, d.texte); if (personne(id)) { P.orateur = { id, a: Date.now() }; tousRegardent(centre(personne(id)), id, 3); setTimeout(() => ici() && presents().filter((x) => x !== id && Math.random() < 0.6).forEach((x) => geste(x, "hoche")), 1500); } }
    } else if (d.type === "message" && d.auteur === "utilisateur") {      // tu leur parles : ils te regardent
      presents().forEach((x) => { tourner(x, null, hasard(2, 3), hasard(0, 0.4)); if (Math.random() < 0.6) setTimeout(() => ici() && geste(x, "hoche"), hasard(500, 1300)); });
    }
  }

  // Les tâches ont changé : on joue ce qui s'est passé, puis le tableau est à jour. Un changement à la fois.
  function recharger() {
    if (!ici()) return Promise.resolve();
    const moi = P;
    P.suite = P.suite.then(async () => {
      if (P !== moi || !ici()) return;
      const d = await api(`/api/fils/${encodeURIComponent(moi.fil)}/etabli`);
      if (P !== moi || !ici()) return;
      await jouer(d);
    }).catch(() => {});
    return P.suite;
  }
  async function jouer(d) {
    const moi = P, avant = new Map(P.d.taches.map((t) => [t.id, t])), bougent = [], passes = [];
    for (const t of d.taches) {
      const a = avant.get(t.id);
      if (a && colonne(a) !== colonne(t)) bougent.push(t);
      if (a && a.responsable !== t.responsable) passes.push([a.responsable, t.responsable]);
    }
    const equipe = d.membres.join() !== P.d.membres.join(), finir = () => { P.d = d; dessinerTableau(); if (equipe) placer(); else vivant(); };
    if (calme() || document.hidden || !P.assis) return finir();
    for (const [de, a] of passes.slice(0, 2)) { await passer(de, a); if (P !== moi || !ici()) return; }
    const t = bougent.find((x) => personne(x.responsable) && !ABSENT.includes(etatDe(x.responsable))), n = t && document.querySelector(`#tableau [data-t="${t.id}"]`);
    const r = $("#place-etabli").getBoundingClientRect();
    if (bougent.length) tousRegardent(centre($("#tableau")), t?.responsable, 3.4);
    if (P.marche?.idle || P.pose) interrompreLibre();
    for (let i = 0; i < 40 && P === moi && P.marche; i++) await attendre(100);      // une visite finit d'abord
    if (P !== moi || !ici()) return;
    const la = n && await aller(t.responsable, centre(n).x - r.left);
    if (P !== moi || !ici()) return;
    if (la) { tourner(t.responsable, centre(n), 3); await attendre(450); if (P !== moi || !ici()) return; }
    const places = new Map([...document.querySelectorAll("#tableau .papier[data-t]")].map((x) => [x.dataset.t, x.getBoundingClientRect()]));
    finir();
    for (const x of document.querySelectorAll("#tableau .papier[data-t]")) {
      const p = places.get(x.dataset.t), q = x.getBoundingClientRect();
      if (!p) { if (avant.size) x.animate([{ opacity: 0, transform: "translateY(-26px) rotate(-7deg)" }, { opacity: 1, transform: "translateY(3px) rotate(1deg)", offset: 0.7 }, { opacity: 1, transform: "none" }], { duration: 520, easing: "ease-out" }); continue; }
      const dx = p.left - q.left, dy = p.top - q.top;
      if (Math.abs(dx) + Math.abs(dy) < 3) continue;
      const loin = Math.abs(dx) > 30;
      x.style.zIndex = loin ? 5 : "";
      x.animate([{ transform: `translate(${dx}px, ${dy}px)` }, ...(loin ? [{ transform: `translate(${dx * 0.5}px, ${dy * 0.5 - 22}px) rotate(5deg) scale(1.05)` }] : []), { transform: "none" }], { duration: loin ? 780 : 380, easing: "ease-in-out" }).finished.then(() => { x.style.zIndex = ""; }, () => {});
    }
    if (bougent.length) await attendre(900);
    if (P !== moi || !ici()) return;
    const finie = bougent.find((x) => x.statut === "terminee"); if (finie) eclats(document.querySelector(`#tableau [data-t="${finie.id}"]`) || $("#tableau .terminee"));
    if (finie) presents().forEach((id) => setTimeout(() => ici() && geste(id, auSort(["content", "saut", "sautille"])), hasard(0, 450)));
    else if (t) geste(t.responsable, "hoche");
    await attendre(bougent.length ? 350 : 0);
    if (la && P === moi) await revenir();
  }

  // --- entre-temps, ils vivent ------------------------------------------------------------------------------------

  function vie() {
    if (!ici()) return;
    P.horloge = setTimeout(vie, hasard(1500, 3400));
    if (calme() || document.hidden || E.inst.arret_global || !P.assis || P.marche) return;
    const la = presents(), actifs = la.filter(occupe), x = Math.random();
    if (!la.length) return;
    if (P.orateur && Date.now() - P.orateur.a < 5000) {      // quelqu'un parle : on l'écoute
      const a = auSort(la.filter((id) => id !== P.orateur.id)), b = personne(P.orateur.id);
      if (a && b) { tourner(a, centre(b), hasard(1.8, 3)); if (x < 0.35) geste(a, "hoche"); }
      return;
    }
    if (actifs.length) {
      const a = auSort(actifs), autres = la.filter((id) => id !== a), b = auSort(actifs.length > 1 ? actifs.filter((id) => id !== a) : autres);
      if (x < 0.5 || !b) { tourner(a, saFeuille(a), hasard(2, 3.6)); if (x < 0.2) setTimeout(() => ici() && geste(a, auSort(["hoche", "plisse"])), 900); }
      else if (x < 0.86) consulter(a, b);
      else seDegourdir(a);
      const c = auSort(autres.filter((id) => !occupe(id)));      // les autres suivent ce qu'il fait
      if (c && Math.random() < 0.4) tourner(c, centre(personne(a)), hasard(1.4, 2.6), hasard(0.2, 0.8));
      return;
    }
    const libres = la.filter(estLibre);
    const dormeur = (P.assis || []).map((p) => p.id).find((id) => etatDe(id) === "dort" && P.pose?.id !== id);
    if (dormeur && !P.pose && !P.marche && P.large && Date.now() > (P.reposLibres || 0)) return coinDetente(dormeur, true);
    if (libres.length && !P.marche && Date.now() > (P.reposLibres || 0) && x < 0.42) return vieDecor(auSort(libres));
    const a = auSort(libres.length ? libres : la), b = auSort((libres.length ? libres : la).filter((id) => id !== a));
    if (x < 0.48 && b) { tourner(a, centre(personne(b)), 2.6); tourner(b, centre(personne(a)), 2.2, 0.5); setTimeout(() => ici() && geste(b, auSort(["cligne", "hoche", "content", "penche"])), 1300); }
    else if (x < 0.66) tourner(a, centre($("#tableau")), hasard(1.6, 2.8));
    else if (x < 0.80) { tourner(a, lePlan(), hasard(1.6, 2.6)); if (b) tourner(b, lePlan(), hasard(1.4, 2.4), 0.6); }
    else if (x < 0.91) tourner(a, null, hasard(1.2, 2));
    else seDegourdir(a);
  }
  // Deux collègues se parlent, se penchent sur le plan, sont d'accord.
  function consulter(a, b) {
    if (Math.random() < 0.5 && Date.now() > P.visite) return rendreVisite(a, b);
    const A = personne(a), B = personne(b), vite = (ms, f) => setTimeout(() => ici() && !P.marche && f(), ms);
    tourner(a, centre(B), 1.8); tourner(b, centre(A), 1.6, 0.4);
    vite(900, () => geste(a, "penche", centre(B).x > centre(A).x ? 1 : -1));
    vite(1900, () => { tourner(a, lePlan(), 2.2); tourner(b, lePlan(), 2); });
    vite(3000, () => geste(b, "hoche")); vite(3500, () => geste(a, auSort(["hoche", "cligne", "content"])));
  }
  // Il vient voir un collègue : ils regardent sa feuille ensemble, se mettent d'accord, et il retourne à sa place.
  async function rendreVisite(a, b) {
    P.visite = Date.now() + hasard(9000, 20000);
    const moi = P, encore = () => P === moi && ici();
    tourner(b, centre(personne(a)), 2.4, 0.3);
    if (!await rejoindre(a, b)) return encore() && consulter(a, b);
    if (!encore()) return;
    tourner(a, centre(personne(b)), 1.2); tourner(b, centre(personne(a)), 1.2);
    await attendre(1000); if (!encore()) return;
    tourner(a, saFeuille(b), 2.2); tourner(b, saFeuille(b), 2);
    await attendre(1500); if (!encore()) return;
    geste(a, auSort(["hoche", "penche"]), centre(personne(b)).x > centre(personne(a)).x ? 1 : -1);
    await attendre(900); if (!encore()) return;
    geste(b, auSort(["hoche", "content", "cligne"])); tourner(b, centre(personne(a)), 1.2);
    await attendre(800); if (encore()) await revenir();
  }
  // Il va jeter un œil au tableau (à sa tâche s'il en a une), puis revient à sa place. De temps en temps seulement.
  async function seDegourdir(id) {
    if (Date.now() < P.promenade || !P.large) return tourner(id, centre($("#tableau")), 2);
    P.promenade = Date.now() + hasard(22000, 45000);
    const moi = P, t = P.d.taches.find((x) => x.responsable === id && x.statut !== "terminee"), n = (t && document.querySelector(`#tableau [data-t="${t.id}"]`)) || auSort([...document.querySelectorAll("#tableau .col-t")]);
    if (!await aller(id, centre(n).x - $("#place-etabli").getBoundingClientRect().left) || P !== moi) return;
    tourner(id, centre(n), 1.8);
    await attendre(1000); if (P !== moi || !ici()) return;
    geste(id, auSort(["hoche", "penche"]));
    await attendre(1100); if (P === moi) await revenir();
  }

  // --- vie d'attente avec le décor de la tente (tasse, lanterne, ouverture, sac à dos, lampions, sacs de couchage) ---

  // Tirage pondéré : regarder dehors au seuil de la tente (dehors) reste l'interaction la plus rare.
  const POIDS_VIE_TENTE = { tasse: 4, detente: 4, lanterne: 4, sac: 4, lampions: 3, dehors: 1 };
  function choisirVieTente() {
    const entrees = Object.entries(POIDS_VIE_TENTE), total = entrees.reduce((s, [, p]) => s + p, 0);
    let r = Math.random() * total;
    for (const [nom, p] of entrees) { r -= p; if (r <= 0) return nom; }
    return "tasse";
  }
  function vieDecor(id, force) {
    if (!P || !ici() || calme() || document.hidden || P.marche) return Promise.resolve(false);
    P.reposLibres = Date.now() + hasard(9500, 17500);
    const choix = force || choisirVieTente();
    if (choix === "tasse") return pauseTasse(id);
    if (choix === "lanterne") return clinLanterne(id);
    if (choix === "dehors") return regardDehors(id);
    if (choix === "detente") return coinDetente(id, false);
    return curiositeDecor(id, choix);
  }

  async function pauseTasse(id) {
    const a = P.assis.find((b) => b.id === id), tasse = document.querySelector("#decor-etabli .tasse"), e = P.e;
    if (!a || !tasse || P.marche || !estLibre(id)) return false;
    const moi = P, LAN = P.surTable[0], au = (tx, ty) => [(tx - a.x) * e, (ty - a.y) * e];
    const proche = a.derriere && Math.abs(a.x - (LAN + 44)) < 75;
    const cible = proche ? [Math.min(196, LAN + 56), -30] : [Math.min(260, LAN + 108), 18];
    const loin = 1 - tailleProfondeur(cible[1]) / a.t;
    const pts = proche ? [[0, 0], au(cible[0], cible[1])] : a.derriere ? [[0, 0], au(Math.max(a.x, 195), -44), au(cible[0], cible[1])] : a.x < 0 ? [[0, 0], au(a.x, 82), au(cible[0], 72), au(cible[0], cible[1])] : [[0, 0], au(cible[0], cible[1])];
    const ok = await partir(id, pts, loin, { z: proche ? 20 : 60, idle: true });
    if (!ok || P !== moi || !ici()) { nettoyerDecors(); return false; }
    tourner(id, centre(tasse), 2.8);
    tasse.classList.add("chaude");
    geste(id, "penche", -1);
    const calmeOk = await attendreLibre(2400, id);
    if (calmeOk && P === moi && ici()) { geste(id, "hoche"); await attendreLibre(650, id); }
    tasse.classList.remove("chaude");
    if (P === moi && ici()) await revenir(!calmeOk);
    return true;
  }

  async function coinDetente(id, dort = false) {
    const a = P.assis.find((b) => b.id === id), e = P.e;
    if (!a || P.marche || P.pose || !P.large) return false;
    if (!dort && !estLibre(id)) return false;
    const moi = P, sacs = document.querySelector("#scene-tente .sacs-couchage");
    const pos = enUnites(sacs, -8, 22) || [-440, 96];
    const devantG = P.assis.filter((b) => b.id !== id && !b.derriere && b.x < 0);
    let tx = Math.max(-P.cx / e + 52, Math.min(-380, pos[0]));
    for (const b of devantG) if (Math.abs(tx - b.x) < 126) tx = Math.max(-P.cx / e + 48, b.x - 132);
    const ty = Math.max(54, Math.min(116, pos[1]));
    const au = (x, y) => [(x - a.x) * e, (y - a.y) * e], loin = 1 - tailleProfondeur(ty) / a.t;
    // Trajet strictement au sol : contourne la table, descend sur le tapis et passe derrière le voisin de gauche (z=40 < 60) avant d'avancer devant les sacs.
    const yPassage = 26;
    const pts = a.derriere ? [[0, 0], au(-255, -20), au(-275, yPassage), au(tx, yPassage + 6), au(tx, ty)]
      : a.x > 0 ? [[0, 0], au(a.x, 32), au(-275, yPassage), au(tx, yPassage + 6), au(tx, ty)]
      : [[0, 0], au(tx, ty)];
    const ok = await partir(id, pts, loin, { z: 40, idle: true, prof: { y0: a.y, t0: a.t } });
    if (!ok || P !== moi || !ici()) return false;
    const pose = P.marche; P.marche = null; P.pose = pose;
    pose.el.classList.add("detente");
    tourner(id, lePlan(), 3);
    if (dort) return true;
    const calmeOk = await attendreLibre(hasard(5500, 8000), id);
    if (P === moi && ici() && P.pose === pose) { P.pose = null; P.marche = pose; await revenir(!calmeOk); }
    return true;
  }

  async function clinLanterne(id) {
    const lan = $("#lanterne"), el = personne(id);
    if (!lan || !el || !estLibre(id)) return false;
    const moi = P;
    tourner(id, centre(lan), 2.8);
    await attendreLibre(360, id);
    if (P !== moi || !ici() || !estLibre(id)) return false;
    geste(id, auSort(["hoche", "content"]));
    lan.classList.add("lanterne-clin");
    await attendreLibre(1450, id);
    lan.classList.remove("lanterne-clin");
    return true;
  }

  async function regardDehors(id) {
    const a = P.assis.find((b) => b.id === id), e = P.e;
    if (!a || P.marche || !P.large || !estLibre(id)) return false;
    const moi = P, cote = a.x < 0 ? -1 : 1, tx = cote * hasard(36, 56), ty = -62;
    const au = (x, y) => [(x - a.x) * e, (y - a.y) * e], loin = 1 - tailleProfondeur(ty) / a.t;
    const pts = a.derriere ? [[0, 0], au(a.x * 0.65, -48), au(tx, ty)] : [[0, 0], au(Math.sign(a.x || -1) * 290, -26), au(Math.sign(a.x || -1) * 155, -52), au(tx, ty)];
    const ok = await partir(id, pts, loin, { z: 6, idle: true });
    if (!ok || P !== moi || !ici()) return false;
    const feuLoin = document.querySelector("#decor-etabli .camp-loin");
    tourner(id, feuLoin ? centre(feuLoin) : point(0, -160), 3.4);
    await attendreLibre(850, id);
    if (P === moi && ici() && !estOccupeReel(id)) geste(id, auSort(["penche", "cligne"]), tx > 0 ? -1 : 1);
    const calmeOk = await attendreLibre(2200, id);
    if (P === moi && ici()) await revenir(!calmeOk);
    return true;
  }

  async function curiositeDecor(id, mode = "sac") {
    const a = P.assis.find((b) => b.id === id), e = P.e;
    if (!a || P.marche || !estLibre(id)) return false;
    const moi = P, sac = document.querySelector("#scene-tente .sac-dos"), guirl = document.querySelector("#decor-etabli .guirlandes");
    if (mode === "sac" && sac && P.large) {
      const pos = enUnites(sac, 46, 26);
      if (pos) {
        const tx = Math.max(-P.cx / e + 60, Math.min(-255, pos[0])), ty = Math.max(20, Math.min(92, pos[1]));
        const au = (x, y) => [(x - a.x) * e, (y - a.y) * e], loin = 1 - tailleProfondeur(ty) / a.t;
        const pts = a.derriere ? [[0, 0], au(-280, -32), au(tx, ty)] : a.x > 0 ? [[0, 0], au(a.x, -40), au(-280, -36), au(tx, ty)] : [[0, 0], au(tx, ty)];
        const ok = await partir(id, pts, loin, { z: 60, idle: true });
        if (!ok || P !== moi || !ici()) return false;
        tourner(id, centre(sac), 2.5);
        geste(id, "penche", -1);
        sac.classList.add("tressaille");
        const calmeOk = await attendreLibre(1650, id);
        sac.classList.remove("tressaille");
        if (calmeOk && P === moi && ici()) { geste(id, "content"); await attendreLibre(500, id); }
        if (P === moi && ici()) await revenir(!calmeOk);
        return true;
      }
    }
    if (guirl) {
      tourner(id, centre(guirl), 2.8);
      guirl.classList.add("balance");
      await attendreLibre(550, id);
      if (P === moi && ici() && estLibre(id)) geste(id, auSort(["hoche", "cligne"]));
      await attendreLibre(1800, id);
      guirl.classList.remove("balance");
      return true;
    }
    return false;
  }

  // --- la page ----------------------------------------------------------------------------------------------------

  async function ouvrir(fil) {
    clearTimeout(P?.horloge); P?.obs?.disconnect(); P = null;
    const [d, loin] = await Promise.all([api(`/api/fils/${encodeURIComponent(fil)}/etabli`), o.campement()]);
    P = { fil: d.fil, d, cles: {}, paroles: {}, textes: {}, outils: {}, suite: Promise.resolve(), promenade: Date.now() + hasard(6000, 14000), visite: Date.now() + 3000, marche: null };
    o.titre(nomProjet());
    const autres = d.salons.filter((s) => s !== d.fil).map((s) => E.fils.find((f) => f.id === s)).filter(Boolean), convers = `#/fil/${encodeURIComponent(d.fil)}`;
    $("#vue").innerHTML = `<div class="portail-cadre" aria-hidden="true" inert><div class="portail loin sans-equipe sans-tente"><div id="alentours"></div>${loin}<style></style></div></div>
      <div class="campement etabli"><section class="veillee" id="atelier" data-fil="${esc(d.fil)}"><div class="scene" id="scene-tente" aria-hidden="true"></div>
        <div class="bienvenue"><h2>${esc(nomProjet())}</h2><p id="mot-atelier"></p></div>
        <div class="porte-tableau" id="porte-tableau"><div class="tableau" id="tableau" aria-label="${esc(t("etabli.tableau_aria", "Tâches du projet"))}"></div></div>
        <div class="place-etabli" id="place-etabli"><div id="decor-etabli"></div><div id="gens"></div><div class="lanterne" id="lanterne" aria-hidden="true">${LANTERNE_HTML}</div><div id="paroles"></div></div>
        <div class="bas-feu"><div class="place-avis-ia"></div><a class="carte-attente carte-conversation" id="carte-conversation" href="${convers}"></a>
          <form class="saisie" id="saisie-atelier"><textarea id="texte-atelier" rows="1" aria-label="${esc(t("etabli.ecrire_equipe_aria", "Écrire à l'équipe du projet"))}" placeholder="${esc(t("etabli.ecrire_equipe_placeholder", "Écris à l'équipe…"))}"></textarea>
            <button type="submit" class="rond envoyer" aria-label="${esc(t("bulle.envoyer", "Envoyer"))}">${ico("envoyer", 20)}</button></form>
          <div class="liens-feu" role="navigation" aria-label="${esc(t("etabli.actions_rapides_aria", "Actions rapides de l'établi"))}"><a class="lf-btn" href="#/fils" title="${esc(t("etabli.retourner_campement", "Retourner au campement"))}"><span class="lf-ic" aria-hidden="true"><svg class="ic" viewBox="0 0 24 24"><path fill="currentColor" fill-opacity=".16" d="M12.2 3c.9 3.7 5.8 5 5.8 10.6a6 6 0 0 1-12 0c0-2.8 1.7-4.4 2.8-6.8.9 1.8 2 2 2 2s.9-2.8 1.4-5.8z"/></svg></span><span class="lf-lbl">${esc(t("nav.campement", "Le campement"))}</span></a><a class="lf-btn lf-accent" href="#/nouvelle-tache/${encodeURIComponent(d.fil)}" title="${esc(t("etabli.confier_nouvelle_tache", "Confier une nouvelle tâche"))}"><span class="lf-ic" aria-hidden="true"><svg class="ic" viewBox="0 0 24 24"><rect x="3.5" y="3.5" width="17" height="17" rx="5" fill="currentColor" fill-opacity=".16"/><path d="M8.5 12.2l2.5 2.5 4.8-5.2"/></svg></span><span class="lf-lbl">${esc(t("etabli.plus_tache", "+ Tâche"))}</span></a><a class="lf-btn" href="${convers}" id="reste-equipe" hidden></a>${autres.map((f) => `<a class="lf-btn" href="#/fil/${encodeURIComponent(f.id)}"><span class="lf-lbl">${esc(o.joli(f.nom))}</span></a>`).join("")}</div></div></section></div>`;
    dessinerTableau();
    P.obs = new ResizeObserver(() => placer());
    camp.allumer();      // le campement, au loin
    P.obs.observe($("#atelier")); P.obs.observe($("#place-etabli")); P.obs.observe($("#place-feu"));
    placer();
    traduireDOM($("#vue"));
    const zone = $("#texte-atelier"), salon_ = P.fil;
    o.zoneQuiGrandit(zone, $("#saisie-atelier"));
    $("#saisie-atelier").addEventListener("submit", async (ev) => {      // on reste ici : ils répondent devant toi
      ev.preventDefault();
      const texte = zone.value.trim();
      if (!texte) return;
      zone.value = ""; zone.style.height = "auto";
      try { await api(`/api/fils/${encodeURIComponent(salon_)}/messages`, { methode: "POST", corps: { texte } }); } catch (er) { o.erreur(er); zone.value = texte; }
    });
    $("#atelier").__vie = (nom, id) => vieDecor(id || auSort(presents().filter(estLibre)), nom);
    P.horloge = setTimeout(vie, 1800);
  }

  // On s'en va (vers le campement, par la tente : tente.js) : plus rien ne bouge ici.
  function quitter() { if (!P) return; clearTimeout(P.horloge); P.obs?.disconnect(); arreterMarches(); P = null; }

  return { ouvrir, evenement, recharger, quitter,
    voit: (fil) => !!ici() && P.d.salons.includes(fil) && !document.hidden,      // ce qui s'y dit se voit déjà : pas d'annonce en plus
    suivre() { if (ici() && P.assis) vivant(); } };
}
