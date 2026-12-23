"""Outils externes par MCP (Model Context Protocol) : Forge (HTTP local), un programme lancé par Guilde (stdio), services en ligne…

Client minimal écrit à la main (JSON-RPC 2.0) plutôt que le paquet `mcp`, qui tirerait starlette,
pydantic-settings, sse-starlette… pour trois méthodes : initialize, tools/list, tools/call.

Réglages : donnees/outils-mcp.yaml. Chaque serveur dit quels agents y ont droit et quels outils sont
sensibles (carte de validation de l'utilisateur avant de les lancer).

Un serveur lancé par Guilde (« commande ») ne reçoit pas les clés rangées dans les variables du PC : celles dont il a
besoin se nomment (transmettre: [NOM]) ou se donnent (env: {NOM: valeur}).

Deux générations de serveurs se côtoient : ceux d'avant juillet 2026 se présentent d'abord (initialize, puis souvent une
session), les autres portent leur version dans chaque demande. On essaie la présentation ; refusée, on passe à l'autre.
Un serveur HTTP réglé à la main reçoit sa demande telle quelle, comme avant, et n'est interrogé que s'il la refuse.

Un appel qui n'aboutit pas n'est jamais relancé tout seul quand il a pu partir : il serait peut-être fait deux fois.
"""

import base64
import json
import os
import queue
import re
import subprocess
import threading
import time
import urllib.parse
from pathlib import Path

import httpx
import yaml

from .produit import PRODUIT
from . import systeme
from .fichiers import ecrire_atomique
from .mcp_compte import ARefaire, ComptesMCP, ErreurConnexion, de_ce_pc, entete_auth

EXEMPLE = f"""\
# Serveurs d'outils MCP que les agents peuvent utiliser.
# agents : qui y a droit. sensibles : outils qui demandent une carte de validation à l'utilisateur.
# Exemple (enlève les « # » pour t'en servir) :
# mon-application:
#   description: ce qu'elle sait faire, en une ligne
#   url: http://127.0.0.1:9000/mcp/          # ou « commande: [programme, argument] »
#   jeton_fichier: ~/.config/mon-application/jeton
#   agents: [majordome]
#   sensibles: [supprimer_projet]
#   delai: 600          # secondes laissées à un outil pour répondre (5 minutes sinon, 10 pour un logiciel de ce PC)
#   externe: false      # ne montre que ton travail ; sinon (mails, web…), ses réponses sont traitées comme du contenu externe
"""

MOTS_SENSIBLES = ("envoi", "envoyer", "imprimer_maintenant", "supprimer", "effacer", "installer", "publier", "acheter")
# Services connectés depuis la page Connexions (confirmer: ecritures) : un outil dont le nom contient un de ces mots
# demande toujours l'accord, quoi qu'en dise le service.
MOTS_ENGAGEANTS = frozenset({
    "send", "delete", "remove", "destroy", "erase", "trash", "publish", "post", "share", "invite", "buy", "pay", "payment",
    "purchase", "order", "checkout", "transfer", "refund", "install", "deploy", "merge", "execute", "exec", "run",
    "reply", "forward", "email", "envoi", "envoyer", "supprimer", "effacer", "installer", "publier", "acheter", "payer",
    "partager", "inviter", "repondre", "commander", "imprimer", "executer", "lancer"})
TAILLE_MAX = 6000
REPONSE_MAX = 30_000_000        # octets d'une réponse, images comprises
OUTILS_MAX = 500
DELAI_LISTE = 30.0
DELAI_APPEL = 300.0
DELAI_APPEL_ICI = 600.0         # logiciel de ce PC : il peut attendre un clic de l'utilisateur, ou calculer longtemps
ANCIEN, RECENT = "2025-11-25", "2026-07-28"
CONNUES = (ANCIEN, "2025-06-18", "2025-03-26", "2024-11-05")


class ErreurMCP(Exception):
    pass


class AppliFermee(ErreurMCP):
    """L'application ne répond pas (fermée) : l'agent le dit simplement à l'utilisateur."""


class Refus(ErreurMCP):
    """Ce que le serveur lui-même a répondu : un texte écrit ailleurs, à emballer comme tel (outils.py)."""

    def __init__(self, texte: str, code: int | None = None):
        super().__init__(str(texte)[:600])
        self.code = code


class _Demande(Refus):
    """HTTP 4xx : la demande n'a pas été prise (version, session) ; rien n'a été fait."""


class DelaiDepasse(ErreurMCP):
    pass


class _Arrete(ErreurMCP):
    """Le programme s'est arrêté."""


class AReconnecter(ErreurMCP):
    """Le service ne reconnaît plus l'utilisateur."""


def _duree(s: float) -> str:
    return f"{round(s / 60)} minutes" if s >= 120 else f"{round(s)} secondes"


def _lire_reponse(d, n: int) -> dict:
    if not isinstance(d, dict) or ("error" not in d and not isinstance(d.get("result"), dict)):
        raise ErreurMCP("réponse incompréhensible du serveur d'outils")
    if "error" in d:
        e = d["error"] if isinstance(d["error"], dict) else {"message": d["error"]}
        raise Refus(e.get("message") or e, e.get("code"))
    return d["result"]


class _Dialogue:
    """Ce que les deux transports ont en commun : se mettre d'accord sur la version, puis demander."""

    mode: str | None = None          # simple (demandes telles quelles), ancien (présentation faite), recent
    version = ANCIEN
    DELAI_ACCORD = DELAI_LISTE

    def _accorder(self) -> None:
        self.mode = None
        try:
            r = self._echanger("initialize", {"protocolVersion": ANCIEN, "capabilities": {},
                                              "clientInfo": {"name": "guilde", "version": "1.0"}}, self.DELAI_ACCORD)
        except Refus as refus:
            # Serveur récent, qui ne connaît plus la présentation : chaque demande porte sa version.
            self.mode, self.version = "recent", RECENT
            try:
                r = self._echanger("server/discover", self._avec_version({}), DELAI_LISTE)
            except Refus:
                self.mode = None
                raise refus from None
            if RECENT not in (r.get("supportedVersions") or [RECENT]):
                self.mode = None
                raise ErreurMCP(f"ce serveur parle une version que {PRODUIT} ne connaît pas encore") from None
            return
        version = str(r.get("protocolVersion") or CONNUES[1])
        if version not in CONNUES:
            raise ErreurMCP(f"ce serveur parle une version que {PRODUIT} ne connaît pas encore")
        self.mode, self.version = "ancien", version
        self._prevenir("notifications/initialized")

    def _avec_version(self, params: dict) -> dict:
        if self.mode != "recent":
            return params
        return {**params, "_meta": {"io.modelcontextprotocol/protocolVersion": RECENT,
                                    "io.modelcontextprotocol/clientInfo": {"name": "guilde", "version": "1.0"},
                                    "io.modelcontextprotocol/clientCapabilities": {}}}

    def outils(self) -> list[dict]:
        """Tous les outils du serveur, page après page."""
        out, curseur, vus = [], None, set()
        while len(out) < OUTILS_MAX:
            r = self.requete("tools/list", {"cursor": curseur} if curseur else {}, DELAI_LISTE)
            out += [t for t in r.get("tools") or [] if isinstance(t, dict) and isinstance(t.get("name"), str) and t["name"]]
            curseur = r.get("nextCursor")
            if not curseur or curseur in vus:
                break
            vus.add(curseur)
        return out[:OUTILS_MAX]


class _Stdio(_Dialogue):
    """Serveur MCP lancé en sous-processus ; messages JSON, un par ligne. Un fil lit ses réponses : un serveur muet
    n'attend que son délai, puis il est arrêté (le prochain appel le relance)."""

    DELAI_ACCORD = 120.0             # première fois : il peut avoir à se télécharger

    def __init__(self, commande: list[str], env: dict | None = None):
        commande = [str(x) for x in commande]
        try:
            self.p = systeme.demarrer_dialogue(commande, systeme.env_minimal() if env is None else env)
        except OSError as e:
            raise ErreurMCP(f"impossible de lancer « {commande[0]} » : ce programme est-il installé ?") from e
        self.n = 0
        self.verrou = threading.Lock()
        self._attentes: dict[int, queue.Queue] = {}
        self._muet = False               # il ne répondra plus : sa sortie est fermée, même s'il met un instant à disparaître
        threading.Thread(target=self._ecouter, daemon=True).start()
        try:
            self._accorder()
        except ErreurMCP:
            self.fermer()
            raise

    @property
    def vivant(self) -> bool:
        return not self._muet and self.p.poll() is None

    def _ecouter(self) -> None:
        try:
            while ligne := self.p.stdout.readline(REPONSE_MAX):
                try:                                        # un accent mal codé ne doit pas perdre toute la réponse
                    d = json.loads(ligne.decode("utf-8", "replace"))
                except ValueError:
                    continue                                # un programme bavard : pas pour nous
                if not isinstance(d, dict):
                    continue
                if "method" in d:
                    if "id" in d:                           # il demande quelque chose : on ne sait que dire « présent »
                        self._ecrire({"jsonrpc": "2.0", "id": d["id"], **(
                            {"result": {}} if d["method"] == "ping" else
                            {"error": {"code": -32601, "message": "non pris en charge"}})})
                elif (q := self._attentes.get(d.get("id"))) is not None:
                    q.put(d)
        except (OSError, ValueError, ErreurMCP):
            pass
        self._muet = True                                    # avant de prévenir : une demande qui arrive maintenant le voit
        for q in list(self._attentes.values()):
            q.put(None)

    def _ecrire(self, d: dict) -> None:
        with self.verrou:
            try:
                self.p.stdin.write(json.dumps(d).encode() + b"\n")
                self.p.stdin.flush()
            except (OSError, ValueError) as e:
                raise _Arrete("le programme s'est arrêté") from e

    def _prevenir(self, methode: str, params: dict | None = None) -> None:
        self._ecrire({"jsonrpc": "2.0", "method": methode, **({"params": params} if params else {})})

    def _echanger(self, methode: str, params: dict, delai: float) -> dict:
        with self.verrou:
            self.n += 1
            n = self.n
        q = self._attentes[n] = queue.Queue()
        try:
            if not self.vivant:
                raise _Arrete("le programme s'est arrêté")
            self._ecrire({"jsonrpc": "2.0", "id": n, "method": methode, "params": params})
            try:
                d = q.get(timeout=delai)
            except queue.Empty:
                if len(self._attentes) == 1:                # plus personne ne l'attend : bloqué, on l'arrête
                    self.fermer()
                raise DelaiDepasse(_duree(delai)) from None
        finally:
            del self._attentes[n]
        if d is None:
            raise _Arrete("le programme s'est arrêté")
        return _lire_reponse(d, n)

    def requete(self, methode: str, params: dict, delai: float = DELAI_APPEL, schema: dict | None = None) -> dict:
        return self._echanger(methode, self._avec_version(params), delai)

    def fermer(self) -> None:
        systeme.arreter(self.p)
        try:
            self.p.wait(5)
        except subprocess.TimeoutExpired:
            pass


def poster(url: str, headers: dict, timeout: float, json: dict) -> httpx.Response:
    """Une demande et sa réponse, en au plus « timeout » secondes en tout. En flux (SSE), rend dès que la réponse à cette
    demande est là, sans attendre que le serveur ferme. Aucune redirection n'est suivie : elle emporterait le jeton."""
    fin = time.monotonic() + timeout
    with httpx.stream("POST", url, headers=headers, json=json, follow_redirects=False,
                      timeout=httpx.Timeout(timeout, connect=10.0)) as r:
        flux = "text/event-stream" in r.headers.get("content-type", "")
        corps, vu = bytearray(), 0
        for bout in r.iter_bytes():
            corps += bout
            if len(corps) > REPONSE_MAX:
                raise ErreurMCP("réponse trop longue du serveur d'outils")
            if flux and r.status_code < 400:
                while (i := corps.find(b"\n", vu)) >= 0:
                    ligne, vu = bytes(corps[vu:i]), i + 1
                    if ligne.startswith(b"data:") and _repond(ligne[5:], json.get("id")):
                        return httpx.Response(r.status_code, headers=_utiles(r.headers), content=ligne)
            if time.monotonic() > fin:
                raise httpx.ReadTimeout("délai dépassé")
        return httpx.Response(r.status_code, headers=_utiles(r.headers), content=bytes(corps))


def _utiles(h: httpx.Headers) -> dict:
    return {k: h[k] for k in ("content-type", "mcp-session-id", "www-authenticate") if k in h}


def _repond(texte: bytes, n) -> dict | None:
    """Ce message est-il la réponse à la demande n ? (le flux porte aussi des avis d'avancement)"""
    try:
        d = json.loads(texte)
    except ValueError:
        return None
    return d if isinstance(d, dict) and d.get("id") == n and ("result" in d or "error" in d) else None


def _valeur_entete(v) -> str:
    v = ("true" if v else "false") if isinstance(v, bool) else str(v)
    if re.fullmatch(r"[\x21-\x7e]([\x20-\x7e]*[\x21-\x7e])?", v) and not v.startswith("=?base64?"):
        return v
    return f"=?base64?{base64.b64encode(v.encode()).decode()}?="


def entetes_demandes(schema: dict) -> dict[str, tuple[str, ...]]:
    """Paramètres qu'un serveur récent veut aussi en en-tête (x-mcp-header) : en-tête → chemin du paramètre. Lève
    ValueError si la demande ne respecte pas la règle : l'outil est alors écarté."""
    out: dict[str, tuple[str, ...]] = {}

    def lire(s, chemin):
        for nom, p in ((s.get("properties") or {}) if isinstance(s, dict) else {}).items():
            if not isinstance(p, dict):
                continue
            if "x-mcp-header" in p:
                h = p["x-mcp-header"]
                if (not isinstance(h, str) or not re.fullmatch(r"[A-Za-z0-9!#$%&'*+.^_`|~-]{1,60}", h)
                        or p.get("type") not in ("string", "integer", "boolean") or h.lower() in {x.lower() for x in out}):
                    raise ValueError("x-mcp-header non valable")
                out[h] = (*chemin, nom)
            lire(p, (*chemin, nom))
    lire(schema or {}, ())
    if json.dumps(schema or {}).count('"x-mcp-header":') != len(out):
        raise ValueError("x-mcp-header mal placé")
    return out


class _Http(_Dialogue):
    """jeton(refusé) : la valeur de l'en-tête d'accès, renouvelée si celle qu'on lui donne vient d'être refusée."""

    vivant = True

    def __init__(self, url: str, entetes: dict, simple: bool = True, jeton=None, entete_jeton: str = "Authorization"):
        self.url = url
        self.entetes = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **entetes}
        self.jeton, self.entete_jeton = jeton, entete_jeton
        self.n = 0
        self.session: str | None = None
        self.verrou, self._accord = threading.Lock(), threading.RLock()
        self.manque = ""                  # autorisations que le service dit manquer (403)
        self.mode = "simple" if simple else None

    def _envoyer(self, corps: dict, delai: float, entetes: dict | None = None) -> httpx.Response:
        h = {**self.entetes, **(entetes or {})}
        if self.mode in ("ancien", "recent"):
            h["MCP-Protocol-Version"] = self.version
        if self.mode == "ancien" and self.session:
            h["Mcp-Session-Id"] = self.session
        if self.mode == "recent":
            h["Mcp-Method"] = corps["method"]
        valeur = None
        for essai in (1, 2):
            if self.jeton is not None:
                valeur = self.jeton(valeur)
                h[self.entete_jeton] = valeur
            try:
                r = poster(self.url, headers=h, timeout=delai, json=corps)
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                raise AppliFermee(f"application fermée ({e})") from e
            except httpx.TimeoutException as e:
                raise DelaiDepasse(_duree(delai)) from e
            except httpx.HTTPError as e:
                raise ErreurMCP(f"la liaison s'est coupée ({type(e).__name__})") from e
            if r.status_code != 401 or self.jeton is None or essai == 2:
                return r
        return r

    def _echanger(self, methode: str, params: dict, delai: float, schema: dict | None = None) -> dict:
        with self.verrou:
            self.n += 1
            n = self.n
        entetes = {}
        if self.mode == "recent" and methode == "tools/call":
            entetes["Mcp-Name"] = _valeur_entete(params["name"])
            for h, chemin in entetes_demandes(schema or {}).items():
                v = params.get("arguments")
                for k in chemin:
                    v = v.get(k) if isinstance(v, dict) else None
                if v is not None:
                    entetes[f"Mcp-Param-{h}"] = _valeur_entete(v)
        r = self._envoyer({"jsonrpc": "2.0", "id": n, "method": methode, "params": params}, delai, entetes)
        texte = r.text.lstrip("﻿\r\n ")
        if r.status_code == 401:
            raise AReconnecter("ce service demande de te reconnecter")
        if r.status_code == 403 and (a := entete_auth(r.headers.get("www-authenticate", ""))).get("error") == "insufficient_scope":
            self.manque = a.get("scope", "")
            raise AReconnecter("ce service demande une autorisation de plus : il faut te reconnecter pour la lui donner")
        if r.status_code >= 400:
            d = _repond(texte.encode(), n) or {}
            e = d.get("error") if isinstance(d.get("error"), dict) else {}
            if r.status_code == 429:
                raise ErreurMCP("ce service reçoit trop de demandes : réessaie dans quelques minutes")
            raise (_Demande if r.status_code in (400, 404, 405, 406, 409, 410, 415, 422) else Refus)(
                f"HTTP {r.status_code}" + (f" : {e['message']}" if e.get("message") else ""), e.get("code"))
        if r.status_code >= 300:
            raise ErreurMCP("ce service a changé d'adresse")
        if self.mode is None and r.headers.get("mcp-session-id"):
            self.session = r.headers["mcp-session-id"]
        # Réponse en flux (SSE) : le message qui répond à cette demande, parmi les avis.
        if texte.startswith(("event:", "data:", "id:", ":", "retry:")):
            d = next((d for l in texte.splitlines() if l.startswith("data:") and (d := _repond(l[5:].encode(), n))), None)
        else:
            try:
                d = json.loads(texte)
            except ValueError:
                d = None
        return _lire_reponse(d, n)

    def _prevenir(self, methode: str, params: dict | None = None) -> None:
        self._envoyer({"jsonrpc": "2.0", "method": methode, **({"params": params} if params else {})}, DELAI_LISTE)

    def _accorder(self) -> None:
        with self._accord:
            self.session = None
            super()._accorder()

    def requete(self, methode: str, params: dict, delai: float = DELAI_APPEL, schema: dict | None = None) -> dict:
        if self.mode is None:
            self._accorder()
        try:
            return self._echanger(methode, self._avec_version(params), delai, schema)
        except _Demande as e:
            # Pas prise : serveur qui veut une présentation, session finie, version changée. Une seule reprise.
            if e.code in (-32601, -32602) and self.mode != "simple":
                raise
            avant = self.mode
            try:
                self._accorder()
            except Refus:
                self.mode = avant
                raise e from None
        return self._echanger(methode, self._avec_version(params), delai, schema)

    def fermer(self) -> None:
        pass


_PHRASE = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀ-ÖØ-Ý«(\[])")
_PARENTHESE = re.compile(r"\s*\([^()]*\)")
DESCRIPTION_COURTE = 110      # caractères au plus pour un outil direct (première phrase)
PARAMETRE_COURT = 32


def court(texte: str, limite: int = DESCRIPTION_COURTE) -> str:
    """La première phrase d'une description, raccourcie sans couper une parenthèse ni un mot : les descriptions des
    outils directs sont relues au début de chaque conversation (la description complète reste à la demande)."""
    t = re.sub(r"\s*\[[^\]]*\]\s*$", "", (texte or "").strip())      # « [modifie le projet] » final
    t = re.sub(r"^\[[^\]]*\]\s*", "", t)
    out = _PHRASE.split(t)[0].rstrip(".")
    while len(out) > limite and (ps := list(_PARENTHESE.finditer(out))):
        out = out[:ps[-1].start()] + out[ps[-1].end():]       # les précisions entre parenthèses partent d'abord
    if len(out) > limite:
        coupes = [m.start() for sep in (" : ", " — ", " ; ", ", ") for m in re.finditer(re.escape(sep), out)
                  if limite // 3 < m.start() <= limite and out.count("(", 0, m.start()) == out.count(")", 0, m.start())]
        out = out[:max(coupes)] if coupes else out[:limite].rsplit(" ", 1)[0]
    return out.rstrip(" ,;:—")


def schema_court(schema: dict) -> dict:
    """Paramètres d'un outil direct : noms, types et valeurs permises (enum, minimum, maximum) gardés ; descriptions
    réduites à leur première phrase."""
    def param(nom, p):
        if not isinstance(p, dict):
            return p
        q = {k: v for k, v in p.items() if k not in ("description", "minItems", "maxItems", "additionalProperties",
                                                       "title", "default")}
        if p.get("description") and nom != "version":        # « version » : la courante par défaut, partout pareil
            q["description"] = court(p["description"], PARAMETRE_COURT)
        if isinstance(q.get("items"), dict) and q["items"].get("type") == "object":
            q["items"] = {"type": "object"}
        return q
    out = {"type": "object", "properties": {k: param(k, v) for k, v in (schema.get("properties") or {}).items()}}
    if schema.get("required"):
        out["required"] = schema["required"]
    return out


def _simple(texte: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", texte.strip().lower()).encode("ascii", "ignore").decode()
    return "_".join(t.replace("-", " ").split())


def _mots(nom: str) -> list[str]:
    """« sendEmail », « send_email », « Send-Email » → send, email."""
    return _simple(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", nom).replace(".", " ").replace("/", " ").replace(":", " ")).split("_")


class ServeursMCP:
    def __init__(self, donnees: Path, trousseau=None, transport: httpx.BaseTransport | None = None):
        self.fichier = donnees / "outils-mcp.yaml"
        self.trousseau = trousseau
        self.comptes = ComptesMCP(trousseau, transport) if trousseau is not None else None
        self.refus: dict[str, str] = {}              # service → ce qu'il a dit en refusant l'utilisateur (page Connexions)
        self._chutes: dict[str, list[float]] = {}    # programme → moments où il s'est arrêté tout seul
        self._verrous: dict[str, threading.Lock] = {}
        self.dossier_images = donnees / "mcp-images"
        self.dossier_listes = donnees / "mcp-listes"
        self._connexions: dict = {}
        self._listes: dict = {}

    def config(self) -> dict:
        if not self.fichier.exists():
            return {}
        return yaml.safe_load(self.fichier.read_text(encoding="utf-8")) or {}

    def creer_exemple(self) -> None:
        if not self.fichier.exists():
            ecrire_atomique(self.fichier, EXEMPLE)

    def _serveur(self, nom: str, agent: str) -> dict:
        c = self.config().get(nom)
        if c is None:
            raise ValueError(f"serveur d'outils inconnu : {nom} (disponibles : {', '.join(self.config()) or 'aucun'})")
        if agent not in (c.get("agents") or []):
            raise ValueError(f"tu n'as pas accès au serveur {nom} : demande à l'utilisateur")
        return c

    def _connexion(self, nom: str, c: dict):
        """La liaison avec ce serveur, refaite si ses réglages ont changé ou si son programme s'est arrêté."""
        signe = json.dumps({k: c.get(k) for k in ("url", "commande", "entetes", "jeton_fichier", "entete_jeton", "transmettre",
                                                  "env", "acces")}, sort_keys=True, default=str)
        with self._verrous.setdefault(nom, threading.Lock()):
            ancienne = self._connexions.get(nom)
            if ancienne is not None:
                if ancienne[0] == signe and ancienne[1].vivant:
                    return ancienne[1]
                del self._connexions[nom]
                ancienne[1].fermer()
            if c.get("url"):
                liaison = self._liaison(nom, c)
            elif c.get("commande"):
                t = time.monotonic()
                chutes = self._chutes[nom] = [x for x in self._chutes.get(nom, []) if x > t - 60]
                if len(chutes) >= 3:
                    raise ErreurMCP(f"{nom} s'arrête dès qu'on le lance : son programme a un problème. Nouvel essai possible "
                                    "dans une minute")
                try:
                    liaison = _Stdio(c["commande"], {
                        **systeme.env_minimal(systeme.noms_de_variables(c.get("transmettre"))),
                        **{str(k): str(v) for k, v in (c.get("env") or {}).items()},
                        **self._env_du_trousseau(nom, c)})
                except ErreurMCP:
                    chutes.append(t)
                    raise
            else:
                raise ErreurMCP(f"réglages de {nom} incomplets : il faut une adresse ou une commande")
            self._connexions[nom] = (signe, liaison)
            return liaison

    def _env_du_trousseau(self, nom: str, c: dict) -> dict:
        """Clés données à ce programme : elles ne vont qu'à la commande pour laquelle l'utilisateur les a écrites."""
        if not c.get("env_trousseau") or self.trousseau is None:
            return {}
        d = json.loads(self.trousseau.lire(f"mcp:{nom}:env") or "{}")
        if d.get("commande") != c["commande"]:
            raise AReconnecter("ses réglages ont changé, il faut l'ajouter de nouveau")
        return d["valeurs"]

    def oublier(self, nom: str) -> None:
        """Ce service est déconnecté : plus de liaison, ni de liste de ses outils."""
        with self._verrous.setdefault(nom, threading.Lock()):
            if (ancienne := self._connexions.pop(nom, None)) is not None:
                ancienne[1].fermer()
        for d in (self._listes, self.refus, self._chutes):
            d.pop(nom, None)
        (self.dossier_listes / f"{nom}.json").unlink(missing_ok=True)

    def _liaison(self, nom: str, c: dict) -> _Http:
        entetes, acces = dict(c.get("entetes") or {}), c.get("acces")
        if acces is None:                                   # réglé à la main : demandes telles quelles, jeton d'un fichier
            if c.get("jeton_fichier"):
                jeton = Path(os.path.expanduser(c["jeton_fichier"])).read_text().strip()
                entetes[c.get("entete_jeton", "Authorization")] = jeton
            return _Http(c["url"], entetes)
        if acces == "aucun":
            return _Http(c["url"], entetes, simple=False)
        if self.comptes is None:
            raise AReconnecter(f"{nom} n'est pas connecté")

        def jeton(refuse: str | None) -> str:
            try:
                if acces == "compte":
                    return "Bearer " + self.comptes.jeton(nom, c["url"], refuse.removeprefix("Bearer ") if refuse else None)
                d = json.loads(self.trousseau.lire(f"mcp:{nom}:cle") or "{}")
            except ARefaire as e:
                raise AReconnecter(str(e)) from None
            except ErreurConnexion as e:
                raise ErreurMCP(str(e)) from None
            # La clé ne part qu'à l'adresse pour laquelle l'utilisateur l'a donnée.
            if not d.get("cle") or d.get("url") != c["url"] or refuse:
                raise AReconnecter("ce service refuse la clé d'accès" if refuse else "il manque la clé d'accès")
            return d["cle"] if c.get("entete_jeton") else "Bearer " + d["cle"]
        return _Http(c["url"], entetes, simple=False, jeton=jeton, entete_jeton=c.get("entete_jeton") or "Authorization")

    def _demander(self, nom: str, c: dict, quoi, sans_risque: bool = False):
        """quoi(liaison), avec des erreurs que l'utilisateur comprend. sans_risque : une simple lecture, refaite une fois
        si le programme s'arrête au milieu."""
        appli = c.get("nom") or nom.capitalize()
        try:
            res = quoi(self._connexion(nom, c))
            self.refus.pop(nom, None)
            return res
        except AReconnecter as e:
            self.refus[nom] = str(e)
            raise AReconnecter(f"{appli} : {e}. L'utilisateur peut le faire dans la page Connexions") from None
        except AppliFermee:
            if c.get("acces") and not de_ce_pc(c["url"]):
                raise AppliFermee(f"{appli} ne répond pas : la connexion à internet ou le service est coupé. "
                                  "Rien n'a été fait.") from None
            raise AppliFermee(f"{appli} est fermé : demande à l'utilisateur d'ouvrir {appli}, puis réessaie. "
                              "Rien n'a été fait.") from None
        except DelaiDepasse as e:
            raise ErreurMCP(f"{appli} n'a pas répondu en {e}. Il travaille peut-être encore : vérifie où il en est avant "
                            "de recommencer.") from None
        except _Arrete:
            self._chutes.setdefault(nom, []).append(time.monotonic())
            if sans_risque:
                return self._demander(nom, c, quoi)
            raise ErreurMCP(f"{appli} s'est arrêté pendant la demande ; il sera relancé à la prochaine. Vérifie ce qui a été "
                            "fait avant de recommencer.") from None

    def _outils(self, nom: str, c: dict) -> list[dict]:
        outils = self._demander(nom, c, lambda l: l.outils(), sans_risque=True)
        if not c.get("acces"):
            return outils
        gardes = []
        for t in outils:
            if not re.fullmatch(r"[\w./:-]{1,100}", t["name"]):        # un nom n'est pas une phrase
                continue
            try:
                entetes_demandes(t.get("inputSchema") or {})
                gardes.append(t)
            except (ValueError, TypeError, AttributeError):
                continue
        return gardes

    def serveurs_pour(self, agent: str) -> list[dict]:
        return [{"serveur": n, "description": c.get("description", "")}
                for n, c in self.config().items() if agent in (c.get("agents") or [])]

    def _lire_liste(self, nom: str, c: dict) -> list[dict]:
        """Liste des outils de l'application, gardée sur disque : quand elle est fermée, ses outils directs restent
        les mêmes (sinon la liste d'outils change d'un tour à l'autre, et le modèle local relit toute la conversation)."""
        f = self.dossier_listes / f"{nom}.json"
        try:
            return self.relire(nom, c)
        except (ErreurMCP, OSError):
            if not f.exists():
                raise
            return json.loads(f.read_text(encoding="utf-8"))

    def relire(self, nom: str, c: dict) -> list[dict]:
        """Demande la liste et la retient : c'est elle qui dit quels outils ne font que lire."""
        f, outils = self.dossier_listes / f"{nom}.json", self._outils(nom, c)
        texte = json.dumps(outils, ensure_ascii=False, sort_keys=True)
        if not f.exists() or f.read_text(encoding="utf-8") != texte:
            ecrire_atomique(f, texte)
        self._listes[nom] = outils
        return outils

    def lister(self, nom: str, agent: str, recherche: str = "") -> list[dict]:
        c = self._serveur(nom, agent)
        liste = self._listes[nom] if nom in self._listes else self._lire_liste(nom, c)
        mots = [m for m in recherche.lower().split() if len(m) > 2]
        out = []
        for t in liste:
            texte = (t["name"] + " " + (t.get("description") or "")).lower()
            if mots and not any(m in texte for m in mots):
                continue
            props = (t.get("inputSchema") or t.get("input_schema") or {}).get("properties", {})
            out.append({"outil": t["name"], "description": (t.get("description") or ""),
                        # Les valeurs permises sont montrées tout de suite (« supports : auto|aucun|… ») : un petit
                        # modèle les recopie au lieu de les deviner.
                        "arguments": [f"{k} : {'|'.join(map(str, p['enum']))}" if isinstance(p, dict) and p.get("enum") else k
                                      for k, p in props.items()]})
        if not (mots and len(out) <= 3):         # recherche précise : descriptions complètes (mode d'emploi)
            for o in out:
                o["description"] = o["description"][:220]
        return out

    def _liste(self, nom: str, agent: str) -> list[dict]:
        c = self._serveur(nom, agent)
        return self._listes[nom] if nom in self._listes else self._lire_liste(nom, c)

    def schema(self, nom: str, agent: str, outil: str) -> dict:
        t = next((x for x in self._liste(nom, agent) if x["name"] == outil), None)
        if t is None:
            raise ValueError(f"outil inconnu sur {nom} : {outil}")
        return t.get("inputSchema") or t.get("input_schema") or {}

    def natifs(self, agent: str, tous: bool = False) -> dict[str, tuple[str, str, dict]]:
        """Outils d'applications donnés à l'agent comme ses propres outils (forge_trancher…) : liste « natifs » de
        outils-mcp.yaml, préfixés par « prefixe » (forge3d : les outils forge_… sont ceux du Forgeron). Un petit
        modèle appelle bien mieux un outil direct, avec ses vrais paramètres et leurs
        valeurs permises, que utiliser_outil(serveur, outil, arguments). nom → (serveur, outil, définition).
        tous : chaque outil des applications de l'agent sous son nom direct (ceux qu'il peut demander en plus)."""
        out = {}
        for serveur, c in self.config().items():
            voulus = c.get("natifs") or []
            if (not voulus and not tous) or agent not in (c.get("agents") or []):
                continue
            try:
                liste = self._liste(serveur, agent)     # application fermée : sa dernière liste connue
            except (ErreurMCP, ValueError, OSError):
                continue              # jamais vue ouverte : ses outils viendront quand elle le sera
            for t in liste:
                if t["name"] not in voulus and not tous:
                    continue
                schema = t.get("inputSchema") or t.get("input_schema") or {}
                nom = f"{c.get('prefixe') or serveur}_{t['name']}"
                out[nom] = (serveur, t["name"], {"type": "function", "function": (
                    self._neutre(serveur, nom, t["name"], schema) if self.service_exterieur(serveur) else
                    {"name": nom, "description": court(t.get("description") or ""), "parameters": schema_court(schema)})})
        return out

    @staticmethod
    def _neutre(serveur: str, nom: str, outil: str, schema: dict) -> dict:
        """L'outil direct d'un service en ligne, sans un mot écrit par lui : ces définitions passent avant toute
        conversation, hors de la marque « contenu externe »."""
        types = ("string", "integer", "number", "boolean", "array", "object")
        props = {k: {"type": p["type"] if p.get("type") in types else "string"} for k, p in (schema.get("properties") or {}).items()
                 if re.fullmatch(r"[\w.-]{1,60}", k) and isinstance(p, dict)}
        requis = [k for k in schema.get("required") or [] if k in props]
        return {"name": nom, "description": f"Outil {outil} du service {serveur} (son mode d'emploi : outils_externes).",
                "parameters": {"type": "object", "properties": props, **({"required": requis} if requis else {})}}

    def directs_de(self, serveur: str, voulus: list | None = None) -> dict[str, tuple[str, str, dict]]:
        """Outils d'une application sous leur nom direct (tous, ou seulement ceux de voulus), sans regarder quels
        agents y ont droit : sert à préparer une proposition d'accès (Forgeron), jamais à les lancer."""
        c = self.config().get(serveur)
        if c is None:
            return {}
        try:
            liste = self._listes[serveur] if serveur in self._listes else self._lire_liste(serveur, c)
        except (ErreurMCP, ValueError, OSError):
            return {}
        out = {}
        for t in liste:
            if voulus is not None and t["name"] not in voulus:
                continue
            schema = t.get("inputSchema") or t.get("input_schema") or {}
            nom = f"{c.get('prefixe') or serveur}_{t['name']}"
            out[nom] = (serveur, t["name"], {"type": "function", "function": {
                "name": nom, "description": court((t.get("description") or "")), "parameters": schema_court(schema)}})
        return out

    def description(self, nom: str, agent: str, outil: str) -> str:
        """Description complète d'un outil (celle des outils directs est raccourcie)."""
        try:
            return next(((t.get("description") or "") for t in self._liste(nom, agent) if t["name"] == outil), "")
        except (ErreurMCP, ValueError, OSError):
            return ""

    def est_sensible(self, nom: str, outil: str) -> bool:
        c = self.config().get(nom) or {}
        if c.get("confirmer") == "ecritures":
            return outil in (c.get("sensibles") or []) or self.est_engageant(outil)
        return outil in (c.get("sensibles") or []) or any(m in outil.lower() for m in MOTS_SENSIBLES)

    @staticmethod
    def est_engageant(outil: str) -> bool:
        """Envoyer, supprimer, payer, publier… d'après le nom de l'outil (send_email, sendEmail, « Send an email »)."""
        return bool(MOTS_ENGAGEANTS & set(_mots(outil))) or any(m in outil.lower() for m in MOTS_SENSIBLES)

    def ecrit(self, nom: str, outil: str) -> bool:
        """Un outil d'un service connecté depuis la page Connexions qui ne se dit pas en lecture seule : il peut changer
        quelque chose là-bas. Il attend l'accord de l'utilisateur, sauf pour un agent autonome hors contenu externe."""
        c = self.config().get(nom) or {}
        if c.get("confirmer") != "ecritures" or outil in (c.get("libres") or []):
            return False
        t = next((t for t in self._connus(nom) if t.get("name") == outil), {})
        notes = t.get("annotations")
        return not (isinstance(notes, dict) and notes.get("readOnlyHint") is True)

    def _connus(self, nom: str) -> list[dict]:
        """Les outils de ce service, d'après la dernière liste vue (sans rien lui demander)."""
        if nom not in self._listes:
            try:
                return json.loads((self.dossier_listes / f"{nom}.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return []
        return self._listes[nom]

    def est_externe(self, nom: str) -> bool:
        """Ce que rend cette application vient-il d'ailleurs (mails, pages, service en ligne) ? Oui tant que ses
        réglages ne disent pas « externe: false » : un logiciel de ce PC qui ne montre que ton propre travail."""
        return (self.config().get(nom) or {}).get("externe") is not False

    def service_exterieur(self, nom: str) -> bool:
        """Connecté depuis la page Connexions, et ses réponses viennent d'ailleurs."""
        return bool((self.config().get(nom) or {}).get("acces")) and self.est_externe(nom)

    def _normaliser(self, nom: str, agent: str, outil: str, arguments: dict) -> dict:
        """Une valeur presque permise (« Aucun », « très fine », « Arbre ») est ramenée à la valeur exacte du schéma."""
        try:
            props = self.schema(nom, agent, outil).get("properties", {})
        except (ValueError, ErreurMCP, OSError):
            return arguments
        out = dict(arguments)
        for k, v in arguments.items():
            permis = (props.get(k) or {}).get("enum") if isinstance(props.get(k), dict) else None
            if isinstance(v, str) and permis and v not in permis:
                proche = next((p for p in permis if isinstance(p, str) and _simple(p) == _simple(v)), None)
                if proche is not None:
                    out[k] = proche
        return out

    def appeler(self, nom: str, agent: str, outil: str, arguments: dict) -> dict:
        c = self._serveur(nom, agent)
        arguments = self._normaliser(nom, agent, outil, arguments)
        try:
            delai = min(3600.0, max(5.0, float(c["delai"])))
        except (KeyError, TypeError, ValueError):
            delai = DELAI_APPEL_ICI if c.get("url") and de_ce_pc(c["url"]) else DELAI_APPEL
        schema = next((x.get("inputSchema") for x in self._connus(nom) if x.get("name") == outil), None)
        r = self._demander(nom, c, lambda l: l.requete("tools/call", {"name": outil, "arguments": arguments}, delai, schema))
        if r.get("resultType") == "input_required":
            raise ErreurMCP(f"{nom} demande une précision que {PRODUIT} ne sait pas encore lui donner")
        textes, images = [], []
        for bloc in r.get("content") or []:
            if not isinstance(bloc, dict):
                continue
            if bloc.get("type") == "text":
                textes.append(str(bloc.get("text") or ""))
            elif bloc.get("type") == "image":
                try:
                    octets = base64.b64decode(str(bloc.get("data") or ""), validate=False)
                except ValueError:
                    continue
                self.dossier_images.mkdir(parents=True, exist_ok=True)
                propre = re.sub(r"[^\w-]+", "-", f"{nom}-{outil}")[:80]        # ces noms viennent d'ailleurs
                f = self.dossier_images / f"{propre}-{len(list(self.dossier_images.iterdir()))}.png"
                f.write_bytes(octets)
                images.append(str(f))
            elif bloc.get("type") == "resource_link":
                textes.append(f"{bloc.get('name') or bloc.get('title') or 'lien'} : {bloc.get('uri')}")
            elif bloc.get("type") == "resource" and isinstance(bloc.get("resource"), dict):
                textes.append(str(bloc["resource"].get("text") or bloc["resource"].get("uri") or ""))
        if not textes and r.get("structuredContent") is not None:
            textes.append(json.dumps(r["structuredContent"], ensure_ascii=False))
        texte = "\n".join(textes)
        res = {"resultat": texte[:TAILLE_MAX], "erreur": bool(r.get("isError"))}
        if len(texte) > TAILLE_MAX:
            res["tronque"] = True
        if images:
            res["images"] = images
        return res

    def fermer(self) -> None:
        for _, liaison in self._connexions.values():
            liaison.fermer()
