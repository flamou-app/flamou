"""Le travail en équipe : qui parle quand, délégation, tableau des tâches, passations, garde-fous.

Tout passe par le journal (ce que l'utilisateur peut relire) et par la file d'attente persistée
(ce que l'orchestrateur exécute, une génération à la fois). Priorités : 1 = l'utilisateur attend la
réponse ; 2 = débat ou décision que l'utilisateur vient de lancer ; 3 = travail d'équipe en arrière-plan.
"""

import json
import re
import unicodedata
from datetime import datetime, timedelta
from typing import Callable

from .produit import PRODUIT
from .base import Base
from .config import Config
from .fichiers import maintenant
from .fiches import charger_agent, lister_agents
from .fils import Fil, Fils
from . import pannes
from .reglages import Reglages

MAX_INTERVENTIONS = 6      # réponses d'agents par débat, après un message de l'utilisateur
MAX_PASSATIONS = 8         # par tâche
MAX_PROFONDEUR = 3         # délégations en cascade
MAX_QUESTIONS_DM = 6       # questions entre deux agents, par heure
RELANCES = 5               # relances d'un responsable qui finit son tour sans avancer
ECHEANCE = timedelta(hours=12)      # au-delà : la tâche est bloquée et l'utilisateur prévenu
BUDGET_TOKENS = 500_000    # tokens lus + générés pour une tâche (modifier un gros dépôt en lit beaucoup)
MAX_RELECTURES = 3         # relectures d'une même PR par un agent
TITRE_RELECTURE = "Relecture de la PR n°"
STATUTS_OUVERTS = ("a_faire", "en_cours", "relecture")
EVENEMENTS_TABLEAU = {"creation": "confiée", "passation": "passation", "terminee": "terminée", "bloquee": "bloquée",
                      "relancee": "relancée", "annulee": "annulée", "relecture": "en relecture", "note": "avancement",
                      "en_attente": "en attente", "demarree": "démarre", "relue": "relue"}
PRIORITES_TRAVAIL = {"tour": 3, "routine": 4, "importation": 6, "compactage": 5, "rechauffage": 6, "consolidation": 7}


def _externe(oui) -> dict | None:
    """Marque d'un message venu, même en partie, de contenu externe (marques.py) : le tour qui le lit est marqué."""
    return {"externe": True} if oui else None


def _plat(t: str) -> str:
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()



POLITESSE = re.compile(
    r"^(merci|je t'en prie|je vous en prie|de rien|c'est not[eé]|bien re[cç]u|avec plaisir|ravi|content)", re.I)
DEMANDE = re.compile(r"\?|\b(peux-tu|pouvez-vous|pourrais-tu|merci de|il faut|v[eé]rifie|cherche|propose|"
                     r"pr[eé]pare|r[eé]dige|envoie|corrige|ajoute|calcule|fais)\b", re.I)


def politesse_seulement(texte: str) -> bool:
    """Un message d'agent qui ne fait que remercier ou accuser réception : il ne demande rien à personne."""
    debut = re.sub(r"^(@[\w-]+[\s,:!]*)+", "", texte.strip().strip("*_ ")).strip("*_ ")
    return bool(POLITESSE.match(debut)) and not DEMANDE.search(texte) and len(texte) < 1200


class Equipe:
    def __init__(self, cfg: Config, base: Base, fils: Fils):
        self.cfg = cfg
        self.base = base
        self.fils = fils
        self.reglages = Reglages(cfg.donnees)
        self.competences = None                                              # « /nom » : lancer une compétence
        self.identites = None      # identité apprise : l'expérience y entre à chaque tâche terminée
        self.espaces = None        # espaces.Espaces : qui vérifie le travail de qui dans un projet
        self.choix_ia = None       # choix de l'IA par conversation (claude.py) : renfort externe d'un projet
        self.reveil: Callable[[], None] = lambda: None                       # branché par l'orchestrateur
        self.sur_publication: Callable[[Fil, str, str, int], None] = lambda *a: None

    # --- agents ---------------------------------------------------------------

    def agents(self) -> list[str]:
        return lister_agents(self.cfg.donnees)

    def hote(self) -> str:
        """La conversation où prévenir l'utilisateur : celle du Majordome s'il est là, sinon du premier agent actif."""
        agents = self.agents()
        libres = [a for a in agents if self.etat_agent(a) == "actif"] or agents
        return "majordome" if "majordome" in agents or not libres else next((a for a in libres if a != "forgeron"), libres[0])

    def prevenir(self, texte: str, agent: str = "") -> None:
        """Un message de l'application à l'utilisateur. Sans agent installé, il n'y a encore personne à prévenir."""
        agents = self.agents()
        if agents:
            self.publier(f"prive:{agent if agent in agents else self.hote()}", "guilde", texte, cibles=[])

    def etat_agent(self, agent: str) -> str:
        r = self.base.un("SELECT etat FROM agents_etat WHERE agent=?", (agent,))
        return r["etat"] if r else "actif"

    def regler_etat(self, agent: str, etat: str) -> None:
        if etat not in ("actif", "pause", "inactif"):
            raise ValueError("état : actif, pause ou inactif")
        charger_agent(self.cfg.donnees, agent)
        self.base.x("INSERT INTO agents_etat(agent, etat) VALUES(?,?) ON CONFLICT(agent) DO UPDATE SET etat=excluded.etat",
                    (agent, etat))
        self.reveil()

    def nom(self, auteur: str) -> str:
        if auteur == "utilisateur":
            return self.reglages.nom_utilisateur()
        if auteur == "guilde":
            return PRODUIT
        aid = auteur.removeprefix("agent:")
        try:
            return charger_agent(self.cfg.donnees, aid).nom
        except KeyError:
            return aid

    def est_utilisateur(self, qui: str) -> bool:
        """Un agent parle de l'utilisateur comme il veut : son nom, « moi », « l'utilisateur »."""
        return str(qui).strip().lstrip("@").replace("’", "'").lower() in (
            "utilisateur", "l'utilisateur", "moi", self.reglages.nom_utilisateur().lower())

    def carte(self, agent: str) -> dict:
        a = charger_agent(self.cfg.donnees, agent)
        c = a.carte
        return {"id": a.id, "nom": a.nom, "specialite": c.get("specialite", ""),
                "competences": [x.get("description", x.get("id", "")) if isinstance(x, dict) else str(x)
                                for x in c.get("competences", [])],
                "role": c.get("role", ""), "etat": self.etat_agent(a.id)}

    def annuaire(self, besoin: str = "", sauf: str | None = None) -> list[dict]:
        cartes = [self.carte(a) for a in self.agents() if a != sauf]
        if self.identites is not None:
            for c in cartes:
                exp = [x["texte"] for x in self.identites.par_rubrique(c["id"])["experience"]]
                if exp:
                    c["experience"] = {"taches_menees": len(exp), "recentes": exp[-3:]}
        if besoin:
            mots = {m for m in re.findall(r"\w{4,}", _plat(besoin))}
            cartes.sort(key=lambda c: -len(mots & set(re.findall(r"\w{4,}", _plat(json.dumps(c, ensure_ascii=False))))))
        return cartes

    def relecteur(self, sauf: set[str]) -> str | None:
        for a in self.agents():
            if a not in sauf and self.etat_agent(a) == "actif" and self.carte(a)["role"] == "relecteur":
                return a
        return None

    def relecteur_de(self, t: dict, qui: str) -> str | None:
        """Qui relit le travail de qui, une fois fini : dans un projet, l'agent que l'espace désigne (verifie_par),
        à chaque tâche ; ailleurs, le relecteur général, pour une tâche importante."""
        if t["relue"]:
            return None
        projet = self.fils.racine(self.fils.obtenir(f"tache:{t['id']}")).projet
        v = self.espaces.verificateur(qui, projet) if self.espaces is not None else None
        if v and v in self.agents() and self.etat_agent(v) == "actif":
            return v
        return self.relecteur({qui, t["demandeur"]}) if t["importance"] == "haute" else None

    def demander_relecture_pr(self, projet: str, pr: str, branche: str, vers: str, auteur: str, fil: str,
                              externe: bool = False) -> int | None:
        """PR proposée hors d'une tâche (conversation avec l'utilisateur) : l'agent qui vérifie l'auteur reçoit la relecture.
        Une seule à la fois par PR, et MAX_RELECTURES en tout : ensuite, l'utilisateur tranche."""
        v = self.espaces.verificateur(auteur) if self.espaces is not None else None
        if not v or v not in self.agents() or self.etat_agent(v) != "actif":
            return None
        numero = pr.rstrip("/").rsplit("/", 1)[-1]
        cle = f"relecture_pr:{projet}:{numero}"
        e = self.base.lire_etat(cle) or {"taches": []}
        if len(e["taches"]) >= MAX_RELECTURES or (e["taches"] and self.tache(e["taches"][-1])["statut"] in STATUTS_OUVERTS):
            return None
        # La demande de départ, mot pour mot : la description de la PR dit ce que l'auteur croit avoir fait.
        mots = [r["texte"].strip()[:1200] for r in self.base.tous(
            "SELECT texte FROM journal WHERE fil=? AND auteur='utilisateur' AND type='message' ORDER BY id DESC LIMIT 2", (fil,))][::-1]
        demande = ("\n\nCe que l'utilisateur a demandé, mot pour mot :\n" + "\n".join(f"« {m} »" for m in mots)) if mots else ""
        avant = ""
        if e["taches"] and (fin := [h["details"] for h in self.historique(e["taches"][-1]) if h["evenement"] == "passation"]):
            verdict = str(fin[-1].get("fait") or "")
            if not re.match(r"\W*ok\b", verdict, re.I):       # un « OK » d'avant l'empêcherait de juger à neuf
                avant = f"\n\nTon verdict d'avant (vérifie que c'est corrigé) : {verdict[:1500]}"
        n = self.creer_tache(
            f"{TITRE_RELECTURE} {numero} ({projet})",
            f"Relis {pr} (branche {branche}, dépôt {projet}), préparée par {self.nom_qui(auteur)}. Ta copie du dépôt est "
            "déjà sur cette version : tu peux lire les fichiers et lancer les tests. Le changement : "
            f"projet_commande(projet=\"{projet}\", commande=\"git diff --stat origin/{vers}...HEAD\"), puis le même sans "
            "--stat, un fichier à la fois (-- chemin). Suis-le jusqu'au bout : ce qui l'appelle, ce qui lui est envoyé, et "
            "ce que la personne verra ou entendra vraiment. Un code propre qui ne donne pas ce que l'utilisateur a demandé est à "
            f"reprendre. Tu ne corriges rien : tu juges.{demande}{avant}",
            v, auteur, fil, criteres="Dans passer_la_main, « fait » commence par « OK » ou par « À REPRENDRE : » suivi de "
                                     "ce qu'il faut corriger (fichier, ligne, pourquoi). OK seulement si cette PR, fusionnée "
                                     "seule, donne à la personne ce que l'utilisateur a demandé. Un défaut qu'elle verrait (message "
                                     "illisible, étape impossible) est à reprendre ici, jamais « dans une autre PR ».",
            externe=externe)
        self.base.ecrire_etat(cle, {"taches": e["taches"] + [n]})
        return n

    def branche_a_relire(self, fil: str, projet: str) -> str | None:
        """Fil d'une relecture de PR : la branche à relire (la copie du relecteur part de là)."""
        m = re.fullmatch(r"tache:(\d+)", fil)
        t = self.tache(int(m.group(1))) if m else None
        if not t or not t["titre"].startswith(TITRE_RELECTURE):
            return None
        m = re.search(r"\(branche (guilde/[\w./-]+), dépôt ([^)]+)\)", t["demande"])
        return m.group(1) if m and m.group(2) == projet else None

    def relecture(self, agent: str, branche: str, projet: str = "", numero: int | None = None) -> dict:
        """Où en est la relecture d'une PR : celle demandée exprès, sinon celle de la tâche de sa branche."""
        if demandees := (self.base.lire_etat(f"relecture_pr:{projet}:{numero}") or {}).get("taches"):
            t = self.tache(demandees[-1])
            fin = [h["details"] for h in self.historique(t["id"]) if h["evenement"] == "passation"]
            if t["statut"] in STATUTS_OUVERTS:
                return {"etat": "en_cours", "par": self.nom_qui(t["responsable"])}
            if t["statut"] == "terminee" and fin:
                ok = re.match(r"\W*ok\b", fin[-1]["fait"], re.I)
                return {"etat": "relue" if ok else "a_reprendre", "par": self.nom_qui(fin[-1]["de"])}
        m = re.match(r"guilde/tache-(\d+)(?:-|$)", branche)
        t = self.tache(int(m.group(1))) if m else None
        faites = [h for h in self.historique(t["id"]) if h["evenement"] == "relecture"] if t else []
        if t and t["relue"] and faites:
            return {"etat": "relue", "par": self.nom_qui(faites[-1]["qui"])}
        v = self.espaces.verificateur(agent) if self.espaces is not None and agent else None
        if t and t["statut"] in STATUTS_OUVERTS:
            return {"etat": "en_cours", "par": self.nom_qui(v) if v else ""}
        return {"etat": "pas_relue", "par": self.nom_qui(v)} if v else {}

    # --- file d'attente -------------------------------------------------------

    def enfiler(self, type_: str, agent: str | None, fil: str | None, priorite: int | None = None,
                charge: dict | None = None) -> int:
        """Ajoute un travail. Un même travail déjà en attente n'est pas doublé (sa priorité monte au besoin)."""
        priorite = priorite or PRIORITES_TRAVAIL.get(type_, 3)
        if type_ != "message":
            deja = self.base.un("SELECT id, priorite FROM file WHERE type=? AND agent IS ? AND fil IS ? AND etat='attente'",
                                (type_, agent, fil))
            if deja:
                if priorite < deja["priorite"]:
                    self.base.x("UPDATE file SET priorite=? WHERE id=?", (priorite, deja["id"]))
                self.reveil()
                return deja["id"]
        t = maintenant()
        id_ = self.base.x("INSERT INTO file(priorite, type, agent, fil, charge, cree_le, maj_le) VALUES(?,?,?,?,?,?,?)",
                          (priorite, type_, agent, fil, json.dumps(charge or {}, ensure_ascii=False), t, t)).lastrowid
        self.reveil()
        return id_

    # --- publication et tours de parole --------------------------------------

    def mentions(self, texte: str, membres: list[str], auteur: str) -> list[str]:
        """@identifiant ou @Nom ; @tous pour tout le monde. Dans l'ordre d'apparition."""
        out = []
        noms = {}
        for m in membres:
            noms[_plat(m)] = m
            noms[_plat(self.nom(f"agent:{m}")).replace(" ", "")] = m
        for jeton in re.findall(r"@([\w-]+)", _plat(texte)):
            if jeton in ("tous", "toutes", "tout", "all", "equipe"):
                out += membres
            elif jeton in noms:
                out.append(noms[jeton])
        return [m for m in dict.fromkeys(out) if f"agent:{m}" != auteur]

    def reactions_json(self, reactions: list | None) -> list[dict]:
        """Enrichit les réactions persistées avec le nom affiché de chaque auteur."""
        out = []
        for x in reactions or []:
            if isinstance(x, dict) and x.get("emoji") and x.get("par"):
                out.append({"emoji": x["emoji"], "par": x["par"], "nom": self.nom(x["par"]),
                            **({"le": x["le"]} if x.get("le") else {})})
        return out

    def reagir(self, fil_id: str, message_id: int, par: str, emoji: str | None = None,
               retirer: bool = False) -> list[dict]:
        """Pose, bascule, remplace ou retire une réaction sur un message et diffuse le signal SSE."""
        brutes = self.base.reagir_message(fil_id, message_id, par, emoji=emoji, retirer=retirer)
        enrichies = self.reactions_json(brutes)
        self.base.signaler("reaction", fil=fil_id, message=int(message_id), reactions=enrichies)
        return enrichies

    def publier(self, fil_id: str, auteur: str, texte: str, meta: dict | None = None, ref: str | None = None,
                cibles: list[str] | None = None, priorite: int | None = None) -> int | None:
        """Écrit un message dans un fil et réveille ceux qui doivent répondre. Idempotent avec ref."""
        fil = self.fils.obtenir(fil_id)
        if auteur == "utilisateur" and texte.startswith("/") and self.competences is not None:
            from .competences import COMMANDE, developper_commande
            consigne = developper_commande(self.competences, texte)
            if consigne and fil.type == "prive" and not ref:
                # Une compétence compte souvent plus d'étapes qu'une réponse n'a d'actions : elle devient une
                # tâche (25 actions par tour, relance automatique), rattachée à cette conversation.
                jid = self.base.journaliser(fil.id, auteur, texte, "message", meta, ref)
                self.sur_publication(fil, auteur, texte, jid)
                nom = COMMANDE.match(texte.strip()).group(1)
                self.creer_tache(f"/{nom}", consigne, fil.membres[0], "utilisateur", fil.id,
                                 criteres="La compétence refaite jusqu'au bout, avec le résultat demandé")
                return jid
            texte = consigne or texte
        jid = self.base.journaliser(fil.id, auteur, texte, "message", meta, ref)
        if jid is None:
            return None
        self.sur_publication(fil, auteur, texte, jid)
        for agent, prio in self._destinataires(fil, auteur, texte, meta or {}, cibles, priorite):
            self.enfiler("tour", agent, fil.id, prio)
        if auteur.startswith("agent:") and fil.type == "dm":
            self._renvoyer_reponse_dm(fil, auteur, texte, bool((meta or {}).get("externe")))
        return jid

    def _destinataires(self, fil: Fil, auteur: str, texte: str, meta: dict,
                       cibles: list[str] | None, priorite: int | None) -> list[tuple[str, int]]:
        if cibles is not None:
            return [(a, priorite or 3) for a in cibles]
        if fil.type == "prive":
            agent = fil.membres[0]
            if auteur == f"agent:{agent}":
                return []
            return [(agent, 1 if auteur == "utilisateur" else (priorite or 3))]
        if fil.type == "salon":
            return self._tour_de_parole(fil, auteur, texte)
        if fil.type == "dm":
            if auteur.startswith("agent:") and meta.get("question"):
                autre = [m for m in fil.membres if f"agent:{m}" != auteur]
                return [(autre[0], 3)] if autre else []
            return []
        if fil.type == "tache" and auteur == "utilisateur":
            t = self.tache(int(fil.suffixe))
            return [(t["responsable"], 2)] if t and t["statut"] in STATUTS_OUVERTS else []
        return []

    def _tour_de_parole(self, salon: Fil, auteur: str, texte: str) -> list[tuple[str, int]]:
        cle = f"debat:{salon.id}"
        debat = self.base.lire_etat(cle, {"n": 0, "synthese": False})
        if auteur == "utilisateur":
            self.base.ecrire_etat(cle, {"n": 0, "synthese": False})
            cibles = self.mentions(texte, salon.membres, auteur) or [salon.animateur]
            if len(cibles) > 1 and salon.animateur in cibles:
                # L'animateur parle en dernier, pour conclure après avoir lu les autres.
                cibles = [a for a in cibles if a != salon.animateur] + [salon.animateur]
            return [(a, 1 if i == 0 else 2) for i, a in enumerate(cibles)]
        if not auteur.startswith("agent:"):
            return []
        debat["n"] += 1
        self.base.ecrire_etat(cle, debat)
        if debat["n"] >= MAX_INTERVENTIONS:
            # Garde-fou : on ne laisse pas les agents débattre sans fin sur la carte graphique.
            if not debat["synthese"] and auteur != f"agent:{salon.animateur}":
                debat["synthese"] = True
                self.base.ecrire_etat(cle, debat)
                self.publier(salon.id, "guilde",
                             f"Le débat a atteint {MAX_INTERVENTIONS} interventions. "
                             f"@{salon.animateur} : fais la synthèse, note les décisions dans le fil rouge "
                             f"du salon et dis qui fait quoi.", cibles=[salon.animateur], priorite=2)
            return []
        if politesse_seulement(texte):
            return []          # « Merci @chercheur » ne réveille pas le chercheur : pas de ping-pong de politesses
        return [(a, 2) for a in self.mentions(texte, salon.membres, auteur)]

    # --- messages privés entre agents ----------------------------------------

    def ecrire_a(self, de: str, vers: str, message: str, fil_retour: str, externe: bool = False) -> dict:
        charger_agent(self.cfg.donnees, vers)
        if vers == de:
            raise ValueError("tu ne peux pas t'écrire à toi-même")
        if self.etat_agent(vers) != "actif":
            raise ValueError(f"{vers} n'est pas disponible ({self.etat_agent(vers)})")
        retour = self.fils.obtenir(fil_retour)
        if retour.type == "salon" and vers in retour.membres:
            raise ValueError(f"{vers} est dans ce salon et voit déjà la conversation : écris @{vers} dans ta "
                             "réponse si tu veux qu'il réponde")
        dm = self.fils.obtenir(Fils.id_dm(de, vers))
        depuis = (datetime.fromisoformat(maintenant()) - timedelta(hours=1)).isoformat(timespec="seconds")
        n = self.base.un("SELECT COUNT(*) AS n FROM journal WHERE fil=? AND cree_le>? AND meta LIKE '%\"question\": true%'",
                         (dm.id, depuis))["n"]
        if n >= MAX_QUESTIONS_DM:
            raise ValueError("trop d'échanges avec cet agent dans l'heure : demande à l'utilisateur")
        self.publier(dm.id, f"agent:{de}", message, meta={"question": True, "retour": fil_retour, "de": de,
                                                             **(_externe(externe) or {})})
        # L'utilisateur le voit dans la conversation d'où part la question ; la ligne ouvre l'échange entre les deux agents.
        self.publier(fil_retour, "guilde", f"{self.nom('agent:' + de)} a écrit à {self.nom('agent:' + vers)} : « {message[:160]} »",
                     meta={"dm": dm.id, **(_externe(externe) or {})}, cibles=[])
        return {"ok": True, "info": f"message envoyé à {vers} ; sa réponse arrivera ici"}

    def _renvoyer_reponse_dm(self, dm: Fil, auteur: str, texte: str, externe: bool = False) -> None:
        q = self.base.un("SELECT id, texte, meta FROM journal WHERE fil=? AND auteur<>? AND meta LIKE '%\"question\": true%' "
                         "ORDER BY id DESC LIMIT 1", (dm.id, auteur))
        if not q or self.base.lire_etat(f"dm_repondu:{q['id']}"):
            return
        meta = json.loads(q["meta"])
        self.base.ecrire_etat(f"dm_repondu:{q['id']}", True)
        self.publier(meta["retour"], "guilde",
                     f"Réponse de {self.nom(auteur)} à ta question « {q['texte'][:200]} » :\n{texte}",
                     meta={"dm": dm.id, **(_externe(externe or meta.get("externe")) or {})}, cibles=[meta["de"]], priorite=3)

    # --- tableau des tâches ---------------------------------------------------

    def tache(self, n: int) -> dict | None:
        r = self.base.un("SELECT * FROM taches WHERE id=?", (n,))
        return dict(r) if r else None

    def historique(self, n: int) -> list[dict]:
        return [dict(r, details=json.loads(r["details"]))
                for r in self.base.tous("SELECT * FROM taches_historique WHERE tache=? ORDER BY id", (n,))]

    def _histo(self, n: int, qui: str, evenement: str, details: dict | None = None) -> None:
        self.base.x("INSERT INTO taches_historique(tache, qui, evenement, details, cree_le) VALUES(?,?,?,?,?)",
                    (n, qui, evenement, json.dumps(details or {}, ensure_ascii=False), maintenant()))
        t = self.tache(n)
        if t:      # tout ce qui arrive à une tâche s'affiche au tableau du projet
            d = details or {}
            suite = d.get("fait") or d.get("raison") or d.get("note") or d.get("remarques") or ""
            self.au_tableau(t["fil_origine"], qui if qui in ("utilisateur", "guilde") else f"agent:{qui}",
                            f"T-{n} « {t['titre']} » : {EVENEMENTS_TABLEAU.get(evenement, evenement)}"
                            + (f" ({self.nom_qui(d['responsable'])})" if evenement == "creation" and d.get("responsable") else "")
                            + (f" — {str(suite)[:200]}" if suite else ""), externe=bool(t["externe"]))

    # --- tableau du projet : ce que toute l'équipe d'un projet voit ---------------------

    def au_tableau(self, fil_id: str, auteur: str, texte: str, externe: bool = False) -> None:
        """Un changement au tableau du projet : il arrive dans le contexte du prochain tour de chaque agent du projet."""
        try:
            racine = self.fils.racine(self.fils.obtenir(fil_id))
        except (KeyError, ValueError):
            return
        self.base.evenement(f"tableau:{racine.id}", auteur, texte, externe=externe)

    def tableau(self, fil_id: str) -> dict:
        """Le projet en un coup d'œil : fil rouge du fil porteur et toutes ses tâches (qui, état, attente, résultat)."""
        racine = self.fils.racine(self.fils.obtenir(fil_id))
        taches = []
        for t in self.base.tous("SELECT * FROM taches ORDER BY id DESC LIMIT 200"):
            try:
                if self.fils.racine(self.fils.obtenir(t["fil_origine"])).id != racine.id:
                    continue
            except (KeyError, ValueError):
                continue
            passations = [h["details"] for h in self.historique(t["id"]) if h["evenement"] == "passation"]
            attend = [f"T-{x}" for x in self.attentes(t["id"])]
            taches.append({"tache": f"T-{t['id']}", "titre": t["titre"], "statut": t["statut"],
                           "responsable": t["responsable"], "demandeur": t["demandeur"],
                           **({"attend": attend} if attend else {}),
                           **({"resultat": passations[-1]["fait"][:300]} if passations else {}),
                           **({"fait_par": passations[-1]["de"]} if passations else {}),
                           **({"blocage": t["raison_blocage"]} if t["statut"] == "bloquee" and t["raison_blocage"] else {}),
                           **({"contenu_externe": True} if t["externe"] else {})})
            if len(taches) >= 30:
                break
        return {"projet": racine.nom, "fil_rouge": self.fils.fil_rouge(racine).rendu(), "taches": list(reversed(taches))}

    def taches_du_projet(self, fil_id: str, finies: int = 12) -> dict:
        """L'établi d'un projet (interface) : ses salons, ses membres et ses tâches, quel que soit le salon d'où elles viennent.
        Un salon sans projet est son propre projet. Les tâches annulées n'y sont pas ; les finies sont comptées, seules les
        dernières sont données."""
        ici = self.fils.racine(self.fils.obtenir(fil_id))
        if ici.type != "salon":
            raise ValueError("l'établi est celui d'un salon")
        salons = [f for f in self.fils.lister("salon") if f.id == ici.id or (ici.projet and f.projet == ici.projet)]
        ids, agents = {f.id for f in salons}, self.agents()
        taches, total = [], 0
        for t in self.base.tous("SELECT * FROM taches WHERE statut<>'annulee' ORDER BY maj_le DESC, id DESC LIMIT 400"):
            try:
                racine = self.fils.racine(self.fils.obtenir(t["fil_origine"]))
            except (KeyError, ValueError):
                continue
            if racine.id not in ids and not (ici.projet and racine.projet == ici.projet):
                continue
            if t["statut"] == "terminee":
                total += 1
                if total > finies:
                    continue
            taches.append({k: t[k] for k in ("id", "titre", "statut", "responsable", "raison_blocage", "maj_le")})
        membres = [m for m in dict.fromkeys(m for f in [ici, *salons] for m in f.membres) if m in agents]
        return {"fil": ici.id, "projet": ici.projet, "salons": [f.id for f in salons], "membres": membres,
                "taches": taches, "finies": total}

    def attentes(self, n: int) -> list[int]:
        """Tâches qu'attend encore la tâche n avant de démarrer."""
        return [x for x in self.base.lire_etat(f"tache:{n}:apres", []) or []
                if (self.tache(x) or {}).get("statut") != "terminee"]

    def _liberer(self) -> None:
        """Démarre les tâches dont toutes les étapes attendues sont terminées (bloque celles dont une est annulée)."""
        for r in self.base.tous("SELECT cle FROM etat WHERE cle LIKE 'tache:%:apres'"):
            n = int(r["cle"].split(":")[1])
            t = self.tache(n)
            if t is None or t["statut"] not in STATUTS_OUVERTS:
                self.base.x("DELETE FROM etat WHERE cle=?", (r["cle"],))
                continue
            deps = self.base.lire_etat(r["cle"], []) or []
            annulees = [x for x in deps if (self.tache(x) or {}).get("statut") == "annulee"]
            if annulees:
                self.base.x("DELETE FROM etat WHERE cle=?", (r["cle"],))
                self.bloquer(n, "l'étape attendue " + ", ".join(f"T-{x}" for x in annulees) + " a été annulée")
                continue
            if self.attentes(n):
                continue
            self.base.x("DELETE FROM etat WHERE cle=?", (r["cle"],))
            echeance = (datetime.fromisoformat(maintenant()) + ECHEANCE).isoformat(timespec="seconds")
            self._maj(n, echeance=echeance)
            self._histo(n, "guilde", "demarree", {})
            self.publier(t["fil_origine"], "guilde", f"T-{n} « {t['titre']} » démarre : "
                         + ", ".join(f"T-{x}" for x in deps) + (" est terminée." if len(deps) == 1 else " sont terminées."),
                         meta=_externe(t["externe"]), cibles=[])
            carte = self.base.lire_etat(f"tache:{n}:carte", "")
            self.base.x("DELETE FROM etat WHERE cle=?", (f"tache:{n}:carte",))
            self.publier(f"tache:{n}", "guilde", carte, meta=_externe(t["externe"]), cibles=[t["responsable"]], priorite=3)

    def _maj(self, n: int, **champs) -> None:
        champs["maj_le"] = maintenant()
        self.base.x(f"UPDATE taches SET {', '.join(f'{k}=?' for k in champs)} WHERE id=?", (*champs.values(), n))

    def creer_tache(self, titre: str, demande: str, responsable: str, demandeur: str, fil_origine: str,
                    criteres: str = "", importance: str = "normale", parent: int | None = None,
                    apres: list[int] | None = None, externe: bool = False) -> int:
        """externe : la demande vient d'une conversation qui contient du contenu externe (la marque suit la tâche)."""
        titre, demande = titre.strip(), demande.strip()
        if not titre or not demande:
            raise ValueError("titre et demande sont obligatoires")
        if importance not in ("normale", "haute"):
            raise ValueError("importance : normale ou haute")
        charger_agent(self.cfg.donnees, responsable)
        if responsable == demandeur:
            raise ValueError("on ne se délègue pas une tâche à soi-même")
        if self.etat_agent(responsable) != "actif":
            raise ValueError(f"{responsable} n'est pas disponible ({self.etat_agent(responsable)})")
        apres = list(dict.fromkeys(int(x) for x in apres or []))
        for x in apres:
            if self.tache(x) is None:
                raise ValueError(f"T-{x} n'existe pas")
        profondeur = 0
        if parent:
            profondeur = self.tache(parent)["profondeur"] + 1
            if profondeur > MAX_PROFONDEUR:
                raise ValueError("trop de délégations en cascade : fais-le toi-même ou demande à l'utilisateur")
        t = maintenant()
        echeance = (datetime.fromisoformat(t) + ECHEANCE).isoformat(timespec="seconds")
        n = self.base.x(
            "INSERT INTO taches(titre, demande, criteres, statut, responsable, demandeur, fil_origine, importance, "
            "profondeur, parent, budget_tokens, echeance, cree_le, maj_le, externe) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (titre, demande, criteres.strip(), "a_faire", responsable, demandeur, fil_origine, importance,
             profondeur, parent, BUDGET_TOKENS, echeance, t, t, int(externe))).lastrowid
        self._histo(n, demandeur, "creation", {"responsable": responsable, "demande": demande,
                                               "criteres": criteres, "importance": importance})
        membres = [responsable] + ([demandeur] if demandeur != "utilisateur" else [])
        fil = self.fils.creer_tache(n, titre, membres, fil_origine)
        renfort = self.base.lire_etat(f"fil:{self.fils.racine(fil).id}:renfort")
        if renfort and self.choix_ia is not None:
            try:      # le projet confie ses tâches à une IA externe : elles avancent en parallèle du modèle local
                self.choix_ia.choisir(fil.id, renfort)
            except ValueError:
                pass
        attend = [x for x in apres or [] if (self.tache(int(x)) or {}).get("statut") != "terminee"]
        self.publier(fil_origine, "guilde",
                     f"T-{n} « {titre} » confiée à {self.nom('agent:' + responsable)} par {self.nom_qui(demandeur)}."
                     + (" Elle démarrera quand " + ", ".join(f"T-{x}" for x in attend) + " sera terminée." if attend else ""),
                     meta=_externe(externe), cibles=[])
        carte = (f"Nouvelle tâche T-{n} pour toi, confiée par {self.nom_qui(demandeur)}.\n"
                 f"Titre : {titre}\nDemande : {demande}\n"
                 + (f"Critères de réussite : {criteres}\n" if criteres.strip() else "")
                 + f"Importance : {importance}\n"
                 "Quand c'est fini, appelle passer_la_main (prochain = demandeur). Si tu es bloqué, maj_tache.")
        if apres:
            self.base.ecrire_etat(f"tache:{n}:apres", apres)
            if self.attentes(n):
                # Elle démarrera toute seule quand les étapes attendues seront terminées (voir _liberer).
                self.base.ecrire_etat(f"tache:{n}:carte", carte)
                self._histo(n, "guilde", "en_attente", {"note": "attend " + ", ".join(f"T-{x}" for x in self.attentes(n))})
                self._delegation(n, demandeur, responsable, fil_origine)
                return n
            self.base.x("DELETE FROM etat WHERE cle=?", (f"tache:{n}:apres",))
        self.publier(fil.id, "guilde", carte, meta=_externe(externe), cibles=[responsable],
                     priorite=2 if demandeur == "utilisateur" else 3)
        self._delegation(n, demandeur, responsable, fil_origine)
        return n

    def _delegation(self, n: int, de: str, vers: str, fil: str) -> None:
        """Signal « delegation » : la tâche T-n est vraiment créée (pas quand deleguer est seulement appelé)."""
        self.base.signaler("delegation", tache=f"T-{n}", de=de, vers=vers, fil=fil)

    def _marquer(self, n: int, externe: bool) -> None:
        """Le travail de cette tâche contient désormais du contenu externe : ce qui en sort est marqué."""
        if externe:
            self.base.x("UPDATE taches SET externe=1 WHERE id=?", (n,))

    def nom_qui(self, qui: str) -> str:
        return self.nom(qui if qui in ("utilisateur", "guilde") else f"agent:{qui}")

    def _ouverte(self, n: int, qui: str | None = None) -> dict:
        t = self.tache(n)
        if t is None:
            raise ValueError(f"tâche T-{n} introuvable")
        if t["statut"] not in STATUTS_OUVERTS:
            raise ValueError(f"T-{n} est {t['statut']}")
        if qui is not None and t["responsable"] != qui:
            raise ValueError(f"T-{n} est sous la responsabilité de {t['responsable']}, pas de {qui}")
        return t

    def passation(self, n: int, qui: str, fait: str, fichiers: list, preuves: str, problemes: str,
                  prochain: str, externe: bool = False) -> dict:
        self._ouverte(n, qui)
        self._marquer(n, externe)
        t = self._ouverte(n, qui)
        if t["statut"] == "relecture":
            raise ValueError("cette tâche est en relecture : utilise relire")
        prochain = prochain.strip().lstrip("@").removeprefix("agent:").lower()   # « l'utilisateur », « @Majordome »…
        if prochain not in self.agents():                  # « Web Boulangerie » : le nom affiché à la place de l'identifiant
            prochain = next((a for a in self.agents() if self.nom_qui(a).lower() == prochain), prochain)
        if self.est_utilisateur(prochain):
            prochain = "utilisateur"
        if not fait.strip():
            raise ValueError("passation incomplète : dis ce qui a été fait")
        retour = prochain in ("demandeur", t["demandeur"], "") or (prochain == "utilisateur" and t["demandeur"] == "utilisateur")
        if not retour:
            charger_agent(self.cfg.donnees, prochain)
            if prochain == qui:
                raise ValueError("prochain responsable : un autre agent, ou demandeur")
            if self.etat_agent(prochain) != "actif":
                raise ValueError(f"{prochain} n'est pas disponible")
        vers = t["demandeur"] if retour else prochain
        details = {"de": qui, "vers": vers, "fait": fait.strip(), "fichiers": [str(f) for f in fichiers or []],
                   "preuves": preuves.strip(), "problemes": problemes.strip()}
        self._histo(n, qui, "passation", details)
        passations = t["passations"] + 1
        self._maj(n, passations=passations, statut="en_cours")
        if passations > MAX_PASSATIONS:
            return self.bloquer(n, f"plus de {MAX_PASSATIONS} passations")
        if self._boucle(n):
            return self.bloquer(n, "la tâche fait des allers-retours entre les mêmes agents")
        texte_pass = self.texte_passation(details)
        if retour:
            relecteur = self.relecteur_de(t, qui)
            if relecteur:
                self._maj(n, statut="relecture", responsable=relecteur)
                self._histo(n, "guilde", "relecture_demandee", {"relecteur": relecteur})
                fil = self.fils.obtenir(f"tache:{n}")
                self.fils.ajouter_membre(fil, relecteur)
                self.publier(fil.id, "guilde",
                             f"Relecture demandée pour T-{n} « {t['titre']} ».\n"
                             f"Demande d'origine : {t['demande']}\n"
                             + (f"Critères : {t['criteres']}\n" if t["criteres"] else "")
                             + f"{texte_pass}\nVérifie le résultat (lis les fichiers ; pour du code, tu es dans la même copie), "
                             "puis appelle relire.",
                             meta=_externe(t["externe"]), cibles=[relecteur], priorite=3)
                return {"ok": True, "statut": "relecture", "relecteur": relecteur}
            return self.terminer(n, qui, details)
        self._maj(n, responsable=prochain)
        fil = self.fils.obtenir(f"tache:{n}")
        self.fils.ajouter_membre(fil, prochain)
        self.publier(fil.id, "guilde", f"T-{n} te revient, de la part de {self.nom_qui(qui)}.\n{texte_pass}",
                     meta=_externe(t["externe"]), cibles=[prochain], priorite=3)
        return {"ok": True, "statut": "en_cours", "responsable": prochain}

    def texte_passation(self, d: dict) -> str:
        l = [f"Passation de {self.nom_qui(d['de'])} :", f"- Fait : {d['fait']}"]
        if d.get("fichiers"):
            l.append(f"- Fichiers : {', '.join(d['fichiers'])}")
        if d.get("preuves"):
            l.append(f"- Preuves : {d['preuves']}")
        if d.get("problemes"):
            l.append(f"- Problèmes ouverts : {d['problemes']}")
        return "\n".join(l)

    def _boucle(self, n: int) -> bool:
        """A→B→A→B : la même tâche qui fait des allers-retours entre deux agents."""
        p = [(h["details"]["de"], h["details"]["vers"]) for h in self.historique(n) if h["evenement"] == "passation"]
        if len(p) < 4:
            return False
        a, b = p[-4]
        return p[-4:] == [(a, b), (b, a), (a, b), (b, a)]

    def relire(self, n: int, qui: str, verdict: str, remarques: str, externe: bool = False) -> dict:
        self._ouverte(n, qui)
        self._marquer(n, externe)
        t = self._ouverte(n, qui)
        if t["statut"] != "relecture":
            raise ValueError("cette tâche n'attend pas de relecture")
        if verdict not in ("ok", "a_reprendre"):
            raise ValueError("verdict : ok ou a_reprendre")
        self._histo(n, qui, "relecture", {"verdict": verdict, "remarques": remarques})
        derniere = [h for h in self.historique(n) if h["evenement"] == "passation"][-1]["details"]
        if verdict == "ok":
            self._maj(n, relue=1)
            return self.terminer(n, derniere["de"], derniere, relu_par=qui, remarques=remarques)
        auteur = derniere["de"]
        self._maj(n, statut="en_cours", responsable=auteur, passations=t["passations"] + 1)
        self.publier(f"tache:{n}", "guilde",
                     f"Relecture de {self.nom_qui(qui)} : à reprendre.\nRemarques : {remarques}\n"
                     "Corrige, puis repasse la main au demandeur.", meta=_externe(t["externe"]), cibles=[auteur], priorite=3)
        return {"ok": True, "statut": "en_cours", "responsable": auteur}

    def terminer(self, n: int, par: str, details: dict, relu_par: str | None = None, remarques: str = "") -> dict:
        t = self.tache(n)
        self._maj(n, statut="terminee", responsable=t["demandeur"])
        self._histo(n, "guilde", "terminee", {"par": par, "relu_par": relu_par})
        if self.identites is not None and par not in ("utilisateur", "guilde"):
            # L'expérience entre seule dans l'identité : c'est un fait, pas un jugement. Un titre venu de contenu externe
            # n'y va pas : l'identité est relue à chaque tour, par l'agent et ses collègues.
            titre = "(d'après un contenu externe)" if t["externe"] else f"« {t['titre']} »"
            self.identites.ajouter(par, "experience", f"T-{n} {titre} menée à bien"
                                   + (f", relue par {self.nom_qui(relu_par)}" if relu_par else "") + f" ({maintenant()[:10]})",
                                   "guilde")
        self.retirer_cartes(n)
        texte = (f"T-{n} « {t['titre']} » est terminée par {self.nom_qui(par)}"
                 + (f", relue et validée par {self.nom_qui(relu_par)}" if relu_par else "") + ".\n"
                 + self.texte_passation(details)
                 + (f"\n- Remarques du relecteur : {remarques}" if remarques else ""))
        if t["demandeur"] == "utilisateur":
            self.publier(t["fil_origine"], "guilde", texte, meta=_externe(t["externe"]), cibles=[])
        else:
            suite = (f"\nReprends ta tâche {t['fil_origine'].replace('tache:', 'T-')} avec ce résultat."
                     if t["fil_origine"].startswith("tache:") else
                     "\nSi c'est à reprendre : corrige ici, projet_commit, puis projet_pr (la relecture repart toute seule). "
                     "Si c'est OK : dis-le à l'utilisateur, brièvement." if t["titre"].startswith(TITRE_RELECTURE)
                     else "\nRends-en compte à l'utilisateur ici, brièvement.")
            self.publier(t["fil_origine"], "guilde", texte + suite, meta=_externe(t["externe"]),
                         cibles=[t["demandeur"]], priorite=3)
        self._liberer()
        self.base.signaler("tache_rendue", tache=f"T-{n}", par=par, demandeur=t["demandeur"])
        return {"ok": True, "statut": "terminee"}

    def noter(self, n: int, qui: str, note: str, bloquee: bool = False, externe: bool = False) -> dict:
        self._ouverte(n, qui)
        self._marquer(n, externe)
        if bloquee:
            return self.bloquer(n, note or "bloquée par le responsable")
        self._histo(n, qui, "note", {"note": note})
        return {"ok": True}

    def bloquer(self, n: int, raison: str) -> dict:
        t = self.tache(n)
        self._maj(n, statut="bloquee", raison_blocage=raison)
        self._histo(n, "guilde", "bloquee", {"raison": raison})
        self.publier(t["fil_origine"], "guilde",
                     f"ALERTE : T-{n} « {t['titre']} » est bloquée ({raison}). "
                     "L'utilisateur décide : la relancer, ou l'annuler.",
                     meta=_externe(t["externe"]), cibles=self._attendait(t))
        return {"ok": False, "statut": "bloquee", "raison": raison}

    def relancer(self, n: int, consigne: str = "") -> None:
        t = self.tache(n)
        if t is None or t["statut"] not in ("bloquee", "a_faire", "en_cours"):
            raise ValueError(f"T-{n} ne peut pas être relancée")
        echeance = (datetime.fromisoformat(maintenant()) + ECHEANCE).isoformat(timespec="seconds")
        self._maj(n, statut="en_cours", echeance=echeance, raison_blocage=None,
                  budget_tokens=t["tokens"] + BUDGET_TOKENS, passations=min(t["passations"], MAX_PASSATIONS - 2))
        self._histo(n, "utilisateur", "relance", {"consigne": consigne})
        self.publier(f"tache:{n}", "utilisateur", f"Je relance la tâche. {consigne}".strip(),
                     cibles=[t["responsable"] if t["responsable"] != "utilisateur" else t["demandeur"]], priorite=2)

    def annuler(self, n: int) -> None:
        t = self.tache(n)
        if t is None:
            raise ValueError(f"tâche T-{n} introuvable")
        self._maj(n, statut="annulee")
        self._histo(n, "utilisateur", "annulee")
        self.retirer_cartes(n)
        self._liberer()
        self.publier(t["fil_origine"], "guilde", f"T-{n} « {t['titre']} » annulée par l'utilisateur.",
                     meta=_externe(t["externe"]), cibles=self._attendait(t))

    def _attendait(self, t: dict) -> list[str]:
        """Cette tâche ne rendra rien : l'agent qui l'avait confiée depuis sa propre tâche l'attendait, il reprend la main
        (faire autrement, ou se dire bloqué). Ailleurs, l'utilisateur a l'alerte et décide."""
        if not t["fil_origine"].startswith("tache:"):
            return []
        mere = self.tache(int(t["fil_origine"].split(":")[1]))
        ouverte = mere is not None and mere["statut"] in STATUTS_OUVERTS and mere["responsable"] == t["demandeur"]
        return [t["demandeur"]] if ouverte else []

    def sera_relue(self, n: int) -> bool:
        t = self.tache(n)
        return self.relecteur_de(t, t["responsable"]) is not None

    def nommes(self, texte: str, sauf: str = "") -> list[str]:
        """Les collègues disponibles dont le nom ou l'identifiant est écrit dans ce texte."""
        return [a for a in self.agents() if a != sauf and self.etat_agent(a) == "actif"
                and re.search(rf"(?i)\b({re.escape(a)}|{re.escape(self.nom('agent:' + a))})\b", texte)]

    def attend(self, n: int, agent: str) -> list[str]:
        """Ce que le responsable de la tâche n attend de ses collègues : sous-tâches ouvertes, questions sans réponse."""
        out = [f"T-{x['id']}" for x in self.base.tous("SELECT id, statut FROM taches WHERE parent=? ORDER BY id", (n,))
               if x["statut"] in STATUTS_OUVERTS]
        for q in self.base.tous("SELECT j.id, j.fil, j.meta FROM journal j WHERE j.auteur=? AND j.meta LIKE '%\"question\": true%' "
                                "AND j.meta LIKE ? ORDER BY j.id", (f"agent:{agent}", f'%"retour": "tache:{n}"%')):
            derniere = self.base.un("SELECT MAX(id) m FROM journal WHERE fil=? AND auteur=? AND meta LIKE '%\"question\": true%'",
                                    (q["fil"], f"agent:{agent}"))["m"]
            if q["id"] == derniere and not self.base.lire_etat(f"dm_repondu:{q['id']}"):
                out.append("la réponse de " + self.nom("agent:" + next(m for m in self.fils.obtenir(q["fil"]).membres if m != agent)))
        return out

    def retirer_cartes(self, n: int) -> int:
        """Une tâche finie ou annulée n'a plus de décision en attente : ses cartes sont retirées (rien n'est fait).
        Sauf l'installation d'un agent : c'est le résultat de la tâche, l'utilisateur en décide même une fois la tâche finie."""
        return self.base.x("UPDATE validations SET etat='expiree', decide_le=? WHERE fil=? AND etat='attente' "
                           "AND outil<>'forge_installer'", (maintenant(), f"tache:{n}")).rowcount

    def echec(self, agent: str, fil_id: str, erreur: str) -> None:
        """Un agent n'a pas pu travailler malgré plusieurs essais : on le dit, on ne laisse rien en suspens."""
        if fil_id and fil_id.startswith("tache:"):
            n = int(fil_id.split(":", 1)[1])
            t = self.tache(n)
            if t and t["statut"] in STATUTS_OUVERTS:
                self.bloquer(n, f"{self.nom('agent:' + agent)} n'a pas pu continuer. {pannes.expliquer(erreur)[0]}")
            return
        if fil_id and fil_id.startswith("dm:"):
            # Un collègue attend peut-être cette réponse pour reprendre son travail : il l'apprend tout de suite.
            self._renvoyer_reponse_dm(self.fils.obtenir(fil_id), f"agent:{agent}",
                                      "(je n'ai pas pu répondre, erreur technique : fais sans moi, ou demande à un autre)")
        if fil_id:
            qui = self.nom("agent:" + agent)
            self.publier(fil_id, "guilde", f"{qui} n'a pas pu répondre. {pannes.expliquer(erreur)[0]}", cibles=[],
                         meta={"panne": {"qui": qui, "agent": agent, "detail": erreur[:600]}})

    def suivre_tache(self, agent: str, fil_id: str, histo_avant: int, texte: str = "", externe: bool = False) -> None:
        """Après un tour dans le fil d'une tâche : si le responsable n'a ni passé la main ni rien signalé,
        on le relance (au plus RELANCES fois), puis la tâche est bloquée et l'utilisateur prévenu.
        S'il attend un collègue (sous-tâche confiée, question posée), on le laisse attendre : la réponse le réveille.
        Une @mention dans son message est une question posée à ce collègue."""
        if not fil_id or not fil_id.startswith("tache:"):
            return
        n = int(fil_id.split(":", 1)[1])
        t = self.tache(n)
        if t is None or t["statut"] not in STATUTS_OUVERTS or t["responsable"] != agent:
            return
        if len(self.historique(n)) > histo_avant:      # passation, note ou relecture : ça avance
            return
        if not self.attend(n, agent):
            cites = self.mentions(texte, [a for a in self.agents() if a != agent], f"agent:{agent}")
            if len(cites) == 1:        # un seul : à plusieurs (@tous), on ne sait pas de qui il attend la réponse
                try:
                    self.ecrire_a(agent, cites[0], texte, fil_id, externe=externe)
                except ValueError:
                    pass               # indisponible, ou trop de questions dans l'heure : relance ordinaire
        if self.attend(n, agent):
            return
        cle = f"relances:{n}"
        k = self.base.lire_etat(cle, 0) + 1
        self.base.ecrire_etat(cle, k)
        if k > RELANCES:
            self.bloquer(n, f"{self.nom_qui(agent)} n'avance plus après {RELANCES} relances")
            return
        if ecrit := re.search(r"\b(passer_la_main|maj_tache|relire|deleguer|ecrire_a)\s*\(\s*\w+\s*=", texte):
            # L'appel est écrit comme une phrase : la relance ordinaire le fait seulement réécrire pareil, jusqu'au blocage.
            self.publier(fil_id, "guilde", f"RIEN N'EST PARTI : tu as écrit {ecrit[1]}(…) dans ton message, comme du texte. T-{n} attend toujours. "
                         f"Appelle maintenant l'outil {ecrit[1]} pour de vrai (un appel d'outil, sans l'écrire), avec les mêmes informations.",
                         cibles=[agent], priorite=3)
            return
        self.publier(fil_id, "guilde",
                     f"T-{n} n'est pas terminée, et tu n'attends personne : aucune question ni tâche de ta part n'est en "
                     "cours. Continue là où tu t'es arrêté. S'il te manque une information qu'un collègue connaît, "
                     "demande-la-lui maintenant avec ecrire_a. Quand c'est fini : passer_la_main. "
                     "Si tu es bloqué : maj_tache avec bloquee=true et la raison.", cibles=[agent], priorite=3)

    def compter_tokens(self, n: int, tokens: int) -> None:
        self.base.x("UPDATE taches SET tokens = tokens + ? WHERE id=?", (tokens, n))

    def verifier_gardes(self) -> list[int]:
        """Délai et budget : une tâche qui dépasse est bloquée et signalée à l'utilisateur."""
        bloquees = []
        t0 = maintenant()
        for t in self.base.tous("SELECT * FROM taches WHERE statut IN ('a_faire','en_cours','relecture')"):
            if self.attentes(t["id"]):
                continue           # pas encore démarrée : son délai part quand elle démarre
            if t["echeance"] < t0:
                self.bloquer(t["id"], "délai dépassé")
                bloquees.append(t["id"])
            elif t["tokens"] > t["budget_tokens"]:
                self.bloquer(t["id"], f"budget de {t['budget_tokens']} tokens dépassé")
                bloquees.append(t["id"])
        return bloquees

    def peut_travailler(self, fil_id: str) -> bool:
        """Un tour dans le fil d'une tâche fermée ou bloquée n'a plus lieu d'être."""
        if not fil_id or not fil_id.startswith("tache:"):
            return True
        t = self.tache(int(fil_id.split(":", 1)[1]))
        return t is not None and t["statut"] in STATUTS_OUVERTS
