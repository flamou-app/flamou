"""La météo d'une recherche web : les vraies prévisions, au lieu de sites qui refusent d'être lus.

Quand une requête de web_chercher parle de météo et d'un lieu, le premier résultat vient d'Open-Meteo (données CC BY 4.0, sans clé ni
compte). Seul le nom du lieu part, comme il partait déjà au moteur de recherche. Au moindre doute, rien : la recherche suit son cours.
"""

import re
import unicodedata
from datetime import date

import httpx

LIEUX = "https://geocoding-api.open-meteo.com/v1/search"
PREVISIONS = "https://api.open-meteo.com/v1/forecast"
JOURS = 7
DELAI = 6.0

_METEO = re.compile(r"\b(?:meteo|previsions? meteo|quel temps|weather|forecast)\b")
_MOTS = set("""
meteo france previsions prevision temps temperature temperatures pluie vent rafales neige soleil gel orage humidite quel quelle quels est sera
fait fera fera-t-il il y a t a au aux en de du des d l la le les un une pour dans sur et ou the in at of for is will be what weather forecast
rain wind snow temperature demain apres apres-demain aujourd hui aujourd'hui ce cette soir matin midi nuit apres-midi week-end weekend semaine
prochain prochaine prochains jour jours heure heures tomorrow today tonight this next week morning evening lundi mardi mercredi jeudi vendredi
samedi dimanche monday tuesday wednesday thursday friday saturday sunday janvier fevrier mars avril mai juin juillet aout septembre octobre
novembre decembre january february march april may june july august september october november december cherche chercher recherche site
gratuit gratuite detaillee detaillees locale actuelle ville
""".split())
_CIEL = {0: "ciel dégagé", 1: "plutôt dégagé", 2: "partiellement nuageux", 3: "couvert", 45: "brouillard", 48: "brouillard givrant",
         51: "bruine légère", 53: "bruine", 55: "bruine forte", 56: "bruine verglaçante", 57: "bruine verglaçante", 61: "pluie faible",
         63: "pluie", 65: "forte pluie", 66: "pluie verglaçante", 67: "pluie verglaçante", 71: "neige faible", 73: "neige", 75: "forte neige",
         77: "neige en grains", 80: "averses faibles", 81: "averses", 82: "fortes averses", 85: "averses de neige", 86: "averses de neige",
         95: "orage", 96: "orage avec grêle", 99: "orage avec grêle"}
_JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def _plat(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texte.lower().replace("’", "'")) if not unicodedata.combining(c))


def lieu(requete: str) -> str:
    """Le lieu d'une requête météo (« météo Amiens demain » → « Amiens »), ou vide."""
    if not _METEO.search(_plat(requete)) or "site:" in requete.lower():
        return ""
    mots = re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", re.sub(r"\b[dl]['’]", " ", requete, flags=re.I))
    garde = [m for m in mots if _plat(m) not in _MOTS]
    return " ".join(garde) if 0 < len(garde) <= 4 else ""


def previsions(requete: str, client: httpx.Client) -> dict | None:
    """Un résultat de recherche {titre, url, extrait} avec les prévisions, ou None."""
    ou = lieu(requete)
    if not ou:
        return None
    try:
        trouves = client.get(LIEUX, params={"name": ou, "count": 1, "language": "fr"}, timeout=DELAI).json().get("results") or []
        if not trouves:
            return None
        v = trouves[0]
        r = client.get(PREVISIONS, params={
            "latitude": v["latitude"], "longitude": v["longitude"], "timezone": "auto", "forecast_days": JOURS,
            "daily": "weather_code,temperature_2m_min,temperature_2m_max,precipitation_sum,precipitation_probability_max,wind_gusts_10m_max"},
            timeout=DELAI)
        d = r.json()["daily"]
        lignes = []
        for i, jour in enumerate(d["time"]):
            q = date.fromisoformat(jour)
            lignes.append(f"{_JOURS[q.weekday()]} {q.day:02d}/{q.month:02d} : {_CIEL.get(d['weather_code'][i], 'temps variable')}, "
                          f"{d['temperature_2m_min'][i]:.0f} à {d['temperature_2m_max'][i]:.0f} °C, pluie {d['precipitation_sum'][i]:g} mm "
                          f"(risque {d['precipitation_probability_max'][i]:.0f} %), rafales {d['wind_gusts_10m_max'][i]:.0f} km/h")
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return None
    nom = ", ".join(x for x in (v.get("name"), v.get("admin1"), v.get("country")) if x)
    return {"titre": f"Prévisions à 7 jours pour {nom} (Open-Meteo)", "url": "https://open-meteo.com/",
            "extrait": " ; ".join(lignes) + ". Prévisions complètes : inutile d'ouvrir un autre site."}
