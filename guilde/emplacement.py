"""Où sont les données, et à quel trousseau elles ont droit.

Les données sont séparées du programme : GUILDE_DONNEES si c'est réglé, sinon le dossier « donnees » à côté du programme
quand il contient déjà des conversations (installations d'avant), sinon le dossier standard du système :
- Linux : ~/.local/share/guilde/donnees
- Windows : %LOCALAPPDATA%\\Guilde\\donnees (essayé : docs/ESSAIS-WINDOWS.md)
- macOS : ~/Library/Application Support/Guilde/donnees (pas essayé)

Les mots de passe sont dans le trousseau du système, rangés par « espace ». L'espace d'une Guilde est noté dans ses données
(.espace.json) avec leur chemin : déplacées, elles gardent leurs mots de passe ; copiées ailleurs pour un essai, elles n'y
ont pas droit, parce que l'original est toujours là.
"""

import json
import os
import shutil
from datetime import datetime
from pathlib import Path

from . import systeme
from .fichiers import FUSEAU, ecrire_atomique
from .produit import PRODUIT

MARQUE = ".espace.json"


def standard() -> Path:
    return systeme.dossier_programme() / "donnees"


def trouver(racine: Path) -> Path:
    if choisi := os.environ.get("GUILDE_DONNEES"):
        return Path(choisi).expanduser()
    a_cote = racine / "donnees"
    return a_cote if (a_cote / "guilde.sqlite").exists() else standard()


def _lire(donnees: Path) -> dict:
    try:
        d = json.loads((donnees / MARQUE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) and d.get("espace") and d.get("chemin") else {}


def reconnaitre(donnees: Path) -> str:
    """L'espace de ces données dans le trousseau. À appeler avant de les ouvrir, puis noter()."""
    ici, d = str(donnees.resolve()), _lire(donnees)
    if not d:
        return ici                                   # d'avant : l'espace était leur chemin
    if d["chemin"] == ici:
        return d["espace"]
    return ici if _lire(Path(d["chemin"])).get("espace") == d["espace"] else d["espace"]


def noter(donnees: Path, espace: str) -> bool:
    """Note l'espace et le chemin. Rend vrai si les données viennent d'être déplacées."""
    ici, d = str(donnees.resolve()), _lire(donnees)
    if d == {"espace": espace, "chemin": ici}:
        return False
    ecrire_atomique(donnees / MARQUE, json.dumps({"espace": espace, "chemin": ici}, ensure_ascii=False))
    if not d or d["espace"] != espace:
        return False
    reparer_copies(donnees)
    return True


def reparer_copies(donnees: Path) -> None:
    """Chaque copie de travail d'un dépôt est connue de ce dépôt par son chemin : le lui redire."""
    for copie in sorted((donnees / "copies").glob("*")):
        if (copie / ".git").is_file():
            systeme.courir(["git", "-C", str(copie), "worktree", "repair"], capture_output=True, env=systeme.env_git())


def deplacer(donnees: Path, cible: Path | None = None) -> dict:
    """Déplace toutes les données (Guilde arrêtée). Sur un autre disque, l'original est gardé sous un autre nom."""
    from . import sauvegarde
    donnees, cible = donnees.resolve(), (cible or standard()).expanduser().resolve()
    if not (donnees / "guilde.sqlite").exists():
        raise ValueError(f"aucune donnée de {PRODUIT} dans {donnees}")
    if cible == donnees:
        raise ValueError(f"les données sont déjà dans {cible}")
    if cible.is_relative_to(donnees):
        raise ValueError("le nouveau dossier ne peut pas être dans l'ancien")
    if cible.exists() and (not cible.is_dir() or any(cible.iterdir())):
        raise ValueError(f"{cible} existe déjà et n'est pas vide : choisis un autre dossier")
    sauvegarde.verifier_arretee(donnees)
    espace = reconnaitre(donnees)
    noter(donnees, espace)
    copie = sauvegarde.sauvegarder(donnees, raison="avant-deplacement")
    avant = sauvegarde.comptes(donnees / "guilde.sqlite")
    cible.parent.mkdir(parents=True, exist_ok=True)
    if cible.exists():
        cible.rmdir()
    gardee = None
    try:
        os.rename(donnees, cible)
    except OSError:                                  # autre disque : copier, vérifier, puis seulement écarter l'original
        neuf = cible.with_name(f".{cible.name}-neuf")
        systeme.effacer_dossier(neuf, tant_pis=True)
        try:
            shutil.copytree(donnees, neuf, symlinks=True)
            if sauvegarde.comptes(neuf / "guilde.sqlite") != avant:
                raise ValueError("la copie est incomplète : rien n'a été déplacé")
            os.rename(neuf, cible)
        except BaseException:
            systeme.effacer_dossier(neuf, tant_pis=True)
            raise
        gardee = donnees.with_name(f"{donnees.name}-avant-{datetime.now(FUSEAU):%Y-%m-%d-%Hh%Mm%S}")
        os.rename(donnees, gardee)
    noter(cible, espace)
    return {"donnees": cible, "sauvegarde": cible / copie.relative_to(donnees), "ancienne": gardee}


def changer_reglage(fichier: Path, ancien: Path, nouveau: Path) -> bool:
    """GUILDE_DONNEES dans le fichier du service, s'il désignait l'ancien dossier."""
    if not fichier.exists():
        return False
    lignes = fichier.read_text(encoding="utf-8").splitlines()
    for i, l in enumerate(lignes):
        cle, egal, valeur = l.partition("=")
        if egal and cle.strip() == "GUILDE_DONNEES" and Path(valeur.strip()).expanduser().resolve() == ancien:
            lignes[i] = f"GUILDE_DONNEES={nouveau}"
            droits = fichier.stat().st_mode & 0o777
            ecrire_atomique(fichier, "\n".join(lignes) + "\n")
            fichier.chmod(droits)
            return True
    return False
