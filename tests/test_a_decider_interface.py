"""Interface « À décider » : page et sections (decider.js), cartes larges, grands boutons, refus annulable, mode calme."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde.web.serveur import creer_app

STATIQUE = Path("guilde/web/statique")


def test_interface_a_decider_et_branchements(g):
    dec_js = (STATIQUE / "decider.js").read_text(encoding="utf-8")
    app_js = (STATIQUE / "app.js").read_text(encoding="utf-8")
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    sw = (STATIQUE / "sw.js").read_text(encoding="utf-8")
    serveur = Path("guilde/web/serveur.py").read_text(encoding="utf-8")

    # La route #/cartes passe par le nouveau module ; les cartes restent dans app.js et partagent le même en-tête
    assert 'from "/s/decider.js"' in app_js and "function vueCartes() { return DEC.vue(); }" in app_js
    assert app_js.count("DEC.tete(") >= 5 and "DEC.entete(" in app_js and "DEC.actions(" in app_js
    assert "brancherValidations(racine, apres, options = {})" in app_js and "options.annuler(" in app_js

    # Les vrais avatars des agents, jamais de dessin maison ; les textes de la page en français
    assert 'av("agent:" + ' in dec_js and "<svg" not in dec_js
    for libelle in ("Rien à décider, tout roule", "Autorisations", "Tâches bloquées", "Demandes de fusion", "Réessayer", "Annuler", "Retour au campement"):
        assert libelle in dec_js
    for libelle in (">Valider<", "Refuser", "Toujours autoriser", "Valider avec mes changements"):
        assert libelle in app_js.replace('"Valider"', ">Valider<") or libelle in dec_js
    # « Toujours autoriser » n'est jamais proposé là où le serveur le refuse
    for outil in ("demander_outil", "reviser_outils", "mail_envoyer", "forge_installer"):
        assert f'"{outil}"' in app_js.split("const SANS_TOUJOURS")[1].split("]")[0]

    # CSS placé avant Réglages > Téléphone Android : cibles tactiles d'au moins 48 px, mode calme respecté
    assert css.index("/* --- À décider (#/cartes)") < css.index("/* Réglages > Téléphone Android")
    assert int(re.search(r"\.dec-btn \{[^}]*min-height: (\d+)px", css).group(1)) >= 48
    assert "body.moins-animations .dec-sq" in css and "prefers-reduced-motion: reduce" in css

    # Service worker et serveur statique
    assert '"/s/decider.js"' in sw and serveur.count('"decider.js"') == 2
    client = TestClient(creer_app(g, None, {"testserver"}))
    r = client.get("/s/decider.js")
    assert r.status_code == 200 and "export function decider" in r.text
    assert client.get("/sw.js").status_code == 200


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_anciennete_urgence_et_genres():
    script = (
        "import { _pour_tests as t } from %s;"
        "const m = Date.parse('2026-12-20T12:00:00+01:00');"
        "const il = (min) => new Date(m - min * 60000).toISOString();"
        "const v = (id, genre, outil) => ({ id, outil: outil || 'x', details: genre ? { genre } : null });"
        "console.log(JSON.stringify({"
        "d: [0, 5, 59, 60, 300, 1500, 3000].map((min) => t.depuis(il(min), m)),"
        "a: [0, 5, 45, 300].map((min) => t.age(il(min), m)),"
        "vide: t.age('', m),"
        "ordre: t.trier([v(1, null, 'mail_envoyer'), v(2, 'telephone'), v(3, 'achat'), v(4, null), v(5, 'publication')]).map((x) => x.id),"
        "n: [v(1, 'achat'), v(2, null, 'mail_envoyer'), v(3, null, 'inconnu'), v(4, 'telephone_secret')].map((x) => t.nature(x)[1]),"
        "p: [0, 1, 2, 11].map(t.phraseTotal) }));"
    ) % json.dumps((STATIQUE / "decider.js").resolve().as_uri())
    r = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    assert r["d"] == ["", "5 min", "59 min", "1 h", "5 h", "1 jour", "2 jours"]
    assert [x["texte"] for x in r["a"]] == ["à l'instant", "il y a 5 min", "il y a 45 min", "il y a 5 h"]
    assert [x["gravite"] for x in r["a"]] == ["recent", "recent", "long", "tres-long"]
    assert r["vide"] == {"texte": "", "gravite": "recent"}
    assert r["ordre"] == [3, 2, 5, 1, 4]          # argent, puis téléphone et publication, puis le reste ; chacun du plus ancien au plus récent
    assert r["n"] == ["Achat", "Mail", "Autorisation", "Mot de passe"]
    assert r["p"] == ["Rien ne t'attend", "1 chose t'attend", "2 choses t'attendent", "11 choses t'attendent"]

