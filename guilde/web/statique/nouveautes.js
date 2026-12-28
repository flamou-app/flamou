// Nouveautés : les annonces livrées avec une mise à jour. Une carte invite à les lire, une pastille reste tant que ce n'est pas fait.
// Les textes viennent de guilde/annonces/annonces.yaml (guilde/nouveautes.py).
import { t } from "/s/i18n.js";
import { ico } from "/s/icones.js";

const $ = (s, r = document) => r.querySelector(s);

export function nouveautes({ api, esc, zone, titre }) {
  let D = { annonces: [], non_lues: 0, carte: [] };
  const poster = (quoi) => api("/api/nouveautes/vues", { methode: "POST", corps: { quoi } });
  const touches = (x) => x ? `<p class="pp-touches">${x.split("+").map((k) => `<kbd>${esc(k)}</kbd>`).join('<span aria-hidden="true">+</span>')}</p>` : "";
  const pastille = () => `<b class="pastille-nouv">${D.non_lues || ""}</b>`;

  function pastilles() { document.querySelectorAll(".pastille-nouv").forEach((b) => { b.textContent = D.non_lues || ""; }); }

  // L'invitation reste à l'accueil : ailleurs, elle recouvrirait une conversation ou un formulaire. La pastille suffit.
  const auCamp = () => ["", "#/", "#/fils"].includes(location.hash);
  addEventListener("hashchange", () => { if (auCamp()) carte(); else $("#carte-nouveautes")?.remove(); });

  function carte() {
    const l = D.annonces.filter((a) => D.carte.includes(a.id));
    // Une carte à la fois dans ce coin : la mise à jour et les rappels passent d'abord. La pastille, elle, reste.
    if (!l.length || $("#carte-nouveautes, #nouveau-barre, #maj:not([hidden]), #rappels-sonnes:not([hidden])") || !auCamp()) return;
    const z = document.createElement("section");
    z.id = "carte-nouveautes"; z.className = "carte-nouveau"; z.setAttribute("role", "status");
    z.innerHTML = (l.length === 1
      ? `<b>${esc(l[0].titre)}</b>${touches(l[0].touches)}<p>${esc(l[0].texte)}</p>`
      : `<b>${esc(t("nouveautes.plusieurs", "{n} nouveautés à découvrir", { n: l.length }))}</b><ul>${l.slice(0, 3).map((a) => `<li>${esc(a.titre)}</li>`).join("")}</ul>`)
      + `<div class="actions"><a class="bouton principal petit" href="#/plus/nouveautes">${esc(t("nouveautes.voir", "Voir"))}</a>
        <button type="button" class="bouton petit">${esc(t("nouveautes.plus_tard", "Plus tard"))}</button></div>`;
    z.addEventListener("click", (e) => {
      if (!e.target.closest("a, button")) return;
      z.remove(); D.carte = [];
      poster("annoncees").catch(() => {});
    });
    document.body.append(z);
  }

  async function charger(avecCarte = true) {
    try { D = await api("/api/nouveautes"); } catch { return; }
    pastilles();
    if (avecCarte) carte();
  }

  async function vue() {
    $("#carte-nouveautes")?.remove();
    titre(t("app.sec.nouveautes", "Nouveautés"));
    D = await api("/api/nouveautes");
    const jour = (d) => new Date(`${d}T12:00`).toLocaleDateString(document.documentElement.lang, { day: "numeric", month: "long", year: "numeric" });
    zone().innerHTML = `<div class="page annonces">${D.annonces.map((a) => `<article class="annonce verre${a.lue ? "" : " neuve"}">
      <small>${ico(a.genre === "astuce" ? "ampoule" : "etincelle", 14)} ${esc(a.genre === "astuce" ? t("nouveautes.astuce", "Astuce") : t("nouveautes.nouveaute", "Nouveauté"))} · ${esc(jour(a.date))}${a.lue ? "" : `<i>${esc(t("nouveautes.non_lue", "Nouveau"))}</i>`}</small>
      <h2>${esc(a.titre)}</h2>${touches(a.touches)}${a.texte.split(/\n\s*\n/).map((p) => `<p>${esc(p)}</p>`).join("")}
      ${a.lien ? `<a class="bouton petit" href="${esc(a.lien)}"${a.lien.startsWith("#") ? "" : ' target="_blank" rel="noopener noreferrer"'}>${esc(a.bouton)}</a>` : ""}</article>`).join("")
      || `<p class="vide">${esc(t("nouveautes.vide", "Rien de neuf pour l'instant."))}</p>`}</div>`;
    if (D.non_lues) { await poster("lues"); D.non_lues = 0; D.carte = []; }
    pastilles();
  }

  return { charger, vue, pastille };
}
