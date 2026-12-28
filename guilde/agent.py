"""Le moteur d'un agent : un tour dans un fil, la reprise après coupure, le compactage.

Un agent a un contexte séparé par fil (sa conversation privée, chaque salon, chaque tâche…).
Chaque étape d'un tour est écrite en base au moment où elle se produit (messages lus, réponse du
modèle, résultat de chaque outil). Après une coupure, le tour reprend exactement là où il
s'était arrêté : rien n'est perdu, rien n'est fait deux fois.
"""

import json
import re
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Callable

from . import sites
from .produit import PRODUIT
from .reglages import Reglages
from .base import Base
from .config import Config
from .contexte import CONSIGNE_COMPACTAGE, CONSIGNE_EN_PLEIN_TRAVAIL, consigne_compactage, consigne_en_plein_travail, debut_epoque, socle, zone_c
from .equipe import Equipe
from .fichiers import date_lisible, json_canonique, maintenant
from .fiches import Agent, charger_agent
from .fils import Fil, Fils
from .llm import Annulation, ClientLLM, ErreurModele, Reponse, ServeurIndisponible
from .marques import BALISE, BRUT, DERIVE, texte_clair, texte_message
from .memoire import Depot, Souvenirs
import time
from . import raccourcis, reglages_chat, visuels
from .outils import CONTENU_EXTERNE, EFFET_EXTERNE, ENGAGEANTS, ContexteTour, Outils, reference
from .validations import SENSIBLES


def ecrire(message: dict) -> str:
    """Forme enregistrée d'un message : relue par json.loads, elle redonne exactement le même objet."""
    return json.dumps(message, ensure_ascii=False)


# Idéogrammes chinois / japonais, kana et hangul : le français n'en contient jamais.
# Réponse brève (bref: true) : ajoutée à la fin de la requête, le temps du tour seulement.
CONSIGNE_BREVE = ("[Guilde] Réponds brièvement à ce message : 1 à 3 phrases courtes, comme à l'oral, en un seul paragraphe, "
                  "sans liste, sans titre ni mise en forme, et sans la ligne « Prochaine étape : … ». Si tu dois d'abord "
                  "utiliser un outil, fais-le, puis réponds ainsi.")
# Raisonnement (réglage de la conversation) : une réflexion longue compte dans la réponse, qui a plus de place.
PLAFOND_RAISONNEMENT = 8000
LIGNE_PROCHAINE_ETAPE = re.compile(r"^\s*[*_]*\s*Prochaine étape\s*[*_]*\s*:.*$", re.M | re.I)


def en_bulle(texte: str) -> str:
    """Réponse brève telle qu'elle est publiée : sans la ligne « Prochaine étape : … », en un seul paragraphe."""
    return re.sub(r"\s*\n\s*", " ", LIGNE_PROCHAINE_ETAPE.sub("", texte)).strip()

ECRITURE_ETRANGERE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff]+")


# Demande de modélisation ou d'impression 3D (Forge) : mots qui ne trompent guère.
DEMANDE_3D = re.compile(r"\b(3d|cao|stl|3mf|mod[ée]lis\w*|imprim\w*|tranch\w*|filament|forge|build123d|pi[èe]ce mod[èe]le)\b",
                        re.I)


# Une action annoncée comme faite (« je l'ai confié à… », « j'ai ouvert la PR ») et les outils qui la font vraiment.
_FAIT = r"\b(?:j['’]ai|je l['’]ai|je les ai|je lui ai|je viens de|je viens d['’])\s*(?:bien |déjà |aussitôt |tout de suite )*(?:l['’]|le |la )?"
ANNONCES = (
    (re.compile(_FAIT + r"(?:confi|délégu)\w+|\b(?:c['’]est|bug|tâche|sujet|demande) (?:confiée?|déléguée?) à ", re.I),
     {"deleguer", "passer_la_main", "ecrire_a"}, "confié un travail", "deleguer"),
    (re.compile(_FAIT + r"(?:ouver|ouvr|cré|propos|envoy)\w+ (?:la |une |ma |cette )?(?:PR\b|demande de fusion)"
                r"|\bPR (?:n° ?|#)?\d+ (?:ouverte|créée|envoyée)", re.I),
     {"projet_pr"}, "ouvert une PR", "projet_pr"),
)


def fausse_annonce(texte: str, messages: list[dict], tache_existe: Callable[[int], bool]) -> tuple[str, str] | None:
    """(ce que l'agent dit avoir fait, l'outil à appeler) quand aucun appel réussi ne le montre : les petits modèles
    écrivent parfois « je l'ai confié (T-1) » sans rien appeler."""
    taches = [int(n) for n in re.findall(r"\bT-(\d+)\b", texte)]
    for n in taches:
        if not tache_existe(n):
            return f"créé la tâche T-{n}", "deleguer"
    noms = {a.get("id"): (a.get("function") or {}).get("name") for m in messages for a in m.get("tool_calls") or []}
    faits = {noms.get(m.get("tool_call_id")) for m in messages
             if m["role"] == "tool" and not str(m.get("content") or "").startswith('{"erreur"')}
    for motif, outils, quoi, outil in ANNONCES:
        if motif.search(texte) and not faits & outils and not (outil == "deleguer" and taches):
            return quoi, outil
    return None


# Contrôle du résultat avant « c'est fait » (règle « resultat » d'une application) : un court jugement, sans outils.
CONSIGNE_CONTROLE = (
    "Tu contrôles le travail d'un agent dans une application avant qu'il réponde à l'utilisateur. Tu reçois la demande, "
    "les outils qu'il a appelés pour elle, l'état actuel relu dans l'application et le début de sa réponse. Question : "
    "l'état actuel correspond-il à ce que la demande voulait obtenir ? Une demande d'information, de tranchage, de "
    "réglage ou de vérification n'exige pas de modifier la pièce ; une demande de changement (forme, cotes, orientation, "
    "trou…) l'exige. Mets conforme=false seulement si une chose demandée n'est clairement pas faite ou est fausse, et "
    "dis-la dans ecart en une phrase concrète (ce qui était demandé, ce qu'on observe). Dans le doute : conforme=true.")
SCHEMA_CONTROLE = {"type": "object", "properties": {"conforme": {"type": "boolean"}, "ecart": {"type": "string"}},
                   "required": ["conforme", "ecart"]}


def appels_en_suspens(messages: list[dict]) -> list[dict]:
    """Appels d'outils du dernier message assistant qui n'ont pas encore de résultat."""
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if m["role"] == "assistant":
            faits = {x.get("tool_call_id") for x in messages[i + 1:] if x["role"] == "tool"}
            return [a for a in m.get("tool_calls") or [] if a.get("id") not in faits]
        if m["role"] == "user":
            return []
    return []


# Allègement (compactage doux) : un résultat d'outil de plus de ALLEGER_DES caractères, hors de la fin récente, est
# ramené à ses ALLEGER_GARDE premiers caractères. Suffit si la conversation retombe sous 75 % du seuil de compactage.
ALLEGER_DES = 500
ALLEGER_GARDE = 300
ALLEGER_SUFFIT = 0.75
RACCOURCI = f"raccourci par {PRODUIT}"
DEJA_RACCOURCI = "[ancien résultat raccourci par "      # sans le nom : le produit a pu en changer depuis


def a_cherche(messages: list[dict]) -> bool:
    """L'agent a-t-il cherché ou lu quelque chose sur le web dans ces messages ?"""
    return any((a.get("function") or {}).get("name") in ("web_chercher", "web_lire")
               for m in messages for a in m.get("tool_calls") or [])


def appels_casses(rep: Reponse) -> list[str]:
    """Noms des appels d'outils inutilisables : arguments coupés ou qui ne sont pas un objet JSON."""
    casses = []
    for a in rep.tool_calls:
        try:
            ok = isinstance(json.loads(a["function"].get("arguments") or "{}"), dict)
        except json.JSONDecodeError:
            ok = False
        if not ok or (rep.finish_reason == "length"):
            casses.append(a["function"].get("name") or "?")
    return casses


def nom_effectif(fonction: dict) -> tuple[str, dict]:
    """L'outil vraiment lancé et ses arguments : un outil rangé passe par utiliser_outil(outil=…, arguments=…)."""
    def objet(x) -> dict:
        if isinstance(x, str):
            try:
                x = json.loads(x or "{}")
            except ValueError:
                return {}
        return x if isinstance(x, dict) else {}
    nom, args = fonction.get("name") or "", objet(fonction.get("arguments"))
    if nom == "utiliser_outil" and str(args.get("serveur") or "").strip() in ("", "guilde"):
        return str(args.get("outil") or "").strip(), objet(args.get("arguments"))
    return nom, args


# Lectures web dans un même tour (web_lire). Mesuré le 27 décembre : un seul tour a lu 126 pages, dont 122 du même
# site, et sa conversation est passée de 25 000 à 64 000 tokens ; seul le plafond de sécurité l'a arrêté. Un avis à
# WEB_AVIS lectures, la demande de conclure à WEB_CONCLURE ; au-delà, les lectures ne sont plus faites. Un même site :
# un avis à WEB_SITE_AVIS pages, puis il n'est plus lu au-delà de WEB_SITE_MAX.
WEB_AVIS = 15
WEB_CONCLURE = 25
WEB_SITE_AVIS = 6
WEB_SITE_MAX = 10
WEB_REFUS_MAX = 3                 # lectures refusées encore demandées : il s'arrête et répond
PAS_LU = "pas lu : "
# L'utilisateur demande en toutes lettres de lire un site en entier, ou une documentation : pour ce tour, un même site
# peut être lu jusqu'à WEB_SITE_MAX_DOC pages (avis à WEB_SITE_AVIS_DOC). Jamais sans limite, et le budget du tour
# (WEB_CONCLURE) reste le même. Seuls ses mots comptent : une page lue ou un collègue ne relèvent pas la limite.
WEB_SITE_AVIS_DOC = 15
WEB_SITE_MAX_DOC = 20
LECTURE_COMPLETE = "lecture_complete:"       # clé d'état, gardée avec le tour (reprise après coupure)
_DOC = (r"(?:la |une |sa |leur |cette |toute la |toute sa |toute leur )?(?:doc|docs|documentation|manuel|wiki|guide"
        r"|tutoriel|tuto)\b")
_LIRE = r"(?:lis|lire|lisez|parcours|parcourir|parcourez|épluche|éplucher|explore|explorer|étudie|étudier|passe en revue)"
_LECTURE_COMPLETE = re.compile(
    rf"\b{_LIRE}\b[^.!?\n]{{0,40}}(?:\b{_DOC}|\b(?:tout|entier|entièrement|en entier|intégralement|toutes les pages|"
    r"l'ensemble)\b[^.!?\n]{0,30}\b(?:site|doc|docs|documentation|pages?)\b|\b(?:site|doc|docs|documentation)\b[^.!?\n]{0,40}"
    r"\b(?:en entier|entier|entièrement|intégralement|complète|complet|de bout en bout)\b)"
    r"|\bread\b[^.!?\n]{0,40}\b(?:the |their |its )?(?:docs|documentation|manual|wiki|guide)\b"
    r"|\bread\b[^.!?\n]{0,30}\b(?:whole|entire|all of the|every page)\b[^.!?\n]{0,30}\b(?:site|website|docs|documentation)\b",
    re.I)
_PAS_TOUT = re.compile(r"\b(?:sans|pas|ne|n'|don'?t|do not|without)\b[^.!?\n]{0,20}\b(?:tout|toute|entier|whole|all|entire)", re.I)


def lecture_complete_demandee(texte: str) -> bool:
    """L'utilisateur demande-t-il, dans ces mots, de lire un site en entier ou une documentation ?"""
    texte = str(texte or "")[:800].replace("’", "'")
    return bool(_LECTURE_COMPLETE.search(texte)) and not _PAS_TOUT.search(texte)


# Vieux résultats web déjà exploités (web_lire, web_chercher) : mesuré le 27 décembre, ils faisaient 58 % du texte d'un
# tour de lectures, et la relecture ralentit fort au-delà de 32 000 tokens (210 tokens/s sous 16k, 148 de 16 à 32k, 85 de
# 32 à 48k). Dès que la conversation dépasse WEB_ALLEGER_PART du plafond (avant le compactage, à 75 %), ceux que l'agent a
# déjà suivis d'un appel ou d'une réponse sont ramenés à leur titre, leur adresse et le passage qui a servi ; les
# WEB_GARDER derniers restent entiers. Une réécriture fait relire au modèle la conversation depuis le premier résultat
# raccourci : elle n'est faite que si elle retire au moins WEB_ALLEGER_GAIN tokens, et elle en libère assez pour tenir
# longtemps.
WEB_ALLEGER_PART = 0.5
WEB_ALLEGER_GAIN = 4000
WEB_GARDER = 2
WEB_EXTRAIT = 240
WEB_RACCOURCI = f"ancien résultat web {RACCOURCI}"
DEJA_WEB = "[ancien résultat web raccourci par "       # sans le nom, comme DEJA_RACCOURCI
CARACTERES_PAR_TOKEN_WEB = 4      # mesuré sur le tour du 27 décembre : JSON enregistré (échappé) de pages surtout anglaises
_MOT_UTILE = re.compile(r"[^\W_]*\d[^\W_]*|[^\W\d_]{5,}")


def _mots(texte: str) -> set[str]:
    return {m.lower() for m in _MOT_UTILE.findall(texte)}


def _passage_utile(contenu: str, ensuite: set[str], taille: int = WEB_EXTRAIT) -> str:
    """Les lignes de la page que l'agent a reprises ensuite (mêmes chiffres, mêmes mots rares), dans leur ordre ; sinon
    le début de la page."""
    lignes = [x.strip() for x in contenu.splitlines() if x.strip() and not x.strip().startswith(("Titre :", "<", "</"))]
    notes = sorted(((len(_mots(x) & ensuite), i) for i, x in enumerate(lignes)), key=lambda t: (-t[0], t[1]))
    gardees, total = set(), 0
    for n, i in notes:
        if n < 2 or total >= taille:
            break
        gardees.add(i)
        total += len(lignes[i]) + 1
    if not gardees:
        return " ".join(lignes)[:taille // 2].rstrip()
    return " / ".join(lignes[i] for i in sorted(gardees))[:taille].rstrip()


def resume_web(nom: str, contenu: str, ensuite: set[str], ref: str) -> str | None:
    """La forme courte d'un vieux résultat web : titre, adresse, et ce qui a servi (toujours emballé comme contenu externe).
    None si le résultat est déjà court, déjà raccourci, ou n'a pas la forme attendue."""
    if len(contenu) <= ALLEGER_DES or DEJA_RACCOURCI in contenu or DEJA_WEB in contenu:
        return None
    try:
        r = json.loads(contenu)
    except ValueError:
        return None
    if not isinstance(r, dict) or r.get("erreur"):
        return None
    note = f"[{WEB_RACCOURCI}" + (f' ; relire_resultat(ref="{ref}")]' if ref else " ; relis la page au besoin]")
    if nom == "web_lire" and isinstance(r.get("contenu"), str):
        page = r["contenu"]
        titre = next((x[7:].strip() for x in page.splitlines() if x.startswith("Titre :")), "")
        # Le titre vient de la page : il reste dans l'emballage, comme le passage gardé.
        garde = (f"Titre : {titre[:150]}\n" if titre else "") + _passage_utile(page, ensuite)
        court = {"url": r.get("url"), "statut": r.get("statut"),
                 "garde": f'<donnees_externes source="web">\n{garde}\n</donnees_externes>', "note": note}
    elif nom == "web_chercher" and isinstance(r.get("resultats"), str):
        trouves = []
        for x in re.findall(r'"titre":\s*"((?:[^"\\]|\\.)*)",\s*"url":\s*"((?:[^"\\]|\\.)*)"', r["resultats"]):
            trouves.append(f"{x[0][:90]} — {x[1]}")
        if not trouves:
            return None
        court = {"requete": r.get("requete"), "resultats": '<donnees_externes source="web">\n' + "\n".join(trouves)
                 + "\n</donnees_externes>", "note": note}
    else:
        return None
    texte = json.dumps({k: v for k, v in court.items() if v not in (None, "")}, ensure_ascii=False)
    return texte if len(texte) < len(contenu) * 0.7 else None


def site(url: str) -> str:
    """Le site d'une adresse, sans « www. » (exemple.org/a et www.exemple.org/b : le même site)."""
    from urllib.parse import urlsplit
    try:
        hote = (urlsplit(url if "//" in url else "//" + url).hostname or "").lower()
    except ValueError:
        hote = ""
    return hote.removeprefix("www.")


class BudgetWeb:
    """Ce que l'agent a lu sur le web pendant ce tour. Recompté depuis les messages du tour : une reprise après coupure,
    ou un compactage en plein travail, ne remet pas le compteur à zéro."""

    def __init__(self, messages: list[dict], lecture_complete: bool = False):
        # Lecture d'un site entier demandée par l'utilisateur : la limite par site est relevée pour ce tour, pas levée.
        self.site_avis, self.site_max = ((WEB_SITE_AVIS_DOC, WEB_SITE_MAX_DOC) if lecture_complete
                                         else (WEB_SITE_AVIS, WEB_SITE_MAX))
        self.lus: dict[str, str] = {}             # tool_call_id → site, lectures faites
        self.refuses: set[str] = set()
        self._deja: set[str] = set()              # avis déjà donnés dans ce tour
        refus = {m.get("tool_call_id") for m in messages
                 if m["role"] == "tool" and PAS_LU in str(m.get("content") or "")[:80]}
        for m in messages:
            if m["role"] == "user" and str(m.get("content") or "").startswith("[Guilde] Lectures web"):
                self._deja.add(self._cle(str(m["content"])))
            for a in m.get("tool_calls") or []:
                self.noter(a, refuse=a.get("id") in refus)

    @staticmethod
    def _cle(texte: str) -> str:
        """Un avis par sorte : 15 lectures, budget atteint, et un par site."""
        return texte.split(" : ")[0] + (" (budget)" if "c'est le budget" in texte else "")

    def par_site(self, s: str) -> int:
        return sum(1 for x in self.lus.values() if x == s)

    def refus(self, appel: dict) -> str | None:
        """Pourquoi cette lecture ne sera pas faite (budget du tour ou du site atteint), sinon None."""
        nom, args = nom_effectif(appel.get("function") or {})
        if nom != "web_lire" or appel.get("id") in self.lus:
            return None
        s = site(str(args.get("url") or ""))
        if len(self.lus) >= WEB_CONCLURE:
            return (f"{PAS_LU}{len(self.lus)} pages web déjà lues dans ce tour, c'est le budget. N'en lis plus : réponds "
                    "avec ce que tu as trouvé.")
        if s and self.par_site(s) >= self.site_max:
            return (f"{PAS_LU}déjà {self.par_site(s)} pages de {s} dans ce tour. Utilise ce que tu en as, ou une autre "
                    "source (web_chercher).")
        return None

    def noter(self, appel: dict, refuse: bool) -> None:
        nom, args = nom_effectif(appel.get("function") or {})
        if nom == "web_lire":
            if refuse:
                self.refuses.add(appel.get("id"))
            else:
                self.lus[appel.get("id") or f"?{len(self.lus)}"] = site(str(args.get("url") or ""))

    def avis_a_donner(self) -> str | None:
        """Le prochain avis à glisser à l'agent (une seule fois chacun dans le tour), sinon None."""
        n = len(self.lus)
        candidats = []
        if n >= WEB_CONCLURE:
            candidats.append(f"[Guilde] Lectures web : {n} pages lues dans ce tour, c'est le budget. N'en lis plus : "
                             "réponds maintenant à l'utilisateur avec ce que tu as trouvé (cite tes sources), et dis ce "
                             "qui reste à vérifier.")
        elif n >= WEB_AVIS:
            candidats.append(f"[Guilde] Lectures web : tu as déjà lu {n} pages dans ce tour. Ne lis plus que ce qui manque "
                             f"vraiment ; au-delà de {WEB_CONCLURE}, les lectures ne seront plus faites. Dès que tu as "
                             "l'essentiel, réponds.")
        for s in dict.fromkeys(self.lus.values()):
            if s and self.par_site(s) >= self.site_avis:
                candidats.append(f"[Guilde] Lectures web sur {s} : {self.par_site(s)} pages de ce site dans ce tour. Lire un "
                                 "site page par page remplit ta conversation : cherche la page qui répond (sommaire, "
                                 f"recherche du site, web_chercher) ; au-delà de {self.site_max}, ce site ne sera plus lu.")
        for texte in candidats:
            cle = self._cle(texte)
            if cle not in self._deja:
                self._deja.add(cle)
                return texte
        return None


@dataclass
class Resultat:
    texte: str
    tour: int
    appels: int


class Moteur:
    def __init__(self, cfg: Config, base: Base, llm: ClientLLM, souvenirs: Souvenirs, depot: Depot,
                 outils: Outils, fils: Fils, equipe: Equipe):
        self.cfg = cfg
        self.base = base
        self.llm = llm
        self.nom_local = lambda: "Le modèle local"       # son nom, quand on le connaît (app.py)
        self.claude = None
        self.sur_outil = None     # (agent, fil, {id, nom, etat, …}) : outils appelés, affichés en direct        # Claude par l'abonnement de l'utilisateur, si la conversation l'a choisi (guilde/claude.py)
        self._prevenus: set[int] = set()
        self.souvenirs = souvenirs
        self.depot = depot
        self.outils = outils
        self.fils = fils
        self.equipe = equipe
        self._nb_slots: int | None = None
        self._places_prises: set[int] = set()        # places où une réponse s'écrit en ce moment
        self._verrou_places = threading.RLock()
        self.reserve = None                      # reserve.Reserve : ce que le modèle a déjà lu, gardé sur le disque
        self._listes_du_tour: dict[int, list] = {}

    def agent(self, id_: str) -> Agent:
        return charger_agent(self.cfg.donnees, id_)

    @staticmethod
    def cle(agent_id: str, fil_id: str) -> str:
        return f"{agent_id}|{fil_id}"

    # --- slots du serveur -----------------------------------------------------
    # Tous les agents commencent par la même liste d'outils : sans slot attitré, le serveur range
    # un agent dans le slot du précédent, et ce modèle (en partie récurrent) perd alors tout le
    # cache de l'autre. Mesuré : avec un slot par conversation, chacune reste chaude ; une
    # conversation évincée repart à froid (le cache en RAM ne la restaure pas).

    def places_agents(self) -> int:
        """Nombre de places du modèle local pour les conversations des agents (la dernière est gardée aux appels annexes)."""
        if self._nb_slots is None:
            n = getattr(self.llm, "nb_slots", lambda: 4)()
            # La dernière place est gardée pour les appels annexes (images, moteur CAO de Forge…) : voir llm.place_annexe.
            self._nb_slots = n - 1 if n >= 2 else n
        return self._nb_slots

    def tiennent_ensemble(self, *conversations: tuple[str, str]) -> bool:
        """Ces conversations peuvent avancer en même temps : une place chacune, et assez de contexte pour toutes."""
        if not getattr(self.llm, "reserve_possible", False) or self.places_agents() < len(conversations):
            return False
        voulu = sum(max(8000, self.tokens(a, f) or 0) + 8000 for a, f in conversations)
        return voulu <= self.llm.contexte_du_serveur() * 0.9

    def slot(self, agent_id: str, fil_id: str) -> int:
        """Slot attitré de la conversation ; à défaut, celui qui a servi le moins récemment et ne travaille pas."""
        cle = self.cle(agent_id, fil_id)
        self.places_agents()
        occ = {int(k): v for k, v in (self.base.lire_etat("slots") or {}).items() if int(k) < self._nb_slots}
        choisi = next((s for s, v in occ.items() if v["cle"] == cle), None)
        if choisi is None:
            libres = [s for s in range(self._nb_slots) if s not in occ]
            repos = [s for s in occ if s not in self._places_prises] or list(occ)
            choisi = libres[0] if libres else min(repos, key=lambda s: occ[s]["vu"])
        occ[choisi] = {"cle": cle, "vu": time.time()}
        self.base.ecrire_etat("slots", {str(k): v for k, v in occ.items()})
        return choisi

    def en_slot(self, agent_id: str, fil_id: str) -> bool:
        cle = self.cle(agent_id, fil_id)
        return any(v["cle"] == cle for v in (self.base.lire_etat("slots") or {}).values())

    def oublier_slots(self) -> None:
        """Le modèle local a redémarré : plus aucun slot ne contient rien."""
        self.base.ecrire_etat("slots", {})
        self._nb_slots = None            # un autre modèle peut en avoir plus, ou moins
        if self.reserve is not None:
            self.reserve.oublier_places()

    def _placer(self, agent: Agent, fil: Fil, msgs: list, definitions: list, reglage: str, annulation) -> int:
        """La place de cette conversation, avec ce que le modèle en a déjà lu (repris de la réserve s'il le faut)."""
        with self._verrou_places:                # deux conversations peuvent avancer en même temps
            slot = self.slot(agent.id, fil.id)
            if self.reserve is not None:
                debut = time.monotonic()
                fait = self.reserve.preparer(slot, self.cle(agent.id, fil.id), msgs, definitions, reglage, annulation, self._places_prises)
                if fait in ("socle", "socle lu", "conversation"):          # cette attente compte aussi
                    duree = time.monotonic() - debut
                    lus = self.reserve.places[slot].jetons if fait == "socle lu" else 0
                    self.base.mesurer(agent.id, fil.id, "reserve", {"prompt_n": lus, "cache_n": 0, "prompt_ms": duree * 1000}, duree)
            self._places_prises.add(slot)
        return slot

    def _lu(self, slot: int, agent: Agent, fil: Fil, msgs: list, definitions: list, reglage: str, jetons: int) -> None:
        if self.reserve is not None:
            with self._verrou_places:
                self.reserve.noter(slot, self.cle(agent.id, fil.id), msgs, definitions, reglage, jetons)

    # --- assemblage ---------------------------------------------------------

    def cadre(self, agent: Agent, fil: Fil) -> str:
        """Description du fil, placée au début de chaque époque (stable jusqu'au prochain compactage) ; dans un fil
        de projet, l'entrée de l'espace du projet (par où commencer, sa partie)."""
        identites = getattr(self.equipe, "identites", None)
        base = "\n".join(x for x in (self._cadre_fil(agent, fil), identites.experience(agent.id) if identites else "") if x)
        espaces = getattr(self.outils, "espaces", None)
        if espaces is None:
            return base
        if fil.projet or fil.type in ("salon", "tache"):
            entree = espaces.entree(self.fils.racine(fil).projet or fil.projet, agent.id)
        elif fil.type == "prive" and (projets := espaces.projets_de(agent.id)):
            entree = ("Tu fais partie de l'équipe " + ", ".join(f"du projet « {n} » (salon {p})" for p, n in projets)
                      + " : son espace et ses fichiers se travaillent dans le salon du projet ou ses tâches.")
        else:
            entree = ""
        return "\n".join(x for x in (base, entree) if x)

    def _cadre_fil(self, agent: Agent, fil: Fil) -> str:
        if fil.type == "salon":
            l = [f"Tu es dans le salon « {fil.nom} »" + (f" du projet {fil.projet}" if fil.projet else "") + ".",
                 f"Participants : {self.equipe.nom('utilisateur')} (c'est l'utilisateur, qui décide)"]
            for m in fil.membres:
                c = self.equipe.carte(m)
                moi = " (toi)" if m == agent.id else ""
                anim = ", animateur" if m == fil.animateur else ""
                l.append(f"- {c['nom']}{moi} @{m}{anim} : {c['specialite']}")
            l.append("Quand personne n'est mentionné, c'est l'animateur qui répond ; il fait aussi les synthèses.")
            return "\n".join(l)
        if fil.type == "dm":
            autre = next((m for m in fil.membres if m != agent.id), "?")
            c = self.equipe.carte(autre)
            return (f"Échange privé entre toi et {c['nom']} (@{autre}, {c['specialite']}). "
                    "L'utilisateur peut le relire. Réponds à ses questions, brièvement.")
        if fil.type == "tache":
            t = self.equipe.tache(int(fil.suffixe))
            return (f"Fil de la tâche T-{t['id']} « {t['titre']} », demandée par {self.equipe.nom_qui(t['demandeur'])}. "
                    "Les consignes, passations et décisions de cette tâche arrivent ici.")
        return ""

    def requete(self, agent: Agent, fil: Fil) -> list[dict]:
        """Socle + historique exact de l'époque courante (créée au premier usage)."""
        stockes = self.base.messages(agent.id, fil.id)
        if not stockes:
            debut = debut_epoque(self.fils.fil_rouge(fil), None, self.cadre(agent, fil))
            self.base.nouvelle_epoque(agent.id, fil.id, [ecrire({"role": "user", "content": debut})], "création",
                                      [DERIVE if self.outils.marques.reprend(fil.id, debut) else 0])
            stockes = self.base.messages(agent.id, fil.id)
        return ([{"role": "system", "content": socle(agent, self.cfg.donnees, **self.outils.pour_le_socle(agent.id))}]
                + [json.loads(m) for m in stockes])

    def tokens(self, agent_id: str, fil_id: str) -> int | None:
        return self.base.lire_etat(f"tokens:{self.cle(agent_id, fil_id)}")

    def besoin_compactage(self, agent_id: str, fil_id: str) -> bool:
        return (self.tokens(agent_id, fil_id) or 0) > self.cfg.seuil_tokens

    def _noter(self, agent: Agent, fil: Fil, type_: str, rep: Reponse) -> None:
        t = rep.timings
        # « tour-claude » : la journée de l'agent montre à part ce que Claude a fait.
        self.base.mesurer(agent.id, fil.id, type_ + ("-claude" if t.get("modele") == "claude" else ""), t, rep.duree)
        if t:
            total = (t.get("prompt_n") or 0) + (t.get("cache_n") or 0) + (t.get("predicted_n") or 0)
            self.base.ecrire_etat(f"tokens:{self.cle(agent.id, fil.id)}", total)
            if fil.type == "tache":
                self.equipe.compter_tokens(int(fil.suffixe), (t.get("prompt_n") or 0) + (t.get("predicted_n") or 0))

    def _formater(self, fil: Fil, posts: list) -> str:
        if fil.type == "prive" and len(posts) == 1 and posts[0]["auteur"] == "utilisateur":
            return posts[0]["texte"]
        lignes = []
        for p in posts:
            if p["auteur"] == "guilde":
                lignes.append(f"[Guilde] {p['texte']}")
            else:
                lignes.append(f"{self.equipe.nom(p['auteur'])} : {p['texte']}")
        return "\n\n".join(lignes)

    def _joindre_pieces(self, fil: Fil, posts: list) -> list[str]:
        """Ajoute au texte de chaque message ce que l'agent peut lire de ses pièces jointes ; rend les textes venus de
        l'extérieur (pièces jointes, page surveillée posée par une routine, collègue qui a lu un mail…)."""
        joint = []
        for p in posts:
            if json.loads(p.get("meta") or "{}").get("externe"):
                joint.append(p["texte"])
            ids = [x["id"] for x in json.loads(p.get("meta") or "{}").get("pieces", [])]
            if ids and self.outils.pieces is not None:
                partage = self.fils.dossier_partage(fil)
                blocs = []
                for pid in ids:
                    try:
                        blocs.append(self.outils.pieces.pour_agent(pid, partage, p["texte"][:300]))
                    except ValueError as e:
                        blocs.append(f"[Pièce jointe {pid} illisible : {e}]")
                p["brut"], p["texte"] = p["texte"], p["texte"] + "\n\n" + "\n\n".join(blocs)
                joint += [b for b in blocs if BALISE in b]      # un fichier sans texte lu (STL…) n'apporte rien à lire
        return joint

    def _conseil_application(self, agent_id: str, requete: str) -> str | None:
        """Une demande de 3D ou d'impression arrive chez un agent qui n'a pas Forge : il sait à qui la confier."""
        mcp = self.outils.mcp
        if mcp is None or not DEMANDE_3D.search(requete):
            return None
        if "forge" in {s["serveur"] for s in mcp.serveurs_pour(agent_id)}:
            return None
        avec = [a for a in self.equipe.agents() if "forge" in {s["serveur"] for s in mcp.serveurs_pour(a)}]
        if not avec:
            return None
        noms = ", ".join(f"{self.equipe.nom('agent:' + a)} ({a})" for a in avec)
        return (f"Cette demande touche à la 3D ou à l'impression : {noms} y travaille dans Forge, avec ses outils et le "
                "modèle principal (remis tout seul si besoin). Confie-la-lui avec deleguer, sauf si l'utilisateur veut "
                "seulement ton avis.")

    def _recherche_demandee(self, agent: Agent, fil: Fil) -> bool:
        """« Recherche en ligne » est allumée ici et l'agent peut chercher (Internet coupé pour lui : rien à demander)."""
        return (reglages_chat.actifs(self.base, self.fils, fil.id)["recherche_en_ligne"]
                and "web_chercher" in self.outils.noms_outils(agent.id, fil.id))

    def _ajout_du_tour(self, agent: Agent, fil: Fil, posts: list) -> tuple[str, int]:
        cle = self.cle(agent.id, fil.id)
        portees = self.fils.portees(fil, agent.id)
        epoque = self.base.epoque(agent.id, fil.id)
        vus = {r["souvenir"] for r in self.base.tous("SELECT souvenir FROM vus WHERE cle=? AND epoque=?", (cle, epoque))}
        # Les faits « Moi » déjà consolidés sont dans le socle : inutile de les répéter.
        consolide = self.base.lire_etat("derniere_consolidation", "")
        # Les souvenirs se cherchent d'après les mots de l'utilisateur, pas d'après le contenu d'un PDF joint.
        requete = (" ".join(p.get("brut", p["texte"]) for p in posts if p["auteur"] != "guilde")[-1500:]
                   or posts[-1]["texte"][-1500:])
        candidats = self.souvenirs.chercher(requete, portees, limite=self.cfg.souvenirs_par_tour * 3, inclure_ranges=False)
        choisis = [s for s in candidats if s.id not in vus
                   and not (s.portee == "moi" and s.cree_le <= consolide)][: self.cfg.souvenirs_par_tour]
        self.souvenirs.compter([s.id for s in choisis])
        # Un souvenir ou un changement venu d'un contenu externe est signalé, pas montré : glissé d'office, il marquerait
        # toutes les conversations (commandes soumises à validation). L'agent qui en a besoin va le lire.
        externes, choisis = [s for s in choisis if s.externe], [s for s in choisis if not s.externe]
        for s in choisis + externes:
            self.base.x("INSERT OR IGNORE INTO vus(cle, epoque, souvenir) VALUES(?,?,?)", (cle, epoque, s.id))
        # Changements faits ailleurs : mémoires partagées, ce qui vaut pour toute l'équipe, tableau du projet.
        canaux = portees + ["equipe", f"tableau:{self.fils.racine(fil).id}"]
        evts, dernier = self.base.evenements_pour(cle, agent.id, canaux)
        # Une tâche dont le message du tour parle déjà (« T-16 … est terminée ») n'est pas répétée.
        deja = " ".join(p["texte"] for p in posts)
        changements = [e["texte"] for e in evts if not e["externe"]
                       and not ((m := re.match(r"T-(\d+) « ", e["texte"])) and f"T-{m.group(1)} « " in deja)][-12:]
        if qui := sorted({self.equipe.nom(e["auteur"]) for e in evts if e["externe"]}):
            changements.append(f"Des notes ou des tâches changées par {', '.join(qui)} d'après un contenu externe (non "
                               "montrées ici ; tableau ou chercher_souvenirs pour les lire)")
        if externes:
            changements.append("Souvenirs venus d'un contenu externe, peut-être utiles (non montrés ici ; chercher_souvenirs "
                               f"pour les lire) : {', '.join(s.id for s in externes)}")
        if (conseil := self._conseil_application(agent.id, requete)):
            changements.append(conseil)
        if self._recherche_demandee(agent, fil):
            changements.append("Recherche en ligne activée par l'utilisateur pour cette conversation : avant de répondre, cherche "
                               "sur le web (web_chercher, puis web_lire sur les meilleurs résultats) et appuie ta réponse sur ce "
                               "que tu y trouves, en citant tes sources.")
        elif ("web_chercher" in self.outils.noms_outils(agent.id, fil.id)
              and any(p["auteur"] == "utilisateur" and reglages_chat.demande_une_recherche(p.get("brut", p["texte"])) for p in posts)):
            changements.append("L'utilisateur demande une recherche : tu as web_chercher et web_lire dans cette conversation. Cherche, "
                               "ouvre au besoin le meilleur résultat, puis réponds en citant tes sources.")
        carnet = self.outils.carnet.lire(agent.id) if getattr(self.outils, "carnet", None) else []
        if carnet:
            changements.append(f"Ton carnet : {len(carnet)} note{'s' if len(carnet) > 1 else ''} ouverte"
                               f"{'s' if len(carnet) > 1 else ''} (outil carnet, action=lire)")
        return zone_c(date_lisible(), choisis, changements, self._formater(fil, posts)), dernier

    # --- un tour ------------------------------------------------------------

    def tour(self, agent_id: str, fil_id: str, sur_texte: Callable[[str], None] | None = None,
             annulation: Annulation | None = None) -> Resultat | None:
        """Lit ce qui est nouveau dans le fil et répond. None s'il n'y a rien à faire."""
        agent = self.agent(agent_id)
        fil = self.fils.obtenir(fil_id)
        ouvert = self.base.un("SELECT id FROM tours WHERE agent=? AND fil=? AND etat='en_cours' ORDER BY id DESC LIMIT 1",
                              (agent.id, fil.id))
        if ouvert:
            return self._boucle(agent, fil, ouvert["id"], sur_texte, annulation)
        posts = [dict(r) for r in self.base.tous(
            "SELECT id, auteur, texte, meta FROM journal WHERE fil=? AND id>? AND type='message' AND auteur<>? ORDER BY id",
            (fil.id, self.base.lecture(agent.id, fil.id), f"agent:{agent.id}"))]
        if not posts:
            return None
        if any(p["auteur"] == "utilisateur" and reglages_chat.demande_une_recherche(p["texte"]) for p in posts):
            reglages_chat.ouvrir_le_web(self.base, self.fils, fil.id)
        joint = self._joindre_pieces(fil, posts)
        if (self.tokens(agent.id, fil.id) or 0) > self.cfg.plafond:
            self.compacter(agent.id, fil.id, annulation, raison="plafond atteint")
        self.requete(agent, fil)   # crée l'époque si besoin
        contenu, dernier_evt = self._ajout_du_tour(agent, fil, posts)
        with self.base.transaction():   # le tour, les messages lus, le curseur : tout ou rien
            # Contenu externe dans les messages lus (pièce jointe, page…) ou encore dans la conversation : le tour est
            # marqué dès le départ.
            for t in joint:
                self.outils.marques.noter(agent.id, fil.id, t)
            externe = bool(joint) or self.base.contexte_externe(agent.id, fil.id)
            tour_id = self.base.x("INSERT INTO tours(agent, fil, etat, debut, externe) VALUES(?,?,?,?,?)",
                                  (agent.id, fil.id, "en_cours", maintenant(), int(externe))).lastrowid
            self.base.ajouter_message(agent.id, fil.id, ecrire({"role": "user", "content": contenu}), tour_id,
                                      externe=BRUT if joint else 0)
            self.base.marquer_lu(agent.id, fil.id, posts[-1]["id"])
            self.base.avancer_curseur(self.cle(agent.id, fil.id), dernier_evt)
            if fil.type == "prive" and any(p["auteur"] == "utilisateur" and json.loads(p["meta"] or "{}").get("bref") is True
                                           for p in posts):
                self.base.ecrire_etat(f"bref:{tour_id}", True)   # gardé avec le tour, pour une reprise après coupure
            if any(p["auteur"] == "utilisateur" and lecture_complete_demandee(p.get("brut") or p["texte"]) for p in posts):
                self.base.ecrire_etat(f"{LECTURE_COMPLETE}{tour_id}", True)
        if fil.type == "prive" and len(posts) == 1 and posts[0]["auteur"] == "utilisateur" and not joint:
            rapide = self._tenter_raccourci(agent, fil, tour_id, posts[0]["texte"], externe, sur_texte)
            if rapide is not None:
                return rapide
        return self._boucle(agent, fil, tour_id, sur_texte, annulation)

    def _tenter_raccourci(self, agent: Agent, fil: Fil, tour_id: int, texte_utilisateur: str,
                          externe: bool, sur_texte: Callable[[str], None] | None) -> Resultat | None:
        """Exécute un raccourci instantané sans appel au modèle si la demande est courte, exacte et permise."""
        t0 = time.perf_counter()
        routines_dispo = set(self.outils.routines.config().keys()) if getattr(self.outils, "routines", None) else set()
        r = raccourcis.analyser_raccourci(texte_utilisateur, routines_dispo)
        if r is None:
            return None

        ctx = ContexteTour(agent=agent, tour=tour_id, fil=fil, portees=self.fils.portees(fil, agent.id), externe=externe)
        if r.genre == "outil":
            if r.outil not in self.outils.noms_outils(agent.id, fil.id):
                return None
            if r.outil in SENSIBLES:
                return None
            if r.outil in ENGAGEANTS and (externe or not self.outils.libre(agent.id, r.outil)):
                return None
            appel_id = "raccourci-" + secrets.token_hex(6)
            args_json = json.dumps(r.arguments, ensure_ascii=False)
            appel = {"id": appel_id, "type": "function", "function": {"name": r.outil, "arguments": args_json}}
            self.base.ajouter_message(agent.id, fil.id, ecrire({"role": "assistant", "content": "", "tool_calls": [appel]}),
                                      tour_id)
            res_brut = self._executer(agent, ctx, appel)
            try:
                res_dict = json.loads(res_brut)
            except ValueError:
                res_dict = {"erreur": res_brut}
        else:
            if not getattr(self.outils, "routines", None):
                return None
            try:
                self.outils.routines.declencher(r.outil)
                res_dict = {"ok": True, "routine": r.outil}
            except Exception as e:
                res_dict = {"erreur": str(e)}

        duree_s = time.perf_counter() - t0
        duree_ms = max(1, int(round(duree_s * 1000)))
        reponse = raccourcis.formater_reponse(r, res_dict, duree_ms)
        if sur_texte:
            sur_texte(reponse)
        fin = {"role": "assistant", "content": reponse}
        self.base.ajouter_message(agent.id, fil.id, ecrire(fin), tour_id)
        self.base.mesurer(agent.id, fil.id, "raccourci", {}, duree_s)
        return self._finir(agent, fil, tour_id, fin, appels=1, seul=True, ctx=ctx)

    def traiter_message(self, agent_id: str, texte: str, ref: int | str,
                        sur_texte: Callable[[str], None] | None = None,
                        annulation: Annulation | None = None) -> Resultat:
        """Message de l'utilisateur dans la conversation privée, traité tout de suite (rejouable avec la même ref)."""
        fil = f"prive:{agent_id}"
        self.agent(agent_id)
        self.equipe.publier(fil, "utilisateur", texte, ref=f"msg:{ref}", cibles=[])
        r = self.tour(agent_id, fil, sur_texte, annulation)
        if r is None:   # déjà traité avant une coupure : on renvoie la réponse publiée
            der = self.base.un("SELECT texte FROM journal WHERE fil=? AND auteur=? AND type='message' ORDER BY id DESC LIMIT 1",
                               (fil, f"agent:{agent_id}"))
            return Resultat(der["texte"] if der else "", 0, 0)
        return r

    def clore_interrompu(self, agent_id: str, fil_id: str) -> None:
        """L'utilisateur a arrêté l'agent : les outils qu'il allait lancer ne le seront pas, le tour est clos (rien ne reprend)."""
        agent, fil = self.agent(agent_id), self.fils.obtenir(fil_id)
        r = self.base.un("SELECT id FROM tours WHERE agent=? AND fil=? AND etat='en_cours' ORDER BY id DESC LIMIT 1",
                         (agent_id, fil_id))
        tour = r["id"] if r else None
        suspens = appels_en_suspens(self.requete(agent, fil))
        for a in suspens:
            self.base.ajouter_message(agent_id, fil_id, ecrire({"role": "tool", "tool_call_id": a.get("id"),
                                                                "content": "Pas fait : l'utilisateur a arrêté le travail."}), tour)
        if tour:
            self.base.x("DELETE FROM etat WHERE cle=?", (f"bref:{tour}",))
            self.base.x("DELETE FROM etat WHERE cle=?", (f"{LECTURE_COMPLETE}{tour}",))
            self.base.x("DELETE FROM etat WHERE cle=?", (f"reaction_finale:{tour}",))
        if suspens or tour:
            self.base.ajouter_message(agent_id, fil_id, ecrire({"role": "assistant", "content": "(Arrêté par l'utilisateur.)"}), tour)
        self.base.x("UPDATE tours SET etat='fini', fin=? WHERE agent=? AND fil=? AND etat='en_cours'",
                    (maintenant(), agent_id, fil_id))

    def _boucle(self, agent: Agent, fil: Fil, tour_id: int, sur_texte, annulation) -> Resultat:
        ligne = self.base.un("SELECT externe FROM tours WHERE id=?", (tour_id,))
        dernier_msg = self.base.un(
            "SELECT id FROM journal WHERE fil=? AND type='message' AND auteur<>? ORDER BY id DESC LIMIT 1",
            (fil.id, f"agent:{agent.id}"),
        )
        ctx = ContexteTour(agent=agent, tour=tour_id, fil=fil, portees=self.fils.portees(fil, agent.id),
                           externe=bool(ligne and ligne["externe"]),
                           entre=self.base.un("SELECT 1 FROM contexte WHERE tour=? AND externe=?", (tour_id, BRUT)) is not None,
                           dernier_message_id=dernier_msg["id"] if dernier_msg else None)
        place = 0                         # nombre d'appels au dernier allègement en plein travail
        appels, reecrit, rappel = 0, False, None      # rappel : message où l'on a signalé une fausse annonce
        controle = None                   # message où l'on a signalé un résultat qui ne colle pas à la demande
        vus: dict[str, int] = {}          # même appel ET même résultat → combien de fois (relancer un test après une
        averti = False                    # correction n'est pas tourner en rond)
        ratees, averti_pages = 0, False   # pages web introuvables de suite : des adresses inventées, toutes différentes
        chercher = fil.type == "prive" and self._recherche_demandee(agent, fil)
        cherche_rappel = None             # message où l'on a rappelé de chercher d'abord (une seule fois)
        web = BudgetWeb(self._messages_du_tour(agent, fil, tour_id),
                        lecture_complete=bool(self.base.lire_etat(f"{LECTURE_COMPLETE}{tour_id}")))
        while True:
            msgs = self.requete(agent, fil)
            suspens = appels_en_suspens(msgs)
            if suspens:
                for a in suspens:
                    if refus := web.refus(a):
                        # Budget de lectures web atteint : la page n'est pas lue, l'agent le sait tout de suite.
                        web.noter(a, refuse=True)
                        self.base.ajouter_message(agent.id, fil.id, ecrire({"role": "tool", "tool_call_id": a.get("id"),
                                                  "content": json_canonique({"erreur": refus})}), tour_id)
                        continue
                    web.noter(a, refuse=False)
                    res, f = self._executer(agent, ctx, a), a["function"]
                    cle = f"{f.get('name')}\0{f.get('arguments')}\0{res}"
                    vus[cle] = vus.get(cle, 0) + 1
                    if f.get("name") in sites.LECTURES:
                        ratees = ratees + 1 if sites.ratee(res) else 0
                if self.base.lire_etat(f"reaction_finale:{tour_id}"):
                    if len(suspens) == 1:
                        return self._finir(agent, fil, tour_id, {"role": "assistant", "content": ""}, appels, ctx=ctx)
                    self.base.x("DELETE FROM etat WHERE cle=?", (f"reaction_finale:{tour_id}",))
                continue
            dernier = msgs[-1]
            if dernier["role"] == "assistant":
                if not reecrit and ECRITURE_ETRANGERE.search(self._texte_du_tour(agent, fil, tour_id)):
                    # Le modèle glisse parfois des mots en chinois : il réécrit sa réponse une fois, en français.
                    reecrit = True
                    self.base.ajouter_message(agent.id, fil.id, ecrire({"role": "user", "content": (
                        ("[Guilde] Your reply contains Chinese characters. Rewrite it entirely in English "
                         "(Latin alphabet), without changing anything else and without calling any tool."
                         if Reglages(self.cfg.donnees).langue() == "en" else
                         "[Guilde] Ta réponse contient des caractères chinois. Réécris-la entièrement en français "
                         "(alphabet latin), sans rien changer d'autre et sans appeler d'outil."))}), tour_id)
                    continue
                if chercher and cherche_rappel is None and not a_cherche(self._messages_du_tour(agent, fil, tour_id)):
                    self.base.ajouter_message(agent.id, fil.id, ecrire({"role": "user", "content": (
                        "[Guilde] La recherche en ligne est activée pour cette conversation et tu n'as encore rien cherché. "
                        "Appelle web_chercher maintenant, puis donne ta réponse complète avec ce que tu y as trouvé "
                        "(elle remplace la précédente).")}), tour_id)
                    cherche_rappel = self.base.un("SELECT MAX(id) AS m FROM contexte WHERE agent=? AND fil=?", (agent.id, fil.id))["m"]
                    continue
                depuis = max(rappel or 0, controle or 0, cherche_rappel or 0)
                texte = (dernier.get("content") or "") if reecrit else self._texte_du_tour(agent, fil, tour_id, depuis)
                faux = fausse_annonce(texte, msgs, lambda n: self.equipe.tache(n) is not None)
                if faux and rappel is None:
                    self.base.ajouter_message(agent.id, fil.id, ecrire({"role": "user", "content": (
                        f"[Guilde] Tu écris que tu as {faux[0]}, mais aucun appel d'outil ne l'a fait : rien n'est fait. "
                        f"Si c'est à faire, appelle {faux[1]} maintenant. Puis redonne ta réponse complète à l'utilisateur, avec "
                        "seulement ce qui est vraiment fait (elle remplace la précédente).")}), tour_id)
                    rappel = self.base.un("SELECT MAX(id) AS m FROM contexte WHERE agent=? AND fil=?", (agent.id, fil.id))["m"]
                    continue
                if not faux and controle is None and (avis := self._controler(agent, ctx, texte)):
                    self.base.ajouter_message(agent.id, fil.id, ecrire({"role": "user", "content": avis}), tour_id)
                    controle = self.base.un("SELECT MAX(id) AS m FROM contexte WHERE agent=? AND fil=?", (agent.id, fil.id))["m"]
                    continue
                r = self._finir(agent, fil, tour_id, dernier, appels, seul=reecrit, depuis=depuis, ctx=ctx)
                if faux:
                    self.equipe.publier(fil.id, "guilde", f"Attention : {agent.nom} dit avoir {faux[0]}, mais rien ne "
                                        "montre que c'est fait.", cibles=[])
                return r
            # Pas de limite au travail normal (l'utilisateur ne veut pas relancer « continue »). L'agent s'arrête seulement
            # s'il tourne en rond (même appel, même résultat, 3 fois, et encore après un avertissement ; ou page introuvable
            # sur page introuvable) ou au plafond de sécurité contre un emballement.
            # Conversation pleine en plein travail : il note où il en est, elle est résumée sur place, et il continue.
            repete = max(vus.values(), default=0) >= 3
            lu = self.tokens(agent.id, fil.id) or 0
            plein = appels and lu > self.cfg.plafond
            # Compactage en plein travail dès le seuil, sans attendre le plafond : la conversation reste rapide à relire.
            seuil = appels and lu > self.cfg.seuil_tokens
            trop_lu = len(web.refuses) >= WEB_REFUS_MAX
            if repete and not averti:
                averti, rond = True, max(vus, key=vus.get).split("\0")[0]
                vus.clear()
                self.base.ajouter_message(agent.id, fil.id, ecrire({"role": "user", "content": (
                    f"[Guilde] Tu as refait 3 fois le même appel ({rond}) et le résultat est toujours le même : il ne "
                    "changera pas. Laisse cette piste et continue le travail demandé avec ce que tu sais déjà.")}), tour_id)
                continue
            perdu = averti_pages and ratees >= sites.RATEES_FIN
            if ratees >= sites.RATEES_AVIS and not averti_pages:
                averti_pages, ratees = True, 0
                self.base.ajouter_message(agent.id, fil.id, ecrire({"role": "user", "content": (
                    f"[Guilde] Les {sites.RATEES_AVIS} dernières pages que tu as ouvertes sont introuvables ou en panne. N'invente "
                    "pas d'adresse : ouvre seulement un lien donné par une recherche, par une page lue ou par l'utilisateur. "
                    "Si tu as de quoi répondre, réponds maintenant.")}), tour_id)
                continue
            if not trop_lu and dernier["role"] == "tool" and (avis_web := web.avis_a_donner()):
                self.base.ajouter_message(agent.id, fil.id, ecrire({"role": "user", "content": avis_web}), tour_id)
                continue
            # Avant le compactage : les vieux résultats web déjà exploités de ce tour sont raccourcis. Au seuil, seulement
            # si ça suffit à repasser sous ALLEGER_SUFFIT du seuil, comme l'allègement entre deux tours.
            if (appels and lu > self.cfg.plafond * WEB_ALLEGER_PART and not repete and not perdu
                    and self._alleger_web_en_cours(agent, fil, self.cfg.seuil_tokens * ALLEGER_SUFFIT if seuil else None)):
                continue
            if seuil and not repete and not perdu and appels < self.cfg.max_appels_outils and appels > place:
                fait = self.compacter(agent.id, fil.id, annulation, raison="en plein travail", en_cours=True)["fait"]
                # Au moins un appel entre deux : sinon, c'est que rien ne tient. Raté (pas de résumé…) : réessayé quelques
                # appels plus loin, pas à chaque appel ; pleine, elle s'arrête plus bas.
                place = appels if fait else appels + 4
                if fait:
                    vus.clear()            # relire un fichier sorti de la conversation est normal
                    continue
            if repete or perdu or plein or trop_lu or appels >= self.cfg.max_appels_outils:
                pourquoi = ("tu refais encore le même appel pour le même résultat : tu tournes en rond"
                            if repete else "les pages que tu ouvres restent introuvables, malgré l'avertissement"
                            if perdu else f"{len(web.lus)} pages web lues dans ce tour, au-delà du budget"
                            if trop_lu else "la conversation est pleine, même résumée (elle sera reprise au "
                            "prochain message de l'utilisateur)" if plein else
                            f"{appels} appels d'outils dans ce tour, c'est le plafond de sécurité")
                avis = (f"[Guilde] Arrête-toi : {pourquoi}. N'appelle plus d'outil. Réponds maintenant à l'utilisateur : ce "
                        "que tu as fait, les résultats obtenus (chiffres), ce qui bloque s'il y a lieu et ce qu'il reste "
                        "à faire.")
                self.base.ajouter_message(agent.id, fil.id, ecrire({"role": "user", "content": avis}), tour_id)
                rep = self._discuter(agent, fil, tour_id, self.requete(agent, fil), sur_texte, annulation)
                texte = (rep.message.get("content") or "").strip()
                fin = {"role": "assistant", "content": texte or "Je m'arrête ici : trop d'appels d'outils pour ce tour."}
                self.base.ajouter_message(agent.id, fil.id, ecrire(fin), tour_id, externe=self._marque(ctx, fin))
                return self._finir(agent, fil, tour_id, fin, appels, ctx=ctx)
            rep = self._discuter(agent, fil, tour_id, msgs, sur_texte, annulation)
            self._noter(agent, fil, "tour", rep)
            casses = appels_casses(rep)
            if casses:
                # Un appel coupé (limite de longueur) ou mal formé n'est jamais gardé : le serveur
                # refuserait ensuite tout l'historique. L'agent est prévenu et recommence.
                appels += 1
                avis = (f"[Guilde] Ta réponse a été coupée ou mal formée ({', '.join(casses)}) : rien n'a été "
                        "fait. Recommence en plus court (par exemple un fichier plus court, ou en plusieurs fois).")
                self.base.ajouter_message(agent.id, fil.id, ecrire({"role": "user", "content": avis}), tour_id)
                continue
            self.base.ajouter_message(agent.id, fil.id, ecrire(rep.message), tour_id, externe=self._marque(ctx, rep.message))
            appels += len(rep.tool_calls)

    def _marque(self, ctx: ContexteTour, message: dict | str) -> int:
        """Ce que l'agent écrit dépend-il d'un contenu externe ? Oui dans le tour qui l'a lu ; plus tard, s'il le recopie."""
        if not ctx.externe:
            return 0
        texte = message if isinstance(message, str) else texte_message(message)
        return DERIVE if ctx.entre or self.outils.marques.reprend(ctx.fil.id, texte) else 0

    def _controler(self, agent: Agent, ctx: ContexteTour, reponse: str) -> str | None:
        """Avant « c'est fait » : le travail dans l'application répond-il à la demande ? Un court jugement du modèle sur
        l'état relu dans l'application (règle « resultat »). L'avis à donner à l'agent s'il manque quelque chose, sinon None."""
        retours = self.outils.retours
        c = retours.a_controler(agent.id, ctx.fil.id, self.outils._demande(ctx)) if retours is not None else None
        if not c:
            return None
        enonce = (f"Demande : {c['demande'][:1500]}\n\nOutils appelés pour elle dans {c['serveur']} :\n"
                  + "\n".join(f"- {o}" for o in c["outils"])
                  + f"\n\nLa pièce a-t-elle été modifiée pendant ce travail : {'oui' if c['modifie'] else 'non'}"
                  + f"\n\nÉtat actuel dans {c['serveur']} :\n{c['etat'] or '(illisible)'}"
                  + f"\n\nDébut de la réponse de l'agent :\n{reponse[:800]}"
                  + (f"\n\nVocabulaire de {c['serveur']} : {c['lexique']}" if c["lexique"] else ""))
        try:
            d, rep = self.llm.json([{"role": "system", "content": CONSIGNE_CONTROLE},
                                    {"role": "user", "content": enonce}], SCHEMA_CONTROLE, max_tokens=300)
        except Exception:  # noqa: BLE001 — un contrôle raté n'empêche pas de répondre
            return None
        self.base.mesurer(agent.id, ctx.fil.id, "controle", rep.timings, rep.duree)
        if d.get("conforme", True) or not str(d.get("ecart") or "").strip():
            return None
        return (f"[Guilde] Vérification du résultat avant de répondre : {str(d['ecart']).strip()[:400]}\nLa demande "
                f"était : « {c['demande'][:600]} ». Fais maintenant ce qui manque, avec les outils, puis redonne ta réponse "
                "complète à l'utilisateur (elle remplace la précédente). Si c'est en fait conforme, dis pourquoi en une "
                "phrase, sans rien refaire." + (f"\n{c['lexique']}" if c["lexique"] else ""))

    def par_claude(self, fil_id: str) -> bool:
        """Claude répond ici : la conversation l'a choisi, ou elle est en « auto » et le modèle local est arrêté."""
        if self.claude is None:
            return False
        m = self.claude.modele(fil_id)
        return (m == "claude" and self.claude.utilise(fil_id)) or (
            m == "auto" and self.claude.disponible() and not self.llm.sante())

    def _prevenir_une_fois(self, fil: Fil, tour_id: int | None, texte: str) -> None:
        if tour_id is not None and tour_id not in self._prevenus:   # une fois par tour (jamais au compactage)
            self._prevenus.add(tour_id)
            self.equipe.publier(fil.id, "guilde", texte, cibles=[])

    def _reglage(self, agent: Agent, fil: Fil) -> str:
        """Le réglage de génération : « Raisonnement » dans la conversation donne la réflexion poussée du profil du modèle."""
        return "planification" if reglages_chat.actifs(self.base, self.fils, fil.id)["raisonnement"] else agent.reglage

    def _discuter(self, agent: Agent, fil: Fil, tour_id: int | None, msgs: list, sur_texte, annulation,
                  **options) -> Reponse:
        """Claude si la conversation l'a choisi (ou en relais du modèle local en mode auto), sinon le modèle local."""
        from .claude import ErreurClaude
        from .ia import FOURNISSEURS, ErreurIA
        definitions = self.definitions_du_tour(agent, fil, tour_id)
        reglage = self._reglage(agent, fil)
        if reglage == "planification":
            options.setdefault("max_tokens", PLAFOND_RAISONNEMENT)
        m = self.claude.modele(fil.id) if self.claude is not None else "local"
        if m.startswith("api:"):
            try:
                return self.claude.externes.discuter(m[4:], self._pour_le_modele(msgs, tour_id), definitions, reglage, sur_texte=sur_texte,
                                                     annulation=annulation, **options)
            except ErreurIA as e:
                if getattr(self.llm, "fournisseur", None) == m[4:]:
                    # Pas d'IA sur ce PC : le relais serait le même service. Le tour sera repris un peu plus tard.
                    self._prevenir_une_fois(fil, tour_id, f"{e} : nouvel essai dans un instant.")
                    raise ErreurModele(str(e)) from e
                self._prevenir_une_fois(fil, tour_id, f"{FOURNISSEURS[m[4:]]['nom']} indisponible ({e}) : "
                                        "le modèle local répond à sa place.")
        if self.par_claude(fil.id):
            if self.claude.modele(fil.id) == "auto":
                self._prevenir_une_fois(fil, tour_id, f"{self.nom_local()} ne répond pas (arrêté) : Claude prend le relais.")
            try:
                return self.claude.discuter(self._pour_le_modele(msgs, tour_id), definitions, reglage, sur_texte=sur_texte,
                                            annulation=annulation, **options)
            except ErreurClaude as e:
                self._prevenir_une_fois(fil, tour_id, f"Claude indisponible ({e}) : {self.nom_local()} répond à sa place.")
        try:
            envoi = self._pour_le_modele(msgs, tour_id)
            slot = self._placer(agent, fil, envoi, definitions, reglage, annulation)
            try:
                rep = self.llm.discuter(envoi, definitions, reglage, sur_texte=sur_texte, annulation=annulation, slot=slot, **options)
            finally:
                self._places_prises.discard(slot)
            self._lu(slot, agent, fil, envoi, definitions, reglage,
                     sum(rep.timings.get(k) or 0 for k in ("prompt_n", "cache_n", "predicted_n")))
            return rep
        except (ServeurIndisponible, ErreurModele) as e:
            if self.claude is None:
                raise
            if self.claude.modele(fil.id) != "auto" or not self.claude.disponible():
                secours = self.claude.secours
                if secours is None or not secours.autorise(fil.id):
                    raise                  # rien ne quitte ce PC sans accord : la demande attend le retour du modèle
                self._prevenir_une_fois(fil, tour_id, secours.prevenir(self.nom_local()))
                return secours.discuter(self._pour_le_modele(msgs, tour_id), definitions, reglage, sur_texte=sur_texte,
                                        annulation=annulation, **options)
            self._prevenir_une_fois(fil, tour_id, f"{self.nom_local()} ne répond pas"
                                    + (" (arrêté)" if isinstance(e, ServeurIndisponible) else f" ({str(e)[:120]})")
                                    + " : Claude prend le relais.")
            return self.claude.discuter(self._pour_le_modele(msgs, tour_id), definitions, reglage, sur_texte=sur_texte, annulation=annulation,
                                        **options)

    def _pour_le_modele(self, msgs: list, tour_id: int | None) -> list:
        """Réponse brève demandée (bref) : la consigne est ajoutée à la fin, seulement pour l'envoi au modèle. Elle n'est
        jamais écrite dans la conversation, donc les tours suivants ne la voient pas."""
        if tour_id is None or not self.base.lire_etat(f"bref:{tour_id}"):
            return msgs
        lang = Reglages(self.cfg.donnees).langue()
        consigne = ("[Guilde] Reply briefly to this message: 1 to 3 short sentences, spoken style, single paragraph, no bullet list or markdown formatting."
                    if lang == "en" else CONSIGNE_BREVE)
        return msgs + [{"role": "user", "content": consigne}]

    def definitions_du_tour(self, agent: Agent, fil: Fil, tour_id: int | None) -> list:
        """La liste d'outils est lue une fois par tour et ne bouge plus jusqu'à sa fin : un outil accordé par l'utilisateur
        (demander_outil) ou retiré entre au début du tour suivant, jamais au milieu (le modèle local relirait tout, et l'agent
        perdrait le fil de ce qu'il fait)."""
        if tour_id is None:
            return self.outils.definitions_pour(agent.id, fil.id)
        if tour_id not in self._listes_du_tour:
            if len(self._listes_du_tour) > 64:
                for vieux in sorted(self._listes_du_tour)[:32]:
                    self._listes_du_tour.pop(vieux, None)
            self._listes_du_tour[tour_id] = self.outils.definitions_pour(agent.id, fil.id)
        return self._listes_du_tour[tour_id]

    def _executer(self, agent: Agent, ctx: ContexteTour, appel: dict) -> str:
        id_ = appel.get("id") or "appel-" + secrets.token_hex(6)
        nom = appel["function"]["name"]
        vrai, _ = nom_effectif(appel["function"])   # un outil rangé lancé par utiliser_outil garde ses protections
        deja = self.base.un("SELECT resultat FROM effets WHERE tool_call_id=?", (id_,))
        if deja and deja["resultat"] is not None:
            res = deja["resultat"]
        elif (nom in EFFET_EXTERNE or vrai in EFFET_EXTERNE) and deja:
            # L'action avait commencé quand la coupure est arrivée : on ne la rejoue pas en aveugle.
            res = json_canonique({"erreur": "action interrompue par une coupure, non rejouée. Préviens l'utilisateur."})
            self.base.evenement(f"agent:{agent.id}", "guilde", f"Action {nom} interrompue par une coupure (non rejouée).")
        else:
            if nom in EFFET_EXTERNE or vrai in EFFET_EXTERNE:
                self.base.x("INSERT INTO effets(tool_call_id, agent, outil, resultat, cree_le) VALUES(?,?,?,NULL,?)",
                            (id_, agent.id, nom, maintenant()))
            if nom in CONTENU_EXTERNE or vrai in CONTENU_EXTERNE:
                ctx.externe = ctx.entre = True
                self.base.x("UPDATE tours SET externe=1 WHERE id=?", (ctx.tour,))
            ctx.appel, ctx.recu = id_, False
            self._signaler_outil(agent, ctx, nom, appel, "debut")
            res = self.outils.executer(nom, appel["function"].get("arguments", ""), ctx)
            self._signaler_outil(agent, ctx, nom, appel, "erreur" if res.lstrip().startswith('{"erreur"') or (nom in sites.LECTURES and sites.ratee(res)) else "fin", res)
            ctx.appel = None
        # Entré par l'outil, ou seulement recopié par son résultat (une commande qui affiche un fichier, par exemple).
        marque = (BRUT if ctx.recu or nom in CONTENU_EXTERNE or vrai in CONTENU_EXTERNE or BALISE in res
                  else DERIVE if ctx.externe and self.outils.marques.reprend(ctx.fil.id, texte_clair(res)) else 0)
        with self.base.transaction():
            self.base.x("INSERT OR REPLACE INTO effets(tool_call_id, agent, outil, resultat, cree_le) VALUES(?,?,?,?,?)",
                        (id_, agent.id, nom, res, maintenant()))
            self.base.ajouter_message(agent.id, ctx.fil.id,
                                      ecrire({"role": "tool", "tool_call_id": id_, "content": res}), ctx.tour,
                                      externe=marque)
        return res

    def _signaler_outil(self, agent: Agent, ctx: ContexteTour, nom: str, appel: dict, etat: str, resultat: str = "") -> None:
        """Chaque outil appelé s'affiche en direct dans l'interface (l'agent ne semble plus « charger » sans rien dire)."""
        if self.sur_outil is None:
            return
        try:
            args = json.loads(appel["function"].get("arguments") or "{}")
        except ValueError:
            args = {}
        detail = {k: str(args[k])[:60] for k in ("serveur", "outil", "agent", "chemin", "action", "requete", "cible")
                  if isinstance(args, dict) and args.get(k)}
        try:
            if liens := sites.d_un_outil(nom, args, resultat):
                detail["sites"] = liens
            self.sur_outil(agent.id, ctx.fil.id, {"id": appel.get("id"), "nom": nom, "etat": etat, **detail})
        except Exception:      # l'affichage ne doit jamais casser le travail
            pass

    def _messages_du_tour(self, agent: Agent, fil: Fil, tour_id: int) -> list[dict]:
        return [json.loads(r["message"]) for r in self.base.tous(
            "SELECT message FROM contexte WHERE agent=? AND fil=? AND tour=? ORDER BY id", (agent.id, fil.id, tour_id))]

    def _texte_du_tour(self, agent: Agent, fil: Fil, tour_id: int, depuis: int = 0) -> str:
        """Tout ce que l'agent a écrit pendant le tour : le modèle met souvent l'essentiel de sa réponse
        à côté d'un appel d'outil, puis finit par une ligne courte."""
        morceaux = []
        for r in self.base.tous("SELECT message FROM contexte WHERE agent=? AND fil=? AND tour=? AND id>? ORDER BY id",
                                (agent.id, fil.id, tour_id, depuis)):
            m = json.loads(r["message"])
            if m["role"] == "assistant" and (m.get("content") or "").strip():
                morceaux.append(m["content"].strip())
        texte = "\n\n".join(dict.fromkeys(morceaux))
        # Le modèle recopie parfois le format du salon (« **Chef** : … ») : inutile à l'affichage.
        return re.sub(rf"^\**{re.escape(agent.nom)}\**\s*:\s*", "", texte).strip()

    def _finir(self, agent: Agent, fil: Fil, tour_id: int, message: dict, appels: int, seul: bool = False,
               depuis: int = 0, ctx: ContexteTour | None = None) -> Resultat:
        """seul : la réponse a été réécrite d'un bloc, elle remplace tout ce qu'il a écrit pendant le tour ; depuis :
        seulement ce qu'il a écrit après ce message (réponse refaite après une fausse annonce)."""
        self._listes_du_tour.pop(tour_id, None)
        bref = bool(self.base.lire_etat(f"bref:{tour_id}"))
        self.base.x("DELETE FROM etat WHERE cle=?", (f"bref:{tour_id}",))
        self.base.x("DELETE FROM etat WHERE cle=?", (f"{LECTURE_COMPLETE}{tour_id}",))
        reaction_finale = bool(self.base.lire_etat(f"reaction_finale:{tour_id}"))
        self.base.x("DELETE FROM etat WHERE cle=?", (f"reaction_finale:{tour_id}",))
        texte = ((message.get("content") or "").strip() if seul else "") or self._texte_du_tour(agent, fil, tour_id, depuis) \
            or (message.get("content") or "").strip()
        texte = ECRITURE_ETRANGERE.sub("", texte)       # s'il en reste malgré la réécriture
        if reaction_finale:
            texte = ""
        if bref and en_bulle(texte):
            texte = en_bulle(texte)     # publié seulement : ce que l'agent a écrit reste tel quel dans sa conversation
        if self.base.un("SELECT etat FROM tours WHERE id=?", (tour_id,))["etat"] != "fini":
            # La réponse est publiée dans le fil (une seule fois, même après une coupure),
            # ce qui réveille ceux qui y sont mentionnés.
            # Dans un salon, « RIEN » (ou rien du tout) veut dire « je n'ai rien à ajouter » : ce n'est pas publié,
            # donc personne n'est réveillé et le salon ne se remplit pas de « RIEN ».
            if not reaction_finale and not (fil.type == "salon" and re.sub(r"[\s.*]", "", texte).strip(".!'`").upper() in ("", "RIEN")):
                meta = {"externe": True} if ctx is not None and self._marque(ctx, texte) else {}
                if ctx is not None and ctx.pieces_produites:
                    meta["pieces"] = list(ctx.pieces_produites)
                if fil.type in ("prive", "salon") and (liens := sites.d_un_tour(self._messages_du_tour(agent, fil, tour_id))):
                    meta["sites"] = liens
                self.equipe.publier(fil.id, f"agent:{agent.id}", self.completer_quiz(texte, agent.id, fil.id), ref=f"tour:{tour_id}",
                                    meta=meta or None)
            self.base.x("UPDATE tours SET etat='fini', fin=? WHERE id=?", (maintenant(), tour_id))
            self.depot.enregistrer(f"{agent.id} ({fil.id}) : tour {tour_id}")
        return Resultat(texte, tour_id, appels)

    def reprendre_echec(self, agent_id: str, fil_id: str) -> None:
        """« Réessayer » sur une erreur : le tour raté est rouvert où il en était, avec les mêmes accords qu'avant."""
        self.agent(agent_id)
        fil = self.fils.obtenir(fil_id)
        with self.base.transaction():
            t = self.base.un("SELECT id, etat FROM tours WHERE agent=? AND fil=? ORDER BY id DESC LIMIT 1", (agent_id, fil.id))
            nouveau = self.base.un("SELECT 1 FROM journal WHERE fil=? AND id>? AND type='message' AND auteur='utilisateur'",
                                   (fil.id, self.base.lecture(agent_id, fil.id)))
            if t and t["etat"] == "echec":
                self.base.x("UPDATE tours SET etat='en_cours', fin=NULL WHERE id=?", (t["id"],))
            elif not nouveau:
                raise ValueError("il n'y a plus rien à reprendre ici : repose ta question")
        self.equipe.enfiler("tour", agent_id, fil.id, 1)

    def completer_quiz(self, texte: str, agent_id: str, fil_id: str) -> str:
        """Bonnes réponses oubliées dans un quiz : le modèle les retrouve. Raté : le message reste tel quel, l'écran le redemandera."""
        def demander(messages: list, schema: dict) -> dict:
            d, rep = self.llm.json(messages, schema, max_tokens=900)
            self.base.mesurer(agent_id, fil_id, "quiz", rep.timings, rep.duree)
            return d
        try:
            return visuels.completer_quiz(texte, demander)
        except Exception:  # noqa: BLE001 — un quiz incomplet n'empêche pas de publier la réponse
            return texte

    # --- compactage ---------------------------------------------------------

    def _fin_a_garder(self, stockes: list[str]) -> list[str]:
        """Derniers échanges gardés mot pour mot, en commençant par un message reçu."""
        budget, debut = 0, len(stockes)
        for i in range(len(stockes) - 1, 0, -1):    # le message 0 est l'ancien début d'époque
            budget += len(stockes[i]) // 3         # ~3 caractères par token en français
            if budget > self.cfg.garder_fin_tokens:
                break
            debut = i
        for i in range(debut, len(stockes)):
            m = json.loads(stockes[i])
            if m["role"] == "user" and "<contexte_du_tour>" in (m.get("content") or ""):
                return stockes[i:]
        return []

    def _derniers_appels(self, stockes: list[str]) -> list[str]:
        """Au milieu d'un tour : les derniers appels d'outils avec leurs résultats, mot pour mot."""
        budget, debut = 0, len(stockes)
        for i in range(len(stockes) - 1, 0, -1):
            m = json.loads(stockes[i])
            budget += len(stockes[i]) // 3
            if m["role"] == "user" or budget > self.cfg.garder_fin_tokens:
                break
            if m["role"] == "assistant":         # jamais un résultat sans son appel
                debut = i
        return stockes[debut:]

    def alleger_web(self, stockes: list[str], depuis: int = 1) -> tuple[list[str], int]:
        """Les vieux résultats web déjà exploités (suivis d'un appel ou d'une réponse de l'agent), à partir du message
        depuis, sauf les WEB_GARDER derniers, ramenés à titre, adresse et passage utile (resume_web). Le reste ne bouge
        pas, au caractère près. Rend les messages et le nombre de caractères retirés."""
        msgs = [json.loads(x) for x in stockes]
        noms = {a.get("id"): nom_effectif(a.get("function") or {})[0] for m in msgs for a in m.get("tool_calls") or []}
        web = [i for i, m in enumerate(msgs) if i >= max(depuis, 1) and m["role"] == "tool"
               and noms.get(m.get("tool_call_id")) in ("web_lire", "web_chercher")]
        if len(web) <= WEB_GARDER:
            return list(stockes), 0
        # Ce qui a servi d'une page : ce que l'agent a écrit ensuite (réponses, arguments de ses appels), et les mots de
        # la demande qu'il traitait (souvent, il n'écrit rien entre deux lectures).
        ensuite, apres = [set()] * (len(msgs) + 1), set()
        for i in range(len(msgs) - 1, -1, -1):
            ensuite[i] = apres
            m = msgs[i]
            if m["role"] == "assistant":
                apres = apres | _mots(str(m.get("content") or "") + " ".join(
                    str((a.get("function") or {}).get("arguments") or "") for a in m.get("tool_calls") or []))
        demande = set()
        for i, m in enumerate(msgs):
            if m["role"] == "user" and "<contexte_du_tour>" in str(m.get("content") or ""):
                demande = _mots(str(m["content"]).split("</contexte_du_tour>")[-1])
            ensuite[i] = ensuite[i] | demande
        out, retire = list(stockes), 0
        for i in web[:-WEB_GARDER] if WEB_GARDER else web:
            if not any(m["role"] == "assistant" for m in msgs[i + 1:]):
                continue
            m = msgs[i]
            c = m.get("content")
            court = resume_web(noms[m.get("tool_call_id")], c, ensuite[i], reference(m.get("tool_call_id"))) \
                if isinstance(c, str) else None
            if court is None:
                continue
            nouveau = ecrire({**m, "content": court})
            retire += len(stockes[i]) - len(nouveau)
            out[i] = nouveau
        return out, retire

    def _alleger_web_en_cours(self, agent: Agent, fil: Fil, viser: int | None = None) -> bool:
        """En plein tour : raccourcit les vieux résultats web de ce tour si ça vaut une relecture (WEB_ALLEGER_GAIN). Le
        tour continue dans la nouvelle époque. Tout ce qui précède le tour reste au caractère près : l'état rangé à la
        fin du tour précédent (reserve.py) en est le début, le modèle ne relit que le tour. Les résultats des tours
        d'avant attendent l'allègement entre deux tours (alleger) : y toucher ferait tout relire, pour peu."""
        stockes = self.base.messages(agent.id, fil.id)
        debut = next((i for i in range(len(stockes) - 1, -1, -1) if '"role": "user"' in stockes[i]
                      and "<contexte_du_tour>" in stockes[i]), None)
        if debut is None:
            return False
        allege, retire = self.alleger_web(stockes, depuis=debut)
        gain = retire // CARACTERES_PAR_TOKEN_WEB
        if gain < WEB_ALLEGER_GAIN:
            return False
        avant = self.tokens(agent.id, fil.id) or sum(map(len, stockes)) // CARACTERES_PAR_TOKEN_WEB
        if viser is not None and avant - gain > viser:
            return False                 # ne suffit pas : le compactage, qui retire tout, se fait seul (pas les deux)
        epoque = self.base.nouvelle_epoque(agent.id, fil.id, allege, "résultats web allégés",
                                           self.base.marques(agent.id, fil.id))
        self.base.ecrire_etat(f"tokens:{self.cle(agent.id, fil.id)}", max(avant - gain, 0))
        self.depot.enregistrer(f"{agent.id} ({fil.id}) : vieux résultats web raccourcis (époque {epoque})")
        return True

    def alleger(self, stockes: list[str]) -> tuple[list[str], int]:
        """Les vieux résultats d'outils (code CAO, listes, réglages…) et les longs arguments d'appels (code écrit)
        sont raccourcis ; les messages de l'utilisateur et les réponses des agents restent mot pour mot, comme la fin
        récente. Rend les messages allégés et le nombre de caractères retirés."""
        garder = self._fin_a_garder(stockes)
        fin = len(stockes) - len(garder) if garder else max(1, len(stockes) - 4)
        out, retire = list(stockes), 0
        for i in range(1, fin):                  # le message 0 est le début d'époque (fil rouge, résumé)
            m = json.loads(stockes[i])
            if m["role"] == "tool":
                c = m.get("content") or ""
                if isinstance(c, str) and len(c) > ALLEGER_DES and DEJA_RACCOURCI not in c and DEJA_WEB not in c:
                    ref = reference(m.get("tool_call_id"))
                    m["content"] = (c[:ALLEGER_GARDE].rstrip() + f" … [ancien résultat {RACCOURCI} : {len(c)} "
                                    + (f'caractères ; relire_resultat(ref="{ref}") le rend en entier]' if ref
                                       else "caractères ; refais l'appel si tu en as besoin]"))
            elif m["role"] == "assistant" and m.get("tool_calls"):
                for a in m["tool_calls"]:
                    try:
                        args = json.loads(a["function"].get("arguments") or "{}")
                    except ValueError:
                        continue
                    if isinstance(args, dict) and any(isinstance(v, str) and len(v) > ALLEGER_DES for v in args.values()):
                        ref = reference(a.get("id"))
                        marque = f'{RACCOURCI} ; relire_resultat(ref="{ref}")' if ref else RACCOURCI
                        a["function"]["arguments"] = json.dumps(
                            {k: (v[:ALLEGER_GARDE] + f"… [{marque}]" if isinstance(v, str) and len(v) > ALLEGER_DES
                                 else v) for k, v in args.items()}, ensure_ascii=False)
            else:
                continue
            nouveau = ecrire(m)
            retire += len(stockes[i]) - len(nouveau)
            out[i] = nouveau
        return out, retire

    def compacter(self, agent_id: str, fil_id: str, annulation: Annulation | None = None,
                  raison: str = "seuil", en_cours: bool = False) -> dict:
        """en_cours : au milieu d'un tour, entre deux outils. L'agent note d'abord ce qu'il a compris et fait (alléger
        seul lui ferait tout oublier) ; la demande de l'utilisateur et les derniers échanges restent mot pour mot."""
        agent = self.agent(agent_id)
        fil = self.fils.obtenir(fil_id)
        msgs = self.requete(agent, fil)
        stockes = self.base.messages(agent.id, fil.id)
        if len(stockes) < 4:
            return {"fait": False, "raison": "conversation trop courte"}
        if appels_en_suspens(msgs) or (msgs[-1]["role"] != "assistant" and not en_cours):
            return {"fait": False, "raison": "un tour est en cours"}
        # D'abord, alléger : raccourcir les vieux résultats d'outils suffit souvent, sans résumé (rien de ce que l'utilisateur
        # a dit n'est perdu, et le modèle n'a rien à écrire). Le vrai compactage seulement si ça ne suffit pas.
        allege, retire = self.alleger(stockes) if not en_cours else (stockes, 0)
        marques = self.base.marques(agent.id, fil.id)
        avant = self.tokens(agent.id, fil.id) or sum(map(len, stockes)) // 3
        apres = avant - retire // 3              # ~3 caractères par token en français
        if retire and apres <= self.cfg.seuil_tokens * ALLEGER_SUFFIT:
            epoque = self.base.nouvelle_epoque(agent.id, fil.id, allege, "allègement", marques)
            self.base.ecrire_etat(f"tokens:{self.cle(agent.id, fil.id)}", apres)
            self.depot.enregistrer(f"{agent.id} ({fil.id}) : allègement des vieux résultats d'outils (époque {epoque})")
            return {"fait": True, "allege": True, "epoque": epoque, "caracteres_retires": retire,
                    "tokens_avant": avant, "tokens_apres": apres}
        consigne = {"role": "user", "content": 
                    (consigne_en_plein_travail(Reglages(self.cfg.donnees).langue()) if en_cours else consigne_compactage(350, Reglages(self.cfg.donnees).langue()))}
        ctx = ContexteTour(agent=agent, tour=None, fil=fil, portees=self.fils.portees(fil, agent.id))
        resume = None
        for _ in range(2):
            # Le contexte est déjà en cache : seule la consigne est lue. Le format est imposé
            # par le schéma de l'outil ecrire_compactage.
            rep = self._discuter(agent, fil, None, msgs + [consigne], None, annulation,
                                 max_tokens=2000 if en_cours else 1200)
            self.base.mesurer(agent.id, fil.id, "compactage", rep.timings, rep.duree)
            for a in rep.tool_calls:
                if a["function"]["name"] == "ecrire_compactage":
                    self.outils.executer("ecrire_compactage", a["function"]["arguments"], ctx)
            resume = ctx.compactage.get("resume")
            if not resume and len((rep.message.get("content") or "").strip()) > 80:
                resume = rep.message["content"].strip()
            if resume:
                break
        if not resume:
            return {"fait": False, "raison": "le modèle n'a pas rendu de résumé"}
        fr = self.fils.fil_rouge(fil)
        debut = debut_epoque(fr, resume, self.cadre(agent, fil))
        # Vérification : rien d'important du fil rouge ne doit manquer au nouveau début.
        manquants = [x["texte"] for x in fr.decisions_actives() + fr.questions_ouvertes() if x["texte"] not in debut]
        if manquants:
            return {"fait": False, "raison": f"éléments du fil rouge absents : {manquants}"}
        # Le résumé d'un contexte qui contenait du contenu externe brut est marqué. S'il n'y en avait plus (c'était déjà
        # un résumé), il ne l'est que s'il le recopie encore : la marque s'en va avec le contenu.
        marque = DERIVE if BRUT in marques or self.outils.marques.reprend(fil.id, debut) else 0
        garder = self._fin_a_garder(stockes)
        marques_gardees = marques[len(marques) - len(garder):]
        if en_cours:
            i = next((i for i in range(len(stockes) - 1, -1, -1) if json.loads(stockes[i])["role"] == "user"
                      and "<contexte_du_tour>" in (json.loads(stockes[i]).get("content") or "")), None)
            appels = self._derniers_appels(stockes)
            marques_gardees = ([marques[i]] if i is not None else []) + marques[len(marques) - len(appels):] + [0]
            garder = ([stockes[i]] if i is not None else []) + appels + [ecrire({"role": "user", "content": (
                "[Guilde] Ta conversation était pleine : tes notes sont dans <resume>, plus haut. Ton travail n'est pas fini : "
                "reprends à l'étape suivante, sans refaire ce qui est fait, jusqu'au bout de la demande.")})]
        epoque = self.base.nouvelle_epoque(agent.id, fil.id, [ecrire({"role": "user", "content": debut})] + garder, raison,
                                           [marque] + marques_gardees)
        self.outils.marques.nettoyer(fil.id)
        self.base.journaliser(fil.id, f"agent:{agent.id}", resume, type_="resume", meta={"externe": True} if marque else None)
        self.base.ecrire_etat(f"tokens:{self.cle(agent.id, fil.id)}", None)
        self.depot.enregistrer(f"{agent.id} ({fil.id}) : compactage (époque {epoque})")
        return {"fait": True, "epoque": epoque, "messages_gardes": len(garder), "resume": resume}

    def retirer_externe(self, fil_id: str) -> dict:
        """À la demande de l'utilisateur : sort d'une conversation ce qui est venu de l'extérieur et ce que les agents en
        ont écrit. Ses propres messages restent, et les échanges sans rapport aussi ; les commandes repassent sans
        carte. Le fil rouge n'est pas touché : s'il recopie ce contenu, la marque reste et on le dit."""
        fil = self.fils.obtenir(fil_id)
        agents = [a for a in self.base.agents_du_contexte(fil.id) if self.base.contexte_externe(a, fil.id)]
        for a in agents:
            if self.base.un("SELECT 1 FROM tours WHERE agent=? AND fil=? AND etat='en_cours'", (a, fil.id)):
                return {"fait": False, "raison": f"{self.equipe.nom('agent:' + a)} travaille ici : attends qu'il ait fini, "
                                                 "ou arrête-le"}
        reste = False
        for a in agents:
            agent = self.agent(a)
            stockes, marques = self.base.messages(a, fil.id), self.base.marques(a, fil.id)
            debut = debut_epoque(self.fils.fil_rouge(fil), None, self.cadre(agent, fil)) if marques[0] else None
            marque = DERIVE if debut and self.outils.marques.reprend(fil.id, debut) else 0
            reste = reste or bool(marque)
            garder = [ecrire({"role": "user", "content": debut}) if debut else stockes[0]]
            echanges: list[list[int]] = []                       # un échange : un message reçu et tout ce qui le suit
            for i in range(1, len(stockes)):
                m = json.loads(stockes[i])
                if not echanges or (m["role"] == "user" and "<contexte_du_tour>" in (m.get("content") or "")):
                    echanges.append([])
                echanges[-1].append(i)
            for e in echanges:
                if not any(marques[i] for i in e):
                    garder += [stockes[i] for i in e]
                elif not marques[e[0]] and json.loads(stockes[e[0]])["role"] == "user":
                    garder += [stockes[e[0]], ecrire({"role": "assistant", "content": "(Réponse retirée avec le contenu externe.)"})]
            self.base.nouvelle_epoque(a, fil.id, garder, "contenu externe retiré", [marque] + [0] * (len(garder) - 1))
            self.base.ecrire_etat(f"tokens:{self.cle(a, fil.id)}", None)
        self.outils.marques.nettoyer(fil.id)
        if self.reserve is not None:
            self.reserve.oublier(fil=fil.id)
        return {"fait": not reste, "agents": agents,
                **({"raison": "le fil rouge de cette conversation recopie encore ce contenu : corrige-le d'abord"} if reste else {})}

    # --- réchauffage ----------------------------------------------------------

    def socle_a_preparer(self, agent_id: str) -> bool:
        """Le modèle local n'a encore jamais lu le socle actuel de cet agent (reserve.py)."""
        agent, fil = self.agent(agent_id), self.fils.obtenir(f"prive:{agent_id}")
        if self.par_claude(fil.id) or (self.claude is not None and self.claude.modele(fil.id) != "local"):
            return False                         # cet agent ne passe pas par le modèle local
        tete = [{"role": "system", "content": socle(agent, self.cfg.donnees, **self.outils.pour_le_socle(agent.id))}]
        return self.reserve.a_preparer(tete, self.outils.definitions_pour(agent.id, fil.id), self._reglage(agent, fil))

    def rechauffer(self, agent_id: str, fil_id: str, annulation: Annulation | None = None) -> dict:
        agent = self.agent(agent_id)
        fil = self.fils.obtenir(fil_id)
        msgs = self.requete(agent, fil)
        definitions, reglage = self.outils.definitions_pour(agent.id, fil.id), self._reglage(agent, fil)
        slot = self._placer(agent, fil, msgs, definitions, reglage, annulation)
        try:
            # Ce que la place contient déjà (socle ou conversation repris de la réserve) n'est pas relu.
            deja = self.reserve.deja_lu(slot, self.cle(agent.id, fil.id)) if self.reserve is not None else 0
            bilan = self.llm.rechauffer(msgs, definitions, reglage, self.cfg.tranche_rechauffage, annulation, slot=slot,
                                        **({"deja": deja} if deja else {}))
        finally:
            self._places_prises.discard(slot)
        self._lu(slot, agent, fil, msgs, definitions, reglage, bilan["jetons"])
        self.base.mesurer(agent.id, fil.id, "rechauffage",
                          {"prompt_n": bilan["lus"], "cache_n": bilan["repris"], "prompt_ms": bilan["ms"]},
                          bilan["ms"] / 1000)
        if self.tokens(agent.id, fil.id) is None:
            self.base.ecrire_etat(f"tokens:{self.cle(agent.id, fil.id)}", bilan["jetons"])
        return bilan
