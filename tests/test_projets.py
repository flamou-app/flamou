"""Outils de dépôt : copie séparée par tâche, commandes encadrées, renfort Claude désactivé par défaut."""

import json
import subprocess

import pytest

from conftest import WINDOWS, chez
from guilde.app import initialiser
from guilde.outils import ContexteTour


@pytest.fixture
def depot(g, tmp_path):
    initialiser(g, "chef-de-projet")
    (g.cfg.donnees / "agents" / "developpeur").mkdir(parents=True)
    for nom in ("fiche.md", "carte.yaml"):
        (g.cfg.donnees / "agents" / "developpeur" / nom).write_text(
            (g.cfg.donnees / "agents" / "chef" / nom).read_text().replace("id: chef", "id: developpeur"))
    d = tmp_path / "forge"
    d.mkdir()
    for c in (["init", "-q", "-b", "main"], ["config", "user.email", "p@x"], ["config", "user.name", "P"]):
        subprocess.run(["git", "-C", str(d), *c], check=True)
    (d / "app.py").write_text("def somme(a, b):\n    return a + b\n")
    subprocess.run(["git", "-C", str(d), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(d), "commit", "-qm", "init"], check=True)
    (g.cfg.donnees / "projets.yaml").write_text(
        f"forge:\n  chemin: {d}\n  agents: [developpeur]\n  commandes: ['git status*', 'python3 -c*']\n")
    g.reglages.regler_autonomie("developpeur", "autonome")       # ses commandes partent sans accord (test_autonomie.py)
    return d


def outil(g, nom, args, agent="developpeur", fil="tache:7", externe=False):
    f = g.fils.obtenir(fil) if fil.startswith("prive") else type("F", (), {"id": fil, "type": "tache", "nom": "T-7", "suffixe": "7"})()
    ctx = ContexteTour(agent=g.moteur.agent(agent), tour=None, fil=f, portees=["moi"], externe=externe)
    return json.loads(g.outils.executer(nom, json.dumps(args), ctx))


def test_copie_separee_jamais_la_branche_de_utilisateur(g, depot):
    r = outil(g, "projet_modifier", {"projet": "forge", "chemin": "app.py", "ancien": "a + b", "nouveau": "b + a"})
    assert r["ok"]
    assert "a + b" in (depot / "app.py").read_text()                       # la copie de l'utilisateur ne bouge pas
    c = outil(g, "projet_commit", {"projet": "forge", "message": "inverse"})
    assert c["branche"] == "guilde/tache-7"
    log = subprocess.run(["git", "-C", str(depot), "log", "--oneline", "guilde/tache-7"], capture_output=True, text=True).stdout
    assert "inverse" in log
    assert subprocess.run(["git", "-C", str(depot), "branch", "--show-current"], capture_output=True, text=True).stdout.strip() == "main"
    assert "    2│" in outil(g, "projet_lire", {"projet": "forge", "chemin": "app.py"})["contenu"]
    assert outil(g, "projet_chercher", {"projet": "forge", "texte": "b + a"})["resultats"]


def test_chemins_et_droits(g, depot):
    assert "hors du projet" in outil(g, "projet_lire", {"projet": "forge", "chemin": "../../etc/passwd"})["erreur"]
    assert ".git" in outil(g, "projet_ecrire", {"projet": "forge", "chemin": ".git/config", "contenu": "x"})["erreur"]
    # Sans les outils de code : réponse claire, il peut les demander (aucun accès à donner en plus).
    assert "demander_outil" in outil(g, "projet_lire", {"projet": "forge", "chemin": "app.py"}, agent="chef")["erreur"]


def test_commandes_libres_sauf_contenu_externe(g, depot):
    r = outil(g, "projet_commande", {"projet": "forge", "commande": "python3 -c 'print(6*7)'"})
    assert r["code"] == 0 and "42" in r["sortie"]
    # Plus de liste blanche : tubes, enchaînements, rm dans sa copie passent sans carte.
    r = outil(g, "projet_commande", {"projet": "forge", "commande": "echo essai > t.txt && cat t.txt | tr a-z A-Z && rm t.txt"},
              fil="prive:developpeur")
    assert r["code"] == 0 and "ESSAI" in r["sortie"] and not g.validations.en_attente()
    # Un tour avec du contenu externe (mail, page web) : la commande attend l'utilisateur.
    r = outil(g, "projet_commande", {"projet": "forge", "commande": "ls"}, fil="prive:developpeur", externe=True)
    assert r["en_attente_validation"].startswith("V-") and "extérieur" in r["info"]
    assert "projet_pr" in outil(g, "projet_commande", {"projet": "forge", "commande": "git push origin main"})["erreur"]
    assert "réservée à l'utilisateur" in outil(g, "projet_commande", {"projet": "forge", "commande": "ls && git checkout main"})["erreur"]
    # sudo ne reste jamais bloqué sur un mot de passe.
    assert "sudo -n" in outil(g, "projet_commande", {"projet": "forge", "commande": "type sudo"})["sortie"]


def test_renfort_claude_desactive_par_defaut_puis_plafonne(g, depot, tmp_path):
    # Sans renfort.yaml (installation neuve), aucun agent n'a l'outil ; avec, il est là mais coupé tant que rien n'est activé.
    assert "demander_claude" not in g.outils.noms_outils("developpeur")
    (g.cfg.donnees / "renfort.yaml").write_text("actif: false\n")
    assert "demander_claude" in g.outils.noms_outils("developpeur")
    assert "désactivé" in outil(g, "demander_claude", {"projet": "forge", "demande": "x", "raison": "y"})["erreur"]
    faux, dit = tmp_path / ("faux-claude.cmd" if WINDOWS else "faux-claude"), '{"result": "fait", "is_error": false, "num_turns": 2}'
    faux.write_text(f"@echo {dit}\n" if WINDOWS else f"#!/bin/sh\necho '{dit}'\n")
    faux.chmod(0o755)
    (g.cfg.donnees / "renfort.yaml").write_text(f"actif: true\ncommande: {faux}\nagents: [developpeur]\nmax_par_jour: 1\n")
    r = outil(g, "demander_claude", {"projet": "forge", "demande": "refactorise", "raison": "gros travail"})
    if WINDOWS:          # un .cmd qui n'est pas celui de npm ferait relire la demande par cmd.exe : refusé (test_windows.py)
        assert "cmd.exe" in r["erreur"] or ".exe" in r["erreur"], r
        return
    assert r["reponse"] == "fait" and r["tours"] == 2
    assert "plafond" in outil(g, "demander_claude", {"projet": "forge", "demande": "encore", "raison": "y"})["erreur"]
    audit = g.base.un("SELECT arguments FROM audit WHERE outil='demander_claude' ORDER BY id LIMIT 1 OFFSET 1")
    assert "gros travail" in audit["arguments"]                               # la raison est journalisée


def test_l_agent_ajoute_lui_meme_un_depot(g, depot, tmp_path, tmp_path_factory, monkeypatch):
    chez(monkeypatch, tmp_path_factory.mktemp("maison"))          # sous Windows, le dossier temporaire est dans AppData : fermé aux agents
    autre = tmp_path / "autre-depot"
    autre.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(autre)], check=True)
    (autre / "a.txt").write_text("bonjour\n")
    subprocess.run(["git", "-C", str(autre), "add", "."], check=True)
    subprocess.run(["git", "-C", str(autre), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"], check=True)
    # Enfermé, il ne voit pas ce dossier : l'utilisateur décide. Avec ce dossier ouvert, plus besoin de demander.
    r = outil(g, "projet_ajouter", {"chemin": str(autre)}, fil="prive:developpeur")
    assert "en_attente_validation" in r and str(autre) in g.validations.en_attente()[0]["resume"]
    g.reglages.regler_bac("developpeur", "ouvrir", {"chemin": str(tmp_path)})
    r = outil(g, "projet_ajouter", {"chemin": str(autre)})
    assert r["projet"] == "autre-depot" and not r["deja"]
    assert outil(g, "projet_lire", {"projet": "autre-depot", "chemin": "a.txt"})["contenu"]
    assert outil(g, "projet_ajouter", {"chemin": str(autre / ".")})["deja"]           # pas de doublon
    assert "pas un dépôt git" in outil(g, "projet_ajouter", {"chemin": str(tmp_path)})["erreur"]


def test_terminal_du_pc(g, depot, tmp_path):
    from guilde.contexte import regles
    carte = g.cfg.donnees / "agents" / "developpeur" / "carte.yaml"
    carte.write_text(carte.read_text() + "familles: [code, systeme]\n")
    r = outil(g, "terminal", {"commande": "echo $((6*7)) && pwd"}, fil="prive:developpeur")
    assert r["code"] == 0 and "42" in r["sortie"] and "/travail" in r["sortie"]
    r = outil(g, "terminal", {"commande": "read x; echo fini"}, fil="prive:developpeur")      # pas de clavier : pas bloqué
    assert "fini" in r["sortie"]
    assert "délai" in outil(g, "terminal", {"commande": "sleep 10", "delai": 5}, fil="prive:developpeur")["erreur"]
    r = outil(g, "terminal", {"commande": "ls"}, fil="prive:developpeur", externe=True)
    assert r["en_attente_validation"].startswith("V-")
    t = regles(**g.outils.pour_le_socle("developpeur"))
    assert "tout_le_pc=true" in t and "projet_ajouter" in t


# --- GitHub : demandes de fusion ------------------------------------------------------------

def _g(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def github(g, depot, tmp_path, monkeypatch):
    """Faux GitHub : un dépôt nu local à la place de github.com, et une fausse API."""
    import httpx
    nu = tmp_path / "gh" / "moi" / "forge.git"
    nu.parent.mkdir(parents=True)
    subprocess.run(["git", "clone", "-q", "--bare", str(depot), str(nu)], check=True)
    conf = tmp_path / "gitconfig"
    ici = "/" + tmp_path.as_posix().lstrip("/")
    conf.write_text(f'[url "file://{ici}/gh/"]\n\tinsteadOf = https://github.com/\n', encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(conf))
    _g(depot, "remote", "add", "origin", "https://github.com/moi/forge.git")
    _g(depot, "fetch", "-q", "origin")
    recus, ouvertes = [], []

    def api(req):
        recus.append(req)
        if req.method == "POST":
            if ouvertes:
                return httpx.Response(422, json={"message": "A pull request already exists"})
            ouvertes.append({"html_url": "https://github.com/moi/forge/pull/1"})
            return httpx.Response(201, json=ouvertes[0])
        return httpx.Response(200, json=ouvertes)
    g.outils.projets.http = httpx.MockTransport(api)
    g.outils.projets.racine_depots = tmp_path / "Depots"
    return type("GH", (), {"nu": nu, "recus": recus})()


PR = {"projet": "forge", "titre": "Inverse", "description": "b + a ; tests passés"}


def _travail(g, nouveau="b + a", ancien="a + b"):
    assert outil(g, "projet_modifier", {"projet": "forge", "chemin": "app.py", "ancien": ancien, "nouveau": nouveau})["ok"]
    assert outil(g, "projet_commit", {"projet": "forge", "message": "change"})["ok"]


def test_pr_envoie_la_branche_de_l_agent_seulement(g, depot, github):
    main = _g(github.nu, "rev-parse", "main")
    _travail(g)
    assert "github:forge" in outil(g, "projet_pr", PR)["erreur"]             # sans jeton : quoi dire à l'utilisateur
    g.outils.comptes.trousseau.mettre("github:forge", "jeton-essai-123")
    r = outil(g, "projet_pr", {**PR, "titre": "Click &amp; Collect"})
    assert r["pr"].endswith("/pull/1") and r["branche"] == "guilde/tache-7" and r["vers"] == "main"
    assert "b + a" in _g(github.nu, "show", "guilde/tache-7:app.py")
    assert _g(github.nu, "rev-parse", "main") == main                        # la branche en ligne ne bouge pas
    corps = json.loads(github.recus[0].content)
    assert corps["title"] == "Click & Collect"
    assert corps["head"] == "guilde/tache-7" and corps["base"] == "main" and "developpeur" in corps["body"]
    # Suite du travail : même demande, nouveaux commits.
    _travail(g, "b + a + 0", "b + a")
    r = outil(g, "projet_pr", PR)
    assert r["pr"].endswith("/pull/1") and "déjà ouverte" in r["info"]
    assert "b + a + 0" in _g(github.nu, "show", "guilde/tache-7:app.py")
    # Le jeton n'est ni dans l'audit, ni dans la configuration du dépôt.
    assert not any("jeton-essai" in (x["resultat"] or "") + (x["arguments"] or "")
                   for x in g.base.tous("SELECT arguments, resultat FROM audit"))
    assert "jeton-essai" not in (depot / ".git" / "config").read_text()


def test_pr_refuse_ce_qui_n_est_pas_pret(g, depot, github):
    g.outils.comptes.trousseau.mettre("github", "jeton-essai-123")           # jeton commun à tous les dépôts
    assert "aucun commit" in outil(g, "projet_pr", PR)["erreur"]
    outil(g, "projet_ecrire", {"projet": "forge", "chemin": "n.py", "contenu": "1\n"})
    assert "projet_commit" in outil(g, "projet_pr", PR)["erreur"]
    outil(g, "projet_commit", {"projet": "forge", "message": "n"})
    assert "en_attente_validation" in outil(g, "projet_pr", PR, fil="prive:developpeur", externe=True)  # dicté par une page ? L'utilisateur voit
    assert not github.recus


def test_la_copie_part_de_la_derniere_version_en_ligne(g, depot, github, tmp_path):
    g.outils.comptes.trousseau.mettre("github:forge", "x")
    autre = tmp_path / "autre"
    subprocess.run(["git", "clone", "-q", str(github.nu), str(autre)], check=True)
    (autre / "neuf.py").write_text("1\n")
    _g(autre, "add", "-A")
    _g(autre, "-c", "user.name=x", "-c", "user.email=x@x", "commit", "-qm", "neuf")
    _g(autre, "push", "-q", "origin", "main")
    assert "neuf.py" in str(outil(g, "projet_lister", {"projet": "forge"})["fichiers"])
    assert not (depot / "neuf.py").exists()                                  # la copie de l'utilisateur ne bouge pas
    # L'utilisateur a un commit pas envoyé : on part de chez lui, rien n'est oublié.
    (depot / "local.py").write_text("1\n")
    _g(depot, "add", "-A")
    _g(depot, "commit", "-qm", "local")
    assert "local.py" in str(outil(g, "projet_lister", {"projet": "forge"}, fil="tache:8")["fichiers"])


def test_ajouter_un_depot_par_son_adresse_github(g, depot, github, tmp_path):
    r = outil(g, "projet_ajouter", {"chemin": "https://github.com/moi/forge", "nom": "forge-gh"})
    assert r["projet"] == "forge-gh" and (tmp_path / "Depots" / "forge" / "app.py").exists()
    assert "app.py" in str(outil(g, "projet_lister", {"projet": "forge-gh"})["fichiers"])
    assert "jeton" in outil(g, "projet_ajouter", {"chemin": "https://github.com/moi/prive"})["erreur"]


def test_envoi_et_fusion_bloques_par_commande(g, depot):
    for c in ("git push origin main", "cd /tmp && git -C x push", "git -c a=b push", "gh pr merge 4"):
        with pytest.raises(ValueError, match="projet_pr"):
            g.outils._terminal({"commande": c}, None)
        assert "projet_pr" in outil(g, "projet_commande", {"projet": "forge", "commande": c})["erreur"], c
    from guilde.projets import verifier_envoi
    for c in ("git stash push", "git log --grep push", "echo push", "git status"):
        verifier_envoi(c)


# --- gros dépôts ------------------------------------------------------------------------------

@pytest.fixture
def gros(g, depot):
    for i in range(130):
        (depot / "api").mkdir(exist_ok=True)
        (depot / "api" / f"r{i}.py").write_text(f'"""Routes numéro {i}."""\nRESERVATION = {i}\n')
    (depot / "tests").mkdir()
    (depot / "tests" / "test_a.py").write_text("RESERVATION = 1\n" * 40)
    (depot / "JOURNAL.md").write_text("# Journal\n\nRESERVATION " + "x" * 5000 + "\n")
    (depot / "long.py").write_text('@router.get("/x")\nasync def lire_x():\n    pass\n' + "a = 1\n" * 900 + "class Fin:\n    pass\n")
    (depot / "page.js").write_text("// Page de vente\nexport default function Page() {\n  const onClic = () => 1;\n}\n")
    _g(depot, "add", "-A")
    _g(depot, "commit", "-qm", "gros")
    return depot


def test_gros_depot_rien_n_est_coupe_en_silence(g, gros):
    r = outil(g, "projet_lister", {"projet": "forge"})
    assert r["total"].startswith("135") and "api/ (130 fichiers)" in r["dossiers"]
    assert "page.js (4 lignes) — Page de vente" in r["fichiers"]
    r = outil(g, "projet_lister", {"projet": "forge", "chemin": "tests"})
    assert r["fichiers"] == ["tests/test_a.py (40 lignes)"]
    r = outil(g, "projet_chercher", {"projet": "forge", "texte": "RESERVATION"})
    assert r["coupe"].startswith("171 résultats dans 132 fichiers") and len(r["resultats"]) == 60
    assert r["resultats"][0].startswith("api/")                              # le code avant les tests et les documents
    r = outil(g, "projet_chercher", {"projet": "forge", "texte": "RESERVATION", "chemin": "tests"})
    assert len(r["resultats"]) == 40 and "coupe" not in r
    r = outil(g, "projet_chercher", {"projet": "forge", "texte": "reservation", "chemin": "JOURNAL.md"})
    assert "majuscules" in r["info"] and len(r["resultats"][0]) < 300         # ligne énorme : le passage seulement
    assert "introuvable" in outil(g, "projet_chercher", {"projet": "forge", "texte": "a", "chemin": "absent"})["erreur"]


def test_long_fichier_donne_son_plan(g, gros):
    r = outil(g, "projet_lire", {"projet": "forge", "chemin": "long.py"})
    assert r["lignes"] == "1-100 sur 905" and "debut=101" in r["suite"]
    assert r["plan"] == ["2: GET /x → lire_x", "904: Fin"]
    r = outil(g, "projet_lire", {"projet": "forge", "chemin": "long.py", "debut": 880})
    assert r["lignes"] == "880-905 sur 905" and "plan" not in r and "suite" not in r
    r = outil(g, "projet_lire", {"projet": "forge", "chemin": "JOURNAL.md"})
    assert "ligne coupée" in r["contenu"]


def test_carte_du_depot(g, depot):
    d = g.cfg.donnees / "cartes" / "forge"
    d.mkdir(parents=True)
    (d / "CARTE.md").write_text("# Carte\nVa voir api/.")
    (d / "voix.md").write_text("# Voix")
    r = outil(g, "projet_lister", {"projet": "forge"})
    assert "Va voir" in r["carte"] and r["fiches"] == ["_carte/voix.md"] and r["fichiers"]
    assert "carte" not in outil(g, "projet_lister", {"projet": "forge", "chemin": "app.py"})
    assert "# Voix" in outil(g, "projet_lire", {"projet": "forge", "chemin": "_carte/voix.md"})["contenu"]
    assert "fiche inconnue" in outil(g, "projet_lire", {"projet": "forge", "chemin": "_carte/../../projets.yaml"})["erreur"]


def test_modules_installes_relies_dans_chaque_copie(g, depot):
    (depot / "web" / "modules").mkdir(parents=True)
    (depot / "web" / "modules" / "x.js").write_text("1")
    f = g.cfg.donnees / "projets.yaml"
    f.write_text(f.read_text() + "  partages: [web/modules]\n")
    outil(g, "projet_ecrire", {"projet": "forge", "chemin": "web/a.js", "contenu": "2\n"})
    if not WINDOWS:
        assert outil(g, "projet_commande", {"projet": "forge", "commande": "cat web/modules/x.js"})["sortie"] == "1"
    copie, = (g.cfg.donnees / "copies").glob("*/web/modules/x.js")
    assert copie.read_text() == "1"
    outil(g, "projet_commit", {"projet": "forge", "message": "a"})
    assert _g(depot, "show", "--name-only", "--format=", "guilde/tache-7") == "web/a.js"      # le lien n'est pas enregistré


def test_une_pr_par_sujet(g, depot, github):
    g.outils.comptes.trousseau.mettre("github:forge", "x")
    _travail(g)
    r = outil(g, "projet_sujet", {"projet": "forge", "sujet": "Été & TVA"})
    assert r["branche"] == "guilde/tache-7-ete-tva"
    assert "a + b" in outil(g, "projet_lire", {"projet": "forge", "chemin": "app.py"})["contenu"]      # rien du sujet d'avant
    outil(g, "projet_ecrire", {"projet": "forge", "chemin": "tva.py", "contenu": "1\n"})
    assert "projet_commit" in outil(g, "projet_sujet", {"projet": "forge", "sujet": "autre"})["erreur"]
    outil(g, "projet_commit", {"projet": "forge", "message": "tva"})
    assert outil(g, "projet_pr", PR)["branche"] == "guilde/tache-7-ete-tva"
    assert _g(github.nu, "log", "--format=%s", "main..guilde/tache-7-ete-tva") == "tva"
    outil(g, "projet_sujet", {"projet": "forge", "sujet": "autre"})
    assert "reviens" in outil(g, "projet_sujet", {"projet": "forge", "sujet": "ete tva"})["info"]
    assert "mots" in outil(g, "projet_sujet", {"projet": "forge", "sujet": "!!"})["erreur"]


def test_modifier_supporte_un_decalage_et_montre_le_vrai_texte():
    """Vu en vrai : Qwen4 recopie les mots justes avec deux espaces de trop, 12 fois de suite."""
    from guilde.projets import remplacer_decale as r
    f = "const f = () => {\n  try {\n    a();\n  } finally { b(); }\n};\n\nif (x) return;\n"
    # Tout est décalé de deux espaces : remis à la bonne marge.
    neuf, info = r(f, "    a();\n    } finally { b(); }".replace("    a", "      a"), "      a();\n      c();\n    } finally { b(); }")
    assert neuf == f.replace("    a();\n", "    a();\n    c();\n") and "lignes 3 à 4" in info
    # Dans l'autre sens, et première ligne prise sans sa marge.
    assert r(f, "try {\n  a();", "try {\n  if (y)\n    a();")[0] == f.replace("    a();", "    if (y)\n      a();")
    assert r(f, "a();", "a(1);")[0] == f.replace("    a();", "    a(1);")
    assert r(f, "      a();\n", "")[0] == f.replace("    a();\n", "")                     # supprimer
    # Décalage irrégulier (en Python, deviner serait dangereux) : refus, avec le vrai texte.
    py = "def f():\n    if a:\n        b()\n    c()\n"
    neuf, info = r(py, "if a:\n    b()\nc()\nd()", "x")
    assert neuf is None and "    2│    if a:" in info
    neuf, info = r(py, "  if a:\n  b()\n    c()", "x")
    assert neuf is None and "espaces" in info and "    3│        b()" in info
    assert r(py, "rien de tel", "x")[0] is None and r("a\nb\na\n", "  a", "c")[0] is None
    assert r("\tif a {\n\t\tb()\n\t}\n", "if a {\n\tb()\n}", "if c {\n\tb()\n}")[0] == "\tif c {\n\t\tb()\n\t}\n"


def test_modifier_dit_ou_sont_les_doublons(g, depot):
    assert outil(g, "projet_ecrire", {"projet": "forge", "chemin": "d.py", "contenu": "a = 1\nb = 2\na = 1\n"})["ok"]
    assert "lignes 1, 3" in outil(g, "projet_modifier", {"projet": "forge", "chemin": "d.py", "ancien": "a = 1", "nouveau": "a = 2"})["erreur"]
    r = outil(g, "projet_modifier", {"projet": "forge", "chemin": "d.py", "ancien": "  b = 2", "nouveau": "  b = 3"})
    assert r["ok"] and "indentation" in r["info"]
    assert "│b = 3" in outil(g, "projet_lire", {"projet": "forge", "chemin": "d.py"})["contenu"]


def test_la_copie_du_relecteur_part_de_la_version_a_relire(g, depot):
    """Vu en vrai : le relecteur n'avait pas les fichiers de la PR, donc ni lecture normale ni tests."""
    _travail(g)
    g.outils.projets.a_relire = lambda fil, projet: "guilde/tache-7" if (fil, projet) == ("tache:9", "forge") else None
    assert "b + a" in outil(g, "projet_lire", {"projet": "forge", "chemin": "app.py"}, fil="tache:9")["contenu"]
    assert "a + b" in outil(g, "projet_lire", {"projet": "forge", "chemin": "app.py"}, fil="tache:10")["contenu"]
    # Il juge, il n'écrit pas : vu en vrai, il corrigeait sa copie puis validait une version qui n'est pas la PR.
    for nom, args in (("projet_modifier", {"chemin": "app.py", "ancien": "b + a", "nouveau": "x"}),
                      ("projet_ecrire", {"chemin": "n.py", "contenu": "x"}), ("projet_commit", {"message": "x"})):
        assert "À REPRENDRE" in outil(g, nom, {"projet": "forge", **args}, fil="tache:9")["erreur"]
