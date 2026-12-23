"""Phase 8 : apprendre une tâche en la montrant dans Chrome, puis la faire refaire par un agent."""

import json

import pytest
from fastapi.testclient import TestClient

from guilde.web.serveur import creer_app

BRUT = [
    {"action": "aller", "url": "https://www.leboncoin.fr/messages"},
    {"action": "cliquer", "role": "lien", "libelle": "Rayan - RAM Corsair", "url": "https://www.leboncoin.fr/messages"},
    {"action": "aller", "url": "https://www.leboncoin.fr/messages/id/1"},
    {"action": "aller", "url": "https://www.leboncoin.fr/messages/id/1?x"},
    {"action": "ecrire", "role": "champ", "libelle": "Ecrire mon message", "texte": "Bonj", "url": "u"},
    {"action": "ecrire", "role": "champ", "libelle": "Ecrire mon message", "texte": "Bonjour, toujours dispo ?", "url": "u"},
    {"action": "ecrire", "role": "motdepasse", "libelle": "Mot de passe", "texte": "", "secret": True, "url": "u"},
    {"action": "cliquer", "role": "bouton", "libelle": "Envoyer mon message", "url": "u"},
    {"action": "inconnue"},
]


def test_nettoyage_et_texte(g):
    c = g.equipe.competences
    nom = c.enregistrer("Relancer un acheteur", "", BRUT)
    assert nom == "relancer-un-acheteur" and c.enregistrer("Relancer un acheteur", "", BRUT) == "relancer-un-acheteur-2"
    d = c.lire(nom)
    assert d["site"] == "leboncoin.fr"
    etapes = d["etapes"]
    assert [e["action"] for e in etapes] == ["aller", "cliquer", "ecrire", "ecrire", "cliquer"]
    assert etapes[1]["mene_a"] == "https://www.leboncoin.fr/messages/id/1?x"            # navigation rattachée au clic
    assert etapes[2]["texte"] == "Bonjour, toujours dispo ?"                               # dernière valeur seulement
    assert etapes[3]["texte"] == "[à demander à l'utilisateur]"                                   # jamais un secret
    t = c.texte(d)
    assert "2. cliquer lien \"Rayan - RAM Corsair\" → arrive sur" in t and "exemples" in t
    assert "Bonj»" not in t


def test_commande_slash_et_outils(g):
    import json as j
    from guilde.fiches import charger_agent
    from guilde.outils import ContexteTour
    c = g.equipe.competences
    c.enregistrer("relancer", "Relancer un acheteur", BRUT)
    g.equipe.publier("prive:majordome", "utilisateur", "/relancer Tony, 110 €")
    t = g.base.un("SELECT * FROM taches ORDER BY id DESC LIMIT 1")
    assert t["titre"] == "/relancer" and t["responsable"] == "majordome" and t["fil_origine"] == "prive:majordome"
    assert "competence_lire" in t["demande"] and "Tony, 110 €" in t["demande"]
    assert not g.base.un("SELECT 1 FROM file WHERE fil='prive:majordome' AND etat='attente'")      # pas de réponse en double
    g.equipe.publier("prive:majordome", "utilisateur", "/inconnue bonjour", cibles=[])
    assert g.base.un("SELECT texte FROM journal WHERE fil='prive:majordome' ORDER BY id DESC LIMIT 1")["texte"] == "/inconnue bonjour"
    ctx = ContexteTour(agent=charger_agent(g.cfg.donnees, "majordome"), tour=None, fil=g.fils.obtenir("prive:majordome"), portees=[])
    assert j.loads(g.outils.executer("competences", "{}", ctx))["competences"][0]["nom"] == "relancer"
    assert "Envoyer mon message" in j.loads(g.outils.executer("competence_lire", '{"nom": "relancer"}', ctx))["etapes"]


def test_apprentissage_recu_par_le_websocket_et_api(g):
    p = g.outils.navigateur
    jeton = p.nouveau_jeton()
    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as c:
        with c.websocket_connect("/api/navigateur/ws", headers={"origin": "chrome-extension://abc"}) as ws:
            ws.send_text(json.dumps({"jeton": jeton}))
            ws.receive_text()
            ws.send_text(json.dumps({"type": "enregistrement", "nom": "Relancer Rayan", "etapes": BRUT}))
            assert json.loads(ws.receive_text()) == {"type": "enregistre", "ok": True, "nom": "relancer-rayan"}
            ws.send_text(json.dumps({"type": "enregistrement", "nom": "vide", "etapes": []}))
            assert "aucune étape" in json.loads(ws.receive_text())["erreur"]
        assert "compétence « relancer-rayan » apprise" in g.base.un(
            "SELECT texte FROM journal WHERE fil='prive:majordome' ORDER BY id DESC LIMIT 1")["texte"]
        from guilde.web.acces import Acces
        code = Acces(g.base).creer_code("t")
        H = {"X-Guilde": "1"}
        c.post("/api/appairer", json={"code": code, "nom": "PC"}, headers=H)
        assert c.get("/api/competences").json()["competences"][0]["nom"] == "relancer-rayan"
        assert "Envoyer mon message" in c.get("/api/competences/relancer-rayan").json()["texte"]
        r = c.post("/api/competences/relancer-rayan", json={"nom": "Relancer un acheteur", "description": "Relance"}, headers=H).json()
        assert r["nom"] == "relancer-un-acheteur"
        assert c.delete("/api/competences/relancer-un-acheteur", headers=H).status_code == 200
        assert c.get("/api/competences").json()["competences"] == []
        assert c.get("/api/competences/../../etc").status_code in (400, 404)


def test_saisie_avant_et_apres_entree_comptee_une_fois(g):
    from guilde.competences import nom_propre
    brut = [{"action": "aller", "url": "https://www.leboncoin.fr/"},
            {"action": "ecrire", "role": "champ", "libelle": "Rechercher sur leboncoin", "texte": "velo pliant"},
            {"action": "entree", "role": "champ", "libelle": "Rechercher sur leboncoin"},
            {"action": "ecrire", "role": "champ", "libelle": "Rechercher sur leboncoin", "texte": "velo pliant"},
            {"action": "aller", "url": "https://www.leboncoin.fr/recherche?text=velo+pliant"}]
    e = g.equipe.competences.nettoyer(brut)
    assert [x["action"] for x in e] == ["aller", "ecrire", "entree"]
    assert e[2]["mene_a"] == "https://www.leboncoin.fr/recherche?text=velo+pliant"
    assert nom_propre("Rechercher une annonces intéressantes sur leboncoin") == "rechercher-une-annonces-interessantes"
    assert len(nom_propre("a" * 60)) == 40
