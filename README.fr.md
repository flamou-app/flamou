<p align="center"><img src="docs/images/banniere.png" alt="Flamou, le feu de camp, avec quatre de ses agents autour de lui dans une forêt la nuit" width="100%"></p>

<p align="center">
  <strong>Ton équipe d'agents IA qui tourne sur ton PC, sans cloud ni abonnement.</strong>
</p>

<p align="center">
  <a href="https://github.com/flamou-app/flamou/actions/workflows/essais.yml"><img src="https://github.com/flamou-app/flamou/actions/workflows/essais.yml/badge.svg?branch=main" alt="État des tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-AGPL--3.0--only-FFB03A" alt="Licence : AGPL-3.0-only"></a>
  <img src="https://img.shields.io/badge/Linux%20%7C%20Windows-b%C3%AAta-1E2438" alt="Linux et Windows, bêta">
</p>

<p align="center"><a href="README.md">English</a> · <b>Français</b></p>

Confie un travail à Flamou comme tu écrirais à un collègue. Tes agents se le répartissent, se relisent, et te demandent avant d'envoyer, de payer, de publier ou de supprimer. Le modèle d'IA, leur mémoire et tes fichiers restent sur ton ordinateur.

![Le campement, l'écran d'accueil de Flamou : les agents et les tentes de projet autour du feu](docs/images/01-campement-pc.png)

> [!NOTE]
> **Première bêta.** Les paquets Windows et Linux sont sur la [page des versions](https://github.com/flamou-app/flamou/releases), ou tu peux [la lancer depuis le code](#lancer-flamou-depuis-le-code). L'application existe en français et en anglais : tu choisis au premier écran, et tu peux changer ensuite (espagnol prévu). Elle est développée sous Linux et essayée dans une machine virtuelle Windows 11. Ne lui confie rien d'irremplaçable.

## Ce que fait Flamou

### Une tente par projet

Chaque projet a son établi : une tente avec son équipe, sa conversation, sa mémoire et un tableau de tâches que les agents tiennent eux-mêmes à jour. Rien ne se mélange d'un projet à l'autre.

![L'intérieur d'une tente : le tableau de tâches et l'équipe autour de la table](docs/images/02c-tente-etabli-pc.png)

### Une équipe qui avance, et qui demande avant

| Ils se parlent, délèguent et se relisent | Tu donnes ton accord pour ce qui compte |
|:---:|:---:|
| <img src="docs/images/02a-etabli-pc.png" alt="Trois agents répondent dans la conversation d'un projet"> | <img src="docs/images/02b-a-decider-pc.png" alt="Deux mails attendent un accord dans l'écran À décider"> |
| **Les routines tournent toutes seules** | **Chaque agent n'a que les outils que tu lui donnes** |
| <img src="docs/images/04-routines-pc.png" alt="Cinq routines avec leur agent, leur horaire et leur prochain passage"> | <img src="docs/images/05-capacites-pc.png" alt="L'écran Capacités montre quel agent a droit à quoi"> |

- **Deux agents sont toujours là.** *Flamou*, le majordome, confie chaque demande au bon agent. *Forgeron* en crée et en teste de nouveaux.
- **14 familles d'outils**, données agent par agent : fichiers, mail, Chrome, terminal en bac à sable, git, bureau, Android, services MCP, 3D locale et d'autres.
- **De vrais documents, et des totaux justes.** Les agents lisent Excel, Word, PowerPoint, LibreOffice et PDF, créent des fichiers Word, Excel et PDF, transcrivent un enregistrement et lisent un scan, sur ton PC. Les totaux des tableaux sont recalculés par le programme, sans IA.
- **Une mémoire que tu peux ouvrir.** Cinq couches lisibles, gardées sur ton PC avec leur historique. Tu peux les corriger et annuler un changement.
- **La barre rapide.** Ctrl+Alt+F, dans n'importe quelle application, pour demander quelque chose à un agent et lire sa réponse sur place. Elle est active d'office ; le premier lancement te le dit et permet de la couper.
- **Les rappels** sonnent sur le PC et le téléphone, ou confient un travail à un agent à l'heure dite.
- **Les routines** partent à une heure donnée ou sur un événement : un fichier, une page web, un webhook, une tâche terminée. Elles se taisent quand il n'y a rien à signaler.

### Ton téléphone garde le lien

<p align="center">
  <img src="docs/images/03a-mobile-hub.png" alt="Le Hub du téléphone avec les agents, les établis et les décisions en attente" width="260">
  &nbsp;&nbsp;
  <img src="docs/images/03b-mobile-direct.png" alt="Le Direct : un agent remplit un tableur sur le PC, vu depuis le téléphone" width="260">
</p>

Le Hub réunit tes agents, tes messages et les décisions en attente. Le *Direct* montre l'écran du PC en temps réel, seulement à ta demande, et se coupe quand tu le quittes. L'accès à distance passe par ton propre réseau Tailscale. Tout le calcul reste sur le PC.

## Quel modèle pour ton PC ?

Au premier lancement, Flamou mesure ton PC et te conseille un modèle, qu'il peut télécharger et vérifier pour toi. Tous ceux du catalogue sont sous licence Apache 2.0.

| Ton PC | Conseillé |
|---|---|
| Sans carte graphique, 8 ou 16 Go de mémoire | Une IA en ligne avec ta clé d'API ; Qwen3.5 4B marche, lentement |
| Sans carte graphique, 32 Go de mémoire | Qwen4 35B-A3B, version légère, lente à lire |
| Carte de 6 Go, 16 Go de mémoire | Qwen3.5 4B |
| Carte de 8 Go, 16 Go de mémoire | Qwen3.5 9B |
| Carte de 12 Go, 16 Go de mémoire | Qwen4 35B-A3B, version légère |
| Carte de 8 Go ou plus, 32 Go de mémoire | Qwen4 35B-A3B, version équilibrée |

Gemma 4 12B et Muse Glimmer 1.5 30B sont aussi au catalogue. Les modèles tournent avec `llama.cpp` ; tu peux aussi brancher Ollama, LM Studio ou une clé d'API. Toutes les combinaisons : [modèles conseillés](docs/MODELES-CONSEILLES.md).

## Vitesse

Sur un PC, le plus long est de relire tout le contexte avant le premier mot. Flamou garde sur le disque ce que le modèle a déjà lu (6 Go au plus) et le reprend.

| | Avant optimisation | Aujourd'hui |
|---|---:|---:|
| Le même agent, dans une autre conversation | 39,6 s | **4,2 s** |
| Le tout premier message, modèle à froid | 48,6 s | **24 s** |
| Une tâche confiée à un collègue, puis relue | 294 s | **130 à 166 s** |
| Lecture du contexte | 208 tokens/s | **363 tokens/s** |
| Écriture de la réponse | 14,5 tokens/s | 15,2 tokens/s |

Flamou est comparé à lui-même, le 22 décembre 2026, sur un seul PC : Radeon RX 6700 XT de 12 Go, 60 Go de mémoire, Qwen4 35B-A3B en haute précision. La tâche d'équipe a été jouée une fois avant et trois fois après. Ton PC donnera d'autres chiffres : mesure-le avec [`bancs/performances.py`](bancs/performances.py). [Conditions et autres modèles](docs/MODELES-CONSEILLES.md#vitesses-mesurées).

## Ce qui reste, ce qui part

| Reste sur ton PC | Passe par Internet, si tu l'actives |
|---|---|
| Les conversations et la mémoire des agents | Une IA en ligne : la conversation part alors chez ce fournisseur |
| Tes fichiers | Ce que tu connectes : boîte mail, services, pages web |
| Mots de passe et jetons, dans le trousseau du système | Les téléchargements du moteur et des modèles |
| | Les notifications du téléphone, chiffrées |
| | La recherche de mises à jour : une demande à GitHub par jour au plus, sans rien sur toi |

Il n'y a ni serveur Flamou, ni compte, ni télémétrie.

## Sécurité

Un mail ou une page web peut contenir des ordres cachés, et un modèle peut leur obéir. Flamou part du principe que ça arrivera, et retient l'action elle-même :

- quand un contenu extérieur entre dans une conversation, les autorisations données d'avance ne comptent plus ;
- les commandes des agents tournent dans un bac à sable (`bubblewrap` et `seccomp`, par WSL 2 sous Windows), ou sont refusées s'il manque ;
- un achat ne s'autorise jamais d'avance.

Il n'y a pas encore eu de revue de sécurité extérieure. [SECURITY.md](SECURITY.md) dit ce qui est protégé, ce qui ne l'est pas, et comment signaler une faille en privé.

## Lancer Flamou depuis le code

Il faut Python 3.12 ou plus récent. Sous Debian, Ubuntu ou Mint, installe d'abord ce dont les commandes ont besoin ; `bubblewrap` est le bac à sable des commandes d'agents :

```bash
sudo apt install git python3-venv bubblewrap
```

Puis (sous Windows, remplace `.venv/bin/` par `.venv\Scripts\`) :

```bash
git clone https://github.com/flamou-app/flamou.git
cd flamou
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/guilde serveur
```

L'interface s'ouvre dans ton navigateur et pose trois questions : ton nom, ton IA et ton premier agent. « Guilde » est le nom technique de Flamou, celui du paquet Python et de la commande.

Les paquets officiels sont sur la [page des versions](https://github.com/flamou-app/flamou/releases) : `flamou.deb` (Ubuntu 24.04, Debian 13, Mint 22 et plus récents), `Flamou.AppImage` (autres Linux 64 bits) et `Flamou-installation.exe` (Windows 10 et 11).

## Limites connues

- **Windows :** l'IA locale n'a jamais tourné sur un vrai PC Windows avec carte graphique, et Windows 10 n'a pas été essayé. L'installateur n'est pas signé, Windows affichera donc un avertissement.
- **Anglais :** la traduction est récente. Quelques messages rares peuvent encore s'afficher en français.
- **macOS et ARM :** pas de paquet.
- **Android :** le code de l'appli compagnon n'est pas encore dans ce dépôt.
- **Services en ligne :** les 12 services MCP préréglés n'ont pas tous été testés de bout en bout avec un vrai compte.
- **Mises à jour :** si tu l'acceptes, Flamou te prévient quand une nouvelle version sort et l'installe en un clic, jamais tout seul. Avec le `.deb`, ton système demande ton mot de passe, et une version qui ne s'ouvre pas ne revient pas seule en arrière. Cette fonction est toute récente.

## Se repérer dans le dépôt

| Dossier | Ce qu'il contient |
|---|---|
| [`guilde/`](guilde) | Le moteur : agents, équipes, mémoire, outils, serveur local et interface web |
| [`bureau/`](bureau) | La fenêtre de bureau (Tauri, Rust) |
| [`extension/`](extension) | L'extension Chrome |
| [`construction/`](construction) | La fabrication des paquets Linux et Windows |
| [`tests/`](tests), [`bancs/`](bancs) | Les tests automatiques, dont des mails et des pages piégés, et les bancs d'essai |
| [`docs/`](docs) | Les guides et la documentation technique |

L'interface n'a aucune dépendance JavaScript, et ses avatars tournent avec un moteur WebGL maison de moins de 48 Ko. Pour commencer : le [sommaire de la documentation](docs/README.md) ou l'[architecture](docs/ARCHITECTURE.md).

## Contribuer

Les problèmes signalés, les idées et les essais sous Windows sont ce qui aide le plus en ce moment : voir [CONTRIBUER.md](CONTRIBUER.md).

Flamou a été écrit avec l'aide d'une IA, Claude, et sert chaque jour à son auteur.

## Licence

© 2026 les auteurs de Flamou. Logiciel libre sous GNU Affero General Public License, version 3 seulement (`AGPL-3.0-only`), sans aucune garantie. Voir [LICENSE](LICENSE) et [les composants inclus](COMPOSANTS.md).

Les noms de produits cités appartiennent à leurs propriétaires. Flamou n'est affilié à aucun d'eux.
