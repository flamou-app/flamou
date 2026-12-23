"""Réglages > Téléphone Android : la carte suit le contrat du moteur et n'injecte jamais un QR code non vérifié."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from aides.francais import en_francais

STATIQUE = Path("guilde/web/statique")


def _js():
    return en_francais((STATIQUE / "app.js").read_text(encoding="utf-8"))


def _bloc():
    js = _js().replace("\\'", "'")          # apostrophes échappées dans les chaînes JS
    debut = js.index("// --- réglages > Téléphone Android")
    # Sur la branche design, le bloc est suivi de la colonne rétractable ; sur la branche moteur, du retour.
    fins = [i for i in (js.find("// --- colonne de gauche rétractable", debut), js.find('$("#retour").addEventListener', debut)) if i != -1]
    assert fins, "fin du bloc Téléphone Android introuvable"
    return js[debut:min(fins)]


def test_la_section_telephone_android_est_dans_les_reglages():
    js = _js()
    assert re.search(r'id: "telephone-android".*nom: "Téléphone Android".*vue: \(\) => vueTelephone\(\)', js)
    assert 'id="tel-carte"' in _bloc()


def test_les_trois_etats_de_la_carte():
    b = _bloc()
    # Non connecté
    assert "Pilote ton téléphone Android depuis {{PRODUIT}}, en Wi-Fi local." in b
    assert "Connecter un téléphone" in b
    assert "Pilotage du téléphone pas encore disponible" in b          # moteur pas encore fusionné (404)
    assert "r.statut === 404" in b
    # Parcours en deux étapes
    assert '<p class="tel-indice">' in b and '"Étape {n} sur 2"' in b and "Installer l'appli Android" in b
    assert "Scanne avec l'appareil photo du téléphone pour télécharger l'appli Flamou" in b
    assert "qr_install_svg" in b and "url_apk" in b
    assert "L'appli est installée" in b
    assert "etapesTel(2)" in b and "Associer le téléphone" in b
    assert "qr_appairage_svg" in b and "code_manuel" in b and "expire_a" in b
    assert "Nouveau code" in b and "En attente du scan…" in b
    assert "tel-code" in b
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    assert re.search(r"\.tel-code\s*\{[^}]*monospace", css)
    assert re.search(r"\.tel-qr\s*\{[^}]*background: #fff", css)
    # Connecté
    for texte in ("Connecté", "Wi-Fi local", "Distance · Tailscale", "Pilotage en cours", "Couper maintenant",
                  "Toucher l'écran du téléphone coupe aussi immédiatement.", "Tester la connexion", "Prêt",
                  "Accès hors Wi-Fi (Tailscale)", "Dissocier", "message_fr", "conseil_fr", "session_active", "latence_ms", "modele"):
        assert texte in b, texte
    assert '<details class="tel-tailscale"' in b and '<details class="tel-tailscale" open' not in b


def test_les_six_endpoints_et_l_evenement():
    b = _bloc()
    for route in ("/api/telephone/etat", "/api/telephone/appairage/demarrer", "/api/telephone/tester",
                  "/api/telephone/dissocier", "/api/telephone/arreter", "/api/telephone/tailscale"):
        assert '"' + route + '"' in b, route
    assert 'd.type === "telephone.etat"' in _js()
    assert "evenementTelephone(d)" in _js()
    assert '"X-Guilde": "1"' in b                                     # même en-tête que les autres POST du front


def test_les_qr_codes_sont_verifies_avant_affichage():
    b = _bloc()
    assert 'new DOMParser().parseFromString(texte, "image/svg+xml")' in b
    assert 'racine.localName !== "svg"' in b
    assert 'nom.startsWith("on")' in b
    assert '"script"' in b and "foreignobject" in b
    assert "parsererror" in b
    # jamais d'injection brute du SVG reçu
    assert not re.search(r"innerHTML\s*=\s*[^;]*qr_(install|appairage)_svg", b)
    assert "importNode" in b and "replaceChildren" in b
    assert "lienApkSur" in b


def test_le_mode_calme_est_respecte():
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    # Plus de point qui pulse : rien ne bouge dans la carte, le mode calme est respecté.
    bloc_css = css[css.index("/* Réglages > Téléphone Android"):]
    assert "animation" not in bloc_css and "@keyframes" not in bloc_css
    assert "prefers-reduced-motion" in css


def test_la_syntaxe_javascript():
    node = shutil.which("node")
    if not node:
        pytest.skip("node absent")
    for nom in ("app.js", "sw.js"):
        r = subprocess.run([node, "--check", "--input-type=module"], input=(STATIQUE / nom).read_text(encoding="utf-8"),
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr


def test_aucun_mot_interdit_dans_la_carte():
    interdits = re.compile(r"\b" + "pie" + "rres?" + r"\b", re.I)
    for texte in (_bloc(), (STATIQUE / "app.css").read_text(encoding="utf-8"), Path(__file__).read_text(encoding="utf-8")):
        assert not interdits.search(texte)


def test_le_bloc_ne_redeclare_pas_tel_et_ne_partage_pas_les_classes_du_moteur():
    """Le moteur déclare déjà « const TEL » et style « .tel-carte » et « .tel-etapes » (fenêtre d'autorisation)."""
    b = _bloc()
    assert not re.search(r"\b(const|let|var)\s+TEL\s*=", b)
    assert 'verre tel-reglages" id="tel-carte"' in b
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    reglages = css[css.index("/* Réglages > Téléphone Android"):]
    assert ".tel-carte" not in reglages
    assert not re.search(r"(^|[,{]\s*)\.tel-etapes", reglages, re.M)


def test_le_svg_sans_xmlns_de_segno_recoit_l_espace_de_noms():
    b = _bloc()
    assert 'xmlns="' in b and "NS_SVG" in b


def test_le_qr_segno_sans_viewbox_est_mis_a_l_echelle_et_non_rogne():
    """segno écrit width/height sans viewBox : sans viewBox ajoutée, le SVG réduit par le CSS est rogné en bas à droite."""
    js = _js()
    debut = js.index("function poserQrTel(")
    corps = js[debut:js.index("\n}\n", debut)]
    assert 'noeud.hasAttribute("viewBox")' in corps                       # une viewBox existante est gardée
    assert 'noeud.setAttribute("viewBox", "0 0 " + w + " " + h)' in corps  # sinon déduite de width/height
    assert corps.index('setAttribute("viewBox"') < corps.index('removeAttribute("width")')
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    assert re.search(r"\.tel-qr svg\s*\{[^}]*width: 100%; height: 100%", css)
