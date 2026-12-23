"""Visage en 3D avec Google GNM (famille d'outils 3d) : une photo ou une vidéo de visage devient une tête 3D
(.obj et .glb) et ses expressions (68 valeurs OpenXR, en JSON). Tout se passe sur le PC, dans un programme à part
(visage_3d_runner.py, lancé dans son propre environnement Python) : rien ne reste en mémoire quand l'outil ne sert pas.

Rien n'est téléchargé tout seul : l'environnement Python et les modèles (environ 2 Go) sont posés par l'utilisateur,
voir docs/VISAGE-3D.md. Sans eux, l'outil répond ce qu'il manque et ce qu'il faut faire."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

from . import systeme
from .installation import Environnement, Fichier, Manifeste

NOM = "Google GNM (tête humaine en 3D)"
SOURCES = {
    "gnm-v4": "https://huggingface.co/google/gnm-v4",
    "gnm-expression-mapper-v4": "https://huggingface.co/google/gnm-expression-mapper-v4",
    "glr-v4": "https://huggingface.co/google/glr-v4",
    "gmr-v4": "https://huggingface.co/google/gmr-v4",
}
LICENCE = "Apache 2.0 (usage libre, même commercial)"
TAILLE_TEXTE = "environ 2 Go de modèles, plus environ 3 Go pour l'environnement Python"

# Chemins relatifs au dossier des modèles GNM : ce sont ceux des dépôts Hugging Face, téléchargés tels quels.
FICHIERS = {
    "la tête 3D (gnm_head.npz)": "gnm-v4/v4_0/gnm_head.npz",
    "la tête OpenXR (gnm_openxr_head.npz)": "gnm-v4/v4_0/gnm_openxr_head.npz",
    "le repérage du visage (glr_head_small)": "glr-v4/v4_0/tflite/glr_head_small/model.tflite",
    "les réglages du repérage (glr_head_small)": "glr-v4/v4_0/tflite/glr_head_small/metadata.json",
    "le calcul de la tête (gmr_head)": "gmr-v4/v4_0/tflite/gmr_head/model.tflite",
    "les réglages du calcul (gmr_head)": "gmr-v4/v4_0/tflite/gmr_head/metadata.json",
    "les expressions (gnm_head_pca_to_openxr)": "gnm-expression-mapper-v4/v4_0/tflite/gnm_head_pca_to_openxr/model.tflite",
    "les réglages des expressions (gnm_head_pca_to_openxr)": "gnm-expression-mapper-v4/v4_0/tflite/gnm_head_pca_to_openxr/metadata.json",
}
# Les 8 fichiers de modèles de Google, figés à une révision exacte de chaque dépôt Hugging Face (taille et SHA-256 relevés
# sur Hugging Face le 20 décembre 2026) : (dépôt, chemin dans le dépôt, octets, SHA-256).
REVISIONS = {
    "gnm-v4": "e79c193317f634d9d608118cd15035fe7ed69a03",
    "glr-v4": "e7139c988ea7c1c6f0fc481fc0a5d7198f0f217a",
    "gmr-v4": "d035e2875e132e7b82924862c5e05974b041364c",
    "gnm-expression-mapper-v4": "90363294a9c1d3cefc2e983c6ab9e75ae34d178f",
}
MODELES = (
    ("gnm-v4", "v4_0/gnm_head.npz", 53838789, "89bfb586614cf9baf7afbbe552877d6e96ea9d1877117fb8d01ebca0b0a2fc44"),
    ("gnm-v4", "v4_0/gnm_openxr_head.npz", 33613623, "92b12b276fa9612c529ff58ff68847691ba31ec3551f498f8f7e32a5dc544229"),
    ("glr-v4", "v4_0/tflite/glr_head_small/model.tflite", 33359088, "3bc19356b095dd4973e9781c771eb0838787f7dc5c3e1544b56c7670d01cb174"),
    ("glr-v4", "v4_0/tflite/glr_head_small/metadata.json", 74506, "6e3426d4e9d84eeef0fc6fd29b00ed01ce7ea57d7da85e729a00c16bf41102b2"),
    ("gmr-v4", "v4_0/tflite/gmr_head/model.tflite", 1872660656, "6ad55f8ce0404940b7ac1da758ec7a663f7b433de20f6d3146c41506ddf7e877"),
    ("gmr-v4", "v4_0/tflite/gmr_head/metadata.json", 1615, "2f5a27643cbf29a6d534668f2228aa8b86e2d701e61c9c78d19225025dad15e8"),
    ("gnm-expression-mapper-v4", "v4_0/tflite/gnm_head_pca_to_openxr/model.tflite", 2707332, "3ad858ea7c74dc6f01af3a76f442717d99de555d19616254a2271d0b5df97ea1"),
    ("gnm-expression-mapper-v4", "v4_0/tflite/gnm_head_pca_to_openxr/metadata.json", 12159, "d331bceff88edda9d328d1fc5cb475f98cbacd958048ee989dd0df0cfb95f367"),
)
# Le code de Google (dépôt GitHub google/GNM), à un commit précis. GitHub fabrique l'archive à la demande : sa taille est
# indicative et son empreinte n'est pas exigée (le commit dans l'adresse fixe déjà le contenu).
COMMIT_GNM = "90ba15b0d4ab97c32414a363463f66e8e9215b18"
DEPOT_GNM = f"https://github.com/google/GNM/archive/{COMMIT_GNM}.zip"
TAILLE_DEPOT_GNM = 45_328_396
TAILLE_ENV = 3_500_000_000          # l'environnement Python fini (TensorFlow, JAX…) : mesuré à 3,5 Go sous Linux
VERSION_PBS = "20261215"
_PBS = f"https://github.com/astral-sh/python-build-standalone/releases/download/{VERSION_PBS}/cpython-3.12.16+{VERSION_PBS}-"
# Python 3.12 officiel « install_only » (python-build-standalone, Astral), pour les PC qui n'ont pas de Python 3.12 ou 3.13 avec venv.
PYTHON_PORTABLE = (
    ("linux-x64", "x86_64-unknown-linux-gnu", 59846364, "bcf13b51a5db1de95ae4e72498c0d46f14dd79a7fee55b58cb7f4166687b9093"),
    ("linux-arm64", "aarch64-unknown-linux-gnu", 47456695, "71bdb4f0109369e12e46517eaf12b0b665164afa7742845e7bca9344ae66e7ae"),
    ("win32-x64", "x86_64-pc-windows-msvc", 47572318, "b5bd28026facbca690b9bd546d98e638a1fa9351298de0896f0d31073c4e7a81"),
    ("win32-arm64", "aarch64-pc-windows-msvc", 44880407, "a842b95eceea309be6ab2bafc75c53babf777b8a587ea77d972bca227305e64c"),
)
RUNNER = Path(__file__).with_name("visage_3d_runner.py")
PHOTOS = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
VIDEOS = (".mp4", ".mov", ".webm", ".avi", ".mkv", ".ogv")
PREFIXE_RESULTAT = "RESULTAT:"
DELAI = 900     # un premier calcul charge 2 Go de modèles : plusieurs minutes sur un PC sans carte NVIDIA


def _slug(texte: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", texte.strip().lower()).strip("-_")[:48] or "visage"


class Visage3D:
    """Trouve l'environnement et les modèles GNM, lance le calcul, range les fichiers produits."""

    def __init__(self, donnees: Path, ia=None, lancer: Callable = systeme.courir):
        self.donnees = donnees
        self.ia = ia
        self._lancer = lancer
        self._verrou = threading.Lock()      # un seul calcul à la fois : chacun occupe plusieurs Go de mémoire

    # --- ce qui est là --------------------------------------------------------------------------

    def _racine(self) -> Path:
        if self.ia is not None:
            return self.ia.dossier_modeles().parent
        return systeme.dossier_programme()

    def dossier_modeles(self) -> Path:
        if env := os.environ.get("GUILDE_GNM_MODELES", "").strip():
            return Path(env).expanduser()
        return self._racine() / "gnm-modeles"

    def trouver_python(self) -> Path | None:
        rel = Path("Scripts") / "python.exe" if systeme.WINDOWS else Path("bin") / "python"
        candidats = []
        if env := os.environ.get("GUILDE_GNM_VENV", "").strip():
            p = Path(env).expanduser()
            candidats.append(p if p.is_file() else p / rel)
        candidats.append(self._racine() / "gnm-venv" / rel)
        return next((c for c in candidats if c.is_file()), None)

    def manquants(self) -> list[str]:
        """Ce qui manque, en mots simples."""
        dossier = self.dossier_modeles()
        out = [] if self.trouver_python() else ["l'environnement Python de l'outil (Python 3.12 ou 3.13, avec GNM)"]
        out += [f"le modèle pour {nom}" for nom, rel in FICHIERS.items() if not (dossier / rel).is_file()]
        return out

    def etat(self) -> dict:
        manque = self.manquants()
        return {"pret": not manque, "nom": NOM, "licence": LICENCE, "taille": TAILLE_TEXTE, "sources": SOURCES,
                "manque": manque, "dossier_modeles": str(self.dossier_modeles())}

    def verifier(self) -> Path:
        """Le Python de l'outil, ou une erreur qui dit quoi faire."""
        manque = self.manquants()
        if manque:
            raise ValueError(
                "L'outil « visage en 3D » n'est pas encore installé sur ce PC. Il lui manque : " + " ; ".join(manque)
                + f". Il faut {TAILLE_TEXTE} ; rien n'est téléchargé sans ton accord. "
                "Le guide pas à pas est dans docs/VISAGE-3D.md : dis-moi quand c'est fait et je réessaie.")
        return self.trouver_python()

    def manifeste(self) -> Manifeste | None:
        """Ce que Flamou installe tout seul, après l'accord de l'utilisateur (installation.py). Rien si l'utilisateur a placé
        l'environnement ou les modèles lui-même ailleurs (GUILDE_GNM_*) : Flamou ne sait alors pas où les poser."""
        if os.environ.get("GUILDE_GNM_MODELES", "").strip() or os.environ.get("GUILDE_GNM_VENV", "").strip():
            return None
        fichiers = tuple(Fichier(f"https://huggingface.co/google/{d}/resolve/{REVISIONS[d]}/{c}", f"gnm-modeles/{d}/{c}", t, sha)
                         for d, c, t, sha in MODELES)
        depot = Fichier(DEPOT_GNM, "gnm-depot", archive=True, libelle="Code de Google GNM", estimee=TAILLE_DEPOT_GNM)
        portable = tuple((cle, Fichier(f"{_PBS}{nom}-install_only.tar.gz", "python-portable", t, sha, archive=True,
                                       libelle="Python officiel portable")) for cle, nom, t, sha in PYTHON_PORTABLE)
        env = Environnement("gnm-venv", ((3, 12), (3, 13)), ("-e", "{racine}/gnm-depot[predict]"), TAILLE_ENV,
                            essai=("-c", "import gnm, ai_edge_litert, jax, cv2, tensorflow"), portable=portable)
        return Manifeste(
            id="gnm", nom="Transformer un visage en tête 3D", outils=("visage_en_3d",), licence=LICENCE,
            phrase="Transforme une photo ou une vidéo de visage en tête 3D (.glb, .obj) et en expressions, sur ton PC, sans rien envoyer.",
            sources=(*SOURCES.values(), "https://github.com/google/GNM", "https://pypi.org"),
            mentions=("Modèles et code de Google GNM, sous licence Apache 2.0.",
                      "Les paquets Python (TensorFlow, JAX…) sont téléchargés depuis pypi.org."),
            racine=self._racine, fichiers=(*fichiers, depot), environnement=env, pret_externe=lambda: not self.manquants())

    # --- le calcul ------------------------------------------------------------------------------

    def transformer(self, entree: Path, dossier_sortie: Path, nom: str = "", delai: int = DELAI) -> dict:
        ext = entree.suffix.lower()
        if ext not in PHOTOS + VIDEOS:
            raise ValueError(f"Je sais lire les photos ({', '.join(PHOTOS)}) et les vidéos ({', '.join(VIDEOS)}), "
                             f"pas les fichiers « {ext or 'sans extension'} ».")
        with self._verrou:
            py = self.verifier()
            travail = Path(tempfile.mkdtemp(prefix="flamou-gnm-"))
            debut = time.monotonic()
            try:
                env = systeme.env_minimal()
                env.update({"PYTHONUTF8": "1", "CUDA_VISIBLE_DEVICES": "-1", "JAX_PLATFORMS": "cpu",
                            "TF_CPP_MIN_LOG_LEVEL": "3", "GNM_CACHE_DIR": str(travail / "cache")})
                try:
                    r = self._lancer([str(py), str(RUNNER), str(entree), str(travail), str(self.dossier_modeles())],
                                     cwd=str(travail), capture_output=True, text=True, timeout=delai,
                                     env=systeme.env_outil(py, env))
                except subprocess.TimeoutExpired:
                    raise ValueError(f"Le calcul du visage a dépassé {delai // 60} minutes et je l'ai arrêté. Essaie avec "
                                     "une photo plus petite, ou une vidéo plus courte.") from None
                resultat = self._lire_resultat(r)
                return self._ranger(travail, dossier_sortie, nom or entree.stem, resultat, time.monotonic() - debut)
            finally:
                systeme.effacer_dossier(travail, tant_pis=True)

    @staticmethod
    def _lire_resultat(r) -> dict:
        sortie = (r.stdout or "").strip().splitlines()
        err = (r.stderr or "").strip()
        if r.returncode == 3 or "AUCUN_VISAGE" in err:
            raise ValueError("Je ne trouve aucun visage sur cette image. Essaie avec une photo de face, nette et bien "
                             "éclairée, où le visage occupe une bonne partie de l'image.")
        if r.returncode == 4 or "IMAGE_ILLISIBLE" in err:
            raise ValueError("Je n'arrive pas à ouvrir ce fichier : il est abîmé ou ce n'est pas une vraie photo ou vidéo.")
        if r.returncode != 0:
            raise ValueError("Le calcul du visage a échoué (code " + f"{r.returncode}) : " + err[-300:])
        ligne = next((x for x in reversed(sortie) if x.startswith(PREFIXE_RESULTAT)), None)
        if ligne is None:
            raise ValueError("Le calcul du visage s'est terminé sans rien produire.")
        return json.loads(ligne[len(PREFIXE_RESULTAT):])

    @staticmethod
    def _ranger(travail: Path, dossier_sortie: Path, nom: str, resultat: dict, duree: float) -> dict:
        dossier_sortie.mkdir(parents=True, exist_ok=True)
        base = f"{_slug(nom)}-{time.strftime('%Y%m%d-%H%M%S')}"
        fichiers = []
        for ext, suffixe, genre in (("glb", "", "tête 3D (.glb)"), ("obj", "", "tête 3D (.obj)"),
                                    ("json", "-expressions", "expressions (JSON)")):
            source = travail / f"visage.{ext}"
            if not source.is_file():
                raise ValueError(f"Le calcul du visage n'a pas produit le fichier {ext}.")
            cible = dossier_sortie / f"{base}{suffixe}.{ext}"
            shutil.copy2(source, cible)
            fichiers.append({"chemin": str(cible), "format": ext, "contenu": genre})
        return {"fichiers": fichiers, "duree_s": round(duree, 1), **resultat,
                "texture": "aucune : GNM fournit la forme de la tête, pas la peau ni les couleurs"}

