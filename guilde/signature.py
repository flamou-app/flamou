"""La fiche signée d'une version : ce qu'elle contient, et la preuve qu'elle vient bien des auteurs.

Fiche (flamou-mise-a-jour.json), et à côté sa signature Ed25519 en base64 (même nom + « .sig ») :
  {"format": 1, "produit": "flamou", "version": "0.1.0-beta.2", "date": "2026-12-24", "nouveautes": {"fr": ["…"], "en": ["…"]},
   "paquets": {"windows": {"nom": "…", "taille": 1, "sha256": "…"}, "appimage": {…}, "deb": {…}}}
Une rubrique inconnue est ignorée : la fiche pourra porter autre chose plus tard (la liste des modèles, par exemple).

La signature est vérifiée sur les octets reçus, avant de les lire. Ce module ne dépend de rien d'autre dans Flamou que des clés : le
programme qui installe le .deb en administrateur s'en sert aussi (mise_a_jour_root.py).
"""

import base64
import binascii
import hashlib
import json
import re
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import mise_a_jour_source as source

FICHE = "flamou-mise-a-jour.json"
SIGNATURE = FICHE + ".sig"
ENTETE = b"flamou-mise-a-jour-1\n"          # ce qui est signé : cet en-tête puis la fiche. Une signature faite pour autre chose ne sert à rien ici
FORMAT = 1
FICHE_MAX, SIGNATURE_MAX = 256 * 1024, 1024
GENRES = ("windows", "appimage", "deb")
PAQUET_MAX = 1 << 30
_VERSION = re.compile(r"(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})(?:-(beta|rc)\.([1-9]\d{0,5}))?")
_RANGS = {"beta": 0, "rc": 1, None: 2}


class Refusee(ValueError):
    """Cette mise à jour n'est pas sûre, ou pas pour nous : on n'y touche pas."""


def ordre(version: str) -> tuple:
    """Pour comparer : 0.1.0-beta.1 < 0.1.0-beta.2 < 0.1.0-rc.1 < 0.1.0. Toute autre écriture est refusée."""
    m = _VERSION.fullmatch(version) if isinstance(version, str) else None
    if m is None:
        raise Refusee("numéro de version illisible")
    return (int(m[1]), int(m[2]), int(m[3]), _RANGS[m[4]], int(m[5] or 0))


def preversion(version: str) -> bool:
    return ordre(version)[3] < 2


def verifier(fiche: bytes, signature: bytes, cles=None) -> None:
    """Lève Refusee si aucune de nos clés n'a signé exactement ces octets."""
    if len(fiche) > FICHE_MAX or len(signature) > SIGNATURE_MAX:
        raise Refusee("la fiche de cette mise à jour est trop grosse : refusée, par sécurité")
    try:
        brute = base64.b64decode(signature.strip(), validate=True)
    except (binascii.Error, ValueError):
        brute = b""
    for cle in source.CLES if cles is None else cles:
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(cle, validate=True)).verify(brute, ENTETE + fiche)
            return
        except (InvalidSignature, ValueError):
            continue
    raise Refusee("la signature de cette mise à jour n'est pas la bonne : refusée, par sécurité")


def lire(fiche: bytes, signature: bytes, cles=None) -> dict:
    """La fiche, une fois sa signature vérifiée, réduite à ce qu'on connaît et dont la forme est exacte."""
    verifier(fiche, signature, cles)
    try:
        d = json.loads(fiche)
        if d["format"] != FORMAT:
            raise Refusee("cette mise à jour demande une version plus récente de Flamou : télécharge-la depuis le site")
        if d["produit"] != "flamou":
            raise Refusee("cette mise à jour n'est pas pour Flamou")
        ordre(d["version"])
        nouveautes = {lg: [str(x)[:400] for x in d["nouveautes"].get(lg) or []][:20] for lg in ("fr", "en")}
        paquets = {}
        for genre in GENRES:
            if genre in d["paquets"]:
                p = d["paquets"][genre]
                nom, taille, empreinte = p["nom"], p["taille"], p["sha256"]
                if not (re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", nom) and type(taille) is int and 0 < taille <= PAQUET_MAX
                        and re.fullmatch(r"[0-9a-f]{64}", empreinte)):
                    raise Refusee("la fiche de cette mise à jour est mal faite : refusée, par sécurité")
                paquets[genre] = {"nom": nom, "taille": taille, "sha256": empreinte}
        return {"version": d["version"], "date": str(d["date"])[:10], "nouveautes": nouveautes, "paquets": paquets}
    except Refusee:
        raise
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise Refusee("la fiche de cette mise à jour est mal faite : refusée, par sécurité") from e


def controler(fichier: Path, attendu: dict) -> None:
    """Taille et empreinte, relues sur le disque."""
    h, taille = hashlib.sha256(), 0
    try:
        with open(fichier, "rb") as f:
            while bloc := f.read(1 << 20):
                taille += len(bloc)
                if taille > attendu["taille"]:
                    break
                h.update(bloc)
    except OSError as e:
        raise Refusee("le fichier de la mise à jour a disparu : recommence") from e
    if taille != attendu["taille"] or h.hexdigest() != attendu["sha256"]:
        raise Refusee("le fichier de la mise à jour a été modifié ou est incomplet : refusé, par sécurité")
