"""Phase 2 : salons, tours de parole, délégation, tableau des tâches, passations, relecture, garde-fous."""

import json
from datetime import datetime, timedelta

import pytest

from conftest import appel
from guilde import equipe as module_equipe
from guilde.app import initialiser
from guilde.cli import main
from guilde.fichiers import maintenant
from guilde.outils import ContexteTour


# --- outillage --------------------------------------------------------------

def qui(msgs) -> str:
    for nom in ("Chef", "Spécialiste 3D", "Relecteur", "Majordome"):
        if f"Tu es **{nom}**" in msgs[0]["content"]:
            return nom
    return "?"


def courant(msgs) -> tuple[str, list]:
    """Le dernier message reçu et ce qui a été fait depuis (appels d'outils et résultats)."""
    i = max(i for i, m in enumerate(msgs) if m["role"] == "user")
    return msgs[i]["content"], msgs[i + 1:]


def resultats(apres) -> list[dict]:
    return [json.loads(m["content"]) for m in apres if m["role"] == "tool"]


def rep(texte):
    return {"role": "assistant", "content": texte}


def outils(*appels):
    return {"role": "assistant", "content": "", "tool_calls": list(appels)}


def vider_file(g, maximum=80) -> list[tuple]:
    """Exécute la file comme l'orchestrateur (une génération à la fois), sans fil d'exécution."""
    fait = []
    for _ in range(maximum):
        r = g.base.un("SELECT * FROM file WHERE etat='attente' AND type IN ('tour','message') ORDER BY priorite, id LIMIT 1")
        if r is None:
            return fait
        g.base.x("UPDATE file SET etat='fini' WHERE id=?", (r["id"],))
        if g.equipe.peut_travailler(r["fil"]):
            g.moteur.tour(r["agent"], r["fil"])
            fait.append((r["agent"], r["fil"], r["priorite"]))
    raise AssertionError("la file ne se vide pas : boucle ?")


def textes(g, fil):
    return [(r["auteur"], r["texte"]) for r in g.base.tous("SELECT auteur, texte FROM journal WHERE fil=? AND type='message' ORDER BY id", (fil,))]


@pytest.fixture
def eq(g):
    for m in ("chef-de-projet", "specialiste-3d", "relecteur"):
        initialiser(g, m)
    g.fils.creer_salon("atelier", ["chef", "specialiste", "relecteur"], projet="drone")
    return g


# --- salons et tours de parole ---------------------------------------------------

def test_sans_mention_seul_l_animateur_repond(eq, faux):
    faux.repondre = lambda msgs, o: rep(f"{qui(msgs)} répond.")
    eq.equipe.publier("salon:atelier", "utilisateur", "Bonjour l'équipe")
    fait = vider_file(eq)
    assert fait == [("chef", "salon:atelier", 1)]


def test_mentions_et_tous(eq, faux):
    faux.repondre = lambda msgs, o: rep(f"{qui(msgs)} répond.")
    eq.equipe.publier("salon:atelier", "utilisateur", "@Spécialiste quelle buse ?")
    assert [a for a, _, _ in vider_file(eq)] == ["specialiste"]
    eq.equipe.publier("salon:atelier", "utilisateur", "@tous un avis ?")
    fait = vider_file(eq)
    assert [a for a, _, _ in fait] == ["specialiste", "relecteur", "chef"]   # l'animateur conclut
    assert [p for _, _, p in fait] == [1, 2, 2]
    dernier = faux.requetes[-1][-1]["content"]          # le chef voit les réponses précédentes
    assert "L'utilisateur : @tous un avis ?" in dernier and "Relecteur : Relecteur répond." in dernier
    assert "Spécialiste 3D : Spécialiste 3D répond." in dernier


def test_rien_dans_un_salon_n_est_pas_publie(eq, faux):
    faux.repondre = lambda msgs, o: rep("RIEN" if qui(msgs) != "Chef" else "C'est note.")
    eq.equipe.publier("salon:atelier", "utilisateur", "@tous merci, pas besoin de repondre")
    vider_file(eq)
    assert textes(eq, "salon:atelier")[1:] == [("agent:chef", "C'est note.")]


def test_une_politesse_d_agent_ne_reveille_personne(eq, faux):
    eq.equipe.publier("salon:atelier", "agent:relecteur", "Merci @specialiste pour cette selection.")
    assert vider_file(eq) == []
    eq.equipe.publier("salon:atelier", "agent:relecteur", "Merci @specialiste, peux-tu verifier le prix ?")
    assert [a for a, _, _ in vider_file(eq)] == ["specialiste"]


def test_le_debat_est_borne_puis_synthese(eq, faux):
    def ping_pong(msgs, o):
        q = qui(msgs)
        if q == "Chef":
            return rep("Synthèse : on garde la buse 0,4 en acier trempé.")
        return rep("@relecteur qu'en penses-tu ?" if q == "Spécialiste 3D" else "@specialiste et toi ?")
    faux.repondre = ping_pong
    eq.equipe.publier("salon:atelier", "utilisateur", "@specialiste @relecteur débattez de la buse")
    fait = vider_file(eq)
    agents = [a for a, _, _ in fait]
    assert len(agents) <= module_equipe.MAX_INTERVENTIONS + 2
    assert agents[-1] == "chef"                                       # l'animateur conclut
    journal = textes(eq, "salon:atelier")
    assert any(a == "guilde" and "fais la synthèse" in t for a, t in journal)


def test_cache_par_fil_on_n_ajoute_qu_a_la_fin(eq, faux):
    faux.repondre = lambda msgs, o: rep(f"{qui(msgs)} répond.")
    for t in ("Bonjour", "@specialiste une question", "Merci @chef", "@tous fin"):
        eq.equipe.publier("salon:atelier", "utilisateur", t)
        vider_file(eq)
    du_chef = [r for r in faux.requetes if qui(r) == "Chef"]
    for avant, apres in zip(du_chef, du_chef[1:]):
        assert apres[: len(avant)] == avant
    assert "Tu es dans le salon « atelier » du projet drone." in du_chef[0][1]["content"]


# --- délégation, passation, relecture -----------------------------------------------

def scenario_fiche(verdicts=("ok",)):
    verdicts = list(verdicts)

    def repondre(msgs, o):
        q = qui(msgs)
        recu, apres = courant(msgs)
        res = resultats(apres)
        if q == "Chef":
            if "est terminée" in recu:
                return rep("L'utilisateur, la fiche est prête : fiche-petg-cf.md. Suite : à toi de l'essayer.")
            if not res and "fiche" in recu:
                return outils(appel("deleguer", agent="specialiste", titre="Fiche PETG-CF",
                                    demande="Écris une fiche de réglages PETG-CF pour la CC2.",
                                    criteres="températures, vitesses, séchage", importance="haute"))
            return rep("Spécialiste 3D s'en occupe (T-1). Suite : je te préviens.")
        if q == "Spécialiste 3D":
            if not res:
                return outils(appel("ecrire_fichier", chemin="fiche-petg-cf.md",
                                    contenu="# PETG-CF\n- Buse 250-260 °C\n- Plateau 80 °C\n- Séchage 65 °C, 6 h\n"))
            if len(res) == 1:
                return outils(appel("passer_la_main", fait="Fiche écrite", fichiers=["fiche-petg-cf.md"],
                                    preuves="valeurs du fabricant", problemes="", prochain="demandeur"))
            return rep("Passation faite.")
        if q == "Relecteur":
            if not res:
                return outils(appel("lire_fichier", chemin="fiche-petg-cf.md"))
            if len(res) == 1:
                v = verdicts.pop(0)
                return outils(appel("relire", verdict=v, remarques="RAS" if v == "ok" else "ajoute la ventilation"))
            return rep("Relu.")
        return rep("?")
    return repondre


def test_delegation_relecture_et_compte_rendu(eq, faux):
    faux.repondre = scenario_fiche()
    eq.equipe.publier("salon:atelier", "utilisateur", "Il me faut une fiche de réglages PETG-CF")
    fait = vider_file(eq)
    assert [(a, f) for a, f, _ in fait] == [("chef", "salon:atelier"), ("specialiste", "tache:1"),
                                             ("relecteur", "tache:1"), ("chef", "salon:atelier")]
    t = eq.equipe.tache(1)
    assert t["statut"] == "terminee" and t["relue"] == 1 and t["passations"] == 1
    evts = [h["evenement"] for h in eq.equipe.historique(1)]
    assert evts == ["creation", "passation", "relecture_demandee", "relecture", "terminee"]
    passation = eq.equipe.historique(1)[1]["details"]
    assert passation["fichiers"] == ["fiche-petg-cf.md"] and passation["vers"] == "chef"
    assert (eq.cfg.donnees / "projets" / "drone" / "partage" / "fiche-petg-cf.md").exists()
    salon = textes(eq, "salon:atelier")
    assert any(a == "guilde" and "T-1 « Fiche PETG-CF » confiée à Spécialiste 3D" in x for a, x in salon)
    assert any(a == "guilde" and "relue et validée par Relecteur" in x for a, x in salon)
    assert salon[-1] == ("agent:chef", "L'utilisateur, la fiche est prête : fiche-petg-cf.md. Suite : à toi de l'essayer.")
    assert eq.base.un("SELECT COUNT(*) AS n FROM audit WHERE outil='passer_la_main'")["n"] == 1


def test_relecture_a_reprendre_puis_ok(eq, faux):
    faux.repondre = scenario_fiche(verdicts=("a_reprendre", "ok"))
    eq.equipe.publier("salon:atelier", "utilisateur", "Il me faut une fiche de réglages PETG-CF")
    vider_file(eq)
    evts = [h["evenement"] for h in eq.equipe.historique(1)]
    assert evts == ["creation", "passation", "relecture_demandee", "relecture", "passation",
                    "relecture_demandee", "relecture", "terminee"]
    assert eq.equipe.tache(1)["statut"] == "terminee"
    assert any("ajoute la ventilation" in x for _, x in textes(eq, "tache:1"))


def test_boucle_entre_deux_agents_bloquee(eq, faux):
    n = eq.equipe.creer_tache("Patate chaude", "à faire", "specialiste", "chef", "salon:atelier")
    for de, vers in [("specialiste", "relecteur"), ("relecteur", "specialiste"),
                     ("specialiste", "relecteur"), ("relecteur", "specialiste")]:
        r = eq.equipe.passation(n, de, "rien", [], "", "", vers)
    assert r["statut"] == "bloquee" and "allers-retours" in r["raison"]
    assert any("ALERTE : T-1" in x for _, x in textes(eq, "salon:atelier"))


def test_garde_fous_creation(eq):
    e = eq.equipe
    with pytest.raises(ValueError):
        e.creer_tache("x", "y", "chef", "chef", "salon:atelier")                      # soi-même
    e.regler_etat("relecteur", "inactif")
    with pytest.raises(ValueError):
        e.creer_tache("x", "y", "relecteur", "chef", "salon:atelier")                 # indisponible
    n = e.creer_tache("a", "b", "specialiste", "chef", "salon:atelier")
    for _ in range(module_equipe.MAX_PROFONDEUR):
        n = e.creer_tache("a", "b", "chef" if e.tache(n)["responsable"] == "specialiste" else "specialiste",
                          e.tache(n)["responsable"], f"tache:{n}", parent=n)
    with pytest.raises(ValueError, match="cascade"):
        e.creer_tache("a", "b", "chef" if e.tache(n)["responsable"] == "specialiste" else "specialiste",
                      e.tache(n)["responsable"], f"tache:{n}", parent=n)
    with pytest.raises(ValueError, match="passation incomplète"):
        e.passation(1, "specialiste", "", [], "", "", "demandeur")
    with pytest.raises(ValueError, match="responsabilité"):
        e.passation(1, "chef", "fait", [], "", "", "demandeur")
    # « l'utilisateur » écrit avec une majuscule par l'agent : c'est bien le demandeur, la tâche lui revient
    p = e.creer_tache("Pour l'utilisateur", "x", "specialiste", "utilisateur", "prive:specialiste")
    e.passation(p, "specialiste", "fait", [], "", "", "L'utilisateur")
    assert next(h for h in e.historique(p) if h["evenement"] == "passation")["details"]["vers"] == "utilisateur"


def test_delai_et_budget(eq):
    e = eq.equipe
    a = e.creer_tache("Lente", "x", "specialiste", "chef", "salon:atelier")
    b = e.creer_tache("Gourmande", "x", "specialiste", "chef", "salon:atelier")
    passe = (datetime.fromisoformat(maintenant()) - timedelta(minutes=1)).isoformat(timespec="seconds")
    eq.base.x("UPDATE taches SET echeance=? WHERE id=?", (passe, a))
    e.compter_tokens(b, module_equipe.BUDGET_TOKENS + 1)
    assert sorted(e.verifier_gardes()) == [a, b]
    assert e.tache(a)["raison_blocage"] == "délai dépassé" and "budget" in e.tache(b)["raison_blocage"]
    assert not e.peut_travailler(f"tache:{a}")
    e.relancer(a, "prends ton temps")
    assert e.tache(a)["statut"] == "en_cours" and e.peut_travailler(f"tache:{a}")


def test_utilisateur_confie_une_tache_directement(eq, faux):
    faux.repondre = scenario_fiche()
    n = eq.equipe.creer_tache("Fiche PETG-CF", "Écris la fiche", "specialiste", "utilisateur", "prive:specialiste",
                              importance="normale")
    vider_file(eq)
    t = eq.equipe.tache(n)
    assert t["statut"] == "terminee" and t["relue"] == 0      # importance normale : pas de relecture
    assert any(a == "guilde" and "est terminée par Spécialiste 3D" in x for a, x in textes(eq, "prive:specialiste"))


# --- messages privés entre agents ------------------------------------------------------

def test_question_privee_et_reponse_renvoyee(eq, faux):
    eq.fils.creer_salon("bureau", ["chef"])          # le spécialiste n'y est pas : le chef lui écrit en privé

    def repondre(msgs, o):
        q = qui(msgs)
        recu, apres = courant(msgs)
        if q == "Chef":
            if "Réponse de Spécialiste 3D" in recu:
                return rep("L'utilisateur : d'après Spécialiste 3D, 65 °C pendant 6 h.")
            if not resultats(apres):
                return outils(appel("ecrire_a", agent="specialiste", message="Combien de temps sécher le PETG-CF ?"))
            return rep("Je me renseigne.")
        return rep("65 °C pendant 6 h.")
    faux.repondre = repondre
    eq.equipe.publier("salon:bureau", "utilisateur", "Combien de temps sécher le PETG-CF ?")
    fait = vider_file(eq)
    assert [(a, f) for a, f, _ in fait] == [("chef", "salon:bureau"), ("specialiste", "dm:chef~specialiste"),
                                             ("chef", "salon:bureau")]
    assert textes(eq, "dm:chef~specialiste") == [("agent:chef", "Combien de temps sécher le PETG-CF ?"),
                                                 ("agent:specialiste", "65 °C pendant 6 h.")]
    assert textes(eq, "salon:bureau")[-1] == ("agent:chef", "L'utilisateur : d'après Spécialiste 3D, 65 °C pendant 6 h.")


def test_tout_le_texte_du_tour_est_publie(eq, faux):
    reponses = iter([{"role": "assistant", "content": "**Chef** : La fiche est prête : fiche.md.",
                      "tool_calls": [appel("maj_fil_rouge", prochaine_action="attendre l'utilisateur")]},
                     rep("Suite : j'attends ta réponse.")])
    faux.repondre = lambda msgs, o: next(reponses)
    eq.equipe.publier("salon:atelier", "utilisateur", "Où en est la fiche ?")
    vider_file(eq)
    assert textes(eq, "salon:atelier")[-1] == ("agent:chef",
                                               "La fiche est prête : fiche.md.\n\nSuite : j'attends ta réponse.")


def test_pas_de_question_privee_a_un_membre_du_salon(eq):
    with pytest.raises(ValueError, match="dans ce salon"):
        eq.equipe.ecrire_a("chef", "specialiste", "et toi ?", "salon:atelier")


def test_trop_de_questions_privees(eq):
    for i in range(module_equipe.MAX_QUESTIONS_DM):
        eq.equipe.ecrire_a("chef", "specialiste", f"question {i} ?", "prive:chef")
    with pytest.raises(ValueError, match="trop d'échanges"):
        eq.equipe.ecrire_a("chef", "specialiste", "encore ?", "prive:chef")


# --- cloisonnement ---------------------------------------------------------------------

def test_ce_qui_se_dit_dans_un_projet_reste_dans_ce_projet(eq, faux):
    eq.fils.creer_salon("cuisine", ["chef"], projet="cuisine")
    reponses = iter([outils(appel("noter_souvenir", texte="Le châssis du drone est en carbone 3 mm",
                                  type="fait", portee="ici")),
                     rep("Noté."),
                     outils(appel("chercher_souvenirs", requete="châssis carbone")),
                     outils(appel("chercher_conversations", requete="châssis carbone")),
                     rep("Je n'ai rien là-dessus.")])
    faux.repondre = lambda msgs, o: next(reponses)
    eq.equipe.publier("salon:atelier", "utilisateur", "Le châssis du drone sera en carbone 3 mm")
    vider_file(eq)
    assert eq.souvenirs.lire("projet:drone")[0].texte.startswith("Le châssis")
    eq.equipe.publier("salon:cuisine", "utilisateur", "Et le châssis carbone ?")
    vider_file(eq)
    res = resultats(faux.requetes[-1][-5:])
    assert res[0]["souvenirs"] == [] and all(x["fil"] == "salon:cuisine" for x in res[1]["extraits"])
    contexte_cuisine = json.dumps(faux.requetes[-1], ensure_ascii=False)
    assert "carbone 3 mm\"" not in contexte_cuisine.replace("Et le châssis carbone ?", "")
    assert eq.fils.portees(eq.fils.obtenir("salon:cuisine"), "chef") == ["moi", "agent:chef", "projet:cuisine"]


# --- cartes de validation, audit, arrêt -------------------------------------------------

def ctx(eq, agent="specialiste", fil="salon:atelier", externe=False):
    f = eq.fils.obtenir(fil)
    return ContexteTour(agent=eq.moteur.agent(agent), tour=None, fil=f, portees=eq.fils.portees(f, agent),
                        externe=externe)


def test_carte_de_validation_avant_suppression(eq):
    c = ctx(eq)
    eq.outils.executer("ecrire_fichier", json.dumps({"chemin": "a.md", "contenu": "x"}), c)
    eq.outils.executer("ecrire_fichier", json.dumps({"chemin": "b.md", "contenu": "y"}), c)
    dossier = eq.cfg.donnees / "projets" / "drone" / "partage"
    res = json.loads(eq.outils.executer("supprimer_fichier", json.dumps({"chemin": "a.md"}), c))
    assert res["en_attente_validation"] == "V-1" and (dossier / "a.md").exists()
    assert any("Carte de validation V-1" in x for _, x in textes(eq, "salon:atelier"))
    eq.decider(1, "modifier", {"chemin": "b.md"})                      # L'utilisateur corrige la cible
    assert (dossier / "a.md").exists() and not (dossier / "b.md").exists()
    assert eq.base.un("SELECT priorite FROM file WHERE agent='specialiste' AND fil='salon:atelier'")["priorite"] == 2
    json.loads(eq.outils.executer("supprimer_fichier", json.dumps({"chemin": "a.md"}), c))
    eq.decider(2, "refuser")
    assert (dossier / "a.md").exists()
    with pytest.raises(ValueError, match="déjà décidée"):
        eq.decider(2, "confirmer")


def test_toujours_autoriser_sauf_contenu_externe(eq):
    c = ctx(eq)
    dossier = eq.cfg.donnees / "projets" / "drone" / "partage"
    for nom in ("a.md", "b.md", "c.md"):
        eq.outils.executer("ecrire_fichier", json.dumps({"chemin": nom, "contenu": "x"}), c)
    eq.outils.executer("supprimer_fichier", json.dumps({"chemin": "a.md"}), c)
    eq.decider(1, "toujours")
    assert not (dossier / "a.md").exists() and len(eq.validations.regles()) == 1
    res = json.loads(eq.outils.executer("supprimer_fichier", json.dumps({"chemin": "b.md"}), c))
    assert res == {"ok": True, "supprime": "b.md"}                     # règle appliquée
    res = json.loads(eq.outils.executer("supprimer_fichier", json.dumps({"chemin": "c.md"}), ctx(eq, externe=True)))
    assert "en_attente_validation" in res and (dossier / "c.md").exists()   # jamais avec du contenu externe
    eq.validations.retirer_regle(1)
    assert eq.validations.regle("specialiste", "supprimer_fichier") is None


def test_dossier_partage_protege(eq):
    res = json.loads(eq.outils.executer("lire_fichier", json.dumps({"chemin": "../../../moi/souvenirs.jsonl"}), ctx(eq)))
    assert "hors du dossier partagé" in res["erreur"]


def test_annuaire_classe_par_besoin(eq):
    cartes = eq.equipe.annuaire("réglages de tranchage PETG", sauf="chef")
    assert cartes[0]["id"] == "specialiste" and "chef" not in [c["id"] for c in cartes]
    assert eq.equipe.relecteur(set()) == "relecteur"


def test_agent_en_pause_et_arret_global(eq, faux):
    import time
    faux.repondre = lambda msgs, o: rep(f"{qui(msgs)} répond.")
    eq.equipe.regler_etat("chef", "pause")
    orch = eq.orchestrateur()
    orch.demarrer()
    try:
        eq.equipe.publier("salon:atelier", "utilisateur", "Bonjour")
        time.sleep(0.5)
        assert textes(eq, "salon:atelier")[-1][0] == "utilisateur"              # en pause : rien ne part
        from guilde.orchestrateur import regler_arret_global
        regler_arret_global(eq.base, True)
        eq.equipe.regler_etat("chef", "actif")
        time.sleep(0.5)
        assert textes(eq, "salon:atelier")[-1][0] == "utilisateur"              # arrêt global : rien non plus
        regler_arret_global(eq.base, False)
        eq.equipe.reveil()
        assert orch.attendre_calme(delai=5)
        assert textes(eq, "salon:atelier")[-1] == ("agent:chef", "Chef répond.")
    finally:
        orch.arreter()


# --- terminal ------------------------------------------------------------------------

def test_commandes_equipe_du_terminal(g, monkeypatch, capsys, faux):
    monkeypatch.setenv("GUILDE_DONNEES", str(g.cfg.donnees))
    assert main(["agent", "nouveau", "chef", "--modele", "chef-de-projet"]) == 0
    assert main(["agent", "nouveau", "specialiste", "--modele", "specialiste-3d"]) == 0
    assert main(["agent", "nouveau", "majordome2", "--copie", "majordome"]) == 0
    assert "id: majordome2" in (g.cfg.donnees / "agents" / "majordome2" / "fiche.md").read_text()
    assert main(["salon", "creer", "atelier", "--membres", "chef,specialiste", "--projet", "drone"]) == 0
    assert main(["tache", "creer", "Fiche PETG", "--pour", "specialiste", "--demande", "Écris-la"]) == 0
    assert main(["agent", "pause", "majordome2"]) == 0
    assert main(["agents"]) == 0
    sortie = capsys.readouterr().out
    assert "majordome2" in sortie and "pause" in sortie
    assert main(["taches"]) == 0 and "T-1" in capsys.readouterr().out
    assert main(["tache", "1"]) == 0 and "creation" in capsys.readouterr().out
    assert main(["fils"]) == 0 and "tache:1" in capsys.readouterr().out
    assert main(["lire", "tache:1"]) == 0 and "Nouvelle tâche T-1" in capsys.readouterr().out
    assert main(["fil-rouge", "salon:atelier"]) == 0
    assert main(["stop"]) == 0 and main(["etat"]) == 0 and "ARRÊT GLOBAL" in capsys.readouterr().out
    assert main(["reprendre"]) == 0
    assert main(["tache", "annuler", "1"]) == 0
    assert main(["validations"]) == 0 and main(["regles"]) == 0 and main(["audit"]) == 0
    assert main(["salon", "creer", "atelier", "--membres", "chef"]) == 1       # existe déjà : message clair


# --- robustesse face au modèle ---------------------------------------------------------

def test_appel_coupe_jamais_garde(eq, faux):
    from guilde.llm import Reponse
    etapes = iter(["coupe", "ok", "fin"])

    def discuter(messages, outils=None, reglage="courant", max_tokens=None, sur_texte=None, annulation=None,
                 slot=None):
        faux.requetes.append(json.loads(json.dumps(messages)))
        e = next(etapes)
        if e == "coupe":
            casse = {"id": "c1", "type": "function", "function": {"name": "ecrire_fichier",
                                                                  "arguments": '{"chemin": "a.md", "contenu": "# Tr'}}
            return Reponse({"role": "assistant", "content": "", "tool_calls": [casse]}, "length", {}, 0.1)
        if e == "ok":
            return Reponse(outils_(appel("ecrire_fichier", chemin="a.md", contenu="court")), "tool_calls", {}, 0.1)
        return Reponse(rep("Fichier écrit."), "stop", {}, 0.1)
    outils_ = outils
    faux.discuter = discuter
    eq.equipe.publier("prive:specialiste", "utilisateur", "Écris a.md")
    vider_file(eq)
    stockes = [json.loads(m) for m in eq.base.messages("specialiste", "prive:specialiste")]
    assert not any('"# Tr' in (a["function"]["arguments"]) for m in stockes for a in m.get("tool_calls") or [])
    assert any(m["role"] == "user" and "coupée ou mal formée (ecrire_fichier)" in m["content"] for m in stockes)
    assert (eq.cfg.donnees / "agents" / "specialiste" / "partage" / "a.md").read_text() == "court"


def test_echec_definitif_bloque_la_tache_et_previent(eq, faux):
    import time

    def panne(*a, **k):
        raise RuntimeError("le modèle déraille")
    faux.repondre = panne
    n = eq.equipe.creer_tache("Fragile", "x", "specialiste", "chef", "salon:atelier")
    orch = eq.orchestrateur()
    orch.demarrer()
    try:
        fin = time.monotonic() + 15
        while eq.equipe.tache(n)["statut"] != "bloquee" and time.monotonic() < fin:
            time.sleep(0.1)
    finally:
        orch.arreter()
    t = eq.equipe.tache(n)
    assert t["statut"] == "bloquee" and "n'a pas pu continuer. Un problème inattendu" in t["raison_blocage"]
    assert any("ALERTE : T-1" in x for _, x in textes(eq, "salon:atelier"))


def test_un_slot_par_conversation_le_moins_recent_est_recycle(eq, faux):
    m = eq.moteur
    # 4 places sur le serveur : 3 pour les agents, la dernière pour les appels annexes (images, moteur CAO…).
    assert [m.slot(a, f"prive:{a}") for a in ("chef", "specialiste", "relecteur")] == [0, 1, 2]
    assert m.slot("majordome", "prive:majordome") == 0               # 4e conversation : prend le moins récent
    assert m.slot("specialiste", "prive:specialiste") == 1          # toujours le même slot
    assert m.slot("chef", "salon:atelier") == 2
    assert not m.en_slot("chef", "prive:chef") and m.en_slot("chef", "salon:atelier")
    faux.repondre = lambda msgs, o: rep("ok")
    eq.equipe.publier("salon:atelier", "utilisateur", "Bonjour")
    vider_file(eq)
    assert faux.slots[-1] == 2 and 3 not in faux.slots
    m.oublier_slots()
    assert not m.en_slot("chef", "salon:atelier")


def test_responsable_relance_puis_tache_bloquee(eq, faux):
    faux.repondre = lambda msgs, o: rep("Je regarde…")          # ne passe jamais la main
    n = eq.equipe.creer_tache("Lente", "x", "specialiste", "chef", "salon:atelier")
    orch = eq.orchestrateur()
    orch.demarrer()
    try:
        import time
        fin = time.monotonic() + 15
        while eq.equipe.tache(n)["statut"] != "bloquee" and time.monotonic() < fin:
            time.sleep(0.1)
    finally:
        orch.arreter()
    assert eq.equipe.tache(n)["statut"] == "bloquee" and "relances" in eq.equipe.tache(n)["raison_blocage"]
    assert sum("n'est pas terminée" in x for _, x in textes(eq, f"tache:{n}")) == module_equipe.RELANCES


def test_tour_plante_puis_relance(eq, faux):
    """Un tour de tâche qui plante après avoir lu ses messages (ex. enregistrement final) ne laisse pas
    la tâche en plan : le nouvel essai n'a rien à lire, mais relance quand même le responsable."""
    faux.repondre = lambda msgs, o: rep("Je regarde…")
    vrai = eq.moteur.depot.enregistrer
    etat = {"n": 0}

    def enregistrer(message):
        etat["n"] += 1
        if etat["n"] == 1 and "tache:" in message:
            raise RuntimeError("panne passagère")
        return vrai(message)
    eq.moteur.depot.enregistrer = enregistrer
    n = eq.equipe.creer_tache("Fragile", "x", "specialiste", "chef", "salon:atelier")
    orch = eq.orchestrateur()
    orch.demarrer()
    try:
        import time
        fin = time.monotonic() + 15
        # La relance est écrite avant que l'agent relancé ait fini son tour : attendre les deux.
        while (etat["n"] < 2 or not any("n'est pas terminée" in x for _, x in textes(eq, f"tache:{n}"))) \
                and time.monotonic() < fin:
            time.sleep(0.1)
    finally:
        orch.arreter()
    assert etat["n"] > 1 and any("n'est pas terminée" in x for _, x in textes(eq, f"tache:{n}"))


def test_cartes_retirees_quand_la_tache_se_termine(eq):
    n = eq.equipe.creer_tache("T", "x", "specialiste", "chef", "salon:atelier")
    v = eq.validations.demander("specialiste", f"tache:{n}", "supprimer_fichier", "{}", "supprimer x")
    eq.equipe.annuler(n)
    assert eq.base.un("SELECT etat FROM validations WHERE id=?", (v,))["etat"] == "expiree"
    assert eq.validations.en_attente() == []


def _tache_ouverte(g):
    n = g.equipe.creer_tache("Fiche", "Écris la fiche", "specialiste", "chef", "prive:chef")
    return n, f"tache:{n}"


def test_un_appel_ecrit_comme_du_texte_est_signale(eq):
    """Vu en vrai : l'agent écrit passer_la_main(fait="…") dans son message. La relance doit dire que rien n'est parti."""
    g, e = eq, eq.equipe
    n, fil = _tache_ouverte(g)
    e.suivre_tache("specialiste", fil, len(e.historique(n)), 'passer_la_main(fait="La fiche est prête", fichiers=["f.md"])')
    dernier = g.base.un("SELECT texte FROM journal WHERE fil=? AND auteur='guilde' ORDER BY id DESC", (fil,))["texte"]
    assert "RIEN N'EST PARTI" in dernier and "passer_la_main" in dernier


def test_attendre_un_collegue_n_est_pas_rester_en_plan(eq):
    """Le responsable qui a posé une question ou confié une partie attend la réponse : pas de relance, pas de blocage."""
    g, e = eq, eq.equipe
    n, fil = _tache_ouverte(g)
    relances = lambda: e.base.lire_etat(f"relances:{n}", 0)
    e.ecrire_a("specialiste", "chef", "Quelle matière ?", fil)
    assert e.attend(n, "specialiste")
    e.suivre_tache("specialiste", fil, len(e.historique(n)))
    assert relances() == 0
    e.publier("dm:chef~specialiste", "agent:chef", "PETG.")                     # la réponse le réveille dans sa tâche
    assert not e.attend(n, "specialiste")
    assert g.base.un("SELECT 1 FROM file WHERE agent='specialiste' AND fil=? AND etat='attente'", (fil,))
    e.suivre_tache("specialiste", fil, len(e.historique(n)))
    assert relances() == 1                                                      # plus rien à attendre : la relance revient
    m = e.creer_tache("Relire", "Relis", "relecteur", "specialiste", fil, parent=n)
    e.suivre_tache("specialiste", fil, len(e.historique(n)))
    assert relances() == 1
    e.bloquer(m, "essai")                                                       # la sous-tâche ne rendra rien : il reprend la main
    r = g.base.un("SELECT texte FROM journal WHERE fil=? ORDER BY id DESC LIMIT 1", (fil,))
    assert "est bloquée" in r["texte"] and not e.attend(n, "specialiste")


def test_mention_dans_une_tache_devient_une_question(eq):
    g, e = eq, eq.equipe
    n, fil = _tache_ouverte(g)
    e.suivre_tache("specialiste", fil, len(e.historique(n)), "@chef quelle buse ?", externe=True)
    q = g.base.un("SELECT meta FROM journal WHERE fil='dm:chef~specialiste' AND auteur='agent:specialiste'")
    assert json.loads(q["meta"])["question"] and json.loads(q["meta"])["externe"]     # la marque suit la question
    assert e.attend(n, "specialiste") and e.base.lire_etat(f"relances:{n}", 0) == 0
    e.echec("chef", "dm:chef~specialiste", "panne")                              # le collègue ne peut pas répondre : on le sait
    assert not e.attend(n, "specialiste")


def test_mention_de_tous_ne_pose_pas_de_question(eq):
    g, e = eq, eq.equipe
    n, fil = _tache_ouverte(g)
    e.suivre_tache("specialiste", fil, len(e.historique(n)), "@tous une idée ?")
    assert e.base.lire_etat(f"relances:{n}", 0) == 1


def _tache(eq, agent="specialiste"):
    return eq.equipe.creer_tache("Invitation", "Écris-la", agent, "chef", "salon:atelier")


def test_bloquer_en_attendant_un_collegue_jamais_interroge(eq):
    """« J'attends la réponse de Majordome » sans rien lui avoir demandé : l'agent est prévenu une fois, l'utilisateur n'est pas dérangé."""
    from guilde.outils import ContexteTour
    n = _tache(eq)
    ctx = ContexteTour(agent=eq.moteur.agent("specialiste"), tour=1, fil=eq.fils.obtenir(f"tache:{n}"), portees=[])
    bloquer = lambda: json.loads(eq.outils.executer("maj_tache", json.dumps(
        {"bloquee": True, "note": "En attente de la réponse de Majordome sur la date."}), ctx))
    r = bloquer()
    assert 'ecrire_a(agent="majordome"' in r["erreur"] and eq.equipe.tache(n)["statut"] != "bloquee"
    eq.equipe.ecrire_a("specialiste", "majordome", "Quelle date ?", f"tache:{n}")
    assert "inutile de bloquer" in bloquer()["erreur"]                      # vraiment demandé : il attend, c'est tout
    m = _tache(eq)
    ctx = ContexteTour(agent=eq.moteur.agent("specialiste"), tour=2, fil=eq.fils.obtenir(f"tache:{m}"), portees=[])
    assert "erreur" in bloquer() and bloquer()["statut"] == "bloquee"        # il insiste : l'utilisateur décide


def test_tache_qui_cite_une_autre_l_attend_et_relecture_annoncee(eq):
    from guilde.outils import ContexteTour
    ctx = ContexteTour(agent=eq.moteur.agent("chef"), tour=1, fil=eq.fils.obtenir("salon:atelier"), portees=[])
    def deleguer(**a):
        return json.loads(eq.outils.executer("deleguer", json.dumps(a), ctx))
    a = deleguer(agent="specialiste", titre="Rédiger", demande="Écris invitation.md")
    b = deleguer(agent="majordome", titre="Relire", demande=f"Relis invitation.md, écrit dans {a['tache']}")
    n = int(b["tache"][2:])
    assert eq.equipe.attentes(n) and a["tache"] in b["info"]
    assert not eq.base.un("SELECT 1 FROM file WHERE fil=?", (f"tache:{n}",))         # elle n'est pas partie
