"""Lance une commande enfermée : elle ne voit que les dossiers qu'on lui monte (bubblewrap, Linux).

Programme à part, sans rien d'autre que Python : Guilde l'exécute sur ce PC, et sous Windows dans WSL 2, où c'est le même
fichier qui tourne. Il lit un plan (JSON) sur son entrée et écrit le résultat (JSON) sur sa sortie. Ce qui est permis se
décide dans bac.py ; ici, on l'applique.

Ce que voit la commande : le système en lecture seule (/usr, /etc), un /tmp et un dossier personnel vides, et les montages
du plan. Ni les autres programmes du PC, ni leurs prises de connexion (trousseau, écran, Docker…).

Prises de connexion : un filtre (seccomp, posé par bubblewrap) ne laisse créer que celles d'Internet et du PC local (UNIX,
INET, INET6, NETLINK pour lire ses propres adresses). Les autres sont refusées, dont VSOCK : sous WSL 2, c'est le canal avec
Windows. Sont refusés aussi io_uring, qui ouvrirait des prises sans passer par le filtre, et les programmes d'une autre
architecture (32 bits, x32), dont les appels au système ne sont pas ceux que le filtre connaît. Sans filtre, rien ne part.

Internet : la commande n'a pas le réseau du PC. Partagé, il donnerait accès aux programmes locaux et à l'écran (prises
« abstraites » de X11). Un relais, ici, ouvre à sa place les connexions HTTP et HTTPS vers de vrais sites, et refuse ce PC et
le réseau de la maison.
"""

import ipaddress
import json
import os
import platform
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
from urllib.parse import urlsplit

PORT = 47128                     # le relais, vu de l'intérieur
PORTS_OUVERTS = {80, 443, 8080, 8443}
MAX_TEXTE = 200_000
PRISE = "/run/relais"

# Dans l'enclos : écoute sur 127.0.0.1 et passe tout à la prise du relais, puis lance la commande et rend son code.
DEDANS = f"""
import socket, subprocess, sys, threading
def passer(a, b):
    try:
        while d := a.recv(65536): b.sendall(d)
    except OSError: pass
    for s in (a, b):
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass
def servir(c):
    u = socket.socket(socket.AF_UNIX)
    try: u.connect("{PRISE}/prise")
    except OSError: return c.close()
    threading.Thread(target=passer, args=(c, u), daemon=True).start()
    passer(u, c)
s = socket.create_server(("127.0.0.1", {PORT}))
def ecouter():
    while True: threading.Thread(target=servir, args=(s.accept()[0],), daemon=True).start()
threading.Thread(target=ecouter, daemon=True).start()
c = subprocess.call(sys.argv[1:])
sys.exit(c if c >= 0 else 128 - c)
"""


class Refus(Exception):
    pass


# --- le filtre des appels au système -----------------------------------------------------------
# Un programme BPF, lu par le noyau à chaque appel : struct seccomp_data {nr, arch, ip, args[6]}, petit-boutiste ici.

ARCHITECTURES = {   # nom : (AUDIT_ARCH, socket, socketpair, appels x32 à refuser)
    "x86_64": (0xC000003E, 41, 53, True),
    "aarch64": (0xC00000B7, 198, 199, False),
}
IO_URING = (425, 426, 427)                    # setup, enter, register : mêmes numéros sur les deux
FAMILLES = {1: "UNIX", 2: "INET", 10: "INET6"}
AF_NETLINK, NETLINK_ROUTE = 16, 0
X32 = 0x40000000
PERMIS, TUER = 0x7FFF0000, 0x80000000         # SECCOMP_RET_ALLOW, SECCOMP_RET_KILL_PROCESS
EAFNOSUPPORT, ENOSYS = 97, 38


def _erreur(n: int) -> int:
    return 0x00050000 | n                     # SECCOMP_RET_ERRNO


def filtre(machine: str | None = None) -> bytes:
    """Le programme à donner à bubblewrap. ValueError : architecture inconnue, donc pas de bac à sable."""
    machine = machine or platform.machine()
    if machine not in ARCHITECTURES:
        raise ValueError(f"architecture {machine or 'inconnue'} : le filtre des connexions n'y est pas prévu")
    arch, sock, paire, x32 = ARCHITECTURES[machine]
    # (code, vrai, faux, k) ; vrai et faux : une étiquette ou None (instruction suivante)
    p: list = [("ld", 4), ("jeq", arch, None, "tuer"), ("ld", 0)]
    if x32:
        p.append(("jge", X32, "tuer", None))
    p += [("jeq", sock, "prise", None), ("jeq", paire, "prise", None)]
    p += [("jeq", n, "non_existe", None) for n in IO_URING]
    p += [("ret", PERMIS), "prise", ("ld", 16)]
    p += [("jeq", f, "permis", None) for f in FAMILLES]
    p += [("jeq", AF_NETLINK, None, "famille"), ("ld", 32), ("jeq", NETLINK_ROUTE, "permis", "famille"),
          "permis", ("ret", PERMIS), "famille", ("ret", _erreur(EAFNOSUPPORT)),
          "non_existe", ("ret", _erreur(ENOSYS)), "tuer", ("ret", TUER)]
    places, n = {}, 0
    for i in p:
        if isinstance(i, str):
            places[i] = n
        else:
            n += 1
    sortie, n = b"", 0
    for i in p:
        if isinstance(i, str):
            continue
        n += 1
        if i[0] == "ld":
            sortie += struct.pack("<HBBI", 0x20, 0, 0, i[1])                    # BPF_LD | BPF_W | BPF_ABS
        elif i[0] == "ret":
            sortie += struct.pack("<HBBI", 0x06, 0, 0, i[1])                    # BPF_RET | BPF_K
        else:
            saut = [0 if c is None else places[c] - n for c in i[2:]]
            sortie += struct.pack("<HBBI", 0x15 if i[0] == "jeq" else 0x35, *saut, i[1])
    return sortie


class Relais:
    """Le seul chemin vers Internet. Retient où la commande est allée, et ce qui lui a été refusé."""

    def __init__(self, dossier: str):
        self.hotes, self.refuses = [], []
        self.s = socket.socket(socket.AF_UNIX)
        self.s.bind(os.path.join(dossier, "prise"))
        self.s.listen(64)
        threading.Thread(target=self._ecouter, daemon=True).start()

    def _ecouter(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            threading.Thread(target=self._servir, args=(c,), daemon=True).start()

    def fermer(self):
        self.s.close()

    @staticmethod
    def adresse(hote: str, port: int):
        """L'adresse publique de ce site. Vérifiée après la traduction du nom : un nom peut désigner ce PC."""
        if port not in PORTS_OUVERTS:
            raise Refus(f"port {port} fermé")
        try:
            trouvees = socket.getaddrinfo(hote, port, type=socket.SOCK_STREAM)
        except (OSError, UnicodeError):
            raise OSError("site introuvable") from None       # ce n'est pas un refus
        for famille, *_, a in trouvees:
            ip = ipaddress.ip_address(a[0].split("%")[0])
            ip = getattr(ip, "ipv4_mapped", None) or ip
            if not ip.is_global or ip.is_multicast:
                raise Refus("ce PC ou son réseau local")
        return trouvees[0][0], trouvees[0][4]

    def _servir(self, c):
        hote = ""
        try:
            c.settimeout(60)
            tete = b""
            while b"\r\n\r\n" not in tete:
                d = c.recv(65536)
                if not d or len(tete) > 200_000:
                    return
                tete += d
            entete, reste = tete.split(b"\r\n\r\n", 1)
            lignes = entete.decode("latin-1").split("\r\n")
            methode, cible, version = lignes[0].split(" ", 2)
            tunnel = methode.upper() == "CONNECT"
            u = urlsplit(("//" if tunnel else "") + cible)
            hote, port = u.hostname or "", u.port or (443 if tunnel else 80)
            if not hote or (not tunnel and u.scheme != "http"):
                raise Refus("adresse illisible")
            famille, a = self.adresse(hote, port)
            s = socket.socket(famille, socket.SOCK_STREAM)
            s.settimeout(30)
            s.connect(a)
            self._noter(self.hotes, hote)
            if tunnel:
                c.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
            else:
                chemin = (u.path or "/") + (f"?{u.query}" if u.query else "")
                garde = [l for l in lignes[1:] if l.split(":")[0].strip().lower() not in
                         ("connection", "proxy-connection", "proxy-authorization", "keep-alive")]
                s.sendall("\r\n".join([f"{methode} {chemin} {version}", *garde, "Connection: close", "", ""]).encode("latin-1"))
            if reste:
                s.sendall(reste)
            for x in (c, s):
                x.settimeout(900)
            threading.Thread(target=self._passer, args=(c, s), daemon=True).start()
            self._passer(s, c)
        except Refus as e:
            self._noter(self.refuses, f"{hote} ({e})")
            corps = f"Bac à sable : {hote} est refusé ({e}).\n".encode()
            self._dire(c, b"HTTP/1.1 403 Refuse par le bac a sable\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(corps) + corps)
        except (OSError, ValueError):
            self._dire(c, b"HTTP/1.1 502 Site injoignable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        finally:
            c.close()

    @staticmethod
    def _dire(c, m):
        try:
            c.sendall(m)
        except OSError:
            pass

    @staticmethod
    def _noter(liste, x):
        if x not in liste and len(liste) < 30:
            liste.append(x)

    @staticmethod
    def _passer(a, b):
        try:
            while d := a.recv(65536):
                b.sendall(d)
        except OSError:
            pass
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def _systeme() -> list[str]:
    """Le système en lecture seule, sans dossiers personnels, ni /run (services), ni autres disques."""
    out = ["--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc"]
    for d in ("/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32"):
        if os.path.islink(d):
            out += ["--symlink", os.readlink(d), d]
        elif os.path.isdir(d):
            out += ["--ro-bind", d, d]
    for d in ("/opt", "/nix/store", "/var/cache/fontconfig", "/var/lib/dpkg"):
        out += ["--ro-bind-try", d, d]
    return out + ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--dir", "/var/tmp"]


def arguments(plan: dict, relais: str | None, filtre_fd: int | None = None) -> list[str]:
    if filtre_fd is None:
        raise ValueError("pas de filtre des connexions")
    bwrap = shutil.which("bwrap", path=os.environ.get("PATH", "") + ":/usr/bin:/usr/local/bin")
    if not bwrap:
        raise FileNotFoundError("bubblewrap")
    a = [bwrap, "--unshare-all", "--die-with-parent", "--new-session", "--hostname", "bac-a-sable",
         "--seccomp", str(filtre_fd), *_systeme()]
    # Du plus haut au plus profond : un montage n'en cache jamais un autre prévu dans un de ses sous-dossiers.
    for genre, source, cible in sorted(plan.get("montages", []), key=lambda m: len([x for x in m[2].split("/") if x])):
        if genre == "vide":
            a += ["--tmpfs", cible]
        elif genre == "couche":                    # ses écritures ont l'air de marcher, et disparaissent avec l'enclos
            a += ["--overlay-src", source, "--tmp-overlay", cible]
        else:
            a += ["--bind" if genre == "rw" else "--ro-bind", source, cible]
    if relais:
        a += ["--ro-bind", relais, PRISE]
    return [*a, "--remount-ro", "/", "--chdir", plan["dossier"], "--"]


def lancer(plan: dict) -> dict:
    """{code, sortie, erreurs, hotes, refuses} ; code None : délai dépassé. {panne} : l'enclos lui-même n'a pas démarré."""
    env, commande = dict(plan["env"]), list(plan["commande"])
    if not os.path.exists("/usr/bin/python3"):           # le relais Internet en a besoin dans l'enclos
        raise FileNotFoundError("python3")
    try:
        programme = filtre()
    except ValueError as e:
        return {"panne": f"filtre : {e}"}
    with tempfile.TemporaryDirectory(prefix="guilde-relais-") as t:
        relais = None
        if plan.get("internet"):
            relais = Relais(t)
            vers = f"http://127.0.0.1:{PORT}"
            env |= {k: vers for n in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY") for k in (n, n.lower())}
            env |= {"NO_PROXY": "localhost,127.0.0.1,::1", "no_proxy": "localhost,127.0.0.1,::1", "NODE_USE_ENV_PROXY": "1"}
            commande = ["/usr/bin/python3", "-I", "-c", DEDANS, *commande]
        fd, ecrire = os.pipe()                  # un tube, pas un fichier : rien à voir depuis l'enclos
        os.write(ecrire, programme)             # quelques centaines d'octets : tiennent dans le tube
        os.close(ecrire)
        try:
            # L'environnement passe par bwrap lui-même : sur sa ligne de commande, tout le PC le lirait.
            p = subprocess.Popen([*arguments(plan, t if relais else None, fd), *commande], env=env, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                 start_new_session=True, pass_fds=(fd,))
        finally:
            os.close(fd)
        try:
            sortie, erreurs = p.communicate(timeout=plan.get("delai") or 600)
            code = p.returncode
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)      # bwrap mort, tout ce qu'il contenait l'est aussi
            except ProcessLookupError:
                pass
            sortie, erreurs = p.communicate()
            code = None
        if relais:
            relais.fermer()
    if code == 1 and erreurs.startswith("bwrap: ") and not sortie:
        return {"panne": erreurs.strip()[:500]}
    return {"code": code, "sortie": sortie[-MAX_TEXTE:], "erreurs": erreurs[-MAX_TEXTE:],
            "hotes": relais.hotes if relais else [], "refuses": relais.refuses if relais else []}


if __name__ == "__main__":
    try:
        rendu = lancer(json.load(sys.stdin))
    except FileNotFoundError as e:
        rendu = {"panne": f"absent : {e}"}
    except OSError as e:
        rendu = {"panne": str(e)}
    json.dump(rendu, sys.stdout)
