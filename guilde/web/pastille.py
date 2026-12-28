"""« 1 » sur l'icône de Flamou : le nombre de conversations où une réponse finie t'attend, et le signal, une seule fois, quand
une conversation vient de finir (réponse ou tâche). Un établi de groupe compte pour un, quand plus personne n'y travaille."""

import os
import sys
import time
from collections.abc import Callable

REDIRE_S = 30           # le dock peut démarrer après Flamou, ou redémarrer : on lui redit le nombre
LIRE_S = 1.2
ICONES = ("flamou.desktop",)

# Ce qui mérite d'être vu : une réponse, une tâche terminée, une alerte, un message de routine, une carte encore à décider.
_A_VOIR = """j.type='message' AND (j.auteur LIKE 'agent:%' OR (j.auteur='guilde' AND (j.texte LIKE 'T-% est terminée par %'
  OR j.texte LIKE 'ALERTE%' OR j.texte LIKE 'Message de %' OR (j.texte LIKE 'Carte de validation%'
  AND EXISTS(SELECT 1 FROM validations v WHERE v.fil=j.fil AND v.etat='attente')))))"""
_AU_TRAVAIL = "SELECT 1 FROM file x WHERE x.fil={} AND x.etat IN ('attente','en_cours') AND x.type IN ('message','tour','routine')"


def travaille(base, fil: str) -> bool:
    return bool(base.un(_AU_TRAVAIL.format("?"), (fil,)))


def nombre(base, muets=()) -> int:
    """Les conversations finies que tu n'as pas encore vues."""
    lignes = base.tous(f"""SELECT f.id FROM fils f WHERE f.type IN ('prive','salon') AND NOT EXISTS({_AU_TRAVAIL.format('f.id')})
        AND EXISTS(SELECT 1 FROM journal j WHERE j.fil=f.id AND {_A_VOIR}
        AND j.id>COALESCE((SELECT dernier FROM lectures WHERE agent='utilisateur' AND fil=f.id), 0))""")
    return sum(r["id"] not in muets for r in lignes)


class Fins:
    """Retient les réponses publiées, et dit « fini » quand leur conversation est calme : un seul signal par travail."""

    def __init__(self, base, emettre: Callable[[dict], None], horloge=time.monotonic):
        self._heure = horloge
        self._base, self._emettre, self._en_vue = base, emettre, {}
        self._dits: dict[str, float] = {}

    def noter(self, r, notif: dict | None) -> None:
        """La carte de validation a sa clochette : elle ne compte pas ici."""
        if notif and not r["texte"].startswith("Carte de validation"):
            tache = r["auteur"] == "guilde" and tache_finie(r["texte"])
            self._en_vue[r["fil"]] = {"type": "fini", "fil": r["fil"], "auteur": r["auteur"], "tache": tache, "notif": notif}

    def passer(self) -> None:
        for fil in [f for f in self._en_vue if not travaille(self._base, f)]:
            self._emettre(self._en_vue.pop(fil))
            self._dits[fil] = self._heure()

    def tout_juste(self) -> set[str]:
        """Finies à l'instant : ta page, si elle est devant toi, a le temps de dire « lu » avant que le « 1 » n'apparaisse."""
        t = self._heure()
        self._dits = {f: q for f, q in self._dits.items() if t - q < LIRE_S}
        return {*self._dits, *self._en_vue}


def tache_finie(texte: str) -> bool:
    return texte.startswith("T-") and " est terminée par " in texte.split("\n", 1)[0]


class Dock:
    """Le nombre sur l'icône, dans le dock d'Ubuntu et les autres docks qui suivent la même convention (Unity LauncherEntry).
    Sous Windows, c'est l'application de bureau qui le dessine sur son bouton de la barre des tâches (fenetre : le lui dire).
    Ailleurs, la page s'en charge (navigator.setAppBadge). Une panne ici ne gêne jamais Flamou."""

    def __init__(self, horloge=time.monotonic, fenetre: Callable[[int], None] | None = None):
        self._fenetre = fenetre if sys.platform == "win32" else None
        self._heure, self._c, self._dit, self._quand, self._pause = horloge, None, 0, 0.0, 0.0
        self.actif = (sys.platform == "linux" or self._fenetre is not None) and os.environ.get("GUILDE_NOTIFICATIONS_PC") != "non"

    def montrer(self, n: int) -> None:
        t = self._heure()
        if not self.actif or t < self._pause or (n == self._dit and (not n or self._fenetre is not None or t - self._quand < REDIRE_S)):
            return
        try:
            self._envoyer(n)
            self._dit, self._quand = n, t
        except Exception:  # noqa: BLE001 — pas de session de bureau, ou coupée : on réessaiera
            self._pause = t + REDIRE_S
            self.fermer()

    def _envoyer(self, n: int) -> None:
        if self._fenetre is not None:
            return self._fenetre(n)
        from jeepney import DBusAddress, new_signal
        if self._c is None:         # gardée ouverte : le dock efface le nombre quand la connexion se ferme
            from jeepney.io.blocking import open_dbus_connection
            self._c = open_dbus_connection(bus="SESSION")
        for icone in ICONES:
            self._c.send(new_signal(DBusAddress("/io/github/flamou", interface="com.canonical.Unity.LauncherEntry"), "Update", "sa{sv}",
                                    (f"application://{icone}", {"count": ("x", n), "count-visible": ("b", n > 0)})))

    def fermer(self) -> None:
        c, self._c = self._c, None
        if c is not None:
            try:
                c.close()
            except OSError:
                pass
