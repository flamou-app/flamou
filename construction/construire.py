"""Fabrique les fichiers à télécharger : Flamou-installation.exe, Flamou.AppImage, flamou.deb. Guide : docs/INSTALLATEURS.md.

    python3 construction/construire.py tout            (ou : telecharger, windows, appimage, deb)

Tourne sous Linux 64 bits, sans administrateur et sans rien installer : tout va dans construction/cache (effaçable) et
construction/sortie. Chaque téléchargement est comparé à l'empreinte écrite dans composants.json ou bibliotheques-*.txt.

Un paquet contient : la fenêtre (bureau/), Python, git, les bibliothèques, Guilde, et « paquet.json », qui dit à Guilde comment elle
a été installée. Avant d'être empaqueté, l'ensemble est fouillé : ni le nom, ni l'adresse, ni les dossiers de la personne qui
construit ne doivent s'y trouver.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib
import urllib.request
import zipfile
from pathlib import Path

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent
sys.path.insert(0, str(ICI))
import controle                    # noqa: E402
CACHE, SORTIE = ICI / "cache", ICI / "sortie"
OUTILS, ARBRES = CACHE / "outils", CACHE / "arbres"
COMPOSANTS = json.loads((ICI / "composants.json").read_text(encoding="utf-8"))
VERSION = tomllib.loads((RACINE / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
PRODUIT, LICENCE, AUTEURS, CODE_SOURCE = (
    re.search(rf'^{n} = "(.*)"', (RACINE / "guilde" / "produit.py").read_text(encoding="utf-8"), re.M)[1] for n in ("PRODUIT", "LICENCE", "AUTEURS", "CODE_SOURCE"))
NOM = PRODUIT.lower()
# Pour Windows, quatre nombres ; pour Debian, « ~ » met la bêta avant la version finale.
CHIFFRES = ".".join([*VERSION.split("-")[0].split("."), "0"])
VERSION_DEB = VERSION.replace("-", "~")
SOURCE = "guilde/mise_a_jour_source.py"
CIBLES = {"windows": "x86_64-pc-windows-gnullvm", "linux": "x86_64-unknown-linux-gnu"}
PYTHON = ".".join(COMPOSANTS["python"].split(".")[:2])
CHEMIN_MAX = 150                   # Windows refuse au-delà de 260 caractères, dossier de l'utilisateur compris


def dire(t: str) -> None:
    print(f"· {t}", flush=True)


def courir(*cmd, **options) -> subprocess.CompletedProcess:
    return subprocess.run([str(c) for c in cmd], check=True, **options)


def vider(dossier: Path) -> Path:
    if dossier.exists():
        shutil.rmtree(dossier)
    dossier.mkdir(parents=True)
    return dossier


# --- télécharger ------------------------------------------------------------------------------------

def telecharger(nom: str) -> Path:
    c = COMPOSANTS["embarques"].get(nom) or COMPOSANTS["outils"][nom]
    f = CACHE / "telechargements" / urllib.request.unquote(c["url"].rsplit("/", 1)[1])
    if not f.exists():
        dire(f"télécharge {nom} ({c['taille'] / 1e6:.0f} Mo)")
        f.parent.mkdir(parents=True, exist_ok=True)
        neuf = f.with_suffix(".neuf")
        with urllib.request.urlopen(c["url"], timeout=60) as r, open(neuf, "wb") as s:
            shutil.copyfileobj(r, s)
        neuf.replace(f)
    with open(f, "rb") as lu:
        if hashlib.file_digest(lu, "sha256").hexdigest() != c["sha256"]:
            sys.exit(f"{f.name} n'est pas le fichier attendu (empreinte différente). Efface-le et recommence ; si ça continue, ne l'utilise pas.")
    return f


def deballer(nom: str, cible: Path) -> Path:
    f = telecharger(nom)
    cible.mkdir(parents=True, exist_ok=True)
    if f.suffix == ".zip":
        with zipfile.ZipFile(f) as z:
            z.extractall(cible)
    elif f.suffix == ".deb":
        courir("dpkg-deb", "-x", f, cible)
    else:
        with tarfile.open(f) as t:
            t.extractall(cible, filter="data")
    return cible


def outil(nom: str) -> Path:
    """Un outil de construction, déballé une fois pour toutes."""
    d = OUTILS / nom
    if not d.exists():
        neuf = vider(OUTILS / f".{nom}")
        if nom == "rust":
            for c in ("rustc", "cargo", "rust-linux", "rust-windows"):
                brut = deballer(c, vider(OUTILS / ".brut"))
                for m in next(brut.iterdir()).iterdir():
                    if m.is_dir():
                        shutil.copytree(m, neuf, dirs_exist_ok=True, symlinks=True)
            shutil.rmtree(OUTILS / ".brut")
        elif nom == "llvm-mingw":
            neuf = next(deballer("llvm-mingw", neuf).iterdir())
        elif nom == "nsis":
            deballer("nsis", neuf)
            deballer("nsis-commun", neuf)
        elif nom == "python":
            deballer("python-linux", neuf)
        neuf.replace(d)
        shutil.rmtree(OUTILS / f".{nom}", ignore_errors=True)
    return d


def python() -> Path:
    return outil("python") / "python" / "bin" / "python3"


def bibliotheques(systeme: str, cible: Path) -> None:
    """Les roues de pypi.org, empreintes exigées, déballées telles quelles : rien n'est compilé ici."""
    liste = ICI / f"bibliotheques-{systeme}.txt"
    roues = CACHE / "roues" / systeme
    voulues = {tuple(l.split(" ")[0].split("==")): l.split("sha256:")[1].strip() for l in liste.read_text(encoding="utf-8").splitlines() if "==" in l}

    def presentes() -> dict:
        return {hashlib.sha256(f.read_bytes()).hexdigest(): f for f in roues.glob("*.whl")}
    if not set(voulues.values()) <= set(presentes()):
        dire(f"télécharge les bibliothèques Python ({systeme})")
        plateformes = ["win_amd64"] if systeme == "windows" else ["manylinux_2_28_x86_64", "manylinux_2_17_x86_64", "manylinux2014_x86_64"]
        courir(python(), "-I", "-m", "pip", "download", "-q", "--disable-pip-version-check", "--require-hashes", "--no-deps", "--only-binary=:all:",
               "--python-version", PYTHON, *(x for p in plateformes for x in ("--platform", p)), "-d", roues, "-r", liste)
    la = presentes()
    for (nom, version), empreinte in voulues.items():
        with zipfile.ZipFile(la[empreinte]) as z:
            if any(re.match(r"[^/]+\.data/(pure|plat)lib/", n) for n in z.namelist()):
                sys.exit(f"{nom} {version} demande une vraie installation : à traiter dans construire.py")
            z.extractall(cible, [n for n in z.namelist() if ".data/" not in n])      # .data : commandes et pages d'aide, inutiles ici


# --- la fenêtre -------------------------------------------------------------------------------------

def fenetre(systeme: str) -> Path:
    """Compile bureau/. Les chemins de ce PC, que Rust écrit dans ses messages d'erreur, sont remplacés."""
    rust, cargo = outil("rust"), CACHE / "cargo"
    cible = CIBLES[systeme]
    env = {**os.environ, "CARGO_HOME": str(cargo), "CARGO_TARGET_DIR": str(CACHE / "compilation"), "CARGO_INCREMENTAL": "0",
           "RUSTFLAGS": " ".join(f"--remap-path-prefix={a}={b}" for a, b in ((RACINE, "/flamou"), (rust, "/rust"), (cargo, "/cargo"))),
           "PATH": f"{rust / 'bin'}:{os.environ['PATH']}"}
    if systeme == "windows":
        env["PATH"] = f"{outil('llvm-mingw') / 'bin'}:{env['PATH']}"
        env["CARGO_TARGET_X86_64_PC_WINDOWS_GNULLVM_LINKER"] = "x86_64-w64-mingw32-clang"
    dire(f"compile la fenêtre ({systeme})")
    courir(rust / "bin" / "cargo", "build", "-q", "--release", "--locked", "--target", cible, cwd=RACINE / "bureau", env=env)
    return CACHE / "compilation" / cible / "release"


# --- l'ensemble à empaqueter --------------------------------------------------------------------------

def guilde(arbre: Path) -> None:
    """Seulement ce que git suit : un fichier oublié dans le dossier ne part jamais dans un paquet."""
    suivis = courir("git", "-C", RACINE, "ls-files", "-z", "guilde", "extension", capture_output=True, text=True).stdout
    for f in filter(None, suivis.split("\0")):
        if (RACINE / f).exists():
            (arbre / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(RACINE / f, arbre / f)


def licences(arbre: Path, systeme: str, avec_git: bool) -> None:
    d = arbre / "licences"
    d.mkdir()
    for f in ("LICENSE", "COMPOSANTS.md"):
        if (RACINE / f).exists():
            shutil.copyfile(RACINE / f, d / f"{PRODUIT}-{f}")
    for f in ICI.glob("licences/*.txt"):
        if (arbre.name, f.stem) in (("windows", "WebView2Loader"), ("appimage", "AppImage")):
            shutil.copyfile(f, d / f.name)
    with zipfile.ZipFile(telecharger("python-windows")) as z:
        (d / "python.txt").write_bytes(z.read("LICENSE.txt"))
    if avec_git:
        with zipfile.ZipFile(telecharger("git-windows")) as z:
            (d / "git.txt").write_bytes(z.read("LICENSE.txt"))
    rust = outil("rust") / "bin" / "cargo"
    meta = json.loads(courir(rust, "metadata", "--format-version", "1", "--locked", "--filter-platform", CIBLES[systeme], cwd=RACINE / "bureau",
                             capture_output=True, text=True, env={**os.environ, "CARGO_HOME": str(CACHE / "cargo"), "PATH": f"{rust.parent}:{os.environ['PATH']}"}).stdout)
    textes, liste = {}, []
    for p in sorted(meta["packages"], key=lambda p: p["name"]):
        if p["source"]:
            liste.append(f"{p['name']} {p['version']} · {p['license'] or 'voir son texte'} · {p['repository'] or ''}")
            for f in sorted(Path(p["manifest_path"]).parent.iterdir()):
                if f.is_file() and re.match(r"(licen[cs]e|copying|notice|copyright)", f.name, re.I):
                    textes.setdefault(f.read_text(encoding="utf-8", errors="replace").strip(), []).append(p["name"])
    (d / "fenetre.txt").write_text("\n".join(liste) + "".join(f"\n\n{'=' * 80}\n{', '.join(sorted(set(n)))}\n\n{t}" for t, n in textes.items()) + "\n", encoding="utf-8")
    c = COMPOSANTS["embarques"]
    (d / "A-LIRE.txt").write_text(
        f"{PRODUIT} {VERSION} · © 2026 {AUTEURS}\n"
        f"Logiciel libre, sans aucune garantie, sous licence {LICENCE} (GNU Affero, version 3 seulement) : {PRODUIT}-LICENSE\n"
        f"Son code source : {CODE_SOURCE or 'pas encore en ligne ; demande-le à la personne qui t’a donné ce paquet'}\n\n"
        f"Il contient des logiciels libres faits par d'autres. Merci à eux.\n\n"
        f"Python {COMPOSANTS['python']} : python.txt ; {c[f'python-{systeme}']['url']}\n"
        + (f"Git {COMPOSANTS['git']} (licence GPL 2), programme à part, non modifié, livré sans ses outils inutiles ici : git.txt ; {c[f'git-{systeme}']['url']}\n"
           f"  Son code source : {COMPOSANTS['sources'][f'git-{systeme}']}\n" if avec_git else "")
        + "Bibliothèques Python : dossier « bibliotheques », un dossier « .dist-info » par bibliothèque.\n"
        "La fenêtre (Tauri et ses bibliothèques) : fenetre.txt\n"
        + ("Le chargeur de WebView2 (Microsoft) : WebView2Loader.txt\n" if systeme == "windows" else "")
        + ("Le lanceur de l'AppImage : AppImage.txt\n" if arbre.name == "appimage" else "")
        + f"La liste commentée : {PRODUIT}-COMPOSANTS.md\n", encoding="utf-8")


def python_windows(arbre: Path) -> None:
    d = deballer("python-windows", arbre / "python")
    (d / "python.cat").unlink()
    nom = f"python{PYTHON.replace('.', '')}"
    # Ce fichier décide seul d'où vient le code : ni le Python du PC, ni ses variables n'y changent rien.
    (d / f"{nom}._pth").write_text(f"{nom}.zip\n.\n..\\bibliotheques\n..\n", encoding="ascii")


def python_linux(arbre: Path) -> None:
    deballer("python-linux", arbre)
    d = arbre / "python"
    lib = d / "lib" / f"python{PYTHON}"
    for x in ("include", "share", "lib/pkgconfig"):
        shutil.rmtree(d / x, ignore_errors=True)
    for m in ("tcl*", "tk*", "itcl*", "thread*", "libtcl*", "libpython*"):
        for f in (d / "lib").glob(m):
            shutil.rmtree(f) if f.is_dir() else f.unlink()
    for x in ("ensurepip", "idlelib", "tkinter", "turtledemo", "pydoc_data", f"config-{PYTHON}-x86_64-linux-gnu", "site-packages"):
        shutil.rmtree(lib / x, ignore_errors=True)
    for m in ("_tkinter*", "_dbm*", "_test*", "_xxtest*", "xxlimited*"):
        for f in (lib / "lib-dynload").glob(m):
            f.unlink()
    for f in (d / "bin").iterdir():
        if f.name not in ("python3", f"python{PYTHON}"):
            f.unlink()
    (lib / "site-packages").mkdir()
    (lib / "site-packages" / f"{NOM}.pth").write_text("../../../../bibliotheques\n../../../..\n", encoding="ascii")


def git_windows(arbre: Path) -> None:
    """Sans le gestionnaire d'identifiants (48 Mo, avec une bibliothèque de Microsoft sans code source) : Flamou a son trousseau et
    ne l'appelle jamais."""
    d = deballer("git-windows", arbre / "git")
    for m in ("ucrt64/bin/git-credential-manager.exe", "ucrt64/bin/git-credential-helper-selector.exe", "mingw64/bin/git-credential-manager.exe",
              "ucrt64/bin/libSkiaSharp.dll", "ucrt64/bin/libHarfBuzzSharp.dll", "ucrt64/bin/av_libglesv2.dll", "ucrt64/bin/msalruntime.dll",
              "ucrt64/share/doc/git-doc/git-credential-manager.html"):
        (d / m).unlink()                                               # absent : MinGit a changé, à relire
    shutil.rmtree(d / "ucrt64/doc/git-credential-manager")
    reglages = (d / "etc/gitconfig").read_bytes()
    sans = re.sub(rb"\[credential\]\r?\n\thelper = manager\r?\n", b"", reglages)
    if sans == reglages:
        sys.exit("git pour Windows : le réglage « credential.helper » a changé de forme")
    (d / "etc/gitconfig").write_bytes(sans)


def git_linux(arbre: Path) -> None:
    d = deballer("git-linux", arbre / "git")
    coeur = d / "libexec" / "git-core"
    for m in ("git-credential-manager", "git-lfs", "lib*.so", "git-daemon", "git-http-backend", "git-http-push", "git-imap-send", "git-shell",
              "scalar", "git-cvs*", "git-svn", "git-p4", "git-instaweb", "git-gui*", "git-citool", "git-archimport"):
        for f in coeur.glob(m):
            f.unlink()
    for x in ("share/locale", "share/gitweb", "share/perl5", "share/bash-completion", "bin"):
        shutil.rmtree(d / x)
    (d / "bin").mkdir()
    (d / "bin" / "git").write_text("""#!/bin/sh
# git, rangé avec l'application : ses fichiers sont à côté de lui, les réglages du PC sont lus comme d'habitude.
ici=$(dirname "$(dirname "$(readlink -f "$0")")")
export GIT_EXEC_PATH="$ici/libexec/git-core" GIT_TEMPLATE_DIR="$ici/share/git-core/templates"
export GIT_CONFIG_SYSTEM="${GIT_CONFIG_SYSTEM:-$ici/etc/gitconfig}"
for f in /etc/ssl/certs/ca-certificates.crt /etc/pki/tls/certs/ca-bundle.crt "$ici/ssl/cacert.pem"; do
    [ -z "$GIT_SSL_CAINFO" ] && [ -r "$f" ] && export GIT_SSL_CAINFO="$f"
done
exec "$ici/libexec/git-core/git" "$@"
""", encoding="utf-8")
    (d / "bin" / "git").chmod(0o755)


def compiler_python(arbre: Path) -> None:
    """Un démarrage rapide dès la première fois, et aucun fichier ajouté ensuite dans le dossier du programme."""
    dossiers = [arbre / x for x in ("guilde", "bibliotheques", f"python/lib/python{PYTHON}") if (arbre / x).exists()]
    courir(python(), "-I", "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", "-s", arbre, *dossiers)


def indices_personnels() -> list[bytes]:
    """Ce qui trahirait la personne qui construit, lu sur ce PC (controle.py) : rien de tout cela n'est écrit ici."""
    return sorted({i.encode() for i in [*controle.de_ce_pc(RACINE), str(RACINE).lower()]})


def fouiller(arbre: Path) -> None:
    indices = indices_personnels()
    for f in arbre.rglob("*"):
        texte = str(f.relative_to(arbre)).lower().encode() + (b"\0" + f.read_bytes().lower() if f.is_file() and not f.is_symlink() else b"")
        if any(i in texte for i in indices):
            sys.exit(f"ARRÊT : {f.relative_to(arbre)} contient un nom, une adresse ou un dossier personnel. Rien n'a été empaqueté.")


def controler_source() -> bool:
    """Vrai : paquet d'essai, avec l'adresse et la clé d'un essai de mise à jour. Il ne porte jamais le nom d'un vrai paquet."""
    texte = (RACINE / SOURCE).read_text(encoding="utf-8")
    essai = re.search(r"^ESSAI = (True|False)$", texte, re.M)[1] == "True"
    vraie = (re.search(r'^SCHEMA = "https"$', texte, re.M) and "127.0.0.1" not in texte and "localhost" not in texte and "http://" not in texte
             and hashlib.sha256(texte.encode()).hexdigest() == (ICI / "mise-a-jour-source.sha256").read_text(encoding="ascii").split()[0])
    if not essai and not vraie:
        sys.exit(f"{SOURCE} n'est pas celui des vrais paquets (adresses ou clés changées). Si c'est voulu, refais construction/mise-a-jour-source.sha256.")
    return essai


ESSAI = controler_source()


def sortie(nom: str) -> Path:
    return SORTIE / (f"ESSAI-{nom}" if ESSAI else nom)


def preparer(genre: str, fen: Path | None) -> Path:
    """Tout ce que le paquet contiendra, dans un dossier."""
    systeme = "windows" if genre == "windows" else "linux"
    fen = fen or fenetre(systeme)
    dire(f"rassemble {genre}")
    arbre = vider(ARBRES / genre)
    guilde(arbre)
    bibliotheques(systeme, arbre / "bibliotheques")
    if systeme == "windows":
        python_windows(arbre)
        git_windows(arbre)
        shutil.copyfile(fen / f"{NOM}.exe", arbre / f"{PRODUIT}.exe")
        if (fen / "WebView2Loader.dll").exists():                      # construit avec les outils de Microsoft, il est déjà dans le programme
            shutil.copyfile(fen / "WebView2Loader.dll", arbre / "WebView2Loader.dll")
        longs = [x for f in arbre.rglob("*") if len(x := str(f.relative_to(arbre))) > CHEMIN_MAX]
        if longs:
            sys.exit(f"chemins trop longs pour Windows : {longs[:3]}")
    else:
        python_linux(arbre)
        shutil.copyfile(fen / NOM, arbre / NOM)
        (arbre / NOM).chmod(0o755)
    if genre == "appimage":
        git_linux(arbre)
    licences(arbre, systeme, avec_git=genre != "deb")
    (arbre / "paquet.json").write_text(json.dumps({"genre": genre, "version": VERSION}) + "\n", encoding="utf-8")
    compiler_python(arbre)
    fouiller(arbre)
    return arbre


# --- les trois paquets ---------------------------------------------------------------------------------

def fiche_de_menu(commande: str) -> str:
    """La même que celle que Guilde écrit pour l'AppImage (systeme._fiche)."""
    sys.path.insert(0, str(RACINE))
    from guilde import systeme
    return systeme._fiche(commande)


def finir(f: Path) -> Path:
    with open(f, "rb") as lu:
        empreinte = hashlib.file_digest(lu, "sha256").hexdigest()
    f.with_name(f.name + ".sha256").write_text(f"{empreinte}  {f.name}\n", encoding="ascii")
    dire(f"prêt : {f.relative_to(RACINE)} ({f.stat().st_size / 1e6:.0f} Mo)")
    return f


def appimage(fen: Path | None) -> Path:
    arbre = preparer("appimage", fen)
    shutil.copyfile(ICI / "AppRun", arbre / "AppRun")
    (arbre / "AppRun").chmod(0o755)
    (arbre / f"{NOM}.desktop").write_text(fiche_de_menu(NOM).replace(f'Exec="{NOM}"', f"Exec={NOM}"), encoding="utf-8")
    shutil.copyfile(RACINE / "guilde/web/statique/icone-512.png", arbre / f"{NOM}.png")
    (arbre / ".DirIcon").symlink_to(f"{NOM}.png")
    disque = CACHE / "appimage.squashfs"
    disque.unlink(missing_ok=True)
    courir("mksquashfs", arbre, disque, "-all-root", "-noappend", "-quiet", "-no-progress", "-no-xattrs", "-comp", "zstd", "-Xcompression-level", "19", "-b", "1M",
           env={k: v for k, v in os.environ.items() if k != "SOURCE_DATE_EPOCH"})
    f = sortie(f"{PRODUIT}.AppImage")
    with open(f, "wb") as s:
        s.write(telecharger("appimage").read_bytes())
        with open(disque, "rb") as e:
            shutil.copyfileobj(e, s)
    f.chmod(0o755)
    disque.unlink()
    return finir(f)


def glibc_demandee(programme: Path) -> str:
    """Un programme ne tourne que sur un Linux au moins aussi récent que celui où il a été fabriqué : le paquet le dit."""
    versions = {tuple(map(int, v.split(b"."))) for v in re.findall(rb"GLIBC_(\d+(?:\.\d+)+)", programme.read_bytes())}
    return ".".join(map(str, max(versions)))


def deb(fen: Path | None) -> Path:
    arbre = preparer("deb", fen)
    racine = vider(ARBRES / "deb-racine")
    (racine / "usr/lib").mkdir(parents=True)
    arbre.rename(racine / "usr/lib" / NOM)
    for d in ("usr/bin", "usr/share/applications", "usr/share/icons/hicolor/512x512/apps", f"usr/share/doc/{NOM}", "usr/share/polkit-1/actions", "DEBIAN"):
        (racine / d).mkdir(parents=True)
    (racine / "usr/bin" / NOM).symlink_to(f"../lib/{NOM}/{NOM}")
    (racine / "usr/share/applications" / f"{NOM}.desktop").write_text(fiche_de_menu(f"/usr/bin/{NOM}"), encoding="utf-8")
    shutil.copyfile(RACINE / "guilde/web/statique/icone-512.png", racine / "usr/share/icons/hicolor/512x512/apps" / f"{NOM}.png")
    (racine / f"usr/share/doc/{NOM}/copyright").symlink_to(f"../../../lib/{NOM}/licences/A-LIRE.txt")
    # Les mises à jour depuis l'application : le système demande le mot de passe, puis lance ceci, et rien d'autre.
    shutil.copyfile(ICI / "installer-mise-a-jour", racine / "usr/lib" / NOM / "installer-mise-a-jour")
    (racine / "usr/lib" / NOM / "installer-mise-a-jour").chmod(0o755)
    shutil.copyfile(ICI / f"io.github.{NOM}.policy", racine / "usr/share/polkit-1/actions" / f"io.github.{NOM}.policy")
    taille = sum(f.lstat().st_size for f in racine.rglob("*") if f.is_file()) // 1024
    glibc = glibc_demandee(racine / "usr/lib" / NOM / NOM)
    (racine / "DEBIAN/control").write_text(f"""Package: {NOM}
Version: {VERSION_DEB}
Architecture: amd64
Maintainer: {PRODUIT} <{NOM}@localhost>
Installed-Size: {taille}
Section: utils
Priority: optional
Depends: libc6 (>= {glibc}), libwebkit2gtk-4.1-0, libgtk-3-0t64 | libgtk-3-0, git, bubblewrap, python3
Recommends: libayatana-appindicator3-1, gnome-keyring | kwalletmanager, xdg-utils, pkexec | policykit-1
Description: Tes agents IA, sur ton PC
 Des agents qui travaillent ensemble sur ton ordinateur, avec des modèles
 téléchargés chez toi. Tes données restent sur ton PC.
""", encoding="utf-8")
    for f in racine.rglob("*"):
        if not f.is_symlink():
            f.chmod(0o755 if f.is_dir() or os.access(f, os.X_OK) else 0o644)
    f = sortie(f"{NOM}.deb")
    courir("dpkg-deb", "--root-owner-group", "-Zxz", "--build", racine, f, stdout=subprocess.DEVNULL)
    return finir(f)


def windows(fen: Path | None) -> Path:
    arbre = preparer("windows", fen)
    nsis = outil("nsis") / "usr"
    f = sortie(f"{PRODUIT}-installation.exe")
    taille = sum(x.stat().st_size for x in arbre.rglob("*") if x.is_file()) // 1024
    dire("compresse l'installateur (une à deux minutes)")
    courir(nsis / "bin" / "makensis", "-V2", "-WX", "-INPUTCHARSET", "UTF8", f"-DPRODUIT={PRODUIT}", f"-DVERSION={VERSION}", f"-DCHIFFRES={CHIFFRES}", f"-DTAILLE={taille}",
           f"-DDROITS=© 2026 {AUTEURS} · {LICENCE}",
           f"-DARBRE={arbre}", f"-DSORTIE={f}", f"-DICONE={RACINE / 'bureau/icons/icone.ico'}", ICI / "installateur.nsi",
           env={**os.environ, "NSISDIR": str(nsis / "share/nsis")})
    return finir(f)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("quoi", choices=["telecharger", "windows", "appimage", "deb", "tout"])
    p.add_argument("--fenetre", type=Path, help="dossier d'une fenêtre déjà compilée (GitHub Actions)")
    a = p.parse_args()
    if sys.platform != "linux":
        sys.exit("À lancer sous Linux : les trois paquets s'y fabriquent.")
    os.environ.setdefault("SOURCE_DATE_EPOCH", courir("git", "-C", RACINE, "log", "-1", "--format=%ct", capture_output=True, text=True).stdout.strip())
    os.umask(0o022)
    SORTIE.mkdir(exist_ok=True)
    if a.quoi == "telecharger":
        for n in [*COMPOSANTS["embarques"], *COMPOSANTS["outils"]]:
            telecharger(n)
        return
    for nom, faire in (("windows", windows), ("appimage", appimage), ("deb", deb)):
        if a.quoi in (nom, "tout"):
            faire(a.fenetre)


if __name__ == "__main__":
    main()
