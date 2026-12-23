"""Agents : chacun est un dossier de fichiers lisibles (fiche d'identité, carte, fil rouge, souvenirs)."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from . import systeme
from .fichiers import ecrire_atomique

from .config import MODELES_AGENTS, PACKS
from .memoire import FilRouge


@dataclass
class Agent:
    id: str
    dossier: Path
    meta: dict          # en-tête de la fiche (nom, avatar, réglage…), jamais envoyé au modèle
    fiche: str          # corps de la fiche, réinjecté intact à chaque appel
    carte: dict

    @property
    def nom(self) -> str:
        return self.meta.get("nom", self.id)

    @property
    def reglage(self) -> str:
        return self.meta.get("reglage", "courant")

    @property
    def portees(self) -> list[str]:
        """Ce que l'agent voit : le profil « Moi » et sa mémoire privée (salons et projets en phase 2)."""
        return ["moi", f"agent:{self.id}"]

    @property
    def chemin_fil_rouge(self) -> Path:
        return self.dossier / "fil-rouge.yaml"

    def fil_rouge(self) -> FilRouge:
        return FilRouge.charger(self.chemin_fil_rouge)


def lire_fiche(chemin: Path) -> tuple[dict, str]:
    texte = chemin.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", texte, re.S)
    if not m:
        return {}, texte.strip()
    return yaml.safe_load(m.group(1)) or {}, m.group(2).strip()


# Apparence de l'avatar (dessiné par web/statique/avatars.js, mêmes noms de formes). Sans choix de l'utilisateur, la
# forme et la couleur sont tirées de l'identifiant ; « perso: true » garde son choix. Ce n'est que l'en-tête de la
# fiche : le texte réinjecté au modèle ne change pas (aucun cache perdu).
FORMES = ("rond", "carre", "pilule", "capsule", "coussin", "dome", "goutte", "larme", "triangle", "losange", "pentagone",
          "hexagone", "octogone", "bouclier", "haricot", "nuage", "vague", "trefle", "croix", "etoile", "scintille",
          "festonne", "engrenage",
          "tesseract", "cellules16", "cellules24", "glome", "cellules5", "duocylindre", "clifford", "etoile4d",
          "spheretore", "berlingot4d", "hypergoutte", "haricot4d", "baie120", "klein")
# Les formes 4D ne se choisissent qu'à la main : jamais tirées d'après l'identifiant (web/statique/avatars.js).
FORMES_4D = FORMES[23:]
YEUX = ("ovales", "ronds", "grands", "points", "ecartes", "serres")

def _interface(donnees: Path) -> dict:
    try:
        d = yaml.safe_load((donnees / "interface.yaml").read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError):
        return {}
    return d if isinstance(d, dict) else {}


def _ecrire_interface(donnees: Path, d: dict) -> None:
    ecrire_atomique(donnees / "interface.yaml", "# Réglages de l'interface communs à tous les appareils (choisis dans l'application)\n"
                    + yaml.safe_dump(d, allow_unicode=True, sort_keys=False))


# Le rangement des conversations, commun à tous les appareils : en haut de la liste, hors de la liste, sans notification.
RANGEMENTS = ("epingles", "masques", "muets")


def rangement(donnees: Path) -> dict[str, list[str]]:
    d = _interface(donnees)
    return {k: [x for x in d[k] if isinstance(x, str)] if isinstance(d.get(k), list) else [] for k in RANGEMENTS}


def ranger(donnees: Path, fil: str, quoi: str, oui: bool) -> dict[str, list[str]]:
    if quoi not in RANGEMENTS:
        raise ValueError(f"rangement : {', '.join(RANGEMENTS)}")
    r = rangement(donnees)
    r[quoi] = [x for x in r[quoi] if x != fil] + ([fil] if oui else [])
    _ecrire_interface(donnees, {**_interface(donnees), **r})
    return r


def regler_avatar(donnees: Path, id_: str, avatar: dict | None) -> dict:
    """Remplace le bloc « avatar » de l'en-tête de la fiche (None : retour au tirage automatique). Le reste du
    fichier, commentaires compris, est gardé."""
    if avatar is None:
        voulu, bloc = {"perso": False}, "avatar:            # tiré au hasard d'après l'identifiant (l'utilisateur peut le choisir)\n  perso: false\n"
    else:
        forme, couleur = str(avatar.get("forme") or ""), str(avatar.get("couleur") or "")
        yeux = str(avatar.get("yeux") or "ovales")
        if forme not in FORMES:
            raise ValueError(f"forme : {', '.join(FORMES)}")
        if yeux not in YEUX:
            raise ValueError(f"yeux : {', '.join(YEUX)}")
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", couleur):
            raise ValueError("couleur : #RRVVBB")
        voulu = {"perso": True, "forme": forme, "couleur": couleur.upper(), "yeux": yeux}
        bloc = (f"avatar:            # choisi par l'utilisateur dans l'application\n  perso: true\n  forme: {forme}\n"
                f"  couleur: \"{couleur.upper()}\"\n  yeux: {yeux}\n")
    chemin = donnees / "agents" / id_ / "fiche.md"
    if not chemin.exists():
        raise ValueError(f"agent inconnu : {id_}")
    texte = chemin.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?\n)---\n", texte, re.S)
    if not m:
        raise ValueError("fiche sans en-tête : avatar non modifiable ici")
    tete = m.group(1)
    nouvelle, n = re.subn(r"^avatar:.*\n(?:[ \t]+.*\n|[ \t]*\n)*", bloc, tete, count=1, flags=re.M)
    if not n:
        nouvelle = tete + bloc
    meta = yaml.safe_load(nouvelle) or {}
    if meta.get("avatar") != voulu or meta.get("id") != id_:
        raise ValueError("en-tête de fiche inattendu : avatar non modifié")
    ecrire_atomique(chemin, "---\n" + nouvelle + "---\n" + texte[m.end():])
    return meta["avatar"]


def charger_agent(donnees: Path, id_: str) -> Agent:
    dossier = donnees / "agents" / id_
    if not (dossier / "fiche.md").exists():
        raise KeyError(f"agent inconnu : {id_}")
    meta, fiche = lire_fiche(dossier / "fiche.md")
    carte_f = dossier / "carte.yaml"
    carte = yaml.safe_load(carte_f.read_text(encoding="utf-8")) if carte_f.exists() else {}
    return Agent(id=id_, dossier=dossier, meta=meta, fiche=fiche, carte=carte or {})


def nommer(dossier: Path, nom: str) -> None:
    """Change le nom affiché d'un agent : en-tête, présentation et répliques de sa fiche, et sa carte. Son identifiant reste."""
    ancien = str(lire_fiche(dossier / "fiche.md")[0].get("nom") or dossier.name)
    for f in ("fiche.md", "carte.yaml"):
        if not (dossier / f).exists():
            continue
        t = (dossier / f).read_text(encoding="utf-8")
        t = re.sub(r"(?m)^nom:.*$", lambda _: f"nom: {json.dumps(nom, ensure_ascii=False)}", t, count=1)
        t = t.replace(f"**{ancien}**", f"**{nom}**")
        t = re.sub(rf"(?m)^{re.escape(ancien)} :", lambda _: f"{nom} :", t)           # ses répliques dans les exemples
        ecrire_atomique(dossier / f, t)


def lister_agents(donnees: Path) -> list[str]:
    return sorted(p.parent.name for p in (donnees / "agents").glob("*/fiche.md"))


def modeles() -> dict[str, Path]:
    """Les modèles d'agents fournis : ceux de base, puis ceux des packs facultatifs."""
    fiches = [*sorted(MODELES_AGENTS.glob("*/fiche.md")), *sorted(PACKS.glob("*/*/fiche.md"))]
    return {f.parent.name: f.parent for f in fiches}


def installer_modele(donnees: Path, modele: str, id_: str | None = None) -> Path:
    """Copie un modèle d'agent (fiche + carte) dans les données. Ne remplace jamais un agent existant."""
    source = modeles().get(modele)
    if source is None:
        raise KeyError(f"modèle inconnu : {modele} (disponibles : {', '.join(modeles())})")
    id_ = id_ or lire_fiche(source / "fiche.md")[0].get("id") or modele
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}", id_) or systeme.nom_reserve(id_):
        raise ValueError("identifiant d'agent : minuscules, chiffres, - et _ seulement")
    cible = donnees / "agents" / id_
    if (cible / "fiche.md").exists():
        return cible
    cible.mkdir(parents=True, exist_ok=True)
    for nom in ("fiche.md", "carte.yaml"):
        if (source / nom).exists():
            texte = (source / nom).read_text(encoding="utf-8")
            ancien = lire_fiche(source / "fiche.md")[0].get("id")
            if ancien and ancien != id_:
                texte = re.sub(rf"(?m)^id: {re.escape(ancien)}$", f"id: {id_}", texte)
            (cible / nom).write_text(texte, encoding="utf-8")
    return cible


def copier_agent(donnees: Path, source_id: str, id_: str) -> Path:
    """Duplique un agent existant (sa fiche et sa carte, pas sa mémoire)."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}", id_) or systeme.nom_reserve(id_):
        raise ValueError("identifiant d'agent : minuscules, chiffres, - et _ seulement")
    source = charger_agent(donnees, source_id).dossier
    cible = donnees / "agents" / id_
    if (cible / "fiche.md").exists():
        raise ValueError(f"l'agent {id_} existe déjà")
    cible.mkdir(parents=True, exist_ok=True)
    for nom in ("fiche.md", "carte.yaml"):
        if (source / nom).exists():
            texte = (source / nom).read_text(encoding="utf-8")
            (cible / nom).write_text(re.sub(rf"(?m)^id: {re.escape(source_id)}$", f"id: {id_}", texte), encoding="utf-8")
    return cible
