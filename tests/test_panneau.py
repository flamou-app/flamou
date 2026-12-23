"""Refonte de l'interface : panneau de l'agent (depuis ta visite, sa journée, souvenirs)."""

from fastapi.testclient import TestClient

from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}


def test_panneau(g, faux):
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "Bonjour l'utilisateur."}
    g.souvenirs.ajouter("moi", "preference", "L'utilisateur préfère le PETG noir", "utilisateur")
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "Tél"}, headers=H)
        c.get("/api/fils/prive:majordome/messages")                         # L'utilisateur a lu la conversation
        g.moteur.traiter_message("majordome", "Salut", 1)                    # puis l'agent répond
        p = c.get("/api/panneau", params={"fil": "prive:majordome"}).json()
        a = p["agent"]
        assert p["type"] == "prive" and p["modele"] == "local" and a["id"] == "majordome"
        assert "1 message non lu ici" in a["depuis"]["lignes"]
        assert len(a["journee"]) == 24 and sum(h["q"] for h in a["journee"]) > 0 and sum(h["c"] for h in a["journee"]) == 0
        assert a["souvenirs"][0]["texte"] == "L'utilisateur préfère le PETG noir"
        c.get("/api/fils/prive:majordome/messages")                         # lu : plus rien de neuf
        assert c.get("/api/panneau", params={"fil": "prive:majordome"}).json()["agent"]["depuis"]["lignes"] == []


def test_etats_animes(g):
    import time
    from guilde.app import initialiser
    from guilde.fichiers import maintenant
    from guilde.web.serveur import etats_agents
    initialiser(g, "relecteur")
    assert etats_agents(g)["majordome"] == "repos"
    def en_cours(agent, type_):
        g.base.x("DELETE FROM file")
        g.base.x("INSERT INTO file(priorite, type, agent, fil, charge, etat, cree_le, maj_le) VALUES(3,?,?,?,'{}','en_cours',?,?)",
                 (type_, agent, f"prive:{agent}", maintenant(), maintenant()))
    en_cours("majordome", "tour")
    assert etats_agents(g)["majordome"] == "reflechit"
    g.outils.navigateur.activite[7] = {"agent": "majordome", "action": "clique", "quand": time.time()}
    assert etats_agents(g)["majordome"] == "navigue"                          # vient d'agir dans le navigateur
    g.outils.navigateur.activite[7]["quand"] = time.time() - 60
    assert etats_agents(g)["majordome"] == "reflechit"
    en_cours("majordome", "compactage")
    assert etats_agents(g)["majordome"] == "range" and etats_agents(g)["relecteur"] == "repos"


def test_echange_entre_agents_cliquable(g):
    from guilde.app import initialiser
    initialiser(g, "specialiste-3d")
    g.equipe.ecrire_a("majordome", "specialiste", "Quelle buse pour du PETG ?", "prive:majordome")
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "Tél"}, headers=H)
        m = c.get("/api/fils/prive:majordome/messages").json()["messages"][-1]
        assert m["auteur"] == "guilde" and m["dm"] == "dm:majordome~specialiste"
        assert m["texte"].startswith("Flamou a écrit à Spécialiste 3D : « Quelle buse")
        assert c.get("/api/fils/dm:majordome~specialiste/messages").json()["messages"][0]["texte"] == "Quelle buse pour du PETG ?"
        e = c.get("/api/panneau", params={"fil": "prive:majordome"}).json()["agent"]["echanges"]
        assert e[0]["fil"] == "dm:majordome~specialiste" and e[0]["avec"] == "specialiste"
