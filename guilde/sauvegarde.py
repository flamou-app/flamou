"""Sauvegarder, restaurer, effacer les données de Guilde : conversations, mémoire, agents, réglages.

Une sauvegarde est un fichier .zip que l'on peut ouvrir sans Guilde. Elle contient tout, sauf les copies de travail des
dépôts de code (elles se refont) et les mots de passe : ils sont dans le trousseau du système, jamais dans un fichier,
et sont à redonner sur un autre PC.

Restaurer remplace les données pendant que Guilde est arrêtée : depuis l'interface, la demande est notée et s'applique
au redémarrage, avant d'ouvrir quoi que ce soit. Ce qui est remplacé est d'abord sauvegardé.
"""

import json
import os
import sqlite3
import stat
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import systeme
from .produit import PRODUIT
from .fichiers import FUSEAU, ecrire_atomique, maintenant, verrou

FORMAT = 1
DOSSIER = "sauvegardes"
DEMANDE = ".a-restaurer.json"
MANIFESTE = "guilde-sauvegarde.json"
GARDEES = 5              # sauvegardes automatiques gardées ; celles faites à la main ne sont jamais retirées
# Restent en place quand on restaure, et ne sont pas dans une sauvegarde.
A_PART = {"copies", "bac", DOSSIER, ".espace.json"}      # .espace.json : ces données, à cet endroit (emplacement.py)
_JETABLES = {".serveur.json", "claude-travail", DEMANDE, "guilde.sqlite-wal", "guilde.sqlite-shm", "guilde.sqlite",
             "reserve"}        # reserve : états du modèle local, refaits au besoin (reserve.py)


class Occupee(ValueError):
    """Guilde tourne sur ces données : on n'y touche pas."""


def _version(base: Path) -> int:
    with closing(sqlite3.connect(base)) as cx:
        return cx.execute("PRAGMA user_version").fetchone()[0]


def tables(cx) -> list[str]:
    return [r[0] for r in cx.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite%' "
                                     "AND name NOT LIKE '%\\_fts%' ESCAPE '\\' ORDER BY name")]


def comptes(base: Path) -> dict[str, int]:
    """Nombre de lignes par table : sert à vérifier qu'une sauvegarde n'a rien perdu."""
    with closing(sqlite3.connect(base)) as cx:
        return {t: cx.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables(cx)}


def _fichiers(donnees: Path):
    for dossier, sous, noms in os.walk(donnees):
        d = Path(dossier)
        if d == donnees:
            sous[:] = [s for s in sous if s not in A_PART | _JETABLES]
        sous[:] = sorted(s for s in sous if not systeme.est_lien(d / s))
        for n in sorted(noms):
            f = d / n
            if (d == donnees and n in _JETABLES | A_PART) or n.endswith(".lock") or (n.startswith(".") and n.endswith(".tmp")):
                continue
            if stat.S_ISREG(f.lstat().st_mode):
                yield f


def sauvegarder(donnees: Path, cible: Path | None = None, raison: str = "manuelle") -> Path:
    """Écrit une sauvegarde complète, la relit, et rend son chemin. Guilde peut tourner pendant ce temps."""
    base = donnees / "guilde.sqlite"
    if not base.exists():
        raise ValueError(f"aucune donnée de {PRODUIT} dans {donnees}")
    date = datetime.now(FUSEAU).strftime("%Y-%m-%d-%Hh%Mm%S")
    if cible is None:
        cible = donnees / DOSSIER / f"guilde-{date}-{raison}.zip"
        n = 1
        while cible.exists():
            n += 1
            cible = cible.with_name(f"guilde-{date}-{raison}-{n}.zip")
    cible.parent.mkdir(parents=True, exist_ok=True)
    tmp = cible.with_name(f".{cible.name}.tmp")
    try:
        with tempfile.TemporaryDirectory(prefix="guilde-sauvegarde-") as t:
            copie = Path(t) / "guilde.sqlite"
            with verrou(donnees / ".ecriture.lock"):          # pas au milieu d'un enregistrement de la mémoire
                with closing(sqlite3.connect(base)) as a, closing(sqlite3.connect(copie)) as b:
                    a.backup(b)
                manifeste = {"format": FORMAT, "version_base": _version(copie), "raison": raison, "cree_le": maintenant(),
                             "comptes": comptes(copie)}
                with open(os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600), "wb") as sortie, \
                        zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
                    z.writestr(MANIFESTE, json.dumps(manifeste, ensure_ascii=False, indent=1))
                    z.write(copie, "guilde.sqlite")
                    for f in _fichiers(donnees):
                        try:
                            z.write(f, f.relative_to(donnees).as_posix())
                        except FileNotFoundError:            # fichier de passage, déjà reparti
                            continue
        lire(tmp, plus_recente=True)
        systeme.remplacer(tmp, cible)
    finally:
        tmp.unlink(missing_ok=True)
    if raison != "manuelle" and cible.parent == donnees / DOSSIER:
        _ranger(donnees)
    return cible


def _ranger(donnees: Path) -> None:
    automatiques = [x for x in lister(donnees) if x["raison"] != "manuelle"]
    for x in automatiques[GARDEES:]:
        (donnees / DOSSIER / x["fichier"]).unlink(missing_ok=True)


def lister(donnees: Path) -> list[dict]:
    out = []
    for f in (donnees / DOSSIER).glob("*.zip"):
        try:
            with zipfile.ZipFile(f) as z:
                m = json.loads(z.read(MANIFESTE))
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            continue
        out.append({"fichier": f.name, "taille": f.stat().st_size, "cree_le": m.get("cree_le", ""),
                    "raison": m.get("raison", ""), "version_base": m.get("version_base")})
    return sorted(out, key=lambda x: (x["cree_le"], x["fichier"]), reverse=True)


def lire(archive: Path, plus_recente: bool = False) -> dict:
    """Le manifeste d'une sauvegarde, après l'avoir vérifiée en entier. plus_recente : permise (mise de côté seulement)."""
    from .base import VERSION
    try:
        with zipfile.ZipFile(archive) as z:
            m = json.loads(z.read(MANIFESTE))
            abime = z.testzip()
            infos = z.infolist()
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        raise ValueError(f"ce fichier n'est pas une sauvegarde de {PRODUIT}, ou il est abîmé") from e
    if abime:
        raise ValueError(f"sauvegarde abîmée : {abime} est illisible")
    if not isinstance(m, dict) or m.get("format") != FORMAT or (
            not plus_recente and int(m.get("version_base") or 0) > VERSION):
        raise ValueError(f"cette sauvegarde vient d'une version plus récente de {PRODUIT} : mets d'abord {PRODUIT} à jour")
    for i in infos:
        p = Path(i.filename)
        if (i.filename.startswith(("/", "\\")) or ":" in i.filename or "\\" in i.filename or ".." in p.parts
                or stat.S_ISLNK(i.external_attr >> 16)):
            raise ValueError(f"sauvegarde refusée : chemin interdit ({i.filename[:80]})")
    if "guilde.sqlite" not in {i.filename for i in infos}:
        raise ValueError("sauvegarde incomplète : la base des conversations manque")
    return m


def verifier_arretee(donnees: Path) -> None:
    f = donnees / ".orchestrateur.lock"
    if not f.exists():
        return
    try:
        with verrou(f, bloquant=False):
            pass
    except BlockingIOError:
        raise Occupee(f"{PRODUIT} tourne sur ces données : arrête-la d'abord") from None


def restaurer(archive: Path, donnees: Path) -> dict:
    """Remplace les données par celles de la sauvegarde. Les actuelles sont sauvegardées avant. Guilde doit être arrêtée."""
    m = lire(archive)
    verifier_arretee(donnees)
    reprendre_echange(donnees)
    neuf, ancien = donnees.with_name(f".{donnees.name}-neuf"), donnees.with_name(f".{donnees.name}-ancien")
    systeme.effacer_dossier(neuf, tant_pis=True)
    avant = None
    try:
        with zipfile.ZipFile(archive) as z:
            z.extractall(neuf)
            for i in z.infolist():                   # zipfile ne remet pas les droits (hooks git, fichiers privés)
                droits = (i.external_attr >> 16) & 0o777
                if droits and not i.is_dir():
                    (neuf / i.filename).chmod(droits)
        (neuf / MANIFESTE).unlink()
        with closing(sqlite3.connect(neuf / "guilde.sqlite")) as cx:
            if cx.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("sauvegarde abîmée : la base des conversations est illisible")
        if comptes(neuf / "guilde.sqlite") != m.get("comptes"):
            raise ValueError("sauvegarde abîmée : il manque des conversations")
        if (donnees / "guilde.sqlite").exists():
            avant = sauvegarder(donnees, raison="avant-restauration")
            _garder_acces(donnees / "guilde.sqlite", neuf / "guilde.sqlite")
        if donnees.exists():
            for nom in A_PART:
                if (donnees / nom).exists():
                    systeme.remplacer(donnees / nom, neuf / nom)
            systeme.remplacer(donnees, ancien)
        else:
            donnees.parent.mkdir(parents=True, exist_ok=True)
        systeme.remplacer(neuf, donnees)
    except BaseException:
        reprendre_echange(donnees)
        systeme.effacer_dossier(neuf, tant_pis=True)
        raise
    systeme.effacer_dossier(ancien, tant_pis=True)
    return {"restauree": m.get("cree_le"), "avant": avant.name if avant else None, "version_base": m.get("version_base")}


# Qui peut ouvrir Guilde ne se restaure pas : un téléphone retiré depuis la sauvegarde ne doit pas retrouver son accès,
# et l'appareil qui demande la restauration ne doit pas perdre le sien.
ACCES = ("appareils", "cles_acces", "defis", "deverrouillages", "abonnements_push", "appairages")


def _garder_acces(actuelle: Path, neuve: Path) -> None:
    with closing(sqlite3.connect(neuve, isolation_level=None)) as cx:
        cx.execute("ATTACH DATABASE ? AS ici", (str(actuelle),))
        colonnes = lambda base, t: [c[1] for c in cx.execute(f"PRAGMA {base}.table_info({t})")]
        if not colonnes("ici", "appareils") or not cx.execute("SELECT 1 FROM ici.appareils").fetchone():
            return
        cx.execute("BEGIN")
        for t in ACCES:
            communes = ", ".join(c for c in colonnes("main", t) if c in colonnes("ici", t))
            if communes:
                cx.execute(f"DELETE FROM main.{t}")
                cx.execute(f"INSERT INTO main.{t}({communes}) SELECT {communes} FROM ici.{t}")
        cx.execute("COMMIT")


def trouver(donnees: Path, nom: str) -> Path:
    f = donnees / DOSSIER / nom
    if Path(nom).name != nom or not nom.endswith(".zip") or nom.startswith(".") or not f.is_file():
        raise KeyError("sauvegarde introuvable")
    return f


def reprendre_echange(donnees: Path) -> None:
    """Coupure au milieu d'une restauration : les données d'avant reviennent à leur place, avec ce qui en était sorti."""
    neuf, ancien = donnees.with_name(f".{donnees.name}-neuf"), donnees.with_name(f".{donnees.name}-ancien")
    if ancien.exists() and not donnees.exists():
        systeme.remplacer(ancien, donnees)
    if neuf.exists() and donnees.exists():
        for nom in A_PART:
            if (neuf / nom).exists() and not (donnees / nom).exists():
                systeme.remplacer(neuf / nom, donnees / nom)


# --- depuis l'interface : appliqué au redémarrage ---------------------------------------------

def demander(donnees: Path, archive: Path | None) -> None:
    """Note une restauration (archive) ou un effacement complet (None) pour le prochain démarrage."""
    if archive is not None:
        lire(archive)
        ecrire_atomique(donnees / DEMANDE, json.dumps({"restaurer": archive.name}))
    else:
        ecrire_atomique(donnees / DEMANDE, json.dumps({"effacer": True}))


def appliquer_demande(donnees: Path) -> dict | None:
    """À l'ouverture, avant tout le reste. Une demande impossible est oubliée : Guilde démarre avec ce qu'elle a."""
    reprendre_echange(donnees)
    f = donnees / DEMANDE
    if not f.exists():
        return None
    verifier_arretee(donnees)
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        d = {}
    f.unlink()
    try:
        if d.get("effacer"):
            effacer(donnees)
            return {"effacee": True}
        nom = Path(str(d.get("restaurer") or "")).name
        return restaurer(donnees / DOSSIER / nom, donnees) if nom else None
    except (ValueError, OSError) as e:
        print(f"{PRODUIT} : restauration impossible, rien n'a changé ({e})", flush=True)
        return {"erreur": str(e)}


def effacer(donnees: Path) -> None:
    """Tout effacer : conversations, mémoire, agents, réglages, copies de travail et sauvegardes. Irréversible."""
    verifier_arretee(donnees)
    if not (donnees / "guilde.sqlite").exists() or donnees.resolve() in (Path.home(), Path(donnees.anchor)):
        raise ValueError(f"{donnees} n'est pas un dossier de données de {PRODUIT} : rien n'a été effacé")
    for x in donnees.iterdir():
        if x.is_dir() and not systeme.est_lien(x):
            systeme.effacer_dossier(x)
        else:
            x.unlink()
