# Contribuer à Flamou

Merci ! *In English: [CONTRIBUTING.md](CONTRIBUTING.md).*

## Sans programmer

- **Signale un problème** dans [Issues](../../issues) : ce que tu as fait, ce que tu attendais, ce qui s'est passé. La page est publique :
  pas de mot de passe, de mail ni de conversation privée, et cache ton nom sur les captures.
- **Une faille de sécurité** se signale en privé : [SECURITY.md](SECURITY.md).
- **Essaie la bêta** en suivant [BETA.md](docs/BETA.md), surtout sous Windows avec une carte graphique.

## Avec du code

1. Pour un gros changement, ouvre d'abord une Issue : on vérifie ensemble que l'idée convient.
2. Installe depuis le code et lance les tests : [COMMANDES.md](docs/COMMANDES.md). Aucune IA ni carte graphique nécessaire.
3. Une demande de fusion fait une chose, avec un test. Les textes montrés à l'utilisateur restent simples.
4. Avant d'envoyer :

```bash
.venv/bin/python -m pytest
```

```bash
python3 construction/controle.py
```

Le second refuse les noms, adresses, dossiers personnels, clés et jetons. Dans les exemples, invente : Camille, `exemple.fr`, `192.168.1.20`.

**À respecter** : aucune donnée n'est envoyée sans que la personne l'ait choisi ; une action qui engage (envoyer, payer, publier, effacer)
passe par une carte ; chaque modification marche sous Linux et sous Windows ; une nouvelle bibliothèque a une licence libre compatible avec l'AGPL 3.0 et
une ligne dans [COMPOSANTS.md](COMPOSANTS.md). Le code et les commentaires sont en français.

En proposant un changement, tu confirmes avoir le droit de le donner, et tu l'offres sous la [licence de Flamou](LICENSE), `AGPL-3.0-only`. Un code écrit avec
une IA est accepté si tu l'as relu et compris ; dis-le.

Sois correct avec les autres : voir les [règles de conduite](CODE_OF_CONDUCT.md).
