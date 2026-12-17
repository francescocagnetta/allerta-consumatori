"""Client GitHub del repository dei dati, solo con la libreria standard.
Un commit solo, e solo se i file sono cambiati. Il token sta nell'intestazione: mai in un errore."""
import base64
import hashlib
import json
import urllib.error
import urllib.request

API = "https://api.github.com"
TIMEOUT = 30


class ErroreGitHub(Exception):
    pass


def sha_blob(dati: bytes) -> str:
    """Lo sha che git dà a un file (come `git hash-object`)."""
    return hashlib.sha1(b"blob %d\0" % len(dati) + dati).hexdigest()


class RepoDati:
    def __init__(self, token: str, repo: str, http=None):
        self._token, self._base = token, f"{API}/repos/{repo}"
        self._http = http or self._urllib

    def _urllib(self, metodo: str, url: str, corpo: dict | None = None) -> dict:
        req = urllib.request.Request(
            url, method=metodo, data=None if corpo is None else json.dumps(corpo).encode("utf-8"),
            headers={"Authorization": f"Bearer {self._token}", "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:        # non 2xx: HTTPError
            testo = r.read().decode("utf-8")
        return json.loads(testo) if testo else {}

    def _chiama(self, metodo: str, percorso: str, corpo: dict | None = None) -> dict:
        try:
            return self._http(metodo, f"{self._base}/{percorso}", corpo)
        except ErroreGitHub:
            raise
        except Exception as e:                # HTTP non 2xx, rete, timeout: mai token né URL nel messaggio
            codice = getattr(e, "code", None)
            chiudi = getattr(e, "close", None)
            if isinstance(e, urllib.error.HTTPError) and chiudi:
                chiudi()                      # HTTPError è anche una risposta aperta: niente ResourceWarning
            dettaglio = f"HTTP {codice}" if codice else type(e).__name__
            raise ErroreGitHub(f"GitHub {metodo} {percorso}: {dettaglio}".replace(self._token, "***")) from None

    def _campo(self, percorso: str, risposta, *chiavi):
        """Estrae un campo annidato; una forma inattesa diventa ErroreGitHub (mai il token)."""
        try:
            for k in chiavi:
                risposta = risposta[k]
            return risposta
        except (KeyError, TypeError, IndexError):
            raise ErroreGitHub(f"GitHub {percorso}: risposta inattesa") from None

    def aggiorna(self, file: dict[str, bytes], messaggio: str) -> bool:
        if any("/" in n for n in file):
            raise ValueError("sono supportati solo file nella radice del repository")
        sha = self._campo("git/ref/heads/main", self._chiama("GET", "git/ref/heads/main"), "object", "sha")
        p = f"git/commits/{sha}"
        albero = self._campo(p, self._chiama("GET", p), "tree", "sha")
        p = f"git/trees/{albero}"
        voci_radice = self._campo(p, self._chiama("GET", p), "tree")
        try:
            radice = {v["path"]: v["sha"] for v in voci_radice if v.get("type") == "blob"}
        except (KeyError, TypeError, AttributeError):
            raise ErroreGitHub(f"GitHub {p}: risposta inattesa") from None
        cambiati = {n: d for n, d in file.items() if radice.get(n) != sha_blob(d)}
        if not cambiati:
            return False
        voci = []
        for nome, dati in cambiati.items():
            blob = self._chiama("POST", "git/blobs", {"content": base64.b64encode(dati).decode("ascii"),
                                                      "encoding": "base64"})
            voci.append({"path": nome, "mode": "100644", "type": "blob",
                         "sha": self._campo("git/blobs", blob, "sha")})
        nuovo_albero = self._campo("git/trees", self._chiama(
            "POST", "git/trees", {"base_tree": albero, "tree": voci}), "sha")
        commit = self._campo("git/commits", self._chiama(
            "POST", "git/commits", {"message": messaggio, "tree": nuovo_albero, "parents": [sha]}), "sha")
        self._chiama("PATCH", "git/refs/heads/main", {"sha": commit, "force": False})
        return True
