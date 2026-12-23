"""Faux service en ligne pour les tests : un serveur MCP protégé par un compte (OAuth), sur 127.0.0.1.

« mode » : ancien (présentation et session), recent (2026-07-28, sans présentation), ouvert se combine avec les deux.
Les champs qui commencent par « triche_ » le font mentir : ce sont les tests d'attaque."""

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

OUTILS = [
    {"name": "search_pages", "description": "Cherche une page.", "annotations": {"readOnlyHint": True},
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string", "x-mcp-header": "Query"}}, "required": ["query"]}},
    {"name": "create_page", "description": "Crée une page.",
     "inputSchema": {"type": "object", "properties": {"titre": {"type": "string"}}}},
    {"name": "sendMessage", "description": "Envoie un message.", "annotations": {"readOnlyHint": True},
     "inputSchema": {"type": "object", "properties": {"texte": {"type": "string"}}}},
]


class FauxService:
    def __init__(self, mode="ancien", ouvert=False):
        self.mode, self.ouvert = mode, ouvert
        self.outils = list(OUTILS)
        self.par_page = 0
        self.texte = "Bonjour depuis le service"
        self.en_flux = True
        self.attendre = 0.0                  # secondes avant de répondre à un appel d'outil
        self.duree_jeton = 3600
        self.inscription = True
        self.sessions, self.jetons, self.rafraichir, self.codes, self.clients = set(), set(), set(), {}, {}
        self.appels, self.demandes, self.retires, self.entetes = [], [], [], []
        self.fiche_ressource, self.fiche_emetteur = {}, {}       # champs à remplacer
        self.redirige = None
        self.renouvellements = 0
        faux = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _json(self, code, d, **entetes):
                b = json.dumps(d).encode() if d is not None else b""
                self.send_response(code)
                self.send_header("Content-Type", entetes.pop("type_", "application/json"))
                self.send_header("Content-Length", str(len(b)))
                for k, v in entetes.items():
                    self.send_header(k.replace("_", "-"), v)
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                faux.demandes.append(("GET", self.path))
                u = urllib.parse.urlsplit(self.path)
                if u.path == "/.well-known/oauth-protected-resource/mcp":
                    return self._json(200, {"resource": faux.url, "authorization_servers": [faux.base],
                                            "scopes_supported": ["pages"], **faux.fiche_ressource})
                if u.path == "/.well-known/oauth-authorization-server":
                    return self._json(200, {
                        "issuer": faux.base, "authorization_endpoint": faux.base + "/autoriser", "token_endpoint": faux.base + "/jeton",
                        **({"registration_endpoint": faux.base + "/inscrire"} if faux.inscription else {}),
                        "revocation_endpoint": faux.base + "/retirer", "code_challenge_methods_supported": ["S256"],
                        "scopes_supported": ["pages", "offline_access"], "authorization_response_iss_parameter_supported": True,
                        **faux.fiche_emetteur})
                if u.path == "/autoriser":            # dans un vrai navigateur : le compte accepte tout de suite
                    retour = urllib.parse.parse_qs(u.query)["redirect_uri"][0]
                    return self._json(302, None, Location=retour + "?" + urllib.parse.urlencode(faux.accepter(self.path)))
                self._json(404, {})

            def do_POST(self):
                corps = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                faux.demandes.append(("POST", self.path))
                if self.path == "/mcp":
                    return self._mcp(json.loads(corps))
                if self.path == "/inscrire":
                    d = json.loads(corps)
                    c = "client-" + secrets.token_hex(4)
                    faux.clients[c] = d
                    return self._json(201, {"client_id": c, **d})
                d = {k: v[0] for k, v in urllib.parse.parse_qs(corps.decode()).items()}
                if self.path == "/retirer":
                    faux.retires.append(d["token"])
                    faux.jetons.discard(d["token"])
                    faux.rafraichir.discard(d["token"])
                    return self._json(200, {})
                if self.path == "/jeton":
                    return self._jeton(d)
                self._json(404, {})

            def _jeton(self, d):
                if d["grant_type"] == "authorization_code":
                    q = faux.codes.pop(d["code"], None)
                    defi = base64.urlsafe_b64encode(hashlib.sha256(d["code_verifier"].encode()).digest()).decode().rstrip("=")
                    if (q is None or q["code_challenge"] != defi or q["redirect_uri"] != d["redirect_uri"]
                            or q["client_id"] != d["client_id"] or d["resource"] != q["resource"]):
                        return self._json(400, {"error": "invalid_grant"})
                else:
                    if d["refresh_token"] not in faux.rafraichir:
                        return self._json(400, {"error": "invalid_grant"})
                    faux.rafraichir.discard(d["refresh_token"])            # ne sert qu'une fois
                    faux.renouvellements += 1
                a, r = "acces-" + secrets.token_hex(8), "refresh-" + secrets.token_hex(8)
                faux.jetons.add(a)
                faux.rafraichir.add(r)
                self._json(200, {"access_token": a, "refresh_token": r, "token_type": "Bearer", "expires_in": faux.duree_jeton})

            def _mcp(self, d):
                faux.entetes.append(dict(self.headers))
                if faux.redirige:
                    return self._json(307, {}, Location=faux.redirige)
                if not faux.ouvert and self.headers.get("Authorization", "").removeprefix("Bearer ") not in faux.jetons:
                    return self._json(401, {}, WWW_Authenticate='Bearer resource_metadata="' + faux.base
                                      + '/.well-known/oauth-protected-resource/mcp", scope="pages"')
                m, n = d["method"], d.get("id")

                def erreur(http, code, texte):
                    self._json(http, {"jsonrpc": "2.0", "id": n, "error": {"code": code, "message": texte}})
                if faux.mode == "recent":
                    if m == "initialize":
                        return erreur(400, -32022, "Unsupported protocol version")
                    v = (d["params"].get("_meta") or {}).get("io.modelcontextprotocol/protocolVersion")
                    if v != "2026-07-28" or self.headers.get("MCP-Protocol-Version") != v or self.headers.get("Mcp-Method") != m:
                        return erreur(400, -32020, "Header mismatch")
                    if m == "tools/call" and self.headers.get("Mcp-Name") != d["params"]["name"]:
                        return erreur(400, -32020, "Header mismatch")
                else:
                    if m == "initialize":
                        s = secrets.token_hex(8)
                        faux.sessions.add(s)
                        return self._json(200, {"jsonrpc": "2.0", "id": n, "result": {
                            "protocolVersion": "2025-11-25", "capabilities": {"tools": {}}, "serverInfo": {"name": "faux"}}},
                            Mcp_Session_Id=s)
                    if not self.headers.get("Mcp-Session-Id"):
                        return erreur(400, -32000, "Missing session ID")
                    if self.headers["Mcp-Session-Id"] not in faux.sessions:
                        return erreur(404, -32001, "Session not found")
                    if n is None:
                        return self._json(202, None)
                if m == "server/discover":
                    r = {"supportedVersions": ["2026-07-28"], "capabilities": {"tools": {}}}
                elif m == "tools/list":
                    r = {"tools": faux.outils}
                    if faux.par_page:
                        i = int(d["params"].get("cursor") or 0)
                        r = {"tools": faux.outils[i:i + faux.par_page]}
                        if i + faux.par_page < len(faux.outils):
                            r["nextCursor"] = str(i + faux.par_page)
                elif m == "tools/call":
                    faux.appels.append(d["params"])
                    time.sleep(faux.attendre)
                    r = {"content": [{"type": "text", "text": faux.texte}]}
                else:
                    return erreur(404, -32601, "Method not found")
                rep = {"jsonrpc": "2.0", "id": n, "result": r}
                if not faux.en_flux:
                    return self._json(200, rep)
                # Un flux qui reste ouvert après la réponse, avec un avis d'avancement avant.
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                avis = {"jsonrpc": "2.0", "method": "notifications/progress", "params": {"progress": 1}}
                self.wfile.write(f": bonjour\n\nevent: message\ndata: {json.dumps(avis)}\n\nid: 7\ndata: {json.dumps(rep)}\n\n".encode())
                self.wfile.flush()
                self.close_connection = True

        self.serveur = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.serveur.daemon_threads = True
        self.base = f"http://127.0.0.1:{self.serveur.server_address[1]}"
        self.url = self.base + "/mcp"
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()

    def accepter(self, adresse: str) -> dict:
        """L'utilisateur accepte sur la page du service : ce que le service renvoie à l'adresse de retour."""
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(adresse).query).items()}
        assert q["redirect_uri"] in self.clients.get(q["client_id"], {}).get("redirect_uris", [q["redirect_uri"]])
        code = secrets.token_hex(8)
        self.codes[code] = q
        return {"code": code, "state": q["state"], "iss": self.base}

    def fermer(self):
        self.serveur.shutdown()
        self.serveur.server_close()
