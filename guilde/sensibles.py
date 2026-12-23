"""Repérer dans un texte ce qui ne devrait pas partir par mégarde : IBAN, carte bancaire, numéro de sécurité sociale.

Aucun modèle : ces numéros portent une clé de contrôle, un simple calcul les reconnaît sans se tromper ou presque. Sert à
prévenir l'utilisateur sur la carte d'un envoi, jamais à bloquer ; le numéro lui-même n'est pas répété."""

import re


def _iban(t: str) -> bool:
    t = re.sub(r"\s", "", t).upper()
    return 15 <= len(t) <= 34 and int("".join(str(int(c, 36)) for c in t[4:] + t[:4])) % 97 == 1


def _carte(t: str) -> bool:
    c = [int(x) for x in re.sub(r"\D", "", t)][::-1]
    return 13 <= len(c) <= 19 and c[-1] in (3, 4, 5, 6) and sum(x if i % 2 == 0 else sum(divmod(2 * x, 10)) for i, x in enumerate(c)) % 10 == 0


def _secu(t: str) -> bool:
    t = re.sub(r"\s", "", t).upper().replace("2A", "19").replace("2B", "18")
    return len(t) == 15 and t.isdigit() and 97 - int(t[:13]) % 97 == int(t[13:])


FORMES = (("un IBAN", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{2,4}){3,8}\b"), _iban),
          ("un numéro de sécurité sociale", re.compile(r"\b[12] ?\d\d ?\d\d ?(?:\d\d|2[AB]) ?\d{3} ?\d{3} ?\d\d\b"), _secu),
          ("un numéro de carte bancaire", re.compile(r"\b\d{4}(?:[ -]?\d{4}){2}[ -]?\d{1,7}\b|\b3[47]\d{2}[ -]?\d{6}[ -]?\d{5}\b"), _carte))


def reperer(texte: str) -> list[str]:
    """Les sortes de numéros trouvées, en mots simples."""
    out = []
    for nom, forme, controle in FORMES:
        for m in forme.finditer(texte[:200_000]):
            brut = m[0]
            # un mot collé derrière un IBAN (« … 189 MERCI ») : on réessaie sans lui
            while brut and not controle(brut) and " " in brut:
                brut = brut.rsplit(" ", 1)[0]
            if brut and controle(brut):
                out.append(nom)
                break
    return out
