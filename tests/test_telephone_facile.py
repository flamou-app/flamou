"""Étape 4 : installation facile, Wi-Fi local par défaut, appairage QR/code 6 car, diagnostics et événements."""
import errno
import json
import os
import stat
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from guilde import telephone_appairage as ta
from guilde.telephone import Telephone, TransportAppli, _verifier_url_appli
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}
JETON = "jeton-test-facile-32-caracteres-abc"


class FauxTelephoneServeur:
    def __init__(self, jeton: str = JETON, *, accessibilite: bool = True, statut_etat: int = 200, modele: str = "Android Test"):
        self.jeton = jeton
        self.accessibilite = accessibilite
        self.statut_etat = statut_etat
        self.modele = modele
        self.sessions: list[dict] = []
        faux = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _envoyer(self, code: int, corps: dict):
                raw = json.dumps(corps, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _auth(self) -> bool:
                if self.headers.get("Authorization") != f"Bearer {faux.jeton}":
                    self._envoyer(401, {"erreur": "non autorise"})
                    return False
                return True

            def do_GET(self):
                if not self._auth():
                    return
                if self.path == "/etat":
                    if faux.statut_etat != 200:
                        self._envoyer(faux.statut_etat, {"ok": False, "accessibilite_active": False, "erreur": "service inactif"})
                    else:
                        self._envoyer(200, {
                            "ok": True,
                            "accessibilite_active": faux.accessibilite,
                            "modele": faux.modele,
                            "verrouille": False,
                            "paquet": "fr.flamou.telephone",
                            "session": bool(faux.sessions and faux.sessions[-1].get("active")),
                            "interrompu": False,
                            "batterie": 92,
                        })
                else:
                    self._envoyer(404, {"erreur": "inconnu"})

            def do_POST(self):
                if not self._auth():
                    return
                n = int(self.headers.get("Content-Length") or 0)
                d = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
                if self.path == "/session":
                    faux.sessions.append(d)
                    self._envoyer(200, {"ok": True})
                else:
                    self._envoyer(404, {"erreur": "inconnu"})

        self._srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._srv.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self._th = threading.Thread(target=self._srv.serve_forever, daemon=True)
        self._th.start()

    def fermer(self):
        self._srv.shutdown()
        self._srv.server_close()


@pytest.fixture
def faux_tel():
    f = FauxTelephoneServeur()
    yield f
    f.fermer()


def _client_appaire(g):
    app = creer_app(g, None, {"testserver", "127.0.0.1", "127.0.0.1:8600"})
    c = TestClient(app, client=("127.0.0.1", 40000))
    code = Acces(g.base).creer_code("pc-test")
    assert c.post("/api/appairer", json={"code": code, "nom": "pc-test"}, headers=H).status_code == 200
    return app, c


def _signaux(g, type_):
    return [json.loads(r["donnees"]) for r in g.base.tous("SELECT donnees FROM signaux WHERE type=? ORDER BY id", (type_,))]


def test_validation_ip_wifi_vs_tailscale():
    # Wi-Fi local par défaut : RFC 1918 + Tailscale + loopback
    for ok in ("http://192.168.1.20:8765", "http://10.0.0.5:8765", f"http://{'.'.join(('172', '16', '4', '5'))}:8765",
               "http://100.64.0.9:8765", "http://[fd7a:115c:a1e0::1]:8765", "http://127.0.0.1:8765"):
        assert _verifier_url_appli(ok, reseau="wifi") == ok
    # Toujours refusé en mode wifi : publiques, link-local, DNS, mauvais schéma
    for ko in ("http://1.1.1.1:8765", "http://169.254.10.20:8765", "http://telephone.local:8765", "ws://192.168.1.20:8765"):
        with pytest.raises(ValueError):
            _verifier_url_appli(ko, reseau="wifi")
    # Mode tailscale : refuse les RFC 1918
    for ko_ts in ("http://192.168.1.20:8765", "http://10.0.0.5:8765", f"http://{'.'.join(('172', '20', '1', '2'))}:8765"):
        with pytest.raises(ValueError):
            _verifier_url_appli(ko_ts, reseau="tailscale")


def test_flux_appairage_complet_qr_et_code_6_car(g, faux_tel, monkeypatch, tmp_path):
    monkeypatch.setattr(ta, "ip_locale_pc", lambda: "192.168.1.20")
    apk = tmp_path / "flamou-telephone.apk"
    apk.write_bytes(b"PK\x03\x04faux-apk")
    monkeypatch.setenv("GUILDE_TELEPHONE_APK", str(apk))

    app, c = _client_appaire(g)
    with c:
        # 1. État initial : non connecté
        r0 = c.get("/api/telephone/etat")
        assert r0.status_code == 200
        assert r0.json() == {"connecte": False, "modele": "", "reseau": "wifi", "session_active": False}

        # 2. Démarrer appairage
        r1 = c.post("/api/telephone/appairage/demarrer", json={}, headers=H)
        assert r1.status_code == 200
        d1 = r1.json()
        assert set(d1.keys()) == {"url_apk", "qr_install_svg", "qr_appairage_svg", "code_manuel", "expire_a"}
        assert d1["url_apk"] == "http://192.168.1.20:8600/api/telephone/apk"
        assert "<svg" in d1["qr_install_svg"] and "<svg" in d1["qr_appairage_svg"]
        assert len(d1["code_manuel"]) == 6
        assert all(ch in ta.ALPHABET_CODE for ch in d1["code_manuel"])

        # 3. Téléchargement APK depuis un téléphone sur le Wi-Fi local (sans cookie !)
        c_tel = TestClient(app, client=(".".join(("192", "168", "1", "55")), 51000))
        r_apk = c_tel.get("/api/telephone/apk", headers={"host": "192.168.1.20:8600"})
        assert r_apk.status_code == 200
        assert r_apk.content == b"PK\x03\x04faux-apk"
        # Mais les autres routes restent strictement interdites depuis le LAN
        assert c_tel.get("/api/telephone/etat", headers={"host": "192.168.1.20:8600"}).status_code == 403

        # 4. Confirmation par le téléphone (sans cookie, avec code 6 caractères)
        r_ok = c_tel.post(
            "/api/telephone/appairage/confirmer",
            json={
                "code": d1["code_manuel"].lower(),
                "url_telephone": faux_tel.url,
                "jeton_telephone": JETON,
                "modele": "Pixel Test",
                "reseau": "wifi",
            },
            headers={"host": "192.168.1.20:8600", **H},
        )
        assert r_ok.status_code == 200
        assert r_ok.json() == {"ok": True}

        # 5. Le code est à usage unique (rejeu refusé)
        r_rejeu = c_tel.post(
            "/api/telephone/appairage/confirmer",
            json={"code": d1["code_manuel"], "url_telephone": faux_tel.url, "jeton_telephone": JETON},
            headers={"host": "192.168.1.20:8600", **H},
        )
        assert r_rejeu.status_code == 400

        # 6. Vérifie telephone.yaml (droits 600) et état public (jamais le jeton !)
        cfg_path = g.cfg.donnees / "telephone.yaml"
        assert cfg_path.exists()
        if os.name == "posix":
            assert stat.S_IMODE(cfg_path.stat().st_mode) == 0o600
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        assert cfg["appli"]["url"] == faux_tel.url and cfg["appli"]["jeton"] == JETON

        r_etat = c.get("/api/telephone/etat")
        assert r_etat.status_code == 200
        etat = r_etat.json()
        assert etat["connecte"] is True and etat["modele"] == "Pixel Test" and etat["reseau"] == "wifi"
        assert JETON not in json.dumps(etat)

        # 7. Événement temps réel telephone.etat émis sans jeton
        sigs = _signaux(g, "telephone.etat")
        assert sigs and sigs[-1]["connecte"] is True and JETON not in json.dumps(sigs)


def test_appairage_expiration_et_anti_bruteforce(g, faux_tel):
    app, c = _client_appaire(g)
    maintenant = [1000.0]
    app.state.appairage_telephone.horloge = lambda: maintenant[0]
    with c:
        d = c.post("/api/telephone/appairage/demarrer", json={}, headers=H).json()
        # Expiration après 5 minutes
        maintenant[0] += 301.0
        r_exp = c.post(
            "/api/telephone/appairage/confirmer",
            json={"code": d["code_manuel"], "url_telephone": faux_tel.url, "jeton_telephone": JETON},
            headers=H,
        )
        assert r_exp.status_code == 400 and "expiré" in r_exp.json()["erreur"]

        # Anti-bruteforce : 5 mauvais essais invalident la session
        d2 = c.post("/api/telephone/appairage/demarrer", json={}, headers=H).json()
        for _ in range(5):
            r_bad = c.post(
                "/api/telephone/appairage/confirmer",
                json={"code": "ZZZZZZ", "url_telephone": faux_tel.url, "jeton_telephone": JETON},
                headers=H,
            )
            assert r_bad.status_code == 400
        # Même le bon code est maintenant refusé
        r_bloque = c.post(
            "/api/telephone/appairage/confirmer",
            json={"code": d2["code_manuel"], "url_telephone": faux_tel.url, "jeton_telephone": JETON},
            headers=H,
        )
        assert r_bloque.status_code == 400


def test_apk_404_si_absent(g, monkeypatch):
    monkeypatch.setattr(ta, "trouver_apk", lambda donnees=None: None)
    app, c = _client_appaire(g)
    with c:
        assert c.get("/api/telephone/apk").status_code == 404
        d = c.post("/api/telephone/appairage/demarrer", json={}, headers=H).json()
        assert d["url_apk"] == "" and d["qr_install_svg"] == ""       # pas de lien mort


def test_diagnostics_tester_tous_les_codes(g, monkeypatch):
    app, c = _client_appaire(g)
    tel = g.outils.telephone
    with c:
        # 1. Non associé → hors_ligne
        r = c.post("/api/telephone/tester", headers=H).json()
        assert r["ok"] is False and r["erreur_code"] == "hors_ligne"

        # 2. OK avec vrai serveur
        f_ok = FauxTelephoneServeur(modele="Modele X")
        try:
            tel.enregistrer_appli(f_ok.url, JETON, modele="", reseau="wifi")
            r_ok = c.post("/api/telephone/tester", headers=H).json()
            assert r_ok["ok"] is True and isinstance(r_ok["latence_ms"], int)
            assert tel.modele_config() == "Modele X"
        finally:
            f_ok.fermer()

        # 3. accessibilite_off (accessibilite_active=False et HTTP 503)
        f_acc = FauxTelephoneServeur(accessibilite=False)
        try:
            tel.enregistrer_appli(f_acc.url, JETON, reseau="wifi")
            r_acc = c.post("/api/telephone/tester", headers=H).json()
            assert r_acc["ok"] is False and r_acc["erreur_code"] == "accessibilite_off"
        finally:
            f_acc.fermer()

        f_503 = FauxTelephoneServeur(statut_etat=503)
        try:
            tel.enregistrer_appli(f_503.url, JETON, reseau="wifi")
            r_503 = c.post("/api/telephone/tester", headers=H).json()
            assert r_503["ok"] is False and r_503["erreur_code"] == "accessibilite_off"
        finally:
            f_503.fermer()

        # 4. pare_feu (timeout)
        class _ClientTimeout:
            def __init__(self, *a, **k): pass
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def get(self, *a, **k): raise httpx.ReadTimeout("timeout")

        monkeypatch.setattr(ta.httpx, "Client", _ClientTimeout)
        r_pf = c.post("/api/telephone/tester", headers=H).json()
        assert r_pf["ok"] is False and r_pf["erreur_code"] == "pare_feu" and r_pf["conseil_fr"]

        # 5. wifi_different (EHOSTUNREACH)
        class _ClientWifiDiff:
            def __init__(self, *a, **k): pass
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def get(self, *a, **k):
                e = OSError(errno.EHOSTUNREACH, "No route to host")
                raise httpx.ConnectError("no route") from e

        monkeypatch.setattr(ta.httpx, "Client", _ClientWifiDiff)
        r_wd = c.post("/api/telephone/tester", headers=H).json()
        assert r_wd["ok"] is False and r_wd["erreur_code"] == "wifi_different"

        # 6. hors_ligne (ECONNREFUSED)
        class _ClientRefused:
            def __init__(self, *a, **k): pass
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def get(self, *a, **k):
                e = OSError(errno.ECONNREFUSED, "Connection refused")
                raise httpx.ConnectError("refused") from e

        monkeypatch.setattr(ta.httpx, "Client", _ClientRefused)
        r_hl = c.post("/api/telephone/tester", headers=H).json()
        assert r_hl["ok"] is False and r_hl["erreur_code"] == "hors_ligne"


def test_arreter_tailscale_et_dissocier(g, faux_tel, monkeypatch):
    monkeypatch.setattr(ta, "ip_tailscale_pc", lambda: "100.64.0.9")
    app, c = _client_appaire(g)
    tel = g.outils.telephone
    tel.enregistrer_appli(faux_tel.url, JETON, modele="Tel Test", reseau="wifi")
    with c:
        # Ouvrir session puis /arreter
        tel.session.ouvrir("majordome", "prive:majordome", "essai")
        assert c.get("/api/telephone/etat").json()["session_active"] is True
        r_arr = c.post("/api/telephone/arreter", headers=H)
        assert r_arr.status_code == 200 and r_arr.json() == {"ok": True, "arrete": True}
        assert faux_tel.sessions[-1]["active"] is False
        assert c.get("/api/telephone/etat").json()["session_active"] is False

        # /tailscale : lecture et bascule
        r_ts0 = c.post("/api/telephone/tailscale", json={}, headers=H).json()
        assert r_ts0["actif"] is False and r_ts0["tailscale_detecte"] is True and r_ts0["ip_tailscale"] == "100.64.0.9"
        r_ts1 = c.post("/api/telephone/tailscale", json={"actif": True}, headers=H).json()
        assert r_ts1["actif"] is True and r_ts1["reseau"] == "tailscale"
        assert c.get("/api/telephone/etat").json()["reseau"] == "tailscale"
        r_ts2 = c.post("/api/telephone/tailscale", json={"actif": False}, headers=H).json()
        assert r_ts2["actif"] is False and r_ts2["reseau"] == "wifi"

        # /dissocier
        tel.session.ouvrir("majordome", "prive:majordome", "essai2")
        r_dis = c.post("/api/telephone/dissocier", headers=H).json()
        assert r_dis == {"ok": True, "dissocie": True}
        etat = c.get("/api/telephone/etat").json()
        assert etat["connecte"] is False and etat["session_active"] is False
        sigs = _signaux(g, "telephone.etat")
        assert sigs[-1]["connecte"] is False
