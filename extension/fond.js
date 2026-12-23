// Extension Guilde : relie Chrome aux agents de Guilde (WebSocket vers 127.0.0.1:8600).
// Lecture compacte (pas de capture d'écran) : une ligne par élément utile, numéroté, + le texte visible.
// Les agents lisent tous les onglets ; ils n'agissent que dans ceux qu'ils ont ouverts (groupe « Guilde »).

const PRODUIT = chrome.runtime.getManifest().name;
let ws = null;
let etat = "deconnecte";
let derniereErreur = "";
let reglages = { adresse: "ws://127.0.0.1:8600", jeton: "" };
let coupe = false;

const attendre = (ms) => new Promise((r) => setTimeout(r, ms));

async function charger() {
  const d = await chrome.storage.local.get(["adresse", "jeton", "coupe"]);
  reglages = { adresse: d.adresse || reglages.adresse, jeton: d.jeton || "" };
  coupe = !!d.coupe;
}

// Les onglets des agents sont ceux du groupe « Guilde » : visible dans Chrome, et retrouvé même après un
// rechargement de l'extension ou un redémarrage de Chrome (la mémoire de session, elle, est effacée).
async function nosOnglets() {
  const s = new Set((await chrome.storage.session.get("onglets")).onglets || []);
  for (const g of await chrome.tabGroups.query({ title: PRODUIT })) {
    for (const t of await chrome.tabs.query({ groupId: g.id })) s.add(t.id);
  }
  return s;
}

async function noterOnglet(id, garder) {
  const s = await nosOnglets();
  garder ? s.add(id) : s.delete(id);
  await chrome.storage.session.set({ onglets: [...s] });
}

// --- connexion ---------------------------------------------------------------------------

function connecter() {
  if (coupe || !reglages.jeton || (ws && ws.readyState <= 1)) return;
  try {
    ws = new WebSocket(reglages.adresse.replace(/\/$/, "") + "/api/navigateur/ws");
  } catch (e) { derniereErreur = String(e); return; }
  ws.onopen = () => ws.send(JSON.stringify({ jeton: reglages.jeton }));
  ws.onmessage = async (e) => {
    const d = JSON.parse(e.data);
    if (d.type === "bienvenue") { etat = "connecte"; derniereErreur = ""; return; }
    if (d.type === "enregistre") { await chrome.storage.local.set({ dernierApprentissage: d }); return; }
    let rep;
    try { rep = { id: d.id, resultat: await executer(d) }; }
    catch (err) { rep = { id: d.id, erreur: String(err && err.message || err) }; }
    if (ws && ws.readyState === 1) ws.send(JSON.stringify(rep));
  };
  ws.onclose = (e) => {
    etat = "deconnecte";
    if (e.code === 4401) derniereErreur = `code refusé : prends-en un nouveau dans ${PRODUIT}, page Connexions`;
    else if (e.code === 4403) derniereErreur = `connexion refusée par ${PRODUIT}`;
    ws = null;
    if (!coupe && e.code !== 4401) setTimeout(connecter, 5000);
  };
  ws.onerror = () => { derniereErreur = `${PRODUIT} injoignable (le service tourne-t-il ?)`; };
}

// Tient le service worker éveillé et la connexion vivante.
setInterval(() => { if (ws && ws.readyState === 1) ws.send('{"type":"ping"}'); }, 20000);
chrome.alarms.create("veille", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(() => { if (!ws) charger().then(connecter); });
chrome.runtime.onStartup.addListener(() => charger().then(connecter));
chrome.runtime.onInstalled.addListener(() => charger().then(connecter));
chrome.tabs.onRemoved.addListener((id) => noterOnglet(id, false));
charger().then(connecter);

// --- apprendre une tâche : l'utilisateur montre, l'extension note les étapes ----------------------------

async function apprentissage() { return (await chrome.storage.local.get("enreg")).enreg || null; }

// Les étapes arrivent vite (clic puis changement de page) : on les écrit l'une après l'autre.
let fileEtapes = Promise.resolve();
function noterEtape(e) {
  fileEtapes = fileEtapes.then(async () => {
    const en = await apprentissage();
    if (!en) return;
    en.etapes.push(e);
    await chrome.storage.local.set({ enreg: en });
  }).catch(() => {});
  return fileEtapes;
}

chrome.tabs.onUpdated.addListener(async (id, info, tab) => {
  const en = await apprentissage();
  if (!en || en.onglet !== id) return;
  if (info.url && /^https?:/.test(info.url)) await noterEtape({ action: "aller", url: info.url });
  if (info.status === "complete") await chrome.scripting.executeScript({ target: { tabId: id }, func: enregistreurDansPage }).catch(() => {});
});

chrome.runtime.onMessage.addListener((m, s, repondre) => {
  if (m.type !== "etape") return false;
  apprentissage().then((en) => { if (en && s.tab && s.tab.id === en.onglet) noterEtape(m.etape); });
  return false;
});

chrome.runtime.onMessage.addListener((m, _s, repondre) => {
  if (m.type === "etape") return false;
  (async () => {
    if (m.type === "apprendre") {
      const [t] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
      if (!t || !/^https?:/.test(t.url || "")) { repondre({ erreur: "ouvre d'abord la page de départ dans l'onglet actif" }); return; }
      await chrome.storage.local.remove("dernierApprentissage");
      await chrome.storage.local.set({ enreg: { onglet: t.id, nom: m.nom || "", etapes: [{ action: "aller", url: t.url }] } });
      await chrome.scripting.executeScript({ target: { tabId: t.id }, func: enregistreurDansPage }).catch(() => {});
      repondre({ ok: true });
      return;
    }
    if (m.type === "terminer") {
      await fileEtapes;
      const en = await apprentissage();
      await chrome.storage.local.remove("enreg");
      if (!en) { repondre({ erreur: "aucun apprentissage en cours" }); return; }
      if (!ws || ws.readyState !== 1) { repondre({ erreur: `${PRODUIT} n'est pas connecté : l'enregistrement est perdu` }); return; }
      ws.send(JSON.stringify({ type: "enregistrement", nom: m.nom || en.nom, description: m.description || "", etapes: en.etapes }));
      repondre({ ok: true, etapes: en.etapes.length });
      return;
    }
    if (m.type === "abandonner") { await chrome.storage.local.remove("enreg"); repondre({ ok: true }); return; }
    if (m.type === "apprentissage") {
      const en = await apprentissage();
      repondre({ en_cours: !!en, etapes: en ? en.etapes.length : 0, dernier: (await chrome.storage.local.get("dernierApprentissage")).dernierApprentissage || null });
      return;
    }
    repondre(await etatPopup(m));
  })().catch((err) => repondre({ erreur: "erreur de l'extension : " + (err && err.message || err) }));
  return true;
});

async function etatPopup(m) {
    if (m.type === "regler") {
      const d = { adresse: m.adresse || reglages.adresse, coupe: false };
      if (m.jeton) d.jeton = m.jeton;
      await chrome.storage.local.set(d);
      await charger();
      if (ws) ws.close();
      ws = null;
      connecter();
    } else if (m.type === "couper") {
      await chrome.storage.local.set({ coupe: true });
      coupe = true;
      if (ws) ws.close();
    }
    return { etat, erreur: derniereErreur, adresse: reglages.adresse, onglets: (await nosOnglets()).size };
}

// --- actions -------------------------------------------------------------------------------

async function chargement(id, max = 15000) {
  const fin = Date.now() + max;
  await attendre(300);
  while (Date.now() < fin) {
    const t = await chrome.tabs.get(id);
    if (t.status === "complete") break;
    await attendre(250);
  }
  await attendre(400);
}

async function dansPage(id, func, args = []) {
  const [r] = await chrome.scripting.executeScript({ target: { tabId: id }, func, args });
  if (r && r.result && r.result.__erreur) throw new Error(r.result.__erreur);
  return r ? r.result : null;
}

async function lire(id, tout = false) {
  return dansPage(id, lireDansPage, [!!tout]);
}

async function grouper(id) {
  const t = await chrome.tabs.get(id);
  const [existant] = await chrome.tabGroups.query({ title: PRODUIT, windowId: t.windowId });
  try {
    if (existant) { await chrome.tabs.group({ tabIds: id, groupId: existant.id }); return; }
  } catch (e) { /* groupe fermé entre-temps : on en crée un autre */ }
  const g = await chrome.tabs.group({ tabIds: id });
  await chrome.tabGroups.update(g, { title: PRODUIT, color: "orange", collapsed: false });
  await chrome.storage.session.set({ groupe: g });
}

async function executer(d) {
  const id = d.onglet;
  switch (d.action) {
    case "onglets": {
      const s = await nosOnglets();
      const tous = await chrome.tabs.query({});
      return { onglets: tous.filter((t) => /^https?:/.test(t.url || "")).map((t) => ({
        id: t.id, titre: t.title || "", url: t.url || "", actif: t.active, guilde: s.has(t.id) })) };
    }
    case "ouvrir": {
      const t = await chrome.tabs.create({ url: d.url, active: false });
      await noterOnglet(t.id, true);
      await grouper(t.id);
      await chargement(t.id);
      return { onglet: t.id, page: await lire(t.id) };
    }
    case "lire":
      return lire(id, d.tout);
    case "cliquer":
      await dansPage(id, cliquerDansPage, [d.ref]);
      await chargement(id, 10000);
      return { page: await lire(id) };
    case "ecrire":
      await dansPage(id, ecrireDansPage, [d.ref, d.texte, !!d.entree]);
      await chargement(id, d.entree ? 10000 : 1000);
      return { page: await lire(id) };
    case "choisir":
      await dansPage(id, choisirDansPage, [d.ref, d.option]);
      await attendre(500);
      return { page: await lire(id) };
    case "defiler":
      await dansPage(id, (sens) => scrollBy(0, (sens === "haut" ? -0.8 : 0.8) * innerHeight), [d.sens]);
      await attendre(400);
      return { page: await lire(id) };
    case "aller":
      if (d.url === "retour") await chrome.tabs.goBack(id);
      else await chrome.tabs.update(id, { url: d.url });
      await chargement(id);
      return { page: await lire(id) };
    case "fermer":
      await chrome.tabs.remove(id);
      await noterOnglet(id, false);
      return { ok: true };
    case "capture":
      return { image: await capturer(id, d.qualite || 60, d.largeur) };
    case "flux_debut":
      await fluxDebut(id, d.qualite || 50, d.largeur || 1000);
      return { ok: true };
    case "flux_garder":
      fluxGarder(id);
      return { ok: true };
    case "flux_fin":
      await fluxFin(id);
      return { ok: true };
    case "montrer": {
      // L'utilisateur reprend la main : l'onglet passe au premier plan dans sa fenêtre.
      const t = await chrome.tabs.update(id, { active: true });
      await chrome.windows.update(t.windowId, { focused: true });
      return { ok: true };
    }
    default:
      throw new Error("action inconnue : " + d.action);
  }
}

// Capture d'un onglet, même en arrière-plan (protocole de débogage). Pendant l'écran en direct, on reste
// attaché (une seule bannière « débogage » dans Chrome) et on se détache 15 s après la dernière image.
const attaches = new Map();
async function capturer(id, qualite, largeur) {
  if (!attaches.has(id)) {
    await chrome.debugger.attach({ tabId: id }, "1.3");
    attaches.set(id, null);
  }
  clearTimeout(attaches.get(id));
  // Pendant un direct, on reste attaché (fluxFin s'occupe du détachement) ; sinon, détachement 15 s après.
  attaches.set(id, flux.has(id) ? null
    : setTimeout(() => { attaches.delete(id); chrome.debugger.detach({ tabId: id }).catch(() => {}); }, 15000));
  const opts = { format: "jpeg", quality: qualite };
  if (largeur) {
    const m = await chrome.debugger.sendCommand({ tabId: id }, "Page.getLayoutMetrics");
    const v = m.cssVisualViewport || m.visualViewport;
    opts.clip = { x: v.pageX, y: v.pageY, width: v.clientWidth, height: v.clientHeight, scale: Math.min(1, largeur / v.clientWidth) };
  }
  const r = await chrome.debugger.sendCommand({ tabId: id }, "Page.captureScreenshot", opts);
  return "data:image/jpeg;base64," + r.data;
}
chrome.debugger.onDetach.addListener((src) => {
  if (src.tabId) { clearTimeout(attaches.get(src.tabId)); attaches.delete(src.tabId); flux.delete(src.tabId); }
});

// Écran en direct : Chrome envoie une image à chaque changement à l'écran (rien quand rien ne bouge).
// Guilde dit « garder » tant que quelqu'un regarde ; sans nouvelles pendant 15 s, le flux s'arrête.
const flux = new Map();   // onglet → minuteur d'arrêt
async function fluxDebut(id, qualite, largeur) {
  if (!attaches.has(id)) { await chrome.debugger.attach({ tabId: id }, "1.3"); }
  clearTimeout(attaches.get(id));
  attaches.set(id, null);
  if (!flux.has(id)) {
    await chrome.debugger.sendCommand({ tabId: id }, "Page.startScreencast", { format: "jpeg", quality: qualite, maxWidth: largeur, maxHeight: 2000 });
  }
  fluxGarder(id);
}
function fluxGarder(id) {
  clearTimeout(flux.get(id));
  flux.set(id, setTimeout(() => fluxFin(id), 15000));
}
async function fluxFin(id) {
  clearTimeout(flux.get(id));
  if (!flux.delete(id)) return;
  try { await chrome.debugger.sendCommand({ tabId: id }, "Page.stopScreencast"); } catch (e) { /* onglet fermé */ }
  attaches.set(id, setTimeout(() => { attaches.delete(id); chrome.debugger.detach({ tabId: id }).catch(() => {}); }, 5000));
}
chrome.debugger.onEvent.addListener((src, methode, p) => {
  if (methode !== "Page.screencastFrame" || !src.tabId) return;
  chrome.debugger.sendCommand({ tabId: src.tabId }, "Page.screencastFrameAck", { sessionId: p.sessionId }).catch(() => {});
  if (flux.has(src.tabId) && ws && ws.readyState === 1) ws.send(JSON.stringify({ type: "image", onglet: src.tabId, data: p.data }));
});

// --- fonctions injectées dans la page (autonomes : rien de l'extension n'y est visible) -------

function lireDansPage(tout) {
  const MAX_TEXTE = tout ? 6000 : 1500, MAX_ELEMENTS = tout ? 400 : 120;
  const net = (s, n) => (s || "").replace(/\s+/g, " ").trim().slice(0, n);
  // Ce qu'un humain lit à côté de l'élément : <label>, aria-labelledby, ou le texte autour d'une case.
  const etiquetteDe = (el) => (el.labels && el.labels[0] && el.labels[0].innerText) || (el.closest("label") && el.closest("label").innerText) || "";
  const texteRelie = (el) => {
    const ids = (el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean);
    const t = ids.map((i) => (document.getElementById(i) || {}).innerText || "").join(" ").trim();
    if (t) return t;
    if (/^(checkbox|radio)$/i.test(el.type || "") || /^(radio|checkbox|switch)$/.test(el.getAttribute("role") || "")) {
      const e = etiquetteDe(el) || (el.parentElement && el.parentElement.innerText) || "";
      return e.trim();
    }
    return "";
  };
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const st = getComputedStyle(el);
    if (st.visibility === "hidden" || st.display === "none" || st.opacity === "0") return false;
    return tout || (r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth);
  };
  const SEL = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=link],[role=checkbox],' +
    '[role=radio],[role=tab],[role=menuitem],[role=option],[role=switch],[role=combobox],[role=textbox],[contenteditable="true"],[contenteditable=""]';
  const CLIQUABLE = 'a[href],button,[role=button],[role=link]';
  let n = +(document.documentElement.dataset.gmax || 0);
  const lignes = [];
  const pris = new Set();
  for (const el of document.querySelectorAll(SEL)) {
    if (lignes.length >= MAX_ELEMENTS) break;
    if (!visible(el)) continue;
    const parent = el.parentElement && el.parentElement.closest(CLIQUABLE);
    if (parent && pris.has(parent) && !el.matches("input,select,textarea")) continue;
    pris.add(el);
    if (!el.dataset.gref) el.dataset.gref = String(++n);
    const t = el.tagName.toLowerCase(), type = (el.getAttribute("type") || "").toLowerCase();
    let role = el.getAttribute("role") ||
      { a: "lien", button: "bouton", select: "liste", textarea: "champ", summary: "bouton" }[t] ||
      (t === "input" ? ({ checkbox: "case", radio: "choix", submit: "envoi", button: "bouton", password: "motdepasse",
        file: "fichier", image: "envoi" }[type] || "champ") : (el.isContentEditable ? "champ" : "bouton"));
    if (t === "button" && el.form && (type === "submit" || !type)) role = "envoi";
    if (role === "textbox" || role === "combobox") role = "champ";
    if (role === "radio") role = "choix";
    if (role === "checkbox" || role === "switch") role = "case";
    let lib = el.getAttribute("aria-label") || texteRelie(el) ||
      (t === "input" || t === "textarea" || t === "select" ? (etiquetteDe(el) || el.placeholder || el.name || el.title)
        : (el.innerText || el.title || (el.querySelector("img[alt]") || {}).alt || el.value || ""));
    lib = net(lib, 60).replace(/"/g, "'");
    if (!lib && !/champ|liste|case|choix|motdepasse|fichier/.test(role)) continue;    // rien à dire : on ne paie pas la ligne
    // Lien au milieu d'un texte : il reste dans le texte, marqué de son numéro (« fab lab[8] »), sans ligne à part.
    if (role === "lien" && el.closest("p,li,td,dd,blockquote") && net(el.innerText, 5)) { el.dataset.gtexte = "1"; continue; }
    let extra = "";
    if (role === "motdepasse") extra = el.value ? " = •••" : "";
    else if (role === "champ") extra = net(el.value || (el.isContentEditable ? el.innerText : ""), 40) ? ` = "${net(el.value || el.innerText, 40)}"` : "";
    else if (t === "select") extra = ` = "${net(el.options[el.selectedIndex] && el.options[el.selectedIndex].text, 40)}"`;
    if (el.checked) extra += " (coché)";
    if (el.disabled || el.getAttribute("aria-disabled") === "true") extra += " (inactif)";
    lignes.push(`[${el.dataset.gref}] ${role} "${lib}"${extra}`);
  }
  document.documentElement.dataset.gmax = String(n);
  // Texte visible, hors éléments déjà listés ; les titres sont marqués #.
  const morceaux = [];
  let taille = 0;
  const marche = document.createTreeWalker(document.body || document.documentElement, NodeFilter.SHOW_TEXT);
  let dernierBloc = null;
  while (marche.nextNode() && taille < MAX_TEXTE) {
    const nd = marche.currentNode, p = nd.parentElement;
    const s = net(nd.nodeValue, 400);
    if (!s || !p || p.closest("script,style,noscript,svg") || !visible(p)) continue;
    const lien = p.closest("a[data-gtexte]");
    if (!lien && p.closest(SEL)) continue;
    const bloc = p.closest("h1,h2,h3,h4,p,li,td,th,dd,dt,div,section,article,label") || p;
    const titre = /^H[1-4]$/.test(bloc.tagName);
    const sep = bloc === dernierBloc ? " " : "\n" + (titre ? "# " : "");
    dernierBloc = bloc;
    morceaux.push(sep + s + (lien ? `[${lien.dataset.gref}]` : ""));
    taille += s.length + 1;
  }
  const h = document.documentElement.scrollHeight - innerHeight;
  return {
    titre: document.title, url: location.href, elements: lignes,
    texte: morceaux.join("").trim().slice(0, MAX_TEXTE),
    position: h > 10 ? `${Math.round(scrollY / h * 100)} %, ${scrollY < h - 10 ? "il y a la suite plus bas" : "bas de page"}` : "page entière visible",
  };
}

function cliquerDansPage(ref) {
  const el = document.querySelector(`[data-gref="${ref}"]`);
  if (!el) return { __erreur: `élément [${ref}] introuvable : relis la page (nav_lire)` };
  el.scrollIntoView({ block: "center" });
  const r = el.getBoundingClientRect();
  const o = { bubbles: true, cancelable: true, view: window, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 };
  for (const t of ["pointerdown", "mousedown", "pointerup", "mouseup"]) el.dispatchEvent(new (t.startsWith("pointer") ? PointerEvent : MouseEvent)(t, o));
  el.click();
  return { ok: true };
}

function ecrireDansPage(ref, texte, entree) {
  const el = document.querySelector(`[data-gref="${ref}"]`);
  if (!el) return { __erreur: `élément [${ref}] introuvable : relis la page (nav_lire)` };
  const type = (el.getAttribute("type") || "").toLowerCase();
  const indices = [el.name, el.id, el.getAttribute("autocomplete"), el.getAttribute("aria-label"), el.placeholder].join(" ").toLowerCase();
  if (type === "password" || /cc-|card|carte|cvv|cvc|iban|bic|password|mot de passe|mdp|\bpin\b/.test(indices))
    return { __erreur: "refusé : jamais de mot de passe ni de donnée bancaire. C'est à l'utilisateur de le saisir." };
  el.scrollIntoView({ block: "center" });
  el.focus();
  if (el.isContentEditable) {
    document.execCommand("selectAll", false, null);
    document.execCommand("insertText", false, texte);
  } else {
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, texte);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }
  if (entree) {
    for (const t of ["keydown", "keypress", "keyup"])
      el.dispatchEvent(new KeyboardEvent(t, { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true }));
    if (el.form && el.tagName === "INPUT") el.form.requestSubmit ? el.form.requestSubmit() : el.form.submit();
  }
  return { ok: true };
}

function choisirDansPage(ref, option) {
  const el = document.querySelector(`[data-gref="${ref}"]`);
  if (!el || el.tagName !== "SELECT") return { __erreur: `[${ref}] n'est pas une liste déroulante` };
  const o = [...el.options].find((x) => x.text.trim().toLowerCase() === option.toLowerCase())
    || [...el.options].find((x) => x.text.toLowerCase().includes(option.toLowerCase()));
  if (!o) return { __erreur: `option introuvable : ${option} (choix : ${[...el.options].map((x) => x.text.trim()).slice(0, 15).join(", ")})` };
  el.value = o.value;
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
  return { ok: true };
}

// Écoute ce que fait l'utilisateur pendant un apprentissage. Chaque élément est noté par son rôle et son libellé
// (comme dans la lecture compacte), jamais par sa position ; un mot de passe ou une carte n'est jamais noté.
function enregistreurDansPage() {
  if (window.__guildeEnreg) return;
  window.__guildeEnreg = true;
  const net = (s, n) => (s || "").replace(/\s+/g, " ").trim().slice(0, n);
  // Ce qu'un humain lit à côté de l'élément : <label>, aria-labelledby, ou le texte autour d'une case.
  const etiquetteDe = (el) => (el.labels && el.labels[0] && el.labels[0].innerText) || (el.closest("label") && el.closest("label").innerText) || "";
  const texteRelie = (el) => {
    const ids = (el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean);
    const t = ids.map((i) => (document.getElementById(i) || {}).innerText || "").join(" ").trim();
    if (t) return t;
    if (/^(checkbox|radio)$/i.test(el.type || "") || /^(radio|checkbox|switch)$/.test(el.getAttribute("role") || "")) {
      const e = etiquetteDe(el) || (el.parentElement && el.parentElement.innerText) || "";
      return e.trim();
    }
    return "";
  };
  const SEL = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=link],[role=checkbox],' +
    '[role=radio],[role=tab],[role=menuitem],[role=option],[role=switch],[role=combobox],[role=textbox],[contenteditable="true"],[contenteditable=""]';
  const decrire = (el) => {
    const t = el.tagName.toLowerCase(), type = (el.getAttribute("type") || "").toLowerCase();
    let role = el.getAttribute("role") || { a: "lien", button: "bouton", select: "liste", textarea: "champ", summary: "bouton" }[t] ||
      (t === "input" ? ({ checkbox: "case", radio: "choix", submit: "envoi", button: "bouton", password: "motdepasse" }[type] || "champ")
        : (el.isContentEditable ? "champ" : "bouton"));
    if (t === "button" && el.form && (type === "submit" || !type)) role = "envoi";
    if (role === "textbox" || role === "combobox") role = "champ";
    if (role === "radio") role = "choix";
    if (role === "checkbox" || role === "switch") role = "case";
    const lib = el.getAttribute("aria-label") || texteRelie(el) || (/^(input|textarea|select)$/.test(t) ? (etiquetteDe(el) || el.placeholder || el.name || el.title)
      : (el.innerText || el.title || (el.querySelector("img[alt]") || {}).alt || el.value || ""));
    return { role, libelle: net(lib, 60).replace(/"/g, "'") };
  };
  const secret = (el) => {
    const i = [el.name, el.id, el.getAttribute("autocomplete"), el.getAttribute("aria-label"), el.placeholder].join(" ").toLowerCase();
    return (el.getAttribute("type") || "").toLowerCase() === "password" || /cc-|card|carte|cvv|cvc|iban|bic|password|mot de passe|mdp|\bpin\b/.test(i);
  };
  const envoyer = (etape) => { try { chrome.runtime.sendMessage({ type: "etape", etape: { url: location.href, ...etape } }); } catch (e) { /* extension rechargée */ } };
  document.addEventListener("click", (ev) => {
    const el = ev.target.closest && ev.target.closest(SEL);
    if (!el || el.matches("input:not([type=checkbox]):not([type=radio]):not([type=submit]):not([type=button]),textarea,select,[contenteditable]")) return;
    envoyer({ action: "cliquer", ...decrire(el) });
  }, true);
  document.addEventListener("change", (ev) => {
    const el = ev.target;
    if (!el.matches || !el.matches("input,textarea,select")) return;
    if (el.tagName === "SELECT") { envoyer({ action: "choisir", ...decrire(el), option: net(el.options[el.selectedIndex]?.text, 100) }); return; }
    if (/^(checkbox|radio)$/i.test(el.type)) return;      // déjà noté par le clic
    envoyer({ action: "ecrire", ...decrire(el), texte: secret(el) ? "" : String(el.value).slice(0, 500), secret: secret(el) });
  }, true);
  document.addEventListener("focusout", (ev) => {
    const el = ev.target;
    if (el && el.isContentEditable) envoyer({ action: "ecrire", ...decrire(el), texte: net(el.innerText, 500), secret: false });
  }, true);
  document.addEventListener("keydown", (ev) => {
    if (ev.key !== "Enter" || ev.shiftKey) return;
    const el = ev.target;
    if (!el.matches || !el.matches("input,textarea,[contenteditable]")) return;
    if (!el.isContentEditable) envoyer({ action: "ecrire", ...decrire(el), texte: secret(el) ? "" : String(el.value).slice(0, 500), secret: secret(el) });
    envoyer({ action: "entree", ...decrire(el) });
  }, true);
}
