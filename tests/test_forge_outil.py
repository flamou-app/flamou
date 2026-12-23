"""Manifeste téléchargeable de l'atelier 3D Forge : catalogue /api/installations, détection locale et prérequis."""

import json

from fastapi.testclient import TestClient

from guilde import systeme
from guilde.forge_outil import ForgeOutil
from guilde.web import liaison
from guilde.installation import HOTES, _hote_autorise
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}


def _ecrire_annonce(chemin):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(json.dumps({
        "contrat": 1, "application": "forge", "nom": "Forge",
        "mcp": {"url": "http://127.0.0.1:8765/mcp/"},
    }), encoding="utf-8")


def _client_appaire(g):
    c = TestClient(creer_app(g, None, {"testserver"}))
    c.__enter__()
    code = Acces(g.base).creer_code("test")
    assert c.post("/api/appairer", json={"code": code, "nom": "PC"}, headers=H).status_code == 200
    return c


def test_forge_apparait_dans_api_installations(g, tmp_path, monkeypatch):
    monkeypatch.delenv("GUILDE_FORGE_ARCHIVE_URL", raising=False)
    monkeypatch.setenv("GUILDE_LIAISON_FORGE", str(tmp_path / "absent" / "liaison.json"))
    c = _client_appaire(g)
    try:
        r = c.get("/api/installations")
    finally:
        c.__exit__(None, None, None)
    assert r.status_code == 200
    par_id = {x["id"]: x for x in r.json()["installations"]}
    assert "forge" in par_id
    f = par_id["forge"]
    assert f["nom"] == "Atelier 3D Forge"
    assert f["etat"] == "absent"
    assert f["plateforme_ok"] is False
    assert "GUILDE_FORGE_ARCHIVE_URL" in f["raison_si_non"]


def test_pret_externe_detecte_liaison_json_via_xdg(tmp_path, monkeypatch):
    monkeypatch.delenv("GUILDE_LIAISON_FORGE", raising=False)
    monkeypatch.setattr(liaison.sys, "platform", "linux")
    monkeypatch.setattr(systeme, "WINDOWS", False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    outil = ForgeOutil(tmp_path / "donnees")
    assert not outil.pret_externe()
    _ecrire_annonce(tmp_path / "xdg" / "forge" / "liaison.json")
    assert outil.pret_externe()
    assert outil.prerequis() == ""


def test_pret_externe_via_api_installations_passe_a_pret(g, tmp_path, monkeypatch):
    annonce = tmp_path / "forge" / "liaison.json"
    monkeypatch.setenv("GUILDE_LIAISON_FORGE", str(annonce))
    _ecrire_annonce(annonce)
    c = _client_appaire(g)
    try:
        r = c.get("/api/installations/forge")
    finally:
        c.__exit__(None, None, None)
    assert r.status_code == 200
    assert r.json()["etat"] == "pret"


def test_prerequis_valide_url_et_hotes(tmp_path, monkeypatch):
    monkeypatch.setenv("GUILDE_LIAISON_FORGE", str(tmp_path / "absent" / "liaison.json"))
    outil = ForgeOutil(tmp_path / "donnees")

    # Sans URL configurée : message clair.
    monkeypatch.delenv("GUILDE_FORGE_ARCHIVE_URL", raising=False)
    assert "GUILDE_FORGE_ARCHIVE_URL" in outil.prerequis()
    assert outil.manifeste().fichiers == ()

    # Hôte hors liste blanche HOTES : refusé.
    monkeypatch.setenv("GUILDE_FORGE_ARCHIVE_URL", "https://exemple.test/forge.tar.gz")
    assert not _hote_autorise(outil.archive_url(), HOTES)
    assert "hôte autorisé" in outil.prerequis()

    # Hôte GitHub autorisé : accepté et fichier archive déclaré.
    url_ok = "https://github.com/exemple/forge/releases/download/v0.1.0/forge-web.tar.gz"
    monkeypatch.setenv("GUILDE_FORGE_ARCHIVE_URL", url_ok)
    assert _hote_autorise(url_ok, HOTES)
    assert outil.prerequis() == ""
    m = outil.manifeste()
    assert len(m.fichiers) == 1 and m.fichiers[0].url == url_ok and m.fichiers[0].archive is True
