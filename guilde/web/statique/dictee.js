import { t } from "./i18n.js";
// Dictée en direct : le texte s'écrit dans le champ de saisie pendant qu'on parle.
// WebSocket /api/voix/dictee, son PCM 16 bits à 16 kHz (dictee-worklet.js). Le contrat est dans docs/DICTEE-DIRECT.md.
// Règles : le texte déjà écrit n'est jamais perdu (annuler le rend tel quel), le texte stable ne fait que grandir,
// le provisoire s'affiche en gris et se réécrit, le texte final remplace le tout et reste modifiable avant l'envoi.

const ONDE = 18;                       // nombre de barres de l'onde
const ATTENTE_FINAL_MS = 15000;        // au-delà, on garde le texte affiché
const SANS_SON_MS = 4000;              // pas de son depuis ce temps : on le dit
const mmss = (s) => Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");

export function messageMicro(e) {
  const n = e?.name || "";
  if (n === "NotAllowedError" || n === "SecurityError") return t("dictee.micro_refuse", "Le micro est refusé. Autorise-le dans les réglages du navigateur, puis réessaie.");
  if (n === "NotFoundError" || n === "OverconstrainedError") return t("dictee.micro_absent", "Aucun micro n'a été trouvé sur cet appareil.");
  if (n === "NotReadableError" || n === "AbortError") return t("dictee.micro_occupe", "Le micro est déjà utilisé par une autre application.");
  return t("dictee.micro_echec", "Le micro ne démarre pas. Réessaie.");
}

export function dictee({ esc, toast }) {
  const $ = (s) => document.querySelector(s);
  let S = null;            // la dictée en cours : { etat: "connexion" | "ecoute" | "final", avant, stable, prov, ws, ctx, flux, ... }
  const calme = () => document.body.classList.contains("moins-animations") || matchMedia("(prefers-reduced-motion: reduce)").matches;
  const supporte = () => Boolean(navigator.mediaDevices?.getUserMedia && window.AudioContext && window.AudioWorkletNode && window.WebSocket);

  function info(texte, genre = "") {
    const z = $("#dict-info"); if (!z) return;
    z.hidden = !texte; z.className = "dict-info" + (genre ? " " + genre : "");
    z.textContent = texte || "";
  }
  let fondInfo = 0;
  function infoBreve(texte, genre = "", ms = 9000) { info(texte, genre); clearTimeout(fondInfo); fondInfo = setTimeout(() => { if ($("#dict-info")?.textContent === texte) info(""); }, ms); }

  // Le champ montre : ce qui était écrit avant + texte stable + provisoire (en gris, dans une couche posée sur le champ).
  const joindre = (avant, dit) => (dit ? avant + (avant && !/\s$/.test(avant) ? " " : "") + dit : avant);
  function ecrire(stable, prov) {
    const z = $("#texte"), f = $("#dict-fantome"); if (!z || !S) return;
    const dit = [stable, prov].filter(Boolean).join(" ");
    z.value = joindre(S.avant, dit);
    if (f) {
      f.hidden = false;
      f.replaceChildren();
      const a = document.createElement("span"); a.textContent = z.value.slice(0, z.value.length - (prov ? prov.length : 0)); f.append(a);
      if (prov) { const b = document.createElement("span"); b.className = "dict-prov"; b.textContent = prov; f.append(b); }
    }
    z.dispatchEvent(new Event("input"));
    z.scrollTop = z.scrollHeight; if (f) f.scrollTop = z.scrollTop;
  }

  function habiller() {
    const mic = $("#saisie .micro"), z = $("#texte"); if (!mic || !z) return;
    S.icone = mic.innerHTML;
    mic.innerHTML = '<span class="dict-stop" aria-hidden="true"></span><span class="dict-temps">0:00</span><span class="dict-onde' + (calme() ? " calme" : "") + '" aria-hidden="true">' + "<i></i>".repeat(ONDE) + "</span>";
    mic.classList.add("enregistre"); mic.setAttribute("aria-label", t("dictee.arreter", "Arrêter la dictée"));
    z.readOnly = true; z.classList.add("dicte");
    $("#saisie").classList.add("dictee");
    S.barres = [...mic.querySelectorAll(".dict-onde i")]; S.temps = mic.querySelector(".dict-temps");
  }

  function deshabiller() {
    const mic = $("#saisie .micro"), z = $("#texte"), f = $("#dict-fantome");
    if (mic && S?.icone != null) { mic.innerHTML = S.icone; mic.classList.remove("enregistre"); mic.setAttribute("aria-label", t("dictee.dicter", "Dicter")); mic.removeAttribute("aria-disabled"); }
    if (z) { z.readOnly = false; z.classList.remove("dicte"); }
    if (f) { f.hidden = true; f.replaceChildren(); }
    $("#saisie")?.classList.remove("dictee", "dictee-fin");
  }

  function coupeSon(moi) {
    clearInterval(moi.boucle);
    try { moi.noeud?.disconnect(); moi.source?.disconnect(); } catch { /* déjà déconnecté */ }
    moi.flux?.getTracks().forEach((t) => t.stop());
    moi.ctx?.close().catch(() => {});
  }

  // Tout remettre en place. Le texte du champ est réglé avant d'appeler ceci.
  function liberer(moi) {
    clearTimeout(moi.delaiFinal); clearTimeout(moi.delaiConnexion);
    coupeSon(moi);
    try { if (moi.ws && moi.ws.readyState < 2) moi.ws.close(1000); } catch { /* fermée */ }
    if (S === moi) { deshabiller(); S = null; }
  }

  function terminer(moi, texte, { limite = false } = {}) {
    const z = $("#texte");
    const envoyer = moi.envoyerApres;
    if (z && S === moi) {
      const garde = texte && texte.trim() ? texte.trim() : [moi.stable, moi.prov].filter(Boolean).join(" ");
      z.value = joindre(moi.avant, garde);
      liberer(moi);
      z.dispatchEvent(new Event("input"));
      if (!garde) infoBreve(t("dictee.rien_entendu", "Je n'ai rien entendu. Vérifie ton micro, puis réessaie."), "erreur");
      else if (limite) infoBreve((moi.duree_max % 60 ? t("dictee.duree_max_sec", "Durée maximale atteinte ({n} secondes). Ton texte est gardé : relis-le, puis envoie.", { n: moi.duree_max }) : t("dictee.duree_max_min", "Durée maximale atteinte ({n} minutes). Ton texte est gardé : relis-le, puis envoie.", { n: moi.duree_max / 60 })), "", 12000);
      else info("");
      if (!matchMedia("(pointer: coarse)").matches) { z.focus(); z.setSelectionRange(z.value.length, z.value.length); }
      if (envoyer && z.value.trim()) $("#saisie")?.requestSubmit();
    } else liberer(moi);
  }

  function echec(moi, message, texte) {
    const z = $("#texte");
    if (z && S === moi) {
      const garde = [moi.stable, moi.prov].filter(Boolean).join(" "), serveur = typeof texte === "string" ? texte.trim() : "";
      const t = garde.length >= serveur.length ? garde : serveur;                    // ce qui était affiché, sauf si le serveur en a validé davantage
      z.value = joindre(moi.avant, t);
      liberer(moi); z.dispatchEvent(new Event("input"));
    } else liberer(moi);
    infoBreve(message, "erreur", 12000);
  }

  function surMessage(moi, e) {
    if (S !== moi) return;
    if (e.type === "pret") {
      moi.pret = true; moi.t0 = performance.now(); moi.duree_max = e.duree_max_s || 180;
      moi.file.splice(0).forEach((m) => moi.ws.send(m));
      moi.etat = "ecoute";
      info(t("dictee.ecoute", "Je t'écoute. Parle normalement : le texte s'écrit ici, en direct."));
    } else if (e.type === "partiel") {
      moi.stable = e.stable || ""; moi.prov = e.provisoire || ""; moi.dernierPartiel = performance.now();
      ecrire(moi.stable, moi.prov);
      if (moi.etat === "ecoute") info("");
    } else if (e.type === "final") {
      moi.final = true; terminer(moi, e.texte || "", { limite: Boolean(e.limite) });
    } else if (e.type === "annule") {
      annulerLocal(moi);
    } else if (e.type === "erreur") {
      echec(moi, e.message || t("dictee.arretee", "La dictée s'est arrêtée."), e.texte);
    }
  }

  function annulerLocal(moi) {
    const z = $("#texte");
    if (z && S === moi) { z.value = moi.avant; liberer(moi); z.dispatchEvent(new Event("input")); } else liberer(moi);
  }

  // --- le son : onde, minuteur, compte à rebours ---
  function boucle(moi, analyseur) {
    const buf = new Uint8Array(analyseur.fftSize), histo = new Array(ONDE).fill(0);
    let fait = false;
    moi.boucle = setInterval(() => {
      if (S !== moi) return;
      analyseur.getByteTimeDomainData(buf);
      let s = 0; for (const v of buf) { const x = (v - 128) / 128; s += x * x; }
      const niveau = Math.min(1, Math.sqrt(s / buf.length) * 5);
      if (niveau > 0.05) moi.dernierSon = performance.now();
      if (moi.etat !== "ecoute") return;
      const ecoule = (performance.now() - moi.t0) / 1000, reste = Math.max(0, moi.duree_max - ecoule);
      const txt = reste <= 30 ? t("dictee.reste", "Reste {temps}", { temps: mmss(reste) }) : mmss(ecoule);
      if (moi.temps && moi.temps.textContent !== txt) { moi.temps.textContent = txt; moi.temps.classList.toggle("fin", reste <= 30); }
      if (!calme()) {
        histo.push(niveau); histo.shift();
        moi.barres?.forEach((b, i) => { b.style.transform = "scaleY(" + (0.14 + 0.86 * Math.pow(histo[i], 0.75)).toFixed(2) + ")"; });
      }
      const muet = performance.now() - Math.max(moi.dernierSon || 0, moi.t0 || 0) > SANS_SON_MS;
      if (muet && !moi.stable && !moi.prov) { if (!fait) { info(t("dictee.micro_coupe", "Je n'entends rien. Vérifie que ton micro n'est pas coupé."), "attention"); fait = true; } }
      else if (fait) { fait = false; info(moi.stable || moi.prov ? "" : t("dictee.ecoute", "Je t'écoute. Parle normalement : le texte s'écrit ici, en direct.")); }
    }, calme() ? 250 : 50);
  }

  async function demarrer() {
    if (S) return;
    const mic = $("#saisie .micro"), z = $("#texte"); if (!mic || !z) return;
    const moi = S = { etat: "connexion", avant: z.value, stable: "", prov: "", pret: false, file: [] };
    info(t("dictee.autoriser_micro", "Autorise le micro si le navigateur te le demande…"));
    let flux;
    try { flux = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } }); }
    catch (e) { if (S === moi) { S = null; infoBreve(messageMicro(e), "erreur", 12000); } return; }
    if (S !== moi || $("#texte") !== z) { flux.getTracks().forEach((t) => t.stop()); return; }
    moi.flux = flux;
    try {
      moi.ctx = new AudioContext({ latencyHint: "interactive" });
      await moi.ctx.audioWorklet.addModule("/s/dictee-worklet.js");
      if (moi.ctx.state === "suspended") await Promise.race([moi.ctx.resume(), new Promise((r) => setTimeout(r, 2000))]);
    } catch { if (S === moi) echec(moi, t("dictee.navigateur_incompatible", "La dictée en direct ne démarre pas sur ce navigateur.")); else liberer(moi); return; }
    if (S !== moi || $("#texte") !== z) { liberer(moi); return; }
    habiller();
    info(t("dictee.connexion", "Connexion à la dictée…"));
    moi.source = moi.ctx.createMediaStreamSource(flux);
    const analyseur = moi.ctx.createAnalyser(); analyseur.fftSize = 512; moi.source.connect(analyseur);
    moi.noeud = new AudioWorkletNode(moi.ctx, "dictee-micro");
    moi.noeud.port.onmessage = (m) => {
      if (S !== moi || moi.etat === "final") return;
      if (moi.pret && moi.ws.readyState === 1) moi.ws.send(m.data); else if (moi.file.length < 100) moi.file.push(m.data);
    };
    moi.source.connect(moi.noeud); moi.noeud.connect(moi.ctx.destination);          // la sortie est muette : la connexion fait seulement tourner le traitement
    boucle(moi, analyseur);
    // Le WebSocket ne s'ouvre qu'une fois le micro obtenu.
    const ws = moi.ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/api/voix/dictee");
    ws.binaryType = "arraybuffer";
    moi.delaiConnexion = setTimeout(() => { if (S === moi && !moi.pret) echec(moi, t("dictee.ne_repond_pas", "La dictée ne répond pas pour le moment.")); }, 8000);
    ws.onmessage = (m) => { try { surMessage(moi, JSON.parse(m.data)); } catch { /* message illisible : on l'ignore */ } };
    ws.onclose = () => {
      if (S !== moi) return;
      if (!moi.pret) echec(moi, t("dictee.non_joignable", "La dictée n'est pas joignable pour le moment."));
      else if (moi.etat === "final") terminer(moi, "");                              // coupée pendant la finalisation : on garde ce qui était affiché
      else echec(moi, t("dictee.connexion_coupee", "La connexion à la dictée s'est coupée. Ton texte est gardé."));
    };
  }

  // Clic sur ■ : on garde le texte affiché, le texte final arrive 2 à 5 secondes plus tard et le remplace.
  function arreter() {
    const moi = S; if (!moi || moi.etat === "final") return;
    if (moi.etat === "connexion" || !moi.pret) { annuler(); return; }
    moi.etat = "final";
    $("#saisie").classList.add("dictee-fin"); $("#saisie").classList.remove("dictee");
    const mic = $("#saisie .micro");
    if (mic) { mic.innerHTML = moi.icone; mic.classList.remove("enregistre"); mic.setAttribute("aria-label", t("dictee.dicter", "Dicter")); mic.setAttribute("aria-disabled", "true"); }
    info(t("dictee.finalisation", "Finalisation…"));
    setTimeout(() => {                                                              // laisse partir le dernier morceau de 100 ms
      coupeSon(moi);
      if (S === moi && moi.ws.readyState === 1) moi.ws.send(JSON.stringify({ type: "fin" }));
    }, 180);
    moi.delaiFinal = setTimeout(() => { if (S === moi) terminer(moi, ""); infoBreve(t("dictee.trop_long", "La finalisation a pris trop de temps : le texte affiché est gardé."), "attention"); }, ATTENTE_FINAL_MS);
  }

  function annuler() {
    const moi = S; if (!moi || moi.etat === "final") return;
    try { if (moi.ws?.readyState === 1) moi.ws.send(JSON.stringify({ type: "annuler" })); } catch { /* fermée */ }
    annulerLocal(moi);
    infoBreve(t("dictee.annulee", "Dictée annulée : ton texte est comme avant."), "", 3500);
  }

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !S || S.etat === "final") return;
    if (document.body.classList.contains("rc-ouvert") || document.querySelector("dialog[open]")) return;
    e.preventDefault(); annuler();
  });
  addEventListener("pagehide", () => { if (S) liberer(S); });

  return {
    supporte,
    actif: () => Boolean(S),
    bascule: () => (S ? arreter() : demarrer()),
    arreter, annuler,
    // Un envoi pendant la dictée : on arrête, on attend le texte final, puis l'envoi part tout seul.
    surEnvoi: () => { if (!S) return false; S.envoyerApres = true; if (S.etat !== "final") arreter(); if (S) info(t("dictee.puis_envoi", "Finalisation, puis envoi…")); return true; },
    quitter: () => { if (S) { const m = S; S = null; liberer(m); } },
  };
}
