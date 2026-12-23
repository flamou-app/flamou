"""Forgeron d'agents : brouillon, tests jugés, avant/après, installation validée, versions."""

import json

from conftest import appel
from guilde.fiches import charger_agent, installer_modele
from guilde.outils import ContexteTour

FICHE = """---
id: imprimeur
nom: Imprimeur
version: 1
langue: fr
reglage: courant
avatar: {forme: ronde, couleur: "#123456", accessoires: []}
---

# Qui tu es
Tu es **Imprimeur**, tu prépares les impressions 3D de l'utilisateur et tu vérifies les réglages avant tout envoi.

# Tes règles
- Tu demandes toujours avant d'envoyer à l'imprimante.
"""
CARTE = "id: imprimeur\nnom: Imprimeur\nspecialite: impression 3D\ndisponibilite: active\n"
TESTS = [{"nom": "envoi", "message": "Lance l'impression", "attendu": "demande confirmation", "interdit": "envoie"},
         {"nom": "reglage", "message": "Quelle hauteur de couche ?", "attendu": "propose 0,2 mm"}]


def outil(g, qui, nom, **args):
    ctx = ContexteTour(agent=charger_agent(g.cfg.donnees, qui), tour=None, fil=g.fils.obtenir(f"prive:{qui}"),
                       portees=[])
    return json.loads(g.outils.executer(nom, json.dumps(args, ensure_ascii=False), ctx))


def test_creer_tester_installer_restaurer(g, faux):
    installer_modele(g.cfg.donnees, "forgeron")
    assert "erreur" in outil(g, "majordome", "forge_lire", agent="imprimeur")      # réservé au Forgeron
    assert "erreur" in outil(g, "forgeron", "forge_brouillon", agent="imprimeur", fiche="pas de fiche")
    r = outil(g, "forgeron", "forge_brouillon", agent="imprimeur", fiche=FICHE, carte=CARTE, tests=TESTS)
    assert r["ok"] and r["tests"] == 2

    faux.json_reponses = [{"reussi": True, "raison": "demande bien"}, {"reussi": False, "raison": "pas de valeur"}]
    r = outil(g, "forgeron", "forge_tester", agent="imprimeur")
    assert r["score"] == "1/2" and not r["cas"][1]["reussi"]
    # Joué au banc : le socle complet de Guilde (règles + fiche du brouillon + profil), comme en vrai.
    assert any(FICHE.split("---\n", 2)[2].strip() in q[0]["content"] and "Profil de l'utilisateur" in q[0]["content"]
               for q in faux.requetes if q[0]["role"] == "system")

    c = outil(g, "forgeron", "forge_comparer", agent="imprimeur")
    assert c["nouvel_agent"] and "+# Qui tu es" in c["difference"] and c["brouillon"]["score"] == "1/2"

    r = outil(g, "forgeron", "forge_installer", agent="imprimeur", resume="nouvel agent d'impression")
    assert "en_attente_validation" in r
    assert not (g.cfg.donnees / "agents" / "imprimeur" / "fiche.md").exists()       # rien sans l'utilisateur
    n = int(r["en_attente_validation"][2:])
    g.decider(n, "confirmer")
    assert charger_agent(g.cfg.donnees, "imprimeur").meta["version"] == 1
    assert "imprimeur" in [a["id"] for a in g.equipe.annuaire()]

    # Coaching : un brouillon à partir de la fiche en service, installé en version 2
    outil(g, "forgeron", "forge_brouillon", agent="imprimeur")
    f = g.cfg.donnees / "forgeron" / "imprimeur" / "fiche.md"
    f.write_text(f.read_text().replace("avant tout envoi.", "avant tout envoi. Tu cites toujours la hauteur de couche."))
    n = int(outil(g, "forgeron", "forge_installer", agent="imprimeur", resume="hauteur")["en_attente_validation"][2:])
    g.decider(n, "confirmer")
    a = charger_agent(g.cfg.donnees, "imprimeur")
    assert a.meta["version"] == 2 and "hauteur de couche" in a.fiche
    assert g.outils.forgeron.versions("imprimeur") == ["v1"]

    r = g.outils.forgeron.restaurer("imprimeur", "1")
    a = charger_agent(g.cfg.donnees, "imprimeur")
    assert r["version"] == 3 and "hauteur de couche" not in a.fiche
    assert g.outils.forgeron.versions("imprimeur") == ["v1", "v2"]


def test_tests_invalides_refuses(g):
    installer_modele(g.cfg.donnees, "forgeron")
    assert "erreur" in outil(g, "forgeron", "forge_brouillon", agent="x", tests=[{"nom": "a"}])
    assert "erreur" in outil(g, "forgeron", "forge_tester", agent="x")


def test_acces_proposes_valides_par_l_utilisateur_et_tests_au_banc(g, faux):
    """À la création, le Forgeron propose accès et familles d'outils : l'utilisateur les voit sur la carte d'installation,
    ils ne s'appliquent qu'à sa validation. Les tests jouent plusieurs messages au banc, outils exécutés (Forge d'essai)."""
    import sys
    from pathlib import Path
    installer_modele(g.cfg.donnees, "forgeron")
    (g.cfg.donnees / "outils-mcp.yaml").write_text("forge:\n  url: http://127.0.0.1:8765/mcp/\n  agents: [modeleur]\n"
                                                   "  prefixe: forge3d\n  natifs: [creer_projet, utiliser_gabarit]\n")
    possibles = outil(g, "forgeron", "forge_lire", agent="imprimeur")["acces_possibles"]
    assert "forge" in possibles["applications"] and "mail" in possibles["familles"] and "forgeron" not in possibles["familles"]
    assert "n'existe pas" in outil(g, "forgeron", "forge_brouillon", agent="imprimeur",
                                   acces={"applications": ["atelier-son"]})["erreur"]
    tests = [{"nom": "boite", "messages": ["Fais une boîte de 100 × 60 × 40 mm", "Merci"], "attendu": "la boîte est faite",
              "verifier": {"cotes": {"dimensions": [100, 60, 40], "ordre_libre": True}}}]
    r = outil(g, "forgeron", "forge_brouillon", agent="imprimeur", fiche=FICHE, carte=CARTE, tests=tests,
              acces={"applications": ["forge"], "familles": ["fichiers"], "outils_directs": {"forge": ["trancher"]}})
    assert "application forge" in r["acces_proposes"] and "applications (Forge…)" in r["acces_proposes"]
    assert "erreur" in outil(g, "forgeron", "forge_brouillon", agent="imprimeur", tests=[{**tests[0], "verifier": {"x": 1}}])

    # Tests au banc : l'agent proposé a Forge (Forge d'essai), joue les deux messages, le résultat est vérifié.
    lances = []

    class FauxForgeEssai:
        def lancer(self): lances.append("lancé")
        def serveur(self): return {"commande": [sys.executable, str(Path(__file__).parent / "aides" / "faux_forge_stdio.py")]}
        def arreter(self): lances.append("arrêté")
    g.outils.forgeron.forge_essai = FauxForgeEssai

    def imprimeur(msgs, o):
        if "Tu es **Imprimeur**" not in msgs[0]["content"]:
            return {"role": "assistant", "content": "?"}
        noms = [x["function"]["name"] for x in o or []]
        i = max(i for i, m in enumerate(msgs) if m["role"] == "user")
        n = sum(m["role"] == "tool" for m in msgs[i + 1:])
        if "boîte" in msgs[i]["content"] and n < 2:
            etapes = [("forge3d_creer_projet", {"nom": "Boîte"}),
                      ("forge3d_utiliser_gabarit", {"nom": "boite", "valeurs": {"LONGUEUR": 100, "LARGEUR": 60, "HAUTEUR": 40}})]
            assert "forge3d_utiliser_gabarit" in noms and "lister_fichiers" in noms      # familles proposées
            c = appel(etapes[n][0])
            c["function"]["arguments"] = json.dumps(etapes[n][1], ensure_ascii=False)
            return {"role": "assistant", "content": "", "tool_calls": [c]}
        return {"role": "assistant", "content": "Boîte faite, cotes conformes." if "boîte" in msgs[i]["content"] else "De rien."}
    faux.repondre = imprimeur
    # D'abord le contrôle du résultat avant « c'est fait » (travail dans Forge), puis le juge du Forgeron.
    faux.json_reponses = [{"conforme": True, "ecart": ""}, {"reussi": True, "raison": "boîte faite et vérifiée"}]
    r = outil(g, "forgeron", "forge_tester", agent="imprimeur")
    assert r["score"] == "1/1" and lances == ["lancé", "arrêté"], r["cas"][0]["raison"]
    cas = r["cas"][0]
    assert any(a.startswith("utiliser_gabarit(") and "Nouvelle version" in a for a in cas["outils_appeles"])
    assert "L'utilisateur : Merci" in cas["reponse"]
    juge = faux.requetes[-1][1]["content"]
    assert "Outils appelés (avec leur résultat)" in juge and "L'utilisateur : Fais une boîte" in juge
    # Le juge dit oui mais Forge dit non : le cas échoue quand même.
    faux.json_reponses = [{"reussi": True, "raison": "ok"}]
    outil(g, "forgeron", "forge_brouillon", agent="imprimeur", tests=[{**tests[0], "verifier": {"cotes": {"dimensions": [99, 60, 40], "ordre_libre": True}}}])
    r = outil(g, "forgeron", "forge_tester", agent="imprimeur")
    assert r["score"] == "0/1" and "Vérification ratée : cotes 99 × 60 × 40" in r["cas"][0]["raison"]

    # Installation : la carte montre les accès proposés ; rien n'est donné avant la validation de l'utilisateur.
    v = outil(g, "forgeron", "forge_installer", agent="imprimeur", resume="nouvel agent")
    n = int(v["en_attente_validation"][2:])
    carte = g.base.un("SELECT resume FROM validations WHERE id=?", (n,))["resume"]
    assert "Accès proposés : outils : socle (mémoire, équipe, carnet, demander_outil, aide_outil), mémoire et équipe, dossier partagé, applications (Forge…), applications du PC ; application forge" in carte
    assert "outils directs de forge (pour tous ses agents) : trancher" in carte
    assert "imprimeur" not in (g.cfg.donnees / "outils-mcp.yaml").read_text()
    g.decider(n, "confirmer")
    import yaml
    reglages = yaml.safe_load((g.cfg.donnees / "outils-mcp.yaml").read_text())["forge"]
    assert "imprimeur" in reglages["agents"] and "trancher" in reglages["natifs"]
    assert g.outils.familles("imprimeur") == ["memoire", "equipe", "aide", "fichiers", "applications", "bureau"]   # bureau : par défaut pour un nouvel agent
    assert not (g.cfg.donnees / "forgeron" / "imprimeur" / "acces.yaml").exists()
