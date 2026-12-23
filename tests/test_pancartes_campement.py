from pathlib import Path

CSS = (Path(__file__).resolve().parents[1] / "guilde/web/statique/app.css").read_text(encoding="utf-8")
DEBUT = CSS.index("/* Pancartes du campement : la planche suit la largeur du texte")
BLOC = CSS[DEBUT:CSS.index("/* Réglages > Téléphone Android")]


def test_le_bloc_est_au_dessus_des_reglages_telephone():
    assert DEBUT < CSS.index("/* Réglages > Téléphone Android")


def test_la_planche_suit_le_texte_sans_deborder():
    assert "#place-feu .nom-feu" in BLOC and "width: max-content" in BLOC
    assert "#place-feu .nom-feu small { white-space: nowrap; }" in BLOC
    assert "max-width: 220px" in BLOC


def test_aucun_mot_coupe_au_milieu():
    assert "overflow-wrap: normal" in BLOC and "word-break: normal" in BLOC
    assert "anywhere" not in BLOC and "break-all" not in BLOC


def test_pas_de_jointure_qui_barre_le_texte():
    fond = BLOC[BLOC.index("background-image"):]
    fond = fond[:fond.index(";")]
    assert "svg" not in fond
    assert "rgba(114, 72, 47, .05)" in fond
