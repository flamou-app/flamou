"""Connexion d'un service en ligne (serveur MCP) avec le compte de l'utilisateur : OAuth 2.1 avec PKCE.

L'utilisateur se connecte sur la page du service, dans son navigateur ; le service renvoie un code à usage unique sur une
adresse de ce PC, échangé contre des jetons. Son mot de passe ne passe jamais par ici.

Suivi : MCP 2026-07-28 (autorisation), RFC 9728 et 8414 (trouver où se connecter), 7591 (s'inscrire auprès du service),
8707 (jeton valable pour ce service seulement), 9207 (la réponse vient bien de celui qu'on a interrogé).

Ce qu'annonce un service en ligne n'est pas sûr. Donc : adresses https seulement (sauf un service de ce PC), jamais de
redirection suivie, un service d'internet ne peut pas nous envoyer vers une adresse du réseau de la maison, et un jeton
n'est donné qu'à l'adresse exacte pour laquelle l'utilisateur l'a obtenu.

Tout (jetons, identifiants, adresses) est dans le trousseau, sous « mcp:<service>:compte » : rien dans un fichier.
"""

import base64
import hashlib
import ipaddress
import json
import re
import secrets
import socket
import threading
import time
import urllib.parse

import httpx

from .produit import PRODUIT

DELAI = 20.0
REPONSE_MAX = 256_000
ATTENTE = 600              # secondes pour finir de se connecter sur la page du service
RETOUR = "/retour/connexion"


class ErreurConnexion(ValueError):
    """Dite à l'utilisateur telle quelle."""


class ARefaire(ErreurConnexion):
    """Connexion expirée, retirée, ou jamais faite : l'utilisateur doit se connecter à nouveau."""


def _b64(d: bytes) -> str:
    return base64.urlsafe_b64encode(d).decode().rstrip("=")


def _ips(hote: str) -> list:
    try:
        return [ipaddress.ip_address(hote)]
    except ValueError:
        pass
    try:
        return [ipaddress.ip_address(i[4][0].split("%")[0]) for i in socket.getaddrinfo(hote, None, type=socket.SOCK_STREAM)]
    except (OSError, UnicodeError, ValueError):
        return []


def de_ce_pc(url: str) -> bool:
    """Une adresse de ce PC (127.0.0.1, localhost, ::1), écrite telle quelle."""
    hote = (urllib.parse.urlsplit(url).hostname or "").lower()
    if hote == "localhost" or hote.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(hote).is_loopback
    except ValueError:
        return False


def _prive(url: str) -> bool:
    """Ce PC ou le réseau de la maison."""
    return any(not ip.is_global for ip in _ips(urllib.parse.urlsplit(url).hostname or ""))


def verifier_adresse(url: str, depuis: str | None = None) -> str:
    """L'adresse, si on peut s'y connecter sans risque. depuis : le service qui nous l'a donnée (rien : l'utilisateur)."""
    url = (url or "").strip()
    try:
        u = urllib.parse.urlsplit(url)
        _ = u.port
    except ValueError:
        raise ErreurConnexion("cette adresse n'est pas valable") from None
    if not u.hostname or u.scheme not in ("http", "https") or re.search(r"[\s\x00-\x1f\\]", url):
        raise ErreurConnexion("cette adresse n'est pas valable : elle commence par https://")
    if u.username or u.password:
        raise ErreurConnexion("pas de mot de passe dans l'adresse : il serait écrit en clair")
    if u.scheme == "http" and not de_ce_pc(url):
        raise ErreurConnexion("cette adresse n'est pas protégée : elle doit commencer par https://")
    if depuis is not None and _prive(url) and not _prive(depuis):
        raise ErreurConnexion("ce service renvoie vers une adresse de ton réseau : connexion refusée")
    return urllib.parse.urlunsplit((u.scheme, u.netloc, u.path, u.query, ""))


def _origine(url: str) -> str:
    u = urllib.parse.urlsplit(url)
    return f"{u.scheme}://{u.netloc}".lower()


def entete_auth(valeur: str) -> dict[str, str]:
    """Les paramètres d'un en-tête WWW-Authenticate: Bearer …"""
    m = re.search(r"\bBearer\b(.*)", valeur or "", re.I | re.S)
    if not m:
        return {}
    return {k.lower(): (a or b) for k, a, b in re.findall(r'([\w-]+)\s*=\s*(?:"([^"]*)"|([^\s,]+))', m.group(1))}


def _portees(*textes) -> str:
    """Réunit des listes d'autorisations, sans doublon, dans l'ordre."""
    return " ".join(dict.fromkeys(p for t in textes for p in re.findall(r"[\x21\x23-\x5b\x5d-\x7e]+", t or "")))[:2000]


class ComptesMCP:
    def __init__(self, trousseau, transport: httpx.BaseTransport | None = None):
        self.trousseau = trousseau
        self._http = httpx.Client(timeout=DELAI, follow_redirects=False, transport=transport,
                                  headers={"User-Agent": PRODUIT, "Accept": "application/json"})
        self._en_attente: dict[str, dict] = {}      # état anti-falsification → connexion commencée
        self._memoire: dict[str, dict] = {}
        self._verrous: dict[str, threading.Lock] = {}
        self._verrou = threading.Lock()

    # --- trousseau -----------------------------------------------------------------------------

    def _lire(self, nom: str) -> dict:
        if nom not in self._memoire:
            try:
                self._memoire[nom] = json.loads(self.trousseau.lire(f"mcp:{nom}:compte") or "{}")
            except ValueError:
                self._memoire[nom] = {}
        return self._memoire[nom]

    def _ecrire(self, nom: str, d: dict) -> None:
        self.trousseau.mettre(f"mcp:{nom}:compte", json.dumps(d))
        self._memoire[nom] = d

    def oublier(self, nom: str) -> None:
        self._memoire.pop(nom, None)
        self.trousseau.retirer(f"mcp:{nom}:compte")
        with self._verrou:
            for etat in [e for e, a in self._en_attente.items() if a["nom"] == nom]:
                del self._en_attente[etat]

    def connecte(self, nom: str, url: str) -> bool:
        d = self._lire(nom)
        return d.get("url") == url and bool(d.get("acces") or d.get("refresh"))

    # --- réseau --------------------------------------------------------------------------------

    def _requete(self, methode: str, url: str, **kw) -> tuple[int, httpx.Headers, dict | None]:
        try:
            with self._http.stream(methode, url, **kw) as r:
                corps = bytearray()
                for bout in r.iter_bytes():
                    corps += bout
                    if len(corps) > REPONSE_MAX:
                        raise ErreurConnexion("ce service envoie une réponse trop longue")
                code, entetes = r.status_code, r.headers
        except httpx.HTTPError as e:
            raise ErreurConnexion(f"service injoignable ({type(e).__name__}) : vérifie l'adresse et ta connexion") from e
        try:
            d = json.loads(bytes(corps))
        except ValueError:
            d = None
        return code, entetes, d if isinstance(d, dict) else None

    def _fiche(self, url: str) -> dict | None:
        code, _, d = self._requete("GET", url)
        return d if code == 200 else None

    # --- trouver où se connecter ---------------------------------------------------------------

    def sonder(self, url: str) -> dict | None:
        """Ce service demande-t-il un compte ? None : non, il répond sans. Sinon, ce que dit son refus."""
        corps = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "guilde", "version": "1"}}}
        try:
            # Sans lire la réponse : un service ouvert peut garder le flux ouvert.
            with self._http.stream("POST", url, json=corps, headers={"Accept": "application/json, text/event-stream"}) as r:
                code, entete = r.status_code, r.headers.get("www-authenticate", "")
        except httpx.HTTPError as e:
            raise ErreurConnexion(f"service injoignable ({type(e).__name__}) : vérifie l'adresse et ta connexion") from e
        if code in (401, 403):
            return entete_auth(entete)
        if 300 <= code < 400:
            raise ErreurConnexion("ce service a changé d'adresse : cherche la nouvelle dans son aide")
        if code in (404, 405, 410):
            raise ErreurConnexion("rien ne répond à cette adresse : vérifie-la dans l'aide du service")
        if code >= 500:
            raise ErreurConnexion(f"ce service est en panne (erreur {code}) : réessaie plus tard")
        return None

    def decouvrir(self, url: str, refus: dict | None = None) -> dict:
        """La fiche de connexion du service : où se connecter, quelles autorisations demander."""
        refus = self.sonder(url) or {} if refus is None else refus
        u = urllib.parse.urlsplit(url)
        chemin = u.path.rstrip("/")
        candidats = [refus["resource_metadata"]] if refus.get("resource_metadata") else [
            f"{_origine(url)}/.well-known/oauth-protected-resource{chemin}", f"{_origine(url)}/.well-known/oauth-protected-resource"]
        ressource = None
        for c in dict.fromkeys(candidats):
            if (ressource := self._fiche(verifier_adresse(c, depuis=url))) is not None:
                break
        if ressource is not None:
            # La fiche doit parler de ce service : sinon, elle nous ferait demander un jeton valable ailleurs.
            annonce = str(ressource.get("resource") or "")
            base = annonce.rstrip("/")
            if _origine(annonce) != _origine(url) or not (url.rstrip("/") + "/").startswith(base + "/"):
                raise ErreurConnexion("la fiche de connexion de ce service parle d'un autre service : connexion refusée")
            emetteurs = [e for e in ressource.get("authorization_servers") or [] if isinstance(e, str)]
        else:
            annonce, emetteurs = url, []
        # Services d'avant juin 2025 : pas de fiche, la connexion se fait à leur propre adresse.
        for emetteur in emetteurs[:3] or [_origine(url)]:
            if (fiche := self._emetteur(emetteur, url)) is not None:
                break
        else:
            raise ErreurConnexion("ce service ne dit pas comment s'y connecter avec un compte")
        if "S256" not in (fiche.get("code_challenge_methods_supported") or []):
            raise ErreurConnexion("la connexion de ce service n'est pas assez protégée (PKCE absent) : connexion refusée")
        portees = refus.get("scope") or " ".join(map(str, (ressource or {}).get("scopes_supported") or []))
        if portees and "offline_access" in (fiche.get("scopes_supported") or []):
            portees += " offline_access"                  # rester connecté
        return {"ressource": annonce, "portees": _portees(portees), "emetteur": fiche["issuer"],
                "autorisation": verifier_adresse(str(fiche.get("authorization_endpoint") or ""), depuis=url),
                "echange": verifier_adresse(str(fiche.get("token_endpoint") or ""), depuis=url),
                "inscription": verifier_adresse(str(fiche["registration_endpoint"]), depuis=url)
                if fiche.get("registration_endpoint") else "",
                "retrait": verifier_adresse(str(fiche["revocation_endpoint"]), depuis=url) if fiche.get("revocation_endpoint") else "",
                "iss": fiche.get("authorization_response_iss_parameter_supported") is True}

    def _emetteur(self, emetteur: str, url: str) -> dict | None:
        emetteur = verifier_adresse(emetteur, depuis=url)
        o, chemin = _origine(emetteur), urllib.parse.urlsplit(emetteur).path.rstrip("/")
        adresses = [f"{o}/.well-known/oauth-authorization-server{chemin}", f"{o}/.well-known/openid-configuration{chemin}"]
        if chemin:
            adresses.append(f"{o}{chemin}/.well-known/openid-configuration")
        for a in adresses:
            d = self._fiche(a)
            # La fiche doit être celle de l'émetteur demandé (une barre finale près, beaucoup l'oublient).
            if d is not None and str(d.get("issuer") or "").rstrip("/") == emetteur.rstrip("/"):
                return d
        return None

    # --- se connecter ----------------------------------------------------------------------------

    def commencer(self, nom: str, url: str, retour: str, client: dict | None = None, portees: str = "",
                  refus: dict | None = None) -> dict:
        """{adresse : la page du service à ouvrir, chez : le site qu'on y verra}. client : identifiant donné par le
        service à l'utilisateur, quand il n'inscrit pas lui-même les applications."""
        url = verifier_adresse(url)
        f = self.decouvrir(url, refus)
        ancien = self._lire(nom)
        if client and client.get("id"):
            qui = {"id": str(client["id"]).strip(), "secret": str(client.get("secret") or "").strip()}
        elif ancien.get("client") and ancien.get("emetteur") == f["emetteur"] and ancien.get("retour") == retour:
            qui = ancien["client"]                          # déjà inscrit chez cet émetteur-là, pas chez un autre
        else:
            qui = self._inscrire(f, retour)
        verif, etat = _b64(secrets.token_bytes(48)), _b64(secrets.token_bytes(32))
        portees = _portees(f["portees"], portees)
        with self._verrou:
            t = time.monotonic()
            self._en_attente = {e: a for e, a in self._en_attente.items() if a["fin"] > t and a["nom"] != nom}
            self._en_attente[etat] = {"nom": nom, "url": url, "fiche": f, "client": qui, "verif": verif, "retour": retour,
                                      "portees": portees, "fin": t + ATTENTE}
        q = {"response_type": "code", "client_id": qui["id"], "redirect_uri": retour, "state": etat, "resource": f["ressource"],
             "code_challenge": _b64(hashlib.sha256(verif.encode()).digest()), "code_challenge_method": "S256"}
        if portees:
            q["scope"] = portees
        a = urllib.parse.urlsplit(f["autorisation"])
        suite = "&".join(x for x in (a.query, urllib.parse.urlencode(q)) if x)
        return {"adresse": urllib.parse.urlunsplit((a.scheme, a.netloc, a.path, suite, "")), "chez": a.hostname}

    def _inscrire(self, f: dict, retour: str) -> dict:
        if not f["inscription"]:
            raise ErreurConnexion("ce service demande un identifiant d'application : crée-le dans ses réglages, puis colle-le "
                                  "dans « Options avancées »")
        code, _, d = self._requete("POST", f["inscription"], json={
            "client_name": PRODUIT, "redirect_uris": [retour], "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"], "token_endpoint_auth_method": "none", "application_type": "native"})
        if code not in (200, 201) or not (d or {}).get("client_id"):
            raise ErreurConnexion(f"ce service n'accepte pas {PRODUIT} pour l'instant (inscription refusée, erreur {code})")
        return {"id": str(d["client_id"]), "secret": str(d.get("client_secret") or "")}

    def terminer(self, parametres: dict) -> str:
        """Le service a renvoyé l'utilisateur ici : échange le code. Rend le nom du service connecté."""
        with self._verrou:
            a = self._en_attente.pop(str(parametres.get("state") or ""), None)       # une seule fois
        if a is None or a["fin"] < time.monotonic():
            raise ErreurConnexion("cette connexion a expiré : recommence depuis la page Connexions")
        f, iss = a["fiche"], parametres.get("iss")
        if (iss is None and f["iss"]) or (iss is not None and iss != f["emetteur"]):
            raise ErreurConnexion("la réponse ne vient pas du bon service : connexion refusée")
        if not parametres.get("code"):
            raise ErreurConnexion("connexion refusée ou annulée")
        d = self._jetons(f["echange"], a["client"], {
            "grant_type": "authorization_code", "code": str(parametres["code"]), "redirect_uri": a["retour"],
            "code_verifier": a["verif"], "resource": f["ressource"]})
        self._ecrire(a["nom"], {
            "url": a["url"], "emetteur": f["emetteur"], "echange": f["echange"], "retrait": f["retrait"],
            "ressource": f["ressource"], "client": a["client"], "retour": a["retour"],
            "portees": _portees(str(d.get("scope") or a["portees"])), **self._recu(d)})
        return a["nom"]

    def _jetons(self, adresse: str, client: dict, champs: dict) -> dict:
        champs = {**champs, "client_id": client["id"]}
        if client.get("secret"):
            champs["client_secret"] = client["secret"]
        code, _, d = self._requete("POST", adresse, data=champs)
        if code != 200 or not (d or {}).get("access_token") or str((d or {}).get("token_type", "Bearer")).lower() != "bearer":
            if code in (400, 401) and (d or {}).get("error") in ("invalid_grant", "invalid_client", "unauthorized_client"):
                raise ARefaire("le service demande de te connecter à nouveau")
            raise ErreurConnexion(f"le service n'a pas donné l'accès (erreur {code})")
        return d

    @staticmethod
    def _recu(d: dict, ancien_refresh: str = "") -> dict:
        try:
            duree = int(d.get("expires_in") or 0)
        except (TypeError, ValueError):
            duree = 0
        return {"acces": str(d["access_token"]), "refresh": str(d.get("refresh_token") or ancien_refresh),
                "fin": time.time() + duree - min(60, duree // 10) if duree > 0 else 0}

    # --- s'en servir -------------------------------------------------------------------------------

    def jeton(self, nom: str, url: str, refuse: str | None = None) -> str:
        """Un jeton valable pour ce service, renouvelé s'il le faut. refuse : celui que le service vient de refuser."""
        with self._verrou:
            verrou = self._verrous.setdefault(nom, threading.Lock())
        with verrou:              # un jeton de renouvellement ne sert qu'une fois : jamais deux renouvellements ensemble
            d = self._lire(nom)
            if not d.get("acces") and not d.get("refresh"):
                raise ARefaire("pas encore connecté")
            if d.get("url") != url:
                raise ARefaire("l'adresse de ce service a changé depuis la connexion")
            if d.get("acces") and d["acces"] != refuse and (not d.get("fin") or d["fin"] > time.time()):
                return d["acces"]
            if not d.get("refresh"):
                raise ARefaire("la connexion a expiré")
            try:
                r = self._jetons(d["echange"], d["client"], {"grant_type": "refresh_token", "refresh_token": d["refresh"],
                                                             "resource": d["ressource"]})
            except ARefaire:
                self._ecrire(nom, {**d, "acces": "", "refresh": ""})
                raise
            self._ecrire(nom, {**d, **self._recu(r, d["refresh"])})
            return self._lire(nom)["acces"]

    def apercu(self, url: str, refus: dict | None = None) -> dict:
        """Avant de partir : le site où l'utilisateur va se connecter, et s'il faut d'abord un identifiant d'application."""
        f = self.decouvrir(url, refus)
        return {"chez": urllib.parse.urlsplit(f["autorisation"]).hostname, "identifiant_requis": not f["inscription"]}

    def portees(self, nom: str) -> str:
        return self._lire(nom).get("portees", "")

    def deconnecter(self, nom: str) -> None:
        """Rend les jetons au service (s'il sait les annuler), puis les oublie ici dans tous les cas."""
        d = self._lire(nom)
        try:
            for genre, jeton in (("refresh_token", d.get("refresh")), ("access_token", d.get("acces"))):
                if jeton and d.get("retrait"):
                    champs = {"token": jeton, "token_type_hint": genre, "client_id": d["client"]["id"]}
                    if d["client"].get("secret"):
                        champs["client_secret"] = d["client"]["secret"]
                    self._requete("POST", d["retrait"], data=champs)
        except ErreurConnexion:
            pass
        self.oublier(nom)
