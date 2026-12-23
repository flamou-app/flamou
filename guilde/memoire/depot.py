"""Dépôt git des données : chaque changement de mémoire est un commit, annulable."""

from pathlib import Path

from .. import systeme
from ..produit import PRODUIT
from ..fichiers import ecrire_atomique, verrou

IGNORE = """# Base de travail (messages, file d'attente) : sauvegardée à part, pas dans git
guilde.sqlite*
*.lock
.*.tmp
# Copies de travail des dépôts de code (chacune est déjà un dépôt git) et images des outils
copies/
mcp-images/
# Dernière liste d'outils connue de chaque application (gardée quand l'application est fermée)
mcp-listes/
# Fichiers importés (exports de conversations bruts) : seuls les faits validés entrent en mémoire
imports/
# Pièces jointes (photos, PDF, fichiers) et leurs copies dans les dossiers partagés
pieces/
pieces-jointes/
# Copies des pages web surveillées, dossier de travail de Claude Code (vidé après chaque réponse)
pages/
claude-travail/
# Sauvegardes complètes (elles contiennent déjà tout le reste)
sauvegardes/
.a-restaurer.json
.espace.json
.serveur.json
# Bac à sable : téléchargements et dossier de travail des commandes des agents
bac/
# États du modèle local déjà lus (reserve.py) : refaits au besoin
reserve/
"""


class Depot:
    def __init__(self, dossier: Path):
        self.dossier = dossier
        self._verrou = dossier / ".ecriture.lock"

    def _git(self, *args, verifier=True) -> str:
        # autocrlf : git pour Windows changerait les fins de ligne des fiches en les rétablissant.
        r = systeme.courir(["git", "-C", str(self.dossier), "-c", "core.autocrlf=false", *args], capture_output=True, text=True)
        if verifier and r.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)} : {r.stderr.strip()}")
        return r.stdout

    def initialiser(self) -> None:
        self.dossier.mkdir(parents=True, exist_ok=True)
        if not (self.dossier / ".git").exists():
            self._git("init", "-q", "-b", "main")
            self._git("config", "user.name", PRODUIT)
            self._git("config", "user.email", "guilde@localhost")
        actuel = (self.dossier / ".gitignore").read_text() if (self.dossier / ".gitignore").exists() else ""
        manquant = [l for l in IGNORE.splitlines() if l and not l.startswith("#") and l not in actuel.splitlines()]
        if manquant:
            ecrire_atomique(self.dossier / ".gitignore", actuel.rstrip("\n") + ("\n" if actuel else "") + "\n".join(manquant) + "\n")

    def enregistrer(self, message: str) -> str | None:
        """Commit de tout ce qui a changé ; renvoie l'identifiant court, ou None si rien n'a changé.
        Un échec ne fait jamais tomber le travail en cours : il est noté, le prochain commit rattrapera."""
        try:
            with verrou(self._verrou):
                self._git("add", "-A")
                if not self._git("status", "--porcelain"):
                    return None
                self._git("commit", "-q", "-m", message)
                return self._git("rev-parse", "--short", "HEAD").strip()
        except RuntimeError as e:
            print(f"{PRODUIT} : enregistrement git de la mémoire impossible ({e})", flush=True)
            return None

    def historique(self, n: int = 20) -> list[tuple[str, str, str]]:
        sortie = self._git("log", f"-{n}", "--format=%h\t%ad\t%s", "--date=format:%d/%m %H:%M", verifier=False)
        return [tuple(l.split("\t", 2)) for l in sortie.splitlines() if l.count("\t") >= 2]

    def annuler(self, commit: str) -> str:
        """Annule un commit précis en créant un commit inverse (l'historique reste complet)."""
        with verrou(self._verrou):
            self._git("revert", "--no-edit", commit)
            return self._git("rev-parse", "--short", "HEAD").strip()
