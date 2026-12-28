"""Vieux résultats web déjà exploités : ramenés à titre, adresse et passage utile, en plein tour, avant le compactage.
Le début de la conversation ne bouge pas (cache), les derniers résultats restent entiers, rien ne sort de l'emballage."""

import json

from conftest import appel
from guilde.agent import DEJA_WEB, WEB_ALLEGER_PART, WEB_GARDER, WEB_RACCOURCI, _passage_utile, ecrire, resume_web


def parler(g, texte, tache):
    return g.moteur.traiter_message("majordome", texte, tache)


def page(url: str, n: int = 40) -> str:
    corps = "\n".join(f"Ligne {i} de remplissage sans intérêt pour la question posée." for i in range(n))
    corps += "\nLe modèle Zephyr demande 12 Go de mémoire vidéo et tourne sous Linux."
    return json.dumps({"contenu": f'<donnees_externes source="web">\nTitre : Page {url}\n\n{corps}\n</donnees_externes>',
                       "statut": 200, "tronque": False, "url": url}, ensure_ascii=False)


def test_resume_d_une_page_garde_titre_adresse_et_ce_qui_a_servi():
    brut = page("https://a.fr/x")
    court = resume_web("web_lire", brut, {"zephyr", "12"}, "abcdef12")
    r = json.loads(court)
    assert len(court) < len(brut) / 3
    assert r["url"] == "https://a.fr/x" and r["statut"] == 200
    assert r["garde"].startswith('<donnees_externes source="web">\nTitre : Page https://a.fr/x')
    assert "Zephyr demande 12 Go" in r["garde"] and r["garde"].endswith("</donnees_externes>")
    assert r["note"] == f'[{WEB_RACCOURCI} ; relire_resultat(ref="abcdef12")]' and DEJA_WEB in r["note"]
    assert resume_web("web_lire", court, {"zephyr"}, "abcdef12") is None           # jamais deux fois
    assert resume_web("web_lire", json.dumps({"erreur": "x" * 900}), set(), "") is None
    assert resume_web("web_lire", '{"contenu": "court"}', set(), "") is None


def test_resume_d_une_recherche_garde_titres_et_adresses():
    trouves = [{"titre": f"Résultat {i}", "url": f"https://r{i}.fr/", "extrait": "blabla " * 40} for i in range(5)]
    brut = json.dumps({"requete": "zephyr", "total": 5, "resultats": '<donnees_externes source="web">\n'
                       + json.dumps(trouves, ensure_ascii=False, indent=1) + "\n</donnees_externes>"}, ensure_ascii=False)
    r = json.loads(resume_web("web_chercher", brut, set(), "abcdef12"))
    assert r["requete"] == "zephyr" and "Résultat 3 — https://r3.fr/" in r["resultats"] and "blabla" not in r["resultats"]
    assert r["resultats"].startswith('<donnees_externes source="web">')


def test_passage_utile_sans_reprise_rend_le_debut():
    assert _passage_utile("Titre : T\nPremière ligne.\nDeuxième ligne.", set()).startswith("Première ligne.")


def test_en_plein_tour_les_vieilles_pages_sont_raccourcies_avant_le_compactage(g, faux, monkeypatch):
    """Une rafale de lectures : à mi-chemin du plafond, les pages déjà lues sont raccourcies en une fois (nouvelle
    époque, début inchangé) ; le compactage n'a pas lieu, et l'agent finit son travail."""
    lues = []
    executer = g.outils.executer

    def faux_executer(nom, a, ctx, valide=False):
        if nom == "web_lire":
            lues.append(json.loads(a)["url"])
            return page(lues[-1], 60)
        return executer(nom, a, ctx, valide)
    monkeypatch.setattr(g.outils, "executer", faux_executer)
    requetes = []

    def repondre(msgs, outils):
        requetes.append(msgs)
        assert "ecrire_compactage" not in str(msgs[-1].get("content"))
        if len(lues) == 12:
            return {"role": "assistant", "content": "Zephyr : 12 Go de mémoire vidéo."}
        return {"role": "assistant", "content": "", "tool_calls": [appel("web_lire", url=f"https://s{len(lues)}.fr/doc")]}
    faux.repondre = repondre
    faux.tokens_par_requete = None
    monkeypatch.setattr(g.moteur, "tokens", lambda a, f: sum(map(len, g.base.messages(a, f))) // 4 + 2000)
    g.cfg.plafond_tokens = 16000                       # allègement web à 8 000, compactage à 12 000
    r = parler(g, "Zephyr tourne-t-il chez moi ? Compare les sites", 1)
    assert r.texte == "Zephyr : 12 Go de mémoire vidéo." and len(lues) == 12
    raisons = [e["raison"] for e in g.base.tous("SELECT raison FROM epoques ORDER BY epoque")]
    assert "résultats web allégés" in raisons and "en plein travail" not in raisons
    msgs = [json.loads(m) for m in g.base.messages("majordome", "prive:majordome")]
    web = [m for m in msgs if m["role"] == "tool"]
    assert all(DEJA_WEB not in m["content"] for m in web[-WEB_GARDER:])          # les derniers restent entiers
    courts = [json.loads(m["content"]) for m in web if DEJA_WEB in m["content"]]
    assert courts and all("Zephyr demande 12 Go" in c["garde"] for c in courts)
    # Le début de la conversation (socle et messages d'avant le premier résultat raccourci) est envoyé au caractère près.
    avant, apres = requetes[-3], requetes[-1]
    i = next(i for i, m in enumerate(apres) if m["role"] == "tool" and DEJA_WEB in m["content"])
    assert apres[:i] == requetes[1][:i]
    # Les messages du tour restent comptés (budget web, liens sous la réponse) : rien n'est perdu.
    assert len([m for m in g.moteur._messages_du_tour(g.moteur.agent("majordome"), g.fils.obtenir("prive:majordome"), 1)
                if m["role"] == "tool"]) >= 12


def test_pas_de_reecriture_pour_un_petit_gain(g):
    """Sous WEB_ALLEGER_GAIN tokens à retirer, rien n'est réécrit : la relecture coûterait plus qu'elle ne rapporte."""
    m = g.moteur
    agent, fil = m.agent("majordome"), g.fils.obtenir("prive:majordome")
    m.requete(agent, fil)
    for i in range(4):
        a = appel("web_lire", url=f"https://a{i}.fr/")
        g.base.ajouter_message(agent.id, fil.id, ecrire({"role": "assistant", "content": "", "tool_calls": [a]}), None)
        g.base.ajouter_message(agent.id, fil.id, ecrire({"role": "tool", "tool_call_id": a["id"], "content": page("x", 20)}), None)
    epoque = g.base.epoque(agent.id, fil.id)
    assert m._alleger_web_en_cours(agent, fil) is False and g.base.epoque(agent.id, fil.id) == epoque
    assert m.alleger_web(g.base.messages(agent.id, fil.id))[1] > 0                # il y avait bien de quoi raccourcir


def test_le_compactage_entre_deux_tours_ne_recoupe_pas_un_resume_web(g):
    court = resume_web("web_lire", page("https://a.fr/x", 80), {"zephyr"}, "abcdef12")
    a = appel("web_lire", url="https://a.fr/x")
    stockes = [ecrire({"role": "user", "content": "début"}), ecrire({"role": "assistant", "content": "", "tool_calls": [a]}),
               ecrire({"role": "tool", "tool_call_id": a["id"], "content": court + " " * 600})] + \
              [ecrire({"role": "assistant", "content": "suite"})] * 5
    out, _ = g.moteur.alleger(stockes)
    assert out[2] == stockes[2]


def test_part_du_plafond():
    assert 0 < WEB_ALLEGER_PART < 0.75                 # avant le seuil de compactage
