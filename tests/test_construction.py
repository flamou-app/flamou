"""Ce qui sert à fabriquer les paquets : versions d'accord entre elles, téléchargements fixés, aucun droit de trop."""

import hashlib
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

from guilde.produit import AUTEURS, CODE_SOURCE, LICENCE, PRODUIT

RACINE = Path(__file__).resolve().parent.parent
ICI = RACINE / "construction"


def _projet() -> dict:
    return tomllib.loads((RACINE / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def _liste(nom: str) -> dict:
    lignes = [l for l in (ICI / f"bibliotheques-{nom}.txt").read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")]
    out = {}
    for l in lignes:
        assert (m := re.fullmatch(r"([a-z0-9-]+)==([\w.]+) --hash=sha256:[0-9a-f]{64}", l)), l
        out[m[1]] = m[2]
    return out


def test_une_seule_version():
    """Celle de pyproject.toml : la fenêtre ne doit pas en annoncer une autre."""
    cargo = tomllib.loads((RACINE / "bureau" / "Cargo.toml").read_text(encoding="utf-8"))
    assert cargo["package"]["version"] == _projet()["version"]
    assert "version" not in json.loads((RACINE / "bureau" / "tauri.conf.json").read_text(encoding="utf-8"))


def test_le_nom_du_produit_est_le_meme_partout():
    assert json.loads((RACINE / "bureau" / "tauri.conf.json").read_text(encoding="utf-8"))["productName"] == PRODUIT
    assert tomllib.loads((RACINE / "bureau" / "Cargo.toml").read_text(encoding="utf-8"))["package"]["name"] == PRODUIT.lower()
    assert f'"$ici/{PRODUIT.lower()}"' in (ICI / "AppRun").read_text(encoding="utf-8")
    assert f"$nom = '{PRODUIT}'" in (ICI / "essayer-windows.ps1").read_text(encoding="utf-8")
    assert PRODUIT not in re.sub(r";.*", "", (ICI / "installateur.nsi").read_text(encoding="utf-8"))      # il le reçoit


def test_chaque_telechargement_a_son_empreinte():
    d = json.loads((ICI / "composants.json").read_text(encoding="utf-8"))
    for nom, c in {**d["embarques"], **d["outils"]}.items():
        assert re.fullmatch(r"[0-9a-f]{64}", c["sha256"]) and c["taille"] > 0 and c["url"].startswith("http"), nom
        assert c["url"].startswith("https://") or nom.startswith("nsis"), nom
    assert all(d["git"] in d["sources"][f"git-{s}"] for s in ("windows", "linux"))          # licence GPL : le code de cette version-là
    assert d["python"] in d["embarques"]["python-windows"]["url"] and d["python"] in d["embarques"]["python-linux"]["url"]


@pytest.mark.parametrize("systeme", ["windows", "linux"])
def test_les_bibliotheques_du_projet_sont_toutes_embarquees(systeme):
    liste = _liste(systeme)
    ailleurs = "linux" if systeme == "windows" else "win32"
    for d in _projet()["dependencies"]:
        nom = re.match(r"[\w-]+", d)[0].lower()
        assert (nom in liste) != (f"sys_platform == '{ailleurs}'" in d), d
    communes = set(_liste("windows")) & set(_liste("linux"))
    assert all(_liste("windows")[n] == _liste("linux")[n] for n in communes)


def test_github_rien_de_flottant_ni_de_trop():
    for f in (RACINE / ".github" / "workflows").glob("*.yml"):
        texte = f.read_text(encoding="utf-8")
        d = yaml.safe_load(texte)
        assert d["permissions"] == {"contents": "read"} and "secrets." not in texte and "pull_request_target" not in texte, f.name
        for j in d["jobs"].values():
            assert "permissions" not in j and j["timeout-minutes"] and "latest" not in j["runs-on"]
            for e in j["steps"]:
                if u := e.get("uses"):
                    assert re.fullmatch(r"actions/[\w-]+@[0-9a-f]{40}", u), u


@pytest.mark.skipif(sys.platform == "win32", reason="les paquets se fabriquent sous Linux")
def test_la_fouille_arrete_un_paquet_bavard(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ICI))
    import construire
    monkeypatch.setattr(construire, "indices_personnels", lambda: [b"camille exemple", b"/home/camille"])
    (tmp_path / "a.bin").write_bytes(b"\0rien ici")
    construire.fouiller(tmp_path)
    (tmp_path / "b.bin").write_bytes(b"\x7fELF /HOME/Camille/projet")
    with pytest.raises(SystemExit, match="b.bin"):
        construire.fouiller(tmp_path)


@pytest.mark.skipif(not (RACINE / ".git").exists(), reason="pas une copie git")
def test_les_paquets_ne_prennent_que_ce_que_git_suit(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ICI))
    import construire
    oubli = RACINE / "guilde" / "oubli-d-essai.txt"
    oubli.write_text("brouillon", encoding="utf-8")
    try:
        construire.guilde(tmp_path)
    finally:
        oubli.unlink()
    assert (tmp_path / "guilde" / "app.py").exists() and (tmp_path / "extension" / "manifest.json").exists()
    assert not (tmp_path / "guilde" / oubli.name).exists()
    suivis = subprocess.run(["git", "-C", str(RACINE), "ls-files", "guilde"], capture_output=True, text=True).stdout.count("\n")
    assert sum(1 for f in (tmp_path / "guilde").rglob("*") if f.is_file()) == suivis


def test_chaque_composant_livre_a_sa_licence():
    """COMPOSANTS.md nomme chaque bibliothèque livrée, et la bonne version de git, dont le code source doit rester trouvable."""
    texte = (RACINE / "COMPOSANTS.md").read_text(encoding="utf-8")
    for nom in {**_liste("windows"), **_liste("linux")}:
        assert re.search(rf"^\| {re.escape(nom)} \| \S", texte, re.M), nom
    assert json.loads((ICI / "composants.json").read_text(encoding="utf-8"))["git"] in texte


def test_la_licence_est_la_meme_partout():
    """Le texte officiel de la GNU AGPL 3.0, sans retouche, et la même mention dans tout ce qui est livré."""
    texte = (RACINE / "LICENSE").read_text(encoding="utf-8")                  # empreinte de https://www.gnu.org/licenses/agpl-3.0.txt
    assert hashlib.sha256(texte.encode()).hexdigest() == "0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0"
    tauri = json.loads((RACINE / "bureau" / "tauri.conf.json").read_text(encoding="utf-8"))["bundle"]
    cargo = tomllib.loads((RACINE / "bureau" / "Cargo.toml").read_text(encoding="utf-8"))["package"]
    assert _projet()["license"] == cargo["license"] == tauri["license"] == LICENCE == "AGPL-3.0-only"
    for f in ("README.md", "README.fr.md", "CONTRIBUER.md", "CONTRIBUTING.md", "COMPOSANTS.md", "extension/popup.html"):
        assert LICENCE in (RACINE / f).read_text(encoding="utf-8"), f
    assert AUTEURS in tauri["copyright"]
    for f in ("README.md", "README.fr.md", "COMPOSANTS.md"):
        assert AUTEURS in (RACINE / f).read_text(encoding="utf-8"), f
    assert AUTEURS.replace(PRODUIT, "{{PRODUIT}}") in (RACINE / "guilde/web/statique/app.js").read_text(encoding="utf-8")
    assert CODE_SOURCE == "" or CODE_SOURCE.startswith("https://")


@pytest.mark.skipif(sys.platform == "win32", reason="les paquets se fabriquent sous Linux")
def test_git_pour_windows_est_livre_sans_gestionnaire_d_identifiants(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ICI))
    import construire

    def deballer(_, vers):
        for f in ("cmd/git.exe", "ucrt64/bin/git-credential-manager.exe", "ucrt64/bin/git-credential-helper-selector.exe", "mingw64/bin/git-credential-manager.exe",
                  "ucrt64/bin/libSkiaSharp.dll", "ucrt64/bin/libHarfBuzzSharp.dll", "ucrt64/bin/av_libglesv2.dll", "ucrt64/bin/msalruntime.dll",
                  "ucrt64/share/doc/git-doc/git-credential-manager.html", "ucrt64/doc/git-credential-manager/LICENSE"):
            (vers / f).parent.mkdir(parents=True, exist_ok=True)
            (vers / f).touch()
        (vers / "etc").mkdir()
        (vers / "etc/gitconfig").write_bytes(b"[core]\n\tautocrlf = true\n[credential]\n\thelper = manager\n[include]\n")
        return vers
    monkeypatch.setattr(construire, "deballer", deballer)
    construire.git_windows(tmp_path)
    assert sorted(f.name for f in tmp_path.rglob("*") if f.is_file()) == ["git.exe", "gitconfig"]
    assert not list(tmp_path.rglob("*credential*")) and not list(tmp_path.rglob("msal*"))
    assert (tmp_path / "git/etc/gitconfig").read_bytes() == b"[core]\n\tautocrlf = true\n[include]\n"
