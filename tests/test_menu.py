"""Le menu du clic droit : ranger la liste, remettre en non lu, renommer et dupliquer un agent."""

import json

import pytest

from guilde import galerie
from guilde.fiches import lire_fiche, rangement, ranger
from guilde.web.serveur import choisir_notification
from test_web import H, client, web  # noqa: F401 — fixtures


def poster(c, chemin, **corps):
    return c.post(chemin, json=corps, headers=H)


def fil(c, id_):
    return next(f for f in c.get("/api/fils").json()["fils"] if f["id"] == id_)


def test_ranger_garde_les_autres_reglages(g):
    d = g.cfg.donnees
    assert rangement(d) == {"epingles": [], "masques": [], "muets": []}
    (d / "interface.yaml").write_text("autre_reglage: oui\n", encoding="utf-8")
    ranger(d, "prive:majordome", "epingles", True)
    ranger(d, "prive:majordome", "epingles", True)                     # deux fois : une seule entrée
    assert ranger(d, "salon:atelier", "epingles", True)["epingles"] == ["prive:majordome", "salon:atelier"]
    assert "autre_reglage: oui" in (d / "interface.yaml").read_text(encoding="utf-8")
    assert ranger(d, "prive:majordome", "epingles", False)["epingles"] == ["salon:atelier"]
    with pytest.raises(ValueError):
        ranger(d, "prive:majordome", "autre", True)
    (d / "interface.yaml").write_text("epingles: oui\nmasques: [3, 'prive:chef']\n", encoding="utf-8")      # fichier abîmé à la main
    assert rangement(d) == {"epingles": [], "masques": ["prive:chef"], "muets": []}


def test_rangement_par_l_interface(client):  # noqa: F811
    # une conversation jamais ouverte se range aussi ; un agent ou un fil inconnu est refusé, sans rien créer
    r = poster(client, "/api/fils/prive:chef/rangement", quoi="masques", oui=True)
    assert r.status_code == 200 and r.json()["rangement"]["masques"] == ["prive:chef"]
    assert client.get("/api/fils").json()["rangement"]["masques"] == ["prive:chef"]
    assert poster(client, "/api/fils/prive:personne/rangement", quoi="masques", oui=True).status_code == 404
    assert poster(client, "/api/fils/salon:rien/rangement", quoi="masques", oui=True).status_code == 404
    assert "prive:personne" not in [f["id"] for f in client.get("/api/fils").json()["fils"]]
    client.cookies.clear()
    assert poster(client, "/api/fils/prive:chef/rangement", quoi="masques", oui=False).status_code == 401


def test_marquer_non_lu(client, g):  # noqa: F811
    assert poster(client, "/api/fils/prive:chef/non-lu").status_code == 400                     # aucun message reçu
    g.equipe.publier("prive:chef", "agent:chef", "Premier", cibles=[])
    g.equipe.publier("prive:chef", "agent:chef", "Second", cibles=[])
    g.equipe.publier("prive:chef", "utilisateur", "Merci", cibles=[])
    client.get("/api/fils/prive:chef/messages")
    assert fil(client, "prive:chef")["non_lus"] == 0
    assert poster(client, "/api/fils/prive:chef/non-lu").status_code == 200
    assert fil(client, "prive:chef")["non_lus"] == 1
    client.get("/api/fils/prive:chef/messages")
    assert fil(client, "prive:chef")["non_lus"] == 0


def test_notifications_coupees_sauf_decisions():
    def notif(auteur, texte, muets):
        return choisir_notification("prive:chef", auteur, texte, {}, [1], 0.0, muets)
    coupe = ["prive:chef"]
    assert notif("agent:chef", "Bonjour", []) and not notif("agent:chef", "Bonjour", coupe)
    assert not notif("guilde", "Message de Chef (routine) : …", coupe)
    assert notif("guilde", "Carte de validation V-1 : …", coupe) and notif("guilde", "ALERTE : …", coupe)
    assert notif("agent:chef", "Bonjour", ["prive:autre"])


def test_renommer(client, g):  # noqa: F811
    fiche = g.cfg.donnees / "agents" / "chef" / "fiche.md"
    meta, corps = lire_fiche(fiche)
    assert "**Chef**" in corps
    assert poster(client, "/api/agents/chef/nom", nom="  Capitaine   Léo ").json() == {"nom": "Capitaine Léo"}
    neuve, texte = lire_fiche(fiche)
    assert neuve == {**meta, "nom": "Capitaine Léo"}
    assert texte == corps.replace("**Chef**", "**Capitaine Léo**").replace("\nChef :", "\nCapitaine Léo :")      # dont ses répliques
    assert g.equipe.nom("agent:chef") == "Capitaine Léo" and g.equipe.mentions("@capitaineléo", ["chef"], "utilisateur") == ["chef"]
    assert poster(client, "/api/agents/chef/nom", nom="capitaine léo").status_code == 200        # changer une majuscule
    for faux in ("", "Flamou", "a\nid: x", "x: y", "<b>"):
        assert poster(client, "/api/agents/chef/nom", nom=faux).status_code == 400, faux
    assert poster(client, "/api/agents/personne/nom", nom="X").status_code == 404
    for piege in ("No", "123", "null"):                                                          # des mots que YAML lit autrement
        assert poster(client, "/api/agents/chef/nom", nom=piege).status_code == 200
        assert lire_fiche(fiche)[0]["nom"] == piege


def test_dupliquer_repart_de_zero(client, g):  # noqa: F811
    g.reglages.regler_autonomie("chef", "autonome")
    (g.cfg.donnees / "agents" / "chef" / "fil-rouge.yaml").write_text("objectif: secret\n", encoding="utf-8")
    r = poster(client, "/api/agents/chef/dupliquer", nom="Chef du jardin")
    assert r.json() == {"id": "chef-du-jardin", "fil": "prive:chef-du-jardin"}
    meta, corps = lire_fiche(g.cfg.donnees / "agents" / "chef-du-jardin" / "fiche.md")
    assert (meta["id"], meta["nom"], meta["avatar"]) == ("chef-du-jardin", "Chef du jardin", {"perso": False})
    assert "**Chef du jardin**" in corps and g.equipe.carte("chef-du-jardin")["specialite"] == g.equipe.carte("chef")["specialite"]
    assert sorted(p.name for p in (g.cfg.donnees / "agents" / "chef-du-jardin").iterdir()) == ["carte.yaml", "fiche.md"]
    assert g.reglages.autonomie("chef-du-jardin") == "prudent" and g.equipe.nom("agent:chef") == "Chef"
    assert poster(client, "/api/agents/chef/dupliquer", nom="Chef").status_code == 400
    for unique in galerie.UNIQUES:
        if unique in g.equipe.agents():
            assert poster(client, f"/api/agents/{unique}/dupliquer", nom="Autre").status_code == 400


def test_menu_et_serveur_d_accord():
    from guilde.web.serveur import STATIQUE
    js = (STATIQUE / "menu.js").read_text(encoding="utf-8")
    assert f"const UNIQUES = {json.dumps(list(galerie.UNIQUES))}" in js
    assert '"/s/menu.js"' in (STATIQUE / "sw.js").read_text(encoding="utf-8")
