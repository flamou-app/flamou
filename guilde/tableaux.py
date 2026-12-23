"""Les totaux d'un tableau, refaits par le programme (sans modèle) quand un fichier est écrit ou relu.

Un petit modèle se trompe parfois dans une addition, et un relecteur ne le voit pas. Ici, on lit les tableaux d'un texte
(Markdown, CSV) et on refait les additions. La règle d'or : un tableau juste n'est jamais signalé. Un total n'est dit faux que
si la colonne s'additionne vraiment (que des nombres, même unité, ni taux, ni prix unitaire, ni moyenne) et qu'aucune
lecture raisonnable ne le donne : somme des lignes, du sous-total, des sous-totaux, remise écrite en positif, TVA ajoutée…
Au moindre doute, rien n'est dit.
"""

import csv
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

TAILLE_MAX = 400_000
TABLEAUX_MAX = 60
LONG = 300                      # au-delà, un total juste est reconnu, mais un écart n'est plus signalé
_UNITES = r"€|\$|£|eur|euros?|usd|chf|kg|g|km|m²|m2|m³|m3|mm|cm|m|l|ml|h|j|jours?|heures?|kwh|kw|w|pers\.?|personnes?|pi[eè]ces?|unit[eé]s?|%"
_NOMBRE = re.compile(rf"^(?P<signe>[-+−–]?)\s*(?P<avant>€|\$|£)?\s*(?P<signe2>[-−–]?)(?P<n>\d[\d\s.,'’]*)\s*(?P<unite>{_UNITES})?\s*(?P<taxe>ht|ttc)?$", re.I)
_VIDES = {"", "-", "–", "—", "/", "n/a", "na", "s.o.", "so", "néant", "x"}
_ZEROS = {"offert", "offerte", "gratuit", "gratuite", "inclus", "incluse", "compris", "comprise"}
_TOTAL = re.compile(r"^(sous[- ]?total|total|totaux|somme|montant total|cout total|budget total|prix total|grand total|net a payer|a payer)\b")
_SOUS = re.compile(r"^sous[- ]?total\b")
_MOINS = re.compile(r"\b(remise|reduction|rabais|ristourne|deduction|acompte|avoir|moins|deja (paye|verse|regle)|escompte|remboursement)\b")
_TAXE = re.compile(r"\b(tva|taxes?|dont|options?|optionnel(le)?|facultatif|facultative)\b")        # compté, ou montré pour information
# Total qui n'est pas une addition de tout ce qui précède : restant, moyen, par personne, estimé avec une marge…
_AUTRE_TOTAL = re.compile(r"\b(moyen|moyenne|par|restant|reste|avec|apres|hors|arrondi|annuel|mensuel|sur|maximum|minimum|max|min|estime|unique|uniques)\b|\d")
_PAS_ADDITIVE = re.compile(r"\b(unitaire|unit|pu|p u|prix u|taux|part|moyenne?|median|annee|an|date|heure|n|no|num|numero|ref|reference|rang|code|"
                           r"uniques?|distincts?|differents?|note|temperature|age|cumul|cumule|solde|ratio|densite|vitesse|version|par|prix au|tarif|cote|id|jour|mois|semaine)\b")
_QUANTITE = re.compile(r"^(quantites?|qtes?|qte|nb|nombre|nombre d.*)$")
_UNITAIRE = re.compile(r"\b(prix unitaire|pu|p u|prix u|unitaire|prix unite)\b")
_MONTANT = re.compile(r"^(total|montant|prix total|cout total|sous[- ]?total|total ligne)\b")


def simple(t: str) -> str:
    """Sans accents, sans mise en forme, en minuscules : pour comparer des libellés."""
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9%/-]+", " ", t.replace("/", " ")).split())


def propre(cellule: str) -> str:
    t = re.sub(r"<br\s*/?>", " ", str(cellule or ""), flags=re.I)
    return re.sub(r"\*\*|__|`|^\*|\*$|^_|_$", "", t.strip()).replace("\u00a0", " ").replace("\u202f", " ").replace("\u2009", " ").strip()


@dataclass
class Nombre:
    valeur: Decimal
    autre: Decimal | None = None        # « 1,240 » : 1,24 en français, 1240 en anglais
    unite: str = ""
    decimales: int = 0


def nombre(cellule: str) -> Nombre | None:
    """Le nombre d'une cellule (« 1 240,50 € », « 1.240,50 », « -15 % »), ou None si elle dit autre chose."""
    t = propre(cellule)
    if simple(t) in _ZEROS:
        return Nombre(Decimal(0))
    m = _NOMBRE.match(t)
    if not m:
        return None
    brut = re.sub(r"[\s'’]", "", m["n"]).rstrip(".,")
    if re.search(r"\d\s+\d", m["n"].strip()) and not re.fullmatch(r"\d{1,3}([\s'’]\d{3})+([.,]\d+)?", m["n"].strip().rstrip(".,")):
        return None                                       # « 12 45 » : deux nombres, un téléphone…
    autre = None
    seps = [c for c in brut if c in ".,"]
    if len(set(seps)) == 2:
        dernier = seps[-1]
        if seps.count(dernier) > 1:
            return None
        brut = brut.replace("," if dernier == "." else ".", "").replace(",", ".")
    elif len(seps) > 1:
        if not re.fullmatch(r"\d{1,3}([.,]\d{3})+", brut):
            return None                                   # 12.10.2026
        brut = re.sub(r"[.,]", "", brut)
    elif seps:
        if re.fullmatch(r"[1-9]\d{0,2}[.,]\d{3}", brut):
            autre = Decimal(re.sub(r"[.,]", "", brut))
        brut = brut.replace(",", ".")
    try:
        v = Decimal(brut)
    except InvalidOperation:
        return None
    signe = -1 if (m["signe"] in ("-", "−", "–") and m["signe"]) or m["signe2"] else 1
    unite = simple(m["unite"] or "") if (m["unite"] or "") not in ("€", "$", "£", "%", "m²", "m³") else m["unite"]
    unite = {"eur": "€", "euro": "€", "euros": "€", "usd": "$"}.get(unite, unite) or (m["avant"] or "")
    return Nombre(signe * v, signe * autre if autre is not None else None, unite, len(brut.split(".")[1]) if "." in brut else 0)


@dataclass
class Tableau:
    lignes: list[list[str]]             # la première est l'en-tête
    titre: str = ""
    faux: list[str] = field(default_factory=list)
    justes: int = 0
    sommes: dict = field(default_factory=dict)       # (ligne, colonne) du total → lignes additionnées (pour en faire une formule)


def _cellules(ligne: str) -> list[str]:
    return [c.replace("\0", "|").strip() for c in ligne.strip().replace("\\|", "\0").strip("|").split("|")]


def markdown(texte: str) -> list[Tableau]:
    """Les tableaux Markdown d'un texte, avec le titre qui les précède."""
    out, lignes, titre, code, i = [], texte[:TAILLE_MAX].splitlines(), "", False, 0
    while i < len(lignes) and len(out) < TABLEAUX_MAX:
        l = lignes[i].strip()
        if l.startswith(("```", "~~~")):
            code = not code
        elif not code and l.startswith("#"):
            titre = l.lstrip("# ").strip()
        elif not code and "|" in l and i + 1 < len(lignes) and re.fullmatch(r"\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?", lignes[i + 1].strip()) \
                and "-" in lignes[i + 1]:
            corps = [_cellules(l)]
            i += 2
            while i < len(lignes) and "|" in lignes[i] and lignes[i].strip():
                corps.append(_cellules(lignes[i]))
                i += 1
            out.append(Tableau(corps, titre))
            continue
        i += 1
    return out


def lire_csv(texte: str, tabulation: bool = False) -> list[list[str]]:
    texte = texte.lstrip("\ufeff")
    premieres = "\n".join(texte.splitlines()[:20])
    sep = "\t" if tabulation else max(";,\t", key=lambda s: min((l.count(s) for l in premieres.splitlines() if l.strip()), default=0))
    if not tabulation and all(sep not in l for l in premieres.splitlines()):
        sep = ";" if premieres.count(";") >= premieres.count(",") else ","
    return [r for r in csv.reader(texte.splitlines(), delimiter=sep) if any(c.strip() for c in r)]


def tableaux(texte: str, nom: str = "") -> list[Tableau]:
    ext = nom.lower().rsplit(".", 1)[-1] if "." in nom else ""
    if ext in ("csv", "tsv"):
        try:
            lignes = lire_csv(texte[:TAILLE_MAX], ext == "tsv")
        except csv.Error:
            return []
        return [Tableau(lignes)] if len(texte) <= TAILLE_MAX and len(lignes) > 1 else []
    return markdown(texte) if ext in ("", "md", "markdown", "txt", "docx", "pdf", "xlsx") else []


def _fr(v: Decimal, unite: str = "") -> str:
    t = f"{v:,.2f}" if v != v.to_integral_value() else f"{v.to_integral_value():,}"
    return t.replace(",", "\u202f").replace(".", ",") + (f" {unite}" if unite else "")


def _sommes_possibles(col: list, ligne: int, kinds: list[str]):
    """Toutes les additions raisonnables qui peuvent donner le total de cette ligne : (somme, lignes additionnées)."""
    avant = [i for i in range(1, ligne) if col[i] is not None]
    details = [i for i in avant if kinds[i] in ("", "moins", "taxe")]
    totaux = [i for i in avant if kinds[i] in ("total", "sous")]
    lots = [details, totaux, [i for i in avant if kinds[i] == "sous"], avant]
    for t in totaux:                                  # depuis chaque total : les lignes d'après, avec lui (HT + TVA) ou sans lui
        suite = [i for i in details if i > t]
        lots += [suite, [t, *suite], [*suite, *(x for x in totaux if x < t)], [*(x for x in totaux if x <= t), *suite]]
    vus = set()
    for lot in lots:
        cle = tuple(sorted(set(lot)))
        if len(cle) < 1 or cle in vus:
            continue
        vus.add(cle)
        for signes in ((1, 1), (-1, 1), (1, 0), (-1, 0)):        # remise écrite en positif ; TVA montrée pour information
            s = sum(((col[i].valeur * (signes[0] if kinds[i] == "moins" else signes[1] if kinds[i] == "taxe" else 1)) for i in cle), Decimal(0))
            yield s, cle
    # Une ligne qui résume ses voisines (« Transport 500 », puis « train 300 », « bus 200 ») ne compte pas deux fois.
    parents = set()
    for i in details if len(details) <= LONG else ():
        for sens in (1, -1):
            s = Decimal(0)
            for x in (x for x in (details if sens > 0 else reversed(details)) if (x - i) * sens > 0):
                s += col[x].valeur
                if s == col[i].valeur and abs(x - i) > 1:
                    parents.add(i)
    if parents:
        reste = tuple(i for i in details if i not in parents)
        yield sum((col[i].valeur for i in reste), Decimal(0)), reste
        for i in parents:
            lot = tuple(x for x in details if x != i)
            yield sum((col[x].valeur for x in lot), Decimal(0)), lot


def _tolerance(nombres: list[Nombre], total: Nombre) -> Decimal:
    """Des lignes arrondies n'ont pas tout à fait leur somme pour total. Sans décimale, rien n'est arrondi."""
    d = max([n.decimales for n in nombres] + [total.decimales])
    if total.decimales < d:
        return Decimal("0.5").scaleb(-total.decimales) + Decimal("0.0001")          # total arrondi
    return Decimal("0.5").scaleb(-d) * len(nombres) if d else Decimal(0)


def verifier(t: Tableau) -> Tableau:
    """Refait les totaux de ce tableau : remplit faux (phrases prêtes à lire), justes et sommes."""
    larg = max(len(l) for l in t.lignes)
    if larg > 60 or len(t.lignes) > 20_000:
        return t
    lignes = [l + [""] * (larg - len(l)) for l in t.lignes]
    entetes = [simple(propre(c)) for c in lignes[0]]
    libelles = [next((s for c in l[:3] if (s := simple(propre(c))) and nombre(c) is None), "") for l in lignes]
    kinds = ["" if i == 0 or not (m := _TOTAL.match(x)) else "autre" if _AUTRE_TOTAL.search(x[m.end():])
             else "sous" if _SOUS.match(x) else "total" for i, x in enumerate(libelles)]
    kinds = ["moins" if k == "" and _MOINS.search(x) else "taxe" if k == "" and _TAXE.search(x) else k for k, x in zip(kinds, libelles)]
    _lignes_de_facture(t, lignes, entetes, kinds)
    for c in range(1, larg):
        if _PAS_ADDITIVE.search(entetes[c]) and not _MONTANT.match(entetes[c]):
            continue
        if 0 < sum(k in ("total", "sous") for k in kinds) <= 60:
            _colonne(t, lignes, kinds, c)
    return t


def _colonne(t: Tableau, lignes: list, kinds: list[str], c: int) -> None:
    col, details = [None], []
    for i, l in enumerate(lignes[1:], 1):
        if simple(propre(l[c])) in _VIDES or propre(l[c]) in _VIDES or kinds[i] == "autre":
            col.append(None)
            continue
        n = nombre(l[c])
        if n is None:
            if kinds[i] in ("total", "sous") and not re.search(r"\d", l[c]):
                col.append(None)
                continue
            return                       # un texte, une fourchette, une durée : la colonne ne s'additionne pas
        col.append(n)
        if kinds[i] in ("", "moins", "taxe"):
            details.append(n)
    nombres = [n for n in col if n is not None]
    if len(details) < 2 or len({n.unite for n in nombres if n.unite}) > 1:
        return
    lectures = [col]
    if any(n.autre is not None for n in nombres):
        lectures.append([n and Nombre(n.autre if n.autre is not None else n.valeur, None, n.unite, 0 if n.autre is not None else n.decimales) for n in col])
    for i, k in enumerate(kinds):
        if k not in ("total", "sous") or col[i] is None:
            continue
        possibles, trouve = [], None
        for lecture in lectures:
            for s, lot in _sommes_possibles(lecture, i, kinds):
                possibles.append((s, lot))
                if abs(s - lecture[i].valeur) <= _tolerance([lecture[x] for x in lot], lecture[i]):
                    trouve = trouve or (lot, s == lecture[i].valeur and not any(kinds[x] in ("moins", "taxe") for x in lot))
        if trouve:
            t.justes += 1
            if trouve[1]:
                t.sommes[(i, c)] = trouve[0]
            continue
        if not possibles or len(lectures) > 1 or len(details) > LONG:
            continue                     # rien à additionner, nombres à double lecture, tableau trop long pour tout essayer : dans le doute, rien
        if (col[i].unite == "%" and col[i].valeur == 100) or _taxe_comprise(lignes, kinds, col, i):
            continue                     # réponses multiples (« 60 % + 70 % ») ; TTC dont la TVA n'a pas sa ligne
        depuis = max((x for x in range(1, i) if kinds[x] in ("total", "sous")), default=0)
        lot = [x for x in range((depuis if k == "sous" else 0) + 1, i) if col[x] is not None and kinds[x] in ("", "moins", "taxe")]
        if len(lot) < 2:
            continue
        s = sum((-col[x].valeur if kinds[x] == "moins" and col[x].valeur > 0 else col[x].valeur for x in lot), Decimal(0))
        unite = next((n.unite for n in nombres if n.unite), "")
        entete = propre(lignes[0][c])
        t.faux.append(f"ligne « {_libelle(lignes[i])} »" + (f", colonne « {entete} »" if entete else "")
                      + f" : écrit {propre(lignes[i][c])}, mais les {len(lot)} lignes font {_fr(s, unite)}")


def _taxe_comprise(lignes: list, kinds: list[str], col: list, i: int) -> bool:
    """« Total HT 150, Total TTC 180 » sans ligne de TVA : le TTC n'est pas la somme de ce qu'on voit."""
    return bool("taxe" not in kinds and re.search(r"\bttc\b", simple(_libelle(lignes[i])))
                and any(k in ("total", "sous") and col[x] is not None and x < i for x, k in enumerate(kinds)))


def _libelle(ligne: list[str]) -> str:
    return next((p for c in ligne if (p := propre(c)) and nombre(c) is None), "Total")


def _lignes_de_facture(t: Tableau, lignes: list, entetes: list[str], kinds: list[str]) -> None:
    """Quantité × prix unitaire = montant, ligne par ligne, s'il n'y a que ces trois colonnes de nombres."""
    q = [i for i, e in enumerate(entetes) if _QUANTITE.match(e)]
    p = [i for i, e in enumerate(entetes) if _UNITAIRE.search(e)]
    m = [i for i, e in enumerate(entetes) if _MONTANT.match(e) and i not in p]
    if not (len(q) == len(p) == len(m) == 1):
        return
    q, p, m = q[0], p[0], m[0]
    if any(nombre(l[c]) is not None for l in lignes[1:] for c in range(len(entetes)) if c not in (0, q, p, m)):
        return                            # une remise ou une TVA par ligne : le produit ne suffit pas
    if ("ttc" in entetes[m]) != ("ttc" in entetes[p]) and ("ttc" in entetes[m] or "ttc" in entetes[p]):
        return
    for i, l in enumerate(lignes[1:], 1):
        nq, np, nm = nombre(l[q]), nombre(l[p]), nombre(l[m])
        if kinds[i] or None in (nq, np, nm) or any(n.autre is not None for n in (nq, np, nm)) or nq.unite == "%":
            continue
        bon = nq.valeur * np.valeur
        if abs(bon - nm.valeur) <= Decimal("0.5").scaleb(-nm.decimales) + abs(nq.valeur) * (Decimal("0.5").scaleb(-np.decimales) if np.decimales else 0):
            t.justes += 1
        else:
            t.faux.append(f"ligne « {_libelle(l)} » : {propre(l[q])} × {propre(l[p])} = {_fr(bon, nm.unite)}, écrit {propre(l[m])}")


def controler(texte: str, nom: str = "") -> dict | None:
    """Pour la réponse d'un outil : les totaux faux, ou combien sont justes. None s'il n'y a rien à vérifier."""
    if len(texte) > TAILLE_MAX:
        return None
    faux, justes, decales = [], 0, []
    for t in tableaux(texte, nom):
        decales += mal_alignees(t)
        verifier(t)
        justes += t.justes
        faux += [(f"« {t.titre} », " if t.titre else "") + f for f in t.faux]
    if not faux and not justes and not decales:
        return None
    return {"faux": faux[:8], "justes": justes, **({"decales": decales[:5]} if decales else {})}


def mal_alignees(t: Tableau) -> list[str]:
    """Les lignes qui ont plus de cases que l'en-tête : leurs valeurs tombent hors des colonnes."""
    n = len(t.lignes[0])
    return [f"« {_libelle(l)} » : {len(l)} cases pour {n} colonnes" for l in t.lignes[1:] if len(l) > n and any(propre(c) for c in l[n:])]


def constat(faux: list[str], justes: int, decales: list[str] = ()) -> dict:
    """Ce qu'on en dit à l'agent, prêt à joindre au résultat d'un outil."""
    if decales:
        return {"lignes_decalees": list(decales), **({"totaux_faux": faux} if faux else {}), "a_faire": "donne à chaque ligne autant de cases que l'en-tête, puis recommence"}
    if faux:
        return {"totaux_faux": faux, "a_faire": "corrige ces nombres (calculer donne le bon résultat), ou dis pourquoi ils sont voulus"}
    return {"verification": f"{justes} calcul{'s refaits, tous justes' if justes > 1 else ' refait, juste'}"} if justes else {}


def constat_texte(texte: str, nom: str = "") -> dict:
    r = controler(texte, nom)
    return constat(r["faux"], r["justes"], r.get("decales", ())) if r else {}
