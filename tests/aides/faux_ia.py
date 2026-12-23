"""De faux serveurs d'IA, pour essayer sans modèle ni carte graphique.

    python faux_ia.py ollama|lmstudio|openai|fournisseur|hf [port]        # sert jusqu'à Ctrl+C
    faux-llama-server -m fichier … --port N                               # voir ecrire_llama()

Le faux llama-server se lance comme le vrai (mêmes options) ; le contenu du fichier « modèle » décide de ce qu'il fait :
LENT (attend avant de répondre), MEMOIRE (tombe, faute de mémoire), TOMBE (répond, puis s'arrête).
"""

import hashlib
import json
import os
import re
import stat
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def reponse(messages: list, outils) -> dict:
    """« note : … » appelle un outil, puis confirme ; sinon une phrase."""
    dernier = messages[-1]
    texte = dernier.get("content") or ""
    texte = texte if isinstance(texte, str) else json.dumps(texte)
    if dernier["role"] == "user" and outils and "note :" in texte:
        return {"appel": ("noter_souvenir", {"texte": texte.rsplit("note :", 1)[1].strip()[:80], "type": "fait", "portee": "moi"})}
    if dernier["role"] == "tool":
        return {"texte": "C'est noté."}
    return {"texte": "Bonjour, je suis bien là. Que veux-tu faire ?"}


class Base(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def json(self, d, code=200):
        b = json.dumps(d).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def lire(self) -> dict:
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        self.server.recus.append((self.path, d))
        return d

    def flux(self, lignes):
        self.send_response(200)
        self.end_headers()
        for x in lignes:
            self.wfile.write(x.encode())
            self.wfile.flush()

    def openai(self, d):
        r = reponse(d["messages"], d.get("tools"))
        usage = {"prompt_tokens": 1000, "completion_tokens": 100, "prompt_tokens_details": {"cached_tokens": 400}}
        if d.get("response_format"):
            return self.json({"choices": [{"message": {"role": "assistant", "content": '{"fusions": [], "contradictions": []}'},
                                           "finish_reason": "stop"}], "usage": usage})
        if "appel" in r:
            nom, args = r["appel"]
            appel = {"index": 0, "id": "a1", "type": "function", "function": {"name": nom, "arguments": json.dumps(args, ensure_ascii=False)}}
            delta, message, fin = {"tool_calls": [appel]}, {"role": "assistant", "content": None, "tool_calls": [appel]}, "tool_calls"
        else:
            delta, message, fin = {"content": r["texte"]}, {"role": "assistant", "content": r["texte"]}, "stop"
        if not d.get("stream"):
            return self.json({"choices": [{"message": message, "finish_reason": fin}], "usage": usage})
        self.flux([f"data: {json.dumps(x)}\n\n" for x in (
            {"choices": [{"delta": delta}]}, {"choices": [{"delta": {}, "finish_reason": fin}]}, {"choices": [], "usage": usage})]
            + ["data: [DONE]\n\n"])


class Llama(Base):
    def do_GET(self):
        if self.path == "/props":
            return self.json({"default_generation_settings": {"n_ctx": 32768}, "total_slots": 4, "model_path": self.server.fichier,
                              "modalities": {"vision": self.server.vision}, "is_sleeping": False, "chat_template_caps": {"supports_tools": True}})
        if time.time() < self.server.pret_a:
            return self.json({"error": {"message": "Loading model", "code": 503}}, 503)
        self.json({"status": "ok"})

    def do_POST(self):
        d = self.lire()
        if self.path == "/tokenize":
            return self.json({"tokens": list(range(len(d["content"]) // 4))})
        if self.path == "/apply-template":
            return self.json({"prompt": json.dumps(d["messages"]) + "<|im_start|>assistant\n"})
        if self.path == "/completion":
            return self.json({"timings": {"prompt_n": len(d["prompt"]), "cache_n": 0, "prompt_ms": 1.0}})
        self.openai(d)


class Ollama(Base):
    modeles = {"qwen3.5:9b": (["completion", "tools", "thinking", "vision"], 262144), "gemma3:4b": (["completion", "vision"], 131072),
               "nomic-embed-text": (["embedding"], 2048)}

    def do_GET(self):
        self.json({"models": [{"name": n, "model": n, "size": 5_700_000_000} for n in self.modeles]})

    def do_POST(self):
        d = self.lire()
        if self.path == "/api/show":
            cap, ctx = self.modeles[d["model"]]
            return self.json({"capabilities": cap, "model_info": {"general.architecture": "x", "x.context_length": ctx}})
        r = reponse(d["messages"], d.get("tools"))
        if d.get("format"):
            m = {"role": "assistant", "content": '{"fusions": [], "contradictions": []}'}
        elif "appel" in r:
            m = {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": r["appel"][0], "arguments": r["appel"][1]}}]}
        else:
            m = {"role": "assistant", "content": r["texte"]}
        self.flux([json.dumps({"message": m, "done": False}) + "\n",
                   json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop",
                               "prompt_eval_count": 900, "eval_count": 50}) + "\n"])


class LMStudio(Base):
    def do_GET(self):
        if self.path.startswith("/api/v1/models"):
            return self.json({"models": [
                {"type": "llm", "key": "qwen/qwen3.5-9b", "display_name": "Qwen3.5 9B", "size_bytes": 5_700_000_000, "max_context_length": 262144,
                 "loaded_instances": self.server.charges, "capabilities": {"vision": True, "trained_for_tool_use": True}},
                {"type": "embedding", "key": "nomic"}]})
        self.json({"data": [{"id": "qwen/qwen3.5-9b"}]})

    def do_POST(self):
        d = self.lire()
        if self.path == "/api/v1/models/load":
            self.server.charges.append({"id": d["model"], "config": {"context_length": d["context_length"]}})
            return self.json({"status": "loaded", "load_config": {"context_length": d["context_length"]}})
        self.openai(d)


class OpenAI(Base):
    """Une adresse compatible, ou un fournisseur par clé (la clé « fausse » est refusée)."""

    def do_GET(self):
        if (self.headers.get("Authorization") or "").endswith("fausse"):
            return self.json({"error": "clé refusée"}, 401)
        self.json({"data": [{"id": "modele-maison", "max_model_len": 65536}, {"id": "grok-4.7"}, {"id": "grok-imagine-image"}]})

    def do_POST(self):
        self.openai(self.lire())


class HF(Base):
    """Un faux Hugging Face : un petit dépôt, reprise (Range) comprise ; coupe : octets servis avant de couper."""

    protocol_version = "HTTP/1.1"

    def do_GET(self):
        fichiers = self.server.fichiers
        if self.path.startswith("/api/models?"):
            return self.json([{"id": "essai/Qwen3.5-Petit-GGUF", "downloads": 1234}])
        if self.path.startswith("/api/models/"):
            return self.json({"sha": "abc123", "siblings": [
                {"rfilename": n, "size": len(c), "lfs": {"sha256": hashlib.sha256(c).hexdigest()}} for n, c in fichiers.items()]})
        contenu = fichiers[self.path.split(f"/resolve/{self.server.revision}/")[1]]
        debut = int((re.match(r"bytes=(\d+)-", self.headers.get("Range") or "") or [0, 0])[1])
        self.server.recus.append((self.path, debut))
        corps = contenu[debut:]
        self.send_response(206 if debut else 200)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        coupe, self.server.coupe = self.server.coupe, None
        for i in range(0, len(corps[:coupe]), 65536):
            self.wfile.write(corps[:coupe][i:i + 65536])
            time.sleep(self.server.lenteur)
        if coupe:
            self.close_connection = True


GENRES = {"ollama": Ollama, "lmstudio": LMStudio, "openai": OpenAI, "fournisseur": OpenAI, "hf": HF, "llama": Llama}


def servir(genre: str, port: int = 0, **reglages) -> ThreadingHTTPServer:
    s = ThreadingHTTPServer(("127.0.0.1", port), GENRES[genre])
    s.recus, s.charges, s.coupe, s.lenteur, s.pret_a, s.fichier, s.vision = [], [], None, 0.0, 0.0, "", False
    s.fichiers, s.revision = {}, "abc123"
    for k, v in reglages.items():
        setattr(s, k, v)
    s.url = f"http://127.0.0.1:{s.server_address[1]}"
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    return s


def ecrire_llama(dossier: Path) -> Path:
    """Un « llama-server » qui se lance et se comporte comme le vrai."""
    f = dossier / ("llama-server.py" if os.name == "nt" else "llama-server")
    f.write_text(f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {str(Path(__file__).parent)!r})\nimport faux_ia\nfaux_ia.llama(sys.argv)\n")
    f.chmod(f.stat().st_mode | stat.S_IXUSR)
    if os.name == "nt":
        (f := f.with_suffix(".cmd")).write_text(f'@"{sys.executable}" "%~dp0llama-server.py" %*\n', encoding="oem")
    return f


def llama(argv: list[str]) -> None:
    fichier = argv[argv.index("-m") + 1]
    genre = Path(fichier).read_bytes()[4:40]
    print("chargement de", fichier, flush=True)
    if b"MEMOIRE" in genre:
        print("ggml_vulkan: Device memory allocation failed: vk::Device::allocateMemory: ErrorOutOfDeviceMemory", flush=True)
        sys.exit(1)
    servir("llama", int(argv[argv.index("--port") + 1]), fichier=fichier, vision="--mmproj" in argv,
           pret_a=time.time() + (3 if b"LENT" in genre else 0.2))
    if b"TOMBE" in genre:
        time.sleep(1.5)
        sys.exit(1)
    threading.Event().wait()


if __name__ == "__main__":
    reglages = {}
    if sys.argv[1] == "hf":
        reglages = {"lenteur": 0.12, "fichiers": {"Qwen3.5-Petit-Q4_K_M.gguf": b"GGUF" + b"0" * 12_000_000, "mmproj-F16.gguf": b"GGUF" + b"1" * 900_000}}
    s = servir(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0, **reglages)
    print(s.url, flush=True)
    threading.Event().wait()
