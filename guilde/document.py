"""Fabriquer un document Word, Excel ou PDF à partir d'un texte Markdown (ou d'un tableau CSV), sans autre bibliothèque.

L'agent écrit ce qu'il sait écrire ; le programme s'occupe de la mise en page. Dans un classeur, les nombres sont de vrais
nombres, et un total juste devient une formule. Un texte n'est jamais pris pour une formule, sauf quelques fonctions sûres.
"""

import re
import zipfile
import zlib
from dataclasses import dataclass, field
from datetime import date
from io import BytesIO
from xml.sax.saxutils import escape

from . import tableaux

FORMATS = ("docx", "xlsx", "pdf")
CONTENU_MAX = 400_000


# --- le Markdown, en blocs --------------------------------------------------------------------

@dataclass
class Bloc:
    genre: str                       # titre, texte, puce, numero, tableau, code, citation, trait
    texte: str = ""
    niveau: int = 0                  # du titre, ou de la liste
    lignes: list = field(default_factory=list)
    rang: int = 0                    # numéro affiché d'une liste numérotée
    tableau: object = None


def blocs(md: str) -> list[Bloc]:
    out, lignes, i, para = [], md.replace("\r\n", "\n").replace("\t", "    ").split("\n"), 0, []

    def finir():
        if para:
            out.append(Bloc("texte", " ".join(x.strip() for x in para)))
            para.clear()
    if lignes and lignes[0].strip() == "---" and "---" in (l.strip() for l in lignes[1:30]):
        lignes = lignes[next(j for j, l in enumerate(lignes[1:30], 1) if l.strip() == "---") + 1:]        # en-tête YAML
    while i < len(lignes):
        l, s = lignes[i], lignes[i].strip()
        if s.startswith(("```", "~~~")):
            finir()
            fin, code = s[:3], []
            i += 1
            while i < len(lignes) and not lignes[i].strip().startswith(fin):
                code.append(lignes[i])
                i += 1
            out.append(Bloc("code", lignes=code))
        elif "|" in s and i + 1 < len(lignes) and (t := tableaux.markdown("\n".join(lignes[i:i + 2]))):
            finir()
            j = i + 2
            while j < len(lignes) and "|" in lignes[j] and lignes[j].strip():
                j += 1
            t = tableaux.markdown("\n".join(lignes[i:j]))[0]
            t.titre = next((b.texte for b in reversed(out) if b.genre == "titre"), "")
            out.append(Bloc("tableau", tableau=tableaux.verifier(t)))
            i = j - 1
        elif m := re.match(r"(#{1,6})\s+(.+?)\s*#*$", s):
            finir()
            out.append(Bloc("titre", m[2], len(m[1])))
        elif re.fullmatch(r"([-*_])(\s*\1){2,}", s):
            finir()
            out.append(Bloc("trait"))
        elif m := re.match(r"(\s*)(?:([-*+•])|(\d{1,3})[.)])\s+(.*)$", l):
            finir()
            niveau = min(3, len(m[1]) // 2)
            texte = re.sub(r"^\[ \]\s*", "☐ ", re.sub(r"^\[[xX]\]\s*", "☑ ", m[4]))
            out.append(Bloc("numero" if m[3] else "puce", texte, niveau, rang=int(m[3] or 0)))
        elif s.startswith(">"):
            finir()
            if out and out[-1].genre == "citation" and lignes[i - 1].strip().startswith(">"):
                out[-1].texte += " " + s.lstrip("> ")
            else:
                out.append(Bloc("citation", s.lstrip("> ")))
        elif not s:
            finir()
        elif not para and out and out[-1].genre in ("puce", "numero") and l.startswith("  ") and i and lignes[i - 1].strip():
            out[-1].texte += " " + s                       # suite d'un point de liste
        else:
            para.append(l)
            if l.endswith("  ") or s.endswith("\\") or re.search(r"<br\s*/?>$", s):
                para[-1] = re.sub(r"(\\|<br\s*/?>)$", "", s)
                finir()
        i += 1
    finir()
    return out


_MARQUES = re.compile(r"(\*\*\*[^*]{1,600}\*\*\*|\*\*.{1,600}?\*\*|__.{1,600}?__|`[^`]{1,600}`|(?<![\w*])\*[^*\s][^*]{0,600}\*(?!\w)|"
                      r"(?<!\w)_[^_\s][^_]{0,600}_(?!\w)|!?\[[^\[\]]{0,300}\]\([^()\s]{1,600}\))")       # longueurs bornées : un texte piégé ne bloque rien


def morceaux(texte: str) -> list[tuple[str, str]]:
    """Le texte en morceaux (texte, style) ; style : lettres parmi g(ras), i(talique), c(ode)."""
    out = []
    for m in _MARQUES.split(re.sub(r"<br\s*/?>", " ", texte)):
        if not m:
            continue
        if not _MARQUES.fullmatch(m):
            out.append((re.sub(r"\\([*_`#|\[\]\\])", r"\1", m), ""))
        elif m.startswith("***"):
            out.append((m[3:-3], "gi"))
        elif m.startswith(("**", "__")):
            out += [(t, "g" + s) for t, s in morceaux(m[2:-2])]
        elif m.startswith("`"):
            out.append((m[1:-1], "c"))
        elif m.startswith(("[", "!")):
            nom, lien = re.match(r"!?\[([^\]]*)\]\(([^)]+)\)", m).groups()
            out.append((nom if not nom or lien in nom or m.startswith("!") else f"{nom} ({lien.removeprefix('mailto:')})", "") if nom else (lien, ""))
        else:
            out.append((m[1:-1], "i"))
    return out


def brut(texte: str) -> str:
    return "".join(t for t, _ in morceaux(texte))


def _colonnes_a_droite(lignes: list[list[str]]) -> set[int]:
    """Les colonnes de nombres, alignées à droite."""
    out = set()
    for c in range(max(len(l) for l in lignes)):
        v = [l[c] for l in lignes[1:] if c < len(l) and tableaux.propre(l[c]) not in tableaux._VIDES]
        if v and sum(tableaux.nombre(x) is not None for x in v) * 2 > len(v):
            out.add(c)
    return out


def _est_total(ligne: list[str]) -> bool:
    return any(tableaux._TOTAL.match(tableaux.simple(tableaux.propre(c))) for c in ligne[:2])


def _xml(t: str) -> str:
    return escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ud800-\udfff]", "", t), {'"': "&quot;"})


def _zip(parties: dict[str, str]) -> bytes:
    f = BytesIO()
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        for nom, x in parties.items():
            z.writestr(zipfile.ZipInfo(nom, (2026, 1, 1, 0, 0, 0)), '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + x, zipfile.ZIP_DEFLATED)
    return f.getvalue()


_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PREL = "http://schemas.openxmlformats.org/package/2006/relationships"
_CT = "http://schemas.openxmlformats.org/package/2006/content-types"


# --- Word --------------------------------------------------------------------------------------

_WNS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _runs(texte: str, gras: bool = False) -> str:
    out = []
    for t, s in morceaux(texte):
        p = ("<w:rFonts w:ascii=\"Consolas\" w:hAnsi=\"Consolas\" w:cs=\"Consolas\"/>" if "c" in s else "") + ("<w:b/>" if "g" in s or gras else "") + ("<w:i/>" if "i" in s else "")
        out.append(f"<w:r>{f'<w:rPr>{p}</w:rPr>' if p else ''}<w:t xml:space=\"preserve\">{_xml(t)}</w:t></w:r>")
    return "".join(out)


def _p(texte: str, style: str = "", props: str = "", gras: bool = False) -> str:
    pp = (f'<w:pStyle w:val="{style}"/>' if style else "") + props
    return f"<w:p>{f'<w:pPr>{pp}</w:pPr>' if pp else ''}{_runs(texte, gras)}</w:p>"


def _table_word(t) -> str:
    n, droite = max(len(l) for l in t.lignes), _colonnes_a_droite(t.lignes)
    poids = [max(6, min(45, max(len(brut(l[c])) for l in t.lignes if c < len(l)) if any(c < len(l) for l in t.lignes) else 6)) for c in range(n)]
    larg = [round(9070 * p / sum(poids)) for p in poids]
    bords = "".join(f'<w:{b} w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>' for b in ("top", "left", "bottom", "right", "insideH", "insideV"))
    x = [f'<w:tbl><w:tblPr><w:tblW w:w="{sum(larg)}" w:type="dxa"/><w:tblBorders>{bords}</w:tblBorders><w:tblLayout w:type="fixed"/>'
         '<w:tblCellMar><w:top w:w="50" w:type="dxa"/><w:left w:w="100" w:type="dxa"/><w:bottom w:w="50" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar>'
         f'</w:tblPr><w:tblGrid>{"".join(f"<w:gridCol w:w=\"{l}\"/>" for l in larg)}</w:tblGrid>']
    for i, l in enumerate(t.lignes):
        x.append("<w:tr><w:trPr><w:cantSplit/>" + ("<w:tblHeader/>" if i == 0 else "") + "</w:trPr>")
        for c in range(n):
            fond = '<w:shd w:val="clear" w:color="auto" w:fill="EDEDED"/>' if i == 0 else ""
            x.append(f'<w:tc><w:tcPr><w:tcW w:w="{larg[c]}" w:type="dxa"/>{fond}</w:tcPr>'
                     + _p(l[c] if c < len(l) else "", "", '<w:spacing w:before="0" w:after="0"/>' + ('<w:jc w:val="right"/>' if c in droite else ""),
                          i == 0 or _est_total(l)) + "</w:tc>")
        x.append("</w:tr>")
    return "".join(x) + '</w:tbl><w:p><w:pPr><w:spacing w:before="0" w:after="60"/></w:pPr></w:p>'


def docx(md: str) -> bytes:
    corps, listes, prec = [], 0, None
    for b in blocs(md):
        if b.genre == "titre":
            corps.append(_p(b.texte, "Title" if b.niveau == 1 and not corps else f"Heading{min(4, b.niveau)}"))
        elif b.genre in ("puce", "numero"):
            if b.genre == "numero" and b.niveau == 0 and (prec is None or prec.genre not in ("puce", "numero") or b.rang == 1) or listes == 0 and b.genre == "numero":
                listes += 1
            num = 1 if b.genre == "puce" else 1 + listes
            corps.append(_p(b.texte, "ListParagraph", f'<w:numPr><w:ilvl w:val="{b.niveau}"/><w:numId w:val="{num}"/></w:numPr>'))
        elif b.genre == "tableau":
            corps.append(_table_word(b.tableau))
        elif b.genre == "code":
            corps += [f'<w:p><w:pPr><w:pStyle w:val="Code"/></w:pPr><w:r><w:t xml:space="preserve">{_xml(l)}</w:t></w:r></w:p>' for l in b.lignes]
        elif b.genre == "trait":
            corps.append('<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="BFBFBF"/></w:pBdr></w:pPr></w:p>')
        else:
            corps.append(_p(b.texte, "Quote" if b.genre == "citation" else ""))
        prec = b
    puces = "".join(f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="{"•–•–"[i]}"/><w:lvlJc w:val="left"/>'
                    f'<w:pPr><w:ind w:left="{360 * (i + 1)}" w:hanging="260"/></w:pPr></w:lvl>' for i in range(4))
    nums = "".join(f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{("decimal", "lowerLetter", "lowerRoman", "decimal")[i]}"/><w:lvlText w:val="%{i + 1}."/>'
                   f'<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="{360 * (i + 1)}" w:hanging="360"/></w:pPr></w:lvl>' for i in range(4))
    numerotation = (f'<w:numbering {_WNS}><w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/>{puces}</w:abstractNum>'
                    f'<w:abstractNum w:abstractNumId="1"><w:multiLevelType w:val="hybridMultilevel"/>{nums}</w:abstractNum>'
                    '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
                    + "".join(f'<w:num w:numId="{2 + k}"><w:abstractNumId w:val="1"/>' + "".join(
                        f'<w:lvlOverride w:ilvl="{i}"><w:startOverride w:val="1"/></w:lvlOverride>' for i in range(4)) + "</w:num>" for k in range(listes))
                    + "</w:numbering>")

    def style(ident, nom, p="", r="", genre="paragraph"):
        return (f'<w:style w:type="{genre}" w:styleId="{ident}"><w:name w:val="{nom}"/>' + ('<w:basedOn w:val="Normal"/>' if ident != "Normal" else "")
                + ('<w:next w:val="Normal"/>' if nom.startswith(("heading", "Title")) else "") + '<w:qFormat/>'
                + (f"<w:pPr>{p}</w:pPr>" if p else "") + (f"<w:rPr>{r}</w:rPr>" if r else "") + "</w:style>")
    styles = (f'<w:styles {_WNS}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Calibri" w:cs="Calibri"/>'
              '<w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="fr-FR"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
              + style("Normal", "Normal").replace('w:type="paragraph"', 'w:type="paragraph" w:default="1"')
              + style("Title", "Title", '<w:spacing w:before="0" w:after="240"/>', '<w:b/><w:sz w:val="40"/>')
              + "".join(style(f"Heading{n}", f"heading {n}", f'<w:keepNext/><w:spacing w:before="{av}" w:after="100"/><w:outlineLvl w:val="{n - 1}"/>',
                              f'<w:b/><w:sz w:val="{t}"/>') for n, av, t in ((1, 320, 32), (2, 280, 28), (3, 220, 24), (4, 180, 22)))
              + style("ListParagraph", "List Paragraph", '<w:spacing w:after="60"/>')
              + style("Quote", "Quote", '<w:ind w:left="500" w:right="500"/>', '<w:i/><w:color w:val="404040"/>')
              + style("Code", "Code", '<w:shd w:val="clear" w:color="auto" w:fill="F5F5F5"/><w:spacing w:after="0" w:line="240" w:lineRule="auto"/>',
                      '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/><w:sz w:val="19"/>') + "</w:styles>")
    doc = (f'<w:document {_WNS} xmlns:r="{_REL}"><w:body>{"".join(corps) or "<w:p/>"}<w:sectPr><w:footerReference w:type="default" r:id="rId3"/><w:pgSz w:w="11906" w:h="16838"/>'
           '<w:pgMar w:top="1418" w:right="1418" w:bottom="1418" w:left="1418" w:header="709" w:footer="709" w:gutter="0"/></w:sectPr></w:body></w:document>')
    pied = (f'<w:ftr {_WNS}><w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>1</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:ftr>')
    w = "application/vnd.openxmlformats-officedocument.wordprocessingml."
    return _zip({
        "[Content_Types].xml": f'<Types xmlns="{_CT}"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                               f'<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="{w}document.main+xml"/>'
                               f'<Override PartName="/word/styles.xml" ContentType="{w}styles+xml"/><Override PartName="/word/numbering.xml" ContentType="{w}numbering+xml"/>'
                               f'<Override PartName="/word/footer1.xml" ContentType="{w}footer+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{_PREL}"><Relationship Id="rId1" Type="{_REL}/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml": doc, "word/styles.xml": styles, "word/numbering.xml": numerotation, "word/footer1.xml": pied,
        "word/_rels/document.xml.rels": f'<Relationships xmlns="{_PREL}"><Relationship Id="rId1" Type="{_REL}/styles" Target="styles.xml"/>'
                                        f'<Relationship Id="rId2" Type="{_REL}/numbering" Target="numbering.xml"/><Relationship Id="rId3" Type="{_REL}/footer" Target="footer1.xml"/></Relationships>',
    })


# --- Excel --------------------------------------------------------------------------------------

_FONCTIONS = {"SOMME": "SUM", "MOYENNE": "AVERAGE", "MIN": "MIN", "MAX": "MAX", "ARRONDI": "ROUND", "SI": "IF", "NB": "COUNT", "NBVAL": "COUNTA", "ABS": "ABS",
              "SUM": "SUM", "AVERAGE": "AVERAGE", "ROUND": "ROUND", "IF": "IF", "COUNT": "COUNT", "COUNTA": "COUNTA"}
# styles : 0 normal, puis par format (nombre, €, %, date, décimal), chacun en normal et en gras
_FORMATS = ["General", "#,##0", "#,##0.00", '#,##0\\ "€"', '#,##0.00\\ "€"', "0%", "0.0%", "dd/mm/yyyy", '#,##0.00\\ "$"', '#,##0.00\\ "£"']


def lettre(c: int) -> str:
    t = ""
    c += 1
    while c:
        c, r = divmod(c - 1, 26)
        t = chr(65 + r) + t
    return t


def formule(t: str) -> str | None:
    """« =SOMME(B2:B5) » en formule Excel, seulement avec des fonctions sûres ; sinon None (elle reste un texte)."""
    f = t[1:].strip()
    if len(f) > 500 or not re.fullmatch(r"[A-Za-z0-9$:;,.+\-*/()<>= %]+", f):
        return None
    mots = re.findall(r"[A-Za-z]+(?=\s*\()", f)
    if any(m.upper() not in _FONCTIONS for m in mots) or f.count("(") != f.count(")"):
        return None
    reste = re.sub(r"[A-Za-z]+(?=\s*\()|\$?[A-Za-z]{1,3}\$?\d{1,6}", "", f)
    if re.search(r"[A-Za-z]", reste):
        return None
    f = re.sub(r"[A-Za-z]+(?=\s*\()", lambda m: _FONCTIONS[m[0].upper()], f)
    return re.sub(r"(?<=\d),(?=\d)", ".", f).replace(";", ",") if ";" in f else f


def _date(t: str) -> int | None:
    m = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", t) or re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
    if not m:
        return None
    a, mo, j = (int(x) for x in (m.groups() if "-" in t else reversed(m.groups())))
    try:
        d = date(a, mo, j)
    except ValueError:
        return None
    return (d - date(1899, 12, 30)).days if d >= date(1900, 3, 1) else None


def _cellule(ref: str, brute: str, gras: bool, addition: str | None, douteux: list) -> str:
    t, g = brut(brute).strip(), len(_FORMATS) if gras else 0
    if not t:
        return f'<c r="{ref}" s="{g}"/>' if gras else ""
    if t.startswith("=") and (f := formule(t)):
        return f'<c r="{ref}" s="{g + 2}"><f>{_xml(f)}</f></c>'
    if (j := _date(t)) is not None:
        return f'<c r="{ref}" s="{g + 7}"><v>{j}</v></c>'
    n = tableaux.nombre(t)
    chiffres = re.sub(r"\D", "", t)
    if n is not None and n.autre is not None:
        douteux.append(t)
    elif n is not None and chiffres and not re.match(r"[-+]?0\d", t) and not t.startswith("+") and len(chiffres) <= 15 and n.unite in ("", "€", "$", "£", "%"):
        v, dec = n.valeur, n.decimales
        s = {"€": 4 if dec else 3, "$": 8, "£": 9, "%": 6 if dec else 5}.get(n.unite, 2 if dec else 1 if re.search(r"\d\s\d{3}", t) else 0)
        v = v / 100 if n.unite == "%" else v
        return f'<c r="{ref}" s="{g + s}">{f"<f>{addition}</f>" if addition else ""}<v>{v}</v></c>'
    return f'<c r="{ref}" s="{g}" t="inlineStr"><is><t xml:space="preserve">{_xml(t[:32000])}</t></is></c>'


def _plage(col: str, lignes: tuple[int, ...]) -> str:
    out, debut = [], None
    for i, l in enumerate(lignes):
        debut = l if debut is None else debut
        if i + 1 == len(lignes) or lignes[i + 1] != l + 1:
            out.append(f"{col}{debut + 1}" + (f":{col}{l + 1}" if l != debut else ""))
            debut = None
    return f"SUM({','.join(out)})"


def xlsx(tabs: list) -> tuple[bytes, list[str]]:
    """Un onglet par tableau. Rend aussi les cellules laissées en texte parce que leur nombre a deux lectures."""
    ns, feuilles, noms, douteux = "http://schemas.openxmlformats.org/spreadsheetml/2006/main", {}, [], []
    for k, t in enumerate(tabs, 1):
        nom = re.sub(r"[\[\]:*?/\\']", " ", brut(t.titre)).strip()[:28] or f"Tableau {k}"
        while nom.lower() in (x.lower() for x in noms):
            nom = f"{nom[:26]} {k}"
        noms.append(nom)
        n = max(len(l) for l in t.lignes)
        rangs = []
        for i, l in enumerate(t.lignes):
            gras = i == 0 or _est_total(l)
            cs = "".join(_cellule(f"{lettre(c)}{i + 1}", v, gras, _plage(lettre(c), t.sommes[(i, c)]) if (i, c) in t.sommes else None, douteux) for c, v in enumerate(l))
            rangs.append(f'<row r="{i + 1}">{cs}</row>')
        cols = "".join(f'<col min="{c + 1}" max="{c + 1}" width="{max(9, min(60, max((len(brut(l[c])) for l in t.lignes if c < len(l)), default=9) + 3))}" customWidth="1"/>' for c in range(n))
        feuilles[f"xl/worksheets/sheet{k}.xml"] = (
            f'<worksheet xmlns="{ns}"><sheetViews><sheetView workbookViewId="0"{" tabSelected=\"1\"" if k == 1 else ""}><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
            f'<cols>{cols}</cols><sheetData>{"".join(rangs)}</sheetData></worksheet>')
    perso = "".join(f'<numFmt numFmtId="{170 + i}" formatCode="{_xml(f)}"/>' for i, f in enumerate(_FORMATS) if i)
    xf = "".join(f'<xf numFmtId="{170 + i if i else 0}" fontId="{g}" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1"/>' for g in (0, 1) for i in range(len(_FORMATS)))
    police = '<sz val="11"/><name val="Calibri"/><family val="2"/>'
    styles = (f'<styleSheet xmlns="{ns}"><numFmts count="{len(_FORMATS) - 1}">{perso}</numFmts><fonts count="2"><font>{police}</font><font><b/>{police}</font></fonts>'
              '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
              '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              f'<cellXfs count="{2 * len(_FORMATS)}">{xf}</cellXfs></styleSheet>')
    s = "application/vnd.openxmlformats-officedocument.spreadsheetml."
    return _zip({
        "[Content_Types].xml": f'<Types xmlns="{_CT}"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                               f'<Override PartName="/xl/workbook.xml" ContentType="{s}sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="{s}styles+xml"/>'
                               + "".join(f'<Override PartName="/{f}" ContentType="{s}worksheet+xml"/>' for f in feuilles) + "</Types>",
        "_rels/.rels": f'<Relationships xmlns="{_PREL}"><Relationship Id="rId1" Type="{_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<workbook xmlns="{ns}" xmlns:r="{_REL}"><sheets>' + "".join(f'<sheet name="{_xml(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(noms, 1))
                           + '</sheets><calcPr fullCalcOnLoad="1"/></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{_PREL}">' + "".join(f'<Relationship Id="rId{i}" Type="{_REL}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(noms) + 1))
                                      + f'<Relationship Id="rId{len(noms) + 1}" Type="{_REL}/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": styles, **feuilles}), douteux


# --- PDF ---------------------------------------------------------------------------------------

def _larg(t: str) -> list[int]:
    return [int(x) for x in t.split()]


_NORMAL = _larg("278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 278 278 584 584 584 556 1015 "
                "667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 667 778 722 667 611 722 667 944 667 667 611 278 278 278 469 556 333 "
                "556 556 500 556 556 278 556 556 222 222 500 222 833 556 556 556 556 333 500 278 556 500 722 500 500 500 334 260 334 584")
_GRAS = _larg("278 333 474 556 556 889 722 238 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 333 333 584 584 584 611 975 "
              "722 722 722 722 667 611 778 722 278 556 722 611 833 722 778 667 778 722 667 611 722 667 944 667 667 611 333 278 333 584 556 333 "
              "556 611 556 611 556 333 611 611 278 278 556 278 889 611 611 611 611 389 556 333 611 556 778 556 556 500 389 280 389 584")
_AUTRES = {"’": 222, "‘": 222, "“": 333, "”": 333, "„": 333, "•": 350, "—": 1000, "…": 1000, "œ": 944, "Œ": 1000, "™": 1000, "\xa0": 278, "°": 400, "·": 278,
           "Æ": 1000, "æ": 889, "×": 584, "±": 584, "÷": 584, "©": 737, "®": 737, "²": 333, "³": 333, "¹": 333, "½": 834, "¼": 834, "¾": 834, "‹": 333, "›": 333,
           "¿": 611, "¡": 333, "ß": 611, "º": 365, "ª": 370}
_REMPLACES = {"→": "->", "←": "<-", "⇒": "=>", "≥": ">=", "≤": "<=", "≠": "!=", "≈": "env. ", "−": "-", "‑": "-", "‐": "-", "\u202f": "\xa0", "\u2009": "\xa0", "☐": "[ ]", "☑": "[x]",
              "✓": "oui", "✔": "oui", "✅": "oui", "✗": "non", "✘": "non", "❌": "non", "⚠": "!", "\ufe0f": "", "\u200b": "", "₂": "2", "₃": "3", "▪": "•", "●": "•"}
_ASCII = {}


def _largeur(t: str, taille: float, gras: bool) -> float:
    import unicodedata
    table, total = _GRAS if gras else _NORMAL, 0
    for c in t:
        o = ord(c)
        if not 32 <= o < 127:
            if c in _AUTRES:
                total += _AUTRES[c]
                continue
            b = _ASCII.get(c) or _ASCII.setdefault(c, unicodedata.normalize("NFD", c)[0])
            o = ord(b) if 32 <= ord(b) < 127 else 48
        total += table[o - 32]
    return total * taille / 1000


class _Pdf:
    L, H, MARGE = 595.28, 841.89, 56.0

    def __init__(self):
        self.pages: list[list[str]] = []
        self.manques: set[str] = set()
        self.nouvelle()

    def nouvelle(self) -> None:
        self.pages.append([])
        self.y = self.H - self.MARGE

    def place(self, h: float) -> None:
        if self.y - h < self.MARGE + 14 and self.pages[-1]:
            self.nouvelle()

    def lisible(self, t: str) -> str:
        out = []
        for c in t:
            c = _REMPLACES.get(c, c)
            try:
                c.encode("cp1252")
            except UnicodeEncodeError:
                self.manques.add(c)
                c = "?"
            out.append(c)
        return "".join(out)

    def ecrire(self, x: float, y: float, t: str, taille: float, style: str = "") -> None:
        police = "F5" if "c" in style else {(False, False): "F1", (True, False): "F2", (False, True): "F3", (True, True): "F4"}[("g" in style, "i" in style)]
        code = t.encode("cp1252", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)").decode("latin-1")
        self.pages[-1].append(f"BT /{police} {taille:g} Tf {x:.2f} {y:.2f} Td ({code}) Tj ET")

    def mesurer(self, t: str, taille: float, style: str) -> float:
        return len(t) * 0.6 * taille if "c" in style else _largeur(t, taille, "g" in style)

    def couper(self, texte: str, largeur: float, taille: float, gras: bool = False) -> list[list[tuple[str, str]]]:
        """Le texte coupé en lignes qui tiennent dans la largeur ; chaque ligne : [(texte, style)…]."""
        lignes, ligne, reste = [], [], largeur
        for t, s in morceaux(texte):
            s = s + "g" if gras and "g" not in s else s
            for mot in re.findall(r"[ ]+|[^ ]{1,120}", self.lisible(t)):
                while mot:
                    w = self.mesurer(mot, taille, s)
                    if w <= reste:
                        ligne.append((mot, s))
                        reste -= w
                        break
                    if mot.isspace():
                        break
                    if ligne and any(m.strip() for m, _ in ligne):
                        lignes.append(ligne)
                        ligne, reste = [], largeur
                        continue
                    n = max(1, next((k for k in range(len(mot), 0, -1) if self.mesurer(mot[:k], taille, s) <= largeur), 1))      # un mot plus long que la ligne
                    lignes.append([(mot[:n], s)])
                    mot = mot[n:]
                    ligne, reste = [], largeur
        return lignes + [ligne] if ligne or not lignes else lignes

    def ligne(self, x: float, y: float, morceaux_: list, taille: float) -> None:
        groupe, style = "", None
        for t, s in [*morceaux_, ("", None)]:
            if s != style and groupe:
                self.ecrire(x, y, groupe, taille, style)
                x += self.mesurer(groupe, taille, style)
                groupe = ""
            style = s
            groupe += t

    def paragraphe(self, texte: str, taille: float = 10.5, retrait: float = 0, gras: bool = False, avant: float = 0, apres: float = 6, puce: str = "") -> None:
        h = taille * 1.38
        lignes = self.couper(texte, self.L - 2 * self.MARGE - retrait, taille, gras)
        if self.pages[-1]:
            self.y -= avant
        self.place(h * min(2, len(lignes)) + (30 if gras else 0))         # un titre ne reste pas seul en bas de page
        for i, l in enumerate(lignes):
            self.place(h)
            self.y -= h
            if puce and i == 0:
                self.ecrire(self.MARGE + retrait - 6 - self.mesurer(puce, taille, ""), self.y, puce, taille)
            self.ligne(self.MARGE + retrait, self.y, l, taille)
        self.y -= apres

    def table(self, t) -> None:
        n, droite, taille, bord = max(len(l) for l in t.lignes), _colonnes_a_droite(t.lignes), 9.0 if max(len(l) for l in t.lignes) <= 6 else 7.5, 4.0
        total = self.L - 2 * self.MARGE
        lignes = [l + [""] * (n - len(l)) for l in t.lignes]
        voulu = [max(self.mesurer(self.lisible(brut(l[c])), taille, "g") for l in lignes) + 2 * bord + 1 for c in range(n)]
        mini = [min(voulu[c], max(max(self.mesurer(m, taille, "g") for l in lignes for m in (self.lisible(brut(l[c])).split(" ") or [""])) + 2 * bord + 1, 24)) for c in range(n)]
        if sum(voulu) <= total:
            larg = [v + (total - sum(voulu)) * v / sum(voulu) for v in voulu]
        elif sum(mini) >= total:
            larg = [m * total / sum(mini) for m in mini]
        else:
            libre, envie = total - sum(mini), [v - m for v, m in zip(voulu, mini)]
            larg = [m + libre * e / sum(envie) for m, e in zip(mini, envie)]

        def rangee(l, entete=False):
            gras = entete or _est_total(l)
            cellules = [self.couper(v, larg[c] - 2 * bord, taille, gras) for c, v in enumerate(l)]
            pas = taille * 1.3
            faits, plus = 0, max(len(c) for c in cellules)
            while faits < plus:
                libre = int((self.y - self.MARGE - 14 - 2 * bord) // pas)
                if libre < min(plus - faits, 3) or (libre < plus - faits <= 40):         # une rangée ne se coupe que si elle dépasse une page
                    self.nouvelle()
                    if not entete:
                        rangee(lignes[0], True)
                    continue
                k = min(libre, plus - faits)
                h, x = k * pas + 2 * bord, self.MARGE
                for c, contenu in enumerate(cellules):
                    self.pages[-1].append((f"0.93 g {x:.2f} {self.y - h:.2f} {larg[c]:.2f} {h:.2f} re f 0 g " if entete else "") + f"0.75 G 0.5 w {x:.2f} {self.y - h:.2f} {larg[c]:.2f} {h:.2f} re S")
                    for i, morceau in enumerate(contenu[faits:faits + k]):
                        while morceau and morceau[-1][0].isspace():
                            morceau = morceau[:-1]
                        dx = larg[c] - bord - sum(self.mesurer(a, taille, s) for a, s in morceau) if c in droite else bord
                        self.ligne(x + dx, self.y - bord - (i + 1) * pas + taille * 0.3, morceau, taille)
                    x += larg[c]
                self.y -= h
                faits += k
        self.y -= 2
        for i, l in enumerate(lignes):
            rangee(l, i == 0)
        self.y -= 12

    def rendre(self, titre: str) -> bytes:
        objets: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R /Lang (fr-FR) >>", b""]
        polices = " ".join(f"/F{i} {2 + i} 0 R" for i in range(1, 6))
        for p in ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique", "Courier"):
            objets.append(f"<< /Type /Font /Subtype /Type1 /BaseFont /{p} /Encoding /WinAnsiEncoding >>".encode())
        objets.append(b"<< /Title <" + titre.encode("utf-16-be", "replace").join((b"\xfe\xff", b"")).hex().encode() + b"> /Producer (Flamou) >>")
        enfants = []
        for i, contenu in enumerate(self.pages, 1):
            if len(self.pages) > 1:
                pied = f"{i} / {len(self.pages)}"
                contenu = [*contenu, f"BT /F1 8 Tf {(self.L - _largeur(pied, 8, False)) / 2:.2f} 30 Td ({pied}) Tj ET"]
            flux = zlib.compress("\n".join(contenu).encode("latin-1"))
            enfants.append(len(objets) + 1)
            objets.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.L} {self.H}] /Resources << /Font << {polices} >> >> /Contents {len(objets) + 2} 0 R >>".encode())
            objets.append(f"<< /Length {len(flux)} /Filter /FlateDecode >>\nstream\n".encode() + flux + b"\nendstream")
        objets[1] = f"<< /Type /Pages /Count {len(enfants)} /Kids [{' '.join(f'{e} 0 R' for e in enfants)}] >>".encode()
        out, places = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
        for i, o in enumerate(objets, 1):
            places.append(len(out))
            out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
        x = len(out)
        out += f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{p:010d} 00000 n \n".encode() for p in places)
        out += f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R /Info 8 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()
        return bytes(out)


def pdf(md: str) -> tuple[bytes, list[str]]:
    """Rend aussi les caractères que la police du PDF n'a pas (remplacés par « ? »)."""
    d, titre, tailles = _Pdf(), "", {1: 20, 2: 15, 3: 12.5}
    for b in blocs(md):
        if b.genre == "titre":
            titre = titre or brut(b.texte)
            d.paragraphe(b.texte, tailles.get(b.niveau, 11), gras=True, avant=14, apres=6)
        elif b.genre in ("puce", "numero"):
            d.paragraphe(b.texte, retrait=18 * (b.niveau + 1), apres=2.5, puce=f"{b.rang}." if b.genre == "numero" else "–" if b.niveau % 2 else "•")
        elif b.genre == "tableau":
            d.table(b.tableau)
        elif b.genre == "code":
            for l in b.lignes or [""]:
                l = d.lisible(l)
                for k in range(0, max(1, len(l)), 88):
                    d.place(12)
                    d.y -= 11.5
                    d.ecrire(d.MARGE + 6, d.y, l[k:k + 88], 9, "c")
            d.y -= 8
        elif b.genre == "trait":
            d.place(14)
            d.y -= 8
            d.pages[-1].append(f"0.75 G 0.5 w {d.MARGE} {d.y:.2f} m {d.L - d.MARGE} {d.y:.2f} l S")
            d.y -= 8
        else:
            d.paragraphe(b.texte, retrait=20 if b.genre == "citation" else 0)
    lettres = {c for c in d.manques if c.isalpha()}
    if len(lettres) > 5:
        raise ValueError("ce texte a des lettres que le PDF ne sait pas écrire (" + " ".join(sorted(lettres)[:8]) + "…) : fais un .docx")
    return d.rendre(titre), sorted(d.manques)


def creer(genre: str, contenu: str, csv: bool = False, titre: str = "") -> tuple[bytes, dict]:
    """Le document, et ce qu'il faut en dire à l'agent (totaux faux, tableaux, caractères remplacés)."""
    if genre not in FORMATS:
        raise ValueError(f"format non géré : .{genre} (docx, xlsx ou pdf ; pour du texte : ecrire_fichier)")
    if not contenu.strip():
        raise ValueError("contenu vide : écris le document en Markdown (titres #, listes, tableaux), ou donne depuis=un fichier .md ou .csv")
    if len(contenu) > CONTENU_MAX:
        raise ValueError(f"contenu trop long ({len(contenu)} caractères, {CONTENU_MAX} au plus)")
    if csv:
        lignes = tableaux.lire_csv(contenu)
        tabs = [tableaux.verifier(tableaux.Tableau(lignes, titre))] if lignes else []
        if genre != "xlsx":
            large = max(map(len, lignes))
            lignes = [[c.replace("|", "\\|").replace("\n", " ") for c in l + [""] * (large - len(l))] for l in lignes]
            contenu = "\n".join([f"# {titre}\n"] * bool(titre) + ["| " + " | ".join(l) + " |" for l in (lignes[0], ["---"] * large, *lignes[1:])])
    else:
        tabs = [b.tableau for b in blocs(contenu) if b.genre == "tableau"]
    infos: dict = {}
    if genre == "xlsx":
        if not tabs:
            raise ValueError("aucun tableau dans ce contenu : un classeur demande un tableau Markdown (| A | B |) ou du CSV")
        octets, douteux = xlsx(tabs)
        infos["onglets"] = len(tabs)
        if douteux:
            infos["laisses_en_texte"] = f"{', '.join(douteux[:5])} : nombre à deux lectures. Écris 1240 ou 1,24 pour en faire un nombre."
    elif genre == "docx":
        octets = docx(contenu)
    else:
        octets, manques = pdf(contenu)
        if manques:
            infos["caracteres_remplaces"] = " ".join(manques[:12]) + " (absents de la police du PDF)"
    faux = [(f"« {brut(t.titre)} », " if t.titre else "") + f for t in tabs for f in t.faux]
    infos["_faux"], infos["_justes"], infos["_decales"] = faux[:8], sum(t.justes for t in tabs), [x for t in tabs for x in tableaux.mal_alignees(t)][:5]
    return octets, infos
