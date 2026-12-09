#!/usr/bin/env python3
"""Journal des événements de la mémoire d'un vault, rangé sur le poste (jamais dans le vault).

Un fichier par clone : ~/.shared-memory/journal/<slug du clone>.jsonl, une ligne JSON par
événement {"date", "type", "message"} (et "ok" pour SYNC). Écrit par les hooks, lu par la vue.
Tout est best-effort côté appelant : ne doit jamais bloquer une session.

CLI :
  journal.py ajouter <clone> <TYPE> <message> [--ok|--ko]   ajoute une entrée
  journal.py raccourcir <clone>                             garde les 500 dernières lignes
"""
import importlib.util
import json
import os
import sys
import tempfile
from datetime import datetime

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("sm_paths", os.path.join(_HERE, "sm_paths.py"))
sm_paths = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sm_paths)


def journal_path(clone):
    base = os.path.join(os.path.expanduser("~"), ".shared-memory", "journal")
    return os.path.join(base, sm_paths.slug(os.path.abspath(clone)) + ".jsonl")


def append(clone, type_, message, when=None, ok=None):
    entry = {"date": (when or datetime.now()).isoformat(timespec="seconds"),
             "type": type_, "message": message}
    if ok is not None:
        entry["ok"] = bool(ok)
    path = journal_path(clone)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _entries(clone):
    try:
        with open(journal_path(clone), encoding="utf-8") as f:
            lines = f.readlines()
    except (OSError, UnicodeDecodeError):
        return []
    out = []
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict):
            out.append(e)
    return out


def read(clone, limit=200):
    """Les entrées lisibles, du plus récent au plus ancien."""
    return list(reversed(_entries(clone)))[:limit]


def _lisible(ligne):
    try:
        return isinstance(json.loads(ligne), dict)
    except ValueError:
        return False


def trim(clone, keep=500):
    path = journal_path(clone)
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
    except (OSError, UnicodeDecodeError):
        return
    lisibles = [l for l in lines if _lisible(l)]          # une ligne abîmée ne compte pas
    if len(lisibles) == len(lines) and len(lines) <= keep:
        return
    lines = lisibles
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.writelines(lines[-keep:])
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def main(argv):
    try:
        if len(argv) >= 5 and argv[1] == "ajouter":
            flags = argv[5:]
            ok = True if "--ok" in flags else False if "--ko" in flags else None
            append(argv[2], argv[3], argv[4], ok=ok)
        elif len(argv) >= 3 and argv[1] == "raccourcir":
            trim(argv[2])
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except Exception as e:  # best-effort : jamais bloquant
        print("journal : %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
