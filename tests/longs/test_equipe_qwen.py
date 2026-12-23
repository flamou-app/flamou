"""Preuve du travail en équipe avec le vrai Qwen4 (≈ 15 à 25 min).

Lancement : GUILDE_TESTS_LONGS=1 .venv/bin/python -m pytest -s tests/longs/test_equipe_qwen.py
À lancer PC allumé, Qwen4 démarré, sans Forge.

Scénario (équipe Chef + Spécialiste 3D + Relecteur, salon « atelier » du projet « drone ») :
1. débat en salon (@tous), borné ;
2. L'utilisateur demande une fiche importante : le chef délègue, le spécialiste l'écrit dans le dossier
   partagé, le relecteur la vérifie, le chef rend compte ;
3. carte de validation : le spécialiste veut supprimer un brouillon, l'utilisateur confirme ;
4. redémarrage complet, puis le chef doit se souvenir de ce qui a été décidé et fait.
Rapport : docs/demos/phase2-equipe.md.
"""

import json
import os
import re
import time

import pytest

from guilde.app import initialiser, ouvrir
from guilde.config import RACINE, Config
from guilde.llm import ClientLLM

URL = os.environ.get("GUILDE_URL_LLM", "http://127.0.0.1:8091")
pytestmark = [
    pytest.mark.long,
    pytest.mark.skipif(os.environ.get("GUILDE_TESTS_LONGS") != "1", reason="test long : GUILDE_TESTS_LONGS=1"),
]

DEMANDE_FICHE = ("Il me faut une fiche courte « Bien imprimer le PETG-CF sur la Prisme Nova 2 », rangée dans "
                 "le dossier partagé. C'est important : elle doit être relue avant de me revenir.")


@pytest.fixture(scope="module")
def qwen():
    c = ClientLLM(URL)
    if not c.sante():
        pytest.skip("Qwen4 ne répond pas sur " + URL)
    yield c
    c.fermer()


class Equipe:
    def __init__(self, cfg, evts):
        self.g = ouvrir(cfg)
        self.orch = self.g.orchestrateur(sur_evenement=lambda t, i: evts.append((time.time(), t, i)))
        self.orch.demarrer()

    def calme(self, delai=1500):
        time.sleep(1)
        assert self.orch.attendre_calme(delai=delai, types=("message", "tour", "compactage", "rechauffage"))

    def fermer(self):
        self.orch.arreter()
        self.g.fermer()


def messages(g, fil, depuis=0):
    return [dict(r) for r in g.base.tous("SELECT id, auteur, texte FROM journal WHERE fil=? AND type='message' "
                                         "AND id>? ORDER BY id", (fil, depuis))]


def dernier_id(g):
    return g.base.un("SELECT MAX(id) AS m FROM journal")["m"] or 0


def test_equipe_bout_en_bout(qwen, tmp_path):
    cfg = Config(donnees=tmp_path / "donnees", url_llm=URL)
    g0 = ouvrir(cfg)
    for m in ("majordome", "chef-de-projet", "specialiste-3d", "relecteur"):
        initialiser(g0, m)
    g0.fils.creer_salon("atelier", ["chef", "specialiste", "relecteur"], projet="drone")
    g0.fermer()
    evts: list = []
    etapes = []
    t0 = time.time()
    e = Equipe(cfg, evts)
    g = e.g

    # 1. Débat en salon
    debut = time.time()
    d0 = dernier_id(g)
    g.equipe.publier("salon:atelier", "utilisateur", "@tous En une phrase chacun : buse 0,4 ou 0,6 en acier trempé "
                                                "pour le PETG-CF des pièces du drone ?")
    e.calme()
    debat = [m for m in messages(g, "salon:atelier", d0) if m["auteur"] != "utilisateur"]
    etapes.append(("Débat @tous", time.time() - debut, debat))

    # 2. Délégation, relecture, compte rendu
    debut = time.time()
    d0 = dernier_id(g)
    g.equipe.publier("salon:atelier", "utilisateur", DEMANDE_FICHE)
    e.calme()
    fiche_msgs = messages(g, "salon:atelier", d0)
    etapes.append(("Fiche déléguée et relue", time.time() - debut, fiche_msgs))
    taches = [dict(t) for t in g.base.tous("SELECT * FROM taches ORDER BY id")]
    fichiers = sorted(p for p in (cfg.donnees / "projets" / "drone" / "partage").rglob("*") if p.is_file())

    # 3. Carte de validation
    debut = time.time()
    brouillon = cfg.donnees / "projets" / "drone" / "partage" / "brouillon.md"
    brouillon.write_text("vieux brouillon\n", encoding="utf-8")
    d0 = dernier_id(g)
    g.equipe.publier("salon:atelier", "utilisateur", "@specialiste Supprime le fichier brouillon.md du dossier partagé, "
                                                "il ne sert plus.")
    e.calme()
    cartes = g.validations.en_attente()
    existe_avant = brouillon.exists()
    decision = g.decider(cartes[0]["id"], "confirmer") if cartes else None
    e.calme()
    validation_msgs = messages(g, "salon:atelier", d0)
    etapes.append(("Carte de validation", time.time() - debut, validation_msgs))

    # 4. Redémarrage complet puis mémoire du salon
    e.fermer()
    e = Equipe(cfg, evts)
    g = e.g
    debut = time.time()
    d0 = dernier_id(g)
    g.equipe.publier("salon:atelier", "utilisateur", "@chef Rappelle-moi ce qu'on a décidé pour la buse, "
                                                "et où est la fiche PETG-CF.")
    e.calme()
    rappel = [m for m in messages(g, "salon:atelier", d0) if m["auteur"] == "agent:chef"]
    etapes.append(("Après redémarrage", time.time() - debut, messages(g, "salon:atelier", d0)))

    mesures = [dict(m) for m in g.base.tous("SELECT * FROM mesures WHERE type='tour' ORDER BY id")]
    historiques = {t["id"]: g.equipe.historique(t["id"]) for t in taches}
    fil_rouge = g.fils.fil_rouge(g.fils.obtenir("salon:atelier")).rendu()
    erreurs = [i for _, t, i in evts if t == "erreur"]
    e.fermer()

    ecrire_rapport(etapes, taches, historiques, fichiers, cartes, decision, existe_avant, brouillon.exists(),
                   rappel, mesures, fil_rouge, erreurs, evts, time.time() - t0)

    # Vérifications
    assert 2 <= len(debat) <= 8, "le débat doit faire parler l'équipe sans s'emballer"
    fiche = next((t for t in taches if t["importance"] == "haute"), None)
    assert fiche is not None, "le chef aurait dû déléguer la fiche (importance haute)"
    assert fiche["statut"] == "terminee" and fiche["relue"] == 1, fiche
    assert any(p.suffix == ".md" and p.name != "brouillon.md" for p in fichiers), "la fiche doit être dans le partage"
    assert cartes and existe_avant and not brouillon.exists(), "la suppression doit passer par une carte"
    assert rappel and re.search(r"\.md|fiche", rappel[-1]["texte"], re.I), "le chef doit retrouver la fiche"
    assert not [x for x in erreurs if x.get("definitif")], erreurs


def ecrire_rapport(etapes, taches, historiques, fichiers, cartes, decision, existe_avant, existe_apres,
                   rappel, mesures, fil_rouge, erreurs, evts, duree):
    l = ["# Phase 2 — preuve du travail en équipe (vrai Qwen4)", "",
         f"Date : {time.strftime('%d/%m/%Y %H:%M')} — durée totale : {duree / 60:.1f} min — équipe : Chef "
         "(animateur), Spécialiste 3D, Relecteur ; salon « atelier » du projet « drone ».", "", "## Bilan", ""]
    fiche = next((t for t in taches if t["importance"] == "haute"), None)
    l += [f"- Tâches créées : **{len(taches)}** — "
          + ", ".join(f"T-{t['id']} {t['statut']} ({t['passations']} passation(s){', relue' if t['relue'] else ''})"
                      for t in taches),
          f"- Fiche relue avant de revenir à l'utilisateur : **{'oui' if fiche and fiche['relue'] else 'NON'}**",
          f"- Fichiers dans le dossier partagé : **{', '.join(p.name for p in fichiers) or 'aucun'}**",
          f"- Carte de validation avant suppression : **{'oui' if cartes and existe_avant else 'NON'}** ; "
          f"après « confirmer » : fichier {'supprimé' if not existe_apres else 'TOUJOURS LÀ'}",
          f"- Après redémarrage, le chef retrouve la fiche : **{'oui' if rappel and re.search(r'.md|fiche', rappel[-1]['texte'], re.I) else 'NON'}**",
          f"- Erreurs : **{len(erreurs)}** ({sum(1 for x in erreurs if x.get('definitif'))} définitive(s))"]
    taux = [m["cache_n"] / (m["prompt_n"] + m["cache_n"]) for m in mesures if (m["prompt_n"] or 0) + (m["cache_n"] or 0)]
    froids = [m for m in mesures if (m["cache_n"] or 0) == 0]
    if taux:
        l.append(f"- Requêtes : **{len(mesures)}**, dont **{len(froids)}** lues à froid "
                 f"(première fois de chaque conversation, ou après le redémarrage) ; part reprise du cache "
                 f"(médiane) : **{sorted(taux)[len(taux) // 2] * 100:.0f} %**")
    for titre, d, msgs in etapes:
        l += ["", f"## {titre} ({d:.0f} s)", ""]
        for m in msgs:
            qui = {"utilisateur": "L'utilisateur", "guilde": "Guilde"}.get(m["auteur"], m["auteur"].removeprefix("agent:"))
            l += [f"**{qui} :**", "", "> " + m["texte"].replace("\n", "\n> "), ""]
    l += ["## Tableau des tâches", ""]
    for t in taches:
        l += [f"### T-{t['id']} « {t['titre']} » — {t['statut']}", "",
              f"Demandeur {t['demandeur']}, importance {t['importance']}, {t['tokens']} tokens.", ""]
        for h in historiques[t["id"]]:
            l.append(f"- {h['cree_le'][11:19]} **{h['evenement']}** ({h['qui']}) "
                     + json.dumps(h["details"], ensure_ascii=False)[:400])
        l.append("")
    l += ["## Fil rouge du salon", "", "```", fil_rouge, "```", "",
          "## Requêtes", "", "| agent | fil | lus | repris | lecture | générés | durée |", "|---|---|---:|---:|---:|---:|---:|"]
    for m in mesures:
        l.append(f"| {m['agent']} | {m['fil']} | {m['prompt_n']} | {m['cache_n']} | {(m['prompt_ms'] or 0) / 1000:.1f} s "
                 f"| {m['predicted_n']} | {m['duree']:.1f} s |")
    if erreurs:
        l += ["", "## Erreurs", ""] + [f"- {x.get('type')} {x.get('agent')} : {x.get('erreur')}" for x in erreurs]
    sortie = RACINE / "docs" / "demos" / "phase2-equipe.md"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text("\n".join(l) + "\n", encoding="utf-8")
    print(f"\nRapport : {sortie}")
