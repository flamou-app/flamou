"""Compactage maîtrisé : le fil rouge et la fiche survivent, l'historique repart proprement."""

import json

from guilde.agent import ecrire
from guilde.fiches import charger_agent
from guilde.produit import PRODUIT


def parler(g, texte, tache):
    return g.moteur.traiter_message("majordome", texte, tache)


def test_compactage_garde_fil_rouge_et_fin_de_conversation(g, faux):
    g.cfg.garder_fin_tokens = 200
    parler(g, "Décide de peindre l'atelier en bleu", 1)
    for i in range(2, 8):
        parler(g, f"Message numéro {i} avec un peu de texte pour remplir", i)
    r = g.moteur.compacter("majordome", "prive:majordome")
    assert r["fait"] and r["epoque"] == 2 and r["messages_gardes"] >= 2
    msgs = [json.loads(m) for m in g.base.messages("majordome", "prive:majordome")]
    debut = msgs[0]["content"]
    assert debut.startswith("[Guilde] Reprise du contexte.")
    assert "peindre l'atelier en bleu" in debut and "<resume>" in debut
    assert "<contexte_du_tour>" in msgs[1]["content"]           # on reprend sur un message de l'utilisateur
    assert msgs[-1]["content"].startswith("Bien reçu, l'utilisateur.")  # la fin est gardée mot pour mot
    resumes = g.base.tous("SELECT texte FROM journal WHERE type='resume'")
    assert len(resumes) == 1
    assert g.moteur.tokens("majordome", "prive:majordome") is None


def test_trois_compactages_sans_rien_perdre(g, faux):
    g.cfg.garder_fin_tokens = 150
    fiche = charger_agent(g.cfg.donnees, "majordome").fiche
    tache = 0
    decisions = []
    for c in range(3):
        tache += 1
        decisions.append(f"décision importante numéro {c}")
        parler(g, f"Décide {decisions[-1]}", tache)
        for _ in range(4):
            tache += 1
            parler(g, f"Bavardage {tache}", tache)
        assert g.moteur.compacter("majordome", "prive:majordome")["fait"]
    assert g.base.epoque("majordome", "prive:majordome") == 4
    tache += 1
    parler(g, "Où en est-on ?", tache)
    req = faux.requetes[-1]
    assert fiche in req[0]["content"]
    for d in decisions:
        assert d in req[1]["content"]


def test_apres_compactage_on_n_ajoute_toujours_qu_a_la_fin(g, faux):
    for i in range(1, 6):
        parler(g, f"Message {i}", i)
    g.moteur.compacter("majordome", "prive:majordome")
    n = len(faux.requetes)
    for i in range(6, 9):
        parler(g, f"Message {i}", i)
    reqs = faux.requetes[n:]
    for avant, apres in zip(reqs, reqs[1:]):
        assert apres[: len(avant)] == avant


def test_seuil_declenche_et_plafond_force(g, faux):
    g.cfg.plafond_tokens = 1000
    faux.tokens_par_requete = 900
    parler(g, "Bonjour", 1)
    assert g.moteur.besoin_compactage("majordome", "prive:majordome")
    faux.tokens_par_requete = 1200
    parler(g, "Encore", 2)
    parler(g, "Et encore", 3)   # au-dessus du plafond : compactage avant de répondre
    assert g.base.epoque("majordome", "prive:majordome") == 2


def test_compactage_rate_garde_l_ancien_etat(g, faux):
    for i in range(1, 5):
        parler(g, f"Message {i}", i)
    faux.repondre = lambda msgs, outils: {"role": "assistant", "content": "non"}
    avant = g.base.messages("majordome", "prive:majordome")
    r = g.moteur.compacter("majordome", "prive:majordome")
    assert not r["fait"] and g.base.messages("majordome", "prive:majordome") == avant


def test_allegement_avant_compactage(g, faux):
    """Les vieux résultats d'outils sont raccourcis d'abord ; les messages de l'utilisateur restent mot pour mot, sans résumé."""
    from conftest import appel
    long_code = "resultat = Box(10, 10, 10)\n" * 60
    etapes = iter([{"role": "assistant", "content": "", "tool_calls": [appel("ecrire_fichier", chemin="piece.py",
                                                                              contenu=long_code)]},
                   {"role": "assistant", "content": "", "tool_calls": [appel("lire_fichier", chemin="piece.py")]}])

    def repondre(msgs, outils):
        if msgs[-1]["role"] == "user" and "Écris la pièce" in (msgs[-1].get("content") or ""):
            return next(etapes)
        if msgs[-1]["role"] == "tool" and '"ok":true' in msgs[-1]["content"]:
            return next(etapes)
        return {"role": "assistant", "content": "Voilà, l'utilisateur."}
    faux.repondre = repondre
    g.cfg.garder_fin_tokens = 100
    parler(g, "Écris la pièce dans un fichier", 1)
    for i in range(2, 5):
        parler(g, f"Message de l'utilisateur numéro {i}, à garder tel quel", i)
    avant = g.base.messages("majordome", "prive:majordome")
    g.base.ecrire_etat("tokens:majordome|prive:majordome", sum(map(len, avant)) // 3)
    r = g.moteur.compacter("majordome", "prive:majordome")
    assert r["fait"] and r["allege"] and r["caracteres_retires"] > 2000
    apres = [json.loads(m) for m in g.base.messages("majordome", "prive:majordome")]
    assert len(apres) == len(avant) and not g.base.tous("SELECT 1 FROM journal WHERE type='resume'")
    outil = next(m for m in apres if m["role"] == "tool" and "lire_fichier" not in m["content"] and "raccourci" in m["content"])
    assert f"ancien résultat raccourci par {PRODUIT}" in outil["content"]
    args = json.loads(next(m for m in apres if m.get("tool_calls"))["tool_calls"][0]["function"]["arguments"])
    assert args["chemin"] == "piece.py" and f"[raccourci par {PRODUIT} ; relire_resultat(ref=" in args["contenu"]
    for i in range(2, 5):
        assert any(f"Message de l'utilisateur numéro {i}, à garder tel quel" in (m.get("content") or "") for m in apres)
    # Rien de plus à alléger : la prochaine fois, c'est le vrai compactage (résumé).
    assert g.moteur.alleger(g.base.messages("majordome", "prive:majordome"))[1] == 0
    # L'original reste retrouvable tel quel, sans refaire l'appel.
    import re
    from guilde.outils import ContexteTour
    lecture = next(m for m in apres if m["role"] == "tool" and 'relire_resultat(ref="' in m["content"])
    ref = re.search(r'relire_resultat\(ref="([^"]+)"\)', lecture["content"]).group(1)
    ctx = ContexteTour(agent=g.moteur.agent("majordome"), tour=None, fil=g.fils.obtenir("prive:majordome"),
                       portees=[])
    rendu = json.loads(g.outils.executer("relire_resultat", json.dumps({"ref": ref}), ctx))
    assert rendu["outil"] == "lire_fichier" and rendu["resultat"]["contenu"] == long_code
    ref_ecriture = re.search(r'ref="([^"]+)"', args["contenu"]).group(1)
    rendu = json.loads(g.outils.executer("relire_resultat", json.dumps({"ref": ref_ecriture}), ctx))
    assert rendu["outil"] == "ecrire_fichier" and rendu["arguments"]["contenu"] == long_code
    assert "erreur" in json.loads(g.outils.executer("relire_resultat", '{"ref": "zzzzzzzz"}', ctx))


def test_un_resultat_raccourci_sous_un_ancien_nom_ne_l_est_pas_deux_fois(g):
    """Les conversations d'avant disent « raccourci par Guilde » : le produit a changé de nom, pas elles."""
    vieux = "x" * 480 + ' … [ancien résultat raccourci par Guilde : 9000 caractères ; relire_resultat(ref="abcdef") le rend en entier]'
    msgs = [ecrire(m) for m in [{"role": "user", "content": "début"},
                                {"role": "tool", "tool_call_id": "abcdef12", "content": vieux},
                                *[{"role": "user", "content": f"suite {i}"} for i in range(6)]]]
    g.cfg.garder_fin_tokens = 1
    assert g.moteur.alleger(msgs) == (msgs, 0)
