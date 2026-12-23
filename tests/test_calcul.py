"""Le calcul exact des agents (calcul.py) et les totaux refaits par le programme (tableaux.py)."""

import json

import pytest

from guilde import calcul, tableaux


def un(*c, **k):
    return calcul.calculer(list(c), **k)[-1]["resultat"]


@pytest.mark.parametrize("texte, attendu", [
    ("1240 + 415 + 186", "1841"), ("1 240,50 + 0,1 + 0,2", "1240.8"), ("0.1 + 0.2", "0.3"), ("1250 * 20%", "250"),
    ("3 × 15 ÷ 2", "22.5"), ("2^10", "1024"), ("arrondi(10/3; 2)", "3.33"), ("round(2.5, 0)", "3"), ("somme(1,5; 2; 3)", "6.5"),
    ("moyenne([10; 20; 40])", "23.3333333333333"), ("somme([1, 2, 3])", "6"), ("jours('2026-01-15'; '2026-03-01')", "45"),
    ("date('2026-01-31') + 45", "2026-03-17 (mardi)"), ("date('31/12/2026')", "2026-12-31 (jeudi)"), ("-5 % 3", "-2"), ("racine(2)^2", "2"),
    ("1 240 € + 415 €", "1655"), ("max(3; 7)", "7"), ("somme(1; [2;3])", "6"), ("somme([1,5; 2])", "3.5"), ("(1,5 + 2) * 2", "7"), ("9^999 / 9^999", "1"), ("100 000 000 * 3", "300000000"), ("1000 * (1 + 10%)", "1100"), ("200*(1-5%)", "190"), ("5% + 3%", "0.08"), ("ecart_type(2; 4; 4; 4; 5; 5; 7; 9)", "2.1380899352994"),
])
def test_calculs_exacts(texte, attendu):
    assert un(texte) == attendu


def test_arrondi_donne_avec_le_resultat():
    assert calcul.calculer(["12450.92 / 140"]) == [{"calcul": "12450.92 / 140", "resultat": "88.9351428571429", "arrondi": "88.94"}]
    assert "arrondi" not in calcul.calculer(["10.5 * 2"])[0]


def test_noms_et_colonnes():
    assert un("ht = 1250,50", "tva = ht * 20%", "ht + tva") == "1500.6"
    from decimal import Decimal as D
    cols = {"Prix unitaire": [D("10.5"), D(3)], "Quantité": [D(2), D(4)]}
    assert un("somme([Prix unitaire] * [Quantité])", noms=cols) == "33"
    assert un("somme([prix  UNITAIRE])", noms=cols) == "13.5"
    with pytest.raises(ValueError, match=r"colonne inconnue.*\[Prix unitaire\]"):
        un("somme([Prix])", noms=cols)


@pytest.mark.parametrize("texte, message", [
    ("1/0", "division par zéro"), ("__import__('os').system('ls')", "fonction inconnue"), ("(1).__class__", "non comprise"),
    ("9**9**9", "puissance trop grande"), ("max(1,2)", "ambigu"), ("somme([1,2])", "ambigu"), ("max(1,2) + min(3; 4)", "ambigu"), ("arrondi(somme(1; 2) / 3,2)", "ambigu"), ("100 + 20%", "ambigu"), ("x + 1", "nom inconnu"), ("[i for i in 5]", "illisible|inconnue"),
    ("lambda: 1", "illisible|non comprise"), ("", "rien à calculer"), ("1e999999 * 1e999999", "trop grand|impossible"), ("'a' * 10", "nombre est attendu"),
])
def test_refus_clairs(texte, message):
    with pytest.raises(ValueError, match=message):
        un(texte)


def md(entete, *lignes):
    return "\n".join(["# Budget", "", entete, "|".join(["---"] * (entete.count("|") - 1)).join("||"), *lignes])


def test_total_faux_signale_avec_la_bonne_somme():
    r = tableaux.controler(md("| Poste | Montant |", "| Car | 1 240 € |", "| Repas | 415 € |", "| Musée | 186 € |", "| **Total** | **2 841 €** |"), "s.md")
    assert r["justes"] == 0 and len(r["faux"]) == 1
    assert "2 841 €" in r["faux"][0] and "1\u202f841 €" in r["faux"][0] and "Budget" in r["faux"][0]


JUSTES = {
    "simple": ("| Poste | Montant |", "| Car | 1 240 € |", "| Repas | 415 € |", "| Musée | 186 € |", "| Total | 1 841 € |"),
    "sous-totaux": ("| P | M |", "| a | 10 |", "| b | 20 |", "| Sous-total A | 30 |", "| c | 5 |", "| d | 6 |", "| Sous-total B | 11 |", "| Total | 41 |"),
    "facture ht tva ttc": ("| P | M |", "| a | 100,00 € |", "| b | 50,00 € |", "| Total HT | 150,00 € |", "| TVA 20 % | 30,00 € |", "| Total TTC | 180,00 € |"),
    "remise en positif": ("| P | M |", "| a | 100 € |", "| b | 50 € |", "| Remise | 10 € |", "| Total | 140 € |"),
    "remise négative": ("| P | M |", "| a | 100 € |", "| b | 50 € |", "| Remise | -10 € |", "| Total | 140 € |"),
    "gratuit et vide": ("| P | M |", "| a | 100 € |", "| b | gratuit |", "| c | - |", "| d | 5 € |", "| Total | 105 € |"),
    "taux et moyenne": ("| P | Taux | Note moyenne | M |", "| a | 5 | 12 | 1 |", "| b | 7 | 14 | 2 |", "| Total | 6 | 13 | 3 |"),
    "pourcentages arrondis": ("| P | Répartition |", "| a | 33,3 % |", "| b | 33,3 % |", "| c | 33,3 % |", "| Total | 100,0 % |"),
    "anglais": ("| P | Amount |", "| a | 1,240.50 |", "| b | 415.25 |", "| Total | 1,655.75 |"),
    "milliers à virgule": ("| P | Amount |", "| a | 1,240 |", "| b | 415 |", "| Total | 1,655 |"),
    "fourchette": ("| P | M |", "| a | 10-20 € |", "| b | 30 € |", "| Total | 40-50 € |"),
    "total par personne": ("| P | M |", "| a | 10 € |", "| b | 30 € |", "| Total | 40 € |", "| Total par personne | 4 € |"),
    "quantités": ("| Article | Qté | Prix unitaire | Total |", "| a | 2 | 10,50 € | 21,00 € |", "| b | 3 | 4 € | 12 € |", "| Total | 5 | | 33,00 € |"),
    "totaux par mois": ("| Mois | Ventes |", "| Total janvier | 100 |", "| Total février | 200 |", "| Total mars | 150 |"),
    "acompte": ("| P | M |", "| a | 100 € |", "| b | 100 € |", "| Total | 200 € |", "| Acompte versé | 50 € |", "| Net à payer | 150 € |"),
    "avec imprévus": ("| P | M |", "| a | 100 € |", "| b | 100 € |", "| Total avec 10 % d'imprévus | 220 € |"),
    "dont": ("| P | M |", "| Salariés | 40 |", "| dont cadres | 12 |", "| Externes | 5 |", "| Total | 45 |"),
    "lignes qui résument": ("| P | M |", "| Transport | 500 € |", "| train | 300 € |", "| bus | 200 € |", "| Repas | 80 € |", "| Total | 580 € |"),
    "option": ("| P | M |", "| a | 40 € |", "| b | 12 € |", "| Option vitrage | 50 € |", "| Total | 52 € |"),
    "visiteurs uniques": ("| Page | Visiteurs uniques |", "| a | 100 |", "| b | 80 |", "| Total | 150 |"),
    "ttc sans ligne de tva": ("| P | M |", "| a | 100 € |", "| b | 50 € |", "| Total HT | 150 € |", "| Total TTC | 180 € |"),
    "total sur douze mois": ("| P | M |", "| a | 10 € |", "| b | 20 € |", "| Total (12 mois) | 360 € |"),
    "réponses multiples": ("| Réponse | % |", "| a | 60 % |", "| b | 70 % |", "| Total | 100 % |"),
    "acompte et reste": ("| P | M |", "| a | 100 € |", "| b | 100 € |", "| Sous-total | 200 € |", "| Remise 10 % | -20 € |", "| Total HT | 180 € |",
                         "| TVA 20 % | 36 € |", "| Total TTC | 216 € |", "| Acompte 30 % | 64,80 € |", "| Reste à payer | 151,20 € |"),
    "durées": ("| Étape | Durée |", "| a | 1h30 |", "| b | 2h |", "| Total | 3h30 |"),
}


@pytest.mark.parametrize("nom", JUSTES)
def test_un_tableau_juste_n_est_jamais_signale(nom):
    r = tableaux.controler(md(*JUSTES[nom]), "x.md")
    assert r is None or r["faux"] == [], r


def test_lignes_de_facture_fausses():
    r = tableaux.controler(md("| Article | Quantité | Prix unitaire | Montant |", "| Clé | 3 | 12,50 € | 47,50 € |", "| Vis | 2 | 1 € | 2 € |",
                              "| Total | | | 49,50 € |"), "x.md")
    assert len(r["faux"]) == 1 and "37,50 €" in r["faux"][0] and r["justes"] == 2


def test_lignes_decalees():
    r = tableaux.controler("A;B\nx;1\n;;Total;1\n", "a.csv")
    assert r["decales"] == ["« Total » : 4 cases pour 2 colonnes"] and "lignes_decalees" in tableaux.constat_texte("A;B\nx;1\n;;Total;1\n", "a.csv")
    assert tableaux.controler("| a | b |\n|---|---|\n| x | 1 | |\n", "x.md") is None


def test_csv_et_code_ignore():
    assert tableaux.controler("Poste;Montant\nA;10\nB;20\nTotal;40\n", "b.csv")["faux"]
    assert tableaux.controler("Poste,Montant\nA,10\nB,20\nTotal,30\n", "b.csv") == {"faux": [], "justes": 1}
    assert tableaux.controler("```\n| a | b |\n|---|---|\n| x | 1 |\n| y | 1 |\n| Total | 9 |\n```", "x.md") is None
    assert tableaux.controler("| a | b |\n|---|---|\n| x | 1 |\n| y | 1 |\n| Total | 9 |", "x.py") is None


def test_tableaux_justes_au_hasard():
    """Mille factures justes, écrites de plusieurs façons : aucune fausse alerte. La même avec un total changé est vue."""
    import random
    from decimal import Decimal as D
    r = random.Random(7)
    vues = 0
    for _ in range(1000):
        dec = r.choice([0, 2])
        v = [D(r.randint(1, 900000)).scaleb(-dec) for _ in range(r.randint(2, 9))]
        f = lambda x: r.choice([f"{x:,}".replace(",", " ").replace(".", ","), f"{x}".replace(".", ","), f"{x:,}".replace(",", "\u202f").replace(".", ",") + " €"])
        lignes = [f"| Article {chr(65 + i)} | {f(x)} |" for i, x in enumerate(v)]
        ht, tva = sum(v), (sum(v) * D("0.2")).quantize(D(1).scaleb(-dec))
        fin = r.choice([[("Total", ht)], [("Total HT", ht), ("TVA 20 %", tva), ("Total TTC", ht + tva)]])
        texte = md("| Poste | Montant |", *lignes, *[f"| **{n}** | {f(x)} |" for n, x in fin])
        assert tableaux.controler(texte, "f.md")["faux"] == [], texte
        faux = md("| Poste | Montant |", *lignes, f"| Total | {f(ht + 1000)} |")
        vues += bool(tableaux.controler(faux, "f.md")["faux"]) if tableaux.controler(faux, "f.md") else 0
    assert vues >= 980


def test_un_tableau_enorme_ne_bloque_pas():
    import time
    debut = time.monotonic()
    lignes = [f"x{i};{i % 7}" for i in range(15000)]
    assert tableaux.controler("A;B\n" + "\n".join(lignes) + f"\nTotal;{sum(i % 7 for i in range(15000))}\n", "a.csv")["justes"] == 1
    assert tableaux.controler("A;B\n" + "\n".join(lignes) + "\nTotal;12\n", "a.csv") is None
    tableaux.controler("A;B\n" + "\n".join(f"Total {'x' * (i % 5)};{i}" for i in range(5000)), "a.csv")
    assert calcul.calculer(["9^999"])[0]["resultat"].startswith("1.9")
    assert time.monotonic() - debut < 15
