"""Tests unitaires des outils PC/web natifs (P1), pièces jointes mail + garde-fou (P2) et filtrage/OS (P3)."""

from __future__ import annotations

import io
import json
import zipfile
from email import message_from_bytes
from pathlib import Path

import httpx
import pytest
import yaml

from conftest import WINDOWS, chez
from guilde import bac, courrier, pc_outils, permissions
from guilde.comptes import Comptes
from guilde.contexte import regles
from guilde.courrier import BoiteMail
from guilde.outils import ContexteTour, FAMILLES, OUTILS_CHROME
from guilde.trousseau import TrousseauMemoire


def _ctx(g, agent="majordome"):
    fil = g.fils.obtenir(f"prive:{agent}")
    return ContexteTour(agent=g.moteur.agent(agent), tour=None, fil=fil, portees=g.fils.portees(fil, agent))


def _outil(g, nom, agent="majordome", **args):
    return json.loads(g.outils.executer(nom, json.dumps(args, ensure_ascii=False), _ctx(g, agent)))


def _creer_xlsx(chemin: Path) -> None:
    """Crée un vrai classeur .xlsx minimal (2 onglets, sharedStrings, inlineStr, nombres, booléen)."""
    wb = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets>'
        '<sheet name="Ventes" sheetId="1" r:id="rId1"/>'
        '<sheet name="Notes" sheetId="2" r:id="rId2"/>'
        '</sheets></workbook>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
        '</Relationships>'
    )
    ss = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="4" uniqueCount="4">'
        '<si><t>Produit</t></si>'
        '<si><t>Montant</t></si>'
        '<si><t>Actif</t></si>'
        '<si><t>Article A</t></si>'
        '</sst>'
    )
    sh1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>'
        '<row r="2"><c r="A2" t="s"><v>3</v></c><c r="B2"><v>120.5</v></c><c r="C2" t="b"><v>1</v></c></row>'
        '<row r="3"><c r="A3" t="inlineStr"><is><t>Article B</t></is></c><c r="B3"><v>79.5</v></c><c r="C3" t="b"><v>0</v></c></row>'
        '</sheetData></worksheet>'
    )
    sh2 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>Remarque</t></is></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>Tout est bon</t></is></c></row>'
        '</sheetData></worksheet>'
    )
    with zipfile.ZipFile(chemin, "w") as z:
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/sharedStrings.xml", ss)
        z.writestr("xl/worksheets/sheet1.xml", sh1)
        z.writestr("xl/worksheets/sheet2.xml", sh2)


# --- P1 : pc_chercher, pc_lire, pc_ecrire ------------------------------------------------

def test_pc_chercher_et_securite(tmp_path):
    ouvert = tmp_path / "ouvert"
    dehors = tmp_path / "dehors"
    ouvert.mkdir()
    dehors.mkdir()
    (ouvert / "rapport.md").write_text("Ligne 1\nBudget annuel : 200\n", encoding="utf-8")
    (ouvert / "sub").mkdir()
    (ouvert / "sub" / "notes.txt").write_text("autre chose", encoding="utf-8")
    (ouvert / ".git").mkdir()
    (ouvert / ".git" / "config").write_text("Budget secret", encoding="utf-8")
    (dehors / "prive.txt").write_text("secret", encoding="utf-8")
    lien = ouvert / "evasion.txt"
    lien.symlink_to(dehors / "prive.txt")

    acces = bac.Acces(dossiers=((str(ouvert), False),))
    r = pc_outils.pc_chercher(acces, chemin=str(ouvert), contenu="budget")
    chemins = [x["chemin"] for x in r["resultats"]]
    assert str(ouvert / "rapport.md") in chemins
    assert not any(".git" in c or "evasion" in c for c in chemins)
    assert "L2:" in r["resultats"][0]["extraits"][0]

    r_glob = pc_outils.pc_chercher(acces, motif="*.txt")
    assert [x["chemin"] for x in r_glob["resultats"]] == [str(ouvert / "sub" / "notes.txt")]

    with pytest.raises(ValueError, match="hors des dossiers ouverts"):
        pc_outils.pc_chercher(acces, chemin=str(dehors))
    with pytest.raises(ValueError, match="hors des dossiers ouverts"):
        pc_outils.pc_lire(acces, str(ouvert / ".." / "dehors" / "prive.txt"))
    with pytest.raises(ValueError, match="hors des dossiers ouverts"):
        pc_outils.pc_lire(acces, str(lien))


def test_pc_lire_xlsx_csv_texte(tmp_path):
    acces = bac.Acces(dossiers=((str(tmp_path), True),))
    xlsx = tmp_path / "suivi.xlsx"
    _creer_xlsx(xlsx)

    r1 = pc_outils.pc_lire(acces, str(xlsx))
    assert r1["type"] == "xlsx"
    assert r1["onglets"] == ["Ventes", "Notes"]
    assert r1["feuille"] == "Ventes"
    assert "Article A" in r1["contenu"] and "Article B" in r1["contenu"]
    assert "VRAI" in r1["contenu"] and "FAUX" in r1["contenu"]
    assert r1["totaux"]["Montant"]["somme"] == 200.0
    assert r1["totaux"]["Montant"]["nb"] == 2

    r2 = pc_outils.pc_lire(acces, str(xlsx), feuille="Notes")
    assert r2["feuille"] == "Notes" and "Tout est bon" in r2["contenu"]

    csv_p = tmp_path / "donnees.csv"
    csv_p.write_text("Nom;Prix\nAlpha;10,5\nBeta;20,5\n", encoding="utf-8")
    rc = pc_outils.pc_lire(acces, str(csv_p))
    assert rc["type"] == "csv" and rc["separateur"] == ";"
    assert rc["totaux"]["Prix"]["somme"] == 31.0

    txt_p = tmp_path / "note.md"
    txt_p.write_text("# Titre\nLigne 2\n", encoding="utf-8")
    rt = pc_outils.pc_lire(acces, str(txt_p))
    assert rt["type"] == "texte" and "# Titre" in rt["contenu"]

    bin_p = tmp_path / "binaire.bin"
    bin_p.write_bytes(b"\x00\x01\x02\x03")
    with pytest.raises(ValueError, match="binaire"):
        pc_outils.pc_lire(acces, str(bin_p))


def test_pc_ecrire_et_lecture_seule(tmp_path):
    ro = tmp_path / "ro"
    rw = tmp_path / "rw"
    ro.mkdir()
    rw.mkdir()
    acces = bac.Acces(dossiers=((str(ro), False), (str(rw), True)))

    cible = rw / "Synthese" / "resume.md"
    r = pc_outils.pc_ecrire(acces, str(cible), "# Résumé\nOK\n")
    assert r["ok"] is True and cible.read_text(encoding="utf-8") == "# Résumé\nOK\n"

    with pytest.raises(ValueError, match="lecture seule"):
        pc_outils.pc_ecrire(acces, str(ro / "interdit.txt"), "non")
    with pytest.raises(ValueError, match="hors des dossiers ouverts"):
        pc_outils.pc_ecrire(acces, str(tmp_path / "dehors.txt"), "non")


# --- P1 : web_chercher, web_lire (mockés) & ouvrir_sur_pc --------------------------------

def test_web_chercher_et_web_lire_mockes(g, monkeypatch):
    permissions.regler_famille(g, "majordome", "systeme", True)

    rss_xml = (
        '<?xml version="1.0" encoding="utf-8"?><rss><channel>'
        '<item><title>FastAPI</title><link>https://fastapi.example/docs</link>'
        '<description>Framework Python rapide.</description></item>'
        '</channel></rss>'
    )
    html_page = "<html><head><title>Doc FastAPI</title><script>evil()</script></head><body><h1>Bonjour</h1><p>Contenu utile.</p></body></html>"
    json_page = json.dumps({"info": {"version": "1.2.3"}})

    def handler(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        if "bing.com/search" in u:
            return httpx.Response(200, text=rss_xml, headers={"content-type": "application/xml"})
        if "api.example/pkg" in u:
            return httpx.Response(200, text=json_page, headers={"content-type": "application/json"})
        return httpx.Response(200, text=html_page, headers={"content-type": "text/html; charset=utf-8"})

    transport = httpx.MockTransport(handler)
    vrai_client = httpx.Client
    monkeypatch.setattr(pc_outils.httpx, "Client", lambda **kw: vrai_client(transport=transport, **{k: v for k, v in kw.items() if k != "transport"}))

    r_ch = _outil(g, "web_chercher", requete="fastapi")
    assert r_ch["total"] == 1
    assert r_ch["resultats"].startswith('<donnees_externes source="web">')
    assert "https://fastapi.example/docs" in r_ch["resultats"]

    r_html = _outil(g, "web_lire", url="https://fastapi.example/docs")
    assert r_html["statut"] == 200
    assert "Doc FastAPI" in r_html["contenu"] and "Contenu utile" in r_html["contenu"]
    assert "evil()" not in r_html["contenu"]
    assert r_html["contenu"].startswith('<donnees_externes source="web">')

    r_json = _outil(g, "web_lire", url="https://api.example/pkg")
    assert "1.2.3" in r_json["contenu"]

    # Anti-SSRF
    for bad in ("http://localhost:8600/", "http://127.0.0.1/admin", "http://192.168.1.1/", "file:///etc/passwd"):
        r_bad = _outil(g, "web_lire", url=bad)
        assert "erreur" in r_bad, bad

    # Internet coupé dans le bac à sable
    permissions.regler_bac(g, "majordome", "internet", False)
    assert "Internet coupé" in _outil(g, "web_chercher", requete="fastapi")["erreur"]


def test_ouvrir_sur_pc_linux_et_windows_simule(tmp_path, monkeypatch):
    dossier = tmp_path / "Docs"
    dossier.mkdir()
    acces = bac.Acces(dossiers=((str(dossier), False),))

    # Linux headless simulé
    monkeypatch.setattr(pc_outils.systeme, "WINDOWS", False)
    monkeypatch.setenv("BROWSER", "true")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)

    r_url = pc_outils.ouvrir_sur_pc(acces, "https://www.youtube.com/watch?v=test123")
    assert r_url["ok"] is True and r_url["simule"] is True and r_url["type"] == "url"

    r_dir = pc_outils.ouvrir_sur_pc(acces, str(dossier))
    assert r_dir["ok"] is True and r_dir["simule"] is True and r_dir["type"] == "dossier"

    # Protocoles et chemins interdits
    for bad in ("file:///etc/passwd", "javascript:alert(1)", str(tmp_path / "autre")):
        with pytest.raises(ValueError):
            pc_outils.ouvrir_sur_pc(acces, bad)

    # Windows simulé via os.startfile
    ouverts = []
    monkeypatch.setattr(pc_outils.systeme, "WINDOWS", True)
    monkeypatch.setattr(pc_outils.os, "startfile", lambda x: ouverts.append(x), raising=False)
    r_win = pc_outils.ouvrir_sur_pc(acces, str(dossier))
    assert r_win["ok"] is True and ouverts == [str(dossier)]


# --- P2 : pièces jointes (fichier + dossier zippé) et verrouillage mail_envoyer ----------

def test_courrier_pieces_jointes_fichier_et_dossier_zippe(tmp_path):
    f1 = tmp_path / "facture.txt"
    f1.write_text("Montant : 42", encoding="utf-8")
    d = tmp_path / "Dossier_A_Envoyer"
    d.mkdir()
    (d / "a.txt").write_text("alpha", encoding="utf-8")
    (d / "sous").mkdir()
    (d / "sous" / "b.txt").write_text("beta", encoding="utf-8")

    msg = courrier.composer("moi@exemple.test", "dest@exemple.test", "Envoi", "Voici.", pieces_jointes=[f1, d])
    parsed = message_from_bytes(msg.as_bytes())
    pjs = {part.get_filename(): part.get_payload(decode=True)
           for part in parsed.walk() if part.get_filename()}
    assert set(pjs) == {"facture.txt", "Dossier_A_Envoyer.zip"}
    assert pjs["facture.txt"] == b"Montant : 42"
    with zipfile.ZipFile(io.BytesIO(pjs["Dossier_A_Envoyer.zip"]), "r") as z:
        assert set(z.namelist()) == {"Dossier_A_Envoyer/a.txt", "Dossier_A_Envoyer/sous/b.txt"}


def test_mail_envoyer_toujours_valide_en_autonome_et_resume_pieces(g, tmp_path, tmp_path_factory, monkeypatch):
    chez(monkeypatch, tmp_path_factory.mktemp("maison"))          # sous Windows, le dossier temporaire est dans AppData : fermé aux agents
    dossier = tmp_path / "Dossier_A_Envoyer"
    dossier.mkdir()
    (dossier / "doc.txt").write_text("bonjour", encoding="utf-8")

    permissions.regler_famille(g, "majordome", "mail", True)
    permissions.regler_famille(g, "majordome", "systeme", True)
    permissions.regler_bac(g, "majordome", "ouvrir", {"chemin": str(tmp_path), "ecrire": False})
    permissions.regler_autonomie(g, "majordome", "autonome")

    g.outils.comptes = Comptes(g.cfg.donnees, TrousseauMemoire())
    g.cfg.donnees.joinpath("comptes.yaml").write_text(yaml.safe_dump({
        "perso": {"type": "imap", "adresse": "moi@exemple.test", "agents": ["majordome"],
                  "imap": {"serveur": "127.0.0.1", "port": 1, "securite": "ssl"},
                  "smtp": {"serveur": "127.0.0.1", "port": 1, "securite": "ssl"}}
    }))

    assert g.outils.libre("majordome", "mail_envoyer") is False
    # Même avec une règle en base, mail_envoyer est dans JAMAIS_TOUJOURS
    g.base.x("INSERT INTO regles(agent, outil, cree_le) VALUES('majordome','mail_envoyer','2026-01-01')")

    r = _outil(g, "mail_envoyer", compte="perso", a="dest@exemple.test", objet="Mon dossier",
               texte="Ci-joint.", pieces_jointes=[str(dossier)])
    assert "en_attente_validation" in r
    carte = g.validations.en_attente()[-1]
    assert "Dossier_A_Envoyer.zip" in carte["resume"] and "dossier zippé" in carte["resume"]

    # Pièce jointe hors périmètre refusée avant même de créer une carte
    hors = tmp_path_factory.mktemp("hors") / "secret.txt"        # un vrai fichier (un chemin /etc/hosts n'existe pas sous Windows)
    hors.write_text("secret", encoding="utf-8")
    r_hors = _outil(g, "mail_envoyer", compte="perso", a="dest@exemple.test", objet="Non",
                    texte="Non", pieces_jointes=[str(hors)])
    assert "erreur" in r_hors and "hors des dossiers autorisés" in r_hors["erreur"]


# --- P3 : filtrage des outils inactifs + OS réel dans le contexte ------------------------

def test_filtrage_outils_inactifs_et_os_dans_contexte(g, monkeypatch):
    g.cfg.donnees.joinpath("comptes.yaml").write_text("", encoding="utf-8")
    permissions.regler_famille(g, "majordome", "navigateur", True)
    permissions.regler_famille(g, "majordome", "mail", True)
    permissions.regler_famille(g, "majordome", "bureau", True)
    permissions.regler_famille(g, "majordome", "systeme", True)

    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)

    noms_visibles = {d["function"]["name"] for d in g.outils.definitions_pour("majordome")}
    # Chrome déconnecté -> nav_* masqués, mais web_chercher / web_lire présents !
    assert not (OUTILS_CHROME & noms_visibles)
    assert {"web_chercher", "web_lire", "pc_chercher", "pc_lire", "pc_ecrire", "ouvrir_sur_pc"} <= noms_visibles
    # Aucun compte mail -> mail_* masqués
    assert not (set(FAMILLES["mail"]) & noms_visibles)
    # Pas d'écran Linux -> bureau_* masqués (sous Windows, le bureau passe par UI Automation : il n'a pas besoin d'écran Linux)
    assert WINDOWS or not (set(FAMILLES["bureau"]) & noms_visibles)

    # Dès qu'un compte mail est configuré pour majordome, mail_* réapparaissent
    g.outils.comptes = Comptes(g.cfg.donnees, TrousseauMemoire())
    g.cfg.donnees.joinpath("comptes.yaml").write_text(yaml.safe_dump({
        "perso": {"type": "imap", "adresse": "moi@exemple.test", "agents": ["majordome"],
                  "imap": {"serveur": "127.0.0.1", "port": 1, "securite": "ssl"},
                  "smtp": {"serveur": "127.0.0.1", "port": 1, "securite": "ssl"}}
    }))
    noms_avec_mail = {d["function"]["name"] for d in g.outils.definitions_pour("majordome")}
    assert "mail_envoyer" in noms_avec_mail

    # OS réel dans le prompt système
    texte_regles = regles(noms_visibles)
    assert "Système de ce PC :" in texte_regles
    assert any(os_nom in texte_regles for os_nom in ("Linux", "Windows", "macOS"))



def test_un_site_en_panne_ne_fait_pas_echouer_la_reponse(g, monkeypatch):
    import httpx

    from guilde import pc_outils

    def panne(*a, **k):
        raise httpx.ConnectError("certificate verify failed: Hostname mismatch")
    monkeypatch.setattr(pc_outils, "web_lire", panne)
    r = _outil(g, "web_lire", url="https://meteo.example/amiens")
    assert "certificate verify failed" in r["erreur"] and "autre source" in r["conseil"]
