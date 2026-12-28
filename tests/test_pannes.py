"""Les erreurs du fil : dites simplement, fermées d'une croix, reprises d'un bouton."""

import pytest
from fastapi.testclient import TestClient

from guilde import pannes
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}
SSL = "ConnectError: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: Hostname mismatch, certificate is not valid for 'www.meteo.example'. (_ssl.c:1081)"


@pytest.mark.parametrize("erreur,cause", [
    (SSL, "Le site www.meteo.example ne répond pas correctement."), ("ReadTimeout: timed out", "La connexion à un site"),
    ("ErreurModele: HTTP 400 : request exceeds the available context size", "trop longue"), ("ErreurModele: HTTP 500 : CUDA out of memory", "mémoire"),
    ("ErreurModele: HTTP 401 sur /v1 : bad key", "refusé la connexion"), ("ErreurModele: HTTP 429", "limite"), ("ErreurModele: JSON invalide", "Le modèle a eu un problème"),
    ("ErreurModele: Gemini est surchargé en ce moment (erreur 503, chez Google)", "surchargé"), ("ErreurModele: HTTP 503 : loading model", "Le modèle a eu un problème"),
    ("OSError: [Errno 28] No space left on device", "disque"), ("KeyError: 'x'", "inattendu"), ("OperationalError: database is locked", "inattendu")])
def test_dit_simplement(erreur, cause):
    dit, quoi = pannes.expliquer(erreur)
    assert cause in dit and quoi and not any(x in dit for x in ("Error", "HTTP", "SSL"))


@pytest.fixture
def client(g):
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("PC")}, headers=H)
        yield c


def lire(client):
    return client.get("/api/fils/prive:majordome/messages").json()["messages"]


def test_ancienne_erreur_fermee_sans_etre_effacee(client, g):
    g.equipe.publier("prive:majordome", "guilde", f"Majordome n'a pas pu répondre (erreur technique : {SSL[:160]}). Détails : Profil › Journal d'audit.", cibles=[])
    g.equipe.publier("prive:majordome", "agent:majordome", "Bonjour", cibles=[])
    m, parole = lire(client)
    assert m["panne"]["erreur"].startswith("Le site www.meteo.example") and "CERTIFICATE" in m["panne"]["technique"] and m["fermable"]
    assert client.post(f"/api/fils/prive:majordome/messages/{parole['id']}/fermer", headers=H).status_code == 400
    assert client.post(f"/api/fils/prive:majordome/messages/{m['id']}/fermer").status_code == 403
    assert client.post(f"/api/fils/prive:majordome/messages/{m['id']}/fermer", headers=H).status_code == 200
    assert [x["id"] for x in lire(client)] == [parole["id"]] and g.base.un("SELECT 1 FROM journal WHERE id=?", (m["id"],))


def test_une_demande_d_accord_ne_se_ferme_pas(client, g):
    g.equipe.publier("prive:majordome", "guilde", "Carte de validation V-1 : envoyer un mail. En attente", cibles=[])
    m = lire(client)[0]
    assert "fermable" not in m and client.post(f"/api/fils/prive:majordome/messages/{m['id']}/fermer", headers=H).status_code == 400


def test_reessayer_reprend_le_tour(client, g, faux):
    bon = faux.repondre

    def casse(messages, outils):
        raise RuntimeError("boum")
    faux.repondre = casse
    with pytest.raises(RuntimeError):
        g.moteur.traiter_message("majordome", "Bonjour", 1)
    g.base.x("UPDATE tours SET etat='echec', fin='x' WHERE etat='en_cours'")
    g.equipe.echec("majordome", "prive:majordome", "RuntimeError: boum")
    m = lire(client)[-1]
    assert m["texte"] == f"{g.equipe.nom('agent:majordome')} n'a pas pu répondre. Un problème inattendu l'a arrêté." and m["panne"]["technique"] == "RuntimeError: boum"
    url = f"/api/fils/prive:majordome/messages/{m['id']}/reessayer"
    assert client.post(url, headers=H).status_code == 200
    assert not any("panne" in x for x in lire(client)) and g.base.un("SELECT priorite FROM file WHERE type='tour' AND etat='attente'")["priorite"] == 1
    faux.repondre = bon
    assert g.moteur.tour("majordome", "prive:majordome") is not None
    assert lire(client)[-1]["auteur"] == "agent:majordome" and sum(x["auteur"] == "utilisateur" for x in lire(client)) == 1
    assert client.post(url, headers=H).status_code == 400, "plus rien à reprendre"
