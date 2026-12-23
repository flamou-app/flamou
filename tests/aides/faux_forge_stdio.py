"""Faux Forge (serveur MCP stdio) pour les tests du banc : projets, versions cotées, pièces modèles, réglages,
orientation et tranchage, sans CAO ni slicer. Assez de vrai pour vérifier un résultat final."""
import json
import re
import sys

ETAT = {"projet": None, "versions": [], "reglages": {}, "bobine": None, "tranchees": set()}
OUTILS = ["lister_projets", "creer_projet", "ouvrir_projet", "etat_projet", "gabarits_cao", "utiliser_gabarit",
          "verifier_cotes", "regler_impression", "lister_bobines", "choisir_bobine", "orienter", "trancher",
          "preparer_envoi_imprimante", "lire_code"]
GABARITS = {"boite": {"LONGUEUR": 80, "LARGEUR": 50, "HAUTEUR": 30},
            "rondelle": {"DIAMETRE": 20, "EPAISSEUR": 2, "TROU": 5},
            "support_telephone": {"LARGEUR": 70, "PROFONDEUR": 60, "HAUTEUR": 90}}


def courante():
    return ETAT["versions"][-1] if ETAT["versions"] else None


def texte_v(v):
    x, y, z = v["dim"]
    return f"{v['id']} « {v['titre']} », {x:g} × {y:g} × {z:g} mm"


def nouvelle(titre, dim, trous=()):
    v = {"id": f"v{len(ETAT['versions']) + 1}", "titre": titre, "dim": [float(d) for d in dim], "trous": list(trous)}
    ETAT["versions"].append(v)
    return f"Nouvelle version {texte_v(v)}."


def appeler(nom, a):
    v = courante()
    if nom == "creer_projet":
        ETAT.update(projet=a["nom"], versions=[], tranchees=set())
        return f"Projet {a['nom']} créé et ouvert."
    if nom == "etat_projet":
        return f"Projet « {ETAT['projet']} ». Version courante : {texte_v(v) if v else 'aucune'}."
    if nom == "lister_projets":
        return f"Projets : {ETAT['projet'] or 'aucun'}"
    if nom == "gabarits_cao":
        if a.get("nom"):
            return "\n".join(f"{k} = {x}" for k, x in GABARITS[a["nom"]].items())
        demande = (a.get("demande") or "").lower()
        proche = next((g for g in GABARITS if g.split("_")[0][:5] in demande), None)
        return "Pièces modèles : " + ", ".join(GABARITS) + (f"\nLe plus proche de la demande : {proche}." if proche else "")
    if nom == "utiliser_gabarit":
        val = {**GABARITS[a["nom"]], **(a.get("valeurs") or {})}
        if a["nom"] == "rondelle":
            return nouvelle("rondelle", [val["DIAMETRE"], val["DIAMETRE"], val["EPAISSEUR"]], [val["TROU"]])
        return nouvelle(a["nom"], list(val.values()))
    if nom == "verifier_cotes":
        if v is None:
            return "Erreur : aucune version."
        voulu, d = list(a.get("dimensions") or []), v["dim"]
        if a.get("ordre_libre"):
            voulu, d = sorted(voulu, reverse=True), sorted(d, reverse=True)
        defauts = [f"{x:g} → {y:g}" for x, y in zip(voulu, d) if x and abs(x - y) > 0.5]
        for t in a.get("trous") or []:
            if not any(abs(t["diametre"] - x) <= 0.3 for x in v["trous"]):
                defauts.append(f"trou {t['diametre']:g} absent")
        return f"{v['id']} : demandé / obtenu\n" + ("Conforme." if not defauts else "À corriger : " + " ; ".join(defauts) + ".")
    if nom == "regler_impression":
        ETAT["reglages"].update(a)
        return "Réglages : " + json.dumps(ETAT["reglages"], ensure_ascii=False)
    if nom == "lister_bobines":
        return "Bobines : b1 PLA noir, b2 PETG gris, b3 PETG-CF noir"
    if nom == "choisir_bobine":
        ETAT["bobine"] = a.get("bobine")
        return f"Bobine {a.get('bobine')} choisie."
    if nom == "orienter":
        x, y, z = v["dim"]
        if z <= min(x, y):
            return f"{v['id']} est déjà bien orientée."
        return nouvelle(v["titre"] + " couchée", sorted([x, y, z], reverse=True)).replace("Nouvelle version", "Nouvelle version orientée")
    if nom == "trancher":
        if v is None:
            return "Erreur : aucune version."
        ETAT["tranchees"].add(v["id"])
        return f"{v['id']} tranchée : 1 h 10, 21.0 g. Coût : 0.40 €."
    if nom == "lire_code":
        return "Code de la version : (gabarit)"
    if nom == "preparer_envoi_imprimante":
        return "Envoyé à l'imprimante."
    return f"Erreur : outil inconnu {nom}"


for ligne in sys.stdin:
    d = json.loads(ligne)
    if "id" not in d:
        continue
    if d["method"] == "initialize":
        r = {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "faux-forge"}}
    elif d["method"] == "tools/list":
        r = {"tools": [{"name": n, "description": f"[Forge] {n.replace('_', ' ')}.", "inputSchema": {"type": "object",
                        "properties": {}}} for n in OUTILS]}
    else:
        texte = appeler(d["params"]["name"], d["params"].get("arguments") or {})
        r = {"content": [{"type": "text", "text": texte}], "isError": texte.startswith("Erreur")}
    print(json.dumps({"jsonrpc": "2.0", "id": d["id"], "result": r}, ensure_ascii=False), flush=True)
