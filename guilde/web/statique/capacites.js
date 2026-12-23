import { t, langueLocale } from "./i18n.js";
// Vue globale #/capacites et section « Ses capacités » dans la fiche d'un agent.

const ICONES_FAMILLE = {
  fichiers: "document",
  mail: "enveloppe",
  navigateur: "globe",
  systeme: "engrenage",
  bureau: "ordinateur",
  telephone: "telephone",
  code: "puce",
  applications: "boite",
  "3d": "imprimante",
  relecture: "oeil",
  forgeron: "etincelle",
  memoire: "memoire",
  equipe: "personne",
  aide: "diplome",
};

const normaliser = (s) => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();

export function capacites({ E, api, esc, ico, av, toast, erreur, titre, chargerAgents }) {
  const $ = (s, r = document) => r.querySelector(s);

  let donnees = null;
  let filtre = "toutes";
  let recherche = "";
  let familleOuverte = null;
  let detailsOuvert = false;
  let agentActif = null;
  let majTimer = null;
  const enCours = new Set();

  const listeAgents = () => Object.values(E.agents).sort((a, b) => (a.nom || a.id).localeCompare(b.nom || b.id, langueLocale()));

  const iconede = (famId, taille = 20) => ico(ICONES_FAMILLE[famId] || "etincelle", taille);

  const compterOutilsAgent = (fam, agentId) => {
    const outils = fam.outils || [];
    let actifs = 0;
    for (const o of outils) if ((o.agents || []).includes(agentId)) actifs++;
    return { actifs, total: outils.length };
  };

  const texteActions = (n) => (n > 1 ? t("cap.action_plus", "{n} actions", { n }) : t("cap.action_un", "{n} action", { n }));
  const libelleDetails = (n) => (n > 1 ? t("cap.voir_actions", "Voir les {n} actions incluses", { n }) : t("cap.voir_action", "Voir l'action incluse"));

  async function charger({ forcerAgents = false } = {}) {
    const [res] = await Promise.all([
      api("/api/capacites"),
      forcerAgents || !Object.keys(E.agents).length ? chargerAgents() : Promise.resolve(),
    ]);
    donnees = res;
    return res;
  }

  function famillesFiltrees() {
    const toutes = donnees?.familles || [];
    const q = normaliser(recherche);
    return toutes.filter((f) => {
      if (filtre === "attribuables" && f.toujours_active) return false;
      if (filtre === "toujours" && !f.toujours_active) return false;
      if (!q) return true;
      if (normaliser(f.nom).includes(q) || normaliser(f.resume).includes(q)) return true;
      return (f.outils || []).some((o) => normaliser(o.nom).includes(q) || normaliser(o.resume).includes(q));
    });
  }

  function badgesHtml(f) {
    let h = "";
    if (f.toujours_active) h += `<span class="cap-badge cap-badge-fixe">${esc(t("cap.toujours_actif", "Toujours actif"))}</span>`;
    if (f.sensible) h += `<span class="cap-badge cap-badge-sensible">${esc(t("cap.validation_demandee", "Validation demandée"))}</span>`;
    return h;
  }

  function avatarsFamilleHtml(f) {
    const ids = (f.agents || []).filter((id) => E.agents[id]);
    if (!ids.length) {
      const partiels = listeAgents().filter((a) => compterOutilsAgent(f, a.id).actifs > 0);
      if (partiels.length) {
        const visibles = partiels.slice(0, 5);
        const reste = partiels.length - visibles.length;
        return `<div class="cap-avatars" aria-label="${esc(t("cap.activee_partiellement", "Activée partiellement"))}">
          ${visibles.map((a) => `<span class="cap-av cap-av-partiel" title="${esc(t("cap.nom_partiel", "{nom} (partiel)", { nom: a.nom }))}">${av("agent:" + a.id, 28)}</span>`).join("")}
          ${reste > 0 ? `<span class="cap-av-plus">+${reste}</span>` : ""}
          <span class="cap-partiel-txt">${esc(t("cap.partiel", "Partiel"))}</span></div>`;
      }
      return `<span class="cap-aucun">${esc(t("cap.aucun_agent", "Aucun agent"))}</span>`;
    }
    const visibles = ids.slice(0, 6);
    const reste = ids.length - visibles.length;
    return `<div class="cap-avatars" aria-label="${ids.length} agent${ids.length > 1 ? "s" : ""}">
      ${visibles.map((id) => `<span class="cap-av" title="${esc(E.agents[id]?.nom || id)}">${av("agent:" + id, 28)}</span>`).join("")}
      ${reste > 0 ? `<span class="cap-av-plus">+${reste}</span>` : ""}</div>`;
  }

  function carteFamilleHtml(f) {
    const nb = (f.outils || []).length;
    return `<button type="button" class="cap-carte verre${f.toujours_active ? " cap-carte-fixe" : ""}" data-cap-ouvrir="${esc(f.id)}">
      <div class="cap-carte-tete">
        <span class="cap-ico">${iconede(f.id, 20)}</span>
        <div class="cap-carte-titres">
          <div class="cap-carte-ligne-nom">
            <strong class="cap-nom">${esc(f.nom)}</strong>
            <div class="cap-badges">${badgesHtml(f)}</div>
          </div>
          <p class="cap-resume">${esc(f.resume)}</p>
        </div>
      </div>
      <div class="cap-pied">
        ${avatarsFamilleHtml(f)}
        <span class="cap-meta">${texteActions(nb)} ${ico("chevron", 15)}</span>
      </div>
    </button>`;
  }

  function rendreGrille() {
    const zone = $("#cap-grille");
    if (!zone || !donnees) return;
    const liste = famillesFiltrees();
    if (!liste.length) {
      zone.innerHTML = `<div class="etat-vide cap-vide">${ico("etincelle", 34)}<b>${esc(t("cap.vide_titre", "Aucune capacité trouvée"))}</b><span>${esc(t("cap.vide_texte", "Essaie un autre mot-clé ou affiche toutes les capacités."))}</span></div>`;
      return;
    }
    zone.innerHTML = liste.map(carteFamilleHtml).join("");
  }

  function rendreModale() {
    const dlg = $("#modale");
    const corps = $("#modale-corps");
    if (!dlg || !corps || !familleOuverte || !donnees) return;
    const fam = (donnees.familles || []).find((f) => f.id === familleOuverte);
    if (!fam) { dlg.close(); return; }

    const agents = listeAgents();
    const actifsSet = new Set(fam.agents || []);
    const nbOutils = (fam.outils || []).length;

    const lignesAgents = agents.map((a) => {
      const actif = fam.toujours_active || actifsSet.has(a.id);
      const { actifs: nbPartiel, total } = compterOutilsAgent(fam, a.id);
      const estPartiel = !fam.toujours_active && !actif && nbPartiel > 0;
      const cle = `fam:${fam.id}:${a.id}`;
      const occupe = enCours.has(cle);
      return `<div class="cap-ligne-agent">
        <div class="cap-agent-id">
          ${av("agent:" + a.id, 38)}
          <div class="cap-agent-txt">
            <b>${esc(a.nom)}</b>
            <small>${estPartiel ? `<span class="cap-partiel-pill">${esc(t("cap.partiel_sur", "{nb} sur {total} actions", { nb: nbPartiel, total }))}</span>` : esc((a.role && t("app.role." + a.role, a.role)) || a.specialite || "")}</small>
          </div>
        </div>
        <div class="cap-agent-cmd">
          ${fam.toujours_active
            ? `<span class="cap-verrou-txt">${esc(t("cap.inclus", "Inclus"))}</span>
               <button type="button" class="interrupteur oui cap-verrou" role="switch" aria-checked="true" aria-disabled="true" disabled aria-label="${esc(t("cap.inclus_pour", "{nom} inclus pour {agent}", { nom: fam.nom, agent: a.nom }))}"></button>`
            : `<button type="button" class="interrupteur${actif ? " oui" : ""}" role="switch" aria-checked="${actif ? "true" : "false"}"
                 data-cap-toggle-fam="${esc(fam.id)}" data-agent="${esc(a.id)}" ${occupe ? "disabled" : ""}
                 aria-label="${esc(actif ? t("cap.retirer_pour", "Retirer {nom} pour {agent}", { nom: fam.nom, agent: a.nom }) : t("cap.activer_pour", "Activer {nom} pour {agent}", { nom: fam.nom, agent: a.nom }))}"></button>`}
        </div>
      </div>`;
    }).join("");

    const lignesOutils = (fam.outils || []).map((o) => {
      const oSet = new Set(o.agents || []);
      return `<div class="cap-outil">
        <div class="cap-outil-tete">
          <div>
            <div class="cap-outil-nom"><b>${esc(o.nom)}</b>${o.sensible ? `<span class="cap-badge cap-badge-sensible">${esc(t("cap.validation_demandee", "Validation demandée"))}</span>` : ""}</div>
            <p class="cap-outil-resume">${esc(o.resume)}</p>
          </div>
        </div>
        <div class="cap-outil-agents">
          ${agents.map((a) => {
            const on = fam.toujours_active || oSet.has(a.id);
            const cle = `outil:${o.id}:${a.id}`;
            const occupe = enCours.has(cle);
            return `<button type="button" class="cap-puce-agent${on ? " actif" : ""}${fam.toujours_active ? " cap-verrou" : ""}"
              role="switch" aria-checked="${on ? "true" : "false"}"
              ${fam.toujours_active ? 'disabled aria-disabled="true"' : `data-cap-toggle-outil="${esc(o.id)}" data-agent="${esc(a.id)}" ${occupe ? "disabled" : ""}`}
              title="${esc(a.nom)} · ${esc(on ? t("cap.active_court", "activé") : t("cap.desactive_court", "désactivé"))}">
              ${av("agent:" + a.id, 22)}<span>${esc(a.nom)}</span><i class="cap-puce-etat" aria-hidden="true"></i>
            </button>`;
          }).join("")}
        </div>
      </div>`;
    }).join("");

    const scrollAvant = corps.scrollTop;
    dlg.classList.add("large", "cap-modale");
    corps.innerHTML = `<div class="cap-tiroir">
      <div class="entete-modale cap-tiroir-tete">
        <div class="cap-tiroir-titre">
          <span class="cap-ico grand">${iconede(fam.id, 22)}</span>
          <div>
            <div class="cap-carte-ligne-nom">
              <h3>${esc(fam.nom)}</h3>
              <div class="cap-badges">${badgesHtml(fam)}</div>
            </div>
            <p class="cap-tiroir-resume">${esc(fam.resume)}</p>
          </div>
        </div>
        <button type="button" class="rond verre" data-action="fermer" aria-label="${esc(t("rc.fermer", "Fermer"))}">${ico("croix", 18)}</button>
      </div>
      ${fam.toujours_active ? `<div class="cap-bandeau-fixe">${ico("coche", 16)}<span>${esc(t("cap.bandeau_fixe", "Inclus pour toute l'équipe — ces capacités restent disponibles pour chaque agent."))}</span></div>` : ""}
      <section class="cap-bloc">
        <h4 class="cap-bloc-titre">${esc(t("cap.qui_a", "Qui a cette capacité ?"))}</h4>
        ${agents.length
          ? `<div class="groupe-reglages verre cap-liste-agents">${lignesAgents}</div>`
          : `<p class="doux">${esc(t("cap.aucun_agent_installe", "Aucun agent n'est encore installé."))}</p>`}
      </section>
      <details class="cap-details" id="cap-details-outils"${detailsOuvert ? " open" : ""}>
        <summary>${libelleDetails(nbOutils)}</summary>
        <div class="cap-outils-liste">${lignesOutils}</div>
      </details>
    </div>`;

    const det = $("#cap-details-outils", corps);
    det?.addEventListener("toggle", () => { detailsOuvert = det.open; });

    corps.querySelectorAll("[data-cap-toggle-fam]").forEach((btn) => {
      btn.addEventListener("click", () => basculerFamilleGlobale(btn.dataset.capToggleFam, btn.dataset.agent, btn.getAttribute("aria-checked") !== "true"));
    });
    corps.querySelectorAll("[data-cap-toggle-outil]").forEach((btn) => {
      btn.addEventListener("click", () => basculerOutilGlobal(btn.dataset.capToggleOutil, btn.dataset.agent, btn.getAttribute("aria-checked") !== "true"));
    });

    if (!dlg.open) dlg.showModal();
    corps.scrollTop = scrollAvant;
  }

  function ouvrirFamille(famId) {
    familleOuverte = famId;
    detailsOuvert = false;
    rendreModale();
  }

  async function basculerFamilleGlobale(famId, agentId, activer) {
    const cle = `fam:${famId}:${agentId}`;
    if (enCours.has(cle)) return;
    enCours.add(cle);
    rendreModale();
    try {
      const corps = activer ? { famille: famId, ajouter: [agentId] } : { famille: famId, retirer: [agentId] };
      await api("/api/capacites/attribuer", { methode: "POST", corps });
      await charger();
    } catch (e) {
      erreur(e);
    } finally {
      enCours.delete(cle);
      rendreGrille();
      rendreModale();
    }
  }

  async function basculerOutilGlobal(outilId, agentId, activer) {
    const cle = `outil:${outilId}:${agentId}`;
    if (enCours.has(cle)) return;
    enCours.add(cle);
    rendreModale();
    try {
      const corps = activer ? { outil: outilId, ajouter: [agentId] } : { outil: outilId, retirer: [agentId] };
      await api("/api/capacites/attribuer", { methode: "POST", corps });
      await charger();
    } catch (e) {
      erreur(e);
    } finally {
      enCours.delete(cle);
      rendreGrille();
      rendreModale();
    }
  }

  async function vue() {
    agentActif = null;
    titre(t("cap.titre", "Capacités"));
    await charger({ forcerAgents: true });
    const v = $("#vue");
    if (!v) return;
    v.innerHTML = `<div class="page large cap-page">
      <header class="cap-entete">
        <div>
          <h2 class="cap-titre">${esc(t("cap.titre", "Capacités"))}</h2>
          <p class="cap-sous">${esc(t("cap.sous", "Choisis ce que chaque agent peut faire sur ton PC et tes outils."))}</p>
        </div>
      </header>
      <div class="cap-barre">
        <div class="cap-recherche">
          <input type="search" id="cap-recherche" placeholder="${esc(t("cap.rechercher_placeholder", "Rechercher une capacité ou une action…"))}" value="${esc(recherche)}" autocomplete="off" aria-label="${esc(t("cap.rechercher_aria", "Rechercher une capacité"))}">
        </div>
        <div class="cap-filtres" role="group" aria-label="${esc(t("cap.filtrer_aria", "Filtrer les capacités"))}">
          <button type="button" class="cap-filtre${filtre === "toutes" ? " actif" : ""}" data-cap-filtre="toutes">${esc(t("cap.filtre.toutes", "Toutes"))}</button>
          <button type="button" class="cap-filtre${filtre === "attribuables" ? " actif" : ""}" data-cap-filtre="attribuables">${esc(t("cap.filtre.attribuables", "À activer"))}</button>
          <button type="button" class="cap-filtre${filtre === "toujours" ? " actif" : ""}" data-cap-filtre="toujours">${esc(t("cap.filtre.toujours", "Toujours actives"))}</button>
        </div>
      </div>
      <div id="cap-grille" class="cap-grille"></div>
    </div>`;

    rendreGrille();

    const champ = $("#cap-recherche", v);
    champ?.addEventListener("input", () => {
      recherche = champ.value;
      rendreGrille();
    });

    v.querySelectorAll("[data-cap-filtre]").forEach((btn) => {
      btn.addEventListener("click", () => {
        filtre = btn.dataset.capFiltre;
        v.querySelectorAll("[data-cap-filtre]").forEach((b) => b.classList.toggle("actif", b === btn));
        rendreGrille();
      });
    });

    $("#cap-grille", v)?.addEventListener("click", (ev) => {
      const carte = ev.target.closest("[data-cap-ouvrir]");
      if (carte) ouvrirFamille(carte.dataset.capOuvrir);
    });
  }

  // --- Surface 2 : Section « Ses capacités » dans la fiche d'un agent ---

  function rendreSectionAgent(agentId, conteneur) {
    if (!conteneur || !donnees) return;
    const familles = donnees.familles || [];
    const attribuables = familles.filter((f) => !f.toujours_active);
    const fixes = familles.filter((f) => f.toujours_active);

    const lignesAttribuables = attribuables.map((f) => {
      const actif = (f.agents || []).includes(agentId);
      const { actifs: nbPartiel, total } = compterOutilsAgent(f, agentId);
      const estPartiel = !actif && nbPartiel > 0;
      const cle = `agent:${agentId}:${f.id}`;
      const occupe = enCours.has(cle);
      return `<div class="rangee cap-agent-ligne">
        <span class="cap-ico petit">${iconede(f.id, 18)}</span>
        <div class="grandit">
          <div class="cap-agent-ligne-nom">
            <b>${esc(f.nom)}</b>
            ${f.sensible ? `<span class="cap-badge cap-badge-sensible">${esc(t("cap.validation_demandee", "Validation demandée"))}</span>` : ""}
            ${estPartiel ? `<span class="cap-partiel-pill">${esc(t("cap.partiel_sur", "{nb} sur {total} actions", { nb: nbPartiel, total }))}</span>` : ""}
          </div>
          <small>${esc(f.resume)}</small>
        </div>
        <div class="cap-agent-actions">
          ${estPartiel ? `<button type="button" class="bouton petit" data-cap-tout-activer="${esc(f.id)}" ${occupe ? "disabled" : ""}>${esc(t("cap.tout_activer", "Tout activer"))}</button>` : ""}
          <button type="button" class="interrupteur${actif ? " oui" : ""}" role="switch" aria-checked="${actif ? "true" : "false"}"
            data-cap-agent-fam="${esc(f.id)}" ${occupe ? "disabled" : ""}
            aria-label="${esc(actif ? t("cap.retirer_nom", "Retirer {nom}", { nom: f.nom }) : t("cap.activer_nom", "Activer {nom}", { nom: f.nom }))}"></button>
        </div>
      </div>`;
    }).join("");

    const lignesFixes = fixes.map((f) => `<div class="rangee cap-agent-ligne cap-agent-fixe">
      <span class="cap-ico petit">${iconede(f.id, 18)}</span>
      <div class="grandit">
        <div class="cap-agent-ligne-nom">
          <b>${esc(f.nom)}</b>
          <span class="cap-badge cap-badge-fixe">${esc(t("cap.toujours_actif", "Toujours actif"))}</span>
        </div>
        <small>${esc(f.resume)}</small>
      </div>
      <button type="button" class="interrupteur oui cap-verrou" role="switch" aria-checked="true" aria-disabled="true" disabled aria-label="${esc(t("cap.nom_toujours_actif", "{nom} toujours actif", { nom: f.nom }))}"></button>
    </div>`).join("");

    conteneur.innerHTML = `<div class="cap-section-tete">
        <h2>${esc(t("cap.ses_capacites", "Ses capacités"))}</h2>
        <a class="cap-lien-tout" href="#/capacites">${esc(t("cap.tout_gerer", "Tout gérer"))} ${ico("chevron", 14)}</a>
      </div>
      <div class="groupe-reglages verre cap-agent-liste">${lignesAttribuables}</div>
      <h3 class="cap-sous-titre">${esc(t("cap.toujours_actives", "Toujours actives"))}</h3>
      <div class="groupe-reglages verre cap-agent-fixes">${lignesFixes}</div>`;

    conteneur.querySelectorAll("[data-cap-agent-fam]").forEach((btn) => {
      btn.addEventListener("click", () => basculerFamilleAgent(agentId, btn.dataset.capAgentFam, btn.getAttribute("aria-checked") !== "true", conteneur));
    });
    conteneur.querySelectorAll("[data-cap-tout-activer]").forEach((btn) => {
      btn.addEventListener("click", () => basculerFamilleAgent(agentId, btn.dataset.capToutActiver, true, conteneur));
    });
  }

  async function basculerFamilleAgent(agentId, famId, activer, conteneur) {
    const cle = `agent:${agentId}:${famId}`;
    if (enCours.has(cle)) return;
    enCours.add(cle);
    rendreSectionAgent(agentId, conteneur);
    try {
      const corps = activer ? { ajouter: [famId] } : { retirer: [famId] };
      await api(`/api/agents/${encodeURIComponent(agentId)}/capacites`, { methode: "PATCH", corps });
      await charger();
    } catch (e) {
      erreur(e);
    } finally {
      enCours.delete(cle);
      if (document.body.contains(conteneur)) rendreSectionAgent(agentId, conteneur);
    }
  }

  async function sectionAgent(agentId, conteneur) {
    if (!conteneur) return;
    agentActif = agentId;
    conteneur.innerHTML = `<div class="cap-section-tete"><h2>${esc(t("cap.ses_capacites", "Ses capacités"))}</h2></div><div class="carte"><p class="doux" style="margin:0">${esc(t("commun.chargement", "Chargement…"))}</p></div>`;
    try {
      await charger();
      if (document.body.contains(conteneur)) rendreSectionAgent(agentId, conteneur);
    } catch (e) {
      if (document.body.contains(conteneur)) conteneur.innerHTML = `<div class="cap-section-tete"><h2>${esc(t("cap.ses_capacites", "Ses capacités"))}</h2></div><div class="carte"><p class="doux" style="margin:0">${esc(t("cap.erreur_chargement", "Impossible de charger les capacités."))}</p></div>`;
      erreur(e);
    }
  }

  function surEtat() {
    const surPageCap = location.hash === "#/capacites" && !!$("#cap-grille");
    const contAgent = $("#agent-capacites");
    if (!surPageCap && !contAgent) return;
    if (enCours.size) return;
    clearTimeout(majTimer);
    majTimer = setTimeout(async () => {
      if (enCours.size) return;
      try {
        const avant = JSON.stringify(donnees);
        await charger();
        if (JSON.stringify(donnees) === avant) return;
        if (location.hash === "#/capacites" && $("#cap-grille")) {
          rendreGrille();
          if (familleOuverte && $("#modale")?.open) rendreModale();
        }
        const c = $("#agent-capacites");
        if (c && agentActif && c.dataset.agent === agentActif) rendreSectionAgent(agentActif, c);
      } catch {
        // Rafraîchissement discret en arrière-plan : ne pas déranger.
      }
    }, 120);
  }

  function fermer() {
    familleOuverte = null;
    detailsOuvert = false;
    $("#modale")?.classList.remove("cap-modale");
  }

  // Nettoyer l'état de la modale dès sa fermeture (Échap, bouton Fermer, clic dehors).
  $("#modale")?.addEventListener("close", () => {
    if (familleOuverte) fermer();
  });

  return { vue, sectionAgent, surEtat, fermer };
}
