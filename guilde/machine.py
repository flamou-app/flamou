"""Ce que ce PC peut faire tourner : mémoire, carte graphique, processeur, place sur le disque.

Tout est lu sur le PC. Les agents en connaissent l'essentiel (en_clair) : une IA en ligne choisie pour une conversation le reçoit donc. Une puce graphique intégrée au processeur ne compte pas comme une
carte : elle partage la mémoire du PC.

Windows : lu dans le registre et par l'API du système, essayé dans un Windows 11 jetable (docs/ESSAIS-WINDOWS.md). GUILDE_MACHINE (fichier JSON) remplace les mesures :
pour les essais, voir un autre PC que le sien.
"""

import functools
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import systeme

GO = 1 << 30
MARQUES = {"1002": "AMD", "1022": "AMD", "10de": "NVIDIA", "8086": "Intel"}
INTEGREE = re.compile(r"\b(U?HD|Iris|Iris Xe|Xe|Intel\(R\)) Graphics|Radeon(\(TM\))? (Graphics|Vega|\d{3}M\b)|Vega \d+ (Mobile )?Graphics", re.I)
CARTE_MINIMUM = 3 * GO           # en dessous, aucun modèle utile n'y tient : comme s'il n'y en avait pas
# Ce que le système et les autres logiciels gardent pour eux.
RESERVE_PC, RESERVE_CARTE = 5 * GO, 1 * GO

_fixe: dict | None = None


def _commande(*cmd: str) -> str:
    exe = systeme.programme(cmd[0])
    if exe is None:
        return ""
    try:
        r = systeme.courir([exe, *cmd[1:]], capture_output=True, text=True, timeout=10)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _carte(nom: str, marque: str, memoire: int, vram_libre: int | None = None) -> dict:
    integree = bool(INTEGREE.search(nom)) or memoire < CARTE_MINIMUM
    d = {"nom": " ".join(nom.split()), "marque": marque, "memoire": memoire, "integree": integree}
    if vram_libre is not None:
        d["vram_libre"] = vram_libre
    return d


# --- mémoire et processeur ------------------------------------------------------------------

def memoire() -> tuple[int, int]:
    """(totale, libre) en octets."""
    if systeme.WINDOWS:
        import ctypes

        class Etat(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong) for n in ("ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile",
                                                  "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")]
        e = Etat()
        e.dwLength = ctypes.sizeof(Etat)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e))
        return int(e.ullTotalPhys), int(e.ullAvailPhys)
    try:
        lu = dict(re.findall(r"^(\w+):\s+(\d+) kB", Path("/proc/meminfo").read_text(), re.M))
        return int(lu["MemTotal"]) * 1024, int(lu.get("MemAvailable", 0)) * 1024
    except (OSError, KeyError):
        total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        return total, 0


def processeur() -> tuple[str, int]:
    """(nom, cœurs)"""
    if systeme.WINDOWS:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                nom = str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
        except OSError:
            nom = platform.processor()
        return nom, os.cpu_count() or 1
    try:
        texte = Path("/proc/cpuinfo").read_text()
    except OSError:
        return platform.processor() or platform.machine(), os.cpu_count() or 1
    nom = re.search(r"^model name\s*:\s*(.+)$", texte, re.M)
    coeurs = set(re.findall(r"^physical id\s*:\s*(\d+)$.*?^core id\s*:\s*(\d+)$", texte, re.M | re.S))
    return nom.group(1).strip() if nom else platform.machine(), len(coeurs) or os.cpu_count() or 1


# --- cartes graphiques ------------------------------------------------------------------------

def _nvidia() -> list[dict]:
    out = []
    for ligne in _commande("nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits").splitlines():
        morceaux = [m.strip() for m in ligne.split(",")]
        if len(morceaux) >= 3 and morceaux[-1].isdigit() and morceaux[-2].isdigit():
            nom = ", ".join(morceaux[:-2]).strip()
            if nom:
                out.append(_carte(nom, "NVIDIA", int(morceaux[-2]) << 20, int(morceaux[-1]) << 20))
        elif len(morceaux) >= 2 and morceaux[-1].isdigit():
            nom = ", ".join(morceaux[:-1]).strip()
            if nom:
                out.append(_carte(nom, "NVIDIA", int(morceaux[-1]) << 20))
    return out


def _cartes_linux(racine: Path = Path("/sys/class/drm")) -> list[dict]:
    out, nvidia, vus = [], _nvidia(), set()
    for c in sorted(racine.glob("card[0-9]*")):
        d = c / "device"
        if "-" in c.name or not (d / "vendor").exists() or (ou := d.resolve()) in vus:
            continue
        vus.add(ou)
        marque = MARQUES.get(_lire(d / "vendor").removeprefix("0x"), "")
        if not marque or (marque == "NVIDIA" and nvidia):
            continue
        taille = next((int(v) for f in ("mem_info_vram_total", "tile0/physical_vram_size_bytes")
                       if (v := _lire(d / f)).isdigit()), 0) or _region(d / "resource")
        utilisee = _lire(d / "mem_info_vram_used")
        vram_libre = max(0, taille - int(utilisee)) if taille and utilisee.isdigit() else None
        out.append(_carte(_nom_pci(ou.name) or f"Carte {marque}", marque, taille, vram_libre=vram_libre))
    return nvidia + out


def _lire(f: Path) -> str:
    try:
        return f.read_text().strip()
    except (OSError, UnicodeDecodeError):
        return ""


def _region(f: Path) -> int:
    """La plus grande fenêtre de mémoire de la carte : toute sa mémoire quand « Resizable BAR » est activé."""
    tailles = [int(b, 16) - int(a, 16) + 1 for a, b in re.findall(r"^(0x\w+) (0x\w+) ", _lire(f), re.M) if int(b, 16)]
    return max(tailles, default=0)


def _nom_pci(adresse: str) -> str:
    champs = re.findall(r'"([^"]*)"', _commande("lspci", "-mm", "-s", adresse))
    if len(champs) < 3:
        return ""
    crochets = re.findall(r"\[([^\]]+)\]", champs[2])            # « Navi 22 [Radeon RX 6700 XT] »
    return crochets[-1] if crochets else champs[2]


def _cartes_windows() -> list[dict]:
    import winreg
    out = {}
    racine = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    for i in range(64):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{racine}\{i:04d}") as k:
                def valeur(nom):
                    try:
                        return winreg.QueryValueEx(k, nom)[0]
                    except OSError:
                        return None
                nom, materiel = str(valeur("DriverDesc") or ""), str(valeur("MatchingDeviceId") or "").lower()
                taille = valeur("HardwareInformation.qwMemorySize") or valeur("HardwareInformation.MemorySize") or 0
        except OSError:
            continue
        ven = re.search(r"ven_(\w{4})", materiel)
        if nom and ven and ven.group(1) in MARQUES:
            taille = int.from_bytes(taille, "little") if isinstance(taille, bytes) else int(taille)
            out[nom] = _carte(nom, MARQUES[ven.group(1)], taille)
    return list(out.values())


def cartes() -> list[dict]:
    if systeme.WINDOWS:
        trouvees = _cartes_windows()
    elif sys.platform.startswith("linux"):
        trouvees = _cartes_linux()
    else:
        trouvees = []
    return sorted(trouvees, key=lambda c: (c["integree"], -c["memoire"]))


# --- API graphiques, disque et plateforme -----------------------------------------------------

def plateforme() -> str:
    return {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")


def detecter_api_gpu() -> dict[str, bool]:
    """Détecte Vulkan, CUDA, ROCm et Metal sans commande lente ni droits d'administrateur."""
    plat = plateforme()
    metal = plat == "macos"
    cuda = bool(systeme.programme("nvidia-smi")) or (plat == "linux" and Path("/dev/nvidiactl").exists())
    rocm = plat == "linux" and (Path("/opt/rocm").is_dir() or Path("/dev/kfd").exists() or bool(systeme.programme("rocminfo")))
    if plat == "windows":
        sysroot = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        vulkan = (sysroot / "System32" / "vulkan-1.dll").exists() or bool(systeme.programme("vulkaninfo"))
    elif plat == "linux":
        libs = (
            Path("/usr/lib/x86_64-linux-gnu/libvulkan.so.1"),
            Path("/usr/lib/aarch64-linux-gnu/libvulkan.so.1"),
            Path("/usr/lib/libvulkan.so.1"),
            Path("/usr/lib64/libvulkan.so.1"),
        )
        vulkan = bool(systeme.programme("vulkaninfo")) or any(p.exists() for p in libs)
    else:
        vulkan = bool(systeme.programme("vulkaninfo"))
    return {"vulkan": vulkan, "cuda": cuda, "rocm": rocm, "metal": metal}


def _disque_type_linux(chemin: Path, mounts: Path = Path("/proc/mounts"), sys_block: Path = Path("/sys/block")) -> str:
    """Détermine « ssd », « hdd » ou « inconnu » à partir du périphérique monté."""
    try:
        cible = str(chemin.resolve())
        lignes = mounts.read_text(encoding="utf-8").splitlines()
    except OSError:
        return "inconnu"
    meilleur_point, dev = "", ""
    for ligne in lignes:
        parts = ligne.split()
        if len(parts) < 2:
            continue
        source, point = parts[0], parts[1].replace("\\040", " ")
        if cible == point or cible.startswith(point.rstrip("/") + "/") or point == "/":
            if len(point) >= len(meilleur_point):
                meilleur_point, dev = point, source
    if not dev.startswith("/dev/"):
        return "inconnu"
    try:
        nom = Path(dev).resolve().name
    except OSError:
        nom = Path(dev).name
    # Partition -> disque parent (nvme0n1p2 -> nvme0n1, sda2 -> sda, mmcblk0p1 -> mmcblk0)
    candidats = [nom]
    m_nvme = re.match(r"^(nvme\d+n\d+|mmcblk\d+)p\d+$", nom)
    if m_nvme:
        candidats.append(m_nvme.group(1))
    else:
        base = re.sub(r"\d+$", "", nom)
        if base and base != nom:
            candidats.append(base)
    for cand in candidats:
        rot = _lire(sys_block / cand / "queue" / "rotational")
        if rot == "0":
            return "ssd"
        if rot == "1":
            return "hdd"
    return "inconnu"


def disque_type(disque: Path) -> str:
    if plateforme() == "linux":
        return _disque_type_linux(disque)
    return "inconnu"


def _vram_libre_courante(carte: dict | None) -> int | None:
    """Relit la VRAM libre actuelle sur Linux (la valeur change en permanence)."""
    if carte is None or not sys.platform.startswith("linux"):
        return carte.get("vram_libre") if carte else None
    trouvees = _cartes_linux()
    for c in trouvees:
        if not c["integree"] and c.get("marque") == carte.get("marque") and c.get("memoire") == carte.get("memoire"):
            return c.get("vram_libre")
    return carte.get("vram_libre")


# --- l'ensemble -------------------------------------------------------------------------------

def analyser(disque: Path, relire: bool = False) -> dict:
    """disque : le dossier des modèles (il peut ne pas exister encore)."""
    global _fixe
    if _fixe is None or relire:
        nom, coeurs = processeur()
        _fixe = {"systeme": {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, "Linux"),
                 "plateforme": plateforme(),
                 "architecture": platform.machine(),
                 "processeur": nom, "coeurs": coeurs, "cartes": cartes(),
                 "api_gpu": detecter_api_gpu()}
    total, libre = memoire()
    while not disque.exists() and disque != disque.parent:
        disque = disque.parent
    d = {**_fixe, "memoire": total, "memoire_libre": libre, "disque_libre": shutil.disk_usage(disque).free,
         "disque_type": disque_type(disque),
         "mesure_le": time.strftime("%Y-%m-%dT%H:%M:%S")}
    simulee_vram = None
    if simulee := os.environ.get("GUILDE_MACHINE"):
        s = json.loads(Path(simulee).read_text(encoding="utf-8"))
        simulee_vram = s.get("vram_libre")
        d |= {**s, "simulee": True}
    carte = next((c for c in d["cartes"] if not c["integree"]), None)
    if carte is not None:
        vram_libre = carte.get("vram_libre")
        if vram_libre is None and simulee_vram is not None:
            vram_libre = simulee_vram
        elif not d.get("simulee"):
            vram_libre = _vram_libre_courante(carte)
        d["carte"] = {**carte, "vram_libre": vram_libre}
    else:
        d["carte"] = None
    d["utile"] = max(0, d["memoire"] - RESERVE_PC) + (max(0, d["carte"]["memoire"] - RESERVE_CARTE) if d["carte"] else 0)
    return d


def en_clair() -> str:
    """Le matériel en une ligne, pour les agents. Seulement ce qui ne change pas : la ligne est dans leurs consignes, gardées en cache."""
    return _en_clair(os.environ.get("GUILDE_MACHINE") or "")


@functools.lru_cache(maxsize=4)
def _en_clair(_simulee: str) -> str:
    try:
        d = analyser(Path.home())
    except Exception:  # noqa: BLE001 — une mesure ratée n'empêche pas un agent de travailler
        return ""
    c = d["carte"]
    if c:
        nom = c["nom"] if c["nom"].lower().startswith(c["marque"].lower()) else f"{c['marque']} {c['nom']}"
        carte = f"carte graphique {nom} avec {go(c['memoire'])} de mémoire vidéo"
    else:
        carte = "pas de carte graphique dédiée"
    return f"processeur {d['processeur']} ({d['coeurs']} cœurs), {go(d['memoire'])} de mémoire, {carte}"


def mesuree() -> bool:
    """L'analyse est déjà faite : la relire est immédiat."""
    return _fixe is not None


def besoin(octets: int) -> int:
    """Mémoire à prévoir pour un modèle dont on ne connaît que la taille : ses poids, le contexte de travail, une marge."""
    return int(octets * 1.1) + 2 * GO


def avis(machine: dict, memoire_voulue: int, octets: int = 0) -> dict:
    """Ce modèle tiendra-t-il ? {niveau: ok | lent | juste | non, texte}. octets : ce qu'il reste à télécharger."""
    utile, carte = machine["utile"], (machine["carte"] or {}).get("memoire", 0)
    if octets and octets + 5e9 > machine["disque_libre"]:
        return {"niveau": "non", "texte": f"Pas assez de place sur le disque : {taille(octets)} à recevoir, {taille(machine['disque_libre'])} libres."}
    if memoire_voulue > utile + RESERVE_PC // 2:
        return {"niveau": "non", "texte": f"Trop gros pour ce PC : il lui faut environ {go(memoire_voulue)} de mémoire, ce PC peut en donner {go(utile)}."}
    if memoire_voulue > utile:
        return {"niveau": "juste", "texte": f"Très juste : il lui faut environ {go(memoire_voulue)} de mémoire, ce PC peut en donner {go(utile)}. "
                                            "Le PC risque de ralentir."}
    if not carte:
        return {"niveau": "lent", "texte": "Il tiendra, mais sans carte graphique les réponses seront lentes : souvent plusieurs minutes pour "
                                           "le premier message."}
    return {"niveau": "ok", "texte": "Il tiendra sur ce PC." if memoire_voulue <= carte - RESERVE_CARTE else
            "Il tiendra sur ce PC, en partie dans la mémoire du PC : un peu plus lent que sur la carte seule."}


def go(octets: int) -> str:
    return f"{octets / GO:.0f} Go"


def taille(octets: int) -> str:
    return f"{octets / 1e9:.1f} Go".replace(".", ",") if octets >= 1e9 else f"{octets / 1e6:.0f} Mo"
