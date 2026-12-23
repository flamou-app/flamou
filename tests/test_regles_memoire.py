"""Règles reprises de Hermes et Prime Agent : leçons saines, compactage cumulatif, preuve de lecture."""
from guilde.contexte import CONSIGNE_COMPACTAGE, REGLES_GUILDE
from guilde import outils


def test_regles_contre_les_mauvaises_lecons():
    assert "ne marche pas" in REGLES_GUILDE
    assert "erreur passagère" in REGLES_GUILDE
    noter = next(d for d in outils.DEFINITIONS if d["function"]["name"] == "noter_souvenir")
    assert "ne marche pas" in noter["function"]["description"]


def test_regle_de_preuve():
    assert "tout lu" in REGLES_GUILDE and "ce qui reste à voir" in REGLES_GUILDE


def test_compactage_cumulatif():
    texte = CONSIGNE_COMPACTAGE.format(mots=350)
    assert "<resume>" in texte and "sans rien perdre" in texte
    assert "cartes en attente de l'utilisateur" in texte
