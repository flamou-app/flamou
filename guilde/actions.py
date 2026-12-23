"""Ce que l'utilisateur fait lui-même sur la mémoire (terminal ou interface web) : mêmes effets partout.

Chaque action laisse un événement (l'agent concerné en est informé à son prochain tour) et un
commit dans le dépôt git des données (retour arrière possible).
"""

from .app import Guilde
from .memoire import Souvenir


def retenir(g: Guilde, portee: str, type_: str, texte: str) -> Souvenir:
    s = g.souvenirs.ajouter(portee, type_, texte, "utilisateur")
    g.base.evenement(portee, "utilisateur", f"L'utilisateur a noté lui-même ({s.id}) : {s.texte}")
    g.depot.enregistrer(f"utilisateur : retenir {s.id}")
    return s


def corriger(g: Guilde, id_: str, texte: str) -> tuple[Souvenir, Souvenir]:
    ancien, n = g.souvenirs.corriger(id_, texte, "utilisateur")
    g.base.evenement(ancien.portee, "utilisateur", f"L'utilisateur a corrigé {ancien.id} « {ancien.texte} » en {n.id} : {n.texte}")
    g.depot.enregistrer(f"utilisateur : corriger {ancien.id} -> {n.id}")
    return ancien, n


def confirmer(g: Guilde, id_: str) -> tuple[Souvenir, Souvenir]:
    """L'utilisateur reprend à son compte un fait noté d'après un mail ou une page : il devient un fait comme les autres."""
    s = g.souvenirs.trouver(id_)
    if s is None:
        raise KeyError(f"souvenir introuvable : {id_}")
    return corriger(g, id_, s.texte)


def oublier(g: Guilde, id_: str) -> Souvenir:
    s = g.souvenirs.supprimer(id_)
    g.base.evenement(s.portee, "utilisateur", f"L'utilisateur a fait oublier le souvenir {s.id} ; ne t'en sers plus.")
    g.depot.enregistrer(f"utilisateur : oublier {s.id}")
    return s


def decider_lecon(g: Guilde, id_: str, valider: bool, pour_equipe: bool | None = None,
                  texte: str | None = None, rubrique: str | None = None) -> dict | None:
    """L'utilisateur décide d'un ajout proposé à l'identité : pour l'agent, pour toute l'équipe (pour_equipe), retouché
    (texte, rubrique), ou refusé. Validé, il entre aussitôt dans le socle du ou des agents concernés."""
    from .memoire.identite import RUBRIQUES
    l = next((x for x in g.lecons.lire() if x["id"] == id_), None)
    if l is None:
        raise KeyError(f"proposition introuvable : {id_}")
    if not valider:
        g.lecons.decider(id_, "refusee")
        g.base.evenement(f"agent:{l['agent']}", "utilisateur", f"Proposition refusée par l'utilisateur : {l['texte']}")
        g.depot.enregistrer(f"utilisateur : proposition {id_} refusée")
        return None
    rubrique = rubrique or l.get("rubrique") or "methode"
    if rubrique not in RUBRIQUES or rubrique == "experience":
        raise ValueError("rubrique : personnalite, metier, methode ou relation")
    equipe = l.get("equipe", False) if pour_equipe is None else bool(pour_equipe)
    texte = " ".join((texte or l["texte"]).split())
    x = g.identites.ajouter("equipe" if equipe else l["agent"], rubrique, texte, "utilisateur")
    g.lecons.decider(id_, "validee", texte_valide=texte, rubrique=rubrique, equipe=equipe)
    portee = "equipe" if equipe else f"agent:{l['agent']}"
    g.base.evenement(portee, "utilisateur", f"Validé par l'utilisateur ({'toute l’équipe' if equipe else 'pour toi'}) : {texte}")
    g.depot.enregistrer(f"utilisateur : identité {x['id']} validée ({'équipe' if equipe else l['agent']})")
    return x
