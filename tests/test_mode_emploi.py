"""Mode d'emploi adapté : chaque agent ne lit que les règles des outils qu'il a, y compris un agent tout neuf."""
from guilde import permissions
from guilde.contexte import REGLES_GUILDE, regles, socle
from guilde.fiches import charger_agent, installer_modele

MAIL, NAV, CODE, FICHIERS = "Mails de l'utilisateur", "Chrome de l'utilisateur", "Dans un dépôt de code", "dossier partagé (lister"


def texte(g, agent):
    return g.moteur.requete(g.moteur.agent(agent), g.fils.obtenir(f"prive:{agent}"))[0]["content"]


def test_seulement_les_regles_de_ses_outils(g):
    installer_modele(g.cfg.donnees, "relecteur")
    t = texte(g, "relecteur")
    assert MAIL not in t and NAV not in t and CODE not in t
    assert "# Ta mémoire" in t and "deleguer" in t and "<donnees_externes>" in t   # le commun reste
    assert len(t) < len(socle(charger_agent(g.cfg.donnees, "relecteur"), g.cfg.donnees))      # plus court que tout
    # Une famille donnée par l'utilisateur apporte son mode d'emploi, sans rien d'autre à faire.
    permissions.regler(g, "relecteur", "famille", "mail", True)
    assert MAIL in texte(g, "relecteur")


def test_un_nouvel_agent_a_le_mode_d_emploi_de_ses_outils(g):
    installer_modele(g.cfg.donnees, "relecteur", "codeur")
    carte = g.cfg.donnees / "agents" / "codeur" / "carte.yaml"
    carte.write_text(carte.read_text(encoding="utf-8").replace("id: relecteur", "id: codeur")
                     + "familles: [fichiers, code]\n", encoding="utf-8")
    t = texte(g, "codeur")
    assert CODE in t and FICHIERS in t and MAIL not in t and NAV not in t


def test_outils_ranges_nommes_et_logiciels():
    t = regles({"carnet", "utiliser_outil", "outils_externes", "consulter_collegue"}, ["consulter_collegue"],
               ["forge3d_trancher"])
    assert "Tes outils rangés (permis, mais hors de ta liste) : consulter_collegue." in t
    assert "forge3d_trancher" in t and "outils_externes puis utiliser_outil" in t
    sans = regles({"carnet"}, [], [])
    assert "rangés" not in sans and "vrais logiciels" not in sans


def test_version_complete_inchangee():
    for morceau in (MAIL, NAV, CODE, FICHIERS, "vrais logiciels", "rangés hors de ta liste"):
        assert morceau in REGLES_GUILDE
