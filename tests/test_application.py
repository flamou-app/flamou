"""L'application de bureau, côté Guilde : le dialogue avec la fenêtre, une seule copie à la fois, le démarrage avec le PC et la
désinstallation. Un vrai processus, dans un dossier personnel jetable ; jamais le vrai service ni les vrais menus."""

import json
import os
import queue
import socket
import subprocess
import sys
import threading
import types
from pathlib import Path

import httpx
import pytest

from guilde import application, desinstallation, sauvegarde, systeme

RACINE = Path(application.__file__).resolve().parent.parent


@pytest.fixture
def maison(tmp_path, monkeypatch):
    m = tmp_path / "maison de Zoé"                    # une espace et un accent, comme chez tout le monde
    m.mkdir()
    monkeypatch.setenv("HOME", str(m))
    for v in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "GUILDE_DONNEES", "APPIMAGE", "GUILDE_APPLICATION"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(m))
    monkeypatch.setenv("USERPROFILE", str(m))
    monkeypatch.setattr(systeme, "_DEMARRAGE", r"Software\Guilde-essais\Run")           # Windows : jamais le vrai registre
    monkeypatch.setattr(systeme, "_REFUSES", r"Software\Guilde-essais\Refuses")
    monkeypatch.setenv("GUILDE_CONFIG_APPS", str(systeme.dossier_reglages()))
    # Dit clairement : sinon, lancés depuis une installation, ces essais ouvriraient les vraies données, à côté du programme.
    monkeypatch.setenv("GUILDE_DONNEES", str(systeme.dossier_programme() / "donnees"))
    yield m
    systeme.regler_demarrage(None)


LINUX = pytest.mark.skipif(systeme.WINDOWS, reason="propre à Linux")


class Bureau:
    """Joue la fenêtre."""

    def __init__(self, maison, programme=RACINE, **env):
        self.p = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "guilde", "application"], cwd=programme, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                  env={**os.environ, "PYTHONPATH": str(programme), "GUILDE_PORT": str(_port()), **env})
        self.recus = queue.Queue()
        threading.Thread(target=lambda: [self.recus.put(json.loads(l)) for l in self.p.stdout], daemon=True).start()

    def attendre(self, cle):
        d = self.recus.get(timeout=30)
        assert cle in d, d
        return d[cle]

    def fermer(self):
        self.p.stdin.close()
        return self.p.wait(20)


def _port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def bureau(maison):
    ouverts = []

    def ouvrir(**k):
        ouverts.append(Bureau(maison, **k))
        return ouverts[-1]
    yield ouvrir
    for b in ouverts:
        if b.p.poll() is None:
            b.p.kill()
            b.p.wait()


H = {"X-Guilde": "1"}


def entrer(adresse):
    base, code = adresse.split("/appairer#")
    c = httpx.Client(base_url=base, headers=H, trust_env=False)
    assert c.post("/api/appairer", json={"code": code, "nom": "PC"}).status_code == 200
    return c


def test_ouvrir_rejoindre_fermer(maison, bureau):
    a = bureau()
    adresse = a.attendre("pret")
    c = entrer(adresse)
    donnees = systeme.dossier_programme() / "donnees"
    assert (donnees / "guilde.sqlite").exists()
    assert systeme.WINDOWS or (donnees / ".serveur.json").stat().st_mode & 0o77 == 0

    b = bureau()                                       # seconde ouverture : la première fenêtre revient devant
    assert b.attendre("deja") is True and a.attendre("montrer") is True
    assert b.p.wait(10) == 0

    c.post("/api/ouvrir-ici")                          # « Ouvrir » reste dans la fenêtre, pas dans le navigateur
    assert "/appairer#" in a.attendre("ouvrir")

    a.p.stdin.write('{"ouvrir": true}\n')              # fenêtre fermée, puis rouverte : une adresse neuve
    a.p.stdin.flush()
    entrer(a.attendre("ouvrir"))

    assert a.fermer() == 0 and not (donnees / ".serveur.json").exists()
    sauvegarde.verifier_arretee(donnees)
    assert "Traceback" not in (systeme.dossier_programme() / "journal.txt").read_text(encoding="utf-8")


def test_le_secret_de_la_fenetre_est_exige(maison, bureau):
    a = bureau()
    base = a.attendre("pret").split("/appairer")[0]
    for entete in ({}, {"X-Fenetre": "devine"}):
        assert httpx.post(base + "/api/fenetre", json={"faire": "quitter"}, headers={**H, **entete}, trust_env=False).status_code == 403
    assert application.arreter_l_autre(systeme.dossier_programme() / "donnees") is True     # le désinstallateur, lui, a le fichier
    assert a.p.wait(20) == 0


def test_port_pris_par_un_autre_logiciel(maison, bureau):
    with socket.socket() as autre:
        autre.bind(("127.0.0.1", 0))
        autre.listen()
        pris = autre.getsockname()[1]
        a = bureau(GUILDE_PORT=str(pris))
        choisi = int(a.attendre("pret").split(":")[2].split("/")[0])
        assert choisi > pris
    assert f"GUILDE_PORT={choisi}" in (systeme.dossier_reglages() / "env").read_text()        # gardé pour le téléphone


def test_restauration_relancee_par_la_fenetre(maison, bureau):
    a = bureau()
    c = entrer(a.attendre("pret"))
    f = c.post("/api/sauvegardes").json()["fichier"]
    assert c.post(f"/api/sauvegardes/{f}/restaurer").json() == {"relance": True}
    assert a.p.wait(30) == application.RELANCER


def test_un_service_deja_en_marche_est_rejoint_sans_l_arreter(maison, bureau):
    port = _port()
    service = subprocess.Popen([sys.executable, "-m", "guilde", "serveur"], cwd=RACINE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               env={**os.environ, "PYTHONPATH": str(RACINE), "GUILDE_PORT": str(port), "BROWSER": "true"})
    try:
        for _ in range(100):
            if (systeme.dossier_programme() / "donnees/.serveur.json").exists():
                break
            threading.Event().wait(0.1)
        a = bureau()
        adresse = a.attendre("pret")
        assert f":{port}/" in adresse
        entrer(adresse)
        assert a.fermer() == 0 and service.poll() is None
    finally:
        service.kill()
        service.wait()


@LINUX
def test_sans_fenetre_le_navigateur_la_remplace(maison, tmp_path):
    """Un Linux sans WebKitGTK."""
    recu = tmp_path / "recu"
    faux = tmp_path / "navigateur.sh"
    faux.write_text(f'#!/bin/sh\necho "$1" >> "{recu}"\n')
    faux.chmod(0o755)
    env = {**os.environ, "PYTHONPATH": str(RACINE), "GUILDE_PORT": str(_port()), "BROWSER": str(faux)}
    cmd = [sys.executable, "-m", "guilde", "application", "--navigateur"]
    a = subprocess.Popen(cmd, cwd=RACINE, env=env)

    def adresses(n):
        for _ in range(200):
            if recu.exists() and len(recu.read_text().split()) >= n:
                return recu.read_text().split()
            threading.Event().wait(0.1)
        pytest.fail("le navigateur ne s'est pas ouvert")
    try:
        c = entrer(adresses(1)[0])
        assert subprocess.run(cmd, cwd=RACINE, env=env, timeout=30).returncode == 0              # rouvert depuis le menu
        assert "/appairer#" in adresses(2)[1]
        assert c.post("/api/application/quitter").json() == {"ok": True}
        assert a.wait(20) == 0
    finally:
        a.kill()
        a.wait()


def test_une_panne_est_dite_dans_la_fenetre(maison, bureau):
    systeme.dossier_programme().mkdir(parents=True)
    (systeme.dossier_programme() / "donnees").write_text("un fichier à la place du dossier")
    assert bureau().attendre("erreur")


def test_liens_vers_l_exterieur(monkeypatch):
    vus = []
    monkeypatch.setattr(systeme, "ouvrir_page", lambda u: vus.append(u) or True)
    for bon in ("https://exemple.org/a?b=c", "http://exemple.org", "mailto:camille@exemple.org", "http://127.0.0.1:3000/mon-site"):
        assert application.ouvrir_dehors(bon, 8600), bon
    for mauvais in ("file:///etc/passwd", "javascript:alert(1)", "C:\\Windows\\calc.exe", "http://127.0.0.1:8600/", "http://localhost:8600/x",
                    "ms-settings:", "https://a b", "-option", ""):
        assert not application.ouvrir_dehors(mauvais, 8600), mauvais
    assert len(vus) == 4


# --- démarrage avec le PC -------------------------------------------------------------------------

@LINUX
def test_demarrage_avec_le_pc_sous_linux(maison, monkeypatch):
    assert not systeme.demarre_avec_le_pc()
    systeme.regler_demarrage("/home/a b/Flamou.AppImage")
    f = maison / ".config/autostart/flamou.desktop"
    assert systeme.demarre_avec_le_pc() and 'Exec="/home/a b/Flamou.AppImage" --discret' in f.read_text()
    monkeypatch.setenv("GUILDE_APPLICATION", "/opt/flamou/flamou")
    systeme.rafraichir_demarrage()                     # le programme a changé de place
    assert 'Exec="/opt/flamou/flamou"' in f.read_text()
    systeme.regler_demarrage(None)
    assert not f.exists()


@LINUX
@pytest.mark.parametrize("appimage", [False, True])
def test_premier_lancement_n_active_rien_sans_reponse(maison, bureau, appimage):
    """Le vrai programme, du premier lancement au suivant : seul un oui l'ouvre avec le PC, et un choix fait reste."""
    programme = "/usr/lib/flamou/flamou"
    if appimage:                                       # la copie rangée chez l'utilisateur, pas le fichier téléchargé
        systeme.chez_soi().parent.mkdir(parents=True)
        systeme.chez_soi().touch()
        programme = str(systeme.chez_soi())
    fiche = maison / ".config/autostart/flamou.desktop"

    def lancer():
        b = bureau(GUILDE_APPLICATION="/usr/lib/flamou/flamou")
        return b, entrer(b.attendre("pret"))

    b, c = lancer()                                    # ouvert, puis fermé en pleine configuration
    assert c.get("/api/bienvenue/question/demarrage").status_code == 200 and not fiche.exists()
    assert b.fermer() == 0
    b, c = lancer()
    assert not fiche.exists() and c.get("/api/application").json()["demarrage"] is False
    assert c.post("/api/bienvenue/question/demarrage", json={"choix": "oui"}).json()["ok"] and programme in fiche.read_text(encoding="utf-8")
    assert b.fermer() == 0
    b, c = lancer()                                    # déjà activé : gardé, puis coupé dans les réglages
    assert fiche.exists() and c.get("/api/application").json()["demarrage"] is True
    assert c.post("/api/application/demarrage", json={"actif": False}).json() == {"demarrage": False}
    assert b.fermer() == 0
    lancer()
    assert not fiche.exists()


def test_demarrage_avec_le_pc_sous_windows(monkeypatch):
    registre = {}

    class Cle:
        def __init__(self, h, chemin, *a): self.chemin = chemin
        def __enter__(self): return self
        def __exit__(self, *a): pass

    def lire(k, nom):
        if (k.chemin, nom) not in registre:
            raise FileNotFoundError
        return registre[k.chemin, nom], 1

    def retirer(k, nom):
        if registre.pop((k.chemin, nom), None) is None:
            raise FileNotFoundError
    monkeypatch.setattr(systeme, "WINDOWS", True)
    monkeypatch.setitem(sys.modules, "winreg", types.SimpleNamespace(
        HKEY_CURRENT_USER=1, KEY_SET_VALUE=2, REG_SZ=1, OpenKey=Cle, CreateKey=Cle, QueryValueEx=lire, DeleteValue=retirer,
        SetValueEx=lambda k, nom, r, t, v: registre.__setitem__((k.chemin, nom), v)))
    assert not systeme.demarre_avec_le_pc()
    systeme.regler_demarrage("C:\\Users\\Zoé\\Flamou.exe")
    assert registre == {(systeme._DEMARRAGE, "Flamou"): '"C:\\Users\\Zoé\\Flamou.exe" --discret'} and systeme.demarre_avec_le_pc()
    registre[systeme._REFUSES, "Flamou"] = b"\x03" + b"\0" * 11      # coupé dans les réglages de Windows
    assert not systeme.demarre_avec_le_pc()
    systeme.regler_demarrage("C:\\Users\\Zoé\\Flamou.exe")           # rallumé dans Flamou
    assert systeme.demarre_avec_le_pc()
    systeme.regler_demarrage(None)
    assert registre == {}


@LINUX
def test_appimage_se_range_dans_le_menu(maison, monkeypatch, tmp_path):
    def ouvrir(version, contenu):
        f = tmp_path / f"telechargee-{version}.AppImage"
        f.write_text(contenu)
        monkeypatch.setenv("APPIMAGE", str(f))
        systeme.installer_dans_le_menu(version, RACINE / "guilde/web/statique/icone-512.png")
    ouvrir("1.9.0", "un")
    copie, menu = systeme.chez_soi(), maison / ".local/share/applications/flamou.desktop"
    assert copie.read_text() == "un" and copie.stat().st_mode & 0o100 and str(copie) in menu.read_text()
    ouvrir("1.10.0", "deux")
    assert copie.read_text() == "deux"
    ouvrir("1.2.0", "vieux")                            # un ancien téléchargement rouvert ne remplace pas la version en place
    assert copie.read_text() == "deux"
    systeme.retirer_du_menu()
    assert not copie.parent.exists() and not menu.exists()


@pytest.fixture
def bureau_linux(maison, monkeypatch, tmp_path):
    """Un « Bureau » et de faux xdg-user-dir et gio : jamais le vrai bureau."""
    b, bin_ = maison / "Mon Bureau", tmp_path / "bin"
    b.mkdir()
    bin_.mkdir()
    for nom, corps in (("xdg-user-dir", f'echo "{b}"'), ("gio", f'echo "$@" >> "{tmp_path}/gio"')):
        (bin_ / nom).write_text(f"#!/bin/sh\n{corps}\n")
        (bin_ / nom).chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:{os.environ['PATH']}")
    return b


@LINUX
def test_icone_sur_le_bureau(bureau_linux, maison, tmp_path):
    f = bureau_linux / "flamou.desktop"
    assert systeme.raccourci_sur_le_bureau() is False
    systeme.regler_raccourci("/home/a b/Flamou.AppImage")
    assert systeme.raccourci_sur_le_bureau() is True and f.stat().st_mode & 0o100
    assert 'Exec="/home/a b/Flamou.AppImage"' in f.read_text(encoding="utf-8")
    assert "metadata::trusted true" in (tmp_path / "gio").read_text()
    systeme.regler_raccourci(None)
    assert systeme.raccourci_sur_le_bureau() is False and list(bureau_linux.iterdir()) == []
    (tmp_path / "bin" / "xdg-user-dir").write_text(f'#!/bin/sh\necho "{maison}"\n')      # bureau désactivé
    systeme.regler_raccourci("/x")
    assert systeme.raccourci_sur_le_bureau() is None and not (maison / "flamou.desktop").exists()


@LINUX
def test_question_de_l_icone(bureau_linux, g, monkeypatch):
    from types import SimpleNamespace

    from guilde import bienvenue
    assert "raccourci" not in bienvenue.etapes_ici(g)                  # pas un paquet installé
    g.mises_a_jour = SimpleNamespace(disponible=True)
    monkeypatch.setenv("GUILDE_APPLICATION", "/usr/lib/flamou/flamou")
    assert "raccourci" in bienvenue.etapes_ici(g)
    f = bureau_linux / "flamou.desktop"
    bienvenue.question(g, "raccourci")
    bienvenue.repondre(g, "raccourci", {"passer": True})
    assert not f.exists()                                             # rien sans un oui
    bienvenue.repondre(g, "raccourci", {"choix": "oui"})
    assert "/usr/lib/flamou/flamou" in f.read_text(encoding="utf-8")
    bienvenue.repondre(g, "raccourci", {"choix": "non"})
    assert not f.exists()


# --- désinstallation -------------------------------------------------------------------------------

@pytest.fixture
def installee(maison, monkeypatch):
    """Une installation qui a créé ses données, à côté de fichiers qui ne sont pas à elle."""
    monkeypatch.setattr(application, "paquet", lambda: {"genre": "appimage", "version": "1.0"})
    p = systeme.dossier_programme()
    desinstallation.retenir(p / "donnees")
    from guilde.app import initialiser, ouvrir
    from guilde.config import Config
    g = ouvrir(Config(donnees=p / "donnees", url_llm="http://127.0.0.1:9"))
    initialiser(g)
    g.fermer()
    (p / "modeles").mkdir()
    (p / "modeles" / "m.gguf").write_text("x")
    (p / "a-moi.txt").write_text("posé ici par quelqu'un d'autre")
    (systeme.dossier_reglages() / "a-moi").write_text("x")
    systeme.regler_demarrage("/x")
    return p


def test_desinstaller_garde_les_donnees(installee, maison):
    r = desinstallation.desinstaller()
    assert r == {"gardees": [str(installee / "donnees")], "effacees": []}
    assert (installee / "donnees/guilde.sqlite").exists() and (installee / "modeles/m.gguf").exists()
    assert not systeme.demarre_avec_le_pc()


def test_desinstaller_avec_les_donnees(installee, maison, monkeypatch):
    from guilde import trousseau
    coffre = trousseau.TrousseauMemoire()
    coffre.mettre("gmail:motdepasse", "x")
    monkeypatch.setattr(trousseau, "ouvrir_trousseau", lambda espace: coffre)
    r = desinstallation.desinstaller(tout=True)
    assert r["effacees"] == [str(installee / "donnees")] and not r["gardees"]
    assert sorted(x.name for x in installee.iterdir()) == ["a-moi.txt", *(["reglages"] if systeme.WINDOWS else [])]     # rien que ce qui est à nous
    assert [x.name for x in systeme.dossier_reglages().iterdir()] == ["a-moi"]
    assert coffre.lister() == []


def test_des_donnees_deja_la_ne_sont_jamais_effacees(installee, maison, tmp_path):
    """Une Guilde installée autrement sur ce PC : l'application l'a ouverte, elle ne l'a pas créée."""
    avant = tmp_path / "ancienne" / "donnees"
    avant.mkdir(parents=True)
    (avant / "guilde.sqlite").write_bytes((installee / "donnees/guilde.sqlite").read_bytes())
    desinstallation.retenir(avant)
    desinstallation.desinstaller(tout=True)
    assert (avant / "guilde.sqlite").exists()


def test_les_depots_de_l_utilisateur_restent(installee, maison):
    depot, copie = maison / "site", installee / "donnees/copies/site-tache-1"
    git = lambda *a: subprocess.run(["git", "-C", str(depot), "-c", "user.name=x", "-c", "user.email=x@x", *a], check=True,
                                    capture_output=True, text=True).stdout
    depot.mkdir()
    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "un")
    git("worktree", "add", "-q", "-b", "guilde/tache-1", str(copie))
    desinstallation.desinstaller(tout=True)
    assert len(git("worktree", "list").splitlines()) == 1 and "guilde/tache-1" in git("branch")


def test_refus_si_flamou_tourne_ou_n_est_pas_un_paquet(installee, monkeypatch):
    monkeypatch.setattr(application, "arreter_l_autre", lambda d: False)
    with pytest.raises(ValueError, match="tourne encore"):
        desinstallation.desinstaller(tout=True)
    monkeypatch.setattr(application, "paquet", dict)
    with pytest.raises(ValueError, match="installateur"):
        desinstallation.desinstaller(tout=True)
    assert (installee / "donnees/guilde.sqlite").exists()


@LINUX
def test_desinstaller_depuis_l_interface(maison, bureau, tmp_path):
    """L'AppImage de bout en bout, avec une copie du programme : l'application s'arrête, puis retire tout ce qu'elle a créé."""
    import shutil
    prog = tmp_path / "programme"
    shutil.copytree(RACINE / "guilde", prog / "guilde", ignore=shutil.ignore_patterns("__pycache__"))
    (prog / "paquet.json").write_text('{"genre": "appimage", "version": "1.0"}')
    image = tmp_path / "Flamou.AppImage"
    image.write_text("x")
    a = bureau(programme=prog, APPIMAGE=str(image), GUILDE_APPLICATION=str(image))
    c = entrer(a.attendre("pret"))
    assert c.get("/api/application").json()["genre"] == "appimage"
    assert c.post("/api/application/demarrage", json={"actif": True}).json() == {"demarrage": True}
    assert str(systeme.chez_soi()) in (maison / ".config/autostart/flamou.desktop").read_text()
    assert c.post("/api/application/desinstaller", json={"tout": True}).status_code == 400            # pas sans l'avoir écrit
    assert c.post("/api/application/desinstaller", json={"tout": True, "confirmation": "EFFACER"}).json() == {"ok": True}
    assert a.attendre("desinstallee") is True
    assert a.fermer() == 0
    assert not systeme.dossier_programme().exists() and not systeme.dossier_reglages().exists()
    assert not systeme._dans_le_menu()[0].exists() and not systeme.demarre_avec_le_pc() and image.exists()


@LINUX
def test_les_programmes_lances_n_ont_pas_le_canal_de_la_fenetre(bureau, maison, tmp_path):
    """Sous Windows, git héritait de l'entrée de la fenêtre et ne finissait jamais : Flamou ne démarrait pas."""
    import shutil
    (d := tmp_path / "bin").mkdir()
    (d / "git").write_text(f'#!/bin/sh\ncat > /dev/null\necho "je parle trop" >&2\nexec {shutil.which("git")} "$@"\n')
    (d / "git").chmod(0o755)
    b = bureau(PATH=f"{d}:{os.environ['PATH']}")
    assert b.attendre("pret")
    assert b.fermer() == 0


def test_fermer_la_base_attend_la_lecture_en_cours(tmp_path):
    """À l'arrêt, la veille de l'interface lit encore : fermer sous ses pieds ferait tomber Python (erreur de segmentation)."""
    import sqlite3
    import threading
    from guilde.base import Base
    base = Base(tmp_path / "g.sqlite")
    with base._verrou:                        # une lecture en cours
        t = threading.Thread(target=base.fermer)
        t.start()
        t.join(0.3)
        assert t.is_alive() and base.un("SELECT 1 AS n")["n"] == 1
    t.join(5)
    assert not t.is_alive()
    with pytest.raises(sqlite3.ProgrammingError):
        base.un("SELECT 1")
