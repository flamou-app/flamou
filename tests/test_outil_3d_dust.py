"""Famille d'outils 3d et outil local Dust 9B (Sand3D) : validation unique d'installation, persistance,
détection des fichiers déjà présents, extraction de script et export 3D réel."""

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde.app import initialiser
from guilde.modele_3d import (
    FICHIER_GGUF,
    FICHIER_MMPROJ,
    LICENCE,
    MODELE_NOM,
    SOURCE_URL,
    Modele3D,
    extraire_code_sand3d,
)
from guilde.outils import ContexteTour, FAMILLES, LIBELLES_FAMILLES
from guilde import permissions
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}
FENCE = chr(96) * 3

FAUX_SCRIPT_GLB = (
    "from pathlib import Path\n"
    "import sand3d\n"
    'Path("modele.glb").write_bytes(b"glTF\\x02\\x00\\x00\\x00faux-glb")\n'
)

VRAI_SCRIPT_SAND3D = """import sand3d
root = sand3d.box("cube", 0.04, 0.03, 0.02)
sand3d.export(root, "modele.glb")
"""


def _ctx(g, agent: str, fil: str | None = None) -> ContexteTour:
    f = g.fils.obtenir(fil or f"prive:{agent}")
    return ContexteTour(agent=g.moteur.agent(agent), tour=None, fil=f, portees=g.fils.portees(f, agent))


def _preparer_fichiers_locaux(tmp_path: Path, g, fake_python: bool = True) -> dict:
    """Crée de faux fichiers Dust + venv Sand3D dans tmp_path et configure Modele3D dessus."""
    dossier = tmp_path / "modeles_locaux"
    dossier.mkdir(parents=True, exist_ok=True)
    gguf = dossier / FICHIER_GGUF
    mmproj = dossier / FICHIER_MMPROJ
    gguf.write_bytes(b"GGUF-faux")
    mmproj.write_bytes(b"MMPROJ-faux")

    venv_py = Path(sys.executable) if fake_python else g.outils.modele_3d.trouver_python_sand3d()
    g.outils.modele_3d._ecrire({
        "active": False,
        "modele": str(gguf),
        "mmproj": str(mmproj),
        "venv_sand3d": str(venv_py),
    })
    return {"dossier": dossier, "gguf": gguf, "mmproj": mmproj, "venv_py": venv_py}


def test_famille_3d_dans_permissions_et_outils(g, monkeypatch):
    assert "3d" in FAMILLES and "modeler_3d_local" in FAMILLES["3d"]
    assert "pieces_imprimees" in FAMILLES["3d"]
    assert "3d" in LIBELLES_FAMILLES

    initialiser(g, "majordome")
    t0 = permissions.tableau(g)
    familles_maj = {f["nom"]: f for f in t0["agents"][0]["acces"]["famille"]}
    assert "3d" in familles_maj and familles_maj["3d"]["acces"] is False

    # Outil pas encore installé : même sans la famille 3d, l'appel pose la carte d'installation (rien n'est exécuté).
    carte = json.loads(g.outils.executer("modeler_3d_local", json.dumps({"description": "un cube"}), _ctx(g, "majordome")))
    assert carte["en_attente_validation"].startswith("V-")
    # Installé : sans la famille 3d, l'agent ne peut pas appeler modeler_3d_local.
    monkeypatch.setattr(g.outils.installations, "pret", lambda m: True)
    refus = json.loads(g.outils.executer("modeler_3d_local", json.dumps({"description": "un cube"}), _ctx(g, "majordome")))
    assert "erreur" in refus

    # Une fois la famille 3d donnée, l'outil apparaît dans ses définitions.
    permissions.regler_famille(g, "majordome", "3d", True)
    noms = g.outils.noms_outils("majordome")
    assert "modeler_3d_local" in noms and "pieces_imprimees" in noms
    t1 = permissions.tableau(g)
    familles_maj1 = {f["nom"]: f for f in t1["agents"][0]["acces"]["famille"]}
    assert familles_maj1["3d"]["acces"] is True


def test_validation_unique_refus_puis_acceptation_persistante(g, tmp_path, monkeypatch):
    initialiser(g, "majordome")
    initialiser(g, "specialiste-3d")
    permissions.regler_famille(g, "majordome", "3d", True)
    permissions.regler_famille(g, "specialiste", "3d", True)

    _preparer_fichiers_locaux(tmp_path, g, fake_python=True)

    # Le faux script ne doit pas importer le vrai sand3d s'il n'est pas dans sys.executable
    script_test = (
        "from pathlib import Path\n"
        "# sand3d mock\n"
        'Path("modele.glb").write_bytes(b"glTF\\x02\\x00\\x00\\x00cube-test")\n'
    )
    appels_gen = []
    g.outils.modele_3d._generateur = lambda desc, fmt, imgs: (
        appels_gen.append((desc, fmt)) or f"{FENCE}python\n{script_test}{FENCE}"
    )

    # 1er appel : crée une carte de validation d'installation, rien n'est exécuté ni activé.
    r1 = json.loads(g.outils.executer(
        "modeler_3d_local",
        json.dumps({"description": "Un support de téléphone incliné à 60 degrés", "nom": "support"}),
        _ctx(g, "majordome"),
    ))
    assert r1["en_attente_validation"].startswith("V-")
    assert not g.outils.modele_3d.est_active()
    assert appels_gen == []

    v = g.validations.en_attente()[0]
    details = g.validations.details(v["id"])
    assert details["genre"] == "installation_3d"
    assert details["modele"] == MODELE_NOM
    assert details["source"] == SOURCE_URL
    assert details["licence"] == LICENCE
    assert details["deja_presents"] is True
    assert "CC BY-NC 4.0" in v["resume"]

    # « toujours » et « modifier » ne sont pas permis sur cette carte.
    with pytest.raises(ValueError):
        g.decider(v["id"], "toujours")
    with pytest.raises(ValueError):
        g.decider(v["id"], "modifier", {"nom": "autre"})

    # Refus : rien n'est installé ni activé.
    ref = g.decider(v["id"], "refuser")
    assert ref["etat"] == "refusee"
    assert not g.outils.modele_3d.est_active()
    assert appels_gen == []

    # Nouvelle demande puis acceptation : détection sans re-téléchargement, activation permanente et exécution.
    r2 = json.loads(g.outils.executer(
        "modeler_3d_local",
        json.dumps({"description": "Une boîte 80x50x30 mm", "nom": "boite"}),
        _ctx(g, "majordome"),
    ))
    vid = int(r2["en_attente_validation"].split("-")[1])
    acc = g.decider(vid, "confirmer")
    assert acc["etat"] == "confirmee"
    assert g.outils.modele_3d.est_active() is True

    res = json.loads(acc["resultat"])
    assert res["ok"] is True
    assert res["installation"]["deja_presents"] is True
    assert res["installation"]["active_famille_3d"] is True
    assert Path(res["fichier_3d"]).is_file()
    assert Path(res["script_py"]).is_file()
    assert len(appels_gen) == 1

    # Appel suivant par un AUTRE agent ayant la famille 3d : direct, sans aucune carte de validation !
    r3 = json.loads(g.outils.executer(
        "modeler_3d_local",
        json.dumps({"description": "Un porte-stylo hexagonal", "nom": "porte-stylo"}),
        _ctx(g, "specialiste"),
    ))
    assert r3["ok"] is True
    assert "en_attente_validation" not in r3
    assert g.validations.en_attente() == []
    assert Path(r3["fichier_3d"]).is_file()
    assert len(appels_gen) == 2


def test_activer_dit_ce_qui_manque_et_ne_telecharge_rien(tmp_path, monkeypatch):
    donnees = tmp_path / "donnees"
    donnees.mkdir()
    vide = tmp_path / "modeles_vides"
    vide.mkdir()
    m = Modele3D(donnees)
    monkeypatch.setattr(m, "dossier_modeles", lambda: vide)
    monkeypatch.setattr(m, "_dossiers_modeles_candidats", lambda: [vide])
    monkeypatch.setattr(m, "trouver_python_sand3d", lambda: None)
    with pytest.raises(ValueError, match="le modèle, le fichier de vision, l'environnement Sand3D"):
        m.activer()
    assert not m.est_active()
    (vide / FICHIER_GGUF).write_bytes(b"x")
    (vide / FICHIER_MMPROJ).write_bytes(b"x")
    monkeypatch.setattr(m, "trouver_python_sand3d", lambda: Path(sys.executable))
    res = m.activer()
    assert res["active"] is True and res["telecharges"] == [] and m.est_active()


def test_extraire_code_sand3d():
    brut = f"<think>je réfléchis</think>\nVoici :\n{FENCE}python\nimport sand3d\nroot = sand3d.box(1, 1, 1)\n{FENCE}"
    assert extraire_code_sand3d(brut).startswith("import sand3d")
    assert extraire_code_sand3d("import sand3d\nsand3d.export(sand3d.box(1,1,1), 'a.glb')").startswith("import sand3d")
    with pytest.raises(ValueError):
        extraire_code_sand3d("Bonjour, je n'ai pas écrit de code.")


@pytest.mark.skipif(
    Modele3D(Path("/tmp")).trouver_python_sand3d() is None,
    reason="venv sand3d/bpy absent sur cette machine",
)
def test_execution_reelle_sand3d_export_glb(tmp_path):
    """Preuve réelle : exécute un script Sand3D dans sand3d-venv et vérifie le fichier GLB produit."""
    m = Modele3D(tmp_path / "donnees")
    sortie = tmp_path / "sortie" / "cube.glb"
    res = m.executer_sand3d(VRAI_SCRIPT_SAND3D, sortie)
    p = Path(res["fichier_3d"])
    assert p.is_file() and p.stat().st_size > 100
    assert p.read_bytes()[:4] == b"glTF"
    assert Path(res["script_py"]).read_text(encoding="utf-8") == VRAI_SCRIPT_SAND3D


def test_api_permissions_et_outils_3d(g):
    initialiser(g, "majordome")
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
        etat = c.get("/api/outils-3d").json()
        assert etat["active"] is False
        assert etat["modele_nom"] == MODELE_NOM
        perms = c.get("/api/permissions").json()
        familles = [f["nom"] for f in perms["agents"][0]["acces"]["famille"]]
        assert "3d" in familles

