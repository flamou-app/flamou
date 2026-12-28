"""Assemble toutes les pièces de Guilde à partir d'un dossier de données."""

from dataclasses import dataclass
from typing import Callable

from .produit import PRODUIT
from . import emplacement, sauvegarde
from .agent import Moteur
from .base import Base
from .config import Config
from .demandes import Demandes
from .consolidation import consolider
from .equipe import Equipe
from .fiches import charger_agent, installer_modele
from .fils import Fils
from .espaces import Espaces
from .forgeron import Forgeron
from .lecture import Lecture
from .llm import ClientLLM
from .mcp import ServeursMCP
from .projets import Projets
from .renfort import Renfort
from .routines import Routines
from .comptes import Comptes
from .connexions import Connexions
from .modes import ModeLocal
from .claude import Claude
from .ia import IA
from .liaisons import LLMChoisi
from .navigateur import Pont
from .bureau import Bureau
from .telephone import Telephone
from .modele_3d import Modele3D
from .visage_3d import Visage3D
from .forge_outil import ForgeOutil
from .installation import Installations
from .voix import Voix
from .sens import Dictee, Embeddings
from .pieces import Pieces
from .competences import Competences
from .importation import Importation
from .annexes import Annexes
from .trousseau import ouvrir_trousseau
from .memoire import Depot, Souvenirs
from .memoire.lecons import Lecons
from .memoire.carnet import Carnet
from .reglages import Reglages
from .reserve import Reserve
from .retours import RetoursImpression
from .secours import Secours
from .memoire.identite import Identites
from .orchestrateur import Orchestrateur
from .outils import ContexteTour, Outils
from .validations import Validations


@dataclass
class Guilde:
    cfg: Config
    base: Base
    llm: ClientLLM
    souvenirs: Souvenirs
    lecons: Lecons
    depot: Depot
    fils: Fils
    equipe: Equipe
    validations: Validations
    outils: Outils
    moteur: Moteur
    routines: Routines
    importation: Importation | None = None
    mode: ModeLocal | None = None
    claude: Claude | None = None
    connexions: Connexions | None = None
    mises_a_jour: object | None = None      # posé par l'interface (web/mises_a_jour.py) : aucun outil ne l'a

    @property
    def reglages(self) -> Reglages:
        return self.outils.reglages

    @property
    def identites(self) -> Identites:
        return self.outils.identites

    @property
    def carnet(self) -> Carnet:
        return self.outils.carnet

    @property
    def retours(self) -> RetoursImpression:
        return self.outils.retours

    @property
    def ia(self) -> IA | None:
        return self.claude.externes if self.claude else None

    def orchestrateur(self, sur_evenement: Callable[[str, dict], None] | None = None) -> Orchestrateur:
        o = Orchestrateur(self.moteur, consolider=consolider, sur_evenement=sur_evenement, routines=self.routines,
                          importation=self.importation)
        o.mode = self.mode
        o.ia = self.ia
        if self.ia is not None:
            self.ia.moteur.sur_changement = o.modele_change
            self.ia.sur_pret = o.mettre_en_service
        return o

    def executer_valide(self, agent: str, fil: str, outil: str, arguments: str) -> str:
        """Exécute pour de vrai une action que l'utilisateur vient de valider."""
        f = self.fils.obtenir(fil)
        ctx = ContexteTour(agent=charger_agent(self.cfg.donnees, agent), tour=None, fil=f,
                           portees=self.fils.portees(f, agent), externe=self.base.contexte_externe(agent, fil))
        return self.outils.executer(outil, arguments, ctx, valide=True)

    def apres_installation(self, agent: str, fil: str, outil: str, arguments: str | None) -> tuple[str, list]:
        """Un outil vient d'être installé à la demande d'un agent : il l'a tout de suite dans cette conversation, et son appel
        est rejoué (avec ses droits habituels : un outil sensible redemande sa carte)."""
        self.outils._accorder(agent, outil, fil, "installé à ta demande")
        if arguments is None:
            return "", []
        f = self.fils.obtenir(fil)
        ctx = ContexteTour(agent=charger_agent(self.cfg.donnees, agent), tour=None, fil=f,
                           portees=self.fils.portees(f, agent), externe=self.base.contexte_externe(agent, fil))
        resultat = self.outils.executer(outil, arguments, ctx)
        return resultat, list(ctx.pieces_produites)      # les fichiers produits sont joints au message du rejeu, comme pour un appel normal

    def donner_outil_a_tous(self, outil: str) -> None:
        from .capacites import attribuer
        attribuer(self, {"outil": outil, "ajouter": self.equipe.agents()})

    def decider(self, n: int, decision: str, nouveaux_arguments: dict | None = None) -> dict:
        r = self.validations.decider(n, decision, self.executer_valide, nouveaux_arguments)
        self.depot.enregistrer(f"utilisateur : validation V-{n} {r['etat']}")
        return r

    def fermer(self) -> None:
        if self.ia is not None:
            self.ia.attendre_reprise()         # elle lit la base : pas après sa fermeture
        if self.outils.mcp:
            self.outils.mcp.fermer()
        if self.outils.comptes:
            self.outils.comptes.fermer()
        self.llm.fermer()
        self.base.fermer()


def ouvrir(cfg: Config | None = None, llm: ClientLLM | None = None) -> Guilde:
    cfg = cfg or Config.depuis_env()
    espace = emplacement.reconnaitre(cfg.donnees)         # avant « tout effacer », qui vide aussi son trousseau
    fait = sauvegarde.appliquer_demande(cfg.donnees)      # restauration demandée depuis l'interface : avant d'ouvrir quoi que ce soit
    depot = Depot(cfg.donnees)
    depot.initialiser()
    base = Base(cfg.donnees / "guilde.sqlite")
    emplacement.noter(cfg.donnees, espace)
    souvenirs = Souvenirs(cfg.donnees, base)
    souvenirs.reindexer()   # l'index se reconstruit toujours depuis les fichiers (la vérité)
    souvenirs.importer_savoir_depart()
    lecons = Lecons(cfg.donnees)
    fils = Fils(cfg.donnees, base)
    equipe = Equipe(cfg, base, fils)
    validations = Validations(base, equipe)
    trousseau = ouvrir_trousseau(espace)
    mcp = ServeursMCP(cfg.donnees, trousseau)
    if fait and fait.get("effacee"):               # « tout effacer » : les mots de passe aussi
        for cle in trousseau.lister():
            trousseau.retirer(cle)
    ia = IA(cfg.donnees, base, trousseau, cfg.url_llm)
    ia.creer_exemple()
    mode = ModeLocal(cfg, base, ia.script_principal)
    if llm is None:
        llm = LLMChoisi(ClientLLM(cfg.url_llm, lambda: ia.nom_local()), ia.source)
        mode.source = ia.source
    outils = Outils(base, souvenirs, lecons, fils, equipe, validations, mcp, Projets(cfg.donnees),
                    Renfort(cfg.donnees, base))
    outils.forgeron = Forgeron(cfg.donnees, llm, outils.definitions_pour)
    outils.forgeron.outils = outils
    outils.espaces = Espaces(cfg.donnees, fils)
    outils.forgeron.espaces = outils.espaces
    equipe.espaces = outils.espaces
    moteur = Moteur(cfg, base, llm, souvenirs, depot, outils, fils, equipe)
    moteur.reserve = Reserve(ia.reserve, llm)
    moteur.claude = Claude(cfg.donnees, base)
    routines = Routines(cfg.donnees, base, equipe, fils)
    routines.creer_exemple()
    outils.routines = routines
    outils.identites = equipe.identites = Identites(cfg.donnees)
    outils.carnet = Carnet(cfg.donnees)
    outils.retours = RetoursImpression(base, souvenirs, mcp)
    equipe.choix_ia = moteur.claude
    moteur.claude.externes = ia
    moteur.claude.secours = Secours(ia, moteur.claude, base)
    ia.sur_alerte = lambda texte: equipe.prevenir(f"Message de {PRODUIT} : {texte}")
    moteur.nom_local = lambda: ia.nom_local(mode.etat().get("fichier")) or "Le modèle local"
    # Profil « petit modèle » (outils.py) : le fichier du modèle en service (/props, ne le réveille pas) et le dernier
    # contexte connu (gardé même quand le modèle ne répond pas : la liste d'outils ne bouge pas pour rien).
    outils.modele_local = lambda: ((e := mode.etat()).get("fichier") or ia.nom_local(e.get("fichier")), cfg.contexte_local)
    outils.comptes = Comptes(cfg.donnees, trousseau)
    outils.projets.trousseau = trousseau            # jeton GitHub (demandes de fusion)
    outils.demandes = Demandes(outils.projets)
    outils.projets.a_relire = equipe.branche_a_relire
    outils.projets.sur_pr = lambda: outils.demandes.surveiller(force=True)
    outils.comptes.creer_exemple()
    outils.navigateur = Pont(cfg.donnees, base)
    outils.bureau = Bureau(cfg.donnees)
    outils.bureau.modele = llm if isinstance(llm, LLMChoisi) else None
    outils.telephone = Telephone(cfg.donnees, base=base)
    outils.modele_3d = Modele3D(cfg.donnees, ia=ia)
    outils.visage_3d = Visage3D(cfg.donnees, ia=ia)
    outils.forge = ForgeOutil(cfg.donnees, ia=ia)
    outils.voix = Voix(base)
    outils.dictee, outils.embeddings_locaux = Dictee(base), Embeddings(base, ia)
    outils.lecture = Lecture()
    outils.installations = Installations(base, validations, equipe, [m for m in (
        outils.visage_3d.manifeste(), outils.modele_3d.manifeste(), outils.forge.manifeste(), outils.voix.manifeste(), outils.dictee.manifeste(), outils.embeddings_locaux.manifeste(), outils.lecture.manifeste()) if m])
    outils.voix.sur_changement = lambda: outils.installations.enregistrer(outils.voix.manifeste())
    outils.navigateur.creer_exemple()
    outils.navigateur.modele_local = llm if isinstance(llm, LLMChoisi) else None
    annexes = Annexes(cfg.donnees)
    annexes.creer_exemple()
    souvenirs.sens = annexes
    outils.annexes = annexes
    annexes.voix = outils.voix
    annexes.geres = {"transcription": outils.dictee, "embeddings": outils.embeddings_locaux}
    outils.pieces = Pieces(cfg.donnees)
    outils.pieces.lecture = outils.lecture
    outils.pieces.vision = outils.navigateur.decrire
    outils.pieces.vision_longue = lambda image, consigne: outils.navigateur.decrire(image, consigne, au_plus=1500)
    equipe.competences = outils.navigateur.competences = Competences(cfg.donnees)
    outils.navigateur.sur_competence = lambda nom: equipe.prevenir(
        f"Message de {PRODUIT} : compétence « {nom} » apprise. Relis-la dans Profil › Compétences ; "
        f"lance-la en écrivant /{nom} dans une conversation.")
    routines.veilleurs.append(lambda t: outils.demandes.surveiller())
    routines.veilleurs.append(lambda t: outils.comptes.verifier(base, lambda agent, texte: equipe.prevenir(texte, agent), t))
    g = Guilde(cfg, base, llm, souvenirs, lecons, depot, fils, equipe, validations, outils, moteur, routines,
               Importation(cfg.donnees, souvenirs, base), mode, moteur.claude)
    g.connexions = Connexions(g)
    outils.installations.apres_installation = g.apres_installation
    outils.installations.donner_a_tous = g.donner_outil_a_tous
    routines.veilleurs.append(lambda t: g.connexions.verifier())

    def appliquer_acces(agent: str, acces: dict) -> None:
        from .permissions import appliquer_proposition
        appliquer_proposition(g, agent, acces)
    outils.forgeron.appliquer_acces = appliquer_acces

    def donner_fichiers(agent: str) -> None:
        from .permissions import regler_famille
        if agent in g.equipe.agents() and "fichiers" not in g.outils.familles(agent):
            regler_famille(g, agent, "fichiers", True)      # l'espace du projet se lit avec les outils du dossier partagé
    outils.espaces.donner_fichiers = donner_fichiers
    return g


def se_presenter(g: Guilde, nom: str, adresse: str = "tu", pronoms: str = "") -> dict:
    u = g.reglages.regler_utilisateur(nom, adresse, pronoms)
    g.depot.enregistrer("utilisateur : nom et façon de s'adresser")
    return u


def initialiser(g: Guilde, modele: str = "majordome") -> None:
    installer_modele(g.cfg.donnees, modele)
    profil = g.cfg.donnees / "moi" / "profil.md"
    if not profil.exists():
        profil.parent.mkdir(parents=True, exist_ok=True)
        profil.write_text("", encoding="utf-8")
    g.depot.enregistrer(f"installation de l'agent {modele}")
