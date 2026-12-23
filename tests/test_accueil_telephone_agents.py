"""Accueil téléphone : hub agents & établis (grille Favoris + Établis, liste conversations, recherche rapide), PC 100 % intact."""

from pathlib import Path

STATIQUE = Path("guilde/web/statique")


def lire(nom: str) -> str:
    return (STATIQUE / nom).read_text(encoding="utf-8")


def test_accueil_tel_cache_le_feu_et_garde_le_campement_pc_intact():
    html, app, css = lire("index.html"), lire("app.js"), lire("app.css")
    assert html.count('src="/s/flamou-avatar.svg"') == 2
    assert 'id="profil-tel"' in html and 'id="nouveau-tel"' in html
    assert 'data-onglet="fils"' in html and "<span>Agents</span>" in html
    assert 'document.body.classList.toggle("accueil-tel", vue === vueFils);' in app
    # Le feu de camp reste dans le DOM pour le PC
    assert 'id="place-feu"' in app and 'id="veillee"' in app
    # Sur téléphone uniquement, la scène est masquée et le hub agents affiché
    assert "body.accueil-tel .veillee { display: none; }" in css
    assert "body.accueil-tel .equipe-tel.hub-tel" in css
    assert ".hub-profil-btn, .hub-plus-btn { display: none; }" in css


def test_ordre_favoris_etablis_et_avatars_officiels():
    app = lire("app.js")
    assert 'const BASE = ["majordome", "forgeron"];' in app
    assert "const favIds = [...BASE.filter((id) => E.agents[id]), ...favExtras];" in app
    assert "const etablis = CAMP.projets();" in app
    assert "const tuiles = [...tuilesFav, ...tuilesEtablis];" in app
    assert 'av("agent:" + id, 60)' in app
    assert 'av("agent:" + a.id, 48)' in app
    assert 'av("agent:" + m, 36)' in app
    assert "avatarMoi(34)" in app


def test_recherche_rapide_et_menu_contextuel_hub_tel():
    app, menu, css = lire("app.js"), lire("menu.js"), lire("app.css")
    assert 'id="hub-filtre"' in app and 'id="hub-filtre-effacer"' in app
    assert "function filtrerHubTelephone()" in app and "function brancherHubTelephone()" in app
    assert "a.hub-tuile[data-fil], a.hub-ligne[data-fil]" in menu
    assert ".hub-grille" in css and "grid-template-columns: repeat(3, minmax(0, 1fr));" in css
    assert ".hub-recherche-barre" in css and "body.moins-animations .hub-tuile" in css
    assert "@media (prefers-reduced-motion: reduce)" in css


def test_cache_sw_a_jour():
    sw = lire("sw.js")
    assert 'const CACHE = "guilde-v118";' in sw
