"""Par où un téléphone entre : le Wi-Fi de la maison, ou Tailscale quand on est dehors.

Le serveur écoute toujours sur 127.0.0.1. Les appareils du Wi-Fi ou de Tailscale ne sont acceptés qu'une fois ce chemin
ouvert par l'utilisateur (il affiche le QR code correspondant, ou GUILDE_TAILSCALE est réglé), et chaque appareil
doit en plus être appairé. Les adresses du PC changent (Wi-Fi coupé, ouverture avant le réseau) : elles sont relues.
"""

import asyncio
import contextlib
import ipaddress
import os
import socket
import threading
import time

import uvicorn

from .. import telephone_appairage as ta
from ..telephone import RESEAUX_LOCAUX

MODES = ("wifi", "tailscale")
CLE = "acces_telephone"
RELECTURE_S = 10
PRET_WIFI_S = ta.DUREE_APPAIRAGE_S + 60
DNS_TAILSCALE = ".".join(["100"] * 4)              # le même chez tout le monde : sert à trouver l'adresse Tailscale de ce PC


def _source_vers(cible: str) -> str:
    """L'adresse de ce PC vers « cible ». Rien n'est envoyé : un connect UDP ne fait que choisir la route."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect((cible, 53))
            return s.getsockname()[0]
        except OSError:
            return ""


class Reseau:
    def __init__(self, reglages, port: int, ts_ip: str = "", url_fixe: str = "", sans_lan: bool = False):
        self.reglages, self.port, self.ts_ip, self.sans_lan = reglages, port, ts_ip, sans_lan
        self.url_fixe = "" if "127.0.0.1" in url_fixe else url_fixe
        self.ecoutees: set[str] = set()
        self.reveiller = lambda: None
        self._wifi_jusqu_a = 0.0                  # Wi-Fi écouté le temps d'associer l'appli Android
        self._ts_connue = ""
        self._lues: tuple[float, dict] = (0.0, {})
        self._verrou = threading.Lock()

    # --- ce que l'utilisateur a ouvert ------------------------------------------------------

    def ouverts(self) -> set[str]:
        v = self.reglages.lire().get(CLE)
        m = {x for x in v if x in MODES} if isinstance(v, list) else set()
        return m | ({"tailscale"} if self.url_fixe else set())

    def ouvrir(self, mode: str, oui: bool = True) -> None:
        if mode not in MODES:
            raise ValueError("réseau : wifi ou tailscale")
        d = self.reglages.lire()
        v = d.get(CLE)
        avant = {x for x in v if x in MODES} if isinstance(v, list) else set()
        apres = avant | {mode} if oui else avant - {mode}
        if apres != avant:
            self.reglages.ecrire({**d, CLE: sorted(apres)})
        self.reveiller()

    def preter_wifi(self) -> None:
        """Écoute le Wi-Fi le temps d'installer et d'associer l'appli Android ; la garde n'y laisse passer que ces deux routes."""
        self._wifi_jusqu_a = time.monotonic() + PRET_WIFI_S
        self.reveiller()

    def a_ecouter(self) -> set[str]:
        """Rien d'autre que ce que l'utilisateur demande : sous Windows, écouter le réseau fait apparaître l'invite du pare-feu."""
        return self.ouverts() | ({"wifi"} if time.monotonic() < self._wifi_jusqu_a else set())

    # --- les adresses de ce PC --------------------------------------------------------------

    def _tailscale(self) -> str:
        if self.ts_ip:
            return self.ts_ip
        ip = _source_vers(DNS_TAILSCALE)
        if not ta.est_ip_tailscale(ip):
            return ""
        if ip != self._ts_connue:                 # un fournisseur d'accès peut donner une adresse 100.64.x : Tailscale doit confirmer
            self._ts_connue = ip if ta.ip_tailscale_pc() == ip else ""
        return self._ts_connue

    def adresses(self, relire: bool = False) -> dict[str, str]:
        with self._verrou:
            if relire or time.monotonic() - self._lues[0] > 5:
                lan = "" if self.sans_lan else (ta.ip_locale_pc() or "")
                self._lues = (time.monotonic(), {"wifi": lan, "tailscale": self._tailscale()})
            return dict(self._lues[1])

    def url(self, mode: str) -> str:
        if mode == "tailscale" and self.url_fixe:
            return self.url_fixe
        ip = self.adresses().get(mode)
        return f"http://{ip}:{self.port}" if ip else ""

    # --- la garde ---------------------------------------------------------------------------

    def pair_permis(self, ip) -> bool:
        return any(ip in r for r in RESEAUX_LOCAUX) and "wifi" in self.ouverts()

    def hote_permis(self, hote: str) -> bool:
        """Seulement une adresse de ce PC, jamais un nom : une page d'ailleurs ne peut pas se faire passer pour Flamou."""
        try:
            ipaddress.ip_address(hote)
        except ValueError:
            return False
        a, o = self.adresses(), self.ouverts()
        return any(m in o and a.get(m) == hote for m in MODES)

    def attendre(self, mode: str, delai: float = 4.0) -> bool:
        """Vrai quand le serveur écoute vraiment à l'adresse montrée."""
        fin = time.monotonic() + delai
        while True:
            if self.adresses().get(mode) in self.ecoutees:
                return True
            if time.monotonic() > fin:
                return False
            self.reveiller()
            time.sleep(0.1)

    def etat(self) -> dict:
        a, o = self.adresses(), self.ouverts()
        return {m: {"disponible": bool(a[m] or m == "tailscale" and self.url_fixe), "ouvert": m in o,
                    "fixe": m == "tailscale" and bool(self.url_fixe)} for m in MODES}

    def voulues(self) -> dict[str, str]:
        """Où écouter : {mode: adresse}."""
        demandes, a = self.a_ecouter(), self.adresses(relire=True)
        a = {m: ip if m in demandes else "" for m, ip in a.items()}
        if a["wifi"] in ("127.0.0.1", a["tailscale"]):
            a["wifi"] = ""
        return {m: ip for m, ip in a.items() if ip}


class _Serveur(uvicorn.Server):
    """Serveur en plus de celui de 127.0.0.1, qui seul reçoit l'ordre d'arrêt du système."""

    @contextlib.contextmanager
    def capture_signals(self):
        yield


def _prise(ip: str, port: int) -> socket.socket | None:
    s = socket.socket(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "posix":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((ip, port))
        s.setblocking(False)
        return s
    except OSError:                               # adresse pas encore là, ou port pris : nouvel essai au prochain tour
        s.close()
        return None


async def ecouter(app, reseau: Reseau, principal: uvicorn.Server, tls: dict) -> None:
    """Suit les adresses du PC tant que le serveur principal tourne."""
    boucle, reveil = asyncio.get_running_loop(), asyncio.Event()
    reseau.reveiller = lambda: boucle.call_soon_threadsafe(reveil.set)
    actifs: dict[str, tuple[str, uvicorn.Server, asyncio.Task]] = {}
    try:
        while not principal.should_exit:
            reveil.clear()
            voulues = await asyncio.to_thread(reseau.voulues) if principal.started else {}
            demandes = await asyncio.to_thread(reseau.a_ecouter)
            for mode, (ip, s, tache) in list(actifs.items()):
                if tache.done() or mode not in demandes or voulues.get(mode, ip) != ip:
                    s.should_exit = True
                    reseau.ecoutees.discard(ip)
                    del actifs[mode]
            for mode, ip in voulues.items():
                if mode in actifs or (prise := _prise(ip, reseau.port)) is None:
                    continue
                s = _Serveur(uvicorn.Config(app, log_level="warning", lifespan="off", timeout_graceful_shutdown=3,
                                            **(tls if mode == "tailscale" else {})))
                actifs[mode] = (ip, s, asyncio.create_task(s.serve(sockets=[prise])))
                while not s.started and not actifs[mode][2].done():
                    await asyncio.sleep(0.02)
                if s.started:
                    reseau.ecoutees.add(ip)
            for _ in range(RELECTURE_S * 5 if principal.started else 1):       # l'arrêt n'attend pas la relecture
                if principal.should_exit or reveil.is_set():
                    break
                await asyncio.sleep(0.2)
    finally:
        reseau.reveiller = lambda: None
        for _, s, _ in actifs.values():
            s.should_exit = True
        await asyncio.gather(*(t for _, _, t in actifs.values()), return_exceptions=True)
