// Les mises à jour de l'application : un message discret, la progression, et la ligne de Profil › Application.
// Tout se décide dans guilde/mise_a_jour.py ; cette page ne fait que montrer et transmettre un clic.
import { t, unites } from "/s/i18n.js";
import { ico } from "/s/icones.js";

const $ = (s, r = document) => r.querySelector(s);

export function misesAJour({ api, esc, toast, avecEmpreinte, enPremier }) {
  let M = { disponible: false }, occupes = null, ouverte = false, surveillance = null;
  const envoyer = (route, corps) => avecEmpreinte(() => api(`/api/mises-a-jour/${route}`, { methode: "POST", corps }));
  const mo = (n) => unites(`${Math.max(1, Math.round(n / 1e6))} Mo`);
  const liste = (n) => n.nouveautes.length ? `<ul class="maj-liste">${n.nouveautes.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
  const bouton = (action, texte, principal) => `<button type="button" class="bouton petit${principal ? " principal" : ""}" data-action="${action}">${esc(texte)}</button>`;
  const enCours = () => M.travail && !["erreur", "a_la_main"].includes(M.travail.etape);

  function contenu() {
    const w = M.travail, n = M.nouvelle;
    if (M.resultat) {
      const ok = M.resultat.fin === "reussie";
      return { titre: ok ? t("maj.reussie", "{{PRODUIT}} est à jour") : t("maj.annulee", "La mise à jour n'a pas marché"),
        texte: ok ? t("maj.reussie_texte", "La version {v} tourne. Tes données sont intactes.", { v: M.resultat.version })
          : t("maj.annulee_texte", "La version {v} ne s'est pas ouverte. L'ancienne est revenue, avec tes données.", { v: M.resultat.version }),
        boutons: bouton("maj-vu", t("maj.compris", "Compris"), true) };
    }
    if (w?.etape === "telechargement") {
      const pct = w.total ? Math.min(100, Math.floor(100 * w.fait / w.total)) : 0;
      return { titre: t("maj.telechargement", "Téléchargement de la mise à jour"), texte: `${mo(w.fait)} / ${mo(w.total)} · ${pct} %`, pct,
        boutons: bouton("maj-annuler", t("maj.annuler", "Annuler")) };
    }
    if (w?.etape === "attente") return { titre: t("maj.attente", "Mise à jour prête"), texte: t("maj.attente_texte", "J'attends la fin du travail en cours ({noms}), puis j'installe.", { noms: w.occupes.join(", ") }),
      boutons: bouton("maj-annuler", t("maj.annuler", "Annuler")) };
    if (w && enCours()) {
      const etapes = { controle: t("maj.controle", "Vérification du fichier…"), sauvegarde: t("maj.sauvegarde", "Sauvegarde de tes données…"),
        installation: M.genre === "deb" ? t("maj.installation_deb", "Ton système te demande ton mot de passe, puis installe…") : t("maj.installation", "Installation…"),
        redemarrage: t("maj.redemarrage", "{{PRODUIT}} se ferme et se rouvre tout seul.") };
      return { titre: t("maj.en_cours", "Mise à jour en cours"), texte: etapes[w.etape] || "", tourne: true, boutons: "" };
    }
    if (w) return { titre: w.etape === "erreur" ? t("maj.rate", "Pas de mise à jour cette fois") : t("maj.a_la_main", "Encore un geste"), texte: w.texte, rate: true,
      boutons: (w.etape === "erreur" ? bouton("maj-installer", t("maj.reessayer", "Réessayer"), true) : "") + bouton("maj-plus-tard", t("maj.fermer", "Fermer")) };
    if (n && occupes) return { titre: t("maj.occupe", "Un agent travaille"), texte: t("maj.occupe_texte", "{noms} n'a pas fini. Je peux télécharger maintenant et installer juste après.", { noms: occupes.join(", ") }),
      boutons: bouton("maj-attendre", t("maj.attendre", "Installer juste après"), true) + bouton("maj-plus-tard", t("maj.plus_tard", "Plus tard")) };
    if (n) return { titre: t("maj.nouvelle", "{{PRODUIT}} {v} est disponible", { v: n.version }), texte: "", liste: liste(n),
      boutons: bouton("maj-installer", t("maj.installer", "Mettre à jour"), true) + bouton("maj-plus-tard", t("maj.plus_tard", "Plus tard")) + `<small class="doux">${mo(n.poids)}</small>` };
    return null;
  }

  // Passée au premier lancement, la question revient ici. Dans Profil, l'interrupteur la pose déjà.
  const question = () => ({ titre: t("maj.question", "Te prévenir des nouvelles versions ?"),
    texte: t("maj.prevenir_aide", "À l'ouverture, puis au plus une fois par jour, {{PRODUIT}} demande à GitHub s'il y a du nouveau. Rien sur toi n'est envoyé, et rien ne s'installe sans ton clic."),
    boutons: bouton("maj-oui", t("maj.oui", "Oui, me prévenir"), true) + bouton("maj-non", t("maj.non", "Non merci")) });

  const corps = (c) => `<b>${esc(c.titre)}</b>${c.texte ? `<p>${esc(c.texte)}</p>` : ""}${c.liste || ""}
    ${c.pct === undefined ? "" : `<div class="barre-prog" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${c.pct}" aria-label="${esc(c.titre)}"><b style="width:${c.pct}%"></b></div>`}
    ${c.boutons ? `<div class="maj-boutons">${c.boutons}</div>` : ""}`;

  function dessiner() {
    const boite = $("#maj"), ligne = $("#maj-profil");
    let c = M.disponible ? contenu() : null;
    if (c && !(M.resultat || M.travail || occupes || M.montrer || ouverte)) c = null;
    if (!c && M.demander) c = question();
    const visible = c && !enPremier() && !ligne;
    boite.hidden = !visible;
    if (visible) remplir(boite, `<span class="maj-ico" aria-hidden="true">${ico(c.rate ? "attention" : "boite", 18)}</span><div class="grandit">${corps(c)}</div>`);
    if (ligne) remplir(ligne, htmlLigne());
    if (M.travail?.etape === "redemarrage") attendreLaSuite();
  }
  // Le bouton qui a le clavier le garde pendant que la progression change.
  function remplir(el, html) {
    if (el.dataset.html === html) return;
    const garde = el.contains(document.activeElement) ? document.activeElement.dataset.action : null;
    el.dataset.html = html; el.innerHTML = html;
    if (garde) el.querySelector(`[data-action="${garde}"]`)?.focus();
  }

  // La fenêtre se ferme d'elle-même. Dans un navigateur, la page revient quand la nouvelle version répond.
  function attendreLaSuite() {
    if (surveillance) return;
    let partie = false;
    surveillance = setInterval(() => fetch("/api/ici").then(() => { if (partie) location.href = "/"; }).catch(() => { partie = true; }), 1000);
  }

  function htmlLigne() {
    const c = contenu();
    const quand = M.contactee ? t("maj.derniere", "Dernière vérification : {date}", { date: new Date(M.contactee).toLocaleString(document.documentElement.lang, { dateStyle: "medium", timeStyle: "short" }) }) : t("maj.jamais", "Aucune vérification pour l'instant.");
    return `<div class="rangee"><div class="grandit"><b>${esc(t("maj.prevenir", "Me prévenir des nouvelles versions"))}</b>
        <small>${esc(t("maj.prevenir_aide", "À l'ouverture, puis au plus une fois par jour, {{PRODUIT}} demande à GitHub s'il y a du nouveau. Rien sur toi n'est envoyé, et rien ne s'installe sans ton clic."))}</small></div>
        <button class="interrupteur${M.accepte === true ? " oui" : ""}" data-action="maj-reglage" role="switch" aria-checked="${M.accepte === true}" aria-label="${esc(t("maj.prevenir", "Me prévenir des nouvelles versions"))}"></button></div>
      ${c ? `<div class="rangee"><div class="grandit maj-dans-profil">${corps(c)}</div></div>`
        : `<div class="rangee"><div class="grandit"><b>${esc(t("maj.titre", "Mises à jour"))}</b><small>${esc(quand)}</small></div>
          ${bouton("maj-verifier", t("maj.verifier", "Vérifier maintenant"))}</div>`}`;
  }

  const recevoir = (etat) => { M = etat; if (M.travail || !M.nouvelle) occupes = null; dessiner(); };

  return {
    recevoir, dessiner,
    evenement: (etat) => { if (M.disponible) recevoir(etat); },      // un téléphone n'est pas concerné
    async charger() { try { recevoir(await api("/api/mises-a-jour")); } catch { /* verrouillé, ou vu d'ailleurs */ } },
    html: () => (M.disponible ? `<div id="maj-profil">${htmlLigne()}</div>` : ""),
    ACTIONS: {
      async "maj-oui"() { recevoir(await envoyer("reglage", { actif: true })); toast(t("maj.oui_note", "Entendu, je te préviendrai.")); },
      async "maj-non"() { recevoir(await envoyer("reglage", { actif: false })); toast(t("maj.non_note", "D'accord. Le bouton reste dans Profil, partie Application.")); },
      async "maj-reglage"() { recevoir(await envoyer("reglage", { actif: M.accepte !== true })); },
      async "maj-verifier"(d, el) {
        el.disabled = true; el.textContent = t("maj.verification", "Vérification…");
        try {
          recevoir(await envoyer("verifier"));
          if (!M.nouvelle) toast(t("maj.a_jour", "Tu as la dernière version."));
        } finally { delete $("#maj-profil")?.dataset.html; dessiner(); }
      },
      async "maj-installer"() { ouverte = true; const r = await envoyer("installer"); occupes = r.occupes || null; M = r; dessiner(); },
      async "maj-attendre"() { ouverte = true; occupes = null; recevoir(await envoyer("installer", { attendre: true })); },
      async "maj-annuler"(d, el) { el.disabled = true; await envoyer("annuler"); },
      async "maj-plus-tard"() { ouverte = false; occupes = null; recevoir(await envoyer("plus-tard")); },
      async "maj-vu"() { await envoyer("vu"); M.resultat = null; dessiner(); },
    },
  };
}
