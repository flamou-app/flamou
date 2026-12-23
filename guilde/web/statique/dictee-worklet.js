// Dictée en direct : ramène le son du micro à 16 kHz (la fréquence de la carte son est souvent 48 000 Hz) et le rend par morceaux de 100 ms.
// Servi depuis statique/ : la politique de sécurité de la page interdit un script créé à la volée. Voir docs/DICTEE-DIRECT.md, §4.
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
