"""Des événements au savoir : retours d'impression et passations → savoir de métier synthétique (consolidation)."""

import json

from guilde.consolidation import consolider
from guilde.fichiers import maintenant


def retour(g, verdict, reglages, projet="Support PETG", defauts=(), note="", matiere="PETG"):
    n = g.base.x("INSERT INTO retours_impression(agent, fil, projet, piece, reglages, cree_le, statut, matiere) "
                 "VALUES('majordome','prive:majordome',?,?,?,?,'attente',?)",
                 (projet, "v1 tranchée : 2 h", reglages, maintenant(), matiere)).lastrowid
    g.retours.repondre(n, verdict, list(defauts), note)
    return n


def test_retours_d_impression_fusionnes_en_savoir(g, faux):
    fort = 'regler_impression {"solidite": "forte", "parois": 4}'
    retour(g, "reussie", fort)
    retour(g, "reussie", fort)
    retour(g, "defauts", fort, defauts=["warping"], note="coins un peu levés")
    retour(g, "reussie", 'regler_impression {"qualite": "fine"}', projet="Boîte PLA", matiere="PLA")
    assert len([s for s in g.souvenirs.lire("agent:majordome") if not s.perime]) == 4     # 4 faits empilés
    b = consolider(g.moteur, avec_modele=False)
    assert b["savoirs"] == 2 and b["faits_resumes"] == 4
    actifs = [s for s in g.souvenirs.lire("agent:majordome") if not s.perime]
    assert len(actifs) == 2                                                                # 2 lignes de savoir
    petg = next(s.texte for s in actifs if s.texte.startswith("PETG"))
    assert petg.startswith("PETG, support : 3 impressions réussies sur 3 (1 avec défauts, 0 ratée)")
    assert "solidité forte, parois 4 (2 fois)" in petg and "warping" in petg and "coins un peu levés" in petg
    md = (g.cfg.donnees / "agents" / "majordome" / "savoir-synthese.md").read_text()
    assert "PETG, support" in md and "PLA, boîte" in md
    # Rien de neuf : rien ne bouge. Un nouveau retour : la ligne est remplacée (l'ancienne reste, périmée).
    assert consolider(g.moteur, avec_modele=False)["savoirs"] == 0
    retour(g, "ratee", 'regler_impression {"solidite": "normale"}', defauts=["couches"])
    assert consolider(g.moteur, avec_modele=False)["savoirs"] == 1
    lignes = [s for s in g.souvenirs.lire("agent:majordome") if s.texte.startswith("PETG")]
    assert len(lignes) == 2 and lignes[0].perime and lignes[0].remplace_par == lignes[1].id
    assert "3 impressions réussies sur 4" in lignes[1].texte and "ratée : solidité normale" in lignes[1].texte


def test_passations_du_jour_fusionnees(g, faux):
    g.base.x("INSERT INTO taches_historique(tache, qui, evenement, details, cree_le) VALUES(1,'majordome','passation',?,?)",
             (json.dumps({"fait": "Entretoise faite avec le gabarit, cotes vérifiées", "preuves": "verifier_cotes conforme",
                          "problemes": "rien"}), maintenant()))
    faux.json_reponses = [{"savoirs": [{"sujet": "pièces cotées",
                                        "texte": "Partir d'une pièce modèle puis vérifier les cotes : conforme du premier coup."}]}]
    b = consolider(g.moteur)
    assert b["savoirs_taches"] == 1
    s = next(s for s in g.souvenirs.lire("agent:majordome") if (s.origine or "").startswith("savoir:taches:"))
    assert s.texte.startswith("Pièces cotées : Partir d'une pièce modèle")
    assert "## Tâches" in (g.cfg.donnees / "agents" / "majordome" / "savoir-synthese.md").read_text()
