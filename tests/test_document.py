"""Les documents fabriqués (document.py), relus par le lecteur à part (bureautique.py, pdf.py)."""

import re
import shutil
import subprocess
import zipfile

import pytest

from guilde import document, pc_outils, pieces

MD = """# Devis n° 12

Bonjour **Madame Émile**, voici le *détail* de `l'offre` ; voir [le site](https://exemple.org).

## Prestations

| Poste | Qté | Prix unitaire | Montant |
|---|---|---|---|
| Pose & dépose | 2 | 100,50 € | 201,00 € |
| Vis \\| écrous | 10 | 1,25 € | 12,50 € |
| **Total HT** | | | **213,50 €** |

1. Accord écrit
2. Acompte de 30 %
   - par virement
   - ou chèque

1. Autre liste

> Valable 30 jours.

```
code < 3
```
"""


def lire(p, **k):
    return pc_outils.lire(p, **k)


def test_docx(tmp_path):
    octets, infos = document.creer("docx", MD)
    (tmp_path / "d.docx").write_bytes(octets)
    r = lire(tmp_path / "d.docx")
    for attendu in ("# Devis n° 12", "## Prestations", "Bonjour Madame Émile, voici le détail de l'offre ; voir le site (https://exemple.org).",
                    "Vis | écrous", "Total HT |  |  | 213,50 €", "- par virement", "code < 3"):
        assert attendu in r["contenu"]
    assert infos["_faux"] == [] and infos["_justes"] == 3


def test_xlsx_vrais_nombres_et_formule(tmp_path):
    octets, _ = document.creer("xlsx", MD)
    p = tmp_path / "d.xlsx"
    p.write_bytes(octets)
    r = lire(p)
    assert r["onglets"] == ["Prestations"] and "Total HT |  |  | 213.5" in r["contenu"]
    assert r["totaux"]["Montant"]["somme"] == 213.5
    x = zipfile.ZipFile(p).read("xl/worksheets/sheet1.xml").decode()
    assert "<f>SUM(D2:D3)</f><v>213.50</v>" in x


def test_xlsx_n_execute_pas_un_texte_et_garde_les_codes(tmp_path):
    csv = 'Nom;Code;Tel;Date;Taux;Total\n=HYPERLINK("http://x");01000;+33612345678;2026-01-31;5,5 %;=SOMME(B2:B3)\n=CMD();1,240;0612345678;31/12/2026;20 %;3\n'
    octets, infos = document.creer("xlsx", csv, csv=True)
    p = tmp_path / "d.xlsx"
    p.write_bytes(octets)
    x = zipfile.ZipFile(p).read("xl/worksheets/sheet1.xml").decode()
    assert re.findall(r"<f>(.*?)</f>", x) == ["SUM(B2:B3)"]
    r = lire(p)["contenu"]
    assert "| 01000 | +33612345678 | 2026-01-31 | 0.055 |" in r and "1,240" in infos["laisses_en_texte"]


def test_total_faux_garde_le_texte_et_le_dit():
    octets, infos = document.creer("xlsx", "| a | Montant |\n|---|---|\n| x | 10 |\n| y | 20 |\n| Total | 40 |")
    assert len(infos["_faux"]) == 1
    assert b"<f>" not in zipfile.ZipFile(__import__("io").BytesIO(octets)).read("xl/worksheets/sheet1.xml")


def test_pdf(tmp_path):
    long = MD + "\n\n" + "\n\n".join(f"Paragraphe {i} " + "mot " * 90 for i in range(30)) + "\n\n| a | b |\n|---|---|\n" + "\n".join(f"| {i} | {'x' * 200} |" for i in range(60))
    octets, infos = document.creer("pdf", long + "\n\n5 → 6 et 漢")
    p = tmp_path / "d.pdf"
    p.write_bytes(octets)
    assert infos["caracteres_remplaces"].startswith("漢")
    if pieces._pypdfium2() is None and not shutil.which("pdftotext"):
        pytest.skip("aucun lecteur de PDF")
    r = lire(p, limite_lignes=1000, caracteres=200_000)
    assert r["nb_pages"] > 4 and "Madame Émile" in r["contenu"] and "213,50 €" in r["contenu"] and "5 -> 6" in r["contenu"]
    if shutil.which("pdfinfo"):
        assert subprocess.run(["pdfinfo", str(p)], capture_output=True, text=True).stderr == ""


def test_refus_utiles():
    with pytest.raises(ValueError, match="aucun tableau"):
        document.creer("xlsx", "du texte")
    with pytest.raises(ValueError, match="docx, xlsx ou pdf"):
        document.creer("odt", "x")
    with pytest.raises(ValueError, match=".docx"):
        document.creer("pdf", "Привет, как дела сегодня")
    with pytest.raises(ValueError, match="contenu vide"):
        document.creer("docx", " ")


def test_document_piege(tmp_path):
    for nom, contenu in (("b.docx", '<!DOCTYPE x [<!ENTITY a "b">]><x/>'), ("a.xlsx", "<x/>")):
        with zipfile.ZipFile(tmp_path / nom, "w") as z:
            z.writestr("word/document.xml", contenu)
        with pytest.raises(ValueError):
            lire(tmp_path / nom)
    (tmp_path / "faux.docx").write_text("pas un zip")
    with pytest.raises(ValueError, match="abîmé"):
        lire(tmp_path / "faux.docx")


@pytest.mark.parametrize("texte", ["|" * 100_000, "_a" * 40_000, "[a](" * 30_000, "**a" * 30_000, "mot" * 30_000])
def test_un_texte_piege_ne_bloque_pas(texte):
    import time
    debut = time.monotonic()
    for genre in ("docx", "pdf"):
        document.creer(genre, texte)
    assert time.monotonic() - debut < 15
