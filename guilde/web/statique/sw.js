// Service worker de Guilde : l'interface s'ouvre vite (coquille en cache), l'API n'est jamais mise en cache.
const CACHE = "guilde-v121";
// avatars3d.js, flamme.js, sons.js, les enregistrements des sons et le logo sont mis en cache à part : s'ils manquent (serveur pas encore redémarré), le reste s'installe quand même.
const COQUILLE = ["/", "/s/i18n.js", "/s/app.js", "/s/campement.js", "/s/pancarte.js", "/s/decor.js", "/s/forge.js", "/s/etabli.js", "/s/tente.js", "/s/menu.js", "/s/parcours.js", "/s/maj.js", "/s/capacites.js", "/s/bibliotheque.js", "/s/decider.js", "/s/medias.js", "/s/reglages-chat.js", "/s/installations.js", "/s/dictee.js", "/s/dictee-worklet.js", "/s/selecteur-modele.js", "/s/controle-pc.js", "/s/overlay-pc.html", "/s/overlay-pc.js", "/s/avatars.js", "/s/icones.js", "/s/app.css", "/s/manifest.webmanifest", "/s/icone.svg", "/s/icone-192.png?v=2"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(COQUILLE).then(() => Promise.all([c.add("/s/avatars3d.js").catch(() => {}), c.add("/s/flamme.js").catch(() => {}), c.add("/s/sons.js").catch(() => {}), c.add("/s/sons/feu-camp.ogg").catch(() => {}), c.add("/s/sons/zip-tente.ogg").catch(() => {}), c.add("/s/sons/grillons.ogg").catch(() => {}), c.add("/s/sons/hibou.ogg").catch(() => {}), c.add("/s/sons/pas-herbe.ogg").catch(() => {}), c.add("/s/symbole.svg").catch(() => {}), c.add("/s/flamou-avatar.svg").catch(() => {})]))).then(() => self.skipWaiting()));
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

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const cible = (e.notification.data && e.notification.data.url) || "/";
  e.waitUntil(self.clients.matchAll({ type: "window" }).then((fenetres) => {
    for (const f of fenetres) { if ("focus" in f) { f.navigate(cible); return f.focus(); } }
    return self.clients.openWindow(cible);
  }));
});

// Notification envoyée par Guilde quand l'application est fermée (contenu minimal, chiffré de bout en bout).
self.addEventListener("push", (e) => {
  let d = { titre: "{{PRODUIT}}", corps: "Du nouveau dans {{PRODUIT}}.", url: "/" };
  try { d = { ...d, ...e.data.json() }; } catch { /* message vide : texte par défaut */ }
  e.waitUntil(self.registration.showNotification(d.titre, {
    body: d.corps, icon: "/s/icone-192.png?v=2", badge: "/s/pastille-96.png?v=2", tag: d.url, data: { url: d.url } }));
});
