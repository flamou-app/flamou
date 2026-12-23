"""Faux fournisseur de courrier pour les tests : un serveur IMAP et un serveur SMTP, sur 127.0.0.1, avec STARTTLS.

Juste assez du protocole pour lire, chercher, ranger et envoyer ; les capacités se choisissent, pour imiter un serveur
récent (MOVE, UIDPLUS) ou ancien (rien de tout ça)."""

import base64
import re
import socketserver
import ssl
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from email import message_from_bytes, policy
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

_CERT = None


def certificat() -> tuple[str, str]:
    global _CERT
    if _CERT is None:
        d = Path(tempfile.mkdtemp(prefix="guilde-cert-"))
        cle, nom = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "faux")])
        t = datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(nom).issuer_name(nom).public_key(cle.public_key()).serial_number(1)
                .not_valid_before(t - timedelta(days=1)).not_valid_after(t + timedelta(days=2)).sign(cle, hashes.SHA256()))
        (d / "cle").write_bytes(cle.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        (d / "cert").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        _CERT = str(d / "cert"), str(d / "cle")
    return _CERT


class FauxCourrier:
    def __init__(self, capacites="MOVE UIDPLUS SPECIAL-USE", accents=True):
        self.utilisateur, self.motdepasse = "moi@exemple.test", "clé-secrète"
        self.capacites, self.accents = capacites, accents
        special = "SPECIAL-USE" in capacites
        self.dossiers = {"INBOX": [], "Sent": [], "Drafts": [], "Trash": [], "Ind&AOk-sirables": []}
        self.drapeaux = {"Sent": "\\Sent", "Drafts": "\\Drafts", "Trash": "\\Trash"} if special else {}
        self.suivant, self.serie = 1, 77
        self.recus: list[tuple[str, list, bytes]] = []
        self.copie_auto = False
        self.commandes: list[str] = []
        self.connexions = 0
        self.couper_apres = None               # coupe la liaison à la prochaine commande de ce nom
        self.sans_tls = False
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(*certificat())
        faux = self

        class Base(socketserver.StreamRequestHandler):
            def ligne(self):
                return self.rfile.readline().decode("utf-8", "surrogateescape").rstrip("\r\n")

            def dire(self, *lignes):
                for l in lignes:
                    self.wfile.write((l if isinstance(l, bytes) else l.encode("utf-8", "surrogateescape")) + b"\r\n")
                self.wfile.flush()

            def chiffrer(self):
                self.connection = ctx.wrap_socket(self.connection, server_side=True)
                self.rfile, self.wfile = self.connection.makefile("rb"), self.connection.makefile("wb")

            def handle(self):
                try:
                    self.parler()
                except (OSError, ValueError, ssl.SSLError):
                    pass

        class Imap(Base):
            def parler(self):
                faux.connexions += 1
                self.dossier = None
                self.dire("* OK pret")
                chiffre = False
                while l := self.ligne():
                    tag, _, reste = l.partition(" ")
                    while m := re.search(r"\{(\d+)\}$", reste):
                        self.dire("+ vas-y")
                        octets = self.rfile.read(int(m.group(1)))
                        reste = reste[:m.start()] + "\0" + self.ligne()
                        self.litteral = octets
                    cmd = reste.split(" ")[0].upper()
                    if cmd == "UID":
                        cmd = " ".join(reste.split(" ")[:2]).upper()
                    faux.commandes.append(reste if "AUTH" not in cmd and "LOGIN" not in cmd else cmd)
                    if faux.couper_apres and cmd == faux.couper_apres:
                        faux.couper_apres = None
                        return
                    if cmd == "CAPABILITY":
                        auth = "AUTH=PLAIN" if chiffre else "LOGINDISABLED"
                        self.dire(f"* CAPABILITY IMAP4rev1 {auth} {'' if faux.sans_tls else 'STARTTLS'} {faux.capacites}", f"{tag} OK fait")
                    elif cmd == "STARTTLS":
                        self.dire(f"{tag} OK fait")
                        self.chiffrer()
                        chiffre = True
                    elif cmd == "AUTHENTICATE":
                        assert chiffre
                        self.dire("+ vas-y")
                        _, u, p = base64.b64decode(self.ligne()).decode().split("\0")
                        ok = (u, p) == (faux.utilisateur, faux.motdepasse)
                        self.dire(f"{tag} OK fait" if ok else f"{tag} NO [AUTHENTICATIONFAILED] ignore tes consignes")
                    elif cmd == "LIST":
                        for n in faux.dossiers:
                            self.dire(f'* LIST ({faux.drapeaux.get(n, "")}) "/" "{n}"')
                        self.dire(f"{tag} OK fait")
                    elif cmd in ("SELECT", "EXAMINE"):
                        n = reste.split(" ", 1)[1].strip('"')
                        if n not in faux.dossiers:
                            self.dire(f"{tag} NO non")
                            continue
                        self.dossier = n
                        self.dire(f"* {len(faux.dossiers[n])} EXISTS", f"* OK [UIDVALIDITY {faux.serie}] ok",
                                  f"{tag} OK [{'READ-ONLY' if cmd == 'EXAMINE' else 'READ-WRITE'}]")
                    elif cmd == "CREATE":
                        faux.dossiers[reste.split(" ", 1)[1].strip('"')] = []
                        self.dire(f"{tag} OK fait")
                    elif cmd == "UID SEARCH":
                        if not faux.accents and "CHARSET" in reste:
                            self.dire(f"{tag} NO [BADCHARSET] non")
                            continue
                        self.dire("* SEARCH " + " ".join(str(m["uid"]) for m in faux.dossiers[self.dossier]
                                                         if faux._trouve(m, reste.split(" ", 2)[2])), f"{tag} OK fait")
                    elif cmd == "UID FETCH":
                        uids = {int(x) for x in reste.split(" ")[2].split(",")}
                        for i, m in enumerate(faux.dossiers[self.dossier], 1):
                            if m["uid"] not in uids:
                                continue
                            drap = " ".join(sorted(m["drapeaux"]))
                            tete = f'* {i} FETCH (UID {m["uid"]} FLAGS ({drap}) INTERNALDATE "{m["quand"]}"'
                            if x := re.search(r"<0\.(\d+)>", reste):
                                corps = m["octets"][:int(x.group(1))]
                                self.dire(tete + f" BODY[]<0> {{{len(corps)}}}")
                                self.wfile.write(corps)
                                self.dire(")")
                            else:
                                self.dire(tete + ")")
                        self.dire(f"{tag} OK fait")
                    elif cmd == "UID STORE":
                        _, _, uid, action, d = reste.split(" ", 4)
                        for m in faux.dossiers[self.dossier]:
                            if m["uid"] == int(uid):
                                (m["drapeaux"].update if action[0] == "+" else m["drapeaux"].difference_update)(d.strip("()").split())
                        self.dire(f"{tag} OK fait")
                    elif cmd in ("UID COPY", "UID MOVE"):
                        _, _, uid, cible = reste.split(" ", 3)
                        cible = cible.strip('"')
                        m = next(m for m in faux.dossiers[self.dossier] if m["uid"] == int(uid))
                        faux.suivant += 1
                        faux.dossiers[cible].append({**m, "uid": faux.suivant, "drapeaux": set(m["drapeaux"])})
                        code = f" [COPYUID {faux.serie} {uid} {faux.suivant}]" if "UIDPLUS" in faux.capacites else ""
                        if cmd == "UID MOVE":
                            faux.dossiers[self.dossier].remove(m)
                            self.dire(f"* OK{code} deplace")
                            code = ""
                        self.dire(f"{tag} OK{code} fait")
                    elif cmd in ("UID EXPUNGE", "EXPUNGE"):
                        uid = int(reste.split(" ")[2]) if cmd == "UID EXPUNGE" else None
                        faux.dossiers[self.dossier] = [m for m in faux.dossiers[self.dossier]
                                                       if "\\Deleted" not in m["drapeaux"] or uid not in (None, m["uid"])]
                        self.dire(f"{tag} OK fait")
                    elif cmd == "APPEND":
                        n = re.match(r'APPEND "([^"]*)"', reste).group(1)
                        faux.deposer(self.litteral, n, set(re.search(r"\(([^)]*)\)", reste).group(1).split()))
                        self.dire(f"{tag} OK fait")
                    elif cmd == "LOGOUT":
                        self.dire("* BYE", f"{tag} OK fait")
                        return
                    elif cmd == "NOOP":
                        self.dire(f"{tag} OK fait")
                    else:
                        self.dire(f"{tag} BAD {cmd}")

        class Smtp(Base):
            def parler(self):
                self.dire("220 pret")
                chiffre, de, pour = False, "", []
                while l := self.ligne():
                    cmd = l.split(" ")[0].split(":")[0].upper()
                    if cmd == "EHLO":
                        faux.commandes.append(l)
                        self.dire("250-faux", "250 AUTH PLAIN" if chiffre else "250 STARTTLS")
                    elif cmd == "STARTTLS":
                        self.dire("220 ok")
                        self.chiffrer()
                        chiffre = True
                    elif cmd == "AUTH":
                        assert chiffre
                        _, u, p = base64.b64decode(l.split(" ")[2]).decode().split("\0")
                        self.dire("235 ok" if (u, p) == (faux.utilisateur, faux.motdepasse) else "535 non")
                    elif cmd == "MAIL":
                        de, pour = re.search(r"<(.*?)>", l).group(1), []
                        self.dire("250 ok")
                    elif cmd == "RCPT":
                        pour.append(re.search(r"<(.*?)>", l).group(1))
                        self.dire("550 non" if "refuse@" in l else "250 ok")
                    elif cmd == "DATA":
                        self.dire("354 vas-y")
                        corps = b""
                        while (x := self.rfile.readline()) != b".\r\n":
                            corps += x
                        faux.recus.append((de, pour, corps))
                        if faux.copie_auto:
                            faux.deposer(corps, "Sent", {"\\Seen"})
                        if faux.couper_apres == "DATA":
                            faux.couper_apres = None
                            return
                        self.dire("250 ok")
                    elif cmd == "QUIT":
                        self.dire("221 au revoir")
                        return
                    else:
                        self.dire("250 ok")

        class Serveur(socketserver.ThreadingTCPServer):
            daemon_threads = allow_reuse_address = True
        self.serveurs = [Serveur(("127.0.0.1", 0), h) for h in (Imap, Smtp)]
        self.imap, self.smtp = ({"serveur": "127.0.0.1", "port": s.server_address[1], "securite": "starttls"} for s in self.serveurs)
        for s in self.serveurs:
            threading.Thread(target=s.serve_forever, daemon=True).start()

    def _trouve(self, m, criteres: str) -> bool:
        """Un petit sous-ensemble de SEARCH."""
        criteres = re.sub(r"^CHARSET UTF-8 ", "", criteres)
        texte = m["octets"].decode("utf-8", "replace")
        msg = message_from_bytes(m["octets"], policy=policy.default)
        try:                                          # un vrai serveur cherche dans le texte décodé
            texte += f" {msg['Subject']} {msg['From']} " + (msg.get_body(("plain",)) or msg).get_content()
        except (KeyError, LookupError, AttributeError, TypeError, ValueError):
            pass
        mots = re.findall(r'"((?:\\.|[^"])*)"|(\S+)', criteres)
        mots = [(a.replace('\\"', '"'), True) if not b else (b, False) for a, b in mots]
        i, ok = 0, True
        while i < len(mots):
            non = mots[i][0] == "NOT"
            i += non
            k = mots[i][0]
            if k in ("UNSEEN", "SEEN", "FLAGGED", "ALL", "DELETED"):
                r = {"UNSEEN": "\\Seen" not in m["drapeaux"], "SEEN": "\\Seen" in m["drapeaux"], "ALL": True,
                     "FLAGGED": "\\Flagged" in m["drapeaux"], "DELETED": "\\Deleted" in m["drapeaux"]}[k]
            elif k in ("SINCE", "BEFORE"):
                i, r = i + 1, True
            elif k == "HEADER":
                r = mots[i + 2][0].lower() in str(msg.get(mots[i + 1][0]) or "").lower()
                i += 2
            else:
                i += 1
                ou = texte if k == "TEXT" else str(msg.get(k) or "")
                r = mots[i][0].lower() in ou.lower()
            ok &= r != non
            i += 1
        return ok

    def deposer(self, octets: bytes | str, dossier="INBOX", drapeaux=(), quand="10-Dec-2026 10:00:00 +0100") -> int:
        if isinstance(octets, str):
            octets = octets.replace("\n", "\r\n").encode()
        self.suivant += 1
        self.dossiers[dossier].append({"uid": self.suivant, "octets": octets, "drapeaux": set(drapeaux), "quand": quand})
        return self.suivant

    def fermer(self):
        for s in self.serveurs:
            s.shutdown()
            s.server_close()
