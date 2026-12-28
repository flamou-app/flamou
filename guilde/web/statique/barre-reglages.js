// Les raccourcis globaux, dans Profil › Préférences : la barre rapide (docs/BARRE.md) et « Montre-moi » (docs/MONTRE.md).
// Seulement sur le PC où ils servent.
import { t } from "./i18n.js";

const MODIFS = ["Control", "Alt", "Shift", "Meta", "OS", "Super", "AltGraph"];

// Une touche enfoncée, écrite comme guilde/barre.py la lit : « ctrl+alt+f ». Vide : pas encore une combinaison complète.
export function combinaison(e) {
  if (MODIFS.includes(e.key)) return "";
  let touche = /^Key[A-Z]$/.test(e.code) ? e.code.slice(3).toLowerCase() : /^Digit\d$/.test(e.code) ? e.code.slice(5) : e.code === "Space" ? "space" : /^F([1-9]|1[0-2])$/.test(e.key) ? e.key.toLowerCase() : "";
  if (/^[a-z]$/i.test(e.key)) touche = e.key.toLowerCase();      // la lettre écrite sur la touche, sur tous les claviers
  if (!touche) return "";
  return [e.ctrlKey && "ctrl", e.altKey && "alt", e.shiftKey && "maj", e.metaKey && "super", touche].filter(Boolean).join("+");
}

export function barreReglages({ esc, api, toast, interrupteur, montre = false }) {
  const base = montre ? "/api/montre/raccourci" : "/api/barre", ici = montre ? "reglage-montre" : "reglage-barre";
  const titre = () => montre ? t("montre.reglage", "Montre-moi") : t("barre.titre", "Barre rapide");
  const role = () => montre ? t("montre.reglage_aide", "Un raccourci clavier fige l'écran : entoure une zone, pose ta question, ou laisse-toi guider pas à pas. L'image reste sur ton PC.")
    : t("barre.etat.coupe", "Un raccourci clavier ouvre une petite barre par-dessus tes applications, pour écrire ou dicter une demande à un agent.");
  let d = null, saisie = false, minuteur = 0;
  const place = () => document.querySelector("#" + ici);

  function etat() {
    if (d.etat === "coupe") return ["", role()];
    if (d.etat === "sans_fenetre") return ["orange", t("barre.etat.sans_fenetre", "En attente de l'application de bureau : lance-la, le raccourci se posera tout seul.")];
    if (d.etat === "attente") return ["orange", t("barre.etat.attente", "Ton bureau te demande d'accepter le raccourci, dans une petite fenêtre.")];
    if (d.etat === "refuse") return ["orange", t("barre.etat.refuse", "Le raccourci n'a pas été accepté dans la fenêtre de ton bureau. Réactive-le pour la revoir.")];
    if (d.etat === "pris") return ["rouge", d.qui ? t("barre.etat.pris_par", "{touches} est déjà pris par {qui} : le raccourci ne marchera pas. Choisis-en un autre.", { touches: d.affiche, qui: d.qui })
      : t("barre.etat.pris", "{touches} est déjà pris par une autre application. Choisis-en un autre.", { touches: d.affiche })];
    if (d.etat === "indisponible") return ["orange", t("barre.etat.indisponible", "Ton bureau ne permet pas les raccourcis globaux. À la place, lie cette commande à une touche dans ses réglages clavier :")];
    if (d.etat === "erreur") return ["rouge", t("barre.etat.erreur", "Le raccourci n'a pas pu être posé. Coupe-le puis réactive-le.")];
    return ["", d.appui ? t("barre.etat.marche", "Le raccourci marche : appuie sur {touches} depuis n'importe quelle application.", { touches: d.affiche })
      : t("barre.etat.pret", "Raccourci posé. Appuie sur {touches} pour l'essayer.", { touches: d.affiche })];
  }

  function dessiner() {
    const z = place(); if (!z) return;
    z.hidden = !d?.ici; if (!d?.ici) return;
    const [couleur, texte] = etat();
    z.innerHTML = `<div class="grandit"><b>${esc(titre())}</b>
        <small role="status"${couleur ? ` style="color:var(--${couleur === "rouge" ? "danger" : "flamme"})"` : ""}>${esc(texte)}</small>
        ${d.commande ? `<small><code style="user-select:all">${esc(d.commande)}</code></small>` : ""}
        ${saisie ? `<small role="status">${esc(t("barre.appuie", "Appuie sur les touches voulues, ou Échap pour annuler."))}</small>` : ""}
        ${d.etat === "pris" && d.libres.length ? `<span class="actions">${d.libres.map((x) => `<button type="button" class="bouton petit" data-barre="prendre" data-touches="${esc(x.touches)}">${esc(x.affiche)}</button>`).join("")}</span>` : ""}</div>
      <button type="button" class="bouton petit" data-barre="saisir" aria-label="${esc(t("barre.changer_aria", "Changer le raccourci, actuellement {touches}", { touches: d.affiche }))}">${esc(saisie ? "…" : d.affiche)}</button>
      ${d.fenetre ? `<button type="button" class="bouton petit" data-barre="essayer">${esc(t("barre.ouvrir", "Ouvrir"))}</button>` : ""}
      ${interrupteur(d.actif, "", 'data-barre="bascule" aria-label="' + esc(titre()) + '"')}`;
  }

  async function lire() {
    try { d = await api(base); } catch { return; }
    dessiner();
    clearTimeout(minuteur);                     // l'accord du bureau, puis le premier appui, arrivent pendant qu'on regarde
    if (place() && d.actif && (["attente", "sans_fenetre"].includes(d.etat) || !d.appui)) minuteur = setTimeout(lire, 2000);
  }
  async function regler(corps) {
    saisie = false;
    try { d = await api(base, { methode: "POST", corps }); } catch (e) { toast(e.message); }
    dessiner(); lire();
  }

  document.addEventListener("click", (e) => {
    const b = e.target.closest?.("#" + ici + " [data-barre]"); if (!b) return;
    e.stopPropagation();
    const quoi = b.dataset.barre;
    if (quoi === "bascule") regler({ actif: !d.actif });
    else if (quoi === "prendre") regler({ touches: b.dataset.touches });
    else if (quoi === "saisir") { saisie = !saisie; dessiner(); place()?.querySelector('[data-barre="saisir"]')?.focus(); }
    else if (quoi === "essayer") api(base + "/essayer", { methode: "POST", corps: {} }).catch((x) => toast(x.message));
  });
  document.addEventListener("keydown", (e) => {
    if (!saisie || !place()) { saisie = false; return; }
    if (e.key === "Tab") { saisie = false; dessiner(); return; }
    e.preventDefault(); e.stopPropagation();
    if (e.key === "Escape") { saisie = false; dessiner(); return; }
    const touches = combinaison(e);
    if (touches) regler({ touches });
  }, true);

  return { html: () => `<div class="rangee" id="${ici}" hidden></div>`, monter: lire };
}

// Ceux qui avaient déjà Flamou n'ont pas vu l'étape du premier lancement : une carte, une seule fois. Le raccourci n'est posé
// qu'une fois la carte à l'écran, pour que la demande d'accord du bureau soit comprise.
export async function annoncerBarre({ esc, api, toast }, essais = 3) {
  let d = await api("/api/barre").catch(() => null);
  if (!d?.ici || document.querySelector("#nouveau-barre")) return;
  if (!d.annoncer) { if (d.actif && !d.fenetre && essais > 1) setTimeout(() => annoncerBarre({ esc, api, toast }, essais - 1), 15000); return; }
  d = await api("/api/barre/annoncee", { methode: "POST", corps: {} }).catch(() => null);
  if (!d) return;
  const z = document.createElement("section");
  document.querySelector("#carte-nouveautes")?.remove();
  z.id = "nouveau-barre"; z.className = "carte-nouveau"; z.setAttribute("role", "status");
  z.innerHTML = `<b>${esc(t("barre.nouveau", "Nouveau : appelle Flamou de partout"))}</b>
    <p class="pp-touches">${d.affiche.split("+").map((x) => `<kbd>${esc(x)}</kbd>`).join('<span aria-hidden="true">+</span>')}</p>
    <p>${esc(t("barre.nouveau_texte", "Ce raccourci ouvre une petite barre par-dessus tes applications, pour écrire ou dicter une demande. Si ton bureau te demande de l'accepter, clique sur « Ajouter »."))}</p>
    <div class="actions"><button type="button" class="bouton principal petit" data-n="oui">${esc(t("barre.compris", "Compris"))}</button>
    <button type="button" class="bouton petit" data-n="non">${esc(t("barre.desactiver", "Désactiver"))}</button></div>`;
  z.addEventListener("click", async (e) => {
    const quoi = e.target.closest("[data-n]")?.dataset.n; if (!quoi) return;
    z.remove();
    if (quoi === "non") try { await api("/api/barre", { methode: "POST", corps: { actif: false } }); toast(t("barre.coupee", "Raccourci coupé. Tu le retrouves dans Profil › Préférences.")); } catch (x) { toast(x.message); }
  });
  document.body.append(z);
  return true;
}
