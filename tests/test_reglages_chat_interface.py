"""Réglages de la conversation (reglages-chat.js) : branchements dans la page, accessibilité, logique du réglage affiché tout de suite."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde.web.serveur import creer_app

STATIQUE = Path("guilde/web/statique")


def test_barre_de_reglages_branchee_dans_la_conversation(g):
    mod = (STATIQUE / "reglages-chat.js").read_text(encoding="utf-8")
    app_js = (STATIQUE / "app.js").read_text(encoding="utf-8")
    icones = (STATIQUE / "icones.js").read_text(encoding="utf-8")
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    sw = (STATIQUE / "sw.js").read_text(encoding="utf-8")

    # app.js : module branché, barre dans le formulaire de saisie (pas dans les échanges entre agents), synchro SSE, fermeture à la navigation
    assert 'from "/s/reglages-chat.js"' in app_js and "reglagesChat({ E, api, esc, ico, av, toast, erreur })" in app_js
    assert 'id="rc-barre"' in app_js and "class=\"saisie avec-reglages\"" in app_js
    assert "if (!lecture) RC.monter(f);" in app_js and "RC.fermer();" in app_js
    assert 'd.type === "reglages_chat"' in app_js and "RC.recevoir(d);" in app_js

    # module : bonnes routes, en-tête de modification laissé à api(), accessibilité, confirmation pour « Autonome », aucun appel vers l'extérieur
    assert '"/api/fils/" + encodeURIComponent(fil) + "/reglages-chat"' in mod and 'methode: "PATCH"' in mod
    for attr in ('aria-pressed', 'aria-expanded', 'aria-haspopup="dialog"', 'aria-disabled="true"', 'role="radiogroup"', 'role="radio"', 'aria-checked'):
        assert attr in mod
    for libelle in ("Recherche sur le web", "Raisonnement", "Avancé", "Recommandé", "Pour tous les membres", "Agent par agent", "Selon l'agent"):
        assert libelle in mod
    assert "sans ton accord" in mod and "fetch(" not in mod and "XMLHttpRequest" not in mod
    # ordre de la saisie : + · champ · globe/ampoule · micro · envoyer · autonomie ; infobulles accessibles (rôle, aria-describedby, Échap)
    zone = app_js[app_js.index('id="rc-barre"'):]
    assert zone.index('id="rc-barre"') < zone.index('class="rond micro"') < zone.index('class="rond envoyer"') < zone.index('id="rc-auto"')
    assert 'role", "tooltip"' in mod and "aria-describedby" in mod and '"Escape"' in mod and "export function infobulles" in mod
    assert ".infobulle {" in css and "body.moins-animations .infobulle" in css

    # icônes : globe (déjà là) et ampoule
    assert "  ampoule: " in icones and "  globe: " in icones

    # CSS avant « Réglages > Téléphone Android » ; téléphone : cibles de 44 px, champ sur toute la largeur ; mode calme
    assert css.index("/* Réglages de la conversation, à droite du champ") < css.index("/* Réglages > Téléphone Android")
    assert ".rc-bascule { width: 44px; height: 44px; }" in css and "flex: 1 0 100%" in css and "min-height: 44px" in css
    assert "body.moins-animations .rc-menu" in css and ".rc-bascule.indispo" in css

    # service worker, serveur statique, cache
    assert '"/s/reglages-chat.js"' in sw and 'const CACHE = "guilde-v122";' in sw
    assert (STATIQUE.parent / "serveur.py").read_text(encoding="utf-8").count('"reglages-chat.js"') == 2
    client = TestClient(creer_app(g, None, {"testserver"}))
    r = client.get("/s/reglages-chat.js")
    assert r.status_code == 200 and "export function reglagesChat" in r.text
    assert client.get("/sw.js").status_code == 200


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_reglage_affiche_tout_de_suite_et_rendu_de_la_barre():
    script = (
        "import { _pour_tests as t } from %s;"
        "const choix = [{id:'prudent',libelle:'Prudent',resume:'a'},{id:'equilibre',libelle:'Équilibré',resume:'b'},{id:'autonome',libelle:'Autonome',resume:'c'}];"
        "const etat = { fil:'salon:x', autonomie:{ niveau:'equilibre', libelle:'Équilibré', choix, note:'N',"
        " agents:[{id:'a',nom:'Anne',niveau:'equilibre',libelle:'Équilibré'},{id:'b',nom:'Bob',niveau:'equilibre',libelle:'Équilibré'}] },"
        " recherche_en_ligne:{actif:false,disponible:true,raison:null,resume:'Cherche.'}, raisonnement:{actif:false,disponible:false,raison:'Pas avec Claude.',resume:'Réfléchit.'} };"
        "const esc = (x) => String(x).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/\"/g,'&quot;');"
        "const ico = (n) => '<svg data-i=\"'+n+'\"></svg>', av = (k) => '<av '+k+'>';"
        "const un = t.appliquer(etat, { autonomie:'prudent', agent:'a' });"
        "const tous = t.appliquer(un, { autonomie:'autonome' });"
        "const web = t.appliquer(etat, { recherche_en_ligne:true });"
        "console.log(JSON.stringify({ un: [un.autonomie.niveau, un.autonomie.libelle, un.autonomie.agents.map(a=>a.niveau)],"
        " tous: [tous.autonomie.niveau, tous.autonomie.libelle], web: [web.recherche_en_ligne.actif, etat.recherche_en_ligne.actif],"
        " barre: t.barreHtml(web, {esc, ico}), puce: t.puceHtml(web, {esc, ico}), menu: t.menuHtml(un, {esc, ico, av, salon:true}), prive: t.menuHtml(etat, {esc, ico, av, salon:false, nomFil:'Anne'}) }));"
    ) % json.dumps((STATIQUE / "reglages-chat.js").resolve().as_uri())
    r = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    # un seul agent change : le salon passe en « Selon l'agent » ; tous : un niveau unique ; l'état d'origine n'est pas modifié
    assert r["un"] == ["mixte", "Selon l'agent", ["prudent", "equilibre"]]
    assert r["tous"] == ["autonome", "Autonome"] and r["web"] == [True, False]
    # barre : globe actif (pressé + pastille de coche), raisonnement indisponible (grisé, expliqué, jamais pressé)
    barre = r["barre"]
    assert 'data-rc="recherche_en_ligne"' in barre and 'aria-pressed="true"' in barre and 'class="rc-bascule rc-recherche_en_ligne actif"' in barre
    assert 'rc-raisonnement indispo' in barre and 'aria-disabled="true"' in barre and "Pas avec Claude." in barre and 'data-i="cadenas"' in barre
    # infobulles : titre, sous-texte et état (la raison de l'indisponibilité reste lisible) ; l'autonomie est une pastille à part, tout à droite
    assert 'data-tip="Recherche sur le web"' in barre and "L&#39;agent s&#39;informe" in barre.replace("'", "&#39;") and 'data-tip-etat="Activée"' in barre
    assert 'data-tip-etat="Indisponible : Pas avec Claude."' in barre and 'data-tip="Raisonnement"' in barre and "rc-puce" not in barre
    puce = r["puce"]
    assert 'aria-label="Autonomie : Équilibré"' in puce and 'rc-barres n2' in puce and 'data-tip-sous=' in puce
    # menu d'un salon : « Pour tous », niveau par agent, état mixte, note de sécurité ; « Autonome » signalé
    menu = r["menu"]
    assert "Pour tous les membres" in menu and "Selon l'agent" in menu and "Agent par agent" in menu and "Anne" in menu and "<av agent:b>" in menu
    assert 'data-agent="a" data-niveau="prudent" aria-pressed="true"' in menu and 'role="radio" aria-checked="false" data-niveau="autonome"' in menu and "<dt>Prudent</dt><dd>a</dd>" in menu and ">N<" in menu
    assert 'aria-checked="true"' not in menu.split("Agent par agent")[0]
    # conversation privée : pas de liste par agent, titre au nom de l'agent
    assert "Agent par agent" not in r["prive"] and "Autonomie de Anne" in r["prive"] and 'aria-checked="true"' in r["prive"] and "Avancé" in r["prive"] and "Recommandé" in r["prive"]

