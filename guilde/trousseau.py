"""Trousseau : mots de passe et jetons, rangés dans le trousseau du système : celui de la session sous Linux (GNOME, KDE, via
Secret Service), le Gestionnaire d'identification sous Windows.

Le modèle ne voit jamais un secret : aucun outil ne le lit, rien n'est écrit dans les prompts, le
journal ou l'audit. Seul le code des connecteurs (Gmail…) le lit, au moment de s'en servir.

GUILDE_TROUSSEAU=memoire : trousseau en mémoire (tests), jamais le vrai.
"""

import os
import re
import secrets
import time

from . import systeme
from .produit import PRODUIT

CLE = re.compile(r"^[a-z0-9][a-z0-9_.:-]{0,80}$")


class TrousseauMemoire:
    def __init__(self):
        self._d: dict[str, str] = {}

    def mettre(self, cle: str, valeur: str) -> None:
        self._d[_cle(cle)] = valeur

    def lire(self, cle: str) -> str | None:
        return self._d.get(cle)

    def retirer(self, cle: str) -> bool:
        return self._d.pop(cle, None) is not None

    def lister(self) -> list[str]:
        return sorted(self._d)


class TrousseauSysteme:
    """Une entrée par secret dans la collection par défaut, attributs {application: guilde, espace, cle}."""

    def __init__(self, espace: str):
        self.espace = espace

    def _collection(self):
        import secretstorage
        col = secretstorage.get_default_collection(secretstorage.dbus_init())
        if col.is_locked():
            col.unlock()
            if col.is_locked():
                raise ValueError("le trousseau système est verrouillé : ouvre ta session")
        return col

    def _attributs(self, cle: str) -> dict:
        return {"application": "guilde", "espace": self.espace, "cle": cle}

    def mettre(self, cle: str, valeur: str) -> None:
        self._collection().create_item(f"{PRODUIT} : {_cle(cle)}", self._attributs(cle), valeur.encode(), replace=True)

    def lire(self, cle: str) -> str | None:
        items = list(self._collection().search_items(self._attributs(cle)))
        return items[0].get_secret().decode() if items else None

    def retirer(self, cle: str) -> bool:
        items = list(self._collection().search_items(self._attributs(cle)))
        for i in items:
            i.delete()
        return bool(items)

    def lister(self) -> list[str]:
        col = self._collection()
        return sorted(i.get_attributes().get("cle", "?")
                      for i in col.search_items({"application": "guilde", "espace": self.espace}))


class TrousseauWindows:
    """Une entrée « guilde/<espace>/<clé> » par secret. Windows limite chacune à 2 560 octets : un secret plus long (un jeton de
    connexion) est coupé en parties, écrites avant l'entrée qui les annonce ; une coupure laisse donc l'ancien ou le nouveau."""

    TAILLE = 2560

    def __init__(self, espace: str, coffre=None):
        self.prefixe = f"guilde/{espace}/"
        self.coffre = coffre or CoffreWindows()

    def mettre(self, cle: str, valeur: str) -> None:
        nom, octets = self.prefixe + _cle(cle), valeur.encode()
        anciennes = self._parties(cle)
        if len(octets) < self.TAILLE:
            self.coffre.ecrire(nom, b"=" + octets)
        else:
            lot, morceaux = secrets.token_hex(4), [octets[i:i + self.TAILLE] for i in range(0, len(octets), self.TAILLE)]
            for i, m in enumerate(morceaux):
                self.coffre.ecrire(f"{nom}/{lot}/{i}", m)
            self.coffre.ecrire(nom, f"+{lot} {len(morceaux)}".encode())
        for x in anciennes:
            self.coffre.retirer(x)

    def lire(self, cle: str) -> str | None:
        for _ in range(3):                       # remplacé pendant la lecture : on relit
            tete = self.coffre.lire(self.prefixe + cle)
            if tete is None:
                return None
            if tete[:1] == b"=":
                return tete[1:].decode()
            lot, n = tete[1:].decode().split()
            morceaux = [self.coffre.lire(f"{self.prefixe}{cle}/{lot}/{i}") for i in range(int(n))]
            if None not in morceaux:
                return b"".join(morceaux).decode()
            time.sleep(0.05)
        return None

    def retirer(self, cle: str) -> bool:
        parties = self._parties(cle)
        fait = self.coffre.retirer(self.prefixe + cle)
        for x in parties:
            self.coffre.retirer(x)
        return fait

    def lister(self) -> list[str]:
        noms = (n[len(self.prefixe):] for n in self.coffre.lister(self.prefixe))
        return sorted(n for n in noms if "/" not in n)

    def _parties(self, cle: str) -> list[str]:
        return self.coffre.lister(f"{self.prefixe}{cle}/")


class CoffreWindows:
    """Le Gestionnaire d'identification, par ses fonctions officielles (advapi32). Lié au compte Windows de l'utilisateur."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes as w
        self.c = ctypes

        class Entree(ctypes.Structure):
            _fields_ = [("Flags", w.DWORD), ("Type", w.DWORD), ("TargetName", w.LPWSTR), ("Comment", w.LPWSTR),
                        ("LastWritten", w.FILETIME), ("CredentialBlobSize", w.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
                        ("Persist", w.DWORD), ("AttributeCount", w.DWORD), ("Attributes", ctypes.c_void_p),
                        ("TargetAlias", w.LPWSTR), ("UserName", w.LPWSTR)]
        self.Entree, p = Entree, ctypes.POINTER(Entree)
        self.p = p
        self.a = a = ctypes.WinDLL("advapi32", use_last_error=True)
        a.CredWriteW.argtypes, a.CredWriteW.restype = [p, w.DWORD], w.BOOL
        a.CredReadW.argtypes, a.CredReadW.restype = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.POINTER(p)], w.BOOL
        a.CredDeleteW.argtypes, a.CredDeleteW.restype = [w.LPCWSTR, w.DWORD, w.DWORD], w.BOOL
        a.CredEnumerateW.argtypes = [w.LPCWSTR, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.POINTER(ctypes.POINTER(p))]
        a.CredEnumerateW.restype = w.BOOL
        a.CredFree.argtypes, a.CredFree.restype = [ctypes.c_void_p], None

    def _absent(self) -> bool:
        """Après un échec. Vrai : cette entrée n'existe pas. Tout autre échec est dit, sans jamais citer le secret."""
        erreur = self.c.get_last_error()
        if erreur == 1168:                       # ERROR_NOT_FOUND
            return True
        raise ValueError(f"le Gestionnaire d'identification de Windows refuse (erreur {erreur}) : ferme puis rouvre ta session")

    def ecrire(self, nom: str, octets: bytes) -> None:
        tampon = self.c.create_string_buffer(octets, len(octets))
        e = self.Entree(Type=1, TargetName=nom, CredentialBlobSize=len(octets), Persist=2, UserName=PRODUIT,
                        CredentialBlob=self.c.cast(tampon, self.c.POINTER(self.c.c_char)))      # générique, gardé sur ce PC
        if not self.a.CredWriteW(self.c.byref(e), 0):
            self._absent()
            raise ValueError("le Gestionnaire d'identification de Windows n'a pas gardé ce mot de passe")

    def lire(self, nom: str) -> bytes | None:
        p = self.p()
        if not self.a.CredReadW(nom, 1, 0, self.c.byref(p)):
            return None if self._absent() else b""
        try:
            return self.c.string_at(p.contents.CredentialBlob, p.contents.CredentialBlobSize)
        finally:
            self.a.CredFree(p)

    def retirer(self, nom: str) -> bool:
        return bool(self.a.CredDeleteW(nom, 1, 0)) or not self._absent()

    def lister(self, prefixe: str) -> list[str]:
        """Les noms seulement. Filtrés ici : le filtre de Windows prendrait un « * » du chemin pour un joker."""
        n, liste = self.c.wintypes.DWORD(), self.c.POINTER(self.p)()
        if not self.a.CredEnumerateW(None, 0, self.c.byref(n), self.c.byref(liste)):
            self._absent()
            return []
        try:
            noms = [liste[i].contents.TargetName for i in range(n.value) if liste[i].contents.Type == 1]
        finally:
            self.a.CredFree(liste)
        return [x for x in noms if x and x.startswith(prefixe)]


def _cle(cle: str) -> str:
    if not CLE.match(cle):
        raise ValueError("nom de secret : minuscules, chiffres, . : _ - (ex. google:client_secret)")
    return cle


def ouvrir_trousseau(espace: str):
    if os.environ.get("GUILDE_TROUSSEAU") == "memoire":
        return TrousseauMemoire()
    return TrousseauWindows(espace) if systeme.WINDOWS else TrousseauSysteme(espace)
