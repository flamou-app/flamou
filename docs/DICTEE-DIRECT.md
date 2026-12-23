# Dictée en direct

Le texte s'écrit dans la zone de saisie **pendant** que l'utilisateur parle, au lieu d'arriver d'un coup à la fin. Tout se passe sur le PC :
le son ne part nulle part.

## 1. Comment la voix est transcrite (sans le direct)

`POST /api/voix/transcrire` (en-tête `X-Guilde: 1`, cookie d'appairage) : le corps de la requête est l'enregistrement entier, l'en-tête
`Content-Type` dit son format (`audio/webm`, `audio/ogg`, `audio/mp4`, `audio/wav`, `audio/mpeg`). Réponse : `{"texte": "…"}`.
Un enregistrement vide ou de plus de 25 Mo est refusé. L'interface l'appelle au clic de fin (`dicter()` dans `app.js`, `MediaRecorder`, 2 minutes au plus).

Qui transcrit, dans l'ordre (`guilde/annexes.py`, `Annexes.transcrire`) :

1. **Whisper que Flamou lance elle-même** (`guilde/sens.py`, classe `Dictee`) : programme `whisper-server` (whisper.cpp, processeur) et modèle
   `ggml-small-q5_1` (190 Mo), lancés à la première dictée, arrêtés après 300 s sans demande (`inactivite_s`, 30 s à 1 h). Les fichiers sont posés par le
   moteur d'installation (`docs/INSTALLATION-OUTILS.md`, identifiant `dictee`, environ 263 Mo avec ffmpeg) : `GET /api/installations/dictee` donne la carte,
   `POST /api/installations/dictee/accepter` lance le téléchargement. Réglages : `GET/POST /api/sens/dictee` (`actif`, `inactivite_s`, `langue`, `vocabulaire`).
   Le son est converti en WAV 16 kHz mono par ffmpeg, sauf s'il est déjà dans ce format (c'est le cas de la dictée en direct : pas de ffmpeg).
2. **Sinon, un service branché à la main** dans `donnees/modeles.yaml` (ligne `transcription:`, adresse compatible OpenAI `/v1/audio/transcriptions`).
   S'il y en a un, il **prime** sur celui de Flamou. C'est le cas sur le PC de l'auteur.
3. Sinon : pas de dictée (`GET /api/voix` rend `"transcription": false`, le bouton micro n'est pas affiché).

Limites : le service branché à la main peut avoir les siennes (celui de l'auteur coupe à 150 s et 60 Mo). Le modèle travaille par fenêtres de 30 s ;
un long enregistrement envoyé d'un bloc se dégrade (voir les mesures plus bas).

## 2. Le contrat de la dictée en direct

`GET /api/voix` contient `"dictee_direct": true` quand la dictée en direct est possible (c'est la même condition que `transcription`).

### Connexion

WebSocket `ws(s)://<hôte>/api/voix/dictee` (même hôte et même origine que la page, le cookie d'appairage part tout seul).

- Un navigateur ne peut pas ajouter l'en-tête `X-Guilde` à un WebSocket. La garde est donc : cookie d'appairage (`SameSite=Strict`), origine
  identique à l'hôte, accès réservé à ce PC et à Tailscale, appareil non verrouillé. Sinon la connexion est refusée avant d'être ouverte (HTTP 403 côté navigateur, pas de message).
- La politique de sécurité de la page (`connect-src 'self'`) laisse passer ce WebSocket sur les navigateurs récents.

### Le son envoyé

Des messages **binaires** : PCM 16 bits signé, petit-boutiste, 16 000 Hz, un seul canal, sans en-tête. La taille d'un morceau est libre
(100 ms à 1 s ; plus de 1 Mo est refusé). Un morceau peut couper un échantillon en deux : le serveur recolle.

**Pourquoi PCM et pas le `MediaRecorder` WebM/Opus ?** Seul le premier morceau d'un `MediaRecorder` a l'en-tête : les suivants ne se lisent pas seuls,
il faudrait tout recoller et tout décoder avec ffmpeg à chaque morceau (et Safari envoie du MP4, plus délicat encore). ffmpeg manque sur beaucoup de PC
(Windows, ou Linux sans installation de Flamou). Le PCM se découpe à la seconde près et va tel quel au modèle. Le prix : un petit `AudioWorklet` côté page (§4).

### Messages du client (texte JSON)

| message | effet |
|---|---|
| `{"type": "fin"}` | l'utilisateur a arrêté : le serveur finit de transcrire, répond `final`, ferme |
| `{"type": "annuler"}` | jette tout : répond `annule`, ferme, aucun texte |

Fermer le WebSocket sans rien dire vaut `annuler`.

### Messages du serveur (JSON)

| `type` | contenu | quand |
|---|---|---|
| `pret` | `format: "pcm16"`, `taux: 16000`, `duree_max_s: 180` | tout de suite, la page peut envoyer du son |
| `partiel` | `n` (compteur), `stable`, `provisoire`, `duree_s` (son reçu), `traite_s` (son que le texte reflète) | à chaque changement du texte |
| `final` | `texte`, `duree_s`, `limite` (vrai si la dictée a atteint 180 s) | après `fin` ; ensuite le serveur ferme |
| `annule` | | après `annuler` |
| `erreur` | `code`, `message` (en français, affichable), `texte` (ce qui était déjà validé) | puis le serveur ferme |

**À afficher :** `stable + " " + provisoire`. Le `stable` ne change plus jamais (il ne fait que grandir) ; le `provisoire` est l'hypothèse sur la phrase en cours et peut
être réécrit à chaque message (à montrer en gris). Au clic d'arrêt, garder ce texte affiché : `final.texte` arrive 2 à 5 secondes plus tard et le remplace.

Codes d'erreur : `indisponible` (aucune transcription installée ou activée ; envoyé juste après l'ouverture), `occupe` (déjà 2 dictées en cours),
`transcription` (le modèle a répondu une erreur ou ne répond plus, en cours de route), `inactif` (aucun message du client depuis 15 s), `morceau` (morceau de plus de 1 Mo).
`erreur` rend toujours `texte` : l'interface le garde dans le champ, rien n'est perdu.

**Micro absent ou refusé** : c'est avant la connexion, dans le navigateur (`getUserMedia` échoue). N'ouvre le WebSocket qu'une fois le micro obtenu. Micro muet :
le serveur ne transcrit que de la parole ; `final.texte` vaut `""`.

### Ce que fait le serveur

Le son est découpé en phrases par l'énergie (trames de 30 ms, seuil adapté au bruit de fond). Une pause de 0,5 s ferme une phrase : elle est transcrite une
fois et son texte passe dans `stable`. Une phrase de plus de 10 s est coupée au creux le plus calme. La phrase en cours est retranscrite dès qu'il y a 0,8 s de son
de plus : c'est le `provisoire`. Une seule transcription à la fois par dictée. Rien n'est écrit sur le disque. Marche avec n'importe quel modèle qui prend un WAV et rend du texte.

Nettoyage : une dictée qui disparaît (onglet fermé, réseau coupé) est vue tout de suite à la fermeture du WebSocket, ou après 15 s sans message ; la place est alors rendue.
Le calcul déjà lancé finit mais son résultat est jeté.

## 3. Mesures (PC de test : 6 cœurs, Whisper small q5_1 sur processeur, 6 threads, sans carte graphique)

Fichier d'essai : une lecture de 28,9 s, 16 kHz (voix de synthèse), envoyée en temps réel par morceaux de 1 s au WebSocket de l'application lancée pour de vrai
(le service Whisper de l'auteur derrière), puis les 115 s d'un enregistrement fait de la même lecture répétée.

| mesure | 29 s | 115 s |
|---|---|---|
| 1er texte affiché | 0,6 à 1,0 s | 0,9 s |
| retard du texte sur le son (médiane / maximum) | 1,7 à 2,3 s / 3,5 à 5,4 s | 2,3 s / 4,4 s |
| attente entre l'arrêt et le texte final | 3,4 à 5,3 s (4 essais) | 2,2 s |
| erreurs de mots du texte final (WER) | 0,19 | 0,19 |
| erreurs de mots en un seul envoi à la fin | 0,13 | 0,43 |

- **Coût** : une transcription dure de 0,7 s (1 s de son) à 4,5 s (10 s de son). Sur 29 s de parole le modèle a travaillé 98,9 s de processeur contre 28,8 s pour un seul envoi
  (3,4 fois plus), soit environ 3 cœurs occupés pendant la dictée. Le processus Flamou : 0,65 s de processeur, environ 90 Mo de mémoire de plus. Le modèle Whisper : 350 à 510 Mo de mémoire vive.
- **Qualité** : sur le fichier court le direct fait un peu plus d'erreurs que l'envoi unique (0,19 contre 0,13, quelques mots comme « PETG » mal reconnus dans les deux cas) ;
  sur 115 s c'est l'inverse, Whisper se dégrade sur un long bloc et les phrases courtes le sauvent.
- Annuler, fermer brutalement 3 fois de suite puis redicter, refus sans cookie ou avec une origine étrangère, 3 dictées en même temps (la 3e reçoit `occupe`),
  15 s de silence radio (`inactif`), micro muet, service qui ne répond pas, aucune transcription installée : tous essayés sur l'application, voir `tests/test_dictee_direct.py` pour les mêmes cas en test automatique.

## 4. Côté page : capter le micro en PCM 16 kHz

`AudioContext` donne le son par blocs de 128 échantillons, à la fréquence de la carte son (souvent 48 000 Hz). Le fichier ci-dessous (à servir depuis
`statique/`, la politique de sécurité interdit un script `blob:`) le ramène à 16 kHz et le rend par morceaux de 100 ms. Testé hors navigateur
(blocs simulés à 48 000, 44 100 et 16 000 Hz : bon nombre d'échantillons, bonne fréquence, bonne amplitude) ; pas essayé dans un vrai navigateur.

```js
class DicteeMicro extends AudioWorkletProcessor {
  constructor() { super(); this.pas = sampleRate / 16000; this.t = 0; this.somme = 0; this.n = 0; this.sortie = []; }
  process(entrees) {
    const x = entrees[0][0];
    if (!x) return true;
    for (const v of x) {                                   // 16 kHz : on moyenne les échantillons de la fenêtre (évite le repliement)
      this.somme += v; this.n++; this.t++;
      if (this.t >= this.pas) {
        this.t -= this.pas;
        this.sortie.push(Math.max(-1, Math.min(1, this.somme / this.n)) * 32767);
        this.somme = 0; this.n = 0;
      }
    }
    if (this.sortie.length >= 1600) {                      // un morceau tous les 100 ms
      const morceau = Int16Array.from(this.sortie).buffer;
      this.port.postMessage(morceau, [morceau]);
      this.sortie = [];
    }
    return true;
  }
}
registerProcessor("dictee-micro", DicteeMicro);
```

```js
const flux = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });   // micro refusé ou absent : ici
const ctx = new AudioContext();
await ctx.audioWorklet.addModule("/dictee-worklet.js");
const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/voix/dictee`);
ws.binaryType = "arraybuffer";
ws.onmessage = (m) => { const e = JSON.parse(m.data); /* pret | partiel | final | erreur | annule */ };
ws.onopen = () => {
  const micro = new AudioWorkletNode(ctx, "dictee-micro");
  micro.port.onmessage = (m) => ws.readyState === 1 && ws.send(m.data);                  // un morceau de 100 ms
  ctx.createMediaStreamSource(flux).connect(micro);
};
// à l'arrêt : attendre ~150 ms (le dernier morceau), puis ws.send(JSON.stringify({ type: "fin" }));  annuler : ws.send('{"type":"annuler"}')
```

## 5. Ce qui n'est pas prouvé

- Aucun essai dans un navigateur ni sur un téléphone : le contrat est essayé avec un client Python et des tests automatiques. L'extrait de la page (§4) est vérifié par simulation seulement.
- Windows : le code est le même (rien de propre à Linux, pas de ffmpeg pour le direct), mais aucun essai n'y a été fait.
- Une voix humaine au micro (bruit de fond, souffle) : le découpage en phrases a été réglé sur de la voix de synthèse propre. Le seuil s'adapte au bruit mais n'a pas été essayé sur un vrai micro.
- Une seule voix, une seule langue (français, la langue réglée dans `/api/sens/dictee` ou `modeles.yaml`).
- Sans carte graphique et avec un gros modèle (large), le retard serait bien plus grand : le coût est proportionnel à la taille du modèle.
