"""Installer à la demande un outil à modèle ou environnement à télécharger : la carte, l'accord, la progression, la reprise de
l'appel. Un petit serveur HTTP local fait office de site de téléchargement ; l'outil est un faux (rien de lourd n'est lu)."""

import hashlib
import http.server
import io
import json
import os
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde import installation, permissions
from guilde.app import initialiser
from guilde.web.acces import Acces
from guilde.installation import Environnement, Fichier, Installations, Manifeste
from guilde.outils import ContexteTour
from guilde.web.serveur import creer_app

from conftest import appel

H = {"X-Guilde": "1"}
CONTENU = bytes(range(256)) * 400                    # 100 Ko
SHA = hashlib.sha256(CONTENU).hexdigest()


class Site:
    """Un faux site de téléchargement : sert des fichiers (avec reprise par Range) et compte les requêtes."""

    def __init__(self, fichiers: dict[str, bytes], lent: float = 0.0):
        self.fichiers, self.requetes, self.plages, self.lent = fichiers, [], [], lent
        site = self

        class Gestion(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                site.requetes.append(self.path)
                donnees = site.fichiers.get(self.path)
                if donnees is None:
                    self.send_error(404)
                    return
                debut = 0
                if plage := self.headers.get("Range"):
                    site.plages.append(plage)
                    debut = int(plage.split("=")[1].split("-")[0])
                self.send_response(206 if debut else 200)
                self.send_header("Content-Length", str(len(donnees) - debut))
                self.end_headers()
                for i in range(debut, len(donnees), 20000):
                    self.wfile.write(donnees[i:i + 20000])
                    self.wfile.flush()
                    if site.lent:
                        time.sleep(site.lent)

        self.serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Gestion)
        self.url = f"http://127.0.0.1:{self.serveur.server_port}"
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()

    def fermer(self):
        self.serveur.shutdown()
        self.serveur.server_close()


@pytest.fixture
def site():
    s = Site({"/modele.bin": CONTENU})
    yield s
    s.fermer()


def manifeste(site, tmp_path, **plus) -> Manifeste:
    return Manifeste(
        id="faux", nom="Faux outil", phrase="Fait semblant, en local.", outils=("visage_en_3d",), licence="Apache 2.0",
        sources=("https://exemple.test/faux",), racine=lambda: tmp_path / "faux-outil",
        fichiers=(Fichier(f"{site.url}/modele.bin", "modeles/modele.bin", len(CONTENU), SHA),), **plus)


def brancher(g, m, monkeypatch, hotes=("127.0.0.1",)) -> Installations:
    inst = Installations(g.base, g.validations, g.equipe, [m], hotes=hotes)
    inst.apres_installation, inst.donner_a_tous = g.apres_installation, g.donner_outil_a_tous
    g.outils.installations = inst
    # l'outil lui-même est un faux : seul compte le chemin « appel → carte → installation → appel rejoué »
    monkeypatch.setattr(g.outils, "_visage_en_3d", lambda a, ctx: {"ok": True, "recu": a}, raising=False)
    permissions.regler_famille(g, "majordome", "3d", False)
    return inst


def ctx(g, agent="majordome") -> ContexteTour:
    f = g.fils.obtenir(f"prive:{agent}")
    return ContexteTour(agent=g.moteur.agent(agent), tour=None, fil=f, portees=g.fils.portees(f, agent))


def appeler(g, outil="visage_en_3d", agent="majordome", **args) -> dict:
    return json.loads(g.outils.executer(outil, json.dumps(args), ctx(g, agent)))


def attendre(inst, ident, etats, delai=30):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if (e := inst.etat(ident))["etat"] in etats:
            return e
        time.sleep(0.05)
    raise AssertionError(f"état {inst.etat(ident)['etat']} au lieu de {etats}")


def signaux(g) -> list[tuple[str, dict]]:
    return [(r["type"], json.loads(r["donnees"])) for r in g.base.tous("SELECT * FROM signaux ORDER BY id")
            if r["type"].startswith("installation")]


def textes(g, fil="prive:majordome") -> str:
    return "\n".join(r["texte"] for r in g.base.tous("SELECT texte FROM journal WHERE fil=? ORDER BY id", (fil,)))


def attendre_textes(g, *morceaux, delai=10) -> str:
    """Le journal de l'agent quand tous les morceaux y sont : le rejeu de l'appel s'écrit un instant après l'état « pret »."""
    fin = time.monotonic() + delai
    while time.monotonic() < fin and not all(m in textes(g) for m in morceaux):
        time.sleep(0.05)
    return textes(g)


def test_appel_hors_famille_carte_puis_accord_puis_appel_rejoue(g, site, tmp_path, monkeypatch):
    inst = brancher(g, manifeste(site, tmp_path), monkeypatch)
    assert "visage_en_3d" not in g.outils.noms_outils("majordome", "prive:majordome")
    r = appeler(g, fichier="photo.png")
    assert r["en_attente_validation"].startswith("V-") and "RIEN N'EST FAIT" in r["info"]
    assert site.requetes == [] and not (tmp_path / "faux-outil").exists()      # sans clic, rien ne part
    v = g.validations.en_attente()[0]
    d = g.validations.details(v["id"])
    assert v["outil"] == "installer_outil" and d["genre"] == "installation" and d["id"] == "faux"
    assert d["nom"] == "Faux outil" and d["phrase"].startswith("Fait semblant") and d["licence"] == "Apache 2.0"
    assert d["taille_octets"] == len(CONTENU) and d["place_requise"] == int(len(CONTENU) * 1.2)
    assert d["python_portable"] is None and d["plateforme_ok"] and d["donner_a_tous"] is False
    assert signaux(g)[0][0] == "installation_proposee" and signaux(g)[0][1]["carte"] == v["id"]
    with pytest.raises(ValueError):
        g.decider(v["id"], "toujours")                     # une carte d'installation se confirme ou se refuse

    g.decider(v["id"], "confirmer")
    e = attendre(inst, "faux", {"pret"})
    assert (tmp_path / "faux-outil" / "modeles" / "modele.bin").read_bytes() == CONTENU
    types = [t for t, _ in signaux(g)]
    assert types[0] == "installation_proposee" and "installation_progression" in types and types[-1] == "installation_terminee"
    prog = next(x for t, x in signaux(g) if t == "installation_progression")
    assert set(prog) >= {"id_installation", "etape", "etape_libelle", "pourcent", "octets_faits", "octets_total", "vitesse", "reste_s"}
    t = attendre_textes(g, "installé", '"recu":{"fichier":"photo.png"}')
    assert "installé" in t and '"recu":{"fichier":"photo.png"}' in t                           # l'appel a été rejoué
    assert "visage_en_3d" in g.outils.noms_outils("majordome", "prive:majordome")             # et l'agent l'a gardé
    assert e["etat"] == "pret" and e["carte"] is None
    assert appeler(g, fichier="b.png")["recu"] == {"fichier": "b.png"}                         # prêt : plus de carte


def test_refus_rien_ne_part_et_l_agent_est_prevenu(g, site, tmp_path, monkeypatch):
    inst = brancher(g, manifeste(site, tmp_path), monkeypatch)
    appeler(g, fichier="p.png")
    n = g.validations.en_attente()[0]["id"]
    g.decider(n, "refuser")
    assert site.requetes == [] and inst.etat("faux")["etat"] == "absent" and not (tmp_path / "faux-outil").exists()
    assert "refusée" in textes(g)


def test_l_agent_ne_peut_pas_lancer_l_installation_lui_meme(g, site, tmp_path, monkeypatch):
    brancher(g, manifeste(site, tmp_path), monkeypatch)
    r = appeler(g, "installer_outil", id="faux")
    assert "outil inconnu" in r["erreur"] and site.requetes == []


def test_une_seule_carte_par_outil_et_tous_les_appels_sont_rejoues(g, site, tmp_path, monkeypatch):
    inst = brancher(g, manifeste(site, tmp_path), monkeypatch)
    n1 = appeler(g, fichier="a.png")["en_attente_validation"]
    n2 = appeler(g, fichier="b.png")["en_attente_validation"]
    assert n1 == n2 and len(g.validations.en_attente()) == 1
    g.decider(int(n1[2:]), "confirmer")
    attendre(inst, "faux", {"pret"})
    t = attendre_textes(g, '"fichier":"a.png"', '"fichier":"b.png"')
    assert '"fichier":"a.png"' in t and '"fichier":"b.png"' in t


def test_demander_outil_pose_la_carte_d_installation_puis_donne_l_outil(g, site, tmp_path, monkeypatch):
    inst = brancher(g, manifeste(site, tmp_path), monkeypatch)
    r = appeler(g, "demander_outil", nom="visage_en_3d", pourquoi="transformer une photo")
    assert r["en_attente_validation"].startswith("V-")
    assert g.validations.details(g.validations.en_attente()[0]["id"])["genre"] == "installation"
    g.decider(int(r["en_attente_validation"][2:]), "confirmer")
    attendre(inst, "faux", {"pret"})
    assert "tu as maintenant l'outil visage_en_3d" in attendre_textes(g, "tu as maintenant l'outil visage_en_3d")
    assert "visage_en_3d" in g.outils.noms_outils("majordome", "prive:majordome")


def test_donner_a_tous_les_agents(g, site, tmp_path, monkeypatch):
    initialiser(g, "relecteur")
    inst = brancher(g, manifeste(site, tmp_path), monkeypatch)
    autre = next(a for a in g.equipe.agents() if a != "majordome")
    permissions.regler_famille(g, autre, "3d", False)
    n = int(appeler(g, fichier="a.png")["en_attente_validation"][2:])
    inst.regler_tous_agents("faux", True)
    g.decider(n, "confirmer")
    attendre(inst, "faux", {"pret"})
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and "visage_en_3d" not in g.outils.noms_outils(autre):
        time.sleep(0.05)
    assert all("visage_en_3d" in g.outils.noms_outils(a) for a in g.equipe.agents())


def test_outil_inconnu_des_familles_n_empeche_pas_de_rejouer_l_appel(g, site, tmp_path, monkeypatch):
    inst = brancher(g, manifeste(site, tmp_path), monkeypatch)
    n = int(appeler(g, fichier="a.png")["en_attente_validation"][2:])
    def refuser(outil):
        raise ValueError("outil inconnu")
    inst.donner_a_tous = refuser
    inst.regler_tous_agents("faux", True)
    g.decider(n, "confirmer")
    attendre(inst, "faux", {"pret"})
    assert "Voici le résultat de ton appel" in attendre_textes(g, "Voici le résultat de ton appel")
    assert inst.etat("faux")["etat"] == "pret"
    assert any("donné à tous ignoré" in str(tuple(l)) for l in g.base.tous("SELECT * FROM audit"))


def test_empreinte_fausse_echec_clair_et_rien_de_garde(g, tmp_path, monkeypatch):
    site = Site({"/modele.bin": CONTENU[:-1] + b"x"})
    try:
        inst = brancher(g, manifeste(site, tmp_path), monkeypatch)
        g.decider(int(appeler(g, fichier="a.png")["en_attente_validation"][2:]), "confirmer")
        e = attendre(inst, "faux", {"echec"})
        assert "empreinte" in e["erreur"] and e["reprise_possible"]
        assert not (tmp_path / "faux-outil" / "modeles" / "modele.bin").exists()
        assert signaux(g)[-1][0] == "installation_erreur" and signaux(g)[-1][1]["reprise_possible"] is True
        assert not inst.pret(inst.manifeste("faux"))
    finally:
        site.fermer()


def test_adresse_hors_liste_blanche_refusee_sans_aucune_requete(g, site, tmp_path, monkeypatch):
    inst = brancher(g, manifeste(site, tmp_path), monkeypatch, hotes=installation.HOTES)
    g.decider(int(appeler(g, fichier="a.png")["en_attente_validation"][2:]), "confirmer")
    e = attendre(inst, "faux", {"echec"})
    assert "non autorisée" in e["erreur"] and site.requetes == []


def test_place_insuffisante_pas_de_carte(g, site, tmp_path, monkeypatch):
    inst = brancher(g, manifeste(site, tmp_path), monkeypatch)
    monkeypatch.setattr(inst, "_place_libre", lambda m: 10)
    r = appeler(g, fichier="a.png")
    assert "place libre" in r["erreur"] and not g.validations.en_attente()


def test_pas_pour_ce_type_de_pc(g, site, tmp_path, monkeypatch):
    brancher(g, manifeste(site, tmp_path, plateformes=("plan9",)), monkeypatch)
    r = appeler(g, fichier="a.png")
    assert "ne peut pas être installé ici" in r["erreur"] and not g.validations.en_attente()


def test_reprise_d_un_telechargement_coupe(g, site, tmp_path, monkeypatch):
    inst = brancher(g, manifeste(site, tmp_path), monkeypatch)
    cible = tmp_path / "faux-outil" / "modeles" / "modele.bin"
    cible.parent.mkdir(parents=True)
    (cible.parent / "modele.bin.part").write_bytes(CONTENU[:40000])
    g.decider(int(appeler(g, fichier="a.png")["en_attente_validation"][2:]), "confirmer")
    attendre(inst, "faux", {"pret"})
    assert cible.read_bytes() == CONTENU and site.plages == ["bytes=40000-"]


def test_annuler_efface_le_morceau_en_cours_et_la_reprise_repart(g, tmp_path, monkeypatch):
    site = Site({"/modele.bin": CONTENU}, lent=0.4)
    try:
        inst = brancher(g, manifeste(site, tmp_path), monkeypatch)
        g.decider(int(appeler(g, fichier="a.png")["en_attente_validation"][2:]), "confirmer")
        attendre(inst, "faux", {"en_cours"})
        time.sleep(0.6)
        e = inst.annuler("faux")
        assert e["etat"] == "annulee" and e["reprise_possible"]
        assert not list((tmp_path / "faux-outil").rglob("*.part"))
        site.lent = 0
        inst.reprendre("faux")
        attendre(inst, "faux", {"pret"})
    finally:
        site.fermer()


def test_un_arret_du_programme_laisse_l_installation_a_reprendre(g, site, tmp_path, monkeypatch):
    brancher(g, manifeste(site, tmp_path), monkeypatch)
    g.base.ecrire_etat("installation:faux", {"etat": "en_cours", "appels": []})
    inst = Installations(g.base, g.validations, g.equipe, [manifeste(site, tmp_path)], hotes=("127.0.0.1",))
    assert inst.etat("faux")["etat"] == "interrompu" and inst.etat("faux")["reprise_possible"]


def _roue() -> bytes:
    """Un paquet Python minuscule, déjà construit (pip l'installe sans réseau)."""
    sortie = io.BytesIO()
    with zipfile.ZipFile(sortie, "w") as z:
        z.writestr("fauxpkg/__init__.py", "VALEUR = 42\n")
        z.writestr("fauxpkg-1.0.dist-info/METADATA", "Metadata-Version: 2.1\nName: fauxpkg\nVersion: 1.0\n")
        z.writestr("fauxpkg-1.0.dist-info/WHEEL", "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
        z.writestr("fauxpkg-1.0.dist-info/RECORD", "")
    return sortie.getvalue()


def _zip(fichiers: dict[str, bytes]) -> bytes:
    sortie = io.BytesIO()
    with zipfile.ZipFile(sortie, "w") as z:
        for nom, d in fichiers.items():
            z.writestr(nom, d)
    return sortie.getvalue()


def test_archive_dossier_de_tete_retire_environnement_pip_et_essai(g, tmp_path, monkeypatch):
    roue = _roue()
    site = Site({"/depot.zip": _zip({"depot-abc123/lisez.txt": b"salut", "depot-abc123/src/a.py": b"x=1"}),
                 "/fauxpkg-1.0-py3-none-any.whl": roue})
    try:
        env = Environnement("venv", ((3, 12), (3, 13), (3, 14)), ("{racine}/paquets/fauxpkg-1.0-py3-none-any.whl",), 5_000_000,
                            essai=("-c", "import fauxpkg; assert fauxpkg.VALEUR == 42"))
        m = Manifeste(id="faux", nom="Faux", phrase="Fait semblant.", outils=("visage_en_3d",), licence="MIT", sources=(),
                      racine=lambda: tmp_path / "o", environnement=env, fichiers=(
                          Fichier(f"{site.url}/depot.zip", "depot", archive=True),
                          Fichier(f"{site.url}/fauxpkg-1.0-py3-none-any.whl", "paquets/fauxpkg-1.0-py3-none-any.whl")))
        monkeypatch.setenv("UV_PYTHON_INSTALL_DIR", str(Path.home() / ".local" / "share" / "uv" / "python"))     # les tests changent XDG_DATA_HOME
        inst = brancher(g, m, monkeypatch)
        if inst._python(m) is None:
            pytest.skip("aucun Python capable de créer un environnement (venv) sur cette machine")
        r = appeler(g, fichier="a.png")
        assert "en_attente_validation" in r, r
        g.decider(int(r["en_attente_validation"][2:]), "confirmer")
        attendre(inst, "faux", {"pret"}, delai=180)
        assert (tmp_path / "o" / "depot" / "lisez.txt").read_text() == "salut" and (tmp_path / "o" / "depot" / "src" / "a.py").exists()
        assert not (tmp_path / "o" / installation.DEJA_LA).exists()
        assert any(t == "installation_progression" and x["etape"] == "paquets" for t, x in signaux(g))
    finally:
        site.fermer()


def test_une_archive_qui_sort_de_son_dossier_est_refusee(g, tmp_path, monkeypatch):
    site = Site({"/depot.zip": _zip({"depot/ok.txt": b"x", "depot/../../evil.txt": b"mal"})})
    try:
        m = Manifeste(id="faux", nom="Faux", phrase="x.", outils=("visage_en_3d",), licence="MIT", sources=(),
                      racine=lambda: tmp_path / "o", fichiers=(Fichier(f"{site.url}/depot.zip", "depot", archive=True),))
        inst = brancher(g, m, monkeypatch)
        g.decider(int(appeler(g, fichier="a.png")["en_attente_validation"][2:]), "confirmer")
        e = attendre(inst, "faux", {"echec"})
        assert "hors de son dossier" in e["erreur"] and not (tmp_path / "evil.txt").exists()
    finally:
        site.fermer()


def test_python_portable_dit_sur_la_carte_quand_aucun_python_ne_convient(g, site, tmp_path, monkeypatch):
    portable = Fichier(f"{site.url}/modele.bin", "python-portable.tar.gz", 40_000_000, "", archive=True)
    env = Environnement("venv", ((2, 7),), (), 1_000_000, portable=((installation.plateforme(), portable),))
    inst = brancher(g, manifeste(site, tmp_path, environnement=env), monkeypatch)
    appeler(g, fichier="a.png")
    d = g.validations.details(g.validations.en_attente()[0]["id"])
    assert d["python_portable"]["necessaire"] and d["python_portable"]["taille_octets"] == 40_000_000
    assert "Python officiel portable" in d["python_portable"]["phrase"] and "40 Mo" in d["python_portable"]["phrase"]
    assert "Python portable 40 Mo" in g.validations.en_attente()[0]["resume"]
    assert d["taille_octets"] == len(CONTENU) + 1_000_000 + 40_000_000


# --- l'API (docs/INSTALLATION-OUTILS.md) ---------------------------------------------------------

@pytest.fixture
def client(g, faux):
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        code = Acces(g.base).creer_code("test")
        assert c.post("/api/appairer", json={"code": code, "nom": "PC"}, headers=H).status_code == 200
        yield c


def test_api_cycle_complet(g, client, site, tmp_path, monkeypatch):
    inst = brancher(g, manifeste(site, tmp_path), monkeypatch)
    liste = client.get("/api/installations").json()["installations"]
    assert [x["id"] for x in liste] == ["faux"] and liste[0]["etat"] == "absent" and liste[0]["carte"] is None
    assert client.get("/api/installations/inconnu").status_code == 404
    appeler(g, fichier="a.png")
    e = client.get("/api/installations/faux").json()
    assert e["etat"] == "proposee" and e["carte"] and e["progression"] is None
    assert client.post("/api/installations/faux/accepter", json={}).status_code == 403          # sans X-Guilde : refusé
    assert site.requetes == []
    r = client.post("/api/installations/faux/accepter", json={"tous_agents": False}, headers=H)
    assert r.status_code == 200 and r.json()["etat"] in ("en_cours", "pret")
    attendre(inst, "faux", {"pret"})
    assert client.get("/api/installations/faux").json()["etat"] == "pret"
    assert "installé" in attendre_textes(g, "installé")


def test_api_refuser_annuler_reprendre(g, client, site, tmp_path, monkeypatch):
    brancher(g, manifeste(site, tmp_path), monkeypatch)
    assert client.post("/api/installations/faux/refuser", headers=H).status_code == 409        # rien à refuser
    n = appeler(g, fichier="a.png")["en_attente_validation"]
    assert client.post("/api/installations/faux/refuser", headers=H).status_code == 200
    assert signaux(g)[-1][0] == "installation_refusee" and g.validations.en_attente() == []
    assert client.post("/api/installations/faux/annuler", headers=H).status_code in (400, 409)
    assert client.post("/api/installations/faux/reprendre", headers=H).status_code in (400, 409)
    assert n.startswith("V-")


def test_acceptation_sans_carte_lance_directement(g, client, site, tmp_path, monkeypatch):
    inst = brancher(g, manifeste(site, tmp_path), monkeypatch)
    assert client.post("/api/installations/faux/accepter", headers=H).status_code == 200      # l'utilisateur installe de lui-même
    attendre(inst, "faux", {"pret"})
    assert (tmp_path / "faux-outil" / "modeles" / "modele.bin").exists()



def test_un_agent_qui_redemande_pendant_l_installation_n_est_rejoue_qu_une_fois(g, tmp_path, monkeypatch):
    site = Site({"/modele.bin": CONTENU}, lent=0.4)
    try:
        inst = brancher(g, manifeste(site, tmp_path), monkeypatch)
        n = int(appeler(g, fichier="a.png")["en_attente_validation"][2:])
        g.decider(n, "confirmer")
        r = appeler(g, fichier="a.png")
        assert r["installation_en_cours"] == "faux" and "RIEN n'est fait" in r["info"]
        assert inst.etat("faux")["progression"] is not None and not any(k.startswith("_") for k in inst.etat("faux")["progression"])
        site.lent = 0
        attendre(inst, "faux", {"pret"})
        time.sleep(0.5)
        assert textes(g).count("Voici le résultat de ton appel") == 1
    finally:
        site.fermer()

def test_fichiers_produits_par_l_appel_rejoue_sont_joints_au_message(g, site, tmp_path, monkeypatch):
    inst = brancher(g, manifeste(site, tmp_path), monkeypatch)

    def produire(a, c):
        info = g.outils.pieces.ajouter("tete.glb", "", b"glTF-faux")
        c.pieces_produites.append({k: info[k] for k in ("id", "nom", "type", "taille")})
        return {"ok": True}

    monkeypatch.setattr(g.outils, "_visage_en_3d", produire, raising=False)
    appeler(g, fichier="photo.png")
    g.decider(g.validations.en_attente()[0]["id"], "confirmer")
    attendre(inst, "faux", {"pret"})
    attendre_textes(g, "est installé")                                   # le rejeu s'écrit un instant après l'état « pret »
    lignes = [r for r in g.base.tous("SELECT meta FROM journal WHERE fil=? ORDER BY id", ("prive:majordome",)) if r["meta"]]
    pieces = [x for r in lignes for x in json.loads(r["meta"]).get("pieces", [])]
    assert [x["nom"] for x in pieces] == ["tete.glb"]
    assert g.outils.pieces.fichier(pieces[0]["id"])


def test_runtime_windows_pose_les_dll_a_cote_du_python_portable_de_l_outil(g, tmp_path, monkeypatch):
    """Windows neuf sans Visual C++ : msvc-runtime est posé dans l'environnement, ses DLL copiées à côté du Python portable."""
    m = Manifeste(id="faux", nom="Faux", phrase="x.", outils=("visage_en_3d",), licence="MIT", sources=(), racine=lambda: tmp_path / "o")
    lances = []

    def lancer(cmd, **k):
        lances.append(cmd)
        scripts = tmp_path / "o" / "venv" / "Scripts"
        scripts.mkdir(parents=True, exist_ok=True)
        (scripts / "msvcp140.dll").write_bytes(b"neuf")
        (scripts / "vcruntime140.dll").write_bytes(b"neuf")
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    inst = Installations(g.base, g.validations, g.equipe, [m], lancer=lancer)
    monkeypatch.setattr(inst, "_python_venv", lambda m: tmp_path / "o" / "venv" / "Scripts" / "python.exe")
    portable = tmp_path / "o" / "python-portable"
    monkeypatch.setattr(inst, "_python_portable", lambda m: portable / "python.exe")
    assert inst._runtime_windows(m) is False and not lances               # pas de Python portable : un Python du PC n'est pas touché
    portable.mkdir(parents=True)
    (portable / "python.exe").write_bytes(b"")
    (portable / "vcruntime140.dll").write_bytes(b"deja la")
    assert inst._runtime_windows(m) is True
    assert "msvc-runtime" in lances[0]
    assert (portable / "msvcp140.dll").read_bytes() == b"neuf" and (portable / "vcruntime140.dll").read_bytes() == b"deja la"


def test_env_outil_met_le_dossier_du_python_en_tete_du_path_sous_windows(monkeypatch):
    """TensorFlow cherche msvcp140.dll dans le PATH : sous Windows, le dossier des DLL posées avec l'outil y passe en premier."""
    python = Path("C:/outil/venv/Scripts/python.exe") if installation.systeme.WINDOWS else Path("/outil/venv/bin/python")
    assert installation.systeme.env_outil(python, {"PATH": "x"})["PATH"] == (
        str(python.parent) + os.pathsep + "x" if installation.systeme.WINDOWS else "x")
    monkeypatch.setattr(installation.systeme, "WINDOWS", True)
    assert installation.systeme.env_outil(python, {"PATH": "x", "A": "1"}) == {"PATH": str(python.parent) + os.pathsep + "x", "A": "1"}



def test_runtime_windows_binaires_extrait_dll(g, tmp_path, monkeypatch):
    import subprocess
    import zipfile
    from guilde.installation import Manifeste

    inst = g.outils.installations
    racine = tmp_path / "dictee"
    (racine / "bin").mkdir(parents=True)
    (racine / "bin" / "whisper-server.exe").write_bytes(b"MZ")
    m = Manifeste(id="dictee", nom="Dictée", outils=(), licence="MIT", phrase="p", sources=("https://github.com",),
                  mentions=(), plateformes=("win32-x64",), racine=lambda: racine, fichiers=())
    monkeypatch.setenv("SystemRoot", str(tmp_path / "faux-windows"))

    def faux_lancer(cmd, **kw):
        dossier = Path(cmd[cmd.index("-d") + 1])
        roue = dossier / "msvc_runtime-14.51-cp314-cp314-win_amd64.whl"
        with zipfile.ZipFile(roue, "w") as z:
            z.writestr("msvc_runtime.data/data/Scripts/msvcp140.dll", b"MSVCP")
            z.writestr("msvc_runtime.data/data/Scripts/vcomp140.dll", b"VCOMP")
            z.writestr("msvc_runtime.data/data/Scripts/vcruntime140.dll", b"VCR")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(inst, "_lancer", faux_lancer)
    assert inst._runtime_windows_binaires(m) is True
    assert (racine / "bin" / "msvcp140.dll").read_bytes() == b"MSVCP"
    assert (racine / "bin" / "vcomp140.dll").read_bytes() == b"VCOMP"
    assert (racine / "bin" / "vcruntime140.dll").read_bytes() == b"VCR"
    assert not (racine / ".msvc-runtime-tmp").exists()
