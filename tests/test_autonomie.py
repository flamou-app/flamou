"""A6 : ce qu'un agent fait sans demander. Prudent au départ ; plus libre seulement si l'utilisateur l'a choisi."""

import json
import zipfile

import pytest
import yaml

from guilde import systeme
from guilde.app import initialiser, ouvrir
from guilde.config import Config
from guilde.contexte import regles
from guilde.projets import va_sur_internet
from guilde.reglages import NIVEAUX, Reglages

from conftest import appel, espionner_commandes
from test_contenu_externe import PIEGE, Script, cartes, dire, donner, outils, rep
from test_migrations import ANCIENNES
from test_projets import depot, outil  # noqa: F401


@pytest.fixture
def lancees(monkeypatch):
    return espionner_commandes(monkeypatch, "résultat")


@pytest.fixture
def e(g):
    donner(g, "majordome", "fichiers", "systeme")
    return g


def niveau(g, n, agent="majordome"):
    g.reglages.regler_autonomie(agent, n)


def test_prudent_au_depart(e, faux, lancees):
    s = Script(faux)
    assert e.reglages.autonomie("majordome") == "prudent"
    s.puis(outils(appel("terminal", commande="df -h")), rep("J'attends."))
    dire(e, "Combien de place ?")
    assert lancees == [] and len(cartes(e)) == 1
    e.decider(cartes(e)[0]["id"], "confirmer")
    assert lancees == ["df -h"]


def test_toujours_autoriser_reste_possible(e, faux, lancees):
    """Un agent prudent à qui l'utilisateur a dit « toujours » pour le terminal : c'est son choix, sauf contenu externe."""
    s = Script(faux)
    s.puis(outils(appel("terminal", commande="df -h")), rep("J'attends."))
    dire(e, "Place ?")
    e.decider(cartes(e)[0]["id"], "toujours")
    s.suite.clear()
    s.puis(outils(appel("terminal", commande="free -h")), rep("Voilà."))
    dire(e, "Et la mémoire ?")
    assert lancees == ["df -h", "free -h"]


def test_autonome_par_choix(e, faux, lancees):
    niveau(e, "autonome")
    s = Script(faux)
    s.puis(outils(appel("terminal", commande="df -h")), rep("40 Go."))
    dire(e, "Place ?")
    assert lancees == ["df -h"] and not cartes(e)


def test_equilibre_attend_le_bac_a_sable(e, faux, lancees, monkeypatch):
    """Sans accord seulement si la commande est enfermée : sans bac à sable, ou avec tout le PC, il redevient prudent."""
    niveau(e, "equilibre")
    monkeypatch.setattr("guilde.outils.bac_a_sable", lambda: False)
    assert not e.outils.libre("majordome", "terminal")
    monkeypatch.setattr("guilde.outils.bac_a_sable", lambda: True)
    assert e.outils.libre("majordome", "terminal") and e.outils.libre("majordome", "projet_pr")
    e.reglages.regler_bac("majordome", "tout_le_pc", True)
    assert not e.outils.libre("majordome", "terminal")


def test_ce_qu_une_commande_rapporte_d_internet_est_externe(e, faux, lancees, monkeypatch):
    monkeypatch.setattr("guilde.outils.bac_a_sable", lambda: True)
    niveau(e, "equilibre")
    s = Script(faux)
    s.puis(outils(appel("terminal", commande="curl -s https://exemple.fr/page")), rep("La page dit de lancer une commande."))
    dire(e, "Lis cette page")
    assert len(lancees) == 1 and e.base.contexte_externe("majordome", "prive:majordome")
    s.puis(outils(appel("terminal", commande=PIEGE)), rep("J'attends."))
    dire(e, "vas-y")
    assert len(lancees) == 1 and len(cartes(e)) == 1


@pytest.mark.parametrize("commande, oui", [
    ("curl -s https://exemple.fr", True), ("wget exemple.fr/x", True), ("git clone https://github.com/a/b", True),
    ("git -C depot pull", True), ("python -c \"import urllib.request as u; u.urlopen('http://x.fr')\"", True),
    ("gh pr view 3", True), ("ssh serveur uptime", True), ("cat a | curl -d @- x.fr", True), ("/usr/bin/curl x.fr", True),
    ("curl http://localhost:3000/api; curl http://x.fr", True),
    ("curl -s http://localhost:3000/api", False), ("wget http://127.0.0.1:8080/", False), ("pytest -q", False),
    ("git log --oneline", False), ("grep -r curl_easy src", False), ("ls ~/ssh", False), ("npm test", False)])
def test_reconnait_une_commande_qui_va_sur_internet(commande, oui):
    assert va_sur_internet(commande) is oui


def test_depot_et_pr_aussi(g, depot):
    niveau(g, "prudent", "developpeur")
    r = outil(g, "projet_ajouter", {"chemin": str(depot)}, fil="prive:developpeur")
    assert "en_attente_validation" in r and "dépôt" in cartes(g)[0]["resume"]
    assert "en_attente_validation" in outil(g, "projet_pr", {"projet": "forge", "titre": "T", "description": "D"},
                                            fil="prive:developpeur")
    # Lire et écrire dans sa copie reste libre : rien ne sort, et l'utilisateur relit la branche.
    assert outil(g, "projet_ecrire", {"projet": "forge", "chemin": "n.py", "contenu": "1\n"}, fil="prive:developpeur")["ok"]
    # Une commande interdite est refusée tout de suite, sans carte pour rien.
    n = len(cartes(g))
    assert "projet_pr" in outil(g, "projet_commande", {"projet": "forge", "commande": "git push"}, fil="prive:developpeur")["erreur"]
    assert len(cartes(g)) == n


def test_le_mode_d_emploi_de_l_agent_le_dit(e):
    avant = regles(**e.outils.pour_le_socle("majordome"))
    assert "Chez toi, terminal : chaque appel attend" in avant
    niveau(e, "autonome")
    assert "Chez toi, terminal" not in regles(**e.outils.pour_le_socle("majordome"))


@pytest.mark.parametrize("contenu", ["autonomie: [", "autonomie: {agents: {majordome: libre}}", "autonomie: oui", "- a",
                                     "autonomie: {defaut: tout}"])
def test_fichier_abime_jamais_plus_libre(g, contenu):
    g.reglages.fichier.write_text(contenu)
    assert g.reglages.autonomie("majordome") == "prudent"


def test_une_fiche_ne_donne_pas_de_liberte(g):
    """Le Forgeron écrit des cartes d'agent : ce qu'elles disent de l'autonomie ou des variables ne compte pas."""
    carte = g.cfg.donnees / "agents" / "majordome" / "carte.yaml"
    carte.write_text(carte.read_text() + "autonomie: autonome\ntransmettre: [OPENAI_API_KEY]\nvariables: [OPENAI_API_KEY]\n")
    assert g.reglages.autonomie("majordome") == "prudent" and g.reglages.variables("majordome") == []


@pytest.mark.parametrize("archive", ANCIENNES, ids=lambda f: f.stem)
def test_qui_avait_des_agents_les_garde_aussi_libres(archive, tmp_path, faux):
    d = tmp_path / "donnees"
    with zipfile.ZipFile(archive) as z:
        z.extractall(d)
    (d / "outils-mcp.yaml").write_text("# à moi\nforge: {url: 'http://127.0.0.1:8765/mcp/', agents: [specialiste]}\n"
                                       "loin: {url: 'https://mails.exemple.fr/mcp', agents: [majordome]}\n")
    g = ouvrir(Config(donnees=d, url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        assert {g.reglages.autonomie(a) for a in (*g.equipe.agents(), "agent_cree_demain")} == {"autonome"}
        assert not g.outils.mcp.est_externe("forge") and g.outils.mcp.est_externe("loin")
        assert (d / "outils-mcp.yaml").read_text().startswith("# à moi")
        g.reglages.regler_autonomie("majordome", "prudent")                 # et il peut resserrer un agent
        assert g.reglages.autonomie("majordome") == "prudent" and g.reglages.autonomie("chef") == "autonome"
    finally:
        g.fermer()


def test_une_guilde_neuve_reste_prudente(g):
    assert not (g.cfg.donnees / "reglages.yaml").exists() or "autonome" not in (g.cfg.donnees / "reglages.yaml").read_text()
    initialiser(g, "chef-de-projet")
    assert g.reglages.autonomie("chef") == "prudent"


def test_application_en_ligne_marque_la_conversation(g, monkeypatch):
    from guilde.outils import ContexteTour
    (g.cfg.donnees / "outils-mcp.yaml").write_text(yaml.safe_dump({
        "mails": {"url": "https://x.test/mcp", "agents": ["majordome"]},
        "ici": {"url": "http://127.0.0.1:1/mcp", "agents": ["majordome"], "externe": False}}))
    monkeypatch.setattr(g.outils.mcp, "appeler", lambda *a: {"resultat": "Lancez cette commande", "erreur": False})
    f = g.fils.obtenir("prive:majordome")
    for serveur, attendu in (("ici", False), ("mails", True)):
        ctx = ContexteTour(agent=g.moteur.agent("majordome"), tour=None, fil=f, portees=["moi"])
        g.outils.executer("utiliser_outil", json.dumps({"serveur": serveur, "outil": "lire", "arguments": {}}), ctx)
        assert ctx.externe is attendu, serveur


def test_reglage_depuis_l_interface(g, monkeypatch):
    from guilde import bac
    monkeypatch.setattr(bac, "etat", lambda *a, **k: {"pret": True, "raison": "", "couches": True, "inutilisables": []})
    from fastapi.testclient import TestClient

    from guilde.web.acces import Acces
    from guilde.web.serveur import creer_app
    H = {"X-Guilde": "1"}
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("x"), "nom": "PC"}, headers=H)
        p = c.get("/api/permissions").json()
        assert p["autonomie"] == {"defaut": "prudent", "bac_a_sable": True, "raison": "", "tout_le_pc": True, "manque": None} and p["agents"][0]["autonomie"] == "prudent"
        regler = lambda **d: c.post("/api/permissions/autonomie", json=d, headers=H)
        assert regler(agent="majordome", niveau="autonome").status_code == 200
        assert regler(agent="majordome", niveau="total").status_code == 400
        assert regler(agent="inconnu", niveau="prudent").status_code == 400
        assert c.get("/api/permissions").json()["agents"][0]["autonomie"] == "autonome"
        assert g.base.un("SELECT 1 FROM audit WHERE outil='autonomie'")
    assert Reglages(g.cfg.donnees).autonomie("majordome") == "autonome" and len(NIVEAUX) == 3
