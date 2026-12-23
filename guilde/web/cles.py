"""Déverrouillage par empreinte (clés d'accès / passkeys, norme WebAuthn).

Un appareil appairé peut enregistrer une clé d'accès : la clé privée reste dans le téléphone et
ne s'utilise qu'après l'empreinte (vérification de l'utilisateur exigée). Dès qu'un appareil a une
clé, il doit être déverrouillé pour utiliser Guilde ; le déverrouillage dure 12 heures.
La vérification cryptographique est faite par la bibliothèque webauthn (Duo Labs).
"""

import time

from webauthn import (generate_authentication_options, generate_registration_options, options_to_json,
                      verify_authentication_response, verify_registration_response)
from webauthn.helpers import base64url_to_bytes
from webauthn.helpers.structs import (AuthenticatorAttachment, AuthenticatorSelectionCriteria,
                                      PublicKeyCredentialDescriptor, ResidentKeyRequirement,
                                      UserVerificationRequirement)

from ..produit import PRODUIT
from ..base import Base
from ..fichiers import maintenant

DUREE_DEVERROUILLAGE = 12 * 3600
DUREE_DEFI = 300


class Cles:
    def __init__(self, base: Base):
        self.base = base

    # --- état ---------------------------------------------------------------

    def a_une_cle(self, appareil: int) -> bool:
        return bool(self.base.un("SELECT 1 FROM cles_acces WHERE appareil=?", (appareil,)))

    def deverrouille(self, appareil: int) -> bool:
        r = self.base.un("SELECT jusqua FROM deverrouillages WHERE appareil=?", (appareil,))
        return bool(r and r["jusqua"] > time.time())

    def empreinte_recente(self, appareil: int, secondes: int = 300) -> bool:
        """Empreinte posée il y a moins de `secondes` (un achat la redemande, même déverrouillé)."""
        r = self.base.un("SELECT jusqua FROM deverrouillages WHERE appareil=?", (appareil,))
        return bool(r and r["jusqua"] - DUREE_DEVERROUILLAGE > time.time() - secondes)

    def verrouille(self, appareil: int) -> bool:
        return self.a_une_cle(appareil) and not self.deverrouille(appareil)

    def verrouiller(self, appareil: int) -> None:
        self.base.x("DELETE FROM deverrouillages WHERE appareil=?", (appareil,))

    # --- défis (à usage unique, 5 minutes) ------------------------------------

    def _garder_defi(self, appareil: int, type_: str, defi: bytes, hote: str) -> None:
        self.base.x("INSERT OR REPLACE INTO defis(appareil, type, defi, hote, expire) VALUES(?,?,?,?,?)",
                    (appareil, type_, defi, hote, time.time() + DUREE_DEFI))

    def _prendre_defi(self, appareil: int, type_: str, hote: str) -> bytes:
        with self.base.transaction():
            r = self.base.cx.execute("SELECT * FROM defis WHERE appareil=? AND type=?", (appareil, type_)).fetchone()
            self.base.cx.execute("DELETE FROM defis WHERE appareil=? AND type=?", (appareil, type_))
        if r is None or r["expire"] < time.time() or r["hote"] != hote:
            raise ValueError("défi expiré : recommence")
        return r["defi"]

    # --- enregistrement d'une clé -------------------------------------------------

    def options_creation(self, appareil: dict, hote: str) -> str:
        existantes = [PublicKeyCredentialDescriptor(id=bytes(r["identifiant"])) for r in self.base.tous(
            "SELECT identifiant FROM cles_acces WHERE appareil=? AND hote=?", (appareil["id"], hote))]
        opts = generate_registration_options(
            rp_id=hote, rp_name=PRODUIT, user_id=f"appareil-{appareil['id']}".encode(),
            user_name=f"{PRODUIT} ({appareil['nom']})", user_display_name=f"{PRODUIT} — {appareil['nom']}",
            authenticator_selection=AuthenticatorSelectionCriteria(
                authenticator_attachment=AuthenticatorAttachment.PLATFORM,
                resident_key=ResidentKeyRequirement.PREFERRED,
                user_verification=UserVerificationRequirement.REQUIRED),
            exclude_credentials=existantes)
        self._garder_defi(appareil["id"], "creation", opts.challenge, hote)
        return options_to_json(opts)

    def creer(self, appareil: dict, hote: str, origine: str, credential: dict) -> None:
        defi = self._prendre_defi(appareil["id"], "creation", hote)
        v = verify_registration_response(credential=credential, expected_challenge=defi, expected_rp_id=hote,
                                         expected_origin=origine, require_user_verification=True)
        self.base.x("INSERT INTO cles_acces(appareil, identifiant, cle_publique, compteur, hote, cree_le) "
                    "VALUES(?,?,?,?,?,?)",
                    (appareil["id"], v.credential_id, v.credential_public_key, v.sign_count, hote, maintenant()))
        self._deverrouiller(appareil["id"])

    # --- déverrouillage --------------------------------------------------------

    def options_connexion(self, appareil: int, hote: str) -> str:
        cles = self.base.tous("SELECT identifiant FROM cles_acces WHERE appareil=? AND hote=?", (appareil, hote))
        if not cles:
            raise ValueError("aucune clé d'accès pour cet appareil à cette adresse")
        opts = generate_authentication_options(
            rp_id=hote, allow_credentials=[PublicKeyCredentialDescriptor(id=bytes(r["identifiant"])) for r in cles],
            user_verification=UserVerificationRequirement.REQUIRED)
        self._garder_defi(appareil, "connexion", opts.challenge, hote)
        return options_to_json(opts)

    def verifier(self, appareil: int, hote: str, origine: str, credential: dict) -> None:
        defi = self._prendre_defi(appareil, "connexion", hote)
        ident = base64url_to_bytes(str(credential.get("rawId") or credential.get("id") or ""))
        r = self.base.un("SELECT * FROM cles_acces WHERE appareil=? AND identifiant=?", (appareil, ident))
        if r is None:
            raise ValueError("clé d'accès inconnue pour cet appareil")
        v = verify_authentication_response(credential=credential, expected_challenge=defi, expected_rp_id=hote,
                                           expected_origin=origine, credential_public_key=bytes(r["cle_publique"]),
                                           credential_current_sign_count=r["compteur"],
                                           require_user_verification=True)
        self.base.x("UPDATE cles_acces SET compteur=? WHERE id=?", (v.new_sign_count, r["id"]))
        self._deverrouiller(appareil)

    def _deverrouiller(self, appareil: int) -> None:
        self.base.x("INSERT OR REPLACE INTO deverrouillages(appareil, jusqua) VALUES(?,?)",
                    (appareil, time.time() + DUREE_DEVERROUILLAGE))

    def retirer(self, appareil: int) -> None:
        self.base.x("DELETE FROM cles_acces WHERE appareil=?", (appareil,))
        self.verrouiller(appareil)
