"""Tests de l'API Bibliothèque : médias, fichiers et liens échangés avec un agent, et favoris."""

import json

import pytest
from fastapi.testclient import TestClient

from guilde import bibliotheque
from guilde.app import initialiser
from guilde.base import Base
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app, non_lus

H = {"X-Guilde": "1"}


def piece(pid, nom, taille=10):
    return {"id": pid, "nom": nom, "type": "fichier", "taille": taille}


@pytest.fixture
def remplie(g):
    initialiser(g, "relecteur")
    a, b = g.equipe.agents()[:2]
    j = g.base.journaliser
    j(f"prive:{a}", "utilisateur", "Voici la photo", meta={"pieces": [piece("a00000000001", "chat.png", 1234)]})
    j(f"prive:{a}", "utilisateur", "et la vidéo", meta={"pieces": [piece("a00000000002", "film.mp4")]})
    j(f"prive:{a}", f"agent:{a}", "Le devis et les notes", meta={"pieces": [piece("a00000000003", "devis.pdf"),
                                                                           piece("a00000000004", "notes.txt")]})
    j(f"prive:{a}", f"agent:{a}", "Vu sur https://exemple.org/page. Et [la doc](https://doc.exemple.org/guide) "
                                  "(voir https://exemple.org/page) ou http://x.exemple.net/q?z=1!")
    j(f"prive:{b}", "utilisateur", "Pour l'autre : https://autre.exemple.org", meta={"pieces": [piece("b00000000001", "b.png")]})
    j(f"dm:{min(a, b)}~{max(a, b)}", f"agent:{b}", "Rien pour a : https://b-seul.exemple.org")
    j(f"dm:{min(a, b)}~{max(a, b)}", f"agent:{a}", "Écrit par a : https://a-ailleurs.exemple.org")
    return g, a, b


@pytest.fixture
def client(remplie):
    g = remplie[0]
    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as c:
        code = Acces(g.base).creer_code("test")
        assert c.post("/api/appairer", json={"code": code, "nom": "PC"}, headers=H).status_code == 200
        yield c


def test_liens_ponctuation_et_markdown():
    t = "Lis https://a.exemple.org/x. puis (https://b.exemple.org/y), [Doc](https://c.exemple.org/z) et https://a.exemple.org/x"
    assert bibliotheque.liens(t) == [("https://c.exemple.org/z", "Doc"), ("https://a.exemple.org/x", "a.exemple.org/x"),
                                     ("https://b.exemple.org/y", "b.exemple.org/y")]
    assert bibliotheque.liens("rien ici, ni http:// seul") == []


def test_extraction_categories_et_tri(remplie):
    g, a, b = remplie
    r = bibliotheque.lister(g, a)
    par_nom = {e["nom"]: e for e in r["elements"]}
    assert par_nom["chat.png"]["categorie"] == "media" and par_nom["chat.png"]["mime"] == "image/png"
    assert par_nom["chat.png"]["taille"] == 1234 and par_nom["chat.png"]["url"] == "/api/pieces/a00000000001"
    assert par_nom["film.mp4"]["categorie"] == "media" and par_nom["film.mp4"]["mime"].startswith("video/")
    assert par_nom["devis.pdf"]["categorie"] == "fichier" and par_nom["notes.txt"]["mime"] == "text/plain"
    urls = [e["url"] for e in r["elements"] if e["categorie"] == "lien"]
    assert sorted(urls) == ["http://x.exemple.net/q?z=1", "https://a-ailleurs.exemple.org", "https://doc.exemple.org/guide",
                            "https://exemple.org/page"]
    assert next(e for e in r["elements"] if e["url"] == "https://doc.exemple.org/guide")["nom"] == "la doc"
    assert urls.count("https://exemple.org/page") == 1            # une seule fois par message
    lien = next(e for e in r["elements"] if e["url"] == "https://exemple.org/page")
    assert lien["nom"] == "exemple.org/page" and lien["mime"] == "" and lien["taille"] == 0
    assert lien["id"].startswith(f"lien:{lien['message_id']}:") and len(lien["id"].rsplit(":", 1)[1]) == 10
    assert par_nom["chat.png"]["id"] == f"piece:{par_nom['chat.png']['message_id']}:a00000000001"
    cles = [(e["cree_le"], e["message_id"]) for e in r["elements"]]
    assert cles == sorted(cles, reverse=True) and r["elements"][0]["url"] == "https://a-ailleurs.exemple.org"
    assert r["total"] == len(r["elements"]) == 8
    assert bibliotheque.lister(g, a) == r                         # déterministe


def test_isolement_entre_agents(remplie):
    g, a, b = remplie
    urls_a = {e["url"] for e in bibliotheque.lister(g, a)["elements"]}
    assert not urls_a & {"https://autre.exemple.org", "https://b-seul.exemple.org", "/api/pieces/b00000000001"}
    urls_b = {e["url"] for e in bibliotheque.lister(g, b)["elements"]}
    assert urls_b == {"https://autre.exemple.org", "https://b-seul.exemple.org", "/api/pieces/b00000000001"}


def test_api_filtres_total_et_non_lus(client, remplie):
    g, a, _ = remplie
    avant = non_lus(g, f"prive:{a}")
    assert avant > 0
    r = client.get(f"/api/agents/{a}/bibliotheque").json()
    assert r["agent"] == a and r["total"] == 8
    assert non_lus(g, f"prive:{a}") == avant and g.base.lecture("utilisateur", f"prive:{a}") == 0
    assert {e["categorie"] for e in client.get(f"/api/agents/{a}/bibliotheque?categorie=media").json()["elements"]} == {"media"}
    assert client.get(f"/api/agents/{a}/bibliotheque?categorie=fichier").json()["total"] == 2
    assert client.get(f"/api/agents/{a}/bibliotheque?categorie=tout").json()["total"] == 8
    assert client.get(f"/api/agents/{a}/bibliotheque?categorie=autre").status_code == 400
    assert [e["nom"] for e in client.get(f"/api/agents/{a}/bibliotheque?q=PDF").json()["elements"]] == ["devis.pdf"]
    r = client.get(f"/api/agents/{a}/bibliotheque?limite=2").json()
    assert r["total"] == 8 and len(r["elements"]) == 2
    assert client.get(f"/api/agents/{a}/bibliotheque?limite=0").status_code == 400
    assert client.get(f"/api/agents/{a}/bibliotheque?limite=501").status_code == 400
    assert client.get("/api/agents/personne/bibliotheque").status_code == 404


def test_favoris_ajout_persistance_retrait(client, remplie, g):
    _, a, _ = remplie
    eid = client.get(f"/api/agents/{a}/bibliotheque?q=chat").json()["elements"][0]["id"]
    r = client.post(f"/api/agents/{a}/bibliotheque/favori", json={"element_id": eid, "favori": True}, headers=H)
    assert r.json() == {"ok": True, "element_id": eid, "favori": True}
    assert client.post(f"/api/agents/{a}/bibliotheque/favori", json={"element_id": eid, "favori": True}, headers=H).status_code == 200
    f = client.get(f"/api/agents/{a}/bibliotheque?favoris=1").json()
    assert f["total"] == 1 and f["elements"][0]["id"] == eid and f["elements"][0]["favori"] is True
    autre = Base(g.cfg.donnees / "guilde.sqlite")                # relu par une autre connexion : c'est bien en base
    assert autre.un("SELECT 1 FROM bibliotheque_favoris WHERE agent=? AND element_id=?", (a, eid))
    autre.fermer()
    r = client.post(f"/api/agents/{a}/bibliotheque/favori", json={"element_id": eid, "favori": False}, headers=H)
    assert r.json()["favori"] is False
    assert client.get(f"/api/agents/{a}/bibliotheque?favoris=true").json()["total"] == 0


def test_favoris_erreurs(client, remplie):
    _, a, _ = remplie
    u = f"/api/agents/{a}/bibliotheque/favori"
    assert client.post("/api/agents/personne/bibliotheque/favori", json={"element_id": "x", "favori": True}, headers=H).status_code == 404
    for corps in ([], {"favori": True}, {"element_id": "", "favori": True}, {"element_id": "x", "favori": "oui"}, {"element_id": 3, "favori": False}):
        assert client.post(u, json=corps, headers=H).status_code == 400, corps
    assert client.post(u, json={"element_id": "x", "favori": True}).status_code in (400, 403)   # sans X-Guilde : refusé


def test_favoris_survivent_a_la_reouverture(g, tmp_path):
    initialiser(g, "relecteur")
    a = g.equipe.agents()[0]
    chemin = tmp_path / "essai.db"
    base = Base(chemin)
    base.x("INSERT INTO bibliotheque_favoris(agent, element_id, cree_le) VALUES(?,?,?)", (a, "lien:1:abc", "t"))
    base.fermer()
    base = Base(chemin)
    assert base.un("SELECT element_id FROM bibliotheque_favoris WHERE agent=?", (a,))["element_id"] == "lien:1:abc"
    base.fermer()
