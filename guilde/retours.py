"""Aides d'application au bon moment, et retour après impression : ce que l'utilisateur a constaté en vrai devient le savoir
de métier de l'agent qui a réglé.

Les aides sont DÉCLARÉES par chaque application (guilde/aides/<serveur>.yaml, ou « aides: » dans son entrée de
outils-mcp.yaml) : quelles règles, après ou avant quels outils, avec quels outils de l'application. Forge est le
premier cas (guilde/aides/forge.yaml) ; une application sans déclaration n'a aucune aide. Cinq règles :
- piece_modele : à la création du projet, ou avant d'exécuter son propre code, l'agent reçoit le code de la pièce
  modèle la plus proche de la demande (une fois par demande ; le code écrit de zéro est refusé une fois) ;
- savoir : au premier choix de bobine ou de réglage, ce que son savoir dit de la matière et les retours de l'utilisateur ;
- cotes : après une création, les cotes de la demande de l'utilisateur sont vérifiées tout de suite par l'application ;
- resultat : avant que l'agent dise « c'est fait », l'état relu dans l'application est comparé à la demande
  (Moteur._controler) ; s'il manque quelque chose, l'agent est relancé une fois ;
- retour_impression : quand un agent tranche une pièce, Guilde note les réglages qu'il a choisis pendant la
  conversation et prépare une petite carte « Comment s'est passée l'impression ? ». Elle apparaît quand Forge signale
  la fin de l'impression (dans « À décider » et dans l'onglet Agent de Forge), ou au bout de 24 h si l'impression a
  été lancée autrement. L'utilisateur répond en deux clics (réussie, avec défauts, ratée, pas imprimée) et une note s'il
  veut. La réponse entre dans le savoir de l'agent (réglages + résultat), il en est prévenu à son prochain tour, et il
  la retrouve en cherchant dans son savoir avant de régler une pièce semblable. Un nouveau tranchage du même projet
  remplace la carte encore sans réponse ; une carte sans réponse expire au bout de 30 jours. Une pièce CAO réussie
  peut être gardée comme pièce modèle (outil garder_modele de l'application), d'un clic sur la carte.
"""

import json
import re
from datetime import datetime, timedelta

from functools import lru_cache
from pathlib import Path

import yaml

from .fichiers import maintenant

AIDES = Path(__file__).parent / "aides"          # déclarations livrées avec Guilde, une par application
VERDICTS = {"reussie": "réussie", "defauts": "réussie avec des défauts", "ratee": "ratée", "pas_imprimee": "pas imprimée"}
DEFAUTS = {"warping": "coins décollés (warping)", "fils": "fils entre les parties", "couches": "couches qui se séparent",
           "adherence": "décollée du plateau", "surface": "surface abîmée", "cotes": "cotes fausses",
           "supports": "supports difficiles à retirer", "surplombs": "surplombs affaissés"}
EXPIRATION_JOURS = 30
DELAI_SANS_FORGE_H = 24
# « 100 × 60 × 40 mm », « 100x60x40 », « 100 * 60 * 40 » : trois cotes données d'un coup dans la demande.
TROIS_COTES = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:mm)?\s*[×xX*]\s*(\d+(?:[.,]\d+)?)\s*(?:mm)?\s*[×xX*]\s*(\d+(?:[.,]\d+)?)")
# « 80 mm de long », « 30 mm de large », « 20 mm de haut », « longueur 80 mm » : cotes rangées par axe
# (longueur sur X, largeur sur Y, hauteur sur Z ; X et Y peuvent s'échanger, la hauteur non).
NOMBRE = r"(\d+(?:[.,]\d+)?)\s*mm"
COTE_NOMMEE = re.compile(rf"{NOMBRE}\s+de\s+(long|large|haut)\b|\b(longueur|largeur|hauteur)\s*(?:de\s*|:\s*)?{NOMBRE}", re.I)
AXE_COTE = {"long": 0, "longueur": 0, "large": 1, "largeur": 1, "haut": 2, "hauteur": 2}
MATIERE = re.compile(r"\b(PLA|PETG|ABS|ASA|TPU|PCTG|PC|PA|PET)(?:[- ]?(?:CF|GF|HF|\+))?\b")


@lru_cache(maxsize=16)
def _declaration(chemin: str, date: float) -> dict:
    return yaml.safe_load(Path(chemin).read_text(encoding="utf-8")) or {}


def aides_declarees(serveur: str, entree: dict | None) -> dict:
    """Les règles d'aide d'une application : « aides: » de son entrée d'outils-mcp.yaml (règles, ou chemin d'un
    fichier), sinon guilde/aides/<serveur>.yaml, sinon aucune."""
    a = (entree or {}).get("aides")
    if isinstance(a, dict):
        return a
    f = Path(a).expanduser() if isinstance(a, str) else AIDES / f"{serveur}.yaml"
    if a is False or not re.fullmatch(r"[\w-]+", serveur) or not f.is_file():
        return {}
    return _declaration(str(f), f.stat().st_mtime)


class RetoursImpression:
    def __init__(self, base, souvenirs, mcp=None):
        self.base = base
        self.souvenirs = souvenirs
        self.mcp = mcp                                     # ServeursMCP : outils de l'application
        self._suivi: dict[tuple[str, str], dict] = {}     # (agent, fil) → {"projet", "reglages", "matiere", "faits"}

    def _s(self, agent: str, fil: str) -> dict:
        return self._suivi.setdefault((agent, fil), {"projet": None, "reglages": [], "matiere": None, "faits": set(),
                                                      "travail": []})

    def aides(self, serveur: str) -> dict:
        try:
            entree = (self.mcp.config() if self.mcp is not None else {}).get(serveur)
        except (OSError, yaml.YAMLError):
            entree = None
        return aides_declarees(serveur, entree)

    def _appli(self, serveur: str, agent: str, outil: str, arguments: dict) -> str | None:
        try:
            r = self.mcp.appeler(serveur, agent, outil, arguments)
        except Exception:                                  # application fermée ou ancienne : l'aide est simplement absente
            return None
        return None if r.get("erreur") else r.get("resultat")

    def _piece_modele(self, serveur: str, regle: dict, agent: str, demande: str) -> dict | None:
        catalogue = regle["catalogue"]
        liste = self._appli(serveur, agent, catalogue, {"demande": demande[:600]}) if self.mcp and demande else None
        m = re.search(regle["proche"], liste or "")
        code = self._appli(serveur, agent, catalogue, {"nom": m.group(1)}) if m else None
        if not code:
            return None
        return {"nom": m.group(1), "code": code,
                "conseil": f"Pièce modèle testée, proche de la demande : appelle {regle['utiliser']} avec ce nom et "
                           "seulement les valeurs à changer selon les cotes demandées (aucun code à écrire)."}

    def avant_outil(self, agent: str, fil: str, serveur: str, outil: str, demande: tuple[int, str] | None) -> dict | None:
        """Réponse à la place de l'outil (une fois par demande) : la pièce modèle avant d'exécuter un code écrit seul."""
        regle = self.aides(serveur).get("piece_modele")
        if not regle or outil not in (regle.get("avant") or []) or not demande:
            return None
        s = self._s(agent, fil)
        if {("utilise", demande[0]), ("bloque", demande[0])} & s["faits"]:
            return None
        s["faits"].add(("bloque", demande[0]))
        piece = self._piece_modele(serveur, regle, agent, demande[1])
        if piece is None:
            return None
        return {"erreur": False, "pas_execute": f"Pas exécuté : une pièce modèle testée existe ({piece['nom']}). Appelle "
                f"utiliser_outil avec serveur=\"{serveur}\", outil=\"{regle['utiliser']}\", arguments={{\"nom\": "
                f"\"{piece['nom']}\", \"valeurs\": {{NOM: valeur}}}}, en donnant seulement les valeurs à changer d'après "
                f"les cotes de l'utilisateur (liste ci-dessous). Si elle ne convient vraiment pas, relance {outil} : il sera exécuté.",
                "piece_modele_proche": piece}

    def apres_outil(self, agent: str, fil: str, serveur: str, outil: str, arguments: dict, resultat: dict,
                    demande: tuple[int, str] | None = None) -> dict:
        """Applique les règles déclarées par l'application après cet outil ; renvoie les aides à joindre au résultat."""
        aides = {}
        regles = self.aides(serveur)
        if regles.get("resultat") and demande:
            s = self._s(agent, fil)                        # seulement le travail de la demande en cours
            s["travail"] = [t for t in s["travail"] if t[0] == demande[0]] + [
                (demande[0], serveur, outil, arguments, not resultat.get("erreur"))]
        if not regles or resultat.get("erreur"):
            return aides
        s = self._s(agent, fil)
        texte = resultat.get("resultat") or ""
        modele, savoir, cotes, retour = (regles.get(k) or {} for k in ("piece_modele", "savoir", "cotes", "retour_impression"))
        if outil in (retour.get("projets") or []):
            s["projet"], s["reglages"] = str(arguments.get("projet") or arguments.get("nom") or "") or None, []
        if outil in (retour.get("reglages") or []) and arguments:
            s["reglages"].append(f"{outil} " + json.dumps({k: v for k, v in arguments.items() if k != "version"},
                                                          ensure_ascii=False))
        if outil in (savoir.get("apres") or []) and (m := MATIERE.search(texte + " " + json.dumps(arguments, ensure_ascii=False))):
            s["matiere"] = m.group(0)
        if outil in (modele.get("deja_utilise") or []) and demande:
            s["faits"].add(("utilise", demande[0]))
        if demande and outil in (modele.get("apres") or []) and not {("vu", demande[0]), ("utilise", demande[0])} & s["faits"]:
            s["faits"].add(("vu", demande[0]))
            if piece := self._piece_modele(serveur, modele, agent, demande[1]):
                aides["piece_modele_proche"] = piece
        nouvelle = bool(cotes) and cotes.get("signe", "Nouvelle version") in texte
        if nouvelle and outil in (cotes.get("apres") or []) and demande and (verif := self._cotes_de(agent, demande[1], serveur)):
            # Les cotes de la demande sont vérifiées tout de suite, sans dépendre de l'agent.
            aides["cotes_verifiees"] = verif
            aides["a_faire"] = ("Cotes vérifiées automatiquement d'après la demande de l'utilisateur (cotes_verifiees) : recopie "
                                "ce tableau ; s'il dit « À corriger » (cote fausse ou pièce mal orientée), corrige avant de "
                                "répondre. Ne remplace jamais les cotes demandées par celles obtenues.")
        elif nouvelle and outil in (cotes.get("apres") or []) + (cotes.get("rappel_apres") or []):
            aides["a_faire"] = (f"Avant de répondre : {cotes.get('verifier', 'verifier_cotes')} avec les cotes demandées "
                                "par l'utilisateur (dimensions [X, Y, Z], trous [{diametre, nombre}]) ; recopie son tableau "
                                "demandé / obtenu.")
        if demande and outil in (savoir.get("apres") or []) and ("savoir", demande[0]) not in s["faits"]:
            s["faits"].add(("savoir", demande[0]))
            requete = f"{s['matiere'] or ''} réglages impression retour {s['projet'] or ''} {demande[1][:200]}"
            trouves = self.souvenirs.chercher(requete, [f"agent:{agent}"], limite=5)
            # Les retours de l'utilisateur d'abord : c'est ce qu'il a constaté en vrai.
            trouves.sort(key=lambda x: x.source != "retour d'impression de l'utilisateur")
            if trouves:
                aides["ton_savoir"] = {"conseil": "Ce que tu sais déjà (retours de l'utilisateur en premier) : ajuste tes "
                                                  "réglages en conséquence et dis-le en une ligne.",
                                       "faits": [x.texte for x in trouves[:4]]}
        if outil in (retour.get("tranchages") or []) and retour.get("signe", "tranch") in texte:
            self._poser(serveur, retour, agent, fil, s, texte, arguments.get("version"))
        return aides

    def a_controler(self, agent: str, fil: str, demande: tuple[int, str] | None) -> dict | None:
        """Règle « resultat » : avant que l'agent dise « c'est fait », de quoi comparer son travail à la demande — la
        demande, les outils de l'application appelés pour elle et l'état relu dans l'application. Une fois par demande ;
        None s'il n'a pas travaillé dans une application qui le déclare (ou si elle est externe : son texte n'est pas sûr)."""
        s = self._s(agent, fil)
        travail = [t for t in s["travail"] if demande and t[0] == demande[0]]
        if not travail or ("controle", demande[0]) in s["faits"] or self.mcp is None or self.mcp.est_externe(travail[-1][1]):
            return None
        s["faits"].add(("controle", demande[0]))
        serveur = travail[-1][1]
        regle = self.aides(serveur).get("resultat") or {}
        modifs = set(regle.get("modifications") or [])
        etat = self._appli(serveur, agent, regle["etat"], {}) if regle.get("etat") else None
        return {"demande": demande[1], "serveur": serveur,
                "outils": [f"{o} {json.dumps(a, ensure_ascii=False)[:200]}" + ("" if ok else " (échec)")
                           for _, _, o, a, ok in travail],
                "modifie": any(ok and o in modifs for _, _, o, _, ok in travail), "etat": (etat or "")[:1500],
                "lexique": str(regle.get("lexique") or "")}

    def _cotes_de(self, agent: str, demande: str, serveur: str = "forge") -> str | None:
        """L'outil de vérification de l'application avec les cotes de la demande : « A × B × C » (sans ordre d'axes),
        ou longueur / largeur / hauteur nommées (hauteur sur Z ; longueur et largeur essayées dans les deux sens)."""
        regle = self.aides(serveur).get("cotes") or {}
        outil, conforme = regle.get("verifier", "verifier_cotes"), regle.get("conforme", "Conforme")
        if m := TROIS_COTES.search(demande):
            cotes = [float(x.replace(",", ".")) for x in m.groups()]
            return self._appli(serveur, agent, outil, {"dimensions": cotes, "ordre_libre": True})
        axes = [0.0, 0.0, 0.0]
        for m in COTE_NOMMEE.finditer(demande):
            valeur, mot = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
            axes[AXE_COTE[mot.lower()]] = float(valeur.replace(",", "."))
        if not any(axes):
            return None
        premier = self._appli(serveur, agent, outil, {"dimensions": axes})
        if premier and conforme not in premier and (axes[0] or axes[1]):
            autre = self._appli(serveur, agent, outil, {"dimensions": [axes[1], axes[0], axes[2]]})
            if autre and conforme in autre:
                return autre
        return premier

    def _poser(self, serveur: str, regle: dict, agent: str, fil: str, s: dict, texte: str,
               version: str | None = None) -> None:
        signe = regle.get("signe", "tranch")
        lignes = [l for l in texte.splitlines() if signe in l]
        piece = (lignes[0] if lignes else texte.splitlines()[0])[:400]
        reglages = "\n".join(s["reglages"][-8:]) or "réglages du préréglage (aucun changement demandé)"
        code = None
        if self.mcp is not None and regle.get("lire_code"):
            brut = self._appli(serveur, agent, regle["lire_code"], {"version": version} if version else {}) or ""
            m = re.search(r"```\w*\n(.*?)```", brut, re.S)
            code = m.group(1).strip() if m and "build123d" in brut.split("\n", 1)[0] else None
        self.base.x("UPDATE retours_impression SET statut='remplace' WHERE statut IN ('tranche','attente') AND agent=? "
                    "AND COALESCE(projet,'')=COALESCE(?,'')", (agent, s["projet"]))
        self.base.x("INSERT INTO retours_impression(agent, fil, projet, piece, reglages, cree_le, code, statut, matiere, "
                    "serveur) VALUES(?,?,?,?,?,?,?,'tranche',?,?)", (agent, fil, s["projet"], piece, reglages, maintenant(),
                                                                     code, s["matiere"], serveur))

    def imprime(self, projet: str, nom: str = "") -> list[dict]:
        """Forge a vu l'impression du projet se terminer : ses cartes apparaissent, et sont renvoyées à Forge."""
        cibles = {_slug(projet), _slug(nom)} - {""}
        lignes = [r for r in self.base.tous("SELECT * FROM retours_impression WHERE statut IN ('tranche','attente')")
                  if _slug(r["projet"] or "") in cibles]
        for r in lignes:
            self.base.x("UPDATE retours_impression SET statut='attente' WHERE id=?", (r["id"],))
        return [{**dict(r), "statut": "attente", "code": bool(r["code"])} for r in lignes]

    def en_attente(self) -> list[dict]:
        ici = datetime.fromisoformat(maintenant())
        self.base.x("UPDATE retours_impression SET statut='attente' WHERE statut='tranche' AND cree_le<?",
                    ((ici - timedelta(hours=DELAI_SANS_FORGE_H)).isoformat(),))
        self.base.x("UPDATE retours_impression SET statut='expire' WHERE statut='attente' AND cree_le<?",
                    ((ici - timedelta(days=EXPIRATION_JOURS)).isoformat(),))
        return [dict(r) for r in self.base.tous("SELECT * FROM retours_impression WHERE statut='attente' ORDER BY id DESC")]

    def journal(self, requete: str = "", reussies_seulement: bool = False, limite: int = 8) -> list[dict]:
        """Les impressions dont l'utilisateur a donné le résultat, les plus récentes d'abord ; les plus proches des mots
        demandés en premier (matière, type de pièce, défaut)."""
        mots = [_slug(m) for m in requete.split() if len(m) > 2]
        lignes = self.base.tous("SELECT * FROM retours_impression WHERE statut='repondu' AND verdict<>'pas_imprimee' "
                                + ("AND verdict='reussie' " if reussies_seulement else "") + "ORDER BY id DESC LIMIT 200")
        def score(r):
            texte = _slug(" ".join(str(r[k] or "") for k in ("projet", "piece", "reglages", "note", "defauts")))
            return sum(m in texte for m in mots)
        choisies = sorted(lignes, key=lambda r: -score(r)) if mots else lignes
        if mots:
            choisies = [r for r in choisies if score(r)] or choisies
        return [{"le": r["repondu_le"][:10], "agent": r["agent"], "projet": r["projet"], "piece": r["piece"],
                 "reglages": r["reglages"], "resultat": VERDICTS[r["verdict"]],
                 "defauts": [DEFAUTS[d] for d in json.loads(r["defauts"] or "[]") if d in DEFAUTS], "note": r["note"] or ""}
                for r in choisies[:limite]]

    def repondre(self, id_: int, verdict: str, defauts: list[str] | None = None, note: str = "",
                 garder_modele: bool = False, titre: str = "") -> dict:
        r = self.base.un("SELECT * FROM retours_impression WHERE id=?", (id_,))
        if r is None or r["statut"] != "attente":
            raise KeyError("retour introuvable ou déjà donné")
        if verdict not in VERDICTS:
            raise ValueError(f"verdict : {', '.join(VERDICTS)}")
        defauts = [d for d in (defauts or []) if d in DEFAUTS]
        note = (note or "").strip()[:500]
        self.base.x("UPDATE retours_impression SET statut='repondu', verdict=?, defauts=?, note=?, repondu_le=? WHERE id=?",
                    (verdict, json.dumps(defauts), note, maintenant(), id_))
        if verdict == "pas_imprimee":
            return {"ok": True, "savoir": None}
        jour = maintenant()[:10]
        texte = (f"Impression du {jour}{' (projet ' + r['projet'] + ')' if r['projet'] else ''} : {r['piece']} "
                 f"Réglages : {r['reglages'].replace(chr(10), ' ; ')}. Résultat constaté par l'utilisateur : {VERDICTS[verdict]}"
                 + (f" ; défauts : {', '.join(DEFAUTS[d] for d in defauts)}" if defauts else "")
                 + (f". Note de l'utilisateur : {note}" if note else "") + ".")
        s = self.souvenirs.ajouter(f"agent:{r['agent']}", "fait", texte, "retour d'impression de l'utilisateur",
                                   origine=f"retour-impression:{id_}")
        self.base.evenement(f"agent:{r['agent']}", "utilisateur",
                            f"Retour d'impression de l'utilisateur ({VERDICTS[verdict]}) rangé dans ton savoir de métier : {texte[:300]}")
        out = {"ok": True, "savoir": s.id}
        if garder_modele and verdict == "reussie" and r["code"]:
            out["modele"] = self._garder(r, titre)
        return out

    def _garder(self, r, titre: str) -> dict:
        titre = " ".join((titre or "").split())[:120] or next(
            (l.lstrip("# ").strip() for l in r["code"].splitlines() if l.startswith("#") and len(l) > 6),
            r["projet"] or "Pièce réussie")
        mots = ", ".join(dict.fromkeys(w for w in re.findall(r"[^\W\d_]{4,}", f"{titre} {r['projet'] or ''}".lower())))
        serveur = r["serveur"] or "forge"
        outil = (self.aides(serveur).get("retour_impression") or {}).get("garder_modele")
        if not outil:
            return {"erreur": f"{serveur.capitalize()} ne sait pas garder de pièce modèle."}
        try:
            res = self.mcp.appeler(serveur, r["agent"], outil, {"titre": titre, "mots": mots, "code": r["code"]})
        except Exception as e:
            appli = serveur.capitalize()
            return {"erreur": f"{appli} ne répond pas ({type(e).__name__}) : ouvre {appli} puis réessaie depuis la conversation."}
        if res.get("erreur"):
            return {"erreur": res.get("resultat") or "refusé par Forge"}
        return {"ok": True, "texte": res.get("resultat")}


def _slug(texte: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", texte.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")
