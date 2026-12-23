"""Installe un .deb de Flamou en administrateur. Lancé par « pkexec » : c'est le système qui demande le mot de passe, jamais Flamou.

    /usr/lib/flamou/installer-mise-a-jour <paquet.deb> <fiche> <signature>

Il ne croit personne sur parole : les trois fichiers sont d'abord recopiés dans un dossier que seul l'administrateur peut écrire, puis la
signature, la version (forcément plus récente), la taille et l'empreinte sont vérifiées sur ces copies. Il n'installe rien d'autre.
"""

import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from . import signature, systeme

RATE, REFUS = 1, 3


def _copier(source: str, cible: Path, maximum: int) -> None:
    fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as lu, open(cible, "xb") as ecrit:
        if not stat.S_ISREG(os.fstat(lu.fileno()).st_mode):
            raise signature.Refusee("ce n'est pas un fichier")
        reste = maximum + 1
        while reste and (bloc := lu.read(min(1 << 20, reste))):
            ecrit.write(bloc)
            reste -= len(bloc)
        if not reste:
            raise signature.Refusee("fichier trop gros")


def installee() -> str:
    d = json.loads((Path(__file__).resolve().parent.parent / "paquet.json").read_text(encoding="utf-8"))
    if d.get("genre") != "deb":
        raise signature.Refusee("ce Flamou ne vient pas du paquet .deb")
    return d["version"]


def principal(args: list[str], installer=None) -> int:
    if len(args) != 3:
        print("usage : <paquet.deb> <fiche> <signature>", file=sys.stderr)
        return REFUS
    dossier = Path(tempfile.mkdtemp(prefix="flamou-mise-a-jour-", dir="/var/tmp" if os.geteuid() == 0 else None))
    try:
        fiche, sig, deb = dossier / "fiche", dossier / "signature", dossier / "flamou.deb"
        _copier(args[1], fiche, signature.FICHE_MAX)
        _copier(args[2], sig, signature.SIGNATURE_MAX)
        d = signature.lire(fiche.read_bytes(), sig.read_bytes())
        if signature.ordre(d["version"]) <= signature.ordre(installee()):
            raise signature.Refusee("cette version n'est pas plus récente que celle qui est installée")
        if "deb" not in d["paquets"]:
            raise signature.Refusee("pas de .deb dans cette version")
        _copier(args[0], deb, d["paquets"]["deb"]["taille"])
        signature.controler(deb, d["paquets"]["deb"])
        dossier.chmod(0o755)                    # apt lit les paquets avec un compte sans droits
        deb.chmod(0o644)
        return (installer or _apt)(deb)
    except (signature.Refusee, OSError, ValueError, KeyError) as e:
        print(f"refusé : {e}", file=sys.stderr)
        return REFUS
    finally:
        systeme.effacer_dossier(dossier, tant_pis=True)


def _apt(deb: Path) -> int:
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "DEBIAN_FRONTEND": "noninteractive", "LC_ALL": "C.UTF-8", "HOME": "/root"}
    r = systeme.courir(["apt-get", "install", "-y", "-q", "--no-remove", "-o", "Dpkg::Options::=--force-confold",
                        "-o", "DPkg::Lock::Timeout=60", str(deb)], env=env, stdin=subprocess.DEVNULL, cwd="/")
    return 0 if r.returncode == 0 else RATE


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
