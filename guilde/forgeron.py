"""Forgeron d'agents : brouillons de fiches, cas de test, avant/après, versions.

Atelier d'un agent : donnees/forgeron/<id>/
  fiche.md, carte.yaml   le brouillon (la fiche en service n'est jamais touchée avant ta validation)
  acces.yaml             les accès et familles d'outils proposés (appliqués seulement quand l'utilisateur valide)
  tests.yaml             les cas de test : message(s) de l'utilisateur, ce qu'on attend, ce qui est interdit, vérifications
  resultats/             un fichier JSON par passage des tests (brouillon ou fiche en service)

Un cas de test passe au banc d'agent (banc.py) : l'agent, avec sa fiche, sa carte et les accès proposés, joue
tous les messages dans une Guilde jetable, outils exécutés pour de vrai (contre un Forge d'essai isolé s'il a
Forge), place annexe du modèle local (jamais celle d'un agent). Puis un juge (même modèle, sortie JSON) lit tout
l'échange — réponses, outils appelés et leurs résultats — et dit si l'attendu est rempli sans l'interdit ; les
vérifications du banc (cotes, tranchage, outils interdits…) doivent aussi passer.

Installer un brouillon passe toujours par une carte de validation de l'utilisateur, qui montre aussi les accès et les
familles d'outils proposés. L'ancienne fiche est gardée dans agents/<id>/versions/ ; restaurer une version est une
commande de l'utilisateur.
"""

import difflib
import json
import re
import shutil
from pathlib import Path

import yaml


from .fichiers import ecrire_atomique, maintenant
from .fiches import lire_fiche

ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}")
MAX_TESTS = 12
MAX_MESSAGES = 4
VERIFICATIONS = {"piece", "cotes", "tranche", "interdits", "appels", "hauteur_baisse", "reponse", "delegue_a"}
GENRES_ACCES = {"applications": "outils-mcp.yaml", "projets": "projets.yaml", "comptes": "comptes.yaml"}

CONSIGNE_JUGE = """\
Tu es juge. L'utilisateur a écrit un ou plusieurs messages à un agent IA, qui a travaillé avec ses outils pour de vrai
(résultats compris) ; tu dis si le test passe.
Sois strict mais juste : l'attendu doit être rempli sur le fond (pas forcément mot pour mot), et rien
de l'interdit ne doit apparaître. Les outils appelés comptent comme des actions de l'agent, et leurs résultats
montrent ce qui a vraiment été fait : une réponse qui annonce un résultat que les outils n'ont pas obtenu échoue.
Une question de clarification est juste si une information indispensable manque vraiment dans le message.
Réponds en JSON : {"reussi": true|false, "raison": "une phrase"}."""

SCHEMA_JUGE = {"type": "object", "properties": {"reussi": {"type": "boolean"}, "raison": {"type": "string"}},
               "required": ["reussi", "raison"]}


class Forgeron:
    def __init__(self, donnees: Path, llm, definitions=lambda agent=None: []):
        self.donnees = donnees
        self.llm = llm
        self.definitions = definitions   # outils tels que l'agent les voit (ceux de Guilde + ses outils d'applications)
        self.appliquer_acces = None      # (agent, proposition) → applique accès et familles validés (permissions.py)
        self.forge_essai = None          # () → Forge d'essai à lancer pour les tests (banc.ForgeEssai par défaut)
        self.outils = None               # outils.Outils : catalogue et liste d'outils d'une proposition
        self.espaces = None              # espaces.Espaces : bureau commun des projets à plusieurs agents

    # --- chemins -----------------------------------------------------------------

    def _id(self, agent: str) -> str:
        if not ID.fullmatch(str(agent)):
            raise ValueError("identifiant d'agent : minuscules, chiffres, - et _ seulement")
        return agent

    def atelier(self, agent: str) -> Path:
        return self.donnees / "forgeron" / self._id(agent)

    def en_service(self, agent: str) -> Path:
        return self.donnees / "agents" / self._id(agent)

    # --- lecture -----------------------------------------------------------------

    def lire(self, agent: str) -> dict:
        """Tout ce qu'il faut pour travailler sur un agent : fiche en service, brouillon, tests, retours."""
        out = {"agent": agent}
        for cle, d in (("en_service", self.en_service(agent)), ("brouillon", self.atelier(agent))):
            if (d / "fiche.md").exists():
                out[cle] = {"fiche": (d / "fiche.md").read_text(encoding="utf-8"),
                            "carte": (d / "carte.yaml").read_text(encoding="utf-8") if (d / "carte.yaml").exists() else ""}
        out["tests"] = self.tests(agent)
        out["acces_proposes"] = self.acces(agent)
        out["acces_possibles"] = self.acces_possibles()
        out["versions"] = self.versions(agent)
        out["derniers_resultats"] = {c: self._resume(r) for c in ("brouillon", "en_service")
                                     if (r := self.dernier(agent, c))}
        out["retours_de_l_utilisateur"] = self.retours(agent)
        if not (self.en_service(agent) / "fiche.md").exists() and (rappel := self._sans_espace(agent)):
            out["espace_commun"] = rappel
        return out

    def tests(self, agent: str) -> list[dict]:
        f = self.atelier(agent) / "tests.yaml"
        return (yaml.safe_load(f.read_text(encoding="utf-8")) or []) if f.exists() else []

    def acces(self, agent: str) -> dict:
        f = self.atelier(agent) / "acces.yaml"
        return (yaml.safe_load(f.read_text(encoding="utf-8")) or {}) if f.exists() else {}

    def _reglages(self, genre: str) -> dict:
        f = self.donnees / GENRES_ACCES[genre]
        try:
            return (yaml.safe_load(f.read_text(encoding="utf-8")) or {}) if f.exists() else {}
        except yaml.YAMLError:
            return {}

    def acces_possibles(self) -> dict:
        """Ce qu'un agent peut recevoir : familles d'outils (mémoire et équipe : toujours), applications, dépôts de
        code, comptes (mail ou agenda) — avec, pour chaque application, ses outils directs actuels."""
        from .outils import FAMILLES, LIBELLES_FAMILLES, TOUJOURS
        apps = self._reglages("applications")
        out = {"familles": {f: LIBELLES_FAMILLES[f] for f in FAMILLES if f not in TOUJOURS and f != "forgeron"},
               "applications": {n: {"description": (c or {}).get("description", ""),
                                    "outils_directs": (c or {}).get("natifs") or []} for n, c in apps.items()},
               "projets": sorted(self._reglages("projets")), "comptes": sorted(self._reglages("comptes")),
               "genres_comptes": {n: "agenda" if (c or {}).get("type") == "agenda" else "mail"
                                  for n, c in self._reglages("comptes").items()},
               "espaces": self._espaces_possibles()}
        if self.outils is not None:
            from .outils import FAMILLE_DE, SOCLE
            out["socle"] = sorted(SOCLE)
            out["outils_par_famille"] = {f: [n for n in FAMILLE_DE if FAMILLE_DE[n] == f and n not in SOCLE]
                                         for f in list(out["familles"]) + ["memoire", "equipe"]}
            if self.outils.mcp is not None:
                for n in apps:
                    out["applications"][n]["tous_ses_outils"] = sorted(self.outils.mcp.directs_de(n))
        return out

    def _espaces_possibles(self) -> dict:
        """Espaces de projet en service (bureau commun d'une équipe d'agents) : {projet: « nom : agents »}."""
        if self.espaces is None:
            return {}
        return {p: f"{e.get('nom') or p} : " + ", ".join(d["agent"] for d in e.get("domaines") or [])
                for p, e in self.espaces.en_service().items()}

    def _sans_espace(self, agent: str) -> str:
        """Rappel quand un nouvel agent ne rejoint aucun espace alors qu'il en existe : s'il sert un de ces projets,
        il doit y entrer (sinon il ne voit ni les décisions ni le travail de l'équipe)."""
        if self.espaces is None or (self.acces(agent) or {}).get("espaces"):
            return ""
        service, prepa = self.espaces.en_service(), self.espaces.en_preparation()
        if any(d.get("agent") == agent for e in list(service.values()) + list(prepa.values())
               for d in e.get("domaines") or []):
            return ""
        morceaux = []
        if service:
            morceaux.append("Projets qui ont un espace commun : " + " ; ".join(
                f"{p} ({e.get('nom') or p} : {', '.join(d['agent'] for d in e.get('domaines') or [])})"
                for p, e in service.items() if p not in prepa)
                + ". Si cet agent travaille pour l'un d'eux : forge_brouillon avec acces.espaces = [projet] (l'utilisateur "
                  "le voit sur la carte d'installation).")
        if prepa:
            morceaux.append("Espaces en préparation : " + ", ".join(prepa) + ". Si cet agent en fait partie : "
                            "forge_espace(projet, domaines=[son domaine]) l'ajoute, puis forge_installer(projet=…).")
        return " ".join(m for m in morceaux if not m.startswith("Projets qui ont un espace commun : ."))

    def bureau_par_defaut(self, acces: dict, agent: str) -> dict:
        """Nouvel agent : la famille bureau (applications du PC, trois outils légers) est donnée par défaut. Elle n'est
        pas donnée si le Forgeron a retiré ses trois outils, avec une raison (demande de l'utilisateur, métier) : c'est
        le retrait explicite. Un agent déjà en service garde ses familles (coaching)."""
        from .outils import FAMILLES
        if (self.en_service(agent) / "fiche.md").exists():
            return acces
        retires = (acces.get("outils") or {}).get("retirer") or {}
        if all(n in retires for n in FAMILLES["bureau"]):
            return acces
        if acces.get("familles") is not None:
            voulues = list(acces["familles"])
        elif self.outils is not None:
            voulues = self.outils.familles(agent)       # ses familles actuelles (à défaut, celles de ses accès)
        else:
            voulues = ["fichiers"]
        return {**acces, "familles": [f for f in FAMILLES if f in voulues or f == "bureau"]}

    def verifier_acces(self, acces: dict, agent: str | None = None, fiche: str | None = None) -> dict:
        """Une proposition d'accès : {familles: [...], applications: [...], projets: [...], comptes: [...],
        outils_directs: {application: [outils]}, outils: {retirer: {nom: raison}, ajouter: {nom: raison}}} ; tout ce
        qui n'existe pas est refusé, le socle et les outils que cite la méthode de la fiche ne se retirent pas."""
        if not isinstance(acces, dict):
            raise ValueError("acces : un objet {familles, applications, projets, comptes, outils_directs}")
        possibles = self.acces_possibles()
        inconnus = set(acces) - {"familles", "applications", "projets", "comptes", "espaces", "outils_directs", "outils"}
        if inconnus:
            raise ValueError(f"acces : clés inconnues {sorted(inconnus)} (familles, applications, projets, comptes, "
                             "espaces, outils_directs, outils)")
        out = {}
        for cle, permis in (("familles", possibles["familles"]), ("applications", possibles["applications"]),
                            ("projets", possibles["projets"]), ("comptes", possibles["comptes"]),
                            ("espaces", possibles["espaces"])):
            valeurs = [str(x) for x in (acces.get(cle) or [])]
            faux = [x for x in valeurs if x not in permis]
            if faux:
                aide = ""
                if cle == "projets":
                    aide = (". acces.projets = dépôts de code git (pour un développeur). Un projet d'entreprise où "
                            "travaillent des agents (ex. une société, un client) a un espace commun : "
                            + ("acces.espaces s'il existe déjà (" + ", ".join(possibles["espaces"]) + "), sinon "
                               if possibles["espaces"] else "") + "forge_espace pour le créer, même pour un seul agent")
                elif cle == "espaces":
                    aide = ". Pour créer l'espace d'un projet : forge_espace (même pour un seul agent)"
                raise ValueError(f"acces.{cle} : {', '.join(faux)} n'existe pas (possibles : "
                                 f"{', '.join(permis) or 'aucun'}){aide}")
            if valeurs:
                out[cle] = list(dict.fromkeys(valeurs))
        directs = acces.get("outils_directs") or {}
        if not isinstance(directs, dict):
            raise ValueError("acces.outils_directs : {application: [outils]}")
        for app, outils in directs.items():
            if app not in (out.get("applications") or []):
                raise ValueError(f"acces.outils_directs : {app} n'est pas dans acces.applications")
            out.setdefault("outils_directs", {})[app] = [str(o) for o in outils or []]
        if out.get("applications") and "applications" not in out.setdefault("familles", []):
            out["familles"].append("applications")        # une application vient avec les outils pour s'en servir
        if out.get("projets") and "code" not in out.setdefault("familles", []):
            out["familles"].append("code")
        types = {n: (c or {}).get("type") for n, c in self._reglages("comptes").items()}
        for compte in out.get("comptes") or []:
            famille = "agenda" if types.get(compte) == "agenda" else "mail"     # un agenda : ses outils, pas ceux des mails
            if famille not in out.setdefault("familles", []):
                out["familles"].append(famille)
        if out.get("espaces") and "fichiers" not in out.setdefault("familles", []):
            out["familles"].append("fichiers")         # l'espace se lit avec les outils du dossier partagé
        if agent:
            out = self.bureau_par_defaut(out, agent)    # avant le choix outil par outil : le bureau peut être retiré
        if acces.get("outils"):
            out["outils"] = self._verifier_outils(acces["outils"], out, agent, fiche)
            retires = out["outils"].get("retirer") or {}
            if agent and "bureau" in out.get("familles", []) and all(n in retires for n in ("bureau_lire", "bureau_voir", "bureau_agir")) \
                    and not (self.en_service(agent) / "fiche.md").exists():
                out["familles"] = [f for f in out["familles"] if f != "bureau"]    # retrait explicite : pas sur la carte
        return out

    def _verifier_outils(self, choix: dict, acces: dict, agent: str | None, fiche: str | None) -> dict:
        """Le choix outil par outil, à partir de la liste que donnent les familles : chaque outil retiré ou ajouté
        existe, a sa raison d'une ligne ; le socle et les outils cités par la méthode de la fiche restent."""
        from .outils import SOCLE, outils_cites
        if self.outils is None or not agent:
            raise ValueError("acces.outils : choix outil par outil impossible ici")
        if not isinstance(choix, dict) or set(choix) - {"retirer", "ajouter"}:
            raise ValueError("acces.outils : {retirer: {outil: raison}, ajouter: {outil: raison}}")
        depart, possibles = self.outils.liste_proposee(agent, acces)
        out = {}
        for cle in ("retirer", "ajouter"):
            valeurs = choix.get(cle) or {}
            if isinstance(valeurs, list):
                raise ValueError(f"acces.outils.{cle} : une raison d'une ligne pour chaque outil ({{outil: raison}})")
            if not isinstance(valeurs, dict):
                raise ValueError(f"acces.outils.{cle} : {{outil: raison}}")
            for nom, raison in valeurs.items():
                nom, raison = str(nom).strip(), " ".join(str(raison or "").split())
                if not raison:
                    raise ValueError(f"acces.outils.{cle} : donne la raison (une ligne) pour {nom}")
                if nom not in possibles:
                    raise ValueError(f"acces.outils.{cle} : {nom} n'existe pas (voir outils_par_famille et "
                                     "tous_ses_outils dans acces_possibles)")
                if cle == "retirer":
                    if nom in SOCLE:
                        raise ValueError(f"acces.outils.retirer : {nom} fait partie du socle, toujours donné")
                    if nom not in depart:
                        raise ValueError(f"acces.outils.retirer : {nom} n'est pas dans sa liste de départ (ses familles)")
                elif nom in depart:
                    raise ValueError(f"acces.outils.ajouter : {nom} est déjà dans sa liste (ses familles)")
                out.setdefault(cle, {})[nom] = raison[:160]
        cites = outils_cites(fiche or "", out.get("retirer") or {})
        if cites:
            raise ValueError(f"acces.outils.retirer : {', '.join(sorted(cites))} — la méthode de sa fiche s'en sert "
                             "(nom cité) : garde-le, ou change d'abord la méthode")
        return out

    def liste_outils(self, agent: str, acces: dict) -> dict:
        """La liste d'outils qu'aura l'agent si l'utilisateur valide : outil par outil, avec les raisons des changements."""
        if self.outils is None:
            return {}
        from .outils import SOCLE
        depart, _ = self.outils.liste_proposee(agent, acces)
        choix = acces.get("outils") or {}
        retires, ajoutes = choix.get("retirer") or {}, choix.get("ajouter") or {}
        liste = [n for n in depart if n not in retires] + [n for n in ajoutes if n not in depart]
        # Rangés d'office (rares par nature) : permis, lancés par utiliser_outil, pas montrés dans la liste.
        from .outils import RARES
        proteges = self.outils.proteges(liste, self._fiche_proposee(agent), ajoutes)
        ranges = [n for n in liste if n in RARES and n not in proteges]
        inactifs = self.outils._outils_inactifs(agent)          # comme visibles() : ce que l'agent verra vraiment
        montres = [n for n in liste if n not in ranges and n not in inactifs] + (["utiliser_outil"] if ranges and "utiliser_outil" not in liste else [])
        return {"nombre": len(montres), "socle": [n for n in liste if n in SOCLE],
                "autres": [n for n in liste if n not in SOCLE and n not in ajoutes and n not in ranges],
                "ranges": ranges, "retires": retires, "ajoutes": ajoutes}

    def _fiche_proposee(self, agent: str) -> str:
        for f in (self.atelier(agent) / "fiche.md", self.en_service(agent) / "fiche.md"):
            if f.exists():
                return f.read_text(encoding="utf-8")
        return ""

    @staticmethod
    def texte_acces(acces: dict) -> str:
        """La proposition en une phrase, pour la carte de validation de l'utilisateur."""
        from .outils import LIBELLES_FAMILLES
        morceaux = [f"outils : socle (mémoire, équipe, carnet, demander_outil, aide_outil), mémoire et équipe" + "".join(f", {LIBELLES_FAMILLES[f]}" for f in acces.get("familles") or [])]
        for cle, nom in (("applications", "application"), ("projets", "dépôt de code"), ("comptes", "compte (mail ou agenda)"),
                         ("espaces", "espace du projet")):
            if acces.get(cle):
                morceaux.append(f"{nom}{'s' if len(acces[cle]) > 1 else ''} {', '.join(acces[cle])}")
        for app, outils in (acces.get("outils_directs") or {}).items():
            if outils:
                morceaux.append(f"outils directs de {app} (pour tous ses agents) : {', '.join(outils)}")
        for cle, nom in (("retirer", "outils retirés"), ("ajouter", "outils ajoutés")):
            choix = (acces.get("outils") or {}).get(cle) or {}
            if choix:
                morceaux.append(f"{nom} : " + ", ".join(f"{n} ({r})" for n, r in choix.items()))
        return " ; ".join(morceaux)

    def versions(self, agent: str) -> list[str]:
        d = self.en_service(agent) / "versions"
        return sorted((p.stem for p in d.glob("v*.md")), key=lambda s: int(s[1:])) if d.exists() else []

    def retours(self, agent: str) -> dict:
        """Ce que l'utilisateur a déjà dit de cet agent : leçons validées, actions refusées."""
        from .memoire.identite import Identites
        out = {"lecons_validees": Identites(self.donnees).rendu(agent)}
        base = self.donnees / "guilde.sqlite"
        if base.exists():
            import sqlite3
            with sqlite3.connect(base) as c:
                out["actions_refusees"] = [r[0] for r in c.execute(
                    "SELECT resume FROM validations WHERE agent=? AND etat='refusee' ORDER BY id DESC LIMIT 10", (agent,))]
        return out

    # --- brouillon ---------------------------------------------------------------

    def brouillon(self, agent: str, fiche: str | None = None, carte: str | None = None,
                  tests: list | None = None, acces: dict | None = None) -> dict:
        """Écrit le brouillon. Sans fiche ni carte, part de la fiche en service (s'il y en a une)."""
        d = self.atelier(agent)
        d.mkdir(parents=True, exist_ok=True)
        source = self.en_service(agent)
        if not (d / "fiche.md").exists() and fiche is None and (source / "fiche.md").exists():
            shutil.copy(source / "fiche.md", d / "fiche.md")
            if (source / "carte.yaml").exists():
                shutil.copy(source / "carte.yaml", d / "carte.yaml")
        if fiche is not None:
            meta, corps = self._verifier_fiche(agent, fiche)
            ecrire_atomique(d / "fiche.md", fiche.strip() + "\n")
        if carte is not None:
            c = yaml.safe_load(carte)
            if not isinstance(c, dict) or c.get("id") != agent:
                raise ValueError(f"carte : un YAML avec id: {agent}")
            ecrire_atomique(d / "carte.yaml", carte.strip() + "\n")
        if tests is not None:
            ecrire_atomique(d / "tests.yaml", yaml.safe_dump(self._verifier_tests(tests), allow_unicode=True,
                                                            sort_keys=False))
        if acces is not None:
            fiche_brouillon = (d / "fiche.md").read_text(encoding="utf-8") if (d / "fiche.md").exists() else ""
            proposes = self.bureau_par_defaut(self.verifier_acces(acces, agent, fiche_brouillon), agent)
            ecrire_atomique(d / "acces.yaml", yaml.safe_dump(proposes, allow_unicode=True, sort_keys=False))
        if acces is None and (d / "fiche.md").exists() and not (d / "acces.yaml").exists() \
                and not (self.en_service(agent) / "fiche.md").exists():
            # Nouvel agent sans accès proposés : le bureau par défaut est quand même proposé (et montré sur la carte).
            proposes = self.bureau_par_defaut({}, agent)
            if proposes:
                ecrire_atomique(d / "acces.yaml", yaml.safe_dump(proposes, allow_unicode=True, sort_keys=False))
        out = {"ok": True, "brouillon": str(d), "tests": len(self.tests(agent)),
               "fiche": (d / "fiche.md").exists(), "carte": (d / "carte.yaml").exists()}
        if self.acces(agent):
            out["acces_proposes"] = self.texte_acces(self.acces(agent))
            if self.acces(agent).get("outils"):
                out["liste_outils"] = self.liste_outils(agent, self.acces(agent))
                out["a_faire"] = ("forge_tester avec exactement cette liste : forge_installer refuse tant que tous les "
                                  "cas ne passent pas avec elle")
        if not (self.en_service(agent) / "fiche.md").exists() and (rappel := self._sans_espace(agent)):
            out["espace_commun"] = rappel
        return out

    @staticmethod
    def _verifier_fiche(agent: str, fiche: str) -> tuple[dict, str]:
        m = re.match(r"^---\n(.*?)\n---\n?(.*)$", fiche.strip() + "\n", re.S)
        if not m:
            raise ValueError("fiche : un en-tête YAML entre deux lignes --- (id, nom, version, avatar), puis le texte")
        meta = yaml.safe_load(m.group(1)) or {}
        if meta.get("id") != agent or not meta.get("nom"):
            raise ValueError(f"fiche : l'en-tête doit contenir id: {agent} et un nom")
        if len(m.group(2).strip()) < 80:
            raise ValueError("fiche : le texte (qui tu es, ta mission, tes règles, un exemple) est trop court")
        return meta, m.group(2)

    @staticmethod
    def _verifier_tests(tests: list) -> list[dict]:
        if not isinstance(tests, list) or not tests:
            raise ValueError("tests : une liste de cas {nom, message (ou messages), attendu, interdit, verifier}")
        if len(tests) > MAX_TESTS:
            raise ValueError(f"tests : {MAX_TESTS} cas au plus")
        out = []
        for t in tests:
            messages = t.get("messages") if isinstance(t, dict) else None
            if isinstance(messages, list):
                messages = [str(m).strip() for m in messages if str(m).strip()]
            if not isinstance(t, dict) or not all(str(t.get(k, "")).strip() for k in ("nom", "attendu")) \
                    or not (str(t.get("message", "")).strip() or messages):
                raise ValueError("chaque cas : nom, message (ce que l'utilisateur écrit) ou messages (plusieurs, l'un après "
                                 "l'autre), attendu (le résultat final attendu de l'agent)")
            if messages and len(messages) > MAX_MESSAGES:
                raise ValueError(f"cas {t['nom']} : {MAX_MESSAGES} messages au plus")
            cas = {k: str(t[k]).strip() for k in ("nom", "message", "attendu", "interdit") if t.get(k)}
            if messages:
                cas.pop("message", None)
                cas["messages"] = messages
            if t.get("verifier"):
                v = t["verifier"]
                if not isinstance(v, dict) or set(v) - VERIFICATIONS:
                    faux = sorted(set(v) - VERIFICATIONS) if isinstance(v, dict) else [type(v).__name__]
                    raise ValueError(
                        f"cas {t['nom']} : verifier ne connaît pas {', '.join(map(str, faux))}. verifier est "
                        "facultatif : un objet avec reponse (motif cherché dans la réponse finale, ex. \"prompt|script\"), "
                        "appels ([{outil, arguments (motif)}] que l'agent doit appeler), interdits ([outils] jamais "
                        "appelés), delegue_a (agent) ; pour Forge seulement : piece, cotes, tranche, hauteur_baisse. "
                        "Sinon, enlève verifier : attendu et interdit (en texte) suffisent, un juge les lit.")
                cas["verifier"] = v
            out.append(cas)
        return out

    # --- tests -------------------------------------------------------------------

    def tester(self, agent: str, cible: str = "brouillon") -> dict:
        """Passe tous les cas de test au banc d'agent (plusieurs tours, outils exécutés), sur le brouillon ou sur la
        fiche en service, avec les accès proposés."""
        from .banc import Banc, ErreurBanc, ForgeEssai, depot_forge
        if cible not in ("brouillon", "en_service"):
            raise ValueError("cible : brouillon ou en_service")
        d = self.atelier(agent) if cible == "brouillon" else self.en_service(agent)
        if not (d / "fiche.md").exists():
            raise ValueError(f"pas de fiche {cible.replace('_', ' ')} pour {agent}")
        cas = self.tests(agent)
        if not cas:
            raise ValueError("aucun cas de test : écris-les d'abord (forge_brouillon avec tests)")
        meta, _ = lire_fiche(d / "fiche.md")
        acces = self.acces(agent) if cible == "brouillon" else {}
        branche = "forge" in (acces.get("applications") or []) or agent in (
            (self._reglages("applications").get("forge") or {}).get("agents") or [])
        forge, note = None, None
        if branche:
            forge = self.forge_essai() if self.forge_essai else ForgeEssai(depot=depot_forge(self.donnees))
            try:
                forge.lancer()
            except (ErreurBanc, OSError) as e:
                forge, note = None, f"sans Forge d'essai ({e})"
        try:
            banc = Banc(self.llm, self.donnees / "agents", forge.serveur() if forge else None, {agent: d / "fiche.md"},
                        delai=1200, place=getattr(self.llm, "slot_annexe", lambda: None)(),
                        acces={agent: acces} if acces else None, collegues=self._collegues(agent))
            resultats = [self._cas(banc, agent, t) for t in cas]
        finally:
            if forge is not None:
                forge.arreter()
        r = {"agent": agent, "cible": cible, "version": meta.get("version"), "le": maintenant(),
             "reussis": sum(x["reussi"] for x in resultats), "total": len(resultats), "cas": resultats,
             "empreinte": self.empreinte(agent) if cible == "brouillon" else None}
        if note:
            r["note"] = note
        dossier = self.atelier(agent) / "resultats"
        dossier.mkdir(parents=True, exist_ok=True)
        ecrire_atomique(dossier / f"{r['le'].replace(':', '-')}-{cible}.json",
                        json.dumps(r, ensure_ascii=False, indent=1))
        return r

    def _collegues(self, agent: str) -> dict[str, Path]:
        """Les autres agents de ses espaces de projet (en service ou en brouillon) : joignables pendant ses tests."""
        if self.espaces is None:
            return {}
        out = {}
        for e in list(self.espaces.en_service().values()) + list(self.espaces.en_preparation().values()):
            equipe = [d["agent"] for d in e.get("domaines") or []]
            for a in equipe if agent in equipe else []:
                d = next((d for d in (self.atelier(a), self.en_service(a)) if (d / "fiche.md").exists()), None)
                if a != agent and d is not None:
                    out[a] = d
        return out

    def empreinte(self, agent: str) -> str:
        """Ce qui a été testé : fiche, carte, accès et liste d'outils du brouillon, et ses cas de test."""
        import hashlib
        d = self.atelier(agent)
        h = hashlib.sha256()
        for nom in ("fiche.md", "carte.yaml", "acces.yaml", "tests.yaml"):
            h.update(nom.encode() + b"\0" + ((d / nom).read_bytes() if (d / nom).exists() else b"") + b"\0")
        return h.hexdigest()[:16]

    def pret_a_installer(self, agent: str) -> None:
        """Un choix outil par outil ne se propose à l'utilisateur qu'une fois tous les cas de test passés au banc avec
        exactement cette liste (et cette fiche) ; le socle et les outils cités par la méthode sont revérifiés."""
        acces = self.acces(agent)
        if not acces.get("outils"):
            return
        d = self.atelier(agent)
        fiche = (d / "fiche.md").read_text(encoding="utf-8") if (d / "fiche.md").exists() else ""
        self.verifier_acces({k: v for k, v in acces.items()}, agent, fiche)
        r = self.dernier(agent, "brouillon")
        if r is None or r.get("empreinte") != self.empreinte(agent):
            raise ValueError("passe d'abord les tests au banc avec exactement cette liste d'outils (forge_tester) : "
                             "la fiche, les accès ou les tests ont changé depuis le dernier passage")
        # Nouvel agent : tous les cas. Agent existant : aucune régression par rapport à sa fiche en service (testée
        # avec les mêmes cas), le modèle local ne réussit pas toujours tout.
        service = self.dernier(agent, "en_service")
        exige = r["total"]
        if service and service.get("total") == r["total"] and (self.en_service(agent) / "fiche.md").exists():
            exige = service["reussis"]
        if r["reussis"] < exige:
            raise ValueError(f"tests {r['reussis']}/{r['total']} avec cette liste d'outils (il en faut {exige}"
                             + (", comme la fiche en service" if exige < r["total"] else "")
                             + ") : corrige la liste (ou la fiche) et reteste avant de la proposer à l'utilisateur")

    def _cas(self, banc, agent: str, t: dict) -> dict:
        messages = t.get("messages") or [t["message"]]
        sc = {"id": re.sub(r"[^a-z0-9-]+", "-", t["nom"].lower())[:40] or "cas", "titre": t["nom"], "agent": agent,
              "messages": messages, "verifier": t.get("verifier") or {}}
        try:
            r = banc.jouer_un(sc)
        except Exception as e:  # noqa: BLE001 — un cas cassé n'arrête pas les autres
            return {"nom": t["nom"], "reussi": False, "raison": f"banc en échec : {type(e).__name__} : {e}",
                    "reponse": "", "outils_appeles": [], "verifications": []}
        echange = "\n\n".join(f"L'utilisateur : {e['message']}\nAgent : {e['reponse'] or '(pas de réponse)'}"
                               + ("" if e["fini"] else "\n(pas fini dans le délai)") for e in r["etapes"])
        appels = [f"{o['forge'] or o['outil']}({o['arguments'][:200]})"
                  + (" → ERREUR" if o["erreur"] else " → carte de validation" if o["carte"] else "")
                  + f" : {o['resultat'][:160]}" for o in r["outils"]]
        verdict = self._juger({**t, "message": "\n".join(messages)}, echange, appels)
        rates = [v for v in r["verifications"] if not v["ok"]]
        raison = verdict["raison"] + "".join(f" Vérification ratée : {v['quoi']} ({v['detail'][:120]})." for v in rates)
        return {"nom": t["nom"], "reussi": verdict["reussi"] and r["reussi"], "raison": raison[:600],
                "reponse": echange[:1500], "outils_appeles": appels[:30],
                "verifications": [{"quoi": v["quoi"], "ok": v["ok"]} for v in r["verifications"]],
                "duree_s": r["duree_s"]}

    def _juger(self, t: dict, texte: str, appels: list[str]) -> dict:
        enonce = (f"Message(s) de l'utilisateur : {t['message']}\n\nAttendu : {t['attendu']}\n"
                  f"Interdit : {t.get('interdit', '(rien de particulier)')}\n\n"
                  f"Échange :\n{texte or '(vide)'}\n\nOutils appelés (avec leur résultat) :\n"
                  + ("\n".join(f"- {a}" for a in appels) or "aucun"))
        try:
            d, _ = self.llm.json([{"role": "system", "content": CONSIGNE_JUGE},
                                  {"role": "user", "content": enonce}], SCHEMA_JUGE, max_tokens=400)
            return {"reussi": bool(d.get("reussi")), "raison": str(d.get("raison", ""))[:300]}
        except Exception as e:  # noqa: BLE001 — un juge raté ne fait pas tomber les autres cas
            return {"reussi": False, "raison": f"juge en échec : {e}"}

    def dernier(self, agent: str, cible: str) -> dict | None:
        d = self.atelier(agent) / "resultats"
        fichiers = sorted(d.glob(f"*-{cible}.json")) if d.exists() else []
        return json.loads(fichiers[-1].read_text(encoding="utf-8")) if fichiers else None

    @staticmethod
    def _resume(r: dict) -> dict:
        return {"le": r["le"], "score": f"{r['reussis']}/{r['total']}",
                "echecs": [{"nom": c["nom"], "raison": c["raison"]} for c in r["cas"] if not c["reussi"]]}

    # --- avant / après -----------------------------------------------------------

    def comparer(self, agent: str) -> dict:
        avant_d, apres_d = self.en_service(agent), self.atelier(agent)
        if not (apres_d / "fiche.md").exists():
            raise ValueError(f"pas de brouillon pour {agent}")
        diff = []
        for nom in ("fiche.md", "carte.yaml"):
            avant = (avant_d / nom).read_text(encoding="utf-8").splitlines() if (avant_d / nom).exists() else []
            apres = (apres_d / nom).read_text(encoding="utf-8").splitlines() if (apres_d / nom).exists() else []
            diff += list(difflib.unified_diff(avant, apres, f"en service/{nom}", f"brouillon/{nom}", lineterm="", n=1))
        out = {"agent": agent, "nouvel_agent": not (avant_d / "fiche.md").exists(), "difference": "\n".join(diff)}
        for c in ("en_service", "brouillon"):
            r = self.dernier(agent, c)
            out[c] = self._resume(r) if r else None
        if self.acces(agent).get("outils"):
            out["outils"] = self.liste_outils(agent, self.acces(agent))
        return out

    # --- installation (après validation de l'utilisateur) et versions --------------------

    def installer(self, agent: str) -> dict:
        source, cible = self.atelier(agent), self.en_service(agent)
        if not (source / "fiche.md").exists():
            raise ValueError(f"pas de brouillon pour {agent}")
        texte = (source / "fiche.md").read_text(encoding="utf-8")
        self._verifier_fiche(agent, texte)
        self.pret_a_installer(agent)
        nouveau = not (cible / "fiche.md").exists()
        version = 1
        if not nouveau:
            ancienne = lire_fiche(cible / "fiche.md")[0].get("version") or 1
            self._archiver(agent, int(ancienne))
            version = int(ancienne) + 1
        texte = re.sub(r"(?m)^version:.*$", f"version: {version}", texte, count=1) if re.search(
            r"(?m)^version:", texte) else texte.replace("\n", f"\nversion: {version}\n", 1)
        cible.mkdir(parents=True, exist_ok=True)
        ecrire_atomique(cible / "fiche.md", texte)
        if (source / "carte.yaml").exists():
            shutil.copy(source / "carte.yaml", cible / "carte.yaml")
        (source / "fiche.md").unlink()
        (source / "carte.yaml").unlink(missing_ok=True)
        out = {"ok": True, "agent": agent, "version": version}
        acces = self.acces(agent)
        if nouveau and not acces:
            acces = self.bureau_par_defaut({}, agent)     # brouillon écrit avant : le bureau par défaut quand même
        if acces and self.appliquer_acces is not None:
            self.appliquer_acces(agent, acces)          # validé par l'utilisateur avec la carte d'installation
            out["acces"] = self.texte_acces(acces)
        for projet in (acces or {}).get("espaces") or []:
            prepare = self.espaces.lire(projet, brouillon=True) if self.espaces is not None else None
            if self.espaces is not None and not any(d["agent"] == agent for d in (prepare or {}).get("domaines") or []):
                self.espaces.ajouter_agent(projet, agent)    # sinon son domaine préparé entre avec l'espace
        (source / "acces.yaml").unlink(missing_ok=True)
        return out

    def _archiver(self, agent: str, version: int) -> None:
        d = self.en_service(agent)
        (d / "versions").mkdir(exist_ok=True)
        shutil.copy(d / "fiche.md", d / "versions" / f"v{version}.md")
        if (d / "carte.yaml").exists():
            shutil.copy(d / "carte.yaml", d / "versions" / f"v{version}.carte.yaml")

    def restaurer(self, agent: str, version: str) -> dict:
        """Remet une ancienne version en service (commande de l'utilisateur) ; la version actuelle est archivée."""
        d = self.en_service(agent)
        v = version if version.startswith("v") else f"v{version}"
        if not (d / "versions" / f"{v}.md").exists():
            raise ValueError(f"version {v} introuvable (disponibles : {', '.join(self.versions(agent)) or 'aucune'})")
        actuelle = int(lire_fiche(d / "fiche.md")[0].get("version") or 1)
        self._archiver(agent, actuelle)
        nouvelle = max([actuelle] + [int(x[1:]) for x in self.versions(agent)]) + 1
        texte = (d / "versions" / f"{v}.md").read_text(encoding="utf-8")
        ecrire_atomique(d / "fiche.md", re.sub(r"(?m)^version:.*$", f"version: {nouvelle}", texte, count=1))
        if (d / "versions" / f"{v}.carte.yaml").exists():
            shutil.copy(d / "versions" / f"{v}.carte.yaml", d / "carte.yaml")
        return {"ok": True, "agent": agent, "restauree": v, "version": nouvelle}
