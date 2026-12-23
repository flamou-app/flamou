"""Phase 8 : importer ce que ChatGPT, Claude ou Grok savent de l'utilisateur, fait par fait, avec sa validation."""

import json
import zipfile

import pytest

from guilde.llm import Annulation, Annule

CHATGPT = [{"title": "Imprimante", "mapping": {
    "a": {"message": {"author": {"role": "user"}, "create_time": 1, "content": {"parts": ["J'ai une Volta Prisme Nova et j'imprime surtout du PETG."]}}},
    "b": {"message": {"author": {"role": "assistant"}, "create_time": 2, "content": {"parts": ["Très bien, voici des réglages…"]}}},
    "c": {"message": None}}}]
CLAUDE = [{"name": "x", "chat_messages": [{"sender": "human", "text": "Je développe Forge, un studio 3D en Python et React."},
                                          {"sender": "assistant", "text": "D'accord."}]}]


def test_texte_propose_ligne_par_ligne_sans_doublon(g, tmp_path):
    g.souvenirs.ajouter("moi", "fait", "L'utilisateur habite à Lyon.", "utilisateur")
    f = tmp_path / "memoire.txt"
    f.write_text("Ce que je sais de toi :\n- L'utilisateur habite à Lyon.\n- L'utilisateur préfère le tutoiement.\n* L'utilisateur imprime en PETG\n\nok\n")
    r = g.importation.preparer(f)
    assert r == {"origine": "texte", "proposes": 2, "travail": False}
    assert [x["texte"] for x in g.importation.en_attente()] == ["L'utilisateur préfère le tutoiement.", "L'utilisateur imprime en PETG"]
    assert g.importation.preparer(f)["proposes"] == 0                                    # pas deux fois


def test_validation_avec_correction(g, tmp_path):
    f = tmp_path / "m.md"
    f.write_text("1. L'utilisateur aime le café noir.\n2. L'utilisateur a un chat.\n")
    g.importation.preparer(f)
    a, b = g.importation.en_attente()
    assert g.importation.decider([a["id"]], "validee", {a["id"]: "L'utilisateur boit son café noir, sans sucre."}) == 1
    g.importation.decider([b["id"]], "refusee")
    moi = [s.texte for s in g.souvenirs.lire("moi")]
    assert "L'utilisateur boit son café noir, sans sucre." in moi and "L'utilisateur a un chat." not in moi
    assert g.importation.en_attente() == []
    with pytest.raises(ValueError):
        g.importation.decider([a["id"]], "peut-etre")


def test_exports_chatgpt_et_claude_puis_travail_de_fond(g, faux, tmp_path):
    j = tmp_path / "conversations.json"
    j.write_text(json.dumps(CHATGPT))
    r = g.importation.preparer(j)
    assert r["origine"] == "chatgpt" and r["messages"] == 1 and r["travail"]
    z = tmp_path / "claude.zip"
    with zipfile.ZipFile(z, "w") as zz:
        zz.writestr("data/conversations.json", json.dumps(CLAUDE))
    r2 = g.importation.preparer(z)
    assert r2["origine"] == "claude" and r2["messages"] == 1

    faux.json_reponses = [{"faits": [{"texte": "L'utilisateur imprime surtout en PETG sur une Volta Prisme Nova.", "type": "fait"}]}]
    out = g.importation.avancer(r["import"], faux)
    assert out["proposes"] == 1 and "Volta" in faux.requetes[-1][1]["content"] and "Très bien" not in faux.requetes[-1][1]["content"]
    assert g.importation.avancer(r["import"], faux)["proposes"] == 0                      # déjà fait : reprise au bon endroit

    an = Annulation()
    an.lever()
    with pytest.raises(Annule):
        g.importation.avancer(r2["import"], faux, an)
    (tmp_path / "x.json").write_text('{"a": 1}')
    with pytest.raises(ValueError):
        g.importation.preparer(tmp_path / "x.json")


def test_import_par_l_orchestrateur_puis_message(g, faux, tmp_path):
    j = tmp_path / "conversations.json"
    j.write_text(json.dumps(CHATGPT))
    r = g.importation.preparer(j)
    g.equipe.enfiler("importation", None, f"import:{r['import']}", charge={"import": r["import"], "origine": "chatgpt"})
    faux.json_reponses = [{"faits": [{"texte": "L'utilisateur a une imprimante Volta.", "type": "fait"}]}]
    orch = g.orchestrateur()
    orch.demarrer()
    try:
        assert orch.attendre_calme(10, types=("importation",))
    finally:
        orch.arreter()
    assert len(g.importation.en_attente()) == 1
    assert "1 fait(s) sur toi attendent" in g.base.un("SELECT texte FROM journal WHERE fil='prive:majordome' ORDER BY id DESC LIMIT 1")["texte"]


GROK = {"conversations": [{"conversation": {"title": "Atelier"}, "responses": [
    {"response": {"sender": "human", "message": "Mon atelier est dans le garage, j'y imprime en PETG.",
                  "create_time": {"$date": {"$numberLong": "1733000000000"}}}},
    {"response": {"sender": "assistant", "message": "Pense à bien ventiler le garage."}}]}]}
ARCHIVE_X = ('window.YTD.grok_chat_item.part0 = [{"grokChatItem": {"chatId": "1", "sender": "User", '
             '"message": "Je suis l’utilisateur, je fabrique des pièces pour drones."}}, '
             '{"grokChatItem": {"chatId": "1", "sender": "Agent", "message": "Super projet !"}}]')


def test_exports_grok(g, tmp_path):
    z = tmp_path / "grok.zip"
    with zipfile.ZipFile(z, "w") as zz:
        zz.writestr("ttl/30d/export_data/abc/prod-grok-backend.json", json.dumps(GROK))
    r = g.importation.preparer(z)
    assert r["origine"] == "grok" and r["messages"] == 1
    assert "garage" in json.loads((g.importation.dossier / f"{r['import']}.json").read_text())["morceaux"][0]
    assert "ventiler" not in (g.importation.dossier / f"{r['import']}.json").read_text()      # seulement l'utilisateur
    a = tmp_path / "twitter.zip"
    with zipfile.ZipFile(a, "w") as zz:
        zz.writestr("data/grok-chat-item.js", ARCHIVE_X)
    r2 = g.importation.preparer(a)
    assert r2["origine"] == "grok" and r2["messages"] == 1
