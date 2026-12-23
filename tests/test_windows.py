"""La version Windows de la couche système, simulée sous Linux : de faux msvcrt, winreg et coffre de mots de passe.

Ces tests vérifient nos choix (quel appel, quel nom, quel refus), pas Windows lui-même : docs/ESSAIS-WINDOWS.md dit ce qui a
vraiment tourné là-bas."""

import ast
import base64
import os
import subprocess
import sys
import time
import types
import zipfile
from pathlib import Path

import pytest

from guilde import bac, fiches, galerie, projets, sauvegarde, systeme
from guilde.pieces import nom_sur
from guilde.trousseau import TrousseauSysteme, TrousseauWindows, ouvrir_trousseau

CODE = Path(systeme.__file__).parent
SANS_FENETRE = 0x08000000


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(systeme, "WINDOWS", True)
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", SANS_FENETRE, raising=False)
    monkeypatch.setattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200, raising=False)


# --- programmes --------------------------------------------------------------------------------

def test_tous_les_programmes_passent_par_la_couche_systeme():
    """Un appel direct à subprocess ouvrirait une fenêtre noire sous Windows. Exceptions : l'enclos, qui tourne sous Linux, et le
    banc d'essai, un outil de développement."""
    for f in CODE.rglob("*.py"):
        if f.name in ("systeme.py", "enclos.py", "banc.py"):
            continue
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
                assert (n.value.id, n.attr) not in {("subprocess", "run"), ("subprocess", "Popen"), ("subprocess", "call"),
                                                    ("shutil", "rmtree"), ("os", "replace"), ("os", "kill")}, f"{f.name}:{n.lineno}"


def test_aucune_fenetre_noire_et_tout_en_utf8(windows, monkeypatch):
    vus = []
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: vus.append(k))
    systeme.courir(["git", "status"], capture_output=True, text=True)
    systeme.courir(["git", "cat-file"], capture_output=True)
    assert vus[0] == {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "creationflags": SANS_FENETRE}
    assert "encoding" not in vus[1] and vus[1]["creationflags"] == SANS_FENETRE          # des octets restent des octets


def test_le_moteur_demarre_a_part_et_sans_fenetre(windows, monkeypatch, tmp_path):
    vus = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **k: vus.append(k))
    systeme.demarrer_service(["llama-server.exe"], tmp_path, tmp_path / "journal")
    assert vus[0]["creationflags"] == SANS_FENETRE | 0x200 and not vus[0]["start_new_session"]


def test_arret_de_tout_ce_qu_un_programme_a_lance(windows, monkeypatch):
    vus = []
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: vus.append(cmd))
    systeme.demander_arret(42)
    assert vus == [["taskkill", "/F", "/T", "/PID", "42"]]


def test_se_relancer_attend_le_nouveau(windows, monkeypatch):
    monkeypatch.setattr(subprocess, "call", lambda cmd: (cmd[1:], 3)[1])
    monkeypatch.setattr(os, "execv", lambda *a: pytest.fail("execv ne remplace pas un programme sous Windows"))
    assert systeme.se_relancer(["-m", "guilde", "serveur"]) == 3


# --- bac à sable : jamais de commande sans protection -----------------------------------------------

def test_sans_wsl_une_commande_est_refusee_et_le_reste_marche(g, windows, monkeypatch):
    monkeypatch.setattr(systeme, "programme", lambda *n: "C:\\Windows\\System32\\wsl.exe")       # présent d'office, même sans Linux
    monkeypatch.setattr(systeme, "wsl_installe", lambda: False)
    monkeypatch.setattr(systeme, "courir", lambda *a, **k: pytest.fail("wsl.exe sans distribution propose de s'installer"))
    monkeypatch.setattr(bac, "_essai", None)
    e = bac.etat()
    assert not e["pret"] and "wsl --install" in e["raison"]
    with pytest.raises(ValueError, match="commande pas lancée"):
        bac.lancer(["bash", "-c", "echo non"], "/travail", 5, bac.Acces(), g.cfg.donnees, "majordome")
    with pytest.raises(ValueError, match="Windows"):
        systeme.bash("echo non")                         # « Tout le PC » : pas de chemin détourné
    monkeypatch.setattr(bac, "_essai", None)


def test_wsl_reconnu_a_sa_distribution(windows, monkeypatch):
    cles = {}

    class Cle:
        def __init__(self, chemin): self.chemin = chemin
        def __enter__(self): return self
        def __exit__(self, *a): pass

    def lire(k, nom):
        if (k.chemin, nom) not in cles:
            raise FileNotFoundError
        return cles[k.chemin, nom], 1
    monkeypatch.setitem(sys.modules, "winreg", types.SimpleNamespace(HKEY_CURRENT_USER=1, OpenKey=lambda h, c: Cle(c), QueryValueEx=lire))
    assert not systeme.wsl_installe()
    cles["Software\\Microsoft\\Windows\\CurrentVersion\\Lxss", "DefaultDistribution"] = "{1234}"
    assert systeme.wsl_installe()


# --- fichiers ----------------------------------------------------------------------------------

def test_verrou_une_seule_copie_a_la_fois(windows, monkeypatch, tmp_path):
    pris = set()

    def verrou(fd, mode, n):
        if mode == 1 and "x" in pris:
            raise OSError(36, "pris")
        (pris.add if mode == 1 else pris.discard)("x")
    monkeypatch.setitem(sys.modules, "msvcrt", types.SimpleNamespace(LK_NBLCK=1, LK_UNLCK=0, locking=verrou))
    with open(tmp_path / "v", "a+") as a, open(tmp_path / "v", "a+") as b:
        systeme.verrouiller(a, bloquant=False)
        with pytest.raises(BlockingIOError):
            systeme.verrouiller(b, bloquant=False)
        systeme.deverrouiller(a)
        systeme.verrouiller(b, bloquant=False)


def test_un_fichier_tenu_un_instant_par_un_antivirus(windows, monkeypatch, tmp_path):
    (tmp_path / "a").write_text("neuf")
    vrai, refus = os.replace, [2]

    def capricieux(s, c):
        if refus[0]:
            refus[0] -= 1
            raise PermissionError(13, "utilisé par un autre processus")
        vrai(s, c)
    monkeypatch.setattr(os, "replace", capricieux)
    systeme.remplacer(tmp_path / "a", tmp_path / "b")
    assert (tmp_path / "b").read_text() == "neuf"


def test_effacer_des_fichiers_en_lecture_seule(windows, monkeypatch, tmp_path):
    """Les objets de git : Windows refuse de les effacer tant qu'ils sont en lecture seule."""
    d = tmp_path / "depot"
    d.mkdir()
    (d / "objet").write_text("x")
    (d / "objet").chmod(0o400)
    vrai = os.unlink

    def comme_windows(chemin, *a, **k):
        if not os.stat(chemin, **({"dir_fd": k["dir_fd"]} if k.get("dir_fd") else {})).st_mode & 0o200:
            raise PermissionError(13, "lecture seule", str(chemin))
        vrai(chemin, *a, **k)
    monkeypatch.setattr(os, "unlink", comme_windows)
    systeme.effacer_dossier(d)
    assert not d.exists()


def test_effacer_un_dossier_absent(tmp_path):
    systeme.effacer_dossier(tmp_path / "rien", tant_pis=True)
    with pytest.raises(FileNotFoundError):
        systeme.effacer_dossier(tmp_path / "rien")


def test_dossier_partage_par_une_jonction(windows, monkeypatch, tmp_path):
    vus = []
    monkeypatch.setitem(sys.modules, "_winapi", types.SimpleNamespace(CreateJunction=lambda cible, lien: vus.append((cible, lien))))
    systeme.lier_dossier(tmp_path / "lien", tmp_path / "vrai")
    assert vus == [(str(tmp_path / "vrai"), str(tmp_path / "lien"))]


def test_noms_que_windows_ne_sait_pas_ecrire(g, windows):
    for nom in ("con", "aux", "com1", "nul.txt", "LPT9"):
        assert systeme.nom_reserve(nom), nom
    assert not systeme.nom_reserve("conrad") and not systeme.nom_reserve("auxerre")
    assert nom_sur("aux.txt") == "_aux.txt" and nom_sur("bilan. ") == "bilan"
    with pytest.raises(ValueError):
        fiches.copier_agent(g.cfg.donnees, "majordome", "aux")
    assert galerie._identifiant(g, "Nul") == "agent-nul"
    for mauvais in ("notes:secret", "a?", "fin.", "dossier /x", "prn/x"):
        with pytest.raises(ValueError, match="Windows"):
            systeme.verifier_chemin(mauvais.split("/"))
    systeme.verifier_chemin(["Été 2026", "compte-rendu v2.md"])


def test_les_memes_noms_restent_permis_sous_linux(monkeypatch):
    monkeypatch.setattr(systeme, "WINDOWS", False)
    systeme.verifier_chemin(["notes:secret", "a?"])


def test_sauvegarde_ecrite_en_octets(monkeypatch, g, tmp_path):
    """Sans O_BINARY, Windows changerait les fins de ligne au milieu du zip."""
    vus, vrai = [], os.open
    monkeypatch.setattr(os, "O_BINARY", 1 << 30, raising=False)
    monkeypatch.setattr(os, "open", lambda f, d, *a, **k: (vus.append(d) or vrai(f, d & ~(1 << 30), *a, **k)))
    f = sauvegarde.sauvegarder(g.cfg.donnees, tmp_path / "s.zip")
    assert zipfile.ZipFile(f).testzip() is None and any(d & (1 << 30) for d in vus)


def test_les_noms_de_fichiers_du_programme_marchent_partout():
    racine = CODE.parent
    suivis = subprocess.run(["git", "-C", str(racine), "ls-files", "-z"], capture_output=True, text=True).stdout.split("\0")
    if suivis == [""]:
        pytest.skip("pas un dépôt git")
    vus = {}
    for f in filter(None, suivis):
        assert not any(systeme._INTERDITS.search(m) or systeme.nom_reserve(m) or m.endswith((" ", ".")) for m in f.split("/")), f
        assert vus.setdefault(f.lower(), f) == f, f"{f} et {vus[f.lower()]} : le même fichier sous Windows"


# --- mots de passe -----------------------------------------------------------------------------

class FauxCoffre:
    def __init__(self):
        self.d = {}

    def ecrire(self, nom, octets):
        assert 0 < len(octets) <= 2560, "limite du Gestionnaire d'identification"
        self.d[nom] = octets

    def lire(self, nom):
        return self.d.get(nom)

    def retirer(self, nom):
        return self.d.pop(nom, None) is not None

    def lister(self, prefixe):
        return [n for n in self.d if n.startswith(prefixe)]


def test_trousseau_windows():
    c = FauxCoffre()
    c.d["Autre logiciel"] = b"pas touche"
    t = TrousseauWindows("C:\\Users\\Camille\\donnees", c)
    long = "jeton-é-" * 1500                                  # un jeton de connexion dépasse souvent la limite de Windows
    t.mettre("mcp:notion:jeton", long)
    t.mettre("gmail:motdepasse", "court")
    assert t.lire("mcp:notion:jeton") == long and t.lire("gmail:motdepasse") == "court" and t.lire("absent") is None
    assert t.lister() == ["gmail:motdepasse", "mcp:notion:jeton"]
    assert TrousseauWindows("D:\\essai", c).lister() == []       # une copie ailleurs n'y a pas droit
    avant = len(c.d)
    t.mettre("mcp:notion:jeton", long + "2")
    assert t.lire("mcp:notion:jeton") == long + "2" and len(c.d) == avant           # les anciennes parties sont parties
    t.mettre("mcp:notion:jeton", "x" * 2559)
    t.mettre("mcp:notion:jeton", "")
    assert t.lire("mcp:notion:jeton") == "" and len(c.d) == 3
    assert t.retirer("mcp:notion:jeton") and not t.retirer("mcp:notion:jeton") and t.retirer("gmail:motdepasse")
    assert c.d == {"Autre logiciel": b"pas touche"}
    with pytest.raises(ValueError):
        t.mettre("Mauvais/nom", "x")


def test_une_coupure_laisse_l_ancien_mot_de_passe():
    c = FauxCoffre()
    t = TrousseauWindows("e", c)
    t.mettre("cle", "a" * 6000)
    vrai, reste = c.ecrire, [2]

    def coupe(nom, octets):
        reste[0] -= 1
        if reste[0] < 0:
            raise OSError("coupure")
        vrai(nom, octets)
    c.ecrire = coupe
    with pytest.raises(OSError):
        t.mettre("cle", "b" * 6000)
    assert t.lire("cle") == "a" * 6000


def test_choix_du_trousseau(monkeypatch):
    monkeypatch.delenv("GUILDE_TROUSSEAU")
    monkeypatch.setattr(systeme, "WINDOWS", False)
    assert isinstance(ouvrir_trousseau("e"), TrousseauSysteme)
    monkeypatch.setattr(systeme, "WINDOWS", True)
    monkeypatch.setattr("guilde.trousseau.CoffreWindows", FauxCoffre)
    assert isinstance(ouvrir_trousseau("e"), TrousseauWindows)


# --- « Tout le PC » : PowerShell ------------------------------------------------------------------

def test_powershell_encode_et_lit_ses_erreurs():
    cmd = systeme.powershell("Write-Output 'Été'")
    assert cmd[0] == "powershell.exe" and "-NonInteractive" in cmd and cmd[-2] == "-EncodedCommand"
    assert "Write-Output 'Été'" in base64.b64decode(cmd[-1]).decode("utf-16-le")
    with pytest.raises(ValueError):
        systeme.powershell("x" * (systeme.MAX_POWERSHELL + 1))
    clixml = ('brut\r\n#< CLIXML\r\n<Objs Version="1.1.0.1"><S S="Error">Get-Item : introuvable &amp; perdu_x000D__x000A_</S>'
              '<Obj S="progress" RefId="0"><TN RefId="0"><T>x</T></TN></Obj></Objs>')
    assert systeme.texte_powershell(clixml) == "brut\nGet-Item : introuvable & perdu\n"
    assert systeme.texte_powershell("rien\n") == "rien\n"


def test_tout_le_pc_sous_windows_passe_par_powershell(windows, tmp_path, monkeypatch):
    vus = []
    monkeypatch.setenv("GUILDE_CLE_SECRETE", "SECRET-123")
    monkeypatch.setattr(systeme, "lancer", lambda cmd, d, delai, env: vus.append((cmd, env)) or
                        (1, "", '#< CLIXML\r\n<Objs><S S="Error">Stop-Service : Accès refusé_x000D__x000A_</S></Objs>'))
    r = projets.executer_sur_le_pc("Stop-Service Spooler", tmp_path, 10)
    assert vus[0][0][0] == "powershell.exe" and r["code"] == 1 and "Accès refusé" in r["sortie"] and "CLIXML" not in r["sortie"]
    assert "fenêtre" in r["aide"] and "RunAs" in r["aide"]
    assert "GUILDE_CLE_SECRETE" not in vus[0][1] and vus[0][1]["GH_TOKEN"] == "aucun-compte-pour-les-agents"
    assert "Tout le PC" in bac.refus_sans_bac("pas de WSL")


@pytest.mark.skipif(not systeme.WINDOWS, reason="seulement sous un vrai Windows")
def test_powershell_pour_de_vrai(tmp_path, monkeypatch):
    monkeypatch.setenv("GUILDE_CLE_SECRETE", "SECRET-123")
    r = projets.executer_sur_le_pc("Write-Output 'Été'; (Get-ChildItem env:).Name -join ','; $env:GUILDE_CLE_SECRETE; Get-Item C:\\nexiste\\pas", tmp_path, 60)
    assert r["code"] == 1 and "Été" in r["sortie"] and "nexiste" in r["sortie"], r
    assert "CLIXML" not in r["sortie"] and "SECRET-123" not in r["sortie"]
    assert projets.executer_sur_le_pc("cmd /c exit 7", tmp_path, 60)["code"] == 7
    assert projets.executer_sur_le_pc("Write-Output ok", tmp_path, 60)["code"] == 0
    f = tmp_path / "pid"
    r = projets.executer_sur_le_pc(f"$p = Start-Process ping -ArgumentList '-n','120','127.0.0.1' -PassThru -WindowStyle Hidden; "
                                   f"$p.Id | Out-File -Encoding ascii '{f}'; Start-Sleep 60", tmp_path, 25)
    assert r["code"] is None
    time.sleep(2)
    assert systeme.nom_du_processus(int(f.read_text().strip())) is None          # rien ne survit au délai


def test_installer_le_bac_a_sable_depuis_flamou(windows, monkeypatch, tmp_path):
    """WSL par la fenêtre d'autorisation de Windows ; bubblewrap dans une fenêtre visible. Jamais en cachette."""
    vus = []
    monkeypatch.setattr(systeme, "en_administrateur", lambda p, a: vus.append(("admin", p, a)) or True)
    monkeypatch.setattr(systeme, "dans_une_fenetre", lambda p, a: vus.append(("fenetre", p, a)))
    assert "redémarre" in bac.installer("wsl") and "Termine" in bac.installer("bubblewrap")
    assert vus[0] == ("admin", "wsl.exe", "--install -d Ubuntu")
    assert vus[1][:2] == ("fenetre", "wsl.exe") and "apt-get install -y bubblewrap" in vus[1][2]
    with pytest.raises(ValueError):
        bac.installer("autre")
    monkeypatch.setattr(systeme, "en_administrateur", lambda p, a: False)
    with pytest.raises(ValueError, match="refusée"):
        bac.installer("wsl")
    assert "pour toi" in bac.installer("ubuntu") and vus[-1] == ("fenetre", "wsl.exe", "--install -d Ubuntu")
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    for panne, manque in (("wsl", "wsl"), ("absent : bubblewrap", "bubblewrap"), ("bwrap: autre", None)):
        monkeypatch.setattr(bac, "_executer", lambda plan, p=panne: {"panne": p})
        assert bac._essayer()["manque"] == manque
    (tmp_path / "WSL").mkdir()
    (tmp_path / "WSL" / "wsl.exe").write_bytes(b"")
    monkeypatch.setattr(bac, "_executer", lambda plan: {"panne": "wsl"})
    assert bac._essayer()["manque"] == "ubuntu"                  # WSL est là, pas encore son Ubuntu


def test_installer_le_bac_a_sable_pas_sous_linux(monkeypatch):
    monkeypatch.setattr(systeme, "WINDOWS", False)
    with pytest.raises(ValueError, match="apt install"):
        bac.installer("wsl")


def test_pas_de_systemctl_sous_windows(windows, monkeypatch):
    monkeypatch.setattr(systeme, "courir", lambda *a, **k: pytest.fail("systemctl lancé sous Windows"))
    with pytest.raises(ValueError, match="toi-même"):
        systeme.demarrer_service_utilisateur("vision.service")


def test_jamais_cmd_exe_pour_un_texte_d_agent(windows, tmp_path, monkeypatch):
    """Un .cmd fait relire ses arguments par cmd.exe : « & calc » y deviendrait une commande."""
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("lancé"))
    with pytest.raises(ValueError, match="cmd.exe"):
        systeme.courir([str(tmp_path / "claude.cmd"), "-p", "bonjour & calc"])
    npm = tmp_path / "npm"
    (npm / "node_modules" / "@anthropic-ai" / "claude-code").mkdir(parents=True)
    (npm / "node_modules" / "@anthropic-ai" / "claude-code" / "cli.js").write_text("")
    (npm / "node.exe").write_bytes(b"")
    (npm / "claude.cmd").write_text('@ECHO off\r\nGOTO start\r\n:start\r\n"%_prog%"  "%dp0%\\node_modules\\@anthropic-ai\\'
                                    'claude-code\\cli.js" %*\r\n')
    assert systeme.sans_cmd(str(npm / "claude.cmd")) == [str(npm / "node.exe"), str(npm / "node_modules" / "@anthropic-ai" /
                                                                                       "claude-code" / "cli.js")]
    assert systeme.sans_cmd(str(npm / "claude.exe")) == [str(npm / "claude.exe")]
    (npm / "autre.cmd").write_text("@echo off\r\nautre %*\r\n")
    with pytest.raises(ValueError, match=".exe"):
        systeme.sans_cmd(str(npm / "autre.cmd"))
