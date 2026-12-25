"""Retirer l'application sans rien laisser traîner, et sans toucher à ce qui n'est pas à elle.

Par défaut, les données restent (conversations, mémoire, agents, modèles, mots de passe) : une réinstallation les retrouve.
« Tout » les efface aussi, mais seulement celles que cette installation a créées. Des données qui étaient déjà là (une Guilde
installée autrement sur le même PC) ne sont jamais effacées, même à la demande.

Le programme lui-même part avec l'outil de chaque système : désinstallateur Windows, logithèque pour le .deb. Pour l'AppImage,
c'est ici. Une installation faite à la main (git, service systemd) n'est pas concernée : sans paquet.json, rien ne se passe.
"""

import json
import os
from pathlib import Path

from . import application, sauvegarde, systeme
from .fichiers import ecrire_atomique
from .produit import PRODUIT

NOTE = "application.json"            # dans les réglages : {"donnees": [dossiers créés par cette installation]}
# Dans le dossier du programme : ce que Guilde y crée elle-même. Le reste (posé là par quelqu'un d'autre) reste.
A_NOUS = ("moteur", "modeles", "fenetre", "mise-a-jour", "journal.txt", "journal-precedent.txt")
REGLAGES = ("env", NOTE, "liaison.json", *(f"jeton-{a}" for a in ("forge",)))   # liaison.json : annonce pour Forge


def _note() -> dict:
    try:
        d = json.loads((systeme.dossier_reglages() / NOTE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def retenir(donnees: Path) -> None:
    """Avant la première ouverture : ce dossier de données sera-t-il créé par nous ?"""
    d = _note()
    miens = list(d.get("donnees") or [])
    ici = str(donnees.resolve())
    if ici not in miens and not (donnees / "guilde.sqlite").exists() and not (donnees.exists() and any(donnees.iterdir())):
        ecrire_atomique(systeme.dossier_reglages() / NOTE, json.dumps({**d, "donnees": [*miens, ici]}, ensure_ascii=False))


def a_effacer() -> list[Path]:
    """Les données créées par cette installation, encore là, et qui sont bien des données de Guilde."""
    return [p for x in _note().get("donnees") or [] if (p := Path(x)).is_absolute() and (p / "guilde.sqlite").is_file()
            and not systeme.est_lien(p)]


def _vider_trousseau(donnees: Path) -> None:
    from .emplacement import reconnaitre
    from .trousseau import ouvrir_trousseau
    try:
        t = ouvrir_trousseau(reconnaitre(donnees))
        for cle in t.lister():
            t.retirer(cle)
    except Exception as e:                   # trousseau verrouillé ou absent : le reste s'efface quand même
        print(f"{PRODUIT} : mots de passe pas retirés du trousseau ({e})", flush=True)


def _depots(donnees: Path) -> list[Path]:
    """Les dépôts de code de l'utilisateur qui connaissent nos copies de travail."""
    out = []
    for f in (donnees / "copies").glob("*/.git"):
        try:
            lu = f.read_text(encoding="utf-8").strip().removeprefix("gitdir: ")
        except OSError:
            continue
        if "/.git/worktrees/" in (p := lu.replace("\\", "/")):
            out.append(Path(p.split("/.git/worktrees/")[0]))
    return list(dict.fromkeys(out))


def desinstaller(tout: bool = False) -> dict:
    """Rend {"gardees": [dossiers de données encore là], "effacees": [...]}. Guilde doit être arrêtée."""
    genre = application.paquet().get("genre")
    if not genre:
        raise ValueError(f"{PRODUIT} n'a pas été installé par son installateur : rien n'a été retiré")
    donnees = [Path(x) for x in _note().get("donnees") or []]
    for d in donnees:
        if not application.arreter_l_autre(d):
            raise ValueError(f"{PRODUIT} tourne encore : quitte-le (icône près de l'horloge), puis recommence")
    systeme.regler_demarrage(None)
    systeme.regler_raccourci(None)
    if genre == "appimage":
        systeme.retirer_du_menu()
    effacees = []
    if tout:
        for d in a_effacer():
            depots = _depots(d)
            _vider_trousseau(d)
            sauvegarde.effacer(d)
            d.rmdir()
            effacees.append(str(d))
            for depot in depots:             # les branches guilde/… restent : elles contiennent peut-être du travail
                try:
                    systeme.courir(["git", "-C", str(depot), "worktree", "prune"], capture_output=True, timeout=60, env=systeme.env_git())
                except OSError:
                    pass
        _menage(systeme.dossier_programme(), A_NOUS)
        _menage(systeme.dossier_reglages(), REGLAGES)
        _menage(systeme.dossier_programme(), ())       # Windows : les réglages étaient dedans
    return {"gardees": [str(d) for d in donnees if (d / "guilde.sqlite").exists()], "effacees": effacees}


def _menage(dossier: Path, noms) -> None:
    for n in noms:
        p = dossier / n
        if p.is_dir() and not systeme.est_lien(p):
            systeme.effacer_dossier(p, tant_pis=True)
        else:
            try:
                p.unlink(missing_ok=True)
            except OSError as e:
                print(f"{PRODUIT} : {p} n'a pas pu être effacé ({e})", flush=True)
    try:
        os.rmdir(dossier)                    # seulement s'il est vide
    except OSError:
        pass
