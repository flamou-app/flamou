"""Dictée en direct (interface) : modules servis et mis en cache, branchement dans la saisie, pastille d'enregistrement, mode calme.
Le comportement dans un navigateur (micro simulé, texte en direct, annulation, erreurs) est vérifié à la main avec outils/captures.py ; ici, le câblage."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde.web.serveur import creer_app

STATIQUE = Path(__file__).resolve().parent.parent / "guilde" / "web" / "statique"


def lire(n):
    return (STATIQUE / n).read_text(encoding="utf-8")


def test_modules_de_la_dictee_sont_servis_et_mis_en_cache(g):
    serveur = (STATIQUE.parent / "serveur.py").read_text(encoding="utf-8")
    sw = lire("sw.js")
    for n in ("dictee.js", "dictee-worklet.js"):
        assert serveur.count('"%s"' % n) == 2 and '"/s/%s"' % n in sw          # liste blanche + empreinte de version, puis coquille du service worker
    assert 'const CACHE = "guilde-v118";' in sw
    client = TestClient(creer_app(g, None, {"testserver"}))
    r = client.get("/s/dictee-worklet.js")
    assert r.status_code == 200 and 'registerProcessor("dictee-micro"' in r.text and "blob:" not in r.text
    assert client.get("/s/dictee.js").status_code == 200


def test_worklet_ramene_le_son_a_16_khz_par_morceaux_de_100_ms():
    w = lire("dictee-worklet.js")
    assert "sampleRate / 16000" in w and "this.sortie.length >= 1600" in w and "Int16Array" in w


def test_saisie_branchee_sur_la_dictee_en_direct():
    app, dictee = lire("app.js"), lire("dictee.js")
    assert 'from "/s/dictee.js"' in app and "dictee({ esc, toast })" in app and "DICT.quitter();" in app
    assert ".dictee_direct && DICT.supporte()" in app and "else dicter(bouton);" in app        # sans dictée en direct : l'ancien comportement
    assert "if (DICT.surEnvoi()) return;" in app and '"dicter-annuler"' in app
    # ordre de la saisie : l'annulation précède le micro, qui précède l'envoi ; le champ est dans son conteneur (couche du texte provisoire)
    zone = app[app.index('class="champ-texte"'):]
    assert zone.index('id="rc-barre"') < zone.index('dict-annuler') < zone.index('class="rond micro"') < zone.index('class="rond envoyer"') < zone.index('id="rc-auto"')
    assert 'id="dict-fantome" aria-hidden="true"' in app and 'id="dict-info" aria-live="polite"' in app
    # le WebSocket ne s'ouvre qu'après le micro ; même hôte, sans en-tête ; PCM envoyé tel quel ; Échap annule ; rien n'est perdu
    assert dictee.index("getUserMedia") < dictee.index("new WebSocket(") and "/api/voix/dictee" in dictee and "X-Guilde" not in dictee
    assert '"/s/dictee-worklet.js"' in dictee and "AudioWorkletNode" in dictee and "blob:" not in dictee and "fetch(" not in dictee
    for mot in ('"Escape"', '"fin"', '"annuler"', "e.stable", "e.provisoire", "Finalisation…", "duree_max_s", "pagehide"):
        assert mot in dictee
    for code_ou_texte in ("Le micro est refusé", "Aucun micro", "Je n'entends rien", "Reste ", "Durée maximale"):
        assert code_ou_texte in dictee


def test_css_pastille_onde_et_mode_calme():
    css = lire("app.css")
    assert css.index("/* Dictée en direct") < css.index("/* Réglages > Téléphone Android")
    for regle in (".dict-prov {", ".saisie.dictee .rc-auto", ".dict-onde i {", ".dict-onde.calme i", ".saisie textarea.dicte", ".saisie .rond.micro.enregistre"):
        assert regle in css
    assert "body.moins-animations .dict-stop" in css and "prefers-reduced-motion: reduce) { .dict-stop" in css


def test_infobulle_suit_le_micro_qui_change_d_etat():
    assert "MutationObserver" in lire("reglages-chat.js")


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_messages_d_erreur_du_micro_en_francais():
    script = "import { messageMicro as m } from %s; console.log(JSON.stringify(['NotAllowedError','NotFoundError','NotReadableError','Autre'].map((n) => m({ name: n }))));" % json.dumps((STATIQUE / "dictee.js").resolve().as_uri())
    r = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    assert "refusé" in r[0] and "Aucun micro" in r[1] and "déjà utilisé" in r[2] and "ne démarre pas" in r[3]
