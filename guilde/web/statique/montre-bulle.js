// « Montre-moi », la suite : l'avatar en bas à droite réfléchit, répond dans une grande bulle de BD, et on continue à discuter avec lui.
// Sa fenêtre (bureau/src/montre.rs) ne prend la souris que sur la bulle et l'avatar : le reste de l'écran est libre.
// La première réponse vient du modèle de vision (guilde/montre.py) ; s'il faut chercher ou agir, l'agent la donne dans sa conversation.
import { avatar, nomEtat } from "/s/avatars.js";
import { demarrer3D } from "/s/avatars3d.js";
import { animerFeux } from "/s/feu-vivant.js";
import { ico } from "/s/icones.js";
import { visuels } from "/s/visuels.js";
import { t } from "./i18n.js";

const $ = (s) => document.querySelector(s);
const majuscule = (x) => x.charAt(0).toUpperCase() + x.slice(1);
const calme = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

export async function ouvrirBulle({ api, esc, leger, ordre }) {
  const VIS = visuels({ esc, ico, langue: () => document.documentElement.lang || "fr" });
  let D = (await api("/api/montre/bulle")).bulle;
  if (!D) return ordre("fermer");
  const agents = (await api("/api/agents")).agents;
  const qui = agents.find((a) => a.id === D.agent) || agents[0] || { id: "majordome", nom: "{{PRODUIT}}" };
  const passes = [];                          // les échanges d'avant : [question, réponse]
  let S = null, saisie = false, repliee = false, activite = "", panne = "", taille = "";
  demarrer3D(); animerFeux({ calme });

  $("#montre").innerHTML = `<div class="mb-page"><section class="mb-bulle" aria-label="${esc(t("montre.bulle", "Réponse de {nom}", { nom: qui.nom }))}">
      <button type="button" class="mb-croix" data-b="fermer" aria-label="${esc(t("montre.fermer", "Fermer"))}">×</button>
      <div class="mb-fil" id="mb-fil" aria-live="polite"></div><div id="mb-bas"></div></section>
    <button type="button" class="mb-avatar" data-b="avatar" title="${esc(t("montre.parler", "Parler à {nom}", { nom: qui.nom }))}" aria-label="${esc(t("montre.parler", "Parler à {nom}", { nom: qui.nom }))}"></button></div>`;

  // Où en est la question en cours : { attend, texte, erreur, accord }
  function etat() {
    if (D.etat === "erreur") return { erreur: D.texte };
    if (D.etat === "proposer") return { propose: true };
    if (D.etat === "repondu") return { texte: D.texte };
    if (D.etat === "confie" && S) return { texte: S.reponse, attend: !S.fini, accord: S.accord };
    return { attend: true };
  }

  function dessiner() {
    const e = etat(), pense = Boolean(e.attend && !e.texte), court = pense && !passes.length && !saisie && !e.accord;
    const p = $(".mb-page"), z = $("#mb-fil"), bas = z.scrollHeight - z.scrollTop - z.clientHeight < 30, avant = z.dataset.n;
    p.classList.toggle("pense", court); p.classList.toggle("repliee", repliee);
    const dit = pense ? `<p class="mb-pense">${esc(D.etat === "confie" ? (activite && activite !== "repos" ? majuscule(nomEtat(activite)) : t("montre.cherche", "Je m'en occupe")) : t("montre.je_regarde", "Je regarde"))}<i></i><i></i><i></i></p>`
      : e.erreur ? `<p class="mo-etat erreur" role="alert">${esc(e.erreur)}</p>`
      : e.propose ? `<p>${esc(t("montre.proposer", "Il faut chercher pour te répondre. {nom} utilise une IA en ligne : elle recevra ta question et le texte de cette zone, jamais l'image.", { nom: qui.nom }))}</p>` : `<div class="mb-texte">${leger(VIS.enMots(e.texte || ""))}</div>`;
    z.innerHTML = passes.map(([q, r]) => `<b class="q">${esc(q)}</b><div class="mb-texte ancien">${leger(VIS.enMots(r))}</div>`).join("")
      + (court ? "" : `<b class="q" id="mb-question">${esc(D.question)}</b>`) + dit
      + (e.accord ? `<p class="mb-accord">${ico("main", 15)} ${esc(t("barre.accord", "Ton accord est attendu : {quoi}", { quoi: e.accord }))}</p>` : "");
    const boutons = (e.propose ? `<button type="button" class="bouton petit principal" data-b="chercher">${esc(t("montre.chercher", "Chercher"))}</button>` : "")
      + (D.suivi && !pense ? `<button type="button" class="bouton petit" data-b="conversation">${esc(t("montre.conversation", "Ouvrir la conversation"))}</button>` : "")
      + (!saisie && !e.attend ? `<button type="button" class="bouton petit" data-b="repondre">${esc(t("montre.encore", "Une autre question ?"))}</button>` : "");
    let b = $("#mb-actions");
    if (!b) { $("#mb-bas").innerHTML = `<div id="mb-form"></div><p class="mo-etat erreur" id="mb-panne" role="alert"></p><div class="mo-actions" id="mb-actions"></div>`; b = $("#mb-actions"); }
    b.innerHTML = boutons; b.hidden = !boutons;
    $("#mb-panne").textContent = panne; $("#mb-panne").hidden = !panne;
    if (saisie && !$("#mb-saisie")) {
      $("#mb-form").innerHTML = `<form><textarea id="mb-saisie" rows="1" maxlength="4000" aria-label="${esc(t("montre.question", "Ta question"))}" placeholder="${esc(t("montre.encore", "Une autre question ?"))}"></textarea>
        <button type="submit" class="rond envoyer" aria-label="${esc(t("app.dec.envoyer", "Envoyer"))}"><svg class="ic" viewBox="0 0 24 24"><path d="M12 19V5M6 11l6-6 6 6"/></svg></button></form>`;
      const q = $("#mb-saisie");
      q.addEventListener("input", () => { q.style.height = "auto"; q.style.height = Math.min(q.scrollHeight, 120) + "px"; mesurer(); });
      q.addEventListener("keydown", (ev) => { if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); envoyer(); } });
      q.form.addEventListener("submit", (ev) => { ev.preventDefault(); envoyer(); });
    }
    const a = $(".mb-avatar"), pose = e.accord ? "attend" : e.attend ? (e.texte ? "ecrit" : "reflechit") : "repos";
    if (a.dataset.pose !== pose) { a.dataset.pose = pose; a.innerHTML = avatar(qui, pose, 96); }
    mesurer();
    // Une nouvelle question : on la voit du début. Pendant l'écriture, on suit le texte si on était en bas.
    if (avant !== String(D.n)) { z.dataset.n = D.n; $("#mb-question")?.scrollIntoView({ block: "start" }); } else if (bas && e.attend) z.scrollTop = z.scrollHeight;
  }

  function mesurer() {
    const r = $(".mb-page").getBoundingClientRect();
    const zones = [".mb-bulle", ".mb-avatar"].map((s) => $(s).getBoundingClientRect()).filter((z) => z.width).map((z) => [z.x, z.y, z.width, z.height].map(Math.round).join());
    const dit = `${Math.ceil(r.width)},${Math.ceil(r.height)}|${zones.join(";")}`;
    if (dit !== taille) { taille = dit; ordre("place", dit); }
  }
  // La fenêtre n'est jamais plus haute que les trois quarts de l'écran : au-delà, la bulle défile.
  document.documentElement.style.setProperty("--mb-haut", Math.round(screen.availHeight * 0.75 - 130) + "px");

  function ouvrirSaisie() { repliee = false; saisie = true; dessiner(); ordre("clavier"); $("#mb-saisie").focus(); }

  async function envoyer() {
    const q = $("#mb-saisie"), texte = q.value.trim(), e = etat();
    if (!texte) return;
    if (e.attend) { panne = t("montre.attends", "Laisse-moi finir cette réponse d'abord."); return dessiner(); }
    const avant = [D.question, e.texte || ""];
    try {
      const d = await api("/api/montre/question", { question: texte });
      if (avant[1]) passes.push(avant);
      D = d; S = null; panne = ""; q.value = ""; q.style.height = "auto";
      suivre();
    } catch (x) { panne = x.message; }
    dessiner();
  }

  // --- la réponse de l'agent, dans sa conversation ---
  function suivre() {
    if (D.etat !== "confie" || !D.suivi || S?.id === D.suivi.id) return;
    S = { id: D.suivi.id, fil: D.suivi.fil, agent: D.suivi.agent, reponse: "", fini: false, accord: "", carte: "" };
    rattraper();
  }
  function recevoir(m) {
    if (m.id <= S.id) return;
    const v = m.auteur === "guilde" && String(m.texte).match(/^(Carte de validation )?(V-\d+) /);
    if (v?.[1]) { S.carte = v[2]; S.accord = String(m.affiche || m.texte).replace(/^Carte de validation V-\d+\s*:?\s*/, "").split("\n")[0].slice(0, 160); }
    else if (v && v[2] === S.carte) { S.accord = S.carte = ""; S.fini = S.direct = false; }
    else if (m.auteur === "agent:" + S.agent) { S.reponse = m.texte; S.fini = true; S.direct = false; }
    else if (m.auteur === "guilde" && m.panne) { D = { ...D, etat: "erreur", texte: [m.panne.erreur, m.panne.note].filter(Boolean).join(" ") || m.affiche || m.texte }; }
  }
  async function rattraper() {
    const moi = S; if (!moi) return;
    try { const d = await api(`/api/fils/${encodeURIComponent(moi.fil)}/messages?n=30`); if (S === moi) { d.messages.forEach(recevoir); dessiner(); } } catch { /* le direct le dira */ }
  }
  async function relire() {
    const d = (await api("/api/montre/bulle").catch(() => ({ bulle: D }))).bulle;
    if (!d) return ordre("fermer");
    D = d; suivre(); dessiner();
  }

  const flux = new EventSource("/api/evenements");
  let coupe = false;
  flux.onmessage = (ev) => {
    let d; try { d = JSON.parse(ev.data); } catch { return; }
    if (d.type === "bulle") { if (d.ouverte) relire(); return; }
    if (d.type === "etat") { const n = d.agents?.[qui.id] || ""; if (n !== activite) { activite = n; if (D.etat === "confie") dessiner(); } return; }
    if (!S || d.fil !== S.fil) return;
    if (d.type === "message") recevoir(d);
    else if (d.type === "texte" && d.auteur === "agent:" + S.agent && !S.fini) { S.reponse = (S.direct ? S.reponse : "") + d.texte; S.direct = true; }
    else return;
    dessiner();
  };
  flux.onerror = () => { coupe = true; };
  flux.onopen = () => { if (coupe) { coupe = false; relire().then(rattraper); } };

  async function fermer() { flux.close(); await api("/api/montre/bulle/fermer", {}).catch(() => {}); ordre("fermer"); }
  document.addEventListener("click", async (ev) => {
    const quoi = ev.target.closest("[data-b]")?.dataset.b;
    if (quoi === "fermer") fermer();
    else if (quoi === "repondre") ouvrirSaisie();
    else if (quoi === "avatar") { if (!repliee && saisie) { repliee = true; dessiner(); } else ouvrirSaisie(); }
    else if (quoi === "chercher") { try { D = await api("/api/montre/bulle/chercher", {}); suivre(); } catch (x) { panne = x.message; } dessiner(); }
    else if (quoi === "conversation") { const f = D.suivi.fil; await api("/api/montre/bulle/fermer", {}).catch(() => {}); flux.close(); ordre("fil", f); }
    else if (!quoi && ev.target.closest("#mb-fil") && !String(getSelection()) && !etat().attend) ouvrirSaisie();      // un clic dans la bulle, sans copier un bout de texte
  });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && !ev.isComposing) { ev.preventDefault(); fermer(); } });
  new ResizeObserver(mesurer).observe($(".mb-page")); addEventListener("resize", mesurer);
  suivre(); dessiner();
}
