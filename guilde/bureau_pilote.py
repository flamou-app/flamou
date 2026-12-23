"""Mode pilote du bureau : la vraie souris et le vrai clavier, pour les applications qui n'exposent rien.

Comme le mode « Pilote » de FreeFall : l'agent clique à une position de l'écran et tape au clavier. Sous Wayland, ça
passe par le portail RemoteDesktop (avec ScreenCast pour viser une position) : GNOME demande l'accord de l'utilisateur
la première fois, devant le PC, puis s'en souvient (jeton gardé dans la base). Le pilote s'arrête dès que
l'utilisateur touche la souris ou le clavier (temps d'inactivité de GNOME), et l'arrêt d'urgence le coupe.
Positions en millièmes de l'écran (0 à 1000), comme les donne le modèle de vision.
"""
from __future__ import annotations

import secrets
import time

BOUTON_GAUCHE = 272          # BTN_LEFT (evdev)
TOUCHES = {"entree": 0xFF0D, "enter": 0xFF0D, "tab": 0xFF09, "echap": 0xFF1B, "escape": 0xFF1B, "espace": 0x20,
           "retour": 0xFF08, "backspace": 0xFF08, "suppr": 0xFFFF, "delete": 0xFFFF, "haut": 0xFF52, "bas": 0xFF54,
           "gauche": 0xFF51, "droite": 0xFF53, "ctrl": 0xFFE3, "maj": 0xFFE1, "shift": 0xFFE1, "alt": 0xFFE9,
           "pageup": 0xFF55, "pagedown": 0xFF56, "debut": 0xFF50, "fin": 0xFF57}


def keysym(c: str) -> int:
    """Le keysym X d'un caractère : Latin-1 tel quel, le reste en Unicode (0x01000000 + code)."""
    n = ord(c)
    return n if 0x20 <= n <= 0xFF else 0x01000000 + n


class Pilote:
    def __init__(self, base=None):
        self.base = base
        self._c = None
        self._session = None
        self._flux = None                 # (node_id, largeur, hauteur)
        self._dernier = 0.0               # dernière action du pilote (time.monotonic)

    # --- portail ---
    def _requete(self, interface: str, methode: str, signature: str, args: tuple, options: dict) -> dict:
        from jeepney import DBusAddress, MatchRule, new_method_call
        from jeepney.bus_messages import message_bus
        from jeepney.io.blocking import Proxy
        jeton = "flamou" + secrets.token_hex(4)
        chemin = f"/org/freedesktop/portal/desktop/request/{self._c.unique_name[1:].replace('.', '_')}/{jeton}"
        regle = MatchRule(type="signal", interface="org.freedesktop.portal.Request", member="Response", path=chemin)
        Proxy(message_bus, self._c).AddMatch(regle)
        a = DBusAddress("/org/freedesktop/portal/desktop", bus_name="org.freedesktop.portal.Desktop", interface=interface)
        with self._c.filter(regle) as q:
            self._c.send_and_get_reply(new_method_call(a, methode, signature, (*args, {
                "handle_token": ("s", jeton), **options})), timeout=10)
            try:
                code, res = self._c.recv_until_filtered(q, timeout=60).body
            except TimeoutError:
                raise ValueError("GNOME attend l'accord de l'utilisateur à l'écran (fenêtre « contrôle à distance ») : "
                                 "il se donne une fois, devant le PC") from None
        if code != 0:
            raise ValueError("GNOME n'a pas donné la main : l'accord se donne une fois, devant le PC (python -m "
                             "guilde.bureau_pilote accord, voir docs/BUREAU.md)")
        return {k: v[1] for k, v in res.items()}

    def _appel(self, methode: str, signature: str, args: tuple) -> None:
        from jeepney import DBusAddress, new_method_call
        from jeepney.wrappers import unwrap_msg
        a = DBusAddress("/org/freedesktop/portal/desktop", bus_name="org.freedesktop.portal.Desktop",
                        interface="org.freedesktop.portal.RemoteDesktop")
        unwrap_msg(self._c.send_and_get_reply(new_method_call(a, methode, signature, (self._session, {}, *args)), timeout=5))

    def demarrer(self) -> None:
        if self._session is not None:
            return
        from jeepney.io.blocking import open_dbus_connection
        self._c = open_dbus_connection(bus="SESSION")
        try:
            rd, sc = "org.freedesktop.portal.RemoteDesktop", "org.freedesktop.portal.ScreenCast"
            s = self._requete(rd, "CreateSession", "a{sv}", (), {"session_handle_token": ("s", "flamou" + secrets.token_hex(4))})
            session = s["session_handle"]
            jeton = (self.base.lire_etat("bureau:pilote", {}) or {}).get("jeton") if self.base is not None else None
            options = {"types": ("u", 3), "persist_mode": ("u", 2)}           # souris + clavier, accord gardé
            if jeton:
                options["restore_token"] = ("s", jeton)
            self._requete(rd, "SelectDevices", "oa{sv}", (session,), options)
            self._requete(sc, "SelectSources", "oa{sv}", (session,), {"types": ("u", 1)})      # un écran
            r = self._requete(rd, "Start", "osa{sv}", (session, ""), {})
            node, props = r["streams"][0]
            largeur, hauteur = props["size"][1]
            if self.base is not None and r.get("restore_token"):
                self.base.ecrire_etat("bureau:pilote", {"jeton": r["restore_token"]})
            self._session, self._flux = session, (node, largeur, hauteur)
        except Exception:
            self._c.close()
            self._c = None
            raise

    # --- l'utilisateur garde la main ---
    def inactif_depuis(self) -> float:
        """Secondes depuis la dernière action à la souris ou au clavier (les nôtres comprises), d'après GNOME."""
        from jeepney import DBusAddress, new_method_call
        from jeepney.io.blocking import open_dbus_connection
        with open_dbus_connection(bus="SESSION") as c:
            a = DBusAddress("/org/gnome/Mutter/IdleMonitor/Core", bus_name="org.gnome.Mutter.IdleMonitor",
                            interface="org.gnome.Mutter.IdleMonitor")
            return c.send_and_get_reply(new_method_call(a, "GetIdletime"), timeout=3).body[0] / 1000

    def verifier_la_main(self) -> None:
        """L'utilisateur a bougé depuis notre dernière action (ou bouge maintenant) : le pilote s'arrête."""
        inactif = self.inactif_depuis()
        depuis_nous = time.monotonic() - self._dernier if self._dernier else None
        # Avant notre première action : personne depuis 2 s. Ensuite : rien depuis la nôtre (notre clic compte aussi
        # comme une action, sinon le pilote s'arrêterait lui-même au deuxième geste).
        if (inactif < 2) if depuis_nous is None else (inactif + 0.5 < depuis_nous):
            raise ValueError("l'utilisateur se sert de la souris ou du clavier : le pilote lui laisse la main")

    # --- actions ---
    def cliquer(self, x: float, y: float) -> str:
        self.demarrer()
        self.verifier_la_main()
        node, largeur, hauteur = self._flux
        px, py = max(0.0, min(1000.0, x)) / 1000 * largeur, max(0.0, min(1000.0, y)) / 1000 * hauteur
        self._appel("NotifyPointerMotionAbsolute", "oa{sv}udd", (node, px, py))
        self._appel("NotifyPointerButton", "oa{sv}iu", (BOUTON_GAUCHE, 1))
        self._appel("NotifyPointerButton", "oa{sv}iu", (BOUTON_GAUCHE, 0))
        self._dernier = time.monotonic()
        return f"clic à ({round(px)}, {round(py)}) px"

    def _touche(self, sym: int, etat: int) -> None:
        self._appel("NotifyKeyboardKeysym", "oa{sv}iu", (sym, etat))

    def taper(self, texte: str) -> str:
        self.demarrer()
        self.verifier_la_main()
        for c in texte:
            self._touche(keysym(c), 1)
            self._touche(keysym(c), 0)
        self._dernier = time.monotonic()
        return f"{len(texte)} caractères tapés"

    def touche(self, combo: str) -> str:
        self.demarrer()
        self.verifier_la_main()
        syms = [TOUCHES.get(k) or (keysym(k) if len(k) == 1 else None) for k in combo.lower().replace(" ", "").split("+")]
        if None in syms:
            raise ValueError(f"touche « {combo} » inconnue")
        for s in syms:
            self._touche(s, 1)
        for s in reversed(syms):
            self._touche(s, 0)
        self._dernier = time.monotonic()
        return f"touche {combo}"

    def defiler(self, x: float, y: float, direction: str | None) -> str:
        """La molette, là où est le pointeur (x, y en millièmes de l'écran) : ce qu'une application GTK 4 en fond
        n'expose pas à l'accessibilité. Molette discrète : 5 crans (haut, bas), 50 (debut, fin)."""
        crans = {"haut": -5, "bas": 5, "debut": -50, "fin": 50}.get(direction or "bas")
        if crans is None:
            raise ValueError("defiler : direction haut, bas, debut ou fin")
        self.demarrer()
        self.verifier_la_main()
        node, largeur, hauteur = self._flux
        px, py = max(0.0, min(1000.0, x)) / 1000 * largeur, max(0.0, min(1000.0, y)) / 1000 * hauteur
        self._appel("NotifyPointerMotionAbsolute", "oa{sv}udd", (node, px, py))
        self._appel("NotifyPointerAxisDiscrete", "oa{sv}ui", (0, crans))
        self._dernier = time.monotonic()
        return f"molette {direction or 'bas'} à ({round(px)}, {round(py)}) px"

    def arreter(self) -> None:
        if self._c is not None:
            self._c.close()                   # fermer la connexion ferme la session du portail
        self._c = self._session = self._flux = None


def nouveau(base=None) -> Pilote:
    """Le pilote de ce système : portail RemoteDesktop sous Linux, SendInput sous Windows (bureau_windows.py)."""
    import sys
    if sys.platform == "win32":
        from .bureau_windows import PiloteWindows
        return PiloteWindows(base)
    return Pilote(base)


if __name__ == "__main__":     # python -m guilde.bureau_pilote accord : GNOME demande l'accord, une fois, devant le PC
    import sys
    if sys.argv[1:] == ["accord"]:
        from .app import ouvrir
        g = ouvrir()
        try:
            p = Pilote(g.base)
            p.demarrer()
            print(f"accord donné : écran {p._flux[1]}×{p._flux[2]}, GNOME s'en souviendra")
            p.arreter()
        finally:
            g.fermer()
