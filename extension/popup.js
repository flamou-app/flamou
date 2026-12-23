const $ = (s) => document.querySelector(s);
const PRODUIT = chrome.runtime.getManifest().name;
document.querySelectorAll(".produit").forEach((e) => { e.textContent = PRODUIT; });

async function afficher() {
  const r = await chrome.runtime.sendMessage({ type: "etat" });
  $("#etat").textContent = r.etat === "connecte" ? `Connecté à ${PRODUIT} · ${r.onglets} onglet(s) ${PRODUIT}` : `Déconnecté${r.erreur ? " : " + r.erreur : ""}`;
  $("#etat").className = "etat " + (r.etat === "connecte" ? "connecte" : "deconnecte");
  $("#adresse").value = r.adresse;
}

$("#connecter").addEventListener("click", async () => {
  await chrome.runtime.sendMessage({ type: "regler", adresse: $("#adresse").value.trim(), jeton: $("#code").value.trim() || null });
  $("#code").value = "";
  setTimeout(afficher, 800);
});
$("#couper").addEventListener("click", async () => { await chrome.runtime.sendMessage({ type: "couper" }); setTimeout(afficher, 300); });
afficher();

async function afficherApprentissage() {
  const a = await chrome.runtime.sendMessage({ type: "apprentissage" });
  if (a.erreur) { $("#resultat").hidden = false; $("#resultat").className = "etat deconnecte"; $("#resultat").textContent = a.erreur; return; }
  $("#apprendre").hidden = a.en_cours;
  $("#en-cours").hidden = !a.en_cours;
  if (a.en_cours) $("#compteur").textContent = `Enregistrement : ${a.etapes} étape(s) notée(s)`;
  if (a.dernier) {
    $("#resultat").hidden = false;
    $("#resultat").className = "etat " + (a.dernier.ok ? "connecte" : "deconnecte");
    $("#resultat").textContent = a.dernier.ok ? `Compétence « ${a.dernier.nom} » apprise. Lance-la avec /${a.dernier.nom}.` : `Échec : ${a.dernier.erreur}`;
  }
}

$("#commencer").addEventListener("click", async () => {
  const r = await chrome.runtime.sendMessage({ type: "apprendre", nom: $("#nom-tache").value.trim() });
  if (r.erreur) { $("#resultat").hidden = false; $("#resultat").className = "etat deconnecte"; $("#resultat").textContent = r.erreur; return; }
  window.close();   // L'utilisateur fait sa manipulation ; il rouvrira la fenêtre pour terminer
});
$("#terminer").addEventListener("click", async () => {
  const r = await chrome.runtime.sendMessage({ type: "terminer", description: $("#nom-tache").value.trim() });
  $("#resultat").hidden = false;
  $("#resultat").className = "etat " + (r.erreur ? "deconnecte" : "connecte");
  $("#resultat").textContent = r.erreur || `Envoyé à ${PRODUIT} (${r.etapes} étapes)…`;
  setTimeout(afficherApprentissage, 1200);
});
$("#abandonner").addEventListener("click", async () => { await chrome.runtime.sendMessage({ type: "abandonner" }); afficherApprentissage(); });
afficherApprentissage();
setInterval(afficherApprentissage, 1500);
