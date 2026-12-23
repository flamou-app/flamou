"""La vue d'un dépôt git donnée à une commande enfermée (bac.py), et le retour de ce qu'elle y a enregistré.

La copie d'un agent est un « worktree » : son historique, ses branches et ses réglages sont dans le dépôt de l'utilisateur. La
commande doit pouvoir y faire un commit sans pouvoir toucher au reste. Elle voit donc, à la place du vrai dossier .git :
- le dépôt en lecture seule, sous un autre nom (/depot.git), sans les mots de passe de ses réglages (ni ses sous-dépôts, dont les
  réglages peuvent en contenir aussi) ;
- ses seules écritures : l'état de sa copie, les branches guilde/…, et un dossier d'objets à part. Après la commande, Guilde y
  prend les commits et fichiers enregistrés, et les range dans le vrai dépôt (git vérifie le contenu de chacun).
Les fichiers qui disent à git où sont les réglages sont en lecture seule : sinon une commande en écrirait d'autres, et git les
appliquerait plus tard hors du bac à sable, avec les droits de l'utilisateur.
"""

import os
import re
from pathlib import Path

from . import systeme
from .bac import chez_linux, maison
from .fichiers import ecrire_atomique

ICI = "/depot.git"
BRANCHES = "refs/heads/guilde"
_SECRET = re.compile(r"extraheader|password|passwd|token|secret|credential|askpass|sslkey|cookiefile", re.I)
# Réglages git de l'utilisateur utiles dans l'enclos : présentation, fins de ligne, filtres. Rien qui donne un accès.
_UTILES = re.compile(r"^(user\.(name|email)|core\.(autocrlf|eol|safecrlf|quotepath)|init\.defaultbranch|filter\.|diff\.algorithm)", re.I)


def _git(*args, env: dict | None = None, entree: bytes | None = None, verifier: bool = True) -> bytes:
    r = systeme.courir(["git", *map(str, args)], input=entree, capture_output=True, timeout=600, env={**systeme.env_git(), **(env or {})})
    if verifier and r.returncode != 0:
        raise ValueError(f"git {args[0]} : {r.stderr.decode(errors='replace').strip()[:300]}")
    return r.stdout


def commun(source: Path) -> Path:
    """Le dossier .git du dépôt de l'utilisateur, demandé au dépôt lui-même, jamais à la copie."""
    return Path(_git("-C", source, "rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip())


def _etat_de_la_copie(git: Path, copie: Path) -> Path:
    for f in (git / "worktrees").glob("*/gitdir"):
        if Path(f.read_text(encoding="utf-8").strip()).parent.resolve() == copie:
            return f.parent
    raise ValueError(f"{copie.name} n'est plus reliée à son dépôt")


def _ecrire_reglages(brut: bytes, garder) -> str:
    """Un fichier de réglages git propre, depuis « git config --list -z », sans mot de passe."""
    lignes = []
    for x in brut.decode(errors="replace").split("\0"):
        cle, _, valeur = x.partition("\n")
        valeur = re.sub(r"(://)[^/@\s]+@", r"\1", valeur)
        # Une adresse réécrite (url.<base>.insteadOf) peut porter un jeton dans son nom même.
        if cle.count(".") < 1 or _SECRET.search(cle) or (cle.startswith("url.") and "@" in cle) or not garder(cle):
            continue
        section, _, reste = cle.partition(".")
        sous, point, nom = reste.rpartition(".")
        echappe = lambda t: t.replace("\\", "\\\\").replace('"', '\\"')
        lignes.append(f"[{section}" + (f' "{echappe(sous)}"' if point else "") + f"]\n\t{nom} = \"" + echappe(valeur).replace("\n", "\\n") + '"')
    return "\n".join(lignes) + "\n"


def _autres_objets(objets: Path, deja=()) -> list[Path]:
    """Un dépôt cloné « --shared » emprunte ses objets à un autre, par son chemin."""
    f, out = objets / "info" / "alternates", []
    for l in f.read_text(encoding="utf-8").splitlines() if f.exists() else []:
        p = (objets / l).resolve()
        if l and not l.startswith("#") and p.is_dir() and p not in deja:
            out += [p, *_autres_objets(p, (*deja, p))]
    return out


def _comme_ce_pc(copie: Path) -> str:
    """Windows : la copie est extraite par le git de Windows (fins de ligne, droits des fichiers selon ses réglages, souvent
    ceux de tout le PC), puis relue par le git de Linux dans WSL, qui ne les connaît pas : sans eux, chaque fichier lui
    paraîtrait modifié, et un commit les enregistrerait tous."""
    if not systeme.WINDOWS:
        return ""
    lignes = []
    for cle, defaut in (("core.autocrlf", None), ("core.eol", None), ("core.filemode", "false")):
        valeur = _git("-C", copie, "config", "--get", cle, verifier=False).decode(errors="replace").strip() or defaut
        if valeur and re.fullmatch(r"[\w-]+", valeur):
            lignes.append(f"\t{cle.split('.')[1]} = {valeur}")
    return "[core]\n" + "\n".join(lignes) + "\n" if lignes else ""


def vue(source: Path, copie: Path, garde: Path) -> list[list[str]]:
    """Les montages de cette copie. garde : dossier de Guilde réservé à cette copie (objets à part, réglages nettoyés)."""
    git, copie = commun(source), copie.resolve()
    etat = _etat_de_la_copie(git, copie)
    rapatrier(git, garde)                                  # ce qu'une coupure aurait laissé de la fois d'avant
    (garde / "objets" / "info").mkdir(parents=True, exist_ok=True)
    (garde / "info").mkdir(exist_ok=True)
    for d in (BRANCHES, f"logs/{BRANCHES}"):
        (git / d).mkdir(parents=True, exist_ok=True)
    autres = _autres_objets(git / "objects")
    reglages = _git("config", "--file", git / "config", "--list", "-z", verifier=False)
    a_moi = _git("config", "--global", "--list", "-z", verifier=False)
    for nom, texte in {"point-git": f"gitdir: {ICI}/worktrees/{etat.name}\n", "gitdir": f"{chez_linux(copie)}/.git\n",
                       "commondir": "../..\n", "info/alternates": "/objets\n" + "".join(f"{chez_linux(p)}\n" for p in autres),
                       "config": _ecrire_reglages(reglages, lambda c: c.lower() != "extensions.worktreeconfig")
                       + "[gc]\n\tauto = 0\n[maintenance]\n\tauto = false\n"             # le ménage du dépôt n'est pas pour elle
                       + _comme_ce_pc(copie),
                       "gitconfig": _ecrire_reglages(a_moi, lambda c: _UTILES.match(c))}.items():
        ecrire_atomique(garde / nom, texte)
    l, la = chez_linux, f"{ICI}/worktrees/{etat.name}"
    out = [["rw", l(copie), l(copie)], ["ro", l(garde / "point-git"), f"{l(copie)}/.git"],
           # Pièce par pièce dans un dossier jetable : git y pose ses verrous (packed-refs.lock), sans rien pouvoir remplacer.
           ["vide", "", ICI], *(["ro", l(p), f"{ICI}/{p.name}"] for p in sorted(git.iterdir())
                                if p.name not in ("config", "objects", "modules", "index", "gc.pid") and p.suffix != ".lock"),
           ["ro", l(garde / "config"), f"{ICI}/config"],
           ["ro", l(git / "objects"), "/objets"], *(["ro", l(p), l(p)] for p in autres),
           ["rw", l(garde / "objets"), f"{ICI}/objects"], ["ro", l(garde / "info"), f"{ICI}/objects/info"],
           ["rw", l(etat), la], ["ro", l(garde / "gitdir"), f"{la}/gitdir"], ["ro", l(garde / "commondir"), f"{la}/commondir"],
           ["rw", l(git / BRANCHES), f"{ICI}/{BRANCHES}"], ["rw", l(git / "logs" / BRANCHES), f"{ICI}/logs/{BRANCHES}"],
           ["ro", l(garde / "gitconfig"), f"{maison()}/.gitconfig"]]
    propre = etat / "config.worktree"
    if b"extensions.worktreeconfig\ntrue" not in reglages.lower():
        propre.unlink(missing_ok=True)                     # git ne le lit pas encore : pas de piège pour plus tard
    else:
        if propre.is_symlink():
            propre.unlink()
        propre.touch()
        out.append(["ro", l(propre), f"{la}/config.worktree"])
    return out


def rapatrier(git: Path, garde: Path) -> int:
    """Range dans le vrai dépôt les objets écrits par la commande, puis vide le dossier à part. Rend leur nombre."""
    objets = garde / "objets"
    if not objets.is_dir():
        return 0
    for dossier, sous, fichiers in os.walk(objets):        # un lien mènerait aux objets d'un autre dépôt du PC
        for x in [*sous, *fichiers]:
            if (p := Path(dossier) / x).is_symlink():
                p.unlink()
        sous[:] = [s for s in sous if (Path(dossier) / s).is_dir()]
    systeme.effacer_dossier(objets / "info", tant_pis=True)     # ni les emprunts qu'elle aurait déclarés
    if not any(objets.iterdir()):
        return 0
    ici = {"GIT_OBJECT_DIRECTORY": str(objets)}
    try:
        ids = _git(f"--git-dir={git}", "cat-file", "--batch-all-objects", "--batch-check=%(objectname)", env=ici)
        if ids.strip():
            paquet = _git(f"--git-dir={git}", "pack-objects", "--stdout", "-q", "--window=0", env=ici, entree=ids)
            _git(f"--git-dir={git}", "unpack-objects", "-q", entree=paquet)
    except ValueError as e:
        raise ValueError(f"ce que la commande a enregistré dans git est abîmé et n'a pas été gardé ({e})") from None
    finally:
        systeme.effacer_dossier(objets, tant_pis=True)          # sinon un objet abîmé bloquerait toutes les commandes suivantes
    return len(ids.split())
