"""Lire un tableur, un document Word, une présentation ou leurs équivalents libres (ODS, ODT, ODP).

Ce fichier tourne seul, dans un processus à part, comme pdf.py : ces fichiers viennent souvent de l'extérieur. Un document
piégé ou gonflé n'atteint ainsi ni la mémoire ni les secrets de Flamou ; un délai l'arrête. Seulement la bibliothèque standard.

    python -I bureautique.py FICHIER   → du JSON sur la sortie : {"type", "onglets": [{"nom", "lignes": [[cellule, …]]}]}
                                         pour un tableur, {"type", "lignes": [texte, …]} pour le reste
"""

import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timedelta

PARTIE_MAX = 60 << 20           # octets d'une partie une fois décompressée
LIGNES_MAX = 50_000
COLONNES_MAX = 500
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"
T = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
O = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"
X = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
D = "{urn:oasis:names:tc:opendocument:xmlns:drawing:1.0}"


def partie(z: zipfile.ZipFile, nom: str) -> ET.Element:
    if z.getinfo(nom).file_size > PARTIE_MAX:
        raise ValueError("document trop gros")
    with z.open(nom) as f:
        brut = f.read(PARTIE_MAX + 1)
    if len(brut) > PARTIE_MAX:
        raise ValueError("document trop gros")
    if b"<!DOCTYPE" in brut[:4096] or b"<!ENTITY" in brut:
        raise ValueError("document refusé (contenu XML inattendu)")
    return ET.fromstring(brut)


def nombre(v: str) -> str:
    try:
        f = float(v)
    except ValueError:
        return v
    return str(int(f)) if f.is_integer() and abs(f) < 1e15 else f"{f:.10g}"


# --- Excel -----------------------------------------------------------------------------------

def _formats_de_date(z, noms) -> set[int]:
    """Les styles qui affichent une date : sans eux, le 31 janvier 2026 se lirait 46053."""
    if "xl/styles.xml" not in noms:
        return set()
    r = partie(z, "xl/styles.xml")
    perso = {int(f.get("numFmtId", 0)): f.get("formatCode", "") for f in r.iter(f"{S}numFmt")}
    dates = set(range(14, 23)) | {45, 46, 47}
    dates |= {i for i, c in perso.items() if re.search(r"[dyhmsaj]", re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", c), re.I)
              and not re.search(r"[#0]", re.sub(r'"[^"]*"|\[[^\]]*\]|\\.|s\.0+|ss,0+', "", c))}
    xfs = r.find(f"{S}cellXfs")
    return {i for i, x in enumerate(xfs if xfs is not None else ()) if int(x.get("numFmtId", 0)) in dates}


def _date(v: str, base1904: bool) -> str:
    try:
        n = float(v)
        if not 0 <= n < 2_958_466:
            return nombre(v)
        d = (datetime(1904, 1, 1) if base1904 else datetime(1899, 12, 30)) + timedelta(seconds=round(n * 86400))
    except (ValueError, OverflowError):
        return v
    heure = d.strftime("%H:%M") if d.second == 0 else d.strftime("%H:%M:%S")
    return heure if n < 1 else d.strftime("%Y-%m-%d") + ("" if n == int(n) else " " + heure)


def _colonne(ref: str) -> int | None:
    m = re.match(r"([A-Z]{1,3})\d+$", ref)
    if not m:
        return None
    n = 0
    for c in m[1]:
        n = n * 26 + ord(c) - 64
    return n - 1


def excel(z: zipfile.ZipFile) -> list[dict]:
    noms = set(z.namelist())
    chaines = []
    if "xl/sharedStrings.xml" in noms:
        chaines = ["".join(t.text or "" for t in si.iter(f"{S}t")) for si in partie(z, "xl/sharedStrings.xml").findall(f"{S}si")]
    dates, base1904, onglets = _formats_de_date(z, noms), False, []
    if "xl/workbook.xml" in noms:
        rels = {}
        if "xl/_rels/workbook.xml.rels" in noms:
            rels = {r.get("Id"): r.get("Target", "") for r in partie(z, "xl/_rels/workbook.xml.rels").findall(f"{PR}Relationship")}
        wb = partie(z, "xl/workbook.xml")
        pr = wb.find(f"{S}workbookPr")
        base1904 = pr is not None and pr.get("date1904") in ("1", "true")
        for sh in wb.iter(f"{S}sheet"):
            cible = rels.get(sh.get(f"{R}id"), "")
            cible = cible.lstrip("/") if cible.startswith("/") else f"xl/{cible}" if not cible.startswith("xl/") else cible
            if cible in noms:
                onglets.append((sh.get("name", ""), cible))
    if not onglets:
        onglets = [(n.rsplit("/", 1)[1][:-4], n) for n in sorted(noms) if re.fullmatch(r"xl/worksheets/sheet\d*\.xml", n)]
    if not onglets:
        raise ValueError("classeur .xlsx sans feuille lisible")
    out, total = [], 0
    for nom, cible in onglets:
        lignes = []
        for row in partie(z, cible).iter(f"{S}row"):
            cellules, suivante = {}, 0
            for c in row.findall(f"{S}c"):
                col = _colonne(c.get("r", ""))
                col = suivante if col is None else col
                suivante = col + 1
                if col >= COLONNES_MAX:
                    continue
                v, genre = c.findtext(f"{S}v"), c.get("t", "")
                if genre == "s":
                    v = chaines[int(v)] if v and v.isdigit() and int(v) < len(chaines) else ""
                elif genre == "inlineStr":
                    v = "".join(t.text or "" for t in c.iter(f"{S}t"))
                elif genre == "b":
                    v = "VRAI" if v == "1" else "FAUX"
                elif v is None:
                    f = c.findtext(f"{S}f")
                    v = f"={f}" if f else ""               # formule jamais calculée : la montrer plutôt qu'une case vide
                elif genre not in ("str", "e"):
                    v = _date(v, base1904) if int(c.get("s") or 0) in dates else nombre(v)
                if v:
                    cellules[col] = v
            if cellules:
                lignes.append([cellules.get(i, "") for i in range(max(cellules) + 1)])
                total += 1
                if total >= LIGNES_MAX:
                    break
        out.append({"nom": nom, "lignes": lignes})
    return out


# --- Word ------------------------------------------------------------------------------------

def _paragraphe(p) -> str:
    out = []
    for e in p.iter():
        if e.tag == f"{W}t":
            out.append(e.text or "")
        elif e.tag == f"{W}tab":
            out.append("\t")
        elif e.tag in (f"{W}br", f"{W}cr"):
            out.append("\n")
    return "".join(out).strip()


def word(z: zipfile.ZipFile) -> list[str]:
    if "word/document.xml" not in z.namelist():
        raise ValueError("document .docx invalide (word/document.xml absent)")
    corps, lignes = partie(z, "word/document.xml").find(f"{W}body"), []

    def bloc(parent):
        for e in parent:
            if e.tag == f"{W}p":
                if not (t := _paragraphe(e)):
                    continue
                style = e.find(f"{W}pPr/{W}pStyle")
                nom = style.get(f"{W}val", "").lower() if style is not None else ""
                m = re.fullmatch(r"(?:heading|titre)\s*([1-6])", nom)
                puce = e.find(f"{W}pPr/{W}numPr") is not None
                lignes.extend((("#" * int(m[1]) + " ") if m else "# " if nom in ("title", "titre") else "- " if puce else "") + x if i == 0 else x
                              for i, x in enumerate(t.splitlines()))
            elif e.tag == f"{W}tbl":
                for tr in e.iter(f"{W}tr"):
                    cellules = [" ".join(t.replace("\n", " ") for p in tc.iter(f"{W}p") if (t := _paragraphe(p))) for tc in tr.findall(f"{W}tc")]
                    if any(cellules):
                        lignes.append(" | ".join(cellules))
            elif e.tag == f"{W}sdt" and (c := e.find(f"{W}sdtContent")) is not None:
                bloc(c)                                     # contenu d'un formulaire ou d'un sommaire
    if corps is not None:
        bloc(corps)
    return lignes


def powerpoint(z: zipfile.ZipFile) -> list[str]:
    pages = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.findall(r"\d+", n)[0]))
    lignes = []
    for i, n in enumerate(pages, 1):
        lignes.append(f"# Diapositive {i}")
        lignes += [t for p in partie(z, n).iter(f"{A}p") if (t := "".join(x.text or "" for x in p.iter(f"{A}t")).strip())]
    return lignes


# --- OpenDocument (LibreOffice) ----------------------------------------------------------------

def _texte_odf(e) -> str:
    out = [e.text or ""]
    for x in e:
        out.append(" " * int(x.get(f"{X}c", 1)) if x.tag == f"{X}s" else "\t" if x.tag == f"{X}tab" else "\n" if x.tag == f"{X}line-break"
                   else "" if x.tag == f"{O}annotation" else _texte_odf(x))
        out.append(x.tail or "")
    return "".join(out)


def _table_odf(t) -> list[list[str]]:
    lignes = []
    for tr in t.iter(f"{T}table-row"):
        cellules = []
        for tc in tr:
            if tc.tag not in (f"{T}table-cell", f"{T}covered-table-cell"):
                continue
            genre = tc.get(f"{O}value-type", "")
            v = (nombre(tc.get(f"{O}value", "")) if genre == "float" else tc.get(f"{O}date-value", "").replace("T", " ") if genre == "date"
                 else " ".join(_texte_odf(p) for p in tc.findall(f"{X}p")))
            cellules += [v] * min(int(tc.get(f"{T}number-columns-repeated", 1)), COLONNES_MAX - len(cellules))
        while cellules and not cellules[-1]:
            cellules.pop()
        if cellules:
            lignes += [cellules] * min(int(tr.get(f"{T}number-rows-repeated", 1)), 1000)
        if len(lignes) >= LIGNES_MAX:
            break
    return lignes


def opendocument(z: zipfile.ZipFile, genre: str):
    corps = partie(z, "content.xml").find(f"{O}body")
    if genre == "ods":
        return [{"nom": t.get(f"{T}name", ""), "lignes": _table_odf(t)} for t in corps.iter(f"{T}table")]
    lignes = []

    def bloc(parent):
        for e in parent:
            if e.tag in (f"{X}h", f"{X}p"):
                if t := _texte_odf(e).strip():
                    lignes.extend((("#" * min(6, int(e.get(f"{X}outline-level", 1))) + " " if e.tag == f"{X}h" and i == 0 else "") + x)
                                  for i, x in enumerate(t.splitlines()))
            elif e.tag == f"{T}table":
                lignes.extend(" | ".join(l) for l in _table_odf(e))
            elif e.tag == f"{D}page":
                lignes.append(f"# {e.get(f'{D}name', 'Page')}")
                bloc(e)
            elif e.tag != f"{X}tracked-changes":
                bloc(e)
    bloc(corps)
    return lignes


def lire(chemin: str) -> dict:
    genre = chemin.rsplit(".", 1)[-1].lower()
    try:
        with zipfile.ZipFile(chemin) as z:
            if genre in ("xlsx", "xlsm"):
                return {"type": "xlsx", "onglets": excel(z)}
            if genre == "docx":
                return {"type": "docx", "lignes": word(z)[:LIGNES_MAX]}
            if genre == "pptx":
                return {"type": "pptx", "lignes": powerpoint(z)[:LIGNES_MAX]}
            if genre == "ods":
                return {"type": "ods", "onglets": opendocument(z, genre)}
            if genre in ("odt", "odp"):
                return {"type": genre, "lignes": opendocument(z, genre)[:LIGNES_MAX]}
    except zipfile.BadZipFile:
        raise ValueError(f"ce fichier .{genre} est abîmé, chiffré ou n'est pas un vrai .{genre}") from None
    except (ET.ParseError, KeyError, RuntimeError):
        raise ValueError(f"document .{genre} illisible (abîmé ou protégé par un mot de passe)") from None
    raise ValueError(f"format non lu : .{genre}")


if __name__ == "__main__":
    try:
        sortie, code = json.dumps(lire(sys.argv[1]), ensure_ascii=False), 0
    except ValueError as e:
        sortie, code = json.dumps({"erreur": str(e)}, ensure_ascii=False), 1
    sys.stdout.buffer.write(sortie.encode("utf-8", errors="replace"))
    sys.exit(code)
