import { t, langueActuelle } from "./i18n.js";
// Carte « installer un outil » : un agent veut un outil qui demande un modèle d'IA à télécharger. La carte arrive dans la conversation
// (et dans « À décider ») : ce que c'est, la taille, la place, la licence, puis Accepter / Refuser. Après l'accord, la même carte suit
// l'installation (étape, barre, temps restant, Annuler), puis se replie. Contrat : docs/INSTALLATION-OUTILS.md.
// Rien ne se télécharge sans le clic d'Accepter. Les textes restent neutres : ils valent sous Linux comme sous Windows.

const NBSP = "\u00a0";
const ERREURS = ["echec", "interrompu", "annulee"];

// « 5,4 Go », « 540 Mo », « 12 Ko » : comme le texte que le serveur écrit.
export function octets(n) {
  n = Number(n);
  if (!Number.isFinite(n) || n < 0) return "";
  const en = langueActuelle() === "en";
  if (n >= 1e9) return (en ? (n / 1e9).toFixed(1) : (n / 1e9).toFixed(1).replace(".", ",")) + NBSP + (en ? "GB" : "Go");
  if (n >= 1e6) return Math.round(n / 1e6) + NBSP + (en ? "MB" : "Mo");
  if (n >= 1e3) return Math.max(1, Math.round(n / 1e3)) + NBSP + (en ? "KB" : "Ko");
  return Math.round(n) + NBSP + (en ? "B" : "o");
}

export const vitesse = (v) => (Number(v) > 0 ? octets(v) + "/s" : "");

// Le temps qui reste, en mots : « 2 min restantes », « moins d'une minute restante »… Vide si le serveur ne le sait pas encore.
export function resteTexte(s) {
  if (s === null || s === undefined || !Number.isFinite(Number(s)) || Number(s) < 0) return "";
  s = Number(s);
  if (s < 10) return t("inst.reste.quelques_sec", "quelques secondes restantes");
  if (s < 60) return t("inst.reste.moins_min", "moins d'une minute restante");
  const min = Math.round(s / 60);
  if (min < 60) return min > 1 ? t("inst.reste.min_plus", "{n} min restantes", { n: min }) : t("inst.reste.min_un", "{n} min restante", { n: min });
  let h = Math.floor(min / 60), m = min % 60;
  return t("inst.reste.heures", "{h} h {m} restantes", { h, m: String(m).padStart(2, "0") });
}

// Le pourcentage montré : un entier de 0 à 99 (100 % n'arrive qu'avec « installé »).
export const pourcentAffiche = (p) => Math.min(99, Math.max(0, Math.round(Number(p) || 0)));

// Dans quel état la carte se dessine, d'après l'état de l'outil donné par le serveur.
export function mode(s) {
  if (!s) return "proposition";
  if (s.etat === "en_cours") return "suivi";
  if (s.etat === "pret") return "fini";
  if (s.refusee) return "refuse";
  if (ERREURS.includes(s.etat)) return "erreur";
  return "proposition";
}

// Peut-on accepter ? Non si la place manque ou si le PC n'est pas pris en charge. Renvoie la phrase qui l'explique, sinon "".
export function empechement(s) {
  if (s.plateforme_ok === false) return s.raison_si_non ? t("inst.non_plateforme_raison", "Cet outil ne peut pas être installé ici : {raison}.", { raison: s.raison_si_non }) : t("inst.non_plateforme", "Cet outil ne peut pas être installé sur ce PC.");
  const libre = Number(s.place_libre), requise = Number(s.place_requise);
  if (Number.isFinite(libre) && Number.isFinite(requise) && requise > 0 && libre < requise)
    return t("inst.manque_place", "Il manque de la place sur le disque : il en faut au moins {requise} et il en reste {libre}. Libère de la place, puis vérifie à nouveau.", { requise: octets(requise), libre: octets(libre) });
  return "";
}

// Une adresse de source : seulement http(s), montrée par son nom de site.
export function source(url) {
  try { const u = new URL(url); return /^https?:$/.test(u.protocol) ? { url: u.href, nom: u.hostname.replace(/^www\./, "") } : null; } catch (e) { return null; }
}

export const _pour_tests = { octets, vitesse, resteTexte, pourcentAffiche, mode, empechement, source };

export function installations({ E, api, esc, ico, av, toast, erreur, calme, tete, idDeNom }) {
  const S = {};                    // id de l'outil -> son état (celui du serveur, plus ce que cet écran sait : carte, agent, refus, case « tous les agents »)
  const dernierDessin = {};        // id -> heure du dernier dessin de la progression (une mise à jour visible par seconde au plus)
  const minuteurs = {};
  const annonces = {};             // id -> dernier texte lu à voix haute

  const nomAgent = (s) => esc((s.v && s.v.nom) || (E.agents && E.agents[s.agent] && E.agents[s.agent].nom) || t("inst.un_agent", "Un agent"));

  function fusionner(id, etat) {
    const avant = S[id] || {};
    if (etat.carte && etat.etat !== "en_cours" && etat.etat !== "pret") etat = { ...etat, etat: "proposee" };      // une carte attend : c'est elle qui compte, même après une installation arrêtée
    const s = { ...avant, ...etat };
    if (s.etat === "proposee" || s.etat === "en_cours") s.refusee = false;
    if (s.etat !== "en_cours") s.annulation = false;
    if (s.etat === "absent" && avant.v && !avant.refusee && mode(avant) === "proposition") s.refusee = true;
    if (s.etat === "en_cours" && avant.etat === "en_cours" && avant.progression && s.progression)       // la barre ne recule pas
      s.progression = { ...s.progression, pourcent: Math.max(pourcentAffiche(avant.progression.pourcent), pourcentAffiche(s.progression.pourcent)) };
    S[id] = s;
    return s;
  }

  // --- le dessin --------------------------------------------------------------------------------------------------

  const ligne = (libelle, valeur, extra = "") => '<div class="inst-ligne' + extra + '"><dt>' + libelle + "</dt><dd>" + valeur + "</dd></div>";

  function infos(s) {
    const requise = Number(s.place_requise);
    const elements = (s.elements || []).length > 1
      ? '<ul class="inst-elements">' + s.elements.map((e) => "<li><span>" + esc(e.libelle) + "</span><b>" + octets(e.taille_octets) + "</b></li>").join("") + "</ul>" : "";
    const mentions = (s.mentions || []).length ? '<ul class="inst-mentions">' + s.mentions.map((m) => "<li>" + esc(m) + "</li>").join("") + "</ul>" : "";
    const vues = new Set(), sources = (s.sources || []).map(source).filter((x) => x && !vues.has(x.nom) && vues.add(x.nom));
    return '<dl class="inst-infos">'
      + (elements ? ligne(t("inst.ce_qui_est_telecharge", "Ce qui est téléchargé"), elements) : "")
      + (requise > 0 ? ligne(t("inst.place_demandee", "Place demandée"), t("inst.place_marge", "il en faut {requise} (marge comprise)", { requise: octets(requise) })) : "")
      + ligne(t("inst.licence", "Licence"), esc(s.licence || t("inst.non_precisee", "non précisée")) + mentions)
      + (sources.length ? ligne(t("inst.provenance", "Provenance"), sources.map((x) => '<a class="inst-source" href="' + esc(x.url) + '" target="_blank" rel="noopener noreferrer">' + esc(x.nom) + " " + ico("externe", 13) + "</a>").join(" · ")) : "")
      + "</dl>";
  }

  // Le résumé qui reste toujours en haut : la taille à télécharger et la place libre, en deux repères lisibles d'un coup d'œil.
  function resume(s) {
    const place = Number(s.place_libre), requise = Number(s.place_requise), manque = !!empechement(s) && place < requise;
    return '<ul class="inst-resume"><li><span>' + esc(t("inst.a_telecharger", "À télécharger")) + '</span><b>' + esc(s.taille_texte || octets(s.taille_octets)) + "</b></li>"
      + (Number.isFinite(place) && place >= 0 ? '<li class="' + (manque ? "manque" : "ok") + '"><span>' + esc(t("inst.place_libre", "Place libre")) + '</span><b>' + ico(manque ? "attention" : "coche", 18) + " " + octets(place) + "</b></li>" : "") + "</ul>";
  }

  function proposition(s) {
    const id = s.id, bloque = empechement(s);
    const v = s.v || { id: s.carte, agent: s.agent, fil: s.fil, cree_le: s.cree_le, nom: "", outil: "installer_outil", details: { genre: "installation" } };
    const portable = s.python_portable && s.python_portable.necessaire ? '<p class="inst-note">' + ico("boite", 18) + "<span>" + esc(s.python_portable.phrase || "") + "</span></p>" : "";
    return tete(v, t("inst.veut_installer", "<b>{agent}</b> veut installer <b>{nom}</b>", { agent: nomAgent(s), nom: esc(s.nom) }))
      + '<p class="dec-corps-texte inst-phrase">' + esc(s.phrase || "") + "</p>" + resume(s)
      + (bloque ? '<p class="inst-alerte" role="alert">' + ico("attention", 20) + "<span>" + esc(bloque) + "</span></p>" : "")
      + '<label class="inst-case"><input type="checkbox" data-inst-tous' + (s.tous ? " checked" : "") + "><span><b>" + esc(t("inst.donner_tous", "Donner cet outil à tous les agents")) + "</b>"
      + '<small>' + esc(t("inst.sinon_seul", "Sinon, seul l'agent qui l'a demandé peut s'en servir.")) + '</small></span></label>'
      + '<div class="dec-actions inst-actions">'
      + (bloque ? '<button type="button" class="dec-btn oui" data-inst-act="verifier">' + ico("lu", 20) + " " + esc(t("inst.verifier_nouveau", "Vérifier à nouveau")) + "</button>"
        : '<button type="button" class="dec-btn oui" data-inst-act="accepter">' + ico("coche", 20) + " " + esc(t("inst.accepter_installer", "Accepter et installer")) + "</button>")
      + '<button type="button" class="dec-btn non" data-inst-act="refuser">' + ico("croix", 20) + " " + esc(t("inst.refuser", "Refuser")) + "</button></div>"
      + '<p class="inst-rien">' + esc(t("inst.rien_avant_accord", "Rien n'est téléchargé avant ton accord.")) + '</p>'
      + '<details class="inst-details"><summary><span>' + esc(t("inst.details_resume", "Détails : licence, mentions et provenance")) + '</span>' + ico("chevron", 18) + "</summary>" + portable + infos(s) + "</details>";
  }

  const visage = (s, icone) => (s.agent && E.agents && E.agents[s.agent] ? av("agent:" + s.agent, 56) : '<span class="inst-pastille">' + ico(icone, 28) + "</span>");
  const entete = (s, genre, icone, titreHtml, sous = "") => '<div class="dec-haut"><span class="dec-genre">' + ico("boite", 16) + " " + esc(t("inst.badge.installation", "Installation")) + "</span>"
    + '<span class="inst-etat ' + genre + '">' + ico(icone, 15) + " " + t("inst.etat." + genre, { suivi: "En cours", erreur: "À reprendre", annulee: "Annulée", fini: "Installé", refuse: "Refusé" }[genre]) + "</span></div>"
    + '<div class="dec-qui"><span class="dec-av">' + visage(s, icone) + '</span><div class="dec-texte"><p class="dec-phrase">' + titreHtml + "</p>" + (sous ? '<p class="dec-ou">' + sous + "</p>" : "") + "</div></div>";

  function barre(p) {
    const ind = !p || p.indetermine, pc = pourcentAffiche(p && p.pourcent);
    return '<div class="inst-barre' + (ind ? " indet" : "") + '" role="progressbar" aria-label="' + esc(t("inst.progression_aria", "Progression de l'installation")) + '" aria-valuemin="0" aria-valuemax="100"'
      + (ind ? "" : ' aria-valuenow="' + pc + '"') + ' style="--p:' + (ind ? 100 : pc) + '%"><span></span></div>';
  }

  // Les étapes montrées en clair : jamais un nom de fichier ni de paquet. Trois étapes, quel que soit l'outil.
  const ETAPES = { preparation: [0, "Préparation"], telechargement: [1, "Téléchargement des fichiers de l'outil"], extraction: [1, "Mise en place des fichiers"],
    environnement: [2, "Préparation de l'environnement Python"], paquets: [3, "Installation des composants Python (plusieurs minutes)"] };
  const NB_ETAPES = 3;
  const etapeSuivi = (p) => (p && ETAPES[p.etape] ? t("inst.etape." + p.etape, ETAPES[p.etape][1]) : t("inst.etape.en_cours", "Installation en cours"));
  const numeroEtape = (p) => (p && ETAPES[p.etape] && ETAPES[p.etape][0] ? t("inst.numero_etape", "Étape {n} sur {total}", { n: ETAPES[p.etape][0], total: NB_ETAPES }) : "");

  function detailSuivi(p) {
    if (!p) return t("inst.preparation_suite", "Préparation…");
    const morceaux = [];
    // les octets ne se montrent que s'ils racontent la même histoire que le pourcentage (téléchargement seul, écart faible)
    if (p.etape === "telechargement" && !p.indetermine && Number(p.octets_total) > 0 && Math.abs(100 * Number(p.octets_faits) / Number(p.octets_total) - pourcentAffiche(p.pourcent)) <= 4)
      morceaux.push(t("inst.octets_sur", "{fait} sur {total}", { fait: octets(p.octets_faits), total: octets(p.octets_total) }));
    const v = vitesse(p.vitesse); if (v && p.etape === "telechargement") morceaux.push(v);
    const r = resteTexte(p.reste_s); if (r) morceaux.push(r);
    else if (!p.indetermine && p.etape === "telechargement") morceaux.push(t("inst.reste.calcul", "temps restant en calcul"));
    return morceaux.join(" · ");
  }
  const lectureSuivi = (p) => [numeroEtape(p), etapeSuivi(p)].filter(Boolean).join(", ") + (p && !p.indetermine ? " : " + pourcentAffiche(p.pourcent) + " %" : " : " + t("inst.en_cours_court", "en cours"));

  function suivi(s) {
    const p = s.progression, ind = !p || p.indetermine, annule = !!s.annulation;
    return entete(s, "suivi", "horloge", "<b>" + esc(s.nom) + "</b> " + (annule ? esc(t("inst.en_train_arreter", "est en train de s'arrêter")) : esc(t("inst.s_installe", "s'installe"))), annule ? esc(t("inst.fichiers_gardes", "Les fichiers déjà reçus sont gardés.")) : esc(t("inst.peut_quitter", "Tu peux quitter cet écran : l'installation continue.")))
      + '<div class="inst-suivi"><div class="inst-ligne-etape"><span class="inst-etape-bloc"><small class="inst-num">' + esc(annule ? "" : numeroEtape(p)) + '</small><b class="inst-etape">' + (annule ? t("inst.annulation_cours", "Annulation en cours…") : esc(etapeSuivi(p))) + '</b></span><span class="inst-pc' + (ind ? " texte" : "") + '">' + (ind ? t("inst.en_cours_points", "En cours…") : pourcentAffiche(p.pourcent) + " %") + "</span></div>"
      + barre(p) + '<p class="inst-detail">' + esc(annule ? t("inst.annulation_minute", "Cela peut prendre une minute : le morceau en cours est effacé proprement.") : detailSuivi(p)) + "</p>"
      + (ind && !annule ? '<p class="inst-calme">' + esc(t("inst.etape_sans_barre", "Cette étape peut durer quelques minutes, sans barre précise. Rien à faire de ton côté.")) + '</p>' : "") + "</div>"
      + '<span class="inst-sr" aria-live="polite" role="status">' + esc(annule ? t("inst.annulation_cours", "Annulation en cours…") : annonces[s.id] || lectureSuivi(p)) + "</span>"
      + (annule ? "" : '<div class="dec-actions inst-actions"><button type="button" class="dec-btn neutre" data-inst-act="annuler">' + ico("croix", 20) + " " + esc(t("inst.annuler_installation", "Annuler l'installation")) + "</button></div>");
  }

  function enErreur(s) {
    const annulee = s.etat === "annulee", interrompue = s.etat === "interrompu";
    const titreHtml = annulee ? t("inst.titre_annulee", "L'installation de <b>{nom}</b> est annulée", { nom: esc(s.nom) }) : interrompue ? t("inst.titre_interrompue", "L'installation de <b>{nom}</b> a été interrompue", { nom: esc(s.nom) })
      : t("inst.titre_arretee", "L'installation de <b>{nom}</b> s'est arrêtée", { nom: esc(s.nom) });
    const message = annulee ? t("inst.msg_annulee", "Les fichiers déjà reçus sont gardés : si tu reprends, ça repart de là.")
      : interrompue ? t("inst.msg_interrompue", "Flamou s'est arrêté pendant l'installation. Les fichiers déjà reçus sont gardés : ça repart de là.")
      : (s.erreur || s.message_clair || t("inst.msg_erreur_defaut", "Une erreur est survenue."));
    return entete(s, annulee ? "annulee" : "erreur", annulee ? "croix" : "attention", titreHtml)
      + (annulee ? '<p class="inst-neutre" role="status">' + esc(message) + "</p>" : '<p class="dec-raison" role="alert">' + esc(message) + "</p>")
      + '<div class="dec-actions inst-actions">'
      + (s.reprise_possible !== false ? '<button type="button" class="dec-btn oui" data-inst-act="reprendre">' + ico("lecture", 20) + " " + esc(t("inst.reprendre", "Reprendre")) + "</button>" : "")
      + (annulee ? "" : '<button type="button" class="dec-btn non" data-inst-act="annuler">' + ico("croix", 20) + " " + esc(t("inst.annuler", "Annuler")) + "</button>") + "</div>";
  }

  function replie(s, ok) {
    if (ok && !s.fraiche) return '<p class="inst-mini">' + ico("coche", 16) + "<span><b>" + esc(s.nom) + "</b> " + esc(t("inst.installe_court", "installé")) + "</span></p>";
    const corps = '<span class="inst-coche">' + ico(ok ? "coche" : "croix", 20) + "</span><div><b>"
      + (ok ? esc(t("inst.nom_installe", "{nom} installé", { nom: s.nom })) : esc(t("inst.refusee", "Installation refusée"))) + "</b><span>"
      + (ok ? (s.lancement_en_cours ? esc(t("inst.agent_reprend", "L'agent reprend son travail avec cet outil.")) : esc(t("inst.outil_pret", "L'outil est prêt à servir.")))
        : esc(t("inst.rien_telecharge", "{nom} : rien n'a été téléchargé.", { nom: s.nom }))) + "</span></div>";
    return ok ? '<button type="button" class="inst-replie ok" data-inst-act="plier" aria-label="' + esc(t("inst.reduire_carte_aria", "{nom} installé. Réduire cette carte", { nom: s.nom })) + '">' + corps + "</button>"
      : '<div class="inst-replie non">' + corps + "</div>";
  }

  function carte(s) {
    const m = mode(s);
    const corps = m === "suivi" ? suivi(s) : m === "erreur" ? enErreur(s) : m === "fini" ? replie(s, true) : m === "refuse" ? replie(s, false) : proposition(s);
    const replieClasse = m === "fini" || m === "refuse";
    return '<div class="carte ' + (replieClasse ? "inst-compacte" : "dec-carte" + (m === "proposition" ? "" : " inst-vivante")) + ' inst" data-inst="' + esc(s.id) + '" data-mode="' + m + '" role="group" aria-label="' + esc(t("inst.carte_aria", "Installation de {nom}", { nom: s.nom })) + '">' + corps + "</div>";
  }

  // La carte d'une validation de genre « installation » (dans le fil et dans « À décider »).
  function html(v) {
    const d = v.details || {};
    const s = fusionner(d.id, { ...d, id: d.id, etat: S[d.id] && S[d.id].etat === "en_cours" ? "en_cours" : "proposee",
      carte: v.id, agent: v.agent || d.agent, fil: v.fil || d.fil, cree_le: v.cree_le, v, tous: S[d.id]?.tous ?? !!d.donner_a_tous });
    return carte(s);
  }

  function dessiner(id) {
    const s = S[id];
    if (!s) return;
    document.querySelectorAll('.inst[data-inst="' + CSS.escape(id) + '"]').forEach((el) => {
      const avant = el.dataset.mode, focus = document.activeElement && el.contains(document.activeElement) ? document.activeElement.dataset.instAct : null;
      el.outerHTML = carte(s);
      if (focus && avant !== mode(s)) {
        const neuf = document.querySelector('.inst[data-inst="' + CSS.escape(id) + '"] [data-inst-act]');
        neuf?.focus({ preventScroll: true });
      }
    });
  }

  // Pendant le téléchargement : on ne redessine pas la carte, on met à jour la barre et les textes (une fois par seconde au plus).
  function majSuivi(id) {
    const s = S[id], p = s.progression;
    document.querySelectorAll('.inst[data-inst="' + CSS.escape(id) + '"]').forEach((el) => {
      const b = el.querySelector(".inst-barre");
      if (el.dataset.mode !== "suivi" || !b || b.classList.contains("indet") !== (!p || !!p.indetermine)) return void (el.dataset.mode = "", dessiner(id));
      const pc = pourcentAffiche(p.pourcent);
      if (s.annulation) return;
      el.querySelector(".inst-etape").textContent = etapeSuivi(p);
      el.querySelector(".inst-num").textContent = numeroEtape(p);
      el.querySelector(".inst-pc").textContent = p.indetermine ? t("inst.en_cours_points", "En cours…") : pc + " %";
      el.querySelector(".inst-pc").classList.toggle("texte", !!p.indetermine);
      el.querySelector(".inst-detail").textContent = detailSuivi(p);
      if (!p.indetermine) { b.style.setProperty("--p", pc + "%"); b.setAttribute("aria-valuenow", String(pc)); }
      const lecture = lectureSuivi(p).replace(/ : \d+ %| : en cours/, "") + (p.indetermine ? " : " + t("inst.en_cours_court", "en cours") : " : " + Math.floor(pc / 10) * 10 + " %");
      if (annonces[id] !== lecture) { annonces[id] = lecture; const z = el.querySelector(".inst-sr"); if (z) z.textContent = lectureSuivi(p).replace(/ : \d+ %/, " : " + (p.indetermine ? "en cours" : Math.floor(pc / 10) * 10 + " %")); }
    });
  }

  // --- ce que le serveur annonce ----------------------------------------------------------------------------------

  function recevoir(d) {
    const id = d.id_installation;
    if (!id) return;
    if (!S[id]) { api("/api/installations/" + encodeURIComponent(id)).then((e) => { fusionner(id, e); appliquer(d); }).catch(() => {}); return; }
    appliquer(d);
  }

  function appliquer(d) {
    const id = d.id_installation, s = S[id];
    if (!s) return;
    if (d.type === "installation_proposee") fusionner(id, { ...d, etat: "proposee", refusee: false });
    else if (d.type === "installation_progression") {
      const { type, id_installation, ...p } = d;
      fusionner(id, { etat: "en_cours", progression: p });
      const maintenant = Date.now();
      if (maintenant - (dernierDessin[id] || 0) < 900) { clearTimeout(minuteurs[id]); minuteurs[id] = setTimeout(() => { dernierDessin[id] = Date.now(); majSuivi(id); }, 900); return; }
      dernierDessin[id] = maintenant;
      if (!document.querySelector('.inst[data-inst="' + CSS.escape(id) + '"][data-mode="suivi"]')) return dessiner(id);
      return majSuivi(id);
    } else if (d.type === "installation_terminee") {
      fusionner(id, { etat: "pret", progression: null, annulation: false, lancement_en_cours: !!d.lancement_en_cours, fraiche: true });
      setTimeout(() => { if (S[id] && S[id].fraiche) { S[id].fraiche = false; dessiner(id); } }, 8000);
    }
    else if (d.type === "installation_erreur") fusionner(id, { etat: d.annulee ? "annulee" : "echec", progression: null, erreur: d.message_clair || "", reprise_possible: d.reprise_possible !== false });
    else if (d.type === "installation_refusee") fusionner(id, { etat: "absent", refusee: true });
    else return;
    clearTimeout(minuteurs[id]);
    dessiner(id);
  }

  // Relire tout depuis le serveur : au chargement, au retour sur l'application, et pour les cartes d'un autre appareil.
  async function synchro() {
    const { installations: liste } = await api("/api/installations");
    liste.forEach((e) => fusionner(e.id, e));
    liste.forEach((e) => dessiner(e.id));
    return liste;
  }

  // Au rechargement : la carte d'une installation déjà acceptée n'est plus « en attente », mais son annonce reste dans le fil.
  // On la remplace par l'état réel, pour la dernière annonce de chaque outil seulement. éléments : { el, texte, refusee }.
  async function reprendre(elements) {
    const candidats = elements.map((x) => ({ ...x, nom: (x.texte.match(/veut installer (.+?) sur ce PC/) || [])[1] })).filter((x) => x.nom && !x.refusee);
    if (!candidats.length) return;
    let liste;
    try { liste = (await api("/api/installations")).installations; } catch (er) { return; }
    const dernier = new Map(candidats.map((x) => [x.nom, x]));
    for (const x of dernier.values()) {
      const e = liste.find((y) => y.nom === x.nom);
      if (!e || !["en_cours", "pret", ...ERREURS].includes(e.etat)) continue;
      const agent = x.agent;
      const s = fusionner(e.id, { ...e, agent: S[e.id]?.agent || agent, tous: S[e.id]?.tous });
      x.el.innerHTML = carte(s);
    }
    liste.forEach((e) => { if (S[e.id]) fusionner(e.id, e); });
  }

  // --- les clics --------------------------------------------------------------------------------------------------

  async function agir(bouton) {
    const el = bouton.closest(".inst"), id = el.dataset.inst, act = bouton.dataset.instAct, s = S[id];
    if (!s) return;
    const poster = (route, corps) => api("/api/installations/" + encodeURIComponent(id) + "/" + route, { methode: "POST", corps });
    if (act === "plier") { s.fraiche = false; return dessiner(id); }
    el.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    if (act === "annuler" && s.etat === "en_cours") { s.annulation = true; dessiner(id); }      // on le dit tout de suite : l'arrêt peut prendre une minute
    try {
      let r;
      if (act === "verifier") r = await api("/api/installations/" + encodeURIComponent(id));
      else if (act === "accepter") r = await poster("accepter", { tous_agents: !!s.tous });
      else if (act === "refuser") r = await poster("refuser");
      else if (act === "annuler") r = await poster("annuler");
      else if (act === "reprendre") r = await poster("reprendre");
      if (r) {
        const mis = fusionner(id, { ...r, carte: null, progression: r.progression || null });
        if (act === "accepter" && mis.etat !== "en_cours" && mis.etat !== "pret") mis.etat = "en_cours";      // l'accord est donné : le suivi commence tout de suite
        if (act === "refuser") mis.refusee = true;
        if (act === "accepter") toast(t("inst.toast_lancee", "Installation lancée : tu peux continuer, la carte te tient au courant."));
      }
    } catch (er) { s.annulation = false; erreur(er); }
    dessiner(id);
  }

  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-inst-act]");
    if (b && !b.disabled) agir(b);
  });
  document.addEventListener("change", (e) => {
    const c = e.target.closest("[data-inst-tous]");
    if (!c) return;
    const id = c.closest(".inst").dataset.inst;
    if (S[id]) S[id].tous = c.checked;
    document.querySelectorAll('.inst[data-inst="' + CSS.escape(id) + '"] [data-inst-tous]').forEach((x) => { x.checked = c.checked; });
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden && document.querySelector(".inst")) synchro().catch(() => {}); });

  // Les installations qui ne sont pas à décider mais à suivre : pour « À décider ».
  async function actives() {
    const { installations: liste } = await api("/api/installations");
    liste.forEach((e) => fusionner(e.id, e));
    return liste.filter((e) => e.etat === "en_cours" || e.etat === "echec" || e.etat === "interrompu").map((e) => carte(S[e.id]));
  }

  return { html, recevoir, synchro, reprendre, actives, etat: (id) => S[id] };
}
