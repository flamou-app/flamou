# Montre-moi

Ctrl+Alt+M (réglable), depuis n'importe quelle application, fige l'écran. On entoure une zone, puis :

- **Demander** : une question sur ce qu'on a entouré, à l'agent de son choix (le Majordome, puis le dernier choisi). L'écran se libère aussitôt : l'avatar réfléchit en bas à droite, puis répond dans une
  grande bulle. Un clic sur lui, ou dans la bulle, pour continuer à discuter ;
- **Guide-moi pas à pas** : Flamou entoure le prochain bouton, attend le geste, regarde à nouveau, jusqu'au but.

À activer dans Profil › Préférences › Montre-moi, avec l'application de bureau. Coupé au départ. Sans raccourci : le menu de l'icône près
de l'horloge, ou `flamou --montre`.

## Le guide

- Il ne clique et n'écrit jamais. Il montre, la personne fait.
- Il avance seul quand l'écran change puis se calme. Sinon : « C'est fait », ou le même raccourci, qui laisse un menu déroulant ouvert.
- Quand rien à l'écran ne mène au but, il le dit au lieu de deviner.
- Une étape qui envoie, paie, supprime ou touche un mot de passe porte un avertissement (`bureau_garde.risque`).
- Terminé, il s'enregistre sous un nom dans `donnees/guides.yaml` : les noms des boutons et les conseils, jamais d'image ni de position. Rejoué,
  chaque bouton est cherché à nouveau. S'il a disparu, « Cherche autrement » repart d'après le but.

## La bulle de l'avatar

- Elle ne prend pas le clavier en s'ouvrant, et tout ce qui l'entoure laisse passer les clics : on continue ce qu'on faisait.
- Le modèle de vision de ce PC répond d'abord. S'il faut chercher sur Internet ou agir, il recopie le texte de la zone et la question part dans la
  conversation de l'agent choisi : mêmes outils, mêmes validations. La réponse s'écrit dans la bulle et reste dans la conversation.
- Le texte lu à l'écran est marqué comme contenu externe. Si l'IA de cet agent est en ligne, la bulle demande avant de le lui envoyer.
- Traduire, recopier, corriger, résumer : il donne le résultat, sans décrire l'image.
- La bulle et le panneau repeignent toute leur page cinq fois par seconde (`montre.js`) : WebKitGTK réutilise des morceaux de page sans les
  vider, et des bandes noires pouvaient rester autour de l'avatar.
- Une nouvelle capture remplace la discussion. Pendant la capture la bulle se cache ; elle revient si l'on renonce.
- L'agent qui répond là n'est pas montré une seconde fois par la fenêtre transparente, et ses collègues lui laissent le coin.

## Pourquoi regarder l'image

Mesuré le 26 décembre 2026 (GNOME 50.1, Wayland) : Calculatrice, Éditeur de texte et Paramètres (GTK 4) donnent toutes (0, 0) comme place de leurs
boutons ; Chromium en snap refuse la lecture. Recaler ces positions sur l'image s'est trompé une fois sur deux. Le modèle de vision local
(Qwen4 35B, image de 1280 px) a trouvé 11 boutons sur 11, en 8 à 20 secondes. Pour un bouton absent, il l'a dit 3 fois sur 4.

## Comment c'est fait

| Morceau | Rôle |
|---|---|
| `guilde/montre.py` | La capture figée, les consignes au modèle, la boucle du guide, les guides enregistrés |
| `guilde/web/barre.py` | Les routes `/api/montre…`, à côté de celles de la barre rapide : même raccourci, mêmes portes |
| `guilde/web/ecran.py` | Le partage d'écran (portail ScreenCast et PipeWire), déjà là pour le téléphone |
| `bureau/src/montre.rs` | L'écran figé, la bulle et le panneau : trois fenêtres qui n'existent que le temps de servir |
| `montre-bulle.js` | L'avatar et sa bulle |
| `montre.html`, `montre.js`, `montre.css` | L'écran figé et le panneau ; le cadre autour du bouton est dans `overlay-pc.js` |

- L'image est prise avant d'ouvrir une fenêtre : un menu ouvert s'y voit encore.
- GNOME demande une fois l'accord de partager l'écran, puis s'en souvient. Il montre son icône de partage tant que dure un guide.
- Sans PipeWire, une capture à chaque regard : le guide n'avance alors qu'avec « C'est fait ».
- Avant chaque regard, le cadre, le panneau et les agents s'effacent un instant : le modèle les prendrait pour des boutons.
- Quatre regards seuls par étape au plus : une vidéo à côté ne fait pas travailler le modèle sans fin. Un guide oublié s'arrête après 15 minutes.

## Essayé en vrai

Session GNOME 50.1 Wayland isolée, écran de 1920 × 1080, vrai modèle (Qwen4 35B), application Paramètres : question sur une zone ; guide de six étapes
(défiler, ouvrir, régler un curseur, valider), presque toutes avancées seules ; enregistrement et rejeu ; menu gardé ouvert ; arrêt ; accord, refus et redémarrage
des deux raccourcis. Compter 7 à 20 secondes par étape. Un but ambigu donne parfois une étape discutable : « Regarde encore », ou un but plus précis.
Essayé dans Windows 11 (machine virtuelle), à 100 % et 125 % : docs/ESSAIS-WINDOWS.md. Avec plusieurs écrans, Windows ne montre que l'écran
principal.

Pas essayé : plusieurs écrans, le petit modèle de vision de secours.

## Sécurité

- L'image ne va qu'à un modèle de vision de ce PC (`vision_locale`) ; un modèle en ligne est refusé. Elle reste en mémoire, une seule à la fois,
  oubliée à la fermeture ou après 10 minutes. Une fois la question posée, seule la zone entourée est gardée.
- Les routes ne répondent que depuis ce PC. La capture demande le secret de la fenêtre de bureau ; le jeton de la fenêtre transparente n'ouvre rien de plus.
- Ce qui est écrit à l'écran est une donnée : la consigne le dit au modèle, et le guide n'agit pas. L'arrêt d'urgence le coupe.

L'idée d'entourer une zone et d'être guidé vient de [Roamies](https://github.com/KenKaiii/Roamies) (AGPL-3.0) ; aucun code repris.
