// Les réponses visuelles : graphiques, schémas, frises et quiz qu'un agent écrit en texte simple, dans un bloc ```graphique, ```schema,
// ```frise ou ```quiz de son message. Ici, on lit ce texte et on dessine : aucun HTML ni code d'un agent ne passe, et un bloc mal écrit
// reste lisible tel quel. Le format est décrit dans docs/VISUELS.md. Rien n'est chargé d'ailleurs.
import { t } from "./i18n.js";

const COULEURS = ["#e76624", "#338ced", "#d28e05", "#e24d8b", "#0aac23", "#9887ef"];      // ordre fixe, vérifié pour les daltoniens sur nos fonds
const MAX = { lignes: 60, series: 6, noeuds: 30, liens: 50, dates: 40, questions: 20, texte: 20000 };
const sansAccent = (x) => String(x).normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();
const GENRES = { graphique: "graphique", graphe: "graphique", chart: "graphique", graph: "graphique", schema: "schema", diagramme: "schema", diagram: "schema",
  flowchart: "schema", mermaid: "mermaid", frise: "frise", chronologie: "frise", timeline: "frise", quiz: "quiz", quizz: "quiz" };
const GENRE_TYPE = { barres: "barres", barre: "barres", bar: "barres", bars: "barres", colonnes: "barres", histogramme: "barres", empilees: "empilees", "barres empilees": "empilees", stacked: "empilees",
  courbe: "courbe", courbes: "courbe", ligne: "courbe", lignes: "courbe", line: "courbe", lines: "courbe", secteurs: "secteurs", camembert: "secteurs", pie: "secteurs", donut: "secteurs", anneau: "secteurs" };

// --- lire -----------------------------------------------------------------------------------

// Le message en morceaux : du texte, ou un bloc entre ``` (ferme : faux tant que l'agent l'écrit encore).
export function morceaux(texte) {
  const r = [], lignes = String(texte ?? "").split("\n");
  let t = [], bloc = null;
  const poser = () => { if (t.length) r.push({ texte: t.join("\n") }); t = []; };
  for (const l of lignes) {
    if (bloc) {
      const f = l.match(/^\s*(`{3,}|~{3,})\s*$/);
      if (f && f[1][0] === bloc.marque[0] && f[1].length >= bloc.marque.length) { r.push({ langue: bloc.langue, corps: bloc.corps.join("\n"), ferme: true }); bloc = null; }
      else bloc.corps.push(l.startsWith(bloc.retrait) ? l.slice(bloc.retrait.length) : l);
      continue;
    }
    const o = l.match(/^(\s*)(`{3,}|~{3,})\s*([^`\s]*)[^`]*$/);
    if (o) { poser(); bloc = { retrait: o[1], marque: o[2], langue: o[3], corps: [] }; } else t.push(l);
  }
  if (bloc) r.push({ langue: bloc.langue, corps: bloc.corps.join("\n"), ferme: false }); else poser();
  return r;
}

export const genre = (langue) => { const k = sansAccent(langue || ""); return Object.hasOwn(GENRES, k) ? GENRES[k] : ""; };

// « 1 234,5 € », « 1,234.5 », « -12 % » : le nombre, ou null. Seule, une virgule est décimale en français, un séparateur de milliers en anglais
// si trois chiffres la suivent.
export function nombre(x, langue = "fr") {
  const b = String(x ?? "").replace(/\*\*/g, "").replace(/[−–]/g, "-").trim(), m = b.match(/^[^\d.,-]{0,4}(-?)[^\d.,-]{0,4}(\d[\d\s.,'’]*)\s*[^\d]{0,12}$/);
  if (!m) return null;
  let n = m[2].replace(/[\s'’]/g, "").replace(/[.,]$/, "");
  const v = n.lastIndexOf(","), p = n.lastIndexOf(".");
  if (v >= 0 && p >= 0) n = v > p ? n.replace(/\./g, "").replace(",", ".") : n.replace(/,/g, "");
  else if (v >= 0) n = n.indexOf(",") !== v || (langue === "en" && /^\d{1,3},\d{3}$/.test(n)) ? n.replace(/,/g, "") : n.replace(",", ".");
  else if (n.indexOf(".") !== p || (langue !== "en" && /^[1-9]\d{0,2}\.\d{3}$/.test(n))) n = n.replace(/\./g, "");
  const r = Number(n);
  return Number.isFinite(r) ? (m[1] ? -r : r) : null;
}

const cellules = (l) => l.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.replace(/\*\*/g, "").trim());
const tirets = (l) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(l);

// Les lignes « clé: valeur » du début (titre, type, unité, sens), et le reste.
function entete(corps, cles) {
  const d = {}, reste = [];
  for (const l of corps.split("\n")) {
    const m = !reste.some((x) => x.trim()) && l.match(/^\s*([\p{L} ]{2,12}?)\s*:\s*(.*)$/u), k = m && sansAccent(m[1]);
    if (m && cles[k]) d[cles[k]] = m[2].replace(/^["«]\s*|\s*["»]$/g, "").trim(); else reste.push(l);
  }
  return [d, reste];
}
const CLES = { titre: "titre", title: "titre", type: "type", unite: "unite", unit: "unite", sens: "sens", direction: "sens" };

export function lireGraphique(corps, langue) {
  const [d, reste] = entete(corps, CLES), l = reste.filter((x) => x.trim() && !tirets(x));
  let tete, lignes;
  if (l.length && l.every((x) => x.includes("|"))) { [tete, ...lignes] = l.map(cellules); }
  else if (l.length && l.every((x) => /^\s*(?:[-*•]\s+)?.+?\s*[:=]\s*\S+/.test(x))) {      // « Lundi : 20 » sans tableau
    lignes = l.map((x) => { const m = x.match(/^\s*(?:[-*•]\s+)?(.+?)\s*[:=]\s*(.+)$/); return [m[1], m[2]]; }); tete = ["", d.titre || ""];
  } else return null;
  const n = Math.min(tete.length - 1, MAX.series);
  if (n < 1 || !lignes.length || lignes.length > MAX.lignes) return null;
  const series = Array.from({ length: n }, (_, k) => ({ nom: tete[k + 1], valeurs: lignes.map((r) => nombre(r[k + 1], langue)) })).filter((s) => s.valeurs.some((v) => v !== null));
  if (!series.length) return null;
  let type = GENRE_TYPE[sansAccent(d.type || "")] || "barres";
  if (type === "secteurs" && (series.length > 1 || series[0].valeurs.some((v) => v < 0) || !series[0].valeurs.some((v) => v > 0))) type = "barres";
  if (type === "courbe" && lignes.length < 2) type = "barres";
  if (type === "empilees" && (series.length < 2 || series.some((s) => s.valeurs.some((v) => v < 0)))) type = "barres";
  return { type, titre: d.titre || "", unite: (d.unite || "").slice(0, 12), axe: tete[0], etiquettes: lignes.map((r) => r[0]), series };
}

const FLECHE = /\s*(?:<?(?:-{1,3}|={2,3}|-\.-?)>|→|⟶|➔|➜)\s*/;
export function lireSchema(corps) {
  const [d, reste] = entete(corps, CLES), noeuds = new Map(), liens = [], noms = {};
  const propre = (x) => x.replace(/<br\s*\/?>/gi, " ").replace(/\*\*/g, "").replace(/^["'«\s]+|["'»\s;]+$/g, "").trim();
  // Un élément : « Texte », ou à la façon de Mermaid « A[Texte] », « B{Question ?} », « C((Fin)) ».
  const noeud = (brut) => {
    const m = brut.trim().match(/^([\w-]+)\s*(\[+|\(+|\{+|>)\s*[/\\]?(.+?)[/\\]?\s*(\]+|\)+|\}+)?\)?;?$/);
    let cle, texte, question = false;
    if (m && (m[4] || m[2] === ">")) { cle = m[1]; texte = propre(m[3].replace(/^[[({]+|[\])}]+$/g, "")); question = m[2][0] === "{"; noms[cle] = texte; }
    else { cle = propre(brut); texte = noms[cle] || cle; }
    if (!cle || !texte) return null;
    const vu = noeuds.get(cle);
    if (vu) { if (m) { vu.texte = texte; vu.question ||= question; } } else noeuds.set(cle, { texte: texte.slice(0, 90), question: question || /\?$/.test(texte) });
    return cle;
  };
  const departs = new Set(reste.map((l) => propre(l.trim().replace(/^[-*•]\s+/, "").split(FLECHE)[0])));
  for (let l of reste) {
    l = l.trim().replace(/^[-*•]\s+/, "");
    if (!l || /^(%%|subgraph\b|end$|style\b|classDef\b|class\b|linkStyle\b|click\b)/.test(l)) continue;
    const g = l.match(/^(?:graph|flowchart)\s*(TD|TB|BT|LR|RL)?;?$/i);
    if (g) { if (/LR|RL/i.test(g[1] || "")) d.sens ||= "droite"; continue; }
    // « A -->|oui| B », « A -- oui --> B » : l'étiquette est sur la flèche ; « A -> B : oui » : après.
    const etiq = []; let s = l.replace(/(-{1,3}>|={2,3}>|-\.->|→)\s*\|([^|]*)\|/g, (_, f, e) => { etiq.push(propre(e)); return `${f} `; });
    s = s.replace(/\s--\s+([^->|]+?)\s+-{2,3}>/g, (_, e) => { etiq.push(propre(e)); return " --> "; });
    const bouts = s.split(FLECHE);
    if (bouts.length < 2) { if (/^[\w-]+\s*[[({]/.test(l)) noeud(l); else return null; continue; }
    const dernier = !etiq.length && bouts.at(-1).match(/^(.+?)\s+:\s+(.+)$/) || (!etiq.length && !/[[({]/.test(bouts.at(-1)) && bouts.at(-1).match(/^(.+?):\s+(.+)$/));
    if (dernier) {
      // « A -> oui : B », écrit à l'envers par certains modèles : la case est le côté déjà connu comme départ, ou celui qui n'est pas un oui ou un non.
      const envers = /^(oui|non|yes|no|sinon|else|ok|ko|vrai|faux)$/i.test(propre(dernier[1])) || (!departs.has(propre(dernier[1])) && departs.has(propre(dernier[2])));
      bouts[bouts.length - 1] = dernier[envers ? 2 : 1]; etiq[bouts.length - 2] = propre(dernier[envers ? 1 : 2]);
    }
    const c = bouts.map(noeud);
    if (c.includes(null)) return null;
    for (let i = 1; i < c.length; i++) if (c[i] !== c[i - 1]) liens.push({ de: c[i - 1], a: c[i], texte: (etiq[i - 1] || "").slice(0, 40) });
  }
  if (!liens.length || noeuds.size > MAX.noeuds || liens.length > MAX.liens) return null;
  return { titre: d.titre || "", droite: /^(droite|horizontal|lr|right)/.test(sansAccent(d.sens || "")), noeuds, liens };
}

export function lireFrise(corps) {
  const [d, reste] = entete(corps, { titre: "titre", title: "titre" }), dates = [];
  for (const l of reste) {
    if (!l.trim() || tirets(l) || /^\s*timeline\s*$/i.test(l)) continue;
    const m = l.includes("|") ? cellules(l) : l.match(/^\s*(?:[-*•]\s+)?(.+?)\s*(?:\s:\s|:\s|\s[—–]\s|\s->\s)\s*(.+)$/)?.slice(1);
    if (!m || !m[0] || !m[1]) return null;
    dates.push({ quand: m[0].replace(/\*\*/g, ""), quoi: m.slice(1).join(" — ").replace(/\*\*/g, "") });
  }
  return dates.length >= 2 && dates.length <= MAX.dates ? { titre: d.titre || "", dates } : null;
}

export function lireQuiz(corps) {
  const [d, reste] = entete(corps, { titre: "titre", title: "titre" }), questions = [];
  let q = null;
  for (const l of reste) {
    const x = l.trim(); if (!x) continue;
    const m = x.match(/^(\?|\+|-|>|•|\*)\s*(.+)$/), num = !m && x.match(/^(?:Q?\d+\s*[.):]|#+)\s*(.+)$/i);
    if (num || m?.[1] === "?") questions.push(q = { texte: (num ? num[1] : m[2]).replace(/^\d+\s*[.)]\s*/, ""), choix: [], pourquoi: "" });
    else if (!q || !m) return null;
    else if (m[1] === ">") q.pourquoi += (q.pourquoi ? " " : "") + m[2];
    else q.choix.push({ texte: m[2], juste: m[1] === "+" });
  }
  const bon = questions.length && questions.length <= MAX.questions && questions.every((x) => x.choix.length >= 2 && x.choix.length <= 6 && x.choix.some((c) => !c.juste));
  // Bonne réponse oubliée quelque part : le quiz ne se joue pas encore, le serveur la retrouve (visuels.py).
  return bon ? { titre: d.titre || "", questions, incomplet: !questions.every((x) => x.choix.some((c) => c.juste)) } : null;
}

export function lire(langue, corps, l = "fr") {
  let g = genre(langue);
  if (!g || corps.length > MAX.texte) return null;
  if (g === "mermaid" || (g !== "quiz" && /^\s*(graph|flowchart|timeline|pie)\b/i.test(corps))) {
    const m = corps.match(/^\s*(\w+)[^\n]*/), sorte = m?.[1].toLowerCase();
    if (sorte === "pie") { corps = "type: secteurs\n" + corps.replace(/^\s*pie\b(\s+showData)?\s*/i, "").replace(/^\s*title\s+(.*)$/im, "titre: $1").replace(/^(\s*)"([^"]+)"/gm, "$1$2"); g = "graphique"; }
    else if (sorte === "timeline") { corps = corps.replace(/^\s*timeline\s*\n/i, "").replace(/^\s*title\s+(.*)$/im, "titre: $1"); g = "frise"; }
    else if (sorte === "graph" || sorte === "flowchart") g = "schema";
    else return null;
  }
  const v = { graphique: lireGraphique, schema: lireSchema, frise: lireFrise, quiz: lireQuiz }[g](corps, l);
  return v && { genre: g, ...v };
}

// --- placer un schéma ---------------------------------------------------------------------------

function lignesDe(texte, max) {
  const r = [""];
  for (const mot of texte.replace(/\s+([?!:;»%€])/g, "\u00a0$1").split(/[ \t]+/)) {      // jamais un « ? » seul sur sa ligne
    if (r.at(-1) && (r.at(-1) + " " + mot).length > max) r.push(mot); else r[r.length - 1] += (r.at(-1) ? " " : "") + mot;
  }
  return r;
}

// Chaque élément à un étage (le plus long chemin depuis le départ), rangé sous ceux dont il vient ; un retour en arrière passe sur le côté.
export function placer(v, droite, mots = 20) {
  const N = new Map([...v.noeuds].map(([id, n]) => { const l = lignesDe(n.texte, mots); return [id, { id, ...n, lignes: l, l: Math.max(64, Math.max(...l.map((x) => x.length)) * 7.7 + (n.question ? 50 : 30)), h: l.length * 18 + 20, sortants: [], etage: 0 }]; }));
  const liens = v.liens.map((x) => ({ ...x, retour: false }));
  for (const x of liens) N.get(x.de).sortants.push(x);
  const vu = new Map(), ordre = [];
  const visiter = (id) => { vu.set(id, 1); for (const x of N.get(id).sortants) { if (vu.get(x.a) === 1) x.retour = true; else if (!vu.has(x.a)) visiter(x.a); } vu.set(id, 2); ordre.unshift(id); };
  const entrants = new Set(liens.map((x) => x.a));
  for (const id of [...N.keys()].filter((i) => !entrants.has(i))) visiter(id);
  for (const id of N.keys()) if (!vu.has(id)) visiter(id);
  for (const id of ordre) for (const x of N.get(id).sortants) if (!x.retour) N.get(x.a).etage = Math.max(N.get(x.a).etage, N.get(id).etage + 1);
  // Une flèche qui saute un étage y réserve un passage : elle contourne les cases au lieu de les traverser.
  const etages = []; for (const id of ordre.slice()) { const n = N.get(id); (etages[n.etage] ||= []).push(n); }
  for (const x of liens) {
    x.via = []; if (x.retour) continue;
    for (let e = N.get(x.de).etage + 1; e < N.get(x.a).etage; e++) { const p = { passage: true, l: 14, h: 14, etage: e, parents: [], lien: x }; etages[e].push(p); x.via.push(p); }
    const suite = [N.get(x.de), ...x.via, N.get(x.a)];
    for (let i = 1; i < suite.length; i++) { (suite[i].parents ||= []).push(suite[i - 1]); (suite[i - 1].enfants ||= []).push(suite[i]); }
  }
  const milieu = (l, repli) => (l?.length ? l.reduce((s, x) => s + x.rang, 0) / l.length : repli);
  const numeroter = (e) => e.forEach((n, i) => (n.rang = i - (e.length - 1) / 2));
  etages.forEach(numeroter);
  for (let tour = 0; tour < 6; tour++) for (const e of tour % 2 ? [...etages].reverse() : etages) { const c = tour % 2 ? "enfants" : "parents"; e.sort((a, b) => milieu(a[c], a.rang) - milieu(b[c], b.rang)); numeroter(e); }
  // Une flèche de retour sort par le côté : ses deux bouts passent en dernier dans leur étage, pour qu'elle ne traverse personne.
  const cotes = new Set(liens.filter((x) => x.retour).flatMap((x) => [N.get(x.de), N.get(x.a)]));
  for (const e of etages) { e.sort((a, b) => cotes.has(a) - cotes.has(b)); numeroter(e); }
  // Les places : « travers » le long d'un étage, « long » d'un étage au suivant.
  const T = droite ? "h" : "l", L = droite ? "l" : "h", ecart = droite ? 22 : 26, etiq = liens.some((x) => x.texte), pas = droite ? (etiq ? 96 : 52) : etiq ? 54 : 40;
  let long = 0;
  for (const e of etages) {
    const epais = Math.max(...e.map((n) => n[L])); let x = 0;
    for (const n of e) { n.t = x + n[T] / 2; x += n[T] + ecart; n.g = long + epais / 2; }
    e.large = x - ecart; long += epais + pas;
  }
  const large = Math.max(...etages.map((e) => e.large));
  for (const e of etages) for (const n of e) n.t += (large - e.large) / 2;
  // On rapproche chacun de ses voisins, sans jamais se chevaucher.
  for (let tour = 0; tour < 12; tour++) for (const e of etages) {
    for (const n of e) { const vs = [...(n.parents || []), ...(n.enfants || [])]; if (vs.length) n.t += (vs.reduce((s, x) => s + x.t, 0) / vs.length - n.t) * 0.6; }
    for (let i = 1; i < e.length; i++) { const min = (e[i - 1][T] + e[i][T]) / 2 + ecart, d = e[i].t - e[i - 1].t; if (d < min) { const k = (min - d) / 2; for (let j = 0; j < i; j++) e[j].t -= k; for (let j = i; j < e.length; j++) e[j].t += k; } }
  }
  const tous = etages.flat(), t0 = Math.min(...tous.map((n) => n.t - n[T] / 2)), t1 = Math.max(...tous.map((n) => n.t + n[T] / 2));
  const retours = liens.filter((x) => x.retour), M = 10;
  for (const n of tous) { n.t += M - t0; n.g += M; n.x = droite ? n.g : n.t; n.y = droite ? n.t : n.g; }
  const bord = t1 - t0 + M;
  retours.forEach((x, i) => (x.cote = bord + 18 + i * 14));
  const marge = retours.length ? 26 + retours.length * 14 + (droite ? 14 : Math.max(0, ...retours.map((x) => x.texte.length * 7)) ) : M, l2 = bord + marge, g2 = long - pas + 2 * M;
  return { noeuds: [...N.values()], liens, N, droite, largeur: droite ? g2 : l2, hauteur: droite ? l2 : g2 };
}

// --- dessiner -------------------------------------------------------------------------------------

export function visuels({ esc, ico, langue = () => "fr", etroit = () => innerWidth < 800 }) {
  const cache = new Map(), quiz = new Map();
  const fmt = (n, u = "") => { const s = new Intl.NumberFormat(langue() === "en" ? "en" : "fr-FR", { maximumFractionDigits: Math.abs(n) < 10 ? 2 : 1 }).format(n); return u ? (langue() === "en" && /^[$£€]$/.test(u) ? (n < 0 ? "-" + u + s.slice(1) : u + s) : langue() === "en" && u === "%" ? s + u : `${s}\u00a0${u}`) : s; };
  const court = (n) => (Math.abs(n) >= 10000 ? new Intl.NumberFormat(langue() === "en" ? "en" : "fr-FR", { notation: "compact", maximumFractionDigits: 1 }).format(n) : fmt(n));
  const cadre = (v, dedans, classe, bas = "") => `<figure class="visuel ${classe}">${v.titre ? `<figcaption>${esc(v.titre)}</figcaption>` : ""}${dedans}${bas}</figure>`;
  const f1 = (n) => Math.round(n * 10) / 10;
  const couper = (x, n) => (x.length > n ? x.slice(0, Math.max(1, n - 1)).trimEnd() + "…" : x);

  function echelle(min, max) {
    if (min === max) { if (max > 0) min = 0; else if (min < 0) max = 0; else max = 1; }
    const brut = (max - min) / 4, p = 10 ** Math.floor(Math.log10(brut)), pas = [1, 2, 2.5, 5, 10].map((k) => k * p).find((k) => k >= brut * 0.999);
    const bas = Math.floor(min / pas + 1e-9) * pas, haut = Math.ceil(max / pas - 1e-9) * pas, r = [];
    for (let v = bas; v <= haut + pas / 2; v += pas) r.push(Math.abs(v) < pas / 1e6 ? 0 : Number(v.toPrecision(12)));
    return r;
  }
  const legende = (noms) => (noms.length > 1 ? `<ul class="vis-legende">${noms.map((n, i) => `<li><i style="background:${COULEURS[i]}"></i>${esc(n)}</li>`).join("")}</ul>` : "");
  const donnees = (v) => `<details class="vis-donnees"><summary>${esc(t("visuel.donnees", "Voir les données"))}</summary><div class="tableau-md" tabindex="0" role="region" aria-label="${esc(t("app.x.tableau", "Tableau"))}"><table><thead><tr><th>${esc(v.axe)}</th>${v.series.map((s) => `<th>${esc(s.nom)}</th>`).join("")}</tr></thead><tbody>${
    v.etiquettes.map((e, i) => `<tr><td>${esc(e)}</td>${v.series.map((s) => `<td>${s.valeurs[i] === null ? "–" : esc(fmt(s.valeurs[i], v.unite))}</td>`).join("")}</tr>`).join("")}</tbody></table></div></details>`;
  const svg = (l, h, titre, dedans, plus = "") => `<svg class="vis-svg" viewBox="0 0 ${f1(l)} ${f1(h)}" role="img" aria-label="${esc(titre)}" ${plus}>${dedans}</svg>`;
  const infos = (v, i) => esc(JSON.stringify([v.etiquettes[i], ...v.series.map((s, k) => [v.series.length > 1 ? COULEURS[k] : "", v.series.length > 1 ? s.nom : "", s.valeurs[i] === null ? "–" : fmt(s.valeurs[i], v.unite)])]));
  // Une barre : arrondie du côté de la valeur, droite sur la ligne de zéro.
  const barre = (x, y, l, h, cote, c) => {
    const r = Math.min(4, (cote === "h" || cote === "b" ? h : l), (cote === "h" || cote === "b" ? l : h) / 2);
    const d = cote === "h" ? `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + l - r}Q${x + l},${y} ${x + l},${y + r}V${y + h}Z`
      : cote === "b" ? `M${x},${y}V${y + h - r}Q${x},${y + h} ${x + r},${y + h}H${x + l - r}Q${x + l},${y + h} ${x + l},${y + h - r}V${y}Z`
      : cote === "d" ? `M${x},${y}H${x + l - r}Q${x + l},${y} ${x + l},${y + r}V${y + h - r}Q${x + l},${y + h} ${x + l - r},${y + h}H${x}Z`
      : cote === "g" ? `M${x + l},${y}H${x + r}Q${x},${y} ${x},${y + r}V${y + h - r}Q${x},${y + h} ${x + r},${y + h}H${x + l}Z` : `M${x},${y}H${x + l}V${y + h}H${x}Z`;
    return `<path d="${d.replace(/-?\d+\.\d+/g, (n) => f1(+n))}" fill="${c}"/>`;
  };
  const resumeGraphique = (v) => `${v.titre ? v.titre + ". " : ""}${v.etiquettes.slice(0, 12).map((e, i) => `${e} : ${v.series.map((s) => (s.valeurs[i] === null ? "–" : (v.series.length > 1 ? s.nom + " " : "") + fmt(s.valeurs[i], v.unite))).join(", ")}`).join(" ; ")}`;

  function bornes(v) {
    const tot = v.type === "empilees" ? v.etiquettes.map((_, i) => v.series.reduce((s, x) => s + (x.valeurs[i] || 0), 0)) : v.series.flatMap((s) => s.valeurs.filter((x) => x !== null));
    const min = Math.min(...tot), max = Math.max(...tot);
    // Une courbe peut ne pas partir de zéro quand ses valeurs en sont loin ; des barres, jamais.
    return echelle(v.type === "courbe" && min > 0 && min > max * 0.5 ? min : Math.min(0, min), Math.max(v.type === "courbe" && max < 0 ? max : 0, max));
  }

  function colonnes(v, L) {
    const H = 236, y = bornes(v), G = Math.max(...y.map((n) => court(n).length)) * 7 + 12, haut = 20, bas = 26, n = v.etiquettes.length, S = v.series.length, emp = v.type === "empilees";
    const Y = (q) => haut + (H - haut - bas) * (1 - (q - y[0]) / (y.at(-1) - y[0])), band = (L - G - 6) / n, l = emp ? Math.min(24, band * 0.6) : Math.min(24, (band * 0.76 - 2 * (S - 1)) / S);
    let r = y.map((q) => `<line x1="${G}" x2="${L}" y1="${f1(Y(q))}" y2="${f1(Y(q))}" class="${q === 0 ? "vis-axe" : "vis-grille"}"/><text x="${G - 8}" y="${f1(Y(q) + 4)}" text-anchor="end">${esc(court(q))}</text>`).join("");
    v.etiquettes.forEach((e, i) => {
      const cx = G + band * (i + 0.5); let g = `<rect x="${f1(cx - band / 2)}" y="${haut - 14}" width="${f1(band)}" height="${H - haut + 14}" class="vis-zone"/>`;
      if (emp) {
        let s = 0; const der = v.series.map((x, k) => (x.valeurs[i] > 0 ? k : -1)).reduce((a, b) => Math.max(a, b), -1);
        v.series.forEach((x, k) => { const q = x.valeurs[i] || 0; if (!q) return; const y1 = Y(s + q), h = Y(s) - y1; g += barre(cx - l / 2, y1, l, Math.max(1, h - (s ? 2 : 0)), k === der ? "h" : "", COULEURS[k]); s += q; });
        if (n <= 8 && s) g += `<text x="${f1(cx)}" y="${f1(Y(s) - 6)}" text-anchor="middle" class="vis-val">${esc(court(s))}</text>`;
      } else v.series.forEach((x, k) => {
        const q = x.valeurs[i]; if (q === null) return;
        const xb = cx - (S * l + (S - 1) * 2) / 2 + k * (l + 2), y0 = Y(Math.max(0, y[0])), yq = Y(q);
        g += barre(xb, Math.min(y0, yq), l, Math.max(1, Math.abs(yq - y0)), q < 0 ? "b" : "h", COULEURS[k]);
        if (S === 1 && court(q).length * 7 < band) g += `<text x="${f1(cx)}" y="${f1(q < 0 ? yq + 14 : yq - 6)}" text-anchor="middle" class="vis-val">${esc(court(q))}</text>`;
      });
      r += `<g class="vis-pt" data-vis="${infos(v, i)}">${g}<text x="${f1(cx)}" y="${H - 8}" text-anchor="middle">${esc(e)}</text></g>`;
    });
    return svg(L, H, resumeGraphique(v), r, `style="width:${L}px"`);
  }

  function rangees(v, L) {
    const S = v.series.length, emp = v.type === "empilees", ep = emp || S === 1 ? 16 : Math.max(8, 14 - S), rang = emp ? ep + 14 : S * (ep + 2) + 12, H = rang * v.etiquettes.length + 4;
    const maxC = Math.floor(L * 0.36 / 7), G = Math.min(maxC, Math.max(...v.etiquettes.map((e) => e.length))) * 7 + 10, y = bornes(v), D = Math.max(...(emp ? v.etiquettes.map((_, i) => fmt(v.series.reduce((s, x) => s + (x.valeurs[i] || 0), 0), v.unite)) : v.series.flatMap((s) => s.valeurs.map((q) => (q === null ? "" : fmt(q, v.unite))))).map((x) => x.length)) * 7 + 10;
    const min = Math.min(0, ...v.series.flatMap((s) => s.valeurs)), max = emp ? Math.max(...v.etiquettes.map((_, i) => v.series.reduce((s, x) => s + (x.valeurs[i] || 0), 0))) : Math.max(0, ...v.series.flatMap((s) => s.valeurs));
    const g0 = G + (min < 0 ? D : 0), X = (q) => g0 + (L - g0 - D) * ((q - min) / ((max - min) || 1));
    let r = `<line x1="${f1(X(0))}" x2="${f1(X(0))}" y1="0" y2="${H - 4}" class="vis-axe"/>`;
    v.etiquettes.forEach((e, i) => {
      const y0 = i * rang + 4; let g = `<rect x="0" y="${f1(y0 - 4)}" width="${L}" height="${rang}" class="vis-zone"/>`;
      if (emp) {
        let s = 0; const der = v.series.map((x, k) => (x.valeurs[i] > 0 ? k : -1)).reduce((a, b) => Math.max(a, b), -1);
        v.series.forEach((x, k) => { const q = x.valeurs[i] || 0; if (!q) return; const a = X(s), b = X(s + q); g += barre(a + (s ? 2 : 0), y0, Math.max(1, b - a - (s ? 2 : 0)), ep, k === der ? "d" : "", COULEURS[k]); s += q; });
        g += `<text x="${f1(X(s) + 6)}" y="${f1(y0 + ep / 2 + 4)}" class="vis-val">${esc(fmt(s, v.unite))}</text>`;
      } else v.series.forEach((x, k) => {
        const q = x.valeurs[i]; if (q === null) return; const yb = y0 + k * (ep + 2);
        g += barre(Math.min(X(0), X(q)), yb, Math.max(1, Math.abs(X(q) - X(0))), ep, q < 0 ? "g" : "d", COULEURS[k]);
        g += `<text x="${f1(q < 0 ? X(q) - 6 : X(q) + 6)}" y="${f1(yb + ep / 2 + 4)}" ${q < 0 ? 'text-anchor="end"' : ""} class="vis-val">${esc(fmt(q, v.unite))}</text>`;
      });
      r += `<g class="vis-pt" data-vis="${infos(v, i)}">${g}<text x="${G - 8}" y="${f1(y0 + (emp ? ep : S * (ep + 2) - 2) / 2 + 4)}" text-anchor="end">${esc(couper(e, maxC))}</text></g>`;
    });
    return svg(L, H, resumeGraphique(v), r, `style="width:${L}px"`);
  }

  function courbe(v, L) {
    const H = 236, y = bornes(v), G = Math.max(...y.map((n) => court(n).length)) * 7 + 12, haut = 20, bas = 26, D = 26, n = v.etiquettes.length;
    const Y = (q) => haut + (H - haut - bas) * (1 - (q - y[0]) / (y.at(-1) - y[0])), X = (i) => G + 8 + (L - G - 8 - D) * (i / (n - 1)), pas = (L - G - 8 - D) / (n - 1);
    let r = y.map((q) => `<line x1="${G}" x2="${L}" y1="${f1(Y(q))}" y2="${f1(Y(q))}" class="${q === 0 ? "vis-axe" : "vis-grille"}"/><text x="${G - 8}" y="${f1(Y(q) + 4)}" text-anchor="end">${esc(court(q))}</text>`).join("");
    const saut = Math.max(1, Math.ceil((Math.max(...v.etiquettes.map((e) => couper(e, 12).length)) * 7 + 12) / pas));
    v.etiquettes.forEach((e, i) => { if (i % saut === 0) r += `<text x="${f1(X(i))}" y="${H - 8}" text-anchor="${i === 0 && n > 2 ? "start" : "middle"}">${esc(couper(e, 12))}</text>`; });
    v.series.forEach((s, k) => {
      let d = "", leve = true;
      s.valeurs.forEach((q, i) => { if (q === null) { leve = true; return; } d += `${leve ? "M" : "L"}${f1(X(i))},${f1(Y(q))}`; leve = false; });
      if (v.series.length === 1 && y[0] === 0 && !s.valeurs.includes(null)) r += `<path d="${d}L${f1(X(n - 1))},${f1(Y(0))}L${f1(X(0))},${f1(Y(0))}Z" fill="${COULEURS[0]}" opacity=".1"/>`;
      r += `<path d="${d}" fill="none" stroke="${COULEURS[k]}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
      const der = s.valeurs.findLastIndex((q) => q !== null);
      r += `<circle cx="${f1(X(der))}" cy="${f1(Y(s.valeurs[der]))}" r="4" fill="${COULEURS[k]}" class="vis-anneau"/>`;
      if (v.series.length === 1) { const g = Math.max(...s.valeurs), i = s.valeurs.indexOf(g); r += `<text x="${f1(Math.min(L - court(g).length * 3.6 - 4, X(i)))}" y="${f1(Y(g) - 9)}" text-anchor="middle" class="vis-val">${esc(court(g))}</text>`; }
    });
    v.etiquettes.forEach((_, i) => {
      r += `<g class="vis-pt" data-vis="${infos(v, i)}"><rect x="${f1(X(i) - pas / 2)}" y="0" width="${f1(pas)}" height="${H}" class="vis-zone rien"/><line x1="${f1(X(i))}" x2="${f1(X(i))}" y1="${haut}" y2="${H - bas}" class="vis-croix"/>${
        v.series.map((s, k) => (s.valeurs[i] === null ? "" : `<circle cx="${f1(X(i))}" cy="${f1(Y(s.valeurs[i]))}" r="4" fill="${COULEURS[k]}" class="vis-anneau vis-survol"/>`)).join("")}</g>`;
    });
    return svg(L, H, resumeGraphique(v), r, `style="width:${L}px"`);
  }

  function secteurs(v) {
    let parts = v.etiquettes.map((e, i) => [e, v.series[0].valeurs[i] || 0]).filter((p) => p[1] > 0).sort((a, b) => b[1] - a[1]);
    if (parts.length > 6) parts = [...parts.slice(0, 5), [t("visuel.autres", "Autres"), parts.slice(5).reduce((s, p) => s + p[1], 0)]];
    const tot = parts.reduce((s, p) => s + p[1], 0), R = 78, r = 48, C = 84, pc = (q) => fmt(Math.round((q / tot) * 1000) / 10, "%");
    let a = -Math.PI / 2, d = "";
    parts.forEach(([e, q], k) => {
      const b = a + Math.min(0.99999, q / tot) * 2 * Math.PI, g = b - a > Math.PI ? 1 : 0, P = (rr, x) => `${f1(C + rr * Math.cos(x))},${f1(C + rr * Math.sin(x))}`;
      d += `<path class="vis-pt vis-part" data-vis="${esc(JSON.stringify([e, ["", "", `${fmt(q, v.unite)} · ${pc(q)}`]]))}" d="M${P(R, a)}A${R},${R} 0 ${g} 1 ${P(R, b)}L${P(r, b)}A${r},${r} 0 ${g} 0 ${P(r, a)}Z" fill="${COULEURS[k]}"/>`; a = b;
    });
    return `<div class="vis-secteurs">${svg(168, 168, resumeGraphique(v), d + `<text x="84" y="82" text-anchor="middle" class="vis-total">${esc(court(tot))}</text><text x="84" y="100" text-anchor="middle">${esc(v.unite || t("visuel.total", "au total"))}</text>`)}<ul class="vis-parts">${
      parts.map(([e, q], k) => `<li><i style="background:${COULEURS[k]}"></i><span>${esc(e)}</span><b>${esc(pc(q))}</b></li>`).join("")}</ul></div>`;
  }

  function graphique(v) {
    const L = etroit() ? 270 : 560, n = v.etiquettes.length, long = Math.max(...v.etiquettes.map((e) => e.length));
    const debout = n <= 12 && long * 7 + 6 < (L - 50) / n && (v.type === "empilees" || (L - 50) / n >= v.series.length * 10);
    const dessin = v.type === "secteurs" ? secteurs(v) : v.type === "courbe" ? courbe(v, L) : debout ? colonnes(v, L) : rangees(v, L);
    const unite = v.unite && (v.type === "courbe" || (debout && v.type !== "secteurs")) ? `<p class="vis-unite">${esc(t("visuel.en", "en {unite}", { unite: v.unite }))}</p>` : "";
    return cadre(v, unite + (v.type === "secteurs" ? "" : legende(v.series.map((s) => s.nom))) + dessin, "vis-graphique", donnees(v));
  }

  function schema(v) {
    let p = placer(v, v.droite && !etroit(), etroit() ? 13 : 20); if (p.droite && p.largeur > 640) p = placer(v, false);      // trop long couché : debout
    const dr = p.droite, entrants = new Set(v.liens.map((x) => x.a)); let r = "";
    const etiquettes = [];
    for (const x of p.liens) {
      const a = p.N.get(x.de), b = p.N.get(x.a); let d, m;
      if (x.retour) {
        const c = x.cote;
        if (dr) { d = `M${f1(a.x)},${f1(a.y + a.h / 2)}V${c - 8}Q${f1(a.x)},${c} ${f1(a.x - 8)},${c}H${f1(b.x + 8)}Q${f1(b.x)},${c} ${f1(b.x)},${c - 8}V${f1(b.y + b.h / 2 + 3)}`; m = [(a.x + b.x) / 2, c]; }
        else { d = `M${f1(a.x + a.l / 2)},${f1(a.y)}H${c - 8}Q${c},${f1(a.y)} ${c},${f1(a.y - 8)}V${f1(b.y + 8)}Q${c},${f1(b.y)} ${c - 8},${f1(b.y)}H${f1(b.x + b.l / 2 + 3)}`; m = [c, (a.y + b.y) / 2]; }
      } else {
        // Plusieurs flèches d'un même côté s'écartent un peu, pour ne pas se confondre.
        const part = (n, liste, moi) => { const k = liste.length, e = Math.min(18, (dr ? n.h : n.l) / (k + 1)); return (liste.indexOf(moi) - (k - 1) / 2) * e; };
        const tri = (l, f) => l.filter((y) => !y.retour).sort((q, s) => f(q) - f(s)), ax = dr ? "y" : "x", vers = (y) => (y.via[0] || p.N.get(y.a))[ax], depuis = (y) => (y.via.at(-1) || p.N.get(y.de))[ax];
        const da = part(a, tri(a.sortants, vers), x), db = part(b, tri(p.liens.filter((y) => y.a === x.a), depuis), x);
        const pts = dr ? [[a.x + a.l / 2, a.y + da], ...x.via.map((q) => [q.x, q.y]), [b.x - b.l / 2 - 3, b.y + db]] : [[a.x + da, a.y + a.h / 2], ...x.via.map((q) => [q.x, q.y]), [b.x + db, b.y - b.h / 2 - 3]];
        d = `M${f1(pts[0][0])},${f1(pts[0][1])}`;
        for (let i = 1; i < pts.length; i++) { const [x0, y0] = pts[i - 1], [x1, y1] = pts[i]; d += dr ? `C${f1((x0 + x1) / 2)},${f1(y0)} ${f1((x0 + x1) / 2)},${f1(y1)} ${f1(x1)},${f1(y1)}` : `C${f1(x0)},${f1((y0 + y1) / 2)} ${f1(x1)},${f1((y0 + y1) / 2)} ${f1(x1)},${f1(y1)}`; }
        m = [pts[0][0] + (pts[1][0] - pts[0][0]) * 0.5, pts[0][1] + (pts[1][1] - pts[0][1]) * 0.5];
      }
      r += `<path d="${d}" class="vis-lien"/>`;
      const [xf, yf] = x.retour ? (dr ? [b.x, b.y + b.h / 2 + 3] : [b.x + b.l / 2 + 3, b.y]) : d.match(/([\d.-]+),([\d.-]+)$/).slice(1).map(Number), s = x.retour ? (dr ? [0, 1] : [1, 0]) : dr ? [-1, 0] : [0, -1];
      r += `<path d="M${f1(xf)},${f1(yf)}L${f1(xf + s[0] * 7 + s[1] * 4)},${f1(yf + s[1] * 7 + s[0] * 4)}L${f1(xf + s[0] * 7 - s[1] * 4)},${f1(yf + s[1] * 7 - s[0] * 4)}Z" class="vis-pointe"/>`;
      if (x.texte) etiquettes.push([x.texte, ...m, x.retour && !dr]);
    }
    for (const n of p.noeuds) {
      const x = n.x - n.l / 2, y = n.y - n.h / 2, bout = !entrants.has(n.id) || !n.sortants.length, k = 14;
      r += n.question ? `<path d="M${f1(x + k)},${f1(y)}H${f1(x + n.l - k)}L${f1(x + n.l)},${f1(n.y)}L${f1(x + n.l - k)},${f1(y + n.h)}H${f1(x + k)}L${f1(x)},${f1(n.y)}Z" class="vis-noeud question"/>`
        : `<rect x="${f1(x)}" y="${f1(y)}" width="${f1(n.l)}" height="${n.h}" rx="${bout ? Math.min(19, n.h / 2) : 9}" class="vis-noeud${bout ? " bout" : ""}"/>`;
      r += `<text x="${f1(n.x)}" text-anchor="middle" class="vis-texte">${n.lignes.map((l, i) => `<tspan x="${f1(n.x)}" y="${f1(n.y - (n.lignes.length - 1) * 9 + i * 18 + 4.5)}">${esc(l)}</tspan>`).join("")}</text>`;
    }
    for (const [x, mx, my, cote] of etiquettes) { const l = x.length * 6.8 + 10; r += `<g class="vis-etiq"><rect x="${f1(cote ? mx - 5 : mx - l / 2)}" y="${f1(my - 10)}" width="${f1(l)}" height="20" rx="6"/><text x="${f1(cote ? mx - 5 + l / 2 : mx)}" y="${f1(my + 4)}" text-anchor="middle">${esc(x)}</text></g>`; }
    const titre = `${v.titre ? v.titre + ". " : ""}${v.liens.map((x) => `${v.noeuds.get(x.de).texte} → ${v.noeuds.get(x.a).texte}${x.texte ? ` (${x.texte})` : ""}`).join(" ; ")}`;
    // À sa taille, ou un peu réduit ; au-delà, il se fait glisser dans son cadre plutôt que de devenir illisible.
    return cadre(v, `<div class="vis-glisse" tabindex="0" role="region" aria-label="${esc(v.titre || t("visuel.schema", "Schéma"))}">${svg(p.largeur, p.hauteur, titre, r, `style="width:${Math.round(p.largeur)}px;min-width:${Math.round(p.largeur * 0.8)}px"`)}</div>`, "vis-schema");
  }

  const frise = (v) => cadre(v, `<ol class="vis-frise">${v.dates.map((d) => `<li><b>${esc(d.quand)}</b><span>${esc(d.quoi)}</span></li>`).join("")}</ol>`, "vis-chrono");

  // --- quiz : la réponse se voit au clic, et reste d'une visite à l'autre sur cet appareil ---
  const empreinte = (x) => { let h = 5381; for (let i = 0; i < x.length; i++) h = ((h * 33) ^ x.charCodeAt(i)) >>> 0; return h.toString(36); };
  const cleQuiz = (id) => "quiz:" + id;
  function etatQuiz(id) { try { const e = JSON.parse(localStorage.getItem(cleQuiz(id))); if (Array.isArray(e?.r)) return e; } catch { /* stockage fermé */ } return { r: [], i: 0 }; }
  function garderQuiz(id, e) {
    try {
      localStorage.setItem(cleQuiz(id), JSON.stringify(e));
      const l = [...JSON.parse(localStorage.getItem("quiz-liste") || "[]").filter((x) => x !== id), id];
      while (l.length > 60) localStorage.removeItem(cleQuiz(l.shift()));
      localStorage.setItem("quiz-liste", JSON.stringify(l));
    } catch { /* stockage fermé : le quiz marche, sans se souvenir */ }
    quiz.get(id).etat = e;
  }
  // Un modèle met souvent la bonne réponse à la même place : l'ordre est mélangé, toujours pareil pour un même quiz.
  function melange(choix, graine) { return choix.map((c, i) => [empreinte(graine + i + c.texte), i]).sort((a, b) => (a[0] < b[0] ? -1 : 1)).map((x) => x[1]); }
  const juste = (q, r) => r !== undefined && r !== null && !!q.choix[r]?.juste;
  function dedansQuiz(id) {
    const { v, etat: e } = quiz.get(id), n = v.questions.length, bons = v.questions.filter((q, i) => juste(q, e.r[i])).length;
    if (e.i >= n) {
      const rates = v.questions.map((q, i) => [q, i]).filter(([q, i]) => !juste(q, e.r[i]));
      return `<div class="vis-score" role="status"><b>${bons} / ${n}</b><span>${esc(bons === n ? t("visuel.quiz_parfait", "Sans faute !") : t("visuel.quiz_revoir", "À revoir :"))}</span></div>${
        rates.length ? `<ul class="vis-rates">${rates.map(([q]) => `<li>${esc(q.texte)}<b>${esc(q.choix.filter((c) => c.juste).map((c) => c.texte).join(", "))}</b></li>`).join("")}</ul>` : ""}<div class="vis-boutons">${
        rates.length ? `<button type="button" class="bouton petit" data-quiz="rates">${esc(t("visuel.quiz_rates", "Refaire mes erreurs"))}</button><button type="button" class="bouton petit" data-quiz="parler">${esc(t("visuel.quiz_parler", "Me les faire expliquer"))}</button>` : ""}<button type="button" class="bouton petit" data-quiz="refaire">${esc(t("visuel.quiz_refaire", "Recommencer"))}</button></div>`;
    }
    const q = v.questions[e.i], r = e.r[e.i], fait = r !== undefined && r !== null, reste = v.questions.some((_, i) => i > e.i && (e.r[i] === undefined || e.r[i] === null));
    return `<p class="vis-rang">${esc(t("visuel.quiz_rang", "Question {i} sur {n}", { i: e.i + 1, n }))}</p><p class="vis-question">${esc(q.texte)}</p><div class="vis-choix">${melange(q.choix, id + e.i).map((k) => {
      const c = q.choix[k], etat = !fait ? "" : c.juste ? "juste" : k === r ? "faux" : "pale";
      return `<button type="button" data-quiz="choix" data-k="${k}" class="${etat}"${fait ? " disabled" : ""}><span>${esc(c.texte)}</span>${etat === "juste" ? ico("coche", 16) : etat === "faux" ? ico("croix", 16) : ""}</button>`; }).join("")}</div><div class="vis-suite" role="status">${
      fait ? `<p><b>${esc(juste(q, r) ? t("visuel.quiz_juste", "Juste.") : t("visuel.quiz_faux", "Non."))}</b> ${esc(q.pourquoi)}</p><button type="button" class="bouton petit principal" data-quiz="suite">${esc(reste ? t("visuel.quiz_suivante", "Question suivante") : t("visuel.quiz_score", "Voir mon score"))}</button>` : ""}</div>`;
  }
  function dessinerQuiz(v, corps) {
    const id = empreinte(corps); quiz.set(id, { v, etat: etatQuiz(id) });
    return cadre(v, `<div class="vis-dedans" data-id-quiz="${id}">${dedansQuiz(id)}</div>`, "vis-quiz");
  }
  function clicQuiz(b) {
    const z = b.closest("[data-id-quiz]"), id = z?.dataset.idQuiz, x = quiz.get(id); if (!x) return;
    const e = { r: [...x.etat.r], i: x.etat.i }, faire = b.dataset.quiz, libre = (i) => e.r[i] === undefined || e.r[i] === null;
    if (faire === "parler") {
      const rates = x.v.questions.filter((q, i) => !juste(q, e.r[i])).map((q) => {
        const r = q.choix[e.r[x.v.questions.indexOf(q)]]?.texte; return `- ${q.texte}${r ? ` ${t("visuel.quiz_ma_reponse", "(j'ai répondu : {r})", { r })}` : ""}`; });
      return document.dispatchEvent(new CustomEvent("visuel-ecrire", { detail: `${t("visuel.quiz_demande", "Explique-moi simplement ce que j'ai raté au quiz :")}\n${rates.join("\n")}` }));
    }
    if (faire === "choix") { if (!libre(e.i)) return; e.r[e.i] = Number(b.dataset.k); }
    else if (faire === "suite") { e.i++; while (e.i < x.v.questions.length && !libre(e.i)) e.i++; }
    else if (faire === "refaire") { e.r = []; e.i = 0; }
    else if (faire === "rates") { x.v.questions.forEach((q, i) => { if (!juste(q, e.r[i])) e.r[i] = null; }); e.i = 0; while (e.i < x.v.questions.length && !libre(e.i)) e.i++; }
    garderQuiz(id, e);
    for (const y of document.querySelectorAll(`[data-id-quiz="${id}"]`)) y.innerHTML = dedansQuiz(id);
    (z.querySelector('[data-quiz="suite"]') || z.querySelector("button"))?.focus({ preventScroll: true });
  }

  // --- la bulle des valeurs, au survol ou au doigt ---
  function brancher(doc) {
    let info = null, sur = null;
    const cacher = () => { info?.remove(); info = sur = null; };
    const montrer = (e) => {
      const p = e.target.closest?.("[data-vis]"); if (!p) return cacher();
      if (p !== sur) {
        cacher(); sur = p; info = doc.createElement("div"); info.className = "vis-info"; info.setAttribute("aria-hidden", "true");
        const [nom, ...l] = JSON.parse(p.dataset.vis);
        info.innerHTML = `<b>${esc(nom)}</b>${l.map(([c, s, q]) => `<span>${COULEURS.includes(c) ? `<i style="background:${c}"></i>` : ""}${s ? esc(s) + " " : ""}<strong>${esc(q)}</strong></span>`).join("")}`; doc.body.append(info);
      }
      const r = info.getBoundingClientRect(), L = doc.documentElement.clientWidth;
      info.style.left = Math.max(8, Math.min(L - r.width - 8, e.clientX - r.width / 2)) + "px"; info.style.top = (e.clientY - r.height - 16 < 8 ? e.clientY + 18 : e.clientY - r.height - 16) + "px";
    };
    doc.addEventListener("pointermove", (e) => { if (e.pointerType === "mouse" && (sur || e.target.closest?.("[data-vis]"))) montrer(e); });
    doc.addEventListener("pointerup", (e) => { if (e.pointerType !== "mouse") montrer(e); });
    doc.addEventListener("scroll", cacher, true);
    doc.addEventListener("click", (e) => { const b = e.target.closest?.("[data-quiz]"); if (b) clicQuiz(b); });
  }

  // Le HTML d'un bloc : le dessin, l'attente pendant que l'agent écrit, ou le texte tel quel (du code, ou un bloc qu'on ne sait pas lire).
  function bloc({ langue: l, corps, ferme }) {
    const g = genre(l);
    if (g && !ferme) return `<div class="visuel vis-attente"><span class="tourne"></span>${esc(t("visuel.dessine", "Dessine…"))}</div>`;
    if (g) {
      const cle = `${langue()}|${etroit()}|${l}|${corps}`;
      if (cache.has(cle)) return cache.get(cle);
      let v = null; try { v = lire(l, corps, langue()); } catch { /* illisible : montré tel quel */ }
      if (v?.incomplet) return `<div class="visuel vis-attente" data-quiz-incomplet role="status"><span class="tourne"></span>${esc(t("visuel.quiz_prepare", "Prépare les réponses du quiz…"))}</div>`;
      if (v?.genre === "quiz") return dessinerQuiz(v, corps);
      if (v) { const h = { graphique, schema, frise }[v.genre](v); if (cache.size > 80) cache.clear(); cache.set(cle, h); return h; }
    }
    return `<pre class="bloc-code" tabindex="0"><code>${esc(corps)}</code></pre>`;
  }

  // Une ligne pour les aperçus et la lecture à voix haute : « Graphique : Lecture de la semaine ». Jamais les réponses d'un quiz.
  const nomGenre = (g) => ({ graphique: t("visuel.graphique", "Graphique"), schema: t("visuel.schema", "Schéma"), mermaid: t("visuel.schema", "Schéma"), frise: t("visuel.frise", "Frise"), quiz: t("visuel.quiz", "Quiz") }[g]);
  const enMots = (texte, code = null) => (/```|~~~/.test(texte ?? "") ? morceaux(texte).map((m) => {
    if (m.texte !== undefined) return m.texte;
    const g = genre(m.langue), titre = m.corps.match(/^\s*(?:titre|title)\s*:\s*(.+)$/im)?.[1]?.trim();
    return g ? `${nomGenre(g)}${titre ? (langue() === "en" ? ": " : " : ") + titre : ""}` : code ?? m.corps;
  }).join("\n") : texte);
  return { bloc, enMots, brancher };
}
