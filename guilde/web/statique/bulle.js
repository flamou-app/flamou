import { t, traduireDOM } from "./i18n.js";
// La bulle de dialogue de Flamou (le feu, le Majordome) et du Forgeron, au campement.
// - Un clic sur l'un des deux n'ouvre plus sa conversation : une barre de saisie monte en bas de l'écran (le clavier sur
//   téléphone), et sa réponse s'affiche au-dessus de lui dans une bulle de bande dessinée, dont la pointe le désigne.
// - La réponse arrive en direct (/api/evenements, relayé par app.js) et s'écrit au fil de l'eau ; la bulle n'en garde que
//   les premières phrases, avec un lien vers la conversation complète, où tout reste enregistré.
// - Le Forgeron qui crée un agent : son élément porte .au-travail et reçoit l'événement « forgeron:travail » ({ phase, nom }),
//   pour l'animation de Flamou Avatars. Une fois l'agent installé, la bulle l'annonce, fière de son travail.
// - Mode calme : rien ne bouge, le texte s'affiche d'un coup.

const QUI = { majordome: "Flamou", forgeron: "le Forgeron" };
const quiNom = (id) => t("bulle.qui." + id, QUI[id] || id);
const OUTILS_FORGE = ["forge_espace", "forge_brouillon", "forge_tester", "forge_installer"];      // comme forge.js
const FIERTES = ["Une de mes plus belles œuvres !", "Encore tout chaud de l'enclume, et déjà prêt à servir.",
  "J'ai mis tout mon savoir-faire dans celui-là.", "Regarde-moi ça : du bel ouvrage, si je puis dire.",
  "La forge ne m'avait pas donné autant de plaisir depuis longtemps !", "Je lui ai donné un bon coup de marteau, il tiendra la route."];
const PHRASES = 3, LETTRES = 240;

export function bulleDialogue(o) {
  const { E, api, esc, calme } = o;
  const $ = (s, r = document) => r.querySelector(s);
  let qui = null;                 // à qui l'on parle : "majordome" ou "forgeron"
  let bulle = null, barre = null, minuteur = 0, suite = 0, dernierId = 0, vu = "";
  let ecartee = false;            // la bulle a été fermée par sa propre croix : la réponse en cours ne la rouvre pas
  let affiche = "";               // le texte (raccourci) que la bulle montre ou est en train d'écrire
  let connus = null;              // les agents connus au dernier état, pour voir ceux qui viennent d'arriver
  const forge = { actif: false, ids: [], nouveaux: [], finiVu: false, annonce: [] };

  const fil = (id) => "prive:" + id;
  const nomDe = (id) => E.agents[id]?.nom || id;
  const perso = (id) => id === "majordome" ? $("#place-feu > .feu-majordome") : $('#forge .autour[data-agent="forgeron"]');
  const lien = (id) => "#/fil/" + encodeURIComponent(fil(id));

  // --- la réponse, raccourcie proprement : les premières phrases, puis « … » si elle continue ---------------
  function court(texte) {
    const t = String(texte || "").replace(/[*_#\x60>]+/g, "").replace(/\s+/g, " ").trim();
    const phrases = t.match(/[^.!?…]+(?:[.!?…]+["»)]?\s*|$)/g) || [t];
    let out = "";
    for (const p of phrases.slice(0, PHRASES)) { if (out && (out + p).trim().length > LETTRES) break; out += p; }
    out = out.trim();
    if (out.length > LETTRES) out = out.slice(0, LETTRES).replace(/\s+\S*$/, "") + "…";
    else if (out.length < t.length) out += " …";
    return { texte: out, coupe: out.length < t.length || out.endsWith("…") };
  }

  // --- la place : la barre juste au-dessus du clavier, la bulle au-dessus du personnage, dans l'écran --------
  // Rectangles qui gênent : l'en-tête, le feu, la forge (avec le Forgeron).
  const rect = (s) => { const e = $(s); if (!e) return null; const r = e.getBoundingClientRect(); return r.width && r.height ? r : null; };
  const chevauche = (a, b, jeu = 4) => !!b && a.left < b.right + jeu && a.right > b.left - jeu && a.top < b.bottom + jeu && a.bottom > b.top - jeu;
  const boite = (x, y, w, h) => ({ left: x, top: y, right: x + w, bottom: y + h });

  function placer() {
    if (!bulle && !barre) return;
    const vv = window.visualViewport;
    const haut = vv ? vv.offsetTop : 0, bas = vv ? vv.offsetTop + vv.height : innerHeight;
    const gauche = vv ? vv.offsetLeft : 0, droite = gauche + (vv ? vv.width : innerWidth);
    if (barre) {
      barre.style.top = Math.round(bas - barre.offsetHeight) + "px";
      barre.style.left = Math.round(gauche) + "px";
      barre.style.width = Math.round(droite - gauche) + "px";
    }
    if (!bulle) return;
    const id = qui || (bulle.classList.contains("seule") ? "forgeron" : null);
    const pr = id && perso(id)?.getBoundingClientRect();
    const marge = 10, ecart = 14;
    const entete = rect("#entete");
    const plafondHaut = Math.max(haut, entete && entete.bottom > haut && entete.top < bas ? entete.bottom : haut) + 6;
    const plafondBas = (barre ? barre.getBoundingClientRect().top : bas) - 8;
    const feu = rect("#place-feu > .feu-majordome"), forge = rect("#forge");
    // Ce que la bulle ne doit pas cacher : le feu, et la forge entière (le Forgeron compris).
    const genes = [feu, forge].filter(Boolean);
    bulle.style.maxWidth = ""; bulle.style.maxHeight = ""; bulle.style.overflowY = "";
    const dispo = droite - gauche - 2 * marge;
    let lb = bulle.offsetWidth, hb = bulle.offsetHeight;
    const x = pr ? pr.left + pr.width / 2 : (gauche + droite) / 2, y = pr ? pr.top + pr.height / 2 : haut + 80;
    const dans = (b) => b.left >= gauche + marge - 1 && b.right <= droite - marge + 1 && b.top >= plafondHaut - 1 && b.bottom <= plafondBas + 1;
    const libre = (b) => dans(b) && !genes.some((g) => chevauche(b, g)) && !(pr && chevauche(b, pr, 0));

    // Candidats, dans l'ordre de préférence : au-dessus, sur le côté libre, en dessous.
    const candidats = () => {
      const l = [];
      if (pr) {
        l.push({ c: "dessus", x: x - lb / 2, y: pr.top - hb - ecart });
        if (id === "forgeron") {
          const f = forge || pr;
          // à droite de la forge, puis à gauche, à hauteur du Forgeron
          l.splice(1, 0, { c: "droite", x: f.right + ecart, y: y - hb / 2 }, { c: "gauche", x: f.left - ecart - lb, y: y - hb / 2 },
            { c: "droite", x: f.right + ecart, y: pr.top - hb + 10 }, { c: "gauche", x: f.left - ecart - lb, y: pr.top - hb + 10 });
        } else {
          l.push({ c: "droite", x: pr.right + ecart, y: y - hb / 2 }, { c: "gauche", x: pr.left - ecart - lb, y: y - hb / 2 });
        }
        l.push({ c: "dessous", x: x - lb / 2, y: pr.bottom + ecart });
        if (id === "forgeron") l.push({ c: "dessus", x: (forge || pr).right + ecart, y: pr.top - hb - ecart });
      } else l.push({ c: "dessus", x: x - lb / 2, y: haut + 80 });
      return l;
    };
    let choix = null;
    for (const reduit of [false, true]) {
      if (reduit) {                                   // rien ne tient : bulle plus étroite
        bulle.style.maxWidth = Math.round(Math.min(dispo, id === "forgeron" ? 230 : 260)) + "px";
        lb = bulle.offsetWidth; hb = bulle.offsetHeight;
      }
      choix = candidats().find((k) => libre(boite(k.x, k.y, lb, hb))) || null;
      if (choix) break;
    }
    if (!choix && pr) {
      // Toujours rien, souvent sur téléphone : une bulle étroite sur le côté libre, quitte à être plus haute.
      const zone = [pr, forge, feu].filter(Boolean);                                  // le côté libre : au-delà du feu et de la forge
      const f = { left: Math.min(...zone.map((z) => z.left)), right: Math.max(...zone.map((z) => z.right)) };
      const cotes = [{ c: "droite", l: f.right + ecart, w: droite - marge - (f.right + ecart) }, { c: "gauche", l: gauche + marge, w: f.left - ecart - (gauche + marge) }]
        .filter((k) => k.w >= 130).sort((a, b) => b.w - a.w);
      for (const k of cotes) {
        bulle.style.maxWidth = Math.round(k.w) + "px";
        lb = bulle.offsetWidth; hb = bulle.offsetHeight;
        const x0 = k.c === "droite" ? k.l : k.l + k.w - lb;
        for (const y0 of [y - hb / 2, pr.top - hb + 10, pr.bottom - 10, plafondHaut, plafondBas - hb]) {
          const b = boite(x0, Math.max(plafondHaut, Math.min(y0, plafondBas - hb)), lb, hb);
          if (!choix && libre(b)) choix = { c: k.c, x: b.left, y: b.top };
        }
        if (choix) break;
      }
    }
    if (!choix) {
      bulle.style.maxHeight = Math.max(70, Math.round((plafondBas - plafondHaut) * 0.45)) + "px";
      bulle.style.overflowY = "auto";
      lb = bulle.offsetWidth; hb = bulle.offsetHeight;
      const tous = candidats().map((k) => ({ k, b: boite(Math.max(gauche + marge, Math.min(k.x, droite - marge - lb)), Math.max(plafondHaut, Math.min(k.y, plafondBas - hb)), lb, hb) }));
      const gene = (b) => genes.reduce((n, g) => n + (chevauche(b, g) ? Math.max(0, Math.min(b.right, g.right) - Math.max(b.left, g.left)) * Math.max(0, Math.min(b.bottom, g.bottom) - Math.max(b.top, g.top)) : 0), 0);
      const meilleur = tous.filter((t) => dans(t.b)).sort((u, v) => gene(u.b) - gene(v.b))[0] || tous[0];
      choix = { ...meilleur.k, x: meilleur.b.left, y: meilleur.b.top };
    }
    // Toujours dans l'écran et sous l'en-tête, même en dernier recours.
    const bx = Math.max(gauche + marge, Math.min(choix.x, droite - marge - lb));
    const by = Math.max(plafondHaut, Math.min(choix.y, plafondBas - hb));
    bulle.classList.toggle("dessous", choix.c === "dessous");
    bulle.classList.toggle("cote-gauche", choix.c === "gauche");
    bulle.classList.toggle("cote-droite", choix.c === "droite");
    bulle.style.left = Math.round(bx) + "px";
    bulle.style.top = Math.round(by) + "px";
    if (choix.c === "gauche" || choix.c === "droite") {
      bulle.style.setProperty("--pointe-y", Math.round(Math.max(16, Math.min(y - by, hb - 16))) + "px");
    } else {
      bulle.style.setProperty("--pointe", Math.round(Math.max(18, Math.min(x - bx, lb - 18))) + "px");
    }
  }

  function montrerBulle(classe = "") {
    if (bulle) return bulle;
    bulle = document.createElement("div");
    bulle.className = "bulle-bd " + classe;
    bulle.setAttribute("role", "status");
    bulle.setAttribute("aria-live", "polite");
    document.body.appendChild(bulle);
    if (!calme()) bulle.animate([{ opacity: 0, transform: "scale(.92) translateY(6px)" }, { opacity: 1, transform: "none" }],
      { duration: 220, easing: "cubic-bezier(.2,.8,.3,1.2)" });
    return bulle;
  }

  // contenu : { attente, texte, fier, suite (lien vers la conversation), progressif, flux (texte encore en direct) }
  function ecrire(z, t, progressif) {
    clearInterval(minuteur); minuteur = 0;
    const deja = z.textContent;
    if (progressif && !calme() && t.length > 1 && !deja) {
      let i = 0;
      const pas = Math.max(1, Math.round(t.length / 45));
      minuteur = setInterval(() => { i = Math.min(t.length, i + pas); z.textContent = t.slice(0, i); placer(); if (i >= t.length) { clearInterval(minuteur); minuteur = 0; } }, 28);
    } else z.textContent = t;
  }

  function dire(c) {
    const id = qui || "forgeron";
    const b = montrerBulle(qui ? "" : "seule");
    const flux = b.dataset.flux === "1";
    const z0 = b.querySelector(".bulle-bd-texte:not(.bulle-bd-points)");
    const lienEl = b.querySelector(".bulle-bd-lien"), fier = b.querySelector(".bulle-bd-fier");
    // La bulle montre déjà un texte de réponse, avec la même forme : on met le texte à jour sur place, sans rien effacer.
    if (c.attente === undefined && z0 && !!lienEl === !!c.suite && !!fier === !!c.fier && (!fier || fier.textContent === (c.fier || ""))) {
      const t = c.texte || "";
      if (minuteur && t === affiche) { /* la même réponse est en train de s'écrire : on la laisse finir */ }
      else if (t !== z0.textContent || minuteur) ecrire(z0, t, !!c.progressif && !z0.textContent);
      affiche = t;
      if (flux && c.flux) b.dataset.flux = "1"; else delete b.dataset.flux;
      placer();
      return;
    }
    delete b.dataset.flux;
    clearInterval(minuteur); minuteur = 0;
    b.classList.toggle("attend", c.attente !== undefined);
    b.innerHTML = '<button type="button" class="bulle-bd-fermer" aria-label="' + esc(t("bulle.fermer", "Fermer la bulle")) + '">✕</button>'
      + '<b class="bulle-bd-qui">' + esc(QUI[id]) + "</b>"
      + (c.attente !== undefined ? '<span class="bulle-bd-texte bulle-bd-points"><i></i><i></i><i></i>' + (c.attente ? '<span class="bulle-bd-etat">' + esc(c.attente) + "</span>" : "") + "</span>"
        : '<span class="bulle-bd-texte"></span>')
      + (c.fier ? '<span class="bulle-bd-fier">' + esc(c.fier) + "</span>" : "")
      + (c.suite ? '<a class="bulle-bd-lien" href="' + lien(id) + '">' + esc(t("bulle.voir_conversation", "Voir toute la conversation")) + '</a>' : "");
    traduireDOM(b);
    const z = b.querySelector(".bulle-bd-texte:not(.bulle-bd-points)");
    affiche = c.attente === undefined ? (c.texte || "") : "";
    if (z) ecrire(z, c.texte || "", !!c.progressif);
    if (flux && c.flux) b.dataset.flux = "1";
    placer();
  }

  // --- ouvrir, fermer ----------------------------------------------------------------------------------------
  function ouvrir(id) {
    if (qui === id) {
      if (barre) { barre.querySelector("textarea")?.focus(); return; }
    } else {
      fermer();
      qui = id;
    }
    creerBarre(id);
    if (!bulle || bulle.classList.contains("attend")) {
      if (id === "forgeron" && forge.actif) dire({ attente: t("bulle.je_forge", "Je forge…") });
      else if (id === "forgeron" && forge.annonce.length) { const a = forge.annonce; forge.annonce = []; annoncer(a); }
    }
    placer();
    requestAnimationFrame(placer);
  }

  function creerBarre(id) {
    barre = document.createElement("form");
    barre.className = "bulle-saisie";
    barre.setAttribute("aria-label", t("bulle.parler_a", "Parler à {nom}", { nom: quiNom(id) }));
    barre.innerHTML = '<span class="bulle-saisie-qui">' + esc(QUI[id]) + '</span>'
      + '<textarea rows="1" maxlength="4000" enterkeyhint="send" autocomplete="off" aria-label="' + esc(t("bulle.ton_message_a", "Ton message à {nom}", { nom: quiNom(id) })) + '" placeholder="'
      + (id === "forgeron" ? esc(t("bulle.placeholder_forgeron", "Quel agent veux-tu que je forge ?")) : esc(t("bulle.placeholder_majordome", "Une petite tâche, une question ?"))) + '"></textarea>'
      + '<button type="submit" class="bulle-saisie-envoi" aria-label="' + esc(t("bulle.envoyer", "Envoyer")) + '">➤</button>'
      + '<button type="button" class="bulle-saisie-fermer" aria-label="' + esc(t("rc.fermer", "Fermer")) + '">✕</button>';
    document.body.appendChild(barre);
    traduireDOM(barre);
    document.body.classList.add("bulle-ouverte");
    const champ = barre.querySelector("textarea");
    champ.focus({ preventScroll: true });                  // dans le geste du clic : le clavier du téléphone s'ouvre
    champ.addEventListener("input", () => { champ.style.height = "auto"; champ.style.height = Math.min(champ.scrollHeight, 120) + "px"; placer(); });
    champ.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !matchMedia("(pointer: coarse)").matches) { e.preventDefault(); barre.requestSubmit(); } });
    barre.addEventListener("submit", (e) => { e.preventDefault(); envoyer(champ); });
    barre.querySelector(".bulle-saisie-fermer").addEventListener("click", fermerBarre);
    if (!calme()) barre.animate([{ transform: "translateY(100%)" }, { transform: "none" }], { duration: 220, easing: "ease-out" });
    placer();
  }

  // Fermer la barre du bas (sa croix, Échap, un clic ailleurs) ne masque que la barre : la bulle reste, et la réponse
  // en cours continue d'arriver et de s'afficher. La bulle ne se ferme que par sa propre croix (ou en quittant le campement).
  function fermerBarre() {
    if (!barre) return;
    barre.remove(); barre = null;
    document.body.classList.remove("bulle-ouverte");
    placer();
  }

  function fermerBulle() {
    clearTimeout(suite);
    if (!bulle) return;
    clearInterval(minuteur); minuteur = 0;
    bulle.remove(); bulle = null;
    ecartee = true;
  }

  function fermer() {
    qui = null; ecartee = false; affiche = "";
    clearInterval(minuteur); minuteur = 0; clearTimeout(suite);
    bulle?.remove(); barre?.remove();
    bulle = barre = null;
    document.body.classList.remove("bulle-ouverte");
  }

  async function envoyer(champ) {
    const texte = champ.value.trim();
    if (!texte || !qui) return;
    champ.value = ""; champ.style.height = "auto";
    vu = ""; ecartee = false;
    dire({ attente: qui === "forgeron" && forge.actif ? t("bulle.je_forge", "Je forge…") : "" });
    try { await api("/api/fils/" + encodeURIComponent(fil(qui)) + "/messages", { methode: "POST", corps: { texte, bref: true } }); }
    catch (er) { dire({ texte: t("bulle.pas_recu", "Je n'ai pas pu recevoir ton message : {e}", { e: er.message || t("bulle.erreur", "erreur") }) }); }
    champ.focus({ preventScroll: true });
  }

  // --- le Forgeron au travail ---------------------------------------------------------------------------------
  function signal(phase, nom) {
    const el = perso("forgeron");
    el?.classList.toggle("au-travail", phase === "debut");
    (el || document).dispatchEvent(new CustomEvent("forgeron:travail", { bubbles: true, detail: { phase, nom: nom || "" } }));
  }

  function annoncer(ids) {
    forge.annonce = [];
    const noms = ids.map(nomDe);
    const liste = noms.length > 1 ? noms.slice(0, -1).join(", ") + t("bulle.et", " et ") + noms[noms.length - 1] : noms[0];
    const fier = (() => { const i = Math.floor(Math.random() * FIERTES.length); return t("bulle.fierte." + i, FIERTES[i]); })();
    const texte = t("bulle.viens_de_forger", "Je viens de forger {liste} !", { liste });
    if (qui === "forgeron") { dire({ texte, fier, suite: true, progressif: true }); return; }
    if (qui || !perso("forgeron")) return;                // on parle à Flamou, ou on n'est pas au campement : rien ne s'impose
    // On ne lui parlait pas : la bulle se montre quand même au-dessus de lui, sans la barre, et s'efface seule.
    montrerBulle("seule");
    bulle.innerHTML = '<button type="button" class="bulle-bd-fermer" aria-label="' + esc(t("bulle.fermer", "Fermer la bulle")) + '">✕</button><b class="bulle-bd-qui">' + esc(quiNom("forgeron")) + '</b>'
      + '<span class="bulle-bd-texte">' + esc(texte) + '</span><span class="bulle-bd-fier">' + esc(fier) + "</span>"
      + '<a class="bulle-bd-lien" href="' + lien("forgeron") + '">' + esc(t("bulle.voir_conversation", "Voir toute la conversation")) + '</a>';
    const b = bulle;
    placer();
    suite = setTimeout(() => { if (bulle === b && !barre) { b.remove(); bulle = null; } }, 12000);
  }

  // Le signal de création de main est celui de la forge (forge.js) : #forge porte .f-e1 à .f-e3 pendant une vraie création
  // d'agent, puis .f-fini quand l'agent est vraiment installé (il reste 3,2 s), et revient au repos si elle est abandonnée.
  // On le lit sur place, sans rien changer à la forge. Le nom vient des agents apparus dans l'état de l'équipe.
  const enCreation = (f) => !!f && ["f-e1", "f-e2", "f-e3"].some((c) => f.classList.contains(c)) && !f.classList.contains("f-fini");
  let forgeVue = null;            // l'élément #forge observé

  function lireForge() {
    const f = $("#forge");
    if (f && f !== forgeVue) { forgeVue = f; new MutationObserver(lireForge).observe(f, { attributes: true, attributeFilter: ["class"], childList: true, subtree: true }); }
    const fini = !!f?.classList.contains("f-fini"), actif = enCreation(f);
    perso("forgeron")?.classList.toggle("au-travail", forge.actif || actif);
    if (actif && !forge.actif && !fini) {
      forge.actif = true; forge.ids = [];
      signal("debut", "");
      if (qui === "forgeron" && bulle?.classList.contains("attend")) dire({ attente: t("bulle.je_forge", "Je forge…") });
    } else if (forge.actif && !actif) {
      forge.actif = false;
      if (fini || forge.nouveaux.length) finCreation(forge.nouveaux);
      else {                                                              // abandonnée : pas d'agent créé
        signal("fin", "");
        if (qui === "forgeron" && bulle?.classList.contains("attend")) { bulle.remove(); bulle = null; }
      }
    } else if (!forge.actif && fini && !forge.finiVu && forge.nouveaux.length) {
      finCreation(forge.nouveaux);                                        // création courte, vue seulement une fois finie
    }
    forge.finiVu = fini;
    if (!forge.actif && !fini) forge.nouveaux = [];
  }

  function finCreation(ids) {
    const crees = [...new Set(ids)];
    forge.nouveaux = [];
    if (!crees.length) { signal("fin", ""); return; }
    // app.js recharge la liste des agents au même moment : on attend un instant pour avoir leur vrai nom.
    setTimeout(() => { signal("fin", crees.map(nomDe).join(", ")); annoncer(crees); }, 700);
  }

  function evenementForge(d) {
    if (d.type === "etat" && d.agents) {
      const ids = new Set(Object.keys(d.agents));
      const nouveaux = connus ? [...ids].filter((id) => !connus.has(id)) : [];
      connus = ids;
      if (nouveaux.length) forge.nouveaux.push(...nouveaux);
      lireForge();
      // Pas au campement (la forge n'est pas à l'écran) : le nouvel agent suffit à dire la fin.
      if (!$("#forge") && forge.actif && nouveaux.length) { forge.actif = false; finCreation(nouveaux); }
    } else if (d.type === "outil" && d.auteur === "agent:forgeron" && !$("#forge")) {
      let x;
      try { x = JSON.parse(d.texte || "{}"); } catch { return; }
      if (OUTILS_FORGE.includes(x.nom) && x.etat === "debut" && !forge.actif && !(x.agent && connus?.has(String(x.agent)))) { forge.actif = true; signal("debut", ""); }
    }
    lireForge();
  }
  new MutationObserver(() => { if ($("#forge") !== forgeVue) lireForge(); }).observe(document.body, { childList: true, subtree: true });

  // --- ce qui arrive en direct (relayé par app.js) -------------------------------------------------------------
  function evenement(d) {
    evenementForge(d);
    if (!qui || ecartee) return;
    if (d.fil !== fil(qui)) return;
    if ((d.type === "debut" || d.type === "reveil") && d.auteur === "agent:" + qui) {
      if (!bulle || bulle.classList.contains("attend")) dire({ attente: qui === "forgeron" && forge.actif ? t("bulle.je_forge", "Je forge…") : "" });
    } else if (d.type === "texte" && d.auteur === "agent:" + qui) {
      vu = (bulle?.dataset.flux === "1" ? vu : "") + (d.texte || "");
      dire({ texte: court(vu).texte || "…", flux: true });
      if (bulle) bulle.dataset.flux = "1";
    } else if (d.type === "message" && d.auteur === "agent:" + qui && d.id > dernierId) {
      dernierId = d.id;
      // Déjà écrite en direct, ou déjà affichée : le texte final se pose sur place, sans seconde frappe.
      const montre = bulle && !bulle.classList.contains("attend") ? (bulle.querySelector(".bulle-bd-texte")?.textContent || "") : "";
      const dejaVu = bulle?.dataset.flux === "1" || !!montre.trim();
      dire({ texte: court(d.texte).texte, suite: true, progressif: !dejaVu });
    } else if (d.type === "rien") {
      if (bulle?.classList.contains("attend")) { bulle.remove(); bulle = null; }
    }
  }

  // La réponse de cet agent va s'afficher (ou s'affiche) dans sa bulle au campement : pas d'encart sombre en double.
  function suit(d) {
    return !!qui && !ecartee && !!d && d.fil === fil(qui) && d.auteur === "agent:" + qui && !!perso(qui);
  }

  // --- les gestes ---------------------------------------------------------------------------------------------
  document.addEventListener("click", (e) => {
    const a = e.target.closest?.('#place-feu > a.feu-majordome, #forge a.autour[data-agent="forgeron"]');
    if (a && !e.defaultPrevented && e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && $("#veillee") && !a.closest("#porte")) {
      e.preventDefault();
      ouvrir(a.matches(".feu-majordome") ? "majordome" : "forgeron");
      return;
    }
    if (!bulle && !barre) return;
    if (e.target.closest?.(".bulle-bd-fermer")) { fermerBulle(); return; }
    if (e.target.closest?.(".bulle-bd-lien")) { fermer(); return; }
    if (e.target.closest?.(".bulle-bd, .bulle-saisie") || a) return;
    fermerBarre();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && barre) { e.stopPropagation(); fermerBarre(); } }, true);
  addEventListener("hashchange", fermer);
  addEventListener("resize", placer);
  addEventListener("scroll", placer, true);
  window.visualViewport?.addEventListener("resize", placer);
  window.visualViewport?.addEventListener("scroll", placer);

  return { evenement, ouvrir, fermer, suit };
}

