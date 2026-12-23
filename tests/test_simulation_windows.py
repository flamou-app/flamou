"""Simulation Windows complète (systeme.WINDOWS = True, sys.platform = 'win32') pour la Phase 1 Skydive."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from guilde import bac, pc_outils, raccourcis, systeme
from tests.test_outils_pc import _creer_xlsx
from tests.test_skydive_pc import _creer_docx, _creer_pdf


def _activer_windows(monkeypatch):
    monkeypatch.setattr(systeme, "WINDOWS", True)
    monkeypatch.setattr("sys.platform", "win32")


def test_windows_ouvrir_sur_pc_chemins_et_url(tmp_path, monkeypatch):
    _activer_windows(monkeypatch)
    ouverts: list[str] = []
    monkeypatch.setattr(os, "startfile", lambda cible: ouverts.append(cible), raising=False)

    acces = bac.Acces(tout_le_pc=True)

    r_url = pc_outils.ouvrir_sur_pc(acces, "https://exemple.org/video")
    assert r_url["ok"] is True
    assert r_url["type"] == "url"
    assert ouverts[-1] == "https://exemple.org/video"

    docs = tmp_path / "Documents"
    docs.mkdir()
    r_dir = pc_outils.ouvrir_sur_pc(bac.Acces(dossiers=((str(tmp_path), False),)), str(docs))
    assert r_dir["ok"] is True
    assert r_dir["type"] == "dossier"
    assert ouverts[-1] == str(docs.resolve())

    win_path = r"C:\Travail\essai\Documents"
    monkeypatch.setattr(pc_outils, "verifier_chemin_pc", lambda c, a, ecrire=False: Path(c))
    monkeypatch.setattr(Path, "exists", lambda self: True)
    monkeypatch.setattr(Path, "is_dir", lambda self: True)
    r_win = pc_outils.ouvrir_sur_pc(acces, win_path)
    assert r_win["ok"] is True
    assert r_win["cible"] == win_path
    assert ouverts[-1] == win_path


def test_windows_presse_papiers_powershell(monkeypatch):
    _activer_windows(monkeypatch)
    appels = []

    def faux_courir(cmd, **kw):
        appels.append((cmd, kw.get("input")))
        if kw.get("input") is not None:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="Contenu Windows\r\n", stderr="")

    monkeypatch.setattr(systeme, "courir", faux_courir)

    r_lire = pc_outils.pc_presse_papiers("lire")
    assert r_lire["ok"] is True
    assert r_lire["outil"] == "powershell"
    assert r_lire["contenu"] == "Contenu Windows"
    assert appels[-1][0][0] == "powershell.exe"

    r_ecrire = pc_outils.pc_presse_papiers("ecrire", "Ligne 1\nLigne 2")
    assert r_ecrire["ok"] is True
    assert r_ecrire["outil"] == "powershell"
    assert appels[-1][0][0] == "powershell.exe"
    assert appels[-1][1] == "Ligne 1\nLigne 2"


def test_windows_pc_lister_deplacer_et_lire(tmp_path, monkeypatch):
    _activer_windows(monkeypatch)
    monkeypatch.setattr(systeme, "_options", dict)          # le lecteur de documents est un vrai programme : sans l'option de Windows
    acces = bac.Acces(dossiers=((str(tmp_path), True),))

    doc = tmp_path / "contrat.docx"
    _creer_docx(doc)
    pdf = tmp_path / "devis.pdf"
    _creer_pdf(pdf, ["Devis D-90", "Total: 750 EUR"])
    xlsx = tmp_path / "budget.xlsx"
    _creer_xlsx(xlsx)
    csv_f = tmp_path / "ventes.csv"
    csv_f.write_text("Article;Prix\nCle;25\nBoite;75\n", encoding="utf-8")

    liste = pc_outils.pc_lister(acces, str(tmp_path))
    assert liste["nb_fichiers"] == 4

    r_xlsx = pc_outils.pc_lire(acces, str(xlsx))
    assert r_xlsx["type"] == "xlsx" and "Ventes" in r_xlsx["onglets"]
    r_doc = pc_outils.pc_lire(acces, str(doc))
    assert r_doc["type"] == "docx" and "4250 EUR" in r_doc["contenu"]
    r_csv = pc_outils.pc_lire(acces, str(csv_f))
    assert r_csv["totaux"]["Prix"]["somme"] == 100.0

    from guilde import pieces as mod_pieces

    monkeypatch.setattr("shutil.which", lambda _: None)
    monkeypatch.setattr(mod_pieces, "_pypdfium2", lambda: ["python", "-I", "-X", "utf8", "pdf.py", "pkg"])
    monkeypatch.setattr(
        systeme,
        "courir",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout=b"Devis D-90\nTotal: 750 EUR\n", stderr=b""),
    )
    r_pdf_pypdfium = pc_outils.pc_lire(acces, str(pdf))
    assert r_pdf_pypdfium["type"] == "pdf" and "750 EUR" in r_pdf_pypdfium["contenu"]

    monkeypatch.setattr(mod_pieces, "_pypdfium2", lambda: None)
    monkeypatch.setattr("shutil.which", lambda n: r"C:\poppler\bin\pdftotext.exe" if n == "pdftotext" else None)
    monkeypatch.setattr(
        systeme,
        "courir",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout="Devis D-90\nTotal: 750 EUR\n", stderr=""),
    )
    r_pdf = pc_outils.pc_lire(acces, str(pdf))
    assert r_pdf["type"] == "pdf" and "750 EUR" in r_pdf["contenu"]

    monkeypatch.setattr("shutil.which", lambda _: None)
    with pytest.raises(ValueError, match="Poppler"):
        pc_outils.pc_lire(acces, str(pdf))

    archives = tmp_path / "Archives"
    archives.mkdir()
    r_dep = pc_outils.pc_deplacer(acces, str(doc), str(archives))
    assert r_dep["ok"] is True and (archives / "contrat.docx").exists()

    with pytest.raises(ValueError, match="protégé"):
        pc_outils.pc_deplacer(bac.Acces(tout_le_pc=True), r"C:\Windows\notepad.exe", str(tmp_path / "n.exe"))


def test_windows_raccourcis(monkeypatch):
    _activer_windows(monkeypatch)
    r_win_dir = raccourcis.analyser_raccourci(r"liste le dossier C:\Travail\essai\Downloads")
    assert r_win_dir is not None
    assert r_win_dir.outil == "pc_lister"
    assert r_win_dir.arguments["dossier"] == r"C:\Travail\essai\Downloads"

    r_open_win = raccourcis.analyser_raccourci(r"ouvre C:\Travail\essai\Documents")
    assert r_open_win is not None
    assert r_open_win.outil == "ouvrir_sur_pc"
    assert r_open_win.arguments["cible"] == r"C:\Travail\essai\Documents"

    r_dl = raccourcis.analyser_raccourci("ouvre Téléchargements")
    assert r_dl is not None
    assert r_dl.arguments["cible"].endswith("Downloads")
