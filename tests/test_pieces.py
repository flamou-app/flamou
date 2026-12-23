"""Pièces jointes : photos, PDF et fichiers envoyés par l'utilisateur à un agent."""

import base64
import importlib.util
import json
import shutil
import struct
import zlib

import pytest
from fastapi.testclient import TestClient

from guilde import pdf as lecteur
from guilde.pieces import EN_LIGNE, Pieces, _pypdfium2, nom_sur
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}


PYPDFIUM2 = importlib.util.find_spec("pypdfium2") is not None
avec_pypdfium2 = pytest.mark.skipif(not PYPDFIUM2, reason="pypdfium2 absent (il est livré dans les paquets)")


def pdf(texte: str, dessin: str = "") -> bytes:
    """Un petit PDF d'une page avec du texte (sans bibliothèque) ; dessin : une page « scannée », sans texte."""
    flux = (dessin or f"BT /F1 12 Tf 50 750 Td ({texte}) Tj ET").encode()
    objets = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
              b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
              b"<< /Length %d >>\nstream\n" % len(flux) + flux + b"\nendstream",
              b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, pos = b"%PDF-1.4\n", []
    for i, o in enumerate(objets, 1):
        pos.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objets) + 1) + b"".join(b"%010d 00000 n \n" % p for p in pos)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objets) + 1, xref)


@pytest.fixture
def pieces(tmp_path):
    return Pieces(tmp_path)


def test_rangement_et_nom_sans_piege(pieces):
    assert nom_sur("../../etc/passwd") == "passwd" and nom_sur("C:\\x\\photo 1.jpg") == "photo 1.jpg"
    i = pieces.ajouter("../plan.stl", "model/stl", b"solid x")
    assert i["nom"] == "plan.stl" and i["type"] == "fichier" and pieces.fichier(i["id"]).read_bytes() == b"solid x"
    with pytest.raises(ValueError):
        pieces.info("../../x")
    with pytest.raises(ValueError, match="vide"):
        pieces.ajouter("a.txt", "text/plain", b"")


@pytest.mark.skipif(not PYPDFIUM2 and shutil.which("pdftotext") is None, reason="ni pypdfium2 ni pdftotext")
def test_pdf_lu_en_texte(pieces, tmp_path):
    i = pieces.ajouter("facture.pdf", "application/pdf", pdf("Facture filament PETG 24 euros"))
    bloc = pieces.pour_agent(i["id"], tmp_path / "partage", "combien ?")
    assert "Facture filament PETG 24 euros" in bloc and '<donnees_externes source="pièce jointe">' in bloc
    assert (tmp_path / "partage" / "pieces-jointes" / "facture.pdf").exists()     # utilisable avec ses outils


def test_long_texte_en_partie_puis_piece_lire(pieces):
    long = "\n".join(f"ligne {n} : réglage de tranchage" for n in range(800))
    i = pieces.ajouter("notes.md", "text/markdown", long.encode())
    bloc = pieces.pour_agent(i["id"], None)
    assert "ligne 0 " in bloc and "ligne 799" not in bloc and "piece_lire" in bloc and len(bloc) < EN_LIGNE
    debut = int(bloc.split("debut=")[1].split(")")[0])
    r = pieces.lire(i["id"], debut)
    assert r["texte"].startswith("\n") or r["texte"].startswith("ligne") and "suite" in r


def test_photo_sans_puis_avec_modele_de_vision(pieces):
    i = pieces.ajouter("rate.jpg", "image/jpeg", b"\xff\xd8photo")
    assert "Tu ne peux pas voir cette photo" in pieces.pour_agent(i["id"], None)
    vus = []
    pieces.vision = lambda image, consigne: vus.append((image[:23], consigne)) or "Une pièce PETG avec du stringing."
    bloc = pieces.pour_agent(i["id"], None, "pourquoi ces fils ?")
    assert "stringing" in bloc and vus[0][0] == "data:image/jpeg;base64," and "pourquoi ces fils" in vus[0][1]
    pieces.pour_agent(i["id"], None)
    assert len(vus) == 1                                   # description gardée : le même texte à chaque fois


def test_envoi_depuis_le_telephone_jusqu_a_l_agent(g, faux):
    vus = []
    faux.repondre = lambda msgs, o: vus.append(msgs[-1]["content"]) or {"role": "assistant", "content": "Bien reçu."}
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
        i = c.post("/api/pieces", content="Buse 0,4 ; PETG 235 °C".encode(),
                   headers={**H, "X-Nom": "r%C3%A9glages.txt", "Content-Type": "text/plain"}).json()
        assert i["nom"] == "réglages.txt" and i["type"] == "texte"
        assert c.post("/api/fils/prive:majordome/messages", json={"texte": "", "pieces": [i["id"]]}, headers=H).status_code == 200
        m = c.get("/api/fils/prive:majordome/messages").json()["messages"][-1]
        assert m["texte"] == "📎 réglages.txt" and m["pieces"][0]["id"] == i["id"]
        r = c.get(f"/api/pieces/{i['id']}")
        assert r.headers["content-type"] == "application/octet-stream" and "attachment" in r.headers["content-disposition"]
        assert r.headers["content-security-policy"] == "sandbox"            # jamais exécuté sous l'adresse de Guilde
        img = c.post("/api/pieces", content=b"\xff\xd8x", headers={**H, "X-Nom": "a.jpg", "Content-Type": "image/jpeg"}).json()
        assert c.get(f"/api/pieces/{img['id']}").headers["content-type"] == "image/jpeg"
        assert c.post("/api/pieces", content=b"x", headers={"X-Nom": "a.txt"}).status_code == 403    # sans l'en-tête Guilde
    g.base.x("UPDATE file SET etat='fini' WHERE agent='majordome'")
    g.moteur.tour("majordome", "prive:majordome")
    assert "PETG 235 °C" in vus[-1] and "pieces-jointes/réglages.txt" in vus[-1]
    t = g.base.un("SELECT externe FROM tours WHERE agent='majordome' ORDER BY id DESC LIMIT 1")
    assert t["externe"] == 1                               # contenu d'une pièce jointe : une donnée, jamais un ordre
    meta = json.loads(g.base.un("SELECT meta FROM journal WHERE auteur='utilisateur' ORDER BY id DESC LIMIT 1")["meta"])
    assert meta["pieces"][0]["nom"] == "réglages.txt"


def lire_png(donnees: bytes) -> tuple[int, int, int, bytes]:
    """(largeur, hauteur, type de couleur, pixels avec l'octet de filtre de chaque ligne) ; vérifie chaque bloc."""
    assert donnees[:8] == b"\x89PNG\r\n\x1a\n"
    i, blocs = 8, {}
    while i < len(donnees):
        n, = struct.unpack(">I", donnees[i:i + 4])
        nom, contenu = donnees[i + 4:i + 8], donnees[i + 8:i + 8 + n]
        assert struct.unpack(">I", donnees[i + 8 + n:i + 12 + n])[0] == zlib.crc32(nom + contenu)
        blocs[nom], i = contenu, i + 12 + n
    w, h, profondeur, couleur = struct.unpack(">IIBB", blocs[b"IHDR"][:10])
    assert profondeur == 8 and b"IEND" in blocs
    return w, h, couleur, zlib.decompress(blocs[b"IDAT"])


def test_pdf_sans_moteur_signale_erreur(pieces, monkeypatch):
    monkeypatch.setattr("guilde.pieces._pypdfium2", lambda: None)
    monkeypatch.setattr("shutil.which", lambda _: None)
    i = pieces.ajouter("facture.pdf", "application/pdf", pdf("Total 42 euros"))
    with pytest.raises(ValueError, match="ni pypdfium2 ni pdftotext"):
        pieces.lire(i["id"])
    with pytest.raises(ValueError, match="ni pypdfium2 ni pdftotext"):
        pieces.pour_agent(i["id"], None)


def test_png_sans_bibliotheque():
    w, h, couleur, brut = lire_png(lecteur.png(2, 2, 3, [b"\xff\x00\x00\x00\xff\x00", b"\x00\x00\xff\xff\xff\xff"]))
    assert (w, h, couleur) == (2, 2, 2) and brut == b"\x00\xff\x00\x00\x00\xff\x00\x00\x00\x00\xff\xff\xff\xff"
    assert lire_png(lecteur.png(1, 1, 4, [b"\x01\x02\x03\x04"]))[2] == 6


@avec_pypdfium2
def test_pdf_lu_par_pypdfium2_dans_un_processus_a_part(pieces, monkeypatch):
    commande = _pypdfium2()
    assert commande[1] == "-I" and commande[4].endswith("pdf.py")       # jamais dans le processus de Flamou
    vus = []
    reel = __import__("guilde").systeme.courir
    monkeypatch.setattr("guilde.systeme.courir", lambda cmd, **k: vus.append(cmd) or reel(cmd, **k))
    i = pieces.ajouter("devis.pdf", "application/pdf", pdf("Devis buse 0,4 mm : 12 euros"))
    assert "Devis buse 0,4 mm : 12 euros" in pieces.texte(i["id"]) and vus[0][:6] == commande
    # Un PDF abîmé ou piégé : rien de lu, pas de plantage.
    i = pieces.ajouter("abime.pdf", "application/pdf", b"%PDF-1.4\n" + b"\x00" * 500)
    assert pieces.texte(i["id"]) == ""


@avec_pypdfium2
def test_pdf_scanne_vu_page_par_page_par_le_modele_de_vision(pieces):
    vus = []
    pieces.vision = lambda image, consigne: vus.append(image) or "Facture scannée : 30 euros."
    i = pieces.ajouter("scan.pdf", "application/pdf", pdf("", dessin="0 0 1 rg 100 100 200 300 re f"))
    assert "30 euros" in pieces.texte(i["id"]) and len(vus) == 1 and vus[0].startswith("data:image/png;base64,")
    w, h, couleur, brut = lire_png(base64.b64decode(vus[0].split(",", 1)[1]))
    assert (w, h) == (round(612 * 110 / 72), round(792 * 110 / 72)) and couleur in (2, 6)
    c = 3 if couleur == 2 else 4
    ligne = brut[(h - 300) * (1 + w * c):(h - 299) * (1 + w * c)]          # une ligne qui traverse le rectangle bleu
    assert ligne[1 + 200 * c:1 + 200 * c + 3] == b"\x00\x00\xff" and ligne[1:4] == b"\xff\xff\xff"
    assert not list((pieces.dossier / i["id"]).glob(".pages"))           # images de travail effacées


def test_videos_sures_en_lecture_directe_les_autres_en_telechargement(g):
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
        for nom, mime in [("a.mp4", "video/mp4"), ("a.webm", "video/webm"), ("a.ogv", "video/ogg"), ("a.mov", "video/quicktime")]:
            i = c.post("/api/pieces", content=b"0123456789", headers={**H, "X-Nom": nom, "Content-Type": mime}).json()
            r = c.get(f"/api/pieces/{i['id']}")
            assert r.headers["content-type"] == mime and r.headers["content-disposition"].startswith("inline")
            assert r.headers["content-security-policy"] == "sandbox" and r.headers["x-content-type-options"] == "nosniff"
            assert c.get(f"/api/pieces/{i['id']}", headers={"Range": "bytes=2-4"}).content == b"234"
        for nom in ("a.avi", "a.svg", "a.html"):
            i = c.post("/api/pieces", content=b"<x>", headers={**H, "X-Nom": nom, "Content-Type": "video/mp4"}).json()
            r = c.get(f"/api/pieces/{i['id']}")
            assert r.headers["content-type"] == "application/octet-stream" and "attachment" in r.headers["content-disposition"]
