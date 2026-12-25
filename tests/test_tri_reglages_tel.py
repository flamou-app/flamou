"""Tri et épuration des réglages sur téléphone (<= 799 px), PC intact."""

from pathlib import Path

from aides.francais import en_francais

STATIQUE = Path(__file__).resolve().parent.parent / "guilde" / "web" / "statique"


def lire(nom: str) -> str:
    return (STATIQUE / nom).read_text(encoding="utf-8")


def test_profil_mobile_epure_sans_doublon_ni_entrees_pc():
    js = lire("app.js")
    assert 'const estMobileReglages = () => matchMedia("(max-width: 799px)").matches;' in js
    assert "GROUPES_REGLAGES_MOBILE" in js
    bloc = js[js.index("const GROUPES_REGLAGES_MOBILE"):js.index("function navReglages")]
    for groupe in ("Essentiel", "Équipe et accès", "Suivi et infos"):
        assert groupe in bloc
    for exclu in ("telephone-android", "#/direct", "Écran en direct"):
        assert exclu not in bloc
    nav = js[js.index("function navReglages"):js.index("async function vueReglages")]
    assert "Écran en direct" in nav and "SECTIONS.map" in nav


def test_appareils_masque_qr_sur_telephone_et_garde_pc_intact():
    js = en_francais(lire("app.js"))
    vue = js[js.index("async function vueAppareils()"):js.index("async function vueRegles()")]
    assert '<div class="pc-seulement-reglages"><h2>Appairer un nouvel appareil</h2>' in vue
    assert "Afficher le QR code" in vue
    assert "Retirer" in vue


def test_bandeau_https_unique_et_micro_desactive_hors_https():
    js = en_francais(lire("app.js"))
    assert "const securise = Boolean(window.isSecureContext);" in js
    assert "bandeau-http" in js
    assert "Connexion locale HTTP" in js
    assert "le micro, l'empreinte et les notifications nécessitent HTTPS" in js
    assert 'mic.classList.add("sans-https")' in js
    assert 'mic.title = "Nécessite HTTPS"' in js


def test_intelligence_sauvegarde_permissions_et_libelles_mobile():
    js = en_francais(lire("app.js"))
    assert "Modèles locaux sur le PC" in js
    assert "htmlCleAPIMobile" in js
    assert '<div class="pc-seulement-reglages"><h2>Changer de PC</h2>' in js
    assert "Actions risquées sur le PC" in js
    assert "Dossier ouvert sur le PC." in js
    assert "Dossier ouvert en lecture." not in js
    assert "lue à voix haute sur cet appareil" in js
    assert "voix locale du PC" not in js
    assert "Compétences apprises depuis Chrome sur ton PC." in js
    assert '<div class="pc-seulement-reglages">${blocApp}</div>' in js


def test_css_place_avant_telephone_android_et_mode_calme_respecte():
    css = lire("app.css")
    idx_tri = css.index("/* Tri et épuration des réglages sur téléphone")
    idx_tel = css.index("/* Réglages > Téléphone Android")
    assert idx_tri < idx_tel
    bloc = css[idx_tri:idx_tel]
    for regle in (".bandeau-http", ".pc-seulement-reglages", ".reglages-pc-avance", ".curseur-sons", "body.moins-animations", "prefers-reduced-motion: reduce"):
        assert regle in bloc
    sw = lire("sw.js")
    assert 'const CACHE = "guilde-v122";' in sw
    html = lire("index.html")
    assert html.count('src="/s/flamou-avatar.svg"') == 2
