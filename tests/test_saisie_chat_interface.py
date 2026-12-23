"""Saisie du chat : composeur sobre, pièces visibles avant l'envoi, bouton copier sur chaque message."""
from pathlib import Path

from aides.francais import en_francais

STATIQUE = Path(__file__).resolve().parents[1] / "guilde" / "web" / "statique"
lire = lambda n: (STATIQUE / n).read_text()


def test_composeur_sans_liseré_jaune_et_focus_visible():
    css = lire("app.css")
    bloc = css[css.index("/* Saisie du chat"):css.index("/* Réglages > Téléphone Android")]
    assert ".saisie:focus-within" in bloc and "rgba(255,176,58" not in bloc
    assert ".saisie :focus-visible" in bloc and "min-height: 44px" in bloc


def test_pieces_visibles_avant_envoi():
    js, med = lire("app.js"), lire("medias.js")
    assert "carteAttente" in js and "data-voir" in js and "URL.createObjectURL" in js and "URL.revokeObjectURL" in js
    assert "apercuLocal" in med and "apercuLocal(" in js
    assert '"prête"' not in js


def test_bouton_copier_sur_chaque_message_en_francais():
    js, css = en_francais(lire("app.js")), lire("app.css")
    assert 'data-action="copier"' in js and 'aria-label="Copier le message"' in js and "execCommand" in js and "navigator.clipboard" in js
    assert 'aria-live' in js and "Message copié" in js
    assert ".copier-msg" in css and "@media (hover: none)" in css and "prefers-reduced-motion" in css
