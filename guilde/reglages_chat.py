"""Réglages d'une conversation, à côté du champ de saisie : autonomie, recherche en ligne, raisonnement.

- Autonomie : celle de chaque agent (reglages.py, la même que Profil › Permissions et l'accueil). Une conversation n'a pas
  la sienne : un agent qui change de fil garde le même niveau, et celui d'un salon est celui de chaque membre.
- Recherche en ligne et raisonnement : propres à la conversation (état « reglages_chat:<fil> » de la base, donc les mêmes sur
  le PC et le téléphone). Une tâche suit la conversation d'où elle vient. Éteints au départ.
"""

import re

from . import profils
from .reglages import NIVEAUX

AUTONOMIES = {
    "prudent": ("Prudent", "Chaque commande attend ton accord."),
    "equilibre": ("Équilibré", "Les commandes partent seules dans le dossier protégé de l'agent (une fois la protection du PC installée) ; ailleurs, elles attendent ton accord."),
    "autonome": ("Autonome", "Les commandes partent seules, même hors du dossier protégé. À choisir exprès."),
}
NOTE_AUTONOMIE = ("Dans les trois cas, envoyer un mail, payer, publier ou supprimer demande toujours ton accord, ainsi que toute "
                  "commande lancée après un contenu venu d'Internet.")
CHAMPS = ("recherche_en_ligne", "raisonnement")


def _cle(fil_id: str) -> str:
    return f"reglages_chat:{fil_id}"


def porteur(g, fil_id: str):
    """La conversation qui porte les réglages : une tâche suit celle d'où elle vient. Fil inconnu : KeyError (404)."""
    if fil_id.startswith("prive:"):
        g.moteur.agent(fil_id.removeprefix("prive:"))
    return g.fils.racine(g.fils.obtenir(fil_id))


def actifs(base, fils, fil_id: str) -> dict:
    """{recherche_en_ligne, raisonnement} de la conversation, en booléens ; lu par le moteur à chaque tour."""
    try:
        racine = fils.racine(fils.obtenir(fil_id)).id
    except KeyError:
        return {c: False for c in CHAMPS}
    etat = base.lire_etat(_cle(racine), {})
    etat = etat if isinstance(etat, dict) else {}
    return {c: etat.get(c) is True for c in CHAMPS}


# « Cherche la météo », « search the web for… » : l'utilisateur demande lui-même d'aller sur Internet. Ses affaires à lui (mails,
# fichiers, souvenirs…) se cherchent ailleurs.
_WEB = re.compile(r"\b(?:sur|dans|on|in|the)\s+(?:le\s+|the\s+)?(?:web|internet|net|google)\b|\ben\s+ligne\b|\bonline\b|\bsearch the web\b", re.I)
_CHERCHE = re.compile(r"(?:^|[.!?,;:\n]\s*|\b(?:peux|peut|pourrais|veux|voudrais|aimerais|va|vas|can you|could you|please|et)\b[^.!?\n]{0,25})"
                      r"\b(?:re)?cherche[rsz]?\b|(?:^|[.!?\n]\s*|\b(?:can you|could you|please)\s+)(?:search|look up|find out)\b", re.I)
_VERBE = re.compile(r"\b(?:(?:re)?cherche|regarde|vérifie|verifie|trouve|renseigne|look|check|find|search)", re.I)
_DU_MOMENT = re.compile(r"\b(?:météo|meteo|actualités?|dernières nouvelles|weather|forecast|latest news)\b", re.I)
_A_LUI = re.compile(r"\b(?:mails?|e-?mails?|courriers?|messages?|fichiers?|dossiers?|documents?|notes?|souvenirs?|mémoires?|agendas?|"
                    r"conversations?|projets?|code|dépôt|téléphone|contacts?|photos?|pc|ordinateur|disque|files?|folders?|inbox|"
                    r"memory|memories|calendar|project|phone|computer|repo)\b", re.I)
_SANS = re.compile(r"\b(?:sans|pas|jamais|don'?t|do not|without|never)\b[^.!?\n]{0,30}\b(?:re)?(?:cherche|search|internet|web|en ligne|online)", re.I)


def demande_une_recherche(texte: str) -> bool:
    """L'utilisateur demande-t-il, dans ces mots, une recherche sur Internet ?"""
    texte = str(texte or "")[:600].replace("’", "'")
    if _SANS.search(texte):
        return False
    if _WEB.search(texte) and _VERBE.search(texte):
        return True
    if _CHERCHE.search(texte):
        return not _A_LUI.search(texte)
    return bool(_DU_MOMENT.search(texte) and not _A_LUI.search(texte)
                and re.search(r"\?|^\s*(?:quel|donne|dis|montre|what|give|show|tell)", texte, re.I))


def ouvrir_le_web(base, fils, fil_id: str) -> None:
    """Une recherche demandée dans cette conversation : les outils web y restent, sans obliger à chercher à chaque message."""
    cle = f"web_demande:{fils.racine(fils.obtenir(fil_id)).id}"
    if base.lire_etat(cle, False) is not True:
        base.ecrire_etat(cle, True)


def web_ouvert(base, fils, fil_id: str) -> bool:
    try:
        racine = fils.racine(fils.obtenir(fil_id)).id
    except KeyError:
        return False
    return actifs(base, fils, fil_id)["recherche_en_ligne"] or base.lire_etat(f"web_demande:{racine}", False) is True


def _membres(g, fil) -> list[str]:
    agents = g.equipe.agents()
    return [m for m in fil.membres if m in agents]


def _recherche_possible(g, membres: list[str]) -> str | None:
    """None si au moins un membre peut chercher sur le web, sinon la raison, en français."""
    if any(g.reglages.bac(m).internet for m in membres):
        return None
    return "Internet est coupé pour cet agent (Profil › Permissions et comptes)."


def _raisonnement_possible(g, fil_id: str) -> str | None:
    if g.claude is not None and g.claude.modele(fil_id) == "claude":
        return "Claude règle lui-même sa réflexion : ce bouton ne change rien avec lui."
    p = getattr(g.llm, "profil", profils.GENERIQUE)
    if p.reglages.get("planification") == p.reglages.get("courant"):
        return "Ce modèle n'a pas de mode de réflexion plus poussée."
    return None


def lire(g, fil_id: str) -> dict:
    fil = porteur(g, fil_id)
    membres = _membres(g, fil)
    niveaux = {m: g.reglages.autonomie(m) for m in membres}
    valeurs = set(niveaux.values())
    commun = valeurs.pop() if len(valeurs) == 1 else "mixte" if valeurs else g.reglages.autonomie_par_defaut()
    etat = actifs(g.base, g.fils, fil.id)
    nr, nraison = _recherche_possible(g, membres), _raisonnement_possible(g, fil.id)
    return {
        "fil": fil.id,
        "autonomie": {
            "niveau": commun, "libelle": AUTONOMIES[commun][0] if commun in AUTONOMIES else "Selon l'agent",
            "agents": [{"id": m, "nom": g.equipe.nom("agent:" + m), "niveau": n, "libelle": AUTONOMIES[n][0]}
                       for m, n in niveaux.items()],
            "choix": [{"id": n, "libelle": AUTONOMIES[n][0], "resume": AUTONOMIES[n][1]} for n in NIVEAUX],
            "note": NOTE_AUTONOMIE,
        },
        "recherche_en_ligne": {"actif": etat["recherche_en_ligne"], "disponible": nr is None, "raison": nr,
                               "resume": "L'agent cherche sur le web avant de répondre."},
        "raisonnement": {"actif": etat["raisonnement"], "disponible": nraison is None, "raison": nraison,
                         "resume": "L'agent réfléchit plus longtemps avant de répondre : plus précis, plus lent."},
    }


def regler(g, fil_id: str, corps: object) -> dict:
    """Corps : {autonomie?: prudent|equilibre|autonome, agent?: id, recherche_en_ligne?: bool, raisonnement?: bool}.
    Tout est vérifié avant la première écriture."""
    if not isinstance(corps, dict):
        raise ValueError("corps JSON attendu sous forme d'objet")
    fil = porteur(g, fil_id)
    membres = _membres(g, fil)
    voulus = {c: corps[c] for c in CHAMPS if corps.get(c) is not None}
    if not voulus and corps.get("autonomie") is None:
        raise ValueError("précise au moins un champ : autonomie, recherche_en_ligne ou raisonnement")
    for c, v in voulus.items():
        if not isinstance(v, bool):
            raise ValueError(f"« {c} » : true ou false")
    niveau, cibles = corps.get("autonomie"), membres
    if niveau is not None:
        if niveau not in NIVEAUX:
            raise ValueError(f"autonomie : {', '.join(NIVEAUX)}")
        if (agent := corps.get("agent")) is not None:
            if agent not in membres:
                raise ValueError(f"{agent} n'est pas dans cette conversation")
            cibles = [agent]
        if not cibles:
            raise ValueError("aucun agent dans cette conversation")
    if voulus.get("recherche_en_ligne") and (raison := _recherche_possible(g, membres)):
        raise ValueError(raison)
    if voulus.get("raisonnement") and (raison := _raisonnement_possible(g, fil.id)):
        raise ValueError(raison)
    if voulus:
        g.base.ecrire_etat(_cle(fil.id), {**actifs(g.base, g.fils, fil.id), **voulus})
    for m in cibles if niveau is not None else []:
        g.reglages.regler_autonomie(m, niveau)
    return lire(g, fil.id)
