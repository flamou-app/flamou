"""Petits modèles à côté du principal : ils se partagent la mémoire du PC sans jamais la dépasser."""
import pytest

from guilde.service_local import MARGE_MEMOIRE, Partage, ServiceLocal

GO = 1 << 30


class Processus:
    def __init__(self):
        self.fini = None

    def poll(self):
        return self.fini

    def wait(self, _delai):
        return 0


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Un PC avec 6 Go libres ; chaque service lancé prend ce qu'il annonce."""
    monkeypatch.setattr(ServiceLocal, "_repond", lambda self: True)
    monkeypatch.setattr(ServiceLocal, "_veiller", lambda self, fin: None)
    services = []
    partage = Partage(lambda: 6 * GO - sum(s.memoire() for s in services if s.en_marche()))

    def service(nom, go):
        s = ServiceLocal(nom, lambda port: ["x"], lambda: tmp_path, lambda: tmp_path / f"{nom}.log", lambda: 600,
                         demarrer=lambda *a: Processus(), arreter=lambda p: setattr(p, "fini", 0),
                         memoire=lambda: go * GO, partage=partage)
        services.append(s)
        return s
    return service


def test_le_plus_ancien_inactif_cede_sa_place(pc):
    a, b, c = pc("lecture d'images", 2), pc("tri", 2), pc("traduction", 3)
    a.assurer()
    b.assurer()
    a._dernier, b._dernier = 1.0, 2.0
    c.assurer()
    assert c.en_marche() and b.en_marche() and not a.en_marche()              # un seul départ suffit : 2 + 3 + 1 Go de marge
    a.assurer()
    assert a.en_marche() and c.en_marche() and not b.en_marche()


def test_un_service_au_travail_n_est_jamais_arrete(pc):
    a, b = pc("lecture d'images", 4), pc("tri", 3)
    with a.utiliser():
        with pytest.raises(ValueError, match="pas assez de mémoire"):
            b.assurer()
        assert a.en_marche() and not b.en_marche()
    b.assurer()
    assert b.en_marche() and not a.en_marche()
    assert MARGE_MEMOIRE == GO
