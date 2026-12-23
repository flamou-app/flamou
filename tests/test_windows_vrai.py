"""Les outils des agents sur un vrai Windows, avec « Tout le PC » (PowerShell). Faux modèle, faux serveur local : aucun vrai
compte, rien sur Internet. Ne tourne que sous Windows ; docs/ESSAIS-WINDOWS.md dit quand ils ont tourné."""

import ctypes
import http.server
import os
import shutil
import threading
from pathlib import Path

import pytest

from guilde import systeme
from test_bac import avec_terminal  # noqa: F401
from test_contenu_externe import cartes
from test_projets import depot, outil  # noqa: F401

pytestmark = pytest.mark.skipif(not systeme.WINDOWS, reason="seulement sous un vrai Windows")


@pytest.fixture
def tout_le_pc(avec_terminal):  # noqa: F811
    avec_terminal.reglages.regler_bac("developpeur", "tout_le_pc", True)
    return avec_terminal


@pytest.fixture
def serveur_local(tmp_path):
    """Un petit « logiciel » à télécharger, servi par ce PC : un programme de Windows sous un autre nom."""
    (tmp_path / "site").mkdir()
    shutil.copy(Path(os.environ["SYSTEMROOT"]) / "System32" / "whoami.exe", tmp_path / "site" / "essai-flamou.exe")
    gestion = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(tmp_path / "site"), **k)
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), gestion)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_address[1]
    s.shutdown()


def terminal(g, commande, **k):
    return outil(g, "terminal", {"commande": commande, "tout_le_pc": True, **k}, fil="prive:developpeur")


def test_installer_lancer_puis_retirer_un_petit_logiciel(tout_le_pc, serveur_local):
    d = "$env:LOCALAPPDATA\\Programs\\EssaiFlamou"
    r = terminal(tout_le_pc, f"New-Item -ItemType Directory -Force \"{d}\" | Out-Null; "
                             f"Invoke-WebRequest http://127.0.0.1:{serveur_local}/essai-flamou.exe -OutFile \"{d}\\essai-flamou.exe\" "
                             f"-UseBasicParsing; & \"{d}\\essai-flamou.exe\"")
    assert r["code"] == 0 and os.environ["USERNAME"].lower() in r["sortie"].lower(), r
    assert (Path(os.environ["LOCALAPPDATA"]) / "Programs" / "EssaiFlamou" / "essai-flamou.exe").is_file()
    r = terminal(tout_le_pc, f"Remove-Item -Recurse -Force \"{d}\"; Test-Path \"{d}\"")
    assert r["code"] == 0 and r["sortie"].strip() == "False", r


def test_etat_du_pc_et_services(tout_le_pc):
    r = terminal(tout_le_pc, "(Get-CimInstance Win32_OperatingSystem).Caption; (Get-Service -Name Spooler).Status")
    assert r["code"] == 0 and "Windows" in r["sortie"], r


def test_sans_tout_le_pc_une_carte_montre_la_commande(avec_terminal):  # noqa: F811
    r = terminal(avec_terminal, "Get-Date -Format yyyy")
    assert "en_attente_validation" in r
    carte = cartes(avec_terminal)[0]
    assert "TOUT ton PC" in carte["resume"] and "Get-Date -Format yyyy" in carte["resume"]
    r = avec_terminal.decider(carte["id"], "confirmer")
    assert r["etat"] == "confirmee" and "20" in str(r), r


def test_un_projet_qui_a_besoin_de_windows(tout_le_pc, depot):  # noqa: F811
    """Les tests d'un dépôt Windows : dans la copie de l'agent, en PowerShell, par la même voie qu'un projet Linux."""
    r = outil(tout_le_pc, "projet_commande", {"projet": "forge", "commande":
              "Set-Content -Encoding ascii essai.ps1 'if ((Get-Content app.py -Raw) -match \"somme\") { \"TESTS OK\" } else { exit 4 }'; "
              ".\\essai.ps1; (Get-Location).Path"})
    assert r["code"] == 0 and "TESTS OK" in r["sortie"] and "forge" in r["sortie"] and str(depot) not in r["sortie"], r


@pytest.mark.skipif(systeme.WINDOWS and ctypes.windll.shell32.IsUserAnAdmin(), reason="session déjà administrateur : rien à refuser")
def test_droits_d_administrateur_jamais_pris_en_douce(tout_le_pc):
    """Sans la fenêtre de Windows, une action d'administrateur échoue, et l'agent apprend comment la demander."""
    r = terminal(tout_le_pc, "Set-ItemProperty -Path 'HKLM:\\SOFTWARE\\EssaiFlamou' -Name x -Value 1")
    assert r["code"] != 0, r
    r = terminal(tout_le_pc, "New-Item -Path 'HKLM:\\SOFTWARE\\EssaiFlamou' -ErrorAction Stop | Out-Null")
    assert r["code"] != 0 and "RunAs" in r.get("aide", ""), r
