"""La réserve : ce que le modèle local a déjà lu, gardé sur le disque pour ne pas le relire.

Avant son premier mot, un agent fait lire au modèle son socle (outils, règles, fiche, mémoire), puis la conversation : des
dizaines de secondes sur un PC courant. llama-server garde bien ce travail dans ses places, mais il le perd dès qu'un
autre agent prend la place, et tout disparaît quand il s'endort ou redémarre. Son propre cache ne convient pas à une
équipe : il range la conversation quittée après avoir cherché dedans, et retire celle dont il s'inspire.

La réserve enregistre l'état d'une place dans un fichier (--slot-save-path), et le recharge en une fraction de seconde :
- le socle de chaque agent, une fois pour toutes (jusqu'à ce que sa fiche, ses outils ou sa mémoire changent) ;
- chaque conversation, quand une autre prend sa place ou quand le modèle n'a plus rien à faire.

Un état n'est rechargé que si la conversation commence exactement par ce qu'il contient (empreinte de chaque message).
Au moindre doute ou au moindre échec, le modèle relit, comme avant. Ces fichiers contiennent les conversations : ils
restent dans les données de Guilde, lisibles par l'utilisateur seul, hors de git et des sauvegardes.
"""

import hashlib
import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from .fichiers import ecrire_atomique
from .llm import Annule, ErreurModele

DOSSIER = "reserve"
INDEX = "index.json"
PLAFOND = 6 * 1000 ** 3          # octets au plus, tous états compris
PART_DU_LIBRE = 0.25             # et jamais plus du quart de ce que le disque peut donner
LIBRE_MINIMUM = 2 * 1000 ** 3    # en dessous, on n'écrit plus rien
OUBLI_JOURS = 14
# En nombre aussi : chaque état pèse 300 à 450 Mo (mesuré le 27 décembre : 17 états, 5,6 Go, dont 16 socles pour 9
# agents). Un seul socle par agent (l'ancien ne resservira plus : sa fiche ou ses outils ont changé), et les
# conversations les plus récentes seulement.
MAX_ETATS = 12
MAX_CONVERSATIONS = 4
UTILE = 800                      # tokens lus au-delà du socle : en dessous, relire coûte moins que ranger
REPONSE = 4000                   # place à laisser à la réponse


def empreintes(messages: list[dict], outils: list | None, gabarit: dict | None) -> list[str]:
    """Une empreinte par message, chacune couvrant tout ce qui précède. La première couvre le socle : consigne système,
    outils et réglages du gabarit (la réflexion change parfois le début du texte)."""
    tete = messages[0] if messages and messages[0].get("role") == "system" else None
    h = hashlib.sha256(json.dumps([tete, outils or [], gabarit or {}], ensure_ascii=False, sort_keys=True).encode())
    out = [h.hexdigest()]
    for m in messages[1 if tete else 0:]:
        h.update(json.dumps(m, ensure_ascii=False, sort_keys=True).encode())
        out.append(h.hexdigest())
    return out


@dataclass
class Place:
    """Ce que contient une place du modèle."""
    cle: str                                         # agent|fil
    suite: list[str] = field(default_factory=list)   # empreintes de ce qui est lu
    jetons: int = 0
    socle: int = 0                                   # tokens du socle
    sale: bool = False                               # a avancé depuis le dernier rangement
    vu: float = 0.0


class Reserve:
    def __init__(self, dossier: Path, llm):
        self.dossier, self.llm = dossier, llm
        self.places: dict[int, Place] = {}
        self._refus = False                  # ce serveur ne sait pas ranger (pas lancé par Guilde, version ancienne)
        self._index: dict[str, dict] | None = None
        self._essayes: set[str] = set()

    # --- ce qui se passe avant et après chaque lecture ---------------------------------------

    def active(self) -> bool:
        return not self._refus and bool(getattr(self.llm, "reserve_possible", False)) and not self.llm.compatible()

    def preparer(self, slot: int, cle: str, messages: list, outils: list | None, reglage: str, annulation=None,
                 prises: set[int] = frozenset()) -> str:
        """Met dans cette place le meilleur point de départ pour cette conversation. Rend ce qui a été fait (journal, tests).
        prises : les places où une réponse s'écrit en ce moment, à ne pas toucher."""
        if not self.active():
            return "inactive"
        suite = empreintes(messages, outils, self.llm._gabarit(reglage))
        ici = self.places.get(slot)
        if ici is not None and ici.cle == cle and self._continue(ici.suite, suite):
            self._faire_place(slot, messages, prises)
            return "chaude"
        if ici is not None and ici.cle != cle:
            self._ranger(slot)
        self._faire_place(slot, messages, prises)
        self.places.pop(slot, None)
        try:
            nom = self._nom("conversation", cle)
            garde = self._lire_index().get(nom)
            if garde and suite[:len(garde["suite"])] == garde["suite"]:
                if self._reprendre(slot, nom):
                    self.places[slot] = Place(cle, garde["suite"], garde["jetons"], garde.get("socle", 0), False, time.time())
                    return "conversation"
            elif garde:
                self._retirer(nom)           # la conversation a été résumée ou corrigée : cet état ne resservira pas
            nom = self._nom("socle", suite[0])
            garde = self._lire_index().get(nom)
            if garde and self._reprendre(slot, nom):
                self.places[slot] = Place(cle, suite[:1], garde["jetons"], garde["jetons"], False, time.time())
                return "socle"
            self._essayes.add(nom)           # disque plein, socle trop court… : la lecture d'avance n'insiste pas
            jetons = self.llm.jetons_du_socle(messages, outils, reglage)
            if len(jetons) < UTILE:
                return "rien"
            try:
                self.llm.lire(jetons, slot, annulation)
            except Annule:
                self._essayes.discard(nom)
                raise
            self.places[slot] = Place(cle, suite[:1], len(jetons), len(jetons), False, time.time())
            self._garder(slot, nom, {"genre": "socle", "suite": suite[:1], "jetons": len(jetons), "agent": cle.partition("|")[0]})
            return "socle lu"
        except ErreurModele:
            return "rien"

    def a_preparer(self, tete: list, outils: list | None, reglage: str) -> bool:
        """Ce socle n'a jamais été lu. Ne le dit qu'une fois : ce qui ne peut pas être rangé n'est pas retenté sans fin."""
        nom = self._nom("socle", empreintes(tete, outils, self.llm._gabarit(reglage))[0])
        if nom in self._lire_index() or nom in self._essayes:
            return False
        self._essayes.add(nom)
        return True

    def noter(self, slot: int, cle: str, messages: list, outils: list | None, reglage: str, jetons: int) -> None:
        """Après une réponse (ou une lecture d'avance) : ce que la place contient maintenant."""
        if not self.active():
            return
        avant = self.places.get(slot)
        socle = avant.socle if avant is not None and avant.cle == cle else 0
        self.places[slot] = Place(cle, empreintes(messages, outils, self.llm._gabarit(reglage)), jetons, socle, True, time.time())

    @staticmethod
    def _continue(lu: list[str], voulu: list[str]) -> bool:
        """La suite voulue prolonge ce qui est lu. Un écart sur les tout derniers messages (consigne ajoutée pour un seul
        envoi) passe aussi : le serveur y a un point de reprise."""
        commun = next((i for i, (a, b) in enumerate(zip(lu, voulu)) if a != b), min(len(lu), len(voulu)))
        return commun >= 1 and commun >= len(lu) - 1

    # --- ranger ------------------------------------------------------------------------------

    def mettre_a_l_abri(self) -> int:
        """Le modèle n'a rien à faire : les conversations qui ont avancé sont rangées, avant qu'il s'endorme."""
        if not self.active() or not any(p.sale for p in self.places.values()) or self.llm.endormi():
            return 0
        return sum(self._ranger(s) for s in list(self.places))

    def _ranger(self, slot: int) -> bool:
        p = self.places.get(slot)
        if p is None or not p.sale or p.jetons - p.socle < UTILE:
            return False
        p.sale = False
        try:
            return self._garder(slot, self._nom("conversation", p.cle),
                                {"genre": "conversation", "cle": p.cle, "suite": p.suite, "jetons": p.jetons, "socle": p.socle})
        except ErreurModele:
            return False

    def _faire_place(self, slot: int, messages: list, prises: set[int] = frozenset()) -> None:
        """Toutes les places se partagent le contexte du modèle. Plein, le serveur viderait lui-même la première venue :
        mieux vaut ranger la moins récente."""
        total = self.llm.contexte_du_serveur()
        if not total:
            return
        besoin = sum(len(json.dumps(m, ensure_ascii=False)) for m in messages) // 3 + REPONSE
        ici = self.places.get(slot)
        besoin = max(besoin, ici.jetons + REPONSE if ici else 0)
        autres = sorted((s for s in self.places if s != slot), key=lambda s: self.places[s].vu)
        occupe = sum(self.places[s].jetons for s in autres)
        autres = [s for s in autres if s not in prises]
        while autres and occupe + besoin > total * 0.9:
            s = autres.pop(0)
            occupe -= self.places[s].jetons
            self._ranger(s)
            self.places.pop(s, None)
            try:
                self.llm.vider(s)
            except ErreurModele:
                return

    # --- les fichiers ------------------------------------------------------------------------

    def _nom(self, genre: str, quoi: str) -> str:
        return hashlib.sha256(f"{genre}\n{self.llm.identite()}\n{quoi}".encode()).hexdigest()[:32] + ".etat"

    def _lire_index(self) -> dict[str, dict]:
        if self._index is None:
            try:
                d = json.loads((self.dossier / INDEX).read_text(encoding="utf-8"))
                self._index = {k: v for k, v in d.items() if (self.dossier / k).exists()}
            except (OSError, ValueError, AttributeError):
                self._index = {}
        return self._index

    def _ecrire_index(self) -> None:
        ecrire_atomique(self.dossier / INDEX, json.dumps(self._index or {}, ensure_ascii=False))

    def _reprendre(self, slot: int, nom: str) -> bool:
        try:
            self.llm.reprendre(slot, nom)
        except ErreurModele:
            self._retirer(nom)               # autre réglage du moteur, fichier abîmé : il sera refait
            return False
        self._lire_index()[nom]["vu"] = time.time()
        self._ecrire_index()
        return True

    def deja_lu(self, slot: int, cle: str) -> int:
        """Tokens que cette place contient déjà pour cette conversation (repris de la réserve) : une lecture d'avance
        repart de là. Relire moins que ce qu'elle contient ferait tout relire à ce modèle en partie récurrent."""
        p = self.places.get(slot)
        return p.jetons if p is not None and p.cle == cle else 0

    def _garder(self, slot: int, nom: str, infos: dict) -> bool:
        if not self._menage(self._lire_index().get(nom, {}).get("octets") or 400_000_000, sauf=nom, genre=infos["genre"]):
            return False
        try:
            self.llm.garder(slot, nom)
        except ErreurModele:
            self._refus = True
            return False
        try:
            f = self.dossier / nom
            f.chmod(0o600)
            octets = f.stat().st_size
        except OSError:                      # serveur lancé autrement : il range ailleurs, hors de notre portée
            self._refus = True
            return False
        self._lire_index()[nom] = {**infos, "octets": octets, "vu": time.time()}
        self._ecrire_index()
        if infos["genre"] == "socle" and infos.get("agent"):
            for vieux in [n for n, x in self._lire_index().items()
                          if n != nom and x["genre"] == "socle" and x.get("agent") == infos["agent"]]:
                self._retirer(vieux)         # son ancien socle : il ne resservira plus
        return True

    def _menage(self, venir: int, sauf: str = "", genre: str = "") -> bool:
        """Fait de la place pour un nouvel état ; faux s'il n'y en a pas. Les socles partent en dernier."""
        index = self._lire_index()
        # En nombre : les plus anciens partent (pour une conversation, d'abord les conversations).
        autres = lambda g=None: sorted((n for n in index if n != sauf and (g is None or index[n]["genre"] == g)),
                                       key=lambda n: index[n]["vu"])
        while genre == "conversation" and len(autres("conversation")) >= MAX_CONVERSATIONS:
            self._retirer(autres("conversation")[0])
        while len(autres()) >= MAX_ETATS:
            self._retirer(autres()[0])
        connus = set(index) | {INDEX, sauf}
        for f in self.dossier.glob("*.etat"):
            if f.name not in connus:
                f.unlink(missing_ok=True)    # écriture coupée en route
        for nom in [n for n, x in index.items() if time.time() - x["vu"] > OUBLI_JOURS * 86400]:
            self._retirer(nom)
        pris = sum(x["octets"] for n, x in index.items() if n != sauf)
        libre = shutil.disk_usage(self.dossier).free
        permis = min(PLAFOND, int((libre + pris) * PART_DU_LIBRE))
        for nom in sorted((n for n in index if n != sauf), key=lambda n: (index[n]["genre"] == "socle", index[n]["vu"])):
            if pris + venir <= permis:
                break
            pris -= index[nom]["octets"]
            self._retirer(nom)
        return pris + venir <= permis and shutil.disk_usage(self.dossier).free - venir > LIBRE_MINIMUM

    def _retirer(self, nom: str) -> None:
        self._lire_index().pop(nom, None)
        (self.dossier / nom).unlink(missing_ok=True)
        self._ecrire_index()

    # --- oublier -----------------------------------------------------------------------------

    def oublier_places(self) -> None:
        """Le modèle s'est endormi, a redémarré ou a changé : ses places sont vides, les fichiers restent."""
        self.places.clear()
        self._refus = False

    def oublier(self, agent: str | None = None, fil: str | None = None) -> None:
        """Une conversation, ou toutes celles d'un agent, sont effacées ou corrigées : leurs états aussi."""
        def concerne(cle: str) -> bool:
            a, _, f = cle.partition("|")
            return (agent is None or a == agent) and (fil is None or f == fil)
        for slot in [s for s, p in self.places.items() if concerne(p.cle)]:
            del self.places[slot]
        for nom in [n for n, x in self._lire_index().items() if x["genre"] == "conversation" and concerne(x["cle"])]:
            self._retirer(nom)
