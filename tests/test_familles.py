"""Familles d'outils : chaque agent ne reçoit que les outils de son métier (performance du contexte)."""

import json

from guilde import permissions
from guilde.fiches import installer_modele
from guilde.outils import DEFINITIONS, FAMILLE_DE, ContexteTour


def noms(g, agent):
    return {d["function"]["name"] for d in g.outils.definitions_pour(agent)}


def ctx(g, agent):
    f = g.fils.obtenir(f"prive:{agent}")
    return ContexteTour(agent=g.moteur.agent(agent), tour=None, fil=f, portees=g.fils.portees(f, agent))


def test_chaque_outil_a_sa_famille():
    assert {d["function"]["name"] for d in DEFINITIONS} == set(FAMILLE_DE)


def test_familles_par_defaut_suivent_les_acces(g):
    installer_modele(g.cfg.donnees, "relecteur")
    n = noms(g, "relecteur")
    assert {"chercher_souvenirs", "ecrire_compactage", "deleguer", "piece_lire", "lire_fichier", "relire"} <= n
    assert "relire" not in noms(g, "majordome")                  # réservé au relecteur
    assert not any(x.startswith(("mail_", "nav_", "projet_", "forge_")) for x in n)
    # Les outils rares par nature sont rangés : utiliser_outil sert alors de passerelle.
    assert "consulter_collegue" not in n and "utiliser_outil" in n
    # Poser une question à un collègue n'est pas rare : rangé, un petit modèle disait l'avoir fait sans l'appeler (essai réel).
    assert "ecrire_a" in n
    (g.cfg.donnees / "outils-mcp.yaml").write_text("forge:\n  url: http://127.0.0.1:9/mcp/\n  agents: [relecteur]\n")
    assert {"outils_externes", "utiliser_outil", "pieces_imprimees"} <= noms(g, "relecteur")
    # Moins de texte relu à chaque conversation.
    taille = len(json.dumps(g.outils.definitions_pour("relecteur"), ensure_ascii=False))
    assert taille < len(json.dumps(DEFINITIONS, ensure_ascii=False)) * 0.7


def test_carte_et_page_permissions(g):
    installer_modele(g.cfg.donnees, "relecteur")
    carte = g.cfg.donnees / "agents" / "relecteur" / "carte.yaml"
    avant = carte.read_text(encoding="utf-8")
    permissions.regler(g, "relecteur", "famille", "fichiers", False)
    assert carte.read_text(encoding="utf-8").startswith(avant.rstrip("\n"))          # le reste de la carte ne bouge pas
    assert g.outils.familles("relecteur") == ["memoire", "equipe", "aide", "relecture"]
    assert "lire_fichier" not in noms(g, "relecteur")
    # Un outil retiré répond clairement, sans rien faire.
    r = json.loads(g.outils.executer("lire_fichier", json.dumps({"chemin": "x"}), ctx(g, "relecteur")))
    assert "Permissions" in r["erreur"] and "dossier partagé" in r["erreur"]
    p = next(a for a in permissions.tableau(g)["agents"] if a["id"] == "relecteur")
    assert {x["nom"]: x["acces"] for x in p["acces"]["famille"]}["fichiers"] is False
    # Un nouvel accès donné dans Permissions apporte ses outils, même avec des familles choisies à la main.
    (g.cfg.donnees / "outils-mcp.yaml").write_text("forge:\n  url: http://127.0.0.1:9/mcp/\n  agents: []\n")
    permissions.regler(g, "relecteur", "serveur", "forge", True)
    assert g.outils.familles("relecteur") == ["memoire", "equipe", "aide", "relecture", "applications"]
    permissions.regler(g, "relecteur", "famille", "fichiers", True)
    assert g.outils.familles("relecteur") == ["memoire", "equipe", "aide", "relecture", "fichiers", "applications"]
    assert carte.read_text(encoding="utf-8").count("familles:") == 1
