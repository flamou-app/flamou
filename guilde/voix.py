"""Voix locale OmniVoice : lecture à voix haute des messages, sur le PC, sans envoyer le texte nulle part.

C'est un modèle de synthèse vocale (omnivoice.cpp, programme tts-server) lancé à part, à la première lecture, et arrêté après
un moment sans demande. Il est désactivé tant que l'utilisateur ne l'active pas. Il ne parle pas en continu : le texte est
lu phrase par phrase, et les phrases sont mises bout à bout.

L'installation (modèles Hugging Face, figés à une révision et vérifiés par SHA-256) passe par installation.py. Le programme
tts-server n'existe pas encore en téléchargement tout fait : il faut le compiler ou le fournir (docs/VOIX.md).
"""

import io
import os
import re
import wave
from pathlib import Path
from typing import Callable

from . import machine, systeme
from .base import Base
from .installation import Fichier, Manifeste
from .service_local import ServiceLocal

DEPOT = "Serveurperso/OmniVoice-GGUF"
REVISION = "361609388ae572a820d085185bbbe2a2aac4b30e"
# (taille, SHA-256) relevés sur Hugging Face le 20 décembre 2026 : (modèle de texte, codec audio).
QUANTS = {
    "Q4_K_M": ((407485216, "4836ba5affcb83c04d08b3e96b6e48ac839947ee3864188739807b68e0e159c6"),
               (252474112, "988fc32bc699bce361c44e9af8383be9811960441f293eb5ab4ec6bf6386378d")),
    "Q8_0": ((656395008, "2882d887921798aea13d45236556bdf8012842ab6f8cd2690943eead6289f298"),
             (288889600, "75204fa566a8e30984e7a1066da6557184c9fd099c8f1bc0cb5b9415edfec255")),
}
LICENCE = "Poids CC-BY-NC 4.0 (usage non commercial uniquement) ; programme MIT"
# Mentions imposées par Boson AI (codec Higgs Audio 2, fondé sur Meta Llama 3), copiées mot pour mot de
# audio_tokenizer/LICENSE du dépôt k2-fsa/OmniVoice (SHA-256 du fichier : ac933dc084d119bd20401956b90d11ae87c248b2da62622cd580d82cdf2fa049).
MENTION_HIGGS = ("Built with Higgs Materials licensed from Boson AI USA, Inc., Copyright Boson AI USA, Inc., All Rights Reserved and "
                 "Meta Llama 3 licensed under the Meta Llama 3 Community License, Copyright Meta Platforms, Inc., All Right Reserved\". "
                 "based on Meta Llama 3")
NOTICES = ("Meta Llama 3 is licensed under the Meta Llama 3 Community License, Copyright © Meta Platforms, Inc. All Rights Reserved.",
           "Boson Higgs Audio 2 is licensed under the Boson Community License, Copyright © Boson AI USA, Inc. All Rights Reserved.")
SOURCES = (f"https://huggingface.co/{DEPOT}", "https://huggingface.co/k2-fsa/OmniVoice", "https://github.com/ServeurpersoCom/omnivoice.cpp",
           "https://huggingface.co/k2-fsa/OmniVoice/blob/main/audio_tokenizer/LICENSE")
CARTE_MIO_Q8 = 1500          # de mémoire vidéo libre pour prendre la qualité Q8_0 (elle occupe environ 1 Go avec son calcul)
PHRASE_MAX = 400
TEXTE_MAX = 4000
PAUSE_S = 0.15
INACTIVITE = (30, 3600)
DEFAUTS = {"actif": False, "quant": "auto", "inactivite_s": 300, "langue": "French", "voix": ""}


def choisir_quant(cartes: list[dict]) -> tuple[str, str]:
    """La qualité qui tient sur la carte graphique, avec la raison en clair : Q8_0 (meilleure) si la carte a de la place, sinon
    Q4_K_M (environ 40 % plus petite)."""
    if not cartes:
        return "Q4_K_M", "pas de carte graphique : le processeur travaille, la version légère va plus vite"
    carte = max(cartes, key=lambda c: c.get("memoire", 0))
    libre = carte.get("vram_libre")
    if libre is not None:
        mio = int(libre) // (1 << 20)
        if mio >= CARTE_MIO_Q8:
            return "Q8_0", f"la carte graphique a {mio} Mio libres"
        return "Q4_K_M", f"la carte graphique n'a que {mio} Mio libres (un autre modèle l'occupe)"
    if carte.get("memoire", 0) >= 8 * (1 << 30):
        return "Q8_0", "carte graphique de 8 Go ou plus"
    return "Q4_K_M", "carte graphique de moins de 8 Go"


def phrases(texte: str) -> list[str]:
    """Le texte découpé en phrases à lire une à une (jamais plus de PHRASE_MAX signes par morceau)."""
    out = []
    for bloc in re.split(r"(?<=[.!?…])\s+|\n+", texte[:TEXTE_MAX]):
        bloc = bloc.strip()
        while len(bloc) > PHRASE_MAX:
            coupe = max(bloc.rfind(sep, 0, PHRASE_MAX) for sep in (", ", "; ", ": ", " "))
            coupe = coupe if coupe > 0 else PHRASE_MAX
            out.append(bloc[:coupe + 1].strip())
            bloc = bloc[coupe + 1:].strip()
        if re.search(r"\w", bloc):
            out.append(bloc)
    return out


def bout_a_bout(morceaux: list[bytes], pause_s: float = PAUSE_S) -> bytes:
    """Des fichiers WAV de même format, mis l'un après l'autre avec une courte pause."""
    sortie, parametres = io.BytesIO(), None
    with wave.open(sortie, "wb") as w:
        for m in morceaux:
            with wave.open(io.BytesIO(m), "rb") as r:
                if parametres is None:
                    parametres = r.getparams()
                    w.setparams(parametres)
                elif (r.getnchannels(), r.getsampwidth(), r.getframerate()) != parametres[:3]:
                    raise ValueError("la voix a rendu des morceaux de formats différents")
                elif w.getnframes():
                    w.writeframes(b"\0" * int(pause_s * parametres.framerate) * parametres.nchannels * parametres.sampwidth)
                w.writeframes(r.readframes(r.getnframes()))
    return sortie.getvalue()


class Voix:
    def __init__(self, base: Base, cartes: Callable[[], list[dict]] = machine.cartes, http=None):
        self.base = base
        self._cartes = cartes
        self._http = http
        self.sur_changement: Callable[[], None] = lambda: None     # le manifeste dépend de la qualité choisie
        self.service = ServiceLocal("tts-server", self._commande, lambda: self.serveur().parent, lambda: self.racine() / "tts-server.log",
                                    lambda: self.config()["inactivite_s"], demarrage_s=120)

    # --- réglages ------------------------------------------------------------------------------

    def config(self) -> dict:
        return {**DEFAUTS, **(self.base.lire_etat("voix:omnivoice", {}) or {})}

    def regler(self, **champs) -> dict:
        c = self.config()
        for cle, v in champs.items():
            if v is None:
                continue
            if cle == "actif":
                v = bool(v)
                if v and not self.pret():
                    raise ValueError("la voix OmniVoice n'est pas installée : " + (self.manque() or "installe-la d'abord"))
            elif cle == "quant" and v not in ("auto", *QUANTS):
                raise ValueError("qualité inconnue : " + ", ".join(("auto", *QUANTS)))
            elif cle == "inactivite_s":
                v = int(v)
                if not INACTIVITE[0] <= v <= INACTIVITE[1]:
                    raise ValueError(f"l'arrêt après inactivité se règle entre {INACTIVITE[0]} et {INACTIVITE[1]} secondes")
            elif cle in ("langue", "voix"):
                v = str(v).strip()[:40]
                if cle == "langue" and not v:
                    raise ValueError("la langue ne peut pas être vide")
            elif cle not in DEFAUTS:
                raise ValueError(f"réglage inconnu : {cle}")
            c[cle] = v
        if c["actif"] is False and self.service.en_marche():
            self.service.arreter()
        self.base.ecrire_etat("voix:omnivoice", c)
        self.sur_changement()
        return self.etat()

    def quant(self) -> tuple[str, str]:
        voulue = self.config()["quant"]
        if voulue != "auto":
            return voulue, "choisie par l'utilisateur"
        return choisir_quant(self._cartes())

    # --- ce qui est là -------------------------------------------------------------------------

    def racine(self) -> Path:
        return systeme.dossier_programme() / "voix"

    def serveur(self) -> Path:
        """Le programme tts-server : celui que l'utilisateur indique (GUILDE_TTS_SERVEUR), sinon celui du dossier de la voix."""
        if choisi := os.environ.get("GUILDE_TTS_SERVEUR", "").strip():
            return Path(choisi).expanduser()
        return self.racine() / "bin" / ("tts-server.exe" if systeme.WINDOWS else "tts-server")

    def _modeles(self, quant: str) -> tuple[Path, Path]:
        d = self.racine() / "modeles"
        return d / f"omnivoice-base-{quant}.gguf", d / f"omnivoice-tokenizer-{quant}.gguf"

    def installee(self) -> str | None:
        """La qualité installée (celle qu'on veut, sinon l'autre), ou None s'il manque un fichier ou le programme."""
        voulue = self.quant()[0]
        for q in (voulue, *[x for x in QUANTS if x != voulue]):
            if all(f.is_file() for f in self._modeles(q)):
                return q
        return None

    def manque(self) -> str:
        if not self.serveur().is_file():
            return ("le programme de voix (tts-server, du projet omnivoice.cpp) n'est pas sur ce PC et n'existe pas encore en "
                    f"téléchargement tout fait : il faut le compiler, puis le poser ici : {self.serveur()} avec les bibliothèques ggml à côté "
                    "(ou donner son chemin avec GUILDE_TTS_SERVEUR). Le guide est dans docs/VOIX.md.")
        return "" if self.installee() else "les modèles de la voix ne sont pas téléchargés"

    def pret(self) -> bool:
        return not self.manque()

    def disponible(self) -> bool:
        return self.config()["actif"] and self.pret()

    def etat(self) -> dict:
        quant, raison = self.quant()
        c = self.config()
        return {"actif": c["actif"], "pret": self.pret(), "manque": self.manque(), "quant": quant, "quant_raison": raison,
                "quant_installee": self.installee(), "langue": c["langue"], "voix": c["voix"], "inactivite_s": c["inactivite_s"],
                "en_marche": self.service.en_marche(), "serveur": str(self.serveur()), "licence": LICENCE,
                "mentions": [MENTION_HIGGS, *NOTICES]}

    # --- l'installation ------------------------------------------------------------------------

    def manifeste(self) -> Manifeste:
        quant = self.quant()[0]
        depot = f"https://huggingface.co/{DEPOT}/resolve/{REVISION}/"
        fichiers = tuple(Fichier(depot + nom, f"modeles/{nom}", taille, sha, libelle=libelle) for nom, (taille, sha), libelle in (
            (f"omnivoice-base-{quant}.gguf", QUANTS[quant][0], "Voix OmniVoice (texte)"),
            (f"omnivoice-tokenizer-{quant}.gguf", QUANTS[quant][1], "Voix OmniVoice (son)")))
        return Manifeste(
            id="omnivoice", nom="Voix locale OmniVoice", outils=(), licence=LICENCE,
            phrase="Lit les messages à voix haute avec une voix qui tourne sur ton PC, dans 646 langues. Désactivée tant que tu ne l'actives pas.",
            sources=SOURCES,
            mentions=("Les poids du modèle OmniVoice (équipe k2-fsa) sont sous licence CC-BY-NC 4.0 : usage non commercial uniquement. "
                      "Leur dépôt sur Hugging Face annonce Apache 2.0 ; c'est la licence la plus stricte, celle du modèle d'origine, qui est appliquée.",
                      MENTION_HIGGS, *NOTICES,
                      "Le programme tts-server (omnivoice.cpp) est sous licence MIT.",
                      "Interdit : imiter la voix de quelqu'un sans son accord, usurper une identité, tromper (règle des auteurs du modèle)."),
            plateformes=("linux", "win32"), racine=self.racine, fichiers=fichiers,
            pret_externe=self.pret, prerequis=lambda: "" if self.serveur().is_file() else self.manque())

    # --- la lecture ----------------------------------------------------------------------------

    def _commande(self, port: int) -> list[str]:
        base, codec = self._modeles(self.installee() or self.quant()[0])
        return [str(self.serveur()), "--model", str(base), "--codec", str(codec), "--host", "127.0.0.1", "--port", str(port),
                "--lang", self.config()["langue"]]

    def synthetiser(self, texte: str) -> tuple[bytes, str]:
        """Le texte lu phrase par phrase (le moteur ne sait pas parler en continu), rendu en un seul fichier WAV."""
        import httpx
        morceaux_texte = phrases(texte)
        if not morceaux_texte:
            raise ValueError("rien à lire")
        c = self.config()
        client = self._http or httpx.Client(timeout=httpx.Timeout(300.0, connect=10.0))
        try:
            audio = []
            with self.service.utiliser() as url:
                for phrase in morceaux_texte:
                    corps = {"input": phrase, "language": c["langue"], "response_format": "wav", **({"voice": c["voix"]} if c["voix"] else {})}
                    r = client.post(url + "/v1/audio/speech", json=corps)
                    if r.status_code >= 400:
                        raise ValueError(f"la voix n'a pas pu lire une phrase (HTTP {r.status_code})")
                    audio.append(r.content)
            return bout_a_bout(audio), "audio/wav"
        finally:
            if self._http is None:
                client.close()
