"""Tests du sélecteur de modèle d'IA en haut à droite (pilule, menu déroulant, tri performance et barre de téléchargement)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde.web.serveur import creer_app

STATIQUE = Path(__file__).resolve().parent.parent / "guilde" / "web" / "statique"


def test_syntaxe_js_selecteur():
    node = shutil.which("node")
    if not node:
        pytest.skip("node absent")
    for nom in ("selecteur-modele.js", "app.js", "sw.js"):
        r = subprocess.run(
            [node, "--check", "--input-type=module"],
            input=(STATIQUE / nom).read_text(encoding="utf-8"),
            capture_output=True,
            text=True,
        )
        assert r.returncode == 0, f"{nom}: {r.stderr}"


def test_html_sw_et_route_statique(g):
    html = (STATIQUE / "index.html").read_text(encoding="utf-8")
    assert 'id="selecteur-modele"' in html
    assert '<button type="button" id="serveur"' in html
    assert 'aria-haspopup="dialog"' in html
    assert 'aria-expanded="false"' in html
    assert 'aria-controls="menu-modele-ia"' in html
    assert 'id="menu-modele-ia"' in html

    sw = (STATIQUE / "sw.js").read_text(encoding="utf-8")
    assert 'const CACHE = "guilde-v120";' in sw
    assert '"/s/selecteur-modele.js"' in sw

    client = TestClient(creer_app(g, None, {"testserver"}))
    r = client.get("/s/selecteur-modele.js")
    assert r.status_code == 200
    assert "trierCataloguePerformance" in r.text


def test_css_mode_calme_et_placement():
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    idx_sm = css.index("/* Sélecteur de modèle d'IA en haut à droite")
    idx_tel = css.index("/* Réglages > Téléphone Android")
    assert idx_sm < idx_tel
    bloc = css[idx_sm:idx_tel]
    assert "body.moins-animations .selecteur-modele-btn" in bloc
    assert "body.moins-animations .pp-bandeau-dl-barre" in bloc
    assert "@media (prefers-reduced-motion: reduce)" in bloc
    assert ".menu-modele-ia" in bloc


def test_logique_tri_pilule_et_barre_telechargement():
    node = shutil.which("node")
    if not node:
        pytest.skip("node absent")
    mod_url = (STATIQUE / "selecteur-modele.js").as_uri()
    script = f"""
import {{
  trierCataloguePerformance,
  libellePiluleModele,
  bandeauTelechargementModeleHtml,
  construireCatalogueModeles,
}} from {json.dumps(mod_url)};

const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}}[c]));

// 1. Tri du plus rapide (haut) au plus performant (bas)
const desordre = [
  {{ id: "qwen4-q6", nom: "Qwen4 haute précision", octets: 53e9 }},
  {{ id: "gemma4", nom: "Gemma 4", octets: 7e9 }},
  {{ id: "qwen35-petit", nom: "Qwen3.5 petit", octets: 3.4e9 }},
  {{ id: "qwen4-equilibre", nom: "Qwen4 équilibré", octets: 32e9 }},
  {{ id: "qwen35-moyen", nom: "Qwen3.5 moyen", octets: 6.6e9 }},
  {{ id: "qwen4-complet", nom: "Qwen4 complet", octets: 37e9 }},
  {{ id: "qwen4-leger", nom: "Qwen4 léger", octets: 29e9 }},
];
const trie = trierCataloguePerformance(desordre).map((x) => x.id);
const attendu = [
  "qwen35-petit",
  "qwen35-moyen",
  "gemma4",
  "qwen4-leger",
  "qwen4-equilibre",
  "qwen4-complet",
  "qwen4-q6",
];
if (JSON.stringify(trie) !== JSON.stringify(attendu)) {{
  throw new Error("Tri incorrect: " + JSON.stringify(trie));
}}

// 2. Pilule affiche le nom du modèle actif (jamais 'Modèle local prêt')
const pPret = libellePiluleModele({{ code: "pret", nom: "Qwen4 haute précision", texte: "Qwen4 haute précision prêt", aide: "Répond." }});
if (pPret.long !== "Qwen4 haute précision" || pPret.court !== "Qwen4 haute précision" || pPret.pastille !== "") {{
  throw new Error("Pilule prêt incorrecte: " + JSON.stringify(pPret));
}}

const pDl = libellePiluleModele(
  {{ code: "pret", nom: "Qwen4 équilibré" }},
  {{ dlActif: {{ id: "dl1", nom: "Gemma 4", etat: "en cours", fait: 3500000000, total: 7000000000 }} }}
);
if (!pDl.long.includes("50 %") || !pDl.enTelechargement || pDl.pastille !== "pause") {{
  throw new Error("Pilule téléchargement incorrecte: " + JSON.stringify(pDl));
}}

const pArret = libellePiluleModele({{ code: "pret", nom: "Gemma 4" }}, {{ arretGlobal: true }});
if (pArret.long !== "Tout est arrêté" || pArret.pastille !== "coupe") {{
  throw new Error("Pilule arrêt incorrecte: " + JSON.stringify(pArret));
}}

// 3. Barre de téléchargement réutilise exactement les classes onboarding (.pp-bandeau-dl)
const htmlDl = bandeauTelechargementModeleHtml(
  {{ id: "dl-gemma", nom: "Gemma 4", etat: "en_cours", pct: 64, volume: "4,5 Go / 7,1 Go", eta: "~2 min", erreur: "" }},
  esc
);
for (const attenduCls of ["pp-bandeau-dl", "pp-bandeau-dl-piste", "pp-bandeau-dl-barre", "pp-point pulse", 'aria-valuenow="64"', "Installation de Gemma 4", "4,5 Go / 7,1 Go"]) {{
  if (!htmlDl.includes(attenduCls)) throw new Error("Manquant dans barre DL: " + attenduCls);
}}

const htmlErr = bandeauTelechargementModeleHtml(
  {{ id: "dl-gemma", nom: "Gemma 4", etat: "erreur", pct: 0, volume: "", eta: "", erreur: "Connexion coupée" }},
  esc
);
if (!htmlErr.includes("pp-bandeau-dl erreur") || !htmlErr.includes("Réessayer")) {{
  throw new Error("Barre erreur incorrecte");
}}

// 4. Construction du catalogue compatible : filtre les modèles niveau "non" non installés et garde l'ordre rapide -> performant
const cat = construireCatalogueModeles(
  {{
    choix: [
      {{ id: "gemma4", nom: "Gemma 4", dossier: "gemma-4-12b", octets: 7e9, avis: {{ niveau: "ok" }}, etat: "absent" }},
      {{ id: "qwen4-q6", nom: "Qwen4 haute précision", dossier: "Qwen4-35B-A3B-UD-Q6_K_XL", octets: 53e9, avis: {{ niveau: "ok" }}, etat: "la", conseille: true }},
    ],
    autres: [
      {{ id: "qwen35-petit", nom: "Qwen3.5 petit", dossier: "Qwen3.5-4B", octets: 3.4e9, avis: {{ niveau: "ok" }}, etat: "absent" }},
      {{ id: "muse-glimmer-1.5-q4", nom: "Muse Glimmer 1.5", dossier: "Muse-Glimmer", octets: 17e9, avis: {{ niveau: "non" }}, etat: "absent" }},
    ],
  }},
  {{
    locaux: [{{ id: "Qwen4-35B-A3B-UD-Q6_K_XL", nom: "Qwen4 haute précision", actif: true, complet: true, octets: 53e9 }}],
    telechargements: [],
  }}
);
const ids = cat.modeles.map((x) => x.id);
if (JSON.stringify(ids) !== JSON.stringify(["qwen35-petit", "gemma4", "qwen4-q6"])) {{
  throw new Error("Catalogue filtré/trié incorrect: " + JSON.stringify(ids));
}}
if (!cat.modeles[2].actif || !cat.modeles[2].installe) {{
  throw new Error("Modèle actif non reconnu");
}}
console.log("NODE_LOGIC_OK");
"""
    r = subprocess.run([node, "--input-type=module"], input=script, capture_output=True, text=True)
    assert r.returncode == 0, f"stderr: {r.stderr}\nstdout: {r.stdout}"
    assert "NODE_LOGIC_OK" in r.stdout

