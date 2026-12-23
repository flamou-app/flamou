"""Réponse brève (bref: true) : la consigne va au modèle pour ce tour seulement, jamais dans la conversation."""

import json

from conftest import appel
from fastapi.testclient import TestClient

from guilde.agent import CONSIGNE_BREVE
from guilde.app import initialiser, ouvrir
from guilde.config import Config
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}


def client_de(g):
    initialiser(g, "forgeron")
    c = TestClient(creer_app(g, None, {"testserver"}))
    c.__enter__()
    code = Acces(g.base).creer_code("test")
    assert c.post("/api/appairer", json={"code": code, "nom": "PC"}, headers=H).status_code == 200
    return c


def tours_en_attente(g):
    while (r := g.base.un("SELECT * FROM file WHERE etat='attente' AND type IN ('tour','message') ORDER BY priorite, id LIMIT 1")):
        g.base.x("UPDATE file SET etat='fini' WHERE id=?", (r["id"],))
        g.moteur.tour(r["agent"], r["fil"])


def conversation(g):
    return [json.loads(m) for m in g.base.messages("majordome", "prive:majordome")]


def contient_consigne(requetes):
    return any(CONSIGNE_BREVE in json.dumps(q, ensure_ascii=False) for q in requetes)


def test_bref_envoie_la_consigne_au_modele_sans_la_garder(g, faux):
    c = client_de(g)
    try:
        assert c.post("/api/fils/prive:majordome/messages", json={"texte": "Ça va ?", "bref": True}, headers=H).status_code == 200
        tours_en_attente(g)
        assert faux.requetes[-1][-1] == {"role": "user", "content": CONSIGNE_BREVE}
        assert "Ça va ?" in faux.requetes[-1][-2]["content"]
        # Ni dans la conversation de l'agent, ni dans le fil.
        assert all(CONSIGNE_BREVE not in json.dumps(m, ensure_ascii=False) for m in conversation(g))
        fil = c.get("/api/fils/prive:majordome/messages").json()["messages"]
        assert fil[0]["texte"] == "Ça va ?" and all("bref" not in m for m in fil)
        assert g.base.un("SELECT 1 FROM etat WHERE cle LIKE 'bref:%'") is None

        # Le tour suivant, sans bref : rien de la consigne, et la requête commence comme la précédente sans elle.
        avant = faux.requetes[-1][:-1]
        n = len(faux.requetes)
        assert c.post("/api/fils/prive:majordome/messages", json={"texte": "Et demain ?"}, headers=H).status_code == 200
        tours_en_attente(g)
        suivantes = faux.requetes[n:]
        assert suivantes and not contient_consigne(suivantes)
        assert suivantes[0][: len(avant)] == avant
    finally:
        c.__exit__(None, None, None)


def requetes_pour(dossier, corps):
    """Une Guilde neuve : les messages envoyés au modèle pour ce corps de requête."""
    from conftest import FauxLLM
    faux = FauxLLM()
    g = ouvrir(Config(donnees=dossier / "donnees", url_llm="http://127.0.0.1:9"), llm=faux)
    initialiser(g)
    c = client_de(g)
    try:
        assert c.post("/api/fils/prive:majordome/messages", json=corps, headers=H).status_code == 200
        tours_en_attente(g)
        return faux.requetes
    finally:
        c.__exit__(None, None, None)
        g.fermer()


def test_sans_bref_ou_bref_pas_booleen_rien_ne_change(tmp_path, monkeypatch):
    monkeypatch.setattr("guilde.agent.date_lisible", lambda *a: "lundi 1 janvier 2026, 10:00")     # la minute ne doit pas changer entre deux essais
    reference = requetes_pour(tmp_path / "ref", {"texte": "Bonjour"})
    assert reference and not contient_consigne(reference)
    for i, corps in enumerate([{"texte": "Bonjour", "bref": False}, {"texte": "Bonjour", "bref": "true"},
                               {"texte": "Bonjour", "bref": 1}, {"texte": "Bonjour", "bref": None},
                               {"texte": "Bonjour", "bref": [True]}, {"texte": "Bonjour", "inconnu": 3}]):
        assert requetes_pour(tmp_path / f"cas{i}", corps) == reference, corps


def test_bref_garde_les_outils(g, faux):
    vus = []

    def repondre(msgs, outils):
        vus.append([o["function"]["name"] for o in outils or []])
        if msgs[-1].get("content") == CONSIGNE_BREVE and msgs[-2]["role"] != "tool" and len(vus) == 1:
            return {"role": "assistant", "content": "", "tool_calls": [appel("noter_souvenir", texte="aime le PETG",
                                                                              type="preference", portee="moi")]}
        return {"role": "assistant", "content": "C'est noté."}
    faux.repondre = repondre
    c = client_de(g)
    try:
        c.post("/api/fils/prive:majordome/messages", json={"texte": "Retiens que j'aime le PETG", "bref": True}, headers=H)
        tours_en_attente(g)
        assert len(vus) == 2 and vus[0] and vus[0] == vus[1]          # outils toujours là, avant et après l'appel
        assert faux.requetes[-1][-1]["content"] == CONSIGNE_BREVE      # la consigne suit le résultat de l'outil
        assert [s.texte for s in g.souvenirs.lire("moi")] == ["aime le PETG"]
        assert c.get("/api/fils/prive:majordome/messages").json()["messages"][-1]["texte"] == "C'est noté."
    finally:
        c.__exit__(None, None, None)


def test_bref_publie_une_bulle_sans_prochaine_etape_ni_paragraphes(g, faux):
    longue = "Oui, tout va bien.\n\nRien d'urgent aujourd'hui.\n\nProchaine étape : rien, je suis disponible."
    faux.repondre = lambda msgs, outils: {"role": "assistant", "content": longue}
    c = client_de(g)
    try:
        c.post("/api/fils/prive:majordome/messages", json={"texte": "Ça va ?", "bref": True}, headers=H)
        tours_en_attente(g)
        assert c.get("/api/fils/prive:majordome/messages").json()["messages"][-1]["texte"] == \
            "Oui, tout va bien. Rien d'urgent aujourd'hui."
        # Ce que l'agent a écrit reste tel quel dans sa conversation.
        assert any(m.get("content") == longue for m in conversation(g))
        c.post("/api/fils/prive:majordome/messages", json={"texte": "Ça va ?"}, headers=H)
        tours_en_attente(g)
        assert c.get("/api/fils/prive:majordome/messages").json()["messages"][-1]["texte"] == longue
    finally:
        c.__exit__(None, None, None)
