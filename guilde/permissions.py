"""Page Permissions : pour chaque agent, ses comptes, serveurs d'outils, dépôts de code et règles
« toujours autoriser », modifiables et révocables en un clic. Les listes « agents » des fichiers de
réglages (comptes.yaml, outils-mcp.yaml, projets.yaml) restent la seule source de vérité."""

from pathlib import Path

import yaml

from . import bac, systeme
from .fichiers import ecrire_atomique
from .outils import FAMILLES, LIBELLES_FAMILLES, TOUJOURS

FICHIERS = {"compte": "comptes.yaml", "serveur": "outils-mcp.yaml", "projet": "projets.yaml"}
# Famille d'outils qui va avec chaque genre d'accès : donner l'accès donne aussi les outils qui servent à s'en servir.
FAMILLE_DU_GENRE = {"compte": "mail", "serveur": "applications", "projet": "code"}


def _entete(texte: str) -> str:
    """Garde les commentaires du début du fichier."""
    lignes = []
    for l in texte.splitlines():
        if not l.startswith("#"):
            break
        lignes.append(l)
    return "\n".join(lignes) + ("\n" if lignes else "")


def avec_entete(avant: str, c: dict) -> str:
    """Un fichier de réglages réécrit, avec les commentaires de son début."""
    return _entete(avant) + yaml.safe_dump(c, allow_unicode=True, sort_keys=False, width=110)


def regler_autonomie(g, agent: str | None, niveau: str) -> None:
    if agent is not None and agent not in g.equipe.agents():
        raise ValueError(f"agent inconnu : {agent}")
    g.reglages.regler_autonomie(agent, niveau)
    g.depot.enregistrer(f"utilisateur : {agent or 'agents sans réglage'} {'devient' if agent else 'deviennent'} {niveau}")


def _bac(g, agent: str) -> dict:
    a = g.reglages.bac(agent)
    ouverts = [c for c, _ in a.dossiers]
    return {"tout_le_pc": a.tout_le_pc, "internet": a.internet, "dossiers": [{"chemin": c, "ecrire": e} for c, e in a.dossiers],
            "refus": [_proposer(g, d) for d in g.base.lire_etat(f"bac:refus:{agent}", []) or [] if d not in ouverts]}


def _proposer(g, chemin: str) -> dict:
    """Ce qu'on peut ouvrir pour ce chemin demandé : lui-même, ou le dossier d'un fichier. Sinon, pourquoi on ne peut pas."""
    p = Path(chemin)
    try:
        return {"chemin": chemin, "dossier": str(bac.verifier_dossier(str(p.parent if p.is_file() else p), g.cfg.donnees)), "raison": ""}
    except (ValueError, OSError) as e:
        return {"chemin": chemin, "dossier": None, "raison": str(e)}


def regler_bac(g, agent: str, quoi: str, valeur) -> dict:
    """Ce que les commandes de cet agent voient du PC. « oublier » : retire un dossier demandé de la liste des refus."""
    if agent not in g.equipe.agents():
        raise ValueError(f"agent inconnu : {agent}")
    cle = f"bac:refus:{agent}"
    if quoi != "oublier":
        g.reglages.regler_bac(agent, quoi, valeur)
        g.depot.enregistrer(f"utilisateur : bac à sable de {agent}, {quoi}")
    if quoi in ("ouvrir", "oublier"):
        ouverts = [Path(c) for c, _ in g.reglages.bac(agent).dossiers]
        g.base.ecrire_etat(cle, [d for d in g.base.lire_etat(cle, []) or [] if d != valeur
                                 and not any(o == Path(d) or o in Path(d).parents for o in ouverts)])
    return _bac(g, agent)


def tableau(g) -> dict:
    donnees = g.cfg.donnees
    reglages = {genre: (yaml.safe_load((donnees / f).read_text(encoding="utf-8")) or {}) if (donnees / f).exists() else {}
                for genre, f in FICHIERS.items()}
    regles = g.validations.regles()
    espaces = g.outils.espaces.en_service() if g.outils.espaces is not None else {}
    agents = []
    for a in g.equipe.agents():
        familles = g.outils.familles(a)
        acces = {genre: [{"nom": n, "acces": a in (c.get("agents") or [])} for n, c in r.items()]
                 for genre, r in reglages.items()}
        # Familles d'outils (mémoire et équipe : toujours) : ce que l'agent relit au début de chaque conversation.
        acces["famille"] = [{"nom": f, "libelle": LIBELLES_FAMILLES[f], "acces": f in familles}
                            for f in FAMILLES if f not in TOUJOURS]
        # Espaces de projet (bureau commun d'une équipe d'agents, guilde/espaces.py).
        if g.outils.espaces is not None:
            acces["espace"] = [{"nom": p, "libelle": e.get("nom") or p,
                                "acces": any(d.get("agent") == a for d in e.get("domaines") or [])}
                               for p, e in espaces.items()]
        agents.append({"id": a, "nom": g.equipe.nom("agent:" + a), "acces": acces,
                       "autonomie": g.reglages.autonomie(a), "bac": _bac(g, a),
                       "regles": [r for r in regles if r["agent"] == a]})
    return {"agents": agents, "autonomie": {"defaut": g.reglages.autonomie_par_defaut(), "bac_a_sable": bac.bac_a_sable(), "raison": bac.etat()["raison"],
                                              "tout_le_pc": True, "manque": bac.etat().get("manque")},
            "comptes": g.outils.comptes.etat() if g.outils.comptes else [],
            "secrets": g.outils.comptes.trousseau.lister() if g.outils.comptes else []}


def regler_famille(g, agent: str, famille: str, oui: bool) -> None:
    """Écrit le choix dans la carte de l'agent (ligne « familles: [...] ») ; le reste de la carte ne bouge pas."""
    if famille not in FAMILLES or famille in TOUJOURS:
        raise ValueError(f"famille : {', '.join(f for f in FAMILLES if f not in TOUJOURS)}")
    actuelles = [x for x in g.outils.familles(agent) if x not in TOUJOURS]
    _ecrire_familles(g, agent, [x for x in FAMILLES if x not in TOUJOURS
                                and (x == famille and oui or x != famille and x in actuelles)])
    g.depot.enregistrer(f"utilisateur : {agent} {'reçoit' if oui else 'perd'} les outils {LIBELLES_FAMILLES[famille]}")


def appliquer_proposition(g, agent: str, acces: dict) -> None:
    """Accès et familles d'outils proposés par le Forgeron pour un agent, après la validation de l'utilisateur (carte
    d'installation) : familles dans la carte, accès dans les fichiers de réglages, outils directs des applications."""
    for genre, cle in (("serveur", "applications"), ("projet", "projets"), ("compte", "comptes")):
        for nom in acces.get(cle) or []:
            regler(g, agent, genre, nom, True)
    if acces.get("familles") is not None:
        _ecrire_familles(g, agent, [x for x in FAMILLES if x not in TOUJOURS and x in acces["familles"]])
    for serveur, outils in (acces.get("outils_directs") or {}).items():
        for outil in outils:
            regler_outil(g, serveur, outil, "direct", True)
    if acces.get("outils"):
        # Choix outil par outil, avec leurs raisons (montrés sur la carte) : remplace le choix précédent.
        g.outils.ecrire_choix(agent, dict(acces["outils"].get("retirer") or {}), dict(acces["outils"].get("ajouter") or {}))
    g.depot.enregistrer(f"utilisateur : accès de {agent} validés à l'installation")


def _ecrire_familles(g, agent: str, voulues: list[str]) -> None:
    f = g.cfg.donnees / "agents" / agent / "carte.yaml"
    texte = f.read_text(encoding="utf-8") if f.exists() else f"id: {agent}\n"
    lignes, sauter = [], False
    for l in texte.splitlines():
        if l.startswith("familles:"):
            sauter = True
            continue
        if sauter and (l.startswith(" ") or l.startswith("-")):
            continue
        sauter = False
        lignes.append(l)
    lignes.append(f"familles: [{', '.join(voulues)}]   # familles d'outils (mémoire et équipe : toujours)")
    ecrire_atomique(f, "\n".join(lignes) + "\n")


def regler(g, agent: str, genre: str, nom: str, acces: bool) -> None:
    if agent not in g.equipe.agents():
        raise ValueError(f"agent inconnu : {agent}")
    if genre == "famille":
        return regler_famille(g, agent, nom, acces)
    if genre == "espace":
        if acces:
            g.outils.espaces.ajouter_agent(nom, agent)
        else:
            g.outils.espaces.retirer_agent(nom, agent)
        g.depot.enregistrer(f"utilisateur : {agent} {'entre dans' if acces else 'quitte'} l'espace du projet {nom}")
        return
    if genre not in FICHIERS:
        raise ValueError(f"genre : {', '.join(FICHIERS)}, famille, espace")
    f = g.cfg.donnees / FICHIERS[genre]
    texte = f.read_text(encoding="utf-8") if f.exists() else ""
    c = yaml.safe_load(texte) or {}
    if nom not in c:
        raise ValueError(f"{genre} inconnu : {nom}")
    liste = [x for x in (c[nom].get("agents") or []) if x != agent] + ([agent] if acces else [])
    c[nom]["agents"] = liste
    ecrire_atomique(f, avec_entete(texte, c))
    if genre == "serveur" and g.outils.mcp is not None:
        g.outils.mcp._listes.pop(nom, None)
    g.depot.enregistrer(f"utilisateur : {agent} {'reçoit' if acces else 'perd'} l'accès {genre} {nom}")
    if acces:
        agenda = genre == "compte" and c[nom].get("type") == "agenda"         # un agenda vient avec ses outils, pas ceux des mails
        donner_famille(g, agent, "agenda" if agenda else FAMILLE_DU_GENRE[genre])


def donner_famille(g, agent: str, famille: str) -> None:
    """Familles choisies à la main dans la carte : un nouvel accès apporte aussi ses outils."""
    carte = g.outils._carte(agent)
    if isinstance(carte.get("familles"), list) and famille not in carte["familles"]:
        regler_famille(g, agent, famille, True)


def applications(g, seule: str | None = None) -> list[dict]:
    """Chaque application (serveur d'outils) et ses outils : donné en direct aux agents (natifs), demande l'accord
    de l'utilisateur (sensibles). La liste des outils se lit quand l'application est ouverte."""
    from .mcp import MOTS_SENSIBLES, ErreurMCP
    mcp = g.outils.mcp
    out = []
    for nom, c in (mcp.config() if mcp else {}).items():
        if seule not in (None, nom):
            continue
        try:
            outils = (mcp.relire if c.get("confirmer") == "ecritures" else mcp._outils)(nom, c)
            ouverte = True
        except (ErreurMCP, OSError, ValueError):
            outils, ouverte = [], False
        natifs, sensibles = set(c.get("natifs") or []), set(c.get("sensibles") or [])
        strict = c.get("confirmer") == "ecritures"           # ajoutée depuis la page Connexions

        def impose(outil: str) -> bool:
            return mcp.est_engageant(outil) if strict else any(m in outil.lower() for m in MOTS_SENSIBLES)
        out.append({"nom": nom, "description": c.get("description", ""), "ouverte": ouverte,
                    "prefixe": c.get("prefixe") or nom, "agents": c.get("agents") or [],
                    "outils": [{"nom": t["name"], "description": (t.get("description") or "")[:160],
                                "direct": t["name"] in natifs, "accord": t["name"] in sensibles or impose(t["name"])
                                or mcp.ecrit(nom, t["name"]), "accord_impose": impose(t["name"])}
                               for t in outils]})
    return out


def regler_outil(g, serveur: str, outil: str, quoi: str, oui: bool) -> None:
    """direct : donné tel quel aux agents (liste natifs) ; accord : demande l'accord de l'utilisateur (liste sensibles)."""
    cle = {"direct": "natifs", "accord": "sensibles"}.get(quoi)
    if cle is None:
        raise ValueError("quoi : direct ou accord")
    f = g.cfg.donnees / FICHIERS["serveur"]
    texte = f.read_text(encoding="utf-8") if f.exists() else ""
    c = yaml.safe_load(texte) or {}
    if serveur not in c:
        raise ValueError(f"application inconnue : {serveur}")
    c[serveur][cle] = [x for x in (c[serveur].get(cle) or []) if x != outil] + ([outil] if oui else [])
    if quoi == "accord" and c[serveur].get("confirmer") == "ecritures":
        # Ici, ce qui n'est pas en lecture seule demande l'accord d'office : « libres » garde les exceptions voulues.
        c[serveur]["libres"] = [x for x in (c[serveur].get("libres") or []) if x != outil] + ([] if oui else [outil])
    ecrire_atomique(f, avec_entete(texte, c))
    g.depot.enregistrer(f"utilisateur : {serveur}/{outil} {'devient' if oui else 'n’est plus'} "
                        f"{'un outil direct' if quoi == 'direct' else 'soumis à son accord'}")
