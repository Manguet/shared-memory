#!/usr/bin/env python3
"""Canal local entre le serveur MCP de la session (modèle d'embeddings déjà chargé) et le hook
de message, qui y pose la question de l'utilisateur sans recharger le modèle (2,7 s à froid).

Socket Unix privé : ~/.shared-memory/run/<empreinte du slug>/<pid>.sock, dossier 0700, socket
0600. Protocole : une ligne JSON {"query", "k"} -> une ligne JSON {results, vector_inactive, vault}.
Stdlib pur. Ne lève jamais côté client : une absence de réponse vaut None.
"""
import hashlib
import json
import os
import socket
import threading

_LIGNE_MAX = 64 * 1024


def dossier(slug):
    """Dossier des sockets d'un projet. Empreinte courte : un chemin de socket Unix est limité
    à ~107 caractères."""
    empreinte = hashlib.sha1(slug.encode("utf-8")).hexdigest()[:16]
    return os.path.join(os.path.expanduser("~"), ".shared-memory", "run", empreinte)


def _lire_ligne(conn):
    data = b""
    while b"\n" not in data and len(data) < _LIGNE_MAX:
        bloc = conn.recv(4096)
        if not bloc:
            break
        data += bloc
    return data.split(b"\n", 1)[0]


def _servir(conn, runner, vault):
    try:
        conn.settimeout(5)
        req = json.loads(_lire_ligne(conn).decode("utf-8"))
        out = runner(str(req.get("query", "")), max(1, int(req.get("k", 3))))
        out = dict(out, vault=vault)
        conn.sendall(json.dumps(out, ensure_ascii=False).encode("utf-8") + b"\n")
    except Exception:
        try:
            conn.sendall(b'{"erreur": true}\n')
        except OSError:
            pass
    finally:
        conn.close()


def demarrer(slug, runner, vault):
    """Ouvre le socket du projet et le sert dans un fil de fond. Renvoie stop() (idempotent)."""
    d = dossier(slug)
    os.makedirs(d, mode=0o700, exist_ok=True)
    os.chmod(d, 0o700)
    chemin = os.path.join(d, "%d.sock" % os.getpid())
    try:
        os.unlink(chemin)
    except FileNotFoundError:
        pass
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    ancien = os.umask(0o177)
    try:
        srv.bind(chemin)
    finally:
        os.umask(ancien)
    os.chmod(chemin, 0o600)
    srv.listen(8)
    arret = threading.Event()

    def boucle():
        while not arret.is_set():
            try:
                conn, _ = srv.accept()
            except OSError:
                break
            threading.Thread(target=_servir, args=(conn, runner, vault), daemon=True).start()

    threading.Thread(target=boucle, daemon=True).start()

    def stop():
        if arret.is_set():
            return
        arret.set()
        try:
            srv.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        srv.close()
        try:
            os.unlink(chemin)
        except FileNotFoundError:
            pass

    return stop


def interroger(slug, query, k=3, timeout=1.0):
    """Pose la question au serveur de la session le plus récent qui répond. None sinon."""
    d = dossier(slug)
    try:
        socks = [os.path.join(d, f) for f in os.listdir(d) if f.endswith(".sock")]
    except OSError:
        return None
    socks.sort(key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0, reverse=True)
    requete = json.dumps({"query": query, "k": k}, ensure_ascii=False).encode("utf-8") + b"\n"
    for chemin in socks:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            s.connect(chemin)
            s.sendall(requete)
            rep = json.loads(_lire_ligne(s).decode("utf-8"))
        except (OSError, ValueError):
            continue
        finally:
            s.close()
        if isinstance(rep, dict) and "results" in rep:
            return rep
        return None
    return None
