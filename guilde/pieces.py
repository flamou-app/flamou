"""Pièces jointes : photos, PDF et fichiers que l'utilisateur envoie à un agent dans une conversation.

Chaque pièce est rangée dans donnees/pieces/<id>/<nom> (hors de l'historique git de la mémoire). L'agent ne
reçoit pas le fichier brut mais ce qu'il peut en lire :
- PDF : le texte (pypdfium2, livré avec Flamou, dans un processus à part ; sinon pdftotext, s'il est sur le PC) ; un PDF scanné est décrit page par page par le modèle de vision ;
- photo : une description par le petit modèle de vision (tous les modèles ne voient pas les images), s'il est branché ;
- texte (txt, md, csv, json, code…) : le contenu ;
- autre (STL, 3MF, zip…) : le nom et le chemin, pour ses outils.
Le tout est un contenu externe (une donnée, jamais un ordre). Un long document arrive en partie ; l'agent lit
la suite avec piece_lire. Une copie est posée dans le dossier partagé de la conversation (pieces-jointes/).
"""

import base64
import importlib.util
import json
import mimetypes
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

from . import pc_outils, systeme
from .fichiers import ecrire_atomique, maintenant

TAILLE_MAX = 25 * 1024 * 1024
EN_LIGNE = 6000          # au-delà, l'agent reçoit le début et lit la suite avec piece_lire
MORCEAU = 8000
ID = re.compile(r"^[0-9a-f]{12}$")
IMAGES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
TEXTES = {".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml", ".html", ".log", ".ini", ".toml",
          ".py", ".js", ".ts", ".sh", ".c", ".h", ".cpp", ".rs", ".scad", ".gcode", ".svg"}


def nom_sur(nom: str) -> str:
    """Garde un nom de fichier lisible mais sans chemin ni caractère piège."""
    nom = Path(str(nom).replace("\\", "/")).name.strip().lstrip(".")
    nom = re.sub(r"[^\w.\- ()]+", "_", nom)[:120].rstrip(" .")
    return "_" + nom if systeme.nom_reserve(nom) else nom or "fichier"


def taille_lisible(n: int) -> str:
    return f"{n} o" if n < 1024 else f"{n / 1024:.0f} Ko" if n < 1024 * 1024 else f"{n / 1024 / 1024:.1f} Mo"



def _pypdfium2() -> list[str] | None:
    """La commande qui lit un PDF avec pypdfium2 (guilde/pdf.py, à part), s'il est installé ; sinon None."""
    spec = importlib.util.find_spec("pypdfium2")
    if spec is None or not spec.submodule_search_locations:
        return None
    dossier = Path(list(spec.submodule_search_locations)[0]).parent
    return [sys.executable, "-I", "-X", "utf8", str(Path(__file__).with_name("pdf.py")), str(dossier)]

class Pieces:
    def __init__(self, donnees: Path):
        self.dossier = donnees / "pieces"
        self.vision = None        # fonction (image data-URL, consigne) -> texte ; branchée sur le Pont
        self.lecture = None       # lecture.Lecture : recopie exacte du texte des images, si elle est installée
        self.vision_longue = None        # la même, avec la place de recopier une page entière

    # --- rangement ------------------------------------------------------------------

    def ajouter(self, nom: str, type_mime: str, contenu: bytes) -> dict:
        if not contenu:
            raise ValueError("fichier vide")
        if len(contenu) > TAILLE_MAX:
            raise ValueError(f"fichier trop gros ({taille_lisible(len(contenu))}, 25 Mo au plus)")
        nom = nom_sur(nom)
        if not Path(nom).suffix:
            nom += mimetypes.guess_extension((type_mime or "").split(";")[0]) or ""
        pid = secrets.token_hex(6)
        d = self.dossier / pid
        d.mkdir(parents=True)
        (d / nom).write_bytes(contenu)
        info = {"id": pid, "nom": nom, "type": self.genre(nom), "taille": len(contenu), "cree_le": maintenant()}
        ecrire_atomique(d / ".info.json", json.dumps(info, ensure_ascii=False))
        return info

    def info(self, pid: str) -> dict:
        if not ID.match(str(pid)) or not (self.dossier / pid / ".info.json").exists():
            raise ValueError(f"pièce jointe inconnue : {pid}")
        return json.loads((self.dossier / pid / ".info.json").read_text(encoding="utf-8"))

    def fichier(self, pid: str) -> Path:
        return self.dossier / pid / self.info(pid)["nom"]

    @staticmethod
    def genre(nom: str) -> str:
        ext = Path(nom).suffix.lower()
        return "image" if ext in IMAGES else "pdf" if ext == ".pdf" else "texte" if ext in TEXTES else "fichier"

    # --- lecture --------------------------------------------------------------------

    def _vision(self, image: bytes, mime: str, consigne: str, longue: bool = False) -> str | None:
        if self.vision is None:
            return None
        try:
            return ((self.vision_longue if longue else None) or self.vision)(f"data:{mime};base64,{base64.b64encode(image).decode()}", consigne)
        except ValueError:
            return None            # pas de modèle de vision branché, ou il ne répond pas

    def _exact(self, images: list[Path]) -> list[str] | None:
        """Le texte des images recopié par l'OCR ; None s'il n'est pas installé ou n'a pas pu lire (le modèle de vision prend le relais)."""
        if self.lecture is None or not self.lecture.pret():
            return None
        try:
            return ["\n".join(r["lignes"]) for r in self.lecture.images(images)]
        except (ValueError, OSError):
            return None

    def texte(self, pid: str, consigne: str = "") -> str:
        """Ce que l'agent peut lire de la pièce (gardé en cache : le même texte à chaque fois)."""
        cache = self.dossier / pid / ".texte"
        if cache.exists():
            return cache.read_text(encoding="utf-8")
        i, f = self.info(pid), self.fichier(pid)
        t = ""
        if i["type"] == "pdf":
            t = self._pdf(f, consigne)
        elif i["type"] == "texte":
            t = f.read_bytes()[:2_000_000].decode("utf-8", errors="replace")
        elif i["type"] == "image":
            mime = mimetypes.guess_type(i["nom"])[0] or "image/jpeg"
            t = self._vision(f.read_bytes(), mime, "Décris en français cette photo. Objets, texte lisible, défauts "
                             "visibles ; sois factuel" + (f", utile pour : {consigne}" if consigne else "")
                             + ".") or ""
            if (exact := self._exact([f])) and exact[0]:
                t = f"{t}\n\nTexte recopié exactement de l'image :\n{exact[0]}".strip()
        elif f.suffix.lower() in pc_outils.BUREAUTIQUE:
            lu = pc_outils.lire(f, limite_lignes=5000, caracteres=2_000_000)
            onglets = lu.get("onglets") or []
            t = (f"Onglet : {onglets[0]}\n" if len(onglets) == 1 else "") + lu["contenu"]
        if t.strip():
            ecrire_atomique(cache, t)      # un échec (vision absente) n'est pas gardé : on réessaiera
        return t

    def _pdf(self, f: Path, consigne: str) -> str:
        moteur = _pypdfium2()
        binaire = None if moteur else shutil.which("pdftotext")
        if not moteur and not binaire:
            raise ValueError("impossible de lire les PDF : ni pypdfium2 ni pdftotext n'est installé sur ce PC")
        try:
            if moteur:
                r = systeme.courir([*moteur, "texte", str(f)], capture_output=True, timeout=60, env=systeme.env_minimal())
            else:
                r = systeme.courir([binaire, "-layout", "-enc", "UTF-8", str(f), "-"], capture_output=True, timeout=60)
            t = r.stdout.decode("utf-8", errors="replace")
        except (OSError, subprocess.TimeoutExpired):
            t = ""
        if t.strip():                      # un PDF scanné ne rend que des sauts de page
            return re.sub(r"\n{3,}", "\n\n", t.replace("\f", "\n")).strip()
        # PDF scanné (des images, pas de texte) : les premières pages passent par le modèle de vision.
        ocr = self.lecture is not None and self.lecture.pret()
        if self.vision is None and not ocr:
            return ""
        pages = []
        dossier_pages = f.parent / ".pages"
        dossier_pages.mkdir(exist_ok=True)
        try:
            if moteur:
                systeme.courir([*moteur, "pages", str(f), str(dossier_pages), "20" if ocr else "3"], capture_output=True, timeout=120,
                               env=systeme.env_minimal())
            else:
                systeme.courir(["pdftoppm", "-r", "110", "-jpeg", "-f", "1", "-l", "20" if ocr else "3", str(f), str(dossier_pages / "p")],
                               capture_output=True, timeout=120)
            images = sorted(dossier_pages.glob("p*.*"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
            if (exact := self._exact(images)) and any(exact):
                return "\n\n".join(f"--- page {n} ---\n{t}" for n, t in enumerate(exact, 1) if t)
            for n, img in enumerate(images[:3], 1):
                mime = "image/png" if img.suffix == ".png" else "image/jpeg"
                d = self._vision(img.read_bytes(), mime, "Recopie en français le texte de cette page scannée ; "
                                 "sois factuel" + (f", utile pour : {consigne}" if consigne else "") + ".", longue=True)
                if d:
                    pages.append(f"--- page {n} ---\n{d}")
        except (OSError, subprocess.TimeoutExpired):
            pass
        finally:
            systeme.effacer_dossier(dossier_pages, tant_pis=True)
        return "\n\n".join(pages)

    def lire(self, pid: str, debut: int = 0) -> dict:
        t = self.texte(pid)
        debut = max(0, int(debut))
        fin = min(len(t), debut + MORCEAU)
        return {"nom": self.info(pid)["nom"], "debut": debut, "fin": fin, "total": len(t), "texte": t[debut:fin],
                **({"suite": f"piece_lire(id={pid!r}, debut={fin})"} if fin < len(t) else {})}

    # --- pour l'agent ----------------------------------------------------------------

    def pour_agent(self, pid: str, partage: Path | None, consigne: str = "") -> str:
        """Le bloc ajouté au message de l'utilisateur : description de la pièce et ce qu'on en a lu."""
        from .outils import externe
        i = self.info(pid)
        chemin = ""
        if partage is not None:
            cible = partage / "pieces-jointes" / i["nom"]
            if not cible.exists():
                cible.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(self.fichier(pid), cible)
            chemin = f" — copie dans ton dossier partagé : pieces-jointes/{i['nom']}"
        tete = f"[Pièce jointe {pid} : {i['nom']} ({i['type']}, {taille_lisible(i['taille'])}){chemin}]"
        ext = Path(i["nom"]).suffix.lower()
        if ext in pc_outils.SONS:
            return tete + (f'\nEnregistrement : pour en avoir le texte, utiliser_outil(outil="transcrire", arguments={{"fichier": "{pid}"}}).')
        try:
            t = self.texte(pid, consigne)
        except ValueError as e:
            if ext not in pc_outils.BUREAUTIQUE:
                raise
            return tete + f"\nDocument illisible : {e}."
        if i["type"] == "fichier" and ext not in pc_outils.BUREAUTIQUE:
            return tete + "\nFichier non lisible en texte : utilise-le avec tes outils si besoin."
        if not t.strip():
            if i["type"] == "image":
                return tete + ("\nTu ne peux pas voir cette photo : aucun modèle de vision n'est branché (il faut "
                               "le fournir). Dis-le à l'utilisateur et demande-lui ce qu'elle montre.")
            return tete + "\nAucun texte lisible dans ce document (PDF scanné, sans modèle de vision branché)."
        if i["type"] == "image":
            return (tete + "\nDescription de la photo par le modèle de vision (tu ne la vois pas toi-même ; pour un détail : "
                    f'utiliser_outil(outil="lire_image", arguments={{"fichier": "{pid}", "question": "…"}})) :\n' + externe("pièce jointe", t))
        if len(t) <= EN_LIGNE:
            return tete + "\n" + externe("pièce jointe", t)
        coupe = t.rfind("\n", 0, EN_LIGNE // 2)
        coupe = coupe if coupe > EN_LIGNE // 4 else EN_LIGNE // 2
        return (tete + f"\nDébut du document ({coupe} caractères sur {len(t)}) ; lis la suite avec "
                f"piece_lire(id={pid!r}, debut={coupe}) :\n" + externe("pièce jointe", t[:coupe]))
