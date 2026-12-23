"""Installer à la demande un outil qui a besoin de fichiers à télécharger (modèles d'IA, environnement Python).

Chaque outil a un manifeste : ce qu'il faut télécharger (adresse, taille, empreinte), l'environnement Python à créer, la
licence, et ce qui le rend « prêt ». Quand un agent appelle un outil pas encore installé, même s'il ne l'a pas dans ses
familles, une carte de validation demande son accord à l'utilisateur. Rien ne part sans son clic : après l'accord,
l'installation tourne en arrière-plan avec une progression (événements « installation_* » du flux /api/evenements), puis
l'appel de l'agent est rejoué. Tout reste dans le dossier de l'outil, sans droits d'administrateur.
"""

import json
import os
import shutil
import sys
import tarfile
import threading
import time
import zipfile
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

import httpx

from . import moteur_local, systeme, telechargement
from .base import Base
from .equipe import Equipe
from .modele_3d import _candidats_python
from .validations import Validations

MARGE = 1.2                 # la place libre doit dépasser de 20 % ce qui sera posé
HOTES = ("huggingface.co", "github.com", "codeload.github.com", "objects.githubusercontent.com")
DEJA_LA = "telechargements-en-cours"
SORTIE = 40                 # lignes de pip gardées pour dire pourquoi ça a raté
GRANDES = ("en_cours", "interrompu", "echec", "annulee")      # états où l'installation n'est pas finie


class ErreurInstallation(ValueError):
    """Dit en clair pourquoi l'outil n'a pas pu être installé."""


@dataclass(frozen=True)
class Fichier:
    url: str
    chemin: str                 # relatif à la racine de l'outil, avec des « / » ; pour une archive : le dossier d'arrivée
    taille: int = 0             # octets attendus (0 : inconnu)
    sha256: str = ""
    archive: bool = False       # .zip ou .tar.gz : son contenu va dans « chemin » (le dossier de tête est retiré)
    libelle: str = ""
    estimee: int = 0            # taille donnée à titre indicatif (archive générée à la volée, donc pas de taille exacte)

    @property
    def poids(self) -> int:
        return self.taille or self.estimee


@dataclass(frozen=True)
class Environnement:
    dossier: str                                        # l'environnement Python, relatif à la racine
    versions: tuple[tuple[int, int], ...]               # versions de Python acceptées
    paquets: tuple[str, ...]                            # arguments de « pip install » ; {racine} = la racine de l'outil
    taille: int                                         # octets à poser pour cet environnement (estimation, pour la carte)
    essai: tuple[str, ...] = ()                         # arguments du Python de l'environnement : doit réussir, sinon échec
    portable: tuple[tuple[str, Fichier], ...] = ()      # (plateforme, archive du Python officiel) si le PC n'en a pas


@dataclass(frozen=True)
class Manifeste:
    id: str
    nom: str                                            # le nom que l'utilisateur lit
    phrase: str                                         # une courte phrase : ce que fait l'outil
    outils: tuple[str, ...]                             # les outils d'agent qui en dépendent
    licence: str
    sources: tuple[str, ...]
    racine: Callable[[], Path]                          # où tout est posé
    fichiers: tuple[Fichier, ...] = ()
    environnement: Environnement | None = None
    plateformes: tuple[str, ...] = ("linux", "win32")   # « linux », ou « linux-x64 » pour être précis
    mentions: tuple[str, ...] = ()                      # à afficher sur la carte (licence, attribution…)
    pret_externe: Callable[[], bool] | None = None      # l'outil sait déjà dire s'il est prêt (installé à la main compris)
    finaliser: Callable[[], None] | None = None         # une fois installé, avant de rejouer les appels (ex. activer l'outil)
    prerequis: Callable[[], str] | None = None          # ce qui manque et que l'installation ne peut pas fournir (texte vide : rien)


def plateforme() -> str:
    return f"{'linux' if sys.platform.startswith('linux') else sys.platform}-{moteur_local.architecture()}"


def en_mots(octets: int) -> str:
    return (f"{octets / 1e9:.1f} Go".replace(".", ",") if octets >= 1e9 else f"{octets / 1e6:.0f} Mo" if octets >= 1e6
            else f"{max(1, round(octets / 1e3))} Ko")


def _hote_autorise(url: str, hotes) -> bool:
    return urlparse(url).scheme in ("https", "http") and (urlparse(url).hostname or "") in hotes


class Installations:
    def __init__(self, base: Base, validations: Validations, equipe: Equipe, manifestes=(), hotes=HOTES,
                 http: httpx.Client | None = None, lancer=systeme.courir, demarrer=systeme.demarrer):
        self.base = base
        self.validations = validations
        self.equipe = equipe
        self._manifestes = {m.id: m for m in manifestes}
        self._hotes = tuple(hotes)
        self._http = http
        self._lancer = lancer
        self._demarrer = demarrer
        self._verrou = threading.RLock()
        self._arrets: dict[str, threading.Event] = {}
        self._travaux: dict[str, threading.Thread] = {}
        self._avance: dict[str, dict] = {}
        # Fait par Guilde : donner l'outil à l'agent qui l'a demandé puis rejouer son appel ; donner l'outil à toute l'équipe.
        self.apres_installation: Callable[[str, str, str, str | None], tuple[str, list]] = lambda agent, fil, outil, arguments: ("", [])
        self.donner_a_tous: Callable[[str], None] = lambda outil: None
        for m in self._manifestes.values():        # une installation coupée par l'arrêt du programme se reprend, au clic
            if self._stocke(m.id).get("etat") == "en_cours":
                self._ecrire(m.id, etat="interrompu")

    # --- ce qui existe ---------------------------------------------------------------------------

    def enregistrer(self, m: Manifeste) -> None:
        """Remplace (ou ajoute) le manifeste d'un outil dont le contenu dépend d'un réglage."""
        self._manifestes[m.id] = m

    def manifeste(self, ident: str) -> Manifeste:
        if ident not in self._manifestes:
            raise ValueError(f"outil à installer inconnu : {ident}")
        return self._manifestes[ident]

    def de_outil(self, nom: str) -> Manifeste | None:
        return next((m for m in self._manifestes.values() if nom in m.outils), None)

    def de_ident(self, ident: str) -> Manifeste | None:
        return self._manifestes.get(ident)

    def liste(self) -> list[dict]:
        return [self.etat(i) for i in self._manifestes]

    def suivis(self) -> list[dict]:
        """Les installations pas finies, dans la forme des téléchargements de modèles (ia.py) : id, nom, etat, erreur, fait, total."""
        mots = {"en_cours": "en cours", "interrompu": "interrompu", "echec": "échec", "annulee": "annulé"}
        sortie = []
        for ident, m in self._manifestes.items():
            e = self.etat(ident)
            if e["etat"] in GRANDES:
                p = e["progression"] or {}
                sortie.append({"id": ident, "nom": m.nom, "etat": mots[e["etat"]], "erreur": e["erreur"],
                               "fait": p.get("octets_faits", 0), "total": p.get("octets_total", 0)})
        return sortie

    def _stocke(self, ident: str) -> dict:
        return self.base.lire_etat(f"installation:{ident}", {}) or {}

    def _ecrire(self, ident: str, **champs) -> dict:
        with self._verrou:
            s = {**self._stocke(ident), **champs}
            self.base.ecrire_etat(f"installation:{ident}", s)
            return s

    def _present(self, m: Manifeste, f: Fichier) -> bool:
        p = m.racine() / f.chemin
        return (p.is_dir() and any(p.iterdir())) if f.archive else p.is_file()

    def _python_venv(self, m: Manifeste) -> Path:
        rel = Path("Scripts") / "python.exe" if systeme.WINDOWS else Path("bin") / "python"
        return m.racine() / m.environnement.dossier / rel

    def _python_portable(self, m: Manifeste) -> Path:
        return m.racine() / "python-portable" / ("python.exe" if systeme.WINDOWS else "bin/python3")

    def pret(self, m: Manifeste) -> bool:
        if self._stocke(m.id).get("etat") in GRANDES:
            return False
        if m.pret_externe is not None:
            return m.pret_externe()
        return (all(self._present(m, f) for f in m.fichiers)
                and (m.environnement is None or self._python_venv(m).is_file()))

    def _version_ok(self, cmd: list[str], versions) -> bool:
        try:
            r = self._lancer([*cmd, "-c", "import sys, venv, ensurepip; print(sys.version_info[0], sys.version_info[1])"],
                             capture_output=True, text=True, timeout=30, env=systeme.env_minimal())
            return r.returncode == 0 and tuple(int(x) for x in r.stdout.split()[:2]) in versions
        except (OSError, ValueError, systeme.subprocess.TimeoutExpired):
            return False

    def _python(self, m: Manifeste) -> list[str] | None:
        """Un Python du PC qui convient (ou celui, portable, déjà posé dans le dossier de l'outil)."""
        env = m.environnement
        candidats = [[str(self._python_portable(m))]] if self._python_portable(m).is_file() else []
        candidats += _candidats_python(env.versions)
        return next((c for c in candidats if self._version_ok(c, env.versions)), None)

    def _portable(self, m: Manifeste) -> Fichier | None:
        return dict(m.environnement.portable).get(plateforme())

    def _plateforme_ok(self, m: Manifeste) -> bool:
        p = plateforme()
        return any(p == x or p.startswith(x + "-") for x in m.plateformes)

    def _place_libre(self, m: Manifeste) -> int:
        d = m.racine()
        while not d.exists() and d != d.parent:
            d = d.parent
        return shutil.disk_usage(d).free

    def _tailles(self, m: Manifeste) -> dict:
        fichiers = sum(f.poids for f in m.fichiers if not self._present(m, f))        # ce qui est déjà là ne se retélécharge pas
        env = m.environnement.taille if m.environnement else 0
        portable = None
        if m.environnement and self._python(m) is None and (p := self._portable(m)):
            portable = p.poids
        total = fichiers + env + (portable or 0)
        return {"fichiers": fichiers, "environnement": env, "portable": portable, "total": total}

    def _carte(self, m: Manifeste) -> dict:
        """Tout ce que la carte montre à l'utilisateur avant son accord."""
        t = self._tailles(m)
        elements = []
        if t["fichiers"]:
            elements.append({"libelle": "Fichiers de l'outil (modèles d'IA…)", "taille_octets": t["fichiers"]})
        if t["environnement"]:
            elements.append({"libelle": "Environnement Python et ses paquets", "taille_octets": t["environnement"]})
        portable = None
        if t["portable"] is not None:
            portable = {"necessaire": True, "taille_octets": t["portable"], "taille_texte": en_mots(t["portable"]),
                        "phrase": f"Python officiel portable ({en_mots(t['portable'])}), nécessaire parce qu'aucun Python "
                                  "compatible n'est installé sur ce PC. Il reste dans le dossier de l'outil.",
                        "source": self._portable(m).url}
            elements.append({"libelle": "Python officiel portable", "taille_octets": t["portable"]})
        ok = self._plateforme_ok(m)
        raison = "" if ok else f"cet outil n'existe pas encore pour ce type de PC ({plateforme()})"
        if ok and m.environnement and self._python(m) is None and self._portable(m) is None:
            ok, raison = False, ("aucun Python compatible sur ce PC et pas de Python portable pour "
                                 f"{plateforme()} : installe Python {' ou '.join('%d.%d' % v for v in m.environnement.versions)}")
        if ok and m.prerequis is not None and (manque := m.prerequis()):
            ok, raison = False, manque
        return {"id": m.id, "nom": m.nom, "phrase": m.phrase, "outils": list(m.outils), "licence": m.licence,
                "mentions": list(m.mentions), "sources": list(m.sources), "taille_octets": t["total"],
                "taille_texte": f"environ {en_mots(t['total'])}", "place_requise": int(t["total"] * MARGE),
                "place_libre": self._place_libre(m), "elements": elements, "python_portable": portable,
                "plateforme_ok": ok, "raison_si_non": raison}

    def etat(self, ident: str) -> dict:
        m = self.manifeste(ident)
        s = self._stocke(ident)
        carte = self.carte_en_attente(ident)
        pret = self.pret(m)
        etat = ("pret" if pret else s.get("etat") if s.get("etat") in GRANDES else "proposee" if carte else "absent")
        return {**self._carte(m), "etat": etat, "carte": carte, "erreur": s.get("erreur", ""),
                "reprise_possible": etat in ("interrompu", "echec", "annulee"),
                "progression": {k: v for k, v in self._avance.get(ident, {}).items() if not k.startswith("_")} if etat == "en_cours" else None}

    # --- la demande d'un agent -------------------------------------------------------------------

    def carte_en_attente(self, ident: str) -> int | None:
        for v in self.validations.en_attente():
            d = self.validations.details(v["id"]) or {}
            if v["outil"] == "installer_outil" and d.get("id") == ident:
                return v["id"]
        return None

    def demander(self, m: Manifeste, agent: str, fil: str, appel: dict, externe: bool = False) -> dict:
        """L'agent veut un outil pas encore installé : la carte (une seule par outil), et ce qu'il doit répondre."""
        with self._verrou:
            s = self._stocke(m.id)
            appel = {"agent": agent, "fil": fil, **appel}
            deja = [x for x in s.get("appels", []) if x != appel]       # l'agent qui redemande ne fait pas rejouer deux fois
            if s.get("etat") == "en_cours":
                self._ecrire(m.id, appels=[*deja, appel])
                return {"installation_en_cours": m.id, "info": f"{m.nom} est en cours d'installation (l'utilisateur a "
                        "accepté). RIEN n'est fait pour l'instant : ton appel sera rejoué tout seul à la fin, et tu seras "
                        "prévenu. Ne le refais pas."}
            carte = self._carte(m)
            if not carte["plateforme_ok"]:
                return {"erreur": f"{m.nom} ne peut pas être installé ici : {carte['raison_si_non']}. Rien n'a été fait."}
            if carte["place_libre"] < carte["place_requise"]:
                return {"erreur": f"{m.nom} demande {en_mots(carte['place_requise'])} de place libre sur le disque et il "
                        f"n'en reste que {en_mots(carte['place_libre'])}. Rien n'a été fait ; l'utilisateur doit libérer "
                        "de la place."}
            n = self.carte_en_attente(m.id)
            if n is not None:
                self._ecrire(m.id, appels=[*deja, appel])
            else:
                self._ecrire(m.id, appels=[appel], etat=s.get("etat") if s.get("etat") in GRANDES else "", erreur="")
                details = {"genre": "installation", **carte, "donner_a_tous": False, "agent": agent}
                portable = carte["python_portable"]
                resume = (f"installer {m.nom} sur ce PC ({carte['taille_texte']} à télécharger"
                          + (f", dont Python portable {portable['taille_texte']}" if portable else "")
                          + f", licence {m.licence}) pour pouvoir utiliser {appel['outil']}")
                n = self.validations.demander(agent, fil, "installer_outil", json.dumps({"id": m.id}), resume[:300], details,
                                              externe=externe)
                self._signal("installation_proposee", **{**details, "id_installation": m.id, "carte": n, "fil": fil,
                                                         "outil": appel["outil"]})
                self.base.auditer(agent, fil, "installation", json.dumps({"id": m.id}), "proposée", n)
        return {"en_attente_validation": f"V-{n}",
                "info": ("RIEN N'EST FAIT tant que l'utilisateur n'a pas accepté d'installer " + m.nom + " : une carte lui "
                         "demande son accord. Si il accepte, l'installation se fait toute seule et ton appel est rejoué à la "
                         "fin ; tu seras prévenu. Ne dis pas que c'est fait.")}

    def regler_tous_agents(self, ident: str, oui: bool) -> None:
        self._ecrire(ident, tous_agents=bool(oui))

    # --- l'installation --------------------------------------------------------------------------

    def lancer(self, ident: str) -> dict:
        """Après le clic de l'utilisateur (accepter ou reprendre) : lance l'installation en arrière-plan."""
        m = self.manifeste(ident)
        with self._verrou:
            if self.pret(m):                      # installé entre-temps (à la main) : les appels attendent encore
                if self._stocke(ident).get("appels"):
                    threading.Thread(target=self._apres, args=(m,), name=f"installation-{ident}", daemon=True).start()
                return self.etat(ident)
            t = self._travaux.get(ident)
            if t is not None and t.is_alive():
                return self.etat(ident)
            carte = self._carte(m)
            if not carte["plateforme_ok"]:
                raise ValueError(f"{m.nom} ne peut pas être installé ici : {carte['raison_si_non']}")
            self._arrets[ident] = threading.Event()
            self._avance[ident] = {"etape": "preparation", "etape_libelle": "Préparation", "pourcent": 0,
                                   "octets_faits": 0, "octets_total": carte["taille_octets"], "vitesse": 0,
                                   "reste_s": None, "indetermine": False}
            self._ecrire(ident, etat="en_cours", erreur="", demarre_le=time.time())
            self._travaux[ident] = threading.Thread(target=self._travail, args=(m,), name=f"installation-{ident}", daemon=True)
            self._travaux[ident].start()
        self.base.auditer("utilisateur", "", "installation", json.dumps({"id": ident}), "lancée")
        return self.etat(ident)

    def reprendre(self, ident: str) -> dict:
        if self._stocke(ident).get("etat") not in ("interrompu", "echec", "annulee"):
            raise ValueError("cette installation n'est pas à reprendre")
        return self.lancer(ident)

    def annuler(self, ident: str) -> dict:
        """Arrête l'installation. Les fichiers déjà complets restent (une reprise sera rapide) ; le morceau en cours est effacé."""
        m = self.manifeste(ident)
        arret = self._arrets.get(ident)
        t = self._travaux.get(ident)
        if t is not None and t.is_alive() and arret is not None:
            arret.set()
            t.join(30)
        elif self._stocke(ident).get("etat") not in ("interrompu", "echec"):
            raise ValueError("aucune installation en cours")
        self._ecrire(ident, etat="annulee")
        self._nettoyer(m)
        self._signal("installation_erreur", id_installation=ident, message_clair="Installation annulée.",
                     reprise_possible=True, annulee=True)
        self.base.auditer("utilisateur", "", "installation", json.dumps({"id": ident}), "annulée")
        return self.etat(ident)

    def _nettoyer(self, m: Manifeste) -> None:
        racine = m.racine()
        for f in m.fichiers + (tuple(p for _, p in m.environnement.portable) if m.environnement else ()):
            telechargement.partiel(racine / f.chemin).unlink(missing_ok=True)
        if (racine / DEJA_LA).is_dir():
            systeme.effacer_dossier(racine / DEJA_LA, tant_pis=True)

    def _signal(self, type_: str, **donnees) -> None:
        self.base.signaler(type_, **donnees)

    def _progression(self, ident: str, forcer: bool = False, **champs) -> None:
        a = self._avance[ident]
        a.update(champs)
        maintenant = time.monotonic()
        if forcer or maintenant - a.get("_dernier", 0) >= 1.0:
            a["_dernier"] = maintenant
            self._signal("installation_progression", id_installation=ident,
                         **{k: v for k, v in a.items() if not k.startswith("_")})

    def _travail(self, m: Manifeste) -> None:
        ident, arret = m.id, self._arrets[m.id]
        try:
            self._installer(m, arret.is_set)
            self._ecrire(ident, etat="fini")
        except telechargement.Arrete:
            self._ecrire(ident, etat="annulee" if arret.is_set() else "interrompu")
            return
        except Exception as e:      # noqa: BLE001 — quoi qu'il arrive, l'utilisateur voit pourquoi et peut reprendre
            message = str(e) or e.__class__.__name__
            self._ecrire(ident, etat="echec", erreur=message[:400])
            self._signal("installation_erreur", id_installation=ident, message_clair=message[:400], reprise_possible=True)
            self.base.auditer("utilisateur", "", "installation", json.dumps({"id": ident}), f"échec : {message}"[:2000])
            return
        self._signal("installation_terminee", id_installation=ident, outil=list(m.outils),
                     lancement_en_cours=bool(self._stocke(ident).get("appels")))
        self.base.auditer("utilisateur", "", "installation", json.dumps({"id": ident}), "terminée")
        self._apres(m)

    def _apres(self, m: Manifeste) -> None:
        """L'outil est prêt : le donner à toute l'équipe si l'utilisateur l'a coché, puis rejouer les appels qui attendaient."""
        ident, s = m.id, self._stocke(m.id)
        if m.finaliser is not None:
            try:
                m.finaliser()
            except (ValueError, OSError) as e:      # l'outil est installé : le reste (appels à rejouer) continue, l'audit garde la raison
                self.base.auditer("utilisateur", "", "installation", json.dumps({"id": ident}), f"finalisation impossible : {e}"[:2000])
        if s.get("tous_agents"):
            for outil in m.outils:
                try:
                    self.donner_a_tous(outil)
                except ValueError as e:     # outil que les familles ne connaissent pas : il reste à l'agent demandeur, son appel est rejoué
                    self.base.auditer("utilisateur", "", "installation", json.dumps({"id": ident}), f"donné à tous ignoré : {e}"[:2000])
        for appel in s.get("appels", []):
            self._rejouer(m, appel)
        self._ecrire(ident, appels=[], tous_agents=False)

    def _rejouer(self, m: Manifeste, appel: dict) -> None:
        try:
            resultat, pieces = self.apres_installation(appel["agent"], appel["fil"], appel["outil"], appel.get("arguments"))
        except (ValueError, OSError) as e:
            resultat, pieces = json.dumps({"erreur": str(e)}, ensure_ascii=False), []
        texte = (f"{m.nom} est installé. Voici le résultat de ton appel {appel['outil']} : {resultat[:3000]}" if appel.get("arguments") is not None
                 else f"{m.nom} est installé : tu as maintenant l'outil {appel['outil']} dans cette conversation.")
        self.equipe.publier(appel["fil"], "guilde", texte, meta={"pieces": pieces} if pieces else None,
                            cibles=[appel["agent"]], priorite=2)

    def _installer(self, m: Manifeste, stop: Callable[[], bool]) -> None:
        racine = m.racine()
        racine.mkdir(parents=True, exist_ok=True)
        env = m.environnement
        python = self._python(m) if env else None
        portable = self._portable(m) if env and python is None else None
        if env and python is None and portable is None:
            raise ErreurInstallation("aucun Python compatible sur ce PC, et pas de Python portable pour ce type de PC")
        a_prendre = [f for f in m.fichiers if not self._present(m, f)] + ([portable] if portable else [])
        total = sum(f.poids for f in a_prendre)
        reste = sum(f.poids - min(f.poids, telechargement.deja_recu(self._cible(m, f))) for f in a_prendre)
        if self._place_libre(m) < (reste + (env.taille if env else 0)) * MARGE:
            raise ErreurInstallation(f"il faut environ {en_mots(int((reste + (env.taille if env else 0)) * MARGE))} de place libre "
                                     f"sur le disque et il n'en reste que {en_mots(self._place_libre(m))}")
        poids_env = (env.taille // 2) if env else 0
        poids = (total + poids_env) or 1
        faits: dict[str, int] = {}
        echantillons: deque = deque(maxlen=8)

        def avancer(etape: str, libelle: str, **plus) -> None:
            octets = sum(faits.values())
            echantillons.append((time.monotonic(), octets))
            (t0, o0), (t1, o1) = echantillons[0], echantillons[-1]
            vitesse = int((o1 - o0) / (t1 - t0)) if t1 > t0 else 0
            self._progression(m.id, etape=etape, etape_libelle=libelle, octets_faits=octets, octets_total=total,
                              pourcent=min(99, int(100 * (octets + plus.pop("poids_fait", 0)) / poids)), vitesse=vitesse,
                              reste_s=int((total - octets) / vitesse) if vitesse > 0 and etape == "telechargement" else None,
                              indetermine=plus.pop("indetermine", False))

        for f in a_prendre:
            nom = f.libelle or Path(f.chemin).name
            cle = f.url
            faits[cle] = min(f.taille, telechargement.deja_recu(self._cible(m, f))) if f.taille else 0
            avancer("telechargement", f"Téléchargement : {nom}")
            self._telecharger(f, self._cible(m, f), lambda n, cle=cle, nom=nom: (faits.__setitem__(cle, n),
                              avancer("telechargement", f"Téléchargement : {nom}")), stop)
            if f.archive:
                self._progression(m.id, forcer=True, etape="extraction", etape_libelle=f"Installation : {nom}")
                self._extraire(self._cible(m, f), racine / f.chemin)
        if (racine / DEJA_LA).is_dir():
            systeme.effacer_dossier(racine / DEJA_LA, tant_pis=True)
        if systeme.WINDOWS:
            self._runtime_windows_binaires(m)
        if not env:
            return
        if portable:
            python = [str(self._python_portable(m))]
            if not self._version_ok(python, env.versions):
                raise ErreurInstallation("le Python portable téléchargé ne démarre pas sur ce PC (un antivirus l'a peut-être bloqué)")
        venv = racine / env.dossier
        if not self._python_venv(m).is_file():
            self._progression(m.id, forcer=True, etape="environnement", etape_libelle="Création de l'environnement Python",
                              pourcent=int(100 * total / poids))
            r = self._lancer([*python, "-m", "venv", str(venv)], capture_output=True, text=True, timeout=600,
                             env=systeme.env_minimal())
            if r.returncode != 0:
                raise ErreurInstallation("impossible de créer l'environnement Python : " + (r.stderr or r.stdout).strip()[-240:])
        self._pip(m, avancer, stop, total, poids_env)
        if env.essai:
            def essayer():
                return self._lancer([str(self._python_venv(m)), *env.essai], capture_output=True, text=True, timeout=600,
                                    env=systeme.env_outil(self._python_venv(m), self._env_pip()), cwd=str(racine))
            r = essayer()
            if r.returncode != 0 and systeme.WINDOWS and "DLL load failed" in (r.stderr or r.stdout):
                if self._runtime_windows(m):
                    r = essayer()
                if r.returncode != 0 and "DLL load failed" in (r.stderr or r.stdout):
                    raise ErreurInstallation("il manque « Microsoft Visual C++ Redistributable » sur ce PC (gratuit, à installer "
                                             "depuis https://aka.ms/vs/17/release/vc_redist.x64.exe), puis reprends l'installation")
            if r.returncode != 0:
                raise ErreurInstallation("l'outil est installé mais ne démarre pas : " + (r.stderr or r.stdout).strip()[-240:])

    def _runtime_windows(self, m: Manifeste) -> bool:
        """Un Windows neuf n'a pas toujours le runtime Visual C++ que les paquets (jaxlib…) demandent. On pose le paquet PyPI
        msvc-runtime et on met ses DLL à côté du Python portable de l'outil, sans droits d'administrateur. Jamais à côté
        d'un Python du PC : on n'y touche pas."""
        portable = self._python_portable(m)
        if not portable.is_file():
            return False
        venv_scripts = self._python_venv(m).parent
        r = self._lancer([str(self._python_venv(m)), "-m", "pip", "install", "--progress-bar", "off", "--no-cache-dir",
                          "--disable-pip-version-check", "msvc-runtime"], capture_output=True, text=True, timeout=600,
                         env=self._env_pip(), cwd=str(m.racine()))
        if r.returncode != 0:
            return False
        for dll in venv_scripts.glob("*.dll"):
            if not (portable.parent / dll.name).exists():
                shutil.copy2(dll, portable.parent / dll.name)
        return True

    def _runtime_windows_binaires(self, m: Manifeste) -> bool:
        """Un Windows neuf sans Microsoft Visual C++ Redistributable bloque les programmes natifs (whisper-server.exe,
        llama-server.exe…) avec 0xC0000135. On pose les DLL du paquet PyPI msvc-runtime directement dans bin/, sans droits
        d'administrateur et sans toucher au système."""
        dossier_bin = m.racine() / "bin"
        if not dossier_bin.is_dir() or not any(dossier_bin.glob("*.exe")):
            return False
        sys32 = Path(os.environ.get("SystemRoot", "C:\\Windows")) / "System32"
        requises = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll", "vcomp140.dll")
        if all((sys32 / d).is_file() or (dossier_bin / d).is_file() for d in requises):
            return False
        tmp = m.racine() / ".msvc-runtime-tmp"
        systeme.effacer_dossier(tmp, tant_pis=True)
        tmp.mkdir(parents=True, exist_ok=True)
        try:
            r = self._lancer(
                [sys.executable, "-m", "pip", "download", "--only-binary=:all:", "--no-deps", "--no-cache-dir",
                 "--disable-pip-version-check", "-d", str(tmp), "msvc-runtime"],
                capture_output=True, text=True, timeout=300, env=self._env_pip(), cwd=str(m.racine()),
            )
            if r.returncode != 0:
                return False
            roues = list(tmp.glob("msvc_runtime-*.whl"))
            if not roues:
                return False
            posees = False
            with zipfile.ZipFile(roues[0]) as z:
                noms = sorted(
                    (n for n in z.namelist() if n.lower().endswith(".dll")),
                    key=lambda n: (0 if "/scripts/" in n.lower() else 1, n),
                )
                for nom in noms:
                    cible = dossier_bin / Path(nom).name
                    if not cible.exists():
                        cible.write_bytes(z.read(nom))
                        posees = True
            return posees
        except (OSError, zipfile.BadZipFile):
            return False
        finally:
            systeme.effacer_dossier(tmp, tant_pis=True)

    def _cible(self, m: Manifeste, f: Fichier) -> Path:
        return m.racine() / DEJA_LA / Path(urlparse(f.url).path).name if f.archive else m.racine() / f.chemin

    def _env_pip(self) -> dict:
        env = systeme.env_minimal()
        env.update({"PYTHONUTF8": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_INPUT": "1", "PYTHONNOUSERSITE": "1"})
        return env

    def _telecharger(self, f: Fichier, cible: Path, avance, stop) -> None:
        if not _hote_autorise(f.url, self._hotes):
            raise ErreurInstallation(f"adresse non autorisée pour une installation : {urlparse(f.url).hostname}")
        http = self._http or httpx.Client(timeout=httpx.Timeout(600.0, connect=15.0), follow_redirects=True)
        try:
            telechargement.telecharger(http, f.url, cible, f.taille, f.sha256, avance, stop)
        finally:
            if self._http is None:
                http.close()

    def _extraire(self, archive: Path, dossier: Path) -> None:
        """Pose le contenu d'une archive dans dossier, sans le dossier de tête, et refuse tout ce qui sortirait de dossier."""
        provisoire = dossier.with_name(dossier.name + ".extraction")
        if provisoire.exists():
            systeme.effacer_dossier(provisoire, tant_pis=True)
        provisoire.mkdir(parents=True)
        racine = provisoire.resolve()

        def sous(nom: str) -> Path | None:
            morceaux = [x for x in nom.replace("\\", "/").split("/") if x not in ("", ".")][1:]
            if not morceaux:
                return None
            cible = (racine / Path(*morceaux)).resolve()
            if racine not in cible.parents:
                raise ErreurInstallation("archive refusée : elle voudrait écrire hors de son dossier")
            return cible
        if zipfile.is_zipfile(archive):
            with zipfile.ZipFile(archive) as z:
                for info in z.infolist():
                    if (cible := sous(info.filename)) is None:
                        continue
                    if info.is_dir():
                        cible.mkdir(parents=True, exist_ok=True)
                    else:
                        cible.parent.mkdir(parents=True, exist_ok=True)
                        with z.open(info) as entree, open(cible, "wb") as sortie:
                            shutil.copyfileobj(entree, sortie)
        else:
            with tarfile.open(archive) as t:
                for membre in t:
                    if (cible := sous(membre.name)) is None:
                        continue
                    membre.name = str(cible.relative_to(racine)).replace("\\", "/")
                    t.extract(membre, racine, filter="data")
        if dossier.exists():
            systeme.effacer_dossier(dossier, tant_pis=True)       # un dossier vide ou resté d'un essai interrompu
        systeme.remplacer(provisoire, dossier)

    def _pip(self, m: Manifeste, avancer, stop, total: int, poids_env: int) -> None:
        env = m.environnement
        racine = m.racine()
        cmd = [str(self._python_venv(m)), "-m", "pip", "install", "--progress-bar", "off", "--no-cache-dir", "--disable-pip-version-check",
               *[p.replace("{racine}", str(racine)) for p in env.paquets]]
        p = self._demarrer(cmd, cwd=str(racine), env=self._env_pip(), stdin=systeme.subprocess.DEVNULL,
                           stdout=systeme.subprocess.PIPE, stderr=systeme.subprocess.STDOUT, text=True)
        fin: deque = deque(maxlen=SORTIE)
        lignes = 0
        try:
            for ligne in p.stdout:
                fin.append(ligne.rstrip())
                lignes += 1
                if stop():
                    raise telechargement.Arrete()
                paquet = ligne.split()[1] if ligne.startswith(("Collecting ", "Downloading ")) and len(ligne.split()) > 1 else ""
                avancer("paquets", "Installation des paquets Python (plusieurs minutes)" + (f" : {paquet.split('==')[0][:40]}" if paquet else ""),
                        indetermine=True, poids_fait=int(poids_env * 0.9 * lignes / (lignes + 40)))
            p.wait()
        except BaseException:
            systeme.arreter(p)
            raise
        if p.returncode != 0:
            utiles = [x for x in fin if x.strip()]
            raise ErreurInstallation("l'installation des paquets Python a échoué : " + " / ".join(utiles[-3:])[-300:])

