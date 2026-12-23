"""Tests unitaires de la Phase 1 Skydive : pc_lister, pc_deplacer, .docx/.pdf dans pc_lire,
pc_presse_papiers et routeur de raccourcis instantanés sans appel LLM."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

import pytest

from conftest import chez
from guilde import bac, pc_outils, raccourcis, systeme
from guilde.app import initialiser, ouvrir
from guilde.config import Config
from guilde.fiches import modeles


def _creer_docx(chemin: Path) -> None:
    """Crée un vrai fichier .docx minimal valide en stdlib (paragraphes + tableau)."""
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body>'
        '<w:p><w:r><w:t>Rapport trimestriel</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>Total validé : 4250 EUR</w:t></w:r></w:p>'
        '<w:tbl>'
        '<w:tr>'
        '<w:tc><w:p><w:r><w:t>Poste</w:t></w:r></w:p></w:tc>'
        '<w:tc><w:p><w:r><w:t>Montant</w:t></w:r></w:p></w:tc>'
        '</w:tr>'
        '<w:tr>'
        '<w:tc><w:p><w:r><w:t>Serveur</w:t></w:r></w:p></w:tc>'
        '<w:tc><w:p><w:r><w:t>1200</w:t></w:r></w:p></w:tc>'
        '</w:tr>'
        '</w:tbl>'
        '</w:body></w:document>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("word/document.xml", doc_xml)


def _creer_pdf(chemin: Path, lignes: list[str]) -> None:
    """Crée un vrai fichier PDF 1.4 minimal lisible par pdftotext (sans dépendance externe)."""
    def _esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    ops = ["BT", "/F1 12 Tf", "72 720 Td"]
    for i, ligne in enumerate(lignes):
        if i > 0:
            ops.append("0 -18 Td")
        ops.append(f"({_esc(ligne)}) Tj")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")

    objets = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        b"4 0 obj\n<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objets:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    chemin.write_bytes(bytes(out))


def test_pc_lister_tris_et_motif(tmp_path):
    (tmp_path / "sous_b").mkdir()
    (tmp_path / "sous_a").mkdir()
    f1 = tmp_path / "facture_01.pdf"
    f2 = tmp_path / "note.txt"
    f3 = tmp_path / "gros.bin"
    f1.write_bytes(b"x" * 200)
    f2.write_bytes(b"y" * 20)
    f3.write_bytes(b"z" * 2500)
    maintenant_ts = time.time()
    os.utime(f1, (maintenant_ts - 300, maintenant_ts - 300))
    os.utime(f2, (maintenant_ts - 10, maintenant_ts - 10))
    os.utime(f3, (maintenant_ts - 120, maintenant_ts - 120))

    acces = bac.Acces(dossiers=((str(tmp_path), False),))

    r_nom = pc_outils.pc_lister(acces, str(tmp_path), tri="nom")
    noms = [e["nom"] for e in r_nom["entrees"]]
    assert noms == ["sous_a", "sous_b", "facture_01.pdf", "gros.bin", "note.txt"]
    assert r_nom["nb_dossiers"] == 2
    assert r_nom["nb_fichiers"] == 3
    assert r_nom["entrees"][3]["taille_lisible"] == "2.4 Ko"
    assert r_nom["entrees"][2]["extension"] == ".pdf"

    r_taille = pc_outils.pc_lister(acces, str(tmp_path), tri="taille")
    fichiers_taille = [e["nom"] for e in r_taille["entrees"] if e["type"] == "fichier"]
    assert fichiers_taille == ["gros.bin", "facture_01.pdf", "note.txt"]

    r_date = pc_outils.pc_lister(acces, str(tmp_path), tri="date")
    fichiers_date = [e["nom"] for e in r_date["entrees"] if e["type"] == "fichier"]
    assert fichiers_date == ["note.txt", "gros.bin", "facture_01.pdf"]

    r_motif = pc_outils.pc_lister(acces, str(tmp_path), motif="*.pdf")
    assert [e["nom"] for e in r_motif["entrees"]] == ["facture_01.pdf"]


def test_pc_deplacer_fichier_dossier_renommage_et_gardes(tmp_path):
    racine = tmp_path / "espace"
    racine.mkdir()
    acces = bac.Acces(dossiers=((str(racine), True),))

    f = racine / "facture.txt"
    f.write_text("contenu facture", encoding="utf-8")

    r1 = pc_outils.pc_deplacer(acces, str(f), str(racine / "facture_2026.txt"))
    assert r1["ok"] is True
    assert r1["renomme"] is True
    assert not f.exists()
    assert (racine / "facture_2026.txt").read_text(encoding="utf-8") == "contenu facture"

    archive = racine / "Archives"
    archive.mkdir()
    r2 = pc_outils.pc_deplacer(acces, str(racine / "facture_2026.txt"), str(archive))
    assert r2["destination"] == str(archive / "facture_2026.txt")
    assert (archive / "facture_2026.txt").exists()

    r2b = pc_outils.pc_deplacer(acces, str(archive / "facture_2026.txt"), str(racine / "NouveauDossier"))
    assert r2b["destination"] == str(racine / "NouveauDossier" / "facture_2026.txt")
    assert (racine / "NouveauDossier" / "facture_2026.txt").exists()
    r3 = pc_outils.pc_deplacer(acces, str(racine / "NouveauDossier" / "facture_2026.txt"), str(racine / "2026" / "Compta" / "f1.txt"))
    assert (racine / "2026" / "Compta" / "f1.txt").exists()
    assert r3["renomme"] is False

    d_src = racine / "a_ranger"
    d_src.mkdir()
    (d_src / "memo.md").write_text("ok", encoding="utf-8")
    r4 = pc_outils.pc_deplacer(acces, str(d_src), str(racine / "range"))
    assert r4["type"] == "dossier"
    assert (racine / "range" / "memo.md").exists()

    a = racine / "a.txt"
    b = racine / "b.txt"
    a.write_text("nouveau", encoding="utf-8")
    b.write_text("ancien", encoding="utf-8")
    with pytest.raises(FileExistsError):
        pc_outils.pc_deplacer(acces, str(a), str(b), ecraser=False)
    r5 = pc_outils.pc_deplacer(acces, str(a), str(b), ecraser=True)
    assert r5["ok"] is True
    assert b.read_text(encoding="utf-8") == "nouveau"

    acces_ro = bac.Acces(dossiers=((str(racine), False),))
    with pytest.raises(ValueError, match="lecture seule"):
        pc_outils.pc_deplacer(acces_ro, str(b), str(racine / "c.txt"))


def test_pc_deplacer_refuse_chemins_proteges_et_donnees(tmp_path):
    acces_total = bac.Acces(tout_le_pc=True)
    if not systeme.WINDOWS:
        with pytest.raises(ValueError, match="protégé"):
            pc_outils.pc_deplacer(acces_total, "/etc/hosts", str(tmp_path / "hosts"))
    with pytest.raises(ValueError, match="protégé"):
        pc_outils.pc_deplacer(acces_total, str(tmp_path / "x"), r"C:\Windows\System32\x")

    projet = tmp_path / "mon_flamou"
    (projet / "guilde").mkdir(parents=True)
    donnees = projet / "donnees"
    donnees.mkdir()
    (donnees / "guilde.sqlite").write_bytes(b"sqlite")
    with pytest.raises(ValueError, match="donnees"):
        pc_outils.pc_deplacer(acces_total, str(donnees / "guilde.sqlite"), str(tmp_path / "copie.sqlite"))


def test_pc_lire_docx(tmp_path):
    doc = tmp_path / "rapport.docx"
    _creer_docx(doc)
    acces = bac.Acces(dossiers=((str(tmp_path), False),))
    r = pc_outils.pc_lire(acces, str(doc))
    assert r["type"] == "docx"
    assert "Rapport trimestriel" in r["contenu"]
    assert "4250 EUR" in r["contenu"]
    assert "Serveur | 1200" in r["contenu"]


def test_pc_lire_pdf_reel_et_absent(tmp_path, monkeypatch):
    from guilde import pieces as mod_pieces

    pdf = tmp_path / "facture.pdf"
    _creer_pdf(pdf, ["Facture F-2026-09", "Montant total: 1840 EUR"])
    acces = bac.Acces(dossiers=((str(tmp_path), False),))

    if mod_pieces._pypdfium2() is not None:
        monkeypatch.setattr("shutil.which", lambda _: None)
        r = pc_outils.pc_lire(acces, str(pdf))
        assert r["type"] == "pdf"
        assert "Facture F-2026-09" in r["contenu"]
        assert "1840 EUR" in r["contenu"]
    elif shutil.which("pdftotext") is not None:
        r = pc_outils.pc_lire(acces, str(pdf))
        assert r["type"] == "pdf"
        assert "Facture F-2026-09" in r["contenu"]
        assert "1840 EUR" in r["contenu"]
        if shutil.which("pdfinfo") is not None:
            assert r.get("nb_pages") == 1

    monkeypatch.setattr(mod_pieces, "_pypdfium2", lambda: None)
    monkeypatch.setattr("shutil.which", lambda _: None)
    with pytest.raises(ValueError, match="ni pypdfium2 ni pdftotext"):
        pc_outils.pc_lire(acces, str(pdf))


def test_pc_presse_papiers_linux_simule_et_absent(monkeypatch):
    monkeypatch.setattr(systeme, "WINDOWS", False)
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")

    appels = []
    def faux_which(nom):
        return f"/usr/bin/{nom}" if nom in ("wl-paste", "wl-copy") else None

    def faux_courir(cmd, **kw):
        appels.append((cmd, kw.get("input")))
        if "wl-paste" in cmd[0]:
            return subprocess.CompletedProcess(cmd, 0, stdout="Bonjour presse-papiers", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr("shutil.which", faux_which)
    monkeypatch.setattr(systeme, "courir", faux_courir)

    r_lire = pc_outils.pc_presse_papiers("lire")
    assert r_lire["ok"] is True
    assert r_lire["outil"] == "wl-clipboard"
    assert r_lire["contenu"] == "Bonjour presse-papiers"

    r_ecrire = pc_outils.pc_presse_papiers("ecrire", "Texte copié")
    assert r_ecrire["ok"] is True
    assert appels[-1][1] == "Texte copié"

    monkeypatch.setattr("shutil.which", lambda _: None)
    monkeypatch.setattr(pc_outils, "_presse_papiers_tkinter", lambda ecrire, texte="": None)
    r_absent = pc_outils.pc_presse_papiers("lire")
    assert r_absent["ok"] is False
    assert r_absent["disponible"] is False
    assert "wl-clipboard" in r_absent["info"]


def test_raccourcis_positifs_et_complexes():
    r1 = raccourcis.analyser_raccourci("ouvre youtube")
    assert r1 is not None and r1.outil == "ouvrir_sur_pc" and r1.arguments["cible"] == "https://www.youtube.com"

    r2 = raccourcis.analyser_raccourci("ouvre https://exemple.org/page")
    assert r2 is not None and r2.outil == "ouvrir_sur_pc" and r2.arguments["cible"] == "https://exemple.org/page"

    r3 = raccourcis.analyser_raccourci("liste le dossier /tmp/demo")
    assert r3 is not None and r3.outil == "pc_lister" and r3.arguments["dossier"] == "/tmp/demo"

    chemin_long = "/tmp/" + "/".join(f"dossier_{i:02d}" for i in range(18)) + "/analyse/docs"
    assert len(f"liste le dossier {chemin_long}") > raccourcis.MAX_LONGUEUR
    r_long = raccourcis.analyser_raccourci(f"liste le dossier {chemin_long}")
    assert r_long is not None and r_long.outil == "pc_lister" and r_long.arguments["dossier"] == chemin_long

    r_ouvrir_long = raccourcis.analyser_raccourci(f"ouvre {chemin_long}")
    assert r_ouvrir_long is not None and r_ouvrir_long.outil == "ouvrir_sur_pc" and r_ouvrir_long.arguments["cible"] == chemin_long

    r4 = raccourcis.analyser_raccourci("lis le presse-papiers")
    assert r4 is not None and r4.outil == "pc_presse_papiers" and r4.arguments == {"action": "lire"}

    r5 = raccourcis.analyser_raccourci("lance la tâche matin", routines_disponibles={"matin"})
    assert r5 is not None and r5.genre == "routine" and r5.outil == "matin"

    assert raccourcis.analyser_raccourci("lance la tâche inexistante", routines_disponibles={"matin"}) is None

    complexes = [
        "liste le dossier /tmp/demo et trie les factures",
        "ouvre youtube puis cherche une vidéo de guitare",
        "lis le presse-papiers et résume-le",
        "peux-tu expliquer ce qu'il y a dans Documents ?",
        "range les fichiers de Téléchargements dans des sous-dossiers",
        "ouvre le dossier Bureau ; supprime les anciens fichiers",
    ]
    for phrase in complexes:
        assert raccourcis.analyser_raccourci(phrase, routines_disponibles={"matin"}) is None, phrase


def test_moteur_raccourci_sans_appel_llm(tmp_path, tmp_path_factory, monkeypatch):
    chez(monkeypatch, tmp_path_factory.mktemp("maison"))          # sous Windows, le dossier temporaire est dans AppData : fermé aux agents
    """Vérifie que Moteur.traiter_message exécute un raccourci instantané en 0 appel LLM."""
    class LLMInterdit:
        def discuter(self, *a, **kw):
            raise AssertionError("Le LLM ne doit pas être appelé pour un raccourci instantané")
        def fermer(self):
            pass

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "alpha.txt").write_text("bonjour", encoding="utf-8")

    from guilde import permissions
    g = ouvrir(Config(donnees=tmp_path / "donnees", url_llm="http://127.0.0.1:9"), llm=LLMInterdit())
    try:
        initialiser(g, "majordome")
        agent_id = "majordome"
        permissions.regler(g, agent_id, "famille", "systeme", True)
        g.reglages.regler_bac(agent_id, "ouvrir", {"chemin": str(docs), "ecrire": True})
        evts = []
        g.moteur.sur_outil = lambda ag, fil, info: evts.append(info)

        t0 = time.perf_counter()
        res = g.moteur.traiter_message(agent_id, f"liste le dossier {docs}", ref="r1")
        duree_ms = (time.perf_counter() - t0) * 1000

        assert "alpha.txt" in res.texte
        assert res.appels == 1
        assert duree_ms < 2000        # sans modèle : de l'ordre de 100 ms ; la marge couvre une machine chargée ou une VM
        assert any(e["nom"] == "pc_lister" and e["etat"] == "fin" for e in evts)
    finally:
        g.fermer()
