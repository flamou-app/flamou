"""Étape 3 : le transport HTTP vers l'appli compagnon Android (Tailscale), avec un vrai serveur local sur 127.0.0.1."""
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from guilde.fiches import charger_agent
from guilde.outils import ContexteTour
from guilde.telephone import REPRISE_MAIN, Telephone, TransportADB, TransportAppli
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

from test_telephone_pilotage import CONNEXION, REGLAGES, sans_attente  # noqa: F401

H = {"X-Guilde": "1"}
FIL = "prive:majordome"
JETON = "jeton-test-appli-32-caracteres-xyz"


def _png_test() -> bytes:
    PIL = pytest.importorskip("PIL.Image")
    buf = io.BytesIO()
    PIL.new("RGB", (1080, 2400), (24, 32, 48)).save(buf, format="PNG")
    return buf.getvalue()


class FauxTelephoneHTTP:
    """Simule ServeurLocal.kt sur 127.0.0.1:0 avec authentification Bearer."""

    def __init__(self, jeton: str = JETON):
        self.jeton = jeton
        self.xml = REGLAGES
        self.interrompu = False
        self.actions: list[dict] = []
        self.secrets: list[dict] = []
        self.sessions: list[dict] = []
        self.png = b""
        faux = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _envoyer(self, code: int, corps: bytes, ct: str = "application/json; charset=utf-8"):
                self.send_response(code)
                self.send_header("Content-Type", ct)
                self.send_header("Content-Length", str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)

            def _auth(self) -> bool:
                if self.headers.get("Authorization") != f"Bearer {faux.jeton}":
                    self._envoyer(401, b'{"erreur":"non autorise"}')
                    return False
                return True

            def _lire_json(self) -> dict:
                n = int(self.headers.get("Content-Length") or 0)
                return json.loads(self.rfile.read(n).decode("utf-8")) if n else {}

            def do_GET(self):
                if not self._auth():
                    return
                if self.path == "/etat":
                    self._envoyer(200, json.dumps({
                        "ok": True, "verrouille": False, "paquet": "com.android.settings",
                        "session": bool(faux.sessions and faux.sessions[-1].get("active")),
                        "interrompu": faux.interrompu, "batterie": 84,
                    }).encode())
                elif self.path == "/arbre":
                    if faux.interrompu:
                        self._envoyer(200, b'{"interrompu":true}')
                    else:
                        self._envoyer(200, faux.xml.encode("utf-8"), "application/xml; charset=utf-8")
                elif self.path == "/capture":
                    if faux.interrompu:
                        self._envoyer(409, b'{"interrompu":true}')
                    else:
                        self._envoyer(200, faux.png or _png_test(), "image/png")
                else:
                    self._envoyer(404, b'{"erreur":"inconnu"}')

            def do_POST(self):
                if not self._auth():
                    return
                d = self._lire_json()
                if self.path == "/session":
                    faux.sessions.append(d)
                    if d.get("active"):
                        faux.interrompu = False
                    self._envoyer(200, b'{"ok":true}')
                elif self.path == "/action":
                    if faux.interrompu:
                        self._envoyer(200, b'{"ok":false,"interrompu":true}')
                        return
                    faux.actions.append(d)
                    self._envoyer(200, b'{"ok":true}')
                elif self.path == "/secret":
                    if faux.interrompu:
                        self._envoyer(200, b'{"ok":false,"interrompu":true}')
                        return
                    faux.secrets.append(d)
                    self._envoyer(200, b'{"ok":true}')
                else:
                    self._envoyer(404, b'{"erreur":"inconnu"}')

        self._srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._srv.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self._th = threading.Thread(target=self._srv.serve_forever, daemon=True)
        self._th.start()

    def fermer(self):
        self._srv.shutdown()
        self._srv.server_close()


@pytest.fixture
def appli_http():
    f = FauxTelephoneHTTP()
    yield f
    f.fermer()


def outil(g, _outil, fil=FIL, **args):
    ctx = ContexteTour(agent=charger_agent(g.cfg.donnees, "majordome"), tour=None, fil=g.fils.obtenir(fil), portees=[])
    return json.loads(g.outils.executer(_outil, json.dumps(args, ensure_ascii=False), ctx))


def signaux(g, type_):
    return [json.loads(r["donnees"]) for r in g.base.tous("SELECT donnees FROM signaux WHERE type=? ORDER BY id", (type_,))]


def test_refus_ip_hors_tailscale_et_loopback():
    # Mode wifi (défaut) : refuse IP publiques, link-local, DNS et schémas non HTTP
    for mauvaise in ("http://8.8.8.8:8765", "http://169.254.1.10:8765", "http://exemple.com:8765",
                     "ftp://100.64.0.1:8765"):
        with pytest.raises(ValueError, match="refusée|invalide"):
            TransportAppli(mauvaise, JETON)
    # Mode tailscale : refuse aussi les IP Wi-Fi locales RFC 1918
    ip_172 = ".".join(("172", "16", "0", "9"))
    for locale in ("http://192.168.1.20:8765", "http://10.0.0.5:8765", f"http://{ip_172}:8765"):
        TransportAppli(locale, JETON, reseau="wifi")
        with pytest.raises(ValueError, match="refusée|invalide"):
            TransportAppli(locale, JETON, reseau="tailscale")
    # Tailscale IPv4, IPv6 et loopback passent dans les deux modes
    t = TransportAppli("http://100.64.0.9:8765", JETON, reseau="tailscale")
    assert JETON not in repr(t)
    TransportAppli("http://[fd7a:115c:a1e0::1]:8765", JETON, reseau="tailscale")
    TransportAppli("http://127.0.0.1:8765", JETON, reseau="tailscale")


def test_refus_sans_bon_jeton(appli_http):
    t = TransportAppli(appli_http.url, "mauvais-jeton")
    with pytest.raises(OSError, match="jeton refusé"):
        t.etat()
    with pytest.raises(OSError, match="jeton refusé"):
        t.arbre()


def test_bascule_automatique_appli_vs_adb(g, appli_http):
    t_adb = Telephone(g.cfg.donnees, base=g.base)
    assert isinstance(t_adb.transport, TransportADB)
    (g.cfg.donnees / "telephone.yaml").write_text(
        f"appli:\n  hote: 127.0.0.1\n  port: {appli_http.port}\n  jeton: {JETON}\n", encoding="utf-8")
    t_app = Telephone(g.cfg.donnees, base=g.base)
    assert isinstance(t_app.transport, TransportAppli)
    assert t_app.transport.etat()["ok"] is True


def test_arbre_unicode_accents_emoji_et_session(g, appli_http):
    (g.cfg.donnees / "telephone.yaml").write_text(
        f"appli:\n  url: {appli_http.url}\n  jeton: {JETON}\n", encoding="utf-8")
    g.outils.telephone = Telephone(g.cfg.donnees, base=g.base)
    # Ouvrir la session notifie POST /session active=True
    g.outils.telephone.session.ouvrir("majordome", FIL, "chercher un café")
    assert appli_http.sessions[-1] == {"active": True, "agent": "majordome", "objectif": "chercher un café"}
    from guilde.permissions import regler_famille
    regler_famille(g, "majordome", "telephone", True)
    r = outil(g, "telephone_lire")
    assert "Paramètres" in r["elements"]
    # Écriture avec accents et emoji (refusée sur ADB, permise sur l'appli !)
    texte = "Café crème à l'été ☕"
    r = outil(g, "telephone_agir", action="ecrire", ref=2, texte=texte)
    assert r["ok"] is True
    assert any(a.get("type") == "ecrire" and a.get("texte") == texte for a in appli_http.actions)
    # Fermer la session notifie POST /session active=False
    g.outils.telephone.session.fermer("arret", "stop")
    assert appli_http.sessions[-1]["active"] is False


def test_capture_png_et_telephone_voir(g, appli_http, monkeypatch):
    appli_http.png = _png_test()
    g.outils.telephone = Telephone(g.cfg.donnees, TransportAppli(appli_http.url, JETON), base=g.base)
    g.outils.telephone.session.ouvrir("majordome", FIL, "voir l'écran")
    from guilde.permissions import regler_famille
    regler_famille(g, "majordome", "telephone", True)
    vu = []
    monkeypatch.setattr(g.outils.navigateur, "_peut_voir", lambda *_: None)
    monkeypatch.setattr(g.outils.navigateur, "decrire", lambda b64, p: (vu.append(len(b64)), "écran bleu nuit")[1])
    r = outil(g, "telephone_voir")
    assert "écran bleu nuit" in r["description"] and vu
    assert outil(g, "telephone_voir") == {"inchange": True}


def test_arret_au_toucher_ferme_la_session(g, appli_http):
    g.outils.telephone = Telephone(g.cfg.donnees, TransportAppli(appli_http.url, JETON), base=g.base)
    from guilde.permissions import regler_famille
    regler_famille(g, "majordome", "telephone", True)
    g.outils.telephone.session.ouvrir("majordome", FIL, "régler")
    outil(g, "telephone_lire")
    # L'utilisateur touche l'écran du téléphone : l'appli signale interrompu=True
    appli_http.interrompu = True
    r = outil(g, "telephone_agir", action="retour")
    assert REPRISE_MAIN in r["erreur"]
    assert g.outils.telephone.session.active("majordome", FIL) is None
    sig = signaux(g, "telephone_session")[-1]
    assert sig["etat"] == "arret" and sig["raison"] == "utilisateur"
    assert appli_http.sessions[-1]["active"] is False


def test_secret_via_appli_jamais_garde(g, appli_http):
    g.outils.telephone = Telephone(g.cfg.donnees, TransportAppli(appli_http.url, JETON), base=g.base)
    from guilde.permissions import regler_famille
    regler_famille(g, "majordome", "telephone", True)
    g.outils.telephone.session.ouvrir("majordome", FIL, "se connecter")
    appli_http.xml = CONNEXION
    outil(g, "telephone_lire")
    r = outil(g, "telephone_agir", action="ecrire", ref=2, texte="x")
    n = int(r["en_attente_validation"][2:])
    with TestClient(creer_app(g, None, {"testserver"}), client=("127.0.0.1", 40000)) as c:
        code = Acces(g.base).creer_code("téléphone")
        assert c.post("/api/appairer", json={"code": code, "nom": "téléphone"}, headers=H).status_code == 200
        rep = c.post(f"/api/validations/{n}", json={"decision": "confirmer", "secret": "M0t-De-P@sse!"}, headers=H)
        assert rep.status_code == 200
    assert appli_http.secrets and appli_http.secrets[-1]["texte"] == "M0t-De-P@sse!"
    assert g.outils.telephone.secret is None
    tout = "\n".join(g.base.cx.iterdump())
    assert "M0t-De-P@sse!" not in tout
    assert JETON not in tout
