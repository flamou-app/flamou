"""Lecture exacte des images et des pages scannées (OCR) : deux petits modèles PP-OCRv6 installés à la demande.

Pas de serveur : ocr.py est lancé pour une image (0,5 à 3 s) puis se referme, sa mémoire est rendue aussitôt. Il passe par le même
partage de mémoire que les autres petits modèles. Mesuré sur une facture photographiée : 115 nombres justes sur 115 en 2 s ; Qwen4 fait
aussi bien, mais en 39 s, carte occupée. Le modèle de vision reste pour comprendre une image et dire ce qu'elle montre.
"""

import json
import subprocess
import tempfile
import threading
from pathlib import Path

from . import systeme
from .installation import Environnement, Fichier, Manifeste
from .modele_3d import _PBS, PYTHON_PORTABLE
from .service_local import PARTAGE, Partage

HF = "https://huggingface.co/PaddlePaddle/"
LIGNES = f"{HF}PP-OCRv6_small_det_onnx/resolve/28fe5895c24fd108c19eb3e8479f4ab385fbfc62/"
TEXTE = f"{HF}PP-OCRv6_small_rec_onnx/resolve/b8f84f0b80c529de40b4fbb3544b84fa7233a513/"
# Tailles et SHA-256 relevés le 22 décembre 2026.
FICHIERS = (
    Fichier(LIGNES + "inference.onnx", "modeles/lignes/inference.onnx", 9880512, "d73e0058b7a8086bbd57f3d10b8bcd4ff95363f67e06e2762b5e814fe9c9410e",
            libelle="PP-OCRv6 (trouve les lignes)"),
    Fichier(TEXTE + "inference.onnx", "modeles/texte/inference.onnx", 21159378, "5435fd747c9e0efe15a96d0b378d5bd157e9492ed8fd80edf08f30d02fa24634",
            libelle="PP-OCRv6 (lit les lignes)"),
    Fichier(TEXTE + "inference.yml", "modeles/texte/inference.yml", 150579, "ab078671bb49f06228eadccd34f1bb501e157f7a047095ffb943ba81512c77d1",
            libelle="PP-OCRv6 (alphabet)"),
)
# Sans leurs dépendances : elles ne servent qu'à convertir des modèles.
PAQUETS = ("--no-deps", "--only-binary", ":all:", "onnxruntime==1.32.0", "numpy==2.5.5", "pillow==12.1.1")
TAILLE_ENV = 170_000_000
MEMOIRE = 900 << 20              # mesuré au plus fort : 474 Mo sur une page A4, 840 Mo sur une photo de 49 mégapixels


class Lecture:
    nom = "la lecture exacte des images"

    def __init__(self, partage: Partage = PARTAGE):
        self._partage, self._verrou = partage, threading.Lock()
        self.commande = lambda: [str(self._python()), "-I", "-X", "utf8", str(Path(__file__).with_name("ocr.py")), str(self.racine() / "modeles")]

    def racine(self) -> Path:
        return systeme.dossier_programme() / "lecture"

    def _python(self) -> Path:
        return self.racine() / "lecture-venv" / ("Scripts/python.exe" if systeme.WINDOWS else "bin/python")

    def memoire(self) -> int:
        return MEMOIRE

    def pret(self) -> bool:
        return self._python().is_file() and all((self.racine() / f.chemin).is_file() for f in FICHIERS)

    def manifeste(self) -> Manifeste:
        portable = tuple((cle, Fichier(f"{_PBS}{nom}-install_only.tar.gz", "python-portable", t, sha, archive=True, libelle="Python officiel portable"))
                         for cle, nom, t, sha in PYTHON_PORTABLE)
        return Manifeste(
            id="lecture", nom="Lecture exacte des images et des scans", outils=(), licence="Apache 2.0 (PP-OCRv6) ; MIT, BSD (onnxruntime, numpy, pillow)",
            phrase="Recopie en quelques secondes le texte d'un ticket, d'une facture ou d'une page scannée, sur ton PC.",
            sources=("https://huggingface.co/PaddlePaddle", "https://pypi.org"),
            mentions=("PP-OCRv6 (PaddlePaddle) est sous licence Apache 2.0.",),
            plateformes=("linux-x64", "win32-x64"), racine=self.racine, fichiers=FICHIERS,
            environnement=Environnement("lecture-venv", ((3, 12), (3, 13), (3, 14)), PAQUETS, TAILLE_ENV, essai=("-c", "import onnxruntime, numpy, PIL.Image"), portable=portable))

    def images(self, fichiers: list[Path]) -> list[dict]:
        """Les lignes de chaque image, de haut en bas : [{"lignes": […], "douteuses": […]}]."""
        with self._verrou:               # une lecture à la fois : chacune prend déjà quatre cœurs
            self._partage.reserver(self)
            try:
                r = systeme.courir([*self.commande(), *map(str, fichiers)], capture_output=True, timeout=60 + 30 * len(fichiers), env=systeme.env_minimal())
            except subprocess.TimeoutExpired:
                raise ValueError("cette image est trop longue à lire (énorme ou piégée)") from None
        if r.returncode != 0:
            raise ValueError("cette image n'a pas pu être lue (abîmée, ou format inconnu)")
        return [json.loads(l) for l in r.stdout.decode("utf-8").splitlines() if l.strip()]

    def octets(self, image: bytes) -> dict:
        with tempfile.TemporaryDirectory(prefix="lecture-") as d:
            f = Path(d) / "image"
            f.write_bytes(image)
            return self.images([f])[0]
