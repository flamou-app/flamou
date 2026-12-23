"""Claude dans les conversations, par l'abonnement de l'utilisateur (Claude Code), jamais par une clé API."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from guilde.claude import Claude, ErreurClaude, transcrire
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}


class FauxClaudeCode:
    """Se fait passer pour « claude -p » : note la commande et rend les réponses prévues, une par lancement."""

    def __init__(self, *reponses):
        self.reponses, self.lances = list(reponses), []

    def __call__(self, cmd, cwd, env, **_):
        self.lances.append({"cmd": cmd, "env": env, "cwd": cwd})
        sortie = self.reponses.pop(0)
        lance = self.lances[-1]

        class Processus:
            def communicate(self, entree):
                lance["entree"] = entree
                return json.dumps(sortie), ""

            def kill(self):
                pass
        return Processus()


def structure(texte="", *appels):
    return {"type": "result", "is_error": False, "result": "", "usage": {"input_tokens": 900, "output_tokens": 40},
            "structured_output": {"texte": texte, "appels": [{"outil": o, "arguments": a} for o, a in appels]}}


def brancher(g, faux_cc, connecte=True, methode="claude.ai"):
    c = g.moteur.claude
    c._lancer = faux_cc
    c._connexion = ({"connecte": connecte, "methode": methode,
                     "abonnement": connecte and methode == "claude.ai"}, time.monotonic())
    c.regler(actif=True, propose=True)
    return c


def test_transcription():
    s, conv = transcrire([{"role": "system", "content": "Tu es Majordome."}, {"role": "user", "content": "Salut"},
                          {"role": "assistant", "content": "", "tool_calls": [
                              {"id": "a1", "function": {"name": "chercher_souvenirs", "arguments": '{"q":"PETG"}'}}]},
                          {"role": "tool", "tool_call_id": "a1", "content": '{"souvenirs":[]}'}])
    assert s == "Tu es Majordome."
    assert '<appel id="a1" outil="chercher_souvenirs">{"q":"PETG"}</appel>' in conv and '<resultat id="a1">' in conv


def test_conversation_avec_claude_et_ses_garde_fous(g, faux, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ne-doit-jamais-servir")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "x")
    faux.repondre = lambda msgs, o: pytest.fail("le modèle local ne doit pas répondre ici")
    cc = FauxClaudeCode(structure("Je note.", ("noter_souvenir", {"texte": "L'utilisateur imprime surtout en PETG.",
                                                                  "type": "preference"})),
                        structure("C'est noté : tu imprimes surtout en PETG."))
    c = brancher(g, cc)
    with pytest.raises(ValueError, match="local, claude, auto ou api"):
        c.choisir("prive:majordome", "gpt")
    c.choisir("prive:majordome", "claude")
    r = g.moteur.traiter_message("majordome", "Retiens que j'imprime surtout en PETG.", 1)
    assert "C'est noté" in r.texte and len(cc.lances) == 2
    cmd, env = cc.lances[0]["cmd"], cc.lances[0]["env"]
    assert cmd[cmd.index("--tools") + 1] == "" and "--bare" not in cmd                  # aucun outil de Claude Code
    assert not any(k.startswith(("ANTHROPIC_", "CLAUDE_CODE_")) for k in env)          # jamais une clé API
    assert "donnees/claude-travail" in cc.lances[0]["cwd"].replace("\\", "/")
    assert "Retiens que j'imprime surtout en PETG." in cc.lances[0]["entree"]
    assert "<resultat" in cc.lances[1]["entree"]                                         # Guilde a exécuté l'outil
    assert any("PETG" in x.texte for x in g.souvenirs.lire("moi") + g.souvenirs.lire("agent:majordome"))
    assert c.du_jour() == 2


def test_claude_indisponible_le_local_prend_le_relais(g, faux):
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "Le modèle local répond."}
    c = brancher(g, FauxClaudeCode(), connecte=False)
    c.choisir("prive:majordome", "claude")
    assert g.moteur.traiter_message("majordome", "Bonjour", 1).texte == "Le modèle local répond."
    avis = [r["texte"] for r in g.base.tous("SELECT texte FROM journal WHERE fil='prive:majordome' AND auteur='guilde'")]
    assert avis and "/login" in avis[-1] and "répond à sa place" in avis[-1]
    c._connexion = ({"connecte": True, "methode": "api_key", "abonnement": False}, time.monotonic())
    with pytest.raises(ErreurClaude, match="abonnement"):
        c.discuter([{"role": "user", "content": "x"}])                                   # jamais par une clé API
    c._connexion = ({"connecte": True, "methode": "claude.ai", "abonnement": True}, time.monotonic())
    c.regler(max_par_jour=0)
    with pytest.raises(ErreurClaude, match="plafond"):
        c.discuter([{"role": "user", "content": "x"}])


def test_api_et_reglages(g):
    with TestClient(creer_app(g, None, {"testserver"})) as cl:
        cl.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "Tél"}, headers=H)
        g.moteur.claude._connexion = ({"connecte": True, "methode": "claude.ai", "abonnement": True}, time.monotonic())
        # Installation neuve : l'abonnement n'est proposé nulle part, et ne s'active pas.
        assert cl.get("/api/ia").json()["abonnement"] is None and not g.claude.fichier.exists()
        assert cl.post("/api/claude", json={"actif": True}, headers=H).status_code == 404
        g.claude.regler(propose=True)                                                       # quelqu'un qui l'avait déjà
        assert cl.get("/api/ia").json()["abonnement"]["propose"] is True
        r = cl.post("/api/fils/prive:majordome/modele", json={"modele": "claude"}, headers=H)
        assert r.status_code == 400 and "désactivé" in r.json()["erreur"]                 # désactivé par défaut
        assert cl.post("/api/claude", json={"actif": True}, headers=H).json()["actif"] is True
        assert cl.post("/api/fils/prive:majordome/modele", json={"modele": "claude"}, headers=H).json()["modele"] == "claude"
        assert cl.get("/api/fils/prive:majordome/messages").json()["fil"]["modele"] == "claude"
        cl.post("/api/fils/prive:majordome/modele", json={"modele": "local"}, headers=H)
        assert cl.get("/api/fils/prive:majordome/messages").json()["fil"]["modele"] == "local"


def test_auto_claude_prend_le_relais_quand_le_local_est_arrete(g, faux):
    from test_orchestrateur import attendre_que
    from guilde.app import initialiser
    initialiser(g, "specialiste-3d")
    cc = FauxClaudeCode(structure("Réponse de Claude pendant que Le modèle local est arrêté."))
    c = brancher(g, cc)
    c.choisir("prive:majordome", "auto")
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "Le modèle local répond."}
    assert g.moteur.traiter_message("majordome", "Bonjour", 1).texte == "Le modèle local répond."   # Le modèle local en marche : lui
    assert cc.lances == []
    faux.en_ligne = False
    evts = []
    orch = g.orchestrateur(sur_evenement=lambda t, i: evts.append(t))
    orch.attente_pause = (0.05,)
    orch.demarrer()
    try:
        bloque = orch.soumettre("message", "specialiste", {"texte": "Et toi ?"})        # Le modèle local seulement : attend
        t = orch.soumettre("message", "majordome", {"texte": "Tu es là ?"})
        assert orch.attendre(t, delai=5)["etat"] == "fini"
        assert len(cc.lances) == 1
        textes = [r["texte"] for r in g.base.tous("SELECT texte FROM journal WHERE fil='prive:majordome' ORDER BY id")]
        assert "Le modèle local ne répond pas (arrêté) : Claude prend le relais." in textes
        assert textes[-1] == "Réponse de Claude pendant que Le modèle local est arrêté."
        assert attendre_que(lambda: orch.etat == "pause")
        assert orch.attendre(bloque, delai=0.3)["etat"] == "attente"                   # rien n'est perdu
    finally:
        orch.arreter()


def test_par_defaut_auto_pour_les_conversations_sans_choix(g):
    c = brancher(g, FauxClaudeCode())
    assert c.modele("prive:majordome") == "local"
    c.regler(par_defaut="auto")
    assert c.modele("prive:majordome") == "auto"
    c.choisir("prive:majordome", "local")                                               # un choix explicite gagne
    assert c.modele("prive:majordome") == "local"
    c.regler(actif=False)
    assert c.modele("salon:x") == "local" and not c.sans_local("salon:x")
