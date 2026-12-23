"""Mode de Qwen4 (normal avec vision / grand contexte) et vision de secours."""

import subprocess
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from guilde.navigateur import Pont
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}


class Rep:
    def __init__(self, code, d=None, texte=""):
        self.status_code, self._d, self.text = code, d or {}, texte

    def json(self):
        return self._d


def props(monkeypatch, n_ctx, vision):
    monkeypatch.setattr(httpx, "get", lambda url, **k: Rep(200, {"default_generation_settings": {"n_ctx": n_ctx},
                                                                 "modalities": {"vision": vision}}))


def test_le_mode_regle_le_plafond_de_contexte(g, monkeypatch):
    props(monkeypatch, 65536, True)
    assert g.mode.etat() == {"mode": "normal", "n_ctx": 65536, "vision": True, "bascule": None, "fichier": None, "dernier": None}
    assert g.cfg.plafond == 32000 and g.cfg.seuil_tokens == 24000
    props(monkeypatch, 131072, False)
    assert g.mode.etat(cache=0)["mode"] == "grand" and g.cfg.plafond == 64000
    monkeypatch.setattr(httpx, "get", lambda url, **k: (_ for _ in ()).throw(httpx.ConnectError("non")))
    assert g.mode.etat(cache=0)["mode"] == "inconnu" and g.cfg.plafond == 64000     # inconnu : on garde le dernier


def test_bascule_par_le_script_jamais_pendant_une_generation(g, tmp_path, monkeypatch):
    props(monkeypatch, 65536, True)
    script = tmp_path / "qwen4-mode.sh"
    script.write_text("#!/bin/sh\n")
    lances, fini = [], []
    g.mode.script = script
    g.mode._lancer = lambda cmd, **k: (lances.append(cmd), time.sleep(0.3),
                                       subprocess.CompletedProcess(cmd, 0, "mode=grand", ""))[-1]
    g.mode.sur_fin = lambda ok, mode, msg: fini.append((ok, mode))
    orch = g.orchestrateur()
    orch.chauds.add("majordome")
    g.equipe.enfiler("message", "majordome", "prive:majordome")
    g.base.x("UPDATE file SET etat='en_cours'")
    with pytest.raises(ValueError, match="en train d'écrire"):
        g.mode.basculer("grand", orch)
    assert g.mode.bascule is None and not lances
    g.base.x("UPDATE file SET etat='attente'")
    g.mode.basculer("grand", orch)
    assert g.mode.etat()["bascule"] == "grand" and orch._executables() == []      # rien ne part pendant la bascule
    with pytest.raises(ValueError, match="déjà"):
        g.mode.basculer("normal", orch)
    for _ in range(50):
        if fini:
            break
        time.sleep(0.05)
    assert fini == [(True, "grand")] and lances == [[str(script), "grand"]]
    assert g.mode.bascule is None and orch._executables() and not orch.chauds      # cache de Qwen4 vidé
    assert "grand : fait" in g.base.un("SELECT resultat FROM audit WHERE outil='mode_local'")["resultat"]
    with pytest.raises(ValueError, match="mode inconnu"):
        g.mode.basculer("turbo", orch)


def test_route_et_etat_pour_l_interface(g, monkeypatch, tmp_path):
    props(monkeypatch, 131072, False)
    g.mode.script = tmp_path / "absent.sh"
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
        assert c.get("/api/etat").json()["mode"]["mode"] == "grand"
        r = c.post("/api/ia/mode", json={"mode": "normal"}, headers=H)
        assert r.status_code == 409 and "introuvable" in r.json()["detail"]


def test_vision_par_qwen4_puis_secours_en_grand_contexte(tmp_path, monkeypatch):
    class B:
        def lire_etat(self, k, d=None):
            return d
    (tmp_path / "navigateur.yaml").write_text('vision: {url: "http://127.0.0.1:8091", modele: "qwen4"}\n'
                                             'vision_secours: {url: "http://127.0.0.1:8092", modele: "vision"}\n')
    envois = []
    grand = {"oui": False}

    def post(url, json=None, **k):
        envois.append((url, json["model"], json["max_tokens"], json["chat_template_kwargs"]))
        if "8091" in url and grand["oui"]:
            return Rep(500, texte='{"error":{"message":"image input is not supported"}}')
        return Rep(200, {"choices": [{"message": {"content": f"vu par {json['model']}"}}]})
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(httpx, "get", lambda url, **k: Rep(200))
    pont = Pont(tmp_path, B())
    assert pont.decrire("data:image/jpeg;base64,xx", "décris") == "vu par qwen4"
    assert envois[0] == ("http://127.0.0.1:8091/v1/chat/completions", "qwen4", 200, {"enable_thinking": False})
    grand["oui"] = True
    assert pont.decrire("data:image/jpeg;base64,xx", "décris") == "vu par vision"
    assert [e[1] for e in envois[1:]] == ["qwen4", "vision"]
