"""Télécharger un gros fichier sans jamais recommencer pour rien : une coupure reprend où elle en était (même après un
redémarrage), et le fichier n'est gardé que si son empreinte est la bonne.

Le fichier en cours s'appelle « nom.part » ; il prend son vrai nom une fois complet et vérifié.
"""

import hashlib
import time
from pathlib import Path
from typing import Callable

import httpx

from . import systeme

BLOC = 1 << 20
ATTENTES = (2, 5, 15, 30, 60, 120)      # secondes entre deux essais sans aucun progrès, puis on abandonne (reprise possible)


class Arrete(Exception):
    """L'utilisateur a annulé, ou le programme s'arrête : le morceau déjà reçu reste là."""


class ErreurTelechargement(Exception):
    """Dit en clair pourquoi le fichier n'est pas arrivé."""


def partiel(cible: Path) -> Path:
    return cible.with_name(cible.name + ".part")


def deja_recu(cible: Path) -> int:
    if cible.exists():
        return cible.stat().st_size
    p = partiel(cible)
    return p.stat().st_size if p.exists() else 0


def telecharger(http: httpx.Client, url: str, cible: Path, taille: int = 0, sha256: str = "",
                avance: Callable[[int], None] = lambda total: None, stop: Callable[[], bool] = lambda: False,
                attentes=ATTENTES) -> None:
    """avance(octets de ce fichier reçus en tout). taille et sha256 : ce qui est attendu, quand on le sait."""
    if cible.exists():
        return
    cible.parent.mkdir(parents=True, exist_ok=True)
    p = partiel(cible)
    if taille and p.exists() and p.stat().st_size > taille:
        p.unlink()
    empreinte, recu, rates = hashlib.sha256(), 0, 0
    if p.exists():                              # reprise : l'empreinte porte aussi sur ce qui est déjà là
        with open(p, "rb") as f:
            while bloc := f.read(BLOC):
                if stop():
                    raise Arrete()
                empreinte.update(bloc)
                recu += len(bloc)
        avance(recu)
    while not (taille and recu == taille):
        avant = recu
        try:
            with http.stream("GET", url, headers={"Range": f"bytes={recu}-"} if recu else {}, timeout=httpx.Timeout(60.0)) as r:
                if r.status_code == 416 and not taille:
                    break                       # rien après ce qu'on a : le fichier est complet
                if r.status_code in (408, 429) or r.status_code >= 500:
                    raise httpx.ReadError(f"le site répond {r.status_code}")
                if r.status_code >= 400:
                    raise ErreurTelechargement({404: "ce fichier n'existe plus sur le site"}.get(
                        r.status_code, f"le site refuse ce téléchargement ({r.status_code})"))
                if recu and r.status_code != 206:                  # le site ne sait pas reprendre : on repart du début
                    empreinte, recu = hashlib.sha256(), 0
                annonce = int(r.headers.get("content-length") or 0)
                fin = taille or (recu + annonce if annonce else 0)
                with open(p, "ab" if recu else "wb") as sortie:
                    for bloc in r.iter_bytes():             # au fil de l'eau : une coupure ne perd rien de ce qui est arrivé
                        if stop():
                            raise Arrete()
                        sortie.write(bloc)
                        empreinte.update(bloc)
                        recu += len(bloc)
                        avance(recu)
                        if taille and recu > taille:            # plus long que prévu : inutile de remplir le disque
                            break
                if fin and recu < fin:
                    raise httpx.ReadError("connexion coupée")
                if not taille:
                    break
                if recu > taille:
                    break
        except httpx.HTTPError as e:
            rates = 0 if recu > avant else rates + 1
            if rates >= len(attentes):
                raise ErreurTelechargement("la connexion est coupée : ce qui est déjà reçu est gardé, tu peux reprendre") from e
            limite = time.monotonic() + attentes[rates]
            while time.monotonic() < limite:
                if stop():
                    raise Arrete()
                time.sleep(min(0.2, attentes[rates]))
    if (taille and recu != taille) or (sha256 and empreinte.hexdigest() != sha256):
        p.unlink(missing_ok=True)
        raise ErreurTelechargement("le fichier reçu n'est pas celui attendu (empreinte différente) : il a été effacé, par sécurité")
    systeme.remplacer(p, cible)
