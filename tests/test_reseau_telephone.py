"""Un téléphone se connecte sans rien configurer : le QR code ne montre jamais l'adresse interne du PC."""
import asyncio
import socket
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from guilde.web import reseau as r
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}
WIFI, DEHORS = "192.168.1.20", "8.8.4.4"
TEL, VOISIN, TS = (".".join(x) for x in (("192", "168", "1", "55"), ("192", "168", "1", "99"), ("100", "70", "1", "2")))


@pytest.fixture
def reseau(g, monkeypatch):
    x = r.Reseau(g.reglages, 8600)
    monkeypatch.setattr(r.ta, "ip_locale_pc", lambda: WIFI)
    monkeypatch.setattr(r, "_source_vers", lambda c: "")
    x.ecoutees.add(WIFI)
    return x


@pytest.fixture
def pc(g, reseau):
    app = creer_app(g, None, {"testserver"}, reseau=reseau)
    with TestClient(app) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("PC"), "nom": "PC"}, headers=H)
        yield c


def tel(pc, ip=TEL):
    return TestClient(pc.app, client=(ip, 51000), base_url=f"http://{WIFI}:8600")


def test_le_telephone_du_wifi_entre_apres_le_qr_code(pc):
    t = tel(pc)
    assert t.get("/appairer").status_code == 403                    # rien n'est ouvert avant la demande
    d = pc.post("/api/appairages", json={"nom": "tel"}, headers=H).json()
    assert d["mode"] == "wifi" and d["url"] == f"http://{WIFI}:8600/appairer#{d['code']}" and "127.0.0.1" not in d["url"]
    assert t.get("/appairer").status_code == 200 and t.get("/api/etat").status_code == 401       # ouvert, mais pas appairé
    assert t.post("/api/appairer", json={"code": d["code"], "nom": "tel"}, headers={**H, "Origin": f"http://{WIFI}:8600"}).status_code == 200
    assert t.get("/api/etat").status_code == 200
    # fermé depuis le PC : le téléphone n'entre plus, même avec son cookie
    assert pc.post("/api/acces-telephone", json={"reseau": "wifi", "ouvert": False}, headers=H).json()["wifi"]["ouvert"] is False
    assert t.get("/api/etat").status_code == 403


def test_ni_internet_ni_un_nom_de_site(pc):
    pc.post("/api/appairages", json={}, headers=H)
    assert tel(pc, DEHORS).get("/").status_code == 403
    for hote in ("attaquant.example:8600", f"{VOISIN}:8600"):
        assert tel(pc).get("/", headers={"Host": hote}).status_code == 421


def test_sans_reseau_on_dit_ce_qui_manque(pc, reseau, monkeypatch):
    d = pc.post("/api/appairages", json={"reseau": "tailscale"}, headers=H).json()
    assert (d["raison"], d["url"], d["code"]) == ("absent", "", "")
    monkeypatch.setattr(r.ta, "ip_locale_pc", lambda: None)
    reseau.adresses(relire=True)
    assert pc.post("/api/appairages", json={}, headers=H).json()["raison"] == "absent"


def test_tailscale_doit_etre_confirme(pc, reseau, monkeypatch):
    monkeypatch.setattr(r, "_source_vers", lambda c: TS)
    monkeypatch.setattr(r.ta, "ip_tailscale_pc", lambda: None)          # adresse 100.64.x d'un fournisseur d'accès
    assert reseau.adresses(relire=True)["tailscale"] == ""
    monkeypatch.setattr(r.ta, "ip_tailscale_pc", lambda: TS)
    assert reseau.adresses(relire=True)["tailscale"] == TS
    reseau.ecoutees.add(TS)
    assert pc.post("/api/appairages", json={"reseau": "tailscale"}, headers=H).json()["url"].startswith(f"http://{TS}:8600/")


def test_rien_n_ecoute_le_wifi_sans_demande(pc, reseau):
    """Sous Windows, écouter le réseau ouvre l'invite du pare-feu : pas avant que l'utilisateur connecte un téléphone."""
    assert reseau.voulues() == {}
    pc.post("/api/telephone/appairage/demarrer", json={}, headers=H)       # appli Android : prêté, pas ouvert
    assert reseau.voulues() == {"wifi": WIFI} and reseau.ouverts() == set()
    assert tel(pc).get("/appairer").status_code == 403
    reseau._wifi_jusqu_a = 0
    pc.post("/api/appairages", json={}, headers=H)
    assert reseau.voulues() == {"wifi": WIFI} and reseau.ouverts() == {"wifi"}


def test_adresse_configuree_gardee(g):
    x = r.Reseau(g.reglages, 8600, ts_ip=TS, url_fixe="https://pc.exemple.ts.net:8600")
    assert x.url("tailscale") == "https://pc.exemple.ts.net:8600" and x.ouverts() == {"tailscale"}


def test_l_ecoute_suit_l_adresse_du_pc(g, monkeypatch):
    """Flamou ouvert avant le Wi-Fi : l'adresse arrive plus tard, le téléphone entre sans redémarrage."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    adresse = [""]
    monkeypatch.setattr(r.ta, "ip_locale_pc", lambda: adresse[0])
    monkeypatch.setattr(r, "_source_vers", lambda c: "")
    x = r.Reseau(g.reglages, port)
    x.ouvrir("wifi")

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    class Principal:
        started, should_exit = True, False
    p, boucle = Principal(), threading.Thread(target=lambda: asyncio.run(r.ecouter(app, x, p, {})))
    boucle.start()
    try:
        time.sleep(0.3)
        assert not x.ecoutees
        adresse[0] = "127.0.0.2"
        x.adresses(relire=True)
        assert x.attendre("wifi") and httpx.get(f"http://127.0.0.2:{port}/", trust_env=False).text == "ok"
        x.ouvrir("wifi", False)                          # refermé : plus rien n'écoute
        fin = time.monotonic() + 4
        while x.ecoutees and time.monotonic() < fin:
            time.sleep(0.05)
        assert not x.ecoutees
    finally:
        p.should_exit = True
        boucle.join(8)
    assert not boucle.is_alive()
