"""Qui a le droit d'entrer : appareils appairés (PC, téléphone), codes d'appairage à usage unique.

Guilde a sa propre authentification, même derrière Tailscale : on ne compte jamais seulement
sur le réseau. Un appareil s'appaire avec un code à usage unique (QR code affiché sur le PC,
valable 10 minutes) ; il reçoit un jeton secret gardé dans un cookie inaccessible au JavaScript.
La base ne garde que l'empreinte du jeton. Chaque appareil est révocable depuis le PC.
"""

import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta
from pathlib import Path

from .. import systeme
from ..base import Base
from ..fichiers import maintenant

FICHIER_JETON_OVERLAY = "overlay.jeton"


DUREE_CODE = timedelta(minutes=10)


def empreinte(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


class Acces:
    def __init__(self, base: Base):
        self.base = base

    def creer_code(self, nom: str = "appareil") -> str:
        """Code d'appairage à usage unique (16 caractères), valable 10 minutes."""
        code = base64.b32encode(secrets.token_bytes(10)).decode().rstrip("=")
        expire = (datetime.fromisoformat(maintenant()) + DUREE_CODE).isoformat(timespec="seconds")
        self.base.x("DELETE FROM appairages WHERE expire < ?", (maintenant(),))
        self.base.x("INSERT INTO appairages(code, nom, expire) VALUES(?,?,?)", (empreinte(code), nom.strip()[:40] or "appareil", expire))
        return code

    def appairer(self, code: str, nom: str | None = None) -> tuple[int, str]:
        """Échange un code valide contre un jeton d'appareil. Lève ValueError sinon."""
        h = empreinte(code.strip().upper())
        with self.base.transaction():
            r = self.base.cx.execute("SELECT * FROM appairages WHERE code=?", (h,)).fetchone()
            if r is None or r["utilise"] or r["expire"] < maintenant():
                raise ValueError("code d'appairage invalide ou expiré : demandes-en un nouveau sur le PC")
            self.base.cx.execute("UPDATE appairages SET utilise=1 WHERE code=?", (h,))
            jeton = secrets.token_urlsafe(32)
            n = self.base.cx.execute("INSERT INTO appareils(nom, jeton, cree_le) VALUES(?,?,?)",
                                     ((nom or r["nom"]).strip()[:40], empreinte(jeton), maintenant())).lastrowid
        return n, jeton

    def verifier(self, jeton: str | None) -> dict | None:
        if not jeton:
            return None
        r = self.base.un("SELECT * FROM appareils WHERE jeton=? AND revoque=0", (empreinte(jeton),))
        if r is None:
            return None
        t = maintenant()
        if (r["vu_le"] or "")[:16] != t[:16]:      # au plus une écriture par minute
            self.base.x("UPDATE appareils SET vu_le=? WHERE id=?", (t, r["id"]))
        return {"id": r["id"], "nom": r["nom"]}

    def appareils(self) -> list[dict]:
        return [{"id": r["id"], "nom": r["nom"], "cree_le": r["cree_le"], "vu_le": r["vu_le"]}
                for r in self.base.tous("SELECT * FROM appareils WHERE revoque=0 ORDER BY id")]

    def revoquer(self, n: int) -> None:
        if not self.base.x("UPDATE appareils SET revoque=1 WHERE id=? AND revoque=0", (n,)).rowcount:
            raise ValueError(f"appareil {n} introuvable")


def chemin_jeton_overlay(donnees: Path) -> Path:
    """Emplacement du jeton local lu par la fenêtre transparente Tauri sur ce PC."""
    return donnees / FICHIER_JETON_OVERLAY


def _jeton_overlay_valide(texte: str) -> bool:
    return len(texte) >= 32 and not any(c.isspace() for c in texte)


def assurer_jeton_overlay(donnees: Path) -> str:
    """Lit le jeton d'overlay local ou en crée un neuf (32 octets aléatoires, écriture atomique, droits 0600)."""
    donnees.mkdir(parents=True, exist_ok=True)
    chemin = chemin_jeton_overlay(donnees)
    if chemin.is_file():
        try:
            existant = chemin.read_text(encoding="utf-8").strip()
        except OSError:
            existant = ""
        if _jeton_overlay_valide(existant):
            if not systeme.WINDOWS:
                os.chmod(chemin, 0o600)
            return existant
    jeton = secrets.token_urlsafe(32)
    tmp = donnees / f".{FICHIER_JETON_OVERLAY}.{os.getpid()}.{secrets.token_hex(4)}.tmp"
    try:
        if systeme.WINDOWS:
            tmp.write_text(jeton, encoding="utf-8")
        else:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(jeton)
            os.chmod(tmp, 0o600)
        systeme.remplacer(tmp, chemin)
        if not systeme.WINDOWS:
            os.chmod(chemin, 0o600)
    finally:
        tmp.unlink(missing_ok=True)
    return jeton


def verifier_jeton_overlay(candidat: str | None, attendu: str | None) -> bool:
    """Comparaison en temps constant du jeton local d'overlay."""
    if not candidat or not attendu or not isinstance(candidat, str) or not isinstance(attendu, str):
        return False
    return hmac.compare_digest(candidat, attendu)
