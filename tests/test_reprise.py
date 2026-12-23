"""Coupures : le PC peut s'éteindre à tout moment, rien ne doit être perdu ni fait deux fois."""

import json

import pytest

from conftest import appel, rouvrir
from guilde import agent as module_agent
from guilde.outils import EFFET_EXTERNE


class Coupure(BaseException):
    """Simule l'arrêt brutal du processus (ce n'est pas une Exception : rien ne la rattrape)."""


def test_coupure_avant_les_resultats_d_outils(cfg, faux, g, monkeypatch):
    def couper(*a, **k):
        raise Coupure()
    monkeypatch.setattr(g.moteur, "_executer", couper)
    with pytest.raises(Coupure):
        g.moteur.traiter_message("majordome", "Retiens que j'aime le PETG", 1)
    g.fermer()
    g2 = rouvrir(cfg, faux)                      # redémarrage
    r = g2.moteur.traiter_message("majordome", "Retiens que j'aime le PETG", 1)
    assert r.texte.startswith("C'est noté")
    assert len(g2.souvenirs.lire("moi")) == 1
    utilisateur = [m for m in g2.base.messages("majordome", "prive:majordome") if '"role": "user"' in m]
    assert len(utilisateur) == 2                      # début d'époque + un seul message de l'utilisateur
    g2.fermer()


def test_coupure_entre_l_outil_et_son_resultat(cfg, faux, g, monkeypatch):
    vrai = g.outils.executer

    def executer_puis_couper(nom, arguments, ctx):
        vrai(nom, arguments, ctx)                # l'effet a eu lieu…
        raise Coupure()                          # …mais le résultat n'est pas enregistré
    monkeypatch.setattr(g.outils, "executer", executer_puis_couper)
    with pytest.raises(Coupure):
        g.moteur.traiter_message("majordome", "Retiens que j'aime le PETG", 1)
    g.fermer()
    g2 = rouvrir(cfg, faux)
    g2.moteur.traiter_message("majordome", "Retiens que j'aime le PETG", 1)
    assert len(g2.souvenirs.lire("moi")) == 1    # rejoué sans doublon grâce à l'identifiant d'appel
    g2.fermer()


def test_coupure_pendant_la_generation(cfg, faux, g):
    def couper(*a, **k):
        raise Coupure()
    vrai = faux.repondre
    faux.repondre = couper
    with pytest.raises(Coupure):
        g.moteur.traiter_message("majordome", "Bonjour", 1)
    g.fermer()
    faux.repondre = vrai
    g2 = rouvrir(cfg, faux)
    r = g2.moteur.traiter_message("majordome", "Bonjour", 1)
    assert r.texte.startswith("Bien reçu")
    g2.fermer()


def test_action_externe_interrompue_jamais_rejouee(cfg, faux, g, monkeypatch):
    envois = []
    defn = {"type": "function", "function": {"name": "envoyer_test", "description": "test",
                                             "parameters": {"type": "object", "properties": {}}}}

    def envoyer(args, ctx):
        envois.append(1)
        raise Coupure()                          # coupure pendant l'action réelle
    g.outils.extra["envoyer_test"] = (defn, envoyer)
    monkeypatch.setattr(module_agent, "EFFET_EXTERNE", EFFET_EXTERNE | {"envoyer_test"})
    reponses = iter([{"role": "assistant", "content": "", "tool_calls": [appel("envoyer_test")]},
                     {"role": "assistant", "content": "L'envoi a été interrompu, l'utilisateur."}])
    faux.repondre = lambda msgs, outils: next(reponses)
    with pytest.raises(Coupure):
        g.moteur.traiter_message("majordome", "Envoie", 1)
    g.fermer()
    g2 = rouvrir(cfg, faux)
    g2.outils.extra["envoyer_test"] = (defn, envoyer)
    r = g2.moteur.traiter_message("majordome", "Envoie", 1)
    assert envois == [1]                         # jamais rejouée
    resultat = json.loads(json.loads(g2.base.messages("majordome", "prive:majordome")[-2])["content"])
    assert "interrompue" in resultat["erreur"]
    assert "interrompu" in r.texte
    assert g2.base.un("SELECT texte FROM evenements WHERE texte LIKE '%interrompue%'")
    g2.fermer()


def test_file_d_attente_reprise_au_redemarrage(cfg, faux, g):
    g.base.x("INSERT INTO file(priorite, type, agent, charge, etat, cree_le, maj_le) "
             "VALUES(1, 'message', 'majordome', ?, 'en_cours', 'x', 'x')", (json.dumps({"texte": "Bonjour"}),))
    evts = []
    orch = g.orchestrateur(sur_evenement=lambda t, i: evts.append(t))
    orch.demarrer()
    try:
        r = orch.attendre(1, delai=5)
    finally:
        orch.arreter()
    assert r["etat"] == "fini" and "reprise_file" in evts
