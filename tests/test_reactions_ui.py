"""Interface des réactions emoji : pastilles, sélecteur rapide, temps réel SSE, mode calme et cache."""

from pathlib import Path

from aides.francais import en_francais

STATIQUE = Path("guilde/web/statique")


def test_bulle_porte_identifiant_et_zone_reactions():
    js = en_francais((STATIQUE / "app.js").read_text(encoding="utf-8"))
    assert 'data-msg-id="${m.id}"'.replace("\\$", "$") in js
    assert '<div class="msg-reactions" aria-label="Réactions">' in js
    assert "rendrePastillesReactions(m.id, m.reactions)" in js
    assert 'class="reaction-pastille' in js
    assert 'aria-pressed=' in js
    assert 'class="reaction-nb"' in js


def test_selecteur_rapide_et_declencheur_svg():
    js = (STATIQUE / "app.js").read_text(encoding="utf-8")
    ico = (STATIQUE / "icones.js").read_text(encoding="utf-8")
    assert "reagir:" in ico
    assert 'class="reagir-msg"' in js
    assert 'ico("reagir", 16)' in js
    assert 'const REACTIONS_RAPIDES = ["👍", "❤️", "🎉", "✅", "😂", "👀"];' in js
    assert 'id = "reaction-selecteur"' in js
    assert 'data-action="ouvrir-reactions"' in js
    assert 'data-action="reagir"' in js


def test_branchement_sse_et_post_reactions():
    js = (STATIQUE / "app.js").read_text(encoding="utf-8")
    assert 'd.type === "reaction"' in js
    assert "mettreAJourReactions(d.message, d.reactions || [])" in js
    assert "/reactions" in js


def test_css_reactions_au_dessus_telephone_et_mode_calme():
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    pos_reactions = css.index(".msg-reactions {")
    pos_tel = css.index("/* Réglages > Téléphone Android")
    assert pos_reactions < pos_tel
    assert ".reaction-pastille.moi" in css
    assert "tabular-nums" in css
    assert ".reaction-selecteur" in css
    assert "body.moins-animations .reaction-pastille" in css
    assert "prefers-reduced-motion: reduce" in css


def test_cache_sw_incremente():
    sw = (STATIQUE / "sw.js").read_text(encoding="utf-8")
    assert 'const CACHE = "guilde-v119";' in sw
