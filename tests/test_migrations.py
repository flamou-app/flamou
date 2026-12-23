"""B4 et B6 : une Guilde d'une version précédente s'ouvre sans rien perdre, se sauvegarde, se restaure et s'efface."""

import json
import os
import shutil
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path

import pytest

from guilde import migrations, sauvegarde, systeme
from guilde.app import ouvrir
from guilde.base import VERSION, Base
from guilde.config import Config

from conftest import lien, rouvrir

ANCIENNES = sorted((Path(__file__).parent / "anciennes-versions").glob("*.zip"))


@pytest.fixture(params=ANCIENNES, ids=lambda f: f.stem)
def ancienne(request, tmp_path):
    d = tmp_path / "donnees"
    with zipfile.ZipFile(request.param) as z:
        z.extractall(d)
    return d


def contenu(d: Path) -> dict:
    """Tous les fichiers hors base et hors git, pour comparer avant et après."""
    return {str(f.relative_to(d)): f.read_bytes() for f in sorted(d.rglob("*"))
            if f.is_file() and not {".git", "sauvegardes"} & set(f.relative_to(d).parts)
            and not f.name.startswith("guilde.sqlite") and f.suffix != ".lock"}


def lignes(d: Path, table: str) -> list:
    with closing(sqlite3.connect(d / "guilde.sqlite")) as cx:
        return cx.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()


def test_chaque_version_s_ouvre_sans_rien_perdre(ancienne, faux):
    avant, textes = sauvegarde.comptes(ancienne / "guilde.sqlite"), [l[4] for l in lignes(ancienne, "journal")]
    g = ouvrir(Config(donnees=ancienne, url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        apres = sauvegarde.comptes(ancienne / "guilde.sqlite")
        assert {t: n for t, n in avant.items() if apres.get(t, 0) < n} == {}
        assert [l[4] for l in lignes(ancienne, "journal")][:len(textes)] == textes
        assert any("Lyon" in s.texte for s in g.souvenirs.lire("moi")) and any("thé vert" in s.texte for s in g.souvenirs.lire("moi"))
        assert g.equipe.agents() == ["chef", "majordome", "specialiste"]
        assert g.validations.en_attente()[0]["resume"] == "supprimer a.txt"
        assert g.base.un("PRAGMA user_version")[0] == VERSION
        copies = sauvegarde.lister(ancienne)
        assert [c["raison"] for c in copies] == [f"avant-version-{VERSION}"] and copies[0]["version_base"] == 2
        assert (ancienne / "sauvegardes" / copies[0]["fichier"]).stat().st_mode & 0o077 == 0 or os.name == "nt"      # lisible par lui seul
    finally:
        g.fermer()
    Base(ancienne / "guilde.sqlite").fermer()                      # deuxième ouverture : rien à refaire
    assert len(sauvegarde.lister(ancienne)) == 1


def test_retour_arriere(ancienne, faux):
    """La sauvegarde faite avant la mise à niveau rend exactement les données d'avant."""
    fichiers, journal = contenu(ancienne), lignes(ancienne, "journal")
    g = ouvrir(Config(donnees=ancienne, url_llm="http://127.0.0.1:9"), llm=faux)
    g.equipe.publier("prive:majordome", "guilde", "écrit après", cibles=[])
    g.fermer()
    archive = ancienne / "sauvegardes" / sauvegarde.lister(ancienne)[0]["fichier"]
    sauvegarde.restaurer(archive, ancienne)
    apres = contenu(ancienne)
    # .gitignore est complété avant la sauvegarde (les sauvegardes ne doivent pas y entrer) : seule différence permise.
    assert {k: v for k, v in apres.items() if k in fichiers and k != ".gitignore"} == {
        k: v for k, v in fichiers.items() if k != ".gitignore"}
    assert lignes(ancienne, "journal") == journal
    with closing(sqlite3.connect(ancienne / "guilde.sqlite")) as cx:
        assert cx.execute("PRAGMA user_version").fetchone()[0] == 2
    assert archive.exists() and any(c["raison"] == "avant-restauration" for c in sauvegarde.lister(ancienne))


def test_etape_ratee_rien_ne_change(ancienne, faux, monkeypatch):
    fichiers = contenu(ancienne)

    def ratee(base, f):
        f.ecrire(ancienne / "agents" / "majordome" / "fiche.md", "abîmé")
        f.ecrire(ancienne / "neuf.yaml", "x")
        base.cx.execute("UPDATE journal SET auteur='personne'")
        raise ValueError("panne")
    monkeypatch.setattr(migrations, "ETAPES", [*migrations.ETAPES, (VERSION, ratee)])
    avant = [l[2] for l in lignes(ancienne, "journal")]
    with pytest.raises(migrations.MiseANiveauImpossible, match="Rien n'a été changé"):
        Base(ancienne / "guilde.sqlite")
    assert contenu(ancienne) == fichiers and [l[2] for l in lignes(ancienne, "journal")] == avant
    with closing(sqlite3.connect(ancienne / "guilde.sqlite")) as cx:
        assert cx.execute("PRAGMA user_version").fetchone()[0] == 2


def test_etape_qui_perdrait_des_lignes_refusee(ancienne, monkeypatch):
    monkeypatch.setattr(migrations, "ETAPES", [(VERSION, lambda base, f: base.cx.execute("DELETE FROM journal WHERE id=1"))])
    n = len(lignes(ancienne, "journal"))
    with pytest.raises(migrations.MiseANiveauImpossible, match="journal"):
        Base(ancienne / "guilde.sqlite")
    assert len(lignes(ancienne, "journal")) == n


def test_jamais_pendant_que_l_ancienne_version_tourne(ancienne):
    with open(ancienne / ".orchestrateur.lock", "a+") as f:
        systeme.verrouiller(f)
        with pytest.raises(migrations.MiseANiveauImpossible, match="arrête-la"):
            Base(ancienne / "guilde.sqlite")
    assert not (ancienne / "sauvegardes").exists()


def test_base_plus_recente_que_le_programme(cfg, g):
    g.base.x(f"PRAGMA user_version={VERSION + 1}")
    g.fermer()
    with pytest.raises(RuntimeError, match="plus récente"):
        Base(cfg.donnees / "guilde.sqlite")


# --- sauvegarder, restaurer, déplacer, effacer ------------------------------------------------------

def test_sauvegarder_puis_restaurer_ailleurs(cfg, g, faux, tmp_path):
    g.equipe.publier("prive:majordome", "guilde", "à garder", cibles=[])
    g.souvenirs.ajouter("moi", "fait", "Aime la voile", "agent:majordome")
    (cfg.donnees / "copies" / "projet").mkdir(parents=True)
    (cfg.donnees / "copies" / "projet" / "gros.bin").write_bytes(b"0" * 1000)
    z = sauvegarde.sauvegarder(cfg.donnees, tmp_path / "ma-guilde.zip")       # pendant qu'elle tourne
    noms = zipfile.ZipFile(z).namelist()
    assert not [n for n in noms if n.startswith(("copies", "sauvegardes")) or n.endswith((".lock", "-wal", "-shm"))]
    ailleurs = tmp_path / "autre-pc" / "donnees"
    sauvegarde.restaurer(z, ailleurs)
    g2 = ouvrir(Config(donnees=ailleurs, url_llm="http://127.0.0.1:9"), llm=faux)
    assert g2.base.un("SELECT 1 FROM journal WHERE texte='à garder'") and g2.equipe.agents() == ["majordome"]
    assert any("voile" in s.texte for s in g2.souvenirs.lire("moi")) and g2.depot.historique()
    g2.fermer()


def test_restauration_demandee_puis_appliquee_au_demarrage(cfg, g, faux):
    g.equipe.publier("prive:majordome", "guilde", "ancien", cibles=[])
    (cfg.donnees / "copies").mkdir()
    (cfg.donnees / "copies" / "travail.txt").write_text("en cours")
    z = sauvegarde.sauvegarder(cfg.donnees)
    g.equipe.publier("prive:majordome", "guilde", "nouveau", cibles=[])
    sauvegarde.demander(cfg.donnees, z)
    g.fermer()
    g2 = rouvrir(cfg, faux)
    textes = [r["texte"] for r in g2.base.tous("SELECT texte FROM journal")]
    g2.fermer()
    assert "ancien" in textes and "nouveau" not in textes
    assert (cfg.donnees / "copies" / "travail.txt").exists() and z.exists()     # le travail en cours et les sauvegardes restent
    assert not (cfg.donnees / sauvegarde.DEMANDE).exists()
    avant = next(c for c in sauvegarde.lister(cfg.donnees) if c["raison"] == "avant-restauration")
    sauvegarde.restaurer(cfg.donnees / "sauvegardes" / avant["fichier"], cfg.donnees)        # et on peut revenir
    assert "nouveau" in str(lignes(cfg.donnees, "journal"))


@pytest.mark.parametrize("abime", ["pas-un-zip", "coupe", "evasion", "lien", "trop-recente", "lignes"])
def test_sauvegarde_douteuse_refusee_sans_rien_toucher(cfg, g, tmp_path, abime):
    z = sauvegarde.sauvegarder(cfg.donnees, tmp_path / "s.zip")
    g.fermer()
    avant = lignes(cfg.donnees, "journal"), contenu(cfg.donnees)
    if abime == "pas-un-zip":
        z.write_text("bonjour")
    elif abime == "coupe":
        z.write_bytes(z.read_bytes()[:-400])
    else:
        with zipfile.ZipFile(z) as a:
            tout = {i.filename: a.read(i) for i in a.infolist()}
        m = json.loads(tout[sauvegarde.MANIFESTE])
        if abime == "evasion":
            tout["../evade.txt"] = b"x"
        elif abime == "trop-recente":
            tout[sauvegarde.MANIFESTE] = json.dumps({**m, "version_base": VERSION + 1}).encode()
        elif abime == "lignes":
            m["comptes"]["journal"] += 1
            tout[sauvegarde.MANIFESTE] = json.dumps(m).encode()
        with zipfile.ZipFile(z, "w") as a:
            for n, c in tout.items():
                a.writestr(n, c)
            if abime == "lien":
                i = zipfile.ZipInfo("lien")
                i.external_attr = (0o120777) << 16
                a.writestr(i, "/etc/passwd")
    with pytest.raises(ValueError):
        sauvegarde.restaurer(z, cfg.donnees)
    assert (lignes(cfg.donnees, "journal"), contenu(cfg.donnees)) == avant
    assert not (tmp_path / "evade.txt").exists() and not list(tmp_path.glob(".donnees-*"))


def test_coupure_pendant_la_restauration(cfg, g, faux, tmp_path):
    g.equipe.publier("prive:majordome", "guilde", "présent", cibles=[])
    (cfg.donnees / "copies").mkdir()
    g.fermer()
    neuf = tmp_path / ".donnees-neuf"                              # arrêtée entre les deux renommages
    neuf.mkdir()
    os.replace(cfg.donnees / "copies", neuf / "copies")
    os.replace(cfg.donnees, tmp_path / ".donnees-ancien")
    g2 = rouvrir(cfg, faux)
    assert g2.base.un("SELECT 1 FROM journal WHERE texte='présent'") and (cfg.donnees / "copies").exists()
    g2.fermer()


def test_pas_de_restauration_ni_d_effacement_pendant_qu_elle_tourne(cfg, g, tmp_path):
    z = sauvegarde.sauvegarder(cfg.donnees, tmp_path / "s.zip")
    o = g.orchestrateur()
    o.demarrer()
    try:
        for action in (lambda: sauvegarde.restaurer(z, cfg.donnees), lambda: sauvegarde.effacer(cfg.donnees)):
            with pytest.raises(sauvegarde.Occupee):
                action()
    finally:
        o.arreter()
    assert (cfg.donnees / "guilde.sqlite").exists()


def test_tout_effacer(cfg, g, faux, tmp_path):
    (tmp_path / "dehors").mkdir()
    (tmp_path / "dehors" / "photo.jpg").write_bytes(b"x")
    lien(cfg.donnees / "lien", tmp_path / "dehors")
    sauvegarde.sauvegarder(cfg.donnees)
    g.fermer()
    sauvegarde.demander(cfg.donnees, None)
    g2 = rouvrir(cfg, faux)
    assert g2.equipe.agents() == [] and not g2.base.un("SELECT 1 FROM journal") and not sauvegarde.lister(cfg.donnees)
    g2.fermer()
    assert (tmp_path / "dehors" / "photo.jpg").exists()
    shutil.rmtree(cfg.donnees)
    cfg.donnees.mkdir()
    (cfg.donnees / "autre.txt").write_text("pas à Guilde")
    with pytest.raises(ValueError, match="n'est pas un dossier de données"):
        sauvegarde.effacer(cfg.donnees)
    assert (cfg.donnees / "autre.txt").exists()


def test_sauvegardes_automatiques_rangees(cfg, g):
    manuelle = sauvegarde.sauvegarder(cfg.donnees)
    for _ in range(sauvegarde.GARDEES + 2):
        sauvegarde.sauvegarder(cfg.donnees, raison="avant-version-9")
    raisons = [c["raison"] for c in sauvegarde.lister(cfg.donnees)]
    assert raisons.count("avant-version-9") == sauvegarde.GARDEES and manuelle.exists()


# --- depuis l'interface ------------------------------------------------------------------------------

H = {"X-Guilde": "1"}


@pytest.fixture
def web(g):
    from fastapi.testclient import TestClient

    from guilde.web.acces import Acces
    from guilde.web.serveur import creer_app
    app = creer_app(g, None, {"testserver"})
    relances = []
    app.state.redemarrer = lambda: relances.append(1)
    with TestClient(app) as c:
        assert c.get("/api/sauvegardes").status_code == 401
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("x"), "nom": "PC"}, headers=H)
        c.relances = relances
        yield c


def test_changer_de_pc_depuis_l_interface(web, g, cfg, faux, tmp_path):
    g.souvenirs.ajouter("moi", "fait", "Aime la voile", "agent:majordome")
    nom = web.post("/api/sauvegardes", headers=H).json()["fichier"]
    zip_ = web.get(f"/api/sauvegardes/{nom}").content
    assert web.post("/api/sauvegardes/importer", content=b"n'importe quoi", headers=H).status_code == 400
    assert web.post("/api/sauvegardes/importer", content=zip_).status_code == 403                 # protégée comme le reste
    importee = web.post("/api/sauvegardes/importer", content=zip_, headers=H).json()["fichier"]
    liste = web.get("/api/sauvegardes").json()["sauvegardes"]
    assert {x["fichier"] for x in liste} == {nom, importee}
    for mauvais in ("../guilde.sqlite", "..%2Fguilde.sqlite", ".zip", "absente.zip"):
        assert web.get(f"/api/sauvegardes/{mauvais}").status_code in (404, 405)
    assert web.delete(f"/api/sauvegardes/{nom}", headers=H).status_code == 200
    # Depuis la sauvegarde : un téléphone retiré. Restaurer ne lui rend pas son accès, et ce PC garde le sien.
    g.base.x("INSERT INTO appareils(nom, jeton, cree_le) VALUES('volé', 'jeton-vole', 'x')")
    z = sauvegarde.sauvegarder(cfg.donnees)
    g.base.x("DELETE FROM appareils WHERE nom='volé'")
    assert web.post(f"/api/sauvegardes/{z.name}/restaurer", headers=H).json() == {"relance": True} and web.relances
    g.fermer()
    g2 = rouvrir(cfg, faux)
    assert [r["nom"] for r in g2.base.tous("SELECT nom FROM appareils")] == ["PC"]
    g2.fermer()


def test_tout_effacer_depuis_l_interface(web, g, cfg, faux):
    assert web.post("/api/tout-effacer", json={"confirmation": "oui"}, headers=H).status_code == 400 and not web.relances
    assert web.post("/api/tout-effacer", json={"confirmation": "EFFACER"}, headers=H).json()["relance"]
    g.fermer()
    g2 = rouvrir(cfg, faux)
    assert g2.equipe.agents() == [] and not g2.base.un("SELECT 1 FROM appareils")
    g2.fermer()


def test_commandes_sans_ouvrir_les_donnees(cfg, g, monkeypatch, capsys, tmp_path):
    from guilde.cli import main
    g.fermer()
    d = ["--donnees", str(cfg.donnees)]
    assert main([*d, "sauvegarder", str(tmp_path / "s.zip")]) == 0
    with closing(sqlite3.connect(cfg.donnees / "guilde.sqlite")) as cx:
        cx.execute(f"PRAGMA user_version={VERSION + 1}")                       # données illisibles par ce programme
    assert main([*d, "agents"]) == 1 and "plus récente" in capsys.readouterr().out
    assert main([*d, "restaurer", str(tmp_path / "s.zip")]) == 0               # retour arrière, sans rien jeter
    assert main([*d, "agents"]) == 0 and main([*d, "sauvegardes"]) == 0
    assert "avant-restauration" in capsys.readouterr().out
    assert main([*d, "restaurer", "absente.zip"]) == 1
