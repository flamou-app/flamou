"""La page « Nouveautés » : les annonces et astuces livrées avec une mise à jour (guilde/annonces/annonces.yaml).

Rien n'est demandé à Internet : les annonces font partie de l'application. Ce que l'utilisateur a lu est gardé dans sa base,
donc vu sur le PC, c'est vu sur le téléphone."""
import re
from pathlib import Path

import yaml

FICHIER = Path(__file__).parent / "annonces" / "annonces.yaml"
CLE = "nouveautes"
GENRES = ("nouveaute", "astuce")


def verifier(a) -> dict:
    """Une annonce bien écrite, ou ValueError qui dit quoi corriger."""
    if not isinstance(a, dict) or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", str(a.get("id") or "")):
        raise ValueError("annonce sans « id » valable (minuscules, chiffres et tirets)")
    qui = f"annonce « {a['id']} »"
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(a.get("date") or "")):
        raise ValueError(f"{qui} : date attendue, comme 2026-12-27")
    if a.get("genre") not in GENRES:
        raise ValueError(f"{qui} : genre attendu, nouveaute ou astuce")
    for champ in ("titre", "texte") + (("bouton",) if a.get("lien") else ()):
        v = a.get(champ)
        if not isinstance(v, dict) or not all(isinstance(v.get(l), str) and v[l].strip() for l in ("fr", "en")):
            raise ValueError(f"{qui} : « {champ} » doit être écrit en fr et en en")
    if a.get("lien") and not re.match(r"(#/|https://)", str(a["lien"])):
        raise ValueError(f"{qui} : le lien commence par #/ ou https://")
    return a


def lire() -> list[dict]:
    """Les annonces valables. Une annonce mal écrite est laissée de côté : elle n'empêche pas de lire les autres."""
    try:
        brut = yaml.safe_load(FICHIER.read_text(encoding="utf-8")) or []
    except (OSError, yaml.YAMLError):
        return []
    bonnes, ids = [], set()
    for a in brut if isinstance(brut, list) else []:
        try:
            verifier(a)
        except ValueError:
            continue
        if a["id"] not in ids:
            ids.add(a["id"])
            bonnes.append(a)
    return bonnes


def _etat(g) -> dict:
    e = g.base.lire_etat(CLE) or {}
    return {"lues": list(e.get("lues") or []), "annoncees": list(e.get("annoncees") or [])}


def liste(g) -> dict:
    """Ce que montre la page, dans la langue de l'interface ; « carte » : ce qui mérite encore la carte d'invitation."""
    e, langue = _etat(g), g.reglages.langue()
    langue = langue if langue in ("fr", "en") else "en"
    annonces = [{"id": a["id"], "date": str(a["date"]), "genre": a["genre"], "titre": a["titre"][langue], "texte": a["texte"][langue],
                 "touches": str(a.get("touches") or ""), "lien": a.get("lien") or "", "bouton": a["bouton"][langue] if a.get("lien") else "",
                 "lue": a["id"] in e["lues"]} for a in lire()]
    return {"annonces": annonces, "non_lues": sum(not a["lue"] for a in annonces),
            "carte": [a["id"] for a in annonces if not a["lue"] and a["id"] not in e["annoncees"]]}


def marquer(g, quoi: str, ids=None) -> None:
    """« lues » (la page a été ouverte) ou « annoncees » (la carte a été fermée) ; sans ids, toutes."""
    e, connues = _etat(g), [a["id"] for a in lire()]
    e[quoi] = [i for i in connues if i in e[quoi] or ids is None or i in ids]
    g.base.ecrire_etat(CLE, e)


def installation_neuve(g) -> None:
    """Pour qui découvre Flamou, tout est nouveau : les annonces l'attendent dans la page, sans carte ni pastille."""
    if g.base.lire_etat(CLE) is None:
        marquer(g, "lues")
