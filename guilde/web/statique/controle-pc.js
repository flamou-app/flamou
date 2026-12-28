import { t } from "./i18n.js";
// Présence de l'agent qui contrôle le PC : son vrai avatar 3D (avatars3d.js, repli SVG automatique)
// quitte sa place (campement ou colonne de gauche) et marche jusqu'au coin bas-droit pour travailler,
// puis rentre à pied une fois terminé. Fonctionne dans l'app web et dans la fenêtre transparente Tauri.

import { avatar } from "/s/avatars.js";

export const OUTILS_PC = new Set([
  "bureau_lire",
  "bureau_voir",
  "bureau_agir",
  "bureau_guider",
  "pc_chercher",
  "pc_lister",
  "pc_deplacer",
  "pc_lire",
  "pc_ecrire",
  "pc_presse_papiers",
  "ouvrir_sur_pc",
  "terminal",
]);

const CATALOGUE = {
  bureau_lire: { titre: "Lit l'écran", activite: "navigue", geste: "penche" },
  bureau_voir: { titre: "Observe l'écran", activite: "navigue", geste: "penche" },
  bureau_agir: { titre: "Agit sur le bureau", activite: "ecrit", geste: "hoche" },
  bureau_guider: { titre: "Guide sur l'écran", activite: "attend", geste: "hoche" },
  pc_chercher: { titre: "Cherche sur le PC", activite: "navigue", geste: "penche" },
  pc_lister: { titre: "Explore un dossier", activite: "navigue", geste: "penche" },
  pc_deplacer: { titre: "Déplace un fichier", activite: "range", geste: "hoche" },
  pc_lire: { titre: "Lit un fichier", activite: "ecrit", geste: "penche" },
  pc_ecrire: { titre: "Modifie un fichier", activite: "ecrit", geste: "hoche" },
  pc_presse_papiers: { titre: "Utilise le presse-papiers", activite: "ecrit", geste: "hoche" },
  ouvrir_sur_pc: { titre: "Ouvre sur le PC", activite: "navigue", geste: "hoche" },
  terminal: { titre: "Exécute une commande", activite: "ecrit", geste: "hoche" },
};

const DELAI_RETRAIT_MS = 2500;
const DELAI_SORTIE_MS = 220;
const DELAI_SECURITE_MS = 90000;
const DUREE_GUIDE_DEFAUT_MS = 6000;

function tronquer(texte, max = 52) {
  const propre = String(texte ?? "").replace(/\s+/g, " ").trim();
  if (!propre) return "";
  return propre.length > max ? propre.slice(0, max - 1).trimEnd() + "…" : propre;
}

export function libelleOutilPC(etape = {}) {
  const rawMeta = CATALOGUE[etape.nom] || { titre: "Travaille sur le PC", activite: "ecrit", geste: "hoche" };
  const meta = { ...rawMeta, titre: CATALOGUE[etape.nom] ? t("cpc.outil." + etape.nom, rawMeta.titre) : t("cpc.outil.defaut", rawMeta.titre) };
  const morceaux = [];
  if (etape.application) morceaux.push(etape.application);
  if (etape.action && etape.action !== etape.nom) morceaux.push(etape.action);
  if (etape.cible) morceaux.push(etape.cible);
  else if (etape.chemin) morceaux.push(etape.chemin);
  return {
    titre: meta.titre,
    detail: tronquer(morceaux.join(" · "), 52),
    activite: meta.activite,
    geste: meta.geste,
  };
}

function parserDetail(d) {
  if (!d) return {};
  if (typeof d.texte === "string" && d.texte.trim().startsWith("{")) {
    try { return JSON.parse(d.texte); } catch { return {}; }
  }
  if (d.detail && typeof d.detail === "object") return d.detail;
  return d;
}

function dansEcran(r) {
  if (!r || r.width < 16 || r.height < 16) return false;
  const cx = r.left + r.width / 2;
  const cy = r.top + r.height / 2;
  return cx >= 0 && cx <= (window.innerWidth || 1280) && cy >= 0 && cy <= (window.innerHeight || 720);
}

function selecteurAgent(id) {
  return '[data-agent="' + CSS.escape(id) + '"]';
}

/** La fenêtre transparente était cachée : sa vraie place (sous la barre du haut) n'est connue qu'une fois affichée. On décale alors ce qui est dessiné. */
export function recalerSurEcran(noeud, sx, sy) {
  const caler = () => {
    const dx = sx - (window.screenX || 0), dy = sy - (window.screenY || 0);
    for (const n of noeud.children) { n.style.marginLeft = dx + "px"; n.style.marginTop = dy + "px"; }
  };
  for (const ms of [60, 200, 600, 1500]) setTimeout(caler, ms);
}

export function controlePC({ E, esc, calme, relief = () => null, surVisibilite = null, modeOverlay = false }) {
  const actifs = new Map();
  const absents = new Set();        // agents partis de leur place (marche aller, travail PC ou marche retour)
  const trajets = new Map();        // agent -> { el, anim, sens }
  let noeud = null;
  let agentAffiche = "";
  let activiteAffichee = "";
  let chronoRetrait = 0;
  let chronoSortie = 0;
  let noeudGuide = null;
  let chronoGuide = 0;
  let chronoGuideSortie = 0;
  let derniereVisibilite = false;
  let obsAbsences = null;

  const tailleAvatar = () => (modeOverlay ? 92 : 76);
  const estVisible = () => Boolean(
    (noeud && !noeud.classList.contains("sortie")) ||
    (noeudGuide && !noeudGuide.classList.contains("sortie")) ||
    trajets.size > 0
  );

  function signalerVisibilite() {
    const v = estVisible();
    if (v !== derniereVisibilite) {
      derniereVisibilite = v;
      try { surVisibilite?.(v); } catch { /* optionnel */ }
    }
  }

  function ficheAgent(id, nomSecours) {
    const connu = E?.agents?.[id];
    if (connu) return connu;
    return { id: id || "majordome", nom: nomSecours || id || t("cpc.agent", "Agent"), avatar: null };
  }

  function dernierActif() {
    let choisi = null;
    for (const item of actifs.values()) {
      if (!choisi || item.depuis >= choisi.depuis) choisi = item;
    }
    return choisi;
  }

  function appliquerAbsences() {
    if (modeOverlay) return;
    document.querySelectorAll("#cote .ligne-agent[data-agent], #place-feu .autour[data-agent], #place-feu .forge-perso[data-agent]").forEach((el) => {
      const absent = absents.has(el.dataset.agent || "");
      el.classList.toggle("en-mission-pc", absent);
    });
    // En-tête de conversation et fiche de droite : un seul personnage vivant à l'écran.
    document.querySelectorAll("#titre .avatar[data-agent], #panneau .avatar[data-agent]").forEach((el) => {
      el.classList.toggle("en-mission-pc", absents.has(el.dataset.agent || ""));
    });
  }

  function gererObserverAbsences() {
    if (modeOverlay) return;
    if (absents.size > 0 && !obsAbsences && document.body) {
      obsAbsences = new MutationObserver(() => {
        if (absents.size > 0) appliquerAbsences();
      });
      obsAbsences.observe(document.body, { childList: true, subtree: true });
    } else if (absents.size === 0 && obsAbsences) {
      obsAbsences.disconnect();
      obsAbsences = null;
    }
  }

  function marquerAbsent(id) {
    if (!id || modeOverlay) return;
    absents.add(id);
    gererObserverAbsences();
    appliquerAbsences();
  }

  function libererAbsent(id) {
    if (!id || modeOverlay) return;
    if (trajets.has(id)) return;
    for (const item of actifs.values()) {
      if (item.agent === id) return;
    }
    if (agentAffiche === id && noeud && !noeud.classList.contains("sortie")) return;
    absents.delete(id);
    appliquerAbsences();
    gererObserverAbsences();
  }

  // Cherche l'emplacement visible d'où l'agent doit partir (ou revenir) :
  // 1) sur le campement si la vue campement est affichée et l'agent y est visible ;
  // 2) dans la colonne de gauche si elle est ouverte et visible (pas masquée/repliée ni mobile) ;
  // 3) sinon null (apparition/disparition directe propre en bas à droite).
  function trouverOrigine(agentId) {
    if (modeOverlay || !agentId) return null;
    const sel = selecteurAgent(agentId);

    if (document.body.classList.contains("au-feu")) {
      const camp = document.querySelector("#place-feu");
      if (camp) {
        const avCamp = camp.querySelector(".autour" + sel + " > .avatar, .forge-perso" + sel + " > .avatar");
        if (avCamp) {
          const r = avCamp.getBoundingClientRect();
          if (dansEcran(r)) return { rect: r, origine: "campement" };
        }
      }
    }

    const cote = document.querySelector("#cote");
    if (cote && !cote.hidden && !cote.inert && !document.body.classList.contains("colonne-repliee")) {
      const styleCote = getComputedStyle(cote);
      const rc = cote.getBoundingClientRect();
      if (styleCote.display !== "none" && styleCote.visibility !== "hidden" && rc.width >= 30 && rc.right > 0) {
        const avCote = cote.querySelector(".ligne-agent" + sel + " > .avatar");
        if (avCote && !avCote.closest("[hidden]")) {
          const r = avCote.getBoundingClientRect();
          const cy = r.top + r.height / 2;
          if (dansEcran(r) && cy >= rc.top && cy <= rc.bottom) {
            return { rect: r, origine: "colonne" };
          }
        }
      }
    }

    return null;
  }

  function annulerTrajet(agentId) {
    const t = trajets.get(agentId);
    if (!t) return null;
    const rectCourant = t.el.getBoundingClientRect();
    trajets.delete(agentId);
    try { t.anim.cancel(); } catch { /* ignore */ }
    t.el.remove();
    signalerVisibilite();
    return dansEcran(rectCourant) ? rectCourant : null;
  }

  function animerTrajet({ agent, fiche, depart, arrivee, sensTrajet, surFin }) {
    annulerTrajet(agent);
    const taille = tailleAvatar();
    const x0 = depart.left + depart.width / 2;
    const y0 = depart.top + depart.height / 2;
    const x1 = arrivee.left + arrivee.width / 2;
    const y1 = arrivee.top + arrivee.height / 2;
    const dx = x1 - x0;
    const dy = y1 - y0;
    const dist = Math.hypot(dx, dy);

    if (dist < 18 || calme() || typeof Element.prototype.animate !== "function") {
      surFin?.();
      return false;
    }

    const marcheur = document.createElement("div");
    marcheur.className = "controle-pc-marcheur";
    marcheur.dataset.agent = agent;
    marcheur.dataset.sens = sensTrajet;
    marcheur.setAttribute("aria-hidden", "true");
    marcheur.style.left = Math.round(x0 - taille / 2) + "px";
    marcheur.style.top = Math.round(y0 - taille / 2) + "px";
    marcheur.style.width = taille + "px";
    marcheur.style.height = taille + "px";
    marcheur.innerHTML = avatar(fiche, "navigue", taille);
    document.body.append(marcheur);

    const s0 = Math.max(0.4, Math.min(1.25, depart.width / taille));
    const s1 = Math.max(0.4, Math.min(1.25, arrivee.width / taille));
    const sens = dx >= 0 ? 1 : -1;
    const duree = Math.max(850, Math.min(1050, Math.round(560 + dist * 0.5)));
    const pas = Math.max(4, Math.min(9, Math.round(dist / 85)));
    const n = pas * 5;
    // Légère courbe naturelle pour un déplacement vivant (jamais un rail rigide)
    const arcY = Math.min(28, dist * 0.05) * (dy >= 0 ? -1 : 1);

    const cles = [];
    for (let i = 0; i <= n; i++) {
      const u = i / n;
      // Départ et arrivée en douceur (easeInOutSine) ; sautillement enveloppé, nul aux extrémités.
      const e = -(Math.cos(Math.PI * u) - 1) / 2;
      const env = Math.sin(u * Math.PI);
      const saut = Math.abs(Math.sin(u * pas * Math.PI)) * env;
      const tx = dx * e;
      const ty = dy * e + arcY * Math.sin(u * Math.PI) - saut * 8.5;
      const ech = s0 + (s1 - s0) * e;
      const rot = (Math.sin(u * pas * Math.PI) * 5.2 + sens * 3.8) * env;
      const sx = ech * (1 - 0.035 * saut);
      const sy = ech * (1 + 0.045 * saut);
      cles.push({
        transform: "translate3d(" + tx.toFixed(1) + "px, " + ty.toFixed(1) + "px, 0) rotate(" + rot.toFixed(1) + "deg) scale(" + sx.toFixed(3) + ", " + sy.toFixed(3) + ")",
      });
    }

    const anim = marcheur.animate(cles, { duration: duree, easing: "linear", fill: "forwards" });
    // Le montage de l'avatar coûte un frame : on démarre l'horloge au frame suivant, depuis t = 0.
    anim.pause();
    requestAnimationFrame(() => requestAnimationFrame(() => {
      if (trajets.get(agent) === entree) anim.play();
    }));
    const entree = { el: marcheur, anim, sens: sensTrajet };
    trajets.set(agent, entree);
    signalerVisibilite();

    const avEl = marcheur.querySelector(".avatar");
    try {
      relief()?.tournerVers?.(avEl, { x: x1, y: y1 }, duree / 1000);
      relief()?.faireGeste?.(agent, "sautille", sens);
    } catch { /* optionnel */ }

    const finir = () => {
      if (trajets.get(agent) !== entree) return;
      trajets.delete(agent);
      marcheur.remove();
      signalerVisibilite();
      surFin?.();
    };
    anim.onfinish = finir;
    anim.oncancel = () => {
      if (trajets.get(agent) !== entree) return;
      trajets.delete(agent);
      marcheur.remove();
      signalerVisibilite();
    };
    return true;
  }

  function nettoyerRetrait() {
    clearTimeout(chronoRetrait); chronoRetrait = 0;
    clearTimeout(chronoSortie); chronoSortie = 0;
  }

  function retirerNoeud(immediat = false) {
    clearTimeout(chronoSortie); chronoSortie = 0;
    const ancienAgent = agentAffiche;
    if (!noeud) {
      if (ancienAgent) libererAbsent(ancienAgent);
      signalerVisibilite();
      return;
    }

    const zoneAv = noeud.querySelector(".controle-pc-avatar");
    const departRect = zoneAv ? zoneAv.getBoundingClientRect() : null;
    const destination = (!immediat && !calme() && !modeOverlay && ancienAgent) ? trouverOrigine(ancienAgent) : null;

    if (destination && departRect && dansEcran(departRect)) {
      const fiche = ficheAgent(ancienAgent);
      noeud.remove();
      noeud = null;
      agentAffiche = "";
      activiteAffichee = "";
      animerTrajet({
        agent: ancienAgent,
        fiche,
        depart: departRect,
        arrivee: destination.rect,
        sensTrajet: "retour",
        surFin: () => libererAbsent(ancienAgent),
      });
      signalerVisibilite();
      return;
    }

    if (immediat || calme()) {
      noeud.remove();
      noeud = null;
      agentAffiche = "";
      activiteAffichee = "";
      if (ancienAgent) libererAbsent(ancienAgent);
      signalerVisibilite();
      return;
    }

    noeud.classList.add("sortie");
    signalerVisibilite();
    chronoSortie = setTimeout(() => {
      chronoSortie = 0;
      if (noeud) { noeud.remove(); noeud = null; }
      agentAffiche = "";
      activiteAffichee = "";
      if (ancienAgent) libererAbsent(ancienAgent);
      signalerVisibilite();
    }, DELAI_SORTIE_MS);
  }

  function afficher(item, termine = false) {
    nettoyerRetrait();
    const a = ficheAgent(item.agent, item.nom);
    const nom = a.nom || item.nom || item.agent;
    const activite = termine ? "repos" : (item.activite || "ecrit");
    const nb = actifs.size;
    const precedentAgent = agentAffiche;
    const nouveauPersonnage = precedentAgent !== a.id || !noeud;

    // Si un trajet retour était en cours pour cet agent, on repart de sa position actuelle.
    const rectInterrompu = nouveauPersonnage ? annulerTrajet(a.id) : null;
    marquerAbsent(a.id);

    // Si on change d'agent affiché, l'ancien est libéré s'il n'a plus d'outil actif.
    if (precedentAgent && precedentAgent !== a.id) {
      libererAbsent(precedentAgent);
    }

    if (!noeud) {
      noeud = document.createElement("aside");
      noeud.className = "controle-pc" + (modeOverlay ? " mode-overlay" : "");
      noeud.setAttribute("role", "status");
      noeud.setAttribute("aria-live", "polite");
      noeud.innerHTML =
        '<div class="controle-pc-scene" aria-hidden="true"><div class="controle-pc-halo"></div><div class="controle-pc-avatar"></div></div>' +
        '<div class="controle-pc-carte">' +
          '<div class="controle-pc-tete"><span class="controle-pc-point"></span><strong class="controle-pc-nom"></strong><span class="controle-pc-tag"></span></div>' +
          '<div class="controle-pc-action"></div>' +
          '<div class="controle-pc-detail" hidden></div>' +
        '</div>';
      document.body.append(noeud);
    }

    noeud.classList.remove("sortie");
    noeud.classList.toggle("termine", termine);
    noeud.dataset.agent = a.id;
    noeud.dataset.outil = item.nomOutil || "";

    const zoneAv = noeud.querySelector(".controle-pc-avatar");
    if (agentAffiche !== a.id || !zoneAv.firstElementChild) {
      zoneAv.innerHTML = avatar(a, activite, tailleAvatar());
      agentAffiche = a.id;
      activiteAffichee = activite;
    } else if (activiteAffichee !== activite) {
      const avEl = zoneAv.querySelector(".avatar");
      if (avEl) {
        avEl.className = avEl.className.replace(/\bav-\S+/g, "").trim() + " av-" + activite;
      }
      activiteAffichee = activite;
    }

    noeud.querySelector(".controle-pc-nom").textContent = nom;
    noeud.querySelector(".controle-pc-tag").textContent = termine
      ? t("cpc.termine", "Terminé")
      : (nb > 1 ? t("cpc.controle_nb", "Contrôle le PC · {n}", { n: nb }) : t("cpc.controle", "Contrôle le PC"));
    noeud.querySelector(".controle-pc-action").textContent = item.titre;
    const det = noeud.querySelector(".controle-pc-detail");
    if (item.detail) {
      det.textContent = item.detail;
      det.hidden = false;
    } else {
      det.textContent = "";
      det.hidden = true;
    }

    // Marche d'approche depuis le campement ou la colonne de gauche lors de l'arrivée d'un agent.
    if (nouveauPersonnage && !termine && !calme() && !modeOverlay) {
      const origine = rectInterrompu ? { rect: rectInterrompu, origine: "trajet" } : trouverOrigine(a.id);
      // Pas d'animation d'entrée sur la carte : la cible mesurée doit être sa position finale exacte.
      if (origine) noeud.classList.add("arrivee-marche");
      const cibleRect = zoneAv.getBoundingClientRect();
      if (origine && dansEcran(cibleRect)) {
        noeud.classList.add("en-marche");
        const lance = animerTrajet({
          agent: a.id,
          fiche: a,
          depart: origine.rect,
          arrivee: cibleRect,
          sensTrajet: "aller",
          surFin: () => {
            if (noeud && agentAffiche === a.id) {
              noeud.classList.remove("en-marche");
              if (!calme()) {
                try { relief()?.faireGeste?.(a.id, item.geste || "hoche"); } catch { /* optionnel */ }
              }
            }
          },
        });
        if (!lance) noeud.classList.remove("en-marche");
      } else {
        noeud.classList.remove("en-marche");
      }
    }

    signalerVisibilite();
  }

  function retirerGuide(immediat = false) {
    clearTimeout(chronoGuide); chronoGuide = 0;
    clearTimeout(chronoGuideSortie); chronoGuideSortie = 0;
    if (!noeudGuide) { signalerVisibilite(); return; }
    if (immediat || calme()) {
      noeudGuide.remove();
      noeudGuide = null;
      signalerVisibilite();
      return;
    }
    noeudGuide.classList.add("sortie");
    signalerVisibilite();
    chronoGuideSortie = setTimeout(() => {
      chronoGuideSortie = 0;
      if (noeudGuide) { noeudGuide.remove(); noeudGuide = null; }
      signalerVisibilite();
    }, DELAI_SORTIE_MS);
  }

  function guider(ev) {
    if (!ev || typeof ev !== "object") return;
    clearTimeout(chronoGuide); chronoGuide = 0;
    clearTimeout(chronoGuideSortie); chronoGuideSortie = 0;

    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 720;
    const r = modeOverlay && ev.repere === "ecran" ? window.devicePixelRatio || 1 : 1;       // écran agrandi à 150 % : pixels de l'écran → de la page
    const l = Math.max(20, Math.round((Number(ev.largeur) || 44) / r));
    const h = Math.max(20, Math.round((Number(ev.hauteur) || 36) / r));
    let x = Math.round((Number(ev.x) || 0) / r);
    let y = Math.round((Number(ev.y) || 0) / r);
    if (modeOverlay) {       // position donnée dans l'écran ; la fenêtre commence sous la barre du haut
      x -= Math.round(window.screenX || 0);
      y -= Math.round(window.screenY || 0);
    } else {
      x = Math.max(8, Math.min(x, Math.max(8, vw - l - 8)));
      y = Math.max(8, Math.min(y, Math.max(8, vh - h - 8)));
    }

    if (!noeudGuide) {
      noeudGuide = document.createElement("div");
      noeudGuide.className = "controle-guide";
      noeudGuide.setAttribute("aria-live", "polite");
      document.body.append(noeudGuide);
    }
    noeudGuide.classList.remove("sortie");

    const auDessus = y > 96;
    const libelle = String(ev.libelle || "").trim();
    const conseil = String(ev.conseil || "").trim();
    const appli = String(ev.application || "").trim();
    const bulleX = Math.max(12, Math.min(x, vw - 292));
    const bulleY = auDessus ? Math.max(12, y - 12) : Math.min(vh - 16, y + h + 12);

    const cadre = '<div class="controle-guide-cadre" style="left:' + x + "px;top:" + y + "px;width:" + l + "px;height:" + h + 'px"></div>';
    const bulle = (libelle || conseil)
      ? '<div class="controle-guide-bulle ' + (auDessus ? "haut" : "bas") + '" style="left:' + bulleX + "px;top:" + bulleY + 'px">' +
        (appli ? '<div class="controle-guide-app">' + esc(appli) + "</div>" : "") +
        (libelle ? '<div class="controle-guide-titre">' + esc(libelle) + "</div>" : "") +
        (conseil ? '<div class="controle-guide-texte">' + esc(conseil) + "</div>" : "") +
        "</div>"
      : "";
    noeudGuide.innerHTML = cadre + bulle;

    const sx = window.screenX || 0, sy = window.screenY || 0;
    signalerVisibilite();
    if (modeOverlay) recalerSurEcran(noeudGuide, sx, sy);
    const duree = Math.max(1200, Math.min(Number(ev.duree_ms) || DUREE_GUIDE_DEFAUT_MS, 30000));
    chronoGuide = setTimeout(() => retirerGuide(false), duree);
  }

  function terminerCle(cle, item) {
    const existant = actifs.get(cle) || item;
    if (existant?.chronoSecurite) clearTimeout(existant.chronoSecurite);
    actifs.delete(cle);
    const suivant = dernierActif();
    if (suivant) {
      afficher(suivant, false);
    } else if (existant && noeud) {
      afficher(existant, true);
      const delai = typeof item?.delaiRetrait === "number"
        ? Math.max(0, item.delaiRetrait)
        : (typeof existant?.delaiRetrait === "number" ? Math.max(0, existant.delaiRetrait) : DELAI_RETRAIT_MS);
      chronoRetrait = setTimeout(() => retirerNoeud(false), delai);
    } else if (existant?.agent) {
      libererAbsent(existant.agent);
    }
  }

  function evenement(d) {
    if (!d || typeof d !== "object") return;
    if (d.type === "guide_surligner") {
      guider(parserDetail(d));
      return;
    }
    if (d.type !== "outil") return;
    const e = parserDetail(d);
    if (!e || !OUTILS_PC.has(e.nom)) return;

    const agent = (d.auteur || "").replace(/^agent:/, "") || d.agent || "majordome";
    const cle = agent + ":" + (e.id || e.nom);
    const etat = String(e.etat || "debut").toLowerCase();
    const fini = etat === "fin" || etat === "fini" || etat === "ok" || etat === "erreur" || etat === "annule";
    const info = libelleOutilPC(e);

    if (fini) {
      terminerCle(cle, {
        cle,
        agent,
        nom: d.nom || agent,
        nomOutil: e.nom,
        ...info,
        delaiRetrait: typeof e.delai_retrait_ms === "number" ? e.delai_retrait_ms : undefined,
        depuis: Date.now(),
      });
      return;
    }

    const precedent = actifs.get(cle);
    if (precedent?.chronoSecurite) clearTimeout(precedent.chronoSecurite);
    const item = {
      cle,
      agent,
      nom: d.nom || E?.agents?.[agent]?.nom || agent,
      nomOutil: e.nom,
      titre: info.titre,
      detail: info.detail,
      activite: info.activite,
      geste: info.geste,
      delaiRetrait: typeof e.delai_retrait_ms === "number" ? e.delai_retrait_ms : undefined,
      depuis: Date.now(),
      chronoSecurite: setTimeout(() => terminerCle(cle), DELAI_SECURITE_MS),
    };
    actifs.set(cle, item);
    afficher(item, false);
    if (!calme() && !trajets.has(agent)) {
      try { relief()?.faireGeste?.(agent, info.geste); } catch { /* optionnel */ }
    }
  }

  function simuler(opts = {}) {
    const ids = Object.keys(E?.agents || {});
    const agent = opts.agent || ids.find((id) => id !== "forgeron" && id !== "majordome") || ids[0] || "modeleur";
    const nom = opts.nom || E?.agents?.[agent]?.nom || (agent.charAt(0).toUpperCase() + agent.slice(1)).replace(/[-_]+/g, " ");
    const outil = opts.outil && OUTILS_PC.has(opts.outil) ? opts.outil : "bureau_agir";
    const id = opts.id || "apercu-" + Math.random().toString(36).slice(2, 7);
    const detail = {
      id,
      nom: outil,
      etat: "debut",
      action: opts.action ?? (outil === "bureau_agir" ? "Cliquer" : ""),
      cible: opts.cible ?? (outil === "bureau_agir" ? "Nouvel onglet" : ""),
      chemin: opts.chemin ?? (outil === "terminal" ? "pytest tests/test_bulle.py" : ""),
      application: opts.application ?? (outil === "bureau_agir" ? "Éditeur" : ""),
      delai_retrait_ms: typeof opts.delai_retrait_ms === "number" ? opts.delai_retrait_ms : undefined,
    };
    evenement({ type: "outil", auteur: "agent:" + agent, nom, texte: JSON.stringify(detail) });
    if (opts.guide) {
      guider(typeof opts.guide === "object" ? opts.guide : {
        application: "Éditeur de texte",
        x: Math.round((window.innerWidth || 1280) * 0.42),
        y: Math.round((window.innerHeight || 720) * 0.34),
        largeur: 168,
        hauteur: 42,
        repere: "ecran",
        role: "button",
        libelle: "Nouveau document",
        conseil: "Clique ici pour ouvrir une nouvelle page",
        duree_ms: opts.duree_ms || 12000,
      });
    }
    if (opts.duree_ms && opts.duree_ms > 0) {
      setTimeout(() => {
        evenement({ type: "outil", auteur: "agent:" + agent, nom, texte: JSON.stringify({ ...detail, etat: "fin" }) });
      }, opts.duree_ms);
    }
    return id;
  }

  function effacer() {
    for (const item of actifs.values()) {
      if (item.chronoSecurite) clearTimeout(item.chronoSecurite);
    }
    actifs.clear();
    for (const id of [...trajets.keys()]) annulerTrajet(id);
    nettoyerRetrait();
    retirerNoeud(true);
    retirerGuide(true);
    absents.clear();
    appliquerAbsences();
    gererObserverAbsences();
  }

  return {
    evenement,
    guider,
    simuler,
    effacer,
    actif: () => estVisible(),
    estEnMission: (id) => absents.has(id),
    appliquerAbsences,
  };
}
