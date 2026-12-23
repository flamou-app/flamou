"""Liaison automatique Forge ↔ Flamou (contrat 1) : chaque application annonce où la joindre, Flamou branche Forge
tout seul, et Forge discute avec toute l'équipe. Un faux dossier de réglages : jamais ~/.config/forge ni les vraies données."""

import json
import os

import yaml
from fastapi.testclient import TestClient

from guilde.web import applications, liaison
from guilde.web.serveur import creer_app

H = {"X-Guilde-Jeton": ""}
CONSEILLES = ["analyser", "apercu", "simuler", "optimiser_piece", "creer_grappe"]


def annonce_forge(**plus):
    a = {"contrat": 1, "application": "forge", "nom": "Forge", "description": "Studio 3D Forge",
         "url": "http://127.0.0.1:8765",
         "mcp": {"url": "http://127.0.0.1:8765/mcp/", "jeton_fichier": "/tmp/faux/mcp-jeton", "entete_jeton": "X-Forge-Jeton",
                 "entetes": {"X-Forge-Origine": "guilde"}},
         "conseilles": CONSEILLES, "sensibles": ["preparer_envoi_imprimante", "importer_fichier"], **plus}
    f = liaison.annonce_forge()
    f.write_text(json.dumps(a), encoding="utf-8")
    return f


def forge_de(g):
    return (yaml.safe_load((g.cfg.donnees / "outils-mcp.yaml").read_text(encoding="utf-8")) or {}).get("forge")


def test_l_annonce_de_flamou(g):
    assert "forge" not in str(liaison.annonce_forge().parent.resolve()) or "forge-annonce-" in str(liaison.annonce_forge())
    with TestClient(creer_app(g, None, {"testserver"}, url_publique="https://pc.exemple.ts.net:8611")):
        f = liaison.notre_annonce()
        a = json.loads(f.read_text(encoding="utf-8"))
    assert f.parent == applications.dossier()
    assert os.name == "nt" or oct(f.stat().st_mode)[-3:] == "600"
    assert a["contrat"] == 1 and a["application"] == "flamou" and a["nom"] == "Flamou"
    assert a["url"] == "http://127.0.0.1:8611"                     # l'adresse locale, jamais celle de Tailscale
    jeton = applications.dossier() / "jeton-forge"
    assert a["jetons"] == {"forge": str(jeton)} and jeton.read_text().strip() not in f.read_text()   # le chemin, pas la valeur
    assert not list(f.parent.glob(".*.tmp"))


def test_sans_annonce_de_forge_rien_ne_bouge(g):
    liaison.annonce_forge().unlink(missing_ok=True)
    avant = (g.cfg.donnees / "outils-mcp.yaml").read_text(encoding="utf-8") if (g.cfg.donnees / "outils-mcp.yaml").exists() else None
    with TestClient(creer_app(g, None, {"testserver"})):
        pass
    apres = (g.cfg.donnees / "outils-mcp.yaml").read_text(encoding="utf-8") if (g.cfg.donnees / "outils-mcp.yaml").exists() else None
    assert avant == apres


def test_forge_se_branche_tout_seul(g):
    annonce_forge()
    (g.cfg.donnees / "outils-mcp.yaml").write_text("# Mes serveurs d'outils\nautre:\n  url: http://127.0.0.1:9/mcp/\n  agents: [majordome]\n")
    assert liaison.brancher_forge(g.cfg.donnees / "outils-mcp.yaml", {"majordome": {"specialite": "assistant"},
                                                                      "modeleur": {"specialite": ""},
                                                                      "atelier": {"specialite": "pièces pour l'impression 3D"}})
    texte = (g.cfg.donnees / "outils-mcp.yaml").read_text(encoding="utf-8")
    f = forge_de(g)
    assert texte.startswith("# Mes serveurs d'outils") and yaml.safe_load(texte)["autre"]["agents"] == ["majordome"]
    assert f["auto"] is True and f["url"] == "http://127.0.0.1:8765/mcp/" and f["prefixe"] == "forge3d"
    assert f["jeton_fichier"] == "/tmp/faux/mcp-jeton" and f["entete_jeton"] == "X-Forge-Jeton"
    assert f["entetes"] == {"X-Forge-Origine": "guilde"} and f["natifs"] == CONSEILLES
    assert f["agents"] == ["modeleur", "atelier"] and f["sensibles"] == ["preparer_envoi_imprimante", "importer_fichier"]
    # Une deuxième fois, rien ne change : le fichier n'est pas réécrit.
    assert not liaison.brancher_forge(g.cfg.donnees / "outils-mcp.yaml", {})


def test_l_entree_auto_suit_l_annonce_sans_toucher_aux_agents(g):
    annonce_forge()
    fichier = g.cfg.donnees / "outils-mcp.yaml"
    fichier.write_text(yaml.safe_dump({"forge": {
        "auto": True, "url": "http://127.0.0.1:8765/mcp/", "agents": ["majordome"], "natifs": ["analyser"],
        "sensibles": ["supprimer_projet"], "prefixe": "forge3d", "delai": 900}}))
    annonce_forge(mcp={"url": "http://127.0.0.1:8766/mcp/", "jeton_fichier": "/tmp/autre/jeton"}, sensibles=["regler_moteur_cao"])
    assert liaison.brancher_forge(fichier, {"modeleur": {}})
    f = forge_de(g)
    assert f["url"] == "http://127.0.0.1:8766/mcp/" and f["jeton_fichier"] == "/tmp/autre/jeton"
    assert f["agents"] == ["majordome"] and f["delai"] == 900       # ce que l'utilisateur a choisi reste
    assert f["natifs"] == CONSEILLES and f["sensibles"] == ["supprimer_projet", "regler_moteur_cao"]   # union, rien retiré


def test_auto_false_est_respecte(g):
    annonce_forge()
    fichier = g.cfg.donnees / "outils-mcp.yaml"
    texte = "forge:\n  auto: false\n  url: http://127.0.0.1:8765/mcp/\n  agents: [majordome]\n  natifs: [analyser]\n"
    fichier.write_text(texte)
    assert not liaison.brancher_forge(fichier, {"modeleur": {}})
    assert fichier.read_text() == texte


def test_une_entree_faite_a_la_main_est_prise_en_charge(g):
    annonce_forge()
    fichier = g.cfg.donnees / "outils-mcp.yaml"
    fichier.write_text(yaml.safe_dump({"forge": {
        "description": "mon Forge", "url": "http://127.0.0.1:8765/mcp", "agents": ["modeleur"],
        "natifs": ["lister_projets", "analyser"], "sensibles": ["regler_moteur_cao"], "prefixe": "forge3d"}}))
    assert liaison.brancher_forge(fichier, {})
    f = forge_de(g)
    assert f["auto"] is True and f["description"] == "mon Forge" and f["agents"] == ["modeleur"]
    assert f["natifs"] == ["lister_projets", "analyser", "apercu", "simuler", "optimiser_piece", "creer_grappe"]
    assert f["sensibles"] == ["regler_moteur_cao", "preparer_envoi_imprimante", "importer_fichier"]
    # Une entrée « forge » à la main qui mène ailleurs n'est pas à nous.
    fichier.write_text("forge:\n  url: http://127.0.0.1:9000/mcp/\n  agents: [majordome]\n")
    assert not liaison.brancher_forge(fichier, {})


def test_une_annonce_douteuse_est_ignoree(g):
    fichier = g.cfg.donnees / "outils-mcp.yaml"
    for mauvaise in ({"contrat": 2}, {"mcp": {"url": "http://exemple.com/mcp/"}}, {"application": "autre"}):
        annonce_forge(**mauvaise)
        assert not liaison.brancher_forge(fichier, {"modeleur": {}})
    liaison.annonce_forge().write_text("{pas du json")
    assert not liaison.brancher_forge(fichier, {"modeleur": {}})
    assert not fichier.exists() or "forge" not in (yaml.safe_load(fichier.read_text()) or {})


def test_la_veille_rebranche_quand_l_annonce_change(g):
    fichier = g.cfg.donnees / "outils-mcp.yaml"
    liaison.annonce_forge().unlink(missing_ok=True)
    v = liaison.Veille(fichier, lambda: {"modeleur": {}})
    assert not v.verifier()                                  # pas de Forge : rien
    f = annonce_forge()
    assert v.verifier() and forge_de(g)["natifs"] == CONSEILLES
    assert not v.verifier()                                  # annonce inchangée : rien à relire
    annonce_forge(conseilles=["analyser"])
    os.utime(f, (f.stat().st_mtime + 5, f.stat().st_mtime + 5))
    assert v.verifier() and forge_de(g)["natifs"] == ["analyser"]


def test_au_demarrage_forge_est_branche(g):
    annonce_forge()
    (g.cfg.donnees / "outils-mcp.yaml").unlink(missing_ok=True)
    with TestClient(creer_app(g, None, {"testserver"})):
        f = forge_de(g)
    assert f and f["auto"] and f["natifs"] == CONSEILLES


def test_forge_discute_avec_toute_l_equipe(g, faux):
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "Bonjour depuis Flamou."}
    (g.cfg.donnees / "outils-mcp.yaml").write_text("forge:\n  auto: false\n  url: http://127.0.0.1:9/mcp/\n  agents: [majordome]\n")
    from guilde.fiches import installer_modele
    installer_modele(g.cfg.donnees, "chef-de-projet", "chef")
    autre = "chef"
    g.base.x("INSERT INTO retours_impression(agent, fil, projet, piece, reglages, cree_le, statut) "
             f"VALUES('{autre}','prive:{autre}','Essai boîte','v1','r','x','tranche')")
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        J = {"X-Guilde": "1", "X-Guilde-Jeton": (applications.dossier() / "jeton-forge").read_text().strip()}
        agents = {a["id"]: a for a in c.get("/api/externe/agents", headers=J).json()["agents"]}
        assert set(agents) == set(g.equipe.agents())
        assert agents["majordome"]["outils_forge"] and not agents[autre]["outils_forge"]
        # Un agent sans les outils de Forge discute, s'arrête et voit ses cartes comme les autres.
        r = c.post("/api/externe/messages", json={"agent": autre, "texte": "Salut"}, headers=J)
        assert r.status_code == 200
        assert c.get("/api/externe/reponse", params={"agent": autre}, headers=J).status_code == 200
        assert c.post("/api/externe/arreter", json={"agent": autre}, headers=J).json()["ok"]
        n = g.validations.demander(autre, f"prive:{autre}", "noter_souvenir", "{}", "noter")
        assert c.post(f"/api/externe/validations/{n}", json={"agent": autre, "decision": "truc"}, headers=J).status_code == 400
        # Les retours d'impression restent aux seuls agents branchés.
        assert c.post("/api/externe/impression-finie", json={"projet": "essai-boite", "nom": "Essai boîte"},
                      headers=J).json()["retours"] == []
        rid = g.base.un("SELECT id FROM retours_impression")["id"]
        assert c.post(f"/api/externe/retours/{rid}", json={"verdict": "reussie"}, headers=J).status_code == 404


def test_l_annonce_de_forge_sur_chaque_systeme(monkeypatch, tmp_path):
    """Le même chemin que celui où Forge l'écrit (contrat, section 0), sans GUILDE_LIAISON_FORGE."""
    from pathlib import Path
    from guilde import systeme
    monkeypatch.delenv("GUILDE_LIAISON_FORGE", raising=False)
    monkeypatch.setattr(liaison.sys, "platform", "linux")
    monkeypatch.setattr(systeme, "WINDOWS", False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    assert liaison.annonce_forge() == Path.home() / ".config" / "forge" / "liaison.json"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert liaison.annonce_forge() == tmp_path / "xdg" / "forge" / "liaison.json"
    monkeypatch.setenv("XDG_CONFIG_HOME", "relatif")                     # ignoré, comme le fait Forge
    assert liaison.annonce_forge() == Path.home() / ".config" / "forge" / "liaison.json"
    monkeypatch.setattr(liaison.sys, "platform", "darwin")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert liaison.annonce_forge() == Path.home() / ".config" / "forge" / "liaison.json"
    monkeypatch.setattr(liaison.sys, "platform", "win32")
    monkeypatch.setattr(systeme, "WINDOWS", True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert liaison.annonce_forge() == tmp_path / "Local" / "Forge" / "reglages" / "liaison.json"
    monkeypatch.delenv("LOCALAPPDATA")
    assert liaison.annonce_forge() == Path.home() / "AppData" / "Local" / "Forge" / "reglages" / "liaison.json"
    monkeypatch.setenv("GUILDE_LIAISON_FORGE", str(tmp_path / "essai.json"))   # un Forge d'essai prime partout
    assert liaison.annonce_forge() == tmp_path / "essai.json"


def test_un_jeton_windows_est_garde_tel_quel(g):
    jeton = "C:\\Users\\Zoé\\AppData\\Local\\Forge\\reglages\\mcp-jeton"
    annonce_forge(mcp={"url": "http://127.0.0.1:8765/mcp/", "jeton_fichier": jeton, "entete_jeton": "X-Forge-Jeton"})
    assert liaison.brancher_forge(g.cfg.donnees / "outils-mcp.yaml", {"modeleur": {}})
    assert forge_de(g)["jeton_fichier"] == jeton


def test_entree_auto_agents_vides_rattache_modeleur_cree_apres(g):
    annonce_forge()
    fichier = g.cfg.donnees / "outils-mcp.yaml"
    assert liaison.brancher_forge(fichier, {"majordome": {"specialite": "assistant"}})
    assert forge_de(g)["agents"] == []
    # Un Modeleur (ou un agent 3D) arrive ensuite : il est rattaché automatiquement.
    assert liaison.brancher_forge(fichier, {"majordome": {"specialite": "assistant"},
                                            "modeleur": {"specialite": ""},
                                            "atelier": {"specialite": "modélisation 3D"}})
    assert forge_de(g)["agents"] == ["modeleur", "atelier"]
    # Une fois la liste non vide, un autre agent 3D créé plus tard ne l'écrase pas.
    assert not liaison.brancher_forge(fichier, {"modeleur": {}, "atelier": {"specialite": "modélisation 3D"},
                                                "imprimeur": {"specialite": "impression 3D"}})
    assert forge_de(g)["agents"] == ["modeleur", "atelier"]


def test_entree_auto_avec_agents_existants_jamais_ecrasee(g):
    annonce_forge()
    fichier = g.cfg.donnees / "outils-mcp.yaml"
    fichier.write_text(yaml.safe_dump({"forge": {
        "auto": True, "url": "http://127.0.0.1:8765/mcp/", "agents": ["autre"],
        "natifs": CONSEILLES, "sensibles": ["preparer_envoi_imprimante", "importer_fichier"], "prefixe": "forge3d"}}))
    liaison.brancher_forge(fichier, {"modeleur": {}, "autre": {}})
    assert forge_de(g)["agents"] == ["autre"]
    assert not liaison.brancher_forge(fichier, {"modeleur": {}, "autre": {}})


def test_auto_false_avec_agents_vides_jamais_touche(g):
    annonce_forge()
    fichier = g.cfg.donnees / "outils-mcp.yaml"
    texte = "forge:\n  auto: false\n  url: http://127.0.0.1:8765/mcp/\n  agents: []\n"
    fichier.write_text(texte)
    assert not liaison.brancher_forge(fichier, {"modeleur": {}, "atelier": {"specialite": "impression 3D"}})
    assert fichier.read_text() == texte


def test_la_veille_rattache_modeleur_sans_changement_d_annonce(g):
    fichier = g.cfg.donnees / "outils-mcp.yaml"
    equipe = {"majordome": {"specialite": "assistant"}}
    annonce_forge()
    v = liaison.Veille(fichier, lambda: dict(equipe))
    assert v.verifier() and forge_de(g)["agents"] == []
    assert not v.verifier()
    # Un Modeleur est créé sans que Forge ne réécrive son annonce (même mtime).
    equipe["modeleur"] = {"specialite": ""}
    assert v.verifier() and forge_de(g)["agents"] == ["modeleur"]
    assert not v.verifier()
