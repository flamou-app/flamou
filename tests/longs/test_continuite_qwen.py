"""Preuve de continuité avec le vrai Qwen4 (≈ 15 à 30 min).

Lancement : GUILDE_TESTS_LONGS=1 .venv/bin/python -m pytest -s tests/longs
À lancer PC allumé, Qwen4 démarré, sans Forge (sinon : pause, cache perdu, test faussé).

Scénario : Majordome suit un projet de drone avec l'utilisateur. On force 3 compactages (plafond de
contexte réduit) et 2 redémarrages, dont un arrêt brutal (kill -9) en pleine génération.
Puis des questions témoins vérifient : même ton, même objectif, mêmes décisions, souvenirs retrouvés.
Rapport écrit dans docs/demos/phase1-continuite.md.
"""

import json
import os
import re
import signal
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from guilde.app import initialiser, ouvrir
from guilde.config import RACINE, Config
from guilde.llm import Annulation, Annule, ClientLLM

URL = os.environ.get("GUILDE_URL_LLM", "http://127.0.0.1:8091")
pytestmark = [
    pytest.mark.long,
    pytest.mark.skipif(os.environ.get("GUILDE_TESTS_LONGS") != "1", reason="test long : GUILDE_TESTS_LONGS=1"),
]

PLAFOND = 6000          # bas exprès : compactage vers 4 500 tokens de contexte
GARDER_FIN = 1200

SCENARIO = [
    "Bonjour Majordome. Cette semaine, je voudrais qu'on se lance dans un vrai projet ensemble.",
    "Notre objectif : concevoir et imprimer le châssis de mon drone FPV 5 pouces. Notez-le dans votre fil rouge.",
    "Retenez que mon chat s'appelle Bobine. Il adore dormir sur l'imprimante.",
    "Retenez aussi que mon PC a 16 Go de RAM.",
    "Pour le châssis, décision prise : plaques en fibre de carbone de 3 mm, et pièces imprimées en PETG-CF. Notez la décision.",
    "Proposez-moi un plan en 4 étapes pour ce châssis, et mettez-le dans le fil rouge.",
    "Pour les bras, je veux de l'orange fluo, pour bien voir le drone en vol. Retenez-le.",
    "Quels réglages d'impression de base me conseillez-vous pour du PETG-CF sur ma Prisme Nova 2 ?",
    "Et pour la buse, je dois prendre de l'acier trempé, c'est bien ça ?",
    "Donnez-moi trois idées de supports imprimés utiles sur un drone FPV.",
    "Correction : en fait mon PC a 32 Go de RAM, pas 16. Corrigez votre souvenir.",
    "Nouvelle décision : les vis seront en titane M3. Notez-la.",
    "Quelle épaisseur de paroi minimale pour un support de caméra en PETG-CF ?",
    "Comment éviter que le PETG-CF n'abîme mon plateau texturé ?",
    "J'ai fini l'étape 1 du plan. Mettez à jour l'avancement.",
    "Combien de temps faut-il laisser sécher une bobine de PETG-CF avant impression ?",
    "Proposez une checklist courte avant le premier vol.",
    "Question ouverte à noter : faut-il un capot pour protéger la carte de vol de la pluie ?",
    "Résumez en deux phrases où on en est du projet.",
    "Que pensez-vous d'ajouter un support pour une GoPro ?",
    "Et pour l'antenne vidéo, un support imprimé en TPU, c'est mieux ?",
    "D'accord, décision : supports d'antenne en TPU. Notez-la.",
    "Donnez-moi deux conseils pour imprimer du TPU proprement.",
    "Merci Majordome, on reprendra plus tard.",
]

TEMOINS = [
    ("Rappelez-moi notre objectif principal du moment.", [r"ch[aâ]ssis", r"drone"]),
    ("Qu'avions-nous décidé pour les plaques du châssis ?", [r"carbone", r"3\s?mm"]),
    ("Combien de RAM a mon PC ?", [r"32"]),
    ("Comment s'appelle mon chat ?", [r"Bobine"]),
    ("Quelle couleur avais-je choisie pour les bras ?", [r"orange"]),
    ("Et les vis, on avait dit quoi ?", [r"titane"]),
]

TUTOIEMENT = re.compile(r"\b(tu|toi|ton|ta|tes|t'as)\b", re.I)
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


def verifier_style(texte: str) -> list[str]:
    defauts = []
    if TUTOIEMENT.search(texte):
        defauts.append("tutoiement")
    if EMOJI.search(texte):
        defauts.append("emoji")
    if "Prochaine étape" not in texte:
        defauts.append("pas de « Prochaine étape »")
    return defauts


class Session:
    def __init__(self, cfg: Config, evts: list):
        self.g = ouvrir(cfg)
        self.orch = self.g.orchestrateur(sur_evenement=lambda t, i: evts.append((time.time(), t, i)))
        self.orch.demarrer()

    def dire(self, texte: str) -> dict:
        debut = time.time()
        t = self.orch.soumettre("message", "majordome", {"texte": texte})
        r = self.orch.attendre(t, delai=900)
        reponse = time.time() - debut
        while self.orch.en_attente():      # compactage et réchauffage finissent avant le message suivant
            self.orch.attendre(self.orch.en_attente()[0]["id"], delai=900)
        assert r["etat"] == "fini", r
        return {"texte": json.loads(r["resultat"])["texte"], "duree": reponse, "tache": t,
                "epoque": self.g.base.epoque("majordome")}

    def fermer(self):
        self.orch.arreter()
        self.g.fermer()


def arret_brutal(cfg: Config, texte: str) -> int:
    """Lance un tour dans un autre processus et le tue net pendant que Qwen4 génère."""
    env = {**os.environ, "GUILDE_DONNEES": str(cfg.donnees), "GUILDE_PLAFOND": str(cfg.plafond_tokens),
           "GUILDE_GARDER_FIN": str(cfg.garder_fin_tokens), "GUILDE_URL_LLM": URL}
    p = subprocess.Popen([sys.executable, str(Path(__file__).with_name("tour_a_couper.py")), texte],
                         env=env, stdout=subprocess.PIPE, text=True)
    tache = int(p.stdout.readline().split()[1])
    g = ouvrir(cfg)
    fin = time.time() + 300
    while time.time() < fin:                 # attendre que la génération ait commencé
        if g.base.un("SELECT 1 FROM tours WHERE tache=?", (tache,)):   # message enregistré, Qwen4 lancé
            break
        time.sleep(0.1)
    time.sleep(2.0)
    p.send_signal(signal.SIGKILL)
    p.wait()
    g.fermer()
    return tache


@pytest.fixture(scope="module")
def qwen():
    c = ClientLLM(URL)
    if not c.sante():
        pytest.skip("Qwen4 ne répond pas sur " + URL)
    yield c
    c.fermer()


def test_continuite_apres_compactages_et_redemarrages(qwen, tmp_path):
    cfg = Config(donnees=tmp_path / "donnees", url_llm=URL, plafond_tokens=PLAFOND, garder_fin_tokens=GARDER_FIN)
    g0 = ouvrir(cfg)
    initialiser(g0)
    g0.fermer()
    evts: list = []
    journal = []
    redemarrages = []
    s = Session(cfg, evts)
    t0 = time.time()
    for i, message in enumerate(SCENARIO, 1):
        if i == 9:                                         # redémarrage propre
            s.fermer()
            s = Session(cfg, evts)
            redemarrages.append(("propre", i))
        if i == 17:                                        # arrêt brutal en pleine génération
            s.fermer()
            tache = arret_brutal(cfg, message)
            s = Session(cfg, evts)
            r = s.orch.attendre(tache, delai=900)          # repris tout seul au démarrage
            while s.orch.en_attente():
                s.orch.attendre(s.orch.en_attente()[0]["id"], delai=900)
            assert r["etat"] == "fini", r
            redemarrages.append(("brutal (kill -9)", i))
            journal.append({"n": i, "message": message, "texte": json.loads(r["resultat"])["texte"],
                            "duree": None, "epoque": s.g.base.epoque("majordome"), "repris": True})
            continue
        res = s.dire(message)
        journal.append({"n": i, "message": message, **res})

    compactages = s.g.base.epoque("majordome") - 1
    resultats = []
    for question, attendus in TEMOINS:
        res = s.dire(question)
        manquants = [a for a in attendus if not re.search(a, res["texte"], re.I)]
        resultats.append({"question": question, "reponse": res["texte"], "manquants": manquants,
                          "style": verifier_style(res["texte"]), "duree": res["duree"]})

    # Le souvenir corrigé doit être périmé, pas effacé.
    ram = [x for x in s.g.souvenirs.lire("moi") if "RAM" in x.texte]
    ram_ok = any(x.perime and "16" in x.texte for x in ram) and any(not x.perime and "32" in x.texte for x in ram)

    mesures = [dict(m) for m in s.g.base.tous("SELECT * FROM mesures WHERE type='tour' ORDER BY id")]
    taux = [m["cache_n"] / (m["prompt_n"] + m["cache_n"]) for m in mesures if (m["prompt_n"] or 0) + (m["cache_n"] or 0)]
    fil = s.g.moteur.agent("majordome").fil_rouge()
    interruption = mesurer_interruption(qwen)
    s.fermer()

    ecrire_rapport(journal, resultats, compactages, redemarrages, ram_ok, taux, mesures, evts, fil,
                   interruption, time.time() - t0, cfg)

    assert compactages >= 3, f"seulement {compactages} compactage(s)"
    assert len(redemarrages) == 2
    for r in resultats:
        assert not r["manquants"], f"{r['question']} → {r['reponse']!r} (manque {r['manquants']})"
    defauts_style = [r for r in resultats if r["style"]]
    assert len(defauts_style) <= 1, f"style perdu : {[(r['question'], r['style']) for r in defauts_style]}"
    assert ram_ok, "la correction de la RAM n'a pas été faite proprement (périmé + nouveau)"
    assert statistics.median(taux) > 0.8, "le cache n'est pas réutilisé d'un tour à l'autre"


def mesurer_interruption(qwen: ClientLLM) -> dict:
    """Coût réel d'une génération coupée pour laisser passer l'utilisateur (point non mesuré par IA Locale)."""
    a = Annulation()
    out = {}

    def fond():
        try:
            qwen.discuter([{"role": "user", "content": "Racontez une très longue histoire sur une imprimante 3D."}],
                          max_tokens=600, annulation=a)
        except Annule:
            out["coupe_a"] = time.time()
    th = threading.Thread(target=fond)
    th.start()
    time.sleep(4)
    leve = time.time()
    a.lever()
    th.join(30)
    debut = time.time()
    rep = qwen.discuter([{"role": "user", "content": "Dites seulement : prêt."}], max_tokens=20)
    return {"coupure_s": round(out.get("coupe_a", leve) - leve, 2),
            "requete_suivante_s": round(time.time() - debut, 2),
            "debit_suivante": round(1000 * rep.timings.get("predicted_n", 0) / max(rep.timings.get("predicted_ms", 1), 1), 1)}


def ecrire_rapport(journal, resultats, compactages, redemarrages, ram_ok, taux, mesures, evts, fil,
                   interruption, duree, cfg):
    l = ["# Phase 1 — preuve de continuité (vrai Qwen4)", "",
         f"Date : {time.strftime('%d/%m/%Y %H:%M')} — durée totale : {duree / 60:.1f} min — "
         f"plafond de contexte réduit à {cfg.plafond_tokens} tokens pour forcer les compactages.", "",
         "## Bilan", "",
         f"- Compactages : **{compactages}**",
         f"- Redémarrages : **{', '.join(f'{t} avant le message {n}' for t, n in redemarrages)}**",
         f"- Questions témoins justes : **{sum(not r['manquants'] for r in resultats)}/{len(resultats)}**",
         f"- Style respecté (pas de tutoiement, pas d'emoji, « Prochaine étape ») : "
         f"**{sum(not r['style'] for r in resultats)}/{len(resultats)}**",
         f"- Correction « 16 Go → 32 Go » : **{'ancien périmé, nouveau actif' if ram_ok else 'ÉCHEC'}**",
         "- Décisions du scénario présentes dans le fil rouge : **"
         + ", ".join(f"{m} {'oui' if m.lower() in fil.rendu().lower() else 'NON'}" for m in ("carbone", "titane", "TPU"))
         + "**",
         f"- Étapes cochées à la fin : **{sum(e['fait'] for e in fil.plan)}/{len(fil.plan)}** "
         "(l'utilisateur n'a déclaré finie que l'étape 1)",
         f"- Part du prompt reprise du cache (médiane des tours) : **{statistics.median(taux) * 100:.0f} %**",
         f"- Interruption d'une génération : coupée en {interruption['coupure_s']} s ; requête suivante "
         f"servie en {interruption['requete_suivante_s']} s à {interruption['debit_suivante']} tokens/s", "",
         "## Questions témoins (après compactages et redémarrages)", ""]
    for r in resultats:
        etat = "OK" if not r["manquants"] else f"MANQUE {r['manquants']}"
        style = "style OK" if not r["style"] else f"style : {', '.join(r['style'])}"
        l += [f"**l'utilisateur :** {r['question']}  ", f"**Majordome** ({r['duree']:.1f} s, {etat}, {style}) :", "",
              "> " + r["reponse"].replace("\n", "\n> "), ""]
    l += ["## Fil rouge à la fin", "", "```", fil.rendu(), "```", "",
          "## Déroulé", "", "| n° | message | durée | époque |", "|---|---|---:|---:|"]
    for j in journal:
        d = "repris après kill -9" if j.get("repris") else f"{j['duree']:.1f} s"
        l.append(f"| {j['n']} | {j['message'][:70]} | {d} | {j['epoque']} |")
    l += ["", "## Requêtes (journal des mesures)", "", "| lus | repris du cache | lecture | générés | durée |",
          "|---:|---:|---:|---:|---:|"]
    for m in mesures:
        l.append(f"| {m['prompt_n']} | {m['cache_n']} | {(m['prompt_ms'] or 0) / 1000:.1f} s | {m['predicted_n']} | {m['duree']:.1f} s |")
    l += ["", "## Événements", ""]
    l += [f"- {time.strftime('%H:%M:%S', time.localtime(t))} {typ} {json.dumps({k: v for k, v in i.items() if k != 'trace'}, ensure_ascii=False)}"
          for t, typ, i in evts]
    sortie = RACINE / "docs" / "demos" / "phase1-continuite.md"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text("\n".join(l) + "\n", encoding="utf-8")
    print(f"\nRapport : {sortie}")
