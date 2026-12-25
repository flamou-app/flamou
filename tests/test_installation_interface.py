"""Carte « installer un outil » (installations.js) : branchements dans la page, formatage (tailles, temps restant), états de la carte
(proposition, place insuffisante, suivi, erreur, installé, refusé), accessibilité, mode calme."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde.web.serveur import creer_app

STATIQUE = Path("guilde/web/statique")


def test_carte_installation_branchee_dans_la_page(g):
    mod = (STATIQUE / "installations.js").read_text(encoding="utf-8")
    app_js = (STATIQUE / "app.js").read_text(encoding="utf-8")
    dec = (STATIQUE / "decider.js").read_text(encoding="utf-8")
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    sw = (STATIQUE / "sw.js").read_text(encoding="utf-8")

    # app.js : module branché ; la carte de genre « installation » ne passe plus par la carte générale ; le fil et À décider la montrent
    assert 'from "/s/installations.js"' in app_js and "const INST = installations({" in app_js
    assert 'if (v.details?.genre === "installation") return INST.html(v);' in app_js
    assert "INST.reprendre(" in app_js and 'd.type?.startsWith("installation_")' in app_js and "INST.recevoir(d);" in app_js
    assert "installations: () => INST.actives()" in app_js
    assert "installation: [" in dec and "d.installations.length" in dec

    # module : bonnes routes, rien ne part sans clic, accessibilité, aucun appel vers l'extérieur, liens sûrs
    for route in ('"/api/installations"', '"accepter"', '"refuser"', '"annuler"', '"reprendre"'):
        assert route in mod
    for attr in ('role="progressbar"', 'aria-valuenow', 'aria-live="polite"', 'role="alert"', 'role="group"', "data-inst-tous"):
        assert attr in mod
    for texte in ("Donner cet outil à tous les agents", "est téléchargé avant ton accord.", "Accepter et installer", "Refuser", "Reprendre",
                  "Annuler l'installation", "Licence", "Place libre", "Annulation en cours", "<details", "inst-details"):
        assert texte in mod
    assert "fetch(" not in mod and "XMLHttpRequest" not in mod and 'rel="noopener noreferrer"' in mod

    # CSS avant « Réglages > Téléphone Android » ; boutons de 56 px sur téléphone ; mode calme (classe et préférence du système)
    assert css.index("/* Installer un outil à la demande (installations.js)") < css.index("/* Réglages > Téléphone Android")
    assert ".inst-actions .dec-btn { flex: none; width: 100%; min-height: 56px; }" in css
    assert "body.moins-animations .inst-barre.indet span { animation: none;" in css and "@media (prefers-reduced-motion: reduce)" in css

    # service worker, serveur statique, cache
    assert '"/s/installations.js"' in sw and 'const CACHE = "guilde-v122";' in sw
    assert (STATIQUE.parent / "serveur.py").read_text(encoding="utf-8").count('"installations.js"') == 2
    client = TestClient(creer_app(g, None, {"testserver"}))
    r = client.get("/s/installations.js")
    assert r.status_code == 200 and "export function installations" in r.text
    assert client.get("/api/installations").status_code in (200, 401, 403)


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_formats_et_etats_de_la_carte():
    script = (
        "import { _pour_tests as t } from %s;"
        "console.log(JSON.stringify({"
        "o: [0, 900, 1500, 54321, 5400000, 1900000000, 5400000000].map(t.octets),"
        "v: [0, 18000000, 2500].map(t.vitesse),"
        "r: [null, undefined, 4, 30, 59, 61, 120, 150, 3599, 3900, 7500].map(t.resteTexte),"
        "p: [-3, 0, 41.6, 99.9, 100, 250, 'x'].map(t.pourcentAffiche),"
        "m: [{etat:'absent'}, {etat:'proposee'}, {etat:'en_cours'}, {etat:'pret'}, {etat:'echec'}, {etat:'interrompu'}, {etat:'annulee'},"
        " {etat:'absent', refusee:true}, {etat:'echec', refusee:true}].map(t.mode),"
        "e: [t.empechement({plateforme_ok:true, place_libre:9e9, place_requise:6e9}), t.empechement({plateforme_ok:true, place_libre:2e9, place_requise:6e9}),"
        " t.empechement({plateforme_ok:false, raison_si_non:'pas de version pour ce PC'}), t.empechement({plateforme_ok:true})],"
        "s: [t.source('https://huggingface.co/google/gnm-v4'), t.source('javascript:alert(1)'), t.source('https://www.github.com/x'), t.source('pas une adresse')] }));"
    ) % json.dumps((STATIQUE / "installations.js").resolve().as_uri())
    r = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    nb = "\u00a0"
    assert r["o"] == ["0" + nb + "o", "900" + nb + "o", "2" + nb + "Ko", "54" + nb + "Ko", "5" + nb + "Mo", "1,9" + nb + "Go", "5,4" + nb + "Go"]
    assert r["v"] == ["", "18" + nb + "Mo/s", "3" + nb + "Ko/s"]
    assert r["r"] == ["", "", "quelques secondes restantes", "moins d'une minute restante", "moins d'une minute restante", "1 min restante", "2 min restantes",
                      "3 min restantes", "1 h 00 restantes", "1 h 05 restantes", "2 h 05 restantes"]
    assert r["p"] == [0, 0, 42, 99, 99, 99, 0]
    assert r["m"] == ["proposition", "proposition", "suivi", "fini", "erreur", "erreur", "erreur", "refuse", "refuse"]
    assert r["e"][0] == "" and "il en faut au moins 6,0" in r["e"][1] and "il en reste 2,0" in r["e"][1] and "pas de version pour ce PC" in r["e"][2] and r["e"][3] == ""
    assert r["s"][0] == {"url": "https://huggingface.co/google/gnm-v4", "nom": "huggingface.co"} and r["s"][1] is None
    assert r["s"][2]["nom"] == "github.com" and r["s"][3] is None


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_rendu_de_la_carte_dans_chaque_etat():
    script = (
        "globalThis.document = { addEventListener() {}, querySelectorAll: () => [], querySelector: () => null, activeElement: null, hidden: false };"
        "globalThis.CSS = { escape: (s) => s };"
        "import(%s).then(async ({ installations }) => {"
        "const esc = (x) => String(x ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/\"/g,'&quot;');"
        "const ico = (n) => '<svg data-i=\"'+n+'\"></svg>', av = (k) => '<av '+k+'>';"
        "const E = { agents: { majordome: { id: 'majordome', nom: 'Majordome' } } };"
        "const tete = (v, phrase) => '<tete n=\"'+v.id+'\">'+phrase+'</tete>';"
        "const I = installations({ E, api: async () => ({ installations: [] }), esc, ico, av, toast() {}, erreur() {}, calme: () => false, tete });"
        "const base = { genre: 'installation', id: 'gnm', nom: 'Transformer un visage en tête 3D', phrase: 'Une photo de visage devient une tête 3D.', outils: ['visage_en_3d'],"
        " licence: 'Apache 2.0', mentions: ['Modèles de Google : mention à garder.'], sources: ['https://huggingface.co/google/gnm-v4', 'javascript:alert(1)'],"
        " taille_octets: 5400000000, taille_texte: 'environ 5,4 Go', place_requise: 6480000000, place_libre: 90000000000,"
        " elements: [{libelle: 'Fichiers de l\\'outil', taille_octets: 1900000000}, {libelle: 'Python officiel portable', taille_octets: 60000000}],"
        " python_portable: { necessaire: true, taille_octets: 60000000, taille_texte: '60 Mo', phrase: 'Python officiel portable (60 Mo), nécessaire ici.', source: 'https://github.com/x' },"
        " plateforme_ok: true, raison_si_non: '', donner_a_tous: false, agent: 'majordome' };"
        "const v = (d) => ({ id: 12, agent: 'majordome', nom: 'Majordome', fil: 'prive:majordome', cree_le: '2026-12-20T03:00:00', details: d });"
        "const normal = I.html(v(base));"
        "const plein = I.html(v({ ...base, id: 'gros', place_libre: 2000000000 }));"
        "I.recevoir({ type: 'installation_progression', id_installation: 'gnm', etape: 'telechargement', etape_libelle: 'Téléchargement des modèles', pourcent: 42, octets_faits: 2268000000,"
        " octets_total: 5400000000, vitesse: 18000000, reste_s: 120, indetermine: false });"
        "await new Promise((r) => setTimeout(r, 20));"
        "const suivi = I.html(v(base)), s1 = I.etat('gnm');"
        "I.recevoir({ type: 'installation_progression', id_installation: 'gnm', etape: 'paquets', etape_libelle: 'Installation des paquets', pourcent: 10, octets_faits: 0, octets_total: 0, vitesse: 0, reste_s: null, indetermine: true });"
        "const ind = I.etat('gnm');"
        "console.log(JSON.stringify({ normal, plein, suivi, etatSuivi: [s1.etat, s1.progression.pourcent], ind: ind.progression.indetermine, pourcentIndet: ind.progression.pourcent }));"
        "});"
    ) % (json.dumps((STATIQUE / "installations.js").resolve().as_uri()),)
    r = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)

    n = r["normal"]
    # proposition : titre, phrase, taille, place, licence et mentions visibles, source en lien discret (jamais javascript:), Python portable, case décochée
    assert "<b>Majordome</b> veut installer <b>Transformer un visage en tête 3D</b>" in n and "Une photo de visage devient une tête 3D." in n
    assert "environ 5,4" in n and "90,0" in n and "il en faut 6,5" in n and "Apache 2.0" in n and "Modèles de Google : mention à garder." in n
    assert 'href="https://huggingface.co/google/gnm-v4"' in n and "javascript:" not in n and 'rel="noopener noreferrer"' in n
    assert "Python officiel portable (60 Mo), nécessaire ici." in n and "1,9" in n
    assert 'data-inst-tous' in n and " checked" not in n and 'data-inst-act="accepter"' in n and 'data-inst-act="refuser"' in n
    assert 'data-mode="proposition"' in n and "Rien n'est téléchargé avant ton accord." in n and 'role="alert"' not in n
    # place insuffisante : l'explication est dite, Accepter n'existe pas (seulement « Vérifier à nouveau »)
    p = r["plein"]
    assert 'role="alert"' in p and "Il manque de la place sur le disque" in p and 'data-inst-act="accepter"' not in p and 'data-inst-act="verifier"' in p
    assert 'data-inst-act="refuser"' in p
    # suivi : barre déterminée annoncée, étape en clair, octets, vitesse, temps restant, Annuler, annonce polie
    s = r["suivi"]
    assert 'data-mode="suivi"' in s and 'role="progressbar"' in s and 'aria-valuenow="42"' in s and "42 %" in s
    assert "Étape 1 sur 3" in s and "Téléchargement des fichiers de l'outil" in s and "Téléchargement des modèles" not in s
    assert "2,3" in s and "5,4" in s and "18" in s and "2 min restantes" in s and 'data-inst-act="annuler"' in s and 'aria-live="polite"' in s
    assert 'data-inst-act="accepter"' not in s and "indet" not in s.split('class="inst-barre')[1].split('"')[0]
    assert r["etatSuivi"] == ["en_cours", 42]
    # une étape sans mesure (paquets) : barre indéterminée, pas de pourcentage inventé
    assert r["ind"] is True


@pytest.mark.skipif(shutil.which("node") is None, reason="Node n'est pas installé sur ce PC")
def test_carte_courte_etapes_en_clair_annulation_et_repli():
    script = (
        "globalThis.document = { addEventListener() {}, querySelectorAll: () => [], querySelector: () => null, activeElement: null, hidden: false };"
        "globalThis.CSS = { escape: (s) => s };"
        "import(%s).then(async ({ installations }) => {"
        "const esc = (x) => String(x ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');"
        "const ico = (n) => '<svg data-i=\"'+n+'\"></svg>', av = (k) => '<av '+k+'>';"
        "const I = installations({ E: { agents: {} }, api: async () => ({ installations: [] }), esc, ico, av, toast() {}, erreur() {}, calme: () => false, tete: (v, p) => p });"
        "const base = { genre: 'installation', id: 'gnm', nom: 'Outil', phrase: 'Une phrase.', licence: 'Apache 2.0', mentions: ['M1'],"
        " sources: ['https://huggingface.co/a', 'https://huggingface.co/b', 'https://huggingface.co/c', 'https://github.com/x'],"
        " taille_octets: 5400000000, taille_texte: 'environ 5,4 Go', place_requise: 6480000000, place_libre: 90000000000, plateforme_ok: true };"
        "const v = (d) => ({ id: 1, agent: 'a', fil: 'f', cree_le: '2026-12-20T03:00:00', details: d });"
        "const prop = I.html(v(base));"
        "I.recevoir({ type: 'installation_progression', id_installation: 'gnm', etape: 'paquets', etape_libelle: 'Installation des paquets Python : tensorflow_intel-2.20.0-cp312-cp312-win_amd64.whl', pourcent: 80, octets_faits: 1, octets_total: 9, vitesse: 5, indetermine: false });"
        "await new Promise((r) => setTimeout(r, 20));"
        "const suivi = I.html(v(base));"
        "const rend = async (extra) => { const el = { innerHTML: '' }; const J = installations({ E: { agents: {} }, api: async () => ({ installations: [{ ...base, id: 'gnm', ...extra }] }), esc, ico, av, toast() {}, erreur() {}, calme: () => false, tete: (v, p) => p });"
        " await J.reprendre([{ el, texte: 'Majordome veut installer Outil sur ce PC', refusee: false }]); return el.innerHTML; };"
        "const annule = await rend({ etat: 'en_cours', annulation: true, progression: { etape: 'telechargement', pourcent: 40 } });"
        "const fin = await rend({ etat: 'annulee', reprise_possible: true });"
        "const echec = await rend({ etat: 'echec', erreur: 'Disque plein', reprise_possible: true });"
        "const fraiche = await rend({ etat: 'pret', fraiche: true });"
        "const mini = await rend({ etat: 'pret', fraiche: false });"
        "console.log(JSON.stringify({ prop, suivi, annule, fin, echec, fraiche, mini }));"
        "process.exit(0);"
        "});"
    ) % (json.dumps((STATIQUE / "installations.js").resolve().as_uri()),)
    r = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    p = r["prop"]
    # haut de carte : taille et place libre, boutons, case ; le reste est replié dans « Détails »
    assert p.index("inst-resume") < p.index('data-inst-act="accepter"') < p.index("<details") and p.index("data-inst-tous") < p.index('data-inst-act="accepter"')
    assert p.index("Apache 2.0") > p.index("<details") and p.count("huggingface.co") == 2 and p.count('class="inst-source"') == 2
    # étapes en clair : jamais un nom de paquet ni de fichier
    s = r["suivi"]
    assert "Étape 3 sur 3" in s and "Installation des composants Python" in s and "tensorflow" not in s and ".whl" not in s and "1 o sur" not in s
    # annulation : dite tout de suite, sans bouton Annuler ; puis badge neutre « Annulée » sans alerte ; une vraie erreur garde l'alerte
    a = r["annule"]
    assert "Annulation en cours" in a and 'aria-live="polite"' in a and 'data-inst-act="annuler"' not in a
    assert "Annulée" in r["fin"] and 'data-inst-act="reprendre"' in r["fin"] and 'role="alert"' not in r["fin"] and "inst-etat annulee" in r["fin"]
    assert 'role="alert"' in r["echec"] and "Disque plein" in r["echec"]
    # installé : carte qui se replie d'elle-même en une ligne
    assert 'data-inst-act="plier"' in r["fraiche"] and "inst-mini" in r["mini"] and "installé" in r["mini"] and "data-inst-act" not in r["mini"]


def test_fichiers_3d_et_bibliotheque_lisibles():
    medias = (STATIQUE / "medias.js").read_text(encoding="utf-8")
    bib = (STATIQUE / "bibliotheque.js").read_text(encoding="utf-8")
    app_js = (STATIQUE / "app.js").read_text(encoding="utf-8")
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    assert '"glb"' in medias and 'genre: "modele3d"' in medias and "nomCoupe(" in medias and "nomCoupe(" in bib and "modele3d" in bib
    assert 'arg.endsWith("/bibliotheque")' in app_js
    assert ".bib-etoile-tuile { top: auto; bottom: 4px; }" in css
    assert css.index(".inst-details") < css.index("/* Réglages > Téléphone Android")


def test_etape_toi_menu_langue_anglais_par_defaut_et_bascule_francais():
    parcours = (STATIQUE / "parcours.js").read_text(encoding="utf-8")
    i18n_js = (STATIQUE / "i18n.js").read_text(encoding="utf-8")
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    textes = {lg: set(json.loads((STATIQUE.parent.parent / "locales" / f"{lg}.json").read_text(encoding="utf-8")).values()) for lg in ("fr", "en")}

    # le menu : English puis Français, avec les noms partagés par toute l'interface
    assert 'id="pp-langue"' in parcours and '["en", "fr"].map((code) =>' in parcours
    assert 'fr: "Français", en: "English"' in i18n_js
    # au tout premier lancement : l'anglais, sauf si le français a été choisi ici
    assert 'choisie = localStorage.getItem("flamou.langue")' in parcours and 'const CLE_STOCKAGE = "flamou.langue";' in i18n_js
    assert 'const code = choisie === "fr" ? "fr" : "en"' in parcours and "!E.moi?.langue_definie" in parcours

    for attendu in ("Let's get acquainted", "Your first name or nickname", "Casual", "Formal", "Pronouns (optional)", "Continue"):
        assert attendu in textes["en"], f"manque {attendu!r}"
    for attendu in ("Faisons connaissance", "Ton prénom ou surnom", "Les agents te disent", "Continuer"):
        assert attendu in textes["fr"], f"manque {attendu!r}"

    # ce qui est déjà écrit reste quand on change de langue, et le choix vaut pour toute l'application
    assert "garderBrouillon({ nom:" in parcours and "...lireBrouillon()" in parcours
    assert '$("#pp-langue")?.addEventListener("change"' in parcours and "definirLangue(e.target.value)" in parcours

    assert ".pp-langue-select" in css
    assert css.index(".pp-langue-select") < css.index("/* Réglages > Téléphone Android")
