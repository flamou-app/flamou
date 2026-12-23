"""Tests Phase 2 Skydive : mode Guide (Linux AT-SPI + simulation Windows UIA), Wayland GetExtents, voix et arrêt instantané."""

from __future__ import annotations

import sys
import threading
import time
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import FauxLLM
from guilde import systeme
from guilde.annexes import Annexes
from guilde.app import initialiser, ouvrir
from guilde.config import Config
from guilde.bureau import Bureau, RACINE, REGISTRE
from guilde.bureau_windows import BusUIA
from guilde.contexte import regles
from guilde.llm import Annule, Reponse
from guilde.orchestrateur import Orchestrateur, est_ordre_arret
from guilde.outils import FAMILLES
from guilde.web.serveur import creer_app


# --- Faux bus AT-SPI (Linux + cas Wayland GTK4) -------------------------------------------

class _FauxBusAtspi:
    def __init__(self, wayland: bool = False):
        self.wayland = wayland
        self.actions_faites: list[tuple] = []
        self.noeuds = {
            (REGISTRE, RACINE): ("desktop", "desktop frame", [24, 25], [("ed", "/app")]),
            ("ed", "/app"): ("gnome-text-editor", "application", [24, 25], [("ed", "/win")]),
            ("ed", "/win"): ("note.txt - Text Editor", "window", [24, 25], [("ed", "/btn_open"), ("ed", "/txt")]),
            ("ed", "/btn_open"): ("Open", "button", [24, 25], []),
            ("ed", "/txt"): ("Contenu initial", "text box", [7, 24, 25], []),
        }
        self.extents = {
            "/win": ((0, 0, 700, 520), (0, 0, 700, 520)),
            "/btn_open": ((0, 0, 77, 34), (82, 10, 77, 34)) if wayland else ((120, 45, 77, 34), (82, 10, 77, 34)),
            "/txt": ((0, 0, 700, 474), (0, 46, 700, 474)) if wayland else ((100, 91, 700, 474), (0, 46, 700, 474)),
        }

    def prop(self, nom, chemin, interface, propriete):
        if propriete == "Name":
            return self.noeuds[(nom, chemin)][0]
        raise OSError(f"prop inconnue {propriete}")

    def appel(self, nom, chemin, interface, methode, signature="", args=()):
        if methode == "GetRoleName":
            return (self.noeuds[(nom, chemin)][1],)
        if methode == "GetState":
            bits = 0
            for e in self.noeuds[(nom, chemin)][2]:
                bits |= 1 << e
            return ([bits, 0],)
        if methode == "GetChildren":
            return (self.noeuds[(nom, chemin)][3],)
        if methode == "GetInterfaces":
            return (["org.a11y.atspi.Accessible", "org.a11y.atspi.Component"],)
        if methode == "GetExtents":
            coord_type = args[0] if args else 0
            return (self.extents[chemin][1 if coord_type == 1 else 0],)
        if methode in ("DoAction", "SetTextContents", "GrabFocus"):
            self.actions_faites.append((chemin, methode, args))
            return (True,)
        raise OSError(f"non supporté : {interface}.{methode}")


# --- Faux UIA Windows (simulation win32) --------------------------------------------------

class _Rect:
    def __init__(self, left, top, right, bottom):
        self.left, self.top, self.right, self.bottom = left, top, right, bottom


class _FauxElementUIA:
    def __init__(self, rid, nom, ctrl, rect, enfants=None):
        self._rid = rid
        self.nom = nom
        self.ctrl = ctrl
        self.CurrentBoundingRectangle = _Rect(*rect)
        self.enfants = enfants or []
        self.clics = 0

    def GetRuntimeId(self):
        return self._rid

    def GetCurrentPattern(self, n):
        return None


class _FauxUIA:
    def __init__(self):
        self.btn = _FauxElementUIA((1, 2), "Enregistrer", 50000, (310, 140, 420, 176))
        self.champ = _FauxElementUIA((1, 3), "Zone de texte", 50004, (50, 200, 650, 500))
        self.fen = _FauxElementUIA((1, 1), "Bloc-notes", 50032, (20, 20, 720, 540), [self.btn, self.champ])
        self._racine = _FauxElementUIA((0,), "Desktop", 50032, (0, 0, 1920, 1080), [self.fen])

    def racine(self):
        return self._racine

    def _props(self, e):
        return {"rid": e._rid, "nom": e.nom, "type": e.ctrl, "actif": True, "cache": False, "focus": False, "pid": 4242, "valeur": False, "lecture_seule": False, "bascule_ok": False, "bascule": 0, "selection_ok": False, "selection": False}

    def enfants(self, e, cache=False):
        return [(c, self._props(c)) for c in e.enfants]

    def sous_arbre(self, e):
        return e

    def motif(self, e, n):
        return None

    @staticmethod
    def processus(pid):
        return "notepad"


# --- Tests Mode Guide (Linux AT-SPI + Wayland + outil) ------------------------------------

def test_bureau_guider_linux_atspi_et_evenement(tmp_path):
    bus = _FauxBusAtspi(wayland=False)
    evts = []
    b = Bureau(tmp_path, bus=bus, sur_guide=evts.append)

    r = b.guider("gnome-text-editor", "Open", conseil="Clique ici pour ouvrir un fichier", duree_ms=5000)
    assert r == {
        "ok": True,
        "app": "gnome-text-editor",
        "element": "Open",
        "role": "button",
        "x": 120,
        "y": 45,
        "largeur": 77,
        "hauteur": 34,
        "repere": "ecran",
        "conseil": "Clique ici pour ouvrir un fichier",
        "duree_ms": 5000,
    }
    assert bus.actions_faites == []
    assert len(evts) == 1
    assert evts[0]["type"] == "guide_surligner"
    assert evts[0]["libelle"] == "Open"
    assert (evts[0]["x"], evts[0]["y"], evts[0]["largeur"], evts[0]["hauteur"]) == (120, 45, 77, 34)


def test_bureau_guider_wayland_fallback_repere_fenetre(tmp_path, monkeypatch):
    """Régression Wayland GTK4 : GetExtents(0) renvoie (0,0,w,h), on bascule sur GetExtents(1)."""
    monkeypatch.setattr(sys, "platform", "linux")
    bus = _FauxBusAtspi(wayland=True)
    b = Bureau(tmp_path, bus=bus)

    r = b.guider("gnome-text-editor", "Open")
    assert (r["x"], r["y"], r["largeur"], r["hauteur"]) == (82, 10, 77, 34)
    assert r["repere"] == "fenetre"
    assert bus.actions_faites == []


def test_bureau_guider_element_absent_et_exposition_outil(tmp_path):
    b = Bureau(tmp_path, bus=_FauxBusAtspi())
    with pytest.raises(ValueError, match="introuvable"):
        b.guider("gnome-text-editor", "BoutonInexistant")

    assert "bureau_guider" in FAMILLES["bureau"]
    assert "bureau_guider" in regles({"bureau_guider"})
    assert "bureau_guider" not in regles({"pc_lire"})


# --- Tests Mode Guide en simulation Windows (win32 / UIA) ---------------------------------

def test_bureau_guider_simulation_windows_uia(tmp_path, monkeypatch):
    monkeypatch.setattr(systeme, "WINDOWS", True)
    monkeypatch.setattr(sys, "platform", "win32")

    uia = _FauxUIA()
    bus_win = BusUIA(uia=uia)
    evts = []
    b = Bureau(tmp_path, bus=bus_win, sur_guide=evts.append)

    r = b.guider("notepad", "Enregistrer", conseil="Enregistre le document", duree_ms=4000)
    assert r["ok"] is True
    assert r["element"] == "Enregistrer"
    assert (r["x"], r["y"], r["largeur"], r["hauteur"]) == (310, 140, 110, 36)
    assert r["repere"] == "ecran"
    assert evts and evts[0]["type"] == "guide_surligner"
    assert uia.btn.clics == 0

    with pytest.raises(ValueError, match="introuvable"):
        b.guider("notepad", "OngletAbsent")


# --- Tests Interruption instantanée « stop » (Linux + simulation Windows) -----------------

def test_est_ordre_arret_filtre_phrases_normales():
    for mot in ("stop", "Stop !", "ARRÊTE...", "arrete", "annule", "coupe!", "stoppe."):
        assert est_ordre_arret(mot) is True
    for phrase in ("", "bonjour", "fais un stop sur le rapport", "ne t'arrête pas", "stoppe le serveur demain"):
        assert est_ordre_arret(phrase) is False


@pytest.mark.parametrize("mode_win", [False, True])
def test_interruption_instantanee_stop_serveur(tmp_path, monkeypatch, mode_win):
    llm_appels = 0
    demarre = threading.Event()
    coupe_ok, coupe_a = threading.Event(), []

    class _LLMLong(FauxLLM):
        def discuter(self, messages, outils=None, reglage="courant", max_tokens=None, sur_texte=None, annulation=None, slot=None):
            nonlocal llm_appels
            llm_appels += 1
            demarre.set()
            fin = time.monotonic() + 10.0
            while time.monotonic() < fin:
                if annulation is not None and annulation.levee:
                    coupe_a.append(time.perf_counter())
                    coupe_ok.set()
                    raise Annule("arrêté")
                time.sleep(0.002)
            return Reponse(texte="fini", appels=[], jetons_entree=1, jetons_sortie=1)

    g = ouvrir(Config(donnees=tmp_path), llm=_LLMLong())
    initialiser(g, "chef-de-projet")
    orch = Orchestrateur(g.moteur)
    app = creer_app(g, orch, {"testserver", "127.0.0.1"})

    # Vérifie que sur_guide est bien branché sur le bus serveur
    assert g.outils.bureau is not None
    assert g.outils.bureau.sur_guide is not None

    orch.demarrer()
    if mode_win:
        monkeypatch.setattr(systeme, "WINDOWS", True)
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(systeme, "deverrouiller", lambda f: None)
    try:
        with TestClient(app) as client:
            code = app.state.acces.creer_code("test")
            r = client.post("/api/appairer", json={"code": code, "nom": "test"}, headers={"X-Guilde": "1"})
            assert r.status_code == 200
            hdr = {"X-Guilde": "1"}
            fil = "prive:chef"

            # 1. Lance un tour long
            r1 = client.post(f"/api/fils/{fil}/messages", json={"texte": "Fais une longue tâche"}, headers=hdr)
            assert r1.status_code == 200
            assert demarre.wait(timeout=3.0), "Le tour long n'a pas démarré"

            # 2. Envoie « stop » : doit couper en < 50 ms sans appeler le LLM une 2e fois
            t0 = time.perf_counter()
            r_stop = client.post(f"/api/fils/{fil}/messages", json={"texte": "Stop !"}, headers=hdr)
            assert coupe_ok.wait(timeout=1.0), "Le tour n'a pas été annulé"
            dt_ms = (coupe_a[0] - t0) * 1000             # quand l'agent s'arrête, pas quand la réponse est rangée sur le disque

            assert r_stop.status_code == 200
            data = r_stop.json()
            assert data.get("arrete") is True
            assert data.get("reponse") == "Arrêté."
            assert dt_ms < 50, f"Interruption trop lente : {dt_ms:.1f} ms"
            assert llm_appels == 1

            # Attend la fin propre du tour annulé
            assert orch.attendre_calme(delai=2.0)

            # 3. Quand aucun tour ne tourne, une phrase contenant « stop » n'est pas interceptée
            demarre.clear()
            coupe_ok.clear()
            r_normal = client.post(
                f"/api/fils/{fil}/messages",
                json={"texte": "Peux-tu faire un stop sur ce sujet ?"},
                headers=hdr,
            )
            assert r_normal.status_code == 200
            assert r_normal.json().get("arrete") is not True
            assert demarre.wait(timeout=3.0)
            assert llm_appels == 2
            orch.interrompre_fil(fil)
            assert orch.attendre_calme(delai=2.0)
    finally:
        orch.arreter()
        g.base.fermer()


def test_stop_coupe_avant_d_ecrire_sur_un_disque_lent(tmp_path, monkeypatch):
    """Un disque très lent ne retarde pas la coupure, et le tour coupé n'est ni repris ni pris pour une simple pause."""
    demarre, coupe_a, appels = threading.Event(), [], []

    class _LLMLong(FauxLLM):
        def discuter(self, messages, outils=None, reglage="courant", max_tokens=None, sur_texte=None, annulation=None, slot=None):
            appels.append(1)
            demarre.set()
            fin = time.monotonic() + 10
            while time.monotonic() < fin:
                if annulation is not None and annulation.levee:
                    coupe_a.append(time.perf_counter())
                    raise Annule("arrêté")
                time.sleep(0.002)
            return Reponse(texte="fini", appels=[], jetons_entree=1, jetons_sortie=1)

    g = ouvrir(Config(donnees=tmp_path), llm=_LLMLong())
    initialiser(g, "chef-de-projet")
    orch = Orchestrateur(g.moteur)
    orch.demarrer()
    try:
        g.equipe.publier("prive:chef", "utilisateur", "Fais une longue tâche")
        assert demarre.wait(5)
        x, ecrire = g.base.x, g.base.ecrire_etat
        monkeypatch.setattr(g.base, "x", lambda *a, **k: (time.sleep(0.3), x(*a, **k))[1])
        monkeypatch.setattr(g.base, "ecrire_etat", lambda *a, **k: (time.sleep(0.3), ecrire(*a, **k))[1])
        t0 = time.perf_counter()
        assert orch.interrompre_fil("prive:chef")
        assert coupe_a and (coupe_a[0] - t0) * 1000 < 200
        monkeypatch.undo()
        assert orch.attendre_calme(delai=10)
        assert [r["etat"] for r in g.base.tous("SELECT etat FROM file WHERE fil='prive:chef' AND type IN ('message','tour')")] == ["annule"]
        assert not g.base.lire_etat("interrompre:prive:chef") and len(appels) == 1
    finally:
        orch.arreter()
        g.base.fermer()


# --- Tests Voix / Transcription (annexes.py) ----------------------------------------------

def test_voix_transcription_ok_et_indisponible(tmp_path, monkeypatch):
    ann = Annexes(tmp_path)
    # 1. Non configuré : erreur propre
    with pytest.raises(ValueError, match="n'est pas branché"):
        ann.transcrire(b"RIFF....WAVE", "audio/wav")

    # 2. Configuré mais service 8094 hors ligne sans systemd : erreur propre
    (tmp_path / "modeles.yaml").write_text(
        'transcription: {url: "http://127.0.0.1:8094", modele: "whisper", langue: "fr"}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: (_ for _ in ()).throw(httpx.ConnectError("refused")))
    with pytest.raises(ValueError, match="ne répond pas"):
        ann.transcrire(b"RIFF....WAVE", "audio/wav")

    # 3. Service 8094 disponible : transcription réussie
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: SimpleNamespace(status_code=200))
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *a, **kw: SimpleNamespace(status_code=200, json=lambda: {"text": "  arrête  "}),
    )
    assert ann.transcrire(b"RIFF....WAVE", "audio/wav") == "arrête"
