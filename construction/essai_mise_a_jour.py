"""Prépare un vrai essai de mise à jour : deux versions de Flamou, une clé et un serveur qui ne servent qu'à ça.

    python3 construction/essai_mise_a_jour.py preparer DOSSIER [--genres appimage,deb,windows]   (fabrique les paquets : plusieurs minutes)
    python3 construction/essai_mise_a_jour.py servir DOSSIER [--port 8790]                       (joue GitHub, sur ce PC seulement)

Le dépôt est recopié (la version enregistrée dans git), et la copie reçoit d'autres adresses et une autre clé à la place de
guilde/mise_a_jour_source.py. Rien de cela n'existe dans un vrai paquet : construire.py nomme ces fichiers « ESSAI-… » et refuse une
source changée qui ne se dit pas d'essai.

Versions : 0.1.0-beta.1 (de départ), 0.1.0-beta.2 (marche), 0.1.0-beta.3 (transforme les données puis ne démarre pas),
0.1.0-beta.4 (démarre et répond, mais sa page reste vide).
"""

import argparse
import base64
import hashlib
import json
import re
import shutil
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
PORT = 8790
VERSIONS = {"0.1.0-beta.1": "", "0.1.0-beta.2": "", "0.1.0-beta.3": """
    import sqlite3
    with sqlite3.connect(cfg.donnees / "guilde.sqlite") as cx:
        cx.execute("PRAGMA user_version=99")
        cx.execute("DELETE FROM journal")
    cx.close()
    raise RuntimeError("version d'essai qui ne démarre pas")
""", "0.1.0-beta.4": ""}
PAGE_CASSEE = "0.1.0-beta.4"
NOMS = {"windows": "Flamou-installation.exe", "appimage": "Flamou.AppImage", "deb": "flamou.deb"}


def cle(dossier: Path):
    """Une clé d'essai, créée pour ce dossier. Elle ne protège rien."""
    from cryptography.hazmat.primitives import serialization as s
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    f = dossier / "cle-essai"
    if not f.exists():
        f.write_bytes(Ed25519PrivateKey.generate().private_bytes(s.Encoding.Raw, s.PrivateFormat.Raw, s.NoEncryption()))
    c = Ed25519PrivateKey.from_private_bytes(f.read_bytes())
    return c, base64.b64encode(c.public_key().public_bytes(s.Encoding.Raw, s.PublicFormat.Raw)).decode()


def preparer(dossier: Path, genres: list[str], port: int, versions: list[str]) -> None:
    dossier.mkdir(parents=True, exist_ok=True)
    privee, publique = cle(dossier)
    (RACINE / "construction/cache").mkdir(exist_ok=True)
    copie = dossier / "depot"
    if not copie.exists():
        subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(RACINE), str(copie)], check=True)
    for version in versions:
        subprocess.run(["git", "-C", str(copie), "checkout", "-q", "--force", "HEAD"], check=True)
        source = copie / "guilde/mise_a_jour_source.py"
        texte = source.read_text(encoding="utf-8")
        ici = f"http://127.0.0.1:{port}"
        for nom, valeur in {"ESSAI": True, "SCHEMA": "http", "LISTE": f"{ici}/releases", "FICHIERS": f"{ici}/download", "HOTES": (f"127.0.0.1:{port}",)}.items():
            texte, n = re.subn(rf"^{nom} = .*$", lambda m: f"{nom} = {valeur!r}", texte, flags=re.M)       # noqa: B023
            assert n == 1, nom
        source.write_text(re.sub(r"^CLES = \(.*?^\)", f'CLES = ("{publique}",)', texte, flags=re.M | re.S), encoding="utf-8")
        projet = copie / "pyproject.toml"
        projet.write_text(re.sub(r'^version = ".*"', f'version = "{version}"', projet.read_text(encoding="utf-8"), count=1, flags=re.M), encoding="utf-8")
        if VERSIONS[version]:
            appli = copie / "guilde/application.py"
            texte = appli.read_text(encoding="utf-8")
            assert texte.count("    systeme.rafraichir_demarrage()\n") == 1
            appli.write_text(texte.replace("    systeme.rafraichir_demarrage()\n", "    systeme.rafraichir_demarrage()\n" + VERSIONS[version].strip("\n") + "\n"), encoding="utf-8")
        if version == PAGE_CASSEE:
            page = copie / "guilde/web/statique/app.js"
            texte = page.read_text(encoding="utf-8")
            assert texte.count("\ndemarrer();\n") == 1
            page.write_text(texte.replace("\ndemarrer();\n", "\nthrow new Error(\"version d'essai dont la page ne démarre pas\");\n"), encoding="utf-8")
        (copie / "construction/cache").exists() or (copie / "construction/cache").symlink_to(RACINE / "construction/cache")
        fini = dossier / f"v{version}"
        fini.mkdir(exist_ok=True)
        for g in genres:
            subprocess.run([sys.executable, str(copie / "construction/construire.py"), g], check=True)
            shutil.copy2(copie / "construction/sortie" / f"ESSAI-{NOMS[g]}", fini / NOMS[g])
        signer(fini, version, privee)


def signer(fini: Path, version: str, privee) -> None:
    from guilde import signature
    paquets = {g: {"nom": n, "taille": (fini / n).stat().st_size, "sha256": hashlib.sha256((fini / n).read_bytes()).hexdigest()}
               for g, n in NOMS.items() if (fini / n).exists()}
    fiche = json.dumps({"format": 1, "produit": "flamou", "version": version, "date": "2026-12-24", "paquets": paquets, "nouveautes": {
        "fr": ["Une version d'essai, pour vérifier les mises à jour."], "en": ["A test version, to check updates."]}}, ensure_ascii=False).encode()
    (fini / signature.FICHE).write_bytes(fiche)
    (fini / signature.SIGNATURE).write_bytes(base64.b64encode(privee.sign(signature.ENTETE + fiche)))


def servir(dossier: Path, port: int) -> None:
    """« DOSSIER/en-ligne » liste les versions publiées, une par ligne : on en ajoute une pour la publier."""
    class Reponse(BaseHTTPRequestHandler):
        def do_GET(self):
            en_ligne = (dossier / "en-ligne").read_text().split()
            if self.path == "/releases":
                return self.envoyer(json.dumps([{"tag_name": f"v{v}", "draft": False, "prerelease": True, "assets": [
                    {"name": f.name} for f in (dossier / f"v{v}").iterdir()]} for v in en_ligne]).encode())
            m = re.fullmatch(r"/download/v([0-9a-z.-]+)/([A-Za-z0-9._-]+)", self.path)
            f = dossier / f"v{m[1]}" / m[2] if m else None
            if f is None or m[1] not in en_ligne or not f.is_file():
                return self.send_error(404)
            self.envoyer(f.read_bytes())

        def envoyer(self, octets: bytes):
            debut = int((self.headers.get("Range") or "bytes=0-")[6:-1])
            self.send_response(206 if debut else 200)
            self.send_header("Content-Length", str(len(octets) - debut))
            self.end_headers()
            self.wfile.write(octets[debut:])
    ThreadingHTTPServer(("127.0.0.1", port), Reponse).serve_forever()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("quoi", choices=["preparer", "servir"])
    p.add_argument("dossier", type=Path)
    p.add_argument("--genres", default="appimage,deb,windows")
    p.add_argument("--versions", default=",".join(VERSIONS))
    p.add_argument("--port", type=int, default=PORT)
    a = p.parse_args()
    if a.quoi == "servir":
        servir(a.dossier.resolve(), a.port)
    else:
        preparer(a.dossier.resolve(), a.genres.split(","), a.port, a.versions.split(","))
