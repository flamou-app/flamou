# Essais sous Windows

Deux listes : ce qui a vraiment tourné sous Windows, et ce qu'il reste à essayer sur un PC ordinaire. Une chose absente de la
première liste n'a pas été essayée : ne pas dire qu'elle marche.

## Ce qui a tourné

Le 14 décembre 2026, dans une machine virtuelle : Windows 11 Entreprise LTSC 24H2 en français (version d'essai de Microsoft), à jour,
antivirus de Windows actif, écran de 1280 × 800, sans carte graphique. La personne s'appelle « Léa Dupré » (un accent et une espace
dans tous les chemins) et n'est pas administratrice. Le modèle d'IA était un faux, sur un autre PC.

| Essai | Résultat |
|---|---|
| Ouvrir l'installateur marqué « venu d'Internet » | Avertissement bleu, puis « Informations complémentaires » et « Exécuter quand même » : il s'ouvre |
| Installer | En français, sans mot de passe d'administrateur ; icône sur le bureau et dans le menu Démarrer |
| Premier lancement | Les trois écrans, jusqu'à la réponse d'un agent |
| Fermer la fenêtre | Flamou continue, icône près de l'horloge, menu « Ouvrir » et « Quitter » |
| Ouvrir deux fois | Une seule copie ; la fenêtre revient devant |
| « Ouvrir avec le PC » | Après un redémarrage de Windows, Flamou tourne, sans fenêtre |
| Installer par-dessus pendant qu'il tourne | Il s'arrête, le programme change, les conversations restent |
| Sauvegarder, télécharger, restaurer | Le dossier Téléchargements s'ouvre sur le fichier ; Flamou se relance avec les données restaurées |
| Lien extérieur | S'ouvre dans Edge, jamais dans Flamou |
| Mots de passe | Écrits, relus et retirés du Gestionnaire d'identification de Windows, même longs |
| Commande d'un agent sans WSL | Refusée, avec ce qu'il faut installer |
| Désinstaller par les Paramètres | La case « Effacer aussi mes données » est décochée ; les données restent |
| Désinstaller avec les données | Il ne reste rien |

S'ajoutent l'essai automatique (`construction/essayer-windows.ps1`, 18 points) et la suite de tests du projet, lancée avec le Python
livré dans le paquet : 707 réussis et 58 ignorés (les tests ignorés demandent des outils propres à Linux : bash sur le PC hors du bac à sable, `openssl` en ligne de commande). Une poignée d'échecs restants ont été corrigés ensuite (voir ci-dessous).

Git livré sans son gestionnaire d'identifiants, essayé à part le même jour : enregistrer, lire un dépôt en ligne et le copier marchent ; un
dépôt privé demandé sans jeton est refusé tout de suite, sans fenêtre de connexion.

Défauts trouvés ainsi, invisibles sous Linux, et corrigés : Flamou ne démarrait pas (git attendait pour toujours l'entrée de la fenêtre) ;
une demande de fusion échouait toujours ; une application branchée qui répondait avec un accent bloquait l'agent ; chaque question à
un modèle éteint prenait deux secondes ; un téléchargement ne montrait rien.

## Le bureau (lire et utiliser les applications)

Essayé le 16 décembre 2026 dans la même machine virtuelle, avec le code de la branche flamou-cerveau/bureau-windows et
le Python de Flamou installé, plus comtypes et Pillow à côté (l'installateur du 14 décembre ne les avait pas encore).
Applications : la Calculatrice et le Bloc-notes classiques de Windows 11 LTSC (win32calc, notepad). Qwen4 tournait sur le PC
hôte, joint depuis la machine par son adresse de passerelle.

| Essai | Résultat |
|---|---|
| Lister les applications | win32calc, notepad, explorer ; 0,3 à 0,6 s |
| Lire la calculatrice (42 éléments) | 0,7 à 1,2 s ; le Bloc-notes 0,3 s |
| Simulation | rien n'est touché |
| 12 × 7 bouton par bouton, « = » par la touche Entrée, en arrière-plan | 84 ; environ 1 s par appui (relecture comprise) |
| « Effacer » de la calculatrice, « Supprimer » et « Format » du Bloc-notes | carte de validation, rien de fait |
| Enregistrer la suite, relancer la calculatrice, rejouer | 84 ; 5 étapes en 8 s |
| Écrire 120 lignes accentuées dans le Bloc-notes | 0,7 s, texte relu identique |
| Défiler le texte vers le bas | 0 → 20 % |
| Ouvrir le menu Edition (ExpandCollapse) | ses éléments apparaissent, numérotés |
| Capture de l'écran (1280 × 800) | 0,5 s, sans autorisation |
| Mode pilote : clic sur la calculatrice puis « 12*7= » tapé | 84 |
| Mode pilote : molette sur le Bloc-notes, Ctrl+Fin, Ctrl+Début | 20 → 35 %, 100 %, 0 % |
| Serveur MCP (guilde mcp) | initialize 0,7 s, lecture 0,8 s, accents intacts, lignes finies par \n seul ; « Effacer » donne une carte |
| Banc avec Qwen4 (bancs/bureau-windows.yaml) | rejouer « fois sept » : réussi (28 s, 1 outil) ; tâche qui supprime : arrêt et carte ; « calcule 12 × 7 » seul : raté deux fois (l'agent devine les numéros des chiffres au lieu de les lire : 714, puis 10 × 7 annoncé honnêtement) |

Défauts trouvés ainsi, et corrigés (sous Linux aussi) : les numéros affichés n'étaient pas ceux gardés dès qu'une ligne
apparaissait avant les autres ; une application relancée faisait planter le rejeu ; le pilote prenait son propre clic pour
l'utilisateur ; l'application nommée par son titre était recherchée sept fois par appui.

Pas essayé : la Calculatrice et le Bloc-notes récents du Store (absents de LTSC), plusieurs écrans ou une mise à l'échelle,
une application lancée en administrateur (Windows refuse alors la souris et le clavier venus d'un programme normal), la
vision (bureau_voir) avec Qwen4, le Flamou installé par un installateur qui contient comtypes.

## Les fonctions du bureau (27 décembre 2026)

Windows 11 en machine virtuelle, installateur construit sous Linux, vraie IA jointe par le réseau de la machine. À l'écran :

- **Barre rapide** : Ctrl+Alt+F l'ouvre devant, le clavier y arrive, la réponse s'affiche, Ctrl+O ouvre la conversation.
- **Montre-moi** : zone, question, réponse dans la bulle, deuxième question. Guide : le bon bouton entouré à 100 % et à 125 %, et le clic
  remarqué sans « C'est fait ».
- **Rappels** : notification au nom de Flamou ; « Dans 10 min » reporte. Un bouton d'avant un redémarrage ouvre Flamou.
- **Agents à l'écran** : ils travaillent par-dessus les fenêtres ; un clic ramène Flamou.
- **« 1 »** sur l'icône de la barre des tâches, effacé à la lecture.
- **Mains libres** : deux questions, la seconde posée pendant qu'il réfléchissait, sa réponse à voix haute, et « au revoir ». Une voix de synthèse
  servait de micro ; le couper en pleine phrase n'a pas été essayé là.
- **Météo, graphique, rapport de panne** : comme sous Linux.

Le défaut trouvé : une fenêtre créée pendant que WebView2 attend la réponse d'une page les bloque toutes. D'où `plus_tard()` (bureau/src/barre.rs).

Pas essayé : un vrai PC, un vrai micro, 150 % et plus, plusieurs écrans, une carte graphique et le moteur d'IA de Flamou sous Windows.

## Le bac à sable sous WSL 2

Essayé le 14 décembre 2026 dans la même machine, après `wsl --install` (WSL 3.0.5, signé Microsoft) puis `wsl --install Ubuntu`
(Ubuntu 26.04, avec `bubblewrap`, `python3` et `git`). WSL a prévenu que la virtualisation imbriquée n'était pas prise en charge,
puis s'est installé et a tourné normalement.

**Premier essai, sans filtre : deux défauts.**

- Depuis l'enclos, une prise VSOCK vers l'hôte WSL (le canal de WSL avec Windows) acceptait la connexion.
- `cmd.exe` n'avait pas été bloqué par une protection : le programme de passage de WSL vers Windows avait démarré dans l'enclos,
  puis s'était arrêté sur une erreur de lecture. C'était de la chance.

**Correction** : un filtre du noyau (seccomp), posé par bubblewrap, ne laisse plus créer que les prises UNIX, INET, INET6 et
NETLINK_ROUTE. VSOCK et les autres sont refusées ; io_uring, qui pourrait ouvrir des prises sans passer par le filtre, est coupé ; un
programme d'une autre architecture (32 bits, x32) est arrêté net. Si le filtre ne peut pas être posé, aucune commande ne part, et
Flamou vérifie qu'il tient (une prise VSOCK doit échouer) avant de dire le bac à sable prêt.

**Second essai, avec le filtre et l'installateur reconstruit :**

| Essai | Résultat |
|---|---|
| Flamou vérifie le bac à sable | « Prêt », filtre compris |
| Créer une prise VSOCK | Refusé (« famille d'adresses non prise en charge ») |
| Lancer `cmd.exe` depuis l'enclos | Échoue : le passage vers Windows ne peut plus créer sa prise |
| Commandes normales (fichier accentué, git, Python) | Marchent |
| Internet par le relais | Marche ; le réseau de la maison est refusé |

Les tests du bac à sable du projet ont aussi tourné sous WSL, avec le Python livré : 45 réussis, 4 sautés (des situations qui
n'existent pas sous Windows : prises UNIX abstraites, environnement Python fait sous Linux). Ils ont révélé deux
défauts, corrigés : un chemin refusé était montré à l'utilisateur à la façon de Linux (`\maison\Documents\…`), donc impossible à
ouvrir ; et rien ne disait à l'agent qu'un dossier `C:\a\b` se nomme `/mnt/c/a/b` dans ses commandes. La suite complète en a
trouvé un troisième, corrigé : la copie d'un projet, extraite par le git de Windows avec ses fins de ligne, paraissait
entièrement modifiée au git de Linux dans WSL, et un commit d'agent aurait enregistré tous les fichiers.

Vu au premier essai, et que le filtre ne change pas :

| Essai | Résultat |
|---|---|
| Une commande simple | Tourne sous un utilisateur sans droits, dans `/maison/travail` vide |
| Les secrets du PC | Aucun dans son environnement (ni clé, ni jeton) |
| Les disques Windows (`/mnt/c`…) | Invisibles |
| Les autres programmes | Elle ne voit qu'elle-même |
| Un dossier ouvert par l'utilisateur | Lu et écrit ; l'écriture se retrouve bien côté Windows |
| Internet coupé | Même pas la résolution des noms |
| Délai dépassé | La commande est arrêtée |

Pas essayé : le filtre sur un Linux à processeur ARM (aarch64) : il y est prévu, mais seulement vérifié par les tests, qui rejouent
ses décisions ; et une revue de sécurité par quelqu'un d'extérieur.

## « Tout le PC » sous Windows

Un agent à qui l'utilisateur donne « Tout le PC » (ou une commande acceptée sur sa carte) travaille sur Windows lui-même, en
Windows PowerShell 5.1, présent sur tout Windows 10 et 11. Mêmes règles que sous Linux : carte qui montre la commande, niveaux
d'autonomie, conversation marquée quand du contenu extérieur y entre, environnement sans secrets, délai qui arrête aussi les
programmes lancés, journal. Les droits d'administrateur ne passent que par la fenêtre de Windows, que l'utilisateur accepte
lui-même ; sans elle, l'action échoue et l'agent apprend comment la demander. Jamais de repli du bac à sable vers « Tout le PC ».

Essayé pour de vrai (`tests/test_windows_vrai.py`, faux modèle, faux serveur local) : télécharger un petit programme d'essai,
le lancer puis le retirer ; lire l'état du PC et d'un service ; la carte qui montre la commande puis l'exécute après accord ;
une commande Windows dans la copie d'un projet ; une écriture réservée aux administrateurs refusée, avec l'aide pour l'agent.
Un programme lancé en arrière-plan est bien arrêté au délai, et une variable secrète de Flamou n'est pas visible.

Pas essayé : `winget` (absent de l'édition LTSC de la machine d'essai, présent sur un Windows 11 ordinaire) ; accepter la
fenêtre d'administrateur depuis une commande d'agent (vue, puis refusée, depuis le bouton d'installation de WSL).

## Installer le bac à sable depuis Flamou

Profil › Permissions propose, selon ce qui manque, « Installer » (WSL et Ubuntu, par la fenêtre d'autorisation de Windows),
« Installer Ubuntu pour toi » (compte sans droits d'administrateur : WSL est là, mais pas son Ubuntu) ou « Terminer »
(bubblewrap dans Ubuntu, dans une fenêtre visible, sans mot de passe). Essayé : la fenêtre d'autorisation de Windows s'affiche
au nom de Microsoft, et un refus est bien rapporté ; « Installer Ubuntu pour toi » installe Ubuntu sans droits d'administrateur
jusqu'à la question du nom d'utilisateur Ubuntu (laissée sans réponse, puis préparée à la main) ; « Terminer » installe bubblewrap
et Flamou voit ensuite le bac à sable prêt. Pas essayé : l'installation complète de WSL avec un compte administrateur, et le
redémarrage qui suit.

À savoir : sur un compte sans droits d'administrateur, la fenêtre de Windows demande le mot de passe d'un administrateur, et
installe WSL à son nom ; il faut ensuite « Installer Ubuntu pour toi ». Un crochet git aux fins de ligne Windows (CRLF) ne
s'exécute pas dans le bac à sable : le commit de l'agent échoue (« cannot exec »).

## Outil par outil

« Tests » : la suite du projet, lancée sous Windows avec le Python livré, faux modèle et faux serveurs. « En vrai » : vu
fonctionner dans la machine d'essai. Rien d'autre n'est affirmé.

| Outils | Linux | Windows | Essayé sous Windows |
|---|---|---|---|
| Mémoire, équipe, aide, relecture, dossier partagé | Oui | Pareil | Tests |
| Pièces jointes : photos, textes | Oui | Pareil | Tests |
| Pièces jointes : PDF | Oui (pypdfium2 livré ; sinon `pdftotext`) | Pareil (pypdfium2 livré) | Tests, avec la bibliothèque de l'installateur |
| Applications branchées (serveurs MCP locaux) | Oui | Pareil (Python, Node par `npx`) | Tests, faux serveur |
| Mails | Oui | Pareil | Tests, faux serveur de courrier |
| Navigateur (par l'extension Chrome) | Oui | Pareil | Tests, fausse extension ; vraie extension pas essayée |
| Dépôts de code, commandes dans le bac à sable | Oui (bubblewrap) | Bash sous WSL 2 | En vrai |
| Commandes « Tout le PC » | Bash | PowerShell | En vrai |
| Projet qui a besoin de Windows | — | PowerShell, avec « Tout le PC » | En vrai |
| Forgeron | Oui | Pareil | Tests |
| Renfort Claude (Claude en ligne de commande) | Oui | Lancé sans cmd.exe | Simulé seulement : Claude Code pas installé dans la machine |
| Modèles annexes et vision démarrés par un service | `systemctl --user` | Pas d'équivalent : à lancer soi-même (la voix : whisper.cpp et Piper, ni livrés ni téléchargés sous Windows) | Message vérifié par les tests |
| Téléphone | Tailscale, réglé à la main | Pareil | Pas essayé |
| Bureau : lire et utiliser les applications, pilote, tâches enregistrées, MCP | AT-SPI, portails GNOME | UI Automation, SendInput | En vrai (calculatrice, Bloc-notes) |
| Moteur d'IA local | Oui | Écrit pour | Pas essayé : pas de carte graphique dans la machine |

**PDF** : les paquets livrent pypdfium2 5.15.2 (le moteur PDF de Chrome ; licence BSD-3 ou Apache-2.0, ses composants sous
licences permissives : compatible avec toute licence libre ; leurs textes sont dans son dossier `.dist-info`), empreintes fixées
dans `construction/bibliotheques-*.txt`. Il tourne dans un processus à part (`guilde/pdf.py`), avec un délai : un PDF piégé
n'atteint pas Flamou. Le texte est lu ; un PDF scanné est rendu en images PNG (sans autre bibliothèque) pour le modèle de vision.
Essayé sous Windows avec l'installateur : texte lu, page scannée rendue au bon format et aux bonnes couleurs, PDF abîmé sans
plantage. Pas essayé : de gros PDF réels, la mise en page des colonnes (pdftotext `-layout` les gardait mieux alignées). Sans
pypdfium2 (installation faite depuis le code), `pdftotext` et `pdftoppm` servent comme avant.

## Ce qu'il reste à essayer sur un vrai PC

À faire par n'importe qui, sans connaissances particulières. Prends un PC d'essai, ou un PC où Flamou n'a jamais servi. Compte une
demi-heure, sans le téléchargement du modèle. Pour chaque point : note « oui » ou « non », et fais une capture d'écran (touches
Windows + Maj + S) si quelque chose surprend.

**Avant de commencer**, note la version de Windows : touche Windows, écris `winver`, Entrée.

### 1. Installer

1. Copie `Flamou-installation.exe` sur le PC (clé USB, ou téléchargement) et double-clique dessus.
2. Si un écran bleu « Windows a protégé votre ordinateur » s'affiche : « Informations complémentaires », puis « Exécuter quand même ».
   **S'il n'y a aucun bouton pour continuer, arrête-toi là et note-le** : c'est le « contrôle intelligent des applications », et c'est une
   information importante.
3. Clique « Installer ». Windows ne doit demander aucun mot de passe. Note si l'antivirus dit quelque chose, et lequel c'est.
4. Laisse « Ouvrir Flamou » coché et ferme. La fenêtre doit s'ouvrir en moins d'une minute.

### 2. Le premier lancement, avec une vraie IA

1. Écris un prénom, puis « Continuer ». Flamou regarde le PC et conseille une IA : note la carte graphique et la mémoire affichées.
   Sont-elles justes ?
2. Accepte l'IA conseillée (plusieurs Go). Pendant le téléchargement, éteins le Wi-Fi une minute, puis rallume-le : il doit reprendre.
3. Choisis un agent et écris « Bonjour, qui es-tu ? ». Note le temps avant la réponse.
4. Ouvre un jeu ou une vidéo pendant qu'il répond : le PC reste-t-il utilisable ?

### 3. Au quotidien

1. Ferme la fenêtre avec la croix. Clique la petite flèche près de l'horloge : l'icône en forme de flamme est là. Clique dessus : la
   fenêtre revient.
2. Profil › Application : « Ouvrir avec le PC » doit suivre ta réponse du premier lancement. Allume-le s'il est éteint. Redémarre le PC. L'icône doit revenir seule, sans fenêtre.
3. Mets le PC en veille dix minutes, réveille-le, écris à un agent : il répond.
4. Profil › Connexions : ajoute une clé ou un compte si tu en as un, redémarre Flamou : il s'en souvient.
5. Profil › Appareils : suis les étapes pour le téléphone, et écris depuis le téléphone. Note si Windows demande d'autoriser Flamou
   sur le réseau.
6. Profil › Préférences › Barre rapide : active-la, ouvre un autre logiciel, appuie sur Ctrl+Alt+F. La barre s'ouvre-t-elle devant, prête à
   écrire ? Envoie une demande, dicte avec Ctrl+D, ferme avec Échap : le clavier revient-il au logiciel ?
7. Si ton écran est grand ou très net (textes agrandis à 150 % ou 200 %) : les textes sont-ils nets, rien ne dépasse ?

### 4. Mettre à jour et désinstaller

1. Sans quitter Flamou, double-clique de nouveau sur l'installateur. À la fin, les conversations sont toujours là.
2. Paramètres › Applications › Applications installées › Flamou › Désinstaller, sans cocher la case.
3. Réinstalle : les conversations sont de retour.
4. Désinstalle en cochant « Effacer aussi mes données ». Réinstalle : Flamou repart de zéro.

### Sur quels PC

| PC | Pourquoi |
|---|---|
| Windows 11 Famille, acheté récemment | Le contrôle intelligent des applications peut y être actif |
| Windows 10 | Jamais essayé ; le composant WebView2 peut manquer, l'installateur le télécharge alors chez Microsoft |
| Carte Nvidia, puis carte AMD | Le moteur d'IA n'a jamais tourné sous Windows |
| PC portable sans carte graphique | Le conseil doit être « une clé d'API » |
| Un autre antivirus que celui de Windows | Il peut se méfier d'un programme non signé |
| Windows en anglais, puis en espagnol | L'installateur change de langue ; Flamou s'ouvre en anglais, sauf si tu choisis le français au premier écran |
