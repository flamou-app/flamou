"""Phase 3 : l'API de l'interface web (sécurité d'abord), avec le faux Qwen4."""

import json

import pytest
from fastapi.testclient import TestClient

from conftest import appel
from guilde.app import initialiser
from guilde.produit import CODE_SOURCE, PRODUIT
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}


def vider_file(g):
    for _ in range(50):
        r = g.base.un("SELECT * FROM file WHERE etat='attente' AND type IN ('tour','message') ORDER BY priorite, id LIMIT 1")
        if r is None:
            return
        g.base.x("UPDATE file SET etat='fini' WHERE id=?", (r["id"],))
        g.moteur.tour(r["agent"], r["fil"])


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


def test_pages_et_entetes_de_securite(web):
    r = web.get("/")
    assert r.status_code == 200 and f"<title>{PRODUIT}</title>" in r.text
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert web.get("/s/app.js").status_code == 200 and web.get("/sw.js").status_code == 200
    assert web.get("/s/..%2Fserveur.py").status_code == 404
    assert web.get("/s/serveur.py").status_code == 404
    # une page restée ouverte sur le téléphone voit que l'interface a changé, et se recharge
    assert r.headers["x-guilde-version"] and web.get("/api/moi").headers["x-guilde-version"] == r.headers["x-guilde-version"]


def test_hote_inconnu_refuse(web):
    assert web.get("/", headers={"Host": "attaquant.example"}).status_code == 421


def test_api_fermee_sans_appairage(web):
    assert web.get("/api/etat").status_code == 401
    assert web.get("/api/fils").status_code == 401


def test_appairage_a_usage_unique(web, g):
    code = Acces(g.base).creer_code("téléphone")
    r = web.post("/api/appairer", json={"code": code, "nom": "téléphone"}, headers=H)
    assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower()
    assert "samesite=strict" in r.headers["set-cookie"].lower()
    assert web.get("/api/etat").status_code == 200
    web.cookies.clear()
    assert web.post("/api/appairer", json={"code": code}, headers=H).status_code == 400       # déjà utilisé
    assert web.post("/api/appairer", json={"code": "FAUX"}, headers=H).status_code == 400


def test_code_expire(web, g):
    code = Acces(g.base).creer_code("vieux")
    g.base.x("UPDATE appairages SET expire='2000-01-01T00:00:00+01:00'")
    assert web.post("/api/appairer", json={"code": code}, headers=H).status_code == 400


def test_requetes_d_un_autre_site_refusees(client):
    assert client.post("/api/stop").status_code == 403                                   # sans en-tête X-Guilde
    assert client.post("/api/stop", headers={**H, "Origin": "https://attaquant.example"}).status_code == 403
    assert client.post("/api/stop", headers={**H, "Origin": "http://testserver"}).status_code == 200
    assert client.get("/api/etat").json()["arret_global"] is True
    client.post("/api/reprendre", headers=H)
    assert client.get("/api/etat").json()["arret_global"] is False


def test_conversation_de_bout_en_bout(client, g, faux):
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "Bien reçu, l'utilisateur."}
    r = client.post("/api/salons", json={"nom": "atelier", "membres": ["chef", "specialiste"], "projet": "drone"}, headers=H)
    assert r.json()["id"] == "salon:atelier"
    assert client.post("/api/fils/salon:atelier/messages", json={"texte": "Bonjour"}, headers=H).status_code == 200
    vider_file(g)
    fils = {f["id"]: f for f in client.get("/api/fils").json()["fils"]}
    assert fils["salon:atelier"]["non_lus"] == 1 and fils["salon:atelier"]["dernier"]["nom"] == "Chef"
    d = client.get("/api/fils/salon:atelier/messages").json()
    assert [m["auteur"] for m in d["messages"]] == ["utilisateur", "agent:chef"]
    assert client.get("/api/fils").json()["fils"][0]["non_lus"] == 0                    # lu en l'ouvrant
    assert client.post("/api/fils/dm:chef~specialiste/messages", json={"texte": "x"}, headers=H).status_code == 400
    assert "Objectif" in client.get("/api/fils/salon:atelier/fil-rouge").json()["rendu"]


def test_agents_etats_et_memoire(client, g):
    agents = {a["id"]: a for a in client.get("/api/agents").json()["agents"]}
    assert agents["chef"]["avatar"]["couleur"] and agents["chef"]["activite"] == "repos"
    client.post("/api/agents/chef/etat", json={"etat": "pause"}, headers=H)
    assert client.get("/api/etat").json()["agents"]["chef"] == "pause"
    s = client.post("/api/souvenirs", json={"portee": "moi", "type": "preference", "texte": "L'utilisateur aime le PETG"}, headers=H).json()
    n = client.put(f"/api/souvenirs/{s['id']}", json={"texte": "L'utilisateur aime le PETG-CF"}, headers=H).json()
    mem = client.get("/api/agents/majordome/memoire?perimes=1").json()["portees"]
    moi = next(p for p in mem if p["portee"] == "moi")["souvenirs"]
    assert [x["perime_le"] is not None for x in moi] == [True, False]
    client.delete(f"/api/souvenirs/{n['id']}", headers=H)
    assert not g.souvenirs.chercher("PETG-CF", ["moi"])


def test_carte_de_validation_depuis_l_interface(client, g, faux):
    faux.repondre = lambda msgs, o: ({"role": "assistant", "content": "", "tool_calls": [appel("supprimer_fichier", chemin="a.md")]}
                                     if msgs[-1]["role"] == "user" and "Supprime" in msgs[-1]["content"]
                                     else {"role": "assistant", "content": "D'accord."})
    dossier = g.cfg.donnees / "agents" / "specialiste" / "partage"
    dossier.mkdir(parents=True)
    (dossier / "a.md").write_text("x")
    client.post("/api/fils/prive:specialiste/messages", json={"texte": "Supprime a.md"}, headers=H)
    vider_file(g)
    v = client.get("/api/validations").json()["validations"]
    assert len(v) == 1 and v[0]["arguments"] == {"chemin": "a.md"} and (dossier / "a.md").exists()
    assert client.get("/api/etat").json()["agents"]["specialiste"] == "attend"
    r = client.post(f"/api/validations/{v[0]['id']}", json={"decision": "confirmer"}, headers=H).json()
    assert r["etat"] == "confirmee" and not (dossier / "a.md").exists()


def test_taches_depuis_l_interface(client, g):
    n = client.post("/api/taches", json={"titre": "Fiche TPU", "pour": "specialiste", "demande": "Écris-la"}, headers=H).json()["tache"]
    t = client.get(f"/api/taches/{n}").json()
    assert t["tache"]["nom_responsable"] == "Spécialiste 3D" and t["historique"][0]["evenement"] == "creation"
    client.post(f"/api/taches/{n}/annuler", headers=H)
    assert client.get("/api/taches").json()["taches"] == []
    assert len(client.get("/api/taches?toutes=1").json()["taches"]) == 1


def test_appareils_revocation(client, g):
    r = client.post("/api/appairages", json={"nom": "téléphone"}, headers=H).json()
    assert "<svg" in r["qr"] and r["url"].endswith("/appairer#" + r["code"])
    moi = client.get("/api/appareils").json()["moi"]
    client.delete(f"/api/appareils/{moi}", headers=H)
    assert client.get("/api/etat").status_code == 401


def test_flux_d_evenements(client):
    with client.stream("GET", "/api/evenements") as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        lignes = []
        for ligne in r.iter_lines():
            if ligne.startswith("data:"):
                lignes.append(json.loads(ligne[5:]))
                break
    assert lignes[0]["type"] == "etat" and "agents" in lignes[0]


def test_notification_sans_doublon():
    from guilde.web.serveur import choisir_notification as c
    t = 1000.0
    personne = {}
    regarde_pc = {1: {"visible": True, "vu": t - 10}, 2: {"visible": False, "vu": t - 5}}
    parti = {1: {"visible": True, "vu": t - 600}}
    assert c("salon:a", "agent:chef", "Fini", regarde_pc, [1, 2], t) == {"mode": "discret", "appareils": [1]}
    assert c("salon:a", "agent:chef", "Fini", personne, [1, 2], t) == {"mode": "systeme", "appareils": [1, 2]}
    assert c("salon:a", "agent:chef", "Fini", parti, [1, 2], t)["mode"] == "systeme"     # vu il y a 10 min : absent
    assert c("salon:a", "utilisateur", "x", personne, [1, 2], t) is None
    assert c("tache:3", "agent:chef", "x", personne, [1, 2], t) is None                  # travail entre agents
    assert c("dm:a~b", "agent:chef", "x", personne, [1, 2], t) is None
    assert c("salon:a", "guilde", "T-1 confiée à X", personne, [1, 2], t) is None
    assert c("salon:a", "guilde", "ALERTE : T-1 bloquée", personne, [1, 2], t)["mode"] == "systeme"
    assert c("prive:x", "guilde", "Carte de validation V-1 : …", personne, [1], t)["appareils"] == [1]


def test_requetes_paralleles_toutes_authentifiees(client):
    """Régression : des lectures concurrentes sur la connexion partagée renvoyaient parfois 401."""
    from concurrent.futures import ThreadPoolExecutor
    chemins = ["/api/validations", "/api/lecons", "/api/taches", "/api/agents", "/api/fils", "/api/etat"] * 15
    with ThreadPoolExecutor(8) as ex:
        codes = list(ex.map(lambda c: client.get(c).status_code, chemins))
    assert set(codes) == {200}


def test_carte_installation_agent_montre_avant_apres(client, g):
    from guilde.fiches import installer_modele
    installer_modele(g.cfg.donnees, "forgeron")
    f = g.outils.forgeron
    f.brouillon("relecteur")       # coaching : part de la fiche en service
    fiche = g.cfg.donnees / "forgeron" / "relecteur" / "fiche.md"
    fiche.write_text(fiche.read_text() + "\n# Ajout\nTu cites toujours la ligne fautive.\n")
    g.validations.demander("forgeron", "prive:forgeron", "forge_installer",
                           json.dumps({"agent": "relecteur", "resume": "cite la ligne"}), "installer relecteur")
    v = client.get("/api/validations").json()["validations"][0]
    assert not v["avant_apres"]["nouvel_agent"] and "+Tu cites toujours la ligne fautive." in v["avant_apres"]["difference"]
    r = client.post(f"/api/validations/{v['id']}", json={"decision": "confirmer"}, headers=H).json()
    assert r["etat"] == "confirmee" and f.versions("relecteur") == ["v1"]


def test_routines_et_activite_depuis_l_interface(client, g):
    r = client.post("/api/routines/suivi-forge", json={"agent": "chef", "genre": "responsabilite",
                                                       "quand": "chaque jour 18:00", "consigne": "Suis Forge."}, headers=H)
    assert r.status_code == 200
    assert client.post("/api/routines/x", json={"agent": "chef", "consigne": "x"}, headers=H).status_code == 400
    noms = [x["nom"] for x in client.get("/api/routines").json()["routines"]]
    assert {"matin", "consolidation", "suivi-forge"} <= set(noms)
    assert [x["nom"] for x in client.get("/api/activite").json()["responsabilites"]] == ["suivi-forge"]
    client.post("/api/routines/suivi-forge/actif", json={"actif": False}, headers=H)
    assert g.routines.config()["suivi-forge"]["actif"] is False
    client.post("/api/routines/suivi-forge/lancer", json={}, headers=H)
    assert g.base.un("SELECT 1 FROM file WHERE type='routine' AND fil='routine:suivi-forge'")
    client.delete("/api/routines/suivi-forge", headers=H)
    assert "suivi-forge" not in g.routines.config()


def test_permissions_et_trousseau_depuis_l_interface(client, g):
    p = client.get("/api/permissions").json()
    maj = next(a for a in p["agents"] if a["id"] == "majordome")
    assert {"nom": "gmail", "acces": True} in maj["acces"]["compte"]
    assert client.post("/api/permissions", json={"agent": "chef", "genre": "compte", "nom": "gmail", "acces": True},
                       headers=H).status_code == 200
    assert "chef" in g.outils.comptes.config()["gmail"]["agents"]
    assert (g.cfg.donnees / "comptes.yaml").read_text().startswith("# Comptes de l'utilisateur")   # commentaires gardés
    client.post("/api/permissions", json={"agent": "chef", "genre": "compte", "nom": "gmail", "acces": False}, headers=H)
    assert "chef" not in g.outils.comptes.config()["gmail"]["agents"]
    assert client.post("/api/secrets", json={"cle": "essai:jeton", "valeur": "VALEUR-SECRETE"}, headers=H).status_code == 200
    assert "essai:jeton" in client.get("/api/permissions").json()["secrets"]
    assert "VALEUR-SECRETE" not in json.dumps(client.get("/api/permissions").json())
    assert "VALEUR-SECRETE" not in json.dumps([dict(r) for r in g.base.tous("SELECT * FROM audit")])
    assert g.outils.comptes.trousseau.lire("essai:jeton") == "VALEUR-SECRETE"
    client.delete("/api/secrets/essai:jeton", headers=H)
    assert g.outils.comptes.trousseau.lire("essai:jeton") is None


def test_import_depuis_l_interface(client, g):
    r = client.post("/api/import", content="- L'utilisateur aime la randonnée.\n- L'utilisateur a deux enfants.\n".encode(),
                    headers={**H, "X-Nom-Fichier": "../../memoire.txt", "Content-Type": "application/octet-stream"})
    assert r.json() == {"origine": "texte", "proposes": 2, "travail": False}
    assert not list((g.cfg.donnees.parent).glob("memoire.txt"))                           # nom de fichier nettoyé
    p = client.get("/api/import").json()["propositions"]
    client.post("/api/import/decider", json={"ids": [p[0]["id"]], "etat": "validee"}, headers=H)
    assert "L'utilisateur aime la randonnée." in [s.texte for s in g.souvenirs.lire("moi")]
    assert len(client.get("/api/import").json()["propositions"]) == 1


def test_csp_autorise_images_et_audio_de_la_page(web):
    csp = web.get("/").headers["content-security-policy"]
    assert "img-src 'self' data: blob:" in csp and "media-src 'self' blob:" in csp and "script-src 'self';" in csp


def test_l_interface_se_lit_sans_erreur(tmp_path):
    """Un nom déclaré deux fois dans app.js laisse une page blanche : aucun autre test ne le verrait."""
    import shutil
    import subprocess

    from guilde.web.serveur import STATIQUE
    if not (node := shutil.which("node")):
        pytest.skip("node absent")
    for f in STATIQUE.glob("*.js"):
        copie = tmp_path / (f.stem + ".mjs")           # .mjs : lu comme un module, comme dans la page
        copie.write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
        r = subprocess.run([node, "--check", str(copie)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr


def test_chaque_appareil_sait_ou_est_le_code_source(client, monkeypatch):
    """L'AGPL le demande : l'adresse réglée dans guilde/produit.py arrive à toute personne qui se sert de Flamou, même par le réseau."""
    assert client.get("/api/moi").json()["code_source"] == CODE_SOURCE            # vide tant que rien n'est en ligne : Profil le dit
    monkeypatch.setattr("guilde.web.serveur.CODE_SOURCE", "https://exemple.test/code")
    assert client.get("/api/moi").json()["code_source"] == "https://exemple.test/code"
    assert "htmlLicence(E.moi.code_source)" in client.get("/s/app.js").text
