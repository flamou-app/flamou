"""Auto-authentification locale de l'overlay PC ; démarrage avec le PC, seulement après le choix de l'utilisateur (Linux + simulation Windows)."""

import stat
import sys
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde import bienvenue, systeme
from guilde.app import initialiser
from guilde.web.acces import assurer_jeton_overlay, chemin_jeton_overlay, verifier_jeton_overlay
from guilde.web.serveur import ROUTES_OVERLAY, creer_app

H = {"X-Guilde": "1"}


@pytest.fixture
def app_overlay(g):
    initialiser(g, "chef-de-projet")
    return creer_app(g, None, {"testserver", "127.0.0.1"})


def test_jeton_overlay_creation_droits_et_reutilisation(tmp_path):
    donnees = tmp_path / "donnees"
    jeton = assurer_jeton_overlay(donnees)
    fichier = chemin_jeton_overlay(donnees)
    assert fichier.is_file()
    assert len(jeton) >= 32
    assert fichier.read_text(encoding="utf-8").strip() == jeton
    if not systeme.WINDOWS:
        mode = stat.S_IMODE(fichier.stat().st_mode)
        assert mode == 0o600
    # Redémarrage : le même jeton valide est conservé
    assert assurer_jeton_overlay(donnees) == jeton
    # Fichier corrompu ou trop court : régénéré proprement
    fichier.write_text("court", encoding="utf-8")
    nouveau = assurer_jeton_overlay(donnees)
    assert nouveau != "court" and len(nouveau) >= 32
    assert verifier_jeton_overlay(nouveau, nouveau)
    assert not verifier_jeton_overlay("faux", nouveau)
    assert not verifier_jeton_overlay(None, nouveau)


def test_overlay_acces_local_sans_cookie_routes_autorisees(app_overlay, g):
    jeton = chemin_jeton_overlay(g.cfg.donnees).read_text(encoding="utf-8").strip()
    assert ROUTES_OVERLAY == frozenset({"/api/evenements", "/api/agents", "/api/etat"})
    with TestClient(app_overlay, client=("127.0.0.1", 50001)) as c:
        # GET /api/agents via en-tête et via paramètre query
        r_hdr = c.get("/api/agents", headers={"X-Guilde-Overlay": jeton})
        assert r_hdr.status_code == 200 and "agents" in r_hdr.json()
        r_qry = c.get(f"/api/agents?overlay={jeton}")
        assert r_qry.status_code == 200 and "agents" in r_qry.json()
        # GET /api/etat
        assert c.get("/api/etat", headers={"X-Guilde-Overlay": jeton}).status_code == 200
        # GET /api/evenements?overlay=... (SSE EventSource sans cookie)
        with c.stream("GET", f"/api/evenements?overlay={jeton}") as flux:
            assert flux.status_code == 200
            lignes = []
            for ligne in flux.iter_lines():
                if ligne:
                    lignes.append(ligne)
                if any(x.startswith("data:") for x in lignes):
                    break
            assert any(x.startswith("data:") for x in lignes)

    # IPv6 loopback ::1 également autorisée
    with TestClient(app_overlay, client=("::1", 50002)) as c6:
        assert c6.get("/api/agents", headers={"X-Guilde-Overlay": jeton}).status_code == 200


def test_overlay_securite_refus_mauvais_jeton_routes_et_ip(app_overlay, g):
    jeton = chemin_jeton_overlay(g.cfg.donnees).read_text(encoding="utf-8").strip()

    # 1. Loopback mais mauvais jeton / absent -> 401, jamais le jeton dans la réponse
    with TestClient(app_overlay, client=("127.0.0.1", 50003)) as c:
        for url, hdrs in [
            ("/api/agents", {}),
            ("/api/agents?overlay=mauvais", {}),
            ("/api/agents", {"X-Guilde-Overlay": "mauvais"}),
            ("/api/evenements?overlay=mauvais", {}),
        ]:
            r = c.get(url, headers=hdrs)
            assert r.status_code == 401
            assert jeton not in r.text

        # 2. Bon jeton sur des routes GET hors liste blanche -> 401
        for route in ("/api/fils", "/api/fils/prive:chef-de-projet/messages", "/api/moi", "/api/appareils"):
            r = c.get(route, headers={"X-Guilde-Overlay": jeton})
            assert r.status_code == 401, f"{route} aurait dû renvoyer 401"
            r2 = c.get(f"{route}?overlay={jeton}")
            assert r2.status_code == 401, f"{route}?overlay= aurait dû renvoyer 401"

        # 3. Bon jeton sur des routes d'écriture POST -> 401
        for route, corps in [
            ("/api/stop", {}),
            ("/api/fils/prive:chef-de-projet/messages", {"texte": "test"}),
        ]:
            r = c.post(route, json=corps, headers={**H, "X-Guilde-Overlay": jeton})
            assert r.status_code == 401, f"POST {route} aurait dû renvoyer 401"

    # 4. Bon jeton depuis une IP Tailscale non-loopback (100.64.0.9) -> 401
    with TestClient(app_overlay, client=("100.64.0.9", 50004)) as c_ts:
        for route in ("/api/agents", "/api/etat", "/api/evenements"):
            r = c_ts.get(f"{route}?overlay={jeton}")
            assert r.status_code == 401, f"{route} depuis 100.64.0.9 aurait dû renvoyer 401"
            r2 = c_ts.get(route, headers={"X-Guilde-Overlay": jeton})
            assert r2.status_code == 401, f"{route} (header) depuis 100.64.0.9 aurait dû renvoyer 401"


def test_simulation_windows_jeton_et_demarrage_choisi(g, tmp_path, monkeypatch):
    """Simulation win32 : écriture du jeton overlay et démarrage choisi dans HKCU\\...\\Run."""
    registre = {}

    class Cle:
        def __init__(self, h, chemin, *a):
            self.chemin = chemin

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    def lire(k, nom):
        if (k.chemin, nom) not in registre:
            raise FileNotFoundError
        return registre[k.chemin, nom], 1

    def retirer(k, nom):
        if registre.pop((k.chemin, nom), None) is None:
            raise FileNotFoundError

    monkeypatch.setattr(systeme, "WINDOWS", True)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(
        sys.modules,
        "winreg",
        types.SimpleNamespace(
            HKEY_CURRENT_USER=1,
            KEY_SET_VALUE=2,
            REG_SZ=1,
            OpenKey=Cle,
            CreateKey=Cle,
            QueryValueEx=lire,
            DeleteValue=retirer,
            SetValueEx=lambda k, nom, r, t, v: registre.__setitem__((k.chemin, nom), v),
        ),
    )

    # Jeton overlay sous Windows simulé (sans chmod POSIX)
    donnees = tmp_path / "donnees-win"
    j1 = assurer_jeton_overlay(donnees)
    assert len(j1) >= 32 and assurer_jeton_overlay(donnees) == j1

    exe = r"C:\Programmes\Flamou\Flamou.exe"
    monkeypatch.setenv("GUILDE_APPLICATION", exe)
    verifier_choix_du_demarrage(g)
    bienvenue.repondre(g, "demarrage", {"choix": "oui"})
    assert registre[(systeme._DEMARRAGE, "Flamou")] == f'"{exe}" --discret'


def verifier_choix_du_demarrage(g):
    """L'étape « démarrage » : la voir ou la passer n'active rien ; oui active, non coupe."""
    bienvenue.question(g, "demarrage")
    assert not systeme.demarre_avec_le_pc()
    bienvenue.repondre(g, "demarrage", {"passer": True})
    assert not systeme.demarre_avec_le_pc()
    bienvenue.repondre(g, "demarrage", {"choix": "oui"})
    assert systeme.demarre_avec_le_pc()
    bienvenue.repondre(g, "demarrage", {"choix": "non"})
    assert not systeme.demarre_avec_le_pc()


@pytest.mark.skipif(systeme.WINDOWS, reason="propre à Linux")
def test_demarrage_choisi_sous_linux(g, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("GUILDE_APPLICATION", "/opt/flamou/flamou")
    bienvenue.repondre(g, "demarrage", {"passer": True})
    assert bienvenue.resume(g)["demarrage"] is False          # le récapitulatif ne dit pas « Activé » après une étape passée
    verifier_choix_du_demarrage(g)
