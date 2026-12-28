"""Les agents connaissent le matériel du PC, dans une ligne qui ne change pas (leurs consignes restent en cache)."""

import json

from guilde import machine
from guilde.contexte import socle
from guilde.fiches import charger_agent


def simuler(monkeypatch, chemin, **pc):
    chemin.write_text(json.dumps({"processeur": "Ryzen 5", "coeurs": 6, "memoire": 32 * machine.GO, **pc}), encoding="utf-8")
    monkeypatch.setenv("GUILDE_MACHINE", str(chemin))


def test_le_socle_donne_le_materiel(g, monkeypatch, tmp_path):
    lire = lambda: socle(charger_agent(g.cfg.donnees, "majordome"), g.cfg.donnees)
    simuler(monkeypatch, tmp_path / "a.json", cartes=[{"nom": "Radeon RX 6700 XT", "marque": "AMD", "memoire": 12 * machine.GO, "integree": False, "vram_libre": 5}])
    avant = lire()
    assert "processeur Ryzen 5 (6 cœurs), 32 Go de mémoire, carte graphique AMD Radeon RX 6700 XT avec 12 Go de mémoire vidéo" in avant
    assert lire() == avant
    simuler(monkeypatch, tmp_path / "b.json", cartes=[])
    assert "pas de carte graphique dédiée" in lire()


def test_une_mesure_ratee_ne_bloque_pas_les_agents(g, monkeypatch, tmp_path):
    monkeypatch.setenv("GUILDE_MACHINE", str(tmp_path / "absent.json"))
    assert machine.en_clair() == "" and "# Matériel" not in socle(charger_agent(g.cfg.donnees, "majordome"), g.cfg.donnees)
