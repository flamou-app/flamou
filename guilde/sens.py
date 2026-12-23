"""Dictée (Whisper) et recherche par le sens (embeddings) : deux petits modèles que Flamou lance elle-même sur le PC.

Chacun est un programme à part (whisper-server, llama-server), lancé à la première demande et arrêté après un moment sans
demande (service_local.py). Leurs fichiers (programme, modèle, ffmpeg) sont posés par le moteur d'installation
(installation.py), après la carte de l'utilisateur : rien ne se télécharge avant son accord. Si donnees/modeles.yaml en
branche déjà un à la main, celui-là reste prioritaire.
"""

import io
import os
import re
import tempfile
import wave
from pathlib import Path

import httpx

from . import systeme
from .base import Base
from .installation import Fichier, Manifeste
from .service_local import ServiceLocal

INACTIVITE = (30, 3600)
DEFAUTS = {"actif": True, "inactivite_s": 300}
HF = "https://huggingface.co/"

# Whisper : programme précompilé du projet whisper.cpp (processeur), modèle « small » quantifié. Tailles et SHA-256 relevés le 20 décembre 2026.
WHISPER_REV = "5359861c739e955e79d9a303bcbc70fb988958b1"
WHISPER_PROGRAMME = {
    "linux-x64": Fichier("https://github.com/ggml-org/whisper.cpp/releases/download/b5907/whisper-bin-ubuntu-x64.tar.gz", "bin", 10413708,
                         "a6199027fe5b4239c84171d2bca4c0ff44ec86a515494d5a39b237b212d429bd", archive=True, libelle="Whisper (programme)"),
    "win32-x64": Fichier("https://github.com/ggml-org/whisper.cpp/releases/download/b5907/whisper-bin-x64.zip", "bin", 9168428,
                         "ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b", archive=True, libelle="Whisper (programme)"),
}
WHISPER_MODELE = Fichier(f"{HF}ggerganov/whisper.cpp/resolve/{WHISPER_REV}/ggml-small-q5_1.bin", "modeles/ggml-small-q5_1.bin", 190085487,
                         "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb", libelle="Whisper small (modèle)")
# ffmpeg convertit le son du micro (WebM, MP4…) en WAV. Sous Linux, le moteur le pose ; sous Windows il doit déjà être sur le PC
# (la dictée en direct, déjà en WAV 16 kHz, n'en a pas besoin).
FFMPEG_LINUX = Fichier("https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-12-07-13-42/"
                       "ffmpeg-n8.1.4-4-g49be4137df-linux64-gpl-8.1.tar.xz", "ffmpeg", 62504064,
                       "7baa7bd1bd821cd112d4a39e6365df9780088dd6fc24bbc67a26dde963035b2d", archive=True, libelle="ffmpeg (conversion du son)")
EXTENSIONS = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/wav": "wav", "audio/mpeg": "mp3"}
AUDIO_MAX = 50 << 20
LANGUE = "fr"
MORCEAU_S = 300                  # un long enregistrement est transcrit par morceaux de cinq minutes
FORMATS_SON = "mov,mp4,m4a,3gp,matroska,webm,mp3,wav,ogg,flac,aac,asf,avi"

EMBEDDINGS_REV = "370f27d7550e0def9b39c1f16d3fbaa13aa67728"
EMBEDDINGS_MODELE = Fichier(f"{HF}Qwen/Qwen3-Embedding-0.6B-GGUF/resolve/{EMBEDDINGS_REV}/Qwen3-Embedding-0.6B-Q8_0.gguf",
                            "modeles/Qwen3-Embedding-0.6B-Q8_0.gguf", 639150592,
                            "06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439", libelle="Qwen3-Embedding 0.6B (modèle)")
INSTRUCTION = "Given a search query, retrieve relevant personal notes that answer the query"
NOM_VECTEURS = "qwen3-embedding-0.6b-q8_0"       # clé des vecteurs gardés en base : un autre modèle donne d'autres vecteurs


def contexte_audio(duree_s: float) -> int:
    """L'encodeur de Whisper traite toujours une fenêtre de 30 s (1500 trames), même pour 5 s de parole. Pour un extrait
    court on la réduit à la durée réelle plus 2,5 s de marge (multiple de 64) : 10 s de son passent de 12 s à 5 s de calcul
    (mesuré par IA Locale sur ce PC). 0 = fenêtre complète."""
    if duree_s >= 26:
        return 0
    return min(1500, ((int(duree_s * 50) + 128) // 64 + 1) * 64)


class Gere:
    """Réglages (en marche ou non, arrêt après inactivité), état et vie du programme : ce qu'ont en commun les deux."""
    ident = ""
    nom = ""
    memoire = 0          # octets de mémoire vive au plus fort, mesurés : le programme ne démarre pas s'il n'y a pas la place

    def __init__(self, base: Base):
        self.base = base
        self.service = ServiceLocal(self.ident, self._commande, self.racine, lambda: self.racine() / "journal.txt",
                                    lambda: self.config()["inactivite_s"], demarrage_s=180.0, memoire=lambda: self.memoire)

    def racine(self) -> Path:
        return systeme.dossier_programme() / self.ident

    def defauts(self) -> dict:
        return DEFAUTS

    def config(self) -> dict:
        return {**self.defauts(), **(self.base.lire_etat(f"sens:{self.ident}", {}) or {})}

    def regler(self, **champs) -> dict:
        c = self.config()
        for cle, v in champs.items():
            if v is None:
                continue
            if cle not in self.defauts():
                raise ValueError(f"réglage inconnu : {cle}")
            if cle == "actif":
                v = bool(v)
            elif cle == "inactivite_s":
                v = int(v)
                if not INACTIVITE[0] <= v <= INACTIVITE[1]:
                    raise ValueError(f"l'arrêt après inactivité se règle entre {INACTIVITE[0]} et {INACTIVITE[1]} secondes")
            else:
                v = str(v).strip()[:300]
            c[cle] = v
        if not c["actif"] and self.service.en_marche():
            self.service.arreter()
        self.base.ecrire_etat(f"sens:{self.ident}", c)
        return self.etat()

    def pret(self) -> bool:
        return not self.manque()

    def disponible(self) -> bool:
        return self.config()["actif"] and self.pret()

    def etat(self) -> dict:
        return {**self.config(), "pret": self.pret(), "manque": self.manque(), "en_marche": self.service.en_marche()}

    def manque(self) -> str:
        raise NotImplementedError

    def _commande(self, port: int) -> list[str]:
        raise NotImplementedError


class Dictee(Gere):
    ident, nom = "dictee", "Dictée vocale locale (Whisper)"
    memoire = 600 << 20

    def defauts(self) -> dict:
        return {**DEFAUTS, "langue": LANGUE, "vocabulaire": ""}

    # --- ce qui est là -------------------------------------------------------------------------

    def serveur(self) -> Path:
        return self.racine() / "bin" / ("whisper-server.exe" if systeme.WINDOWS else "whisper-server")

    def modele(self) -> Path:
        return self.racine() / WHISPER_MODELE.chemin

    def ffmpeg(self) -> str | None:
        chez_nous = self.racine() / "ffmpeg" / "bin" / ("ffmpeg.exe" if systeme.WINDOWS else "ffmpeg")
        return str(chez_nous) if chez_nous.is_file() else systeme.programme("ffmpeg")

    def manque(self) -> str:
        if not self.serveur().is_file() or not self.modele().is_file():
            return "la dictée n'est pas installée"
        if self.ffmpeg() or systeme.WINDOWS:             # sous Windows, la dictée en direct (WAV 16 kHz) marche sans ffmpeg
            return ""
        return "ffmpeg manque : il convertit le son du micro (installe-le, il doit être trouvé par le PATH)"

    def manifeste(self) -> Manifeste:
        from .installation import plateforme
        programme = WHISPER_PROGRAMME.get(plateforme())
        return Manifeste(
            id=self.ident, nom=self.nom, outils=("transcrire",), licence="MIT (Whisper, whisper.cpp) ; ffmpeg : GPL",
            phrase="Transforme ta voix en texte sur ton PC, sans l'envoyer nulle part : c'est le micro de la zone de saisie.",
            sources=("https://github.com/ggml-org/whisper.cpp", "https://huggingface.co/ggerganov/whisper.cpp",
                     "https://github.com/FFmpeg-Builds/FFmpeg-Builds"),
            mentions=("Whisper (OpenAI) et whisper.cpp sont sous licence MIT.",
                      "ffmpeg (compilation de FFmpeg-Builds) est sous licence GPL : il n'est que téléchargé et lancé, jamais modifié."
                      if not systeme.WINDOWS else "ffmpeg n'est pas téléchargé : la dictée en direct marche sans lui, les autres formats de son le demandent sur ce PC."),
            plateformes=tuple(WHISPER_PROGRAMME), racine=self.racine,
            fichiers=tuple(f for f in (programme, WHISPER_MODELE, None if systeme.WINDOWS else FFMPEG_LINUX) if f),
            pret_externe=self.pret)

    # --- la dictée -----------------------------------------------------------------------------

    def _commande(self, port: int) -> list[str]:
        return [str(self.serveur()), "-m", str(self.modele()), "--host", "127.0.0.1", "--port", str(port),
                "-t", str(max(2, min(8, (os.cpu_count() or 4) // 2))), "-nt"]

    def _en_wav(self, audio: bytes, type_mime: str) -> tuple[bytes, float]:
        """Le son en WAV 16 kHz mono et sa durée. Un WAV déjà à ce format (la dictée en direct) n'a pas besoin de ffmpeg."""
        if type_mime.split(";")[0] == "audio/wav":
            try:
                with wave.open(io.BytesIO(audio)) as w:
                    if (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2):
                        return audio, w.getnframes() / 16000
            except (wave.Error, EOFError):
                pass
        if not self.ffmpeg():
            raise ValueError("ffmpeg manque : il convertit ce format de son (installe-le, il doit être trouvé par le PATH)")
        ext = EXTENSIONS.get(type_mime.split(";")[0], "webm")
        with tempfile.TemporaryDirectory(prefix="dictee-") as d:
            source, wav = Path(d) / f"entree.{ext}", Path(d) / "a.wav"
            source.write_bytes(audio)
            r = systeme.courir([self.ffmpeg(), "-nostdin", "-v", "error", "-y", "-i", str(source), "-ac", "1", "-ar", "16000",
                                "-c:a", "pcm_s16le", str(wav)], capture_output=True, text=True, timeout=120)
            if r.returncode != 0 or not wav.is_file():
                raise ValueError("le son n'a pas pu être lu : " + (r.stderr or "format inconnu").strip()[-200:])
            with wave.open(str(wav)) as w:
                return wav.read_bytes(), w.getnframes() / w.getframerate()

    def transcrire(self, audio: bytes, type_mime: str = "audio/webm") -> str:
        if not audio or len(audio) > AUDIO_MAX:
            raise ValueError("son vide ou trop gros")
        c = self.config()
        wav, duree = self._en_wav(audio, type_mime)
        champs = {"response_format": "json", "language": c["langue"], "temperature": "0.0"}
        if ac := contexte_audio(duree):
            champs["audio_ctx"] = str(ac)
        if c["vocabulaire"]:
            champs["prompt"] = c["vocabulaire"]          # mots que Whisper ne connaît pas : donnés en exemple, ils sont mieux reconnus
        with self.service.utiliser() as url:
            r = httpx.post(url + "/inference", data=champs, files={"file": ("a.wav", wav, "audio/wav")}, timeout=600)
        if r.status_code >= 400 or "error" in r.json():
            raise ValueError(f"transcription : HTTP {r.status_code}")
        return " ".join(x.strip() for x in r.json().get("text", "").splitlines() if x.strip())


    # --- un enregistrement entier ----------------------------------------------------------------

    def _ffmpeg(self, *args, delai: int = 300):
        # Un fichier inconnu : seulement de vrais formats de son ou de vidéo, jamais une liste de lecture qui ouvrirait autre chose.
        if not self.ffmpeg():
            raise ValueError("ffmpeg manque : il lit les fichiers de son (installe-le, il doit être trouvé par le PATH)")
        avant, source, apres = args
        return systeme.courir([self.ffmpeg(), "-nostdin", "-hide_banner", "-y", "-protocol_whitelist", "file", "-format_whitelist", FORMATS_SON, *avant,
                               "-i", str(source), *apres], capture_output=True, text=True, timeout=delai, env=systeme.env_minimal())

    def duree(self, fichier: Path) -> float | None:
        """La durée en secondes, None si le fichier ne la dit pas (enregistrement du navigateur)."""
        m = re.search(r"Duration: (\d+):(\d\d):(\d\d(?:\.\d+)?)", self._ffmpeg([], fichier, []).stderr or "")
        return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else None

    def transcrire_fichier(self, fichier: Path, debut: float = 0.0, au_plus: float = 1200.0, langue: str = "") -> tuple[list[tuple[float, str]], float | None]:
        """Le texte horodaté, morceau par morceau, et la seconde où reprendre (None : fini). Un morceau reprend au début de la
        dernière phrase du précédent : aucun mot n'est coupé en deux."""
        c, out, position = self.config(), [], debut
        with tempfile.TemporaryDirectory(prefix="dictee-") as d, self.service.utiliser() as url:
            wav = Path(d) / "a.wav"
            while position < debut + au_plus:
                r = self._ffmpeg(["-v", "error", "-ss", f"{position:.2f}", "-t", str(MORCEAU_S)], fichier, ["-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)])
                if r.returncode != 0 or not wav.is_file():
                    raise ValueError("ce fichier n'a pas pu être lu comme un son : " + (r.stderr or "format inconnu").strip()[-200:])
                with wave.open(str(wav)) as w:
                    lu = w.getnframes() / w.getframerate()
                if lu < 0.3:
                    return out, None
                champs = {"response_format": "verbose_json", "language": langue or c["langue"], "temperature": "0.0", "no_timestamps": "false"}
                if c["vocabulaire"]:
                    champs["prompt"] = c["vocabulaire"]
                rep = httpx.post(url + "/inference", data=champs, files={"file": ("a.wav", wav.read_bytes(), "audio/wav")}, timeout=900)
                wav.unlink()
                if rep.status_code >= 400 or "error" in rep.json():
                    raise ValueError(f"transcription : HTTP {rep.status_code}")
                segments = [(float(x.get("start") or 0), str(x.get("text", ""))) for x in rep.json().get("segments", [])]
                fini = lu < MORCEAU_S - 1
                phrases = _phrases(segments)
                if not fini and len(phrases) > 1 and phrases[-1][0] > MORCEAU_S / 2:
                    suivant = phrases.pop()[0]
                else:
                    suivant = lu
                out += [(position + s, t) for s, t in phrases if t.strip()]
                position += suivant
                if fini:
                    return out, None
        return out, position


def _phrases(segments: list[tuple[float, str]]) -> list[tuple[float, str]]:
    """Whisper coupe au milieu des mots : ses bouts sont recollés en phrases, avec l'heure du début."""
    out, debut, texte = [], None, ""
    for s, t in segments:
        debut = s if debut is None else debut
        texte += t
        if re.search(r"[.!?…]\s*$", texte) or len(texte) > 400:
            out.append((debut, " ".join(texte.split())))
            debut, texte = None, ""
    return out + [(debut, " ".join(texte.split()))] if texte.strip() else out


class Embeddings(Gere):
    ident, nom = "embeddings", "Recherche par le sens (embeddings Qwen3)"
    memoire = 1450 << 20

    def __init__(self, base: Base, ia=None):
        self.ia = ia
        super().__init__(base)

    def defauts(self) -> dict:
        return {**DEFAUTS, "instruction": INSTRUCTION}

    def serveur(self) -> Path | None:
        """llama-server : celui du moteur de l'IA locale (ou celui que l'utilisateur a réglé)."""
        p = self.ia.moteur.programme() if self.ia is not None and self.ia.moteur is not None else None
        return p if p is not None and p.is_file() else None

    def modele(self) -> Path:
        return self.racine() / EMBEDDINGS_MODELE.chemin

    def manque(self) -> str:
        if not self.modele().is_file():
            return "la recherche par le sens n'est pas installée"
        return "" if self.serveur() else "le moteur de l'IA locale (llama-server) n'est pas installé"

    def _prerequis(self) -> str:
        return "" if self.serveur() else "le moteur de l'IA locale (llama-server) n'est pas installé : installe-le d'abord depuis les réglages de l'IA locale"

    def manifeste(self) -> Manifeste:
        return Manifeste(
            id=self.ident, nom=self.nom, outils=(), licence="Apache 2.0",
            phrase="Retrouve un souvenir même quand tu ne reprends pas ses mots exacts. Le petit modèle tourne sur le processeur, à la demande.",
            sources=("https://huggingface.co/Qwen/Qwen3-Embedding-0.6B-GGUF", "https://huggingface.co/Qwen/Qwen3-Embedding-0.6B"),
            mentions=("Qwen3-Embedding (équipe Qwen, Alibaba) est sous licence Apache 2.0.",),
            plateformes=("linux", "win32"), racine=self.racine, fichiers=(EMBEDDINGS_MODELE,),
            pret_externe=self.pret, prerequis=self._prerequis)

    def config_annexe(self) -> dict:
        """Comme une ligne de modeles.yaml : le nom du modèle (clé des vecteurs gardés) et l'instruction de la question."""
        return {"url": self.service.url(), "modele": NOM_VECTEURS, "instruction": self.config()["instruction"], "gere": True}

    def _commande(self, port: int) -> list[str]:
        # --device none : le processeur seul, pour ne pas prendre de mémoire vidéo au modèle de conversation
        return [str(self.serveur()), "-m", str(self.modele()), "--embeddings", "--pooling", "last", "--device", "none", "-ngl", "0",
                "-c", "4096", "-b", "4096", "-ub", "4096", "-np", "1", "--host", "127.0.0.1", "--port", str(port), "--alias", "embeddings"]

    def vecteurs(self, textes: list[str]) -> list[list[float]]:
        with self.service.utiliser() as url:
            r = httpx.post(url + "/v1/embeddings", json={"model": "embeddings", "input": textes}, timeout=120)
        if r.status_code >= 400:
            raise ValueError(f"embeddings : HTTP {r.status_code}")
        return [x["embedding"] for x in sorted(r.json()["data"], key=lambda x: x["index"])]
