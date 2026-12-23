"""Réglages de Guilde. Tout se change par variables d'environnement, rien n'est caché ailleurs."""

import os
from dataclasses import dataclass
from pathlib import Path

from . import emplacement, systeme

RACINE = Path(__file__).resolve().parent.parent
FICHIER_REGLAGES = systeme.dossier_reglages() / "env"


def charger_reglages(fichier: Path = FICHIER_REGLAGES) -> None:
    """Lit le fichier « env » des réglages (celui du service), sans écraser une variable déjà définie."""
    if not fichier.exists():
        return
    for ligne in fichier.read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if ligne and not ligne.startswith("#") and "=" in ligne:
            cle, _, valeur = ligne.partition("=")
            os.environ.setdefault(cle.strip(), valeur.strip())


PROGRAMME = Path(__file__).resolve().parent
PART_D_UN_AGENT = 0.75      # le reste : la réponse, et les petits appels annexes
MODELES_AGENTS = PROGRAMME / "modeles-agents"
PACKS = PROGRAMME / "packs"           # facultatifs : installés seulement à la demande (packs.py)


@dataclass
class Config:
    donnees: Path
    url_llm: str = "http://127.0.0.1:8091"
    # Budget de contexte par agent (tokens). Le plafond est un choix de vitesse, pas une limite du serveur :
    # réserve de 65 536 partagée entre 4 slots en mode normal (vision), 131 072 en mode grand contexte.
    # Cible ~16 000, compactage avant 32 000 ; en mode grand, plafond relevé (relecture froide plus longue).
    plafond_tokens: int = 32000
    plafond_grand_tokens: int = 64000
    grand_contexte: bool = False        # suivi par ModeLocal (guilde/modes.py)
    contexte_local: int | None = None   # contexte du modèle en service : un petit contexte abaisse le plafond
    seuil_compactage: float = 0.75
    # Au compactage, les derniers échanges gardés mot pour mot.
    garder_fin_tokens: int = 4000
    # Réchauffage découpé : ~4 000 tokens ≈ 15 s de lecture par morceau.
    tranche_rechauffage: int = 4000
    # Plafond de sécurité d'appels d'outils par tour (contre un emballement seulement) : le travail normal ne
    # l'atteint pas. L'agent s'arrête avant s'il tourne en rond ; conversation pleine : allégée, il continue (agent.py).
    max_appels_outils: int = 150
    souvenirs_par_tour: int = 4

    @classmethod
    def depuis_env(cls) -> "Config":
        cfg = cls(donnees=emplacement.trouver(RACINE))
        cfg.url_llm = os.environ.get("GUILDE_URL_LLM", cfg.url_llm).rstrip("/")
        if "GUILDE_PLAFOND" in os.environ:
            cfg.plafond_tokens = int(os.environ["GUILDE_PLAFOND"])
        if "GUILDE_GARDER_FIN" in os.environ:
            cfg.garder_fin_tokens = int(os.environ["GUILDE_GARDER_FIN"])
        return cfg

    @property
    def plafond(self) -> int:
        p = self.plafond_grand_tokens if self.grand_contexte else self.plafond_tokens
        return min(p, int(self.contexte_local * PART_D_UN_AGENT)) if self.contexte_local else p

    @property
    def seuil_tokens(self) -> int:
        return int(self.plafond * self.seuil_compactage)
