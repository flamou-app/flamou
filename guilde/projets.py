"""Travail des agents dans un dépôt de code (ex. ~/Projets/mon-site), sans jamais toucher à la copie de l'utilisateur.

Chaque fil de travail (une tâche) a sa propre copie git séparée (« worktree ») sur une branche
guilde/… : l'agent y lit, écrit, lance des commandes et fait ses commits. Rien n'est jamais poussé,
fusionné ni basculé dans la copie de l'utilisateur : la fusion reste sa décision.

Commandes : bash, dans la copie, enfermée dans le bac à sable (bac.py) : elle voit cette copie, les outils installés et ce que
l'utilisateur a ouvert à l'agent, rien d'autre de ses fichiers. Pousser, fusionner, changer de branche restent à l'utilisateur.
Les commandes git de Guilde qui peuvent lancer un programme du dépôt (crochets, filtres) y tournent aussi.

Un agent ajoute lui-même un dépôt à ses projets (projet_ajouter) : il travaille dans sa copie, rien ne change chez
l'utilisateur. Un dépôt GitHub (adresse https://github.com/…) est d'abord cloné dans ~/Depots.

Gros dépôt : la carte (donnees/cartes/<projet>/) arrive avec projet_lister ; listes, recherches et lectures disent toujours
quand elles ne montrent pas tout.

GitHub : un agent propose son travail par une demande de fusion (projet_pr). Guilde envoie alors sa branche guilde/…
et elle seule, jamais forcée, puis ouvre la demande ; fusionner (souvent : mettre en ligne) reste à l'utilisateur. Le jeton
vient du trousseau (« github », ou « github:<projet> ») : il n'est jamais montré à l'agent ni écrit dans le dépôt.

Réglages : donnees/projets.yaml.
"""

import base64
import fnmatch
import html
import os
import re
import shutil
import subprocess
import threading
import tempfile
import unicodedata
from contextlib import contextmanager
from pathlib import Path

import httpx
import yaml

from .produit import PRODUIT
from . import bac, depot_enferme, systeme
from .fichiers import ecrire_atomique

EXEMPLE = """\
# Dépôts de code où les agents peuvent travailler (chacun dans sa copie séparée, branche guilde/…).
# Exemple (enlève les « # » pour t'en servir, ou demande à un agent d'ajouter le dépôt) :
# mon-site:
#   chemin: ~/Projets/mon-site
#   agents: [developpeur]
#   partages: [node_modules]      # installés une fois, reliés dans chaque copie
"""

INTERDIT_GIT = ("push", "pull", "fetch", "merge", "rebase", "reset", "checkout", "switch", "remote", "worktree",
                "branch -D", "branch -d", "clean", "gc", "filter-branch", "config")
_GIT_INTERDIT = re.compile(r"(?:^|[;&|(\s])git\s+(?:-C\s+\S+\s+)?(?:" + "|".join(re.escape(x) for x in INTERDIT_GIT) + r")\b")
# Envoyer ou fusionner par un autre chemin que projet_pr (valable aussi dans le terminal) : sur un dépôt relié à un
# hébergeur, arriver sur la branche principale met en ligne.
_ENVOI = re.compile(r"\bgit\s+(?:(?:-[cC]\s+\S+|--?\S+)\s+)*(?:push|send-pack)\b|\bgh\s+(?:pr\s+merge|repo\s+sync|api)\b")
_GITHUB = re.compile(r"^(?:https://(?:[^@/]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)"
                     r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")
API_GITHUB = "https://api.github.com"


ENVOI_RESERVE = ("envoyer ou fusionner sur GitHub ne passe pas par une commande : enregistre avec projet_commit "
                 "puis propose ton travail avec projet_pr (l'utilisateur fusionne)")


def verifier_envoi(commande: str) -> None:
    """Dit tout de suite quoi faire à la place. Ce n'est pas la protection : une commande s'écrit de mille façons. La
    protection est dans systeme.env_commande : git n'a ni identifiants ni adresse où envoyer."""
    if _ENVOI.search(commande):
        raise ValueError(ENVOI_RESERVE)


# Ce qu'une commande va chercher dehors. Pas un filtre de sécurité (une commande se cache facilement) : il sert à marquer
# la conversation quand un agent de bonne foi lit une page avec curl plutôt qu'avec le navigateur.
_INTERNET = re.compile(r"(?:^|[\s;&|(`$'\"/])(?:curl|wget|aria2c|lynx|w3m|links|elinks|httpie|xh|ssh|scp|sftp|rsync|nc|ncat|telnet|"
                       r"gh|yt-dlp|iwr|irm|Invoke-WebRequest|Invoke-RestMethod|Start-BitsTransfer|curl\.exe)\s|\bgit\s+(?:-\S+\s+\S+\s+)*(?:clone|fetch|pull|ls-remote)\b"
                       r"|\b(?:https?|ftp)://(?!localhost\b|127\.|\[::1\]|0\.0\.0\.0)", re.I)
_ICI = re.compile(r"\bhttps?://(?:localhost|127\.[\d.]+|\[::1\]|0\.0\.0\.0)\b", re.I)


def va_sur_internet(commande: str) -> bool:
    if not _INTERNET.search(commande):
        return False
    # « curl http://localhost:3000 » : le programme que l'agent est en train de tester, pas Internet.
    return not (_ICI.search(commande) and not _INTERNET.search(re.sub(r"\b(?:curl|wget)\s", "", _ICI.sub("", commande))))


AIDE_SUDO = ("Cette commande demande les droits administrateur et le mot de passe de l'utilisateur : un agent ne le tape "
             "jamais. Donne à l'utilisateur la commande exacte à lancer dans son terminal, ou demande-lui d'autoriser cette "
             "commande sans mot de passe (sudoers).")


SANS_SUDO = "sudo() { command sudo -n \"$@\"; }\n"          # jamais d'attente de mot de passe

AIDE_ADMIN = ("Cette commande demande les droits d'administrateur de Windows. Un agent ne les prend jamais lui-même : pour les "
              "demander, lance-la avec Start-Process powershell -Verb RunAs -Wait -ArgumentList '…'. Windows montre alors sa "
              "fenêtre, que l'utilisateur accepte ou refuse lui-même (préviens-le d'abord ; tu ne verras pas ce qu'elle "
              "affiche : écris le résultat dans un fichier pour le relire). Ou donne-lui la commande exacte.")
_ADMIN = re.compile(r"Access is denied|Accès refusé|requires elevation|requiert une élévation|nécessite une élévation|"
                    r"run as administrator|en tant qu.administrateur|0x80070005|UnauthorizedAccess|SecurityException|"
                    r"demandé non autorisé|is not allowed", re.I)


def executer_enferme(commande: str, dossier: Path | str, delai: int, acces: "bac.Acces", donnees: Path, agent: str, montages=(),
                     transmettre=()) -> dict:
    """Lance une commande bash dans le bac à sable (bac.py). Rend aussi « internet » (elle y est allée) et « hors_bac » (les
    dossiers qu'elle demandait et ne voit pas)."""
    if not commande.strip():
        raise ValueError("commande vide")
    r = bac.lancer(["bash", "-c", SANS_SUDO + commande], dossier, delai, acces, donnees, agent, montages, transmettre)
    aide, hors = bac.expliquer(commande, r, acces)
    out = _rendu(r["code"], r["sortie"], r["erreurs"], delai)
    if systeme.NULLE_PART in r["erreurs"]:
        aide = ENVOI_RESERVE
    return {**out, **({"aide": aide} if aide else {}), "internet": bool(r["hotes"]), "hors_bac": hors}


def _rendu(code, sortie: str, erreurs: str, delai: int) -> dict:
    if code is None:
        return {"code": None, "erreur": f"délai de {delai} s dépassé (commande arrêtée)", "sortie": sortie[-MAX_SORTIE:]}
    tout = (sortie + ("\n" + erreurs if erreurs else "")).strip()
    return {"code": code, "sortie": tout[-MAX_SORTIE:], "tronque": len(tout) > MAX_SORTIE}


def executer_sur_le_pc(commande: str, dossier: Path, delai: int, transmettre=(), session: bool = True) -> dict:
    """Lance une commande HORS du bac à sable, avec les droits de l'utilisateur (« Tout le PC », ou une carte acceptée),
    sans entrée clavier (rien ne reste bloqué sur une question) : bash sous Linux, sudo sans mot de passe ; PowerShell sous
    Windows, les droits d'administrateur seulement par la fenêtre de Windows, que l'utilisateur accepte lui-même.
    Elle ne voit ni les clés du PC ni de quoi envoyer du code en ligne (systeme.py)."""
    if not commande.strip():
        raise ValueError("commande vide")
    if systeme.WINDOWS:
        code, sortie, erreurs = systeme.lancer(systeme.powershell(commande), dossier, delai, systeme.env_commande(transmettre, session))
        erreurs = systeme.texte_powershell(erreurs)
        out = _rendu(code, sortie, erreurs, delai)
        if code and systeme.NULLE_PART in erreurs:
            out["aide"] = ENVOI_RESERVE
        elif code and _ADMIN.search(erreurs):
            out["aide"] = AIDE_ADMIN
        return out
    env = {**systeme.env_commande(transmettre, session), "DEBIAN_FRONTEND": "noninteractive", "SUDO_ASKPASS": "/bin/false"}
    code, sortie, erreurs = systeme.lancer(systeme.bash(SANS_SUDO + commande), dossier, delai, env)
    out = _rendu(code, sortie, erreurs, delai)
    if code and re.search(r"sudo: (a password is required|un mot de passe est nécessaire)|sudo:.*password", erreurs):
        out["aide"] = AIDE_SUDO
    elif systeme.NULLE_PART in erreurs:
        out["aide"] = ENVOI_RESERVE
    return out


MAX_LIGNES = 400
MAX_SORTIE = 8000
MAX_LECTURE = 20_000         # caractères par lecture : au-delà, un seul fichier remplirait la conversation
MAX_LIGNE = 3000
DEBUT_LONG = 100             # un long fichier lu sans préciser : son début et son plan, pas 400 lignes au hasard
MAX_TROUVES = 60
MAX_DECRITS = 120            # fichiers décrits un par un (taille, première phrase)
MAX_FICHIERS = 150
MAX_PLAN = 160
CARTE = "_carte"             # dossier fictif : les fiches de la carte, rangées chez Guilde et pas dans le dépôt
_CODE = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".sh", ".css", ".html", ".sql", ".c", ".cpp", ".h", ".rs", ".go"}


def _rang(f: str) -> tuple:
    test = bool(re.search(r"(^|/)(tests?|__tests__|e2e)/|(^|/)test_|[._]test\.", f))
    return (1 if test else 0 if Path(f).suffix in _CODE else 2), f


def _autour(ligne: str, texte: str, large: int = 240) -> str:
    ligne = ligne.strip()
    if len(ligne) <= large:
        return ligne
    i = max(0, ligne.lower().find(texte.lower()) - large // 3)
    return ("…" if i else "") + ligne[i:i + large] + ("…" if i + large < len(ligne) else "")


def decrire(dossier: Path, f: str) -> str:
    """« chemin (120 lignes) — première phrase du fichier »."""
    if Path(f).suffix not in _CODE | {".md"} or (dossier / f).is_symlink():      # un lien peut mener hors du projet
        return f
    try:
        texte = (dossier / f).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return f
    tete, phrase = texte[:1500].lstrip(), None
    if f.endswith(".py"):
        phrase = re.match(r'(?:#[^\n]*\n\s*)*[rR]?(?:"""|\'\'\')\s*(.+)', tete)
    elif f.endswith(".md"):
        phrase = re.match(r"#+\s*(.+)", tete)
    else:
        phrase = re.match(r"(?:/\*+[\s*]*|//+\s*)(?!\s*(?:eslint|global|@))(.+)", tete)
    mots = re.sub(r"""\s*(?:\*/|\"""|\'\'\').*$""", "", phrase.group(1)).strip()[:110] if phrase else ""
    if not re.search(r"[^\W\d_]{2}", mots):
        mots = ""
    return f"{f} ({len(texte.splitlines())} lignes)" + (f" — {mots}" if mots else "")


def plan(suffixe: str, lignes: list[str]) -> list[str]:
    """Les repères d'un long fichier : fonctions, classes, routes ou titres, avec leur ligne."""
    if suffixe == ".py":
        motif = re.compile(r"^( {0,4})(?:async def|def|class) (\w+)")
    elif suffixe in (".js", ".jsx", ".ts", ".tsx", ".mjs"):
        motif = re.compile(r"^( {0,2})(?:export )?(?:default )?(?:(?:async )?function\*? |class |const )(\w+)"
                           r"(?=\(| extends|\s*\{|\s*=\s*(?:async\s*)?(?:\(|\w+\s*=>|(?:React\.)?(?:memo|forwardRef|useCallback)\())")
    elif suffixe == ".md":
        motif = re.compile(r"^()##? (.+)")
    else:
        return []
    out, route = [], ""
    for i, l in enumerate(lignes, 1):
        if m := re.match(r"""@\w*(?:router|app)\w*\.(get|post|put|patch|delete|websocket)\(\s*["']([^"']*)""", l):
            route = f"{m.group(1).upper()} {m.group(2) or '/'} → "
        elif m := motif.match(l):
            out.append((len(m.group(1)), f"{i}: {route}{m.group(2)[:90]}"))
            route = ""
    if len(out) > MAX_PLAN:
        out = [x for x in out if x[0] == 0]
    textes = [t for _, t in out]
    return textes[:MAX_PLAN] + ([f"… et {len(textes) - MAX_PLAN} autres"] if len(textes) > MAX_PLAN else [])



def _marge(ligne: str) -> str:
    return ligne[:len(ligne) - len(ligne.lstrip(" \t"))]


def remplacer_decale(texte: str, ancien: str, nouveau: str) -> tuple[str | None, str]:
    """Un petit modèle recopie bien les mots et mal les espaces du début. Si le passage existe une seule fois à un
    décalage constant près, il est remplacé, avec la vraie indentation du fichier. Sinon : (None, quoi corriger)."""
    lignes, vieux = texte.split("\n"), ancien.strip("\n").split("\n")
    neuf = nouveau.strip("\n").split("\n") if nouveau.strip() else []
    nets, cherche = [l.strip() for l in lignes], [l.strip() for l in vieux]
    n = len(vieux)
    places = [i for i in range(len(lignes) - n + 1) if nets[i:i + n] == cherche]
    if len(places) > 1:
        return None, (f"ce passage apparaît {len(places)} fois (lignes {', '.join(str(i + 1) for i in places[:10])}) : "
                      "ajoute à ancien la ligne d'avant ou d'après, pour n'en viser qu'un")
    if places:
        i = places[0]
        couples = [(_marge(v), _marge(l)) for v, l in zip(vieux, lignes[i:i + n]) if v.strip()]
        # Première ligne recopiée sans sa marge (début pris au milieu de la ligne) : elle ne dit rien du décalage.
        entame = len(couples) > 1 and not couples[0][0] and bool(couples[0][1]) and len(set(map(tuple, couples))) > 1
        utiles = couples[1:] if entame else couples
        plus = {r[:len(r) - len(v)] if r.endswith(v) else None for v, r in utiles}
        moins = {v[:len(v) - len(r)] if v.endswith(r) else None for v, r in utiles}
        ajout = plus.pop() if len(plus) == 1 else None
        retrait = moins.pop() if len(moins) == 1 and ajout is None else None
        if ajout is not None or (retrait is not None and all(
                l.startswith(retrait) for l in neuf[1 if entame else 0:] if l.strip())):
            refaites = [l if not l.strip() else ajout + l if ajout is not None else l[len(retrait):] for l in neuf]
            if entame and neuf:
                refaites[0] = couples[0][1] + neuf[0].lstrip(" \t")
            return "\n".join(lignes[:i] + refaites + lignes[i + n:]), (
                f"fait, lignes {i + 1} à {i + n} : les espaces du début ne correspondaient pas au fichier, "
                "ton texte a été remis à la bonne indentation")
        return None, _vrai_passage("les mots sont bons, pas les espaces du début des lignes", lignes, i, n)
    # Aucun passage identique : montrer celui qui a le plus de lignes en commun.
    rang: dict[int, int] = {}
    for k, v in enumerate(cherche):
        if len(v) > 3:
            for j in (j for j, l in enumerate(nets) if l == v):
                rang[j - k] = rang.get(j - k, 0) + 1
    if not rang:
        return None, ("ce passage n'est pas dans le fichier (trouvé 0 fois) : relis l'endroit avec projet_lire, puis "
                      "recopie deux ou trois lignes seulement, sans les numéros")
    i = max(0, max(rang, key=lambda d: (rang[d], -d)))
    return None, _vrai_passage("le passage n'est pas exactement celui-là", lignes, i, n)


def _vrai_passage(quoi: str, lignes: list[str], i: int, n: int) -> str:
    vrai = "\n".join(f"{j:>5}│{l[:300]}" for j, l in enumerate(lignes[i:i + min(n, 30)], i + 1))
    return f"{quoi}. Voici ce que le fichier contient vraiment, à recopier sans les numéros ni la barre :\n{vrai}"


_VERROUS: dict[Path, threading.RLock] = {}        # une seule commande enfermée à la fois par copie : elles partagent ses objets git


class Projets:
    def __init__(self, donnees: Path):
        self.donnees = donnees
        self.fichier = donnees / "projets.yaml"
        self.racine_copies = donnees / "copies"
        self.racine_depots = Path.home() / "Depots"      # dépôts GitHub clonés par Guilde
        self.trousseau = None                            # trousseau.ouvrir_trousseau : jeton GitHub
        self.http = None                                 # transport httpx (tests)
        self.a_relire = lambda fil, projet: None         # relecture d'une PR : la branche d'où part la copie
        self.sur_pr = None                               # prévenu quand un agent ouvre ou complète une PR

    def config(self) -> dict:
        if not self.fichier.exists():
            return {}
        return yaml.safe_load(self.fichier.read_text(encoding="utf-8")) or {}

    def creer_exemple(self) -> None:
        if not self.fichier.exists():
            ecrire_atomique(self.fichier, EXEMPLE)

    def projets_pour(self, agent: str) -> list[str]:
        return [n for n, c in self.config().items() if agent in (c.get("agents") or [])]

    def _projet(self, nom: str, agent: str) -> dict:
        c = self.config().get(nom)
        if c is None:
            raise ValueError(f"projet inconnu : {nom} (disponibles : {', '.join(self.projets_pour(agent)) or 'aucun'})")
        if agent not in (c.get("agents") or []):
            raise ValueError(f"tu n'as pas accès au projet {nom} : demande à l'utilisateur")
        return c

    def _git(self, dossier: Path, *args, verifier=True, env: dict | None = None, delai: int = 120) -> str:
        if self._a_enfermer(dossier, args):
            r = self._enferme(dossier, lambda m: bac.lancer(["git", *args], dossier.resolve(), delai, bac.Acces(internet=False), self.donnees,
                                                            "_git", m))
            if verifier and r["code"] != 0:
                raise ValueError(f"git {' '.join(args)} : {(r['erreurs'] or r['sortie']).strip()[:300]}")
            return r["sortie"]
        r = systeme.courir(["git", "-C", str(dossier), *args], capture_output=True, text=True, timeout=delai,
                           env={**systeme.env_git(), **(env or {})})
        if verifier and r.returncode != 0:
            raise ValueError(f"git {' '.join(args)} : {r.stderr.strip()[:300]}")
        return r.stdout

    def _a_enfermer(self, dossier: Path, args: tuple) -> bool:
        """Dans la copie d'un agent, ces commandes peuvent lancer des programmes choisis par le dépôt : crochets, filtres,
        sous-dépôts. L'agent a pu les écrire : elles tournent dans le bac à sable, comme lui."""
        verbe = next((a for i, a in enumerate(args) if not a.startswith("-") and (i == 0 or args[i - 1] != "-c")), "")
        return verbe in ("add", "status", "commit", "checkout") and self._source(dossier) is not None and bac.bac_a_sable()

    def copie(self, nom: str, agent: str, fil: str) -> Path:
        """La copie séparée de ce fil (créée au premier usage depuis la branche courante de l'utilisateur)."""
        c = self._projet(nom, agent)
        source = Path(os.path.expanduser(c["chemin"]))
        etiquette = self._etiquette(fil)
        dossier = self.racine_copies / f"{nom}-{etiquette}"
        if not (dossier / ".git").exists():
            self.racine_copies.mkdir(parents=True, exist_ok=True)
            branche = f"guilde/{etiquette}"
            if self._git(source, "branch", "--list", branche).strip():
                self._git(source, "-c", "core.hooksPath=/dev/null", "worktree", "add", str(dossier), branche)
            else:
                relue = self.a_relire(fil, nom)
                if relue and self._git(source, "branch", "--list", relue).strip():
                    depart = ["--no-track", relue]
                else:
                    depart = self._depart(source, nom, c)
                self._git(source, "-c", "core.hooksPath=/dev/null", "worktree", "add", "-b", branche, str(dossier), *depart)
            self._partager(source, dossier, c.get("partages") or [])
        return dossier

    # --- bac à sable -------------------------------------------------------------------

    def _source(self, dossier: Path) -> tuple[Path, dict] | None:
        """Le dépôt de l'utilisateur d'où vient cette copie (le nom du projet le plus long qui correspond)."""
        if dossier.parent != self.racine_copies:
            return None
        possibles = [(Path(os.path.expanduser(str(c.get("chemin", "")))).resolve(), c) for n, c in
                     sorted(self.config().items(), key=lambda x: -len(x[0])) if dossier.name.startswith(f"{n}-")]
        if len(possibles) < 2:
            return possibles[0] if possibles else None
        for source, c in possibles:              # « site » et « site-prive » : c'est le dépôt qui connaît ses copies
            try:
                depot_enferme._etat_de_la_copie(depot_enferme.commun(source), dossier.resolve())
                return source, c
            except (ValueError, OSError):
                continue
        return None

    def _enferme(self, dossier: Path, faire):
        """faire(montages) dans le bac à sable, puis les commits et fichiers enregistrés rejoignent le vrai dépôt."""
        trouve = self._source(dossier)
        if trouve is None:
            raise ValueError(f"{dossier.name} : projet introuvable dans projets.yaml")
        source, c = trouve
        garde = self.donnees / "bac" / "_depots" / dossier.name
        with _VERROUS.setdefault(garde, threading.RLock()):
            montages = depot_enferme.vue(source, dossier, garde)
            # Installés une fois chez l'utilisateur : visibles, mais ce que la commande y écrit ne l'atteint pas.
            for p in [source / str(x) for x in c.get("partages") or []] + self._environnements_python(source):
                if p.is_dir() and source in p.resolve().parents:
                    montages.append(["couche", bac.chez_linux(p), bac.chez_linux(p)])
            try:
                return faire(montages)
            finally:
                depot_enferme.rapatrier(depot_enferme.commun(source), garde)

    @staticmethod
    def _environnements_python(source: Path) -> list[Path]:
        """Les « venv » du dépôt de l'utilisateur : ses agents lancent les tests avec (chemin complet)."""
        motifs = ("*/pyvenv.cfg", "*/*/pyvenv.cfg", "*/*/*/pyvenv.cfg")
        return [f.parent for m in motifs for f in source.glob(m) if "node_modules" not in f.parts]

    @staticmethod
    def _etiquette(fil: str) -> str:
        return re.sub(r"[^a-z0-9-]", "-", fil.lower()).strip("-")

    def _partager(self, source: Path, dossier: Path, chemins: list[str]) -> None:
        """Gros dossiers installés une fois (node_modules…) : un lien dans chaque copie, jamais dans un commit."""
        for p in chemins:
            lien = dossier / p
            if not (source / p).is_dir() or lien.exists() or systeme.est_lien(lien):
                continue
            lien.parent.mkdir(parents=True, exist_ok=True)
            systeme.lier_dossier(lien, source / p)
            if not self._git(dossier, "check-ignore", p, verifier=False).strip():
                exclus = Path(self._git(dossier, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()) / "info" / "exclude"
                exclus.parent.mkdir(exist_ok=True)
                with exclus.open("a", encoding="utf-8") as e:
                    e.write(f"\n/{p}\n")

    def _depart(self, source: Path, nom: str, c: dict) -> list[str]:
        """Dépôt GitHub : partir de la dernière version en ligne, sauf si l'utilisateur a des commits pas encore envoyés."""
        if not (depot := self.github(source)) or not self._jeton(nom):
            return []
        base = self._base(source, c)
        try:
            with self._a_l_ecart(source) as relais:
                self._git(relais, "fetch", "-q", f"https://github.com/{depot}.git", f"+refs/heads/{base}:refs/heads/{base}",
                          env=self._auth(nom), delai=600)
                self._git(source, "-c", "core.hooksPath=/dev/null", "fetch", "-q", str(relais),
                          f"+refs/heads/{base}:refs/remotes/origin/{base}", delai=600)
            self._git(source, "merge-base", "--is-ancestor", "HEAD", f"origin/{base}")
        except (ValueError, subprocess.SubprocessError):
            return []
        return ["--no-track", f"origin/{base}"]

    def nouveau_sujet(self, nom: str, agent: str, fil: str, sujet: str) -> dict:
        """Une PR = un sujet : branche neuve depuis la dernière version, ou retour sur celle d'un sujet commencé."""
        mots = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", sujet).encode("ascii", "ignore").decode().lower())
        mots = mots[:40].strip("-")
        if not mots:
            raise ValueError("sujet : deux ou trois mots (ex. « tva menus »)")
        c, dossier = self._projet(nom, agent), self.copie(nom, agent, fil)
        if self._git(dossier, "status", "--porcelain").strip():
            raise ValueError("changements pas encore enregistrés : projet_commit d'abord")
        branche = f"guilde/{self._etiquette(fil)}-{mots}"
        if self._git(dossier, "branch", "--list", branche).strip():
            self._git(dossier, "checkout", "-q", branche)
            return {"ok": True, "branche": branche, "info": "sujet déjà commencé : tu y reviens"}
        source = Path(os.path.expanduser(c["chemin"]))
        depart = self._depart(source, nom, c) or ["--no-track", self._git(source, "rev-parse", "HEAD").strip()]
        self._git(dossier, "checkout", "-q", "-b", branche, *depart)
        return {"ok": True, "branche": branche, "info": "branche neuve, depuis la dernière version"}

    # --- GitHub --------------------------------------------------------------------

    def github(self, dossier: Path) -> str | None:
        """« propriétaire/dépôt » si le dépôt vient de GitHub."""
        m = _GITHUB.match(self._git(dossier, "config", "--get", "remote.origin.url", verifier=False).strip())
        return f"{m.group(1)}/{m.group(2)}" if m else None

    def depot_github(self, c: dict) -> str | None:
        return self.github(Path(os.path.expanduser(str(c.get("chemin", "")))))

    def _jeton(self, nom: str) -> str | None:
        if self.trousseau is None:
            return None
        jeton = self.trousseau.lire(f"github:{nom}") or self.trousseau.lire("github")
        if not jeton:
            # Rangé sous un autre nom (« github-access-token »…) : accepté s'il n'y en a qu'un, jamais celui d'un autre projet.
            noms = [k for k in self.trousseau.lister() if k.startswith("github") and ":" not in k]
            jeton = self.trousseau.lire(noms[0]) if len(noms) == 1 else None
        return jeton.strip() if jeton else None

    def _auth(self, nom: str) -> dict:
        """Le jeton passe par l'environnement de git, pour github.com seulement : ni ligne de commande, ni fichier."""
        jeton = self._jeton(nom)
        if not jeton:
            raise ValueError(f"aucun jeton GitHub pour {nom} : l'utilisateur le range dans Permissions › Trousseau, sous le "
                             f"nom github:{nom} (dis-le-lui ; ne lui demande jamais le jeton dans la conversation)")
        code = base64.b64encode(f"x-access-token:{jeton}".encode()).decode()
        return {"GIT_CONFIG_COUNT": "2",
                "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
                "GIT_CONFIG_VALUE_0": f"Authorization: Basic {code}",
                "GIT_CONFIG_KEY_1": "credential.helper", "GIT_CONFIG_VALUE_1": ""}

    @contextmanager
    def _a_l_ecart(self, dossier: Path):
        """Un dépôt vide et jetable qui voit les commits de dossier, mais ni ses réglages ni ses hooks : une commande
        d'agent a pu les changer, et ils verraient passer le jeton."""
        commun = Path(self._git(dossier, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())
        with tempfile.TemporaryDirectory(prefix="guilde-envoi-") as t:
            relais = Path(t)
            self._git(relais, "init", "-q", "--bare", "--template=", ".")
            (relais / "objects" / "info").mkdir(parents=True, exist_ok=True)
            (relais / "objects" / "info" / "alternates").write_text(f"{commun / 'objects'}\n", encoding="utf-8", newline="\n")     # git n'y veut pas des fins de ligne de Windows
            if (commun / "shallow").exists():
                shutil.copy(commun / "shallow", relais / "shallow")
            yield relais

    def _base(self, dossier: Path, c: dict) -> str:
        """Branche visée par les demandes de fusion : « branche » dans projets.yaml, sinon celle de GitHub."""
        if c.get("branche"):
            return str(c["branche"])
        tete = self._git(dossier, "symbolic-ref", "--short", "refs/remotes/origin/HEAD", verifier=False).strip()
        return tete.removeprefix("origin/") or "main"

    def _api(self, nom: str, methode: str, chemin: str, **kw) -> httpx.Response:
        with httpx.Client(base_url=API_GITHUB, timeout=30, transport=self.http) as c:
            return c.request(methode, chemin, headers={
                "Authorization": f"Bearer {self._jeton(nom)}", "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28"}, **kw)

    def proposer(self, nom: str, agent: str, fil: str, titre: str, description: str) -> dict:
        """Envoie la branche guilde/… de ce fil et ouvre une demande de fusion (ou complète celle déjà ouverte)."""
        if not titre.strip() or not description.strip():
            raise ValueError("titre et description : ce qui change, pourquoi, et ce que tu as testé")
        titre, description = html.unescape(titre), html.unescape(description)     # le modèle écrit parfois « &amp; »
        c, dossier = self._projet(nom, agent), self.copie(nom, agent, fil)
        depot = self.github(dossier)
        if not depot:
            raise ValueError(f"{nom} n'est pas relié à GitHub (remote origin) : donne la branche à l'utilisateur")
        auth, base = self._auth(nom), self._base(dossier, c)
        branche = self._git(dossier, "branch", "--show-current").strip()
        if not branche.startswith("guilde/"):
            raise ValueError(f"branche « {branche or 'aucune'} » : seule ta branche guilde/… peut être proposée")
        if self._git(dossier, "status", "--porcelain").strip():
            raise ValueError("changements pas encore enregistrés : projet_commit d'abord")
        if self._git(dossier, "rev-list", "--count", f"origin/{base}..HEAD").strip() == "0":
            raise ValueError("ta branche ne contient aucun commit nouveau : rien à proposer")
        tete = self._git(dossier, "rev-parse", "HEAD").strip()
        with self._a_l_ecart(dossier) as relais:
            self._git(relais, "push", "-q", f"https://github.com/{depot}.git", f"{tete}:refs/heads/{branche}", env=auth,
                      delai=600)
        try:
            return self._ouvrir_pr(nom, agent, depot, branche, base, titre, description)
        finally:
            if self.sur_pr:
                self.sur_pr()

    def _ouvrir_pr(self, nom, agent, depot, branche, base, titre, description) -> dict:
        r = self._api(nom, "POST", f"/repos/{depot}/pulls", json={
            "title": titre.strip()[:200], "head": branche, "base": base,
            "body": f"{description.strip()}\n\n— Préparé par l'agent {agent} (Guilde)"})
        if r.status_code == 201:
            return {"ok": True, "pr": r.json()["html_url"], "branche": branche, "vers": base,
                    "info": "demande de fusion ouverte : l'utilisateur la relit et fusionne"}
        if r.status_code == 422:
            ouvertes = self._api(nom, "GET", f"/repos/{depot}/pulls", params={
                "head": f"{depot.split('/')[0]}:{branche}", "state": "open"})
            if ouvertes.status_code == 200 and ouvertes.json():
                return {"ok": True, "pr": ouvertes.json()[0]["html_url"], "branche": branche, "vers": base,
                        "info": "demande déjà ouverte : tes nouveaux commits y sont ajoutés (titre et description "
                                "inchangés)"}
        raise ValueError(f"branche {branche} envoyée, mais GitHub refuse la demande de fusion ({r.status_code}) : "
                         f"{r.text[:300]}")

    def _cloner(self, depot: str, nom: str) -> Path:
        if depot.split("/")[1] in (".", ".."):
            raise ValueError(f"adresse GitHub invalide : {depot}")
        cible = self.racine_depots / depot.split("/")[1]
        if (cible / ".git").exists():
            if (self.github(cible) or "").lower() != depot.lower():
                raise ValueError(f"{cible} existe déjà et vient d'ailleurs")
            return cible
        self.racine_depots.mkdir(parents=True, exist_ok=True)
        env = self._auth(nom) if self._jeton(nom) else None       # dépôt public : sans jeton
        try:
            self._git(self.racine_depots, "clone", "-q", f"https://github.com/{depot}.git", str(cible), env=env, delai=1800)
        except ValueError as e:
            raise ValueError(f"{e}. Dépôt privé : il faut un jeton GitHub, que l'utilisateur range dans Permissions › "
                             f"Trousseau sous le nom github:{nom}")
        return cible

    def _chemin(self, dossier: Path, chemin: str) -> Path:
        cible = (dossier / str(chemin).lstrip("/")).resolve()
        if cible != dossier.resolve() and dossier.resolve() not in cible.parents:
            raise ValueError("chemin hors du projet")
        morceaux = cible.relative_to(dossier.resolve()).parts
        if ".git" in (m.lower() for m in morceaux):          # Windows : .GIT est le même dossier
            raise ValueError("le dossier .git est interdit")
        systeme.verifier_chemin(morceaux)
        return cible

    # --- lecture -----------------------------------------------------------------

    def carte(self, nom: str) -> dict:
        """La carte d'un gros dépôt (donnees/cartes/<projet>/) : CARTE.md, et une fiche par partie."""
        base = self.donnees / "cartes" / nom
        if not (base / "CARTE.md").exists():
            return {}
        return {"carte": (base / "CARTE.md").read_text(encoding="utf-8"),
                "fiches": sorted(f"{CARTE}/{f.name}" for f in base.glob("*.md") if f.name != "CARTE.md")}

    def lister(self, dossier: Path, chemin: str = ".") -> dict:
        """Peu de fichiers : tous, avec leur taille et ce qu'ils font. Beaucoup : les sous-dossiers d'abord."""
        base = self._chemin(dossier, chemin)
        relatif = "" if base == dossier.resolve() else str(base.relative_to(dossier.resolve()))
        suivis = self._git(dossier, "-c", "core.quotePath=false", "ls-files", "--", relatif or ".").splitlines()
        if len(suivis) <= MAX_DECRITS:
            return {"fichiers": [decrire(dossier, f) for f in suivis]}
        debut = relatif + "/" if relatif else ""
        dossiers: dict[str, int] = {}
        directs = []
        for f in suivis:
            tete, _, reste = f.removeprefix(debut).partition("/")
            if reste:
                dossiers[tete] = dossiers.get(tete, 0) + 1
            else:
                directs.append(f)
        out = {"total": f"{len(suivis)} fichiers", "dossiers": [f"{debut}{d}/ ({n} fichiers)" for d, n in dossiers.items()],
               "fichiers": [decrire(dossier, f) for f in directs] if len(directs) <= MAX_DECRITS else directs[:MAX_FICHIERS],
               "info": "dossier trop grand pour tout montrer : rappelle projet_lister avec un de ces sous-dossiers, ou "
                       "projet_chercher"}
        if len(directs) > MAX_FICHIERS:
            out["coupe"] = f"{MAX_FICHIERS} fichiers montrés sur {len(directs)} : les autres existent, cherche avec projet_chercher"
        return out

    def lire(self, dossier: Path, chemin: str, debut: int | None = None, fin: int | None = None, nom: str = "") -> dict:
        if str(chemin).startswith("_cartes/"):            # faute courante du petit modèle
            chemin = CARTE + "/" + str(chemin).removeprefix("_cartes/")
        if str(chemin).startswith(CARTE + "/"):
            fiche = str(chemin).removeprefix(CARTE + "/")
            f = self.donnees / "cartes" / nom / fiche
            if not nom or not re.fullmatch(r"[\w-]+\.md", fiche) or not f.is_file():
                raise ValueError(f"fiche inconnue : {chemin} (fiches : {', '.join(self.carte(nom).get('fiches', [])) or 'aucune'})")
        else:
            f = self._chemin(dossier, chemin)
        if not f.is_file():
            raise ValueError(f"fichier introuvable : {chemin}")
        lignes = f.read_text(encoding="utf-8", errors="replace").splitlines()
        entier = not debut and not fin
        debut = max(1, int(debut or 1))
        fin = min(len(lignes), int(fin or debut + MAX_LIGNES - 1), debut + MAX_LIGNES - 1)
        reperes = plan(f.suffix, lignes) if entier and fin < len(lignes) else []
        if reperes:
            fin = DEBUT_LONG
        montrees, taille = [], 0
        for i, l in enumerate(lignes[debut - 1:fin], debut):
            if len(l) > MAX_LIGNE:
                l = l[:MAX_LIGNE] + f" … [ligne coupée : {len(l)} caractères]"
            taille += len(l) + 7
            if montrees and taille > MAX_LECTURE:
                fin = i - 1
                break
            montrees.append(f"{i:>5}│{l}")       # une barre, pas des espaces : ils se mélangeaient à l'indentation
        out = {"chemin": chemin, "lignes": f"{debut}-{fin} sur {len(lignes)}", "contenu": "\n".join(montrees)}
        if fin < len(lignes):
            out["suite"] = f"le fichier continue : debut={fin + 1}"
            if reperes:
                out["plan"] = reperes               # où aller, sans lire les milliers de lignes suivantes
        return out

    def chercher(self, dossier: Path, texte: str, chemin: str = "") -> dict:
        """Texte exact ; le code d'abord, puis les tests, puis les documents. Dit toujours quand il en manque."""
        if not texte.strip():
            raise ValueError("texte à chercher : vide")
        ou = []
        if chemin and chemin != ".":
            cible = self._chemin(dossier, chemin)
            if not cible.exists():
                raise ValueError(f"dossier ou fichier introuvable : {chemin}")
            ou = ["--", str(cible.relative_to(dossier.resolve()))] if cible != dossier.resolve() else []

        def grep(*options):
            r = systeme.courir(["git", "-C", str(dossier), "-c", "core.quotePath=false", "grep", "-z", "-n", "-I",
                                "--fixed-strings", *options, "-e", texte, *ou], capture_output=True, text=True,
                               errors="replace", timeout=60)
            return [x.split("\0", 2) for x in r.stdout.split("\n") if x.count("\0") >= 2]
        trouves, out = grep(), {}
        if not trouves and (trouves := grep("-i")):
            out["info"] = "rien avec ces majuscules exactes : résultats sans en tenir compte"
        par_fichier: dict[str, list] = {}
        for f, n, l in trouves:
            par_fichier.setdefault(f, []).append((n, l))
        ordre = sorted(par_fichier, key=_rang)
        coupe = len(trouves) > MAX_TROUVES
        # Trop de résultats : quelques-uns par fichier, pour voir partout plutôt que le seul premier fichier.
        par = max(1, MAX_TROUVES // len(ordre)) if coupe else len(trouves)
        out["resultats"] = [f"{f}:{n}:{_autour(l, texte)}" for f in ordre for n, l in par_fichier[f][:par]][:MAX_TROUVES]
        if coupe:
            out["coupe"] = (f"{len(trouves)} résultats dans {len(ordre)} fichiers, seulement {len(out['resultats'])} montrés : "
                            "précise le texte, ou donne chemin (dossier ou fichier) pour tout voir")
            plus = sorted(ordre, key=lambda f: (_rang(f)[0], -len(par_fichier[f])))[:25]
            out["par_fichier"] = [f"{f} ({len(par_fichier[f])})" for f in plus]
        return out

    # --- écriture (seulement dans la copie séparée) ----------------------------------

    def ecrire(self, dossier: Path, chemin: str, contenu: str) -> dict:
        f = self._chemin(dossier, chemin)
        ecrire_atomique(f, contenu)
        return {"ok": True, "chemin": chemin, "lignes": contenu.count("\n") + 1}

    def modifier(self, dossier: Path, chemin: str, ancien: str, nouveau: str) -> dict:
        f = self._chemin(dossier, chemin)
        if not f.is_file():
            raise ValueError(f"fichier introuvable : {chemin}")
        texte = f.read_text(encoding="utf-8")
        if not ancien.strip():
            raise ValueError("ancien : le passage à remplacer est vide (pour un fichier neuf : projet_ecrire)")
        n = texte.count(ancien)
        if n == 1:
            ecrire_atomique(f, texte.replace(ancien, nouveau))
            return {"ok": True, "chemin": chemin}
        if n > 1:
            ou, i = [], texte.find(ancien)
            while i >= 0 and len(ou) < 10:
                ou.append(str(texte.count("\n", 0, i) + 1))
                i = texte.find(ancien, i + 1)
            raise ValueError(f"ce passage apparaît {n} fois (lignes {', '.join(ou)}) : ajoute à ancien la ligne d'avant "
                             "ou d'après, pour n'en viser qu'un")
        refait, aide = remplacer_decale(texte, ancien, nouveau)
        if refait is None:
            raise ValueError(aide)
        ecrire_atomique(f, refait)
        return {"ok": True, "chemin": chemin, "info": aide}

    def commit(self, dossier: Path, message: str) -> dict:
        self._git(dossier, "add", "-A")
        if not self._git(dossier, "status", "--porcelain").strip():
            return {"ok": True, "info": "rien à enregistrer"}
        self._git(dossier, "-c", f"user.name={PRODUIT}", "-c", "user.email=guilde@localhost", "commit", "-q", "-m", message)
        return {"ok": True, "commit": self._git(dossier, "rev-parse", "--short", "HEAD").strip(),
                "branche": self._git(dossier, "branch", "--show-current").strip()}

    # --- commandes -------------------------------------------------------------------

    def autorisee(self, nom: str, commande: str) -> bool:
        """Commandes de la liste du projet (gardée pour mémoire : elles ne sont plus nécessaires pour lancer)."""
        motifs = self.config().get(nom, {}).get("commandes") or []
        return any(fnmatch.fnmatchcase(commande.strip(), m) for m in motifs)

    def transmis(self, nom: str) -> list[str]:
        """Variables du PC que les commandes de ce projet voient en plus (« transmettre: [NOM] » dans projets.yaml)."""
        return systeme.noms_de_variables((self.config().get(nom) or {}).get("transmettre"))

    @staticmethod
    def verifier_commande(commande: str) -> str:
        if not commande.strip():
            raise ValueError("commande vide")
        verifier_envoi(commande)
        if _GIT_INTERDIT.search(commande):
            raise ValueError("cette commande git est réservée à l'utilisateur (pousser, fusionner, changer de branche…) : "
                             "fais un commit sur ta branche, l'utilisateur fusionne")
        return commande

    def lancer(self, dossier: Path, commande: str, sous_dossier: str = ".", delai: int = 600, transmettre=(),
               acces: "bac.Acces | None" = None, agent: str = "_projet") -> dict:
        """acces : ce que l'utilisateur a ouvert à l'agent ; sans précision, enfermée sans rien de plus."""
        self.verifier_commande(commande)
        acces, ou = acces or bac.Acces(), self._chemin(dossier, sous_dossier or ".")
        if acces.tout_le_pc:
            return executer_sur_le_pc(commande, ou, delai, transmettre)
        if not (e := bac.etat())["pret"]:
            raise ValueError(bac.refus_sans_bac(e["raison"]))
        return self._enferme(dossier, lambda m: executer_enferme(commande, ou, delai, acces, self.donnees, agent, m, transmettre))

    def ajouter(self, chemin: str, agent: str, nom: str | None = None) -> dict:
        """Ajoute un dépôt git aux projets de l'agent (créé s'il n'existe pas encore dans projets.yaml)."""
        if m := _GITHUB.match(str(chemin).strip()):
            nom = re.sub(r"[^a-z0-9_-]+", "-", (nom or m.group(2)).lower()).strip("-") or "projet"
            chemin = str(self._cloner(f"{m.group(1)}/{m.group(2)}", nom))
        dossier = Path(os.path.expanduser(str(chemin).strip())).resolve()
        if not dossier.is_dir():
            raise ValueError(f"dossier introuvable : {dossier}")
        try:
            racine = Path(self._git(dossier, "rev-parse", "--show-toplevel").strip())
        except (ValueError, subprocess.SubprocessError):
            raise ValueError(f"{dossier} n'est pas un dépôt git : un agent ne travaille que dans un dépôt git "
                             "(sa copie séparée en dépend)")
        conf = self.config()
        existant = next((n for n, c in conf.items()
                         if Path(os.path.expanduser(str(c.get("chemin", "")))).resolve() == racine), None)
        nom = existant or re.sub(r"[^a-z0-9_-]+", "-", (nom or racine.name).lower()).strip("-") or "projet"
        if not existant and nom in conf:
            nom = f"{nom}-{len(conf) + 1}"
        c = conf.setdefault(nom, {"chemin": str(racine).replace(str(Path.home()), "~", 1), "agents": []})
        deja = agent in (c.get("agents") or [])
        if not deja:
            c["agents"] = (c.get("agents") or []) + [agent]
            ecrire_atomique(self.fichier, yaml.safe_dump(conf, allow_unicode=True, sort_keys=False))
        return {"projet": nom, "chemin": c["chemin"], "deja": deja,
                "info": f"projet « {nom} » ajouté : utilise projet_lister(projet=\"{nom}\") pour commencer"}
