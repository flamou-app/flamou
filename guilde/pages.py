"""Pages web surveillées : lecture simple (sans le Chrome de l'utilisateur) et comparaison d'une fois sur l'autre.

Guilde garde le texte visible de la page (sans scripts ni balises) dans donnees/pages/<routine>.txt. Quand il
change, la routine reçoit seulement les lignes retirées et ajoutées : un contenu externe, jamais un ordre.
Une page qui a besoin de JavaScript pour s'afficher, d'une connexion, ou dont le site refuse les robots, ne se
lit pas ainsi : la routine affiche alors l'erreur.
"""

import difflib
import hashlib
import re
from html.parser import HTMLParser

import httpx

from .produit import PRODUIT

TAILLE_MAX = 3 * 1024 * 1024
DELAI = 20
DIFF_MAX = 4000
EXTRAIT_MAX = 6000
# Guilde se présente pour ce qu'il est : un site qui refuse les robots le dit, et la routine affiche l'erreur.
IDENTITE = f"{PRODUIT}/1.0 (veille de pages pour un usage personnel)"
MUETTES = {"script", "style", "noscript", "svg", "template", "head"}
BLOCS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "header",
         "footer", "table", "ul", "ol", "dd", "dt", "td", "th", "option", "main", "nav", "aside", "form", "hr"}


class _Texte(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.morceaux: list[str] = []
        self.muet = 0

    def handle_starttag(self, tag, attrs):
        if tag in MUETTES:
            self.muet += 1
        elif tag in BLOCS:
            self.morceaux.append("\n")

    def handle_endtag(self, tag):
        if tag in MUETTES:
            self.muet = max(0, self.muet - 1)
        elif tag in BLOCS:
            self.morceaux.append("\n")

    def handle_data(self, data):
        if not self.muet:
            self.morceaux.append(data)


def texte_visible(html: str) -> str:
    p = _Texte()
    p.feed(html)
    p.close()
    lignes = (" ".join(l.split()) for l in "".join(p.morceaux).splitlines())
    return "\n".join(l for l in lignes if l)


def verifier_url(url: str) -> str:
    url = str(url).strip()
    if not re.match(r"^https?://[^\s/]+", url):
        raise ValueError("adresse de page : http:// ou https://")
    return url


def lire(url: str, client=None) -> str:
    """Le texte visible de la page. ValueError si elle ne se lit pas."""
    url = verifier_url(url)
    c = client or httpx
    try:
        r = c.get(url, timeout=DELAI, follow_redirects=True,
                  headers={"User-Agent": IDENTITE, "Accept-Language": "fr-FR,fr;q=0.9"})
    except httpx.HTTPError as e:
        raise ValueError(f"page injoignable : {type(e).__name__}") from e
    if r.status_code >= 400:
        raise ValueError(f"la page répond {r.status_code}")
    if len(r.content) > TAILLE_MAX:
        raise ValueError("page trop lourde (3 Mo au plus)")
    genre = r.headers.get("content-type", "")
    texte = texte_visible(r.text) if "html" in genre or not genre else r.text.strip()
    if not texte:
        raise ValueError("page vide (elle a peut-être besoin de JavaScript pour s'afficher)")
    return texte


def empreinte(texte: str) -> str:
    return hashlib.sha256(texte.encode()).hexdigest()[:16]


def difference(avant: str, apres: str) -> str:
    """Les lignes retirées (« - ») et ajoutées (« + »), avec deux lignes autour pour savoir de quoi il s'agit
    (ex. le nom du produit au-dessus d'un prix), au plus DIFF_MAX caractères."""
    out = []
    for l in difflib.unified_diff(avant.splitlines(), apres.splitlines(), lineterm="", n=2):
        if l.startswith(("+++", "---")):
            continue
        out.append("…" if l.startswith("@@") else f"{l[0]} {l[1:]}")
    out = out[1:] if out[:1] == ["…"] else out
    t = "\n".join(out)
    return t if len(t) <= DIFF_MAX else t[:DIFF_MAX] + "\n[… coupé]"
