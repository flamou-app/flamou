"""Le rapport de panne : de quoi se faire aider sans rien dévoiler.

Il n'est écrit que si l'utilisateur le demande, il s'affiche en entier avant d'être copié, et Flamou ne l'envoie nulle part.
On y met des états et des erreurs, jamais une conversation, un souvenir ou un nom de fichier choisi par l'utilisateur ; puis
nettoyer() retire ce qui aurait pu s'y glisser par un message d'erreur : clés, jetons, mots de passe, adresses, nom, dossier.

L'idée et une partie des formes de clés viennent de Roamies (https://github.com/KenKaiii/Roamies, AGPL-3.0, diagnostics.mjs).
"""

import getpass
import json
import os
import platform
import re
import socket
import subprocess
from pathlib import Path

from . import sensibles, systeme
from .fichiers import maintenant
from .produit import PRODUIT

LIGNES_MOTEUR = 40
ERREURS = 12

# Chaque forme garde ce qui aide à comprendre (« une clé était ici ») et retire la valeur.
FORMES = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), "[clé privée retirée]"),
    (re.compile(r"\b(?:sk|pk|rk|xai|gsk|hf|r8|glpat|npm|pypi|tskey)[-_][A-Za-z0-9_\-]{8,}"), "[clé retirée]"),
    (re.compile(r"\bAIza[A-Za-z0-9_\-]{20,}"), "[clé retirée]"),
    (re.compile(r"\b(?:gh[opsur]_|github_pat_|xox[abposr]-|AKIA)[A-Za-z0-9_\-]{10,}"), "[clé retirée]"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{6,}\.[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]*)?"), "[jeton retiré]"),
    (re.compile(r"\b(Bearer|Basic|Token)\s+[A-Za-z0-9._~+/=\-]{6,}", re.I), r"\1 [retiré]"),
    (re.compile(r"(://)[^/\s:@]+:[^/\s@]+@"), r"\1[identifiants retirés]@"),
    (re.compile(r"""((?:api[_-]?key|apikey|access[_-]?token|token|jeton|secret|password|passwd|mot[ _]de[ _]passe|mdp|pwd|cl[ée]|cookie|authorization|session)["']?\s*[:=]\s*)(?:"[^"\n]*"|'[^'\n]*'|[^\s,;&)}\]]+)""", re.I),
     r"\1[retiré]"),
    (re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+"), "[adresse mail]"),
    (re.compile(r"(https?://[^\s?#\"'<>]+)[?#][^\s\"'<>]+"), r"\1?[retiré]"),
    # Le journal du moteur date ses lignes « 12.34.567.890 I » : ce n'est pas une adresse.
    (re.compile(r"\b(?!\d{1,3}\.\d\d\.\d{3}\.\d{3} [A-Z] )(?!127\.0\.0\.1\b|0\.0\.0\.0\b)(?:\d{1,3}\.){3}\d{1,3}\b"), "[adresse IP]"),
    (re.compile(r"\b(?:[0-9a-f]{1,4}:){4,7}[0-9a-f]{0,4}\b", re.I), "[adresse IP]"),
    (re.compile(r"\b[a-z0-9\-]+\.[a-z0-9\-]+\.ts\.net\b", re.I), "[adresse Tailscale]"),
    (re.compile(r"(?<![\w.+])(?:\+\d{2}|0)[ .\-]?\d(?:[ .\-]?\d{2}){4}(?!\w)"), "[numéro de téléphone]"),
    # Une longue suite sans espace, lettres et chiffres mêlés : on ne sait pas ce que c'est, donc on la retire.
    (re.compile(r"(?<![\w/.\-])(?=[A-Za-z0-9+/_\-]*\d)(?=[A-Za-z0-9+/_\-]*[A-Za-z])[A-Za-z0-9+_\-]{32,}={0,2}(?![\w/.])"), "[suite retirée]"),
)


# Une page fermée ou un redémarrage : ces erreurs n'en sont pas.
ARRET_NORMAL = re.compile(r"^(?:[\w.]+\.)?(?:CancelledError|WouldBlock|KeyboardInterrupt)\b")


def _mots_prives(noms=()) -> list[str]:
    mots = [str(n) for n in noms if n]
    for lire in (getpass.getuser, socket.gethostname):
        try:
            mots.append(lire())
        except Exception:                    # noqa: BLE001 — pas de compte nommé, pas de nom de machine
            continue
    return sorted({m.strip() for m in mots if len(m.strip()) >= 3 and m.strip().lower() not in ("root", "localhost", "user")},
                  key=len, reverse=True)


def nettoyer(texte: str, noms=()) -> str:
    """Le texte, sans rien qui ouvre un compte ou dise qui est l'utilisateur."""
    t = str(texte)
    maison = str(Path.home())
    for forme in {maison, maison.replace("\\", "\\\\"), maison.replace("\\", "/")}:
        if len(forme) > 3:
            t = t.replace(forme, "~")
    t = re.sub(r"((?:/|[A-Za-z]:\\+)(?:home|Users)[/\\]+)[^/\\\s\"':]+", r"\1[utilisateur]", t)
    for forme, a_la_place in FORMES:
        t = forme.sub(a_la_place, t)
    for nom, forme, controle in sensibles.FORMES:
        t = forme.sub(lambda m, nom=nom, controle=controle: f"[{nom} retiré]" if controle(m[0]) else m[0], t)
    for mot in _mots_prives(noms):
        t = re.sub(rf"(?<!\w){re.escape(mot)}(?!\w)", "[nom]", t, flags=re.I)
    return t


def _traces_du_service() -> list[str]:
    """Les dernières erreurs du programme, quand il tourne en service (Linux) ou écrit son journal (application)."""
    texte = ""
    f = systeme.dossier_programme() / "journal.txt"
    try:
        if os.environ.get("INVOCATION_ID") and not systeme.WINDOWS:
            # Par service et non par numéro de programme : la panne a pu arrêter celui d'avant.
            unite = Path("/proc/self/cgroup").read_text(encoding="utf-8").strip().rsplit("/", 1)[-1]
            if not unite.endswith(".service"):
                return []
            r = systeme.courir(["journalctl", "--user", "-q", "-o", "cat", "-n", "3000", "--unit", unite],
                               capture_output=True, text=True, timeout=8)
            texte = r.stdout
        elif f.exists():
            with open(f, "rb") as flux:
                flux.seek(max(0, f.stat().st_size - 200_000))
                texte = flux.read().decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return []
    return traces(texte)


def traces(texte: str, n: int = 3) -> list[str]:
    """Les n dernières erreurs Python : où elles sont arrivées et de quelle sorte. Le code cité n'aide personne à te connaître,
    mais le message d'une erreur peut reprendre un bout de conversation : il est coupé court."""
    out, en_cours = [], None
    for ligne in texte.splitlines():
        if ligne.lstrip().startswith("Traceback (most recent call last)"):
            en_cours = []
        elif en_cours is not None:
            if ligne[:1].isspace() or not ligne:
                if ligne.lstrip().startswith("File "):
                    en_cours.append(ligne.strip())
            else:
                out.append("\n".join([*en_cours[-6:], _court(ligne)]))
                en_cours = None
    return [x for x in out if not ARRET_NORMAL.search(x.rsplit("\n", 1)[-1])][-n:]


def _court(erreur: str, n: int = 160) -> str:
    e = " ".join(str(erreur).split())
    return e if len(e) <= n else e[:n] + "…"


def _go(octets) -> str:
    return f"{(octets or 0) / 1024 ** 3:.0f} Go"


class Rapport:
    def __init__(self, g, orch=None):
        self.g, self.orch = g, orch

    def _programme(self) -> list[str]:
        from .application import paquet
        v = paquet().get("version")
        if not v:                            # lancé depuis le code source
            try:
                projet = (Path(__file__).parent.parent / "pyproject.toml").read_text(encoding="utf-8")
                v = re.search(r'^version = "([^"]+)"', projet, re.M)[1] + " (code source)"
            except (OSError, TypeError):
                v = None
        return [f"Version : {v or 'inconnue'}", f"Python : {platform.python_version()}",
                f"Langue : {self.g.reglages.langue()}", f"File d'attente : {self.orch.etat if self.orch else 'à l’arrêt'}"]

    def _pc(self) -> list[str]:
        m = self.g.ia.machine() if self.g.ia else {}
        carte = m.get("carte") or {}
        bureau = os.environ.get("XDG_CURRENT_DESKTOP", ""), os.environ.get("XDG_SESSION_TYPE", "")
        return [f"Système : {platform.system()} {platform.release()}" + (f" ({' '.join(filter(None, bureau))})" if any(bureau) else ""),
                f"Processeur : {m.get('processeur', '?')} ({m.get('coeurs', '?')} cœurs)",
                f"Mémoire : {_go(m.get('memoire'))}, libre {_go(m.get('memoire_libre'))}",
                f"Carte graphique : {carte.get('nom', 'aucune')}" + (f", {_go(carte.get('memoire'))}" if carte else ""),
                f"Place libre sur le disque : {_go(m.get('disque_libre'))}"]

    def _ia(self) -> list[str]:
        ia, claude = self.g.ia, self.g.claude
        if ia is None:
            return ["IA indisponible"]
        c = ia.config()
        out = [f"Modèle de ce PC : {ia.nom_local() or 'aucun'}", f"Répond : {'oui' if self.g.llm.sante() else 'non'}",
               f"Moteur de {PRODUIT} : {ia.moteur.etat}" + (f" ({ia.moteur.erreur})" if ia.moteur.erreur else ""),
               f"Lancé par : {'une autre application (' + str(c['source'].get('genre')) + ')' if c.get('source') else 'un script' if c.get('script_principal') else PRODUIT}",
               f"IA par clé prêtes : {', '.join(f for f in (c.get('externes') or {}) if ia.pret(f)) or 'aucune'}"]
        if claude is not None and claude.secours is not None:
            s = claude.secours.config()
            out.append(f"Secours : {s['choix'] or 'aucun'}{' (sans demander)' if s['sans_demander'] else ''}")
        return out

    def _erreurs(self) -> list[str]:
        """Les travaux ratés : leur sorte et leur erreur. Ni la demande, ni la conversation."""
        out = []
        for r in self.g.base.tous("SELECT type, resultat, maj_le FROM file WHERE etat='echec' ORDER BY id DESC LIMIT ?", (ERREURS,)):
            try:
                e = json.loads(r["resultat"] or "{}").get("erreur", "")
            except (ValueError, AttributeError):
                e = ""
            out.append(f"{str(r['maj_le'])[:16]} · {r['type']} · {_court(e) or 'sans détail'}")
        return out

    def texte(self) -> str:
        parties = [("Programme", self._programme), ("PC", self._pc), ("IA", self._ia), ("Travaux ratés", self._erreurs),
                   ("Erreurs du programme", _traces_du_service),
                   ("Fin du journal du modèle", lambda: self.g.ia.moteur.dernieres_lignes(LIGNES_MOTEUR).splitlines() if self.g.ia else [])]
        blocs = [f"# Rapport de panne {PRODUIT}\n\nFait le {maintenant()[:16]}, sur demande."]
        for titre, lire in parties:
            try:
                lignes = lire()
            except Exception as e:           # noqa: BLE001 — une partie illisible est justement ce qu'on veut savoir
                lignes = [f"illisible : {type(e).__name__}: {_court(e)}"]
            blocs.append(f"## {titre}\n\n" + ("\n".join(f"- {x}" if "\n" not in x else "```\n" + x + "\n```" for x in lignes if x.strip()) or "Rien."))
        noms = [self.g.reglages.utilisateur()["nom"]] if self.g.reglages else []
        return nettoyer("\n\n".join(blocs) + "\n", noms)
