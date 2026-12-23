"""Révision des listes d'outils, à la consolidation de nuit (feuille de route 5.5).

Pour chaque agent : un outil de sa liste jamais utilisé depuis 30 jours est proposé au retrait ; un outil qu'il a
demandé plusieurs fois (demander_outil) sans l'avoir pour de bon est proposé à l'ajout. Ce sont des cartes pour
l'utilisateur (« reviser_outils », dans la conversation privée de l'agent, sans le réveiller) : rien ne change seul. Jamais
proposés au retrait : le socle, les outils que cite la méthode de sa fiche. Une proposition refusée ne revient pas
avant 90 jours.
"""

import json
import re
from datetime import datetime, timedelta

from .fichiers import maintenant
from .fiches import charger_agent, lister_agents
from .outils import SOCLE, outils_cites

JOURS_SANS_USAGE = 30
JOURS_APRES_REFUS = 90
DEMANDES_POUR_AJOUT = 2


def _il_y_a(jours: int) -> str:
    return (datetime.fromisoformat(maintenant()) - timedelta(days=jours)).isoformat(timespec="seconds")


def _utilises(base, agent: str, depuis: str, prefixes: dict[str, str]) -> set[str]:
    """Les outils appelés par l'agent depuis cette date ; un outil d'application compte sous son nom direct."""
    out = set()
    for r in base.tous("SELECT outil, arguments FROM audit WHERE agent=? AND cree_le>=?", (agent, depuis)):
        out.add(r["outil"])
        if r["outil"] == "utiliser_outil":
            s = re.search(r'"serveur"\s*:\s*"([^"]+)"', r["arguments"] or "")
            o = re.search(r'"outil"\s*:\s*"([^"]+)"', r["arguments"] or "")
            if s and o:
                out.add(f"{prefixes.get(s.group(1), s.group(1))}_{o.group(1)}")
    return out


def _refuses(base, agent: str, cle: str) -> set[str]:
    out = set()
    for r in base.tous("SELECT arguments FROM validations WHERE agent=? AND outil IN ('reviser_outils','demander_outil') "
                       "AND etat='refusee' AND decide_le>=?", (agent, _il_y_a(JOURS_APRES_REFUS))):
        try:
            a = json.loads(r["arguments"])
        except ValueError:
            continue
        out |= set(a.get(cle) or {}) | ({a["nom"]} if cle == "ajouter" and a.get("nom") else set())
    return out


def reviser_outils(moteur) -> dict:
    outils, base = moteur.outils, moteur.base
    validations = outils.validations
    prefixes = {n: (c or {}).get("prefixe") or n for n, c in (outils.mcp.config() if outils.mcp else {}).items()}
    attente = {v["agent"] for v in validations.en_attente() if v["outil"] == "reviser_outils"}
    cartes = 0
    for agent in lister_agents(moteur.cfg.donnees):
        if agent in attente:
            continue                  # une carte de révision attend déjà l'utilisateur : pas de doublon
        liste = outils.noms_outils(agent)
        retirer, ajouter = {}, {}
        premier = base.un("SELECT MIN(cree_le) AS d FROM audit WHERE agent=?", (agent,))["d"]
        if premier and premier <= _il_y_a(JOURS_SANS_USAGE):
            # Assez d'historique pour juger : un mois entier de travail.
            try:
                fiche = charger_agent(moteur.cfg.donnees, agent).fiche
            except (OSError, ValueError):
                fiche = ""
            gardes = SOCLE | outils_cites(fiche, liste) | _utilises(base, agent, _il_y_a(JOURS_SANS_USAGE), prefixes) \
                | _refuses(base, agent, "retirer")
            retirer = {n: f"jamais utilisé depuis {JOURS_SANS_USAGE} jours" for n in liste if n not in gardes}
        demandes: dict[str, list[str]] = {}
        for r in base.tous("SELECT arguments FROM audit WHERE agent=? AND outil='demander_outil' AND cree_le>=?",
                           (agent, _il_y_a(JOURS_SANS_USAGE))):
            try:
                a = json.loads(r["arguments"] or "{}")
            except ValueError:
                continue
            if a.get("nom"):
                demandes.setdefault(outils._trouver(str(a["nom"]), agent) or str(a["nom"]), []).append(
                    str(a.get("pourquoi") or ""))
        catalogue, refuses = outils.catalogue(agent), _refuses(base, agent, "ajouter")
        for nom, pourquoi in demandes.items():
            if len(pourquoi) >= DEMANDES_POUR_AJOUT and nom in catalogue and nom not in liste and nom not in refuses \
                    and not outils._acces_manquant(agent, nom):
                ajouter[nom] = f"demandé {len(pourquoi)} fois en {JOURS_SANS_USAGE} jours : {pourquoi[-1]}"[:160]
        if not retirer and not ajouter:
            continue
        morceaux = []
        if retirer:
            morceaux.append(f"retirer {len(retirer)} outil(s) jamais utilisé(s) depuis {JOURS_SANS_USAGE} jours "
                            f"({', '.join(retirer)})")
        if ajouter:
            morceaux.append(f"recevoir pour de bon {', '.join(ajouter)} (demandé plusieurs fois)")
        validations.demander(agent, f"prive:{agent}", "reviser_outils",
                             json.dumps({"retirer": retirer, "ajouter": ajouter}, ensure_ascii=False),
                             ("révision de nuit de ses outils : " + " ; ".join(morceaux))[:600])
        cartes += 1
    return {"cartes_outils": cartes}
