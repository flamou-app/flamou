"""Liaison automatique avec les applications de ce PC (Forge, contrat 1 : docs/LIAISON-FORGE.md).

Deux annonces, une dans chaque sens, posées dans le dossier de réglages de chaque application :

- la nôtre (<dossier de réglages>/liaison.json) dit à Forge où nous joindre et où lire son jeton (le chemin, jamais
  la valeur) ;
- celle de Forge (~/.config/forge/liaison.json ; Windows : %LOCALAPPDATA%\\Forge\\reglages\\liaison.json) nous dit
  où joindre son serveur d'outils et lesquels donner aux agents. On en tire l'entrée « forge » d'outils-mcp.yaml, sauf si l'utilisateur l'a reprise à la main (auto: false).

Sans annonce de Forge (Forge pas installé), rien ne se passe.
"""

import json
import os
import re
import secrets
import sys
from pathlib import Path

import yaml

from .. import systeme
from ..fichiers import maintenant
from ..produit import PRODUIT
from . import applications

CONTRAT = 1
NOM = "liaison.json"
# Ce qu'une entrée automatique reprend de l'annonce de Forge, à chaque changement.
DE_L_ANNONCE = ("url", "jeton_fichier", "entete_jeton", "entetes")
SPECIALITE_3D = re.compile(r"\b3d\b|impression|modél|modeli|cao\b|imprim", re.I)


def notre_annonce() -> Path:
    return applications.dossier() / NOM


def annonce_forge() -> Path:
    """Là où Forge pose son annonce, comme il le calcule lui-même (contrat, section 0). GUILDE_LIAISON_FORGE : un
    Forge d'essai (ou les tests) annonce ailleurs que celui de l'utilisateur."""
    if os.environ.get("GUILDE_LIAISON_FORGE"):
        return Path(os.environ["GUILDE_LIAISON_FORGE"]).expanduser()
    if systeme.WINDOWS:          # même règle que nos propres réglages : <LOCALAPPDATA>\<Appli>\reglages
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Forge" / "reglages" / NOM
    xdg = os.environ.get("XDG_CONFIG_HOME", "")
    base = Path(xdg) if sys.platform != "darwin" and os.path.isabs(xdg) else Path.home() / ".config"
    return base / "forge" / NOM


def _ecrire_prive(chemin: Path, texte: str) -> None:
    """Écrit à côté en 0600 puis renomme : jamais lisible par un autre compte, jamais à moitié écrit."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name(f".{chemin.name}.{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(texte)
            f.flush()
            os.fsync(f.fileno())
        systeme.remplacer(tmp, chemin)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def annoncer(port: int) -> Path:
    """Notre annonce, réécrite à chaque démarrage : l'adresse locale réellement écoutée et le chemin de chaque jeton."""
    d = applications.dossier()
    annonce = {"contrat": CONTRAT, "application": "flamou", "nom": PRODUIT, "url": f"http://127.0.0.1:{port}",
               "jetons": {app: str(d / f"jeton-{app}") for app in applications.APPLICATIONS}, "maj_le": maintenant()}
    f = notre_annonce()
    _ecrire_prive(f, json.dumps(annonce, ensure_ascii=False, indent=2) + "\n")
    return f


def lire_annonce_forge() -> dict | None:
    """L'annonce de Forge si elle est lisible et du bon contrat ; sinon None (rien à brancher)."""
    try:
        a = json.loads(annonce_forge().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(a, dict) or a.get("contrat") != CONTRAT or a.get("application") != "forge":
        return None
    mcp = a.get("mcp")
    if not isinstance(mcp, dict) or not _ici(str(mcp.get("url") or "")):
        return None
    return a


def _ici(url: str) -> bool:
    """Seulement une adresse de ce PC : une annonce ne peut pas envoyer les agents (et leur jeton) ailleurs."""
    return bool(re.match(r"^https?://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?/", url))


def _liste(x) -> list[str]:
    return [str(v) for v in x] if isinstance(x, list) else []


def _union(a: list[str], b: list[str]) -> list[str]:
    return a + [x for x in b if x not in a]


def _meme_url(a: str, b: str) -> bool:
    return a.rstrip("/") == b.rstrip("/")


def agents_3d(cartes: dict[str, dict]) -> list[str]:
    """Les agents d'une nouvelle entrée : le Modeleur s'il existe, et ceux dont la spécialité touche à la 3D."""
    return [x for x, c in cartes.items() if x == "modeleur" or SPECIALITE_3D.search(str(c.get("specialite") or ""))]


def entree_forge(annonce: dict, avant: dict | None, cartes: dict[str, dict]) -> dict | None:
    """La nouvelle entrée « forge » d'outils-mcp.yaml, ou None s'il ne faut pas y toucher (section 3 du contrat)."""
    mcp = annonce["mcp"]
    venu = {"url": str(mcp["url"]), "jeton_fichier": str(mcp.get("jeton_fichier") or ""),
            "entete_jeton": str(mcp.get("entete_jeton") or ""), "entetes": dict(mcp.get("entetes") or {})}
    venu = {k: v for k, v in venu.items() if v}
    conseilles, sensibles = _liste(annonce.get("conseilles")), _liste(annonce.get("sensibles"))
    if avant is None:
        e = {"auto": True, "description": str(annonce.get("description") or "Studio 3D Forge"), **venu,
             "agents": agents_3d(cartes), "sensibles": sensibles, "prefixe": "forge3d", "natifs": conseilles}
        return e
    if not isinstance(avant, dict) or avant.get("auto") is False:
        return None                                       # reprise à la main : on n'y touche plus
    if "auto" not in avant:
        if not _meme_url(str(avant.get("url") or ""), venu["url"]):
            return None                                   # une entrée « forge » qui mène ailleurs : pas la nôtre
        # Faite à la main et menant déjà à Forge : on la prend en charge en gardant tout ce que l'utilisateur a ajouté.
        e = {"auto": True, **avant, **venu}
        e["natifs"] = _union(_liste(avant.get("natifs")), conseilles)
    else:
        e = {**avant, **venu, "natifs": conseilles}
        if not _liste(avant.get("agents")):
            if a3d := agents_3d(cartes):                  # entrée auto créée avant le premier agent 3D : on le rattache
                e["agents"] = a3d
    e.setdefault("prefixe", "forge3d")
    e.setdefault("agents", [])                            # une liste déjà remplie n'est jamais écrasée
    e["sensibles"] = _union(_liste(avant.get("sensibles")), sensibles)       # on n'en retire jamais rien
    return e if e != avant else None


def brancher_forge(fichier: Path, cartes: dict[str, dict]) -> bool:
    """Tient l'entrée « forge » d'outils-mcp.yaml à jour d'après l'annonce de Forge. Vrai si le fichier a changé."""
    annonce = lire_annonce_forge()
    if annonce is None:
        return False
    texte = fichier.read_text(encoding="utf-8") if fichier.exists() else ""
    try:
        c = yaml.safe_load(texte) or {} if texte else {}
    except yaml.YAMLError:
        return False                                      # fichier abîmé : l'utilisateur le corrige, on ne l'écrase pas
    if not isinstance(c, dict):
        return False
    neuf = entree_forge(annonce, c.get("forge"), cartes)
    if neuf is None:
        return False
    c["forge"] = neuf
    from ..mcp import EXEMPLE
    from ..permissions import avec_entete
    from ..fichiers import ecrire_atomique
    ecrire_atomique(fichier, avec_entete(texte or EXEMPLE, c))
    return True


class Veille:
    """Rebranche Forge au démarrage, puis à chaque changement de son annonce ou des agents 3D."""

    def __init__(self, fichier: Path, cartes):
        self.fichier, self.cartes = fichier, cartes
        self._vu: tuple[float | None, tuple[str, ...]] = (-1.0, ())

    def _date(self) -> float | None:
        try:
            return annonce_forge().stat().st_mtime
        except OSError:
            return None

    def verifier(self) -> bool:
        d = self._date()
        cartes = self.cartes() if d is not None else {}
        cle = (d, tuple(agents_3d(cartes)))
        if cle == self._vu:
            return False
        self._vu = cle
        return d is not None and brancher_forge(self.fichier, cartes)
