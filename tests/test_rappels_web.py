"""Rappels côté appareils : qui est prévenu, avec quel texte, une seule fois ; la page, le verrou, le service worker et les bases d'avant."""

import json
import shutil
import sqlite3
import subprocess
import threading
import time
import zipfile
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde.app import ouvrir
from guilde.base import VERSION
from guilde.config import Config
from guilde.web.acces import Acces
from guilde.web.cles import Cles
from guilde.web.rappels import CLE_PC, Annonceur
from guilde.web.serveur import FICHIERS_PUBLICS, creer_app

H = {"X-Guilde": "1"}
STATIQUE = Path(__file__).parent.parent / "guilde" / "web" / "statique"


class FauxPush:
    def __init__(self, *abonnes):
        self.abonnes, self.envois = set(abonnes), []

    def abonne(self, a):
        return a in self.abonnes

    def envoyer(self, ids, titre, corps, url="/", plus=None):
        self.envois.append({"a": ids, "titre": titre, "corps": corps, "url": url, **(plus or {})})


class FauxPC:
    def __init__(self):
        self.vues, self.fermees = {}, []

    def montrer(self, cle, titre, corps, actions, sur_action):
        self.vues[cle] = {"titre": titre, "corps": corps, "actions": [a for a, _ in actions], "agir": sur_action}
        return True

    def ouvertes(self):
        return list(self.vues)

    def fermer(self, cle):
        self.fermees.append(cle)
        del self.vues[cle]


@pytest.fixture
def a(g, monkeypatch):
    """Un PC (1), un téléphone (2). Les fils du push sont joués sur place."""
    acces = Acces(g.base)
    for nom in ("PC", "téléphone"):
        acces.appairer(acces.creer_code(nom))
    monkeypatch.setattr(threading.Thread, "start", lambda self: self.run())
    evts = type("Bus", (), {"vus": None, "emettre": lambda self, d: self.vus.append(d)})()
    evts.vus = []
    x = Annonceur(g, evts, FauxPush(2), Cles(g.base), acces, {})
    x.pc = FauxPC()
    g.base.ecrire_etat(CLE_PC, [1])
    x.maintenant = time.time()
    x.rappels.horloge = lambda: x.maintenant
    return x


def sonner(a, texte="appeler le garage", dans="dans 10 minutes", retard=0, **k):
    r, _ = a.rappels.creer(texte, dans, **k)
    a.maintenant += 600 + retard
    a.rappels.tic()
    return a.rappels.obtenir(r["id"])


def test_chaque_appareil_une_fois(a):
    r = sonner(a)
    a.passer(), a.passer()
    envoi, = a.push.envois
    assert envoi["a"] == [2] and envoi["corps"] == "appeler le garage" and envoi["tag"] == f"rappel-{r['id']}" and envoi["sonnerie"] == r["sonne_le"]
    assert [x["action"] for x in envoi["actions"]] == ["reporter", "terminer"]
    assert a.pc.vues[f"rappel-{r['id']}"]["actions"] == ["default", "reporter", "terminer"]
    evt, = a.bus.vus
    assert evt == {"type": "rappel", "rappels": [r["id"]], "servis": [1, 2]} and "garage" not in json.dumps(evt)


def test_pas_de_double_sur_le_pc(a):
    a.push.abonnes = {1, 2}                      # le navigateur du PC reçoit déjà le push
    sonner(a)
    a.passer()
    assert a.pc.vues == {}
    a.push.abonnes = {2}
    a.noter_presence(1, {"visible": True, "regarde": True}, True)      # la page est sous les yeux : sa carte suffit
    sonner(a)
    a.passer()
    assert a.pc.vues == {} and a.bus.vus[-1]["servis"] == [2]
    a.noter_presence(1, {"visible": True, "regarde": False}, True)      # visible, mais derrière une autre fenêtre
    sonner(a)
    a.passer()
    assert len(a.pc.vues) == 1


@pytest.mark.parametrize("cas", ["empreinte", "reglage", "externe"])
def test_texte_cache(a, g, cas):
    if cas == "empreinte":
        g.base.x("INSERT INTO cles_acces(appareil, identifiant, cle_publique, compteur, hote, cree_le) VALUES(2, x'00', x'00', 0, 'h', 'x')")
    elif cas == "reglage":
        a.rappels.regler("texte_visible", False)
    sonner(a, "rendez-vous médical", externe=cas == "externe")
    a.passer()
    envoi, = a.push.envois
    assert "médical" not in json.dumps(envoi, ensure_ascii=False) and "actions" not in envoi and "attend" in envoi["corps"]
    pc, = a.pc.vues.values()
    assert ("médical" in pc["corps"]) == (cas == "empreinte")          # l'empreinte protège le téléphone, pas ce PC


def test_plusieurs_manques_une_seule_notification(a):
    for texte in ("un", "deux", "trois"):
        a.rappels.creer(texte, "dans 10 minutes")
    a.maintenant += 7200
    a.rappels.tic()
    a.passer(), a.passer()
    envoi, = a.push.envois
    assert "3" in envoi["titre"] and "actions" not in envoi and len(a.bus.vus[0]["rappels"]) == 3


def test_un_seul_manque_le_dit(a):
    sonner(a, retard=3600)
    a.passer()
    assert a.push.envois[0]["titre"].startswith("Rappel manqué")


def test_boutons_du_pc_et_fermeture(a):
    r = sonner(a)
    a.passer()
    vue = a.pc.vues[f"rappel-{r['id']}"]
    a.rappels.terminer(r["id"])                    # fait depuis le téléphone
    a.passer()
    assert a.pc.fermees == [f"rappel-{r['id']}"]
    with pytest.raises(ValueError, match="déjà été traité"):
        vue["agir"]("reporter")
    r = sonner(a)
    a.passer()
    a.pc.vues[f"rappel-{r['id']}"]["agir"]("reporter")
    assert a.rappels.obtenir(r["id"])["etat"] == "prevu"
    ouvert = []
    a.ouvrir = lambda: ouvert.append(1)
    vue["agir"]("default")
    assert ouvert == [1]


# --- routes -----------------------------------------------------------------------------------------

@pytest.fixture
def client(g):
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("téléphone")}, headers=H)
        yield c


def test_page(client, g):
    d = client.post("/api/rappels/comprendre", json={"quand": "dans 10 minutes", "repete": "non"}, headers=H).json()
    assert d["attente"] == "dans 10 min" and client.get("/api/rappels").json()["prevus"] == []
    assert client.post("/api/rappels/comprendre", json={"quand": "un jour"}, headers=H).status_code == 400
    r = client.post("/api/rappels", json={"texte": "x", "quand": "demain à 9:00", "repete": "chaque semaine"}, headers=H).json()["rappel"]
    d = client.post("/api/rappels/comprendre", json={"quand": "", "repete": "=", "id": r["id"]}, headers=H).json()
    assert d["quand"] == r["quand"] and d["repetition"] == r["repetition_dite"]
    r2 = client.post(f"/api/rappels/{r['id']}", json={"texte": "y"}, headers=H).json()["rappel"]
    assert r2["texte"] == "y" and r2["instant"] == r["instant"]
    assert client.post("/api/rappels/reglages", json={"quoi": "texte_visible", "oui": False}, headers=H).json()["texte_visible"] is False
    assert client.post("/api/rappels/9999/terminer", json={}, headers=H).status_code == 400
    assert client.delete(f"/api/rappels/{r['id']}", headers=H).json()["ok"] and client.get("/api/rappels").json()["prevus"] == []
    assert g.base.un("SELECT COUNT(*) AS n FROM audit WHERE outil LIKE 'rappel_%'")["n"] == 3


def test_anglais(client, g):
    g.reglages.regler_langue("en")
    d = client.post("/api/rappels", json={"texte": "call mom", "quand": "tomorrow at 9 am"}, headers=H).json()["rappel"]
    assert d["quand"].startswith("tomorrow (") and d["quand"].endswith("at 9:00 AM")
    assert "understand" in client.post("/api/rappels/comprendre", json={"quand": "whenever"}, headers=H).json()["erreur"]


def test_sans_en_tete_sans_appareil_ou_verrouille(client, g):
    r = client.post("/api/rappels", json={"texte": "x", "quand": "demain à 9:00"}, headers=H).json()["rappel"]
    assert client.post(f"/api/rappels/{r['id']}/terminer", json={}).status_code == 403
    n = client.get("/api/moi").json()["appareil"]["id"]
    g.base.x("INSERT INTO cles_acces(appareil, identifiant, cle_publique, compteur, hote, cree_le) VALUES(?, x'00', x'00', 0, 'h', 'x')", (n,))
    assert client.get("/api/rappels").status_code == 423
    assert client.post(f"/api/rappels/{r['id']}/terminer", json={}, headers=H).status_code == 423
    client.cookies.clear()
    assert client.get("/api/rappels").status_code == 401


# --- fichiers de la page --------------------------------------------------------------------------------

def test_fichiers_servis_et_en_cache(client):
    assert "rappels.js" in FICHIERS_PUBLICS and '"/s/rappels.js"' in (STATIQUE / "sw.js").read_text(encoding="utf-8")
    assert client.get("/s/rappels.js").status_code == 200


SW = r"""
const vm = require("vm"), fs = require("fs"), ecoutes = {}, faits = [];
let regarde = false, statut = 200;
const self = { addEventListener: (n, f) => { ecoutes[n] = f; }, navigator: { userAgent: "Mozilla/5.0 Chrome/140 Safari/537.36" },
  registration: { showNotification: async (titre, o) => faits.push(["montre", titre, o.tag, o.actions.length]) },
  clients: { matchAll: async () => regarde ? [{ focused: true, visibilityState: "visible" }] : [], openWindow: async (u) => faits.push(["ouvre", u]) } };
vm.runInNewContext(fs.readFileSync(process.argv[1], "utf8"), { self, URL, caches: {}, location: {}, console, Boolean, JSON, Error,
  fetch: async (u, o) => { faits.push(["envoie", u, o.headers["X-Guilde"], o.body]); return { ok: statut === 200, status: statut }; } });
const jouer = async (nom, e) => { let p; ecoutes[nom]({ waitUntil: (x) => { p = x; }, ...e }); await p; };
const pousser = (d) => jouer("push", { data: { json: () => d } });
const cliquer = (action, data) => jouer("notificationclick", { action, notification: { close() {}, data } });
(async () => {
  const rappel = { titre: "Rappel", corps: "x", url: "/#/rappels", tag: "rappel-3", rappel: 3, sonnerie: "s", actions: [{}, {}] };
  await pousser(rappel);
  regarde = true; await pousser(rappel); await pousser({ titre: "Chef", corps: "x", url: "/#/fil/1" }); regarde = false;
  await cliquer("terminer", rappel); statut = 423; await cliquer("reporter", rappel); await cliquer("", rappel);
  console.log(JSON.stringify(faits));
})();
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_service_worker():
    s = subprocess.run(["node", "-e", SW, str(STATIQUE / "sw.js")], capture_output=True, text=True, timeout=30)
    assert s.returncode == 0, s.stderr
    corps = json.dumps({"sonnerie": "s"}, separators=(",", ":"))
    assert json.loads(s.stdout) == [
        ["montre", "Rappel", "rappel-3", 2], ["montre", "Chef", "/#/fil/1", 0],            # page sous les yeux : pas de rappel en double
        ["envoie", "/api/rappels/3/terminer", "1", corps], ["envoie", "/api/rappels/3/reporter", "1", corps], ["ouvre", "/#/rappels"], ["ouvre", "/#/rappels"]]


# --- bases d'avant ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("archive", sorted((Path(__file__).parent / "anciennes-versions").glob("*.zip")), ids=lambda f: f.stem)
def test_ancienne_base_recoit_la_table(archive, tmp_path, faux):
    with zipfile.ZipFile(archive) as z:
        z.extractall(tmp_path / "donnees")
    g = ouvrir(Config(donnees=tmp_path / "donnees", url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        assert g.routines.rappels.creer("x", "demain à 9:00")[0]["etat"] == "prevu"
    finally:
        g.fermer()


def test_base_d_hier_sans_la_table(cfg, g, faux):
    """La version de la base ne change pas : la table s'ajoute seule, et la version d'avant rouvre encore ces données."""
    g.equipe.publier("prive:majordome", "guilde", "gardé", cibles=[])
    g.base.x("DROP TABLE rappels")
    g.fermer()
    fichier = cfg.donnees / "guilde.sqlite"
    with closing(sqlite3.connect(fichier)) as cx:
        assert cx.execute("PRAGMA user_version").fetchone()[0] == VERSION == 6
        avant = {t: cx.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for (t,) in cx.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND sql NOT LIKE 'CREATE VIRTUAL%'").fetchall()}
    g2 = ouvrir(cfg, llm=faux)
    try:
        g2.routines.rappels.creer("x", "demain à 9:00")
        assert {t: n for t, n in avant.items() if g2.base.un(f"SELECT COUNT(*) AS n FROM {t}")["n"] < n} == {}
        assert g2.base.un("PRAGMA user_version")[0] == VERSION
    finally:
        g2.fermer()
