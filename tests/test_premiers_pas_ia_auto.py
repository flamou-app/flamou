"""Essais du parcours de premiers pas sans IA, de la recommandation multi-configs et de l'étalonnage éclair."""

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde import bienvenue, catalogue, etalonnage, machine
from guilde.app import ouvrir
from guilde.config import Config
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}


def appairer(client, g):
    code = Acces(g.base).creer_code("test")
    assert client.post("/api/appairer", json={"code": code, "nom": "PC"}, headers=H).status_code == 200
    return client


def simuler_pc(tmp_path: Path, monkeypatch, memoire_go: float, carte=None, disque_go: float = 120,
               vram_libre_go: float | None = None, api_gpu: dict | None = None,
               disque_type: str = "ssd", plateforme: str = "linux") -> dict:
    cartes = []
    if carte is not None:
        nom, marque, vram_go = carte
        vram_libre = int(vram_libre_go * machine.GO) if vram_libre_go is not None else None
        cartes.append(machine._carte(nom, marque, int(vram_go * machine.GO), vram_libre=vram_libre))
    payload = {
        "memoire": int(memoire_go * machine.GO),
        "disque_libre": int(disque_go * machine.GO),
        "cartes": cartes,
        "disque_type": disque_type,
        "plateforme": plateforme,
        "api_gpu": api_gpu or {"vulkan": bool(carte), "cuda": False, "rocm": False, "metal": False},
    }
    f = tmp_path / "machine.json"
    f.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setenv("GUILDE_MACHINE", str(f))
    return machine.analyser(tmp_path)


# --- Brique 1 : détection matériel enrichie --------------------------------------------------

def test_detection_materiel_linux_vram_libre_et_ssd(tmp_path, monkeypatch):
    racine = tmp_path / "drm"
    d = racine / "card0" / "device"
    d.mkdir(parents=True)
    (d / "vendor").write_text("0x1002\n", encoding="utf-8")
    (d / "mem_info_vram_total").write_text(str(12 * machine.GO), encoding="utf-8")
    (d / "mem_info_vram_used").write_text(str(3 * machine.GO), encoding="utf-8")
    monkeypatch.setattr(machine, "_commande", lambda *a: "")
    cartes = machine._cartes_linux(racine)
    assert len(cartes) == 1
    assert cartes[0]["vram_libre"] == 9 * machine.GO

    mounts = tmp_path / "mounts"
    mounts.write_text(f"/dev/nvme0n1p2 {tmp_path} ext4 rw 0 0\n", encoding="utf-8")
    sys_block = tmp_path / "sys_block"
    q = sys_block / "nvme0n1" / "queue"
    q.mkdir(parents=True)
    (q / "rotational").write_text("0\n", encoding="utf-8")
    assert machine._disque_type_linux(tmp_path, mounts=mounts, sys_block=sys_block) == "ssd"
    (q / "rotational").write_text("1\n", encoding="utf-8")
    assert machine._disque_type_linux(tmp_path, mounts=mounts, sys_block=sys_block) == "hdd"


def test_detection_materiel_windows_simule_et_guilde_machine(tmp_path, monkeypatch):
    monkeypatch.setattr(machine.sys, "platform", "win32")
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    dll = tmp_path / "System32" / "vulkan-1.dll"
    dll.parent.mkdir(parents=True)
    dll.write_bytes(b"MZ")
    monkeypatch.setattr(machine.systeme, "programme", lambda *a: None)
    assert machine.plateforme() == "windows"
    apis = machine.detecter_api_gpu()
    assert apis["vulkan"] is True and apis["metal"] is False and apis["rocm"] is False
    assert machine.disque_type(Path(r"C:\Travail\essai")) == "inconnu"

    m = simuler_pc(tmp_path, monkeypatch, 16, ("Carte GPU 8 Go", "AMD", 8), vram_libre_go=6.5,
                   disque_type="ssd", plateforme="windows")
    assert m["plateforme"] == "windows"
    assert m["disque_type"] == "ssd"
    assert m["api_gpu"]["vulkan"] is True
    assert m["carte"]["vram_libre"] == int(6.5 * machine.GO)


# --- Brique 2 : recommandation sur 5 profils réels simulés -----------------------------------

def test_recommandation_5_profils(tmp_path, monkeypatch):
    # 1. Très petit PC (4 Go RAM, 4 Go disque) -> externe_ou_reseau
    m1 = simuler_pc(tmp_path, monkeypatch, 4, None, disque_go=4)
    c1 = catalogue.conseiller(m1)
    assert c1["strategie"] == "externe_ou_reseau"
    assert c1["conseille"] == "cle"
    assert c1["verdict_simple"]

    # 2. Petit PC (8 Go RAM, puce intégrée 4 Go) -> multi_modeles_legers
    m2 = simuler_pc(tmp_path, monkeypatch, 8, ("Intel(R) UHD Graphics 770", "Intel", 4), disque_go=40)
    c2 = catalogue.conseiller(m2)
    assert c2["strategie"] == "multi_modeles_legers"
    assert c2["plan_lancement"]["modele_id"] == "qwen35-petit"
    assert c2["plan_lancement"]["vision"] == "cpu_demande"
    assert c2["plan_lancement"]["ctk"] == "q8_0" and c2["plan_lancement"]["ctv"] == "q4_0"
    roles = {x["role"]: x for x in c2["modeles_specialises"]}
    assert roles["texte_outils"]["mode"] == "actif"
    assert roles["vision"]["mode"] == "a_la_demande"
    assert roles["voix"]["mode"] == "a_la_demande"

    # 3. PC moyen (16 Go RAM, GPU 8 Go VRAM) -> modèle intermédiaire bien calibré
    m3 = simuler_pc(tmp_path, monkeypatch, 16, ("Carte GPU 8 Go", "AMD", 8), disque_go=80)
    c3 = catalogue.conseiller(m3)
    assert c3["strategie"] == "mono_moyen"
    assert c3["conseille"] == "qwen35-moyen"
    assert c3["plan_lancement"]["vision"] == "gpu"
    assert c3["plan_lancement"]["contexte"] == 32768

    # 4. PC costaud (32 Go RAM, GPU 12 Go VRAM) -> Qwen4 UD-IQ4_XS + mmproj Q8_0
    m4 = simuler_pc(tmp_path, monkeypatch, 30.4, ("Carte GPU 12 Go", "AMD", 12), disque_go=100)
    c4 = catalogue.conseiller(m4)
    assert c4["strategie"] == "mono_equilibre"
    assert c4["conseille"] == "qwen4-equilibre"
    assert c4["plan_lancement"]["contexte"] == 65536
    assert c4["plan_lancement"]["kv"] == "unifie"
    assert c4["plan_lancement"]["mmproj"] == "mmproj-Qwen4-35B-A3B-Q8_0.gguf"

    # 5. Grand PC (48 Go RAM, GPU 12 Go VRAM, 112 Go libre) -> Qwen4 UD-Q6_K_XL + 131k unifié, répartition laissée au moteur
    m5 = simuler_pc(tmp_path, monkeypatch, 45.8, ("Carte GPU 12 Go", "AMD", 12), disque_go=112)
    c5 = catalogue.conseiller(m5)
    assert c5["strategie"] == "mono_expert"
    assert c5["conseille"] == "qwen4-q6"
    p5 = c5["plan_lancement"]
    assert p5["contexte"] == 131072
    assert p5["kv"] == "unifie"
    assert p5["ncmoe"] is None
    assert p5["ctk"] == "q8_0" and p5["ctv"] == "q4_0"
    assert p5["vision"] == "gpu"
    assert p5["mmproj"] == "mmproj-Qwen4-35B-A3B-Q8_0.gguf"
    assert p5["slots_auto"] is True


def test_arguments_jamais_de_np_et_reglages_calibrage(tmp_path, monkeypatch, faux):
    g = ouvrir(Config(donnees=tmp_path / "donnees", url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        dossier = tmp_path / "Qwen4-35B-A3B-UD-Q6_K_XL"
        dossier.mkdir()
        poids = dossier / "Qwen4-35B-A3B-UD-Q6_K_XL-00001-of-00002.gguf"
        poids.write_bytes(b"GGUF")
        (dossier / "mmproj-F16.gguf").write_bytes(b"F16")
        (dossier / "mmproj-Qwen4-35B-A3B-Q8_0.gguf").write_bytes(b"Q8")
        modele = {"id": catalogue.EXPERT.dossier, "nom": catalogue.EXPERT.nom,
                  "fichier": str(poids), "octets": catalogue.EXPERT.octets, "vision": True}

        # Sur grand PC 48 Go / 12 Go VRAM : 131072 unifié, lot de lecture 2048, répartition par --fit, ctk/ctv, mmproj Q8_0 prioritaire, JAMAIS -np
        simuler_pc(tmp_path, monkeypatch, 45.8, ("Carte GPU 12 Go", "AMD", 12), disque_go=112)
        args = g.ia.arguments(modele)
        assert "-np" not in args
        assert args[args.index("-c") + 1] == "131072"
        assert "-ncmoe" not in args and args[args.index("--fit") + 1] == "on" and args[args.index("-ub") + 1] == "2048"
        assert args[args.index("-ctk") + 1] == "q8_0"
        assert args[args.index("-ctv") + 1] == "q4_0"
        assert args[args.index("--mmproj") + 1].endswith("mmproj-Qwen4-35B-A3B-Q8_0.gguf")
        assert "--no-mmproj-offload" not in args

        # Sans vision
        args_nv = g.ia.arguments({**modele, "vision": False})
        assert "-np" not in args_nv and "--mmproj" not in args_nv

        # Avec un calibrage d'avant les grands lots (vision CPU + ncmoe 33) : trop juste, le moteur répartit de nouveau
        g.ia.enregistrer_calibrage(modele["id"], {"ncmoe": 33, "contexte": 131072, "vision": "cpu_demande"})
        args_cal = g.ia.arguments(modele)
        assert "-np" not in args_cal
        assert "-ncmoe" not in args_cal and "--no-mmproj-offload" in args_cal
        # Un calibrage fait avec les grands lots est suivi à la lettre.
        g.ia.enregistrer_calibrage(modele["id"], {"ncmoe": 36, "lot": 2048, "contexte": 131072})
        args_cal = g.ia.arguments(modele)
        assert args_cal[args_cal.index("-ncmoe") + 1] == "36"
    finally:
        g.fermer()


# --- Brique 3 : étalonnage éclair + SSE ia.etalonnage ----------------------------------------

def test_etalonnage_selectionne_ncmoe_marge_500_mio_et_emet_sse(tmp_path, monkeypatch, faux):
    g = ouvrir(Config(donnees=tmp_path / "donnees", url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        simuler_pc(tmp_path, monkeypatch, 45.8, ("Carte GPU 12 Go", "AMD", 12), disque_go=112)
        evts = []

        conseil = g.ia.conseil()                       # un plan qui fixe la répartition
        monkeypatch.setattr(g.ia, "conseil", lambda: {**conseil, "plan_lancement": {**conseil["plan_lancement"], "ncmoe": 34}})

        def sonde(ncmoe, contexte):
            # ncmoe=34 simule une marge trop juste (320 Mio), ncmoe=35 atteint 820 Mio (>= 500 Mio)
            if ncmoe == 34:
                return {"tg": 14.1, "pp": 160.0, "vram_libre": 320}
            return {"tg": 13.2, "pp": 153.0, "vram_libre": 820}

        res = etalonnage.etalonner(g.ia, emettre=evts.append, sonde=sonde, ident=catalogue.EXPERT.dossier)
        assert res["ok"] is True
        assert res["ncmoe"] == 35
        assert res["vram_libre"] == 820
        assert res["tg"] == 13.2
        assert "mots/s" in res["resume_humain"] and "820 Mio" in res["resume_humain"]

        # Événements SSE conformes au contrat Flamou Design
        assert any(e["type"] == "ia.etalonnage" and e["etat"] == "mesure" for e in evts)
        assert evts[-1]["type"] == "ia.etalonnage" and evts[-1]["etat"] == "ok" and evts[-1]["avancement"] == 1.0

        # Réglage persisté et relu par ia.arguments()
        cal = g.ia.reglages_calibrage(catalogue.EXPERT.dossier)
        assert cal["ncmoe"] == 35 and cal["contexte"] == 131072
    finally:
        g.fermer()


def test_api_etalonner_endpoint(tmp_path, monkeypatch, faux):
    g = ouvrir(Config(donnees=tmp_path / "donnees", url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        simuler_pc(tmp_path, monkeypatch, 45.8, ("Carte GPU 12 Go", "AMD", 12), disque_go=112)
        monkeypatch.setattr(etalonnage, "_sonde_serveur_actif",
                            lambda _ia: (lambda ncmoe, ctx: {"tg": 13.4, "pp": 155.0, "vram_libre": 840}))
        g.ia.moteur._cmd = ["llama-server", "-c", "65536", "-ncmoe", "32", "-ub", "2048"]      # ce qui tourne vraiment
        app = creer_app(g, None, {"testserver", "127.0.0.1"})
        with TestClient(app) as client:
            appairer(client, g)
            r = client.post("/api/ia/etalonner", json={}, headers=H)
            assert r.status_code == 200
            d = r.json()
            assert d["ok"] is True and d["ncmoe"] == 32 and d["vram_libre"] == 840
            r2 = client.get("/api/ia/etalonner")
            assert r2.status_code == 200 and r2.json()["ncmoe"] == 32
            cal = g.ia.reglages_calibrage(d["ident"])
            assert (cal["contexte"], cal["lot"]) == (65536, 2048)            # les réglages mesurés, pas ceux du plan
            # Marge trop juste : la correction sert au prochain démarrage.
            monkeypatch.setattr(etalonnage, "_sonde_serveur_actif",
                                lambda _ia: (lambda ncmoe, ctx: {"tg": 13.4, "pp": 155.0, "vram_libre": 100}))
            assert client.post("/api/ia/etalonner", json={}, headers=H).json()["ncmoe"] == 34
            # Un moteur lancé autrement : ses réglages sont inconnus, on n'en invente pas.
            g.ia.moteur._cmd = []
            assert client.post("/api/ia/etalonner", json={}, headers=H).json()["ncmoe"] is None
    finally:
        g.fermer()


# --- Brique 4 : parcours premiers pas sans IA (/api/bienvenue/*) -----------------------------

def test_parcours_bienvenue_complet_reprise_et_retour_arriere(tmp_path, monkeypatch, faux):
    donnees = tmp_path / "donnees"
    simuler_pc(tmp_path, monkeypatch, 8, ("Intel(R) UHD Graphics 770", "Intel", 4), disque_go=40)
    appels_demarrage = []
    monkeypatch.setattr(bienvenue.systeme, "a_ouvrir_avec_le_pc", lambda: "/usr/bin/flamou")
    monkeypatch.setattr(bienvenue.systeme, "regler_demarrage", lambda p: appels_demarrage.append(p))

    g = ouvrir(Config(donnees=donnees, url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        app = creer_app(g, None, {"testserver", "127.0.0.1"})
        with TestClient(app) as client:
            appairer(client, g)
            # 1. État initial
            e0 = client.get("/api/bienvenue/etat").json()
            assert [x["id"] for x in e0["etapes"]] == [e for e in bienvenue.ETAPES if e not in ("mises_a_jour", "raccourci", "barre")]      # pas un paquet installé
            assert e0["courante"] == "toi" and e0["termine"] is False
            assert e0["plateforme"] in ("linux", "windows", "macos")
            assert e0["ia_statut"] == "aucune"

            # 2. Questions : contrat UX (bulle courte, humeur, badge, détails techniques)
            for et in bienvenue.ETAPES:
                q = client.get(f"/api/bienvenue/question/{et}").json()
                assert q["etape"] == et
                assert q["type_saisie"] in ("texte", "choix", "action")
                assert q["humeur_feu"] in ("accueille", "ecoute", "reflechit", "content", "attention")
                assert q["replique_feu"]

            q_ia = client.get("/api/bienvenue/question/ia").json()
            assert q_ia["details_techniques"]["strategie"] == "multi_modeles_legers"
            assert any(c["id"] == "multi_modeles_legers" and c["badge"] == "Recommandé" for c in q_ia["choix"])

            # 3. Impossible de passer une étape requise
            assert client.post("/api/bienvenue/question/toi", json={"passer": True}, headers=H).status_code == 400

            # 4. Répondre à toi, ia, voix, controle, demarrage, passer telephone
            r_toi = client.post("/api/bienvenue/question/toi", json={"choix": {"nom": "Camille", "adresse": "tu"}}, headers=H).json()
            assert r_toi["ok"] is True and r_toi["suivante"] == "ia" and "Camille" in r_toi["replique_suite"]

            r_ia = client.post("/api/bienvenue/question/ia", json={"choix": "multi_modeles_legers"}, headers=H).json()
            assert r_ia["ok"] is True and r_ia["suivante"] == "voix"

            r_voix = client.post("/api/bienvenue/question/voix", json={"choix": "whisper_tiny"}, headers=H).json()
            assert r_voix["ok"] is True and r_voix["suivante"] == "controle"

            # Retour arrière sur voix (re-poster une étape déjà faite met à jour)
            r_voix2 = client.post("/api/bienvenue/question/voix", json={"choix": "desactive"}, headers=H).json()
            assert r_voix2["ok"] is True and g.base.lire_etat("bienvenue:voix")["actif"] is False

            r_ctrl = client.post("/api/bienvenue/question/controle", json={"choix": "equilibre"}, headers=H).json()
            assert r_ctrl["ok"] is True and g.reglages.autonomie_par_defaut() == "equilibre"

            r_dem = client.post("/api/bienvenue/question/demarrage", json={"choix": "oui"}, headers=H).json()
            assert r_dem["ok"] is True and appels_demarrage[-1] == "/usr/bin/flamou"

            r_tel = client.post("/api/bienvenue/question/telephone", json={"passer": True}, headers=H).json()
            assert r_tel["ok"] is True and r_tel["etat"] == "passe" and r_tel["suivante"] == "etalonnage"
    finally:
        g.fermer()

    # 5. Reprise après redémarrage : on repart exactement sur "etalonnage"
    g2 = ouvrir(Config(donnees=donnees, url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        app2 = creer_app(g2, None, {"testserver", "127.0.0.1"})
        with TestClient(app2) as client:
            appairer(client, g2)
            e_reprise = client.get("/api/bienvenue/etat").json()
            assert e_reprise["courante"] == "etalonnage" and e_reprise["termine"] is False
            assert g2.reglages.utilisateur()["nom"] == "Camille"

            client.post("/api/bienvenue/question/etalonnage", json={"passer": True}, headers=H)
            r_agent = client.post("/api/bienvenue/question/agent", json={"choix": "forgeron"}, headers=H).json()
            assert r_agent["ok"] is True and r_agent["suivante"] is None

            res = client.get("/api/bienvenue/resume").json()
            assert res["utilisateur"]["nom"] == "Camille"
            assert res["ia"]["strategie"] == "multi_modeles_legers"
            assert res["controle"]["mode"] == "equilibre"
            assert res["demarrage"] is True

            # Terminer (idempotent)
            assert client.post("/api/bienvenue/terminer", headers=H).json() == {"ok": True, "termine": True}
            assert client.post("/api/bienvenue/terminer", headers=H).json() == {"ok": True, "termine": True}
            assert client.get("/api/bienvenue/etat").json()["termine"] is True
    finally:
        g2.fermer()


def test_parcours_controle_autonome_et_actions_sensibles(tmp_path, faux):
    """L'option autonome de l'étape contrôle est exposée, sauvegardée et garde les validations sensibles."""
    from guilde.validations import SENSIBLES

    donnees = tmp_path / "donnees"
    g = ouvrir(Config(donnees=donnees, url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        app = creer_app(g, None, {"testserver", "127.0.0.1"})
        with TestClient(app) as client:
            appairer(client, g)

            q = client.get("/api/bienvenue/question/controle").json()
            ids = [c["id"] for c in q["choix"]]
            assert ids == ["prudent", "equilibre", "autonome"]
            assert q["defaut"] == "equilibre"
            assert next(c for c in q["choix"] if c["id"] == "equilibre")["conseille"] is True
            assert next(c for c in q["choix"] if c["id"] == "prudent")["conseille"] is False
            opt = next(c for c in q["choix"] if c["id"] == "autonome")
            assert opt["libelle"] and opt["detail"] and opt["conseille"] is False

            r = client.post("/api/bienvenue/question/controle", json={"choix": "autonome"}, headers=H).json()
            assert r["ok"] is True and r["etape"] == "controle" and r["suivante"] == "demarrage"
            assert "autonomes" in r["replique_suite"].lower()
            assert g.reglages.autonomie_par_defaut() == "autonome"

            q_apres = client.get("/api/bienvenue/question/controle").json()
            assert q_apres["defaut"] == "autonome"
            assert q_apres["details_techniques"]["autonomie_actuelle"] == "autonome"

            res = client.get("/api/bienvenue/resume").json()
            assert res["controle"] == {"mode": "autonome", "overlay_pret": True}

            # Comportement réel : code/commandes libres, actions sensibles toujours confirmées.
            assert g.outils.libre("majordome", "terminal") is True
            assert g.outils.libre("majordome", "projet_commande") is True
            for outil_sensible in SENSIBLES:
                assert g.outils.libre("majordome", outil_sensible) is False
    finally:
        g.fermer()

    # Persistance après redémarrage
    g2 = ouvrir(Config(donnees=donnees, url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        assert g2.reglages.autonomie_par_defaut() == "autonome"
        app2 = creer_app(g2, None, {"testserver", "127.0.0.1"})
        with TestClient(app2) as client:
            appairer(client, g2)
            res2 = client.get("/api/bienvenue/resume").json()
            assert res2["controle"] == {"mode": "autonome", "overlay_pret": True}
    finally:
        g2.fermer()


def test_catalogue_muse_glimmer_et_recommandation(tmp_path, monkeypatch, faux):
    from guilde import profils

    m = catalogue.PAR_ID["muse-glimmer-1.5-q4"]
    assert m.licence == "Apache 2.0"
    assert m.depot == "unsloth/Muse-Glimmer-1.5-30B-GGUF"
    assert len(m.revision) == 40
    assert len(m.fichiers) == 2
    for nom, taille, sha in m.fichiers:
        assert taille > 1_000_000_000
        assert len(sha) == 64 and all(c in "0123456789abcdef" for c in sha)
        url = f"https://huggingface.co/{m.depot}/resolve/{m.revision}/{nom}"
        assert url.startswith("https://huggingface.co/unsloth/Muse-Glimmer-1.5-30B-GGUF/resolve/")
    assert "mmproj" in m.fichiers[-1][0]
    assert profils.reconnaitre(m.fichiers[0][0]) is profils.MUSE_GLIMMER

    # 1. GPU dédié >= 24 Go VRAM -> Muse Glimmer 1.5 recommandé, KV unifié, pas de ncmoe
    m_gpu24 = simuler_pc(tmp_path, monkeypatch, 32, ("Carte GPU 24 Go", "NVIDIA", 24), disque_go=120)
    c_gpu24 = catalogue.conseiller(m_gpu24)
    assert c_gpu24["conseille"] == "muse-glimmer-1.5-q4"
    assert c_gpu24["strategie"] == "mono_expert"
    p_gpu24 = c_gpu24["plan_lancement"]
    assert p_gpu24["kv"] == "unifie"
    assert p_gpu24["ncmoe"] is None
    assert p_gpu24["vision"] == "gpu"
    assert p_gpu24["mmproj"] == catalogue.MMPROJ_MUSE_GLIMMER

    # 2. Mac Apple Silicon 32 Go mémoire unifiée -> Muse Glimmer 1.5 recommandé
    m_mac32 = simuler_pc(tmp_path, monkeypatch, 32, None, disque_go=120, plateforme="macos")
    c_mac32 = catalogue.conseiller(m_mac32)
    assert c_mac32["conseille"] == "muse-glimmer-1.5-q4"
    assert c_mac32["strategie"] == "mono_expert"
    assert c_mac32["plan_lancement"]["kv"] == "unifie"
    assert c_mac32["plan_lancement"]["ncmoe"] is None
    assert "mémoire unifiée" in c_mac32["phrase"]

    # 3. Non-régression : PC 12 Go VRAM + 48 Go RAM continue de recommander qwen4-q6, Muse Glimmer reste dans autres
    m_12_48 = simuler_pc(tmp_path, monkeypatch, 45.8, ("Carte GPU 12 Go", "AMD", 12), disque_go=112)
    c_12_48 = catalogue.conseiller(m_12_48)
    assert c_12_48["conseille"] == "qwen4-q6"
    autres_ids = {x["id"]: x for x in c_12_48["autres"]}
    assert "muse-glimmer-1.5-q4" in autres_ids
    assert autres_ids["muse-glimmer-1.5-q4"]["avis"]["niveau"] == "ok"

    # 4. Arguments llama-server pour Muse Glimmer 1.5 : jamais -np, KV unifié
    g = ouvrir(Config(donnees=tmp_path / "donnees_mg", url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        dossier = tmp_path / m.dossier
        dossier.mkdir()
        poids = dossier / m.fichiers[0][0]
        poids.write_bytes(b"GGUF")
        (dossier / m.fichiers[1][0]).write_bytes(b"MMPROJ")
        modele = {"id": m.dossier, "nom": m.nom, "fichier": str(poids), "octets": m.octets, "vision": True}
        simuler_pc(tmp_path, monkeypatch, 32, ("Carte GPU 24 Go", "NVIDIA", 24), disque_go=120)
        args = g.ia.arguments(modele)
        assert "-np" not in args
        assert "--mmproj" in args
    finally:
        g.fermer()


def test_fin_du_parcours_flamou_et_le_forgeron_sont_la(tmp_path, faux):
    """Quel que soit le choix final, le campement n'est jamais vide. Un agent retiré plus tard ne revient pas tout seul."""
    g = ouvrir(Config(donnees=tmp_path / "donnees", url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        app = creer_app(g, None, {"testserver", "127.0.0.1"})
        with TestClient(app) as client:
            appairer(client, g)
            assert g.equipe.agents() == []
            q = client.get("/api/bienvenue/question/agent").json()
            assert [c["id"] for c in q["choix"]] == ["forgeron", "galerie", "plus_tard"]
            assert client.post("/api/bienvenue/question/agent", json={"choix": "autre"}, headers=H).status_code == 400
            client.post("/api/bienvenue/question/agent", json={"choix": "plus_tard"}, headers=H)
            client.post("/api/bienvenue/terminer", headers=H)
            assert set(g.equipe.agents()) == {"majordome", "forgeron"}

            shutil.rmtree(g.cfg.donnees / "agents" / "majordome")
            client.post("/api/bienvenue/terminer", headers=H)
            assert g.equipe.agents() == ["forgeron"]

            # Une ancienne installation, configurée mais sans aucun agent, est réparée.
            shutil.rmtree(g.cfg.donnees / "agents" / "forgeron")
            client.post("/api/bienvenue/terminer", headers=H)
            assert set(g.equipe.agents()) == {"majordome", "forgeron"}
    finally:
        g.fermer()


def test_demande_au_forgeron_dans_la_langue_choisie(tmp_path, faux):
    from guilde import galerie
    g = ouvrir(Config(donnees=tmp_path / "donnees", url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        for langue, debut in (("en", "I need a new agent: "), ("fr", "J'ai besoin d'un nouvel agent : ")):
            g.reglages.regler_langue(langue)
            fil = galerie.decrire(g, "Trier {mes} mails")
            assert g.base.un("SELECT * FROM journal WHERE fil=? ORDER BY id DESC", (fil,))["texte"] == debut + "Trier {mes} mails"
    finally:
        g.fermer()
