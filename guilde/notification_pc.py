"""Une notification du bureau, sans navigateur : pour les rappels, quand aucune page de Flamou n'est sous les yeux de l'utilisateur.

Linux : le service de notifications du bureau (D-Bus, org.freedesktop.Notifications), avec des boutons s'il les gère. Windows : une
notification du système. Ses boutons passent par l'adresse « flamou: », que l'installateur confie à Flamou.exe ; sans elle (code
lancé sans installateur), elle n'en a pas. Ailleurs, ou sans bureau : rien, et montrer() le dit.
GUILDE_NOTIFICATIONS_PC=non les coupe (essais, serveur sans écran).
"""

import html
import os
import secrets
import threading
from typing import Callable

from . import systeme
from .produit import PRODUIT

ATTENTE = 26 * 3600        # secondes : au-delà, on n'écoute plus les boutons d'une notification oubliée


def permise() -> bool:
    return os.environ.get("GUILDE_NOTIFICATIONS_PC", "").strip().lower() not in ("non", "0", "off")


class NotificationsPC:
    def __init__(self):
        self._ouvertes: dict[str, int] = {}          # clé → numéro donné par le bureau
        self._jetons: dict[str, tuple[str, set[str], Callable[[str], None]]] = {}     # Windows : jeton → (clé, gestes proposés, quoi faire)
        self._verrou = threading.Lock()

    def montrer(self, cle: str, titre: str, corps: str, actions: list[tuple[str, str]], sur_action: Callable[[str], None]) -> bool:
        """actions : (identifiant, texte du bouton) ; « default » est le clic sur la notification. Faux : rien n'a pu s'afficher."""
        if not permise():
            return False
        try:
            return self._windows(cle, titre, corps, actions, sur_action) if systeme.WINDOWS else self._linux(cle, titre, corps, actions, sur_action)
        except Exception:  # noqa: BLE001 — pas de bureau, pas de D-Bus, service absent : l'interface et le téléphone restent
            return False

    def ouvertes(self) -> list[str]:
        with self._verrou:
            return list(self._ouvertes)

    def fermer(self, cle: str) -> None:
        with self._verrou:
            n = self._ouvertes.pop(cle, None)
            for j in [j for j, (c, *_) in self._jetons.items() if c == cle]:
                del self._jetons[j]
        if n is None:
            return
        if systeme.WINDOWS:
            threading.Thread(target=_powershell, args=(_RETIRER, {"FLAMOU_CLE": cle}), daemon=True).start()
            return
        try:
            with _connexion() as cx:
                cx.send_and_get_reply(_appel("CloseNotification", "u", (n,)), timeout=5)
        except Exception:  # noqa: BLE001
            pass

    def agir(self, jeton: str, geste: str) -> bool:
        """Le bouton d'une notification de Windows, rapporté par Flamou.exe. Un jeton ne sert qu'une fois."""
        with self._verrou:
            cle, gestes, sur_action = self._jetons.get(jeton, ("", set(), None))
            if sur_action is None or geste not in gestes:
                return False
            del self._jetons[jeton]
            self._ouvertes.pop(cle, None)
        sur_action(geste)
        return True

    def _windows(self, cle, titre, corps, actions, sur_action) -> bool:
        connu, boutons = _installee()
        jeton = secrets.token_urlsafe(18)
        with self._verrou:
            for j in [j for j, (c, *_) in self._jetons.items() if c == cle]:
                del self._jetons[j]
            if boutons:
                self._jetons[jeton] = (cle, {a for a, _ in actions}, sur_action)
        if not _powershell(_TOAST, {"FLAMOU_XML": _xml(titre, corps, actions if boutons else [], jeton), "FLAMOU_CLE": cle, "FLAMOU_NOM": PRODUIT if connu else _POWERSHELL}):
            with self._verrou:
                self._jetons.pop(jeton, None)
            return False
        if connu:
            with self._verrou:
                self._ouvertes[cle] = 0
        return True

    def _linux(self, cle, titre, corps, actions, sur_action) -> bool:
        if not os.environ.get("DBUS_SESSION_BUS_ADDRESS") and not os.environ.get("XDG_RUNTIME_DIR"):
            return False
        from jeepney import MatchRule, message_bus
        cx = _connexion()
        try:
            sait = cx.send_and_get_reply(_appel("GetCapabilities"), timeout=5).body[0]
            cx.send_and_get_reply(message_bus.AddMatch(MatchRule(type="signal", interface="org.freedesktop.Notifications",
                                                               path="/org/freedesktop/Notifications")), timeout=5)
            boutons = [x for paire in actions for x in paire] if "actions" in sait else []
            rep = cx.send_and_get_reply(_appel("Notify", "susssasa{sv}i", (
                PRODUIT, 0, "appointment-soon", titre, html.escape(corps, quote=False) if "body-markup" in sait else corps, boutons,
                {"category": ("s", "x-flamou.rappel"), "urgency": ("y", 1)}, 0)), timeout=5)
            if not isinstance(rep.body[0], int):
                raise OSError(str(rep.body))
        except BaseException:
            cx.close()
            raise
        with self._verrou:
            self._ouvertes[cle] = rep.body[0]
        threading.Thread(target=self._ecouter, args=(cx, cle, rep.body[0], sur_action), name=f"notification-{cle}", daemon=True).start()
        return True

    def _ecouter(self, cx, cle: str, n: int, sur_action) -> None:
        """Attend le bouton choisi ou la fermeture. La connexion reste ouverte : certains bureaux retirent une notification dont
        l'auteur est parti."""
        import time
        fin = time.monotonic() + ATTENTE
        try:
            while (reste := fin - time.monotonic()) > 0:
                m = cx.receive(timeout=reste)
                nom = m.header.fields.get(3)                 # 3 : le nom du signal
                if nom == "ActionInvoked" and m.body[0] == n:
                    sur_action(m.body[1])
                    break
                if nom == "NotificationClosed" and m.body[0] == n:
                    break
        except Exception:  # noqa: BLE001 — bureau fermé, ou action refusée : le rappel reste dans l'interface
            pass
        finally:
            with self._verrou:
                if self._ouvertes.get(cle) == n:
                    del self._ouvertes[cle]
            cx.close()


def _connexion():
    from jeepney.io.blocking import open_dbus_connection
    return open_dbus_connection(bus="SESSION")


def _appel(methode: str, signature: str | None = None, corps: tuple = ()):
    from jeepney import DBusAddress, new_method_call
    return new_method_call(DBusAddress("/org/freedesktop/Notifications", bus_name="org.freedesktop.Notifications",
                                      interface="org.freedesktop.Notifications"), methode, signature, corps)


_POWERSHELL = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"      # sans installateur : à son nom

# Tout ce qui varie passe par l'environnement, jamais dans le script : aucun rappel ne peut y glisser une commande.
_TOAST = """
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType = WindowsRuntime] | Out-Null
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml($env:FLAMOU_XML)
$n = [Windows.UI.Notifications.ToastNotification]::new($x)
$n.Tag = $env:FLAMOU_CLE
$n.Group = 'rappels'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:FLAMOU_NOM).Show($n)
"""
_RETIRER = f"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.UI.Notifications.ToastNotificationManager]::History.Remove($env:FLAMOU_CLE, 'rappels', '{PRODUIT}')
"""


def _installee() -> tuple[bool, bool]:
    """Ce que l'installateur a inscrit pour cet utilisateur : (le nom et l'icône de Flamou, l'adresse « flamou: » de ses boutons)."""
    try:
        import winreg
    except ImportError:
        return False, False

    def existe(cle: str) -> bool:
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software\\Classes\\" + cle))
            return True
        except OSError:
            return False
    connu = existe(f"AppUserModelId\\{PRODUIT}")
    return connu, connu and existe("flamou\\shell\\open\\command")


def _xml(titre: str, corps: str, actions: list[tuple[str, str]], jeton: str) -> str:
    """Avec des boutons, elle reste à l'écran jusqu'à ce qu'on y touche, comme un réveil."""
    e = lambda t: html.escape("".join(c for c in t if c >= " " or c == "\n"), quote=True)
    lien = lambda geste: f'activationType="protocol" {{}}="{e(f"flamou:{geste}/{jeton}")}"'
    boutons = "".join(f'<action content="{e(nom)}" {lien(a).format("arguments")}/>' for a, nom in actions if a != "default")
    tete = (' scenario="reminder"' if boutons else "") + (" " + lien("default").format("launch") if any(a == "default" for a, _ in actions) else "")
    return (f'<toast{tete}><visual><binding template="ToastGeneric"><text>{e(titre)}</text><text>{e(corps)}</text></binding></visual>'
            + (f"<actions>{boutons}</actions>" if boutons else "") + "</toast>")


def _powershell(script: str, variables: dict[str, str]) -> bool:
    try:
        return systeme.courir(systeme.powershell(script), env={**systeme.env_minimal(), **variables}, capture_output=True, timeout=20).returncode == 0
    except Exception:  # noqa: BLE001 — PowerShell bloqué ou trop lent : l'interface et le téléphone restent
        return False
