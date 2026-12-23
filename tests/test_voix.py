"""Voix locale OmniVoice : le choix de la qualité selon la carte graphique, le manifeste d'installation (licences copiées mot pour
mot, fichiers figés), la lecture phrase par phrase avec un faux tts-server, l'arrêt après inactivité, et l'API. Aucun vrai modèle
n'est téléchargé ni lancé ici."""

import dataclasses
import hashlib
import io
import json
import re
import shutil
import time
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde import installation, systeme, voix as voix_mod
from guilde.installation import HOTES
from guilde.voix import MENTION_HIGGS, NOTICES, QUANTS, REVISION, bout_a_bout, choisir_quant, phrases
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

from conftest import faux_programme
from test_installation import Site, attendre

H = {"X-Guilde": "1"}
GO = 1 << 30
MIO = 1 << 20


def wav(frames: int, valeur: bytes = b"\1\0") -> bytes:
    s = io.BytesIO()
    with wave.open(s, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
        w.writeframes(valeur * frames)
    return s.getvalue()


def test_la_qualite_suit_la_carte_graphique():
    assert choisir_quant([])[0] == "Q4_K_M"
    assert choisir_quant([{"memoire": 12 * GO, "vram_libre": 9000 * MIO}])[0] == "Q8_0"
    q, raison = choisir_quant([{"memoire": 12 * GO, "vram_libre": 900 * MIO}])
    assert q == "Q4_K_M" and "900 Mio" in raison and "occupe" in raison
    assert choisir_quant([{"memoire": 4 * GO}])[0] == "Q4_K_M" and choisir_quant([{"memoire": 16 * GO}])[0] == "Q8_0"
    assert choisir_quant([{"memoire": 4 * GO, "vram_libre": 3 * GO}, {"memoire": 24 * GO, "vram_libre": 20 * GO}])[0] == "Q8_0"


def test_phrases_et_morceaux():
    assert phrases("Bonjour. Comment vas-tu ? Très bien !\nEt toi…") == ["Bonjour.", "Comment vas-tu ?", "Très bien !", "Et toi…"]
    long = ("mot " * 300).strip()
    morceaux = phrases(long)
    assert len(morceaux) >= 3 and all(len(m) <= voix_mod.PHRASE_MAX for m in morceaux) and " ".join(morceaux) == long
    assert phrases("   ...  ") == [] and phrases("") == []


def test_bout_a_bout_ajoute_une_pause():
    a, b = wav(2400), wav(4800)
    with wave.open(io.BytesIO(bout_a_bout([a, b])), "rb") as w:
        assert w.getframerate() == 24000 and w.getnframes() == 2400 + 4800 + int(voix_mod.PAUSE_S * 24000)
    with pytest.raises(ValueError):
        autre = io.BytesIO()
        with wave.open(autre, "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
            w.writeframes(b"\0\0" * 10)
        bout_a_bout([a, autre.getvalue()])


@pytest.fixture
def voix(g, tmp_path, monkeypatch):
    monkeypatch.setattr(systeme, "dossier_programme", lambda: tmp_path / "programme")
    monkeypatch.delenv("GUILDE_TTS_SERVEUR", raising=False)
    v = g.outils.voix
    v._cartes = lambda: [{"memoire": 12 * GO, "vram_libre": 8000 * MIO}]
    return v


def poser_serveur(voix, tmp_path) -> Path:
    exe = faux_programme(voix.serveur(), "faux_tts_server.py")
    if exe != voix.serveur():                                                  # Windows : le faux est un .cmd, pas le .exe attendu
        voix.serveur = lambda: exe
    return exe


def poser_modeles(voix, quant="Q8_0"):
    for f in voix._modeles(quant):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")


def test_le_manifeste_fige_les_fichiers_et_copie_les_licences(voix):
    m = voix.manifeste()
    assert m.id == "omnivoice" and m.outils == () and m.racine() == voix.racine() and "CC-BY-NC 4.0" in m.licence
    assert [f.chemin for f in m.fichiers] == ["modeles/omnivoice-base-Q8_0.gguf", "modeles/omnivoice-tokenizer-Q8_0.gguf"]
    for f in m.fichiers:
        assert f.url.startswith(f"https://huggingface.co/Serveurperso/OmniVoice-GGUF/resolve/{REVISION}/") and f.url.endswith(Path(f.chemin).name)
        assert installation._hote_autorise(f.url, HOTES) and re.fullmatch(r"[0-9a-f]{64}", f.sha256) and f.taille > 2e8
    assert sum(f.taille for f in m.fichiers) == sum(t for t, _ in QUANTS["Q8_0"])
    texte = "\n".join(m.mentions)
    assert MENTION_HIGGS in texte and all(n in texte for n in NOTICES) and "CC-BY-NC 4.0" in texte and "MIT" in texte
    assert MENTION_HIGGS.startswith("Built with Higgs Materials licensed from Boson AI USA, Inc.") and MENTION_HIGGS.endswith("based on Meta Llama 3")
    assert 'All Right Reserved". based on' in MENTION_HIGGS          # la faute de l'original est gardée : c'est une copie mot pour mot
    voix._cartes = lambda: [{"memoire": 12 * GO, "vram_libre": 700 * MIO}]
    assert [Path(f.chemin).name for f in voix.manifeste().fichiers] == ["omnivoice-base-Q4_K_M.gguf", "omnivoice-tokenizer-Q4_K_M.gguf"]


def test_sans_le_programme_de_voix_la_carte_dit_ce_qui_bloque(g, voix):
    e = g.outils.installations.etat("omnivoice")
    assert e["plateforme_ok"] is False and "tts-server" in e["raison_si_non"] and "docs/VOIX.md" in e["raison_si_non"]
    with pytest.raises(ValueError, match="tts-server"):
        g.outils.installations.lancer("omnivoice")


def test_desactivee_par_defaut_et_pas_activable_sans_installation(voix, tmp_path):
    assert voix.config()["actif"] is False and not voix.disponible()
    with pytest.raises(ValueError, match="pas installée"):
        voix.regler(actif=True)
    poser_serveur(voix, tmp_path)
    with pytest.raises(ValueError, match="pas installée"):
        voix.regler(actif=True)                                            # le programme est là, pas les modèles
    poser_modeles(voix)
    assert voix.regler(actif=True)["actif"] is True and voix.disponible()
    for faux in ({"quant": "Q2"}, {"inactivite_s": 5}, {"langue": " "}, {"inconnu": 1}):
        with pytest.raises(ValueError):
            voix.regler(**faux)


def test_lecture_phrase_par_phrase_puis_arret_apres_inactivite(g, voix, tmp_path, monkeypatch):
    monkeypatch.setattr(voix_mod, "INACTIVITE", (1, 3600))
    poser_serveur(voix, tmp_path)
    poser_modeles(voix)
    voix.regler(actif=True, inactivite_s=1, langue="French")
    assert not voix.service.en_marche()
    audio, mime = g.outils.annexes.synthese("Bonjour tout le monde. Comment vas-tu ? Très bien !")
    assert mime == "audio/wav" and voix.service.en_marche()
    with wave.open(io.BytesIO(audio), "rb") as w:
        assert w.getnframes() == 3 * 4800 + 2 * int(voix_mod.PAUSE_S * 24000)
    requetes = [json.loads(x) for x in Path(str(voix._modeles("Q8_0")[0]) + ".requetes").read_text(encoding="utf-8").splitlines()]
    assert [r["input"] for r in requetes] == ["Bonjour tout le monde.", "Comment vas-tu ?", "Très bien !"]
    assert all(r["language"] == r["lang"] == "French" and r["format"] == "wav" and r["codec"].endswith("tokenizer-Q8_0.gguf") for r in requetes)
    fin = time.monotonic() + 15
    while time.monotonic() < fin and voix.service.en_marche():
        time.sleep(0.2)
    assert not voix.service.en_marche()                                    # rendue après 1 s sans demande
    g.outils.annexes.synthese("Encore une phrase.")
    assert voix.service.en_marche()                                        # elle se relance à la demande
    voix.regler(actif=False)
    assert not voix.service.en_marche()                                    # désactiver arrête le programme tout de suite


def test_la_voix_n_est_pas_choisie_tant_qu_elle_est_desactivee(g, voix, tmp_path):
    poser_serveur(voix, tmp_path)
    poser_modeles(voix)
    assert g.outils.annexes.disponibles()["synthese"] is False
    voix.regler(actif=True)
    assert g.outils.annexes.disponibles()["synthese"] is True
    voix.regler(actif=False)
    assert g.outils.annexes.disponibles()["synthese"] is False


def test_installation_des_modeles_puis_activation_par_l_utilisateur(g, voix, tmp_path):
    poser_serveur(voix, tmp_path)
    quant = "Q8_0"
    contenus = {f"/{n}": bytes([i]) * 40_000 for i, n in enumerate((f"omnivoice-base-{quant}.gguf", f"omnivoice-tokenizer-{quant}.gguf"), 1)}
    site = Site(contenus)
    try:
        reel = voix.manifeste()
        fichiers = tuple(dataclasses.replace(f, url=site.url + "/" + Path(f.chemin).name, taille=40_000,
                                             sha256=hashlib.sha256(contenus["/" + Path(f.chemin).name]).hexdigest()) for f in reel.fichiers)
        inst = installation.Installations(g.base, g.validations, g.equipe, [dataclasses.replace(reel, fichiers=fichiers)], hotes=("127.0.0.1",))
        assert inst.etat("omnivoice")["plateforme_ok"] and inst.etat("omnivoice")["etat"] == "absent"
        inst.lancer("omnivoice")                                           # le clic de l'utilisateur sur la carte
        attendre(inst, "omnivoice", {"pret"})
        assert voix.pret() and voix.config()["actif"] is False             # installée, mais pas activée pour autant
        assert voix.regler(actif=True)["actif"] is True
    finally:
        site.fermer()


def test_api_omnivoice(g, voix, tmp_path):
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
        e = c.get("/api/voix/omnivoice").json()
        assert e["actif"] is False and e["pret"] is False and e["quant"] == "Q8_0" and "8000 Mio" in e["quant_raison"]
        assert e["installation"]["id"] == "omnivoice" and e["installation"]["plateforme_ok"] is False
        assert MENTION_HIGGS in e["mentions"] and c.get("/api/voix").json()["synthese"] is False
        assert c.post("/api/voix/omnivoice", json={"actif": True}, headers=H).status_code == 400
        assert c.post("/api/voix/omnivoice", json={"actif": True}).status_code in (400, 403)      # sans l'en-tête X-Guilde
        poser_serveur(voix, tmp_path)
        poser_modeles(voix)
        r = c.post("/api/voix/omnivoice", json={"actif": True, "quant": "Q4_K_M", "inactivite_s": 60}, headers=H)
        assert r.status_code == 200 and r.json()["actif"] and r.json()["quant"] == "Q4_K_M" and r.json()["inactivite_s"] == 60
        assert c.get("/api/voix").json()["synthese"] is True
        voix.regler(actif=False)


def test_le_programme_peut_etre_dans_un_dossier_a_part(g, voix, tmp_path, monkeypatch):
    """GUILDE_TTS_SERVEUR : le programme et ses bibliothèques vivent ailleurs ; la carte est alors prête et le dossier est celui du programme."""
    exe = tmp_path / "moteur" / "tts-server"
    exe.parent.mkdir()
    exe.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setenv("GUILDE_TTS_SERVEUR", str(exe))
    assert voix.serveur() == exe and voix.service._dossier() == exe.parent
    assert "tts-server" not in g.outils.installations.etat("omnivoice").get("raison_si_non", "")
