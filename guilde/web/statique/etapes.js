// Les étapes d'un agent au travail, sous son nom : ce qu'il fait maintenant en clair, ce qu'il a déjà fait en discret.
// Elles s'effacent dès qu'il écrit sa réponse, et reviennent s'il reprend un outil.

import { t } from "/s/i18n.js";
import { genreOutil } from "/s/presence-bureau.js";

const GARDEES = 3;      // étapes finies encore visibles ; les plus anciennes sont comptées
const REDIGE_MS = 1500;  // il écrit depuis assez longtemps pour que ce soit sa réponse
const ICONES = { ecran: "ecran", terminal: "ordinateur", loupe: "loupe", feuille: "document", livre: "lecture", code: "ordinateur", globe: "globe",
  enveloppe: "enveloppe", telephone: "telephone", carnet: "memoire", equipe: "personne", calcul: "courbe", image: "image", cube: "boite",
  marteau: "engrenage", outil: "etincelle" };

/** Un outil commence ou finit. Un texte déjà écrit reste au-dessus, les étapes reviennent dessous. */
export function noterEtape(x, e) {
  x.etapes = (x.etapes || []).filter((y) => y.id !== e.id).concat(e);
  x.redige = false; x.depuis = 0;
}

/** Un bout de réponse arrive : l'agent rédige. Un simple retour à la ligne ne compte pas.
 *  Rend vrai une seule fois, quand il écrit pour de bon : une phrase avant un outil (« Je regarde ça ») ne dure pas assez. */
export function noterTexte(x, texte, maintenant = performance.now()) {
  x.texte += texte;
  if (!texte.trim()) return false;
  x.redige = true;
  x.depuis ||= maintenant;
  if (x.annonce || maintenant - x.depuis < REDIGE_MS) return false;
  return x.annonce = true;
}

/** Quatre pages lues de suite : une seule ligne, « ×4 ». */
export function regrouper(etapes = []) {
  const r = [];
  for (const e of etapes) {
    if (e.etat === "debut") continue;
    const cle = `${e.nom}|${e.outil || ""}|${e.etat}`, d = r.at(-1);
    if (d?.cle === cle) { d.n++; d.e = e; d.sites.push(...(e.sites || [])); } else r.push({ cle, e, n: 1, sites: [...(e.sites || [])] });
  }
  return r;
}

/** Les sites en liens, une seule fois chacun. Le serveur ne laisse passer que des adresses http(s). */
export function htmlSites(sites, { esc, ico }) {
  const uniques = [...new Map((sites || []).filter((s) => /^https?:\/\//.test(s.url)).map((s) => [s.site || s.url, s])).values()].slice(0, 6);      // un lien par site, le plus récent
  return uniques.map((s) => `<a class="site" href="${esc(s.url)}" target="_blank" rel="noopener noreferrer" title="${esc(s.url)}">${ico("globe", 12)}<span>${esc(s.site)}</span></a>`).join("");
}

/** Le panneau, ou "" quand l'agent rédige. */
export function htmlEtapes(x, { esc, ico, libelle }) {
  if (x.redige || x.reveil) return "";
  const faites = regrouper(x.etapes), en = (x.etapes || []).filter((e) => e.etat === "debut"), cachees = faites.length - GARDEES;
  const lit = (x.etapes || []).some((e) => e.sites && e.nom !== "web_chercher");      // dès qu'il ouvre des pages, elles remplacent la liste des trouvailles
  const icone = (e) => ico(ICONES[genreOutil(e.nom)], 17);
  const finies = faites.slice(-GARDEES).map(({ e, n, sites }) => `<li class="${e.etat === "erreur" ? "erreur" : "fin"}">${ico(e.etat === "erreur" ? "attention" : "coche", 14)}<span class="quoi">${esc(libelle(e))}${n > 1 ? ` <span class="fois">×${n}</span>` : ""}${sites.length && !(lit && e.nom === "web_chercher") ? `<span class="sites">${htmlSites(sites, { esc, ico })}</span>` : ""}</span></li>`).join("");
  const maintenant = en.length ? en.map((e) => `<li class="debut"><span class="pastille">${icone(e)}</span><span class="quoi"><b>${esc(libelle(e))}</b>${e.nom === "web_chercher" && e.requete ? `<small>${esc(`« ${e.requete} »`)}</small>` : ""}${e.sites ? `<span class="sites">${htmlSites(e.sites, { esc, ico })}</span>` : ""}</span></li>`).join("")
    : `<li class="debut"><span class="pastille">${ico("etincelle", 17)}</span><span class="quoi"><b>${esc(t("app.statut.reflechit", "réfléchit…").replace(/^./, (c) => c.toUpperCase()))}</b></span></li>`;
  return `<ol class="etapes-direct">${cachees > 0 ? `<li class="avant">${esc(t(cachees > 1 ? "etapes.avant_n" : "etapes.avant_1", cachees > 1 ? "{n} étapes avant" : "1 étape avant", { n: cachees }))}</li>` : ""}${finies}${maintenant}</ol>`;
}

/** Pose le panneau dans sa zone : rien n'est redessiné si rien n'a changé (l'animation continue), et il se replie en douceur. */
export function poserEtapes(zone, html) {
  if (zone.dataset.vu === html) return;
  zone.dataset.vu = html;
  if (html) { zone.classList.remove("partie"); zone.firstElementChild.innerHTML = html; }
  else zone.classList.add("partie");
}
