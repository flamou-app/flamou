"""Outil visage_en_3d (famille 3d, Google GNM) : aide claire quand rien n'est installé, calcul lancé dans un programme à part,
fichiers rangés, joints à la réponse et lisibles dans la bibliothèque. Le vrai calcul GNM n'est pas lancé ici : un petit
programme de remplacement écrit des fichiers factices au même format."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from guilde import bibliotheque, capacites, permissions, visage_3d
from guilde.app import initialiser
from guilde.outils import ContexteTour, FAMILLES
from guilde.visage_3d import FICHIERS, Visage3D

from conftest import appel

FAUX_PROGRAMME = '''
import sys
from pathlib import Path
entree, travail, modeles = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
if "sans-visage" in entree.name:
    print("AUCUN_VISAGE", file=sys.stderr)
    sys.exit(3)
(travail / "visage.glb").write_bytes(b"glTF-faux")
(travail / "visage.obj").write_text("v 0 0 0\\nv 1 0 0\\nv 0 1 0\\nf 1 2 3\\n")
(travail / "visage.json").write_text('{"blendshapes": {"jaw_drop": 0.1}}')
print("avertissement sans importance")
print('RESULTAT:{"images_lues": 1, "visages_trouves": 1, "sommets": 3, "calcul_s": 0.1, "memoire_pic_mo": 12}')
'''


def _ctx(g, agent: str = "majordome") -> ContexteTour:
    f = g.fils.obtenir(f"prive:{agent}")
    return ContexteTour(agent=g.moteur.agent(agent), tour=None, fil=f, portees=g.fils.portees(f, agent))


def _installer(g, tmp_path, monkeypatch):
    """Un faux environnement Python et de faux modèles, au bon endroit ; le programme de calcul est remplacé."""
    modeles = tmp_path / "gnm-modeles"
    for rel in FICHIERS.values():
        (modeles / rel).parent.mkdir(parents=True, exist_ok=True)
        (modeles / rel).write_bytes(b"faux")
    faux = tmp_path / "faux_programme.py"
    faux.write_text(FAUX_PROGRAMME)
    monkeypatch.setattr(visage_3d, "RUNNER", faux)
    monkeypatch.setenv("GUILDE_GNM_MODELES", str(modeles))
    monkeypatch.setenv("GUILDE_GNM_VENV", sys.executable)


def _executer(g, **args) -> dict:
    return json.loads(g.outils.executer("visage_en_3d", json.dumps(args), _ctx(g)))


@pytest.fixture
def sans_installation(monkeypatch, tmp_path):
    monkeypatch.setenv("GUILDE_GNM_MODELES", str(tmp_path / "vide"))
    monkeypatch.setenv("GUILDE_GNM_VENV", str(tmp_path / "pas-de-venv"))


def test_dans_la_famille_3d_avec_des_mots_simples_et_sans_validation():
    assert "visage_en_3d" in FAMILLES["3d"]
    nom, phrase = capacites.DESCRIPTIONS_OUTILS["visage_en_3d"]
    assert nom == "Transformer un visage en tête 3D" and phrase.endswith(".")
    assert not capacites.est_sensible_outil("visage_en_3d")      # il travaille en local : aucun envoi, achat ni suppression


def test_sans_installation_dit_ce_qui_manque_et_quoi_faire(sans_installation, g):
    initialiser(g, "majordome")
    permissions.regler_famille(g, "majordome", "3d", True)
    r = _executer(g, fichier="abcdef012345")
    assert "en_attente_validation" not in r                      # pas de carte : rien à valider, l'outil explique
    assert "pas encore installé" in r["erreur"] and "docs/VISAGE-3D.md" in r["erreur"]
    assert "environnement Python" in r["erreur"] and "gmr_head" in r["erreur"]
    assert "sans ton accord" in r["erreur"]
    assert Visage3D(g.cfg.donnees).etat()["pret"] is False


def test_sans_la_famille_3d_l_agent_n_a_pas_l_outil(g, tmp_path, monkeypatch):
    _installer(g, tmp_path, monkeypatch)
    initialiser(g, "majordome")
    assert "erreur" in _executer(g, fichier="abcdef012345")
    permissions.regler_famille(g, "majordome", "3d", True)
    assert "visage_en_3d" in g.outils.noms_outils("majordome")


def test_une_photo_jointe_devient_une_tete_3d_rangee_et_jointe(g, tmp_path, monkeypatch):
    _installer(g, tmp_path, monkeypatch)
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))          # un dossier à nous : pas de reste d'un autre essai dans /tmp
    permissions.regler_famille(g, "majordome", "3d", True)
    photo = g.outils.pieces.ajouter("portrait.jpg", "image/jpeg", b"\xff\xd8photo")
    ctx = _ctx(g)
    r = json.loads(g.outils.executer("visage_en_3d", json.dumps({"fichier": photo["id"], "nom": "Mon portrait"}), ctx))
    assert "erreur" not in r, r
    assert [f["format"] for f in r["fichiers"]] == ["glb", "obj", "json"]
    for f in r["fichiers"]:
        chemin = g.cfg.donnees / "partage" / "3d" / Path(f["chemin"]).name
        assert chemin.is_file() and chemin.name.startswith("mon-portrait-")
        assert g.outils.pieces.fichier(f["piece"]).read_bytes() == chemin.read_bytes()
    assert r["sommets"] == 3 and r["memoire_pic_mo"] == 12 and "duree_s" in r and "aucune" in r["texture"]
    assert [p["id"] for p in ctx.pieces_produites] == [f["piece"] for f in r["fichiers"]]
    assert not list((tmp_path / "temp").glob("flamou-gnm-*"))     # le dossier de travail est nettoyé


def test_fichier_du_dossier_partage_et_erreurs_claires(g, tmp_path, monkeypatch):
    _installer(g, tmp_path, monkeypatch)
    permissions.regler_famille(g, "majordome", "3d", True)
    partage = g.cfg.donnees / "partage"
    partage.mkdir(parents=True, exist_ok=True)
    (partage / "film.mp4").write_bytes(b"video")
    (partage / "sans-visage.png").write_bytes(b"png")
    (partage / "notes.txt").write_bytes(b"texte")
    assert "erreur" not in _executer(g, fichier="film.mp4")
    assert "aucun visage" in _executer(g, fichier="sans-visage.png")["erreur"]
    assert "photos" in _executer(g, fichier="notes.txt")["erreur"]
    assert "introuvable" in _executer(g, fichier="absent.jpg")["erreur"]
    assert "introuvable" in _executer(g, fichier="000000000000")["erreur"]
    assert "quelle photo" in _executer(g, fichier="")["erreur"]


def test_calcul_trop_long_arrete_avec_un_message_clair(g, tmp_path, monkeypatch):
    _installer(g, tmp_path, monkeypatch)
    permissions.regler_famille(g, "majordome", "3d", True)

    def trop_long(cmd, **options):
        raise subprocess.TimeoutExpired(cmd, options["timeout"])
    g.outils.visage_3d._lancer = trop_long
    photo = g.outils.pieces.ajouter("portrait.jpg", "image/jpeg", b"x")
    assert "minutes" in _executer(g, fichier=photo["id"])["erreur"]


def test_les_fichiers_crees_sont_dans_la_bibliotheque_de_l_agent(g, faux, tmp_path, monkeypatch):
    _installer(g, tmp_path, monkeypatch)
    permissions.regler_famille(g, "majordome", "3d", True)
    photo = g.outils.pieces.ajouter("portrait.jpg", "image/jpeg", b"\xff\xd8photo")
    faux.repondre = lambda msgs, o: (
        {"role": "assistant", "content": "", "tool_calls": [appel("visage_en_3d", fichier=photo["id"])]}
        if msgs[-1]["role"] == "user" else {"role": "assistant", "content": "Voilà ta tête 3D et ses expressions."})
    g.equipe.publier("prive:majordome", "utilisateur", "Fais-moi une tête 3D de ce visage")
    g.base.x("UPDATE file SET etat='fini' WHERE agent='majordome'")
    g.moteur.tour("majordome", "prive:majordome")
    elements = bibliotheque.lister(g, "majordome", "fichier")["elements"]
    noms = sorted(e["nom"].rsplit(".", 1)[-1] for e in elements if e["auteur"] == "agent:majordome")
    assert noms == ["glb", "json", "obj"]
    assert all(e["url"].startswith("/api/pieces/") for e in elements)


@pytest.mark.parametrize("windows, relatif", [(False, ("bin", "python")), (True, ("Scripts", "python.exe"))])
def test_le_python_de_l_outil_se_cherche_selon_le_systeme(g, tmp_path, monkeypatch, windows, relatif):
    """Un environnement Python s'appelle bin/python sous Linux et Mac, Scripts\\python.exe sous Windows."""
    venv = tmp_path / "gnm-venv"
    (venv.joinpath(*relatif)).parent.mkdir(parents=True)
    venv.joinpath(*relatif).write_bytes(b"")
    monkeypatch.setattr(visage_3d.systeme, "WINDOWS", windows)
    monkeypatch.setenv("GUILDE_GNM_VENV", str(venv))
    assert Visage3D(g.cfg.donnees).trouver_python() == venv.joinpath(*relatif)
    monkeypatch.setattr(visage_3d.systeme, "WINDOWS", not windows)      # l'autre système : pas le bon programme, donc rien
    assert Visage3D(g.cfg.donnees).trouver_python() is None


def test_l_etat_est_expose_a_l_interface(sans_installation, g):
    etat = g.outils.visage_3d.etat()
    assert etat["pret"] is False and len(etat["manque"]) == len(FICHIERS) + 1
    assert "Apache" in etat["licence"] and "gmr-v4" in etat["sources"]

