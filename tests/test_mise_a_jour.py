"""Les mises à jour depuis l'application : ce qui est refusé, ce qui est installé, et ce qui revient quand ça rate. Aucun réseau : un faux
GitHub répond en mémoire. Les vrais passages d'une version à l'autre : construction/essai_mise_a_jour.py."""

import base64
import errno
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from guilde import application, bienvenue, i18n, mise_a_jour, mise_a_jour_root, mise_a_jour_source as source, outils, sauvegarde, signature, systeme
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

RACINE = Path(application.__file__).resolve().parent.parent
H = {"X-Guilde": "1"}
ICI = {**H, "Host": "127.0.0.1"}
LINUX = pytest.mark.skipif(systeme.WINDOWS, reason="propre à Linux")
VRAIES_CLES = source.CLES


class Github:
    """Un faux GitHub : des versions, leurs fichiers, et des pannes sur demande."""

    def __init__(self):
        self.cle = Ed25519PrivateKey.generate()
        self.versions, self.fichiers, self.demandes, self.panne = [], {}, [], None
        self.renvoi = "https://release-assets.githubusercontent.com/"

    @property
    def publique(self):
        return base64.b64encode(self.cle.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()

    def signer(self, fiche: bytes, cle=None) -> bytes:
        return base64.b64encode((cle or self.cle).sign(signature.ENTETE + fiche)) + b"\n"

    def publier(self, version, contenu=b"nouveau" * 40_000, cle=None, signee=True, changer=()):
        paquet = {"nom": "paquet.bin", "taille": len(contenu), "sha256": hashlib.sha256(contenu).hexdigest()}
        d = {"format": 1, "produit": "flamou", "version": version, "date": "2026-12-24", "nouveautes": {"fr": ["Du neuf"], "en": ["Something new"]},
             "paquets": {g: paquet for g in signature.GENRES}, "modeles": {"plus": "tard"}, **dict(changer)}
        fiche = json.dumps(d).encode()
        noms = ["paquet.bin", signature.FICHE] + ([signature.SIGNATURE] if signee else [])
        self.versions.insert(0, {"tag_name": f"v{version}", "draft": False, "prerelease": "-" in version, "assets": [{"name": n} for n in noms]})
        base = f"/flamou-app/flamou/releases/download/v{version}/"
        self.fichiers |= {base + "paquet.bin": contenu, base + signature.FICHE: fiche, base + signature.SIGNATURE: self.signer(fiche, cle)}
        return base

    def repondre(self, r: httpx.Request) -> httpx.Response:
        self.demandes.append(r)
        if self.panne:
            return self.panne(r)
        if r.url.host == "api.github.com":
            return httpx.Response(200, json=self.versions)
        if r.url.host == "github.com":
            return httpx.Response(302, headers={"Location": self.renvoi + r.url.path.lstrip("/"), "Set-Cookie": "suivi=1"})
        octets = self.fichiers[r.url.path]
        debut = int(r.headers.get("range", "bytes=0-")[6:-1])
        return httpx.Response(206 if debut else 200, content=octets[debut:])

    def client(self) -> httpx.Client:
        c = mise_a_jour._client()
        return httpx.Client(transport=httpx.MockTransport(self.repondre), follow_redirects=True, headers=c.headers, event_hooks=c.event_hooks)


@pytest.fixture
def maison(tmp_path, monkeypatch):
    m = tmp_path / "maison de Zoé"
    m.mkdir()
    for v in ("HOME", "LOCALAPPDATA", "USERPROFILE"):
        monkeypatch.setenv(v, str(m))
    for v in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "APPIMAGE"):
        monkeypatch.delenv(v, raising=False)
    return m


@pytest.fixture
def github(maison, monkeypatch):
    gh = Github()
    monkeypatch.setattr(source, "CLES", (Github().publique, gh.publique))                      # la seconde suffit
    monkeypatch.setattr(mise_a_jour, "MARGE", 0)
    return gh


def installe(monkeypatch, genre="appimage", version="0.1.0-beta.1"):
    monkeypatch.setattr(application, "paquet", lambda: {"genre": genre, "version": version})


@pytest.fixture
def maj(g, github, monkeypatch):
    installe(monkeypatch)
    arrets = []
    m = mise_a_jour.MisesAJour(g, arreter=lambda: arrets.append(True), client=github.client, attentes=(0, 0))
    m.arrets, m.poses = arrets, []
    for nom in ("installer_appimage", "installer_windows", "installer_deb"):
        monkeypatch.setattr(mise_a_jour, nom, lambda f, attendu, note, nom=nom: m.poses.append((nom, f.read_bytes(), note)))
    monkeypatch.setattr(mise_a_jour, "fichier_appimage", lambda: Path(sys.executable))
    monkeypatch.setattr(mise_a_jour, "verifier_dossier_appimage", lambda f: None)
    return m


def finir(m, delai=15):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if not m.en_cours() or m.arrets:
            return m.travail
        time.sleep(0.02)
    raise AssertionError(m.travail)


# --- versions et signature ------------------------------------------------------------------------------

def test_ordre_des_versions():
    v = ["0.1.0-beta.1", "0.1.0-beta.2", "0.1.0-beta.10", "0.1.0-rc.1", "0.1.0", "0.1.1-beta.1", "0.2.0", "0.10.0", "1.0.0"]
    assert sorted(reversed(v), key=signature.ordre) == v
    for faux in ("", "1.0", "1.0.0.0", "v1.0.0", "1.0.0-alpha", "1.0.0-beta", "1.0.0-beta.0", "01.0.0", "1.0.0\n", "1.0.0-beta.1/..", "٣.0.0", None, 1):
        with pytest.raises(signature.Refusee):
            signature.ordre(faux)


def test_la_version_du_projet_se_compare_et_les_vrais_paquets_ont_la_vraie_source():
    import re
    signature.ordre(re.search(r'^version = "(.*)"', (RACINE / "pyproject.toml").read_text(encoding="utf-8"), re.M)[1])
    assert source.ESSAI is False and source.SCHEMA == "https" and len(set(VRAIES_CLES)) == 2
    assert source.LISTE.startswith("https://api.github.com/repos/flamou-app/flamou/") and source.FICHIERS.startswith("https://github.com/flamou-app/flamou/")
    assert "latest" not in source.LISTE and all(h == "github.com" or h.endswith((".github.com", ".githubusercontent.com")) for h in source.HOTES)
    assert all(len(base64.b64decode(c, validate=True)) == 32 for c in VRAIES_CLES)
    # Une clé faible (tout à zéro…) accepterait une signature vide : les nôtres la refusent.
    for c in VRAIES_CLES:
        for vide in (b"\0" * 64, b"\1" + b"\0" * 63):
            with pytest.raises(signature.Refusee):
                signature.verifier(b"{}", base64.b64encode(vide), [c])
    # Rien ne la change de l'extérieur : ni variable, ni fichier.
    texte = (RACINE / "guilde/mise_a_jour_source.py").read_text(encoding="utf-8")
    assert not any(x in texte for x in ("environ", "import", "open("))
    assert hashlib.sha256(texte.encode()).hexdigest() == (RACINE / "construction/mise-a-jour-source.sha256").read_text().split()[0]


def test_signature_exigee_et_verifiee_avant_la_lecture(github, monkeypatch):
    fiche = json.dumps({"format": 1}).encode()
    lus = []
    monkeypatch.setattr(signature.json, "loads", lambda x: lus.append(x))
    bonne = github.signer(fiche)
    for sig in (b"", b"\n", b"pas du base64", base64.b64encode(b"\0" * 64), github.signer(fiche, Ed25519PrivateKey.generate()), bonne[:-6],
                base64.b64encode(github.cle.sign(fiche)), b"A" * 5000):         # l'avant-dernière : signée, mais pas pour ça
        with pytest.raises(signature.Refusee):
            signature.lire(fiche, sig)
    with pytest.raises(signature.Refusee):
        signature.lire(fiche + b" ", bonne)
    assert not lus


@pytest.mark.parametrize("changer", [{"format": 2}, {"produit": "autre"}, {"version": "1"}, {"nouveautes": []}, {"date": None, "paquets": 3},
                                     {"paquets": {"deb": {"nom": "../x", "taille": 1, "sha256": "0" * 64}}},
                                     {"paquets": {"deb": {"nom": "x", "taille": True, "sha256": "0" * 64}}},
                                     {"paquets": {"deb": {"nom": "x", "taille": 1 << 40, "sha256": "0" * 64}}},
                                     {"paquets": {"deb": {"nom": "x", "taille": 1, "sha256": "ABC"}}}])
def test_fiche_signee_mais_mal_faite(github, changer):
    base = github.publier("0.1.0-beta.2", changer=changer)
    with pytest.raises(signature.Refusee):
        signature.lire(github.fichiers[base + signature.FICHE], github.fichiers[base + signature.SIGNATURE])


# --- chercher ----------------------------------------------------------------------------------------------

def test_trouve_la_plus_recente_preversion_comprise(maj, github):
    github.publier("0.1.0-beta.3")
    github.publier("0.1.0-beta.2")
    github.versions += [{"tag_name": "v9.0.0", "draft": True, "assets": []}, {"tag_name": "essai"}, "n'importe quoi", {"tag_name": None}]
    e = maj.verifier(manuel=True)
    assert e["nouvelle"]["version"] == "0.1.0-beta.3" and e["nouvelle"]["nouveautes"]["fr"] == ["Du neuf"]
    # Ce qui part : aucun identifiant, aucun cookie, ni la version ni le système.
    for r in github.demandes:
        assert r.method == "GET" and not r.content and r.url.scheme == "https"
        assert set(r.headers) <= {"host", "user-agent", "accept", "accept-encoding", "connection"} and r.headers["user-agent"] == "Flamou"


def test_une_version_finale_ne_propose_pas_de_preversion(maj, github, monkeypatch):
    installe(monkeypatch, version="0.1.0")
    github.publier("0.2.0-beta.1")
    assert maj.verifier(manuel=True)["nouvelle"] is None
    github.publier("0.1.1")
    assert maj.verifier(manuel=True)["nouvelle"]["version"] == "0.1.1"


@pytest.mark.parametrize("version", ["0.1.0-beta.1", "0.0.9", "0.1.0-beta.4"])
def test_version_plus_ancienne_ou_egale(maj, github, monkeypatch, version):
    installe(monkeypatch, version="0.1.0-beta.4")
    github.publier(version)
    assert maj.verifier(manuel=True)["nouvelle"] is None
    with pytest.raises(ValueError, match="aucune mise à jour"):
        maj.installer()


def test_une_vieille_fiche_signee_sous_une_etiquette_neuve(maj, github):
    github.publier("0.1.0-beta.9", changer={"version": "0.1.0-beta.2"})
    with pytest.raises(ValueError, match="ne correspond pas"):
        maj.verifier(manuel=True)


def test_signature_absente_fausse_ou_fiche_changee(maj, github):
    github.publier("0.1.0-beta.2", signee=False)
    with pytest.raises(ValueError, match="pas signée"):
        maj.verifier(manuel=True)
    github.publier("0.1.0-beta.3", cle=Ed25519PrivateKey.generate())
    with pytest.raises(ValueError, match="signature"):
        maj.verifier(manuel=True)
    base = github.publier("0.1.0-beta.4")
    github.fichiers[base + signature.FICHE] += b"\n"
    with pytest.raises(ValueError, match="signature"):
        maj.verifier(manuel=True)
    maj.accepter(True)
    assert maj.verifier()["nouvelle"] is None                   # toute seule : silence, et rien n'est proposé


@pytest.mark.parametrize("vers", ["https://ailleurs.example/", "http://release-assets.githubusercontent.com/", "https://github.com.ailleurs.example/",
                                  "https://moi@github.com/", "https://github.com:444/", "https://127.0.0.1/"])
def test_redirection_ailleurs_refusee(maj, github, vers):
    github.publier("0.1.0-beta.2")
    github.renvoi = vers
    with pytest.raises(ValueError, match="adresse inconnue"):
        maj.verifier(manuel=True)
    assert all(r.url.host in source.HOTES for r in github.demandes)


def test_hors_ligne_ou_depot_prive_silence_sauf_si_demande(maj, github):
    def coupee(r):
        raise httpx.ConnectError("pas de réseau")
    maj.accepter(True)
    for panne, texte in ((coupee, "joindre GitHub"), (lambda r: httpx.Response(404), "pas accessible"), (lambda r: httpx.Response(403), "une heure"),
                         (lambda r: httpx.Response(200, content=b"<html>"), "illisible"), (lambda r: httpx.Response(200, content=b"x" * (9 << 20)), "trop grosse")):
        github.panne = panne
        assert maj.verifier()["nouvelle"] is None
        with pytest.raises(ValueError, match=texte) as e:
            maj.verifier(manuel=True)
        assert i18n.depuis_source(str(e.value), "en") != str(e.value)


def test_rien_n_est_contacte_sans_un_oui_puis_a_l_ouverture_et_une_fois_par_jour(maj, github, monkeypatch):
    def tourner():
        arret = threading.Event()
        t = threading.Thread(target=maj.veiller, args=(arret, 0.01))
        t.start()
        time.sleep(0.4)
        arret.set()
        t.join(5)
    github.publier("0.1.0-beta.2")
    tourner()
    maj.accepter(False)
    tourner()
    assert not github.demandes
    maj.accepter(True)
    tourner()
    n = len(github.demandes)
    assert n and maj.etat()["montrer"] is True
    tourner()                                                   # rouvert tout de suite
    assert len(github.demandes) == n
    maintenant = time.time()
    monkeypatch.setattr(mise_a_jour.time, "time", lambda: maintenant + 3600)
    tourner()                                                   # rouvert le même jour
    assert len(github.demandes) == 2 * n
    maj.active = False                                          # pas dans l'application de bureau
    assert maj.etat() == {"disponible": False}


def test_copie_de_developpement(maj, github, monkeypatch):
    for p in ({}, {"genre": "appimage"}, {"genre": "git", "version": "0.1.0"}, {"genre": "deb", "version": "bizarre"}):
        monkeypatch.setattr(application, "paquet", lambda p=p: p)
        assert maj.etat() == {"disponible": False} and maj.verifier(manuel=True) == {"disponible": False}
    assert not github.demandes


def test_plus_tard_ne_revient_pas_a_chaque_ouverture(maj, github, monkeypatch):
    maj.accepter(True)
    github.publier("0.1.0-beta.2")
    assert maj.verifier()["montrer"]
    maj.plus_tard()
    assert not maj.etat()["montrer"] and maj.etat()["nouvelle"]         # encore dans Profil
    assert not maj.verifier(manuel=True)["montrer"]
    maintenant = time.time()
    monkeypatch.setattr(mise_a_jour.time, "time", lambda: maintenant + 8 * 24 * 3600)
    assert maj.etat()["montrer"]
    monkeypatch.setattr(mise_a_jour.time, "time", lambda: maintenant)
    github.publier("0.1.0-beta.3")
    assert maj.verifier(manuel=True)["montrer"]                         # encore plus récente


# --- télécharger et préparer ----------------------------------------------------------------------------------

def test_mise_a_jour_complete(maj, github, g):
    contenu = os.urandom(300_000)
    github.publier("0.1.0-beta.2", contenu)
    maj.verifier(manuel=True)
    vus = []
    maj.dire = lambda e: vus.append(e["travail"] and e["travail"]["etape"])
    maj.installer()
    assert finir(maj)["etape"] == "redemarrage" and maj.arrets
    (nom, octets, note), = maj.poses
    assert nom == "installer_appimage" and octets == contenu and (note["de"], note["vers"]) == ("0.1.0-beta.1", "0.1.0-beta.2")
    copie = sauvegarde.trouver(g.cfg.donnees, note["sauvegarde"])
    assert sauvegarde.lire(copie)["raison"] == "avant-version-0.1.0-beta.2"
    assert [x for i, x in enumerate(vus) if i == 0 or vus[i - 1] != x][-5:] == ["telechargement", "controle", "sauvegarde", "installation", "redemarrage"]


@pytest.mark.parametrize("abimer", [lambda b: b[:-1], lambda b: b + b"x", lambda b: b[:9] + b"X" + b[10:], lambda b: b""])
def test_fichier_tronque_ou_modifie(maj, github, abimer):
    base = github.publier("0.1.0-beta.2")
    github.fichiers[base + "paquet.bin"] = abimer(github.fichiers[base + "paquet.bin"])
    maj.verifier(manuel=True)
    maj.installer()
    t = finir(maj)
    assert t["etape"] == "erreur" and not maj.poses and not maj.arrets
    assert i18n.depuis_source(t["texte"], "en") != t["texte"]


def test_controle_du_fichier_sur_le_disque(maison):
    f = mise_a_jour.dossier() / "x"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"autre chose")
    attendu = {"taille": 11, "sha256": hashlib.sha256(b"autre chosE").hexdigest()}
    with pytest.raises(signature.Refusee):
        signature.controler(f, attendu)
    with pytest.raises(signature.Refusee):
        signature.controler(f.with_name("absent"), attendu)


def test_coupure_puis_reprise(maj, github):
    base = github.publier("0.1.0-beta.2", os.urandom(200_000))
    tout = github.fichiers[base + "paquet.bin"]
    maj.verifier(manuel=True)

    def couper(r):
        if r.url.path.endswith("paquet.bin") and r.url.host != "github.com":
            raise httpx.ReadError("coupé")
        github.panne = None
        try:
            return github.repondre(r)
        finally:
            github.panne = couper
    github.panne = couper
    (mise_a_jour.dossier() / "paquet-0.1.0-beta.2-paquet.bin.part").write_bytes(tout[:50_000])
    maj.installer()
    t = finir(maj)
    assert t["etape"] == "erreur" and "connexion" in t["texte"]
    github.panne = None
    maj.installer()
    assert finir(maj)["etape"] == "redemarrage" and maj.poses[0][1] == tout
    assert github.demandes[-1].headers["range"] == "bytes=50000-"


def test_annuler(maj, github):
    github.publier("0.1.0-beta.2")
    maj.verifier(manuel=True)

    def lente(r):
        maj.annuler()
        github.panne = None
        return github.repondre(r)
    github.panne = lente
    maj.installer()
    assert finir(maj) is None and not maj.poses and not maj.arrets and maj.etat()["nouvelle"]


def test_disque_plein(maj, github, monkeypatch, g):
    github.publier("0.1.0-beta.2")
    maj.verifier(manuel=True)
    vrai = mise_a_jour.shutil.disk_usage
    monkeypatch.setattr(mise_a_jour.shutil, "disk_usage", lambda p: type("D", (), {"free": 1000})())
    maj.installer()
    t = finir(maj)
    assert t["etape"] == "erreur" and "Go libres" in t["texte"] and "GB" in i18n.depuis_source(t["texte"], "en")
    monkeypatch.setattr(mise_a_jour.shutil, "disk_usage", vrai)

    def plein(*a, **k):
        raise OSError(errno.ENOSPC, "plus de place")
    monkeypatch.setattr(mise_a_jour, "telecharger", plein)
    maj.installer()
    t = finir(maj)
    assert t["etape"] == "erreur" and "place" in t["texte"] and not maj.poses


class Orch:
    def __init__(self):
        self.noms, self.retenu, self.appels = ["Majordome"], False, []

    def occupes(self):
        return list(self.noms)

    def retenir(self, oui):
        self.retenu = oui
        self.appels.append(oui)


def test_jamais_pendant_qu_un_agent_travaille(maj, github):
    github.publier("0.1.0-beta.2")
    maj.verifier(manuel=True)
    maj.orch = Orch()
    assert maj.installer()["occupes"] == ["Majordome"] and maj.travail is None
    maj.installer(attendre=True)
    time.sleep(1.5)
    assert maj.travail == {"etape": "attente", "occupes": ["Majordome"]} and not maj.poses and not maj.orch.retenu
    maj.orch.noms = []
    assert finir(maj)["etape"] == "redemarrage" and maj.poses and maj.orch.retenu        # plus rien ne commence
    maj.travail, maj.arrets[:], maj.orch.noms = None, [], ["Majordome"]
    maj.installer(attendre=True)
    time.sleep(0.6)
    maj.annuler()
    assert finir(maj) is None and not maj.orch.retenu


def test_l_orchestrateur_retient_et_dit_qui_travaille(g):
    orch = g.orchestrateur()
    g.base.x("INSERT INTO file(type, agent, fil, priorite, etat, cree_le, maj_le) VALUES('tour','majordome','prive:majordome',1,'attente','','')")
    assert orch._executables() and orch.occupes() == []
    orch.retenir(True)
    r = dict(g.base.un("SELECT * FROM file"))
    assert orch._executables() == [] and orch._prendre_local(r) is None
    orch.retenir(False)
    assert orch._prendre_local(r) and len(orch.occupes()) == 1


def test_echec_d_installation(maj, github, monkeypatch, g):
    github.publier("0.1.0-beta.2")
    maj.verifier(manuel=True)
    maj.orch = Orch()
    maj.orch.noms = []

    def rate(*a):
        raise PermissionError("non")
    monkeypatch.setattr(mise_a_jour, "installer_appimage", rate)
    avant = sauvegarde.comptes(g.cfg.donnees / "guilde.sqlite")
    maj.installer()
    assert finir(maj)["etape"] == "erreur" and not maj.arrets and not maj.orch.retenu
    apres = sauvegarde.comptes(g.cfg.donnees / "guilde.sqlite")
    assert apres | {"audit": 0} == avant | {"audit": 0}


# --- AppImage : remplacer, puis revenir si ça ne marche pas -----------------------------------------------------------

ANCIENNE = "#!/bin/sh\necho ancienne >> \"$HOME/ouvertures\"\n"


@pytest.fixture
def appimage(maison, monkeypatch):
    installe(monkeypatch)
    f = maison / "Mes applis" / "Flamou d'essai.AppImage"
    f.parent.mkdir()
    f.write_text(ANCIENNE)
    f.chmod(0o755)
    monkeypatch.setenv("APPIMAGE", str(f))
    monkeypatch.setattr(mise_a_jour, "_a_attendre", lambda: [])
    mise_a_jour.dossier().mkdir(parents=True)
    return f


def _installer(texte: str, note=None):
    neuf = mise_a_jour.dossier() / "paquet-neuf"
    neuf.write_text(texte)
    attendu = {"taille": neuf.stat().st_size, "sha256": hashlib.sha256(neuf.read_bytes()).hexdigest()}
    mise_a_jour.installer_appimage(neuf, attendu, {"etape": "installee", "de": "0.1.0-beta.1", "vers": "0.1.0-beta.2", "genre": "appimage", **(note or {})})


def _jusqua(quoi, delai=15):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if quoi():
            return True
        time.sleep(0.05)
    return bool(quoi())


@LINUX
def test_appimage_remplacee_puis_confirmee(appimage, maison, monkeypatch):
    pret = maison / "pret"
    _installer(f"#!/bin/sh\necho nouvelle >> \"$HOME/ouvertures\"\ntouch '{pret}'\nsleep 20\n")
    avant = appimage.with_name(f".{appimage.name}.precedente")
    assert _jusqua(pret.exists) and avant.read_text() == ANCIENNE and os.access(appimage, os.X_OK)
    installe(monkeypatch, version="0.1.0-beta.2")
    assert mise_a_jour.a_confirmer()
    mise_a_jour.confirmer()
    assert not avant.exists() and "nouvelle" in appimage.read_text() and mise_a_jour._note() == {"etape": "reussie", "version": "0.1.0-beta.2"}
    assert (systeme.chez_soi()).read_bytes() == appimage.read_bytes()                     # la copie du menu suit, après la confirmation
    assert not list(mise_a_jour.dossier().glob("paquet-*"))
    time.sleep(1)
    assert (maison / "ouvertures").read_text() == "nouvelle\n"


@LINUX
@pytest.mark.parametrize("panne", ["exit 1", "touch \"$D/echec\"; sleep 30"])
def test_appimage_qui_ne_demarre_pas_l_ancienne_revient(appimage, maison, monkeypatch, panne):
    _installer(f"#!/bin/sh\nD='{mise_a_jour.dossier()}'\necho nouvelle >> \"$HOME/ouvertures\"\n{panne}\n")
    assert _jusqua(lambda: (maison / "ouvertures").exists() and (maison / "ouvertures").read_text() == "nouvelle\nancienne\n")
    assert appimage.read_text() == ANCIENNE and not appimage.with_name(f".{appimage.name}.precedente").exists()
    mise_a_jour.confirmer()                      # c'est l'ancienne qui le dit
    assert mise_a_jour._note() == {"etape": "annulee", "version": "0.1.0-beta.2"}


@LINUX
def test_n_attend_pas_un_programme_deja_fini(appimage, maison, monkeypatch):
    """Fini mais pas encore ramassé par celui qui l'a lancé (« zombie ») : il compte pour parti."""
    fini = subprocess.Popen(["true"])
    assert _jusqua(lambda: "State:\tZ" in Path(f"/proc/{fini.pid}/status").read_text())
    monkeypatch.setattr(mise_a_jour, "_a_attendre", lambda: [str(fini.pid)])
    _installer("#!/bin/sh\necho nouvelle >> \"$HOME/ouvertures\"\ntouch \"" + str(mise_a_jour.dossier()) + "/confirmee\"\nsleep 1\n")
    assert _jusqua((maison / "ouvertures").exists, 8)
    fini.wait()


@LINUX
def test_appimage_changee_au_dernier_moment(appimage, monkeypatch):
    vrai = mise_a_jour.shutil.copyfile

    def remplacee(a, b):
        vrai(a, b)
        Path(b).write_text("#!/bin/sh\nméchant\n")
    monkeypatch.setattr(mise_a_jour.shutil, "copyfile", remplacee)
    with pytest.raises(signature.Refusee):
        _installer("#!/bin/sh\n")
    assert appimage.read_text() == ANCIENNE and [x.name for x in appimage.parent.iterdir()] == [appimage.name] and not mise_a_jour._note()


@LINUX
@pytest.mark.skipif(not systeme.WINDOWS and os.geteuid() == 0, reason="l'administrateur peut tout écrire")
def test_appimage_dans_un_dossier_ferme(appimage):
    appimage.parent.chmod(0o555)
    try:
        with pytest.raises(ValueError, match="dossier personnel") as e:
            _installer("#!/bin/sh\n")
        assert "home folder" in i18n.depuis_source(str(e.value), "en")
    finally:
        appimage.parent.chmod(0o755)
    assert appimage.read_text() == ANCIENNE


def test_l_environnement_de_l_ancienne_version_ne_suit_pas(monkeypatch):
    monkeypatch.setenv("APPDIR", "/tmp/.mount")
    monkeypatch.setenv("GUILDE_APPLICATION", "x")
    monkeypatch.setenv("PATH", os.pathsep.join(["/usr/bin", str(mise_a_jour.PROGRAMME.parent / "git" / "bin")]))
    e = mise_a_jour._env_neuf()
    assert "APPDIR" not in e and "GUILDE_APPLICATION" not in e and e["PATH"] == "/usr/bin"


# --- données ---------------------------------------------------------------------------------------------------------------

def test_donnees_transformees_puis_retour_a_l_ancienne_version(g, maison, monkeypatch):
    """La nouvelle version a changé la base, puis n'a pas démarré : l'ancienne retrouve la sauvegarde d'avant."""
    installe(monkeypatch)
    d = g.cfg.donnees
    g.base.ecrire_etat("repere", "avant")
    copie = sauvegarde.sauvegarder(d, raison="avant-version-0.1.0-beta.2")
    note = {"etape": "installee", "de": "0.1.0-beta.1", "vers": "0.1.0-beta.2", "donnees": str(d), "sauvegarde": copie.name}
    mise_a_jour._noter(note)
    mise_a_jour.reprendre(d)
    assert not (d / sauvegarde.DEMANDE).exists()                    # base pas transformée : on garde tout, même le plus récent
    g.base.ecrire_etat("repere", "changé par la nouvelle version")
    g.base.x("PRAGMA user_version=99")
    installe(monkeypatch, version="0.1.0-beta.2")
    mise_a_jour.reprendre(d)
    assert not (d / sauvegarde.DEMANDE).exists()                    # la nouvelle version ne restaure rien
    installe(monkeypatch)
    g.fermer()
    mise_a_jour.reprendre(d)
    assert sauvegarde.appliquer_demande(d)["restauree"]
    from guilde.app import ouvrir
    neuf = ouvrir(g.cfg)
    try:
        assert neuf.base.lire_etat("repere") == "avant"
    finally:
        neuf.fermer()


def test_mise_a_jour_reussie_ne_restaure_jamais(g, maison, monkeypatch):
    installe(monkeypatch)
    mise_a_jour._noter({"etape": "reussie", "version": "0.1.0-beta.1"})
    g.base.x("PRAGMA user_version=99")
    mise_a_jour.reprendre(g.cfg.donnees)
    assert not (g.cfg.donnees / sauvegarde.DEMANDE).exists()
    g.base.x("PRAGMA user_version=6")


# --- .deb ---------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def deb(github, tmp_path, monkeypatch):
    base = github.publier("0.1.0-beta.2", b"un deb")
    noms = {"deb": "paquet.bin", "fiche": signature.FICHE, "sig": signature.SIGNATURE}
    fs = {}
    for k, n in noms.items():
        fs[k] = tmp_path / k
        fs[k].write_bytes(github.fichiers[base + n])
    monkeypatch.setattr(mise_a_jour_root, "installee", lambda: "0.1.0-beta.1")
    fs["poses"] = []
    fs["lancer"] = lambda: mise_a_jour_root.principal([str(fs["deb"]), str(fs["fiche"]), str(fs["sig"])], lambda f: fs["poses"].append(f.read_bytes()) or 0)
    return fs


@LINUX
def test_aide_administrateur(deb, github, monkeypatch, tmp_path):
    assert deb["lancer"]() == 0 and deb["poses"] == [b"un deb"]
    deb["poses"].clear()
    monkeypatch.setattr(mise_a_jour_root, "installee", lambda: "0.1.0-beta.2")
    assert deb["lancer"]() == 3                                      # déjà installée
    monkeypatch.setattr(mise_a_jour_root, "installee", lambda: "0.1.0-beta.1")
    deb["deb"].write_bytes(b"un dEb")
    assert deb["lancer"]() == 3
    deb["deb"].write_bytes(b"un deb plus long")
    assert deb["lancer"]() == 3
    deb["deb"].unlink()
    (tmp_path / "vrai").write_bytes(b"un deb")
    deb["deb"].symlink_to(tmp_path / "vrai")
    assert deb["lancer"]() == 3                                      # pas de lien : il pourrait changer de cible
    deb["deb"].unlink()
    os.mkfifo(deb["deb"])
    assert deb["lancer"]() == 3
    deb["deb"].unlink()
    deb["deb"].write_bytes(b"un deb")
    deb["sig"].write_bytes(github.signer(b"autre chose"))
    assert deb["lancer"]() == 3 and mise_a_jour_root.principal([]) == 3 and not deb["poses"]


@LINUX
@pytest.mark.parametrize("code, erreur, texte", [(126, ValueError, "fermée"), (3, signature.Refusee, "modifié"), (127, mise_a_jour.ALaMain, "Installer"),
                                                 (1, mise_a_jour.ALaMain, "Installer"), (0, mise_a_jour.ALaMain, "Installer"), (None, None, "")])
def test_deb_selon_la_reponse_du_systeme(deb, maison, monkeypatch, tmp_path, code, erreur, texte):
    """Le mot de passe est demandé par pkexec. Refusé, impossible, ou « réussi » sans que la version ait changé : rien ne redémarre."""
    monkeypatch.setattr(mise_a_jour, "PROGRAMME", tmp_path / "flamou" / "guilde")
    (tmp_path / "flamou").mkdir()
    (tmp_path / "flamou" / mise_a_jour.AIDE_DEB).write_text("")
    monkeypatch.setattr(mise_a_jour.shutil, "which", lambda n: f"/usr/bin/{n}")
    appels, ouverts, relances = [], [], []
    monkeypatch.setattr(mise_a_jour.subprocess, "run", lambda cmd, **k: appels.append(cmd) or subprocess.CompletedProcess(cmd, code or 0))
    monkeypatch.setattr(mise_a_jour.subprocess, "Popen", lambda cmd, **k: ouverts.append(cmd) or True)
    monkeypatch.setattr(mise_a_jour, "_relancer", lambda *a: relances.append(a))
    installe(monkeypatch, "deb", "0.1.0-beta.2" if code is None else "0.1.0-beta.1")
    attendu = {"taille": 6, "sha256": hashlib.sha256(b"un deb").hexdigest()}
    lancer = lambda: mise_a_jour.installer_deb(deb["deb"], attendu, {"etape": "installee", "vers": "0.1.0-beta.2"})     # noqa: E731
    if erreur:
        with pytest.raises(erreur, match=texte) as e:
            lancer()
        assert not relances and not mise_a_jour._note() and bool(ouverts) == (erreur is mise_a_jour.ALaMain)
        assert i18n.depuis_source(str(e.value), "en") != str(e.value)
    else:
        lancer()
        assert relances == [(Path("/usr/bin/flamou"), None)]
    assert appels[0][:2] == ["/usr/bin/pkexec", str(tmp_path / "flamou" / mise_a_jour.AIDE_DEB)] and len(appels[0]) == 5


# --- interface ----------------------------------------------------------------------------------------------------------------

@pytest.fixture
def client(g, github, monkeypatch):
    installe(monkeypatch)
    app = creer_app(g, None, {"testserver", "127.0.0.1"})
    with TestClient(app, client=("127.0.0.1", 5000)) as c:
        maj = app.state.mises_a_jour
        maj.active, maj._client = True, github.client
        code = Acces(g.base).creer_code("PC")
        assert c.post("/api/appairer", json={"code": code, "nom": "PC"}, headers=ICI).status_code == 200
        yield c


ROUTES = ("reglage", "verifier", "installer", "annuler", "plus-tard", "vu")


def test_routes_protegees(client, github, g, monkeypatch):
    corps = {"actif": True}
    for r in ROUTES:
        url = f"/api/mises-a-jour/{r}"
        assert client.post(url, json=corps, headers={"Host": "127.0.0.1"}).status_code == 403                                 # une autre page
        assert client.post(url, json=corps, headers={**ICI, "Origin": "https://ailleurs.example"}).status_code == 403
        assert client.post(url, json=corps, headers=H).status_code == 403                                                    # pas depuis ce PC
        assert client.post(url, json=corps, headers={**ICI, "X-Forwarded-For": "1.2.3.4"}).status_code == 403                # par un relais
        assert client.get(url, headers=ICI).status_code in (404, 405)
    assert client.get("/api/mises-a-jour", headers=H).json() == {"disponible": False}

    def exiger(a):
        from fastapi import HTTPException
        raise HTTPException(428, "empreinte")
    client.app.state.empreinte_exigee = exiger
    assert all(client.post(f"/api/mises-a-jour/{r}", json=corps, headers=ICI).status_code == 428 for r in ROUTES)
    assert client.post("/api/bienvenue/question/mises_a_jour", json={"choix": "oui"}, headers=ICI).status_code == 428
    client.cookies.clear()
    assert all(client.post(f"/api/mises-a-jour/{r}", json=corps, headers=ICI).status_code == 401 for r in ROUTES)
    assert not github.demandes and not g.base.lire_etat(mise_a_jour.CLE)


def test_aucun_outil_ne_mene_aux_mises_a_jour():
    for f in Path(outils.__file__).parent.rglob("*.py"):
        if "mise_a_jour" in f.read_text(encoding="utf-8"):
            assert f.name in {"mise_a_jour.py", "mise_a_jour_root.py", "mise_a_jour_source.py", "mises_a_jour.py", "signature.py", "application.py", "bienvenue.py",
                              "app.py", "serveur.py", "__init__.py"}, f


def test_parcours_dans_l_interface(client, github, g):
    github.publier("0.1.0-beta.2")
    assert client.get("/api/mises-a-jour", headers=ICI).json()["accepte"] is None
    r = client.post("/api/mises-a-jour/reglage", json={"actif": True}, headers=ICI).json()
    assert r["accepte"] is True and client.post("/api/mises-a-jour/reglage", json={"actif": "oui"}, headers=ICI).status_code == 400
    r = client.post("/api/mises-a-jour/verifier", headers=ICI).json()
    assert r["nouvelle"]["nouveautes"] == ["Du neuf"] and r["montrer"]
    g.reglages.regler_langue("en")
    assert client.get("/api/mises-a-jour", headers=ICI).json()["nouvelle"]["nouveautes"] == ["Something new"]
    github.panne = lambda r: httpx.Response(404)
    e = client.post("/api/mises-a-jour/verifier", headers=ICI)
    assert e.status_code == 400 and e.json()["erreur"] == "the list of versions is not available right now"


def test_agents_nommes_dans_la_langue(client, github, g, monkeypatch):
    github.publier("0.1.0-beta.2")
    client.post("/api/mises-a-jour/verifier", headers=ICI)
    g.mises_a_jour.orch = Orch()
    g.mises_a_jour.orch.noms = ["Rédacteur", "Zoé"]
    g.reglages.regler_langue("en")
    assert client.post("/api/mises-a-jour/installer", headers=ICI).json()["occupes"] == ["Writer", "Zoé"]


def test_question_du_premier_lancement(client, github, g, monkeypatch):
    etapes = [x["id"] for x in client.get("/api/bienvenue/etat", headers=ICI).json()["etapes"]]
    assert etapes == [e for e in bienvenue.ETAPES if e not in ("raccourci", "barre")]      # pas lancé par la fenêtre
    q = client.get("/api/bienvenue/question/mises_a_jour", headers=ICI).json()
    assert "GitHub" in q["choix"][0]["detail"] and not g.base.lire_etat(mise_a_jour.CLE) and not github.demandes
    assert client.post("/api/bienvenue/question/mises_a_jour", json={"choix": ""}, headers=ICI).status_code == 400
    assert client.post("/api/bienvenue/question/mises_a_jour", json={"passer": True}, headers=ICI).json()["etat"] == "passe"
    assert g.mises_a_jour.etat()["accepte"] is None                 # passer n'est pas un oui
    for choix, voulu in (("non", False), ("oui", True)):
        assert client.post("/api/bienvenue/question/mises_a_jour", json={"choix": choix}, headers=ICI).json()["ok"]
        assert g.mises_a_jour.etat()["accepte"] is voulu and client.get("/api/bienvenue/resume", headers=ICI).json()["mises_a_jour"] is voulu
    assert not github.demandes
    monkeypatch.setattr(application, "paquet", dict)
    etapes = [x["id"] for x in client.get("/api/bienvenue/etat", headers=ICI).json()["etapes"]]
    assert "mises_a_jour" not in etapes and len(etapes) == len(bienvenue.ETAPES) - 3


def test_reste_ouvert_une_seule_demande_par_jour(maj, github, monkeypatch):
    maj.accepter(True)
    maintenant, tours = time.time(), []

    class Arret:                                                # chaque tour de veille avance d'une heure
        def wait(self, _):
            tours.append(1)
            monkeypatch.setattr(mise_a_jour.time, "time", lambda h=len(tours): maintenant + h * 3600)
            return len(tours) > 26
    maj.veiller(Arret())
    assert len(github.demandes) == 2                            # à l'ouverture, puis le lendemain


def test_question_passee_reposee_a_une_ouverture_suivante(g, github, monkeypatch):
    installe(monkeypatch)

    def ouvrir():
        maj = creer_app(g, None, {"testserver"}).state.mises_a_jour
        maj.active, maj._client = True, github.client
        return maj
    maj = ouvrir()
    bienvenue.repondre(g, "mises_a_jour", {"passer": True})
    bienvenue.terminer(g)
    assert maj.etat()["demander"] is False                      # elle vient de la passer
    maj = ouvrir()
    assert maj.etat()["demander"] is True and not maj.verifier()["nouvelle"] and not github.demandes
    maj.accepter(False)
    assert maj.etat()["demander"] is False and ouvrir().etat()["demander"] is False      # un non reste un non
    maj.accepter(True)
    assert ouvrir().etat()["demander"] is False


def test_resultat_montre_une_fois(client, maison):
    mise_a_jour._noter({"etape": "reussie", "version": "0.1.0-beta.1"})
    assert client.get("/api/mises-a-jour", headers=ICI).json()["resultat"] == {"fin": "reussie", "version": "0.1.0-beta.1"}
    client.post("/api/mises-a-jour/vu", headers=ICI)
    assert client.get("/api/mises-a-jour", headers=ICI).json()["resultat"] is None


def test_une_version_qui_vient_de_rater_n_est_pas_reproposee_aussitot(maj, github):
    maj.accepter(True)
    github.publier("0.1.0-beta.2")
    mise_a_jour._noter({"etape": "annulee", "version": "0.1.0-beta.2"})
    assert maj.verifier()["montrer"]
    maj.vu()
    assert not maj.etat()["montrer"] and maj.etat()["nouvelle"] and maj.etat()["resultat"] is None


def test_phrases_traduites():
    """Chaque refus ou panne écrit dans ces modules existe en anglais."""
    import re
    for f in ("signature.py", "mise_a_jour.py", "web/mises_a_jour.py"):
        for brut in re.findall(r'(?:Refusee|ErreurTelechargement|ValueError|ALaMain)\(f?"([^"]+)"', (RACINE / "guilde" / f).read_text(encoding="utf-8")):
            texte = re.sub(r"\{[^}]+\}", lambda m: "Flamou" if m[0] == "{PRODUIT}" else "X1", brut)
            assert i18n.depuis_source(texte, "en") != texte, brut


# --- c'est l'écran qui confirme, pas le serveur ----------------------------------------------------------------------

@pytest.fixture
def posee(maison, monkeypatch):
    """beta.2 vient d'être installée et tourne ; elle n'a encore rien montré."""
    def poser(genre="appimage"):
        installe(monkeypatch, genre, "0.1.0-beta.2")
        mise_a_jour._noter({"etape": "installee", "de": "0.1.0-beta.1", "vers": "0.1.0-beta.2", "genre": genre})
        return mise_a_jour.dossier()
    monkeypatch.setattr(mise_a_jour, "DELAI_ECRAN", 0.05)
    monkeypatch.setattr(systeme, "installer_dans_le_menu", lambda *a: None)
    return poser


def _surveiller(page, navigateur=False):
    mise_a_jour.surveiller_l_ecran(lambda: page, navigateur, threading.Event())


@pytest.mark.parametrize("page, navigateur", [(False, False), (True, False), (True, True)])
def test_page_qui_ne_demarre_pas_l_ancienne_revient(posee, page, navigateur):
    d = posee()
    _surveiller(page, navigateur)
    assert (d / "echec").exists() and not (d / "confirmee").exists() and mise_a_jour.a_confirmer()
    mise_a_jour.confirmer()                      # trop tard : l'ancienne est déjà en route
    assert not (d / "confirmee").exists() and mise_a_jour.a_confirmer()
    mise_a_jour.reprendre(d.parent)              # le PC s'est éteint entre-temps : cette version a de nouveau sa chance
    assert not (d / "echec").exists()


def test_navigateur_jamais_ouvert_n_annule_pas_une_mise_a_jour_reussie(posee):
    d = posee()
    _surveiller(False, navigateur=True)
    assert (d / "confirmee").exists() and not (d / "echec").exists() and mise_a_jour._note()["etape"] == "reussie"


def test_page_affichee_a_temps(posee):
    d = posee()
    mise_a_jour.confirmer()
    _surveiller(True)
    assert (d / "confirmee").exists() and not (d / "echec").exists()


def test_deb_affiche_en_retard_reste_confirme(posee):
    """Le .deb ne revient pas en arrière tout seul : une page lente finit quand même par confirmer."""
    posee("deb")
    _surveiller(True)
    mise_a_jour.confirmer()
    assert mise_a_jour._note()["etape"] == "reussie"


def test_la_page_confirme_elle_meme(g, github, posee):
    d = posee()
    app = creer_app(g, None, {"testserver", "127.0.0.1"})
    maj, dire = app.state.mises_a_jour, "/api/mises-a-jour/affichee"
    maj.active, maj._client, app.state.fenetre = True, github.client, application.Fenetre(None, None)
    with TestClient(app, client=("127.0.0.1", 5000)) as c:
        assert not app.state.page_demandee and c.get("/").status_code == 200 and app.state.page_demandee
        assert mise_a_jour.a_confirmer()                                                 # la page servie ne suffit pas
        assert c.post(dire, json={}, headers={"Host": "127.0.0.1"}).status_code == 403    # sans l'en-tête de l'interface
        c.post(dire, json={"porte": True}, headers=ICI)                                  # « pas autorisé » dans notre fenêtre : une panne
        assert mise_a_jour.a_confirmer()
        app.state.fenetre = application.Navigateur()
        assert c.post(dire, json={"porte": True}, headers=ICI).status_code == 200
        assert (d / "confirmee").exists() and not mise_a_jour.a_confirmer()


def test_l_ancienne_version_ne_repond_pas_a_la_place_de_la_nouvelle(posee, monkeypatch):
    """Vu dans un vrai passage : l'ancienne page s'affiche juste avant de se fermer, et annonçait un échec à tort."""
    posee()
    note = {**mise_a_jour._note(), "seance": mise_a_jour.SEANCE}
    mise_a_jour._noter(note)
    installe(monkeypatch, version="0.1.0-beta.1")
    mise_a_jour.confirmer()
    assert mise_a_jour._note() == note
    monkeypatch.setattr(mise_a_jour, "SEANCE", "un autre démarrage")
    mise_a_jour.confirmer()                      # l'ancienne, revenue après un échec : là, elle le dit
    assert mise_a_jour._note()["etape"] == "annulee"


def test_un_autre_appareil_ne_confirme_pas(g, github, posee):
    posee()
    app = creer_app(g, None, {"testserver", "127.0.0.1"})
    app.state.mises_a_jour.active, app.state.fenetre = True, application.Fenetre(None, None)
    with TestClient(app, client=("100.64.0.1", 5000)) as c:
        c.post("/api/mises-a-jour/affichee", json={}, headers=ICI)
    assert mise_a_jour.a_confirmer()


def test_les_delais_laissent_le_temps_a_un_pc_lent():
    nsi = (RACINE / "construction/installateur.nsi").read_text(encoding="utf-8")
    assert "!define DELAI 1200" in nsi and mise_a_jour.DELAI == 600 and mise_a_jour.DELAI > 3 * mise_a_jour.DELAI_ECRAN
