"""Interface Bibliothèque d'un agent : bouton de la fiche, vue dédiée, branchements et mode calme."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde.web.serveur import creer_app

STATIQUE = Path("guilde/web/statique")


def test_interface_bibliotheque_et_branchements(g):
    bib_js = (STATIQUE / "bibliotheque.js").read_text(encoding="utf-8")
    app_js = (STATIQUE / "app.js").read_text(encoding="utf-8")
    icones = (STATIQUE / "icones.js").read_text(encoding="utf-8")
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    sw = (STATIQUE / "sw.js").read_text(encoding="utf-8")

    # Route #/agent/<id>/bibliotheque et bouton dans la fiche, avant les capacités
    assert 'from "/s/bibliotheque.js"' in app_js
    assert 'id.endsWith("/bibliotheque")' in app_js and "BIB.vue(" in app_js
    assert app_js.index("BIB.boutonHtml(a.id)") < app_js.index('id="agent-capacites"')
    assert "BIB.compteur(" in app_js and "BIB.surEtat();" in app_js

    # Appels API et fonctions de l'interface
    assert '"/bibliotheque"' in bib_js and '"/favori"' in bib_js and 'methode: "POST"' in bib_js
    for libelle in ("Tout", "Médias", "Liens", "Fichiers", "Favoris", "Aujourd'hui", "Cette semaine", "Ce mois-ci", "Plus ancien", "Voir dans la conversation"):
        assert libelle in bib_js
    assert 'loading="lazy"' in bib_js and 'preload="metadata" muted' in bib_js and 'rel="noopener noreferrer"' in bib_js
    assert 'data-action="fermer-modale"' in bib_js
    assert 'av("agent:" + id' in bib_js
    for nom in ("etoile", "loupe", "bibliotheque"):
        assert f"  {nom}: " in icones

    # CSS placé avant Réglages > Téléphone Android, mode calme respecté
    assert css.index("/* --- Bibliothèque d'un agent") < css.index("/* Réglages > Téléphone Android")
    assert "body.moins-animations .bib-tuile" in css and "prefers-reduced-motion: reduce" in css

    # Service worker et serveur statique
    assert '"/s/bibliotheque.js"' in sw
    client = TestClient(creer_app(g, None, {"testserver"}))
    r = client.get("/s/bibliotheque.js")
    assert r.status_code == 200 and "export function bibliotheque" in r.text
    assert client.get("/sw.js").status_code == 200


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_regroupement_par_periode_et_dates():
    script = (
        "import { _pour_tests as t } from %s;"
        "const m = new Date(2026, 11, 20, 15, 0, 0);"
        "const iso = (j, h = 10) => new Date(2026, 11, 20 - j, h, 0, 0).toISOString();"
        "console.log(JSON.stringify({"
        "p: [0, 1, 3, 6, 7, 15, 25, 40].map((j) => t.periode(iso(j), m)),"
        "d: [0, 1, 4].map((j) => t.dateRelative(iso(j), m)),"
        "t: [0, 900, 2048, 5 * 1048576].map(t.taille) }));"
    ) % json.dumps((STATIQUE / "bibliotheque.js").resolve().as_uri())
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout
    r = json.loads(sortie)
    assert r["p"][:4] == ["Aujourd'hui", "Cette semaine", "Cette semaine", "Cette semaine"]
    assert r["p"][4] in ("Ce mois-ci", "Plus ancien") and r["p"][7] == "Plus ancien"
    assert r["p"][5] == "Ce mois-ci"      # 5 décembre 2026
    assert r["d"] == ["aujourd'hui", "hier", "il y a 4 jours"]
    assert r["t"] == ["", "900 o", "2 Ko", "5,0 Mo"]
