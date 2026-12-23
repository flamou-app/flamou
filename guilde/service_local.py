"""Un petit serveur local (un programme à part, sur 127.0.0.1) lancé à la première demande et arrêté après un moment
sans demande : la mémoire (vive ou vidéo) qu'il occupait est rendue. Sert à la voix, et à d'autres modèles annexes.

Un service qui annonce sa mémoire (memoire=…) partage celle du PC avec les autres : avant de le lancer, ceux qui ne font
rien sont arrêtés, du plus ancien au plus récent, jusqu'à ce qu'il y ait la place. S'il n'y en a pas, il ne démarre pas et le dit :
le modèle principal n'est jamais poussé dehors par un petit."""

import contextlib
import socket
import threading
import time
from pathlib import Path
from typing import Callable

import httpx

from . import machine, systeme


def port_libre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


MARGE_MEMOIRE = 1 << 30            # mémoire vive laissée libre après le lancement d'un petit modèle


class Partage:
    """Les petits modèles lancés par Guilde qui annoncent leur mémoire."""

    def __init__(self, libre: Callable[[], int] | None = None):
        self._libre = libre or (lambda: machine.memoire()[1])
        self._services: list["ServiceLocal"] = []
        self._verrou = threading.RLock()

    def inscrire(self, service: "ServiceLocal") -> None:
        self._services.append(service)

    def reserver(self, service: "ServiceLocal") -> None:
        """Fait la place pour ce service. ValueError s'il n'y en a pas, même en arrêtant ceux qui ne font rien."""
        with self._verrou:
            voulu = service.memoire() + MARGE_MEMOIRE
            for s in sorted((s for s in self._services if s is not service), key=lambda s: s._dernier):
                if self._libre() >= voulu:
                    return
                s.ceder()
            if (libre := self._libre()) < voulu:
                raise ValueError(f"pas assez de mémoire libre pour {service.nom} : il en faut {machine.go(voulu)}, il en reste {machine.go(libre)}")


PARTAGE = Partage()


class ServiceLocal:
    def __init__(self, nom: str, commande: Callable[[int], list[str]], dossier: Callable[[], Path], journal: Callable[[], Path],
                 inactivite_s: Callable[[], float], sante: str = "/health", demarrage_s: float = 120.0,
                 demarrer=systeme.demarrer_service, arreter=systeme.arreter,
                 memoire: Callable[[], int] | None = None, partage: Partage = PARTAGE):
        """memoire : octets de mémoire vive qu'il occupera (poids et contexte). Sans elle, il démarre sans rien vérifier."""
        self.nom, self._commande, self._dossier, self._journal = nom, commande, dossier, journal
        self._inactivite, self._sante, self._demarrage = inactivite_s, sante, demarrage_s
        self._demarrer, self._arreter = demarrer, arreter
        self._verrou = threading.RLock()
        self._processus = None
        self.port = 0
        self._dernier = time.monotonic()
        self._en_cours = 0
        self._fin = threading.Event()
        self.memoire, self._partage = memoire, partage
        if memoire is not None:
            partage.inscrire(self)

    # --- état ---------------------------------------------------------------------------------

    def en_marche(self) -> bool:
        return self._processus is not None and self._processus.poll() is None

    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def _repond(self) -> bool:
        try:
            return httpx.get(self.url() + self._sante, timeout=httpx.Timeout(2.0, connect=0.5)).status_code == 200
        except httpx.HTTPError:
            return False

    # --- vie du programme ---------------------------------------------------------------------

    def assurer(self) -> str:
        """L'adresse du serveur, démarré s'il dormait."""
        with self._verrou:
            if self.en_marche() and self._repond():
                self._dernier = time.monotonic()
                return self.url()
            self.arreter()
            if self.memoire is not None:
                self._partage.reserver(self)
            self.port = port_libre()
            dossier, journal = self._dossier(), self._journal()
            journal.parent.mkdir(parents=True, exist_ok=True)
            self._processus = p = self._demarrer(self._commande(self.port), dossier, journal)
            fin = time.monotonic() + self._demarrage
            while time.monotonic() < fin:
                if (code := p.poll()) is not None:
                    detail = self._fin_du_journal(journal)
                    if systeme.WINDOWS and not detail and code in (-1073741515, 0xC0000135):
                        detail = " : DLL système manquante (runtime Visual C++)"
                    raise ValueError(f"{self.nom} s'est arrêté au démarrage" + detail)
                if self._repond():
                    break
                time.sleep(0.2)
            else:
                self.arreter()
                raise ValueError(f"{self.nom} n'a pas démarré à temps" + self._fin_du_journal(journal))
            self._dernier = time.monotonic()
            self._fin = threading.Event()
            threading.Thread(target=self._veiller, args=(self._fin,), name=f"service-{self.nom}", daemon=True).start()
            return self.url()

    @staticmethod
    def _fin_du_journal(journal: Path) -> str:
        try:
            lignes = [x for x in journal.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
        except OSError:
            return ""
        return " : " + " / ".join(lignes[-2:])[-300:] if lignes else ""

    @contextlib.contextmanager
    def utiliser(self):
        """Le temps d'une demande : le serveur ne sera pas arrêté pour inactivité."""
        with self._verrou:
            url = self.assurer()
            self._en_cours += 1
        try:
            yield url
        finally:
            with self._verrou:
                self._en_cours -= 1
                self._dernier = time.monotonic()

    def ceder(self) -> bool:
        """Rend sa mémoire à un autre, s'il ne fait rien en ce moment (sans attendre : il est peut-être en train de démarrer)."""
        if not self._verrou.acquire(blocking=False):
            return False
        try:
            if self._en_cours or not self.en_marche():
                return False
            self.arreter()
            return True
        finally:
            self._verrou.release()

    def _veiller(self, fin: threading.Event) -> None:
        while not fin.wait(0.5):
            with self._verrou:
                if fin.is_set() or not self.en_marche():
                    return
                if self._en_cours == 0 and time.monotonic() - self._dernier >= self._inactivite():
                    self.arreter()
                    return

    def arreter(self) -> None:
        with self._verrou:
            self._fin.set()
            p, self._processus = self._processus, None
            if p is not None and p.poll() is None:
                self._arreter(p)
                with contextlib.suppress(Exception):
                    p.wait(10)
