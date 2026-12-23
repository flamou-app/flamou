"""Refait les captures d'écran du README (docs/images), sur une installation jetable aux données inventées.

    python outils/captures.py [chemin de Chromium ou Chrome]

Aucune IA, aucun compte, aucune donnée de ce PC : un faux modèle répond des phrases écrites ici, dans un dossier temporaire et sur un
port libre. À relancer quand l'interface change, puis à regarder une par une avant de les garder.
"""

import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
SORTIE = RACINE / "docs" / "images"
T = Path(tempfile.mkdtemp(prefix="flamou-captures-", dir=Path.home()))       # visible d'un Chromium installé par Snap
os.environ.update({"GUILDE_TROUSSEAU": "memoire", "GUILDE_DONNEES": str(T / "donnees"), "GUILDE_CONFIG_APPS": str(T / "apps"),
                   "XDG_DATA_HOME": str(T / "programme"), "XDG_CONFIG_HOME": str(T / "config"), "GUILDE_MACHINE": str(T / "pc.json")})
sys.path[:0] = [str(RACINE), str(RACINE / "tests")]

import uvicorn                                                               # noqa: E402
from websockets.sync.client import connect                                   # noqa: E402

from conftest import FauxLLM                                                 # noqa: E402
from guilde.app import initialiser, ouvrir, se_presenter                     # noqa: E402
from guilde.config import Config                                             # noqa: E402
from guilde.web.acces import Acces                                           # noqa: E402
from guilde.web.serveur import creer_app                                     # noqa: E402

GO = 1 << 30
PC = {"memoire": 32 * GO, "memoire_libre": 24 * GO, "disque_libre": 400 * GO,
      "cartes": [{"nom": "Carte graphique d'exemple", "marque": "AMD", "memoire": 16 * GO, "integree": False}]}
AFFICHE = """Voici une première version :

**Le marché des Tilleuls fête ses 10 ans**
Samedi 12 juin, de 9 h à 18 h, place des Tilleuls

- 24 artisans et producteurs
- Atelier poterie pour les enfants à 14 h
- Concert de clôture à 17 h

J'ai gardé un ton simple, comme tu l'aimes. Prochaine étape : le Relecteur vérifie les horaires."""


def port_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def vivre(g) -> None:
    """Une petite semaine inventée : Camille prépare un marché d'artisans."""
    se_presenter(g, "Camille", "tu")
    for m in ("majordome", "chef-de-projet", "redacteur", "chercheur", "relecteur", "secretaire"):
        initialiser(g, m)
    e = g.equipe
    dire = lambda fil, qui, texte: e.publier(fil, qui if qui == "utilisateur" else f"agent:{qui}", texte, cibles=[])          # noqa: E731
    dire("prive:majordome", "utilisateur", "Bonjour ! Où en est le marché des Tilleuls ?")
    dire("prive:majordome", "majordome", "Bonjour Camille. Le lieu est confirmé et 24 artisans ont répondu. Il reste l'affiche, que le Rédacteur termine, "
         "et un mail au loueur de tentes : il attend ton accord.")
    dire("prive:redacteur", "utilisateur", "Écris le texte de l'affiche pour les 10 ans du marché.")
    dire("prive:redacteur", "redacteur", AFFICHE)
    dire("prive:chercheur", "chercheur", "J'ai comparé trois loueurs de tentes. Le plus proche livre la veille, sans supplément.")
    f = g.fils.creer_salon("marche", ["chef", "redacteur", "relecteur"]).id
    dire(f, "utilisateur", "On fait simple : une affiche, un plan des stands, un mail aux artisans.")
    dire(f, "chef", "Je répartis : @redacteur prend l'affiche et le mail, @relecteur vérifie les dates et les noms.")
    dire(f, "redacteur", "L'affiche est prête à relire, dans le dossier partagé.")
    dire(f, "relecteur", "Relu. Une erreur corrigée : le concert commence à 17 h, pas à 18 h.")
    for titre, demande, qui in (("Plan des stands", "Dessiner le plan des 24 stands", "chef"), ("Mail aux artisans", "Écrire le mail d'information", "secretaire"),
                                ("Comparer les assurances", "Trouver une assurance pour la journée", "chercheur")):
        e.creer_tache(titre, demande, qui, "utilisateur", f"prive:{qui}")
    n = e.creer_tache("Texte de l'affiche", "Écrire le texte de l'affiche", "redacteur", "utilisateur", f)
    e.terminer(n, "utilisateur", {"de": "redacteur", "fait": "Affiche écrite et relue", "fichiers": [], "preuves": "", "problemes": "", "prochain": ""})
    g.validations.demander("secretaire", "prive:secretaire", "mail_envoyer", json.dumps({
        "compte": "boite", "a": "contact@tentes.example", "objet": "Réservation de 6 tentes pour le 12 juin",
        "texte": "Bonjour,\n\nJe confirme la réservation de 6 tentes de 3 × 3 m pour le samedi 12 juin, avec livraison la veille.\n\nMerci et bonne journée,\nCamille"},
        ensure_ascii=False), "envoyer un mail à contact@tentes.example")
    for t in ("Camille organise le marché des Tilleuls, le 12 juin.", "Camille préfère les textes courts, sans jargon.", "Budget du marché : 1 800 €."):
        g.souvenirs.ajouter("moi", "fait", t, "utilisateur")


class Page:
    """Un Chromium sans fenêtre, piloté par son protocole de débogage."""

    def __init__(self, navigateur: str):
        port = port_libre()
        self.p = subprocess.Popen([navigateur, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={T}/profil", "--hide-scrollbars",
                                   "--no-first-run", "--lang=fr", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "about:blank"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                cibles = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2))
                self.ws, self.n = connect(next(c for c in cibles if c["type"] == "page")["webSocketDebuggerUrl"], max_size=None), 0
                return
            except (OSError, StopIteration):
                time.sleep(0.2)
        raise SystemExit("le navigateur ne répond pas")

    def __call__(self, methode: str, **params) -> dict:
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": methode, "params": params}))
        while (r := json.loads(self.ws.recv(timeout=60))).get("id") != self.n:
            pass
        return r.get("result", {})

    def prendre(self, nom: str, url: str, largeur: int, hauteur: int, tactile: bool = False, avant: str = "") -> None:
        self("Emulation.setDeviceMetricsOverride", width=largeur, height=hauteur, deviceScaleFactor=1.5 if tactile else 1, mobile=tactile)
        self("Page.navigate", url=url)
        time.sleep(4)
        if avant:
            self("Runtime.evaluate", expression=avant, awaitPromise=True)
            time.sleep(2)
        (SORTIE / f"{nom}.png").write_bytes(base64.b64decode(self("Page.captureScreenshot", format="png")["data"]))
        print("·", nom, flush=True)


def servir(nom: str, remplir) -> tuple:
    g = ouvrir(Config(donnees=T / nom, url_llm="http://127.0.0.1:9"), llm=FauxLLM())
    remplir(g)
    port = port_libre()
    s = uvicorn.Server(uvicorn.Config(creer_app(g, None, {f"127.0.0.1:{port}"}), host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=s.run, daemon=True).start()
    while not s.started:
        time.sleep(0.1)
    return g, s, f"http://127.0.0.1:{port}"


def main() -> None:
    navigateur = next((n for n in [*sys.argv[1:], "chromium", "google-chrome", "chromium-browser"] if shutil.which(n)), None)
    if not navigateur:
        sys.exit("Il faut Chromium ou Chrome.")
    SORTIE.mkdir(parents=True, exist_ok=True)
    (T / "pc.json").write_text(json.dumps(PC), encoding="utf-8")
    page = Page(navigateur)
    ouverts = []
    fermer = "document.querySelector('dialog[open]')?.close()"               # une fenêtre restée ouverte
    try:
        g, s, url = servir("vide", lambda g: None)
        ouverts.append((g, s))
        page.prendre("premier-lancement", f"{url}/appairer#{Acces(g.base).creer_code('pc')}", 1280, 800)
        g, s, url = servir("marche", vivre)
        ouverts.append((g, s))
        page.prendre("campement", f"{url}/appairer#{Acces(g.base).creer_code('pc')}", 1280, 800, avant=fermer)
        for nom, ou in (("conversation", "#/fil/prive%3Aredacteur"), ("a-decider", "#/cartes"), ("equipe", "#/fil/salon%3Amarche")):
            page.prendre(nom, f"{url}/?{nom}{ou}", 1280, 800, avant=fermer)
        page.prendre("telephone", f"{url}/?telephone#/fils", 400, 820, tactile=True, avant=fermer)
    finally:
        page("Browser.close")                                                # un Chromium de Snap n'accepte pas d'être arrêté autrement
        page.p.wait(20)
        for g, s in ouverts:
            s.should_exit = True
            time.sleep(0.5)
            g.fermer()
        shutil.rmtree(T, ignore_errors=True)


if __name__ == "__main__":
    main()
