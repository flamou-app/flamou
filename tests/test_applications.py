"""Applications de ce PC (Forge) : parler à un agent de Guilde avec un jeton, depuis leur propre interface."""

import os

from fastapi.testclient import TestClient

from guilde.web import applications
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}


def test_forge_parle_a_un_agent_branche(g, faux):
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "Je regarde le projet ouvert dans Forge."}
    (g.cfg.donnees / "outils-mcp.yaml").write_text("forge:\n  url: http://127.0.0.1:9/mcp/\n  agents: [majordome, fantome]\n")
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        jeton = (applications.dossier() / "jeton-forge").read_text().strip()
        assert os.name == "nt" or oct((applications.dossier() / "jeton-forge").stat().st_mode)[-3:] == "600"
        assert c.get("/api/externe/agents").status_code == 401                               # sans jeton
        assert c.get("/api/externe/agents", headers={"X-Guilde-Jeton": "faux"}).status_code == 401
        J = {**H, "X-Guilde-Jeton": jeton}
        agents = {a["id"]: a for a in c.get("/api/externe/agents", headers=J).json()["agents"]}
        assert "fantome" not in agents and agents["majordome"]["local"]                      # l'agent inconnu est ignoré
        assert agents["majordome"]["outils_forge"] and set(agents) == set(g.equipe.agents())   # toute l'équipe, branchés marqués
        assert c.post("/api/externe/messages", json={"agent": "fantome", "texte": "x"}, headers=J).status_code == 403
        r = c.post("/api/externe/messages", json={"agent": "majordome", "texte": "Oriente la pièce",
                                                   "contexte": "projet ouvert : « Support » (v3)"}, headers=J).json()
        avant = c.get("/api/externe/reponse", params={"agent": "majordome", "apres": r["id"]}, headers=J).json()
        assert avant["occupe"] and avant["messages"] == []
        g.moteur.traiter_message("majordome", "Oriente la pièce", 1)
        g.base.x("UPDATE file SET etat='fini'")
        apres = c.get("/api/externe/reponse", params={"agent": "majordome", "apres": r["id"]}, headers=J).json()
        assert not apres["occupe"] and apres["messages"][-1]["texte"] == "Je regarde le projet ouvert dans Forge."
        # Dans Guilde, le message apparaît dans la conversation privée, marqué « depuis Forge ».
        m = next(x for x in c.get("/api/fils/prive:majordome/messages").json().get("messages", []) if x["id"] == r["id"]) \
            if c.get("/api/moi").status_code == 200 else None
        texte = g.base.un("SELECT texte, meta FROM journal WHERE id=?", (r["id"],))
        assert "[Forge] projet ouvert" in texte["texte"] and '"via": "forge"' in texte["meta"]
        assert m is None or m["via"] == "forge"


def test_forge_voit_et_decide_les_cartes(g, faux, monkeypatch):
    (g.cfg.donnees / "outils-mcp.yaml").write_text("forge:\n  url: http://127.0.0.1:9/mcp/\n  agents: [majordome]\n")
    n = g.validations.demander("majordome", "prive:majordome", "noter_souvenir", "{}", "copier le G-code sur l'imprimante")
    achat = g.validations.demander("majordome", "prive:majordome", "nav_cliquer", "{}", "payer 12 €", {"genre": "achat"})
    decides = []
    monkeypatch.setattr(g, "decider", lambda k, d, a=None: decides.append((k, d)) or {"etat": "confirmee"})
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        J = {**H, "X-Guilde-Jeton": (applications.dossier() / "jeton-forge").read_text().strip()}
        cartes = c.get("/api/externe/reponse", params={"agent": "majordome"}, headers=J).json()["cartes"]
        assert [(x["id"], x["dans_guilde"]) for x in cartes] == [(n, False), (achat, True)]
        assert c.post(f"/api/externe/validations/{achat}", json={"agent": "majordome", "decision": "confirmer"}, headers=J).status_code == 403
        assert c.post(f"/api/externe/validations/{n}", json={"agent": "majordome", "decision": "toujours"}, headers=J).status_code == 400
        assert c.post(f"/api/externe/validations/{n}", json={"agent": "fantome", "decision": "refuser"}, headers=J).status_code == 403
        assert c.post(f"/api/externe/validations/{n}", json={"agent": "majordome", "decision": "confirmer"}, headers=H).status_code == 401
        assert c.post(f"/api/externe/validations/{n}", json={"agent": "majordome", "decision": "confirmer"}, headers=J).json()["etat"] == "confirmee"
    assert decides == [(n, "confirmer")]


def test_forge_arrete_l_agent(g, faux):
    (g.cfg.donnees / "outils-mcp.yaml").write_text("forge:\n  url: http://127.0.0.1:9/mcp/\n  agents: [majordome]\n")
    from conftest import appel
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "", "tool_calls": [appel("carnet", action="lire")]}
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        J = {**H, "X-Guilde-Jeton": (applications.dossier() / "jeton-forge").read_text().strip()}
        g.equipe.publier("prive:majordome", "utilisateur", "Travaille longtemps")
        # En attente : retiré de la file, sans rien relancer ensuite.
        assert c.post("/api/externe/arreter", json={"agent": "majordome"}, headers=J).json()["ok"]
        assert not g.base.un("SELECT 1 FROM file WHERE fil='prive:majordome' AND etat='attente'")
        # En cours : l'orchestrateur est prévenu par un drapeau, il coupe et clôt le tour.
        g.base.x("INSERT INTO file(type, agent, fil, priorite, etat, cree_le, maj_le) VALUES('message','majordome',"
                 "'prive:majordome',1,'en_cours','x','x')")
        c.post("/api/externe/arreter", json={"agent": "majordome"}, headers=J)
        assert g.base.lire_etat("interrompre:prive:majordome")
    # Clôture : les appels qu'il allait lancer reçoivent « pas fait », le tour est fini, rien ne reprend.
    from guilde.agent import appels_en_suspens
    from guilde.agent import ecrire
    g.base.x("INSERT INTO tours(agent, fil, etat, debut) VALUES('majordome','prive:majordome','en_cours','x')")
    g.base.ajouter_message("majordome", "prive:majordome", ecrire(
        {"role": "assistant", "content": "", "tool_calls": [appel("carnet", action="lire")]}), None)
    g.moteur.clore_interrompu("majordome", "prive:majordome")
    msgs = g.moteur.requete(g.moteur.agent("majordome"), g.fils.obtenir("prive:majordome"))
    assert not appels_en_suspens(msgs) and "Arrêté par l'utilisateur" in str(msgs[-1:])
    assert not g.base.un("SELECT 1 FROM tours WHERE fil='prive:majordome' AND etat='en_cours'")


def test_forge_signale_la_fin_d_impression(g, faux):
    (g.cfg.donnees / "outils-mcp.yaml").write_text("forge:\n  url: http://127.0.0.1:9/mcp/\n  agents: [majordome]\n")
    g.base.x("INSERT INTO retours_impression(agent, fil, projet, piece, reglages, cree_le, statut) "
             "VALUES('majordome','prive:majordome','Essai boîte','v1 tranchée : 1 h','r','x','tranche')")
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        J = {**H, "X-Guilde-Jeton": (applications.dossier() / "jeton-forge").read_text().strip()}
        r = c.post("/api/externe/impression-finie", json={"projet": "essai-boite", "nom": "Essai boîte"}, headers=J).json()
        assert [x["agent_nom"] for x in r["retours"]] == ["Flamou"] and "warping" in r["defauts"]
        n = r["retours"][0]["id"]
        assert c.post(f"/api/externe/retours/{n}", json={"verdict": "reussie"}, headers=J).json()["savoir"]
        assert c.post(f"/api/externe/retours/{n}", json={"verdict": "reussie"}, headers=J).status_code == 404
