"""Renfort Claude : pour un gros travail, un agent peut demander de l'aide à Claude Code.

Uniquement Claude Code en ligne de commande avec l'abonnement de l'utilisateur (pas de clé API, aucune
dépense en plus). Désactivé par défaut, réservé aux agents listés, plafonné par jour, et lancé
seulement dans la copie séparée de la tâche. Chaque appel va au journal d'audit avec sa raison.

Réglages : donnees/renfort.yaml.
"""

import json
import subprocess
import time
from datetime import date
from pathlib import Path

import yaml

from .base import Base
from .claude import env_abonnement
from .fichiers import ecrire_atomique
from .systeme import claude_code, courir, sans_cmd

EXEMPLE = """\
# Renfort Claude (Claude Code avec l'abonnement de l'utilisateur). Désactivé tant que actif: false.
actif: false
commande: ""        # vide : Claude Code est cherché sur ce PC
agents: [developpeur]
max_par_jour: 10
delai_s: 1200
# Outils que Claude Code peut utiliser dans la copie de la tâche (jamais git push, jamais hors du dossier).
outils: "Read,Edit,Write,Glob,Grep,Bash(git status:*),Bash(git diff:*)"
"""


class Renfort:
    def __init__(self, donnees: Path, base: Base):
        self.fichier = donnees / "renfort.yaml"
        self.base = base

    def config(self) -> dict:
        if not self.fichier.exists():
            return {"actif": False}
        return yaml.safe_load(self.fichier.read_text(encoding="utf-8")) or {"actif": False}

    def creer_exemple(self) -> None:
        if not self.fichier.exists():
            ecrire_atomique(self.fichier, EXEMPLE)

    def appels_du_jour(self) -> int:
        return self.base.un("SELECT COUNT(*) AS n FROM audit WHERE outil='demander_claude' AND cree_le LIKE ? "
                            "AND resultat NOT LIKE '%\"erreur\"%'", (date.today().isoformat() + "%",))["n"]

    def demander(self, agent: str, dossier: Path, demande: str) -> dict:
        c = self.config()
        if not c.get("actif"):
            raise ValueError("le renfort Claude est désactivé (l'utilisateur peut l'activer dans renfort.yaml)")
        if agent not in (c.get("agents") or []):
            raise ValueError("tu n'as pas droit au renfort Claude")
        if self.appels_du_jour() >= int(c.get("max_par_jour", 10)):
            raise ValueError("plafond d'appels à Claude atteint pour aujourd'hui")
        debut = time.monotonic()
        try:
            # La demande passe par l'entrée, jamais en argument : sous Windows, un argument peut être relu par cmd.exe.
            r = courir([*sans_cmd(claude_code(c.get("commande"))), "-p", "--output-format", "json",
                        "--permission-mode", "acceptEdits", "--allowedTools", c.get("outils", "Read,Glob,Grep")],
                       input=demande, cwd=dossier, env=env_abonnement(), capture_output=True, text=True,
                               timeout=int(c.get("delai_s", 1200)))
        except subprocess.TimeoutExpired:
            raise ValueError("Claude n'a pas fini dans le délai")
        except FileNotFoundError:
            raise ValueError("Claude Code est introuvable sur ce PC")
        try:
            d = json.loads(r.stdout)
        except json.JSONDecodeError:
            raise ValueError(f"réponse illisible de Claude : {(r.stderr or r.stdout)[:300]}")
        return {"reponse": str(d.get("result", ""))[:6000], "erreur_claude": bool(d.get("is_error")),
                "duree_s": round(time.monotonic() - debut), "tours": d.get("num_turns")}
