"""Calcul exact pour les agents : un modèle de langue se trompe dans les additions, le programme non.

Les expressions sont lues par la grammaire de Python mais jamais exécutées : seuls les nombres, + - * / // % **, les
comparaisons, quelques fonctions et les dates sont compris. Tout est compté en décimal (0,1 + 0,2 = 0,3).
"""

import ast
import re
import statistics
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Context, Decimal, DivisionByZero, InvalidOperation, Overflow, localcontext

LONGUEUR_MAX = 2_000
CALCULS_MAX = 40
LISTE_MAX = 100_000
JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_FRANCAIS = {"×": "*", "·": "*", "÷": "/", "−": "-", "–": "-", "^": "**", "\u00a0": " ", "\u202f": " ", "\u2009": " ", "€": "", "’": "'"}
AIDE = ("Exemples : \"1240 + 415 + 186\", \"ht = 1250,50\" puis \"ht * (1 + 20%)\", \"arrondi(ht / 3; 2)\", "
        "\"jours('2026-01-15'; '2026-03-01')\", \"date('2026-01-31') + 45\". Fonctions : somme, moyenne, mediane, min, max, nb, "
        "ecart_type, arrondi, abs, racine, jours, date. Les arguments se séparent par « ; ».")


def _plat(args) -> list:
    out = []
    for a in args:
        out += a if isinstance(a, list) else [a]
    if any(isinstance(x, date) for x in out) and not all(isinstance(x, date) for x in out):
        raise ValueError("dates et nombres mélangés")
    return out


def _non_vide(l: list) -> list:
    if not l:
        raise ValueError("aucune valeur à calculer")
    return l


def _date(x) -> date:
    if isinstance(x, date):
        return x
    t = str(x).strip()
    if m := re.fullmatch(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})", t):
        return date(int(m[3]), int(m[2]), int(m[1]))
    try:
        return date.fromisoformat(t)
    except ValueError:
        raise ValueError(f"date illisible : « {t} » (écris '2026-01-31' ou '31/01/2026')") from None


def _nombre(x) -> Decimal:
    if not isinstance(x, Decimal):
        raise ValueError("un nombre est attendu" + (" (pas une liste)" if isinstance(x, list) else ""))
    return x


def _arrondi(x, n=Decimal(0)):
    if isinstance(x, list):
        return [_arrondi(v, n) for v in x]
    n = int(_nombre(n))
    if not -20 <= n <= 20:
        raise ValueError("arrondi : entre -20 et 20 décimales")
    return _nombre(x).quantize(Decimal(1).scaleb(-n), rounding=ROUND_HALF_UP, context=Context(prec=60))


def _racine(x):
    if _nombre(x) < 0:
        raise ValueError("racine d'un nombre négatif")
    return x.sqrt()


def _ecart_type(*a):
    v = _plat(a)
    if len(v) < 2:
        raise ValueError("ecart_type : au moins deux valeurs")
    return statistics.stdev(v)


FONCTIONS = {
    "somme": lambda *a: sum(_plat(a), Decimal(0)),
    "moyenne": lambda *a: (lambda v: sum(v, Decimal(0)) / len(v))(_non_vide(_plat(a))),
    "mediane": lambda *a: statistics.median(_non_vide(_plat(a))),
    "min": lambda *a: min(_non_vide(_plat(a))), "max": lambda *a: max(_non_vide(_plat(a))),
    "nb": lambda *a: Decimal(len(_plat(a))),
    "ecart_type": _ecart_type,
    "arrondi": _arrondi,
    "abs": lambda x: [abs(v) for v in x] if isinstance(x, list) else abs(_nombre(x)),
    "racine": _racine,
    "jours": lambda a, b: Decimal((_date(b) - _date(a)).days),
    "date": _date,
}
SYNONYMES = {"sum": "somme", "mean": "moyenne", "average": "moyenne", "avg": "moyenne", "median": "mediane", "médiane": "mediane", "round": "arrondi",
             "sqrt": "racine", "len": "nb", "count": "nb", "nombre": "nb", "stdev": "ecart_type", "écart_type": "ecart_type"}


def _virgules(t: str) -> None:
    """Dans une fonction ou une liste, « 1,2 » veut-il dire 1,2 ou 1 et 2 ? Sans « ; » à ce niveau, impossible à savoir : on demande."""
    pile = [["", False]]                  # [texte à ce niveau, est-ce une fonction ou une liste ?]
    for i, c in enumerate(t):
        if c in "([":
            pile.append(["", c == "[" or bool(re.search(r"\w\s*$", t[:i][-40:]))])
        elif c in ")]" and len(pile) > 1:
            dedans, liste = pile.pop()
            if liste and ";" not in dedans and re.search(r"\d,\d", dedans):
                raise ValueError("virgule ambiguë : sépare les valeurs par « ; » (ex. max(1,5; 2)), la virgule est pour les décimales")
            pile[-1][0] += "x"
        else:
            pile[-1][0] += c


def _preparer(t: str) -> str:
    """L'écriture française vers celle de Python : 1 240,50 → 1240.50 ; 20% → (20/100) ; f(a; b) → f(a, b)."""
    morceaux = re.split(r"('[^']*'|\"[^\"]*\"|\[[^\]]*\])", t)      # textes et [colonnes] : intouchés
    for i in range(0, len(morceaux), 2):
        m = morceaux[i]
        for a, b in _FRANCAIS.items():
            m = m.replace(a, b)
        m = re.sub(r"(?<![\w.,])(\d{1,3})((?: \d{3})+)(?!\d)", lambda x: x[1] + x[2].replace(" ", ""), m)
        morceaux[i] = m
    _virgules("".join(morceaux[::2]))
    for i in range(0, len(morceaux), 2):
        m = re.sub(r"(?<=\d),(?=\d)", ".", morceaux[i])
        # « 100 + 20% » : 100,2 ou 120 ? Mais (1 + 20%) et 5% + 3% n'ont qu'un sens.
        if any(not re.search(r"(?:(?<![\w.])1|%|[(*/;=]|^)\s*$", m[:x.start()]) for x in re.finditer(r"[+-]\s*[\d.]+\s*%(?!\s*[\w(.])", m)):
            raise ValueError("« + 20% » est ambigu : écris « * (1 + 20/100) » pour augmenter de 20 %")
        m = re.sub(r"(\d+(?:\.\d+)?)\s*%(?!\s*[\w(.])", r"(\1/100)", m)
        morceaux[i] = m.replace(";", ", ")          # avec une espace : relue, « 2, 3 » ne devient pas 2,3
    return "".join(morceaux)


class _Calculette:
    def __init__(self, noms: dict):
        self.noms = noms

    def __call__(self, n):
        methode = getattr(self, "_" + type(n).__name__, None)
        if methode is None:
            raise ValueError("écriture non comprise. " + AIDE)
        return methode(n)

    def _Expression(self, n):
        return self(n.body)

    def _Constant(self, n):
        if isinstance(n.value, bool) or not isinstance(n.value, (int, str, Decimal, float)):
            raise ValueError("écriture non comprise. " + AIDE)
        return n.value if isinstance(n.value, str) else Decimal(str(n.value))

    def _Name(self, n):
        for cle, v in self.noms.items():
            if cle.casefold() == n.id.casefold():
                return v
        connus = ", ".join(self.noms) or "aucun"
        raise ValueError(f"nom inconnu : {n.id} (noms connus : {connus})")

    def _List(self, n):
        return [self(x) for x in n.elts]

    _Tuple = _List

    def _UnaryOp(self, n):
        v = self(n.operand)
        if not isinstance(n.op, (ast.USub, ast.UAdd)):
            raise ValueError("écriture non comprise. " + AIDE)
        s = -1 if isinstance(n.op, ast.USub) else 1
        return [s * _nombre(x) for x in v] if isinstance(v, list) else s * _nombre(v)

    def _BinOp(self, n):
        a, b = self(n.left), self(n.right)
        if isinstance(a, list) or isinstance(b, list):          # colonne par colonne : [Prix] * [Quantité]
            taille = len(a if isinstance(a, list) else b)
            la, lb = a if isinstance(a, list) else [a] * taille, b if isinstance(b, list) else [b] * taille
            if len(la) != len(lb):
                raise ValueError("les deux listes n'ont pas la même longueur (cases vides dans une colonne)")
            return [self._op(n.op, x, y) for x, y in zip(la, lb)]
        return self._op(n.op, a, b)

    @staticmethod
    def _op(op, a, b):
        if isinstance(a, date):
            if isinstance(op, ast.Sub) and isinstance(b, date):
                return Decimal((a - b).days)
            if isinstance(op, (ast.Add, ast.Sub)):
                return a + timedelta(days=int(_nombre(b)) * (1 if isinstance(op, ast.Add) else -1))
        a, b = _nombre(a), _nombre(b)
        match op:
            case ast.Add():
                return a + b
            case ast.Sub():
                return a - b
            case ast.Mult():
                return a * b
            case ast.Div():
                return a / b
            case ast.FloorDiv():
                return a // b
            case ast.Mod():
                return a % b
            case ast.Pow():
                if abs(b) > 1000:
                    raise ValueError("puissance trop grande (1000 au plus)")
                return a ** b
        raise ValueError("écriture non comprise. " + AIDE)

    def _Call(self, n):
        nom = n.func.id.lower() if isinstance(n.func, ast.Name) else ""
        nom = SYNONYMES.get(nom, nom)
        if nom not in FONCTIONS or n.keywords:
            raise ValueError(f"fonction inconnue : {nom or '?'}. " + AIDE)
        try:
            return FONCTIONS[nom](*[self(a) for a in n.args])
        except TypeError:
            raise ValueError(f"arguments de {nom} incorrects. " + AIDE) from None


def _evaluer(expression: str, noms: dict):
    if len(expression) > LONGUEUR_MAX:
        raise ValueError(f"calcul trop long ({LONGUEUR_MAX} caractères au plus) : coupe-le en plusieurs lignes")
    noms = dict(noms)

    def colonne(m):                       # [Prix unitaire] : une colonne du fichier ; [1; 2; 3] : une liste
        cle = " ".join(m[1].split()).casefold()
        for k in list(noms):
            if " ".join(k.split()).casefold() == cle:
                interne = f"colonne_{list(noms).index(k)}"
                noms[interne] = noms[k]
                return interne
        if re.search(r"[^\W\d_]", re.sub(r"\b\d+[eE]\d+\b", "", m[1])):
            connues = ", ".join(f"[{k}]" for k in noms if not k.startswith("colonne_")) or "aucune"
            raise ValueError(f"colonne inconnue : [{m[1]}] (colonnes : {connues})")
        return "(" + _preparer("(" + m[1] + ";)")[1:-1] + ")"
    _virgules(re.sub(r"'[^']*'|\"[^\"]*\"", "", expression))
    texte = _preparer(re.sub(r"\[([^\[\]]*)\]", colonne, expression.strip())).strip()
    try:
        arbre = ast.parse(texte, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise ValueError(f"calcul illisible : « {expression[:120]} ». " + AIDE) from None
    # les décimaux gardent leur écriture exacte : 0.1 n'est pas arrondi en binaire
    for n in ast.walk(arbre):
        if isinstance(n, ast.Constant) and isinstance(n.value, float):
            source = ast.get_source_segment(texte, n)
            n.value = Decimal(source.replace("_", "")) if source else Decimal(str(n.value))
    try:
        with localcontext(Context(prec=34)) as c:
            c.traps[Overflow] = True
            r = _Calculette(noms)(arbre)
    except (DivisionByZero, ZeroDivisionError):
        raise ValueError(f"division par zéro dans « {expression[:120]} »") from None
    except (InvalidOperation, Overflow, OverflowError):
        raise ValueError(f"résultat impossible ou trop grand : « {expression[:120]} »") from None
    except RecursionError:
        raise ValueError("calcul trop imbriqué") from None
    if isinstance(r, str):
        raise ValueError(f"texte au lieu d'un calcul : « {expression[:120]} »")
    return r


def rendre(v) -> str | list:
    if isinstance(v, list):
        return [rendre(x) for x in v[:50]] + ([f"… ({len(v)} valeurs)"] if len(v) > 50 else [])
    if isinstance(v, date):
        return f"{v.isoformat()} ({JOURS[v.weekday()]})"
    if v == 0:
        return "0"
    if abs(v) < Decimal(10) ** 30 and v == v.to_integral_value():
        return str(int(v))
    with localcontext(Context(prec=15)):
        t = format((+v).normalize(), "f" if Decimal("1e-12") < abs(v) < Decimal(10) ** 30 else "e")
    return t


def calculer(calculs: list[str] | str, noms: dict | None = None) -> list[dict]:
    """Plusieurs calculs à la suite ; « nom = … » garde un résultat pour les suivants."""
    if isinstance(calculs, str):
        calculs = [l for l in calculs.splitlines() if l.strip()]
    calculs = [str(c).strip() for c in calculs or [] if str(c).strip()]
    if not calculs:
        raise ValueError("rien à calculer. " + AIDE)
    if len(calculs) > CALCULS_MAX:
        raise ValueError(f"{CALCULS_MAX} calculs au plus par appel")
    noms, out = dict(noms or {}), []
    for c in calculs:
        m = re.match(r"^\s*([^\W\d]\w*)\s*=(?!=)\s*(.+)$", c, re.S)
        nom, expression = (m[1], m[2]) if m else ("", c)
        v = _evaluer(expression.rstrip("= ").strip(), noms)
        if nom:
            noms[nom] = v
        r = {"calcul": c, "resultat": rendre(v)}
        if isinstance(v, Decimal) and Decimal("0.01") <= abs(v) < Decimal(10) ** 30 and v != (court := _arrondi(v, Decimal(2))):
            r["arrondi"] = rendre(court)               # l'arrondi au centime aussi se fait mal de tête
        out.append(r)
    return out


def colonnes(lignes: list[list[str]]) -> tuple[list[list], list[str], list[str]]:
    """Les lignes d'un tableau prêtes à calculer : (cellules converties, noms des colonnes, remarques). La ligne « Total » est
    laissée de côté : elle compterait deux fois."""
    from .tableaux import _TOTAL, _VIDES, nombre, propre, simple
    noms, vus = [], set()
    for i, c in enumerate(lignes[0]):
        nom = " ".join(propre(c).replace("[", "(").replace("]", ")").split()) or f"Colonne {i + 1}"
        while nom.casefold() in vus:
            nom += " bis"
        vus.add(nom.casefold())
        noms.append(nom)
    corps = [l + [""] * (len(noms) - len(l)) for l in lignes[1:]]
    garde = [l for l in corps if not any(_TOTAL.match(simple(propre(c))) for c in l[:2])]
    out, notes = [[None] * len(noms) for _ in garde], []
    if len(garde) < len(corps):
        notes.append(f"{len(corps) - len(garde)} ligne(s) de total laissée(s) de côté")
    for c, nom in enumerate(noms):
        textes = [(i, propre(l[c])) for i, l in enumerate(garde) if propre(l[c]) not in _VIDES]
        lus = {i: n for i, t in textes if (n := nombre(t)) is not None}
        if textes and len(lus) * 2 > len(textes):
            for i, n in lus.items():
                out[i][c] = n.valeur / 100 if n.unite == "%" else n.valeur
            if len(lus) < len(textes):
                notes.append(f"[{nom}] : {len(textes) - len(lus)} case(s) sans nombre lisible, ignorée(s)")
            if any(n.autre is not None for n in lus.values()):
                notes.append(f"[{nom}] : « 1,240 » est lu 1,24")
            continue
        for i, t in textes:
            try:
                out[i][c] = _date(t[:10]) if re.match(r"\d{4}-\d\d-\d\d|\d{1,2}/\d{1,2}/\d{4}$", t) else t
            except ValueError:
                out[i][c] = t
    return out, noms, notes


def sur_tableau(calculs, lignes: list[list[str]], par: str = "") -> dict:
    """Les calculs sur les colonnes d'un tableau, en tout ou pour chaque valeur d'une colonne (par)."""
    corps, noms, notes = colonnes(lignes)
    if not corps:
        raise ValueError("ce tableau n'a pas de ligne à calculer")

    def valeurs(l):
        return {n: [x[c] for x in l if x[c] is not None] for c, n in enumerate(noms)}
    if not par.strip():
        res = {"lignes": len(corps), "resultats": calculer(calculs, valeurs(corps))}
    else:
        cle = " ".join(par.strip().strip("[]").split()).casefold()
        c = next((i for i, n in enumerate(noms) if n.casefold() == cle), None)
        if c is None:
            raise ValueError(f"colonne inconnue : {par} (colonnes : {', '.join(noms)})")
        groupes: dict[str, list] = {}
        for l in corps:
            v = l[c]
            groupes.setdefault("(vide)" if v is None else v.isoformat() if isinstance(v, date) else str(v), []).append(l)
        if len(groupes) > 100:
            raise ValueError(f"[{noms[c]}] a {len(groupes)} valeurs différentes : 100 au plus")
        res = {"lignes": len(corps), "par": noms[c], "resultats": {
            g: {x["calcul"]: x["resultat"] + (f" ≈ {x['arrondi']}" if x.get("arrondi") else "") if isinstance(x["resultat"], str) else x["resultat"]
                for x in calculer(calculs, valeurs(l))} for g, l in [*groupes.items(), ("(ensemble)", corps)]}}
    return {**res, **({"remarques": notes} if notes else {})}
