# Installer Flamou, et fabriquer les installateurs

Versions, règles et limites vérifiées en ligne le 14 décembre 2026. Ce qui a vraiment été essayé sous Windows, et ce qu'il reste à
essayer : [ESSAIS-WINDOWS.md](ESSAIS-WINDOWS.md).

## Pour la personne qui installe

| | Windows 10 et 11 | Linux |
|---|---|---|
| Fichier à télécharger | `Flamou-installation.exe` (46 Mo) | `flamou.deb` (Ubuntu 24.04, Debian 13, Mint 22 et plus récents, 38 Mo) ou `Flamou.AppImage` (les autres, 49 Mo) |
| Geste | Double-clic, puis « Installer » | `.deb` : double-clic, puis « Installer ». AppImage : Propriétés › « Exécutable comme un programme », puis double-clic |
| Mot de passe d'administrateur | Non | `.deb` : oui, une fois. AppImage : non |
| Ensuite | La fenêtre Flamou s'ouvre sur le premier lancement | Pareil |
| Nouvelle version | Ouvrir le nouveau fichier : il remplace le programme, les données restent | Pareil |
| Désinstaller | Paramètres de Windows › Applications | `.deb` : la logithèque. AppImage : Flamou › Profil › Désinstaller |

Le moteur d'IA et les modèles ne sont pas dans ces fichiers : ils se téléchargent au premier lancement.

**Où va quoi.** Le programme et les données sont séparés, pour que l'un puisse partir sans l'autre :

| | Programme | Données, modèles, réglages |
|---|---|---|
| Windows | `AppData\Local\Programs\Flamou` | `AppData\Local\Guilde` |
| `.deb` | `/usr/lib/flamou` | `~/.local/share/guilde` et `~/.config/guilde` |
| AppImage | `~/.local/share/guilde/application` | les mêmes |

**La désinstallation garde les données**, sauf demande contraire. Elle n'efface que ce que Flamou a créé : des données qui existaient
avant l'installation ne sont jamais effacées. Le `.deb` ne peut pas effacer les données (la logithèque ne connaît pas les dossiers
personnels) : il faut le faire avant, dans Flamou › Sauvegarde › Tout effacer.

**Fermer la fenêtre n'arrête pas Flamou** : les agents et le téléphone continuent. « Quitter » (icône près de l'horloge, ou Profil)
arrête tout. Flamou ne s'ouvre avec le PC que si on le demande : une étape du premier lancement pose la question, et le choix se change
ensuite dans Profil › Application. Étape passée ou configuration fermée avant : rien n'est activé.

## Les choix

1. **Windows : un installateur NSIS** (libre, licence zlib), dans le dossier de l'utilisateur, donc sans administrateur. Un paquet MSI ou
   Microsoft Store reste possible plus tard.
2. **Linux : deux formats, même contenu.** Le `.deb` installe aussi bubblewrap (le bac à sable), git et la bibliothèque d'affichage.
   L'AppImage marche sans administrateur, mais ne peut rien installer : sans bubblewrap, les commandes des agents sont refusées avec
   une explication ; sans WebKitGTK, Flamou s'ouvre dans le navigateur. Flatpak est écarté : il enferme déjà l'application, et
   notre bac à sable n'y marcherait pas.
3. **Python embarqué, jamais celui du PC.** Windows : le paquet officiel de python.org, aux fichiers signés. Linux :
   python-build-standalone. Pas de PyInstaller : les antivirus le confondent souvent avec un programme malveillant.
4. **Git embarqué** (MinGit sous Windows, dugite-native dans l'AppImage), parce que la mémoire des agents en a besoin. Si le PC a déjà
   git, c'est le sien qui sert. MinGit est livré sans Git Credential Manager : Flamou ne s'en sert pas (son trousseau garde les jetons).
5. **Fenêtre : Tauri 2** (`bureau/`), avec le navigateur intégré du système. Elle ne montre que Flamou ; un lien extérieur part dans le
   navigateur. La page n'a aucun droit sur le PC : aucune commande ne lui est offerte.

## Limites à connaître

- **Windows affiche « Windows a protégé votre ordinateur »** tant que rien n'est signé : il faut cliquer « Informations complémentaires »,
  puis « Exécuter quand même ». C'est vrai pour chaque nouvelle version.
- **Plus gênant : sur certains PC Windows 11, le « contrôle intelligent des applications » bloque un logiciel non signé, sans bouton
  pour continuer.** Ces personnes ne pourront pas essayer Flamou avant qu'il soit signé.
- **Bac à sable sous Windows** : il repose sur WSL 2. Flamou l'installe depuis Profil › Permissions, en trois clics ; Windows
  demande alors l'autorisation d'un administrateur, que la personne accepte elle-même. Sans lui, tout marche sauf les commandes
  des agents, qui sont refusées avec une explication (sauf pour un agent qui a « Tout le PC », en PowerShell).
- PC 64 bits Intel ou AMD seulement ; pas les PC ARM pour l'instant.

## Fabriquer les trois fichiers

Sous Linux 64 bits, sans administrateur. La première fois télécharge environ 600 Mo d'outils dans `construction/cache` (effaçable d'un
coup) ; rien n'est installé dans le système.

```bash
python3 construction/construire.py tout
```

Les fichiers et leurs empreintes arrivent dans `construction/sortie`. Il faut Python 3.12, `mksquashfs` et les fichiers de développement
de WebKitGTK (`libwebkit2gtk-4.1-dev`).

- **Rien ne flotte** : chaque téléchargement est comparé à une empreinte écrite dans `composants.json` ou `bibliotheques-*.txt`.
- **Rien de personnel** : seuls les fichiers suivis par git sont pris, et l'ensemble est fouillé avant d'être empaqueté. Si le nom,
  l'adresse ou un dossier de la personne qui construit s'y trouve, la fabrication s'arrête.
- **Un paquet Linux ne marche que sur un système au moins aussi récent que celui où il a été fabriqué.** Pour distribuer, le
  fabriquer sur la plus ancienne version visée : c'est ce que fait GitHub Actions (Ubuntu 24.04).

### Changer une version

- **Flamou** : `pyproject.toml`, `bureau/Cargo.toml` et la ligne `flamou` de `bureau/Cargo.lock` (un test vérifie qu'ils sont d'accord). Forme : `0.2.0` ou `0.2.0-beta.1`.
- **Python, git, outils** : l'adresse, la taille et l'empreinte dans `construction/composants.json`. L'empreinte se prend sur la page du
  projet, pas sur le fichier qu'on vient de télécharger. Python change pour Windows et Linux ensemble.
- **Une bibliothèque** : sa ligne dans `bibliotheques-windows.txt` et `bibliotheques-linux.txt`, empreinte comprise (page du fichier sur
  pypi.org).

Git et Python reçoivent des corrections de sécurité : à vérifier avant chaque version publiée.

## Les mises à jour depuis l'application

`guilde/mise_a_jour.py` cherche et installe, `guilde/signature.py` vérifie, `guilde/mise_a_jour_source.py` fixe les adresses et les clés publiques.
Chaque version publiée porte `flamou-mise-a-jour.json` et sa signature `.sig`. Ce qui est contacté et vérifié : [SECURITY.md](../SECURITY.md).

| Paquet | Installation | Si la nouvelle version ne s'affiche pas |
|---|---|---|
| Windows | l'installateur, sans fenêtre | l'ancien dossier revient |
| AppImage | le fichier est remplacé d'un coup | l'ancien fichier revient |
| `.deb` | le système demande le mot de passe (pkexec) ; sinon le fichier s'ouvre dans la logithèque | à la main : réinstaller l'ancien `.deb` |

C'est la page elle-même qui confirme, une fois son premier écran dessiné : un serveur qui répond derrière une page vide ne suffit pas. Sans
nouvelles d'elle trois minutes après le démarrage (dix en tout), l'ancienne version revient.

Une copie du code (git) ne propose jamais de mise à jour. Une fiche peut porter d'autres rubriques plus tard : les inconnues sont ignorées.

**Essayer un vrai passage de version** : `construction/essai_mise_a_jour.py` fabrique quatre versions avec d'autres adresses et une clé
d'essai, et joue GitHub sur ce PC. Une source changée qui ne se dit pas d'essai arrête la fabrication
(`construction/mise-a-jour-source.sha256`), et un paquet d'essai s'appelle toujours `ESSAI-…`.

## GitHub Actions

`.github/workflows/essais.yml` lance les tests sous Linux et Windows à chaque changement. `paquets.yml`, lancé à la main, fabrique les
trois fichiers et essaie l'installateur sous un vrai Windows. Ils n'ont que le droit de lire le code, aucun secret, et des actions fixées
par empreinte. Ils ne publient rien : les fichiers restent attachés à l'exécution, quatorze jours.

## Pas encore fait

- **Signature** : il faudra signer `Flamou.exe`, `desinstaller.exe` et l'installateur, entre le rassemblement et la compression
  (`construire.windows`). Python et git gardent la signature de leurs auteurs.
- **Retour automatique à l'ancienne version pour le `.deb`** : le système remplace les fichiers lui-même, Flamou n'en garde pas de copie.

## Sources

- Avertissement Windows : https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation
- Contrôle intelligent des applications : https://textslashplain.com/2026/04/28/smart-app-control/
- Tauri sous Windows, WebView2 : https://v2.tauri.app/distribute/windows-installer/
- WSL 2 : https://learn.microsoft.com/windows/wsl/install
- Windows d'essai : https://www.microsoft.com/evalcenter/evaluate-windows-11-enterprise
- Signature gratuite : https://signpath.org/terms
- Python : https://www.python.org/ftp/python/3.14.11/ et https://github.com/astral-sh/python-build-standalone
- MinGit : https://github.com/git-for-windows/git/releases
