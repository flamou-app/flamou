"""Mains libres : quand la parole commence et finit, ce qu'elle veut dire, et les routes de la voix phrase par phrase."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

STATIQUE = Path(__file__).resolve().parent.parent / "guilde" / "web" / "statique"
H = {"X-Guilde": "1"}
sans_node = pytest.mark.skipif(shutil.which("node") is None, reason="node absent")


def node(corps: str):
    script = f'import * as O from {json.dumps((STATIQUE / "oreille.js").as_uri())};\nconsole.log(JSON.stringify((() => {{ {corps} }})()));'
    r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


SUITE = """const suite = (niveaux, flamou = false, o = new O.Oreille()) => niveaux.map((n, i) => [i, o.entendre(n, flamou)]).filter((x) => x[1]);
const fois = (n, v) => Array(n).fill(v);"""


@sans_node
def test_une_phrase_commence_vite_et_finit_apres_une_vraie_pause():
    r = node(SUITE + "return suite([...fois(20, 60), ...fois(10, 3000), ...fois(7, 60), ...fois(10, 3000), ...fois(15, 60)]);")
    assert r == [[21, "debut"], [57, "fin"]]                 # la pause de 0,7 s ne coupe pas ; 1,1 s de silence, si


@sans_node
def test_un_claquement_ou_un_bruit_constant_ne_lance_rien():
    assert node(SUITE + "return suite([...fois(20, 60), 9000, ...fois(20, 60)]);") == []
    r = node(SUITE + "return suite([...fois(30, 60), ...fois(200, 900)]);")       # un ventilateur démarre : le seuil le rattrape et la « parole » se termine
    assert [x[1] for x in r] == ["debut", "fin"]


@sans_node
def test_pendant_que_flamou_parle_il_faut_parler_plus_fort():
    assert node(SUITE + "return suite([...fois(20, 60), ...fois(10, 450)], true);") == []
    assert node(SUITE + "return suite([...fois(20, 60), ...fois(10, 450)]);") == [[21, "debut"]]
    assert node(SUITE + "return suite([...fois(20, 60), ...fois(10, 3000)], true);") == [[21, "debut"]]
    assert node(SUITE + "return suite([...fois(20, 60), 100, 4100, 1050, 150, 250], true);") == [[22, "debut"]]      # mots hachés par l'anti-écho


@sans_node
def test_au_revoir_stop_bruit_et_echo():
    assert node("""return ["Au revoir.", "Merci, au revoir !", "OK, c'est tout.", "Bye bye", "Goodbye.", "À bientôt Flamou"].map(O.ditAuRevoir);""") == [True] * 6
    assert node("""return ["Comment dit-on au revoir en japonais ?", "C'est tout ce que j'ai trouvé", "Merci", "Oui"].map(O.ditAuRevoir);""") == [False] * 4
    assert node("""return ["Stop.", "Arrête !", "Tais-toi.", "Stop Flamou", "Arrête le minuteur", "Le bus fait un stop"].map(O.ditStop);""") == [True] * 4 + [False] * 2
    assert node("""return ["", " ... ", "[Musique]", "Sous-titres réalisés par la communauté d'Amara.org", "Merci d'avoir regardé cette vidéo !", "Merci."].map(O.utile);""") == [""] * 5 + ["Merci."]
    lu = "Il fera beau le matin, puis quelques averses arriveront dans l'après-midi."
    assert node(f"""const lu = {json.dumps(lu)}; return ["puis quelques averses arriveront", "quelques averses arrivent dans l'après-midi", "Non", "Et dimanche, quel temps fera-t-il ?"].map((x) => O.estEcho(x, lu));""") == [True, False, False, False]


@pytest.fixture
def api(g, monkeypatch):
    a, dits = g.outils.annexes, []
    monkeypatch.setattr(a, "disponibles", lambda: {"embeddings": False, "transcription": True, "synthese": True})
    monkeypatch.setattr(a, "synthese", lambda texte: (dits.append(texte) or texte.encode(), "audio/wav"))
    monkeypatch.setattr(a, "transcrire", lambda son, mime="audio/webm": dits.append(mime) or "")
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
        yield c, dits


def test_une_phrase_se_dit_tout_de_suite(g, api):
    c, dits = api
    assert c.post("/api/voix/phrase", json={"texte": " Bonjour ! "}, headers=H).content.decode() == "Bonjour !"
    assert c.post("/api/voix/phrase", json={"texte": ""}, headers=H).status_code == 400
    assert c.post("/api/voix/phrase", json={"texte": "a" * 601}, headers=H).status_code == 400 and dits == ["Bonjour !"]


@sans_node
def test_decoupage_en_phrases():
    assert node("""return O.phrases("Bonjour ! Il fait beau.\\n- À demain.\\n---");""") == ["Bonjour !", "Il fait beau.", "- À demain."]
    r = node("""return O.phrases("un mot, ".repeat(80));""")
    assert all(len(x) <= 241 for x in r) and " ".join(r) == ("un mot, " * 80).strip()


def test_reveil_et_routes_reservees_aux_appareils(g, api, monkeypatch):
    c, dits = api
    assert c.post("/api/voix/reveil", headers=H).status_code == 200
    monkeypatch.setattr(g.outils.annexes, "disponibles", lambda: {"embeddings": False, "transcription": False, "synthese": False})
    assert c.post("/api/voix/reveil", headers=H).status_code == 400
    inconnu = TestClient(c.app)
    assert inconnu.post("/api/voix/phrase", json={"texte": "x"}, headers=H).status_code in (401, 403) and inconnu.post("/api/voix/reveil", headers=H).status_code in (401, 403)


def test_cablage_micro_et_accords():
    ml, app = (STATIQUE / "mains-libres.js").read_text(encoding="utf-8"), (STATIQUE / "app.js").read_text(encoding="utf-8")
    serveur, sw = (STATIQUE.parent / "serveur.py").read_text(encoding="utf-8"), (STATIQUE / "sw.js").read_text(encoding="utf-8")
    for n in ("mains-libres.js", "oreille.js"):
        assert serveur.count(f'"{n}"') == 2 and f'"/s/{n}"' in sw
    assert "prendreMicro(moi, true)" in ml and "echoCancellation: antiEcho" in ml and "x.stop()" in ml and '"pagehide"' in ml and '"Escape"' in ml
    assert 'agent: f.id.replace(/^prive:/, "")' in app
    assert "validations" not in ml                                  # jamais d'accord donné à la voix
    assert 'f.type === "prive"' in app and "ML.evenement(d);" in app and "VOIX.auto && !ML.actif()" in app
    assert "n'a pas pu répondre" in ml and "n'a pas pu répondre. {pannes" in (STATIQUE.parent.parent / "equipe.py").read_text(encoding="utf-8")
