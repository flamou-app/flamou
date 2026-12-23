"""L'application de bureau : ce que la fenêtre (bureau/) demande à Guilde, et ce que Guilde lui répond.

La fenêtre lance « python -m guilde application » et lui parle par son entrée et sa sortie, une ligne de JSON à la fois :
- Guilde dit : {"pret": adresse} (interface prête), {"ouvrir": adresse} (la montrer dans la fenêtre), {"montrer": true}
  (revenir au premier plan), {"deja": true} (une autre fenêtre est ouverte : ferme-toi), {"desinstallee": true}, {"erreur": texte} ;
- la fenêtre dit : {"lien": adresse} (à ouvrir dans le navigateur du PC), {"fichier": chemin} (téléchargé : montrer où),
  {"ouvrir": true} (redonne-moi une adresse), et ferme l'entrée pour tout arrêter proprement.
Fermer l'entrée marche partout, même quand la fenêtre plante : aucun Guilde ne reste seul en marche, invisible.

Sans navigateur intégré (un Linux sans WebKitGTK), « --navigateur » : le navigateur du PC sert de fenêtre, et « Quitter » est dans
les réglages.

Une seule copie à la fois : si Guilde tourne déjà sur ces données (autre fenêtre, service), on la rejoint au lieu d'en lancer
une seconde. Elle se trouve par <données>/.serveur.json, que seul cet utilisateur peut lire.
"""

import json
import os
import re
import secrets
import socket
import sys
import threading
import time
from pathlib import Path

import httpx

from . import sauvegarde, systeme
from .config import FICHIER_REGLAGES, PROGRAMME, Config, charger_reglages
from .fichiers import ecrire_atomique
from .produit import PRODUIT

SERVEUR = ".serveur.json"
RELANCER = 75                  # la fenêtre relance alors Guilde (restauration, tout effacer)
PORT, PORTS = 8600, 50         # si 8600 est pris par un autre logiciel, le premier libre après lui
JOURNAL = 2_000_000


def paquet() -> dict:
    """Ce que l'installateur a écrit à côté du programme : {genre: windows|appimage|deb, version}. Vide : pas installé par lui."""
    try:
        d = json.loads((PROGRAMME.parent / "paquet.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


# --- se trouver ----------------------------------------------------------------------------------

def annoncer(donnees: Path, port: int) -> str:
    """Écrit où joindre ce serveur. Rend le secret que devra donner celui qui veut le rejoindre."""
    secret = secrets.token_urlsafe(24)
    f = donnees / SERVEUR
    f.unlink(missing_ok=True)
    with os.fdopen(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as sortie:
        json.dump({"port": port, "secret": secret}, sortie)
    return secret


def retirer_annonce(donnees: Path) -> None:
    (donnees / SERVEUR).unlink(missing_ok=True)


def _lancee(donnees: Path) -> bool:
    try:
        sauvegarde.verifier_arretee(donnees)
        return False
    except sauvegarde.Occupee:
        return True


def joindre(donnees: Path, faire: str) -> dict | None:
    """Demande quelque chose au Guilde déjà en marche : « montrer » ou « quitter ». None : il ne répond pas."""
    try:
        d = json.loads((donnees / SERVEUR).read_text(encoding="utf-8"))
        r = httpx.post(f"http://127.0.0.1:{int(d['port'])}/api/fenetre", json={"faire": faire}, timeout=5,
                       headers={"X-Guilde": "1", "X-Fenetre": str(d["secret"])}, trust_env=False)
        return r.json() if r.status_code == 200 else None
    except (OSError, ValueError, KeyError, TypeError, httpx.HTTPError):
        return None


def arreter_l_autre(donnees: Path, delai: float = 30) -> bool:
    """Avant de désinstaller ou de remplacer le programme. Vrai : plus rien ne tourne sur ces données."""
    if not _lancee(donnees):
        return True
    joindre(donnees, "quitter")
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if not _lancee(donnees):
            return True
        time.sleep(0.3)
    return False


# --- port ------------------------------------------------------------------------------------------

def _libre(port: int) -> bool:
    with socket.socket() as s:
        if not systeme.WINDOWS:                       # comme le serveur : un port tout juste rendu compte pour libre
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def choisir_port() -> int:
    """Le même d'une fois sur l'autre (le téléphone le connaît), sauf si un autre logiciel l'a pris."""
    voulu = int(os.environ.get("GUILDE_PORT") or PORT)
    port = next((p for p in range(voulu, voulu + PORTS) if _libre(p)), None)
    if port is None:
        raise ValueError("aucune place libre pour l'interface sur ce PC : redémarre-le, puis réessaie")
    if port != voulu:
        noter_reglage("GUILDE_PORT", str(port))
    os.environ["GUILDE_PORT"] = str(port)
    return port


def noter_reglage(cle: str, valeur: str, fichier: Path = FICHIER_REGLAGES) -> None:
    lignes = fichier.read_text(encoding="utf-8").splitlines() if fichier.exists() else []
    lignes = [l for l in lignes if l.partition("=")[0].strip() != cle]
    ecrire_atomique(fichier, "\n".join([*lignes, f"{cle}={valeur}"]) + "\n")


# --- le dialogue avec la fenêtre --------------------------------------------------------------------

class Fenetre:
    """La fenêtre qui nous a lancés. arret : levé quand elle se ferme, ou quand on demande à tout quitter."""

    def __init__(self, entree, sortie):
        self._entree, self._sortie, self._verrou = entree, sortie, threading.Lock()
        self.arret = threading.Event()
        self.port = 0
        self.discret = False                          # ouverte avec le PC, sans rien montrer
        self.a_desinstaller: dict | None = None
        self.adresse = lambda: ""                     # une adresse neuve de l'interface, une fois prête

    def ecouter(self) -> None:
        threading.Thread(target=self._ecouter, name="fenetre", daemon=True).start()

    def dire(self, **message) -> None:
        with self._verrou:
            try:
                self._sortie.write(json.dumps(message, ensure_ascii=False) + "\n")
                self._sortie.flush()
            except (OSError, ValueError):
                self.arret.set()

    def _ecouter(self) -> None:
        try:
            for ligne in self._entree:
                try:
                    d = json.loads(ligne)
                except ValueError:
                    continue
                if not isinstance(d, dict):
                    continue
                if d.get("lien"):
                    ouvrir_dehors(str(d["lien"]), self.port)
                elif d.get("fichier"):
                    systeme.montrer_fichier(Path(str(d["fichier"])))
                elif d.get("ouvrir") and (adresse := self.adresse()):
                    self.dire(ouvrir=adresse)
        except (OSError, ValueError):
            pass
        self.arret.set()

    def ouvrir(self, adresse: str) -> bool:
        self.dire(ouvrir=adresse)
        return True


class Navigateur(Fenetre):
    """Le navigateur du PC à la place de la fenêtre. L'arrêt vient de l'interface (« Quitter »)."""

    def __init__(self, discret: bool = False):
        super().__init__(None, None)
        self.discret = discret

    def ecouter(self) -> None:
        pass

    def dire(self, **message) -> None:
        adresse = message.get("pret") or message.get("ouvrir") or ("montrer" in message and self.adresse())
        if adresse and not (self.discret and "pret" in message):      # ouverte avec le PC : en silence
            systeme.ouvrir_page(adresse)
        if "invitee" in message or "desinstallee" in message:      # rien à tenir ouvert
            self.arret.set()


def ouvrir_dehors(adresse: str, port: int = 0) -> bool:
    """Un lien de l'interface, dans le navigateur ou la messagerie du PC. Rien d'autre : ni fichier, ni programme, ni Guilde."""
    if not re.match(r"(https?://|mailto:)[^\s\x00-\x1f]+$", adresse, re.I) or re.match(rf"https?://(127\.|localhost|\[::1\])[^/]*:{port}\b", adresse, re.I):
        return False
    return systeme.ouvrir_page(adresse)


def _canaux(navigateur: bool) -> tuple:
    """Garde pour nous l'entrée et la sortie qui mènent à la fenêtre. Tout programme lancé ensuite en hériterait : il pourrait
    avaler ses messages, et sous Windows il se bloque pour toujours (git attend l'entrée qu'un de nos fils est en train de lire).
    À la place : une entrée vide, et un journal pour ce que Guilde écrit, le précédent gardé à côté."""
    f = systeme.dossier_programme() / "journal.txt"
    f.parent.mkdir(parents=True, exist_ok=True)
    if f.exists() and f.stat().st_size > JOURNAL:
        systeme.remplacer(f, f.with_name("journal-precedent.txt"))
    journal = open(f, "a", encoding="utf-8", errors="replace", buffering=1)
    entree = sortie = None
    if not navigateur:
        entree = open(os.dup(0), encoding="utf-8", errors="replace")
        sortie = open(os.dup(1), "w", encoding="utf-8")
    vide = os.open(os.devnull, os.O_RDONLY)
    for ancien, nouveau in ((0, vide), (1, journal.fileno()), (2, journal.fileno())):
        os.dup2(nouveau, ancien)
    os.close(vide)
    sys.stdout = sys.stderr = journal
    return entree, sortie


def quitter() -> int:
    """Pour l'installateur, avant de remplacer le programme : 0 quand plus rien ne tourne."""
    charger_reglages()
    return 0 if arreter_l_autre(Config.depuis_env().donnees) else 1


def lancer(navigateur: bool = False, discret: bool = False) -> int:
    canaux = _canaux(navigateur)
    fenetre = Navigateur(discret) if navigateur else Fenetre(*canaux)
    fenetre.discret = discret
    fenetre.ecouter()
    try:
        return _lancer(fenetre)
    except Exception as e:                            # la personne n'a pas de terminal : c'est ici que tout se dit
        if not isinstance(e, (KeyError, ValueError, RuntimeError, OSError)):
            import traceback
            traceback.print_exc()
        texte = str(e.args[0]) if e.args else type(e).__name__
        print(f"{PRODUIT} ne démarre pas : {texte}", flush=True)
        from . import mise_a_jour
        mise_a_jour.signaler_echec()
        fenetre.dire(erreur=texte, journal=str(systeme.dossier_programme() / "journal.txt"))
        return 1


def _lancer(fenetre: Fenetre) -> int:
    from . import desinstallation, mise_a_jour
    from .app import ouvrir
    from .orchestrateur import DejaLance
    from .web import reglages_reseau, servir
    charger_reglages()
    cfg = Config.depuis_env()
    if _lancee(cfg.donnees):
        return _rejoindre(cfg.donnees, fenetre)
    desinstallation.retenir(cfg.donnees)              # avant de les créer : savoir ce que cette installation a apporté
    mise_a_jour.reprendre(cfg.donnees)
    if paquet().get("genre") == "appimage" and not mise_a_jour.a_confirmer():      # pas encore sûre : la copie du menu reste l'ancienne
        systeme.installer_dans_le_menu(str(paquet().get("version") or "0"), PROGRAMME / "web" / "statique" / "icone-512.png")
    systeme.rafraichir_demarrage()
    g = ouvrir(cfg)
    orch = g.orchestrateur()
    relance = False
    try:
        try:
            orch.demarrer()
        except DejaLance:                             # deux ouvertures au même instant
            orch = None
            return _rejoindre(cfg.donnees, fenetre)
        choisir_port()
        r = reglages_reseau()
        fenetre.port = r["port"]
        fenetre.adresse = lambda: adresse_d_entree(g, r["port"])
        relance = servir(g, orch, r, fenetre=fenetre)
    finally:
        if orch:
            orch.arreter()
        g.fermer()
    if fenetre.a_desinstaller is not None:
        fenetre.arret = threading.Event()
        fenetre.dire(desinstallee=True)
        fenetre.arret.wait(10)                        # la fenêtre se ferme, et avec elle ses propres fichiers
        desinstallation.desinstaller(**fenetre.a_desinstaller)
        return 0
    return RELANCER if relance else 0


def _rejoindre(donnees: Path, fenetre: Fenetre) -> int:
    """Guilde tourne déjà : sa fenêtre revient devant, ou (service sans fenêtre) celle-ci montre son interface."""
    for _ in range(20):                               # il démarre peut-être à l'instant
        r = joindre(donnees, "montrer")
        if r is not None or (not (donnees / SERVEUR).exists() and _repond(int(os.environ.get("GUILDE_PORT") or PORT))):
            break
        time.sleep(0.5)
    if r is not None and r.get("montre"):
        fenetre.dire(deja=True)
        return 0
    adresse = (r or {}).get("adresse")
    if adresse is None:
        port = int(os.environ.get("GUILDE_PORT") or PORT)
        if not _repond(port):
            raise ValueError(f"{PRODUIT} tourne déjà sur ce PC, mais ne répond pas. Redémarre le PC, puis réessaie.")
        adresse = f"http://127.0.0.1:{port}/"
    fenetre.port = int(re.search(r":(\d+)/", adresse).group(1))
    from .web.acces import chemin_jeton_overlay
    fenetre.dire(pret=adresse, invitee=True, jeton_overlay=str(chemin_jeton_overlay(donnees)))
    fenetre.arret.wait()                              # fermer cette fenêtre n'arrête pas le service
    return 0


def _repond(port: int) -> bool:
    try:
        return "ici" in httpx.get(f"http://127.0.0.1:{port}/api/ici", timeout=3, trust_env=False).json()
    except (httpx.HTTPError, ValueError):
        return False


def adresse_d_entree(g, port: int) -> str:
    """L'interface, avec un code à usage unique. Une fenêtre déjà autorisée l'ignore (app.js)."""
    from .web.acces import Acces
    return f"http://127.0.0.1:{port}/appairer#{Acces(g.base).creer_code('PC')}"
