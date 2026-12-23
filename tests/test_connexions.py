"""Premier appareil, « Créer un agent » et page Connexions : connecter, tester, attribuer, déconnecter, et attaques."""

import json
import shutil
import sys
import urllib.parse
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde import systeme
from guilde.app import initialiser
from guilde.comptes import Comptes
from guilde.mcp import ServeursMCP
from guilde.outils import ContexteTour
from guilde.trousseau import TrousseauMemoire
from guilde.web.serveur import creer_app

sys.path.insert(0, str(Path(__file__).parent / "aides"))
from faux_courrier import FauxCourrier                # noqa: E402
from faux_service import FauxService                  # noqa: E402

H = {"X-Guilde": "1"}
MDP = "clé-secrète"


@pytest.fixture
def ouvertes(monkeypatch):
    """Les adresses que Flamou ouvre dans le navigateur du PC."""
    vues = []
    monkeypatch.setattr(systeme, "ouvrir_page", lambda url: vues.append(url) or True)
    return vues


@pytest.fixture
def pc(g, ouvertes):
    shutil.rmtree(g.cfg.donnees / "agents" / "majordome")          # comme une installation vierge
    (g.cfg.donnees / "comptes.yaml").unlink()
    (g.cfg.donnees / "navigateur.yaml").unlink()
    g.outils.navigateur.creer_exemple()
    t = TrousseauMemoire()
    g.outils.comptes = Comptes(g.cfg.donnees, t)
    g.outils.mcp = ServeursMCP(g.cfg.donnees, t)
    app = creer_app(g, None, {"127.0.0.1:8600", "localhost:8600", "pc.exemple.ts.net:8600"})
    with TestClient(app, base_url="http://127.0.0.1:8600", client=("127.0.0.1", 50000)) as c:
        c.g, c.trousseau, c.appli, c.ouvertes = g, t, app, ouvertes
        yield c
    g.outils.comptes.fermer()


def entrer(c):
    assert c.post("/api/ouvrir-ici", headers=H).status_code == 200
    code = c.ouvertes[-1].split("#")[1]
    assert c.post("/api/appairer", json={"code": code, "nom": "PC"}, headers=H).status_code == 200
    return c


@pytest.fixture
def client(pc):
    entrer(pc)
    for m in ("majordome", "relecteur"):
        initialiser(pc.g, m)
    return pc


def outil(g, qui, nom_, **a):
    fil = g.fils.obtenir(f"prive:{qui}")
    c = ContexteTour(agent=g.moteur.agent(qui), tour=None, fil=fil, portees=g.fils.portees(fil, qui))
    return json.loads(g.outils.executer(nom_, json.dumps(a), c))


# --- premier appareil ----------------------------------------------------------------------------------

def test_premier_appareil_sur_ce_pc(pc):
    assert pc.get("/api/ici").json() == {"ici": True, "premier": True}
    r = pc.post("/api/ouvrir-ici", headers=H)
    code = pc.ouvertes[0].split("#")[1]
    assert pc.ouvertes[0].startswith("http://127.0.0.1:8600/appairer#") and code not in r.text      # le demandeur ne le voit pas
    entrer(pc)
    assert pc.get("/api/ici").json() == {"ici": True, "premier": False}
    assert pc.get("/api/agents").json()["agents"] == []                                  # installation vierge : tout marche


@pytest.mark.parametrize("client_,base,entetes", [
    (("192.168.1.20", 50000), "http://127.0.0.1:8600", {}),                              # un autre appareil du réseau
    (("100.64.0.9", 50000), "http://pc.exemple.ts.net:8600", {}),
    (("127.0.0.1", 50000), "http://pc.exemple.ts.net:8600", {}),                         # relais Tailscale : liaison locale, nom du réseau
    (("127.0.0.1", 50000), "http://127.0.0.1:8600", {"X-Forwarded-For": "192.168.1.20"}),
    (("127.0.0.1", 50000), "http://127.0.0.1:8600", {"Tailscale-User-Login": "x"}),
    (("127.0.0.1", 50000), "http://127.0.0.1:8600", {"Forwarded": "for=192.168.1.20"}),
])
def test_personne_d_autre_ne_prend_le_premier_appareil(pc, client_, base, entetes):
    c = TestClient(pc.appli, base_url=base, client=client_)
    if client_[0] == "192.168.1.20":       # hors de ce PC et de Tailscale : refusé dès l'entrée
        assert c.get("/api/ici", headers=entetes).status_code == 403
        assert not pc.ouvertes
        return
    assert c.post("/api/ouvrir-ici", headers={**H, **entetes}).status_code == 403
    assert c.get("/api/ici", headers=entetes).json() == {"ici": False, "premier": False}
    assert not pc.ouvertes


def test_un_site_ouvert_dans_le_navigateur_ne_peut_rien(pc):
    """Une page malveillante ouverte sur le PC : ni demande simple, ni autre origine, ni faux nom de domaine."""
    assert pc.post("/api/ouvrir-ici").status_code == 403
    assert pc.post("/api/ouvrir-ici", headers={**H, "Origin": "https://mechant.example"}).status_code == 403
    assert pc.post("/api/ouvrir-ici", headers={**H, "Host": "mechant.example:8600"}).status_code == 421
    assert not pc.ouvertes
    assert [pc.post("/api/ouvrir-ici", headers=H).status_code for _ in range(6)] == [200] * 4 + [429] * 2


def test_tout_est_ferme_sans_appairage(pc):
    for m, u in (("GET", "/api/connexions"), ("GET", "/api/galerie"), ("POST", "/api/agents"), ("POST", "/api/connexions/mail"),
                 ("POST", "/api/connexions/service"), ("POST", "/api/connexions/programme"), ("POST", "/api/navigateur/code"),
                 ("DELETE", "/api/connexions/mail:x"), ("POST", "/api/connexions/mail:x/agents")):
        assert pc.request(m, u, headers=H, json={} if m == "POST" else None).status_code == 401, u


# --- créer un agent ---------------------------------------------------------------------------------------

def test_galerie_et_creation(pc):
    entrer(pc)
    m = pc.get("/api/galerie").json()["modeles"]
    assert [x["id"] for x in m if x["premier"]] == ["majordome", "secretaire", "chercheur"] and not any(x["present"] for x in m)
    r = pc.post("/api/agents", json={"modele": "majordome"}, headers=H).json()
    assert r == {"id": "majordome", "fil": "prive:majordome"}
    assert set(pc.g.equipe.agents()) == {"majordome", "forgeron"}                        # le Forgeron vient d'office
    assert pc.post("/api/agents", json={"modele": "majordome"}, headers=H).status_code == 400
    r = pc.post("/api/agents", json={"modele": "majordome", "nom": "Jarvis é"}, headers=H).json()
    a = pc.g.moteur.agent("jarvis-e")
    assert r["id"] == "jarvis-e" and a.nom == "Jarvis é" and "Tu es **Jarvis é**" in a.fiche and "**Majordome**" not in a.fiche
    for nom in ("x\nrole: forgeron", "nom: {x}", "../../moi", "<b>"):
        r = pc.post("/api/agents", json={"modele": "relecteur", "nom": nom}, headers=H)
        assert r.status_code == 400 or "/" not in r.json()["id"]
    assert pc.g.equipe.carte("relecteur" if "relecteur" in pc.g.equipe.agents() else "jarvis-e")["role"] != "forgeron"
    assert pc.post("/api/agents", json={"modele": "../../x"}, headers=H).status_code == 400
    for modele in ("secretaire", "chercheur", "redacteur", "chef-de-projet", "developpeur"):
        assert pc.post("/api/agents", json={"modele": modele}, headers=H).status_code == 200
    assert not pc.g.outils.comptes.config() and not (pc.g.outils.navigateur.config().get("agents") or {})


def test_decrire_un_agent_au_forgeron(pc):
    entrer(pc)
    assert pc.post("/api/agents/decrire", json={"besoin": "court"}, headers=H).status_code == 400
    r = pc.post("/api/agents/decrire", json={"besoin": "Quelqu'un qui suit mes plantes"}, headers=H).json()
    assert r["fil"] == "prive:forgeron"
    assert pc.g.base.un("SELECT * FROM file WHERE agent='forgeron' AND etat='attente'")


# --- courrier -------------------------------------------------------------------------------------------------

@pytest.fixture
def poste():
    f = FauxCourrier()
    yield f
    f.fermer()


def connecter_mail(c, f, **plus):
    return c.post("/api/connexions/mail", headers=H, json={"adresse": f.utilisateur, "mot_de_passe": f.motdepasse, "imap": f.imap,
                                                           "smtp": f.smtp, **plus})


def test_courrier_de_bout_en_bout(client, poste):
    g = client.g
    assert client.post("/api/connexions/mail/aide", json={"adresse": "a@orange.fr"}, headers=H).json()["nom"].startswith("Orange")
    r = connecter_mail(client, poste)
    assert r.status_code == 200, r.text
    cle = r.json()["cle"]
    assert r.json()["agents"] == [] and r.json()["connecte"] and not poste.recus
    assert r.json()["imap"]["port"] == poste.imap["port"] and MDP not in r.text          # de quoi se reconnecter sans tout remplir
    assert "pas accès" in outil(g, "majordome", "mail_chercher", compte=cle.split(":")[1], requete="x").get("erreur", "pas accès")
    assert client.post(f"/api/connexions/{cle}/agents", json={"agents": ["majordome"]}, headers=H).json()["agents"] == ["majordome"]
    poste.deposer(b"Subject: Bonjour\r\n\r\nsalut")
    assert "Bonjour" in outil(g, "majordome", "mail_chercher", requete="")["mails"]
    assert client.post(f"/api/connexions/{cle}/tester", headers=H).json()["ok"]
    # Mot de passe changé chez le fournisseur : dit sur la page, une alerte, puis reconnexion sans perdre les agents.
    poste.motdepasse = "nouveau"
    r = client.post(f"/api/connexions/{cle}/tester", headers=H).json()
    assert not r["ok"] and MDP not in json.dumps(r)
    for _ in range(3):
        g.connexions.verifier()
    assert g.base.un("SELECT COUNT(*) AS n FROM journal WHERE texte LIKE 'ALERTE%'")["n"] == 1
    assert connecter_mail(client, poste).json()["agents"] == ["majordome"]
    e = client.get("/api/connexions").json()
    assert len([c for c in e["connexions"] if c["genre"] == "mail"]) == 1 and "nouveau" not in json.dumps(e)
    assert client.delete(f"/api/connexions/{cle}", headers=H).json()["ok"]
    assert not client.trousseau.lister() and not g.outils.comptes.config()
    assert "erreur" in outil(g, "majordome", "mail_chercher", compte=cle.split(":")[1], requete="x")


def test_courrier_refuse_ne_laisse_rien(client, poste):
    r = connecter_mail(client, poste, mot_de_passe="pas-le-bon-mdp")
    assert r.status_code == 400 and "pas-le-bon-mdp" not in r.text and "mot de passe" in r.text
    assert not client.trousseau.lister() and not client.g.outils.comptes.config()
    assert client.post("/api/connexions/mail", json={"adresse": "a@outlook.com", "mot_de_passe": "x"}, headers=H).status_code == 400
    r = connecter_mail(client, poste, smtp={**poste.smtp, "securite": "aucune"})
    assert r.status_code == 400 and "protégée" in r.text


# --- service par compte ----------------------------------------------------------------------------------------

@pytest.fixture
def service():
    s = FauxService(mode="recent")
    yield s
    s.fermer() if hasattr(s, "fermer") else None


def brancher(c, s, **plus):
    vu = c.post("/api/connexions/service/sonder", json={"url": s.url}, headers=H)
    assert vu.status_code == 200, vu.text
    assert vu.json()["acces"] == "compte" and vu.json()["chez"]
    r = c.post("/api/connexions/service", json={"url": s.url, "acces": "compte", "nom": "Mes notes", **plus}, headers=H)
    assert r.status_code == 200, r.text
    return r.json()


def test_service_par_compte_de_bout_en_bout(client, service):
    g = client.g
    r = brancher(client, service)
    assert r["cle"] == "service:mes-notes" and "mes-notes" not in g.outils.mcp.config()      # rien avant l'accord de l'utilisateur
    retour = service.accepter(r["adresse"])
    retour = retour if isinstance(retour, str) else "http://127.0.0.1:8600/retour/connexion?" + urllib.parse.urlencode(retour)
    assert retour.startswith("http://127.0.0.1:8600/retour/connexion?")
    # Le navigateur revient d'un autre site : le cookie « strict » n'est pas envoyé.
    sans_cookie = TestClient(client.appli, base_url="http://127.0.0.1:8600", client=("127.0.0.1", 50001))
    p = sans_cookie.get(retour)
    assert "Mes notes est connecté" in p.text and "code" not in p.text.replace("charset", "") and p.headers["referrer-policy"] == "no-referrer"
    assert "n'a pas abouti" in sans_cookie.get(retour).text.replace("&#x27;", "'")              # une seule fois
    c = next(x for x in client.get("/api/connexions").json()["connexions"] if x["cle"] == r["cle"])
    assert c["agents"] == [] and c["connecte"]
    assert "pas accès" in outil(g, "majordome", "utiliser_outil", serveur="mes-notes", outil="search_pages", arguments={})["erreur"]
    client.post(f"/api/connexions/{r['cle']}/agents", json={"agents": ["majordome"]}, headers=H)
    assert "mes-notes" in json.dumps(outil(g, "majordome", "outils_externes"))
    assert client.post(f"/api/connexions/{r['cle']}/tester", headers=H).json()["ok"]
    d = client.get(f"/api/connexions/{r['cle']}").json()
    assert {o["nom"]: (o["accord"], o["accord_impose"]) for o in d["outils"]} == {            # dès la première visite
        "search_pages": (False, False), "create_page": (True, False), "sendMessage": (True, True)}
    tout = json.dumps(client.get("/api/connexions").json()) + json.dumps(d)
    secret = client.trousseau.lire("mcp:mes-notes:compte")
    assert json.loads(secret)["acces"] not in tout
    g.base.x("INSERT INTO regles(agent, outil, cree_le) VALUES('majordome','utiliser_outil:mes-notes/x','2026-01-01')")
    assert client.delete(f"/api/connexions/{r['cle']}", headers=H).json()["ok"]
    assert not client.trousseau.lister() and "mes-notes" not in g.outils.mcp.config()
    assert not g.base.un("SELECT * FROM regles WHERE active=1 AND outil LIKE 'utiliser%'")
    assert not (g.cfg.donnees / "mcp-listes" / "mes-notes.json").exists()


def test_retour_force(client, service):
    """Une page qui fait charger l'adresse de retour avec un code à elle : rien n'est connecté, rien n'est recopié."""
    brancher(client, service)
    for q in ("code=x&state=devine", "", "code=<script>alert(1)</script>&state=<b>", "error=access_denied&state=x"):
        p = client.get("/retour/connexion?" + q)
        assert "Pas connecté" in p.text and "<script" not in p.text and "access_denied" not in p.text
    ailleurs = TestClient(client.appli, base_url="http://pc.exemple.ts.net:8600", client=("100.64.0.9", 1))
    assert ailleurs.get("/retour/connexion?code=x&state=y").status_code == 403
    assert client.g.outils.mcp.config() == {}


def test_depuis_le_telephone(client, service):
    """Un compte ou un programme se règlent sur le PC ; le reste marche aussi du téléphone."""
    tel = TestClient(client.appli, base_url="http://pc.exemple.ts.net:8600", client=("100.64.0.9", 1), cookies=dict(client.cookies))
    assert tel.get("/api/connexions").json()["ici"] is False
    r = tel.post("/api/connexions/service", json={"url": service.url, "acces": "compte"}, headers=H)
    assert r.status_code == 400 and "sur le PC" in r.text
    assert tel.post("/api/connexions/programme", json={"nom": "x", "commande": "touch /tmp/x"}, headers=H).status_code == 403


def test_adresses_refusees(client):
    for url in ("http://exemple.com/mcp", "https://moi:mdp@exemple.com/mcp", "file:///etc/passwd", "https://exemple.com/mcp?api_key=abc",
                "https://exemple.com/s/a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6/mcp", "", None):
        r = client.post("/api/connexions/service/sonder", json={"url": url}, headers=H)
        assert r.status_code == 400, url
        r = client.post("/api/connexions/service", json={"url": url, "acces": "aucun"}, headers=H)
        assert r.status_code == 400, url
    assert client.g.outils.mcp.config() == {}


# --- programme de ce PC ------------------------------------------------------------------------------------------

def test_programme_de_ce_pc(client):
    commande = f'"{sys.executable}" "{Path(__file__).parent / "aides" / "faux_mcp_stdio.py"}"'
    r = client.post("/api/connexions/programme", headers=H, json={"nom": "Outils maison", "commande": commande,
                                                                  "variables": {"CLE_API": "tres-secret-42"}})
    assert r.status_code == 200, r.text
    assert r.json()["agents"] == [] and r.json()["genre"] == "programme"
    assert "tres-secret-42" not in (client.g.cfg.donnees / "outils-mcp.yaml").read_text() + r.text
    assert client.trousseau.lister() == ["mcp:outils-maison:env"]
    r = client.post("/api/connexions/programme", headers=H, json={"nom": "Absent", "commande": "programme-qui-n-existe-pas"})
    assert r.status_code == 400 and "absent" not in client.g.outils.mcp.config()
    assert client.delete("/api/connexions/service:outils-maison", headers=H).json()["ok"] and not client.trousseau.lister()


def test_reglages_a_la_main_gardes(client):
    f = client.g.cfg.donnees / "outils-mcp.yaml"
    f.write_text("# à moi\nforge:\n  description: 3D\n  url: http://127.0.0.1:1/mcp\n  agents: [majordome]\n  natifs: [x]\n")
    c = next(x for x in client.get("/api/connexions").json()["connexions"] if x["cle"] == "service:forge")
    assert c["nom"] == "Forge" and not c["deconnectable"]
    assert client.delete("/api/connexions/service:forge", headers=H).status_code == 400
    client.post("/api/connexions/service:forge/agents", json={"agents": ["majordome", "relecteur"]}, headers=H)
    t = f.read_text()
    assert t.startswith("# à moi") and "natifs" in t and "relecteur" in t


# --- navigateur ---------------------------------------------------------------------------------------------------

def test_navigateur(client):
    nav = next(x for x in client.get("/api/connexions").json()["connexions"] if x["genre"] == "navigateur")
    assert nav["agents"] == [] and nav["jamais"]
    code = client.post("/api/navigateur/code", headers=H).json()["code"]
    assert client.g.outils.navigateur.jeton_valide(code)
    client.post("/api/connexions/navigateur:chrome/agents", json={"agents": ["majordome"]}, headers=H)
    client.g.outils.navigateur.verifier_acces("majordome", "https://exemple.com/")
    with pytest.raises(ValueError):
        client.g.outils.navigateur.verifier_acces("relecteur")
    client.delete("/api/connexions/navigateur:chrome", headers=H)
    assert not client.g.outils.navigateur.jeton_valide(code) and not client.g.outils.navigateur.jeton_valide("")


# --- plus aucune commande à taper -------------------------------------------------------------------------------------

def test_aucune_commande_dans_l_interface():
    import re
    racine = Path(__file__).parent.parent
    for f in [*racine.glob("guilde/**/*.py"), *racine.glob("guilde/web/statique/*"), *racine.glob("extension/*"),
              *racine.glob("guilde/modeles-agents/*/*")]:
        if f.name == "cli.py" or f.suffix not in (".py", ".js", ".html", ".md", ".yaml"):
            continue
        for l in f.read_text(encoding="utf-8").splitlines():
            m = re.search(r"\bguilde (compte|tache|valider|etat|init|appairer|navigateur|agent|serveur|parler)\b", l)
            assert not m, f"{f.name} : {l.strip()[:120]}"
