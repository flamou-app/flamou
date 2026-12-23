"""Étape 2 du téléphone : la demande d'accès (fenêtre), la session (début, Stop, expiration, arrêt d'urgence), le mot de
passe donné dans une fenêtre masquée, et ce que voit le flux en direct."""
import json

import pytest
from fastapi.testclient import TestClient

from guilde import outils as mod_outils
from guilde.fiches import charger_agent
from guilde.orchestrateur import regler_arret_global
from guilde.outils import FAMILLES, ContexteTour
from guilde.telephone import SESSION_S, Telephone, TransportADB
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

from test_telephone_pilotage import CONNEXION, REGLAGES, FauxADB, sans_attente  # noqa: F401

H = {"X-Guilde": "1"}
FIL = "prive:majordome"
POURQUOI = "Trouver la version d'Android ; ouvrir Réglages ; lire « À propos du téléphone »"


@pytest.fixture
def adb(g):
    f = FauxADB()
    f.xml = REGLAGES
    g.outils.telephone = Telephone(g.cfg.donnees, TransportADB(lancer=f), base=g.base)
    return f


def outil(g, _outil, fil=FIL, **args):
    ctx = ContexteTour(agent=charger_agent(g.cfg.donnees, "majordome"), tour=None, fil=g.fils.obtenir(fil), portees=[])
    return json.loads(g.outils.executer(_outil, json.dumps(args, ensure_ascii=False), ctx))


def signaux(g, type_):
    return [json.loads(r["donnees"]) for r in g.base.tous("SELECT donnees FROM signaux WHERE type=? ORDER BY id", (type_,))]


def demander(g, pourquoi=POURQUOI, **plus):
    return outil(g, "demander_outil", nom="telephone", pourquoi=pourquoi, **plus)


def session(g):
    return g.outils.telephone.session.active("majordome", FIL)


def test_rien_dans_le_socle_et_aide(g, adb):
    noms = g.outils.noms_outils("majordome", FIL)
    assert not set(FAMILLES["telephone"]) & set(noms)                # 0 jeton de plus au repos
    aide = outil(g, "aide_outil", cherche="téléphone")
    assert aide["a_demander"][0]["outil"] == "telephone"
    assert "demander_outil" in outil(g, "aide_outil", nom="telephone")["description"]


def test_demande_carte_et_signal(g, adb):
    assert "2 à 4" in demander(g, "regarder le téléphone")["erreur"]   # sans étapes : refusé
    r = demander(g)
    n = int(r["en_attente_validation"][2:])
    d = g.validations.details(n)
    assert d["genre"] == "telephone" and d["agent"] == "majordome" and d["nom"]
    assert d["objectif"] == "Trouver la version d'Android" and len(d["etapes"]) == 2
    assert d["origine"] == "initiative" and d["expire_le"]
    assert signaux(g, "telephone_demande")[-1]["validation"] == n
    assert "déjà demandé" in demander(g)["info"]                    # une seule fenêtre à la fois
    assert len(g.validations.en_attente()) == 1
    assert session(g) is None and adb.faits == []


def test_origine_demande_si_l_utilisateur_l_a_demande(g, adb):
    g.base.journaliser(FIL, "utilisateur", "Regarde sur mon téléphone quelle version d'Android j'ai", "message", None, None)
    r = demander(g, "Version d'Android", etapes=["ouvrir Réglages", "lire À propos"])
    assert g.validations.details(int(r["en_attente_validation"][2:]))["origine"] == "demande"


def test_autoriser_ouvre_la_session_dans_ce_fil(g, adb):
    n = int(demander(g)["en_attente_validation"][2:])
    r = g.decider(n, "confirmer")
    assert "session téléphone ouverte" in r["resultat"]
    s = session(g)
    assert s["objectif"] == "Trouver la version d'Android" and s["origine"] == "initiative"
    assert signaux(g, "telephone_session")[-1]["etat"] == "debut"
    assert set(FAMILLES["telephone"]) <= set(g.outils.noms_outils("majordome", FIL))
    assert not set(FAMILLES["telephone"]) & set(g.outils.noms_outils("majordome", "salon:general"))   # pas ailleurs
    assert g.outils.telephone.mode("majordome") == "reel"
    assert "Paramètres" in outil(g, "telephone_lire")["elements"]
    outil(g, "telephone_agir", action="retour")
    assert adb.faits == ["input keyevent 4"]
    assert signaux(g, "telephone_session")[-1]["etat"] == "action"
    assert "déjà ouverte" in demander(g)["info"]


def test_refuser_n_ouvre_rien(g, adb):
    n = int(demander(g)["en_attente_validation"][2:])
    g.decider(n, "refuser")
    assert session(g) is None
    assert not set(FAMILLES["telephone"]) & set(g.outils.noms_outils("majordome", FIL))


def test_demande_expiree(g, adb, monkeypatch):
    n = int(demander(g)["en_attente_validation"][2:])
    monkeypatch.setattr(mod_outils, "maintenant", lambda: "2999-01-01T00:00:00+01:00")
    assert "expirée" in g.decider(n, "confirmer")["resultat"]
    assert session(g) is None


def test_expiration_stop_et_arret_d_urgence(g, adb):
    t = g.outils.telephone
    g.decider(int(demander(g)["en_attente_validation"][2:]), "confirmer")
    heure = t.session.horloge()
    t.session.horloge = lambda: heure + SESSION_S + 1                 # 10 minutes sans action
    assert session(g) is None and signaux(g, "telephone_session")[-1]["etat"] == "expiration"
    assert "pas de session" in outil(g, "telephone_lire")["erreur"]   # l'accès ne venait que de la session
    assert "pas de session" in outil(g, "telephone_agir", action="retour")["erreur"] and adb.faits == []
    t.session.ouvrir("majordome", FIL, "essai")
    regler_arret_global(g.base, True)
    assert session(g) is None and signaux(g, "telephone_session")[-1]["etat"] == "arret"
    assert t.mode("majordome") == "simulation"


@pytest.fixture
def client(g):
    with TestClient(creer_app(g, None, {"testserver"}), client=("127.0.0.1", 40000)) as c:
        yield c


def appairer(g, c):
    code = Acces(g.base).creer_code("téléphone")
    assert c.post("/api/appairer", json={"code": code, "nom": "téléphone"}, headers=H).status_code == 200


def test_stop_et_etat(g, adb, client):
    assert client.post("/api/telephone/stop", headers=H).status_code == 401
    appairer(g, client)
    g.outils.telephone.session.ouvrir("majordome", FIL, "essai")
    assert client.get("/api/etat", headers=H).json()["telephone"]["agent"] == "majordome"
    assert client.post("/api/telephone/stop", headers=H).json() == {"arrete": True}
    assert session(g) is None and signaux(g, "telephone_session")[-1]["etat"] == "arret"
    assert client.get("/api/etat", headers=H).json()["telephone"] is None
    assert client.post("/api/telephone/stop", headers=H).json() == {"arrete": False}


def test_mot_de_passe_par_la_fenetre_jamais_garde(g, adb, client):
    appairer(g, client)
    g.decider(int(demander(g)["en_attente_validation"][2:]), "confirmer")
    adb.xml = CONNEXION
    outil(g, "telephone_lire")
    r = outil(g, "telephone_agir", action="ecrire", ref=2, texte="devine")
    n = int(r["en_attente_validation"][2:])
    assert "jamais" in r["info"] and adb.faits == []
    d = g.validations.details(n)
    assert d["genre"] == "telephone_secret" and d["champ"] == "mot de passe"
    rep = client.post(f"/api/validations/{n}", json={"decision": "confirmer", "secret": "Tr3s-S3cret"}, headers=H)
    assert rep.status_code == 200
    assert adb.faits == ["input tap 720 620", "input text 'Tr3s-S3cret'"]
    assert g.outils.telephone.secret is None
    tout = "\n".join(g.base.cx.iterdump())
    assert "Tr3s-S3cret" not in tout                  # ni base, ni journal, ni audit, ni signaux, ni carte
    # « Déjà fait » : l'utilisateur a tapé lui-même, rien n'est envoyé au téléphone.
    outil(g, "telephone_lire")
    n = int(outil(g, "telephone_agir", action="ecrire", ref=2, texte="x")["en_attente_validation"][2:])
    client.post(f"/api/validations/{n}", json={"decision": "confirmer"}, headers=H)
    assert len(adb.faits) == 2
    assert "saisie lui-même" in g.base.un("SELECT resultat FROM validations WHERE id=?", (n,))["resultat"]
