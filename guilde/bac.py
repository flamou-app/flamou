"""Le bac à sable : ce qu'une commande d'agent a le droit de voir, et comment le dire quand elle en demande plus.

Par défaut, pour tous les agents, une commande voit son dossier de travail, le système en lecture seule et les outils de
développement installés ; ni les fichiers personnels, ni les mots de passe, ni les autres programmes du PC. Internet passe par
un relais (enclos.py). L'utilisateur peut, agent par agent (Profil › Permissions, donnees/reglages.yaml › bac_a_sable) :
- ouvrir d'autres dossiers, en lecture ou en écriture ;
- couper Internet ;
- donner tout le PC : la commande tourne alors avec tous ses droits, comme dans son terminal.

Sans bubblewrap (Linux) ou WSL 2 avec bubblewrap (Windows), une commande qui devait être enfermée ne part pas : elle est
refusée, avec ce qu'il faut installer. Jamais de repli silencieux.

Windows : la commande passe par WSL 2, où enclos.py fait le même travail. Essayé dans un Windows 11 jetable : docs/ESSAIS-WINDOWS.md.
macOS : pas de bac à sable.
"""

import json
import os
import posixpath
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath

from . import systeme
from .produit import PRODUIT

ENCLOS = Path(__file__).with_name("enclos.py")
OU_REGLER = "Profil › Permissions et comptes"


@dataclass(frozen=True)
class Acces:
    """Ce que l'utilisateur a ouvert aux commandes d'un agent."""
    tout_le_pc: bool = False
    internet: bool = True
    dossiers: tuple = field(default_factory=tuple)        # (chemin, écriture permise)


# --- ce PC sait-il enfermer une commande ? -------------------------------------------------

_essai: tuple | None = None           # (quand, {pret, raison, couches})


def etat(relire: bool = False) -> dict:
    """{pret, raison, couches, inutilisables}. Un « non » est revérifié au bout de 20 s : l'utilisateur vient peut-être d'installer."""
    global _essai
    if _essai is None or relire or (not _essai[1]["pret"] and time.monotonic() - _essai[0] > 20):
        _essai = (time.monotonic(), _essayer())
    return _essai[1]


def bac_a_sable() -> bool:
    return etat()["pret"]


SONDE_FILTRE = """
import ctypes, socket, sys
try:
    socket.socket(40, socket.SOCK_STREAM).close()
    sys.exit(3)
except OSError:
    pass
sys.exit(4 if ctypes.CDLL(None, use_errno=True).syscall(425, 1, ctypes.create_string_buffer(120)) >= 0 else 0)
"""


def _essayer() -> dict:
    """Enferme vraiment une commande : un programme installé mais bloqué par le système ne compte pas."""
    if sys.platform == "darwin":
        return {"pret": False, "couches": False, "raison": f"{PRODUIT} n'a pas encore de bac à sable sous macOS"}
    plan = {"montages": [], "env": {"PATH": "/usr/bin:/bin"}, "dossier": "/", "commande": ["true"], "delai": 20}
    r = _executer(plan)
    if r.get("code") != 0:
        panne = str(r.get("panne") or "")
        manque = None if not systeme.WINDOWS else _wsl_manquant() if panne == "wsl" else "bubblewrap" if panne.startswith("absent") else None
        return {"pret": False, "couches": False, "raison": _raison(r), "manque": manque}
    # Le filtre des connexions est-il vraiment posé ? Une prise VSOCK (le canal de WSL avec Windows) et io_uring doivent échouer.
    filtre = _executer({**plan, "commande": ["python3", "-I", "-c", SONDE_FILTRE]})
    if filtre.get("code") != 0:
        return {"pret": False, "couches": False, "raison": _raison({"panne": "filtre : " + (filtre.get("panne") or
                f"il laisse passer ce qu'il doit refuser (code {filtre.get('code')})")})}
    couches = _executer({**plan, "montages": [["couche", "/usr/share", "/couche"]]})
    inutilisables = [p for p, essai in (("/usr/bin/bwrap", "--unshare-all --ro-bind / / true"), ("/usr/bin/systemd-run", "--user --scope true"))
                     if _executer({**plan, "commande": ["sh", "-c", f"[ ! -e {p} ] || exec {p} {essai}"]}).get("code") != 0]
    return {"pret": True, "couches": couches.get("code") == 0, "inutilisables": inutilisables, "raison": ""}


def _raison(r: dict) -> str:
    panne = str(r.get("panne") or r.get("erreurs") or "")
    if panne.startswith("filtre"):
        return ("le bac à sable ne peut pas poser sa protection des connexions, donc les commandes restent refusées "
                f"({panne[9:200]}). Mettre à jour bubblewrap et le système peut suffire")
    if systeme.WINDOWS:
        if panne == "wsl":
            return ("il manque WSL 2 (le Linux intégré à Windows), ou son Ubuntu pour ce compte. Profil › Permissions › « Installer » "
                    "le fait en quelques clics (ou, dans PowerShell ouvert en administrateur : wsl --install)")
        if panne.startswith("absent"):
            return ("il manque bubblewrap dans Ubuntu. Profil › Permissions › « Terminer » l'installe (ou, dans la fenêtre Ubuntu : "
                    "sudo apt install -y bubblewrap python3 git)")
        return f"WSL 2 n'arrive pas à enfermer une commande ({panne[:200] or 'sans explication'})"
    if panne.startswith("absent"):
        return "il manque bubblewrap. Dans un terminal : sudo apt install -y bubblewrap (ou dnf, pacman, zypper selon ton Linux)"
    if "namespace" in panne or "Operation not permitted" in panne or "Permission denied" in panne:
        return ("bubblewrap est installé, mais ce Linux l'empêche de travailler (espaces de noms refusés aux programmes "
                f"ordinaires). Message : {panne[:200]}")
    return f"bubblewrap ne démarre pas ({panne[:200] or 'sans explication'})"


def _executer(plan: dict) -> dict:
    if systeme.WINDOWS:
        wsl = systeme.programme("wsl.exe", "wsl")
        if not wsl or not systeme.wsl_installe():          # sans distribution, wsl.exe propose de s'installer et attend une touche
            return {"panne": "wsl"}
        cmd, env = [wsl, "--exec", "python3", "-I", chez_linux(ENCLOS)], None
    else:
        cmd, env = [sys.executable, "-I", str(ENCLOS)], {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8"}
    try:
        p = systeme.courir(cmd, input=json.dumps(plan), capture_output=True, text=True,
                           env=env, timeout=(plan.get("delai") or 600) + 30)
        return json.loads(p.stdout)
    except FileNotFoundError:
        return {"panne": "wsl" if systeme.WINDOWS else "python"}
    except subprocess.TimeoutExpired:
        return {"panne": "le bac à sable n'a pas répondu"}
    except ValueError:                               # WSL sans distribution : un texte d'aide à la place du résultat
        if systeme.WINDOWS:
            return {"panne": "absent : python3" if "python3" in p.stderr else "wsl"}
        return {"panne": (p.stderr or p.stdout).strip()[-300:]}


def chez_linux(chemin) -> str:
    """Le chemin vu par le système où tourne l'enclos. Sous Windows : C:\\\\a\\\\b devient /mnt/c/a/b."""
    if not systeme.WINDOWS:
        return str(chemin)
    w = PureWindowsPath(chemin)
    if len(w.drive) != 2:
        raise ValueError(f"le bac à sable ne sait pas ouvrir {chemin} : seulement un dossier d'un disque du PC (C:, D:…)")
    return "/".join(["/mnt", w.drive[0].lower(), *w.parts[1:]])


def chez_windows(chemin: str) -> str:
    """L'inverse, pour montrer à l'utilisateur un chemin vu de l'enclos : /mnt/c/a/b devient C:\\a\\b, et ~ son dossier personnel."""
    if not systeme.WINDOWS:
        return chemin
    if m := re.fullmatch(r"/mnt/([a-z])((?:/[^/]+)*)/?", chemin):
        return str(PureWindowsPath(f"{m[1].upper()}:\\", *m[2].split("/")[1:]))
    if chemin.startswith(maison() + "/"):
        return str(Path.home().joinpath(*chemin[len(maison()) + 1:].split("/")))
    return chemin


# --- dossiers ------------------------------------------------------------------------------

def maison() -> str:
    """Le dossier personnel vu de l'intérieur : même chemin que le vrai, vide."""
    return "/maison" if systeme.WINDOWS else str(Path.home())


# Outils installés dans le dossier personnel : des programmes, jamais des réglages ni des identifiants. Lecture seule.
_OUTILS = (".local/bin", ".local/share/uv/python", ".local/share/uv/tools", ".nvm", ".pyenv", ".rbenv", ".rustup", ".cargo/bin",
           ".volta", ".bun/bin", ".deno/bin", ".sdkman/candidates", ".local/share/mise", "go/bin", "Android/Sdk")
# Les clés qui signent les mises à jour de Flamou (publication/cles.py), sur le PC de celui qui le publie.
CLES_SIGNATURE = "flamou-cle-de-signature"
# Jamais ouverts, même à l'intérieur d'un dossier autorisé : mots de passe, clés, sessions des navigateurs.
_SECRETS = (".ssh", ".gnupg", ".password-store", ".pki", ".aws", ".azure", ".kube", ".docker", ".netrc", ".git-credentials",
            ".local/share/keyrings", ".local/share/kwalletd", ".mozilla", ".thunderbird", ".claude", ".claude.json", ".bash_history",
            ".zsh_history", CLES_SIGNATURE)
# Réglages des logiciels : jamais en entier, ni en écriture. Le dossier d'un logiciel précis s'ouvre en lecture (des profils
# d'imprimante, par exemple), sauf s'il s'agit d'un navigateur, d'une messagerie ou d'un logiciel qui garde des accès.
_REGLAGES = (".config", "snap", ".var", "AppData", "Library")
_SENSIBLES = re.compile(r"chrom|firefox|mozilla|brave|edge|opera|vivaldi|browser|navigat|thunderbird|evolution|geary|mail|signal|telegram|whatsapp|"
                        r"discord|slack|teams|element|pass|keyring|wallet|1password|bitwarden|credential|secret|token|auth|ssh|gnupg|^gh$|^git$|"
                        r"hub|gcloud|aws|azure|docker|kube|rclone|claude|openai|codex|cursor|^code|vscod|jetbrains|autostart|systemd|"
                        r"environment|guilde|flamou|forge$|nextcloud|dropbox|goa|libaccounts|crypto|coin|ledger|electrum", re.I)


def proteges(donnees: Path) -> list[Path]:
    m = Path.home()
    return [*(m / s for s in _SECRETS + _REGLAGES), donnees.resolve(), systeme.dossier_reglages().resolve(),
            systeme.dossier_programme().resolve(), Path(__file__).resolve().parent.parent]


def jamais_lu(p: Path, tout_le_pc: bool = False) -> bool:
    """p (déjà résolu) est un secret que les outils de fichiers refusent, même atteint par un lien. « Tout le PC » lève ce refus, sauf pour les clés
    de signature : qui les a peut faire installer un faux Flamou chez tout le monde."""
    interdits = [(Path.home() / s).resolve() for s in ((CLES_SIGNATURE,) if tout_le_pc else _SECRETS)]
    return any(p == x or x in p.parents for x in interdits)


def contient_les_cles(d: Path) -> bool:
    x = (Path.home() / CLES_SIGNATURE).resolve()
    return x.exists() and d in (x, *x.parents)


def _reglages_d_un_logiciel(d: Path) -> bool:
    """~/.config/UnLogiciel/… : un logiciel précis, sans nom qui évoque des comptes ou des mots de passe."""
    for r in _REGLAGES:
        base = Path.home() / r
        if base in d.parents:
            return not any(_SENSIBLES.search(x) for x in d.relative_to(base).parts)
    return False


def verifier_dossier(chemin: str, donnees: Path, ecrire: bool = False) -> Path:
    """Un dossier que l'utilisateur ouvre à un agent. Refuse ce qui rendrait le bac à sable inutile."""
    if not str(chemin).strip():
        raise ValueError("donne le chemin du dossier")
    d = Path(os.path.expanduser(str(chemin).strip()))
    if not d.is_absolute():
        raise ValueError("donne le chemin complet du dossier (ex. ~/Documents/recettes)")
    d = d.resolve()
    if not d.is_dir():
        raise ValueError(f"dossier introuvable : {d}")
    if d == Path.home() or d in Path.home().parents:
        raise ValueError("ce dossier contient tout ton dossier personnel, mots de passe compris : choisis-en un plus précis, ou "
                         "donne « Tout le PC » à cet agent")
    reglages = [Path.home() / r for r in _REGLAGES]
    permis = reglages if _reglages_d_un_logiciel(d) else []
    if any(d == p or p in d.parents for p in proteges(donnees) if p not in permis):
        raise ValueError(f"{d} contient des mots de passe, des réglages ou les données de {PRODUIT} : il ne s'ouvre pas aux agents")
    if permis and ecrire:
        raise ValueError(f"{d} contient les réglages d'un logiciel : il s'ouvre en lecture seulement")
    if not systeme.WINDOWS and (d.parts[1:2] and d.parts[1] in ("proc", "sys", "dev", "run", "boot", "root", "etc", "usr", "var")):
        raise ValueError(f"{d} appartient au système : il ne s'ouvre pas aux agents")
    return d


def _personnels(agent: str, donnees: Path) -> list[list[str]]:
    """Le dossier personnel de l'enclos : vide, sauf le travail et les téléchargements de cet agent, gardés d'une fois sur l'autre."""
    ici = donnees / "bac" / re.sub(r"[^\w-]", "_", agent)
    out = [["vide", "", maison()]]
    for interne, garde in ((".cache", "cache"), (".config", "config"), ("travail", "travail")):
        (ici / garde).mkdir(parents=True, exist_ok=True)
        out.append(["rw", chez_linux(ici / garde), f"{maison()}/{interne}"])
    return out


def _ouverts(acces: Acces, donnees: Path) -> list[list[str]]:
    out, prot = [], proteges(donnees)
    for chemin, ecrire in acces.dossiers:
        try:
            d = verifier_dossier(chemin, donnees, ecrire)
        except ValueError:
            continue                         # supprimé, ou devenu un lien vers ailleurs : plus ouvert
        out.append(["rw" if ecrire else "ro", chez_linux(d), chez_linux(d)])
        out += [["vide", "", chez_linux(p)] for p in prot if d in p.parents and p.is_dir()]
        if ecrire:                           # un réglage git ou un crochet écrit ici tournerait plus tard hors de l'enclos
            out += [["ro", chez_linux(g), chez_linux(g)] for m in (".git", "*/.git", "*/*/.git") for g in d.glob(m)
                    if not g.is_symlink() and d in g.resolve().parents]
    return out


def _outils() -> list[list[str]]:
    if systeme.WINDOWS:
        return []
    return [["ro", str(Path.home() / o), str(Path.home() / o)] for o in _OUTILS if (Path.home() / o).is_dir()]


def _environnement(transmettre) -> dict:
    env = systeme.env_commande(transmettre)
    if systeme.WINDOWS:                      # celui de Windows n'a pas de sens sous Linux
        env = {k: v for k, v in env.items() if k.startswith(("GIT_", "GH_")) or k in set(transmettre or ())}
        env |= {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"}
    for k in [k for k in env if k.startswith("XDG_") or k in ("TMPDIR", "CARGO_HOME", "GOPATH")]:
        del env[k]
    m = maison()
    return {**env, "HOME": m, "DEBIAN_FRONTEND": "noninteractive", "CARGO_HOME": f"{m}/.cache/cargo", "GRADLE_USER_HOME": f"{m}/.cache/gradle",
            "GOPATH": f"{m}/.cache/go", "npm_config_cache": f"{m}/.cache/npm", "npm_config_update_notifier": "false"}


# --- lancer ----------------------------------------------------------------------------------

def lancer(script: list[str], dossier: Path | str, delai: int, acces: Acces, donnees: Path, agent: str, montages=(), transmettre=(),
           en_plus: dict | None = None) -> dict:
    """Lance une commande enfermée. Rend {code, sortie, erreurs, hotes, refuses, vus} (enclos.py)."""
    if not (e := etat())["pret"]:
        raise ValueError(refus_sans_bac(e["raison"]))
    tout = [*_personnels(agent, donnees), *_outils(), *_ouverts(acces, donnees), *map(list, montages)]
    if not e["couches"]:                     # bubblewrap d'avant la 0.11 : en lecture seule
        tout = [["ro", s, c] if g == "couche" else [g, s, c] for g, s, c in tout]
    # Présents sur le PC, inutilisables d'ici (systemd n'est pas joignable ; Ubuntu interdit un bac à sable dans un autre). Un projet
    # qui s'en sert « s'il les trouve » doit s'en passer, pas échouer.
    tout += [["ro", "/dev/null", p] for p in e.get("inutilisables", ())]
    uniques = {m[2]: m for m in tout}        # un même endroit demandé deux fois : le dernier gagne
    r = _executer({"montages": list(uniques.values()), "env": {**_environnement(transmettre), **(en_plus or {})},
                   "dossier": dossier if isinstance(dossier, str) else chez_linux(dossier), "commande": script,
                   "internet": acces.internet, "delai": delai})
    if "panne" in r:
        etat(relire=True)
        raise ValueError(f"le bac à sable n'a pas pu démarrer, la commande n'est pas partie : {r['panne'][:300]}")
    return {**r, "vus": [m[2] for m in uniques.values() if m[0] != "vide"]}


def _wsl_manquant() -> str:
    """WSL est installé pour tout le PC, mais une distribution l'est pour chaque personne : un compte sans droits
    d'administrateur a WSL (installé par l'administrateur) et pas encore son Ubuntu."""
    wsl = Path(os.environ.get("ProgramFiles") or r"C:\Program Files") / "WSL" / "wsl.exe"
    return "ubuntu" if wsl.exists() else "wsl"


# Windows : installer ce qui manque, depuis Flamou. L'utilisateur voit tout : la fenêtre d'autorisation de Windows, puis
# celle de l'installation. Rien ne se fait en cachette.
INSTALLER = {
    "wsl": ("wsl.exe", "--install -d Ubuntu"),
    "ubuntu": ("wsl.exe", "--install -d Ubuntu"),           # pour soi : sans droits d'administrateur
    "bubblewrap": ("wsl.exe", "-u root -- sh -c \"apt-get update && apt-get install -y bubblewrap python3 git; echo; "
                              "echo Termine : tu peux fermer cette fenetre.; read x\""),
}


def installer(etape: str) -> str:
    """Lance l'étape ; rend ce que l'utilisateur doit faire ensuite."""
    if not systeme.WINDOWS:
        raise ValueError("sous Linux, bubblewrap s'installe avec le gestionnaire de logiciels : sudo apt install bubblewrap")
    if etape not in INSTALLER:
        raise ValueError(f"étape inconnue : {etape}")
    programme, arguments = INSTALLER[etape]
    if etape == "wsl":
        if not systeme.en_administrateur(programme, arguments):
            raise ValueError("Windows n'a pas lancé l'installation : la demande d'autorisation a été refusée ou fermée")
        return ("Une fenêtre installe WSL et Ubuntu (quelques minutes). Ensuite, redémarre le PC. Au redémarrage, la fenêtre "
                "Ubuntu demande un nom et un mot de passe : choisis-les (ils ne servent qu'à Ubuntu). Reviens alors ici.")
    systeme.dans_une_fenetre(programme, arguments)
    if etape == "ubuntu":
        return ("Une fenêtre installe Ubuntu pour toi (quelques minutes), puis demande un nom et un mot de passe : choisis-les "
                "(ils ne servent qu'à Ubuntu). Reviens alors ici.")
    return "Une fenêtre installe le bac à sable dans Ubuntu (une à deux minutes). Quand elle dit « Termine », reviens ici."


def refus_sans_bac(raison: str) -> str:
    return (f"commande pas lancée : elle devait tourner dans le bac à sable, et il n'est pas disponible ici : {raison}. Dis-le à "
            f"l'utilisateur : soit il l'installe, soit il donne « Tout le PC » à cet agent ({OU_REGLER})")


# --- expliquer un refus --------------------------------------------------------------------

_REFUSE = re.compile(r"No such file or directory|Aucun fichier ou dossier|Permission denied|Permission non accordée|Read-only file system|"
                     r"Système de fichiers accessible en lecture|cannot open|FileNotFoundError|ENOENT|EACCES|EROFS|not found|introuvable", re.I)
_CHEMIN = re.compile(r"(?<![\w/.:-])(~|/(?:home|media|mnt|srv|root|run|data|Users)(?=/|\b))((?:/[^\s'\"`:;,|&<>()$*?\[\]{}]+)*)")
_SANS_NOM = re.compile(r"Could not resolve|Temporary failure in name resolution|Network is unreachable|\bEAI_AGAIN\b|\bENOTFOUND\b|"
                       r"Name or service not known|Connection refused|Could not connect to server|Le réseau n'est pas accessible")


def expliquer(commande: str, r: dict, acces: Acces) -> tuple[str, list[str]]:
    """(explication pour l'agent, dossiers demandés hors de l'enclos). Vide si rien n'a été refusé."""
    erreurs, phrases = str(r.get("erreurs") or "") + str(r.get("sortie") or "")[-4000:], []
    dossiers: list[str] = []
    if r.get("code") != 0 and _REFUSE.search(erreurs):
        m = maison()
        vus = [v for v in r.get("vus") or [] if v != f"{m}/.config"]          # le sien est vide : il cherche celui de l'utilisateur
        for tete, reste in _CHEMIN.findall(commande + "\n" + erreurs[-6000:]):
            c = posixpath.normpath((m if tete == "~" else tete) + reste)
            if c == m or any(c == v or c.startswith(v + "/") or v.startswith(c + "/") for v in vus) or c in dossiers:
                continue
            dossiers.append(c)
        if dossiers := [chez_windows(c) for c in dossiers[:5]]:
            phrases.append(f"Tes commandes ne voient pas {', '.join(dossiers)} : c'est hors du bac à sable (ce chemin existe peut-être, ou "
                           f"pas). Si tu en as besoin, dis à l'utilisateur quel dossier et pourquoi : il peut te l'ouvrir dans {OU_REGLER}.")
        elif re.search(r"Read-only file system|EROFS|lecture seule", erreurs):
            phrases.append("Cet endroit est en lecture seule pour toi (y compris le .git d'un dossier ouvert : pour faire des commits, "
                           "passe par projet_ajouter). Écris dans ton dossier de travail, ou dans /tmp.")
    if refuses := r.get("refuses"):
        phrases.append(f"Connexion refusée par le bac à sable : {', '.join(refuses[:5])}. Une commande va sur Internet, pas sur les "
                       "programmes de ce PC ni sur le réseau de la maison.")
    elif r.get("code") != 0 and _SANS_NOM.search(erreurs):
        phrases.append("Internet passe seulement par le relais du bac à sable (HTTP et HTTPS, variables HTTPS_PROXY) ; les programmes de "
                       "ce PC ne sont pas joignables." if acces.internet else
                       f"L'utilisateur a coupé Internet pour tes commandes ({OU_REGLER}).")
    if re.search(r"no new privileges|setuid|sudo: (?:unable|command not found)|effective uid|connect to (?:\w+ scope )?bus|"
                 r"not been booted with systemd|No sensors found|Kernel interface error|/dev/kvm|docker daemon|NVIDIA-SMI has failed", erreurs, re.I):
        phrases.append(f"{'Les droits d’administrateur' if systeme.WINDOWS else 'sudo'}, les services, les capteurs et le matériel du PC ne sont pas dans le bac à sable. Pour installer ou régler le PC lui-même : terminal avec tout_le_pc=true "
                       "(l'utilisateur doit accepter), ou donne-lui la commande exacte.")
    return " ".join(phrases), dossiers
