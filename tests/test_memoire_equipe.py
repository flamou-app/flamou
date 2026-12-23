"""Mémoire des agents et travail en équipe : identité apprise, carnet, savoir partagé, tableau, étapes, renfort."""

import json

import pytest
from fastapi.testclient import TestClient

from conftest import appel
from guilde.app import initialiser
from guilde.outils import ContexteTour
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}


@pytest.fixture
def eq(g):
    for m in ("chef-de-projet", "specialiste-3d", "relecteur"):
        initialiser(g, m)
    g.fils.creer_salon("atelier", ["chef", "specialiste", "relecteur"], projet="drone")
    return g


def outil(g, qui, fil, nom, **args):
    ctx = ContexteTour(agent=g.moteur.agent(qui), tour=None, fil=g.fils.obtenir(fil),
                       portees=g.fils.portees(g.fils.obtenir(fil), qui), appel="t-" + nom + str(len(args)))
    return json.loads(g.outils.executer(nom, json.dumps(args), ctx))


def test_identite_proposee_validee_pour_l_equipe_et_carnet(eq, faux):
    g = eq
    r = outil(g, "specialiste", "salon:atelier", "proposer_identite", rubrique="methode",
              texte="Vérifie toujours la buse avant une impression longue.", pourquoi="impression ratée", pour_equipe=True)
    assert r["ok"] and not g.identites.lire("specialiste") and not g.identites.lire("equipe")      # rien avant l'accord
    l = g.lecons.en_attente()[0]
    assert l["rubrique"] == "methode" and l["equipe"] and l["pourquoi"] == "impression ratée"
    from guilde import actions
    actions.decider_lecon(g, l["id"], True, texte="Vérifie la buse avant toute impression de plus d'une heure.")
    assert [x["texte"] for x in g.identites.lire("equipe")] == ["Vérifie la buse avant toute impression de plus d'une heure."]
    # Le chef le reçoit dans son socle, avec la mention « toute l'équipe ».
    socle = g.moteur.requete(g.moteur.agent("chef"), g.fils.obtenir("salon:atelier"))[0]["content"]
    assert "Pour toute l'équipe" in socle and "plus d'une heure" in socle

    # Carnet : privé, à part de la mémoire ; une note publiée est lisible par un collègue.
    n1 = outil(g, "specialiste", "salon:atelier", "carnet", action="noter", texte="Comparer PETG et ASA pour le carter")
    n2 = outil(g, "specialiste", "salon:atelier", "carnet", action="noter", texte="Brouillon : ne pas montrer", publier=False)
    outil(g, "specialiste", "salon:atelier", "carnet", action="publier", id=n1["id"])
    assert not g.souvenirs.lire("agent:specialiste")
    vu = outil(g, "chef", "salon:atelier", "consulter_collegue", agent="specialiste")
    assert [n["texte"] for n in vu["notes_publiees"]] == ["Comparer PETG et ASA pour le carter"]
    assert vu["identite"] == {} and vu["carte"]["id"] == "specialiste"
    outil(g, "specialiste", "salon:atelier", "carnet", action="rayer", id=n2["id"])
    assert len(outil(g, "specialiste", "salon:atelier", "carnet", action="lire")["notes"]) == 1


def test_savoir_de_metier_consultable_par_les_collegues(eq):
    g = eq
    outil(g, "specialiste", "salon:atelier", "noter_souvenir", texte="Le PETG s'imprime à 240 °C sur la Prisme.",
          type="fait", portee="agent")
    assert outil(g, "chef", "salon:atelier", "chercher_souvenirs", requete="PETG température")["souvenirs"] == []
    trouve = outil(g, "chef", "salon:atelier", "chercher_souvenirs", requete="PETG température", chez="specialiste")
    assert "240" in trouve["souvenirs"][0]["texte"]
    assert outil(g, "chef", "salon:atelier", "chercher_souvenirs", requete="PETG", chez="equipe")["souvenirs"]
    assert "240" in outil(g, "chef", "salon:atelier", "consulter_collegue", agent="specialiste", requete="PETG")["savoir"][0]["texte"]


def test_etapes_enchainees_tableau_bilan_et_experience(eq, faux):
    g = eq
    a = outil(g, "chef", "salon:atelier", "deleguer", agent="specialiste", titre="Modéliser le carter", demande="Modèle 3D")
    b = outil(g, "chef", "salon:atelier", "deleguer", agent="relecteur", titre="Vérifier le carter",
              demande="Relis le modèle", apres=[a["tache"]])
    na, nb = int(a["tache"][2:]), int(b["tache"][2:])
    # Un numéro deviné qui désigne la tâche d'un autre projet est refusé ; le titre exact fonctionne.
    ailleurs = g.equipe.creer_tache("Autre projet", "x", "specialiste", "utilisateur", "prive:specialiste")
    refus = outil(g, "chef", "salon:atelier", "deleguer", agent="relecteur", titre="x", demande="y", apres=[f"T-{ailleurs}"])
    assert "pas une tâche de ce projet" in refus.get("erreur", "")
    c = outil(g, "chef", "salon:atelier", "deleguer", agent="relecteur", titre="Contrôle final", demande="z",
              apres=["Modéliser le carter"])
    assert g.equipe.attentes(int(c["tache"][2:])) == [na]
    assert "démarrera quand" in b["info"] and g.equipe.attentes(nb) == [na]
    assert not g.base.tous("SELECT 1 FROM file WHERE fil=?", (f"tache:{nb}",))          # pas encore de travail
    tab = outil(g, "chef", "salon:atelier", "tableau")
    assert [t["tache"] for t in tab["taches"]][:2] == [f"T-{na}", f"T-{nb}"] and tab["taches"][1]["attend"] == [f"T-{na}"]

    # Le spécialiste finit, avec un bilan : l'étape suivante démarre seule, l'expérience et la proposition suivent.
    outil(g, "specialiste", f"tache:{na}", "passer_la_main", fait="Carter modélisé (carter.stl)", prochain="demandeur",
          bilan="Commencer par les cotes critiques avant de modéliser le reste.")
    assert g.equipe.tache(na)["statut"] == "terminee" and g.equipe.attentes(nb) == []
    assert g.base.tous("SELECT 1 FROM file WHERE fil=? AND agent='relecteur'", (f"tache:{nb}",))
    assert "carter" in g.identites.lire("specialiste")[0]["texte"].lower() and g.identites.lire("specialiste")[0]["rubrique"] == "experience"
    prop = [l for l in g.lecons.en_attente() if l["agent"] == "specialiste"]
    assert prop and prop[0]["rubrique"] == "methode" and "bilan de T-" in prop[0]["pourquoi"]
    assert g.equipe.annuaire(sauf="chef")[0].get("experience") or any(c.get("experience") for c in g.equipe.annuaire())

    # Le chef voit les changements du tableau au début de son prochain tour (zone C), sans les demander.
    g.equipe.publier("salon:atelier", "utilisateur", "@chef où en est-on ?")
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "On avance."}
    g.moteur.tour("chef", "salon:atelier")
    zone = faux.requetes[-1][-1]["content"]
    assert f"T-{na}" in zone and "terminée" in zone and "démarre" in zone


def test_renfort_externe_et_voie_parallele(eq, faux):
    g = eq
    import httpx
    g.ia._http = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"data": [{"id": "grok-4"}]})))
    g.ia.enregistrer_cle("grok", "xai-cle-de-test-0123456789abcd")
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
        p = c.get("/api/panneau", params={"fil": "salon:atelier"}).json()
        assert p["renfort"]["choix"] == [{"modele": "api:grok", "nom": "Grok (clé d'API)"}] and p["renfort"]["actuel"] is None
        assert c.post("/api/fils/salon:atelier/renfort", json={"modele": "api:chatgpt"}, headers=H).status_code == 400
        assert c.post("/api/fils/salon:atelier/renfort", json={"modele": "api:grok"}, headers=H).json()["actuel"] == "api:grok"
        # Identité : l'utilisateur ajoute et retire lui-même un trait.
        x = c.post("/api/agents/chef/identite", json={"rubrique": "relation", "texte": "Tutoie l'utilisateur."}, headers=H).json()
        assert c.get("/api/agents/chef/identite").json()["propre"]["relation"][0]["texte"] == "Tutoie l'utilisateur."
        assert c.post("/api/agents/chef/identite", json={"rubrique": "experience", "texte": "x"}, headers=H).status_code == 400
        assert c.delete(f"/api/agents/chef/identite/{x['id']}", headers=H).json()["ok"]
    n = g.equipe.creer_tache("Chercher un fournisseur", "Trouve du PETG", "specialiste", "chef", "salon:atelier")
    assert g.claude.modele(f"tache:{n}") == "api:grok"                       # la tâche du projet part en renfort
    orch = g.orchestrateur()
    orch._fil_ext = object()                                                 # voie externe active (sans la lancer)
    fichier = g.base.un("SELECT * FROM file WHERE fil=?", (f"tache:{n}",))
    assert orch.externe(fichier)
    assert fichier["id"] in [r["id"] for r in orch._executables("externe")]
    assert fichier["id"] not in [r["id"] for r in orch._executables("locale")]


def test_les_outils_appeles_sont_signales_en_direct(g, faux):
    vus = []
    g.moteur.sur_outil = lambda agent, fil, info: vus.append((agent, fil, info["nom"], info["etat"], info.get("action")))
    reponses = iter([{"role": "assistant", "content": "", "tool_calls": [appel("carnet", action="noter", texte="Piste")]},
                     {"role": "assistant", "content": "Noté."}])
    faux.repondre = lambda msgs, o: next(reponses)
    g.moteur.traiter_message("majordome", "Note une piste", 1)
    assert vus == [("majordome", "prive:majordome", "carnet", "debut", "noter"),
                   ("majordome", "prive:majordome", "carnet", "fin", "noter")]


def test_rendre_a_l_utilisateur_revient_au_demandeur(eq, faux):
    g = eq
    a = outil(g, "chef", "salon:atelier", "deleguer", agent="specialiste", titre="Une pièce", demande="Modèle 3D")
    n = int(a["tache"][2:])
    r = outil(g, "specialiste", f"tache:{n}", "passer_la_main", fait="Pièce faite", prochain="L'utilisateur")
    assert r.get("statut") == "terminee" and g.equipe.tache(n)["statut"] == "terminee"


def test_plusieurs_conversations_en_ligne_a_la_fois(eq, monkeypatch):
    """IA en ligne : des agents différents avancent ensemble ; jamais deux travaux du même agent ni du même fil. L'arrêt d'une
    conversation ne coupe que celle-là."""
    import threading
    import time
    from guilde.llm import Annule
    g = eq
    taches = {a: [g.equipe.creer_tache(f"T{i}", "Travail", a, "utilisateur", "salon:atelier") for i in range(2)]
              for a in ("chef", "specialiste")}
    orch = g.orchestrateur()
    monkeypatch.setattr(orch, "externe", lambda row: True)
    verrou, actifs, vus, coupes, libre = threading.Lock(), [], [], [], threading.Event()

    def tour(agent, fil, sur_texte=None, annulation=None):
        with verrou:
            actifs.append((agent, fil))
            vus.append(list(actifs))
        try:
            while not libre.wait(0.02):
                if annulation.levee:
                    coupes.append(fil)
                    raise Annule()
        finally:
            with verrou:
                actifs.remove((agent, fil))
        return None

    monkeypatch.setattr(g.moteur, "tour", tour)
    orch.demarrer()
    try:
        fin = time.monotonic() + 5
        while time.monotonic() < fin and len(actifs) < 2:
            time.sleep(0.02)
        assert {a for a, _ in actifs} == {"chef", "specialiste"}
        fil = f"tache:{taches['chef'][0]}"
        assert orch.interrompre_fil(fil)
        while time.monotonic() < fin and not coupes:
            time.sleep(0.02)
        assert coupes == [fil]
        libre.set()
        assert orch.attendre_calme(10)
    finally:
        libre.set()
        orch.arreter()
    for ensemble in vus:
        assert len({a for a, _ in ensemble}) == len(ensemble) == len({f for _, f in ensemble})


def test_deuxieme_voie_locale_si_le_modele_tient_sur_la_carte(eq, faux, monkeypatch):
    """Modèle tout entier dans la carte : deux agents avancent ensemble en local. Un message de l'utilisateur à l'un des deux ne coupe
    que lui. Sinon (ou sans place pour deux), un seul à la fois."""
    import threading
    import time
    from types import SimpleNamespace
    from guilde.llm import Annule
    g = eq
    for a in ("chef", "specialiste"):
        g.equipe.creer_tache(f"T {a}", "Travail", a, "utilisateur", "salon:atelier")
    orch = g.orchestrateur()
    entier = {"oui": False}
    orch.ia = SimpleNamespace(tout_sur_la_carte=lambda: entier["oui"], reprendre=lambda: None, fermer=lambda: None,
                              actif=lambda _f: None, locaux=lambda: [])
    monkeypatch.setattr(g.moteur, "tiennent_ensemble", lambda *c: True)
    monkeypatch.setattr(faux, "sante", lambda: True)
    monkeypatch.setattr(orch, "externe", lambda row: False)
    monkeypatch.setattr(orch, "_modele_principal_pour", lambda row: False)
    actifs, coupes, libre = [], [], threading.Event()

    def tour(agent, fil, sur_texte=None, annulation=None):
        actifs.append((agent, fil))
        try:
            while not libre.wait(0.02):
                if annulation.levee:
                    coupes.append(agent)
                    raise Annule()
        finally:
            actifs.remove((agent, fil))
        return None

    def attendre(condition, delai=6):
        fin = time.monotonic() + delai
        while time.monotonic() < fin and not condition():
            time.sleep(0.02)
        return condition()

    monkeypatch.setattr(g.moteur, "tour", tour)
    orch.demarrer()
    try:
        assert attendre(lambda: len(actifs) == 1)
        assert not attendre(lambda: len(actifs) > 1, 1.5)           # modèle en partie sur le processeur : un seul
        entier["oui"] = True
        assert attendre(lambda: len(actifs) == 2) and len({a for a, _ in actifs}) == 2
        aide = orch._appoint.en_cours["agent"]
        g.equipe.enfiler("tour", aide, f"prive:{aide}", 1)           # l'utilisateur lui parle
        assert attendre(lambda: aide in coupes)
        libre.set()
        assert orch.attendre_calme(10)
    finally:
        libre.set()
        orch.arreter()


def test_deux_conversations_ne_prennent_pas_la_meme_place(g):
    m = g.moteur
    m._nb_slots = 2
    m._places_prises = {m.slot("a", "f1")}
    m.slot("b", "f2")
    assert m.slot("c", "f3") not in m._places_prises               # la place où une réponse s'écrit n'est pas prise
