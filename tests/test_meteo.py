"""Les prévisions en tête d'une recherche météo (guilde/meteo.py)."""

import httpx
import pytest

from guilde import meteo


@pytest.mark.parametrize("requete, lieu", [
    ("météo Amiens demain 28 décembre 2026 prévisions", "Amiens"), ("Météo de demain à Saint-Étienne", "Saint-Étienne"),
    ("prévisions météo New York week-end", "New York"), ("weather in London tomorrow", "London"), ("quel temps fera-t-il à Lille", "Lille"),
    ("météo demain", ""), ("prix RX 6700 Amiens", ""), ("site:meteofrance.com météo Amiens", ""),
    ("météo et changement climatique impact sur les cultures de blé tendre", "")])
def test_lire_le_lieu(requete, lieu):
    assert meteo.lieu(requete) == lieu


def client(repondre):
    return httpx.Client(transport=httpx.MockTransport(repondre))


def test_previsions_en_clair():
    vus = []

    def repondre(r):
        vus.append(r.url)
        if "geocoding" in r.url.host:
            return httpx.Response(200, json={"results": [{"name": "Amiens", "country": "France", "latitude": 49.9, "longitude": 2.3}]})
        return httpx.Response(200, json={"daily": {"time": ["2026-12-28"], "weather_code": [53], "temperature_2m_min": [8.8],
            "temperature_2m_max": [11.9], "precipitation_sum": [0.7], "precipitation_probability_max": [4], "wind_gusts_10m_max": [47.5]}})

    r = meteo.previsions("météo Amiens demain", client(repondre))
    assert "lundi 28/12 : bruine, 9 à 12 °C, pluie 0.7 mm (risque 4 %), rafales 48 km/h" in r["extrait"] and "Amiens, France" in r["titre"]
    assert vus[0].params["name"] == "Amiens"                  # seul le lieu part, pas la phrase


def test_sans_reponse_la_recherche_continue():
    def casse(r):
        raise httpx.ConnectError("coupé")

    assert meteo.previsions("météo Amiens", client(casse)) is None
    assert meteo.previsions("météo Amiens", client(lambda r: httpx.Response(200, json={}))) is None
    assert meteo.previsions("météo Amiens", client(lambda r: httpx.Response(500, text="non"))) is None
