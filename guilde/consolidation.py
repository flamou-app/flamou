"""Consolidation « sommeil » : relit la mémoire, fusionne les doublons, résume la journée.

Phase 1 : lancée à la main (`guilde consolider`). Elle deviendra automatique la nuit
avec les routines (phase 6). C'est aussi le seul moment où le socle des agents change
(profil « Moi », leçons validées) : ensuite on les réchauffe.
"""

import json
from datetime import datetime

from .agent import Moteur
from .fichiers import date_lisible, ecrire_atomique, maintenant
from .fiches import lister_agents
from .llm import Annulation

SCHEMA_RANGEMENT = {
    "type": "object",
    "properties": {
        "fusions": {"type": "array", "items": {
            "type": "object",
            "properties": {"ids": {"type": "array", "items": {"type": "string"}}, "texte": {"type": "string"}},
            "required": ["ids", "texte"]}},
        "contradictions": {"type": "array", "items": {
            "type": "object",
            "properties": {"ancien": {"type": "string"}, "nouveau": {"type": "string"}},
            "required": ["ancien", "nouveau"]}},
    },
    "required": ["fusions", "contradictions"],
}

CONSIGNE_RANGEMENT = """\
Tu ranges une mémoire. Voici des souvenirs, un par ligne : identifiant, date, type, texte.
1. fusions : groupes de souvenirs qui disent la même chose (au moins 2 identifiants), avec un texte
   fusionné, court, qui garde toutes les précisions.
2. contradictions : paires où un souvenir plus récent rend faux un plus ancien (ancien, nouveau).
Sois prudent : en cas de doute, ne fusionne pas et ne signale rien. Listes vides si rien à faire."""

LIBELLES = {"preference": "Préférences", "fait": "Faits", "decision": "Décisions"}


def rendre_profil(souvenirs) -> str:
    """Profil « Moi » placé dans le socle de tous les agents. Rendu déterministe (même entrée, même texte).
    Un fait noté d'après un contenu externe (mail, page) n'y entre pas tant que l'utilisateur ne l'a pas confirmé : le
    socle est lu comme sûr par tous les agents, à chaque tour. Il reste en mémoire (chercher_souvenirs)."""
    tous = [s for s in souvenirs if not s.perime]
    actifs = sorted((s for s in tous if not s.externe), key=lambda s: (s.type, s.cree_le, s.id))
    blocs = []
    for type_, titre in LIBELLES.items():
        lignes = [f"- {s.texte} ({s.id}, {s.valide_depuis[:10]})" for s in actifs if s.type == type_]
        if lignes:
            blocs.append(f"## {titre}\n" + "\n".join(lignes))
    if (n := len(tous) - len(actifs)):
        blocs.append(f"({n} autre{'s' if n > 1 else ''} noté{'s' if n > 1 else ''} d'après un contenu externe, à confirmer : "
                     "chercher_souvenirs)")
    return "\n\n".join(blocs) + "\n" if blocs else ""


def consolider(moteur: Moteur, annulation: Annulation | None = None, avec_modele: bool = True) -> dict:
    cfg, base, souvenirs, llm = moteur.cfg, moteur.base, moteur.souvenirs, moteur.llm
    depuis = base.lire_etat("derniere_consolidation", "")
    bilan = {"fusions": 0, "contradictions": 0, "journaux": 0, "agents": []}

    # 1. Doublons et contradictions, portée par portée (sortie JSON imposée, sans outils).
    if avec_modele:
        for portee in souvenirs.portees_existantes():
            tous = souvenirs.lire(portee)
            rang = {s.id: i for i, s in enumerate(tous)}   # ordre d'écriture : départage les égalités de date
            actifs = {s.id: s for s in tous if not s.perime}
            if len(actifs) < 2:
                continue
            liste = "\n".join(f"{s.id} | {s.valide_depuis[:10]} | {s.type} | {s.texte}" for s in actifs.values())
            data, _ = llm.json([{"role": "system", "content": CONSIGNE_RANGEMENT},
                                {"role": "user", "content": liste}], SCHEMA_RANGEMENT, max_tokens=1500)
            for f in data.get("fusions", []):
                ids = [i for i in dict.fromkeys(f.get("ids", [])) if i in actifs]
                if len(ids) < 2 or not f.get("texte", "").strip():
                    continue
                if len({actifs[i].externe for i in ids}) > 1:
                    continue           # jamais un fait sûr fondu avec un fait venu d'un mail ou d'une page
                type_ = actifs[ids[0]].type
                n = souvenirs.ajouter(portee, type_, f["texte"],
                                      "consolidation" + ("|externe" if actifs[ids[0]].externe else ""))
                for i in ids:
                    souvenirs.perimer(i, "fusionné", remplace_par=n.id)
                    actifs.pop(i)
                bilan["fusions"] += 1
            for c in data.get("contradictions", []):
                a, n = actifs.get(c.get("ancien")), actifs.get(c.get("nouveau"))
                # Prudence : seul un souvenir plus récent peut en périmer un plus ancien, et un contenu externe ne rend
                # jamais faux ce que l'utilisateur a dit.
                if a and n and a.id != n.id and not (n.externe and not a.externe) and (n.valide_depuis, rang[n.id]) > (a.valide_depuis, rang[a.id]):
                    souvenirs.perimer(a.id, "contredit par un souvenir plus récent", remplace_par=n.id)
                    actifs.pop(a.id)
                    bilan["contradictions"] += 1

    # 1 bis. Rétention : utilisations versées dans les fichiers, ce qui ne sert plus est rangé à part.
    bilan.update(souvenirs.retention())

    # 1 ter. Des événements au savoir : retours d'impression et passations → savoir de métier synthétique.
    from . import savoir
    bilan.update(savoir.synthese_impressions(base, souvenirs))
    if avec_modele:
        bilan.update(savoir.synthese_passations(base, souvenirs, llm, depuis))
    savoir.rendre(souvenirs, cfg.donnees)

    # 1 quater. Listes d'outils : outils inutilisés depuis 30 jours, outils souvent demandés → cartes pour l'utilisateur.
    from .revision import reviser_outils
    bilan.update(reviser_outils(moteur))
    bilan.update(moteur.outils.recalculer_ranges())     # outils rangés : refaits avec le socle, une fois par nuit

    # 2. Profil « Moi » : versé dans le socle (l'identité apprise y entre dès que l'utilisateur la valide).
    ecrire_atomique(cfg.donnees / "moi" / "profil.md", rendre_profil(souvenirs.lire("moi")))

    # 3. Journal de la journée résumé, fil par fil (cherchable ensuite avec chercher_conversations).
    jour = datetime.fromisoformat(maintenant()).date().isoformat()
    for f in moteur.fils.lister():
        lignes = base.tous("SELECT auteur, texte, cree_le, meta FROM journal WHERE fil=? AND cree_le>? AND type='message' "
                           "ORDER BY id", (f.id, depuis))
        if not lignes or not avec_modele:
            continue
        texte = "\n".join(f"[{l['cree_le'][11:16]}] {moteur.equipe.nom(l['auteur'])} : {l['texte']}"
                          for l in lignes)[-18000:]
        rep = llm.discuter([{"role": "system", "content": "Tu résumes un journal de conversation, en français, "
                                                          "en 5 à 10 puces factuelles : demandes, décisions, "
                                                          "faits appris, choses en suspens."},
                            {"role": "user", "content": texte}], None, "courant", max_tokens=600,
                           annulation=annulation)
        resume = (rep.message.get("content") or "").strip()
        if resume:
            ecrire_atomique(cfg.donnees / "journal" / f.id.replace(":", "-") / f"{jour}.md",
                            f"# {f.nom} — journal du {date_lisible()}\n\n{resume}\n")
            externe = any(json.loads(l["meta"] or "{}").get("externe") for l in lignes)
            base.journaliser(f.id, "guilde", resume, type_="resume_jour", meta={"externe": True} if externe else None)
            bilan["journaux"] += 1

    # 4. Point de reprise : chaque agent en est informé au début de son prochain tour.
    for agent_id in lister_agents(cfg.donnees):
        base.evenement(f"agent:{agent_id}", "consolidation",
                       f"Consolidation du {date_lisible()} : profil de l'utilisateur mis à jour, "
                       f"{bilan['fusions']} doublon(s) fusionné(s), {bilan['contradictions']} fait(s) périmé(s), "
                       f"{bilan['ranges']} souvenir(s) rangé(s) à part (plus proposés d'office, toujours cherchables).")
    base.ecrire_etat("derniere_consolidation", maintenant())
    moteur.depot.enregistrer(f"consolidation : {bilan['fusions']} fusions, {bilan['contradictions']} contradictions")
    bilan["agents"] = lister_agents(cfg.donnees)
    return bilan
