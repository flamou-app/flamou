"""C2 : Guilde installe, lance, surveille et arrête elle-même son moteur local (faux llama-server, vrais processus)."""

import hashlib
import io
import os
import socket
import sys
import tarfile
import time
import zipfile
from pathlib import Path

import httpx
import pytest

from guilde import moteur_local, systeme
from guilde.moteur_local import ErreurMoteur, MoteurLocal

sys.path.insert(0, str(Path(__file__).parent / "aides"))
import faux_ia  # noqa: E402

pytestmark = pytest.mark.skipif(systeme.WINDOWS, reason="le faux moteur est un script")


def port_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def jusqu_a(condition, delai=15.0):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if condition():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def moteur(tmp_path):
    programme = faux_ia.ecrire_llama(tmp_path)
    m = MoteurLocal(tmp_path / "moteur", f"http://127.0.0.1:{port_libre()}", httpx.Client(), lambda: programme)
    yield m
    m.arreter()


def modele(tmp_path, genre="") -> dict:
    f = tmp_path / f"Essai-{genre or 'bon'}.gguf"
    f.write_bytes(b"GGUF" + genre.encode())
    return {"id": f.stem, "nom": "Essai", "fichier": str(f)}


def test_lancer_puis_arreter(moteur, tmp_path):
    etats = []
    moteur.sur_changement = lambda: etats.append(moteur.etat)
    moteur.lancer(modele(tmp_path), ["-c", "32768"])
    assert moteur.repond() and etats == ["demarrage", "marche"]
    pid = moteur._pid
    assert systeme.nom_du_processus(pid) and moteur._note.exists()
    moteur.arreter()
    assert moteur.etat == "arrete" and systeme.nom_du_processus(pid) is None and not moteur._note.exists()
    assert not moteur.port_pris()


def test_pas_assez_de_memoire_s_explique(moteur, tmp_path):
    with pytest.raises(ErreurMoteur, match="pas assez de mémoire"):
        moteur.lancer(modele(tmp_path, "MEMOIRE"), [])
    assert moteur.etat == "panne" and "modèle plus petit" in moteur.erreur


def test_adresse_deja_prise(moteur, tmp_path):
    """Jamais touché : le serveur de quelqu'un d'autre."""
    autre = faux_ia.servir("llama", moteur.port)
    with pytest.raises(ErreurMoteur, match="déjà l'adresse"):
        moteur.lancer(modele(tmp_path), [])
    assert moteur.etat == "panne" and httpx.get(autre.url + "/health").status_code == 200
    autre.shutdown()


def test_relance_seule_puis_panne(moteur, tmp_path, monkeypatch):
    monkeypatch.setattr(moteur_local, "RELANCES", 1)
    etats = []
    moteur.sur_changement = lambda: etats.append(moteur.etat)
    moteur.lancer(modele(tmp_path, "TOMBE"), [])
    assert jusqu_a(lambda: moteur.etat == "panne", 20)
    assert etats == ["demarrage", "marche", "demarrage", "marche", "panne"] and "arrêté" in moteur.erreur


def test_arret_pendant_le_demarrage_n_est_pas_une_panne(moteur, tmp_path):
    import threading
    erreurs = []

    def lancer():
        try:
            moteur.lancer(modele(tmp_path, "LENT"), [])
        except ErreurMoteur as e:
            erreurs.append(str(e))
    t = threading.Thread(target=lancer)
    t.start()
    assert jusqu_a(lambda: moteur.etat == "demarrage" and moteur._pid)
    moteur.arreter()
    t.join(10)
    assert moteur.etat == "arrete" and erreurs


def test_apres_un_arret_brutal_le_moteur_est_repris_ou_arrete(moteur, tmp_path):
    m = modele(tmp_path)
    moteur.lancer(m, [])
    processus = moteur._p
    # Le faux moteur est un script : le système le connaît sous le nom de Python. On lui rend le bon.
    nom = Path(moteur._cmd[0]).name
    vrai = systeme.nom_du_processus
    systeme.nom_du_processus = lambda pid: nom if pid == processus.pid and processus.poll() is None else vrai(pid)
    try:
        suivant = MoteurLocal(moteur.dossier, moteur.url, httpx.Client(), moteur._choisi)
        assert suivant.retrouver(m["fichier"]) and suivant.etat == "marche"
        suivant._fin.set()
        autre = MoteurLocal(moteur.dossier, moteur.url, httpx.Client(), moteur._choisi)
        assert not autre.retrouver("/un/autre.gguf")                      # pas le bon modèle : arrêté
        assert jusqu_a(lambda: processus.poll() is not None)
        moteur._note.write_text('{"pid": %d, "modele": {}, "cmd": ["/x/llama-server"]}' % os.getpid())
        assert not autre.retrouver("x")                                     # ce numéro est à un autre programme : laissé
    finally:
        systeme.nom_du_processus = vrai


def archive(tmp_path, zip_=False) -> bytes:
    tampon = io.BytesIO()
    if zip_:
        with zipfile.ZipFile(tampon, "w") as z:
            z.writestr("llama-server", "x")
    else:
        with tarfile.open(fileobj=tampon, mode="w:gz") as t:
            for nom in ("llama-b1/llama-server", "llama-b1/libggml.so"):
                i = tarfile.TarInfo(nom)
                i.size, i.mode = 1, 0o755
                t.addfile(i, io.BytesIO(b"x"))
    return tampon.getvalue()


@pytest.mark.parametrize("zip_", [False, True])
def test_installation_avec_empreinte(tmp_path, monkeypatch, zip_):
    contenu = archive(tmp_path, zip_)
    vus = []
    http = httpx.Client(transport=httpx.MockTransport(lambda r: vus.append(str(r.url)) or httpx.Response(200, content=contenu)))
    nom = "essai.zip" if zip_ else "essai.tar.gz"
    monkeypatch.setattr(moteur_local, "archive_du_pc", lambda: (nom, len(contenu), hashlib.sha256(contenu).hexdigest()))
    m = MoteurLocal(tmp_path / "moteur", "http://127.0.0.1:9", http)
    assert m.programme() is None and m.a_telecharger() == len(contenu)
    p = m.installer()
    assert p.name == "llama-server" and m.programme() == p and m.a_telecharger() == 0 and m.etat == "arrete"
    assert vus == [f"{moteur_local.SOURCE}/{moteur_local.VERSION}/llama-{moteur_local.VERSION}-bin-{nom}"]
    assert not list((tmp_path / "moteur").glob("*.gz")) and m.installer() == p and len(vus) == 1

    monkeypatch.setattr(moteur_local, "archive_du_pc", lambda: (nom, len(contenu), "0" * 64))        # fichier trafiqué
    m = MoteurLocal(tmp_path / "autre", "http://127.0.0.1:9", http)
    with pytest.raises(Exception, match="empreinte"):
        m.installer()
    assert m.programme() is None and not list((tmp_path / "autre").glob("*"))


def test_pc_sans_moteur(tmp_path, monkeypatch):
    monkeypatch.setattr(moteur_local, "archive_du_pc", lambda: None)
    monkeypatch.setattr(systeme, "programme", lambda *a: None)
    with pytest.raises(ErreurMoteur, match="clé d'API"):
        MoteurLocal(tmp_path, "http://127.0.0.1:9", httpx.Client()).installer()
