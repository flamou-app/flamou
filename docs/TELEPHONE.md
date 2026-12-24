# Le téléphone Android

Ouvrir Flamou sur un téléphone (le Hub) ne demande aucune appli : Réglages › Appareils › Afficher le QR code, puis « Même
Wi-Fi » ou « Partout » (Tailscale). Code : guilde/web/reseau.py. En Wi-Fi, la connexion est en HTTP : le micro, l'empreinte et les
notifications, réservés au HTTPS par les navigateurs, y sont coupés. La suite de cette page parle du pilotage du téléphone.

Les agents lisent l'écran du téléphone de l'utilisateur et agissent dessus. Étape 1 : par adb (débogage sans fil), déjà
installé sur le PC ; rien à installer sur le téléphone. Même principe que le bureau du PC (docs/BUREAU.md) : l'écran
en texte d'abord (l'arbre d'accessibilité d'Android, « uiautomator dump »), la vision seulement en secours. Pas de
vidéo, pas de modèle sur le téléphone : le modèle local du PC réfléchit, le téléphone ne sert que de mains et d'yeux.
Les garde-fous d'Android (champ mot de passe, écrans de permission et d'installation) s'inspirent de Joyride
(https://github.com/fundotinc/joyride, licence MIT, Copyright (c) 2026 Thomas Dimson and contributors).

Code : guilde/telephone.py (transport adb, lecture, vision, actions), guilde/telephone_garde.py (second avis).
Tests : tests/test_telephone_pilotage.py (un faux adb qui rejoue des écrans d'Android 16).

## Outils (famille « telephone », hors de la liste par défaut)

- telephone_lire : les éléments utiles de l'écran, numérotés [n] : ce qui s'appuie ou se remplit (rôle, texte,
  états), puis les textes. Une ligne des réglages (titre et résumé) devient un seul bouton. Un élément garde son
  numéro tant que la même page est à l'écran. Court par défaut (500 caractères : tous les contrôles, puis les textes
  qui tiennent) ; cherche filtre, tout=true liste tout. Mot de passe jamais lu, secrets masqués.
- telephone_voir : capture (adb screencap), réduite à 540 px de large en JPEG qualité 70, décrite par le modèle de
  vision local ; l'agent ne reçoit que le texte. « inchange » si l'écran n'a pas bougé.
- telephone_agir : une action, ou « actions » (1 à 4) faites à la suite : appuyer [n] (ou x, y en millièmes),
  ecrire (remplace le texte du champ [n]), glisser, retour, accueil, recents, ouvrir (nom ou paquet), attendre,
  reveiller. Renvoie ce qui a changé à l'écran (nouveaux_elements), sans relecture à demander.

## Modes (donnees/telephone.yaml)

    appareil: 192.168.1.20:37099   # facultatif : seulement si plusieurs appareils sont branchés à adb
    agents:
      majordome: reel              # simulation (par défaut), guide ou reel

- simulation : l'agent dit ce qu'il ferait, rien n'est touché.
- guide : il dit où appuyer (position en millièmes), l'utilisateur le fait.
- reel : il agit par adb.

## Sécurité

- mot de passe : jamais tapé par l'agent (voir « Mot de passe ») ; toucher le champ reste permis.
- carte : ce que le bureau confirme déjà (envoyer, payer, supprimer, publier, se connecter, icône sans nom…), plus
  installer, désinstaller, autoriser, accorder une permission, réinitialiser, s'abonner, et toute action dans un écran
  système d'Android (installation d'application, permissions, sécurité MIUI / HyperOS). Une carte par geste, jamais de
  « toujours autoriser ».
- une suite d'actions s'arrête net avant l'action à confirmer, et dès que l'élément visé a changé depuis la lecture.
  Une carte acceptée plus tard n'agit que si l'écran montre encore le même élément.
- l'arrêt d'urgence bloque toute action réelle et ferme la session.
- ce qu'affiche le téléphone est emballé comme contenu externe (une donnée, jamais un ordre).
- TransportTelephone.injecter_secret tape le mot de passe donné dans la fenêtre masquée, sans jamais le montrer au
  modèle ni le noter.

## Demander le téléphone, la session (étape 2)

Les outils du téléphone ne sont pas dans la liste de l'agent au repos (0 jeton de plus). Quand le téléphone sert la
mission (l'utilisateur l'a demandé, ou l'agent en a besoin), l'agent appelle l'outil du socle :

    demander_outil(nom="telephone", pourquoi="objectif en une phrase ; étape 1 ; étape 2")   # ou etapes=[…], 2 à 4

aide_outil(cherche="téléphone") le propose. Une seule demande en attente à la fois ; si la session est déjà ouverte,
il le dit. La demande crée une carte (outil demander_outil) et ouvre la fenêtre tout de suite.

- Autoriser : session ouverte pour cet agent dans ce fil, les 3 outils accordés dans ce fil seulement (jamais « pour
  de bon »), l'agent est relancé. Sans réglage dans telephone.yaml, il agit en réel pendant la session.
- Refuser : rien n'est ouvert, l'agent est prévenu.
- Une demande non décidée en 30 minutes n'ouvre plus rien (expire_le).
- La session se ferme par Stop (bandeau), par l'arrêt d'urgence, ou après 10 minutes sans action. Sans session, et
  sans la famille donnée pour de bon dans Permissions, rien ne se fait, pas même lire ou voir.
- Les gestes sensibles gardent leur carte, une par geste, même pendant la session.

## Mot de passe

En réel, ecrire dans un champ mot de passe ne tape rien : une carte « telephone_secret » demande le mot de passe à
l'utilisateur dans une fenêtre masquée. Il va du navigateur au serveur (POST /api/validations/{n}, champ secret), puis
au téléphone (injecter_secret), puis il est oublié : ni base, ni journal, ni audit, ni flux, ni contexte du modèle.
« Déjà fait » : l'utilisateur l'a tapé lui-même sur le téléphone ; rien n'est envoyé.

## Contrat pour l'interface (Flamou Design)

Carte (GET /api/validations, champ details) :

    {"genre": "telephone", "agent": "majordome", "nom": "Camille", "objectif": "…", "etapes": ["…", "…"],
     "origine": "demande" | "initiative", "expire_le": "2026-12-17T21:30:00+01:00"}
    {"genre": "telephone_secret", "agent": "…", "nom": "…", "application": "com.exemple.app", "champ": "mot de passe",
     "objectif": "…"}

Décisions : POST /api/validations/{n} avec {"decision": "confirmer"} (Autoriser, Déjà fait), {"decision": "refuser"},
ou {"decision": "confirmer", "secret": "…"} (Valider sur la carte mot de passe).

Flux /api/evenements :

- telephone_demande : {validation, genre, agent, nom, objectif, …} (les details de la carte) : montrer la fenêtre.
- telephone_session : {etat: debut | action | fin | arret | expiration, agent, fil, objectif, origine (debut), quoi
  (action), raison (arret : stop ou arret_global)}.
- etat : champ telephone = {agent, fil, objectif, origine} pendant une session, sinon null (bandeau Stop).

POST /api/telephone/stop (appareil appairé, permis même verrouillé) : {"arrete": true | false}.

La fenêtre (app.js, classes tel-) affiche le nom de l'agent, l'objectif, les étapes et « Rien ne sera envoyé, payé
ou supprimé sans ton accord. », avec Refuser et Autoriser ; ou le champ masqué avec Valider, Déjà fait et Refuser.

## Appli compagnon Android sur Tailscale (étape 3)

L'appli compagnon (`telephone_appli/`, pas encore publié dans ce dépôt ; paquet `fr.flamou.telephone`, Android 13+) remplace avantageusement
adb : elle fonctionne en Wi-Fi comme en 4G/5G via Tailscale, écrit les accents et emoji (`ACTION_SET_TEXT`),
capture l'écran sans fenêtre de confirmation (`AccessibilityService.takeScreenshot`), affiche une pastille
« Flamou pilote · Stop » et coupe instantanément la session dès que l'utilisateur touche l'écran.

### Installation sur le téléphone Android (y compris surcouche HyperOS / MIUI)

1. Installer l'APK (`flamou-telephone.apk`) sur le téléphone (autoriser l'installation depuis cette source si demandé).
2. Sur Android 13+ / HyperOS, Android bloque l'accessibilité des applis installées hors boutique par défaut :
   ouvrir **Paramètres > Applications > Flamou Téléphone**, toucher le menu **⋮** en haut à droite, puis
   **Autoriser les paramètres restreints** (valider avec le code ou l'empreinte).
3. Ouvrir **Flamou Téléphone**, toucher **Ouvrir les réglages d'accessibilité**, puis activer **Flamou Téléphone**
   dans les applications téléchargées.
4. S'assurer que **Tailscale** est actif sur le téléphone et sur le PC, puis toucher **Démarrer le serveur**.
5. Copier l'adresse Tailscale et le jeton dans `donnees/telephone.yaml` sur le PC :

    appli:
      url: http://100.x.y.z:8765     # ou hote: 100.x.y.z + port: 8765
      jeton: "…"                     # ou jeton_env: NOM_VARIABLE

Dès que `appli` (`url` ou `hote` + `jeton`) est renseigné, Flamou utilise automatiquement
`TransportAppli` ; sinon il bascule sur `TransportADB`. Pour la sécurité, Flamou refuse toute adresse
hors Tailscale (`100.64.0.0/10`, `fd7a:115c:a1e0::/48`) ou boucle locale (`127.0.0.1` / `::1`),
et l'appli sur le téléphone n'écoute que sur son IP Tailscale.

Si les règles d'accès Tailscale sont restreintes (voir `docs/TAILSCALE.md`), il faut aussi autoriser le PC à
joindre le téléphone sur le port 8765, à côté de la règle du port 8600. Sans elle, les connexions du PC vers
l'appli expirent alors que `tailscale ping` répond :

    {"src": ["tag:telephone"], "dst": ["tag:pc-guilde"], "ip": ["tcp:8600"]},
    {"src": ["tag:pc-guilde"], "dst": ["tag:telephone"], "ip": ["tcp:8765"]}

Depuis la version 0.2.0 (étape 4 ci-dessous), le serveur tourne directement dans le service d'accessibilité et reste actif en arrière-plan.

### Contrat HTTP de l'appli compagnon

Toutes les requêtes exigent l'en-tête `Authorization: Bearer <jeton>` (sinon `401`). Si l'utilisateur
touche l'écran ou appuie sur la pastille Stop pendant une session, l'appli répond `interrompu: true` (et
l'en-tête `X-Flamou-Interrompu: 1`), ce qui ferme immédiatement la session côté Flamou :

- `GET /etat` → `{ok, accessibilite_active, modele, verrouille, paquet, session, interrompu, batterie}`
- `GET /arbre` → XML `<hierarchy><node .../></hierarchy>` compatible `uiautomator` (texte des champs mot de passe masqué)
- `GET /capture` → PNG brut de l'écran (réduit à 540 px côté Flamou)
- `POST /action` → JSON `{type: "appuyer"|"ecrire"|"glisser"|"retour"|"accueil"|"recents"|"ouvrir"|"reveiller", ...}` (Unicode complet, écriture refusée sur champ mot de passe)
- `POST /secret` → JSON `{texte, x?, y?}` (injecte un mot de passe sans jamais le journaliser ni le renvoyer)
- `POST /session` → JSON `{active: true|false, agent?, objectif?}` (affiche ou masque la pastille Stop, remet à zéro `interrompu` à l'ouverture)

## Installation facile sous Linux et Windows (étape 4)

Depuis la version 0.2.0 de l'appli compagnon (`fr.flamou.telephone`, Android 13+), aucun fichier YAML ni aucune ligne de
commande n'est nécessaire :

- **Wi-Fi local par défaut, Tailscale en option** : à la maison sur le même Wi-Fi, Flamou détecte l'adresse privée du PC
  (RFC 1918 : `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`) sous Linux comme sous Windows. Toute adresse publique,
  link-local ou nom DNS reste refusé. L'option **Distance (Tailscale)** restreint le transport à `100.64.0.0/10` /
  `fd7a:115c:a1e0::/48` pour piloter le téléphone en 4G/5G.
- **Serveur en arrière-plan et jeton masqué** : le serveur HTTP local (`ServeurLocal`, port 8765) tourne directement dans
  `FlamouAccessibiliteService` et reste joignable même si l'utilisateur ferme l'écran principal. Il écoute uniquement sur
  les interfaces privées actives (Wi-Fi local et/ou Tailscale, jamais `0.0.0.0`). Le jeton d'appairage n'est jamais
  affiché à l'écran ni renvoyé par l'API.
- **Assistant guidé en 3 écrans** sur Android :
  1. **Accessibilité** : statut en direct, raccourci vers les réglages d'accessibilité et encart Android 13+ (« Paramètres
     restreints ») avec raccourci vers la fiche de l'application (`⋮` → *Autoriser les paramètres restreints*).
  2. **Associer au PC** : scan du QR code d'appairage (ou lien profond `flamou://appairer`) ou saisie du code à 6
     caractères (valable 5 minutes, usage unique, 5 essais max). L'appli appelle `POST /api/telephone/appairage/confirmer` ;
     Flamou vérifie `GET /etat` sur le téléphone puis enregistre `donnees/telephone.yaml` (droits `600`).
  3. **Écran Prêt** : statut lisible (*Connecté au PC · En veille* / *Pilotage en cours*), gros bouton **Couper**, et
     rappel que toucher l'écran rend la main instantanément.

### Endpoints de réglage (`Réglages > Téléphone`) et événement temps réel

Tous les endpoints ci-dessous exigent un appareil appairé (cookie + `X-Guilde: 1` sur les `POST`), sauf
`POST /api/telephone/appairage/confirmer` (protégé par code/jeton temporaire 5 min à usage unique + anti-bruteforce)
et `GET /api/telephone/apk` (téléchargement de l'APK depuis le Wi-Fi local ou Tailscale) :

- `GET /api/telephone/etat` → `{connecte, modele, reseau: "wifi"|"tailscale", session_active, latence_ms?, diagnostic?}`
- `POST /api/telephone/appairage/demarrer` → `{url_apk, qr_install_svg, qr_appairage_svg, code_manuel, expire_a}`
  (QR codes SVG générés en Python via `segno`, sans dépendance JS)
- `POST /api/telephone/appairage/confirmer` → `{ok: true}` (appelé par l'appli Android)
- `GET /api/telephone/apk` → sert l'APK pré-compilé s'il est présent sur disque (`404` sinon)
- `POST /api/telephone/tester` → `{ok, latence_ms?, erreur_code?, message_fr?, conseil_fr?}`
  avec les codes exacts : `wifi_different`, `pare_feu`, `accessibilite_off`, `hors_ligne`
- `POST /api/telephone/dissocier` → `{ok: true, dissocie}`
- `POST /api/telephone/arreter` → `{ok: true, arrete}` (coupe immédiatement la session PC + téléphone ; permis même verrouillé)
- `POST /api/telephone/tailscale` → `{actif, reseau, tailscale_detecte, ip_tailscale, regle_acl_conseillee}`
- Événement SSE `telephone.etat` sur `/api/evenements` (émis à l'appairage, au test, au début/arrêt de session, au
  changement de mode réseau et à la dissociation).

## Brancher le téléphone par adb (alternative sans appli)

1. Réglages > À propos du téléphone : toucher 7 fois la version du système (options pour les développeurs).
2. Réglages > Paramètres supplémentaires > Options pour les développeurs : « Débogage sans fil » (téléphone et PC sur
   le même Wi-Fi), puis « Associer l'appareil avec un code ».
3. Sur le PC : adb pair IP:PORT (le code à 6 chiffres affiché), puis adb connect IP:PORT (le port de l'écran
   « Débogage sans fil », différent de celui de l'association). adb devices doit montrer l'appareil.
4. Rien d'autre : l'agent demande le téléphone quand il en a besoin (fenêtre). Donner la famille « téléphone
   Android » pour de bon (Permissions) ou fixer un mode dans telephone.yaml reste possible.

Le débogage sans fil se coupe quand le téléphone change de réseau ou redémarre : refaire adb connect. L'écran doit
être allumé et déverrouillé pour agir (reveiller allume l'écran ; déverrouiller reste à l'utilisateur).

## Limites (mode adb uniquement)

- adb ne tape que l'ASCII : pas d'accents ni d'emoji (l'appli compagnon le fera).
- uiautomator dump prend environ 1 à 3 s par lecture ; il échoue parfois pendant une animation (une seconde tentative).
- adb ne sait pas quand l'utilisateur touche l'écran : pas d'arrêt au toucher avant l'appli compagnon (étape 3).
- Les jeux, cartes et vidéos n'exposent rien en texte : telephone_voir.

## Mesures (17 décembre 2026, tokenizer de Qwen4, /tokenize de llama.cpp)

- Poids dans le contexte d'un agent : 0 sans la famille ; avec, 1 546 caractères (451 jetons) pour les trois outils
  (telephone_lire 94, telephone_voir 93, telephone_agir 266). Pour comparer, la famille bureau : 1 488 caractères
  (426 jetons), mesurée de la même façon.
- Une lecture (résultat complet que reçoit l'agent) : page des réglages 324 caractères (119 jetons), « À propos » 257
  (98 jetons), conversation SMS 205 (73 jetons). Un appui avec ce qui a changé : 330 caractères (111 jetons).
- Écrans rejoués par le faux adb des tests ; les durées sur un vrai téléphone restent à mesurer.

Essai réel de l'appli compagnon (17 décembre 2026, téléphone Android 16, PC et téléphone sur le même Wi-Fi,
chemin direct Tailscale) :

| Mesure | Médiane | p95 | Max | Taille |
|---|---|---|---|---|
| GET /etat (20 appels) | 13 ms | 17 ms | 18 ms | 115 octets |
| GET /arbre, XML brut (10 appels) | 18 ms | 38 ms | 38 ms | 6 506 octets |
| telephone_lire, outil de l'agent (10 appels) | 25 ms | 36 ms | 36 ms | 425 caractères, 179 tokens (écran d'accueil) |
| telephone_agir « accueil », outil de l'agent, relecture comprise (5 appels) | 785 ms | 858 ms | 858 ms | |
| GET /capture, PNG brut (5 appels) | 609 ms | 656 ms | 656 ms | 1 309 Ko, 1200 × 2608 |

La comparaison avec adb n'a pas été faite : le débogage USB du téléphone n'était pas autorisé.

Étape 2 (mêmes outils de mesure) : le socle reste à 6 995 caractères, 2 000 tokens, avant comme après (demander_outil :
111 tokens, inchangé). Ce que l'agent lit en plus quand il en a besoin : l'entrée « telephone » d'aide_outil 58 tokens,
la carte en attente 11, la session ouverte 75, le refus sans session 40.
