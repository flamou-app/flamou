"""Dictée Whisper et recherche par le sens locales : les manifestes d'installation (fichiers figés), la dictée et les embeddings avec
de faux programmes, l'arrêt après inactivité, la priorité de modeles.yaml, l'installation complète d'archives factices, l'API et la
liste commune des téléchargements. Rien de réel n'est téléchargé ni lancé ici."""

import dataclasses
import hashlib
import io
import json
import re
import sys
import tarfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from guilde import installation, sens as sens_mod, systeme
from guilde.installation import HOTES
from guilde.sens import EMBEDDINGS_MODELE, FFMPEG_LINUX, NOM_VECTEURS, WHISPER_MODELE, WHISPER_PROGRAMME, contexte_audio
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

from conftest import WINDOWS, faux_programme
from test_installation import Site, attendre

H = {"X-Guilde": "1"}
ICI = Path(__file__).parent


@pytest.fixture
def sens(g, tmp_path, monkeypatch):
    monkeypatch.setattr(systeme, "dossier_programme", lambda: tmp_path / "programme")
    monkeypatch.setattr(systeme, "programme", lambda *noms: None)             # pas de ffmpeg ni de llama-server « du PC »
    yield g.outils.dictee, g.outils.embeddings_locaux
    g.outils.dictee.service.arreter()                                         # aucun faux programme ne reste en route après le test
    g.outils.embeddings_locaux.service.arreter()


def poser_dictee(dictee, ffmpeg=True):
    serveur = faux_programme(dictee.serveur(), "faux_sens_server.py")
    dictee.modele().parent.mkdir(parents=True, exist_ok=True)
    dictee.modele().write_bytes(b"x")
    if serveur != dictee.serveur():                                            # Windows : le faux est un .cmd, pas le .exe attendu
        dictee.serveur = lambda: serveur
    if ffmpeg:
        faux = faux_programme(dictee.racine() / "ffmpeg" / "bin" / "ffmpeg", "faux_ffmpeg.py")
        if faux.suffix == ".cmd":
            dictee.ffmpeg = lambda: str(faux)


def poser_embeddings(emb, tmp_path):
    programme = faux_programme(tmp_path / "moteur" / "llama-server", "faux_sens_server.py")
    emb.ia = SimpleNamespace(moteur=SimpleNamespace(programme=lambda: programme))
    emb.modele().parent.mkdir(parents=True, exist_ok=True)
    emb.modele().write_bytes(b"x")


def requetes(modele: Path) -> list[dict]:
    return [json.loads(x) for x in Path(str(modele) + ".requetes").read_text(encoding="utf-8").splitlines()]


def attendre_arret(service, delai=15):
    fin = time.monotonic() + delai
    while time.monotonic() < fin and service.en_marche():
        time.sleep(0.2)
    return not service.en_marche()


def test_la_fenetre_audio_suit_la_duree():
    assert contexte_audio(10.0) == 640 and contexte_audio(0.0) == 192 and contexte_audio(25.9) == 1472
    assert contexte_audio(26.0) == 0 and contexte_audio(120.0) == 0
    assert all(contexte_audio(d / 10) % 64 == 0 for d in range(1, 259))


def test_les_manifestes_figent_les_fichiers_et_les_sources(sens, monkeypatch):
    dictee, emb = sens
    monkeypatch.setattr(systeme, "WINDOWS", False)
    monkeypatch.setattr(installation, "plateforme", lambda: "linux-x64")
    m = dictee.manifeste()
    assert m.id == "dictee" and m.outils == ("transcrire",) and "MIT" in m.licence and m.racine() == dictee.racine()
    assert [f.chemin for f in m.fichiers] == ["bin", "modeles/ggml-small-q5_1.bin", "ffmpeg"] and m.fichiers[0].archive and m.fichiers[2].archive
    assert m.plateformes == ("linux-x64", "win32-x64")
    for f in (*m.fichiers, *emb.manifeste().fichiers):
        assert installation._hote_autorise(f.url, HOTES) and re.fullmatch(r"[0-9a-f]{64}", f.sha256) and f.taille > 1e6
    assert f"/resolve/{sens_mod.WHISPER_REV}/" in WHISPER_MODELE.url and f"/resolve/{sens_mod.EMBEDDINGS_REV}/" in EMBEDDINGS_MODELE.url
    assert "/download/autobuild-" in FFMPEG_LINUX.url and "b5907" in WHISPER_PROGRAMME["linux-x64"].url
    monkeypatch.setattr(installation, "plateforme", lambda: "win32-x64")
    monkeypatch.setattr(systeme, "WINDOWS", True)
    assert [f.chemin for f in dictee.manifeste().fichiers] == ["bin", "modeles/ggml-small-q5_1.bin"]      # ffmpeg : celui du PC
    assert dictee.manifeste().prerequis is None                                       # rien n'empêche l'installation sans ffmpeg
    me = emb.manifeste()
    assert me.id == "embeddings" and "Apache 2.0" in me.licence and [f.chemin for f in me.fichiers] == ["modeles/Qwen3-Embedding-0.6B-Q8_0.gguf"]


def test_la_dictee_envoie_le_son_converti_puis_s_arrete(g, sens, monkeypatch):
    dictee, _ = sens
    monkeypatch.setattr(sens_mod, "INACTIVITE", (1, 3600))
    assert g.outils.annexes.disponibles()["transcription"] is False and "pas installée" in dictee.manque()
    poser_dictee(dictee)
    assert g.outils.annexes.disponibles()["transcription"] is True
    dictee.regler(inactivite_s=1, vocabulaire="PETG, buse")
    assert not dictee.service.en_marche()
    assert g.outils.annexes.transcrire(b"du son", "audio/webm;codecs=opus") == "Bonjour le monde"
    (r,) = requetes(dictee.modele())
    assert r["language"] == "fr" and r["response_format"] == "json" and r["audio_ctx"] == "256" and r["prompt"] == "PETG, buse" and r["octets"] > 64000
    assert dictee.service.en_marche() and attendre_arret(dictee.service)       # rendue après 1 s sans demande
    g.outils.annexes.transcrire(b"encore", "audio/mp4")
    assert dictee.service.en_marche()
    dictee.regler(actif=False)
    assert not dictee.service.en_marche() and g.outils.annexes.disponibles()["transcription"] is False


def test_un_wav_16k_va_au_modele_sans_ffmpeg(g, sens):
    """La dictée en direct envoie des WAV déjà au bon format : ffmpeg n'est pas appelé (il peut manquer, notamment sous Windows)."""
    from guilde.dictee_direct import wav
    dictee, _ = sens
    poser_dictee(dictee, ffmpeg=False)
    assert dictee.transcrire(wav(bytes(64000)), "audio/wav") == "Bonjour le monde"
    (r,) = requetes(dictee.modele())
    assert r["audio_ctx"] == "256" and r["octets"] > 64000


def test_un_son_illisible_dit_pourquoi(g, sens):
    dictee, _ = sens
    poser_dictee(dictee)
    with pytest.raises(ValueError, match="pas pu être lu : Invalid data"):
        g.outils.annexes.transcrire(b"MAUVAIS", "audio/webm")
    with pytest.raises(ValueError, match="vide ou trop gros"):
        dictee.transcrire(b"")
    assert not dictee.service.en_marche()                                        # rien n'a été lancé pour un son illisible


def test_sans_ffmpeg_la_dictee_n_est_pas_prete(sens, monkeypatch):
    dictee, _ = sens
    monkeypatch.setattr(systeme, "WINDOWS", False)
    poser_dictee(dictee, ffmpeg=False)
    assert "ffmpeg manque" in dictee.manque() and not dictee.disponible()


def test_sous_windows_sans_ffmpeg_la_dictee_en_direct_est_prete(sens, monkeypatch):
    """ffmpeg n'est pas posé sous Windows : il ne bloque ni l'installation ni la dictée en direct, seulement les autres formats de son."""
    dictee, _ = sens
    monkeypatch.setattr(systeme, "WINDOWS", True)
    poser_dictee(dictee, ffmpeg=False)
    assert dictee.manque() == "" and dictee.disponible()                          # le WAV 16 kHz passe sans ffmpeg : voir plus haut
    with pytest.raises(ValueError, match="ffmpeg manque"):
        dictee.transcrire(b"du son", "audio/webm")


def test_les_embeddings_gardent_l_ordre_et_le_nom_des_vecteurs(g, sens, tmp_path, monkeypatch):
    _, emb = sens
    monkeypatch.setattr(sens_mod, "INACTIVITE", (1, 3600))
    a = g.outils.annexes
    assert a.disponibles()["embeddings"] is False and "pas installée" in emb.manque()
    poser_embeddings(emb, tmp_path)
    emb.regler(inactivite_s=1)
    assert a.disponibles()["embeddings"] is True and a.config("embeddings")["modele"] == NOM_VECTEURS
    assert a.question("café").startswith("Instruct: Given a search query") and a.question("café").endswith("\nQuery: café")
    assert not a.en_ligne("embeddings")
    a.demarrer_en_fond("embeddings")                                             # la recherche par mots-clés suffit pendant ce temps
    fin = time.monotonic() + 15
    while time.monotonic() < fin and not a.en_ligne("embeddings"):
        time.sleep(0.2)
    assert a.en_ligne("embeddings")
    assert a.embeddings(["a", "bbb"]) == [[1.0, 1.0], [3.0, 1.0]]               # le faux serveur les rend à l'envers : l'ordre est remis
    assert requetes(emb.modele()) == [{"model": "embeddings", "input": ["a", "bbb"], "pooling": "last", "device": "none"}]
    assert attendre_arret(emb.service) and not a.en_ligne("embeddings")


def test_modeles_yaml_reste_prioritaire(g, sens, tmp_path):
    dictee, emb = sens
    poser_dictee(dictee)
    poser_embeddings(emb, tmp_path)
    a = g.outils.annexes
    assert a.config("transcription")["gere"] and a.config("embeddings")["gere"]
    a.fichier.write_text('transcription: {url: "http://127.0.0.1:9", modele: "whisper"}\nembeddings: {url: "http://127.0.0.1:9", modele: "mien"}\n', encoding="utf-8")
    assert a.config("transcription") == {"url": "http://127.0.0.1:9", "modele": "whisper"} and a.config("embeddings")["modele"] == "mien"
    assert a._gere("transcription") is None and a._gere("embeddings") is None


def test_reglages_refuses(sens):
    dictee, emb = sens
    for faux in ({"inactivite_s": 5}, {"inconnu": 1}, {"instruction": "x"}):
        with pytest.raises(ValueError):
            dictee.regler(**faux)
    assert emb.regler(instruction="Retrouve la note")["instruction"] == "Retrouve la note"
    assert dictee.regler(langue="en", actif=None)["langue"] == "en"


def archive(nom: str, contenu: str) -> bytes:
    s = io.BytesIO()
    with tarfile.open(fileobj=s, mode="w:gz") as t:
        octets = (f"#!{sys.executable}\n" + (ICI / contenu).read_text(encoding="utf-8")).encode()
        info = tarfile.TarInfo(nom)
        info.size, info.mode = len(octets), 0o755
        t.addfile(info, io.BytesIO(octets))
    return s.getvalue()


@pytest.mark.skipif(WINDOWS, reason="archives et faux programmes Linux : le .exe d'un faux ne peut pas être un script")
def test_installation_de_la_dictee_puis_transcription(g, sens, monkeypatch):
    dictee, _ = sens
    monkeypatch.setattr(installation, "plateforme", lambda: "linux-x64")
    contenus = {"/whisper.tar.gz": archive("whisper-bin-ubuntu-x64/whisper-server", "faux_sens_server.py"), "/modele.bin": b"m" * 40_000,
                "/ffmpeg.tar.gz": archive("ffmpeg-n8/bin/ffmpeg", "faux_ffmpeg.py")}
    site = Site(contenus)
    try:
        reel = dictee.manifeste()
        fichiers = tuple(dataclasses.replace(f, url=site.url + u, taille=len(contenus[u]), sha256=hashlib.sha256(contenus[u]).hexdigest())
                         for f, u in zip(reel.fichiers, ("/whisper.tar.gz", "/modele.bin", "/ffmpeg.tar.gz")))
        inst = installation.Installations(g.base, g.validations, g.equipe, [dataclasses.replace(reel, fichiers=fichiers)], hotes=("127.0.0.1",))
        e = inst.etat("dictee")
        assert e["etat"] == "absent" and e["plateforme_ok"] and not dictee.pret()
        inst.lancer("dictee")
        attendre(inst, "dictee", {"pret"})
        assert dictee.pret() and dictee.serveur().is_file() and dictee.ffmpeg().endswith("ffmpeg/bin/ffmpeg") and dictee.disponible()
        assert g.outils.annexes.transcrire(b"voix", "audio/webm") == "Bonjour le monde"       # les vrais faux programmes, posés par l'installation
        dictee.regler(actif=False)
    finally:
        site.fermer()


def test_api_sens_et_liste_commune_des_telechargements(g, sens):
    dictee, _ = sens
    g.ia.telechargements["x"] = {"id": "x", "nom": "Qwen3.5 9B", "etat": "en cours", "fait": 400, "total": 1000, "erreur": "", "dossier": "d"}
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
        e = c.get("/api/sens").json()
        assert set(e) == {"dictee", "embeddings"} and e["dictee"]["actif"] is True and e["dictee"]["pret"] is False
        assert e["dictee"]["langue"] == "fr" and e["embeddings"]["installation"]["id"] == "embeddings" and "instruction" in e["embeddings"]
        r = c.post("/api/sens/dictee", json={"langue": "en", "inactivite_s": 60, "inconnu": 1}, headers=H)
        assert r.status_code == 200 and r.json()["langue"] == "en" and r.json()["inactivite_s"] == 60
        assert c.post("/api/sens/dictee", json={"inactivite_s": 1}, headers=H).status_code == 400
        assert c.post("/api/sens/inconnu", json={}, headers=H).status_code == 404
        assert c.post("/api/sens/dictee", json={"actif": False}).status_code in (400, 403)      # sans l'en-tête X-Guilde
        g.outils.installations._ecrire("embeddings", etat="interrompu", erreur="")
        liste = c.get("/api/telechargements").json()["telechargements"]
        modele, outil = [t for t in liste if t["type"] == "modele"], [t for t in liste if t["type"] == "outil"]
        assert [t["id"] for t in modele] == ["x"] and "dossier" not in modele[0] and modele[0]["annuler"]["methode"] == "DELETE"
        assert [t["id"] for t in outil] == ["embeddings"] and outil[0]["etat"] == "interrompu" and outil[0]["reprendre"]["url"] == "/api/installations/embeddings/reprendre"
        assert [t["id"] for t in c.get("/api/ia").json()["telechargements"]] == ["x"]            # l'ancien suivi ne change pas
