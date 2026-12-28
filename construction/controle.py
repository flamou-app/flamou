"""Refuse ce qui ne doit pas être public : données personnelles, adresses, clés et jetons, jusque dans les archives et les images.

    python3 construction/controle.py [dossier] [--mots fichier.json]

Sans dossier : ce dépôt (les fichiers suivis par git). Deux sources, en plus des formats connus :
- ce PC : nom du compte, de l'ordinateur et des appareils du réseau Tailscale, adresses, identité de git. Lu au moment du contrôle,
  jamais écrit dans le dépôt ;
- « --mots » : une liste privée d'expressions régulières ({"mots": ["…"]}), à garder hors du dépôt.

Il ne voit pas ce qui est dessiné dans une image : une capture d'écran se regarde. tests/test_rien_de_personnel.py le relance.
"""

import argparse
import base64
import getpass
import io
import ipaddress
import json
import re
import socket
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent

# Les exemples du projet. Tout le reste est refusé : un nouvel exemple s'écrit avec ceux-ci, ou s'ajoute ici.
ADRESSES_IP = {"10.0.0.5", "192.168.1.1", "192.168.1.20", "192.168.1.24", "100.64.0.1", "100.64.0.9"}
COURRIELS = {"a@b.fr", "b@x.fr", "a@wanadoo.fr", "a@outlook.com", "a@orange.fr", "a@monsite.fr", "a@hotmail.com",
             "git@github.com", "jeton@github.com", "flamou@projet-test.iam.gserviceaccount.com"}
COMPTES = {"a b", "a", "camille", "zoé", "léa", "lea", "exemple", "toi", "nom", "runner", "user"}
DOMAINES = re.compile(r"(^|\.)(exemple|example|test|invalid|localhost)(\.[a-z]+)?$", re.I)
PRIVEES = [ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")]
ORDINAIRES = {"root", "runner", "runneradmin", "user", "ubuntu", "debian", "linux", "localhost", "admin", "build", "github", "guilde", "flamou", "essais"}

SECRETS = {
    "clé privée": r"-----BEGIN [A-Z ]*PRIVATE KEY-----\s+[A-Za-z0-9+/=\s]{60}",
    "clé d'API": r"\b(?:sk-(?:ant-|proj-)?[A-Za-z0-9_-]{24,}|xai-[A-Za-z0-9]{40,}|AIza[A-Za-z0-9_-]{35}|AKIA[A-Z0-9]{16}|hf_[A-Za-z0-9]{30,}|GOCSPX-[A-Za-z0-9_-]{20,})",
    "jeton": r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|glpat-[A-Za-z0-9_-]{20,}|xox[abprs]-[A-Za-z0-9-]{20,}|tskey-[a-z]+-[A-Za-z0-9-]{16,}|ya29\.[A-Za-z0-9_-]{30,}|eyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}\.)",
}
SECRETS = {k: re.compile(v) for k, v in SECRETS.items()}
FICHIER_DE_CLE = re.compile(r"(^|/)[^/]*\.(pem|key|p8|p12|pfx)$", re.I)
COURRIEL = re.compile(r"(?<![\w.%+/-])[\w.%+-]+@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,12})\b")
DOSSIER = re.compile(r"(?:/home/|/Users/|[A-Z]:(?:\\{1,2}|/)Users(?:\\{1,2}|/))([^\W\d_][\w.-]*(?: [a-z]\b)?)")
IP = re.compile(r"(?<![\w.])(\d{1,3}(?:\.\d{1,3}){3})(?![\w.]*\d)")
TAILSCALE = re.compile(r"\b((?:[\w-]+\.)+ts\.net)\b", re.I)


def cles_de_signature(dossier: Path | None = None) -> dict[str, str]:
    """Les clés privées des mises à jour, si elles sont sur ce PC : sous leurs différentes écritures, pour les refuser partout. Jamais montrées."""
    vus = {}
    for f in (dossier or Path.home() / "flamou-cle-de-signature").glob("*.pem"):
        try:
            corps = "".join(l for l in f.read_text(encoding="ascii").split() if re.fullmatch(r"[A-Za-z0-9+/=]{20,}", l))
            graine = base64.b64decode(corps)[-32:]
        except (OSError, ValueError):
            continue
        for ecrite in (corps, base64.b64encode(graine).decode(), base64.urlsafe_b64encode(graine).decode(), graine.hex()):
            vus[ecrite.rstrip("=").lower()] = "CLÉ PRIVÉE qui signe les mises à jour"
    return vus


def de_ce_pc(dossier: Path = RACINE) -> dict[str, str]:
    """Ce qui trahirait la personne qui construit : {indice en minuscules: ce que c'est}. Rien de tout cela n'est écrit ici."""
    def lire(*cmd: str) -> str:
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    maison = Path.home()
    # /home/runner, chez GitHub, ne désigne personne : des bibliothèques toutes faites, construites là-bas, l'ont dans leurs fichiers.
    vus = [("nom du compte", getpass.getuser()), ("dossier personnel", "" if maison.name.lower() in ORDINAIRES else str(maison)), ("nom du PC", socket.gethostname()),
           ("identité de git", lire("git", "-C", str(dossier), "config", "user.name")),
           ("identité de git", lire("git", "-C", str(dossier), "config", "user.email"))]
    vus += [("identité de git", lire("git", "config", "--global", c)) for c in ("user.name", "user.email")]      # même si le dépôt a la sienne
    vus += [("adresse de ce PC", a) for a in lire("hostname", "-I").split()]
    try:
        t = json.loads(lire("tailscale", "status", "--json") or "{}")
    except ValueError:
        t = {}
    for m in [t.get("Self") or {}, *(t.get("Peer") or {}).values()]:
        vus += [("appareil Tailscale", m.get("HostName") or ""), ("appareil Tailscale", (m.get("DNSName") or "").rstrip("."))]
        vus += [("adresse Tailscale", a) for a in m.get("TailscaleIPs") or []]
    vus.append(("réseau Tailscale", t.get("MagicDNSSuffix") or ""))
    # Le nom que l'auteur a choisi de montrer (AUTEURS, dans guilde/produit.py) n'est pas une fuite.
    produit = dossier / "guilde" / "produit.py"
    m = re.search(r'^AUTEURS = "(.*)"', produit.read_text(encoding="utf-8") if produit.exists() else "", re.M)
    public = m[1].lower() if m else ""
    return cles_de_signature() | {v.strip().lower(): quoi for quoi, v in vus if len(v.strip()) >= 4 and v.strip().lower() not in ORDINAIRES and v.strip().lower() not in public}


def morceaux(nom: str, octets: bytes):
    """Le fichier, et ce qu'il cache : contenu des archives zip et des objets git qui s'y trouvent."""
    yield nom, octets
    if octets[:4] == b"PK\x03\x04":
        with zipfile.ZipFile(io.BytesIO(octets)) as z:
            for i in z.infolist():
                if not i.is_dir():
                    yield from morceaux(f"{nom} › {i.filename}", z.read(i))
    elif "/objects/" in nom or octets[:2] in (b"\x78\x01", b"\x78\x9c", b"\x78\xda"):
        try:
            yield f"{nom} (déplié)", zlib.decompress(octets)
        except zlib.error:
            pass


def image(octets: bytes) -> str | None:
    """Une image ne garde que son dessin : ni date, ni auteur, ni logiciel, ni lieu."""
    if octets[:8] == b"\x89PNG\r\n\x1a\n":
        i, en_trop = 8, []
        while i + 8 <= len(octets):
            taille, genre = int.from_bytes(octets[i:i + 4], "big"), octets[i + 4:i + 8]
            if genre in (b"tEXt", b"zTXt", b"iTXt", b"eXIf", b"tIME"):
                en_trop.append(genre.decode())
            i += 12 + taille
            if genre == b"IEND" and i < len(octets):
                en_trop.append("données après l'image")
                break
        return ", ".join(en_trop) or None
    if octets[:2] == b"\xff\xd8":
        return next((n for n, m in (("Exif", b"Exif\0"), ("XMP", b"ns.adobe.com/xap"), ("Photoshop", b"Photoshop 3.0")) if m in octets[:65536]), None)
    return None


def examiner(nom: str, octets: bytes, indices: dict[str, str], mots: list[re.Pattern]) -> list[str]:
    """Ce qui ne va pas dans un fichier (sans répéter en entier ce qui a été trouvé)."""
    vus = []
    for ou, o in morceaux(nom, octets):
        texte = f"{ou}\n" + o.decode("utf-8", errors="replace")
        bas = texte.lower()
        if FICHIER_DE_CLE.search(ou.removesuffix(" (déplié)")):
            vus.append(f"{ou} · fichier de clé")
        ligne = lambda debut: f"{ou}:{max(1, texte.count(chr(10), 0, debut))}"                    # noqa: E731, B023
        court = lambda t: t if len(t) < 9 else t[:4] + "…" + t[-2:]                                # noqa: E731
        vus += [f"{ligne(bas.index(i))} · {quoi}" for i, quoi in indices.items() if i in bas]
        vus += [f"{ligne(m.start())} · mot privé « {court(m[0])} »" for e in mots for m in e.finditer(texte)]
        vus += [f"{ligne(m.start())} · {quoi} « {court(m[0])} »" for quoi, e in SECRETS.items() for m in e.finditer(texte)]
        vus += [f"{ligne(m.start())} · adresse mail « {court(m[0])} »" for m in COURRIEL.finditer(texte)
                if m[0].lower() not in COURRIELS and not DOMAINES.search(m[1])]
        vus += [f"{ligne(m.start())} · dossier personnel « {m[0]} »" for m in DOSSIER.finditer(texte) if m[1].lower() not in COMPTES]
        vus += [f"{ligne(m.start())} · nom Tailscale « {court(m[0])} »" for m in TAILSCALE.finditer(texte)
                if not re.search(r"exemple|nom-", m[0], re.I)]
        for m in IP.finditer(texte):
            try:
                a = ipaddress.ip_address(m[1])
            except ValueError:
                continue
            if m[1] not in ADRESSES_IP and any(a in r and a != r.network_address for r in PRIVEES):
                vus.append(f"{ligne(m.start())} · adresse IP privée « {m[1]} »")
        if en_trop := image(o):
            vus.append(f"{ou} · informations cachées dans l'image : {en_trop}")
    return vus


def fichiers(dossier: Path) -> list[Path]:
    """Ce que git suit, ou tout le dossier s'il n'a pas son propre dépôt (une archive décompressée)."""
    if (dossier / ".git").exists():
        noms = subprocess.run(["git", "-C", str(dossier), "ls-files", "-z"], capture_output=True, check=True).stdout.decode().split("\0")
        return [f for n in noms if n and (f := dossier / n).is_file()]
    return sorted(f for f in dossier.rglob("*") if f.is_file() and not {"__pycache__", ".venv", "target", "cache", "sortie"} & set(f.relative_to(dossier).parts))


def controler(dossier: Path, mots: list[str] = (), indices: dict[str, str] | None = None) -> list[str]:
    dossier = dossier.resolve()
    indices = de_ce_pc(dossier) if indices is None else indices
    expressions = [re.compile(m, re.I) for m in mots]
    return [x for f in fichiers(dossier) for x in examiner(f.relative_to(dossier).as_posix(), f.read_bytes(), indices, expressions)]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("dossier", nargs="?", type=Path, default=RACINE)
    p.add_argument("--mots", type=Path, help="liste privée de mots à refuser (JSON), gardée hors du dépôt")
    a = p.parse_args()
    mots = json.loads(a.mots.read_text(encoding="utf-8"))["mots"] if a.mots else []
    if vus := controler(a.dossier, mots):
        sys.exit("\n".join(vus) + f"\n\nREFUSÉ : {len(vus)} trouvaille(s). Rien ne doit être publié en l'état.")
    print(f"Rien de personnel trouvé dans {len(fichiers(a.dossier.resolve()))} fichiers.")


if __name__ == "__main__":
    main()
