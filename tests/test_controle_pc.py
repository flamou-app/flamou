"""Présence 3D d'un agent qui contrôle le PC : module web, page overlay transparente et fenêtre Tauri."""

from pathlib import Path

from fastapi.testclient import TestClient

from guilde.web.serveur import creer_app

STATIQUE = Path("guilde/web/statique")
BUREAU = Path("bureau")

OUTILS_PC_ATTENDUS = (
    "bureau_lire",
    "bureau_voir",
    "bureau_agir",
    "bureau_guider",
    "pc_chercher",
    "pc_lister",
    "pc_deplacer",
    "pc_lire",
    "pc_ecrire",
    "pc_presse_papiers",
    "ouvrir_sur_pc",
    "terminal",
)


def test_module_controle_pc_et_branchements(g):
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    js, app, css, sw = lire("controle-pc.js"), lire("app.js"), lire("app.css"), lire("sw.js")
    ov_html, ov_js = lire("overlay-pc.html"), lire("overlay-pc.js")

    # Branchement dans app.js
    assert 'from "/s/controle-pc.js"' in app
    assert "CONTROLE_PC.evenement(d)" in app
    assert "window.CONTROLE_PC = CONTROLE_PC" in app

    # Les 12 outils de contrôle PC/bureau sont bien filtrés
    for outil in OUTILS_PC_ATTENDUS:
        assert f'"{outil}"' in js

    # Mode Guide (guide_surligner), repli SVG via avatars.js et délai anti-clignotement
    assert 'from "/s/avatars.js"' in js
    assert '"guide_surligner"' in js
    assert "DELAI_RETRAIT_MS = 2500" in js
    assert "controle-guide-cadre" in js and "controle-guide-bulle" in js

    # Mode calme respecté en JS et CSS
    assert "calme()" in js
    assert "body.moins-animations .controle-pc" in css
    assert "prefers-reduced-motion: reduce" in css

    # Page overlay transparente (sans script inline pour respecter la CSP)
    assert '<script type="module" src="/s/overlay-pc.js"></script>' in ov_html
    assert "background: transparent" in ov_html
    assert "new EventSource(" in ov_js and "/api/evenements" in ov_js
    assert "demarrer3D()" in ov_js
    assert "flamou-overlay:actif" in ov_js and "flamou-overlay:repos" in ov_js

    # Service worker à jour
    assert 'const CACHE = "guilde-v121";' in sw
    assert '"/s/controle-pc.js"' in sw
    assert '"/s/overlay-pc.html"' in sw
    assert '"/s/overlay-pc.js"' in sw

    # Fichiers servis en 200 par le serveur web
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        for chemin in ("/s/controle-pc.js", "/s/overlay-pc.html", "/s/overlay-pc.js"):
            r = c.get(chemin)
            assert r.status_code == 200, chemin


def test_fenetre_tauri_overlay_pc():
    rs = (BUREAU / "src/main.rs").read_text(encoding="utf-8")
    assert 'const OVERLAY_PC: &str = "overlay-pc";' in rs
    assert "/s/overlay-pc.html" in rs
    assert ".transparent(true)" in rs
    assert ".decorations(false)" in rs
    assert ".always_on_top(true)" in rs
    assert ".skip_taskbar(true)" in rs
    assert ".focused(false)" in rs
    assert ".shadow(false)" in rs
    assert ".visible(false)" in rs
    assert "set_ignore_cursor_events(true)" in rs
    assert "flamou-overlay:actif" in rs
    assert ".background_color(tauri::window::Color(0, 0, 0, 0))" in rs
    assert "work_area()" in rs
    assert "GDK_BACKEND" in rs
    assert "--overlay-seul" in rs


def test_overlay_jeton_local_sans_cookie():
    js = (STATIQUE / "overlay-pc.js").read_text(encoding="utf-8")
    assert 'PARAMS.get("overlay")' in js and "history.replaceState" in js
    assert '"X-Guilde-Overlay": JETON' in js
    assert '"/api/evenements?overlay=" + encodeURIComponent(JETON)' in js
    assert '"/api/evenements"' in js                  # repli cookie sans jeton
    rs = (BUREAU / "src/main.rs").read_text(encoding="utf-8")
    assert 'd["jeton_overlay"]' in rs and '"overlay.jeton"' in rs
    assert '"GUILDE_DONNEES"' in rs and '"LOCALAPPDATA"' in rs
    assert 'append_pair("overlay"' in rs
    # « pret » crée l'overlay sans condition sur --discret
    bloc = rs.split('d["pret"]')[1].split('d["ouvrir"]')[0]
    assert "creer_overlay_pc(&a, &origine, indice.as_deref())" in bloc and "discret" not in bloc


def test_marche_aller_retour_et_absence_avatar():
    js = (STATIQUE / "controle-pc.js").read_text(encoding="utf-8")
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    app = (STATIQUE / "app.js").read_text(encoding="utf-8")

    # Marche aller/retour depuis le campement ou la colonne de gauche
    assert "function trouverOrigine(" in js
    assert "function animerTrajet(" in js
    assert 'sensTrajet: "aller"' in js
    assert 'sensTrajet: "retour"' in js
    assert "controle-pc-marcheur" in js and ".controle-pc-marcheur" in css
    assert "en-marche" in js and ".controle-pc.en-marche" in css

    # Personnage unique : disparition de l'avatar d'origine (campement + panneau gauche) en gardant l'espace
    assert "en-mission-pc" in js
    assert "#cote .ligne-agent.en-mission-pc > .avatar" in css
    assert "#place-feu .autour.en-mission-pc > .avatar" in css
    # Un seul personnage vivant : l'en-tête et la fiche de droite le cachent aussi.
    assert "#titre .avatar[data-agent], #panneau .avatar[data-agent]" in js
    assert "#titre .avatar.en-mission-pc" in css and "#panneau .avatar.en-mission-pc" in css
    # La carte passe devant les avatars du campement (400) et reste sous les menus (500).
    import re
    z = int(re.search(r"\.controle-pc \{[^}]*z-index: (\d+)", css).group(1))
    assert 400 < z < 500
    assert "opacity: 0; visibility: hidden;" in css
    assert "CONTROLE_PC.estEnMission(a.id)" in app
    assert "CONTROLE_PC.appliquerAbsences();" in app

    # Repli propre si le panneau de gauche est masqué/replié et en mode calme
    assert "colonne-repliee" in js and "!cote.hidden" in js and "!cote.inert" in js
    assert "if (modeOverlay || !agentId) return null;" in js
    assert "calme()" in js
    assert "body.moins-animations .controle-pc-marcheur" in css
    assert "prefers-reduced-motion: reduce" in css


def test_marche_aller_fluide_sans_saut():
    js = (STATIQUE / "controle-pc.js").read_text(encoding="utf-8")
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    assert 'noeud.classList.add("arrivee-marche")' in js
    assert ".controle-pc.arrivee-marche { animation: none; }" in css
    assert "anim.pause();" in js and "anim.play()" in js
    assert "Math.cos(Math.PI * u)" in js
