"""Internationalisation (i18n) légère et sans dépendance pour Flamou.

Les dictionnaires sont stockés dans guilde/locales/<lang>.json (format clé -> chaîne),
partagés entre le backend Python et l'interface web.
Repli propre : langue demandée -> en -> fr -> clé brute.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from .produit import PRODUIT

LANGUES_SUPPORTEES: tuple[str, ...] = ("fr", "en")
LANGUE_DEFAUT: str = "fr"
NOMS_LANGUES: dict[str, str] = {
    "fr": "Français",
    "en": "English",
}

DOSSIER_LOCALES: Path = Path(__file__).parent / "locales"
_CACHE: dict[str, dict[str, str]] = {}
_VAR_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")
_langue_active: str = LANGUE_DEFAUT


def normaliser_langue(code: str | None) -> str:
    """Ramène un code langue (ex. 'en-US', 'fr_FR') vers une langue supportée, sinon le défaut ('fr')."""
    if not code or not isinstance(code, str):
        return LANGUE_DEFAUT
    base = code.strip().lower().replace("_", "-").split("-", 1)[0]
    return base if base in LANGUES_SUPPORTEES else LANGUE_DEFAUT


def langue_valide(code: str | None) -> str | None:
    """Retourne le code normalisé si la langue est supportée, sinon None."""
    if not code or not isinstance(code, str):
        return None
    base = code.strip().lower().replace("_", "-").split("-", 1)[0]
    return base if base in LANGUES_SUPPORTEES else None


def langue_active() -> str:
    return _langue_active


def definir_langue_active(langue: str | None) -> str:
    global _langue_active
    _langue_active = normaliser_langue(langue)
    return _langue_active


def recharger_locales() -> None:
    _CACHE.clear()
    _sources.cache_clear()


def charger_locale(langue: str) -> dict[str, str]:
    code = normaliser_langue(langue)
    if code not in _CACHE:
        fichier = DOSSIER_LOCALES / f"{code}.json"
        if fichier.is_file():
            donnees = json.loads(fichier.read_text(encoding="utf-8").replace("{{PRODUIT}}", PRODUIT))
            _CACHE[code] = {str(k): str(v) for k, v in donnees.items()} if isinstance(donnees, dict) else {}
        else:
            _CACHE[code] = {}
    return _CACHE[code]


def t(cle: str, langue: str | None = None, **params) -> str:
    """Traduit cle dans langue (ou la langue active) avec interpolation {var} et repli langue -> en -> fr -> cle."""
    code = normaliser_langue(langue) if langue is not None else _langue_active
    ordre = [code]
    for repli in ("en", "fr"):
        if repli not in ordre:
            ordre.append(repli)
    texte = None
    for lg in ordre:
        loc = charger_locale(lg)
        if cle in loc and loc[cle] != "":
            texte = loc[cle]
            break
    if texte is None:
        texte = cle
    if params:
        texte = _VAR_RE.sub(lambda m: str(params[m.group(1)]) if m.group(1) in params else m.group(0), texte)
    return texte


# --- phrases écrites en français par le serveur ------------------------------------------------
# Les modules (conseil de modèle, premiers pas, étalonnage…) rédigent en français ; leurs phrases sont rangées sous « srv. » dans
# les deux catalogues, et traduites ici au moment de les envoyer à l'interface. Une phrase inconnue reste telle quelle.

CHAMPS_TRADUITS = frozenset({"libelle", "detail", "choix_nom", "badge", "replique_feu", "replique_suite", "pour", "place", "phrase", "quoi",
                             "verdict_simple", "texte", "resume_humain", "taille", "memoire", "complet", "nom", "erreur", "raison", "resume", "note"})
_UNITES_RE = re.compile(r"(\d+)(?:,(\d+))?([  ])([GMK])o\b")


@lru_cache(maxsize=1)
def _sources() -> tuple[dict[str, str], list[tuple[re.Pattern, str]]]:
    exactes, modeles = {}, []
    for cle, texte in charger_locale("fr").items():
        if not cle.startswith("srv."):
            continue
        if not _VAR_RE.search(texte):
            exactes[texte] = cle
            continue
        morceaux = _VAR_RE.split(texte)          # texte, variable, texte, variable, … texte
        motif = "".join(re.escape(m) if i % 2 == 0 else f"(?P<{m}>.+?)" for i, m in enumerate(morceaux))
        modeles.append((re.compile(motif, re.S), cle))
    modeles.sort(key=lambda m: -len(m[0].pattern))
    return exactes, modeles


def depuis_source(texte: str, langue: str | None = None, unites: bool = True) -> str:
    """La phrase française « texte », dans la langue voulue. Sans traduction connue, elle ne change pas
    (les unités, si : 5 Go, 5 GB ; unites=False quand la phrase contient les mots de quelqu'un)."""
    code = normaliser_langue(langue) if langue is not None else _langue_active
    if code == "fr" or not isinstance(texte, str) or not texte:
        return texte
    exactes, modeles = _sources()
    if texte in exactes:
        texte = t(exactes[texte], code)
    else:
        for motif, cle in modeles:
            if trouve := motif.fullmatch(texte):
                texte = t(cle, code, **{k: depuis_source(v, code, unites) for k, v in trouve.groupdict().items()})
                break
    return texte if not unites else _UNITES_RE.sub(lambda m: m[1] + (f".{m[2]}" if m[2] else "") + m[3] + m[4] + "B", texte)


def traduire_champs(objet, langue: str | None = None):
    """Une copie de « objet » (dict, liste) où les textes montrés à l'écran sont dans la langue voulue. En français : l'objet lui-même."""
    code = normaliser_langue(langue) if langue is not None else _langue_active
    if code == "fr":
        return objet
    if isinstance(objet, dict):
        return {k: depuis_source(v, code) if k in CHAMPS_TRADUITS and isinstance(v, str) else traduire_champs(v, code) for k, v in objet.items()}
    if isinstance(objet, (list, tuple)):
        return [traduire_champs(x, code) for x in objet]
    return objet
