"""Les sites consultés par un agent : ce que l'écran montre pendant son travail, puis sous sa réponse, en liens."""

from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

LECTURES = ("web_lire", "nav_ouvrir")
RATEES_AVIS = 5     # pages introuvables de suite : l'agent est prévenu…
RATEES_FIN = 3      # …et arrêté s'il continue d'en ouvrir
GARDES = 8          # liens gardés sous une réponse
_RESULTAT = re.compile(r'"url": ("(?:[^"\\]|\\.)*")')


def lien(url) -> dict | None:
    """{url, site} pour une vraie adresse web ; jamais d'autre protocole, ni d'identifiants glissés dans l'adresse."""
    u = str(url or "").strip()
    if u and not re.match(r"[a-zA-Z][\w+.-]*:(?!\d)", u):      # « meteo.fr/amiens » ; « javascript: » n'est pas une adresse web
        u = "https://" + u
    try:
        m = urlsplit(u)
        if m.scheme not in ("http", "https") or not m.hostname or m.username or len(u) > 1500 or re.search(r"[\s<>\"']", u):
            return None
    except ValueError:
        return None
    return {"url": u, "site": m.hostname.removeprefix("www.")[:60]}


def ratee(resultat: str) -> bool:
    """Une page qui n'a rien donné : erreur de l'outil, ou réponse 4xx / 5xx du site (« introuvable »)."""
    try:
        r = json.loads(resultat)
    except ValueError:
        return False
    return isinstance(r, dict) and (bool(r.get("erreur")) or (isinstance(r.get("statut"), int) and r["statut"] >= 400))


def _sans_double(liens) -> list[dict]:
    return list({x["url"]: x for x in liens if x}.values())


def d_un_outil(nom: str, args, resultat: str = "") -> list[dict]:
    """La page lue, ou les pages trouvées par une recherche (une fois son résultat connu)."""
    if nom in LECTURES and isinstance(args, dict):
        return _sans_double([lien(args.get("url"))]) if args.get("url") else []
    if nom == "web_chercher" and resultat:
        try:
            trouve = str(json.loads(resultat).get("resultats") or "")
            return _sans_double(lien(json.loads(u)) for u in _RESULTAT.findall(trouve))[:5]
        except (ValueError, AttributeError):
            return []
    return []


def d_un_tour(messages: list[dict]) -> list[dict]:
    """Les pages lues avec succès pendant un tour ; s'il n'en a ouvert aucune, celles que ses recherches ont trouvées."""
    appels, lues, trouvees = {}, [], []
    for m in messages:
        for a in m.get("tool_calls") or []:
            appels[a.get("id")] = a.get("function") or {}
        f = appels.get(m.get("tool_call_id")) if m.get("role") == "tool" else None
        resultat = str(m.get("content") or "")
        if not f or ratee(resultat):
            continue
        try:
            args = json.loads(f.get("arguments") or "{}")
        except ValueError:
            continue
        (trouvees if f.get("name") == "web_chercher" else lues).extend(d_un_outil(f.get("name"), args, resultat))
    return _sans_double(lues or trouvees)[:GARDES]
