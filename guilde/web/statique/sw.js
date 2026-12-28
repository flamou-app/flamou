// Service worker de Guilde : l'interface s'ouvre vite (coquille en cache), l'API n'est jamais mise en cache.
const CACHE = "guilde-v139";
// avatars3d.js, flamme.js, sons.js, les enregistrements des sons et le logo sont mis en cache à part : s'ils manquent (serveur pas encore redémarré), le reste s'installe quand même.
const COQUILLE = ["/", "/s/i18n.js", "/s/app.js", "/s/nouveautes.js", "/s/campement.js", "/s/pancarte.js", "/s/etapes.js", "/s/decor.js", "/s/forge.js", "/s/etabli.js", "/s/tente.js", "/s/menu.js", "/s/parcours.js", "/s/maj.js", "/s/rappels.js", "/s/solidite.js", "/s/capacites.js", "/s/bibliotheque.js", "/s/decider.js", "/s/medias.js", "/s/reglages-chat.js", "/s/installations.js", "/s/dictee.js", "/s/visuels.js", "/s/dictee-worklet.js", "/s/mains-libres.js", "/s/oreille.js", "/s/selecteur-modele.js", "/s/controle-pc.js", "/s/presence-bureau.js", "/s/presence-bureau.css", "/s/overlay-pc.html", "/s/overlay-pc.js", "/s/barre.html", "/s/barre.js", "/s/barre.css", "/s/barre-reglages.js", "/s/avatars.js", "/s/icones.js", "/s/app.css", "/s/manifest.webmanifest", "/s/icone.svg", "/s/icone-192.png?v=2"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(COQUILLE).then(() => Promise.all([c.add("/s/avatars3d.js").catch(() => {}), c.add("/s/flamme.js").catch(() => {}), c.add("/s/feu-vivant.js").catch(() => {}), c.add("/s/sons.js").catch(() => {}), c.add("/s/sons/feu-camp.ogg").catch(() => {}), c.add("/s/sons/zip-tente.ogg").catch(() => {}), c.add("/s/sons/grillons.ogg").catch(() => {}), c.add("/s/sons/hibou.ogg").catch(() => {}), c.add("/s/sons/pas-herbe.ogg").catch(() => {}), c.add("/s/symbole.svg").catch(() => {}), c.add("/s/flamou-avatar.svg").catch(() => {})]))).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((cles) => Promise.all(cles.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  // Réseau d'abord (les mises à jour arrivent tout de suite), cache si le PC est injoignable.
  e.respondWith(fetch(e.request).then((r) => {
    const copie = r.clone();
    if (r.ok) caches.open(CACHE).then((c) => c.put(e.request, copie));
    return r;
  }).catch(() => caches.match(e.request).then((r) => r || caches.match("/"))));
});

const ouvrir = (cible) => self.clients.matchAll({ type: "window" }).then((fenetres) => {
  for (const f of fenetres) { if ("focus" in f) { f.navigate(cible); return f.focus(); } }
  return self.clients.openWindow(cible);
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const d = e.notification.data || {};
  if (e.action && d.rappel) {      // un bouton d'un rappel : fait sans ouvrir la page ; appareil verrouillé ou PC injoignable, la page s'ouvre
    const action = e.action === "terminer" ? "terminer" : "reporter";
    e.waitUntil(fetch(`/api/rappels/${d.rappel}/${action}`, { method: "POST", credentials: "same-origin",
      headers: { "X-Guilde": "1", "Content-Type": "application/json" }, body: JSON.stringify({ sonnerie: d.sonnerie }) })
      .then((r) => { if (!r.ok) throw new Error(r.status); }).catch(() => ouvrir(d.url || "/")));
    return;
  }
  e.waitUntil(ouvrir(d.url || "/"));
});

// Notification envoyée par Guilde quand l'application est fermée (contenu minimal, chiffré de bout en bout).
self.addEventListener("push", (e) => {
  let d = { titre: "{{PRODUIT}}", corps: "Du nouveau dans {{PRODUIT}}.", url: "/" };
  try { d = { ...d, ...e.data.json() }; } catch { /* message vide : texte par défaut */ }
  const montrer = () => self.registration.showNotification(d.titre, {
    body: d.corps, icon: "/s/icone-192.png?v=2", badge: "/s/pastille-96.png?v=2", tag: d.tag || d.url, renotify: Boolean(d.tag), actions: d.actions || [],
    data: { url: d.url, rappel: d.rappel, sonnerie: d.sonnerie } });
  // Un rappel, page sous les yeux : sa carte suffit. Safari retire l'abonnement d'un site qui reçoit sans rien montrer : lui montre toujours.
  const safari = /^((?!chrome|chromium|android).)*safari/i.test(self.navigator.userAgent);
  if (!d.tag || safari) { e.waitUntil(montrer()); return; }
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((l) => l.some((f) => f.focused && f.visibilityState === "visible") ? null : montrer()));
});
