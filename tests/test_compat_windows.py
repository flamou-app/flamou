"""Compatibilité Windows des nouveautés de main : outil 3D local Dust 9B (Sand3D) et téléphone Android.

Windows est simulé sous Linux (systeme.WINDOWS, dossiers Program Files) : ces tests vérifient nos choix de chemins et de
commandes, pas Windows lui-même.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from guilde import modele_3d, systeme, telephone_appairage as ta
from guilde.modele_3d import FICHIER_GGUF, Modele3D
from guilde.telephone import Telephone


@pytest.fixture
def windows(monkeypatch, tmp_path):
    monkeypatch.setattr(systeme, "WINDOWS", True)
    monkeypatch.delenv("GUILDE_SAND3D_VENV", raising=False)
    monkeypatch.delenv("GUILDE_DOSSIER_MODELES", raising=False)
    local = tmp_path / "Users" / "lea" / "AppData" / "Local"
    monkeypatch.setattr(systeme, "dossier_programme", lambda: local / "Guilde")
    return local


def _fichier(p: Path) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")
    return p


class FauxLancement:
    """Remplace systeme.courir : note les commandes et répond selon le programme."""

    def __init__(self, versions: dict[str, str] | None = None):
        self.commandes: list[list[str]] = []
        self.envs: list[dict] = []
        self.versions = versions or {}

    def __call__(self, cmd, **options):
        cmd = [str(c) for c in cmd]
        self.commandes.append(cmd)
        self.envs.append(options.get("env") or {})
        code, sortie = 0, ""
        if "-c" in cmd:
            version = self.versions.get(" ".join(cmd[: cmd.index("-c")]))
            code, sortie = (0, version) if version else (1, "")
        elif "-m" in cmd and "venv" in cmd:
            _fichier(_python_venv_simule(Path(cmd[-1])))
        return subprocess.CompletedProcess(cmd, code, sortie, "")


def _python_venv_simule(venv: Path) -> Path:
    return venv / "Scripts" / "python.exe" if systeme.WINDOWS else venv / "bin" / "python"


# --- outil 3D : chemins Windows -----------------------------------------------------------------------------


def test_python_sand3d_windows_dans_scripts(windows, tmp_path):
    m = Modele3D(tmp_path / "donnees")
    venv = windows / "Guilde" / "sand3d-venv"
    py = _fichier(venv / "Scripts" / "python.exe")
    assert m.trouver_python_sand3d() == py

    autre = tmp_path / "ailleurs" / "sand3d"
    py2 = _fichier(autre / "Scripts" / "python.exe")
    m._ecrire({"venv_sand3d": str(autre)})
    assert m.trouver_python_sand3d() == py2


def test_llama_server_windows_exe(windows, tmp_path):
    m = Modele3D(tmp_path / "donnees")
    exe = _fichier(windows / "Guilde" / "bin" / "llama-server.exe")
    assert m.trouver_llama_server() == exe
    exe.unlink()
    exe2 = _fichier(windows / "Guilde" / "llama-b12992" / "llama-server.exe")
    assert m.trouver_llama_server() == exe2


def test_script_sand3d_sans_chemin_windows_injecte(tmp_path):
    """Le script du modèle tourne dans un dossier isolé et écrit un nom relatif : aucun chemin C:\\... n'est injecté."""
    faux = FauxLancement()
    m = Modele3D(tmp_path / "donnees", lancer=faux)
    py = _fichier(tmp_path / "venv" / "Scripts" / "python.exe")
    m._ecrire({"venv_sand3d": str(py)})
    code = 'import sand3d\nsand3d.export(sand3d.box("cube", 1, 1, 1), "modele.glb")\n'
    vus = {}

    def lancer(cmd, **options):
        travail = Path(options["cwd"])
        vus["script"] = (travail / "generer.py").read_text(encoding="utf-8")
        vus["env"] = options["env"]
        (travail / "modele.glb").write_bytes(b"glTF" + b"\0" * 8)
        return faux(cmd, **options)

    m._lancer = lancer
    sortie = tmp_path / "Users" / "Léa Dupré" / "Documents" / "piece.glb"
    res = m.executer_sand3d(code, sortie)
    assert Path(res["fichier_3d"]).read_bytes()[:4] == b"glTF"
    assert vus["script"] == code
    assert "\\" not in vus["env"]["SAND3D_SORTIE"] and vus["env"]["SAND3D_SORTIE"] == "piece.glb"
    assert vus["env"]["PYTHONUTF8"] == "1"


def test_lanceur_py_windows_interroge(windows, tmp_path, monkeypatch):
    lanceur = _fichier(windows / "py.exe")
    monkeypatch.setattr(systeme, "programme", lambda *noms: str(lanceur) if "py" in noms else None)
    monkeypatch.setenv("LOCALAPPDATA", str(windows))
    cands = modele_3d._candidats_python()
    assert [str(lanceur), "-3.11"] in cands and [str(lanceur), "-3.13"] in cands


# --- téléphone : Tailscale et réglages ----------------------------------------------------------------------


def test_tailscale_windows_dans_program_files(monkeypatch, tmp_path):
    monkeypatch.setattr(systeme, "WINDOWS", True)
    monkeypatch.delenv("GUILDE_TAILSCALE", raising=False)
    monkeypatch.setattr(systeme, "programme", lambda *noms: None)
    pf = tmp_path / "Program Files"
    exe = _fichier(pf / "Tailscale" / "tailscale.exe")
    monkeypatch.setenv("ProgramFiles", str(pf))
    monkeypatch.delenv("ProgramW6432", raising=False)
    assert ta.programme_tailscale() == str(exe)

    vus = []

    def courir(cmd, **options):
        vus.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "100.64.0.9\n", "")

    monkeypatch.setattr(systeme, "courir", courir)
    assert ta.ip_tailscale_pc() == "100.64.0.9"
    assert vus == [[str(exe), "ip", "-4"]]


def test_tailscale_absent_rend_none(monkeypatch, tmp_path):
    monkeypatch.delenv("GUILDE_TAILSCALE", raising=False)
    monkeypatch.setattr(systeme, "programme", lambda *noms: None)
    monkeypatch.setattr(systeme, "WINDOWS", False)
    monkeypatch.setattr(systeme, "courir", lambda *a, **k: pytest.fail("ne doit pas lancer tailscale"))
    assert ta.programme_tailscale() is None
    assert ta.ip_tailscale_pc() is None


def test_reglages_telephone_ecrits_par_remplacer(monkeypatch, tmp_path):
    appels = []
    vrai = systeme.remplacer

    def remplacer(source, cible):
        appels.append((Path(source).name, Path(cible).name))
        return vrai(source, cible)

    monkeypatch.setattr(systeme, "remplacer", remplacer)
    t = Telephone(tmp_path)
    t.regler_reseau("tailscale")
    assert ("telephone.yaml.tmp", "telephone.yaml") in appels
    assert t.reseau_config() == "tailscale"


def test_ip_locale_par_socket_sans_commande_linux():
    ip = ta.ip_locale_pc()
    assert ip is None or ta.est_ip_locale(ip)
