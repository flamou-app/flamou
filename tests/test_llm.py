"""Client du modèle local face à un faux llama-server : streaming, outils, erreurs, annulation, réchauffage."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from guilde.llm import Annulation, Annule, ClientLLM, ErreurModele, ServeurIndisponible


class FauxServeur:
    def __init__(self):
        self.corps: list[dict] = []
        self.en_ligne = True
        self.dort = False
        self.lent = False
        self.sans_outils = False      # gabarit sans outils (Gemma 3…)
        self.fichier = "/modeles/Qwen4-35B-A3B-UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf"
        self.reponse_json = '{"ok": true}'
        self.coupe_vue = threading.Event()
        serveur = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if self.path == "/props":
                    return self._json(200, {"is_sleeping": serveur.dort, "total_slots": 4, "model_path": serveur.fichier,
                                            "chat_template_caps": {"supports_tools": not serveur.sans_outils}})
                if serveur.en_ligne:
                    self._json(200, {"status": "ok"})
                else:
                    self._json(503, {"error": "loading"})

            def do_POST(self):
                corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                serveur.corps.append({"chemin": self.path, **corps})
                if self.path == "/tokenize":
                    return self._json(200, {"tokens": list(range(len(corps["content"]) // 4))})
                if self.path == "/apply-template":
                    return self._json(200, {"prompt": "x" * 400 + "<|im_start|>assistant\n<think></think>"})
                if self.path == "/completion":
                    n = len(corps["prompt"])
                    return self._json(200, {"timings": {"prompt_n": 40, "cache_n": n - 40, "prompt_ms": 10.0}})
                if corps.get("tools") and corps.get("response_format"):
                    return self._json(400, {"error": "Cannot use response_format with tools"})
                if not corps.get("stream"):
                    return self._json(200, {"choices": [{"message": {"role": "assistant", "content": serveur.reponse_json},
                                                         "finish_reason": "stop"}], "timings": {"prompt_n": 5}})
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()

                def envoyer(d):
                    self.wfile.write(f"data: {json.dumps(d)}\n\n".encode())
                    self.wfile.flush()
                try:
                    if serveur.lent:
                        for i in range(100):
                            envoyer({"choices": [{"index": 0, "delta": {"content": f"mot{i} "}}]})
                            time.sleep(0.05)
                    envoyer({"choices": [{"index": 0, "delta": {"role": "assistant", "content": None}}]})
                    if corps.get("tools"):
                        envoyer({"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "abc", "type": "function",
                                 "function": {"name": "noter_souvenir", "arguments": "{\"texte\":"}}]}}]})
                        envoyer({"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0,
                                 "function": {"arguments": "\"PETG\"}"}}]}}]})
                        fin = "tool_calls"
                    else:
                        for mot in ("Bonjour", ", ", "Camille."):
                            envoyer({"choices": [{"index": 0, "delta": {"content": mot}}]})
                        fin = "stop"
                    envoyer({"choices": [{"index": 0, "delta": {}, "finish_reason": fin}],
                             "timings": {"prompt_n": 12, "cache_n": 3000, "predicted_n": 7, "predicted_ms": 330.0}})
                    self.wfile.write(b"data: [DONE]\n\n")
                except ConnectionError:
                    serveur.coupe_vue.set()

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def fermer(self):
        self.httpd.shutdown()


@pytest.fixture
def serveur():
    s = FauxServeur()
    yield s
    s.fermer()


@pytest.fixture
def client(serveur):
    c = ClientLLM(serveur.url)
    yield c
    c.fermer()


def test_reglage_courant_envoye_explicitement(client, serveur):
    morceaux = []
    rep = client.discuter([{"role": "user", "content": "Salut"}], sur_texte=morceaux.append)
    assert rep.message == {"role": "assistant", "content": "Bonjour, Camille."}
    assert "".join(morceaux) == "Bonjour, Camille." and rep.timings["cache_n"] == 3000
    c = serveur.corps[-1]
    assert c["chat_template_kwargs"] == {"enable_thinking": False}
    assert (c["temperature"], c["top_p"], c["top_k"], c["min_p"], c["presence_penalty"]) == (0.7, 0.8, 20, 0.0, 1.5)
    assert "tool_choice" not in c and c["cache_prompt"] is True and c["max_tokens"] == 2000


def test_reglage_planification(client, serveur):
    client.discuter([{"role": "user", "content": "Planifie"}], reglage="planification")
    c = serveur.corps[-1]
    assert c["chat_template_kwargs"] == {"reasoning_effort": "high"}
    assert "enable_thinking" not in c["chat_template_kwargs"]
    assert (c["temperature"], c["presence_penalty"], c["max_tokens"]) == (1.0, 0.0, 4000)


def test_appel_d_outil_reconstruit_depuis_le_streaming(client):
    rep = client.discuter([{"role": "user", "content": "Retiens"}], outils=[{"type": "function"}])
    assert rep.finish_reason == "tool_calls"
    assert rep.tool_calls == [{"id": "abc", "type": "function",
                               "function": {"name": "noter_souvenir", "arguments": "{\"texte\":\"PETG\"}"}}]


def test_combinaisons_interdites(client):
    with pytest.raises(ValueError):
        client.discuter([], reglage="reflexion-off")
    with pytest.raises(ValueError):
        client._corps([], [{"type": "function"}], "courant", None, schema={"type": "object"})


def test_serveur_indisponible(serveur):
    serveur.en_ligne = False
    c = ClientLLM(serveur.url)
    assert c.sante() is False
    morte = ClientLLM("http://127.0.0.1:9")
    assert morte.sante() is False
    with pytest.raises(ServeurIndisponible):
        morte.discuter([{"role": "user", "content": "x"}])


def test_sortie_json(client):
    data, rep = client.json([{"role": "user", "content": "x"}], {"type": "object"})
    assert data == {"ok": True}


def test_annulation_coupe_la_connexion(client, serveur):
    serveur.lent = True
    a = Annulation()
    threading.Timer(0.3, a.lever).start()
    debut = time.monotonic()
    with pytest.raises(Annule):
        client.discuter([{"role": "user", "content": "Raconte"}], annulation=a)
    assert time.monotonic() - debut < 2.0
    assert serveur.coupe_vue.wait(3)          # le serveur voit bien la coupure (il arrête de générer)


def test_rechauffage_par_tranches_qui_se_prolongent(client, serveur):
    bilan = client.rechauffer([{"role": "user", "content": "x"}], None, "courant", tranche=40)
    prompts = [c["prompt"] for c in serveur.corps if c["chemin"] == "/completion"]
    assert [len(p) for p in prompts] == [40, 80, 100]                  # 400 caractères / 4 = 100 jetons
    assert all(p[: len(q)] == q for q, p in zip(prompts, prompts[1:]))  # chaque tranche prolonge la précédente
    assert all(c["n_predict"] == 0 for c in serveur.corps if c["chemin"] == "/completion")
    assert bilan["complet"] and bilan["jetons"] == 100


def test_rechauffage_s_arrete_entre_deux_tranches(client, serveur):
    a = Annulation()
    a.lever()
    with pytest.raises(Annule):
        client.rechauffer([{"role": "user", "content": "x"}], None, "courant", tranche=40, annulation=a)


def test_erreur_serveur(client, serveur):
    with pytest.raises(ErreurModele):
        client._post("/v1/chat/completions", {"tools": [1], "response_format": {"type": "json_object"}, "stream": False})


def test_slot_attitre_transmis(client, serveur):
    client.discuter([{"role": "user", "content": "x"}], slot=2)
    client.rechauffer([{"role": "user", "content": "x"}], None, "courant", tranche=400, slot=2)
    assert [c.get("id_slot") for c in serveur.corps if c["chemin"] in ("/v1/chat/completions", "/completion")] == [2, 2]


def test_appels_annexes_sur_la_derniere_place(client, serveur):
    """Sans place attitrée (images, consolidation, Forgeron…) : la dernière place, jamais celle d'un agent."""
    client.discuter([{"role": "user", "content": "x"}])
    client.json([{"role": "user", "content": "x"}], {"type": "object"})
    assert [c.get("id_slot") for c in serveur.corps if c["chemin"] == "/v1/chat/completions"] == [3, 3]


def test_sommeil_lu_dans_props(client, serveur):
    assert client.endormi() is False and client.nb_slots() == 4
    serveur.dort = True
    assert client.endormi() is True
    assert all(c["chemin"] != "/slots" for c in serveur.corps)     # /slots réveillerait le modèle


def test_modele_sans_outils_conversation_retranscrite(client, serveur):
    """Gemma 3 et les autres gabarits sans outils : même fiche, même mémoire, même historique, retranscrits en un
    message ; la réponse structurée redevient un appel d'outil que Guilde exécute."""
    serveur.sans_outils = True
    serveur.reponse_json = json.dumps({"texte": "Je note.", "appels": [{"outil": "noter_souvenir", "arguments": {"texte": "PETG"}}]})
    outils = [{"type": "function", "function": {"name": "noter_souvenir", "parameters": {"type": "object"}}}]
    historique = [{"role": "system", "content": "Tu es Majordome. L'utilisateur imprime en PETG."},
                  {"role": "user", "content": "[Guilde] Reprise du contexte."}, {"role": "user", "content": "Retiens ça."},
                  {"role": "assistant", "content": "", "tool_calls": [{"id": "a1", "type": "function",
                   "function": {"name": "chercher_souvenirs", "arguments": "{}"}}]},
                  {"role": "tool", "tool_call_id": "a1", "content": "[]"}]
    vu = []
    r = client.discuter(historique, outils, sur_texte=vu.append)
    corps = serveur.corps[-1]
    assert [m["role"] for m in corps["messages"]] == ["system", "user"] and "tools" not in corps
    assert corps["response_format"]["type"] == "json_schema" and "chat_template_kwargs" not in corps
    assert "Tu es Majordome" in corps["messages"][0]["content"] and "noter_souvenir" in corps["messages"][0]["content"]
    assert '<resultat id="a1">' in corps["messages"][1]["content"]
    assert r.message["content"] == "Je note." and r.tool_calls[0]["function"]["name"] == "noter_souvenir" and vu == ["Je note."]
    assert client.rechauffer(historique, outils, "courant", 512)["jetons"] == 0


def test_rechauffage_repart_de_ce_que_la_place_contient(client, serveur):
    """Une place reprise de la réserve (socle ou conversation) : aucune tranche plus courte que ce qu'elle contient,
    sinon ce modèle en partie récurrent relirait tout."""
    client.rechauffer([{"role": "user", "content": "x"}], None, "courant", tranche=40, deja=50)
    prompts = [len(c["prompt"]) for c in serveur.corps if c["chemin"] == "/completion"]
    assert prompts == [90, 100]
    serveur.corps.clear()
    bilan = client.rechauffer([{"role": "user", "content": "x"}], None, "courant", tranche=40, deja=100)
    assert bilan["complet"] and not [c for c in serveur.corps if c["chemin"] == "/completion"]
