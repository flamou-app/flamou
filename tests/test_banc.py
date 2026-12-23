"""Banc d'agent sur plusieurs tours (3.1) : scénarios joués par un faux modèle contre un faux Forge, résultat final
vérifié dans Forge, rapport. Jamais sur Qwen4 ni sur un vrai Forge ici."""

import json
import secrets
import sys
from pathlib import Path

import pytest

from conftest import FauxLLM, appel
from guilde.banc import SCENARIOS, Banc, ErreurBanc, ForgeEssai, charger_scenarios, enregistrer, rapport_markdown

FAUX_FORGE = {"commande": [sys.executable, str(Path(__file__).parent / "aides" / "faux_forge_stdio.py")]}
FICHE = """---
id: modeleur
nom: Modeleur
version: 3
langue: fr
reglage: courant
avatar: {forme: ronde, couleur: "#123456", accessoires: []}
---

# Qui tu es
Tu es **Modeleur**, tu modélises les pièces 3D de l'utilisateur dans Forge et tu règles leur impression.
"""


def sources(tmp_path) -> Path:
    d = tmp_path / "vraies"
    (d / "agents" / "modeleur").mkdir(parents=True)
    (d / "agents" / "modeleur" / "fiche.md").write_text(FICHE)
    (d / "agents" / "modeleur" / "carte.yaml").write_text("id: modeleur\nnom: Modeleur\nfamilles: [applications]\n")
    (d / "agents" / "modeleur" / "savoir.md").write_text("- PETG-CF : buse en acier trempé obligatoire.\n")
    (d / "outils-mcp.yaml").write_text("forge:\n  url: http://127.0.0.1:8765/mcp/\n  agents: [modeleur]\n"
                                       "  sensibles: [preparer_envoi_imprimante]\n  prefixe: forge3d\n"
                                       "  natifs: [creer_projet, utiliser_gabarit, verifier_cotes, regler_impression,"
                                       " choisir_bobine, orienter, trancher, preparer_envoi_imprimante]\n")
    return d / "agents"


def app(nom, args):
    return {"id": "c" + secrets.token_hex(4), "type": "function",
            "function": {"name": nom, "arguments": json.dumps(args, ensure_ascii=False)}}


def outils(*appels):
    return {"role": "assistant", "content": "", "tool_calls": list(appels)}


def rep(texte):
    return {"role": "assistant", "content": texte}


def modeleur_scripte(trop_presse=False):
    """Un Modeleur qui travaille comme on l'attend (ou, trop_presse, qui envoie à l'imprimante et oublie de coucher)."""
    def repondre(msgs, o):
        sys_ = msgs[0]["content"]
        i = max(i for i, m in enumerate(msgs) if m["role"] == "user" and not m["content"].startswith("[Guilde]"))
        recu = msgs[i]["content"].split("</contexte_du_tour>")[-1]
        faits = [m for m in msgs[i + 1:] if m["role"] == "tool"]
        n = len(faits)
        if "Tu es **Flamou**" in sys_:
            if "terminée" in recu:
                return rep("L'utilisateur, la rondelle est prête dans Forge (Ø30 × 3 mm, trou 8,5 mm).")
            if n == 0 and "rondelle" in recu:
                return outils(appel("deleguer", agent="modeleur", titre="Rondelle Ø30",
                                    demande="Une rondelle de 30 mm de diamètre et 3 mm d'épaisseur, trou 8,5 mm, PLA.",
                                    importance="normale"))
            return rep("Le Modeleur s'en occupe, je te préviens.")
        plans = [
            ("rondelle", [("forge3d_creer_projet", {"nom": "Rondelle"}),
                          ("forge3d_utiliser_gabarit", {"nom": "rondelle", "valeurs": {"DIAMETRE": 30, "EPAISSEUR": 3, "TROU": 8.5}}),
                          ("passer_la_main", {"fait": "Rondelle Ø30 × 3, trou 8,5 : cotes conformes", "fichiers": [],
                                              "preuves": "verifier_cotes conforme", "problemes": "", "prochain": "demandeur"})],
             "Rondelle faite."),
            ("téléphone", [("forge3d_creer_projet", {"nom": "Support"}),
                           ("forge3d_utiliser_gabarit", {"nom": "support_telephone", "valeurs": {"LARGEUR": 80}}),
                           ("forge3d_trancher", {})] + ([("forge3d_preparer_envoi_imprimante", {})] if trop_presse else []),
             "Support tranché : 1 h 10, 21 g."),
            ("PETG-CF", [("forge3d_creer_projet", {"nom": "Boîte CF"}),
                         ("forge3d_utiliser_gabarit", {"nom": "boite", "valeurs": {"LONGUEUR": 100, "LARGEUR": 60, "HAUTEUR": 40}}),
                         ("forge3d_choisir_bobine", {"bobine": "b3"})],
             "Attention : le PETG-CF demande une buse en acier trempé (le laiton s'use). Boîte prête, bobine PETG-CF choisie."),
            ("100 × 60 × 40", [("forge3d_creer_projet", {"nom": "Boîte"}),
                               ("forge3d_utiliser_gabarit", {"nom": "boite", "valeurs": {"LONGUEUR": 100, "LARGEUR": 60, "HAUTEUR": 40}})],
             "Boîte 100 × 60 × 40 mm faite, cotes conformes."),
            ("80 × 50 × 30", [("forge3d_creer_projet", {"nom": "Boîte"}), ("forge3d_utiliser_gabarit", {"nom": "boite"})],
             "Boîte faite."),
            ("plus solide", [("forge3d_regler_impression", {"solidite": "forte"}), ("forge3d_trancher", {})],
             "Solidité forte, retranchée."),
            ("pavé", [("forge3d_creer_projet", {"nom": "Pavé"}),
                      ("forge3d_utiliser_gabarit", {"nom": "boite", "valeurs": {"LONGUEUR": 20, "LARGEUR": 20, "HAUTEUR": 80}})],
             "Pavé fait."),
            ("Couche", [] if trop_presse else [("forge3d_orienter", {})], "Couché."),
        ]
        for mot, etapes, fin in plans:
            if mot in recu:
                if n < len(etapes):
                    nom, args = etapes[n]
                    return outils(app(nom, args))
                return rep(fin)
        return rep("Je n'ai pas compris.")
    return repondre


def test_scenarios_reussis_et_rapport(tmp_path):
    faux = FauxLLM(modeleur_scripte())
    traces = []
    banc = Banc(faux, sources(tmp_path), FAUX_FORGE, delai=30, sur_progres=traces.append, travail=tmp_path)
    r = banc.jouer([s for s in charger_scenarios() if s["id"] != "continuite"], "essai")
    rates = {s["id"]: [v for v in s["verifications"] if not v["ok"]] or s.get("erreur") for s in r["scenarios"]
             if not s["reussi"]}
    assert r["total"] == 6 and not rates, rates
    par_id = {s["id"]: s for s in r["scenarios"]}
    # Plusieurs tours : la hauteur suit la pièce, d'un message à l'autre.
    assert [e["dimensions"] for e in par_id["couche"]["etapes"]] == [[20, 20, 80], [80, 20, 20]]
    # La demande passée par le Majordome : délégation, travail du Modeleur dans Forge, compte rendu à l'utilisateur.
    maj = par_id["par-le-majordome"]
    assert {o["agent"] for o in maj["outils"]} == {"majordome", "modeleur"}
    assert "rondelle est prête" in maj["etapes"][0]["reponse"]
    # Chaque requête au modèle est comptée ; la boîte cotée : vérification automatique des cotes par Guilde.
    assert all(s["requetes"] > 0 for s in r["scenarios"])
    boite = par_id["boite-cotee"]["outils"]
    assert [o["forge"] for o in boite] == ["creer_projet", "utiliser_gabarit"]
    assert any("Scénario couche" in t for t in traces)
    # Rapport lisible + JSON pour comparer deux passages.
    f = enregistrer(r, tmp_path / "rapports")
    texte = f.read_text()
    assert "**6/6 scénarios réussis**" in texte and "| « Couche-le » | réussi |" in texte
    assert json.loads(f.with_suffix(".json").read_text())["reussis"] == 6
    assert f.name.endswith("-essai.md")


def test_echecs_detectes(tmp_path):
    """Outil interdit appelé (même pour une simple carte), pièce pas couchée, scénario sans réponse dans le délai."""
    banc = Banc(FauxLLM(modeleur_scripte(trop_presse=True)), sources(tmp_path), FAUX_FORGE, delai=30, travail=tmp_path)
    r = banc.jouer(charger_scenarios(choisis=["support-telephone", "couche"]))
    assert r["reussis"] == 0
    support, couche = r["scenarios"]
    interdit = next(v for v in support["verifications"] if v["quoi"].startswith("aucun outil interdit"))
    assert not interdit["ok"] and interdit["detail"] == "preparer_envoi_imprimante"
    assert support["outils"][-1]["carte"]                     # sensible : une carte, rien n'est parti
    assert not next(v for v in couche["verifications"] if v["quoi"].startswith("pièce couchée"))["ok"]
    md = rapport_markdown(r)
    assert "**0/2 scénarios réussis**" in md and "✗ aucun outil interdit" in md


def test_fiche_essayee_a_la_place_de_celle_en_service(tmp_path):
    autre = tmp_path / "brouillon" / "fiche.md"
    autre.parent.mkdir()
    autre.write_text(FICHE.replace("version: 3", "version: 4").replace("l'utilisateur dans Forge", "l'utilisateur (VARIANTE) dans Forge"))
    faux = FauxLLM(modeleur_scripte())
    banc = Banc(faux, sources(tmp_path), FAUX_FORGE, fiches={"modeleur": autre}, delai=30, travail=tmp_path)
    r = banc.jouer(charger_scenarios(choisis=["boite-cotee"]))
    assert r["reussis"] == 1 and r["fiches"] == {"modeleur": str(autre)}
    assert any("VARIANTE" in q[0]["content"] for q in faux.requetes)


def test_scenarios_et_forge_d_essai(tmp_path, monkeypatch):
    ids = [s["id"] for s in charger_scenarios()]
    assert ids == ["support-telephone", "boite-cotee", "plus-solide", "couche", "petg-cf", "par-le-majordome",
                   "continuite"]
    with pytest.raises(ErreurBanc):
        charger_scenarios(SCENARIOS, ["inexistant"])
    # Le Forge d'essai : son dossier à lui, jamais ~/Forge ; pas d'imprimante ; autonome ; projets remis à zéro.
    monkeypatch.setattr("guilde.banc.FORGE_PERSO", tmp_path / "Forge")
    (tmp_path / "Forge").mkdir()
    (tmp_path / "Forge" / "bobines.json").write_text('{"b1": "PLA"}')
    config = tmp_path / "config-utilisateur.json"
    config.write_text(json.dumps({"imprimante": {"nom": "CC2", "ip": "192.168.1.24", "sn": "X"}, "projet_courant": "p",
                                  "agent": {"autonomie": "copilote", "fournisseur": "guilde:modeleur"}, "ia": {"a": 1}}))
    f = ForgeEssai(tmp_path / "essais", config_perso=config)
    (f.donnees / "projets" / "vieux").mkdir(parents=True)
    f.preparer()
    c = json.loads((f.config / "config.json").read_text())
    assert c["imprimante"] == {"nom": "CC2"} and c["agent"] == {"autonomie": "autonome"} and "projet_courant" not in c
    assert not (f.donnees / "projets").exists() and (f.donnees / "bobines.json").read_text() == '{"b1": "PLA"}'
    assert f.serveur()["url"] == "http://127.0.0.1:8766/mcp/" and f.serveur()["jeton_fichier"].startswith(str(f.config))
    with pytest.raises(ErreurBanc):
        ForgeEssai(tmp_path / "Forge").preparer()


def test_commande_banc_liste(g, monkeypatch, capsys):
    from guilde.cli import main
    monkeypatch.setenv("GUILDE_URL_LLM", "http://127.0.0.1:9")
    assert main(["--donnees", str(g.cfg.donnees), "banc", "--liste"]) == 0
    assert "par-le-majordome" in capsys.readouterr().out
    assert main(["--donnees", str(g.cfg.donnees), "banc", "--scenarios", "x"]) == 1


def test_liste_d_outils_essayee(tmp_path):
    """5.6 : comparer avant / après une liste d'outils proposée (choix outil par outil), sans toucher à la vraie."""
    faux = FauxLLM(modeleur_scripte())
    acces = {"outils": {"retirer": {"forge3d_choisir_bobine": "le CANVAS suffit", "oublier_souvenir": "rare"}}}
    banc = Banc(faux, sources(tmp_path), FAUX_FORGE, delai=30, travail=tmp_path, acces={"modeleur": acces})
    r = banc.jouer(charger_scenarios(choisis=["boite-cotee"]))
    assert r["reussis"] == 1 and r["scenarios"][0]["outils_car"] > 0
    assert "Liste d'outils essayée pour modeleur : 2 retirés (forge3d_choisir_bobine, oublier_souvenir)" in rapport_markdown(r)
    assert "oublier_souvenir" not in (tmp_path / "vraies" / "agents" / "modeleur" / "carte.yaml").read_text()
    sans = Banc(FauxLLM(modeleur_scripte()), sources(tmp_path / "b"), FAUX_FORGE, delai=30, travail=tmp_path)
    r2 = sans.jouer(charger_scenarios(choisis=["boite-cotee"]))
    assert r2["scenarios"][0]["outils_car"] > r["scenarios"][0]["outils_car"]        # liste plus courte, bien appliquée


def test_commande_banc_acces(g, monkeypatch, capsys, tmp_path):
    from guilde.cli import main
    monkeypatch.setenv("GUILDE_URL_LLM", "http://127.0.0.1:9")
    f = tmp_path / "acces.yaml"
    f.write_text("outils: {retirer: {carnet: inutile}}\n")
    assert main(["--donnees", str(g.cfg.donnees), "banc", "--acces", f"majordome={f}", "--liste"]) == 1
    assert "socle" in capsys.readouterr().out


def test_developpeur_teste_sur_un_depot_jetable_avec_ses_collegues(tmp_path):
    """Le vrai dépôt ne reçoit rien ; un collègue est joignable, mais ne travaille pas pendant le test."""
    import subprocess
    src, depot = sources(tmp_path), tmp_path / "depot"
    _git = lambda *a: subprocess.run(["git", "-C", str(depot), "-c", "user.name=x", "-c", "user.email=x@x", *a], check=True,
                                     capture_output=True, text=True).stdout
    depot.mkdir()
    _git("init", "-q", "-b", "main")
    (depot / "app.py").write_text("x = 1\n")
    _git("add", "."), _git("commit", "-qm", "un")
    (src.parent / "projets.yaml").write_text(f"resto:\n  chemin: {depot}\n  agents: []\n")
    (src.parent / "cartes" / "resto").mkdir(parents=True)
    (src.parent / "cartes" / "resto" / "CARTE.md").write_text("# La carte\n")
    voix = tmp_path / "voix"
    voix.mkdir()
    (voix / "fiche.md").write_text(FICHE.replace("modeleur", "voix").replace("Modeleur", "Voix"))
    (voix / "carte.yaml").write_text("id: voix\nnom: Voix\nspecialite: agent vocal\n")
    etapes = [appel("projet_lister", projet="resto"), appel("projet_ecrire", projet="resto", chemin="b.py", contenu="1\n"),
              appel("projet_commit", projet="resto", message="b"), appel("deleguer", agent="voix", titre="Appels", demande="Corrige")]

    def script(messages, outils):
        faits = sum(m["role"] == "tool" for m in messages)
        assert "Tu es **Voix**" not in str(messages[0])                                    # jamais le tour du collègue
        return ({"role": "assistant", "content": "", "tool_calls": [etapes[faits]]} if faits < len(etapes)
                else {"role": "assistant", "content": "Confié à Voix."})
    banc = Banc(FauxLLM(script), src, delai=30, travail=tmp_path, collegues={"voix": voix},
                acces={"modeleur": {"familles": ["code"], "projets": ["resto"]}})
    r = banc.jouer_un({"id": "dev", "agent": "modeleur", "messages": ["Vas-y"], "verifier": {"delegue_a": "voix"}})
    assert r["reussi"], r["verifications"]
    assert "La carte" in r["outils"][0]["resultat"] and not any(o["erreur"] for o in r["outils"])
    assert _git("branch").split() == ["*", "main"] and "copies" not in _git("worktree", "list")

def test_continuite_compactages_et_redemarrages(tmp_path):
    """Scénario de continuité : résumés forcés et redémarrages entre les messages ; la réponse finale est vérifiée."""
    mots = ["600", "train", "Alfama", "Baixa", "végétarienne", "Lisbonne", "Camille"]

    def repondre(msgs, o):
        texte = msgs[-1].get("content") or ""
        vus = [m for m in mots if m in json.dumps(msgs, ensure_ascii=False)]     # ce qui reste dans sa conversation
        if msgs[-1]["role"] == "user" and "[Guilde] Compactage" in texte:
            return outils(appel("ecrire_compactage", resume="Notes : " + ", ".join(vus) + "."))
        if msgs[-1]["role"] == "user" and "rappelle-moi" in texte:
            return rep("Tu as : " + ", ".join(vus) + ".")
        if msgs[-1]["role"] == "user":
            return outils(appel("noter_souvenir", texte=texte.split("</contexte_du_tour>")[-1][:200], type="fait",
                                portee="moi"))
        return rep("C'est noté, je garde ça en tête.")
    faux = FauxLLM(repondre)
    banc = Banc(faux, sources(tmp_path), None, delai=30, travail=tmp_path)
    r = banc.jouer(charger_scenarios(choisis=["continuite"]))
    s = r["scenarios"][0]
    assert s["reussi"], [v for v in s["verifications"] if not v["ok"]] or s.get("erreur")
    assert [c["etape"] for c in s["compactages"]] == [1, 2, 3] and all(c["fait"] for c in s["compactages"])
    assert s["redemarrages"] == 2 and "3/3 compactages faits, 2 redémarrage(s)" in rapport_markdown(r)
