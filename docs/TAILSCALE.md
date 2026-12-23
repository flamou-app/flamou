# Accès depuis le téléphone : Tailscale, pas à pas

Écrit pour Ubuntu, avec un terminal : un assistant sans terminal viendra plus tard. « Guilde » est le nom technique de Flamou.

Objectif : ouvrir Flamou sur ton téléphone, n'importe où, **sans rien exposer sur Internet**.
Tailscale crée un réseau privé chiffré entre ton PC et ton téléphone ; Guilde n'écoute que sur ce
réseau et sur le PC lui-même, et garde sa propre authentification (appareils appairés).

Les règles suivies, et comment :

| Règle | Comment |
|---|---|
| Client officiel, dépôt tailscale.com, version stable, mises à jour auto | étapes 1 et 2 (dépôt `pkgs.tailscale.com/stable`, `--auto-update`) |
| Pas de Tailscale SSH | `--ssh=false` à l'étape 2 |
| Pas de Funnel (rien de public), pas de Serve | jamais activés : Guilde sert lui-même le HTTPS (étape 5) |
| ACL : seulement le téléphone vers le port 8600 du PC | étape 4 |
| Guilde garde sa propre authentification | appairage par QR code, cookie secret, appareils révocables |

**Tu lances toi-même chaque commande `sudo`** dans un terminal : aucun agent ne doit taper ton mot de passe.

---

## 1. Installer le client officiel sur le PC (sudo)

Ces quatre commandes ajoutent le dépôt officiel de Tailscale pour Ubuntu 26.04 (« resolute »,
vérifié : le dépôt existe), puis installent le paquet. Le dépôt est signé : sa clé va dans
`/usr/share/keyrings`, et apt refusera tout paquet non signé par Tailscale.

```bash
curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/resolute.noarmor.gpg | sudo tee /usr/share/keyrings/tailscale-archive-keyring.gpg >/dev/null
```

```bash
curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/resolute.tailscale-keyring.list | sudo tee /etc/apt/sources.list.d/tailscale.list
```

```bash
sudo apt-get update
```

```bash
sudo apt-get install -y tailscale
```

- 1 : télécharge la clé publique du dépôt et la range dans le trousseau d'apt.
- 2 : déclare le dépôt « stable » (le fichier ne contient qu'une ligne `deb … resolute main`, signée par cette clé).
- 3 : relit la liste des paquets disponibles.
- 4 : installe `tailscale` (le service `tailscaled` démarre tout seul).

## 2. Connecter le PC (sudo)

```bash
sudo tailscale up --ssh=false
```

Affiche un lien : ouvre-le et connecte-toi **toi-même** à ton compte Tailscale (Google, GitHub…).
`--ssh=false` : pas d'accès SSH par Tailscale.

```bash
sudo tailscale set --auto-update
```

Le client se mettra à jour tout seul (version stable).

```bash
tailscale ip -4
```

Note l'adresse (100.x.y.z) : c'est l'adresse privée du PC sur ton réseau Tailscale.

## 3. Le téléphone

Installe **Tailscale** depuis le Play Store (éditeur : Tailscale Inc.) et connecte-toi au **même compte**.

## 4. Les règles d'accès (console web, sans sudo)

Sur https://login.tailscale.com/admin :

1. **Machines** : sur le PC, « Edit ACL tags » → `tag:pc-guilde` ; sur le téléphone → `tag:telephone`.
   (Un appareil étiqueté n'expire plus ; c'est voulu pour un PC qui tourne en continu.)
2. **Access controls** : remplace la politique par celle-ci (le PC accepte seulement le téléphone,
   seulement sur le port 8600 ; le PC ne joint le téléphone que sur le port 8765 de l'appli compagnon,
   voir `docs/TELEPHONE.md` ; personne n'a de SSH) :

```json
{
  "tagOwners": {
    "tag:pc-guilde": ["autogroup:admin"],
    "tag:telephone": ["autogroup:admin"]
  },
  "grants": [
    {"src": ["tag:telephone"], "dst": ["tag:pc-guilde"], "ip": ["tcp:8600"]},
    {"src": ["tag:pc-guilde"], "dst": ["tag:telephone"], "ip": ["tcp:8765"]}
  ],
  "ssh": []
}
```

Attention : cette politique remplace celle par défaut (« tout le monde peut tout joindre »). Si
d'autres appareils de ton réseau Tailscale doivent se parler, ajoute-leur une règle.

3. **DNS** : active **MagicDNS** et **HTTPS Certificates**. Note le nom complet du PC
   (par exemple `mon-pc.exemple.ts.net`).

## 5. Le certificat HTTPS (sudo)

Préalable : avoir lancé une fois `deploiement/installer-services.sh` (il crée `~/.config/guilde`).

Le téléphone a besoin de HTTPS pour installer l'application, recevoir des notifications et
utiliser l'empreinte digitale. Tailscale fournit un certificat officiel (Let's Encrypt)
pour le nom privé du PC ; Guilde le sert lui-même, **sans Tailscale Serve**.

```bash
sudo tailscale cert --cert-file ~/.config/guilde/tls.crt --key-file ~/.config/guilde/tls.key NOM-COMPLET.ts.net
```

```bash
sudo chown $USER: ~/.config/guilde/tls.crt ~/.config/guilde/tls.key && chmod 600 ~/.config/guilde/tls.key
```

- La première demande le certificat (valable 90 jours) et l'écrit dans le dossier de réglages de Guilde.
- La seconde te rend propriétaire des deux fichiers (Guilde tourne sous ton compte) et protège la clé.

À savoir : le **nom** du PC (`….ts.net`) apparaît alors dans les registres publics de certificats.
Le nom seulement : rien n'est joignable depuis Internet. Le certificat se renouvelle en relançant la
même commande.

## 6. Dire à Guilde d'écouter sur Tailscale (sans sudo)

Dans `~/.config/guilde/env` (créé par `deploiement/installer-services.sh`), décommente et complète :

```
GUILDE_TAILSCALE=100.x.y.z
GUILDE_NOM_TAILSCALE=NOM-COMPLET.ts.net
GUILDE_CERT=/home/toi/.config/guilde/tls.crt
GUILDE_CLE=/home/toi/.config/guilde/tls.key
```

```bash
systemctl --user restart guilde
```

Guilde écoute alors sur `http://127.0.0.1:8600` (le PC) et `https://NOM-COMPLET.ts.net:8600` (le téléphone).

## 7. Appairer le téléphone

```bash
guilde appairer --nom téléphone
```

Scanne le QR code avec l'appareil photo du téléphone (Tailscale allumé), touche « Appairer », puis,
dans le menu de Chrome : **Ajouter à l'écran d'accueil**. Dans Guilde : Plus → Activer les
notifications. Pour retirer l'accès d'un appareil : Plus → Appareils, ou `guilde appareils --retirer N`.

---

## Après le HTTPS

Deux fonctions ont besoin du HTTPS :
- **déverrouillage par empreinte** (clé d'accès / passkey) en plus de l'appairage ;
- **notifications quand l'application est fermée** (Web Push). En attendant, les notifications
  arrivent quand l'application est ouverte ou en arrière-plan récent, sans doublon PC/téléphone.

## Navigateurs sur le téléphone (essais du 6 décembre 2026, Android 17)

| Navigateur | Guilde | Notifications application fermée | Empreinte |
|---|---|---|---|
| **Firefox** (complet) | oui | **oui** (service de push de Mozilla) | **oui** |
| Opera GX | oui | non (API absente) | non (API absente) |
| Firefox Focus | oui, mais l'appairage s'efface à la fermeture | non (abonnement refusé) | non |

Avec Firefox, Android doit aussi autoriser les notifications de **Firefox lui-même** (Réglages >
Applications > Firefox > Notifications), sinon rien ne s'affiche même si Guilde est autorisé.

## Piloter Flamou depuis le téléphone : ce que le serveur fournit (16 décembre 2026)

- **D'où l'on peut se connecter.** Le serveur refuse (403) tout appareil dont l'adresse n'est ni
  celle de ce PC (127.0.0.1, ::1) ni une adresse Tailscale (100.64.0.0/10 ou fd7a:115c:a1e0::/48),
  avant même de regarder l'appairage. Le réseau de la maison et Internet n'y ont donc pas accès,
  même si le port était ouvert par erreur. Ensuite, comme avant, il faut un appareil appairé
  (cookie `guilde`), et les écritures demandent l'en-tête `X-Guilde: 1`.
- **`GET /api/telephone`** (appareil appairé) : la vue mobile en une requête.
  `{"arret_global": bool, "agents": [{"id", "nom", "etat", "fil": "prive:<id>", "non_lus"}],
  "cartes": [{"id", "agent", "nom", "outil", "resume", "fil", "genre", "empreinte", "toujours"}],
  "bloquees": [{"id", "agent", "titre"}]}`.
  `empreinte` vrai : confirmer demande l'empreinte (achat). `toujours` faux : pas de bouton
  « toujours autoriser ».
- **Décider une carte depuis le téléphone** : `POST /api/validations/{n}` avec
  `{"decision": "confirmer" | "refuser" | "toujours" | "modifier"}`, comme sur le PC :
  mêmes règles, un achat confirmé sans empreinte est refusé.
- **Écrire à un agent** : `POST /api/fils/prive:<agent>/messages` avec `{"texte": "..."}`.
  Avec `"bref": true` (booléen), l'agent répond pour ce message en 1 à 3 phrases courtes, comme à l'oral, sans liste, titre ni markdown (bulle de BD du campement). Le message et la réponse restent dans sa conversation privée ; la consigne n'est envoyée au modèle que pendant ce tour et n'est pas gardée. Sans `bref`, ou si ce n'est pas le booléen `true`, rien ne change.
- **Suivre en direct** : `GET /api/evenements` (SSE). Chaque message porte `notif` :
  `{"mode": "systeme" | "discret", "appareils": [...]}` ou `null`. Une carte de validation ou une
  tâche bloquée donne toujours une notification ; si aucun appareil n'est regardé, c'est une
  notification système, envoyée aussi par Web Push aux appareils abonnés (`POST /api/push`).
- **Événements pour animer le campement** (Flamou Avatars), sur le même flux `GET /api/evenements`.
  Ils sont écrits dans la base par le processus qui fait le travail (serveur ou terminal), puis envoyés
  par le serveur, en général en moins d'une seconde :
  - `delegation` : `{"type": "delegation", "tache": "T-3", "de": "chef", "vers": "specialiste", "fil": "salon:atelier"}` :
    la tâche est vraiment créée. de et vers sont des identifiants d'agents (de vaut utilisateur
    quand c'est l'utilisateur qui confie la tâche, depuis l'interface ou le terminal) ; fil est la
    conversation d'où elle est confiée. Une délégation refusée n'émet rien. L'événement outil de
    deleguer (etat: "debut") part, lui, avant l'exécution, même en cas de refus.
  - `tache_rendue` : `{"type": "tache_rendue", "tache": "T-3", "par": "specialiste", "demandeur": "chef"}` :
    la tâche est vraiment terminée, après la relecture s'il y en a une (rien quand elle part en relecture).
    par est l'agent qui a fait le travail.
  - `memoire` : `{"type": "memoire", "action": "note", "id": "s1a2b3c4", "portee": "moi", "auteur": "utilisateur",
    "total_actifs": 12}` : une écriture dans les souvenirs, d'où qu'elle vienne (outil d'agent, utilisateur,
    consolidation, import, savoir de départ). action vaut note, corrige, perime ou oublie.
    Pour corrige, id est le nouveau souvenir. auteur est la source du souvenir (utilisateur,
    agent:<id>, consolidation, import:<source>, savoir de départ…). total_actifs compte les
    souvenirs non périmés, toutes portées confondues, après l'action.
  - L'instantané `{"type": "etat", …}`, envoyé à l'ouverture du flux puis à chaque changement, porte
    `souvenirs` : ce même nombre de souvenirs actifs.
- **Arrêt d'urgence** : `POST /api/stop`.

L'affichage de cette vue est laissé à Flamou Design.
