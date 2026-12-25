from pathlib import Path
"""Tests de l'API Capacités : catalogue grand public, attribution multi-agents et réglages par agent."""

import re

import pytest
from fastapi.testclient import TestClient

from guilde import capacites
from guilde.app import initialiser, ouvrir
from guilde.config import Config
from guilde.outils import DEFINITIONS, FAMILLE_DE, FAMILLES, SOCLE, TOUJOURS
from guilde.validations import SENSIBLES
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}


@pytest.fixture
def web(g):
    for m in ("chef-de-projet", "specialiste-3d", "relecteur"):
        initialiser(g, m)
    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as c:
        yield c


@pytest.fixture
def client(web, g):
    code = Acces(g.base).creer_code("test")
    assert web.post("/api/appairer", json={"code": code, "nom": "PC"}, headers=H).status_code == 200
    return web


def test_exhaustivite_descriptions_familles_et_outils():
    """100 % des familles et 100 % des outils enregistrés ont un nom lisible et une courte phrase claire."""
    noms_definis = {d["function"]["name"] for d in DEFINITIONS}
    assert set(FAMILLE_DE) == noms_definis
    assert set(capacites.DESCRIPTIONS_FAMILLES) == set(FAMILLES)
    assert set(capacites.DESCRIPTIONS_OUTILS) == set(FAMILLE_DE)

    snake = re.compile(r"[a-z]+_[a-z0-9_]+")
    for fam, (nom, resume) in capacites.DESCRIPTIONS_FAMILLES.items():
        assert isinstance(nom, str) and len(nom.strip()) >= 2, fam
        assert isinstance(resume, str) and 15 <= len(resume.strip()) <= 160, fam
        assert resume.strip().endswith("."), fam
        assert not snake.search(nom) and not snake.search(resume), fam

    for outil, (nom, resume) in capacites.DESCRIPTIONS_OUTILS.items():
        assert isinstance(nom, str) and len(nom.strip()) >= 3, outil
        assert isinstance(resume, str) and 15 <= len(resume.strip()) <= 160, outil
        assert resume.strip().endswith("."), outil
        assert not snake.search(nom) and not snake.search(resume), outil

    # Tous les outils marqués SENSIBLES dans validations.py doivent être marqués sensibles ici.
    for s in SENSIBLES:
        if s in FAMILLE_DE:
            assert capacites.est_sensible_outil(s), s
            assert capacites.est_sensible_famille(FAMILLE_DE[s]), s


def test_get_capacites_structure_et_ordre(web, client, g):
    # Sans authentification : refusé
    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as anonyme:
        assert anonyme.get("/api/capacites").status_code == 401

    r = client.get("/api/capacites")
    assert r.status_code == 200
    corps = r.json()
    familles = corps["familles"]
    assert len(familles) == len(FAMILLES)

    # Les 11 attribuables d'abord, puis les 3 toujours actives à la fin
    n_attribuables = len(FAMILLES) - len(TOUJOURS)
    assert all(not f["toujours_active"] for f in familles[:n_attribuables])
    assert all(f["toujours_active"] for f in familles[n_attribuables:])
    assert {f["id"] for f in familles[n_attribuables:]} == set(TOUJOURS)

    tous_agents = g.equipe.agents()
    assert len(tous_agents) >= 3

    total_outils = 0
    for f in familles:
        assert set(f) == {"id", "nom", "resume", "toujours_active", "sensible", "agents", "outils"}
        if f["toujours_active"]:
            assert set(f["agents"]) == set(tous_agents)
        for o in f["outils"]:
            assert set(o) == {"id", "nom", "resume", "sensible", "agents"}
            if o["id"] in SOCLE:
                assert set(o["agents"]) == set(tous_agents)
            total_outils += 1
    assert total_outils == len(FAMILLE_DE)


def test_post_attribuer_famille_multi_agents_et_persistance(client, g, faux):
    agents = g.equipe.agents()
    a1, a2, a3 = agents[0], agents[1], agents[2]

    # Ajouter la famille « mail » à a1 et a2
    r = client.post(
        "/api/capacites/attribuer",
        json={"famille": "mail", "ajouter": [a1, a2]},
        headers=H,
    )
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert data["famille"] == "mail"
    assert data["outil"] is None
    assert set(data["agents"]) == {a1, a2}
    assert "mail" in g.outils.familles(a1)
    assert "mail" in g.outils.familles(a2)
    assert "mail" not in g.outils.familles(a3)
    assert "mail_chercher" in g.outils.noms_outils(a1)
    assert "mail_chercher" not in g.outils.noms_outils(a3)

    # Remplacer par une liste exacte : uniquement a3
    r2 = client.post(
        "/api/capacites/attribuer",
        json={"famille": "mail", "agents": [a3]},
        headers=H,
    )
    assert r2.status_code == 200
    assert r2.json()["agents"] == [a3]
    assert "mail" not in g.outils.familles(a1)
    assert "mail" not in g.outils.familles(a2)
    assert "mail" in g.outils.familles(a3)

    # Vérifier la persistance après réouverture complète depuis le disque
    g2 = ouvrir(Config(donnees=g.cfg.donnees, url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        assert "mail" in g2.outils.familles(a3)
        assert "mail" not in g2.outils.familles(a1)
        assert "mail_chercher" in g2.outils.noms_outils(a3)
        assert "mail_chercher" not in g2.outils.noms_outils(a1)
    finally:
        g2.fermer()

    # Retirer « mail » de a3
    r3 = client.post(
        "/api/capacites/attribuer",
        json={"famille": "mail", "retirer": [a3]},
        headers=H,
    )
    assert r3.status_code == 200
    assert r3.json()["agents"] == []
    assert "mail_chercher" not in g.outils.noms_outils(a3)


def test_post_attribuer_outil_individuel_et_promotion(client, g):
    a1, a2 = g.equipe.agents()[0], g.equipe.agents()[1]

    # S'assurer que a1 n'a pas « 3d » au départ
    client.post("/api/capacites/attribuer", json={"famille": "3d", "retirer": [a1, a2]}, headers=H)
    assert "3d" not in g.outils.familles(a1)

    # Ajouter uniquement « pieces_imprimees » (1 sur 3 outils de « 3d ») à a1
    r = client.post(
        "/api/capacites/attribuer",
        json={"outil": "pieces_imprimees", "ajouter": [a1]},
        headers=H,
    )
    assert r.status_code == 200
    assert r.json() == {"ok": True, "famille": "3d", "outil": "pieces_imprimees", "agents": [a1]}
    assert "pieces_imprimees" in g.outils.noms_outils(a1)
    assert "modeler_3d_local" not in g.outils.noms_outils(a1)
    # Les définitions transmises au modèle reflètent exactement cet outil individuel
    defs_a1 = {d["function"]["name"] for d in g.outils.definitions_pour(a1)}
    assert "pieces_imprimees" in defs_a1
    assert "modeler_3d_local" not in defs_a1

    # Ajouter les deux autres outils de « 3d » : la famille « 3d » devient complète et promue
    r2 = client.post(
        "/api/capacites/attribuer",
        json={"outil": "modeler_3d_local", "ajouter": [a1]},
        headers=H,
    )
    assert r2.status_code == 200
    assert "3d" not in g.outils.familles(a1)
    client.post("/api/capacites/attribuer", json={"outil": "visage_en_3d", "ajouter": [a1]}, headers=H)
    assert "3d" in g.outils.familles(a1)
    assert "modeler_3d_local" in g.outils.noms_outils(a1)

    # Retirer un seul outil de « 3d » : seul l'autre reste actif
    r3 = client.post(
        "/api/capacites/attribuer",
        json={"outil": "modeler_3d_local", "retirer": [a1]},
        headers=H,
    )
    assert r3.status_code == 200
    assert "modeler_3d_local" not in g.outils.noms_outils(a1)
    assert "pieces_imprimees" in g.outils.noms_outils(a1)

    # Retirer le dernier outil : la famille « 3d » est rétrogradée proprement
    r4 = client.post(
        "/api/capacites/attribuer",
        json={"outil": "pieces_imprimees", "retirer": [a1]},
        headers=H,
    )
    assert r4.status_code == 200
    assert "pieces_imprimees" not in g.outils.noms_outils(a1)
    client.post("/api/capacites/attribuer", json={"outil": "visage_en_3d", "retirer": [a1]}, headers=H)
    assert "3d" not in g.outils.familles(a1)


def test_patch_agent_capacites_familles_et_outils(client, g, faux):
    a1 = g.equipe.agents()[0]

    # Fixer exactement les familles attribuables de a1
    r = client.patch(
        f"/api/agents/{a1}/capacites",
        json={"familles": ["fichiers", "navigateur"]},
        headers=H,
    )
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert data["agent"] == a1
    assert set(data["familles"]) == {"fichiers", "navigateur", *TOUJOURS}
    assert "web_chercher" in data["outils"]
    assert "mail_chercher" not in data["outils"]

    # Ajouter une famille et retirer un outil précis en un seul appel
    r2 = client.patch(
        f"/api/agents/{a1}/capacites",
        json={"ajouter": ["mail"], "retirer_outils": ["mail_envoyer", "supprimer_fichier"]},
        headers=H,
    )
    assert r2.status_code == 200
    data2 = r2.json()
    assert "mail" in data2["familles"]
    assert "mail_chercher" in data2["outils"]
    assert "mail_envoyer" not in data2["outils"]
    assert "supprimer_fichier" not in data2["outils"]

    # Vérifier l'effet réel dans le moteur + persistance disque
    noms_moteur = set(g.outils.noms_outils(a1))
    assert "mail_chercher" in noms_moteur
    assert "mail_envoyer" not in noms_moteur
    assert "supprimer_fichier" not in noms_moteur

    g2 = ouvrir(Config(donnees=g.cfg.donnees, url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        noms_recharges = set(g2.outils.noms_outils(a1))
        assert "mail_chercher" in noms_recharges
        assert "mail_envoyer" not in noms_recharges
        assert "supprimer_fichier" not in noms_recharges
    finally:
        g2.fermer()

    # Ajout fin d'un outil isolé hors famille active
    r3 = client.patch(
        f"/api/agents/{a1}/capacites",
        json={"retirer": ["mail"], "ajouter_outils": ["mail_lire"]},
        headers=H,
    )
    assert r3.status_code == 200
    assert "mail" not in r3.json()["familles"]
    assert "mail_lire" in r3.json()["outils"]
    assert "mail_lire" in g.outils.noms_outils(a1)
    assert "mail_chercher" not in g.outils.noms_outils(a1)


def test_erreurs_validation_400_et_404(client, g):
    a1 = g.equipe.agents()[0]

    # Refus de désactiver une famille toujours active (POST et PATCH)
    for fam in TOUJOURS:
        r = client.post("/api/capacites/attribuer", json={"famille": fam, "retirer": [a1]}, headers=H)
        assert r.status_code == 400
        r2 = client.post("/api/capacites/attribuer", json={"famille": fam, "agents": []}, headers=H)
        assert r2.status_code == 400
        r3 = client.patch(f"/api/agents/{a1}/capacites", json={"retirer": [fam]}, headers=H)
        assert r3.status_code == 400

    # Refus de retirer un outil du socle ou d'une famille toujours active
    assert client.post("/api/capacites/attribuer", json={"outil": "chercher_souvenirs", "retirer": [a1]}, headers=H).status_code == 400
    assert client.patch(f"/api/agents/{a1}/capacites", json={"retirer_outils": ["demander_outil"]}, headers=H).status_code == 400

    # Agent inconnu -> 404
    assert client.post("/api/capacites/attribuer", json={"famille": "mail", "ajouter": ["inconnu"]}, headers=H).status_code == 404
    assert client.patch("/api/agents/inconnu/capacites", json={"ajouter": ["mail"]}, headers=H).status_code == 404

    # Famille / outil inconnu -> 400
    assert client.post("/api/capacites/attribuer", json={"famille": "magie", "ajouter": [a1]}, headers=H).status_code == 400
    assert client.post("/api/capacites/attribuer", json={"outil": "baguette", "ajouter": [a1]}, headers=H).status_code == 400
    assert client.post("/api/capacites/attribuer", json={"famille": "mail", "outil": "lire_fichier", "ajouter": [a1]}, headers=H).status_code == 400
    assert client.patch(f"/api/agents/{a1}/capacites", json={"ajouter": ["magie"]}, headers=H).status_code == 400
    assert client.patch(f"/api/agents/{a1}/capacites", json={"ajouter_outils": ["baguette"]}, headers=H).status_code == 400

    # Corps invalides -> 400
    assert client.post("/api/capacites/attribuer", json={}, headers=H).status_code == 400
    assert client.post("/api/capacites/attribuer", json=[], headers=H).status_code == 400
    assert client.post("/api/capacites/attribuer", json={"famille": "mail"}, headers=H).status_code == 400
    assert client.post("/api/capacites/attribuer", json={"famille": "mail", "agents": [a1], "ajouter": [a1]}, headers=H).status_code == 400
    assert client.patch(f"/api/agents/{a1}/capacites", json={}, headers=H).status_code == 400
    assert client.patch(f"/api/agents/{a1}/capacites", json=[], headers=H).status_code == 400
    assert client.patch(f"/api/agents/{a1}/capacites", json={"familles": ["fichiers"], "ajouter": ["mail"]}, headers=H).status_code == 400


def test_diffusion_sse_etat_apres_mutation(client, g):
    a1 = g.equipe.agents()[0]
    bus = client.app.state.bus
    evenements = []
    original = bus.emettre

    def capturer(ev):
        evenements.append(ev)
        return original(ev)

    bus.emettre = capturer
    try:
        r1 = client.post("/api/capacites/attribuer", json={"famille": "mail", "ajouter": [a1]}, headers=H)
        assert r1.status_code == 200
        r2 = client.patch(f"/api/agents/{a1}/capacites", json={"retirer": ["mail"]}, headers=H)
        assert r2.status_code == 200
    finally:
        bus.emettre = original

    types = [e.get("type") for e in evenements]
    assert types.count("etat") >= 2


def test_patch_agent_capacites_remplacement_outils(client, g):
    a1 = g.equipe.agents()[0]
    r = client.patch(
        f"/api/agents/{a1}/capacites",
        json={"outils": ["lire_fichier", "mail_lire", "relire"]},
        headers=H,
    )
    assert r.status_code == 200
    data = r.json()
    # « relecture » n'a qu'un outil (« relire ») donc promue en famille active
    assert "relecture" in data["familles"]
    assert "fichiers" not in data["familles"]
    assert "mail" not in data["familles"]
    assert "lire_fichier" in data["outils"]
    assert "mail_lire" in data["outils"]
    assert "relire" in data["outils"]
    assert "ecrire_fichier" not in data["outils"]
    assert "mail_envoyer" not in data["outils"]
    # Les 3 familles toujours actives restent garanties
    for fam in TOUJOURS:
        assert fam in data["familles"]
    # Cohérence réelle dans le moteur
    noms = set(g.outils.noms_outils(a1))
    assert {"lire_fichier", "mail_lire", "relire"} <= noms
    assert "ecrire_fichier" not in noms
    assert "mail_envoyer" not in noms

def test_interface_capacites_et_branchements(g):
    statique = Path("guilde/web/statique")
    cap_js = (statique / "capacites.js").read_text(encoding="utf-8")
    app_js = (statique / "app.js").read_text(encoding="utf-8")
    idx = (statique / "index.html").read_text(encoding="utf-8")
    css = (statique / "app.css").read_text(encoding="utf-8")
    sw = (statique / "sw.js").read_text(encoding="utf-8")

    # Entrée latérale juste sous Routines
    pos_rout = idx.index('data-onglet="routines"')
    pos_cap = idx.index('data-onglet="capacites"')
    assert pos_cap > pos_rout and 'href="#/capacites"' in idx

    # Branchements app.js (route #/capacites, fiche agent, SSE)
    assert 'from "/s/capacites.js"' in app_js
    assert "capacites: () => CAPS.vue()" in app_js
    assert 'id="agent-capacites"' in app_js
    assert "CAPS.sectionAgent(" in app_js
    assert "CAPS.surEtat();" in app_js

    # Appels API attendus dans capacites.js
    assert "/api/capacites" in cap_js
    assert "/api/capacites/attribuer" in cap_js
    assert "/capacites" in cap_js and 'methode: "PATCH"' in cap_js

    # CSS placé avant Réglages > Téléphone Android et respectant le mode calme
    assert css.index("/* --- Capacités (#/capacites") < css.index("/* Réglages > Téléphone Android")
    assert "body.moins-animations .cap-carte" in css
    assert "prefers-reduced-motion: reduce" in css

    # Service worker et serveur statique
    assert '"/s/capacites.js"' in sw
    assert 'const CACHE = "guilde-v122";' in sw
    client = TestClient(creer_app(g, None, {"testserver"}))
    r = client.get("/s/capacites.js")
    assert r.status_code == 200 and "export function capacites" in r.text
