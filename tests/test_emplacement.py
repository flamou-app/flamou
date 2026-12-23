"""B2, B3, B5 : où sont les données, ce qui est cherché sur le PC, les packs facultatifs."""

import os
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from conftest import chez
from guilde import emplacement, packs, sauvegarde, systeme
from guilde.app import ouvrir
from guilde.config import Config


def neuve(dossier, faux):
    return ouvrir(Config(donnees=dossier, url_llm="http://127.0.0.1:9"), llm=faux)


@pytest.fixture
def maison(tmp_path, monkeypatch):
    """Un dossier personnel d'essai : rien ne touche au vrai."""
    h = tmp_path / "maison"
    h.mkdir()
    chez(monkeypatch, h)
    for v in ("XDG_DATA_HOME", "GUILDE_DONNEES"):
        monkeypatch.delenv(v, raising=False)
    return h


STANDARD = Path("Guilde/donnees" if systeme.WINDOWS else ".local/share/guilde/donnees")


# --- dossier des données ----------------------------------------------------------------

def test_dossier_standard_separe_du_programme(maison, tmp_path, monkeypatch):
    programme = tmp_path / "programme"
    (programme / "donnees").mkdir(parents=True)
    attendu = maison / STANDARD
    assert emplacement.trouver(programme) == attendu                  # un dossier vide ne compte pas
    (programme / "donnees" / "guilde.sqlite").write_bytes(b"")
    assert emplacement.trouver(programme) == programme / "donnees"    # des données d'avant restent trouvées
    if not systeme.WINDOWS:
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "ailleurs"))
        assert emplacement.standard() == tmp_path / "ailleurs" / "guilde" / "donnees"
    monkeypatch.setenv("GUILDE_DONNEES", "~/choisi")
    assert emplacement.trouver(programme) == maison / "choisi"


def test_dossier_standard_windows(maison, monkeypatch):
    """Le chemin seulement : rien d'autre n'a été essayé sous Windows."""
    monkeypatch.setattr(systeme, "WINDOWS", True)
    monkeypatch.setenv("LOCALAPPDATA", str(maison / "AppData" / "Local"))
    assert emplacement.standard() == maison / "AppData" / "Local" / "Guilde" / "donnees"
    assert systeme.dossier_reglages() == maison / "AppData" / "Local" / "Guilde" / "reglages"


# --- mots de passe : déplacer les garde, copier ne les donne pas ---------------------------

def test_espace_du_trousseau(tmp_path, faux):
    a, b = tmp_path / "a", tmp_path / "b"
    neuve(a, faux).fermer()
    origine = str(a.resolve())
    assert emplacement.reconnaitre(a) == origine
    shutil.copytree(a, b)
    assert emplacement.reconnaitre(b) == str(b.resolve())              # copie : l'original est toujours là
    shutil.rmtree(b)
    a.rename(b)
    assert emplacement.reconnaitre(b) == origine                        # déplacée
    neuve(b, faux).fermer()
    assert emplacement.reconnaitre(b) == origine
    shutil.copytree(b, a)
    assert emplacement.reconnaitre(a) == str(a.resolve())               # copie remise à l'ancienne place


def test_restaurer_et_effacer_gardent_l_espace(tmp_path, faux):
    a, b = tmp_path / "a", tmp_path / "b"
    neuve(a, faux).fermer()
    avant = sauvegarde.sauvegarder(a)
    a.rename(b)
    neuve(b, faux).fermer()
    sauvegarde.restaurer(b / avant.relative_to(a), b)
    assert emplacement.reconnaitre(b) == str(a.resolve())
    sauvegarde.demander(b, None)
    neuve(b, faux).fermer()
    assert emplacement.reconnaitre(b) == str(a.resolve())               # c'est bien son trousseau qui a été vidé


def test_deplacer(tmp_path, faux, maison):
    d = tmp_path / "programme" / "donnees"
    g = neuve(d, faux)
    g.equipe.publier("prive:majordome", "utilisateur", "Bonjour")
    depot = tmp_path / "depot"
    git = lambda *a, ou=depot: subprocess.run(["git", "-C", str(ou), *a], check=True, capture_output=True, text=True, encoding="utf-8").stdout
    depot.mkdir()
    git("init", "-q", "-b", "main")
    git("-c", "user.name=a", "-c", "user.email=a@a", "commit", "-q", "--allow-empty", "-m", "un")
    (d / "copies").mkdir(exist_ok=True)
    git("worktree", "add", "-q", "-b", "guilde/x", str(d / "copies" / "x"))
    g.fermer()
    comptes = sauvegarde.comptes(d / "guilde.sqlite")
    r = emplacement.deplacer(d)
    neuf = maison / STANDARD
    assert r["donnees"] == neuf and not d.exists() and r["sauvegarde"].exists() and r["ancienne"] is None
    assert sauvegarde.comptes(neuf / "guilde.sqlite") == comptes
    assert emplacement.trouver(tmp_path / "programme") == neuf
    assert (neuf / "copies" / "x").as_posix() in git("-c", "core.quotepath=off", "worktree", "list").replace("\\", "/")          # la copie de travail suit
    git("status", ou=neuf / "copies" / "x")
    g = neuve(neuf, faux)
    assert g.base.un("SELECT texte FROM journal WHERE auteur='utilisateur'")["texte"] == "Bonjour"
    g.fermer()


def test_deplacer_sur_un_autre_disque(tmp_path, faux, monkeypatch):
    d = tmp_path / "a"
    neuve(d, faux).fermer()
    vrai = os.rename
    monkeypatch.setattr(emplacement.os, "rename",
                        lambda x, y: (_ for _ in ()).throw(OSError(18, "autre disque")) if (Path(x), Path(y)) == (d, tmp_path / "b")
                        else vrai(x, y))
    r = emplacement.deplacer(d, tmp_path / "b")
    assert r["ancienne"].exists() and not d.exists()                      # l'original est gardé, mis de côté
    assert emplacement.reconnaitre(tmp_path / "b") == str(d)


def test_deplacer_refuse_sans_rien_toucher(tmp_path, faux):
    d = tmp_path / "a"
    g = neuve(d, faux)
    orch = g.orchestrateur()
    orch.demarrer()
    try:
        with pytest.raises(sauvegarde.Occupee):
            emplacement.deplacer(d, tmp_path / "b")
    finally:
        orch.arreter()
        g.fermer()
    (tmp_path / "plein").mkdir()
    (tmp_path / "plein" / "photo.jpg").write_bytes(b"x")
    for cible in (tmp_path / "plein", d, d / "dedans"):
        with pytest.raises(ValueError):
            emplacement.deplacer(d, cible)
    assert (d / "guilde.sqlite").exists() and (tmp_path / "plein" / "photo.jpg").exists()


def test_reglage_du_service_suit(tmp_path):
    env = tmp_path / "env"
    env.write_text(f"# mes réglages\nGUILDE_DONNEES={tmp_path / 'a'}\nGUILDE_PORT=8600\n")
    env.chmod(0o600)
    assert emplacement.changer_reglage(env, (tmp_path / "a").resolve(), tmp_path / "b")
    assert env.read_text() == f"# mes réglages\nGUILDE_DONNEES={tmp_path / 'b'}\nGUILDE_PORT=8600\n"
    assert systeme.WINDOWS or env.stat().st_mode & 0o777 == 0o600
    assert not emplacement.changer_reglage(env, (tmp_path / "a").resolve(), tmp_path / "c")


# --- ce qui est cherché sur le PC ---------------------------------------------------------

def test_claude_code_trouve_ou_choisi(maison, monkeypatch):
    monkeypatch.setenv("PATH", "/nulle-part")
    assert systeme.claude_code("/chez/moi/claude") == "/chez/moi/claude"
    f = maison / ".local" / "bin" / ("claude.exe" if systeme.WINDOWS else "claude")
    f.parent.mkdir(parents=True)
    f.write_text("#!/bin/sh\n")
    f.chmod(0o755)
    assert systeme.claude_code("") == systeme.claude_code(None) and Path(systeme.claude_code(None)) == f


@pytest.mark.skipif(systeme.WINDOWS, reason="TZ ne se change pas en cours de route sous Windows")
@pytest.mark.parametrize("zone", ["Europe/Paris", "America/Montreal", "Asia/Kolkata", "UTC"])
def test_fuseau_du_pc(zone, monkeypatch):
    import time
    from zoneinfo import ZoneInfo
    avant = os.environ.get("TZ")
    os.environ["TZ"] = zone
    time.tzset()
    try:
        f, z = systeme._Fuseau(), ZoneInfo(zone)
        t = datetime(2026, 1, 1, tzinfo=timezone.utc)
        for _ in range(370):                                               # une année, changements d'heure compris
            assert t.astimezone(f).isoformat() == t.astimezone(z).isoformat()
            t += timedelta(hours=23, minutes=47)
        assert datetime(2026, 7, 1, 12, tzinfo=f).isoformat() == datetime(2026, 7, 1, 12, tzinfo=z).isoformat()
    finally:
        os.environ.pop("TZ") if avant is None else os.environ.__setitem__("TZ", avant)
        time.tzset()
    monkeypatch.setenv("GUILDE_FUSEAU", "America/Montreal")
    assert str(systeme.fuseau()) == "America/Montreal"


# --- packs ------------------------------------------------------------------------------

def test_pack_impression_3d_seulement_a_la_demande(g, maison):
    assert "specialiste" not in g.equipe.agents()
    r = packs.installer(g, "impression-3d")
    assert r == {"agents": ["specialiste"], "applications": [], "absentes": ["forge"]}        # Forge pas installé
    (maison / ".config" / "forge").mkdir(parents=True)
    assert packs.installer(g, "impression-3d")["applications"] == ["forge"]
    f = g.cfg.donnees / "outils-mcp.yaml"
    c = yaml.safe_load(f.read_text())
    assert c["forge"]["agents"] == ["specialiste"] and c["forge"]["externe"] is False
    c["forge"]["agents"] = ["specialiste", "majordome"]
    f.write_text(yaml.safe_dump(c))
    assert packs.installer(g, "impression-3d") == {"agents": [], "applications": [], "absentes": []}
    assert yaml.safe_load(f.read_text()) == c                                               # ses réglages restent
    with pytest.raises(KeyError):
        packs.installer(g, "jardinage")


def test_les_essais_n_ouvrent_jamais_les_vraies_donnees():
    from guilde.config import RACINE
    assert RACINE not in emplacement.trouver(RACINE).parents
