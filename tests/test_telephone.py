"""L'accès depuis le téléphone : seulement ce PC et Tailscale, et la vue compacte du téléphone."""
import pytest
from fastapi.testclient import TestClient

from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}


def client_de(g, hote):
    app = creer_app(g, None, {"testserver"})
    return TestClient(app, client=(hote, 40000))


@pytest.mark.parametrize("hote", ["127.0.0.1", "100.64.0.9", "fd7a:115c:a1e0::1"])
def test_pc_et_tailscale_passent(g, hote):
    with client_de(g, hote) as c:
        assert c.get("/api/etat").status_code == 401          # passe le filtre, demande l'appairage


@pytest.mark.parametrize("hote", ["192.168.1.20", "10.0.0.5", "8.8.8.8", "fd00::1"])
def test_reseau_de_la_maison_et_internet_refuses(g, hote):
    with client_de(g, hote) as c:
        assert c.get("/").status_code == 403
        assert c.get("/api/etat").status_code == 403


def test_vue_telephone(g):
    with client_de(g, "100.64.0.9") as c:
        assert c.get("/api/telephone").status_code == 401
        code = Acces(g.base).creer_code("téléphone")
        assert c.post("/api/appairer", json={"code": code, "nom": "téléphone"}, headers=H).status_code == 200
        n = g.validations.demander("majordome", "prive:majordome", "supprimer_fichier", '{"chemin": "notes/a.md"}',
                                   "supprimer le fichier « notes/a.md »")
        r = c.get("/api/telephone").json()
        assert any(a["id"] == "majordome" and a["fil"] == "prive:majordome" for a in r["agents"])
        carte = next(x for x in r["cartes"] if x["id"] == n)
        assert "notes/a.md" in carte["resume"] and not carte["empreinte"]
        assert c.post(f"/api/validations/{n}", json={"decision": "refuser"}, headers=H).status_code == 200
        assert not any(x["id"] == n for x in c.get("/api/telephone").json()["cartes"])
