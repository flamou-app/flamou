"""Conversations : photos en mosaïque, vidéos, liens en cartes, fichiers en rangées (medias.js), branchements et mode calme."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde.web.serveur import creer_app

STATIQUE = Path("guilde/web/statique")


def test_interface_medias_des_messages_et_branchements(g):
    med = (STATIQUE / "medias.js").read_text(encoding="utf-8")
    app_js = (STATIQUE / "app.js").read_text(encoding="utf-8")
    icones = (STATIQUE / "icones.js").read_text(encoding="utf-8")
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    sw = (STATIQUE / "sw.js").read_text(encoding="utf-8")

    # app.js : le module est branché, les pièces et les liens passent par lui
    assert 'from "/s/medias.js"' in app_js and "MED.brancher();" in app_js
    assert "MED.piecesHtml(m.pieces)" in app_js and "MED.carteLien(lien)" in app_js and "lierTexte(t)" in app_js
    assert "function piecesHtml" not in app_js
    # accès « Médias » dans l'en-tête d'une conversation privée seulement, vers la Bibliothèque de l'agent
    assert 'f.type === "prive" ?' in app_js and 'data-action="medias-agent"' in app_js and "BIB.compteur(f.membres[0]" in app_js
    assert '"medias-agent"' in app_js and '"/bibliotheque"' in app_js

    # medias.js : vignettes paresseuses, mosaïque, vidéo avec repli, liens sûrs, aucun appel vers l'extérieur
    for libelle in ("Télécharger", "Précédent", "Suivant", "Ouvrir", "Fermer", "Ouvrir le lien", "Cette vidéo ne se lit pas ici."):
        assert libelle in med
    assert 'loading="lazy"' in med and 'preload="metadata"' in med and 'rel="noopener noreferrer"' in med and 'target="_blank"' in med
    assert "fetch(" not in med and "favicon" not in med.lower() and "XMLHttpRequest" not in med
    assert "https://www." not in med
    for nom in ("externe", "agrandir", "importer", "bibliotheque", "courbe", "hautparleur", "boite", "ecran"):
        assert f"  {nom}: " in icones

    # CSS avant « Réglages > Téléphone Android » ; mode calme respecté
    assert css.index("/* --- Conversations : photos en mosaïque") < css.index("/* Réglages > Téléphone Android")
    assert "body.moins-animations .pj-media img" in css and "prefers-reduced-motion: reduce" in css
    assert ".pj-medias.n3" in css and ".lien-carte" in css and ".pj-fichier-ico.pdf" in css

    # service worker, serveur statique, cache
    assert '"/s/medias.js"' in sw and 'const CACHE = "guilde-v118";' in sw
    assert (STATIQUE.parent / "serveur.py").read_text(encoding="utf-8").count('"medias.js"') == 2
    client = TestClient(creer_app(g, None, {"testserver"}))
    r = client.get("/s/medias.js")
    assert r.status_code == 200 and "export function medias" in r.text
    assert client.get("/sw.js").status_code == 200


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_liens_fichiers_et_tailles():
    script = (
        "import { _pour_tests as t } from %s;"
        "console.log(JSON.stringify({"
        "phrase: t.lierTexte('Voir https://exemple.org/a?x=1&amp;y=2. Puis [Le plan](https://a.org/p) et javascript:alert(1)'),"
        "seuls: [t.lienSeul('https://exemple.org/plan.'), t.lienSeul('[Doc](https://a.org/d)'), t.lienSeul('voir https://a.org'), t.lienSeul('ftp://a.org/x')],"
        "court: t.adresseCourte('https://www.exemple.org/plan-des-stands/?q=1'),"
        "types: ['a.pdf', 'b.XLSX', 'c.docx', 'd.zip', 'e.mp3', 'f.bin'].map((n) => t.typeDeFichier({ nom: n, type: 'fichier' }).genre),"
        "video: [t.estVideo({ nom: 'v.MP4' }), t.estVideo({ nom: 'v.avi' })],"
        "t: [0, 900, 2048, 5 * 1048576].map(t.taille), lettre: t.lettreDe('fr.exemple.org'), teinte: t.teinteDe('exemple.org') }));"
    ) % json.dumps((STATIQUE / "medias.js").resolve().as_uri())
    r = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    # une adresse brute devient un mot cliquable, sans le point final ; l'adresse reste complète dans le href
    assert 'href="https://exemple.org/a?x=1&amp;y=2" target="_blank" rel="noopener noreferrer">exemple.org/a</a>.' in r["phrase"]
    assert 'href="https://a.org/p" target="_blank" rel="noopener noreferrer">Le plan</a>' in r["phrase"]
    assert "<a" not in r["phrase"].split("et ")[-1]            # un schéma javascript: ne devient jamais un lien
    assert r["seuls"] == [{"url": "https://exemple.org/plan", "titre": None}, {"url": "https://a.org/d", "titre": "Doc"}, None, None]
    assert r["court"] == "exemple.org/plan-des-stands"
    assert r["types"] == ["pdf", "tableur", "doc", "archive", "audio", "autre"]
    assert r["video"] == [True, False]
    assert r["t"] == ["", "900 o", "2 Ko", "5,0 Mo"] and r["lettre"] == "F" and 0 <= r["teinte"] < 360
