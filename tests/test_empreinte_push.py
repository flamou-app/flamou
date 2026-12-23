"""Empreinte (clés d'accès WebAuthn) et notifications push, avec un faux téléphone fidèle aux normes."""

import hashlib
import json
import os

import cbor2
import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi.testclient import TestClient

from guilde.web.acces import Acces
from guilde.web.push import Push, b64u, chiffrer, de_b64u, point
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}
RP, ORIGINE = "testserver", "http://testserver"


class FauxTelephone:
    """Authentificateur de plateforme : une clé ES256, l'empreinte toujours « vérifiée »."""

    def __init__(self):
        self.cle = ec.generate_private_key(ec.SECP256R1())
        self.ident = os.urandom(16)
        self.compteur = 0

    def _client(self, type_: str, defi: str) -> bytes:
        return json.dumps({"type": type_, "challenge": defi, "origin": ORIGINE, "crossOrigin": False}).encode()

    def creer(self, options: dict) -> dict:
        n = self.cle.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")})
        auth = (hashlib.sha256(options["rp"]["id"].encode()).digest() + bytes([0x45]) + (0).to_bytes(4, "big")
                + bytes(16) + len(self.ident).to_bytes(2, "big") + self.ident + cose)
        client = self._client("webauthn.create", options["challenge"])
        return {"id": b64u(self.ident), "rawId": b64u(self.ident), "type": "public-key", "clientExtensionResults": {},
                "response": {"clientDataJSON": b64u(client),
                             "attestationObject": b64u(cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth}))}}

    def signer(self, options: dict, defi: str | None = None) -> dict:
        self.compteur += 1
        auth = hashlib.sha256(options["rpId"].encode()).digest() + bytes([0x05]) + self.compteur.to_bytes(4, "big")
        client = self._client("webauthn.get", defi or options["challenge"])
        sig = self.cle.sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": b64u(self.ident), "rawId": b64u(self.ident), "type": "public-key", "clientExtensionResults": {},
                "response": {"clientDataJSON": b64u(client), "authenticatorData": b64u(auth),
                             "signature": b64u(sig), "userHandle": None}}


@pytest.fixture
def client(g):
    with TestClient(creer_app(g, None, {RP})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("téléphone")}, headers=H)
        yield c


def test_empreinte_enregistrer_verrouiller_deverrouiller(client):
    tel = FauxTelephone()
    o = client.post("/api/cle/options-creation", headers=H).json()
    assert o["authenticatorSelection"]["userVerification"] == "required" and o["rp"]["id"] == RP
    assert client.post("/api/cle/creer", json=tel.creer(o), headers=H).status_code == 200
    moi = client.get("/api/moi").json()
    assert moi["cle"] is True and moi["verrouille"] is False            # déverrouillé juste après l'enregistrement
    client.post("/api/cle/verrouiller", headers=H)
    assert client.get("/api/etat").status_code == 423                    # verrouillé : plus rien…
    assert client.get("/api/fils").status_code == 423
    assert client.post("/api/stop", headers=H).status_code == 200      # …sauf l'arrêt d'urgence
    client.post("/api/reprendre", headers=H)
    o = client.post("/api/cle/options-connexion", headers=H).json()
    assert client.post("/api/cle/verifier", json=tel.signer(o), headers=H).status_code == 200
    assert client.get("/api/etat").status_code == 200


def test_empreinte_refuse_faux_defi_signature_et_rejeu(client):
    tel = FauxTelephone()
    client.post("/api/cle/creer", json=tel.creer(client.post("/api/cle/options-creation", headers=H).json()), headers=H)
    client.post("/api/cle/verrouiller", headers=H)
    o = client.post("/api/cle/options-connexion", headers=H).json()
    assert client.post("/api/cle/verifier", json=tel.signer(o, defi=b64u(os.urandom(32))), headers=H).status_code == 400
    o = client.post("/api/cle/options-connexion", headers=H).json()
    faux = tel.signer(o)
    faux["response"]["signature"] = b64u(FauxTelephone().cle.sign(b"autre", ec.ECDSA(hashes.SHA256())))
    assert client.post("/api/cle/verifier", json=faux, headers=H).status_code == 400
    o = client.post("/api/cle/options-connexion", headers=H).json()
    bon = tel.signer(o)
    assert client.post("/api/cle/verifier", json=bon, headers=H).status_code == 200
    client.post("/api/cle/verrouiller", headers=H)
    assert client.post("/api/cle/verifier", json=bon, headers=H).status_code == 400    # défi à usage unique
    assert client.get("/api/etat").status_code == 423


def test_autre_cle_que_celle_de_l_appareil_refusee(client):
    client.post("/api/cle/creer", json=FauxTelephone().creer(client.post("/api/cle/options-creation", headers=H).json()), headers=H)
    client.post("/api/cle/verrouiller", headers=H)
    o = client.post("/api/cle/options-connexion", headers=H).json()
    assert client.post("/api/cle/verifier", json=FauxTelephone().signer(o), headers=H).status_code == 400


def test_sans_empreinte_pas_de_verrou(client):
    assert client.get("/api/moi").json()["verrouille"] is False
    assert client.post("/api/cle/options-connexion", headers=H).status_code == 400


# --- notifications push -------------------------------------------------------------------

def dechiffrer(corps: bytes, ua_prive, auth: bytes) -> bytes:
    """Ce que fait le navigateur à réception (RFC 8291), pour vérifier le chiffrement de Guilde."""
    sel, idlen = corps[:16], corps[20]
    as_public, chiffre = corps[21:21 + idlen], corps[21 + idlen:]
    partage = ua_prive.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    hk = lambda s, i, info, n: HKDF(algorithm=hashes.SHA256(), length=n, salt=s, info=info).derive(i)  # noqa: E731
    ikm = hk(auth, partage, b"WebPush: info\x00" + point(ua_prive.public_key()) + as_public, 32)
    clair = AESGCM(hk(sel, ikm, b"Content-Encoding: aes128gcm\x00", 16)).decrypt(
        hk(sel, ikm, b"Content-Encoding: nonce\x00", 12), chiffre, None)
    assert clair.endswith(b"\x02")
    return clair[:-1]


def test_chiffrement_push_lisible_par_le_seul_telephone():
    ua = ec.generate_private_key(ec.SECP256R1())
    auth = os.urandom(16)
    corps = chiffrer(b'{"corps": "Chef t\'a \xc3\xa9crit."}', b64u(point(ua.public_key())), b64u(auth))
    assert int.from_bytes(corps[16:20], "big") == 4096
    assert dechiffrer(corps, ua, auth) == b'{"corps": "Chef t\'a \xc3\xa9crit."}'
    with pytest.raises(Exception):
        dechiffrer(corps, ec.generate_private_key(ec.SECP256R1()), auth)      # un autre ne peut pas lire


def test_jeton_vapid_signe_et_envoi(g, monkeypatch):
    p = Push(g.base, "https://pc.exemple.ts.net:8600")
    jeton = p.jeton_vapid("https://fcm.googleapis.com/fcm/send/abc")
    entete, corps, sig = jeton.split(".")
    claims = json.loads(de_b64u(corps))
    assert claims["aud"] == "https://fcm.googleapis.com" and claims["sub"] == "https://pc.exemple.ts.net:8600"
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    brut = de_b64u(sig)
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), de_b64u(p.cle_publique()))
    pub.verify(encode_dss_signature(int.from_bytes(brut[:32], "big"), int.from_bytes(brut[32:], "big")),
               f"{entete}.{corps}".encode(), ec.ECDSA(hashes.SHA256()))
    assert Push(g.base, "x").cle_publique() == p.cle_publique()              # la clé VAPID est gardée

    ua, auth = ec.generate_private_key(ec.SECP256R1()), os.urandom(16)
    p.abonner(1, {"endpoint": "https://push.example/ok", "keys": {"p256dh": b64u(point(ua.public_key())), "auth": b64u(auth)}})
    p.abonner(1, {"endpoint": "https://push.example/perime", "keys": {"p256dh": b64u(point(ua.public_key())), "auth": b64u(auth)}})
    recus = []

    def faux_post(url, content, timeout, headers):
        recus.append((url, json.loads(dechiffrer(content, ua, auth)), headers))
        return httpx.Response(410 if url.endswith("perime") else 201)
    monkeypatch.setattr(httpx, "post", faux_post)
    assert p.envoyer([1], "Guilde", "Chef t'a écrit.", "/#/fil/salon:atelier") == 1
    assert recus[0][1] == {"titre": "Guilde", "corps": "Chef t'a écrit.", "url": "/#/fil/salon:atelier"}
    assert recus[0][2]["Content-Encoding"] == "aes128gcm" and recus[0][2]["Authorization"].startswith("vapid t=")
    assert [r["endpoint"] for r in g.base.tous("SELECT endpoint FROM abonnements_push")] == ["https://push.example/ok"]
    with pytest.raises(ValueError):
        p.abonner(1, {"endpoint": "http://pas-https", "keys": {"p256dh": "x", "auth": "y"}})


def test_abonnement_push_par_l_api(client):
    ua = ec.generate_private_key(ec.SECP256R1())
    abo = {"endpoint": "https://push.example/1", "keys": {"p256dh": b64u(point(ua.public_key())), "auth": b64u(os.urandom(16))}}
    assert client.get("/api/moi").json()["push"] is False
    client.post("/api/push", json=abo, headers=H)
    moi = client.get("/api/moi").json()
    assert moi["push"] is True and len(de_b64u(moi["vapid"])) == 65
    client.delete("/api/push", headers=H)
    assert client.get("/api/moi").json()["push"] is False
