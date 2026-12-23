"""Un faux whisper-server / llama-server (embeddings) pour les tests : /health, /inference (dictée) et /v1/embeddings.
Chaque demande reçue est écrite à la suite dans « <fichier du modèle>.requetes »."""
import http.server
import json
import re
import sys

args = sys.argv[1:]
option = lambda nom: args[args.index(nom) + 1]
requetes = option("-m") + ".requetes"


class Gestion(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _envoyer(self, code, corps):
        corps = json.dumps(corps).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_GET(self):
        self._envoyer(200 if self.path == "/health" else 404, {"status": "ok"})

    def do_POST(self):
        corps = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/inference":
            champs = dict(re.findall(rb'name="(\w+)"\r\n\r\n([^\r]*)\r\n', corps))
            champs = {k.decode(): v.decode() for k, v in champs.items()}
            champs["octets"] = len(corps)
            self._ecrire(champs)
            self._envoyer(200, {"text": " Bonjour\n le monde\n"})
        elif self.path == "/v1/embeddings":
            d = json.loads(corps)
            self._ecrire({"model": d["model"], "input": d["input"], "pooling": option("--pooling"), "device": option("--device")})
            self._envoyer(200, {"data": [{"index": i, "embedding": [float(len(t)), 1.0]} for i, t in reversed(list(enumerate(d["input"])))]})
        else:
            self._envoyer(404, {})

    def _ecrire(self, d):
        with open(requetes, "a", encoding="utf-8") as f:
            f.write(json.dumps(d) + "\n")


http.server.ThreadingHTTPServer((option("--host"), int(option("--port"))), Gestion).serve_forever()
