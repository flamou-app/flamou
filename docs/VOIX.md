# Voix locale OmniVoice

Lecture des messages à voix haute avec une voix qui tourne sur le PC : le texte ne part nulle part. C'est le modèle OmniVoice
(646 langues, son 24 kHz) via le programme `tts-server` du projet omnivoice.cpp.

- **Désactivée par défaut.** L'installer ne l'active pas : c'est un second geste (`POST /api/voix/omnivoice`, `{"actif": true}`).
- **Phrase par phrase.** Le moteur ne sait pas parler en continu : le texte est coupé en phrases, lues une à une, puis remises bout à bout
  (un seul fichier WAV, courte pause entre les phrases).
- **Rendue après usage.** Le programme est lancé à la première lecture et arrêté après 5 minutes sans demande (réglable de 30 s à 1 h, `inactivite_s`) ;
  la mémoire vidéo et la mémoire vive sont libérées.
- **Qualité choisie selon la carte graphique** (`quant` : `auto`, `Q4_K_M` ou `Q8_0`). En `auto` : `Q8_0` (656 + 289 Mo) si la carte a au moins
  1,5 Go de mémoire vidéo libre (ou 8 Go au total quand la place libre est inconnue), sinon `Q4_K_M` (407 + 252 Mo). Sans carte graphique : `Q4_K_M`.
  `GET /api/voix/omnivoice` dit la qualité retenue et pourquoi. Si la qualité choisie n'est pas installée, l'autre est utilisée.

## Licences (affichées sur la carte d'installation)

- Poids du modèle OmniVoice (équipe k2-fsa) : **CC-BY-NC 4.0, usage non commercial uniquement**. Le dépôt Hugging Face des GGUF annonce Apache 2.0 ;
  on applique la licence la plus stricte, celle du modèle d'origine.
- Codec Higgs Audio 2 (Boson AI, fondé sur Meta Llama 3) : la mention « Built with Higgs Materials… » et les deux avis de
  `audio_tokenizer/LICENSE` du dépôt k2-fsa/OmniVoice sont copiés mot pour mot (`guilde/voix.py`, `MENTION_HIGGS` et `NOTICES`).
- Programme `tts-server` (omnivoice.cpp) : MIT.

## Installation

Les deux fichiers du modèle (révision Hugging Face figée, SHA-256 vérifiés) passent par le moteur d'installation
(`docs/INSTALLATION-OUTILS.md`, identifiant `omnivoice`) : `GET /api/installations/omnivoice` donne la carte, `POST /api/installations/omnivoice/accepter`
lance le téléchargement. Pas d'agent derrière : c'est le clic de l'utilisateur qui vaut accord.

**Le programme `tts-server` n'est pas téléchargé par Flamou** : le projet n'a publié aucun exécutable tout fait. Tant qu'il manque, la carte dit
`plateforme_ok: false` avec la raison, et rien n'est téléchargé. Il faut le compiler (sans droits d'administrateur, avec les outils de
construction du PC, voir le README d'omnivoice.cpp : `./buildvulkan.sh` pour une carte AMD/Intel, `./buildcpu.sh` sans carte graphique).

### Où poser le programme

Un dossier à soi, qui contient `tts-server` (`tts-server.exe` sous Windows) **et les bibliothèques ggml compilées avec lui**
(`libggml*.so*` sous Linux, les `ggml*.dll` sous Windows), plus les licences MIT d'omnivoice.cpp et de ggml (`LICENCES.txt`). Le dossier est
indépendant de celui de la compilation : on peut l'effacer sans casser le programme de voix.

- soit `<dossier de Flamou>/voix/bin/` ;
- soit n'importe où, en donnant le chemin du programme avec la variable `GUILDE_TTS_SERVEUR` (ex. `GUILDE_TTS_SERVEUR=/chemin/vers/dossier/tts-server`).

Au lancement de la voix, Flamou ajoute le dossier du programme à `LD_LIBRARY_PATH` (Linux) : les bibliothèques copiées à côté sont donc trouvées,
même si le programme a été compilé avec le chemin de son dossier d'origine. Version à compiler vérifiée : omnivoice.cpp au commit `c860954`.
