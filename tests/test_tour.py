"""Un tour de conversation, et la règle d'or du cache : on n'ajoute qu'à la fin."""

import json

import pytest
from conftest import appel
from guilde.fiches import charger_agent


def ecrit(m):
    return json.dumps(m, ensure_ascii=False, sort_keys=False)


def parler(g, texte, tache):
    return g.moteur.traiter_message("majordome", texte, tache)


def test_tour_avec_outil_memoire(g, faux):
    r = parler(g, "Retiens que j'imprime surtout en PETG", 1)
    assert r.texte.startswith("C'est noté, l'utilisateur") and r.appels == 1
    souvenirs = g.souvenirs.lire("moi")
    assert [s.texte for s in souvenirs] == ["j'imprime surtout en PETG"]
    assert souvenirs[0].source == "agent:majordome"
    auteurs = [l["auteur"] for l in g.base.tous("SELECT auteur FROM journal ORDER BY id")]
    assert auteurs == ["utilisateur", "agent:majordome"]
    assert "majordome (prive:majordome) : tour" in g.depot.historique(1)[0][2]


def test_chaque_requete_commence_exactement_comme_la_precedente(g, faux):
    for i, t in enumerate(["Bonjour", "Retiens que j'aime le PLA", "Décide d'acheter des bacs", "Merci"], 1):
        parler(g, t, i)
    reqs = faux.requetes
    assert len(reqs) == 6   # 4 tours, dont 2 avec un appel d'outil (une requête de plus chacun)
    for avant, apres in zip(reqs, reqs[1:]):
        assert len(apres) > len(avant)
        assert [ecrit(m) for m in apres[: len(avant)]] == [ecrit(m) for m in avant]


def test_fiche_intacte_en_tete_et_zone_c_collee_au_message(g, faux):
    fiche = charger_agent(g.cfg.donnees, "majordome").fiche
    avant = (g.cfg.donnees / "agents" / "majordome" / "fiche.md").read_bytes()
    parler(g, "Bonjour", 1)
    parler(g, "Retiens que je vis à Lyon", 2)
    for req in faux.requetes:
        assert req[0]["role"] == "system" and fiche in req[0]["content"]
    assert (g.cfg.donnees / "agents" / "majordome" / "fiche.md").read_bytes() == avant
    msg = faux.requetes[-1][-3]
    assert msg["role"] == "user" and msg["content"].startswith("<contexte_du_tour>\nDate : ")
    assert msg["content"].endswith("Retiens que je vis à Lyon")


def test_souvenirs_utiles_proposes_une_seule_fois_par_epoque(g, faux):
    g.souvenirs.ajouter("agent:majordome", "fait", "La perceuse de l'utilisateur est une Makita", "utilisateur")
    parler(g, "Tu te souviens de ma perceuse ?", 1)
    parler(g, "Et ma perceuse, elle est bien ?", 2)
    users = [m["content"] for m in faux.requetes[-1] if m["role"] == "user"]
    assert "Makita" in users[-2] and "Makita" not in users[-1]


def test_changements_venus_d_ailleurs(g, faux):
    parler(g, "Bonjour", 1)
    s = g.souvenirs.ajouter("moi", "fait", "L'utilisateur a deux chats", "utilisateur")
    g.base.evenement("moi", "utilisateur", f"l'utilisateur a noté lui-même ({s.id}) : l'utilisateur a deux chats")
    parler(g, "Quoi de neuf ?", 2)
    zone = faux.requetes[-1][-1]["content"]
    assert "Changements depuis ton dernier tour" in zone and "deux chats" in zone
    parler(g, "Et maintenant ?", 3)
    assert "Changements" not in faux.requetes[-1][-1]["content"]


def test_ses_propres_changements_ne_lui_sont_pas_renvoyes(g, faux):
    parler(g, "Retiens que j'aime le vert", 1)
    parler(g, "Bonjour", 2)
    assert "Changements" not in faux.requetes[-1][-1]["content"]


def test_pas_de_limite_au_travail_normal(g, faux):
    """Plus de limite à 8 outils : un vrai travail (appels tous différents) va jusqu'au bout sans « continue »."""
    def repondre(msgs, outils):
        n = sum(1 for m in msgs if m["role"] == "tool")
        if n >= 30:
            return {"role": "assistant", "content": "Fini : 30 recherches faites."}
        return {"role": "assistant", "content": "", "tool_calls": [
            {"id": f"x{len(msgs)}", "type": "function",
             "function": {"name": "chercher_souvenirs", "arguments": json.dumps({"requete": f"piste {n}"})}}]}
    faux.repondre = repondre
    r = parler(g, "Cherche partout", 1)
    assert r.texte == "Fini : 30 recherches faites." and r.appels == 30


def test_garde_fou_tourne_en_rond(g, faux):
    def repondre(msgs, outils):
        if "[Guilde] Arrête-toi" in str(msgs[-1].get("content")):
            assert "tournes en rond" in msgs[-1]["content"]
            return {"role": "assistant", "content": "Je tourne en rond : la recherche « boucle » ne donne rien."}
        return {"role": "assistant", "content": "", "tool_calls": [
            {"id": f"x{len(msgs)}", "type": "function",
             "function": {"name": "chercher_souvenirs", "arguments": "{\"requete\": \"boucle\"}"}}]}
    faux.repondre = repondre
    r = parler(g, "Cherche sans fin", 1)
    assert r.appels == 6 and r.texte.startswith("Je tourne en rond")       # averti à 3, arrêté à 6


def pages(g, monkeypatch, statut):
    """Un agent qui ouvre des adresses toutes différentes ; statut(n) : ce que répond la n-ième (None : l'outil échoue)."""
    n = iter(range(1, 999))
    executer = g.outils.executer

    def lire(nom, a, ctx, valide=False):
        if nom != "web_lire":
            return executer(nom, a, ctx, valide)
        s = statut(next(n))
        return json.dumps({"erreur": "site injoignable"} if s is None else {"contenu": "x", "statut": s, "url": "https://a.example/"})
    monkeypatch.setattr(g.outils, "executer", lire)


def ouvrir_sans_fin(msgs, outils, sites_varies=False):
    if "[Guilde] Arrête-toi" in str(msgs[-1].get("content")):
        return {"role": "assistant", "content": msgs[-1]["content"]}
    url = f"https://a{len(msgs)}.example/" if sites_varies else f"https://a.example/{len(msgs)}"
    return {"role": "assistant", "content": "", "tool_calls": [appel("web_lire", url=url)]}


@pytest.mark.parametrize("statut", [404, None])
def test_pages_introuvables_a_la_suite_il_s_arrete(g, faux, monkeypatch, statut):
    pages(g, monkeypatch, lambda n: statut)
    faux.repondre = ouvrir_sans_fin
    r = parler(g, "Cherche un modèle", 1)
    assert r.appels == 8 and "restent introuvables" in r.texte          # averti à 5, arrêté à 8


def test_une_page_trouvee_remet_le_compte_a_zero(g, faux, monkeypatch):
    # Une bonne page sur cinq, sur des sites variés : une vraie recherche (le budget par site n'entre pas en jeu).
    pages(g, monkeypatch, lambda n: 200 if n % 5 == 0 else 404)
    faux.repondre = lambda msgs, outils: ({"role": "assistant", "content": "Trouvé."} if sum(m["role"] == "tool" for m in msgs) == 20
                                          else ouvrir_sans_fin(msgs, outils, sites_varies=True))
    r = parler(g, "Cherche un modèle", 1)
    assert r.texte == "Trouvé." and r.appels == 20 and "introuvables" not in str(g.base.messages("majordome", "prive:majordome"))


def test_averti_il_change_de_piste_et_finit(g, faux):
    def repondre(msgs, outils):
        if "Laisse cette piste" in str(msgs[-1].get("content")):
            return {"role": "assistant", "content": "Fini autrement."}
        return {"role": "assistant", "content": "", "tool_calls": [appel("chercher_souvenirs", requete="boucle")]}
    faux.repondre = repondre
    assert parler(g, "Cherche", 1).texte == "Fini autrement."


def test_relancer_les_tests_apres_correction_n_est_pas_tourner_en_rond(g, faux, monkeypatch):
    n = iter(range(99))
    executer = g.outils.executer
    monkeypatch.setattr(g.outils, "executer", lambda nom, a, ctx, valide=False: (
        json.dumps({"sortie": f"{next(n)} tests passés"}) if nom == "annuaire" else executer(nom, a, ctx, valide)))
    faux.repondre = lambda msgs, outils: (
        {"role": "assistant", "content": "Fini."} if sum(m["role"] == "tool" for m in msgs) == 8 else
        {"role": "assistant", "content": "", "tool_calls": [appel("annuaire", besoin="tests")]})
    r = parler(g, "Corrige", 1)
    assert r.texte == "Fini." and r.appels == 8 and "même appel" not in str(g.base.messages("majordome", "prive:majordome"))


def test_garde_fou_plafond_de_securite_et_conversation_pleine(g, faux):
    def repondre(msgs, outils):
        if "[Guilde] Arrête-toi" in str(msgs[-1].get("content")):
            return {"role": "assistant", "content": msgs[-1]["content"]}
        return {"role": "assistant", "content": "", "tool_calls": [
            {"id": f"x{len(msgs)}", "type": "function",
             "function": {"name": "chercher_souvenirs", "arguments": json.dumps({"requete": f"x{len(msgs)}"})}}]}
    faux.repondre = repondre
    g.cfg.max_appels_outils = 12
    r = parler(g, "Cherche sans fin", 1)
    assert r.appels == 12 and "plafond de sécurité" in r.texte
    g.cfg.max_appels_outils = 150
    g.cfg.plafond_tokens = 1          # elle déborde quoi qu'on fasse : il s'arrête et dit où il en est
    r = parler(g, "Encore", 2)
    assert r.appels <= 2 and "conversation est pleine" in r.texte


def test_conversation_pleine_en_plein_travail_il_continue(g, faux, monkeypatch):
    """Un gros dépôt remplit la conversation avant la fin : l'agent note ce qu'il a compris, elle est résumée, et le
    travail va au bout dans le même tour, sans que l'utilisateur écrive « continue »."""
    longueur = 3000
    executer = g.outils.executer
    monkeypatch.setattr(g.outils, "executer", lambda nom, a, ctx, valide=False: (
        json.dumps({"contenu": "x" * longueur}) if nom == "annuaire" else executer(nom, a, ctx, valide)))
    lus = []

    def repondre(msgs, outils):
        if "[Guilde] Compactage" in str(msgs[-1].get("content")):
            return {"role": "assistant", "content": "", "tool_calls": [appel("ecrire_compactage", resume="A lu la moitié des fichiers.")]}
        if "reprends à l'étape suivante" in str(msgs[-1].get("content")):
            assert "A lu la moitié" in msgs[1]["content"] and msgs[-2]["role"] == "tool"    # ses notes, et la fin intacte
        if len(lus) == 40:
            return {"role": "assistant", "content": "Fini : 40 fichiers lus."}
        lus.append(sum(len(str(m)) for m in msgs))
        assert "Lis les 40 fichiers" in str(msgs)                                  # la demande n'est jamais perdue
        return {"role": "assistant", "content": "", "tool_calls": [appel("annuaire", besoin=f"f{len(lus)}")]}
    faux.repondre = repondre
    faux.tokens_par_requete = None
    monkeypatch.setattr(g.moteur, "tokens", lambda a, f: sum(map(len, g.base.messages(a, f))) // 3)
    g.cfg.plafond_tokens = 6000
    r = parler(g, "Lis les 40 fichiers", 1)
    assert r.texte == "Fini : 40 fichiers lus." and r.appels == 40
    raisons = {e["raison"] for e in g.base.tous("SELECT raison FROM epoques")}
    assert "en plein travail" in raisons and "allègement" not in raisons and max(lus) < 6000 * 3 + 12000


def test_outil_inconnu_ou_arguments_casses(g, faux):
    reponses = iter([
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "a1", "type": "function", "function": {"name": "effacer_disque", "arguments": "{}"}}]},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "a2", "type": "function", "function": {"name": "noter_souvenir", "arguments": "{pas du json"}}]},
        {"role": "assistant", "content": "Désolé."}])
    faux.repondre = lambda msgs, outils: next(reponses)
    parler(g, "Fais n'importe quoi", 1)
    final = faux.requetes[-1]
    resultats = [json.loads(m["content"]) for m in final if m["role"] == "tool"]
    assert len(resultats) == 1 and "outil inconnu" in resultats[0]["erreur"]
    assert "{pas du json" not in json.dumps(final)                 # l'appel cassé n'est jamais gardé
    assert "coupée ou mal formée (noter_souvenir)" in final[-1]["content"]


def test_reponse_avec_du_chinois_reecrite(g, faux):
    def repondre(msgs, outils):
        if "caractères chinois" in str(msgs[-1].get("content")):
            return {"role": "assistant", "content": "La pièce est prête, selon les cotes demandées."}
        return {"role": "assistant", "content": "La pièce est prête, 根据 les cotes demandées."}
    faux.repondre = repondre
    assert parler(g, "Où en est la pièce ?", 1).texte == "La pièce est prête, selon les cotes demandées."
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "Toujours 根据 ici."}
    assert parler(g, "Et ensuite ?", 2).texte == "Toujours  ici."     # réécrite une fois, le reste est retiré


def test_action_annoncee_mais_pas_faite(g, faux):
    """« Je l'ai confié à X (T-1) » sans appel d'outil : l'agent est repris, le fait pour de vrai, et redonne sa réponse."""
    from conftest import appel
    from guilde.fiches import installer_modele
    installer_modele(g.cfg.donnees, "relecteur")

    def repondre(msgs, outils):
        m = msgs[-1]
        if m["role"] == "tool":
            return {"role": "assistant", "content": "Confié à Relecteur (T-1). Voici la réponse au client."}
        if "[Guilde] Tu écris" in str(m.get("content")):
            return {"role": "assistant", "content": "", "tool_calls": [appel("deleguer", agent="relecteur", titre="Bug", demande="Corrige")]}
        return {"role": "assistant", "content": "Je l'ai confié à Relecteur (T-1)."}
    faux.repondre = repondre
    assert parler(g, "Occupe-t'en", 1).texte == "Confié à Relecteur (T-1). Voici la réponse au client."
    assert g.equipe.tache(1)["responsable"] == "relecteur"
    # Il insiste : une seule reprise, et l'utilisateur est prévenu.
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "J'ai ouvert la PR."}
    assert parler(g, "Et la PR ?", 2).texte == "J'ai ouvert la PR."
    assert "rien ne montre" in g.base.un("SELECT texte FROM journal ORDER BY id DESC")["texte"]


def test_annonces_vraies_ou_au_futur_laissees():
    from guilde.agent import fausse_annonce
    fait = [{"role": "assistant", "tool_calls": [{"id": "a", "function": {"name": "projet_pr"}}]},
            {"role": "tool", "tool_call_id": "a", "content": '{"ok":true}'}]
    assert fausse_annonce("J'ai ouvert la PR.", fait, bool) is None
    fait[1]["content"] = '{"erreur":"non"}'
    assert fausse_annonce("J'ai ouvert la PR.", fait, bool) == ("ouvert une PR", "projet_pr")
    for t in ("Je vais le confier à Web.", "Tu veux que je le confie à Web ?", "Web a confié ça à Voix.", "Je peux ouvrir une PR.",
              "T-3 est finie.", "J'ai lu la PR n° 278.", "Je l'ai confié à Web (T-3)."):
        assert fausse_annonce(t, [], lambda n: n == 3) is None, t
    assert fausse_annonce("C'est un bug, je l'ai confié à Web Tablea.", [], lambda n: True)
