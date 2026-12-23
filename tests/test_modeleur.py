"""Aides au Modeleur (même modèle, meilleur travail) : savoir de départ, retour après impression,
valeurs permises des outils Forge, aperçu décrit par le modèle de vision."""

import base64
import json

import conftest
import httpx
from fastapi.testclient import TestClient

from guilde.app import initialiser
from guilde.outils import ContexteTour
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\nfaux").decode()


def forge(g, monkeypatch):
    initialiser(g, "specialiste-3d")
    (g.cfg.donnees / "outils-mcp.yaml").write_text("forge:\n  url: http://forge.test/mcp/\n  agents: [specialiste]\n  externe: false\n")
    appels = []

    def faux_post(url, headers, timeout, json):
        if json["method"] == "tools/list":
            r = {"tools": [{"name": "regler_impression", "description": "réglages",
                            "inputSchema": {"properties": {"supports": {"type": "string", "enum": ["auto", "aucun", "arbre"]},
                                                           "qualite": {"type": "string", "enum": ["normale", "tres_fine"]},
                                                           "parois": {"type": "integer"}}}},
                           {"name": "trancher", "inputSchema": {"properties": {}}},
                           {"name": "ouvrir_projet", "inputSchema": {"properties": {"projet": {"type": "string"}}}},
                           {"name": "apercu", "inputSchema": {"properties": {}}}]}
        else:
            appels.append(json["params"])
            nom, args = json["params"]["name"], json["params"]["arguments"]
            textes = {"trancher": "v1 tranchée : 2 h 41, 71.1 g. Coût : 1.00 €", "apercu": "v1 : 70 × 60 × 63 mm",
                      "lire_code": "Code build123d de v1 :\n```\n# Boîte de rangement 100 mm\nresultat = Box(100, 60, 40)\n```",
                      "choisir_bobine": "Bobine PETG (14.00 €/kg) choisie.",
                      "gabarits_cao": ("Gabarit « boite » :\nLONGUEUR = 80\nresultat = Box(LONGUEUR, 50, 30)" if args.get("nom")
                                       else "Pièces modèles :\nLe plus proche de la demande : boite." if "boîte" in args.get("demande", "")
                                       else "Pièces modèles :\n- boite"),
                      "ajouter_gabarit_cao": "Pièce modèle « boite_de_rangement_100_mm » gardée.",
                      "utiliser_gabarit": "Nouvelle version v2 « boite : longueur 90 », 90 × 50 × 30 mm.",
                      "verifier_cotes": "v2 : demandé / obtenu\n- 100 / 100 mm OK\nConforme."}
            r = {"content": [{"type": "text", "text": textes.get(nom, "ok")}]
                 + ([{"type": "image", "data": PNG}] if nom == "apercu" else [])}
        return httpx.Response(200, text="data: " + __import__("json").dumps({"jsonrpc": "2.0", "id": json["id"], "result": r}))
    monkeypatch.setattr("guilde.mcp.poster", faux_post)
    return appels


def appel(g, outil, **arguments):
    f = g.fils.obtenir("prive:specialiste")
    c = ContexteTour(agent=g.moteur.agent("specialiste"), tour=None, fil=f, portees=g.fils.portees(f, "specialiste"))
    return json.loads(g.outils.executer("utiliser_outil", json.dumps({"serveur": "forge", "outil": outil,
                                                                       "arguments": arguments}), c))


def test_savoir_de_depart_importe_une_seule_fois(g):
    initialiser(g, "specialiste-3d")
    (g.cfg.donnees / "agents" / "specialiste" / "savoir.md").write_text(
        "# Savoir\nUn commentaire ignoré.\n- PETG : buse 250 °C, plateau 70 °C.\n- PLA : buse 210 °C.\n")
    assert g.souvenirs.importer_savoir_depart() == 2
    assert g.souvenirs.importer_savoir_depart() == 0
    s = next(x for x in g.souvenirs.lire("agent:specialiste") if x.texte.startswith("PLA"))
    g.souvenirs.supprimer(s.id)                                    # oublié par l'utilisateur : ne revient pas
    with open(g.cfg.donnees / "agents" / "specialiste" / "savoir.md", "a") as f:
        f.write("- ABS : capot fermé.\n")
    assert g.souvenirs.importer_savoir_depart() == 1
    assert sorted(x.texte[:3] for x in g.souvenirs.lire("agent:specialiste")) == ["ABS", "PET"]


def test_valeurs_permises_montrees_et_corrigees(g, monkeypatch):
    appels = forge(g, monkeypatch)
    f = g.fils.obtenir("prive:specialiste")
    c = ContexteTour(agent=g.moteur.agent("specialiste"), tour=None, fil=f, portees=g.fils.portees(f, "specialiste"))
    outils = json.loads(g.outils.executer("outils_externes", json.dumps({"serveur": "forge"}), c))["outils"]
    assert outils[0]["arguments"] == ["supports : auto|aucun|arbre", "qualite : normale|tres_fine", "parois"]
    appel(g, "regler_impression", supports="Aucun", qualite="Très fine", parois=4)
    assert appels[-1]["arguments"] == {"supports": "aucun", "qualite": "tres_fine", "parois": 4}
    appel(g, "regler_impression", supports="sans")                 # rien de proche : laissé tel quel (Forge explique)
    assert appels[-1]["arguments"] == {"supports": "sans"}


def test_retour_apres_impression(g, monkeypatch):
    forge(g, monkeypatch)
    appel(g, "ouvrir_projet", projet="essai-support")
    appel(g, "regler_impression", supports="aucun", parois=4)
    appel(g, "trancher")
    appel(g, "trancher")                                           # retranché : une seule carte
    assert g.retours.en_attente() == []                            # cachée tant que l'impression n'est pas finie
    assert [r["projet"] for r in g.retours.imprime("essai-support", "Essai support")] == ["essai-support"]
    en_attente = g.retours.en_attente()
    assert len(en_attente) == 1 and en_attente[0]["projet"] == "essai-support"
    assert "parois" in en_attente[0]["reglages"] and "2 h 41" in en_attente[0]["piece"]
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
        r = c.get("/api/retours-impression").json()
        assert r["retours"][0]["id"] == en_attente[0]["id"] and "warping" in r["defauts"]
        assert c.get("/api/etat").json()["lecons"] == 1                     # compté dans le badge « À décider »
        assert c.post(f"/api/retours-impression/{r['retours'][0]['id']}", json={"verdict": "bof"}, headers=H).status_code == 400
        ok = c.post(f"/api/retours-impression/{r['retours'][0]['id']}",
                    json={"verdict": "defauts", "defauts": ["fils", "inconnu"], "note": "un peu de fils sous la fente"},
                    headers=H).json()
        assert ok["savoir"] and c.get("/api/retours-impression").json()["retours"] == []
    s = next(x for x in g.souvenirs.lire("agent:specialiste") if x.id == ok["savoir"])
    assert "parois" in s.texte and "fils entre les parties" in s.texte and "sous la fente" in s.texte
    ev = g.base.tous("SELECT texte FROM evenements WHERE portee='agent:specialiste'")
    assert any("Retour d'impression" in e["texte"] for e in ev)


def test_pas_imprimee_ne_touche_pas_au_savoir(g, monkeypatch):
    forge(g, monkeypatch)
    appel(g, "trancher")
    assert g.retours.en_attente() == []
    from datetime import datetime, timedelta
    from guilde.fichiers import maintenant
    hier = (datetime.fromisoformat(maintenant()) - timedelta(hours=25)).isoformat()
    g.base.x("UPDATE retours_impression SET cree_le=?", (hier,))      # imprimée sans Forge : la carte vient après 24 h
    x = g.retours.en_attente()[0]
    assert g.retours.repondre(x["id"], "pas_imprimee")["savoir"] is None
    assert not g.souvenirs.lire("agent:specialiste")


def test_apercu_decrit_par_la_vision(g, monkeypatch):
    forge(g, monkeypatch)
    vus = []
    monkeypatch.setattr(g.outils.navigateur, "config", lambda: {"vision": {"url": "http://vision.test"}})
    monkeypatch.setattr(g.outils.navigateur, "decrire", lambda image, consigne: vus.append(image[:22]) or
                        "Support incliné, fente à l'avant, rien d'anormal.")
    r = appel(g, "apercu")
    assert r["apercu_decrit"].startswith("Support incliné") and vus == ["data:image/png;base64,"]
    monkeypatch.setattr(g.outils.navigateur, "config", lambda: {})
    assert "apercu_decrit" not in appel(g, "apercu")


def test_piece_modele_et_savoir_au_bon_moment(g, monkeypatch):
    appels = forge(g, monkeypatch)
    g.equipe.publier("prive:specialiste", "utilisateur", "Fais une boîte de rangement 100 × 60 × 40 mm en PETG")
    g.souvenirs.ajouter("agent:specialiste", "fait", "PETG : buse 250 °C, ventilateur faible.", "savoir de départ")
    g.souvenirs.ajouter("agent:specialiste", "fait", "Impression : boîte PETG, 2 parois. Résultat constaté par l'utilisateur : "
                        "réussie avec des défauts ; défauts : fils entre les parties.", "retour d'impression de l'utilisateur")
    r = appel(g, "creer_projet", nom="Boîte")
    assert r["piece_modele_proche"]["nom"] == "boite" and "LONGUEUR = 80" in r["piece_modele_proche"]["code"]
    r = appel(g, "executer_code_cao", code="resultat = Box(1, 1, 1)")        # code de zéro malgré le modèle : refusé une fois
    assert "utiliser_gabarit" in r["pas_execute"] and appels[-1]["name"] == "gabarits_cao"
    r = appel(g, "executer_code_cao", code="resultat = Box(1, 1, 1)")        # il insiste : exécuté
    assert "pas_execute" not in r and appels[-1]["name"] == "executer_code_cao"
    r = appel(g, "choisir_bobine", bobine="b1")
    assert r["ton_savoir"]["faits"][0].startswith("Impression : boîte PETG")   # le retour de l'utilisateur en premier
    assert "ton_savoir" not in appel(g, "regler_impression", supports="aucun")  # une fois par demande

    # Nouvelle demande : code écrit seul → la pièce modèle d'abord, puis exécuté au second essai.
    g.equipe.publier("prive:specialiste", "utilisateur", "Et une autre boîte, 120 mm")
    r = appel(g, "executer_code_cao", code="resultat = Box(120, 60, 40)")
    assert r["pas_execute"] and r["piece_modele_proche"]["nom"] == "boite" and appels[-1]["name"] == "gabarits_cao"
    assert "pas_execute" not in appel(g, "executer_code_cao", code="resultat = Box(120, 60, 40)")
    # Après avoir utilisé une pièce modèle, rien n'est bloqué ; une nouvelle version rappelle de vérifier les cotes.
    g.equipe.publier("prive:specialiste", "utilisateur", "Une troisième boîte")
    assert "verifier_cotes" in appel(g, "utiliser_gabarit", nom="boite", valeurs={"LONGUEUR": 90})["a_faire"]
    assert "pas_execute" not in appel(g, "ecrire_code_cao", demande="boîte 90 mm")


def test_piece_reussie_gardee_comme_modele(g, monkeypatch):
    appels = forge(g, monkeypatch)
    appel(g, "ouvrir_projet", projet="Essai boîte")
    appel(g, "trancher")
    x = g.retours.imprime("essai-boite")[0]
    assert x["code"] and g.base.un("SELECT code FROM retours_impression WHERE id=?", (x["id"],))["code"].startswith("# Boîte de rangement")
    r = g.retours.repondre(x["id"], "reussie", garder_modele=True)
    assert r["modele"]["ok"]
    a = appels[-1]
    assert a["name"] == "ajouter_gabarit_cao" and a["arguments"]["titre"] == "Boîte de rangement 100 mm"
    assert "rangement" in a["arguments"]["mots"] and "resultat = Box" in a["arguments"]["code"]


def test_journal_des_pieces_imprimees(g, monkeypatch):
    forge(g, monkeypatch)
    for projet, verdict, defauts in (("Support PETG", "reussie", []), ("Boîte PLA", "defauts", ["fils"]), ("Clip", "pas_imprimee", [])):
        appel(g, "ouvrir_projet", projet=projet)
        appel(g, "trancher")
        n = g.retours.imprime(projet)[0]["id"]
        g.retours.repondre(n, verdict, defauts, "note " + projet)
    f = g.fils.obtenir("prive:specialiste")
    c = ContexteTour(agent=g.moteur.agent("specialiste"), tour=None, fil=f, portees=g.fils.portees(f, "specialiste"))
    tout = json.loads(g.outils.executer("pieces_imprimees", "{}", c))["pieces"]
    assert [p["projet"] for p in tout] == ["Boîte PLA", "Support PETG"]                    # « pas imprimée » exclue
    pla = json.loads(g.outils.executer("pieces_imprimees", json.dumps({"requete": "boite"}), c))["pieces"]
    assert pla[0]["defauts"] == ["fils entre les parties"] and pla[0]["resultat"] == "réussie avec des défauts"
    ok = json.loads(g.outils.executer("pieces_imprimees", json.dumps({"reussies_seulement": True}), c))["pieces"]
    assert [p["projet"] for p in ok] == ["Support PETG"]


def test_cotes_de_la_demande_verifiees_seules(g, monkeypatch):
    appels = forge(g, monkeypatch)
    g.equipe.publier("prive:specialiste", "utilisateur", "Une boîte de 100 x 60 x 40 mm")
    r = appel(g, "utiliser_gabarit", nom="boite", valeurs={"LONGUEUR": 100})
    assert "Conforme" in r["cotes_verifiees"] and appels[-1] == {"name": "verifier_cotes",
                                                                 "arguments": {"dimensions": [100, 60, 40], "ordre_libre": True}}
    g.equipe.publier("prive:specialiste", "utilisateur", "Une boîte de 100 mm de long")         # cote nommée : sur X
    assert "Conforme" in appel(g, "utiliser_gabarit", nom="boite", valeurs={"LONGUEUR": 100})["cotes_verifiees"]
    assert appels[-1]["arguments"] == {"dimensions": [100.0, 0, 0]}
    g.equipe.publier("prive:specialiste", "utilisateur", "Une boîte solide")                     # aucune cote : rien
    assert "cotes_verifiees" not in appel(g, "utiliser_gabarit", nom="boite", valeurs={"LONGUEUR": 100})


def test_cotes_nommees_long_large_haut(g, monkeypatch):
    forge(g, monkeypatch)
    vus = []

    def faux_forge(agent, outil, args):
        vus.append(args)
        return "Conforme." if args["dimensions"] == [30.0, 80.0, 20.0] else "À corriger : Z +60 mm."
    monkeypatch.setattr(g.retours, "_appli", lambda serveur, agent, outil, args: faux_forge(agent, outil, args))
    r = g.retours._cotes_de("specialiste", "un profilé de 80 mm de long, 30 mm de large et 20 mm de haut")
    assert r == "Conforme." and vus == [{"dimensions": [80.0, 30.0, 20.0]}, {"dimensions": [30.0, 80.0, 20.0]}]
    vus.clear()
    assert g.retours._cotes_de("specialiste", "hauteur : 45 mm") == "À corriger : Z +60 mm." and vus == [{"dimensions": [0, 0, 45.0]}]
    assert g.retours._cotes_de("specialiste", "une pièce solide") is None


def test_outils_forge_natifs(g, monkeypatch):
    appels = forge(g, monkeypatch)
    initialiser(g, "chef-de-projet")
    (g.cfg.donnees / "outils-mcp.yaml").write_text("forge:\n  url: http://forge.test/mcp/\n  agents: [specialiste]\n"
                                                   "  sensibles: [trancher]\n  prefixe: forge3d\n  natifs: [regler_impression, trancher]\n")
    noms = [d["function"]["name"] for d in g.outils.definitions_pour("specialiste")]
    assert "forge3d_regler_impression" in noms and "forge3d_trancher" in noms and "forge3d_apercu" not in noms
    d = next(d for d in g.outils.definitions_pour("specialiste") if d["function"]["name"] == "forge3d_regler_impression")
    assert d["function"]["parameters"]["properties"]["supports"]["enum"] == ["auto", "aucun", "arbre"]
    assert not any(n.startswith("forge3d_") for n in (x["function"]["name"] for x in g.outils.definitions_pour("chef")))
    f = g.fils.obtenir("prive:specialiste")
    c = ContexteTour(agent=g.moteur.agent("specialiste"), tour=None, fil=f, portees=g.fils.portees(f, "specialiste"))
    r = json.loads(g.outils.executer("forge3d_regler_impression", json.dumps({"supports": "Aucun"}), c))
    assert appels[-1] == {"name": "regler_impression", "arguments": {"supports": "aucun"}} and r["erreur"] is False
    assert "astuce" not in r
    r = json.loads(g.outils.executer("utiliser_outil", json.dumps({"serveur": "forge", "outil": "regler_impression",
                                                                    "arguments": {"supports": "auto"}}), c))
    assert "forge3d_regler_impression" in r["astuce"]                          # l'ancien chemin marche, avec un rappel
    assert "forge3d_trancher" in json.loads(g.outils.executer("outils_externes", json.dumps({"serveur": "forge"}), c))["tes_outils_directs"]
    r = json.loads(g.outils.executer("forge3d_trancher", "{}", c))                 # sensible : carte, rien d'exécuté
    assert "en_attente_validation" in r and appels[-1]["name"] == "regler_impression"
    fc = g.fils.obtenir("prive:chef")
    cc = ContexteTour(agent=g.moteur.agent("chef"), tour=None, fil=fc, portees=g.fils.portees(fc, "chef"))
    assert "inconnu" in json.loads(g.outils.executer("forge3d_trancher", "{}", cc)).get("erreur", "")


def test_la_3d_va_au_modeleur_et_au_modele_principal(g, monkeypatch, faux):
    forge(g, monkeypatch)
    initialiser(g, "chef-de-projet")
    # Un agent sans Forge sait à qui confier une demande de 3D.
    assert "deleguer" in g.moteur._conseil_application("chef", "Modélise-moi un porte-clés")
    assert g.moteur._conseil_application("chef", "Range mes notes") is None
    assert g.moteur._conseil_application("specialiste", "Modélise-moi un porte-clés") is None
    # Avant le travail d'un agent branché à Forge, le modèle principal revient s'il n'est pas en service.
    orch = g.orchestrateur()
    bascules = []

    class FausseIA:
        def actif(self, f): return {"id": "gemma", "nom": "Gemma", "principal": False}
        def locaux(self): return [{"id": "qwen4", "nom": "Qwen4", "principal": True}]
        def action_changer(self, i): return lambda: (True, "ok")

    class FauxMode:
        bascule = None
        def etat(self): return {"fichier": "/x/gemma.gguf"}
        def basculer(self, mode, o, qui, action): bascules.append((mode, qui))
    orch.ia, orch.mode = FausseIA(), FauxMode()
    ligne = {"agent": "specialiste", "type": "message", "fil": "prive:specialiste"}
    assert orch._modele_principal_pour(ligne) and bascules == [("modele:qwen4", "guilde (travail 3D)")]
    assert "je remets Qwen4" in g.base.un("SELECT texte FROM journal WHERE fil='prive:specialiste' ORDER BY id DESC LIMIT 1")["texte"]
    assert not orch._modele_principal_pour({**ligne, "agent": "chef", "fil": "prive:chef"})   # pas de Forge : rien
    FausseIA.actif = lambda self, f: {"id": "qwen4", "nom": "Qwen4", "principal": True}
    assert not orch._modele_principal_pour(ligne)                                            # déjà le principal


def test_page_applications(g, monkeypatch):
    forge(g, monkeypatch)
    from guilde import permissions
    apps = permissions.applications(g)
    assert apps[0]["nom"] == "forge" and apps[0]["ouverte"] and {o["nom"] for o in apps[0]["outils"]} >= {"trancher", "apercu"}
    permissions.regler_outil(g, "forge", "trancher", "direct", True)
    permissions.regler_outil(g, "forge", "trancher", "accord", True)
    o = next(o for o in permissions.applications(g)[0]["outils"] if o["nom"] == "trancher")
    assert o["direct"] and o["accord"] and not o["accord_impose"]
    assert "forge_trancher" in [d["function"]["name"] for d in g.outils.definitions_pour("specialiste")]
    permissions.regler_outil(g, "forge", "trancher", "direct", False)
    assert not next(o for o in permissions.applications(g)[0]["outils"] if o["nom"] == "trancher")["direct"]
    import pytest
    with pytest.raises(ValueError):
        permissions.regler_outil(g, "inconnue", "x", "direct", True)


def test_outils_directs_courts_et_aide_complete(g, monkeypatch):
    from guilde.mcp import court
    longue = ("[Forge] MODIFIE la pièce : la découpe vraiment en morceaux (nouvelle version) — pour seulement regarder "
              "l'intérieur, utilise voir_coupe. Coupe la pièce par un plan perpendiculaire à un axe (x, y, z). [modifie le projet]")
    assert court(longue) == ("MODIFIE la pièce : la découpe vraiment en morceaux — pour seulement regarder l'intérieur, "
                             "utilise voir_coupe")
    assert court("Rendu PNG de la version en 4 vues (iso, face, droite, dessus) avec ses dimensions. Utilise-le.") == \
        "Rendu PNG de la version en 4 vues (iso, face, droite, dessus) avec ses dimensions"
    assert "(" not in court("Trucs (a, b, c, d, e, f, g, h, i, j, k, l, m, n, o, p, q, r, s, t, u, v, w, x, y, z, aa, bb, cc, dd, "
                            "ee, ff, gg, hh) et autres choses encore.")
    forge(g, monkeypatch)
    (g.cfg.donnees / "outils-mcp.yaml").write_text("forge:\n  url: http://forge.test/mcp/\n  agents: [specialiste]\n"
                                                   "  prefixe: forge3d\n  natifs: [regler_impression]\n")
    d = next(d for d in g.outils.definitions_pour("specialiste") if d["function"]["name"] == "forge3d_regler_impression")
    assert d["function"]["parameters"]["properties"]["supports"]["enum"] == ["auto", "aucun", "arbre"]
    assert "required" not in d["function"]["parameters"]
    # En cas d'erreur, l'outil direct rend sa description complète.
    monkeypatch.setattr(g.outils.mcp, "appeler", lambda *a: {"resultat": "valeur inconnue", "erreur": True})
    monkeypatch.setattr(g.outils.mcp, "description", lambda *a: "Règle l'impression. Pièce mécanique : solidite forte.")
    f = g.fils.obtenir("prive:specialiste")
    c = ContexteTour(agent=g.moteur.agent("specialiste"), tour=None, fil=f, portees=g.fils.portees(f, "specialiste"))
    r = json.loads(g.outils.executer("forge3d_regler_impression", json.dumps({"supports": "x"}), c))
    assert r["aide"].endswith("solidite forte.")


def test_outils_directs_stables_forge_ferme(g, monkeypatch):
    from guilde.mcp import ServeursMCP
    forge(g, monkeypatch)
    (g.cfg.donnees / "outils-mcp.yaml").write_text("forge:\n  url: http://forge.test/mcp/\n  agents: [specialiste]\n"
                                                   "  prefixe: forge3d\n  natifs: [regler_impression, trancher]\n")
    avant = g.outils.definitions_pour("specialiste")
    assert "forge3d_trancher" in {d["function"]["name"] for d in avant}

    def ferme(*a, **k):
        raise httpx.ConnectError("Connection refused")
    monkeypatch.setattr("guilde.mcp.poster", ferme)
    g.outils.mcp = ServeursMCP(g.cfg.donnees)        # Guilde redémarré pendant que Forge est fermé
    assert g.outils.definitions_pour("specialiste") == avant        # même liste, mot pour mot
    f = g.fils.obtenir("prive:specialiste")
    c = ContexteTour(agent=g.moteur.agent("specialiste"), tour=None, fil=f, portees=g.fils.portees(f, "specialiste"))
    r = json.loads(g.outils.executer("forge3d_trancher", "{}", c))
    assert "Forge est fermé" in r["erreur"] and "ouvrir Forge" in r["erreur"]


def test_aides_declarees_par_application(g, monkeypatch):
    """Les aides ne sont plus écrites pour Forge : chaque application les déclare (Forge : guilde/aides/forge.yaml)."""
    from guilde.retours import aides_declarees
    assert set(aides_declarees("forge", {})) == {"piece_modele", "savoir", "cotes", "retour_impression",
                                                     "resultat"}
    assert aides_declarees("inconnue", {}) == {} and aides_declarees("forge", {"aides": False}) == {}
    appels = forge(g, monkeypatch)
    # Une autre application déclare sa vérification de cotes dans son entrée d'outils-mcp.yaml ; Forge sans aides.
    (g.cfg.donnees / "outils-mcp.yaml").write_text(
        "forge:\n  url: http://forge.test/mcp/\n  agents: [specialiste]\n  aides: false\n"
        "atelier:\n  url: http://forge.test/mcp/\n  agents: [specialiste]\n"
        "  aides:\n    cotes: {signe: \"Nouvelle version\", verifier: verifier_cotes, apres: [utiliser_gabarit]}\n")
    g.equipe.publier("prive:specialiste", "utilisateur", "Une boîte de 100 x 60 x 40 mm")
    f = g.fils.obtenir("prive:specialiste")
    c = ContexteTour(agent=g.moteur.agent("specialiste"), tour=None, fil=f, portees=g.fils.portees(f, "specialiste"))

    def outil(serveur, quoi, **arguments):
        return json.loads(g.outils.executer("utiliser_outil", json.dumps({"serveur": serveur, "outil": quoi,
                                                                           "arguments": arguments}), c))
    assert "cotes_verifiees" not in outil("forge", "utiliser_gabarit", nom="boite")       # Forge : aides retirées
    assert "piece_modele_proche" not in outil("forge", "creer_projet", nom="Boîte")
    r = outil("atelier", "utiliser_gabarit", nom="boite")
    assert "Conforme" in r["cotes_verifiees"] and appels[-1]["name"] == "verifier_cotes"
    assert "piece_modele_proche" not in outil("atelier", "creer_projet", nom="Boîte")    # pas déclarée par l'atelier
    # Le retour d'impression garde l'application qui a tranché (pour garder la pièce modèle au bon endroit).
    (g.cfg.donnees / "outils-mcp.yaml").write_text("forge:\n  url: http://forge.test/mcp/\n  agents: [specialiste]\n")
    outil("forge", "ouvrir_projet", projet="Essai")
    outil("forge", "trancher")
    assert g.base.un("SELECT serveur FROM retours_impression")["serveur"] == "forge"

def test_resultat_verifie_avant_c_est_fait(g, monkeypatch, faux):
    """« Couche-le » : l'agent tranche sans coucher la pièce et dit « c'est prêt ». Le contrôle relit l'état dans Forge,
    le juge voit l'écart, l'agent est relancé une fois et couche la pièce ; sa réponse remplace la première."""
    appels = forge(g, monkeypatch)

    def script(messages, outils):
        texte = messages[-1].get("content") or ""
        if messages[-1]["role"] == "user" and "[Guilde] Vérification du résultat" in texte:
            return {"role": "assistant", "content": "", "tool_calls": [
                conftest.appel("utiliser_outil", serveur="forge", outil="orienter", arguments={"face": "cote"})]}
        if messages[-1]["role"] == "user":
            return {"role": "assistant", "content": "", "tool_calls": [
                conftest.appel("utiliser_outil", serveur="forge", outil="trancher", arguments={})]}
        if any("orienter" in json.dumps(m.get("tool_calls") or []) for m in messages[-3:]):
            return {"role": "assistant", "content": "Pièce couchée : 80 × 20 × 20 mm."}
        return {"role": "assistant", "content": "Tranchage terminé. C'est prêt pour l'impression."}
    faux.repondre = script
    faux.json_reponses = [{"conforme": False, "ecart": "La pièce est toujours debout (20 × 20 × 80 mm, Z = 80)."}]
    r = g.moteur.traiter_message("specialiste", "Couche-le.", 1)
    assert r.texte == "Pièce couchée : 80 × 20 × 20 mm."
    noms = [a["name"] for a in appels if a["name"] != "lire_code"]   # lire_code : la carte de retour d'impression
    assert noms == ["trancher", "etat_projet", "orienter"]          # un seul contrôle par demande
    assert "toujours debout" in json.dumps(faux.requetes, ensure_ascii=False)

    # Le juge trouve ça conforme : aucune relance, la réponse part telle quelle.
    faux.json_reponses = [{"conforme": True, "ecart": ""}]
    faux.repondre = lambda messages, outils: (
        {"role": "assistant", "content": "", "tool_calls": [
            conftest.appel("utiliser_outil", serveur="forge", outil="trancher", arguments={})]}
        if messages[-1]["role"] == "user" else {"role": "assistant", "content": "Tranchée : 2 h 41, 71.1 g."})
    assert g.moteur.traiter_message("specialiste", "Tranche-la.", 2).texte == "Tranchée : 2 h 41, 71.1 g."
    assert [a["name"] for a in appels if a["name"] != "lire_code"][3:] == ["trancher", "etat_projet"]
