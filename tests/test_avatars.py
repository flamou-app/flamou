"""Avatars : formes géométriques d'une couleur unie ; le choix de l'utilisateur ne change que l'en-tête de la fiche."""

import re

import pytest
from fastapi.testclient import TestClient

from guilde.fiches import FORMES, YEUX, charger_agent, lire_fiche, regler_avatar
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}
JS = "guilde/web/statique/avatars.js"


def test_memes_formes_que_les_dessins():
    js = open(JS, encoding="utf-8").read()
    dessins = re.search(r"const DESSINS = \{(.*?)\n\};", js, re.S).group(1)
    assert set(re.findall(r"^\s{2}(\w+): ['f]", dessins, re.M)) == set(FORMES)
    noms = re.search(r"export const FORMES = \{(.*?)\};", js, re.S).group(1)
    assert set(re.findall(r"(\w+): \"", noms)) == set(FORMES)
    yeux = re.search(r"export const YEUX = \{(.*?)\};", js, re.S).group(1)
    assert set(re.findall(r"(\w+): \"", yeux)) == set(YEUX)


def test_regler_avatar_garde_la_fiche_intacte(g):
    chemin = g.cfg.donnees / "agents" / "majordome" / "fiche.md"
    texte_avant = charger_agent(g.cfg.donnees, "majordome").fiche
    av = regler_avatar(g.cfg.donnees, "majordome", {"forme": "festonne", "couleur": "#3b82f6", "yeux": "grands"})
    assert av == {"perso": True, "forme": "festonne", "couleur": "#3B82F6", "yeux": "grands"}
    meta, texte = lire_fiche(chemin)
    assert meta["avatar"] == av and meta["id"] == "majordome" and texte == texte_avant      # Qwen4 voit la même fiche
    apres = chemin.read_text(encoding="utf-8")
    assert "# Fiche d'identité" in apres                                                     # commentaires gardés
    for faux, msg in (({"forme": "ronde", "couleur": "#000000"}, "forme"), ({"forme": "rond", "couleur": "rouge"}, "couleur"),
                      ({"forme": "rond", "couleur": "#000000", "yeux": "louches"}, "yeux")):
        with pytest.raises(ValueError, match=msg):
            regler_avatar(g.cfg.donnees, "majordome", faux)
    assert chemin.read_text(encoding="utf-8") == apres                                      # un refus ne touche à rien
    assert regler_avatar(g.cfg.donnees, "majordome", None) == {"perso": False}              # retour au hasard


def test_api_avatar(g):
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "Tél"}, headers=H)
        r = c.post("/api/agents/majordome/avatar", json={"forme": "trefle", "couleur": "#F472B6"}, headers=H)
        assert r.json()["avatar"]["forme"] == "trefle"
        m = next(a for a in c.get("/api/agents").json()["agents"] if a["id"] == "majordome")
        assert m["avatar"] == {"perso": True, "forme": "trefle", "couleur": "#F472B6", "yeux": "ovales"}
        assert c.post("/api/agents/majordome/avatar", json={"hasard": True}, headers=H).json()["avatar"] == {"perso": False}
        assert c.post("/api/agents/majordome/avatar", json={"forme": "trefle", "couleur": "x"}, headers=H).status_code == 400


def test_avatars_3d_servis_et_en_cache(g):
    """Le module 3D est servi, gardé hors ligne par le service worker, et connaît les mêmes yeux."""
    js3d = open("guilde/web/statique/avatars3d.js", encoding="utf-8").read()
    yeux = re.search(r"const YEUX = \{(.*?)\n\};", js3d, re.S).group(1)
    assert set(re.findall(r"^\s{2}(\w+): \{", yeux, re.M)) == set(YEUX)
    assert 'c.add("/s/avatars3d.js")' in open("guilde/web/statique/sw.js", encoding="utf-8").read()
    app = open("guilde/web/statique/app.js", encoding="utf-8").read()
    assert 'import("/s/avatars3d.js")' in app and 'from "/s/avatars3d.js"' not in app   # facultatif : sans lui, la 2D
    assert re.findall(r"^import .*$", js3d, re.M) == ['import { DESSINS, ECHELLES } from "/s/avatars.js";']   # aucune bibliothèque
    # même taille visuelle pour toutes les formes, en 2D comme en relief : un facteur par forme, autour du centre du dessin
    av = open("guilde/web/statique/avatars.js", encoding="utf-8").read()
    echelles = dict(re.findall(r"(\w+): ([\d.]+)", re.search(r"export const ECHELLES = \{(.*?)\};", av, re.S).group(1)))
    assert set(echelles) == set(FORMES) and echelles["rond"] == "1"
    assert 'class="gabarit"' in av and "translate(50 52) scale(${ECHELLES[forme]}) translate(-50 -52)" in av
    assert "if (k !== 1) M = mul(M, echelle(k, k, k));" in js3d
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        r = c.get("/s/avatars3d.js")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
        assert len(r.content) < 48_000                                                   # léger, même pour le téléphone


def test_enveloppe_avatar_garde_le_repli_2d():
    """L'avatar reste un SVG complet (repli 2D) dans une enveloppe qui porte l'état et l'apparence pour la 3D."""
    js = open(JS, encoding="utf-8").read()
    gabarit = re.search(r"export function avatar\(.*?\n\}", js, re.S).group(0)
    for attendu in ('class="avatar av-${activite}', 'data-av-forme="${forme}"', 'data-av-couleur="${couleur}"',
                    'data-av-yeux="${yeux}"', '<g class="perso">', "${DECORS}"):
        assert attendu in gabarit
    css = open("guilde/web/statique/app.css", encoding="utf-8").read()
    assert ".avatar.en-3d .perso { visibility: hidden; }" in css                     # la 2D ne se cache qu'une fois la 3D dessinée


def test_tous_les_agents_sont_lisses(g):
    """Plus de texture : ni choix, ni fourrure dessinée. Une ancienne fiche qui en a une reste lisible, et la perd à la prochaine retouche."""
    fiche = g.cfg.donnees / "agents" / "majordome" / "fiche.md"
    regler_avatar(g.cfg.donnees, "majordome", {"forme": "trefle", "couleur": "#F472B6", "yeux": "ronds"})
    fiche.write_text(fiche.read_text(encoding="utf-8").replace("  yeux: ronds\n", "  yeux: ronds\n  texture: longs\n"), encoding="utf-8")
    (g.cfg.donnees / "interface.yaml").write_text("texture_avatars: velours\n", encoding="utf-8")
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "Tél"}, headers=H)
        assert "texture_commune" not in c.get("/api/agents").json()
        r = c.post("/api/agents/majordome/avatar", json={"forme": "rond", "couleur": "#F472B6", "texture": "longs"}, headers=H)
        assert r.json()["avatar"] == {"perso": True, "forme": "rond", "couleur": "#F472B6", "yeux": "ovales"}
    for nom in ("avatars.js", "avatars3d.js", "app.js", "parcours.js", "app.css"):
        assert not re.search(r"pelage|fourrure|texture_|TEXTURES|data-av-texture", open(f"guilde/web/statique/{nom}", encoding="utf-8").read(), re.I), nom


def test_flamme_vivante_servie_et_facultative(g):
    """La flamme du campement : servie, gardée hors ligne, sans bibliothèque ni souris, et l'interface s'ouvre sans elle."""
    lire = lambda n: open(f"guilde/web/statique/{n}", encoding="utf-8").read()
    js, app, relief = lire("flamme.js"), lire("app.js"), lire("avatars3d.js")
    assert 'import("/s/flamme.js").catch' in app and 'from "/s/flamme.js"' not in app
    assert 'c.add("/s/flamme.js").catch' in lire("sw.js")
    assert not re.search(r"^import ", js, re.M) and not re.search(r"pointermove|mousemove", js)
    for fonction in set(re.findall(r"relief\(\)\?\.(\w+)", js)):                          # ce qu'elle demande aux avatars existe
        assert f"export function {fonction}(" in relief
    gestes = set(re.findall(r"^  (\w+): \[[\d.]+, \(", relief, re.M)) | {"cligne"}                       # et les gestes aussi
    demandes = {g for appel in re.findall(r"faire\(a, (.*)", js) for g in re.findall(r'"(\w+)"', appel)}
    assert {"vent", "saut", "hoche"} <= demandes <= gestes
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        assert c.get("/s/flamme.js").status_code == 200


def test_fleur_retiree_et_ancienne_fiche_tolerée(g):
    """La forme « fleur » n'est plus proposée ; une ancienne fiche qui l'a garde un avatar valide (repli sur le hasard)."""
    assert "fleur" not in FORMES
    av = open("guilde/web/statique/avatars.js", encoding="utf-8").read()
    assert not re.search(r"fleur", av, re.I) and not re.search(r"fleur", open("guilde/web/statique/avatars3d.js", encoding="utf-8").read(), re.I)
    assert "a.perso && DESSINS[a.forme] ? a.forme : noms[h % noms.length]" in av      # forme inconnue -> forme valide tirée de l'id
    with pytest.raises(ValueError):
        regler_avatar(g.cfg.donnees, "majordome", {"forme": "fleur", "couleur": "#F472B6"})
    fiche = g.cfg.donnees / "agents" / "majordome" / "fiche.md"
    regler_avatar(g.cfg.donnees, "majordome", {"forme": "rond", "couleur": "#F472B6", "yeux": "ronds"})
    fiche.write_text(fiche.read_text(encoding="utf-8").replace("forme: rond", "forme: fleur"), encoding="utf-8")
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "Tél"}, headers=H)
        assert c.get("/api/agents").status_code == 200


def test_formes_4d_feutrees(g):
    """Les 14 formes 4D feutrées sont déclarées partout (fiches, 2D, 3D) et respectent les pauses."""
    formes_4d = ("tesseract", "cellules16", "cellules24", "glome", "cellules5", "duocylindre", "clifford",
                 "etoile4d", "spheretore", "berlingot4d", "hypergoutte", "haricot4d", "baie120", "klein")
    assert len(FORMES) == 37
    assert set(formes_4d) <= set(FORMES)
    js3d = open("guilde/web/statique/avatars3d.js", encoding="utf-8").read()
    bloc4d = re.search(r"const FORMES_4D = \{(.*?)\};", js3d, re.S).group(1)
    assert set(re.findall(r"(\w+): \d+", bloc4d)) == set(formes_4d)
    assert 'document.body.classList.contains("cachee")' in js3d and 'document.body.classList.contains("traversee")' in js3d
    # Tous les états d'animation (repos, travail, contrôle PC/navigue, attente, sommeil) passent par le même pipeline 3D/4D
    for etat in ("repos", "reflechit", "ecrit", "navigue", "attend", "en_file", "range", "pause", "dort"):
        assert f"  {etat}:" in js3d
    assert "navigue:.18" in js3d and "uDy-.8" in js3d
    for forme in formes_4d:
        av = regler_avatar(g.cfg.donnees, "majordome", {"forme": forme, "couleur": "#EA7441", "yeux": "ronds"})
        assert av["forme"] == forme


def test_formes_4d_jamais_tirees_mais_choisissables(tmp_path):
    """Les 14 formes 4D restent dans FORMES (choix à la main) mais le tirage d'après l'identifiant ne les donne jamais."""
    import shutil, subprocess
    from pathlib import Path
    from guilde.fiches import FORMES_4D
    STATIQUE = Path(JS).parent
    assert len(FORMES) == 37 and len(FORMES_4D) == 14 and set(FORMES_4D) < set(FORMES)
    js = (STATIQUE / "avatars.js").read_text(encoding="utf-8")
    for f in FORMES:
        assert re.search(rf"\b{f}: \"", js.split("export const FORMES =")[1].split("};")[0]), f
    assert set(re.findall(r'"(\w+)"', js.split("export const FORMES_4D")[1].split(";")[0])) == set(FORMES_4D)
    assert "noms = TIRAGE" in js
    node = shutil.which("node")
    if node:
        (tmp_path / "a.mjs").write_text(js.replace('from "/s/', 'from "./'), encoding="utf-8")
        for dep in re.findall(r'from "/s/([\w.-]+)"', js):
            shutil.copy(STATIQUE / dep, tmp_path / dep)
        code = ("import {apparence} from './a.mjs'; const v=new Set();"
                "for(let i=0;i<5000;i++){v.add(apparence({id:'agent-'+i}).forme);v.add(apparence({id:'x'+i,avatar:{perso:true,forme:'fleur'}}).forme);}"
                "console.log([...v].join(','))")
        sortie = subprocess.run([node, "--input-type=module", "-e", code], cwd=tmp_path, capture_output=True, text=True, check=True).stdout
        tirees = set(sortie.strip().split(","))
        assert tirees and not tirees & set(FORMES_4D) and tirees <= set(FORMES)
        manuel = subprocess.run([node, "--input-type=module", "-e", "import {apparence} from './a.mjs';"
                                 "console.log(apparence({id:'z',avatar:{perso:true,forme:'klein',couleur:'#3DB5AA'}}).forme)"],
                                cwd=tmp_path, capture_output=True, text=True, check=True).stdout.strip()
        assert manuel == "klein"


def test_etats_lisibles_et_distincts():
    """Chaque état clé possède une posture/rythme fluide, des gestes propres et un décor cerveau+livres pour range."""
    js3d = open("guilde/web/statique/avatars3d.js", encoding="utf-8").read()
    assert len(js3d.encode("utf-8")) <= 43_000
    assert "sin(t * 11)" not in js3d and "sin(u * PI * 6)" not in js3d
    bloc_etats = re.search(r"const ETATS = \{(.*?)\n\};", js3d, re.S).group(1)
    bloc_gestes = re.search(r"const GESTES = \{(.*?)\n\};", js3d, re.S).group(1)
    gestes_def = set(re.findall(r"^  (\w+): \[", bloc_gestes, re.M))
    attendus = {
        "reflechit": ("medite: true", {"penche", "plisse", "eureka"}),
        "ecrit": ("redige: true", {"litligne", "hoche"}),
        "navigue": ("balaye: true", {"clic", "suit", "plisse"}),
        "attend": ("elance: true", {"sautille", "appelle", "curieux"}),
        "en_file": ("dandine: true", {"trepigne", "voisin", "ebroue"}),
        "range": ("trie: true", {"classe", "hoche"}),
    }
    lignes = {}
    for etat, (signature, gestes) in attendus.items():
        m = re.search(rf"^  {etat}: \{{(.*)\}},$", bloc_etats, re.M)
        assert m, f"État manquant : {etat}"
        ligne = m.group(1)
        lignes[etat] = ligne
        assert signature in ligne, f"Signature {signature} absente de {etat}"
        for g in gestes:
            assert f"{g}:" in ligne and g in gestes_def, f"Geste {g} absent de {etat}/GESTES"
    assert len(set(lignes.values())) == len(attendus)
    av = open("guilde/web/statique/avatars.js", encoding="utf-8").read()
    css = open("guilde/web/statique/app.css", encoding="utf-8").read()
    assert 'class="cerveau"' in av and 'class="livre l1"' in av and 'class="livre l3"' in av
    assert "@keyframes livre-g" in css and "@keyframes cerveau-pouf" in css
    assert "body.moins-animations .av-range .d-range .l1" in css
    assert 'class="deco d-file"' in av and 'class="aig-m"' in av and 'class="nuage"' in av
    assert ".av-en_file .d-file" in css and ".av-reflechit .d-reflexion .nuage" in css
