"""Flux en direct de l'écran du PC : PipeWire/ScreenCast silencieux, fallback capture, auth et arrêt immédiat."""

import io
import os
import queue
import stat
import sys
import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from guilde.web import ecran as ecran_mod
from guilde.web import serveur as serveur_mod
from guilde.web.acces import Acces
from guilde.web.ecran import FRONTIERE_GST, FluxEcran, SourcePipeWire, lire_trames_multipart
from guilde.web.serveur import creer_app

try:
    from jeepney import FileDescriptor, MessageType               # D-Bus : Linux seulement
except ImportError:
    MessageType = None
sans_dbus = pytest.mark.skipif(MessageType is None, reason="jeepney (D-Bus Linux) absent")


def _faux_png(largeur: int = 800, hauteur: int = 600, couleur: tuple[int, int, int] = (30, 120, 210)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (largeur, hauteur), couleur).save(buf, format="PNG")
    return buf.getvalue()


def _faux_jpeg(largeur: int = 1280, hauteur: int = 720, couleur: tuple[int, int, int] = (40, 140, 220)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (largeur, hauteur), couleur).save(buf, format="JPEG", quality=75)
    return buf.getvalue()


def _paquet_multipart(jpg: bytes, frontiere: bytes = FRONTIERE_GST) -> bytes:
    return (
        b"--" + frontiere + b"\r\n"
        b"Content-Type: image/jpeg\r\n"
        b"Content-Length: " + str(len(jpg)).encode() + b"\r\n\r\n"
        + jpg + b"\r\n"
    )


def _appairer(c: TestClient, g) -> None:
    r = c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers={"X-Guilde": "1"})
    assert r.status_code == 200


def _extraire_trames_mjpeg(brut: bytes) -> list[bytes]:
    trames: list[bytes] = []
    for morceau in brut.split(b"--image\r\n")[1:]:
        entete, sep, reste = morceau.partition(b"\r\n\r\n")
        if not sep:
            continue
        longueur = None
        for ligne in entete.split(b"\r\n"):
            if ligne.lower().startswith(b"content-length:"):
                longueur = int(ligne.split(b":", 1)[1].strip())
        if longueur is not None and len(reste) >= longueur:
            trames.append(reste[:longueur])
    return trames


class _FauxBusScreenCast:
    """Simule jeepney + org.freedesktop.portal.ScreenCast (CreateSession, SelectSources, Start, OpenPipeWireRemote, Close)."""

    def __init__(self, *, code_start: int = 0, nouveau_jeton: str = "jeton-gnome-1", node_id: int = 42):
        self.unique_name = ":1.99"
        self.code_start = code_start
        self.nouveau_jeton = nouveau_jeton
        self.node_id = node_id
        self.appels: list[tuple[str, str, tuple]] = []
        self.select_options: list[dict] = []
        self.sessions_fermees: list[str] = []
        self.fermee = False
        self._filtre_q: queue.Queue | None = None
        self._pipes_ouverts: list[int] = []

    @contextmanager
    def filter(self, regle):
        q: queue.Queue = queue.Queue()
        self._filtre_q = q
        try:
            yield q
        finally:
            self._filtre_q = None

    def send_and_get_reply(self, msg, timeout=10):
        header = msg.header.fields
        iface = header.get(2, "")
        methode = header.get(3, "")
        corps = msg.body
        self.appels.append((iface, methode, corps))

        if methode == "AddMatch":
            return SimpleNamespace(header=SimpleNamespace(message_type=MessageType.method_return), body=(), fds=[])

        if iface == "org.freedesktop.portal.Session" and methode == "Close":
            self.sessions_fermees.append(header.get(1, ""))
            return SimpleNamespace(header=SimpleNamespace(message_type=MessageType.method_return), body=(), fds=[])

        if methode == "CreateSession":
            assert self._filtre_q is not None
            self._filtre_q.put(
                SimpleNamespace(body=(0, {"session_handle": ("s", "/org/freedesktop/portal/desktop/session/1_99/s1")}))
            )
            return SimpleNamespace(body=("/req/1",), fds=[])

        if methode == "SelectSources":
            opts = corps[1]
            self.select_options.append({k: v[1] for k, v in opts.items()})
            assert self._filtre_q is not None
            self._filtre_q.put(SimpleNamespace(body=(0, {})))
            return SimpleNamespace(body=("/req/2",), fds=[])

        if methode == "Start":
            assert self._filtre_q is not None
            if self.code_start != 0:
                self._filtre_q.put(SimpleNamespace(body=(self.code_start, {})))
            else:
                res = {"streams": ("a(ua{sv})", [(self.node_id, {"size": ("(ii)", (1280, 720))})])}
                if self.nouveau_jeton:
                    res["restore_token"] = ("s", self.nouveau_jeton)
                self._filtre_q.put(SimpleNamespace(body=(0, res)))
            return SimpleNamespace(body=("/req/3",), fds=[])

        if methode == "OpenPipeWireRemote":
            r_fd, w_fd = os.pipe()
            os.close(w_fd)
            self._pipes_ouverts.append(r_fd)
            return SimpleNamespace(body=(FileDescriptor(r_fd),))      # comme jeepney : dans le corps, sans attribut fds

        raise AssertionError(f"Appel D-Bus inattendu : {iface}.{methode}")

    def recv_until_filtered(self, q, timeout=10):
        try:
            return q.get(timeout=timeout)
        except queue.Empty:
            raise TimeoutError("délai dépassé") from None

    def close(self):
        self.fermee = True


class _FauxProcessusGst:
    """Faux sous-processus gst-launch-1.0 qui pousse des trames multipartmux sur un vrai pipe."""

    def __init__(self, trames: list[bytes], intervalle: float = 0.02):
        r_fd, w_fd = os.pipe()
        self.stdout = os.fdopen(r_fd, "rb", buffering=0)
        self._w = os.fdopen(w_fd, "wb", buffering=0)
        self._stop = threading.Event()
        self.arrete = False
        self.pid = -1
        self._thread = threading.Thread(target=self._produire, args=(trames, intervalle), daemon=True)
        self._thread.start()

    def _produire(self, trames: list[bytes], intervalle: float):
        idx = 0
        try:
            while not self._stop.is_set():
                paquet = _paquet_multipart(trames[idx % len(trames)])
                idx += 1
                self._w.write(paquet)
                if self._stop.wait(intervalle):
                    break
        except (OSError, ValueError):
            pass
        finally:
            try:
                self._w.close()
            except OSError:
                pass

    def kill(self):
        self.arrete = True
        self._stop.set()
        try:
            self._w.close()
        except OSError:
            pass

    def wait(self, timeout=None):
        self._thread.join(timeout=timeout)
        return 0


class _FabriquePipeWire:
    """Enregistre toutes les sessions D-Bus et processus GStreamer ouverts / fermés."""

    def __init__(self, *, code_start: int = 0, nouveau_jeton: str = "jeton-gnome-1", trames: list[bytes] | None = None):
        self.code_start = code_start
        self.nouveau_jeton = nouveau_jeton
        self.trames = trames or [
            _faux_jpeg(1280, 720, (200, 40, 40)),
            _faux_jpeg(1280, 720, (40, 200, 40)),
            _faux_jpeg(1280, 720, (40, 40, 200)),
        ]
        self.bus_ouverts: list[_FauxBusScreenCast] = []
        self.procs_lances: list[_FauxProcessusGst] = []
        self.commandes: list[list[str]] = []

    def ouvrir_bus(self) -> _FauxBusScreenCast:
        b = _FauxBusScreenCast(code_start=self.code_start, nouveau_jeton=self.nouveau_jeton)
        self.bus_ouverts.append(b)
        return b

    def lancer_gst(self, cmd: list[str], pw_fd: int) -> _FauxProcessusGst:
        self.commandes.append(cmd)
        p = _FauxProcessusGst(self.trames)
        self.procs_lances.append(p)
        return p

    @property
    def procs_vivants(self) -> int:
        return sum(1 for p in self.procs_lances if not p.arrete)

    @property
    def bus_ouverts_actifs(self) -> int:
        return sum(1 for b in self.bus_ouverts if not b.fermee)


def test_parseur_multipartmux():
    j1 = _faux_jpeg(320, 240, (220, 20, 20))
    j2 = _faux_jpeg(320, 240, (20, 220, 20))
    # Préfixe CRLF + 2 trames complètes + 1 trame tronquée ignorée proprement.
    brut = b"\r\n" + _paquet_multipart(j1) + _paquet_multipart(j2) + b"--flamouframe\r\nContent-Length: 500\r\n\r\nabc"
    sortie = list(lire_trames_multipart(io.BytesIO(brut)))
    assert sortie == [j1, j2]


def test_direct_ecran_exige_auth(g):
    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as c:
        assert c.get("/api/direct/ecran/image").status_code == 401
        assert c.get("/api/direct/ecran/flux").status_code == 401


def test_direct_ecran_sans_affichage_linux(g, monkeypatch):
    if sys.platform == "win32":
        return
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as c:
        _appairer(c, g)
        d = c.get("/api/direct").json()
        assert d["ecran"]["disponible"] is False
        assert d["ecran"]["erreur"]
        assert d["ecran"]["mode"] in ("pipewire", "capture")


def _capture_par_bureau(monkeypatch):
    """Mode « capture » par Bureau.capturer(), même sous Windows (sans la capture JPEG directe, testée plus bas)."""
    monkeypatch.setattr(ecran_mod, "_pipewire_disponible", lambda: False)
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(serveur_mod, "FluxEcran", lambda *a, capturer_jpeg=None, **k: ecran_mod.FluxEcran(*a, **k))


def test_direct_ecran_capture_disponibilite_et_image_avec_cache(g, monkeypatch):
    _capture_par_bureau(monkeypatch)
    appels = {"n": 0}
    png = _faux_png(800, 600)

    def faux_capturer():
        appels["n"] += 1
        return png

    monkeypatch.setattr(g.outils.bureau, "capturer", faux_capturer)
    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as c:
        _appairer(c, g)

        d = c.get("/api/direct").json()
        assert d["ecran"] == {"disponible": True, "erreur": None, "mode": "capture", "fps_conseille": 1}

        r1 = c.get("/api/direct/ecran/image?largeur=400")
        assert r1.status_code == 200
        assert r1.headers["content-type"].startswith("image/jpeg")
        assert r1.headers["cache-control"] == "no-store"

        img = Image.open(io.BytesIO(r1.content))
        assert img.format == "JPEG"
        assert img.size == (400, 300)

        # Deuxième appel rapide : mutualisé par le cache court, capturer() n'est pas rappelé.
        r2 = c.get("/api/direct/ecran/image?largeur=400")
        assert r2.status_code == 200
        assert r2.content == r1.content
        assert appels["n"] == 1


def test_direct_ecran_capture_ne_agrandit_pas_image_petite(g, monkeypatch):
    _capture_par_bureau(monkeypatch)
    monkeypatch.setattr(g.outils.bureau, "capturer", lambda: _faux_png(320, 200))
    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as c:
        _appairer(c, g)
        r = c.get("/api/direct/ecran/image?largeur=1000")
        assert r.status_code == 200
        img = Image.open(io.BytesIO(r.content))
        assert img.size == (320, 200)


def test_direct_ecran_capture_flux_mjpeg(g, monkeypatch):
    _capture_par_bureau(monkeypatch)
    couleurs = [(200, 40, 40), (40, 200, 40), (40, 40, 200)]
    index = {"i": 0}

    def faux_capturer():
        c = couleurs[index["i"] % len(couleurs)]
        index["i"] += 1
        return _faux_png(800, 600, c)

    monkeypatch.setattr(g.outils.bureau, "capturer", faux_capturer)
    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as c:
        _appairer(c, g)
        tampon = bytearray()
        trames: list[bytes] = []
        with c.stream("GET", "/api/direct/ecran/flux?largeur=400&fps=3") as r:
            assert r.status_code == 200
            assert "multipart/x-mixed-replace" in r.headers["content-type"]
            assert r.headers["cache-control"] == "no-store"
            assert r.headers["x-accel-buffering"] == "no"
            debut = time.monotonic()
            for morceau in r.iter_bytes():
                tampon.extend(morceau)
                trames = _extraire_trames_mjpeg(bytes(tampon))
                if len(trames) >= 2 or time.monotonic() - debut > 5:
                    break
        assert len(trames) >= 2
        for t in trames[:2]:
            img = Image.open(io.BytesIO(t))
            assert img.format == "JPEG"
            assert img.size == (400, 300)


def test_direct_ecran_capture_erreur_503_et_disponibilite(g, monkeypatch):
    _capture_par_bureau(monkeypatch)
    raison = "capture refusée par GNOME"

    def echec():
        raise ValueError(raison)

    monkeypatch.setattr(g.outils.bureau, "capturer", echec)
    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as c:
        _appairer(c, g)

        r_img = c.get("/api/direct/ecran/image")
        assert r_img.status_code == 503
        assert raison in r_img.json()["detail"]

        r_flux = c.get("/api/direct/ecran/flux")
        assert r_flux.status_code == 503
        assert raison in r_flux.json()["detail"]

        d = c.get("/api/direct").json()
        assert d["ecran"] == {"disponible": False, "erreur": raison, "mode": "capture", "fps_conseille": 1}

        monkeypatch.setattr(g.outils.bureau, "capturer", lambda: _faux_png(400, 300))
        assert c.get("/api/direct/ecran/image").status_code == 200
        assert c.get("/api/direct").json()["ecran"] == {"disponible": True, "erreur": None, "mode": "capture", "fps_conseille": 1}


@sans_dbus
def test_pipewire_screencast_jeton_0600_et_arret_immediat_sur_image(g, monkeypatch):
    monkeypatch.setattr(ecran_mod, "_pipewire_disponible", lambda: True)
    monkeypatch.setattr(ecran_mod, "arreter_processus", lambda p: p.kill())
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    fab = _FabriquePipeWire(nouveau_jeton="jeton-gnome-secret")
    monkeypatch.setattr(
        ecran_mod,
        "SourcePipeWire",
        lambda donnees=None: SourcePipeWire(
            donnees, ouvrir_bus=fab.ouvrir_bus, lancer_gst=fab.lancer_gst, delai_premiere_trame=3.0
        ),
    )

    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as c:
        _appairer(c, g)

        # GET /api/direct est non bloquant et ne déclenche jamais le portail ScreenCast.
        d = c.get("/api/direct").json()
        assert d["ecran"] == {"disponible": True, "erreur": None, "mode": "pipewire", "fps_conseille": 10}
        assert len(fab.bus_ouverts) == 0

        # Premier /image : ouvre la session, sauve le restore_token en 0600, puis referme IMMÉDIATEMENT.
        r1 = c.get("/api/direct/ecran/image?largeur=640")
        assert r1.status_code == 200
        assert r1.headers["cache-control"] == "no-store"
        img = Image.open(io.BytesIO(r1.content))
        assert img.format == "JPEG"
        assert img.size == (640, 360)

        fichier_jeton = g.cfg.donnees / ecran_mod.FICHIER_JETON
        assert fichier_jeton.read_text(encoding="utf-8") == "jeton-gnome-secret"
        assert stat.S_IMODE(fichier_jeton.stat().st_mode) == 0o600

        # Options SelectSources conformes au contrat (MONITOR, non multiple, curseur inclus, persistance 2).
        opts1 = fab.bus_ouverts[0].select_options[0]
        assert opts1["types"] == 1
        assert opts1["multiple"] is False
        assert opts1["cursor_mode"] == 2
        assert opts1["persist_mode"] == 2
        assert "restore_token" not in opts1

        # Arrêt immédiat après /image isolé : 0 processus GStreamer vivant, session et bus fermés.
        assert fab.procs_vivants == 0
        assert fab.bus_ouverts_actifs == 0
        assert len(fab.bus_ouverts[0].sessions_fermees) == 1

        # Deuxième /image : réutilise automatiquement le restore_token sauvegardé, puis referme encore immédiatement.
        r2 = c.get("/api/direct/ecran/image?largeur=640")
        assert r2.status_code == 200
        opts2 = fab.bus_ouverts[1].select_options[0]
        assert opts2["restore_token"] == "jeton-gnome-secret"
        assert fab.procs_vivants == 0
        assert fab.bus_ouverts_actifs == 0


@sans_dbus
def test_pipewire_annulation_503_efface_jeton_et_sans_fallback_capture(g, monkeypatch):
    monkeypatch.setattr(ecran_mod, "_pipewire_disponible", lambda: True)
    monkeypatch.setattr(ecran_mod, "arreter_processus", lambda p: p.kill())
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")

    # Ancien jeton présent avant le refus.
    fichier_jeton = g.cfg.donnees / ecran_mod.FICHIER_JETON
    fichier_jeton.write_text("vieux-jeton", encoding="utf-8")

    # Bureau.capturer() ne doit JAMAIS être appelé en mode PipeWire (zéro flash / bruit d'obturateur).
    def interdit():
        raise AssertionError("Bureau.capturer ne doit jamais être appelé en mode PipeWire")

    monkeypatch.setattr(g.outils.bureau, "capturer", interdit)

    fab = _FabriquePipeWire(code_start=1)
    monkeypatch.setattr(
        ecran_mod,
        "SourcePipeWire",
        lambda donnees=None: SourcePipeWire(
            donnees, ouvrir_bus=fab.ouvrir_bus, lancer_gst=fab.lancer_gst, delai_premiere_trame=2.0
        ),
    )

    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as c:
        _appairer(c, g)

        r_img = c.get("/api/direct/ecran/image")
        assert r_img.status_code == 503
        assert "GNOME" in r_img.json()["detail"]
        assert not fichier_jeton.exists()

        r_flux = c.get("/api/direct/ecran/flux")
        assert r_flux.status_code == 503

        assert len(fab.procs_lances) == 0
        assert fab.bus_ouverts_actifs == 0
        assert all(len(b.sessions_fermees) == 1 for b in fab.bus_ouverts)


@sans_dbus
def test_pipewire_fanout_multi_clients_et_arret_immediat_deconnexion(g, monkeypatch):
    monkeypatch.setattr(ecran_mod, "_pipewire_disponible", lambda: True)
    monkeypatch.setattr(ecran_mod, "arreter_processus", lambda p: p.kill())
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")

    fab = _FabriquePipeWire()
    sources: list[SourcePipeWire] = []

    def creer_src(donnees=None):
        s = SourcePipeWire(donnees, ouvrir_bus=fab.ouvrir_bus, lancer_gst=fab.lancer_gst, delai_premiere_trame=3.0)
        sources.append(s)
        return s

    monkeypatch.setattr(ecran_mod, "SourcePipeWire", creer_src)

    # 1. Vérification directe du fan-out : 2 clients simultanés partagent 1 seule session et 1 seul GStreamer.
    flux = FluxEcran(None, donnees=g.cfg.donnees, source_pipewire=creer_src(g.cfg.donnees))
    src = sources[0]
    c1, img1 = flux.ouvrir_flux(largeur=640)
    c2, img2 = flux.ouvrir_flux(largeur=800)
    assert Image.open(io.BytesIO(img1)).size == (640, 360)
    assert Image.open(io.BytesIO(img2)).size == (800, 450)
    assert src.clients_actifs == 2
    assert len(fab.procs_lances) == 1
    assert len(fab.bus_ouverts) == 1

    # Un appel /image pendant que les clients /flux sont actifs réutilise la session sans la fermer.
    img3 = flux.image(largeur=480)
    assert Image.open(io.BytesIO(img3)).size == (480, 270)
    assert src.clients_actifs == 2
    assert len(fab.procs_lances) == 1

    # Déconnexion du 1er client : la session reste ouverte pour le 2e.
    c1.fermer()
    assert src.clients_actifs == 1
    assert fab.procs_vivants == 1
    assert fab.bus_ouverts_actifs == 1

    # Déconnexion du dernier client : arrêt IMMÉDIAT de GStreamer et de la session D-Bus.
    c2.fermer()
    assert src.clients_actifs == 0
    assert src.active is False
    assert fab.procs_vivants == 0
    assert fab.bus_ouverts_actifs == 0
    assert len(fab.bus_ouverts[0].sessions_fermees) == 1

    # 2. Vérification HTTP bout-en-bout sur /api/direct/ecran/flux (fps=10 et rétrocompatibilité fps=1).
    fab_http = _FabriquePipeWire()
    sources_http: list[SourcePipeWire] = []

    def creer_src_http(donnees=None):
        s = SourcePipeWire(donnees, ouvrir_bus=fab_http.ouvrir_bus, lancer_gst=fab_http.lancer_gst, delai_premiere_trame=3.0)
        sources_http.append(s)
        return s

    monkeypatch.setattr(ecran_mod, "SourcePipeWire", creer_src_http)
    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as c:
        _appairer(c, g)
        for fps_param in ("10", "1"):
            tampon = bytearray()
            trames: list[bytes] = []
            with c.stream("GET", f"/api/direct/ecran/flux?largeur=500&fps={fps_param}") as r:
                assert r.status_code == 200
                assert "multipart/x-mixed-replace" in r.headers["content-type"]
                assert r.headers["cache-control"] == "no-store"
                assert r.headers["x-accel-buffering"] == "no"
                debut = time.monotonic()
                for morceau in r.iter_bytes():
                    tampon.extend(morceau)
                    trames = _extraire_trames_mjpeg(bytes(tampon))
                    if len(trames) >= (2 if fps_param == "10" else 1) or time.monotonic() - debut > 5:
                        break
            assert len(trames) >= (2 if fps_param == "10" else 1)
            assert Image.open(io.BytesIO(trames[0])).size[0] == 500
            # Dès la fermeture du stream HTTP : 0 processus GStreamer, 0 session D-Bus ouverte.
            assert fab_http.procs_vivants == 0
            assert fab_http.bus_ouverts_actifs == 0
            assert sources_http[0].clients_actifs == 0
            assert sources_http[0].active is False


# --- capture JPEG directe (Windows) : 5 ips, sans détour PNG ---

class _FausseRequete:
    def __init__(self, coupe_apres: int):
        self.n, self.coupe = 0, coupe_apres

    async def is_disconnected(self):
        self.n += 1
        return self.n > self.coupe


def _flux_direct(monkeypatch, appels):
    monkeypatch.setattr(ecran_mod, "_pipewire_disponible", lambda: False)
    monkeypatch.setattr(ecran_mod, "_affichage_present", lambda: True)

    def png():
        raise AssertionError("le chemin direct ne doit jamais passer par capturer() PNG")

    def jpeg(largeur):
        appels.append(largeur)
        return _faux_jpeg(largeur, 300)

    return FluxEcran(png, capturer_jpeg=jpeg)


def test_fps_conseille_selon_le_mode(monkeypatch):
    monkeypatch.setattr(ecran_mod, "_affichage_present", lambda: True)
    monkeypatch.setattr(ecran_mod, "_pipewire_disponible", lambda: False)
    assert FluxEcran(_faux_png).disponibilite()["fps_conseille"] == 1
    assert FluxEcran(None, capturer_jpeg=lambda l: b"x").disponibilite() == {
        "disponible": True, "erreur": None, "mode": "capture", "fps_conseille": 5}
    monkeypatch.setattr(ecran_mod, "_pipewire_disponible", lambda: True)
    assert FluxEcran(None, capturer_jpeg=lambda l: b"x").disponibilite()["fps_conseille"] == 10


def test_capture_directe_bornee_et_cache_court(monkeypatch):
    appels = []
    f = _flux_direct(monkeypatch, appels)
    f.image(5000)
    f.image(10)
    assert appels == [ecran_mod.LARGEUR_MAX, ecran_mod.LARGEUR_MIN]
    assert ecran_mod.LARGEUR_MIN == 300 and ecran_mod.LARGEUR_MAX == 1600
    f.image(800); f.image(800)                     # deux appareils au même instant : une seule capture
    assert appels.count(800) == 1
    time.sleep(ecran_mod.DELAI_CACHE_DIRECT + 0.02)  # tick suivant à 5 ips (200 ms) : trame neuve
    f.image(800)
    assert appels.count(800) == 2


def test_flux_direct_5_ips_et_arret_a_la_deconnexion(monkeypatch):
    import asyncio
    appels = []
    f = _flux_direct(monkeypatch, appels)

    async def lire():
        return [t async for t in f.flux(_FausseRequete(coupe_apres=12), largeur=640, fps=5)]

    t0 = time.monotonic()
    trames = asyncio.run(lire())
    assert trames and len(appels) == len(trames) >= 2   # chaque tick = une vraie capture neuve
    n = len(appels)
    time.sleep(0.3)
    assert len(appels) == n                          # plus rien ne capture après la déconnexion
    assert time.monotonic() - t0 < 3


def test_bureau_windows_capturer_jpeg_sans_agrandir(monkeypatch):
    import importlib
    import PIL.ImageGrab
    try:
        bw = importlib.import_module("guilde.bureau_windows")
    except Exception:  # noqa: BLE001
        import pytest
        pytest.skip("guilde.bureau_windows non importable ici")
    grand = Image.new("RGB", (2560, 1440), (10, 20, 30))
    monkeypatch.setattr(PIL.ImageGrab, "grab", lambda all_screens=False: grand, raising=False)
    im = Image.open(io.BytesIO(bw.capturer_jpeg(1000)))
    assert im.format == "JPEG" and im.size == (1000, 562)
    petit = Image.new("RGBA", (640, 480))
    monkeypatch.setattr(PIL.ImageGrab, "grab", lambda all_screens=False: petit, raising=False)
    im = Image.open(io.BytesIO(bw.capturer_jpeg(1000)))
    assert im.format == "JPEG" and im.size == (640, 480)


@sans_dbus
def test_accord_donne_pendant_l_arret(tmp_path):
    """L'accord de GNOME arrive alors que Flamou s'arrête : aucune capture ne doit lui survivre."""
    fab = _FabriquePipeWire()
    lances = []
    s = SourcePipeWire(tmp_path, ouvrir_bus=fab.ouvrir_bus, lancer_gst=lambda *a: lances.append(a))
    s.terminer()
    with pytest.raises(ValueError, match="interrompu"):
        s.acquerir()
    assert not lances and all(b.fermee and b.sessions_fermees for b in fab.bus_ouverts) and fab.bus_ouverts
