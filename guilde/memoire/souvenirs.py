"""Mémoire long terme : souvenirs datés, sourcés, jamais effacés quand ils changent.

Vérité = fichiers .jsonl (une ligne par souvenir) dans le dépôt git des données.
SQLite n'en garde qu'un index de recherche, reconstructible à tout moment.
Un fait contredit reçoit « perime_le » et « remplace_par » au lieu d'être effacé.

Rétention : chaque souvenir compte ses utilisations (proposé à un agent au début d'un tour, trouvé par
chercher_souvenirs). La consolidation de nuit verse ces comptes dans les fichiers et range à part (« range_le »)
ceux qui ne servent pas depuis longtemps : toujours cherchables, plus proposés d'office. Les plus utilisés remontent
dans le classement ; un souvenir rangé qui resert est repris.
"""

import json
import math
import re
import secrets
from array import array
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

from ..base import Base
from ..fichiers import ecrire_atomique, maintenant, verrou

TYPES = ("fait", "preference", "decision", "lecon")
RANGER_APRES_JOURS = 60      # jamais utilisé depuis sa création il y a plus de 60 jours : rangé à part
OUBLIE_DEPUIS_JOURS = 120    # ou plus utilisé depuis 120 jours

MOTS_VIDES = set("""
au aux avec ce ces cet cette dans de des du elle en et eux il ils je la le les leur lui ma mais me
mes moi mon ne nos notre nous on ou par pas pour qu que qui sa se ses son sur ta te tes toi ton tu
un une vos votre vous est sont suis être avoir ai as a avez ont fait faire plus moins tres très
bien aussi comme quoi quel quelle quels quelles donc alors tout tous toute toutes rien sans sous
peu cela ça ici là y oui non dit dis tu t est-ce estce
depuis chez quand comment pourquoi combien où entre vers selon encore déjà jamais toujours même mêmes autre autres
chaque quelque quelques peux peut veux veut dois doit merci bonjour bonsoir salut utilisateur
""".split())


@dataclass
class Souvenir:
    id: str
    portee: str          # moi | agent:<id> | salon:<id> | projet:<id>
    type: str            # fait | preference | decision | lecon
    texte: str
    source: str          # utilisateur | agent:<id> | agent:<id>|externe | consolidation
    cree_le: str
    valide_depuis: str
    perime_le: str | None = None
    remplace_par: str | None = None
    raison_peremption: str | None = None
    origine: str | None = None   # tool_call_id qui l'a créé (rend la création rejouable sans doublon)
    utilisations: int = 0        # versées à chaque consolidation (les plus récentes sont dans la table usages)
    utilise_le: str | None = None
    range_le: str | None = None  # rangé à part : cherchable, plus proposé d'office

    @property
    def perime(self) -> bool:
        return self.perime_le is not None

    @property
    def externe(self) -> bool:
        """Noté d'après un contenu venu de l'extérieur (mail, page) et pas confirmé par l'utilisateur."""
        return "externe" in self.source.split("|")

    def ligne(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True)


def requete_fts(texte: str) -> str | None:
    """Transforme une phrase libre en requête FTS5 (mots significatifs, reliés par OU)."""
    mots = [m for m in re.findall(r"[\wÀ-ÿ'-]+", texte.lower()) if len(m) >= 3]
    mots = [m.strip("'-") for m in mots if m.strip("'-") not in MOTS_VIDES]
    vus = list(dict.fromkeys(m for m in mots if m))
    if not vus:
        return None
    return " OR ".join(_terme(m.replace('"', "")) for m in vus[:16])


def _terme(mot: str) -> str:
    """Un mot de la recherche ; au pluriel ou au singulier, c'est le même (« tableau » trouve « tableaux »)."""
    if len(mot) < 5 or not mot.isalpha():
        return f'"{mot}"'
    return f'"{mot.rstrip("sx") if len(mot.rstrip("sx")) >= 4 else mot}"*'


class Souvenirs:
    sens = None     # modèles annexes (recherche par le sens), branché par l'application

    def __init__(self, donnees: Path, base: Base):
        self.donnees = donnees
        self.base = base
        self._memo: dict[str, tuple[str, list[float]]] = {}      # vecteurs des souvenirs
        self._memo_modele: str | None = None
        self._verrou = donnees / ".ecriture.lock"

    def fichier(self, portee: str) -> Path:
        if portee == "moi":
            return self.donnees / "moi" / "souvenirs.jsonl"
        genre, _, nom = portee.partition(":")
        dossiers = {"agent": "agents", "salon": "salons", "projet": "projets"}
        if genre not in dossiers or not re.fullmatch(r"[a-z0-9_-]+", nom):
            raise ValueError(f"portée invalide : {portee}")
        return self.donnees / dossiers[genre] / nom / "souvenirs.jsonl"

    def lire(self, portee: str) -> list[Souvenir]:
        f = self.fichier(portee)
        if not f.exists():
            return []
        return [Souvenir(**json.loads(l)) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]

    def _ecrire(self, portee: str, liste: list[Souvenir]) -> None:
        ecrire_atomique(self.fichier(portee), "".join(s.ligne() + "\n" for s in liste))
        self.base.x("DELETE FROM souvenirs_fts WHERE portee=?", (portee,))
        for s in liste:
            self.base.x("INSERT INTO souvenirs_fts(id, portee, perime, texte) VALUES(?,?,?,?)",
                        (s.id, s.portee, 1 if s.perime else 0, s.texte))

    def actifs(self) -> int:
        """Nombre de souvenirs actifs (non périmés), toutes portées confondues. Un souvenir rangé à part reste actif."""
        return sum(1 for portee in self.portees_existantes() for s in self.lire(portee) if not s.perime)

    def _signaler(self, action: str, s: Souvenir, auteur: str | None = None) -> None:
        """Signal « memoire » pour le flux /api/evenements, quelle que soit l'origine de l'écriture (outil d'agent,
        utilisateur, consolidation, import, savoir de départ). auteur : qui a écrit, sinon la source du souvenir."""
        self.base.signaler("memoire", action=action, id=s.id, portee=s.portee,
                           auteur=auteur or s.source.split("|")[0], total_actifs=self.actifs())

    def portees_existantes(self) -> list[str]:
        p = ["moi"] if (self.donnees / "moi" / "souvenirs.jsonl").exists() else []
        for genre, dossier in (("agent", "agents"), ("salon", "salons"), ("projet", "projets")):
            for f in sorted((self.donnees / dossier).glob("*/souvenirs.jsonl")):
                p.append(f"{genre}:{f.parent.name}")
        return p

    def reindexer(self) -> None:
        self.base.x("DELETE FROM souvenirs_fts")
        for portee in self.portees_existantes():
            for s in self.lire(portee):
                self.base.x("INSERT INTO souvenirs_fts(id, portee, perime, texte) VALUES(?,?,?,?)",
                            (s.id, s.portee, 1 if s.perime else 0, s.texte))

    # --- lecture ------------------------------------------------------------

    def trouver(self, id_: str) -> Souvenir | None:
        r = self.base.un("SELECT portee FROM souvenirs_fts WHERE id=?", (id_,))
        if not r:
            return None
        return next((s for s in self.lire(r["portee"]) if s.id == id_), None)

    def visibles(self, portees: list[str], inclure_perimes: bool = False) -> list[Souvenir]:
        out = []
        for p in portees:
            out += [s for s in self.lire(p) if inclure_perimes or not s.perime]
        return out

    # --- utilisations et rétention ---------------------------------------------

    def compter(self, ids: list[str]) -> None:
        """Ces souvenirs viennent de servir (proposés à un agent, ou trouvés par lui)."""
        t = maintenant()
        for i in dict.fromkeys(ids):
            self.base.x("INSERT INTO usages(id, n, dernier) VALUES(?,1,?) "
                        "ON CONFLICT(id) DO UPDATE SET n=n+1, dernier=excluded.dernier", (i, t))

    def _usages(self) -> dict[str, tuple[int, str]]:
        return {r["id"]: (r["n"], r["dernier"]) for r in self.base.tous("SELECT * FROM usages")}

    def utilisations(self, s: Souvenir, usages: dict | None = None) -> int:
        n, _ = (usages if usages is not None else self._usages()).get(s.id, (0, ""))
        return s.utilisations + n

    def retention(self) -> dict:
        """À la consolidation : verse les utilisations dans les fichiers, range à part ce qui ne sert plus, reprend ce
        qui resert. Le profil « Moi » n'est jamais rangé (il est dans le socle de tous les agents)."""
        usages = self._usages()
        ici = datetime.fromisoformat(maintenant())
        bilan = {"ranges": 0, "repris": 0}
        verses = []
        for portee in self.portees_existantes():
            with verrou(self._verrou):
                liste, change = self.lire(portee), False
                for s in liste:
                    if s.id in usages:
                        n, dernier = usages[s.id]
                        s.utilisations += n
                        s.utilise_le = max(s.utilise_le or "", dernier)
                        verses.append(s.id)
                        change = True
                    if s.perime or portee == "moi":
                        continue
                    if s.range_le and (s.utilise_le or "") >= s.range_le:
                        s.range_le = None
                        bilan["repris"] += 1
                        change = True
                    elif not s.range_le:
                        vieux = datetime.fromisoformat(s.cree_le) < ici - timedelta(days=RANGER_APRES_JOURS)
                        oublie = (not s.utilise_le
                                  or datetime.fromisoformat(s.utilise_le) < ici - timedelta(days=OUBLIE_DEPUIS_JOURS))
                        if vieux and oublie:
                            s.range_le = ici.isoformat(timespec="seconds")
                            bilan["ranges"] += 1
                            change = True
                if change:
                    self._ecrire(portee, liste)
        for i in verses:
            self.base.x("DELETE FROM usages WHERE id=?", (i,))
        return bilan

    def chercher(self, texte: str, portees: list[str], limite: int = 5,
                 inclure_perimes: bool = False, inclure_ranges: bool = True) -> list[Souvenir]:
        """Par mots-clés (toujours) et par le sens (si le modèle d'embeddings répond) ; les deux classements
        sont fusionnés (rang réciproque) : un souvenir trouvé des deux façons passe devant, et un souvenir souvent
        utilisé remonte. inclure_ranges=False : sans les souvenirs rangés à part (ce qui est proposé d'office)."""
        ids_mots = []
        q = requete_fts(texte)
        if q:
            marques = ",".join("?" * len(portees))
            cond = "" if inclure_perimes else "AND perime=0"
            ids_mots = [l["id"] for l in self.base.tous(
                f"SELECT id FROM souvenirs_fts WHERE souvenirs_fts MATCH ? AND portee IN ({marques}) {cond} "
                f"ORDER BY bm25(souvenirs_fts) LIMIT ?", (q, *portees, limite * 2))]
        ids_sens = self._par_le_sens(texte, portees, limite * 2, inclure_perimes) if self.sens else []
        score: dict[str, float] = {}
        for liste in (ids_mots, ids_sens):
            for rang, id_ in enumerate(liste):
                score[id_] = score.get(id_, 0.0) + 1.0 / (10 + rang)
        usages = self._usages()
        candidats = []
        for id_ in score:
            s = self.trouver(id_)
            if s is None or (s.range_le and not inclure_ranges):
                continue
            candidats.append((score[id_] + 0.02 * math.log2(1 + self.utilisations(s, usages)), s))
        return [s for _, s in sorted(candidats, key=lambda x: -x[0])[:limite]]

    # --- recherche par le sens (vecteurs gardés en base, recalculés si le texte change) ---

    def _par_le_sens(self, texte: str, portees: list[str], limite: int, inclure_perimes: bool) -> list[str]:
        annexes = self.sens
        if not annexes.en_ligne("embeddings"):
            annexes.demarrer_en_fond("embeddings")      # prêt pour la prochaine fois ; les mots-clés suffisent ici
            return []
        try:
            candidats = self.visibles(portees, inclure_perimes)
            vecteurs = self._vecteurs(candidats)
            (vq,) = annexes.embeddings([annexes.question(texte)])
        except (ValueError, OSError):
            return []
        vq = _unitaire(vq)
        notes = sorted(((math.sumprod(vq, v), s.id)
                        for s in candidats if (v := vecteurs.get(s.id))), reverse=True)
        return [i for note, i in notes[:limite] if note > 0.35]

    def _vecteurs(self, souvenirs: list) -> dict[str, list[float]]:
        """Le vecteur (de longueur 1) de chaque souvenir. Gardés en mémoire : relus de la base seulement s'ils changent."""
        modele = str((self.sens.config("embeddings") or {}).get("modele", ""))
        if self._memo_modele != modele:
            self._memo_modele, self._memo = modele, {}
        memo = self._memo
        a_lire = [s for s in souvenirs if s.id not in memo or memo[s.id][0] != s.texte]
        if a_lire:
            for r in self.base.tous("SELECT * FROM vecteurs WHERE modele=?", (modele,)):
                memo[r["id"]] = (r["texte"], _unitaire(_depuis_octets(r["v"])))
        manquants = [s for s in a_lire if s.id not in memo or memo[s.id][0] != s.texte]
        for i in range(0, len(manquants), 32):
            lot = manquants[i:i + 32]
            for s, v in zip(lot, self.sens.embeddings([s.texte for s in lot])):
                blob = array("f", v).tobytes()
                self.base.x("INSERT OR REPLACE INTO vecteurs(id, modele, texte, v) VALUES(?,?,?,?)", (s.id, modele, s.texte, blob))
                memo[s.id] = (s.texte, _unitaire(v))
        return {s.id: memo[s.id][1] for s in souvenirs if s.id in memo}

    # --- écriture (toujours sous verrou : plusieurs processus peuvent écrire) --

    def ajouter(self, portee: str, type_: str, texte: str, source: str,
                origine: str | None = None) -> Souvenir:
        if type_ not in TYPES:
            raise ValueError(f"type inconnu : {type_} (attendu : {', '.join(TYPES)})")
        texte = texte.strip()
        if not texte:
            raise ValueError("texte vide")
        with verrou(self._verrou):
            liste = self.lire(portee)
            if origine:
                deja = next((s for s in liste if s.origine == origine), None)
                if deja:
                    return deja
            t = maintenant()
            s = Souvenir(id="s" + secrets.token_hex(4), portee=portee, type=type_, texte=texte,
                         source=source, cree_le=t, valide_depuis=t, origine=origine)
            liste.append(s)
            self._ecrire(portee, liste)
        self._signaler("note", s)
        return s

    def _modifier(self, id_: str, fn, signal: str | None = None) -> Souvenir:
        """Rend le résultat de fn. Si signal est donné et que fn a changé le fichier, émet ce signal memoire."""
        with verrou(self._verrou):
            r = self.base.un("SELECT portee FROM souvenirs_fts WHERE id=?", (id_,))
            if not r:
                raise KeyError(f"souvenir introuvable : {id_}")
            liste = self.lire(r["portee"])
            s = next((x for x in liste if x.id == id_), None)
            if s is None:
                raise KeyError(f"souvenir introuvable : {id_}")
            avant = [x.ligne() for x in liste]
            resultat = fn(liste, s)
            change = [x.ligne() for x in liste] != avant
            self._ecrire(r["portee"], liste)
        if signal and change:
            # corrige : le signal porte le nouveau souvenir (le second du couple rendu)
            self._signaler(signal, resultat[1] if isinstance(resultat, tuple) else resultat)
        return resultat

    def perimer(self, id_: str, raison: str, remplace_par: str | None = None) -> Souvenir:
        def fn(liste, s):
            if not s.perime:
                s.perime_le = maintenant()
                s.raison_peremption = raison
                s.remplace_par = remplace_par
            return s
        return self._modifier(id_, fn, signal="perime")

    def corriger(self, id_: str, nouveau_texte: str, source: str,
                 origine: str | None = None) -> tuple[Souvenir, Souvenir]:
        """Le souvenir corrigé devient périmé et pointe vers sa nouvelle version (rien n'est effacé)."""
        nouveau_texte = nouveau_texte.strip()
        if not nouveau_texte:
            raise ValueError("texte vide")

        def fn(liste, s):
            if origine:
                deja = next((x for x in liste if x.origine == origine), None)
                if deja:
                    return s, deja
            t = maintenant()
            n = Souvenir(id="s" + secrets.token_hex(4), portee=s.portee, type=s.type, texte=nouveau_texte,
                         source=source, cree_le=t, valide_depuis=t, origine=origine)
            s.perime_le, s.raison_peremption, s.remplace_par = t, "corrigé", n.id
            liste.append(n)
            return s, n
        return self._modifier(id_, fn, signal="corrige")

    def importer_savoir_depart(self) -> int:
        """Savoir de départ d'un agent : donnees/agents/<id>/savoir.md, une ligne « - … » par fait de métier (écrit
        par l'utilisateur ou par le Forgeron). Chaque ligne entre une seule fois dans le savoir de l'agent : une ligne
        oubliée ensuite par l'utilisateur ne revient pas, une ligne ajoutée au fichier arrive au prochain démarrage."""
        import hashlib
        n = 0
        for f in sorted((self.donnees / "agents").glob("*/savoir.md")):
            agent = f.parent.name
            cle = f"savoir_depart:{agent}"
            vus = set(json.loads(self.base.lire_etat(cle, "[]") or "[]"))
            for ligne in f.read_text(encoding="utf-8").splitlines():
                texte = ligne.strip()[2:].strip() if ligne.strip().startswith("- ") else ""
                h = hashlib.sha256(texte.encode()).hexdigest()[:16]
                if not texte or h in vus:
                    continue
                self.ajouter(f"agent:{agent}", "fait", texte, "savoir de départ", origine=f"savoir-depart:{h}")
                vus.add(h)
                n += 1
            self.base.ecrire_etat(cle, json.dumps(sorted(vus)))
        return n

    def supprimer(self, id_: str) -> Souvenir:
        """« Oublie… » : retiré du fichier (l'historique git en garde la trace)."""
        def fn(liste, s):
            liste.remove(s)
            return s
        return self._modifier(id_, fn, signal="oublie")


def _depuis_octets(blob: bytes) -> array:
    a = array("f")
    a.frombytes(blob)
    return a


def _unitaire(v) -> list[float]:
    """Le même vecteur ramené à une longueur de 1 : comparer deux vecteurs est alors une simple multiplication."""
    v = [float(x) for x in v]
    n = math.sqrt(math.sumprod(v, v)) or 1.0
    return [x / n for x in v]
