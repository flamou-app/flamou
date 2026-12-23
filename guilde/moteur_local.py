"""Le moteur local : le programme qui fait tourner un modèle sur ce PC (llama-server, de llama.cpp, licence MIT).

Guilde le télécharge, contrôle son empreinte, le range dans son dossier, le lance, l'arrête et le surveille elle-même :
rien à installer, pas de droits d'administrateur, pas de service du système. Un seul modèle tourne à la fois. Sa version
est fixée ici : elle ne change qu'avec une mise à jour de Guilde.

- Le moteur vit avec Guilde : il s'arrête avec elle, et le modèle choisi repart au démarrage suivant.
- S'il tombe tout seul, il est relancé (RELANCES fois au plus en 10 minutes), puis l'état devient « en panne », avec la
  raison en clair.
- Après un arrêt brutal de Guilde, un moteur resté seul est reconnu (moteur.json) et repris, ou arrêté.
- Jamais touché : un llama-server lancé par quelqu'un d'autre.

Un modèle peut aussi être lancé par un script de l'utilisateur (script_principal, guilde/ia.py) : ce module n'y touche pas.

Windows : écrit pour, jamais essayé.
"""

import json
import platform
import re
import socket
import sys
import tarfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Callable

import httpx

from . import systeme
from .fichiers import ecrire_atomique
from .telechargement import telecharger

VERSION = "b12992"
SOURCE = "https://github.com/ggml-org/llama.cpp/releases/download"
# Archives officielles, relevées le 13 décembre 2026 : nom, taille, empreinte SHA-256. La version Vulkan sert aux cartes
# AMD, Nvidia et Intel, et aux PC sans carte.
ARCHIVES = {
    ("linux", "x64"): ("ubuntu-vulkan-x64.tar.gz", 36506784, "9ba95dc6ab2ee30011d1c7c640587c7be82bf4b94cd531cb363651a0f7e0d893"),
    ("linux", "arm64"): ("ubuntu-vulkan-arm64.tar.gz", 29299737, "78ae2190a88fa1ef97f5a3d20425650bf1edefc8203bb783bef8a8a65c4639fc"),
    ("win32", "x64"): ("win-vulkan-x64.zip", 38600227, "3ecc777fd8c24dc846a7d6deafd16f8aac6b45fa87e2cdc4be46c27d08586ab2"),
    ("win32", "arm64"): ("win-vulkan-arm64.zip", 26095596, "95f9bd811497668702d1cb4a757c0b980d671900beedacd9aaf3c1188d815076"),
}
RELANCES = 2
FENETRE = 600.0                 # secondes : les pannes plus anciennes sont oubliées
DELAI_DEMARRAGE = 900.0         # un gros modèle sur un disque lent met plusieurs minutes
DELAI_ARRET = 20.0

# Ce que le journal du moteur dit quand il tombe, et ce que ça veut dire pour l'utilisateur.
CAUSES = [
    (r"out of (device )?memory|OutOfDeviceMemory|OutOfHostMemory|failed to allocate|unable to allocate|not enough memory|bad_alloc",
     "Il n'y a pas assez de mémoire pour ce modèle en ce moment. Ferme les logiciels gourmands (jeux, montage vidéo) ou choisis un modèle plus petit."),
    (r"unknown model architecture|unsupported model|unknown pre-tokenizer",
     "Le moteur ne connaît pas ce modèle. Choisis-en un autre."),
    (r"address already in use|couldn't bind|failed to bind",
     "Un autre logiciel utilise déjà l'adresse du moteur sur ce PC."),
    (r"invalid magic|failed to read|tensor .* (is not within|out of bounds)|corrupted|incomplete",
     "Le fichier du modèle est abîmé. Retire-le, puis télécharge-le de nouveau."),
    (r"error while loading shared libraries|cannot open shared object",
     "Il manque un composant du système pour faire tourner le moteur."),
]


class ErreurMoteur(ValueError):
    """Le moteur n'a pas pu être installé ou lancé ; le texte s'adresse à l'utilisateur."""


def architecture() -> str:
    return {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().lower(), platform.machine())


def archive_du_pc() -> tuple[str, int, str] | None:
    return ARCHIVES.get((sys.platform, architecture()))


class MoteurLocal:
    def __init__(self, dossier: Path, url: str, http: httpx.Client, choisi: Callable[[], Path | None] = lambda: None,
                 demarrer=systeme.demarrer_service):
        self.dossier = dossier
        self.url = url.rstrip("/")
        self.http = http
        self._choisi = choisi              # programme réglé par l'utilisateur (llama_server, ia.yaml), sinon le nôtre
        self._demarrer = demarrer
        self.etat = "arrete"               # arrete, installation, demarrage, marche, panne
        self.erreur = ""                   # en panne : la raison, pour l'utilisateur
        self.modele: dict | None = None    # {id, nom, fichier}
        self.fait = self.total = 0         # installation : octets reçus et attendus
        self.sur_changement: Callable[[], None] = lambda: None
        self._pid: int | None = None
        self._p = None
        self._cmd: list[str] = []
        self._pannes: list[float] = []
        self._verrou = threading.RLock()
        self._fin = threading.Event()      # levé : plus de surveillance (arrêt demandé)
        self._fin.set()

    # --- le programme -----------------------------------------------------------------------

    @property
    def port(self) -> int:
        m = re.search(r":(\d+)$", self.url)
        return int(m.group(1)) if m else 80

    @property
    def journal(self) -> Path:
        return self.dossier / "journal.txt"

    def programme(self) -> Path | None:
        """Le programme à lancer, s'il est là : celui des réglages, sinon le nôtre."""
        if (choisi := self._choisi()) is not None:
            return choisi if choisi.exists() else None
        nom = "llama-server.exe" if systeme.WINDOWS else "llama-server"
        notre = next(iter(sorted((self.dossier / VERSION).rglob(nom))), None) if (self.dossier / VERSION).is_dir() else None
        if notre is None and archive_du_pc() is None and (ailleurs := systeme.programme("llama-server")):
            return Path(ailleurs)          # pas de version officielle pour ce PC : celle que l'utilisateur a installée
        return notre

    def possible(self) -> bool:
        """Un moteur existe pour ce type de PC : déjà là, ou à télécharger."""
        return self.programme() is not None or archive_du_pc() is not None

    def a_telecharger(self) -> int:
        """Octets à recevoir avant de pouvoir lancer un modèle."""
        a = archive_du_pc()
        return 0 if self.programme() else a[1] if a else 0

    def installer(self, avance: Callable[[int], None] = lambda n: None, stop: Callable[[], bool] = lambda: False) -> Path:
        if p := self.programme():
            return p
        if self._choisi() is not None:
            raise ErreurMoteur(f"le moteur choisi dans les réglages est introuvable : {self._choisi()}")
        a = archive_du_pc()
        if a is None:
            raise ErreurMoteur(f"pas encore de moteur pour ce type de PC ({sys.platform}, {architecture()}) : utilise une clé d'API, "
                               "Ollama ou LM Studio")
        nom, taille, sha = a
        avant, self.fait, self.total = self.etat, 0, taille
        self._changer("installation")
        try:
            return self._installer(nom, taille, sha, avance, stop)
        finally:
            if self.etat == "installation":
                self._changer("arrete" if avant == "installation" else avant, self.erreur)

    def _installer(self, nom: str, taille: int, sha: str, avance, stop) -> Path:
        def suivre(n: int) -> None:
            self.fait = n
            avance(n)
        archive = self.dossier / f"llama-{VERSION}-bin-{nom}"
        telecharger(self.http, f"{SOURCE}/{VERSION}/{archive.name}", archive, taille, sha, suivre, stop)
        neuf = self.dossier / f".{VERSION}.neuf"
        systeme.effacer_dossier(neuf, tant_pis=True)
        neuf.mkdir(parents=True)
        try:
            _ouvrir(archive, neuf)
            systeme.effacer_dossier(self.dossier / VERSION, tant_pis=True)
            systeme.remplacer(neuf, self.dossier / VERSION)
        except (OSError, tarfile.TarError, zipfile.BadZipFile) as e:
            systeme.effacer_dossier(neuf, tant_pis=True)
            raise ErreurMoteur(f"le moteur n'a pas pu être installé ({e})") from e
        finally:
            archive.unlink(missing_ok=True)
        if (p := self.programme()) is None:
            raise ErreurMoteur("le moteur reçu ne contient pas le programme attendu (un antivirus l'a peut-être retiré)")
        return p

    # --- marche, arrêt ------------------------------------------------------------------------

    def _changer(self, etat: str, erreur: str = "") -> None:
        self.etat, self.erreur = etat, erreur
        self.sur_changement()

    def repond(self) -> bool:
        try:
            return httpx.get(f"{self.url}/health", timeout=httpx.Timeout(2, connect=0.5)).status_code == 200
        except httpx.HTTPError:
            return False

    def port_pris(self) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            return s.connect_ex(("127.0.0.1", self.port)) == 0

    def lancer(self, modele: dict, arguments: list[str], delai: float = DELAI_DEMARRAGE) -> None:
        """Lance ce modèle et attend qu'il réponde ; ErreurMoteur sinon (et l'état passe en panne)."""
        with self._verrou:
            self.arreter()
            self.modele, self._pannes = {k: modele[k] for k in ("id", "nom", "fichier")}, []
            programme = self.programme()
            if programme is None:
                return self._echec("Le moteur n'est pas installé.")
            if self.port_pris():
                return self._echec(f"Un autre logiciel utilise déjà l'adresse du moteur sur ce PC (port {self.port}).")
            self._cmd = [str(programme), "-m", modele["fichier"], *arguments, "--host", "127.0.0.1", "--port", str(self.port)]
            self._changer("demarrage")
            self._fin.clear()
            try:
                self._partir()
            except OSError as e:
                return self._echec(f"Le moteur n'a pas pu démarrer ({e}).")
        raison = self._attendre(delai)
        if raison is not None:
            if self.etat == "arrete":            # arrêt demandé entre-temps : ce n'est pas une panne
                raise ErreurMoteur(raison)
            return self._echec(raison)
        self._changer("marche")
        threading.Thread(target=self._surveiller, name="moteur-local", daemon=True).start()

    def _echec(self, raison: str) -> None:
        self._fin.set()
        self._tuer()
        self._changer("panne", raison)
        raise ErreurMoteur(raison)

    def _partir(self) -> None:
        self.dossier.mkdir(parents=True, exist_ok=True)
        self._p = self._demarrer(self._cmd, Path(self._cmd[0]).parent, self.journal)
        self._pid = self._p.pid
        ecrire_atomique(self._note, json.dumps({"pid": self._pid, "modele": self.modele, "cmd": self._cmd}, ensure_ascii=False))

    @property
    def _note(self) -> Path:
        return self.dossier / "moteur.json"

    def _vivant(self) -> bool:
        if self._p is not None:
            return self._p.poll() is None
        return self._pid is not None and systeme.nom_du_processus(self._pid) is not None

    def _attendre(self, delai: float) -> str | None:
        """None quand le modèle répond ; sinon la raison de l'échec."""
        fin = time.monotonic() + delai
        while time.monotonic() < fin:
            if self._fin.is_set():
                return "Arrêté pendant le démarrage."
            if not self._vivant():
                return self.diagnostic()
            if self.repond():
                return None
            time.sleep(0.5)
        return "Le modèle met trop de temps à démarrer. Choisis un modèle plus petit."

    def _surveiller(self) -> None:
        fin = self._fin
        while not fin.wait(2):
            if self._vivant():
                continue
            raison = self.diagnostic()
            with self._verrou:
                if fin.is_set():
                    return
                maintenant = time.monotonic()
                self._pannes = [t for t in self._pannes if maintenant - t < FENETRE] + [maintenant]
                if len(self._pannes) > RELANCES:
                    fin.set()
                    self._changer("panne", raison)
                    return
                self._changer("demarrage")
                try:
                    self._partir()
                except OSError as e:
                    fin.set()
                    self._changer("panne", f"Le moteur n'a pas pu redémarrer ({e}).")
                    return
            raison = self._attendre(DELAI_DEMARRAGE)
            if fin.is_set():
                return
            if raison is None:
                self._changer("marche")
            elif self._vivant():                 # trop long : ce n'est pas une chute, on n'insiste pas
                fin.set()
                self._tuer()
                self._changer("panne", raison)
                return

    def arreter(self) -> None:
        """Arrête notre moteur (et lui seul) ; l'état devient « arrete »."""
        self._fin.set()
        with self._verrou:
            self._tuer()
            self._fin = threading.Event()
            self._fin.set()
            if self.etat != "arrete":
                self._changer("arrete")

    def _tuer(self) -> None:
        if self._pid is not None and self._vivant():
            systeme.demander_arret(self._pid)
            fin = time.monotonic() + DELAI_ARRET
            while self._vivant() and time.monotonic() < fin:
                time.sleep(0.1)
            if self._vivant():
                systeme.demander_arret(self._pid, force=True)
                time.sleep(0.5)
        if self._pid is not None:
            self._note.unlink(missing_ok=True)
        self._p = self._pid = None

    def retrouver(self, fichier: str) -> bool:
        """Après un arrêt brutal de Guilde : le moteur resté seul. Vrai s'il sert déjà ce modèle (il est repris) ;
        sinon il est arrêté."""
        try:
            d = json.loads(self._note.read_text(encoding="utf-8"))
            pid, modele, cmd = int(d["pid"]), dict(d["modele"]), [str(x) for x in d["cmd"]]
        except (OSError, ValueError, KeyError, TypeError):
            return False
        if systeme.nom_du_processus(pid) != Path(cmd[0]).name:
            self._note.unlink(missing_ok=True)           # ce numéro sert maintenant à un autre programme
            return False
        self._pid, self._p = pid, None
        if modele.get("fichier") != fichier or not self.repond():
            self._tuer()
            return False
        self.modele, self._cmd = modele, cmd
        self._fin.clear()
        self._changer("marche")
        threading.Thread(target=self._surveiller, name="moteur-local", daemon=True).start()
        return True

    # --- pourquoi il est tombé -------------------------------------------------------------------

    def dernieres_lignes(self, n: int = 15) -> str:
        try:
            with open(self.journal, "rb") as f:
                f.seek(max(0, self.journal.stat().st_size - 20000))
                return "\n".join(f.read().decode("utf-8", "replace").splitlines()[-n:])
        except OSError:
            return ""

    def option(self, nom: str) -> str | None:
        """La valeur d'une option du moteur en marche (None : pas donnée)."""
        i = self._cmd.index(nom) + 1 if nom in self._cmd else 0
        return self._cmd[i] if 0 < i < len(self._cmd) else None

    def manque_de_memoire(self) -> bool:
        """Le dernier démarrage a échoué faute de mémoire (dit par le moteur, ou arrêté par le système)."""
        return bool(re.search(CAUSES[0][0], self.dernieres_lignes(200), re.I)) or "manque de mémoire" in self.erreur

    def diagnostic(self) -> str:
        texte = self.dernieres_lignes(200)
        for motif, sens in CAUSES:
            if re.search(motif, texte, re.I):
                return sens
        code = self._p.poll() if self._p is not None else None
        if code in (-4, 0xC000001D):
            return "Le processeur de ce PC est trop ancien pour ce moteur. Utilise plutôt une clé d'API."
        if code == -9:
            return "Le système a arrêté le modèle, sans doute par manque de mémoire. Choisis un modèle plus petit."
        if code in (0xC0000135, 0xC0000139):
            return "Il manque un composant de Windows (Microsoft Visual C++) pour faire tourner le moteur."
        return "Le moteur s'est arrêté sans dire pourquoi" + (f" (code {code})." if code is not None else ".")


def _ouvrir(archive: Path, dossier: Path) -> None:
    """Sort les fichiers de l'archive, jamais ailleurs que dans le dossier."""
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            z.extractall(dossier)                # zipfile retire lui-même les « .. » et les chemins absolus
    else:
        with tarfile.open(archive) as t:
            t.extractall(dossier, filter="data")
