"""Lire un PDF avec pypdfium2 (le moteur PDF de Chrome), là où pdftotext et pdftoppm manquent, comme sous Windows.

Ce fichier tourne seul, dans un processus à part : un PDF vient souvent de l'extérieur, et un PDF piégé ou trop lourd
n'atteint ainsi ni la mémoire ni les secrets de Flamou ; un délai l'arrête. Seulement la bibliothèque standard et pypdfium2.

    python -I pdf.py DOSSIER_PYPDFIUM2 texte FICHIER           → le texte, sur la sortie, en UTF-8
    python -I pdf.py DOSSIER_PYPDFIUM2 pages FICHIER DOSSIER N → les N premières pages en images PNG : p-1.png, p-2.png…
    python -I pdf.py DOSSIER_PYPDFIUM2 page FICHIER DOSSIER N  → la page N seule : p-N.png
    python -I pdf.py DOSSIER_PYPDFIUM2 champs FICHIER          → les champs du formulaire, en JSON
    python -I pdf.py DOSSIER_PYPDFIUM2 remplir FICHIER SORTIE  → les valeurs {champ: valeur} (JSON) lues sur l'entrée, écrites dans SORTIE
"""

import ctypes
import json
import struct
import sys
import zlib
from pathlib import Path

MAX_TEXTE = 2_000_000          # comme un fichier texte joint
MAX_PAGES = 2_000
POINTS, PPP, MAX_COTE = 72, 110, 1_600      # 110 points par pouce, comme avant ; jamais plus de 1 600 pixels de côté


def png(largeur: int, hauteur: int, canaux: int, lignes) -> bytes:
    """Une image PNG (RVB ou RVBA, 8 bits), sans autre bibliothèque."""
    def bloc(nom: bytes, donnees: bytes) -> bytes:
        return struct.pack(">I", len(donnees)) + nom + donnees + struct.pack(">I", zlib.crc32(nom + donnees))
    brut = b"".join(b"\x00" + bytes(l) for l in lignes)
    entete = struct.pack(">IIBBBBB", largeur, hauteur, 8, 6 if canaux == 4 else 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", entete) + bloc(b"IDAT", zlib.compress(brut, 6)) + bloc(b"IEND", b"")


def saisies(pdfium, fichier: str) -> dict[int, list[str]]:
    """Ce qui a été saisi dans un formulaire, par page : ce texte n'est pas dans la page elle-même."""
    out: dict[int, list[str]] = {}
    try:
        for c in champs(pdfium, fichier):
            if c["valeur"] not in ("", "non", "Off"):
                out.setdefault(c["page"], []).append(f"[champ {c['libelle'] or c['champ']}] {c['valeur']}")
    except Exception:      # noqa: BLE001 — un formulaire bizarre n'empêche pas de lire le reste
        pass
    return out


def texte(pdfium, fichier: str) -> str:
    remplis = saisies(pdfium, fichier)
    doc, morceaux, total = pdfium.PdfDocument(fichier), [], 0
    try:
        for i in range(min(len(doc), MAX_PAGES)):
            page = doc[i]
            t = page.get_textpage().get_text_range().replace("\r\n", "\n").replace("\r", "\n")
            t = "\n".join([t, *remplis.get(i + 1, [])])
            morceaux.append(t)
            total += len(t)
            if total >= MAX_TEXTE:
                break
    finally:
        doc.close()
    return "\n\f".join(morceaux)[:MAX_TEXTE]        # saut de page, comme pdftotext


def pages(pdfium, fichier: str, dossier: str, n: int, seule: bool = False) -> None:
    doc = pdfium.PdfDocument(fichier)
    try:
        if seule and not 1 <= n <= len(doc):
            raise SystemExit(f"page {n} : ce PDF a {len(doc)} pages")
        for i in range(n - 1, n) if seule else range(min(len(doc), n)):
            page = doc[i]
            echelle = min(PPP / POINTS, MAX_COTE / max(1.0, *page.get_size()))
            image = page.render(scale=echelle, rev_byteorder=True)      # fond blanc, couleurs dans l'ordre RVB
            c, w, h, pas, octets = image.n_channels, image.width, image.height, image.stride, memoryview(image.buffer)
            if c not in (3, 4):
                raise ValueError(f"format d'image inattendu ({c} canaux)")
            lignes = (octets[y * pas:y * pas + w * c] for y in range(h))
            (Path(dossier) / f"p-{i + 1}.png").write_bytes(png(w, h, c, lignes))
    finally:
        doc.close()


# --- formulaires ------------------------------------------------------------------------------

TYPES = {2: "case", 3: "choix unique", 4: "liste", 5: "liste", 6: "texte"}           # FPDF_FORMFIELD_…
LECTURE_SEULE, MOT_DE_PASSE, PLUSIEURS_LIGNES = 1, 1 << 13, 1 << 12


def _lire(fonction, *args) -> str:
    """Un texte UTF-16 rendu par PDFium : un premier appel donne sa taille."""
    n = fonction(*args, None, 0)
    if n <= 2:
        return ""
    tampon = ctypes.create_string_buffer(n)
    fonction(*args, ctypes.cast(tampon, ctypes.POINTER(ctypes.c_ushort)), n)
    return tampon.raw[:n - 2].decode("utf-16-le", errors="replace")


def _widgets(pdfium, doc):
    """Chaque champ du formulaire : (page, annotation, description)."""
    doc.init_forms()
    r, form = pdfium.raw, doc.formenv
    if form is None:
        return
    for i in range(min(len(doc), MAX_PAGES)):
        page = doc[i]
        for k in range(r.FPDFPage_GetAnnotCount(page)):
            a = r.FPDFPage_GetAnnot(page, k)
            if not a:
                continue
            genre = r.FPDFAnnot_GetFormFieldType(form, a)
            if genre > 0:
                drapeaux = r.FPDFAnnot_GetFormFieldFlags(form, a)
                d = {"champ": _lire(r.FPDFAnnot_GetFormFieldName, form, a), "type": TYPES.get(genre, "signature" if genre == 7 else "bouton"),
                     "page": i + 1, "libelle": _lire(r.FPDFAnnot_GetFormFieldAlternateName, form, a)}
                if genre in (2, 3):
                    d["valeur"] = "oui" if r.FPDFAnnot_IsChecked(form, a) else "non"
                    if genre == 3:
                        d["option"] = _lire(r.FPDFAnnot_GetFormFieldExportValue, form, a)
                else:
                    d["valeur"] = "" if drapeaux & MOT_DE_PASSE else _lire(r.FPDFAnnot_GetFormFieldValue, form, a)
                if genre in (4, 5):
                    d["options"] = [_lire(r.FPDFAnnot_GetOptionLabel, form, a, j) for j in range(min(200, max(0, r.FPDFAnnot_GetOptionCount(form, a))))]
                d["fige"] = bool(drapeaux & LECTURE_SEULE) or genre not in TYPES or bool(drapeaux & MOT_DE_PASSE)
                yield page, a, d
            r.FPDFPage_CloseAnnot(a)


def champs(pdfium, fichier: str) -> list[dict]:
    out, uniques = [], {}
    doc = pdfium.PdfDocument(fichier)
    for _, _, d in _widgets(pdfium, doc):
        if d["type"] == "bouton":
            continue
        if d["type"] == "choix unique":                # plusieurs ronds, un seul champ
            option, u = d.pop("option"), uniques.get(d["champ"])
            coche = d["valeur"] == "oui"
            if u is None:
                uniques[d["champ"]] = u = {**d, "valeur": "", "options": []}
                out.append(u)
            u["options"].append(option)
            u["valeur"] = option if coche else u["valeur"]
        elif not any(x["champ"] == d["champ"] for x in out):
            out.append(d)
    return out


def remplir(pdfium, fichier: str, sortie: str, valeurs: dict) -> dict:
    """Écrit les valeurs comme un utilisateur le ferait (le texte devient visible partout), et rend ce qui a été écrit."""
    doc = pdfium.PdfDocument(fichier)
    r, faits, refus, voulus = pdfium.raw, {}, {}, {}
    for page, a, d in _widgets(pdfium, doc):
        nom, form = d["champ"], doc.formenv
        if nom not in valeurs:
            continue
        v = valeurs[nom]
        v = ("oui" if v else "non") if isinstance(v, bool) else str(v)
        if d["fige"]:
            refus[nom] = "champ non modifiable" + (" (signature)" if d["type"] == "signature" else "")
            continue
        if d["type"] in ("case", "choix unique"):
            vrai = v == d["option"] if d["type"] == "choix unique" else v.strip().lower() in ("oui", "true", "vrai", "1", "x", "yes", "on")
            if d["type"] == "choix unique":
                voulus.setdefault(nom, []).append(d["option"])
            if vrai != (d["valeur"] == "oui") and (vrai or d["type"] == "case"):
                rect = r.FS_RECTF()
                r.FPDFAnnot_GetRect(a, rect)
                x, y = (rect.left + rect.right) / 2, (rect.top + rect.bottom) / 2
                r.FORM_OnLButtonDown(form, page, 0, x, y)
                r.FORM_OnLButtonUp(form, page, 0, x, y)
            if vrai or d["type"] == "case":
                faits[nom] = v if d["type"] == "choix unique" else "oui" if vrai else "non"
        elif d["type"] == "liste":
            if v not in d["options"]:
                if not (r.FPDFAnnot_GetFormFieldType(form, a) == 4 and r.FPDFAnnot_GetFormFieldFlags(form, a) & (1 << 18)):          # liste où l'on peut écrire
                    refus[nom] = "valeurs possibles : " + ", ".join(d["options"][:30])
                    continue
                r.FORM_SetFocusedAnnot(form, a)
                _ecrire(r, form, page, v)
            else:
                r.FORM_SetFocusedAnnot(form, a)
                r.FORM_SetIndexSelected(form, page, d["options"].index(v), True)
            faits[nom] = v
        else:
            r.FORM_SetFocusedAnnot(form, a)
            _ecrire(r, form, page, v if r.FPDFAnnot_GetFormFieldFlags(form, a) & PLUSIEURS_LIGNES else " ".join(v.split()))
            faits[nom] = v
        r.FORM_ForceToKillFocus(form)
    for nom, options in voulus.items():
        if nom not in faits:
            refus[nom] = "valeurs possibles : " + ", ".join(options)
    doc.save(sortie)
    doc.close()
    relu = {c["champ"]: c["valeur"] for c in champs(pdfium, sortie)}
    for nom, v in list(faits.items()):                  # un champ trop court coupe le texte : on relit ce qui est vraiment écrit
        if " ".join(relu.get(nom, "").split()) != " ".join(v.split()):
            refus[nom] = f"le champ contient maintenant « {relu.get(nom, '')} » (trop long ou format refusé)"
            del faits[nom]
    return {"faits": faits, "refus": refus}


def _ecrire(r, form, page, v: str) -> None:
    r.FORM_SelectAllText(form, page)
    tampon = ctypes.create_string_buffer(v.encode("utf-16-le", errors="replace") + b"\0\0")
    r.FORM_ReplaceSelection(form, page, ctypes.cast(tampon, ctypes.POINTER(ctypes.c_ushort)))


def main(args: list[str]) -> int:
    sys.path.insert(0, args[0])          # là où Flamou a trouvé pypdfium2 ; -I a retiré tout le reste de l'environnement
    import pypdfium2 as pdfium
    if args[1] == "texte":
        sys.stdout.buffer.write(texte(pdfium, args[2]).encode("utf-8", errors="replace"))
    elif args[1] == "pages":
        pages(pdfium, args[2], args[3], int(args[4]))
    elif args[1] == "page":
        pages(pdfium, args[2], args[3], int(args[4]), seule=True)
    elif args[1] in ("champs", "remplir"):
        r = champs(pdfium, args[2]) if args[1] == "champs" else remplir(pdfium, args[2], args[3], json.loads(sys.stdin.buffer.read()))
        sys.stdout.buffer.write(json.dumps(r, ensure_ascii=False).encode("utf-8", errors="replace"))
    else:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
