"""La colonne de gauche : Flamou et le Forgeron à part, et les établis = les tentes du campement."""

from pathlib import Path

STATIQUE = Path("guilde/web/statique")


def _app():
    return (STATIQUE / "app.js").read_text(encoding="utf-8")


def test_agents_de_base_a_part_de_l_equipe():
    js = _app()
    assert 'const BASE = ["majordome", "forgeron"];' in js
    assert 'Favoris' in js and 'ico("etoile", 12)' in js and 'class="bloc-base${long}"' in js
    assert 'Toujours là' not in js
    assert '!favs.includes(id)' in js
    assert 'autres.length ? ' in js
    assert '$("#liste-equipe").innerHTML = sectionsEquipe();' in js
    assert 'htmlHubTelephone()' in js and 'masquesEquipe()' in js


def test_favoris_clic_droit_et_persistance():
    js = _app()
    menu = (STATIQUE / 'menu.js').read_text(encoding='utf-8')
    css = (STATIQUE / 'app.css').read_text(encoding='utf-8')
    assert 'const CLE_FAVORIS = "flamou-favoris-agents";' in js
    assert 'function estFavori(id)' in js and 'function basculerFavori(id)' in js
    assert 'favs.length > 3' in js and 'bloc-base-long' in js
    assert 'Ajouter aux favoris' in menu and 'Retirer des favoris' in menu
    assert '!UNIQUES.includes(a.id)' in menu
    assert '#cote .defile .bloc-base.bloc-base-long { position: static; }' in css
    assert css.index('#cote .defile .bloc-base.bloc-base-long') < css.index('/* Réglages > Téléphone Android')


def test_etablis_synchronises_avec_les_tentes():
    js, camp = _app(), (STATIQUE / "campement.js").read_text(encoding="utf-8")
    assert "projets: () => projets([])" in camp                             # la même liste que les tentes
    assert "CAMP.projets()" in js and "Établis" in js and '"Salons"' not in js
    assert 'href="#/projet/${encodeURIComponent(p.fil)}"' in js
    assert 'marquerFilActif(nom === "fil" || nom === "projet" ? arg : null);' in js
    assert 'decodeURIComponent(location.hash) === "#/projet/" + p.fil' in js       # surligné quand on est dans sa tente


def test_etabli_seul_allume_a_gauche_et_liste_jamais_tranchee():
    from pathlib import Path
    js = Path("guilde/web/statique/app.js").read_text(encoding="utf-8")
    css = Path("guilde/web/statique/app.css").read_text(encoding="utf-8")
    assert '!(nom === "projet" && a.closest("#cote"))' in js
    assert 'classList.toggle("defile-haut"' in js
    assert "#cote.defile-haut .pages" in css and "position: sticky" in css


def test_navigation_haut_gauche_pro_et_mode_compact():
    html = (STATIQUE / "index.html").read_text(encoding="utf-8")
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    assert 'class="pages" aria-label="Navigation principale"' in html
    assert html.count('class="nav-ic"') == 5 and html.count('class="nav-lbl"') == 5
    for onglet in ("fils", "taches", "cartes", "routines", "capacites"):
        assert f'data-onglet="{onglet}"' in html
    assert html.count('src="/s/flamou-avatar.svg"') == 2
    assert "#cote .pages a .nav-ic" in css
    assert "#cote .pages a.actif::before" in css
    assert "#cote .pages::after" in css
    assert "body.colonne-compacte #cote .pages a .nav-lbl { display: none; }" in css
    assert "prefers-reduced-motion: reduce" in css
    assert css.index("#cote .pages a .nav-ic") < css.index("/* Réglages > Téléphone Android")
