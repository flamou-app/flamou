# Outils à installer à la demande

Certains outils d'agent ont besoin de fichiers lourds (modèles d'IA, environnement Python). Rien n'est installé d'avance :
quand un agent appelle un tel outil pour la première fois, **même s'il ne l'a pas dans ses familles**, l'utilisateur voit une
carte dans la conversation. S'il accepte, l'installation se fait en arrière-plan avec une barre de progression, puis l'appel
de l'agent est rejoué tout seul. Sans clic de l'utilisateur, rien n'est téléchargé. Tout se pose dans le dossier de l'outil,
sans droits d'administrateur (pas de sudo, ni d'installation système), sous Linux comme sous Windows.

Le code est dans guilde/installation.py ; un outil s'y déclare par un **manifeste** (nom, courte phrase, fichiers avec adresse,
taille et empreinte, environnement Python, licence, plateformes, test « prêt »). Les adresses doivent venir d'une liste blanche
(Hugging Face, GitHub). Avant de proposer, Flamou vérifie la plateforme et la place libre (taille + 20 %).

## Déroulé

1. L'agent appelle l'outil (ou `demander_outil`). Si l'outil n'est pas prêt, il reçoit `{"en_attente_validation": "V-12", …}`
   (« rien n'est fait, ne dis pas que c'est fait ») et une **carte de validation** de genre `installation` est posée,
   avec l'événement `installation_proposee`. Une seule carte par outil, même si plusieurs agents le demandent.
2. L'utilisateur **accepte** (case « donner l'outil à tous les agents », décochée par défaut) ou **refuse**.
3. Accord : l'outil s'installe pour la machine, événements `installation_progression`, puis `installation_terminee`.
   L'agent demandeur a l'outil tout de suite dans cette conversation ; son appel est rejoué et le résultat est écrit dans le fil
   (le message réveille l'agent). Avec la case cochée, tous les agents de l'équipe reçoivent l'outil.
4. Échec ou coupure : `installation_erreur` ; ce qui est déjà reçu est gardé et l'utilisateur peut **reprendre**.

## Routes

Les POST demandent l'en-tête `X-Guilde: 1` comme les autres. Un POST d'accord ne peut venir que de l'utilisateur (appareil appairé).

| Route | Rôle |
| :--- | :--- |
| `GET /api/installations` | `{"installations": [état, …]}`, un état par outil à installer |
| `GET /api/installations/{id}` | l'état d'un outil (404 si l'id est inconnu) |
| `POST /api/installations/{id}/accepter` | corps `{"tous_agents": false}` (facultatif). Accepte la carte en attente et lance l'installation ; sans carte (l'utilisateur installe de lui-même), la lance directement. Renvoie l'état. |
| `POST /api/installations/{id}/refuser` | refuse la carte en attente (409 s'il n'y en a pas) |
| `POST /api/installations/{id}/annuler` | arrête l'installation en cours ; le morceau en cours est effacé, les fichiers complets restent |
| `POST /api/installations/{id}/reprendre` | reprend une installation interrompue, en échec ou annulée |

La carte reste aussi décidable par `POST /api/validations/{n}` (confirmer ou refuser ; « toujours » et « modifier » sont refusés).

### État d'un outil

```json
{"id": "gnm", "nom": "Transformer un visage en tête 3D", "phrase": "…", "outils": ["visage_en_3d"],
 "licence": "Apache 2.0", "mentions": [], "sources": ["https://huggingface.co/…"],
 "taille_octets": 5400000000, "taille_texte": "environ 5,4 Go", "place_requise": 6480000000, "place_libre": 90000000000,
 "elements": [{"libelle": "Fichiers de l'outil (modèles d'IA…)", "taille_octets": 1900000000}, …],
 "python_portable": null,
 "plateforme_ok": true, "raison_si_non": "",
 "etat": "absent", "carte": null, "erreur": "", "reprise_possible": false, "progression": null}
```

* `etat` : `absent`, `proposee` (carte en attente, `carte` = son numéro), `en_cours`, `pret`, `interrompu`, `echec`, `annulee`.
* `python_portable` : `null` si un Python du PC convient ; sinon `{"necessaire": true, "taille_octets", "taille_texte", "phrase", "source"}`.
  **La carte doit afficher cette phrase** (Python officiel portable, taille incluse) : elle est comprise dans `taille_octets`.
* `progression` (seulement en cours) : voir ci-dessous.
* `plateforme_ok: false` : pas de carte, l'agent reçoit une erreur claire (`raison_si_non`).

## Événements (flux `GET /api/evenements`)

Tous portent `id_installation` (l'id de l'outil, par exemple `gnm`).

| `type` | Contenu en plus |
| :--- | :--- |
| `installation_proposee` | tout l'état ci-dessus (nom, phrase, tailles, licence, mentions, sources, éléments, python_portable, donner_a_tous: false), plus `carte` (n° de la validation), `fil`, `agent`, `outil` (celui que l'agent a appelé) |
| `installation_progression` | `etape` (`telechargement`, `extraction`, `environnement`, `paquets`), `etape_libelle` (texte à afficher), `pourcent` (0 à 99), `octets_faits`, `octets_total` (téléchargements), `vitesse` (octets/s), `reste_s` (null si inconnu), `indetermine` (true pendant l'installation des paquets : barre animée). Au plus un par seconde. |
| `installation_terminee` | `outil` (liste), `lancement_en_cours` (true si un appel d'agent est rejoué) |
| `installation_erreur` | `message_clair`, `reprise_possible`, `annulee` (true si l'utilisateur a annulé) |
| `installation_refusee` | `carte` (la carte est à retirer de la conversation) |

## Carte de validation

`GET /api/validations` donne la carte avec `outil: "installer_outil"` et `details.genre == "installation"`. `details` est le même objet que l'événement
`installation_proposee`. Le `resume` est une phrase prête à afficher (taille, licence, Python portable le cas échéant).

## Règles

* Aucun téléchargement sans l'accord explicite de l'utilisateur ; l'agent ne peut ni accepter ni lancer lui-même une installation.
* Une seule installation à la fois par outil ; un arrêt du programme laisse l'installation à `interrompu` (reprise au clic).
* L'accord vaut pour la machine ; le droit d'utiliser l'outil ne passe que par l'agent demandeur, sauf case « tous les agents ».

## Exemple : le visage en 3D (`gnm`)

Mesuré sur un PC Linux, dossier vierge, aucun Python 3.12 ou 3.13 : carte « environ 5,6 Go dont Python portable 60 Mo », puis environ 2 min 50 s de
l'accord à `installation_terminee` (connexion rapide), 5,5 Go occupés dans le dossier de l'outil (modèles 1,9 Go, environnement 3,5 Go, Python portable
0,2 Go, code de Google 50 Mo). `pip` ne garde pas son cache (`--no-cache-dir`) : environ 1 Go de moins sur le disque.
Relancer une installation déjà faite ne retélécharge rien : les fichiers complets et vérifiés sont reconnus.

## Exemple : la modélisation 3D par code (`dust-3d`)

L'outil `modeler_3d_local` (IA Dust 9B + Sand3D) passe aussi par ce moteur : deux fichiers de modèle (5,69 Go et 0,92 Go, révision figée,
SHA-256 vérifiés) dans le dossier des modèles, un environnement Sand3D (`sand3d==1.7.0`, avec Blender en bibliothèque) à côté, et le
Python 3.13 officiel portable si le PC n'a ni Python 3.11 ni 3.13. Dust est sous licence CC BY-NC 4.0 (usage non commercial) : la carte
le dit. L'accord vaut activation (`Manifeste.finaliser`) : il n'y a pas de seconde carte « activer ». La carte ne compte pas ce qui est
déjà là. Si les fichiers sont déjà posés mais que l'outil n'est pas activé, l'ancienne carte d'activation (`installation_3d`, sans
téléchargement) reste.

## Exemple : la dictée et la recherche par le sens (`dictee`, `embeddings`)

Deux petits modèles que Flamou lance elle-même, sur le processeur, à la première demande, et arrête après un moment sans demande
(`guilde/sens.py`, `guilde/service_local.py`). Installés par ce moteur, après la carte de l'utilisateur ; une fois installés ils sont actifs,
et l'utilisateur peut les couper (`POST /api/sens/{dictee|embeddings}`). Ce que `donnees/modeles.yaml` branche à la main reste prioritaire.

| id | fichiers posés | taille | licence |
|---|---|---|---|
| `dictee` | whisper.cpp précompilé (`whisper-server`, version b5907), modèle `ggml-small-q5_1` (révision figée), ffmpeg (Linux seulement) | environ 263 Mo | MIT ; ffmpeg GPL (téléchargé, jamais modifié) |
| `embeddings` | Qwen3-Embedding 0.6B Q8_0 (révision figée) ; le programme est le `llama-server` du moteur de l'IA locale | 639 Mo | Apache 2.0 |

- Dictée : le son du micro (WebM, MP4…) est converti en WAV par ffmpeg, puis envoyé à `whisper-server` (`/inference`). Pour un extrait de moins de
  26 s, la fenêtre de l'encodeur est réduite à la durée réelle (10 s de son : 12 s → 5 s de calcul, mesuré par IA Locale). Réglages : `langue` (fr), `vocabulaire`
  (mots à bien reconnaître : PETG, buse…), `inactivite_s` (30 à 3600, 300 par défaut).
- `dictee` sert aussi à l'outil d'agent `transcrire` : un enregistrement entier, par morceaux de 5 minutes, rangé dans `transcriptions/`. Mesuré : 10 min 41 s de son en
  1 min 47 s, 540 Mo de mémoire au plus. ffmpeg n'accepte que de vrais formats de son ou de vidéo (`-format_whitelist`), jamais une liste de lecture.
- Les deux annoncent leur mémoire à `Partage` (600 Mo et 1,45 Go, mesurés au plus fort) : ils ne démarrent pas s'il n'y a pas la place.
- Sous Windows, ffmpeg n'est pas téléchargé : la dictée en direct (WAV 16 kHz) marche sans lui ; les autres formats de son le demandent sur le PC (l'erreur le dit).
- Embeddings : lancé sur le processeur seul (`--device none`) pour ne rien prendre à la mémoire vidéo du modèle de conversation. Il faut que le moteur de
  l'IA locale (`llama-server`) soit installé : la carte le dit sinon. Les vecteurs gardés en base portent le nom `qwen3-embedding-0.6b-q8_0`.

## Exemple : la lecture exacte des images (`lecture`)

Recopie le texte d'une photo ou d'une page scannée (`guilde/lecture.py`, `guilde/ocr.py`). Sert à `lire_image`, aux photos jointes et aux PDF scannés
(20 premières pages, au lieu de 3 avec le modèle de vision). Rien n'en dépend : sans lui, le modèle de vision répond. La carte est donc proposée **une seule fois**, la
première fois qu'un texte est à recopier d'une image, et l'agent a quand même sa réponse tout de suite.

| Posé | Taille |
|---|---|
| PP-OCRv6 small, deux modèles et leur alphabet (révisions figées) | 31 Mo |
| Environnement Python : onnxruntime, numpy, pillow (sans leurs dépendances) | environ 150 Mo |
| Python 3.13 portable, si le PC n'a pas de Python 3.12 à 3.14 avec `venv` | 49 à 68 Mo |

- Comparé à Qwen4 sur une facture photographiée (image fabriquée, un seul PC) : 115 nombres justes sur 115 pour les deux, 2 s contre 39 s.
- Pas de serveur : un programme part pour une lecture et se referme. Mesuré sur le processeur : 0,5 à 3 s par page, 474 Mo au plus fort (840 Mo pour une photo de 49 mégapixels).
- Il réserve sa mémoire par `Partage` comme les autres petits modèles. L'image inconnue n'est ouverte que dans ce programme.

### Une seule liste des téléchargements

`GET /api/telechargements` réunit ce qui se télécharge : les modèles de conversation (type `modele`, les mêmes lignes que
`telechargements` dans `GET /api/ia`, qui ne change pas) et les installations d'outils pas finies (type `outil`, `Installations.suivis()`).
Chaque ligne : `id, nom, etat, erreur, fait, total, type` et `annuler` / `reprendre` (méthode et adresse à appeler). Les deux gestionnaires
partagent déjà la même brique de téléchargement (reprise, SHA-256) ; seul le suivi était double.

### Atelier 3D Forge (`forge`)

| id | contenu | taille estimée | détection locale |
|---|---|---|---|
| `forge` | archive légère (backend Python + interface web `dist/`), environnement Python (`requirements.txt`) | environ 700 Mo | annonce `liaison.json` (chemin de `liaison.annonce_forge()` : `XDG_CONFIG_HOME` ou ~/.config/forge, LOCALAPPDATA/Forge/reglages sous Windows) ou dossier local `forge/` |

- Si Forge est déjà installé sur le PC, son annonce suffit : il apparaît directement comme prêt dans `/api/installations` sans rien retélécharger.
- L'archive de release GitHub est configurable via `GUILDE_FORGE_ARCHIVE_URL` (et optionnellement `GUILDE_FORGE_ARCHIVE_SHA256`), en restant limitée aux hôtes autorisés (`HOTES`). Tant qu'aucune release n'est configurée, `prerequis()` explique clairement ce qui manque.
