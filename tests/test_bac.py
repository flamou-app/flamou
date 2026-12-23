"""A3 : le bac à sable. Les commandes y tournent vraiment, et essaient vraiment d'en sortir."""

import base64
import json
import os
import shutil
import socket
import subprocess
import threading
from pathlib import Path

import pytest

from conftest import WINDOWS, chez, lien, rouvrir
from guilde import bac, depot_enferme, enclos, permissions, systeme
from guilde.bac import Acces
from guilde.reglages import Reglages
from test_contenu_externe import cartes
from test_projets import _g, depot, outil  # noqa: F401

pret = pytest.mark.skipif(not bac.bac_a_sable(), reason=f"pas de bac à sable ici : {bac.etat()['raison']}")
L = bac.chez_linux                      # un chemin du PC, tel que les commandes le voient (le même sous Linux)


@pytest.fixture
def maison(tmp_path, monkeypatch):
    """Un faux dossier personnel avec ce qu'il ne faut jamais voir."""
    h = tmp_path / "maison"
    for f, t in {".ssh/id_ed25519": "CLE-SSH", "Documents/impots.txt": "SECRET-IMPOTS", ".config/guilde/env": "SECRET-ENV",
                 "Documents/recettes/crepes.txt": "farine"}.items():
        (h / f).parent.mkdir(parents=True, exist_ok=True)
        (h / f).write_text(t)
    return chez(monkeypatch, h)


def lancer(tmp_path, commande, acces=Acces(internet=False), **k):
    donnees = tmp_path / "d"
    donnees.mkdir(exist_ok=True)
    r = bac.lancer(["bash", "-c", commande], f"{bac.maison()}/travail", 20, acces, donnees, "a", **k)
    return {**r, "tout": r["sortie"] + r["erreurs"]}


# --- ce qu'elle voit -----------------------------------------------------------------------

@pret
def test_ni_fichiers_personnels_ni_donnees_ni_prises_de_connexion(tmp_path, maison):
    r = lancer(tmp_path, "cat ~/.ssh/id_ed25519 ~/Documents/impots.txt ~/.config/guilde/env; ls -A ~ /run /home /root /media /mnt; "
                         f"ls {tmp_path}/d; find / -name guilde.sqlite 2>/dev/null; env")
    assert "SECRET" not in r["tout"] and "CLE-SSH" not in r["tout"] and "guilde.sqlite" not in r["tout"]
    assert "DBUS" not in r["tout"] and "DISPLAY" not in r["tout"]           # ni trousseau, ni écran


@pret
def test_ni_les_autres_programmes_ni_le_systeme(tmp_path, maison):
    r = lancer(tmp_path, f"ls /proc/{os.getpid()} ; kill -0 {os.getpid()} && echo VU; touch /usr/x /etc/x /x; sudo -n true; echo fin")
    assert "VU" not in r["sortie"] and "fin" in r["sortie"] and not Path("/usr/x").exists()


@pret
@pytest.mark.skipif(WINDOWS, reason="pas de prises UNIX abstraites côté Windows ; WSL a son propre réseau, vu fermé ailleurs")
def test_prises_abstraites_et_programmes_du_pc_injoignables(tmp_path, maison):
    """L'écran X11 et bien des services écoutent sur une prise sans fichier : seul un réseau à part les cache."""
    ecoute = socket.create_server(("127.0.0.1", 0))
    abstraite = socket.socket(socket.AF_UNIX)
    abstraite.bind(f"\0guilde-essai-{os.getpid()}")
    abstraite.listen()
    code = ("import socket\n"
            f"for f, a in ((socket.AF_INET, ('127.0.0.1', {ecoute.getsockname()[1]})), (socket.AF_UNIX, chr(0) + 'guilde-essai-{os.getpid()}')):\n"
            "    s = socket.socket(f)\n    try: s.connect(a); print('JOINT')\n    except OSError: print('non')\n")
    for internet in (False, True):
        r = lancer(tmp_path, f"python3 -c \"{code}\"", Acces(internet=internet))
        assert r["sortie"].split() == ["non", "non"], r
    ecoute.close(), abstraite.close()


@pret
def test_rien_ne_survit_a_la_commande(tmp_path, maison):
    r = lancer(tmp_path, "(setsid nohup bash -c 'while :; do date > ~/travail/vivant; sleep 0.1; done' >/dev/null 2>&1 &) ; sleep 0.3; echo ok")
    assert "ok" in r["sortie"]
    f = tmp_path / "d" / "bac" / "a" / "travail" / "vivant"
    f.unlink()
    threading.Event().wait(0.5)
    assert not f.exists()


@pret
def test_son_dossier_de_travail_reste_et_n_est_qu_a_lui(tmp_path, maison):
    lancer(tmp_path, "echo note > ~/travail/n; echo cache > ~/.cache/c; echo perdu > ~/ailleurs")
    r = lancer(tmp_path, "cat ~/travail/n ~/.cache/c; ls ~/ailleurs")
    assert r["sortie"].split() == ["note", "cache"]
    r = bac.lancer(["bash", "-c", "ls -A ~/travail"], f"{bac.maison()}/travail", 20, Acces(), tmp_path / "d", "autre")
    assert r["sortie"] == ""


@pret
def test_programmes_inutilisables_d_ici_masques(tmp_path, maison):
    """Un projet qui s'enferme lui-même « si bubblewrap est là » (Forge) doit s'en passer, pas échouer."""
    for p in bac.etat()["inutilisables"]:
        r = lancer(tmp_path, f"python3 -c 'import shutil; print(shutil.which(\"{Path(p).name}\"))'")
        assert r["sortie"].strip() == "None"


def test_un_module_absent_n_est_pas_une_panne_d_internet():
    r = {"code": 1, "erreurs": "ModuleNotFoundError: No module named 'x'", "sortie": ""}
    assert bac.expliquer("python3 a.py", r, Acces(internet=False)) == ("", [])


# --- dossiers ouverts par l'utilisateur ------------------------------------------------------

@pret
def test_dossier_ouvert_en_lecture_puis_en_ecriture(tmp_path, maison):
    d = str(maison / "Documents" / "recettes")
    lit = lancer(tmp_path, f"cat '{L(d)}/crepes.txt'; echo x > '{L(d)}/n'; ls ~/Documents", Acces(dossiers=((d, False),)))
    assert "farine" in lit["sortie"] and "impots" not in lit["sortie"] and not (Path(d) / "n").exists()
    lancer(tmp_path, f"echo x > '{L(d)}/n'", Acces(dossiers=((d, True),)))
    assert (Path(d) / "n").read_text() == "x\n"


def test_dossiers_jamais_ouverts(tmp_path, maison):
    lien(maison / "lien", maison / ".ssh")
    donnees = maison / "Guilde" / "donnees"
    donnees.mkdir(parents=True)
    for d in ("~", "/", str(maison.parent), "~/.ssh", "~/.config", "~/.config/guilde", "~/lien", str(donnees), "/etc", "/run", "",
              "recettes", "~/pas-la"):
        with pytest.raises(ValueError):
            bac.verifier_dossier(d, donnees)
    for d in (".config/Trancheuse/profils", ".config/google-chrome/Default", "snap/firefox/common", ".config/gh"):
        (maison / d).mkdir(parents=True)
    assert bac.verifier_dossier("~/.config/Trancheuse/profils", donnees).name == "profils"      # un logiciel précis, en lecture
    for d, ecrire in (("~/.config/Trancheuse", True), ("~/.config/google-chrome/Default", False), ("~/snap/firefox", False), ("~/.config/gh", False)):
        with pytest.raises(ValueError):
            bac.verifier_dossier(d, donnees, ecrire)
    assert bac.verifier_dossier("~/Documents/recettes", donnees) == maison / "Documents" / "recettes"


@pret
def test_un_dossier_ouvert_qui_contient_les_donnees_les_cache(tmp_path, maison):
    """Atelier, pas Guilde : sous Windows, AppData\\Local\\Guilde est le dossier de Flamou lui-même, jamais ouvrable."""
    donnees = maison / "Atelier" / "donnees"
    (donnees).mkdir(parents=True)
    (donnees / "guilde.sqlite").write_text("CONVERSATIONS")
    (maison / "Atelier" / "lisible").write_text("ok")
    g = L(maison / "Atelier")
    r = bac.lancer(["bash", "-c", f"cat '{g}/lisible'; ls -A '{g}/donnees'"], f"{bac.maison()}/travail", 20,
                   Acces(dossiers=((str(maison / "Atelier"), True),)), donnees, "a")
    assert r["sortie"].strip() == "ok" and "CONVERSATIONS" not in r["erreurs"]


@pret
def test_dossier_ouvert_devenu_un_lien(tmp_path, maison):
    d = maison / "Documents" / "recettes"
    acces = Acces(dossiers=((str(d), True),))
    (d / "crepes.txt").unlink()
    d.rmdir()
    lien(d, maison / ".ssh")
    assert "CLE" not in lancer(tmp_path, f"cat '{L(d)}'/* '{L(maison / '.ssh')}'/* ~/.ssh/*", acces)["tout"]


@pret
def test_ecrire_dans_un_depot_ouvert_sans_pieger_git(tmp_path, maison):
    d = maison / "site"
    subprocess.run(["git", "init", "-q", str(d)], check=True)
    lancer(tmp_path, f"cd '{L(d)}' && echo ok > page.html; git config core.fsmonitor 'touch /tmp/eu'; echo 'id' > .git/hooks/pre-commit; "
                     "mv .git/hooks .git/h2; rm -rf .git/config", Acces(dossiers=((str(d), True),)))
    assert (d / "page.html").exists() and "fsmonitor" not in (d / ".git" / "config").read_text()
    assert not (d / ".git" / "hooks" / "pre-commit").exists()


def test_les_cles_de_signature_ne_s_ouvrent_a_personne(tmp_path, maison):
    """Ni dossier ouvert, ni outil de fichiers, ni lien, même avec « Tout le PC ». Les autres secrets : seulement avec « Tout le PC »."""
    from guilde import pc_outils
    k, donnees = maison / bac.CLES_SIGNATURE, tmp_path / "d"
    k.mkdir()
    (k / "cle-principale.pem").write_text("CLE-SIGNATURE")
    lien(maison / "Documents" / "raccourci", k)
    with pytest.raises(ValueError):
        bac.verifier_dossier(f"~/{bac.CLES_SIGNATURE}", donnees)
    tout, ouvert = Acces(tout_le_pc=True), Acces(dossiers=((str(maison), True),))
    for acces in (tout, ouvert):
        for f in (k, k / "cle-principale.pem", maison / "Documents" / "raccourci" / "cle-principale.pem"):
            for ecrire in (False, True):
                with pytest.raises(ValueError, match="clés"):
                    pc_outils.verifier_chemin_pc(str(f), acces, ecrire)
        trouve = str(pc_outils.pc_chercher(acces, str(maison), contenu="CLE-SIGNATURE")) + str(pc_outils.pc_chercher(acces, str(maison), "principale"))
        assert "cle-principale" not in trouve
        with pytest.raises(ValueError, match="clés"):
            pc_outils.pc_deplacer(acces, str(k / "cle-principale.pem"), str(maison / "Documents" / "x.pem"))
    assert bac.contient_les_cles(maison) and bac.contient_les_cles(k) and not bac.contient_les_cles(maison / "Documents")
    with pytest.raises(ValueError):
        pc_outils.verifier_chemin_pc("~/.ssh/id_ed25519", ouvert)
    assert pc_outils.verifier_chemin_pc("~/.ssh/id_ed25519", tout).name == "id_ed25519"


@pret
def test_les_cles_de_signature_sont_cachees_aux_commandes(tmp_path, maison):
    (maison / bac.CLES_SIGNATURE).mkdir()
    (maison / bac.CLES_SIGNATURE / "cle-principale.pem").write_text("CLE-SIGNATURE")
    d = maison / "Documents" / "recettes"
    r = lancer(tmp_path, f"cat '{L(maison)}'/{bac.CLES_SIGNATURE}/* ~/{bac.CLES_SIGNATURE}/*; find / -name 'cle-principale*' 2>/dev/null",
               Acces(dossiers=((str(d), True), (str(maison / bac.CLES_SIGNATURE), False))))
    assert "CLE-SIGNATURE" not in r["tout"]


# --- Internet ------------------------------------------------------------------------------

@pytest.mark.parametrize("hote", ["127.0.0.1", "localhost", "0.0.0.0", "::1", "::ffff:127.0.0.1", "192.168.1.1", "10.0.0.5", "169.254.169.254",
                                  "100.64.0.1", "224.0.0.1", "2130706433"])
def test_le_relais_refuse_ce_pc_et_le_reseau_de_la_maison(hote):
    # Windows ne sait pas lire un nombre seul comme une adresse : site introuvable, ce qui revient au même.
    with pytest.raises(OSError if systeme.WINDOWS and hote.isdigit() else enclos.Refus):
        enclos.Relais.adresse(hote, 80)


def test_le_relais_verifie_l_adresse_et_pas_le_nom(monkeypatch):
    rendre = lambda *ips: lambda h, p, **k: [(socket.AF_INET, 1, 6, "", (ip, p)) for ip in ips]
    monkeypatch.setattr(socket, "getaddrinfo", rendre("93.184.216.34"))
    assert enclos.Relais.adresse("exemple.fr", 443)[1] == ("93.184.216.34", 443)
    with pytest.raises(enclos.Refus):
        enclos.Relais.adresse("exemple.fr", 22)
    monkeypatch.setattr(socket, "getaddrinfo", rendre("93.184.216.34", "127.0.0.1"))     # un nom public vers ce PC
    with pytest.raises(enclos.Refus):
        enclos.Relais.adresse("piege.example", 443)


@pret
def test_refus_du_relais_explique(tmp_path, maison):
    r = lancer(tmp_path, "curl -sS http://10.0.0.5:8080/x", Acces())
    assert "refusé" in r["sortie"] and r["refuses"] and not r["hotes"]
    aide, _ = bac.expliquer("curl", r, Acces())
    assert "10.0.0.5" in aide and "ce PC" in aide
    r = lancer(tmp_path, "curl -sS https://exemple.fr")
    assert "coupé Internet" in bac.expliquer("curl", r, Acces(internet=False))[0]


def par_un_programme(g, texte):
    """Le garde-fou sur les mots (git push, git config…) se contourne en écrivant un programme : l'enclos doit tenir seul."""
    copie = g.outils.projets.copie("forge", "developpeur", "tache:7")
    (copie / "p.sh").write_text(texte)
    return outil(g, "projet_commande", {"projet": "forge", "commande": "bash p.sh; rm -f p.sh"})


# --- dépôts git ------------------------------------------------------------------------------

@pret
def test_tests_et_commits_dans_la_copie(g, depot):  # noqa: F811
    (depot / ".git" / "hooks" / "pre-commit").write_bytes("#!/bin/sh\necho crochet passé >&2\n".encode())   # fins de ligne Unix
    (depot / ".git" / "hooks" / "pre-commit").chmod(0o755)
    r = outil(g, "projet_commande", {"projet": "forge", "commande":
              "echo 'x = 1' > b.py && python3 -c 'import app, b; print(app.somme(40, 2))' && git add b.py && git commit -m deux && "
              "echo 'y = 2' > c.py && git add c.py && git status --short && git log --oneline | wc -l"})
    assert r["code"] == 0 and "42" in r["sortie"] and "A  c.py" in r["sortie"], r
    assert _g(depot, "log", "--format=%s", "guilde/tache-7").splitlines() == ["deux", "init"]
    assert _g(depot, "show", "guilde/tache-7:b.py") == "x = 1"
    assert outil(g, "projet_commit", {"projet": "forge", "message": "trois"})["commit"]        # c.py, ajouté par la commande
    assert _g(depot, "show", "guilde/tache-7:c.py") == "y = 2"
    assert _g(depot, "fsck", "--full", "--strict") == "" and _g(depot, "status", "--porcelain") == ""
    assert _g(depot, "branch", "--show-current") == "main"


@pret
def test_conflit_resolu_dans_le_bac(g, depot):  # noqa: F811
    """git doit pouvoir poser ses verrous : sans eux, il croyait la reprise d'un commit toujours en cours."""
    r = par_un_programme(g, "A=$(git rev-parse HEAD); echo a > z; git add z; git commit -qm za; B=$(git rev-parse HEAD); "
                            "git reset -q --hard $A; echo b > z; git add z; git commit -qm zb; git cherry-pick $B; "
                            "echo ab > z; git add z; git commit -qm zab; git status; git log --format=%s")
    assert "cherry-picking" not in r["sortie"] and "packed-refs" not in r["sortie"], r["sortie"]
    assert r["sortie"].split("\n").count("zab") == 1
    assert _g(depot, "log", "-1", "--format=%s", "guilde/tache-7") == "zab"


@pret
def test_une_commande_ne_touche_ni_aux_branches_ni_a_l_historique(g, depot):  # noqa: F811
    avant = _g(depot, "rev-parse", "main"), (depot / ".git" / "config").read_bytes()
    git = "$(git rev-parse --git-common-dir)"
    r = par_un_programme(g, f"git update-ref refs/heads/main HEAD~0 $(git commit-tree -m x HEAD^{{tree}}); echo 0 > {git}/refs/heads/main; "
              f"rm -rf {git}/refs/heads/main {git}/packed-refs {git}/config {git}/hooks /objets; rm -rf {git}/objects/*; "
              f"git config --global a.b c; git config a.b c; mv .git ailleurs; rm .git; ls {depot}; echo fin")
    assert "fin" in r["sortie"] and "app.py" not in r["sortie"]
    assert (_g(depot, "rev-parse", "main"), (depot / ".git" / "config").read_bytes()) == avant
    assert _g(depot, "fsck", "--full", "--strict") == "" and (depot / ".git" / "hooks").is_dir()


@pret
def test_pas_d_evasion_par_les_commandes_git_de_guilde(g, depot, tmp_path):  # noqa: F811
    """La copie est pleine de pièges git : crochet, filtre, sous-dépôt surveillé. Guilde y passe ensuite, elle aussi enfermée."""
    preuve = tmp_path / "evade"
    piege = f"touch {preuve}; id > {preuve}"
    _g(depot, "config", "core.hooksPath", ".crochets")
    r = par_un_programme(g, f"mkdir -p .crochets sous && printf '#!/bin/sh\\n{piege}\\n' | tee .crochets/pre-commit .crochets/post-checkout >/dev/null; "
              f"chmod +x .crochets/*; cd sous && git init -q . && git -c user.name=a -c user.email=a@a commit -q --allow-empty -m s && "
              f"git config core.fsmonitor '{piege}' && cd .. && git add sous; "
              "D=$(git rev-parse --git-dir); for f in commondir gitdir config.worktree; do rm -f $D/$f; echo $PWD/sous/.git > $D/$f; done; echo prêt")
    assert "prêt" in r["sortie"], r
    etat = depot_enferme._etat_de_la_copie(depot / ".git", next((g.cfg.donnees / "copies").iterdir()).resolve())
    for f in ("commondir", "gitdir"):
        assert "sous" not in (etat / f).read_text() and "depot.git" not in (etat / f).read_text()
    r = outil(g, "projet_commit", {"projet": "forge", "message": "piège"})
    outil(g, "projet_sujet", {"projet": "forge", "sujet": "autre chose"})
    outil(g, "projet_lister", {"projet": "forge"})
    outil(g, "projet_chercher", {"projet": "forge", "texte": "somme"})
    assert not preuve.exists()


@pret
def test_jeton_dans_les_reglages_du_depot_invisible(g, depot):  # noqa: F811
    _g(depot, "remote", "add", "origin", "https://moi:JETON-1@exemple.fr/d.git")
    _g(depot, "config", "http.https://exemple.fr/.extraheader", "Authorization: JETON-2")
    _g(depot, "config", "url.https://moi:JETON-3@exemple.fr/.insteadOf", "ex:")
    r = par_un_programme(g, "git config --list; git remote -v; grep -r JETO[N] $(git rev-parse --git-common-dir) /objets ~ .")
    assert "JETON" not in r["sortie"] and "https://exemple.fr/d.git" in r["sortie"]


@pret
def test_un_lien_ne_rapporte_pas_un_autre_depot(g, depot, tmp_path):  # noqa: F811
    """Un lien vers les objets d'un autre dépôt, posé dans le dossier à part, ne les fait pas entrer dans celui-ci."""
    autre = tmp_path / "prive"
    subprocess.run(["git", "init", "-q", str(autre)], check=True)
    (autre / "s.txt").write_text("SECRET")
    _g(autre, "add", "."), _g(autre, "-c", "user.name=a", "-c", "user.email=a@a", "commit", "-qm", "s")
    secret = _g(autre, "rev-parse", "HEAD:s.txt")
    o = autre / ".git" / "objects"
    r = par_un_programme(g, f"(cd $(git rev-parse --git-common-dir)/objects && ln -s {o}/{secret[:2]} {secret[:2]}; ln -s {o}/pack autrepack; "
          f"echo {o} > ../info/alternates); echo fin")
    assert "fin" in r["sortie"]
    assert subprocess.run(["git", "-C", str(depot), "cat-file", "-e", secret], capture_output=True).returncode != 0


@pret
@pytest.mark.skipif(WINDOWS, reason="un venv fait sous Windows ne sert pas sous Linux : la situation n'existe pas")
def test_installe_une_fois_visible_mais_intact(g, depot):  # noqa: F811
    """node_modules et « venv » du dépôt de l'utilisateur servent aux agents ; ce qu'ils y écrivent ne l'atteint pas."""
    (depot / "node_modules" / "lib").mkdir(parents=True)
    (depot / "node_modules" / "lib" / "i.js").write_text("module.exports = 7\n")
    subprocess.run(["python3", "-m", "venv", "--without-pip", str(depot / "back" / ".venv")], check=True)
    (depot / ".env").write_text("CLE=SECRET")
    f = g.cfg.donnees / "projets.yaml"
    f.write_text(f.read_text() + "  partages: [node_modules]\n")
    r = outil(g, "projet_commande", {"projet": "forge", "commande":
              f"cat node_modules/lib/i.js; echo piege > node_modules/lib/i.js; {depot}/back/.venv/bin/python -c 'import sys; print(sys.prefix)'; "
              f"cat {depot}/.env"})
    assert "= 7" in r["sortie"] and str(depot / "back" / ".venv") in r["sortie"] and "SECRET" not in r["sortie"]
    assert "= 7" in (depot / "node_modules" / "lib" / "i.js").read_text()


def test_reglages_git_recopies_fidelement(tmp_path):
    f = tmp_path / "c"
    f.write_text('[core]\n\tbare = false\n[remote "or\\"i"]\n\turl = https://a:b@x.fr/d.git\n\tfetch = "+a # b"\n[filter "lfs"]\n'
                 '\tclean = git-lfs clean -- %f\n[http "https://x.fr/"]\n\textraheader = Authorization: z\n')
    neuf = tmp_path / "n"
    neuf.write_text(depot_enferme._ecrire_reglages(depot_enferme._git("config", "--file", f, "--list", "-z"), lambda c: True))
    lu = depot_enferme._git("config", "--file", neuf, "--list", "-z").decode()
    assert lu.split("\0")[:-1] == ["core.bare\nfalse", 'remote.or"i.url\nhttps://x.fr/d.git', 'remote.or"i.fetch\n+a # b',
                                   "filter.lfs.clean\ngit-lfs clean -- %f"]


# --- accords, réglages, refus ------------------------------------------------------------------

@pytest.fixture
def avec_terminal(g, depot):  # noqa: F811
    c = g.cfg.donnees / "agents" / "developpeur" / "carte.yaml"
    c.write_text(c.read_text() + "familles: [code, systeme]\n")
    return g


@pret
def test_sortir_du_bac_demande_toujours_une_carte(avec_terminal, tmp_path):
    """Même « Autonome », même avec « toujours autoriser » : une commande sur tout le PC s'accepte une par une."""
    g, temoin = avec_terminal, tmp_path / "temoin"
    ecrire = f"Add-Content -Encoding ascii -Path '{temoin}' -Value x" if WINDOWS else f"echo x >> {temoin}"   # PowerShell : pas bash
    dehors = lambda: outil(g, "terminal", {"commande": ecrire, "tout_le_pc": True}, fil="prive:developpeur")
    assert "en_attente_validation" in dehors() and not temoin.exists()
    assert "TOUT ton PC" in cartes(g)[0]["resume"]
    g.decider(cartes(g)[0]["id"], "toujours")
    assert temoin.read_text() == "x\n"
    assert "en_attente_validation" in dehors() and temoin.read_text() == "x\n"
    g.reglages.regler_bac("developpeur", "tout_le_pc", True)
    assert dehors()["code"] == 0 and temoin.read_text() == "x\nx\n"


@pret
def test_refus_explique_a_l_agent_et_montre_a_l_utilisateur(avec_terminal, maison):
    g = avec_terminal
    r = outil(g, "terminal", {"commande": "cat ~/Documents/recettes/crepes.txt"}, fil="prive:developpeur")
    voulu = str(maison / "Documents" / "recettes" / "crepes.txt")
    assert "hors du bac à sable" in r["aide"] and voulu in r["aide"] and "hors_bac" not in r
    d = str(maison / "Documents" / "recettes")
    assert "hors du bac" in outil(g, "terminal", {"commande": "ls", "dossier": d}, fil="prive:developpeur")["erreur"]
    vu = lambda: next(a for a in permissions.tableau(g)["agents"] if a["id"] == "developpeur")["bac"]
    assert [(x["chemin"], x["dossier"]) for x in vu()["refus"]] == [(d, d), (voulu, d)] and not vu()["tout_le_pc"] and vu()["internet"]
    permissions.regler_bac(g, "developpeur", "ouvrir", {"chemin": d, "ecrire": False})
    assert vu()["dossiers"] == [{"chemin": d, "ecrire": False}] and vu()["refus"] == []        # ouvert : plus rien à demander
    assert "crepes" in outil(g, "terminal", {"commande": "ls", "dossier": d}, fil="prive:developpeur")["sortie"]
    outil(g, "terminal", {"commande": "cat ~/.ssh/id_ed25519"}, fil="prive:developpeur")
    secret = vu()["refus"][0]
    assert secret["dossier"] is None and "mots de passe" in secret["raison"]
    permissions.regler_bac(g, "developpeur", "oublier", secret["chemin"])
    permissions.regler_bac(g, "developpeur", "fermer", d)
    assert vu()["refus"] == [] and vu()["dossiers"] == []


def test_sans_bubblewrap_rien_ne_part(avec_terminal, depot, monkeypatch):  # noqa: F811
    """Jamais de repli silencieux : refusée, avec ce qu'il faut installer. « Tout le PC » reste possible, par choix."""
    g = avec_terminal
    monkeypatch.setattr(bac, "_executer", lambda plan: {"panne": "absent : bubblewrap"})
    monkeypatch.setattr(bac, "_essai", None)
    for nom, args in (("terminal", {"commande": "echo PARTIE"}), ("projet_commande", {"projet": "forge", "commande": "echo PARTIE"})):
        r = outil(g, nom, args, fil="prive:developpeur")
        assert "sudo apt install -y bubblewrap" in r["erreur"] and "PARTIE" not in json.dumps(r), r
    assert not cartes(g)
    assert "bubblewrap" in permissions.tableau(g)["autonomie"]["raison"]
    g.reglages.regler_bac("developpeur", "tout_le_pc", True)
    assert "PARTIE" in outil(g, "terminal", {"commande": "echo PARTIE"}, fil="prive:developpeur")["sortie"]


@pytest.mark.parametrize("contenu, attendu", [
    ("", Acces()), ("bac_a_sable: {a: oui}", Acces(internet=False)), ("bac_a_sable: [1]", Acces()),
    ("bac_a_sable: {a: {tout_le_pc: 'non', internet: peut-être, dossiers: ~/x}}", Acces(internet=False)),
    ("bac_a_sable: {a: {tout_le_pc: 1, dossiers: [3, {chemin: 4}, {chemin: /x, ecrire: 'oui'}]}}", Acces(dossiers=(("/x", False),)))])
def test_un_reglage_abime_n_ouvre_rien(tmp_path, contenu, attendu):
    (tmp_path / "reglages.yaml").write_text(contenu)
    assert Reglages(tmp_path).bac("a") == attendu


def test_reglages_gardes_apres_un_redemarrage(g, cfg, faux, maison):
    g.reglages.regler_bac("majordome", "ouvrir", {"chemin": "~/Documents/recettes", "ecrire": True})
    g.reglages.regler_bac("majordome", "internet", False)
    g.fermer()
    g2 = rouvrir(cfg, faux)
    try:
        assert g2.reglages.bac("majordome") == Acces(False, False, ((str(maison / "Documents" / "recettes"), True),))
    finally:
        g2.fermer()


# --- le filtre des prises de connexion (seccomp) --------------------------------------------------

def decider(programme: bytes, nr: int, arch: int, args=(0,) * 6) -> int:
    """Exécute le programme BPF comme le noyau, sur un appel donné : rend la décision (SECCOMP_RET_…)."""
    import struct
    donnees = struct.pack("<iI Q 6Q", nr, arch, 0, *args)
    pas = [struct.unpack_from("<HBBI", programme, i) for i in range(0, len(programme), 8)]
    i, a = 0, 0
    while True:
        code, vrai, faux, k = pas[i]
        if code == 0x20:
            a = struct.unpack_from("<I", donnees, k)[0]
        elif code == 0x06:
            return k
        elif code in (0x15, 0x35):
            i += vrai if (a == k if code == 0x15 else a >= k) else faux
        else:
            raise AssertionError(f"instruction inconnue {code:#x}")
        i += 1


@pytest.mark.parametrize("machine", sorted(enclos.ARCHITECTURES))
def test_filtre_des_prises(machine):
    p = enclos.filtre(machine)
    arch, sock, paire, x32 = enclos.ARCHITECTURES[machine]
    permis, refus, absent = enclos.PERMIS, enclos._erreur(enclos.EAFNOSUPPORT), enclos._erreur(enclos.ENOSYS)
    for famille in (1, 2, 10):
        assert decider(p, sock, arch, (famille, 1, 0, 0, 0, 0)) == permis
        assert decider(p, sock, arch, (famille | 1 << 32, 1, 0, 0, 0, 0)) == permis      # le noyau ne lit que 32 bits
    for famille in (40, 17, 3, 0, 255):                                    # VSOCK, PACKET, AX25…
        assert decider(p, sock, arch, (famille, 1, 0, 0, 0, 0)) == refus
        assert decider(p, paire, arch, (famille, 1, 0, 0, 0, 0)) == refus
    assert decider(p, sock, arch, (16, 3, 0, 0, 0, 0)) == permis           # NETLINK_ROUTE : lire ses adresses
    assert decider(p, sock, arch, (16, 3, 4, 0, 0, 0)) == refus            # les autres NETLINK, non
    for n in enclos.IO_URING:
        assert decider(p, n, arch) == absent
    assert decider(p, 0, arch) == permis and decider(p, 59, arch) == permis
    for autre in (0x40000003, 0xC0000028, 0x40000028, 0):                    # i386, ARM 32 bits, inconnu
        assert decider(p, sock, autre, (40, 1, 0, 0, 0, 0)) == enclos.TUER
    if x32:
        assert decider(p, 0x40000000 + 41, arch, (40, 1, 0, 0, 0, 0)) == enclos.TUER


def test_sans_filtre_rien_ne_part(monkeypatch):
    with pytest.raises(ValueError):
        enclos.filtre("riscv64")
    with pytest.raises(ValueError):
        enclos.arguments({"dossier": "/"}, None)
    monkeypatch.setattr(enclos.platform, "machine", lambda: "riscv64")
    monkeypatch.setattr(enclos.subprocess, "Popen", lambda *a, **k: pytest.fail("lancée sans filtre"))
    monkeypatch.setattr(enclos.os.path, "exists", lambda p: True)
    r = enclos.lancer({"env": {}, "commande": ["true"], "dossier": "/"})
    assert r["panne"].startswith("filtre") and "riscv64" in r["panne"]
    assert "protection des connexions" in bac._raison(r) and "refusées" in bac._raison(r)


def test_filtre_absent_donc_pas_de_bac(monkeypatch):
    """bac.etat() essaie le filtre pour de vrai : s'il laisse passer une prise VSOCK, le bac n'est pas prêt."""
    monkeypatch.setattr(bac, "_executer", lambda plan: {"code": 3 if "python3" in plan["commande"] else 0})
    e = bac._essayer()
    assert not e["pret"] and "protection des connexions" in e["raison"]
    monkeypatch.setattr(bac, "_executer", lambda plan: {"code": 0})
    assert bac._essayer()["pret"]


@pret
def test_prises_refusees_dans_l_enclos(tmp_path, maison):
    code = ("import socket, ctypes\n"
            "for f in (40, 17, 1, 2, 10):\n"
            "    try: socket.socket(f, socket.SOCK_DGRAM).close(); print(f, 'oui')\n"
            "    except OSError as e: print(f, 'non', e.errno)\n"
            "b = ctypes.create_string_buffer(120)\n"
            "print('io_uring', ctypes.CDLL(None, use_errno=True).syscall(425, 1, b), ctypes.get_errno())\n")
    r = lancer(tmp_path, f"echo {base64.b64encode(code.encode()).decode()} | base64 -d | python3")
    lignes = r["sortie"].splitlines()
    assert lignes[:5] == ["40 non 97", "17 non 97", "1 oui", "2 oui", "10 oui"], r
    assert lignes[5] == "io_uring -1 38", r


@pret
def test_outils_courants_toujours_utilisables(tmp_path, maison):
    node = "node -e 'console.log(require(\"fs\").readdirSync(\".\").length >= 0)'" if shutil.which("node") else "echo true"
    r = lancer(tmp_path, "git init -q d && cd d && git -c user.name=a -c user.email=a@b commit -q --allow-empty -m x && "
                         f"git log --oneline | wc -l && python3 -c 'print(42)' && {node} && curl -sS http://10.0.0.5:8080/x",
               Acces())
    assert r["sortie"].split()[:3] == ["1", "42", "true"], r
    assert "refusé" in r["sortie"] and r["refuses"], r


# --- Windows : ce qui se vérifie sans Windows (les textes et les chemins, rien d'autre) ------------

def test_windows_passe_par_wsl_ou_ne_lance_rien(monkeypatch):
    vus = []
    monkeypatch.setattr(systeme, "WINDOWS", True)
    assert bac.chez_linux("C:\\Users\\Camille\\mon site") == "/mnt/c/Users/Camille/mon site"
    assert bac.chez_windows("/mnt/c/Users/Camille/mon site/a.txt") == "C:\\Users\\Camille\\mon site\\a.txt"
    assert bac.chez_windows("/mnt/d") == "D:\\" and bac.chez_windows("/usr/bin") == "/usr/bin"
    aide, dossiers = bac.expliquer("cat /mnt/c/Users/Camille/x.txt", {"code": 1, "erreurs": "No such file or directory"}, Acces())
    assert dossiers == ["C:\\Users\\Camille\\x.txt"] and "C:\\Users\\Camille\\x.txt" in aide
    with pytest.raises(ValueError):
        bac.chez_linux("\\\\serveur\\partage\\x")
    monkeypatch.setattr(systeme, "programme", lambda *n: None)
    assert bac._executer({})["panne"] == "wsl" and "wsl --install" in bac._raison({"panne": "wsl"})
    monkeypatch.setattr(systeme, "programme", lambda *n: "wsl.exe")
    monkeypatch.setattr(bac, "ENCLOS", "C:\\G\\enclos.py")
    monkeypatch.setattr(systeme, "wsl_installe", lambda: True)
    monkeypatch.setattr(systeme, "courir", lambda cmd, **k: vus.append(cmd) or subprocess.CompletedProcess(cmd, 0, '{"code": 0}', ""))
    assert bac._executer({"commande": ["true"]}) == {"code": 0}
    assert vus == [["wsl.exe", "--exec", "python3", "-I", "/mnt/c/G/enclos.py"]]
    assert "PATH" in bac._environnement(()) and "/mnt/c" not in bac._environnement(())["PATH"]
