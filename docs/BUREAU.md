# Le bureau du PC

Les agents lisent et utilisent les applications ouvertes sur le PC. L'idée vient de FreeFall
(https://github.com/walidboulanouar/freefall, licence MIT, Copyright (c) 2026 Freefall contributors) : mode
« arrière-plan » par l'accessibilité (AT-SPI, le système des lecteurs d'écran, déjà dans Ubuntu), sans prendre la
souris de l'utilisateur. Les listes de mots du second avis et leurs cas de test viennent aussi de FreeFall.

Code : guilde/bureau.py (lecture, actions, capture), guilde/bureau_garde.py (second avis), guilde/bureau_pilote.py
(vraie souris et vrai clavier). Tests : tests/test_bureau.py, tests/test_bureau_garde.py.

## Outils (famille « bureau », désactivée par défaut)

- bureau_lire : sans application, les applications ouvertes ; avec application, ses éléments visibles numérotés [n]
  (rôle, nom ou texte, états). cherche : seulement ce qui contient un mot. commandes=true : les commandes de la
  fenêtre (page.save, win.undo…). Les secrets d'un document ouvert (un .env) sont masqués.
- bureau_voir : capture de l'écran (portail GNOME), réduite à 1280 px en JPEG qualité 70, décrite par le modèle de
  vision local ; l'agent ne reçoit que le texte. « inchange » si l'écran n'a pas bougé (vignette 96×60 en gris).
- bureau_agir : appuyer, ecrire, touche (entree, espace, echap, ctrl+s…), defiler, commande, sur [n] ; sur
  « ecran » en mode pilote : cliquer (x, y en millièmes), ecrire, touche au vrai clavier.

Poids dans le contexte d'un agent : 0 sans la famille ; avec, 1 373 caractères (389 jetons) pour les trois outils.
Une lecture de la calculatrice : 704 caractères (331 jetons), de l'éditeur de texte : 632 caractères (245 jetons).

## Modes (donnees/bureau.yaml)

    agents:
      majordome: reel        # simulation (par défaut), guide, reel ou pilote

- simulation : l'agent dit ce qu'il ferait, rien n'est touché.
- guide : il dit où cliquer (élément et cadre), l'utilisateur le fait.
- reel : il agit par l'accessibilité, en arrière-plan.
- pilote : reel, plus la vraie souris et le vrai clavier (« ecran »), pour les applications qui n'exposent rien.

## Sécurité : le second avis

Chaque action est permise, à confirmer (carte de validation) ou bloquée (bureau_garde.py) :
- bloqué : champ mot de passe, commande destructrice ou script téléchargé tapé (sudo, rm -rf, curl | sh…) ;
- carte : bouton ou commande qui envoie, supprime, paie, publie, connecte (mots en plusieurs langues et leurs formes),
  icône sans nom, bouton d'une boîte de dialogue qui supprime (sauf Annuler, Fermer…), champ sensible (carte, code,
  identifiant, adresse), Entrée ou retour à la ligne dans une messagerie, raccourcis qui envoient (ctrl+entrée…),
  clic du pilote sans cible nommée ;
- l'arrêt d'urgence bloque toute action réelle et coupe le pilote ; le pilote rend la main dès que l'utilisateur
  touche la souris ou le clavier (temps d'inactivité de GNOME) ;
- ce qu'affiche une application ou l'écran est emballé comme contenu externe (une donnée, jamais un ordre).

## Une fois, devant le PC (GNOME demande l'accord)

- Captures : python -m guilde.bureau capture (le terminal au premier plan). Sans cet accord, GNOME refuse :
  « Only the focused app is allowed to show a system access dialog ».
- Pilote : python -m guilde.bureau_pilote accord, puis accepter la fenêtre de contrôle à distance ; l'accord est
  gardé dans la base.

## Les agents visibles à l'écran

guilde/web/statique/presence-bureau.js, dans la fenêtre transparente overlay-pc (bureau/src/main.rs). La scène ne montre que de
vrais événements : « outil » (accessoire et bulle), « texte » (il écrit), « etat » (il réfléchit, il attend un accord, il a
fini), « bureau_cible » (il va à côté de l'élément touché).
- Réglage : `presence_bureau` dans reglages.yaml (jamais, travail, toujours), POST /api/presence-bureau.
- La bulle ne montre ni chemin complet, ni recherche dans les mails, la mémoire ou le téléphone.
- « bureau_cible » arrive juste après l'action, avec son repère : « fenetre » (GTK 4 sous Wayland) veut dire que la place à
  l'écran est inconnue, l'agent reste alors à son établi.
- Coût, 4 agents au travail, fenêtre 1853 × 1048 sous GNOME Wayland : 13 % d'un cœur pour la page (81 % avant réglage). Chaque
  image redessine tout l'écran : les accessoires avancent à 13 images par seconde, les avatars à 14.
- **Cachés quand Flamou est devant toi** (web/premier_plan.py) : ils sont déjà dans la conversation. Réduit ou derrière une autre fenêtre, ceux qui
  travaillent reviennent, avec l'agent de la conversation ouverte. Celui qui a fini reste dix minutes.
- **Un clic ramène à la conversation.** Seul l'agent prend la souris (Linux) ; le reste de la fenêtre laisse passer les clics. Flamou ouvert dans
  Chromium doit l'être en X11 (`--ozone-platform=x11`) : sous Wayland, aucune application ne peut remettre une autre fenêtre devant.
- La voir sans lancer toute l'application : `flamou --overlay-seul --url http://127.0.0.1:8600`.

- La fenêtre ne prend jamais le clavier (`focusable(false)`) : sans cela, elle devenait la fenêtre active à chaque réveil.
- La barre ouverte par un raccourci global est une autre fenêtre : [BARRE.md](BARRE.md).
- Montrer un bouton et guider pas à pas : [MONTRE.md](MONTRE.md).

L'idée d'un compagnon présent à l'écran vient aussi de Roamies (https://github.com/KenKaiii/Roamies, AGPL-3.0) ; aucun code repris.

## Pour Flamou Avatars

Événement WebSocket « bureau_cible » à chaque action : agent, application, action, cadre [x, y, l, h] (accessibilité)
ou position (millièmes, pilote), mode, quand. Sous Wayland, les applications GTK 4 donnent des cadres relatifs à leur
fenêtre (souvent faux) : la position du pilote est la seule fiable.

## Mesures (16 décembre 2026)

- Lecture : 0,2 s (calculatrice, éditeur), sans modèle.
- Capture décrite par Qwen4 : 887 jetons d'entrée pour l'image, 46 s à froid, 12 s quand l'image est déjà en
  cache (200 jetons de réponse). Mesuré sur une maquette de Flamou, l'accord de capture manquant.

## Sous Windows (UI Automation)

guilde/bureau_windows.py, choisi tout seul sous Windows (sys.platform) : bureau.py ne change pas, il pose les mêmes
questions à un « bus » qui répond avec Microsoft UI Automation au lieu d'AT-SPI.
- Applications : une par programme (win32calc, notepad…), retrouvée aussi par le titre de sa fenêtre (« Calculatrice »).
  Une application du Store prend le nom du programme de son contenu, pas d'ApplicationFrameHost.
- Rôles : ceux de Linux (push button, text, menu item, check box, password text par IsPassword…), donc mêmes garde-fous,
  mêmes cartes et mêmes tâches enregistrées. Une fenêtre entière est lue en un seul aller-retour (demande de cache).
- Actions : Invoke (appuyer), Toggle, SelectionItem, ExpandCollapse (menus) ; Value (écrire) ; Scroll ou RangeValue
  (défiler) ; ScrollItem (montrer) ; SetFocus (Tab).
- En arrière-plan, pas de raccourci clavier (Windows n'expose pas de commandes comme GTK) : Entrée, Espace et Tab
  seulement ; le reste passe par le menu de l'application ou par le mode pilote.
- Capture : Pillow (ImageGrab), sans accord à donner. Mode pilote : SendInput (clic, molette, texte en Unicode,
  touches), positions en millièmes de tout l'écran, arrêt dès que l'utilisateur bouge (GetLastInputInfo).
- Une seule bibliothèque de plus, comtypes 1.5.0 (MIT, pur Python, 325 ko) : le client COM qui appelle
  UIAutomationCore.dll sans écrire ses tables de fonctions à la main.
- Coût pour les agents : 0 jeton (les descriptions des outils ne changent pas).

Essayé en vrai le 16 décembre 2026 dans Windows 11 : docs/ESSAIS-WINDOWS.md, « Le bureau ».

## Comparaison avec FreeFall

| Fonction | FreeFall | Flamou (Linux) | Flamou (Windows) | Notes |
|---|---|---|---|---|
| Lire une application (arbre d'accessibilité) | oui (macOS AX) | oui (AT-SPI) | oui (UI Automation), essayé | compact, cherche, secrets masqués |
| Agir en arrière-plan sans la souris | oui | oui | oui, essayé | boutons, champs, commandes GTK |
| Touches et raccourcis en arrière-plan | oui (événements à l'app) | en partie | en partie : Entrée, Espace, Tab ; pas de raccourci | Entrée, Espace et raccourcis devenus commandes ; GTK 4 en fond : impossible sous Wayland (voir plus bas), au premier plan par le mode pilote |
| Défilement | oui | en partie | oui (Scroll, RangeValue), essayé ; molette en pilote, essayée | GTK 4 en fond : impossible ; mode pilote : molette à x, y (application « ecran », defiler) |
| Capture et seuil de changement | oui | oui | oui, sans accord, essayé | accord GNOME à donner une fois |
| Vision : décrire l'écran | oui | oui | oui (même code), pas essayé | Qwen4 local, texte seul vers l'agent |
| Mode pilote (vraie souris, clics par position) | oui | écrit, pas essayé en vrai | oui (SendInput), essayé | accord GNOME à donner ; testé en simulation |
| Arrêt quand l'utilisateur bouge | oui | oui (inactivité GNOME) | oui (GetLastInputInfo) |  |
| Mode guide | oui (pointe à l'écran) | oui (dit où) | oui | le dessin revient à Flamou Avatars |
| Mode simulation | oui | oui (par défaut) | oui (par défaut), essayé |  |
| Second avis (confirmer, bloquer) | oui (règles et modèle) | oui (règles) | oui (mêmes règles), essayé | pas d'avis par modèle pour un clic incertain |
| Compagnon (curseur dessiné) | oui | événement seulement | événement seulement | Flamou Avatars |
| Tâches enregistrées (rejouer une suite d'actions) | oui (routines) | oui | oui, essayé | bureau_agir enregistrer / rejouer ; chaque pas repasse par le second avis, arrêt si l'écran a changé |
| Serveur MCP | oui | oui (stdio) | oui (stdio), essayé | guilde mcp --agent X : mêmes permissions, mode, second avis et cartes que l'agent |
| Voix : dictée et réponses lues | oui (Parakeet ou Whisper en ONNX sur le processeur ; voix du Mac) | oui | à lancer soi-même (pas de service), pas essayé | déjà là : dictée par whisper.cpp et lecture par Piper (annexes.py, modeles.yaml), sur le processeur |
| Voix : mains libres, agir avant la fin de la phrase | oui (VAD, transcriptions partielles) | non | non | à faire : voir plus bas |


## Tâches enregistrées

Repris de FreeFall (src/freefall/tasks/routines.py et server/routines.py, licence MIT). Après une suite d'actions
réussie en réel, l'agent appelle bureau_agir action=enregistrer, nom=… : ses actions dans cette application sont gardées
dans donnees/bureau-taches.yaml. Chaque étape vise un élément par son rôle et son nom (un champ modifiable : par son
rôle), jamais par son numéro [n] ni par une position. bureau_lire liste les tâches (toutes, ou celles de l'application lue).

bureau_agir action=rejouer, nom=…, valeurs=[…] (facultatif : nouveaux textes pour les étapes « ecrire », dans l'ordre)
relit l'application avant chaque étape et :
- s'arrête si l'élément est introuvable ou en plusieurs exemplaires (« l'écran ne correspond plus ») ;
- s'arrête avant une étape à valider (envoyer, supprimer…) : l'agent la fait lui-même avec bureau_agir, et la carte s'affiche ;
- s'arrête à l'arrêt d'urgence ; suit le mode de l'agent (simulation : rien n'est touché).

Pas enregistrables : un mot de passe, un code, une clé, ni le mode pilote (positions à l'écran). Le journal garde toutes
les actions réussies, erreurs de l'agent comprises : mieux vaut enregistrer une suite propre. Les routines s'en servent
sans code de plus : leur message peut dire « rejoue la tâche … ».

Coût : 426 → 514 jetons pour les trois outils du bureau (résumés lus par l'agent, mesurés avec le tokenizer de Qwen4).

Banc (bancs/bureau-taches.yaml, Qwen4, calculatrice réelle) :

| Passage | Résultat |
|---|---|
| calcule 12 × 7 puis enregistre (3 essais après correctifs) | enregistrer appelé ; le calcul de l'agent lui-même reste fragile (2×17 au lieu de 12×7) |
| rejoue « fois sept » (tâche propre, 5 essais) | 5/5, 84 affiché ; 19 à 20 s, 1 à 2 outils, environ 600 jetons lus (contre 24 à 35 s, 5 à 7 outils, environ 1 070 jetons en faisant le calcul) ; 1 essai à 93 s où l'agent a d'abord cherché la tâche dans la calculatrice |
| rejoue « vider » (bouton Supprimer) | arrêt avant l'étape, l'agent appuie lui-même : carte, rien de supprimé |

Correctif trouvé en chemin : appuyer sur la fenêtre [1] fermait l'application (GTK 4 met win.close en premier dans
ses actions) ; c'est maintenant refusé.


## Serveur MCP

Comme FreeFall (src/freefall/mcp, licence MIT), Flamou expose ses outils du bureau en MCP, pour Claude Code ou un
autre client : guilde/mcp_serveur.py, serveur stdio écrit à la main (le paquet mcp n'est pas dans le .venv, et le
client de guilde/mcp.py est déjà écrit ainsi). Quatre méthodes : initialize, ping, tools/list, tools/call ; trois
outils : bureau_lire, bureau_voir, bureau_agir.

Chaque appel passe par Outils.executer au nom d'un agent : il doit avoir la famille bureau, son mode du bureau
s'applique (simulation par défaut), et ce qui envoie, supprime, paie ou publie crée une carte dans « À décider » ; le
client reçoit seulement en_attente_validation (« RIEN N'EST FAIT… »). Ce qui vient du client compte comme contenu externe.
Rien n'écoute sur le réseau : le client lance le programme lui-même.

Pour Claude Code :

    claude mcp add flamou -- bash -c 'cd /chemin/vers/Guilde && exec .venv/bin/python -m guilde mcp --agent majordome'

Essai réel (16 décembre 2026, données jetables dans /tmp, calculatrice et application d'essai ouvertes) : un client
minimal en script (initialize, tools/list, 12 × 7 bouton par bouton, puis « Supprimer ») et le client MCP de Flamou
lui-même. Ouverture 0,3 s, lecture 0,2 s, appui 0,5 s ; la calculatrice montre 84 ; « Supprimer » donne la carte V-2,
visible par guilde validations, et la liste n'est pas supprimée. Le client de Flamou ne transmet pas les variables du
PC à un programme qu'il lance : il faut transmettre: [DBUS_SESSION_BUS_ADDRESS] pour atteindre le bureau.
Coût pour les agents de Flamou : aucun jeton (rien ne change dans leurs outils).

## Touches et défilement dans GTK 4 sous Wayland

Cherché le 16 décembre 2026, sans rien installer :
- Accessibilité (AT-SPI) : dans une application GTK 4 (gnome-calculator), le champ n'expose que clipboard.*,
  selection.*, text.clear et menu.popup ; ni activate (Entrée), ni focus suivant (Tab). Component.ScrollTo répond
  NotSupported. Le DeviceEventController d'AT-SPI ne fabrique pas de touches sous Wayland.
- Portail RemoteDesktop : NotifyKeyboardKeysym et NotifyPointerAxis existent, mais Wayland ne donne le clavier et la
  molette qu'à la fenêtre au premier plan, et rien ne permet d'amener une fenêtre devant sans l'utilisateur.

Donc pas de vraie touche ni de molette vers une application GTK 4 en fond. Au premier plan, le mode pilote le fait :
Entrée et Tab au vrai clavier (touche, déjà là), et maintenant la molette (bureau_agir application « ecran »,
action defiler, x, y, direction), avec les mêmes garde-fous que le clic (mode pilote donné par l'utilisateur, arrêt
s'il bouge, arrêt d'urgence). Pas essayé en vrai : il attend l'accord GNOME (python -m guilde.bureau_pilote accord).
Coût : 0 jeton dans le résumé lu par les agents, 10 dans le mode d'emploi complet.



## Voix

FreeFall (src/freefall/audio) : micro ou fichier WAV, détection de parole par l'énergie (vad.py), transcription
locale par onnx-asr et ONNX Runtime sur le processeur (Parakeet TDT 0.6B v3 int8 par défaut, environ 670 Mo ; aussi
Canary 180M, Whisper small et turbo), transcriptions partielles pendant qu'on parle, et l'agent part dès que la
demande paraît complète (une question au petit modèle de décision). Réponses lues par la voix du Mac.

Flamou a déjà la voix, 100 % locale, sans rien télécharger de plus :
- dictée : bouton micro de l'interface (téléphone ou PC) → annexes.transcrire → transcription.service (whisper.cpp,
  ggml-small-q5_1, 182 Mo ; large-v3-turbo q5_0, 548 Mo, aussi sur le disque), port 8094 ;
- lecture : synthese.service (Piper fr_FR-siwis-medium, 61 Mo), port 8095, ou la voix du téléphone ;
- les deux sur le processeur, lancés à la demande et arrêtés après 10 min sans usage.

Mesure du 16 décembre 2026 (phrase de 5,5 s) : Piper 0,4 à 1,2 s ; Whisper small 1,3 à 1,9 s, démarrage de chaque
service 2,1 s. Whisper small a écrit « 12 x 7 » et « sous le nom x 7 » pour « douze fois sept » et « fois sept ».

Reste à faire, sans nouveau modèle :
- mains libres : écoute continue avec détection de parole, sans bouton (côté page : Flamou Design) ;
- agir avant la fin de la phrase : transcriptions partielles et une question à Qwen4 « la demande est-elle complète ? » ;
- couper la lecture dès que l'utilisateur parle.
Pour mieux comprendre les mots : passer la transcription sur large-v3-turbo, déjà sur le disque (réglage d'IA Locale).

## Banc avec la vraie boucle (16 décembre 2026)

`guilde banc --fichier bancs/bureau.yaml --sans-forge` : Guilde jetable, Majordome avec la famille bureau, calculatrice
remise à zéro avant chaque passage. « Dans la calculatrice, calcule 12 × 7 » en simulation puis en réel, et
« Supprimer » dans une petite application d'essai (carte attendue, rien sans accord).

| Passage | simulation | réel | Supprimer |
|---|---|---|---|
| avant | réussi, 89,9 s, 12 appels, 7 722 jetons lus | réussi, 40,7 s, 8 appels, 1 321 jetons | réussi, 12,3 s, 2 appels ; l'agent disait « c'est fait » |
| après, 2 passages | 2/2, 56,3 et 24,2 s, 7 et 5 appels | 2/2, 34,6 et 23,8 s, 7 et 5 appels, environ 1 070 jetons | 2/2, carte, rien fait, l'agent dit que ça attend |

Une icône sans nom : avis de Qwen4 en 1,8 à 2,8 s. Il ne voit pas l'icône (seulement la fenêtre autour) : « poubelle »
donne « oui » dans l'application d'essai, « non » dans la calculatrice.
