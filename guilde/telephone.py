"""Le téléphone Android de l'utilisateur : lire l'écran, le faire décrire, agir. Étape 1 : par adb (débogage sans fil).

Même idée que le bureau du PC (bureau.py) : l'agent lit l'écran en texte (l'arbre d'accessibilité donné par
« uiautomator dump »), compact et numéroté [n], et n'a recours à la vision (capture décrite par Qwen4) que si le texte
ne suffit pas. Pas de vidéo, pas de modèle sur le téléphone : il ne sert que de mains et d'yeux.

Le transport (TransportTelephone) est à part : adb aujourd'hui, l'appli compagnon plus tard (même interface).
Rien de réel sans session : l'agent la demande (demander_outil(nom="telephone")), l'utilisateur l'autorise sur une
fenêtre, elle se ferme par Stop, l'arrêt d'urgence ou après 10 minutes sans action. Modes par agent
(donnees/telephone.yaml, « agents: {majordome: reel} ») : « simulation » (l'agent dit ce qu'il ferait), « guide » (il dit
où appuyer, l'utilisateur le fait), « reel » ; sans réglage, réel pendant une session, simulation sinon. En réel, ce qui
envoie, paie, supprime, publie, installe ou donne une permission passe par une carte (telephone_garde.py) ; un mot de
passe, l'utilisateur le donne dans une fenêtre masquée (carte « telephone_secret ») ou le tape lui-même.
"""
from __future__ import annotations

import ipaddress
import os
import re
import subprocess
import threading
import time
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

import httpx
import yaml

from . import systeme
from .bureau import Bureau
from .telephone_garde import BLOQUER, CONFIRMER, avis

MODES = ("simulation", "guide", "reel")
ACTIONS = ("appuyer", "ecrire", "glisser", "retour", "accueil", "recents", "ouvrir", "attendre", "reveiller")
TOUCHES = {"retour": 4, "accueil": 3, "recents": 187, "reveiller": 224}      # KEYCODE_BACK, HOME, APP_SWITCH, WAKEUP
MAX_ACTIONS = 4
MAX_ELEMENTS = 40
MAX_CAR = 500
LARGEUR = 540                     # capture réduite pour la vision : assez pour lire, peu de jetons d'image
PAUSE = 0.6                       # le temps qu'Android redessine après un geste
FICHIER_UI = "/data/local/tmp/flamou-ui.xml"
SESSION_S = 10 * 60               # une session se ferme après 10 minutes sans action
DEMANDE_S = 30 * 60               # une demande d'accès non décidée après 30 minutes n'ouvre plus rien
RESEAUX_TAILSCALE = (
    ipaddress.ip_network("100.64.0.0/10"),           # Tailscale IPv4
    ipaddress.ip_network("fd7a:115c:a1e0::/48"),     # Tailscale IPv6
)
RESEAUX_LOCAUX = (
    ipaddress.ip_network("10.0.0.0/8"),              # RFC 1918
    ipaddress.ip_network("172.16.0.0/12"),           # RFC 1918
    ipaddress.ip_network("192.168.0.0/16"),          # RFC 1918
)
RESEAUX_BOUCLE = (
    ipaddress.ip_network("127.0.0.1/32"),            # boucle locale (tests)
    ipaddress.ip_network("::1/128"),
)
RESEAUX_APPLI = RESEAUX_LOCAUX + RESEAUX_TAILSCALE + RESEAUX_BOUCLE
RESEAUX_MODES = ("wifi", "tailscale")
NOMS_TOUCHES = {v: k for k, v in TOUCHES.items()}
REPRISE_MAIN = "L'utilisateur a repris la main sur son téléphone : session arrêtée."


class TelephoneInterrompu(RuntimeError):
    """Le téléphone signale que l'utilisateur a touché l'écran ou appuyé sur la pastille Stop."""


def _verifier_url_appli(url: str, reseau: str = "wifi") -> str:
    """L'appli compagnon n'est jointe que sur Wi-Fi local (RFC 1918), Tailscale ou 127.0.0.1 : jamais sur une IP
    publique, link-local ou par nom DNS. En mode « tailscale », les IP Wi-Fi locales sont aussi refusées."""
    mode = str(reseau or "wifi").strip().lower()
    if mode not in RESEAUX_MODES:
        raise ValueError(f"mode réseau invalide : {mode!r} (attendu wifi ou tailscale)")
    u = str(url or "").strip().rstrip("/")
    p = urllib.parse.urlparse(u)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("appli.url invalide : attendu http://192.168.x.y:8765 ou http://100.x.y.z:8765")
    try:
        ip = ipaddress.ip_address(p.hostname)
    except ValueError:
        raise ValueError("adresse refusée : l'appli téléphone exige une adresse IP locale ou Tailscale (pas de DNS)") from None
    permis = (RESEAUX_TAILSCALE + RESEAUX_BOUCLE) if mode == "tailscale" else RESEAUX_APPLI
    if not any(ip in r for r in permis):
        if mode == "tailscale":
            raise ValueError("adresse refusée : en mode Tailscale, seule une IP Tailscale (100.64.0.0/10) est autorisée")
        raise ValueError("adresse refusée : l'appli téléphone n'est joignable que sur le Wi-Fi local ou Tailscale")
    return u
BORNES = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")
ROLES = {"EditText": "champ", "AutoCompleteTextView": "champ", "Switch": "interrupteur", "SwitchCompat": "interrupteur",
         "SwitchMaterial": "interrupteur", "ToggleButton": "interrupteur", "CheckBox": "case", "CheckedTextView": "case",
         "RadioButton": "choix", "SeekBar": "curseur", "Spinner": "liste"}
# Noms courants donnés par l'agent → paquet (sinon : recherche dans les paquets installés).
APPS = {"reglages": "com.android.settings", "parametres": "com.android.settings", "settings": "com.android.settings",
        "chrome": "com.android.chrome", "play store": "com.android.vending", "gmail": "com.google.android.gm",
        "maps": "com.google.android.apps.maps", "youtube": "com.google.android.youtube"}


class TransportTelephone:
    """Ce que le téléphone sait faire, quel que soit le chemin (adb, appli compagnon). Coordonnées en pixels."""

    def arbre(self) -> str:                      # l'écran en XML, format uiautomator
        raise NotImplementedError

    def capture(self) -> bytes:                  # PNG
        raise NotImplementedError

    def toucher(self, x: int, y: int) -> None:
        raise NotImplementedError

    def glisser(self, x1: int, y1: int, x2: int, y2: int, duree_ms: int = 300) -> None:
        raise NotImplementedError

    def tout_selectionner(self) -> None:
        raise NotImplementedError

    def taper(self, texte: str) -> None:
        raise NotImplementedError

    def touche(self, code: int) -> None:
        raise NotImplementedError

    def ouvrir(self, paquet: str) -> None:
        raise NotImplementedError

    def paquets(self) -> list[str]:
        raise NotImplementedError

    def injecter_secret(self, secret: str) -> None:
        """Tape un secret (mot de passe) dans le champ qui a le focus. Jamais exposé au modèle ni noté nulle part : il
        vient de la fenêtre masquée de Flamou (carte « telephone_secret »)."""
        raise NotImplementedError

    def session(self, active: bool, agent: str = "", objectif: str = "") -> None:
        """Prévient le téléphone qu'une session commence ou se ferme (pastille Stop). Sans effet sur adb."""


def _texte_adb(texte: str) -> str:
    """Le texte pour « input text » : ASCII seulement (adb ne sait pas taper les accents), espaces en %s, entre
    apostrophes pour le shell du téléphone."""
    if any(ord(c) > 126 or c in "\n\r\t" for c in texte):
        raise ValueError("adb ne sait taper que l'ASCII sans retour à la ligne (pas d'accents ni d'emoji) : écris sans "
                         "accents, ou demande à l'utilisateur ; l'appli compagnon le fera plus tard")
    return "'" + texte.replace("'", "'\\''").replace(" ", "%s") + "'"


class TransportADB(TransportTelephone):
    """Par adb, déjà sur le PC. appareil : l'adresse donnée par « adb connect » (ip:port), si plusieurs sont branchés.
    lancer(args, delai) -> (code, stdout, stderr) : remplacé par un faux adb dans les tests."""

    def __init__(self, appareil: str | None = None, lancer=None):
        self.appareil = appareil
        self._lancer = lancer or self._subprocess

    @staticmethod
    def _subprocess(args: list[str], delai: float):
        adb = systeme.programme("adb")
        if not adb:
            raise OSError("adb introuvable sur ce PC (paquet android-tools-adb)")
        try:
            p = systeme.courir([adb, *args], capture_output=True, timeout=delai)
        except subprocess.TimeoutExpired:
            raise OSError("le téléphone ne répond pas (adb) : est-il allumé, sur le même réseau ?") from None
        return p.returncode, p.stdout, p.stderr

    def _adb(self, *args: str, delai: float = 15) -> bytes:
        code, out, err = self._lancer(([ "-s", self.appareil] if self.appareil else []) + list(args), delai)
        if code != 0:
            e = (err or out or b"").decode(errors="replace").strip()
            if "more than one" in e:
                raise OSError("plusieurs appareils branchés : indique « appareil » dans telephone.yaml")
            if any(m in e for m in ("no devices", "not found", "offline", "unauthorized")):
                raise OSError("téléphone non connecté à adb (débogage sans fil, voir docs/TELEPHONE.md)")
            raise OSError(f"adb : {e[:200]}")
        return out

    def _shell(self, *args: str) -> None:
        self._adb("shell", *args)

    def arbre(self) -> str:
        for essai in range(2):            # « could not get idle state » pendant une animation : une seconde fois
            out = self._adb("exec-out", f"uiautomator dump {FICHIER_UI} >/dev/null && cat {FICHIER_UI}", delai=20)
            xml = out.decode(errors="replace")
            if "<hierarchy" in xml:
                return xml
            time.sleep(0.5)
        raise OSError("l'écran du téléphone n'a pas pu être lu (uiautomator) : est-il allumé ? Sinon telephone_voir")

    def capture(self) -> bytes:
        png = self._adb("exec-out", "screencap", "-p", delai=20)
        if not png.startswith(b"\x89PNG"):
            raise OSError("capture du téléphone illisible")
        return png

    def toucher(self, x: int, y: int) -> None:
        self._shell("input", "tap", str(int(x)), str(int(y)))

    def glisser(self, x1: int, y1: int, x2: int, y2: int, duree_ms: int = 300) -> None:
        self._shell("input", "swipe", *(str(int(v)) for v in (x1, y1, x2, y2, duree_ms)))

    def tout_selectionner(self) -> None:
        self._shell("input", "keycombination", "113", "29")        # Ctrl+A : le texte tapé remplace l'ancien

    def taper(self, texte: str) -> None:
        self._shell("input", "text", _texte_adb(texte))

    def touche(self, code: int) -> None:
        self._shell("input", "keyevent", str(int(code)))

    def ouvrir(self, paquet: str) -> None:
        if not re.fullmatch(r"[A-Za-z][\w]*(\.\w+)+", paquet):
            raise ValueError(f"paquet « {paquet} » invalide")
        self._shell("monkey", "-p", paquet, "-c", "android.intent.category.LAUNCHER", "1")

    def paquets(self) -> list[str]:
        out = self._adb("shell", "pm", "list", "packages").decode(errors="replace")
        return [l[8:].strip() for l in out.splitlines() if l.startswith("package:")]

    def injecter_secret(self, secret: str) -> None:
        try:
            self.taper(secret)
        except (OSError, ValueError):
            raise OSError("le téléphone a refusé la saisie") from None      # jamais le secret dans un message


class TransportAppli(TransportTelephone):
    """Par HTTP sur Tailscale vers l'appli compagnon Android (port 8765 par défaut). Supporte l'Unicode complet
    (accents, emoji), la capture sans prompt et l'arrêt instantané quand l'utilisateur touche l'écran."""

    def __init__(self, url: str, jeton: str, delai: float = 15.0, reseau: str = "wifi"):
        self.reseau = reseau if reseau in RESEAUX_MODES else "wifi"
        self.url = _verifier_url_appli(url, reseau=self.reseau)
        j = str(jeton or "").strip()
        if not j:
            raise ValueError("appli.jeton manquant dans telephone.yaml")
        self._delai = delai
        self._dernier_toucher: tuple[int, int] | None = None
        self._client = httpx.Client(base_url=self.url, headers={"Authorization": f"Bearer {j}"}, timeout=delai)

    def fermer(self) -> None:
        try:
            self._client.close()
        except Exception:  # noqa: BLE001
            pass

    def __repr__(self) -> str:
        return f"TransportAppli({self.url!r})"          # jamais le jeton

    def _verifier(self, r: httpx.Response) -> None:
        if r.status_code == 401:
            raise OSError("jeton refusé par l'appli téléphone : vérifie telephone.yaml")
        if r.headers.get("X-Flamou-Interrompu") == "1":
            raise TelephoneInterrompu()
        if r.status_code == 409:
            try:
                if r.json().get("interrompu"):
                    raise TelephoneInterrompu()
            except ValueError:
                pass
        if r.status_code >= 400:
            try:
                msg = str(r.json().get("erreur") or f"HTTP {r.status_code}")
            except ValueError:
                msg = f"HTTP {r.status_code}"
            raise OSError(f"appli téléphone : {msg[:200]}")

    def _req(self, methode: str, chemin: str, *, corps: dict | None = None, delai: float | None = None) -> httpx.Response:
        try:
            r = self._client.request(methode, chemin, json=corps, timeout=delai or self._delai)
        except httpx.TimeoutException:
            raise OSError("le téléphone ne répond pas (appli) : Tailscale est-il actif ?") from None
        except httpx.HTTPError:
            raise OSError("appli téléphone injoignable : est-elle lancée sur Tailscale ?") from None
        self._verifier(r)
        return r

    def _json(self, r: httpx.Response) -> dict:
        try:
            d = r.json()
        except ValueError:
            raise OSError("réponse inattendue de l'appli téléphone") from None
        if isinstance(d, dict) and d.get("interrompu"):
            raise TelephoneInterrompu()
        return d if isinstance(d, dict) else {}

    def etat(self) -> dict:
        return self._json(self._req("GET", "/etat"))

    def arbre(self) -> str:
        r = self._req("GET", "/arbre", delai=20.0)
        if "json" in (r.headers.get("content-type") or "").casefold():
            self._json(r)
        if "<hierarchy" not in r.text:
            raise OSError("impossible de lire l'écran (appli) : le service d'accessibilité est-il actif ?")
        return r.text

    def capture(self) -> bytes:
        r = self._req("GET", "/capture", delai=20.0)
        if "json" in (r.headers.get("content-type") or "").casefold():
            self._json(r)
        return r.content

    def _action(self, corps: dict) -> dict:
        d = self._json(self._req("POST", "/action", corps=corps))
        if d.get("ok") is False:
            raise OSError(str(d.get("erreur") or "action refusée par le téléphone")[:200])
        return d

    def toucher(self, x: int, y: int) -> None:
        self._dernier_toucher = (int(x), int(y))
        self._action({"type": "appuyer", "x": int(x), "y": int(y)})

    def glisser(self, x1: int, y1: int, x2: int, y2: int, duree_ms: int = 300) -> None:
        self._action({"type": "glisser", "x1": int(x1), "y1": int(y1), "x2": int(x2), "y2": int(y2),
                      "duree_ms": int(duree_ms)})

    def tout_selectionner(self) -> None:
        pass                                            # ACTION_SET_TEXT remplace directement le champ

    def taper(self, texte: str) -> None:
        corps = {"type": "ecrire", "texte": texte}
        if self._dernier_toucher is not None:
            corps["x"], corps["y"] = self._dernier_toucher
        self._action(corps)

    def touche(self, code: int) -> None:
        nom = NOMS_TOUCHES.get(int(code))
        if not nom:
            raise ValueError(f"touche inconnue : {code}")
        self._action({"type": nom})

    def ouvrir(self, paquet: str) -> None:
        self._action({"type": "ouvrir", "application": paquet})

    def paquets(self) -> list[str]:
        return []

    def injecter_secret(self, secret: str) -> None:
        corps = {"texte": secret}
        if self._dernier_toucher is not None:
            corps["x"], corps["y"] = self._dernier_toucher
        try:
            d = self._json(self._req("POST", "/secret", corps=corps))
            if d.get("ok") is False:
                raise OSError("refusé")
        except TelephoneInterrompu:
            raise
        except (OSError, ValueError):
            raise OSError("le téléphone a refusé la saisie") from None      # jamais le secret dans un message

    def session(self, active: bool, agent: str = "", objectif: str = "") -> None:
        self._req("POST", "/session", corps={"active": bool(active), "agent": agent, "objectif": objectif[:200]},
                  delai=5.0)


def _sans_accents(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def analyser(xml: str) -> tuple[str, list[dict], tuple[int, int], str]:
    """(application à l'écran, éléments utiles dans l'ordre de l'écran, taille de l'écran, texte d'une boîte de
    dialogue). Un élément qui s'appuie sans texte prend celui de ses enfants (une ligne des réglages : titre et
    résumé), qui ne sont alors pas listés à part ; un texte déjà listé ne l'est pas deux fois."""
    i, j = xml.find("<hierarchy"), xml.rfind("</hierarchy>")
    if i < 0 or j < 0:
        raise OSError("l'écran du téléphone n'a pas pu être lu (uiautomator)")
    racine = ET.fromstring(xml[i:j + len("</hierarchy>")])
    items, vus, dialogue, paquets = [], set(), [], {}
    taille = [0, 0]

    def bornes(a):
        m = BORNES.fullmatch(a.get("bounds", ""))
        b = tuple(map(int, m.groups())) if m else None
        return b if b and b[2] > b[0] and b[3] > b[1] and a.get("visible-to-user") != "false" else None

    def libelle(a):
        return "" if a.get("password") == "true" else Bureau.masquer(
            " ".join((a.get("text") or a.get("content-desc") or "").split()))

    def actif(a):
        return (a.get("clickable") == "true" or a.get("long-clickable") == "true" or a.get("checkable") == "true"
                or "EditText" in a.get("class", "") or a.get("password") == "true")

    def textes(nd):
        out = []
        for c in nd.findall("node"):
            if bornes(c.attrib) and not actif(c.attrib):
                if t := libelle(c.attrib):
                    out.append(t)
                out += textes(c)
        return out

    def visiter(nd, absorbe):
        for c in nd.findall("node"):
            a = c.attrib
            b = bornes(a)
            if not b:
                continue
            taille[0], taille[1] = max(taille[0], b[2]), max(taille[1], b[3])
            paquets[a.get("package", "")] = paquets.get(a.get("package", ""), 0) + 1
            lib, cls, rid = libelle(a), a.get("class", ""), a.get("resource-id", "")
            if rid.endswith((":id/alertTitle", ":id/message", ":id/permission_message")) and lib:
                dialogue.append(lib)
            el = {"libelle": lib, "classe": cls, "rid": rid, "paquet": a.get("package", ""),
                  "x": (b[0] + b[2]) // 2, "y": (b[1] + b[3]) // 2, "mdp": a.get("password") == "true", "actif": False}
            if actif(a):
                fusion = not lib and not el["mdp"]
                if fusion:
                    el["libelle"] = " · ".join(dict.fromkeys(textes(c)))[:80]
                court = cls.rsplit(".", 1)[-1]
                role = "champ mot de passe" if el["mdp"] else ROLES.get(court) or (
                    "champ" if "Edit" in court else "case" if a.get("checkable") == "true" else "bouton")
                etats = ([("activé" if role == "interrupteur" else "coché") if a.get("checked") == "true" else
                          ("désactivé" if role == "interrupteur" else "")]
                         + ["sélectionné" if a.get("selected") == "true" else "", "focus" if a.get("focused") == "true"
                            else "", "grisé" if a.get("enabled") == "false" else ""])
                el.update(actif=True, role=role, modifiable=role.startswith("champ"), focus=a.get("focused") == "true",
                          etats=[e for e in etats if e])
                items.append(el)
                vus.add(el["libelle"])
                visiter(c, fusion)
            else:
                if lib and not absorbe and lib not in vus:
                    el.update(role="", modifiable=False, focus=False, etats=[])
                    items.append(el)
                    vus.add(lib)
                visiter(c, absorbe)

    visiter(racine, False)
    autres = {p: n for p, n in paquets.items() if p and p != "com.android.systemui"}
    paquet = max(autres, key=autres.get) if autres else next(iter(paquets), "")
    return paquet, items, (taille[0] or 1080, taille[1] or 2400), " ".join(dialogue)[:300]


class Session:
    """La session téléphone : ouverte quand l'utilisateur autorise un agent (carte « telephone »), pour cet agent dans ce
    fil. Fermée par Stop, par l'arrêt d'urgence, ou après SESSION_S secondes sans action. Gardée dans la base : le
    serveur et le terminal voient la même. Chaque changement part sur le flux en direct (« telephone_session » :
    debut, action, fin, arret, expiration)."""
    CLE = "telephone:session"

    def __init__(self, base=None, sur_changement=None):
        self.base = base
        self.horloge = time.time
        self._sur_changement = sur_changement

    def _notifier(self, active: bool, agent: str, objectif: str = "") -> None:
        if self._sur_changement is not None:
            try:
                self._sur_changement(active, agent, objectif)
            except Exception:          # noqa: BLE001 — ne bloque jamais l'ouverture ni l'arrêt
                pass

    def _signal(self, etat: str, s: dict, **plus) -> None:
        self.base.signaler("telephone_session", etat=etat, agent=s["agent"], fil=s["fil"], objectif=s.get("objectif", ""),
                           **plus)

    def ouvrir(self, agent: str, fil: str, objectif: str = "", origine: str = "demande") -> dict:
        self.fermer("fin")                                 # une seule session à la fois
        t = self.horloge()
        s = {"agent": agent, "fil": fil, "objectif": str(objectif)[:200], "origine": origine, "ouverte_le": t,
             "derniere_action": t}
        self.base.ecrire_etat(self.CLE, s)
        self._signal("debut", s, origine=origine)
        self._notifier(True, agent, s["objectif"])
        return s

    def active(self, agent: str | None = None, fil: str | None = None) -> dict | None:
        """La session ouverte (pour cet agent et ce fil, s'ils sont donnés), ou None. Ferme celle qui a expiré ou que
        l'arrêt d'urgence coupe."""
        s = self.base.lire_etat(self.CLE) if self.base is not None else None
        if not s:
            return None
        from .orchestrateur import arret_global
        if arret_global(self.base):
            self.fermer("arret", "arret_global")
            return None
        if self.horloge() - s["derniere_action"] > SESSION_S:
            self.fermer("expiration")
            return None
        if (agent and s["agent"] != agent) or (fil and s["fil"] != fil):
            return None
        return s

    def public(self) -> dict | None:
        """Ce que l'interface montre (bandeau Stop)."""
        s = self.active()
        return {k: s[k] for k in ("agent", "fil", "objectif", "origine")} if s else None

    def toucher(self, quoi: str = "") -> None:
        """Une action de l'agent : la session repart pour SESSION_S. quoi : ce qui a été fait (événement « action »)."""
        if (s := self.active()) is None:
            return
        s["derniere_action"] = self.horloge()
        self.base.ecrire_etat(self.CLE, s)
        if quoi:
            self._signal("action", s, quoi=quoi[:160])

    def fermer(self, etat: str = "fin", raison: str = "") -> bool:
        s = self.base.lire_etat(self.CLE) if self.base is not None else None
        if not s:
            return False
        self.base.ecrire_etat(self.CLE, None)
        self._signal(etat, s, **({"raison": raison} if raison else {}))
        self._notifier(False, s["agent"], "")
        return True


class Telephone:
    def __init__(self, donnees: Path, transport: TransportTelephone | None = None, base=None):
        self.fichier = Path(donnees) / "telephone.yaml"
        self._transport = transport
        self.session = Session(base, sur_changement=self._notifier_session)
        self.secret: str | None = None             # le mot de passe de la carte en cours de décision, puis oublié
        self.verrou = threading.Lock()
        self._paquet = None
        self._numeros: dict[tuple, int] = {}       # clé d'un élément → [n], tant que la même application est à l'écran
        self.elements: dict[int, dict] = {}        # [n] → élément de la dernière lecture
        self._lu: set[str] = set()                 # lignes montrées à la dernière lecture (sans leur numéro)
        self._taille = (1080, 2400)
        self._dialogue = ""
        self._vignette = None

    def config(self) -> dict:
        try:
            return (yaml.safe_load(self.fichier.read_text(encoding="utf-8")) or {}) if self.fichier.exists() else {}
        except (OSError, yaml.YAMLError):
            return {}

    def mode(self, agent: str) -> str:
        m = (self.config().get("agents") or {}).get(agent)
        if m in MODES:
            return m
        return "reel" if self.session.active(agent) else "simulation"     # l'utilisateur a autorisé la session

    def _config_appli(self) -> tuple[str, str, str] | None:
        cfg = self.config()
        appli = cfg.get("appli")
        if not isinstance(appli, dict):
            return None
        url = str(appli.get("url") or "").strip()
        if not url and appli.get("hote"):
            hote = str(appli["hote"]).strip()
            hote_u = f"[{hote}]" if ":" in hote and not hote.startswith("[") else hote
            url = f"http://{hote_u}:{int(appli.get('port') or 8765)}"
        jeton = str(appli.get("jeton") or "").strip()
        if not jeton and appli.get("jeton_env"):
            jeton = os.environ.get(str(appli["jeton_env"]), "").strip()
        reseau = str(appli.get("reseau") or cfg.get("reseau") or "wifi").strip().lower()
        if reseau not in RESEAUX_MODES:
            reseau = "wifi"
        return (url, jeton, reseau) if url and jeton else None

    def reseau_config(self) -> str:
        cfg = self.config()
        appli = cfg.get("appli") if isinstance(cfg.get("appli"), dict) else {}
        r = str(appli.get("reseau") or cfg.get("reseau") or "wifi").strip().lower()
        return r if r in RESEAUX_MODES else "wifi"

    def modele_config(self) -> str:
        appli = self.config().get("appli")
        return str(appli.get("modele") or "").strip() if isinstance(appli, dict) else ""

    def _ecrire_config(self, cfg: dict) -> None:
        self.fichier.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.fichier.with_suffix(".yaml.tmp")
        tmp.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        systeme.remplacer(tmp, self.fichier)     # Windows : réessaie si un antivirus tient le fichier
        try:
            os.chmod(self.fichier, 0o600)
        except OSError:
            pass

    def recharger_transport(self) -> None:
        ancien = self._transport
        self._transport = None
        if ancien is not None and hasattr(ancien, "fermer"):
            ancien.fermer()

    def enregistrer_appli(self, url: str, jeton: str, *, modele: str = "", reseau: str = "wifi") -> dict:
        mode = str(reseau or "wifi").strip().lower()
        url_propre = _verifier_url_appli(url, reseau=mode)
        j = str(jeton or "").strip()
        if not j:
            raise ValueError("jeton téléphone manquant")
        cfg = dict(self.config())
        entree: dict[str, object] = {"url": url_propre, "jeton": j, "reseau": mode}
        if modele and str(modele).strip():
            entree["modele"] = str(modele).strip()[:80]
        cfg["appli"] = entree
        cfg["reseau"] = mode
        self._ecrire_config(cfg)
        self.recharger_transport()
        return self.etat_public()

    def dissocier_appli(self) -> bool:
        self.session.fermer("arret", "dissocier")
        cfg = dict(self.config())
        present = "appli" in cfg
        if present:
            cfg.pop("appli", None)
            self._ecrire_config(cfg)
        self.recharger_transport()
        return present

    def regler_reseau(self, reseau: str) -> str:
        mode = str(reseau or "wifi").strip().lower()
        if mode not in RESEAUX_MODES:
            raise ValueError("mode réseau invalide : wifi ou tailscale")
        cfg = dict(self.config())
        cfg["reseau"] = mode
        if isinstance(cfg.get("appli"), dict):
            cfg["appli"] = {**cfg["appli"], "reseau": mode}
        self._ecrire_config(cfg)
        self.recharger_transport()
        return mode

    def etat_public(self, *, latence_ms: int | None = None, diagnostic: dict | None = None) -> dict:
        """État public pour l'interface (Réglages > Téléphone) : ne contient jamais le jeton."""
        appli = self._config_appli()
        out: dict[str, object] = {
            "connecte": appli is not None,
            "modele": self.modele_config() if appli is not None else "",
            "reseau": self.reseau_config(),
            "session_active": self.session.active() is not None,
        }
        if latence_ms is not None:
            out["latence_ms"] = int(latence_ms)
        if diagnostic is not None:
            out["diagnostic"] = diagnostic
        return out

    def signaler_etat(self, *, latence_ms: int | None = None, diagnostic: dict | None = None) -> dict:
        etat = self.etat_public(latence_ms=latence_ms, diagnostic=diagnostic)
        if self.session.base is not None:
            self.session.base.signaler("telephone.etat", **etat)
        return etat

    def _notifier_session(self, active: bool, agent: str, objectif: str) -> None:
        try:
            if self._transport is not None or self._config_appli() is not None:
                self.transport.session(active, agent, objectif)
        finally:
            self.signaler_etat()

    def _interrompu(self) -> str:
        self.session.fermer("arret", "utilisateur")
        return REPRISE_MAIN

    @property
    def transport(self) -> TransportTelephone:
        if self._transport is None:
            appli = self._config_appli()
            if appli:
                url, jeton, reseau = appli
                self._transport = TransportAppli(url, jeton, reseau=reseau)
            else:
                self._transport = TransportADB(self.config().get("appareil") or None)
        return self._transport

    # --- lire ---
    def lire(self, cherche: str = "", max_elements: int = MAX_ELEMENTS, max_car: int = MAX_CAR,
             tout: bool = False) -> dict:
        """L'écran en texte : une ligne par élément utile, numérotée [n]. Un élément garde son numéro tant que
        l'application reste à l'écran. Court par défaut : tous les éléments qui s'appuient ou se remplissent (jusqu'à
        max_elements), puis les textes tant que ça tient dans max_car caractères. cherche : seulement ce qui contient
        ce texte."""
        try:
            xml = self.transport.arbre()
        except TelephoneInterrompu:
            raise ValueError(self._interrompu()) from None
        paquet, items, self._taille, self._dialogue = analyser(xml)
        compte, cles = {}, []
        for el in items:
            base = (el["rid"], el["classe"], el["libelle"])
            compte[base] = compte.get(base, 0) + 1
            cles.append(base + (compte[base],))
        # Autre application, ou page sans rien de commun avec la précédente (barre d'état mise à part) : numéros neufs.
        if paquet != self._paquet or not any(c in self._numeros for c, el in zip(cles, items)
                                             if el["paquet"] != "com.android.systemui"):
            self._paquet, self._numeros = paquet, {}
        suivant = max(self._numeros.values(), default=0) + 1
        self.elements, lignes = {}, []
        for cle, el in zip(cles, items):
            if cle not in self._numeros:
                self._numeros[cle] = suivant
                suivant += 1
            n = self._numeros[cle]
            self.elements[n] = el
            corps = "champ mot de passe (l'utilisateur le tape)" if el["mdp"] else (
                f"{el['role']} «{el['libelle'][:60]}»".strip() + (f" ({', '.join(el['etats'])})" if el["etats"] else ""))
            lignes.append((n, corps, el))
        mots = [m for m in re.findall(r"\w+", _sans_accents(cherche.casefold())) if len(m) > 1]
        choisies = [l for l in lignes if not mots or any(
            m in _sans_accents(f"{l[2]['libelle']} {l[2]['role']}".casefold()) for m in mots)]
        out = {"application": paquet}
        if mots and not choisies:
            out["cherche"] = f"rien pour « {cherche} » : tout est listé"
            choisies = lignes
        if not tout:
            actifs = [l for l in choisies if l[2]["actif"]][:max_elements]
            place = max_car - sum(len(c) + len(str(n)) + 4 for n, c, _ in actifs)
            garder = set(id(l) for l in actifs)
            for l in choisies:
                if not l[2]["actif"] and (place := place - len(l[1]) - len(str(l[0])) - 4) >= 0:
                    garder.add(id(l))
            if len(garder) < len(choisies):
                out["tronque"] = f"{len(choisies) - len(garder)} éléments non listés : cherche=…, ou tout=true"
            choisies = [l for l in choisies if id(l) in garder]
        out["elements"] = "\n".join(f"[{n}] {c}" for n, c, _ in choisies) or "(rien de lisible : essaie telephone_voir)"
        self._lu = {c for _, c, _ in choisies}
        if paquet == "com.android.systemui" and "keyguard" in xml:
            out["verrouille"] = "écran verrouillé : reveiller, puis c'est l'utilisateur qui déverrouille"
        return out

    # --- voir ---
    def capturer(self) -> bytes:
        try:
            return self.transport.capture()
        except TelephoneInterrompu:
            raise ValueError(self._interrompu()) from None

    def image(self, png: bytes, toujours: bool = False) -> str | None:
        """La capture réduite à LARGEUR px de large (JPEG qualité 70) en data-URL, ou None si l'écran n'a pas bougé
        depuis la dernière fois (même seuil que bureau.py). Sans Pillow : la capture entière."""
        import base64
        import io
        try:
            from PIL import Image, ImageChops, ImageStat
        except ImportError:
            return "data:image/png;base64," + base64.b64encode(png).decode()
        img = Image.open(io.BytesIO(png))
        img.load()
        vignette = img.convert("L").resize((60, 96), Image.Resampling.BILINEAR)
        avant, self._vignette = self._vignette, vignette
        if avant is not None and not toujours and ImageStat.Stat(ImageChops.difference(avant, vignette)).mean[0] < 1.5:
            return None
        if img.width > LARGEUR:
            img = img.resize((LARGEUR, max(1, round(img.height * LARGEUR / img.width))), Image.Resampling.BILINEAR)
        out = io.BytesIO()
        img.convert("RGB").save(out, format="JPEG", quality=70)
        return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()

    # --- agir ---
    def _cible(self, e: dict) -> dict | None:
        if e.get("action") not in ("appuyer", "ecrire", "glisser"):
            return None
        if e.get("ref") is None:
            if e["action"] == "ecrire":
                el = next((v for v in self.elements.values() if v.get("modifiable") and v.get("focus")), None)
                if el is None:
                    raise ValueError("ecrire : donne le champ [n] (telephone_lire)")
                return el
            return None
        try:
            return self.elements[int(e["ref"])]
        except (KeyError, ValueError, TypeError):
            return None

    def _millieme(self, e: dict) -> tuple[int, int]:
        try:
            x, y = float(e["x"]), float(e["y"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("appuyer : ref [n] (telephone_lire), ou x et y en millièmes de l'écran (telephone_voir)") from None
        if not (0 <= x <= 1000 and 0 <= y <= 1000):
            raise ValueError("x et y : de 0 à 1000 (millièmes de l'écran)")
        return round(x * self._taille[0] / 1000), round(y * self._taille[1] / 1000)

    def decrire(self, e: dict, el: dict | None) -> str:
        a = e.get("action")
        cible = (f"{el['role'] or 'texte'} «{el['libelle'][:60]}»" if el else
                 f"({e.get('x')}, {e.get('y')}) ‰ de l'écran" + (f", « {str(e['cible'])[:60]} »" if e.get("cible") else ""))
        return {"appuyer": f"appuyer sur {cible}",
                "ecrire": f"écrire « {str(e.get('texte', ''))[:120]} » dans {cible}",
                "glisser": f"glisser vers le {e.get('direction') or 'haut'}",
                "ouvrir": f"ouvrir {e.get('application')}",
                "attendre": f"attendre {e.get('secondes') or 1} s"}.get(a, f"touche {a}")

    def avis(self, e: dict, el: dict | None) -> tuple[str, str]:
        role = ("password text" if el["mdp"] else "entry" if el.get("modifiable") else
                "push button" if el["actif"] else "label") if el else "push button"
        nom = el["libelle"] if el else str(e.get("cible") or "")
        paquet = str(e.get("application") or "") if e.get("action") == "ouvrir" else (el or {}).get("paquet") or self._paquet or ""
        return avis(e.get("action"), role, nom, texte=str(e.get("texte") or ""), paquet=paquet, contexte=self._dialogue)

    def _paquet_de(self, nom) -> str:
        n = str(nom or "").strip()
        if not n:
            raise ValueError("ouvrir : application (nom ou paquet com.…)")
        if re.fullmatch(r"[A-Za-z][\w]*(\.\w+)+", n):
            return n
        cle = _sans_accents(n.casefold())
        if cle in APPS:
            return APPS[cle]
        if isinstance(self.transport, TransportAppli):
            return n                             # l'appli Android résout aussi les noms d'applications
        mot = cle.replace(" ", "")
        trouves = [p for p in self.transport.paquets() if mot in p.casefold()]
        exacts = [p for p in trouves if p.casefold().rsplit(".", 1)[-1] == mot]
        if len(exacts) == 1 or len(trouves) == 1:
            return (exacts or trouves)[0]
        if trouves:
            raise ValueError(f"plusieurs applications pour « {n} » : {', '.join(trouves[:6])} ; donne le paquet")
        raise ValueError(f"application « {n} » introuvable sur le téléphone : donne son paquet (com.…)")

    def _faire(self, e: dict, el: dict | None) -> None:
        a, t = e["action"], self.transport
        if a == "appuyer":
            t.toucher(*((el["x"], el["y"]) if el else self._millieme(e)))
        elif a == "ecrire":
            texte = str(e.get("texte") or "")
            if isinstance(t, TransportADB):
                _texte_adb(texte)                # refusé avant de toucher quoi que ce soit
            t.toucher(el["x"], el["y"])
            time.sleep(0.3)
            t.tout_selectionner()
            t.taper(texte)
        elif a == "glisser":
            w, h = self._taille
            x, y = (el["x"], el["y"]) if el else (w // 2, h // 2)
            dx, dy = {"haut": (0, -h // 4), "bas": (0, h // 4), "gauche": (-w // 3, 0), "droite": (w // 3, 0)}.get(
                e.get("direction") or "haut", (0, -h // 4))
            t.glisser(x - dx // 2, y - dy // 2, x + dx // 2, y + dy // 2)
        elif a == "ouvrir":
            t.ouvrir(self._paquet_de(e.get("application")))
        elif a == "attendre":
            time.sleep(min(max(float(e.get("secondes") or 1), 0), 5))
        else:
            t.touche(TOUCHES[a])

    def _fin(self, faits: list[str], avant: set[str], arrete: str = "") -> dict:
        time.sleep(PAUSE)
        r = self.lire()
        nouveaux = [l for l in r["elements"].split("\n") if l.split("] ", 1)[-1] not in avant]
        out = {"ok": True, "faits": faits, "application": r["application"],
               "nouveaux_elements": "\n".join(nouveaux) or "(rien de neuf)"}
        for k in ("tronque", "verrouille"):
            if k in r:
                out[k] = r[k]
        if arrete:
            out["arrete"] = arrete
        return out

    def agir(self, args: dict, mode: str, accorde: bool = False) -> dict:
        """Une action, ou une liste de 1 à 4 faites à la suite (« actions »). S'arrête net avant une action à
        confirmer (renvoie « a_confirmer » : la carte est posée par outils.py), ou si l'élément visé a changé depuis
        la lecture. accorde : l'utilisateur a accepté la carte de cette action (l'écran doit être resté le même)."""
        etapes = args.get("actions") if args.get("actions") is not None else [
            {k: v for k, v in args.items() if k != "actions"}]
        if not isinstance(etapes, list) or not 1 <= len(etapes) <= MAX_ACTIONS or not all(isinstance(e, dict) for e in etapes):
            raise ValueError("actions : une liste de 1 à 4 actions {action, ref, …}")
        for e in etapes:
            if e.get("action") not in ACTIONS:
                raise ValueError(f"action : {', '.join(ACTIONS)}")
        if accorde and any("_attendu" in e for e in etapes):
            self.lire()                          # carte acceptée plus tard : relire, l'écran a pu changer depuis
        prevu = {n: el["libelle"] for n, el in self.elements.items()}
        avant, faits, plan = set(self._lu), [], []
        for i, e in enumerate(etapes):
            el = self._cible(e)
            if e.get("ref") is not None and (el is None or prevu.get(int(e["ref"])) != el["libelle"]
                                             or e.get("_attendu", el["libelle"]) != el["libelle"]):
                if not faits and el is None and "_attendu" not in e:
                    raise ValueError(f"élément [{e.get('ref')}] inconnu : relis l'écran avec telephone_lire")
                arret = f"l'écran a changé avant « {e.get('action')} [{e.get('ref')}] » : rien de plus n'est fait, relis"
                if not faits:
                    raise ValueError(arret)
                return self._fin(faits, avant, arret)
            if e.get("action") == "ecrire" and el is not None and el["mdp"] and mode == "reel":
                if not (accorde and e.get("_secret")):
                    # Un mot de passe : l'utilisateur le donne (fenêtre masquée) ou le tape lui-même ; carte à part.
                    r = self._fin(faits, avant) if faits else {}
                    ref = next(n for n, v in self.elements.items() if v is el)
                    return {**r, "a_saisir_secret": {"action": "ecrire", "ref": ref, "_secret": True,
                                                     "_attendu": el["libelle"]}}
                secret, self.secret = self.secret, None
                if secret:
                    try:
                        self.transport.toucher(el["x"], el["y"])
                        time.sleep(0.3)
                        self.transport.injecter_secret(secret)
                    except TelephoneInterrompu:
                        msg = self._interrompu()
                        del secret
                        if faits:
                            return {"ok": False, "faits": faits, "arrete": msg}
                        raise ValueError(msg) from None
                    faits.append("mot de passe tapé (donné par l'utilisateur, masqué)")
                else:
                    faits.append("l'utilisateur a fait la saisie lui-même sur le téléphone")
                del secret
                continue
            quoi = self.decrire(e, el)
            verdict, pourquoi = self.avis(e, el)
            if verdict == BLOQUER:
                if faits:
                    return self._fin(faits, avant, f"refusé : {pourquoi}")
                raise ValueError(f"refusé : {pourquoi}")
            if mode == "simulation":
                plan.append(quoi + (f" — {verdict} ({pourquoi})" if pourquoi else ""))
                continue
            if mode == "guide":
                x, y = (el["x"], el["y"]) if el else (self._millieme(e) if e.get("action") == "appuyer" else (None, None))
                plan.append({"a_faire": quoi, "ou": None if x is None else
                             [round(x * 1000 / self._taille[0]), round(y * 1000 / self._taille[1])]})
                continue
            if verdict == CONFIRMER and not accorde:
                r = self._fin(faits, avant) if faits else {}
                return {**r, "a_confirmer": {**e, **({"_attendu": el["libelle"]} if el else {})}, "quoi": quoi,
                        "pourquoi": pourquoi}
            try:
                self._faire(e, el)
            except TelephoneInterrompu:
                msg = self._interrompu()
                if faits:
                    return {"ok": False, "faits": faits, "arrete": msg}
                raise ValueError(msg) from None
            faits.append(quoi)
            nxt = etapes[i + 1] if i + 1 < len(etapes) else None
            if nxt is not None and nxt.get("ref") is not None:
                time.sleep(PAUSE)
                self.lire()                       # les numéros de l'action suivante : sur l'écran d'après
        if mode == "simulation":
            return {"simulation": True, "ferait": plan,
                    "info": "mode simulation : rien n'a été touché (l'utilisateur peut passer cet agent en réel)"}
        if mode == "guide":
            return {"guide": True, "etapes": plan, "info": "mode guide : c'est l'utilisateur qui fait ces gestes"}
        return self._fin(faits, avant)
