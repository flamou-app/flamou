# Liaison Forge ↔ Flamou (contrat 1)

Quand Forge et Flamou sont installés sur le même PC, ils se trouvent tout seuls. Il n'y a rien à régler à la main :

- les agents de Flamou ont les outils de Forge et travaillent directement dans ses projets ;
- depuis l'onglet Agent de Forge, on discute avec n'importe quel agent de Flamou.

Tout passe par 127.0.0.1. Les jetons restent dans des fichiers lisibles par l'utilisateur seul ; une annonce ne
donne que leur chemin, jamais leur valeur. Les deux annonces sont en JSON encodé en **UTF-8** sur tous les systèmes
(un nom d'utilisateur accentué apparaît dans les chemins des jetons).

## 0. Où sont les annonces, système par système

| Annonce | Linux | Windows | macOS |
|---|---|---|---|
| Forge | `~/.config/forge/liaison.json` (`$XDG_CONFIG_HOME/forge` si c'est un chemin absolu) | `%LOCALAPPDATA%\Forge\reglages\liaison.json` | `~/.config/forge/liaison.json` |
| Flamou | `~/.config/guilde/liaison.json` | `%LOCALAPPDATA%\Guilde\reglages\liaison.json` | `~/Library/Application Support/Guilde/reglages/liaison.json` |

Sous Windows, `%LOCALAPPDATA%` vaut d'habitude `C:\Users\<utilisateur>\AppData\Local` ; sans cette variable, les
deux applications prennent ce chemin-là. Les deux dossiers suivent la même règle (`<LOCALAPPDATA>\<Appli>\reglages`) :
réglages propres à ce PC, pas synchronisés avec le compte Microsoft, comme `systeme.dossier_reglages()` de Flamou.

Variables d'essai, qui priment partout : `FORGE_CONFIG` (dossier de réglages de Forge, donc de son annonce),
`GUILDE_CONFIG_APPS` (dossier où Forge cherche l'annonce de Flamou), `GUILDE_LIAISON_FORGE` (fichier où Flamou
cherche l'annonce de Forge).

## 1. L'annonce de Forge : `~/.config/forge/liaison.json` (Windows : `%LOCALAPPDATA%\Forge\reglages\liaison.json`)

Forge la réécrit à chaque démarrage du backend (`forge_backend/liaison.py`), en mode 0600 et de façon atomique.
Avec `FORGE_CONFIG`, un Forge d'essai annonce dans son propre dossier, sans jamais remplacer celui de l'utilisateur.
Sous Windows, le mode 0600 n'existe pas : le fichier est protégé par les droits du profil (`AppData` n'est lisible
que par l'utilisateur et les administrateurs). `jeton_fichier` y vaut
`C:\Users\<utilisateur>\AppData\Local\Forge\reglages\mcp-jeton`.

```json
{
  "contrat": 1,
  "application": "forge",
  "nom": "Forge",
  "version": "0.1.0",
  "description": "Studio 3D Forge (…)",
  "url": "http://127.0.0.1:8765",
  "sante": "http://127.0.0.1:8765/api/sante",
  "mcp": {
    "url": "http://127.0.0.1:8765/mcp/",
    "jeton_fichier": "/home/<utilisateur>/.config/forge/mcp-jeton",
    "entete_jeton": "X-Forge-Jeton",
    "entetes": {"X-Forge-Origine": "guilde"}
  },
  "conseilles": ["analyser", "apercu", "…"],
  "sensibles": ["preparer_envoi_imprimante", "regler_moteur_cao", "importer_fichier", "ajouter_gabarit_cao"],
  "modifient": ["…"],
  "tous": ["…"],
  "pid": 12345,
  "maj_le": "2026-12-21T15:00:00+0100"
}
```

Le sens de chaque champ :

- `conseilles` : les outils à donner aux agents comme leurs propres outils (les `natifs` d'`outils-mcp.yaml`). Ce
  sont les essentiels de l'agent de Forge, plus la gestion des projets et des plateaux importés : simulation,
  allègement, optimisation de forme, déplacement d'une pièce sur un plateau, grappe…
- `sensibles` : les outils à faire passer par une carte de validation de Flamou. Aucun outil de Forge ne lance
  d'impression : `preparer_envoi_imprimante` ne fait que copier le G-code, et c'est l'utilisateur qui lance.
- `modifient` : les outils qui modifient le projet. Ils suivent aussi le curseur d'autonomie de Forge.
- `tous` : la liste complète, aussi disponible par `tools/list` du MCP.
- `pid` : le processus qui a écrit l'annonce. Pour savoir si Forge est ouvert, il faut interroger `sante` : un
  fichier d'annonce présent ne veut pas dire que Forge tourne.

## 2. L'annonce de Flamou : `~/.config/guilde/liaison.json` (Windows : `%LOCALAPPDATA%\Guilde\reglages\liaison.json`)

Flamou l'écrit au démarrage de son serveur, dans `systeme.dossier_reglages()`, en mode 0600 et de façon atomique.

```json
{
  "contrat": 1,
  "application": "flamou",
  "nom": "Flamou",
  "url": "http://127.0.0.1:8600",
  "jetons": {"forge": "/home/<utilisateur>/.config/guilde/jeton-forge"},
  "maj_le": "…"
}
```

Forge s'en sert de cette façon :

- il prend `url` (seulement une adresse de ce PC), le jeton de `jetons.forge` et `nom`, qui est affiché après le
  nom de l'agent ;
- sans annonce, il garde l'ancien comportement : `jeton-forge` dans le dossier de réglages de Flamou
  (`~/.config/guilde/jeton-forge` sous Linux) et `http://127.0.0.1:8600`.

## 3. Ce que fait Flamou avec l'annonce de Forge

Le branchement automatique d'`outils-mcp.yaml` :

- **Pas d'entrée `forge` :** Flamou en crée une à partir de l'annonce, avec `auto: true`.
  - `url`, `jeton_fichier`, `entete_jeton`, `entetes` et `description` viennent de l'annonce ;
  - `prefixe: forge3d`, `natifs` = `conseilles` et `sensibles` = `sensibles` ;
  - `agents` : ceux dont la spécialité touche à la 3D (le Modeleur s'il existe).
- **Une entrée `forge` avec `auto: true` :** Flamou met à jour l'adresse, le jeton, `natifs` et `sensibles` à chaque
  changement de l'annonce. `sensibles` est l'union de la liste de l'annonce et de celle de l'utilisateur ; on n'en
  retire jamais rien. `agents` n'est jamais modifié.
- **`auto: false` :** Flamou ne touche plus à l'entrée.
- **Une entrée faite à la main qui mène déjà à Forge** (même url, pas de clé `auto`) : Flamou la passe en
  `auto: true` et complète `natifs`, en gardant tout ce que l'utilisateur a ajouté.

## 4. Discuter avec tous les agents de Flamou depuis Forge

`GET /api/externe/agents` renvoie **tous** les agents de l'équipe, chacun avec `outils_forge` :

```json
{"agents": [{"id": "modeleur", "nom": "Modeleur", "local": true,
             "specialite": "…", "outils_forge": true}]}
```

- `messages`, `reponse`, `arreter` et `validations/{n}` acceptent tout agent de l'équipe venant de Forge.
- `impression-finie` et `retours/{n}` restent réservés aux agents branchés à Forge.
- Un agent sans les outils de Forge discute normalement. Pour une demande de 3D, il la confie à un agent qui a
  Forge, grâce au renvoi déjà présent dans `agent.py`.
- Forge affiche ces agents avec `outils_forge: false`. Un ancien Flamou, qui n'envoie pas ce champ, ne listait
  que les agents branchés : Forge les considère donc comme branchés.

## Règles qui ne changent pas

- Aucune impression n'est jamais lancée automatiquement.
- Les secrets ne sont jamais copiés dans une annonce, un YAML ou `config.json`.
- Le Forge d'essai du banc (`~/Forge-essais`, port 8766) n'annonce que dans son propre dossier.
