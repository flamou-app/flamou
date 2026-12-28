"""Comptes de l'utilisateur (phase 7 : Gmail). Réglages : donnees/comptes.yaml ; secrets : le trousseau système.

Gmail passe par l'API REST de Google (httpx, sans bibliothèque Google) avec OAuth « application de
bureau » + PKCE. Une seule autorisation : gmail.modify (lire, étiqueter, archiver, brouillons, envoyer ;
jamais de suppression définitive). Le jeton de rafraîchissement est rangé dans le trousseau.

Ce que les agents peuvent faire sans te demander : chercher, lire, étiqueter, archiver, préparer un
brouillon. Envoyer et mettre à la corbeille passent toujours par une carte de validation.
"""

import base64
import hashlib
import html
import re
import secrets
import threading
import time
import urllib.parse
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import getaddresses, parseaddr
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import httpx
import yaml

from .produit import PRODUIT
from . import courrier
from .agenda import AgendaGoogle, ErreurAgenda
from .courrier import BoiteMail
from .fichiers import FUSEAU, ecrire_atomique

EXEMPLE = """\
# Comptes de l'utilisateur. Les secrets (jetons) sont dans le trousseau système, jamais ici.
# Une boîte mail se connecte dans la page Connexions ; tu y choisis aussi les agents qui peuvent s'en servir.
"""

PORTEE = "https://www.googleapis.com/auth/gmail.modify"
AUTORISATION = "https://accounts.google.com/o/oauth2/v2/auth"
JETON = "https://oauth2.googleapis.com/token"
RETRAIT = "https://oauth2.googleapis.com/revoke"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
TEXTE_MAX = 6000


class ErreurCompte(ValueError):
    pass


class Comptes:
    def __init__(self, donnees: Path, trousseau, transport: httpx.BaseTransport | None = None):
        self.fichier = donnees / "comptes.yaml"
        self.trousseau = trousseau
        self._transport = transport          # tests : faux Google
        self._gmail: dict = {}
        self._imap: dict[str, tuple[str, BoiteMail]] = {}
        self._agendas: dict[str, AgendaGoogle] = {}

    def config(self) -> dict:
        if not self.fichier.exists():
            return {}
        return yaml.safe_load(self.fichier.read_text(encoding="utf-8")) or {}

    def creer_exemple(self) -> None:
        if not self.fichier.exists():
            ecrire_atomique(self.fichier, EXEMPLE)

    def ecrire_config(self, c: dict) -> None:
        ecrire_atomique(self.fichier, "# Comptes de l'utilisateur. Les secrets sont dans le trousseau système, jamais ici.\n"
                        + yaml.safe_dump(c, allow_unicode=True, sort_keys=False))

    def verifier(self, base, alerter, maintenant_: datetime | None = None) -> list[str]:
        """Prévient l'utilisateur (une fois) la veille de l'expiration d'une connexion, et quand Google refuse le jeton."""
        t = maintenant_ or datetime.now(FUSEAU)
        alertes = []
        for nom, c in self.config().items():
            if c.get("type") != "gmail" or not c.get("connecte_le"):
                continue
            debut = datetime.fromisoformat(str(c["connecte_le"]))
            refusee = self._gmail.get(nom) is not None and self._gmail[nom].refusee
            texte = None
            if refusee:
                etape = "refusee"
                texte = (f"ALERTE : Google refuse la connexion {nom} (expirée ou révoquée). Les agents ne peuvent plus "
                         f"lire tes mails. Reconnecte-la dans la page Connexions, sur le PC.")
            elif c.get("expire_jours"):
                fin = debut + timedelta(days=int(c["expire_jours"]))
                etape = "expiree" if t >= fin else "veille" if t >= fin - timedelta(days=1) else None
                if etape:
                    quand = "a expiré" if etape == "expiree" else f"expire le {fin.strftime('%d/%m à %H:%M')}"
                    texte = (f"ALERTE : la connexion {nom} {quand} (application Google en mode test). "
                             "Moins d'une minute suffit : page Connexions, sur le PC.")
            if texte is None:
                continue
            cle = f"compte:{nom}:alerte"
            if base.lire_etat(cle) == f"{c['connecte_le']}|{etape}":
                continue
            base.ecrire_etat(cle, f"{c['connecte_le']}|{etape}")
            alerter((c.get("agents") or [""])[0], texte)
            alertes.append(texte)
        return alertes

    def comptes_pour(self, agent: str) -> list[str]:
        """Ses boîtes mail (les agendas ont leur propre liste)."""
        return [n for n, c in self.config().items() if agent in (c.get("agents") or []) and c.get("type") != "agenda"]

    def agendas_pour(self, agent: str) -> list[str]:
        return [n for n, c in self.config().items() if agent in (c.get("agents") or []) and c.get("type") == "agenda"]

    def agenda(self, nom: str, agent: str | None = None) -> AgendaGoogle:
        """L'agenda de ce nom. Sans nom : le seul de cet agent."""
        if not nom and agent is not None:
            siens = self.agendas_pour(agent)
            if len(siens) != 1:
                raise ErreurAgenda(f"précise l'agenda : {', '.join(siens)}" if siens else
                                   "tu n'as accès à aucun agenda : l'utilisateur le connecte dans la page Connexions")
            nom = siens[0]
        c = self.config().get(nom)
        if c is None or c.get("type") != "agenda":
            siens = self.agendas_pour(agent) if agent is not None else [n for n, x in self.config().items() if x.get("type") == "agenda"]
            raise ErreurAgenda(f"agenda inconnu : {nom} (les tiens : {', '.join(siens) or 'aucun'})")
        if agent is not None and agent not in (c.get("agents") or []):
            raise ErreurAgenda(f"tu n'as pas accès à l'agenda {nom} : demande à l'utilisateur (page Connexions)")
        a = self._agendas.get(nom)
        if a is None or a.calendrier != c.get("adresse"):
            if a is not None:
                a.fermer()
            a = self._agendas[nom] = AgendaGoogle(nom, str(c.get("adresse") or ""), self.trousseau, self._transport)
        return a

    def oublier_agenda(self, nom: str) -> None:
        if (a := self._agendas.pop(nom, None)) is not None:
            a.fermer()

    def boite(self, nom: str, agent: str | None = None) -> "Gmail | BoiteMail":
        """La boîte mail de ce nom, quel que soit le fournisseur. Sans nom : la seule de cet agent."""
        if not nom and agent is not None:
            siens = self.comptes_pour(agent)
            nom = siens[0] if len(siens) == 1 else "gmail" if "gmail" in siens or not siens else ""
            if not nom:
                raise ErreurCompte(f"précise le compte : {', '.join(siens)}")
        c = self.config().get(nom)
        if c is not None and c.get("type") == "agenda":
            raise ErreurCompte(f"{nom} est un agenda, pas une boîte mail : outils agenda_*")
        if c is None or c.get("type") != "imap":
            return self.gmail(nom, agent)
        self._droit(nom, c, agent)
        cle = repr([c.get(k) for k in ("adresse", "identifiant", "imap", "smtp")])
        if nom not in self._imap or self._imap[nom][0] != cle:
            if nom in self._imap:
                self._imap[nom][1].fermer()
            self._imap[nom] = (cle, BoiteMail(nom, c, self.trousseau))
        return self._imap[nom][1]

    def oublier_boite(self, nom: str) -> None:
        """Réglages ou mot de passe changés : la prochaine demande ouvrira une nouvelle liaison."""
        if (ancienne := self._imap.pop(nom, None)) is not None:
            ancienne[1].fermer()

    def fermer(self) -> None:
        for _, b in self._imap.values():
            b.fermer()
        self._imap.clear()
        for a in self._agendas.values():
            a.fermer()
        self._agendas.clear()

    def _droit(self, nom: str, c: dict, agent: str | None) -> None:
        if agent is not None and agent not in (c.get("agents") or []):
            raise ErreurCompte(f"tu n'as pas accès au compte {nom} : demande à l'utilisateur (page Connexions)")

    def gmail(self, nom: str, agent: str | None = None) -> "Gmail":
        c = self.config().get(nom)
        if c is None or c.get("type") != "gmail":
            siens = self.comptes_pour(agent) if agent is not None else list(self.config())
            raise ErreurCompte(f"compte mail inconnu : {nom} (les tiens : {', '.join(siens) or 'aucun'})")
        self._droit(nom, c, agent)
        if nom not in self._gmail:
            self._gmail[nom] = Gmail(nom, self.trousseau, self._transport)
        return self._gmail[nom]

    def etat(self) -> list[dict]:
        cles = set(self.trousseau.lister())
        return [{"nom": n, "type": c.get("type"), "adresse": c.get("adresse", ""), "agents": c.get("agents") or [],
                 "connecte": (f"agenda:{n}:cle" if c.get("type") == "agenda" else
                              f"{n}:{'motdepasse' if c.get('type') == 'imap' else 'refresh'}") in cles} for n, c in self.config().items()]


# --- Gmail ---------------------------------------------------------------------------

def _b64(d: bytes) -> str:
    return base64.urlsafe_b64encode(d).decode().rstrip("=")


def _deb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _texte_html(h: str) -> str:
    h = h[:400_000]
    for b in ("script", "style"):                 # sans recherche qui recule : un mail piégé la ferait durer des minutes
        bouts = re.split(rf"(?i)<{b}\b", h)
        h = bouts[0] + " ".join(re.split(rf"(?i)</{b}\s*>", x, maxsplit=1)[-1] if re.search(rf"(?i)</{b}\s*>", x) else ""
                                for x in bouts[1:])
    h = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", h)
    return re.sub(r"[ \t]+", " ", html.unescape(re.sub(r"<[^<>]+>", " ", h))).strip()


class Gmail:
    def __init__(self, nom: str, trousseau, transport=None):
        self.nom = nom
        self.trousseau = trousseau
        self.http = httpx.Client(timeout=60.0, transport=transport)
        self._jeton: tuple[str, float] | None = None
        self._etiquettes: dict[str, str] | None = None
        self._verrou = threading.Lock()
        self.refusee = False      # Google a refusé le jeton de rafraîchissement (alerte à l'utilisateur)

    # --- connexion ------------------------------------------------------------

    def _client(self) -> tuple[str, str]:
        cid, sec = self.trousseau.lire("google:client_id"), self.trousseau.lire("google:client_secret")
        if not cid or not sec:
            raise ErreurCompte("Gmail par Google n'est pas prêt ici : connecte cette boîte avec un mot de passe d'application (page Connexions)")
        return cid, sec

    def url_autorisation(self, redirection: str) -> tuple[str, str, str]:
        """URL à ouvrir, état anti-falsification, vérificateur PKCE."""
        cid, _ = self._client()
        verif = _b64(secrets.token_bytes(48))
        etat = secrets.token_urlsafe(24)
        q = {"client_id": cid, "redirect_uri": redirection, "response_type": "code", "scope": PORTEE,
             "access_type": "offline", "prompt": "consent", "state": etat,
             "code_challenge": _b64(hashlib.sha256(verif.encode()).digest()), "code_challenge_method": "S256"}
        return f"{AUTORISATION}?{urllib.parse.urlencode(q)}", etat, verif

    def echanger_code(self, code: str, redirection: str, verif: str) -> None:
        cid, sec = self._client()
        r = self.http.post(JETON, data={"code": code, "client_id": cid, "client_secret": sec, "redirect_uri": redirection,
                                        "grant_type": "authorization_code", "code_verifier": verif})
        d = r.json()
        if r.status_code != 200 or "refresh_token" not in d:
            raise ErreurCompte(f"Google a refusé : {d.get('error_description') or d.get('error') or r.status_code}")
        self.trousseau.mettre(f"{self.nom}:refresh", d["refresh_token"])
        self.refusee = False
        self._jeton = (d["access_token"], time.monotonic() + int(d.get("expires_in", 3600)) - 60)

    def deconnecter(self) -> str:
        """Retire l'accès chez Google, puis le jeton du trousseau dans tous les cas."""
        refresh, fait = self.trousseau.lire(f"{self.nom}:refresh"), False
        if refresh:
            try:
                fait = self.http.post(RETRAIT, data={"token": refresh}).status_code == 200
            except httpx.HTTPError:
                pass
        self.trousseau.retirer(f"{self.nom}:refresh")
        self._jeton, self.refusee = None, False
        return "" if fait or not refresh else ("Google n'a pas confirmé le retrait : vérifie sur myaccount.google.com/connections "
                                               f"que {PRODUIT} n'y est plus.")

    def _acces(self) -> str:
        with self._verrou:
            if self._jeton and self._jeton[1] > time.monotonic():
                return self._jeton[0]
            refresh = self.trousseau.lire(f"{self.nom}:refresh")
            if not refresh:
                raise ErreurCompte(f"compte {self.nom} non connecté : l'utilisateur peut le faire dans la page Connexions")
            cid, sec = self._client()
            r = self.http.post(JETON, data={"client_id": cid, "client_secret": sec, "refresh_token": refresh,
                                            "grant_type": "refresh_token"})
            d = r.json()
            if r.status_code != 200:
                self.refusee = True
                raise ErreurCompte(f"connexion Gmail expirée ou révoquée ({d.get('error', r.status_code)}) : "
                                   "l'utilisateur doit le reconnecter dans la page Connexions")
            self._jeton = (d["access_token"], time.monotonic() + int(d.get("expires_in", 3600)) - 60)
            return self._jeton[0]

    def _api(self, methode: str, chemin: str, **kw) -> dict:
        try:
            r = self.http.request(methode, f"{API}{chemin}", headers={"Authorization": f"Bearer {self._acces()}"}, **kw)
            if r.status_code == 401:
                self._jeton = None
                r = self.http.request(methode, f"{API}{chemin}", headers={"Authorization": f"Bearer {self._acces()}"}, **kw)
        except httpx.HTTPError as e:
            raise ErreurCompte(f"Gmail injoignable ({type(e).__name__}) : réessaie plus tard") from e
        if r.status_code >= 400:
            try:
                msg = r.json().get("error", {}).get("message", "")
            except ValueError:
                msg = r.text[:200]
            raise ErreurCompte(f"Gmail : {r.status_code} {msg}")
        return r.json() if r.content else {}

    def adresse(self) -> str:
        return self._api("GET", "/profile").get("emailAddress", "")

    # --- lecture --------------------------------------------------------------

    def etiquettes(self, recharger: bool = False) -> dict[str, str]:
        """Nom → identifiant."""
        if self._etiquettes is None or recharger:
            self._etiquettes = {e["name"]: e["id"] for e in self._api("GET", "/labels").get("labels", [])}
        return self._etiquettes

    def _resume(self, m: dict) -> dict:
        h = {x["name"].lower(): x["value"] for x in m.get("payload", {}).get("headers", [])}
        noms = {v: k for k, v in self.etiquettes().items()}
        return {"id": m["id"], "fil": m.get("threadId"), "de": h.get("from", ""), "a": h.get("to", ""),
                "objet": h.get("subject", ""), "date": h.get("date", ""), "extrait": html.unescape(m.get("snippet", "")),
                "etiquettes": [noms.get(i, i) for i in m.get("labelIds", [])]}

    def chercher(self, requete: str = "in:inbox", max_: int = 10) -> list[dict]:
        ids = self._api("GET", "/messages", params={"q": requete, "maxResults": max(1, min(int(max_), 25))}).get("messages", [])
        return [self._resume(self._api("GET", f"/messages/{i['id']}", params={
            "format": "metadata", "metadataHeaders": ["From", "To", "Subject", "Date"]})) for i in ids]

    def lire(self, id_: str) -> dict:
        m = self._api("GET", f"/messages/{id_}", params={"format": "full"})
        d = self._resume(m)
        texte, html_ = [], []

        def parcourir(p):
            t = p.get("mimeType", "")
            data = p.get("body", {}).get("data")
            if data and t == "text/plain":
                texte.append(_deb64(data).decode("utf-8", "replace"))
            elif data and t == "text/html":
                html_.append(_texte_html(_deb64(data).decode("utf-8", "replace")))
            elif p.get("filename"):
                d.setdefault("pieces_jointes", []).append(p["filename"])
            for s in p.get("parts", []) or []:
                parcourir(s)
        parcourir(m.get("payload", {}))
        corps = "\n".join(texte) or "\n".join(html_)
        d["texte"] = corps[:TEXTE_MAX] + ("\n[… tronqué]" if len(corps) > TEXTE_MAX else "")
        h = {x["name"].lower(): x["value"] for x in m.get("payload", {}).get("headers", [])}
        d["_message_id"] = h.get("message-id", "")
        d["_references"] = h.get("references", "")
        return d

    # --- tri (réversible, sans validation) ----------------------------------------

    def etiqueter(self, id_: str, ajouter: list[str] = (), retirer: list[str] = ()) -> dict:
        etq = self.etiquettes()
        for nom in ajouter:
            if nom not in etq and nom.upper() not in etq:
                self._api("POST", "/labels", json={"name": nom, "labelListVisibility": "labelShow",
                                                    "messageListVisibility": "show"})
                etq = self.etiquettes(recharger=True)

        def ident(n):
            if n in etq:
                return etq[n]
            if n.upper() in etq:
                return etq[n.upper()]
            raise ErreurCompte(f"étiquette inconnue : {n}")
        self._api("POST", f"/messages/{id_}/modify", json={"addLabelIds": [ident(n) for n in ajouter],
                                                           "removeLabelIds": [ident(n) for n in retirer]})
        return {"ok": True, "id": id_, "ajoutees": list(ajouter), "retirees": list(retirer)}

    # --- écriture -------------------------------------------------------------

    def _mime(self, a: str, objet: str, texte: str, repondre_a: str | None, pieces_jointes=None) -> dict:
        if not a or not all("@" in adr for _, adr in getaddresses([a])):
            raise ErreurCompte("destinataire invalide")
        m = EmailMessage()
        m["To"], m["Subject"] = a, objet
        corps = {}
        if repondre_a:
            orig = self.lire(repondre_a)
            if orig["_message_id"]:
                m["In-Reply-To"] = orig["_message_id"]
                m["References"] = (orig["_references"] + " " + orig["_message_id"]).strip()
            corps["threadId"] = orig["fil"]
        m.set_content(texte)
        if pieces_jointes:
            courrier.attacher_pieces(m, pieces_jointes)
        corps["raw"] = _b64(m.as_bytes())
        return corps

    def brouillon(self, a: str, objet: str, texte: str, repondre_a: str | None = None,
                  pieces_jointes: list | tuple | None = None) -> dict:
        preparees = courrier.preparer_pieces_jointes(pieces_jointes)
        d = self._api("POST", "/drafts", json={"message": self._mime(a, objet, texte, repondre_a, preparees)})
        out = {"ok": True, "brouillon": d.get("id"), "info": "brouillon enregistré dans Gmail, pas envoyé"}
        if preparees:
            out["pieces_jointes"] = [p["nom"] for p in preparees]
        return out

    def envoyer(self, a: str, objet: str, texte: str, repondre_a: str | None = None,
                pieces_jointes: list | tuple | None = None) -> dict:
        preparees = courrier.preparer_pieces_jointes(pieces_jointes)
        d = self._api("POST", "/messages/send", json=self._mime(a, objet, texte, repondre_a, preparees))
        out = {"ok": True, "envoye": d.get("id"), "a": a, "objet": objet}
        if preparees:
            out["pieces_jointes"] = [p["nom"] for p in preparees]
        return out

    def corbeille(self, id_: str) -> dict:
        self._api("POST", f"/messages/{id_}/trash")
        return {"ok": True, "id": id_, "info": "mis à la corbeille (récupérable 30 jours dans Gmail)"}


# --- connexion depuis le PC (une fois) ------------------------------------------------

def connecter(g: Gmail, ouvrir=None, delai: float = 300.0) -> str:
    """Petit serveur local d'une seule requête : Google y renvoie le code après ton accord."""
    resultat: dict = {}

    class Retour(BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            resultat.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            ok = "code" in q
            self.wfile.write(("<p style='font:18px sans-serif'>" + (f"{PRODUIT} est connecté à Gmail. Tu peux fermer cet onglet."
                              if ok else "Connexion refusée ou annulée.") + "</p>").encode())

        def log_message(self, *a):
            pass

    serveur = HTTPServer(("127.0.0.1", 0), Retour)
    redirection = f"http://127.0.0.1:{serveur.server_port}/"
    url, etat, verif = g.url_autorisation(redirection)
    (ouvrir or _ouvrir_navigateur)(url)
    serveur.timeout = delai
    serveur.handle_request()
    serveur.server_close()
    if resultat.get("state") != etat:
        raise ErreurCompte("réponse de Google invalide (état différent) : recommence")
    if "code" not in resultat:
        raise ErreurCompte(f"connexion annulée ({resultat.get('error', 'pas de réponse')})")
    g.echanger_code(resultat["code"], redirection, verif)
    return url


def _ouvrir_navigateur(url: str) -> None:
    import webbrowser
    print(f"Ouvre ce lien si le navigateur ne s'ouvre pas :\n{url}\n", flush=True)
    webbrowser.open(url)


def adresse_de(champ: str) -> str:
    return parseaddr(champ)[1]
