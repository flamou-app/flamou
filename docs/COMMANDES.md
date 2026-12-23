# Flamou depuis le code : commandes, dossiers, tests

Pour les développeurs. Pour simplement l'utiliser : [README](../README.fr.md). « Guilde » est le nom technique de Flamou : celui du
paquet Python, de la commande, des dossiers et des réglages.

## Installation

Les installateurs, et comment les fabriquer : [INSTALLATEURS.md](INSTALLATEURS.md). Depuis le code :

```bash
cd flamou      # le dossier du programme
python3 -m venv --without-pip .venv
pip3 --python .venv/bin/python install -e ".[dev]"
.venv/bin/guilde serveur   # ouvre l'interface dans le navigateur : tout le reste s'y fait
```

Pour que les agents lancent des commandes (tests, scripts), il faut bubblewrap, qui les enferme dans un bac à sable :
`sudo apt install bubblewrap`. Sans lui, elles sont refusées. Ce qu'elles voient du PC se règle dans Profil › Permissions ;
le détail est dans `SECURITY.md`.

L'IA se choisit dans Profil › Intelligence, trois façons au choix :

- **un modèle sur ce PC** : Guilde mesure le PC, conseille un modèle (`guilde/catalogue.py`), puis télécharge son moteur (llama.cpp) et le modèle, vérifie leur empreinte, puis les lance, les
  surveille et les arrête elle-même, sans systemd (`guilde/moteur_local.py`) ;
- **Ollama, LM Studio ou une adresse compatible OpenAI** déjà en place (`guilde/liaisons.py`) ;
- **une clé d'API** (Claude, ChatGPT, Gemini, Grok, Mistral), avec un budget par jour et par mois (`guilde/tarifs.py`).

Une installation qui lance son modèle par son propre script (`script_principal` dans `donnees/ia.yaml`) garde la main : Guilde
n'y touche pas, se met en pause quand il ne répond plus et reprend toute seule. Après 15 minutes sans travail, le modèle
s'endort pour rendre la carte graphique ; le premier message le réveille.

Pour qu'un tel script profite de la réserve de lecture et des réglages rapides, crée `donnees/reserve/` et ajoute à `llama-server` :
`--slot-save-path <donnees>/reserve --cache-ram 0 --ctx-checkpoints 4 -ub 2048 --spec-type draft-mtp
--spec-draft-n-ubatch 256 -ctkd q8_0 -ctvd q4_0`, retire `-ncmoe`, `-ngl` et `-ot` (une seule de ces options empêche le moteur de répartir lui-même selon la place libre) et mets
`GGML_OP_OFFLOAD_MIN_BATCH=128` devant la commande. Sans elles, tout marche comme avant, sans le gain.

Guilde a été essayée sous Linux, et dans un Windows 11 jetable (installation, fenêtre, bac à sable) : voir docs/ESSAIS-WINDOWS.md.
Le moteur d'IA lui-même n'a pas encore tourné sous Windows (pas de carte graphique dans la machine d'essai).

Pour que Guilde tourne en permanence (service utilisateur, sans sudo) et ouvrir l'interface :

```bash
deploiement/installer-services.sh
```

L'interface est sur `http://127.0.0.1:8600`. Au premier démarrage, elle s'ouvre toute seule dans le navigateur du PC, avec un
code à usage unique : rien ni personne d'autre sur le réseau ne peut prendre cette place. Un autre navigateur du même PC
s'autorise par le bouton « Ouvrir », un téléphone par le QR code de Profil › Appareils.
Pour le téléphone : `docs/TAILSCALE.md` (accès par Tailscale en HTTPS ; dans Firefox, empreinte et
notifications application fermée).

## Utilisation

Conversations :

| Commande | Rôle |
|---|---|
| `guilde serveur` | agents + interface web (c'est ce que lance le service) |
| `guilde appairer [--nom téléphone]` / `guilde appareils [--retirer N]` | autoriser un appareil, ou lui retirer l'accès |
| `guilde parler [agent]` | conversation privée (Majordome par défaut ; `/aide` pour les commandes internes) |
| `guilde salon creer atelier --membres chef,specialiste,relecteur [--projet drone]` | créer un salon |
| `guilde salon atelier` | discuter dans un salon : `@specialiste` donne la parole, `@tous` à tout le monde |
| `guilde fils` / `guilde lire FIL` | toutes les conversations, y compris entre agents (`dm:chef~specialiste`, `tache:3`) |
| `guilde travailler [--jusqua-calme]` | laisser les agents avancer leurs tâches sans conversation ouverte |

Équipe et tâches :

| Commande | Rôle |
|---|---|
| `guilde agents` | annuaire (spécialité, état) |
| `guilde agent nouveau ID --modele chef-de-projet` / `--copie AGENT` | ajouter ou dupliquer un agent |
| `guilde agent pause\|activer\|desactiver ID` | mettre en pause, réactiver, désactiver |
| `guilde taches [--toutes]` / `guilde tache N` | tableau des tâches ; carte et historique des passations |
| `guilde tache creer "titre" --pour AGENT --demande "…"` | confier soi-même une tâche |
| `guilde tache relancer N` / `guilde tache annuler N` | débloquer ou annuler une tâche |
| `guilde validations` / `guilde valider N confirmer\|modifier\|refuser\|toujours` | cartes de validation |
| `guilde regles [--retirer N]` | règles « toujours autoriser » |
| `guilde stop` / `guilde reprendre` | arrêt global de tous les agents |
| `guilde audit` | journal de toutes les actions des agents |

Mémoire :

| Commande | Rôle |
|---|---|
| `guilde memoire [agent] [--perimes] [--portee projet:drone]` | ce que sait un agent |
| `guilde retenir "…" [--type preference] [--prive] [--portee projet:drone]` | noter un souvenir soi-même |
| `guilde corriger ID "…"` / `guilde oublier ID` | corriger (l'ancien reste, périmé) / effacer |
| `guilde fil-rouge [agent\|salon:x\|tache:3]` | objectif, plan, décisions, prochaine action |
| `guilde lecons [valider\|refuser ID]` | leçons proposées par les agents |
| `guilde consolider` | consolidation « sommeil » : doublons, profil, résumé de la journée |
| `guilde historique-memoire` / `guilde annuler-memoire COMMIT` | historique git de la mémoire, retour arrière |
| `guilde moi [--nom … --adresse tu\|vous --pronoms …]` | comment les agents s'adressent à toi |
| `guilde sauvegarder [fichier]` / `sauvegardes` / `restaurer FICHIER` | sauvegarde complète, retour arrière |
| `guilde deplacer [dossier]` | déplacer les données (Guilde arrêtée), mots de passe gardés |
| `guilde etat` / `guilde journal` | serveur, file, alertes ; durées et cache des requêtes |

Modèles d'agents fournis : `majordome`, `chef-de-projet` (id `chef`), `developpeur`, `relecteur`, `forgeron`.
Packs facultatifs : `guilde pack impression-3d` (spécialiste 3D, et Forge s'il est installé). Les commandes sont dans `.venv/bin/guilde` (ou `.venv/bin/python -m guilde`).

## Où sont les choses

```
guilde/          code : llm.py (client du modèle), profils.py (un par modèle), ia.py (choix des IA), contexte.py (zones A/B/C), agent.py (tour par fil,
                 compactage, reprise), orchestrateur.py (file, priorités, vigie, pause, arrêt),
                 fils.py (privé, salon, dm, tâche ; cloisonnement), equipe.py (tours de parole,
                 délégation, tableau des tâches, garde-fous), validations.py, outils.py,
                 memoire/ (souvenirs, fil rouge, git), consolidation.py, cli.py
guilde/modeles-agents/, guilde/packs/  modèles d'agents, packs facultatifs
données          TES données, hors du programme : ~/.local/share/guilde/donnees (ou GUILDE_DONNEES, ou le dossier
                 donnees/ d'une ancienne installation) (dépôt git à part, ignoré par celui du code) : agents/, moi/, salons/,
                 projets/<p>/partage (dossier de travail partagé), taches/, a-valider/, journal/,
                 guilde.sqlite (messages de tous les fils, file d'attente, tâches, validations, audit)
tests/           tests rapides (faux modèle, faux serveurs d'IA) ; tests/longs : preuve de continuité avec un vrai modèle
guilde/web/      serveur web (API, appairage, événements en direct) et interface PWA (statique/)
deploiement/     service systemd utilisateur de Guilde et son script d'installation
bureau/          la fenêtre de l'application de bureau (Tauri) ; son dialogue avec Guilde : guilde/application.py
construction/    fabrique les installateurs Windows et Linux (construire.py)
outils/          icônes et captures d'écran, refaites par un script
```

## Tests

```bash
.venv/bin/python -m pytest                                  # rapides, quelques secondes
GUILDE_TESTS_LONGS=1 .venv/bin/python -m pytest -s tests/longs   # vrai modèle, ~20 min, carte graphique libre
```

`python3 construction/controle.py` refuse les données personnelles, les clés et les jetons : à lancer avant de proposer un changement.
