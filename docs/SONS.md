# Les sons de Flamou

La clochette de validation, le message reçu, le babil des agents et les sons restants (brindille, envoi, erreur, étincelles, réflexion, sommeil) sont **synthétisés dans le navigateur** avec la Web Audio API, dans `guilde/web/statique/sons.js`.
Le zip de la tente, le hibou et les pas sont des **enregistrements sous licence Creative Commons 0**, joués tels quels (les pas, accélérés 1,5 fois à la lecture, sans toucher au fichier). Le feu de camp (`sons/feu-camp.ogg`) et les grillons (`sons/grillons.ogg`) sont aussi CC0, mais ils ne sont plus joués : voir « Le feu retiré » et « Les grillons retirés ».
Aucun son n'est tiré d'une œuvre existante sous droits.

## Les sons et ce qui les déclenche

| Son | Famille | Déclencheur réel | Anti-rafale |
|---|---|---|---|
| Feu de camp : l'enregistrement `sons/feu-camp.ogg`, **retiré de l'application** : son crépitement restait en fond, et il a été enlevé à la demande. Le fichier reste en place, `jouerFeu()` aussi (page d'essai), mais l'application ne le charge plus et ne le lance plus (`veiller()` dans sons.js) | ambiance | plus joué | — |
| Clochette de camp (4 partiels inharmoniques, deux coups), synthétisée | interface | `app.js`, `brancherEvenements()`, évènement SSE `etat` : le nombre de cartes de validation en attente (`validations`, calculé par `instantane()` dans serveur.py) augmente | 4 s |
| Carillon de bois (deux notes, une quarte), synthétisé | interface | `app.js`, `brancherEvenements()`, évènement SSE `message` dont la notification (`d.notif`, choisie par `choisir_notification()`) désigne cet appareil ; sauf la carte de validation, qui a sa clochette | 1,5 s |
| Babil d'un agent (3 à 7 syllabes tonales, hauteur propre à chaque agent, tirée de son identifiant), synthétisé | agents | `app.js`, `brancherEvenements()`, évènement SSE `message` d'un agent dans un salon, un échange entre agents (`dm:`) ou une tâche, sans notification pour toi (le travail entre agents) | 1,2 s pour tous, 3,5 s par agent |
| Zip de la tente : l'enregistrement `sons/zip-tente.ogg` (gain de mixage 4,8), puis la toile qui froisse (synthétisée) | agents | `app.js`, `router()`, quand `entrerDansLaTente()` (tente.js, `entrer()`) lance l'animation. Dans le fichier, le zip commence dès le début et ses dernières dents s'éteignent vers 0,80 s (`ZIP_FIN`) ; il est donc lancé à 1 730 − 800 = 930 ms, pendant l'approche, pour finir quand le rabat est fermé (`ENTREE.ferme` finit à 1 730 ms). Le froissement suit l'ouverture du rabat (`ENTREE.ouvre`, 1 730 à 2 150 ms). S'arrête si l'on va ailleurs (`couperTente()`) | 1,5 s |
| Sortie de la tente : le même zip `sons/zip-tente.ogg`, tel quel (vitesse 1, gain 4,8), puis la toile qui froisse (synthétisée, 0,42 à 0,74 s) | agents | `app.js`, `router()`, après `await vue(arg)` et `sortie.arriver()` : quand l'animation de sortie (tente.js, `quitter()`, 1 100 ms) démarre vraiment. `quitter()` lui-même ne fait que mesurer et poser le décor, avant le chargement de la vue ; le son suit donc `arriver()`, l'instant où la tente commence à grandir. Pas de rabat à la sortie : le zip part au début, on sort par la porte de la tente. Ses dents utiles durent 0,8 s, il tient dans l'animation ; seule la fin du fichier, presque silencieuse (jusqu'à 1,37 s), dépasse d'environ 0,25 s, donc on ne l'avance pas. La toile froisse quand la tente nous dépasse : son opacité tombe de moitié vers 0,45 à 0,53 de l'animation (calculé sur `trajet()`). L'ambiance (feu, grillons) joue aussi dans la tente ; à la sortie elle redescend un instant (à 25 %, constante 60 ms) puis revient en fondu, à peu près pleine à 1 100 ms, quand le campement est en place. Mode calme (pas d'animation, simple fondu) : le zip seul. S'arrête si l'on va ailleurs ou si l'on rentre (`couperTente()`), qui rend aussi tout de suite son niveau à l'ambiance | 1,5 s ; 700 ms au moins entre une entrée et une sortie, dans un sens ou dans l'autre |
| Brindille : un toc de bois très court et sec (vers 1 750 Hz), synthétisé | interface | sons.js, écoute des click sur quelques actions seulement : les décisions d'une carte de validation (data-decision : confirmer, refuser, toujours autoriser, modifier), « Relancer » une tâche bloquée et « Lancer » une routine (data-action). Jamais sur chaque bouton : navigation, fermetures, réglages et envoi de message restent muets | 140 ms |
| Envoi : proposition A par défaut, un souffle d'air doux qui monte puis s'éloigne (B : papier léger ; C : toile légère ; à choisir par Ancien dans la page d'essai), synthétisé | interface | `app.js`, envoi réussi : compositeur du campement (ligne 254) et saisie d'une conversation (ligne 932). Un envoi refusé ne fait pas ce son, il passe par l'erreur | 400 ms |
| Erreur douce : deux notes graves feutrées qui descendent (triangle vers 330 Hz, passe-bas à 900 Hz), jamais un bip, synthétisée | interface | `app.js`, `erreur()` (ligne 84) : chaque erreur montrée en toast | 1,5 s |
| Étincelles : une petite gerbe de crépitements et trois notes de bois qui montent, synthétisées | interface | `app.js`, `brancherEvenements()`, évènement SSE `message` de la guilde « T-n « … » est terminée par … » (ligne 3138), le même texte que `evtTache` reconnaît | 3 s |
| Réflexion : proposition A par défaut, un fredonnement de bois très discret, deux notes douces et graves (B : plume qui gratte ; C : froissement léger ; à choisir par Ancien dans la page d'essai), synthétisée | agents | sons.js, `etats()`, appelé par `app.js` ligne 3116 sur l'évènement SSE `etat` : seulement tant qu'un agent est vraiment `reflechit`, `navigue` ou `range` (états de `etats_agents()`, serveur.py). Premier froissement 2,5 à 6 s après le début du travail, puis un toutes les 14 à 26 s ; le serveur n'envoie l'état que lorsqu'il change, une horloge d'une seconde espace donc les suivants | 14 s |
| Sommeil : seulement la seconde moitié de l'ancien son, gardée par Ancien : la note douce et grave qui s'éteint (environ 2,1 s), avec sa montée naturelle de 0,25 s. Dans l'essai de 5,2 s, la moitié (2,6 s) tombe après la fin de la seconde respiration (vers 2,5 s) | agents | sons.js, `etats()` (`app.js` ligne 3116) : un agent passe à `dort`. Attention : `dort` veut dire agent **désactivé** (`etat_agent` = `inactif`, serveur.py) ; l'avatar se couche et respire lentement | 8 s |
| Grillons : l'enregistrement `sons/grillons.ogg`, **retiré de l'application** : enlevé à la demande. Le fichier reste en place, `jouerGrillons()` aussi (page d'essai), mais l'application ne le charge plus et ne le lance plus (`veiller()` dans sons.js) | ambiance | plus joué | — |
| Hibou : l'enregistrement `sons/hibou.ogg`, un appel lointain (gain 0,55, passe-bas à 1 600 Hz), hauteur ±5 % et volume ±20 % | ambiance | Au hasard, toutes les 2 à 5 minutes, le premier après 1 à 3 minutes ; jamais en mode calme ni onglet caché (`veiller()`) | jamais deux à la fois : le suivant attend au moins 2 minutes |
| Pas dans l'herbe : l'enregistrement `sons/pas-herbe.ogg`, lu à la vitesse 1,5 (`playbackRate`), gain 1,4 | agents | `SONS.pas()`, **appelé nulle part pour l'instant** : aucun évènement de pas n'existe. Muet en mode calme | 300 ms |

Chaque déclenchement des sons synthétisés varie un peu en hauteur et en volume.

Les sons restants suivent le volume général, le bouton couper et l'onglet caché, comme les premiers. Chacun ne joue qu'un à la fois, avec le délai du tableau.

Pas encore branché : les pas. La marche existe dans l'établi : `partir(id, pts, loin)` (etabli.js, vers la ligne 264), appelée par `aller()` et `rejoindre()`, et le retour `revenir()`. Flamou Avatars pourrait appeler `SONS.pas(id)` au début de chaque déplacement dans `partir()` et dans `revenir()`, en donnant l'identifiant de l'agent qui marche ; l'enregistrement dure environ 2,4 s à la vitesse 1,5, alors qu'un déplacement dure de 0,65 à 1,9 s, donc un appel par déplacement suffit, pas un par pas. Pas de vent : Ancien n'en veut pas.

Les enregistrements sont chargés (`fetch` puis `decodeAudioData`) après le premier geste. Si un fichier manque ou ne se décode pas, ce son reste muet, sans casser l'application.
Le zip de la tente, à l'entrée comme à la sortie, commence doucement : son gain part à 7 % du niveau normal (`GAIN_ZIP` 4,8) et monte en courbe exponentielle, sans saut, jusqu'au niveau normal à 0,85 s dans le fichier, vers la fin de ses dents utiles, puis reste constant. C'est un fondu de gain dans le code (`fondreZip()`), le fichier n'est pas touché, et les instants ne changent pas. La fin du zip garde son niveau d'avant, donc le gain final n'a pas été relevé.
Les instants du rabat sont recopiés dans `RABAT` (sons.js) : si `ENTREE` change dans tente.js, les mettre à jour.

## Les enregistrements

Les fichiers viennent des aperçus HQ publics de Freesound, sous la même licence CC0 que les originaux. Ils ont seulement été convertis en Opus dans un conteneur .ogg : **aucune retouche** (pas de découpe, pas de fondu, pas d'égalisation, pas de normalisation). Le volume se règle par le gain de mixage, le calage par le moment de départ dans le code.

### `guilde/web/statique/sons/feu-camp.ogg`

- Titre : « Campfire 01 »
- Auteur : HECKFRICKER
- Page : https://freesound.org/people/HECKFRICKER/sounds/729395/
- Licence : Creative Commons 0
- Source : aperçu HQ https://cdn.freesound.org/previews/729/729395_12863902-hq.ogg (Vorbis, stéréo, 44,1 kHz, 109,0 s)
- Récupéré le 16/12/2026
- Conversion (stéréo gardé, pour ne rien perdre de l'image stéréo du feu) :

~~~
ffmpeg -i feu-1-729395.ogg -map_metadata -1 -c:a libopus -b:a 64k -vbr on -application audio feu-camp.ogg
~~~

- Résultat : Opus stéréo, 784 669 octets. Durée décodée 108,989 s, contre 108,999 s pour la source : l'encodeur Opus termine sur une trame incomplète, environ 10 ms plus courte. Le raccord de boucle reste sans saut notable (écart entre le dernier et le premier échantillon : 0,004).
- Aucune retouche.

### `guilde/web/statique/sons/zip-tente.ogg`

- Titre : « Zipper Weak Pull 01 »
- Auteur : Rudmer_Rotteveel
- Page : https://freesound.org/people/Rudmer_Rotteveel/sounds/536238/
- Licence : Creative Commons 0
- Source : aperçu HQ https://cdn.freesound.org/previews/536/536238_4921277-hq.mp3 (MP3, stéréo dont les deux canaux sont identiques, 44,1 kHz, 1,37 s)
- Récupéré le 16/12/2026
- Conversion (passé en mono : les deux canaux de la source sont identiques, donc rien n'est perdu) :

~~~
ffmpeg -i tente-1-536238.mp3 -map_metadata -1 -ac 1 -c:a libopus -b:a 48k -vbr on -application audio zip-tente.ogg
~~~

- Résultat : Opus mono, 6 898 octets, durée décodée 1,368 s, identique à la source.
- Aucune retouche.

### `guilde/web/statique/sons/grillons.ogg`

- Titre : « Outdoors_Night_CricketsLoop.wav »
- Auteur : MrFossy
- Page : https://freesound.org/people/MrFossy/sounds/521843/
- Licence : Creative Commons 0
- Source : aperçu HQ https://cdn.freesound.org/previews/521/521843_129727-hq.mp3 (MP3, stéréo, 9,8 s)
- Récupéré le 16/12/2026
- Conversion (mono) :

~~~
ffmpeg -i apercu-grillons-1-521843.mp3 -map_metadata -1 -ac 1 -c:a libopus -b:a 48k -vbr on -application audio grillons.ogg
~~~

- Résultat : Opus mono, 55 839 octets, durée décodée 9,767 s. Raccord de boucle sans saut notable (écart entre le dernier et le premier échantillon : environ −49 dB).
- Aucune retouche.

### `guilde/web/statique/sons/hibou.ogg`

- Titre : « Owl Hoot »
- Auteur : Breviceps
- Page : https://freesound.org/people/Breviceps/sounds/465697/
- Licence : Creative Commons 0
- Source : aperçu HQ https://cdn.freesound.org/previews/465/465697_9159316-hq.mp3 (MP3, stéréo, 4,4 s)
- Récupéré le 16/12/2026
- Conversion (mono) :

~~~
ffmpeg -i apercu-hibou-1-465697.mp3 -map_metadata -1 -ac 1 -c:a libopus -b:a 48k -vbr on -application audio hibou.ogg
~~~

- Résultat : Opus mono, 24 926 octets, durée décodée 4,393 s.
- Aucune retouche.

### `guilde/web/statique/sons/pas-herbe.ogg`

- Titre : « walk grass night 1 »
- Auteur : FOSSarts
- Page : https://freesound.org/people/FOSSarts/sounds/740145/
- Licence : Creative Commons 0
- Source : aperçu HQ https://cdn.freesound.org/previews/740/740145_14631530-hq.mp3 (MP3, stéréo, 3,6 s)
- Récupéré le 16/12/2026
- Conversion (mono) :

~~~
ffmpeg -i apercu-pas-1-740145.mp3 -map_metadata -1 -ac 1 -c:a libopus -b:a 48k -vbr on -application audio pas-herbe.ogg
~~~

- Résultat : Opus mono, 19 330 octets, durée décodée 3,56 s. L'accélération 1,5 se fait à la lecture (`playbackRate = 1.5`), pas dans le fichier.
- Aucune retouche.

Le serveur sert ces fichiers sous `/s/sons/…` (`FICHIERS_PUBLICS` et route `/s/{nom:path}` dans serveur.py) ; le service worker les met en cache à part.

## Réglages

- **Premier geste** : rien ne joue avant un clic, un toucher ou une touche (règle des navigateurs, Chrome Android compris).
- **Profil › Préférences › Sons du campement** : un interrupteur (couper, mémorisé dans `localStorage` « sons-coupes ») et un curseur de volume général (« sons-volume », 70 % par défaut).
- **Mode calme** (Animations des avatars coupées, ou « réduire les animations » du système) : l'ambiance se tait, les signaux restent. Parmi les sons restants, les courts (brindille, envoi, erreur) restent, les longs (étincelles, réflexion, sommeil) se taisent. Le hibou et les pas se taisent aussi.
- **Onglet caché** : le son est suspendu, et reprend au retour.
- Niveaux : ambiance 0,18 (baissée de 5 dB depuis 0,32, Ancien trouvait l'ambiance très forte), agents 0,5, interface 0,6, sous le volume général, puis un compresseur léger. Gains propres aux enregistrements : feu 3,2 (`GAIN_FEU`), zip 4,8 (`GAIN_ZIP`), grillons 0,2 (plus joués), hibou 0,55, pas 1,4.
- Mesures sur les rendus hors ligne, au volume par défaut (70 %) : le feu seul passe de −52,0 dB RMS (crête −9,3 dBFS) à −57,0 dB RMS (crête −14,3 dBFS), soit −5,0 dB. L'ambiance complète (feu et grillons, 30 s) est à −55,9 dB RMS : les grillons ajoutent environ 1 dB, ils restent sous le feu.

## Écouter sans l'application

`docs/sons-essai.html` : un bouton par son. À servir depuis la racine du dépôt (les modules ne se chargent pas en file://), par exemple
`python3 -m http.server 8612` puis http://127.0.0.1:8612/docs/sons-essai.html.

Le fichier sons.js est chargé à part (import dynamique, comme flamme.js) : si le serveur n'a pas encore été redémarré et ne le sert pas, l'application reste simplement muette.

## Le feu retiré

Le crépitement du feu de camp (sons/feu-camp.ogg, en boucle, gain 3,2) jouait en fond partout dans l'application, tente comprise, tant que le son était actif et hors mode calme. Il a été retiré à la demande : veiller() ne lance plus jouerFeu(), et la page ne charge plus le fichier. Les grillons et le hibou restent l'ambiance. Le fichier et jouerFeu() sont gardés, pour pouvoir le remettre ou pour la page d'essai.

Crêtes mesurées sur les fichiers décodés : feu 0,72 dBFS, soit 10,8 dBFS après son gain de 3,2, mais −4,1 dBFS une fois passé par le bus d'ambiance (0,18), donc pas de saturation en sortie ; zip −20,5 dBFS, −6,9 dBFS après son gain de 4,8 ; pas −19,4 dBFS, −16,5 dBFS après 1,4. Aucun autre enregistrement ne sature.

## Les grillons retirés

Les grillons (sons/grillons.ogg, en boucle, gain 0,2) étaient devenus toute l'ambiance de fond du campement, tente comprise, une fois le feu retiré. Ils ont été retirés à la demande : veiller() ne lance plus jouerGrillons(), et la page ne charge plus le fichier. Il reste le hibou, un appel lointain au hasard toutes les 2 à 5 minutes, avec les mêmes fondus, le mode calme, l'onglet caché et le bouton couper. Le fichier et jouerGrillons() sont gardés, pour pouvoir les remettre ou pour la page d'essai. Cache du service worker en v45.
