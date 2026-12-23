"""Outils rangés : permis mais pas montrés ; trouvés par aide_outil(), lancés par utiliser_outil(outil=…)."""
import json

from guilde.fiches import installer_modele
from guilde.outils import RARES, ContexteTour


def ctx(g, agent):
    f = g.fils.obtenir(f"prive:{agent}")
    return ContexteTour(agent=g.moteur.agent(agent), tour=None, fil=f, portees=g.fils.portees(f, agent))


def lancer(g, qui, outil_nom, **args):
    return json.loads(g.outils.executer(outil_nom, json.dumps(args, ensure_ascii=False), ctx(g, qui)))


def montres(g, agent):
    return [d["function"]["name"] for d in g.outils.definitions_pour(agent, f"prive:{agent}")]


def test_rares_ranges_mais_utilisables(g):
    installer_modele(g.cfg.donnees, "relecteur")
    liste = montres(g, "majordome")
    assert "consulter_collegue" not in liste and "utiliser_outil" in liste
    assert "consulter_collegue" in g.outils.noms_outils("majordome")          # toujours permis
    aide = lancer(g, "majordome", "aide_outil")
    assert "consulter_collegue" in [x["outil"] for x in aide["ranges"]] and "utiliser_outil" in aide["info"]
    assert "utiliser_outil" in lancer(g, "majordome", "aide_outil", nom="consulter_collegue")["info"]
    r = lancer(g, "majordome", "utiliser_outil", outil="consulter_collegue", arguments={"agent": "relecteur"})
    assert "erreur" not in r, r
    # Appel direct par son nom : accepté aussi (il est permis).
    assert "erreur" not in lancer(g, "majordome", "consulter_collegue", agent="relecteur")
    # Un outil de la liste ne passe pas par la passerelle ; un outil inconnu non plus.
    assert "directement" in lancer(g, "majordome", "utiliser_outil", outil="carnet", arguments={})["erreur"]
    assert "rangés" in lancer(g, "majordome", "utiliser_outil", outil="truc", arguments={})["erreur"]


def test_jamais_ranges_socle_valides_externes_cites(g):
    for agent in g.equipe.agents():
        ranges = g.outils.ranges(agent)
        assert not ranges & {"carnet", "deleguer", "demander_outil", "aide_outil", "utiliser_outil", "mail_envoyer",
                             "nav_lire", "supprimer_fichier", "piece_lire"}
    fiche = g.cfg.donnees / "agents" / "majordome" / "fiche.md"
    fiche.write_text(fiche.read_text(encoding="utf-8") + "\n## Ta méthode\nConsulte ecrire_a si besoin.\n",
                     encoding="utf-8")
    g.outils.recalculer_ranges()
    assert "ecrire_a" not in g.outils.ranges("majordome") and "ecrire_a" in montres(g, "majordome")


def test_apres_30_jours_les_outils_inutilises_sont_ranges_a_la_consolidation(g):
    avant = montres(g, "majordome")
    assert "lister_fichiers" in avant
    g.base.x("INSERT INTO audit(agent, fil, outil, arguments, resultat, cree_le) VALUES(?,?,?,?,?,?)",
             ("majordome", "prive:majordome", "carnet", "{}", "{}", "2026-01-01T10:00:00+01:00"))
    g.outils.executer("chercher_souvenirs", json.dumps({"requete": "x"}), ctx(g, "majordome"))
    assert montres(g, "majordome") == avant                       # rien ne bouge avant la consolidation
    g.outils.recalculer_ranges()
    apres = montres(g, "majordome")
    assert "lister_fichiers" not in apres                  # pas servi depuis 30 jours : rangé
    assert "chercher_souvenirs" in apres and "carnet" in apres    # servi, ou socle
    # Relancé par la passerelle, il compte comme utilisé : il revient à la consolidation suivante.
    lancer(g, "majordome", "utiliser_outil", outil="lister_fichiers", arguments={})
    g.outils.recalculer_ranges()
    assert "lister_fichiers" in montres(g, "majordome")


def test_la_liste_montree_est_plus_courte(g):
    tout = [g.outils.catalogue("majordome")[n] for n in g.outils.noms_outils("majordome")]
    montre = g.outils.definitions_pour("majordome")
    assert len(json.dumps(montre)) < len(json.dumps(tout)) and RARES & set(g.outils.noms_outils("majordome"))
