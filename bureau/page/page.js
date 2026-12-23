// Ouverte avec #{"erreur": …} quand Flamou n'a pas démarré. Le texte est écrit tel quel, jamais lu comme une page.
const d = location.hash.length > 1 ? JSON.parse(decodeURIComponent(location.hash.slice(1))) : {};
const lang = String(d.langue || navigator.language || "fr").toLowerCase().startsWith("en") ? "en" : "fr";
document.documentElement.lang = lang;

const TEXTES = {
  fr: {
    reveil: "Flamou se réveille…",
    premiere: "La première fois, cela peut prendre une minute.",
    echec: "Flamou n'a pas pu démarrer",
    details: "Détails : ",
    reessayer: "Réessayer",
    quitter: "Quitter",
  },
  en: {
    reveil: "Flamou is waking up…",
    premiere: "The first launch may take a minute.",
    echec: "Flamou could not start",
    details: "Details: ",
    reessayer: "Retry",
    quitter: "Quit",
  },
}[lang];

document.getElementById("titre").textContent = TEXTES.reveil;
document.getElementById("texte").textContent = TEXTES.premiere;
const btnR = document.getElementById("btn-reessayer");
const btnQ = document.getElementById("btn-quitter");
if (btnR) btnR.textContent = TEXTES.reessayer;
if (btnQ) btnQ.textContent = TEXTES.quitter;

if (d.erreur) {
  document.getElementById("titre").textContent = TEXTES.echec;
  document.getElementById("texte").textContent = d.erreur;
  document.getElementById("journal").textContent = d.journal ? TEXTES.details + d.journal : "";
  document.getElementById("actions").hidden = false;
}
