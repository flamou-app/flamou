"""Installation à la demande de l'outil modeler_3d_local (Dust 9B + Sand3D) : le manifeste est cohérent, un appel sans
installation pose la carte au lieu de télécharger, et après l'accord l'outil est activé et l'appel de l'agent rejoué.
Aucun téléchargement réel ici : un petit site local sert de faux fichiers."""

import dataclasses
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from guilde import installation, modele_3d, permissions
from guilde.installation import HOTES, Installations
from guilde.modele_3d import FICHIER_GGUF, FICHIER_MMPROJ, REVISION, SOURCE_URL, VERSIONS_SAND3D

from conftest import appel                            # noqa: F401  (fixtures de conftest)
from test_installation import Site, appeler, attendre, attendre_textes


@pytest.fixture
def dust(g, tmp_path, monkeypatch):
    """Dust « d'usine » sur un PC vierge : dossier des modèles vide, pas d'environnement Sand3D."""
    m = g.outils.modele_3d
    dossier = tmp_path / "pc" / "modeles"
    dossier.mkdir(parents=True)
    monkeypatch.setattr(m, "dossier_modeles", lambda: dossier)
    monkeypatch.setattr(m, "_dossiers_modeles_candidats", lambda: [dossier])
    monkeypatch.setattr(m, "trouver_python_sand3d", lambda: venv[0])
    venv = [None]
    permissions.regler_famille(g, "majordome", "3d", False)
    m.dossier = dossier
    m.venv = venv
    return m


def test_le_manifeste_pose_ce_que_l_outil_cherche(dust):
    m = dust.manifeste()
    assert m.id == "dust-3d" and m.outils == ("modeler_3d_local",) and m.licence == modele_3d.LICENCE
    assert m.racine() == dust.dossier.parent
    assert [f.chemin for f in m.fichiers] == [f"modeles/{FICHIER_GGUF}", f"modeles/{FICHIER_MMPROJ}"]
    for f in m.fichiers:
        assert f.url.startswith(f"{SOURCE_URL}/resolve/{REVISION}/") and re.fullmatch(r"[0-9a-f]{64}", f.sha256) and f.taille > 5e8
    assert m.environnement.dossier == "sand3d-venv" and m.environnement.versions == VERSIONS_SAND3D
    assert m.environnement.paquets == ("sand3d==1.7.0",) and m.environnement.essai
    assert "CC BY-NC 4.0" in " ".join(m.mentions) and "pypi.org" in " ".join(m.mentions)
    assert m.plateformes == ("linux-x64", "win32-x64") and m.finaliser == dust.activer
    for cle, f in m.environnement.portable:
        assert installation._hote_autorise(f.url, HOTES) and f.archive and re.fullmatch(r"[0-9a-f]{64}", f.sha256)
        assert "cpython-3.13." in f.url and f.url.endswith("install_only.tar.gz")


def test_pret_des_que_tout_est_la_meme_si_l_outil_n_est_pas_active(g, dust, tmp_path):
    inst, m = g.outils.installations, g.outils.installations.manifeste("dust-3d")
    assert not inst.pret(m)
    (dust.dossier / FICHIER_GGUF).write_bytes(b"x")
    (dust.dossier / FICHIER_MMPROJ).write_bytes(b"x")
    assert not inst.pret(m)                                # il manque encore l'environnement Sand3D
    dust.venv[0] = Path(sys.executable)
    assert inst.pret(m) and not dust.est_active()


def test_la_carte_ne_compte_pas_ce_qui_est_deja_la(g, dust):
    inst = g.outils.installations
    avant = inst.etat("dust-3d")
    (dust.dossier / FICHIER_GGUF).write_bytes(b"x")
    (dust.dossier / FICHIER_MMPROJ).write_bytes(b"x")
    apres = inst.etat("dust-3d")
    assert avant["taille_octets"] - apres["taille_octets"] == modele_3d.TAILLE_GGUF + modele_3d.TAILLE_MMPROJ
    assert [e["libelle"] for e in apres["elements"]][0] != "Fichiers de l'outil (modèles d'IA…)"


def test_appel_sans_installation_pose_la_carte_sans_rien_telecharger(g, dust, monkeypatch):
    monkeypatch.setattr(installation.telechargement, "telecharger", lambda *a, **k: pytest.fail("téléchargement sans accord"))
    monkeypatch.setattr(g.outils.installations, "_python", lambda m: None)
    r = appeler(g, "modeler_3d_local", description="une boîte")
    assert r["en_attente_validation"].startswith("V-")
    v = g.validations.en_attente()[0]
    d = g.validations.details(v["id"])
    assert d["genre"] == "installation" and d["id"] == "dust-3d" and d["nom"] == "Modélisation 3D par code"
    assert "CC BY-NC 4.0" in d["licence"] and d["python_portable"]["necessaire"] or d["plateforme_ok"] is False
    assert d["taille_octets"] > 6.6e9 and not dust.est_active()
    with pytest.raises(ValueError):
        g.decider(v["id"], "toujours")


def test_l_accord_installe_active_l_outil_et_rejoue_l_appel(g, dust, monkeypatch):
    faux = {"/gguf": b"G" * 50_000, "/mmproj": b"M" * 20_000}
    site = Site(faux)
    try:
        reel = dust.manifeste()
        fichiers = (dataclasses.replace(reel.fichiers[0], url=site.url + "/gguf", taille=50_000, sha256=hashlib.sha256(faux["/gguf"]).hexdigest()),
                    dataclasses.replace(reel.fichiers[1], url=site.url + "/mmproj", taille=20_000, sha256=hashlib.sha256(faux["/mmproj"]).hexdigest()))
        manifeste = dataclasses.replace(reel, fichiers=fichiers, environnement=None, plateformes=("linux", "win32"))
        inst = Installations(g.base, g.validations, g.equipe, [manifeste], hotes=("127.0.0.1",))
        inst.apres_installation, inst.donner_a_tous = g.apres_installation, g.donner_outil_a_tous
        g.outils.installations = inst
        dust.venv[0] = Path(sys.executable)                 # l'environnement Sand3D est supposé là : on ne teste pas pip ici
        monkeypatch.setattr(dust, "modeler", lambda **a: {"ok": True, "demande": a["description"]})
        r = appeler(g, "modeler_3d_local", description="une boîte")
        n = int(r["en_attente_validation"][2:])
        assert g.validations.details(n)["genre"] == "installation" and not dust.est_active()
        g.decider(n, "confirmer")
        attendre(inst, "dust-3d", {"pret"})
        fin = time.monotonic() + 10                         # « prêt » se lit sur les fichiers : l'activation suit, un instant après
        while not dust.est_active() and time.monotonic() < fin:
            time.sleep(0.02)
        assert (dust.dossier / FICHIER_GGUF).read_bytes() == faux["/gguf"]
        assert dust.est_active()
        assert '"demande":"une boîte"' in attendre_textes(g, '"demande":"une boîte"')
        assert g.validations.en_attente() == []            # pas de seconde carte « activer » : l'accord d'installation vaut activation
    finally:
        site.fermer()


class Faux:
    """Un faux lanceur : dit quelle version de Python répond à chaque commande."""

    def __init__(self, versions: dict[str, str]):
        self.versions = versions

    def __call__(self, cmd, **options):
        v = self.versions.get(cmd[0])
        return subprocess.CompletedProcess(cmd, 0 if v else 1, (v or "") + "\n", "")


def test_python_312_refuse_pour_sand3d(g, monkeypatch):
    inst = g.outils.installations
    m = g.outils.modele_3d.manifeste()
    monkeypatch.setattr(installation, "_candidats_python", lambda versions: [["/faux/python3.12"], ["/faux/python3.13"]])
    inst._lancer = Faux({"/faux/python3.12": "3 12", "/faux/python3.13": "3 13"})
    assert inst._python(m) == ["/faux/python3.13"]


def test_sans_python_compatible_ni_portable_message_clair(g, dust, monkeypatch):
    inst = g.outils.installations
    monkeypatch.setattr(inst, "_python", lambda m: None)
    monkeypatch.setattr(inst, "_portable", lambda m: None)
    r = appeler(g, "modeler_3d_local", description="une boîte")
    assert "Python 3.11 ou 3.13" in r["erreur"] and "Rien n'a été fait" in r["erreur"]
    assert g.validations.en_attente() == [] and not dust.est_active()
