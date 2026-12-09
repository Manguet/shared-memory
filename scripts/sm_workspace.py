#!/usr/bin/env python3
"""Racine du projet et inventaire des dépôts d'un espace de travail. Lecture seule, sans réseau.

La mémoire de Claude Code est rangée par dépôt git. Pour proposer un découpage en vaults, il faut
trouver la racine de l'espace (le dépôt englobant le plus haut, comme mc3-local) depuis n'importe
quel dépôt, puis lister les dépôts qu'elle contient.

CLI :
  sm_workspace.py racine <dossier>     imprime la racine du projet
  sm_workspace.py candidats <dossier>  imprime en JSON les racines possibles et leur nombre de dépôts
"""
import importlib.util
import json
import os
import re
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("sm_paths", os.path.join(_HERE, "sm_paths.py"))
sm_paths = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sm_paths)

SKIP = {"vendor", "node_modules", "var", "cache", ".idea", ".git"}
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://([^/]*)(/.*)?$")
_SCP = re.compile(r"^(?:[^@/:]+@)?([^:/]+):(.+)$")


def _git(directory, *args):
    try:
        r = subprocess.run(["git", "-C", directory, *args], capture_output=True, text=True, timeout=5, encoding="utf-8")
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def remote_info(repo):
    """(hôte, chemin_de_groupe) du remote origin, identifiants retirés. None sans origin."""
    url = _git(repo, "remote", "get-url", "origin")
    if not url:
        return None
    m = _SCHEME.match(url)
    if m:
        host = m.group(1).rsplit("@", 1)[-1].split(":")[0]      # retire « user:jeton@ » et le port
        path = m.group(2) or ""
    else:
        m = _SCP.match(url)
        if not m:
            return None
        host, path = m.group(1), m.group(2)
    path = path.strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    return host, os.path.dirname(path)


def repo_root(directory):
    return sm_paths.memory_root(directory)


def _is_repo(d):
    return os.path.exists(os.path.join(d, ".git"))


def _ancestors_under_home(path):
    home = os.path.realpath(os.path.expanduser("~"))
    out, a = [], os.path.dirname(path)
    while a.startswith(home + os.sep):
        out.append(a)
        a = os.path.dirname(a)
    return out


def enclosing_root(directory):
    """Dépôt englobant le plus haut sur le même hôte, jamais au-dessus de HOME, sinon le dépôt."""
    top = os.path.realpath(repo_root(directory))
    me = remote_info(top)
    best = top
    for a in _ancestors_under_home(top):
        if not _is_repo(a):
            continue
        other = remote_info(a)
        # Un dépôt sans remote fait partie de l'espace qui l'englobe, quel qu'en soit l'hôte.
        if me is None or (other is not None and other[0] == me[0]):
            best = a
    return best


def _is_worktree(d):
    """Worktree lié : son .git est un fichier qui pointe vers <dépôt>/.git/worktrees/<nom>.
    (Un sous-module pointe vers .git/modules/ : c'est un vrai dépôt, il compte.)"""
    try:
        with open(os.path.join(d, ".git"), encoding="utf-8") as f:
            ligne = f.readline()
    except (OSError, UnicodeDecodeError):
        return False
    return ligne.startswith("gitdir:") and "/worktrees/" in ligne.replace(os.sep, "/")


def iter_repos(root, max_depth=12, max_repos=2000, skip_dir=None):
    """Dépôts sous root (root inclus s'il en est un), sans suivre les liens symboliques.
    Les worktrees liés ne comptent pas. Les dossiers de SKIP sont sautés, sauf s'ils sont eux-mêmes
    des dépôts. skip_dir : sous-dossier déjà parcouru, à ne pas reparcourir."""
    root = os.path.realpath(root)
    base = root.count(os.sep)
    out = []
    for dp, dns, fns in os.walk(root, followlinks=False):
        if ".git" in fns and _is_worktree(dp):
            dns[:] = []
            continue
        if ".git" in dns or ".git" in fns:
            out.append(dp)
            if len(out) >= max_repos:
                break
        if dp.count(os.sep) - base >= max_depth:
            dns[:] = []
        else:
            dns[:] = [d for d in dns
                      if d != ".git"
                      and (d not in SKIP or os.path.exists(os.path.join(dp, d, ".git")))
                      and not os.path.islink(os.path.join(dp, d))
                      and os.path.join(dp, d) != skip_dir]
    return out


def candidate_roots(directory, max_repos=2000):
    """Ancêtres possibles comme racine, du plus proche au plus lointain, avec leur nombre de dépôts.
    Chaque dossier n'est parcouru qu'une fois : un ancêtre ajoute seulement ce qui est hors du
    précédent."""
    top = os.path.realpath(repo_root(directory))
    out, total, prev = [], 0, None
    for a in _ancestors_under_home(top):
        total += len(iter_repos(a, max_repos=max_repos + 1 - total, skip_dir=prev))
        if total > max_repos:
            break
        out.append({"racine": a, "depots": total})
        prev = a
    return out


def main(argv):
    if len(argv) != 3 or argv[1] not in ("racine", "candidats"):
        sys.stderr.write(__doc__)
        return 2
    if argv[1] == "racine":
        print(enclosing_root(argv[2]))
    else:
        print(json.dumps(candidate_roots(argv[2]), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
