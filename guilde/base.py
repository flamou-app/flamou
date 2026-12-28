"""Base SQLite de Guilde : fils de conversation, contexte des agents, file d'attente, tâches, audit.

Mode WAL + synchronous=FULL : une coupure de courant ne corrompt rien et
n'efface aucune écriture validée.
"""

import json
import sqlite3
import unicodedata
import threading
from contextlib import contextmanager
from pathlib import Path

from .produit import PRODUIT
from . import migrations
from .fichiers import maintenant

VERSION = 6          # + 1 à chaque étape ajoutée dans migrations.py

SCHEMA = """
-- Contexte de chaque agent dans chaque fil (zone B : ne fait que s'allonger, au caractère près).
-- externe : marque de contenu venu de l'extérieur, message par message (voir marques.py)
CREATE TABLE IF NOT EXISTS contexte(
    id INTEGER PRIMARY KEY, agent TEXT NOT NULL, fil TEXT NOT NULL, epoque INTEGER NOT NULL,
    message TEXT NOT NULL, tour INTEGER, cree_le TEXT NOT NULL, externe INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS contenus_externes(
    id INTEGER PRIMARY KEY, agent TEXT NOT NULL, fil TEXT NOT NULL, empreinte TEXT NOT NULL, texte TEXT NOT NULL,
    cree_le TEXT NOT NULL, UNIQUE(fil, empreinte));
CREATE TABLE IF NOT EXISTS fichiers_externes(chemin TEXT PRIMARY KEY, cree_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS contexte_cle ON contexte(agent, fil, epoque, id);
CREATE TABLE IF NOT EXISTS epoques(
    agent TEXT NOT NULL, fil TEXT NOT NULL, epoque INTEGER NOT NULL, raison TEXT, cree_le TEXT NOT NULL,
    PRIMARY KEY(agent, fil, epoque));

-- Fils : prive:<agent>, salon:<nom>, dm:<a>~<b>, tache:<n>
CREATE TABLE IF NOT EXISTS fils(
    id TEXT PRIMARY KEY, type TEXT NOT NULL, nom TEXT NOT NULL, membres TEXT NOT NULL DEFAULT '[]',
    animateur TEXT, projet TEXT, origine TEXT, etat TEXT NOT NULL DEFAULT 'actif', cree_le TEXT NOT NULL);

-- Messagerie : tout ce qui est dit, dans tous les fils (l'utilisateur peut tout relire)
CREATE TABLE IF NOT EXISTS journal(
    id INTEGER PRIMARY KEY, fil TEXT NOT NULL, auteur TEXT NOT NULL, type TEXT NOT NULL DEFAULT 'message',
    texte TEXT NOT NULL, meta TEXT NOT NULL DEFAULT '{}', ref TEXT UNIQUE, cree_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS journal_fil ON journal(fil, id);
CREATE VIRTUAL TABLE IF NOT EXISTS journal_fts USING fts5(
    texte, content='journal', content_rowid='id', tokenize="unicode61 remove_diacritics 2");
CREATE TRIGGER IF NOT EXISTS journal_ai AFTER INSERT ON journal BEGIN
    INSERT INTO journal_fts(rowid, texte) VALUES (new.id, new.texte); END;
CREATE TABLE IF NOT EXISTS lectures(agent TEXT, fil TEXT, dernier INTEGER NOT NULL, PRIMARY KEY(agent, fil));
-- Bibliothèque d'un agent : éléments mis en favori (synchronisés entre PC et téléphone)
CREATE TABLE IF NOT EXISTS bibliotheque_favoris(
    agent TEXT NOT NULL, element_id TEXT NOT NULL, cree_le TEXT NOT NULL, PRIMARY KEY(agent, element_id));

CREATE TABLE IF NOT EXISTS file(
    id INTEGER PRIMARY KEY, priorite INTEGER NOT NULL, type TEXT NOT NULL, agent TEXT, fil TEXT,
    charge TEXT NOT NULL DEFAULT '{}', etat TEXT NOT NULL DEFAULT 'attente',
    essais INTEGER NOT NULL DEFAULT 0, resultat TEXT, cree_le TEXT NOT NULL, maj_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS file_etat ON file(etat, priorite, id);

CREATE TABLE IF NOT EXISTS tours(
    id INTEGER PRIMARY KEY, agent TEXT NOT NULL, fil TEXT NOT NULL, etat TEXT NOT NULL,
    externe INTEGER NOT NULL DEFAULT 0, debut TEXT NOT NULL, fin TEXT);

CREATE TABLE IF NOT EXISTS effets(
    tool_call_id TEXT PRIMARY KEY, agent TEXT, outil TEXT, resultat TEXT, cree_le TEXT);

CREATE TABLE IF NOT EXISTS evenements(
    id INTEGER PRIMARY KEY, portee TEXT NOT NULL, auteur TEXT NOT NULL, texte TEXT NOT NULL,
    cree_le TEXT NOT NULL, externe INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS curseurs(cle TEXT PRIMARY KEY, evenement INTEGER NOT NULL);
-- Signaux pour l'interface en direct (délégation, tâche rendue, mémoire) : écrits par tout processus, lus par le serveur
CREATE TABLE IF NOT EXISTS signaux(
    id INTEGER PRIMARY KEY, type TEXT NOT NULL, donnees TEXT NOT NULL, cree_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vus(cle TEXT, epoque INTEGER, souvenir TEXT, PRIMARY KEY(cle, epoque, souvenir));

CREATE TABLE IF NOT EXISTS mesures(
    id INTEGER PRIMARY KEY, agent TEXT, fil TEXT, type TEXT, prompt_n INTEGER, cache_n INTEGER,
    prompt_ms REAL, predicted_n INTEGER, predicted_ms REAL, duree REAL, cree_le TEXT);

CREATE TABLE IF NOT EXISTS etat(cle TEXT PRIMARY KEY, valeur TEXT);
-- Utilisations des souvenirs depuis la dernière consolidation (versées ensuite dans les fichiers .jsonl)
CREATE TABLE IF NOT EXISTS usages(id TEXT PRIMARY KEY, n INTEGER NOT NULL, dernier TEXT NOT NULL);

CREATE VIRTUAL TABLE IF NOT EXISTS souvenirs_fts USING fts5(
    id UNINDEXED, portee UNINDEXED, perime UNINDEXED, texte,
    tokenize="unicode61 remove_diacritics 2");

-- Tableau des tâches : un seul responsable à la fois, un historique complet
CREATE TABLE IF NOT EXISTS taches(
    id INTEGER PRIMARY KEY, titre TEXT NOT NULL, demande TEXT NOT NULL, criteres TEXT NOT NULL DEFAULT '',
    statut TEXT NOT NULL, responsable TEXT NOT NULL, demandeur TEXT NOT NULL, fil_origine TEXT NOT NULL,
    importance TEXT NOT NULL DEFAULT 'normale', passations INTEGER NOT NULL DEFAULT 0,
    profondeur INTEGER NOT NULL DEFAULT 0, parent INTEGER, relue INTEGER NOT NULL DEFAULT 0,
    budget_tokens INTEGER NOT NULL, tokens INTEGER NOT NULL DEFAULT 0, echeance TEXT NOT NULL,
    raison_blocage TEXT, cree_le TEXT NOT NULL, maj_le TEXT NOT NULL, externe INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS taches_historique(
    id INTEGER PRIMARY KEY, tache INTEGER NOT NULL, qui TEXT NOT NULL, evenement TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '{}', cree_le TEXT NOT NULL);

-- Cartes de validation (actions sensibles) et règles « toujours autoriser »
CREATE TABLE IF NOT EXISTS validations(
    id INTEGER PRIMARY KEY, agent TEXT NOT NULL, fil TEXT NOT NULL, outil TEXT NOT NULL,
    arguments TEXT NOT NULL, resume TEXT NOT NULL, etat TEXT NOT NULL DEFAULT 'attente',
    resultat TEXT, cree_le TEXT NOT NULL, decide_le TEXT, externe INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS retours_impression(
    id INTEGER PRIMARY KEY, agent TEXT NOT NULL, fil TEXT, projet TEXT, piece TEXT NOT NULL, reglages TEXT NOT NULL,
    statut TEXT NOT NULL DEFAULT 'attente', verdict TEXT, defauts TEXT, note TEXT, cree_le TEXT NOT NULL, repondu_le TEXT,
    code TEXT, matiere TEXT, serveur TEXT);
CREATE TABLE IF NOT EXISTS regles(
    id INTEGER PRIMARY KEY, agent TEXT NOT NULL, outil TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
    cree_le TEXT NOT NULL);

-- Journal d'audit : toutes les actions des agents
CREATE TABLE IF NOT EXISTS audit(
    id INTEGER PRIMARY KEY, agent TEXT, fil TEXT, outil TEXT, arguments TEXT, resultat TEXT,
    validation INTEGER, cree_le TEXT NOT NULL);

-- Routines : historique des exécutions (rien / signale / lancee / echec)
CREATE TABLE IF NOT EXISTS routines_execs(
    id INTEGER PRIMARY KEY, nom TEXT NOT NULL, debut TEXT NOT NULL, fin TEXT NOT NULL,
    resultat TEXT NOT NULL, texte TEXT NOT NULL DEFAULT '', externe INTEGER NOT NULL DEFAULT 0);

-- Rappels de l'utilisateur, une ligne par fois : prevu, sonne, termine (guilde/rappels.py)
CREATE TABLE IF NOT EXISTS rappels(
    id INTEGER PRIMARY KEY, texte TEXT NOT NULL, murale TEXT, instant INTEGER NOT NULL, etat TEXT NOT NULL DEFAULT 'prevu',
    repetition TEXT NOT NULL DEFAULT '', serie INTEGER, agent TEXT NOT NULL DEFAULT '', par TEXT NOT NULL DEFAULT 'utilisateur',
    fil TEXT NOT NULL DEFAULT '', externe INTEGER NOT NULL DEFAULT 0, reports INTEGER NOT NULL DEFAULT 0,
    manque INTEGER NOT NULL DEFAULT 0, sonne_le TEXT, annonce_le TEXT, tache INTEGER, note TEXT NOT NULL DEFAULT '',
    cree_le TEXT NOT NULL, maj_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS rappels_etat ON rappels(etat, instant);

-- Recherche par le sens : vecteur de chaque souvenir (recalculable à tout moment)
CREATE TABLE IF NOT EXISTS vecteurs(id TEXT PRIMARY KEY, modele TEXT NOT NULL, texte TEXT NOT NULL, v BLOB NOT NULL);

CREATE TABLE IF NOT EXISTS agents_etat(agent TEXT PRIMARY KEY, etat TEXT NOT NULL);

-- Appareils autorisés (PC, téléphone) et codes d'appairage à usage unique
CREATE TABLE IF NOT EXISTS appareils(
    id INTEGER PRIMARY KEY, nom TEXT NOT NULL, jeton TEXT NOT NULL UNIQUE, cree_le TEXT NOT NULL,
    vu_le TEXT, revoque INTEGER NOT NULL DEFAULT 0);
-- Clés d'accès (empreinte) par appareil, défis en cours, déverrouillages
CREATE TABLE IF NOT EXISTS cles_acces(
    id INTEGER PRIMARY KEY, appareil INTEGER NOT NULL, identifiant TEXT NOT NULL UNIQUE,
    cle_publique BLOB NOT NULL, compteur INTEGER NOT NULL DEFAULT 0, hote TEXT NOT NULL, cree_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS defis(appareil INTEGER, type TEXT, defi BLOB NOT NULL, hote TEXT, expire REAL NOT NULL,
    PRIMARY KEY(appareil, type));
CREATE TABLE IF NOT EXISTS deverrouillages(appareil INTEGER PRIMARY KEY, jusqua REAL NOT NULL);
-- Abonnements aux notifications push (application fermée)
CREATE TABLE IF NOT EXISTS abonnements_push(
    endpoint TEXT PRIMARY KEY, appareil INTEGER NOT NULL, p256dh TEXT NOT NULL, auth TEXT NOT NULL, cree_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS appairages(
    code TEXT PRIMARY KEY, nom TEXT NOT NULL, expire TEXT NOT NULL, utilise INTEGER NOT NULL DEFAULT 0);
"""



def valider_emoji(emoji: str) -> str:
    """Vérifie qu'une réaction est bien un seul emoji courant (avec modificateurs usuels : cœur, peau, drapeau, ZWJ)."""
    if not isinstance(emoji, str):
        raise ValueError("emoji invalide")
    if any(ch in "\r\n\t" for ch in emoji):
        raise ValueError("emoji invalide : un seul emoji attendu")
    e = emoji.strip()
    if not e or len(e) > 16 or e.isascii() or any(ch.isspace() for ch in e):
        raise ValueError("emoji invalide : un seul emoji attendu")
    bases, drapeaux, apres_zwj = 0, 0, False
    for ch in e:
        cp = ord(ch)
        if cp == 0x200D:
            apres_zwj = True
            continue
        if cp in (0xFE0E, 0xFE0F, 0x20E3) or 0x1F3FB <= cp <= 0x1F3FF or 0xE0020 <= cp <= 0xE007F:
            continue
        cat = unicodedata.category(ch)
        if cat.startswith(("C", "L")):
            raise ValueError("emoji invalide : pas de texte ni de caractère de contrôle")
        if 0x1F1E6 <= cp <= 0x1F1FF:
            drapeaux += 1
            if drapeaux == 1 and not apres_zwj:
                bases += 1
            elif drapeaux > 2:
                raise ValueError("emoji invalide : un seul emoji attendu")
            apres_zwj = False
            continue
        if cat in ("So", "Sk") or ch in "0123456789#*":
            if not apres_zwj:
                bases += 1
            apres_zwj = False
            continue
        raise ValueError("emoji invalide : un seul emoji attendu")
    if bases != 1 or drapeaux == 1 or apres_zwj:
        raise ValueError("emoji invalide : un seul emoji attendu")
    return e


class Base:
    def __init__(self, chemin: Path):
        chemin.parent.mkdir(parents=True, exist_ok=True)
        self.chemin = chemin
        self._verrou = threading.RLock()
        self.cx = sqlite3.connect(chemin, check_same_thread=False, isolation_level=None)
        self.cx.row_factory = sqlite3.Row
        self.cx.execute("PRAGMA journal_mode=WAL")
        self.cx.execute("PRAGMA synchronous=FULL")
        self.cx.execute("PRAGMA busy_timeout=10000")
        version = self.cx.execute("PRAGMA user_version").fetchone()[0]
        if version > VERSION:
            self.cx.close()
            raise RuntimeError(f"ces données viennent d'une version plus récente de {PRODUIT} (données {version}, programme "
                               f"{VERSION}) : mets {PRODUIT} à jour, ou restaure une sauvegarde plus ancienne. {chemin}")
        tables = {r[0] for r in self.cx.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if tables and "fils" not in tables:
            self.cx.close()
            raise RuntimeError(f"base des tout premiers essais de {PRODUIT}, sans conversations à plusieurs : {chemin}")
        if tables and version < VERSION:
            try:
                migrations.appliquer(self, SCHEMA, VERSION)
            except BaseException:
                self.cx.close()
                raise
        self.cx.executescript(SCHEMA)
        if not tables:
            self.cx.execute(f"PRAGMA user_version={VERSION}")

    def fermer(self):
        with self._verrou:          # fermée pendant qu'un autre fil la lit, elle ferait tomber tout le programme
            self.cx.close()

    @contextmanager
    def transaction(self):
        """Tout ou rien : utile quand une coupure entre deux écritures laisserait un état bancal."""
        with self._verrou:
            self.cx.execute("BEGIN IMMEDIATE")
            try:
                yield
                self.cx.execute("COMMIT")
            except BaseException:
                self.cx.execute("ROLLBACK")
                raise

    def x(self, sql: str, params=()) -> sqlite3.Cursor:
        with self._verrou:
            return self.cx.execute(sql, params)

    # La lecture du résultat se fait sous le même verrou que la requête : la connexion est partagée
    # entre l'orchestrateur et le serveur web, et un autre fil ne doit pas s'intercaler.
    def un(self, sql: str, params=()):
        with self._verrou:
            return self.cx.execute(sql, params).fetchone()

    def tous(self, sql: str, params=()) -> list:
        with self._verrou:
            return self.cx.execute(sql, params).fetchall()

    # --- état clé/valeur ----------------------------------------------------

    def lire_etat(self, cle: str, defaut=None):
        r = self.un("SELECT valeur FROM etat WHERE cle=?", (cle,))
        return json.loads(r["valeur"]) if r else defaut

    def ecrire_etat(self, cle: str, valeur) -> None:
        self.x("INSERT INTO etat(cle, valeur) VALUES(?, ?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur",
               (cle, json.dumps(valeur, ensure_ascii=False)))

    # --- contexte (zone B) --------------------------------------------------

    def epoque(self, agent: str, fil: str) -> int:
        r = self.un("SELECT MAX(epoque) AS e FROM epoques WHERE agent=? AND fil=?", (agent, fil))
        return r["e"] if r and r["e"] is not None else 0

    def nouvelle_epoque(self, agent: str, fil: str, messages_json: list[str], raison: str,
                        marques: list[int] | None = None) -> int:
        """Remplace l'historique de l'agent dans ce fil (création, compactage), en une transaction. marques : celle de
        chaque message (contenu externe), dans le même ordre."""
        marques = marques or [0] * len(messages_json)
        if len(marques) != len(messages_json):
            raise ValueError("une marque par message")
        with self.transaction():
            e = self.epoque(agent, fil) + 1
            self.cx.execute("INSERT INTO epoques(agent, fil, epoque, raison, cree_le) VALUES(?,?,?,?,?)",
                            (agent, fil, e, raison, maintenant()))
            for m, marque in zip(messages_json, marques):
                self.cx.execute("INSERT INTO contexte(agent, fil, epoque, message, tour, cree_le, externe) VALUES(?,?,?,?,?,?,?)",
                                (agent, fil, e, m, None, maintenant(), marque))
        return e

    def ajouter_message(self, agent: str, fil: str, message_json: str, tour: int | None, externe: int = 0) -> None:
        self.x("INSERT INTO contexte(agent, fil, epoque, message, tour, cree_le, externe) VALUES(?,?,?,?,?,?,?)",
               (agent, fil, self.epoque(agent, fil), message_json, tour, maintenant(), externe))

    def messages(self, agent: str, fil: str) -> list[str]:
        """Les messages de l'époque courante, au caractère près."""
        return [r["message"] for r in self.tous(
            "SELECT message FROM contexte WHERE agent=? AND fil=? AND epoque=? ORDER BY id",
            (agent, fil, self.epoque(agent, fil)))]

    # --- contenu externe (marques.py) -----------------------------------------

    def marques(self, agent: str, fil: str) -> list[int]:
        """La marque de chaque message de messages(), dans le même ordre."""
        return [r["externe"] for r in self.tous(
            "SELECT externe FROM contexte WHERE agent=? AND fil=? AND epoque=? ORDER BY id",
            (agent, fil, self.epoque(agent, fil)))]

    def contexte_externe(self, agent: str, fil: str) -> bool:
        """Y a-t-il du contenu venu de l'extérieur dans ce que cet agent relit à chaque tour, dans ce fil ?"""
        return self.un("SELECT 1 FROM contexte WHERE agent=? AND fil=? AND epoque=? AND externe>0 LIMIT 1",
                       (agent, fil, self.epoque(agent, fil))) is not None

    def agents_du_contexte(self, fil: str) -> list[str]:
        return [r["agent"] for r in self.tous("SELECT DISTINCT agent FROM epoques WHERE fil=? ORDER BY agent", (fil,))]

    def fil_externe(self, fil: str) -> bool:
        return any(self.contexte_externe(a, fil) for a in self.agents_du_contexte(fil))

    def noter_externe(self, agent: str, fil: str, empreinte: str, texte: str) -> None:
        self.x("INSERT OR IGNORE INTO contenus_externes(agent, fil, empreinte, texte, cree_le) VALUES(?,?,?,?,?)",
               (agent, fil, empreinte, texte, maintenant()))

    def fichier_externe(self, chemin: str) -> bool:
        return self.un("SELECT 1 FROM fichiers_externes WHERE chemin=?", (chemin,)) is not None

    def marquer_fichier(self, chemin: str, externe: bool) -> None:
        if externe:
            self.x("INSERT OR REPLACE INTO fichiers_externes(chemin, cree_le) VALUES(?,?)", (chemin, maintenant()))
        else:
            self.x("DELETE FROM fichiers_externes WHERE chemin=?", (chemin,))

    def signaler(self, type_: str, **donnees) -> None:
        """Un signal pour le flux /api/evenements. Ne doit jamais faire échouer le travail : une erreur est ignorée."""
        try:
            self.x("INSERT INTO signaux(type, donnees, cree_le) VALUES(?,?,?)",
                   (type_, json.dumps(donnees, ensure_ascii=False), maintenant()))
        except Exception:      # noqa: BLE001 — l'affichage ne casse jamais le travail
            pass

    # --- journal (messagerie de tous les fils) --------------------------------

    def journaliser(self, fil: str, auteur: str, texte: str, type_: str = "message",
                    meta: dict | None = None, ref: str | None = None) -> int | None:
        """Ajoute un message ; renvoie son numéro, ou None s'il existait déjà (même ref)."""
        if not texte:
            return None
        try:
            return self.x("INSERT INTO journal(fil, auteur, type, texte, meta, ref, cree_le) VALUES(?,?,?,?,?,?,?)",
                          (fil, auteur, type_, texte, json.dumps(meta or {}, ensure_ascii=False), ref,
                           maintenant())).lastrowid
        except sqlite3.IntegrityError:
            return None

    def reagir_message(self, fil: str, message_id: int, par: str, emoji: str | None = None,
                       retirer: bool = False) -> list[dict]:
        """Pose, bascule, remplace ou retire la réaction de par sur un message du journal (max 1 par acteur)."""
        mid = int(message_id)
        effacer = retirer or emoji is None or not str(emoji).strip()
        em = None if effacer else valider_emoji(str(emoji))
        with self.transaction():
            r = self.un("SELECT id, meta FROM journal WHERE id=? AND fil=? AND type='message'", (mid, fil))
            if r is None:
                raise KeyError(f"message introuvable : {mid}")
            meta = json.loads(r["meta"] or "{}")
            reactions = [dict(x) for x in (meta.get("reactions") or []) if isinstance(x, dict)]
            existant = next((x for x in reactions if x.get("par") == par), None)
            autres = [x for x in reactions if x.get("par") != par]
            if effacer or (existant is not None and existant.get("emoji") == em):
                nouvelles = autres
            else:
                nouvelles = [*autres, {"emoji": em, "par": par, "le": maintenant()}]
            if nouvelles:
                meta["reactions"] = nouvelles
            else:
                meta.pop("reactions", None)
            self.x("UPDATE journal SET meta=? WHERE id=?", (json.dumps(meta, ensure_ascii=False), r["id"]))
        return nouvelles

    def chercher_journal(self, requete_fts: str, fils: list[str], limite: int = 5) -> list:
        marques = ",".join("?" * len(fils))
        return self.tous(
            "SELECT j.id, j.fil, j.auteur, j.type, j.cree_le, j.meta, snippet(journal_fts, 0, '«', '»', '…', 24) AS extrait "
            f"FROM journal_fts JOIN journal j ON j.id = journal_fts.rowid "
            f"WHERE journal_fts MATCH ? AND j.fil IN ({marques}) ORDER BY bm25(journal_fts) LIMIT ?",
            (requete_fts, *fils, limite))

    def lecture(self, agent: str, fil: str) -> int:
        r = self.un("SELECT dernier FROM lectures WHERE agent=? AND fil=?", (agent, fil))
        return r["dernier"] if r else 0

    def marquer_lu(self, agent: str, fil: str, dernier: int) -> None:
        self.x("INSERT INTO lectures(agent, fil, dernier) VALUES(?,?,?) "
               "ON CONFLICT(agent, fil) DO UPDATE SET dernier=MAX(dernier, excluded.dernier)", (agent, fil, dernier))

    def marquer_non_lu(self, agent: str, fil: str) -> bool:
        """Le dernier message reçu redevient non lu. Faux s'il n'y en a aucun."""
        r = self.un("SELECT MAX(id) AS m FROM journal WHERE fil=? AND type='message' AND auteur<>?", (fil, agent))
        if not r["m"]:
            return False
        self.x("INSERT INTO lectures(agent, fil, dernier) VALUES(?,?,?) "
               "ON CONFLICT(agent, fil) DO UPDATE SET dernier=MIN(dernier, excluded.dernier)", (agent, fil, r["m"] - 1))
        return True

    # --- événements (changements venus d'ailleurs, montrés en zone C) -------

    def evenement(self, portee: str, auteur: str, texte: str, externe: bool = False) -> None:
        self.x("INSERT INTO evenements(portee, auteur, texte, cree_le, externe) VALUES(?,?,?,?,?)",
               (portee, auteur, texte, maintenant(), int(externe)))

    def evenements_pour(self, cle: str, agent: str, portees: list[str]) -> tuple[list, int]:
        r = self.un("SELECT evenement FROM curseurs WHERE cle=?", (cle,))
        depuis = r["evenement"] if r else 0
        marques = ",".join("?" * len(portees))
        lignes = self.tous(
            f"SELECT * FROM evenements WHERE id>? AND portee IN ({marques}) AND auteur<>? ORDER BY id",
            (depuis, *portees, f"agent:{agent}"))
        dernier = self.un("SELECT MAX(id) AS m FROM evenements")["m"] or 0
        return lignes, dernier

    def avancer_curseur(self, cle: str, evenement: int) -> None:
        self.x("INSERT INTO curseurs(cle, evenement) VALUES(?,?) "
               "ON CONFLICT(cle) DO UPDATE SET evenement=excluded.evenement", (cle, evenement))

    # --- mesures (le journal des durées remplace tout benchmark) ------------

    def mesurer(self, agent: str, fil: str, type_: str, timings: dict, duree: float) -> None:
        self.x("INSERT INTO mesures(agent, fil, type, prompt_n, cache_n, prompt_ms, predicted_n, predicted_ms, duree, cree_le) "
               "VALUES(?,?,?,?,?,?,?,?,?,?)",
               (agent, fil, type_, timings.get("prompt_n"), timings.get("cache_n"), timings.get("prompt_ms"),
                timings.get("predicted_n"), timings.get("predicted_ms"), duree, maintenant()))

    # --- audit --------------------------------------------------------------

    def auditer(self, agent: str, fil: str, outil: str, arguments: str, resultat: str,
                validation: int | None = None) -> None:
        self.x("INSERT INTO audit(agent, fil, outil, arguments, resultat, validation, cree_le) VALUES(?,?,?,?,?,?,?)",
               (agent, fil, outil, arguments[:2000], resultat[:2000], validation, maintenant()))
