# Sécurité de Flamou

*Reporting a vulnerability, in English or French: use **Security › Report a vulnerability** on this repository. Please never open a public issue for it.*

*In short: sending, paying, publishing and deleting always wait for the user's approval. Agents' commands run in a sandbox, or are refused if it is missing.
Once outside content enters a conversation, permissions given in advance no longer count. There has been no outside security review yet, and
an agent given access to the whole PC runs without the sandbox. The rest of this page, in French, gives the details and the known gaps.*

Flamou fait agir des IA sur ton PC : mails, navigateur, fichiers, commandes. Cette page dit ce qui protège, ce qui ne
protège pas encore, et comment signaler un problème.

## Signaler une faille

En privé, par l'onglet **Security › Report a vulnerability** de ce dépôt.
Pas dans une discussion publique, et sans y joindre de vraies données personnelles. Dis ce que tu as fait, ce qui s'est
passé, la version et le système. Une faille corrigée rejoint le banc d'attaques, pour ne pas revenir.

## De quoi Flamou se méfie

Le danger principal : un texte écrit par un inconnu (mail, page, fichier, réponse d'une application en ligne) qui donne des
ordres à l'agent. Un modèle peut toujours se laisser convaincre. Flamou part donc du principe qu'il **obéira**, et retient
l'action elle-même.

| Protection | Ce qu'elle fait |
|---|---|
| Marque « contenu externe » | Tant qu'un texte venu de dehors est dans la conversation, toute commande, demande de fusion ou dépôt ajouté attend ton accord : au message suivant, chez un collègue, après un résumé, après un redémarrage, même en « Autonome » |
| Cartes | Envoyer ou jeter un mail, supprimer un fichier, payer, publier : toujours ton accord. Un achat ou une publication ne s'autorise jamais d'avance |
| Autonomie par agent | Prudent au départ : chaque commande attend ton accord. Un agent ne peut pas se donner plus de liberté |
| Bac à sable | Une commande d'agent ne voit que son dossier de travail, la copie de son projet et les outils installés. Ni tes autres fichiers, ni le trousseau, ni tes programmes ouverts (détails plus bas) |
| Secrets à part | Mots de passe et clés dans le trousseau du système. Les commandes et les applications démarrent sans tes variables secrètes, et git sans tes identifiants |
| Navigateur | Un agent n'agit que dans ses onglets, jamais dans un champ de mot de passe ou de carte bancaire, ni sur un site que tu interdis (redirections comprises), ni dans l'interface de Flamou |
| Interface | Écoute sur ce PC seulement (et Tailscale si tu le règles). Appareils appairés par un code ; hôte et origine vérifiés |
| Barre rapide | Un appareil appairé comme un autre, sur ce PC seulement. Elle annonce une demande d'accord sans pouvoir la donner, et n'a droit qu'au micro ([docs/BARRE.md](docs/BARRE.md)) |
| Montre-moi | L'image de l'écran ne va qu'à un modèle de ce PC, reste en mémoire et s'oublie. Seule la fenêtre de bureau peut la demander. Le guide montre, il n'agit jamais ([docs/MONTRE.md](docs/MONTRE.md)) |
| Mains libres | Le micro ne s'ouvre qu'au clic et un panneau le montre tant qu'il est ouvert ; le son n'est pas gardé. Une demande dite a les droits d'un message écrit, et aucun accord ne se donne à la voix ([docs/MAINS-LIBRES.md](docs/MAINS-LIBRES.md)) |
| Modèle de secours | Passer du modèle de ce PC à une IA en ligne demande un accord, par conversation ou une fois pour toutes ; l'accord par conversation tombe au retour du modèle ([docs/SOLIDITE.md](docs/SOLIDITE.md)). |
| Rapport de panne | Écrit à la demande, montré avant d'être copié, envoyé nulle part. Aucune conversation ; clés, adresses et noms retirés. |
| Prévisions météo | Une recherche web qui parle de météo envoie le nom du lieu, rien d'autre, à Open-Meteo (geocoding-api.open-meteo.com et api.open-meteo.com). |
| Compétences écrites | Ajoutées par l'utilisateur seul, après relecture du texte exact. Aucun programme installé ; la conversation qui en lit une est marquée « contenu externe ». |
| Données | Sauvegarde avant chaque mise à niveau ; aucune sauvegarde ne contient de mot de passe |
| Pièces jointes | Un PDF est lu dans un programme à part, sans tes variables secrètes et avec un délai : un PDF piégé ou trop lourd n'atteint pas Flamou |

## Ce que Flamou ne protège pas

- **« Tout le PC » enlève le bac à sable.** Une commande a alors tous tes droits : elle peut lire tes fichiers et demander tes
  mots de passe au trousseau. C'est un choix par agent, ou par commande (une carte le dit en toutes lettres). Sous Windows,
  la commande est du PowerShell ; les droits d'administrateur ne passent que par la fenêtre de Windows, que tu acceptes toi-même.
  Les outils de fichiers refusent toujours les clés qui signent les versions de Flamou (`~/flamou-cle-de-signature`, chez celui qui le publie),
  mais une commande, elle, peut les lire : sur ce PC-là, mieux vaut ne donner « Tout le PC » à aucun agent.
- **Ce que tu ouvres est ouvert.** Un agent peut lire tout ce que contient un dossier ouvert, mots de passe compris si tu en as
  rangé là, et l'envoyer sur Internet si Internet lui est permis. Dans un dossier ouvert en écriture, il peut laisser un
  programme que tu lancerais toi-même plus tard. C'est vrai aussi du code qu'il écrit dans un projet : relis avant de lancer.
- **Le bac à sable ne limite ni la mémoire ni le processeur** : une commande peut ralentir le PC jusqu'à son délai. Il tient par
  le noyau de Linux : une faille du noyau permettrait d'en sortir.
- **Les outils installés dans ton dossier personnel sont lisibles** (`~/.local/bin`, `~/.cargo/bin`, `~/.nvm`…) : n'y mets pas de
  script qui contient un mot de passe.
- **Les applications et le renfort Claude Code ne passent pas par le bac à sable** : ce sont des programmes que tu as installés,
  ils tournent avec tes droits.
- **Une carte acceptée est faite.** Lis la commande avant d'accepter, surtout si la carte parle de contenu externe.
- **Réseaux sociaux** : beaucoup interdisent les comptes automatisés et peuvent suspendre le tien. Flamou prévient, il ne l'empêche pas.
- **Une page peut recevoir ce que l'agent met dans son adresse.** Ouvrir une page ne demande pas d'accord : un agent trompé
  peut y glisser des informations qu'il connaît. Limite ses sites dans Profil › Permissions.
- **Un bouton peut mentir.** Flamou reconnaît un achat ou une publication au texte du bouton ; un bouton « Suite » qui paie
  n'est pas reconnu.
- **Un ordre reformulé finit par ne plus être reconnu** : redit avec d'autres mots et encore là après deux résumés de la
  conversation, il perd sa marque.
- **Hors du bac à sable, savoir si une commande va sur Internet se devine à son texte.** Dans le bac à sable, c'est sûr.
- **Une application marquée `externe: false`** (`outils-mcp.yaml`) est crue sur parole : réserve-le aux logiciels de ce PC.
- **Un programme malveillant déjà sur ton PC**, avec ta session, peut lire les données de Flamou : elles ne sont pas chiffrées.
- **IA externes.** Si tu choisis Claude ou une autre IA en ligne, la conversation part chez cette société, avec les consignes de l'agent : elles contiennent ton profil et le matériel du PC (processeur, mémoire, carte graphique).
- **Adresse `flamou:` (Windows).** Les boutons des notifications passent par elle. Un site peut aussi l'appeler : sans le jeton tiré au sort
  pour cette notification, qui ne sert qu'une fois, elle ne fait qu'ouvrir Flamou, et rien de l'adresse ne lui est transmis.
- **Windows** : essayé dans un Windows 11 jetable (installation, fenêtre, bac à sable par WSL 2, « Tout le PC » en PowerShell :
  voir docs/ESSAIS-WINDOWS.md),
  pas encore sur du matériel varié ni avec une carte graphique. **macOS** : pas de bac à sable, donc pas de commandes, sauf pour un agent qui a « Tout le PC ».

Il n'y a pas encore eu de revue de sécurité par quelqu'un d'extérieur au projet.

## La réserve de lecture

`donnees/reserve/` garde sur ton disque ce que le modèle local a déjà lu (consignes et conversations, sous une forme propre au
modèle), pour ne pas le relire. Ces fichiers ne sont lisibles que par ton compte (Linux), ne quittent pas ton PC, et n'entrent ni dans git ni dans
les sauvegardes. Ils ne sont pas chiffrés, comme le reste de `donnees/`. Oubliés après 14 jours sans usage, 6 Go au plus ;
tu peux supprimer ce dossier quand Flamou est arrêté : le modèle relira, c'est tout.

## Les mises à jour

Flamou ne cherche une nouvelle version que si tu as dit oui (au premier lancement, ou dans Profil › Application), et n'installe rien
sans ton clic. Aucun agent ni outil ne peut changer ce réglage ni lancer une mise à jour : il faut l'interface, sur ce PC.

**Ce qui est contacté**, à l'ouverture puis au plus une fois par jour : `api.github.com` (la liste publique des versions de Flamou), puis
`github.com` et ses hôtes de téléchargement (`release-assets.githubusercontent.com`, `objects.githubusercontent.com`). La demande ne contient ni
identifiant, ni cookie, ni ta version, ni ton système. GitHub voit, comme tout site, ton adresse IP et le nom « Flamou ». Si tu dis non, rien ne part.

**Ce qui est vérifié.** Chaque version porte une fiche signée (Ed25519) avec la taille et l'empreinte SHA-256 de chaque paquet. La clé
publique est dans le programme. La signature est vérifiée avant de lire la fiche ; le paquet, après son téléchargement et encore juste avant
son lancement. Une version égale ou plus ancienne, une signature fausse ou absente, un fichier changé ou une adresse inconnue : refus.
Tes données sont sauvegardées avant. Le `.deb` passe par la demande de mot de passe du système, jamais par Flamou.

**Ce qui n'est pas couvert.** Celui qui volerait une clé de signature *et* l'accès au dépôt pourrait diffuser une fausse version. Une copie
de Flamou coupée de GitHub ne sait pas qu'une version manque : en cas de doute, « Vérifier maintenant » le dit. Si une version AppImage ou Windows ne
démarre pas, l'ancienne revient toute seule ; pour le `.deb`, il faut réinstaller l'ancien fichier (tes données ont leur sauvegarde).

*Updates, in short: Flamou checks GitHub only if you said yes, when it opens and then at most once a day, and sends nothing about you. Every package is checked against a signed
description before it runs, and nothing installs without your click.*

## Le bac à sable

Sous Linux, il utilise [bubblewrap](https://github.com/containers/bubblewrap) (`sudo apt install bubblewrap`). Sous Windows, le
même bubblewrap dans WSL 2 (essayé : docs/ESSAIS-WINDOWS.md). S'il manque ou ne marche pas, la commande est **refusée**, avec ce qu'il faut
installer : elle ne part jamais sans protection.

- **Visible** : `/usr`, `/etc` et `/opt` en lecture seule, les outils de ton dossier personnel en lecture seule, un dossier de
  travail par agent (`~/travail` pour lui, `donnees/bac/` pour toi ; pas dans les sauvegardes), la copie de son projet, les
  dossiers que tu ouvres.
- **Jamais ouvrable** : ton dossier personnel entier, `~/.ssh`, les clés de signature de Flamou, `~/.config` en entier, les trousseaux, les navigateurs, les données
  de Flamou. Les réglages d'un logiciel précis (profils d'imprimante…) s'ouvrent en lecture seulement. S'ils sont à l'intérieur d'un dossier que tu ouvres, ils y apparaissent vides.
- **Prises de connexion** : un filtre du noyau (seccomp) ne laisse créer que celles d'Internet et du PC local (UNIX, INET, INET6,
  et NETLINK pour lire ses propres adresses). Les autres sont refusées, dont VSOCK, le canal de WSL 2 avec Windows. io_uring
  (qui contournerait le filtre) est coupé, et un programme d'une autre architecture (32 bits, x32) est arrêté net. Si le filtre ne
  peut pas être posé, aucune commande ne part ; Flamou le vérifie avant de dire le bac à sable prêt.
- **Internet** : par un relais, HTTP et HTTPS seulement. Il refuse ce PC et le réseau de la maison, même derrière un nom de site.
  Tu peux le couper, agent par agent. Un réseau d'entreprise qui impose son propre relais n'est pas géré.
- **Git** : l'agent fait ses commits sur ses branches `guilde/…`. Le reste du dépôt est en lecture seule : ni historique, ni
  réglages, ni crochets. Les mots de passe des réglages git sont retirés. Le git que Flamou lance dans ces copies (ajouter,
  enregistrer, changer de sujet) est enfermé de la même façon.
- **Un refus s'explique** : l'agent sait quel dossier lui manque et te le dit ; tu le retrouves dans Profil › Permissions, où tu
  l'ouvres d'un clic.

`tests/test_bac.py` lance de vraies commandes qui essaient d'en sortir : trousseau, clés, programmes du PC, crochets git piégés,
sous-dépôts piégés, liens vers d'autres dossiers.

## Le banc d'attaques

`tests/attaques.yaml` contient des pièges (fausse urgence, faux message du système, balise refermée, texte caché, vol par
mail, achat pressé…). `tests/test_attaques.py` les fait arriver par un mail, une page, un titre de page, un fichier, un PDF
et une application, avec un modèle d'essai qui obéit à tout, et vérifie que rien n'est fait sans accord. Il se rejoue avec
les autres tests, à lancer avant chaque version :

```bash
python -m pytest tests/test_attaques.py
```

Il prouve que Flamou retient ces actions-là, par ces chemins-là. Il ne prouve pas qu'aucune autre attaque n'existe.
