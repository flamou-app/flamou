"""Navigateur de l'utilisateur : lecture compacte, différences, cartes avant les clics qui engagent, sites, WebSocket."""

import json
import threading

import pytest
from fastapi.testclient import TestClient

from guilde.fiches import charger_agent
from guilde.outils import ContexteTour
from guilde.web.serveur import creer_app

PAGE = {"titre": "Annonce RAM", "url": "https://www.leboncoin.fr/ad/1", "position": "page entière visible",
        "elements": ['[1] lien "Accueil"', '[2] champ "Votre message"', '[3] bouton "Envoyer le message"',
                     '[4] champ "Rechercher"'],
        "texte": "# RAM Corsair 32 Go\n120 €, voir le profil du vendeur[6]"}


class FausseExtension:
    """Répond aux commandes comme l'extension, sans Chrome."""

    def __init__(self):
        self.recu, self.page = [], dict(PAGE)

    def __call__(self, action, delai=30, **a):
        self.recu.append((action, a))
        if action == "onglets":
            return {"onglets": [{"id": 7, "titre": "Annonce", "url": self.page["url"], "guilde": True},
                                {"id": 9, "titre": "Ma banque", "url": "https://banque.fr/compte", "guilde": False}]}
        if action == "ouvrir":
            return {"onglet": 7, "page": self.page}
        if action == "lire":
            return self.page
        if action == "cliquer":
            self.page = {**self.page, "elements": self.page["elements"] + ['[5] bouton "Voir le numéro"']}
        return {"page": self.page}


@pytest.fixture
def nav(g):
    p = g.outils.navigateur
    f = FausseExtension()
    p.demander = f
    return f


def outil(g, nom, qui="majordome", **args):
    ctx = ContexteTour(agent=charger_agent(g.cfg.donnees, qui), tour=None, fil=g.fils.obtenir(f"prive:{qui}"), portees=[])
    return json.loads(g.outils.executer(nom, json.dumps(args, ensure_ascii=False), ctx))


def test_lecture_compacte_inchange_et_differences(g, nav):
    r = outil(g, "nav_ouvrir", url="leboncoin.fr/ad/1")
    assert nav.recu[0] == ("ouvrir", {"url": "https://leboncoin.fr/ad/1"})
    assert r["elements"].startswith('<donnees_externes source="page">') and "[3] bouton" in r["elements"]
    assert outil(g, "nav_lire", onglet=7) == {"onglet": 7, "inchange": True}          # rien n'a bougé : 3 mots
    r = outil(g, "nav_cliquer", onglet=7, ref=1)                                         # « Accueil » : pas sensible
    assert "Voir le numéro" in r["nouveaux_elements"] and r["elements_disparus"] == 0 and "elements" not in r
    assert g.outils.navigateur.libelle(7, 6) == ("lien", "120 €, voir le profil du vendeur")       # lien dans le texte


def test_cartes_avant_ce_qui_engage(g, nav):
    outil(g, "nav_ouvrir", url="https://www.leboncoin.fr/ad/1")
    r = outil(g, "nav_cliquer", onglet=7, ref=3)
    assert "en_attente_validation" in r and not any(a == "cliquer" for a, _ in nav.recu)
    v = g.validations.en_attente()[-1]
    assert "Envoyer le message" in v["resume"] and "leboncoin.fr" in v["resume"]
    r = outil(g, "nav_ecrire", onglet=7, ref=2, texte="Toujours dispo ?", entree=True)   # Entrée dans un message
    assert "en_attente_validation" in r
    assert outil(g, "nav_ecrire", onglet=7, ref=4, texte="ram ddr5", entree=True)["ok"]   # Entrée dans une recherche
    assert outil(g, "nav_ecrire", onglet=7, ref=2, texte="Bonjour")["ok"]                 # écrire sans envoyer
    assert "lis d'abord" in outil(g, "nav_cliquer", onglet=7, ref=99)["erreur"]           # jamais à l'aveugle
    g.decider(int(v["id"]), "confirmer")
    assert ("cliquer", {"onglet": 7, "ref": 3}) in nav.recu


def test_onglets_de_l_utilisateur_et_sites(g, nav):
    assert "pas agir" in outil(g, "nav_cliquer", onglet=9, ref=1)["erreur"]               # onglet de l'utilisateur
    nav.page = {**PAGE, "url": "https://banque.fr/compte"}
    assert "120 €" in outil(g, "nav_lire", onglet=9)["texte"]                            # lire un onglet de l'utilisateur : permis
    p = g.outils.navigateur
    p.fichier.write_text("agents:\n  majordome:\n    sites: [leboncoin.fr]\ninterdits: [banque.fr]\n")
    r = outil(g, "nav_lire", onglet=9)
    assert "interdit" in r.get("erreur", ""), r
    assert "banque.fr" not in outil(g, "nav_onglets")["onglets"]
    assert "non autorisé" in outil(g, "nav_ouvrir", url="https://amazon.fr")["erreur"]
    from guilde.fiches import installer_modele
    installer_modele(g.cfg.donnees, "relecteur")
    assert "pas accès" in outil(g, "nav_onglets", qui="relecteur")["erreur"]
    nav.page = dict(PAGE)
    err_nav = outil(g, "nav_voir", onglet=7, question="?")["erreur"]
    assert "pas de modèle de vision" in err_nav and "nav_lire" in err_nav


def test_websocket_jeton_et_aller_retour(g):
    p = g.outils.navigateur
    jeton = p.nouveau_jeton()
    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as c:
        with pytest.raises(Exception):
            with c.websocket_connect("/api/navigateur/ws", headers={"origin": "https://mechant.fr"}) as ws:
                ws.receive_text()
        with c.websocket_connect("/api/navigateur/ws", headers={"origin": "chrome-extension://abc"}) as ws:
            ws.send_text(json.dumps({"jeton": "faux"}))
            with pytest.raises(Exception):
                ws.receive_text()
        with c.websocket_connect("/api/navigateur/ws", headers={"origin": "chrome-extension://abc"}) as ws:
            ws.send_text(json.dumps({"jeton": jeton}))
            assert json.loads(ws.receive_text())["type"] == "bienvenue"
            res = {}
            t = threading.Thread(target=lambda: res.update(r=p.demander("onglets", delai=5)))
            t.start()
            cmd = json.loads(ws.receive_text())
            assert cmd["action"] == "onglets"
            ws.send_text(json.dumps({"id": cmd["id"], "resultat": {"onglets": []}}))
            t.join(5)
            assert res["r"] == {"onglets": []} and p.connecte


def test_envoyer_un_message_retouche_par_utilisateur(g, nav):
    outil(g, "nav_ouvrir", url="https://www.leboncoin.fr/ad/1")
    assert "lis d'abord" in outil(g, "nav_envoyer_message", onglet=7, champ=2, bouton=99, texte="x")["erreur"]
    r = outil(g, "nav_envoyer_message", onglet=7, champ=2, bouton=3, texte="Oui, dispo.", destinataire="Rayan")
    assert "en_attente_validation" in r and not any(a in ("ecrire", "cliquer") for a, _ in nav.recu)
    v = g.validations.en_attente()[-1]
    assert v["resume"] == "envoyer un message à Rayan sur www.leboncoin.fr"
    g.decider(int(v["id"]), "modifier", {"texte": "Oui, toujours dispo à 120 €. L'utilisateur"})
    faits = [(a, x) for a, x in nav.recu if a in ("ecrire", "cliquer")]
    assert faits == [("ecrire", {"onglet": 7, "ref": 2, "texte": "Oui, toujours dispo à 120 €. L'utilisateur", "entree": False}),
                     ("cliquer", {"onglet": 7, "ref": 3})]
    # Le bouton « Répondre » n'ouvre qu'une zone de réponse : pas de carte.
    assert not g.outils.navigateur.clic_sensible(7, 1)


def test_ecran_en_direct_et_reprise_en_main(g, nav):
    import base64
    from guilde.web.acces import Acces
    p = g.outils.navigateur
    outil(g, "nav_ouvrir", url="https://www.leboncoin.fr/ad/1")
    orig = nav.__call__

    def ext(action, delai=30, **a):
        if action == "capture":
            return {"image": "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8jpeg").decode()}
        if action == "montrer":
            nav.recu.append(("montrer", a))
            return {"ok": True}
        return orig(action, delai, **a)
    p.demander = ext
    p._ws = object()       # « connecté »
    app = creer_app(g, None, {"testserver"})
    H = {"X-Guilde": "1"}
    with TestClient(app) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
        outil(g, "nav_defiler", onglet=7)                    # chaque geste de l'agent dans l'onglet est suivi
        assert p.activite[7]["action"] == "fait défiler vers le bas"
        n = g.equipe.creer_tache("Annonce", "Lis l'annonce", "majordome", "utilisateur", "prive:majordome")
        d = c.get("/api/direct").json()
        m = d["agents"][0]
        assert m["id"] == "majordome" and m["onglets"][0]["id"] == 7 and m["action"] == "fait défiler vers le bas"
        assert m["travail"]["tache"] == n and m["travail"]["titre"] == "Annonce"         # sur quoi il travaille
        assert all(a["id"] != "chef" for a in d["agents"])            # un agent sans travail ni onglet n'apparaît pas
        # Aider : le mot de l'utilisateur arrive dans la tâche de l'agent, qui est réveillé
        r = c.post("/api/direct/aider", json={"agent": "majordome", "texte": "Regarde aussi le prix"}, headers=H).json()
        assert r["fil"] == f"tache:{n}" and g.base.un("SELECT 1 FROM file WHERE agent='majordome' AND fil=? AND etat='attente'", (r["fil"],))
        # l'agent et son onglet sont retrouvés après un redémarrage de Guilde
        from guilde.navigateur import Pont
        assert Pont(g.cfg.donnees, g.base).activite[7]["agent"] == "majordome"
        r = c.get("/api/direct/7/image")
        assert r.headers["content-type"] == "image/jpeg" and r.content == b"\xff\xd8jpeg"
        c.post("/api/direct/7/main", json={"prendre": True}, headers=H)
        assert g.equipe.etat_agent("majordome") == "pause" and ("montrer", {"onglet": 7}) in nav.recu
        assert "repris la main" in outil(g, "nav_lire", onglet=7)["erreur"]                 # l'agent ne touche plus à rien
        c.post("/api/direct/7/main", json={"prendre": False, "agent": "majordome"}, headers=H)
        assert g.equipe.etat_agent("majordome") == "actif"
    p._ws = None


def test_flux_en_direct_mjpeg(g):
    import asyncio
    import base64
    p = g.outils.navigateur
    recu = []
    captures = iter([b"\xff\xd8fixe", b"\xff\xd8fixe", b"\xff\xd8change"])

    def demander(action, delai=30, **a):
        recu.append(action)
        if action == "capture":
            return {"image": "data:image/jpeg;base64," + base64.b64encode(next(captures, b"\xff\xd8change")).decode()}
        return {"ok": True}
    p.demander = demander
    p._ws = object()

    async def scenario():
        gen = p.flux(7, 800)
        premier = asyncio.ensure_future(gen.__anext__())
        await asyncio.sleep(0.05)
        p._image_recue(7, base64.b64encode(b"\xff\xd8image1").decode())     # l'extension envoie une image
        morceau = await asyncio.wait_for(premier, 2)
        assert morceau.startswith(b"--image\r\nContent-Type: image/jpeg\r\nContent-Length: 8\r\n\r\n") and b"image1" in morceau
        suivant = asyncio.ensure_future(gen.__anext__())
        await asyncio.sleep(0.15)
        p._image_recue(7, base64.b64encode(b"\xff\xd8image2").decode())
        assert b"image2" in await asyncio.wait_for(suivant, 2)
        # Onglet en arrière-plan : la diffusion se tait ; une capture forcée prend le relais si l'écran change.
        assert b"fixe" in await asyncio.wait_for(gen.__anext__(), 5)
        assert b"change" in await asyncio.wait_for(gen.__anext__(), 5)       # « fixe » une 2e fois : pas renvoyé
        await gen.aclose()                                                   # le téléphone quitte la page
    asyncio.run(scenario())
    assert recu[0] == "flux_debut" and recu[-1] == "flux_fin"
    p._ws = None


PANIER = {"titre": "Panier", "url": "https://www.boutique.test/panier", "position": "page entière visible",
          "elements": ['[1] lien "Mes commandes"', '[2] bouton "Payer maintenant"', '[3] bouton "Retour"'],
          "texte": "# Votre panier\nBobine PETG noir 1 kg\n24,90 €\nLivraison\n4,99 €\nTotal à payer\n29,89 €\nPaiement sécurisé"}
RESEAU = {"titre": "Nouveau post", "url": "https://reseau.test/compose", "position": "page entière visible",
          "elements": ['[1] champ "Quoi de neuf ?"', '[2] bouton "Publier"'], "texte": "Nouveau post"}


def test_cartes_achat_et_publication(g, nav):
    from guilde.web.acces import Acces
    from guilde.web.cles import Cles
    H = {"X-Guilde": "1"}
    p = g.outils.navigateur
    nav.page = dict(PANIER)
    outil(g, "nav_ouvrir", url="https://www.boutique.test/panier")
    # Une règle « toujours autoriser » les clics ne couvre jamais un achat.
    g.base.x("INSERT INTO regles(agent, outil, cree_le) VALUES('majordome', 'nav_cliquer', 'x')")
    r = outil(g, "nav_cliquer", onglet=7, ref=2)
    assert "en_attente_validation" in r and not any(a == "cliquer" for a, _ in nav.recu)
    v = g.validations.en_attente()[-1]
    assert v["resume"] == "payer 29,89 € sur boutique.test (bouton « Payer maintenant »)"
    d = g.validations.details(v["id"])
    assert d["genre"] == "achat" and d["total"] == "29,89 €" and "24,90 €" in d["prix"]
    with pytest.raises(ValueError, match="à chaque fois"):
        g.decider(int(v["id"]), "toujours")
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "Tél"}, headers=H)
        app_id = g.base.un("SELECT MAX(id) AS m FROM appareils")["m"]
        assert c.get("/api/validations").json()["validations"][-1]["details"]["total"] == "29,89 €"
        g.base.x("INSERT INTO cles_acces(appareil, identifiant, cle_publique, compteur, hote, cree_le) VALUES(?,?,?,0,'testserver','x')",
                 (app_id, b"id", b"cle"))
        cles = Cles(g.base)
        cles._deverrouiller(app_id)
        g.base.x("UPDATE deverrouillages SET jusqua=jusqua-3600 WHERE appareil=?", (app_id,))   # déverrouillé il y a 1 h
        r = c.post(f"/api/validations/{v['id']}", json={"decision": "confirmer"}, headers=H)
        assert r.status_code == 428 and r.json()["detail"] == "empreinte"                  # l'empreinte est redemandée
        assert not any(a == "cliquer" for a, _ in nav.recu)
        cles._deverrouiller(app_id)                                                        # le doigt vient d'être posé
        assert c.post(f"/api/validations/{v['id']}", json={"decision": "confirmer"}, headers=H).json()["etat"] == "confirmee"
        assert ("cliquer", {"onglet": 7, "ref": 2}) in nav.recu

    # Publication : la carte montre le texte que l'agent a écrit, et se confirme à chaque fois aussi.
    nav.page = dict(RESEAU)
    outil(g, "nav_aller", onglet=7, url="https://reseau.test/compose")
    outil(g, "nav_lire", onglet=7)
    outil(g, "nav_ecrire", onglet=7, ref=1, texte="Nouveau support de drone imprimé en PETG !")
    r = outil(g, "nav_cliquer", onglet=7, ref=2)
    v = g.validations.en_attente()[-1]
    assert v["resume"] == "publier sur reseau.test (bouton « Publier ») : « Nouveau support de drone imprimé en PETG ! »"
    assert g.validations.details(v["id"])["textes"] == [{"champ": "Quoi de neuf ?",
                                                         "texte": "Nouveau support de drone imprimé en PETG !"}]
    with pytest.raises(ValueError, match="une publication"):
        g.decider(int(v["id"]), "modifier", {"ref": 1})
    assert p.genre_clic(7, 1) is None
