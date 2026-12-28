"""Tests de l'architecture i18n et de la traduction FR -> EN de Flamou."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde import i18n
from guilde.app import Guilde
from guilde.config import Config
from guilde.contexte import consigne_compactage, consigne_en_plein_travail, regles, socle
from guilde.fiches import Agent
from guilde.reglages import Reglages
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app


RACINE = Path(__file__).resolve().parent.parent
LOCALES = RACINE / "guilde" / "locales"
STATIQUE = RACINE / "guilde" / "web" / "statique"
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")


def _charger(langue: str) -> dict[str, str]:
    return json.loads((LOCALES / f"{langue}.json").read_text(encoding="utf-8"))


def test_parite_stricte_locales_fr_en():
    """Aucune clé manquante, aucune valeur vide, et variables {…} identiques entre fr.json et en.json."""
    fr = _charger("fr")
    en = _charger("en")
    assert fr, "fr.json ne doit pas être vide"
    assert set(fr.keys()) == set(en.keys()), (
        f"Clés divergentes : seulement FR={sorted(set(fr) - set(en))}, seulement EN={sorted(set(en) - set(fr))}"
    )
    for cle, val_fr in fr.items():
        val_en = en[cle]
        assert isinstance(val_fr, str) and val_fr.strip(), f"Valeur FR vide pour {cle}"
        assert isinstance(val_en, str) and val_en.strip(), f"Valeur EN vide pour {cle}"
        vars_fr = sorted(PLACEHOLDER_RE.findall(val_fr))
        vars_en = sorted(PLACEHOLDER_RE.findall(val_en))
        assert vars_fr == vars_en, f"Variables divergentes pour {cle} : FR={vars_fr} vs EN={vars_en}"


def test_aucune_cle_manquante_front_et_back():
    """Toutes les clés statiques t("...") et data-i18n* utilisées dans le front et le backend existent dans fr.json et en.json."""
    fr = _charger("fr")
    en = _charger("en")
    cles_trouvees: set[str] = set()

    # 1. Attributs data-i18n* dans index.html et les fichiers JS
    attr_re = re.compile(r'data-i18n(?:-[a-z-]+)?="([a-z0-9_.-]+)"')
    for f in [STATIQUE / "index.html", *STATIQUE.glob("*.js")]:
        txt = f.read_text(encoding="utf-8")
        cles_trouvees.update(attr_re.findall(txt))

    # 2. Appels statiques t("cle.sous_cle", ...) dans les fichiers JS (hors concaténations dynamiques "prefixe." + var)
    js_t_re = re.compile(r'(?<![a-zA-Z0-9_.])(?:t|trad)\(\s*"([a-z][a-z0-9_]*\.[a-z0-9_.-]*[a-z0-9_-])"\s*(?:,|\))')
    for f in STATIQUE.glob("*.js"):
        if f.name == "i18n.js":
            continue
        cles_trouvees.update(js_t_re.findall(f.read_text(encoding="utf-8")))

    # 3. Appels i18n.t("cle.sous_cle", ...) côté Python
    py_t_re = re.compile(r'i18n\.t\(\s*"([a-z][a-z0-9_]*\.[a-z0-9_.-]*[a-z0-9_-])"')
    for f in (RACINE / "guilde").rglob("*.py"):
        cles_trouvees.update(py_t_re.findall(f.read_text(encoding="utf-8")))

    assert cles_trouvees, "Aucune clé détectée dans le code"
    manquantes_fr = sorted(k for k in cles_trouvees if k not in fr)
    manquantes_en = sorted(k for k in cles_trouvees if k not in en)
    assert not manquantes_fr, f"Clés manquantes dans fr.json : {manquantes_fr}"
    assert not manquantes_en, f"Clés manquantes dans en.json : {manquantes_en}"


def test_aucune_chaine_francaise_oubliee_dans_en():
    """en.json ne doit pas contenir d'accents ou mots français évidents oubliés (hors noms propres)."""
    en = _charger("en")
    fr = _charger("fr")
    accent_fr_re = re.compile(r"[àâäçéèêëîïôöùûüÿœæÀÂÄÇÉÈÊËÎÏÔÖÙÛÜŸŒÆ]")
    exceptions_accents = {"langue.fr"}
    accents_trouves = {
        k: v for k, v in en.items()
        if k not in exceptions_accents and accent_fr_re.search(v)
    }
    assert not accents_trouves, f"Accents français oubliés dans en.json : {accents_trouves}"

    mots_fr_re = re.compile(r"\b(campement|forgeron|valider|annuler|fermer|enregistrer|sauvegarder|aucune|parametres|reglages|tache|taches|etabli|etablis)\b", re.I)
    mots_trouves = {k: v for k, v in en.items() if mots_fr_re.search(v)}
    assert not mots_trouves, f"Mots français oubliés dans en.json : {mots_trouves}"
    assert len(en) == len(fr)


def test_index_html_couvert_par_i18n():
    """Les éléments visibles statiques de index.html portent des attributs data-i18n*."""
    html = (STATIQUE / "index.html").read_text(encoding="utf-8")
    assert 'data-i18n="nav.campement"' in html
    assert 'data-i18n="nav.messages"' in html
    assert 'data-i18n="nav.taches"' in html
    assert 'data-i18n="nav.a_decider"' in html
    assert 'data-i18n="nav.profil"' in html
    assert 'data-i18n-placeholder="nav.chercher_placeholder"' in html


def test_module_i18n_interpolation_et_repli():
    assert i18n.normaliser_langue("en-US") == "en"
    assert i18n.normaliser_langue("fr_FR") == "fr"
    assert i18n.normaliser_langue("xx") == "fr"
    assert i18n.langue_valide("en")
    assert i18n.langue_valide("fr")
    assert not i18n.langue_valide("xx")

    assert i18n.t("nav.campement", "fr") == "Le campement"
    assert i18n.t("nav.campement", "en") == "Camp"
    assert i18n.t("camp.agent_plus", "en", n=3) == "3 agents"
    assert i18n.t("cle.qui.nexiste.pas", "en") == "cle.qui.nexiste.pas"


def test_reglages_langue_et_prompts_bilingues(tmp_path):
    reg = Reglages(tmp_path)
    assert reg.langue() == "fr"
    assert not reg.langue_definie()
    assert "# L'utilisateur" in reg.presentation("fr")
    assert "# The user" in reg.presentation("en")

    reg.regler_langue("en")
    assert reg.langue() == "en"
    assert reg.langue_definie()

    assert "always write in English" in regles(langue="en")
    assert "toujours en français" in regles(langue="fr")
    agent = Agent(id="test", dossier=tmp_path, meta={"nom": "Test"}, fiche="# Fiche Test", carte="")
    s_en = socle(agent, tmp_path)
    assert "always write in English" in s_en
    assert "# User profile" in s_en
    assert "English" in consigne_compactage(350, "en")
    assert "English" in consigne_en_plein_travail("en")


def test_endpoints_locales_et_api_langue(g):
    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as client:
        r_fr = client.get("/locales/fr.json")
        assert r_fr.status_code == 200
        assert r_fr.json()["nav.campement"] == "Le campement"

        r_en = client.get("/locales/en.json")
        assert r_en.status_code == 200
        assert r_en.json()["nav.campement"] == "Camp"

        assert client.get("/locales/xx.json").status_code == 404
        for langue in ("fr", "en"):
            assert "{{PRODUIT}}" in (LOCALES / f"{langue}.json").read_text(encoding="utf-8")
            assert "{{PRODUIT}}" not in client.get(f"/locales/{langue}.json").text   # le nom du produit, pas son repère
            assert not any("{{PRODUIT}}" in v for v in i18n.charger_locale(langue).values())

        assert g.reglages.langue() == "fr"
        g.reglages.regler_langue("en")
        assert g.reglages.langue() == "en"
        r_man = client.get("/s/manifest.webmanifest")
        assert r_man.status_code == 200
        assert r_man.json()["lang"] == "en"


def test_aucun_script_echappe_dans_html():
    r"""Empêche toute balise </script> cassée dans les pages HTML statiques et Tauri."""
    racine = Path(__file__).resolve().parent.parent
    dossiers = [racine / "guilde" / "web" / "statique", racine / "bureau" / "page"]
    fichiers = [p for d in dossiers if d.is_dir() for p in d.rglob("*.html")]
    assert fichiers, "Aucun fichier HTML trouvé"
    fautifs = []
    for f in fichiers:
        contenu = f.read_text(encoding="utf-8")
        if r"<\/script>" in contenu:
            fautifs.append(str(f.relative_to(racine)))
    assert not fautifs, f"Balise invalide trouvée dans : {fautifs}"


def test_aucun_code_brut_dans_les_textes():
    """« ${…} » n'est remplacé qu'entre accents graves : entre guillemets simples ou doubles, le code s'afficherait tel quel à l'écran."""
    fautes = []
    for f in sorted(STATIQUE.glob("*.js")):
        for debut, texte in _chaines_simples(f.read_text(encoding="utf-8")):
            if "${" in texte:
                fautes.append(f"{f.name}:{debut} {texte[:80]}")
    assert not fautes, "\n".join(fautes)
    assert _chaines_simples("x = '${esc(t(\"a.b\", \"C\"))}';") == [(1, '${esc(t("a.b", "C"))}')]           # le motif d'origine est bien vu
    assert _chaines_simples('x = "${n} jours";') == [(1, "${n} jours")]
    assert _chaines_simples("x = `${a ? '<b>' : \"\"} l'${b}`; // l'${c}") == [(1, "<b>"), (1, "")]


def test_traductions_jamais_masquees_par_une_variable():
    """Dans « taches.map((t) => t("clé")) », t est la tâche : la page planterait. Là, on écrit trad("clé")."""
    outil, js = Path(__file__).parent / "aides" / "traductions_masquees.js", sorted(STATIQUE.glob("*.js"))
    node = shutil.which("node")
    if not node:
        pytest.skip("Node absent")
    r = subprocess.run([node, "--expose-internals", str(outil), *map(str, js)], capture_output=True, text=True, timeout=60)
    if r.returncode:
        pytest.skip("ce Node ne donne pas accès à son analyseur")
    assert r.stdout == "", r.stdout


def _chaines_simples(js: str) -> list[tuple[int, str]]:
    """(ligne, contenu) de chaque chaîne '…' ou "…" ; les gabarits, commentaires et expressions régulières sont sautés."""
    out, pile, i, avant = [], [], 0, ""
    def gabarit(i: int) -> int:
        while js[i] != "`":
            if js[i] == "\\":
                i += 1
            elif js.startswith("${", i):
                pile.append("`")
                return i + 2
            i += 1
        return i + 1
    while i < len(js):
        c = js[i]
        if c.isspace():
            i += 1
            continue
        if js.startswith("//", i):
            i = js.find("\n", i) if "\n" in js[i:] else len(js)
            continue
        if js.startswith("/*", i):
            i = js.index("*/", i) + 2
            continue
        if c in "'\"":
            j = i + 1
            while js[j] != c:
                j += 2 if js[j] == "\\" else 1
            out.append((js.count("\n", 0, i) + 1, js[i + 1:j]))
            i, avant = j + 1, "x"
        elif c == "`":
            i = gabarit(i + 1)
            avant = "(" if pile and pile[-1] == "`" and js.startswith("${", i - 2) else "x"
        elif c == "{":
            pile.append("{")
            i, avant = i + 1, "("
        elif c == "}":
            if pile.pop() == "`":
                i = gabarit(i + 1)
                avant = "(" if js.startswith("${", i - 2) else "x"
            else:
                i, avant = i + 1, "("
        elif c == "/" and avant in ("", "("):
            classe, i = False, i + 1
            while js[i] != "/" or classe:
                if js[i] == "\\":
                    i += 1
                elif js[i] in "[]":
                    classe = js[i] == "["
                i += 1
            i, avant = i + 1, "x"
        elif mot := re.match(r"[\w$]+", js[i:]):
            i, avant = i + mot.end(), "(" if mot[0] in ("return", "typeof", "case", "in", "of", "else", "await") else "x"
        else:
            i, avant = i + 1, "x" if c in ")]" else "("
    return out


def test_capacites_en_anglais(g):
    """Skills : noms et phrases de chaque famille et de chaque outil, dans les deux langues, sans écart avec capacites.py."""
    from guilde import capacites
    fr, en = _charger("fr"), _charger("en")
    for genre, table in (("famille", capacites.DESCRIPTIONS_FAMILLES), ("outil", capacites.DESCRIPTIONS_OUTILS)):
        for ident, (nom, resume) in table.items():
            assert (fr[f"cap.{genre}.{ident}.nom"], fr[f"cap.{genre}.{ident}.resume"]) == (nom, resume), ident
            assert en[f"cap.{genre}.{ident}.resume"] != resume, ident
    g.reglages.regler_langue("en")
    familles = {f["id"]: f for f in capacites.lister(g)["familles"]}
    assert (familles["3d"]["nom"], familles["memoire"]["nom"], familles["forgeron"]["nom"]) == ("3D modeling", "Memory", "Blacksmith")
    assert familles["mail"]["outils"][0]["resume"].startswith("Find messages")
    g.reglages.regler_langue("fr")
    assert next(f for f in capacites.lister(g)["familles"] if f["id"] == "memoire")["nom"] == "Mémoire"


def test_premiers_pas_du_serveur_en_anglais(g):
    """Les questions des premiers pas arrivent dans la langue choisie ; une phrase inconnue et les textes de l'utilisateur ne changent pas."""
    from guilde import bienvenue
    francais = re.compile(r"[éèêàçùôîœ]|\b(ton|tes|avec|pour|les|des)\b", re.I)
    for etape in bienvenue.ETAPES:
        q = i18n.traduire_champs(bienvenue.question(g, etape), "en")
        for texte in [q["replique_feu"], *(c[k] for c in q["choix"] for k in ("libelle", "detail", "badge"))]:
            assert not francais.search(texte), (etape, texte)
    r = i18n.traduire_champs({"replique_suite": "Enchanté Zoé ! On regarde ce qui tourne le mieux sur ton PC.", "contenu": "Bonjour à tous"}, "en")
    assert r == {"replique_suite": "Nice to meet you, Zoé! Let's see what runs best on your PC.", "contenu": "Bonjour à tous"}
    assert i18n.depuis_source("Phrase jamais vue, 5,4 Go", "en") == "Phrase jamais vue, 5.4 GB"
    assert i18n.depuis_source("Recommandé", "fr") == "Recommandé"


def test_horaires_de_routine_en_anglais():
    """L'exemple montré dans la page anglaise est accepté, et veut dire la même chose que l'exemple français."""
    from datetime import datetime
    from guilde.routines import en_francais, prochaine
    exemples = [_charger(lg)["app.x.chaque_jour_07_30_en"].split(" · ") for lg in ("en", "fr")]
    exemples = [*zip(*exemples), ("Monday, Thursday 18:00", "lundi,jeudi 18:00"), ("weekends 10:00", "le week-end 10:00"),
                ("daily 07:30", "chaque jour 07:30"), ("every hour", "toutes les 1 heures"), ("every 10 minutes", "toutes les 10 minutes")]
    la = datetime(2026, 1, 7, 8, 0)
    for anglais, francais in exemples:
        assert prochaine(en_francais(anglais), la) == prochaine(francais, la), anglais
        assert en_francais(francais) == francais


def test_demandes_d_accord_en_anglais(g):
    """Ce qu'un agent demande est traduit ; ses mots à lui, un texte inconnu et les données enregistrées ne changent pas."""
    dire = lambda x: i18n.depuis_source(x, "en", unites=False)
    assert dire("envoyer un mail à a@b.example : « Les 32 Go »") == 'send an email to a@b.example: "Les 32 Go"'
    assert dire("lancer « ls » dans son bac à sable") == 'run "ls" in its sandbox'
    assert dire("un résumé libre de 5 Go") == "un résumé libre de 5 Go"
    g.reglages.regler_langue("en")
    n = g.validations.demander("majordome", "prive:majordome", "terminal", '{"commande": "ls"}', "lancer « ls » dans son bac à sable")
    with TestClient(creer_app(g, None, {"testserver"})) as client:
        code = Acces(g.base).creer_code("test")
        assert client.post("/api/appairer", json={"code": code, "nom": "PC"}, headers={"X-Guilde": "1"}).status_code == 200
        assert client.get("/api/validations").json()["validations"][0]["resume"] == 'run "ls" in its sandbox'
        m = client.get("/api/fils/prive:majordome/messages").json()["messages"][-1]
        assert m["affiche"].startswith(f"Card V-{n}: ") and m["texte"].startswith("Carte de validation V-")
    assert g.validations.en_attente()[0]["resume"] == "lancer « ls » dans son bac à sable"


def test_langue_ecrite_dans_la_page(g):
    """La page connaît la langue enregistrée avant tout appel : les textes posés au chargement des modules sont dans la bonne langue."""
    with TestClient(creer_app(g, None, {"testserver"})) as client:
        assert '<html lang="fr">' in client.get("/").text
        g.reglages.regler_langue("en")
        assert '<html lang="en" data-langue="en">' in client.get("/").text
        assert "Something new in Flamou." in client.get("/sw.js").text


def test_le_navigateur_ne_propose_pas_de_traduire():
    """Flamou a son propre choix de langue : Chromium en anglais proposait de traduire à chaque ouverture."""
    from pathlib import Path
    assert '<meta name="google" content="notranslate">' in Path("guilde/web/statique/index.html").read_text(encoding="utf-8")


def test_la_barre_de_la_fenetre_a_la_couleur_de_la_barre_laterale():
    import re
    from pathlib import Path
    html, css = (Path("guilde/web/statique") / "index.html", Path("guilde/web/statique") / "app.css")
    cote = re.search(r"--cote-fond: (#\w{6})", css.read_text(encoding="utf-8"))[1]
    couleurs = re.findall(r'<meta name="theme-color" content="(#\w{6})"( media="\(min-width: 900px\)")?>', html.read_text(encoding="utf-8"))
    assert couleurs[0][0] == cote and couleurs[0][1] and not couleurs[-1][1]      # le téléphone garde la sienne
