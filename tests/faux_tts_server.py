"""Un faux tts-server (omnivoice.cpp) pour les tests : /health, et /v1/audio/speech qui rend 0,2 s de silence en WAV.
Chaque phrase reçue est écrite à la suite dans « <fichier du modèle>.requetes »."""
import http.server
import io
import json
import sys
import wave

args = sys.argv[1:]
option = lambda nom: args[args.index(nom) + 1]
requetes = option("--model") + ".requetes"


def silence() -> bytes:
    sortie = io.BytesIO()
    with wave.open(sortie, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(b"\0\0" * 4800)
    return sortie.getvalue()


class Gestion(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _envoyer(self, code, corps, type_="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_GET(self):
        self._envoyer(200 if self.path == "/health" else 404, b'{"status":"ok"}')

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        with open(requetes, "a", encoding="utf-8") as f:
            f.write(json.dumps({"input": corps.get("input"), "language": corps.get("language"), "lang": option("--lang"),
                                "format": corps.get("response_format"), "codec": option("--codec")}) + "\n")
        self._envoyer(200, silence(), "audio/wav")


http.server.ThreadingHTTPServer((option("--host"), int(option("--port"))), Gestion).serve_forever()
