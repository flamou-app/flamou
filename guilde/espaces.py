"""Espace de projet : le bureau commun d'une équipe d'agents sur un même projet (méthode ICM, « la structure du
dossier est l'architecture »).

Un projet (ex. boulangerie) a un dossier partagé : donnees/projets/<projet>/partage/. Son espace le range :

  AGENTS.md            qui fait quoi, où trouver quoi (généré depuis espace.yaml, jamais écrit à la main)
  _shared/             ce qui vaut pour tout le projet : entreprise, marque et voix, décisions (une ligne datée)
  <dossier>/CONTEXT.md le contrat d'un agent : ce qu'il lit, ce qu'il produit, qui vérifie
  <dossier>/<livrables>/

Source de vérité : donnees/projets/<projet>/espace.yaml (nom, description, domaines). Le Forgeron en écrit un
brouillon (donnees/forgeron/_espaces/<projet>/espace.yaml) en même temps que les agents ; il entre en service avec
la carte d'installation de l'utilisateur. Une installation ne remplace jamais un fichier existant (ce que les agents et
l'utilisateur ont écrit reste), sauf AGENTS.md, regénéré. Chaque agent d'un domaine est mis dans le salon du projet et
reçoit, au début de chaque conversation du projet, l'entrée de l'espace (Moteur.cadre).
"""

import re
from pathlib import Path

import yaml

from . import systeme
from .produit import PRODUIT
from .fichiers import ecrire_atomique
from .reglages import Reglages

NOM = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
PARTAGE = ("entreprise.md", "marque-et-voix.md", "decisions.md")


def _liste(v) -> list[str]:
    if v is None:
        return []
    return [str(x).strip() for x in (v if isinstance(v, list) else [v]) if str(x).strip()]


def _chemin_relatif(p: str) -> str:
    p = str(p).strip()
    while p.startswith("./"):
        p = p[2:]
    if not p or p.startswith("/") or ".." in Path(p).parts:
        raise ValueError(f"chemin « {p} » : relatif à l'espace, sans .. (ex. _shared/entreprise.md, site-web/specs/)")
    return p


class Espaces:
    def __init__(self, donnees: Path, fils):
        self.donnees = donnees
        self.fils = fils
        self.donner_fichiers = None      # (agent) → l'agent reçoit les outils du dossier partagé (permissions.py)

    # --- chemins ----------------------------------------------------------------------

    @staticmethod
    def _id(projet: str) -> str:
        if not NOM.match(str(projet)) or systeme.nom_reserve(str(projet)):
            raise ValueError("projet : minuscules, chiffres, - et _ seulement (ex. boulangerie)")
        return projet

    def brouillon_dir(self, projet: str) -> Path:
        return self.donnees / "forgeron" / "_espaces" / self._id(projet)

    def racine(self, projet: str) -> Path:
        return self.donnees / "projets" / self._id(projet)

    def dossier(self, projet: str) -> Path:
        return self.racine(projet) / "partage"

    def lire(self, projet: str, brouillon: bool = False) -> dict | None:
        f = (self.brouillon_dir(projet) if brouillon else self.racine(projet)) / "espace.yaml"
        return yaml.safe_load(f.read_text(encoding="utf-8")) if f.exists() else None

    def en_preparation(self) -> dict[str, dict]:
        out = {}
        racine = self.donnees / "forgeron" / "_espaces"
        for f in sorted(racine.glob("*/espace.yaml")) if racine.exists() else []:
            try:
                out[f.parent.name] = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            except yaml.YAMLError:
                continue
        return out

    def en_service(self) -> dict[str, dict]:
        out = {}
        racine = self.donnees / "projets"
        for f in sorted(racine.glob("*/espace.yaml")) if racine.exists() else []:
            try:
                out[f.parent.name] = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            except yaml.YAMLError:
                continue
        return out

    # --- brouillon (Forgeron) -----------------------------------------------------------

    def verifier(self, projet: str, espace: dict) -> dict:
        """Vérifie et normalise un espace ; une erreur rappelle la forme attendue d'un domaine."""
        try:
            return self._verifier(projet, espace)
        except ValueError as e:
            raise ValueError(f"{e}. Un domaine : {{dossier: \"voix\" (nom simple, sans /), agent: \"voix-retell\", "
                             "role: \"sa mission en une phrase\", lit: [\"_shared/marque-et-voix.md\"], "
                             "produit: [\"scripts/\"], verifie_par: \"utilisateur\" ou un agent de l'espace}") from None

    def _verifier(self, projet: str, espace: dict) -> dict:
        self._id(projet)
        nom = str(espace.get("nom") or projet).strip()
        domaines, vus = [], set()
        for d in espace.get("domaines") or []:
            if not isinstance(d, dict):
                raise ValueError("domaines : une liste d'objets {dossier, agent, role, lit, produit, verifie_par}")
            dossier = str(d.get("dossier", "")).strip().strip("/")
            if not NOM.match(dossier) or systeme.nom_reserve(dossier) or dossier.startswith("_"):
                raise ValueError(f"dossier « {dossier} » : minuscules, chiffres, - et _ (ex. site-web)")
            if dossier in vus:
                raise ValueError(f"dossier « {dossier} » en double")
            vus.add(dossier)
            agent = str(d.get("agent", "")).strip()
            if not NOM.match(agent):
                raise ValueError(f"domaine {dossier} : agent (identifiant) manquant ou invalide")
            role = str(d.get("role", "")).strip().rstrip(".").strip()
            if not role:
                raise ValueError(f"domaine {dossier} : role manquant (sa mission en une phrase)")
            domaines.append({"dossier": dossier, "agent": agent, "role": role,
                             "lit": [_chemin_relatif(p) for p in _liste(d.get("lit"))],
                             "produit": [_chemin_relatif(p) for p in _liste(d.get("produit"))] or [f"{dossier}/"],
                             "verifie_par": str(d.get("verifie_par") or "utilisateur").strip()})
        if not domaines:
            raise ValueError("un espace a au moins un domaine (un dossier par agent)")
        agents = {d["agent"] for d in domaines}
        for d in domaines:
            if d["verifie_par"] not in agents | {"utilisateur"}:
                raise ValueError(f"domaine {d['dossier']} : verifie_par = utilisateur ou un agent de l'espace "
                                 f"({', '.join(sorted(agents))})")
            d["produit"] = [p if p.startswith(d["dossier"] + "/") or p.startswith("_shared/")
                            else f"{d['dossier']}/{p}" for p in d["produit"]]
        return {"nom": nom, "description": str(espace.get("description") or "").strip(),
                "entreprise": str(espace.get("entreprise") or "").strip(),
                "voix": str(espace.get("voix") or "").strip(), "domaines": domaines}

    def preparer(self, projet: str, espace: dict) -> dict:
        """Écrit le brouillon de l'espace (fusionné avec l'espace en service : un domaine existant est mis à jour,
        les autres restent). Rien n'entre en service avant la carte d'installation de l'utilisateur."""
        self._id(projet)
        actuel = self.lire(projet, brouillon=True) or self.lire(projet) or {}   # le brouillon contient déjà l'espace en service
        nouveaux = espace.get("domaines") or []
        if not isinstance(nouveaux, list):
            raise ValueError("domaines : une liste d'objets {dossier, agent, role, lit, produit, verifie_par}")
        vus = {str(d.get("dossier", "")).strip().strip("/") for d in nouveaux if isinstance(d, dict)}
        garde = [d for d in actuel.get("domaines") or [] if d["dossier"] not in vus]
        # Vérifié une fois fusionné : un domaine peut être vérifié par un agent déjà dans l'espace.
        propre = self.verifier(projet, {**espace, "domaines": garde + nouveaux})
        for cle in ("description", "entreprise", "voix"):
            propre[cle] = propre[cle] or str(actuel.get(cle) or "")
        if not espace.get("nom") and actuel.get("nom"):
            propre["nom"] = actuel["nom"]
        d = self.brouillon_dir(projet)
        d.mkdir(parents=True, exist_ok=True)
        ecrire_atomique(d / "espace.yaml", yaml.safe_dump(propre, allow_unicode=True, sort_keys=False))
        return {"ok": True, "projet": projet, "apercu": self.apercu(projet, propre),
                "agents": [x["agent"] for x in propre["domaines"]],
                "a_faire": ("écris le brouillon de chaque agent (forge_brouillon), teste-les, puis "
                            f"forge_installer(projet=\"{projet}\") : une seule carte pour l'utilisateur, espace et agents.")}

    def apercu(self, projet: str, espace: dict) -> str:
        lignes = [f"projets/{projet}/partage/", "  AGENTS.md", "  _shared/ " + " ".join(PARTAGE)]
        for d in espace["domaines"]:
            lignes.append(f"  {d['dossier']}/CONTEXT.md  ({d['agent']} : {d['role']} ; vérifié par {d['verifie_par']})")
        return "\n".join(lignes)

    def resume_carte(self, projet: str) -> str:
        e = self.lire(projet, brouillon=True)
        if not e:
            return ""
        actuel = {d["dossier"]: d for d in (self.lire(projet) or {}).get("domaines") or []}
        nouveaux = [d for d in e["domaines"] if actuel.get(d["dossier"]) != d]
        doms = ", ".join(f"{d['dossier']}/ ({d['agent']} : {d['role']} ; vérifié par {d['verifie_par']})"
                         for d in nouveaux)
        if actuel:
            return f"espace du projet {e['nom']} (déjà en service), qui reçoit : {doms or 'rien de nouveau'}"
        return f"espace du projet {e['nom']} : {doms}"

    # --- installation (après la carte de l'utilisateur) -----------------------------------------

    def installer(self, projet: str) -> dict:
        espace = self.lire(projet, brouillon=True)
        if not espace:
            raise ValueError(f"pas de brouillon d'espace pour le projet {projet} (forge_espace d'abord)")
        out = self._appliquer(projet, espace)
        (self.brouillon_dir(projet) / "espace.yaml").unlink(missing_ok=True)
        try:
            self.brouillon_dir(projet).rmdir()
        except OSError:
            pass
        return out

    def ajouter_agent(self, projet: str, agent: str, role: str | None = None) -> dict:
        """L'utilisateur met un agent dans l'espace d'un projet (Permissions) : son dossier, son contrat, le salon."""
        espace = self.lire(projet)
        if not espace:
            raise ValueError(f"pas d'espace pour le projet {projet}")
        if any(d["agent"] == agent for d in espace["domaines"]):
            return {"ok": True, "deja": True}
        dossier = agent.replace("_", "-")
        pris = {d["dossier"] for d in espace["domaines"]}
        while dossier in pris:
            dossier += "-2"
        espace["domaines"].append({"dossier": dossier, "agent": agent, "role": role or self._specialite(agent),
                                   "lit": [], "produit": [f"{dossier}/"], "verifie_par": "utilisateur"})
        return self._appliquer(projet, self.verifier(projet, espace))

    def retirer_agent(self, projet: str, agent: str) -> dict:
        """L'agent quitte l'espace : son dossier et ses fichiers restent, AGENTS.md ne le cite plus."""
        espace = self.lire(projet)
        if not espace:
            raise ValueError(f"pas d'espace pour le projet {projet}")
        espace["domaines"] = [d for d in espace["domaines"] if d["agent"] != agent]
        for d in espace["domaines"]:
            if d["verifie_par"] == agent:
                d["verifie_par"] = "utilisateur"
        if not espace["domaines"]:
            raise ValueError("un espace garde au moins un agent")
        ecrire_atomique(self.racine(projet) / "espace.yaml", yaml.safe_dump(espace, allow_unicode=True, sort_keys=False))
        ecrire_atomique(self.dossier(projet) / "AGENTS.md", self.agents_md(projet, espace))
        return {"ok": True}

    def _specialite(self, agent: str) -> str:
        f = self.donnees / "agents" / agent / "carte.yaml"
        c = (yaml.safe_load(f.read_text(encoding="utf-8")) or {}) if f.exists() else {}
        return str(c.get("specialite") or f"le travail de {self._nom(agent)}").strip()

    def _appliquer(self, projet: str, espace: dict) -> dict:
        racine, dossier = self.racine(projet), self.dossier(projet)
        dossier.mkdir(parents=True, exist_ok=True)
        ecrire_atomique(racine / "espace.yaml", yaml.safe_dump(espace, allow_unicode=True, sort_keys=False))
        crees = []

        def creer(chemin: str, texte: str) -> None:
            f = dossier / chemin
            if not f.exists():
                f.parent.mkdir(parents=True, exist_ok=True)
                ecrire_atomique(f, texte)
                crees.append(chemin)

        creer("_shared/entreprise.md", "# Entreprise — ce que fait le projet, pour qui, à quel prix\n\n"
              + (espace.get("entreprise") or "(à compléter : offre, clients visés, prix, contacts)") + "\n")
        creer("_shared/marque-et-voix.md", "# Marque et voix — comment le projet parle\n\n"
              + (espace.get("voix") or "(à compléter : ton, tutoiement ou vouvoiement, mots à employer ou à éviter)")
              + "\n")
        creer("_shared/decisions.md", "# Décisions du projet — une ligne par décision, la plus récente en bas\n\n"
              "Format : AAAA-MM-JJ — décision — qui (et pourquoi en quelques mots).\n")
        for d in espace["domaines"]:
            creer(f"{d['dossier']}/CONTEXT.md", self.contrat(espace, d))
            for p in d["produit"]:
                if p.endswith("/"):
                    (dossier / p).mkdir(parents=True, exist_ok=True)
        ecrire_atomique(dossier / "AGENTS.md", self.agents_md(projet, espace))
        membres = list(dict.fromkeys(d["agent"] for d in espace["domaines"]))
        salon = self._salon(projet, membres)
        if self.donner_fichiers is not None:
            for a in membres:
                self.donner_fichiers(a)
        return {"ok": True, "projet": projet, "dossier": str(dossier), "fichiers_crees": crees, "salon": salon}

    def _salon(self, projet: str, membres: list[str]) -> str:
        existants = [m for m in membres if (self.donnees / "agents" / m / "fiche.md").exists()]
        if not existants:
            return ""
        fid = f"salon:{projet}"
        if self.fils.base.un("SELECT 1 FROM fils WHERE id=?", (fid,)):
            fil = self.fils.obtenir(fid)
            for m in existants:
                self.fils.ajouter_membre(fil, m)
            if not fil.projet:
                self.fils.base.x("UPDATE fils SET projet=? WHERE id=?", (projet, fid))
        else:
            self.fils.creer_salon(projet, existants, projet=projet)
        return fid

    # --- textes ---------------------------------------------------------------------------

    def _nom(self, agent: str) -> str:
        if agent == "utilisateur":
            return Reglages(self.donnees).nom_utilisateur()
        from .fiches import lire_fiche
        for f in (self.donnees / "agents" / agent / "fiche.md", self.donnees / "forgeron" / agent / "fiche.md"):
            if f.exists():
                return str(lire_fiche(f)[0].get("nom") or agent)
        return agent

    def agents_md(self, projet: str, espace: dict) -> str:
        l = [f"# {espace['nom']} — espace du projet", ""]
        if espace.get("description"):
            l += [espace["description"], ""]
        l += [f"Fichier généré par {PRODUIT} à partir de espace.yaml : ne pas le modifier à la main.", "",
              "## Pour tout le projet (_shared/)",
              "- `_shared/entreprise.md` : l'offre, les clients, les prix.",
              "- `_shared/marque-et-voix.md` : comment le projet parle.",
              "- `_shared/decisions.md` : les décisions prises, une ligne datée chacune.", "",
              "## Qui fait quoi", "", "| Dossier | Responsable | Mission | Vérifié par |", "|---|---|---|---|"]
        for d in espace["domaines"]:
            l.append(f"| `{d['dossier']}/` | {self._nom(d['agent'])} (@{d['agent']}) | {d['role']} | "
                     f"{self._nom(d['verifie_par'])} |")
        l += ["", "## Règles de l'espace",
              "- Avant de travailler, lis le `CONTEXT.md` de ton dossier : il dit quoi lire, quoi produire, qui vérifie.",
              "- Une information a une seule place. Une décision : une ligne dans `_shared/decisions.md`.",
              "- Tu écris dans ton dossier. Pour le dossier d'un autre, passe par son responsable (deleguer, ecrire_a).",
              "- Chaque livrable commence par une ligne d'état : `état : brouillon`, `état : à vérifier` ou "
              "`état : validé`.", ""]
        return "\n".join(l)

    def contrat(self, espace: dict, d: dict) -> str:
        lit = d["lit"] or ["_shared/entreprise.md", "_shared/marque-et-voix.md"]
        verif = d["verifie_par"]
        l = [f"# {d['dossier']} — {d['role']}", "",
             f"Responsable : {self._nom(d['agent'])} (@{d['agent']}). Mission : {d['role']}.", "", "## À lire"]
        l += [f"- `{p}`" for p in lit]
        l += ["- `_shared/decisions.md` (les décisions déjà prises)",
              "N'ouvre pas le reste de l'espace sans raison : demande à son responsable (voir AGENTS.md).", "",
              "## Ce que tu produis"]
        l += [f"- `{p}`" for p in d["produit"]]
        l += ["", "## Vérification"]
        if verif == "utilisateur":
            l.append("L'utilisateur valide un livrable avant qu'il serve hors du projet (client, mise en ligne, envoi) : "
                     "mets-le à `état : à vérifier` et préviens-le.")
        else:
            l.append(f"{self._nom(verif)} (@{verif}) vérifie ton travail avant qu'il serve. Dans une tâche (passer_la_main) "
                     "et pour une PR (projet_pr), la relecture part toute seule. Un autre livrable : mets-le à "
                     f"`état : à vérifier` et confie-lui la vérification (deleguer) ; il écrit son verdict dans "
                     f"`{d['dossier']}/verification.md` (première ligne : ok, ou à revoir : pourquoi).")
        l += ["", "## Règles",
              "- Note chaque décision dans `_shared/decisions.md` (date — décision — qui).",
              "- Un livrable commence par sa ligne d'état. Garde ce contrat à jour si ta façon de travailler change.", ""]
        return "\n".join(l)

    def entree(self, projet: str | None, agent: str) -> str:
        """Ce que l'agent lit au début d'une conversation du projet : par où entrer dans l'espace."""
        if not projet:
            return ""
        espace = self.lire(projet)
        if not espace:
            return ""
        t = (f"Espace du projet « {espace['nom']} » (outils lister_fichiers, lire_fichier, ecrire_fichier) : "
             "AGENTS.md dit qui fait quoi.")
        mien = [d for d in espace.get("domaines") or [] if d["agent"] == agent]
        if mien:
            t += " Ta partie : " + ", ".join(f"{d['dossier']}/ (lis {d['dossier']}/CONTEXT.md avant de travailler)"
                                             for d in mien) + "."
        return t

    def verificateur(self, agent: str, projet: str | None = None) -> str | None:
        """L'agent qui vérifie le travail de celui-ci (verifie_par de son domaine), dans ce projet ou dans tous."""
        for p, e in self.en_service().items():
            if projet and p != projet:
                continue
            for d in e.get("domaines") or []:
                if d.get("agent") == agent and d.get("verifie_par") not in (None, "utilisateur", agent):
                    return d["verifie_par"]
        return None

    def projets_de(self, agent: str) -> list[tuple[str, str]]:
        """(projet, nom) des espaces où l'agent a un domaine."""
        return [(p, e.get("nom") or p) for p, e in self.en_service().items()
                if any(d.get("agent") == agent for d in e.get("domaines") or [])]
