"""Mises à niveau des données, d'une version de Guilde à la suivante.

Chaque étape a un numéro et ne s'applique qu'une fois, dans l'ordre. Avant la première, tout est sauvegardé
(donnees/sauvegardes/) ; si une étape échoue, la base et les fichiers restent comme avant. Pour revenir à une version
précédente de Guilde : « guilde restaurer » avec la sauvegarde faite juste avant, puis l'ancienne version du programme.

Une étape doit pouvoir repasser sur des données déjà converties sans rien changer : après un retour arrière mal fait,
une base peut contenir les deux formes.

Ajouter une étape : une fonction (base, fichiers), une ligne dans ETAPES, VERSION + 1 dans base.py, et le schéma neuf
dans SCHEMA. tests/anciennes-versions/ garde une base de chaque version : elles doivent toutes s'ouvrir.
"""

import json
import re
from pathlib import Path
from urllib.parse import urlparse

import yaml

from .produit import PRODUIT
from .fichiers import ecrire_atomique, verrou


class MiseANiveauImpossible(RuntimeError):
    pass


class Fichiers:
    """Écritures d'une étape hors de la base, remises en place si elle échoue."""

    def __init__(self, donnees: Path):
        self.donnees = donnees
        self._avant: list[tuple[Path, bytes | None]] = []
        self.reunies: dict[str, int] = {}       # lignes en double réunies exprès, par table

    def ecrire(self, chemin: Path, texte: str) -> None:
        avant = chemin.read_bytes() if chemin.exists() else None
        if avant != texte.encode():
            self._avant.append((chemin, avant))
            ecrire_atomique(chemin, texte)

    def defaire(self) -> None:
        for chemin, avant in reversed(self._avant):
            if avant is None:
                chemin.unlink(missing_ok=True)
            else:
                chemin.write_bytes(avant)


def _ajouter(base, table: str, *colonnes: str) -> None:
    presentes = {c["name"] for c in base.cx.execute(f"PRAGMA table_info({table})")}
    for c in colonnes:
        if c.split()[0] not in presentes:
            base.cx.execute(f"ALTER TABLE {table} ADD COLUMN {c}")


def _marques(base, fichiers: Fichiers) -> None:
    """3 : contenu externe marqué message par message (marques.py) ; les conversations en cours reçoivent leurs marques."""
    from .marques import BALISE, BRUT, DERIVE, Marques
    cx = base.cx
    _ajouter(base, "retours_impression", "code TEXT", "matiere TEXT", "serveur TEXT")
    deja = "externe" in {c["name"] for c in cx.execute("PRAGMA table_info(contexte)")}
    for table in ("contexte", "taches", "evenements", "validations", "routines_execs"):
        _ajouter(base, table, "externe INTEGER NOT NULL DEFAULT 0")
    if deja:
        return
    cx.execute("UPDATE contexte SET externe=? WHERE instr(message, ?) > 0", (BRUT, BALISE))
    cx.execute("UPDATE contexte SET externe=? WHERE externe=0 AND tour IN (SELECT id FROM tours WHERE externe=1)", (DERIVE,))
    # Un résumé écrit d'après un contexte qui contenait du contenu externe.
    cx.execute(
        "UPDATE contexte SET externe=? WHERE externe=0 AND instr(message, '<resume>') > 0 AND EXISTS ("
        "SELECT 1 FROM contexte a WHERE a.agent=contexte.agent AND a.fil=contexte.fil AND a.epoque=contexte.epoque-1 "
        "AND a.externe>0)", (DERIVE,))
    cx.execute("UPDATE taches SET externe=1 WHERE EXISTS (SELECT 1 FROM contexte c WHERE c.fil='tache:'||taches.id "
               "AND c.externe>0)")
    cx.execute("UPDATE journal SET meta=json_set(meta, '$.externe', json('true')) WHERE ref IN "
               "(SELECT 'tour:'||id FROM tours WHERE externe=1)")
    marques = Marques(base)
    for r in cx.execute("SELECT agent, fil, message FROM contexte c WHERE externe=? AND epoque>=(SELECT MAX(epoque) "
                        "FROM epoques e WHERE e.agent=c.agent AND e.fil=c.fil) - 1 ORDER BY id", (BRUT,)).fetchall():
        marques.noter(r["agent"], r["fil"], str(json.loads(r["message"]).get("content") or ""))


def _autonomie(base, fichiers: Fichiers) -> None:
    """4 : l'autonomie devient un réglage, « prudent » au départ. Qui avait déjà des agents les garde aussi libres
    qu'avant ; pareil pour ses applications de ce PC, dont les réponses ne marquaient pas la conversation."""
    from .reglages import Reglages, rendu
    from .permissions import avec_entete
    donnees = fichiers.donnees
    d = Reglages(donnees).lire()
    if any((donnees / "agents").glob("*/fiche.md")) and "autonomie" not in d:
        fichiers.ecrire(donnees / "reglages.yaml", rendu({**d, "autonomie": {"defaut": "autonome"}}))
    f = donnees / "outils-mcp.yaml"
    if f.exists():
        texte = f.read_text(encoding="utf-8")
        serveurs = yaml.safe_load(texte) or {}
        nouveaux = [c for c in serveurs.values() if isinstance(c, dict) and "externe" not in c and (
            not c.get("url") or urlparse(str(c["url"])).hostname in ("127.0.0.1", "localhost", "::1"))]
        for c in nouveaux:
            c["externe"] = False
        if nouveaux:
            fichiers.ecrire(f, avec_entete(texte, serveurs))


ANCIEN_AUTEUR = "ancien"       # jusqu'à la version 4, l'identifiant de l'utilisateur était un autre mot


def _auteur(base, fichiers: Fichiers) -> None:
    """5 : l'utilisateur s'appelle « utilisateur » dans les données ; son nom devient un réglage. Les textes déjà écrits
    ne changent pas : ce sont ses conversations."""
    from .reglages import Reglages, rendu
    ancien, neuf = ANCIEN_AUTEUR, "utilisateur"
    presentes = {r[0] for r in base.cx.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table, colonne in (("journal", "auteur"), ("evenements", "auteur"), ("taches", "responsable"), ("taches", "demandeur"),
                           ("taches_historique", "qui"), ("audit", "agent")):
        if table in presentes:
            base.cx.execute(f"UPDATE {table} SET {colonne}=? WHERE {colonne}=?", (neuf, ancien))
    # Dernier message lu : si les deux formes existent, le plus avancé gagne.
    doubles = base.cx.execute("SELECT COUNT(*) FROM lectures a JOIN lectures b ON a.fil=b.fil WHERE a.agent=? AND b.agent=?",
                              (ancien, neuf)).fetchone()[0]
    base.cx.execute("INSERT INTO lectures(agent, fil, dernier) SELECT ?, fil, dernier FROM lectures WHERE agent=? "
                    "ON CONFLICT(agent, fil) DO UPDATE SET dernier=max(dernier, excluded.dernier)", (neuf, ancien))
    base.cx.execute("DELETE FROM lectures WHERE agent=?", (ancien,))
    fichiers.reunies["lectures"] = doubles
    donnees = fichiers.donnees
    for f in _fichiers(donnees, "*.jsonl"):
        lignes = f.read_text(encoding="utf-8").splitlines()
        neuves = [_source(l, ancien, neuf) for l in lignes]
        if neuves != lignes:
            fichiers.ecrire(f, "\n".join(neuves) + "\n")
    for f in _fichiers(donnees, "espace.yaml"):
        fichiers.ecrire(f, re.sub(rf"(?m)^(\s*(?:- )?verifie_par:\s*)['\"]?{ancien}['\"]?[ \t]*$", rf"\g<1>{neuf}",
                                  f.read_text(encoding="utf-8")))
    for f in _fichiers(donnees, "carte.yaml"):          # outils retirés ou ajoutés à un agent, nommés
        fichiers.ecrire(f, f.read_text(encoding="utf-8").replace(f"prevenir_{ancien}", f"prevenir_{neuf}"))
    d = Reglages(donnees).lire()
    if any((donnees / "agents").glob("*/fiche.md")) and "utilisateur" not in d:
        # Les agents l'appelaient ainsi, en le disant dans leurs fiches ; ses pronoms, eux, ne se devinent pas.
        fichiers.ecrire(donnees / "reglages.yaml", rendu({"utilisateur": {"nom": ancien.capitalize(), "adresse": "tu",
                                                                         "pronoms": ""}, **d}))


def _ia(base, fichiers: Fichiers) -> None:
    """6 : le modèle de ce PC s'appelle « local », plus « qwen4 ». Qui avait déjà ses agents garde ce qu'il avait : Claude
    par abonnement proposé, aucun budget imposé, les services que son script fait tourner."""
    from .profils import QWEN4
    base.cx.execute("UPDATE etat SET valeur='\"local\"' WHERE cle LIKE 'fil:%:modele' AND valeur=?", (json.dumps(QWEN4.alias),))
    donnees = fichiers.donnees
    f = donnees / "claude.yaml"
    if f.exists():
        d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        neuf = {**d, "propose": d.get("propose", True), "par_defaut": "local" if d.get("par_defaut") in (None, "", QWEN4.alias)
                else d["par_defaut"]}
        if neuf != d:
            fichiers.ecrire(f, "# Claude dans les conversations (abonnement de l'utilisateur) : voir guilde/claude.py.\n"
                            + yaml.safe_dump(neuf, allow_unicode=True, sort_keys=False))
    f = donnees / "ia.yaml"
    d = (yaml.safe_load(f.read_text(encoding="utf-8")) or {}) if f.exists() else {}
    neuf = dict(d)
    if d.get("script_principal"):
        neuf.setdefault("services_principal", ["qwen4.service", "qwen4-grand.service"])     # jusqu'ici écrits dans le code
    if f.exists():
        neuf.setdefault("budget", {"jour": 0, "mois": 0})
    if neuf != d:
        fichiers.ecrire(f, "# IA locales et externes : voir guilde/ia.py.\n" + yaml.safe_dump(neuf, allow_unicode=True, sort_keys=False))


PAS_A_GUILDE = {".git", "copies", "sauvegardes", "partage", "pieces", "imports", "pages", "mcp-images", "claude-travail"}


def _fichiers(donnees: Path, motif: str) -> list[Path]:
    """Les fichiers de Guilde elle-même : ni les copies de dépôts, ni les sauvegardes, ni ce que l'utilisateur a déposé."""
    return [f for d in sorted(donnees.iterdir()) if d.is_dir() and not d.is_symlink() and d.name not in PAS_A_GUILDE
            for f in sorted(d.rglob(motif)) if f.is_file() and not f.is_symlink() and not PAS_A_GUILDE & set(f.relative_to(donnees).parts)]


def _source(ligne: str, ancien: str, neuf: str) -> str:
    if f'"{ancien}' not in ligne:
        return ligne
    try:
        x = json.loads(ligne)
    except ValueError:
        return ligne
    if not isinstance(x, dict) or str(x.get("source", "")).split("|")[0] != ancien:
        return ligne
    x["source"] = "|".join([neuf, *x["source"].split("|")[1:]])
    return json.dumps(x, ensure_ascii=False, sort_keys=True)


ETAPES = [(3, _marques), (4, _autonomie), (5, _auteur), (6, _ia)]


def _compter(cx) -> dict[str, int]:
    from .sauvegarde import tables
    return {t: cx.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables(cx)}


def appliquer(base, schema: str, cible: int) -> None:
    """Amène la base à la version cible, ou la laisse exactement comme elle était."""
    from .sauvegarde import Occupee, sauvegarder, verifier_arretee
    donnees = base.chemin.parent
    with verrou(donnees / ".mise-a-niveau.lock"):
        version = base.cx.execute("PRAGMA user_version").fetchone()[0]
        if version >= cible:
            return                                   # un autre programme vient de le faire
        try:
            verifier_arretee(donnees)
        except Occupee:
            raise MiseANiveauImpossible(f"{PRODUIT} tourne encore avec sa version précédente : arrête-la, puis relance. "
                                        "Tes données n'ont pas été touchées.") from None
        copie = sauvegarder(donnees, raison=f"avant-version-{cible}")
        fichiers = Fichiers(donnees)
        base.cx.executescript(schema)                # tables apparues depuis ; les colonnes : chaque étape
        avant = _compter(base.cx)
        try:
            with base.transaction():
                for numero, etape in ETAPES:
                    if version < numero <= cible:
                        etape(base, fichiers)
                apres = _compter(base.cx)
                if perdus := [t for t, n in avant.items() if apres.get(t, 0) + fichiers.reunies.get(t, 0) < n]:
                    raise RuntimeError(f"des lignes auraient disparu : {', '.join(perdus)}")
                base.cx.execute(f"PRAGMA user_version={cible}")
        except Exception as e:
            fichiers.defaire()
            raise MiseANiveauImpossible(f"mise à niveau des données impossible ({e}). Rien n'a été changé ; "
                                        f"sauvegarde : {copie}") from e
    print(f"{PRODUIT} : données mises à niveau (version {cible}). Sauvegarde d'avant : {copie}", flush=True)
