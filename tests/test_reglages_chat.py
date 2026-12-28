"""Réglages d'une conversation : autonomie, recherche en ligne, raisonnement (lecture, modification, effet dans le moteur)."""

import json

import pytest
from fastapi.testclient import TestClient

from conftest import appel, rouvrir
from guilde import pc_outils, permissions, profils
from guilde.app import initialiser
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app
from test_contenu_externe import Script, dire, outils, rep

H = {"X-Guilde": "1"}
URL = "/api/fils/prive:majordome/reglages-chat"
CONSIGNE = "Recherche en ligne activée"
RAPPEL = "tu n'as encore rien cherché"


@pytest.fixture
def client(g, faux):
    faux.profil = profils.QWEN4
    initialiser(g, "relecteur")
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        code = Acces(g.base).creer_code("test")
        assert c.post("/api/appairer", json={"code": code, "nom": "PC"}, headers=H).status_code == 200
        yield c


def regler(client, corps, url=URL):
    return client.patch(url, json=corps, headers=H)


def sans_web(g):
    for famille in ("navigateur", "systeme"):                           # les outils web viennent de ces familles
        permissions.regler_famille(g, "majordome", famille, False)
    assert "web_chercher" not in g.outils.noms_outils("majordome", "prive:majordome")


def web_faux(monkeypatch):
    appelees = []

    def chercher(requete, limite=5):
        appelees.append(requete)
        return {"requete": requete, "total": 1, "resultats": [{"titre": "Doc", "url": "https://exemple.org", "extrait": "x"}]}
    monkeypatch.setattr(pc_outils, "web_chercher", chercher)
    return appelees


def test_lecture_par_defaut(client, g):
    d = client.get(URL).json()
    assert d["fil"] == "prive:majordome"
    assert d["autonomie"]["niveau"] == "prudent" and d["autonomie"]["libelle"] == "Prudent"
    assert [c["id"] for c in d["autonomie"]["choix"]] == ["prudent", "equilibre", "autonome"]
    assert [a["id"] for a in d["autonomie"]["agents"]] == ["majordome"]
    assert d["recherche_en_ligne"] == {"actif": False, "disponible": True, "raison": None, "resume": d["recherche_en_ligne"]["resume"]}
    assert d["raisonnement"]["actif"] is False and d["raisonnement"]["disponible"] is True
    # le même contrat par agent
    assert client.get("/api/agents/majordome/reglages-chat").json() == d


def test_autonomie_change_ce_que_l_agent_fait_seul(client, g):
    assert not g.outils.libre("majordome", "terminal")
    d = regler(client, {"autonomie": "autonome"}).json()
    assert d["autonomie"]["niveau"] == "autonome" and d["autonomie"]["libelle"] == "Autonome"
    assert g.reglages.autonomie("majordome") == "autonome" and g.outils.libre("majordome", "terminal")
    assert g.reglages.autonomie("relecteur") == "prudent"          # les autres agents ne bougent pas
    d = client.patch("/api/agents/majordome/reglages-chat", json={"autonomie": "prudent"}, headers=H).json()
    assert d["autonomie"]["niveau"] == "prudent" and not g.outils.libre("majordome", "terminal")
    assert g.base.un("SELECT 1 FROM audit WHERE outil='reglages_chat'")


def test_salon_autonomie_par_agent(client, g):
    g.fils.creer_salon("equipe", ["majordome", "relecteur"])
    url = "/api/fils/salon:equipe/reglages-chat"
    assert client.get(url).json()["autonomie"]["niveau"] == "prudent"
    d = regler(client, {"autonomie": "equilibre", "agent": "relecteur"}, url).json()
    assert d["autonomie"]["niveau"] == "mixte"
    assert {a["id"]: a["niveau"] for a in d["autonomie"]["agents"]} == {"majordome": "prudent", "relecteur": "equilibre"}
    d = regler(client, {"autonomie": "equilibre"}, url).json()      # sans agent : tous les membres
    assert d["autonomie"]["niveau"] == "equilibre" and g.reglages.autonomie("majordome") == "equilibre"
    assert regler(client, {"autonomie": "autonome", "agent": "forgeron"}, url).status_code == 400


def test_refus_clairs_et_rien_d_ecrit(client, g):
    for corps in ({}, {"autonomie": "tout"}, {"recherche_en_ligne": "oui"}, {"raisonnement": 1}, [1]):
        r = regler(client, corps)
        assert r.status_code == 400 and r.json()["erreur"], corps
    # un champ faux ne laisse pas passer les autres
    assert regler(client, {"autonomie": "autonome", "recherche_en_ligne": "oui"}).status_code == 400
    assert g.reglages.autonomie("majordome") == "prudent"
    assert client.get("/api/fils/salon:nulle-part/reglages-chat").status_code == 404
    assert client.get("/api/agents/personne/reglages-chat").status_code == 404
    assert client.patch(URL, json={"raisonnement": True}).status_code == 403          # sans l'en-tête de l'interface


def test_recherche_en_ligne_donne_les_outils_et_consigne(client, g, faux, monkeypatch):
    web = web_faux(monkeypatch)
    sans_web(g)
    d = regler(client, {"recherche_en_ligne": True}).json()
    assert d["recherche_en_ligne"]["actif"] is True
    assert {"web_chercher", "web_lire"} <= set(g.outils.noms_outils("majordome", "prive:majordome"))
    assert "web_chercher" not in g.outils.noms_outils("majordome", "salon:autre")       # seulement dans cette conversation
    s = Script(faux)
    s.puis(outils(appel("web_chercher", requete="météo Amiens")), rep("Il fera beau (https://exemple.org)."))
    r = dire(g, "Quel temps demain ?")
    assert web == ["météo Amiens"] and "beau" in r.texte
    assert CONSIGNE in json.dumps(faux.requetes[0], ensure_ascii=False)
    assert not any(RAPPEL in json.dumps(q, ensure_ascii=False) for q in faux.requetes)   # il a cherché : pas de rappel


def test_recherche_en_ligne_rappelle_de_chercher_une_fois(client, g, faux, monkeypatch):
    web = web_faux(monkeypatch)
    regler(client, {"recherche_en_ligne": True})
    s = Script(faux)
    s.puis(rep("Je pense qu'il fera beau."), outils(appel("web_chercher", requete="météo")), rep("Confirmé : beau (https://exemple.org)."))
    r = dire(g, "Quel temps demain ?")
    assert web == ["météo"]
    assert RAPPEL in json.dumps(faux.requetes[1], ensure_ascii=False)
    assert r.texte == "Confirmé : beau (https://exemple.org)."          # la réponse d'avant la recherche n'est pas publiée
    # s'il s'obstine, un seul rappel : la réponse part
    s.puis(rep("Sans chercher."), rep("Encore sans."))
    n = len(faux.requetes)
    assert dire(g, "Et après-demain ?").texte == "Encore sans."
    assert sum(RAPPEL in json.dumps(q, ensure_ascii=False) for q in faux.requetes[n:]) == 2   # une fois : vu par les 2 requêtes suivantes


def test_sans_recherche_ni_consigne_ni_rappel(client, g, faux):
    Script(faux)
    dire(g, "Bonjour")
    assert not any(CONSIGNE in json.dumps(q, ensure_ascii=False) or RAPPEL in json.dumps(q, ensure_ascii=False)
                   for q in faux.requetes)


def test_recherche_refusee_si_internet_est_coupe(client, g):
    g.reglages.regler_bac("majordome", "internet", False)
    d = client.get(URL).json()["recherche_en_ligne"]
    assert d["disponible"] is False and "Internet" in d["raison"]
    r = regler(client, {"recherche_en_ligne": True})
    assert r.status_code == 400 and "Internet" in r.json()["erreur"]
    assert client.get(URL).json()["recherche_en_ligne"]["actif"] is False


def test_raisonnement_choisit_la_reflexion_poussee(client, g, faux):
    vus = []
    def discuter(messages, outils=None, reglage="courant", max_tokens=None, **kw):
        vus.append((reglage, max_tokens))
        return type(faux).discuter(faux, messages, outils, reglage, max_tokens, **kw)
    faux.discuter = discuter
    Script(faux)
    dire(g, "Bonjour")
    assert vus[-1] == ("courant", None)
    assert regler(client, {"raisonnement": True}).json()["raisonnement"]["actif"] is True
    dire(g, "Explique-moi la relativité")
    assert vus[-1] == ("planification", 8000)
    regler(client, {"raisonnement": False})
    dire(g, "Merci")
    assert vus[-1] == ("courant", None)


def test_raisonnement_indisponible_sans_mode_de_reflexion(client, g, faux):
    faux.profil = profils.GENERIQUE
    d = client.get(URL).json()["raisonnement"]
    assert d["disponible"] is False and "réflexion" in d["raison"]
    assert regler(client, {"raisonnement": True}).status_code == 400


def test_une_tache_suit_sa_conversation_et_tout_survit_au_redemarrage(client, g, faux, cfg):
    regler(client, {"recherche_en_ligne": True, "raisonnement": True})
    tache = g.fils.creer_tache(1, "Chercher", ["majordome"], "prive:majordome")
    d = client.get(f"/api/fils/{tache.id}/reglages-chat").json()
    assert d["fil"] == "prive:majordome" and d["recherche_en_ligne"]["actif"] and d["raisonnement"]["actif"]
    g.fermer()
    g2 = rouvrir(cfg, faux)
    try:
        from guilde import reglages_chat
        assert reglages_chat.actifs(g2.base, g2.fils, tache.id) == {"recherche_en_ligne": True, "raisonnement": True}
    finally:
        g2.fermer()


@pytest.mark.parametrize("texte, attendu", [
    ("Cherche la météo de demain à Amiens", True), ("Quelle est la météo de demain ?", True), ("Tu peux chercher le prix d'une RX 6700 ?", True),
    ("Regarde sur Internet qui a fait cette vidéo", True), ("Search the web for a good lamp", True), ("What's the weather tomorrow?", True),
    ("Cherche dans mes mails la facture du garage", False), ("Cherche ce fichier sur mon PC", False), ("Réponds sans chercher sur Internet", False),
    ("Ne cherche pas en ligne", False), ("Raconte une histoire sur la météo", False), ("Bonjour", False), ("Je cherche mes clés, aide-moi", False)])
def test_reconnaitre_une_recherche_demandee(texte, attendu):
    from guilde.reglages_chat import demande_une_recherche
    assert demande_une_recherche(texte) is attendu


def test_une_recherche_demandee_donne_le_web_a_cette_conversation(client, g, faux, monkeypatch):
    web = web_faux(monkeypatch)
    sans_web(g)
    s = Script(faux)
    s.puis(outils(appel("web_chercher", requete="météo Amiens")), rep("Il fera beau (https://exemple.org)."))
    g.equipe.publier("prive:majordome", "utilisateur", "Cherche la météo de demain à Amiens")
    r = g.moteur.tour("majordome", "prive:majordome")
    assert web == ["météo Amiens"] and "beau" in r.texte
    assert "L'utilisateur demande une recherche" in json.dumps(faux.requetes[0], ensure_ascii=False)
    assert "web_chercher" not in g.outils.noms_outils("majordome")                        # pas dans ses autres conversations
    assert client.get(URL).json()["recherche_en_ligne"]["actif"] is False                 # il n'est pas obligé de chercher à chaque message
