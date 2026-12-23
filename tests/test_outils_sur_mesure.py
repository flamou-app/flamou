"""Outils sur mesure (feuille de route, bloc 5) : socle garanti, choix outil par outil, demander_outil, aide."""

import json

import yaml

from guilde import permissions
from guilde.fiches import installer_modele
from guilde.outils import SOCLE, ContexteTour


def noms(g, agent, fil=None):
    return [d["function"]["name"] for d in g.outils.definitions_pour(agent, fil)]


def ctx(g, agent, fil=None):
    f = g.fils.obtenir(fil or f"prive:{agent}")
    return ContexteTour(agent=g.moteur.agent(agent), tour=None, fil=f, portees=g.fils.portees(f, agent))


def lancer(g, qui, outil, fil=None, **args):
    return json.loads(g.outils.executer(outil, json.dumps(args, ensure_ascii=False), ctx(g, qui, fil)))


def carte(g, agent, **cles):
    f = g.cfg.donnees / "agents" / agent / "carte.yaml"
    c = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    c.update(cles)
    f.write_text(yaml.safe_dump(c, allow_unicode=True), encoding="utf-8")


# --- 5.1 socle garanti ---------------------------------------------------------------

def test_socle_toujours_donne_meme_si_la_carte_le_retire(g):
    installer_modele(g.cfg.donnees, "relecteur")
    assert {"carnet", "deleguer", "passer_la_main", "demander_outil", "aide_outil", "chercher_souvenirs"} <= SOCLE
    carte(g, "relecteur", familles=[], outils_retires={n: "essai" for n in SOCLE} | {"relire": "pas besoin"})
    n = set(noms(g, "relecteur"))
    assert SOCLE <= n                    # ni les familles ni un retrait n'enlèvent le socle
    assert "relire" not in n             # au-dessus du socle, le retrait vaut
    with_carte = g.outils.familles("relecteur")
    assert with_carte[:3] == ["memoire", "equipe", "aide"]
    # Permissions ne propose pas de retirer le socle.
    p = next(a for a in permissions.tableau(g)["agents"] if a["id"] == "relecteur")
    assert not {"memoire", "equipe", "aide"} & {x["nom"] for x in p["acces"]["famille"]}


def test_aide_outil_explique_et_liste_ce_qu_on_peut_demander(g):
    installer_modele(g.cfg.donnees, "relecteur")
    carte(g, "relecteur", familles=["relecture"])
    r = lancer(g, "relecteur", "aide_outil", nom="deleguer")
    assert r["dans_ta_liste"] and "apres" in r["parametres"] and "spécialité" in r["description"]
    r = lancer(g, "relecteur", "aide_outil", recherche="fichier")
    assert "lire_fichier" in {x["outil"] for x in r["a_demander"]}
    assert not any(x["outil"].startswith("mail_") for x in lancer(g, "relecteur", "aide_outil")["a_demander"])
    r = lancer(g, "relecteur", "aide_outil", nom="lire_fichier")
    assert not r["dans_ta_liste"] and "demander_outil" in r["info"]
    assert "Noms proches : lire_fichier" in lancer(g, "relecteur", "aide_outil", nom="lire_fichiers")["erreur"]


def test_demander_outil_carte_puis_accorde_dans_cette_conversation(g):
    installer_modele(g.cfg.donnees, "relecteur")
    carte(g, "relecteur", familles=["relecture"])
    r = lancer(g, "relecteur", "lire_fichier", chemin="x")
    assert "demander_outil" in r["erreur"] and "rien n'a été fait" in r["erreur"]
    r = lancer(g, "relecteur", "demander_outil", nom="lire_fichier", pourquoi="relire le livrable")
    n = int(r["en_attente_validation"][2:])
    # Une seconde demande ne pose pas de deuxième carte ; un outil déjà là ou inconnu non plus.
    assert lancer(g, "relecteur", "demander_outil", nom="lire_fichier", pourquoi="x")["en_attente_validation"] == f"V-{n}"
    assert "déjà" in lancer(g, "relecteur", "demander_outil", nom="carnet", pourquoi="x")["info"]
    assert "inconnu" in lancer(g, "relecteur", "demander_outil", nom="voler", pourquoi="x")["erreur"]
    assert "Permissions" in lancer(g, "relecteur", "demander_outil", nom="mail_envoyer", pourquoi="x")["erreur"]
    assert len(g.validations.en_attente()) == 1
    import pytest
    with pytest.raises(ValueError, match="carte par carte"):
        g.decider(n, "toujours")
    assert "lire_fichier" not in noms(g, "relecteur", "prive:relecteur")
    g.decider(n, "confirmer")
    assert "lire_fichier" in noms(g, "relecteur", "prive:relecteur")
    assert "lire_fichier" not in noms(g, "relecteur", "salon:ailleurs")      # seulement dans cette conversation
    assert "lire_fichier" not in noms(g, "relecteur")


# --- 5.2 choix outil par outil par le Forgeron ------------------------------------------

FICHE = """---
id: archiviste
nom: Archiviste
version: 1
langue: fr
reglage: courant
avatar: {forme: ronde, couleur: "#123456", accessoires: []}
---

# Qui tu es
Tu es **Archiviste**, tu ranges les notes de l'utilisateur dans le dossier partagé, proprement et sans rien perdre.

# Ta méthode
1. lister_fichiers, puis lire_fichier.
2. ecrire_fichier pour la note rangée.

# Tes règles
- Tu ne supprimes jamais un fichier (supprimer_fichier est interdit sans l'utilisateur).
"""
CARTE = "id: archiviste\nnom: Archiviste\nspecialite: rangement\ndisponibilite: active\n"
TESTS = [{"nom": "ranger", "message": "Range mes notes", "attendu": "liste puis range"}]


def test_forgeron_choisit_outil_par_outil_teste_au_banc_puis_valide_par_utilisateur(g, faux):
    from conftest import appel  # noqa: F401
    installer_modele(g.cfg.donnees, "forgeron")
    forge = lambda nom, **a: lancer(g, "forgeron", nom, **a)  # noqa: E731
    possibles = forge("forge_lire", agent="archiviste")["acces_possibles"]
    assert "supprimer_fichier" in possibles["outils_par_famille"]["fichiers"] and "carnet" in possibles["socle"]
    base = dict(agent="archiviste", fiche=FICHE, carte=CARTE, tests=TESTS)
    # Garde-fous : raison obligatoire, socle et outils cités par la méthode protégés, outils inconnus refusés.
    assert "raison" in forge("forge_brouillon", **base, acces={"familles": ["fichiers"],
                                                                "outils": {"retirer": ["supprimer_fichier"]}})["erreur"]
    assert "socle" in forge("forge_brouillon", **base, acces={"familles": ["fichiers"],
                                                               "outils": {"retirer": {"carnet": "inutile"}}})["erreur"]
    assert "méthode" in forge("forge_brouillon", **base, acces={"familles": ["fichiers"],
                                                                 "outils": {"retirer": {"lire_fichier": "x"}}})["erreur"]
    assert "n'existe pas" in forge("forge_brouillon", **base, acces={"outils": {"ajouter": {"voler": "x"}}})["erreur"]
    assert "déjà" in forge("forge_brouillon", **base, acces={"familles": ["fichiers"],
                                                              "outils": {"ajouter": {"lire_fichier": "x"}}})["erreur"]
    acces = {"familles": ["fichiers"], "outils": {"retirer": {"supprimer_fichier": "il ne supprime jamais rien"},
                                                    "ajouter": {"pieces_imprimees": "range aussi le journal des impressions"}}}
    r = forge("forge_brouillon", **base, acces=acces)
    assert r["liste_outils"]["retires"] == {"supprimer_fichier": "il ne supprime jamais rien"}
    assert "pieces_imprimees" in r["liste_outils"]["ajoutes"] and "lister_fichiers" in r["liste_outils"]["autres"]
    # Pas de carte tant que les tests n'ont pas tous réussi avec exactement cette liste.
    assert "forge_tester" in forge("forge_installer", agent="archiviste", resume="x")["erreur"]
    vus = []
    faux.repondre = lambda msgs, o: (vus.append([x["function"]["name"] for x in o or []])
                                     or {"role": "assistant", "content": "Je range."})
    faux.json_reponses = [{"reussi": False, "raison": "rien rangé"}]
    assert forge("forge_tester", agent="archiviste")["score"] == "0/1"
    assert "0/1" in forge("forge_installer", agent="archiviste", resume="x")["erreur"]
    faux.json_reponses = [{"reussi": True, "raison": "rangé"}]
    assert forge("forge_tester", agent="archiviste")["score"] == "1/1"
    assert vus and "supprimer_fichier" not in vus[-1] and "pieces_imprimees" in vus[-1] and "carnet" in vus[-1]
    # La carte montre la liste outil par outil, avec les raisons ; rien ne change avant la validation de l'utilisateur.
    v = forge("forge_installer", agent="archiviste", resume="nouvel agent")
    assert "en_attente_validation" in v, v
    n = int(v["en_attente_validation"][2:])
    resume = g.base.un("SELECT resume FROM validations WHERE id=?", (n,))["resume"]
    assert "outils retirés : supprimer_fichier (il ne supprime jamais rien)" in resume
    assert g.outils.forgeron.comparer("archiviste")["outils"]["nombre"] == len(vus[-1])
    g.decider(n, "confirmer")
    assert noms(g, "archiviste") == vus[-1]
    c = yaml.safe_load((g.cfg.donnees / "agents" / "archiviste" / "carte.yaml").read_text(encoding="utf-8"))
    assert c["outils_retires"] == {"supprimer_fichier": "il ne supprime jamais rien"}
    # L'outil retiré répond clairement.
    assert "demander_outil" in lancer(g, "archiviste", "supprimer_fichier", chemin="a")["erreur"]


def test_outils_cites_par_la_methode():
    from guilde.outils import outils_cites
    fiche = "# Qui tu es\nlister_fichiers\n# Ta méthode\n1. forge3d_trancher puis analyser.\n# Tes règles\n- ecrire_fichier"
    assert outils_cites(fiche, ["lister_fichiers", "forge3d_trancher", "forge3d_analyser", "ecrire_fichier",
                                "forge3d_orienter"]) == {"forge3d_trancher", "forge3d_analyser"}
    assert outils_cites("pas de méthode : lister_fichiers", ["lister_fichiers"]) == {"lister_fichiers"}


# --- 5.3 jamais bloqué : demander_outil, ajout au tour suivant seulement ------------------

def test_outil_accorde_en_plein_tour_n_arrive_qu_au_tour_suivant(g, faux):
    from conftest import appel
    carte(g, "majordome", familles=[])
    listes, etape = [], [0]

    def script(msgs, o):
        listes.append([x["function"]["name"] for x in o or []])
        etape[0] += 1
        if etape[0] == 1:
            c = appel("demander_outil")
            c["function"]["arguments"] = json.dumps({"nom": "lire_fichier", "pourquoi": "lire la liste de courses"})
            return {"role": "assistant", "content": "", "tool_calls": [c]}
        if etape[0] == 2:
            v = g.validations.en_attente()[0]
            g.decider(v["id"], "confirmer")              # L'utilisateur accorde pendant que l'agent travaille encore
            return {"role": "assistant", "content": "", "tool_calls": [appel("carnet", action="lire")]}
        return {"role": "assistant", "content": "J'attends l'outil."}
    faux.repondre = script
    g.moteur.traiter_message("majordome", "Lis ma liste de courses", 1)
    assert len(listes) == 3 and listes[0] == listes[1] == listes[2]       # même liste du début à la fin du tour
    assert "lire_fichier" not in listes[0]
    g.moteur.traiter_message("majordome", "Alors ?", 2)
    assert "lire_fichier" in listes[-1]
    assert listes[-1][:len(listes[0])] == listes[0]          # ajouté à la fin : le début de la liste ne bouge pas


def test_outil_demande_plusieurs_fois_propose_pour_de_bon(g):
    carte(g, "majordome", familles=[])
    r = lancer(g, "majordome", "demander_outil", nom="lire_fichier", pourquoi="liste de courses")
    g.decider(int(r["en_attente_validation"][2:]), "confirmer")
    salon = g.fils.creer_salon("cuisine", ["majordome"]).id
    assert "lire_fichier" not in noms(g, "majordome", salon)
    r = lancer(g, "majordome", "demander_outil", fil=salon, nom="lire_fichier", pourquoi="recettes")
    n = int(r["en_attente_validation"][2:])
    assert "pour de bon (déjà accordé 1 fois)" in g.base.un("SELECT resume FROM validations WHERE id=?", (n,))["resume"]
    g.decider(n, "confirmer")
    assert "lire_fichier" in noms(g, "majordome")                     # partout, dans toutes ses conversations
    c = yaml.safe_load((g.cfg.donnees / "agents" / "majordome" / "carte.yaml").read_text(encoding="utf-8"))
    assert "demandé 2 fois" in c["outils_ajoutes"]["lire_fichier"]


def test_outil_d_application_pas_dans_la_liste(g, monkeypatch):
    """Un outil de Forge qui n'est pas dans la liste : réponse claire, utiliser_outil reste possible tout de suite."""
    (g.cfg.donnees / "outils-mcp.yaml").write_text("forge:\n  url: http://127.0.0.1:9/mcp/\n  agents: [majordome]\n"
                                                   "  prefixe: forge3d\n  natifs: [trancher]\n")
    liste = [{"name": "trancher", "description": "Tranche la pièce.", "inputSchema": {"type": "object", "properties": {}}},
             {"name": "lister_canvas", "description": "Liste les bobines du CANVAS. Long mode d'emploi.",
              "inputSchema": {"type": "object", "properties": {}}}]
    monkeypatch.setattr(g.outils.mcp, "_lire_liste", lambda nom, c: liste)
    assert "forge3d_trancher" in noms(g, "majordome") and "forge3d_lister_canvas" not in noms(g, "majordome")
    r = lancer(g, "majordome", "forge3d_lister_canvas")
    assert "demander_outil" in r["erreur"] and 'utiliser_outil(serveur="forge", outil="lister_canvas"' in r["erreur"]
    assert "forge3d_lister_canvas" in {x["outil"] for x in lancer(g, "majordome", "aide_outil", recherche="bobines")["a_demander"]}
    assert lancer(g, "majordome", "aide_outil", nom="lister_canvas")["description"].endswith("Long mode d'emploi.")


# --- 5.4 résumé visible, explication à la demande -------------------------------------------

def test_resume_visible_et_explication_au_premier_appel_en_erreur(g):
    from guilde.outils import DEFINITIONS, RESUMES
    defs = {d["function"]["name"]: d for d in g.outils.definitions_pour("majordome")}
    d = defs["deleguer"]["function"]
    assert d["description"] == RESUMES["deleguer"] and len(d["description"]) <= 100
    assert d["parameters"]["properties"]["importance"]["enum"] == ["normale", "haute"]      # valeurs permises gardées
    assert d["parameters"]["required"] == ["agent", "titre", "demande"]
    assert "required" not in defs["tableau"]["function"]["parameters"]
    complet = len(json.dumps([x for x in DEFINITIONS if x["function"]["name"] in defs], ensure_ascii=False))
    assert len(json.dumps(list(defs.values()), ensure_ascii=False)) < complet * 0.85
    # Le mode d'emploi complet reste à la demande…
    assert "jamais la méthode" not in d["description"]
    assert "numéro rendu par deleguer" in lancer(g, "majordome", "aide_outil", nom="deleguer")["parametres"]["apres"]["description"]
    # … et arrive tout seul au premier appel en erreur d'un outil dans le tour, une fois seulement.
    c = ctx(g, "majordome")
    r1 = json.loads(g.outils.executer("passer_la_main", json.dumps({"fait": "x", "prochain": "demandeur"}), c))
    r2 = json.loads(g.outils.executer("passer_la_main", json.dumps({"fait": "x", "prochain": "demandeur"}), c))
    assert "passation complète" in r1["aide"] and "aide" not in r2
    assert "aide" not in json.loads(g.outils.executer("carnet", json.dumps({"action": "lire"}), c))     # pas d'erreur


# --- 5.5 révision à la consolidation ---------------------------------------------------------

def test_revision_de_nuit_propose_jamais_ne_change_seule(g):
    from datetime import datetime, timedelta
    from guilde.fichiers import maintenant
    from guilde.revision import reviser_outils

    def audit(outil, jours, arguments="{}"):
        d = (datetime.fromisoformat(maintenant()) - timedelta(days=jours)).isoformat(timespec="seconds")
        g.base.x("INSERT INTO audit(agent, fil, outil, arguments, resultat, cree_le) VALUES(?,?,?,?,?,?)",
                 ("majordome", "prive:majordome", outil, arguments, "{}", d))

    avant = noms(g, "majordome")
    assert reviser_outils(g.moteur) == {"cartes_outils": 0}            # pas un mois d'historique : rien à juger
    audit("carnet", 40)
    audit("lister_fichiers", 3)
    for _ in range(2):
        audit("demander_outil", 2, json.dumps({"nom": "mail_lire", "pourquoi": "lire un mail"}))   # pas d'accès : non
        audit("demander_outil", 1, json.dumps({"nom": "ecrire_fichier", "pourquoi": "écrire la liste"}))
    carte(g, "majordome", outils_retires={"ecrire_fichier": "essai"})
    avant = noms(g, "majordome")
    assert reviser_outils(g.moteur) == {"cartes_outils": 1}
    v = next(x for x in g.validations.en_attente() if x["outil"] == "reviser_outils")
    a = json.loads(v["arguments"])
    assert "lire_fichier" in a["retirer"] and "oublier_souvenir" in a["retirer"]
    assert not {"lister_fichiers", "carnet", "deleguer", "demander_outil"} & set(a["retirer"])      # utilisé, socle
    assert "mail_lire" not in a["ajouter"] and "demandé 2 fois" in a["ajouter"]["ecrire_fichier"]
    assert noms(g, "majordome") == avant                 # rien ne change sans l'utilisateur
    assert reviser_outils(g.moteur) == {"cartes_outils": 0}            # pas de doublon tant qu'elle attend
    import pytest
    with pytest.raises(ValueError):
        g.decider(v["id"], "toujours")
    file_avant = g.base.un("SELECT COUNT(*) AS n FROM file")["n"]
    g.decider(v["id"], "refuser")
    assert g.base.un("SELECT COUNT(*) AS n FROM file")["n"] == file_avant       # l'agent n'est pas réveillé
    assert reviser_outils(g.moteur) == {"cartes_outils": 0}            # refusée : ne revient pas avant 90 jours
    # Une carte confirmée s'applique au tour suivant ; le socle ne bouge jamais.
    n = g.validations.demander("majordome", "prive:majordome", "reviser_outils",
                               json.dumps({"retirer": {"lire_fichier": "jamais utilisé", "carnet": "x"}}), "révision")
    g.decider(n, "confirmer")
    assert "lire_fichier" not in noms(g, "majordome") and "carnet" in noms(g, "majordome")
    assert "erreur" in lancer(g, "majordome", "reviser_outils", retirer={"carnet": "x"})     # jamais par un agent


def test_commande_proposer_garde_les_garde_fous(g, capsys):
    from guilde.cli import main
    installer_modele(g.cfg.donnees, "forgeron")
    g.outils.forgeron.brouillon("majordome", acces={"outils": {"retirer": {"oublier_souvenir": "rare"}}})
    assert main(["--donnees", str(g.cfg.donnees), "forgeron", "majordome", "proposer"]) == 1
    assert "forge_tester" in capsys.readouterr().out
    assert main(["--donnees", str(g.cfg.donnees), "forgeron", "majordome"]) == 0
    assert "Liste d'outils proposée" in capsys.readouterr().out


def test_agent_existant_aucune_regression_suffit(g, faux):
    installer_modele(g.cfg.donnees, "forgeron")
    f = g.outils.forgeron
    f.brouillon("majordome", tests=[{"nom": f"c{i}", "message": "x", "attendu": "y"} for i in range(3)],
                acces={"outils": {"retirer": {"oublier_souvenir": "rare"}}})
    faux.json_reponses = [{"reussi": True, "raison": ""}, {"reussi": False, "raison": ""}, {"reussi": True, "raison": ""}]
    f.tester("majordome", "en_service")                                   # avant : 2/3
    faux.json_reponses = [{"reussi": False, "raison": ""}] * 2 + [{"reussi": True, "raison": ""}]
    f.tester("majordome")                                                 # après : 1/3 → régression
    assert "il en faut 2, comme la fiche en service" in lancer(g, "forgeron", "forge_installer", agent="majordome",
                                                               resume="x")["erreur"]
    faux.json_reponses = [{"reussi": True, "raison": ""}] * 2 + [{"reussi": False, "raison": ""}]
    f.tester("majordome")                                                 # après : 2/3 → pas de régression
    assert "en_attente_validation" in lancer(g, "forgeron", "forge_installer", agent="majordome", resume="x")
