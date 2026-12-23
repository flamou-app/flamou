"""Applications de ce PC qui parlent aux agents de Guilde (Forge : son onglet Agent).

Une application a un jeton, créé au démarrage de Guilde s'il n'existe pas, dans ~/.config/guilde/jeton-<application>
(lisible par l'utilisateur seul) ; la base n'en garde que l'empreinte. Le jeton ne sert que depuis ce PC (127.0.0.1)
et seulement pour les agents qui ont droit au serveur d'outils du même nom (donnees/outils-mcp.yaml : un agent
branché à Forge peut être joint depuis Forge). Ce qu'une application envoie arrive dans la conversation privée de
l'agent, comme un message de l'utilisateur : même mémoire, même personnalité, mêmes cartes de validation.
"""

import hashlib
import hmac
import os
import secrets
from pathlib import Path

from .. import systeme

APPLICATIONS = ("forge",)


def dossier() -> Path:
    return Path(os.environ.get("GUILDE_CONFIG_APPS") or systeme.dossier_reglages()).expanduser()


def _empreinte(jeton: str) -> str:
    return hashlib.sha256(jeton.encode()).hexdigest()


def preparer(base) -> None:
    """Crée le jeton de chaque application s'il manque ; la base suit le fichier (source de vérité)."""
    d = dossier()
    d.mkdir(parents=True, exist_ok=True)
    for app in APPLICATIONS:
        f = d / f"jeton-{app}"
        if not f.exists():
            fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as sortie:
                sortie.write(secrets.token_urlsafe(32))
        base.ecrire_etat(f"jeton_app:{app}", _empreinte(f.read_text().strip()))


def application(base, jeton: str | None) -> str | None:
    if not jeton:
        return None
    e = _empreinte(jeton.strip())
    return next((app for app in APPLICATIONS
                 if hmac.compare_digest(e, base.lire_etat(f"jeton_app:{app}", "") or "")), None)
