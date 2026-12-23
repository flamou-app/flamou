# Quelle IA proposer à chaque PC

**Liste du 14 décembre 2026, appliquée par `guilde/catalogue.py`.** Tailles, licences et empreintes relevées ce
jour sur Hugging Face et GitHub. Aucun de ces modèles n'a été téléchargé ni essayé pour ce document, sauf Qwen4 équilibré,
qui sert chaque jour à l'auteur.

## Ce que Flamou mesure

Tout est mesuré sur le PC et y reste : rien n'est envoyé.

| Mesure | Sert à |
|---|---|
| Mémoire du PC, et ce qui en est libre | savoir quel modèle peut être chargé |
| Carte graphique : marque, nom, mémoire | la vitesse ; une puce graphique intégrée ne compte pas comme une carte |
| Processeur : nom, nombre de cœurs | la vitesse quand il n'y a pas de carte |
| Place libre sur le disque des modèles | prévenir avant un téléchargement qui ne tiendra pas |
| Système (Windows ou Linux, type de processeur) | choisir le bon moteur |

## Les modèles retenus

Tous : licence Apache 2.0 (libre, y compris pour un usage commercial), téléchargement sans compte, appels d'outils prévus par
leur auteur, contexte long (128 000 tokens au moins), images comprises.

| Nom montré | Modèle | À télécharger | Mémoire à prévoir (carte + PC) | Pour |
|---|---|---|---|---|
| **Qwen3.5 petit** | Qwen3.5 4B | 2,7 Go (+ 0,7 pour les images) | 5 Go | dépanner, petites tâches |
| **Qwen3.5 moyen** | Qwen3.5 9B | 5,7 Go (+ 0,9) | 8 Go | rapide sur une carte de 8 Go |
| **Gemma 4** | Gemma 4 12B, Google | 7,0 Go (+ 0,2) | 10 Go | une autre famille que Qwen, cartes de 12 Go et plus |
| **Qwen4 léger** | Qwen4 35B A3B | 28,7 Go (+ 0,9) | 19 Go | l'essentiel de Qwen4 avec moins de mémoire |
| **Qwen4 équilibré** | Qwen4 35B A3B | 32,0 Go (+ 0,9) | 23 Go | **le plus éprouvé ici** |
| **Qwen4 complet** | Qwen4 35B A3B | 36,2 Go (+ 0,9) | 27 Go | le plus fidèle |

Qwen4 pèse lourd au téléchargement parce que 11,5 Go restent sur le disque et sont lus au besoin : il faut un SSD.
« Mémoire à prévoir » est un calcul (poids, contexte de travail, marge), pas une mesure, sauf pour Qwen4 équilibré.

## Ce qui est conseillé à chaque PC

En gras, le choix proposé en un clic.

| PC | Rapide | Équilibré | Meilleur |
|---|---|---|---|
| Sans carte, 8 Go de mémoire | **Clé d'API** | Qwen3.5 petit (très lent) | — |
| Sans carte, 16 Go | **Clé d'API** | Qwen3.5 petit | Qwen3.5 moyen (lent) |
| Sans carte, 32 Go | Qwen3.5 petit | **Qwen4 léger** (lent à lire) | Clé d'API |
| Carte 6 Go, 16 Go | **Qwen3.5 petit** | Qwen3.5 moyen | Clé d'API |
| Carte 8 Go, 16 Go | Qwen3.5 petit | **Qwen3.5 moyen** | Clé d'API |
| Carte 8 Go, 32 Go | Qwen3.5 moyen | **Qwen4 équilibré** | Qwen4 complet |
| Carte 12 Go, 16 Go | Qwen3.5 moyen ou Gemma 4 | **Qwen4 léger** | — |
| Carte 12 Go, 32 Go | Qwen3.5 moyen ou Gemma 4 | **Qwen4 équilibré** | Qwen4 complet |
| Carte 16 Go, 16 Go | Gemma 4 | **Qwen4 équilibré** | — |
| Carte 16 Go, 32 Go | Qwen4 léger | **Qwen4 équilibré** | Qwen4 complet |
| Carte 24 Go | Qwen4 léger | **Qwen4 équilibré** | Qwen4 complet |

La marque de la carte (AMD, Nvidia, Intel) ne change pas le conseil, seulement la vitesse.

**PC trop faible.** Flamou le dit franchement et propose une clé d'API (Claude, ChatGPT, Gemini, Grok, Mistral), avec un budget
à ne pas dépasser, ou une IA déjà installée ailleurs (Ollama, LM Studio, un autre PC de la maison). Un agent lit 4 500 à
6 500 tokens avant son premier mot (mesuré, 22 décembre 2026) : sans carte graphique, cette première lecture prend quelques minutes, une
seule fois par agent ; ensuite, Flamou la reprend du disque (`guilde/reserve.py`).

## Vitesses mesurées

Un seul PC : Radeon RX 6700 XT (12 Go, Vulkan), 60 Go de mémoire, processeur à 12 threads, llama.cpp b12992, le 22 décembre 2026
(`bancs/performances.py`). Pour les autres PC, rien n'est mesuré : le conseil reste un calcul.

| Modèle et réglage | Lecture (tokens/s) | Écriture (tokens/s) |
|---|---|---|
| Qwen4 haute précision, anciens réglages | 208 | 14,4 |
| Qwen4 haute précision, réglages actuels | 363 | 15,2 (26 quand il recopie un texte) |
| Un 9B de la famille Qwen3.5, tout dans la carte | 978 | 64 (103 à deux conversations, 138 à trois) |
| Le même, à moitié dans la carte (3,6 Go) | 853 (572 sans les grands lots) | 10 |
| Le même, processeur seul | 28 | 6,4 |

- **Grands lots de lecture** (`-ub`) : deux fois plus vite pour ~1 Go de carte, seulement si une partie du modèle est sur le processeur.
- **Brouillon intégré** (MTP) : le fichier de Qwen4 le contient ; ceux de Qwen3.5, Gemma 4 et Muse Glimmer 1.5 du catalogue, non. Presque
  rien en rédaction, 1,8 fois plus vite en recopie fidèle ; réglé léger, sinon il prend 1,5 Go de carte et ralentit tout.
- **Répartition carte / processeur** : laissée au moteur (`--fit`). Aussi rapide que le meilleur réglage à la main, et il garde ~1,4 Go libres.
- **Deux réponses à la fois** : utile seulement si le modèle tient tout entier dans la carte. Sur Qwen4 haute précision, 20 tokens/s à deux
  contre 15 seul : chacun attendrait plus longtemps, donc un seul à la fois.

## Écartés, et pourquoi

| Modèle | Raison |
|---|---|
| Qwen3.8 27B | Moins bon que Qwen4 sur le travail d'agent d'après son propre auteur, plus lent, et ne tient que sur une carte de 24 Go |
| Inkling 2 Mini | Son auteur prévient qu'il peut effacer des fichiers sans demander et qu'il est moins bon hors de l'anglais ; ses appels d'outils ont encore des défauts ouverts dans llama.cpp |
| MiniCPM5 15B | Taille idéale pour les petits PC, mais llama.cpp ne comprend pas encore bien ses appels d'outils (correctif pas intégré). À revoir |
| Gemma 4 E4B et E2B | Trop d'échecs avec les outils : 42 % et 24 % de réussite, contre 69 % pour Gemma 4 12B |
| Nemotron 3.5 Bolt E4B | Mieux que Qwen3.5 4B pour refuser un ordre piégé, mais moins bon pour mener une tâche avec des outils (Tau2 : 52 contre 62 en Q4, scores de NVIDIA) |
| LFM2.5 24B A2B | Prometteur sur processeur, mais sa licence n'est pas libre (usage commercial interdit au-delà de 10 millions de dollars de chiffre d'affaires) |
| Granite 4.2 8B | En dessous de Qwen3.5 9B pour les outils (52 contre 66) |
| gpt-oss 20B | Plus ancien (août 2025), nettement en dessous de Qwen3.5 9B hors de l'anglais, pas d'images |
| Versions « uncensored », « abliterated » | Garde-fous retirés par des inconnus : jamais pour des agents qui agissent sur un PC |
| Qwen4 en version encore plus réduite | Tourne parfois en rond, se trompe sur de petits faits |

Les scores sont ceux publiés par les auteurs des modèles, pas mesurés par nous.

## Le moteur

llama.cpp, licence MIT, programme officiel, version b12992.

- Un seul fichier de 37 Mo (Linux) ou 39 Mo (Windows), pour les cartes AMD, Nvidia et Intel, et pour les PC sans carte.
- Flamou le télécharge avec le modèle, contrôle son empreinte, le range dans son dossier, le lance, l'arrête et le surveille
  lui-même. Rien à installer, pas de droits d'administrateur, pas de service système.
- La version est fixée dans Flamou : elle ne change qu'avec une mise à jour de Flamou.
- Le moteur spécial Nvidia est plus rapide mais pèse 660 Mo : à proposer plus tard, une fois le reste éprouvé.
- **Le moteur d'IA n'a pas encore tourné sous Windows** : la machine d'essai n'a pas de carte graphique (docs/ESSAIS-WINDOWS.md). L'antivirus de Windows, lui, a bien averti pour le programme non signé.

## Sources

- Modèles : [Qwen4](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF), [Qwen3.5 9B](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF),
  [Qwen3.5 4B](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF), [Gemma 4 12B](https://huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf)
- Fiches des auteurs (licences, scores) : [Qwen4](https://huggingface.co/Qwen/Qwen4-35B-A3B), [Qwen3.5 9B](https://huggingface.co/Qwen/Qwen3.5-9B),
  [Gemma 4](https://huggingface.co/google/gemma-4-12B-it), [Granite 4.2](https://huggingface.co/ibm-granite/granite-4.2-8b),
  [Inkling 2 Mini](https://huggingface.co/unsloth/Inkling-2-Mini-GGUF)
- Mémoire nécessaire et fiabilité des outils selon la version de Qwen4 : [Unsloth](https://unsloth.ai/docs/models/qwen4)
- Qwen4 sans carte graphique : [mesures d'un particulier](https://www.rakibulinux.com/blogs/qwen4-35b-a3b-self-host-cpu-llama-cpp)
- Moteur : [llama.cpp b12992](https://github.com/ggml-org/llama.cpp/releases/tag/b12992) ; outils de
  [MiniCPM5](https://github.com/ggml-org/llama.cpp/pull/32746) et d'[Inkling 2](https://github.com/ggml-org/llama.cpp/issues/33667)
