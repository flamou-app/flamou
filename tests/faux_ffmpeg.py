"""Un faux ffmpeg pour les tests : écrit 2 s de silence (16 kHz, mono) dans le dernier argument ; échoue si l'entrée contient « MAUVAIS »."""
import sys
import wave

entree = open(sys.argv[sys.argv.index("-i") + 1], "rb").read()
if b"MAUVAIS" in entree:
    sys.exit("Invalid data found when processing input")
with wave.open(sys.argv[-1], "wb") as w:
    w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
    w.writeframes(b"\0\0" * 32000)
