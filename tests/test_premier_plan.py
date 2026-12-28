"""Flamou devant toi ou non : les agents à l'écran se cachent, reviennent, et un clic ramène à la conversation."""

import json
import socket
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde.llm import Annulation, Annule, ClientLLM
from guilde.web.premier_plan import VALABLE_S, PremierPlan
from guilde.web.serveur import creer_app

STATIQUE = Path("guilde/web/statique")


def test_devant_puis_reduit_puis_ferme():
    dit, h = [], [0.0]
    p = PremierPlan(dit.append, lambda: h[0])
    p.noter("a", True, "majordome")
    p.noter("a", True, "majordome")                        # rien de neuf : rien n'est redit
    assert dit == [{"type": "devant", "devant": True, "agent": "majordome"}]
    p.noter("a", False, "majordome")                       # réduit
    assert dit[-1] == {"type": "devant", "devant": False, "agent": "majordome"}
    p.noter("b", False, None)                              # un onglet oublié ne remplace pas la page devant
    p.noter("a", True, "forgeron")
    assert p.etat() == {"type": "devant", "devant": True, "agent": "forgeron"}
    h[0] = VALABLE_S + 1
    p.passer()
    assert dit[-1]["devant"] is False                      # plus de nouvelles : on ne la croit plus devant
    p.partir("a"), p.partir("b")
    assert p.etat() == {"type": "devant", "devant": False, "agent": None}


def test_le_clic_va_a_la_derniere_page_ou_attend_la_prochaine():
    dit, h = [], [0.0]
    p = PremierPlan(dit.append, lambda: h[0])
    p.ouvrir("prive:majordome")
    assert dit == []
    p.noter("a", True, None)
    assert {"type": "aller", "page": "a", "fil": "prive:majordome"} in dit
    h[0] = 5
    p.noter("b", True, None)
    p.ouvrir("prive:forgeron")
    assert dit[-1] == {"type": "aller", "page": "b", "fil": "prive:forgeron"}


def test_le_jeton_de_la_fenetre_ouvre_une_conversation_et_rien_d_autre(g, monkeypatch):
    monkeypatch.setattr("guilde.web.serveur._est_loopback", lambda pair: True)
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        jeton = (g.cfg.donnees / "overlay.jeton").read_text(encoding="utf-8").strip()
        agent, bon = g.equipe.agents()[0], {"X-Guilde": "1", "X-Guilde-Overlay": jeton}
        assert c.post("/api/bureau/ouvrir-conversation", json={"agent": agent}, headers=bon).status_code == 200
        assert c.post("/api/bureau/ouvrir-conversation", json={"agent": "../x"}, headers=bon).status_code == 404
        assert c.post("/api/bureau/ouvrir-conversation", json={"agent": agent}, headers={**bon, "X-Guilde-Overlay": "faux"}).status_code == 401
        assert c.post("/api/bureau/ouvrir-conversation", json={"agent": agent}, headers={"X-Guilde-Overlay": jeton}).status_code == 403
        assert c.post("/api/presence", json={"page": "a", "devant": True}, headers=bon).status_code == 401


@pytest.mark.parametrize("entetes", [True, False])
def test_une_lecture_est_coupee_tout_de_suite(entetes):
    """Le modèle lit un long contexte sans rien répondre, parfois pas même ses en-têtes : un message plus pressé ne l'attend pas."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    coupe = threading.Event()

    def serveur():
        c, _ = s.accept()
        recu = b""
        while b"}" not in recu:
            recu += c.recv(65536)
        if entetes:
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nTransfer-Encoding: chunked\r\n\r\n")
        c.settimeout(8)
        try:
            if c.recv(10) == b"":
                coupe.set()                                # llama-server s'arrête quand la connexion tombe
        except OSError:
            pass
        c.close()
    threading.Thread(target=serveur, daemon=True).start()
    a, debut = Annulation(), time.monotonic()
    threading.Timer(0.3, a.lever).start()
    with pytest.raises(Annule):
        ClientLLM(f"http://127.0.0.1:{s.getsockname()[1]}", delai=10).lire([1, 2], 1, a)
    assert time.monotonic() - debut < 3 and coupe.wait(2)
    s.close()


def test_l_avis_externe_a_disparu_mais_pas_la_protection():
    css, app = (STATIQUE / "app.css").read_text(encoding="utf-8"), (STATIQUE / "app.js").read_text(encoding="utf-8")
    assert "avis-externe" not in css + app and "app.dec.pourquoi_externe" in app and 'data-action="retirer-externe"' in app
    assert "nom in ENGAGEANTS and (ctx.externe or" in Path("guilde/outils.py").read_text(encoding="utf-8")
    assert '"▍"' not in css
