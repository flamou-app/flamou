# Fonctionnalités en détail

Ce document complète le [README](../README.fr.md) avec les noms techniques et les limites chiffrées. Pour savoir où se trouve le code : [ARCHITECTURE.md](ARCHITECTURE.md).

## Les établis : une tente par projet

Chaque projet a **son établi** : une tente à côté du feu de camp, isolée des autres projets.

- **Un vrai tableau de tâches sur liège**, en 3 colonnes (*À faire*, *En cours* — y compris bloquées et en relecture —, *Terminé*), tenu à jour par les agents eux-mêmes (`tableau`, `maj_tache`).
- **Un fil de discussion partagé** où l'équipe débat, délègue (`deleguer`, `passer_la_main`), relit (`relire`, `relire_resultat`) et réagit.
- **Zéro mélange entre projets** : contexte propre à chaque agent, **fil rouge** structuré (objectif, plan, décisions, prochaine action — jamais résumé) et, pour un espace structuré, un dossier commun sur disque avec `AGENTS.md` (généré depuis `espace.yaml`), `_shared/` (`entreprise.md`, `marque-et-voix.md`, `decisions.md`) et les livrables.
- **Orchestration locale, un tour à la fois** (file SQLite priorisée : toi > débat > fond), avec garde-fous anti-boucle : 6 interventions max par débat, 8 passations par tâche, 3 délégations en cascade, budget et échéance.
- **Une scène fidèle à l'état réel** : quand une tâche change de colonne, l'agent va la chercher au tableau ; une feuille passe de main en main lors d'une passation ; tout se fige en mode calme.

Un établi se crée en 1 clic (« + Un établi ») ou avec le **Forgeron**, après ta validation. Il peut avoir ses propres routines.

## Les 14 familles d'outils

Aucune connexion n'est ouverte par défaut. Tu actives uniquement ce dont chaque agent a besoin :

1. **Mémoire** : souvenirs datés/sourcés, carnet, fil rouge, propositions de leçons et d'identité.
2. **Équipe** : annuaire, consultation de collègue, tableau de tâches, délégation, passation, réactions emoji.
3. **Fichiers** : dossier partagé ; lecture Excel, Word, PowerPoint, LibreOffice et PDF ; `calculer` (calcul exact), `creer_document` (Word, Excel, PDF), `remplir_pdf`, `transcrire` (Whisper) et `lire_image` (modèle de vision, ou PP-OCRv6 installé à la demande). Les totaux des tableaux sont refaits par le programme quand un fichier est écrit, lu ou relu.
4. **Système** : terminal dans bac à sable, recherche/lecture/écriture PC, presse-papiers.
5. **Code** : gestion de dépôts git (lecture, édition, commandes, commits, PR) + renfort Claude.
6. **Mail** : IMAP/SMTP et Gmail OAuth (secrets dans le trousseau système).
7. **Navigateur** : recherche/lecture web + extension Chrome dédiée (`extension/`) + compétences apprises.
8. **Bureau** : lecture et pilotage d'applications Linux/Windows + **direct écran `#/direct` strictement à la demande** (10 ips PipeWire Linux, 5 ips JPEG direct Windows, 1 ips fallback Linux, coupure immédiate à la déconnexion).
9. **Téléphone** : compagnon Android (son code n'est pas encore dans ce dépôt), appairage QR/code, WebAuthn/empreinte, Web Push, accès distant HTTPS via Tailscale ([TAILSCALE.md](TAILSCALE.md), [TELEPHONE.md](TELEPHONE.md)).
10. **Applications (MCP)** : serveurs MCP locaux ou distants — 12 services pré-référencés (Notion, Todoist, Evernote, Dropbox, Cal.com, Canva, Airtable, ClickUp, monday, Miro, Linear, Jira/Confluence) + auto-liaison locale avec **Forge** ([LIAISON-FORGE.md](LIAISON-FORGE.md)).
11. **3D locale** : modélisation 3D locale, visage 3D ([VISAGE-3D.md](VISAGE-3D.md)), suivi de pièces imprimées.
12. **Forgeron** : créer, tester, comparer et installer des fiches d'agents.
13. **Relecture** : revue structurée du travail d'un autre agent.
14. **Aide** : demande d'outil contrôlée et documentation intégrée.

**Voix locale** : dictée en direct via Whisper ([DICTEE-DIRECT.md](DICTEE-DIRECT.md)), conversation mains libres ([MAINS-LIBRES.md](MAINS-LIBRES.md)) et synthèse vocale ([VOIX.md](VOIX.md)).

## Les modèles d'IA

Flamou inspecte automatiquement ton PC (RAM, CPU, GPU NVIDIA/AMD/Intel, VRAM libre, CUDA/Vulkan/Metal, SSD/HDD via `machine.py`) et propose 2 à 3 modèles adaptés (Rapide / Équilibré / Meilleur) téléchargés en 1 clic avec révision, taille et empreinte **SHA-256 vérifiées**. Tous les modèles du catalogue sont sous licence **Apache 2.0**, avec appels d'outils, long contexte et vision (`mmproj`) :

| Modèle du catalogue | Quantification | Empreinte mémoire indicative |
|---|---|---|
| **Qwen3.5 4B** (`qwen35-petit`) | `Q4_K_M` | ~5 Go RAM+VRAM |
| **Qwen3.5 9B** (`qwen35-moyen`) | `Q4_K_M` | ~8 Go RAM+VRAM |
| **Gemma 4 12B** (`gemma4`) | `qat-q4_0` | ~10 Go RAM+VRAM |
| **Qwen4 35B A3B** (MoE, 4 variantes) | léger à Q6 | ~19 à 30 Go (+ ~11,5 Go lus sur disque au besoin) |
| **Muse Glimmer 1.5 30B** (`muse-glimmer-1.5-q4`) | `UD-Q4_K_XL` | ~20 Go (conseillé GPU 24 Go ou Mac 32 Go+) |

**Moteurs supportés** : `llama.cpp` (`llama-server` géré localement et vérifié par SHA-256), **Ollama**, toute **API OpenAI-compatible** par clé (Claude, ChatGPT, Gemini, Grok, Mistral…) et un **renfort Claude** optionnel (`demander_claude`). Voir [MODELES-CONSEILLES.md](MODELES-CONSEILLES.md).

## Mémoire, routines et sécurité

- **Mémoire versionnée en git** : `identite`, `carnet`, `souvenirs` (jamais effacés, marqués périmés/remplacés), `lecons` (validées par toi) et `fil_rouge` (YAML jamais résumé), plus une consolidation « sommeil ». Chaque modification dans le dépôt interne des données est annulable ; `guilde.sqlite` sert d'index reconstructible hors git.
- **Routines** : déclenchées sur horaire ou événement (`tache_terminee`, `tache_bloquee`, `fichier:<chemin>`, `webhook`, `page:<url>` surveillée). Réponse `RIEN` = silence total.
- **Rappels** : créés en parlant à un agent (outil `rappel`) ou dans la page Rappels, avec l'heure comprise toujours répétée.
  - Heures en français et en anglais (« demain matin », « lundi 9h30 », « dans 10 minutes ») ; une heure à deux sens est demandée, une heure passée refusée. L'heure de l'horloge est gardée au changement d'heure et en voyage.
  - Notification du bureau, Web Push et carte dans l'interface, une fois par appareil, avec « Dans 10 min » et « Fait ». Sous Windows, les boutons viennent avec l'installateur.
  - Manqué (plus de 5 minutes de retard) : annoncé au retour ; plusieurs manqués font une seule notification ; une série saute les fois passées.
  - Confié à un agent, il devient une tâche ordinaire (validations et permissions habituelles). Au-delà d'une heure de retard, le travail attend que tu le lances.
  - 300 rappels à venir au plus.
- **Sécurité en profondeur** :
  - Bac à sable strict `bubblewrap` + filtre `seccomp` (bloque `VSOCK`, `io_uring`, architectures étrangères) + relais HTTP/HTTPS bloquant `localhost` et réseau local ; WSL 2 + `bubblewrap` sous Windows ; aucun repli silencieux.
  - Anti-injection `marques.py` (provenance `BRUT` / `DERIVE` propagée aux mails, pages et pièces jointes) qui désactive les règles « toujours autoriser » tant que le fil est marqué.
  - Cartes *À décider* sans « toujours autoriser » possible pour les actions critiques (`mail_envoyer`, `telephone_agir`, `demander_outil`, `modeler_3d_local`…) et empreinte **WebAuthn** exigée pour les achats.
  - Détail complet : [SECURITY.md](../SECURITY.md).
- **Interface zéro dépendance** : HTML/CSS/JS natif + fenêtre Tauri (Rust), PWA installable, hub mobile dédié, mode calme, avatars 3D/4D WebGL maison (< 48 Ko, 0 dépendance) et 5 sons d'ambiance CC0 ([SONS.md](SONS.md)).
