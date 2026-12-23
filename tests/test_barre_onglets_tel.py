"""Barre d'onglets du téléphone : l'onglet actif est une vraie capsule ambre, sans ruban, et le mode calme est respecté."""
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "guilde/web/statique/app.css").read_text(encoding="utf-8")
BLOC = CSS[CSS.index("barre d'onglets ancrée bord à bord"):CSS.index("/* Téléphone : un peu d'air en haut du titre")]


def test_plus_de_ruban_au_dessus_de_l_onglet_actif():
    assert "#menu a.actif::before" not in CSS


def test_onglet_actif_dans_une_capsule_ambre():
    actif = BLOC[BLOC.index('#menu a.actif, #menu a[aria-current="page"] {'):]
    actif = actif[:actif.index("}")]
    assert "linear-gradient" in actif and "border: 1px solid" in actif and "inset 0 1px 0" in actif and "font-weight: 600" in actif


def test_barre_en_verre_confortable_et_badge_masque_si_vide():
    assert "backdrop-filter: blur(" in BLOC and "env(safe-area-inset-bottom)" in BLOC
    assert "min-height: 54px" in BLOC and "#menu .badge:empty { display: none; }" in BLOC


def test_mode_calme_respecte():
    assert "body.moins-animations #menu a" in BLOC and "prefers-reduced-motion: reduce" in BLOC
    assert CSS.index("barre d'onglets ancrée bord à bord") < CSS.index("/* Réglages > Téléphone Android")
