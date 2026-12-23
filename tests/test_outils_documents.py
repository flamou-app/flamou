"""Calcul, totaux vérifiés, documents, PDF, transcription et image : vus par l'agent, à travers Outils.executer."""

import importlib.util
import json
import re

import pytest

from guilde import sensibles
from guilde.marques import BALISE
from guilde.outils import COURTES, DEFINITIONS, PRECISIONS, ContexteTour
from tests.formulaire import formulaire
from tests.test_outils_pc import _creer_xlsx

TOTAL_FAUX = "| Poste | Montant |\n|---|---|\n| Car | 1 240 € |\n| Repas | 415 € |\n| Musée | 186 € |\n| Total | 2 841 € |"
A_PDF = importlib.util.find_spec("pypdfium2") is not None


def tour(g, fil="prive:majordome", agent="majordome"):
    return ContexteTour(_agent(g, agent), None, g.fils.obtenir(fil), [])


def _agent(g, nom):
    from guilde.fiches import charger_agent
    return charger_agent(g.cfg.donnees, nom)


def appel(g, ctx, nom, **a):
    return json.loads(g.outils.executer(nom, json.dumps(a), ctx))


def test_aucune_precision_coupee_ni_perdue():
    """Ce que l'agent lit de chaque paramètre est une expression entière, courte, et chaque précision vise un vrai paramètre."""
    for d in DEFINITIONS:
        f = d["function"]
        ecrites = PRECISIONS.get(f["name"], {})
        assert set(ecrites) <= set(f["parameters"]["properties"]), f["name"]
        for k, p in f["parameters"]["properties"].items():
            vu = COURTES[f["name"]]["function"]["parameters"]["properties"][k].get("description", "")
            assert len(vu) <= 40, (f["name"], k, vu)
            if k not in ecrites and p.get("description"):
                assert vu == p["description"], (f["name"], k, vu)
    assert set(PRECISIONS) <= {d["function"]["name"] for d in DEFINITIONS}


def test_calculer(g):
    ctx = tour(g)
    r = appel(g, ctx, "calculer", calculs=["ht = 1 240 + 415 + 186", "ht * 20%"])
    assert [x["resultat"] for x in r["resultats"]] == ["1841", "368.2"]
    assert "ambigu" in appel(g, ctx, "calculer", calculs=["max(1,2)"])["erreur"]
    appel(g, ctx, "ecrire_fichier", chemin="ventes.csv", contenu="Mois;Montant;Qté\nmai;10,5;2\njuin;4;1\nmai;5;3\nTotal;19,5;6\n")
    assert appel(g, ctx, "calculer", calculs=["somme([Montant])", "somme([Montant]*[Qté])"], fichier="ventes.csv")["resultats"][1]["resultat"] == "40"
    r = appel(g, ctx, "calculer", calculs=["somme([Montant])"], fichier="ventes.csv", par="Mois")
    assert r["resultats"] == {"mai": {"somme([Montant])": "15.5"}, "juin": {"somme([Montant])": "4"}, "(ensemble)": {"somme([Montant])": "19.5"}}
    assert "ventes.csv" in appel(g, ctx, "calculer", calculs=["1"], fichier="vente.csv")["erreur"]


def test_total_faux_dit_a_l_ecriture_et_a_la_lecture(g):
    ctx = tour(g)
    r = appel(g, ctx, "ecrire_fichier", chemin="sortie.md", contenu=TOTAL_FAUX)
    assert r["ok"] and "1\u202f841 €" in r["totaux_faux"][0] and "a_faire" in r
    assert "1\u202f841 €" in appel(g, ctx, "lire_fichier", chemin="sortie.md")["totaux_faux"][0]
    r = appel(g, ctx, "ecrire_fichier", chemin="sortie.md", contenu=TOTAL_FAUX.replace("2 841", "1 841"))
    assert "totaux_faux" not in r and "juste" in r["verification"]


def test_passer_la_main_et_relire_arretes_une_seule_fois(g):
    n = g.equipe.creer_tache("Budget", "fais le budget", "majordome", "utilisateur", "prive:majordome")
    ctx = tour(g, f"tache:{n}")
    appel(g, ctx, "ecrire_fichier", chemin="budget.md", contenu=TOTAL_FAUX)
    r = appel(g, ctx, "passer_la_main", fait="Le budget est dans budget.md", prochain="demandeur")
    assert "1\u202f841 €" in r["erreur"]
    assert g.equipe.tache(n)["statut"] not in ("terminee", "relecture")
    assert appel(g, ctx, "passer_la_main", fait="Le budget est dans budget.md, total voulu", prochain="demandeur")["ok"]


def test_lire_un_long_fichier_en_plusieurs_fois(g):
    ctx = tour(g)
    lignes = [f"ligne {i} " + "x" * 60 for i in range(1, 1001)]
    appel(g, ctx, "ecrire_fichier", chemin="long.txt", contenu="\n".join(lignes))
    vu, r, n = [], appel(g, ctx, "lire_fichier", chemin="long.txt"), 0
    while True:
        vu += r["contenu"].split("\n")
        if "suite" not in r:
            break
        m = re.fullmatch(r'lire_fichier\(chemin="long.txt", debut=(\d+)\)', r["suite"])
        r, n = appel(g, ctx, "lire_fichier", chemin="long.txt", debut=int(m[1])), n + 1
    assert vu == lignes and n >= 3


def test_documents_crees_joints_et_relus(g):
    ctx = tour(g)
    for ext in ("docx", "xlsx", "pdf"):
        r = appel(g, ctx, "creer_document", chemin=f"devis.{ext}", contenu="# Devis\n\n" + TOTAL_FAUX.replace("2 841", "1 841"))
        assert r["ok"] and "juste" in r["verification"], r
    assert [p["nom"] for p in ctx.pieces_produites] == ["devis.docx", "devis.xlsx", "devis.pdf"]
    assert "Musée" in appel(g, ctx, "lire_fichier", chemin="devis.xlsx")["contenu"]
    appel(g, ctx, "ecrire_fichier", chemin="t.csv", contenu="A;B\nx;1\ny;2\n")
    assert appel(g, ctx, "creer_document", chemin="t.xlsx", depuis="t.csv")["onglets"] == 1
    assert "creer_document" in appel(g, ctx, "ecrire_fichier", chemin="t.docx", contenu="x")["erreur"]
    assert "erreur" in appel(g, ctx, "creer_document", chemin="/etc/t.docx", contenu="x")
    assert "erreur" in appel(g, ctx, "creer_document", chemin="../../t.docx", contenu="x")


def test_document_recu_est_du_contenu_externe(g, tmp_path):
    ctx = tour(g)
    _, racine = g.outils._chemin(ctx, ".")
    (racine / "pieces-jointes").mkdir(parents=True)
    _creer_xlsx(racine / "pieces-jointes" / "recu.xlsx")
    r = appel(g, ctx, "lire_fichier", chemin="pieces-jointes/recu.xlsx")
    assert BALISE in r["contenu"] and ctx.externe
    pid = g.outils.pieces.ajouter("recu.xlsx", "", (racine / "pieces-jointes" / "recu.xlsx").read_bytes())["id"]
    assert "Ventes" in g.outils.pieces.pour_agent(pid, None) and BALISE in g.outils.pieces.pour_agent(pid, None)


def test_image_ou_son_lu_comme_texte_donne_le_bon_appel(g):
    ctx = tour(g)
    _, racine = g.outils._chemin(ctx, ".")
    racine.mkdir(parents=True, exist_ok=True)
    for nom, outil in (("ticket.png", "lire_image"), ("reunion.mp3", "transcrire")):
        (racine / nom).write_bytes(b"\x00\x01\x02" * 50)
        assert f'utiliser_outil(outil="{outil}", arguments={{"fichier": "{nom}"}})' in appel(g, ctx, "lire_fichier", chemin=nom)["erreur"]


def test_lire_image(g):
    ctx = tour(g)
    _, racine = g.outils._chemin(ctx, ".")
    racine.mkdir(parents=True, exist_ok=True)
    (racine / "ticket.png").write_bytes(b"\x89PNG....")
    vus = []
    g.outils.pieces.vision_longue = None
    g.outils.pieces.vision = lambda image, consigne: vus.append((image[:22], consigne)) or "Total : 12,40 €"
    r = appel(g, ctx, "utiliser_outil", outil="lire_image", arguments={"fichier": "ticket.png", "question": "quel total ?"})
    assert "12,40 €" in r["contenu"] and BALISE in r["contenu"] and ctx.externe
    assert vus[0][0] == "data:image/png;base64," and "quel total ?" in vus[0][1]
    g.outils.pieces.vision = None
    assert "modèle de vision" in appel(g, ctx, "utiliser_outil", outil="lire_image", arguments={"fichier": "ticket.png"})["erreur"]


@pytest.mark.skipif(not A_PDF, reason="pypdfium2 absent")
def test_remplir_pdf(g):
    ctx = tour(g)
    _, racine = g.outils._chemin(ctx, ".")
    racine.mkdir(parents=True, exist_ok=True)
    (racine / "f.pdf").write_bytes(formulaire())

    def remplir(**a):
        return appel(g, ctx, "utiliser_outil", outil="remplir_pdf", arguments={"fichier": "f.pdf", **a})
    assert {c["champ"] for c in remplir()["champs"]} == {"nom", "accord", "civilite", "pays", "dossier"}
    r = remplir(valeurs={"nom": "Élodie Martin", "accord": True, "civilite": "Mme", "dossier": "x"})
    assert r["remplis"] == 3 and "non modifiable" in r["refuses"]["dossier"] and r["chemin"] == "f-rempli.pdf"
    assert "Élodie Martin" in appel(g, ctx, "lire_fichier", chemin="f-rempli.pdf")["contenu"]
    assert (racine / "f.pdf").read_bytes() == formulaire()
    assert "champs inconnus : prenom" in remplir(valeurs={"prenom": "x"})["erreur"]
    assert "France, Belgique" in remplir(valeurs={"pays": "Mars"})["erreur"]


def test_transcrire(g, monkeypatch):
    ctx = tour(g)
    _, racine = g.outils._chemin(ctx, ".")
    racine.mkdir(parents=True, exist_ok=True)
    (racine / "reunion.mp3").write_bytes(b"son")

    class Faux:
        def pret(self): return True
        def disponible(self): return True
        def manque(self): return ""
        def duree(self, f): return 2400.0
        def transcrire_fichier(self, f, debut, langue=""):
            return ([(debut, "Bonjour."), (debut + 65, "On commence.")], 1195.0 if debut == 0 else None)
    monkeypatch.setattr(g.outils, "dictee", Faux())
    monkeypatch.setattr(g.outils, "installations", None)
    r = appel(g, ctx, "utiliser_outil", outil="transcrire", arguments={"fichier": "reunion.mp3"})
    assert "[01:05] On commence." in r["contenu"] and BALISE in r["contenu"] and '"debut": 19.917' in r["suite"]
    r = appel(g, ctx, "utiliser_outil", outil="transcrire", arguments={"fichier": "reunion.mp3", "debut": 19.917})
    texte = (racine / "transcriptions/reunion.md").read_text()
    assert "suite" not in r and texte.count("Bonjour.") == 2 and "[19:55]" in texte


def test_phrases_recollees():
    from guilde.sens import _phrases
    assert _phrases([(0, " La rue des"), (2.5, " Lilas."), (4, " Merci")]) == [(0, "La rue des Lilas."), (4, "Merci")]


def test_numeros_sensibles_sur_la_carte_d_envoi(g):
    assert sensibles.reperer("Mon IBAN : FR76 3000 6000 0112 3456 7890 189 merci") == ["un IBAN"]
    assert sensibles.reperer("carte 4111 1111 1111 1111") == ["un numéro de carte bancaire"]
    assert sensibles.reperer("1 85 05 78 006 084 91") == ["un numéro de sécurité sociale"]
    assert sensibles.reperer("commande 1234 5678 9012 3456, tél 06 12 34 56 78, FR76 0000 1111 2222 3333") == []
    r = g.outils._resume("mail_envoyer", {"a": "x@exemple.org", "objet": "RIB", "texte": "FR76 3000 6000 0112 3456 7890 189"})
    assert r.startswith("ATTENTION") and "3000" not in r


# --- lecture exacte des images (OCR) ---------------------------------------------------------------------------

def _faux_ocr(g, tmp_path, monkeypatch, corps: str) -> None:
    import sys
    f = tmp_path / "faux_ocr.py"
    f.write_text(corps, encoding="utf-8")
    monkeypatch.setattr(g.outils.lecture, "pret", lambda: True)
    monkeypatch.setattr(g.outils.lecture, "commande", lambda: [sys.executable, "-I", "-X", "utf8", str(f)])


REND = "import sys, json\nfor f in sys.argv[1:]: print(json.dumps({'lignes': ['TOTAL   57,79', 'flou 8?'], 'douteuses': ['flou 8?']}))"


def test_texte_exact_puis_question(g, tmp_path, monkeypatch):
    ctx = tour(g)
    _, racine = g.outils._chemin(ctx, ".")
    racine.mkdir(parents=True, exist_ok=True)
    (racine / "t.png").write_bytes(b"\x89PNG....")
    vus = []
    g.outils.pieces.vision_longue, g.outils.pieces.vision = None, lambda image, consigne: vus.append(consigne) or "un ticket"
    _faux_ocr(g, tmp_path, monkeypatch, REND)
    r = g.outils._lire_image({"fichier": "t.png"}, ctx)
    assert "57,79" in r["texte_exact"] and BALISE in r["texte_exact"] and "8?" in r["lignes_a_verifier"] and not vus       # la vision n'a pas été dérangée
    r = g.outils._lire_image({"fichier": "t.png", "question": "de quelle couleur ?"}, ctx)
    assert "57,79" in r["texte_exact"] and "un ticket" in r["reponse"]
    _faux_ocr(g, tmp_path, monkeypatch, "raise SystemExit('abîmée')")                 # l'OCR échoue : la vision prend le relais
    assert "un ticket" in g.outils._lire_image({"fichier": "t.png"}, ctx)["contenu"]
    assert not g.validations.en_attente()


def test_piece_jointe_image_avec_texte_exact(g, tmp_path, monkeypatch):
    g.outils.pieces.vision = None
    _faux_ocr(g, tmp_path, monkeypatch, REND)
    pid = g.outils.pieces.ajouter("t.png", "", b"\x89PNG....")["id"]
    t = g.outils.pieces.pour_agent(pid, None)
    assert "TOTAL   57,79" in t and BALISE in t


def test_lecture_exacte_proposee_une_seule_fois(g, monkeypatch):
    from guilde import installation
    monkeypatch.setattr(installation, "plateforme", lambda: "linux-x64")
    ctx = tour(g)
    _, racine = g.outils._chemin(ctx, ".")
    racine.mkdir(parents=True, exist_ok=True)
    (racine / "t.png").write_bytes(b"\x89PNG....")
    g.outils.pieces.vision_longue, g.outils.pieces.vision = None, lambda image, consigne: "réponse"
    assert "info" not in g.outils._lire_image({"fichier": "t.png", "question": "de quelle couleur est le chat ?"}, ctx)
    r = g.outils._lire_image({"fichier": "t.png", "question": "quel est le total ?"}, ctx)
    assert "réponse" in r["contenu"] and "V-" in r["info"]
    d = g.validations.details(g.validations.en_attente()[0]["id"])
    assert d["id"] == "lecture" and d["genre"] == "installation" and "Apache" in d["licence"]
    assert "info" not in g.outils._lire_image({"fichier": "t.png"}, ctx) and len(g.validations.en_attente()) == 1


def test_alphabet_de_l_ocr(tmp_path):
    from guilde import ocr
    f = tmp_path / "inference.yml"
    f.write_text("PostProcess:\n  name: x\n  character_dict:\n  - '!'\n  - '\"'\n  - \'\'\'\'\n  - \\\n  - é\n  - \"\\u3000\"\n  - '0'\nAutre: 1\n", encoding="utf-8")
    assert ocr.alphabet(f) == ["", "!", '"', "'", "\\", "é", "\u3000", "0", " "]
