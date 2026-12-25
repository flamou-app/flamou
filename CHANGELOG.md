# Changelog

Ce qui change d'une version à l'autre, la plus récente en premier.

Une mise à jour conserve tes données locales et en crée une copie avant conversion.

## [0.1.0-beta.4] — 25 décembre 2026

### Modifié
- **Mises à jour** : si tu passes la question au premier lancement, Flamou la repose à une ouverture suivante. Un « Non merci » est respecté.
- Si tu as dit oui, Flamou vérifie à chaque ouverture, puis au plus une fois par jour s'il reste ouvert.
- **Icône sur le bureau, au choix** : une case à la fin de l'installateur Windows, une question au premier lancement sous Linux (et un bouton dans Profil › Application). Flamou reste dans la recherche du PC dans tous les cas.

## [0.1.0-beta.3] — 24 décembre 2026

### Corrigé
- **Connecter un téléphone marche chez tout le monde** : le QR code menait à une adresse interne du PC (`127.0.0.1`), sauf si Tailscale était configuré à la main. Il montre maintenant l'adresse du PC sur le Wi-Fi, ou son adresse Tailscale pour l'utiliser hors de chez soi.
- L'accès du téléphone suit le réseau : Wi-Fi coupé, adresse changée ou Flamou ouvert avant la connexion, sans redémarrage.
- Sous Windows, l'invite du pare-feu n'apparaît plus à l'ouverture de Flamou, seulement quand on connecte un téléphone en Wi-Fi, avec l'explication à côté.
- L'appli Android compagnon, pas encore publiée, est annoncée comme telle au lieu d'un lien mort.

### Sécurité
- Le Wi-Fi reste fermé tant que son QR code n'a pas été affiché. Ensuite, seuls les appareils autorisés entrent, et l'accès se referme dans Réglages › Appareils.

## [0.1.0-beta.2] — 23 décembre 2026

### Modifié
- **Dernière étape du premier lancement** : le Forgeron se présente et on lui écrit directement ce que doit faire le premier agent, avec trois exemples. On peut aussi prendre un agent déjà forgé, ou découvrir le campement d'abord.
- **Flamou et le Forgeron sont là d'office** : à la fin de la configuration, le campement n'est plus vide.

### Ajouté
- **L'état de ton IA sur le dernier écran** : le pourcentage pendant le téléchargement ou, si elle n'est pas encore branchée, un bouton « Brancher mon IA » qui garde ta demande et ouvre les réglages de l'IA.

### Corrigé
- La configuration terminée ne recommence plus quand la page est rechargée.
- Une installation de la bêta 1 restée sans aucun agent retrouve Flamou et le Forgeron.
- La demande envoyée au Forgeron part dans la langue choisie.
- Le résumé des réglages n'affiche plus d'identifiant technique.

## [0.1.0-beta.1] — 23 décembre 2026

Première version publique (bêta).

### Ajouté
- **Équipe d'agents IA en local** : conversations privées, salons multi-agents, tableau de tâches, relecture entre agents, mémoire lisible et corrigeable, routines planifiées.
- **Contrôle et sécurité** : cartes de validation avant toute action sensible (envoi de mail, achat, publication, suppression), marquage du contenu externe, niveaux d'autonomie par agent (Prudent, Équilibré, Autonome) et bac à sable pour les commandes (`bubblewrap` sous Linux, WSL 2 sous Windows).
- **Choix du moteur d'IA** : modèle local sur le PC (`llama.cpp`) recommandé selon le matériel, connexion à Ollama ou LM Studio, ou clé d'API externe (Claude, ChatGPT, Gemini, Grok, Mistral) avec suivi de budget.
- **Connexions et périphériques** : boîte mail, services en ligne (MCP), extension Chrome (Manifest V3), accès depuis téléphone via Tailscale et application Android compagnon.
- **Français et anglais** : la langue se choisit au premier écran et se change dans les réglages. Interface, demandes d'accord, réponses des agents et fenêtre de bureau suivent ce choix.
- **Ouverture avec le PC, seulement si tu dis oui** : la question est posée pendant la configuration, et rien n'est activé avant ta réponse. Le choix se change dans Profil › Application.
- **Mises à jour depuis l'application** : si tu dis oui, Flamou regarde une fois par jour si une nouvelle version est sortie, la montre, et l'installe en un clic. Paquets signés et vérifiés, données sauvegardées avant.
- **Installateurs** : Windows 10/11 (`.exe` NSIS) et Linux 64 bits (`.deb` et AppImage).

### Outils des agents
- **Calcul exact** (`calculer`) : nombres, pourcentages, dates, et colonnes d'un CSV, d'un Excel ou d'un tableau, en tout ou par groupe.
- **Totaux vérifiés sans modèle** : quand un fichier est écrit ou lu, les totaux de ses tableaux sont refaits par le programme. Un total faux est signalé avec le bon nombre, et arrête une fois l'agent qui rend ou valide une tâche.
- **Documents** : `creer_document` fait un Word, un Excel (vrais nombres, totaux en formules) ou un PDF ; `remplir_pdf` complète un formulaire sans jamais signer.
- **Son et image** : `transcrire` met un enregistrement entier par écrit avec le Whisper de la dictée ; `lire_image` répond à une question sur une photo ou une page scannée. Un petit modèle à installer à la demande (PP-OCRv6) recopie le texte d'une page en 2 s au lieu de 39 s, page penchée ou tournée comprise ; sans lui, le modèle de vision répond.
- **Lecture des fichiers** : Excel, Word, PowerPoint, LibreOffice et PDF, aussi en pièce jointe et dans le dossier partagé, lus dans un programme à part et marqués comme contenu externe ; dates Excel lisibles, valeurs des formulaires PDF visibles, et l'appel exact pour lire la suite d'un long fichier. `pc_chercher` cherche aussi dans leur texte.
- **Envoi de mail** : la carte prévient si le texte contient un IBAN, une carte bancaire ou un numéro de sécurité sociale.

### Performances
Mesures avant/après sur un seul PC (carte de 12 Go, Qwen4 haute précision), avec `bancs/performances.py` :

| | Avant | Après |
|---|---|---|
| Premier message, modèle froid | 48,6 s | 24 s (environ 7 s si l'agent a été préparé au calme : calcul) |
| Même agent, autre conversation | 39,6 s | 4,2 s |
| Revenir à un agent déjà vu | 47 à 49 s | 2 à 3,5 s (8 s une fois sur neuf) |
| Agent jamais vu | 45 à 58 s | 23 à 30 s |
| Lecture | 208 tokens/s | 363 tokens/s |
| Écriture | 14,5 tokens/s | 15,2 (26 en recopiant un texte) |
| Tâche déléguée puis relue | 294 s | 130 à 166 s (trois passages) |
| Mémoire propre du moteur | 2,3 Go | 1,3 Go |

- **Réserve de lecture** : ce que le modèle local a déjà lu est gardé sur le disque et repris quand on change d'agent, au réveil ou après un redémarrage.
- **Moteur réglé pour chaque PC** : grands lots de lecture, brouillon intégré du modèle, et nouvel essai plus léger si la mémoire manque.
- **Travail d'équipe** : un agent qui attend un collègue n'est plus relancé, `@identifiant` dans une tâche pose une question, une sous-tâche bloquée est signalée, et trois conversations avancent ensemble sur les IA en ligne (deux en local si le modèle tient dans la carte).
- **Contexte** : règles communes plus courtes, consignes stables d'une tâche à l'autre, souvenirs mieux retrouvés (singulier/pluriel, mots creux).

### Limites connues
- Traduction anglaise récente : quelques messages rares peuvent encore s'afficher en français. Pas encore d'espagnol dans l'application.
- Installateurs non signés (avertissement SmartScreen sous Windows).
- L'exécution d'un modèle d'IA local n'a pas encore été testée sur un vrai PC Windows avec carte graphique ; Windows 10 n'a pas été testé.
- Rien ne s'installe sans ton clic : une nouvelle version est proposée, jamais imposée. Avec le `.deb`, une version qui ne s'ouvre pas ne revient pas seule en arrière.
- Pas de version macOS ni ARM.
