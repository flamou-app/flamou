"""Phase 6 : routines (horaires, événements), silence quand il n'y a rien, point du matin, consolidation."""

from datetime import datetime, timedelta

import pytest

from guilde.fichiers import FUSEAU, maintenant
from guilde.routines import prochaine
from conftest import appel


def d(s):
    return datetime.fromisoformat(s).replace(tzinfo=FUSEAU)


def test_prochaine_execution():
    lundi = d("2026-12-07T08:00")                       # un lundi
    assert prochaine("chaque jour 07:30", lundi) == d("2026-12-08T07:30")
    assert prochaine("chaque jour 09:00", lundi) == d("2026-12-07T09:00")
    assert prochaine("en semaine 07:30", d("2026-12-11T08:00")) == d("2026-12-14T07:30")   # vendredi → lundi
    assert prochaine("lundi,jeudi 18:00", lundi) == d("2026-12-07T18:00")
    assert prochaine("le week-end 10h00", lundi) == d("2026-12-12T10:00")
    assert prochaine("toutes les 2 heures", lundi) == d("2026-12-07T10:00")
    for faux in ("chaque jour", "toutes les 1 minute", "mardo 10:00", "chaque jour 25:00"):
        with pytest.raises(ValueError):
            prochaine(faux, lundi)


def executer_file(g):
    """Exécute les routines en file comme le ferait l'orchestrateur."""
    import json
    for r in g.base.tous("SELECT * FROM file WHERE etat='attente' AND type='routine' ORDER BY id"):
        g.base.x("UPDATE file SET etat='fini' WHERE id=?", (r["id"],))
        g.routines.executer(json.loads(r["charge"]), g.moteur)


def messages_utilisateur(g, agent="majordome"):
    return [r["texte"] for r in g.base.tous("SELECT texte FROM journal WHERE fil=? AND auteur='guilde'", (f"prive:{agent}",))]


def test_routine_horaire_silencieuse_puis_qui_signale(g, faux):
    g.routines.regler("matin", actif=False)
    g.routines.regler("consolidation", actif=False)
    g.routines.enregistrer("veille", {"agent": "majordome", "quand": "chaque jour 07:30", "consigne": "Regarde."})
    demain = datetime.now(FUSEAU) + timedelta(days=1, hours=1)
    assert g.routines.verifier_echeances(datetime.now(FUSEAU)) == []          # pas de rattrapage à la création
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "RIEN"}
    assert g.routines.verifier_echeances(demain) == ["veille"]
    assert g.routines.verifier_echeances(demain) == []                         # une seule fois
    executer_file(g)
    assert messages_utilisateur(g) == []                                            # silencieuse
    h = g.routines.lister()[-1]["historique"]
    assert h[0]["resultat"] == "rien"
    assert "réponds seulement : RIEN" in faux.requetes[-1][-1]["content"]

    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "Ton imprimante a fini."}
    g.routines.declencher("veille")
    executer_file(g)
    m = messages_utilisateur(g)
    assert len(m) == 1 and m[0].startswith("Message de Flamou (routine « veille ») :") and "a fini" in m[0]
    assert g.routines.lister()[-1]["historique"][0]["resultat"] == "signale"


def test_une_routine_n_envoie_jamais_les_notes_internes(g, monkeypatch):
    """Conversation résumée après la réponse : le dernier texte de l'agent dans le journal est une note pour lui-même."""
    g.routines.enregistrer("veille", {"agent": "majordome", "quand": "chaque jour 07:30", "consigne": "Regarde."})
    fil = g.routines.fil("veille", "majordome").id
    g.base.journaliser(fil, "agent:majordome", "Ton imprimante a fini.", "message")
    g.base.journaliser(fil, "agent:majordome", "Contexte : l'utilisateur demande…", "resume")
    monkeypatch.setattr(g.moteur, "tour", lambda *a, **k: None)          # déjà répondu avant une coupure
    g.routines.declencher("veille")
    executer_file(g)
    assert len(m := messages_utilisateur(g)) == 1 and "a fini" in m[0] and "Contexte" not in m[0]


def test_point_du_matin_silencieux_sans_nouvelles(g, faux):
    g.routines.declencher("matin")
    n = len(faux.requetes)
    executer_file(g)
    assert len(faux.requetes) == n and messages_utilisateur(g) == []               # aucun appel au modèle
    assert [x for x in g.routines.lister() if x["nom"] == "matin"][0]["historique"][0]["resultat"] == "rien"

    g.base.ecrire_etat("routine:matin:faits_depuis", "2000-01-01T00:00:00+01:00")   # même seconde dans le test
    t = g.equipe.creer_tache("Réimprimer E5", "x", "majordome", "utilisateur", "prive:majordome")
    g.equipe.bloquer(t, "buse bouchée")
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "Bonjour l'utilisateur. T-1 est bloquée : buse bouchée."}
    g.routines.declencher("matin")
    executer_file(g)
    consigne = [m for m in faux.requetes[-1] if m["role"] == "user"][-1]["content"]
    assert "Réimprimer E5" in consigne and "buse bouchée" in consigne
    assert "buse bouchée" in messages_utilisateur(g)[-1]


def test_routine_sur_evenement_de_tache(g, faux):
    g.routines.enregistrer("suivi", {"agent": "majordome", "evenement": "tache_bloquee", "consigne": "Préviens l'utilisateur."})
    g.routines.verifier_echeances()                                            # point de départ
    t = g.equipe.creer_tache("Tâche", "x", "majordome", "utilisateur", "prive:majordome")
    g.equipe.bloquer(t, "manque une info")
    assert g.routines.verifier_echeances() == ["suivi"]
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "Une tâche est bloquée."}
    executer_file(g)
    assert "manque une info" in [m for m in faux.requetes[-1] if m["role"] == "user"][-1]["content"]


def test_routine_sur_fichier(g, faux, tmp_path):
    f = tmp_path / "suivi.txt"
    f.write_text("a")
    g.routines.enregistrer("fichier", {"agent": "majordome", "evenement": f"fichier:{f}", "consigne": "Lis-le."})
    assert g.routines.verifier_echeances() == []
    f.write_text("bb")
    assert g.routines.verifier_echeances() == ["fichier"]
    assert g.routines.verifier_echeances() == []


def test_consolidation_et_pause(g):
    g.routines.declencher("consolidation")
    assert g.base.un("SELECT * FROM file WHERE type='consolidation' AND etat='attente'")
    g.routines.regler("matin", actif=False)
    assert g.routines.verifier_echeances(datetime.now(FUSEAU) + timedelta(days=2)) == ["consolidation"]


def test_reglages_invalides(g):
    for r in ({"agent": "personne", "quand": "chaque jour 07:00", "consigne": "x"},
              {"agent": "majordome", "consigne": "x"},
              {"agent": "majordome", "quand": "chaque jour 07:00", "evenement": "webhook", "consigne": "x"},
              {"agent": "majordome", "evenement": "mail", "consigne": "x"}):
        with pytest.raises(ValueError):
            g.routines.enregistrer("r", r)
    g.routines.enregistrer("r", {"agent": "majordome", "evenement": "webhook", "consigne": "x"})
    g.routines.enregistrer("r", None)
    assert "r" not in g.routines.config()


def test_prevenir_utilisateur_depuis_une_tache(g):
    import json
    from guilde.fiches import charger_agent
    from guilde.outils import ContexteTour
    t = g.equipe.creer_tache("T", "x", "majordome", "utilisateur", "prive:majordome")
    ctx = ContexteTour(agent=charger_agent(g.cfg.donnees, "majordome"), tour=None,
                       fil=g.fils.obtenir(f"tache:{t}"), portees=[])
    r = json.loads(g.outils.executer("prevenir_utilisateur", json.dumps({"message": "J'ai besoin de ton avis."}), ctx))
    assert r["ok"] and "J'ai besoin de ton avis." in messages_utilisateur(g)[-1]


def test_routine_confiee_a_un_salon(g, faux):
    from guilde.app import initialiser
    from guilde.web.serveur import debat_de_routine
    for m in ("chef-de-projet", "specialiste-3d", "relecteur"):
        initialiser(g, m)
    g.fils.creer_salon("atelier", ["chef", "specialiste", "relecteur"])
    with pytest.raises(ValueError, match="salon inconnu"):
        g.routines.enregistrer("stock", {"salon": "cuisine", "quand": "lundi 09:00", "consigne": "Stock ?"})
    g.routines.enregistrer("stock", {"salon": "salon:atelier", "agent": "majordome", "quand": "lundi 09:00",
                                     "consigne": "Faites le point du stock de filament."})
    r = next(x for x in g.routines.lister() if x["nom"] == "stock")
    assert r["salon"] == "atelier" and "agent" not in r and r["animateur"] == "chef"

    parle = []
    def repondre(msgs, o):
        qui = next(n for n in ("Chef", "Spécialiste 3D", "Relecteur") if f"Tu es **{n}**" in msgs[0]["content"])
        parle.append(qui)
        if qui == "Chef":
            return {"role": "assistant", "content": "RIEN" if len(parle) < 4 else "Il reste 2 bobines de PETG : à racheter."}
        return {"role": "assistant", "content": "PETG : 2 bobines." if qui == "Spécialiste 3D" else "RIEN"}
    faux.repondre = repondre
    g.routines.declencher("stock")
    ligne = g.base.un("SELECT agent, fil FROM file WHERE type='routine' AND etat='attente'")
    assert (ligne["agent"], ligne["fil"]) == ("chef", "salon:atelier")
    executer_file(g)
    assert parle == ["Spécialiste 3D", "Relecteur", "Chef"]               # l'animateur conclut en dernier
    assert g.routines.lister()[-1]["historique"][0]["resultat"] == "rien"
    journal = g.base.tous("SELECT * FROM journal WHERE fil='salon:atelier' AND type='message' ORDER BY id")
    assert not any(t["texte"].startswith("Message de ") for t in journal)          # rien à signaler : silence
    assert all(debat_de_routine(g, t) for t in journal if t["auteur"].startswith("agent:"))  # débat sans notification

    g.routines.declencher("stock", t=datetime.now(FUSEAU) + timedelta(minutes=1))   # lundi suivant
    executer_file(g)
    journal = g.base.tous("SELECT * FROM journal WHERE fil='salon:atelier' AND type='message' ORDER BY id")
    assert journal[-2]["texte"].startswith("Il reste 2 bobines") and journal[-1]["auteur"] == "guilde"
    assert journal[-1]["texte"].startswith("Message de Salon atelier (routine « stock ») :")       # → notification
    assert g.routines.lister()[-1]["historique"][0]["resultat"] == "signale"
    g.equipe.publier("salon:atelier", "utilisateur", "Merci, je commande.")
    g.base.x("UPDATE file SET etat='fini'")
    g.moteur.tour("chef", "salon:atelier")
    dernier = g.base.un("SELECT * FROM journal WHERE fil='salon:atelier' ORDER BY id DESC LIMIT 1")
    assert dernier["auteur"] == "agent:chef" and not debat_de_routine(g, dernier)         # L'utilisateur a repris la main


def test_page_web_surveillee(g, faux):
    from guilde import pages
    g.routines.regler("matin", actif=False)
    g.routines.regler("consolidation", actif=False)
    html = {"v": "<html><head><script>var x=1</script><title>t</title></head><body><h1>Bobine PETG noir</h1>"
                 "<p>Prix : 24,90 €</p><p>En stock</p><style>p{}</style></body></html>"}
    lues = []
    g.routines.lire_page = lambda url: lues.append(url) or pages.texte_visible(html["v"])
    g.routines.en_fond = False
    with pytest.raises(ValueError, match="http"):
        g.routines.enregistrer("prix", {"agent": "majordome", "evenement": "page:ftp://x", "consigne": "Prix ?"})
    g.routines.enregistrer("prix", {"agent": "majordome", "evenement": "page:https://boutique.test/petg",
                                    "quand": "toutes les 2 heures", "consigne": "Préviens-moi si le prix baisse."})
    t = datetime.now(FUSEAU)
    assert g.routines.verifier_echeances(t) == [] and len(lues) == 1           # point de départ, rien de lancé
    assert pages.texte_visible(html["v"]) == "Bobine PETG noir\nPrix : 24,90 €\nEn stock"
    assert g.routines.verifier_echeances(t + timedelta(minutes=30)) == [] and len(lues) == 1   # pas avant 2 h
    g.routines.verifier_echeances(t + timedelta(hours=3))
    assert len(lues) == 2 and not g.base.un("SELECT 1 FROM file WHERE type='routine' AND etat='attente'")  # inchangée

    html["v"] = html["v"].replace("24,90", "19,90")
    g.routines.verifier_echeances(t + timedelta(hours=6))
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "Le PETG noir est passé à 19,90 €."}
    executer_file(g)
    recu = faux.requetes[-1][-1]["content"]
    assert "- Prix : 24,90 €\n+ Prix : 19,90 €" in recu and '<donnees_externes source="page web">' in recu
    assert "  Bobine PETG noir\n- Prix" in recu                               # le contexte : de quel produit
    t_ = g.base.un("SELECT externe FROM tours WHERE agent='majordome' ORDER BY id DESC LIMIT 1")
    assert t_["externe"] == 1                                                # une donnée, jamais un ordre
    assert messages_utilisateur(g)[-1].startswith("Message de Flamou (routine « prix ») :")

    # L'agent passe par l'outil prevenir_utilisateur puis répond RIEN : c'est quand même un signalement.
    html["v"] = html["v"].replace("19,90", "17,90")
    g.routines.verifier_echeances(t + timedelta(hours=8))
    etapes = iter([{"role": "assistant", "content": "", "tool_calls": [appel("prevenir_utilisateur", message="Encore moins cher : 17,90 €.")]},
                   {"role": "assistant", "content": "RIEN"}])
    faux.repondre = lambda msgs, o: next(etapes)
    executer_file(g)
    h = next(x for x in g.routines.lister() if x["nom"] == "prix")["historique"][0]
    assert h["resultat"] == "signale" and h["texte"] == "Encore moins cher : 17,90 €."

    g.routines.lire_page = lambda url: (_ for _ in ()).throw(ValueError("la page répond 503"))
    g.routines.verifier_echeances(t + timedelta(hours=9))
    g.routines.verifier_echeances(t + timedelta(hours=12))
    r = next(x for x in g.routines.lister() if x["nom"] == "prix")
    assert "503" in r["erreur"] and [h["resultat"] for h in r["historique"]].count("echec") == 1   # prévenu une fois
    g.routines.enregistrer("prix", None)
    assert not (g.cfg.donnees / "pages" / "prix.txt").exists()


def test_consolidation_de_nuit_manquee_signalee_au_matin(g):
    """2.3 : si la consolidation de 03:30 n'a pas tourné, une alerte arrive et le point du matin le dit."""
    g.routines.regler("matin", actif=False)
    veille = (datetime.now(FUSEAU) - timedelta(days=1)).replace(hour=2, minute=0, second=0, microsecond=0)
    g.routines.surveiller_consolidation(veille)                     # début de la surveillance
    matin = veille + timedelta(hours=5)                              # 07:00 : 03:30 + 3 h est passé
    g.routines.declencher("consolidation")                           # encore en file depuis peu : patience
    g.routines.surveiller_consolidation(matin)
    assert not [m for m in messages_utilisateur(g) if m.startswith("ALERTE")]
    g.base.x("DELETE FROM file WHERE type='consolidation'")
    g.base.ecrire_etat("routine:matin:faits_depuis", veille.isoformat())
    g.routines.surveiller_consolidation(matin)
    alertes = [m for m in messages_utilisateur(g) if m.startswith("ALERTE")]
    assert len(alertes) == 1 and "n'a pas tourné" in alertes[0] and "03:30" in alertes[0]
    g.routines.surveiller_consolidation(matin + timedelta(hours=1))  # une seule alerte par nuit manquée
    assert len([m for m in messages_utilisateur(g) if m.startswith("ALERTE")]) == 1
    assert any("consolidation" in f and "n'a pas tourné" in f for f in g.routines.faits_du_matin(maintenant()))
    # La nuit suivante, elle a tourné : rien à signaler.
    g.base.ecrire_etat("derniere_consolidation", (matin + timedelta(hours=20, minutes=30)).isoformat())
    g.routines.surveiller_consolidation(matin + timedelta(days=1))
    assert len([m for m in messages_utilisateur(g) if m.startswith("ALERTE")]) == 1


def test_consolidation_en_echec_signalee(g):
    orch = g.orchestrateur()

    def panne(*a, **k):
        raise OSError("disque plein")
    orch.consolider = panne
    g.equipe.enfiler("consolidation", None, None)
    row = g.base.un("SELECT * FROM file WHERE type='consolidation'")
    g.base.x("UPDATE file SET essais=2 WHERE id=?", (row["id"],))
    orch._executer(g.base.un("SELECT * FROM file WHERE id=?", (row["id"],)))
    assert g.base.un("SELECT etat FROM file WHERE id=?", (row["id"],))["etat"] == "echec"
    alertes = [m for m in messages_utilisateur(g) if m.startswith("ALERTE")]
    assert len(alertes) == 1 and "a échoué" in alertes[0] and "disque plein" in alertes[0]
    assert g.base.un("SELECT resultat FROM routines_execs WHERE nom='consolidation' ORDER BY id DESC")["resultat"] \
        == "signale"
