# Architecture de Flamou

Ce document décrit l'architecture réelle de Flamou telle qu'elle est dans le code de la version 0.1.0.

## Nommage

- **Flamou** est le nom affiché aux utilisateurs et aux agents (défini dans `guilde/produit.py` et `extension/manifest.json`).
- **`guilde`** est le nom technique conservé pour le paquet Python, la commande CLI (`guilde`), les variables d'environnement `GUILDE_*` et les dossiers internes, afin de préserver la compatibilité des installations existantes.

## Vue d'ensemble

Flamou est une application locale-first qui fait tourner une équipe d'agents IA sur le PC de l'utilisateur, sans serveur central ni compte obligatoire.

```mermaid
flowchart TD
    fenetre["Fenêtre de bureau<br/>bureau/ (Tauri, Rust)"] --> serveur
    navigateur["Navigateur ou téléphone<br/>local ou par Tailscale"] --> serveur
    serveur["Serveur local<br/>guilde/web/ (FastAPI, événements en direct)"] --> moteur
    moteur["Moteur d'agents<br/>guilde/ (Python 3.12 ou plus)"] --> memoire[("Mémoire en 5 couches<br/>donnees/ (git, YAML, SQLite)")]
    moteur --> ia["Modèles d'IA<br/>llama.cpp, Ollama ou clé d'API"]
    moteur --> garde{"Action sensible ?"}
    garde -- non --> outils["14 familles d'outils<br/>bac à sable, Chrome, mail, Android, MCP"]
    garde -- oui --> carte["Carte À décider<br/>ton accord"]
    carte -- acceptée --> outils
```

## 1. Moteur Python (`guilde/`)

Paquet Python (`>= 3.12`, point d'entrée CLI `guilde = "guilde.cli:main"`, dépendances : `fastapi`, `uvicorn`, `httpx`, `pyyaml`, `websockets`, `webauthn`, `pillow`, `pypdfium2`, `segno`, `secretstorage` sous Linux, `comtypes` sous Windows).

### Boucle d'agent, orchestration et routines

- `guilde/agent.py` : boucle d'exécution d'un tour d'agent, bouton Stop/Reprendre global, reprise après coupure, compactage automatique du contexte.
- `guilde/fils.py` : fils de conversation (privé utilisateur ↔ agent, salons/établis multi-agents, messages entre agents, tâches, réactions emoji).
- `guilde/equipe.py` & `guilde/orchestrateur.py` : répartition de la parole, délégation, passations, tableau des tâches, relecture et garde-fous.
- `guilde/forgeron.py` : création, brouillons, tests, comparaisons et installation de fiches d'agents.
- `guilde/routines.py` & `guilde/pages.py` : routines configurées dans `donnees/routines.yaml` sur horaire ou événement (`tache_terminee`, `tache_bloquee`, `fichier:<chemin>`, `webhook`, `page:<url>` surveillée) ; réponse `RIEN` = silence total.
- `guilde/rappels.py` & `guilde/heures.py` : rappels (table `rappels` de `guilde.sqlite` : `prevu` → `sonne` → `termine`) et lecture des heures en français et en anglais. Un fil de l'orchestrateur les fait sonner chaque seconde, avec les règles d'horaire des routines ; sonner et annoncer sont deux étapes écrites en base, chacune faite une fois. `guilde/web/rappels.py` choisit qui prévenir et masque le texte s'il le faut ; `guilde/notification_pc.py` parle au bureau (D-Bus sous Linux, PowerShell sous Windows ; `GUILDE_NOTIFICATIONS_PC=non` le coupe).
- `guilde/contexte.py` & `guilde/outils.py` : assemblage du contexte et registre des **14 familles d'outils** activables agent par agent (`memoire`, `equipe`, `fichiers`, `systeme`, `code`, `mail`, `navigateur`, `bureau`, `telephone`, `applications`, `3d`, `forgeron`, `relecture`, `aide`). La liste lue à chaque conversation vient de `RESUMES` et `PRECISIONS` (textes courts, écrits à la main) ; `DEFINITIONS` est le mode d'emploi complet (`aide_outil`).
- `guilde/calcul.py` & `guilde/tableaux.py` : calcul exact en décimal (grammaire de Python lue, jamais exécutée) ; totaux des tableaux Markdown, CSV et Excel refaits à l'écriture, à la lecture, et avant `passer_la_main` ou `relire`. Au moindre doute (taux, moyenne, fourchette, remise, « 1,240 »), rien n'est signalé.
- `guilde/document.py` : Markdown ou CSV → `.docx`, `.xlsx`, `.pdf`, bibliothèque standard seulement. Un texte n'est jamais pris pour une formule, sauf `SOMME`, `MOYENNE`, `SI`… sur liste blanche.
- `guilde/bureautique.py` & `guilde/pdf.py` : lecture des documents reçus dans un **processus à part** (`python -I`, délai, taille limitée, pas d'entités XML). Leur texte arrive à l'agent entre balises `<donnees_externes>` et marque la conversation.
- `guilde/lecture.py` & `guilde/ocr.py` : texte exact des images et des scans (PP-OCRv6, processeur), installé à la demande, lancé pour une lecture puis refermé. Le modèle de vision comprend l'image ; celui-ci la recopie, bien plus vite.

### Mémoire durable en 5 couches (`guilde/memoire/`, `guilde/consolidation.py`)

Toutes les données mémoire sont versionnées dans un dépôt git interne géré par `guilde/memoire/depot.py` (chaque modification est annulable), tandis que `guilde.sqlite` sert d'index reconstructible conservé hors git :

1. `identite.py` : `identite.jsonl` par agent et par équipe, validé par l'utilisateur + expérience factuelle (rappelée au début de chaque conversation, hors du socle : il ne change pas à chaque tâche finie).
2. `carnet.py` : notes de travail privées ou publiables.
3. `souvenirs.py` : fichiers `.jsonl` datés et sourcés, jamais effacés (`perime_le`, `remplace_par`, `range_le`).
4. `lecons.py` : propositions de règles validées, retouchées ou refusées par l'utilisateur.
5. `fil_rouge.py` : YAML structuré jamais résumé.
- `guilde/consolidation.py` : consolidation « sommeil » (fusion des doublons, détection de contradictions, compteurs, résumé de journée).

### Détection matérielle, catalogue local et moteurs IA

- `guilde/machine.py` & `guilde/etalonnage.py` : détection automatique RAM totale/disponible, CPU, GPU NVIDIA/AMD/Intel + VRAM libre (Linux `/sys/class/drm`, Windows, Apple Silicon), API GPU (CUDA, Vulkan, Metal), SSD/HDD, et étalonnage optionnel (`/api/ia/etalonner`).
- `guilde/catalogue.py` : catalogue figé (révision exacte, taille et SHA-256 vérifiés, Apache 2.0, appels d'outils, long contexte, vision `mmproj`) : `Qwen3.5 4B`, `Qwen3.5 9B`, `Gemma 4 12B`, `Qwen4 35B A3B` (MoE, 4 variantes) et `Muse Glimmer 1.5 30B`, avec recommandation 1 clic (`catalogue.choisir()`).
- `guilde/ia.py` (`arguments`, `plus_leger`) : options de `llama-server` calculées pour chaque PC (lots de lecture, brouillon intégré du modèle, répartition carte/processeur) ; si la mémoire manque, nouvel essai plus léger, étape par étape.
- `guilde/reserve.py` : ce que le modèle a déjà lu, gardé sur le disque (`donnees/reserve/`, lisible par l'utilisateur seul, hors git et sauvegardes) : le socle de chaque agent et les conversations quittées. Rechargé en une fraction de seconde si le début est exactement le même (empreintes), relu sinon. Au plus 6 Go, et jamais plus du quart de la place libre.
- `guilde/service_local.py` : petits modèles lancés à côté du principal à la première demande, arrêtés quand ils ne servent plus ; ceux qui annoncent leur mémoire (`memoire=`) se la partagent (`Partage`).
- `guilde/moteur_local.py` : téléchargement (vérifié SHA-256) et pilotage direct de `llama-server` (`llama.cpp`).
- `guilde/ia.py`, `guilde/llm.py`, `guilde/tarifs.py`, `guilde/claude.py` : connexion à Ollama, toute API OpenAI-compatible avec suivi de coûts, et renfort Claude optionnel (`demander_claude`).

### Voix et dictée locales

- `guilde/dictee_direct.py` : dictée vocale en direct via Whisper (voir [DICTEE-DIRECT.md](DICTEE-DIRECT.md)).
- `guilde/web/statique/mains-libres.js` et `oreille.js` : conversation continue à la voix (voir [MAINS-LIBRES.md](MAINS-LIBRES.md)).
- `guilde/secours.py`, `guilde/rapport.py`, `guilde/competence_texte.py` et `guilde/web/statique/solidite.js` : modèle de secours, rapport de panne, compétences écrites (voir [SOLIDITE.md](SOLIDITE.md)).
- `guilde/voix.py` : synthèse vocale locale (voir [VOIX.md](VOIX.md)).

## 1b. L'Établi : un espace isolé par projet

Fichiers : `guilde/espaces.py`, `guilde/fils.py`, `guilde/equipe.py`, `guilde/orchestrateur.py`, `guilde/routines.py`, `guilde/web/statique/etabli.js`.

- **Cloisonnement** : un projet = un établi (salon multi-agents) avec un contexte par agent et un `fil_rouge` structuré (objectif, plan, décisions, prochaine action ; jamais résumé, réécrit à chaque compactage).
- **Tableau sur liège** : `GET /api/fils/{fil}/etabli` renvoie les tâches en 3 colonnes (*À faire*, *En cours* — dont bloquées et en relecture —, *Terminé*), tenues par les outils `tableau` et `maj_tache`.
- **Dossier commun** (espace structuré) : `donnees/projets/<projet>/partage/` avec `AGENTS.md` généré depuis `espace.yaml`, `_shared/` (`entreprise.md`, `marque-et-voix.md`, `decisions.md`) et `<dossier>/CONTEXT.md` + livrables.
- **Création** : « + Un établi » (`POST /api/salons`) ou Forgeron (`forge_espace` + `forge_installer`, avec carte de validation).
- **Orchestration** : un tour à la fois sur le modèle local (deux si le modèle tient tout entier dans la carte), jusqu'à trois conversations en même temps sur les IA en ligne, jamais deux pour un même agent ou une même conversation ; file SQLite persistée et priorisée (utilisateur > débat > fond) ; outils d'équipe `deleguer`, `passer_la_main`, `relire`, `relire_resultat`, `consulter_collegue`, `ecrire_a`, `maj_fil_rouge`, `reagir`, `prevenir_utilisateur`, `rappel` ; routines de salon (l'animateur conclut ou répond `RIEN`).
- **Attente d'un collègue** : une tâche qui attend une sous-tâche ou une réponse n'est ni relancée ni bloquée ; l'agent est réveillé avec le résultat, ou si la sous-tâche est bloquée ou annulée. `@identifiant` dans le fil d'une tâche pose une question à ce collègue (mêmes limites que `ecrire_a`, marque « contenu externe » conservée).
- **Garde-fous anti-boucle** : 6 interventions max par débat, 8 passations par tâche, 3 délégations en cascade, budget de tokens et échéance.
- **Scène fidèle (`etabli.js`)** : les mouvements reflètent l'état réel (tâche qui change de colonne, feuille passée lors d'une passation, agent qui écrit) et se figent en mode calme.

## 2. Sécurité, bac à sable et contrôle humain

- **Moindre privilège (`guilde/permissions.py`)** : aucune connexion (mail, MCP, dépôt, navigateur) n'est ouverte aux agents par défaut ; autonomie réglable par agent (`Prudent`, `Équilibré`, `Autonome`).
- **Cartes « À décider » (`guilde/validations.py`)** : blocage avant toute action sensible (`supprimer_fichier`, `mail_envoyer`, `mail_corbeille`, `forge_installer`, `demander_outil`, achats/publications navigateur, gestes téléphone). Aucun « toujours autoriser » possible pour les actions critiques (`mail_envoyer`, `telephone_agir`, `demander_outil`, `reviser_outils`, `installer_outil`, `modeler_3d_local`). Empreinte **WebAuthn** exigée pour les achats.
- **Bac à sable strict (`guilde/bac.py`, `guilde/enclos.py`)** : `bubblewrap` + filtre `seccomp` (bloque `VSOCK`, `io_uring`, architectures étrangères) + relais HTTP/HTTPS bloquant `localhost` et le réseau local ; WSL 2 + `bubblewrap` sous Windows ; aucun repli silencieux.
- **Anti-injection (`guilde/marques.py`)** : provenance `BRUT` / `DERIVE` / `0` propagée aux contenus mail, web et pièces jointes ; bloque les règles « toujours autoriser » tant que le fil est marqué (limite connue : une instruction reformulée survivant à 2 compactages n'est plus reconnue).
- **Secrets (`guilde/trousseau.py`)** : clés et mots de passe stockés dans le trousseau du système (`secretstorage` Linux / trousseau Windows).

## 3. Interface web, avatars 3D/4D, bureau et direct écran

- **Serveur web (`guilde/web/`)** : `serveur.py` (API REST + SSE temps réel), `acces.py`, `cles.py`, `connexions.py`, `push.py`, `rappels.py`, `applications.py`, `liaison.py` (auto-liaison locale avec Forge, voir [LIAISON-FORGE.md](LIAISON-FORGE.md)).
- **Interface (`guilde/web/statique/`)** : HTML/CSS/JS natif, 0 bibliothèque JavaScript livrée, 0 police externe, PWA installable, Campement PC + hub mobile dédié (`<= 799 px`), mode calme.
- **Avatars (`avatars3d.js`)** : moteur WebGL 3D/4D maison (< 48 Ko, 0 dépendance), personnages feutrés + 14 avatars 4D, Flamou et Forgeron, animés uniquement selon l'état réel de l'agent.
- **Sons (`sons.js`, `statique/sons/`)** : synthèse Web Audio + 5 fichiers `.ogg` CC0 (Freesound), détaillés dans [SONS.md](SONS.md) et [COMPOSANTS.md](../COMPOSANTS.md).
- **Direct écran `#/direct` (`guilde/bureau.py`, `guilde/bureau_windows.py`)** : flux strictement à la demande (10 ips PipeWire Linux, 5 ips JPEG direct Windows, 1 ips fallback Linux), prise/rendu de main et coupure immédiate à la déconnexion.
- **Fenêtre bureau (`bureau/`)** : enveloppe **Tauri (Rust)** (WebView2 sous Windows, WebKitGTK sous Linux).
- **Barre rapide (`guilde/barre.py`, `guilde/web/barre.py`, `bureau/src/barre.rs`, `statique/barre.js`)** : un raccourci clavier global ouvre une petite barre pour parler à un agent par la route normale des messages, voir [BARRE.md](BARRE.md).
- **Réponses visuelles (`guilde/visuels.py`, `statique/visuels.js`)** : graphiques, schémas, frises et quiz écrits en texte par un agent, dessinés dans la conversation ([VISUELS.md](VISUELS.md))
- **Montre-moi (`guilde/montre.py`, `bureau/src/montre.rs`, `statique/montre.js`)** : une question sur une zone de l'écran et un guide pas à pas, par le modèle de vision du PC, voir [MONTRE.md](MONTRE.md).

## 4. Extensions, intégrations et mobile

- **Extension Chrome (`extension/`)** : Manifest V3 (`manifest.json`, `fond.js`, `popup.html`, `popup.js`) reliée au moteur local sous contrôle des cartes *À décider*.
- **Connecteurs MCP (`guilde/mcp.py`, `guilde/connexions.py`)** : serveurs MCP locaux ou distants, 12 services pré-référencés (Notion, Todoist, Evernote, Dropbox, Cal.com, Canva, Airtable, ClickUp, monday, Miro, Linear, Jira/Confluence).
- **3D locale** : `guilde/modele_3d.py`, `guilde/visage_3d.py` ([VISAGE-3D.md](VISAGE-3D.md)).
- **Mobile & Android** (`telephone_appli/`, pas encore publié dans ce dépôt) : compagnon Kotlin (`MainActivity.kt`, `ServeurLocal.kt`, `FlamouAccessibiliteService.kt`), appairage QR/code, WebAuthn, Web Push et accès distant HTTPS via Tailscale ([TAILSCALE.md](TAILSCALE.md), [TELEPHONE.md](TELEPHONE.md)).

## 5. Stockage local et packaging

- **Données (`donnees/`)** : exclu de git, contient le dépôt git interne de la mémoire, `guilde.sqlite`, les réglages YAML, les routines et les journaux.
- **Installateurs & contrôle (`construction/`)** : paquets Windows (`.exe` NSIS) et Linux (`.deb`, AppImage) + `construction/controle.py` qui vérifie l'absence de fuite personnelle avant toute publication.
