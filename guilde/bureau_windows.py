"""Le bureau sous Windows : Microsoft UI Automation (UIA), derrière la même interface que l'accessibilité de Linux.

bureau.py parle à un « bus » à la façon d'AT-SPI (Name, GetRoleName, GetState, GetChildren, Action, EditableText…).
BusUIA répond à ces mêmes questions avec UIA : l'arbre des ControlType et des Name, et les motifs Invoke, Value,
Toggle, ExpandCollapse, SelectionItem, Scroll, RangeValue, ScrollItem et Text. Les rôles UIA deviennent les rôles
d'AT-SPI (bouton → « push button », champ → « text », mot de passe → « password text »…) : les garde-fous
(bureau_garde.py) et les tâches enregistrées sont donc les mêmes sous Linux et sous Windows.

UIA passe par comtypes (client COM pur Python, licence MIT), le seul moyen simple d'appeler UIAutomationCore.dll sans
écrire ses tables de fonctions à la main. Toute l'automatisation tourne dans un seul fil, en COM multithread : les
outils des agents peuvent l'appeler de n'importe quel fil. Le mode pilote (vraie souris, vrai clavier) passe par
SendInput, la capture d'écran par Pillow (ImageGrab, API Windows).
"""
from __future__ import annotations

from concurrent.futures import Future
import ctypes
import gc
import io
import queue
import sys
import threading
import time
import weakref

from .bureau_pilote import Pilote

# Identifiants UIA (UIAutomationClient.h).
INVOKE, VALEUR, PLAGE, DEFILEMENT, DEPLIER, SELECTION, TEXTE, BASCULE, MONTRER = (
    10000, 10002, 10003, 10004, 10005, 10010, 10014, 10015, 10017)
EST_DIALOGUE = 30174                     # UIA_IsDialogPropertyId (Windows 10 1809 et plus)
FENETRE, EDITION, DOCUMENT = 50032, 50004, 50030
# ControlType → rôle AT-SPI. Les rôles « transparents » de bureau.py (panel, grouping, unknown…) ne sont pas listés :
# on descend dedans.
ROLES = {50000: "push button", 50001: "calendar", 50002: "check box", 50003: "combo box", 50004: "text", 50005: "link",
         50006: "image", 50007: "list item", 50008: "list", 50009: "menu", 50010: "menu bar", 50011: "menu item",
         50012: "progress bar", 50013: "radio button", 50014: "scroll bar", 50015: "slider", 50016: "spin button",
         50017: "status bar", 50018: "page tab list", 50019: "page tab", 50020: "label", 50021: "tool bar",
         50022: "tool tip", 50023: "tree", 50024: "tree item", 50025: "unknown", 50026: "grouping", 50027: "unknown",
         50028: "table", 50029: "table row", 50030: "document text", 50031: "push button", 50032: "frame",
         50033: "panel", 50034: "header", 50035: "column header", 50036: "table", 50037: "unknown", 50038: "separator",
         50039: "unknown", 50040: "tool bar"}
REGISTRE = "org.a11y.atspi.Registry"
PROPRIETES = {"rid": 30000, "pid": 30002, "type": 30003, "nom": 30005, "focus": 30008, "actif": 30010, "mdp": 30019,
              "cache": 30022, "valeur": 30043, "lecture_seule": 30046, "bascule_ok": 30041, "bascule": 30086,
              "selection_ok": 30036, "selection": 30079, "dialogue": EST_DIALOGUE}
CADRES = ("applicationframehost",)       # applications du Store : la fenêtre appartient à un hôte, pas à l'application


class _UIA:
    """UIAutomationCore.dll par comtypes. Créé dans le fil de BusUIA."""

    def __init__(self):
        import comtypes.client
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as U
        self.a = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
        self.marcheur = self.a.ControlViewWalker
        # Une seule demande par liste d'enfants, avec tout ce que bureau.py veut savoir de chacun (sinon une dizaine
        # d'allers-retours entre processus par élément : 1,2 s pour lire la calculatrice, 2 à 3 s par appui).
        self.demande = self.a.CreateCacheRequest()
        self.props = dict(PROPRIETES)
        for nom, n in PROPRIETES.items():
            try:
                self.demande.AddProperty(n)
            except Exception:  # noqa: BLE001 — propriété inconnue de ce Windows (IsDialog avant 1809)
                del self.props[nom]
        self.condition = self.a.ControlViewCondition
        self.arbre = self.a.CreateCacheRequest()          # pareil, pour toute une fenêtre d'un coup
        for n in self.props.values():
            self.arbre.AddProperty(n)
        self.arbre.TreeScope = 7                           # TreeScope_Subtree
        self.arbre.TreeFilter = self.condition
        self.interfaces = {INVOKE: U.IUIAutomationInvokePattern, VALEUR: U.IUIAutomationValuePattern,
                           PLAGE: U.IUIAutomationRangeValuePattern, DEFILEMENT: U.IUIAutomationScrollPattern,
                           DEPLIER: U.IUIAutomationExpandCollapsePattern, SELECTION: U.IUIAutomationSelectionItemPattern,
                           TEXTE: U.IUIAutomationTextPattern, BASCULE: U.IUIAutomationTogglePattern,
                           MONTRER: U.IUIAutomationScrollItemPattern}

    def fermer(self) -> None:
        """Libère les pointeurs COM sur le fil qui les a créés, avant CoUninitialize."""
        self.interfaces.clear()
        self.a = self.marcheur = self.demande = self.condition = self.arbre = None

    def racine(self):
        return self.a.GetRootElement()

    def enfants(self, e, cache: bool = False) -> list[tuple]:
        """Les enfants (vue des contrôles) et leurs propriétés, en un seul appel. cache : e vient d'un sous-arbre déjà
        lu (sous_arbre), ses enfants sont dans ce processus."""
        t = e.GetCachedChildren() if cache else e.FindAllBuildCache(2, self.condition, self.demande)   # Children
        out = []
        for i in range(t.Length if t else 0):
            c = t.GetElement(i)
            out.append((c, {nom: c.GetCachedPropertyValue(n) for nom, n in self.props.items()}))
        return out

    def sous_arbre(self, e):
        """Toute la fenêtre en un seul aller-retour : ses descendants se lisent ensuite sans quitter ce processus."""
        return e.BuildUpdatedCache(self.arbre)

    def motif(self, e, n: int):
        p = e.GetCurrentPattern(n)
        return p.QueryInterface(self.interfaces[n]) if p else None

    @staticmethod
    def processus(pid: int) -> str:
        """Le nom du programme (sans .exe) d'un processus."""
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)            # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ""
        try:
            buf, n = ctypes.create_unicode_buffer(1024), ctypes.c_ulong(1024)
            ok = k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
            return buf.value.rsplit("\\", 1)[-1].rsplit(".", 1)[0] if ok else ""
        finally:
            k.CloseHandle(h)


def _co_initialiser() -> bool:
    """Initialise COM en multithread (MTA) sur le fil courant ; renvoie True si CoUninitialize() sera dû."""
    if not hasattr(sys, "coinit_flags"):
        sys.coinit_flags = 0                             # COINIT_MULTITHREADED
    ole32 = ctypes.windll.ole32
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    ole32.CoInitializeEx.restype = ctypes.c_long
    hr = ole32.CoInitializeEx(None, 0)
    # S_OK (0) ou S_FALSE (1) : équilibrer par CoUninitialize() ; RPC_E_CHANGED_MODE : ne pas désinitialiser.
    return hr in (0, 1)


def _co_deinitialiser() -> None:
    ctypes.windll.ole32.CoUninitialize()


class _FilCOM:
    """Un seul fil dédié à UIA (COM multithread) : crée, utilise et libère tous les pointeurs COM sur ce fil.

    Ne conserve aucune référence à BusUIA : weakref.finalize(bus, _FilCOM.fermer, fil) libère ainsi les objets COM
    sur le fil qui les a créés avant CoUninitialize(), évitant un Release() de comtypes sur le fil principal lors du GC.
    """

    def __init__(self, fabrique=_UIA, co_init=_co_initialiser, co_uninit=_co_deinitialiser):
        self._fabrique = fabrique
        self._co_init = co_init
        self._co_uninit = co_uninit
        self.uia = None
        self.els: dict[str, object] = {}
        self._file: queue.Queue = queue.Queue()
        self._verrou = threading.Lock()
        self._ferme = False
        self._fil = threading.Thread(target=self._boucle, name="uia", daemon=True)
        self._fil.start()

    def _boucle(self) -> None:
        coinit = False
        try:
            coinit = bool(self._co_init())
            while True:
                tache = self._file.get()
                if tache is None:
                    break
                f, a, fut = tache
                try:
                    if self.uia is None:
                        self.uia = self._fabrique()
                    fut.set_result(f(*a))
                except BaseException as exc:
                    fut.set_exception(exc)
                finally:
                    # Ne garder aucune référence à BusUIA (méthode liée f) en attendant la prochaine tâche.
                    tache = f = a = fut = None
        finally:
            self.els.clear()
            if self.uia is not None:
                if hasattr(self.uia, "fermer"):
                    try:
                        self.uia.fermer()
                    except Exception:  # noqa: BLE001
                        pass
                self.uia = None
            try:
                gc.collect()
            except Exception:  # noqa: BLE001
                pass
            if coinit:
                try:
                    self._co_uninit()
                except Exception:  # noqa: BLE001
                    pass

    def executer(self, f, *a, delai: float = 20.0):
        with self._verrou:
            if self._ferme:
                raise OSError("bureau : bus UIA fermé")
            fut: Future = Future()
            self._file.put((f, a, fut))
        return fut.result(timeout=delai)

    def fermer(self, delai: float = 5.0) -> None:
        with self._verrou:
            if self._ferme:
                return
            self._ferme = True
            self._file.put(None)
        if self._fil.is_alive() and threading.current_thread() is not self._fil:
            self._fil.join(timeout=delai)


class BusUIA:
    """Le bus de bureau.py, avec UIA. uia : un faux pour les tests (même interface que _UIA)."""

    def __init__(self, uia=None, _fil_fabrique=_FilCOM):
        self._faux_uia = uia
        self._fil_fabrique = _fil_fabrique
        self._fil: _FilCOM | None = None
        self._finaliseur: weakref.finalize | None = None
        self._els: dict[str, object] = {}                # identifiant d'exécution UIA → élément
        self._props: dict[str, dict] = {}                # → ses propriétés, lues avec la liste de ses frères
        self._caches: set[str] = set()                   # éléments lus avec le sous-arbre de leur fenêtre
        self._hauts: set[str] = set()                    # fenêtres de premier niveau
        self._apps: dict[str, list[str]] = {}            # nom de l'application → ses fenêtres

    @property
    def _uia(self):
        return self._faux_uia if self._faux_uia is not None else (self._fil.uia if self._fil is not None else None)

    def fermer(self) -> None:
        """Arrête le fil COM et libère proprement les pointeurs UIA sur ce fil."""
        if self._finaliseur is not None:
            self._finaliseur()
            self._finaliseur = None
        elif self._fil is not None:
            self._fil.fermer()
        self._fil = None
        self._els = {}

    def __enter__(self) -> BusUIA:
        return self

    def __exit__(self, *_exc) -> None:
        self.fermer()

    # --- un seul fil pour UIA ---
    def _sur(self, f, *a):
        if self._faux_uia is not None:
            return f(*a)
        premier = self._fil is None
        if premier:
            self._fil = self._fil_fabrique()
            self._els = self._fil.els
            self._finaliseur = weakref.finalize(self, _FilCOM.fermer, self._fil)
        return self._fil.executer(f, *a, delai=60.0 if premier else 20.0)

    def appel(self, nom: str, chemin: str, interface: str, methode: str, signature: str = "", args: tuple = ()):
        try:
            return self._sur(self._appel, nom, chemin, interface.rsplit(".", 1)[-1], methode, tuple(args))
        except OSError:
            raise
        except Exception as e:  # noqa: BLE001 — application fermée, élément disparu, motif absent, délai dépassé
            raise OSError(f"bureau : {type(e).__name__} {e}") from None

    def prop(self, nom: str, chemin: str, interface: str, propriete: str):
        return self.appel(nom, chemin, "org.freedesktop.DBus.Properties", "Get", "ss",
                          (interface, propriete))[0][1]

    # --- les éléments ---
    def _id(self, e, props: dict) -> str:
        i = ".".join(str(x) for x in props["rid"])
        self._els[i], self._props[i] = e, props
        return i

    def _el(self, chemin: str):
        try:
            return self._els[chemin] if chemin in self._props else self._els[None]
        except KeyError:
            raise OSError("bureau : élément disparu (relis l'application)") from None

    def _nom_app(self, fen, props: dict) -> str:
        """Le programme d'une fenêtre ; pour une application du Store, celui de son contenu (CalculatorApp)."""
        nom = self._uia.processus(props["pid"])
        if nom.casefold() in CADRES:
            for _, p in self._uia.enfants(fen):
                if p["pid"] != props["pid"]:
                    return self._uia.processus(p["pid"]) or nom
        return nom

    def _applications(self) -> list[str]:
        self._apps, self._hauts, self._caches = {}, set(), set()
        for fen, props in self._uia.enfants(self._uia.racine()):
            try:
                if not props["nom"]:
                    continue
                nom = self._nom_app(fen, props)
            except Exception:  # noqa: BLE001 — fenêtre fermée entre-temps
                continue
            if nom:
                i = self._id(fen, props)
                self._hauts.add(i)
                self._apps.setdefault(nom, []).append(i)
        return list(self._apps)

    def _motif(self, e, n: int):
        try:
            return self._uia.motif(e, n)
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def _role(i: str, p: dict, hauts: set) -> str:
        t = p["type"]
        if t == FENETRE:
            if p.get("dialogue") is True:
                return "dialog"
            return "frame" if i in hauts else "filler"      # une fenêtre dans la fenêtre : on descend dedans
        if t == EDITION and p["mdp"] is True:
            return "password text"
        return ROLES.get(t, "unknown")

    @staticmethod
    def _etats(p: dict) -> list[int]:
        """Les états AT-SPI (numéros de AtspiStateType), d'après les propriétés UIA lues d'avance."""
        bits = 0
        for oui, n in ((p["actif"] is True, 24), (p["cache"] is not True, 25), (p["focus"] is True, 12),
                       (p["type"] == DOCUMENT, 17),                                         # plusieurs lignes
                       (p["valeur"] is True and p["lecture_seule"] is not True, 7),          # modifiable
                       (p["bascule_ok"] is True and p["bascule"] == 1, 4),                    # coché
                       (p["selection_ok"] is True and p["selection"] is True, 23)):
            if oui:
                bits |= 1 << n
        return [bits, 0]

    def _actions(self, e) -> list[tuple]:
        """Les actions à la façon d'AT-SPI : click (Invoke), toggle, select, expand ou collapse."""
        out = []
        if (m := self._motif(e, INVOKE)) is not None:
            out.append(("click", m.Invoke))
        if (m := self._motif(e, BASCULE)) is not None:
            out.append(("toggle", m.Toggle))
        if (m := self._motif(e, SELECTION)) is not None:
            out.append(("select", m.Select))
        if (m := self._motif(e, DEPLIER)) is not None and m.CurrentExpandCollapseState != 3:      # 3 : feuille
            out.append(("collapse", m.Collapse) if m.CurrentExpandCollapseState == 1 else ("expand", m.Expand))
        return out

    def _defilement(self, e):
        """Ce qui fait défiler l'élément : sa plage (curseur), sinon son défilement ou celui d'un parent proche."""
        if (m := self._motif(e, PLAGE)) is not None:
            return m, m.CurrentMinimum, m.CurrentMaximum, m.CurrentValue, m.SetValue
        for _ in range(5):
            if (m := self._motif(e, DEFILEMENT)) is not None and m.CurrentVerticallyScrollable:
                return m, 0.0, 100.0, max(0.0, m.CurrentVerticalScrollPercent), lambda v, m=m: m.SetScrollPercent(-1, v)
            e = self._uia.marcheur.GetParentElement(e)
            if not e:
                break
        return None

    def _texte(self, e) -> str:
        if (v := self._motif(e, VALEUR)) is not None:
            return v.CurrentValue or ""
        if (t := self._motif(e, TEXTE)) is not None:
            return t.DocumentRange.GetText(200) or ""
        return ""

    def _appel(self, nom, chemin, interface, methode, args):
        if nom == REGISTRE or chemin.startswith("app:"):
            app = chemin[4:] if chemin.startswith("app:") else ""
            if methode == "GetChildren":
                if not app:
                    return ([("uia", "app:" + n) for n in self._applications()],)
                if app not in self._apps:
                    self._applications()
                return ([("uia", i) for i in self._apps.get(app, [])],)
            if methode == "Get":
                return (("s", app),)
            if methode == "GetRoleName":
                return ("application" if app else "desktop frame",)
            if methode == "GetState":
                return ([(1 << 24) | (1 << 25), 0],)
            if methode == "GetInterfaces":
                return (["org.a11y.atspi.Accessible"],)
            raise OSError(f"bureau : {methode} sur l'application")
        e, props = self._el(chemin), self._props.get(chemin)
        cle = (interface, methode)
        if cle == ("Accessible", "GetChildren"):
            # Une fenêtre : tout son arbre d'un coup (un aller-retour au lieu d'un par élément) ; ses descendants
            # donnent ensuite leurs enfants sans quitter ce processus.
            cache = chemin in self._caches
            if chemin in self._hauts:
                e, cache = self._uia.sous_arbre(e), True
            enfants = [("uia", self._id(c, p)) for c, p in self._uia.enfants(e, cache)[:500]]
            if cache:
                self._caches.update(i for _, i in enfants)
            return (enfants,)
        if cle == ("Accessible", "GetRoleName"):
            return (self._role(chemin, props, self._hauts),)
        if cle == ("Accessible", "GetState"):
            return (self._etats(props),)
        if cle == ("Accessible", "GetInterfaces"):
            ifs = ["org.a11y.atspi.Accessible", "org.a11y.atspi.Component"]
            if self._motif(e, VALEUR) is not None or self._motif(e, TEXTE) is not None:
                ifs.append("org.a11y.atspi.Text")
            if self._defilement(e) is not None:
                ifs.append("org.a11y.atspi.Value")
            return (ifs,)
        if cle == ("Properties", "Get"):
            iface, p = args[0].rsplit(".", 1)[-1], args[1]
            if p == "Name":
                return (("s", props["nom"] or ""),)
            if iface == "Value" and (d := self._defilement(e)) is not None:
                return (("d", float(d[{"MinimumValue": 1, "MaximumValue": 2, "CurrentValue": 3}[p]])),)
            raise OSError(f"bureau : NotSupported {iface}.{p}")
        if cle == ("Properties", "Set") and args[1] == "CurrentValue" and (d := self._defilement(e)) is not None:
            d[4](max(d[1], min(d[2], float(args[2][1]))))
            return ()
        if cle == ("Text", "GetText"):
            return (self._texte(e).strip(),)
        if cle == ("Action", "GetActions"):
            return ([(n, "", "") for n, _ in self._actions(e)],)
        if cle == ("Action", "DoAction"):
            self._actions(e)[args[0]][1]()
            return (True,)
        if cle == ("EditableText", "SetTextContents"):
            v = self._motif(e, VALEUR)
            if v is None or v.CurrentIsReadOnly:
                return (False,)
            v.SetValue(args[0])
            return (True,)
        if cle == ("Component", "GrabFocus"):
            e.SetFocus()
            return (True,)
        if cle == ("Component", "ScrollTo"):
            if (m := self._motif(e, MONTRER)) is None:
                raise OSError("bureau : NotSupported ScrollTo")
            m.ScrollIntoView()
            return ()
        if cle == ("Component", "GetExtents"):
            r = e.CurrentBoundingRectangle
            return ((int(r.left), int(r.top), int(r.right - r.left), int(r.bottom - r.top)),)
        raise OSError(f"bureau : NotSupported {interface}.{methode}")


def pixels_reels() -> None:
    """Un texte agrandi (125 %, 150 %…) fait mentir Windows sur les positions, sauf au programme qui se dit au courant."""
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))     # chaque écran a son échelle (Windows 10 1703)
    except (AttributeError, OSError):
        pass


if sys.platform == "win32":
    pixels_reels()


def capturer(tous: bool = True) -> bytes:
    """Tout l'écran (tous les écrans, ou le principal) en PNG, par l'API Windows (Pillow, ImageGrab) : aucune autorisation à donner."""
    from PIL import ImageGrab
    out = io.BytesIO()
    ImageGrab.grab(all_screens=tous).save(out, format="PNG")
    return out.getvalue()


def capturer_jpeg(largeur: int = 1000, qualite: int = 72) -> bytes:
    """Tout l'écran en JPEG direct (sans détour PNG), réduit à largeur px au plus : pour le direct à 5 ips."""
    from PIL import Image, ImageGrab
    im = ImageGrab.grab(all_screens=True)
    if im.width > largeur:
        im = im.resize((largeur, max(1, round(im.height * largeur / im.width))), Image.Resampling.BILINEAR)
    out = io.BytesIO()
    im.convert("RGB").save(out, format="JPEG", quality=qualite)
    return out.getvalue()


# --- le mode pilote : SendInput ---
VK = {"entree": 0x0D, "enter": 0x0D, "tab": 0x09, "echap": 0x1B, "escape": 0x1B, "espace": 0x20, "retour": 0x08,
      "backspace": 0x08, "suppr": 0x2E, "delete": 0x2E, "haut": 0x26, "bas": 0x28, "gauche": 0x25, "droite": 0x27,
      "ctrl": 0x11, "maj": 0x10, "shift": 0x10, "alt": 0x12, "win": 0x5B, "pageup": 0x21, "pagedown": 0x22,
      "debut": 0x24, "fin": 0x23, **{f"f{i}": 0x6F + i for i in range(1, 13)}}
ETENDUES = {0x2E, 0x26, 0x28, 0x25, 0x27, 0x21, 0x22, 0x24, 0x23, 0x5B}


class _Souris(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_size_t)]


class _Clavier(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_size_t)]


class _Union(ctypes.Union):
    _fields_ = [("mi", _Souris), ("ki", _Clavier), ("pad", ctypes.c_byte * 32)]


class _Entree(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("u", _Union)]


class PiloteWindows(Pilote):
    """Le mode pilote sous Windows : la vraie souris et le vrai clavier par SendInput, positions en millièmes de tout
    l'écran (celui de la capture). Pas d'accord à donner : Windows n'en demande pas. Le pilote s'arrête dès que
    l'utilisateur touche la souris ou le clavier (GetLastInputInfo), comme sous Linux."""

    def demarrer(self) -> None:
        pass

    def arreter(self) -> None:
        pass

    def inactif_depuis(self) -> float:
        class Info(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_ulong)]
        i = Info(ctypes.sizeof(Info), 0)
        ctypes.windll.user32.GetLastInputInfo(ctypes.byref(i))
        return ((ctypes.windll.kernel32.GetTickCount() - i.dwTime) & 0xFFFFFFFF) / 1000

    @staticmethod
    def ecran() -> tuple[int, int, int, int]:
        m = ctypes.windll.user32.GetSystemMetrics
        return m(76), m(77), m(78), m(79)              # bureau virtuel : x, y, largeur, hauteur

    def _envoyer(self, evenements: list[tuple]) -> None:
        """(« souris », dx, dy, données, drapeaux) ou (« clavier », vk, scan, drapeaux)."""
        tab = (_Entree * len(evenements))()
        for t, (genre, *v) in zip(tab, evenements):
            if genre == "souris":
                t.type, t.u.mi = 0, _Souris(v[0], v[1], v[2] & 0xFFFFFFFF, v[3], 0, 0)
            else:
                t.type, t.u.ki = 1, _Clavier(v[0], v[1], v[2], 0, 0)
        if ctypes.windll.user32.SendInput(len(tab), tab, ctypes.sizeof(_Entree)) != len(tab):
            raise ValueError("Windows a refusé la souris ou le clavier (une fenêtre d'administrateur est devant ?)")

    def _aller(self, x: float, y: float) -> tuple:
        ox, oy, l, h = self.ecran()
        px, py = max(0.0, min(1000.0, x)) / 1000 * l, max(0.0, min(1000.0, y)) / 1000 * h
        # MOUSEEVENTF_MOVE | ABSOLUTE | VIRTUALDESK : 0 à 65535 sur tout le bureau virtuel
        return ("souris", round(px / max(1, l) * 65535), round(py / max(1, h) * 65535), 0, 0x0001 | 0x8000 | 0x4000), round(ox + px), round(oy + py)

    def cliquer(self, x: float, y: float) -> str:
        self.verifier_la_main()
        aller, px, py = self._aller(x, y)
        self._envoyer([aller, ("souris", 0, 0, 0, 0x0002), ("souris", 0, 0, 0, 0x0004)])
        self._dernier = time.monotonic()
        return f"clic à ({px}, {py}) px"

    def taper(self, texte: str) -> str:
        self.verifier_la_main()
        ev = []
        for c in texte:
            if c == "\n":
                ev += [("clavier", 0x0D, 0, 0), ("clavier", 0x0D, 0, 0x0002)]
                continue
            b = c.encode("utf-16-le")
            for k in range(0, len(b), 2):                  # KEYEVENTF_UNICODE, une moitié UTF-16 à la fois
                u = int.from_bytes(b[k:k + 2], "little")
                ev += [("clavier", 0, u, 0x0004), ("clavier", 0, u, 0x0004 | 0x0002)]
        if ev:
            self._envoyer(ev)
        self._dernier = time.monotonic()
        return f"{len(texte)} caractères tapés"

    @staticmethod
    def _vk(k: str) -> int | None:
        if k in VK:
            return VK[k]
        if len(k) == 1:
            v = ctypes.windll.user32.VkKeyScanW(ord(k)) if sys.platform == "win32" else ord(k.upper())
            return None if v == -1 else v & 0xFF
        return None

    def touche(self, combo: str) -> str:
        self.verifier_la_main()
        vks = [self._vk(k) for k in combo.lower().replace(" ", "").split("+")]
        if None in vks or not vks:
            raise ValueError(f"touche « {combo} » inconnue")
        drap = {v: (0x0001 if v in ETENDUES else 0) for v in vks}
        self._envoyer([("clavier", v, 0, drap[v]) for v in vks]
                      + [("clavier", v, 0, drap[v] | 0x0002) for v in reversed(vks)])
        self._dernier = time.monotonic()
        return f"touche {combo}"

    def defiler(self, x: float, y: float, direction: str | None) -> str:
        crans = {"haut": -5, "bas": 5, "debut": -50, "fin": 50}.get(direction or "bas")
        if crans is None:
            raise ValueError("defiler : direction haut, bas, debut ou fin")
        self.verifier_la_main()
        aller, px, py = self._aller(x, y)
        self._envoyer([aller, ("souris", 0, 0, -120 * crans, 0x0800)])        # MOUSEEVENTF_WHEEL : vers soi = négatif
        self._dernier = time.monotonic()
        return f"molette {direction or 'bas'} à ({px}, {py}) px"
