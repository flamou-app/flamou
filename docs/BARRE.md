# La barre rapide

Un raccourci clavier, depuis n'importe quelle application du PC, ouvre une petite barre : on écrit ou on dicte une demande à
Flamou ou à un autre agent, on lit la réponse, on referme. Le clavier revient à l'application d'avant.

Elle est active d'office. Le premier lancement l'annonce, avec ses touches, et permet de la refuser ; ceux qui avaient déjà Flamou voient une carte, une seule fois ; le raccourci n'est posé qu'après,
pour que la demande d'accord du bureau ne surprenne personne. Si Ctrl+Alt+F est déjà pris, un raccourci libre est proposé à la place.
Elle se coupe et se règle dans Profil › Préférences › Barre rapide. Un refus reste un refus. Elle a besoin de l'application de bureau
(`bureau/`), ouverte ou réduite dans la zone de notification.

## Au clavier

| Touche | Effet |
|---|---|
| Ctrl+Alt+F (réglable) | Ouvre la barre ; la ferme si on est dedans ; la ramène devant sinon |
| Entrée, Maj+Entrée | Envoie, va à la ligne |
| @ au début, ou Alt+↑ et Alt+↓ | Choisit l'agent (Entrée ou Tab pour valider) |
| Ctrl+D | Dicte, puis arrête la dictée |
| Ctrl+O | Ouvre la conversation dans la fenêtre de Flamou |
| Échap | Ferme la liste, ou annule la dictée, ou ferme la barre |

- Fermée avec un texte commencé, la barre le garde. Fermée pendant une réponse, elle la montre à la réouverture.
- Un clic ailleurs ferme une barre vide, jamais une barre où il y a un texte, une dictée ou une demande suivie.
- Quand l'agent demande un accord, la barre le dit et le garde affiché jusqu'à la décision. L'accord se donne dans la
  conversation, où la carte montre tous les détails : pas de bouton « confirmer » ici.

## Comment c'est fait

| Morceau | Rôle |
|---|---|
| `guilde/barre.py` | Lit une combinaison, cherche qui s'en sert déjà chez GNOME, retient l'état annoncé par la fenêtre |
| `guilde/web/barre.py` | Les routes `/api/barre…` |
| `bureau/src/barre.rs` | Pose le raccourci, crée la petite fenêtre, la montre, la détruit au repos |
| `barre.html`, `barre.css`, `barre.js` | La barre. Dictée : `dictee.js`, la même que dans la conversation |
| `barre-reglages.js` | La ligne du Profil |

**Le raccourci.** La fenêtre garde une seule demande ouverte vers Flamou (`/api/barre/liaison`, 100 secondes au plus), qui répond
dès que le réglage change : rien n'est interrogé en boucle. Selon le système :

1. **Linux, portail** `org.freedesktop.portal.GlobalShortcuts` (GNOME sous Wayland) : le bureau montre sa propre fenêtre d'accord à la
   première activation, puis s'en souvient. L'utilisateur peut y changer la touche, et la retrouver dans les Paramètres de GNOME.
2. **Linux en session X11 sans portail** : `XGrabKey`, par la bibliothèque `global-hotkey`.
3. **Windows** : `RegisterHotKey`, par la même bibliothèque.
4. **Aucun des trois** : le Profil l'explique et donne la commande à lier soi-même à une touche dans les réglages clavier du bureau,
   `flamou --barre`. Elle demande à la fenêtre déjà ouverte de montrer la barre, sans en lancer une seconde.

**Ce que GNOME ne dit pas** (vu avec GNOME 50.1) :

- Il accepte sans rien dire un raccourci déjà pris, puis ne l'active jamais. `barre.prises_gnome` lit donc avant lui ses propres
  raccourcis, ceux des autres applications et ceux ajoutés à la main. Le Profil nomme l'occupant et en propose d'autres.
- Pour un raccourci déjà connu, il garde la touche d'avant et ignore celle qu'on propose. Le nom porte donc la combinaison
  (`flamou-barre-ctrl-alt-f`).
- Il garde une seule liste par application, remplacée à chaque demande : la barre et « Montre-moi » se demandent donc ensemble, dans une seule
  session. Demandés à part, chacun effaçait l'accord de l'autre et la question revenait à chaque démarrage. « Annuler » ne coupe que le nouveau.
- Il retient aussi un raccourci accepté sans touche. Après un refus, le nom change encore (`…-1`) : réactiver repose la question.
- La barre s'ouvre au relâchement des touches, sinon la dernière se répéterait dedans.

## Sécurité

- Une demande part par `POST /api/fils/…/messages`, comme dans la conversation : mêmes permissions, mêmes cartes d'accord.
- La barre est un appareil appairé comme un autre, listé dans Profil › Appareils et révocable. Avec l'application de bureau déjà appairée,
  c'est le même appareil : les deux fenêtres partagent leur profil. Sinon, la fenêtre demande un code à usage unique
  avec le secret de `<données>/.serveur.json`, que seul l'utilisateur de la session peut lire (le même que pour `/api/fenetre`).
- Le jeton de la fenêtre transparente n'ouvre aucune route de la barre : `ROUTES_OVERLAY` n'a pas changé.
- Régler la barre, ou lui parler avec le secret, ne marche que depuis ce PC, jamais par un relais.
- La petite fenêtre n'a droit qu'au micro, et seulement pour la page de Flamou. Le micro ne s'ouvre qu'avec Ctrl+D ou son bouton.

## Mesures (26 décembre 2026, GNOME 50.1, version de développement)

| État | Processeur |
|---|---|
| Fermée | 0 tic en 20 secondes (moins de 0,05 % d'un cœur), avatars à l'écran au repos compris |
| Ouverte, réponse affichée | environ 5 % d'un cœur (curseur et avatar) |

Fermée depuis dix minutes, sa page est détruite et sa mémoire rendue (un processus WebKit de moins) ; elle se recrée au raccourci suivant.

## Essayé, et pas essayé

- **Essayé en vrai**, dans une session GNOME 50.1 Wayland isolée, avec un faux modèle : accord et refus de GNOME, conflit, changement de
  touche, coupure, redémarrage de Flamou et de la fenêtre, saisie, choix d'agent, dictée par un micro virtuel, demande d'accord, réouverture
  pendant une réponse, conversation, `flamou --barre`, anglais. En X11 (Xwayland, sans gestionnaire de fenêtres) : pose, appui, touche déjà prise.
- **Windows 11** : essayée le 27 décembre 2026 dans une machine virtuelle (docs/ESSAIS-WINDOWS.md).
- **Pas essayé** : KDE et les autres bureaux, un PC à plusieurs écrans, un vrai micro.
- Sous Wayland, la barre s'ouvre sur l'écran principal : le bureau ne dit pas où est la souris.

L'idée d'appeler son compagnon depuis partout vient aussi de [Roamies](https://github.com/KenKaiii/Roamies) (AGPL-3.0) ; aucun code repris.
