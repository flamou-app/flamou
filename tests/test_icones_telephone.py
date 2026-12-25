"""Icônes et logo de l'application : le manifeste, les icônes et les liens de la page pointent tous vers le logo officiel, et répondent."""

import json
import struct
from pathlib import Path

from fastapi.testclient import TestClient

from guilde.web.serveur import creer_app

STATIQUE = Path("guilde/web/statique")
LOGO_FINAL = Path("docs/images/logo")


def taille_png(octets: bytes) -> tuple[int, int]:
    assert octets[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", octets[16:24])


def test_manifeste_et_icones_servies_a_la_bonne_taille(g):
    client = TestClient(creer_app(g, None, {"testserver"}))
    r = client.get("/s/manifest.webmanifest")
    assert r.status_code == 200
    m = json.loads(r.text)
    assert m["id"] == "/" and m["display"] == "standalone"
    vus = set()
    for icone in m["icons"]:
        reponse = client.get(icone["src"])
        assert reponse.status_code == 200, icone["src"]
        if icone["type"] == "image/png":
            l, h = (int(x) for x in icone["sizes"].split("x"))
            assert taille_png(reponse.content) == (l, h), icone["src"]
        vus.add((icone.get("purpose"), icone["sizes"]))
    # une icône ordinaire et une icône « maskable » (fond jusqu'au bord) en 192 et en 512, pour que le téléphone ne coupe jamais la flamme
    assert {("any", "192x192"), ("any", "512x512"), ("maskable", "192x192"), ("maskable", "512x512")} <= vus
    assert taille_png(client.get("/s/icone-32.png").content) == (32, 32) and taille_png(client.get("/s/pastille-96.png").content) == (96, 96)


def test_logo_officiel_partout(g):
    # le logo retenu est celui de la nouvelle direction artistique (docs/maquettes/logo/final) : mêmes fichiers dans l'application
    for nom in ("icone.svg", "symbole.svg"):
        assert (STATIQUE / nom).read_bytes() == (LOGO_FINAL / nom).read_bytes(), nom
    html = (STATIQUE / "index.html").read_text(encoding="utf-8")
    assert 'rel="apple-touch-icon" href="/s/icone-pleine-192.png?v=2"' in html and 'href="/s/icone.svg?v=2"' in html
    # la colonne de gauche (PC) et l'en-tête (téléphone) montrent le même Flamou (bûches détaillées), comme le campement
    assert html.count('src="/s/flamou-avatar.svg"') == 2 and "symbole.svg" not in html
    app_js = (STATIQUE / "app.js").read_text(encoding="utf-8")
    assert app_js.count('class="logo-page" src="/s/flamou-avatar.svg"') == 3 and 'class="logo-page" src="/s/symbole.svg"' not in app_js
    client = TestClient(creer_app(g, None, {"testserver"}))
    assert client.get("/s/icone-pleine-192.png?v=2").status_code == 200 and client.get("/s/flamou-avatar.svg").status_code == 200
    sw = (STATIQUE / "sw.js").read_text(encoding="utf-8")
    assert 'const CACHE = "guilde-v122";' in sw and 'icon: "/s/icone-192.png?v=2"' in sw


def test_css_telephone_cibles_et_texte(g):
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    bloc = css[css.index("/* Audit téléphone"):css.index("/* Réglages > Téléphone Android")]
    # bouton d'arrêt et retour à 44 px, pastille d'état réduite au point sur petit téléphone, carte « Dis ce qu'il te faut » contenue
    assert "#arret { min-height: 44px" in bloc and "#retour { width: 44px; height: 44px; }" in bloc
    assert ".etat-serveur .txt.court { position: absolute;" in bloc and ".besoin > div { min-width: 0; }" in bloc
    assert "body.conversation-ouverte #arret { display: none; }" in bloc
