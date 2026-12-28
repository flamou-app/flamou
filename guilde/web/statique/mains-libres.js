import { t } from "./i18n.js";
import { messageMicro } from "./dictee.js";
import { Oreille, MORCEAU_MS, niveau, utile, ditAuRevoir, ditStop, estEcho, phrases } from "./oreille.js";
// Mains libres : une conversation à la voix qui continue toute seule. Tu parles, l'agent répond à voix haute, puis t'écoute à nouveau.
// Le micro n'est ouvert que pendant le mode, et un panneau le montre en permanence. Tant que personne ne parle, le son ne quitte pas la page ;
// une phrase part par la dictée en direct (docs/DICTEE-DIRECT.md), sur ce PC. Rien n'est enregistré. Tout est dans docs/MAINS-LIBRES.md.
// Une action sensible attend toujours son bouton à l'écran : un « oui » dit au micro n'est qu'un message.

const AVANT = 6;                       // 0,6 s gardées avant le début détecté : la première syllabe n'est pas perdue
const SANS_PAROLE_MS = 120000;         // deux minutes sans rien se dire : le micro se ferme
const ATTENTE_MAX_MS = 600000;         // un long travail de l'agent : dix minutes, puis on ferme aussi
const FINAL_MS = 30000;                // la dictée ne rend rien : on abandonne la phrase

export function mainsLibres({ api, esc, av, toast, texteParle, langue, etatVoix, dictee }) {
  let S = null;                        // la conversation en cours
  const supporte = () => Boolean(navigator.mediaDevices?.getUserMedia && window.AudioContext && window.AudioWorkletNode && window.WebSocket);

  // --- le panneau ---
  const TITRES = () => ({
    reveil: t("ml.reveil", "Je me prépare…"), ecoute: t("ml.ecoute", "Je t'écoute"), entend: t("ml.entend", "Je t'entends…"),
    transcrit: t("ml.transcrit", "J'écris ce que tu as dit…"), reflechit: t("ml.reflechit", "{nom} réfléchit…", { nom: S.nom }),
    parle: t("ml.parle", "{nom} parle", { nom: S.nom }), muet: t("ml.muet", "Micro coupé"),
  });
  const AIDES = () => ({
    ecoute: t("ml.aide_ecoute", "Parle quand tu veux. Dis « au revoir » pour finir."), parle: t("ml.aide_parle", "Parle pour l'interrompre."),
    reveil: t("ml.aide_reveil", "La première fois, compte quelques secondes."), muet: t("ml.aide_muet", "Rien n'est écouté."),
    reflechit: S.accord ? t("ml.aide_accord", "Ton accord est demandé à l'écran.") : "",
  });

  function monter() {
    const p = document.createElement("section");
    p.className = "ml"; p.id = "mains-libres"; p.setAttribute("aria-label", t("ml.titre", "Mains libres"));
    p.innerHTML = `<div class="ml-visage">${av("agent:" + S.agent, 44)}</div>
      <div class="ml-mots"><strong role="status"></strong><span></span></div>
      <button type="button" class="ml-passer" hidden>${esc(t("ml.passer", "Passer"))}</button>
      <button type="button" class="ml-rond ml-casque" aria-pressed="false" aria-label="${esc(t("ml.casque", "J'ai un casque"))}" data-tip="${esc(t("ml.casque", "J'ai un casque"))}" data-tip-sous="${esc(t("ml.casque_sous", "Il t'entend mieux quand tu l'interromps"))}"><svg class="ic" viewBox="0 0 24 24"><path d="M4 15v-2a8 8 0 0116 0v2"/><rect x="3" y="14" width="5" height="7" rx="2"/><rect x="16" y="14" width="5" height="7" rx="2"/></svg></button>
      <button type="button" class="ml-rond ml-micro" aria-pressed="false" aria-label="${esc(t("ml.couper", "Couper le micro"))}"><svg class="ic" viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0014 0M12 18v3"/><path class="barre" d="M4 4l16 16"/></svg></button>
      <button type="button" class="ml-fin">${esc(t("ml.terminer", "Terminer"))}</button>`;
    p.querySelector(".ml-fin").onclick = () => quitter();
    p.querySelector(".ml-passer").onclick = () => { taire(); repos(); };
    p.querySelector(".ml-micro").onclick = () => couper(!S.muet);
    p.querySelector(".ml-casque").onclick = () => basculerCasque();
    document.body.append(p);
    return p;
  }

  function etat(e) {
    if (!S) return;
    if (e !== S.etat) S.depuis = performance.now();
    S.etat = e;
    const vu = S.muet && (e === "ecoute" || e === "entend") ? "muet" : e;
    S.panneau.dataset.etat = vu;
    const titre = S.panneau.querySelector("strong");
    if (titre.textContent !== TITRES()[vu]) titre.textContent = TITRES()[vu];
    S.panneau.querySelector(".ml-mots span").textContent = AIDES()[vu] || S.dit || "";
    S.panneau.querySelector(".ml-passer").hidden = vu !== "parle";
  }

  // Où en est-on quand personne ne parle ? L'agent travaille encore, ou c'est au tour de l'utilisateur.
  const repos = () => etat(S.attend ? "reflechit" : "ecoute");

  function couper(oui) {
    S.muet = oui;
    S.flux.getAudioTracks().forEach((x) => { x.enabled = !oui; });
    if (oui) { S.oreille.oublier(); S.tours.forEach((x) => abandonner(x)); S.tours = []; reprendre(); }
    const b = S.panneau.querySelector(".ml-micro");
    b.setAttribute("aria-pressed", String(oui));
    b.setAttribute("aria-label", oui ? t("ml.rouvrir", "Rouvrir le micro") : t("ml.couper", "Couper le micro"));
    S.depuis = performance.now();
    etat(S.etat === "entend" || S.etat === "transcrit" ? (S.lecture ? "parle" : S.attend ? "reflechit" : "ecoute") : S.etat);
  }

  // --- écouter ---
  // Un « tour » est un morceau de parole entre deux silences. S'il reprend avant que le texte soit rendu, le suivant s'y ajoute : une seule demande part.
  function surMorceau(moi, tampon) {
    if (S !== moi || moi.muet) return;
    const n = niveau(new Int16Array(tampon));
    moi.panneau.style.setProperty("--ml-niveau", Math.min(1, n / 5000).toFixed(2));
    moi.avant.push(tampon);
    if (moi.avant.length > AVANT) moi.avant.shift();
    const ev = moi.oreille.entendre(n, Boolean(moi.lecture) && !moi.pause);
    const ouvert = moi.tours.at(-1);
    if (ev === "debut") {
      pauser();
      const tour = { son: [...moi.avant], clos: false, texte: null };
      if (moi.tours.length === 0) moi.dit = "";
      moi.tours.push(tour);
      if (moi.tours.filter((x) => x.texte === null).length === 1) ouvrir(moi, tour);
      etat("entend");
    } else if (ouvert && !ouvert.clos) {
      pousser(ouvert, tampon);
      if (ev === "fin") { ouvert.clos = true; finir(ouvert); etat("transcrit"); }
    }
    veiller(moi);
  }

  const pousser = (tour, son) => { if (tour.pret && tour.ws.readyState === 1) tour.ws.send(son); else tour.son.push(son); };
  const finir = (tour) => {
    if (!tour.pret || !tour.clos || tour.ws.readyState !== 1) return;
    tour.ws.send(JSON.stringify({ type: "fin" }));
    tour.delai = setTimeout(() => tour.rendre?.(""), FINAL_MS);
  };
  function abandonner(tour) { clearTimeout(tour.delai); tour.rendre = null; try { tour.ws?.close(1000); } catch { /* fermée */ } }

  // Une seule dictée ouverte à la fois : le tour suivant garde son son en mémoire jusqu'à ce que le précédent soit rendu.
  function ouvrir(moi, tour) {
    const ws = tour.ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/api/voix/dictee");
    ws.binaryType = "arraybuffer";
    tour.rendre = (texte, erreur) => {
      abandonner(tour);
      if (S !== moi) return;
      tour.texte = texte; tour.clos = true;
      if (erreur) { quitter(erreur); return; }
      const suivant = moi.tours.find((x) => x.texte === null);
      if (suivant) ouvrir(moi, suivant); else conclure(moi);
    };
    ws.onmessage = (m) => {
      if (S !== moi) return;
      const e = JSON.parse(m.data);
      if (e.type === "pret") { tour.pret = true; tour.son.splice(0).forEach((x) => ws.send(x)); finir(tour); }
      else if (e.type === "partiel") { moi.dit = [...moi.tours.map((x) => x.texte), e.stable, e.provisoire].filter(Boolean).join(" "); if (moi.etat === "entend" || moi.etat === "transcrit") etat(moi.etat); }
      else if (e.type === "final") { if (e.limite) moi.oreille.oublier(); tour.rendre?.(e.texte || ""); }
      else if (e.type === "erreur") tour.rendre?.(e.texte || "", e.code === "inactif" ? "" : e.message);
    };
    ws.onclose = () => tour.rendre?.("", t("ml.connexion_coupee", "La connexion à la dictée s'est coupée : le mode mains libres s'arrête."));
  }

  // Tout ce qui a été dit est écrit : qu'en fait-on ?
  async function conclure(moi) {
    if (moi.oreille.parole) return;                                                // il a repris la parole
    const texte = utile(moi.tours.map((x) => x.texte).filter(Boolean).join(" "));
    moi.tours = []; moi.dit = "";
    if (!texte || ((moi.lecture || performance.now() - moi.luLe < 3000) && estEcho(texte, moi.lu))) { reprendre(); return; }      // une toux, un bruit, un écho : la lecture reprend où elle en était
    taire(); moi.lu = "";
    if (ditAuRevoir(texte)) { quitter(t("ml.au_revoir", "Mains libres terminé : le micro est fermé."), true); return; }
    const stop = ditStop(texte);
    if (stop && !moi.attend) { repos(); return; }
    moi.attend = !stop; moi.accord = false; moi.dit = "« " + texte + " »";
    repos();
    try { await api("/api/fils/" + encodeURIComponent(moi.fil) + "/messages", { methode: "POST", corps: stop ? { texte: "stop" } : { texte, bref: true } }); }
    catch (e) { if (S === moi) { moi.attend = false; repos(); toast(e.message || t("ml.pas_parti", "Ta demande n'est pas partie.")); } }
  }

  // Le temps se compte avec le son du micro : il continue quand la fenêtre est cachée, où les minuteurs ralentissent.
  function veiller(moi) {
    const age = performance.now() - moi.depuis;
    if ((moi.etat === "ecoute" && age > SANS_PAROLE_MS) || (moi.etat === "reflechit" && age > ATTENTE_MAX_MS))
      quitter(t("ml.inactif", "Personne ne parle depuis un moment : le micro est fermé."), true);
  }

  // --- parler ---
  const pauser = () => { if (S.lecture && !S.pause) { S.pause = true; S.lecture.audio?.pause(); if (S.lecture.locale) speechSynthesis.pause(); } };
  function reprendre() {
    if (!S.lecture) { repos(); return; }
    S.pause = false; etat("parle");
    S.lecture.audio?.play().catch(() => S.lecture?.passer?.());
    if (S.lecture.locale) speechSynthesis.resume();
    S.lecture.suite?.();
  }
  function taire() {
    const l = S?.lecture; if (!S) return;
    if (S.vif) S.vif.sourd = true;
    S.aLire.forEach(jeter);
    S.lecture = null; S.pause = false; S.aLire = [];
    if (l) { l.audio?.pause(); if (l.locale) speechSynthesis.cancel(); l.passer?.(); l.suite?.(); }
  }

  const son = async (texte) => {
    const r = await fetch("/api/voix/phrase", { method: "POST", credentials: "same-origin", headers: { "X-Guilde": "1", "Content-Type": "application/json" }, body: JSON.stringify({ texte }) });
    if (!r.ok) throw new Error("voix");
    return URL.createObjectURL(await r.blob());
  };
  const preparer = (x) => { if (S.synthese && x && !x.son) { x.son = son(x.texte); x.son.catch(() => {}); } };
  const jeter = (x) => x.son?.then((u) => URL.revokeObjectURL(u)).catch(() => {});
  function jouer(l, url) {
    return new Promise((ok) => {
      l.passer = ok;
      const a = l.audio = new Audio(url);
      a.onended = a.onerror = () => ok();
      if (!S?.pause) a.play().catch(() => ok());
    }).finally(() => { l.audio = null; URL.revokeObjectURL(url); });
  }
  function direIci(l, phrase) {                                                    // la voix de l'appareil, si Flamou n'en a pas
    return new Promise((ok) => {
      if (!("speechSynthesis" in window)) { ok(); return; }
      l.passer = ok; l.locale = true;
      const u = new SpeechSynthesisUtterance(phrase), v = speechSynthesis.getVoices().find((x) => x.lang?.startsWith(langue()) && x.localService);
      u.lang = langue() === "en" ? "en-US" : "fr-FR"; if (v) u.voice = v;
      u.onend = u.onerror = () => ok();
      speechSynthesis.speak(u);
    }).finally(() => { l.locale = false; });
  }

  // Phrase par phrase, dès que l'agent les écrit : la suivante se prépare pendant que la première s'entend.
  async function lire(moi) {
    const l = moi.lecture = {};
    const la = () => S === moi && moi.lecture === l;
    const libre = () => (moi.pause && la() ? new Promise((ok) => { l.suite = ok; }) : null);
    etat("parle");
    while (la() && moi.aLire.length) {
      const x = moi.aLire.shift();
      preparer(x); preparer(moi.aLire[0]);
      let url = null;
      try { url = x.son ? await x.son : null; } catch { moi.synthese = false; }       // la voix de Flamou a lâché : celle de l'appareil prend la suite
      await libre();
      if (!la()) { if (url) URL.revokeObjectURL(url); return; }
      moi.lu = (moi.lu + " " + x.texte).slice(-600);
      if (url) await jouer(l, url); else await direIci(l, x.texte);
      moi.luLe = performance.now();
      await libre();
    }
    if (la()) { moi.lecture = null; repos(); }
  }
  function ajouter(textes) {
    if (!textes.length) return;
    S.aLire.push(...textes.map((texte) => ({ texte })));
    if (S.lecture) { if (S.aLire.length === textes.length) preparer(S.aLire[0]); return; }
    lire(S);
    if (S.tours.length) { S.pause = true; etat(S.oreille.parole ? "entend" : "transcrit"); }      // il est en train de parler : on attend
  }

  // La réponse arrive mot à mot. « vif » : ce qui en est écrit, et combien de phrases sont déjà parties à la lecture.
  function surTexte(d) {
    const v = S.vif ||= { texte: "", lues: [], sourd: false };
    v.texte += d.texte || "";
    if (v.sourd) return;
    const pretes = phrases(texteParle(v.texte.split("```")[0])).slice(0, -1);         // la dernière n'est peut-être pas finie ; un dessin se lit à la fin
    const neuves = pretes.slice(v.lues.length);
    v.lues.push(...neuves); ajouter(neuves);
  }
  function surReponse(d) {
    const v = S.vif; S.vif = null; S.accord = false;
    if (v?.sourd) return;                                                             // il l'a coupée : le reste est à l'écran
    S.attend = false;
    const dites = new Set(v?.lues || []);
    const reste = phrases(texteParle(d.texte)).filter((x) => !dites.has(x));
    if (reste.length) ajouter(reste); else if (!S.lecture && !S.tours.length) repos();
  }

  // Le flux d'événements de Flamou (app.js le passe ici).
  function evenement(d) {
    if (!S || d.fil !== S.fil) return;
    const agent = d.auteur === "agent:" + S.agent;
    if (d.type === "debut" && agent) S.vif = null;
    else if (d.type === "texte" && agent) surTexte(d);
    else if (d.type === "message" && agent) surReponse(d);
    else if (d.type === "message" && d.texte?.startsWith("Carte de validation")) { S.accord = true; ajouter([t("ml.voix_accord", "J'ai besoin de ton accord. Regarde l'écran.")]); }
    else if (d.type === "message" && d.auteur === "guilde" && d.texte?.includes("n'a pas pu répondre")) {      // equipe.py : l'erreur est écrite à l'écran
      S.vif = null; S.attend = false;
      ajouter([t("ml.voix_echec", "Je n'ai pas pu répondre. Regarde l'écran.")]);
    } else if (d.type === "rien" || (d.type === "message" && d.auteur === "guilde" && d.texte === "Arrêté.")) { S.vif = null; S.attend = false; if (S.etat === "reflechit") repos(); }
  }

  // --- ouvrir et fermer ---
  // Au casque, il n'y a pas d'écho à enlever, et l'anti-écho du navigateur hache la voix de qui interrompt Flamou : on s'en passe.
  // Chromium sous Linux dit seulement « Default » : le bouton casque du panneau tranche, et son choix est retenu sur l'appareil.
  async function surCasque() {
    let choix = null; try { choix = localStorage.getItem("ml-casque"); } catch { /* pas de stockage */ }
    if (choix) return choix === "1";
    const sorties = (await navigator.mediaDevices.enumerateDevices()).filter((x) => x.kind === "audiooutput");
    const choisie = sorties.find((x) => x.deviceId === "default") || sorties[0];
    return sorties.some((x) => x.groupId === choisie.groupId && /casque|[ée]couteur|headphone|headset|earphone|earbud|airpods|\bbuds\b/i.test(x.label));
  }
  const fermerFlux = (flux) => flux?.getTracks().forEach((x) => { x.onended = null; x.stop(); });
  const brancher = (moi) => { moi.source?.disconnect(); moi.source = moi.ctx.createMediaStreamSource(moi.flux); moi.source.connect(moi.noeud); };
  async function prendreMicro(moi, antiEcho) {
    const flux = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: antiEcho, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
    if (S !== moi) { fermerFlux(flux); return; }                                      // fermé pendant la demande d'autorisation
    fermerFlux(moi.flux);
    moi.flux = flux; moi.antiEcho = antiEcho;
    const piste = flux.getAudioTracks()[0];
    piste.enabled = !moi.muet;
    piste.onended = () => { if (S === moi) quitter(t("ml.micro_perdu", "Le micro s'est débranché : le mode mains libres s'arrête.")); };
    moi.panneau.querySelector(".ml-casque").setAttribute("aria-pressed", String(!antiEcho));
    if (moi.noeud) brancher(moi);
  }
  async function basculerCasque() {
    const moi = S; if (!moi?.noeud) return;
    try { localStorage.setItem("ml-casque", moi.antiEcho ? "1" : "0"); } catch { /* pour cette fois seulement */ }
    try { await prendreMicro(moi, !moi.antiEcho); } catch (e) { if (S === moi) quitter(messageMicro(e)); }
  }
  navigator.mediaDevices?.addEventListener?.("devicechange", async () => {             // casque branché ou débranché en route
    const moi = S;
    if (!moi?.noeud) return;
    try { const anti = !(await surCasque()); if (S === moi && anti !== moi.antiEcho) await prendreMicro(moi, anti); }
    catch (e) { if (S === moi) quitter(messageMicro(e)); }
  });

  async function demarrer({ fil, agent, nom }) {
    if (S) { quitter(); return; }
    if (!supporte()) { toast(t("ml.incompatible", "Le mode mains libres ne marche pas sur ce navigateur.")); return; }
    dictee.quitter();
    const moi = S = { fil, agent, nom, etat: "", oreille: new Oreille(), avant: [], tours: [], aLire: [], lecture: null, vif: null, lu: "", luLe: -9999, pause: false, attend: false, muet: false, dit: "", depuis: performance.now() };
    moi.panneau = monter(); etat("reveil");
    try { await prendreMicro(moi, true); if (S === moi && await surCasque()) await prendreMicro(moi, false); }      // le nom des sorties n'est donné qu'une fois le micro accordé
    catch (e) { if (S === moi) quitter(messageMicro(e)); return; }
    if (S !== moi) return;
    try {
      moi.synthese = (await etatVoix()).synthese;
      await api("/api/voix/reveil", { methode: "POST" });
      if (S !== moi) return;
      const ctx = moi.ctx = new AudioContext({ latencyHint: "interactive" });
      await ctx.audioWorklet.addModule("/s/dictee-worklet.js");
      if (S !== moi) { ctx.close().catch(() => {}); return; }
      if (ctx.state === "suspended") await ctx.resume();
      const noeud = moi.noeud = new AudioWorkletNode(ctx, "dictee-micro");
      noeud.port.onmessage = (m) => surMorceau(moi, m.data);
      noeud.connect(ctx.destination); brancher(moi);
    } catch (e) { if (S === moi) quitter(e.message || t("ml.echec", "Le mode mains libres ne démarre pas.")); return; }
    if (S === moi) etat("ecoute");
  }

  function quitter(message = "") {
    const moi = S; if (!moi) return;
    taire();
    S = null;
    moi.tours.forEach(abandonner);
    fermerFlux(moi.flux);
    moi.ctx?.close().catch(() => {});
    moi.panneau.remove();
    document.querySelector('[data-action="mains-libres"]')?.focus({ preventScroll: true });
    if (message) toast(message);
  }

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !S || document.querySelector("dialog[open]") || document.body.classList.contains("rc-ouvert")) return;
    e.preventDefault(); quitter();
  });
  addEventListener("pagehide", () => quitter());
  // Sur un téléphone, une application cachée n'écoute pas.
  document.addEventListener("visibilitychange", () => { if (document.hidden && matchMedia("(pointer: coarse)").matches) quitter(); });

  return { supporte, actif: () => Boolean(S), demarrer, quitter: () => quitter(), evenement, MORCEAU_MS };
}
