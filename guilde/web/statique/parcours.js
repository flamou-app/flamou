// Premier lancement, « Créer un agent » et page Connexions. app.js prête ses outils (o) et reçoit vues et actions.
import { avatar } from "/s/avatars.js";
import { ico } from "/s/icones.js";
import { t, trad, definirLangue, langueActuelle, NOMS_LANGUES, unites } from "/s/i18n.js";

const $ = (s, r = document) => r.querySelector(s);
const etapes = (n) => `<div class="pas-points">${[t("nav.toi", "Toi"), t("parcours.etape.ia", "Ton IA"), t("parcours.x.ton_premier_agent", "Ton premier agent")].map((t, i) => `<span class="${i + 1 === n ? "ici" : i + 1 < n ? "fait" : ""}"${i + 1 === n ? ' aria-current="step"' : ""}>
  <i>${i + 1 < n ? ico("coche", 12) : i + 1}</i><b>${t}</b></span>`).join("")}</div>`;
const ICONES = { mail: "enveloppe", agenda: "calendrier", service: "fil", programme: "puce", navigateur: "globe" };
const pour = { mail: t("parcours.x.une_boite_mail", "une boîte mail"), agenda: t("parcours.agenda.ton_agenda", "ton agenda Google"), navigateur: t("parcours.x.ton_navigateur_chrome", "ton navigateur Chrome") };
const adresseSure = (u) => /^https:\/\/|^http:\/\/(127\.0\.0\.1|localhost)[:/]/.test(u || "");      // jamais « javascript: » venu d'un service

export function parcours(o) {
  const { E, api, esc, toast, erreur, av, modale, titre } = o;
  const P = {
    etat: null, etape: "toi", question: null, conseil: null, resume: null,
    etalon: null, choix: null, apercu: false, modeles: [],
    dl: null, dlHistorique: {}, dlPretTimer: null, dlPretNom: "", dlEtaitActif: false,
    minuteurIA: null, minuteurEtalon: null, repliqueTimer: null, enCoursEtalon: false,
  };
  const C = { aide: null, service: null, minuteur: null, etat: null };
  const flammeCamp = import("/s/flamme.js").catch(() => null);

  // --- premier lancement (parcours guidé sans IA) -------------------------------------

  const ORDRE_ETAPES = ["toi", "ia", "voix", "controle", "barre", "demarrage", "raccourci", "mises_a_jour", "telephone", "etalonnage", "agent"];
  // Celles que le serveur pose sur ce PC (une copie de développement ne se met pas à jour).
  const ordreEtapes = () => P.etat?.etapes?.map((e) => e.id) || ORDRE_ETAPES;
  const NOMS_ETAPES = {
    toi: t("nav.toi", "Toi"), ia: t("parcours.etape.ia", "Ton IA"), voix: "Voix", controle: "Contrôle",
    barre: "Barre rapide", demarrage: "Démarrage", raccourci: "Raccourci", mises_a_jour: "Mises à jour", telephone: "Téléphone", etalonnage: "Vitesse", agent: "Premier agent",
  };
  const TITRES_ETAPES = {
    toi: "Faisons connaissance",
    ia: "Choisis ton moteur d'IA",
    voix: "Parler au micro",
    controle: "Autonomie sur ton PC",
    barre: "Flamou, partout sur ton PC",
    demarrage: "Démarrage automatique",
    raccourci: "Une icône sur ton bureau",
    mises_a_jour: "Être prévenu des nouveautés",
    telephone: "Piloter depuis ton téléphone",
    etalonnage: "Vérifier la vitesse",
    agent: "Ton premier agent",
  };

  const CLE_BROUILLON = "flamou.brouillon-toi";       // ce qui est déjà écrit à l'étape « toi », gardé quand la langue change
  const lireBrouillon = () => { try { return JSON.parse(sessionStorage.getItem(CLE_BROUILLON) || "null"); } catch { return null; } };
  const garderBrouillon = (b) => { try { b ? sessionStorage.setItem(CLE_BROUILLON, JSON.stringify(b)) : sessionStorage.removeItem(CLE_BROUILLON); } catch { /* stockage indisponible */ } };
  // Le menu English / Français de la première étape. L'anglais est la langue de départ.
  function selecteurLangueHtml() {
    return `<label class="pp-langue" for="pp-langue"><span class="pp-langue-ico" aria-hidden="true">${ico("globe", 15)}</span><select id="pp-langue" class="pp-langue-select" aria-label="${esc(t("langue.titre", "Langue de l'interface"))}">${
      ["en", "fr"].map((code) => `<option value="${code}"${langueActuelle() === code ? " selected" : ""}>${esc(NOMS_LANGUES[code])}</option>`).join("")}</select></label>`;
  }

  const boite = () => $("#premier");
  const enPremier = () => !boite().hidden;
  const estCalme = () => document.body.classList.contains("moins-animations") || matchMedia("(prefers-reduced-motion: reduce)").matches;

  function arreterMinuteursPremier() {
    clearInterval(P.minuteurIA); P.minuteurIA = null;
    clearInterval(P.minuteurEtalon); P.minuteurEtalon = null;
    clearTimeout(P.repliqueTimer); P.repliqueTimer = null;
    clearTimeout(P.dlPretTimer); P.dlPretTimer = null;
  }

  // Galets avant du foyer (identiques au campement) pour accompagner la vraie flamme o.flamme().
  const GALETS_DEVANT = '<ellipse cx="35" cy="98" rx="7.6" ry="5.2" fill="#3D3F54"/><ellipse cx="35.3" cy="96.96" rx="6.54" ry="3.85" fill="#5B5D75"/><path d="M31.81 95.3q3.19 -1.77 6.38 0" stroke="#C98A6B" stroke-width="1.1" stroke-linecap="round" fill="none"/><ellipse cx="51" cy="99.5" rx="7.2" ry="5" fill="#3D3F54"/><ellipse cx="50.98" cy="98.5" rx="6.19" ry="3.7" fill="#5B5D75"/><path d="M47.98 96.9q3.02 -1.7 6.05 0" stroke="#C98A6B" stroke-width="1.1" stroke-linecap="round" fill="none"/><ellipse cx="66" cy="98" rx="7.8" ry="5.4" fill="#3D3F54"/><ellipse cx="65.68" cy="96.92" rx="6.71" ry="4" fill="#5B5D75"/><path d="M62.72 95.19q3.28 -1.84 6.55 0" stroke="#C98A6B" stroke-width="1.1" stroke-linecap="round" fill="none"/>';

  function visuelFlamou(humeur = "accueille") {
    const svgInterne = o.flamme().replaceAll('id="f-buche"', 'id="f-buche-pas"').replaceAll("url(#f-buche)", "url(#f-buche-pas)");
    return `<div class="pp-flamou" data-humeur="${esc(humeur)}">
      <svg id="pp-flamou-svg" class="pp-flamou-svg" viewBox="12 6 76 98" width="162" height="208" role="img" aria-label="Flamou">
        ${svgInterne}${GALETS_DEVANT}
      </svg>
    </div>`;
  }

  function animerFlamouCampement(humeur = "accueille") {
    const svgEl = $("#pp-flamou-svg");
    if (!svgEl) return;
    // Jamais « ecrit » ici (l'animation CSS fl-parole fait sautiller la flamme) : pose calme du campement.
    const mapEtat = { accueille: "repos", ecoute: "repos", reflechit: "reflechit", content: "repos", attention: "attend" };
    const etatActuel = mapEtat[humeur] || "repos";
    flammeCamp.then((mod) => {
      if (!mod || !svgEl.isConnected) return;
      mod.animer(svgEl, {
        agents: () => [],
        etat: () => etatActuel,
        relief: () => null,
        calme: () => estCalme(),
        arrete: () => false,
        lueur: () => null,
      });
    });
  }

  // Apparence officielle du modèle Forgeron si l'agent n'est pas encore installé dans donnees/agents/.
  const FORGERON_OFFICIEL = {
    id: "forgeron",
    nom: t("agent.forgeron", "Forgeron"),
    role: "forgeron",
    avatar: { perso: true, forme: "hexagone", couleur: "#9AA7BD", yeux: "ovales" },
  };

  // Vrai avatar 3D du Forgeron (monté par avatars3d.js en lecture seule, avec tablier et lunettes de forge, et repli 2D propre).
  function visuelForgeron() {
    const rendu = E.agents?.forgeron
      ? av("agent:forgeron", 164)
      : avatar(FORGERON_OFFICIEL, "repos", 164);
    return `<div class="pp-forgeron-scene">
      ${rendu}
    </div>`;
  }

  function monterForgeron3D() {
    const m3d = o.relief?.();
    if (m3d) m3d.demarrer3D?.();
    else o.avec3D?.then((m) => m?.demarrer3D?.()).catch(() => {});
  }

  function formaterOctets(n) {
    if (n == null || Number.isNaN(Number(n))) return null;
    const go = Number(n) / (1024 ** 3);
    return unites(go >= 1 ? `${go.toFixed(1).replace(".0", "")} Go` : `${Math.round(Number(n) / (1024 ** 2))} Mo`);
  }

  // Descriptions claires en français naturel pour chaque modèle/choix du catalogue (petites, moyennes et grosses configs).
  function descriptionIA(c) {
    const id = String(c.id || "").toLowerCase();
    const lib = String(c.libelle || "").toLowerCase();
    const badge = String(c.badge || "").toLowerCase();
    const PAR_ID = {
      "qwen35-petit": t("parcours.x.tres_leger_et_rapide_meme", "Très léger et rapide, même sur un petit PC ou sans carte graphique. Idéal pour les tâches simples, plus limité sur les missions complexes."),
      "qwen35-moyen": t("parcours.x.rapide_et_peu_gourmand_en", "Rapide et peu gourmand en mémoire. À l'aise au quotidien pour discuter et aider sur des tâches courantes, un peu moins poussé en réflexion longue."),
      "gemma4": t("parcours.x.tres_rapide_et_raisonnable_en", "Très rapide et raisonnable en mémoire. Efficace pour les tâches rapides du quotidien, un peu moins poussé que Qwen4 sur la réflexion complexe."),
      "qwen4-leger": t("parcours.x.version_allegee_de_qwen4_pour", "Version allégée de Qwen4 pour économiser la mémoire. Bon en réflexion et fluide, un peu moins fin que les versions plus complètes."),
      "qwen4-equilibre": t("parcours.x.le_bon_compromis_entre_rapidite", "Le bon compromis entre rapidité, qualité de réflexion et mémoire. À l'aise sur la plupart des missions."),
      "qwen4-complet": t("parcours.x.tres_precis_et_fidele_sur", "Très précis et fidèle sur les missions exigeantes, au prix d'un peu plus de mémoire et d'un temps de réponse légèrement plus long."),
      "qwen4-q6": t("parcours.x.le_plus_reflechi_et_le", "Le plus réfléchi et le plus précis sur les tâches complexes, mais plus lent et plus gourmand en mémoire."),
      "multi_modeles_legers": t("parcours.x.deux_petits_modeles_legers_penses", "Deux petits modèles légers pensés pour un petit PC : démarre vite et consomme très peu de mémoire, avec des réponses plus simples."),
      "cle": t("parcours.x.rien_telecharger_sur_ton_pc", "Rien à télécharger sur ton PC : rapide et puissant même sur une petite machine, via une clé d'API externe (payant à l'usage)."),
      "reseau": t("parcours.x.branche_une_ia_deja_installee", "Branche une IA déjà installée chez toi ou sur un autre PC du réseau (Ollama, LM Studio…), sans rien télécharger ici."),
    };
    if (PAR_ID[id]) return PAR_ID[id];
    if (badge === "rapide" || badge === "léger" || lib.includes("petit") || lib.includes("léger")) {
      return t("parcours.x.tres_rapide_et_leger_en", "Très rapide et léger en mémoire. Idéal pour les tâches simples du quotidien, un peu moins poussé en réflexion.");
    }
    if (badge === "équilibré" || lib.includes("équilibré")) {
      return t("parcours.x.le_bon_compromis_entre_rapidite", "Le bon compromis entre rapidité, qualité de réflexion et mémoire. À l'aise sur la plupart des missions.");
    }
    if (lib.includes("haute précision") || lib.includes("complet")) {
      return t("parcours.x.le_plus_reflechi_et_le", "Le plus réfléchi et le plus précis sur les tâches complexes, mais plus lent et plus gourmand en mémoire.");
    }
    return c.detail || "";
  }

  function formaterVolumeDL(octets) {
    if (octets == null || Number.isNaN(Number(octets)) || Number(octets) < 0) return "";
    const n = Number(octets);
    if (n >= 1e9) return unites(`${(n / 1e9).toFixed(1).replace(".", ",")} Go`);
    return unites(`${Math.round(n / 1e6)} Mo`);
  }

  function formaterDureeRestante(secondes) {
    if (!Number.isFinite(secondes) || secondes <= 0 || secondes >= 86400) return "";
    if (secondes < 45) return t("app.x.moins_min", "moins d'1 min");
    if (secondes < 90) return "~1 min";
    if (secondes < 3600) return `~${Math.round(secondes / 60)} min`;
    const h = Math.floor(secondes / 3600);
    const m = Math.round((secondes % 3600) / 60);
    return m ? `~${h} h ${m} min` : `~${h} h`;
  }

  function enregistrerEchantillonDL(t) {
    if (!t || t.etat !== "en cours") return "";
    const cle = t.id || t.nom || "dl";
    const fait = Number(t.fait || 0);
    const total = Number(t.total || 0);
    if (!total || fait >= total) return "";
    const maintenant = Date.now();
    let hist = P.dlHistorique[cle] || [];
    if (hist.length && fait < hist[hist.length - 1].fait) hist = [];
    if (!hist.length || maintenant - hist[hist.length - 1].t >= 900) {
      hist.push({ t: maintenant, fait });
      if (hist.length > 7) hist.shift();
      P.dlHistorique[cle] = hist;
    }
    if (hist.length < 2) return "";
    const dt = (hist[hist.length - 1].t - hist[0].t) / 1000;
    const df = hist[hist.length - 1].fait - hist[0].fait;
    if (dt < 1.2 || df <= 0) return "";
    const debit = df / dt;
    if (debit < 50_000) return "";
    return formaterDureeRestante((total - fait) / debit);
  }

  function choisirTelechargementPertinent(liste) {
    const tels = Array.isArray(liste) ? liste : [];
    return tels.find((t) => t.etat === "en cours")
      || tels.find((t) => t.etat === "échec" || t.etat === "interrompu")
      || null;
  }

  function infosTelechargement() {
    const t = P.dl;
    const st = P.etat?.ia_statut || "aucune";
    const avt = Math.max(0, Math.min(1, Number(P.etat?.ia_avancement || 0)));

    if (t && t.etat === "en cours") {
      const total = Number(t.total || 0);
      const fait = Math.max(0, Number(t.fait || 0));
      const pct = total > 0 ? Math.max(0, Math.min(100, Math.round((fait / total) * 100))) : Math.round(avt * 100);
      const volume = total > 0 ? `${formaterVolumeDL(fait)} / ${formaterVolumeDL(total)}` : (fait > 0 ? formaterVolumeDL(fait) : "");
      const eta = enregistrerEchantillonDL(t);
      return { etat: "en_cours", id: t.id || "", nom: t.nom || trad("sm.modele_ia", "Modèle IA"), pct, volume, eta, erreur: "" };
    }
    if (st === "telechargement") {
      const pct = Math.round(avt * 100);
      return { etat: "en_cours", id: "", nom: trad("sm.modele_ia", "Modèle IA"), pct, volume: "", eta: "", erreur: "" };
    }
    if (t && (t.etat === "échec" || t.etat === "interrompu")) {
      const total = Number(t.total || 0);
      const fait = Math.max(0, Number(t.fait || 0));
      const pct = total > 0 ? Math.max(0, Math.min(100, Math.round((fait / total) * 100))) : 0;
      return {
        etat: "erreur",
        id: t.id || "",
        nom: t.nom || trad("sm.modele_ia", "Modèle IA"),
        pct,
        volume: total > 0 ? `${formaterVolumeDL(fait)} / ${formaterVolumeDL(total)}` : "",
        eta: "",
        erreur: t.erreur || trad("parcours.x.le_telechargement_est_interrompu", "Le téléchargement s'est interrompu."),
      };
    }
    if (st === "erreur") {
      return { etat: "erreur", id: "", nom: trad("sm.modele_ia", "Modèle IA"), pct: 0, volume: "", eta: "", erreur: trad("parcours.x.le_telechargement_du_modele_rencontre", "Le téléchargement du modèle a rencontré un souci.") };
    }
    if (P.dlPretNom) {
      return { etat: "pret", id: "", nom: P.dlPretNom, pct: 100, volume: "", eta: "", erreur: "" };
    }
    return null;
  }

  function estTelechargementActif() {
    const info = infosTelechargement();
    return Boolean(info && info.etat === "en_cours");
  }

  function piluleIAHtml() {
    const st = P.etat?.ia_statut || "aucune";
    if (st === "aucune" || st === "telechargement" || st === "erreur") return "";
    if (st === "etalonnage") {
      return `<div class="pp-pilule-ia etalonnage" role="status" aria-live="polite">
        <span class="pp-point pulse"></span><span>${t("parcours.x.etalonnage_en_cours", "Étalonnage en cours…")}</span>
      </div>`;
    }
    if (st === "prete" && !P.dlPretNom) {
      return `<div class="pp-pilule-ia prete" role="status"><span class="pp-point ok"></span><span>${t("parcours.x.ia_prete", "IA prête")}</span></div>`;
    }
    return "";
  }

  function bandeauTelechargementHtml() {
    const idx = ordreEtapes().indexOf(P.etape);
    // Bandeau discret affiché à partir de la troisième étape (masqué à l’étape « vitesse » pendant un téléchargement actif car la grande carte centrale prend le relais).
    if (idx < 2) return "";
    const info = infosTelechargement();
    if (!info) return "";
    if (P.etape === "etalonnage" && info.etat === "en_cours") return "";

    if (info.etat === "en_cours") {
      const meta = [info.volume, info.eta].filter(Boolean).join(" · ");
      return `<div class="pp-bandeau-dl" role="status" aria-live="polite">
        <div class="pp-bandeau-dl-haut">
          <div class="pp-bandeau-dl-titre">
            <span class="pp-point pulse"></span>
            <b>${t("app.x.installation_de", "Installation de {a}", { a: esc(info.nom) })}</b>
          </div>
          <div class="pp-bandeau-dl-meta">
            <span class="pp-bandeau-dl-pct">${info.pct}&nbsp;%</span>
            ${meta ? `<span class="pp-bandeau-dl-detail">${esc(meta)}</span>` : ""}
          </div>
        </div>
        <div class="pp-bandeau-dl-piste" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${info.pct}" aria-label="${t("parcours.x.telechargement_de", "Téléchargement de {a}", { a: esc(info.nom) })}">
          <div class="pp-bandeau-dl-barre" style="width:${Math.max(2, info.pct)}%"></div>
        </div>
      </div>`;
    }

    if (info.etat === "erreur") {
      return `<div class="pp-bandeau-dl erreur" role="alert">
        <div class="pp-bandeau-dl-haut">
          <div class="pp-bandeau-dl-titre">
            <span class="pp-point warn"></span>
            <b>${t("parcours.x.telechargement_interrompu", "Téléchargement interrompu ({a})", { a: esc(info.nom) })}</b>
            <span class="pp-bandeau-dl-err-txt">${esc(info.erreur)}</span>
          </div>
          <div class="pp-bandeau-dl-actions">
            ${info.id ? `<button type="button" class="bouton petit principal" data-action="pp-dl-reprendre" data-id="${esc(info.id)}">${t("app.direct.reessayer", "Réessayer")}</button>` : ""}
            <button type="button" class="bouton petit" data-action="pp-aller" data-etape="ia">${t("parcours.x.changer_de_modele", "Changer de modèle")}</button>
          </div>
        </div>
      </div>`;
    }

    return `<div class="pp-bandeau-dl pret" role="status" aria-live="polite">
      <div class="pp-bandeau-dl-haut">
        <div class="pp-bandeau-dl-titre">
          <span class="pp-point ok"></span>
          <b>${t("sm.modele_pret", "Modèle prêt")}</b>
          <span class="pp-bandeau-dl-detail">${t("parcours.x.est_installe_sur_ton_pc", "{a} est installé sur ton PC.", { a: esc(info.nom) })}</span>
        </div>
      </div>
    </div>`;
  }

  function majZoneTelechargement() {
    majNoteIA();
    const zonePilule = $("#pp-zone-pilule");
    if (zonePilule) zonePilule.innerHTML = piluleIAHtml();
    const zoneBandeau = $("#pp-zone-telechargement");
    if (zoneBandeau) zoneBandeau.innerHTML = bandeauTelechargementHtml();
    if (P.etape === "etalonnage") {
      const carteCentre = $("#pp-dl-centre");
      const info = infosTelechargement();
      if (info && info.etat === "en_cours" && carteCentre) {
        const meta = [info.volume, info.eta ? `encore ${info.eta}` : ""].filter(Boolean).join(" · ");
        const pctEl = $("#pp-dl-centre-pct");
        const barreEl = $("#pp-dl-centre-barre");
        const metaEl = $("#pp-dl-centre-meta");
        const pisteEl = $("#pp-dl-centre-piste");
        const repEl = $("#pp-replique");
        if (pctEl) pctEl.textContent = `${info.pct} %`;
        if (barreEl) barreEl.style.width = `${Math.max(2, info.pct)}%`;
        if (pisteEl) pisteEl.setAttribute("aria-valuenow", String(info.pct));
        if (metaEl) metaEl.textContent = meta || t("parcours.x.telechargement_en_cours", "Téléchargement en cours…");
        if (repEl) repEl.textContent = repliqueEtalonnageEnDL(info);
      } else if ((!info || info.etat !== "en_cours") && carteCentre) {
        api("/api/ia/etalonner").then((et) => {
          if (et) P.etalon = et;
          if (enPremier() && P.etape === "etalonnage") {
            const msg = info && info.etat === "erreur"
              ? t("parcours.x.le_telechargement_est_arrete_tu", "Le téléchargement s'est arrêté. Tu peux réessayer ou choisir un autre modèle.")
              : t("parcours.x.ton_modele_est_pret_tu", "Ton modèle est prêt ! Tu peux lancer le test éclair maintenant.");
            dessinerParcours(msg, info && info.etat === "erreur" ? "attention" : "content");
          }
        }).catch(() => {
          if (enPremier() && P.etape === "etalonnage") dessinerParcours();
        });
      }
    }
  }

  function majPiluleIA() {
    majZoneTelechargement();
  }

  async function rafraichirTelechargementIA() {
    const [etatB, iaData] = await Promise.all([
      api("/api/bienvenue/etat").catch(() => P.etat),
      api("/api/ia").catch(() => null),
    ]);
    if (etatB) P.etat = etatB;
    const precedentActif = P.dlEtaitActif;
    const nomPrecedent = P.dl?.nom || t("parcours.x.ton_modele", "Ton modèle");
    if (iaData && Array.isArray(iaData.telechargements)) {
      P.dl = choisirTelechargementPertinent(iaData.telechargements);
    }
    const maintenantActif = estTelechargementActif();
    P.dlEtaitActif = maintenantActif;

    if (precedentActif && !maintenantActif && P.etat?.ia_statut === "prete") {
      P.dlPretNom = nomPrecedent;
      clearTimeout(P.dlPretTimer);
      P.dlPretTimer = setTimeout(() => {
        P.dlPretNom = "";
        if (enPremier()) majZoneTelechargement();
      }, 6000);
    }
    majZoneTelechargement();
  }

  function gererPollingIA() {
    const st = P.etat?.ia_statut;
    const actif = st === "telechargement" || st === "etalonnage" || (P.dl && P.dl.etat === "en cours");
    if (actif && !P.minuteurIA) {
      P.dlEtaitActif = st === "telechargement" || Boolean(P.dl && P.dl.etat === "en cours");
      rafraichirTelechargementIA().catch(() => {});
      P.minuteurIA = setInterval(async () => {
        if (!enPremier()) { arreterMinuteursPremier(); return; }
        try {
          await rafraichirTelechargementIA();
          const curSt = P.etat?.ia_statut;
          const encoreActif = curSt === "telechargement" || curSt === "etalonnage" || (P.dl && P.dl.etat === "en cours");
          if (!encoreActif) {
            clearInterval(P.minuteurIA); P.minuteurIA = null;
          }
        } catch { /* silencieux */ }
      }, 1800);
    } else if (!actif && P.minuteurIA) {
      clearInterval(P.minuteurIA); P.minuteurIA = null;
    }
  }

  function barreProgressionHtml() {
    const liste = P.etat?.etapes || ORDRE_ETAPES.map((id) => ({ id, etat: "a_faire", requis: id === "toi" || id === "ia" }));
    const idxCourant = Math.max(0, liste.findIndex((e) => e.id === P.etape));
    return `<div class="pp-progression">
      <nav class="pp-ligne-etapes" aria-label="${t("parcours.x.progression_de_la_configuration", "Progression de la configuration")}">
        ${liste.map((e, i) => {
          const ici = e.id === P.etape;
          const fait = !ici && (i < idxCourant || e.etat === "fait");
          const passe = !ici && !fait && e.etat === "passe";
          const cliquable = P.apercu || fait || passe || i <= idxCourant;
          const nom = t("parcours.etape." + e.id, NOMS_ETAPES[e.id] || e.id);
          const cls = `pp-seg${ici ? " ici" : ""}${fait ? " fait" : ""}${passe ? " passe" : ""}`;
          return `<button type="button" class="${cls}" data-action="pp-aller" data-etape="${esc(e.id)}"${ici ? ' aria-current="step"' : ""}${cliquable ? "" : " disabled"} title="${t("parcours.x.etape", "Étape {a} : {b}", { a: i + 1, b: esc(nom) })}" aria-label="${t("parcours.x.etape_sur", "Étape {a} sur {b} : {c}", { a: i + 1, b: liste.length, c: esc(nom) })}"><span></span></button>`;
        }).join("")}
      </nav>
      <span class="pp-compteur">${t("parcours.x.etape_sur_2", "Étape {a} sur {b}", { a: idxCourant + 1, b: liste.length })}</span>
    </div>`;
  }

  function choixFiltres(etape, choix) {
    const liste = Array.isArray(choix) ? choix : [];
    if (etape !== "controle") return liste;
    return liste.filter((c) => {
      const id = String(c?.id || "").toLowerCase();
      const lib = String(c?.libelle || "").toLowerCase();
      return id !== "overlay_seul" && !lib.includes("sans contrôle");
    }).map((c) => {
      // « Me demander avant chaque action » est trop lent : on conseille l'équilibre.
      if (c?.id === "equilibre") return { ...c, conseille: true, badge: c.badge || t("rc.recommande", "Recommandé") };
      if (c?.id === "prudent") return { ...c, conseille: false, badge: c.badge === "Recommandé" ? "" : c.badge };
      return c;
    });
  }

  function detailsConfigPcHtml(details) {
    const m = details?.machine || P.conseil?.machine;
    if (!m || typeof m !== "object") return "";
    const lignes = [];
    const ajouter = (k, v) => { if (v !== null && v !== undefined && v !== "") lignes.push([k, String(v)]); };

    if (m.processeur) {
      ajouter(t("parcours.x.processeur_cpu", "Processeur (CPU)"), `${m.processeur}${m.coeurs ? ` ${t("parcours.x.urs", "({a} cœurs)", { a: m.coeurs })}` : ""}`);
    } else if (m.coeurs) {
      ajouter(t("parcours.x.processeur_cpu", "Processeur (CPU)"), `${t("parcours.x.urs_2", "{a} cœurs", { a: m.coeurs })}`);
    }
    if (m.memoire) {
      const ramLibre = m.memoire_libre ? formaterOctets(m.memoire_libre) : null;
      ajouter(t("parcours.x.memoire_vive_ram", "Mémoire vive (RAM)"), `${formaterOctets(m.memoire)}${ramLibre ? ` ${t("parcours.x.dispo", "({a} dispo)", { a: ramLibre })}` : ""}`);
    }
    if (m.carte?.nom) {
      ajouter(t("parcours.x.carte_graphique_gpu", "Carte graphique (GPU)"), m.carte.nom);
      const vramTot = formaterOctets(m.carte.memoire ?? m.carte.vram);
      const vramLibre = m.carte.vram_libre != null ? formaterOctets(m.carte.vram_libre) : null;
      if (vramTot) ajouter(t("parcours.x.memoire_video_vram", "Mémoire vidéo (VRAM)"), `${vramTot}${vramLibre ? ` ${t("parcours.x.libre", "({a} libre)", { a: vramLibre })}` : ""}`);
    } else if (Array.isArray(m.cartes) && m.cartes.length) {
      const prem = m.cartes[0];
      ajouter(t("parcours.x.carte_graphique_gpu", "Carte graphique (GPU)"), `${prem.nom || t("parcours.x.puce_integree", "Puce intégrée")}${prem.integree ? t("parcours.x.integree", " (intégrée)") : ""}`);
    } else {
      ajouter(t("parcours.x.carte_graphique_gpu", "Carte graphique (GPU)"), t("parcours.x.aucune_carte_dediee_detectee", "Aucune carte dédiée détectée"));
    }
    if (m.api_gpu && typeof m.api_gpu === "object") {
      const apis = Object.entries(m.api_gpu).filter(([, ok]) => ok).map(([k]) => k.toUpperCase());
      if (apis.length) ajouter(t("parcours.x.acceleration_gpu", "Accélération GPU"), apis.join(", "));
    }
    if (m.utile) ajouter(t("parcours.x.memoire_utile_pour_ia", "Mémoire utile pour l'IA"), formaterOctets(m.utile));
    if (m.disque_libre) {
      const dt = m.disque_type && m.disque_type !== "inconnu" ? ` (${String(m.disque_type).toUpperCase()})` : "";
      ajouter(t("parcours.x.espace_disque_disponible", "Espace disque disponible"), `${formaterOctets(m.disque_libre)}${dt}`);
    }
    if (m.systeme) {
      ajouter(t("parcours.x.systeme", "Système"), `${m.systeme}${m.architecture ? ` (${m.architecture})` : ""}`);
    }

    if (!lignes.length) return "";
    return `<details class="pp-details">
      <summary>${t("parcours.x.details_techniques_configuration_de_ce", "Détails techniques · Configuration de ce PC")}</summary>
      <dl class="pp-dl">${lignes.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>
    </details>`;
  }

  function cartesChoixHtml(choix, selection, estEtapeIA = false, etape = "") {
    return `<div class="pp-choix-liste" role="radiogroup" aria-label="${t("parcours.x.options_disponibles", "Options disponibles")}">
      ${(choix || []).map((c) => {
        const actif = c.id === selection;
        const detail = estEtapeIA ? descriptionIA(c) : (c.detail || "");
        return `<button type="button" class="pp-option${actif ? " actif" : ""}${c.conseille ? " conseille" : ""}" role="radio" aria-checked="${actif}" data-action="pp-choisir" data-id="${esc(c.id)}">
          <span class="pp-radio-cercle" aria-hidden="true"><i></i></span>
          <span class="pp-option-corps">
            <span class="pp-option-tete">
              <b>${esc(etape === "demarrage" && c.id === "oui" ? t("parcours.x.oui_flamou_demarre_avec_le", "Oui, Flamou démarre avec le PC") : c.libelle)}</b>
              ${c.badge ? `<span class="pp-badge${c.conseille ? " accent" : ""}">${esc(c.badge)}</span>` : ""}
            </span>
            ${detail ? `<span class="pp-option-detail">${esc(detail)}</span>` : ""}
          </span>
        </button>`;
      }).join("")}
    </div>`;
  }

  function diagnostiquerEtalonnage(et) {
    if (!et || typeof et !== "object") return { probleme: false, gravite: "ok", raisons: [] };
    const etat = et.etat || "aucun";
    if (etat === "aucun" || etat === "mesure") return { probleme: false, gravite: "ok", raisons: [] };

    const raisons = [];
    let gravite = "ok";

    if (etat === "erreur" || et.ok === false || et.erreur) {
      gravite = "erreur";
      const errBrut = String(et.erreur || et.resume_humain || "").trim();
      const errLow = errBrut.toLowerCase();
      if (/out of memory|oom|m[ée]moire|vram|alloc|cuda|rocm/.test(errLow)) {
        raisons.push(t("parcours.x.trop_peu_de_memoire_disponible", "Trop peu de mémoire disponible pour charger ce modèle confortablement sur ton PC."));
      } else if (/timeout|timed out|d[ée]lai|expir/.test(errLow)) {
        raisons.push(t("parcours.x.le_modele_mis_trop_de", "Le modèle a mis trop de temps à répondre (délai dépassé) : il est probablement trop lourd pour ce PC."));
      } else if (/ne r[ée]pond pas|connect|refused|502|503|indisponible/.test(errLow)) {
        raisons.push(t("parcours.x.le_moteur_local_pas_reussi", "Le moteur local n'a pas réussi à répondre au test (chargement encore en cours ou modèle trop exigeant pour ta configuration)."));
      } else if (errBrut) {
        raisons.push(`${t("parcours.x.le_test_echoue", "Le test a échoué : {a}", { a: errBrut })}`);
      } else {
        raisons.push(t("parcours.x.le_modele_pas_pu_terminer", "Le modèle n'a pas pu terminer le test éclair sur ce PC."));
      }
    }

    const tg = et.tg != null && !Number.isNaN(Number(et.tg)) ? Number(et.tg) : null;
    if (tg !== null && tg > 0) {
      const mots = Math.max(1, Math.round(tg * 0.75));
      if (tg < 8) {
        if (gravite === "ok") gravite = "alerte";
        raisons.push(`${t("parcours.x.vitesse_ecriture_tres_lente_tok", "Vitesse d'écriture très lente ({a} tok/s, soit environ {b} mots/s) : les réponses risquent d'être longues à s'afficher.", { a: tg.toFixed(1).replace(".0", ""), b: mots })}`);
      } else if (tg < 15) {
        if (gravite === "ok") gravite = "alerte";
        raisons.push(`${t("parcours.x.vitesse_ecriture_un_peu_lente", "Vitesse d'écriture un peu lente ({a} tok/s, soit environ {b} mots/s) : un modèle plus léger rendrait les échanges plus fluides.", { a: tg.toFixed(1).replace(".0", ""), b: mots })}`);
      }
    }

    const vram = et.vram_libre != null && !Number.isNaN(Number(et.vram_libre)) ? Number(et.vram_libre) : null;
    if (vram !== null && vram < 500) {
      if (gravite === "ok") gravite = "alerte";
      raisons.push(`${t("parcours.x.trop_peu_de_memoire_video", "Trop peu de mémoire vidéo libre ({a} Mio restants) : le PC risque de ralentir ou de saturer sur les longues discussions.", { a: Math.round(vram) })}`);
    }

    const pp = et.pp != null && !Number.isNaN(Number(et.pp)) ? Number(et.pp) : null;
    if (pp !== null && pp > 0 && pp < 30) {
      if (gravite === "ok") gravite = "alerte";
      raisons.push(`${t("parcours.x.lecture_du_contexte_lente_tok", "Lecture du contexte lente ({a} tok/s) : le délai avant le début d'une réponse peut paraître long.", { a: pp.toFixed(1).replace(".0", "") })}`);
    }

    return { probleme: raisons.length > 0, gravite, raisons };
  }

  function repliqueEtalonnageEnDL(info) {
    const etaTxt = info.eta ? ` ${t("parcours.x.encore", "— encore {a}", { a: info.eta })}` : "";
    return `${t("parcours.x.ton_modele_est_encore_en", "Ton modèle est encore en train d'arriver ({a} %{b}). Tu pourras lancer le test éclair dès qu'il sera prêt, ou finir le parcours sans attendre.", { a: info.pct, b: etaTxt })}`;
  }

  function blocEtalonnageHtml() {
    const infoDL = infosTelechargement();
    if (infoDL && infoDL.etat === "en_cours") {
      const meta = [infoDL.volume, infoDL.eta ? `encore ${infoDL.eta}` : ""].filter(Boolean).join(" · ");
      return `<div class="pp-dl-centre" id="pp-dl-centre" role="status" aria-live="polite">
        <div class="pp-dl-centre-haut">
          <div class="pp-dl-centre-titre">
            <span class="pp-point pulse"></span>
            <div>
              <b>${esc(infoDL.nom)}</b>
              <span>${t("parcours.x.telechargement_en_cours_2", "Téléchargement en cours")}</span>
            </div>
          </div>
          <span class="pp-dl-centre-pct" id="pp-dl-centre-pct">${infoDL.pct}&nbsp;%</span>
        </div>
        <div class="pp-dl-centre-piste" id="pp-dl-centre-piste" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${infoDL.pct}" aria-label="${t("parcours.x.telechargement_de", "Téléchargement de {a}", { a: esc(infoDL.nom) })}">
          <div class="pp-dl-centre-barre" id="pp-dl-centre-barre" style="width:${Math.max(2, infoDL.pct)}%"></div>
        </div>
        <div class="pp-dl-centre-pied">
          <span class="pp-dl-centre-meta" id="pp-dl-centre-meta">${esc(meta || t("parcours.x.telechargement_en_cours", "Téléchargement en cours…"))}</span>
        </div>
        <p class="pp-dl-centre-aide">${t("parcours.x.le_telechargement_continue_en_arriere", "Le téléchargement continue en arrière-plan. Le test éclair s'affichera automatiquement dès que le modèle sera prêt.")}</p>
      </div>`;
    }

    if (infoDL && infoDL.etat === "erreur") {
      return `<div class="pp-etalon-diag erreur" role="alert">
        <div class="pp-etalon-diag-tete">
          <b>${t("parcours.x.le_telechargement_de_est_interrompu", "Le téléchargement de {a} s'est interrompu", { a: esc(infoDL.nom) })}</b>
          <p>${esc(infoDL.erreur)}</p>
        </div>
        <p class="pp-etalon-conseil">${t("parcours.x.tu_peux_relancer_le_telechargement", "Tu peux relancer le téléchargement ou revenir choisir un autre modèle mieux adapté.")}</p>
        <div class="pp-etalon-diag-actions">
          ${infoDL.id ? `<button type="button" class="bouton principal" data-action="pp-dl-reprendre" data-id="${esc(infoDL.id)}">${t("app.direct.reessayer", "Réessayer")}</button>` : ""}
          <button type="button" class="bouton${infoDL.id ? "" : " principal"}" data-action="pp-aller" data-etape="ia">${t("parcours.x.revenir_choisir_un_autre_modele", "Revenir choisir un autre modèle")}</button>
        </div>
      </div>`;
    }

    const et = P.etalon || P.question?.details_techniques || {};
    const etat = et.etat || (P.enCoursEtalon ? "mesure" : "aucun");
    const avt = Math.round(Math.max(0, Math.min(1, Number(et.avancement || 0))) * 100);
    const estMesure = P.enCoursEtalon || etat === "mesure";
    const diag = estMesure ? { probleme: false, gravite: "ok", raisons: [] } : diagnostiquerEtalonnage(et);
    const estOk = !estMesure && etat === "ok";
    const estErreur = !estMesure && (etat === "erreur" || diag.gravite === "erreur");
    const estAlerte = !estMesure && !estErreur && diag.probleme;

    let statutTexte = et.resume_humain || t("parcours.x.pret_pour_un_test_eclair", "Prêt pour un test éclair de quelques secondes.");
    if (estMesure && !et.resume_humain) statutTexte = t("parcours.x.mesure_de_la_vitesse_et", "Mesure de la vitesse et de la mémoire vidéo…");

    const diagHtml = diag.probleme ? `<div class="pp-etalon-diag${estErreur ? " erreur" : ""}" role="alert">
      <div class="pp-etalon-diag-tete">
        <b>${estErreur ? t("parcours.x.probleme_detecte_lors_du_test", "Problème détecté lors du test") : t("parcours.x.ce_modele_semble_limite_pour", "Ce modèle semble limite pour ton PC")}</b>
        <p>${t("parcours.x.voici_ce_qui_pose_souci", "Voici ce qui pose souci avec le modèle sélectionné :")}</p>
      </div>
      <ul class="pp-etalon-raisons">${diag.raisons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
      <p class="pp-etalon-conseil">${t("parcours.x.nous_te_conseillons_de_revenir", "Nous te conseillons de revenir à l'étape du choix de modèle pour en prendre un plus léger ou mieux adapté à ton PC.")}</p>
      <div class="pp-etalon-diag-actions">
        <button type="button" class="bouton principal" data-action="pp-aller" data-etape="ia">${t("parcours.x.revenir_choisir_un_autre_modele", "Revenir choisir un autre modèle")}</button>
      </div>
    </div>` : "";

    return `<div class="pp-etalon-boite" id="pp-etalon-boite">
      <div class="pp-etalon-entete">
        <div class="pp-etalon-statut">
          <span class="pp-point${estMesure ? " pulse" : (estErreur || estAlerte) ? " warn" : estOk ? " ok" : ""}"></span>
          <span id="pp-etalon-texte">${esc(statutTexte)}</span>
        </div>
        ${estMesure || estOk ? `<span class="pp-etalon-pct" id="pp-etalon-pct">${estOk ? "100 %" : `${avt} %`}</span>` : ""}
      </div>
      <div class="pp-etalon-piste" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${estOk ? 100 : avt}">
        <div class="pp-etalon-barre${(estErreur || estAlerte) ? " warn" : estOk ? " ok" : ""}" id="pp-etalon-barre" style="width:${estOk ? 100 : estMesure ? Math.max(8, avt) : 0}%"></div>
      </div>
      <div class="pp-etalon-actions">
        <button type="button" class="bouton${estOk && !diag.probleme ? "" : " principal"}" data-action="pp-lancer-etalon"${estMesure ? " disabled" : ""}>
          ${estMesure ? t("parcours.x.mesure_en_cours", "Mesure en cours…") : estOk ? t("parcours.x.refaire_le_test", "Refaire le test") : t("parcours.x.lancer_le_test_eclair", "Lancer le test éclair")}
        </button>
      </div>
    </div>
    ${diagHtml}`;
  }

  function blocResumeHtml() {
    const r = P.resume;
    if (!r) return "";
    const voixTxt = r.voix?.actif ? `${t("parcours.x.active_2", "Activé")}` : t("parcours.x.desactivee", "Désactivée");
    const ctrlMap = { prudent: t("parcours.x.validation_avant_action", "Validation avant action"), equilibre: t("parcours.x.libre_dans_son_dossier", "Libre dans son dossier"), autonome: t("parcours.x.autonomes_sur_le_pc", "Autonomes sur le PC"), overlay_seul: t("parcours.x.observation_seule", "Observation seule") };
    const ctrlTxt = ctrlMap[r.controle?.mode] || r.controle?.mode || t("rc.prudent", "Prudent");
    const items = [
      [t("app.sec.profil", "Profil"), r.utilisateur?.nom || t("nav.toi", "Toi")],
      [t("parcours.x.moteur_ia", "Moteur IA"), r.ia?.choix_nom || NOM_IA[r.ia?.choix] || t("parcours.x.configure", "Configuré")],
      [t("parcours.x.dictee_vocale", "Dictée vocale"), voixTxt],
      [t("parcours.x.controle_pc", "Contrôle PC"), ctrlTxt],
      ...(typeof r.barre === "boolean" ? [[t("parcours.etape.barre", "Barre rapide"), r.barre ? t("parcours.x.active_2", "Activé") : t("parcours.x.desactivee", "Désactivée")]] : []),
      [t("parcours.x.demarrage_auto", "Démarrage auto"), r.demarrage ? t("parcours.x.active_2", "Activé") : t("parcours.x.manuel", "Manuel")],
      ...(r.mises_a_jour === null || r.mises_a_jour === undefined ? [] : [[t("parcours.etape.mises_a_jour", "Mises à jour"), r.mises_a_jour ? t("maj.prevenu", "Prévenu") : t("parcours.x.manuel", "Manuel")]]),
      [t("app.x.telephone_court", "Téléphone"), r.telephone?.preparer ? t("parcours.x.pret_appairer", "Prêt à appairer") : t("parcours.x.plus_tard", "Plus tard")],
    ];
    return `<div class="pp-resume-grille">
      ${items.map(([k, v]) => `<div class="pp-resume-puce"><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join("")}
    </div>`;
  }

  const EXEMPLES_PREMIER = [t("parcours.agent.ex_mails", "Trier mes mails"), t("parcours.agent.ex_recherches", "Faire des recherches"), t("parcours.agent.ex_textes", "Écrire mes textes")];
  const NOM_IA = { reseau: t("parcours.agent.ia_reseau", "IA déjà installée"), cle: t("parcours.agent.ia_cle", "IA en ligne (clé)"), multi_modeles_legers: t("parcours.agent.ia_duo", "Duo léger") };

  // Sans IA, le Forgeron ne peut pas répondre : dire s'il suffit d'attendre, ou s'il reste quelque chose à faire.
  function noteIAHtml() {
    const info = infosTelechargement(), st = P.etat?.ia_statut || "aucune";
    if (info?.etat === "en_cours") return `<p class="pp-note">${esc(t("parcours.agent.ia_arrive", "Ton IA se télécharge ({a} %). Le Forgeron te répondra dès qu'elle sera prête.", { a: info.pct }))}</p>`;
    if (st === "prete" || st === "etalonnage") return "";
    const texte = st === "erreur" || info?.etat === "erreur"
      ? t("parcours.agent.ia_souci", "Ton IA a rencontré un souci. Le Forgeron te répondra une fois que ce sera réglé.")
      : t("parcours.agent.ia_a_brancher", "Il reste à brancher ton IA pour que le Forgeron puisse te répondre.");
    const reprise = info?.etat === "erreur" && info.id;          // le bandeau du haut propose déjà « Réessayer »
    return `<p class="pp-note">${esc(texte)}</p>${reprise ? "" : `<button type="button" class="bouton" data-action="pp-brancher">${esc(t("parcours.agent.brancher", "Brancher mon IA"))}</button>`}`;
  }

  function majNoteIA() {
    const n = $("#pp-note-ia"); if (!n) return;
    const h = noteIAHtml();
    if (n.dataset.vu !== h) { n.dataset.vu = h; n.innerHTML = h; }
  }

  function blocPremierAgentHtml() {
    return `<p class="pp-explique">${esc(t("parcours.agent.explique", "Un agent est un assistant spécialisé, avec son métier et ses outils. Dis avec tes mots ce qu'il doit faire. Je te pose quelques questions, je le fabrique, je l'essaie, puis je te le montre."))}</p>
      <form class="pp-form" id="pp-form-agent"><div class="pp-champ">
        <label for="pp-besoin">${esc(t("parcours.agent.label", "Que doit faire ton premier agent ?"))}</label>
        <textarea id="pp-besoin" rows="2" maxlength="2000" placeholder="${esc(t("parcours.agent.placeholder", "Ex. Trier mes mails et préparer les réponses"))}">${esc(P.besoin || "")}</textarea>
      </div></form>
      <div class="pp-exemples" role="group" aria-label="${esc(t("parcours.agent.exemples", "Exemples"))}">${EXEMPLES_PREMIER.map((x) => `<button type="button" data-action="pp-exemple">${esc(x)}</button>`).join("")}</div>
      <div id="pp-note-ia" class="pp-note-ia">${noteIAHtml()}</div>
      <div class="pp-autres"><button type="button" class="bouton lien-discret" data-action="pp-terminer" data-choix="galerie">${esc(t("parcours.agent.deja_forge", "Prendre un agent déjà forgé"))}</button>
        <button type="button" class="bouton lien-discret" data-action="pp-terminer" data-choix="plus_tard">${esc(t("parcours.agent.campement", "Découvrir le campement d'abord"))}</button></div>
      <details class="pp-details"><summary>${esc(t("parcours.agent.reglages", "Tes réglages"))}</summary>${blocResumeHtml()}</details>`;
  }

  function dessinerParcours(repliqueOverride = null, humeurOverride = null) {
    const q = P.question;
    if (!q) return;
    const infoDL = infosTelechargement();
    const enDLEtalon = q.etape === "etalonnage" && Boolean(infoDL && infoDL.etat === "en_cours");
    const humeur = humeurOverride || (enDLEtalon ? "reflechit" : (q.humeur_feu || "accueille"));
    const replique = repliqueOverride || (enDLEtalon ? repliqueEtalonnageEnDL(infoDL) : (q.etape === "ia" ? t("parcours.x.choisis_ia_qui_fera_tourner", "Choisis l'IA qui fera tourner ton équipe.") : (q.replique_feu || "")));
    const ordre = ordreEtapes(), idx = ordre.indexOf(P.etape);
    const precedent = idx > 0 ? ordre[idx - 1] : null;

    let corps = "";
    let boutonPrincipal = `<button type="button" class="bouton principal pp-btn-principal" data-action="pp-valider">${esc(t("parcours.continuer", "Continuer"))}</button>`;

    if (q.etape === "toi") {
      const def = { ...((q.defaut && typeof q.defaut === "object") ? q.defaut : (E.moi?.utilisateur || {})), ...lireBrouillon() };
      const adresse = def.adresse === "vous" ? "vous" : "tu";
      corps = `<form class="pp-form" id="pp-form-toi">
        <div class="pp-champ">
          <label for="pp-nom">${esc(t("parcours.prenom_label", "Ton prénom ou surnom"))}</label>
          <input type="text" id="pp-nom" maxlength="40" autocomplete="nickname" placeholder="${esc(t("parcours.prenom_placeholder", "Ex. Alex"))}" value="${esc(def.nom || "")}">
        </div>
        <div class="pp-duo">
          <div class="pp-champ">
            <label>${esc(t("app.moi.adresse_label", "Les agents te disent"))}</label>
            <div class="segment pp-segment" id="pp-adresse" role="radiogroup">
              ${["tu", "vous"].map((x) => `<button type="button" role="radio" aria-checked="${adresse === x}" data-valeur="${x}" class="${adresse === x ? "actif" : ""}">${esc(t("adresse." + x, x))}</button>`).join("")}
            </div>
          </div>
          <div class="pp-champ">
            <label for="pp-pronoms">${esc(t("parcours.pronoms_label", "Pronoms (facultatif)"))}</label>
            <input type="text" id="pp-pronoms" maxlength="40" list="pp-pronoms-liste" placeholder="${esc(t("app.moi.pronoms_placeholder", "elle, il, iel…"))}" value="${esc(def.pronoms || "")}">
            <datalist id="pp-pronoms-liste">${["elle", "il", "iel"].map((x) => `<option value="${esc(t("pronoms." + x, x))}">`).join("")}</datalist>
          </div>
        </div>
      </form>`;
      boutonPrincipal = `<button type="submit" class="bouton principal pp-btn-principal" form="pp-form-toi">${esc(t("parcours.continuer", "Continuer"))}</button>`;
    } else if (q.etape === "ia") {
      corps = `${cartesChoixHtml(q.choix, P.choix, true, q.etape)}
        ${detailsConfigPcHtml(q.details_techniques)}`;
      const estLocal = P.choix && !["cle", "reseau"].includes(P.choix);
      boutonPrincipal = `<button type="button" class="bouton principal pp-btn-principal" data-action="pp-valider">${esc(estLocal && !P.apercu ? t("parcours.choisir_fond", "Choisir et préparer en fond") : t("parcours.valider_choix", "Valider ce choix"))}</button>`;
    } else if (q.etape === "etalonnage") {
      corps = blocEtalonnageHtml();
      const etOk = !enDLEtalon && (P.etalon?.etat === "ok" || P.question?.details_techniques?.etat === "ok");
      const labelEtalon = enDLEtalon ? t("parcours.continuer_sans_attendre", "Continuer sans attendre") : (etOk ? t("parcours.continuer", "Continuer") : t("parcours.passer_suite", "Passer à la suite"));
      boutonPrincipal = `<button type="button" class="bouton${etOk || enDLEtalon ? " principal" : ""} pp-btn-principal" data-action="pp-valider">${labelEtalon}</button>`;
    } else if (q.etape === "agent") {
      corps = blocPremierAgentHtml();
      boutonPrincipal = `<button type="submit" class="bouton principal pp-btn-principal" form="pp-form-agent">${esc(t("parcours.creer.demander_forgeron", "Demander au Forgeron"))}</button>`;
    } else {
      corps = `${q.touches ? `<p class="pp-touches">${q.touches.map((x) => `<kbd>${esc(x)}</kbd>`).join('<span aria-hidden="true">+</span>')}</p>` : ""}${cartesChoixHtml(choixFiltres(q.etape, q.choix), P.choix, false, q.etape)}`;
    }

    const passerBtn = (q.passable && q.etape !== "agent")
      ? `<button type="button" class="bouton lien-discret" data-action="pp-passer">${esc(t("parcours.passer", "Passer"))}</button>`
      : "";

    const visuel = q.etape === "agent" ? visuelForgeron() : visuelFlamou(humeur);

    $("#pp-racine").innerHTML = `
      <header class="pp-entete">
        <div class="pp-marque">
          <span class="pp-marque-nom">{{PRODUIT}}</span>
          ${P.apercu ? `<span class="pp-apercu-mention">${t("parcours.x.apercu", "Aperçu")}</span>` : ""}
        </div>
        ${barreProgressionHtml()}
        <div class="pp-entete-droite">
          <div id="pp-zone-pilule">${piluleIAHtml()}</div>
          ${q.etape === "toi" ? selecteurLangueHtml() : ""}
          ${P.apercu ? `<button type="button" class="pp-lien-quitter" data-action="pp-quitter-apercu">${t("parcours.x.quitter_apercu", "Quitter l'aperçu")}</button>` : ""}
        </div>
      </header>
      <div id="pp-zone-telechargement" class="pp-zone-telechargement">${bandeauTelechargementHtml()}</div>

      <main class="pp-scene">
        <div class="pp-col-presence">
          ${visuel}
          <p class="pp-parole" id="pp-replique">${esc(replique)}</p>
        </div>

        <section class="pp-col-action" aria-live="polite">
          <h1 class="pp-titre">${esc(t("parcours.titre." + q.etape, TITRES_ETAPES[q.etape] || q.etape))}</h1>
          <div class="pp-contenu">${corps}</div>
          <div class="pp-actions">
            <div class="pp-actions-gauche">
              ${precedent ? `<button type="button" class="bouton lien-discret" data-action="pp-aller" data-etape="${esc(precedent)}">${t("parcours.x.retour", "← Retour")}</button>` : ""}
              ${passerBtn}
            </div>
            <div class="pp-actions-droite">${boutonPrincipal}</div>
          </div>
        </section>
      </main>`;

    if (q.etape !== "agent") animerFlamouCampement(humeur);
    else monterForgeron3D();

    if (q.etape === "agent") {
      const zone = $("#pp-besoin");
      zone.addEventListener("input", () => { P.besoin = zone.value; });
      zone.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#pp-form-agent").requestSubmit(); } });
      $("#pp-form-agent").addEventListener("submit", async (e) => {
        e.preventDefault();
        const besoin = zone.value.trim();
        if (besoin.length < 8) { zone.focus(); return toast(t("parcours.agent.trop_court", "Dis en quelques mots ce que cet agent doit faire.")); }
        await envoyerReponse({ choix: "forgeron" }, $(".pp-btn-principal"), { terminerApres: true, besoin });
      });
      if (matchMedia("(pointer: fine)").matches) zone.focus();
    }
    if (q.etape === "toi") {
      $("#pp-langue")?.addEventListener("change", (e) => {
        garderBrouillon({ nom: $("#pp-nom")?.value ?? "", adresse: $("#pp-adresse .actif")?.dataset.valeur || "tu", pronoms: $("#pp-pronoms")?.value ?? "" });
        definirLangue(e.target.value).catch(erreur);
      });
      $("#pp-adresse")?.addEventListener("click", (e) => {
        const b = e.target.closest("button"); if (!b) return;
        $("#pp-adresse").querySelectorAll("button").forEach((x) => {
          x.classList.toggle("actif", x === b);
          x.setAttribute("aria-checked", x === b);
        });
      });
      $("#pp-form-toi")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        const nom = $("#pp-nom").value.trim();
        if (!nom) { $("#pp-nom").focus(); return toast(t("parcours.x.ecris_un_prenom_ou_un", "Écris un prénom ou un surnom.")); }
        const adresse = $("#pp-adresse .actif")?.dataset.valeur || "tu";
        const pronoms = $("#pp-pronoms").value.trim();
        garderBrouillon(null);
        await envoyerReponse({ choix: { nom, adresse, pronoms } }, $(".pp-btn-principal"));
      });
      if (matchMedia("(pointer: fine)").matches) $("#pp-nom")?.focus();
    }
  }

  async function allerEtape(etape) {
    if (!ordreEtapes().includes(etape)) etape = "toi";
    P.etape = etape;
    clearTimeout(P.repliqueTimer);
    boite().scrollTop = 0;

    const appels = [api(`/api/bienvenue/question/${encodeURIComponent(etape)}`)];
    if (etape === "ia") appels.push(api("/api/ia/conseil").catch(() => null));
    if (etape === "etalonnage") appels.push(api("/api/ia/etalonner").catch(() => null));
    if (etape === "agent") appels.push(api("/api/bienvenue/resume").catch(() => null));

    const [q, extra] = await Promise.all(appels);
    P.question = q;
    if (etape === "ia") P.conseil = extra;
    if (etape === "etalonnage") P.etalon = extra;
    if (etape === "agent") P.resume = extra;

    const listeChoix = choixFiltres(etape, q.choix);
    if (q.type_saisie === "choix" || q.type_saisie === "action") {
      let def = (typeof q.defaut === "string" && q.defaut) ? q.defaut : null;
      if (etape === "controle" && (!def || def === "prudent") && listeChoix.some((c) => c.id === "equilibre")) def = "equilibre";
      const defValide = def && listeChoix.some((c) => c.id === def);
      P.choix = defValide ? def : (listeChoix.find((c) => c.conseille)?.id || listeChoix[0]?.id || null);
    } else {
      P.choix = null;
    }
    dessinerParcours();
  }

  async function genererQrAppairageTel() {
    const zoneQr = $("#pp-tel-qr");
    if (!zoneQr) return;
    const nom = ($("#pp-nom-appareil")?.value || t("app.appairage.telephone", "téléphone")).trim() || t("app.appairage.telephone", "téléphone");
    zoneQr.innerHTML = `<p class="doux">${t("parcours.x.generation_du_qr_code_en", "Génération du QR code en cours…")}</p>`;
    try {
      await afficherQrAppareil(zoneQr, nom);
    } catch (er) {
      if (!zoneQr.isConnected) return;
      zoneQr.innerHTML = `<p class="pp-tel-qr-err">${esc(er?.message || t("parcours.x.impossible_de_generer_le_qr", "Impossible de générer le QR code pour l'instant."))}</p>
        <button type="button" class="bouton" data-action="pp-qr-regenerer">${t("app.direct.reessayer", "Réessayer")}</button>`;
    }
  }

  function ouvrirModaleAppairageTel() {
    const dlg = $("#modale");
    modale(`<div class="pp-modale-tel-corps">
      <header class="pp-modale-tel-tete">
        <h2>${t("parcours.x.appairer_ton_telephone", "Appairer ton téléphone")}</h2>
        <p class="doux">${t("parcours.x.pilote_ton_equipe_directement_depuis", "Pilote ton équipe {{PRODUIT}} directement depuis ton téléphone, exactement comme depuis les réglages Appareils.")}</p>
      </header>
      <div class="pp-modale-tel-grille">
        <div class="pp-modale-tel-etapes">
          <ol class="pp-tel-liste">
            <li><b>${t("parcours.x.ouvre_appareil_photo", "Ouvre l'appareil photo")}</b> ${t("parcours.x.de_ton_telephone_ou_ton", "de ton téléphone (ou ton lecteur de QR code).")}</li>
            <li><b>${t("parcours.x.scanne_le_qr_code", "Scanne le QR code")}</b> ${t("parcours.x.affiche_ci_contre", "affiché ci-contre.")}</li>
            <li><b>${t("parcours.x.ouvre_le_lien", "Ouvre le lien")}</b> ${t("parcours.x.propose_sur_ton_telephone_ton", "proposé sur ton téléphone : ton appareil est immédiatement reconnu et prêt.")}</li>
          </ol>
          <div class="pp-tel-nom-bloc">
            <label for="pp-nom-appareil">${t("app.appairage.nom_label", "Nom de l'appareil")}</label>
            <div class="pp-tel-nom-ligne">
              <input type="text" id="pp-nom-appareil" value="téléphone" maxlength="40">
              <button type="button" class="bouton" data-action="pp-qr-regenerer">${t("parcours.x.nouveau_qr_code", "Nouveau QR code")}</button>
            </div>
          </div>
        </div>
        <div class="pp-modale-tel-qr" id="pp-tel-qr" aria-live="polite">
          <p class="doux">${t("parcours.x.generation_du_qr_code_en", "Génération du QR code en cours…")}</p>
        </div>
      </div>
    </div>`);
    if (dlg) {
      dlg.classList.add("pp-modale-tel");
      dlg.addEventListener("close", () => dlg.classList.remove("pp-modale-tel"), { once: true });
    }
    genererQrAppairageTel();
  }

  async function envoyerReponse(corps, el, { terminerApres = false, besoin = "", versIA = false } = {}) {
    await occuper(el, t("app.appairage.instant", "Un instant…"), async () => {
      const r = await api(`/api/bienvenue/question/${encodeURIComponent(P.etape)}`, { methode: "POST", corps });
      if (P.etape === "toi") {
        try { E.moi = await api("/api/moi"); } catch { /* silencieux */ }
      }
      P.etat = await api("/api/bienvenue/etat");
      gererPollingIA();
      if (terminerApres) {
        if (!P.apercu) await api("/api/bienvenue/terminer", { methode: "POST" });
        let cible = corps.choix === "galerie" ? "#/creer-agent" : "#/fils";
        if (besoin && !P.apercu) {
          try { cible = `#/fil/${encodeURIComponent((await api("/api/agents/decrire", { methode: "POST", corps: { besoin } })).fil)}`; }
          catch (er) { cible = "#/creer-agent"; erreur(er); }
        }
        if (versIA) {
          cible = "#/plus/intelligence";
          if (besoin) toast(t("parcours.agent.gardee", "Ta demande est gardée : le Forgeron y répondra dès que ton IA sera branchée."));
        }
        P.besoin = "";
        await quitterParcours(cible);
        return;
      }
      const repEl = $("#pp-replique");
      const flEl = $(".pp-flamou");
      if (repEl && r.replique_suite) repEl.textContent = r.replique_suite;
      if (flEl && r.humeur_feu) {
        flEl.dataset.humeur = r.humeur_feu;
        animerFlamouCampement(r.humeur_feu);
      }
      majPiluleIA();

      const ordre = ordreEtapes();
      const prochaine = r.suivante || ordre[ordre.indexOf(P.etape) + 1] || "agent";
      await new Promise((res) => { P.repliqueTimer = setTimeout(res, estCalme() ? 80 : 420); });
      if (enPremier()) await allerEtape(prochaine);
    });
  }

  async function quitterParcours(cibleHash = "#/fils") {
    arreterMinuteursPremier();
    boite().hidden = true;
    boite().innerHTML = "";
    for (const q of ["#menu", "#cote", "#arret"]) $(q).hidden = false;
    if (location.search.includes("bienvenue=")) {
      const u = new URL(location.href);
      u.searchParams.delete("bienvenue");
      history.replaceState(null, "", `${u.pathname}${u.search}${cibleHash}`);
    }
    o.montrerMoi();
    await o.chargerAgents().catch(() => {});
    await o.chargerFils().catch(() => {});
    if (location.hash === cibleHash) o.router();
    else location.hash = cibleHash;
  }

  async function premierLancement(opts = {}) {
    P.apercu = Boolean(opts.apercu);
    if (!P.apercu && !E.moi?.langue_definie) {       // tout premier lancement : l'anglais, tant que rien d'autre n'a été choisi ici
      let choisie = null; try { choisie = localStorage.getItem("flamou.langue"); } catch { /* stockage indisponible */ }
      const code = choisie === "fr" ? "fr" : "en", change = langueActuelle() !== code;
      await definirLangue(code, { recharger: change });
      if (change) return;
    }
    arreterMinuteursPremier();
    for (const q of ["#menu", "#cote", "#arret"]) $(q).hidden = true;
    const b = boite();
    document.title = "{{PRODUIT}}";
    b.innerHTML = `<div class="pp-coquille" id="pp-racine"><p class="vide">${t("parcours.x.preparation", "Préparation…")}</p></div>`;
    b.hidden = false;
    try {
      P.etat = await api("/api/bienvenue/etat");
      if (P.etat?.ia_statut === "telechargement" || P.etat?.ia_statut === "erreur") {
        const iaInit = await api("/api/ia").catch(() => null);
        if (iaInit && Array.isArray(iaInit.telechargements)) P.dl = choisirTelechargementPertinent(iaInit.telechargements);
      }
      gererPollingIA();
      const depart = P.apercu ? "toi" : (P.etat.courante || "toi");
      await allerEtape(depart);
    } catch (er) {
      erreur(er);
    }
  }

  function surEvenement(evt) {
    if (!enPremier() || !evt || evt.type !== "ia.etalonnage") return;
    P.etalon = evt;
    P.enCoursEtalon = evt.etat === "mesure";
    if (P.etat) {
      P.etat.ia_statut = evt.etat === "mesure" ? "etalonnage" : (evt.etat === "ok" ? "prete" : P.etat.ia_statut);
      P.etat.ia_avancement = evt.avancement ?? P.etat.ia_avancement;
      majPiluleIA();
    }
    if (P.etape === "etalonnage") {
      const diag = diagnostiquerEtalonnage(evt);
      const humeur = evt.etat === "mesure" ? "reflechit" : (evt.etat === "ok" && !diag.probleme ? "content" : "attention");
      dessinerParcours(evt.resume_humain || null, humeur);
    }
  }

  function etatChange(avant) {
    if (!enPremier() || JSON.stringify(avant) === JSON.stringify(E.inst.ia)) return;
    rafraichirTelechargementIA().then(() => gererPollingIA()).catch(() => {});
  }

  // --- créer un agent ------------------------------------------------------------------------------

  const dessin = (m, taille) => avatar({ id: `${m.id}~g`, nom: m.nom, avatar: m.avatar }, "repos", taille);
  const EXEMPLES = [t("parcours.x.un_specialiste_excel_et_tableaux", "Un spécialiste Excel et tableaux financiers"), t("parcours.x.un_tuteur_de_mathematiques_pas", "Un tuteur de mathématiques pas à pas"), t("parcours.x.un_modeleur_3d_pour_concevoir", "Un modeleur 3D pour concevoir mes pièces"),
    t("parcours.x.un_relecteur_de_contrats_et", "Un relecteur de contrats et devis"), t("parcours.x.un_coach_de_candidatures_et", "Un coach de candidatures et d'entretiens"), t("parcours.x.un_specialiste_montage_et_scripts", "Un spécialiste montage et scripts vidéo"),
    t("parcours.x.un_preparateur_de_presentations_et", "Un préparateur de présentations et slides"), t("parcours.x.un_veilleur_concurrentiel_sur_mon", "Un veilleur concurrentiel sur mon secteur"), t("parcours.x.un_analyste_de_factures_et", "Un analyste de factures et dépenses"),
    t("parcours.x.un_redacteur_de_fiches_produit", "Un rédacteur de fiches produit et SEO"), t("parcours.x.un_correcteur_mails_et_courriers", "Un correcteur d'e-mails et courriers pros"), t("parcours.x.un_organisateur_de_revisions_et", "Un organisateur de révisions et fiches de cours")];

  function bandeExemples(boite) {             // une seule ligne qui défile, flèches aux bords
    const piste = boite.querySelector(".exemples"), g = boite.querySelector(".fleche.g"), d = boite.querySelector(".fleche.d");
    const maj = () => {
      const fin = piste.scrollWidth - piste.clientWidth - piste.scrollLeft <= 2, debut = piste.scrollLeft <= 2;
      g.hidden = debut; d.hidden = fin; boite.classList.toggle("deb-g", !debut); boite.classList.toggle("deb-d", !fin);
    };
    const calme = () => document.body.classList.contains("moins-animations") || matchMedia("(prefers-reduced-motion: reduce)").matches;
    const aller = (sens) => piste.scrollBy({ left: sens * piste.clientWidth * 0.8, behavior: calme() ? "auto" : "smooth" });
    g.addEventListener("click", () => aller(-1)); d.addEventListener("click", () => aller(1));
    piste.addEventListener("scroll", maj, { passive: true });
    new ResizeObserver(maj).observe(piste); maj();
  }

  async function vueCreer() {
    titre(t("app.agents.creer", "Créer un agent"));
    const { modeles } = await api("/api/galerie");
    P.modeles = modeles;
    const forgeron = E.agents.forgeron;
    $("#vue").innerHTML = `<div class="page"><div class="besoin">${forgeron ? av("agent:forgeron", 96) : avatar(FORGERON_OFFICIEL, "repos", 96)}<div><h3>${esc(t("parcours.creer.dis_ce_quil_faut", "Je suis le Forgeron. De quoi as-tu besoin ?"))}</h3>
        <p>${esc(t("parcours.creer.intro", "Un agent est un assistant spécialisé. Dis ce qu'il doit faire : je te pose quelques questions, je le fabrique, je l'essaie, puis je te le montre avant de l'installer."))}</p>
        <form class="saisie" id="besoin"><textarea rows="1" id="besoin-texte" maxlength="2000" aria-label="${esc(t("parcours.creer.besoin_aria", "Ce que l'agent doit faire"))}" placeholder="${esc(t("parcours.creer.besoin_placeholder", "Un agent qui…"))}"></textarea>
          <button class="rond envoyer" aria-label="${esc(t("parcours.creer.demander_forgeron", "Demander au Forgeron"))}">${ico("envoyer", 20)}</button></form>
        <div class="bande-exemples"><button type="button" class="fleche g" aria-label="${t("parcours.x.exemples_precedents", "Exemples précédents")}" hidden>‹</button><div class="exemples">${EXEMPLES.map((x) => `<button type="button" data-action="besoin-exemple">${esc(x)}</button>`).join("")}</div><button type="button" class="fleche d" aria-label="${t("parcours.x.exemples_suivants", "Exemples suivants")}">›</button></div></div></div>
      <h2>${esc(t("parcours.creer.ou_pret", "Ou prends un agent déjà forgé"))}</h2><div class="galerie">${[...modeles].sort((a, b) => a.present - b.present).map((m) => `<button class="modele${m.present ? " la" : ""}" data-action="modele-voir" data-modele="${m.modele}">
        ${dessin(m, 76)}<b>${esc(m.nom)}</b><small>${esc(m.quoi)}</small>${m.present ? `<span class="etiquette">${esc(t("parcours.creer.deja_equipe", "Déjà dans l'équipe"))}</span>` : ""}</button>`).join("")}</div></div>`;
    const z = $("#besoin-texte"), f = $("#besoin");
    o.zoneQuiGrandit(z, f); bandeExemples($(".bande-exemples"));
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const besoin = z.value.trim();
      if (!besoin) return z.focus();
      try {
        const r = await api("/api/agents/decrire", { methode: "POST", corps: { besoin } });
        await o.chargerAgents(); await o.chargerFils(); location.hash = `#/fil/${encodeURIComponent(r.fil)}`;
      } catch (er) { erreur(er); }
    });
  }

  async function creerAgent(modele, nom, connexions) {
    const r = await api("/api/agents", { methode: "POST", corps: { modele, nom, connexions } });
    await o.chargerAgents(); await o.chargerFils();
    return r;
  }

  function proposerConnexion(m, r) {          // un agent qui a besoin d'un service : on le dit, sans forcer
    modale(`<div style="text-align:center">${av("agent:" + r.id, 92)}<h3 style="margin:8px 0 4px">${t("parcours.x.est_dans_equipe", "{a} est dans l'équipe", { a: esc(E.agents[r.id]?.nom || m.nom) })}</h3>
      <p class="doux">${t("parcours.x.pour_bien_travailler_il_lui", "Pour bien travailler, il lui faut {a}. Tu choisis toujours ce qu'il peut utiliser.", { a: pour[m.besoin] })}</p>
      <div class="actions" style="justify-content:center"><a class="bouton principal" href="#/connecter/${m.besoin}" data-action="fermer-modale">${t("parcours.x.connecter", "Connecter {a}", { a: pour[m.besoin] })}</a></div></div>`);
  }

  // --- connexions : la page -------------------------------------------------------------------------------

  const nomsAgents = (ids) => { const n = ids.map((a) => esc(E.agents[a]?.nom || a)); return n.length > 2 ? `${t("parcours.x.et_autre", "{a} et {b} autre{c}", { a: n.slice(0, 2).join(", "), b: n.length - 2, c: n.length > 3 ? "s" : "" })}` : n.join(" et "); };
  const nomDe = (c) => (c.genre === "mail" ? t("parcours.x.courrier", "Courrier") : c.genre === "agenda" ? t("parcours.agenda.nom", "Google Agenda") : c.nom);
  const sousDe = (c) => (c.genre === "mail" || c.genre === "agenda" ? c.nom : c.genre === "navigateur" ? t("parcours.x.extension", "Extension {{PRODUIT}}") : c.sous)
    + (c.genre === "mail" ? ` · ${c.sous}` : "");
  function etatDe(c) {
    if (c.en_cours) return ["pause", c.en_cours];
    if (c.souci) return ["pause", c.genre === "navigateur" ? t("parcours.x.pas_relie_ouvre_chrome_sur", "Pas relié : ouvre Chrome sur le PC") : c.souci === "pas connecté" ? t("parcours.x.reconnecter", "À reconnecter") : `${t("parcours.x.reconnecter_2", "À reconnecter : {a}", { a: c.souci })}`];
    if (c.genre === "navigateur") return ["", t("parcours.x.relie", "Relié")];
    if (c.essai && !c.essai.ok) return ["coupe", c.essai.message];
    return c.essai ? ["", `${t("parcours.x.marche_teste", "Marche · testé {a}", { a: o.quand(c.essai.quand) })}`] : ["dort", t("parcours.x.pas_encore_teste", "Pas encore testé")];
  }
  const lienDe = (c) => `#/connexion/${encodeURIComponent(c.cle)}`;

  function tuile(c) {
    const [pastille, texte] = etatDe(c), refaire = c.souci && c.refaire && c.genre !== "navigateur";
    return `<div class="tuile${refaire || (c.essai && !c.essai.ok) ? " souci" : ""}"><div class="tuile-tete"><span class="marque-service">${ico(ICONES[c.genre], 22)}</span>
        <div class="grandit"><b>${esc(nomDe(c))}</b><small>${esc(sousDe(c))}</small></div></div>
      <span class="etat"><i class="pastille ${pastille}"></i><span>${esc(texte)}</span></span>
      <div class="qui">${c.agents.length ? `<span class="tas">${c.agents.slice(0, 4).map((a) => av("agent:" + a, 28)).join("")}</span> ${nomsAgents(c.agents)}` : t("parcours.x.aucun_agent_pour_instant", "Aucun agent pour l'instant")}</div>
      <div class="actions">${refaire ? `<button class="bouton petit principal" data-action="cx-refaire" data-cle="${esc(c.cle)}">${t("parcours.x.reconnecter_3", "Reconnecter")}</button>`
        : !c.agents.length ? `<a class="bouton petit principal" href="${lienDe(c)}">${t("parcours.x.choisir_les_agents", "Choisir les agents")}</a>`
        : `<button class="bouton petit" data-action="cx-tester" data-cle="${esc(c.cle)}">${t("parcours.x.tester", "Tester")}</button>`}<a class="bouton petit" href="${lienDe(c)}">${t("parcours.x.gerer", "Gérer")}</a></div></div>`;
  }
  const aConnecter = (icone, nom, sous, texte, href, bouton) => `<div class="tuile"><div class="tuile-tete"><span class="marque-service">${ico(icone, 22)}</span>
    <div class="grandit"><b>${nom}</b><small>${sous}</small></div></div><p>${texte}</p><div class="actions"><a class="bouton petit" href="${href}">${bouton}</a></div></div>`;

  async function lireConnexions() { C.etat = await api("/api/connexions"); return C.etat; }

  async function vueConnexions() {
    titre(t("app.sec.connexions", "Connexions"));
    await o.chargerAgents();
    const d = await lireConnexions(), la = d.connexions.filter((c) => !c.jamais), nav = d.connexions.find((c) => c.genre === "navigateur");
    $("#vue").innerHTML = `<div class="page" id="page-connexions">${la.length ? `<h2>${t("app.x.connecte_2", "Connecté")}</h2><div class="tuiles">${la.map(tuile).join("")}</div>` : ""}
      <h2>${t("parcours.x.connecter_2", "À connecter")}</h2><div class="tuiles">
      ${aConnecter("enveloppe", t("parcours.x.une_boite_mail_2", "Une boîte mail"), "Orange, Yahoo, iCloud, Free, Gmail…", t("parcours.x.chercher_lire_preparer_des_reponses", "Chercher, lire, préparer des réponses. L'envoi passe toujours par toi."), "#/connecter/mail", t("parcours.x.connecter_3", "Connecter"))}
      ${aConnecter("calendrier", t("parcours.agenda.nom", "Google Agenda"), t("parcours.agenda.sous", "Tes rendez-vous"), t("parcours.agenda.texte", "Voir, ajouter et déplacer tes rendez-vous. Modifier ou supprimer passe par toi."), "#/connecter/agenda", t("parcours.x.connecter_3", "Connecter"))}
      ${aConnecter("fil", t("parcours.x.un_service_en_ligne", "Un service en ligne"), t("parcours.x.notes_agenda_projets_fichiers", "Notes, agenda, projets, fichiers…"), t("parcours.x.tu_te_connectes_sur_le", "Tu te connectes sur le site du service. {{PRODUIT}} ne voit jamais ton mot de passe."), "#/connecter/service", t("parcours.x.connecter_3", "Connecter"))}
      ${nav?.jamais ? aConnecter("globe", t("parcours.x.ton_navigateur_chrome_2", "Ton navigateur Chrome"), t("parcours.x.extension", "Extension {{PRODUIT}}"), t("parcours.x.tes_agents_cherchent_et_lisent", "Tes agents cherchent et lisent sur le web devant toi. Acheter ou publier passe toujours par toi."), "#/connecter/navigateur", t("parcours.x.relier", "Relier")) : ""}
      ${aConnecter("puce", t("parcours.x.un_programme_de_ce_pc", "Un programme de ce PC"), t("parcours.x.serveur_outils_mcp", "Serveur d'outils (MCP)"), t("parcours.x.pour_un_logiciel_qui_sait", "Pour un logiciel qui sait parler aux agents."), "#/connecter/programme", t("app.x.ajouter_2", "Ajouter"))}</div></div>`;
  }

  // --- une connexion : agents, droits, essai, déconnexion ------------------------------------------------------

  const droit = (texte, libre) => `<div class="rangee"><div class="grandit"><b>${texte}</b></div><span class="puce ${libre ? "ok" : "ko"}">${libre ? t("parcours.x.sans_te_demander", "sans te demander") : t("parcours.x.toujours_ton_accord", "toujours ton accord")}</span></div>`;
  function droits(c) {
    if (c.genre === "mail") return droit(t("parcours.x.chercher_lire_preparer_un_brouillon", "Chercher, lire, préparer un brouillon"), true) + droit(t("parcours.x.envoyer_un_mail_en_mettre", "Envoyer un mail, en mettre un à la corbeille"), false);
    if (c.genre === "agenda") return droit(t("parcours.agenda.droit_libre", "Voir, chercher un créneau, ajouter un rendez-vous"), true) + droit(t("parcours.agenda.droit_accord", "Modifier ou supprimer un rendez-vous"), false)
      + (c.droit && !c.modifiable ? `<div class="rangee"><div class="grandit"><b>${t("parcours.agenda.lecture_seule", "Pour l'instant, lecture seule")}</b><small>${t("parcours.agenda.lecture_seule_quoi", "Dans le partage de ton agenda, donne à {a} le droit « Modifier les événements », puis teste de nouveau.", { a: esc(c.compte_service) })}</small></div></div>` : "");
    if (c.genre === "navigateur") return droit(t("parcours.x.ouvrir_une_page_lire_chercher", "Ouvrir une page, lire, chercher"), true) + droit(t("parcours.x.acheter_publier_envoyer", "Acheter, publier, envoyer"), false);
    if (!c.deconnectable) return "";
    // D'après les vrais outils du service : ceux qui se disent en lecture seule, ceux qui engagent, et tout le reste.
    const l = c.outils || [], libres = l.filter((x) => !x.accord), imposes = l.filter((x) => x.accord_impose), autres = l.filter((x) => x.accord && !x.accord_impose);
    return (libres.length ? droit(t("parcours.x.lire_et_chercher", "Lire et chercher"), true) : "")
      + (autres.length ? `<div class="rangee"><div class="grandit"><b>${libres.length ? t("parcours.x.modifier_quelque_chose", "Modifier quelque chose") : t("parcours.x.se_servir_de_ses_outils", "Se servir de ses outils")}</b><small>${t("parcours.x.un_agent_regle_sur_autonome", "Un agent réglé sur « autonome » peut le faire seul, sauf s'il vient de lire du contenu externe.")}</small></div><span class="puce ko">ton accord</span></div>` : "")
      + (imposes.length ? droit(t("parcours.x.envoyer_publier_supprimer_payer", "Envoyer, publier, supprimer, payer"), false) : "");
  }

  async function vueConnexion(arg) {
    const [cle, nouveau] = arg.split("/");
    await o.chargerAgents();
    const c = await api(`/api/connexions/${encodeURIComponent(cle)}`), [pastille, etat] = etatDe(c), d = droits(c);
    titre(nomDe(c));
    const quoi = c.genre === "mail" ? t("parcours.x.lecture_et_envoi_essayes_aucun", "Lecture et envoi essayés. Aucun mail n'est parti.")
      : c.genre === "agenda" ? t("parcours.agenda.essaye", "Lecture essayée. Rien n'a été écrit dans ton agenda.") : t("parcours.x.tout_est_pret_choisis_maintenant", "Tout est prêt. Choisis maintenant qui peut s'en servir.");
    $("#vue").innerHTML = `<div class="page"><div class="fiche-connexion">${nouveau ? `<div class="avis-ia"><span class="ci-ico">${ico("coche", 18)}</span><div class="grandit"><b>${t("parcours.x.est_connecte", "{a} est connecté", { a: esc(c.nom) })}</b><small>${quoi}</small></div></div>`
        : `<div class="tuile"><div class="tuile-tete"><span class="marque-service">${ico(ICONES[c.genre], 22)}</span><div class="grandit"><b>${esc(nomDe(c))}</b><small>${esc(sousDe(c))}</small></div></div>
            <span class="etat"><i class="pastille ${pastille}"></i><span>${esc(etat)}</span></span><div class="actions"><button class="bouton petit" data-action="cx-tester" data-cle="${esc(c.cle)}">${t("parcours.x.tester", "Tester")}</button>
            ${c.refaire ? `<button class="bouton petit${c.souci ? " principal" : ""}" data-action="cx-refaire" data-cle="${esc(c.cle)}">${c.genre === "navigateur" ? t("app.tel.nouveau_code", "Nouveau code") : t("parcours.x.reconnecter_3", "Reconnecter")}</button>` : ""}</div></div>`}
      <h2>${t("parcours.x.qui_peut_en_servir", "Qui peut s'en servir ?")}</h2><div class="pas-carte agents-choix">${Object.values(E.agents).map((a) => `<div class="agent-choix">${av("agent:" + a.id, 40)}
        <div class="grandit"><b>${esc(a.nom)}</b><small>${esc(a.specialite)}</small></div><button class="interrupteur grand${c.agents.includes(a.id) ? " oui" : ""}" role="switch" aria-checked="${c.agents.includes(a.id)}"
          aria-label="${t("parcours.x.peut_en_servir", "{a} peut s'en servir", { a: esc(a.nom) })}" data-action="cx-agent" data-cle="${esc(c.cle)}" data-agent="${esc(a.id)}"></button></div>`).join("") || `<p class="doux">${t("parcours.x.aucun_agent_pour_instant_2", "Aucun agent pour l'instant.")}</p>`}</div>
      ${d ? `<h2>${t("parcours.x.ce_qu_ils_pourront_faire", "Ce qu'ils pourront faire")}</h2><div class="groupe-reglages verre">${d}</div>` : ""}
      ${c.outils?.length ? `<details class="groupe-reglages verre outils-service"><summary class="rangee"><small>${t("parcours.x.outil_avec_ton_accord", "{a} outil{b} · {c} avec ton accord", { a: c.outils.length, b: c.outils.length > 1 ? "s" : "", c: c.outils.filter((x) => x.accord).length })}</small></summary>
        ${c.outils.map((x) => `<div class="rangee"><div class="grandit"><b>${esc(x.nom)}</b><small>${esc(x.description)}</small></div><label class="puce-acces"><input type="checkbox" data-cx-outil="${esc(x.nom)}" data-cle="${esc(c.cle)}"
          ${x.accord ? "checked" : ""} ${x.accord_impose ? "disabled" : ""}><span>${t("app.x.ton_accord", "ton accord")}</span></label></div>`).join("")}</details>` : ""}
      <div class="pas-bas">${c.deconnectable ? `<button class="bouton danger" data-action="cx-deconnecter" data-cle="${esc(c.cle)}" data-nom="${esc(c.nom)}">${t("parcours.x.deconnecter", "Déconnecter")}</button>` : `<small class="doux">${t("parcours.x.regle_la_main_dans_outils", "Réglé à la main, dans outils-mcp.yaml.")}</small>`}
        <span class="grandit"></span><a class="bouton principal" href="#/connexions">${t("cpc.termine", "Terminé")}</a></div></div></div>`;
    document.querySelectorAll("[data-cx-outil]").forEach((x) => x.addEventListener("change", async () => {
      try { await api(`/api/applications/${encodeURIComponent(x.dataset.cle.split(":")[1])}/outils/${encodeURIComponent(x.dataset.cxOutil)}`, { methode: "POST", corps: { quoi: "accord", oui: x.checked } }); }
      catch (er) { x.checked = !x.checked; erreur(er); }
    }));
  }

  // --- connecter ----------------------------------------------------------------------------------------------------

  const fiche = (corps) => { $("#vue").innerHTML = `<div class="page"><div class="fiche-connexion">${corps}</div></div>`; };
  const bas = (bouton, extra = "") => `<div class="pas-bas"><a class="bouton lien-discret" href="#/connexions">${t("inst.annuler", "Annuler")}</a><span class="grandit"></span><button class="bouton principal" ${extra}>${bouton}</button></div>`;
  const etapesAide = (l) => `<ol class="etapes-aide">${l.map((x) => `<li><span>${x}</span></li>`).join("")}</ol>`;
  // Un bouton qui travaille : grisé, et son texte le dit.
  async function occuper(bouton, texte, quoi) {
    const avant = bouton.textContent;
    bouton.disabled = true; bouton.textContent = texte;
    try { return await quoi(); } catch (er) { erreur(er); } finally { if (document.contains(bouton)) { bouton.disabled = false; bouton.textContent = avant; } }
  }
  const aller = (c) => { location.hash = `#/connexion/${encodeURIComponent(c.cle)}/nouveau`; };

  async function vueConnecter(arg) {
    const [quoi, ...reste] = arg.split("/"), precis = decodeURIComponent(reste.join("/"));
    clearTimeout(C.minuteur);
    if (quoi === "service") return vueService(precis);
    if (quoi === "programme") return vueProgramme();
    if (quoi === "navigateur") return vueNavigateur();
    if (quoi === "agenda") return vueAgenda(precis);
    return vueMail(precis);
  }

  async function vueMail(adresse) {
    titre(t("parcours.x.connecter_une_boite_mail", "Connecter une boîte mail"));
    const la = adresse && (await lireConnexions()).connexions.find((c) => c.genre === "mail" && c.refaire === "motdepasse" && c.nom === adresse);
    const deja = la ? await api(`/api/connexions/${encodeURIComponent(la.cle)}`) : null;
    C.aide = null;
    fiche(`<form class="pas-carte" id="cx-mail" autocomplete="off"><label for="cm-adresse">${t("parcours.x.ton_adresse", "Ton adresse")}</label><input type="text" inputmode="email" autocapitalize="none" spellcheck="false" id="cm-adresse" value="${esc(adresse)}" placeholder="${t("parcours.x.camille_exemple_fr", "camille@exemple.fr")}">
      <div id="cm-suite"></div><div class="pas-bas"><a class="bouton lien-discret" href="#/connexions">${t("inst.annuler", "Annuler")}</a><span class="grandit"></span><button class="bouton principal" id="cm-go">${t("parcours.continuer", "Continuer")}</button></div></form>`);
    const champ = $("#cm-adresse");
    const chercher = async () => {
      const a = champ.value.trim();
      if (C.aide?.adresse === a) return;
      C.aide = { adresse: a, ...(await api("/api/connexions/mail/aide", { methode: "POST", corps: { adresse: a } })) };
      if (deja?.imap && a === adresse) Object.assign(C.aide, { imap: deja.imap, smtp: deja.smtp, identifiant: deja.identifiant, connu: true, nom: C.aide.connu ? C.aide.nom : t("parcours.x.deja_regle", "Déjà réglé") });
      dessinerAideMail();
    };
    champ.addEventListener("input", () => { if (C.aide) { C.aide = null; $("#cm-suite").innerHTML = ""; $("#cm-go").textContent = t("parcours.continuer", "Continuer"); $("#cm-go").hidden = false; } });
    $("#cx-mail").addEventListener("submit", (e) => {
      e.preventDefault();
      const b = $("#cm-go");
      if (!C.aide) return occuper(b, t("app.appairage.instant", "Un instant…"), chercher).then(() => { if (C.aide) b.textContent = t("parcours.x.tester_et_connecter", "Tester et connecter"); });
      const mdp = $("#cm-mdp").value;
      if (!mdp) return $("#cm-mdp").focus();
      const s = (q) => ({ serveur: $(`#cm-${q}`).value, port: $(`#cm-${q}-port`).value, securite: $(`#cm-${q}-sec`).value });
      return occuper(b, t("parcours.x.essai_en_cours", "Essai en cours…"), async () => {
        const c = await api("/api/connexions/mail", { methode: "POST", corps: { adresse: C.aide.adresse, mot_de_passe: mdp, imap: s("imap"), smtp: s("smtp"), identifiant: $("#cm-ident").value } });
        $("#cm-mdp").value = ""; aller(c);
      });
    });
    if (adresse) { await chercher().catch(erreur); if (C.aide) $("#cm-go").textContent = t("parcours.x.tester_et_connecter", "Tester et connecter"); }
    if (matchMedia("(pointer: fine)").matches) ($("#cm-mdp") || champ).focus();
  }

  // Google Agenda : un compte de service créé une fois chez Google, puis l'agenda partagé avec lui. Le fichier de clé est lu
  // ici et part au PC, qui l'essaie puis le range au trousseau ; il n'est jamais réaffiché.
  async function vueAgenda(precis) {
    titre(t("parcours.agenda.connecter", "Connecter Google Agenda"));
    const d = await lireConnexions(), avant = precis && d.connexions.find((c) => c.cle === precis);
    C.agenda = { cle: "", compte: "", refaire: avant ? precis.split(":")[1] : "" };
    const lien = (url, texte) => `<a href="${url}" target="_blank" rel="noopener noreferrer">${texte}</a>`;
    fiche(`<form class="pas-carte" id="cx-agenda" autocomplete="off">
      <p class="doux">${t("parcours.agenda.intro", "Une dizaine de minutes, une seule fois. Tu crées chez Google un « compte de service » pour {{PRODUIT}}, puis tu lui partages ton agenda. Tu pourras couper l'accès à tout moment en retirant ce partage.")}</p>
      ${etapesAide([
        `${t("parcours.agenda.e1", "Crée un projet dans la console Google Cloud (nom au choix, par exemple {{PRODUIT}}).")} ${lien("https://console.cloud.google.com/projectcreate", t("parcours.x.ouvrir_la_page", "Ouvrir la page"))}`,
        `${t("parcours.agenda.e2", "Active l'API Google Calendar pour ce projet (bouton « Activer »).")} ${lien("https://console.cloud.google.com/apis/library/calendar-json.googleapis.com", t("parcours.x.ouvrir_la_page", "Ouvrir la page"))}`,
        `${t("parcours.agenda.e3", "Crée un compte de service : « Créer un compte de service », un nom, puis « OK ». Aucun rôle n'est nécessaire.")} ${lien("https://console.cloud.google.com/iam-admin/serviceaccounts", t("parcours.x.ouvrir_la_page", "Ouvrir la page"))}`,
        t("parcours.agenda.e4", "Ouvre ce compte, onglet « Clés » : « Ajouter une clé », « Créer une clé », format JSON. Un fichier .json se télécharge."),
      ])}
      <label for="ca-fichier">${t("parcours.agenda.fichier", "Le fichier de clé (.json)")}</label><input type="file" id="ca-fichier" accept=".json,application/json">
      <div id="ca-partage"></div>
      <label for="ca-adresse">${t("parcours.agenda.adresse", "L'adresse de ton agenda")}</label><input type="text" inputmode="email" autocapitalize="none" spellcheck="false" id="ca-adresse" value="${esc(avant?.nom || "")}" placeholder="${t("parcours.x.camille_exemple_fr", "camille@exemple.fr")}">
      <p class="doux note-champ">${t("parcours.agenda.adresse_aide", "Ton adresse Gmail pour ton agenda principal. Pour un autre agenda : son « ID de l'agenda », dans ses paramètres.")}</p>
      ${bas(t("parcours.x.tester_et_connecter", "Tester et connecter"), 'id="ca-go"')}</form>`);
    $("#ca-fichier").addEventListener("change", async (e) => {
      const f = e.target.files?.[0];
      C.agenda.cle = ""; C.agenda.compte = ""; $("#ca-partage").innerHTML = "";
      if (!f) return;
      if (f.size > 20000) return toast(t("parcours.agenda.pas_une_cle", "Ce fichier n'est pas une clé de compte de service : prends le .json téléchargé à l'étape 4."), null, "erreur");
      const texte = await f.text();
      let j = null;
      try { j = JSON.parse(texte); } catch { /* vérifié plus bas */ }
      if (!j || j.type !== "service_account" || !/\.gserviceaccount\.com$/.test(j.client_email || "")) return toast(t("parcours.agenda.pas_une_cle", "Ce fichier n'est pas une clé de compte de service : prends le .json téléchargé à l'étape 4."), null, "erreur");
      C.agenda.cle = texte; C.agenda.compte = j.client_email;
      $("#ca-partage").innerHTML = `<div class="avis-ia" style="margin:12px 0"><span class="ci-ico">${ico("calendrier", 18)}</span><div class="grandit">
        <b>${t("parcours.agenda.partage_titre", "Dernière étape : partage ton agenda")}</b>
        <small>${t("parcours.agenda.partage", "Dans Google Agenda : paramètres de ton agenda, « Partager avec des personnes », ajoute cette adresse avec le droit « Modifier les événements ».")} ${lien("https://calendar.google.com/calendar/r/settings", t("parcours.agenda.ouvrir_agenda", "Ouvrir Google Agenda"))}</small>
        <div class="rangee" style="margin-top:8px"><code class="grandit" id="ca-compte">${esc(j.client_email)}</code><button type="button" class="bouton petit" data-action="cx-copier-compte">${t("parcours.agenda.copier", "Copier")}</button></div></div></div>`;
    });
    $("#cx-agenda").addEventListener("submit", (e) => {
      e.preventDefault();
      const b = $("#ca-go"), adresse = $("#ca-adresse").value.trim();
      if (!C.agenda.cle) return $("#ca-fichier").focus();
      if (!adresse) return $("#ca-adresse").focus();
      return occuper(b, t("parcours.x.essai_en_cours", "Essai en cours…"), async () => {
        const c = await api("/api/connexions/agenda", { methode: "POST", corps: { cle: C.agenda.cle, adresse, refaire: C.agenda.refaire } });
        C.agenda = null; $("#ca-fichier").value = ""; aller(c);
      });
    });
  }

  function dessinerAideMail() {
    const f = C.aide;
    if (f.impossible) {
      $("#cm-suite").innerHTML = `<div class="avis-ia" style="margin:12px 0 0"><span class="ci-ico">${ico("attention", 18)}</span><div class="grandit"><b>${esc(f.nom)} ne se connecte pas encore</b><small>${esc(f.impossible)}</small></div></div>`;
      $("#cm-go").hidden = true; return;
    }
    const ligne = (q, nom) => `<div class="serveur-mail"><div><label for="cm-${q}">${nom}</label><input type="text" id="cm-${q}" spellcheck="false" autocapitalize="none" value="${esc(f[q]?.serveur)}"></div>
      <div><label for="cm-${q}-port">Port</label><input type="text" inputmode="numeric" id="cm-${q}-port" value="${esc(f[q]?.port)}"></div>
      <div><label for="cm-${q}-sec">${t("parcours.x.protection", "Protection")}</label><select id="cm-${q}-sec">${[["ssl", "SSL"], ["starttls", "STARTTLS"]].map(([k, n]) => `<option value="${k}"${f[q]?.securite === k ? " selected" : ""}>${n}</option>`).join("")}</select></div></div>`;
    const lien = /^https:\/\//.test(f.lien || "") ? ` <a href="${esc(f.lien)}" target="_blank" rel="noopener noreferrer">${t("parcours.x.ouvrir_la_page", "Ouvrir la page")}</a>` : "";
    const hebergeurs = f.connu ? "" : `<label for="cm-heb">${t("parcours.x.ton_adresse_est_peut_etre", "Ton adresse est peut-être chez")}</label><select id="cm-heb"><option value="">${t("parcours.x.je_ne_sais_pas_ou", "Je ne sais pas, ou un autre")}</option>${(C.etat?.hebergeurs || []).map((h) => `<option value="${esc(h.cle)}">${esc(h.nom)}</option>`).join("")}</select>`;
    $("#cm-suite").innerHTML = `<p class="etat-aide">${ico(f.connu ? "coche" : "attention", 15)} <span>${f.connu ? `${t("parcours.x.les_serveurs_sont_deja_remplis", "{a} : les serveurs sont déjà remplis.", { a: esc(f.nom) })}` : t("parcours.x.fournisseur_pas_reconnu_verifie_les", "Fournisseur pas reconnu : vérifie les serveurs ci-dessous.")}</span></p>${hebergeurs}
      ${etapesAide([...f.etapes.map((x, i) => esc(x) + (i ? "" : lien)), t("parcours.x.ce_mot_de_passe_va", "Ce mot de passe va dans le trousseau de ton PC : aucun agent ne le voit.")])}
      <details class="serveurs"${f.connu ? "" : " open"}><summary>${t("parcours.x.voir_les_serveurs", "Voir les serveurs")}</summary>${ligne("imap", t("parcours.x.reception_imap", "Réception (IMAP)"))}${ligne("smtp", t("parcours.x.envoi_smtp", "Envoi (SMTP)"))}
        <label for="cm-ident">${t("parcours.x.identifiant_il_est_different_de", "Identifiant, s'il est différent de l'adresse")}</label><input type="text" id="cm-ident" autocapitalize="none" spellcheck="false" autocomplete="off" value="${esc(f.identifiant)}"></details>
      <label for="cm-mdp">${t("parcours.x.mot_de_passe", "Mot de passe{a}", { a: f.mot_de_passe === "cle" ? t("parcours.x.cree_pour", " créé pour {{PRODUIT}}") : "" })}</label><input type="password" id="cm-mdp" autocomplete="off">`;
    $("#cm-heb")?.addEventListener("change", (e) => {
      const h = C.etat.hebergeurs.find((x) => x.cle === e.target.value);
      if (h) { C.aide = { ...h, adresse: C.aide.adresse, connu: true }; dessinerAideMail(); }
    });
    if (!f.connu && !C.etat) lireConnexions().then(() => { if (C.aide === f) dessinerAideMail(); }).catch(() => {});
  }

  // Services en ligne : une liste connue, ou une adresse. Le site du service s'ouvre ensuite dans un autre onglet.
  async function vueService(precis) {
    titre(t("parcours.x.connecter_un_service_en_ligne", "Connecter un service en ligne"));
    const d = await lireConnexions(), refaire = precis && d.connexions.find((c) => c.cle === precis);
    C.service = { refaire: refaire ? precis.split(":")[1] : "" };
    if (refaire) { const x = await api(`/api/connexions/${encodeURIComponent(precis)}`); C.service.url = x.url; C.service.nom = x.nom; C.service.avant = x.essai?.quand || "jamais"; return sonderService(); }
    fiche(`<div class="pas-carte"><label>${t("parcours.x.les_plus_courants", "Les plus courants")}</label><div class="services-connus">${d.connus.map((s) => `<button type="button" class="bouton petit" data-action="cx-connu" data-url="${esc(s.url)}" data-nom="${esc(s.nom)}" title="${esc(s.quoi)}">${esc(s.nom)}</button>`).join("")}</div>
      <form id="cx-service" autocomplete="off"><label for="cs-url">${t("parcours.x.ou_adresse_un_autre_service", "Ou l'adresse d'un autre service")}</label><input type="text" inputmode="url" id="cs-url" autocapitalize="none" spellcheck="false" placeholder="https://…/mcp">
      <p class="doux note-champ">${t("parcours.x.elle_se_trouve_dans_aide", "Elle se trouve dans l'aide du service, à la rubrique « MCP ».")}</p>${bas(t("parcours.continuer", "Continuer"))}</form></div>`);
    $("#cx-service").addEventListener("submit", (e) => {
      e.preventDefault(); C.service = { refaire: "", url: $("#cs-url").value.trim(), nom: "" };
      if (C.service.url) occuper(e.submitter || $("#cx-service .principal"), t("app.appairage.instant", "Un instant…"), sonderService);
    });
  }

  async function sonderService() {
    const s = C.service, v = await api("/api/connexions/service/sonder", { methode: "POST", corps: { url: s.url } });
    Object.assign(s, v);
    const nom = `<label for="cs-nom">${t("parcours.x.son_nom_dans", "Son nom dans {{PRODUIT}}")}</label><input type="text" id="cs-nom" maxlength="40" value="${esc(s.nom || v.titre)}">`;
    if (v.acces === "compte" && !C.etat?.ici) {
      return fiche(`<div class="pas-carte"><h3 style="margin-top:0">${t("parcours.x.continue_sur_le_pc", "Continue sur le PC")}</h3><p>${t("parcours.x.pour_te_connecter_ouvre_cette", "Pour te connecter à {a}, ouvre cette page sur le PC où {{PRODUIT}} est installé : le site du service y renvoie sa réponse. Ensuite, tout marche aussi depuis ton téléphone.", { a: esc(s.nom || v.titre) })}</p>
        <div class="pas-bas"><span class="grandit"></span><a class="bouton principal" href="#/connexions">${t("parcours.x.accord", "D'accord")}</a></div></div>`);
    }
    const ident = (requis) => `<label for="cs-id">${t("parcours.x.identifiant_application", "Identifiant d'application")}</label><input type="text" id="cs-id" autocomplete="off" autocapitalize="none" spellcheck="false"><label for="cs-secret">${t("parcours.x.son_secret", "Son secret{a}", { a: requis ? "" : t("parcours.x.il_en_un", ", s'il y en a un") })}</label><input type="password" id="cs-secret" autocomplete="off">
      <p class="doux note-champ">${t("parcours.x.il_se_cree_dans_les", "Il se crée dans les réglages du service, avec cette adresse de retour :")} <code>${esc(v.retour || "")}</code></p>`;
    fiche(`<form class="pas-carte" id="cs-finir" autocomplete="off">${nom}
      ${v.acces === "compte" ? `<p>${t("parcours.x.tu_vas_te_connecter_sur", "Tu vas te connecter sur")} <b>${esc(v.chez)}</b>${t("parcours.x.dans_un_autre_onglet_ne", ", dans un autre onglet. {{PRODUIT}} ne verra pas ton mot de passe.")}</p>${v.identifiant_requis ? `<p class="doux">${t("parcours.x.ce_service_demande_abord_declarer", "Ce service demande d'abord d'y déclarer {{PRODUIT}}.")}</p>${ident(true)}` : `<details class="serveurs"><summary>${t("parcours.x.options_avancees", "Options avancées")}</summary>${ident(false)}</details>`}`
        : v.acces === "cle" ? `<p class="doux">${t("parcours.x.ce_service_ne_propose_pas", "Ce service ne propose pas de se connecter avec un compte. Il lui faut une clé d'accès, à créer dans ses réglages.")}</p><label for="cs-cle">${t("parcours.x.cle_acces", "Clé d'accès")}</label><input type="password" id="cs-cle" autocomplete="off"><p class="doux note-champ">${t("parcours.x.elle_va_dans_le_trousseau", "Elle va dans le trousseau de ton PC : aucun agent ne la voit.")}</p>`
        : `<p class="doux">${t("parcours.x.ce_service_est_ouvert_il", "Ce service est ouvert : il ne demande ni compte ni clé.")}</p>`}${bas(v.acces === "compte" ? t("parcours.continuer", "Continuer") : t("parcours.x.tester_et_connecter", "Tester et connecter"))}</form>`);
    $("#cs-finir").addEventListener("submit", (e) => {
      e.preventDefault();
      occuper($("#cs-finir .principal"), t("app.appairage.instant", "Un instant…"), async () => {
        const r = await api("/api/connexions/service", { methode: "POST", corps: { url: s.url, acces: v.acces, refaire: s.refaire, nom: $("#cs-nom").value, cle: $("#cs-cle")?.value || "",
          client_id: $("#cs-id")?.value || "", client_secret: $("#cs-secret")?.value || "" } });
        if (r.adresse) partirChez({ ...r, avant: s.avant }, r.cle); else aller(r);
      });
    });
  }

  // Le départ vers le site du service : on montre lequel, l'utilisateur clique, et la page attend son retour.
  function partirChez(r, cle) {
    if (!adresseSure(r.adresse)) return erreur(new Error(t("parcours.x.ce_service_donne_une_adresse", "Ce service donne une adresse qui n'est pas protégée : connexion refusée.")));
    const depart = Date.now();
    fiche(`<div class="pas-carte" id="cx-depart" style="text-align:center"><h3 style="margin-top:0">${t("parcours.x.connecte_toi_sur", "Connecte-toi sur {a}", { a: esc(r.chez) })}</h3><p class="doux">${t("parcours.x.la_page_ouvre_dans_un", "La page s'ouvre dans un autre onglet. Accepte l'accès, puis reviens ici.")}</p>
      <a class="bouton principal" href="${esc(r.adresse)}" target="_blank" rel="noopener noreferrer">${t("parcours.x.ouvrir", "{a} Ouvrir {b}", { a: ico("globe", 16), b: esc(r.chez) })}</a>
      <p class="doux" id="cx-attente" style="margin-bottom:0">${t("parcours.x.en_attente_de_ton_accord", "En attente de ton accord…")}</p><div class="pas-bas"><a class="bouton lien-discret" href="#/connexions">${t("inst.annuler", "Annuler")}</a></div></div>`);
    const veiller = async () => {
      if (!$("#cx-depart")) return;
      const c = (await lireConnexions().catch(() => null))?.connexions.find((x) => x.cle === cle);
      if (!$("#cx-depart")) return;
      if (c?.connecte && !c.en_cours && (!r.avant || c.essai?.quand !== r.avant)) return aller(c);
      if (c?.en_cours?.startsWith("Pas connecté")) { $("#cx-attente").textContent = c.en_cours; return; }
      if (Date.now() - depart > 600000) { $("#cx-attente").textContent = t("parcours.x.pas_de_reponse_recommence_depuis", "Pas de réponse. Recommence depuis la page Connexions."); return; }
      C.minuteur = setTimeout(veiller, 1500);
    };
    C.minuteur = setTimeout(veiller, 1500);
  }

  async function vueProgramme() {
    titre(t("parcours.x.ajouter_un_programme", "Ajouter un programme"));
    const { ici } = await lireConnexions();
    if (!ici) return fiche(`<div class="pas-carte"><h3 style="margin-top:0">${t("parcours.x.continue_sur_le_pc", "Continue sur le PC")}</h3><p>${t("parcours.x.un_programme_ajoute_depuis_le", "Un programme s'ajoute depuis le PC où il est installé.")}</p><div class="pas-bas"><span class="grandit"></span><a class="bouton principal" href="#/connexions">${t("parcours.x.accord", "D'accord")}</a></div></div>`);
    fiche(`<form class="pas-carte" id="cx-prog" autocomplete="off"><label for="cp-nom">${t("parcours.x.son_nom", "Son nom")}</label><input type="text" id="cp-nom" maxlength="40" placeholder="${t("parcours.x.mes_outils", "Mes outils")}">
      <label for="cp-commande">${t("parcours.x.la_commande_qui_le_lance", "La commande qui le lance")}</label><input type="text" id="cp-commande" autocapitalize="none" spellcheck="false" placeholder="${t("parcours.x.donnee_dans_aide_du_programme", "donnée dans l'aide du programme")}">
      <details class="serveurs"><summary>${t("parcours.x.il_lui_faut_une_cle", "Il lui faut une clé")}</summary><div class="pas-duo"><div><label for="cp-var">${t("parcours.x.nom_de_la_variable", "Nom de la variable")}</label><input type="text" id="cp-var" autocapitalize="none" spellcheck="false" placeholder="API_KEY"></div>
        <div><label for="cp-val">${t("parcours.x.sa_valeur", "Sa valeur")}</label><input type="password" id="cp-val" autocomplete="off"></div></div><p class="doux note-champ">${t("parcours.x.elle_va_dans_le_trousseau_2", "Elle va dans le trousseau de ton PC.")}</p></details>
      <p class="note attention">${t("parcours.x.ce_programme_aura_les_memes", "Ce programme aura les mêmes droits que toi sur ce PC. N'ajoute que ceux en qui tu as confiance.")}</p>${bas(t("parcours.x.tester_et_ajouter", "Tester et ajouter"))}</form>`);
    $("#cx-prog").addEventListener("submit", (e) => {
      e.preventDefault();
      occuper($("#cx-prog .principal"), t("parcours.x.essai_en_cours", "Essai en cours…"), async () => {
        const v = $("#cp-var").value.trim();
        aller(await api("/api/connexions/programme", { methode: "POST", corps: { nom: $("#cp-nom").value, commande: $("#cp-commande").value, variables: v ? { [v]: $("#cp-val").value } : {} } }));
      });
    });
  }

  async function vueNavigateur() {
    titre(t("parcours.x.relier_ton_navigateur", "Relier ton navigateur"));
    fiche(`<div class="pas-carte">${etapesAide([`${t("parcours.x.sur_le_pc_dans_chrome", "Sur le PC, dans Chrome, écris")} <code>chrome://extensions</code> ${t("parcours.x.dans_la_barre_adresse_et", "dans la barre d'adresse et allume « Mode développeur », en haut à droite.")}`,
      `${t("parcours.x.clique_charger_extension_non_empaquetee", "Clique « Charger l'extension non empaquetée » et choisis ce dossier :")} <code id="cn-dossier">…</code>`, t("parcours.x.clique_icone_dans_chrome_colle", "Clique l'icône {{PRODUIT}} dans Chrome, colle le code ci-dessous, puis « Connecter ».")])}
      <div class="code-extension"><code id="cn-code">${t("parcours.x.le_code_affiche_une_seule", "Le code s'affiche une seule fois.")}</code></div>
      <p class="note">${t("parcours.x.reseaux_sociaux_beaucoup_interdisent_les", "Réseaux sociaux : beaucoup interdisent les comptes automatisés et peuvent suspendre le tien. Demande plutôt un brouillon à ton agent, et publie-le toi-même.")}</p>
      <div class="pas-bas"><a class="bouton lien-discret" href="#/connexions">${t("nav.retour", "Retour")}</a><span class="grandit"></span><button class="bouton principal" data-action="cx-code">${t("parcours.x.afficher_un_code", "Afficher un code")}</button></div></div>`);
    const { dossier } = await api("/api/navigateur/dossier").catch(() => ({}));
    if (dossier && $("#cn-dossier")) $("#cn-dossier").textContent = dossier;
  }

  // --- actions -----------------------------------------------------------------------------------------------------------

  const ACTIONS = {
    async "pp-aller"(d) {
      if (d.etape) await allerEtape(d.etape);
    },
    "pp-choisir"(d) {
      P.choix = d.id;
      boite().querySelectorAll(".pp-option").forEach((x) => {
        const actif = x.dataset.id === d.id;
        x.classList.toggle("actif", actif);
        x.setAttribute("aria-checked", actif);
      });
      if (P.etape === "ia") {
        const btn = $(".pp-btn-principal");
        if (btn) {
          const estLocal = d.id && !["cle", "reseau"].includes(d.id);
          btn.textContent = estLocal && !P.apercu ? t("parcours.choisir_fond", "Choisir et préparer en fond") : t("parcours.valider_choix", "Valider ce choix");
        }
      } else if (P.etape === "telephone" && d.id === "preparer") {
        ouvrirModaleAppairageTel();
      }
    },
    async "pp-qr-regenerer"() {
      await genererQrAppairageTel();
    },
    async "pp-dl-reprendre"(d, el) {
      if (!d.id) return;
      await occuper(el, t("parcours.x.reprise", "Reprise…"), async () => {
        await api(`/api/ia/telechargements/${encodeURIComponent(d.id)}/reprendre`, { methode: "POST" });
        await rafraichirTelechargementIA();
        gererPollingIA();
        if (P.etape === "etalonnage") dessinerParcours();
      });
    },
    async "pp-valider"(d, el) {
      if (P.etape === "ia") {
        const estLocal = P.choix && !["cle", "reseau"].includes(P.choix);
        await envoyerReponse({ choix: P.choix, lancer_telechargement: Boolean(estLocal && !P.apercu) }, el);
      } else if (P.etape === "etalonnage") {
        const etOk = P.etalon?.etat === "ok" || P.question?.details_techniques?.etat === "ok";
        await envoyerReponse(etOk ? { choix: "lancer", executer: false } : { passer: true }, el);
      } else {
        await envoyerReponse({ choix: P.choix }, el);
      }
    },
    async "pp-passer"(d, el) {
      await envoyerReponse({ passer: true }, el);
    },
    async "pp-lancer-etalon"(d, el) {
      P.enCoursEtalon = true;
      P.etalon = { etat: "mesure", avancement: 0.1, resume_humain: t("parcours.x.je_mesure_la_vitesse_de", "Je mesure la vitesse de ton PC…") };
      dessinerParcours(t("parcours.x.je_mesure_la_vitesse_de", "Je mesure la vitesse de ton PC…"), "reflechit");
      try {
        const r = await api("/api/ia/etalonner", { methode: "POST", corps: { async: true } });
        if (r && r.etat && r.etat !== "mesure") {
          P.enCoursEtalon = false;
          P.etalon = r;
          dessinerParcours(r.resume_humain || null, r.ok ? "content" : "attention");
        } else {
          clearInterval(P.minuteurEtalon);
          P.minuteurEtalon = setInterval(async () => {
            if (!enPremier() || !P.enCoursEtalon) { clearInterval(P.minuteurEtalon); P.minuteurEtalon = null; return; }
            try {
              const cur = await api("/api/ia/etalonner");
              if (cur && cur.etat && cur.etat !== "aucun" && cur.etat !== "mesure") {
                P.enCoursEtalon = false;
                P.etalon = cur;
                clearInterval(P.minuteurEtalon); P.minuteurEtalon = null;
                if (P.etape === "etalonnage") dessinerParcours(cur.resume_humain || null, cur.ok ? "content" : "attention");
              }
            } catch { /* silencieux */ }
          }, 1200);
        }
      } catch (er) {
        P.enCoursEtalon = false;
        P.etalon = { etat: "erreur", ok: false, erreur: er?.message || t("parcours.x.impossible_de_lancer_la_mesure", "Impossible de lancer la mesure maintenant."), resume_humain: t("parcours.x.le_test_eclair_pas_pu", "Le test éclair n'a pas pu aboutir.") };
        dessinerParcours(t("parcours.x.le_test_eclair_rencontre_un", "Le test éclair a rencontré un souci. Tu peux choisir un modèle plus adapté si besoin."), "attention");
      }
    },
    async "pp-terminer"(d, el) {
      await envoyerReponse({ choix: d.choix || "plus_tard" }, el, { terminerApres: true });
    },
    async "pp-brancher"(d, el) {
      const besoin = ($("#pp-besoin")?.value || "").trim();
      if (besoin && besoin.length < 8) { $("#pp-besoin").focus(); return toast(t("parcours.agent.trop_court", "Dis en quelques mots ce que cet agent doit faire.")); }
      await envoyerReponse({ choix: besoin ? "forgeron" : "plus_tard" }, el, { terminerApres: true, besoin, versIA: true });
    },
    "pp-exemple"(d, el) { const z = $("#pp-besoin"); z.value = el.textContent; z.dispatchEvent(new Event("input")); z.focus(); },
    async "pp-quitter-apercu"() {
      await quitterParcours("#/fils");
    },
    "besoin-exemple"(d, el) { const z = $("#besoin-texte"); z.value = el.textContent; z.dispatchEvent(new Event("input")); z.focus(); },
    async "modele-voir"(d) {
      const m = P.modeles.find((x) => x.modele === d.modele), { connexions } = m.besoin ? await api("/api/connexions") : { connexions: [] };
      const utiles = connexions.filter((c) => c.genre === m.besoin && !c.jamais);
      modale(`<div style="text-align:center">${dessin(m, 110)}<h3 style="margin:8px 0 4px">${esc(m.nom)}</h3><p class="doux" style="margin:0">${esc(m.quoi)}</p></div>
        <label for="ma-nom">${t("parcours.x.son_nom", "Son nom")}</label><input type="text" id="ma-nom" maxlength="30" value="${m.present ? "" : esc(m.nom)}" placeholder="${m.present ? `${t("parcours.x.un_deuxieme_donne_lui_un", "Un deuxième {a} : donne-lui un nom", { a: esc(m.nom) })}` : ""}">
        ${utiles.length ? `<label>${t("parcours.x.il_peut_se_servir_de", "Il peut se servir de")}</label>${utiles.map((c) => `<label class="rangee choix-cx"><input type="checkbox" data-cx="${esc(c.cle)}"> <span>${esc(c.genre === "mail" || c.genre === "agenda" ? c.nom : nomDe(c))}</span></label>`).join("")}` : ""}
        <div class="actions"><button class="bouton principal" data-action="modele-creer" data-modele="${m.modele}">${t("parcours.x.ajouter_equipe", "Ajouter à l'équipe")}</button></div>`);
    },
    async "modele-creer"(d, el) {
      const m = P.modeles.find((x) => x.modele === d.modele), nom = $("#ma-nom").value.trim(), cx = [...document.querySelectorAll("#modale [data-cx]:checked")].map((x) => x.dataset.cx);
      if (!nom) return $("#ma-nom").focus();
      await occuper(el, t("parcours.x.il_arrive", "Il arrive…"), async () => {
        const r = await creerAgent(m.modele, nom, cx);
        $("#modale").close(); location.hash = `#/fil/${encodeURIComponent(r.fil)}`;
        if (m.besoin && !cx.length) proposerConnexion(m, r); else toast(`${t("parcours.x.est_dans_equipe_2", "{a} est dans l'équipe.", { a: nom })}`);
      });
    },
    async "cx-tester"(d, el) {
      await occuper(el, t("parcours.x.essai", "Essai…"), async () => {
        const r = await api(`/api/connexions/${encodeURIComponent(d.cle)}/tester`, { methode: "POST" });
        toast(r.ok ? t("parcours.x.ca_marche", "Ça marche.") : r.message, null, r.ok ? undefined : "erreur");
      });
      o.router();
    },
    async "cx-agent"(d, el) {
      const oui = !el.classList.contains("oui"), marquer = (x) => { el.classList.toggle("oui", x); el.setAttribute("aria-checked", x); };
      const voulus = [...document.querySelectorAll('[data-action="cx-agent"]')].filter((x) => (x === el ? oui : x.classList.contains("oui"))).map((x) => x.dataset.agent);
      marquer(oui);
      try { await api(`/api/connexions/${encodeURIComponent(d.cle)}/agents`, { methode: "POST", corps: { agents: voulus } }); } catch (er) { marquer(!oui); throw er; }
    },
    async "cx-refaire"(d, el) {
      const { connexions } = await lireConnexions(), c = connexions.find((x) => x.cle === d.cle);
      if (c.refaire === "google") return occuper(el, t("app.appairage.instant", "Un instant…"), async () => partirChez({ ...(await api(`/api/connexions/google/${encodeURIComponent(d.cle.split(":")[1])}`, { methode: "POST" })), avant: c.essai?.quand || "jamais" }, d.cle));
      location.hash = c.refaire === "motdepasse" ? `#/connecter/mail/${encodeURIComponent(c.nom)}` : c.refaire === "agenda" ? `#/connecter/agenda/${encodeURIComponent(d.cle)}` : c.refaire === "extension" ? "#/connecter/navigateur" : `#/connecter/service/${encodeURIComponent(d.cle)}`;
    },
    async "cx-deconnecter"(d) {
      if (!confirm(`${t("parcours.x.deconnecter_tes_agents_ne_pourront", "Déconnecter {a} ?\n\nTes agents ne pourront plus s'en servir, et {{PRODUIT}} oublie le mot de passe ou l'accès. Rien n'est supprimé chez le service.", { a: d.nom })}`)) return;
      const r = await api(`/api/connexions/${encodeURIComponent(d.cle)}`, { methode: "DELETE" });
      toast(r.info || t("parcours.x.deconnecte", "Déconnecté.")); location.hash = "#/connexions";
    },
    async "cx-copier-compte"() {
      try { await navigator.clipboard.writeText($("#ca-compte").textContent); toast(t("parcours.agenda.copie", "Adresse copiée.")); }
      catch { window.getSelection().selectAllChildren($("#ca-compte")); }
    },
    async "cx-connu"(d, el) { C.service = { refaire: "", url: d.url, nom: d.nom }; await occuper(el, t("app.appairage.instant", "Un instant…"), sonderService); },
    async "cx-code"(d, el) {
      const r = await api("/api/navigateur/code", { methode: "POST" });
      $("#cn-code").textContent = r.code; el.textContent = t("parcours.x.un_autre_code", "Un autre code");
      try { await navigator.clipboard.writeText(r.code); toast(t("parcours.x.code_copie", "Code copié.")); } catch { /* à copier à la main */ }
    },
  };
  return { ACTIONS, premierLancement, etatChange, surEvenement, enPremier, relireIA: () => (enPremier() && P.etape === "ia" ? allerEtape("ia") : null),
    VUES: { "creer-agent": vueCreer, connexions: vueConnexions, connexion: vueConnexion, connecter: vueConnecter } };
}
