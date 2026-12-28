"""Le campement : une tente par projet (nom de l'espace), éclairée quand un agent y travaille, et des noms au sol."""

from pathlib import Path

from fastapi.testclient import TestClient

from guilde.fichiers import maintenant
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}

from aides.francais import en_francais

STATIQUE = Path("guilde/web/statique")


def _client(g):
    c = TestClient(creer_app(g, None, {"testserver"}))
    c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
    return c


def test_tente_au_nom_du_projet(g):
    g.fils.creer_salon("boutique-ia", ["majordome"], projet="boutique-ia")
    g.fils.creer_salon("cuisine", ["majordome"])
    dossier = g.cfg.donnees / "projets" / "boutique-ia"
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "espace.yaml").write_text("nom: Boutique AI\ndomaines: []\n", encoding="utf-8")
    with _client(g) as c:
        fils = {f["id"]: f for f in c.get("/api/fils").json()["fils"]}
        assert fils["salon:boutique-ia"]["titre"] == "Boutique AI"
        assert "titre" not in fils["salon:cuisine"]                       # sans espace : l'interface met le nom du salon en forme


def test_chantiers(g):
    """Les conversations où l'on travaille en ce moment ; un travail qui attend son tour n'éclaire pas la tente."""
    g.fils.creer_salon("cuisine", ["majordome"])
    ajouter = "INSERT INTO file(priorite, type, agent, fil, charge, etat, cree_le, maj_le) VALUES(3,'tour',?,?,'{}',?,?,?)"
    with _client(g) as c:
        assert c.get("/api/etat").json()["chantiers"] == []
        g.base.x(ajouter, ("majordome", "salon:cuisine", "attente", maintenant(), maintenant()))
        assert c.get("/api/etat").json()["chantiers"] == []
        g.base.x("UPDATE file SET etat='en_cours'")
        assert c.get("/api/etat").json()["chantiers"] == ["salon:cuisine"]


def test_interface_du_campement(g):
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    js, app, css = lire("campement.js"), lire("app.js"), lire("app.css")
    assert 'from "/s/campement.js"' in app and '"/s/campement.js"' in lire("sw.js")
    assert "a.tente[data-fil]" in lire("menu.js")                          # clic droit sur une tente : le menu de son salon
    for c in ("nom-feu", "ecriteau", "discret", "lueur-tente", "bande-tentes"):
        assert c in js and "." + c in css, c
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        assert c.get("/s/campement.js").status_code == 200


def test_le_campement_ne_defile_pas_dans_le_vide():
    """Le marteau du Forgeron, invisible au repos, dépassait sous le paysage ; un campement caché (téléphone) ne se dessine pas."""
    regle = (STATIQUE / "app.css").read_text(encoding="utf-8").split("\n.veillee {", 1)[1].split("}", 1)[0]
    assert "overflow: clip" in regle
    assert "if (!v.clientWidth) return;" in (STATIQUE / "campement.js").read_text(encoding="utf-8")


def test_le_feu_et_son_bois():
    from pathlib import Path
    import guilde.web
    statique = Path(guilde.web.__file__).parent / "statique"
    js = (statique / "campement.js").read_text(encoding="utf-8")
    assert "${cernes(0, 0, r * 0.62, r)}" in js and "${FOYER}</svg>" in js          # des bûches au bout coupé, dans leur cercle de galets
    # la lanterne et le fanion ne portent que la flamme, sans ses bûches
    assert "${FLAMME_NUE}" in (statique / "etabli.js").read_text(encoding="utf-8") and "FLAMME_NUE.replaceAll" in (statique / "tente.js").read_text(encoding="utf-8")


def test_le_feu_montre_l_etat_de_flamou():
    """Le feu est Flamou : une classe fl-<état> suit son vrai état, et ses états n'animent que transform et opacity."""
    import re
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    js, css = lire("campement.js"), lire("app.css")
    assert 'const sien = E.agents.majordome ? etatDe("majordome") : "repos"' in js and 'f.classList.add("fl-" + sien)' in js
    assert 'class="flamou-pose"><g class="flamou-vie">' in js and js.count("</g></g>") >= 1
    bloc = css[css.index("Le feu est Flamou"):]
    for e in ("reflechit", "ecrit", "attend", "pause", "dort"):
        assert f".fl-{e} " in bloc, e
    for kf in re.findall(r"@keyframes fl-\\w+ \\{(.*?)\\}\\n", bloc + "\n", re.S):
        assert set(re.findall(r"([a-z-]+)\\s*:", kf)) <= {"transform", "opacity"}, kf
    assert "body.moins-animations .flamou-vie" in bloc and "body.cachee .flamou-pose" in bloc
    assert 'svg.classList.contains("fl-ecrit")' in lire("flamme.js")
    flamme = lire("flamme.js")
    assert "const fige = svg.classList.contains(\"fl-pause\") || svg.classList.contains(\"fl-dort\")" in flamme      # plus d'ondulation en pause ni endormi
    assert 'if (svg.classList.contains("fl-attend")) F.clins = [];' in flamme                      # ses clins d'œil suspendus quand il attend
    assert "etatFlamou(dessin);" in flamme                                                          # la lanterne suit aussi


def test_le_feu_delegue_et_garde_la_memoire():
    """Flamou chef d'orchestre et gardien du foyer : l'étincelle de délégation, les bûches de mémoire et la taille selon les souvenirs,
    branchées sur les vrais événements du flux, seulement transform et opacity, rien onglet caché ni en mode calme."""
    import re
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    js, css = lire("campement.js"), lire("app.css")
    assert 'evenement: (d) => { FORGE.evenement(d); evenementFeu(d); }' in js          # app.js passe déjà chaque événement du flux à CAMP.evenement
    assert "CAMP.evenement(d);" in lire("app.js")
    debut = js.index("Flamou chef d'orchestre")
    bloc = js[debut:js.index("  return { place, nom, classes,", debut)]           # seulement le nouveau bloc
    for e in ('d.type === "delegation"', 'd.type === "tache_rendue"', 'd.type === "memoire"', "grandir(d.souvenirs)", "grandir(d.total_actifs)"):
        assert e in bloc, e
    assert "if (immobile()) return;" in bloc and 'document.body.classList.contains("cachee") || calme()' in bloc
    assert "const ETINCELLES = 4, MEMOIRES = 3;" in bloc and "vols >= ETINCELLES" in bloc and "memoires >= MEMOIRES" in bloc
    assert "Math.log1p(souvenirs)" in bloc and "Math.min(1.15," in bloc
    assert 'closest("[inert]")' in bloc                                              # pas le campement vu au loin depuis une tente
    assert ".animate(" in bloc and "setInterval" not in bloc and "requestAnimationFrame" not in bloc
    # les éléments créés sont retirés à la fin
    for c in ("etincelle-deleguee", "lueur-arrivee", "buche-memoire", "crepitement-memoire", "fumee-memoire"):
        assert f'"{c}' in bloc and f".{c}" in css, c
    assert bloc.count(".remove()") >= 5
    # une enveloppe porte la taille (scale), sans toucher aux transforms des états sur .flamou-pose
    assert '<g class="flamou-taille"><g class="flamou-pose">' in js and "poserTaille(f);" in js
    assert "#feu .flamou-taille { transform-box: view-box; transform-origin: 50px 80px; scale: var(--souvenirs, 1);" in css
    anim = css[css.index("Flamou chef d'orchestre et gardien"):]
    assert "body.moins-animations #feu .flamou-taille" in anim
    # le sursaut du feu n'anime que translate
    sursaut = bloc[bloc.index("function sursaut"):bloc.index("async function deleguer")]
    assert "translate" in sursaut and "transform" not in sursaut and "scale" not in sursaut


def test_le_decor_foret_laisse_le_feu_tel_quel():
    """Le décor (clairière en forêt, nuit bleue) habille le campement sans toucher au feu : le dégradé de la flamme et sa lueur
    restent dans la scène, rien ne se pose sur le feu ni dessous, et les lucioles se tiennent tranquilles en mode calme."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    js, decor, css = lire("campement.js"), lire("decor.js"), lire("app.css")
    assert '<linearGradient id="f-flamme" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FF6A3D"/><stop offset="1" stop-color="#FFB03A"/>' in js
    assert '<div class="lueur" style="left:${cx - 430 * e}px;top:${sol - 230 * e}px;width:${860 * e}px;height:${500 * e}px"></div>' in js
    assert "decorSol(v, w, h, sol, e)" in js and ".feu-majordome" in decor and "d-halo\"" not in decor
    assert "body.moins-animations .luciole-camp" in css
    assert "/s/decor.js" in lire("sw.js")
def test_les_agents_autour_du_feu_sont_plus_petits():
    """Les agents assis autour du feu sont au moins 20 % plus petits ; le Forgeron et le feu de Flamou ne changent pas."""
    js = (STATIQUE / "campement.js").read_text(encoding="utf-8")
    assert "taille = Math.round(46 * 0.78 * t * e);" in js                  # −22 % autour du feu
    assert "Math.round(46 * t * e)" not in js
    assert "haut: Math.round(dy + y * e - taille / 2)" in js                # même centre : la place ne bouge pas
    forge = (STATIQUE / "forge.js").read_text(encoding="utf-8")
    assert "0.78" not in forge

def test_les_noms_sont_des_ecriteaux_qui_ne_se_genent_pas():
    """Les noms des agents autour du feu et du Forgeron sont des micro-écriteaux de bois sombre, et quand l'un gênerait un autre
    écriteau, un avatar, le feu, une tente, la forge ou le bas de l'écran, il se décale autour de son agent au lieu de s'effacer."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    js, css = lire("campement.js"), lire("app.css")
    bloc = css[css.index("Micro-écriteaux du campement"):]
    for c in ("#place-feu .nom-feu {", "linear-gradient(180deg, #2c241f, #1e1917)", "border: 1px solid #5c493a", "color: #f5efe6",
              "#place-feu .nom-feu::after", ".ecriteau-haut", ".pose-gauche", ".pose-droite"):
        assert c in bloc, c
    assert "#gens .nom-feu" in css                                           # l'établi garde ses noms
    debut = js.index("Les noms sont des micro-écriteaux")
    noms = js[debut:js.index("  // Ce que la flamme sait", debut)]
    for c in ("ranger(v, tous)", 'el.classList.remove("discret")', '"ecriteau-haut"', '"pose-gauche"', '"pose-droite"',
              '".feu-majordome, #tentes .tente svg, #tentes .ecriteau', ".bienvenue, .bas-feu", "Séparation bornée", "--dx", "--dy"):
        assert c in noms, c
    assert "discrets.add" not in noms                                        # plus de nom effacé parce qu'il en gêne un autre
    assert 'v.closest(".portail")) return' in noms                           # rien à mesurer quand le campement est vu de loin


def test_surplus_de_tentes_dans_la_bande():
    """Trop de projets pour les côtés du feu : les premières tentes restent plantées autour du feu (avec leurs sentiers),
    et seules les suivantes passent dans la bande du bas. Sur un écran étroit, toutes vont dans la bande, comme avant."""
    js = (STATIQUE / "campement.js").read_text(encoding="utf-8")
    bloc = js.split("const tous = projets(agents.concat")[1].split('$("#tentes").innerHTML = html;')[0]
    assert 'capacite = panorama ? 6 : parCote(w, $("#vue").clientHeight) * 2;' in bloc      # PC inchangé ; téléphone : 6 tentes autour du feu
    assert "const autour = capacite ? tous.slice(0, capacite) : []" in bloc          # les premières restent autour du feu
    assert "bande = capacite ? tous.slice(capacite) :" in bloc                       # seul le surplus va dans la bande
    assert "autour.forEach((t, i) => poser(" in bloc and "if (capacite) {" in bloc
    assert 'rendreBande(bande, tous)' in bloc and 'places ? "" : bande' not in bloc        # la bande n'est plus vidée quand des tentes restent plantées
    assert "places" not in bloc
    assert '[...tous].sort((a, b) => b.allumee - a.allumee' in bloc                  # écran étroit : la bande garde son ordre d'avant

def test_dossiers_tentes_liquid_glass():
    """Les tentes de la bande du bas peuvent se regrouper en dossiers verre liquide squircle, persistés localement et réconciliés."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    js, css = en_francais(lire("campement.js")), lire("app.css")
    assert 'CLE_DOSSIERS = "flamou.dossiers-tentes.v1"' in js
    for sym in ("export function reconcilierDossiers", "creerDossier", "ajouterAuDossier", "sortirDuDossier", "renommerDossier", "ouvrirDossier", "fermerDossier", "demarrerSuiviGliss"):
        assert sym in js, sym
    for cls in (".dossier-tentes", ".dossier-tuile", ".dossier-grille", ".dossier-bulle", ".dossier-voile", ".dossier-sortir", ".tente-fantome", ".cible-fusion"):
        assert cls in css, cls
    assert "backdrop-filter: blur(18px)" in css and "backdrop-filter: blur(26px)" in css
    assert "border-radius: 26%" in css and "corner-shape: squircle" in css
    assert "body.moins-animations .dossier-tuile" in css
    assert 'aria-label="Sortir du dossier"' in js

def test_deplacement_elements_et_effet_mii():
    """Avatars, tentes autour du feu et forge déplaçables librement avec persistance normalisée,
    effet Mii de la Wii (prise, balancement pendulaire, rebond à la dépose), recalcul du décor et réinitialisation discrète."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    js, css = lire("campement.js"), lire("app.css")
    # Persistance en coordonnées normalisées dans localStorage + disposition par défaut conservée
    for cle in (
        "flamou.positions-campement.v1",
        "SEUIL_GLISSER = 8",
        "versPixels",
        "versRatios",
        "appliquerPositions",
        "brancherDeplacement",
        "reinit-campement",
        "Réinitialiser le campement",
    ):
        assert cle in js, cle
    # Éléments ciblés : avatars du cercle, tentes autour du feu (jamais bande-tentes) et forge
    assert "#cercle > .autour[data-agent]" in js and "#tentes > .tente[data-fil]" in js and 'target.closest("#forge")' in js
    # Hooks Mii + recalcul des chemins pavés (compatible avec ou sans decorSol) et anti-collision des noms
    assert "flamou:avatar-pris" in js and "flamou:avatar-pose" in js
    assert 'typeof decorSol === "function"' in js and "rafraichirDecor(true)" in js
    assert "--mii-angle" in js and "mii-pose" in js and "en-prise" in js
    # Styles Mii, élévation des tentes/forge, bouton discret et respect du mode calme / reduced-motion
    for sel in (
        "@keyframes mii-gigote",
        "@keyframes mii-pose",
        "#cercle > .autour.en-prise .avatar",
        "#cercle > .autour.en-prise::before",
        "#cercle > .autour.mii-pose .avatar",
        "#tentes > .tente.deplacement-decor",
        "#place-feu #forge[data-en-prise=\"1\"]",
        ".lien-reinit-camp",
        "body.moins-animations #cercle > .autour.en-prise .avatar",
    ):
        assert sel in css, sel


def test_rien_ne_reste_pose_dans_le_ciel():
    """Un avatar peut être soulevé dans le ciel, mais lâché au-dessus de la ligne de sol il retombe sur l'herbe (chute accélérée,
    puis squash-and-stretch) ; tentes et forge ne se posent jamais dans le ciel ; les positions gardées et restaurées sont au sol."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    js, css = lire("campement.js"), lire("app.css")
    for cle in ("function ligneSol(p)", "function topAuSol(type, p, elH)", "const surLeSol = ", "pose?.geom?.sol",
                'if (prise.type !== "avatar") top = surLeSol(prise.type, p, prise.h, top);',
                'const solTop = baseDevant(p, fin.el, left, top, fin.w, fin.h), chute = solTop - top;', 'let cible = surLeSol("avatar", p, h, top);',
                'easing: "cubic-bezier(0.55, 0.05, 0.85, 0.25)"', "mii-chute", "if (chute > 1 && !calme() && fin.el.animate)"):
        assert cle in js, cle
    assert js.count('surLeSol("avatar", p, h, brut)') == 1 and 'surLeSol("tente", p, h, brut)' in js and 'surLeSol("forge", p, h, brut)' in js
    assert "if (prise?.actif || chutes)" in js
    assert "mii-chute" in css


def test_perspective_profondeur_et_chute_devant():
    """Perspective selon la profondeur (plus petit vers l'horizon, plus grand devant, taille par défaut inchangée), tri de
    profondeur par les pieds, et avatar lâché sur une tente ou la forge qui retombe devant, à leur base."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    js, css = lire("campement.js"), lire("app.css")
    for cle in ("const PENTE_PERSPECTIVE = 0.0047;", "function facteurPerspective(type, p, el)", "function appliquerPerspective(type, p, el)",
                "function memoriserDefautAvatar(el)", "function trierProfondeur(p)", "if (!p || !aDesPositions(positions)) return;",
                "function baseDevant(p, el, left, top, w, h)", "const solTop = baseDevant(p, fin.el, left, top, fin.w, fin.h), chute = solTop - top;"):
        assert cle in js, cle
    assert "#cercle > .autour.perspective-camp, #tentes > .tente.perspective-camp { transform-origin: 50% 100%; }" in css



def test_lune_grande_crateres_et_phases_du_jour():
    """La lune du décor est grande, montre mers et cratères en relief, et suit toute seule la phase du jour parmi quatre formes,
    sans la demi-lune du quartier et sans bouton pour la changer."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    decor, camp, css = lire("decor.js"), lire("campement.js"), lire("app.css")
    for phase in ("pleine", "gibbeuse", "croissant", "fin"):
        assert f"{phase}:" in decor, phase
    assert "quartier:" not in decor and '"quartier"' not in decor and "reelle:" not in decor
    assert "formeLuneDuJour" in decor and "calculPhaseReelle" in decor and "MOIS_SYNODIQUE" in decor
    assert "MERS_LUNAIRES" in decor and "CRATERES_LUNAIRES" in decor
    assert "cratere-lunaire" in decor and "lune-cendree" in decor and "d-lune-phase" in decor
    assert "data-phase-lune" in decor and "phaseLuneActive()].join()" in camp      # la scène se redessine quand la forme du jour change
    # plus de clic sur la lune, ni de phase gardée dans le navigateur
    for texte in (decor, camp, css):
        assert "bouton-lune" not in texte
    assert "phase-lune.v1" not in decor and "phaseLuneSuivante" not in decor


def test_etoile_filante_rare_et_discrete():
    """Une étoile filante au fond du ciel : une chance sur cinq toutes les heures, un seul minuteur, rien en mode calme ni quand
    l'onglet est caché, derrière les collines et les sapins, et un aperçu par ?etoile=1."""
    decor = (STATIQUE / "decor.js").read_text(encoding="utf-8")
    assert "export const CHANCE_ETOILE_FILANTE = 0.2;" in decor and "export const PERIODE_ETOILE_FILANTE = 3600000;" in decor
    assert "Math.random() < CHANCE_ETOILE_FILANTE) etoileFilante()" in decor and "PERIODE_ETOILE_FILANTE);" in decor
    # pas de minuteur en double si le campement est redessiné ou rouvert
    assert decor.count("setInterval(") == 1
    assert 'if (typeof document === "undefined" || minuteurEtoile) return;' in decor
    # mode calme, onglet caché, scène absente
    assert 'document.body.classList.contains("moins-animations")' in decor and 'matchMedia("(prefers-reduced-motion: reduce)")' in decor
    assert "document.hidden || calmeEtoile()" in decor
    assert 'document.getElementById("scene")' in decor and "scene.isConnected" in decor
    # au fond du ciel : après la lune et les étoiles, avant les collines et les sapins
    couche = decor.index("'<g class=\"ciel-filantes\"></g>'")
    assert decor.index("s += dessinerLune(mx, my, mr, phase, e);") < couche < decor.index("s += plans(0, w, sol, e,", couche - 400)
    assert 'scene.querySelector(":scope > svg > g.ciel-filantes")' in decor
    # la traînée s'effile, puis l'étoile se retire du dessin
    assert "#FFFDF5" in decor and "#DCECFF" in decor and "g.remove(); etoileEnVol = false;" in decor
    assert "180 + Math.random() * 100" in decor and "900 + Math.random() * 200" in decor
    # aperçu discret
    assert 'get("etoile") === "1"' in decor and "window.flamouEtoileFilante = etoileFilante;" in decor


def test_l_avatar_de_flamou_a_les_buches_du_feu(g):
    """L'avatar de Flamou (colonne de gauche, conversation, fiche…) reprend le vrai feu : ses bûches réalistes et leurs galets."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    avatars, dessin, camp = lire("avatars.js"), lire("flamou-avatar.svg"), lire("campement.js")
    assert '<img src="/s/flamou-avatar.svg" alt="">' in avatars and "/s/symbole.svg" not in avatars
    # les deux bûches du feu, régénérées depuis campement.js (même tracé, cernes, marques d'écorce et dégradé du bois)
    import json, shutil, subprocess
    if not shutil.which("node"):
        import pytest
        pytest.skip("node absent")
    debut, fin = camp.index("// --- le bois du feu"), camp.index("export const FOYER")
    script = camp[debut:fin].replace("export const", "const") + "\nprocess.stdout.write(JSON.stringify(BOIS));"
    bois = json.loads(subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True).stdout)
    assert bois in dessin
    assert dessin.count('fill="#E6B884"') == 2                                   # un bout coupé clair par bûche
    assert dessin.count('<ellipse cx="35" cy="98"') == 1 and 'cx="66" cy="98"' in dessin   # les galets de devant
    # ce qui ne se voit qu'animé au campement reste éteint, et la flamme garde son visage
    assert '<ellipse opacity="0" class="lueur-parole"' in dessin and "etincelle-flamou" not in dessin
    assert 'viewBox="16 6 68 92"' in dessin and 'cx="43.5" cy="64"' in dessin and 'cx="56.5" cy="64"' in dessin
    # le petit logo de la marque, en haut à gauche de la colonne, porte aussi les bûches détaillées et les galets
    assert '<div class="marque"><a href="#/fils" title="Le campement"><img src="/s/flamou-avatar.svg" alt="" width="24" height="32">' in lire("index.html")
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        r = c.get("/s/flamou-avatar.svg")
        assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")


def test_colonne_retractable_et_redimensionnable():
    """Le panneau latéral PC se replie, se rouvre, se redimensionne à la souris et mémorise son état sans toucher au mobile."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    html, css, js = lire("index.html"), lire("app.css"), lire("app.js")
    # Contrôles HTML en français et poignée accessible
    for morceau in (
        'class="rond btn-colonne-replier"',
        'data-action="basculer-colonne"',
        'aria-label="Réduire en barre étroite"',
        'id="ouvrir-colonne"',
        'aria-label="Ouvrir le panneau"',
        'id="poignee-colonne"',
        'role="separator"',
        'aria-label="Redimensionner le panneau"',
    ):
        assert morceau in html, morceau
    # Règles CSS PC, mobile et mode calme
    for morceau in (
        "--largeur-colonne: 288px;",
        ".btn-colonne-replier, #ouvrir-colonne, .poignee-colonne { display: none; }",
        "body.colonne-repliee #appli { grid-template-columns: 0 1fr; }",
        "body.avec-panneau.colonne-repliee #appli { grid-template-columns: 0 1fr var(--panneau); }",
        "cursor: col-resize;",
        "body.colonne-redim #appli, body.moins-animations #appli { transition: none; }",
        "body.au-feu #ouvrir-colonne { margin-right: auto; }",
    ):
        assert morceau in css, morceau
    # Persistance localStorage, bornes de redimensionnement, double-clic et raccourci Ctrl+B
    for morceau in (
        'const CLE_COLONNE = "flamou.colonne.v1";',
        "COLONNE_MIN = 210, COLONNE_MAX = 420",
        "COLONNE_COMPACTE = 68, COLONNE_SEUIL_COMPACTE = 165, COLONNE_SEUIL_REPLI = 36",
        'ACTIONS["basculer-colonne"]',
        '"pointerdown"',
        '"dblclick"',
        'e.key.toLowerCase() === "b"',
        "appliquerColonne();",
        "brancherColonne();",
    ):
        assert morceau in js, morceau


def test_colonne_barre_etroite_avec_les_tetes_des_avatars():
    """Entre la colonne complète et la colonne masquée, une barre étroite garde les icônes et la tête des avatars."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    css, js = lire("app.css"), lire("app.js")
    # La barre étroite n'existe que sur PC : toutes ses règles sont dans le bloc « min-width: 800px »
    debut = css.index("/* Barre étroite (68 px)")
    bloc_pc = css.index("@media (min-width: 800px) {")
    fin_pc = css.index("\n}\n", debut)
    assert bloc_pc < debut < fin_pc
    assert "@media" not in css[debut:fin_pc]
    for morceau in (
        "body.colonne-compacte #cote .marque a span,",
        "body.colonne-compacte #cote .fil > .grandit,",
        "body.colonne-compacte #cote .moi .profil-lien .grandit,",
        "body.colonne-compacte #cote .ligne-agent > .avatar",
        "width: 36px !important; height: 36px !important;",
        "body.colonne-compacte #cote .pages .badge { position: absolute;",
        "body.colonne-compacte .poignee-colonne { width: 8px; }",
    ):
        assert morceau in css, morceau
    # Trois états mémorisés, ancien format localStorage toujours relu
    for morceau in (
        'MODES_COLONNE = ["ouverte", "compacte", "repliee"]',
        'const mode = MODES_COLONNE.includes(d?.mode) ? d.mode : d?.repliee ? "repliee" : "ouverte";',
        'mode: COLONNE.mode, repliee: COLONNE.mode === "repliee"',
        'document.body.classList.toggle("colonne-compacte", COLONNE.mode === "compacte");',
        'racine.setProperty("--largeur-colonne", COLONNE_COMPACTE + "px");',
    ):
        assert morceau in js, morceau
    # Poignée : sous 36 px masquée, de 36 à 164 px barre étroite, à partir de 165 px colonne complète
    poignee = js[js.index("function brancherColonne()"):js.index('$("#retour").addEventListener')]
    assert poignee.index("if (x < COLONNE_SEUIL_REPLI)") < poignee.index("else if (x < COLONNE_SEUIL_COMPACTE)")
    assert 'COLONNE.mode === "repliee") return;' in poignee          # on peut glisser depuis la barre étroite
    assert 'poserModeColonne("ouverte", null);' in poignee           # double-clic : 288 px, ouverte
    # Bouton de la marque et Ctrl+B : ouverte ↔ barre étroite ; le bouton flottant rouvre en entier
    assert 'poserModeColonne(COLONNE.mode === "ouverte" ? "compacte" : "ouverte");' in js
    assert "Agrandir le panneau (Ctrl+B)" in js and "Réduire en barre étroite (Ctrl+B)" in js
    # Survol : nom et état de l'agent sur sa tête
    assert 't = a.nom + " · " + (ACTIVITES[etatDe(a.id)] || "");' in js


def test_panorama_du_telephone():
    """Sur téléphone, le campement devient un panorama large que l'on fait glisser au doigt, centré sur le feu : 6 tentes autour
    du feu, le surplus dans la bande du bas dès la 7e. Les étiquettes sont fines, sur une ligne, et ne masquent pas les avatars ;
    la lune reste fixe en haut à droite, loin du titre ; le bouton flamme de la colonne est masqué. Le PC ne change pas."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    js, css, decor = lire("campement.js"), lire("app.css"), lire("decor.js")
    assert 'const PANORAMA = 700, TEL = "(max-width: 799px)";' in js
    assert "function preparerPanorama(v)" in js and 'pano.className = "panorama";' in js and 'piste.className = "panorama-piste";' in js
    assert "function centrerPanorama(v)" in js
    assert "suivreLune" not in js                                   # la lune fait partie du ciel : elle ne suit pas le doigt
    assert "capacite = panorama ? 6 : parCote(w" in js                         # 6 tentes autour du feu, la 7e dans la bande
    assert "if (ev.pointerType !== \"mouse\" && surTelephone()) {" in js        # au doigt, on attrape un élément par un appui long
    mobile = css[css.index("Téléphone : le campement en panorama"):]
    assert "#ouvrir-colonne { display: none !important; }" in mobile
    assert "overflow-x: auto" in mobile and ".panorama-piste { position: relative; width: 700px;" in mobile
    assert "rgba(14,18,30,0.86)" not in css                                  # les agents gardent leur petite pancarte de bois, pas de pilule plate
    assert "#place-feu .nom-feu::after { display: none; }" not in css        # le petit piquet de la pancarte reste
    assert ":has(> #bande-tentes:not(:empty)) .panorama-piste > .place-feu" in mobile
    assert "window.innerWidth < 800 && w >= 700" in decor                     # la lune du panorama, en haut à droite du titre


def test_forge_degagee_sur_le_panorama_du_telephone():
    """Sur le panorama du téléphone, la forge et le Forgeron restent dégagés : si une tente ou un agent (étiquettes comprises)
    entre dans leur zone, le campement glisse vers la droite et la piste s'allonge d'autant, avec 16 px d'air. Le décor suit
    sans s'étirer, prolongé à gauche en miroir, et le feu revient au centre si la piste s'allonge après le premier centrage."""
    js = (STATIQUE / "campement.js").read_text(encoding="utf-8")
    assert "const AIR_FORGE = 16;" in js
    assert "function degagerForge(v)" in js
    assert 'p.querySelectorAll("#tentes > .tente, #tentes > .buche, #tentes > .autour, #cercle > .autour")' in js
    assert 'el.querySelector(":scope > .ecriteau, :scope > .nom-feu")' in js
    assert "dx = Math.max(dx, zone.d + AIR_FORGE - b.g);" in js
    assert "piste.style.width = PANORAMA + dx" in js
    assert "degagerForge(v); poserForgeSousTente(v); degagerForge(v);" in js   # la forge se pose sous la tente de gauche quand la place est libre
    assert "b.d > zone.g - AIR_FORGE" in js                                   # un élément entièrement à gauche de la forge ne la touche pas
    assert 'svg.setAttribute("viewBox"' in js and "PANORAMA + dx" in js
    assert 'g.setAttribute("transform", "scale(-1 1)");' in js
    assert "function recentrerSiAllonge(v)" in js and "degagerEcriteaux(v); centrerPanorama(v); recentrerSiAllonge(v); calerLune(v); }" in js


def test_lune_du_ciel_et_barre_onglets_ancree_sur_telephone():
    """Sur téléphone, la lune fait partie du ciel du campement et suit le paysage quand on le fait glisser, sans le suivre du doigt.
    La barre d'onglets est ancrée bord à bord en bas : sombre et mate, filet net en haut, zone sûre respectée, onglets en grille égale,
    onglet actif sobre, et Profil avec la même icône au trait que les autres onglets."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    js, css, html = lire("campement.js"), lire("app.css"), lire("index.html")
    assert "suivreLune" not in js and 'pano.addEventListener("scroll"' not in js
    barre = css[css.index("barre d'onglets ancrée bord à bord"):]
    assert "left: 0; right: 0; bottom: 0;" in barre and "border-radius: 0;" in barre
    assert "env(safe-area-inset-bottom)" in barre and "border-top: 1px solid" in barre
    assert "grid-template-columns: repeat(5, minmax(0, 1fr));" in barre
    assert "#menu a.actif::before" not in css and "#menu a.actif, #menu a[aria-current=\"page\"]" in barre
    assert '<span id="avatar-moi-menu" class="avatar-menu" hidden></span>' in html and "#menu .avatar-menu { display: none; }" in barre


def test_pancartes_de_tente_plantees_a_cote_et_titre_degage():
    """Chaque tente a une petite pancarte de bois plantée dans l'herbe à côté d'elle, sur PC comme sur téléphone.
    Sur téléphone, le titre a un peu d'air en haut pour ne pas être rogné sous l'en-tête."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    css, js = lire("app.css"), lire("campement.js")
    assert 'cote-droit" : " cote-gauche"' in js
    assert "#tentes > .tente > .ecriteau { left: auto; right: calc(100% + 3px);" in css
    assert "#tentes > .tente > .ecriteau::before" in css and "#tentes > .tente > .ecriteau::after" in css
    assert "padding-top: calc(24px + env(safe-area-inset-top));" in css


def test_campement_telephone_pancartes_compactes_et_cotes_visibles():
    """Sur téléphone, la scène du campement est dézoomée (panorama 700 px, échelle plafonnée à 0.6) pour montrer
    les côtés (tentes et accès au forgeron) dès l'ouverture, avec des pancartes compactes et nettes sans toucher au PC."""
    js = (STATIQUE / "campement.js").read_text(encoding="utf-8")
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    assert "const eMax = panorama ? 0.6 : 1.25;" in js
    assert "function emplacements(libre, e, n, panorama)" in js
    assert "const rf = fg.getBoundingClientRect()" in js
    bloc = css[css.index("pancartes du campement compactes"):]
    assert ".veillee.panorama-actif #place-feu .nom-feu {" in bloc
    assert "max-width: 88px;" in bloc
    assert "font-size: 11.5px;" in bloc
    assert ".veillee.panorama-actif #tentes > .tente > .ecriteau" in bloc


def test_flamou_et_le_forgeron_jamais_devant_une_tente():
    """Flamou est le feu et le Forgeron sa forge : membres d'un salon, ils ne sont pas redessinés devant la tente."""
    js = (STATIQUE / "campement.js").read_text(encoding="utf-8")
    assert 'pris = new Set([...auFeu, "majordome", "forgeron"]);' in js
    assert "!pris.has(id)" in js


def test_vie_attente_dans_la_tente():
    """Dans la tente de groupe, les avatars libres interagissent avec le décor (tasse, sacs, lanterne, ouverture, sac/lampions)
    avec perspective de profondeur et interruption immédiate dès qu'un vrai travail commence."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    et, te, css = lire("etabli.js"), lire("tente.js"), lire("app.css")
    for cle in ("function pauseTasse(", "function coinDetente(", "function clinLanterne(", "function regardDehors(",
                "function curiositeDecor(", "function interrompreLibre(", "const tailleProfondeur =", 'class="tasse"'):
        assert cle in et, cle
    assert "sacs-couchage" in te and "sac-dos" in te and "<g class=" in te
    assert "POIDS_VIE_TENTE" in et and "dehors: 1" in et and "tasse: 4" in et and "detente: 4" in et
    for sel in (".tasse.chaude .vapeur path", "@keyframes lanterne-clin", "@keyframes sac-tressaille",
                "@keyframes guirlande-douce", "#gens .autour.detente .avatar"):
        assert sel in css, sel


def test_vie_attente_au_campement():
    """Au campement autour du feu, les avatars libres interagissent avec les lucioles/étoiles filantes,
    les souches/bûches, le feu/tas de bûches et la tente de leur établi, avec perspective et interruption immédiate."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    ca, de, css, sw = lire("campement.js"), lire("decor.js"), lire("app.css"), lire("sw.js")
    for cle in ("function suivreLuciole(", "function reagirEtoileFilante(", "function poserSurBois(",
                "function presDuFeuOuTas(", "function visiteTente(", "function interrompreVieCamp(", "promenerCamp("):
        assert cle in ca, cle
    assert "decor-" in de and "flamou:etoile" in de
    for sel in ("#cercle .autour.vie-marche", "#cercle .autour.vie-assis .avatar", "@keyframes camp-chauffe", ".luciole-vol"):
        assert sel in css, sel
    assert "#cercle .autour.vie-marche .nom-feu" in css and 'el.classList.add("vie-marche")' in ca
    assert "@keyframes luciole-aile" in css and "aile-g" in ca
    assert 'const CACHE = "guilde-v140";' in sw
    assert 'const CACHE = "guilde-v140";' in sw


def test_pancartes_compactes_sans_disponible():
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    assert "#place-feu .autour:not(.occupe):not(.attend) > .nom-feu small { display: none; }" in css
    assert "#place-feu .nom-feu b .pancarte-pixel { height: 9px; width: auto; }" in css
