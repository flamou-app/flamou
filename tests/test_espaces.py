"""Espace de projet : le Forgeron prépare le bureau commun d'une équipe d'agents ; une seule carte installe tout."""
import json

from guilde.fiches import installer_modele
from guilde.outils import ContexteTour

FICHE = """---
id: {id}
nom: {nom}
version: 1
langue: fr
reglage: courant
---
# Qui tu es
{nom}, de l'équipe Tablea : tu travailles dans ton dossier de l'espace du projet, tu notes chaque décision
et tu fais vérifier tes livrables avant qu'ils servent.
# Ta méthode
1. Lis ton contrat.
"""
DOMAINES = [
    {"dossier": "site-web", "agent": "dev_web", "role": "le site vitrine de Tablea", "produit": ["specs/"],
     "lit": ["_shared/marque-et-voix.md"], "verifie_par": "cyber"},
    {"dossier": "securite", "agent": "cyber", "role": "les audits de sécurité", "lit": ["site-web/specs/"],
     "produit": ["audits/"]},
]


def ctx(g, agent):
    f = g.fils.obtenir(f"prive:{agent}")
    return ContexteTour(agent=g.moteur.agent(agent), tour=None, fil=f, portees=g.fils.portees(f, agent))


def forge(g, outil, **args):
    return json.loads(g.outils.executer(outil, json.dumps(args, ensure_ascii=False), ctx(g, "forgeron")))


def brouillons(g):
    for a, nom in (("dev_web", "Dev Web"), ("cyber", "Cyber")):
        g.outils.forgeron.brouillon(a, FICHE.format(id=a, nom=nom),
                                    f"id: {a}\nnom: {nom}\nspecialite: {nom}\nfamilles: [code]\n")


def test_espace_prepare_puis_une_seule_carte(g):
    installer_modele(g.cfg.donnees, "forgeron")
    r = forge(g, "forge_espace", projet="tablea", nom="Tablea AI", description="Agents vocaux pour restaurants.",
              entreprise="Un standard téléphonique IA pour restaurants.", domaines=DOMAINES)
    assert r["ok"] and "site-web/CONTEXT.md" in r["apercu"] and "forge_installer" in r["a_faire"]
    assert not (g.cfg.donnees / "projets" / "tablea" / "partage").exists()      # rien avant la carte
    assert "sans brouillon" in forge(g, "forge_installer", projet="tablea", resume="x")["erreur"]
    brouillons(g)
    v = forge(g, "forge_installer", projet="tablea", resume="Équipe Tablea.")
    assert v["en_attente_validation"].startswith("V-")
    n = int(v["en_attente_validation"][2:])
    resume = g.base.un("SELECT resume FROM validations WHERE id=?", (n,))["resume"]
    assert "espace du projet Tablea AI" in resume and "dev_web" in resume and "cyber" in resume
    assert len(g.validations.en_attente()) == 1                                     # une seule carte
    c = g.outils.carte_equipe("tablea", "Équipe")                                # ce qu'elle montre, agent par agent
    assert [(a["nom"], a["nouveau"], a["verifie_par"]) for a in c["agents"]] == [("Dev Web", True, "Cyber"), ("Cyber", True, "L'utilisateur")]
    assert "Lis ton contrat" in c["agents"][0]["fiche"] and c["agents"][0]["tests"] == ""
    g.decider(n, "confirmer")
    racine = g.cfg.donnees / "projets" / "tablea" / "partage"
    agents_md = (racine / "AGENTS.md").read_text(encoding="utf-8")
    assert "| `site-web/` | Dev Web (@dev_web) | le site vitrine de Tablea | Cyber |" in agents_md
    contrat = (racine / "site-web" / "CONTEXT.md").read_text(encoding="utf-8")
    assert "`_shared/marque-et-voix.md`" in contrat and "`site-web/specs/`" in contrat and "Cyber (@cyber)" in contrat
    assert "standard téléphonique" in (racine / "_shared" / "entreprise.md").read_text(encoding="utf-8")
    assert (racine / "securite" / "audits").is_dir() and (racine / "_shared" / "decisions.md").exists()
    # Les agents sont installés, dans le salon du projet, avec les outils du dossier partagé.
    salon = g.fils.obtenir("salon:tablea")
    assert salon.projet == "tablea" and set(salon.membres) == {"dev_web", "cyber"}
    assert "fichiers" in g.outils.familles("dev_web")
    # Chaque agent entre par son contrat, dans les fils du projet.
    debut = g.moteur.requete(g.moteur.agent("dev_web"), salon)[1]["content"]
    assert "AGENTS.md" in debut and "site-web/CONTEXT.md" in debut
    prive = g.moteur.requete(g.moteur.agent("cyber"), g.fils.obtenir("prive:cyber"))[1]["content"]
    assert "salon tablea" in prive


def test_agent_ajoute_plus_tard_et_rien_n_est_ecrase(g):
    installer_modele(g.cfg.donnees, "forgeron")
    forge(g, "forge_espace", projet="tablea", nom="Tablea AI", domaines=DOMAINES)
    brouillons(g)
    g.decider(int(forge(g, "forge_installer", projet="tablea", resume="x")["en_attente_validation"][2:]), "confirmer")
    racine = g.cfg.donnees / "projets" / "tablea" / "partage"
    (racine / "site-web" / "CONTEXT.md").write_text("# site-web — contrat retouché par l'utilisateur\n", encoding="utf-8")
    forge(g, "forge_espace", projet="tablea",
          domaines=[{"dossier": "support", "agent": "support", "role": "répondre aux mails clients",
                     "verifie_par": "utilisateur"}])
    g.outils.forgeron.brouillon("support", FICHE.format(id="support", nom="Support"),
                                "id: support\nnom: Support\nspecialite: support\n")
    g.decider(int(forge(g, "forge_installer", projet="tablea", resume="y")["en_attente_validation"][2:]), "confirmer")
    agents_md = (racine / "AGENTS.md").read_text(encoding="utf-8")
    assert "`support/`" in agents_md and "`site-web/`" in agents_md                # l'espace grandit
    assert "retouché par l'utilisateur" in (racine / "site-web" / "CONTEXT.md").read_text(encoding="utf-8")
    assert "L'utilisateur valide" in (racine / "support" / "CONTEXT.md").read_text(encoding="utf-8")
    assert "support" in g.fils.obtenir("salon:tablea").membres


def test_espace_verifie(g):
    installer_modele(g.cfg.donnees, "forgeron")
    mauvais = [{"dossier": "a", "agent": "x", "role": "r", "verifie_par": "inconnu"}]
    assert "verifie_par" in forge(g, "forge_espace", projet="p", domaines=mauvais)["erreur"]
    assert ".." in forge(g, "forge_espace", projet="p", domaines=[{"dossier": "a", "agent": "x", "role": "r",
                                                                  "lit": ["../secret"]}])["erreur"]
    assert "Forgeron" in json.loads(g.outils.executer(
        "forge_espace", json.dumps({"projet": "p", "domaines": DOMAINES}), ctx(g, "majordome")))["erreur"]


def test_utilisateur_met_un_agent_dans_un_espace_par_permissions(g):
    from guilde import permissions
    installer_modele(g.cfg.donnees, "forgeron")
    forge(g, "forge_espace", projet="tablea", nom="Tablea AI", domaines=DOMAINES)
    brouillons(g)
    g.decider(int(forge(g, "forge_installer", projet="tablea", resume="x")["en_attente_validation"][2:]), "confirmer")
    ligne = next(a for a in permissions.tableau(g)["agents"] if a["id"] == "majordome")["acces"]["espace"]
    assert ligne == [{"nom": "tablea", "libelle": "Tablea AI", "acces": False}]
    permissions.regler(g, "majordome", "espace", "tablea", True)
    racine = g.cfg.donnees / "projets" / "tablea" / "partage"
    assert "@majordome" in (racine / "AGENTS.md").read_text(encoding="utf-8")
    assert (racine / "majordome" / "CONTEXT.md").exists()
    assert "majordome" in g.fils.obtenir("salon:tablea").membres
    assert "fichiers" in g.outils.familles("majordome")
    permissions.regler(g, "majordome", "espace", "tablea", False)
    assert "@majordome" not in (racine / "AGENTS.md").read_text(encoding="utf-8")
    assert (racine / "majordome" / "CONTEXT.md").exists()                 # ses fichiers restent
    permissions.regler(g, "cyber", "espace", "tablea", False)
    assert "| L'utilisateur |" in (racine / "AGENTS.md").read_text(encoding="utf-8")   # le site est vérifié par l'utilisateur


def test_nouvel_agent_rejoint_un_espace_existant(g):
    installer_modele(g.cfg.donnees, "forgeron")
    forge(g, "forge_espace", projet="tablea", nom="Tablea AI", domaines=DOMAINES)
    brouillons(g)
    g.decider(int(forge(g, "forge_installer", projet="tablea", resume="x")["en_attente_validation"][2:]), "confirmer")
    # Un nouvel agent sans espace : le Forgeron est prévenu qu'un espace existe.
    r = forge(g, "forge_brouillon", agent="commercial", fiche=FICHE.format(id="commercial", nom="Commercial"),
              carte="id: commercial\nnom: Commercial\nspecialite: prospecter des restaurants\n")
    assert "tablea" in r["espace_commun"] and "acces.espaces" in r["espace_commun"]
    assert "tablea" in forge(g, "forge_lire", agent="commercial")["acces_possibles"]["espaces"]
    # Confusion avec les dépôts de code : l'erreur remet sur la bonne voie.
    e = forge(g, "forge_brouillon", agent="commercial", acces={"projets": ["tablea"]})["erreur"]
    assert "acces.espaces" in e and "dépôts de code" in e
    r = forge(g, "forge_brouillon", agent="commercial", acces={"espaces": ["tablea"]})
    assert "espace_commun" not in r and "espace du projet tablea" in r["acces_proposes"]
    v = forge(g, "forge_installer", agent="commercial", resume="Commercial pour Tablea.")
    assert "espace du projet tablea" in g.base.un("SELECT resume FROM validations WHERE id=?",
                                                     (int(v["en_attente_validation"][2:]),))["resume"]
    g.decider(int(v["en_attente_validation"][2:]), "confirmer")
    racine = g.cfg.donnees / "projets" / "tablea" / "partage"
    assert "| `commercial/` | Commercial (@commercial) | prospecter des restaurants | L'utilisateur |" in \
        (racine / "AGENTS.md").read_text(encoding="utf-8")
    assert (racine / "commercial" / "CONTEXT.md").exists()
    assert "commercial" in g.fils.obtenir("salon:tablea").membres
    assert "fichiers" in g.outils.familles("commercial")


def test_verifier_mal_forme_explique_le_format(g):
    installer_modele(g.cfg.donnees, "forgeron")
    e = forge(g, "forge_brouillon", agent="x", tests=[{"nom": "a", "message": "m", "attendu": "r",
                                                       "verifier": {"contient": "prompt"}}])["erreur"]
    assert "contient" in e and "reponse (motif" in e and "enlève verifier" in e


def test_espace_en_preparation_garde_ses_domaines(g):
    installer_modele(g.cfg.donnees, "forgeron")
    forge(g, "forge_espace", projet="tablea", nom="Tablea AI", domaines=[DOMAINES[0] | {"verifie_par": "utilisateur"}])
    r = forge(g, "forge_brouillon", agent="cyber", fiche=FICHE.format(id="cyber", nom="Cyber"),
              carte="id: cyber\nnom: Cyber\nspecialite: sécurité\n")
    assert "Espaces en préparation : tablea" in r["espace_commun"]
    forge(g, "forge_espace", projet="tablea", domaines=[DOMAINES[1] | {"verifie_par": "utilisateur"}])
    e = g.outils.espaces.lire("tablea", brouillon=True)
    assert [d["agent"] for d in e["domaines"]] == ["dev_web", "cyber"] and e["nom"] == "Tablea AI"


def test_une_carte_installe_ce_qu_elle_montre(g):
    installer_modele(g.cfg.donnees, "forgeron")
    forge(g, "forge_espace", projet="tablea", nom="Tablea AI", domaines=[DOMAINES[0] | {"verifie_par": "utilisateur"}])
    brouillons(g)
    v1 = int(forge(g, "forge_installer", projet="tablea", resume="dev")["en_attente_validation"][2:])
    forge(g, "forge_espace", projet="tablea", domaines=[DOMAINES[1]])
    v2 = int(forge(g, "forge_installer", projet="tablea", resume="dev et cyber")["en_attente_validation"][2:])
    assert [v["id"] for v in g.validations.en_attente()] == [v2]          # V-1 remplacée par V-2
    # L'espace change encore après la carte : elle n'installe rien.
    forge(g, "forge_espace", projet="tablea", domaines=[{"dossier": "support", "agent": "support", "role": "r"}])
    g.outils.forgeron.brouillon("support", FICHE.format(id="support", nom="Support"),
                                "id: support\nnom: Support\nspecialite: support\n")
    r = g.decider(v2, "confirmer")
    assert not (g.cfg.donnees / "projets" / "tablea" / "espace.yaml").exists()
    assert not (g.cfg.donnees / "agents" / "dev_web" / "fiche.md").exists()


def test_domaine_prepare_garde_son_contrat_meme_avec_acces_espaces(g):
    installer_modele(g.cfg.donnees, "forgeron")
    forge(g, "forge_espace", projet="tablea", nom="Tablea AI", domaines=[DOMAINES[0] | {"verifie_par": "utilisateur"}])
    brouillons(g)
    g.decider(int(forge(g, "forge_installer", projet="tablea", resume="x")["en_attente_validation"][2:]), "confirmer")
    forge(g, "forge_espace", projet="tablea", domaines=[DOMAINES[1] | {"verifie_par": "dev_web"}])
    g.outils.forgeron.brouillon("cyber", FICHE.format(id="cyber", nom="Cyber"), "id: cyber\nnom: Cyber\nspecialite: x\n",
                                acces={"espaces": ["tablea"]})
    g.decider(int(forge(g, "forge_installer", projet="tablea", resume="y")["en_attente_validation"][2:]), "confirmer")
    contrat = (g.cfg.donnees / "projets" / "tablea" / "partage" / "securite" / "CONTEXT.md").read_text(encoding="utf-8")
    assert "`securite/audits/`" in contrat and "Dev Web (@dev_web) vérifie" in contrat
    assert not (g.cfg.donnees / "projets" / "tablea" / "partage" / "cyber").exists()
