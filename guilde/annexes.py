"""Petits modèles annexes, sur le processeur, lancés à part (Guilde ne lance jamais llama-server).

Réglages : donnees/modeles.yaml. Chaque modèle a une adresse compatible OpenAI et, s'il est fourni comme
service utilisateur systemd, Guilde le démarre tout seul quand il en a besoin.

- embeddings    : recherche par le sens dans les souvenirs (POST /v1/embeddings) ;
- transcription : dictée (POST /v1/audio/transcriptions, ex. whisper) ;
- synthese      : lecture à voix haute (POST /v1/audio/speech).

Sans ces modèles, tout marche quand même : recherche par mots-clés, et lecture à voix haute par la voix
du téléphone (dans l'interface).
"""

import threading
import time
from pathlib import Path

import httpx
import yaml

from . import systeme
from .llm import bref
from .produit import PRODUIT
from .fichiers import ecrire_atomique

EXEMPLE = f"""\
# Petits modèles annexes, sur le processeur, lancés à part sur ce PC.
# {PRODUIT} démarre le service tout seul s'il dort. Décommente une ligne quand le modèle est installé.
# embeddings: {{url: "http://127.0.0.1:8093", modele: "embeddings", service: "embeddings",
#              instruction: "Given a search query, retrieve relevant personal notes that answer the query"}}
# transcription: {{url: "http://127.0.0.1:8094", modele: "whisper", service: "transcription", langue: "fr",
#                 vocabulaire: "Impression 3D en PETG ou en PLA : la buse, le plateau, le filament. Forge, {PRODUIT}."}}
# synthese: {{url: "http://127.0.0.1:8095", modele: "voix", voix: "fr", service: "synthese", format: "mp3"}}
"""


class Annexes:
    def __init__(self, donnees: Path):
        self.fichier = donnees / "modeles.yaml"
        self._sante: dict[str, tuple[bool, float]] = {}
        self._demarrages: set[str] = set()
        self.voix = None            # voix.Voix : la voix locale que Flamou lance elle-même (désactivée tant qu'on ne l'active pas)
        self.geres: dict[str, object] = {}      # « embeddings » (sens.Embeddings), « transcription » (sens.Dictee) : lancés par Flamou

    def creer_exemple(self) -> None:
        if not self.fichier.exists():
            ecrire_atomique(self.fichier, EXEMPLE)

    def _ligne(self, nom: str) -> dict | None:
        if not self.fichier.exists():
            return None
        c = (yaml.safe_load(self.fichier.read_text(encoding="utf-8")) or {}).get(nom)
        return c if c and c.get("url") else None

    def _gere(self, nom: str):
        """Le modèle que Flamou lance elle-même, s'il est installé et actif et que modeles.yaml n'en branche pas un à la main."""
        g = self.geres.get(nom)
        return g if g is not None and self._ligne(nom) is None and g.disponible() else None

    def config(self, nom: str) -> dict | None:
        if (g := self._gere(nom)) is not None:
            return g.config_annexe() if hasattr(g, "config_annexe") else {"url": g.service.url(), "gere": True}
        return self._ligne(nom)

    def disponibles(self) -> dict:
        return {n: self.config(n) is not None or (n == "synthese" and self.voix is not None and self.voix.disponible())
                for n in ("embeddings", "transcription", "synthese")}

    # --- santé et démarrage ---------------------------------------------------------

    def en_ligne(self, nom: str, cache: float = 30.0) -> bool:
        """Répond-il maintenant ? (sans le démarrer ; résultat gardé 30 s pour ne pas ralentir les tours)."""
        if (g := self._gere(nom)) is not None:
            return g.service.en_marche()
        c = self.config(nom)
        if c is None:
            return False
        ok, quand = self._sante.get(nom, (False, 0.0))
        if time.monotonic() - quand < cache:
            return ok
        try:
            ok = httpx.get(f"{c['url'].rstrip('/')}/health", timeout=bref(c['url'])).status_code == 200
        except httpx.HTTPError:
            ok = False
        self._sante[nom] = (ok, time.monotonic())
        return ok

    def demarrer_en_fond(self, nom: str) -> None:
        """Réveille le service sans attendre (il servira à la prochaine demande)."""
        c = self.config(nom)
        if c is None or not (c.get("service") or c.get("gere")) or nom in self._demarrages:
            return
        self._demarrages.add(nom)

        def go():
            try:
                if (g := self._gere(nom)) is not None:
                    g.service.assurer()
                else:
                    self.assurer(nom)
            except ValueError:
                pass
            finally:
                self._demarrages.discard(nom)
        threading.Thread(target=go, daemon=True).start()

    def assurer(self, nom: str) -> dict:
        """Le modèle répond, quitte à démarrer son service et à attendre qu'il soit prêt."""
        c = self.config(nom)
        if c is None:
            raise ValueError(f"le modèle « {nom} » n'est pas branché (à régler dans donnees/modeles.yaml)")
        if self.en_ligne(nom, cache=0):
            return c
        if not c.get("service"):
            raise ValueError(f"le modèle « {nom} » ne répond pas")
        systeme.demarrer_service_utilisateur(str(c["service"]))
        fin = time.monotonic() + float(c.get("demarrage_s", 120))
        while time.monotonic() < fin:
            if self.en_ligne(nom, cache=0):
                return c
            time.sleep(2)
        raise ValueError(f"le modèle « {nom} » ({c['service']}) n'a pas démarré à temps")

    # --- appels -------------------------------------------------------------------------

    def embeddings(self, textes: list[str]) -> list[list[float]]:
        if (g := self._gere("embeddings")) is not None:
            return g.vecteurs(textes)
        c = self.assurer("embeddings")
        r = httpx.post(f"{c['url'].rstrip('/')}/v1/embeddings", timeout=120,
                       json={"model": c.get("modele", "embeddings"), "input": textes})
        if r.status_code >= 400:
            raise ValueError(f"embeddings : HTTP {r.status_code}")
        return [x["embedding"] for x in sorted(r.json()["data"], key=lambda x: x["index"])]

    def question(self, texte: str) -> str:
        """La question telle que le modèle d'embeddings l'attend. Qwen3-Embedding veut une instruction devant la
        question seule (pas devant les souvenirs) : sans elle, des souvenirs sans rapport dépassent le seuil."""
        c = self.config("embeddings") or {}
        return f"Instruct: {c['instruction']}\nQuery: {texte}" if c.get("instruction") else texte

    def transcrire(self, audio: bytes, type_mime: str = "audio/webm") -> str:
        if (g := self._gere("transcription")) is not None:
            return g.transcrire(audio, type_mime)
        c = self.assurer("transcription")
        ext = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/wav": "wav", "audio/mpeg": "mp3"}.get(
            type_mime.split(";")[0], "webm")
        r = httpx.post(f"{c['url'].rstrip('/')}/v1/audio/transcriptions", timeout=300,
                       files={"file": (f"dictee.{ext}", audio, type_mime)},
                       data={"model": c.get("modele", "whisper"), "language": c.get("langue", "fr"), "response_format": "json",
                             # mots que whisper ne connaît pas (PETG, buse…) : donnés en exemple, ils sont mieux reconnus
                             **({"prompt": c["vocabulaire"]} if c.get("vocabulaire") else {})})
        if r.status_code >= 400:
            raise ValueError(f"transcription : HTTP {r.status_code}")
        return (r.json().get("text") or "").strip()

    def synthese(self, texte: str) -> tuple[bytes, str]:
        if self.voix is not None and self.voix.disponible():
            return self.voix.synthetiser(texte)
        c = self.assurer("synthese")
        fmt = c.get("format", "mp3")
        r = httpx.post(f"{c['url'].rstrip('/')}/v1/audio/speech", timeout=300,
                       json={"model": c.get("modele", "voix"), "voice": c.get("voix", "fr"),
                             "input": texte[:4000], "response_format": fmt})
        if r.status_code >= 400:
            raise ValueError(f"synthèse vocale : HTTP {r.status_code}")
        return r.content, {"mp3": "audio/mpeg", "wav": "audio/wav", "opus": "audio/ogg"}.get(fmt, "audio/mpeg")
