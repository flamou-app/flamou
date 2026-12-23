"""Dictée en direct : le découpage en phrases, le texte stable et provisoire, et la route WebSocket (avec une fausse transcription)."""

import math
import wave
from array import array
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from guilde import dictee_direct as dd
from guilde.web import serveur
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}


def parole(s: float, amplitude: int = 3000) -> bytes:
    return array("h", (int(amplitude * math.sin(i * 0.06)) for i in range(int(s * dd.TAUX)))).tobytes()


def silence(s: float) -> bytes:
    return bytes(int(s * dd.TAUX) * 2)


def morceaux(pcm: bytes, s: float = 1.0):
    n = int(s * dd.TAUX) * 2
    return [pcm[i:i + n] for i in range(0, len(pcm), n)]


class FauxModele:
    """Un « Whisper » qui compte : « phrase N » pour le N-ième son reçu, et note la durée de chacun."""
    def __init__(self):
        self.durees: list[float] = []

    def __call__(self, son: bytes) -> str:
        with wave.open(BytesIO(son)) as w:
            assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
            self.durees.append(w.getnframes() / 16000)
        return f"phrase {len(self.durees)}"


# --- le découpage ---------------------------------------------------------------------------

def test_une_pause_ferme_la_phrase_et_le_bruit_bref_est_ignore():
    d = dd.Decoupeur()
    d.ajouter(dd.energie(silence(0.5) + parole(0.1) + silence(1.0) + parole(1.0) + silence(1.0) + parole(0.6)))
    assert len(d.fermees) == 1                                                   # le bip de 0,1 s n'est pas de la parole
    assert d.fermees[0].debut * 0.03 == pytest.approx(1.6 - dd.MARGE_S, abs=0.1) and d.fermees[0].fin * 0.03 == pytest.approx(2.6 + dd.MARGE_S, abs=0.1)
    assert d.ouverte is not None and d.ouverte.parole * 0.03 == pytest.approx(0.6, abs=0.1)


def test_une_phrase_trop_longue_est_coupee_au_creux_le_plus_calme():
    d = dd.Decoupeur()
    d.ajouter(dd.energie(parole(9) + parole(0.3, 400) + parole(8)))            # 17 s sans vraie pause, un creux à 9 s
    assert len(d.fermees) == 1 and d.fermees[0].fin * 0.03 == pytest.approx(9.15, abs=0.3)
    assert d.ouverte is not None and d.ouverte.debut == d.fermees[0].fin


# --- la session -----------------------------------------------------------------------------

def test_texte_stable_et_provisoire_et_final():
    modele = FauxModele()
    s = dd.Session(modele)
    reponses = []
    for m in morceaux(silence(0.3) + parole(2.0) + silence(0.9) + parole(1.5)):
        s.ajouter(m)
        if s.a_faire():
            s.avancer()
            reponses.append((s.texte(), s.provisoire))
    assert len(s.stable) == 1 and s.provisoire.startswith("phrase")            # la pause a fermé la 1re phrase ; la 2e est en cours
    assert [len(r[0]) for r in reponses] == sorted(len(r[0]) for r in reponses)       # le stable ne fait que grandir
    s.avancer(fin=True)
    assert len(s.stable) == 2 and s.provisoire == "" and s.texte().count("phrase") == 2


def test_le_provisoire_deja_calcule_est_reutilise_a_la_cloture():
    modele = FauxModele()
    s = dd.Session(modele)
    for m in morceaux(parole(2.0)):
        s.ajouter(m)
    s.avancer()                                                                   # provisoire de la phrase de 2 s
    assert modele.durees == [pytest.approx(2.0, abs=0.05)] and s.provisoire == "phrase 1"
    s.ajouter(silence(1.0))
    s.avancer()                                                                   # la pause ferme la phrase : pas de nouveau calcul
    assert len(modele.durees) == 1 and s.stable == ["phrase 1"] and s.provisoire == ""


def test_du_silence_ou_du_bruit_ne_lance_aucune_transcription():
    modele = FauxModele()
    s = dd.Session(modele)
    for m in morceaux(silence(3.0) + parole(0.2) + silence(2.0)):
        s.ajouter(m)
        s.avancer()
    s.avancer(fin=True)
    assert modele.durees == [] and s.texte() == ""


def test_morceaux_de_taille_impaire_et_petits():
    s = dd.Session(FauxModele())
    pcm = parole(1.5)
    for i in range(0, len(pcm), 4999):                                            # 4999 octets : coupe les échantillons en deux
        s.ajouter(pcm[i:i + 4999])
    assert len(s.pcm) == len(pcm) and bytes(s.pcm) == pcm


# --- la route -------------------------------------------------------------------------------

@pytest.fixture
def api(g, monkeypatch):
    modele = FauxModele()
    a = g.outils.annexes
    monkeypatch.setattr(a, "disponibles", lambda: {"embeddings": False, "transcription": True, "synthese": False})
    monkeypatch.setattr(a, "transcrire", lambda wav, mime="audio/webm": modele(wav) if mime == "audio/wav" else "?")
    monkeypatch.setattr(a, "demarrer_en_fond", lambda nom: None)
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
        yield c, modele


def test_dictee_en_direct_de_bout_en_bout(api):
    c, modele = api
    assert c.get("/api/voix").json()["dictee_direct"] is True
    with c.websocket_connect("/api/voix/dictee") as ws:
        assert ws.receive_json() == {"type": "pret", "format": "pcm16", "taux": 16000, "duree_max_s": 180}
        for m in morceaux(silence(0.3) + parole(2.0)):                            # phrase en cours : rien de stable encore
            ws.send_bytes(m)
        ev = ws.receive_json()
        assert ev["type"] == "partiel" and ev["n"] == 1 and ev["stable"] == "" and ev["provisoire"].startswith("phrase")
        for m in morceaux(silence(1.0) + parole(1.5)):
            ws.send_bytes(m)
        ws.send_text('{"type": "fin"}')
        while (ev := ws.receive_json())["type"] == "partiel":
            pass
        assert ev["type"] == "final" and ev["texte"].count("phrase") == 2 and ev["limite"] is False and ev["duree_s"] == pytest.approx(4.8, abs=0.1)
    assert modele.durees


def test_annuler_ne_renvoie_aucun_texte_et_libere_la_place(api):
    c, _ = api
    with c.websocket_connect("/api/voix/dictee") as ws:
        ws.receive_json()
        ws.send_bytes(parole(1.0))
        ws.send_text('{"type": "annuler"}')
        while (ev := ws.receive_json())["type"] == "partiel":
            pass
        assert ev == {"type": "annule"}
    for _ in range(3):                                                           # la place est rendue : trois dictées de suite
        with c.websocket_connect("/api/voix/dictee") as ws:
            assert ws.receive_json()["type"] == "pret"


def test_refus_sans_appairage_ou_depuis_un_autre_site(g, api):
    c, _ = api
    with TestClient(creer_app(g, None, {"testserver"})) as inconnu:
        with pytest.raises(WebSocketDisconnect) as e, inconnu.websocket_connect("/api/voix/dictee"):
            pass
        assert e.value.code == 4403
    with pytest.raises(WebSocketDisconnect) as e, c.websocket_connect("/api/voix/dictee", headers={"origin": "https://mechant.fr"}):
        pass
    assert e.value.code == 4403
    with c.websocket_connect("/api/voix/dictee", headers={"origin": "http://testserver"}) as ws:
        assert ws.receive_json()["type"] == "pret"


def test_dictee_indisponible_ou_occupee_dit_pourquoi(g, api, monkeypatch):
    c, _ = api
    monkeypatch.setattr(serveur, "DICTEES_MAX", 0)
    with c.websocket_connect("/api/voix/dictee") as ws:
        assert ws.receive_json()["code"] == "occupe"
    monkeypatch.setattr(serveur, "DICTEES_MAX", 2)
    monkeypatch.setattr(g.outils.annexes, "disponibles", lambda: {"embeddings": False, "transcription": False, "synthese": False})
    assert c.get("/api/voix").json()["dictee_direct"] is False
    with c.websocket_connect("/api/voix/dictee") as ws:
        assert ws.receive_json()["code"] == "indisponible"


def test_service_qui_tombe_en_route_rend_le_texte_deja_valide(g, api, monkeypatch):
    c, _ = api
    appels = []

    def panne(wav, mime="audio/wav"):
        appels.append(1)
        if len(appels) > 1:
            raise ValueError("le modèle « transcription » ne répond pas")
        return "bonjour"
    monkeypatch.setattr(g.outils.annexes, "transcrire", panne)
    with c.websocket_connect("/api/voix/dictee") as ws:
        ws.receive_json()
        for m in morceaux(parole(1.5) + silence(1.0) + parole(1.5)):
            ws.send_bytes(m)
        while (ev := ws.receive_json())["type"] == "partiel":
            pass
        assert ev["type"] == "erreur" and ev["code"] == "transcription" and "ne répond pas" in ev["message"] and ev["texte"] in ("", "bonjour")


def test_inactivite_limite_de_duree_et_morceau_trop_gros(api, monkeypatch):
    c, _ = api
    monkeypatch.setattr(dd, "INACTIF_S", 0.3)
    with c.websocket_connect("/api/voix/dictee") as ws:
        ws.receive_json()
        ev = ws.receive_json()                                                    # on n'envoie rien
        assert ev["type"] == "erreur" and ev["code"] == "inactif"
    monkeypatch.setattr(dd, "INACTIF_S", 15.0)
    monkeypatch.setattr(dd, "SESSION_MAX_S", 3.0)
    with c.websocket_connect("/api/voix/dictee") as ws:
        ws.receive_json()
        ws.send_bytes(parole(2.0))
        ws.send_bytes(parole(1.5))
        while (ev := ws.receive_json())["type"] == "partiel":
            pass
        assert ev["type"] == "final" and ev["limite"] is True
    monkeypatch.setattr(dd, "MORCEAU_MAX", 1000)
    with c.websocket_connect("/api/voix/dictee") as ws:
        ws.receive_json()
        ws.send_bytes(bytes(2000))
        assert ws.receive_json()["code"] == "morceau"
