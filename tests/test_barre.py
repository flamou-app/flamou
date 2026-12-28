"""La barre rapide (docs/BARRE.md) : combinaisons, conflits chez GNOME, réglage, liaison avec la fenêtre, et ce que ses jetons n'ouvrent pas."""

import json
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde import barre
from guilde.web.serveur import FICHIERS_PUBLICS, ROUTES_OVERLAY, creer_app

STATIQUE = Path("guilde/web/statique")
RUST = Path("bureau/src/barre.rs")
H = {"X-Guilde": "1"}
SECRET = "secret-de-la-fenetre"
F = {**H, "X-Fenetre": SECRET}


@pytest.fixture
def app(g, monkeypatch):
    monkeypatch.setattr(barre, "prises_gnome", lambda: {"ctrl+alt+t": "GNOME", "ctrl+alt+space": "Claude"})
    a = creer_app(g, None, {"testserver", "127.0.0.1"})
    a.state.secret = SECRET
    return a


@pytest.fixture
def pc(app):
    """Un navigateur appairé, sur ce PC."""
    with TestClient(app, client=("127.0.0.1", 50001), base_url="http://127.0.0.1") as c:
        appairer(c, app)
        yield c


def appairer(c, app):
    code = c.post("/api/barre/code", headers=F).json()["code"]
    assert c.post("/api/appairer", json={"code": code}, headers=H).status_code == 200


# --- les combinaisons -----------------------------------------------------------------------------------

@pytest.mark.parametrize("ecrit, lu", [("Ctrl + Alt + F", "ctrl+alt+f"), ("alt+ctrl+f", "ctrl+alt+f"), ("Super+J", "super+j"),
                                       ("control+shift+space", "ctrl+maj+space"), ("ctrl+alt+F9", "ctrl+alt+f9")])
def test_combinaison_lue(ecrit, lu):
    assert barre.normaliser(ecrit) == lu


@pytest.mark.parametrize("ecrit", ["", "f", "ctrl+c", "alt+maj+a", "maj+a", "ctrl+alt", "ctrl+alt+f+g", "ctrl+alt+entree", "ctrl+alt+f13", "ctrl+alt+;rm"])
def test_combinaison_refusee(ecrit):
    with pytest.raises(ValueError):
        barre.normaliser(ecrit)


def test_accelerateurs_de_gnome():
    assert barre.depuis_accel("Press <Control><Alt>space") == "ctrl+alt+space"
    assert barre.depuis_accel("<Primary><Shift>F2") == "ctrl+maj+f2"
    assert barre.depuis_accel("<Hyper>a") is None and barre.depuis_accel("XF86Mail") is None
    assert barre.lisible("ctrl+maj+space", "fr") == "Ctrl+Maj+Espace" and barre.lisible("ctrl+maj+space", "en") == "Ctrl+Shift+Space"


def test_conflits_lus_chez_gnome():
    """GNOME accepte un raccourci déjà pris sans jamais l'activer : il faut le voir avant lui."""
    socle = "org.gnome.settings-daemon.global-shortcuts"
    media = "org.gnome.settings-daemon.plugins.media-keys"
    chemin = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom0/"
    reponses = {
        ("list-recursively",): f"{media} terminal ['<Primary><Alt>t']\norg.gnome.desktop.wm.keybindings close ['<Alt>F4']\ncom.autre x ['<Control><Alt>g']\n",
        ("get", socle, "applications"): "['com.exemple.App', 'flamou']",
        ("get", f"{socle}.application:/org/gnome/settings-daemon/global-shortcuts/com.exemple.App/", "shortcuts"): "[('x', {'shortcuts': <['<Control><Alt>space']>})]",
        ("get", f"{socle}.application:/org/gnome/settings-daemon/global-shortcuts/flamou/", "shortcuts"): "[('flamou-barre-ctrl-alt-f', {'shortcuts': <['<Control><Alt>f']>})]",
        ("get", media, "custom-keybindings"): f"['{chemin}']",
        ("get", f"{media}.custom-keybinding:{chemin}", "name"): "'Mes notes'",
        ("get", f"{media}.custom-keybinding:{chemin}", "binding"): "'<Super>j'",
    }
    prises = barre.prises_gnome(lambda *a: reponses.get(a, ""))
    assert prises == {"ctrl+alt+t": "GNOME", "alt+f4": "GNOME", "ctrl+alt+space": "com.exemple.App", "super+j": "Mes notes"}
    assert barre.libres(prises) == ["ctrl+alt+f", "ctrl+alt+j", "ctrl+maj+space"]      # la nôtre n'est pas un conflit


# --- le réglage -----------------------------------------------------------------------------------------

def test_active_d_office_mais_posee_seulement_une_fois_annoncee(g, pc, app):
    assert g.reglages.barre_rapide() == {"actif": True, "touches": "ctrl+alt+f", "refus": 0}
    assert not g.reglages.raccourci("montre")["actif"]                       # « Montre-moi » demande l'écran : il reste à activer
    assert not pc.get("/api/barre").json()["annoncer"]                       # sans la fenêtre de bureau, rien à annoncer
    d = pc.post("/api/barre/liaison", json={"rev": "x"}, headers=F).json()
    assert d["actif"] is False                                               # GNOME ne demande rien avant l'explication
    assert pc.get("/api/barre").json()["annoncer"] is True
    d = pc.post("/api/barre/annoncee", headers=H).json()
    assert d["actif"] and not d["annoncer"]
    assert pc.post("/api/barre/liaison", json={"rev": "x"}, headers=F).json()["actif"] is True
    pc.post("/api/barre", json={"actif": False}, headers=H)
    pc.post("/api/barre/annoncee", headers=H)
    assert not g.reglages.barre_rapide()["actif"]                            # un refus reste un refus


def test_le_premier_lancement_l_annonce_et_propose_un_raccourci_libre(g, pc, monkeypatch):
    assert "barre" not in [e["id"] for e in pc.get("/api/bienvenue/etat").json()["etapes"]]      # sans application de bureau
    monkeypatch.setenv("GUILDE_APPLICATION", "/opt/flamou")
    etapes = [e["id"] for e in pc.get("/api/bienvenue/etat").json()["etapes"]]
    assert etapes[etapes.index("controle") + 1] == "barre"
    monkeypatch.setattr(barre, "prises_gnome", lambda: {"ctrl+alt+f": "Fichiers", "ctrl+alt+space": "Claude"})
    q = pc.get("/api/bienvenue/question/barre").json()
    assert q["touches"] == ["Super", "J"] and q["defaut"] == "oui"
    url = "/api/bienvenue/question/barre"
    assert pc.post(url, json={"choix": "peut-être"}, headers=H).status_code == 400
    pc.post(url, json={"choix": "oui"}, headers=H)
    assert g.reglages.barre_rapide() == {"actif": True, "touches": "super+j", "refus": 0} and pc.get("/api/bienvenue/resume").json()["barre"] is True
    pc.post(url, json={"choix": "non"}, headers=H)
    assert g.reglages.barre_rapide()["actif"] is False and pc.get(url).json()["defaut"] == "non"


def test_reglee(g, pc):
    d = pc.post("/api/barre", json={"actif": True, "touches": "Super+J"}, headers=H).json()
    assert d["actif"] and d["touches"] == "super+j" and d["etat"] == "sans_fenetre" and d["affiche"] == "Super+J"
    assert pc.post("/api/barre", json={"actif": False}, headers=H).json()["etat"] == "coupe"
    g.reglages.ecrire({**g.reglages.lire(), "barre_rapide": {"actif": "oui", "touches": "f", "refus": -3}})
    assert g.reglages.barre_rapide() == {"actif": False, "touches": "ctrl+alt+f", "refus": 0}


def test_raccourci_deja_pris_refuse_avec_son_occupant(g, pc):
    g.reglages.regler_barre_rapide(False)
    r = pc.post("/api/barre", json={"actif": True, "touches": "ctrl+alt+space"}, headers=H)
    assert r.status_code == 400 and "Claude" in r.json()["erreur"] and "Ctrl+Alt+F" in r.json()["erreur"]
    assert not g.reglages.barre_rapide()["actif"]


def test_pris_apres_coup(g, pc, monkeypatch):
    pc.post("/api/barre", json={"actif": True}, headers=H)
    pc.post("/api/barre/etat", json={"etat": "pret", "moyen": "portail", "effectif": "Press <Control><Alt>f"}, headers=F)
    assert pc.get("/api/barre").json()["etat"] == "pret"
    monkeypatch.setattr(barre, "prises_gnome", lambda: {"ctrl+alt+f": "Fichiers"})
    d = pc.get("/api/barre").json()
    assert (d["etat"], d["qui"]) == ("pris", "Fichiers") and "ctrl+alt+f" not in [x["touches"] for x in d["libres"]]


def test_un_refus_coupe_le_raccourci_et_la_question_reviendra(g, pc):
    pc.post("/api/barre", json={"actif": True}, headers=H)
    pc.post("/api/barre/etat", json={"etat": "refuse", "moyen": "portail", "effectif": ""}, headers=F)
    assert g.reglages.barre_rapide() == {"actif": False, "touches": "ctrl+alt+f", "refus": 1}
    assert pc.get("/api/barre").json()["etat"] == "refuse"
    pc.post("/api/barre/etat", json={"etat": "refuse"}, headers=F)
    assert g.reglages.barre_rapide()["refus"] == 1                  # redit, il ne compte qu'une fois
    pc.post("/api/barre", json={"actif": True}, headers=H)
    d = pc.post("/api/barre/liaison", json={"rev": "ancienne"}, headers=F).json()
    assert d["actif"] and d["refus"] == 1                           # un nom neuf pour GNOME, qui garde l'ancien refus


def test_changer_de_touche_oublie_l_ancien_appui(g, pc):
    pc.post("/api/barre", json={"actif": True}, headers=H)
    pc.post("/api/barre/etat", json={"etat": "pret", "moyen": "x11", "effectif": "ctrl+alt+f", "appui": 1700000000}, headers=F)
    assert pc.get("/api/barre").json()["appui"] == 1700000000
    assert pc.post("/api/barre", json={"touches": "ctrl+alt+j"}, headers=H).json()["appui"] == 0


# --- la fenêtre -----------------------------------------------------------------------------------------

def test_la_liaison_attend_un_changement(app, g, pc):
    rev = pc.post("/api/barre/liaison", json={}, headers=F).json()["rev"]
    recu = {}

    def attendre():
        debut = time.monotonic()
        recu["d"] = pc.post("/api/barre/liaison", json={"rev": rev}, headers=F).json()
        recu["duree"] = time.monotonic() - debut
    f = threading.Thread(target=attendre)
    f.start()
    fin = time.monotonic() + 5
    while not app.state.barre.fenetres and time.monotonic() < fin:
        time.sleep(0.01)
    time.sleep(0.3)
    assert "d" not in recu and app.state.barre.fenetres == 1          # rien ne tourne : la réponse attend
    assert pc.post("/api/barre/ouvrir", headers=F).json() == {"ouverte": True}
    f.join(5)
    assert recu["d"]["ouvrir"] == 1 and recu["d"]["rev"] != rev and recu["duree"] >= 0.3
    assert app.state.barre.fenetres == 0


def test_sans_fenetre_rien_ne_s_ouvre(pc):
    assert pc.post("/api/barre/ouvrir", headers=F).json() == {"ouverte": False}
    assert pc.post("/api/barre/essayer", json={}, headers=H).status_code == 400


def test_ce_que_dit_la_fenetre_est_verifie():
    b = barre.Barre()
    b.noter({"etat": "<b>", "moyen": "autre", "effectif": "<script>", "appui": True, "commande": "a\nb"})
    assert (b.etat, b.moyen, b.effectif, b.appui, b.commande) == ("", "", "", 0, "")
    b.noter({"etat": "indisponible", "commande": '"/opt/flamou" --barre'})
    assert b.etat == "indisponible" and b.commande == '"/opt/flamou" --barre'


# --- les droits -----------------------------------------------------------------------------------------

FENETRE = ("notification", "liaison", "etat", "ouvrir", "code")


def test_le_jeton_de_la_fenetre_transparente_n_ouvre_rien(app, g):
    jeton = (g.cfg.donnees / "overlay.jeton").read_text(encoding="utf-8").strip()
    assert ROUTES_OVERLAY == frozenset({"/api/evenements", "/api/agents", "/api/etat"})
    with TestClient(app, client=("127.0.0.1", 50001), base_url="http://127.0.0.1") as c:
        o = {**H, "X-Guilde-Overlay": jeton}
        assert c.get("/api/barre", headers=o).status_code == 401
        assert c.post("/api/barre", json={"actif": True}, headers=o).status_code == 401
        assert c.post("/api/fils/prive:majordome/messages", json={"texte": "x"}, headers=o).status_code == 401
        for r in FENETRE:
            assert c.post(f"/api/barre/{r}", json={}, headers=o).status_code == 403, r
    assert not g.reglages.raccourci_choisi("barre_rapide")


def test_le_secret_est_exige_et_seulement_sur_ce_pc(app):
    with TestClient(app, client=("127.0.0.1", 50001), base_url="http://127.0.0.1") as c:
        for r in FENETRE:
            assert c.post(f"/api/barre/{r}", json={}, headers=H).status_code == 403, r
            assert c.post(f"/api/barre/{r}", json={}, headers={**H, "X-Fenetre": "faux"}).status_code == 403, r
        app.state.secret = ""                                        # pas encore annoncé : un en-tête vide n'ouvre rien
        assert c.post("/api/barre/code", headers={**H, "X-Fenetre": ""}).status_code == 403
        app.state.secret = SECRET
        appairer(c, app)
        cookies = dict(c.cookies)
    with TestClient(app, client=("127.0.0.1", 50003), base_url="http://127.0.0.1", cookies=cookies,
                    headers={"X-Forwarded-For": "100.64.0.9"}) as loin:             # par un relais : le téléphone
        for r in FENETRE:
            assert loin.post(f"/api/barre/{r}", json={}, headers=F).status_code == 403, r
        assert loin.get("/api/barre").json() == {"ici": False}
        assert loin.post("/api/barre", json={"actif": True}, headers=H).status_code == 403


def test_la_barre_est_un_appareil_comme_un_autre(app, g):
    with TestClient(app, client=("127.0.0.1", 50001), base_url="http://127.0.0.1") as c:
        assert c.post("/api/fils/prive:majordome/messages", json={"texte": "x"}, headers=H).status_code == 401
        code = c.post("/api/barre/code", headers=F).json()["code"]
        assert c.post("/api/appairer", json={"code": code}, headers=H).status_code == 200
        a = next(x for x in c.get("/api/appareils").json()["appareils"] if x["nom"] == "Barre rapide")
        assert c.post("/api/fils/prive:majordome/messages", json={"texte": "bonjour"}, headers=H).json()["id"]
        with TestClient(app, client=("127.0.0.1", 50002), base_url="http://127.0.0.1") as autre:
            assert autre.post("/api/appairer", json={"code": code}, headers=H).status_code != 200      # une seule fois
        assert a["id"]


# --- les pages et la fenêtre se comprennent ---------------------------------------------------------------

def test_fichiers_servis_sans_appairage(app):
    noms = ("barre.html", "barre.css", "barre.js", "barre-reglages.js")
    sw = (STATIQUE / "sw.js").read_text(encoding="utf-8")
    with TestClient(app) as c:
        for n in noms:
            assert n in FICHIERS_PUBLICS and c.get(f"/s/{n}").status_code == 200 and f"/s/{n}" in sw, n


def test_ordres_de_la_page_connus_de_la_fenetre():
    js, rust = (STATIQUE / "barre.js").read_text(encoding="utf-8"), RUST.read_text(encoding="utf-8")
    ordres = set(re.findall(r'\bordre\("(\w+)"', js)) | {"garder", "fermer"}
    bras = set(re.findall(r'"(\w+)"', " ".join(re.findall(r'^        ((?:"\w+" ?\|? ?)+)=> \{', rust, re.M))))
    assert ordres == bras == {"prete", "hauteur", "fil", "garder", "fermer", "code"}
    for f in ("ouvrir", "fermer", "code"):
        assert f"{f}(" in rust and re.search(r"window\.flamouBarre = \{[^}]*\b" + f, js)
    for e in re.findall(r'"etat": "(\w+)"', rust):
        assert e in barre.ETATS
    idents = re.findall(r'=> "(flamou-\w+)",', rust)
    assert len(idents) == 2 and all(i.startswith(barre.IDENT) for i in idents)


def test_la_barre_passe_par_le_chemin_normal_et_ne_donne_aucun_accord():
    js = (STATIQUE / "barre.js").read_text(encoding="utf-8")
    routes = set(re.findall(r'api\([`"](/api/[\w/-]*)', js))
    assert routes == {"/api/moi", "/api/agents", "/api/voix", "/api/fils/", "/api/presence", "/api/appairer"}
    assert "overlay" not in js.lower() and "/api/validations" not in js


def test_fermee_elle_ne_garde_ni_connexion_ni_minuterie():
    js = (STATIQUE / "barre.js").read_text(encoding="utf-8")
    fermer = js[js.index("function fermer("):js.index("async function code(")]
    assert "flux?.close()" in fermer and "DICT.quitter()" in fermer and "setInterval" not in js


def test_aucune_fenetre_ne_prend_le_clavier_a_l_utilisateur():
    """Un agent qui se met au travail montre la fenêtre transparente : elle ne doit jamais devenir la fenêtre active."""
    rust = Path("bureau/src/main.rs").read_text(encoding="utf-8")
    overlay = rust[rust.index("fn creer_overlay_pc"):]
    assert ".focusable(false)" in overlay[:overlay.index(".build()")]
    assert "HotKeyState::Released" in RUST.read_text(encoding="utf-8") and '"Deactivated"' in RUST.read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_touches_enfoncees_ecrites_comme_le_serveur_les_lit(tmp_path):
    js = (STATIQUE / "barre-reglages.js").read_text(encoding="utf-8").replace('import { t } from "./i18n.js";', "const t = (c, x) => x;")
    (tmp_path / "r.mjs").write_text(js, encoding="utf-8")
    cas = [{"key": "f", "code": "KeyF", "ctrlKey": True, "altKey": True}, {"key": " ", "code": "Space", "ctrlKey": True, "shiftKey": True},
           {"key": "a", "code": "KeyQ", "ctrlKey": True, "altKey": True}, {"key": "&", "code": "Digit1", "metaKey": True},
           {"key": "F5", "code": "F5", "ctrlKey": True, "altKey": True}, {"key": "Control", "code": "ControlLeft", "ctrlKey": True}]
    (tmp_path / "e.mjs").write_text(f"import {{ combinaison }} from './r.mjs'; console.log(JSON.stringify({json.dumps(cas)}.map(combinaison)));", encoding="utf-8")
    r = subprocess.run(["node", str(tmp_path / "e.mjs")], capture_output=True, text=True, timeout=30)
    lus = json.loads(r.stdout)
    assert lus == ["ctrl+alt+f", "ctrl+maj+space", "ctrl+alt+a", "super+1", "ctrl+alt+f5", ""]      # AZERTY : la lettre écrite sur la touche
    assert all(barre.normaliser(x) == x for x in lus if x)


def test_le_bouton_d_une_notification_et_le_nombre_de_la_barre_des_taches(app, monkeypatch):
    recus = []
    monkeypatch.setattr(app.state.notifications, "agir", lambda jeton, geste: recus.append((jeton, geste)) or jeton == "bon")
    with TestClient(app, client=("127.0.0.1", 50001), base_url="http://127.0.0.1") as c:
        assert c.post("/api/barre/notification", json={"jeton": "bon", "geste": "terminer"}, headers=F).json() == {"ouverte": True}
        assert c.post("/api/barre/notification", json={"geste": "terminer"}, headers=F).json() == {"ouverte": False}
        assert recus == [("bon", "terminer"), ("", "terminer")]
        app.state.finis = 3
        assert c.post("/api/barre/liaison", json={"rev": "?"}, headers=F).json()["finis"] == 3
