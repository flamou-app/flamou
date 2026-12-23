"""Installation à la demande de l'outil visage_en_3d (Google GNM) : le manifeste est cohérent avec ce que l'outil attend, et un appel
sans installation pose la carte au lieu d'échouer. Aucun téléchargement n'a lieu ici (le vrai essai se fait à la main, voir
docs/INSTALLATION-OUTILS.md)."""

import json
import re
from urllib.parse import urlparse

import pytest

from guilde import installation, permissions, visage_3d
from guilde.installation import HOTES
from guilde.outils import ContexteTour
from guilde.visage_3d import FICHIERS, MODELES, PYTHON_PORTABLE


@pytest.fixture
def sans_reglages_gnm(monkeypatch):
    monkeypatch.delenv("GUILDE_GNM_MODELES", raising=False)
    monkeypatch.delenv("GUILDE_GNM_VENV", raising=False)


def manifeste(g):
    return g.outils.installations.manifeste("gnm")


def test_le_manifeste_pose_exactement_ce_que_l_outil_cherche(sans_reglages_gnm, g):
    m, v = manifeste(g), g.outils.visage_3d
    assert m.outils == ("visage_en_3d",) and m.racine() == v._racine() and m.licence == visage_3d.LICENCE
    assert {f"{d}/{c}" for d, c, _, _ in MODELES} == set(FICHIERS.values())
    chemins = {f.chemin for f in m.fichiers if not f.archive}
    assert chemins == {"gnm-modeles/" + rel for rel in FICHIERS.values()}
    assert (m.racine() / "gnm-modeles" / "gnm-v4/v4_0/gnm_head.npz") == v.dossier_modeles() / "gnm-v4/v4_0/gnm_head.npz"
    assert m.environnement.dossier == "gnm-venv" and "gnm-depot" in [f.chemin for f in m.fichiers if f.archive]


def test_adresses_empreintes_et_tailles_sont_figees(sans_reglages_gnm, g):
    m = manifeste(g)
    tout = list(m.fichiers) + [p for _, p in m.environnement.portable]
    for f in tout:
        assert urlparse(f.url).hostname in HOTES and f.url.startswith("https://")
    for f in m.fichiers:
        if "huggingface.co" in f.url:
            assert re.search(r"/resolve/[0-9a-f]{40}/", f.url) and re.fullmatch(r"[0-9a-f]{64}", f.sha256) and f.taille > 0
    depot = next(f for f in m.fichiers if f.archive)
    assert re.search(r"/archive/[0-9a-f]{40}\.zip$", depot.url) and depot.sha256 == "" and depot.poids > 0
    assert 1.9e9 < sum(t for _, _, t, _ in MODELES) < 2.1e9
    assert {cle for cle, _ in m.environnement.portable} == {"linux-x64", "linux-arm64", "win32-x64", "win32-arm64"}
    for _, p in m.environnement.portable:
        assert re.fullmatch(r"[0-9a-f]{64}", p.sha256) and p.archive and p.taille > 40e6 and p.chemin == "python-portable"
    assert len(PYTHON_PORTABLE) == 4 and m.environnement.versions == ((3, 12), (3, 13))


def test_pret_suit_ce_que_l_outil_trouve(sans_reglages_gnm, g, tmp_path, monkeypatch):
    inst, m = g.outils.installations, manifeste(g)
    assert not inst.pret(m)
    monkeypatch.setattr(g.outils.visage_3d, "manquants", lambda: [])
    assert inst.pret(m)
    g.base.ecrire_etat("installation:gnm", {"etat": "interrompu"})       # une installation coupée n'est jamais « prête »
    assert not inst.pret(m)


def test_pas_de_manifeste_quand_l_utilisateur_a_range_l_outil_lui_meme(monkeypatch, g):
    monkeypatch.setenv("GUILDE_GNM_VENV", "/ailleurs")
    assert g.outils.visage_3d.manifeste() is None


def test_appel_sans_installation_pose_la_carte_sans_rien_telecharger(sans_reglages_gnm, g, monkeypatch):
    permissions.regler_famille(g, "majordome", "3d", False)
    monkeypatch.setattr(g.outils.installations, "_python", lambda m: None)         # aucun Python 3.12 ou 3.13 sur ce PC
    monkeypatch.setattr(installation.telechargement, "telecharger", lambda *a, **k: pytest.fail("téléchargement sans accord"))
    f = g.fils.obtenir("prive:majordome")
    ctx = ContexteTour(agent=g.moteur.agent("majordome"), tour=None, fil=f, portees=g.fils.portees(f, "majordome"))
    r = json.loads(g.outils.executer("visage_en_3d", json.dumps({"fichier": "photo.jpg"}), ctx))
    assert r["en_attente_validation"].startswith("V-")
    v = g.validations.en_attente()[0]
    d = g.validations.details(v["id"])
    assert d["genre"] == "installation" and d["id"] == "gnm" and d["nom"] == "Transformer un visage en tête 3D"
    assert d["licence"].startswith("Apache 2.0") and "Go" in d["taille_texte"] and d["plateforme_ok"]
    assert d["python_portable"]["necessaire"] and "Python officiel portable" in d["python_portable"]["phrase"]
    assert "pypi.org" in " ".join(d["mentions"]) and "Python portable" in v["resume"]
    assert d["taille_octets"] > 5.4e9 and not g.outils.installations.manifeste("gnm").racine().joinpath("gnm-venv").exists()

