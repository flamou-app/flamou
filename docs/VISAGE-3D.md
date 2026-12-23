# Visage en 3D (Google GNM)

Outil **« Transformer un visage en tête 3D »** (nom technique : `visage_en_3d`), dans la famille d'outils **Modélisation 3D**.
Tu donnes une photo ou une courte vidéo d'un visage à un agent ; il te rend :

- une **tête 3D** (`.glb` et `.obj`), avec les yeux, les dents et la langue, **sans couleurs ni peau** (le modèle donne la forme, pas la texture) ;
- les **expressions** du visage (sourire, bouche ouverte, yeux fermés…) : 68 valeurs entre 0 et 1 au standard OpenXR, dans un fichier JSON, prêtes pour un moteur de jeu ou une scène 3D.

Les fichiers arrivent en pièces jointes de la réponse de l'agent et se retrouvent dans sa **Bibliothèque** (onglet Fichiers).
Tout se passe sur le PC : la photo ne part nulle part. Le modèle est celui de Google, licence **Apache 2.0**.

## Ce que ça demande

L'outil ne s'installe pas tout seul : il faut environ **2 Go de modèles** et un **environnement Python 3.12 ou 3.13** (les versions testées par Google ; une version plus récente n'est pas garantie) (environ 3 Go).
Un PC sans carte NVIDIA suffit, tout tourne sur le processeur. Le premier calcul charge ~2 Go en mémoire vive, puis tout est
libéré : rien ne reste en mémoire quand l'outil ne sert pas.

Sans cela, l'agent répond « l'outil n'est pas encore installé » et dit ce qui manque ; rien n'est téléchargé sans ton accord.

**Installation automatique.** Quand un agent appelle `visage_en_3d` et que l'outil manque, une carte « installer » apparaît dans la conversation
(`docs/INSTALLATION-OUTILS.md`) : environ **5,5 Go** à télécharger (8 fichiers de modèles Hugging Face figés à une révision, vérifiés par SHA-256,
le code de Google à un commit précis, les paquets Python depuis pypi.org). Si aucun Python 3.12 ou 3.13 n'est présent, la carte annonce aussi un **Python
officiel portable** (environ 60 Mo, SHA-256 figé) rangé dans le dossier de l'outil, sans toucher au Python du système. Rien ne démarre sans ton clic ;
après l'accord, l'appel de l'agent reprend tout seul. L'installation à la main ci-dessous reste possible : l'application reconnaît alors ce qui est déjà là.
Si tu règles `GUILDE_GNM_MODELES` ou `GUILDE_GNM_VENV`, l'installation automatique est désactivée (l'organisation de ces dossiers t'appartient).

## Linux, Mac et Windows

| | Linux | Windows |
| :--- | :--- | :--- |
| Le programme de l'environnement | `<dossier>/gnm-venv/bin/python` | `<dossier>\gnm-venv\Scripts\python.exe` |
| Dossier cherché tout seul | à côté du dossier des modèles d'IA | `%LOCALAPPDATA%\Guilde\gnm-venv` et `gnm-modeles` |
| Essayé | Oui : photo et vidéo, sur un PC Linux sans carte NVIDIA | **Non, jamais essayé sous Windows** |

Sous Windows, ce que Flamou fait lui-même est écrit pour : il cherche `Scripts\python.exe`, lance le calcul sans fenêtre
noire, ouvre les chemins avec accents par leur nom court de Windows et ne plante pas si GNM ne démarre pas. Ce qui n'est pas
vérifié, c'est GNM de Google lui-même : TensorFlow et `ai-edge-litert` (le lecteur des modèles TFLite) publient bien des paquets
Windows 64 bits pour Python 3.12 et 3.13, mais l'ensemble n'a pas tourné sur un PC Windows. Si l'installation échoue ou si le
calcul s'arrête, l'outil le dit en français (« le calcul du visage a échoué », avec la fin du message d'erreur) et rien d'autre
n'est touché. Tant que l'environnement ou les modèles manquent, l'interface voit `visage.pret = false` avec la liste de ce qui
manque (`GET /api/outils-3d`), et l'agent explique quoi installer.

## Installer (une seule fois)

Choisis un dossier (appelons-le `<dossier>`, par exemple à côté de tes modèles d'IA) ; Flamou le trouve tout seul s'il est au même endroit que
le dossier des modèles (`<dossier>/gnm-venv` et `<dossier>/gnm-modeles`), sinon indique-le avec les variables `GUILDE_GNM_VENV` et `GUILDE_GNM_MODELES`.

1. L'environnement Python (code de Google, dépôt https://github.com/google/GNM) :

   ```bash
   python3.12 -m venv <dossier>/gnm-venv
   git clone https://github.com/google/GNM.git <dossier>/gnm-depot
   <dossier>/gnm-venv/bin/pip install -e "<dossier>/gnm-depot[predict]"
   ```

   Sous Windows (PowerShell), avec Python 3.12 ou 3.13 et git installés :

   ```powershell
   py -3.12 -m venv <dossier>\gnm-venv
   git clone https://github.com/google/GNM.git <dossier>\gnm-depot
   <dossier>\gnm-venv\Scripts\pip.exe install -e "<dossier>\gnm-depot[predict]"
   ```

2. Les modèles, avec la même arborescence que les dépôts Hugging Face (taille totale ≈ 2 Go) :

   | Fichier | Dépôt | Taille |
   | :--- | :--- | ---: |
   | `v4_0/gnm_head.npz` et `v4_0/gnm_openxr_head.npz` | `google/gnm-v4` | 54 Mo + 34 Mo |
   | `v4_0/tflite/glr_head_small/model.tflite` et `metadata.json` | `google/glr-v4` | 33 Mo |
   | `v4_0/tflite/gmr_head/model.tflite` et `metadata.json` | `google/gmr-v4` | 1,87 Go |
   | `v4_0/tflite/gnm_head_pca_to_openxr/model.tflite` | `google/gnm-expression-mapper-v4` | 2,7 Mo |

   Chaque fichier se télécharge à l'adresse `https://huggingface.co/<dépôt>/resolve/main/<chemin du fichier>`
   et se range dans `<dossier>/gnm-modeles/<nom du dépôt sans google/>/<chemin du fichier>`
   (par exemple `gnm-modeles/gmr-v4/v4_0/tflite/gmr_head/model.tflite`).

Le gros modèle de repérage (`glr_head_large`, 1,6 Go) n'est pas utilisé : le petit suffit pour un visage bien visible.

## Ce que ça coûte (mesuré sur un PC à 6 cœurs, sans carte NVIDIA)

| | Photo | Vidéo de 10 s (8 images lues) |
| :--- | ---: | ---: |
| Temps | environ 18 s | environ 43 s |
| Mémoire vive au plus fort | environ 6,8 Go | environ 6,8 Go |

Tout est rendu à la fin du calcul. La tête obtenue compte 17 821 points ; le .glb pèse ~0,6 Mo, le .obj ~1,3 Mo.
Au disque : environ 3,5 Go pour l'environnement et 1,9 Go pour les modèles.

## Utiliser

Dans une conversation avec un agent qui a la famille **Modélisation 3D** (page *Capacités*), envoie la photo en pièce jointe
et demande par exemple : « Fais-moi une tête 3D de ce visage ». Pour une vidéo, 8 images réparties sont lues ; la tête
reprend l'identité moyenne et le JSON donne les expressions image par image.

## Limites

- Un seul visage par image (le premier trouvé) ; de face et bien éclairé, c'est le plus fiable.
- Pas de texture : la tête est grise. Les coordonnées de texture existent dans le modèle, mais la couleur de la peau n'est pas calculée.
- Pas d'affinage par optimisation (le « Fitter » de GNM, plus lent et plus lourd) : on garde le calcul direct du modèle.
- Un calcul à la fois ; il est arrêté au bout de 15 minutes.

