"""Google Agenda, par un compte de service : les agents voient, ajoutent, déplacent et suppriment des rendez-vous.

Pourquoi un compte de service plutôt que « Se connecter avec Google » : il marche tout de suite, sans que Google ait à
vérifier l'application, et l'utilisateur garde la main dans Google Agenda lui-même. Il crée le compte une fois dans la
console Google Cloud, donne son fichier de clé à Flamou, puis partage son agenda avec l'adresse de ce compte (« Modifier
les événements »). Retirer ce partage coupe l'accès, quoi que fasse Flamou.

Le fichier de clé va au trousseau (« agenda:<nom>:cle »), jamais dans un fichier de réglages ni dans une réponse. L'API
REST de Google est appelée directement (httpx, sans bibliothèque Google) ; le jeton est signé ici (RS256, cryptography).

Ce qu'un agent fait sans demander : chercher, lire, voir les créneaux libres, ajouter un rendez-vous. Modifier et
supprimer passent par une carte de validation (validations.SENSIBLES), comme envoyer un mail.
"""

import base64
import json
import re
import threading
import time
import urllib.parse
from datetime import date, datetime, timedelta

import httpx

PORTEE = "https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/calendar.readonly"
API = "https://www.googleapis.com/calendar/v3"
JETON = "https://oauth2.googleapis.com/token"
CONSOLE = "https://console.cloud.google.com/iam-admin/serviceaccounts"
ACTIVER_API = "https://console.cloud.google.com/apis/library/calendar-json.googleapis.com"
TEXTE_MAX = 3000
MAX_EVENEMENTS = 50
DROITS = {"owner": "propriétaire", "writer": "modifier les événements", "reader": "voir tous les détails",
          "freeBusyReader": "voir seulement libre ou occupé"}


class ErreurAgenda(ValueError):
    pass


def _b64(d: bytes) -> str:
    return base64.urlsafe_b64encode(d).decode().rstrip("=")


def lire_cle(texte: str) -> dict:
    """Le fichier de clé d'un compte de service Google, vérifié. Rien d'autre n'est accepté."""
    try:
        d = json.loads(texte)
    except (ValueError, TypeError):
        raise ErreurAgenda("ce n'est pas un fichier de clé Google (JSON) : télécharge-le de nouveau depuis la console") from None
    if not isinstance(d, dict) or d.get("type") != "service_account":
        raise ErreurAgenda("ce fichier n'est pas la clé d'un compte de service (il faut « type »: « service_account »)")
    for champ in ("client_email", "private_key"):
        if not isinstance(d.get(champ), str) or not d[champ].strip():
            raise ErreurAgenda(f"il manque « {champ} » dans ce fichier de clé")
    if not d["client_email"].endswith(".gserviceaccount.com"):
        raise ErreurAgenda("l'adresse de ce compte de service ne vient pas de Google")
    uri = d.get("token_uri") or JETON
    if uri != JETON:
        raise ErreurAgenda("ce fichier de clé demande une adresse de connexion inconnue : il ne vient pas de Google")
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    try:
        cle = load_pem_private_key(d["private_key"].encode(), password=None)
    except (ValueError, TypeError):
        raise ErreurAgenda("la clé privée de ce fichier est illisible : télécharge une nouvelle clé") from None
    if not isinstance(cle, RSAPrivateKey):
        raise ErreurAgenda("la clé privée de ce fichier n'est pas une clé RSA de Google")
    return {"client_email": d["client_email"].strip(), "private_key": d["private_key"], "token_uri": JETON,
            "project_id": str(d.get("project_id") or "")}


def adresse_agenda(texte: str) -> str:
    """L'identifiant de l'agenda : en général l'adresse Gmail de son propriétaire (agenda principal)."""
    a = (texte or "").strip()
    if not a or len(a) > 300 or not re.fullmatch(r"[^\s/?#]+@[^\s/?#]+\.[^\s/?#]+", a):
        raise ErreurAgenda("écris l'adresse de ton agenda : ton adresse Gmail, ou l'« ID de l'agenda » de ses paramètres")
    return a


class AgendaGoogle:
    def __init__(self, nom: str, calendrier: str, trousseau, transport=None, cle: dict | None = None):
        self.nom, self.calendrier, self.trousseau = nom, calendrier, trousseau
        self._cle = cle                      # essai avant de la ranger au trousseau
        self.http = httpx.Client(timeout=30.0, transport=transport)
        self._jeton: tuple[str, float] | None = None
        self._fuseau: str | None = None
        self._verrou = threading.Lock()
        self.refusee = False

    # --- connexion ------------------------------------------------------------------------------

    def cle(self) -> dict:
        if self._cle is None:
            brut = self.trousseau.lire(f"agenda:{self.nom}:cle")
            if not brut:
                raise ErreurAgenda(f"l'agenda {self.nom} n'est pas connecté : page Connexions")
            self._cle = lire_cle(brut)
        return self._cle

    @property
    def adresse_service(self) -> str:
        return self.cle()["client_email"]

    def _signer(self) -> str:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
        c = self.cle()
        t = int(time.time())
        tete = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
        corps = _b64(json.dumps({"iss": c["client_email"], "scope": PORTEE, "aud": c["token_uri"], "iat": t,
                                 "exp": t + 3600}).encode())
        cle = load_pem_private_key(c["private_key"].encode(), password=None)
        signature = cle.sign(f"{tete}.{corps}".encode(), padding.PKCS1v15(), hashes.SHA256())
        return f"{tete}.{corps}.{_b64(signature)}"

    def _acces(self) -> str:
        with self._verrou:
            if self._jeton and self._jeton[1] > time.time() + 60:
                return self._jeton[0]
            try:
                r = self.http.post(self.cle()["token_uri"], data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": self._signer()})
            except httpx.HTTPError as e:
                raise ErreurAgenda(f"Google ne répond pas ({type(e).__name__})") from None
            if r.status_code != 200:
                self.refusee = r.status_code in (400, 401, 403)
                raise ErreurAgenda("Google refuse cette clé (supprimée, ou compte de service désactivé) : "
                                   "crée une nouvelle clé et reconnecte l'agenda")
            self.refusee = False
            d = r.json()
            self._jeton = (d["access_token"], time.time() + int(d.get("expires_in", 3600)))
            return self._jeton[0]

    def _api(self, methode: str, chemin: str, **kw) -> dict:
        try:
            r = self.http.request(methode, API + chemin, headers={"Authorization": f"Bearer {self._acces()}"}, **kw)
        except httpx.HTTPError as e:
            raise ErreurAgenda(f"Google Agenda ne répond pas ({type(e).__name__})") from None
        if r.status_code in (200, 201):
            return r.json()
        if r.status_code == 204:
            return {}
        try:
            msg = str(r.json().get("error", {}).get("message", ""))[:200]
        except ValueError:
            msg = r.text[:200]
        un_rdv = "/events/" in chemin
        ecrit = methode in ("POST", "PATCH", "PUT", "DELETE") and "/events" in chemin
        if r.status_code == 403 and ("has not been used" in msg or "is disabled" in msg):
            raise ErreurAgenda("l'API Google Calendar n'est pas activée pour ce projet : active-la dans la console Google Cloud, "
                               "puis réessaie dans une minute")
        if r.status_code == 404 and un_rdv:
            raise ErreurAgenda("ce rendez-vous n'existe pas (ou plus) : cherche-le de nouveau")
        if r.status_code == 403 and ecrit:
            raise ErreurAgenda(f"Google refuse ce changement : dans le partage de l'agenda, donne à {self.adresse_service} "
                               "le droit « Modifier les événements »")
        if r.status_code in (403, 404):
            raise ErreurAgenda(f"Google ne laisse pas voir l'agenda {self.calendrier} : partage-le avec "
                               f"{self.adresse_service} (paramètres de l'agenda, « Partager avec des personnes »)")
        if r.status_code == 410:
            raise ErreurAgenda("ce rendez-vous a déjà été supprimé")
        if r.status_code == 429 or r.status_code >= 500:
            raise ErreurAgenda(f"Google Agenda est occupé (erreur {r.status_code}) : réessaie dans un instant")
        raise ErreurAgenda(f"Google Agenda : erreur {r.status_code} {msg}")

    def _cal(self) -> str:
        return "/calendars/" + urllib.parse.quote(self.calendrier, safe="")

    def tester(self) -> dict:
        """Lit l'agenda et le droit donné au compte de service. L'agenda est ajouté à la liste du compte de service
        (la sienne, invisible pour l'utilisateur) : c'est la seule façon de connaître ce droit sans rien écrire."""
        info = self._api("GET", self._cal())
        self._fuseau = info.get("timeZone") or None
        try:
            droit = self._api("POST", "/users/me/calendarList", json={"id": self.calendrier}).get("accessRole", "")
        except ErreurAgenda:
            droit = ""
        return {"titre": info.get("summary") or self.calendrier, "fuseau": self._fuseau or "", "droit": droit,
                "droit_texte": DROITS.get(droit, droit), "modifiable": droit in ("owner", "writer")}

    def fuseau(self) -> str:
        if self._fuseau is None:
            self._fuseau = self._api("GET", self._cal()).get("timeZone") or "UTC"
        return self._fuseau

    # --- lecture -----------------------------------------------------------------------------------

    @staticmethod
    def _propre(e: dict) -> dict:
        debut, fin = e.get("start") or {}, e.get("end") or {}
        jour = "date" in debut
        out = {"id": e.get("id"), "titre": e.get("summary") or "(sans titre)",
               "debut": debut.get("date") or debut.get("dateTime"), "fin": fin.get("date") or fin.get("dateTime"),
               "toute_la_journee": jour}
        for cle, champ in (("lieu", "location"), ("description", "description")):
            if e.get(champ):
                out[cle] = str(e[champ])[:TEXTE_MAX]
        if e.get("attendees"):
            out["invites"] = [a.get("email") for a in e["attendees"] if a.get("email")][:30]
        if e.get("organizer", {}).get("email"):
            out["organisateur"] = e["organizer"]["email"]
        if e.get("recurringEventId"):
            out["repetition"] = True
        return out

    def chercher(self, debut: str = "", fin: str = "", texte: str = "", max_: int = 25) -> dict:
        """Les rendez-vous entre debut et fin (par défaut : les 7 prochains jours), dans l'ordre."""
        t0 = _instant(debut, self.fuseau()) if debut else datetime.now().astimezone()
        t1 = _instant(fin, self.fuseau(), fin=True) if fin else t0 + timedelta(days=7)
        if t1 <= t0:
            raise ErreurAgenda("la fin doit venir après le début")
        q = {"timeMin": t0.isoformat(), "timeMax": t1.isoformat(), "singleEvents": "true", "orderBy": "startTime",
             "maxResults": max(1, min(int(max_ or 25), MAX_EVENEMENTS)), "timeZone": self.fuseau()}
        if texte:
            q["q"] = str(texte)[:200]
        d = self._api("GET", self._cal() + "/events", params=q)
        evts = [self._propre(e) for e in d.get("items") or [] if e.get("status") != "cancelled"]
        return {"agenda": self.calendrier, "fuseau": self.fuseau(), "du": t0.isoformat(), "au": t1.isoformat(),
                "nombre": len(evts), "evenements": evts, **({"suite": True} if d.get("nextPageToken") else {})}

    def lire(self, id_: str) -> dict:
        return self._propre(self._api("GET", f"{self._cal()}/events/{_ident(id_)}"))

    def libre(self, debut: str, fin: str) -> dict:
        """Les moments occupés entre debut et fin ; le reste est libre."""
        t0, t1 = _instant(debut, self.fuseau()), _instant(fin, self.fuseau(), fin=True)
        if t1 <= t0:
            raise ErreurAgenda("la fin doit venir après le début")
        d = self._api("POST", "/freeBusy", json={"timeMin": t0.isoformat(), "timeMax": t1.isoformat(), "timeZone": self.fuseau(),
                                                 "items": [{"id": self.calendrier}]})
        occupe = (d.get("calendars") or {}).get(self.calendrier, {})
        if occupe.get("errors"):
            raise ErreurAgenda(f"Google ne laisse pas voir les disponibilités de {self.calendrier} : vérifie le partage")
        return {"fuseau": self.fuseau(), "du": t0.isoformat(), "au": t1.isoformat(),
                "occupe": [{"debut": b["start"], "fin": b["end"]} for b in occupe.get("busy") or []]}

    # --- écriture ------------------------------------------------------------------------------------

    def _moments(self, debut: str, fin: str | None, duree: int | None = None) -> dict:
        tz = self.fuseau()
        if _est_jour(debut):
            d0 = date.fromisoformat(debut.strip())
            d1 = date.fromisoformat(fin.strip()) + timedelta(days=1) if fin and _est_jour(fin) else d0 + timedelta(days=1)
            if d1 <= d0:
                raise ErreurAgenda("la fin doit venir après le début")
            return {"start": {"date": d0.isoformat()}, "end": {"date": d1.isoformat()}}
        t0 = _instant(debut, tz)
        t1 = _instant(fin, tz) if fin else t0 + timedelta(minutes=int(duree or 60))
        if t1 <= t0:
            raise ErreurAgenda("la fin doit venir après le début")
        return {"start": {"dateTime": t0.isoformat(), "timeZone": tz}, "end": {"dateTime": t1.isoformat(), "timeZone": tz}}

    @staticmethod
    def _details(titre=None, lieu=None, description=None, rappel_minutes=None) -> dict:
        out = {}
        if titre is not None:
            if not str(titre).strip():
                raise ErreurAgenda("il faut un titre au rendez-vous")
            out["summary"] = str(titre).strip()[:300]
        if lieu is not None:
            out["location"] = str(lieu)[:500]
        if description is not None:
            out["description"] = str(description)[:TEXTE_MAX]
        if rappel_minutes is not None:
            m = max(0, min(int(rappel_minutes), 40320))
            out["reminders"] = {"useDefault": False, "overrides": [{"method": "popup", "minutes": m}]}
        return out

    def ajouter(self, titre: str, debut: str, fin: str | None = None, lieu: str | None = None,
                description: str | None = None, rappel_minutes: int | None = None, duree_minutes: int | None = None) -> dict:
        corps = {**self._details(titre, lieu, description, rappel_minutes), **self._moments(debut, fin, duree_minutes)}
        e = self._api("POST", self._cal() + "/events", json=corps)
        return {"ok": True, "ajoute": self._propre(e), "lien": e.get("htmlLink", "")}

    def modifier(self, id_: str, titre=None, debut=None, fin=None, lieu=None, description=None, rappel_minutes=None) -> dict:
        corps = self._details(titre, lieu, description, rappel_minutes)
        if debut is not None or fin is not None:
            avant = self.lire(id_)
            nouveau_debut = debut or avant["debut"]
            if fin is None and debut is not None and avant["debut"] and avant["fin"] and not avant["toute_la_journee"]:
                garde = _instant(avant["fin"], self.fuseau()) - _instant(avant["debut"], self.fuseau())       # même durée
                corps.update(self._moments(nouveau_debut, None, int(garde.total_seconds() // 60)))
            elif fin is None and debut is not None and avant["toute_la_journee"] and _est_jour(nouveau_debut):
                corps.update(self._moments(nouveau_debut, None))
            else:
                fin_avant = avant["fin"]
                if avant["toute_la_journee"] and fin is None and fin_avant:
                    fin_avant = (date.fromisoformat(fin_avant) - timedelta(days=1)).isoformat()   # Google : fin exclue
                corps.update(self._moments(nouveau_debut, fin or fin_avant))
        if not corps:
            raise ErreurAgenda("rien à changer : donne un titre, un début, une fin, un lieu, une description ou un rappel")
        e = self._api("PATCH", f"{self._cal()}/events/{_ident(id_)}", json=corps)
        return {"ok": True, "modifie": self._propre(e)}

    def supprimer(self, id_: str) -> dict:
        self._api("DELETE", f"{self._cal()}/events/{_ident(id_)}")
        return {"ok": True, "supprime": id_}

    def fermer(self) -> None:
        self.http.close()


# --- dates -------------------------------------------------------------------------------------------

def _est_jour(texte) -> bool:
    return isinstance(texte, str) and bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", texte.strip()))


def _instant(texte, fuseau: str, fin: bool = False) -> datetime:
    """« 2026-12-29T14:00 » (heure de l'agenda), « 2026-12-29T14:00:00+01:00 », ou un jour (début, ou fin de ce jour)."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    if not isinstance(texte, str) or not texte.strip():
        raise ErreurAgenda("il manque une date (format 2026-12-29T14:00)")
    s = texte.strip().replace(" ", "T", 1).removesuffix("Z") + ("+00:00" if texte.strip().endswith("Z") else "")
    try:
        tz = ZoneInfo(fuseau)
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo("UTC")
    try:
        if _est_jour(s):
            d = datetime.combine(date.fromisoformat(s), datetime.min.time(), tz)
            return d + timedelta(days=1) if fin else d
        t = datetime.fromisoformat(s)
    except ValueError:
        raise ErreurAgenda(f"date illisible : « {texte[:40]} » (format 2026-12-29T14:00)") from None
    return t if t.tzinfo else t.replace(tzinfo=tz)


def _ident(id_) -> str:
    s = str(id_ or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-@.]{1,1024}", s):
        raise ErreurAgenda("identifiant de rendez-vous invalide : prends celui que donne agenda_chercher")
    return urllib.parse.quote(s, safe="")
