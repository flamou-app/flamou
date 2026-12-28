"""Les annonces livrées avec une mise à jour : bien écrites, annoncées une fois, lues partout."""
import pytest
import yaml
from fastapi.testclient import TestClient

from guilde import bienvenue, nouveautes
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}


@pytest.fixture
def client(g):
    with TestClient(creer_app(g, None, {"testserver", "127.0.0.1"})) as c:
        assert c.post("/api/appairer", json={"code": Acces(g.base).creer_code("test")}, headers=H).status_code == 200
        yield c


def test_les_annonces_livrees_sont_bien_ecrites():
    brut = yaml.safe_load(nouveautes.FICHIER.read_text(encoding="utf-8"))
    for a in brut:
        nouveautes.verifier(a)
    assert len({a["id"] for a in brut}) == len(brut) == len(nouveautes.lire())


def test_carte_une_fois_pastille_jusqu_a_la_lecture(g, client):
    d = client.get("/api/nouveautes").json()
    n = len(d["annonces"])
    assert n and d["non_lues"] == n == len(d["carte"])
    d = client.post("/api/nouveautes/vues", json={"quoi": "annoncees"}, headers=H).json()
    assert d["carte"] == [] and d["non_lues"] == n
    d = client.post("/api/nouveautes/vues", json={"quoi": "lues"}, headers=H).json()
    assert d["non_lues"] == 0
    assert client.post("/api/nouveautes/vues", json={"quoi": "autre"}, headers=H).status_code == 400
    g.reglages.regler_langue("en")
    assert client.get("/api/nouveautes").json()["annonces"][0]["titre"] == nouveautes.lire()[0]["titre"]["en"]


def test_une_mise_a_jour_n_annonce_que_le_neuf(g, client, tmp_path, monkeypatch):
    nouveautes.marquer(g, "lues")
    neuve = {"id": "neuve", "date": "2027-01-02", "genre": "astuce", "titre": {"fr": "A", "en": "B"}, "texte": {"fr": "a", "en": "b"}}
    fichier = tmp_path / "a.yaml"
    fichier.write_text(yaml.safe_dump([neuve, {**neuve, "id": "piege", "lien": "javascript:alert(1)", "bouton": neuve["titre"]}, *nouveautes.lire()]))
    monkeypatch.setattr(nouveautes, "FICHIER", fichier)
    d = client.get("/api/nouveautes").json()
    assert d["carte"] == ["neuve"] and d["non_lues"] == 1 and "piege" not in str(d)
    fichier.write_text("pas: [une liste")
    assert client.get("/api/nouveautes").json()["annonces"] == []


def test_une_installation_neuve_n_a_ni_carte_ni_pastille(g, client):
    bienvenue.terminer(g)
    d = client.get("/api/nouveautes").json()
    assert d["annonces"] and not d["non_lues"] and not d["carte"]
