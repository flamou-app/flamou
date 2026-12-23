"""Des événements au savoir : à la consolidation de nuit, les retours d'impression et les passations deviennent un
savoir de métier synthétique, une ligne par matière et type de pièce (« PETG, support : 3 réussies sur 4… »), au lieu
de s'empiler fait par fait.

Impressions : calcul exact, sans modèle, à partir de tous les retours de l'utilisateur (même entrée, même texte). Une ligne
qui change remplace l'ancienne (corriger : l'ancienne reste, périmée) ; les faits « retour d'impression » qu'elle
résume sont périmés avec un renvoi vers elle (le journal pieces_imprimees garde tout le détail).
Passations : le modèle fusionne ce que l'agent a fait dans la journée avec son savoir synthétique existant.
L'utilisateur relit le tout dans donnees/agents/<id>/savoir-synthese.md.
"""

import hashlib
import json
import re
from collections import Counter

from .fichiers import ecrire_atomique
from .retours import DEFAUTS, MATIERE, VERDICTS

SOURCE = "savoir synthétique"
# Type de pièce reconnu dans le projet, la description de la pièce, le code (ligne « Mots : » des pièces modèles)
# ou la note de l'utilisateur. Le premier qui correspond l'emporte.
TYPES_PIECE = [
    ("support", r"support|pupitre|tablette|t[ée]l[ée]phone"),
    ("boîte", r"bo[iî]te|bac|rangement|organiseur|coffret|r[ée]cipient"),
    ("couvercle", r"couvercle"),
    ("boîtier électronique", r"bo[iî]tier"),
    ("entretoise ou bague", r"entretoise|bague|rondelle|douille"),
    ("équerre", r"[ée]querre|cornière"),
    ("crochet", r"crochet|patère"),
    ("clip", r"\bclips?\b|pince"),
    ("engrenage", r"engrenage|pignon"),
    ("figurine", r"figurine|statuette|personnage"),
    ("pièce mécanique", r"m[ée]canique|axe|palier|charni[èe]re|fixation|bride"),
]
LIBELLES_REGLAGES = {"qualite": "qualité", "solidite": "solidité", "supports": "supports", "adherence": "adhérence",
                     "parois": "parois", "remplissage_pct": "remplissage %"}


def _slug(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")


def matiere_de(r: dict) -> str:
    if r.get("matiere"):
        return str(r["matiere"]).upper()
    m = MATIERE.search(" ".join(str(r.get(k) or "") for k in ("reglages", "projet", "piece", "note")))
    return m.group(0).upper() if m else "matière inconnue"


def type_de(r: dict) -> str:
    texte = " ".join(str(r.get(k) or "") for k in ("projet", "piece", "note")).lower()
    mots = re.search(r"Mots\s*:\s*(.*)", r.get("code") or "")
    texte += " " + (mots.group(1).lower() if mots else "")
    return next((nom for nom, motif in TYPES_PIECE if re.search(motif, texte)), "pièce")


def _reglages(r: dict) -> str:
    """Réglages lisibles d'une impression : regler_impression en mots, les clés OrcaSlicer telles quelles."""
    parts = []
    for ligne in (r.get("reglages") or "").splitlines():
        outil, _, args = ligne.partition(" ")
        try:
            a = json.loads(args or "{}")
        except ValueError:
            continue
        if outil == "regler_impression":
            parts += [f"{LIBELLES_REGLAGES.get(k, k)} {v}" for k, v in a.items()]
        elif outil == "modifier_reglages":
            parts += [f"{k}={v}" for k, v in list((a.get("valeurs") or {}).items())[:4]]
        elif outil in ("choisir_filament",) and a.get("profil"):
            parts.append(f"profil {a['profil']}")
    return ", ".join(dict.fromkeys(parts))


def texte_synthese(matiere: str, type_: str, retours: list[dict]) -> str:
    n = len(retours)
    v = Counter(r["verdict"] for r in retours)
    ok = v["reussie"] + v["defauts"]
    morceaux = [f"{matiere}, {type_} : {ok} impression{'s' if ok > 1 else ''} réussie{'s' if ok > 1 else ''} sur {n}"]
    if v["defauts"] or v["ratee"]:
        morceaux[0] += f" ({v['defauts']} avec défauts, {v['ratee']} ratée{'s' if v['ratee'] > 1 else ''})"
    reussies = [r for r in retours if r["verdict"] == "reussie"]
    if reussies:
        regl = Counter(_reglages(r) for r in reussies if _reglages(r))
        if regl:
            meilleur, fois = regl.most_common(1)[0]
            morceaux.append(f"réglages qui ont marché : {meilleur} ({fois} fois)")
    defauts = Counter(DEFAUTS[d] for r in retours for d in json.loads(r.get("defauts") or "[]") if d in DEFAUTS)
    if defauts:
        morceaux.append("défauts vus : " + ", ".join(f"{d}{f' ×{k}' if k > 1 else ''}" for d, k in defauts.most_common(4)))
    ratees = [r for r in retours if r["verdict"] == "ratee" and _reglages(r)]
    if ratees:
        morceaux.append(f"réglages d'une impression ratée : {_reglages(ratees[-1])}")
    notes = [r["note"] for r in retours if r.get("note")][-2:]
    if notes:
        morceaux.append("notes de l'utilisateur : " + " / ".join(f"« {x[:140]} »" for x in notes))
    return " ; ".join(morceaux) + f" (dernière le {max(r['repondu_le'] for r in retours)[:10]})."


def _actif(souvenirs, portee: str, prefixe: str):
    return next((s for s in souvenirs.lire(portee) if not s.perime and (s.origine or "").startswith(prefixe)), None)


def _ecrire(souvenirs, portee: str, prefixe: str, texte: str) -> str | None:
    """Une seule ligne vivante par sujet : rien ne change si le texte est le même, sinon elle remplace l'ancienne."""
    h = hashlib.sha256(texte.encode()).hexdigest()[:10]
    ancien = _actif(souvenirs, portee, prefixe)
    if ancien is not None and ancien.texte == texte:
        return None
    if ancien is not None:
        return souvenirs.corriger(ancien.id, texte, SOURCE, origine=prefixe + h)[1].id
    return souvenirs.ajouter(portee, "fait", texte, SOURCE, origine=prefixe + h).id


def synthese_impressions(base, souvenirs) -> dict:
    lignes = [dict(r) for r in base.tous("SELECT * FROM retours_impression WHERE statut='repondu' "
                                         "AND verdict IN ('reussie','defauts','ratee') ORDER BY id")]
    groupes: dict[tuple, list] = {}
    for r in lignes:
        groupes.setdefault((r["agent"], matiere_de(r), type_de(r)), []).append(r)
    bilan = {"savoirs": 0, "faits_resumes": 0}
    for (agent, matiere, type_), retours in groupes.items():
        portee = f"agent:{agent}"
        prefixe = f"savoir:impression:{_slug(matiere)}:{_slug(type_)}:"
        nouveau = _ecrire(souvenirs, portee, prefixe, texte_synthese(matiere, type_, retours))
        if nouveau:
            bilan["savoirs"] += 1
        vivant = _actif(souvenirs, portee, prefixe)
        for r in retours:          # les faits un par un, désormais résumés par la ligne de synthèse
            fait = next((s for s in souvenirs.lire(portee) if s.origine == f"retour-impression:{r['id']}"
                         and not s.perime), None)
            if fait is not None and vivant is not None:
                souvenirs.perimer(fait.id, "résumé dans le savoir synthétique", remplace_par=vivant.id)
                bilan["faits_resumes"] += 1
    return bilan


SCHEMA_PASSATIONS = {
    "type": "object",
    "properties": {"savoirs": {"type": "array", "items": {
        "type": "object",
        "properties": {"sujet": {"type": "string"}, "texte": {"type": "string"}},
        "required": ["sujet", "texte"]}}},
    "required": ["savoirs"],
}
CONSIGNE_PASSATIONS = """\
Tu tiens le savoir de métier d'un agent. Voici son savoir synthétique actuel (une ligne par sujet), puis les
passations de ses tâches de la journée (ce qui a été fait, vérifié, les problèmes).
Rends le savoir mis à jour : une entrée par sujet (sujet = 2 à 4 mots, ex. « pièces cotées », « boîtes »), texte
= une ou deux phrases générales et utiles la prochaine fois (méthode qui a marché, piège rencontré, chiffres
clés). Fusionne avec le savoir existant (même sujet = même entrée, mise à jour) ; ne recopie pas les détails d'une
tâche ; garde les entrées existantes que la journée ne change pas. 8 entrées au plus. Liste vide si rien d'utile."""


def synthese_passations(base, souvenirs, llm, depuis: str) -> dict:
    bilan = {"savoirs_taches": 0}
    # Les tâches marquées « contenu externe » n'y entrent pas : ce savoir est donné à l'agent comme sûr.
    lignes = base.tous("SELECT h.qui, h.details FROM taches_historique h LEFT JOIN taches t ON t.id=h.tache "
                       "WHERE h.evenement='passation' AND h.cree_le>? AND COALESCE(t.externe, 0)=0 ORDER BY h.id", (depuis,))
    par_agent: dict[str, list] = {}
    for l in lignes:
        d = json.loads(l["details"] or "{}")
        if l["qui"] and l["qui"] != "utilisateur":
            par_agent.setdefault(l["qui"].removeprefix("agent:"), []).append(d)
    for agent, passations in par_agent.items():
        portee = f"agent:{agent}"
        try:
            existants = [s for s in souvenirs.lire(portee)
                         if not s.perime and (s.origine or "").startswith("savoir:taches:")]
        except ValueError:
            continue
        entree = ("Savoir actuel :\n" + ("\n".join(f"- {s.texte}" for s in existants) or "(rien)")
                  + "\n\nPassations du jour :\n" + "\n".join(
                      f"- fait : {d.get('fait', '')[:500]} | vérifié : {d.get('preuves', '')[:200]} | "
                      f"problèmes : {d.get('problemes', '')[:200]}" for d in passations))
        data, _ = llm.json([{"role": "system", "content": CONSIGNE_PASSATIONS},
                            {"role": "user", "content": entree[-12000:]}], SCHEMA_PASSATIONS, max_tokens=900)
        for e in (data.get("savoirs") or [])[:8]:
            sujet, texte = " ".join(str(e.get("sujet", "")).split())[:40], " ".join(str(e.get("texte", "")).split())
            if sujet and len(texte) > 15:
                if _ecrire(souvenirs, portee, f"savoir:taches:{_slug(sujet)}:", f"{sujet[0].upper()}{sujet[1:]} : {texte}"):
                    bilan["savoirs_taches"] += 1
    return bilan


def rendre(souvenirs, donnees) -> None:
    """donnees/agents/<id>/savoir-synthese.md : ce que l'utilisateur relit (un fichier par agent qui a un savoir synthétique)."""
    for portee in souvenirs.portees_existantes():
        if not portee.startswith("agent:"):
            continue
        actifs = [s for s in souvenirs.lire(portee) if not s.perime and s.source == SOURCE]
        if not actifs:
            continue
        imp = sorted(s.texte for s in actifs if (s.origine or "").startswith("savoir:impression:"))
        tac = sorted(s.texte for s in actifs if (s.origine or "").startswith("savoir:taches:"))
        texte = "# Savoir de métier synthétique\n\nMis à jour à chaque consolidation de nuit (retours d'impression, " \
                "passations). Pour corriger une ligne, dis-le à l'agent ou retire-la dans sa mémoire.\n"
        if imp:
            texte += "\n## Impressions\n\n" + "\n".join(f"- {t}" for t in imp) + "\n"
        if tac:
            texte += "\n## Tâches\n\n" + "\n".join(f"- {t}" for t in tac) + "\n"
        ecrire_atomique(donnees / "agents" / portee.split(":", 1)[1] / "savoir-synthese.md", texte)
