"""Un petit PDF à remplir, fabriqué à la main : texte, case, choix unique, liste, champ figé."""


def formulaire() -> bytes:
    ap = b"<< /Type /XObject /Subtype /Form /BBox [0 0 20 20] /Resources << >> /Length 0 >>\nstream\n\nendstream"
    o = {1: b"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [5 0 R 6 0 R 7 0 R 10 0 R 11 0 R] /DR << /Font << /Helv 4 0 R >> >> /DA (/Helv 11 Tf 0 g) >> >>",
         2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
         3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 400] /Annots [5 0 R 6 0 R 8 0 R 9 0 R 10 0 R 11 0 R] /Resources << /Font << /Helv 4 0 R >> >> >>",
         4: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
         5: b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (nom) /TU (Nom complet) /Rect [20 350 300 370] /DA (/Helv 11 Tf 0 g) /F 4 /P 3 0 R >>",
         6: b"<< /Type /Annot /Subtype /Widget /FT /Btn /T (accord) /Rect [20 300 40 320] /V /Off /AS /Off /F 4 /P 3 0 R /AP << /N << /Oui 12 0 R /Off 12 0 R >> >> >>",
         7: b"<< /FT /Btn /Ff 49152 /T (civilite) /V /Off /Kids [8 0 R 9 0 R] >>",
         8: b"<< /Type /Annot /Subtype /Widget /Parent 7 0 R /Rect [20 260 40 280] /AS /Off /F 4 /P 3 0 R /AP << /N << /Mme 12 0 R /Off 12 0 R >> >> >>",
         9: b"<< /Type /Annot /Subtype /Widget /Parent 7 0 R /Rect [60 260 80 280] /AS /Off /F 4 /P 3 0 R /AP << /N << /M 12 0 R /Off 12 0 R >> >> >>",
         10: b"<< /Type /Annot /Subtype /Widget /FT /Ch /Ff 131072 /T (pays) /Opt [(France) (Belgique)] /V (France) /Rect [20 220 200 240] /DA (/Helv 11 Tf 0 g) /F 4 /P 3 0 R >>",
         11: b"<< /Type /Annot /Subtype /Widget /FT /Tx /Ff 1 /T (dossier) /V (A-42) /Rect [20 180 200 200] /DA (/Helv 11 Tf 0 g) /F 4 /P 3 0 R >>",
         12: ap}
    out, places = b"%PDF-1.5\n", {}
    for n, c in o.items():
        places[n] = len(out)
        out += b"%d 0 obj\n" % n + c + b"\nendobj\n"
    x = len(out)
    return out + b"xref\n0 13\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % places[n] for n in o) + b"trailer\n<< /Size 13 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % x
