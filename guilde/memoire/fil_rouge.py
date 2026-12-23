"""Fil rouge : l'état structuré d'un travail (objectif, plan, décisions, prochaine action).

Il n'est jamais résumé. L'agent le met à jour par petites opérations (outil maj_fil_rouge),
qui restent dans l'historique ; sa version complète est réécrite à chaque compactage.
"""

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from ..fichiers import ecrire_atomique, maintenant


@dataclass
class FilRouge:
    objectif: str = ""
    plan: list = field(default_factory=list)            # [{"texte", "fait"}]
    avancement: str = ""
    decisions: list = field(default_factory=list)       # [{"id", "texte", "date", "perimee"}]
    questions: list = field(default_factory=list)       # [{"id", "texte", "resolue"}]
    prochaine_action: str = ""
    maj_le: str = ""

    @classmethod
    def charger(cls, chemin: Path) -> "FilRouge":
        if not chemin.exists():
            return cls()
        d = yaml.safe_load(chemin.read_text(encoding="utf-8")) or {}
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    def enregistrer(self, chemin: Path) -> None:
        ecrire_atomique(chemin, yaml.safe_dump(asdict(self), allow_unicode=True, sort_keys=False))

    @staticmethod
    def _nettoyer(t) -> str:
        """Retire ce que le modèle recopie de l'affichage : « d2 (2026-12-06) », « q1: », « 3. »."""
        t = str(t).strip()
        while True:
            u = re.sub(r"^(?:[dq]\d+|\d+[.)])\s*(?:\(\d{4}-\d{2}-\d{2}\))?\s*[:.)-]?\s*", "", t)
            if u == t:
                return t
            t = u

    def _prochain_id(self, prefixe: str, liste: list) -> str:
        n = max([int(x["id"][1:]) for x in liste if x["id"][1:].isdigit()] + [0]) + 1
        return f"{prefixe}{n}"

    def appliquer(self, ops: dict) -> list[str]:
        """Applique des opérations ; renvoie la liste lisible des changements."""
        ch = []
        for cle in ("objectif", "avancement", "prochaine_action"):
            v = (ops.get(cle) or "").strip()
            if v and v != getattr(self, cle):
                setattr(self, cle, v)
                ch.append(f"{cle} : {v}")
        nouveau_plan = [self._nettoyer(t) for t in ops.get("remplacer_plan") or [] if self._nettoyer(t)]
        if nouveau_plan:
            self.plan = [{"texte": t, "fait": False} for t in nouveau_plan]
            ch.append(f"plan remplacé ({len(nouveau_plan)} étapes)")
        for t in ops.get("ajouter_etapes") or []:
            if self._nettoyer(t):
                self.plan.append({"texte": self._nettoyer(t), "fait": False})
                ch.append(f"étape {len(self.plan)} ajoutée : {self._nettoyer(t)}")
        for n in ops.get("etapes_faites") or []:
            try:
                i = int(n) - 1
            except (TypeError, ValueError):
                continue
            if 0 <= i < len(self.plan) and not self.plan[i]["fait"]:
                self.plan[i]["fait"] = True
                ch.append(f"étape {i + 1} faite")
        for t in ops.get("ajouter_decisions") or []:
            if self._nettoyer(t):
                d = {"id": self._prochain_id("d", self.decisions), "texte": self._nettoyer(t),
                     "date": maintenant()[:10], "perimee": False}
                self.decisions.append(d)
                ch.append(f"décision {d['id']} : {d['texte']}")
        for i in ops.get("perimer_decisions") or []:
            for d in self.decisions:
                if d["id"] == i and not d["perimee"]:
                    d["perimee"] = True
                    ch.append(f"décision {i} périmée")
        for t in ops.get("ajouter_questions") or []:
            if self._nettoyer(t):
                q = {"id": self._prochain_id("q", self.questions), "texte": self._nettoyer(t), "resolue": False}
                self.questions.append(q)
                ch.append(f"question {q['id']} : {q['texte']}")
        for i in ops.get("questions_resolues") or []:
            for q in self.questions:
                if q["id"] == i and not q["resolue"]:
                    q["resolue"] = True
                    ch.append(f"question {i} résolue")
        if ch:
            self.maj_le = maintenant()
        return ch

    def decisions_actives(self) -> list:
        return [d for d in self.decisions if not d["perimee"]]

    def questions_ouvertes(self) -> list:
        return [q for q in self.questions if not q["resolue"]]

    def rendu(self) -> str:
        """Version complète, compacte et lisible, placée au début de chaque époque."""
        l = [f"Objectif : {self.objectif or '(aucun pour l’instant)'}"]
        if self.plan:
            l.append("Plan :")
            l += [f"  {i}. [{'x' if e['fait'] else ' '}] {e['texte']}" for i, e in enumerate(self.plan, 1)]
        if self.avancement:
            l.append(f"Avancement : {self.avancement}")
        actives = self.decisions_actives()
        if actives:
            l.append("Décisions prises :")
            l += [f"  {d['id']} ({d['date']}) {d['texte']}" for d in actives]
        ouvertes = self.questions_ouvertes()
        if ouvertes:
            l.append("Questions ouvertes :")
            l += [f"  {q['id']} {q['texte']}" for q in ouvertes]
        l.append(f"Prochaine action : {self.prochaine_action or '(à définir)'}")
        return "\n".join(l)
