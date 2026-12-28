"""Capacités : vue grand public des familles d'outils et attribution aux agents.

Expose des libellés simples et une courte phrase claire par famille et par outil,
et permet d'activer ou retirer des familles ou des outils individuels sur un ou plusieurs agents.
"""

from . import i18n, permissions
from .outils import EFFET_EXTERNE, ENGAGEANTS, FAMILLE_DE, FAMILLES, SOCLE, TOUJOURS
from .validations import JAMAIS_TOUJOURS, SENSIBLES

# Ordre d'affichage : les 12 familles attribuables d'abord, puis les 3 toujours actives.
ORDRE_FAMILLES: tuple[str, ...] = (
    "fichiers",
    "mail",
    "agenda",
    "navigateur",
    "systeme",
    "bureau",
    "telephone",
    "code",
    "applications",
    "3d",
    "relecture",
    "forgeron",
    "memoire",
    "equipe",
    "aide",
)

# Outils qui demandent une validation ou peuvent déclencher une confirmation selon le contexte.
OUTILS_SENSIBLES: frozenset[str] = frozenset(
    SENSIBLES
    | (JAMAIS_TOUJOURS & set(FAMILLE_DE))
    | ENGAGEANTS
    | EFFET_EXTERNE
    | {"utiliser_outil", "bureau_agir"}
)

# (nom grand public, courte phrase concrète) pour chaque famille.
DESCRIPTIONS_FAMILLES: dict[str, tuple[str, str]] = {
    "fichiers": (
        "Dossier partagé",
        "Lire, créer, modifier et ranger des documents dans le dossier commun.",
    ),
    "mail": (
        "E-mails",
        "Rechercher, lire, trier, préparer et envoyer des e-mails.",
    ),
    "agenda": (
        "Agenda Google",
        "Voir, ajouter, déplacer et supprimer des rendez-vous dans Google Agenda.",
    ),
    "navigateur": (
        "Web et navigateur",
        "Rechercher sur Internet, lire des pages et interagir dans Chrome.",
    ),
    "systeme": (
        "PC et terminal",
        "Consulter des fichiers autorisés du PC, ouvrir des liens et lancer des commandes.",
    ),
    "bureau": (
        "Applications du PC",
        "Observer l'écran, montrer où cliquer et agir dans les logiciels ouverts.",
    ),
    "telephone": (
        "Téléphone Android",
        "Lire l'écran du téléphone et y effectuer des actions avec ton accord.",
    ),
    "code": (
        "Projets de code",
        "Lire, modifier, tester et versionner du code dans des dépôts Git.",
    ),
    "applications": (
        "Applications connectées",
        "Découvrir et utiliser les outils des logiciels externes reliés à Flamou.",
    ),
    "3d": (
        "Modélisation 3D",
        "Générer des modèles 3D en local et suivre les pièces imprimées.",
    ),
    "relecture": (
        "Relecture",
        "Relire et valider le travail terminé d'un autre agent.",
    ),
    "forgeron": (
        "Forgeron",
        "Créer, tester, comparer et installer de nouveaux agents sur mesure.",
    ),
    "memoire": (
        "Mémoire",
        "Retenir tes préférences, garder des notes et retrouver les échanges passés.",
    ),
    "equipe": (
        "Travail en équipe",
        "Collaborer entre agents, déléguer des tâches et te tenir informé.",
    ),
    "aide": (
        "Aide et demandes d'outils",
        "Consulter le mode d'emploi d'un outil ou te demander une nouvelle capacité.",
    ),
}

# (nom grand public, courte phrase concrète) pour chacun des 85 outils enregistrés.
DESCRIPTIONS_OUTILS: dict[str, tuple[str, str]] = {
    # --- memoire ---
    "chercher_souvenirs": (
        "Chercher dans la mémoire",
        "Retrouver tes préférences, tes habitudes et les informations déjà apprises.",
    ),
    "noter_souvenir": (
        "Noter un souvenir",
        "Mémoriser durablement une information utile sur toi ou sur un projet.",
    ),
    "corriger_souvenir": (
        "Corriger un souvenir",
        "Mettre à jour une information enregistrée devenue inexacte.",
    ),
    "marquer_perime": (
        "Marquer un souvenir périmé",
        "Indiquer qu'une ancienne information n'est plus d'actualité sans l'effacer.",
    ),
    "oublier_souvenir": (
        "Oublier un souvenir",
        "Supprimer définitivement un souvenir quand tu le demandes.",
    ),
    "chercher_conversations": (
        "Chercher dans l'historique",
        "Retrouver un passage précis dans les conversations précédentes.",
    ),
    "maj_fil_rouge": (
        "Mettre à jour le fil rouge",
        "Actualiser l'objectif, le plan et les décisions de la discussion en cours.",
    ),
    "proposer_lecon": (
        "Proposer une leçon",
        "Suggérer une nouvelle règle à retenir après une correction de ta part.",
    ),
    "proposer_identite": (
        "Proposer une évolution de profil",
        "Suggérer un ajustement à la façon de travailler de l'agent.",
    ),
    "carnet": (
        "Carnet de notes",
        "Prendre, consulter ou ranger des notes de travail, pistes et brouillons.",
    ),
    "ecrire_compactage": (
        "Résumer une conversation",
        "Synthétiser une longue discussion pour garder l'essentiel en mémoire.",
    ),
    # --- equipe ---
    "annuaire": (
        "Annuaire de l'équipe",
        "Consulter la liste des agents disponibles et leurs spécialités.",
    ),
    "consulter_collegue": (
        "Consulter un collègue",
        "Lire les notes et le savoir d'un autre agent sans le déranger.",
    ),
    "tableau": (
        "Tableau du projet",
        "Voir l'objectif, le plan et l'avancement de toutes les tâches d'un projet.",
    ),
    "deleguer": (
        "Déléguer une tâche",
        "Confier une tâche à l'agent le plus qualifié pour la réaliser.",
    ),
    "passer_la_main": (
        "Passer la main",
        "Transmettre une tâche terminée ou prête pour la suite à un autre agent.",
    ),
    "maj_tache": (
        "Mettre à jour une tâche",
        "Signaler l'avancement ou un blocage sur une tâche en cours.",
    ),
    "prevenir_utilisateur": (
        "Te prévenir",
        "T'envoyer un message pour un point important, une question ou une décision.",
    ),
    "reagir": (
        "Réagir par emoji",
        "Poser ou retirer un emoji de réaction sous un message au lieu d'écrire une réponse inutile.",
    ),
    "rappel": (
        "Rappels",
        "Te rappeler quelque chose à l'heure dite, ou confier un travail à un agent à ce moment-là.",
    ),
    "ecrire_a": (
        "Écrire à un autre agent",
        "Poser une question privée à un collègue pour avancer plus vite.",
    ),
    "piece_lire": (
        "Lire une pièce jointe",
        "Consulter la suite d'un document, PDF ou image que tu as envoyé.",
    ),
    "relire_resultat": (
        "Relire un résultat complet",
        "Afficher en entier un ancien résultat d'outil qui avait été raccourci.",
    ),
    # --- aide ---
    "demander_outil": (
        "Demander une capacité",
        "Te proposer d'accorder un nouvel outil nécessaire pour finir sa mission.",
    ),
    "aide_outil": (
        "Mode d'emploi d'un outil",
        "Consulter les explications et exemples d'utilisation d'un outil.",
    ),
    # --- relecture ---
    "relire": (
        "Rendre un verdict de relecture",
        "Valider le travail d'un collègue ou lui demander des corrections précises.",
    ),
    # --- fichiers ---
    "lister_fichiers": (
        "Lister le dossier partagé",
        "Voir les documents présents dans le dossier commun du salon ou du projet.",
    ),
    "lire_fichier": (
        "Lire un document partagé",
        "Ouvrir et lire le contenu d'un fichier du dossier partagé.",
    ),
    "ecrire_fichier": (
        "Créer ou modifier un document",
        "Enregistrer un texte, une note ou un livrable dans le dossier partagé.",
    ),
    "supprimer_fichier": (
        "Supprimer un document",
        "Retirer un fichier du dossier partagé après ta validation.",
    ),
    "calculer": (
        "Calculer",
        "Faire un calcul exact, sur des nombres, des dates ou les colonnes d'un tableau.",
    ),
    "creer_document": (
        "Créer un Word, un Excel ou un PDF",
        "Fabriquer un document prêt à envoyer et le joindre à sa réponse.",
    ),
    "remplir_pdf": (
        "Remplir un formulaire PDF",
        "Compléter une copie du formulaire avec tes réponses, sans jamais signer.",
    ),
    "transcrire": (
        "Transcrire un enregistrement",
        "Mettre par écrit une réunion, un message vocal ou une vidéo, sur ton PC.",
    ),
    "lire_image": (
        "Lire une image ou un scan",
        "Retrouver un texte ou répondre à une question sur une photo ou une page scannée.",
    ),
    # --- applications ---
    "outils_externes": (
        "Lister les outils connectés",
        "Découvrir les applications externes reliées et leurs actions disponibles.",
    ),
    "utiliser_outil": (
        "Lancer un outil connecté",
        "Exécuter une action dans une application externe ou un outil rangé.",
    ),
    # --- 3d ---
    "modeler_3d_local": (
        "Créer un modèle 3D local",
        "Générer un objet 3D éditable sur ton PC grâce à l'IA locale dédiée.",
    ),
    "visage_en_3d": (
        "Transformer un visage en tête 3D",
        "Transformer une photo ou une vidéo de visage en tête 3D, avec ses expressions, sur ton PC.",
    ),
    "pieces_imprimees": (
        "Journal des pièces imprimées",
        "Suivre les impressions 3D réalisées, leurs réglages et leur résultat.",
    ),
    # --- code ---
    "projet_ajouter": (
        "Connecter un dépôt de code",
        "Relier un projet Git présent sur ton PC pour y travailler en copie séparée.",
    ),
    "projet_lister": (
        "Explorer un projet de code",
        "Lister les fichiers d'un dépôt pour comprendre son organisation.",
    ),
    "projet_lire": (
        "Lire un fichier de code",
        "Afficher le contenu numéroté d'un fichier source dans le dépôt.",
    ),
    "projet_chercher": (
        "Chercher dans le code",
        "Repérer rapidement un mot ou un symbole dans tous les fichiers du projet.",
    ),
    "projet_modifier": (
        "Modifier un passage de code",
        "Remplacer une portion précise d'un fichier du dépôt.",
    ),
    "projet_ecrire": (
        "Créer ou remplacer un fichier",
        "Écrire un nouveau fichier source ou mettre à jour un fichier existant.",
    ),
    "projet_commande": (
        "Exécuter une commande projet",
        "Lancer des tests, scripts ou vérifications dans la copie du dépôt.",
    ),
    "projet_sujet": (
        "Créer une branche",
        "Ouvrir une nouvelle branche de travail propre pour un changement.",
    ),
    "projet_commit": (
        "Enregistrer un commit",
        "Sauvegarder les modifications locales sur la branche de travail.",
    ),
    "projet_pr": (
        "Ouvrir une demande de fusion",
        "Publier la branche sur GitHub et proposer une Pull Request.",
    ),
    "demander_claude": (
        "Appeler le renfort Claude",
        "Solliciter un renfort spécialisé sur un gros chantier de code si activé.",
    ),
    # --- mail ---
    "mail_chercher": (
        "Rechercher des e-mails",
        "Trouver des messages par expéditeur, mot-clé, date ou état de lecture.",
    ),
    "mail_lire": (
        "Lire un e-mail",
        "Afficher le contenu complet d'un message reçu ou envoyé.",
    ),
    "mail_trier": (
        "Trier un e-mail",
        "Classer un message avec des libellés ou l'archiver sans le supprimer.",
    ),
    "mail_brouillon": (
        "Préparer un brouillon",
        "Rédiger une réponse ou un nouvel e-mail sans l'envoyer tout de suite.",
    ),
    "mail_envoyer": (
        "Envoyer un e-mail",
        "Expédier un message avec ou sans pièces jointes après ta validation.",
    ),
    "mail_corbeille": (
        "Mettre un e-mail à la corbeille",
        "Déplacer un message vers la corbeille après ta validation.",
    ),
    # --- agenda ---
    "agenda_chercher": (
        "Voir les rendez-vous",
        "Lister les rendez-vous de l'agenda entre deux dates, ou chercher un mot.",
    ),
    "agenda_lire": (
        "Lire un rendez-vous",
        "Afficher tous les détails d'un rendez-vous : lieu, description, invités.",
    ),
    "agenda_libre": (
        "Trouver un créneau libre",
        "Voir les moments occupés pour proposer une heure libre.",
    ),
    "agenda_ajouter": (
        "Ajouter un rendez-vous",
        "Créer un rendez-vous dans l'agenda, sans envoyer d'invitation.",
    ),
    "agenda_modifier": (
        "Modifier un rendez-vous",
        "Changer l'heure, le titre ou le lieu d'un rendez-vous après ta validation.",
    ),
    "agenda_supprimer": (
        "Supprimer un rendez-vous",
        "Retirer un rendez-vous de l'agenda après ta validation.",
    ),
    # --- navigateur ---
    "web_chercher": (
        "Rechercher sur le web",
        "Effectuer une recherche rapide sur Internet et récupérer les résultats.",
    ),
    "web_lire": (
        "Lire une page web",
        "Récupérer rapidement le texte d'une page publique ou d'une API.",
    ),
    "nav_onglets": (
        "Lister les onglets Chrome",
        "Voir les onglets ouverts dans le navigateur et retrouver celui utile.",
    ),
    "nav_ouvrir": (
        "Ouvrir un onglet Chrome",
        "Charger une adresse web dans un nouvel onglet dédié à l'agent.",
    ),
    "nav_lire": (
        "Lire un onglet Chrome",
        "Analyser le texte et les boutons visibles d'une page ouverte.",
    ),
    "nav_cliquer": (
        "Cliquer dans Chrome",
        "Appuyer sur un lien ou un bouton précis dans un onglet ouvert.",
    ),
    "nav_ecrire": (
        "Saisir du texte dans Chrome",
        "Remplir un champ de formulaire ou une barre de recherche sur une page.",
    ),
    "nav_envoyer_message": (
        "Envoyer un message sur un site",
        "Rédiger et envoyer un message sur une messagerie web avec contrôle.",
    ),
    "nav_choisir": (
        "Choisir dans un menu déroulant",
        "Sélectionner une option dans une liste d'une page web.",
    ),
    "nav_defiler": (
        "Faire défiler une page",
        "Descendre ou remonter dans un onglet pour voir la suite du contenu.",
    ),
    "nav_aller": (
        "Naviguer dans un onglet",
        "Ouvrir une nouvelle adresse ou revenir en arrière dans l'onglet actif.",
    ),
    "nav_voir": (
        "Observer une page à l'image",
        "Faire décrire visuellement un onglet quand le texte seul ne suffit pas.",
    ),
    "competences": (
        "Lister les compétences",
        "Consulter les manipulations montrées dans Chrome et les méthodes que tu as ajoutées.",
    ),
    "competence_lire": (
        "Lire une compétence",
        "Suivre une manipulation enregistrée ou une méthode écrite que tu as relue.",
    ),
    "nav_fermer": (
        "Fermer un onglet Chrome",
        "Refermer proprement un onglet ouvert par l'agent.",
    ),
    # --- forgeron ---
    "forge_lire": (
        "Inspecter la fiche d'un agent",
        "Consulter la version en service, le brouillon et les tests d'un agent.",
    ),
    "forge_brouillon": (
        "Préparer un brouillon d'agent",
        "Rédiger la fiche, les réglages et les cas de test d'un nouvel agent.",
    ),
    "forge_tester": (
        "Tester un brouillon au banc",
        "Vérifier automatiquement le comportement d'un brouillon sur des cas réels.",
    ),
    "forge_comparer": (
        "Comparer avant et après",
        "Mesurer les progrès entre la version actuelle d'un agent et son brouillon.",
    ),
    "forge_installer": (
        "Installer un agent",
        "Mettre en service un brouillon validé après ton accord.",
    ),
    "forge_espace": (
        "Préparer un espace de projet",
        "Créer le bureau commun et les dossiers d'une équipe d'agents.",
    ),
    # --- systeme ---
    "terminal": (
        "Lancer une commande terminal",
        "Exécuter une commande dans un espace protégé sur le PC.",
    ),
    "pc_chercher": (
        "Chercher des fichiers sur le PC",
        "Trouver un fichier par son nom ou son texte, même dans un PDF, un Word ou un Excel.",
    ),
    "pc_lister": (
        "Lister un dossier du PC",
        "Afficher les fichiers et sous-dossiers d'un dossier autorisé.",
    ),
    "pc_deplacer": (
        "Déplacer ou renommer sur le PC",
        "Ranger ou renommer un fichier dans les dossiers autorisés en écriture.",
    ),
    "pc_lire": (
        "Lire un fichier du PC",
        "Consulter un texte, un tableur, un Word ou un PDF d'un dossier autorisé.",
    ),
    "pc_ecrire": (
        "Écrire un fichier sur le PC",
        "Créer ou mettre à jour un document dans un dossier autorisé en écriture.",
    ),
    "pc_presse_papiers": (
        "Lire ou copier le presse-papiers",
        "Récupérer ou placer du texte dans le presse-papiers du PC.",
    ),
    "ouvrir_sur_pc": (
        "Ouvrir un lien ou fichier",
        "Lancer un site web ou un document autorisé dans ton application par défaut.",
    ),
    # --- bureau ---
    "bureau_lire": (
        "Lire une application ouverte",
        "Lister les fenêtres ouvertes sur le PC et les éléments visibles à l'écran.",
    ),
    "bureau_voir": (
        "Regarder l'écran du PC",
        "Analyser visuellement l'écran pour comprendre ce qui y est affiché.",
    ),
    "bureau_agir": (
        "Agir dans une application du PC",
        "Cliquer ou saisir du texte dans un logiciel ouvert selon le mode autorisé.",
    ),
    "bureau_guider": (
        "Guider sur l'écran",
        "Afficher un repère visuel pour te montrer où cliquer sans agir à ta place.",
    ),
    # --- telephone ---
    "telephone_lire": (
        "Lire l'écran du téléphone",
        "Analyser les textes et boutons visibles sur ton téléphone Android.",
    ),
    "telephone_voir": (
        "Regarder l'écran du téléphone",
        "Décrire visuellement l'écran du téléphone quand la lecture ne suffit pas.",
    ),
    "telephone_agir": (
        "Agir sur le téléphone",
        "Appuyer, faire défiler ou saisir du texte sur ton téléphone avec ton accord.",
    ),
}


def est_sensible_outil(nom: str) -> bool:
    return nom in OUTILS_SENSIBLES


def est_sensible_famille(famille: str) -> bool:
    return any(est_sensible_outil(n) for n in FAMILLES.get(famille, ()))


def _ordre_familles() -> list[str]:
    vues = [f for f in ORDRE_FAMILLES if f in FAMILLES]
    restantes = [f for f in FAMILLES if f not in vues]
    attribuables = [f for f in restantes if f not in TOUJOURS]
    toujours = [f for f in restantes if f in TOUJOURS]
    return [f for f in vues if f not in TOUJOURS] + attribuables + [f for f in vues if f in TOUJOURS] + toujours


def _verifier_agent(g, agent: str) -> str:
    if not isinstance(agent, str) or agent not in g.equipe.agents():
        raise KeyError(f"agent inconnu : {agent}")
    return agent


def _verifier_famille(famille: str) -> str:
    if not isinstance(famille, str) or famille not in FAMILLES:
        raise ValueError(f"famille inconnue : {famille}")
    return famille


def _verifier_outil(outil: str) -> str:
    if not isinstance(outil, str) or outil not in FAMILLE_DE:
        raise ValueError(f"outil inconnu : {outil}")
    return outil


def _verifier_liste_str(valeur, nom_champ: str) -> list[str]:
    if not isinstance(valeur, list) or not all(isinstance(x, str) and x.strip() for x in valeur):
        raise ValueError(f"le champ « {nom_champ} » doit être une liste de textes")
    return list(dict.fromkeys(valeur))


def _outils_actifs(g, agent: str) -> set[str]:
    """Outils de FAMILLE_DE actuellement actifs pour cet agent (familles + ajouts - retraits, socle garanti)."""
    familles = set(g.outils.familles(agent))
    retires, ajoutes = g.outils.choix(agent)
    return {
        n
        for n in FAMILLE_DE
        if n in SOCLE
        or (FAMILLE_DE[n] in familles and n not in retires)
        or (n in ajoutes and n not in retires)
    }


def _familles_actives(g, agent: str) -> list[str]:
    fams = set(g.outils.familles(agent))
    return [f for f in _ordre_familles() if f in fams]


def _appliquer_famille_agent(g, agent: str, famille: str, actif: bool) -> None:
    if not actif and famille in TOUJOURS:
        raise ValueError(f"la capacité « {famille} » est toujours active et ne peut pas être retirée")
    actuelles = [f for f in g.outils.familles(agent) if f not in TOUJOURS]
    if famille not in TOUJOURS:
        voulues = [f for f in FAMILLES if f not in TOUJOURS and (f == famille and actif or f != famille and f in actuelles)]
        permissions._ecrire_familles(g, agent, voulues)
    retires, ajoutes = g.outils.choix(agent)
    outils_fam = set(FAMILLES[famille])
    n_retires = {k: v for k, v in retires.items() if k not in outils_fam}
    n_ajoutes = {k: v for k, v in ajoutes.items() if k not in outils_fam}
    if n_retires != retires or n_ajoutes != ajoutes:
        g.outils.ecrire_choix(agent, n_retires, n_ajoutes)


def _appliquer_outil_agent(g, agent: str, outil: str, actif: bool) -> None:
    fam = FAMILLE_DE[outil]
    if not actif and (outil in SOCLE or fam in TOUJOURS):
        raise ValueError(f"l'outil « {outil} » fait partie d'une capacité toujours active et ne peut pas être retiré")

    actuelles = [f for f in g.outils.familles(agent) if f not in TOUJOURS]
    retires, ajoutes = g.outils.choix(agent)
    retires, ajoutes = dict(retires), dict(ajoutes)
    fam_active = fam in TOUJOURS or fam in actuelles

    if actif:
        retires.pop(outil, None)
        if not fam_active:
            ajoutes[outil] = "activé dans Capacités"
    else:
        ajoutes.pop(outil, None)
        if fam_active:
            retires[outil] = "retiré dans Capacités"

    # Promotion / rétrogradation propre si tous ou aucun outil de la famille attribuable sont actifs.
    familles_apres = list(actuelles)
    if fam not in TOUJOURS:
        outils_fam = FAMILLES[fam]
        actifs_fam = {
            o for o in outils_fam
            if (fam_active and o not in retires) or (o in ajoutes and o not in retires)
        }
        if len(actifs_fam) == len(outils_fam):
            if fam not in familles_apres:
                familles_apres = [f for f in FAMILLES if f not in TOUJOURS and (f in familles_apres or f == fam)]
            for o in outils_fam:
                retires.pop(o, None)
                ajoutes.pop(o, None)
        elif len(actifs_fam) == 0:
            familles_apres = [f for f in familles_apres if f != fam]
            for o in outils_fam:
                retires.pop(o, None)
                ajoutes.pop(o, None)

    if familles_apres != actuelles:
        permissions._ecrire_familles(g, agent, familles_apres)
    g.outils.ecrire_choix(agent, retires, ajoutes)


def lister(g) -> dict:
    """Catalogue complet des capacités (familles + outils) et agents qui les possèdent."""
    lg = g.reglages.langue()
    dire = lambda genre, ident, champ, defaut: i18n.t(f"cap.{genre}.{ident}.{champ}", lg) if f"cap.{genre}.{ident}.{champ}" in i18n.charger_locale("fr") else defaut
    tous_agents = g.equipe.agents()
    fams_par_agent = {a: set(g.outils.familles(a)) for a in tous_agents}
    outils_par_agent = {a: _outils_actifs(g, a) for a in tous_agents}

    familles_out = []
    for fam in _ordre_familles():
        nom_fam, resume_fam = DESCRIPTIONS_FAMILLES.get(fam, (fam, ""))
        outils_out = []
        for o in FAMILLES[fam]:
            nom_o, resume_o = DESCRIPTIONS_OUTILS.get(o, (o, ""))
            outils_out.append({
                "id": o,
                "nom": dire("outil", o, "nom", nom_o),
                "resume": dire("outil", o, "resume", resume_o),
                "sensible": est_sensible_outil(o),
                "agents": [a for a in tous_agents if o in outils_par_agent[a]],
            })
        familles_out.append({
            "id": fam,
            "nom": dire("famille", fam, "nom", nom_fam),
            "resume": dire("famille", fam, "resume", resume_fam),
            "toujours_active": fam in TOUJOURS,
            "sensible": est_sensible_famille(fam),
            "agents": [a for a in tous_agents if fam in fams_par_agent[a]],
            "outils": outils_out,
        })
    return {"familles": familles_out}


def attribuer(g, corps: object) -> dict:
    """Attribue ou retire une famille ou un outil sur plusieurs agents d'un coup."""
    if not isinstance(corps, dict):
        raise ValueError("corps JSON attendu sous forme d'objet")

    famille = corps.get("famille")
    outil = corps.get("outil")
    if famille is None and outil is None:
        raise ValueError("précise « famille » ou « outil »")
    if famille is not None:
        famille = _verifier_famille(famille)
    if outil is not None:
        outil = _verifier_outil(outil)
        if famille is not None and FAMILLE_DE[outil] != famille:
            raise ValueError(f"l'outil « {outil} » n'appartient pas à la famille « {famille} »")
        famille = FAMILLE_DE[outil]

    a_agents = "agents" in corps and corps["agents"] is not None
    a_ajouter = "ajouter" in corps and corps["ajouter"] is not None
    a_retirer = "retirer" in corps and corps["retirer"] is not None
    if not (a_agents or a_ajouter or a_retirer):
        raise ValueError("précise « agents », « ajouter » ou « retirer »")
    if a_agents and (a_ajouter or a_retirer):
        raise ValueError("utilise soit « agents », soit « ajouter » / « retirer », pas les deux ensemble")

    tous_agents = g.equipe.agents()
    if a_agents:
        cibles = [_verifier_agent(g, a) for a in _verifier_liste_str(corps["agents"], "agents")]
        cibles_set = set(cibles)
        a_activer = [a for a in tous_agents if a in cibles_set]
        a_desactiver = [a for a in tous_agents if a not in cibles_set]
    else:
        a_activer = [_verifier_agent(g, a) for a in _verifier_liste_str(corps["ajouter"], "ajouter")] if a_ajouter else []
        a_desactiver = [_verifier_agent(g, a) for a in _verifier_liste_str(corps["retirer"], "retirer")] if a_retirer else []

    if outil is not None:
        if a_desactiver and (outil in SOCLE or famille in TOUJOURS):
            raise ValueError(f"l'outil « {outil} » fait partie d'une capacité toujours active et ne peut pas être retiré")
        for a in a_activer:
            _appliquer_outil_agent(g, a, outil, True)
        for a in a_desactiver:
            _appliquer_outil_agent(g, a, outil, False)
        agents_apres = [a for a in tous_agents if outil in _outils_actifs(g, a)]
        g.depot.enregistrer(f"utilisateur : capacité outil {outil} mise à jour")
    else:
        if a_desactiver and famille in TOUJOURS:
            raise ValueError(f"la capacité « {famille} » est toujours active et ne peut pas être retirée")
        for a in a_activer:
            _appliquer_famille_agent(g, a, famille, True)
        for a in a_desactiver:
            _appliquer_famille_agent(g, a, famille, False)
        agents_apres = [a for a in tous_agents if famille in g.outils.familles(a)]
        g.depot.enregistrer(f"utilisateur : capacité {famille} mise à jour")

    return {"ok": True, "famille": famille, "outil": outil, "agents": agents_apres}


def regler_agent(g, agent: str, corps: object) -> dict:
    """Met à jour les familles et/ou outils individuels d'un agent précis."""
    agent = _verifier_agent(g, agent)
    if not isinstance(corps, dict):
        raise ValueError("corps JSON attendu sous forme d'objet")

    cles_connues = ("familles", "ajouter", "retirer", "outils", "ajouter_outils", "retirer_outils")
    presentes = [k for k in cles_connues if k in corps and corps[k] is not None]
    if not presentes:
        raise ValueError("précise au moins un champ : familles, ajouter, retirer, outils, ajouter_outils ou retirer_outils")
    if "familles" in presentes and ("ajouter" in presentes or "retirer" in presentes):
        raise ValueError("utilise soit « familles », soit « ajouter » / « retirer »")
    if "outils" in presentes and ("ajouter_outils" in presentes or "retirer_outils" in presentes):
        raise ValueError("utilise soit « outils », soit « ajouter_outils » / « retirer_outils »")

    # 1. Validation complète avant toute écriture sur disque.
    fams_remplacer = [_verifier_famille(f) for f in _verifier_liste_str(corps["familles"], "familles")] if "familles" in presentes else None
    fams_ajouter = [_verifier_famille(f) for f in _verifier_liste_str(corps["ajouter"], "ajouter")] if "ajouter" in presentes else []
    fams_retirer = [_verifier_famille(f) for f in _verifier_liste_str(corps["retirer"], "retirer")] if "retirer" in presentes else []
    outils_remplacer = [_verifier_outil(o) for o in _verifier_liste_str(corps["outils"], "outils")] if "outils" in presentes else None
    outils_ajouter = [_verifier_outil(o) for o in _verifier_liste_str(corps["ajouter_outils"], "ajouter_outils")] if "ajouter_outils" in presentes else []
    outils_retirer = [_verifier_outil(o) for o in _verifier_liste_str(corps["retirer_outils"], "retirer_outils")] if "retirer_outils" in presentes else []

    for f in fams_retirer:
        if f in TOUJOURS:
            raise ValueError(f"la capacité « {f} » est toujours active et ne peut pas être retirée")
    for o in outils_retirer:
        if o in SOCLE or FAMILLE_DE[o] in TOUJOURS:
            raise ValueError(f"l'outil « {o} » fait partie d'une capacité toujours active et ne peut pas être retiré")

    # 2. Application des familles.
    if fams_remplacer is not None:
        voulues_set = set(fams_remplacer)
        for f in FAMILLES:
            if f in TOUJOURS:
                continue
            _appliquer_famille_agent(g, agent, f, f in voulues_set)
    else:
        for f in fams_ajouter:
            _appliquer_famille_agent(g, agent, f, True)
        for f in fams_retirer:
            _appliquer_famille_agent(g, agent, f, False)

    # 3. Application des outils individuels.
    if outils_remplacer is not None:
        voulus_set = set(outils_remplacer)
        familles_cibles = []
        retires, ajoutes = g.outils.choix(agent)
        # Conserver uniquement d'éventuels réglages hors FAMILLE_DE (ex. outils MCP directs).
        n_retires = {k: v for k, v in retires.items() if k not in FAMILLE_DE}
        n_ajoutes = {k: v for k, v in ajoutes.items() if k not in FAMILLE_DE}
        for fam, outils_fam in FAMILLES.items():
            if fam in TOUJOURS:
                continue
            actifs = [o for o in outils_fam if o in voulus_set]
            if len(actifs) == len(outils_fam):
                familles_cibles.append(fam)
            else:
                for o in actifs:
                    n_ajoutes[o] = "activé dans Capacités"
        permissions._ecrire_familles(g, agent, familles_cibles)
        g.outils.ecrire_choix(agent, n_retires, n_ajoutes)
    else:
        for o in outils_ajouter:
            _appliquer_outil_agent(g, agent, o, True)
        for o in outils_retirer:
            _appliquer_outil_agent(g, agent, o, False)

    g.depot.enregistrer(f"utilisateur : capacités de {agent} mises à jour")
    outils_actifs = _outils_actifs(g, agent)
    return {
        "ok": True,
        "agent": agent,
        "familles": _familles_actives(g, agent),
        "outils": [o for f in _ordre_familles() for o in FAMILLES[f] if o in outils_actifs],
    }
