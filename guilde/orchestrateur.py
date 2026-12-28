"""L'orchestrateur : partage le modèle local (une génération à la fois) entre tous les agents et tous les fils.

- File d'attente persistée en SQLite : une coupure ne perd rien, tout reprend au redémarrage.
  D'autres processus (le terminal, plus tard l'interface web) y déposent du travail : un seul
  orchestrateur l'exécute.
- Priorités : 1 = l'utilisateur attend ; 2 = débat ou décision qu'il vient de lancer ; 3 = travail d'équipe ;
  4 = routines ; 5 = compactage ; 6 = réchauffage ; 7 = consolidation. Une vigie coupe le travail en cours dès qu'un
  travail plus prioritaire arrive ; il est repris ensuite là où il en était.
- Pause automatique quand le modèle local ne répond plus ; arrêt global quand l'utilisateur le demande.
- L'orchestrateur n'arrête ni ne relance jamais le modèle : c'est le travail du moteur local (moteur_local.py), ou du
  script de l'utilisateur.
"""

import json
import re
import threading
import time
import traceback
from contextlib import contextmanager
from typing import Callable

from .produit import PRODUIT
from . import systeme
from .agent import Moteur
from .base import Base
from .fichiers import maintenant
from .llm import Annulation, Annule, ServeurIndisponible

PRIORITES = {"message": 1, "tour": 3, "routine": 4, "compactage": 5, "rechauffage": 6, "importation": 6,
             "consolidation": 7}
VERIFICATION_GARDES = 30.0   # secondes entre deux vérifications des délais et budgets des tâches
VERIFICATION_SOMMEIL = 10.0  # secondes entre deux lectures de /props (ne réveille pas le modèle)
VOIES_EXTERNES = 3           # conversations confiées à des IA en ligne menées en même temps
CALME = 20.0                 # secondes sans travail avant de ranger sur le disque ce que le modèle a lu (reserve.py)
FREQUENTES_JOURS = 7         # conversations « les plus utilisées » : tours des 7 derniers jours
PRESENCE_HEURES = 3          # réchauffer seulement si l'utilisateur a écrit depuis moins de 3 h (pas pour une routine de nuit)


class DejaLance(Exception):
    """Un autre processus Guilde tient déjà la file d'attente de ces données."""


MOTS_ARRET = frozenset({"stop", "arrete", "arrête", "annule", "coupe", "stoppe"})


def est_ordre_arret(texte: str) -> bool:
    """Vrai uniquement pour un ordre d'arrêt court et exact (insensible à la casse et à la ponctuation)."""
    net = re.sub(r"[^\w\s]", "", (texte or "").strip().casefold())
    mots = net.split()
    return len(mots) == 1 and mots[0] in MOTS_ARRET


def arret_global(base: Base) -> bool:
    return bool(base.lire_etat("arret_global", False))


def regler_arret_global(base: Base, actif: bool) -> None:
    base.ecrire_etat("arret_global", actif)


class Voie:
    """Une conversation à la fois chez une IA en ligne."""

    def __init__(self):
        self.annulation = Annulation()
        self.en_cours: dict | None = None


class Orchestrateur:
    def __init__(self, moteur: Moteur, consolider: Callable | None = None,
                 sur_evenement: Callable[[str, dict], None] | None = None, routines=None, importation=None):
        self.moteur = moteur
        self.routines = routines
        self.importation = importation
        self.base: Base = moteur.base
        self.llm = moteur.llm
        self.equipe = moteur.equipe
        self.consolider = consolider
        self.signaler = sur_evenement or (lambda type_, info: None)
        self.etat = "arrete"
        self._calme_depuis: float | None = None      # plus rien à faire depuis (inf : déjà rangé)
        self.sommeil = False      # modèle local endormi (déchargé après 15 min sans inférence)
        self.chauds: set[str] = set()
        self.pause_vue = False
        self.ecouteurs: dict[str, Callable[[str, str, str], None]] = {}
        self.diffuseurs: list[Callable[[str, str, str, str], None]] = []   # (fil, type, auteur, texte), tous fils
        self._cond = threading.Condition()
        # Deux voies : la voie locale (une génération à la fois sur la carte graphique) et la voie externe, pour les
        # conversations confiées à une IA externe (abonnement ou clé) : elles avancent en parallèle du modèle local, et
        # plusieurs à la fois entre elles (elles n'occupent ni la carte ni la mémoire).
        self._annul_loc = Annulation()
        self._presses = 0                 # demandes directes de l'écran en cours (passer_devant)
        self._en_cours_loc: dict | None = None
        self._voies_ext = [Voie() for _ in range(VOIES_EXTERNES)]
        # Deuxième voie locale : seulement quand le modèle tient tout entier dans la carte (deux réponses à la fois y
        # donnent 1,7 fois plus de texte ; sinon, chacune ralentirait l'autre). Elle ne sert qu'à aider la première.
        self._appoint = Voie()
        self._ici = threading.local()         # la voie du fil d'exécution (aucune : la voie locale principale)
        self._choix = threading.Lock()
        self._fil_ext: threading.Thread | None = None
        self._sorties: dict[int, Callable[[str], None]] = {}
        self._stop = threading.Event()
        self._arret_fil = threading.Lock()
        self.relance = threading.Event()      # levé quand le modèle local redevient prêt : fin de pause tout de suite
        self._fils: list[threading.Thread] = []
        self._verrou_f = None
        self.attente_pause = (2, 4, 8, 15, 30)
        self.retenu = False       # une mise à jour va s'installer : rien de nouveau ne commence
        self.mode = None          # ModeLocal : rien ne part pendant que le modèle local change

    # --- cycle de vie -------------------------------------------------------

    def demarrer(self) -> None:
        f = open(self.moteur.cfg.donnees / ".orchestrateur.lock", "a+")
        try:
            systeme.verrouiller(f, bloquant=False)
        except BlockingIOError:
            f.close()
            raise DejaLance(f"{PRODUIT} tourne déjà sur ce PC.")
        self._verrou_f = f
        # Reprise après coupure : ce qui était en cours repart en attente, au même point.
        repris = self.base.x("UPDATE file SET etat='attente', maj_le=? WHERE etat='en_cours'", (maintenant(),)).rowcount
        if repris:
            self.signaler("reprise_file", {"taches": repris})
        self.equipe.reveil = self._reveiller
        self.equipe.sur_publication = self._publication
        self.moteur.sur_outil = lambda agent, fil, info: self._diffuser(fil, "outil", f"agent:{agent}",
                                                                        json.dumps(info, ensure_ascii=False))
        self._stop.clear()
        self.etat = "actif"
        externes = [threading.Thread(target=self._boucle_externe, args=(v,), name=f"voie-externe-{i}", daemon=True)
                    for i, v in enumerate(self._voies_ext, 1)]
        self._fil_ext = externes[0]
        self._fils = [threading.Thread(target=self._boucle, name="orchestrateur", daemon=True),
                      threading.Thread(target=self._vigie, name="vigie", daemon=True),
                      threading.Thread(target=self._boucle_rappels, name="rappels", daemon=True),
                      threading.Thread(target=self._boucle_appoint, name="orchestrateur-2", daemon=True), *externes]
        for t in self._fils:
            t.start()
        if getattr(self, "ia", None) is not None:
            self.ia.reprendre()
        # Guilde redémarré pendant que le modèle local est éveillé : ses conversations les plus utilisées sont relues d'avance.
        if self.llm.sante() and not self.llm.endormi():
            self.rechauffer_frequentes()

    def arreter(self, delai: float = 5.0) -> None:
        self._stop.set()
        self.relance.set()
        if getattr(self, "ia", None) is not None:
            self.ia.fermer()
        self._annul_loc.lever()
        for v in (self._appoint, *self._voies_ext):
            v.annulation.lever()
        self._reveiller()
        for t in self._fils:
            t.join(delai)
        self.etat = "arrete"
        self.equipe.reveil = lambda: None
        self.equipe.sur_publication = lambda *a: None
        if self._verrou_f:
            systeme.deverrouiller(self._verrou_f)
            self._verrou_f.close()
            self._verrou_f = None

    def modele_change(self) -> None:
        """Le moteur local vient de démarrer, de tomber ou de s'arrêter (moteur_local.py)."""
        if self.ia.moteur.etat == "marche":
            self.chauds.clear()
            self.moteur.oublier_slots()
            if oublier := getattr(self.llm, "oublier", None):
                oublier()
            self.relance.set()

    def mettre_en_service(self, ident: str) -> None:
        """Un modèle qui vient d'arriver, et que l'utilisateur attendait : en service dès que personne n'écrit."""
        for _ in range(60):
            try:
                self.mode.basculer(f"modele:{ident}", self, qui="guilde (téléchargement fini)", action=self.ia.action_changer(ident))
                return
            except ValueError:
                if self._stop.wait(5):
                    return

    def _reveiller(self) -> None:
        with self._cond:
            self._cond.notify_all()

    def _publication(self, fil, auteur: str, texte: str, jid: int) -> None:
        self.signaler("publication", {"fil": fil.id, "auteur": auteur, "texte": texte, "id": jid})
        self._diffuser(fil.id, "publication", auteur, texte)

    def _diffuser(self, fil: str, type_: str, auteur: str, texte: str) -> None:
        if fil in self.ecouteurs:
            self.ecouteurs[fil](type_, auteur, texte)
        for d in self.diffuseurs:
            d(fil, type_, auteur, texte)

    # --- soumission ---------------------------------------------------------

    def soumettre(self, type_: str, agent: str | None = None, charge: dict | None = None,
                  sur_texte: Callable[[str], None] | None = None, fil: str | None = None,
                  priorite: int | None = None) -> int:
        if type_ == "message":
            fil = fil or f"prive:{agent}"
        id_ = self.equipe.enfiler(type_, agent, fil, priorite or PRIORITES[type_], charge)
        if sur_texte:
            self._sorties[id_] = sur_texte
        return id_

    def brancher_sortie(self, tache: int, sur_texte: Callable[[str], None]) -> None:
        self._sorties[tache] = sur_texte

    def ecouter(self, fil: str, rappel: Callable[[str, str, str], None]) -> None:
        """rappel(type, auteur, texte) : « debut », « texte » (morceaux en direct), « publication »."""
        self.ecouteurs[fil] = rappel

    def attendre(self, tache: int, delai: float | None = None) -> dict:
        fin = None if delai is None else time.monotonic() + delai
        while True:
            r = self.base.un("SELECT * FROM file WHERE id=?", (tache,))
            if r["etat"] in ("fini", "echec"):
                return dict(r)
            if fin is not None and time.monotonic() > fin:
                return dict(r)
            with self._cond:
                self._cond.wait(0.2)

    def attendre_calme(self, delai: float | None = None, types: tuple = ("message", "tour")) -> bool:
        """Attend qu'il n'y ait plus de travail des types donnés (utile aux démos et aux tests)."""
        fin = None if delai is None else time.monotonic() + delai
        marques = ",".join("?" * len(types))
        while fin is None or time.monotonic() < fin:
            if not self.base.un(f"SELECT 1 FROM file WHERE etat IN ('attente','en_cours') AND type IN ({marques})", types):
                return True
            with self._cond:
                self._cond.wait(0.2)
        return False

    def retenir(self, oui: bool) -> None:
        """Plus rien ne commence (ou tout repart). Ce qui attend reste dans la file, même après un redémarrage."""
        with self._choix:
            self.retenu = oui
        self._reveiller()

    def occupes(self) -> list[str]:
        """Les agents au travail en ce moment, par leur nom. Relire d'avance une conversation ne compte pas."""
        with self._choix:
            rows = [r for r, _ in self._travaux() if r is not None and r["type"] != "rechauffage"]
        return list(dict.fromkeys(self.equipe.nom(f"agent:{r['agent']}") if r["agent"] else PRODUIT for r in rows))

    def en_attente(self) -> list[dict]:
        return [dict(r) for r in self.base.tous("SELECT * FROM file WHERE etat IN ('attente','en_cours') ORDER BY priorite, id")]

    def interrompre_fil(self, fil: str) -> bool:
        """Coupe immédiatement un tour en cours ou en attente sur ce fil (< 1 ms en processus). False si calme.
        On coupe d'abord et on écrit ensuite : un disque lent ne doit pas retarder un « stop ». La voie coupée attend la fin de ces
        écritures (_arret_fil) avant de décider si son travail est annulé ou repris."""
        with self._arret_fil:
            return self._interrompre_fil(fil)

    def _interrompre_fil(self, fil: str) -> bool:
        actifs = [annul for voie, annul in self._travaux()
                  if voie is not None and voie["fil"] == fil]
        for annul in actifs:
            annul.lever()
        en_base = self.base.un(
            "SELECT 1 FROM file WHERE fil=? AND etat IN ('attente','en_cours') AND type IN ('message','tour')",
            (fil,),
        )
        if not actifs and not en_base:
            return False
        maint = maintenant()
        self.base.x(
            "UPDATE file SET etat='annule', maj_le=? WHERE fil=? AND etat='attente' AND type IN ('message','tour')",
            (maint, fil),
        )
        if actifs or self.base.un("SELECT 1 FROM file WHERE fil=? AND etat='en_cours'", (fil,)):
            self.base.ecrire_etat(f"interrompre:{fil}", maint)
        return True

    # --- boucle de travail --------------------------------------------------

    # La voie en cours dépend du fil d'exécution : la voie externe a son annulation et son travail en cours.
    @property
    def _voie_ici(self) -> "Voie | None":
        return getattr(self._ici, "voie", None)

    def _travaux(self) -> list[tuple[dict | None, Annulation]]:
        """Ce que chaque voie fait en ce moment, et de quoi le couper."""
        return [(self._en_cours_loc, self._annul_loc)] + [(v.en_cours, v.annulation) for v in (self._appoint, *self._voies_ext)]

    @staticmethod
    def _gene(row, autre: dict | None) -> bool:
        """Ces deux travaux ne vont pas ensemble : même agent (il se marcherait dessus dans ses fichiers et sa mémoire), ou même
        conversation (chacun doit lire ce que le précédent vient d'écrire)."""
        return autre is not None and (row["id"] == autre["id"] or row["fil"] == autre["fil"]
                                      or (row["agent"] is not None and row["agent"] == autre["agent"]))

    @property
    def _annulation(self) -> Annulation:
        return self._voie_ici.annulation if self._voie_ici else self._annul_loc

    @property
    def _en_cours(self) -> dict | None:
        return self._voie_ici.en_cours if self._voie_ici else self._en_cours_loc

    @_en_cours.setter
    def _en_cours(self, row: dict | None) -> None:
        if self._voie_ici:
            self._voie_ici.en_cours = row
        else:
            self._en_cours_loc = row

    def externe(self, row) -> bool:
        """Ce travail part chez une IA externe disponible (abonnement ou clé) : il ne prend pas la carte graphique."""
        c = getattr(self.moteur, "claude", None)
        if c is None or row["type"] not in ("message", "tour") or not row["fil"]:
            return False
        m = c.modele(row["fil"])
        return (m == "claude" or m.startswith("api:")) and c.sans_local(row["fil"])

    @contextmanager
    def passer_devant(self):
        """L'écran attend une réponse courte du modèle : les lectures d'avance s'arrêtent et ne reprennent qu'après."""
        with self._choix:
            self._presses += 1
        try:
            for r, annulation in self._travaux():
                if r is not None and r["type"] == "rechauffage":
                    annulation.lever()
            yield
        finally:
            with self._choix:
                self._presses -= 1

    def _executables(self, voie: str = "locale") -> list:
        if self.retenu or arret_global(self.base) or (self.mode is not None and self.mode.bascule):
            return []
        lignes = self.base.tous("SELECT * FROM file WHERE etat='attente' ORDER BY priorite, id LIMIT 50")
        prets = [r for r in lignes if (r["agent"] is None or self.equipe.etat_agent(r["agent"]) == "actif")
                 and not (self._presses and r["type"] == "rechauffage")]
        if self._fil_ext is None:
            return prets
        return [r for r in prets if self.externe(r) == (voie == "externe")]

    def _prendre_externe(self, voie: "Voie") -> dict | None:
        """Le prochain travail pour cette voie."""
        with self._choix:
            pris = [v.en_cours for v in self._voies_ext]
            for r in self._executables("externe"):
                if not any(self._gene(r, p) for p in pris):
                    voie.annulation.baisser()
                    voie.en_cours = dict(r)
                    return voie.en_cours
        return None

    def _boucle_externe(self, voie: "Voie") -> None:
        """Voie externe : les conversations confiées à Claude ou à une IA par clé, pendant que le local travaille."""
        self._ici.voie = voie
        while not self._stop.is_set():
            row = self._prendre_externe(voie)
            if row is None:
                with self._cond:
                    self._cond.wait(1.0)
                continue
            self._executer(row)

    def _prendre_appoint(self) -> dict | None:
        """Un travail d'équipe à mener à côté de celui de la voie principale (qui a réveillé et vérifié le modèle)."""
        ia = getattr(self, "ia", None)
        if ia is None or self._en_cours_loc is None or not ia.tout_sur_la_carte():
            return None
        mcp = self.moteur.outils.mcp
        with self._choix:
            cur = self._en_cours_loc
            if cur is None or cur["type"] not in ("message", "tour"):
                return None
            for r in self._executables():
                if (r["type"] == "tour" and r["priorite"] > 1 and not self._gene(r, cur)
                        and not (mcp is not None and "forge" in {s["serveur"] for s in mcp.serveurs_pour(r["agent"])})
                        and self.moteur.tiennent_ensemble((cur["agent"], cur["fil"]), (r["agent"], r["fil"]))):
                    self._appoint.annulation.baisser()
                    self._appoint.en_cours = dict(r)
                    return self._appoint.en_cours
        return None

    def _boucle_appoint(self) -> None:
        self._ici.voie = self._appoint
        while not self._stop.is_set():
            row = self._prendre_appoint()
            if row is None:
                with self._cond:
                    self._cond.wait(1.0)
                continue
            self._executer(row)

    def _prendre_local(self, row) -> dict | None:
        """La voie principale prend ce travail, sauf si la deuxième vient de le prendre."""
        with self._choix:
            if self.retenu or self._gene(row, self._appoint.en_cours):
                return None
            self._annul_loc.baisser()
            self._en_cours_loc = dict(row)
            return self._en_cours_loc

    def _boucle(self) -> None:
        while not self._stop.is_set():
            prets = [r for r in self._executables() if not self._gene(r, self._appoint.en_cours)]
            if not prets:
                with self._cond:
                    self._cond.wait(1.0)
                if self._appoint.en_cours is None:
                    self._ranger_au_calme()
                continue
            self._calme_depuis = None
            if not self.llm.sante():
                # Modèle local arrêté : les conversations qui peuvent passer par Claude avancent quand même.
                relais = self._relais(prets)
                if relais is not None:
                    if (row := self._prendre_local(relais)) is not None:
                        self._executer(row)
                    continue
                self._pause()
                continue
            if (secours := getattr(getattr(self.moteur, "claude", None), "secours", None)) is not None:
                secours.retour()
            if self._modele_principal_pour(prets[0]):
                continue              # le modèle principal revient : ce travail attend la fin de la bascule
            if (row := self._prendre_local(prets[0])) is not None:
                self._executer(row)

    def _ranger_au_calme(self) -> None:
        """Rien à faire depuis un moment : ce que le modèle a lu est rangé sur le disque (reserve.py), avant qu'il s'endorme.
        Une seule fois par période de calme : ranger ne doit ni user le disque ni retarder un message."""
        if self._calme_depuis is None:
            self._calme_depuis = time.monotonic()
        elif time.monotonic() - self._calme_depuis > CALME and not self._executables():
            self._calme_depuis = float("inf")
            reserve = self.moteur.reserve
            if reserve is not None:
                try:
                    reserve.mettre_a_l_abri()
                    self._preparer_les_socles()
                except (ServeurIndisponible, OSError):
                    pass               # le modèle vient de s'arrêter, ou le disque refuse : on relira

    def _preparer_les_socles(self) -> None:
        """Le socle des agents que le modèle n'a encore jamais lu (nouveau PC, nouvel agent, fiche ou outils changés) est
        lu au calme, une fois pour toutes : le premier message de l'utilisateur n'attend plus cette lecture. Travail de
        fond (coupé dès qu'un message arrive), et seulement si l'utilisateur est là."""
        if not self.moteur.reserve.active() or self.llm.endormi() or not self._present():
            return
        for a in self.equipe.agents():
            if self.equipe.etat_agent(a) == "actif" and self.moteur.socle_a_preparer(a):
                self.equipe.enfiler("rechauffage", a, f"prive:{a}")
                return                 # un seul à la fois : le suivant au prochain calme

    def _modele_principal_pour(self, row) -> bool:
        """Un agent qui travaille dans une application de modélisation (Forge) a besoin du modèle principal :
        lui seul est réglé pour ce travail, et il écrit aussi le code CAO de Forge. Si un autre modèle local est en
        service, Guilde remet le principal avant ce travail (et le dit dans la conversation). Rend True si la bascule
        est lancée."""
        ia, mode, mcp = getattr(self, "ia", None), self.mode, self.moteur.outils.mcp
        if (ia is None or mode is None or mcp is None or not row["agent"] or row["type"] not in ("message", "tour")
                or "forge" not in {s["serveur"] for s in mcp.serveurs_pour(row["agent"])}):
            return False
        actif = ia.actif(mode.etat().get("fichier"))
        principal = next((m for m in ia.locaux() if m.get("principal")), None)
        if actif is None or actif.get("principal") or principal is None:
            return False
        try:
            mode.basculer(f"modele:{principal['id']}", self, qui="guilde (travail 3D)", action=ia.action_changer(principal["id"]))
        except ValueError:
            return False              # bascule impossible maintenant : le travail se fait avec le modèle en service
        if row["fil"]:
            self.equipe.publier(row["fil"], "guilde", f"Travail de modélisation 3D : je remets {principal['nom']} "
                                f"(modèle principal) à la place de {actif['nom']}. Ça prend une minute environ.", cibles=[])
        return True

    def _vigie(self) -> None:
        """Coupe le travail en cours si l'utilisateur passe devant (même depuis un autre processus) ou arrête tout."""
        derniere_garde = derniere_veille = 0.0
        while not self._stop.wait(0.3):
            if time.monotonic() - derniere_veille > VERIFICATION_SOMMEIL:
                derniere_veille = time.monotonic()
                self._noter_sommeil(self.llm.endormi())
            cur = self._en_cours
            if arret_global(self.base):
                for v in (self._appoint, *self._voies_ext):
                    v.annulation.lever()
            for voie, annul in self._travaux():
                if voie is not None and voie["fil"] and self.base.lire_etat(f"interrompre:{voie['fil']}"):
                    annul.lever()       # L'utilisateur arrête ce fil (depuis une application, par ex. Forge)
            if cur is not None:
                if arret_global(self.base):
                    self._annulation.lever()
                elif cur["priorite"] > 1:
                    prets = self._executables()
                    if prets and prets[0]["priorite"] < cur["priorite"]:
                        self._annulation.lever()
            if (aide := self._appoint.en_cours) is not None and any(
                    r["priorite"] < aide["priorite"] and self._gene(r, aide) for r in self._executables()):
                self._appoint.annulation.lever()       # l'utilisateur parle à cet agent, ou dans cette conversation
            if time.monotonic() - derniere_garde > VERIFICATION_GARDES:
                derniere_garde = time.monotonic()
                try:
                    self.equipe.verifier_gardes()
                    if self.routines is not None and not arret_global(self.base):
                        self.routines.verifier_echeances()
                except Exception as e:  # noqa: BLE001
                    self.signaler("erreur", {"type": "gardes", "agent": None, "erreur": str(e), "definitif": False})

    def _boucle_rappels(self) -> None:
        """Les rappels sonnent à la seconde. Hors de la vigie, qui attend parfois un compte mail ou GitHub. « Tout arrêter » ne
        les retient pas : prévenir l'utilisateur n'est pas le travail d'un agent, et une tâche créée attend alors dans la file."""
        while not self._stop.wait(1.0):
            try:
                if self.routines is not None:
                    self.routines.rappels.tic()
            except Exception as e:  # noqa: BLE001 — un rappel fautif ne doit pas faire taire les suivants
                self.signaler("erreur", {"type": "rappels", "agent": None, "erreur": str(e), "definitif": False})

    def _noter_sommeil(self, endormi: bool) -> None:
        if endormi and not self.sommeil:
            # Le sommeil a vidé le cache : plus aucune conversation n'est chaude.
            self.chauds.clear()
            self.moteur.oublier_slots()
        elif not endormi and self.sommeil:
            self.rechauffer_frequentes()        # le modèle vient de se réveiller : il a de nouveau tout à relire
        self.sommeil = endormi

    def _deja_chaude(self, agent: str, fil: str) -> bool:
        """Encore dans sa place du modèle (ni sommeil ni redémarrage depuis) : la relire d'avance ne sert à rien, et
        coûterait même une relecture complète (ce modèle, en partie récurrent, ne sait pas repartir d'un début)."""
        return self.moteur.cle(agent, fil) in self.chauds or self.moteur.en_slot(agent, fil)

    def conversations_frequentes(self, n: int) -> list[tuple[str, str]]:
        """Les n conversations où les agents ont le plus travaillé ces derniers jours (par le modèle local), encore ouvertes."""
        from datetime import datetime, timedelta
        depuis = (datetime.now().astimezone() - timedelta(days=FREQUENTES_JOURS)).isoformat(timespec="seconds")
        agents = set(self.equipe.agents())
        claude = getattr(self.moteur, "claude", None)
        out = []
        for r in self.base.tous("SELECT agent, fil, COUNT(*) n, MAX(cree_le) d FROM mesures WHERE type='tour' AND cree_le>? "
                                "GROUP BY agent, fil ORDER BY n DESC, d DESC LIMIT 30", (depuis,)):
            if r["agent"] not in agents or not r["fil"] or not self.equipe.peut_travailler(r["fil"]):
                continue
            if claude is not None and claude.modele(r["fil"]) != "local":
                continue          # conversation confiée à Claude ou à une IA externe : rien à relire ici
            out.append((r["agent"], r["fil"]))
            if len(out) >= n:
                break
        return out

    def _present(self) -> bool:
        """L'utilisateur a écrit il y a peu."""
        from datetime import datetime, timedelta
        depuis = (datetime.now().astimezone() - timedelta(hours=PRESENCE_HEURES)).isoformat(timespec="seconds")
        return self.base.un("SELECT 1 FROM journal WHERE auteur='utilisateur' AND type='message' AND cree_le>? LIMIT 1",
                            (depuis,)) is not None

    def rechauffer_frequentes(self) -> list[tuple[str, str]]:
        """Après un redémarrage (de Guilde ou du modèle) ou un réveil du modèle : les conversations les plus utilisées
        sont relues d'avance (priorité 6 : seulement quand rien d'autre n'attend, coupé dès qu'un message arrive).
        Une par place de travail des agents ; le premier message de l'utilisateur ne relit plus que ce qui est nouveau."""
        if not self._present():
            return []            # L'utilisateur n'est pas là (nuit, absence) : le modèle se rendormira, inutile de relire
        try:
            choisies = [(a, f) for a, f in self.conversations_frequentes(self.moteur.places_agents())
                        if not self._deja_chaude(a, f)]
        except Exception as e:  # noqa: BLE001 — une erreur ici ne doit jamais empêcher le travail
            self.signaler("erreur", {"type": "rechauffage", "agent": None, "erreur": str(e), "definitif": False})
            return []
        for agent, fil in choisies:
            self.equipe.enfiler("rechauffage", agent, fil, charge={"frequente": True})
        if choisies:
            self.signaler("rechauffage_prevu", {"conversations": [f"{a}|{f}" for a, f in choisies]})
        return choisies

    def _reveiller_si_besoin(self, type_: str, agent: str | None, fil: str | None) -> None:
        """Si le modèle local dort, la première requête le réveille (~6 s, plus la relecture du contexte) : on le dit."""
        if not self.llm.endormi():
            self._noter_sommeil(False)
            return
        self._noter_sommeil(True)
        self.signaler("reveil", {"agent": agent, "fil": fil, "type": type_})
        if fil and type_ in ("message", "tour"):
            self._diffuser(fil, "reveil", f"agent:{agent}", "")
        self.sommeil = False      # la requête qui suit le réveille
        if type_ != "rechauffage":
            self.rechauffer_frequentes()   # les autres conversations fréquentes seront relues après ce travail

    def _relais(self, prets: list | None = None):
        if getattr(self.moteur, "claude", None) is None:
            return None
        for r in prets if prets is not None else self._executables():
            if r["type"] in ("message", "tour") and r["fil"] and self.moteur.claude.sans_local(r["fil"]):
                return r
        return None

    def _lancer_secours(self) -> None:
        """Notre moteur est en panne et l'utilisateur a choisi un autre modèle de ce PC pour ce cas : il démarre (secours.py)."""
        secours = getattr(getattr(self.moteur, "claude", None), "secours", None)
        if secours is None or getattr(self, "mode", None) is None or not (ident := secours.a_lancer()):
            return
        try:
            self.mode.basculer(f"modele:{ident}", self, qui="modèle de secours", action=self.ia.action_changer(ident))
            self.equipe.prevenir(f"Message de {PRODUIT} : le modèle de ce PC est en panne. {secours.nom()} démarre à sa place.")
        except ValueError as e:
            self.signaler("erreur", {"type": "secours", "agent": None, "erreur": str(e), "definitif": False})

    def _pause(self) -> None:
        self.etat = "pause"
        self.pause_vue = True
        self.signaler("pause", {"message": "en pause, le modèle local ne répond pas"})
        i = 0
        while not self._stop.is_set():
            self.relance.clear()
            if not self._stop.is_set():
                self.relance.wait(self.attente_pause[min(i, len(self.attente_pause) - 1)])
            i += 1
            if self.llm.sante():
                break
            self._lancer_secours()
            if self._relais() is not None:
                return             # Claude peut avancer ces conversations ; la pause reprendra après
        if self._stop.is_set():
            return
        self.etat = "actif"
        self.chauds.clear()      # le modèle a sans doute redémarré : son cache est vide
        self.moteur.oublier_slots()
        self.signaler("reprise", {"message": "le modèle local répond de nouveau"})
        # Réchauffer d'abord les agents qui ont du travail en attente, puis les conversations les plus utilisées.
        for r in self.base.tous("SELECT DISTINCT agent, fil FROM file WHERE etat='attente' AND type IN ('message','tour')"):
            self.equipe.enfiler("rechauffage", r["agent"], r["fil"])
        self.rechauffer_frequentes()

    def _executer(self, row: dict) -> None:
        self.base.x("UPDATE file SET etat='en_cours', essais=essais+1, maj_le=? WHERE id=?", (maintenant(), row["id"]))
        with self._cond:
            self._en_cours = row
            self._cond.notify_all()          # la deuxième voie locale peut maintenant aider
        charge = json.loads(row["charge"] or "{}")
        try:
            resultat = self._lancer(row, charge)
            self._terminer(row["id"], "fini", resultat)
        except Annule:
            with self._arret_fil:
                voulu = row["fil"] and self.base.lire_etat(f"interrompre:{row['fil']}")
            if voulu:
                # Arrêté par l'utilisateur pour ce fil seulement : rien ne reprend.
                self._terminer(row["id"], "annule", {"erreur": "arrêté par l'utilisateur"})
                self.base.ecrire_etat(f"interrompre:{row['fil']}", None)
                if row["agent"]:
                    self.moteur.clore_interrompu(row["agent"], row["fil"])
            else:
                self.base.x("UPDATE file SET etat='attente', maj_le=? WHERE id=?", (maintenant(), row["id"]))
            self.signaler("coupe", {"type": row["type"], "agent": row["agent"], "fil": row["fil"]})
        except ServeurIndisponible:
            self.base.x("UPDATE file SET etat='attente', maj_le=? WHERE id=?", (maintenant(), row["id"]))
            if self._voie_ici:
                self._stop.wait(1)            # le service en ligne ne répond pas : ne pas le harceler
        except Exception as e:  # noqa: BLE001 — une erreur ne doit jamais arrêter la file
            definitif = row["essais"] + 1 >= 3
            erreur = {"erreur": f"{type(e).__name__}: {e}"}
            if definitif:
                self._terminer(row["id"], "echec", erreur)
                if row["type"] in ("message", "tour") and row["agent"]:
                    # Le tour raté est clos ; la tâche est bloquée ou l'utilisateur est prévenu dans le fil.
                    self.base.x("UPDATE tours SET etat='echec', fin=? WHERE agent=? AND fil=? AND etat='en_cours'",
                                (maintenant(), row["agent"], row["fil"]))
                    self.equipe.echec(row["agent"], row["fil"], erreur["erreur"])
                    if row["fil"]:
                        self._diffuser(row["fil"], "rien", f"agent:{row['agent']}", "")      # sa bulle « en train de travailler » s'efface
                if row["type"] == "routine" and self.routines is not None:
                    self.routines._noter(charge.get("nom", "?"), charge.get("declenche_le", maintenant()), "echec",
                                         erreur["erreur"])
                if row["type"] == "consolidation" and self.routines is not None:
                    self.routines.alerter_consolidation(
                        "consolidation", row["cree_le"],
                        f"la consolidation de nuit a échoué trois fois ({erreur['erreur'][:300]}). La mémoire n'a "
                        "pas été rangée ; rien n'est perdu. Tu peux la relancer depuis Routines.")
            else:
                self.base.x("UPDATE file SET etat='attente', resultat=?, maj_le=? WHERE id=?",
                            (json.dumps(erreur, ensure_ascii=False), maintenant(), row["id"]))
            self.signaler("erreur", {"type": row["type"], "agent": row["agent"], "erreur": erreur["erreur"],
                                     "trace": traceback.format_exc(limit=3), "definitif": definitif})
            if not definitif:
                self._stop.wait(2)
        finally:
            with self._cond:
                self._en_cours = None
                self._cond.notify_all()

    def _apres_tour(self, agent: str, fil: str) -> None:
        self.chauds.add(self.moteur.cle(agent, fil))
        if self.moteur.besoin_compactage(agent, fil):
            self.equipe.enfiler("compactage", agent, fil)

    def _lancer(self, row: dict, charge: dict):
        type_, agent, fil = row["type"], row["agent"], row["fil"]
        if type_ != "tour" or self.equipe.peut_travailler(fil):
            self._reveiller_si_besoin(type_, agent, fil)
        if type_ in ("message", "tour") and (self.moteur.cle(agent, fil) not in self.chauds
                                             or not self.moteur.en_slot(agent, fil)):
            self.signaler("froid", {"agent": agent, "fil": fil, "apres_pause": self.pause_vue})
        if type_ == "message":
            res = self.moteur.traiter_message(agent, charge["texte"], row["id"], sur_texte=self._sorties.get(row["id"]),
                                              annulation=self._annulation)
            self._apres_tour(agent, fil)
            return {"texte": res.texte, "tour": res.tour, "appels": res.appels}
        if type_ == "tour":
            if not self.equipe.peut_travailler(fil):
                return {"ignore": "tâche fermée ou bloquée"}
            qui = f"agent:{agent}"
            histo = len(self.equipe.historique(int(fil.split(":")[1]))) if fil.startswith("tache:") else 0
            self._diffuser(fil, "debut", qui, "")
            res = self.moteur.tour(agent, fil, sur_texte=lambda t: self._diffuser(fil, "texte", qui, t),
                                   annulation=self._annulation)
            if res is None:
                self._diffuser(fil, "rien", qui, "")
                if row["essais"] > 0:
                    # Nouvel essai après un tour qui a planté : rien de neuf à lire, mais la tâche ne doit
                    # pas rester en plan. Le suivi relance le responsable (au plus RELANCES fois).
                    self.equipe.suivre_tache(agent, fil, histo)
                return {"rien": True}
            if not res.texte:
                self._diffuser(fil, "rien", qui, "")
            self._apres_tour(agent, fil)
            # Mentionner un collègue dans le fil d'une tâche, c'est lui poser une question : il faut en avoir le droit,
            # et la marque « contenu externe » du tour suit.
            parle = fil.startswith("tache:") and "ecrire_a" in self.moteur.outils.noms_outils(agent, fil)
            tour = self.base.un("SELECT externe FROM tours WHERE id=?", (res.tour,)) if parle else None
            self.equipe.suivre_tache(agent, fil, histo, res.texte if parle else "", bool(tour and tour["externe"]))
            return {"texte": res.texte, "tour": res.tour, "appels": res.appels}
        if type_ == "routine":
            if self.routines is None:
                raise RuntimeError("routines non branchées")
            r = self.routines.executer(charge, self.moteur, self._annulation)
            self._apres_tour(agent, fil)
            return r
        if type_ == "importation":
            if self.importation is None:
                raise RuntimeError("import non branché")
            r = self.importation.avancer(charge["import"], self.llm, self._annulation)
            n = len(self.importation.en_attente())
            self.equipe.prevenir(f"Message de {PRODUIT} : import {charge.get('origine', '')} terminé ({r['morceaux']} morceaux lus). "
                                f"{n} fait(s) sur toi attendent ta validation dans « À décider ».")
            return r
        if type_ == "compactage":
            self.signaler("compactage", {"agent": agent, "fil": fil})
            r = self.moteur.compacter(agent, fil, self._annulation)
            self.signaler("compactage_fini", {"agent": agent, "fil": fil, **{k: v for k, v in r.items() if k != "resume"}})
            if r.get("fait"):
                self.chauds.discard(self.moteur.cle(agent, fil))
                self.equipe.enfiler("rechauffage", agent, fil)
            return r
        if type_ == "rechauffage":
            if charge.get("frequente") and self._deja_chaude(agent, fil):
                return {"deja_chaude": True}     # elle a servi entre-temps (le message de l'utilisateur l'a réveillée)
            self.signaler("rechauffage", {"agent": agent, "fil": fil})
            r = self.moteur.rechauffer(agent, fil, self._annulation)
            self.chauds.add(self.moteur.cle(agent, fil))
            return r
        if type_ == "consolidation":
            if self.consolider is None:
                raise RuntimeError("consolidation non branchée")
            r = self.consolider(self.moteur, annulation=self._annulation)
            for a in r.get("agents", []):
                self.chauds = {c for c in self.chauds if not c.startswith(f"{a}|")}
                self.equipe.enfiler("rechauffage", a, f"prive:{a}")
            return r
        raise ValueError(f"type de tâche inconnu : {type_}")

    def _terminer(self, id_: int, etat: str, resultat) -> None:
        self.base.x("UPDATE file SET etat=?, resultat=?, maj_le=? WHERE id=?",
                    (etat, json.dumps(resultat, ensure_ascii=False), maintenant(), id_))
        self._sorties.pop(id_, None)
