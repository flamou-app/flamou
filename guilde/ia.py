"""Les IA qui répondent dans les conversations : sur ce PC (modèles locaux) ou externes (Claude, Grok…).

Locales — un seul modèle à la fois, à la même adresse (url_llm) : en choisir un autre le change pour toutes les
conversations locales. Trois façons d'en avoir un :
- les fichiers .gguf du dossier des modèles, lancés par notre moteur (moteur_local.py) ; ils viennent de Hugging Face
  (recherche, choix du fichier, reprise après coupure, empreinte contrôlée) ou d'un fichier importé ;
- le modèle « principal », lancé par un script de l'utilisateur (script_principal) : Guilde ne fait qu'appeler ce script ;
- une IA déjà installée (Ollama, LM Studio, adresse compatible OpenAI) : « source », voir liaisons.py.

Externes — chaque fournisseur passe par son API compatible OpenAI, avec la clé de l'utilisateur :
- la clé est rangée dans le trousseau du système, jamais dans donnees/ ni dans un prompt ; seuls ses 4 derniers
  caractères sont gardés pour l'affichage ;
- facturée à l'usage par le fournisseur : plafond de réponses par jour, et budget par jour et par mois, réglables.

Réglages : donnees/ia.yaml.
"""

import json
import re
import secrets
import shutil
import threading
import time
from datetime import date
from pathlib import Path

import httpx
import yaml

from . import catalogue, liaisons, profils, systeme, tarifs
from . import machine as pc
from .fichiers import ecrire_atomique
from .llm import Annule, Reponse, compte
from .moteur_local import ErreurMoteur, MoteurLocal
from .produit import PRODUIT
from .reserve import DOSSIER as RESERVE
from .telechargement import Arrete, ErreurTelechargement, deja_recu, partiel, telecharger

EXEMPLE = f"""\
# IA sur ce PC : dossier des modèles .gguf, serveur llama.cpp, modèle principal.
# Vide : le dossier « modeles » du programme, et le moteur que {PRODUIT} installe lui-même.
dossier_modeles: ""
llama_server: ""
# Facultatif : le nom du modèle principal, et un script qui le relance (« script normal », « script grand »).
principal: ""
script_principal: ""
# Les services que ce script fait tourner, arrêtés quand un autre modèle est choisi (ex. [mon-modele.service]).
services_principal: []
# Une IA déjà installée à la place (Ollama, LM Studio, adresse compatible OpenAI) : se choisit dans l'interface.
source: null
# Qui répond quand une conversation n'a rien choisi : vide (le modèle de ce PC), ou api:<fournisseur>.
defaut: ""
# IA externes : modèle choisi et plafond de réponses par jour (les clés sont dans le trousseau du système).
externes: {{}}
# Budget des IA externes, toutes ensemble, en dollars (estimation) : 0 = pas de limite.
budget: {{jour: 2, mois: 20}}
"""

ANCIENNE_UNITE = "guilde-modele.service"     # avant que Guilde gère son moteur : un service par modèle autre que le principal
VEILLE = 900                # secondes sans travail avant que le modèle s'endorme et rende la carte graphique
SUIVI = "telechargement.json"     # dans le dossier d'un modèle pas encore complet : de quoi reprendre

FOURNISSEURS = {
    "claude": {"nom": "Claude", "societe": "Anthropic", "url": "https://api.anthropic.com/v1",
               "console": "https://console.anthropic.com/settings/keys"},
    "grok": {"nom": "Grok", "societe": "xAI", "url": "https://api.x.ai/v1", "console": "https://console.x.ai"},
    "chatgpt": {"nom": "ChatGPT", "societe": "OpenAI", "url": "https://api.openai.com/v1", "plafond": "max_completion_tokens",
                "console": "https://platform.openai.com/api-keys"},
    "gemini": {"nom": "Gemini", "societe": "Google", "url": "https://generativelanguage.googleapis.com/v1beta/openai",
               "console": "https://aistudio.google.com/apikey"},
    "mistral": {"nom": "Mistral", "societe": "Mistral AI", "url": "https://api.mistral.ai/v1",
                "console": "https://console.mistral.ai/api-keys"},
}
# Modèles listés par les fournisseurs qui ne savent pas discuter (images, voix, embeddings…).
PAS_DISCUSSION = re.compile(r"embed|whisper|tts|audio|dall-e|image|imagen|moderation|transcribe|realtime|search|veo|ocr|aqa",
                            re.I)
MAX_PAR_JOUR = 100
MAX_TOKENS = 8000           # par réponse, réflexion comprise chez la plupart des fournisseurs

HF = "https://huggingface.co"
DEPOT_HF = re.compile(r"^[\w.-]+/[\w.-]+$")
MORCEAU = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.I)
PAS_UN_MODELE = re.compile(r"mmproj|embedding|reranker", re.I)


def effacer_partiel(dossier: Path) -> None:
    """Un téléchargement abandonné : les fichiers de son plan, et rien d'autre."""
    f = dossier / SUIVI
    if not f.exists():
        return
    for x in json.loads(f.read_text(encoding="utf-8")).get("fichiers") or []:
        if not x.get("avant"):
            cible = dossier / Path(x["nom"]).name
            partiel(cible).unlink(missing_ok=True)
            cible.unlink(missing_ok=True)
    f.unlink()
    if not any(dossier.iterdir()):
        dossier.rmdir()


NOUVEL_ESSAI = 2.0           # secondes avant le premier nouvel essai d'une IA en ligne
# Un service débordé (502, 503, 529 : fréquent chez Gemini avec une clé gratuite) se remet souvent en quelques secondes :
# trois nouveaux essais, de plus en plus espacés (2, 6 puis 14 s), ou après le délai que le service demande (30 s au plus).
NOUVEAUX_ESSAIS = 3
ATTENTE_MAX = 30.0
SURCHARGE = (502, 503, 529)
# Gemini (depuis la 3) signe sa réflexion sur le premier appel d'outil d'une réponse et refuse la suite (erreur 400) si cette
# signature ne lui revient pas, dans le champ « extra_content » de l'appel. Un appel qu'il n'a pas écrit (autre modèle, ancien
# historique) porte à la place la valeur que sa documentation prévoit pour ce cas.
SIGNATURE_ABSENTE = "skip_thought_signature_validator"


class ErreurIA(ValueError):
    """L'IA demandée ne peut pas répondre maintenant (pas de clé, plafond, clé refusée…)."""


def nom_lisible(ident: str) -> str:
    """« Qwen4-35B-A3B-UD-IQ4_XS » → « Qwen4 35B A3B » ; « gemma-3-4b-it » → « Gemma 3 4b »."""
    mots = []
    for m in re.split(r"[-_ ]+", re.sub(r"\.gguf$", "", ident, flags=re.I)):
        if re.fullmatch(r"(UD|I?Q\d.*|F16|BF16|F32|it|instruct|GGUF|\d{5}|of)", m, re.I):
            break
        mots.append(m)
    texte = " ".join(mots) or ident
    return texte[:1].upper() + texte[1:]


def nom_de(ident: str) -> str:
    """Le nom montré : celui du catalogue pour un modèle conseillé (« Qwen4 léger »), sinon tiré du fichier."""
    m = catalogue.PAR_DOSSIER.get(ident)
    return m.nom if m else nom_lisible(ident)


def memoire_voulue(ident: str, octets: int) -> int:
    m = catalogue.PAR_DOSSIER.get(ident)
    return m.memoire if m else pc.besoin(octets)


_taille = pc.taille

LOT_DU_MOTEUR = 512          # tokens lus d'un coup par llama-server si on ne dit rien
REPRISES = 4                 # points de reprise par conversation : 63 Mo chacun sur Qwen4, 32 par défaut


def lot_de_lecture(carte: int, octets: int = 0) -> int:
    """Lire par grands lots double la vitesse de lecture quand une partie du modèle calcule sur le processeur (mesuré :
    209 → 468 tokens/s sur 12 Go), contre un peu de mémoire de la carte (~1 Go à 2048, ~260 Mo à 1024). Rien à gagner quand
    le modèle tient tout entier dans la carte."""
    if octets and octets + 3 * pc.GO <= carte:
        return LOT_DU_MOTEUR
    return 2048 if carte >= catalogue.CARTE_12 else 1024 if carte >= 6 * pc.GO else LOT_DU_MOTEUR


# Le brouillon travaille par petits lots et avec un cache compressé, comme le modèle : ~200 Mo de carte au lieu de ~1,5 Go, à
# vitesse égale (mesuré). Sans ça il déborde de la carte et ralentit tout.
BROUILLON = {"--spec-type": "draft-mtp", "--spec-draft-n-ubatch": "256", "-ctkd": "q8_0", "-ctvd": "q4_0"}


def brouillon_integre(fichier: str) -> bool:
    """Le modèle sait deviner plusieurs tokens d'avance (couche MTP), qu'il vérifie ensuite : mêmes choix, écrits plus vite
    quand le texte est prévisible (mesuré sur Qwen4 : presque rien en rédaction, 1,8 fois plus vite en recopiant un fichier)."""
    try:
        with open(fichier, "rb") as f:
            debut = f.read(1 << 16)               # les réglages du modèle sont au début du fichier
    except OSError:
        return False
    cle = b".nextn_predict_layers"
    i = debut.find(cle) + len(cle)
    return i >= len(cle) and int.from_bytes(debut[i + 4:i + 8], "little") > 0


def plus_leger(options: list[str]) -> list[str] | None:
    """Les mêmes options, un cran plus léger, dans l'ordre de ce que l'utilisateur sentira le moins ; None s'il ne reste rien."""
    o = list(options)

    def valeur(nom: str) -> int | None:
        return int(o[o.index(nom) + 1]) if nom in o else None
    if "--spec-type" in o or (valeur("-ub") or LOT_DU_MOTEUR) > LOT_DU_MOTEUR:
        for nom in (*BROUILLON, "-ub"):
            if nom in o:
                del o[o.index(nom):o.index(nom) + 2]
        return o
    if "--mmproj" in o and "--no-mmproj-offload" not in o:
        return [*o, "--no-mmproj-offload"]             # les images passent par le processeur
    if (n := valeur("-ncmoe")) is not None and n < 40:
        o[o.index("-ncmoe") + 1] = "40"
        return o
    if (c := valeur("-c")) is not None and c > 16384:
        o[o.index("-c") + 1] = str(max(16384, c // 2))
        return o
    return None


def _dossier(fichier: str) -> str:
    """Le dossier d'un modèle, d'après son (premier) fichier."""
    return re.sub(r"(-\d{5}-of-\d{5})?\.gguf$", "", Path(fichier).name, flags=re.I)


def _delai_demande(r: httpx.Response, defaut: float) -> float:
    """Le délai que le service demande avant de réessayer (Retry-After, en secondes), plafonné ; sinon « defaut »."""
    try:
        return min(max(float(r.headers.get("retry-after", "")), 0.0), ATTENTE_MAX)
    except ValueError:
        return defaut


class IA:
    def __init__(self, donnees: Path, base, trousseau, url_llm: str, lancer=systeme.courir, http=None):
        self.fichier = donnees / "ia.yaml"
        self.base = base
        self.trousseau = trousseau
        self.url_llm = url_llm.rstrip("/")
        self._lancer = lancer
        self._http = http or httpx.Client(timeout=httpx.Timeout(300.0, connect=10.0), follow_redirects=True)
        self.telechargements: dict[str, dict] = {}
        self.moteur = MoteurLocal(systeme.dossier_programme() / "moteur", self.url_llm, self._http, self._serveur_choisi)
        self.reserve = donnees / RESERVE           # états du modèle déjà lus (reserve.py)
        self.sur_pret = lambda ident: None         # un modèle vient d'arriver, et devait servir tout de suite
        self._config: tuple[tuple | None, dict] = ((), {})
        self._source: tuple[str, object | None] = ("", None)
        self._arret = threading.Event()
        self._en_route: list[threading.Thread] = []
        self._reprise: threading.Thread | None = None
        self._comptes = threading.Lock()
        self.sur_alerte = lambda texte: None       # budget bientôt atteint, ou atteint

    # --- réglages -------------------------------------------------------------------------

    def creer_exemple(self) -> None:
        if not self.fichier.exists():
            ecrire_atomique(self.fichier, EXEMPLE)

    def config(self) -> dict:
        """Les réglages, relus seulement quand le fichier change (on les demande à chaque requête)."""
        try:
            st = self.fichier.stat()
            vu = (st.st_mtime_ns, st.st_size)
        except OSError:
            vu = None
        if self._config[0] != vu or vu is None:
            lu = yaml.safe_load(self.fichier.read_text(encoding="utf-8")) if vu else None
            self._config = (vu, {**yaml.safe_load(EXEMPLE), **(lu or {})})
        return dict(self._config[1])

    def _ecrire(self, c: dict) -> None:
        ecrire_atomique(self.fichier, "# IA locales et externes : voir guilde/ia.py.\n"
                        + yaml.safe_dump(c, allow_unicode=True, sort_keys=False))

    def dossier_modeles(self) -> Path:
        choisi = str(self.config().get("dossier_modeles") or "").strip()
        return Path(choisi).expanduser() if choisi else systeme.dossier_programme() / "modeles"

    def _serveur_choisi(self) -> Path | None:
        choisi = str(self.config().get("llama_server") or "").strip()
        return Path(choisi).expanduser() if choisi else None

    def script_principal(self) -> Path | None:
        """Le script qui relance le modèle principal, s'il y en a un sur ce PC."""
        choisi = str(self.config().get("script_principal") or "").strip()
        return Path(choisi).expanduser() if choisi else None

    # --- modèles locaux -----------------------------------------------------------------------

    def locaux(self, fichier_actif: str | None = None) -> list[dict]:
        """Les modèles de discussion du dossier (un par fichier, ou par série de morceaux 00001-of-0000N)."""
        dossier = self.dossier_modeles()
        principal = str(self.config().get("principal") or "")
        out = []
        for f in sorted(dossier.rglob("*.gguf")) if dossier.is_dir() else []:
            if PAS_UN_MODELE.search(f.name) or f.name.endswith(".part"):
                continue
            m = MORCEAU.search(f.name)
            if m and m.group(1) != "00001":
                continue
            morceaux = sorted(f.parent.glob(MORCEAU.sub("", f.name) + "-*-of-*.gguf")) if m else [f]
            ident = f.parent.name if f.parent != dossier else f.stem
            if any(x["id"] == ident for x in out):
                ident = f.stem
            octets = sum(x.stat().st_size for x in morceaux)
            out.append({"id": ident, "nom": nom_lisible(ident) if ident == principal else nom_de(ident), "fichier": str(f), "taille": _taille(octets), "octets": octets,
                        "vision": any(f.parent.glob("mmproj*.gguf")) and f.parent != dossier,
                        "complet": (not m or len(morceaux) == int(m.group(2))) and not (f.parent / SUIVI).exists(),
                        "principal": ident == principal,
                        "actif": bool(fichier_actif) and Path(fichier_actif).resolve() == f.resolve()})
        return sorted(out, key=lambda m: (not m["principal"], m["nom"].lower()))

    def actif(self, fichier_actif: str | None) -> dict | None:
        return next((m for m in self.locaux(fichier_actif) if m["actif"]), None)

    def tout_sur_la_carte(self) -> bool:
        """Le modèle en service, lancé par Guilde, tient tout entier dans la carte graphique (3 Go pour son contexte)."""
        if self.moteur.etat != "marche" or self.config().get("source"):
            return False
        carte, modele = (self.machine()["carte"] or {}).get("memoire", 0), self.voulu()
        return modele is not None and modele["octets"] + 3 * pc.GO <= carte

    def action_changer(self, ident: str):
        """La bascule à lancer (par ModeLocal.basculer) pour mettre ce modèle en service : (ok, message)."""
        modele = next((m for m in self.locaux() if m["id"] == ident), None)
        if modele is None:
            raise ValueError(f"modèle introuvable sur ce PC : {ident}")
        if not modele["complet"]:
            raise ValueError("ce modèle n'est pas complet (téléchargement inachevé ?)")
        script = self.script_principal()
        if modele["principal"] and script is not None and not script.exists():
            raise ValueError(f"script du modèle principal introuvable : {script}")

        def executer() -> tuple[bool, str]:
            if modele["principal"] and script is not None:
                self.arreter_moteur()
                self._services("stop", [ANCIENNE_UNITE])
                r = self._lancer([str(script), "normal"], capture_output=True, text=True, timeout=300)
                if r.returncode == 0:
                    self._ecrire({**self.config(), "source": None})
                return r.returncode == 0, (r.stdout if r.returncode == 0 else r.stderr or r.stdout or "").strip()[-300:]
            try:
                self.moteur.installer()
            except (ErreurMoteur, ErreurTelechargement) as e:
                return False, str(e)
            self.liberer()
            return self._demarrer(modele)
        return executer

    def liberer(self) -> None:
        """La carte graphique ne tient qu'un modèle : celui en service s'arrête (notre moteur, les services du principal)."""
        self.moteur.arreter()
        if services := self.config().get("services_principal"):
            self._services("stop", [*services, ANCIENNE_UNITE])
            self._attendre(lambda: not self.moteur.port_pris(), 60)

    def _services(self, ordre: str, noms: list[str]) -> None:
        if self.config().get("services_principal") and not systeme.WINDOWS:
            self._lancer(["systemctl", "--user", ordre, *map(str, noms)], capture_output=True, text=True, timeout=90)

    def arreter_moteur(self) -> None:
        self.base.ecrire_etat("moteur:modele", None)
        self.moteur.arreter()

    def _demarrer(self, modele: dict) -> tuple[bool, str]:
        self.base.ecrire_etat("moteur:modele", modele["id"])          # repartira au prochain démarrage
        options = self.arguments(modele)
        while True:
            try:
                self.moteur.lancer(modele, options)
                break
            except ErreurMoteur as e:
                # Pas assez de mémoire (un jeu ouvert, une carte partagée…) : le même modèle, réglé plus léger.
                options = plus_leger(options) if self.moteur.etat == "panne" and self.moteur.manque_de_memoire() else None
                if options is None:
                    return False, str(e)
        self._ecrire({**self.config(), "source": None})
        return True, f"{modele['nom']} en service"

    def reglages_calibrage(self, ident: str) -> dict | None:
        """Réglages retenus par l'étalonnage automatique pour ce modèle, s'ils existent."""
        r = self.base.lire_etat(f"moteur:calibrage:{ident}")
        return r if isinstance(r, dict) else None

    def enregistrer_calibrage(self, ident: str, reglage: dict) -> dict:
        """Enregistre le réglage retenu (ncmoe, lot, contexte, ctk, ctv, vision, tg, pp, vram_libre)."""
        cles = ("ncmoe", "lot", "contexte", "ctk", "ctv", "vision", "vision_cpu", "veille_s", "tg", "pp", "vram_libre", "mesure_le")
        propre = {k: v for k, v in reglage.items() if k in cles}
        self.base.ecrire_etat(f"moteur:calibrage:{ident}", propre)
        return propre

    def _choisir_mmproj(self, modele: dict) -> Path | None:
        """Préfère le projecteur vision Q8_0 (plus léger en VRAM) quand il est présent dans le dossier."""
        if not modele.get("vision"):
            return None
        candidats = sorted(Path(modele["fichier"]).parent.glob("mmproj*.gguf"))
        if not candidats:
            return None
        q8 = [f for f in candidats if "q8_0" in f.name.lower()]
        return q8[0] if q8 else candidats[0]

    def arguments(self, modele: dict) -> list[str]:
        """Les options du moteur pour ce modèle : KV unifié sans jamais passer -np, + réglages calibrés si disponibles."""
        # Jamais de -np : llama-server découperait le contexte entre les slots et désactiverait le KV unifié (kv_unified = true).
        profil, pc_ = profils.reconnaitre(modele["fichier"]), self.machine()
        cal = self.reglages_calibrage(modele["id"]) or {}
        carte_mem = (pc_["carte"] or {}).get("memoire", 0)
        large = memoire_voulue(modele["id"], modele["octets"]) + 6 * pc.GO <= pc_["utile"]
        tres_large = (profil is profils.QWEN4 and pc_["memoire"] >= catalogue.MEMOIRE_GRANDE
                      and carte_mem >= catalogue.CARTE_12)
        if profil is profils.GENERIQUE and not cal.get("contexte"):
            contexte = ["--fit", "on", "--fit-ctx", "16384"]
        else:
            if cal.get("contexte"):
                ctx = int(cal["contexte"])
            elif tres_large:
                ctx = profil.tres_grand_contexte
            elif large:
                ctx = profil.grand_contexte
            elif pc_["memoire"] < 12 * pc.GO and pc_["carte"] is None:
                ctx = 16384
            else:
                ctx = profil.contexte
            contexte = ["-c", str(ctx), "--fit", "on"]
        veille = int(cal.get("veille_s") or (300 if pc_["memoire"] < 12 * pc.GO and pc_["carte"] is None else VEILLE))
        cmd = [*contexte, *profil.moteur, "-fa", "on", "--jinja", "--alias", profil.alias, "--sleep-idle-seconds", str(veille)]
        if profil is not profils.GENERIQUE:
            ctk = str(cal.get("ctk") or "q8_0")
            ctv = str(cal.get("ctv") or "q4_0")
            cmd += ["-ctk", ctk, "-ctv", ctv]
        lot = int(cal.get("lot") or lot_de_lecture(carte_mem, modele["octets"]))
        ncmoe = cal.get("ncmoe")
        if not cal.get("lot") and lot > LOT_DU_MOTEUR:
            ncmoe = None      # retenu avant les grands lots de lecture : trop juste. Le moteur répartit lui-même (--fit), aussi vite
        if ncmoe is not None:
            cmd += ["-ncmoe", str(int(ncmoe))]
        if lot != LOT_DU_MOTEUR:
            cmd += ["-ub", str(lot)]
        if pc_["carte"] is not None and brouillon_integre(modele["fichier"]):
            cmd += [x for paire in BROUILLON.items() for x in paire]
        # Ce que le modèle a lu est rangé par Guilde dans des fichiers (reserve.py) : le cache en mémoire du moteur ferait
        # double emploi (jusqu'à 8 Go), et perdait la conversation de l'agent précédent à chaque changement d'agent.
        self.reserve.mkdir(mode=0o700, parents=True, exist_ok=True)
        cmd += ["--slot-save-path", str(self.reserve), "--cache-ram", "0", "--ctx-checkpoints", str(REPRISES)]
        if pc_["carte"] is None:
            cmd += ["--device", "none"]          # puce intégrée : plus lente que le processeur, et souvent instable
        vision_mode = str(cal.get("vision") or "")
        if vision_mode != "non":
            projecteur = self._choisir_mmproj(modele)
            if projecteur is not None:
                cmd += ["--mmproj", str(projecteur)]
                vision_cpu = bool(cal.get("vision_cpu")) or vision_mode == "cpu_demande" or (pc_["carte"] is None)
                if vision_cpu:
                    cmd += ["--no-mmproj-offload"]
        return cmd

    def voulu(self) -> dict | None:
        """Le modèle que notre moteur doit faire tourner (choisi la dernière fois)."""
        ident = self.base.lire_etat("moteur:modele")
        return next((m for m in self.locaux() if m["id"] == ident and m["complet"]), None) if ident else None

    def reprendre(self) -> None:
        """Au démarrage de Guilde (en arrière-plan) : le modèle choisi repart, les téléchargements coupés continuent."""
        self._arret.clear()
        self._reprise = threading.Thread(target=self._reprendre, name="reprise-ia", daemon=True)
        self._reprise.start()

    def _reprendre(self) -> None:
        self.machine()                    # mesuré une fois ici : l'interface n'attend pas
        if self._arret.is_set():
            return                        # déjà refermé : la base ne répond plus
        self.inacheves()
        for t in list(self.telechargements.values()):
            if t["etat"] == "interrompu":
                self.relancer(t["id"])
        if self._arret.is_set():
            return
        modele = None if self.config().get("source") else self.voulu()
        if modele is not None and not self.moteur.retrouver(modele["fichier"]) and not self.moteur.repond():
            self._demarrer(modele)

    def relancer_moteur(self) -> None:
        """Après une panne : nouvel essai, en arrière-plan."""
        modele = self.voulu() or next((m for m in self.locaux() if m["complet"] and not m["principal"]), None)
        if modele is None:
            raise ValueError("aucun modèle à relancer : choisis-en un")
        threading.Thread(target=self._demarrer, args=(modele,), name="relance-moteur", daemon=True).start()

    def fermer(self) -> None:
        """Guilde s'arrête : le moteur aussi, et les téléchargements attendent la prochaine fois."""
        self._arret.set()
        self.moteur.arreter()
        for t in self._en_route:
            t.join(5)
        self.attendre_reprise()

    def attendre_reprise(self) -> None:
        """La reprise lancée au démarrage est finie, ou s'arrête : à attendre avant de fermer la base."""
        self._arret.set()
        if self._reprise is not None and self._reprise is not threading.current_thread():
            self._reprise.join(10)

    def machine(self) -> dict:
        return pc.analyser(self.dossier_modeles())

    def conseil(self) -> dict:
        """Les modèles à proposer à ce PC, et celui à installer en un clic."""
        presents = {catalogue.PAR_DOSSIER[m["id"]].id: "la" for m in self.locaux() if m["complet"] and m["id"] in catalogue.PAR_DOSSIER}
        for t in self.telechargements.values():
            m = catalogue.PAR_DOSSIER.get(Path(t["dossier"]).name)
            if m and t["etat"] in ("en cours", "interrompu", "échec"):
                presents[m.id] = "arrive"
        return catalogue.conseiller(self.machine(), presents, self.moteur.possible())

    def installer_conseil(self, id_: str, quand_meme: bool = False) -> str:
        """Le moteur s'il manque, le modèle, puis sa mise en service dès qu'il est là."""
        m = catalogue.PAR_ID.get(id_)
        if m is None:
            raise ValueError(f"modèle inconnu : {id_}")
        avis = pc.avis(self.machine(), m.memoire, m.octets)
        if avis["niveau"] == "non" and not quand_meme:
            raise ValueError(avis["texte"])
        return self._commencer({**m.plan(), "utiliser": True})

    # --- une IA déjà installée (Ollama, LM Studio, adresse compatible) ---------------------------

    def source(self):
        """Le client de l'IA choisie à la place de notre moteur ; sans rien sur ce PC, celui de l'IA à clé par défaut."""
        c = self.config()
        s = c.get("source")
        cle = json.dumps(s, sort_keys=True) if s else ""
        if not s:
            return self._sans_local(c)
        if self._source[0] != cle:
            try:
                secret = self.trousseau.lire("ia:source")
            except Exception:
                secret = None
            self._source = (cle, liaisons.ouvrir(s, secret))
        return self._source[1]

    def _sans_local(self, c: dict):
        f = self.defaut().removeprefix("api:")
        if not f or c.get("script_principal") or self.base.lire_etat("moteur:modele") or not self.pret(f):
            return None
        if self._source[0] != f"cle:{f}":
            self._source = (f"cle:{f}", liaisons.ClientCle(self, f))
        return self._source[1]

    def action_source(self, genre: str, url: str, modele: str, cle: str = ""):
        """La bascule vers une IA déjà installée : vérifiée avant de couper le modèle en service."""
        url = (url or liaisons.GENRES.get(genre, ("", ""))[1]).strip().rstrip("/")
        if not re.match(r"^https?://[^\s/]+", url):
            raise ValueError("adresse attendue : http://… ou https://…")
        choisi = next((m for m in liaisons.modeles(genre, url, cle or None) if m["id"] == modele), None)
        if choisi is None:
            raise ValueError(f"ce modèle n'est pas (ou plus) proposé à cette adresse : {modele}")

        def executer() -> tuple[bool, str]:
            if genre == "lmstudio" and not choisi.get("charge") and choisi.get("contexte_max"):
                choisi["contexte"] = liaisons.charger_lmstudio(url, modele, choisi["contexte_max"], cle or None)
            self.liberer()
            self.base.ecrire_etat("moteur:modele", None)
            self.trousseau.mettre("ia:source", cle) if cle else self.trousseau.retirer("ia:source")
            self._ecrire({**self.config(), "source": {"genre": genre, "url": url, **{
                k: choisi.get(k) for k in ("nom", "contexte", "outils", "vision", "reflexion")}, "modele": modele}})
            return True, f"{choisi['nom']} en service"
        return executer

    def quitter_source(self) -> None:
        self._ecrire({**self.config(), "source": None})
        self.trousseau.retirer("ia:source")

    def rien_ici(self) -> bool:
        """Aucune IA réglée sur ce PC (ni modèle, ni script, ni Ollama…)."""
        c = self.config()
        return not (c.get("source") or c.get("script_principal") or self.base.lire_etat("moteur:modele") or self.locaux())

    def defaut(self) -> str:
        """Qui répond quand rien n'est choisi : "" (le modèle de ce PC) ou api:<fournisseur>."""
        return str(self.config().get("defaut") or "")

    def regler_defaut(self, choix: str) -> None:
        if choix and not (choix.startswith("api:") and self.pret(choix[4:])):
            raise ValueError("cette IA n'est pas prête : ajoute d'abord sa clé")
        self._ecrire({**self.config(), "defaut": choix})

    def nom_local(self, fichier_actif: str | None = None) -> str:
        """Le nom du modèle de ce PC, même quand il ne répond pas ("" : aucun)."""
        c = self.config()
        if s := c.get("source"):
            return nom_lisible(str(s.get("nom") or s.get("modele") or ""))
        if actif := self.actif(fichier_actif):
            return actif["nom"]
        if self.moteur.modele and self.moteur.etat != "arrete":
            return self.moteur.modele["nom"]
        voulu = str(self.base.lire_etat("moteur:modele") or c.get("principal") or "")
        return (nom_lisible if voulu == c.get("principal") else nom_de)(voulu) if voulu else ""

    @staticmethod
    def _attendre(condition, delai: float) -> bool:
        fin = time.monotonic() + delai
        while time.monotonic() < fin:
            if condition():
                return True
            time.sleep(1)
        return False

    # --- télécharger, importer ----------------------------------------------------------------

    def chercher_hf(self, texte: str) -> list[dict]:
        r = self._http.get(f"{HF}/api/models", params={"search": texte, "filter": "gguf", "sort": "downloads",
                                                         "limit": 12}, timeout=20)
        r.raise_for_status()
        return [{"depot": m["id"], "telechargements": m.get("downloads", 0)} for m in r.json() if "id" in m]

    def _contenu_hf(self, depot: str) -> tuple[str, dict[str, dict]]:
        """(révision, {fichier: {taille, sha256}}) : les .gguf d'un dépôt, morceaux et projecteurs d'images compris."""
        if not DEPOT_HF.match(depot):
            raise ValueError("dépôt Hugging Face attendu : auteur/nom")
        r = self._http.get(f"{HF}/api/models/{depot}", params={"blobs": "true"}, timeout=20)
        if r.status_code == 404:
            raise ValueError("dépôt introuvable sur Hugging Face")
        if r.status_code in (401, 403):
            raise ValueError("ce dépôt demande un compte Hugging Face : choisis-en un autre")
        r.raise_for_status()
        d = r.json()
        return d.get("sha") or "main", {
            s["rfilename"]: {"taille": int(s.get("size") or 0), "sha256": (s.get("lfs") or {}).get("sha256") or ""}
            for s in d.get("siblings") or [] if str(s.get("rfilename", "")).lower().endswith(".gguf")}

    def fichiers_hf(self, depot: str) -> list[dict]:
        """Les modèles d'un dépôt (un par fichier ou série de morceaux), et s'ils tiendraient sur ce PC."""
        tailles: dict[str, int] = {}
        for nom, f in self._contenu_hf(depot)[1].items():
            if PAS_UN_MODELE.search(nom):
                continue
            m = MORCEAU.search(nom)
            cle = MORCEAU.sub("-00001-of-" + m.group(2) + ".gguf", nom) if m else nom
            tailles[cle] = tailles.get(cle, 0) + f["taille"]
        machine = self.machine()
        return [{"fichier": k, "taille": _taille(v) if v else "", "octets": v,
                 "avis": pc.avis(machine, memoire_voulue(_dossier(k), v), v) if v else None} for k, v in sorted(tailles.items())]

    def telecharger(self, depot: str, fichier: str, utiliser: bool = False) -> str:
        """Lance le téléchargement en arrière-plan ; renvoie son identifiant (suivi dans self.telechargements).
        utiliser : le moteur vient avec s'il manque, et le modèle est mis en service dès qu'il est là."""
        revision, contenu = self._contenu_hf(depot)
        if fichier not in contenu or PAS_UN_MODELE.search(fichier):
            raise ValueError("fichier introuvable dans ce dépôt")
        m = MORCEAU.search(fichier)
        noms = [MORCEAU.sub(f"-{i:05d}-of-{m.group(2)}.gguf", fichier) for i in range(1, int(m.group(2)) + 1)] if m else [fichier]
        if manquants := [n for n in noms if n not in contenu]:
            raise ValueError(f"il manque des morceaux de ce modèle sur le site ({len(manquants)})")
        # Le projecteur : ce qui permet au modèle de voir les images. F16 de préférence, le plus courant.
        projecteurs = sorted((n for n in contenu if re.search(r"mmproj", n, re.I)), key=lambda n: ("f16" not in n.lower(), n))
        return self._commencer({"depot": depot, "revision": revision, "utiliser": utiliser,
                                "fichiers": [{"nom": n, **contenu[n]} for n in noms + projecteurs[:1]]})

    def _commencer(self, plan: dict) -> str:
        nom = _dossier(plan["fichiers"][0]["nom"])
        dossier = self.dossier_modeles() / nom
        if any(t["dossier"] == str(dossier) and t["etat"] == "en cours" for t in self.telechargements.values()):
            raise ValueError("ce modèle est déjà en train d'arriver")
        dossier.mkdir(parents=True, exist_ok=True)
        reste = sum(f["taille"] for f in plan["fichiers"]) - sum(deja_recu(dossier / Path(f["nom"]).name) for f in plan["fichiers"])
        libre = shutil.disk_usage(dossier).free
        if reste > 0 and reste + 5e9 > libre:
            if not any(dossier.iterdir()):
                dossier.rmdir()
            raise ValueError(f"pas assez de place sur le disque ({_taille(libre)} libres, {_taille(reste)} à télécharger)")
        if not (dossier / SUIVI).exists():
            for f in plan["fichiers"]:              # déjà là avant : un téléchargement annulé ne les efface pas
                f["avant"] = (dossier / Path(f["nom"]).name).exists()
            if all(f["avant"] for f in plan["fichiers"]):
                raise ValueError("ce modèle est déjà sur le PC")
        ecrire_atomique(dossier / SUIVI, json.dumps(plan, ensure_ascii=False, indent=1))
        for vieux in [k for k, t in self.telechargements.items() if t["dossier"] == str(dossier)]:
            self.telechargements.pop(vieux)
        ident = self._suivre(dossier, plan, "en cours")
        t = threading.Thread(target=self._telecharger, args=(ident, plan, dossier), name="telechargement", daemon=True)
        self._en_route = [x for x in self._en_route if x.is_alive()] + [t]
        t.start()
        return ident

    def _suivre(self, dossier: Path, plan: dict, etat: str) -> str:
        ident = secrets.token_hex(4)
        moteur = self.moteur.a_telecharger() if plan.get("utiliser") else 0
        self.telechargements[ident] = {
            "id": ident, "nom": nom_de(dossier.name), "dossier": str(dossier), "etat": etat, "erreur": "",
            "fait": sum(deja_recu(dossier / Path(f["nom"]).name) for f in plan["fichiers"]),
            "total": sum(f["taille"] for f in plan["fichiers"]) + moteur, "utiliser": bool(plan.get("utiliser"))}
        return ident

    def inacheves(self) -> None:
        """Les téléchargements coupés par un arrêt : connus de nouveau, prêts à reprendre."""
        connus, dossier = {t["dossier"] for t in self.telechargements.values()}, self.dossier_modeles()
        for f in sorted(dossier.glob(f"*/{SUIVI}")) if dossier.is_dir() else []:
            if str(f.parent) not in connus:
                try:
                    self._suivre(f.parent, json.loads(f.read_text(encoding="utf-8")), "interrompu")
                except (ValueError, KeyError, TypeError):
                    continue

    def relancer(self, ident: str) -> str:
        """Reprend un téléchargement coupé là où il en était."""
        f = Path(self.telechargements[ident]["dossier"]) / SUIVI
        if self.telechargements[ident]["etat"] == "en cours":
            return ident
        if not f.exists():
            raise ValueError("ce téléchargement ne peut plus reprendre : relance-le depuis la liste des modèles")
        return self._commencer(json.loads(f.read_text(encoding="utf-8")))

    def _telecharger(self, ident: str, plan: dict, dossier: Path) -> None:
        suivi = self.telechargements[ident]

        def stop() -> bool:
            return suivi["etat"] != "en cours" or self._arret.is_set()
        try:
            debut = 0
            if plan.get("utiliser") and (moteur := self.moteur.a_telecharger()):
                self.moteur.installer(lambda n: suivi.update(fait=n), stop)
                debut = moteur
            for f in plan["fichiers"]:
                cible = dossier / Path(f["nom"]).name
                suivi["fait"] = debut + deja_recu(cible)
                telecharger(self._http, f"{HF}/{plan['depot']}/resolve/{plan['revision']}/{f['nom']}", cible, f["taille"], f["sha256"],
                            lambda n, debut=debut: suivi.update(fait=debut + n), stop)
                debut += f["taille"] or cible.stat().st_size
            (dossier / SUIVI).unlink(missing_ok=True)
            suivi["etat"] = "fini"
        except Arrete:
            if suivi["etat"] == "annulé":
                effacer_partiel(dossier)
            else:
                suivi["etat"] = "interrompu"
        except (httpx.HTTPError, OSError, ErreurTelechargement, ErreurMoteur) as e:
            suivi["etat"], suivi["erreur"] = "échec", str(e)[:300]
        self.base.auditer("utilisateur", "", "modele_telecharge",
                          json.dumps({"depot": plan["depot"], "fichiers": [f["nom"] for f in plan["fichiers"]]}),
                          f"{suivi['etat']} {suivi['erreur']}".strip(), None)
        if suivi["etat"] == "fini" and plan.get("utiliser"):
            self.sur_pret(next((m["id"] for m in self.locaux() if Path(m["fichier"]).parent == dossier), dossier.name))

    def annuler(self, ident: str) -> None:
        """Arrête un téléchargement et efface ce qui est arrivé ; fini ou raté : retiré de la liste."""
        t = self.telechargements[ident]
        if t["etat"] == "en cours":
            t["etat"] = "annulé"
        else:
            self.telechargements.pop(ident)
            if t["etat"] in ("échec", "interrompu"):
                effacer_partiel(Path(t["dossier"]))

    def retirer_modele(self, ident: str) -> None:
        """Efface un modèle du disque. Seulement un dossier de modèle, jamais celui en service ni le principal."""
        m = next((m for m in self.locaux() if m["id"] == ident), None)
        if m is None:
            raise ValueError(f"modèle introuvable sur ce PC : {ident}")
        if m["principal"]:
            raise ValueError("c'est le modèle principal, lancé par ton script : il ne se retire pas d'ici")
        if self.base.lire_etat("moteur:modele") == ident:
            raise ValueError("ce modèle est en service : choisis-en un autre d'abord")
        f, racine = Path(m["fichier"]), self.dossier_modeles()
        if f.parent.parent.resolve() == racine.resolve():
            for x in [*f.parent.glob("*.gguf"), *f.parent.glob("*.part"), f.parent / SUIVI]:
                x.unlink(missing_ok=True)
            if not any(f.parent.iterdir()):
                f.parent.rmdir()
        else:
            f.unlink()

    def destination_import(self, nom: str) -> Path:
        nom = Path(nom).name
        if not nom.lower().endswith(".gguf") or not re.fullmatch(r"[\w.+-]{1,200}", nom):
            raise ValueError("un fichier .gguf est attendu (lettres, chiffres, - _ . seulement)")
        dossier = self.dossier_modeles() / re.sub(r"(-\d{5}-of-\d{5})?\.gguf$", "", nom, flags=re.I)
        if (dossier / nom).exists():
            raise ValueError("ce modèle est déjà sur le PC")
        dossier.mkdir(parents=True, exist_ok=True)
        return dossier / nom

    # --- externes : clés et réglages --------------------------------------------------------------

    def externe(self, f: str) -> dict:
        if f not in FOURNISSEURS:
            raise ValueError(f"IA externe inconnue : {f}")
        return {"max_par_jour": MAX_PAR_JOUR, "modele": "", "indice": "", **(self.config().get("externes") or {}).get(f, {})}

    def _regler_externe(self, f: str, **changements) -> None:
        c = self.config()
        ext = dict(c.get("externes") or {})
        ext[f] = {**self.externe(f), **changements}
        self._ecrire({**c, "externes": ext})

    def cle(self, f: str) -> str | None:
        try:
            return self.trousseau.lire(f"ia:{f}")
        except Exception:      # trousseau verrouillé ou absent : pas de clé utilisable
            return None

    def _entetes(self, f: str, cle: str) -> dict:
        h = {"Authorization": f"Bearer {cle}"}
        if f == "claude":
            h |= {"x-api-key": cle, "anthropic-version": "2023-06-01"}
        return h

    def modeles_externes(self, f: str, cle: str | None = None) -> list[str]:
        cle = cle or self.cle(f)
        if not cle:
            raise ErreurIA("pas de clé")
        r = self._http.get(f"{FOURNISSEURS[f]['url']}/models", headers=self._entetes(f, cle), timeout=20)
        if r.status_code in (401, 403):
            raise ErreurIA(f"{FOURNISSEURS[f]['nom']} refuse cette clé")
        r.raise_for_status()
        ids = [str(m.get("id", "")).removeprefix("models/") for m in r.json().get("data") or []]
        return sorted({i for i in ids if i and not PAS_DISCUSSION.search(i)})

    def enregistrer_cle(self, f: str, cle: str) -> dict:
        """Vérifie la clé auprès du fournisseur (liste de ses modèles), puis la range dans le trousseau."""
        cle = cle.strip()
        if len(cle) < 12 or any(c.isspace() for c in cle):
            raise ValueError("cette clé ne ressemble pas à une clé d'API")
        self.externe(f)
        modeles = self.modeles_externes(f, cle)
        self.trousseau.mettre(f"ia:{f}", cle)
        actuel = self.externe(f)["modele"]
        self._regler_externe(f, indice=cle[-4:], modele=actuel if actuel in modeles else tarifs.conseille(f, modeles))
        return self.etat_externe(f, modeles)

    def retirer_cle(self, f: str) -> None:
        self.externe(f)
        if self.defaut() == f"api:{f}":
            self.regler_defaut("")
        self.trousseau.retirer(f"ia:{f}")
        self._regler_externe(f, indice="")

    def regler_externe(self, f: str, modele: str | None = None, max_par_jour: int | None = None, prix=None) -> dict:
        """prix : [entrée, sortie] en dollars par million de tokens, pour un modèle que tarifs.py ne connaît pas."""
        ch = {}
        if prix is not None:
            entree, sortie = (float(str(x).replace(",", ".")) for x in prix)
            if not (0 <= entree <= 1000 and 0 <= sortie <= 1000):
                raise ValueError("prix : entre 0 et 1 000 dollars par million de tokens")
            ch["prix"] = {**(self.externe(f).get("prix") or {}), modele or self.externe(f)["modele"]: [entree, sortie]}
        if modele is not None:
            ch["modele"] = str(modele)
        if max_par_jour is not None:
            if not 1 <= int(max_par_jour) <= 10000:
                raise ValueError("plafond : entre 1 et 10 000 réponses par jour")
            ch["max_par_jour"] = int(max_par_jour)
        self._regler_externe(f, **ch)
        return self.etat_externe(f)

    def pret(self, f: str) -> bool:
        """Une clé est enregistrée et un modèle choisi."""
        e = self.externe(f) if f in FOURNISSEURS else {}
        return bool(e.get("indice") and e.get("modele"))

    def disponible(self, f: str) -> bool:
        return self.pret(f) and self.du_jour(f) < int(self.externe(f)["max_par_jour"]) and not self.budget_atteint()

    # --- ce que ça coûte ----------------------------------------------------------------------

    def prix(self, f: str) -> tuple[float, float, float] | None:
        e = self.externe(f)
        if (a_lui := (e.get("prix") or {}).get(e["modele"])):
            return float(a_lui[0]), float(a_lui[0]), float(a_lui[1])
        return tarifs.prix(f, e["modele"])

    def depenses(self) -> dict:
        """Estimation en dollars : aujourd'hui, ce mois-ci (toutes les IA externes), et le budget réglé."""
        tout, jour = self.base.lire_etat("ia:depenses") or {}, date.today().isoformat()
        budget = self.config().get("budget") or {}
        return {"jour": sum((tout.get(jour) or {}).values()), "mois": sum(sum(v.values()) for k, v in tout.items() if k[:7] == jour[:7]),
                "par_ia": tout.get(jour) or {}, "budget_jour": float(budget.get("jour") or 0), "budget_mois": float(budget.get("mois") or 0),
                "releve": tarifs.RELEVE}

    def regler_budget(self, jour, mois) -> dict:
        jour, mois = (float(str(x or 0).replace(",", ".")) for x in (jour, mois))
        if not (0 <= jour <= 10000 and 0 <= mois <= 100000):
            raise ValueError("budget : un montant en dollars, 0 pour ne pas en mettre")
        self._ecrire({**self.config(), "budget": {"jour": jour, "mois": mois}})
        return self.depenses()

    def budget_atteint(self) -> str:
        """"" ou ce qui est dépassé, en clair."""
        d = self.depenses()
        for quoi, nom in (("jour", "du jour"), ("mois", "du mois")):
            if d[f"budget_{quoi}"] and d[quoi] >= d[f"budget_{quoi}"]:
                return f"budget {nom} atteint ({tarifs.dollars(d[f'budget_{quoi}'])})"
        return ""

    def _payer(self, f: str, compteurs: dict) -> None:
        prix = self.prix(f)
        if prix is None:
            return
        jour = date.today().isoformat()
        with self._comptes:                      # deux conversations peuvent finir ensemble
            tout = self.base.lire_etat("ia:depenses") or {}
            du_jour = tout.setdefault(jour, {})
            du_jour[f] = round(du_jour.get(f, 0.0) + tarifs.cout(prix, compteurs), 6)
            self.base.ecrire_etat("ia:depenses", dict(sorted(tout.items())[-40:]))
        self._alerter()

    def _alerter(self) -> None:
        """Une fois à 80 % du budget, une fois quand il est atteint : pour le jour, puis pour le mois."""
        d, aujourd_hui = self.depenses(), date.today().isoformat()
        for quoi, nom, periode in (("jour", "d'aujourd'hui", aujourd_hui), ("mois", "du mois", aujourd_hui[:7])):
            budget = d[f"budget_{quoi}"]
            palier = 0 if not budget else 100 if d[quoi] >= budget else 80 if d[quoi] >= 0.8 * budget else 0
            vu = self.base.lire_etat(f"ia:alerte:{quoi}") or {}
            if not palier or (vu.get("periode") == periode and vu.get("budget") == budget and vu.get("palier", 0) >= palier):
                continue
            self.base.ecrire_etat(f"ia:alerte:{quoi}", {"periode": periode, "palier": palier, "budget": budget})
            depense = f"{tarifs.dollars(d[quoi])} sur {tarifs.dollars(budget)} (estimation)"
            self.sur_alerte(f"le budget {nom} pour les IA par clé d'API est atteint : {depense}. Elles ne répondent plus ; tu peux l'augmenter "
                            "dans Profil › Intelligence." if palier == 100 else
                            f"80 % du budget {nom} pour les IA par clé d'API est dépensé : {depense}.")

    def du_jour(self, f: str) -> int:
        c = self.base.lire_etat(f"ia:{f}:compteur") or {}
        return c.get("n", 0) if c.get("jour") == date.today().isoformat() else 0

    def _compter(self, f: str) -> None:
        self.base.ecrire_etat(f"ia:{f}:compteur", {"jour": date.today().isoformat(), "n": self.du_jour(f) + 1})

    def etat_externe(self, f: str, modeles: list[str] | None = None) -> dict:
        e = self.externe(f)
        d = {"id": f, **{k: v for k, v in FOURNISSEURS[f].items() if k not in ("url", "plafond")}, "cle": bool(e["indice"]),
             "indice": e["indice"], "modele": e["modele"], "max_par_jour": int(e["max_par_jour"]),
             "du_jour": self.du_jour(f), "pret": self.pret(f), "prix": (p := self.prix(f)) and [p[0], p[2]],
             "cout_jour": self.depenses()["par_ia"].get(f, 0.0)}
        if modeles is not None:
            d["modeles"] = modeles
        return d

    # --- une réponse ----------------------------------------------------------------------------

    def discuter(self, f: str, messages: list, outils: list | None = None, reglage: str = "courant", max_tokens=None,
                 sur_texte=None, annulation=None, slot=None) -> Reponse:
        """Même contrat que ClientLLM.discuter, par l'API du fournisseur (sans flux : le texte arrive d'un bloc)."""
        e = self.externe(f)
        nom = FOURNISSEURS[f]["nom"]
        cle = self.cle(f)
        if not cle or not e["modele"]:
            raise ErreurIA(f"{nom} n'est pas configuré (clé ou modèle manquant)")
        if self.du_jour(f) >= int(e["max_par_jour"]):
            raise ErreurIA(f"plafond du jour atteint pour {nom} ({e['max_par_jour']} réponses)")
        if depasse := self.budget_atteint():
            raise ErreurIA(f"{nom} : {depasse}")
        corps = {"model": e["modele"], "messages": [self._nettoyer(m, f) for m in messages],
                 FOURNISSEURS[f].get("plafond", "max_tokens"): max_tokens or MAX_TOKENS}
        if outils:
            corps["tools"] = outils
        self._compter(f)
        debut = time.monotonic()
        res: dict = {}

        def annule() -> bool:
            return annulation is not None and annulation.levee

        def appeler():
            for essai in range(NOUVEAUX_ESSAIS + 1):
                res.clear()
                try:
                    res["r"] = self._http.post(f"{FOURNISSEURS[f]['url']}/chat/completions", headers=self._entetes(f, cle),
                                               json=corps, timeout=300)
                except httpx.HTTPError as ex:
                    res["e"] = ex
                # Un accroc passager (pas connecté, serveur débordé) : nouvel essai, de plus en plus tard. Jamais après une
                # attente trop longue ou une limite d'usage : la réponse a pu être facturée, ou le sera encore refusée.
                passager = isinstance(res.get("e"), httpx.ConnectError) or ("r" in res and res["r"].status_code in SURCHARGE)
                if not passager or essai == NOUVEAUX_ESSAIS or annule():
                    return
                attente = NOUVEL_ESSAI * (2 ** (essai + 1) - 1)
                if "r" in res:
                    attente = _delai_demande(res["r"], attente)
                fin = time.monotonic() + attente
                while not annule() and (reste := fin - time.monotonic()) > 0:
                    time.sleep(min(reste, 0.2))
        t = threading.Thread(target=appeler, daemon=True)
        t.start()
        while t.is_alive():
            t.join(0.2)
            if annulation is not None and annulation.levee:
                raise Annule()
        if "e" in res:
            raise ErreurIA(f"{nom} ne répond pas ({res['e'].__class__.__name__})")
        r = res["r"]
        if r.status_code in (401, 403):
            raise ErreurIA(f"{nom} refuse la clé")
        if r.status_code == 429:
            raise ErreurIA(f"{nom} : limite d'usage ou crédit épuisé")
        if r.status_code in SURCHARGE:
            raise ErreurIA(f"{nom} est surchargé en ce moment (erreur {r.status_code}, chez {FOURNISSEURS[f]['societe']})")
        if r.status_code >= 400:
            raise ErreurIA(f"{nom} : erreur {r.status_code} {r.text[:200]}")
        d = r.json()
        brut = ((d.get("choices") or [{}])[0]).get("message") or {}
        message = {"role": "assistant", "content": str(brut.get("content") or "")}
        appels = [{"id": a.get("id") or "api-" + secrets.token_hex(6), "type": "function",
                   "function": {"name": a["function"]["name"], "arguments": a["function"].get("arguments") or "{}"},
                   **({"extra_content": a["extra_content"]} if isinstance(a.get("extra_content"), dict) else {})}
                  for a in brut.get("tool_calls") or [] if (a.get("function") or {}).get("name")]
        if appels:
            message["tool_calls"] = appels
        if not appels and not message["content"] and (d.get("choices") or [{}])[0].get("finish_reason") == "length":
            self._payer(f, compte(d.get("usage") or {}))
            raise ErreurIA(f"{nom} a réfléchi trop longtemps sans répondre : réessaie, ou choisis un autre de ses modèles")
        if sur_texte and message["content"]:
            sur_texte(message["content"])
        timings = {**compte(d.get("usage") or {}), "modele": f"api:{f}"}
        self._payer(f, timings)
        return Reponse(message, "tool_calls" if appels else "stop", timings, time.monotonic() - debut)

    @staticmethod
    def _nettoyer(m: dict, f: str = "") -> dict:
        """Seulement les champs du format OpenAI (pas de réflexion ni de champs propres à llama.cpp), plus la signature
        des appels d'outils pour Gemini, qui l'exige."""
        out = {"role": m["role"], "content": m.get("content") if m.get("content") is not None else ""}
        if m.get("tool_calls"):
            out["tool_calls"] = [{"id": a.get("id"), "type": "function", "function": a["function"]} for a in m["tool_calls"]]
            if f == "gemini":
                for i, (a, x) in enumerate(zip(m["tool_calls"], out["tool_calls"])):
                    if isinstance(a.get("extra_content"), dict):
                        x["extra_content"] = a["extra_content"]
                    elif i == 0:
                        x["extra_content"] = {"google": {"thought_signature": SIGNATURE_ABSENTE}}
        if m["role"] == "tool":
            out["tool_call_id"] = m.get("tool_call_id", "")
        return out
