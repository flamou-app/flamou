// L'oreille du mode mains libres : quand l'utilisateur commence-t-il à parler, quand a-t-il fini, et qu'a-t-il voulu dire ?
// Rien que du calcul (ni micro, ni page) : tests/test_mains_libres.py le vérifie avec node. Le mode est dans mains-libres.js.

export const MORCEAU_MS = 100;                 // un niveau sonore tous les 100 ms (dictee-worklet.js)
const FENETRE = 50;                            // 5 s de son pour connaître le bruit de la pièce
const FIN_MORCEAUX = 11;                       // 1,1 s de silence : il a fini. Plus court, on coupe les gens qui cherchent leurs mots.

/** Le niveau (RMS, sur 32768) d'un morceau de son. */
export function niveau(pcm) {
  let s = 0;
  for (const v of pcm) s += v * v;
  return pcm.length ? Math.sqrt(s / pcm.length) : 0;
}

export class Oreille {
  constructor() { this.oublier(); this.passe = []; }

  oublier() { this.parole = false; this.debut = []; this.silence = 0; }

  /** Le seuil suit le bruit de fond : le dixième le plus calme des 5 dernières secondes (une phrase a toujours des creux). */
  seuil() {
    const t = [...this.passe].sort((a, b) => a - b), fond = t.length ? t[Math.floor(t.length / 10)] : 0;
    return Math.min(1500, Math.max(250, 3 * fond));
  }

  /** Un morceau de plus. `flamouParle` : il faut alors parler plus fort, pour qu'un reste d'écho ne coupe pas la voix.
      Pas plus longtemps : l'anti-écho du navigateur hache les premiers mots, il faut se taire vite (une fausse alerte se rattrape, la lecture reprend).
      Rend "debut", "fin" ou null. */
  entendre(n, flamouParle = false) {
    this.passe.push(n);
    if (this.passe.length > FENETRE) this.passe.shift();
    const seuil = this.seuil();
    if (this.parole) {
      this.silence = n > seuil * 0.8 ? 0 : this.silence + 1;
      if (this.silence < FIN_MORCEAUX) return null;
      this.oublier();
      return "fin";
    }
    this.debut.push(n > (flamouParle ? Math.max(600, seuil * 1.8) : seuil));
    if (this.debut.length > 4) this.debut.shift();
    if (this.debut.filter(Boolean).length < 2) return null;
    this.oublier();
    this.parole = true;
    return "debut";
  }
}

const mots = (texte) => (texte || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, " ").trim().split(" ").filter(Boolean);

// Ce que Whisper écrit quand il n'y a que du bruit (il a appris sur des sous-titres).
const BRUIT = /^(?:sous titres? .*|merci d avoir regarde.*|abonnez vous.*|thanks for watching.*|subtitles by .*|amara org|musique|music|applaudissements)$/;

/** Le texte sans ce qui n'est pas de la parole ; "" s'il ne reste rien. */
export function utile(texte) {
  const net = (texte || "").replace(/\[[^\]]*\]|\([^)]*\)|\*[^*]*\*|♪/g, " ").replace(/\s+/g, " ").trim();
  const m = mots(net).join(" ");
  return !m || BRUIT.test(m) ? "" : net;
}

const POLIS = "(?:(?:ok|okay|d accord|bon|bien|super|parfait|genial|merci|merci beaucoup|c est bon|non|oui|allez|alright|thanks|thank you|great|perfect|no|yes)\\s+)*";
const ADIEU = new RegExp("^" + POLIS + "(?:au revoir|a bientot|a plus tard|a plus|bonne nuit|bonne soiree|bonne journee|ce sera tout|c est tout|c est tout pour (?:moi|l instant|aujourd hui)|"
  + "arrete d ecouter|arrete de m ecouter|coupe le micro|fin de la conversation|bye|bye bye|goodbye|good night|see you|see you later|that s all|that s all for now|stop listening)(?:\\s+(?:merci|flamou|thanks|thank you))*$");

/** Toute la phrase est un au revoir (« merci, au revoir »), pas une phrase qui en parle (« comment dit-on au revoir ? »). */
export const ditAuRevoir = (texte) => ADIEU.test(mots(texte).join(" "));

/** « Stop », « tais-toi » : Flamou se tait, et le travail en cours s'arrête. */
export const ditStop = (texte) => /^(?:flamou )?(?:stop|stoppe|arrete|annule|coupe|tais toi|silence|chut|be quiet|cancel)(?: flamou| stop)?$/.test(mots(texte).join(" "));

/** Le micro a-t-il seulement repris la voix de Flamou ? Presque toutes les paires de mots entendues sont dans ce qu'elle lisait. */
export function estEcho(entendu, lu) {
  const e = mots(entendu), l = mots(lu);
  if (e.length < 3) return false;
  const paires = new Set(l.slice(1).map((m, i) => l[i] + " " + m));
  const vues = e.slice(1).filter((m, i) => paires.has(e[i] + " " + m)).length;
  return vues / (e.length - 1) >= 0.7;
}

/** Une phrase à la fois ; une phrase très longue est coupée à une virgule, pour que le son arrive vite. */
export const phrases = (texte) => (texte || "").split(/(?<=[.!?…])\s+|\n+/).flatMap((x) => x.trim().match(/.{1,240}(?:[,;:]\s|\s|$)|.{1,240}/gu) || [])
  .map((x) => x.trim()).filter((x) => /[\p{L}\p{N}]/u.test(x));
