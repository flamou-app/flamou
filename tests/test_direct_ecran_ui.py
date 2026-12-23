"""Interface #/direct : flux écran du PC, repli JPEG, sélecteur de source, erreur et mode calme."""
from pathlib import Path

from aides.francais import en_francais

STATIQUE = Path(__file__).resolve().parent.parent / "guilde" / "web" / "statique"


def test_direct_ecran_branchement_flux_et_repli_jpeg():
    js = (STATIQUE / "app.js").read_text(encoding="utf-8")
    assert "/api/direct/ecran/flux?largeur=" in js
    assert "Number(ecranInfo.fps_conseille) > 0" in js
    assert "Math.min(15, Math.max(0.5, Number(ecranInfo.fps_conseille)))" in js
    assert '(ecranInfo.mode === "pipewire" ? 10 : 1)' in js
    assert "window.innerWidth <= 799 ? 900 : 1200" in js
    assert "Math.max(220, Math.round(1000 / Math.min(fpsEcran, 5)))" in js
    assert "setTimeout(suivante, delaiImage)" in js
    assert "&fps=${fpsEcran}&" in js
    assert "/api/direct/ecran/image?largeur=" in js
    assert "● écran du PC en direct" in js
    assert "images toutes les 1,5 s" in js
    assert 'mode === "flux" && essais >= 2' in js


def test_direct_ecran_selecteur_sources_et_routes():
    js = (STATIQUE / "app.js").read_text(encoding="utf-8")
    assert 'class="direct-sources"' in js
    assert "#/direct/ecran" in js
    assert "Écran du PC" in js
    assert "modeSource" in js
    assert "d.ecran" in js


def test_direct_ecran_erreur_reessayer_et_coupure_flux():
    js = (STATIQUE / "app.js").read_text(encoding="utf-8")
    assert 'id="ecran-erreur-bloc"' in js
    assert 'id="ecran-reessayer"' in js
    assert "Réessayer" in js
    assert "couperFlux" in js
    assert 'window.addEventListener("hashchange", couperFlux' in js
    assert 'id="ecran-plein"' in js


def test_direct_ecran_css_responsive_et_mode_calme():
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    assert ".direct-sources" in css
    assert ".direct-source.actif" in css
    assert ".direct-scene" in css
    assert ".direct-erreur" in css
    assert "body.moins-animations .direct-source" in css
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert css.index(".direct-sources") < css.index("/* Réglages > Téléphone Android")


def test_direct_ecran_entete_et_cache_sw():
    html = (STATIQUE / "index.html").read_text(encoding="utf-8")
    assert 'title="Écran en direct (PC et Chrome)"' in html
    assert html.count('src="/s/flamou-avatar.svg"') == 2
    sw = (STATIQUE / "sw.js").read_text(encoding="utf-8")
    assert 'const CACHE = "guilde-v116";' in sw


def test_direct_ecran_pc_uniquement_a_la_demande():
    js = en_francais((STATIQUE / "app.js").read_text(encoding="utf-8"))
    assert "let directEcranActif = false;" in js
    assert 'if (modeSource === "ecran") return;   // jamais de démarrage automatique' in js
    assert 'if (modeSource === "ecran" && !directEcranActif) { img.src = ""; return; }' in js
    assert 'id="ecran-pret"' in js and "Écran du PC en pause" in js
    assert 'id="ecran-lancer"' in js and "Voir ce que fait l'agent" in js
    assert "La capture ne démarre que lorsque tu l'actives" in js
    assert 'id="ecran-arreter"' in js and "<span>Arrêter</span>" in js


def test_direct_ecran_coupure_quand_masque_ou_quitte():
    js = (STATIQUE / "app.js").read_text(encoding="utf-8")
    assert "if (document.hidden) arreter();" in js
    assert 'document.addEventListener("visibilitychange", surVisibilite);' in js
    assert 'window.addEventListener("pagehide", arreter);' in js
    assert 'window.addEventListener("beforeunload", arreter);' in js
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    assert ".direct-pret" in css and ".direct-arreter" in css
    assert "body.moins-animations .direct-arreter" in css
    assert css.index(".direct-pret") < css.index("/* Réglages > Téléphone Android")
