"""Appairage simple, détection réseau (Wi-Fi local / Tailscale) et diagnostic du téléphone Android.

Compatible Linux et Windows, sans nouvelle dépendance : utilise segno (déjà installé) pour les QR codes SVG
et systeme.courir pour interroger Tailscale si présent.
"""
from __future__ import annotations

import errno
import ipaddress
import json
import os
import secrets
import socket
import threading
import time
import urllib.parse
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import segno

from . import systeme
from .fichiers import FUSEAU
from .produit import CODE_SOURCE
from .telephone import (
    RESEAUX_LOCAUX,
    RESEAUX_MODES,
    RESEAUX_TAILSCALE,
    Telephone,
    _verifier_url_appli,
)

DUREE_APPAIRAGE_S = 5 * 60
ALPHABET_CODE = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"       # 32 caractères sans ambiguïté (ni 0/O ni 1/I)
LONGUEUR_CODE = 6
MAX_ESSAIS = 5
URL_APK_RELEASE = f"{CODE_SOURCE}/releases/latest/download/flamou-telephone.apk"
REGLE_ACL_CONSEILLEE = '{"action": "accept", "src": ["<ip-pc-tailscale>"], "dst": ["<ip-telephone-tailscale>:8765"]}'


def est_ip_locale(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str.split("%")[0])
    except ValueError:
        return False
    return any(ip in r for r in RESEAUX_LOCAUX)


def est_ip_tailscale(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str.split("%")[0])
    except ValueError:
        return False
    return any(ip in r for r in RESEAUX_TAILSCALE)


def ip_locale_pc() -> str | None:
    """Adresse IPv4 privée (RFC 1918) du PC sur le Wi-Fi / réseau local. Compatible Linux et Windows."""
    for cible in (("192.0.2.1", 80), ("198.51.100.1", 1)):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(cible)
            ip = s.getsockname()[0]
            if est_ip_locale(ip):
                return ip
        except OSError:
            pass
        finally:
            s.close()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if est_ip_locale(ip):
                return ip
    except OSError:
        pass
    return None


def programme_tailscale() -> str | None:
    """La commande Tailscale du PC. Windows : l'installeur la range dans Program Files sans toujours l'ajouter au PATH."""
    if trouve := systeme.programme("tailscale"):
        return trouve
    if systeme.WINDOWS:
        for variable in ("ProgramFiles", "ProgramW6432"):
            if base := os.environ.get(variable):
                exe = Path(base) / "Tailscale" / "tailscale.exe"
                if exe.is_file():
                    return str(exe)
    return None


def ip_tailscale_pc() -> str | None:
    """Adresse IPv4 Tailscale du PC (100.64.0.0/10) si disponible, sinon None."""
    env_ip = os.environ.get("GUILDE_TAILSCALE", "").strip()
    if env_ip and est_ip_tailscale(env_ip):
        return env_ip
    programme = programme_tailscale()
    if programme is None:
        return None
    try:
        r = systeme.courir([programme, "ip", "-4"], capture_output=True, text=True, timeout=2)
    except OSError:
        return None
    if r.returncode != 0:
        return None
    for ligne in (r.stdout or "").splitlines():
        cand = ligne.strip()
        if est_ip_tailscale(cand):
            return cand
    return None


def url_pc_pour_telephone(port: int, reseau: str = "wifi", url_publique: str = "") -> str:
    """URL HTTP(S) joignable depuis le téléphone selon le mode réseau choisi."""
    mode = reseau if reseau in RESEAUX_MODES else "wifi"
    if mode == "tailscale":
        ts = ip_tailscale_pc()
        if url_publique:
            h = urllib.parse.urlparse(url_publique).hostname or ""
            if h not in ("127.0.0.1", "localhost", "::1"):
                return url_publique.rstrip("/")
        if ts:
            return f"http://{ts}:{port}"
    lan = ip_locale_pc()
    if lan:
        return f"http://{lan}:{port}"
    if url_publique:
        return url_publique.rstrip("/")
    return f"http://127.0.0.1:{port}"


def trouver_apk(donnees: Path | None = None) -> Path | None:
    """Cherche un APK pré-compilé de Flamou Téléphone sur le disque."""
    racine = Path(__file__).resolve().parent.parent
    candidats: list[Path] = []
    if env := os.environ.get("GUILDE_TELEPHONE_APK", "").strip():
        candidats.append(Path(env))
    if donnees is not None:
        candidats.append(Path(donnees) / "flamou-telephone.apk")
    candidats.extend([
        racine / "telephone_appli" / "flamou-telephone.apk",
        racine / "telephone_appli" / "app" / "build" / "outputs" / "apk" / "release" / "app-release.apk",
        racine / "telephone_appli" / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk",
    ])
    for p in candidats:
        try:
            if p.is_file():
                return p
        except OSError:
            continue
    return None


def qr_svg(contenu: str) -> str:
    """QR code SVG inline généré côté Python (zéro dépendance JS)."""
    return segno.make(contenu, error="m").svg_inline(scale=5, dark="#111", light="#fff")


class AppairageTelephone:
    """Gère une session d'appairage temporaire (5 min, usage unique, anti-bruteforce)."""

    def __init__(self, horloge=time.time):
        self.horloge = horloge
        self._verrou = threading.Lock()
        self._session: dict | None = None

    def demarrer(self, url_pc: str, url_apk: str, reseau: str = "wifi") -> dict:
        mode = reseau if reseau in RESEAUX_MODES else "wifi"
        code = "".join(secrets.choice(ALPHABET_CODE) for _ in range(LONGUEUR_CODE))
        jeton = secrets.token_urlsafe(24)
        debut = self.horloge()
        expire_ts = debut + DUREE_APPAIRAGE_S
        expire_dt = datetime.now(FUSEAU) + timedelta(seconds=DUREE_APPAIRAGE_S)
        expire_a = expire_dt.isoformat(timespec="seconds")
        with self._verrou:
            self._session = {
                "code": code,
                "jeton": jeton,
                "reseau": mode,
                "expire_ts": expire_ts,
                "expire_a": expire_a,
                "essais": 0,
                "utilise": False,
            }
        charge = json.dumps(
            {"url_pc": url_pc.rstrip("/"), "code": code, "jeton_appairage": jeton, "reseau": mode},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return {
            "url_apk": url_apk,
            "qr_install_svg": qr_svg(url_apk),
            "qr_appairage_svg": qr_svg(charge),
            "code_manuel": code,
            "expire_a": expire_a,
        }

    def verifier(self, *, code: str = "", jeton_appairage: str = "") -> dict:
        """Vérifie le code ou le jeton d'appairage sans encore le consommer ; applique TTL et anti-bruteforce."""
        with self._verrou:
            s = self._session
            if s is None or s["utilise"]:
                raise ValueError("aucun appairage en cours : lance « Connecter un téléphone » sur le PC")
            if self.horloge() > s["expire_ts"]:
                self._session = None
                raise ValueError("code d'appairage expiré : génère un nouveau code sur le PC")
            if s["essais"] >= MAX_ESSAIS:
                self._session = None
                raise ValueError("trop d'essais : génère un nouveau code sur le PC")
            code_norm = str(code or "").strip().upper().replace(" ", "").replace("-", "")
            jeton_norm = str(jeton_appairage or "").strip()
            ok = (bool(jeton_norm) and secrets.compare_digest(jeton_norm, s["jeton"])) or (
                bool(code_norm) and secrets.compare_digest(code_norm, s["code"])
            )
            if not ok:
                s["essais"] += 1
                if s["essais"] >= MAX_ESSAIS:
                    self._session = None
                    raise ValueError("trop d'essais : génère un nouveau code sur le PC")
                raise ValueError("code d'appairage invalide")
            return {"reseau": s["reseau"], "code": s["code"]}

    def consommer(self) -> None:
        with self._verrou:
            if self._session is not None:
                self._session["utilise"] = True
                self._session = None


def _meme_sous_reseau_24(ip1: str, ip2: str) -> bool:
    try:
        a = ipaddress.ip_address(ip1)
        b = ipaddress.ip_address(ip2)
    except ValueError:
        return True
    if not (isinstance(a, ipaddress.IPv4Address) and isinstance(b, ipaddress.IPv4Address)):
        return True
    return ipaddress.ip_network(f"{a}/24", strict=False) == ipaddress.ip_network(f"{b}/24", strict=False)


def _errno_cause(exc: BaseException) -> int | None:
    cur: BaseException | None = exc
    vus = set()
    while cur is not None and id(cur) not in vus:
        vus.add(id(cur))
        if isinstance(cur, OSError) and cur.errno is not None:
            return cur.errno
        cur = cur.__cause__ or cur.__context__
    return None


def verifier_telephone_http(url: str, jeton: str, *, reseau: str = "wifi", delai: float = 4.0) -> tuple[bool, int | None, dict]:
    """Appelle GET /etat sur l'appli téléphone et renvoie (ok, latence_ms, donnees_ou_diagnostic)."""
    url_propre = _verifier_url_appli(url, reseau=reseau)
    j = str(jeton or "").strip()
    if not j:
        return False, None, {
            "erreur_code": "hors_ligne",
            "message_fr": "Jeton d'appairage manquant.",
            "conseil_fr": "Dissocie puis réassocie le téléphone avec un nouveau code.",
        }
    t0 = time.monotonic()
    try:
        with httpx.Client(base_url=url_propre, headers={"Authorization": f"Bearer {j}"}, timeout=delai) as cli:
            r = cli.get("/etat")
        latence_ms = max(0, int(round((time.monotonic() - t0) * 1000)))
    except httpx.TimeoutException:
        conseil = (
            "Vérifie que Tailscale est actif sur le téléphone et que ta règle d'accès Tailscale autorise le port TCP 8765."
            if reseau == "tailscale"
            else "Vérifie que le pare-feu du PC (Linux ou Windows) et le Wi-Fi local ne bloquent pas le port 8765, et que l'appli est active."
        )
        return False, None, {
            "erreur_code": "pare_feu",
            "message_fr": "Le téléphone ne répond pas sur le port 8765 (délai dépassé).",
            "conseil_fr": conseil,
        }
    except httpx.HTTPError as e:
        code_err = _errno_cause(e)
        hote = urllib.parse.urlparse(url_propre).hostname or ""
        lan_pc = ip_locale_pc() if reseau == "wifi" else None
        inatteignable = code_err in (errno.EHOSTUNREACH, errno.ENETUNREACH, errno.ENETDOWN)
        autre_wifi = bool(
            reseau == "wifi"
            and lan_pc
            and est_ip_locale(hote)
            and not _meme_sous_reseau_24(lan_pc, hote)
        )
        if inatteignable or autre_wifi:
            return False, None, {
                "erreur_code": "wifi_different",
                "message_fr": "Le téléphone semble sur un autre réseau Wi-Fi.",
                "conseil_fr": "Connecte ton téléphone sur le même Wi-Fi que ce PC, ou active l'option Distance (Tailscale).",
            }
        return False, None, {
            "erreur_code": "hors_ligne",
            "message_fr": "L'appli Flamou Téléphone ne répond pas (serveur arrêté).",
            "conseil_fr": "Ouvre Flamou Téléphone sur ton téléphone et vérifie que le service d'accessibilité est actif.",
        }

    if r.status_code == 401:
        return False, latence_ms, {
            "erreur_code": "hors_ligne",
            "message_fr": "Jeton d'appairage refusé par le téléphone.",
            "conseil_fr": "Dissocie puis réassocie le téléphone avec un nouveau code.",
        }
    if r.status_code == 503:
        return False, latence_ms, {
            "erreur_code": "accessibilite_off",
            "message_fr": "Le service d'accessibilité est désactivé sur le téléphone.",
            "conseil_fr": "Ouvre Flamou Téléphone sur ton téléphone et active l'accessibilité dans les réglages Android.",
        }
    if r.status_code >= 400:
        return False, latence_ms, {
            "erreur_code": "hors_ligne",
            "message_fr": f"Réponse inattendue du téléphone (HTTP {r.status_code}).",
            "conseil_fr": "Vérifie que l'appli Flamou Téléphone est à jour et active.",
        }
    try:
        d = r.json()
    except ValueError:
        return False, latence_ms, {
            "erreur_code": "hors_ligne",
            "message_fr": "Réponse illisible du téléphone.",
            "conseil_fr": "Vérifie l'adresse du téléphone et relance l'appli.",
        }
    if isinstance(d, dict) and d.get("accessibilite_active") is False:
        return False, latence_ms, {
            "erreur_code": "accessibilite_off",
            "message_fr": "Le service d'accessibilité est désactivé sur le téléphone.",
            "conseil_fr": "Ouvre Flamou Téléphone sur ton téléphone et active l'accessibilité dans les réglages Android.",
        }
    return True, latence_ms, d if isinstance(d, dict) else {}


def tester_telephone(tel: Telephone, delai: float = 4.0) -> dict:
    """Teste la connexion vers le téléphone associé et retourne le diagnostic structuré en français."""
    appli = tel._config_appli()
    if appli is None:
        return {
            "ok": False,
            "erreur_code": "hors_ligne",
            "message_fr": "Aucun téléphone associé.",
            "conseil_fr": "Clique sur « Connecter un téléphone » pour associer ton appareil.",
        }
    url, jeton, reseau = appli
    try:
        ok, latence_ms, infos = verifier_telephone_http(url, jeton, reseau=reseau, delai=delai)
    except ValueError:
        return {
            "ok": False,
            "erreur_code": "wifi_different" if reseau == "tailscale" else "hors_ligne",
            "message_fr": "L'adresse enregistrée ne correspond pas au mode réseau choisi.",
            "conseil_fr": "Réassocie ton téléphone sur le réseau actif ou repasse en Wi-Fi local.",
        }
    if ok:
        modele = str(infos.get("modele") or "").strip()
        if modele and modele != tel.modele_config():
            tel.enregistrer_appli(url, jeton, modele=modele, reseau=reseau)
        return {"ok": True, "latence_ms": latence_ms}
    rep = {"ok": False, **infos}
    if latence_ms is not None:
        rep["latence_ms"] = latence_ms
    return rep


def etat_tailscale(tel: Telephone, actif: bool | None = None) -> dict:
    """Lit ou bascule le mode distance (Tailscale) et renvoie l'état détecté sur le PC."""
    if actif is not None:
        tel.regler_reseau("tailscale" if actif else "wifi")
    reseau = tel.reseau_config()
    ts_ip = ip_tailscale_pc()
    return {
        "actif": reseau == "tailscale",
        "reseau": reseau,
        "tailscale_detecte": bool(ts_ip),
        "ip_tailscale": ts_ip,
        "regle_acl_conseillee": REGLE_ACL_CONSEILLEE,
    }
