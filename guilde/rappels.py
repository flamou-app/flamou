"""Rappels : « rappelle-moi à 15 h d'appeler le garage ». Flamou prévient l'utilisateur, ou confie le travail à un agent.

Un rappel est une ligne de la table « rappels » : prevu → sonne → termine. Il survit donc à un arrêt du PC.
  murale      l'heure de l'horloge visée (« 2026-12-27T15:00 ») ; vide pour une durée (« dans 10 minutes »)
  instant     la même chose en secondes : c'est elle qui fait sonner
  repetition  la règle d'une série, avec les mots des routines (« chaque jour 08:00 », « lundi,jeudi 18:00 ») et, en plus,
              « chaque mois le 5 09:00 » et « chaque année le 3/1 09:00 »
  agent       à qui confier le travail à l'heure dite (vide : l'utilisateur est seulement prévenu)
  annonce_le  quand l'annonce est partie. Sonner et annoncer sont deux étapes notées dans la base, chacune faite une seule
              fois : ni double notification, ni rappel perdu si Flamou s'arrête entre les deux.

Un rappel confié à un agent est une tâche ordinaire : validations, permissions et marque « contenu externe » comme les
autres. Le programmer ne vaut jamais accord pour une action sensible.
"""

import re
import time
from datetime import date, datetime, timedelta

from . import heures, i18n
from .fichiers import FUSEAU, maintenant
from .heures import HeureAmbigue, HeureIncomprise, Moment, ajouter_mois, locale

TEXTE_MAX = 300
ACTIFS_MAX = 300                  # rappels à venir : un agent qui tourne en rond ne remplit pas la base
MANQUE = 5 * 60                   # secondes de retard à partir desquelles il est annoncé comme manqué
TACHE_EN_RETARD = 3600            # au-delà, le travail d'un agent ne part plus tout seul : l'utilisateur décide
FINIS_MONTRES = 30
JOURS_REP = r"(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)"
CLE_TEXTE, CLE_PC = "rappels:texte_visible", "rappels:notification_pc"


# --- répétitions ---------------------------------------------------------------------------------

def suivante(repetition: str, apres: datetime) -> datetime:
    """Prochaine fois strictement après « apres » (heure de l'horloge, sans fuseau)."""
    from .routines import prochaine
    if m := re.fullmatch(r"chaque mois le (\d{1,2}) (\d{2}):(\d{2})", repetition):
        jour, h, mn = map(int, m.groups())
        for n in range(3):
            t = datetime.combine(ajouter_mois(apres.date().replace(day=1), n, jour), datetime.min.time()).replace(hour=h, minute=mn)
            if t > apres:
                return t
    if m := re.fullmatch(r"chaque année le (\d{1,2})/(\d{1,2}) (\d{2}):(\d{2})", repetition):
        jour, mois, h, mn = map(int, m.groups())
        for an in range(apres.year, apres.year + 3):
            t = datetime.combine(ajouter_mois(date(an, mois, 1), 0, jour), datetime.min.time()).replace(hour=h, minute=mn)
            if t > apres:
                return t
    return prochaine(repetition, apres)


def lire_repetition(dite: str, premiere: datetime) -> str:
    """« tous les vendredis », « every weekday », « chaque mois »… : la règle, à l'heure de la première fois."""
    from .routines import JOURS, en_francais, prochaine
    q = heures.normaliser(dite)
    if q in ("", "non", "jamais", "aucune", "no", "none", "never", "une fois", "once"):
        return ""
    heure = f"{premiere:%H:%M}"
    q = re.sub(r"\s*(?:\ba |\bat )?\b\d{1,2}(?::\d{2}| ?h ?\d{0,2})$", "", q) if not re.search(r"\d+ (?:heures?|hours?|minutes?)$", q) else q
    if re.fullmatch(r"(?:(?:chaque|tous les|par) jours?|quotidien\w*|every ?day|daily)", q):
        return f"chaque jour {heure}"
    if re.fullmatch(r"(?:en semaine|(?:chaque|tous les) jours? (?:de semaine|ouvres?|ouvrables?)|(?:every )?weekdays?)", q):
        return f"en semaine {heure}"
    if re.fullmatch(r"(?:le|les|chaque|tous les)? ?week-?ends?|(?:every |on )?weekends?", q):
        return f"le week-end {heure}"
    if re.fullmatch(r"(?:chaque semaine|toutes les semaines|par semaine|hebdomadaire|weekly|every week)", q):
        return f"{JOURS[premiere.weekday()]} {heure}"
    if re.fullmatch(r"(?:chaque mois|tous les mois|par mois|mensuel|monthly|every month)", q):
        return f"chaque mois le {premiere.day} {heure}"
    if re.fullmatch(r"(?:chaque annee|tous les ans|chaque an|par an|annuel|yearly|annually|every year)", q):
        return f"chaque année le {premiere.day}/{premiere.month} {heure}"
    if m := re.fullmatch(r"(?:toutes les|chaque|every)(?: (\d+))? (heures?|hours?|minutes?)", q):
        regle = f"toutes les {int(m[1] or 1)} {'heures' if m[2][0] == 'h' else 'minutes'}"
        prochaine(regle, premiere)                       # refuse moins de cinq minutes
        return regle
    noms = [j.rstrip("s") for j in re.findall(r"[a-z]+", heures.normaliser(en_francais(q))) if j not in ("tous", "toutes", "le", "les", "chaque", "et", "every", "and", "on")]
    if noms and all(j in JOURS for j in noms):
        return ",".join(sorted(set(noms), key=JOURS.index)) + f" {heure}"
    raise HeureIncomprise(f"je ne comprends pas la répétition « {str(dite)[:60]} » : chaque jour, en semaine, le week-end, chaque "
                          "lundi, chaque semaine, chaque mois, chaque année ou toutes les 2 heures")


# --- dire une heure -------------------------------------------------------------------------------

def dire(instant: int, langue: str, la: float, fuseau=None) -> str:
    """« aujourd'hui à 15:00 », « demain (dimanche 27 décembre) à 09:00 », « lundi 4 janvier 2027 à 09:00 »."""
    d, ici = locale(instant, fuseau), locale(la, fuseau)
    t = lambda cle, **v: i18n.t("rappels." + cle, langue, **v)
    jour = i18n.t("rappels.date", langue, semaine=i18n.t(f"rappels.jour.{d.weekday()}", langue), jour=d.day,
                  mois=i18n.t(f"rappels.mois.{d.month}", langue)) + (t("date_an", an=d.year) if d.year != ici.year else "")
    ecart = (d.date() - ici.date()).days
    debut = (t("aujourdhui") if ecart == 0 else t("demain", jour=jour) if ecart == 1 else t("hier") if ecart == -1 else jour)
    return t("a_heure", jour=debut, heure=dire_heure(d, langue))


def dire_heure(d: datetime, langue: str) -> str:
    return f"{d:%H:%M}" if langue != "en" else f"{d.hour % 12 or 12}:{d.minute:02d} {'AM' if d.hour < 12 else 'PM'}"


def dire_attente(secondes: int, langue: str) -> str:
    """« dans 2 h 10 » : de quoi voir tout de suite une heure mal comprise."""
    minutes = max(0, round(secondes / 60))
    if minutes < 1:
        return i18n.t("rappels.dans_instant", langue)
    if minutes < 60:
        return i18n.t("rappels.dans_min", langue, n=minutes)
    if minutes < 24 * 60:
        h, mn = divmod(minutes, 60)
        return i18n.t("rappels.dans_h_min", langue, h=h, mn=f"{mn:02d}") if mn else i18n.t("rappels.dans_h", langue, h=h)
    jours = round(minutes / 1440)
    return i18n.t("rappels.dans_jour" if jours == 1 else "rappels.dans_jours", langue, n=jours)


def dire_repetition(regle: str, langue: str) -> str:
    if not regle or langue != "en":
        return regle
    from .routines import JOURS
    if m := re.fullmatch(r"chaque mois le (\d+) (.+)", regle):
        return f"every month on day {m[1]}, {m[2]}"
    if m := re.fullmatch(r"chaque année le (\d+)/(\d+) (.+)", regle):
        return f"every year on {m[2]}/{m[1]}, {m[3]}"
    for fr, en in (("chaque jour", "every day"), ("en semaine", "weekdays"), ("le week-end", "weekends"), ("toutes les", "every"),
                   ("heures", "hours"), *zip(JOURS, ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"))):
        regle = regle.replace(fr, en)
    return regle


def numero(ident) -> int:
    m = re.fullmatch(r"\s*(?:R-?)?(\d{1,12})\s*", str(ident), re.I)
    if not m:
        raise ValueError("numéro de rappel attendu (ex. R-3)")
    return int(m[1])


class Rappels:
    def __init__(self, base, equipe, reglages):
        self.base = base
        self.equipe = equipe
        self.reglages = reglages
        self.horloge = time.time           # remplacée dans les essais
        self.fuseau = FUSEAU
        self._recale = 0.0

    # --- réglages --------------------------------------------------------------------------------

    def preferences(self) -> dict:
        return {"texte_visible": bool(self.base.lire_etat(CLE_TEXTE, True)), "notification_pc": bool(self.base.lire_etat(CLE_PC, True))}

    def regler(self, quoi: str, oui: bool) -> dict:
        cles = {"texte_visible": CLE_TEXTE, "notification_pc": CLE_PC}
        if quoi not in cles:
            raise ValueError("réglage de rappel inconnu")
        self.base.ecrire_etat(cles[quoi], bool(oui))
        return self.preferences()

    # --- lire ------------------------------------------------------------------------------------

    def comprendre(self, quand: str) -> Moment:
        return heures.comprendre(quand, self.horloge(), self.reglages.langue(), self.fuseau)

    def dire(self, instant: int) -> str:
        return dire(instant, self.reglages.langue(), self.horloge(), self.fuseau)

    def attente(self, instant: int) -> str:
        return dire_attente(instant - int(self.horloge()), self.reglages.langue())

    def choix(self, e: HeureAmbigue) -> list[dict]:
        """Les deux sens d'une heure ambiguë : de quoi demander, puis de quoi répondre sans ambiguïté."""
        return [{"quand": m.murale, "dit": self.dire(m.instant)} for m in e.choix]

    def notes(self, m: Moment) -> str:
        lg = self.reglages.langue()
        h = dire_heure(locale(m.instant, self.fuseau), lg)
        cles = {"heure_supposee": "rappels.note.heure_supposee", "demain": "rappels.note.demain", "sautee": "rappels.note.sautee",
                "double": "rappels.note.double"}
        return " ".join(i18n.t(cles[n], lg, heure=h) for n in m.notes)

    def obtenir(self, ident) -> dict:
        r = self.base.un("SELECT * FROM rappels WHERE id=?", (numero(ident),))
        if r is None:
            raise ValueError(f"rappel R-{numero(ident)} introuvable")
        return dict(r)

    def fiche(self, r: dict) -> dict:
        """Un rappel tel que l'interface le montre."""
        lg = self.reglages.langue()
        return {**{k: r[k] for k in ("id", "texte", "etat", "murale", "instant", "repetition", "agent", "tache", "reports", "sonne_le")},
                "externe": bool(r["externe"]), "manque": bool(r["manque"]), "note": i18n.depuis_source(r["note"] or "", lg),
                "quand": self.dire(r["instant"]), "attente": self.attente(r["instant"]) if r["etat"] == "prevu" else "",
                "repetition_dite": dire_repetition(r["repetition"], lg),
                "agent_nom": self.equipe.nom("agent:" + r["agent"]) if r["agent"] else "",
                "par": self.equipe.nom("agent:" + r["par"]) if r["par"] != "utilisateur" else ""}

    def lister(self, etat: str) -> list[dict]:
        ordre = {"prevu": "instant, id", "sonne": "sonne_le DESC, id DESC", "termine": f"maj_le DESC, id DESC LIMIT {FINIS_MONTRES}"}[etat]
        return [dict(r) for r in self.base.tous(f"SELECT * FROM rappels WHERE etat=? ORDER BY {ordre}", (etat,))]

    def dernier_sonne(self) -> dict:
        sonnes = self.lister("sonne")
        if not sonnes:
            raise ValueError("aucun rappel n'attend en ce moment : donne son numéro (action=lister)")
        return sonnes[0]

    # --- écrire ----------------------------------------------------------------------------------

    def _texte(self, texte) -> str:
        t = " ".join(str(texte or "").split())
        if not t:
            raise ValueError("il manque ce qu'il faut rappeler")
        if len(t) > TEXTE_MAX:
            raise ValueError(f"rappel trop long ({len(t)} caractères, {TEXTE_MAX} au plus)")
        return t

    def _agent(self, agent) -> str:
        a = str(agent or "").strip().lstrip("@").removeprefix("agent:")
        if a and a not in self.equipe.agents():
            raise ValueError(f"agent inconnu : {a}")
        return a

    def _viser(self, quand: str, repete: str) -> tuple[Moment, str]:
        """Le moment et la règle de répétition. « tous les vendredis » à « 9 h » : le premier vendredi à venir."""
        try:
            m = self.comprendre(quand)
        except HeureAmbigue as e:
            # « en semaine à 9 h », dit à midi : une habitude, donc 9 h du matin, pas 21 h ce soir.
            matin = [c for c in e.choix if 6 <= locale(c.instant, self.fuseau).hour < 12]
            if not matin or not lire_repetition(repete, locale(matin[0].instant, self.fuseau)):
                raise
            m = min(matin, key=lambda c: c.instant)
        ici = locale(m.instant, self.fuseau).replace(second=0)
        regle = lire_repetition(repete, ici)
        if regle and not regle.startswith("toutes les"):
            premiere = suivante(regle, ici - timedelta(seconds=1))
            if premiere != ici:
                m = heures.moment(premiere, (), self.fuseau)
        return m, regle

    def apercevoir(self, quand: str, repete: str, ident=None) -> tuple[Moment, str]:
        """Ce que donnerait creer (ou modifier, avec un numéro ; « = » : même répétition), sans rien écrire. La règle est dite, pour l'interface."""
        r = self.obtenir(ident) if ident else None
        m, regle = self._viser(quand or (self._saisie(r) if r else ""), _mots(r["repetition"]) if r and repete == "=" else repete)
        return m, dire_repetition(regle, self.reglages.langue())

    def _saisie(self, r: dict) -> str:
        return locale(r["instant"], self.fuseau).isoformat(timespec="minutes")

    def creer(self, texte: str, quand: str, repete: str = "", agent: str = "", par: str = "utilisateur", fil: str = "",
              externe: bool = False) -> tuple[dict, Moment]:
        texte, agent = self._texte(texte), self._agent(agent)
        if self.base.un("SELECT COUNT(*) AS n FROM rappels WHERE etat='prevu'")["n"] >= ACTIFS_MAX:
            raise ValueError(f"déjà {ACTIFS_MAX} rappels à venir : retires-en d'abord")
        m, regle = self._viser(quand, repete)
        n = self._inserer(texte, m, regle, agent, par, fil, externe)
        self._signaler(n)
        return self.obtenir(n), m

    def _inserer(self, texte, m: Moment, regle, agent, par, fil, externe, serie=None) -> int:
        t = maintenant()
        return self.base.x("INSERT INTO rappels(texte, murale, instant, etat, repetition, serie, agent, par, fil, externe, cree_le, maj_le) "
                           "VALUES(?,?,?,'prevu',?,?,?,?,?,?,?,?)", (texte, m.murale, m.instant, regle, serie, agent, par, fil, int(externe), t, t)).lastrowid

    def modifier(self, ident, texte=None, quand=None, repete=None, agent=None, externe: bool = False) -> tuple[dict, Moment | None]:
        """Change ce qui est donné (None : inchangé). Un rappel terminé ou sonné repart avec sa nouvelle heure."""
        r = self.obtenir(ident)
        m, champs = None, {}
        if texte is not None:
            champs["texte"] = self._texte(texte)
        if agent is not None:
            champs["agent"] = self._agent(agent)
        if quand is None and r["etat"] != "prevu":
            if repete is not None:
                raise ValueError("ce rappel a déjà sonné : donne aussi sa nouvelle heure")
        elif quand is not None or repete is not None:
            regle = r["repetition"] if repete is None else repete
            m, champs["repetition"] = self._viser(quand or self._saisie(r), _mots(regle))
            champs.update(murale=m.murale, instant=m.instant, etat="prevu", manque=0, sonne_le=None, annonce_le=None, tache=None, note="")
        if externe:
            champs["externe"] = 1
        if champs:
            self._maj(r["id"], **champs)
        return self.obtenir(r["id"]), m

    def _maj(self, n: int, **champs) -> None:
        champs["maj_le"] = maintenant()
        self.base.x(f"UPDATE rappels SET {', '.join(f'{k}=?' for k in champs)} WHERE id=?", (*champs.values(), n))
        self._signaler(n)

    def _signaler(self, n: int) -> None:
        self.base.signaler("rappel_change", rappel=n)      # sans le texte : une page verrouillée ne l'apprend pas

    def _verifier_sonnerie(self, r: dict, sonnerie: str | None) -> None:
        """Le bouton d'une notification oubliée ne touche pas un rappel déjà traité, ou reporté, ou sonné de nouveau depuis."""
        if r["etat"] == "termine" or sonnerie is not None and (r["etat"] != "sonne" or r["sonne_le"] != sonnerie):
            raise ValueError(f"R-{r['id']} a déjà été traité")

    def reporter(self, ident=None, quand: str = "10 min", sonnerie: str | None = None) -> tuple[dict, Moment]:
        """« 10 min », « 1 h » : à partir de maintenant. « demain » : demain, à l'heure qui était prévue."""
        r = self.obtenir(ident) if ident not in (None, "") else self.dernier_sonne()
        self._verifier_sonnerie(r, sonnerie)
        q = heures.normaliser(quand) or "10 min"
        if re.fullmatch(r"\d{1,3} ?(?:min\w*|mn|h|heures?|hours?|jours?|days?|semaines?|weeks?)(?: ?\d{2})?|une? (?:demi|quart|heure|minute|jour|semaine).*|an? (?:half|quarter|hour|minute|day|week).*", q):
            q = "dans " + q
        if q in ("demain", "tomorrow"):
            prevu, ici = locale(r["instant"], self.fuseau), locale(self.horloge(), self.fuseau)
            m = heures.moment(datetime.combine(ici.date() + timedelta(days=1), prevu.time()), (), self.fuseau)
        else:
            m = self.comprendre(q)
        self._maj(r["id"], murale=m.murale, instant=m.instant, etat="prevu", manque=0, sonne_le=None, annonce_le=None, note="",
                  reports=r["reports"] + 1)
        return self.obtenir(r["id"]), m

    def terminer(self, ident=None, sonnerie: str | None = None) -> dict:
        """Fait. Pour une série, seule cette fois-ci est faite : la suivante attend déjà, ou elle est créée ici."""
        r = self.obtenir(ident) if ident not in (None, "") else self.dernier_sonne()
        self._verifier_sonnerie(r, sonnerie)
        with self.base.transaction():
            if r["etat"] == "prevu":
                self._suite(r, max(int(self.horloge()), r["instant"]))
            self._maj(r["id"], etat="termine", repetition="", annonce_le=r["annonce_le"] or maintenant())
        return self.obtenir(r["id"])

    def supprimer(self, ident) -> dict:
        """Efface ce rappel. Une série s'arrête quand on supprime sa prochaine fois."""
        r = self.obtenir(ident)
        self.base.x("DELETE FROM rappels WHERE id=?", (r["id"],))
        self._signaler(r["id"])
        return r

    # --- sonner (fil « rappels » de l'orchestrateur, chaque seconde) --------------------------------

    def tic(self) -> list[int]:
        """Fait sonner ce qui est dû. Rend les numéros."""
        t = int(self.horloge())
        if abs(t - self._recale) >= 60:
            if not self._recale:
                # Arrêt entre la sonnerie et la tâche : on ne sait pas si elle est partie, donc rien ne repart tout seul.
                self.base.x("UPDATE rappels SET annonce_le=NULL, note=? WHERE annonce_le='travail' AND tache IS NULL",
                            ("Flamou s'est arrêté au moment de lancer ce travail : lance-le si tu le veux encore.",))
            self._recale = t
            self._recaler()
        sonnes = []
        for r in self.base.tous("SELECT * FROM rappels WHERE etat='prevu' AND instant<=? ORDER BY instant, id", (t,)):
            if self._sonner(dict(r), t):
                sonnes.append(r["id"])
        return sonnes

    def _recaler(self) -> None:
        """Le PC a changé de fuseau : « 15 h » reste 15 h à l'horloge."""
        if hasattr(time, "tzset"):
            time.tzset()
        for r in self.base.tous("SELECT id, murale, instant FROM rappels WHERE etat='prevu' AND murale IS NOT NULL"):
            juste = heures.instant_de(datetime.fromisoformat(r["murale"]), self.fuseau)[0]
            if juste != r["instant"]:
                self.base.x("UPDATE rappels SET instant=? WHERE id=? AND etat='prevu' AND murale=?", (juste, r["id"], r["murale"]))
                self._signaler(r["id"])

    def _suite(self, r: dict, apres: int) -> None:
        """La fois suivante d'une série. Les fois passées pendant que le PC était éteint sont sautées, pas empilées."""
        if r["repetition"]:
            m = heures.moment(suivante(r["repetition"], locale(apres, self.fuseau)), (), self.fuseau)
            self._inserer(r["texte"], m, r["repetition"], r["agent"], r["par"], r["fil"], r["externe"], r["serie"] or r["id"])

    def _sonner(self, r: dict, t: int) -> bool:
        retard = t - r["instant"]
        with self.base.transaction():
            # Tout ou rien, et une seule fois : un autre passage (ou un report au même moment) trouve l'état changé.
            if not self.base.x("UPDATE rappels SET etat='sonne', sonne_le=?, annonce_le=?, manque=?, repetition='', maj_le=? "
                               "WHERE id=? AND etat='prevu' AND instant=?",
                               # Un travail s'annonce une fois confié (ou refusé), pas avant.
                               (maintenant(), "travail" if r["agent"] else None, int(retard >= MANQUE), maintenant(), r["id"], r["instant"])).rowcount:
                return False
            if r["serie"]:                 # la fois d'avant, jamais cochée : celle-ci la remplace
                self.base.x("UPDATE rappels SET etat='termine', annonce_le=COALESCE(annonce_le, sonne_le) WHERE etat='sonne' AND id<>? "
                            "AND (serie=? OR id=?)", (r["id"], r["serie"], r["serie"]))
            self._suite(r, t)
            if not r["agent"]:
                qui = r["par"] if r["par"] in self.equipe.agents() else self.equipe.hote() if self.equipe.agents() else ""
                if qui:
                    self.base.evenement(f"agent:{qui}", "guilde", f"Le rappel R-{r['id']} « {r['texte']} » vient de sonner"
                                        + (" (en retard, le PC était éteint)" if retard >= MANQUE else "") + ".", externe=bool(r["externe"]))
        if r["agent"]:
            if retard < TACHE_EN_RETARD:
                self._confier(r)
            else:
                self._maj(r["id"], note="Trop tard pour lancer ce travail sans toi : lance-le si tu le veux encore.")
            self._maj(r["id"], annonce_le=None)
        self._signaler(r["id"])
        return True

    def _confier(self, r: dict) -> int | None:
        """Le travail devient une tâche au tableau, avec les règles de toutes les tâches."""
        par = r["par"] if r["par"] in self.equipe.agents() and r["par"] != r["agent"] else "utilisateur"
        demande = (f"{r['texte']}\n\n[Guilde] Travail programmé (rappel R-{r['id']}), à faire maintenant. L'avoir programmé ne vaut pas "
                   "accord : envoyer, payer, publier, supprimer ou installer attend toujours la validation de l'utilisateur.")
        fil = f"prive:{r['agent']}"
        try:
            fil = self.equipe.fils.obtenir(r["fil"]).id if r["fil"] else fil
        except KeyError:
            pass                               # le salon où il a été demandé n'existe plus
        try:
            n = self.equipe.creer_tache(r["texte"][:80], demande, r["agent"], par, fil, externe=bool(r["externe"]))
        except (ValueError, KeyError) as e:
            self._maj(r["id"], note=f"Travail non confié : {e.args[0] if e.args else e}")
            return None
        self._maj(r["id"], tache=n, etat="termine", note="")
        return n

    def lancer(self, ident) -> dict:
        """L'utilisateur lance maintenant le travail d'un rappel resté en plan (agent en pause, PC éteint à l'heure dite)."""
        r = self.obtenir(ident)
        if not r["agent"] or r["etat"] != "sonne":
            raise ValueError(f"R-{r['id']} n'a pas de travail à lancer")
        if self._confier(r) is None:
            raise ValueError(self.obtenir(r["id"])["note"])
        return self.obtenir(r["id"])

    def a_annoncer(self) -> list[dict]:
        """Les rappels sonnés dont l'annonce n'est pas encore partie. Les rendre, c'est les prendre : jamais deux fois."""
        pris = []
        for r in self.base.tous("SELECT * FROM rappels WHERE sonne_le IS NOT NULL AND annonce_le IS NULL ORDER BY instant, id"):
            if self.base.x("UPDATE rappels SET annonce_le=? WHERE id=? AND annonce_le IS NULL", (maintenant(), r["id"])).rowcount:
                pris.append(dict(r))
        return pris


def _mots(regle: str) -> str:
    """Une règle enregistrée, relue par lire_repetition : elle prend l'heure de la nouvelle première fois."""
    if regle.startswith("chaque mois"):
        return "chaque mois"
    if regle.startswith("chaque année"):
        return "chaque année"
    return regle if regle.startswith("toutes les") else re.sub(r" \d{2}:\d{2}$", "", regle)
