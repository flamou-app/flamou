"""La barre rapide : le raccourci clavier global qui l'ouvre depuis n'importe quelle application (docs/BARRE.md).

Ici, tout ce qui se décide sans fenêtre : lire une combinaison de touches, savoir si elle est déjà prise, retenir l'état que la
fenêtre annonce. Poser le raccourci et ouvrir la barre se font dans bureau/src/barre.rs.

GNOME accepte sans rien dire un raccourci déjà pris, puis ne l'active jamais : c'est donc à nous de regarder avant.
"""

import os
import re
import secrets
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import systeme

MODIFS = ("ctrl", "alt", "maj", "super")
PAR_DEFAUT = "ctrl+alt+f"
DEFAUTS = {"barre_rapide": PAR_DEFAUT, "montre": "ctrl+alt+m"}      # « Montre-moi » (docs/MONTRE.md) a le sien, posé de la même façon
D_OFFICE = ("barre_rapide",)                # active sans rien régler ; le premier lancement l'annonce (guilde/bienvenue.py)
PROPOSITIONS = ("ctrl+alt+f", "ctrl+alt+space", "super+j", "ctrl+alt+j", "ctrl+maj+space", "ctrl+alt+m", "ctrl+alt+g")
ETATS = ("attente", "pret", "refuse", "pris", "indisponible", "erreur")      # ce que la fenêtre peut annoncer
MOYENS = ("portail", "x11", "windows")
IDENT = "flamou-"                           # début du nom de nos raccourcis chez GNOME (barre.rs) : les nôtres ne sont pas un conflit

_ALIAS = {"control": "ctrl", "primary": "ctrl", "ctl": "ctrl", "shift": "maj", "mod1": "alt", "option": "alt", "meta": "super", "mod4": "super",
          "logo": "super", "win": "super", "cmd": "super", "espace": "space"}
_TOUCHE = re.compile(r"[a-z0-9]|f([1-9]|1[0-2])|space")
_ACCEL = re.compile(r"((?:<[A-Za-z0-9_]+>)+)([A-Za-z0-9_]+)")


def normaliser(combo: str) -> str:
    """« Ctrl + Alt + F » donne « ctrl+alt+f ». Refuse ce qui gênerait les autres applications (une lettre seule, Ctrl+C…)."""
    morceaux = [_ALIAS.get(m, m) for m in (x.strip().lower() for x in str(combo or "").split("+"))]
    modifs = {m for m in morceaux if m in MODIFS}
    touches = [m for m in morceaux if m not in MODIFS]
    if len(touches) != 1 or not _TOUCHE.fullmatch(touches[0]):
        raise ValueError("raccourci : une lettre, un chiffre, Espace ou F1 à F12, avec Ctrl, Alt, Maj ou Super")
    if not ("super" in modifs or len(modifs) >= 2) or modifs == {"alt", "maj"}:
        raise ValueError("raccourci : il faut au moins deux touches parmi Ctrl, Alt et Maj (dont Ctrl), ou la touche Super")
    return "+".join([m for m in MODIFS if m in modifs] + touches)


def depuis_accel(texte: str) -> str | None:
    """« <Primary><Alt>space » (GNOME) donne « ctrl+alt+space ». None : une touche que nous ne proposons pas."""
    if not (r := _ACCEL.search(texte or "")):
        return None
    modifs = {_ALIAS.get(m.lower(), m.lower()) for m in re.findall(r"<(\w+)>", r[1])}
    if not modifs <= set(MODIFS):
        return None
    return "+".join([m for m in MODIFS if m in modifs] + [r[2].lower()])


# --- qui se sert déjà de ces touches ? (GNOME) -------------------------------------------------------------------

def _gsettings(*args: str) -> str:
    try:
        r = systeme.courir(["gsettings", *args], capture_output=True, text=True, timeout=5)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def _nom_application(ident: str) -> str:
    """Le nom affiché dans le menu, d'après la fiche .desktop de l'application."""
    if not re.fullmatch(r"[\w.-]+", ident):
        return ident
    dossiers = [os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share"),
                *(os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")]
    for d in dossiers:
        try:
            for ligne in (Path(d) / "applications" / f"{ident}.desktop").read_text(encoding="utf-8", errors="replace").splitlines():
                if ligne.startswith("Name="):
                    return ligne[5:].strip()[:60] or ident
        except OSError:
            continue
    return ident


def prises_gnome(lire=_gsettings) -> dict[str, str]:
    """{combinaison: qui s'en sert}. Lecture seule. Vide ailleurs que sous GNOME : rien n'est alors connu d'avance."""
    prises: dict[str, str] = {}
    if lire is _gsettings and (systeme.WINDOWS or "GNOME" not in os.environ.get("XDG_CURRENT_DESKTOP", "GNOME").upper()):
        return prises

    def noter(texte: str, qui: str) -> None:
        for accel in re.findall(r"'((?:<[A-Za-z0-9_]+>)+[A-Za-z0-9_]+)'", texte):
            if combo := depuis_accel(accel):
                prises.setdefault(combo, qui)

    for ligne in lire("list-recursively").splitlines():
        schema, _, reste = ligne.partition(" ")
        if schema.startswith(("org.gnome.", "org.freedesktop.ibus.")) and "<" in reste:
            noter(reste, "GNOME")
    base = "org.gnome.settings-daemon.global-shortcuts"
    for ident in re.findall(r"'([^']+)'", lire("get", base, "applications")):
        chemin = "/" + base.replace(".", "/") + f"/{ident}/"
        texte = lire("get", f"{base}.application:{chemin}", "shortcuts")
        if f"'{IDENT}" not in texte:
            noter(texte, _nom_application(ident))
    touches = "org.gnome.settings-daemon.plugins.media-keys"
    for chemin in re.findall(r"'(/[^']+/)'", lire("get", touches, "custom-keybindings")):
        nom = lire("get", f"{touches}.custom-keybinding:{chemin}", "name").strip().strip("'")
        noter(lire("get", f"{touches}.custom-keybinding:{chemin}", "binding"), nom[:60] or "GNOME")
    return prises


def libres(prises: dict[str, str], sauf: str = "") -> list[str]:
    return [p for p in PROPOSITIONS if p not in prises and p != sauf][:3]


def au_depart() -> str:
    """Le raccourci à proposer sur un PC neuf : celui d'origine, ou le premier libre si une autre application s'en sert."""
    prises = prises_gnome()
    return PAR_DEFAUT if PAR_DEFAUT not in prises else next(iter(libres(prises)), PAR_DEFAUT)


def lisible(combo: str, langue: str = "fr") -> str:
    noms = {"ctrl": "Ctrl", "alt": "Alt", "maj": "Shift" if langue == "en" else "Maj", "super": "Super", "space": "Space" if langue == "en" else "Espace"}
    return "+".join(noms.get(m, m.upper()) for m in combo.split("+") if m)


# --- ce que la fenêtre annonce ------------------------------------------------------------------------------------

@dataclass
class Barre:
    """L'état partagé entre l'interface et la fenêtre. rev change à chaque réglage : la fenêtre attend qu'il change."""
    rev: str = field(default_factory=lambda: secrets.token_hex(6))
    ouvrir: int = 0                         # demandes d'ouverture venues d'ailleurs (« flamou --barre », bouton Essayer)
    fenetres: int = 0                       # fenêtres de bureau reliées en ce moment
    vue: float = 0.0                        # dernière fois que l'une d'elles nous a parlé
    etat: str = ""
    moyen: str = ""
    effectif: str = ""                      # la combinaison vraiment posée (GNOME laisse la changer)
    appui: int = 0                          # quand le raccourci a servi pour la dernière fois, en secondes
    commande: str = ""                      # à lier à la main quand aucun raccourci global n'est possible

    def bouger(self) -> None:
        self.rev = secrets.token_hex(6)

    def noter(self, d: dict) -> None:
        """Ce que la fenêtre dit d'elle. Rien n'est recopié sans être vérifié : ces textes s'affichent dans l'interface."""
        self.vue = time.time()
        if d.get("etat") in ETATS:
            self.etat = d["etat"]
        elif d.get("etat") == "":
            self.etat = ""
        if d.get("moyen") in MOYENS:
            self.moyen = d["moyen"]
        if isinstance(d.get("effectif"), str):
            brut = d["effectif"]
            self.effectif = depuis_accel(brut) or ""
            if not self.effectif:
                try:
                    self.effectif = normaliser(brut)
                except ValueError:
                    self.effectif = ""
        if isinstance(d.get("appui"), int) and not isinstance(d["appui"], bool):
            self.appui = max(self.appui, d["appui"])
        if isinstance(d.get("commande"), str) and d["commande"].isprintable():
            self.commande = d["commande"][:400]

    def reliee(self) -> bool:
        return self.fenetres > 0 or time.time() - self.vue < 6      # entre deux attentes, elle revient tout de suite
