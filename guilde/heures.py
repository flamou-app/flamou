"""Comprendre une heure dite avec des mots : « à 15 h », « demain matin », « dans 10 minutes », « lundi à 9h30 », « tomorrow at 3pm ».

C'est Flamou qui calcule, jamais le modèle : un petit modèle se trompe de jour ou d'heure. Tout mot inconnu est refusé, une
heure déjà passée aussi, et une heure à deux sens (« 8 h » dit à 14 h) rend les deux possibilités au lieu d'en choisir une.

Un moment a deux formes. Une durée (« dans 10 minutes ») vise un instant exact. Le reste vise l'heure de l'horloge : « 15 h »
reste 15 h si le PC change de fuseau avant.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from .fichiers import FUSEAU, JOURS, MOIS

JOURS_EN = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MOIS_EN = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
HEURE_DU_JOUR = 9          # un jour sans heure : 9 h, et on le dit
PAR_MOMENT = {"matin": 9, "midi_apres": 14, "soir": 20}
TROP_LOIN = 10 * 366       # jours
NOMBRES = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10,
           "onze": 11, "douze": 12, "quinze": 15, "vingt": 20, "trente": 30, "quarante": 40, "a": 1, "an": 1, "one": 1, "two": 2,
           "three": 3, "four": 4, "five": 5, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
           "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40}
UNITES = {"s": r"secondes?|seconds?|secs?|s", "min": r"minutes?|mins?|mn|m", "h": r"heures?|hours?|hrs?|h",
          "j": r"jours?|days?|j|d", "sem": r"semaines?|weeks?", "mois": r"mois|months?", "an": r"ans?|annees?|years?"}
MOTS_VIDES = {"a", "le", "la", "les", "l", "vers", "pour", "at", "on", "the", "of", "by", "de", "du", "d", "ce", "cet", "this", "around", ","}


class HeureIncomprise(ValueError):
    pass


class HeurePassee(ValueError):
    pass


class HeureAmbigue(ValueError):
    """Deux moments possibles : à l'utilisateur de choisir."""

    def __init__(self, choix: list["Moment"]):
        self.choix = sorted(choix, key=lambda m: m.instant)
        super().__init__("cette heure a deux sens possibles")


@dataclass(frozen=True)
class Moment:
    instant: int                     # secondes depuis 1970
    murale: str | None = None        # « 2026-12-27T15:00 », l'heure de l'horloge ; None pour une durée
    notes: tuple = field(default=())  # ce que Flamou a dû supposer : heure_supposee, demain, sautee, double


# --- fuseau et changement d'heure --------------------------------------------------------------

def locale(instant: float, fuseau=None) -> datetime:
    """L'heure de l'horloge à cet instant, sans fuseau attaché."""
    return datetime.fromtimestamp(int(instant), fuseau or FUSEAU).replace(tzinfo=None)


def instant_de(murale: datetime, fuseau=None) -> tuple[int, str | None]:
    """L'instant où l'horloge montre cette heure. La nuit du passage à l'été, une heure n'existe pas : on prend l'heure juste
    après le saut (« sautee »). La nuit du passage à l'hiver, une heure existe deux fois : on prend la première (« double »)."""
    utc = int((murale - datetime(1970, 1, 1)).total_seconds())
    def ecart(t: int) -> int:
        return int((locale(t, fuseau) - datetime.fromtimestamp(t, timezone.utc).replace(tzinfo=None)).total_seconds())
    avant, apres = ecart(utc - 86400), ecart(utc + 86400)
    justes = sorted({utc - e for e in (avant, apres) if locale(utc - e, fuseau) == murale})
    if not justes:
        return utc - avant, "sautee"
    return justes[0], "double" if len(justes) > 1 else None


def moment(murale: datetime, notes: tuple = (), fuseau=None) -> Moment:
    murale = murale.replace(second=0, microsecond=0)
    instant, note = instant_de(murale, fuseau)
    return Moment(instant, locale(instant, fuseau).isoformat(timespec="minutes"), notes + ((note,) if note else ()))


# --- lecture ------------------------------------------------------------------------------------

def normaliser(texte: str) -> str:
    s = unicodedata.normalize("NFD", str(texte or "").lower().replace("’", "'").replace("œ", "oe"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return " ".join(s.strip(" .!").split())


def _nombre(mot: str) -> int:
    return int(mot) if mot.isdigit() else NOMBRES[mot]


_N = r"(\d{1,4}|" + "|".join(sorted(NOMBRES, key=len, reverse=True)) + ")"
_FORMES = [(r"(?:une )?demi[- ]heure|half an hour|half hour", 1800), (r"(?:un )?quart d'heure|(?:a )?quarter of an hour", 900),
           (r"(?:trois|3) quarts d'heure|three quarters of an hour", 2700), (r"une heure et demie|an hour and a half", 5400)]


def _duree(s: str) -> tuple[int, list[tuple[str, int]], str] | None:
    """(secondes, [(unité de calendrier, nombre)], ce qui reste) d'une durée en tête de phrase, ou None."""
    for motif, secondes in _FORMES:
        if m := re.match(rf"(?:{motif})\b", s):
            return secondes, [], s[m.end():].strip()
    secondes, calendrier, lu = 0, [], False
    if m := re.match(r"(\d{1,3}) ?h ?(\d{1,2})\b(?! ?(?:min|mn|m)\b)", s):
        return int(m[1]) * 3600 + int(m[2]) * 60, [], s[m.end():].strip()
    while m := re.match(rf"(?:et |and )?{_N} ?({'|'.join(UNITES.values())})(?![a-z])", s):
        n, unite = _nombre(m[1]), next(u for u, motif in UNITES.items() if re.fullmatch(motif, m[2]))
        s, lu = s[m.end():].strip(" ,"), True
        if unite in ("s", "min", "h"):
            secondes += n * {"s": 1, "min": 60, "h": 3600}[unite]
            if unite == "h" and (d := re.match(r"et demie?\b|and a half\b", s)):
                secondes, s = secondes + 1800, s[d.end():].strip()
        else:
            calendrier.append((unite, n))
    return (secondes, calendrier, s) if lu else None


def ajouter_mois(j: date, n: int, jour: int | None = None) -> date:
    """n mois plus tard, le même jour du mois (le 31 devient le dernier jour d'un mois plus court)."""
    an, mois = divmod(j.year * 12 + j.month - 1 + n, 12)
    fin = (date(an + (mois == 11), (mois + 1) % 12 + 1, 1) - timedelta(days=1)).day
    return date(an, mois + 1, min(jour or j.day, fin))


@dataclass
class _Lu:
    reste: str
    heure: int | None = None
    minute: int = 0
    vague: bool = False              # « 8 h » : matin ou soir ?
    minuit: bool = False
    partie: str = ""                 # matin, midi_apres, soir, nuit
    jour: date | None = None
    aujourd_hui: bool = False        # « aujourd'hui », « ce soir »
    semaine: str = ""                # jour de la semaine : nu, prochain, ce

    def prendre(self, motif: str):
        m = re.search(rf"(?<![\w:/-])(?:{motif})(?![\w:/])", self.reste)
        if m:
            self.reste = f"{self.reste[:m.start()]} {self.reste[m.end():]}"
        return m


def _lire_partie(x: _Lu) -> None:
    for partie, siens, autres in (
            ("midi_apres", r"cet apres[- ]midi|this afternoon", r"de l'apres[- ]midi|dans l'apres[- ]midi|apres[- ]midi|in the afternoon|afternoon"),
            ("matin", r"ce matin|this morning", r"du matin|au matin|dans la matinee|matin|in the morning|morning"),
            ("soir", r"ce soir|tonight|this evening", r"du soir|au soir|dans la soiree|soir|in the evening|evening"),
            ("nuit", r"cette nuit", r"de la nuit|at night|nuit")):
        if x.prendre(siens):
            x.partie, x.aujourd_hui = partie, True
        elif x.prendre(autres):
            x.partie = partie
        if x.partie:
            return


def _lire_heure(x: _Lu) -> None:
    if m := x.prendre(r"midi(?: (et demie?|et quart|\d{2}))?|noon"):
        plus = m[1] or ""
        x.heure, x.minute = 12, 30 if plus.startswith("et d") else 15 if plus else 0
        if plus.isdigit():
            x.minute = int(plus)
        return
    if x.prendre(r"minuit|midnight"):
        x.heure, x.minuit = 0, True
        return
    mots = "|".join(k for k in NOMBRES if k not in ("a", "an"))
    if m := x.prendre(r"(\d{1,2})(?:[:.](\d{2}))? ?(a\.?m\.?|p\.?m\.?)"):
        h, mn, suite = int(m[1]), int(m[2] or 0), m[3][0]
        if not 1 <= h <= 12:
            raise HeureIncomprise(f"heure impossible : {m[0].strip()}")
        x.heure, x.minute = h % 12 + (12 if suite == "p" else 0), mn
    elif m := (x.prendre(r"(\d{1,2}):(\d{2})(?::\d{2})?()")
               or x.prendre(rf"(\d{{1,2}}|{mots}) ?(?:h|heures?|o'clock) ?(\d{{2}})?(?: ?(et demie?|et quart|moins le quart))?")
               or x.prendre(r"at (\d{1,2})()()")):
        x.heure, x.minute = _nombre(m[1]), int(m[2] or 0)
        x.vague = 1 <= x.heure <= 11 and not m[1].startswith("0")
        if m[3]:
            x.minute = 30 if m[3].startswith("et d") else 15 if m[3] == "et quart" else 45
            x.heure -= m[3].startswith("moins")
    if x.heure is not None and (x.heure > 23 or x.heure < 0 or x.minute > 59):
        raise HeureIncomprise(f"heure impossible : {x.heure}:{x.minute:02d}")


def _lire_jour(x: _Lu, ici: datetime, langue: str) -> None:
    auj = ici.date()
    if x.prendre(r"apres[- ]demain|(?:the )?day after tomorrow"):
        x.jour = auj + timedelta(days=2)
    elif x.prendre(r"demain|tomorrow"):
        x.jour = auj + timedelta(days=1)
    elif x.prendre(r"aujourd'hui|today"):
        x.jour, x.aujourd_hui = auj, True
    elif x.prendre(r"(?:la )?semaine prochaine|next week"):
        x.jour = auj + timedelta(days=7)
    elif m := x.prendre(r"(\d{4})-(\d{2})-(\d{2})t?"):
        x.jour = _date(int(m[1]), int(m[2]), int(m[3]))
    elif m := x.prendre(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?"):
        a, b = int(m[1]), int(m[2])
        possibles = [(a, b)] if langue != "en" or b > 12 and a <= 12 else [(b, a)]
        if langue == "en":               # 03/04 : 4 mars pour un Américain, 3 avril ailleurs
            possibles = [(b, a)] if b > 12 else [(a, b)] if a > 12 else list(dict.fromkeys([(b, a), (a, b)]))
        jours = [_a_venir(j, mo, int(m[3]) if m[3] else None, ici) for j, mo in possibles]
        x.jour = jours[0]
        if len(jours) > 1:
            raise _DeuxDates(jours)
    else:
        noms = {normaliser(n): i % 12 + 1 for i, n in enumerate(MOIS + MOIS_EN)}
        noms.update({n[:3]: i + 1 for i, n in enumerate(MOIS_EN)})
        lm = "|".join(sorted(noms, key=len, reverse=True))
        if m := x.prendre(rf"(\d{{1,2}})(?:er|st|nd|rd|th)?(?: of)? ({lm})\.?(?:,? (\d{{4}}))?"):
            x.jour = _a_venir(int(m[1]), noms[m[2]], int(m[3]) if m[3] else None, ici)
        elif m := x.prendre(rf"({lm})\.? (\d{{1,2}})(?:st|nd|rd|th)?(?:,? (\d{{4}}))?"):
            x.jour = _a_venir(int(m[2]), noms[m[1]], int(m[3]) if m[3] else None, ici)
        elif m := x.prendre(rf"(?:(ce|this|next|on) )?({'|'.join(JOURS + JOURS_EN)})(?: (prochain|qui vient))?"):
            n = (JOURS + JOURS_EN).index(m[2]) % 7
            x.jour = auj + timedelta(days=(n - auj.weekday()) % 7)
            x.semaine = "prochain" if m[3] or m[1] == "next" else "ce" if m[1] in ("ce", "this") else "nu"
            if x.semaine == "prochain" and x.jour == auj:
                x.jour += timedelta(days=7)
        elif m := x.prendre(r"le (\d{1,2})(?:er)?"):       # « le 5 » : ce mois-ci, ou le suivant
            j = int(m[1])
            if not 1 <= j <= 31:
                raise HeureIncomprise(f"jour impossible : le {j}")
            candidats = [d for n in range(3) if (d := ajouter_mois(auj.replace(day=1), n, j)).day == j and d >= auj]
            x.jour = candidats[0]
    if x.jour is None and x.aujourd_hui:
        x.jour = auj


class _DeuxDates(Exception):
    def __init__(self, jours: list[date]):
        self.jours = jours


def _date(an: int, mois: int, jour: int) -> date:
    try:
        return date(an, mois, jour)
    except ValueError:
        raise HeureIncomprise(f"cette date n'existe pas : {jour}/{mois}/{an}") from None


def _a_venir(jour: int, mois: int, an: int | None, ici: datetime) -> date:
    if an is not None:
        return _date(an, mois, jour)
    if not 1 <= mois <= 12:
        raise HeureIncomprise(f"cette date n'existe pas : {jour}/{mois}")
    for annee in range(ici.year, ici.year + 9):          # le 29 février attend une année bissextile
        try:
            if (d := date(annee, mois, jour)) >= ici.date():
                return d
        except ValueError:
            continue
    raise HeureIncomprise(f"cette date n'existe pas : {jour}/{mois}")


def comprendre(texte: str, maintenant: float, langue: str = "fr", fuseau=None) -> Moment:
    """Le moment dit par « texte ». HeureIncomprise, HeurePassee ou HeureAmbigue s'il n'y en a pas un seul, à venir."""
    m = _comprendre(texte, int(maintenant), langue, fuseau)
    if m.instant <= maintenant:
        raise HeurePassee(f"« {str(texte).strip()[:80]} » est déjà passé : il est {locale(maintenant, fuseau):%H:%M}")
    if m.instant - maintenant > TROP_LOIN * 86400:
        raise HeureIncomprise("trop loin : dix ans au plus")
    return m


def _comprendre(texte: str, maintenant: int, langue: str, fuseau) -> Moment:
    s = normaliser(texte)
    if not s:
        raise HeureIncomprise("il manque l'heure du rappel")
    if len(s) > 120:
        raise HeureIncomprise("heure trop longue : donne seulement le moment")
    if re.search(r"\d(?:z|[+-]\d{2}:?\d{2})$", s) and "t" in s:
        raise HeureIncomprise("donne l'heure de ce PC, sans fuseau (ex. 2026-12-27T15:00)")
    ici = locale(maintenant, fuseau)
    m = re.match(r"(?:dans|d'ici|in) (?=\S)", s)
    if m and (d := _duree(s[m.end():])):
        secondes, calendrier, reste = d
        if not calendrier:
            if reste:
                raise HeureIncomprise(_refus(texte, reste))
            if not secondes:
                raise HeureIncomprise("dans combien de temps ?")
            return Moment(maintenant + secondes)
        jour = ici.date()
        for unite, n in calendrier:
            if n > TROP_LOIN:
                raise HeureIncomprise("trop loin : dix ans au plus")
            jour = (jour + timedelta(days=n * (7 if unite == "sem" else 1)) if unite in ("j", "sem")
                    else ajouter_mois(jour, n * (12 if unite == "an" else 1)))
        if not reste:
            return moment(datetime.combine(jour, ici.time()) + timedelta(seconds=secondes), (), fuseau)
        x = _Lu(f" {reste} ")
        x.jour = jour
        _lire_partie(x)
        _lire_heure(x)
        return _resoudre(x, texte, ici, maintenant, fuseau)
    x = _Lu(" " + re.sub(r"(\d{4}-\d{2}-\d{2})t(?=\d)", r"\1 ", s) + " ")
    _lire_partie(x)
    try:
        _lire_jour(x, ici, langue)
    except _DeuxDates as e:
        _lire_heure(x)
        choix = []
        for j in e.jours:
            y = _Lu(x.reste, x.heure, x.minute, False, x.minuit, x.partie, j)
            choix.append(_resoudre(y, texte, ici, maintenant, fuseau))
        raise HeureAmbigue(choix) from None
    _lire_heure(x)
    return _resoudre(x, texte, ici, maintenant, fuseau)


def _refus(texte: str, reste: str) -> str:
    return (f"je ne comprends pas « {reste.strip()[:60]} » dans « {str(texte).strip()[:80]} » : dis par exemple « à 15 h », "
            "« demain à 9 h », « lundi 14:30 » ou « dans 10 minutes »")


def _resoudre(x: _Lu, texte: str, ici: datetime, maintenant: int, fuseau) -> Moment:
    if inconnus := [mot for mot in re.findall(r"[^\s,']+", x.reste) if mot not in MOTS_VIDES]:
        raise HeureIncomprise(_refus(texte, " ".join(inconnus)))
    if x.heure is None and x.jour is None and not x.partie:
        raise HeureIncomprise(_refus(texte, texte))
    un_jour, notes = timedelta(days=1), ()
    vise = lambda jour, h, *n: moment(datetime.combine(jour, datetime.min.time()).replace(hour=h, minute=x.minute), tuple(n), fuseau)
    if x.heure is None:
        if x.partie == "nuit":
            raise HeureIncomprise("cette nuit, à quelle heure ?")
        if not x.partie and (x.jour == ici.date()):
            raise HeureIncomprise("aujourd'hui, à quelle heure ?")
        x.heure, notes = PAR_MOMENT.get(x.partie, HEURE_DU_JOUR), ("heure_supposee",)
        if x.aujourd_hui and x.heure <= ici.hour:
            raise HeureIncomprise("aujourd'hui, à quelle heure ?")
    elif x.minuit:
        # Le soir, « minuit » finit la journée ; « demain à minuit » peut être cette nuit ou la suivante.
        if x.jour is None or x.aujourd_hui:
            return vise(ici.date() + un_jour, 0)
        if x.partie == "soir":
            return vise(x.jour + un_jour, 0)
        choix = [m for m in (vise(x.jour, 0), vise(x.jour + un_jour, 0)) if m.instant > maintenant]
        if len(choix) == 1:
            return choix[0]
        raise HeureAmbigue(choix)
    elif x.partie == "nuit":
        h = x.heure + 12 if 9 <= x.heure < 12 else x.heure
        jour = x.jour or ici.date()
        return vise(jour + un_jour if h < 9 and x.aujourd_hui and ici.hour >= 6 else jour, h)
    elif x.partie in ("midi_apres", "soir"):
        x.heure += 12 if x.heure < 12 else 0
        x.vague = False
    elif x.partie == "matin":
        x.vague = False

    if x.jour is None:
        # Une heure seule : la prochaine fois que l'horloge la montre.
        tot, demain = vise(ici.date(), x.heure, *notes), vise(ici.date() + un_jour, x.heure, "demain", *notes)
        if tot.instant > maintenant:
            return tot
        if x.vague:
            soir = vise(ici.date(), x.heure + 12)
            if soir.instant > maintenant:
                raise HeureAmbigue([soir, vise(ici.date() + un_jour, x.heure)])
            if x.heure < 6:
                raise HeureAmbigue([vise(ici.date() + un_jour, x.heure), vise(ici.date() + un_jour, x.heure + 12)])
        return demain
    if x.vague and x.heure < 6 and not x.aujourd_hui:
        raise HeureAmbigue([vise(x.jour, x.heure), vise(x.jour, x.heure + 12)])
    voulu = vise(x.jour, x.heure, *notes)
    if x.vague and x.aujourd_hui and voulu.instant <= maintenant:
        return vise(x.jour, x.heure + 12)                # « aujourd'hui à 3 h », dit à midi : 15 h, et on le répète
    if x.semaine == "nu" and x.jour == ici.date():
        suivant = vise(x.jour + timedelta(days=7), x.heure, *notes)
        if voulu.instant <= maintenant:
            return suivant
        raise HeureAmbigue([voulu, suivant])
    return voulu


# --- trouver l'heure dans une phrase --------------------------------------------------------------

_APRES = re.compile(r"\b(?:avant|apres|jusqu'?[aà]?|pour|de|du|des|depuis|entre|before|after|until|by|from|for|of|le|la|the)$")


def separer(phrase: str, maintenant: float, langue: str = "fr", fuseau=None) -> tuple[str, str] | None:
    """(« à 15 h », « appeler le garage ») dans « à 15 h d'appeler le garage » ou « d'appeler le garage à 15 h ». None au
    moindre doute : le modèle lira la phrase."""
    mots = " ".join(str(phrase).replace("’", "'").split()).split(" ")

    def heure(bouts: list[str]) -> bool:
        if not bouts:
            return False
        try:
            comprendre(" ".join(bouts), maintenant, langue, fuseau)
        except (HeureAmbigue, HeurePassee):
            return True
        except ValueError:
            return False
        return True
    debut = next((n for n in range(len(mots) - 1, 0, -1) if heure(mots[:n])
                  and re.match(r"(?:de|que|qu'\w+|d'\S+|to|that|about)$", mots[n], re.I)), 0)
    reste = mots[debut:]
    fin = next((n for n in range(1, len(reste)) if heure(reste[n:])), 0)
    objet = re.sub(r"^(?:de |d'|que |qu'|to |that |about )", "", " ".join(reste[:fin] if fin else reste), flags=re.I).strip(" ,.")
    if not objet or not debut and not fin:
        return None
    if fin and _APRES.search(normaliser(objet)):
        return None                                      # « appeler Paul avant 15 h » : l'heure n'est pas celle du rappel
    if debut and fin:
        a, b = _Lu(f" {normaliser(' '.join(mots[:debut]))} "), _Lu(f" {normaliser(' '.join(reste[fin:]))} ")
        for x in (a, b):
            _lire_heure(x)
        if a.heure is not None or b.heure is None or re.match(r"(?:dans|in) ", normaliser(" ".join(mots[:debut]))):
            return None                                  # deux moments dans la phrase
        quand = " ".join(mots[:debut] + reste[fin:])
        return (quand, objet) if heure(quand.split(" ")) else None
    return " ".join(mots[:debut] if debut else reste[fin:]), objet
