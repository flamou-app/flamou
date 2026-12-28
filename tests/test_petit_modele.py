"""Profil « petit modèle » : au départ, seulement les outils de base et ceux du métier ; le reste à la demande
(utiliser_outil), et des règles raccourcies."""

import json

from conftest import appel
from guilde import profils
from guilde.contexte import socle
from guilde.outils import FAMILLE_DE, FAMILLES, JAMAIS_RANGES, SOCLE, ContexteTour


def regler(g, valeur):
    (g.cfg.donnees / "reglages.yaml").write_text(f"petit_modele: {valeur}\n", encoding="utf-8")


def montres(g, agent="majordome"):
    return [d["function"]["name"] for d in g.outils.definitions_pour(agent, f"prive:{agent}")]


def lancer(g, nom, **args):
    f = g.fils.obtenir("prive:majordome")
    c = ContexteTour(agent=g.moteur.agent("majordome"), tour=None, fil=f, portees=g.fils.portees(f, "majordome"))
    return json.loads(g.outils.executer(nom, json.dumps(args, ensure_ascii=False), c))


def test_taille_lue_dans_le_nom():
    assert profils.milliards("/m/Qwen3.5-9B-Q4_K_M.gguf") == 9 and profils.milliards("qwen3.5:9b") == 9
    assert profils.milliards("C:\\m\\Qwen4-35B-A3B-UD.gguf") == 35          # MoE : la taille totale
    assert profils.milliards("modele.gguf") is None
    assert profils.petit("gemma-4-12b-it.gguf") and not profils.petit("Qwen4-35B-A3B.gguf")
    assert profils.petit("modele.gguf", 8192) and not profils.petit("modele.gguf", 65536) and not profils.petit(None)


def test_auto_selon_le_modele_en_service(g):
    g.outils.modele_local = lambda: ("Qwen4-35B-A3B.gguf", 131072)
    avant = montres(g)
    g.outils.modele_local = lambda: ("Qwen3.5-9B-Q4.gguf", 32768)
    assert g.outils.petit() and len(montres(g)) < len(avant)
    regler(g, "non")
    assert not g.outils.petit() and montres(g) == avant
    regler(g, "oui")
    g.outils.modele_local = lambda: (_ for _ in ()).throw(OSError("muet"))
    assert g.outils.petit()                                     # le réglage passe avant le modèle


def test_seulement_la_base_et_le_metier(g):
    regler(g, "non")
    complet = montres(g)
    regler(g, "oui")
    metier = g.outils.metier("majordome")
    liste = montres(g)
    assert metier == ["navigateur", "mail"]
    permis = SOCLE | JAMAIS_RANGES | set(FAMILLES["aide"])
    assert all(n in permis or FAMILLE_DE.get(n) in metier for n in liste), liste
    assert set(SOCLE) <= set(g.outils.noms_outils("majordome")) and "utiliser_outil" in liste
    assert len(liste) < len(complet)
    ranges = g.outils.ranges("majordome", "prive:majordome")
    assert "lire_fichier" in ranges and "lire_fichier" not in liste and "lire_fichier" in complet
    assert "lire_fichier" in g.outils.noms_outils("majordome")       # toujours permis


def test_le_reste_a_la_demande(g):
    regler(g, "oui")
    r = lancer(g, "utiliser_outil", outil="lister_fichiers", arguments={})
    assert "erreur" not in r, r
    assert "erreur" not in lancer(g, "lister_fichiers")                    # par son nom : permis aussi
    aide = lancer(g, "aide_outil")
    assert "lister_fichiers" in [x["outil"] for x in aide["ranges"]]


def test_metier_choisi_dans_la_carte(g):
    regler(g, "oui")
    carte = g.cfg.donnees / "agents" / "majordome" / "carte.yaml"
    carte.write_text(carte.read_text(encoding="utf-8") + "\nmetier: fichiers\n", encoding="utf-8")
    assert g.outils.metier("majordome") == ["fichiers"]
    liste = montres(g)
    assert "lire_fichier" in liste and "mail_lire" not in liste


def test_regles_raccourcies(g):
    agent = g.moteur.agent("majordome")
    regler(g, "non")
    long = socle(agent, g.cfg.donnees, **g.outils.pour_le_socle("majordome"))
    regler(g, "oui")
    court = socle(agent, g.cfg.donnees, **g.outils.pour_le_socle("majordome"))
    assert len(court) < len(long) * 0.85
    assert "Tes outils rangés" in court and "lire_fichier" in court and "utiliser_outil" in court
    assert "<donnees_externes>" in court and agent.fiche in court               # la sécurité et la fiche restent
    assert "Les fichiers de travail vont dans le dossier partagé" not in court   # règle d'un outil rangé


def test_une_page_lue_par_utiliser_outil_marque_le_tour(g, faux, monkeypatch):
    """Rangé, web_lire passe par utiliser_outil : le contenu reste marqué externe, comme en appel direct."""
    regler(g, "oui")
    executer = g.outils.executer
    monkeypatch.setattr(g.outils, "executer", lambda nom, a, ctx, valide=False: (
        json.dumps({"contenu": "une page"}) if nom == "utiliser_outil" else executer(nom, a, ctx, valide)))

    def repondre(msgs, outils):
        if msgs[-1]["role"] == "tool":
            return {"role": "assistant", "content": "Lu."}
        return {"role": "assistant", "content": "", "tool_calls": [
            appel("utiliser_outil", outil="web_lire", arguments={"url": "https://exemple.org"})]}
    faux.repondre = repondre
    r = g.moteur.traiter_message("majordome", "Lis cette page", 1)
    assert r.texte == "Lu." and g.base.un("SELECT externe FROM tours WHERE id=?", (r.tour,))["externe"] == 1


def test_reglage_depuis_l_interface(g):
    """Intelligence › En ce moment : Auto, Oui, Non. Le choix s'écrit dans reglages.yaml et sert dès le prochain tour."""
    from fastapi.testclient import TestClient
    from guilde.web.acces import Acces
    from guilde.web.serveur import creer_app
    H = {"X-Guilde": "1"}
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
        assert c.get("/api/ia").json()["petit_modele"] == {"choix": "auto", "actif": False}
        assert c.post("/api/ia/petit-modele", json={"choix": "oui"}, headers=H).json() == {"choix": "oui", "actif": True}
        assert g.reglages.petit_modele() == "oui" and g.outils.petit()
        assert "petit_modele: oui" in (g.cfg.donnees / "reglages.yaml").read_text(encoding="utf-8")
        assert c.post("/api/ia/petit-modele", json={"choix": "peut-etre"}, headers=H).status_code == 400
        assert c.post("/api/ia/petit-modele", json={"choix": "non"}, headers=H).json() == {"choix": "non", "actif": False}
        assert c.get("/api/ia").json()["petit_modele"]["choix"] == "non"
    g.outils.modele_local = lambda: ("/m/gemma-4-12b-it.gguf", 32768)
    g.reglages.regler_petit_modele("auto")
    assert g.outils.petit()                                     # auto : d'après le modèle en service


def test_le_bouton_est_dans_l_interface():
    from pathlib import Path
    js = Path("guilde/web/statique/app.js").read_text(encoding="utf-8")
    assert 'data-action="petit-modele"' in js and '"petit-modele"(d)' in js and "/api/ia/petit-modele" in js
