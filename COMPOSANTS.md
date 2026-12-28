# Ce que Flamou contient, et sous quelles licences

Relevé du 14 décembre 2026, dans les fichiers des composants eux-mêmes. Ce n'est pas un avis de juriste. Les textes complets sont dans le
dossier `licences` de chaque version installée (et `bibliotheques/*.dist-info` pour Python).

## Fait pour Flamou

Le code, la flamme du logo, les icônes de l'interface, les avatars et leur moteur 3D (`avatars3d.js`), les textes et les captures d'écran.
Aucune bibliothèque JavaScript ni aucune police n'est livrée : la police et la voix sont celles de ton PC.
Les cinq fichiers audio livrés dans `guilde/web/statique/sons/` (`.ogg`, dont trois joués par l'application) sont des enregistrements publics sous licence **Creative Commons 0 (CC0)** issus de Freesound, détaillés dans [docs/SONS.md](docs/SONS.md) ; les autres sons sont synthétisés localement via la Web Audio API.

Licence : `AGPL-3.0-only` ([LICENSE](LICENSE)), © 2026 les auteurs de Flamou.

## Compatibles avec l'AGPL 3.0

Vérifié pour tout ce qui est livré :

- **MIT, MIT-0, BSD, ISC, Zlib, Unicode-3.0, PSF-2.0, Apache-2.0** : compatibles ; leurs textes et leurs mentions sont livrés avec Flamou.
- **MPL-2.0** (certifi, cinq bibliothèques Rust) : compatible, aucune n'exclut les licences GNU ; leurs fichiers restent sous MPL.
- **Git (GPL-2.0)** : un programme séparé, que Flamou lance comme tu le ferais dans un terminal. Il garde sa licence.
- **Lanceur AppImage et programme d'installation** : ils transportent Flamou sans en faire partie. Chacun garde sa licence.
- **Python pour Windows** contient `vcruntime140.dll` et `vcruntime140_1.dll`, de Microsoft, que ses conditions permettent de
  redistribuer avec Python. Elles ne sont pas libres.

Le rapport de panne (`guilde/rapport.py`) adapte une partie des formes de clés à retirer de [Roamies](https://github.com/KenKaiii/Roamies) (`diagnostics.mjs`, AGPL-3.0).

La barre rapide et les agents visibles à l'écran s'inspirent de l'idée de [Roamies](https://github.com/KenKaiii/Roamies) (AGPL-3.0) ; aucun code repris.

## Livré dans les installateurs

| Composant | Licence | Où |
|---|---|---|
| Python | PSF-2.0 (et celles de ses propres composants, dans `python.txt`) | partout ; Windows : paquet officiel, Linux : python-build-standalone |
| Git | GPL-2.0, avec OpenSSL, curl et d'autres outils libres | Windows (MinGit), AppImage (dugite-native). Programme à part, lancé par Flamou, non modifié ; livré sans ses outils inutiles ici, dont Git Credential Manager |
| Tauri et ses bibliothèques Rust (fenêtre) | MIT, Apache-2.0, BSD, ISC, Zlib, Unicode-3.0 ; MPL-2.0 pour cssparser, cssparser-macros, dtoa-short, option-ext et selectors | partout ; liste et textes dans `fenetre.txt`. Dont global-hotkey (MIT ou Apache-2.0), pour le raccourci de la barre rapide |
| WebView2Loader (Microsoft) | BSD-3-Clause | Windows |
| Lanceur AppImage (type2-runtime) | MIT, avec libfuse (LGPL-2.1), squashfuse, zstd, zlib, musl | AppImage |
| NSIS (programme d'installation) | zlib ; compression LZMA sous CPL-1.0, avec une exception pour les installateurs | Windows |

**Code source des composants sous GPL, LGPL et MPL**, non modifiés : git pour Windows,
[git-for-windows v2.56.1.windows.2](https://github.com/git-for-windows/git/tree/v2.56.1.windows.2) ; git pour l'AppImage,
[git 2.56.1](https://www.kernel.org/pub/software/scm/git/git-2.56.1.tar.xz) ; lanceur et libfuse,
[type2-runtime](https://github.com/AppImage/type2-runtime/tree/20251108) ; bibliothèques Rust, [crates.io](https://crates.io), aux versions
de `bureau/Cargo.lock`.

## Bibliothèques Python

Versions et empreintes : `construction/bibliotheques-linux.txt` et `bibliotheques-windows.txt`.

| Bibliothèque | Licence | |
|---|---|---|
| annotated-doc | MIT | |
| annotated-types | MIT | |
| anyio | MIT | |
| cbor2 | MIT | |
| certifi | MPL-2.0 | |
| cffi | MIT-0 | |
| click | BSD-3-Clause | |
| comtypes | MIT | Windows : le bureau (UI Automation) |
| cryptography | Apache-2.0 OR BSD-3-Clause | |
| fastapi | MIT | |
| h11 | MIT | |
| httpcore | BSD-3-Clause | |
| httpx | BSD-3-Clause | |
| idna | BSD-3-Clause | |
| jeepney | MIT | Linux seulement |
| opentelemetry-api | Apache-2.0 | |
| pillow | MIT-CMU (et celles des bibliothèques d'images de sa roue : libjpeg, libpng, zlib…) | |
| pyasn1 | BSD-2-Clause | |
| pyasn1-modules | BSD-2-Clause | |
| pycparser | BSD-3-Clause | |
| pydantic | MIT | |
| pydantic-core | MIT | |
| pyopenssl | Apache-2.0 | |
| pypdfium2 | BSD-3-Clause OR Apache-2.0 (et celles de PDFium, dans son dossier) | |
| pyyaml | MIT | |
| secretstorage | BSD-3-Clause | Linux seulement |
| segno | BSD-3-Clause | |
| starlette | BSD-3-Clause | |
| typing-extensions | PSF-2.0 | |
| typing-inspection | MIT | |
| tzdata | Apache-2.0 | Windows seulement |
| uvicorn | BSD-3-Clause | |
| webauthn | BSD-3-Clause | |
| websockets | BSD-3-Clause | |

## Téléchargé ou installé ailleurs, à la demande

| Composant | Licence | D'où |
|---|---|---|
| Prévisions météo (Open-Meteo) | Données CC BY 4.0, usage non commercial | open-meteo.com, quand un agent cherche la météo ; seul le nom du lieu part |
| llama.cpp (moteur d'IA) | MIT | GitHub, au choix d'un modèle sur le PC |
| Modèles conseillés (Qwen, Gemma) | Apache-2.0 | Hugging Face ; la licence est affichée avant le téléchargement |
| whisper.cpp et le modèle Whisper small (dictée, outil `transcrire`) | MIT | GitHub et Hugging Face, après ton accord |
| ffmpeg (conversion du son, Linux seulement) | GPL | GitHub (FFmpeg-Builds), avec la dictée ; programme à part, non modifié |
| Qwen3-Embedding 0.6B (recherche par le sens) | Apache-2.0 | Hugging Face, après ton accord |
| PP-OCRv6 small (lecture exacte des images) | Apache-2.0 | Hugging Face, après ton accord |
| onnxruntime, numpy, pillow (pour PP-OCRv6) | MIT, BSD-3-Clause, MIT-CMU | PyPI, après ton accord |
| Runtime WebView2 | Licence de Microsoft | Microsoft, sous Windows s'il manque |
| bubblewrap, WebKitGTK, GTK | LGPL | Ton système Linux (ou Ubuntu dans WSL) |
