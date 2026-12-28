"""Les étapes d'un agent au travail : regroupées, en clair, et effacées dès qu'il écrit sa réponse."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import appel

from guilde import sites
from guilde.outils import externe

STATIQUE = Path(__file__).resolve().parent.parent / "guilde" / "web" / "statique"


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_les_etapes_s_effacent_quand_il_ecrit(tmp_path):
    (tmp_path / "i18n.mjs").write_text("export const t = (c, d, v = {}) => d.replace(/\\{(\\w+)\\}/g, (_, k) => v[k]);")
    (tmp_path / "presence.mjs").write_text("export const genreOutil = () => 'globe';")
    source = (STATIQUE / "etapes.js").read_text(encoding="utf-8")
    (tmp_path / "etapes.mjs").write_text(source.replace("/s/i18n.js", "./i18n.mjs").replace("/s/presence-bureau.js", "./presence.mjs"), encoding="utf-8")
    (tmp_path / "essai.mjs").write_text(r"""
import { htmlEtapes, noterEtape, noterTexte } from "./etapes.mjs";
const o = { esc: (x) => String(x).replace(/</g, "&lt;"), ico: (n) => `[${n}]`, libelle: (e) => e.nom }, x = { texte: "" }, r = [];
const voir = () => r.push(htmlEtapes(x, o)), faire = (id, nom, etat = "fin", plus = {}) => noterEtape(x, { id, nom, etat, ...plus });
voir();
faire(1, "web_chercher", "debut", { requete: "<b>météo" }); voir();
faire(1, "web_chercher"); for (const i of [2, 3, 4]) faire(i, "web_lire"); voir();
noterTexte(x, "\n", 100); voir(); const sons = [noterTexte(x, "Voilà", 100), noterTexte(x, " a", 900)]; voir();
faire(5, "a"); faire(6, "b"); faire(7, "c", "erreur"); voir();
sons.push(noterTexte(x, "b", 2000), noterTexte(x, "c", 3400), noterTexte(x, "d", 3600), noterTexte(x, "e", 6000)); r.push(sons);
const y = { texte: "" }, S = (n) => ({ sites: [{ url: `https://${n}.example/`, site: n }] });
noterEtape(y, { id: 1, nom: "web_chercher", etat: "fin", ...S("trouve") }); r.push(htmlEtapes(y, o)); noterEtape(y, { id: 2, nom: "web_lire", etat: "debut", ...S("lu") }); r.push(htmlEtapes(y, o));
console.log(JSON.stringify(r));""", encoding="utf-8")
    p = subprocess.run(["node", str(tmp_path / "essai.mjs")], capture_output=True, text=True, timeout=30)
    assert p.returncode == 0, p.stderr
    vide, cherche, lues, retour, ecrit, reprise, sons, trouves, lus = json.loads(p.stdout)
    assert "Réfléchit…" in vide
    assert "« &lt;b>météo »" in cherche and "Réfléchit" not in cherche
    assert lues.count("web_lire") == 1 and "×3" in lues and "Réfléchit…" in lues
    assert retour == lues and ecrit == "", "un retour à la ligne ne compte pas, un mot oui"
    assert "2 étapes avant" in reprise and "[attention]" in reprise
    assert 'href="https://trouve.example/"' in trouves and "trouve" not in lus and 'href="https://lu.example/"' in lus
    assert sons == [False, False, False, False, True, False], "un seul son, quand il écrit pour de bon"


def test_les_sites_consultes_en_liens(g):
    vus = []
    g.moteur.sur_outil = lambda agent, fil, d: vus.append(d)
    ctx = type("C", (), {"fil": type("F", (), {"id": "prive:majordome"})})
    for url in ("https://www.meteo.example/amiens", "http://[cassé", "javascript:alert(1)", "https://moi:mdp@site.example/", 'https://a.example/"onclick=x', None):
        g.moteur._signaler_outil(g.moteur.agent("majordome"), ctx, "web_lire", {"id": "1", "function": {"arguments": json.dumps({"url": url})}}, "debut")
    assert [d.get("sites") for d in vus] == [[{"url": "https://www.meteo.example/amiens", "site": "meteo.example"}]] + [None] * 5


def test_les_sources_d_un_tour():
    trouve = externe("web", json.dumps([{"titre": "A", "url": "https://a.example/1"}, {"titre": "B", "url": "https://b.example/"}], indent=1))
    recherche = [{"role": "assistant", "tool_calls": [appel("web_chercher", requete="météo")]}]
    recherche.append({"role": "tool", "tool_call_id": recherche[0]["tool_calls"][0]["id"], "content": json.dumps({"requete": "météo", "resultats": trouve})})
    assert [x["site"] for x in sites.d_un_tour(recherche)] == ["a.example", "b.example"], "rien d'ouvert : les pages trouvées"
    lectures = []
    for url, contenu in (("https://a.example/1", "{}"), ("https://a.example/1", "{}"), ("https://panne.example/", '{"erreur": "x"}')):
        a = appel("web_lire", url=url)
        lectures += [{"role": "assistant", "tool_calls": [a]}, {"role": "tool", "tool_call_id": a["id"], "content": contenu}]
    assert sites.d_un_tour(recherche + lectures) == [{"url": "https://a.example/1", "site": "a.example"}], "les pages lues, sans doublon ni échec"
