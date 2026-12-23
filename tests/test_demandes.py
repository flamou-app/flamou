"""PR des agents dans « À décider » : seules celles des agents, fusion de la version vue, jamais les autres."""

import json

import httpx
import pytest

from test_web import H, client, web  # noqa: F401  (fixtures)
from guilde.produit import PRODUIT


class FauxGitHub:
    def __init__(self):
        self.prs, self.fusions, self.calcule = {}, [], 0

    def pr(self, n, ref="guilde/tache-7", repo="moi/resto", etat="clean", agent="chef", **plus):
        self.prs[n] = {"number": n, "title": f"Titre {n}", "html_url": f"https://github.com/moi/resto/pull/{n}", "state": "open",
                       "created_at": "2026-12-12T10:00:00Z", "draft": False, "body": f"Quoi\n\n— Préparé par l'agent {agent} (Guilde)",
                       "head": {"ref": ref, "sha": f"sha{n}", "repo": {"full_name": repo}}, "base": {"ref": "main"},
                       "mergeable": etat != "dirty", "mergeable_state": etat, "additions": 3, "deletions": 1, "changed_files": 2, **plus}

    def __call__(self, req):
        m = req.url.path.removeprefix("/repos/moi/resto/pulls").strip("/").split("/")
        if req.method == "GET" and m == [""]:
            return httpx.Response(200, json=[p for p in self.prs.values() if p["state"] == "open"])
        p = self.prs[int(m[0])]
        if req.method == "GET":
            if self.calcule:
                self.calcule -= 1
                return httpx.Response(200, json={**p, "mergeable": None})
            return httpx.Response(200, json=p)
        if req.method == "PATCH":
            p["state"] = json.loads(req.content)["state"]
            return httpx.Response(200, json=p)
        assert json.loads(req.content)["sha"] == p["head"]["sha"]
        p.update(state="closed", merged=True)
        self.fusions.append(p["number"])
        return httpx.Response(200, json={"merged": True})


@pytest.fixture
def gh(g, tmp_path):
    import subprocess
    d = tmp_path / "resto"
    subprocess.run(["git", "init", "-q", str(d)], check=True)
    subprocess.run(["git", "-C", str(d), "remote", "add", "origin", "https://github.com/moi/resto.git"], check=True)
    (g.cfg.donnees / "projets.yaml").write_text(f"resto:\n  chemin: {d}\n  agents: []\n")
    g.outils.comptes.trousseau.mettre("github-access-token", "x")        # rangé sous un nom à lui : accepté
    f = FauxGitHub()
    g.outils.projets.http = httpx.MockTransport(f)
    g.outils.demandes.attente = 0
    return f


def test_seules_les_pr_des_agents_sont_montrees(g, gh):
    gh.pr(12), gh.pr(3), gh.pr(4, ref="feat/utilisateur"), gh.pr(5, repo="inconnu/resto"), gh.pr(6, etat="dirty")
    (x,) = g.outils.demandes.relire()
    assert [(p["numero"], p["etat"]) for p in x["prs"]] == [(3, "prete"), (6, "conflit"), (12, "prete")]
    assert x["prs"][0]["agent"] == "chef" and x["prs"][0]["description"] == "Quoi"
    assert g.outils.demandes.nombre() == 3
    for n in (4, 5):
        with pytest.raises(ValueError, match=f"agent de {PRODUIT}"):
            g.outils.demandes.fusionner("resto", n, f"sha{n}")
    assert not gh.fusions


def test_fusionner_et_refuser(client, g, gh):
    gh.pr(3), gh.pr(6, etat="dirty"), gh.pr(7), gh.pr(8)
    g.outils.demandes.relire()
    assert [p["numero"] for p in client.get("/api/pr").json()["projets"][0]["prs"]] == [3, 6, 7, 8]

    def decider(n, **d):
        return client.post(f"/api/pr/resto/{n}", json=d, headers=H)
    gh.calcule = 2                                                       # GitHub recalcule : on attend, on n'échoue pas
    assert decider(3, decision="fusionner", sha="sha3").json()["resultat"] == "fusionnée"
    assert "conflit" in decider(6, decision="fusionner", sha="sha6").json()["erreur"]
    assert "ajouté du travail" in decider(7, decision="fusionner", sha="vieux").json()["erreur"]
    assert decider(8, decision="refuser").json()["resultat"] == "refusée"
    assert decider(7, decision="autre").status_code == 400
    assert gh.fusions == [3]
    assert [p["numero"] for x in g.outils.demandes.relire() for p in x["prs"]] == [6, 7]
    assert g.base.un("SELECT COUNT(*) AS n FROM audit WHERE outil='pr_fusionner'")["n"] == 1
    client.cookies.clear()
    assert decider(7, decision="fusionner", sha="sha7").status_code in (401, 403)      # sans appareil de l'utilisateur : rien
    assert gh.fusions == [3]


def test_github_injoignable_garde_la_liste(g, gh):
    gh.pr(3)
    g.outils.demandes.relire()
    g.outils.projets.http = httpx.MockTransport(lambda r: httpx.Response(401, json={}))
    (x,) = g.outils.demandes.relire()
    assert len(x["prs"]) == 1 and "Trousseau" in x["erreur"]


def test_la_relecture_se_voit_sur_la_pr(g, gh, client):
    d = g.cfg.donnees / "projets" / "resto"
    d.mkdir(parents=True)
    (d / "espace.yaml").write_text("nom: Resto\ndomaines:\n- {dossier: web, agent: chef, role: site, verifie_par: relecteur}\n"
                                   "- {dossier: secu, agent: relecteur, role: vérifier, verifie_par: utilisateur}\n")
    n = g.equipe.creer_tache("Corrige la TVA", "corrige", "chef", "utilisateur", "prive:chef")
    gh.pr(3, ref=f"guilde/tache-{n}-tva"), gh.pr(4, ref="guilde/prive-chef-tva")
    g.outils.demandes.relire()

    def etats():
        return [p["relecture"]["etat"] for p in client.get("/api/pr").json()["projets"][0]["prs"]]
    assert etats() == ["en_cours", "pas_relue"]
    r = g.equipe.passation(n, "chef", "TVA corrigée", [], "tests", "", "demandeur")
    assert r["relecteur"] == "relecteur"                                  # importance normale : l'espace suffit
    g.equipe.relire(n, "relecteur", "a_reprendre", "oubli")
    g.equipe.passation(n, "chef", "repris", [], "tests", "", "demandeur")
    g.equipe.relire(n, "relecteur", "ok", "")
    assert etats() == ["relue", "pas_relue"]
    # PR proposée depuis une conversation : la relecture est demandée toute seule, une à la fois.
    lien = "https://github.com/x/y/pull/4"

    def demander():
        return g.equipe.demander_relecture_pr("resto", lien, "guilde/prive-chef-tva", "main", "chef", "prive:chef")
    g.equipe.publier("prive:chef", "utilisateur", "Corrige la TVA de l'addition", cibles=[])
    a = demander()
    assert "« Corrige la TVA de l'addition »" in g.equipe.tache(a)["demande"]         # jugé sur les mots de l'utilisateur
    assert g.equipe.branche_a_relire(f"tache:{a}", "resto") == "guilde/prive-chef-tva"
    assert g.equipe.branche_a_relire(f"tache:{n}", "resto") is None and g.equipe.branche_a_relire(f"tache:{a}", "autre") is None
    assert g.equipe.tache(a)["responsable"] == "relecteur" and demander() is None and etats() == ["relue", "en_cours"]
    g.equipe.passation(a, "relecteur", "À REPRENDRE : taux None", [], "", "", "demandeur")
    assert etats() == ["relue", "a_reprendre"]
    assert "projet_pr" in g.base.un("SELECT texte FROM journal WHERE fil='prive:chef' ORDER BY id DESC")["texte"]
    b = demander()
    assert "Ton verdict d'avant" in g.equipe.tache(b)["demande"] and "taux None" in g.equipe.tache(b)["demande"]
    g.equipe.passation(b, "relecteur", "OK, taux protégé", [], "", "", g.equipe.nom_qui("chef"))       # le nom affiché suffit
    assert etats() == ["relue", "relue"]
