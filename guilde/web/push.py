"""Notifications quand l'application est fermée (Web Push, RFC 8030 / 8291 / 8292).

Le navigateur du téléphone donne une adresse d'abonnement chez son service de push (Google pour
Chrome et Opera). Guilde y envoie un message **chiffré de bout en bout** (RFC 8291 : seul le
téléphone peut le lire) et signé avec la clé VAPID de Guilde (RFC 8292). Par principe, le message
ne contient que le strict minimum (« Chef t'a répondu dans atelier »), jamais le texte des agents.
Exception : un rappel dit ce que l'utilisateur a demandé de lui rappeler (web/rappels.py, qui le masque quand il faut).

Écrit avec cryptography et httpx plutôt qu'avec pywebpush, qui tirerait aiohttp, requests et une
dizaine d'autres paquets pour ces quelques lignes.
"""

import base64
import json
import os
import time
from urllib.parse import urlparse

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from ..base import Base
from ..fichiers import maintenant


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def de_b64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _hkdf(sel: bytes, ikm: bytes, info: bytes, longueur: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=longueur, salt=sel, info=info).derive(ikm)


def point(cle_publique) -> bytes:
    return cle_publique.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def chiffrer(message: bytes, p256dh: str, auth: str) -> bytes:
    """Chiffrement « aes128gcm » de RFC 8291, en un seul enregistrement."""
    ua_public = de_b64u(p256dh)
    secret_auth = de_b64u(auth)
    ephemere = ec.generate_private_key(ec.SECP256R1())
    as_public = point(ephemere.public_key())
    partage = ephemere.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public))
    ikm = _hkdf(secret_auth, partage, b"WebPush: info\x00" + ua_public + as_public, 32)
    sel = os.urandom(16)
    cek = _hkdf(sel, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(sel, ikm, b"Content-Encoding: nonce\x00", 12)
    chiffre = AESGCM(cek).encrypt(nonce, message + b"\x02", None)   # \x02 : dernier enregistrement
    return sel + (4096).to_bytes(4, "big") + bytes([len(as_public)]) + as_public + chiffre


class Push:
    def __init__(self, base: Base, contact: str):
        self.base = base
        self.contact = contact            # « sub » VAPID : l'adresse de Guilde
        self._cle = None

    # --- clé VAPID (créée une fois, gardée dans la base) ------------------------

    def cle(self) -> ec.EllipticCurvePrivateKey:
        if self._cle is None:
            pem = self.base.lire_etat("vapid_prive")
            if pem is None:
                cle = ec.generate_private_key(ec.SECP256R1())
                pem = cle.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()).decode()
                self.base.ecrire_etat("vapid_prive", pem)
            self._cle = serialization.load_pem_private_key(pem.encode(), password=None)
        return self._cle

    def cle_publique(self) -> str:
        return b64u(point(self.cle().public_key()))

    def jeton_vapid(self, endpoint: str) -> str:
        u = urlparse(endpoint)
        entete = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
        corps = b64u(json.dumps({"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600,
                                 "sub": self.contact}).encode())
        signe = f"{entete}.{corps}".encode()
        r, s = decode_dss_signature(self.cle().sign(signe, ec.ECDSA(hashes.SHA256())))
        return f"{entete}.{corps}.{b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"

    # --- abonnements ---------------------------------------------------------------

    def abonner(self, appareil: int, abonnement: dict) -> None:
        endpoint = str(abonnement.get("endpoint", ""))
        cles = abonnement.get("keys") or {}
        if not endpoint.startswith("https://") or not cles.get("p256dh") or not cles.get("auth"):
            raise ValueError("abonnement push invalide")
        self.base.x("INSERT OR REPLACE INTO abonnements_push(endpoint, appareil, p256dh, auth, cree_le) VALUES(?,?,?,?,?)",
                    (endpoint, appareil, cles["p256dh"], cles["auth"], maintenant()))

    def desabonner(self, appareil: int) -> None:
        self.base.x("DELETE FROM abonnements_push WHERE appareil=?", (appareil,))

    def abonne(self, appareil: int) -> bool:
        return bool(self.base.un("SELECT 1 FROM abonnements_push WHERE appareil=?", (appareil,)))

    # --- envoi ---------------------------------------------------------------------

    def envoyer(self, appareils: list[int], titre: str, corps: str, url: str = "/", plus: dict | None = None) -> int:
        """Envoie à tous les abonnements des appareils donnés ; renvoie le nombre de réussites. plus : boutons et étiquette (rappels)."""
        message = json.dumps({"titre": titre, "corps": corps, "url": url, **(plus or {})}, ensure_ascii=False).encode()
        marques = ",".join("?" * len(appareils)) or "NULL"
        reussis = 0
        for a in self.base.tous(f"SELECT * FROM abonnements_push WHERE appareil IN ({marques})", tuple(appareils)):
            try:
                r = httpx.post(a["endpoint"], content=chiffrer(message, a["p256dh"], a["auth"]), timeout=15.0, headers={
                    "Authorization": f"vapid t={self.jeton_vapid(a['endpoint'])}, k={self.cle_publique()}",
                    "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                    "TTL": "86400", "Urgency": "high"})
            except httpx.HTTPError:
                continue
            if r.status_code in (404, 410):          # abonnement expiré : on l'oublie
                self.base.x("DELETE FROM abonnements_push WHERE endpoint=?", (a["endpoint"],))
            elif r.status_code < 300:
                reussis += 1
        return reussis
