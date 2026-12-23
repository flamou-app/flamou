"""Atelier 3D Forge : détection locale et manifeste téléchargeable (backend Python + interface web).

Forge est l'atelier local de modélisation et d'impression 3D qui se relie automatiquement à Flamou
via son annonce (docs/LIAISON-FORGE.md). Ce module déclare son manifeste dans le catalogue d'outils
installables :
- si Forge est déjà présent sur ce PC (annonce liaison.json valide ou dossier installé), il apparaît
  immédiatement comme prêt sans rien retélécharger ;
- sinon, il propose le téléchargement léger (backend Python + interface web, sans binaire Tauri)
  depuis une archive de release GitHub (surchargeable par GUILDE_FORGE_ARCHIVE_URL).
"""

import os
from pathlib import Path
from typing import Callable

from . import systeme
from .installation import HOTES, Environnement, Fichier, Manifeste, _hote_autorise
from .modele_3d import PYTHON_PORTABLE, _PBS

ID = "forge"
NOM = "Atelier 3D Forge"
LICENCE = "Licence Forge (logiciel local)"
PORT_DEFAUT = 8765
# URL de la release GitHub (archive .tar.gz contenant backend/ et dist/). Vide tant que la release publique n'est pas publiée.
SOURCE_ARCHIVE_URL = ""
SOURCE_DEPOT_URL = "https://github.com"
TAILLE_ARCHIVE = 6_000_000       # estimation : backend Python + adaptateurs + interface web compilée (dist/)
TAILLE_ENV = 700_000_000         # estimation : environnement Python avec FastAPI, uvicorn, trimesh, mcp
VERSIONS_PYTHON = ((3, 12), (3, 13), (3, 14))


class ForgeOutil:
    """Détecte Forge sur ce PC, expose son manifeste d'installation légère et sait le démarrer."""

    def __init__(self, donnees: Path, ia=None, demarrer: Callable = systeme.demarrer):
        self.donnees = donnees
        self.ia = ia
        self._demarrer = demarrer
        self._proc = None

    def _racine(self) -> Path:
        base = self.ia.dossier_modeles().parent if self.ia is not None else systeme.dossier_programme()
        return base / "forge"

    def archive_url(self) -> str:
        return os.environ.get("GUILDE_FORGE_ARCHIVE_URL", "").strip() or SOURCE_ARCHIVE_URL

    def archive_sha256(self) -> str:
        return os.environ.get("GUILDE_FORGE_ARCHIVE_SHA256", "").strip()

    def python_local(self) -> Path | None:
        rel = Path("Scripts") / "python.exe" if systeme.WINDOWS else Path("bin") / "python"
        p = self._racine() / "forge-venv" / rel
        return p if p.is_file() else None

    def dossier_backend(self) -> Path:
        return self._racine() / "forge-app" / "backend"

    def est_installe_localement(self) -> bool:
        return self.python_local() is not None and (self.dossier_backend() / "forge_backend").is_dir()

    def pret_externe(self) -> bool:
        """Vrai si Forge est déjà annoncé sur ce PC (liaison.json valide) ou installé dans notre dossier."""
        from .web import liaison
        return liaison.lire_annonce_forge() is not None or self.est_installe_localement()

    def prerequis(self) -> str:
        """Vérifie qu'une archive GitHub valide est configurée avant de proposer le téléchargement."""
        if self.pret_externe():
            return ""
        url = self.archive_url()
        if not url:
            return ("la release publique de Forge n'est pas encore configurée "
                    "(définis GUILDE_FORGE_ARCHIVE_URL avec l'URL de l'archive GitHub .tar.gz)")
        if not _hote_autorise(url, HOTES):
            return "l'adresse de l'archive Forge doit provenir d'un hôte autorisé (GitHub)"
        return ""

    def manifeste(self) -> Manifeste:
        url = self.archive_url()
        portable = tuple((cle, Fichier(f"{_PBS}{nom}-install_only.tar.gz", "python-portable", t, sha, archive=True,
                                       libelle="Python officiel portable")) for cle, nom, t, sha in PYTHON_PORTABLE)
        fichiers = (Fichier(url, "forge-app", sha256=self.archive_sha256(), archive=True,
                            libelle="Atelier 3D Forge (backend + interface web)", estimee=TAILLE_ARCHIVE),) if url else ()
        env = Environnement("forge-venv", VERSIONS_PYTHON, ("-r", "{racine}/forge-app/backend/requirements.txt"),
                            TAILLE_ENV, essai=("-c", "import fastapi, uvicorn, trimesh, mcp"), portable=portable)
        sources = (url, "https://pypi.org") if url else (SOURCE_DEPOT_URL, "https://pypi.org")
        return Manifeste(
            id=ID, nom=NOM,
            phrase="Installe l'atelier local de modélisation et d'impression 3D Forge (backend Python + interface web), relié aux agents 3D.",
            outils=(), licence=LICENCE, sources=sources, racine=self._racine,
            fichiers=fichiers, environnement=env,
            mentions=("Format léger : serveur Python et interface web locale (sans empaquetage de bureau).",),
            pret_externe=self.pret_externe, prerequis=self.prerequis,
        )

    def demarrer(self, port: int = PORT_DEFAUT):
        """Démarre Forge installé localement (sans rien lancer si Forge n'est pas présent dans ce dossier)."""
        py = self.python_local()
        backend = self.dossier_backend()
        if py is None or not (backend / "forge_backend").is_dir():
            raise ValueError("Forge n'est pas installé dans le dossier des outils locaux")
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        env = {**systeme.env_minimal(), "PYTHONPATH": str(backend)}
        journal = self.donnees / "forge-serveur.log"
        self._proc = self._demarrer([str(py), "-m", "forge_backend", "--port", str(port)], backend, journal, env=env)
        return self._proc

    def arreter(self) -> None:
        if self._proc is not None:
            systeme.arreter(self._proc)
            self._proc = None
