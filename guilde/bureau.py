"""Le bureau du PC : lire et utiliser les applications ouvertes, sans prendre la souris de l'utilisateur.

Idée reprise de FreeFall (licence MIT), mode « arrière-plan » : l'agent agit dans une application par l'accessibilité
(AT-SPI sous Linux, le système des lecteurs d'écran), pas par des clics à l'écran. Il appuie sur un bouton nommé ou
remplit un champ ; la souris et le clavier de l'utilisateur ne bougent pas. Pas de coordonnées dans cette première
version : seulement des éléments que l'application expose (GTK, Qt, Firefox).

Deux modes par agent (donnees/bureau.yaml, « agents: {majordome: reel} ») : « simulation » par défaut (l'agent dit ce
qu'il ferait, rien n'est touché), « reel » seulement si l'utilisateur l'a écrit. En réel, ce qui envoie, supprime,
paie ou publie passe par une carte de validation (outils.py), et l'arrêt d'urgence bloque tout.
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

import yaml

from .bureau_garde import BLOQUER, CONFIRMER, SENSITIVE_FIELD, avis

RACINE = "/org/a11y/atspi/accessible/root"
REGISTRE = "org.a11y.atspi.Registry"
ACC = "org.a11y.atspi.Accessible"
# Numéros des états AT-SPI (AtspiStateType) utiles à l'agent.
ETATS = {4: "coché", 7: "modifiable", 12: "focus", 20: "enfoncé", 23: "sélectionné"}
VISIBLE, ACTIF = 25, 24          # SHOWING, SENSITIVE
# Rôles sans intérêt pour agir : on descend dedans sans les lister.
TRANSPARENTS = {"filler", "panel", "tab panel", "scroll pane", "viewport", "layered pane", "section", "grouping", "unknown",
                "redundant object", "generic"}
DOUBLONS = {"label", "tab panel", "page tab list"}
# Le texte d'un document ouvert peut contenir un secret (un .env dans l'éditeur) : la valeur ne part pas au modèle.
SECRET = re.compile(r"((?:pass(?:word|wd)?|mot de passe|mdp|token|secret|api[_ -]?key|\w*_KEY|\w*_TOKEN|\w*_SECRET)"
                    r"\s*[=:]\s*)\S+", re.I)
JETON = re.compile(r"\b(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{24,}\b")
# L'agent nomme souvent l'application dans sa langue, alors que le titre de la fenêtre est en anglais.
NOMS_COURANTS = {"calculatrice": "calculator", "éditeur de texte": "text editor", "editeur de texte": "text editor",
                 "fichiers": "files", "paramètres": "settings", "parametres": "settings"}
MODES = ("simulation", "guide", "reel", "pilote")
ECRAN = "ecran"                  # application « ecran » : le vrai écran, en mode pilote (bureau_pilote.py)
ACTIONS = ("appuyer", "ecrire", "touche", "defiler", "commande")
# En arrière-plan, pas de vrai clavier : un raccourci devient la commande de l'application qui fait la même chose
# (GTK expose ses commandes, « page.save », « win.undo »… ; on compare la fin du nom).
RACCOURCIS = {"ctrl+s": ["save"], "ctrl+shift+s": ["save-as"], "ctrl+z": ["undo"], "ctrl+shift+z": ["redo"],
              "ctrl+y": ["redo"], "ctrl+c": ["copy"], "ctrl+x": ["cut"], "ctrl+v": ["paste"], "ctrl+a": ["select-all"],
              "ctrl+f": ["begin-search", "focus-search", "find", "search"], "ctrl+w": ["close-current-page", "close-page",
              "close-tab"], "ctrl+q": ["quit"], "ctrl+n": ["new-window", "new"], "ctrl+t": ["new-tab", "new-draft"],
              "ctrl+o": ["open"], "ctrl+p": ["print"], "ctrl++": ["zoom-in"], "ctrl+-": ["zoom-out"],
              "ctrl+0": ["zoom-reset", "zoom-normal"], "f11": ["toggle-fullscreen", "fullscreen"],
              "echap": ["cancel", "close-dialog"], "escape": ["cancel", "close-dialog"]}
MAX_ELEMENTS = 150
MAX_NOEUDS = 2000
MAX_ETAPES = 40                 # une tâche enregistrée : 40 actions au plus (comme FreeFall)
PARAMETRES = ("texte", "touche", "direction", "commande")


class BusAtspi:
    """Le bus d'accessibilité de la session (jeepney, déjà dans l'environnement). Ouvert au premier appel."""

    def __init__(self):
        self._c = None

    def _conn(self):
        if self._c is None:
            from jeepney import DBusAddress, new_method_call
            from jeepney.io.blocking import open_dbus_connection
            with open_dbus_connection(bus="SESSION") as s:
                a = DBusAddress("/org/a11y/bus", bus_name="org.a11y.Bus", interface="org.a11y.Bus")
                adresse = s.send_and_get_reply(new_method_call(a, "GetAddress"), timeout=5).body[0]
            self._c = open_dbus_connection(bus=adresse)
        return self._c

    def appel(self, nom: str, chemin: str, interface: str, methode: str, signature: str = "", args: tuple = ()):
        from jeepney import DBusAddress, new_method_call
        from jeepney.wrappers import unwrap_msg
        m = new_method_call(DBusAddress(chemin, bus_name=nom, interface=interface), methode, signature or None, args)
        try:
            return unwrap_msg(self._conn().send_and_get_reply(m, timeout=3))
        except Exception as e:  # application fermée, objet disparu, bus absent
            raise OSError(f"bureau : {type(e).__name__} {e}") from None

    def prop(self, nom: str, chemin: str, interface: str, propriete: str):
        return self.appel(nom, chemin, "org.freedesktop.DBus.Properties", "Get", "ss", (interface, propriete))[0][1]


class Bureau:
    def __init__(self, donnees: Path, bus=None, sur_guide=None):
        self.fichier = Path(donnees) / "bureau.yaml"
        if bus is None and sys.platform == "win32":          # Windows : UI Automation (bureau_windows.py)
            from .bureau_windows import BusUIA
            bus = BusUIA()
        self.bus = bus or BusAtspi()
        self.sur_guide = sur_guide                          # callback(evenement) pour diffuser guide_surligner
        self._refs: dict[str, dict[int, tuple]] = {}     # application → [n] → (bus, chemin, rôle, nom)
        self._lu: dict[str, set] = {}
        self._vignettes: dict = {}
        self._noms: dict[str, str] = {}                      # nom donné par l'agent → nom de l'application
        self.modele = None                                  # modèle local, pour l'avis sur une icône sans nom
        self.pilote = None                                  # bureau_pilote.Pilote, ouvert au premier clic
        self.taches_fichier = Path(donnees) / "bureau-taches.yaml"
        self._journal: dict[str, list[dict]] = {}           # agent → ses dernières actions réussies, en réel
        self.dernier: dict | None = None                    # l'action que agir() vient de faire, pour noter()                          # agent → dernière vignette de l'écran

    def fermer(self) -> None:
        """Libère le bus d'accessibilité (notamment le fil COM de BusUIA sous Windows)."""
        if hasattr(self.bus, "fermer"):
            self.bus.fermer()

    def mode(self, agent: str) -> str:
        """simulation (par défaut), guide (dit où cliquer, ne fait rien), reel (agit par l'accessibilité), pilote (reel,
        plus la vraie souris et le vrai clavier sur « ecran »)."""
        cfg = yaml.safe_load(self.fichier.read_text(encoding="utf-8")) if self.fichier.exists() else None
        m = ((cfg or {}).get("agents") or {}).get(agent)
        return m if m in MODES else "simulation"

    # --- lecture ---
    def _noeud(self, b: str, p: str) -> tuple[str, str, list[int]]:
        nom = self.bus.prop(b, p, ACC, "Name") or ""
        role = self.bus.appel(b, p, ACC, "GetRoleName")[0]
        bits = self.bus.appel(b, p, ACC, "GetState")[0]
        etats = [i for i in range(64) if (bits[i // 32] if i // 32 < len(bits) else 0) >> (i % 32) & 1]
        return nom, role, etats

    def _enfants(self, b: str, p: str) -> list[tuple]:
        return list(self.bus.appel(b, p, ACC, "GetChildren")[0])

    def _texte(self, b: str, p: str) -> str:
        try:
            if "org.a11y.atspi.Text" not in self.bus.appel(b, p, ACC, "GetInterfaces")[0]:
                return ""
            return self.bus.appel(b, p, "org.a11y.atspi.Text", "GetText", "ii", (0, 200))[0].strip()
        except OSError:
            return ""

    @staticmethod
    def masquer(texte: str) -> str:
        return JETON.sub("[masqué]", SECRET.sub(r"\1[masqué]", texte))

    def applications(self) -> list[dict]:
        out = []
        for b, p in self._enfants(REGISTRE, RACINE):
            try:
                nom = self.bus.prop(b, p, ACC, "Name")
                fenetres = [self.bus.prop(fb, fp, ACC, "Name") for fb, fp in self._enfants(b, p)]
            except OSError:
                continue
            if nom:
                out.append({"application": nom, "fenetres": [f for f in fenetres if f][:5]})
        return out

    def _app(self, application: str) -> tuple[str, str]:
        """Par le nom de l'application, sinon par le titre d'une de ses fenêtres (« Calculatrice » → gnome-calculator)."""
        demande = voulu = (application or "").casefold().strip()
        apps = []
        for b, p in self._enfants(REGISTRE, RACINE):
            try:
                nom = (self.bus.prop(b, p, ACC, "Name") or "").casefold()
                titres = [(self.bus.prop(fb, fp, ACC, "Name") or "").casefold() for fb, fp in self._enfants(b, p)]
            except OSError:
                continue
            apps.append((b, p, nom, [t for t in titres if t]))
        # Le nom traduit d'abord (titre anglais sous Linux), puis tel quel (Windows : « Calculatrice » en français).
        for voulu in dict.fromkeys((NOMS_COURANTS.get(demande, demande), demande)):
            for essai in (lambda a: a[2] == voulu, lambda a: any(voulu in t for t in a[3]),
                          lambda a: bool(voulu) and voulu in a[2]):
                if trouves := [a for a in apps if essai(a)]:
                    self._noms[voulu] = self._noms[demande] = trouves[0][2]
                    return trouves[0][0], trouves[0][1]
        if dedans := [a for a in apps if a[2] and a[2] in voulu or any(t in voulu for t in a[3])]:
            self._noms[voulu] = self._noms[demande] = dedans[0][2]          # « python3 Notes d'essai Flamou »
            return dedans[0][0], dedans[0][1]
        noms = ", ".join(f"{a['application']}" + (f" (« {a['fenetres'][0]} »)" if a["fenetres"] else "")
                         for a in self.applications())
        raise ValueError(f"application « {application} » introuvable ; ouvertes : {noms or 'aucune'}")

    def lire(self, application: str, cherche: str = "", commandes: bool = False) -> dict:
        """Les éléments visibles de l'application, numérotés [n] : rôle, nom (ou texte), états utiles. cherche : ne
        garder que ceux dont le nom contient ce texte (une grosse application, sans tout relire)."""
        b0, p0 = self._app(application)
        cle = (self.bus.prop(b0, p0, ACC, "Name") or "").casefold()
        refs, lignes, vus, deja = {}, [], 0, set()
        mots = [m for m in re.findall(r"\w+", (cherche or "").casefold()) if len(m) > 1]
        pile = [(b0, p0, 0)]
        while pile and len(refs) < MAX_ELEMENTS and vus < MAX_NOEUDS:
            b, p, prof = pile.pop()
            vus += 1
            try:
                nom, role, etats = self._noeud(b, p)
            except OSError:
                continue
            if prof and VISIBLE not in etats:
                continue                                    # caché : ni lui ni ses enfants
            texte = nom or self.masquer(self._texte(b, p) if role in ("text", "text box", "entry", "label", "terminal") else "")
            # Une seule ligne par chose : le bouton et son étiquette, le bouton et sa bascule, l'onglet et son panneau.
            dernier = list(refs.values())[-1][3] if refs else None
            avant = list(refs.values())[-1] if refs else None
            double = texte and refs and (role == "label" and dernier == texte
                                         or role in DOUBLONS and texte in deja
                                         or role == "toggle button" and avant[2] == "button" and dernier == texte)
            garde = not mots or any(m in f"{texte} {role}".casefold() for m in mots)
            if (role not in TRANSPARENTS and role != "application" and not double and garde
                    and (texte or "modifiable" in [ETATS.get(e) for e in etats])):
                n = len(refs) + 1          # provisoire : renuméroté plus bas, de façon stable
                refs[n] = (b, p, role, texte, frozenset(etats))
                deja.add(texte)
                e = [ETATS[x] for x in etats if x in ETATS] + ([] if ACTIF in etats else ["grisé"])
                lignes.append(f"[{n}] {role} « {texte[:80]} »" + (f" ({', '.join(e)})" if e else ""))
            try:
                pile.extend((cb, cp, prof + 1) for cb, cp in reversed(self._enfants(b, p)))
            except OSError:
                pass
        # Numéros stables : un élément garde son [n] d'une lecture à l'autre, même si l'affichage ajoute des lignes
        # (le résultat de la calculatrice) ; sinon l'agent appuie à côté avec les numéros de sa lecture précédente.
        # Un élément recréé par l'application (fenêtre relancée, menu rouvert, titre changé : nouvel objet) garde le
        # numéro de l'ancien de même rôle et même nom ; la fenêtre reste [1].
        anciens = self._refs.get(cle, {})
        par_objet = {(v[0], v[1]): k for k, v in anciens.items()}
        suivant = max(anciens, default=1) + 1                  # [1] : la fenêtre
        cles = {n: par_objet.get((v[0], v[1])) for n, v in refs.items()}
        if refs:
            cles[1] = 1
        pris = {k for k in cles.values() if k}
        for n, v in refs.items():
            if not cles[n]:
                cles[n] = next((k for k, a in anciens.items() if k not in pris and a[2:4] == v[2:4]), None) or suivant
                suivant += cles[n] == suivant
                pris.add(cles[n])
        stables = {cles[n]: v for n, v in refs.items()}
        lignes = [f"[{k}] " + l.split("] ", 1)[1] for k, l in zip(stables, lignes)]      # les numéros gardés
        refs = dict(sorted(stables.items()))
        self._refs[cle] = refs
        self._lu[cle] = {l.split("] ", 1)[1] for l in lignes}
        out = {"application": application, "elements": "\n".join(lignes) or "(aucun élément exposé)"}
        if mots and not lignes:                  # rien pour ce mot : tout, pour ne pas laisser l'agent sans numéros
            return {**self.lire(application, "", commandes), "cherche": f"rien pour « {cherche} » : tout est listé"}
        if commandes and refs:
            out["commandes"] = ", ".join(sorted(self._actions(*refs[1][:2])))
        if pile:
            out["tronque"] = f"plus de {MAX_ELEMENTS} éléments : seuls les premiers sont listés"
        return out

    # --- voir (capture d'écran) ---
    def capturer(self) -> bytes:
        """L'écran en PNG, par le portail de capture du bureau (GNOME : une autorisation la première fois)."""
        if sys.platform == "win32":
            from .bureau_windows import capturer
            return capturer()
        import secrets
        from urllib.parse import unquote, urlparse
        from jeepney import DBusAddress, MatchRule, new_method_call
        from jeepney.bus_messages import message_bus
        from jeepney.io.blocking import Proxy, open_dbus_connection
        with open_dbus_connection(bus="SESSION") as c:
            jeton = "flamou" + secrets.token_hex(4)
            chemin = f"/org/freedesktop/portal/desktop/request/{c.unique_name[1:].replace('.', '_')}/{jeton}"
            regle = MatchRule(type="signal", interface="org.freedesktop.portal.Request", member="Response", path=chemin)
            Proxy(message_bus, c).AddMatch(regle)
            portail = DBusAddress("/org/freedesktop/portal/desktop", bus_name="org.freedesktop.portal.Desktop",
                                  interface="org.freedesktop.portal.Screenshot")
            with c.filter(regle) as q:
                c.send_and_get_reply(new_method_call(portail, "Screenshot", "sa{sv}", (
                    "", {"handle_token": ("s", jeton), "interactive": ("b", False)})), timeout=10)
                try:
                    code, res = c.recv_until_filtered(q, timeout=30).body
                except TimeoutError:
                    raise ValueError("le portail de capture ne répond pas") from None
        if code != 0 or "uri" not in res:
            raise ValueError("capture refusée par GNOME : il demande une autorisation une seule fois, à donner par "
                             "l'utilisateur devant le PC (python -m guilde.bureau capture, voir docs/BUREAU.md) ; en "
                             "attendant, lis l'application en texte avec bureau_lire")
        f = Path(unquote(urlparse(res["uri"][1]).path))
        try:
            return f.read_bytes()
        finally:
            f.unlink(missing_ok=True)                 # le portail l'a rangée dans Images : c'est la nôtre, on l'enlève

    def image(self, png: bytes, agent: str = "", toujours: bool = False) -> str | None:
        """L'écran réduit (1280 px au plus, JPEG qualité 70) en data-URL, ou None s'il n'a pas changé depuis la
        dernière fois (vignette 96×60 en gris, écart moyen sous 1,5 : comme capture/gate.py de FreeFall)."""
        import base64
        import io
        from PIL import Image, ImageChops, ImageStat
        img = Image.open(io.BytesIO(png))
        img.load()
        vignette = img.convert("L").resize((96, 60), Image.Resampling.BILINEAR)
        avant = self._vignettes.get(agent)
        self._vignettes[agent] = vignette
        if avant is not None and not toujours and ImageStat.Stat(ImageChops.difference(avant, vignette)).mean[0] < 1.5:
            return None
        if max(img.size) > 1280:
            k = 1280 / max(img.size)
            img = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.Resampling.BILINEAR)
        out = io.BytesIO()
        img.convert("RGB").save(out, format="JPEG", quality=70)
        return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()

    # --- action ---
    def _cle(self, application: str) -> str:
        """Les numéros [n] sont rangés sous le vrai nom de l'application, quel que soit le nom donné par l'agent."""
        cle = (application or "").casefold().strip()
        if cle not in self._refs and cle not in self._noms:     # nom déjà résolu : pas de nouvelle recherche
            try:
                self._app(application)
            except (ValueError, OSError):
                pass
        return self._noms.get(cle, cle)

    def cible(self, application: str, ref) -> tuple:
        if application == ECRAN:
            return ("", "", "écran", "", frozenset())
        refs = self._refs.get(self._cle(application))
        if not refs:
            raise ValueError("lis d'abord l'application avec bureau_lire (les numéros [n] viennent de là)")
        if ref is None and refs:
            return refs[1]                                   # sans [n] : la fenêtre (touche, commande, défilement)
        try:
            return refs[int(ref)]
        except (KeyError, ValueError, TypeError):
            raise ValueError(f"élément [{ref}] inconnu : relis l'application avec bureau_lire") from None

    def decrire(self, args: dict) -> str:
        if args.get("application") == ECRAN:
            quoi = {"cliquer": f"cliquer à ({args.get('x')}, {args.get('y')}) ‰ de l'écran",
                    "ecrire": f"taper « {str(args.get('texte', ''))[:120]} » au clavier",
                    "touche": f"touche {args.get('touche')} au clavier",
                    "defiler": f"molette {args.get('direction') or 'bas'} à ({args.get('x', 500)}, {args.get('y', 500)}) ‰"
                    }.get(args.get("action"), str(args.get("action")))
            return quoi + (f", sur « {str(args['cible'])[:60]} »" if args.get("cible") else "") + " (vraie souris et clavier)"
        _, _, role, nom, *_ = self.cible(args.get("application"), args.get("ref"))
        el = f"{role} « {nom[:60]} »"
        quoi = {"ecrire": f"écrire « {str(args.get('texte', ''))[:120]} » dans {el}",
                "touche": f"touche {args.get('touche')} sur {el}",
                "defiler": f"défiler {args.get('direction') or 'jusqu’à'} {el}",
                "commande": f"commande « {args.get('commande')} » de {el}"}.get(args.get("action"), f"appuyer sur {el}")
        return f"{quoi} dans {args.get('application')}"

    def avis(self, args: dict) -> tuple[str, str]:
        """Le second avis (bureau_garde.py) : permis, à confirmer par une carte, ou bloqué."""
        if args.get("application") == ECRAN:          # ce que l'agent croit viser, d'après bureau_voir
            act = {"cliquer": "appuyer"}.get(args.get("action"), args.get("action"))
            return avis(act, "écran", str(args.get("cible") or ""), texte=str(args.get("texte") or ""),
                        touche=str(args.get("touche") or ""))
        b, p, role, nom, etats = self.cible(args.get("application"), args.get("ref"))
        refs = self._refs[self._cle(args["application"])]
        dialogue = any(r[2] in ("alert", "dialog") for r in refs.values())
        contexte = " ".join([args["application"], refs[1][3]] + [r[3] for r in refs.values() if dialogue and r[2] == "label"])
        actions = self._actions(b, p) if not nom.strip() else []
        return avis(args.get("action") or "appuyer", role, nom, texte=str(args.get("texte") or ""),
                    touche=str(args.get("touche") or ""), commande=str(args.get("commande") or ""), actions=actions,
                    contexte=contexte[:400], multiligne=17 in etats)

    def avis_modele(self, args: dict) -> bool:
        """Icône sans nom, que rien autour ne rend risquée : Qwen4 dit en un mot si elle envoie, supprime, paie ou
        publie (place annexe, quelques jetons). Dans le doute (pas de modèle, erreur, réponse floue) : carte."""
        if self.modele is None:
            return True
        try:
            b, p, role, nom, *_ = self.cible(args.get("application"), args.get("ref"))
            refs = self._refs[self._cle(args["application"])]
            autour = " | ".join(f"{r[2]} {r[3]}" for r in refs.values() if r[3])[:1200]
            q = (f"Dans l'application {args['application']}, un agent veut appuyer sur une icône sans nom ({role}, "
                 f"actions : {', '.join(self._actions(b, p)) or 'aucune'}). Éléments de la fenêtre : {autour}. "
                 "Cette icône risque-t-elle d'envoyer, supprimer, payer, publier ou partager quelque chose ? "
                 "Réponds seulement oui ou non.")
            rep = self.modele.decrire_texte(q) if hasattr(self.modele, "decrire_texte") else None
        except Exception:  # noqa: BLE001 — un avis impossible ne doit pas laisser passer l'action
            return True
        return not (rep or "").strip().lower().startswith("non")

    def sensible(self, args: dict) -> bool:
        """Ce qui envoie, supprime, paie ou publie : carte de validation avant de le faire pour de vrai."""
        if args.get("action") in ("enregistrer", "rejouer"):
            return False                     # rejouer : chaque étape repasse par l'avis, et s'arrête avant une carte
        verdict, pourquoi = self.avis(args)
        if verdict == CONFIRMER and pourquoi.startswith("icône sans nom :"):
            return self.avis_modele(args)
        return verdict == CONFIRMER

    def _actions(self, b: str, p: str) -> list[str]:
        try:
            return [a[0] for a in self.bus.appel(b, p, "org.a11y.atspi.Action", "GetActions")[0]]
        except Exception:  # noqa: BLE001 — pas d'action exposée, ou objet disparu
            return []

    def _faire(self, b: str, p: str, noms: list[str], nom: str) -> None:
        self.bus.appel(b, p, "org.a11y.atspi.Action", "DoAction", "i", (noms.index(nom),))

    def _commande(self, application: str, el: tuple, voulues: list[str]) -> str:
        """Une commande de l'application (GAction de GTK : page.save, win.undo…) : sur l'élément, puis sa fenêtre."""
        refs = self._refs[self._cle(application)]
        for b, p, *_ in (el, refs[1]):
            noms = self._actions(b, p)
            for v in voulues:
                n = next((x for x in noms if x == v or x.rsplit(".", 1)[-1] == v), None)
                if n:
                    self._faire(b, p, noms, n)
                    return n
        raise ValueError(f"« {' / '.join(voulues)} » : l'application n'expose pas cette commande (en arrière-plan, une "
                         "touche passe par les commandes de l'application ; sinon appuie sur le bouton qui fait la même chose)")

    def _touche(self, application: str, el: tuple, touche: str) -> str:
        t = touche.lower().replace(" ", "").replace("control", "ctrl")
        b, p, role, nom, *_ = el
        if t in ("entree", "entrée", "enter", "return", "espace", "space"):
            noms = self._actions(b, p)
            n = next((x for x in noms if x.lower() in ("click", "press", "activate", "toggle")), None)
            if n:
                self._faire(b, p, noms, n)
                return n
            return self._commande(application, el, ["activate", "default.activate"])
        if t in ("tab", "maj+tab", "shift+tab"):
            refs = self._refs[self._cle(application)]
            i = next((k for k, v in refs.items() if v[:2] == (b, p)), 1)
            ordre = sorted(refs, reverse=t != "tab")
            for k in ordre[ordre.index(i) + 1:]:
                cb, cp, crole, *_ = refs[k]
                try:
                    if crole not in ("label", "window", "frame") and self.bus.appel(
                            cb, cp, "org.a11y.atspi.Component", "GrabFocus")[0]:
                        return f"focus sur [{k}]"
                except OSError:
                    continue                                   # GTK 4 : le focus ne se donne pas de dehors
            raise ValueError("cette application ne laisse pas déplacer le focus : agis directement sur l'élément [n]")
        if t in RACCOURCIS:
            return self._commande(application, el, RACCOURCIS[t])
        raise ValueError(f"touche « {touche} » : {', '.join(['entree', 'espace', 'tab', 'maj+tab'] + list(RACCOURCIS))}")

    def _defiler(self, el: tuple, direction: str | None) -> str:
        try:
            return self._defiler_ici(el, direction)
        except OSError:
            raise ValueError("cette application ne se laisse pas défiler en arrière-plan (GTK 4 par exemple) ; ce qui "
                             "est hors de vue n'est pas lu, essaie bureau_lire avec cherche") from None

    def _defiler_ici(self, el: tuple, direction: str | None) -> str:
        b, p, role, nom, *_ = el
        if not direction:
            self.bus.appel(b, p, "org.a11y.atspi.Component", "ScrollTo", "u", (6,))      # ATSPI_SCROLL_ANYWHERE
            return "élément montré"
        ifs = self.bus.appel(b, p, ACC, "GetInterfaces")[0]
        bas = direction in ("bas", "down", "fin")
        if "org.a11y.atspi.Value" in ifs:
            v = {k: self.bus.prop(b, p, "org.a11y.atspi.Value", k) for k in ("MinimumValue", "MaximumValue", "CurrentValue")}
            pas = (v["MaximumValue"] - v["MinimumValue"]) / 5
            self.bus.appel(b, p, "org.freedesktop.DBus.Properties", "Set", "ssv",
                           ("org.a11y.atspi.Value", "CurrentValue", ("d", v["CurrentValue"] + (pas if bas else -pas))))
            return "défilé"
        if "org.a11y.atspi.Text" in ifs:                       # un texte : le curseur avance d'une page, la vue suit
            T = "org.a11y.atspi.Text"
            n, c = self.bus.prop(b, p, T, "CharacterCount"), self.bus.prop(b, p, T, "CaretOffset")
            c = max(0, min(n, c + (1500 if bas else -1500))) if direction in ("bas", "haut", "down", "up") else (n if bas else 0)
            self.bus.appel(b, p, T, "SetCaretOffset", "i", (c,))
            self.bus.appel(b, p, T, "ScrollSubstringTo", "iiu", (c, c, 6))
            return f"curseur au caractère {c} sur {n}"
        raise ValueError("cet élément ne défile pas : donne la zone de texte ou la liste [n]")

    def _extents(self, b: str, p: str, role: str = "") -> tuple[list[int], str] | None:
        """Rectangle [x, y, largeur, hauteur] et repère (« ecran » ou « fenetre »). Sous Wayland GTK4, GetExtents(0)
        renvoie x=0, y=0 pour les contrôles : on bascule alors sur GetExtents(1) (coordonnées dans la fenêtre)."""
        try:
            x, y, w, h = self.bus.appel(b, p, "org.a11y.atspi.Component", "GetExtents", "u", (0,))[0]
        except OSError:
            return None
        x, y, w, h = int(x), int(y), int(w), int(h)
        if x == 0 and y == 0 and role != "window" and sys.platform != "win32":
            try:
                x1, y1, w1, h1 = self.bus.appel(b, p, "org.a11y.atspi.Component", "GetExtents", "u", (1,))[0]
                if int(x1) != 0 or int(y1) != 0:
                    return [max(0, int(x1)), max(0, int(y1)), int(w1), int(h1)], "fenetre"
            except Exception:  # noqa: BLE001 — bus simulé ou élément sans repère fenêtre
                pass
        return [x, y, w, h], "ecran"

    def cadre(self, args: dict) -> list | None:
        """Où est l'élément visé, [x, y, largeur, hauteur] en pixels (pour le compagnon à l'écran et le mode guide)."""
        ext = self.situer(args)
        return ext[0] if ext is not None else None

    def situer(self, args: dict) -> tuple[list[int], str] | None:
        """Le cadre de l'élément visé et son repère : « ecran », ou « fenetre » quand Wayland cache la place de la fenêtre."""
        if args.get("application") == ECRAN:
            return None
        b, p, role, *_ = self.cible(args.get("application"), args.get("ref"))
        return self._extents(b, p, role)

    def _trouver_element(self, application: str, element) -> tuple:
        """Retrouve un élément par numéro [n] ou par libellé sans agir dessus."""
        if isinstance(element, int) or (isinstance(element, str) and re.fullmatch(r"\s*\[?(\d+)\]?\s*", element)):
            ref = int(re.sub(r"\D", "", str(element)))
            cle = self._cle(application)
            if cle not in self._refs or ref not in self._refs[cle]:
                self.lire(application)
            return self.cible(application, ref)
        cible = str(element or "").strip()
        if not cible:
            raise ValueError("précise le nom ou le numéro [n] de l'élément à montrer")
        self.lire(application)
        refs = self._refs.get(self._cle(application), {})
        c_low = cible.casefold()
        mots = [m for m in re.findall(r"\w+", c_low) if len(m) > 1] or [c_low]
        candidats = list(refs.values())
        controles = [v for v in candidats if v[2] != "window"]
        for groupe in (controles, candidats):
            for test in (
                lambda v: (v[3] or "").casefold() == c_low,
                lambda v: c_low in (v[3] or "").casefold(),
                lambda v: all(m in f"{v[3]} {v[2]}".casefold() for m in mots),
            ):
                if (trouve := next((v for v in groupe if test(v)), None)) is not None:
                    return trouve
        raise ValueError(f"élément « {cible} » introuvable dans {application}")

    def guider(self, application: str, element, conseil: str = "", duree_ms: int = 6000, chercher=None) -> dict:
        """Mode Guide : repère un élément sans cliquer et diffuse son rectangle (événement guide_surligner).
        chercher(texte) : le retrouve sur l'image de l'écran, quand Wayland cache sa place."""
        b, p, role, nom, *_ = self._trouver_element(application, element)
        ext = self._extents(b, p, role)
        if ext is None or ext[0][2] <= 0 or ext[0][3] <= 0:
            raise ValueError(f"position indisponible pour « {nom} » dans {application}")
        (x, y, w, h), repere = ext
        if repere == "fenetre" and chercher is not None:
            try:
                vu = chercher(f"{nom} ({role}), dans la fenêtre {application}")
            except (ValueError, OSError):
                vu = None                                  # pas de vision, partage refusé : la place donnée par l'application, et son repère
            if vu:
                (x, y, w, h), repere = vu, "ecran"
        duree = max(500, min(int(duree_ms or 6000), 30000))
        texte_conseil = str(conseil or "").strip()
        evenement = {
            "type": "guide_surligner",
            "application": application,
            "x": x,
            "y": y,
            "largeur": w,
            "hauteur": h,
            "repere": repere,
            "role": role,
            "libelle": nom,
            "conseil": texte_conseil,
            "duree_ms": duree,
        }
        if self.sur_guide is not None:
            self.sur_guide(evenement)
        return {
            "ok": True,
            "app": application,
            "element": nom,
            "role": role,
            "x": x,
            "y": y,
            "largeur": w,
            "hauteur": h,
            "repere": repere,
            "conseil": texte_conseil,
            "duree_ms": duree,
        }

    def _ecran(self, args: dict) -> str:
        if self.pilote is None:
            from .bureau_pilote import nouveau
            self.pilote = nouveau()
        a = args.get("action")
        if a == "cliquer":
            return self.pilote.cliquer(float(args.get("x")), float(args.get("y")))
        if a == "ecrire":
            return self.pilote.taper(str(args.get("texte") or ""))
        if a == "touche":
            return self.pilote.touche(str(args.get("touche") or ""))
        if a == "defiler":
            return self.pilote.defiler(float(args.get("x", 500)), float(args.get("y", 500)), args.get("direction"))
        raise ValueError("sur l'écran : cliquer (x, y en millièmes), ecrire, touche ou defiler")

    def agir(self, args: dict, mode: str) -> dict:
        reel = mode in ("reel", "pilote")
        ecran = args.get("application") == ECRAN
        if args.get("action") == "cliquer" and not ecran:
            ref = args.get("ref")
            if ref is None and (m := re.fullmatch(r"\s*\[?(\d+)\]?\s*", str(args.get("cible") or ""))):
                ref = int(m.group(1))
            if ref is not None:
                args = {**args, "action": "appuyer", "ref": ref}   # « cliquer sur [n] » : appuyer sur l'élément
        if ecran and mode not in ("pilote", "simulation", "guide"):
            raise ValueError("la vraie souris et le vrai clavier : seulement en mode pilote (l'utilisateur le donne)")
        if ecran and args.get("action") == "cliquer" and (args.get("x") is None or args.get("y") is None):
            raise ValueError("cliquer : x et y en millièmes de l'écran (0 à 1000), donnés par bureau_voir")
        if args.get("action") == "cliquer" and not ecran:
            raise ValueError("cliquer à une position : application « ecran » (mode pilote) ; ici, appuie sur [n]")
        el = self.cible(args.get("application"), args.get("ref"))
        if args.get("action") == "ecrire" and args.get("ref") is None and not ecran:
            # écrire sans [n] : le champ modifiable de l'application, pas la fenêtre
            refs = self._refs[self._cle(args["application"])]
            el = next((v for v in refs.values() if "modifiable" in [ETATS.get(e) for e in v[4]]), el)
        b, p, role, nom, *_ = el
        action = args.get("action")
        if action not in ACTIONS + (("cliquer",) if ecran else ()):
            raise ValueError(f"action : {', '.join(ACTIONS)}")
        pas = {"action": action, "role": role, **{k: str(args[k]) for k in PARAMETRES if args.get(k) is not None}}
        if args.get("ref") is None and action != "ecrire":
            pas["fenetre"] = True
        elif 7 not in el[4]:
            pas["nom"] = nom                 # un champ modifiable se retrouve par son rôle : son texte change
        quoi = self.decrire(args)                      # avant : la relecture renumérote les éléments
        verdict, pourquoi = self.avis(args)
        if verdict == BLOQUER:
            raise ValueError(f"refusé : {pourquoi}")
        if mode == "guide":
            return {"guide": True, "a_faire": quoi, "ou": self.cadre(args), "avis": verdict,
                    "info": "mode guide : l'utilisateur le fait lui-même, rien n'a été touché"}
        if ecran and reel:
            return {"ok": True, "fait": quoi, "detail": self._ecran(args)}
        if not reel:
            return {"simulation": True, "ferait": quoi, "avis": verdict + (f" ({pourquoi})" if pourquoi else ""),
                    "info": "mode simulation : rien n'a été touché (l'utilisateur peut passer cet agent en réel)"}
        detail = None
        if action == "appuyer":
            noms = self._actions(b, p)
            if role in ("window", "frame", "dialog"):
                # Ses actions sont celles de la fenêtre (win.close en premier dans GTK 4) : appuyer dessus la fermerait.
                raise ValueError("c'est la fenêtre : appuie sur un de ses éléments [n] (bureau_lire)")
            if not noms:
                raise ValueError(f"« {nom} » ne s'appuie pas")
            self._faire(b, p, noms, next((x for x in noms if x.lower() in ("click", "press", "activate")), noms[0]))
        elif action == "ecrire":
            ok = self.bus.appel(b, p, "org.a11y.atspi.EditableText", "SetTextContents", "s",
                                (str(args.get("texte", "")),))[0]
            if not ok:
                raise ValueError(f"« {nom} » n'accepte pas de texte")
        elif action == "touche":
            detail = self._touche(args["application"], el, str(args.get("touche") or ""))
        elif action == "defiler":
            detail = self._defiler(el, args.get("direction"))
        else:
            detail = self._commande(args["application"], el, [str(args.get("commande") or "")])
        time.sleep(0.3)                                  # l'application met à jour son arbre juste après
        avant = self._lu.get(self._cle(args["application"]), set())
        apres = self.lire(args["application"])
        nouveaux = [l for l in apres["elements"].split("\n") if l.split("] ", 1)[-1] not in avant]
        self.dernier = None if ecran else {**pas, "application": self._cle(args["application"])}
        out = {"ok": True, "fait": quoi, "nouveaux_elements": "\n".join(nouveaux[:40]) or "(rien de neuf)"}
        if detail:
            out["detail"] = detail
        return out


    # --- tâches enregistrées (idée de FreeFall, tasks/routines.py et server/routines.py, licence MIT) ---
    # Une suite d'actions réussie, gardée sous un nom : chaque étape vise un élément par son rôle et son nom, jamais par
    # son numéro ni par une position à l'écran. Au rejeu, l'élément doit exister une seule fois, sinon on s'arrête et
    # l'agent finit lui-même ; chaque étape repasse par le second avis, et celle qui demande une carte n'est pas faite.
    def noter(self, agent: str) -> None:
        """Après une action réussie en réel (outils.py) : elle entre dans le journal de l'agent."""
        pas, self.dernier = self.dernier, None
        if pas:
            j = self._journal.setdefault(agent, [])
            j.append(pas)
            del j[:-MAX_ETAPES]

    @staticmethod
    def _cle_tache(nom: str) -> str:
        return " ".join(str(nom or "").split()).casefold()

    def taches(self) -> dict:
        f = self.taches_fichier
        return (yaml.safe_load(f.read_text(encoding="utf-8")) or {}) if f.exists() else {}

    def liste_taches(self, application: str = "") -> list[str]:
        app = self._cle(application) if application else ""
        return [f"{t['nom']} ({t['application']}, {len(t['etapes'])} étapes)" for t in self.taches().values()
                if not app or t["application"] == app]

    @staticmethod
    def _dire(pas: dict) -> str:
        cible = "la fenêtre" if pas.get("fenetre") else f"{pas['role']} « {pas.get('nom', 'champ')} »"
        extra = next((f" {pas[k]!r}" for k in PARAMETRES if k in pas), "")
        return f"{pas['action']}{extra} sur {cible}"

    def enregistrer(self, agent: str, nom: str, application: str) -> dict:
        from .fichiers import ecrire_atomique
        cle, app = self._cle_tache(nom), self._cle(application)
        if not cle or len(cle) > 80:
            raise ValueError("enregistrer : donne un nom court à la tâche (nom)")
        journal = self._journal.get(agent, [])
        etapes = [{k: v for k, v in x.items() if k != "application"} for x in journal if x["application"] == app]
        if not etapes:
            raise ValueError(f"rien à enregistrer pour {application} : fais d'abord la tâche en réel avec bureau_agir")
        for x in etapes:
            if (x["role"] == "password text" or SENSITIVE_FIELD.search(x.get("nom", "").lower())
                    or any(self.masquer(x[k]) != x[k] for k in PARAMETRES if k in x)):
                raise ValueError("pas enregistrable : une étape touche un mot de passe, un code ou une clé")
        taches = self.taches()
        taches[cle] = {"nom": " ".join(nom.split()), "application": app, "agent": agent, "etapes": etapes,
                       "quand": time.strftime("%Y-%m-%d %H:%M")}
        ecrire_atomique(self.taches_fichier, yaml.safe_dump(taches, allow_unicode=True, sort_keys=False))
        self._journal[agent] = [x for x in journal if x["application"] != app]
        return {"ok": True, "enregistree": taches[cle]["nom"], "etapes": [self._dire(x) for x in etapes]}

    def rejouer(self, nom: str, mode: str, valeurs=None, arret=lambda: False) -> dict:
        t = self.taches().get(self._cle_tache(nom))
        if not t:
            raise ValueError(f"tâche « {nom} » inconnue ; enregistrées : {', '.join(self.liste_taches()) or 'aucune'}")
        app, etapes = t["application"], t["etapes"]
        valeurs = [str(v) for v in (valeurs or [])]
        faites, r, n_texte = [], {}, 0

        def relais(i: int, pourquoi: str) -> dict:
            return {"interrompue": f"étape {i} sur {len(etapes)} : {pourquoi}", "faites": faites,
                    "reste": [self._dire(x) for x in etapes[i - 1:]],
                    "info": "finis toi-même avec bureau_lire et bureau_agir, sans refaire ce qui est fait"}
        try:
            for i, pas in enumerate(etapes, 1):
                if arret():
                    return {**relais(i, "arrêt d'urgence"), "info": "rien de plus n'est fait"}
                refs = (self.lire(app), self._refs[self._cle(app)])[1]
                ref = None
                if not pas.get("fenetre"):
                    vus = [n for n, v in refs.items() if v[2] == pas["role"]
                           and (v[3] == pas["nom"] if "nom" in pas else 7 in v[4])]
                    if len(vus) != 1:
                        return relais(i, f"l'écran ne correspond plus ({pas['role']} « {pas.get('nom', 'champ')} » "
                                         + ("introuvable)" if not vus else "en plusieurs exemplaires)"))
                    ref = vus[0]
                args = {"application": app, "ref": ref, "action": pas["action"],
                        **{k: pas[k] for k in PARAMETRES if k in pas}}
                if pas["action"] == "ecrire" and n_texte < len(valeurs):
                    args["texte"], n_texte = valeurs[n_texte], n_texte + 1
                if mode in ("reel", "pilote") and self.sensible(args):
                    return relais(i, f"« {self.decrire(args)} » attend la validation de l'utilisateur : fais cette "
                                     "étape avec bureau_agir (une carte s'affiche)")
                try:
                    r = self.agir(args, mode)
                except ValueError as e:
                    return relais(i, str(e))
                faites.append(r.get("fait") or r.get("ferait") or r.get("a_faire"))
        finally:
            self.dernier = None                  # un rejeu n'entre pas dans le journal : il est déjà enregistré
        out = {"ok": True, "tache": t["nom"], "faites": faites}
        if mode in ("simulation", "guide"):
            out["info"] = f"mode {mode} : rien n'a été touché"
        if r.get("nouveaux_elements"):
            out["nouveaux_elements"] = r["nouveaux_elements"]
        return out


if __name__ == "__main__":       # python -m guilde.bureau capture : l'autorisation GNOME, une fois, devant le PC
    import sys
    if sys.argv[1:] == ["capture"]:
        print(f"capture : {len(Bureau(Path('/tmp')).capturer())} octets, l'autorisation est donnée")
