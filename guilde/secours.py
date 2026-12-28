"""Le modèle de secours : qui répond quand l'IA habituelle ne répond plus.

L'utilisateur choisit un secours (Profil › Intelligence) : un autre modèle de ce PC, une IA par clé d'API, ou Claude par l'abonnement.
Sans choix, rien ne change : les demandes attendent le retour du modèle.

Passer d'un modèle de ce PC à une IA en ligne envoie la conversation à l'extérieur. Cela n'arrive donc jamais tout seul :
- par défaut, Flamou demande, conversation par conversation ; l'accord tombe dès que le modèle local répond de nouveau ;
- ou l'utilisateur a coché « Sans me demander » en choisissant ce secours.
Un autre modèle de ce PC ne se lance tout seul que si le moteur de Flamou est en panne : un modèle arrêté l'a peut-être été exprès
(un jeu occupe la carte graphique), et alors c'est un bouton.
"""

from .ia import FOURNISSEURS
from .produit import PRODUIT

ACCORDS = "secours:accords"          # conversations où l'utilisateur a dit oui, jusqu'au retour du modèle local


class Secours:
    def __init__(self, ia, claude, base):
        self.ia, self.claude, self.base = ia, claude, base
        self._essaye = False             # un seul lancement du modèle de secours par panne

    # --- le choix ---------------------------------------------------------------------------

    def config(self) -> dict:
        c = self.ia.config().get("secours")
        c = c if isinstance(c, dict) else {}
        return {"choix": str(c.get("choix") or ""), "sans_demander": c.get("sans_demander") is True}

    def options(self) -> list[dict]:
        actif = self.ia.voulu()
        o = [{"choix": "local:" + m["id"], "nom": m["nom"], "en_ligne": False} for m in self.ia.locaux()
             if m["complet"] and not m["principal"] and not (actif and actif["id"] == m["id"])]
        o += [{"choix": "api:" + f, "nom": x["nom"], "en_ligne": True} for f, x in FOURNISSEURS.items() if self.ia.pret(f)]
        if self.claude.actif():
            o.append({"choix": "claude", "nom": "Claude", "en_ligne": True})
        return o

    def regler(self, choix: str, sans_demander: bool = False) -> dict:
        if choix and choix not in {o["choix"] for o in self.options()}:
            raise ValueError("ce modèle de secours n'est pas prêt : installe-le, ou ajoute d'abord sa clé")
        self.ia._ecrire({**self.ia.config(), "secours": {"choix": choix, "sans_demander": bool(choix and sans_demander)}})
        self.base.ecrire_etat(ACCORDS, None)                  # un accord valait pour l'ancien choix
        return self.etat()

    def nom(self, choix: str | None = None) -> str:
        choix = self.config()["choix"] if choix is None else choix
        if choix.startswith("api:"):
            return FOURNISSEURS.get(choix[4:], {}).get("nom", "")
        if choix.startswith("local:"):
            return next((m["nom"] for m in self.ia.locaux() if m["id"] == choix[6:]), "")
        return "Claude" if choix == "claude" else ""

    def etat(self) -> dict:
        return {**self.config(), "nom": self.nom(), "options": self.options(), "accords": self.accords(), "disponible": bool(self.en_ligne())}

    # --- une IA en ligne prend le relais ------------------------------------------------------

    def en_ligne(self) -> str:
        """L'IA en ligne choisie, si elle peut répondre maintenant (clé, plafond, budget) ; sinon ""."""
        choix = self.config()["choix"]
        if choix.startswith("api:"):
            return choix if choix[4:] in FOURNISSEURS and self.ia.disponible(choix[4:]) else ""
        return choix if choix == "claude" and self.claude.disponible() else ""

    def accords(self) -> list[str]:
        return list(self.base.lire_etat(ACCORDS) or [])

    def accorder(self, fil: str) -> str:
        choix = self.en_ligne()
        if not choix:
            raise ValueError("aucune IA en ligne n'est prête à prendre le relais")
        self.base.ecrire_etat(ACCORDS, sorted({*self.accords(), fil}))
        return self.nom(choix)

    def autorise(self, fil: str) -> bool:
        """L'IA en ligne peut répondre dans cette conversation, avec l'accord de l'utilisateur."""
        # « Ce PC » choisi exprès pour cette conversation : elle n'en sort que si on le lui demande à elle.
        d_office = self.config()["sans_demander"] and self.claude.choix(fil) != "local"
        return (d_office or fil in self.accords()) and bool(self.en_ligne())

    def discuter(self, *args, **options):
        """Même contrat que ClientLLM.discuter. À n'appeler que si autorise()."""
        choix = self.en_ligne()
        if choix == "claude":
            return self.claude.discuter(*args, **options)
        return self.ia.discuter(choix[4:], *args, **options)

    def prevenir(self, local: str) -> str:
        return (f"{local} ne répond pas : {self.nom()} prend le relais. Cette conversation part chez ce fournisseur "
                f"tant que le modèle de ce PC n'est pas revenu ({PRODUIT} y revient tout seul).")

    # --- un autre modèle de ce PC -------------------------------------------------------------

    def a_lancer(self) -> str:
        """Le modèle de ce PC à lancer tout seul : seulement si notre moteur est en panne, et une fois par panne."""
        c = self.config()
        if self._essaye or not c["sans_demander"] or not c["choix"].startswith("local:") or self.ia.moteur.etat != "panne":
            return ""
        self._essaye = True
        return c["choix"][6:]

    def retour(self) -> None:
        """Le modèle local répond de nouveau : les accords tombent."""
        self._essaye = False
        if self.accords():
            self.base.ecrire_etat(ACCORDS, None)

    # --- ce que l'interface propose -----------------------------------------------------------

    def bouton(self) -> dict | None:
        """Le modèle ne répond pas : le bouton qui met le secours en route."""
        choix = self.config()["choix"]
        if choix.startswith("local:"):
            nom = self.nom(choix)
            return {"action": "ci-local", "id": choix[6:], "nom": nom} if nom else None
        return {"action": "secours-accord", "nom": self.nom(choix)} if self.en_ligne() and not self.config()["sans_demander"] else None
