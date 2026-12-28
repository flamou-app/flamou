"""« Montre-moi » (docs/MONTRE.md) : l'image reste sur le PC, le guide montre sans agir, et s'arrête quand on le lui dit."""

import io
import json
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from guilde import barre, montre as M
from guilde.web.serveur import FICHIERS_PUBLICS, ROUTES_OVERLAY, creer_app

STATIQUE = Path("guilde/web/statique")
H = {"X-Guilde": "1"}
SECRET = "secret-de-la-fenetre"
F = {**H, "X-Fenetre": SECRET}


def image(*points, taille=(1000, 500)):
    img = Image.new("RGB", taille, (30, 30, 40))
    for p in points:
        ImageDraw.Draw(img).rectangle(p, fill=(230, 230, 230))
    return img


class FauxEcran:
    def __init__(self, img, suivi=False):
        self.img, self.suivi, self.ouvert, self.fermetures = img, suivi, False, 0

    def ouvrir(self):
        self.ouvert = True

    def fermer(self):
        self.ouvert, self.fermetures = False, self.fermetures + self.ouvert

    def image(self):
        assert self.ouvert
        return self.img.copy()


def attendre(cond, s=5.0):
    fin = time.monotonic() + s
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(0.01)
    return False


def monter(tmp_path, reponses, ecran=None, **k):
    """Un « Montre-moi » dont le modèle répond, dans l'ordre, ce qu'on lui a dicté."""
    dits, vus = list(reponses), []
    ecran = ecran or FauxEcran(image())

    def decrire(url, consigne, n):
        vus.append(consigne)
        assert url.startswith("data:image/jpeg;base64,")
        r = dits.pop(0)
        return r() if callable(r) else r if isinstance(r, str) else json.dumps(r)
    evts = []
    m = M.Montre(tmp_path, decrire=decrire, ecran=lambda: ecran, emettre=evts.append, cacher_s=0.01, tic=0.02, **k)
    m.vus, m.evts, m.faux = vus, evts, ecran
    return m


def etape(cible, x=100, geste="cliquer", conseil=""):
    return {"geste": geste, "cible": cible, "conseil": conseil or f"Clique sur {cible}", "bbox_2d": [x, 100, x + 50, 150]}


# --- lire ce que dit le modèle ------------------------------------------------------------------------------

@pytest.mark.parametrize("texte", ['{"fini": true}', '```json\n[\n {"fini": true, "x": "a}b"}\n]\n```', 'Voici { le résultat : {"fini": true} voilà'])
def test_json_retrouve(texte):
    assert M.lire_json(texte)["fini"] is True


def test_reponse_illisible():
    with pytest.raises(ValueError):
        M.lire_json("je ne sais pas")


@pytest.mark.parametrize("bbox, lu", [([100, 200, 150, 260], [100, 200, 50, 60]), ([990, 10, 1200, 40], [990, 10, 10, 30]), ([0, 0, 1000, 1000], None),
                                      ([5, 5, 5, 5], None), ([1, 2, 3], None), (["a", 1, 2, 3], None), (None, None), ([1, 2, float("nan"), 4], None)])
def test_cadre(bbox, lu):
    assert M.cadre_lu({"bbox_2d": bbox}) == lu


def test_un_point_vaut_un_cadre():
    """Le modèle donne parfois le centre du bouton au lieu de son cadre : le guide disait « je ne trouve pas la suite »."""
    assert M.cadre_lu({"bbox_2d": [638, 379]}) == [610, 343, 56, 72]
    assert M.cadre_lu({"bbox_2d": [5, 990]})[0] == 0 and M.cadre_lu({"bbox_2d": [5, 4000]}) is None


def test_etape_risquee_signalee():
    assert M.etape_lue(etape("Supprimer le compte"))["alerte"] is True
    assert M.etape_lue(etape("Payer maintenant"))["alerte"] is True
    assert M.etape_lue(etape("Affichage"))["alerte"] is False
    assert M.etape_lue({"geste": "exploser", "cible": "x"})["geste"] == "cliquer"


def test_petite_zone_montree_avec_son_entourage():
    bout, entoure = M.decouper(image(taille=(1920, 1080)), [500, 500, 10, 10])
    assert entoure and bout.size == (640, 400)
    bout, entoure = M.decouper(image(taille=(1920, 1080)), [0, 0, 1000, 1000])
    assert not entoure and bout.size == (1920, 1080)


def test_zone_hors_ecran_ramenee_ou_refusee():
    assert M.valider_zone([-5, 990, 4000, 50]) == [0, 990, 1000, 10]
    for z in (None, [1, 2], ["a", 0, 1, 1], [0, 0, float("inf"), 1]):
        with pytest.raises(ValueError):
            M.valider_zone(z)


def test_changement_vu():
    vide, cadre = image().convert("L"), [100, 100, 60, 60]                         # le cadre : 100 à 160, 50 à 80 en pixels
    assert not M.a_bouge(vide, vide, cadre)
    assert not M.a_bouge(vide, image((600, 300, 612, 312)).convert("L"), cadre)      # une horloge
    assert M.a_bouge(vide, image((400, 100, 700, 300)).convert("L"), cadre)          # un menu s'ouvre
    assert M.a_bouge(vide, image((110, 55, 150, 75)).convert("L"), cadre)            # le bouton entouré bascule
    assert not M.a_bouge(vide, image((94, 44, 100, 86)).convert("L"), cadre)         # le trait du cadre
    menu = vide.copy()                                                              # blanc sur blanc : seulement trois lignes de texte fin
    for y in (200, 220, 240):
        for x in range(400, 560, 4):
            menu.putpixel((x, y), 0 if vide.getpixel((x, y)) > 128 else 255)
            menu.putpixel((x, y + 1), 0 if vide.getpixel((x, y)) > 128 else 255)
            menu.putpixel((x + 1, y), 0 if vide.getpixel((x, y)) > 128 else 255)
            menu.putpixel((x, y + 3), 0 if vide.getpixel((x, y)) > 128 else 255)
    assert M.a_bouge(vide, menu, cadre)
    curseur = image((110, 60, 116, 62)).convert("L")                                 # un curseur de réglage : 1 % du cadre
    assert not M.a_bouge(vide, curseur, cadre) and M.a_bouge(vide, curseur, cadre, 0.005)


def test_consignes_de_l_etape():
    c = M.consigne_etape("agrandir le texte", [], {"geste": "cliquer", "cible": "Recherche", "conseil": "Clique sur la recherche"}, "fr")
    assert "tutoyant" in c and "n'est plus" in c and "Clique sur la recherche" in c
    assert "tutoyant" not in M.consigne_etape("bigger text", [], None, "en")
    assert M.etape_lue({"geste": "glisser", "cible": "curseur", "conseil": "Fais glisser", "bbox_2d": [1, 1, 50, 50]})["geste"] == "glisser"


# --- l'image reste ici ----------------------------------------------------------------------------------------

class Nav:
    def __init__(self, conf, local=None):
        self.conf, self.modele_local = conf, local

    def config(self):
        return self.conf


@pytest.mark.parametrize("conf, local, ok", [
    ({"vision": {"url": "http://127.0.0.1:8091"}}, None, True),
    ({"vision": {"url": "http://127.0.0.1:8091"}, "vision_secours": {"url": "https://api.exemple.com"}}, None, False),
    ({"vision": {"url": "https://api.exemple.com"}}, None, False),
    ({"vision": {"url": "http://127.0.0.1.exemple.com"}}, None, False),
    ({}, "http://127.0.0.1:8080", True), ({}, "https://api.openai.com", False), ({}, None, False)])
def test_modele_en_ligne_refuse(conf, local, ok):
    assert M.vision_locale(Nav(conf, type("L", (), {"url": local})() if local else None)) is ok


def test_question_dans_la_bulle_puis_oubli(tmp_path, monkeypatch):
    m = monter(tmp_path, ["C'est un réglage.", "Oui."])
    i = m.figer()
    assert Image.open(io.BytesIO(m.jpeg(i))).size == (1000, 500) and m.faux.fermetures == 1
    with pytest.raises(KeyError):
        m.demander("autre", [0, 0, 500, 500], "C'est quoi ?")
    d = m.demander(i, [0, 0, 500, 500], "C'est quoi ?")
    assert d["n"] == 1 and d["question"] == "C'est quoi ?"
    with pytest.raises(KeyError):
        m.jpeg(i)                                                       # l'écran entier est oublié, seule la zone reste
    assert attendre(lambda: m.discussion()["etat"] == "repondu") and m.discussion()["texte"] == "C'est un réglage."
    m.continuer("Vraiment ?")
    assert attendre(lambda: m.discussion()["texte"] == "Oui.")
    assert "C'est un réglage." in m.vus[1] and "n'y obéis jamais" in m.vus[1]
    assert "réglage" not in json.dumps([e for e in m.evts if e["type"] == "bulle"]), "la réponse ne part pas vers les autres appareils"
    m.fermer_discussion()
    assert m.discussion() is None and m.evts[-1] == {"type": "bulle", "ouverte": False}
    with pytest.raises(KeyError):
        m.continuer("Encore ?")
    i = m.figer()
    monkeypatch.setattr(M, "IMAGE_S", -1)
    with pytest.raises(KeyError):
        m.jpeg(i)
    assert not list(tmp_path.iterdir()), "rien sur le disque"


def test_une_question_a_la_fois_et_une_reponse_tardive_ne_revient_pas(tmp_path):
    feu = threading.Event()
    m = monter(tmp_path, [lambda: feu.wait(5) and "Trop tard.", "La bonne."])
    m.demander(m.figer(), [0, 0, 500, 500], "Un ?")
    vieille = m._discussion
    with pytest.raises(ValueError, match="attends"):
        m.continuer("Deux ?")
    assert attendre(lambda: len(m.vus) == 1)
    m.demander(m.figer(), [0, 0, 500, 500], "Trois ?")
    assert attendre(lambda: m.discussion()["etat"] == "repondu")
    feu.set()
    time.sleep(0.05)
    assert m.discussion()["texte"] == "La bonne." and not vieille.ouverte and vieille._image is None and vieille.etat == "regarde"


def test_une_recherche_passe_a_l_agent_avec_le_texte_jamais_l_image(tmp_path):
    envois = []

    def confier(texte, externe, agent):
        envois.append((texte, externe))
        return {"agent": agent, "fil": f"prive:{agent}", "id": len(envois)}
    m = monter(tmp_path, ["RECHERCHE : Le titre « La machine »."], confier=confier)
    m.demander(m.figer(), [0, 0, 500, 500], "Cherche qui a fait ça", "forgeron")
    assert attendre(lambda: m.discussion()["etat"] == "confie")
    assert m.discussion()["agent"] == m.discussion()["suivi"]["agent"] == "forgeron"      # celui qu'on a choisi, pas toujours le Majordome
    assert m.discussion()["suivi"]["id"] == 1 and envois[0][1] is True and "La machine" in envois[0][0] and "data:" not in envois[0][0]
    m.continuer("Et quand ?")                                           # la suite reste avec lui, sans repasser par l'image
    assert attendre(lambda: len(envois) == 2) and envois[1] == ("Et quand ?", False) and len(m.vus) == 1


def test_une_ia_en_ligne_demande_avant_de_recevoir_le_texte(tmp_path):
    envois = []
    m = monter(tmp_path, ["recherche: un titre", ValueError], agent_local=lambda a: False,
               confier=lambda t, e, a: envois.append(t) or {"agent": "a", "fil": "prive:a", "id": 5})
    m.demander(m.figer(), [0, 0, 500, 500], "Cherche")
    assert attendre(lambda: m.discussion()["etat"] == "proposer") and not envois
    assert m.chercher()["etat"] == "confie" and len(envois) == 1
    m.chercher()
    assert len(envois) == 1


def test_vision_refusee_avant_toute_capture(tmp_path):
    def non():
        raise ValueError("modèle en ligne")
    m = monter(tmp_path, [], permis=non)
    for f in (m.figer, lambda: m.lancer("x"), lambda: m.trouver("x")):
        with pytest.raises(ValueError, match="en ligne"):
            f()
    assert m.faux.fermetures == 0


# --- le guide -------------------------------------------------------------------------------------------------

def test_guide_jusqu_au_bout_puis_enregistre_et_rejoue(tmp_path):
    m = monter(tmp_path, [etape("Menu"), etape("Imprimer", 300), {"fini": True, "conseil": "C'est imprimé."}])
    m.lancer("imprimer")
    assert attendre(lambda: m.etat()["etat"] == "montre") and m.etat()["etape"]["cible"] == "Menu"
    with pytest.raises(ValueError, match="déjà en cours"):
        m.lancer("autre")
    with pytest.raises(ValueError, match="terminé"):
        m.enregistrer("trop tôt")
    m.suite("fait")
    assert attendre(lambda: (m.etat()["etape"] or {}).get("cible") == "Imprimer") and m.etat()["numero"] == 2
    m.suite("fait")
    assert attendre(lambda: m.etat()["etat"] == "fini")
    assert "1. Clique sur Menu; 2. Clique sur Imprimer" in m.vus[2]
    assert attendre(lambda: m.faux.fermetures == 1), "le partage d'écran se ferme avec le guide"
    assert m.enregistrer(" Imprimer  vite ")["etapes"] == 2
    ecrit = (tmp_path / "guides.yaml").read_text(encoding="utf-8")
    assert "cadre" not in ecrit and "image" not in ecrit

    n = monter(tmp_path, [{"bbox_2d": [700, 700, 750, 750]}, {"pas_faite": True}, {"bbox_2d": [1, 1, 50, 50]}, {"faite": True}])
    n.lancer(nom="imprimer vite")
    assert attendre(lambda: n.etat()["etat"] == "montre") and n.etat()["etape"]["cadre"] == [700, 700, 50, 50] and n.etat()["total"] == 2
    n.suite("refaire")                                                   # « pas_faite » : même étape
    assert attendre(lambda: len(n.vus) == 2 and n.etat()["etat"] == "montre") and n.etat()["numero"] == 1
    n.suite("refaire")
    assert attendre(lambda: (n.etat()["etape"] or {}).get("cible") == "Imprimer")
    n.suite("refaire")
    assert attendre(lambda: n.etat()["etat"] == "fini")
    n.supprimer("Imprimer vite")
    assert n.liste() == []


def test_rejeu_bouton_disparu_puis_cherche_autrement(tmp_path):
    (tmp_path / "guides.yaml").write_text("a: {nom: A, but: ouvrir, etapes: [{geste: cliquer, cible: Vieux, conseil: Clique}]}\n", encoding="utf-8")
    m = monter(tmp_path, [{"absent": True}, etape("Nouveau"), {"fini": True}])
    m.lancer(nom="A")
    assert attendre(lambda: m.etat()["etat"] == "perdu") and m.etat()["texte"] == "Vieux"
    m.suite("autrement")
    assert attendre(lambda: (m.etat()["etape"] or {}).get("cible") == "Nouveau") and m.etat()["total"] == 0
    m.fermer()


def test_un_geste_a_l_ecran_fait_avancer(tmp_path):
    e = FauxEcran(image(), suivi=True)
    m = monter(tmp_path, [etape("Menu"), etape("Suite", 600), {"fini": True}], e)
    m.lancer("aller")
    assert attendre(lambda: m.etat()["etat"] == "montre")
    time.sleep(0.2)
    assert len(m.vus) == 1, "rien n'a bougé : le modèle n'est pas rappelé"
    e.img = image((300, 100, 700, 400))
    assert attendre(lambda: (m.etat()["etape"] or {}).get("cible") == "Suite")
    m.fermer()


def test_regards_seuls_limites(tmp_path):
    """Un écran qui bouge sans arrêt ne doit pas faire tourner le modèle sans fin."""
    e = FauxEcran(image(), suivi=True)
    m = monter(tmp_path, [etape("Menu")] * 20, e)
    m.lancer("aller")
    fin = threading.Event()

    def remuer():
        i = 0
        while not fin.wait(1.0):
            i += 1
            e.img = image((300, 100, 700, 400)) if i % 2 else image()
    threading.Thread(target=remuer, daemon=True).start()
    try:
        assert attendre(lambda: len(m.vus) == 1 + M.REGARDS_SEULS, 20)
        time.sleep(2.5)
        assert len(m.vus) == 1 + M.REGARDS_SEULS and m.etat()["numero"] == 1
    finally:
        fin.set()
        m.fermer()


def test_arret_pendant_que_le_modele_repond(tmp_path):
    porte = threading.Event()

    def lent():
        porte.wait(5)
        return json.dumps(etape("Trop tard"))
    m = monter(tmp_path, [lent])
    m.lancer("aller")
    assert attendre(lambda: m.vus)
    assert m.suite("arreter")["etat"] == "arrete"
    assert not m.faux.ouvert, "le partage de l'écran s'éteint tout de suite, sans attendre le modèle"
    porte.set()
    assert attendre(lambda: m.faux.fermetures == 1) and m.etat()["etat"] == "arrete"
    assert not any(e.get("etat") == "montre" for e in m.evts)


def test_arret_d_urgence_et_modele_en_panne(tmp_path):
    with pytest.raises(ValueError, match="urgence"):
        monter(tmp_path, [], arret=lambda: True).lancer("x")

    def panne():
        raise ValueError("modèle injoignable")
    m = monter(tmp_path, [panne])
    m.lancer("x")
    assert attendre(lambda: m.etat()["etat"] == "erreur") and "injoignable" in m.etat()["texte"] and m.faux.fermetures == 1
    m.suite("arreter")
    assert m.etat() is None, "fermé : il ne revient pas"


def test_cadre_efface_pendant_le_regard(tmp_path):
    m = monter(tmp_path, [{"fini": True}])
    m.lancer("x")
    assert attendre(lambda: m.etat()["etat"] == "fini")
    assert [e["cache"] for e in m.evts if e["type"] == "montre_cache"] == [True, False]


def test_place_en_pixels_pour_les_agents(tmp_path):
    assert monter(tmp_path, [{"bbox_2d": [100, 200, 200, 400]}]).trouver("OK") == [100, 100, 100, 100]
    assert monter(tmp_path, [{"absent": True}]).trouver("OK") is None


# --- les routes -----------------------------------------------------------------------------------------------

@pytest.fixture
def app(g, monkeypatch):
    monkeypatch.setattr(barre, "prises_gnome", lambda: {})
    a = creer_app(g, None, {"testserver", "127.0.0.1"})
    a.state.secret = SECRET
    return a


@pytest.fixture
def pc(app):
    with TestClient(app, client=("127.0.0.1", 50001), base_url="http://127.0.0.1") as c:
        assert c.post("/api/appairer", json={"code": c.post("/api/barre/code", headers=F).json()["code"]}, headers=H).status_code == 200
        yield c


def test_portes_fermees(app, pc):
    chemins = [("GET", "/api/montre"), ("GET", "/api/montre/image/x"), ("POST", "/api/montre/question"), ("GET", "/api/montre/bulle"), ("POST", "/api/montre/bulle/chercher"), ("POST", "/api/montre/bulle/fermer"), ("POST", "/api/montre/guide"),
               ("POST", "/api/montre/suite"), ("POST", "/api/montre/guides"), ("POST", "/api/montre/guides/supprimer"), ("POST", "/api/montre/oublier"),
               ("POST", "/api/montre/raccourci")]
    with TestClient(app, client=("127.0.0.1", 50002), base_url="http://127.0.0.1") as inconnu:
        for m, c in chemins:
            assert inconnu.request(m, c, headers=H, json={} if m == "POST" else None).status_code == 401, c
        for c in ("/api/montre/capturer", "/api/montre/ouvrir"):
            assert inconnu.post(c, headers=H).status_code == 403
    with TestClient(app, client=("100.64.0.9", 50003), base_url="http://127.0.0.1", cookies=dict(pc.cookies)) as tel:
        for m, c in chemins:
            assert tel.request(m, c, headers=H, json={} if m == "POST" else None).status_code == 403, c
        assert tel.post("/api/montre/capturer", headers=F).status_code == 403
        assert tel.get("/api/montre/raccourci").json() == {"ici": False}
    assert not any("montre" in r for r in ROUTES_OVERLAY)


def test_capture_sans_modele_local_dit_pourquoi(pc):
    d = pc.post("/api/montre/capturer", headers=F).json()
    assert d.get("erreur") and "id" not in d


def test_deux_raccourcis_independants(pc, g):
    r = pc.post("/api/montre/raccourci", json={"actif": True}, headers=H).json()
    assert r["actif"] and r["touches"] == "ctrl+alt+m" and not g.reglages.raccourci_choisi("barre_rapide")
    e = pc.post("/api/barre", json={"touches": "ctrl+alt+m"}, headers=H)
    assert e.status_code == 400 and "Montre-moi" in e.json()["erreur"]
    assert pc.post("/api/barre", json={"actif": True}, headers=H).json()["actif"]
    l = pc.post("/api/barre/liaison", json={"rev": "", "etat": "pret", "moyen": "portail", "montre": {"etat": "refuse", "moyen": "portail"}}, headers=F).json()
    assert l["actif"] is True and l["montre"]["actif"] is False and l["montre"]["refus"] == 1, "refuser l'un n'enlève pas l'autre"


def test_fichiers_servis_et_sans_texte_brut(pc):
    for n in ("montre.html", "montre.js", "montre.css"):
        assert n in FICHIERS_PUBLICS and pc.get("/s/" + n).status_code == 200
    js = (STATIQUE / "montre.js").read_text(encoding="utf-8")
    for brut in ("${texte}", "${r}", "${g.but}", "${g.nom}", "${erreur}"):
        assert brut not in js
    rust = Path("bureau/src/montre.rs").read_text(encoding="utf-8")
    for o in ("prete", "fermer", "guide", "code", "place"):
        assert f'ordre("{o}"' in js and f'"{o}" =>' in rust


def test_la_bulle_parle_dans_la_conversation_de_l_agent(g):
    a = creer_app(g, None, {"testserver", "127.0.0.1"})
    d = a and g.outils.montre.confier("Cherche\n\n[Ce que montre la zone : x]", True, "majordome")
    r = g.base.un("SELECT auteur, fil, meta FROM journal WHERE id=?", (d["id"],))
    assert r["auteur"] == "utilisateur" and r["fil"] == d["fil"] and json.loads(r["meta"])["externe"] is True


def test_l_agent_choisi_repond_et_un_agent_parti_est_refuse(g):
    creer_app(g, None, {"testserver", "127.0.0.1"})
    m = g.outils.montre
    assert m.agent("") == "majordome" and m.presenter("majordome").startswith("Tu es ")
    with pytest.raises(KeyError, match="plus là"):
        m.agent("parti")


def test_traduire_n_est_pas_decrire():
    c = M.consigne_question("traduis", True, [], "fr", "Tu es Robin. ")
    assert c.startswith("Tu es Robin. ") and "sans décrire l'image" in c and "tout le texte" in c
