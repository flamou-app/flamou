// Solidité : le modèle de secours (page Intelligence, conversations), les compétences écrites relues avant l'ajout,
// et le rapport de panne. Tout ce qui sort de ce PC, ou entre dans la tête d'un agent, est montré ici avant.
import { t } from "/s/i18n.js";
import { ico } from "/s/icones.js";

const $ = (s, r = document) => r.querySelector(s);

export function solidite({ api, esc, toast, erreur, zone, titre, interrupteur, copier, relire, filOuvert }) {
  let lu = null;            // la compétence en cours de relecture

  // --- modèle de secours ------------------------------------------------------------------------

  const enLigne = (s) => s.options.find((o) => o.choix === s.choix)?.en_ligne ?? (s.choix && !s.choix.startsWith("local:"));

  function htmlSecours(s) {
    if (!s) return "";
    if (!s.options.length && !s.choix)         // rien à proposer : dire que ça existe, et ce qu'il faut
      return `<h2>${esc(t("solidite.secours.titre", "Si l'IA de ce PC tombe en panne"))}</h2><div class="groupe-reglages verre"><div class="rangee"><div class="grandit"><b>${esc(t("solidite.secours.qui", "Modèle de secours"))}</b>
        <small>${esc(t("solidite.secours.rien", "Un autre modèle peut répondre à sa place. Il t'en faut un deuxième : installe-le sur ce PC, ou ajoute une clé d'API. Tu le choisiras ensuite ici."))}</small></div></div></div>`;
    const options = s.choix && !s.options.some((o) => o.choix === s.choix) ? [...s.options, { choix: s.choix, nom: s.nom || s.choix, en_ligne: !s.choix.startsWith("local:") }] : s.options;
    const loin = enLigne(s);
    const effet = !s.choix ? t("solidite.secours.aucun", "Aujourd'hui, si l'IA de ce PC ne répond plus, tes messages attendent son retour.")
      : loin ? s.sans_demander ? t("solidite.secours.loin_seul", "Si l'IA de ce PC tombe, {nom} répond tout de suite. Les conversations partent alors chez ce fournisseur. Celles où tu as choisi l'IA de ce PC attendent ton accord.", { nom: s.nom })
        : t("solidite.secours.loin_demande", "Si l'IA de ce PC tombe, un bouton te propose {nom}, conversation par conversation. Rien ne part sans ton accord.", { nom: s.nom })
        : s.sans_demander ? t("solidite.secours.ici_seul", "Si le moteur tombe en panne, {nom} démarre à sa place. Tout reste sur ce PC.", { nom: s.nom })
          : t("solidite.secours.ici_demande", "Si l'IA de ce PC tombe, un bouton te propose {nom}. Tout reste sur ce PC.", { nom: s.nom });
    return `<h2>${esc(t("solidite.secours.titre", "Si l'IA de ce PC tombe en panne"))}</h2><div class="groupe-reglages verre">
      <div class="rangee repliable"><div class="grandit"><b>${esc(t("solidite.secours.qui", "Modèle de secours"))}</b><small>${esc(effet)}</small></div>
        <select data-secours aria-label="${esc(t("solidite.secours.qui", "Modèle de secours"))}"><option value="">${esc(t("solidite.secours.personne", "Aucun : attendre"))}</option>
          ${options.map((o) => `<option value="${esc(o.choix)}" ${o.choix === s.choix ? "selected" : ""}>${esc(o.nom)} · ${esc(o.en_ligne ? t("solidite.secours.en_ligne", "en ligne") : t("solidite.secours.ce_pc", "sur ce PC"))}</option>`).join("")}</select></div>
      ${s.choix ? `<div class="rangee"><div class="grandit"><b>${esc(t("solidite.secours.sans_demander", "Prendre le relais sans me demander"))}</b></div>
        ${interrupteur(s.sans_demander, "secours-sans-demander", `data-choix="${esc(s.choix)}" data-nom="${esc(s.nom)}" data-loin="${loin ? 1 : ""}" data-oui="${s.sans_demander ? 1 : ""}" aria-label="${esc(t("solidite.secours.sans_demander", "Prendre le relais sans me demander"))}"`)}</div>` : ""}</div>`;
  }

  // Les boutons de l'avis « l'IA ne répond pas » : l'accord se donne dans une conversation précise, jamais depuis l'accueil.
  function boutonsAvis(e, dansConversation) {
    const fil = dansConversation ? filOuvert() : null, s = e.secours;
    if (s?.accords?.includes(fil)) return e.boutons.filter((b) => b.action !== "secours-accord");
    return e.boutons.filter((b) => b.action !== "secours-accord" || fil);
  }
  const phraseAvis = (e, dansConversation) => {
    const s = e.secours;
    return s && dansConversation && s.accords?.includes(filOuvert()) ? t("solidite.secours.en_cours", "{nom} répond ici en attendant. Cette conversation part chez ce fournisseur.", { nom: s.nom }) : "";
  };

  async function reglerSecours(choix, sansDemander) {
    await api("/api/ia/secours", { methode: "POST", corps: { choix, sans_demander: sansDemander } });
    toast(t("solidite.enregistre", "Enregistré.")); await relire();
  }
  document.addEventListener("change", (e) => {
    if (e.target.matches?.("select[data-secours]")) reglerSecours(e.target.value, false).catch((er) => { erreur(er); relire().catch(() => {}); });
  });

  // --- compétences écrites ----------------------------------------------------------------------

  const SORTES = {
    consignes: () => t("solidite.risque.consignes", "Demande d'ignorer des règles"),
    cacher: () => t("solidite.risque.cacher", "Demande d'agir sans te prévenir"),
    secrets: () => t("solidite.risque.secrets", "Parle de mots de passe ou de clés"),
    telecharge: () => t("solidite.risque.telecharge", "Télécharge et lance un programme"),
    efface: () => t("solidite.risque.efface", "Efface des fichiers ou change le système"),
    envoi: () => t("solidite.risque.envoi", "Envoie quelque chose sur Internet"),
    commandes: () => t("solidite.risque.commandes", "Contient des commandes"),
    fichiers: () => t("solidite.risque.fichiers", "Compte sur un fichier qui ne sera pas installé"),
    commentaire: () => t("solidite.risque.commentaire", "Commentaire caché dans la page d'origine"),
    invisible: () => t("solidite.risque.invisible", "Caractères invisibles, retirés"),
  };

  function vueAjout() {
    lu = null;
    titre(t("solidite.comp.titre", "Ajouter une compétence"));
    zone().innerHTML = `<div class="page"><p class="note">${esc(t("solidite.comp.note", "Une compétence est un texte que l'agent suivra (un fichier SKILL.md). Tu le relis avant de l'ajouter. Les programmes livrés avec ne sont ni téléchargés, ni lancés."))}</p>
      <form class="carte" id="comp-relire">
        <label for="comp-lien">${esc(t("solidite.comp.lien", "Lien GitHub"))}</label><input type="url" id="comp-lien" name="lien" placeholder="https://github.com/…/SKILL.md" autocomplete="off">
        <label for="comp-texte">${esc(t("solidite.comp.texte", "Ou le texte lui-même"))}</label><textarea id="comp-texte" name="texte" rows="8"></textarea>
        <label for="comp-fichier">${esc(t("solidite.comp.fichier", "Ou un fichier de ton appareil"))}</label><div class="choix-fichier"><span class="bouton">${esc(t("solidite.comp.choisir", "Choisir un fichier"))}<input type="file" id="comp-fichier" accept=".md,.txt,text/markdown,text/plain"></span><small id="comp-choisi" role="status"></small></div>
        <div class="actions"><button class="bouton principal">${esc(t("solidite.comp.relire", "Relire"))}</button><a class="bouton" href="#/competences">${esc(t("solidite.annuler", "Annuler"))}</a></div></form>
      <div id="comp-relu"></div></div>`;
    $("#comp-fichier").addEventListener("change", async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      if (f.size > 60000) { toast(t("solidite.comp.trop_long", "Ce fichier est trop long pour une compétence (60 Ko au plus).")); e.target.value = ""; return; }
      $("#comp-texte").value = await f.text(); $("#comp-lien").value = ""; $("#comp-choisi").textContent = f.name;
    });
    $("#comp-relire").addEventListener("submit", async (e) => {
      e.preventDefault();
      const b = $("button", e.target); b.disabled = true;
      try { lu = await api("/api/competence-ecrite/relire", { methode: "POST", corps: Object.fromEntries(new FormData(e.target)) }); montrerRelu(); }
      catch (er) { erreur(er); }
      finally { b.disabled = false; }
    });
  }

  function montrerRelu() {
    const lignes = lu.remarques.map((r) => `<li class="risque ${r.gravite}">${ico(r.gravite === "danger" ? "attention" : "oeil", 15)}<div><b>${esc((SORTES[r.sorte] || (() => r.sorte))())}</b>
      <small>${r.ligne ? `${esc(t("solidite.comp.ligne", "Ligne {n}", { n: r.ligne }))} · ` : ""}${r.sorte === "invisible" ? esc(t("solidite.comp.combien", "{n} trouvés", { n: r.extrait })) : `<code>${esc(r.extrait)}</code>`}</small></div></li>`).join("");
    $("#comp-relu").innerHTML = `<h2>${esc(t("solidite.comp.a_regarder", "À regarder de près"))}</h2>
      <div class="carte">${lignes ? `<ul class="risques">${lignes}</ul>` : `<p class="note">${esc(t("solidite.comp.rien", "Aucun passage à risque reconnu. Ce contrôle ne voit pas tout : lis le texte."))}</p>`}</div>
      <h2>${esc(t("solidite.comp.ce_qu_il_lira", "Ce que l'agent lira"))}</h2><div class="carte"><pre class="comp-texte" tabindex="0">${esc(lu.consignes)}</pre></div>
      <form class="carte" id="comp-ajouter"><label for="comp-nom">${esc(t("solidite.comp.nom", "Nom (commande)"))}</label><input type="text" id="comp-nom" name="nom" value="${esc(lu.nom)}" required>
        <label for="comp-desc">${esc(t("solidite.comp.description", "Ce qu'elle fait"))}</label><input type="text" id="comp-desc" name="description" value="${esc(lu.description)}">
        ${lu.danger ? `<label class="comp-accord"><input type="checkbox" name="malgre_tout" required> <span>${esc(t("solidite.comp.malgre_tout", "J'ai lu les passages signalés et je veux quand même ajouter cette compétence."))}</span></label>` : ""}
        <p class="note">${esc(t("solidite.comp.droits", "Elle ne donne aucun droit à l'agent : ses actions sensibles attendent toujours ton accord."))}</p>
        <div class="actions"><button class="bouton principal">${esc(t("solidite.comp.ajouter", "Ajouter"))}</button></div></form>`;
    $("#comp-ajouter").addEventListener("submit", async (e) => {
      e.preventDefault();
      const d = Object.fromEntries(new FormData(e.target));
      try {
        const r = await api("/api/competence-ecrite/ajouter", { methode: "POST", corps: { nom: d.nom, description: d.description, malgre_tout: d.malgre_tout === "on",
          consignes: lu.consignes, origine: lu.origine, empreinte: lu.empreinte } });
        toast(t("solidite.comp.ajoutee", "/{nom} est ajoutée.", { nom: r.nom })); location.hash = `#/competence/${r.nom}`;
      } catch (er) { erreur(er); }
    });
    $("#comp-relu").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // --- rapport de panne -------------------------------------------------------------------------

  async function vueRapport() {
    titre(t("app.sec.rapport", "Rapport de panne"));
    zone().innerHTML = `<div class="page"><p class="note">${esc(t("solidite.rapport.note", "Pour te faire aider quand quelque chose ne marche pas. Le rapport décrit ce PC, l'état de l'IA et les dernières erreurs. Tes conversations n'y sont pas, et les clés, mots de passe, adresses et ton nom sont retirés."))}</p>
      <div class="carte"><div class="actions"><button type="button" class="bouton principal" data-action="rapport-faire">${esc(t("solidite.rapport.faire", "Préparer le rapport"))}</button></div>
        <div id="rapport-pret" hidden><label for="rapport-texte">${esc(t("solidite.rapport.relis", "Relis-le : tu peux effacer ce que tu veux avant de le partager."))}</label>
          <textarea id="rapport-texte" class="rapport-texte" rows="20" spellcheck="false"></textarea>
          <div class="actions"><button type="button" class="bouton" data-action="rapport-copier">${esc(t("solidite.rapport.copier", "Copier"))}</button>
            <button type="button" class="bouton" data-action="rapport-enregistrer">${esc(t("solidite.rapport.enregistrer", "Enregistrer le fichier"))}</button></div></div></div>
      <p class="note">${esc(t("solidite.rapport.envoi", "{{PRODUIT}} ne l'envoie nulle part : c'est toi qui le donnes à qui tu veux."))}</p></div>`;
  }

  const ACTIONS = {
    async "secours-sans-demander"(d) {
      const oui = !d.oui;
      if (oui && d.loin && !confirm(t("solidite.secours.confirmer", "Laisser {nom} répondre sans te demander quand l'IA de ce PC tombe ?\n\nTes messages, tes fichiers cités et ce que l'agent a lu dans la conversation partiront chez ce fournisseur, et une clé d'API est facturée à l'usage.", { nom: d.nom }))) return;
      await reglerSecours(d.choix, oui);
    },
    async "secours-accord"(d) {
      const fil = filOuvert();
      if (!fil || !confirm(t("solidite.secours.accorder", "Continuer cette conversation avec {nom} ?\n\nElle partira chez ce fournisseur, avec ce que l'agent y a lu, jusqu'au retour de l'IA de ce PC.", { nom: d.nom }))) return;
      const r = await api(`/api/fils/${encodeURIComponent(fil)}/secours`, { methode: "POST" });
      toast(t("solidite.secours.accorde", "{nom} prend le relais dans cette conversation.", { nom: r.nom })); await relire();
    },
    async "rapport-faire"() { const r = await api("/api/rapport"); $("#rapport-texte").value = r.texte; $("#rapport-pret").hidden = false; },
    async "rapport-copier"() { if (await copier($("#rapport-texte").value)) toast(t("solidite.rapport.copie", "Rapport copié.")); },
    "rapport-enregistrer"() {
      const url = URL.createObjectURL(new Blob([$("#rapport-texte").value], { type: "text/markdown" }));
      Object.assign(document.createElement("a"), { href: url, download: "rapport-de-panne.md" }).click();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    },
  };

  return { ACTIONS, htmlSecours, boutonsAvis, phraseAvis, vueAjout, vueRapport };
}
