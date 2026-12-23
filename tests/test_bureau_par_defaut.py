"""Bureau par défaut : un nouvel agent créé par le Forgeron reçoit les outils du bureau, sauf retrait explicite."""

import json

from guilde.fiches import installer_modele
from guilde.fiches import charger_agent
from guilde.outils import ContexteTour
from guilde.permissions import regler_famille

FICHE = """---
id: {id}
nom: {nom}
version: 1
langue: fr
reglage: courant
avatar: {{forme: ronde, couleur: "#123456", accessoires: []}}
---

# Qui tu es
Tu es **{nom}**, tu aides l'utilisateur dans ses tâches de tous les jours, avec soin.

# Tes règles
- Tu demandes toujours avant une action risquée.
"""
BUREAU = {"bureau_lire", "bureau_voir", "bureau_agir", "bureau_guider"}


def forge(g, nom, **args):
    ctx = ContexteTour(agent=charger_agent(g.cfg.donnees, "forgeron"), tour=None,
                       fil=g.fils.obtenir("prive:forgeron"), portees=[])
    return json.loads(g.outils.executer(nom, json.dumps(args, ensure_ascii=False), ctx))


def installer(g, agent, **brouillon):
    forge(g, "forge_brouillon", agent=agent, fiche=FICHE.format(id=agent, nom=agent.capitalize()),
          carte=f"id: {agent}\nnom: {agent}\nspecialite: aide\ndisponibilite: active\n", **brouillon)
    r = forge(g, "forge_installer", agent=agent, resume="essai")
    assert "en_attente_validation" in r, r
    g.decider(int(r["en_attente_validation"][2:]), "confirmer")


def test_nouvel_agent_du_forgeron_recoit_le_bureau(g):
    installer_modele(g.cfg.donnees, "forgeron")
    installer_modele(g.cfg.donnees, "majordome")
    avant = set(g.outils.noms_outils("majordome"))
    # Sans accès proposés, et avec des accès proposés qui ne parlent pas du bureau.
    installer(g, "assistant")
    installer(g, "rangeur", acces={"familles": ["fichiers"]})
    for agent in ("assistant", "rangeur"):
        assert BUREAU <= set(g.outils.noms_outils(agent)), agent
        assert "lister_fichiers" in g.outils.noms_outils(agent)          # le dossier partagé reste
    # Un agent déjà là n'est pas touché.
    assert set(g.outils.noms_outils("majordome")) == avant and not BUREAU & avant


def test_retrait_explicite_du_bureau_respecte(g, faux):
    installer_modele(g.cfg.donnees, "forgeron")
    # Un choix outil par outil n'est proposé qu'après le banc : on le passe avec le faux modèle.
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "Bonjour."}
    faux.json_reponses = [{"reussi": True, "raison": "ok"}]
    forge(g, "forge_brouillon", agent="discret", fiche=FICHE.format(id="discret", nom="Discret"),
          carte="id: discret\nnom: discret\nspecialite: aide\ndisponibilite: active\n", tests=[{"nom": "bonjour", "message": "Dis bonjour", "attendu": "dit bonjour"}],
              acces={"familles": ["fichiers"], "outils": {"retirer": {
                  "bureau_lire": "l'utilisateur ne veut pas", "bureau_voir": "l'utilisateur ne veut pas",
                  "bureau_agir": "l'utilisateur ne veut pas", "bureau_guider": "l'utilisateur ne veut pas"}}})
    proposes = g.outils.forgeron.acces("discret")
    assert "bureau" not in proposes.get("familles", []) and set(proposes["outils"]["retirer"]) == BUREAU, proposes
    assert forge(g, "forge_tester", agent="discret")["score"] == "1/1"
    r = forge(g, "forge_installer", agent="discret", resume="essai")
    assert "en_attente_validation" in r, r
    g.decider(int(r["en_attente_validation"][2:]), "confirmer")
    assert not BUREAU & set(g.outils.noms_outils("discret"))


def test_coaching_n_ajoute_pas_le_bureau_a_un_agent_existant(g):
    installer_modele(g.cfg.donnees, "forgeron")
    installer_modele(g.cfg.donnees, "redacteur")
    forge(g, "forge_brouillon", agent="redacteur", acces={"familles": ["fichiers"]})
    assert "bureau" not in (g.outils.forgeron.acces("redacteur").get("familles") or [])


def test_utilisateur_peut_retirer_le_bureau_ensuite(g):
    installer_modele(g.cfg.donnees, "forgeron")
    installer(g, "assistant")
    regler_famille(g, "assistant", "bureau", False)
    assert not BUREAU & set(g.outils.noms_outils("assistant"))
    # Un coaching ensuite ne le lui rend pas.
    forge(g, "forge_brouillon", agent="assistant", acces={"familles": ["fichiers"]})
    assert "bureau" not in (g.outils.forgeron.acces("assistant").get("familles") or [])
