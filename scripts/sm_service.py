#!/usr/bin/env python3
"""Service de recherche de la mémoire, un seul par poste, partagé par toutes les sessions.

Il garde le modèle d'embeddings chargé (1,8 s et ~700 Mo à froid) et répond au serveur MCP de
chaque session (outil search_memory) et au hook de message, pour tous les projets du poste.

- Écoute 127.0.0.1 seulement, sur un port libre. Linux, macOS et Windows (pas de socket Unix).
- Chaque requête porte un jeton aléatoire, rangé avec le port dans
  ~/.shared-memory/run/service.json (lisible par l'utilisateur seul) : un autre compte du poste
  ne peut pas interroger la mémoire.
- Lancé à la demande, en fond. S'arrête seul après 30 minutes sans requête (libère la mémoire).
- Un service d'une autre version du plugin est arrêté puis remplacé.

Protocole : une ligne JSON {jeton, action: chercher|ping|arreter, projet, query, k} ->
une ligne JSON. Côté client, une absence de réponse vaut None (jamais d'exception).
"""
import hmac
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
INACTIVITE = 30 * 60
ESPACEMENT_LANCEMENTS = 15          # secondes entre deux lancements tentés
_LIGNE_MAX = 64 * 1024


# --- emplacements -------------------------------------------------------------------------

def dossier_run():
    return os.path.join(os.path.expanduser("~"), ".shared-memory", "run")


def chemin_etat():
    return os.path.join(dossier_run(), "service.json")


def _chemin_lancement():
    return os.path.join(dossier_run(), "service.lancement")


def lire_etat():
    try:
        with open(chemin_etat(), encoding="utf-8") as f:
            etat = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(etat, dict) or not isinstance(etat.get("port"), int) \
            or not isinstance(etat.get("jeton"), str):
        return None
    return etat


def _ecrire_etat(etat):
    os.makedirs(dossier_run(), mode=0o700, exist_ok=True)
    tmp = chemin_etat() + ".%d.tmp" % os.getpid()
    ancien = os.umask(0o177) if hasattr(os, "umask") else None
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(etat, f)
    finally:
        if ancien is not None:
            os.umask(ancien)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, chemin_etat())


# --- client -------------------------------------------------------------------------------

def actif():
    """SHARED_MEMORY_SERVICE=0 désactive le service sur ce poste (pas de modèle en mémoire) :
    le hook de message se tait et search_memory se replie sur les mots-clés."""
    return os.environ.get("SHARED_MEMORY_SERVICE", "1").strip() != "0"


def _lire_ligne(sock):
    data = b""
    while b"\n" not in data and len(data) < _LIGNE_MAX:
        bloc = sock.recv(4096)
        if not bloc:
            break
        data += bloc
    return data.split(b"\n", 1)[0]


def _requete(message, timeout, etat=None):
    etat = etat or lire_etat()
    if not etat:
        return None
    try:
        with socket.create_connection(("127.0.0.1", etat["port"]), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall(json.dumps(dict(message, jeton=etat["jeton"]),
                                 ensure_ascii=False).encode("utf-8") + b"\n")
            rep = json.loads(_lire_ligne(s).decode("utf-8"))
    except (OSError, ValueError):
        return None
    return rep if isinstance(rep, dict) and "erreur" not in rep else None


def ping(timeout=0.5):
    rep = _requete({"action": "ping"}, timeout)
    return bool(rep and rep.get("ok"))


def version_en_service(timeout=0.5):
    rep = _requete({"action": "ping"}, timeout)
    return rep.get("version") if rep and rep.get("ok") else None


def interroger(projet, query, k=3, timeout=1.0):
    """Résultats de recherche pour le projet, ou None si le service ne répond pas."""
    if not actif():
        return None
    rep = _requete({"action": "chercher", "projet": projet, "query": query, "k": k}, timeout)
    return rep if rep and "results" in rep else None


def demander_arret(timeout=0.5):
    rep = _requete({"action": "arreter"}, timeout)
    return bool(rep and rep.get("ok"))


def lancer_processus():
    """Lance le service en fond, détaché de la session (Linux, macOS, Windows)."""
    options = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
               "stderr": subprocess.DEVNULL, "close_fds": True}
    if os.name == "nt":
        options["creationflags"] = (getattr(subprocess, "DETACHED_PROCESS", 0x8)
                                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
                                    | getattr(subprocess, "CREATE_NO_WINDOW", 0x8000000))
    else:
        options["start_new_session"] = True
    subprocess.Popen([sys.executable, os.path.abspath(__file__)], **options)


def assurer_service(version, lancer=None):
    """True si un service de cette version répond. Sinon en lance un (au plus un toutes les
    ESPACEMENT_LANCEMENTS secondes), après avoir arrêté celui d'une autre version, et renvoie
    False : le service sera prêt pour la requête suivante."""
    if not actif():
        return False
    en_service = version_en_service()
    if en_service == version:
        return True
    if en_service is not None:
        demander_arret()
    try:
        derniere = os.path.getmtime(_chemin_lancement())
    except OSError:
        derniere = 0
    if time.time() - derniere < ESPACEMENT_LANCEMENTS:
        return False
    try:
        os.makedirs(dossier_run(), mode=0o700, exist_ok=True)
        with open(_chemin_lancement(), "w", encoding="utf-8", newline="\n") as f:
            f.write(str(time.time()))
        (lancer or lancer_processus)()
    except OSError:
        pass
    return False


# --- service ------------------------------------------------------------------------------

class Service:
    def __init__(self, chercher, version, inactivite=INACTIVITE):
        self._chercher = chercher
        self._version = version
        self._inactivite = inactivite
        self._jeton = secrets.token_hex(24)
        self._srv = None
        self._arret = threading.Event()
        self._fini = threading.Event()      # arrêt terminé, fichier d'état retiré
        self._derniere = time.time()
        self._verrou = threading.Lock()

    def adresse(self):
        return self._srv.getsockname() if self._srv else None

    def demarrer(self):
        """Ouvre le service. False si un autre service répond déjà sur ce poste."""
        if ping():
            return False
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(16)
        self._srv = srv
        _ecrire_etat({"port": srv.getsockname()[1], "jeton": self._jeton, "pid": os.getpid(),
                      "version": self._version})
        threading.Thread(target=self._boucle, daemon=True).start()
        threading.Thread(target=self._veille, daemon=True).start()
        return True

    def attendre(self):
        self._fini.wait()

    def arreter(self):
        if self._arret.is_set():
            return
        self._arret.set()
        if self._srv:
            try:
                self._srv.close()
            except OSError:
                pass
        try:
            etat = lire_etat()
            if etat and etat.get("jeton") == self._jeton:
                try:
                    os.remove(chemin_etat())
                except OSError:
                    pass
        finally:
            self._fini.set()

    def _veille(self):
        while not self._arret.wait(min(5.0, max(0.1, self._inactivite / 5))):
            if time.time() - self._derniere > self._inactivite:
                self.arreter()

    def _boucle(self):
        while not self._arret.is_set():
            try:
                conn, _ = self._srv.accept()
            except OSError:
                break
            threading.Thread(target=self._servir, args=(conn,), daemon=True).start()

    def _repondre(self, conn, message):
        try:
            conn.sendall(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
        except OSError:
            pass

    def _servir(self, conn):
        try:
            conn.settimeout(30)
            try:
                req = json.loads(_lire_ligne(conn).decode("utf-8"))
            except ValueError:
                req = None
            if not isinstance(req, dict) or not hmac.compare_digest(
                    str(req.get("jeton", "")), self._jeton):
                self._repondre(conn, {"erreur": "refusé"})
                return
            self._derniere = time.time()
            action = req.get("action")
            if action == "ping":
                self._repondre(conn, {"ok": True, "version": self._version})
            elif action == "arreter":
                self._repondre(conn, {"ok": True})
                threading.Thread(target=self.arreter, daemon=True).start()
            elif action == "chercher":
                try:
                    k = max(1, min(20, int(req.get("k", 3))))
                    with self._verrou:
                        out = self._chercher(str(req.get("projet", "")),
                                             str(req.get("query", "")), k)
                    self._repondre(conn, out)
                except Exception:
                    self._repondre(conn, {"erreur": "recherche impossible"})
            else:
                self._repondre(conn, {"erreur": "action inconnue"})
        finally:
            conn.close()


# --- recherche réelle (processus du service) ----------------------------------------------

def _load(name, filename):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def version_plugin():
    try:
        with open(os.path.join(_HERE, "..", ".claude-plugin", "plugin.json"),
                  encoding="utf-8") as f:
            return str(json.load(f).get("version", ""))
    except (OSError, ValueError):
        return ""


def chercheur():
    """Recherche hybride pour un dossier de projet, modèle chargé une seule fois."""
    bv = _load("build_viewer", "build-viewer.py")
    embed = _load("embed", "embed.py")
    paths = _load("sm_paths", "sm_paths.py")
    modele = {}

    def embed_fn():
        if "fn" not in modele:
            modele["fn"] = embed.load_fastembed_embed_fn()
        return modele["fn"]

    def chercher(projet, query, k):
        vault = paths.vault_clone_for_dir(projet) if projet else None
        if not vault or not os.path.isdir(vault):
            return {"results": [], "vector_inactive": False, "vault": "",
                    "error": "vault introuvable pour ce projet, lance /memory-setup."}
        facts, _ = bv.collect_facts(vault, include_body=True)
        fn = embed_fn()
        store = {}
        if fn is not None:
            try:
                chemin = paths.store_path_for_slug(paths.slug(os.path.abspath(vault)))
                store = embed.refresh_store(facts, embed.load_store(chemin), fn)
                embed.save_store(chemin, store)
            except Exception:
                fn, store = None, {}
        out = embed.search(query, facts, store, fn, k)
        out["vault"] = vault
        return out

    return chercher, embed_fn


def main():
    chercher, embed_fn = chercheur()
    service = Service(chercher, version=version_plugin())
    if not service.demarrer():
        return 0
    threading.Thread(target=embed_fn, daemon=True).start()   # modèle prêt au plus tôt
    service.attendre()
    return 0


if __name__ == "__main__":
    sys.exit(main())
