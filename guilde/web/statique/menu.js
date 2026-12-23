import { t } from "./i18n.js";
// Le menu d'un agent, d'un salon ou d'une tâche : clic droit sur PC, appui long sur téléphone, touche Menu au clavier.
// app.js prête ses outils (o) ; ce qui change la liste (épingler, masquer…) est rangé par le serveur, pour tous les appareils.
import { ico } from "/s/icones.js";

const CIBLES = "a.fil[data-fil], a.autour[data-agent], a.tente[data-fil], a.carte.agent[data-agent], a.hub-tuile[data-fil], a.hub-ligne[data-fil]";
const APPUI_MS = 480;
const UNIQUES = ["majordome", "forgeron"];      // comme dans galerie.py : ils ne se dupliquent pas

export function menuListe(o) {
  const { E, api, esc, toast, erreur, av, modale, chargerAgents, chargerFils, router } = o;
  let boite = null, retourFocus = null;

  const est = (quoi, fil) => !!E.rangement?.[quoi]?.includes(fil);
  const chemin = (fil) => `/api/fils/${encodeURIComponent(fil)}`;
  const poster = (url, corps) => api(url, { methode: "POST", corps: corps || {} });

  async function ranger(fil, quoi, oui) {
    E.rangement = (await poster(`${chemin(fil)}/rangement`, { quoi, oui })).rangement;
    await chargerFils();
  }

  // --- ce que propose le menu : des groupes de [icône, libellé, geste] --------------------------------

  // auFeu : autour du feu, on ne voit pas les messages, donc ni « lu » ni « non lu ».
  function groupes(fil, auFeu) {
    const type = fil.split(":")[0], f = E.fils.find((x) => x.id === fil), a = type === "prive" ? E.agents[fil.slice(6)] : null;
    if (type === "prive" ? !a : !f) return [];
    const nom = a ? a.nom : o.nomFil(f), epingle = est("epingles", fil), muet = est("muets", fil), masque = est("masques", fil);
    const recu = !!f?.dernier;
    const estFav = type === "prive" && !UNIQUES.includes(a.id) && o.estFavori?.(a.id);
    const liste = [
      type === "prive" && !UNIQUES.includes(a.id) && o.basculerFavori && [
        "etoile",
        estFav ? t("menu.retirer_favoris", "Retirer des favoris") : t("menu.ajouter_favoris", "Ajouter aux favoris"),
        () => {
          const ajoute = o.basculerFavori(a.id);
          toast(ajoute ? t("menu.toast_ajoute_favoris", "{nom} ajouté aux favoris.", { nom }) : t("menu.toast_retire_favoris", "{nom} retiré des favoris.", { nom }));
        },
      ],
      ["epingle", epingle ? t("menu.ne_plus_epingler", "Ne plus épingler") : t("menu.epingler", "Épingler en haut"), () => ranger(fil, "epingles", !epingle)],
      !auFeu && recu && (f.non_lus
        ? ["lu", t("menu.marquer_lu", "Marquer comme lu"), async () => { await poster(`${chemin(fil)}/lu`, { id: f.dernier.id }); await chargerFils(); }]
        : ["nonlu", t("menu.marquer_non_lu", "Marquer comme non lu"), async () => {
          await poster(`${chemin(fil)}/non-lu`);
          if (E.fil === fil) location.hash = "#/fils"; else await chargerFils();      // rester dessus la relirait aussitôt
        }]),
      type !== "tache" && [muet ? "cloche" : "muet", muet ? t("menu.reactiver_notifs", "Réactiver les notifications") : t("menu.couper_notifs", "Couper les notifications"), async () => {
        await ranger(fil, "muets", !muet);
        toast(muet ? t("menu.toast_notifs_reactivees", "Notifications de {nom} réactivées.", { nom }) : t("menu.toast_notifs_coupees", "Notifications de {nom} coupées. Les décisions à prendre te seront toujours signalées.", { nom }));
      }],
    ];
    const cacher = [masque ? "oeil" : "masquer", masque ? t("menu.remettre_liste", "Remettre dans la liste") : t("menu.masquer_liste", "Masquer de la liste"), async () => {
      if (!masque && f?.non_lus) await poster(`${chemin(fil)}/lu`, { id: f.dernier.id });
      await ranger(fil, "masques", !masque);
      if (!masque) toast(t("menu.toast_masque", "{nom} est masqué, et reviendra au prochain message. Pour le revoir : « Masqués », en bas de la liste.", { nom }));
    }];
    if (type === "salon") return [liste, [
      auFeu ? ["bulle", t("menu.ouvrir_conversation", "Ouvrir la conversation"), () => { location.hash = `#/fil/${encodeURIComponent(fil)}`; }]
        : ["tache", t("menu.voir_etabli", "Voir l'équipe à l'établi"), () => { location.hash = `#/projet/${encodeURIComponent(fil)}`; }],
      ["personne", t("menu.voir_membres", "Voir les membres"), () => o.ouvrirInfos(fil)]], [cacher]];
    if (type === "tache") {
      const n = fil.slice(6);
      return [liste, [["tache", t("menu.ouvrir_fiche_tache", "Ouvrir la fiche de la tâche"), () => { location.hash = `#/tache/${n}`; }],
        f.statut === "bloquee" && ["lecture", t("menu.relancer_tache", "Relancer la tâche"), () => o.action("relancer", { n })]],
      [cacher, ["corbeille", t("menu.annuler_tache", "Annuler la tâche"), () => o.action("annuler-tache", { n }), "danger"]]];
    }
    const id = a.id, actif = a.etat === "actif";
    return [liste,
      [["palette", t("menu.personnaliser_avatar", "Personnaliser l'avatar"), () => o.editerAvatar(id)],
        ["crayon", t("menu.renommer", "Renommer"), () => demanderNom(a, false)],
        !UNIQUES.includes(id) && ["copier", t("menu.dupliquer", "Dupliquer"), () => demanderNom(a, true)]],
      [["bulle", t("menu.creer_salon", "Créer un salon avec {nom}", { nom }), () => { location.hash = `#/nouveau-salon/${id}`; }],
        actif && ["tache", t("menu.confier_tache", "Lui confier une tâche"), () => { location.hash = `#/nouvelle-tache/${id}`; }],
        ["horloge", t("menu.creer_routine", "Lui créer une routine"), () => { location.hash = `#/nouvelle-routine/${id}`; }]],
      [["document", t("menu.voir_fiche", "Voir sa fiche"), () => { location.hash = `#/agent/${id}`; }],
        ["memoire", t("menu.voir_memoire", "Voir ce qu'il sait"), () => { location.hash = `#/memoire/${id}`; }]],
      [[actif ? "pause" : "lecture", actif ? t("menu.mettre_en_pause", "Mettre en pause") : t("menu.remettre_au_travail", "Remettre au travail"), async () => {
        await poster(`/api/agents/${encodeURIComponent(id)}/etat`, { etat: actif ? "pause" : "actif" });
        await chargerAgents(); await chargerFils();
        if (location.hash === `#/agent/${id}`) router();
        toast(actif ? t("menu.toast_pause", "{nom} est en pause : tes messages l'attendront.", { nom }) : t("menu.toast_reprise", "{nom} reprend le travail.", { nom }));
      }], cacher]];
  }

  // --- renommer, dupliquer ------------------------------------------------------------------------------

  function demanderNom(a, copie) {
    modale(`<h3 style="margin-top:0">${copie ? t("menu.dupliquer_titre", "Dupliquer {nom}", { nom: esc(a.nom) }) : t("menu.renommer_titre", "Renommer {nom}", { nom: esc(a.nom) })}</h3>
      <p class="doux" style="margin-top:0">${copie ? t("menu.dupliquer_aide", "Le même métier, avec un autre nom et un autre avatar. Sa mémoire, ses comptes et ses permissions ne sont pas copiés.")
        : t("menu.renommer_aide", "Ses conversations et sa mémoire ne changent pas.")}</p>
      <form id="form-nom"><label for="nom-agent">${copie ? t("menu.nom_nouvel_agent", "Nom du nouvel agent") : t("menu.nouveau_nom", "Nouveau nom")}</label>
        <input type="text" id="nom-agent" maxlength="30" required autocomplete="off" value="${copie ? "" : esc(a.nom)}">
        <div class="actions"><button class="bouton principal">${copie ? t("menu.dupliquer", "Dupliquer") : t("menu.renommer", "Renommer")}</button></div></form>`);
    const champ = document.querySelector("#nom-agent");
    champ.focus(); champ.select();
    document.querySelector("#form-nom").addEventListener("submit", async (e) => {
      e.preventDefault();
      const bouton = e.target.querySelector("button");
      bouton.disabled = true;
      try {
        const r = await poster(`/api/agents/${encodeURIComponent(a.id)}/${copie ? "dupliquer" : "nom"}`, { nom: champ.value });
        document.querySelector("#modale").close();
        await chargerAgents(); await chargerFils();
        if (copie) location.hash = `#/fil/${encodeURIComponent(r.fil)}`;
        else if (!document.querySelector("#texte")?.value && !document.querySelector("#vue form.carte")) router();      // sans effacer un texte commencé
        toast(copie ? t("menu.toast_nouvel_agent", "Nouvel agent dans l'équipe.") : t("menu.toast_renomme", "Il s'appelle maintenant {nom}.", { nom: r.nom }));
      } catch (er) { erreur(er); bouton.disabled = false; }
    });
  }

  // --- la fenêtre du menu ---------------------------------------------------------------------------------

  function fermer(rendre = false) {
    if (!boite) return;
    boite.remove(); boite = null;
    if (rendre) retourFocus?.isConnected && retourFocus.focus();
  }

  function ouvrir(cible, x, y, clavier) {
    fermer();
    const fil = cible.dataset.fil || `prive:${cible.dataset.agent}`;
    const g = groupes(fil, cible.matches(".autour")).map((l) => l.filter(Boolean)).filter((l) => l.length);
    if (!g.length) return;
    retourFocus = cible;
    const gestes = g.flat(), agent = fil.startsWith("prive:") ? E.agents[fil.slice(6)] : null;
    const nom = agent ? agent.nom : o.nomFil(E.fils.find((f) => f.id === fil));
    boite = document.createElement("div");
    boite.className = "menu-liste-fond";
    let i = 0;
    boite.innerHTML = `<div class="menu-liste" role="menu" tabindex="-1" aria-label="${esc(nom)}">
      <div class="menu-tete">${agent ? av(`agent:${agent.id}`, 34) : ""}<b>${esc(nom)}</b></div>
      ${g.map((l) => `<div class="menu-groupe" role="group">${l.map(([icone, libelle, , genre]) =>
        `<button type="button" role="menuitem" tabindex="-1" class="${genre || ""}" data-i="${i++}">${ico(icone, 18)}<span>${esc(libelle)}</span></button>`).join("")}</div>`).join("")}</div>`;
    document.body.append(boite);
    const m = boite.firstElementChild;
    if (!matchMedia("(max-width: 799px)").matches) {      // téléphone : le menu monte du bas (app.css)
      m.style.left = Math.max(8, Math.min(x, innerWidth - m.offsetWidth - 8)) + "px";
      m.style.top = Math.max(8, Math.min(y, innerHeight - m.offsetHeight - 8)) + "px";
    }
    (clavier ? m.querySelector("button") : m).focus({ preventScroll: true });
    const quitter = (e) => { if (!m.contains(e.target)) { e.preventDefault(); fermer(); } };
    boite.addEventListener("click", (e) => {
      const b = e.target.closest("[data-i]");
      if (!b) return quitter(e);
      fermer(true);
      Promise.resolve().then(gestes[b.dataset.i][2]).catch(erreur);
    });
    boite.addEventListener("contextmenu", (e) => { e.preventDefault(); quitter(e); });
    boite.addEventListener("keydown", (e) => {
      const tous = [...m.querySelectorAll("button")], ici = tous.indexOf(document.activeElement);
      const vers = { ArrowDown: ici + 1, ArrowUp: ici < 0 ? tous.length - 1 : ici - 1, Home: 0, End: tous.length - 1 }[e.key];
      if (vers !== undefined) tous[(vers + tous.length) % tous.length].focus();
      else if (e.key === "Escape" || e.key === "Tab") fermer(true);
      else return;
      e.preventDefault(); e.stopPropagation();
    });
  }

  document.addEventListener("contextmenu", (e) => {
    const c = e.target.closest?.(CIBLES);
    if (!c) return;
    e.preventDefault();
    clearTimeout(appui);
    if (boite) return;                      // l'appui long l'a déjà ouvert
    const r = c.getBoundingClientRect(), clavier = e.button !== 2 && !e.pointerType;
    ouvrir(c, clavier ? r.left + 24 : e.clientX, clavier ? r.top + 24 : e.clientY, clavier);
  });

  // Appui long : Safari sur iPhone n'envoie pas « contextmenu ».
  let appui = null, depart = null, ouvertA = 0;
  document.addEventListener("touchstart", (e) => {
    clearTimeout(appui);
    const c = e.touches.length === 1 && e.target.closest?.(CIBLES);
    if (!c) return;
    depart = [e.touches[0].clientX, e.touches[0].clientY];
    appui = setTimeout(() => { if (!boite) { ouvertA = Date.now(); ouvrir(c, ...depart, false); } }, APPUI_MS);
  }, { passive: true });
  document.addEventListener("touchmove", (e) => {
    if (depart && Math.hypot(e.touches[0].clientX - depart[0], e.touches[0].clientY - depart[1]) > 10) clearTimeout(appui);
  }, { passive: true });
  for (const fin of ["touchend", "touchcancel"]) document.addEventListener(fin, (e) => {
    clearTimeout(appui);
    if (ouvertA && e.cancelable) e.preventDefault();      // lever le doigt n'ouvre pas la conversation, ni ne referme le menu
    ouvertA = 0;
  }, { passive: false });

  addEventListener("resize", () => fermer());
  addEventListener("hashchange", () => fermer());

  // --- la liste : épinglés d'abord, masqués à part ---------------------------------------------------------

  const epinglesDabord = (l, fil) => [...l].sort((a, b) => est("epingles", fil(b)) - est("epingles", fil(a)));
  // Un masqué revient de lui-même s'il a écrit ou s'il attend une décision : rien ne se perd.
  const cache = (fil) => est("masques", fil) && !E.fils.find((f) => f.id === fil)?.non_lus
    && !(fil.startsWith("prive:") && o.etatDe(fil.slice(6)) === "attend");
  const marques = (fil) => (est("muets", fil) ? ico("muet", 12) : "") + (est("epingles", fil) ? ico("epingle", 12) : "");
  const ligneMasques = (fils) => {
    const n = fils.filter(cache).length;
    return n ? `<button type="button" class="ligne-masques" data-action="voir-masques" aria-expanded="${!!E.voirMasques}">${ico(E.voirMasques ? "oeil" : "masquer", 14)} ${
      E.voirMasques ? t("menu.cacher_masques", "Cacher les masqués") : t("menu.masques", "Masqués ({n})", { n })}</button>` : "";
  };

  return { epinglesDabord, cache, marques, ligneMasques, fermer };
}
