"""Routines et responsabilités : travail que les agents font d'eux-mêmes, à heure fixe ou sur événement.

Réglages : donnees/routines.yaml (lisible, modifiable par l'utilisateur ou depuis l'interface). Une routine :
  agent        qui la fait
  salon        à la place d'agent : la routine est confiée à tout un salon. Chaque membre apporte sa part
               dans le salon, puis l'animateur conclut (ou répond RIEN). Le débat ne notifie pas l'utilisateur :
               seule la conclusion, s'il y a quelque chose à signaler.
  quand        « chaque jour 07:30 », « en semaine 09:00 », « lundi,jeudi 18:00 », « toutes les 2 heures »
  evenement    à la place de quand : tache_terminee, tache_bloquee, fichier:<chemin>, webhook,
               page:<adresse> (page web surveillée ; « quand » dit alors à quel rythme la relire, par
               défaut toutes les heures, et l'agent reçoit ce qui a changé — voir guilde/pages.py)
  consigne     ce que l'agent doit faire
  genre        routine (défaut), responsabilite (mission permanente, visible dans Activité),
               matin (résumé du matin préparé par Guilde), consolidation (rangement de la mémoire)
  actif        true/false (pause)

Une routine reste silencieuse quand il n'y a rien à signaler : l'agent répond RIEN, et l'utilisateur n'est
pas dérangé. Sinon, le message arrive dans la conversation privée avec l'agent, ou dans le salon (et une
notification).
Chaque exécution est gardée dans l'historique (table routines_execs).
"""

import json
import os
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from .produit import PRODUIT
from . import pages, systeme
from .rappels import Rappels
from .fichiers import FUSEAU, ecrire_atomique, maintenant

EXEMPLE = """\
# Routines : ce que les agents font d'eux-mêmes. Voir guilde/routines.py pour le format.
matin:
  agent: majordome
  genre: matin
  quand: chaque jour 07:30
  consigne: >-
    Fais à l'utilisateur le point du matin à partir des faits ci-dessous : ce qui est fini, ce qui est
    bloqué, ce qui l'attend (cartes, leçons). Cinq lignes au plus, l'essentiel d'abord.
  actif: true
consolidation:
  genre: consolidation
  quand: chaque jour 03:30
  consigne: Rangement de la mémoire (doublons, faits périmés, journal du jour).
  actif: true
"""

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
GENRES = ("routine", "responsabilite", "matin", "consolidation")
EVENEMENTS = ("tache_terminee", "tache_bloquee", "webhook")
NOM = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
RIEN = "RIEN"
RYTHME_PAGE = "toutes les 1 heure"
GRACE_CONSOLIDATION = timedelta(hours=3)       # 03:30 + 3 h : vérifiée avant le point du matin (07:30)
ATTENTE_CONSOLIDATION_MAX = timedelta(hours=6)  # en file depuis plus longtemps : signalée quand même
SILENCE = (f"\n\n[Guilde] Si tu n'as rien d'utile à signaler à l'utilisateur, réponds seulement : {RIEN}. "
           "Sinon, écris directement le message pour l'utilisateur (il le recevra tel quel, avec une notification : "
           "inutile de passer par prevenir_utilisateur).")
PART = ("\n\n[Guilde] Chacun à son tour : dis en quelques lignes ce que ta spécialité voit ici (un risque, un "
        "chiffre, une idée), sans répéter les autres. L'animateur conclura ensuite pour l'utilisateur. Réponds "
        f"{RIEN} seulement si ta spécialité n'a vraiment rien à y voir.")


def en_francais(quand: str) -> str:
    """Un horaire écrit en anglais (« every day 07:30 », « Monday,Thursday 18:00 ») dans les mots que lit « prochaine ».
    Un horaire déjà en français ne change pas."""
    q = " ".join(str(quand).split())
    for motif, mots in ((r"every day|daily", "chaque jour"), (r"(?:every |on )?weekdays?", "en semaine"), (r"(?:on |every )?(?:the )?weekends?", "le week-end"),
                        (r"every hour|hourly", "toutes les 1 heure"), (r"every (\d+) hours?", r"toutes les \1 heures"), (r"every (\d+) (?:minutes?|min)", r"toutes les \1 minutes")):
        q = re.sub(rf"\b(?:{motif})\b", mots, q, flags=re.I)
    for en, fr in zip(("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"), JOURS):
        q = re.sub(rf"\b{en}s?\b", fr, q, flags=re.I)
    return re.sub(r"\s*,\s*", ",", q)


def _heure(texte: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d{1,2})[:h](\d{2})", texte.strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError(f"heure attendue (ex. 07:30), pas « {texte} »")
    return int(m.group(1)), int(m.group(2))


def prochaine(quand: str, apres: datetime) -> datetime:
    """Prochaine exécution strictement après `apres`."""
    q = " ".join(quand.lower().split())
    m = re.fullmatch(r"toutes les (\d+) (minutes?|heures?)", q)
    if m:
        n = int(m.group(1))
        if n < 1 or (m.group(2).startswith("minute") and n < 5):
            raise ValueError("toutes les 5 minutes au plus souvent")
        return apres + (timedelta(minutes=n) if m.group(2).startswith("minute") else timedelta(hours=n))
    jours_txt, _, heure = q.rpartition(" ")
    h, mn = _heure(heure)
    if jours_txt == "chaque jour":
        jours = set(range(7))
    elif jours_txt == "en semaine":
        jours = set(range(5))
    elif jours_txt == "le week-end":
        jours = {5, 6}
    else:
        noms = [j.strip() for j in jours_txt.split(",")]
        if not noms or any(j not in JOURS for j in noms):
            raise ValueError("quand : « chaque jour 07:30 », « en semaine 09:00 », « lundi,jeudi 18:00 », "
                             "« le week-end 10:00 » ou « toutes les 2 heures »")
        jours = {JOURS.index(j) for j in noms}
    t = apres.replace(hour=h, minute=mn, second=0, microsecond=0)
    if t <= apres:
        t += timedelta(days=1)
    while t.weekday() not in jours:
        t += timedelta(days=1)
    return t


def _date(s: str) -> datetime:
    return datetime.fromisoformat(s)


class Routines:
    def __init__(self, donnees: Path, base, equipe, fils):
        self.donnees = donnees
        self.fichier = donnees / "routines.yaml"
        self.base = base
        self.equipe = equipe
        self.fils = fils
        self.rappels = Rappels(base, equipe, equipe.reglages)      # ponctuels ou répétés : guilde/rappels.py
        self.veilleurs: list = []    # autres vérifications périodiques (ex. expiration des comptes)
        self.lire_page = pages.lire
        self.en_fond = True          # les pages se lisent hors de la vigie (une lecture peut durer 20 s)
        self._lectures: set[str] = set()
        self._verrou = threading.Lock()

    # --- réglages ----------------------------------------------------------------

    def creer_exemple(self) -> None:
        if not self.fichier.exists():
            ecrire_atomique(self.fichier, EXEMPLE)

    def config(self) -> dict:
        if not self.fichier.exists():
            return {}
        return yaml.safe_load(self.fichier.read_text(encoding="utf-8")) or {}

    def verifier(self, nom: str, r: dict) -> dict:
        if not NOM.match(nom) or systeme.nom_reserve(nom):
            raise ValueError("nom de routine : minuscules, chiffres, - et _ seulement")
        genre = r.get("genre", "routine")
        if genre not in GENRES:
            raise ValueError(f"genre : {', '.join(GENRES)}")
        if r.get("salon"):
            r["salon"] = str(r["salon"]).removeprefix("salon:")
            r.pop("agent", None)
            if genre not in ("routine", "responsabilite"):
                raise ValueError("un salon ne fait que des routines et des responsabilités")
            self.salon(r)
            if not str(r.get("consigne", "")).strip():
                raise ValueError("consigne : ce que le salon doit faire")
        elif genre != "consolidation":
            if not r.get("agent"):
                raise ValueError("agent : qui fait la routine ?")
            if r["agent"] not in self.equipe.agents():
                raise ValueError(f"agent inconnu : {r['agent']}")
            if not str(r.get("consigne", "")).strip():
                raise ValueError("consigne : ce que l'agent doit faire")
        ev = str(r.get("evenement") or "")
        if ev.startswith("page:"):
            r["evenement"] = "page:" + pages.verifier_url(ev[5:])
        elif bool(r.get("quand")) == bool(ev):
            raise ValueError("une routine a soit « quand » (horaire), soit « evenement » "
                             "(sauf une page surveillée : « quand » dit alors à quel rythme la relire)")
        if r.get("quand"):
            prochaine(str(r["quand"]), datetime.now(FUSEAU))
        if ev and ev not in EVENEMENTS and not ev.startswith(("fichier:", "page:")):
            raise ValueError(f"evenement : {', '.join(EVENEMENTS)}, fichier:<chemin> ou page:<adresse>")
        return r

    def salon(self, r: dict):
        try:
            fil = self.fils.obtenir(f"salon:{r['salon']}")
        except KeyError:
            fil = None
        if fil is None or fil.type != "salon":
            raise ValueError(f"salon inconnu : {r['salon']}")
        return fil

    def enregistrer(self, nom: str, r: dict | None) -> None:
        """Crée, modifie (r) ou retire (None) une routine dans routines.yaml."""
        c = self.config()
        if r is None:
            if nom not in c:
                raise ValueError(f"routine inconnue : {nom}")
            del c[nom]
            self._copie_page(nom).unlink(missing_ok=True)
        else:
            c[nom] = self.verifier(nom, {k: v for k, v in r.items() if v not in (None, "")})
            self.base.ecrire_etat(f"routine:{nom}:dernier", maintenant())   # pas de rattrapage à la création
            if self._page(c[nom]):        # première lecture tout de suite : elle sert de point de départ
                self.base.ecrire_etat(f"routine:{nom}:vue", (datetime.now(FUSEAU) - timedelta(days=1)).isoformat())
        ecrire_atomique(self.fichier, "# Routines : voir guilde/routines.py pour le format.\n"
                        + yaml.safe_dump(c, allow_unicode=True, sort_keys=False))

    def regler(self, nom: str, **changements) -> None:
        c = self.config()
        if nom not in c:
            raise ValueError(f"routine inconnue : {nom}")
        self.enregistrer(nom, {**c[nom], **changements})

    def lister(self) -> list[dict]:
        out = []
        for nom, r in self.config().items():
            d = {"nom": nom, **r, "genre": r.get("genre", "routine"), "actif": r.get("actif", True),
                 "dernier": self.base.lire_etat(f"routine:{nom}:dernier")}
            if r.get("salon"):
                try:
                    d["animateur"] = self.salon(r).animateur
                except ValueError as e:
                    d["erreur"] = str(e)
            if (url := self._page(r)) and d["actif"]:
                d["prochaine"] = prochaine(self._rythme(r), self._reference(nom, "vue")).isoformat(timespec="seconds")
                if (e := self.base.lire_etat(f"routine:{nom}:page_erreur")):
                    d["erreur"] = f"{url} : {e}"
            elif r.get("quand") and d["actif"]:
                try:
                    d["prochaine"] = prochaine(str(r["quand"]), self._reference(nom)).isoformat(timespec="seconds")
                except ValueError as e:
                    d["erreur"] = str(e)
            d["historique"] = [dict(x) for x in self.base.tous(
                "SELECT * FROM routines_execs WHERE nom=? ORDER BY id DESC LIMIT 10", (nom,))]
            out.append(d)
        return out

    # --- déclenchement (appelé par la vigie de l'orchestrateur) ----------------------

    def _reference(self, nom: str, quoi: str = "dernier") -> datetime:
        d = self.base.lire_etat(f"routine:{nom}:{quoi}")
        if d is None:
            d = maintenant()
            self.base.ecrire_etat(f"routine:{nom}:{quoi}", d)
        return _date(d)

    @staticmethod
    def _page(r: dict) -> str | None:
        ev = str(r.get("evenement") or "")
        return ev[5:] if ev.startswith("page:") else None

    @staticmethod
    def _rythme(r: dict) -> str:
        return str(r.get("quand") or RYTHME_PAGE)

    def verifier_echeances(self, maintenant_: datetime | None = None) -> list[str]:
        """Met en file les routines à faire. Un PC éteint à l'heure prévue : une seule exécution en retard."""
        t = maintenant_ or datetime.now(FUSEAU)
        lances = []
        for nom, r in self.config().items():
            if not r.get("actif", True):
                continue
            try:
                if (url := self._page(r)):
                    if prochaine(self._rythme(r), self._reference(nom, "vue")) <= t:
                        self.base.ecrire_etat(f"routine:{nom}:vue", t.isoformat(timespec="seconds"))
                        self._lire_en_fond(nom, url, t)
                elif r.get("quand"):
                    if prochaine(str(r["quand"]), self._reference(nom)) <= t:
                        lances.append(self.declencher(nom, t=t))
                elif str(r.get("evenement", "")).startswith("fichier:"):
                    if (quoi := self._fichier_change(nom, str(r["evenement"])[8:])):
                        lances.append(self.declencher(nom, quoi, t=t))
            except ValueError:
                continue
        lances += self._evenements_taches(t)
        self.surveiller_consolidation(t)
        for v in self.veilleurs:
            v(t)
        return lances

    def _lire_en_fond(self, nom: str, url: str, t: datetime) -> None:
        with self._verrou:
            if nom in self._lectures:
                return
            self._lectures.add(nom)

        def lire():
            try:
                self.surveiller_page(nom, url, t)
            finally:
                with self._verrou:
                    self._lectures.discard(nom)
        if self.en_fond:
            threading.Thread(target=lire, name=f"page-{nom}", daemon=True).start()
        else:
            lire()

    def _copie_page(self, nom: str) -> Path:
        return self.donnees / "pages" / f"{nom}.txt"

    def surveiller_page(self, nom: str, url: str, t: datetime | None = None) -> str | None:
        """Relit la page ; si son texte a changé depuis la dernière fois, met la routine en file avec la
        différence. La première lecture (ou une nouvelle adresse) sert de point de départ, sans rien lancer."""
        cle_err = f"routine:{nom}:page_erreur"
        try:
            texte = self.lire_page(url)
        except ValueError as e:
            if self.base.lire_etat(cle_err) is None:      # prévenu une fois, pas à chaque relecture
                self._noter(nom, maintenant(), "echec", f"{url} : {e}")
            self.base.ecrire_etat(cle_err, str(e))
            return None
        self.base.ecrire_etat(cle_err, None)
        cle = f"routine:{nom}:page"
        avant = self.base.lire_etat(cle) or {}
        copie = self._copie_page(nom)
        self.base.ecrire_etat(cle, {"url": url, "empreinte": pages.empreinte(texte)})
        ancien = copie.read_text(encoding="utf-8") if copie.exists() else None
        copie.parent.mkdir(parents=True, exist_ok=True)
        ecrire_atomique(copie, texte)
        if avant.get("url") != url or ancien is None or avant.get("empreinte") == pages.empreinte(texte):
            return None
        diff = pages.difference(ancien, texte)
        if not diff:
            return None
        return self.declencher(nom, f"la page {url} a changé", t=t, externe=diff)

    def _fichier_change(self, nom: str, chemin: str) -> str | None:
        p = Path(os.path.expanduser(chemin))
        try:
            st = p.stat()
            signature = [st.st_mtime_ns, st.st_size]
        except OSError:
            signature = None
        cle = f"routine:{nom}:fichier"
        avant = self.base.lire_etat(cle, "inconnu")
        self.base.ecrire_etat(cle, signature)
        if avant == "inconnu" or avant == signature:
            return None
        return f"le fichier {chemin} a {'disparu' if signature is None else 'changé'}"

    def _evenements_taches(self, t: datetime) -> list[str]:
        cle = "routines:taches_vues"
        dernier = self.base.lire_etat(cle)
        haut = self.base.un("SELECT MAX(id) AS m FROM taches_historique")["m"] or 0
        if dernier is None:
            self.base.ecrire_etat(cle, haut)
            return []
        lignes = self.base.tous("SELECT h.*, t.titre, t.raison_blocage FROM taches_historique h JOIN taches t "
                                "ON t.id=h.tache WHERE h.id>? AND h.evenement IN ('terminee','bloquee') ORDER BY h.id",
                                (dernier,))
        self.base.ecrire_etat(cle, haut)
        lances = []
        for nom, r in self.config().items():
            ev = r.get("evenement")
            if not r.get("actif", True) or ev not in ("tache_terminee", "tache_bloquee"):
                continue
            for x in lignes:
                if ev == f"tache_{x['evenement']}":
                    quoi = f"T-{x['tache']} « {x['titre']} » est {x['evenement']}" + (
                        f" ({x['raison_blocage']})" if x["evenement"] == "bloquee" and x["raison_blocage"] else "")
                    lances.append(self.declencher(nom, quoi, t=t))
        return lances

    def declencher(self, nom: str, evenement: str | None = None, t: datetime | None = None,
                   externe: str | None = None) -> str:
        """Met une exécution en file (aussi « lancer maintenant » et les webhooks)."""
        r = self.config().get(nom)
        if r is None:
            raise ValueError(f"routine inconnue : {nom}")
        quand = (t or datetime.now(FUSEAU)).isoformat(timespec="seconds")
        self.base.ecrire_etat(f"routine:{nom}:dernier", quand)
        if r.get("genre") == "consolidation":
            self.equipe.enfiler("consolidation", None, None)
            self._noter(nom, quand, "lancee", "consolidation mise en file")
        else:
            # Une routine de salon tourne au nom de l'animateur (en pause, il la retient), dans le salon.
            agent, fil = ((self.salon(r).animateur, f"salon:{r['salon']}") if r.get("salon")
                          else (r["agent"], f"routine:{nom}"))
            self.equipe.base.x(
                "INSERT INTO file(type, agent, fil, priorite, charge, etat, essais, cree_le, maj_le) "
                "VALUES('routine', ?, ?, 4, ?, 'attente', 0, ?, ?)",
                (agent, fil, json.dumps({"nom": nom, "declenche_le": quand, "evenement": evenement,
                                         **({"externe": externe} if externe else {})}, ensure_ascii=False),
                 maintenant(), maintenant()))
            self.equipe.reveil()
        return nom

    # --- consolidation de nuit surveillée ----------------------------------------------

    def alerter_consolidation(self, nom: str, debut: str, texte: str) -> None:
        """La consolidation de nuit a échoué ou n'a pas tourné : noté pour le point du matin, et une alerte
        (notification) dans la conversation du Majordome pour que l'utilisateur le voie au réveil."""
        self._noter(nom, debut, "signale", texte)
        self.equipe.prevenir(f"ALERTE : {texte}")

    def surveiller_consolidation(self, t: datetime) -> None:
        """Chaque passage prévu de la consolidation est vérifié GRACE_CONSOLIDATION après l'heure : si elle n'a ni
        fini depuis, ni n'attend encore dans la file, l'utilisateur est prévenu (une fois par passage manqué)."""
        for nom, r in self.config().items():
            if r.get("genre") != "consolidation" or not r.get("actif", True) or not r.get("quand"):
                continue
            try:
                limite = t - GRACE_CONSOLIDATION
                prevu = prochaine(str(r["quand"]), limite - timedelta(days=8))
                while (suivant := prochaine(str(r["quand"]), prevu)) <= limite:
                    prevu = suivant
            except ValueError:
                continue
            if prevu > limite or prevu < _date(self.base.lire_etat(f"routine:{nom}:surveillee_depuis") or
                                               self._surveillee_depuis(nom, t)):
                continue
            cle = f"routine:{nom}:alerte"
            if self.base.lire_etat(cle) == prevu.isoformat():
                continue
            fin = self.base.lire_etat("derniere_consolidation", "")
            if fin and _date(fin) >= prevu:
                continue
            attente = self.base.un("SELECT cree_le FROM file WHERE type='consolidation' "
                                   "AND etat IN ('attente','en_cours') ORDER BY id LIMIT 1")
            if attente and _date(attente["cree_le"]) >= limite - ATTENTE_CONSOLIDATION_MAX:
                continue             # en file depuis peu (PC rallumé tard, agents occupés) : elle va passer
            self.base.ecrire_etat(cle, prevu.isoformat())
            heure = prevu.strftime("%H:%M")
            texte = (f"la consolidation de nuit (prévue à {heure}) attend encore dans la file : la mémoire n'a pas "
                     f"été rangée cette nuit." if attente else
                     f"la consolidation de nuit (prévue à {heure}) n'a pas tourné"
                     + (f" ; la dernière date du {fin[:10]} à {fin[11:16]}." if fin else ".")
                     + " La mémoire n'a pas été rangée. Tu peux la relancer depuis Routines (« lancer maintenant »).")
            self.alerter_consolidation(nom, prevu.isoformat(timespec="seconds"), texte)

    def _surveillee_depuis(self, nom: str, t: datetime) -> str:
        """Première surveillance : on ne signale pas les nuits d'avant (Guilde vient d'être mis à jour)."""
        debut = t.isoformat(timespec="seconds")
        self.base.ecrire_etat(f"routine:{nom}:surveillee_depuis", debut)
        return debut

    def _noter(self, nom: str, debut: str, resultat: str, texte: str, externe: bool = False) -> None:
        self.base.x("INSERT INTO routines_execs(nom, debut, fin, resultat, texte, externe) VALUES(?,?,?,?,?,?)",
                    (nom, debut, maintenant(), resultat, texte[:4000], int(externe)))

    # --- exécution (dans l'orchestrateur, une génération à la fois) -------------------

    def fil(self, nom: str, agent: str):
        fid = f"routine:{nom}"
        try:
            return self.fils.obtenir(fid)
        except KeyError:
            from .fils import Fil
            return self.fils._creer(Fil(id=fid, type="routine", nom=f"Routine {nom}", membres=[agent]))

    def executer(self, charge: dict, moteur, annulation=None) -> dict:
        nom, debut = charge["nom"], charge["declenche_le"]
        r = self.config().get(nom)
        if r is None:
            return {"ignore": "routine retirée"}
        if r.get("salon"):
            return self._executer_salon(nom, r, charge, moteur, annulation)
        agent = r["agent"]
        consigne = str(r["consigne"]).strip()
        page, meta = self._contenu_page(r, charge)
        if r.get("genre") == "matin":
            faits, faits_externes = self._faits(debut)
            if faits_externes:
                meta = {**(meta or {}), "externe": True}
            if not faits:
                self._noter(nom, debut, "rien", "rien de neuf : pas de message")
                return {"rien": True}
            consigne += f"\n\nFaits (préparés par {PRODUIT}) :\n" + "\n".join(f"- {f}" for f in faits)
        if charge.get("evenement"):
            consigne += f"\n\nÉvénement : {charge['evenement']}."
        fil = self.fil(nom, agent)
        self.equipe.publier(fil.id, "guilde", f"Routine « {nom} » ({debut[:16].replace('T', ' ')}).\n{consigne}{page}"
                            f"{SILENCE}", meta=meta, ref=f"routine:{nom}:{debut}:{charge.get('evenement') or ''}",
                            cibles=[])
        avant = self._dernier_id()
        res = moteur.tour(agent, fil.id, annulation=annulation)
        texte = res.texte.strip() if res else ""
        if not texte:
            der = self.base.un("SELECT texte FROM journal WHERE fil=? AND auteur=? AND type='message' ORDER BY id DESC LIMIT 1",
                               (fil.id, f"agent:{agent}"))
            texte = (der["texte"] if der else "").strip()
        if not texte or re.sub(r"[\s.*`]", "", texte).upper() == RIEN:
            if (deja := self._deja_prevenu(agent, avant)):
                self._noter(nom, debut, "signale", deja)
                return {"signale": True, "texte": deja}
            self._noter(nom, debut, "rien", texte or "(pas de réponse)")
            return {"rien": True}
        externe = self.base.contexte_externe(agent, fil.id)
        self.prevenir(agent, texte, origine=f"routine « {nom} »", externe=externe)
        self._noter(nom, debut, "signale", texte, externe)
        return {"signale": True, "texte": texte}

    def _executer_salon(self, nom: str, r: dict, charge: dict, moteur, annulation=None) -> dict:
        """Chaque membre (sauf l'animateur) apporte sa part, puis l'animateur conclut. Reprend là où il en
        était si l'utilisateur l'a interrompu : les membres qui ont déjà parlé ne reparlent pas."""
        debut, salon = charge["declenche_le"], self.salon(r)
        evenement = charge.get("evenement") or ""
        meta = {"routine": nom}
        ref = f"routine:{nom}:{debut}:{evenement}"
        consigne = str(r["consigne"]).strip() + (f"\n\nÉvénement : {evenement}." if evenement else "")
        page, en_plus = self._contenu_page(r, charge)
        if self.equipe.publier(salon.id, "guilde", f"Routine « {nom} » confiée au salon "
                               f"({debut[:16].replace('T', ' ')}).\n{consigne}{page}{PART}",
                               meta={**meta, **(en_plus or {})}, ref=ref, cibles=[]) is not None:
            self.base.ecrire_etat(f"debat:{salon.id}", {"n": 0, "synthese": False})
        cle = f"routine:{nom}:salon"
        suivi = self.base.lire_etat(cle) or {}
        if suivi.get("debut") != debut:
            suivi = {"debut": debut, "faits": []}
        for m in salon.membres:
            if m == salon.animateur or m in suivi["faits"] or self.equipe.etat_agent(m) != "actif":
                continue
            moteur.tour(m, salon.id, annulation=annulation)
            suivi["faits"].append(m)
            self.base.ecrire_etat(cle, suivi)
        anim = salon.animateur
        self.equipe.publier(salon.id, "guilde", f"@{anim} : conclus la routine « {nom} » pour l'utilisateur, d'après ce "
                            f"que chacun a apporté.{SILENCE}", meta=meta, ref=ref + ":conclusion", cibles=[])
        avant = self._dernier_id()
        res = moteur.tour(anim, salon.id, annulation=annulation)
        texte = res.texte.strip() if res else ""
        if not texte:
            der = self.base.un("SELECT texte FROM journal WHERE fil=? AND auteur=? AND type='message' ORDER BY id DESC LIMIT 1",
                               (salon.id, f"agent:{anim}"))
            texte = (der["texte"] if der else "").strip()
        if not texte or re.sub(r"[\s.*`]", "", texte).upper() == RIEN:
            if (deja := self._deja_prevenu(anim, avant)):
                self._noter(nom, debut, "signale", deja)
                return {"signale": True, "texte": deja}
            self._noter(nom, debut, "rien", texte or "(pas de réponse)")
            return {"rien": True}
        # La conclusion est déjà dans le salon : ce message ne sert qu'à prévenir l'utilisateur (notification).
        self.equipe.publier(salon.id, "guilde", f"Message de Salon {salon.nom} (routine « {nom} ») : la conclusion de "
                            f"{self.equipe.nom('agent:' + anim)} t'attend dans le salon.", meta=meta,
                            ref=ref + ":signale", cibles=[])
        self._noter(nom, debut, "signale", texte, self.base.contexte_externe(anim, salon.id))
        return {"signale": True, "texte": texte}

    def _dernier_id(self) -> int:
        return self.base.un("SELECT MAX(id) AS m FROM journal")["m"] or 0

    def _deja_prevenu(self, agent: str, depuis: int) -> str | None:
        """L'agent a prévenu l'utilisateur avec l'outil prevenir_utilisateur, puis répondu RIEN : c'est bien un signalement."""
        r = self.base.un("SELECT texte FROM journal WHERE fil=? AND auteur='guilde' AND id>? AND texte LIKE 'Message de %' "
                         "ORDER BY id DESC LIMIT 1", (f"prive:{agent}", depuis))
        return r["texte"].split(" :\n", 1)[-1] if r else None

    def _contenu_page(self, r: dict, charge: dict) -> tuple[str, dict | None]:
        """Pour une page surveillée : ce qui a changé ou, lancée à la main, la page telle qu'elle est. Contenu
        externe : le message est marqué, et le tour de l'agent avec (jamais un ordre)."""
        from .outils import externe
        url = self._page(r)
        if not url:
            return "", None
        if charge.get("externe"):
            return ("\n\nCe qui a changé (« - » retiré, « + » ajouté ; les autres lignes situent le changement) :\n" + externe("page web", charge["externe"]),
                    {"externe": True})
        try:
            texte = self.lire_page(url)
        except ValueError as e:
            return f"\n\nLa page {url} ne se lit pas : {e}.", None
        coupe = texte[:pages.EXTRAIT_MAX] + ("\n[… coupé]" if len(texte) > pages.EXTRAIT_MAX else "")
        return f"\n\nLa page {url} aujourd'hui :\n" + externe("page web", coupe), {"externe": True}

    def prevenir(self, agent: str, texte: str, origine: str = "", externe: bool = False) -> None:
        """Un agent écrit de lui-même à l'utilisateur, dans leur conversation privée (avec notification)."""
        entete = f"Message de {self.equipe.nom('agent:' + agent)}" + (f" ({origine})" if origine else "")
        self.equipe.publier(f"prive:{agent}", "guilde", f"{entete} :\n{texte}",
                            meta={"externe": True} if externe else None, cibles=[])

    def faits_du_matin(self, jusqua: str) -> list[str]:
        return self._faits(jusqua)[0]

    def _faits(self, jusqua: str) -> tuple[list[str], bool]:
        """Ce qui s'est passé depuis le dernier point du matin, et ce qui attend l'utilisateur ; et si une partie vient d'un
        contenu externe (titre de tâche, commande demandée, page surveillée)."""
        externe = False
        depuis = self.base.lire_etat("routine:matin:faits_depuis") or (_date(jusqua) - timedelta(days=1)).isoformat()
        self.base.ecrire_etat("routine:matin:faits_depuis", jusqua)
        faits = []
        for h in self.base.tous("SELECT h.tache, h.evenement, t.titre, t.raison_blocage, t.externe FROM taches_historique h "
                                "JOIN taches t ON t.id=h.tache WHERE h.cree_le>? AND h.cree_le<=? "
                                "AND h.evenement IN ('terminee','bloquee','creation') ORDER BY h.id", (depuis, jusqua)):
            externe = externe or bool(h["externe"])
            mot = {"terminee": "terminée", "bloquee": "bloquée", "creation": "créée"}[h["evenement"]]
            faits.append(f"T-{h['tache']} « {h['titre']} » {mot}"
                         + (f" : {h['raison_blocage']}" if h["evenement"] == "bloquee" and h["raison_blocage"] else ""))
        for v in self.base.tous("SELECT id, agent, resume, externe FROM validations WHERE etat='attente' ORDER BY id"):
            externe = externe or bool(v["externe"])
            faits.append(f"carte V-{v['id']} en attente : {self.equipe.nom('agent:' + v['agent'])} veut {v['resume'][:160]}")
        f_lecons = self.donnees / "a-valider" / "lecons.jsonl"
        if f_lecons.exists():
            n = sum(1 for l in f_lecons.read_text(encoding="utf-8").splitlines() if '"attente"' in l)
            if n:
                faits.append(f"{n} leçon(s) proposée(s) à valider")
        for x in self.base.tous("SELECT nom, texte, externe FROM routines_execs WHERE resultat='signale' AND fin>? AND nom<>'matin' "
                                "ORDER BY id", (depuis,)):
            externe = externe or bool(x["externe"])
            faits.append(f"routine « {x['nom']} » a signalé : {x['texte'][:200]}")
        return faits, externe
