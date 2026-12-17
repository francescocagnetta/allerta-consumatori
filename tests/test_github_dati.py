import base64
import urllib.error

import pytest

from allerta.github_dati import ErroreGitHub, RepoDati, sha_blob

TOKEN = "ghp_segretissimo"
BASE = "https://api.github.com/repos/o/r"


class HttpFinto:
    def __init__(self, in_radice: dict[str, bytes], errore: Exception | None = None):
        self.chiamate, self.errore = [], errore
        self.radice = [{"path": n, "type": "blob", "sha": sha_blob(d)} for n, d in in_radice.items()]

    def __call__(self, metodo, url, corpo=None):
        self.chiamate.append((metodo, url.removeprefix(BASE + "/"), corpo))
        if self.errore:
            raise self.errore
        p = url.removeprefix(BASE + "/")
        if metodo == "GET" and p == "git/ref/heads/main":
            return {"object": {"sha": "c0"}}
        if metodo == "GET" and p == "git/commits/c0":
            return {"tree": {"sha": "t0"}}
        if metodo == "GET" and p == "git/trees/t0":
            return {"tree": self.radice}
        if p == "git/blobs":
            return {"sha": "b1"}
        if p == "git/trees":
            return {"sha": "t1"}
        if p == "git/commits":
            return {"sha": "c1"}
        if metodo == "PATCH" and p == "git/refs/heads/main":
            return {}
        raise AssertionError((metodo, p))


def test_nessun_cambiamento_nessuna_scrittura():
    http = HttpFinto({"a.json": b"uno", "b.csv": b"due"})
    assert RepoDati(TOKEN, "o/r", http).aggiorna({"a.json": b"uno", "b.csv": b"due"}, "m") is False
    assert {c[0] for c in http.chiamate} == {"GET"}


def test_un_file_cambiato_un_commit():
    http = HttpFinto({"a.json": b"uno", "b.csv": b"due", "LEGGIMI.md": b"x"})
    assert RepoDati(TOKEN, "o/r", http).aggiorna({"a.json": b"uno", "b.csv": b"nuovo"}, "msg") is True
    scritture = [c for c in http.chiamate if c[0] != "GET"]
    assert [(m, p) for m, p, _ in scritture] == [
        ("POST", "git/blobs"), ("POST", "git/trees"), ("POST", "git/commits"), ("PATCH", "git/refs/heads/main")]
    assert scritture[0][2]["content"] == base64.b64encode(b"nuovo").decode()
    assert scritture[0][2]["encoding"] == "base64"
    assert scritture[1][2]["base_tree"] == "t0"
    assert [e["path"] for e in scritture[1][2]["tree"]] == ["b.csv"]
    assert scritture[2][2] == {"message": "msg", "tree": "t1", "parents": ["c0"]}
    assert scritture[3][2] == {"sha": "c1", "force": False}


def test_file_nuovo_conta_come_cambiato():
    http = HttpFinto({})
    assert RepoDati(TOKEN, "o/r", http).aggiorna({"a.json": b"uno"}, "m") is True


def test_errore_http_senza_token_nel_messaggio():
    err = urllib.error.HTTPError(f"{BASE}/git/ref/heads/main?t={TOKEN}", 401, f"Bearer {TOKEN}", {}, None)
    with pytest.raises(ErroreGitHub) as e:
        RepoDati(TOKEN, "o/r", HttpFinto({}, err)).aggiorna({"a": b"x"}, "m")
    assert TOKEN not in str(e.value)
    assert "401" in str(e.value) and "git/ref/heads/main" in str(e.value)


def test_errore_di_rete_senza_token_nel_messaggio():
    err = urllib.error.URLError(f"boom {TOKEN}")
    with pytest.raises(ErroreGitHub) as e:
        RepoDati(TOKEN, "o/r", HttpFinto({}, err)).aggiorna({"a": b"x"}, "m")
    assert TOKEN not in str(e.value)


def test_sha_blob_come_git():
    assert sha_blob(b"ciao\n") == "887ae9333d92a1d72400c210546e28baa1050e44"


@pytest.mark.parametrize("passo", ["ref", "blob", "commit"])
def test_risposta_inattesa_diventa_errore_github(passo):
    http = HttpFinto({})
    originale = http.__call__

    def rotto(metodo, url, corpo=None):
        p = url.removeprefix(BASE + "/")
        if (passo == "ref" and p == "git/ref/heads/main") or (passo == "blob" and p == "git/blobs") \
                or (passo == "commit" and p == "git/commits"):
            return {}
        return originale(metodo, url, corpo)
    with pytest.raises(ErroreGitHub) as e:
        RepoDati(TOKEN, "o/r", rotto).aggiorna({"a.json": b"uno"}, "m")
    assert "risposta inattesa" in str(e.value) and TOKEN not in str(e.value)


def test_nome_con_cartella_valueerror_senza_rete():
    http = HttpFinto({})
    with pytest.raises(ValueError):
        RepoDati(TOKEN, "o/r", http).aggiorna({"dati/a.json": b"x"}, "m")
    assert http.chiamate == []
