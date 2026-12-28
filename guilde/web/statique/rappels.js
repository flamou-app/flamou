// Rappels : la page (créer, modifier, reporter, terminer) et la carte qui apparaît quand un rappel sonne.
// L'heure est toujours lue par le serveur (guilde/heures.py) : la page montre ce qu'il a compris avant d'enregistrer.
import { t } from "/s/i18n.js";
import { ico } from "/s/icones.js";

const $ = (s, r = document) => r.querySelector(s);
const VUS = "rappels-vus";          // cartes fermées sur cet appareil : elles ne reviennent pas à chaque ouverture

export function rappels({ api, esc, toast, erreur, zone, titre, interrupteur, moi, sonner, changer }) {
  let D = { sonnes: [], prevus: [], finis: [], agents: [], reglages: {} };
  let edite = null, essai = 0, minuteur = 0;
  const cle = (r) => `${r.id}@${r.sonne_le}`;
  const phrase = (x) => x ? x[0].toLocaleUpperCase() + x.slice(1) : "";      // « boire un verre d'eau » → « Boire un verre d'eau »
  const vus = () => { try { return JSON.parse(localStorage.getItem(VUS) || "[]"); } catch { return []; } };
  const voir = (l) => { try { localStorage.setItem(VUS, JSON.stringify([...new Set([...vus(), ...l.map(cle)])].slice(-100))); } catch { /* sans stockage : la carte reviendra */ } };
  const lire = async () => { D = await api("/api/rappels"); return D; };
  const poster = (chemin, corps = {}) => api(`/api/rappels${chemin}`, { methode: "POST", corps });
  const chercher = (n) => [...D.sonnes, ...D.prevus, ...D.finis].find((r) => r.id === Number(n));
  const bouton = (action, r, texte, plus = "", genre = "") => `<button type="button" class="bouton petit${genre}" data-action="${action}" data-n="${r.id}" ${plus}>${texte}</button>`;
  const reports = (r) => `<span class="rappel-reports" role="group" aria-label="${esc(t("rappels.ui.reporter", "Reporter"))}"><small>${esc(t("rappels.ui.reporter", "Reporter"))}</small>` + [["10 min", t("rappels.ui.dix_min", "10 min")], ["1 h", t("rappels.ui.une_heure", "1 h")], [t("rappels.ui.demain_mot", "demain"), t("rappels.ui.demain", "Demain")]]
    .map(([quand, nom]) => bouton("rappel-reporter", r, esc(nom), `data-quand="${esc(quand)}" title="${esc(t("rappels.ui.reporter_a", "Reporter : {quand}", { quand: nom }))}"`)).join("") + "</span>";

  // --- la carte qui apparaît --------------------------------------------------------------------

  function cartes() {
    const boite = $("#rappels-sonnes");
    if (!boite) return;
    const deja = vus(), l = D.sonnes.filter((r) => !deja.includes(cle(r)));
    let html = "";
    if (l.length > 2) html = `<div class="rappel-carte"><span class="rappel-ico">${ico("cloche", 18)}</span><div class="grandit"><b>${esc(t("rappels.ui.plusieurs", "{n} rappels t'attendent", { n: l.length }))}</b>
      <div class="actions"><a class="bouton petit principal" href="#/rappels">${esc(t("rappels.ui.voir", "Les voir"))}</a><button type="button" class="bouton petit" data-action="rappel-fermer">${esc(t("rappels.ui.plus_tard", "Plus tard"))}</button></div></div></div>`;
    else html = l.map((r) => `<div class="rappel-carte" data-rappel="${r.id}"><span class="rappel-ico">${ico("cloche", 18)}</span><div class="grandit">
      <small>${esc(r.manque ? t("rappels.ui.manque", "Manqué : {quand}", { quand: r.quand }) : r.quand)}</small><b>${esc(phrase(r.texte))}</b>${r.note ? `<small>${esc(r.note)}</small>` : ""}
      <div class="actions">${r.agent ? bouton("rappel-lancer", r, esc(t("rappels.ui.lancer", "Lancer")), "", " principal") : ""}${bouton("rappel-terminer", r, `${ico("coche", 13)} ${esc(t("rappels.ui.fait", "Fait"))}`, "", r.agent ? "" : " principal")}${reports(r)}</div></div>
      <button type="button" class="rappel-fermer" data-action="rappel-fermer" data-n="${r.id}" aria-label="${esc(t("rappels.ui.fermer", "Fermer (il reste dans Rappels)"))}">×</button></div>`).join("");
    if (boite.innerHTML !== html) boite.innerHTML = html;
    boite.hidden = !html;
  }

  const enregistrement = () => navigator.serviceWorker?.getRegistration().catch(() => null);

  // Page ouverte mais pas sous les yeux, sans push : elle affiche elle-même la notification.
  async function notifier(l) {
    if (!("Notification" in window) || Notification.permission !== "granted") return;
    const reg = await enregistrement();
    if (!reg) return;
    for (const r of l) {
      const prive = r.externe || !D.reglages.texte_visible || moi().cle;
      reg.showNotification(prive ? "{{PRODUIT}}" : r.manque ? t("rappels.ui.manque", "Manqué : {quand}", { quand: r.quand }) : t("rappels.notif.titre", "Rappel"), {
        body: prive ? t("rappels.notif.cache", "Un rappel t'attend.") : r.texte, icon: "/s/icone-192.png?v=2", tag: `rappel-${r.id}`,
        data: { url: "/#/rappels", rappel: r.id, sonnerie: r.sonne_le },
        actions: prive || r.agent ? [] : [{ action: "reporter", title: t("rappels.notif.reporter", "Dans 10 min") }, { action: "terminer", title: t("rappels.notif.terminer", "Fait") }] });
    }
  }

  // Fait ou reporté ailleurs : sa notification s'en va d'ici aussi.
  async function nettoyer() {
    const reg = await enregistrement();
    for (const n of await reg?.getNotifications?.() || []) {
      const attendu = n.data?.rappel;
      if (attendu && !D.sonnes.some((r) => r.id === attendu && r.sonne_le === n.data.sonnerie)) n.close();
      else if (n.tag === "rappels-manques" && !D.sonnes.length) n.close();
    }
  }

  async function evenement(d) {
    if (d.type !== "rappel" && d.type !== "rappel_change") return;
    if (d.type === "rappel") {
      await lire();
      const l = D.sonnes.filter((r) => d.rappels.includes(r.id));
      if (l.length) sonner();
      if (!document.hidden) { /* la carte est sous les yeux */ }
      else if (!d.servis.includes(moi().appareil.id)) await notifier(l);
      rafraichir();
      return;
    }
    clearTimeout(minuteur);          // plusieurs changements d'un coup : une seule lecture
    minuteur = setTimeout(() => relire().catch(() => {}), 120);
  }

  async function relire() { await lire(); rafraichir(); await nettoyer(); }
  function rafraichir() { cartes(); if ($("#rappels-listes")) $("#rappels-listes").innerHTML = listes(); changer(); }

  // --- la page -----------------------------------------------------------------------------------

  const details = (r) => [r.quand, r.attente, r.repetition_dite, r.agent_nom && t("rappels.ui.par_agent", "confié à {nom}", { nom: r.agent_nom }),
    r.par && t("rappels.ui.note_par", "noté par {nom}", { nom: r.par })].filter(Boolean).join(" · ");
  function ligne(r) {
    const icone = `<span class="ico-section">${ico(r.agent ? "personne" : r.repetition ? "horloge" : "cloche", 15)}</span>`;
    const outils = `<button type="button" class="rappel-outil" data-action="rappel-modifier" data-n="${r.id}" aria-label="${esc(t("rappels.ui.modifier", "Modifier"))}" title="${esc(t("rappels.ui.modifier", "Modifier"))}">${ico("crayon", 15)}</button>
      <button type="button" class="rappel-outil" data-action="rappel-supprimer" data-n="${r.id}" aria-label="${esc(t("rappels.ui.supprimer", "Supprimer"))}" title="${esc(t("rappels.ui.supprimer", "Supprimer"))}">${ico("corbeille", 15)}</button>`;
    const boutons = r.etat === "sonne" ? `${r.agent ? bouton("rappel-lancer", r, esc(t("rappels.ui.lancer", "Lancer")), "", " principal") : ""}${bouton("rappel-terminer", r, `${ico("coche", 13)} ${esc(t("rappels.ui.fait", "Fait"))}`, "", r.agent ? "" : " principal")}${reports(r)}`
      : r.etat === "prevu" ? bouton("rappel-terminer", r, `${ico("coche", 13)} ${esc(t("rappels.ui.fait", "Fait"))}`) : r.tache ? `<a class="bouton petit" href="#/tache/${r.tache}">T-${r.tache}</a>` : "";
    return `<div class="rangee rappel-ligne${r.etat === "termine" ? " fini" : ""}">${icone}<div class="grandit"><b>${esc(phrase(r.texte))}${r.manque && r.etat === "sonne" ? ` <span class="etiquette haute">${esc(t("rappels.ui.manque_court", "manqué"))}</span>` : ""}${r.externe ? ` <span class="etiquette externe">${esc(t("rappels.ui.externe", "contenu externe"))}</span>` : ""}</b>
      <small>${esc(details(r))}</small>${r.note ? `<small class="rouge">${esc(r.note)}</small>` : ""}</div><div class="rappel-boutons">${boutons}${outils}</div></div>`;
  }
  const bloc = (nom, l) => l.length ? `<h2>${esc(nom)}</h2><div class="groupe-reglages verre">${l.map(ligne).join("")}</div>` : "";
  function listes() {
    const ouvert = $("#rappels-finis")?.open;
    return bloc(t("rappels.ui.a_traiter", "À traiter"), D.sonnes) + bloc(t("rappels.ui.a_venir", "À venir"), D.prevus)
      + (D.sonnes.length || D.prevus.length ? "" : `<div class="etat-vide">${ico("cloche", 34)}<b>${esc(t("rappels.ui.aucun", "Aucun rappel à venir"))}</b><span>${esc(t("rappels.ui.aucun_sous", "Écris-en un ci-dessus, ou dis à un agent « rappelle-moi à 15 h d'appeler le garage »."))}</span></div>`)
      + (D.finis.length ? `<details id="rappels-finis" class="rappels-finis"${ouvert ? " open" : ""}><summary>${esc(t("rappels.ui.finis", "Terminés ({n})", { n: D.finis.length }))}</summary><div class="groupe-reglages verre">${D.finis.map(ligne).join("")}</div></details>` : "");
  }

  function formulaire() {
    const r = edite, opt = (v, nom, choisi) => `<option value="${esc(v)}"${choisi ? " selected" : ""}>${esc(nom)}</option>`;
    const repetitions = [["chaque jour", t("rappels.ui.rep.jour", "Chaque jour")], ["en semaine", t("rappels.ui.rep.semaine", "Du lundi au vendredi")], ["chaque semaine", t("rappels.ui.rep.hebdo", "Chaque semaine")],
      ["chaque mois", t("rappels.ui.rep.mois", "Chaque mois")], ["chaque année", t("rappels.ui.rep.an", "Chaque année")]];
    const rapides = [t("rappels.ui.vite.dix", "dans 10 minutes"), t("rappels.ui.vite.heure", "dans 1 heure"), t("rappels.ui.vite.soir", "ce soir à 20:00"), t("rappels.ui.vite.demain", "demain à 9:00"), t("rappels.ui.vite.lundi", "lundi prochain à 9:00")];
    return `<form class="carte" id="form-rappel" autocomplete="off">
      ${r ? `<b>${esc(t("rappels.ui.modifier_titre", "Modifier « {texte} »", { texte: r.texte }))}</b>` : ""}
      <label for="rappel-texte">${esc(t("rappels.ui.quoi", "Me rappeler"))}</label><input type="text" id="rappel-texte" name="texte" maxlength="300" required value="${esc(r?.texte || "")}" placeholder="${esc(t("rappels.ui.ex_quoi", "appeler le garage"))}">
      <label for="rappel-quand">${esc(t("rappels.ui.quand", "Quand"))}</label>
      <div class="rappel-quand"><input type="text" id="rappel-quand" name="quand" maxlength="120" ${r ? "" : "required"} aria-describedby="rappel-compris" placeholder="${esc(r ? r.quand : t("rappels.ui.ex_quand", "à 15 h · demain matin · lundi 9h30 · dans 10 minutes"))}">
        <input type="datetime-local" id="rappel-date" aria-label="${esc(t("rappels.ui.calendrier", "Choisir dans un calendrier"))}"></div>
      <div class="rappel-vite">${rapides.map((x) => `<button type="button" data-action="rappel-vite" data-quand="${esc(x)}">${esc(x)}</button>`).join("")}</div>
      <p id="rappel-compris" class="rappel-compris" role="status"></p>
      <div class="rappel-options"><div><label for="rappel-repete">${esc(t("rappels.ui.repeter", "Répéter"))}</label><select id="rappel-repete" name="repete">${r?.repetition ? opt("=", r.repetition_dite, true) : ""}${opt("non", t("rappels.ui.rep.non", "Une seule fois"), !r?.repetition)}${repetitions.map(([v, nom]) => opt(v, nom)).join("")}</select></div>
        <div><label for="rappel-agent">${esc(t("rappels.ui.qui", "À l'heure dite"))}</label><select id="rappel-agent" name="agent">${opt("", t("rappels.ui.me_prevenir", "Me prévenir"), !r?.agent)}${D.agents.map((a) => opt(a.id, t("rappels.ui.confier_a", "Confier à {nom}", { nom: a.nom }), r?.agent === a.id)).join("")}</select></div></div>
      <p class="doux rappel-agent-aide" id="rappel-agent-aide"${r?.agent ? "" : " hidden"}>${esc(t("rappels.ui.agent_aide", "Le texte devient une tâche pour cet agent. Envoyer, payer, publier ou supprimer attendra toujours ton accord."))}</p>
      <div class="actions"><button class="bouton principal">${esc(r ? t("rappels.ui.enregistrer", "Enregistrer") : t("rappels.ui.creer", "Créer le rappel"))}</button>
        ${r ? `<button type="button" class="bouton" data-action="rappel-annuler">${esc(t("rappels.ui.annuler", "Annuler"))}</button>` : ""}</div></form>`;
  }

  const choix = (l) => `${esc(t("rappels.ui.lequel", "Lequel ?"))} ${l.map((x) => `<button type="button" class="bouton petit" data-action="rappel-vite" data-quand="${esc(x.quand)}" data-dit="${esc(x.dit)}">${esc(x.dit)}</button>`).join(" ")}`;

  // Ce que le serveur a compris, pendant qu'on écrit.
  async function apercevoir() {
    const f = $("#form-rappel"), p = $("#rappel-compris"), n = ++essai;
    if (!f) return;
    $("#rappel-agent-aide").hidden = !f.agent.value;
    const quand = f.quand.value.trim();
    if (!quand && !edite) { p.textContent = ""; return; }
    let html = "", mal = false;
    try {
      const d = await poster("/comprendre", { quand, repete: f.repete.value, id: edite?.id });
      html = d.choix ? choix(d.choix) : `${ico("horloge", 14)} <b>${esc(d.quand)}</b> <span>${esc([d.attente, d.repetition].filter(Boolean).join(" · "))}</span>${d.note ? ` <small>${esc(d.note)}</small>` : ""}`;
    } catch (e) { html = esc(e.message); mal = true; }
    if (n !== essai || !$("#rappel-compris")) return;
    p.innerHTML = html; p.classList.toggle("mal", mal);
  }

  function dessinerForm(rendre = false) {
    $("#rappels-form").innerHTML = formulaire();
    const f = $("#form-rappel");
    let attente = 0;
    f.quand.addEventListener("input", () => { clearTimeout(attente); attente = setTimeout(apercevoir, 250); });
    $("#rappel-date").addEventListener("change", (e) => { if (e.target.value) { f.quand.value = e.target.value; apercevoir(); } });
    f.repete.addEventListener("change", apercevoir); f.agent.addEventListener("change", apercevoir);
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const b = f.querySelector(".bouton.principal"), corps = { texte: f.texte.value, agent: f.agent.value };
      if (f.quand.value.trim()) corps.quand = f.quand.value.trim();
      if (f.repete.value !== "=" && !(edite && !edite.repetition && f.repete.value === "non")) corps.repete = f.repete.value;
      b.disabled = true;
      try {
        const d = await poster(edite ? `/${edite.id}` : "", corps);
        if (d.choix) { essai++; $("#rappel-compris").innerHTML = choix(d.choix); return; }
        toast(dit(d));
        edite = null; dessinerForm(); await relire();
      } catch (er) { erreur(er); } finally { b.disabled = false; }
    });
    if (rendre) { f.scrollIntoView({ block: "nearest" }); f.quand.focus(); apercevoir(); }
  }
  const dit = (d) => t("rappels.ui.note_ok", "« {texte} » : {quand}, {attente}.", { texte: d.rappel.texte, quand: d.rappel.quand, attente: d.rappel.attente }) + (d.note ? " " + d.note : "");

  async function vue() {
    titre(t("app.sec.rappels", "Rappels"));
    edite = null;
    await lire();
    const reglage = (quoi, nom, sous) => `<div class="rangee"><div class="grandit"><b>${esc(nom)}</b><small>${esc(sous)}</small></div>${interrupteur(D.reglages[quoi], "rappel-reglage", `data-quoi="${quoi}" data-oui="${D.reglages[quoi] ? "" : "1"}" aria-label="${esc(nom)}"`)}</div>`;
    zone().innerHTML = `<div class="page page-rappels"><div id="rappels-form"></div><div id="rappels-listes">${listes()}</div>
      <h2>${esc(t("rappels.ui.reglages", "Notifications"))}</h2><div class="groupe-reglages verre">
        ${reglage("texte_visible", t("rappels.ui.reg.texte", "Montrer le texte du rappel"), t("rappels.ui.reg.texte_sous", "Sinon, la notification dit seulement qu'un rappel t'attend. Un appareil protégé par empreinte ne montre jamais le texte."))}
        ${reglage("notification_pc", t("rappels.ui.reg.pc", "Notification sur ce PC"), t("rappels.ui.reg.pc_sous", "Même sans navigateur ouvert, quand le navigateur du PC n'est pas déjà abonné."))}</div></div>`;
    dessinerForm();
    voir(D.sonnes); cartes();      // ils sont sous les yeux : la carte flottante n'a plus rien à dire
  }

  setInterval(() => { if (!document.hidden && $("#rappels-listes")) lire().then(rafraichir).catch(() => {}); }, 30000);      // « dans 12 min » avance

  const ACTIONS = {
    async "rappel-terminer"({ n }) { await poster(`/${n}/terminer`); await relire(); },
    async "rappel-reporter"({ n, quand }) { toast(dit(await poster(`/${n}/reporter`, { quand }))); await relire(); },
    async "rappel-lancer"({ n }) { const d = await poster(`/${n}/lancer`); toast(t("rappels.ui.lance", "Confié à {nom} : T-{n}.", { nom: d.rappel.agent_nom, n: d.rappel.tache }), `#/tache/${d.rappel.tache}`); await relire(); },
    async "rappel-supprimer"({ n }) {
      const r = chercher(n);
      if (r && !confirm(r.repetition ? t("rappels.ui.supprimer_serie", "Supprimer « {texte} » et arrêter sa répétition ?", { texte: r.texte }) : t("rappels.ui.supprimer_sur", "Supprimer « {texte} » ?", { texte: r.texte }))) return;
      await api(`/api/rappels/${n}`, { methode: "DELETE" }); await relire();
    },
    "rappel-modifier"({ n }) { edite = chercher(n); if (edite) dessinerForm(true); },
    "rappel-annuler"() { edite = null; dessinerForm(); },
    "rappel-vite"({ quand }) { const f = $("#form-rappel"); f.quand.value = quand; f.quand.focus(); return apercevoir(); },
    "rappel-fermer"({ n }) { voir(n ? D.sonnes.filter((r) => r.id === Number(n)) : D.sonnes); cartes(); },
    async "rappel-reglage"({ quoi, oui }) { await poster("/reglages", { quoi, oui: !!oui }); await vue(); },
  };
  return { ACTIONS, vue, evenement, charger: relire, donnees: () => D };
}
