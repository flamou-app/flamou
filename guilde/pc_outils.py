"""Outils PC et web natifs : fouille et lecture de fichiers locaux (tableurs, Word, PDF, texte) dans les dossiers ouverts
du bac à sable, écriture atomique, recherche et lecture web légères en HTTP (httpx), ouverture d'un dossier,
fichier ou URL dans l'application par défaut de l'utilisateur."""

from __future__ import annotations

import fnmatch
import functools
import html
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from . import bac, meteo, systeme
from .navigateur import guilde_elle_meme

IGNORER_DOSSIERS = frozenset({".git", "node_modules", "__pycache__", ".venv", ".mypy_cache", ".pytest_cache"})
MAX_TAILLE_TEXTE = 8_000
MAX_TAILLE_ECRITURE = 500_000
MAX_TAILLE_CONTENU_CHERCHE = 512 * 1024
MAX_TAILLE_HTTP = 1024 * 1024
DELAI_HTTP = 15.0
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

_RE_SCHEMA_URL = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
_RE_CHEMIN_WIN_PROTEGE = re.compile(
    r"^[a-zA-Z]:[/\\](?:$|(?:windows|program files(?: \(x86\))?|programdata|system volume information|\$recycle\.bin)(?:[/\\]|$))",
    re.IGNORECASE,
)
_CHEMINS_POSIX_PROTEGES = frozenset({
    "/", "/etc", "/usr", "/bin", "/sbin", "/lib", "/lib64",
    "/boot", "/sys", "/proc", "/dev", "/root", "/var", "/run",
})
_RACINE_PROJET = Path(__file__).resolve().parent.parent
DELAI_OUTIL_LOCAL = 15


# --- Vérification de périmètre (bac à sable) ---------------------------------------------

def _dossiers_resolus(acces: bac.Acces) -> list[tuple[Path, bool]]:
    out = []
    for chemin, ecrire in acces.dossiers:
        try:
            out.append((Path(os.path.expanduser(str(chemin))).resolve(), bool(ecrire)))
        except OSError:
            continue
    return out


def verifier_chemin_pc(chemin: str, acces: bac.Acces, ecrire: bool = False) -> Path:
    """Vérifie qu'un chemin appartient à un dossier ouvert du bac à sable (résolu contre .. et liens symboliques)."""
    brut = str(chemin or "").strip()
    if not brut:
        raise ValueError("chemin vide")
    cible = Path(os.path.expanduser(brut)).resolve()
    if bac.jamais_lu(cible, acces.tout_le_pc):
        raise ValueError(f"{brut} contient des mots de passe ou des clés : il ne s'ouvre pas aux agents")
    if acces.tout_le_pc:
        return cible
    ouverts = _dossiers_resolus(acces)
    if not ouverts:
        raise ValueError("aucun dossier du PC n'est ouvert dans ton bac à sable (Profil › Permissions)")
    vu_lecture = False
    for base, peut_ecrire in ouverts:
        if cible == base or cible.is_relative_to(base):
            if not ecrire or peut_ecrire:
                return cible
            vu_lecture = True
    if vu_lecture:
        raise ValueError(f"dossier ouvert en lecture seule : {brut}")
    raise ValueError(f"chemin hors des dossiers ouverts du PC : {brut}")


# --- pc_chercher -------------------------------------------------------------------------

def _correspond_motif(nom: str, motif: str) -> bool:
    if not motif:
        return True
    m = motif.lower()
    n = nom.lower()
    if any(c in m for c in "*?["):
        return fnmatch.fnmatch(n, m)
    return m in n


DOCUMENTS_BUDGET = 20.0           # secondes pour ouvrir les PDF et documents d'une recherche ; ceux qui restent sont comptés
MAX_TAILLE_DOCUMENT = 30 << 20


@functools.lru_cache(maxsize=256)
def _texte_document(chemin: str, _taille: int, _date: int) -> str:
    """Le texte d'un PDF ou d'un document, gardé le temps que le fichier ne change pas (une recherche en appelle une autre)."""
    p = Path(chemin)
    try:
        if p.suffix.lower() == ".pdf":
            return "\n".join(_lire_pdf(p)[0])[:2_000_000]
        lu = document(p)
        lignes = lu["lignes"] if "lignes" in lu else [l for o in lu["onglets"] for l in _en_lignes(o["lignes"])]
        return "\n".join(lignes)[:2_000_000]
    except (ValueError, OSError, subprocess.SubprocessError):
        return ""


def _est_document(p: Path) -> bool:
    return p.suffix.lower() in BUREAUTIQUE or p.suffix.lower() == ".pdf"


def _extraits_contenu(fichier: Path, aiguille: str, fin: float = 0.0, sautes: list | None = None) -> list[str]:
    try:
        st = fichier.stat()
        if _est_document(fichier):
            if st.st_size > MAX_TAILLE_DOCUMENT or time.monotonic() > fin:
                if sautes is not None:
                    sautes.append(fichier.name)
                return []
            texte = _texte_document(str(fichier), st.st_size, st.st_mtime_ns)
        else:
            if st.st_size > MAX_TAILLE_CONTENU_CHERCHE:
                return []
            brut = fichier.read_bytes()
            if b"\x00" in brut[:4096]:
                return []
            texte = brut.decode("utf-8", errors="replace")
    except OSError:
        return []
    bas = aiguille.lower()
    trouves = []
    for i, ligne in enumerate(texte.splitlines(), 1):
        if bas in ligne.lower():
            trouves.append(f"L{i}: {ligne.strip()[:140]}")
            if len(trouves) >= 3:
                break
    return trouves


def pc_chercher(acces: bac.Acces, chemin: str = "", motif: str = "", contenu: str = "", limite: int = 50) -> dict:
    """Fouille récursive rapide dans les dossiers ouverts du bac à sable."""
    limite = max(1, min(int(limite or 50), 200))
    motif = str(motif or "").strip()
    contenu = str(contenu or "").strip()
    if str(chemin or "").strip():
        racines = [verifier_chemin_pc(chemin, acces, ecrire=False)]
    else:
        ouverts = [b for b, _ in _dossiers_resolus(acces) if b.exists()]
        if ouverts:
            racines = ouverts
        elif acces.tout_le_pc:
            racines = [Path.home().resolve()]
        else:
            raise ValueError("aucun dossier du PC n'est ouvert dans ton bac à sable (Profil › Permissions)")

    resultats: list[dict] = []
    tronque, sautes, fin = False, [], time.monotonic() + DOCUMENTS_BUDGET
    for racine in racines:
        if not racine.exists():
            raise FileNotFoundError(f"dossier introuvable : {racine}")
        if racine.is_file():
            if _correspond_motif(racine.name, motif):
                extraits = _extraits_contenu(racine, contenu, fin, sautes) if contenu else []
                if not contenu or extraits:
                    entree = {"chemin": str(racine), "type": "fichier", "taille": racine.stat().st_size}
                    if extraits:
                        entree["extraits"] = extraits
                    resultats.append(entree)
            continue
        for courant, sous_dossiers, fichiers in os.walk(racine, followlinks=False):
            sous_dossiers[:] = sorted(d for d in sous_dossiers if d not in IGNORER_DOSSIERS)
            p_courant = Path(courant)
            sous_dossiers[:] = [d for d in sous_dossiers if not bac.jamais_lu(p_courant / d, acces.tout_le_pc)]
            if not contenu:
                for d in sous_dossiers:
                    if not _correspond_motif(d, motif):
                        continue
                    cible = p_courant / d
                    try:
                        resolu = cible.resolve()
                    except OSError:
                        continue
                    if not acces.tout_le_pc and not (resolu == racine or resolu.is_relative_to(racine)):
                        continue
                    if len(resultats) >= limite:
                        tronque = True
                        break
                    resultats.append({"chemin": str(cible), "type": "dossier"})
                if tronque:
                    break
            for f in sorted(fichiers):
                if not _correspond_motif(f, motif):
                    continue
                cible = p_courant / f
                try:
                    resolu = cible.resolve()
                except OSError:
                    continue
                if bac.jamais_lu(resolu, acces.tout_le_pc):
                    continue
                if not acces.tout_le_pc and not (resolu == racine or resolu.is_relative_to(racine)):
                    continue
                extraits = _extraits_contenu(resolu, contenu, fin, sautes) if contenu else []
                if contenu and not extraits:
                    continue
                if len(resultats) >= limite:
                    tronque = True
                    break
                try:
                    taille = resolu.stat().st_size
                except OSError:
                    taille = 0
                entree = {"chemin": str(cible), "type": "fichier", "taille": taille}
                if extraits:
                    entree["extraits"] = extraits
                resultats.append(entree)
            if tronque:
                break
        if tronque:
            break

    return {
        "chemin": str(racines[0]) if len(racines) == 1 else [str(r) for r in racines],
        "resultats": resultats,
        "total": len(resultats),
        "tronque": tronque,
        **({"documents_non_lus": len(sautes), "a_faire": "précise motif (ex. *facture*) ou chemin : le temps a manqué pour ouvrir tous les documents"} if sautes else {}),
    }


# --- pc_lire (tableurs, Word, PDF, CSV, texte) --------------------------------------------

BUREAUTIQUE = frozenset({".xlsx", ".xlsm", ".ods", ".docx", ".odt", ".pptx", ".odp"})
IMAGES = frozenset({".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic"})
SONS = frozenset({".mp3", ".wav", ".m4a", ".ogg", ".oga", ".opus", ".flac", ".aac", ".wma", ".webm", ".mp4", ".mkv", ".mov", ".avi"})
LIGNE_MAX = 2_000                 # une ligne plus longue est coupée en morceaux : la suite reste lisible avec debut


def _vers_flottant(val: str) -> float | None:
    from .tableaux import nombre
    n = nombre(val) if str(val or "").strip() else None
    return float(n.valeur) if n is not None else None


def _totaux_colonnes(lignes: list[list[str]]) -> dict[str, dict]:
    """Somme, nombre, min et max de chaque colonne de nombres. La ligne « Total » du tableau n'est pas comptée en plus."""
    from .tableaux import _TOTAL, simple
    if len(lignes) < 2:
        return {}
    entetes, corps = lignes[0], [l for l in lignes[1:] if not any(_TOTAL.match(simple(c)) for c in l[:2])]
    totaux: dict[str, dict] = {}
    for col in range(max(len(r) for r in lignes)):
        remplies = [r[col] for r in corps if col < len(r) and r[col].strip()]
        valeurs = [f for v in remplies if (f := _vers_flottant(v)) is not None]
        if valeurs and len(valeurs) == len(remplies):
            nom = (entetes[col].strip() if col < len(entetes) and entetes[col].strip() else f"Colonne {col + 1}")
            totaux[nom] = {"somme": round(sum(valeurs), 4), "nb": len(valeurs), "min": round(min(valeurs), 4), "max": round(max(valeurs), 4)}
    return totaux


def _en_lignes(tableau: list[list[str]]) -> list[str]:
    return [" | ".join(c.replace("\n", " ").strip() for c in r) for r in tableau]


def extrait(lignes: list[str], debut: int, limite: int, caracteres: int = MAX_TAILLE_TEXTE) -> dict:
    """Les lignes demandées, dans la limite de place ; « suite » donne la ligne où reprendre."""
    lignes = [l[i:i + LIGNE_MAX] for l in lignes for i in range(0, max(1, len(l)), LIGNE_MAX)]
    debut = max(1, int(debut or 1))
    if debut > max(1, len(lignes)):
        raise ValueError(f"debut={debut} : ce fichier n'a que {len(lignes)} lignes")
    garde, place = [], caracteres
    for l in lignes[debut - 1:debut - 1 + limite]:
        place -= len(l) + 1
        if place < 0 and garde:
            break
        garde.append(l)
    fin = debut - 1 + len(garde)
    return {"nb_lignes": len(lignes), "contenu": "\n".join(garde), "tronque": fin < len(lignes), **({"suite": fin + 1} if fin < len(lignes) else {})}


def document(chemin: Path) -> dict:
    """Un document bureautique, lu par bureautique.py dans un processus à part (il vient souvent de l'extérieur)."""
    try:
        r = systeme.courir([sys.executable, "-I", "-X", "utf8", str(Path(__file__).with_name("bureautique.py")), str(chemin)],
                           capture_output=True, timeout=60, env=systeme.env_minimal())
        lu = json.loads(r.stdout.decode("utf-8", errors="replace"))
    except subprocess.TimeoutExpired:
        raise ValueError(f"{chemin.name} : trop long à lire (document énorme ou piégé)") from None
    except ValueError:
        raise ValueError(f"{chemin.name} : illisible") from None
    if "erreur" in lu:
        raise ValueError(lu["erreur"])
    return lu


def tableau(chemin: Path, feuille: str = "") -> list[list[str]]:
    """Les cellules d'un tableau (CSV, tableur, premier tableau d'un fichier Markdown), en-tête d'abord."""
    from .tableaux import lire_csv, markdown
    ext = chemin.suffix.lower()
    if ext in (".xlsx", ".xlsm", ".ods"):
        lignes = _onglet(document(chemin)["onglets"], feuille)["lignes"]
    else:
        texte = chemin.read_bytes()[:20 << 20].decode("utf-8-sig", errors="replace")
        lignes = lire_csv(texte, ext == ".tsv") if ext in (".csv", ".tsv") else next((t.lignes for t in markdown(texte)), [])
    if len(lignes) < 2:
        raise ValueError(f"pas de tableau dans {chemin.name} (attendu : CSV, tableur, ou tableau Markdown)")
    return lignes


def _onglet(onglets: list[dict], feuille: str) -> dict:
    voulu = next((o for o in onglets if o["nom"].strip().lower() == feuille.strip().lower()), None) if feuille else next((o for o in onglets if o["lignes"]), None)
    if voulu is None:
        raise ValueError(f"feuille introuvable : {feuille} (disponibles : {', '.join(o['nom'] for o in onglets)})" if feuille else "classeur vide")
    return voulu


def _lire_pdf(chemin: Path) -> tuple[list[str], int | None]:
    """Le texte d'un PDF, page par page, via pypdfium2 (guilde/pdf.py, à part), sinon pdftotext (Poppler)."""
    from .pieces import _pypdfium2

    moteur = _pypdfium2()
    if moteur:
        r = systeme.courir([*moteur, "texte", str(chemin)], capture_output=True, timeout=DELAI_OUTIL_LOCAL, env=systeme.env_minimal())
        if r.returncode != 0:
            err = (r.stderr or b"").decode("utf-8", errors="replace").strip()
            raise ValueError("PDF protégé par un mot de passe : demande à l'utilisateur une copie sans mot de passe" if "assword" in err
                             else "impossible de lire le PDF (abîmé ?)")
        brut = (r.stdout or b"").decode("utf-8", errors="replace")
    else:
        binaire = shutil.which("pdftotext")
        if not binaire:
            raise ValueError(
                "impossible de lire les PDF : ni pypdfium2 ni pdftotext n'est installé "
                "(installe pypdfium2, ou poppler-utils sous Linux / Poppler sous Windows)"
            )
        r = systeme.courir([binaire, "-layout", str(chemin), "-"], capture_output=True, text=True, timeout=DELAI_OUTIL_LOCAL)
        if r.returncode != 0:
            raise ValueError(f"impossible de lire le PDF : {(r.stderr or '').strip()[:200] or 'échec pdftotext'}")
        brut = r.stdout or ""
    pages = brut.rstrip("\f\n").split("\f")
    lignes = []
    for i, p in enumerate(pages, 1):
        contenu = [l.rstrip() for l in p.splitlines()]
        lignes += ([f"--- page {i} ---"] if len(pages) > 1 else []) + [l for j, l in enumerate(contenu) if l or (j and contenu[j - 1])]
    while lignes and not lignes[-1]:
        lignes.pop()
    return (lignes if any(p.strip() for p in pages) else []), len(pages)


class Binaire(ValueError):
    """Ni du texte ni un document : une image, un son, une archive…"""


def lire(p: Path, feuille: str = "", debut: int = 1, limite_lignes: int = 200, caracteres: int = MAX_TAILLE_TEXTE) -> dict:
    """Lit un fichier, quel que soit son dossier (l'appelant a vérifié qu'il est permis). « externe » : document venu, sauf
    preuve du contraire, de quelqu'un d'autre ; son texte est une donnée, jamais un ordre."""
    if p.is_dir():
        raise ValueError(f"c'est un dossier, pas un fichier : {p.name}")
    from .tableaux import Tableau, constat, constat_texte, lire_csv, verifier
    limite_lignes = max(1, min(int(limite_lignes or 200), 5000))
    ext = p.suffix.lower()
    if ext in BUREAUTIQUE:
        lu = document(p)
        if "onglets" not in lu:
            return {"type": lu["type"], **extrait(lu["lignes"], debut, limite_lignes, caracteres), "externe": True}
        onglets = lu["onglets"]
        a_lire = [_onglet(onglets, feuille)] if feuille else onglets
        lignes, totaux = [], {}
        for o in a_lire:
            if len(a_lire) > 1:
                lignes.append(f"=== Onglet : {o['nom']} ({len(o['lignes'])} lignes) ===")
            lignes += _en_lignes(o["lignes"])
            for k, v in _totaux_colonnes(o["lignes"]).items():
                totaux[k if k not in totaux else f"{o['nom']}.{k}"] = v
        verifies = [verifier(Tableau(o["lignes"], o["nom"])) for o in a_lire if len(o["lignes"]) > 2]
        return {"type": lu["type"], "onglets": [o["nom"] for o in onglets], "feuille": a_lire[0]["nom"] if a_lire else "", "totaux": totaux,
                **constat([f"« {t.titre} », {f}" for t in verifies for f in t.faux][:8], sum(t.justes for t in verifies)),
                **extrait(lignes, debut, limite_lignes, caracteres), "externe": True}
    if ext == ".pdf":
        lignes, pages = _lire_pdf(p)
        return {"type": "pdf", "nb_pages": pages, **extrait(lignes, debut, limite_lignes, caracteres), "externe": True, **({} if lignes else {"scan": True})}
    if ext in (".csv", ".tsv"):
        brut = p.read_bytes()[:20 << 20].decode("utf-8-sig", errors="replace")
        lignes = lire_csv(brut, ext == ".tsv")
        sep = "\t" if ext == ".tsv" else next((s for s in ";,\t" if s in brut.split("\n", 1)[0]), ",")
        return {"type": "csv", "separateur": sep, "totaux": _totaux_colonnes(lignes), **constat_texte(brut, p.name), **extrait(_en_lignes(lignes), debut, limite_lignes, caracteres)}
    brut = p.read_bytes()[:20 << 20]
    if b"\x00" in brut[:4096]:
        raise Binaire(f"fichier binaire non lisible en texte : {p.name}")
    texte = brut.decode("utf-8", errors="replace")
    r = extrait(texte.splitlines(), debut, limite_lignes, caracteres)
    if int(debut or 1) <= 1 and not r["tronque"] and len(texte) <= caracteres:
        r["contenu"] = texte                 # lu en entier : exactement comme écrit, fin de ligne comprise
    return {"type": "texte", **constat_texte(texte, p.name), **r}


def pc_lire(acces: bac.Acces, chemin: str, feuille: str = "", limite_lignes: int = 200, debut: int = 1) -> dict:
    """Lit un fichier (tableur, Word, PDF, CSV, texte, code) dans un dossier ouvert du bac à sable."""
    p = verifier_chemin_pc(chemin, acces, ecrire=False)
    if not p.exists():
        raise FileNotFoundError(f"fichier introuvable : {chemin}{_noms_proches(p)}")
    if p.is_dir():
        raise ValueError(f"c'est un dossier, pas un fichier : {chemin} (utilise pc_lister pour le lister)")
    return {"chemin": str(p), **lire(p, feuille, debut, limite_lignes)}


def _noms_proches(p: Path) -> str:
    """« devis-martin.pdf » n'existe pas : les fichiers du même dossier qui y ressemblent."""
    import difflib
    try:
        noms = [f.name for f in p.parent.iterdir() if not f.name.startswith(".")][:2000]
    except OSError:
        return ""
    proches = difflib.get_close_matches(p.name, noms, n=3, cutoff=0.5)
    return f" ; dans ce dossier : {', '.join(proches)}" if proches else ""


def poser(p: Path, donnees: bytes, acces: bac.Acces) -> None:
    """Écrit d'un coup (jamais un fichier à moitié écrit), dans un dossier ouvert en écriture."""
    p.parent.mkdir(parents=True, exist_ok=True)
    verifier_chemin_pc(str(p), acces, ecrire=True)      # revérifié après création des dossiers (lien symbolique)
    fd, tmp = tempfile.mkstemp(prefix=".guilde-", dir=str(p.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(donnees)
        systeme.remplacer(Path(tmp), p)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# --- pc_ecrire ---------------------------------------------------------------------------

def pc_ecrire(acces: bac.Acces, chemin: str, contenu: str, creer_dossiers: bool = True) -> dict:
    """Crée ou remplace un fichier texte de façon atomique dans un dossier ouvert en écriture."""
    p = verifier_chemin_pc(chemin, acces, ecrire=True)
    texte = str(contenu if contenu is not None else "")
    if len(texte) > MAX_TAILLE_ECRITURE:
        raise ValueError(f"contenu trop long ({len(texte)} caractères, max {MAX_TAILLE_ECRITURE})")
    if not creer_dossiers and not p.parent.is_dir():
        raise FileNotFoundError(f"dossier parent introuvable : {p.parent}")
    donnees = texte.encode("utf-8")
    poser(p, donnees, acces)
    from .tableaux import constat_texte
    return {"ok": True, "chemin": str(p), "octets": len(donnees), **constat_texte(texte, p.name)}


# --- web_chercher & web_lire (HTTP léger via httpx) --------------------------------------

def _ip_interdite(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified


def verifier_url_publique(url: str) -> str:
    """N'autorise que http(s):// vers une adresse publique (protection anti-SSRF)."""
    u = str(url or "").strip()
    if not u or any(c in u for c in "\r\n\t "):
        raise ValueError("adresse web invalide")
    p = urlparse(u)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("seules les adresses http:// et https:// sont autorisées")
    if guilde_elle_meme(u):
        raise ValueError("adresse locale interdite")
    hote = p.hostname.lower().rstrip(".")
    if hote in ("localhost", "ip6-localhost") or hote.endswith((".local", ".localhost", ".internal")):
        raise ValueError("adresse locale interdite")
    if _ip_interdite(hote):
        raise ValueError("adresse réseau privée ou locale interdite")
    try:
        infos = socket.getaddrinfo(hote, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError:
        infos = []
    for info in infos:
        addr = info[4][0]
        if _ip_interdite(addr):
            raise ValueError("adresse réseau privée ou locale interdite")
    return u


class _ExtracteurTexteHTML(HTMLParser):
    _IGNORER = frozenset({"script", "style", "noscript", "svg", "template"})
    _BLOCS = frozenset({"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article"})

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._prof_ignorer = 0
        self._dans_titre = False
        self.titre_morceaux: list[str] = []
        self.morceaux: list[str] = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t in self._IGNORER:
            self._prof_ignorer += 1
        elif t == "title":
            self._dans_titre = True
        elif t in self._BLOCS and self._prof_ignorer == 0:
            self.morceaux.append("\n")

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in self._IGNORER and self._prof_ignorer > 0:
            self._prof_ignorer -= 1
        elif t == "title":
            self._dans_titre = False
        elif t in self._BLOCS and self._prof_ignorer == 0:
            self.morceaux.append("\n")

    def handle_data(self, data):
        if self._dans_titre:
            self.titre_morceaux.append(data)
        elif self._prof_ignorer == 0:
            self.morceaux.append(data)


class _ParseurDDG(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.resultats: list[dict] = []
        self._en_lien = False
        self._en_extrait = False
        self._href = ""
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        cls = (d.get("class") or "").split()
        if tag == "a" and "result__a" in cls:
            self._en_lien = True
            self._href = d.get("href", "")
            self._buf = []
        elif "result__snippet" in cls:
            self._en_extrait = True
            self._buf = []

    def handle_endtag(self, tag):
        if tag == "a" and self._en_lien:
            self._en_lien = False
            url = self._decoder_url(self._href)
            titre = " ".join("".join(self._buf).split())
            if url and titre:
                self.resultats.append({"titre": titre, "url": url, "extrait": ""})
        elif self._en_extrait and tag in ("a", "div", "span"):
            self._en_extrait = False
            extrait = " ".join("".join(self._buf).split())
            if self.resultats and extrait and not self.resultats[-1]["extrait"]:
                self.resultats[-1]["extrait"] = extrait

    def handle_data(self, data):
        if self._en_lien or self._en_extrait:
            self._buf.append(data)

    @staticmethod
    def _decoder_url(href: str) -> str:
        if "uddg=" in href:
            q = parse_qs(urlparse(href).query)
            if q.get("uddg"):
                return unquote(q["uddg"][0])
        if href.startswith("//"):
            return "https:" + href
        return href


def _chercher_bing_rss(client: httpx.Client, requete: str, limite: int) -> list[dict]:
    r = client.get("https://www.bing.com/search", params={"q": requete, "format": "rss"})
    if r.status_code != 200 or "<item>" not in r.text:
        return []
    try:
        racine = ET.fromstring(r.text)
    except ET.ParseError:
        return []
    out = []
    for item in racine.findall(".//item"):
        titre = " ".join((item.findtext("title") or "").split())
        lien = (item.findtext("link") or "").strip()
        desc = " ".join(html.unescape(item.findtext("description") or "").split())
        if titre and lien:
            out.append({"titre": titre, "url": lien, "extrait": desc[:260]})
            if len(out) >= limite:
                break
    return out


def _chercher_ddg_html(client: httpx.Client, requete: str, limite: int) -> list[dict]:
    r = client.get("https://html.duckduckgo.com/html/", params={"q": requete})
    if r.status_code != 200:
        return []
    p = _ParseurDDG()
    p.feed(r.text)
    return p.resultats[:limite]


def web_chercher(requete: str, limite: int = 5) -> dict:
    """Recherche web légère en HTTP (sans navigateur Chrome)."""
    q = str(requete or "").strip()
    if not q:
        raise ValueError("requête de recherche vide")
    limite = max(1, min(int(limite or 5), 10))
    entetes = {"User-Agent": USER_AGENT, "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8"}
    with httpx.Client(follow_redirects=True, timeout=DELAI_HTTP, headers=entetes) as client:
        resultats = _chercher_bing_rss(client, q, limite)
        if not resultats:
            resultats = _chercher_ddg_html(client, q, limite)
        if temps := meteo.previsions(q, client):
            resultats = [temps, *resultats[:limite - 1]]
    return {"requete": q, "resultats": resultats, "total": len(resultats)}


def web_lire(url: str, max_caracteres: int = 6000) -> dict:
    """Lit une page web ou un point d'API JSON en HTTP léger (sans navigateur Chrome)."""
    u = verifier_url_publique(url)
    max_caracteres = max(200, min(int(max_caracteres or 6000), 15_000))
    entetes = {"User-Agent": USER_AGENT, "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
               "Accept": "text/html,application/json,text/plain;q=0.9,*/*;q=0.5"}
    with httpx.Client(follow_redirects=True, timeout=DELAI_HTTP, headers=entetes) as client:
        r = client.get(u)
    url_finale = str(r.url)
    verifier_url_publique(url_finale)
    ctype = (r.headers.get("content-type") or "").lower()
    brut = r.content[:MAX_TAILLE_HTTP].decode(r.encoding or "utf-8", errors="replace")
    titre = ""
    if "json" in ctype:
        try:
            texte = json.dumps(json.loads(brut), ensure_ascii=False, indent=1)
        except ValueError:
            texte = brut
    elif "html" in ctype or "<html" in brut[:500].lower():
        p = _ExtracteurTexteHTML()
        p.feed(brut)
        titre = " ".join("".join(p.titre_morceaux).split())
        lignes = [" ".join(l.split()) for l in "".join(p.morceaux).splitlines()]
        texte = "\n".join(l for l in lignes if l)
    else:
        texte = brut.strip()
    tronque = len(texte) > max_caracteres
    if tronque:
        texte = texte[:max_caracteres] + "\n… (tronqué)"
    return {
        "url": url_finale,
        "statut": r.status_code,
        "titre": titre,
        "contenu": texte,
        "tronque": tronque,
    }


# --- ouvrir_sur_pc -----------------------------------------------------------------------

def _sans_ecran_linux() -> bool:
    if systeme.WINDOWS or sys.platform == "darwin":
        return False
    if os.environ.get("BROWSER") == "true":
        return True
    return not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY")


def ouvrir_sur_pc(acces: bac.Acces, cible: str) -> dict:
    """Ouvre une URL http(s):// ou un dossier/fichier autorisé dans l'application par défaut de l'utilisateur."""
    brut = str(cible or "").strip()
    if not brut:
        raise ValueError("cible vide")
    bas = brut.lower()
    if bas.startswith(("http://", "https://")):
        p = urlparse(brut)
        if not p.hostname or any(c in brut for c in "\r\n\t "):
            raise ValueError("adresse web invalide")
        genre = "url"
        a_ouvrir = brut
    elif _RE_SCHEMA_URL.match(brut) or bas.startswith(("javascript:", "data:", "vbscript:", "file:")):
        raise ValueError("protocole non autorisé : seuls http://, https:// ou un chemin autorisé sont permis")
    else:
        chemin = verifier_chemin_pc(brut, acces, ecrire=False)
        if not chemin.exists():
            raise FileNotFoundError(f"cible introuvable : {brut}")
        genre = "dossier" if chemin.is_dir() else "fichier"
        a_ouvrir = str(chemin)

    if systeme.WINDOWS:
        os.startfile(a_ouvrir)  # type: ignore[attr-defined]
        return {"ok": True, "cible": a_ouvrir, "type": genre}
    if _sans_ecran_linux():
        return {"ok": True, "simule": True, "cible": a_ouvrir, "type": genre,
                "info": "environnement sans écran : ouverture simulée (xdg-open non lancé)"}
    cmd = ["open", a_ouvrir] if sys.platform == "darwin" else ["xdg-open", a_ouvrir]
    systeme.demarrer(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"ok": True, "cible": a_ouvrir, "type": genre}


# --- pc_lister & pc_deplacer -------------------------------------------------------------

def _taille_lisible(octets: int) -> str:
    n = float(max(0, octets))
    for unite in ("o", "Ko", "Mo", "Go", "To"):
        if n < 1024 or unite == "To":
            return f"{int(n)} {unite}" if unite == "o" else f"{n:.1f} {unite}"
        n /= 1024
    return f"{int(octets)} o"


def pc_lister(acces: bac.Acces, dossier: str = "", motif: str = "", max_resultats: int = 100, tri: str = "nom") -> dict:
    """Liste le contenu d'un dossier autorisé (dossiers d'abord, puis fichiers avec taille, date et extension)."""
    tri_norm = str(tri or "nom").strip().lower()
    if tri_norm not in ("nom", "date", "taille"):
        raise ValueError("tri invalide : choisis nom, date ou taille")
    max_resultats = max(1, min(int(max_resultats or 100), 500))
    motif = str(motif or "").strip()

    if str(dossier or "").strip():
        cible = verifier_chemin_pc(dossier, acces, ecrire=False)
    else:
        ouverts = [b for b, _ in _dossiers_resolus(acces) if b.exists() and b.is_dir()]
        if ouverts:
            cible = ouverts[0]
        elif acces.tout_le_pc:
            cible = Path.home().resolve()
        else:
            raise ValueError("aucun dossier du PC n'est ouvert dans ton bac à sable (Profil › Permissions)")

    if not cible.exists():
        raise FileNotFoundError(f"dossier introuvable : {cible}")
    if not cible.is_dir():
        raise ValueError(f"c'est un fichier, pas un dossier : {cible}")

    dossiers_bruts: list[tuple[float, int, str, dict]] = []
    fichiers_bruts: list[tuple[float, int, str, dict]] = []

    for entree in cible.iterdir():
        if not _correspond_motif(entree.name, motif):
            continue
        try:
            resolu = entree.resolve()
        except OSError:
            continue
        if not acces.tout_le_pc and not (resolu == cible or resolu.is_relative_to(cible)):
            continue
        try:
            st = entree.stat()
        except OSError:
            continue
        est_dossier = entree.is_dir()
        taille = 0 if est_dossier else st.st_size
        date_str = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
        fiche = {
            "nom": entree.name,
            "chemin": str(entree),
            "type": "dossier" if est_dossier else "fichier",
            "taille": taille,
            "taille_lisible": "" if est_dossier else _taille_lisible(taille),
            "modifie_le": date_str,
            "extension": "" if est_dossier else entree.suffix.lower(),
        }
        cle = (st.st_mtime, taille, entree.name.lower(), fiche)
        if est_dossier:
            dossiers_bruts.append(cle)
        else:
            fichiers_bruts.append(cle)

    def _trier(items: list[tuple[float, int, str, dict]]) -> list[dict]:
        if tri_norm == "date":
            items.sort(key=lambda x: (-x[0], x[2]))
        elif tri_norm == "taille":
            items.sort(key=lambda x: (-x[1], x[2]))
        else:
            items.sort(key=lambda x: x[2])
        return [x[3] for x in items]

    tous = _trier(dossiers_bruts) + _trier(fichiers_bruts)
    tronque = len(tous) > max_resultats
    entrees = tous[:max_resultats]
    return {
        "dossier": str(cible),
        "tri": tri_norm,
        "motif": motif,
        "entrees": entrees,
        "nb_dossiers": len(dossiers_bruts),
        "nb_fichiers": len(fichiers_bruts),
        "total": len(entrees),
        "tronque": tronque,
    }


def _est_chemin_protege(brut: str, resolu: Path) -> str | None:
    """Refuse les chemins système critiques et le dossier donnees/ d'un projet Flamou."""
    s = str(brut or "").strip()
    if _RE_CHEMIN_WIN_PROTEGE.match(s):
        return f"chemin système protégé : {s}"
    res_str = str(resolu)
    if _RE_CHEMIN_WIN_PROTEGE.match(res_str):
        return f"chemin système protégé : {res_str}"

    if res_str in _CHEMINS_POSIX_PROTEGES:
        return f"chemin système protégé : {res_str}"
    for base_str in ("/etc", "/usr", "/bin", "/sbin", "/lib", "/lib64", "/boot", "/sys", "/proc", "/dev", "/root"):
        base = Path(base_str)
        if resolu == base or resolu.is_relative_to(base):
            return f"chemin système protégé : {res_str}"

    donnees_projet = _RACINE_PROJET / "donnees"
    if resolu == donnees_projet or resolu.is_relative_to(donnees_projet):
        return "dossier donnees/ du projet protégé"

    for anc in (resolu, *resolu.parents):
        if anc.name.lower() == "donnees":
            if ((anc / "guilde.sqlite").exists()
                    or (anc.parent / "guilde").is_dir()
                    or (anc.parent / "CAHIER-DES-CHARGES.md").exists()):
                return "dossier donnees/ du projet protégé"
    return None


def pc_deplacer(acces: bac.Acces, source: str, destination: str, ecraser: bool = False) -> dict:
    """Déplace ou renomme un fichier ou un dossier dans les dossiers ouverts en écriture, avec garde-fous stricts."""
    src_brut = str(source or "").strip()
    dst_brut = str(destination or "").strip()
    if not src_brut or not dst_brut:
        raise ValueError("source et destination obligatoires")

    if raison := _est_chemin_protege(src_brut, Path(os.path.expanduser(src_brut)).resolve()):
        raise ValueError(raison)
    if raison := _est_chemin_protege(dst_brut, Path(os.path.expanduser(dst_brut)).resolve()):
        raise ValueError(raison)

    src = verifier_chemin_pc(src_brut, acces, ecrire=True)
    dst = verifier_chemin_pc(dst_brut, acces, ecrire=True)

    if not src.exists():
        raise FileNotFoundError(f"source introuvable : {src_brut}")

    vers_dossier = (
        (dst.exists() and dst.is_dir())
        or dst_brut.endswith(("/", "\\"))
        or (src.is_file() and bool(src.suffix) and not dst.exists() and not dst.suffix)
    )
    cible = (dst / src.name) if vers_dossier else dst

    if raison := _est_chemin_protege(str(cible), cible):
        raise ValueError(raison)
    verifier_chemin_pc(str(cible), acces, ecrire=True)

    if src.is_dir() and (cible == src or cible.is_relative_to(src)):
        raise ValueError("impossible de déplacer un dossier dans lui-même")

    if cible == src:
        return {
            "ok": True,
            "source": str(src),
            "destination": str(cible),
            "type": "dossier" if src.is_dir() else "fichier",
            "inchange": True,
        }

    if cible.exists():
        if not ecraser:
            raise FileExistsError(f"la destination existe déjà : {cible} (passe ecraser=true pour remplacer)")
        if cible.is_dir() != src.is_dir():
            raise ValueError("impossible d'écraser un dossier par un fichier ou inversement")

    cible.parent.mkdir(parents=True, exist_ok=True)
    verifier_chemin_pc(str(cible), acces, ecrire=True)

    if cible.exists() and ecraser:
        if cible.is_file():
            try:
                systeme.remplacer(src, cible)
            except OSError:
                cible.unlink()
                shutil.move(str(src), str(cible))
        else:
            raise ValueError("écrasement d'un dossier existant refusé par sécurité")
    else:
        shutil.move(str(src), str(cible))

    return {
        "ok": True,
        "source": str(src),
        "destination": str(cible),
        "type": "dossier" if cible.is_dir() else "fichier",
        "renomme": src.parent == cible.parent,
    }


# --- pc_presse_papiers -------------------------------------------------------------------

def _commande_presse_papiers_linux(ecrire: bool) -> tuple[str, list[str]] | None:
    wayland = bool(os.environ.get("WAYLAND_DISPLAY"))
    candidats: list[tuple[str, list[str]]] = []
    if wayland:
        if b := shutil.which("wl-copy" if ecrire else "wl-paste"):
            candidats.append(("wl-clipboard", [b] if ecrire else [b, "--no-newline"]))
    if b := shutil.which("xclip"):
        candidats.append(("xclip", [b, "-selection", "clipboard"] if ecrire else [b, "-o", "-selection", "clipboard"]))
    if b := shutil.which("xsel"):
        candidats.append(("xsel", [b, "--clipboard", "--input"] if ecrire else [b, "--clipboard", "--output"]))
    if not wayland:
        if b := shutil.which("wl-copy" if ecrire else "wl-paste"):
            candidats.append(("wl-clipboard", [b] if ecrire else [b, "--no-newline"]))
    return candidats[0] if candidats else None


def _presse_papiers_tkinter(ecrire: bool, texte: str = "") -> str | None:
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return None
    try:
        import tkinter as tk
    except Exception:
        return None
    racine = None
    try:
        racine = tk.Tk()
        racine.withdraw()
        if ecrire:
            racine.clipboard_clear()
            racine.clipboard_append(texte)
            racine.update()
            return ""
        try:
            return str(racine.clipboard_get())
        except tk.TclError:
            return ""
    except Exception:
        return None
    finally:
        if racine is not None:
            try:
                racine.destroy()
            except Exception:
                pass


def pc_presse_papiers(action: str = "lire", texte: str = "") -> dict:
    """Lit ou écrit le presse-papiers du PC (Windows PowerShell, macOS pbcopy/pbpaste, Linux Wayland/X11)."""
    act = str(action or "lire").strip().lower()
    if act not in ("lire", "ecrire"):
        raise ValueError("action invalide : lire ou ecrire")

    if act == "ecrire":
        contenu = str(texte if texte is not None else "")
        if len(contenu) > MAX_TAILLE_ECRITURE:
            raise ValueError(f"texte trop long ({len(contenu)} caractères, max {MAX_TAILLE_ECRITURE})")
        if systeme.WINDOWS:
            script = (
                "[Console]::InputEncoding = [Text.UTF8Encoding]::new($false); "
                "$t = [Console]::In.ReadToEnd(); Set-Clipboard -Value $t"
            )
            r = systeme.courir(systeme.powershell(script), input=contenu, capture_output=True, text=True, timeout=DELAI_OUTIL_LOCAL)
            if r.returncode != 0:
                raise ValueError(f"écriture du presse-papiers impossible : {systeme.texte_powershell(r.stderr).strip()[:200]}")
            return {"ok": True, "disponible": True, "action": "ecrire", "outil": "powershell", "longueur": len(contenu)}
        if sys.platform == "darwin":
            b = shutil.which("pbcopy")
            if not b:
                return {"ok": False, "disponible": False, "action": "ecrire", "info": "pbcopy introuvable sur ce Mac."}
            r = systeme.courir([b], input=contenu, capture_output=True, text=True, timeout=DELAI_OUTIL_LOCAL)
            if r.returncode != 0:
                raise ValueError(f"écriture du presse-papiers impossible : {(r.stderr or '').strip()[:200]}")
            return {"ok": True, "disponible": True, "action": "ecrire", "outil": "pbcopy", "longueur": len(contenu)}

        cmd_info = _commande_presse_papiers_linux(ecrire=True)
        if cmd_info:
            nom_outil, cmd = cmd_info
            r = systeme.courir(cmd, input=contenu, capture_output=True, text=True, timeout=DELAI_OUTIL_LOCAL,
                               env=systeme.env_minimal(session=True))
            if r.returncode != 0:
                raise ValueError(f"écriture du presse-papiers impossible ({nom_outil}) : {(r.stderr or '').strip()[:200]}")
            return {"ok": True, "disponible": True, "action": "ecrire", "outil": nom_outil, "longueur": len(contenu)}
        if _presse_papiers_tkinter(ecrire=True, texte=contenu) is not None:
            return {"ok": True, "disponible": True, "action": "ecrire", "outil": "tkinter", "longueur": len(contenu)}
        return {
            "ok": False,
            "disponible": False,
            "action": "ecrire",
            "info": "Aucun utilitaire presse-papiers n'est installé sur ce PC Linux (installe wl-clipboard sous Wayland ou xclip sous X11).",
        }

    # action == "lire"
    nom_outil = ""
    brut = ""
    if systeme.WINDOWS:
        nom_outil = "powershell"
        r = systeme.courir(systeme.powershell("Get-Clipboard -Raw"), capture_output=True, text=True, timeout=DELAI_OUTIL_LOCAL)
        if r.returncode != 0:
            raise ValueError(f"lecture du presse-papiers impossible : {systeme.texte_powershell(r.stderr).strip()[:200]}")
        brut = (r.stdout or "").rstrip("\r\n")
    elif sys.platform == "darwin":
        b = shutil.which("pbpaste")
        if not b:
            return {"ok": False, "disponible": False, "action": "lire", "contenu": "", "info": "pbpaste introuvable sur ce Mac."}
        nom_outil = "pbpaste"
        r = systeme.courir([b], capture_output=True, text=True, timeout=DELAI_OUTIL_LOCAL)
        if r.returncode != 0:
            raise ValueError(f"lecture du presse-papiers impossible : {(r.stderr or '').strip()[:200]}")
        brut = r.stdout or ""
    else:
        cmd_info = _commande_presse_papiers_linux(ecrire=False)
        if cmd_info:
            nom_outil, cmd = cmd_info
            r = systeme.courir(cmd, capture_output=True, text=True, timeout=DELAI_OUTIL_LOCAL,
                               env=systeme.env_minimal(session=True))
            if r.returncode != 0:
                err_bas = (r.stderr or "").lower()
                if "nothing is copied" in err_bas or "no selection" in err_bas or "empty" in err_bas:
                    brut = ""
                else:
                    raise ValueError(f"lecture du presse-papiers impossible ({nom_outil}) : {(r.stderr or '').strip()[:200]}")
            else:
                brut = r.stdout or ""
        else:
            tk_res = _presse_papiers_tkinter(ecrire=False)
            if tk_res is None:
                return {
                    "ok": False,
                    "disponible": False,
                    "action": "lire",
                    "contenu": "",
                    "info": "Aucun utilitaire presse-papiers n'est installé sur ce PC Linux (installe wl-clipboard sous Wayland ou xclip sous X11).",
                }
            nom_outil = "tkinter"
            brut = tk_res

    tronque = len(brut) > MAX_TAILLE_TEXTE
    contenu_ret = (brut[:MAX_TAILLE_TEXTE] + "\n… (tronqué)") if tronque else brut
    return {
        "ok": True,
        "disponible": True,
        "action": "lire",
        "outil": nom_outil,
        "contenu": contenu_ret,
        "longueur": len(brut),
        "tronque": tronque,
    }
