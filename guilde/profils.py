"""Un profil par famille de modèles : tout ce qui change d'un modèle à l'autre, et rien ailleurs dans le code.

Un profil dit comment régler la génération (sans réflexion pour le travail courant, avec réflexion pour planifier), comment
couper la réflexion du gabarit, où s'arrête le prompt quand on le lit d'avance, et le contexte à lui donner. Le modèle en
service se reconnaît au nom de son fichier (/props de llama-server) ou à son nom (Ollama, LM Studio…).

Ajouter un modèle : un Profil ici, d'après la fiche de son auteur, et une ligne dans PROFILS. Un modèle inconnu reçoit
GENERIQUE : ses propres réglages, rien de particulier dans la requête.
"""

import re
from dataclasses import dataclass, field

# Plafonds de sécurité : un modèle s'arrête normalement bien avant. 2 000 en courant laisse écrire un fichier dans un
# appel d'outil (800 coupait la fiche au milieu de son JSON).
MAX_TOKENS = {"courant": 2000, "planification": 4000}


@dataclass(frozen=True)
class Profil:
    id: str
    nom: str                               # famille, montrée à l'utilisateur
    reconnait: str                         # expression cherchée dans le nom du fichier ou du modèle
    alias: str = "local"                   # nom du modèle dans les requêtes
    reglages: dict = field(default_factory=dict)           # courant, planification : envoyés à chaque requête
    max_tokens: dict = field(default_factory=lambda: dict(MAX_TOKENS))
    sans_reflexion: dict = field(default_factory=dict)     # réglages de gabarit des petits appels annexes (images…)
    ouverture: str = ""                    # ce que le gabarit écrit juste avant la réponse (lecture d'avance)
    contexte: int = 32768                  # contexte donné par notre moteur, partagé entre les conversations
    grand_contexte: int = 65536            # quand la mémoire du PC le permet
    tres_grand_contexte: int = 65536       # quand la RAM + VRAM permettent un contexte unifié très large (ex. 131k)
    moteur: tuple[str, ...] = ()           # options de llama-server propres à cette famille


# Mesuré sur un PC (décembre 2026) : deux réglages figés seulement, les autres combinaisons de réflexion (niveau d'effort
# et interrupteur ensemble) donnent des erreurs 500 ; les défauts du serveur diffèrent, d'où l'envoi à chaque requête.
QWEN4 = Profil(
    "qwen4", "Qwen4", r"qwen[-_ .]?4", alias="qwen4",
    reglages={
        "courant": {"temperature": 0.7, "top_p": 0.80, "top_k": 20, "min_p": 0.0,
                    "presence_penalty": 1.5, "repeat_penalty": 1.0,
                    "chat_template_kwargs": {"enable_thinking": False}},
        "planification": {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "min_p": 0.0,
                          "presence_penalty": 0.0, "repeat_penalty": 1.0,
                          "chat_template_kwargs": {"reasoning_effort": "high"}},
    },
    sans_reflexion={"enable_thinking": False}, ouverture="<|im_start|>assistant",
    tres_grand_contexte=131072,
    # Sa table de 11,5 Go reste sur le disque et se lit au besoin, au lieu d'occuper la mémoire. Pas d'option -ot ici : elle
    # empêcherait le moteur de répartir lui-même le reste entre la carte et le PC (--fit).
    moteur=("-lm", "mmap", "-lzm", "on"))

QWEN35 = Profil(
    "qwen3.5", "Qwen3.5", r"qwen[-_ ]?3[._]5",
    reglages={
        "courant": {"temperature": 0.7, "top_p": 0.80, "top_k": 20, "min_p": 0.0,
                    "presence_penalty": 1.5, "repeat_penalty": 1.0,
                    "chat_template_kwargs": {"enable_thinking": False}},
        "planification": {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "min_p": 0.0,
                          "presence_penalty": 1.5, "repeat_penalty": 1.0,
                          "chat_template_kwargs": {"enable_thinking": True}},
    },
    sans_reflexion={"enable_thinking": False}, ouverture="<|im_start|>assistant")

GEMMA4 = Profil(
    "gemma4", "Gemma 4", r"gemma[-_ ]?4(?!b)",
    reglages={
        "courant": {"temperature": 1.0, "top_p": 0.95, "top_k": 64, "chat_template_kwargs": {"enable_thinking": False}},
        "planification": {"temperature": 1.0, "top_p": 0.95, "top_k": 64, "chat_template_kwargs": {"enable_thinking": True}},
    },
    sans_reflexion={"enable_thinking": False}, ouverture="<|turn>model")

MUSE_GLIMMER = Profil(
    "muse-glimmer", "Muse Glimmer 1.5", r"muse[-_ ]?glimmer", alias="muse-glimmer",
    reglages={
        "courant": {"temperature": 1.0, "top_p": 0.95, "top_k": 64,
                    "chat_template_kwargs": {"reasoning_effort": "low"}},
        "planification": {"temperature": 1.0, "top_p": 0.95, "top_k": 64,
                          "chat_template_kwargs": {"reasoning_effort": "high"}},
    },
    sans_reflexion={"reasoning_effort": "low"},
    tres_grand_contexte=131072)

GENERIQUE = Profil("generique", "Modèle", r"(?!)", reglages={"courant": {}, "planification": {}})

PROFILS = (QWEN4, QWEN35, GEMMA4, MUSE_GLIMMER)


def reconnaitre(nom: str | None) -> Profil:
    """Le profil d'un modèle, d'après son fichier (« …/Qwen4-35B-….gguf ») ou son nom (« qwen3.5:9b »)."""
    court = str(nom or "").replace("\\", "/").rsplit("/", 1)[-1]
    return next((p for p in PROFILS if re.search(p.reconnait, court, re.I)), GENERIQUE)
