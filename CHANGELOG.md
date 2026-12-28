# Changelog

Ce qui change d'une version à l'autre, la plus récente en premier.

Une mise à jour conserve tes données locales et en crée une copie avant conversion.

## [0.1.0-beta.7] — 28 décembre 2026

> Google Agenda n'a pas encore été essayé avec un vrai compte Google, ni sous Windows : seulement avec un faux service Google dans nos tests. Dis-nous si quelque chose coince.

### Ajouté
- **Google Agenda** : nouvelle carte dans la page Connexions. Tu crées une fois chez Google un « compte de service » pour Flamou (la page te guide pas à pas), puis tu lui partages ton agenda. Les agents qui y ont accès voient tes rendez-vous, trouvent des créneaux libres et en ajoutent ; modifier ou supprimer un rendez-vous passe toujours par ton accord. Aucune invitation n'est envoyée. Retirer le partage dans Google Agenda coupe l'accès.
- **Agent Organisation** : un nouveau modèle d'agent qui tient ton agenda Google.

### Corrigé
- **IA en ligne surchargée** : quand Gemini (ou une autre IA en ligne) répond « erreur 503 », serveurs débordés, Flamou réessaie maintenant trois fois en espaçant les essais (2, 6 puis 14 secondes) au lieu d'abandonner presque aussitôt. Sans IA sur le PC, il n'annonce plus à tort que « le modèle local répond à sa place », et l'erreur dit simplement que le service est surchargé, avec quoi faire.

## [0.1.0-beta.6] — 28 décembre 2026

### Corrigé
- **Gemini et les outils** : avec une clé Gemini, un agent qui utilisait un outil restait bloqué sur « Réfléchit… » puis affichait « erreur 400 … thought_signature ». Flamou renvoie maintenant à Gemini la signature de chaque appel d'outil, comme il l'exige.

## [0.1.0-beta.5] — 28 décembre 2026

### Ajouté
- **Météo** : « Cherche la météo de demain à Amiens » répond avec de vraies prévisions (Open-Meteo), au lieu de sites qui refusent d'être lus. Seul le nom du lieu part.
- **Une recherche demandée se fait tout de suite** : « cherche », « regarde sur Internet » ouvrent le web à l'agent pour cette conversation, sans autre question.
- **Nouveautés** : une page dans Profil avec ce qui change et des astuces. Après une mise à jour, une carte invite à la lire, et une pastille reste jusque-là. Rien n'est demandé à Internet ([docs/NOUVEAUTES.md](docs/NOUVEAUTES.md)).
- **Modèle de secours** : choisis qui répond si l'IA de ton PC tombe en panne. Rien ne part chez une IA en ligne sans ton accord ([docs/SOLIDITE.md](docs/SOLIDITE.md)).
- **Rapport de panne** : de quoi te faire aider, à relire avant de le partager. Tes clés, ton nom et tes conversations n'y sont pas.
- **Compétences écrites** : ajoute un fichier `SKILL.md` ou un lien GitHub, après relecture des passages à risque. Ses programmes ne sont jamais lancés.
- **Mains libres** : une conversation à la voix qui continue toute seule. Tu parles, l'agent répond à voix haute, puis t'écoute à nouveau. Il se tait dès que tu reprends la parole.
  - Le micro n'est ouvert que pendant le mode, et un panneau le montre sur toutes les pages. Il se ferme sur « au revoir », Échap, ou après deux minutes sans rien dire.
  - Un bruit ou une toux ne coupe pas la réponse : elle reprend où elle en était.
  - Le son reste sur ton PC et n'est pas enregistré. Une action sensible attend toujours ton bouton : dire « oui » ne suffit pas.
- **Réponses visuelles** : un agent dessine un graphique, un schéma, une frise ou un quiz dans la conversation quand une image explique mieux. Demande « fais-moi un graphique » ou « interroge-moi sur… ».
  - Le quiz se fait au clic, explique chaque réponse, garde ton score sur l'appareil et sait te refaire passer tes erreurs.
  - Lisible sur téléphone et par les personnes daltoniennes, avec les chiffres en tableau sous chaque graphique. Rien n'est chargé d'Internet.
  - Les titres et le code s'affichent aussi mis en forme.
- **Montre-moi** (application de bureau) : Ctrl+Alt+M fige l'écran. Entoure une zone et pose ta question, ou demande un guide : Flamou entoure le prochain bouton, attend ton geste, puis regarde à nouveau. À activer dans Profil › Préférences.
  - Dès « Demander », l'écran se libère. L'avatar réfléchit en bas à droite, répond dans une grande bulle, cherche sur Internet s'il le faut, et tu continues à discuter avec lui d'un clic. Tu choisis l'agent qui répond, et il traduit ou résume directement ce que tu as entouré.
  - Il ne clique jamais à ta place, dit quand il ne trouve pas, et prévient avant une étape qui envoie, paie ou supprime.
  - Un guide réussi s'enregistre et se refait : les boutons sont cherchés à nouveau à chaque fois.
  - L'image de l'écran ne va qu'à un modèle de ce PC, reste en mémoire et s'oublie. Un modèle en ligne est refusé.
- **Rappels** : dis « rappelle-moi à 15 h d'appeler le garage » à un agent, ou écris-le dans la page Rappels. Flamou répète toujours le jour et l'heure compris, et demande quand il y a deux sens possibles.
  - Prévenu sur le PC et le téléphone, avec les boutons « Dans 10 min » et « Fait ». Rappel manqué parce que le PC était éteint ou en veille : annoncé une seule fois, au retour.
  - Chaque jour, en semaine, chaque semaine, chaque mois ou chaque année.
  - Un rappel peut confier un travail à un agent à l'heure dite. Ses actions sensibles attendent toujours ton accord. Un travail programmé pendant que l'agent lit un mail ou une page attend aussi ton accord.
  - Un appareil protégé par empreinte ne montre jamais le texte dans la notification ; un réglage le cache partout.
- **Les agents se voient travailler sur l'écran du PC** (application de bureau) : chacun arrive à pied en bas de l'écran, s'installe avec l'accessoire de l'outil dont il se sert, va jusqu'au bouton qu'il touche, envoie une feuille au collègue à qui il confie une tâche, puis repart. Six agents au plus à la fois, sans gêner la souris. Réglage dans Profil › Préférences : jamais, au travail (par défaut) ou toujours.
- **Barre rapide** (application de bureau) : Ctrl+Alt+F, depuis n'importe quelle application, ouvre une petite barre pour écrire ou dicter une demande à l'agent de ton choix et lire sa réponse, tout au clavier. Active d'office et annoncée au premier lancement, elle se coupe dans Profil › Préférences ; la touche se change, et Flamou te dit si elle est déjà prise.

### Corrigé
- **Windows** : la barre rapide, « Montre-moi », les agents à l'écran et « Mains libres » y fonctionnent. Les rappels ont leurs boutons, et le « 1 » apparaît sur l'icône de la barre des tâches.
- **Montre-moi, guide pas à pas** : il disait « je ne trouve pas la suite » alors qu'il avait trouvé le bouton, quand le modèle en donnait le centre au lieu du cadre.
- **Présentation** : bulles des agents plus lisibles à l'écran, étape en cours dans la barre rapide, petits messages dans un coin au lieu de couvrir un titre ou un champ, panneau « Mains libres » sous la barre du haut, boutons plus grands sur téléphone.
- **Modèle de secours** : la page Intelligence dit qu'il existe même quand aucun second modèle n'est encore installé.
- Les étapes d'un agent au travail sont plus claires : ce qu'il fait maintenant ressort, les actions répétées sont regroupées. Elles disparaissent dès qu'il écrit sa réponse.
- Les sites qu'un agent consulte s'affichent en liens, pendant sa recherche puis sous sa réponse.
- Quand une réponse ou une tâche est finie, l'icône de Flamou affiche un « 1 » jusqu'à ce que tu la voies, et le son arrive à ce moment-là, même page réduite. Un établi de groupe compte pour un, quand tout le monde a fini.
- Un agent n'est plus à l'écran du PC quand il ne travaille pas (sauf avec le réglage « Toujours »).
- La flamme du Majordome bouge partout où elle apparaît, même au repos.
- Les bulles des conversations ont quatre coins identiques.
- Les agents connaissent le processeur, la mémoire et la carte graphique du PC : ils ne te les demandent plus.
- Une routine n'envoie plus par erreur les notes internes d'un agent dont la conversation vient d'être résumée.
- Un agent n'ouvre plus des dizaines de pages introuvables : il est prévenu après 5 de suite, puis arrêté après 3 de plus, et il répond avec ce qu'il a trouvé.
- Un agent ne fait plus de son pendant qu'il cherche ou réfléchit : un seul, quand il a fini.
- Une erreur s'explique en une phrase, avec quoi faire, un bouton « Réessayer » et une croix pour la fermer. Le détail technique est replié dessous.
- La bulle d'un agent dont le travail a échoué ne reste plus affichée comme s'il travaillait.
- Le bandeau « Contenu externe » est retiré : la carte d'une commande qui attend dit elle-même pourquoi.
- Après une mise à jour, la page ouverte se recharge toute seule quand tu n'écris pas.
- Ton message pouvait attendre jusqu'à dix minutes si le modèle lisait autre chose au même moment : cette lecture est maintenant coupée tout de suite.
- Un site en panne ou au certificat invalide ne fait plus échouer toute la réponse d'un agent : il cherche ailleurs.
- Un quiz où l'agent oublie de marquer une bonne réponse reçoit les réponses manquantes, même s'il est déjà écrit : chaque question est corrigée et comptée.
- La lecture à voix haute par l'appareil suit la langue de Flamou, au lieu de toujours lire en français.
- La page du campement ne défile plus dans le vide sur un grand écran.
- Le mode Guide des agents montrait la mauvaise place dans les applications GTK 4 sous Wayland : il la cherche maintenant sur l'image de l'écran.
- Le cadre du mode Guide était décalé de la hauteur de la barre du haut et de la largeur du dock.
- La fenêtre transparente suit la langue choisie dans Flamou.
- Un agent qui se met au travail ne prend plus le clavier à l'application où tu écris.
- Le navigateur ne propose plus de traduire Flamou, qui a son propre réglage de langue.
- Installé comme application sur un ordinateur, la barre de la fenêtre prend la couleur de la barre latérale.

### Modifié
- **Longues lectures sur le web** : à mi-chemin du plafond, les pages déjà lues dans le tour sont ramenées à leur titre, leur adresse et le passage qui a servi. L'agent peut toujours relire la page entière. La conversation reste plus courte, sans relire ce qui précède le tour.
- **Lire une documentation** : « lis toute la doc de… » permet de lire jusqu'à 20 pages d'un même site dans le tour, au lieu de 10. Le budget de 25 pages par tour ne change pas.
- **Profil petit modèle** : un réglage Auto, Oui ou Non dans Profil › Intelligence. Il donne des consignes plus courtes et les seuls outils du métier de chaque agent.
- **Agents à l'écran** : ils se cachent quand Flamou est devant toi, et reviennent quand il est réduit ou derrière une autre fenêtre. Un clic sur l'un d'eux ramène à sa conversation.
- **Sons** : ils se taisent quand Flamou est réduit ou derrière une autre fenêtre. Un rappel sonne quand même.
- **Conversation** : l'agent qui réfléchit est plus grand, sans curseur qui clignote. En Autonome, l'avis « Contenu externe » ne s'affiche plus ; la carte d'une commande qui attend dit pourquoi.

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
