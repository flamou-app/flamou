import json

import pytest

from guilde.memoire import FilRouge, requete_fts


def test_ajouter_et_chercher_sans_accents(g):
    s = g.souvenirs.ajouter("moi", "preference", "L'utilisateur imprime surtout en PETG", "utilisateur")
    assert g.souvenirs.chercher("quel petg préfères-tu ?", ["moi"])[0].id == s.id
    g.souvenirs.ajouter("moi", "fait", "L'utilisateur a une Prisme Nova 2", "utilisateur")
    assert g.souvenirs.chercher("prisme", ["moi"])[0].texte.endswith("Nova 2")


def test_cloisonnement_des_portees(g):
    g.souvenirs.ajouter("agent:majordome", "fait", "secret du majordome", "agent:majordome")
    g.souvenirs.ajouter("projet:forge", "decision", "secret du projet forge", "utilisateur")
    vus = g.souvenirs.chercher("secret", ["moi", "agent:majordome"])
    assert [s.texte for s in vus] == ["secret du majordome"]


def test_corriger_garde_l_ancien_perime(g):
    a = g.souvenirs.ajouter("moi", "fait", "L'utilisateur a 16 Go de RAM", "utilisateur")
    ancien, n = g.souvenirs.corriger(a.id, "L'utilisateur a 32 Go de RAM", "utilisateur")
    assert ancien.perime and ancien.remplace_par == n.id and ancien.raison_peremption == "corrigé"
    actifs = g.souvenirs.chercher("RAM", ["moi"])
    assert [s.texte for s in actifs] == ["L'utilisateur a 32 Go de RAM"]
    tous = g.souvenirs.chercher("RAM", ["moi"], inclure_perimes=True)
    assert len(tous) == 2


def test_origine_rend_l_ajout_rejouable(g):
    a = g.souvenirs.ajouter("moi", "fait", "un fait", "agent:majordome", origine="appel-1")
    b = g.souvenirs.ajouter("moi", "fait", "un fait", "agent:majordome", origine="appel-1")
    assert a.id == b.id and len(g.souvenirs.lire("moi")) == 1


def test_supprimer_et_index_reconstruit_depuis_les_fichiers(g):
    a = g.souvenirs.ajouter("moi", "fait", "fait à oublier", "utilisateur")
    b = g.souvenirs.ajouter("moi", "fait", "fait à garder", "utilisateur")
    g.souvenirs.supprimer(a.id)
    g.base.x("DELETE FROM souvenirs_fts")
    g.souvenirs.reindexer()
    assert [s.id for s in g.souvenirs.chercher("garder oublier", ["moi"])] == [b.id]
    lignes = (g.cfg.donnees / "moi" / "souvenirs.jsonl").read_text().splitlines()
    assert [json.loads(l)["id"] for l in lignes] == [b.id]


def test_portee_invalide(g):
    with pytest.raises(ValueError):
        g.souvenirs.ajouter("agent:../../etc", "fait", "x", "utilisateur")


def test_requete_fts_ignore_les_mots_vides():
    assert requete_fts("est-ce que tu te souviens de mon imprimante ?") == '"souvien"* OR "imprimante"*'
    assert requete_fts("tu es là ?") is None


def test_fil_rouge_operations(tmp_path):
    fr = FilRouge()
    ch = fr.appliquer({"objectif": "Ranger l'atelier", "ajouter_etapes": ["trier", "étiqueter"],
                       "ajouter_decisions": ["bacs transparents"], "ajouter_questions": ["quelle taille ?"]})
    assert len(ch) == 5
    fr.appliquer({"etapes_faites": [1], "questions_resolues": ["q1"], "ajouter_decisions": ["étiquettes noires"],
                  "perimer_decisions": ["d1"], "prochaine_action": "acheter des bacs"})
    fr.enregistrer(tmp_path / "f.yaml")
    fr2 = FilRouge.charger(tmp_path / "f.yaml")
    rendu = fr2.rendu()
    assert "[x] trier" in rendu and "d2" in rendu and "bacs transparents" not in rendu
    assert "Questions ouvertes" not in rendu and "acheter des bacs" in rendu
    assert fr2.appliquer({"objectif": "Ranger l'atelier"}) == []
    fr2.appliquer({"ajouter_decisions": ["d3: bacs gris", "d4 (2026-12-06) étiquettes"],
                   "ajouter_questions": ["q2 - combien ?"]})
    assert [d["texte"] for d in fr2.decisions[-2:]] == ["bacs gris", "étiquettes"]
    assert fr2.questions[-1]["texte"] == "combien ?"
    fr2.appliquer({"remplacer_plan": ["1. mesurer", "2) acheter"], "etapes_faites": [1]})
    assert fr2.plan == [{"texte": "mesurer", "fait": True}, {"texte": "acheter", "fait": False}]


def test_depot_git_et_annulation(g):
    s = g.souvenirs.ajouter("moi", "fait", "à annuler", "utilisateur")
    commit = g.depot.enregistrer("test")
    assert commit and g.depot.historique(1)[0][2] == "test"
    g.depot.annuler(commit)
    g.souvenirs.reindexer()
    assert g.souvenirs.trouver(s.id) is None


def test_reglages_du_service_lus_sans_ecraser(tmp_path, monkeypatch):
    from guilde.config import charger_reglages
    f = tmp_path / "env"
    f.write_text("# commentaire\nGUILDE_ESSAI_A=1\nGUILDE_ESSAI_B=fichier\n")
    monkeypatch.setenv("GUILDE_ESSAI_B", "deja")
    monkeypatch.delenv("GUILDE_ESSAI_A", raising=False)
    charger_reglages(f)
    import os
    assert os.environ["GUILDE_ESSAI_A"] == "1" and os.environ["GUILDE_ESSAI_B"] == "deja"
    monkeypatch.delenv("GUILDE_ESSAI_A")


def test_retention_compte_range_et_reprend(g, faux):
    """Chaque souvenir compte ses utilisations ; ceux qui ne servent plus sont rangés à part à la consolidation
    (cherchables, plus proposés d'office) ; les plus utilisés remontent ; un souvenir rangé qui resert est repris."""
    from guilde.consolidation import consolider
    sv = g.souvenirs
    vieux = sv.ajouter("agent:majordome", "fait", "Le lave-vaisselle de l'utilisateur est un Bosch", "test")
    utile = sv.ajouter("agent:majordome", "fait", "Le lave-linge de l'utilisateur est un Bosch aussi", "test")
    neuf = sv.ajouter("agent:majordome", "fait", "Le four de l'utilisateur est un Bosch récent", "test")
    for s in (vieux, utile):        # créés il y a 90 jours
        sv._modifier(s.id, lambda l, x: setattr(x, "cree_le", "2026-09-01T10:00:00+02:00"))
    for _ in range(3):
        sv.compter([utile.id])
    # Les plus utilisés remontent.
    assert sv.chercher("Bosch l'utilisateur", ["agent:majordome"], limite=3)[0].id == utile.id
    bilan = consolider(g.moteur, avec_modele=False)
    assert bilan["ranges"] == 1
    lus = {s.id: s for s in sv.lire("agent:majordome")}
    assert lus[vieux.id].range_le and not lus[utile.id].range_le and not lus[neuf.id].range_le
    assert lus[utile.id].utilisations == 3 and not g.base.tous("SELECT 1 FROM usages WHERE id=?", (utile.id,))
    # Rangé : plus proposé d'office au début d'un tour, mais toujours trouvé par chercher_souvenirs.
    assert vieux.id not in [s.id for s in sv.chercher("lave-vaisselle", ["agent:majordome"], inclure_ranges=False)]
    g.moteur.traiter_message("majordome", "Mon lave-vaisselle fait du bruit", 1)
    assert "lave-vaisselle de l'utilisateur" not in json.dumps(g.base.messages("majordome", "prive:majordome"), ensure_ascii=False)
    from guilde.outils import ContexteTour
    f = g.fils.obtenir("prive:majordome")
    c = ContexteTour(agent=g.moteur.agent("majordome"), tour=None, fil=f, portees=g.fils.portees(f, "majordome"))
    r = json.loads(g.outils.executer("chercher_souvenirs", json.dumps({"requete": "lave-vaisselle"}), c))
    assert r["souvenirs"][0]["id"] == vieux.id and "rangé" in r["souvenirs"][0]["range"]
    # Il a resservi : repris à la consolidation suivante.
    assert consolider(g.moteur, avec_modele=False)["repris"] == 1
    assert not next(s for s in sv.lire("agent:majordome") if s.id == vieux.id).range_le


def test_rappel_singulier_pluriel_et_mots_creux(g):
    s = g.souvenirs.ajouter("moi", "preference", "Il veut des tableaux et déteste les arachides", "utilisateur")
    g.souvenirs.ajouter("moi", "fait", "Il apprend l'espagnol depuis janvier, chez lui", "utilisateur")
    assert [x.id for x in g.souvenirs.chercher("Un tableau, sans arachide", ["moi"])] == [s.id]
    assert g.souvenirs.chercher("Depuis quand existe Internet chez nous ?", ["moi"]) == []


def test_rappel_par_le_sens_garde_les_vecteurs_en_memoire(g):
    """Les vecteurs ne sont relus et recalculés que si un souvenir change."""
    class Sens:
        demandes = 0
        en_ligne = staticmethod(lambda _: True)
        config = staticmethod(lambda _: {"modele": "x"})
        question = staticmethod(lambda t: t)

        def embeddings(self, textes):
            Sens.demandes += len(textes)
            return [[3.0, 0.0] if "chat" in t else [0.0, 2.0] for t in textes]
    g.souvenirs.sens = Sens()
    a = g.souvenirs.ajouter("moi", "fait", "Pixel est un chat", "utilisateur")
    g.souvenirs.ajouter("moi", "fait", "Le loyer tombe le 5", "utilisateur")
    assert g.souvenirs._par_le_sens("un chat ?", ["moi"], 5, False) == [a.id] and Sens.demandes == 3
    assert g.souvenirs._par_le_sens("un chat ?", ["moi"], 5, False) == [a.id] and Sens.demandes == 4
    g.souvenirs.corriger(a.id, "Pixel est un chien", "utilisateur")
    assert g.souvenirs._par_le_sens("un chat ?", ["moi"], 5, False) == []
