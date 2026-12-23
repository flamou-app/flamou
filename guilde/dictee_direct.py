"""Dictée en direct : le texte s'écrit pendant que l'utilisateur parle.

Le navigateur envoie le son du micro par petits morceaux (PCM 16 bits, 16 kHz, mono). Ici on repère les phrases (de la parole
entourée de silence) par l'énergie du son : une phrase terminée est transcrite une seule fois et son texte devient « stable »
(il ne bougera plus) ; la phrase en cours est retranscrite à chaque nouveau morceau et donne le texte « provisoire ».
Cela marche avec n'importe quel modèle de transcription qui prend un WAV et rend du texte (celui que Flamou lance elle-même
comme celui de donnees/modeles.yaml), sans horodatage et sans ffmpeg. Aucun fichier n'est écrit : tout reste en mémoire.
"""

import io
import sys
import threading
import wave
from array import array
from dataclasses import dataclass, field
from typing import Callable

TAUX = 16000                     # échantillons par seconde ; 2 octets chacun (s16le), un seul canal
TRAME = TAUX * 30 // 1000        # le son est regardé par trames de 30 ms
PAUSE_S = 0.5                    # ce silence après de la parole ferme la phrase
MARGE_S = 0.2                    # de silence gardé avant et après la parole dans ce qu'on envoie au modèle
PAROLE_MIN_S = 0.4               # moins de parole que ça : du bruit, pas de transcription
PHRASE_MAX_S = 10.0              # une phrase sans pause est coupée au creux le plus calme (le modèle se ralentit avec la durée)
SESSION_MAX_S = 180.0            # durée d'une dictée ; au-delà, elle se termine toute seule (« limite »)
INACTIF_S = 15.0                 # sans aucun message depuis ce temps, le client est considéré parti
MORCEAU_MAX = 1 << 20            # un morceau de son plus gros que 1 Mo (33 s) est refusé
PAS_MIN_S = 0.8                  # on ne retranscrit la phrase en cours qu'après ce son de plus
SEUIL_MIN = 200.0                # énergie (RMS, sur 32768) sous laquelle ce n'est jamais de la parole
SEUIL_MAX = 800.0               # et au-dessus de laquelle c'est toujours de la parole (même si le début de la dictée est parlé)


def energie(pcm: bytes) -> list[float]:
    """L'énergie (RMS) de chaque trame complète de 30 ms."""
    a = array("h")
    a.frombytes(pcm[: len(pcm) // 2 * 2])
    if sys.byteorder == "big":
        a.byteswap()
    return [(sum(x * x for x in a[i:i + TRAME]) / TRAME) ** 0.5 for i in range(0, len(a) - TRAME + 1, TRAME)]


def wav(pcm: bytes) -> bytes:
    sortie = io.BytesIO()
    with wave.open(sortie, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(TAUX)
        w.writeframes(pcm)
    return sortie.getvalue()


@dataclass
class Phrase:
    debut: int                   # numéro de trame
    fin: int = 0
    parole: int = 0              # nombre de trames de parole dedans
    silence: int = 0             # trames de silence depuis la dernière parole


class Decoupeur:
    """Reconnaît les phrases dans le son reçu. `fermees` : celles qui sont terminées ; `ouverte` : celle qui se dit en ce moment."""

    def __init__(self):
        self.energies: list[float] = []
        self.fermees: list[Phrase] = []
        self.ouverte: Phrase | None = None
        self._vu = 0                              # trames déjà passées en revue
        self._libre = 0                           # première trame qui n'est dans aucune phrase déjà fermée

    def seuil(self) -> float:
        triees = sorted(self.energies)
        plancher = triees[len(triees) // 10] if triees else 0.0     # le bruit de fond : le dixième le plus bas
        return min(SEUIL_MAX, max(SEUIL_MIN, 3 * plancher))

    def ajouter(self, energies: list[float]) -> None:
        self.energies += energies
        seuil = self.seuil()
        marge, pause = round(MARGE_S * TAUX / TRAME), round(PAUSE_S * TAUX / TRAME)
        for i in range(self._vu, len(self.energies)):
            parole = self.energies[i] > seuil
            p = self.ouverte
            if p is None:
                if parole:
                    self.ouverte = p = Phrase(max(self._libre, i - marge))
                else:
                    continue
            p.fin = i + 1
            if parole:
                p.parole, p.silence = p.parole + 1, 0
            else:
                p.silence += 1
                if p.silence >= pause:
                    self._fermer(min(p.fin, p.fin - p.silence + marge))
            if self.ouverte is not None and p.fin - p.debut >= PHRASE_MAX_S * TAUX / TRAME:
                self._couper(p)
        self._vu = len(self.energies)

    def _fermer(self, fin: int) -> None:
        p, self.ouverte = self.ouverte, None
        p.fin, self._libre = fin, fin
        if p.parole * TRAME / TAUX >= PAROLE_MIN_S:
            self.fermees.append(p)

    def _couper(self, p: Phrase) -> None:
        """Phrase trop longue : on coupe à la trame la plus calme des six dernières secondes (hors la dernière demi-seconde)."""
        a, b = max(p.debut + 1, p.fin - round(6 * TAUX / TRAME)), p.fin - round(0.5 * TAUX / TRAME)
        creux = min(range(a, b), key=lambda i: self.energies[i])
        seuil, apres = self.seuil(), self.energies[creux + 1:p.fin]
        silence = next((n for n, e in enumerate(reversed(apres)) if e > seuil), len(apres))      # la pause déjà écoulée compte pour la suite
        reste = Phrase(creux + 1, p.fin, sum(e > seuil for e in apres), silence)
        p.fin, p.parole = creux + 1, sum(e > seuil for e in self.energies[p.debut:creux + 1])
        self.ouverte = p
        self._fermer(p.fin)
        self.ouverte = reste


@dataclass
class Session:
    """Une dictée : le son reçu, ce qui est déjà validé, ce qui est provisoire. Les méthodes `ajouter` et `avancer` sont
    appelées depuis deux fils (la réception et le travail du modèle) : le verrou protège le son et le découpage."""
    transcrire: Callable[[bytes], str]
    pcm: bytearray = field(default_factory=bytearray)
    decoupeur: Decoupeur = field(default_factory=Decoupeur)
    stable: list[str] = field(default_factory=list)
    provisoire: str = ""
    couvert: int = 0                              # octets de son que le texte rendu reflète (le retard, c'est ce qui reste après)
    nouveau: int = 0                              # octets arrivés depuis la dernière phrase en cours transcrite
    _essai: tuple[int, int] = (0, 0)              # (début, fin en octets) de la dernière transcription provisoire
    _verrou: threading.Lock = field(default_factory=threading.Lock)
    _reste: bytes = b""

    def duree(self) -> float:
        return len(self.pcm) / (2 * TAUX)

    def ajouter(self, morceau: bytes) -> None:
        with self._verrou:
            morceau, self._reste = self._reste + morceau, b""
            if len(morceau) % 2:
                morceau, self._reste = morceau[:-1], morceau[-1:]
            self.pcm += morceau
            self.nouveau += len(morceau)
            # Les trames incomplètes attendent le prochain morceau : on ne compte que les trames entières.
            entieres = len(self.pcm) // 2 // TRAME - len(self.decoupeur.energies)
            if entieres > 0:
                d = len(self.decoupeur.energies) * TRAME * 2
                self.decoupeur.ajouter(energie(bytes(self.pcm[d:d + entieres * TRAME * 2])))

    def a_faire(self) -> bool:
        with self._verrou:
            return bool(self.decoupeur.fermees) or (self.decoupeur.ouverte is not None and self.nouveau >= PAS_MIN_S * TAUX * 2)

    def avancer(self, fin: bool = False) -> bool:
        """Transcrit ce qui attend. Rend vrai si le texte (stable ou provisoire) a changé. `fin` : l'utilisateur a arrêté, la
        phrase en cours est fermée et transcrite aussi. Appelé dans un fil à part : la transcription prend un moment."""
        avant = (tuple(self.stable), self.provisoire)
        vu = len(self.pcm)
        with self._verrou:
            if fin and self.decoupeur.ouverte is not None:
                p = self.decoupeur.ouverte
                if p.parole * TRAME / TAUX >= PAROLE_MIN_S:
                    self.decoupeur.fermees.append(p)
                self.decoupeur.ouverte = None
        while True:
            with self._verrou:
                if not self.decoupeur.fermees:
                    break
                p = self.decoupeur.fermees.pop(0)
                son = bytes(self.pcm[p.debut * TRAME * 2:p.fin * TRAME * 2])
                e_debut, e_fin = self._essai
                # Le provisoire déjà calculé sert tel quel s'il couvre toute la phrase et rien après elle : au-delà de sa fin, il n'y a
                # que le silence de la pause (la phrase se ferme dès que la pause atteint PAUSE_S), jamais le début de la suivante.
                deja = e_debut == p.debut * TRAME * 2 and -(MARGE_S + 0.1) * TAUX * 2 <= e_fin - p.fin * TRAME * 2 <= (PAUSE_S - MARGE_S - 0.05) * TAUX * 2
            texte = self.provisoire if deja else self.transcrire(wav(son))
            if texte:
                self.stable.append(texte)
            self.provisoire, self._essai = "", (0, 0)
        son = None
        with self._verrou:
            p = self.decoupeur.ouverte
            if p is None:
                self.provisoire, self.couvert = "", vu
            elif p.parole * TRAME / TAUX >= PAROLE_MIN_S and self.nouveau >= PAS_MIN_S * TAUX * 2:
                debut, fin = p.debut * TRAME * 2, len(self.pcm) // 2 // TRAME * TRAME * 2
                son, self.nouveau = bytes(self.pcm[debut:fin]), 0
        if son is not None:
            self.provisoire, self._essai = self.transcrire(wav(son)), (debut, fin)
            self.couvert = fin
        return avant != (tuple(self.stable), self.provisoire)

    def couvert_s(self) -> float:
        return self.couvert / (2 * TAUX)

    def texte(self) -> str:
        return " ".join(self.stable)
