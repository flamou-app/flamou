"""Ce qui dépend du système (Windows, Linux) et de ce PC : lancer une commande, et ce qu'elle voit.

Une commande ou une application lancée pour un agent reçoit un environnement réduit : de quoi travailler (chemins,
langue, outils installés), jamais les clés et jetons rangés dans les variables du PC. Une variable de plus se choisit
(« transmettre » dans les réglages). Git y est privé des identifiants de ce PC et ne peut rien envoyer en ligne : la
seule sortie est projet_pr, où Guilde envoie elle-même la branche de l'agent.

Limite, écrite aussi dans SECURITY.md : retirer une variable ne cache pas un fichier. Une commande qui tourne avec les
droits de l'utilisateur peut encore lire ce qu'il peut lire ; seul le bac à sable (bac.py) l'en empêche.

Windows : simulé sous Linux (tests/test_windows.py) et essayé dans un Windows 11 jetable : docs/ESSAIS-WINDOWS.md.
"""

import base64
import html
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path

from .produit import PRODUIT

WINDOWS = sys.platform == "win32"

# Ce qui passe toujours. Le reste (clés, jetons, réglages de Guilde, agent SSH) reste chez Guilde.
_COMMUNES = {"PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LANGUAGE", "TZ", "TERM", "TMPDIR",
             # outils de développement installés à un endroit choisi
             "LD_LIBRARY_PATH", "JAVA_HOME", "ANDROID_HOME", "ANDROID_SDK_ROOT", "NVM_DIR", "NODE_PATH", "PYENV_ROOT",
             "GOPATH", "GOROOT", "CARGO_HOME", "RUSTUP_HOME", "CUDA_HOME", "CUDA_PATH", "XDG_DATA_DIRS", "XDG_CONFIG_DIRS",
             "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME",
             # réseau d'entreprise
             "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "NODE_EXTRA_CA_CERTS", "NO_PROXY",
             # Windows : sans elles, la plupart des programmes ne démarrent pas
             "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "USERNAME",
             "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
             "PROGRAMW6432", "COMMONPROGRAMFILES", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "OS",
             "ALLUSERSPROFILE", "PUBLIC", "COMPUTERNAME", "USERDOMAIN", "PSMODULEPATH"}
_RELAIS = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"}      # parfois avec un mot de passe : http://moi:secret@relais
# La session graphique ouverte : fenêtres, notifications, services de l'utilisateur.
_SESSION = {"DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS",
            "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE", "DESKTOP_SESSION"}

# Git dans une commande : aucun identifiant du PC, et tout envoi vers un hébergeur part vers une adresse qui n'existe
# pas. Écrits en dernier, ces réglages passent après ceux du PC et du dépôt, quelle que soit la façon d'écrire l'envoi.
NULLE_PART = "envoi-reserve-a-guilde"
_REGLAGES_GIT = [("credential.helper", ""), ("core.askPass", ""),
                 *((f"url.{NULLE_PART}://.pushInsteadOf", debut)
                   for debut in ("https://", "https://github.com/", "http://", "ssh://", "git://", "git@"))]
_SSH_SANS_CLE = ("ssh -F none -o BatchMode=yes -o IdentityAgent=none -o IdentitiesOnly=yes -o IdentityFile=none")


def env_minimal(transmettre=(), session: bool = False) -> dict:
    """L'environnement réduit ; transmettre : variables choisies en plus, par leur nom."""
    voulues = {str(v) for v in transmettre or ()}
    out = {}
    for k, v in os.environ.items():
        nom = k.upper()
        if (k in voulues or nom in _COMMUNES or nom.startswith("LC_") or (session and nom in _SESSION)
                or (nom in _RELAIS and "@" not in v)):
            out[k] = v
    return out


def env_outil(python: Path, env: dict) -> dict:
    """Pour lancer le Python d'un outil : sous Windows, le dossier de ce Python passe en tête du PATH, où msvc-runtime a posé les
    DLL Visual C++ qu'un PC neuf n'a pas (TensorFlow les cherche dans le PATH, pas à côté de python.exe)."""
    if WINDOWS:
        env = {**env, "PATH": str(python.parent) + os.pathsep + env.get("PATH", "")}
    return env


def env_git() -> dict:
    """Pour les commandes git de Guilde elle-même : les réglages git de l'utilisateur, rien de ses autres secrets."""
    return {**env_minimal(("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM", *_RELAIS,
                           *(r.lower() for r in _RELAIS))), "GIT_TERMINAL_PROMPT": "0"}


def env_commande(transmettre=(), session: bool = False) -> dict:
    """Pour une commande lancée par un agent."""
    env = {**env_minimal(transmettre, session), "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": _SSH_SANS_CLE,
           "GH_TOKEN": "aucun-compte-pour-les-agents",      # gh n'ira pas chercher celui du trousseau
           "GIT_CONFIG_COUNT": str(len(_REGLAGES_GIT))}
    for i, (cle, valeur) in enumerate(_REGLAGES_GIT):
        env |= {f"GIT_CONFIG_KEY_{i}": cle, f"GIT_CONFIG_VALUE_{i}": valeur}
    return env


# --- dossiers et programmes du PC -----------------------------------------------------

def dossier_programme() -> Path:
    """Là où le système veut qu'un programme range ce qu'il produit : données, modèles téléchargés."""
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Guilde"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Guilde"
    return _xdg("XDG_DATA_HOME", ".local/share") / "guilde"


def dossier_reglages() -> Path:
    """Réglages propres à ce PC (port, accès à distance, jetons des applications) : pas dans les données sauvegardées."""
    return dossier_programme() / "reglages" if WINDOWS or sys.platform == "darwin" else Path.home() / ".config" / "guilde"


def _xdg(variable: str, defaut: str) -> Path:
    v = os.environ.get(variable, "")
    return Path(v) if os.path.isabs(v) else Path.home() / defaut


def programme(*noms: str) -> str | None:
    """Chemin d'un programme installé, même quand le service a un PATH plus court que le terminal."""
    for nom in noms:
        if trouve := shutil.which(nom):
            return trouve
    if WINDOWS:
        ailleurs = [Path.home() / ".local" / "bin", Path(os.environ.get("APPDATA", "")) / "npm"]
    else:
        ailleurs = [Path.home() / ".local" / "bin", Path("/usr/local/bin"), Path("/opt/homebrew/bin"), Path("/snap/bin")]
    for d in ailleurs:
        for nom in noms:
            if trouve := shutil.which(nom, path=str(d)):
                return trouve
    return None


def claude_code(commande=None) -> str:
    """Le programme Claude Code : celui des réglages, sinon celui qu'on trouve sur ce PC."""
    return str(commande or "").strip() or programme("claude", "claude-code") or "claude"


class _Fuseau(tzinfo):
    """Le fuseau horaire du PC, heure d'été comprise, sans avoir à connaître son nom (Windows ne le donne pas)."""

    def _local(self, t: datetime) -> time.struct_time:
        return time.localtime(time.mktime((t.year, t.month, t.day, t.hour, t.minute, t.second, 0, 0, -1)))

    def utcoffset(self, t):
        return timedelta(seconds=(self._local(t) if t is not None else time.localtime()).tm_gmtoff)

    def dst(self, t):
        return timedelta(hours=1 if t is not None and self._local(t).tm_isdst > 0 else 0)

    def tzname(self, t):
        return (self._local(t) if t is not None else time.localtime()).tm_zone

    def fromutc(self, t):
        s = (t.replace(tzinfo=timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)) // timedelta(seconds=1)
        return datetime(*time.localtime(s)[:6], t.microsecond, self)


def fuseau() -> tzinfo:
    """GUILDE_FUSEAU (ex. America/Montreal), sinon celui du PC."""
    if nom := os.environ.get("GUILDE_FUSEAU", "").strip():
        from zoneinfo import ZoneInfo
        return ZoneInfo(nom)
    return _Fuseau()


def _registre(chemin: str, nom: str):
    """Une valeur du registre de l'utilisateur (Windows), ou None."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, chemin) as k:
            return winreg.QueryValueEx(k, nom)[0]
    except OSError:
        return None


def wsl_installe() -> bool:
    return bool(_registre(r"Software\Microsoft\Windows\CurrentVersion\Lxss", "DefaultDistribution"))


def bash(script: str) -> list[str]:
    if WINDOWS:
        raise ValueError("sous Windows, une commande sur le PC lui-même passe par PowerShell (systeme.powershell)")
    return ["bash", "-c", script]


# PowerShell : sortie en UTF-8, pas de barre de progression, et le code de sortie d'un échec plutôt que 0.
_PS_AVANT = ("$ProgressPreference = 'SilentlyContinue'; [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); "
             "$OutputEncoding = [Console]::OutputEncoding\n")
_PS_APRES = "\n$ok_ = $?; $code_ = $LASTEXITCODE; if (-not $ok_) { exit $(if ($code_) { $code_ } else { 1 }) }"
MAX_POWERSHELL = 12_000             # une ligne de commande Windows : 32 767 caractères, et le script y passe encodé


def powershell(script: str) -> list[str]:
    """Windows PowerShell 5.1, présent sur tout Windows 10 et 11. Le script passe encodé : aucun souci de guillemets."""
    if len(script) > MAX_POWERSHELL:
        raise ValueError(f"commande trop longue ({len(script)} caractères, au plus {MAX_POWERSHELL}) : écris-la dans un "
                         "fichier .ps1, puis lance ce fichier")
    code = base64.b64encode((_PS_AVANT + script + _PS_APRES).encode("utf-16-le")).decode()
    return ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", code]


def texte_powershell(erreurs: str) -> str:
    """PowerShell, lancé ainsi, écrit ses erreurs en XML (« CLIXML ») : on en garde le texte."""
    avant, marque, xml = erreurs.partition("#< CLIXML")
    if not marque:
        return erreurs
    morceaux = re.findall(r'<S S="(?:Error|Warning|Verbose|Debug|Information)">(.*?)</S>', xml, re.S)
    texte = re.sub(r"_x([0-9A-Fa-f]{4})_", lambda m: chr(int(m[1], 16)), html.unescape("".join(morceaux)))
    apres = xml.rpartition("</Objs>")[2]
    return (avant + texte + apres).replace("\r\n", "\n").strip("\n") + "\n"


def demarrer_service_utilisateur(nom: str) -> None:
    """Un service de l'utilisateur (systemd, Linux) déclaré dans les réglages : un modèle annexe, la vision. Windows n'a
    pas d'équivalent sans droits d'administrateur : c'est alors à l'utilisateur de lancer ce programme."""
    if WINDOWS:
        raise ValueError(f"le service « {nom} » ne démarre pas tout seul sous Windows : lance ce programme toi-même, ou "
                         f"retire « service » de ses réglages")
    courir(["systemctl", "--user", "start", nom], capture_output=True, timeout=30)


def en_administrateur(programme: str, arguments: str) -> bool:
    """Windows : lance un programme avec les droits d'administrateur. Windows affiche sa fenêtre d'autorisation, que
    l'utilisateur accepte ou refuse lui-même ; jamais contournée. Faux : refusée, ou rien n'a démarré."""
    import ctypes
    return ctypes.windll.shell32.ShellExecuteW(None, "runas", programme, arguments, None, 1) > 32


def dans_une_fenetre(programme: str, arguments: str) -> None:
    """Windows : un programme dans sa propre fenêtre, que l'utilisateur voit travailler."""
    subprocess.Popen(f'"{programme}" {arguments}', creationflags=subprocess.CREATE_NEW_CONSOLE, close_fds=True)


def _options(options: dict) -> dict:
    """Sous Windows, un programme lancé par une application sans terminal ouvrirait une fenêtre noire : jamais. Et ce qu'il
    écrit se lit en UTF-8 partout, quelle que soit la langue du PC."""
    if WINDOWS:
        options["creationflags"] = options.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
    if options.get("text"):
        options = {"encoding": "utf-8", "errors": "replace", **options}
    return options


# Windows : un programme .cmd ou .bat reçoit ses arguments par cmd.exe, qui y lit des commandes (« & », « | »…).
_DANGER_CMD = set('&|<>^%!"\r\n')


def _garde_cmd(cmd) -> None:
    if WINDOWS and isinstance(cmd, list) and cmd and str(cmd[0]).lower().endswith((".cmd", ".bat")):
        if any(_DANGER_CMD & set(str(a)) for a in cmd[1:]):
            raise ValueError(f"{Path(str(cmd[0])).name} est un script de cmd.exe : un de ses arguments y serait lu comme une "
                             "commande, il n'est pas lancé")


def courir(cmd: list, **options) -> subprocess.CompletedProcess:
    """subprocess.run, pour tous les programmes que Guilde lance elle-même."""
    _garde_cmd(cmd)
    return subprocess.run(cmd, **_options(options))


def demarrer(cmd: list, **options) -> subprocess.Popen:
    _garde_cmd(cmd)
    return subprocess.Popen(cmd, **_options(options))


def sans_cmd(chemin: str) -> list[str]:
    """Windows : un programme installé par npm est un claude.cmd, qui ferait passer ses arguments par cmd.exe. On lance
    plutôt Node avec le script du paquet, comme le ferait ce .cmd, sans cmd.exe."""
    if not (WINDOWS and chemin.lower().endswith((".cmd", ".bat"))):
        return [chemin]
    try:
        texte = Path(chemin).read_text(encoding="utf-8", errors="replace")
    except OSError:
        texte = ""
    script = re.search(r'"%(?:~)?dp0%\\?([^"%]+\.(?:js|cjs|mjs))"', texte, re.I)
    node = Path(chemin).parent / "node.exe"
    node = str(node) if node.exists() else shutil.which("node")
    if script and node and (js := Path(chemin).parent.joinpath(*script[1].split("\\"))).is_file():
        return [node, str(js)]
    raise ValueError(f"{Path(chemin).name} ne se lance pas sans risque sous Windows : installe la version officielle (.exe)")


def lancer(cmd: list[str], dossier: Path, delai: int, env: dict) -> tuple[int | None, str, str]:
    """(code, sortie, erreurs), sans clavier. Délai dépassé : code None, et tout ce qui a été lancé est arrêté."""
    p = demarrer(cmd, cwd=dossier, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                 stderr=subprocess.PIPE, text=True, start_new_session=not WINDOWS)
    try:
        sortie, erreurs = p.communicate(timeout=delai)
        return p.returncode, sortie, erreurs
    except subprocess.TimeoutExpired:
        arreter(p)
        try:
            sortie, erreurs = p.communicate(timeout=5)
        except subprocess.TimeoutExpired:        # un programme s'est détaché et garde la sortie ouverte
            sortie, erreurs = "", ""
        return None, sortie, erreurs


def arreter(p: subprocess.Popen) -> None:
    """Le programme et ceux qu'il a lancés."""
    if WINDOWS:
        courir(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
        return
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        p.kill()


# Carte graphique : réglages que l'utilisateur a pu poser pour que son pilote marche.
_CARTE = ("VK_ICD_FILENAMES", "VK_DRIVER_FILES", "VK_LAYER_PATH", "CUDA_VISIBLE_DEVICES", "HSA_OVERRIDE_GFX_VERSION",
          "GGML_VK_VISIBLE_DEVICES", "XDG_RUNTIME_DIR")


def demarrer_service(cmd: list[str], dossier: Path, journal: Path) -> subprocess.Popen:
    """Un programme qui reste en marche à côté de nous (le moteur local), sans fenêtre ; ce qu'il écrit va dans journal."""
    # Modèle en partie sur le processeur : un court message y est lu sur place. L'envoyer à la carte (dès 32 tokens par défaut)
    # oblige à y copier les experts : 1,6 s au lieu de 1,1 pour 60 tokens (mesuré ; aucun écart au-delà de 250).
    env = {"GGML_OP_OFFLOAD_MIN_BATCH": "128", **env_minimal(_CARTE)}
    if not WINDOWS:
        env["LD_LIBRARY_PATH"] = os.pathsep.join(x for x in (str(dossier), env.get("LD_LIBRARY_PATH", "")) if x)
    with open(journal, "wb") as sortie:
        return demarrer(cmd, cwd=dossier, env=env, stdin=subprocess.DEVNULL, stdout=sortie, stderr=subprocess.STDOUT,
                        start_new_session=not WINDOWS, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0)


def se_relancer(arguments: list[str]) -> int:
    """Ce programme repart de zéro. Windows ne sait pas se remplacer sur place : l'ancien attend le nouveau."""
    if WINDOWS:
        return subprocess.call([sys.executable, *arguments])
    os.execv(sys.executable, [sys.executable, *arguments])


def ouvrir_page(url: str) -> bool:
    """Ouvre une adresse dans le navigateur de l'utilisateur. Faux : pas de navigateur, ou pas d'écran."""
    import webbrowser
    try:
        return webbrowser.open(url)
    except (webbrowser.Error, OSError):
        return False


def montrer_fichier(fichier: Path) -> None:
    """Ouvre le dossier d'un fichier qui vient d'être téléchargé."""
    if fichier.is_file():
        try:
            if WINDOWS:
                demarrer(["explorer", "/select,", str(fichier)])
            else:
                demarrer(["xdg-open", str(fichier.parent)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass


def dossier_extension() -> Path:
    return Path(__file__).resolve().parent.parent / "extension"


def decouper_commande(ligne: str) -> list[str]:
    """Une commande écrite par l'utilisateur, en morceaux, sans passer par un terminal (Windows : les \\ restent)."""
    import shlex
    try:
        mots = shlex.split(ligne, posix=not WINDOWS)
    except ValueError:
        raise ValueError("commande illisible : il manque un guillemet") from None
    return [m[1:-1] if WINDOWS and len(m) > 1 and m[0] == m[-1] and m[0] in "\"'" else m for m in mots]


def demarrer_dialogue(cmd: list[str], env: dict) -> subprocess.Popen:
    """Un programme à qui on parle par son clavier et son écran (serveur d'outils), sans fenêtre, en octets."""
    if WINDOWS:
        env = {"PYTHONUTF8": "1", **env}     # sinon, écrit en Python, il répond dans l'ancien codage de Windows
    chemin = shutil.which(cmd[0], path=env.get("PATH")) or cmd[0]      # Windows : npx est en fait npx.cmd
    return demarrer([chemin, *cmd[1:]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    env=env, start_new_session=not WINDOWS)


def nom_du_processus(pid: int) -> str | None:
    """Le nom du programme qui tourne sous ce numéro (None : plus rien), pour ne jamais arrêter celui d'un autre."""
    try:
        if WINDOWS:
            r = courir(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=15)
            m = re.match(r'"([^"]+)","(\d+)"', r.stdout.strip())
            return m.group(1) if m and int(m.group(2)) == pid else None
        if sys.platform.startswith("linux"):
            if Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[-1].split()[0] == "Z":
                return None                  # fini, pas encore ramassé
            return os.path.basename(os.readlink(f"/proc/{pid}/exe").removesuffix(" (deleted)"))
        r = courir(["ps", "-p", str(pid), "-o", "comm="], capture_output=True, text=True, timeout=15)
        return os.path.basename(r.stdout.strip()) or None
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


def demander_arret(pid: int, force: bool = False) -> None:
    """Demande à un programme de s'arrêter proprement ; force : l'arrête."""
    if WINDOWS:
        courir(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
        return
    try:
        os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass


def noms_de_variables(valeur) -> list[str]:
    """« transmettre » d'un fichier de réglages : une liste de noms, rien d'autre."""
    return [str(v) for v in valeur or [] if re.fullmatch(r"\w+", str(v))] if isinstance(valeur, list) else []


# --- fichiers ------------------------------------------------------------------------------

# Windows refuse ces noms, quelle que soit leur extension, et ces signes. « : » y écrirait dans un recoin invisible du fichier.
_RESERVES = {"con", "prn", "aux", "nul", *(f"{n}{i}" for n in ("com", "lpt") for i in range(10))}
_INTERDITS = re.compile(r'[<>:"|?*\x00-\x1f]')


def nom_reserve(nom: str) -> bool:
    """Un nom d'agent, de salon, de fichier… que Windows ne saurait pas écrire. Refusé partout : les données changent de PC."""
    return nom.split(".")[0].strip().lower() in _RESERVES


def verifier_chemin(morceaux) -> None:
    """Avant d'écrire un fichier au nom choisi par un agent. Sous Windows seulement : ailleurs, ces noms sont permis."""
    for m in morceaux if WINDOWS else ():
        if _INTERDITS.search(m) or m.endswith((" ", ".")) or nom_reserve(m):
            raise ValueError(f"Windows n'accepte pas le nom « {m} » : sans < > : \" | ? *, ni point ou espace à la fin")


def effacer_dossier(dossier: Path, tant_pis: bool = False) -> None:
    """Efface un dossier et son contenu. Windows refuse d'effacer un fichier en lecture seule, et git en écrit beaucoup."""
    def insister(faire, chemin, erreur):
        if WINDOWS and isinstance(erreur, PermissionError):
            try:
                os.chmod(chemin, stat.S_IWRITE)
                return faire(chemin)
            except OSError as e:
                erreur = e
        if not tant_pis:
            raise erreur
    shutil.rmtree(dossier, onexc=insister)


def remplacer(source: Path, cible: Path) -> None:
    """Renomme en remplaçant. Sous Windows, un antivirus ou un lecteur qui tient le fichier fait échouer : on réessaie."""
    for attente in (0.02, 0.05, 0.1, 0.2, 0.5, 1.0) if WINDOWS else ():
        try:
            return os.replace(source, cible)
        except PermissionError:
            time.sleep(attente)
    os.replace(source, cible)


def lier_dossier(lien: Path, cible: Path) -> None:
    """Un dossier visible à un second endroit. Windows réserve les vrais liens aux administrateurs : une jonction y suffit."""
    if WINDOWS:
        import _winapi
        _winapi.CreateJunction(str(cible), str(lien))
    else:
        lien.symlink_to(cible, target_is_directory=True)


def est_lien(chemin: Path) -> bool:
    return chemin.is_symlink() or chemin.is_junction()


def verrouiller(f, bloquant: bool = True) -> None:
    """Verrou entre programmes sur un fichier ouvert ; BlockingIOError s'il est pris et qu'on n'attend pas."""
    if not WINDOWS:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX | (0 if bloquant else fcntl.LOCK_NB))
        return
    import msvcrt
    while True:
        f.seek(0)
        try:
            return msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as e:
            if not bloquant:
                raise BlockingIOError("déjà pris") from e
            time.sleep(0.05)


def deverrouiller(f) -> None:
    if not WINDOWS:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_UN)
        return
    import msvcrt
    f.seek(0)
    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def graver_dossier(dossier: Path) -> None:
    """Après un renommage, oblige le disque à le noter (Windows ne sait pas ouvrir un dossier, et n'en a pas besoin)."""
    if WINDOWS:
        return
    d = os.open(dossier, os.O_RDONLY)
    try:
        os.fsync(d)
    finally:
        os.close(d)


# --- application de bureau --------------------------------------------------------------------

DISCRET = "--discret"                 # ouverte avec le PC : dans la zone de notification, sans fenêtre
_DEMARRAGE = r"Software\Microsoft\Windows\CurrentVersion\Run"
_REFUSES = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"      # coupé depuis les réglages de Windows


def programme_de_bureau() -> str:
    """Le fichier à lancer pour ouvrir l'application. Donné par la fenêtre ; vide quand Guilde tourne sans elle."""
    return os.environ.get("GUILDE_APPLICATION", "")


def _fiche_de_demarrage() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config") / "autostart" / f"{PRODUIT.lower()}.desktop"


def demarre_avec_le_pc() -> bool:
    if WINDOWS:
        coupe = _registre(_REFUSES, PRODUIT)
        return bool(_registre(_DEMARRAGE, PRODUIT)) and not (coupe and coupe[0] & 1)
    return _fiche_de_demarrage().exists()


def regler_demarrage(programme_: str | None) -> None:
    """Ouvre l'application avec la session de l'utilisateur ; None : ne l'ouvre plus. Ni administrateur, ni service."""
    if WINDOWS:
        import winreg
        for chemin in (_DEMARRAGE, _REFUSES):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, chemin, 0, winreg.KEY_SET_VALUE) as k:
                    winreg.DeleteValue(k, PRODUIT)
            except OSError:
                pass
        if programme_:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _DEMARRAGE) as k:
                winreg.SetValueEx(k, PRODUIT, 0, winreg.REG_SZ, f'"{programme_}" {DISCRET}')
        return
    f = _fiche_de_demarrage()
    f.unlink(missing_ok=True)
    if programme_:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(_fiche(programme_, DISCRET), encoding="utf-8")


def rafraichir_demarrage() -> None:
    """Le programme a changé de place : le démarrage avec le PC le suit."""
    if programme_de_bureau() and demarre_avec_le_pc():
        regler_demarrage(a_ouvrir_avec_le_pc())


def a_ouvrir_avec_le_pc() -> str:
    """AppImage : la copie rangée chez nous, le fichier téléchargé peut disparaître. Sinon, le programme installé."""
    return str(chez_soi()) if not WINDOWS and chez_soi().exists() else programme_de_bureau()


def _fiche(programme_: str, options: str = "") -> str:
    """Une entrée de menu Linux. Le chemin est cité comme le demande la norme : espaces, accents et signes compris."""
    cite = re.sub(r'(["`$\\\\])', r"\\\1", str(programme_)).replace("\\", "\\\\").replace("%", "%%")
    return (f'[Desktop Entry]\nType=Application\nName={PRODUIT}\nComment=Tes agents IA, sur ton PC\nComment[en]=Your AI agents, on your PC\n'
            f'Comment[es]=Tus agentes de IA, en tu PC\nExec="{cite}"{" " + options if options else ""}\nTryExec={programme_}\n'
            f'Icon={PRODUIT.lower()}\nTerminal=false\nCategories=Utility;\nStartupWMClass={PRODUIT.lower()}\n')


def chez_soi() -> Path:
    """AppImage : la copie que le menu ouvre. Le fichier téléchargé peut alors être effacé."""
    return dossier_programme() / "application" / f"{PRODUIT}.AppImage"


def _dans_le_menu() -> tuple[Path, Path]:
    partage = _xdg("XDG_DATA_HOME", ".local/share")
    return (partage / "applications" / f"{PRODUIT.lower()}.desktop", partage / "icons/hicolor/512x512/apps" / f"{PRODUIT.lower()}.png")


def _ordre(version: str) -> tuple:
    from . import signature
    try:
        return signature.ordre(version)
    except signature.Refusee:                    # écrit par une toute première version, ou abîmé : plus ancien que tout
        return ()


def installer_dans_le_menu(version: str, icone: Path) -> None:
    """AppImage ouverte : elle se range chez l'utilisateur, avec son entrée de menu. Une plus récente remplace l'ancienne."""
    ici, copie = Path(os.environ.get("APPIMAGE", "")), chez_soi()
    note = copie.with_name("version")
    if not ici.is_file():
        return
    installee = note.read_text(encoding="utf-8") if note.exists() and copie.exists() else ""
    if ici.resolve() != copie.resolve() and (not installee or _ordre(version) >= _ordre(installee)):
        copie.parent.mkdir(parents=True, exist_ok=True)
        neuf = copie.with_name(".neuf")
        shutil.copyfile(ici, neuf)
        neuf.chmod(0o755)
        remplacer(neuf, copie)
        note.write_text(version, encoding="utf-8")
    elif ici.resolve() == copie.resolve() and version != installee:      # elle vient de se mettre à jour sur place
        note.write_text(version, encoding="utf-8")
    menu, image = _dans_le_menu()
    image.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(icone, image)
    menu.parent.mkdir(parents=True, exist_ok=True)
    menu.write_text(_fiche(copie), encoding="utf-8")


def _bureau() -> Path | None:
    """Le dossier « Bureau » de l'utilisateur, dans sa langue. None : il n'en a pas (Linux seulement, Windows a son installateur)."""
    if WINDOWS or not shutil.which("xdg-user-dir"):
        return None
    try:
        lu = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    d = Path(lu) if lu else None
    return d if d and d.is_absolute() and d.is_dir() and d != Path.home() else None      # le dossier personnel : bureau désactivé


def raccourci_sur_le_bureau() -> bool | None:
    """None : ce PC n'a pas de bureau où le poser."""
    d = _bureau()
    return None if d is None else (d / f"{PRODUIT.lower()}.desktop").exists()


def regler_raccourci(programme_: str | None) -> None:
    """Pose l'icône sur le bureau ; None : la retire."""
    d = _bureau()
    if d is None:
        return
    f = d / f"{PRODUIT.lower()}.desktop"
    f.unlink(missing_ok=True)
    if not programme_:
        return
    f.write_text(_fiche(programme_), encoding="utf-8")
    f.chmod(0o755)
    if shutil.which("gio"):                          # sans cet accord, Ubuntu demande un clic droit › « Autoriser le lancement »
        try:
            subprocess.run(["gio", "set", str(f), "metadata::trusted", "true"], capture_output=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            pass


def retirer_du_menu() -> None:
    for f in _dans_le_menu():
        f.unlink(missing_ok=True)
    effacer_dossier(chez_soi().parent, tant_pis=True)
