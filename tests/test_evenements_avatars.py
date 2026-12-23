"""Événements pour Flamou Avatars : delegation, tache_rendue, memoire, et le nombre de souvenirs dans l'instantané etat."""

import json

import pytest

from guilde.app import initialiser
from fastapi.testclient import TestClient

from guilde.consolidation import consolider
from guilde.outils import ContexteTour
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app, instantane


@pytest.fixture
def eq(g):
    for m in ("chef-de-projet", "specialiste-3d", "relecteur"):
        initialiser(g, m)
    g.fils.creer_salon("atelier", ["chef", "specialiste", "relecteur"], projet="drone")
    return g


@pytest.fixture
def client(g):
    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as c:
        code = Acces(g.base).creer_code("test")
        assert c.post("/api/appairer", json={"code": code, "nom": "PC"}, headers={"X-Guilde": "1"}).status_code == 200
        yield c


def outil(g, qui, fil, nom, **args):
    f = g.fils.obtenir(fil)
    ctx = ContexteTour(agent=g.moteur.agent(qui), tour=None, fil=f, portees=g.fils.portees(f, qui),
                       appel="t-" + nom + str(len(args)))
    return json.loads(g.outils.executer(nom, json.dumps(args), ctx))


def signaux(g, type_):
    return [{"type": r["type"], **json.loads(r["donnees"])} for r in g.base.tous("SELECT * FROM signaux ORDER BY id")
            if r["type"] == type_]


def test_delegation_seulement_quand_la_tache_est_creee(eq):
    g = eq
    refus = outil(g, "chef", "salon:atelier", "deleguer", agent="agent-fantome", titre="x", demande="y")
    assert "erreur" in refus
    refus = outil(g, "chef", "salon:atelier", "deleguer", agent="chef", titre="x", demande="y")
    assert "erreur" in refus                                   # on ne se délègue pas une tâche à soi-même
    assert signaux(g, "delegation") == []
    r = outil(g, "chef", "salon:atelier", "deleguer", agent="specialiste", titre="Modéliser", demande="Un carter")
    assert signaux(g, "delegation") == [{"type": "delegation", "tache": r["tache"], "de": "chef",
                                         "vers": "specialiste", "fil": "salon:atelier"}]


def test_tache_rendue_seulement_a_la_vraie_fin_apres_relecture(eq):
    g = eq
    r = outil(g, "chef", "salon:atelier", "deleguer", agent="specialiste", titre="Pièce importante",
              demande="Un carter", importance="haute")
    n = int(r["tache"][2:])
    p = outil(g, "specialiste", f"tache:{n}", "passer_la_main", fait="Carter fait", prochain="demandeur")
    assert p["statut"] == "relecture" and signaux(g, "tache_rendue") == []
    outil(g, "relecteur", f"tache:{n}", "relire", verdict="a_reprendre", remarques="Il manque le trou")
    assert signaux(g, "tache_rendue") == []
    outil(g, "specialiste", f"tache:{n}", "passer_la_main", fait="Trou ajouté", prochain="demandeur")
    assert g.equipe.tache(n)["statut"] == "relecture" and signaux(g, "tache_rendue") == []
    outil(g, "relecteur", f"tache:{n}", "relire", verdict="ok", remarques="")
    assert g.equipe.tache(n)["statut"] == "terminee"
    assert signaux(g, "tache_rendue") == [{"type": "tache_rendue", "tache": f"T-{n}", "par": "specialiste",
                                           "demandeur": "chef"}]


def test_memoire_note_api_utilisateur_et_consolidation(client, g, faux):
    avant = g.souvenirs.actifs()
    s = client.post("/api/souvenirs", json={"portee": "moi", "type": "preference", "texte": "L'utilisateur aime le PETG"},
                    headers={"X-Guilde": "1"}).json()
    notes = signaux(g, "memoire")
    assert notes[-1] == {"type": "memoire", "action": "note", "id": s["id"], "portee": "moi",
                         "auteur": "utilisateur", "total_actifs": avant + 1}
    g.souvenirs.ajouter("moi", "fait", "L'utilisateur imprime en PETG", "agent:majordome")
    assert signaux(g, "memoire")[-1]["total_actifs"] == avant + 2
    ids = [x.id for x in g.souvenirs.lire("moi") if not x.perime][-2:]
    faux.json_reponses = [{"fusions": [{"ids": ids, "texte": "L'utilisateur aime imprimer en PETG"}], "contradictions": []}]
    consolider(g.moteur)
    apres = signaux(g, "memoire")
    assert [e["action"] for e in apres[-3:]] == ["note", "perime", "perime"]
    assert apres[-3]["auteur"] == "consolidation"
    assert apres[-1]["total_actifs"] == g.souvenirs.actifs() == avant + 1
    assert instantane(g, None)["souvenirs"] == avant + 1


def test_instantane_etat_contient_les_souvenirs(client, g):
    premier = None
    with client.stream("GET", "/api/evenements") as r:
        for ligne in r.iter_lines():
            if ligne.startswith("data:"):
                premier = json.loads(ligne[5:])
                break
    assert premier["type"] == "etat" and premier["souvenirs"] == g.souvenirs.actifs()
