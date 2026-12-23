"""Une Guilde vierge ne contient rien de son auteur : ni prénom, ni chemin, ni matériel. Le dépôt public non plus."""

import json
import re
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).parent.parent
PRIVE = RACINE / "publication" / "prive.json"        # seulement dans le dépôt privé de l'auteur

sys.path.insert(0, str(RACINE / "construction"))
import controle                                      # noqa: E402

MOTS = json.loads(PRIVE.read_text(encoding="utf-8"))["mots"] if PRIVE.exists() else []
INTERDITS = re.compile("|".join([r"/home/", r"\bRTX\b", "Europe/Paris", "~/Desktop", *MOTS]), re.I)


def test_rien_de_personnel_dans_le_programme():
    """Ce qui est livré ne contient ni prénom, ni chemin, ni matériel de l'auteur."""
    permis = {"migrations.py": "ANCIEN_AUTEUR", "outils.py": "ANCIENS_NOMS"}
    trouves = []
    for dossier in ("guilde", "extension", "deploiement"):
        for f in sorted((RACINE / dossier).rglob("*")):
            if f.suffix in (".py", ".js", ".html", ".css", ".json", ".yaml", ".md", ".sh", ".service", ".webmanifest"):
                for n, l in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                    if INTERDITS.search(l) and permis.get(f.name, "\0") not in l:
                        trouves.append(f"{f.relative_to(RACINE)}:{n} {l.strip()[:120]}")
    assert not trouves, "\n".join(trouves)


@pytest.mark.skipif(PRIVE.exists(), reason="le dépôt privé garde des documents de travail ; tests/test_publication.py contrôle ce qui en sort")
def test_rien_de_prive_dans_le_depot():
    """Tout le dépôt, archives et images comprises. Sans les noms de ce PC : ils pourraient être ceux d'un exemple."""
    assert controle.controler(RACINE, indices={}) == []


def png(*blocs: tuple[bytes, bytes]) -> bytes:
    return b"\x89PNG\r\n\x1a\n" + b"".join(len(d).to_bytes(4, "big") + g + d + b"\0\0\0\0" for g, d in (*blocs, (b"IEND", b"")))


def test_le_controle_trouve_ce_qui_est_prive():
    import io
    import zipfile
    import zlib
    arobase, barre = "@", "/"                        # écrits en morceaux : ce fichier est contrôlé lui aussi
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as a:
        a.writestr(".git/objects/ab/cd", zlib.compress(b"commit\0author Dominique Martin"))
    mauvais = {
        "adresse mail": f"écrire à jean.dupont{arobase}fournisseur.fr".encode(),
        "dossier personnel": f"{barre}home{barre}jdupont/projet".encode(),
        "jeton": b"ghp" + b"_" + b"a1B2" * 9,
        "clé d'API": b"sk" + b"-ant-" + b"a1B2" * 9,
        "nom Tailscale": b"portable.queue-longue" + b".ts.net",
        "adresse IP privée": b"http://192.168" + b".7.31:8600",
        "mot privé": z.getvalue(),
        "nom du PC": b"TOUR-DE-DOMINIQUE",
        "informations cachées": png((b"tEXt", b"Author\0quelqu'un")),
    }
    for quoi, octets in mauvais.items():
        vus = controle.examiner("f", octets, {"tour-de-dominique": "nom du PC"}, [re.compile(r"dominique martin", re.I)])
        assert any(quoi in v for v in vus), quoi
    bon = f"camille{arobase}exemple.fr {barre}home{barre}camille 192.168.1.20 pc.exemple.ts.net version 5.15.2".encode()
    assert controle.examiner("f", bon, {}, []) == [] and controle.examiner("f", png((b"IDAT", b"x")), {}, []) == []


def test_le_dossier_d_une_personne_est_refuse_pas_celui_de_github(monkeypatch):
    base = "/".join(["", "home", ""])
    for nom, personnel in (("jdupont", True), ("runner", False)):
        monkeypatch.setattr(controle.Path, "home", lambda nom=nom: Path(base + nom))
        assert ("dossier personnel" in controle.de_ce_pc(RACINE).values()) is personnel, nom


def test_une_guilde_vierge_ne_contient_rien_de_personnel(tmp_path, faux):
    """Les fichiers créés au premier lancement, tels qu'un inconnu les découvre."""
    from guilde.app import initialiser, ouvrir
    from guilde.config import Config
    from guilde.fiches import modeles
    g = ouvrir(Config(donnees=tmp_path / "donnees", url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        for m in modeles():
            initialiser(g, m)
        socles = "\n".join(str(g.outils.definitions_pour(a)) for a in g.equipe.agents())
    finally:
        g.fermer()
    textes = {f.relative_to(tmp_path / "donnees").as_posix(): f.read_text(encoding="utf-8") for f in (tmp_path / "donnees").rglob("*")
              if f.suffix in (".yaml", ".md", ".json", ".jsonl") and ".git" not in f.parts and f.name != ".espace.json"}
    assert len(textes) > 12
    for nom, t in {**textes, "outils": socles}.items():
        assert not INTERDITS.search(t), nom
    assert not any(re.search(r"\bforge\b", textes.get(f, ""), re.I) for f in ("outils-mcp.yaml", "projets.yaml"))
