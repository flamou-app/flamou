"""Packs facultatifs : des agents et des applications pour un usage précis (guilde/packs/<nom>/pack.yaml).

Rien n'est installé tant qu'on ne le demande pas. Un pack n'ajoute que ce qui manque : un agent ou un réglage déjà là n'est
jamais remplacé, et une application n'est branchée que si elle est installée sur ce PC.
"""

from pathlib import Path

import yaml

from .config import PACKS
from .fichiers import ecrire_atomique
from .fiches import installer_modele, lire_fiche, modeles


def lister() -> dict[str, dict]:
    return {f.parent.name: yaml.safe_load(f.read_text(encoding="utf-8")) for f in sorted(PACKS.glob("*/pack.yaml"))}


def installer(g, nom: str) -> dict:
    """Rend {agents, applications, absentes} : ce qui vient d'être ajouté, et les applications pas trouvées sur ce PC."""
    pack = lister().get(nom)
    if pack is None:
        raise KeyError(f"pack inconnu : {nom} (disponibles : {', '.join(lister())})")
    out = {"agents": [], "applications": [], "absentes": []}
    agents = []
    for modele in pack.get("agents") or []:
        id_ = str(lire_fiche(modeles()[modele] / "fiche.md")[0]["id"])
        agents.append(id_)
        if id_ not in g.equipe.agents():
            installer_modele(g.cfg.donnees, modele)
            out["agents"].append(id_)
    f = g.cfg.donnees / "outils-mcp.yaml"
    texte = f.read_text(encoding="utf-8") if f.exists() else ""
    serveurs = yaml.safe_load(texte) or {}
    for app, c in (pack.get("applications") or {}).items():
        if app in serveurs:
            continue
        if not Path(str(c["present"])).expanduser().exists():
            out["absentes"].append(app)
            continue
        serveurs[app] = {**c["reglages"], "agents": agents}
        out["applications"].append(app)
    if out["applications"]:
        from .permissions import avec_entete
        ecrire_atomique(f, avec_entete(texte, serveurs))
    g.depot.enregistrer(f"utilisateur : pack {nom}")
    return out
