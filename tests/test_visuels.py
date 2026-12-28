"""Les réponses visuelles : lire ce qu'un agent écrit, dessiner sans laisser passer de HTML, et le dire en mots."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from guilde import contexte, visuels

JS = Path(__file__).resolve().parent.parent / "guilde" / "web" / "statique" / "visuels.js"
sans_node = pytest.mark.skipif(shutil.which("node") is None, reason="node absent")


def node(corps: str):
    script = f"import * as V from {json.dumps(JS.as_uri())};\n" + r"""
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const vis = (large = true, l = "fr") => V.visuels({ esc, ico: () => "", langue: () => l, etroit: () => !large });
const html = (langue, corps, large) => vis(large).bloc({ langue, corps, ferme: true });
""" + f"console.log(JSON.stringify((() => {{ {corps} }})()));"
    r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@sans_node
def test_nombres():
    r = node("""return [["1 234,5 €"], ["1,234.5"], ["-12 %"], ["1,234", "en"], ["1,234", "fr"], ["3.480,50"], ["12.000", "fr"], ["12.5", "fr"], ["$1,200,000", "en"], ["−3"], ["n/a"], [""], ["**20**"]]
      .map((x) => V.nombre(...x));""")
    assert r == [1234.5, 1234.5, -12, 1234, 1.234, 3480.5, 12000, 12.5, 1200000, -3, None, None, 20]


@sans_node
def test_morceaux():
    r = node(r"""return V.morceaux("avant\n```quiz\n? a\n```\naprès\n~~~js\n```\n~~~\n```schema\nA -> B");""")
    assert [x.get("langue", "texte") for x in r] == ["texte", "quiz", "texte", "js", "schema"]
    assert r[3]["corps"] == "```" and r[1]["ferme"] and not r[4]["ferme"]


@sans_node
def test_graphique():
    r = node(r"""
      const g = V.lire("Graphique", "type: Empilées\ntitre: Ventes\nunité: €\n| T | Web | Magasin |\n|---|---|---|\n| T1 | 10 | 5 |\n| T2 | 12 | – |");
      return { g, liste: V.lire("chart", "titre: X\nLundi : 20\nMardi : 45"), part: V.lire("graphique", "type: camembert\n| A | B |\n| a | -2 |\n| b | 3 |").type,
        rien: [V.lire("graphique", "blabla"), V.lire("graphique", "| A | B |\n| a | b |"), V.lire("python", "x")] };""")
    assert r["g"]["type"] == "empilees" and r["g"]["unite"] == "€" and r["g"]["series"][1]["valeurs"] == [5, None]
    assert r["liste"]["series"][0]["valeurs"] == [20, 45]
    assert r["part"] == "barres", "des parts négatives n'ont pas de sens"
    assert r["rien"] == [None, None, None]


@sans_node
def test_schema():
    r = node(r"""
      const L = (c, l = "schema") => { const s = V.lire(l, c); return s && { n: [...s.noeuds.values()].map((x) => [x.texte, x.question]), l: s.liens.map((x) => [x.de, x.a, x.texte]) }; };
      return { a: L("A -> Prêt ?\nPrêt ? -> Partir : oui\nPrêt ? -> non : Attendre\nAttendre -> Prêt ?"), chaine: L("A → B → C"),
        m: L("graph LR\n  A[Début] -->|HTTPS| B{Cache ?}\n  B -- non --> C[(Base)]\n  style A fill:#f00", "mermaid"), autre: L("sequenceDiagram\n A->>B: x", "mermaid"), nul: L("du texte") };""")
    assert r["a"]["l"] == [["A", "Prêt ?", ""], ["Prêt ?", "Partir", "oui"], ["Prêt ?", "Attendre", "non"], ["Attendre", "Prêt ?", ""]]
    assert r["a"]["n"][1] == ["Prêt ?", True] and len(r["chaine"]["l"]) == 2
    assert r["m"]["n"] == [["Début", False], ["Cache ?", True], ["Base", False]] and [x[2] for x in r["m"]["l"]] == ["HTTPS", "non"]
    assert r["autre"] is None and r["nul"] is None


@sans_node
def test_placement_sans_chevauchement():
    """Boucles, cases seules et longs sauts : aucune case n'en recouvre une autre, dans les deux sens."""
    r = node(r"""
      const cas = ["A -> B\nB -> C\nC -> A\nA -> C", "A -> B\nA -> C\nA -> D\nB -> E\nC -> E\nD -> E\nA -> E\nE -> F ?\nF ? -> A : encore", "X -> Y\nZ -> T\nT -> Z",
        Array.from({ length: 24 }, (_, i) => `N${i} -> N${(i * 7 + 3) % 25}`).join("\n")];
      return cas.flatMap((c) => [false, true].map((d) => { const p = V.placer(V.lire("schema", c), d); let n = 0;
        p.noeuds.forEach((a, i) => p.noeuds.slice(i + 1).forEach((b) => { if (Math.abs(a.x - b.x) < (a.l + b.l) / 2 - 1 && Math.abs(a.y - b.y) < (a.h + b.h) / 2 - 1) n++; }));
        return [n, p.noeuds.every((a) => a.x - a.l / 2 >= 0 && a.y - a.h / 2 >= 0 && a.x + a.l / 2 <= p.largeur && a.y + a.h / 2 <= p.hauteur)]; }));""")
    assert r == [[0, True]] * 8


@sans_node
def test_quiz_et_frise():
    r = node(r"""
      const q = "titre: Lune\n? Qui ?\n- Aldrin\n+ Armstrong\n> En 1969.\n2. Quand ?\n+ 1969\n- 1970";
      return { q: V.lire("quiz", q), sans: V.lire("quiz", "? Qui ?\n- A\n- B"), h: html("quiz", q), f: V.lire("frise", "titre: X\n- 1969 : la Lune\n1972 : fin"), une: V.lire("frise", "1969 : x") };""")
    assert len(r["q"]["questions"]) == 2 and r["q"]["questions"][0]["pourquoi"] == "En 1969."
    assert r["sans"]["incomplet"] and not r["q"]["incomplet"], "un quiz sans bonne réponse ne se joue pas : elle est d'abord retrouvée"
    assert "Armstrong" in r["h"] and "En 1969" not in r["h"] and 'class="juste"' not in r["h"], "rien ne trahit la réponse avant le clic"
    assert r["f"]["dates"][0] == {"quand": "1969", "quoi": "la Lune"} and r["une"] is None


@sans_node
def test_aucun_html_d_un_agent():
    mal = '<img src=x onerror=alert(1)>"\'><script>'
    r = node(f"const m = {json.dumps(mal)};" + r"""
      const b = [["graphique", `titre: ${m}\nunité: "<b>\n| ${m} | ${m} |\n| ${m} | 3 |\n| b | 4 |`], ["graphique", `type: secteurs\n| a | b |\n| ${m} | 3 |`], ["graphique", `type: courbe\n| a | b |\n| ${m} | 3 |\n| c | 5 |`],
        ["schema", `titre: ${m}\n${m} : x\nA -> B : ${m}`], ["schema", `A -> ${m}`], ["frise", `${m} : a\nb : ${m}`], ["quiz", `titre: ${m}\n? ${m}\n- ${m}\n+ b`], [m, m]];
      return b.flatMap(([l, c]) => [true, false].map((g) => html(l, c, g)));""")
    assert len(r) == 16
    for h in r:
        assert "<img" not in h and "<script" not in h and "<b>\n" not in h, h[:300]


@sans_node
def test_en_mots_et_pendant_l_ecriture():
    r = node(r"""const x = "Voici.\n```graphique\ntitre: Semaine\n| a | b |\n```\nFin."; const v = vis();
      return [v.enMots(x), v.enMots("```js\nx\n```", "(code)"), v.enMots("simple"), v.bloc({ langue: "quiz", corps: "? Qui ?\n+ Armstrong", ferme: false })];""")
    assert r[0] == "Voici.\nGraphique : Semaine\nFin." and r[1] == "(code)" and r[2] == "simple" and "Armstrong" not in r[3]


def test_en_mots_du_serveur():
    x = "Voici.\n```graphique\ntitre: Semaine\n| Lundi | 20 |\n```\nFin.\n```quiz\n? Qui ?\n+ Armstrong"
    assert visuels.en_mots(x) == "Voici.\nGraphique : Semaine.\nFin.\nQuiz."
    assert "Chart : Semaine." in visuels.en_mots(x, "en") and visuels.en_mots("rien") == "rien"
    assert visuels.en_mots("```python\nprint(1)\n```") == "(code)."


@sans_node
def test_le_mode_d_emploi_se_dessine():
    """Ce qu'on apprend aux agents est ce que l'interface sait lire."""
    assert visuels.MODE_EMPLOI in contexte.regles(set())
    r = node(f"return V.morceaux({json.dumps(visuels.MODE_EMPLOI)}).filter((m) => m.langue).map((m) => V.lire(m.langue, m.corps)?.genre);")
    assert r == ["graphique", "schema", "quiz"]


OUBLIS = "Voici.\n```quiz\ntitre: Lune\n? Qui ?\n+ Armstrong\n- Aldrin\n? Quand ?\n- 1970\n- 1969\n> En juillet 1969.\n2. Où ?\n* Mer\n* Désert\n```\n- une liste\n- ailleurs"


def test_les_bonnes_reponses_oubliees_sont_retrouvees():
    vus = []

    def demander(messages, schema):
        vus.append(messages[1]["content"])
        return {"reponses": [{"question": 1, "bonne": "B"}, {"question": 2, "bonne": "A"}]}
    r = visuels.completer_quiz(OUBLIS, demander)
    assert r == OUBLIS.replace("- 1969", "+ 1969").replace("* Mer", "+ Mer")
    assert "Qui ?" not in vus[0] and "juillet 1969" in vus[0]
    assert visuels.completer_quiz(r, None) == r, "complet : le modèle n'est pas dérangé"
    for d in ({}, {"reponses": [{"question": 1, "bonne": "B"}]}, {"reponses": [{"question": 1, "bonne": "F"}, {"question": 2, "bonne": "A"}]}):
        assert visuels.completer_quiz(OUBLIS, lambda m, s, d=d: d) == OUBLIS, "tout ou rien"


def test_un_quiz_publie_est_complet(g, faux):
    faux.repondre = lambda messages, outils: {"role": "assistant", "content": OUBLIS}
    faux.json_reponses = [{"reponses": [{"question": 1, "bonne": "B"}, {"question": 2, "bonne": "A"}]}]
    g.moteur.traiter_message("majordome", "fais un quiz", 1)
    assert "+ 1969" in g.base.un("SELECT texte FROM journal WHERE auteur='agent:majordome' ORDER BY id DESC LIMIT 1")["texte"]


def test_un_quiz_deja_ecrit_se_repare_une_fois(g, faux):
    from fastapi.testclient import TestClient

    from guilde.web.acces import Acces
    from guilde.web.serveur import creer_app
    g.equipe.publier("prive:majordome", "agent:majordome", OUBLIS, cibles=[])
    n = g.base.un("SELECT max(id) AS n FROM journal")["n"]
    url = f"/api/fils/prive:majordome/messages/{n}/quiz"
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        assert c.post(url, headers={"X-Guilde": "1"}).status_code == 401
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("téléphone")}, headers={"X-Guilde": "1"})
        faux.json_reponses = [{"reponses": []}, {"reponses": [{"question": 1, "bonne": "B"}, {"question": 2, "bonne": "A"}]}]
        assert c.post(url, headers={"X-Guilde": "1"}).json()["texte"] == OUBLIS, "raté : rien ne change"
        juste = c.post(url, headers={"X-Guilde": "1"}).json()["texte"]
        demandes = len(faux.requetes)
        assert "+ 1969" in juste and c.post(url, headers={"X-Guilde": "1"}).json()["texte"] == juste and len(faux.requetes) == demandes
        assert g.base.un("SELECT texte FROM journal WHERE id=?", (n,))["texte"] == juste
        assert c.post(url.replace(str(n), "99999"), headers={"X-Guilde": "1"}).status_code == 404


def test_la_page_demande_la_reparation_comme_la_route_l_attend():
    app = (JS.parent / "app.js").read_text(encoding="utf-8")
    assert '/quiz`, { methode: "POST" })' in app and "data-quiz-incomplet" in JS.read_text(encoding="utf-8")
