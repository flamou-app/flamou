"""Écritures sûres (jamais de fichier à moitié écrit) et JSON à format fixe."""

import json
import os
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from . import systeme

FUSEAU = systeme.fuseau()
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]


def maintenant() -> str:
    return datetime.now(FUSEAU).isoformat(timespec="seconds")


def date_lisible(iso: str | None = None) -> str:
    d = datetime.fromisoformat(iso) if iso else datetime.now(FUSEAU)
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]} {d.year}, {d:%H:%M}"


def json_canonique(obj) -> str:
    """Toujours le même texte pour le même objet : clés triées, espaces fixes.

    Indispensable au cache du modèle local : un résultat d'outil réécrit différemment
    au tour suivant ferait relire tout le contexte.
    """
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def ecrire_atomique(chemin: Path, texte: str) -> None:
    """Écrit à côté puis renomme : une coupure de courant laisse l'ancien ou le nouveau, jamais un mélange."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name(f".{chemin.name}.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:      # Windows compris : git et WSL relisent ces fichiers
        f.write(texte)
        f.flush()
        os.fsync(f.fileno())
    systeme.remplacer(tmp, chemin)
    systeme.graver_dossier(chemin.parent)


@contextmanager
def verrou(chemin: Path, bloquant: bool = True):
    """Verrou entre processus (fichier). Lève BlockingIOError si non bloquant et déjà pris."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    f = open(chemin, "a+")
    try:
        systeme.verrouiller(f, bloquant)
        try:
            yield
        finally:
            systeme.deverrouiller(f)
    finally:
        f.close()
