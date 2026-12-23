"""Modélisation 3D locale avec Dust 9B (Sand3D / Blender) : activation unique par l'utilisateur,
détection des fichiers déjà présents, téléchargement optionnel, bascule VRAM propre et exécution isolée."""

import base64
import mimetypes
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

import httpx
import yaml

from . import systeme
from .fichiers import ecrire_atomique, maintenant

MODELE_ID = "dust-research-v1-9b"
MODELE_NOM = "Dust 9B (Q4_K_M + vision)"
SOURCE_REPO = "mradermacher/dust-research-v1-9b-GGUF"
SOURCE_URL = f"https://huggingface.co/{SOURCE_REPO}"
LICENCE = "CC BY-NC 4.0 (usage non commercial uniquement)"
FICHIER_GGUF = "dust-research-v1-9b.Q4_K_M.gguf"
FICHIER_MMPROJ = "dust-research-v1-9b.mmproj-f16.gguf"
TAILLE_TEXTE = "~6,6 Go (5,69 Go modèle + 0,92 Go vision) + Sand3D/bpy (~403 Mo)"

# Fichiers de Dust, figés à une révision du dépôt Hugging Face (taille et SHA-256 relevés sur Hugging Face le 20 décembre 2026).
REVISION = "6885f8ac7b2f4d889f2f47442df4715b5fba9361"
TAILLE_GGUF, SHA_GGUF = 5690055328, "b69b3945da805363e90b0df1030ec850d04701f5cb879b2d1e08a94addb8dc7c"
TAILLE_MMPROJ, SHA_MMPROJ = 918165984, "d81228189afbbc8771528c7f06208191f9c6b845dbe1058b87ead6fcd780bcb4"
PAQUET_SAND3D = "sand3d==1.7.0"          # la version essayée avec Dust (la suivante, 1.8, n'a pas été essayée)
TAILLE_ENV = 1_000_000_000               # mesuré : 0,9 Go une fois posé (bpy, le moteur de Blender, en fait l'essentiel)
_PBS = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18+20261215-"
# Python 3.13 officiel « install_only » (python-build-standalone, Astral), pour les PC sans Python 3.11 ou 3.13 avec venv.
PYTHON_PORTABLE = (
    ("linux-x64", "x86_64-unknown-linux-gnu", 67613864, "f047c0214cc4e037b2189b0d48be9e499bb51d8342fe981d4584b2e1414f9740"),
    ("win32-x64", "x86_64-pc-windows-msvc", 48533034, "92289fa6f7d1a60d0f2d16518af4e18061a6a2f9408876ff8b74a7c7e87c212b"),
)

FORMATS_AUTORISES = ("glb", "stl", "obj")
PORT_DEFAUT = 8096
DELAI_EXECUTION = 180
DELAI_DEMARRAGE = 120
DELAI_GENERATION = 300

_FENCE = chr(96) * 3
PROMPT_SYSTEME = (
    "Tu es Dust, un modèle spécialisé en modélisation 3D avec la bibliothèque Python sand3d. "
    f"Réponds uniquement avec un script Python complet et autonome dans un bloc {_FENCE}python ... {_FENCE} "
    "qui importe sand3d, construit l'objet demandé en dimensions réalistes et appelle "
    'sand3d.export(root, "modele.{ext}") à la fin.'
)

_BLOC_CODE = re.compile(rf"{_FENCE}(?:python|py)?\s*\n(.*?){_FENCE}", re.DOTALL | re.IGNORECASE)
_PENSEE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def _slug(texte: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", texte.strip().lower()).strip("-_")
    return (s[:48] or "modele-3d")


def extraire_code_sand3d(texte: str) -> str:
    """Extrait le script Python Sand3D de la réponse du modèle."""
    propre = _PENSEE.sub("", str(texte or "")).strip()
    blocs = [m.group(1).strip() for m in _BLOC_CODE.finditer(propre) if m.group(1).strip()]
    if blocs:
        for b in blocs:
            if "sand3d" in b:
                return b
        return max(blocs, key=len)
    if "import sand3d" in propre or "from sand3d" in propre:
        return propre
    raise ValueError("la réponse du modèle ne contient pas de script Python Sand3D exploitable")


def _port_libre(port_prefere: int = PORT_DEFAUT) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        if s.connect_ex(("127.0.0.1", port_prefere)) != 0:
            return port_prefere
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _repond(url: str) -> bool:
    try:
        return httpx.get(f"{url.rstrip('/')}/health", timeout=httpx.Timeout(2.0, connect=0.5)).status_code == 200
    except httpx.HTTPError:
        return False


def _encoder_image(chemin: Path) -> str:
    mime = mimetypes.guess_type(chemin.name)[0] or "image/png"
    b64 = base64.b64encode(chemin.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


# Sand3D 1.7 demande bpy, publié seulement pour Python 3.11 et 3.13 (ni 3.12, ni 3.14 : le Python livré avec Flamou).
VERSIONS_SAND3D = ((3, 11), (3, 13))


def _python_du_venv(venv: Path) -> Path:
    return venv / "Scripts" / "python.exe" if systeme.WINDOWS else venv / "bin" / "python"


def _candidats_python(versions=VERSIONS_SAND3D) -> list[list[str]]:
    """Les Python du PC qui pourraient convenir à Sand3D, sous forme de commandes (le lanceur « py » de Windows compris)."""
    noms = [f"python{v[0]}.{v[1]}" for v in versions]
    out: list[list[str]] = [[sys.executable]]
    for nom in [*noms, "python", "python3"]:
        if trouve := systeme.programme(nom):
            out.append([trouve])
    if systeme.WINDOWS:
        if lanceur := systeme.programme("py"):
            out += [[lanceur, f"-{v[0]}.{v[1]}"] for v in versions]
        dossiers = [Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Programs" / "Python",
                    Path(os.environ.get("ProgramFiles") or "C:/Program Files")]
        for d in dossiers:
            out += [[str(d / f"Python{v[0]}{v[1]}" / "python.exe")] for v in versions]
    racines = [Path(e) for e in (os.environ.get("UV_PYTHON_INSTALL_DIR", "").strip(),) if e]
    if systeme.WINDOWS:
        racines += [Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "uv" / d / "python"
                    for d in ("data", "")]
    else:
        donnees_xdg = os.environ.get("XDG_DATA_HOME", "")
        racines.append((Path(donnees_xdg) if os.path.isabs(donnees_xdg) else Path.home() / ".local" / "share") / "uv" / "python")
    for r in racines:
        if r.is_dir():
            for d in sorted(r.glob("cpython-3.*"), reverse=True):
                out.append([str(d / "python.exe" if systeme.WINDOWS else d / "bin" / "python3")])
    return out


class Modele3D:
    """Gestion de l'outil 3D local Dust 9B : état d'activation, installation, appel local et exécution Sand3D."""

    def __init__(self, donnees: Path, ia=None, lancer=systeme.courir,
                 demarrer=systeme.demarrer_service, http: httpx.Client | None = None,
                 generateur: Callable[[str, str, list[Path]], str] | None = None):
        self.donnees = donnees
        self.fichier = donnees / "outils_3d.yaml"
        self.ia = ia
        self._lancer = lancer
        self._demarrer = demarrer
        self._http = http
        self._generateur = generateur
        self._verrou = threading.RLock()

    # --- état persistant ---------------------------------------------------------------------

    def config(self) -> dict:
        if not self.fichier.exists():
            return {}
        try:
            return dict(yaml.safe_load(self.fichier.read_text(encoding="utf-8")) or {})
        except (OSError, yaml.YAMLError):
            return {}

    def _ecrire(self, c: dict) -> None:
        ecrire_atomique(
            self.fichier,
            "# Outil 3D local Dust 9B (famille d'outils 3d) : voir guilde/modele_3d.py.\n"
            + yaml.safe_dump(c, allow_unicode=True, sort_keys=False),
        )

    def est_active(self) -> bool:
        return bool(self.config().get("active"))

    def desactiver(self) -> None:
        c = self.config()
        c["active"] = False
        self._ecrire(c)

    # --- détection des fichiers --------------------------------------------------------------

    def dossier_modeles(self) -> Path:
        if self.ia is not None:
            return self.ia.dossier_modeles()
        return systeme.dossier_programme() / "modeles"

    def _dossiers_modeles_candidats(self) -> list[Path]:
        bruts = [self.dossier_modeles(), systeme.dossier_programme() / "modeles"]
        if env_mod := os.environ.get("GUILDE_DOSSIER_MODELES", "").strip():
            bruts.insert(0, Path(env_mod).expanduser())
        vus, out = set(), []
        for d in bruts:
            cle = str(d)
            if cle not in vus:
                vus.add(cle)
                out.append(d)
        return out

    def trouver_modele(self) -> Path | None:
        choisi = str(self.config().get("modele") or "").strip()
        if choisi:
            p = Path(choisi).expanduser()
            if p.is_file():
                return p
        for d in self._dossiers_modeles_candidats():
            direct = d / FICHIER_GGUF
            if direct.is_file():
                return direct
            if d.is_dir():
                trouve = next(iter(sorted(d.rglob(FICHIER_GGUF))), None)
                if trouve is not None and trouve.is_file():
                    return trouve
        return None

    def trouver_mmproj(self) -> Path | None:
        choisi = str(self.config().get("mmproj") or "").strip()
        if choisi:
            p = Path(choisi).expanduser()
            if p.is_file():
                return p
        modele = self.trouver_modele()
        if modele is not None:
            voisin = modele.parent / FICHIER_MMPROJ
            if voisin.is_file():
                return voisin
        for d in self._dossiers_modeles_candidats():
            direct = d / FICHIER_MMPROJ
            if direct.is_file():
                return direct
            if d.is_dir():
                trouve = next(iter(sorted(d.rglob(FICHIER_MMPROJ))), None)
                if trouve is not None and trouve.is_file():
                    return trouve
        return None

    def trouver_python_sand3d(self) -> Path | None:
        rel = Path("Scripts") / "python.exe" if systeme.WINDOWS else Path("bin") / "python"
        choisi = str(self.config().get("venv_sand3d") or "").strip()
        candidats = []
        if choisi:
            p = Path(choisi).expanduser()
            candidats.append(p if p.is_file() else p / rel)
        if env_venv := os.environ.get("GUILDE_SAND3D_VENV", "").strip():
            p = Path(env_venv).expanduser()
            candidats.append(p if p.is_file() else p / rel)
        candidats.extend([
            self.dossier_modeles().parent / "sand3d-venv" / rel,
            systeme.dossier_programme() / "sand3d-venv" / rel,
        ])
        for c in candidats:
            if c.is_file():
                return c
        return None

    def trouver_llama_server(self) -> Path | None:
        if self.ia is not None and self.ia.moteur is not None:
            p = self.ia.moteur.programme()
            if p is not None and p.is_file():
                return p
        nom = "llama-server.exe" if systeme.WINDOWS else "llama-server"
        base = self.dossier_modeles().parent
        for c in (base / "bin" / nom,):
            if c.is_file():
                return c
        if base.is_dir():
            for d in sorted(base.glob("llama-*"), reverse=True):
                cand = d / nom
                if cand.is_file():
                    return cand
        ailleurs = systeme.programme("llama-server")
        return Path(ailleurs) if ailleurs else None

    def etat(self) -> dict:
        modele = self.trouver_modele()
        mmproj = self.trouver_mmproj()
        py = self.trouver_python_sand3d()
        return {
            "active": self.est_active(),
            "modele_id": MODELE_ID,
            "modele_nom": MODELE_NOM,
            "source": SOURCE_URL,
            "taille": TAILLE_TEXTE,
            "licence": LICENCE,
            "modele": str(modele) if modele else None,
            "mmproj": str(mmproj) if mmproj else None,
            "python_sand3d": str(py) if py else None,
            "pret_fichiers": bool(modele and py),
        }

    def details_installation(self) -> dict:
        e = self.etat()
        return {
            "genre": "installation_3d",
            "modele": MODELE_NOM,
            "source": SOURCE_URL,
            "taille": TAILLE_TEXTE,
            "licence": LICENCE,
            "deja_presents": bool(e["modele"] and e["mmproj"] and e["python_sand3d"]),
            "modele_present": bool(e["modele"]),
            "mmproj_present": bool(e["mmproj"]),
            "sand3d_present": bool(e["python_sand3d"]),
        }

    # --- installation et activation ----------------------------------------------------------

    def activer(self) -> dict:
        """Active Dust en permanence (accord de l'utilisateur déjà donné). Les fichiers viennent de l'installation à la demande
        (installation.py) ou de l'utilisateur : s'il en manque, on le dit, on ne télécharge rien ici."""
        modele, mmproj, py = self.trouver_modele(), self.trouver_mmproj(), self.trouver_python_sand3d()
        manque = [nom for nom, x in (("le modèle", modele), ("le fichier de vision", mmproj), ("l'environnement Sand3D", py)) if x is None]
        if manque:
            raise ValueError("Dust 9B n'est pas installé : il manque " + ", ".join(manque) + ". L'installation se propose toute seule "
                             "quand un agent demande l'outil.")
        cfg = self.config()
        cfg["active"] = True
        cfg["active_le"] = maintenant()
        cfg["modele_id"] = MODELE_ID
        self._ecrire(cfg)
        return {"ok": True, "active": True, "deja_presents": True, "telecharges": [], "modele": str(modele),
                "mmproj": str(mmproj), "python_sand3d": str(py)}

    def manifeste(self):
        """Ce que Flamou installe tout seul, après l'accord de l'utilisateur (installation.py) : les deux fichiers du modèle
        dans le dossier des modèles, l'environnement Sand3D à côté, puis l'outil est activé."""
        from .installation import Environnement, Fichier, Manifeste      # installation.py importe ce module : pas avant
        dossier = self.dossier_modeles().name
        depot = f"{SOURCE_URL}/resolve/{REVISION}/"
        fichiers = (Fichier(depot + FICHIER_GGUF, f"{dossier}/{FICHIER_GGUF}", TAILLE_GGUF, SHA_GGUF, libelle="Modèle Dust 9B"),
                    Fichier(depot + FICHIER_MMPROJ, f"{dossier}/{FICHIER_MMPROJ}", TAILLE_MMPROJ, SHA_MMPROJ,
                            libelle="Vision de Dust 9B"))
        portable = tuple((cle, Fichier(f"{_PBS}{nom}-install_only.tar.gz", "python-portable", t, sha, archive=True,
                                       libelle="Python officiel portable")) for cle, nom, t, sha in PYTHON_PORTABLE)
        env = Environnement("sand3d-venv", VERSIONS_SAND3D, (PAQUET_SAND3D,), TAILLE_ENV, essai=("-c", "import sand3d"),
                            portable=portable)
        return Manifeste(
            id="dust-3d", nom="Modélisation 3D par code", outils=("modeler_3d_local",), licence=LICENCE,
            phrase="Crée un objet 3D (.glb, .stl, .obj) à partir d'une description, avec l'IA Dust 9B qui tourne sur ton PC.",
            sources=(SOURCE_URL, "https://pypi.org"),
            mentions=("Modèle Dust 9B : licence CC BY-NC 4.0, usage non commercial uniquement.",
                      "Une fois installé, l'outil est activé pour tous les agents de la famille 3D.",
                      "Sand3D et Blender (bpy) sont téléchargés depuis pypi.org."),
            plateformes=("linux-x64", "win32-x64"), racine=lambda: self.dossier_modeles().parent, fichiers=fichiers,
            environnement=env, pret_externe=lambda: bool(self.trouver_modele() and self.trouver_mmproj() and self.trouver_python_sand3d()),
            finaliser=self.activer)

    # --- appel au modèle local Dust ----------------------------------------------------------

    def _appeler_serveur(self, url: str, description: str, format_sortie: str,
                         images: list[Path]) -> str:
        contenu_user: str | list[dict] = description
        if images:
            morceaux: list[dict] = [{"type": "text", "text": description}]
            for img in images:
                morceaux.append({"type": "image_url", "image_url": {"url": _encoder_image(img)}})
            contenu_user = morceaux
        corps = {
            "model": MODELE_ID,
            "messages": [
                {"role": "system", "content": PROMPT_SYSTEME.format(ext=format_sortie)},
                {"role": "user", "content": contenu_user},
            ],
            "temperature": 0.2,
            "max_tokens": 4096,
        }
        client = self._http
        fermer = False
        if client is None:
            client = httpx.Client(timeout=httpx.Timeout(DELAI_GENERATION, connect=10.0))
            fermer = True
        try:
            r = client.post(f"{url.rstrip('/')}/v1/chat/completions", json=corps)
            r.raise_for_status()
            data = r.json()
            return str(data["choices"][0]["message"]["content"] or "")
        finally:
            if fermer:
                client.close()

    def _restaurer_ia_principale(self, principal_avant: bool, voulu_avant: dict | None) -> None:
        if self.ia is None:
            return
        try:
            if principal_avant:
                script = self.ia.script_principal()
                if script is not None and script.exists():
                    self._lancer([str(script), "normal"], capture_output=True, text=True, timeout=300)
                elif self.ia.config().get("services_principal") and not systeme.WINDOWS:
                    self._lancer(["systemctl", "--user", "start", *map(str, self.ia.config()["services_principal"])],
                                 capture_output=True, text=True, timeout=90)
            elif voulu_avant is not None:
                self.ia._demarrer(voulu_avant)
        except Exception:
            pass

    def generer_script(self, description: str, format_sortie: str = "glb",
                       images: list[Path] | None = None) -> str:
        """Appelle Dust 9B en local pour produire un script Python Sand3D."""
        imgs = images or []
        if self._generateur is not None:
            return self._generateur(description, format_sortie, imgs)

        url_fixe = str(self.config().get("url") or os.environ.get("GUILDE_URL_DUST") or "").strip()
        if url_fixe and _repond(url_fixe):
            return self._appeler_serveur(url_fixe, description, format_sortie, imgs)

        modele = self.trouver_modele()
        if modele is None:
            raise ValueError("le fichier du modèle Dust 9B est introuvable sur ce PC")
        programme = self.trouver_llama_server()
        if programme is None:
            raise ValueError("llama-server est introuvable pour faire tourner Dust 9B en local")

        with self._verrou:
            principal_avant = False
            voulu_avant = None
            if self.ia is not None:
                voulu_avant = self.ia.voulu()
                principal_avant = self.ia.moteur.port_pris() and self.ia.moteur.etat != "marche"
                self.ia.liberer()

            port = _port_libre(int(self.config().get("port") or PORT_DEFAUT))
            url = f"http://127.0.0.1:{port}"
            cmd = [
                str(programme), "-m", str(modele),
                "--host", "127.0.0.1", "--port", str(port),
                "-c", "16384", "--fit", "on", "-fa", "on", "--jinja",
            ]
            mmproj = self.trouver_mmproj()
            if mmproj is not None:
                cmd += ["--mmproj", str(mmproj)]

            journal = self.donnees / "dust-serveur.log"
            proc = self._demarrer(cmd, modele.parent, journal)
            try:
                fin = time.monotonic() + DELAI_DEMARRAGE
                while time.monotonic() < fin:
                    if proc.poll() is not None:
                        raise ValueError("le serveur Dust s'est arrêté avant de répondre")
                    if _repond(url):
                        break
                    time.sleep(0.5)
                else:
                    raise ValueError("le serveur Dust n'a pas répondu à temps")
                return self._appeler_serveur(url, description, format_sortie, imgs)
            finally:
                systeme.arreter(proc)
                self._restaurer_ia_principale(principal_avant, voulu_avant)

    # --- exécution isolée Sand3D -------------------------------------------------------------

    def executer_sand3d(self, code: str, sortie: Path, timeout: int = DELAI_EXECUTION) -> dict:
        """Exécute le script Python Sand3D dans un répertoire isolé et copie le fichier 3D produit vers sortie."""
        py = self.trouver_python_sand3d()
        if py is None:
            raise ValueError("l'environnement Python Sand3D est introuvable sur ce PC")

        sortie.parent.mkdir(parents=True, exist_ok=True)
        travail = Path(tempfile.mkdtemp(prefix="flamou-sand3d-"))
        debut = time.monotonic()
        try:
            script = travail / "generer.py"
            script.write_text(code, encoding="utf-8")
            env = systeme.env_minimal()
            env["PYTHONUTF8"] = "1"          # Windows : le script et ce qu'il écrit restent en UTF-8, quelle que soit la langue
            env["SAND3D_SORTIE"] = sortie.name
            r = self._lancer(
                [str(py), str(script)],
                cwd=str(travail),
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
            )
            if r.returncode != 0:
                err = (r.stderr or r.stdout or "").strip()[-400:]
                raise ValueError(f"échec de l'exécution Sand3D (code {r.returncode}) : {err}")

            ext = sortie.suffix.lower()
            produit = travail / sortie.name
            if not produit.is_file():
                candidats = sorted(travail.glob(f"*{ext}"), key=lambda p: p.stat().st_mtime, reverse=True)
                if not candidats:
                    candidats = [p for e in FORMATS_AUTORISES for p in travail.glob(f"*.{e}")]
                if not candidats:
                    raise ValueError("le script Sand3D s'est terminé sans produire de fichier 3D (.glb/.stl/.obj)")
                produit = candidats[0]
                if produit.suffix.lower() != ext:
                    sortie = sortie.with_suffix(produit.suffix.lower())

            shutil.copy2(produit, sortie)
            script_final = sortie.with_suffix(".py")
            ecrire_atomique(script_final, code)
            return {
                "fichier_3d": str(sortie),
                "script_py": str(script_final),
                "format": sortie.suffix.lstrip(".").lower(),
                "taille_octets": sortie.stat().st_size,
                "duree_s": round(time.monotonic() - debut, 2),
                "journal": (r.stdout or "").strip()[-300:],
            }
        finally:
            systeme.effacer_dossier(travail, tant_pis=True)

    def modeler(self, description: str, nom: str = "", format_sortie: str = "glb",
                images: list[Path] | None = None, dossier_sortie: Path | None = None) -> dict:
        """Génère un script Sand3D avec Dust 9B et l'exécute pour exporter le modèle 3D."""
        desc = str(description or "").strip()
        if not desc:
            raise ValueError("modeler_3d_local : décris l'objet 3D à créer (description)")
        ext = str(format_sortie or "glb").strip().lower().lstrip(".")
        if ext not in FORMATS_AUTORISES:
            raise ValueError(f"format attendu : {', '.join(FORMATS_AUTORISES)}")

        reponse = self.generer_script(desc, ext, images)
        code = extraire_code_sand3d(reponse)

        cible_dir = dossier_sortie or (self.donnees / "partage" / "3d")
        horodatage = time.strftime("%Y%m%d-%H%M%S")
        base_nom = _slug(nom or desc[:40])
        sortie = cible_dir / f"{base_nom}-{horodatage}.{ext}"
        res = self.executer_sand3d(code, sortie)
        return {
            "ok": True,
            "modele": MODELE_NOM,
            "fichier_3d": res["fichier_3d"],
            "script_py": res["script_py"],
            "format": res["format"],
            "taille_octets": res["taille_octets"],
            "duree_s": res["duree_s"],
        }

