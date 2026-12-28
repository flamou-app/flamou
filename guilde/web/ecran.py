"""Flux en direct de l'écran du PC (image JPEG et flux MJPEG) pour PC et téléphone.

Sous Linux avec session graphique et GStreamer (pipewiresrc), passe par le portail
org.freedesktop.portal.ScreenCast et PipeWire : flux vidéo fluide, silencieux et sans flash,
ouvert uniquement tant qu'au moins un client regarde et fermé immédiatement dès la déconnexion
du dernier client. Sous Windows ou sans GStreamer, utilise Bureau.capturer().
"""

from __future__ import annotations

import asyncio
import functools
import io
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path

from PIL import Image

from ..systeme import arreter as arreter_processus
from ..systeme import courir, demarrer, remplacer

LARGEUR_MIN = 300
LARGEUR_MAX = 1600
FPS_MIN = 0.5
FPS_MAX = 15.0
FPS_DEFAUT = 10.0
QUALITE_JPEG = 72
DELAI_CACHE = 0.7
DELAI_CACHE_DIRECT = 0.08     # capture JPEG directe (Windows) : une vraie trame neuve à chaque tick de 5 ips
FRONTIERE_GST = b"flamouframe"
DELAI_PORTAIL_START = 45.0
DELAI_PREMIERE_TRAME = 10.0
FICHIER_JETON = "ecran-screencast-jeton"
TAILLE_TRAME_MAX = 20_000_000

_PORTAIL_BUS = "org.freedesktop.portal.Desktop"
_PORTAIL_CHEMIN = "/org/freedesktop/portal/desktop"
_PORTAIL_SCREENCAST = "org.freedesktop.portal.ScreenCast"
_PORTAIL_SESSION = "org.freedesktop.portal.Session"
_PORTAIL_REQUETE = "org.freedesktop.portal.Request"


def _affichage_present() -> bool:
    if sys.platform == "win32":
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


@functools.lru_cache(maxsize=1)
def _gstreamer_pipewire_present() -> bool:
    if not shutil.which("gst-launch-1.0") or not shutil.which("gst-inspect-1.0"):
        return False
    try:
        import jeepney  # noqa: F401
    except ImportError:
        return False
    try:
        r = courir(
            ["gst-inspect-1.0", "--exists", "pipewiresrc"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _pipewire_disponible() -> bool:
    """Vérification locale et non bloquante (ne sollicite jamais le portail D-Bus)."""
    if not sys.platform.startswith("linux"):
        return False
    return _gstreamer_pipewire_present()


def _trame_mjpeg(jpg: bytes) -> bytes:
    return (
        b"--image\r\nContent-Type: image/jpeg\r\nContent-Length: "
        + str(len(jpg)).encode()
        + b"\r\n\r\n"
        + jpg
        + b"\r\n"
    )


def _lire_exact(flux, longueur: int) -> bytes | None:
    morceaux = bytearray()
    while len(morceaux) < longueur:
        bout = flux.read(longueur - len(morceaux))
        if not bout:
            return None
        morceaux.extend(bout)
    return bytes(morceaux)


def lire_trames_multipart(flux, frontiere: bytes = FRONTIERE_GST) -> Iterator[bytes]:
    """Extrait les trames JPEG successives émises par multipartmux."""
    marqueur = b"--" + frontiere
    while True:
        try:
            ligne = flux.readline()
        except (OSError, ValueError):
            return
        if not ligne:
            return
        if marqueur not in ligne:
            continue
        longueur: int | None = None
        while True:
            try:
                entete = flux.readline()
            except (OSError, ValueError):
                return
            if not entete:
                return
            if entete in (b"\r\n", b"\n"):
                break
            if entete.lower().startswith(b"content-length:"):
                try:
                    longueur = int(entete.split(b":", 1)[1].strip())
                except ValueError:
                    longueur = None
        if longueur is None or longueur <= 0 or longueur > TAILLE_TRAME_MAX:
            continue
        try:
            trame = _lire_exact(flux, longueur)
        except (OSError, ValueError):
            return
        if trame is None:
            return
        yield trame


def _redimensionner_jpeg(brut: bytes, largeur: int) -> bytes:
    """Convertit ou réduit une image en JPEG de largeur px au plus (sans agrandir)."""
    try:
        img = Image.open(io.BytesIO(brut))
        if img.width <= largeur and img.format == "JPEG":
            return brut
        img.load()
        if img.width > largeur:
            hauteur = max(1, round(img.height * (largeur / img.width)))
            img = img.resize((largeur, hauteur), Image.Resampling.BILINEAR)
        out = io.BytesIO()
        img.convert("RGB").save(out, format="JPEG", quality=QUALITE_JPEG)
        return out.getvalue()
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"image d'écran illisible : {e}") from None


def _commande_gstreamer(pw_fd: int, node_id: int, largeur: int | None = 1280, fps: int = 10, qualite: int = 75) -> list[str]:
    """largeur None : la taille de l'écran (« Montre-moi » lit de petits textes)."""
    return [
        "gst-launch-1.0", "-q",
        "pipewiresrc", f"fd={pw_fd}", f"path={node_id}", "do-timestamp=true", "keepalive-time=1000",
        "!", "videorate",
        "!", f"video/x-raw,framerate={fps}/1",
        *(("!", "videoscale", "!", f"video/x-raw,width={largeur}") if largeur else ()),
        "!", "videoconvert",
        "!", "jpegenc", f"quality={qualite}",
        "!", "multipartmux", f"boundary={FRONTIERE_GST.decode()}",
        "!", "fdsink", "fd=1",
    ]


class _ClientFlux:
    """Jeton de client actif, fermable de manière idempotente."""

    def __init__(self, on_fermer: Callable[[], None] | None = None):
        self._on_fermer = on_fermer
        self._verrou = threading.Lock()
        self._ferme = False

    def fermer(self) -> None:
        with self._verrou:
            if self._ferme:
                return
            self._ferme = True
        if self._on_fermer is not None:
            self._on_fermer()


_CLIENT_VIDE = _ClientFlux()


_ACCORD = threading.Lock()       # l'accord gardé ne sert qu'une fois, GNOME en rend un autre : deux ouvertures à la fois le perdraient


class SourcePipeWire:
    """Session ScreenCast D-Bus + pipeline GStreamer partagé, fermé dès 0 client actif."""

    def __init__(
        self,
        donnees: Path | None = None,
        *,
        ouvrir_bus: Callable[[], object] | None = None,
        lancer_gst: Callable[[list[str], int], object] | None = None,
        delai_start: float = DELAI_PORTAIL_START,
        delai_premiere_trame: float = DELAI_PREMIERE_TRAME,
        curseur: bool = True,
        **image,
    ):
        self._curseur, self._reglage_image = curseur, image          # image : largeur, fps, qualite
        self._fichier_jeton = Path(donnees) / FICHIER_JETON if donnees is not None else None
        self._ouvrir_bus = ouvrir_bus
        self._lancer_gst = lancer_gst
        self._delai_start = float(delai_start)
        self._delai_premiere_trame = float(delai_premiere_trame)

        self._fini = False
        self._verrou = threading.Lock()
        self._cond = threading.Condition()
        self._clients: int = 0
        self._conn = None
        self._session: str | None = None
        self._proc = None
        self._lecteur: threading.Thread | None = None
        self._trame: bytes | None = None
        self._seq: int = 0
        self._cache_largeurs: dict[int, bytes] = {}
        self._mort: bool = False
        self._erreur: str | None = None

    @property
    def active(self) -> bool:
        with self._verrou:
            return self._clients > 0 and self._proc is not None and not self._mort

    @property
    def clients_actifs(self) -> int:
        with self._verrou:
            return self._clients

    @property
    def seq_courant(self) -> int:
        with self._cond:
            return self._seq

    # --- persistance du restore_token (mode 0600) ---
    def _lire_jeton(self) -> str | None:
        if self._fichier_jeton is None:
            return None
        try:
            texte = self._fichier_jeton.read_text(encoding="utf-8").strip()
            return texte or None
        except OSError:
            return None

    def _sauver_jeton(self, jeton: str) -> None:
        if self._fichier_jeton is None or not jeton:
            return
        try:
            self._fichier_jeton.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._fichier_jeton.with_name(f".{self._fichier_jeton.name}.{secrets.token_hex(4)}.tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                os.write(fd, jeton.encode("utf-8"))
            finally:
                os.close(fd)
            os.chmod(tmp, 0o600)
            remplacer(tmp, self._fichier_jeton)
        except OSError:
            pass

    def _effacer_jeton(self) -> None:
        if self._fichier_jeton is None:
            return
        try:
            self._fichier_jeton.unlink(missing_ok=True)
        except OSError:
            pass

    # --- protocole D-Bus org.freedesktop.portal.ScreenCast ---
    @staticmethod
    def _requete_portail(conn, methode: str, signature: str, args: tuple, options: dict, timeout: float) -> tuple[int, dict]:
        from jeepney import DBusAddress, MatchRule, new_method_call
        from jeepney.bus_messages import message_bus
        from jeepney.io.blocking import Proxy

        jeton = "flamou" + secrets.token_hex(4)
        chemin = f"/org/freedesktop/portal/desktop/request/{conn.unique_name[1:].replace('.', '_')}/{jeton}"
        regle = MatchRule(type="signal", interface=_PORTAIL_REQUETE, member="Response", path=chemin)
        Proxy(message_bus, conn).AddMatch(regle)
        adresse = DBusAddress(_PORTAIL_CHEMIN, bus_name=_PORTAIL_BUS, interface=_PORTAIL_SCREENCAST)
        with conn.filter(regle) as q:
            conn.send_and_get_reply(
                new_method_call(adresse, methode, signature, (*args, {"handle_token": ("s", jeton), **options})),
                timeout=10,
            )
            code, res = conn.recv_until_filtered(q, timeout=timeout).body
        return int(code), {k: v[1] for k, v in res.items()}

    def _ouvrir_session_portail(self) -> tuple[object, str, int, int]:
        from jeepney import DBusAddress, new_method_call
        from jeepney.io.blocking import open_dbus_connection

        if self._ouvrir_bus is not None:
            conn = self._ouvrir_bus()
        else:
            conn = open_dbus_connection(bus="SESSION", enable_fds=True)

        session: str | None = None
        pw_fd: int | None = None
        try:
            if self._ouvrir_bus is None:
                # Le nom que GNOME montre dans sa demande, d'après flamou.desktop. Sans fiche, ou sur un vieux portail, il refuse : on continue.
                registre = DBusAddress(_PORTAIL_CHEMIN, bus_name=_PORTAIL_BUS, interface="org.freedesktop.host.portal.Registry")
                conn.send_and_get_reply(new_method_call(registre, "Register", "sa{sv}", ("flamou", {})), timeout=10)
            code, s = self._requete_portail(
                conn,
                "CreateSession",
                "a{sv}",
                (),
                {"session_handle_token": ("s", "flamou" + secrets.token_hex(4))},
                timeout=10,
            )
            if code != 0 or not s.get("session_handle"):
                raise ValueError("impossible d'ouvrir une session ScreenCast")
            session = str(s["session_handle"])

            options_sources: dict[str, tuple[str, object]] = {
                "types": ("u", 1),          # MONITOR
                "multiple": ("b", False),
                "cursor_mode": ("u", 2 if self._curseur else 1),    # EMBEDDED ou HIDDEN
                "persist_mode": ("u", 2),   # mémoriser jusqu'à révocation
            }
            jeton_sauve = self._lire_jeton()
            if jeton_sauve:
                options_sources["restore_token"] = ("s", jeton_sauve)

            code, _ = self._requete_portail(
                conn, "SelectSources", "oa{sv}", (session,), options_sources, timeout=10
            )
            if code != 0:
                raise ValueError("sélection de l'écran refusée par le portail")

            try:
                code, r = self._requete_portail(
                    conn, "Start", "osa{sv}", (session, ""), {}, timeout=self._delai_start
                )
            except TimeoutError:
                raise ValueError(
                    "GNOME attend l'autorisation de partage d'écran sur le PC (délai dépassé)"
                ) from None

            if code != 0:
                self._effacer_jeton()
                raise ValueError("partage d'écran annulé ou refusé dans GNOME")

            nouveau_jeton = r.get("restore_token")
            if isinstance(nouveau_jeton, str) and nouveau_jeton:
                self._sauver_jeton(nouveau_jeton)

            flux = r.get("streams") or []
            if not flux:
                raise ValueError("aucun écran sélectionné dans GNOME")
            node_id = int(flux[0][0])

            adresse = DBusAddress(_PORTAIL_CHEMIN, bus_name=_PORTAIL_BUS, interface=_PORTAIL_SCREENCAST)
            reponse = conn.send_and_get_reply(
                new_method_call(adresse, "OpenPipeWireRemote", "oa{sv}", (session, {})),
                timeout=10,
            )
            # jeepney rend le descripteur dans le corps du message, pas à part.
            fds = [x for x in reponse.body if hasattr(x, "to_raw_fd")] or getattr(reponse, "fds", None) or []
            if not fds:
                raise ValueError("descripteur PipeWire absent de la réponse du portail")
            fd_obj = fds[0]
            pw_fd = fd_obj.to_raw_fd() if hasattr(fd_obj, "to_raw_fd") else int(fd_obj)
            return conn, session, node_id, pw_fd
        except Exception as e:
            if pw_fd is not None:
                try:
                    os.close(pw_fd)
                except OSError:
                    pass
            self._fermer_dbus(conn, session)
            if isinstance(e, ValueError):
                raise
            raise ValueError(f"portail ScreenCast indisponible : {e}") from None

    @staticmethod
    def _fermer_dbus(conn, session: str | None) -> None:
        if conn is None:
            return
        if session:
            try:
                from jeepney import DBusAddress, new_method_call

                a_sess = DBusAddress(session, bus_name=_PORTAIL_BUS, interface=_PORTAIL_SESSION)
                conn.send_and_get_reply(new_method_call(a_sess, "Close"), timeout=2)
            except Exception:  # noqa: BLE001
                pass
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass

    # --- cycle de vie du pipeline ---
    def _demarrer_verrouille(self) -> None:
        with _ACCORD:
            conn, session, node_id, pw_fd = self._ouvrir_session_portail()
        if self._fini:                            # accord donné pendant que Flamou s'arrête : la capture lui survivrait
            os.close(pw_fd)
            self._fermer_dbus(conn, session)
            raise ValueError("partage d'écran interrompu")
        cmd = _commande_gstreamer(pw_fd, node_id, **self._reglage_image)
        try:
            if self._lancer_gst is not None:
                proc = self._lancer_gst(cmd, pw_fd)
            else:
                proc = demarrer(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    pass_fds=(pw_fd,),
                    start_new_session=True,
                )
        except Exception as e:  # noqa: BLE001
            try:
                os.close(pw_fd)
            except OSError:
                pass
            self._fermer_dbus(conn, session)
            raise ValueError(f"démarrage de GStreamer impossible : {e}") from None

        # Le processus enfant a hérité du descripteur : on ferme notre copie côté parent.
        try:
            os.close(pw_fd)
        except OSError:
            pass

        with self._cond:
            self._trame = None
            self._seq = 0
            self._cache_largeurs = {}
            self._mort = False
            self._erreur = None

        self._conn = conn
        self._session = session
        self._proc = proc
        self._lecteur = threading.Thread(
            target=self._boucle_lecture,
            args=(proc,),
            name="flamou-ecran-pipewire",
            daemon=True,
        )
        self._lecteur.start()

    def _fermer_verrouille(self) -> None:
        proc, self._proc = self._proc, None
        conn, self._conn = self._conn, None
        session, self._session = self._session, None
        lecteur, self._lecteur = self._lecteur, None

        if proc is not None:
            try:
                arreter_processus(proc)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
            if getattr(proc, "stdout", None) is not None:
                try:
                    proc.stdout.close()
                except Exception:  # noqa: BLE001
                    pass
            try:
                proc.wait(timeout=2)
            except Exception:  # noqa: BLE001
                pass

        self._fermer_dbus(conn, session)

        with self._cond:
            self._trame = None
            self._cache_largeurs = {}
            self._mort = True
            self._cond.notify_all()

        if lecteur is not None and lecteur is not threading.current_thread():
            lecteur.join(timeout=1.0)

    def _boucle_lecture(self, proc) -> None:
        stdout = getattr(proc, "stdout", None)
        if stdout is not None:
            for trame in lire_trames_multipart(stdout, FRONTIERE_GST):
                with self._cond:
                    if proc is not self._proc:
                        return
                    self._trame = trame
                    self._seq += 1
                    self._cache_largeurs = {}
                    self._cond.notify_all()
        with self._cond:
            if proc is self._proc:
                self._mort = True
                if self._erreur is None:
                    self._erreur = "partage d'écran interrompu"
                self._cond.notify_all()

    def acquerir(self) -> _ClientFlux:
        with self._verrou:
            if self._clients > 0 and self._proc is not None and not self._mort:
                self._clients += 1
                return _ClientFlux(self.relacher)
            if self._proc is not None or self._conn is not None:
                self._fermer_verrouille()
            self._demarrer_verrouille()
            self._clients = 1
            return _ClientFlux(self.relacher)

    def relacher(self) -> None:
        with self._verrou:
            if self._clients > 0:
                self._clients -= 1
            if self._clients == 0:
                self._fermer_verrouille()

    def arreter(self) -> None:
        with self._verrou:
            self._clients = 0
            self._fermer_verrouille()

    def terminer(self) -> None:
        """Flamou s'arrête : plus aucune capture ne démarre, même si un accord arrive maintenant."""
        self._fini = True

    def attendre_trame(self, apres_seq: int, largeur: int, delai: float) -> tuple[int, bytes] | None:
        """Attend une trame de séquence > apres_seq (jusqu'à delai s). None si délai expiré sans erreur."""
        fin = time.monotonic() + max(0.0, delai)
        with self._cond:
            while True:
                if self._seq > apres_seq and self._trame is not None:
                    seq = self._seq
                    jpg = self._cache_largeurs.get(largeur)
                    if jpg is None:
                        jpg = _redimensionner_jpeg(self._trame, largeur)
                        self._cache_largeurs[largeur] = jpg
                    return seq, jpg
                if self._mort:
                    raise ValueError(self._erreur or "partage d'écran interrompu")
                reste = fin - time.monotonic()
                if reste <= 0:
                    return None
                self._cond.wait(timeout=reste)


class FluxEcran:
    """Diffuse l'écran du PC en JPEG / MJPEG : PipeWire sous Linux, Bureau.capturer() ailleurs."""

    def __init__(
        self,
        capturer: Callable[[], bytes] | None,
        *,
        arret: threading.Event | None = None,
        delai_cache: float = DELAI_CACHE,
        disponible_si: Callable[[], bool] | None = None,
        donnees: Path | None = None,
        source_pipewire: SourcePipeWire | None = None,
        capturer_jpeg: Callable[[int], bytes] | None = None,
    ):
        self._capturer = capturer
        self._capturer_jpeg = capturer_jpeg
        self._cache_direct: dict[int, tuple[float, bytes]] = {}
        self._arret = arret
        self._delai_cache = max(0.0, float(delai_cache))
        self._disponible_si = disponible_si
        self._donnees = Path(donnees) if donnees is not None else None
        self._source_pw = source_pipewire
        self._verrou = threading.Lock()
        self._cache_png: bytes | None = None
        self._cache_quand: float = 0.0
        self._cache_jpeg: dict[int, bytes] = {}
        self.derniere_erreur: str | None = None

    def mode(self) -> str:
        """Retourne 'pipewire' sous Linux avec GStreamer + pipewiresrc, sinon 'capture'."""
        if self._source_pw is not None or _pipewire_disponible():
            return "pipewire"
        return "capture"

    def _pipewire(self) -> SourcePipeWire:
        if self._source_pw is None:
            self._source_pw = SourcePipeWire(self._donnees)
        return self._source_pw

    def arreter(self) -> None:
        """Coupe immédiatement toute capture PipeWire active."""
        if self._source_pw is not None:
            self._source_pw.arreter()

    def disponibilite(self) -> dict[str, object]:
        """Indique sans appel bloquant si la capture de l'écran est disponible."""
        m = self.mode()
        fps = self.fps_conseille()
        if self.derniere_erreur:
            return {"disponible": False, "erreur": self.derniere_erreur, "mode": m, "fps_conseille": fps}
        if not _affichage_present():
            return {"disponible": False, "erreur": "aucun écran détecté", "mode": m, "fps_conseille": fps}
        if m == "pipewire":
            return {"disponible": True, "erreur": None, "mode": m, "fps_conseille": fps}
        if not self._capture_possible():
            return {"disponible": False, "erreur": "capture d'écran indisponible", "mode": m, "fps_conseille": fps}
        return {"disponible": True, "erreur": None, "mode": m, "fps_conseille": fps}

    def fps_conseille(self) -> int:
        """Cadence conseillée à l'interface : 10 PipeWire, 5 capture JPEG directe (Windows), 1 portail Linux."""
        if self.mode() == "pipewire":
            return 10
        return 5 if self._capturer_jpeg is not None else 1

    def _capture_possible(self) -> bool:
        if self._capturer is None and self._capturer_jpeg is None:
            return False
        return self._disponible_si is None or self._disponible_si()

    def _image_capture(self, largeur: int) -> bytes:
        with self._verrou:
            if not self._capture_possible():
                self.derniere_erreur = "capture d'écran indisponible"
                raise ValueError(self.derniere_erreur)

            if self._capturer_jpeg is not None:
                return self._image_directe(largeur)

            maintenant = time.monotonic()
            frais = self._cache_png is not None and (maintenant - self._cache_quand) < self._delai_cache
            if frais and largeur in self._cache_jpeg:
                self.derniere_erreur = None
                return self._cache_jpeg[largeur]

            if not frais:
                try:
                    png = self._capturer()
                except Exception as e:  # noqa: BLE001 — portail D-Bus, autorisation GNOME, etc.
                    msg = str(e).strip() or "capture d'écran impossible"
                    self.derniere_erreur = msg
                    raise ValueError(msg) from None
                if not png:
                    self.derniere_erreur = "capture d'écran vide"
                    raise ValueError(self.derniere_erreur)
                self._cache_png = png
                self._cache_quand = time.monotonic()
                self._cache_jpeg = {}

            try:
                jpg = _redimensionner_jpeg(self._cache_png, largeur)
            except ValueError as e:
                self.derniere_erreur = str(e)
                self._cache_png = None
                self._cache_jpeg = {}
                raise

            self._cache_jpeg[largeur] = jpg
            self.derniere_erreur = None
            return jpg

    def _image_directe(self, largeur: int) -> bytes:
        """JPEG direct déjà à la bonne largeur ; cache court partagé si deux appareils regardent."""
        maintenant = time.monotonic()
        en_cache = self._cache_direct.get(largeur)
        if en_cache is not None and (maintenant - en_cache[0]) < DELAI_CACHE_DIRECT:
            return en_cache[1]
        try:
            jpg = self._capturer_jpeg(largeur)
        except Exception as e:  # noqa: BLE001
            self.derniere_erreur = str(e).strip() or "capture d'écran impossible"
            raise ValueError(self.derniere_erreur) from None
        if not jpg:
            self.derniere_erreur = "capture d'écran vide"
            raise ValueError(self.derniere_erreur)
        self._cache_direct = {largeur: (time.monotonic(), jpg)}
        self.derniere_erreur = None
        return jpg

    def ouvrir_flux(self, largeur: int = 1000) -> tuple[_ClientFlux, bytes]:
        """Ouvre une place client (PipeWire) et récupère la première trame JPEG."""
        largeur = max(LARGEUR_MIN, min(int(largeur), LARGEUR_MAX))
        if self.mode() != "pipewire":
            return _CLIENT_VIDE, self._image_capture(largeur)

        if not _affichage_present():
            self.derniere_erreur = "aucun écran détecté"
            raise ValueError(self.derniere_erreur)

        pw = self._pipewire()
        try:
            client = pw.acquerir()
        except Exception as e:  # noqa: BLE001
            msg = str(e).strip() or "partage d'écran impossible"
            self.derniere_erreur = msg
            raise ValueError(msg) from None

        try:
            res = pw.attendre_trame(0, largeur, pw._delai_premiere_trame)
            if res is None:
                raise ValueError("aucune image reçue du flux vidéo d'écran")
            _, jpg = res
        except Exception as e:  # noqa: BLE001
            client.fermer()
            msg = str(e).strip() or "partage d'écran impossible"
            self.derniere_erreur = msg
            raise ValueError(msg) from None

        self.derniere_erreur = None
        return client, jpg

    def image(self, largeur: int = 900) -> bytes:
        """Retourne une trame JPEG redimensionnée à largeur px au plus (sans agrandir).

        En mode PipeWire : si un flux est déjà ouvert, réutilise sa dernière trame ; sinon
        ouvre le flux pour une image et le referme immédiatement (rien en arrière-plan).
        """
        largeur = max(LARGEUR_MIN, min(int(largeur), LARGEUR_MAX))
        if self.mode() != "pipewire":
            return self._image_capture(largeur)

        client, jpg = self.ouvrir_flux(largeur)
        try:
            return jpg
        finally:
            client.fermer()

    async def _attendre(self, request, delai: float) -> bool:
        """Attend delai secondes en se coupant vite à l'arrêt ou à la déconnexion."""
        fin = time.monotonic() + max(0.0, delai)
        while True:
            if self._arret is not None and self._arret.is_set():
                return False
            if await request.is_disconnected():
                return False
            reste = fin - time.monotonic()
            if reste <= 0:
                return True
            await asyncio.sleep(min(0.1, reste))

    async def flux(
        self,
        request,
        largeur: int = 1000,
        fps: float = FPS_DEFAUT,
        premiere_image: bytes | None = None,
        client: _ClientFlux | None = None,
    ) -> AsyncIterator[bytes]:
        """Générateur asynchrone MJPEG compatible avec le format de Chrome (--image)."""
        largeur = max(LARGEUR_MIN, min(int(largeur), LARGEUR_MAX))
        cadence = max(FPS_MIN, min(float(fps), FPS_MAX))
        periode = 1.0 / cadence

        if self.mode() != "pipewire":
            try:
                if premiere_image is not None:
                    yield _trame_mjpeg(premiere_image)
                    if not await self._attendre(request, periode):
                        return
                while True:
                    if self._arret is not None and self._arret.is_set():
                        return
                    if await request.is_disconnected():
                        return
                    t0 = time.monotonic()
                    try:
                        jpg = await asyncio.to_thread(self._image_capture, largeur)
                    except (ValueError, OSError):
                        return
                    yield _trame_mjpeg(jpg)
                    if not await self._attendre(request, periode - (time.monotonic() - t0)):
                        return
            finally:
                if client is not None:
                    client.fermer()
            return

        # Mode PipeWire : coupe immédiatement GStreamer et la session D-Bus dès la sortie du dernier client.
        pw = self._pipewire()
        try:
            if client is None:
                try:
                    client, premiere_image = await asyncio.to_thread(self.ouvrir_flux, largeur)
                except (ValueError, OSError):
                    return

            dernier_seq = pw.seq_courant
            if premiere_image is not None:
                yield _trame_mjpeg(premiere_image)
                if not await self._attendre(request, periode):
                    return

            while True:
                if self._arret is not None and self._arret.is_set():
                    return
                if await request.is_disconnected():
                    return
                t0 = time.monotonic()
                res = None
                while res is None:
                    if self._arret is not None and self._arret.is_set():
                        return
                    if await request.is_disconnected():
                        return
                    try:
                        res = await asyncio.to_thread(pw.attendre_trame, dernier_seq, largeur, 0.2)
                    except (ValueError, OSError):
                        return
                dernier_seq, jpg = res
                yield _trame_mjpeg(jpg)
                if not await self._attendre(request, periode - (time.monotonic() - t0)):
                    return
        finally:
            if client is not None:
                client.fermer()
