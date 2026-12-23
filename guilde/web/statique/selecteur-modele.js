import { t, unites } from "./i18n.js";
// Sélecteur de modèle d'IA dans la barre du haut : affiche le modèle actif,
// ouvre le catalogue compatible trié du plus rapide au plus performant,
// permet de basculer entre modèles installés et de télécharger avec la barre en direct de l'onboarding.

export const RANG_PERFORMANCE = {
  "qwen35-petit": 10,
  "qwen35-moyen": 20,
  "gemma4": 30,
  "qwen4-leger": 40,
  "qwen4-equilibre": 50,
  "qwen4-complet": 60,
  "muse-glimmer-1.5-q4": 65,
  "qwen4-q6": 70,
};

const ETIQUETTE_PERF = {
  "qwen35-petit": "Très rapide",
  "qwen35-moyen": "Rapide",
  "gemma4": "Rapide",
  "qwen4-leger": "Équilibré",
  "qwen4-equilibre": "Équilibré",
  "qwen4-complet": "Performant",
  "muse-glimmer-1.5-q4": "Très performant",
  "qwen4-q6": "Très performant",
};

const GO = 1024 ** 3;

function rangEstime(m) {
  if (m && Object.prototype.hasOwnProperty.call(RANG_PERFORMANCE, m.id)) {
    return RANG_PERFORMANCE[m.id];
  }
  const o = Number(m?.octets || 0);
  if (o > 0) {
    if (o < 4 * GO) return 15;
    if (o < 8 * GO) return 25;
    if (o < 15 * GO) return 35;
    if (o < 25 * GO) return 45;
    if (o < 35 * GO) return 55;
    return 68;
  }
  return 50;
}

export function trierCataloguePerformance(liste) {
  return [...(liste || [])].sort((a, b) => {
    const diff = rangEstime(a) - rangEstime(b);
    if (diff !== 0) return diff;
    const diffTaille = Number(a?.octets || 0) - Number(b?.octets || 0);
    if (diffTaille !== 0) return diffTaille;
    return String(a?.nom || "").localeCompare(String(b?.nom || ""), "fr");
  });
}

function formaterGo(octets) {
  const n = Number(octets || 0);
  if (!Number.isFinite(n) || n <= 0) return "";
  if (n < GO) return unites(Math.max(1, Math.round(n / (1024 ** 2))) + " Mo");
  return unites((n / GO).toFixed(1).replace(".", ",") + " Go");
}

function formaterDuree(secondes) {
  if (!Number.isFinite(secondes) || secondes <= 0 || secondes >= 86400) return "";
  if (secondes < 45) return t("sm.moins_1_min", "moins d'1 min");
  if (secondes < 90) return "~1 min";
  if (secondes < 3600) return "~" + Math.round(secondes / 60) + " min";
  const h = Math.floor(secondes / 3600);
  const m = Math.round((secondes % 3600) / 60);
  return m ? ("~" + h + " h " + m + " min") : ("~" + h + " h");
}

function pourcentageDL(t, avanceSecours = 0) {
  const total = Number(t?.total || 0);
  const fait = Math.max(0, Number(t?.fait || 0));
  if (total > 0) return Math.max(0, Math.min(100, Math.round((fait / total) * 100)));
  return Math.max(0, Math.min(100, Math.round(Number(avanceSecours || 0))));
}

export function libellePiluleModele(ia, { arretGlobal = false, dlActif = null } = {}) {
  if (arretGlobal) {
    return { long: t("sm.tout_arrete", "Tout est arrêté"), court: t("sm.arrete", "Arrêté"), titre: t("sm.arret_global", "Arrêt global"), pastille: "coupe", enTelechargement: false };
  }
  const code = ia?.code || "";
  const nom = (ia?.nom || "").trim();

  if (dlActif && dlActif.etat === "en cours") {
    const pct = pourcentageDL(dlActif, ia?.avance);
    const nomDl = dlActif.nom || nom || t("sm.modele_ia", "Modèle IA");
    if (["pret", "dort", "cle"].includes(code) && nom) {
      return {
        long: nom + " · " + pct + " %",
        court: nom + " · " + pct + " %",
        titre: t("sm.dl_pilule_titre", "Téléchargement de {nom} ({pct} %) — Cliquer pour voir la progression ou changer de modèle", { nom: nomDl, pct }),
        pastille: "pause",
        enTelechargement: true,
      };
    }
    return {
      long: nomDl + " · " + pct + " %",
      court: pct + " %",
      titre: t("sm.dl_en_cours_titre", "Téléchargement de {nom} en cours ({pct} %)", { nom: nomDl, pct }),
      pastille: "pause",
      enTelechargement: true,
    };
  }

  if (code === "telechargement") {
    const pct = Math.max(0, Math.min(100, Math.round(Number(ia?.avance || 0))));
    const nomDl = nom || t("sm.modele_ia", "Modèle IA");
    return {
      long: nomDl + " · " + pct + " %",
      court: pct + " %",
      titre: ia?.aide || t("sm.dl_en_cours_titre", "Téléchargement de {nom} en cours ({pct} %)", { nom: nomDl, pct }),
      pastille: "pause",
      enTelechargement: true,
    };
  }

  if (["pret", "dort", "cle"].includes(code)) {
    const nomAffiche = (!nom || nom === "Modèle local") ? t("nav.modele_local", "Modèle local") : nom;
    const label = nomAffiche;
    return {
      long: label,
      court: label,
      titre: t("sm.cliquer_changer", "{base} — Cliquer pour changer de modèle d'IA", { base: ia?.aide || ia?.texte || label }),
      pastille: code === "dort" ? "dort" : "",
      enTelechargement: false,
    };
  }

  if (["changement", "demarrage"].includes(code)) {
    const label = nom ? (nom + "…") : (ia?.texte || t("commun.chargement", "Chargement…"));
    return {
      long: label,
      court: nom || ia?.court || t("sm.charge_court", "Charge…"),
      titre: ia?.aide || label,
      pastille: "pause",
      enTelechargement: false,
    };
  }

  if (code === "arrete") {
    const label = nom ? t("sm.modele_arrete_nom", "{nom} (arrêté)", { nom }) : t("sm.modele_arrete", "Modèle arrêté");
    return {
      long: label,
      court: nom || t("sm.arrete", "Arrêté"),
      titre: ia?.aide || t("sm.cliquer_lancer", "Cliquer pour lancer ou changer de modèle"),
      pastille: "pause",
      enTelechargement: false,
    };
  }

  if (code === "aucune") {
    return {
      long: t("sm.aucune_ia", "Aucune IA"),
      court: t("sm.aucune_ia", "Aucune IA"),
      titre: ia?.aide || t("sm.cliquer_telecharger", "Cliquer pour choisir et télécharger un modèle d'IA"),
      pastille: "coupe",
      enTelechargement: false,
    };
  }

  const nomAffiche = (!nom || nom === "Modèle local") ? t("nav.modele_local", "Modèle local") : nom;
  const label = nom && ia?.court ? (nomAffiche + " · " + ia.court) : (ia?.texte || t("nav.modele_local", "Modèle local"));
  return {
    long: label,
    court: ia?.court || nom || "IA",
    titre: ia?.aide || label,
    pastille: code === "occupe" ? "pause" : "coupe",
    enTelechargement: false,
  };
}

export function bandeauTelechargementModeleHtml(info, esc) {
  if (!info) return "";
  if (info.etat === "en_cours") {
    const meta = [info.volume, info.eta].filter(Boolean).join(" · ");
    return '<div class="pp-bandeau-dl sm-dl-bandeau" role="status" aria-live="polite">'
      + '<div class="pp-bandeau-dl-haut">'
      + '<div class="pp-bandeau-dl-titre">'
      + '<span class="pp-point pulse"></span>'
      + '<b>' + esc(t("sm.installation_de", "Installation de {nom}", { nom: info.nom })) + '</b>'
      + '</div>'
      + '<div class="pp-bandeau-dl-meta">'
      + '<span class="pp-bandeau-dl-pct">' + info.pct + '&nbsp;%</span>'
      + (meta ? '<span class="pp-bandeau-dl-detail">' + esc(meta) + '</span>' : '')
      + '</div>'
      + '</div>'
      + '<div class="pp-bandeau-dl-piste" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + info.pct + '" aria-label="' + esc(t("sm.telechargement_de", "Téléchargement de {nom}", { nom: info.nom })) + '">'
      + '<div class="pp-bandeau-dl-barre" style="width:' + Math.max(2, info.pct) + '%"></div>'
      + '</div>'
      + (info.id ? '<div class="pp-bandeau-dl-actions sm-dl-actions"><button type="button" class="bouton petit" data-sm-action="annuler-dl" data-id="' + esc(info.id) + '">' + esc(t("inst.annuler", "Annuler")) + '</button></div>' : '')
      + '</div>';
  }
  if (info.etat === "erreur") {
    return '<div class="pp-bandeau-dl erreur sm-dl-bandeau" role="alert">'
      + '<div class="pp-bandeau-dl-haut">'
      + '<div class="pp-bandeau-dl-titre">'
      + '<span class="pp-point warn"></span>'
      + '<b>' + esc(t("sm.dl_interrompu", "Téléchargement interrompu ({nom})", { nom: info.nom })) + '</b>'
      + (info.erreur ? '<span class="pp-bandeau-dl-err-txt">' + esc(info.erreur) + '</span>' : '')
      + '</div>'
      + '<div class="pp-bandeau-dl-actions">'
      + (info.id ? '<button type="button" class="bouton petit principal" data-sm-action="reprendre-dl" data-id="' + esc(info.id) + '">' + esc(t("decider.reessayer", "Réessayer")) + '</button>' : '')
      + (info.id ? '<button type="button" class="bouton petit" data-sm-action="annuler-dl" data-id="' + esc(info.id) + '">' + esc(t("sm.effacer", "Effacer")) + '</button>' : '')
      + '</div>'
      + '</div>'
      + '</div>';
  }
  return '<div class="pp-bandeau-dl pret sm-dl-bandeau" role="status" aria-live="polite">'
    + '<div class="pp-bandeau-dl-haut">'
    + '<div class="pp-bandeau-dl-titre">'
    + '<span class="pp-point ok"></span>'
    + '<b>' + esc(t("sm.modele_pret", "Modèle prêt")) + '</b>'
    + '<span class="pp-bandeau-dl-detail">' + esc(t("sm.est_installe_pc", "{nom} est installé sur ton PC.", { nom: info.nom })) + '</span>'
    + '</div>'
    + '</div>'
    + '</div>';
}

export function construireCatalogueModeles(conseil, iaData) {
  const locaux = Array.isArray(iaData?.locaux) ? iaData.locaux : [];
  const tels = Array.isArray(iaData?.telechargements) ? iaData.telechargements : [];
  const parDossier = new Map(locaux.map((l) => [l.id, l]));

  const trouveDl = (m) => tels.find((t) =>
    (t.etat === "en cours" || t.etat === "interrompu" || t.etat === "échec")
    && (t.nom === m.nom || (m.dossier && t.id && String(t.id).includes(m.dossier)))
  ) || null;

  const brut = [
    ...(Array.isArray(conseil?.choix) ? conseil.choix : []),
    ...(Array.isArray(conseil?.autres) ? conseil.autres : []),
  ].filter((m) => m && m.id && m.id !== "cle");

  const vus = new Set();
  const dossiersVus = new Set();
  const items = [];

  for (const m of brut) {
    if (vus.has(m.id)) continue;
    vus.add(m.id);
    const local = m.dossier ? parDossier.get(m.dossier) : null;
    if (m.dossier) dossiersVus.add(m.dossier);
    const installe = Boolean((local && local.complet !== false) || m.etat === "la");
    const actif = Boolean(local && local.actif);
    const dl = trouveDl(m);
    const possible = !m.avis || m.avis.niveau !== "non";
    if (!possible && !installe && !dl) continue;

    items.push({
      id: m.id,
      dossier: m.dossier || local?.id || m.id,
      nom: m.nom,
      complet: m.complet || m.nom,
      pour: m.pour || "",
      taille: m.taille || local?.taille || formaterGo(m.octets),
      octets: Number(m.octets || local?.octets || 0),
      memoire: m.memoire || "",
      etiquettePerf: ETIQUETTE_PERF[m.id] || m.place || "",
      conseille: Boolean(m.conseille),
      avis: m.avis || null,
      installe,
      actif,
      dl,
      catalogue: true,
    });
  }

  for (const l of locaux) {
    if (!l || !l.id || dossiersVus.has(l.id) || l.complet === false) continue;
    items.push({
      id: "local:" + l.id,
      dossier: l.id,
      nom: l.nom || l.id,
      complet: l.nom || l.id,
      pour: t("sm.modele_installe_pc", "Modèle installé sur ce PC."),
      taille: l.taille || formaterGo(l.octets),
      octets: Number(l.octets || 0),
      memoire: "",
      etiquettePerf: t("sm.installe", "Installé"),
      conseille: false,
      avis: null,
      installe: true,
      actif: Boolean(l.actif),
      dl: null,
      catalogue: false,
    });
  }

  const dlUtilises = new Set(items.filter((x) => x.dl).map((x) => x.dl.id));
  const dlOrphelins = tels.filter((t) =>
    (t.etat === "en cours" || t.etat === "interrompu" || t.etat === "échec") && !dlUtilises.has(t.id)
  );

  return { modeles: trierCataloguePerformance(items), dlOrphelins };
}

export function selecteurModele({ api, esc, ico, toast, iaLocale, inst, erreur }) {
  const S = {
    ouvert: false,
    charge: false,
    conseil: null,
    iaData: null,
    basculeId: null,
    lancementId: null,
    minuteur: null,
    historique: {},
    dernierPret: null,
  };

  const btn = () => document.getElementById("serveur");
  const menu = () => document.getElementById("menu-modele-ia");

  function estimerEta(t) {
    if (!t || t.etat !== "en cours") return "";
    const cle = t.id || t.nom || "dl";
    const fait = Number(t.fait || 0), total = Number(t.total || 0);
    if (!total || fait >= total) return "";
    const maintenant = Date.now();
    let hist = S.historique[cle] || [];
    if (hist.length && fait < hist[hist.length - 1].fait) hist = [];
    if (!hist.length || maintenant - hist[hist.length - 1].t >= 900) {
      hist.push({ t: maintenant, fait });
      if (hist.length > 7) hist.shift();
      S.historique[cle] = hist;
    }
    if (hist.length < 2) return "";
    const dt = (hist[hist.length - 1].t - hist[0].t) / 1000;
    const df = hist[hist.length - 1].fait - hist[0].fait;
    if (dt < 1.2 || df <= 0) return "";
    const debit = df / dt;
    if (debit < 50_000) return "";
    return formaterDuree((total - fait) / debit);
  }

  function infosDL(dl) {
    if (!dl) return null;
    if (dl.etat === "en cours") {
      const total = Number(dl.total || 0), fait = Math.max(0, Number(dl.fait || 0));
      const pct = pourcentageDL(dl, iaLocale()?.avance);
      const volume = total > 0 ? (formaterGo(fait) + " / " + formaterGo(total)) : (fait > 0 ? formaterGo(fait) : "");
      return { id: dl.id, nom: dl.nom || t("sm.modele_ia", "Modèle IA"), etat: "en_cours", pct, volume, eta: estimerEta(dl), erreur: "" };
    }
    if (dl.etat === "échec" || dl.etat === "interrompu") {
      return { id: dl.id, nom: dl.nom || t("sm.modele_ia", "Modèle IA"), etat: "erreur", pct: 0, volume: "", eta: "", erreur: dl.erreur || t("sm.dl_arrete", "Le téléchargement s'est arrêté.") };
    }
    return null;
  }

  function dlActifGlobal() {
    const tels = Array.isArray(S.iaData?.telechargements) ? S.iaData.telechargements : [];
    return tels.find((t) => t.etat === "en cours") || null;
  }

  function majPilule() {
    const p = btn();
    if (!p) return;
    const info = libellePiluleModele(iaLocale(), {
      arretGlobal: Boolean(inst()?.arret_global),
      dlActif: dlActifGlobal(),
    });
    const pastille = p.querySelector(".pastille");
    const longEl = p.querySelector(".long");
    const courtEl = p.querySelector(".court");
    if (pastille) pastille.className = "pastille" + (info.pastille ? " " + info.pastille : "");
    if (longEl) longEl.textContent = info.long;
    if (courtEl) courtEl.textContent = info.court;
    p.title = info.titre;
    p.classList.toggle("en-telechargement", info.enTelechargement);
  }

  function gererPolling() {
    const actif = Boolean(dlActifGlobal()) || iaLocale()?.code === "telechargement";
    if (actif) {
      if (!S.minuteur) {
        S.minuteur = setInterval(() => {
          rafraichir({ avecConseil: false }).catch(() => {});
        }, 1500);
      }
    } else if (S.minuteur) {
      clearInterval(S.minuteur);
      S.minuteur = null;
    }
  }

  async function rafraichir({ avecConseil = true } = {}) {
    try {
      const avantEnCours = new Map();
      for (const t of (S.iaData?.telechargements || [])) {
        if (t.etat === "en cours") avantEnCours.set(t.id, t.nom);
      }
      if (avecConseil || !S.conseil) {
        const [iaData, conseil] = await Promise.all([api("/api/ia"), api("/api/ia/conseil")]);
        S.iaData = iaData;
        S.conseil = conseil;
      } else {
        S.iaData = await api("/api/ia");
      }
      S.charge = true;

      const maintenantEnCours = new Set(
        (S.iaData?.telechargements || []).filter((t) => t.etat === "en cours").map((t) => t.id)
      );
      for (const [id, nom] of avantEnCours.entries()) {
        if (!maintenantEnCours.has(id)) {
          const fini = (S.iaData?.telechargements || []).find((t) => t.id === id);
          if (!fini || fini.etat === "terminé" || fini.etat === "fini") {
            S.dernierPret = { nom, etat: "pret" };
            toast(t("sm.toast_installe", "{nom} est installé !", { nom }));
            S.conseil = await api("/api/ia/conseil").catch(() => S.conseil);
          }
        }
      }

      majPilule();
      gererPolling();
      if (S.ouvert) rendre();
    } catch (e) {
      if (S.ouvert) {
        const m = menu();
        if (m) m.innerHTML = '<div class="sm-entete"><b>' + esc(t("sm.modeles_ia", "Modèles d'IA")) + '</b></div><p class="sm-vide">' + esc(t("sm.erreur_catalogue", "Impossible de charger le catalogue ({err}).", { err: e.message || t("sm.erreur_court", "erreur") })) + '</p>';
      }
    }
  }

  function rendre() {
    const m = menu();
    if (!m || !S.ouvert) return;
    if (!S.charge) {
      m.innerHTML = '<div class="sm-entete"><div><b>' + esc(t("sm.modeles_pc", "Modèles d'IA sur ce PC")) + '</b><span class="sm-sous">' + esc(t("sm.chargement_catalogue", "Chargement du catalogue…")) + '</span></div></div>';
      return;
    }

    const ia = iaLocale();
    const bascule = inst()?.mode?.bascule || "";
    const { modeles, dlOrphelins } = construireCatalogueModeles(S.conseil, S.iaData);

    const orphelinsHtml = dlOrphelins.map((t) => bandeauTelechargementModeleHtml(infosDL(t), esc)).join("");
    const pretHtml = S.dernierPret && !dlActifGlobal()
      ? bandeauTelechargementModeleHtml(S.dernierPret, esc)
      : "";

    const lignesHtml = modeles.map((x) => {
      const estEnBascule = S.basculeId === x.dossier || bascule === ("modele:" + x.dossier);
      const estActif = !estEnBascule && (x.actif || (ia?.code && ["pret", "dort"].includes(ia.code) && ia.nom === x.nom && x.installe));
      const dlInfo = x.dl ? infosDL(x.dl) : null;
      const enCoursDL = dlInfo && dlInfo.etat === "en_cours";
      const enLancement = S.lancementId === x.id;

      let actionHtml = "";
      if (estActif) {
        actionHtml = '<span class="sm-badge actif">' + ico("lu", 14) + ' ' + esc(t("sm.actif", "Actif")) + '</span>';
      } else if (estEnBascule) {
        actionHtml = '<span class="sm-badge charge">' + esc(t("commun.chargement", "Chargement…")) + '</span>';
      } else if (enCoursDL) {
        actionHtml = '<span class="sm-badge charge">' + dlInfo.pct + '&nbsp;%</span>';
      } else if (x.installe) {
        actionHtml = '<button type="button" class="bouton petit sm-btn-utiliser" data-sm-action="utiliser" data-dossier="' + esc(x.dossier) + '" data-nom="' + esc(x.nom) + '">' + esc(t("sm.utiliser", "Utiliser")) + '</button>';
      } else {
        actionHtml = '<button type="button" class="bouton petit principal sm-btn-dl" data-sm-action="telecharger" data-id="' + esc(x.id) + '" data-nom="' + esc(x.nom) + '" data-juste="' + (x.avis?.niveau === "juste" ? "1" : "") + '"' + (enLancement ? " disabled" : "") + '>' + ico("importer", 15) + '<span>' + (enLancement ? esc(t("sm.lancement", "Lancement…")) : esc(t("medias.telecharger", "Télécharger"))) + '</span></button>';
      }

      const badges = [
        x.etiquettePerf ? '<span class="sm-tag perf">' + esc(x.etiquettePerf) + '</span>' : "",
        x.conseille ? '<span class="sm-tag conseille">' + esc(t("sm.conseille", "Conseillé")) + '</span>' : "",
        x.installe && !estActif ? '<span class="sm-tag installe">' + esc(t("sm.installe", "Installé")) + '</span>' : "",
        x.taille ? '<span class="sm-taille">' + esc(x.taille) + '</span>' : "",
      ].filter(Boolean).join("");

      const cliquable = x.installe && !estActif && !estEnBascule && !enCoursDL;

      return '<div class="sm-item' + (estActif ? " actif" : "") + (cliquable ? " cliquable" : "") + (dlInfo ? " avec-dl" : "") + '"'
        + (cliquable ? (' data-sm-action="utiliser" data-dossier="' + esc(x.dossier) + '" data-nom="' + esc(x.nom) + '" role="button" tabindex="0"') : '')
        + '>'
        + '<div class="sm-item-haut">'
        + '<div class="sm-item-infos">'
        + '<div class="sm-item-nom"><b>' + esc(x.nom) + '</b>' + badges + '</div>'
        + (x.pour ? '<p class="sm-item-pour">' + esc(x.pour) + '</p>' : '')
        + '</div>'
        + '<div class="sm-item-action">' + actionHtml + '</div>'
        + '</div>'
        + (dlInfo ? '<div class="sm-item-dl">' + bandeauTelechargementModeleHtml(dlInfo, esc) + '</div>' : '')
        + '</div>';
    }).join("");

    const phrase = S.conseil?.phrase ? '<p class="sm-phrase">' + esc(S.conseil.phrase) + '</p>' : "";

    m.innerHTML = '<div class="sm-entete">'
      + '<div><b>' + esc(t("sm.modeles_pc", "Modèles d'IA sur ce PC")) + '</b><span class="sm-sous">' + esc(t("sm.sous_ordre", "Du plus rapide en haut au plus performant en bas")) + '</span></div>'
      + '<button type="button" class="rond sm-fermer" data-sm-action="fermer" aria-label="' + esc(t("rc.fermer", "Fermer")) + '">' + ico("croix", 16) + '</button>'
      + '</div>'
      + phrase
      + orphelinsHtml
      + pretHtml
      + '<div class="sm-echelle" aria-hidden="true"><span>' + esc(t("sm.echelle_rapide", "↑ Plus rapide")) + '</span><span>' + esc(t("sm.echelle_performant", "Plus performant ↓")) + '</span></div>'
      + '<div class="sm-liste" role="list">'
      + (lignesHtml || '<p class="sm-vide">' + esc(t("sm.aucun_local", "Aucun modèle local disponible pour ce PC. Configure une clé d'API dans les réglages.")) + '</p>')
      + '</div>'
      + '<div class="sm-pied">'
      + '<a href="#/plus/intelligence" class="sm-lien-reglages" data-sm-action="reglages">' + ico("engrenage", 15) + '<span>' + esc(t("sm.tous_reglages", "Tous les réglages d'IA")) + '</span></a>'
      + '</div>';
  }

  function ouvrir() {
    const m = menu(), p = btn();
    if (!m || !p) return;
    S.ouvert = true;
    S.dernierPret = null;
    m.hidden = false;
    p.setAttribute("aria-expanded", "true");
    p.classList.add("ouvert");
    rendre();
    rafraichir({ avecConseil: true });
  }

  function fermer({ focusBouton = false } = {}) {
    const m = menu(), p = btn();
    S.ouvert = false;
    if (m) m.hidden = true;
    if (p) {
      p.setAttribute("aria-expanded", "false");
      p.classList.remove("ouvert");
      if (focusBouton) p.focus();
    }
  }

  async function utiliserModele(dossier, nom) {
    if (!dossier || S.basculeId === dossier) return;
    S.basculeId = dossier;
    rendre();
    try {
      await api("/api/ia/local", { methode: "POST", corps: { id: dossier } });
      toast(t("sm.toast_demarre", "{nom} démarre…", { nom: nom || dossier }));
      await rafraichir({ avecConseil: false });
    } catch (e) {
      erreur(e);
    } finally {
      S.basculeId = null;
      rendre();
    }
  }

  async function telechargerModele(id, nom, quandMeme) {
    if (!id || S.lancementId === id) return;
    S.lancementId = id;
    S.dernierPret = null;
    rendre();
    try {
      await api("/api/ia/conseil", { methode: "POST", corps: { id, quand_meme: Boolean(quandMeme) } });
      toast(t("sm.toast_dl_lance", "Téléchargement de {nom} lancé.", { nom: nom || id }));
      await rafraichir({ avecConseil: true });
      gererPolling();
    } catch (e) {
      erreur(e);
    } finally {
      S.lancementId = null;
      rendre();
    }
  }

  async function annulerDL(id) {
    if (!id) return;
    try {
      await api("/api/ia/telechargements/" + encodeURIComponent(id), { methode: "DELETE" });
      toast(t("sm.toast_dl_annule", "Téléchargement annulé."));
      await rafraichir({ avecConseil: true });
    } catch (e) {
      erreur(e);
    }
  }

  async function reprendreDL(id) {
    if (!id) return;
    try {
      await api("/api/ia/telechargements/" + encodeURIComponent(id) + "/reprendre", { methode: "POST" });
      toast(t("sm.toast_dl_reprend", "Le téléchargement reprend."));
      await rafraichir({ avecConseil: false });
      gererPolling();
    } catch (e) {
      erreur(e);
    }
  }

  function brancher() {
    const p = btn(), m = menu();
    if (!p || !m) return;

    p.addEventListener("click", (e) => {
      e.stopPropagation();
      if (S.ouvert) fermer();
      else ouvrir();
    });

    m.addEventListener("click", (e) => {
      e.stopPropagation();
      const el = e.target.closest("[data-sm-action]");
      if (!el) return;
      const act = el.dataset.smAction;
      if (act === "fermer") fermer({ focusBouton: true });
      else if (act === "reglages") fermer();
      else if (act === "utiliser") utiliserModele(el.dataset.dossier, el.dataset.nom);
      else if (act === "telecharger") telechargerModele(el.dataset.id, el.dataset.nom, el.dataset.juste === "1");
      else if (act === "annuler-dl") annulerDL(el.dataset.id);
      else if (act === "reprendre-dl") reprendreDL(el.dataset.id);
    });

    m.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        const el = e.target.closest('.sm-item.cliquable[data-sm-action="utiliser"]');
        if (el && e.target === el) {
          e.preventDefault();
          utiliserModele(el.dataset.dossier, el.dataset.nom);
        }
      }
    });

    document.addEventListener("click", (e) => {
      if (!S.ouvert) return;
      const env = document.getElementById("selecteur-modele");
      if (env && env.contains(e.target)) return;
      fermer();
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && S.ouvert) {
        e.preventDefault();
        fermer({ focusBouton: true });
      }
    });

    window.addEventListener("hashchange", () => {
      if (S.ouvert) fermer();
    });
  }

  function surEtat() {
    majPilule();
    gererPolling();
    if (S.ouvert && S.charge) rendre();
  }

  return { brancher, surEtat, ouvrir, fermer, rafraichir };
}

