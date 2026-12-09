#!/usr/bin/env python3
"""Vaults à proposer dans la vue pour le projet ouvert. Lecture seule, sans réseau.

CLI : vue_vaults.py <dossier>   imprime en JSON la liste des vaults du projet.
"""
import importlib.util
import json
import os
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("sm_paths", os.path.join(_HERE, "sm_paths.py"))
sm_paths = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sm_paths)


def _real(p):
    return os.path.realpath(p)


def _entrees(registry):
    try:
        with open(registry or sm_paths.registry_path(), encoding="utf-8") as f:
            reg = json.load(f)
    except (OSError, ValueError):
        return []
    projets = reg.get("projets") if isinstance(reg, dict) else None
    return [p for p in projets if isinstance(p, dict)] if isinstance(projets, list) else []


def _est_clone(c):
    return isinstance(c, str) and c != "" and os.path.isdir(os.path.join(c, ".git"))


def _origin(clone):
    try:
        r = subprocess.run(["git", "-C", clone, "remote", "get-url", "origin"],
                           capture_output=True, text=True, timeout=5, encoding="utf-8")
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def _clone_pour_url(url, entrees):
    """Même règle que sm_clone_for_vault (lib.sh)."""
    for p in entrees:
        if p.get("vault") == url and _est_clone(p.get("clone")):
            return p["clone"]
    base = os.path.basename(url[:-4] if url.endswith(".git") else url)
    if base:
        defaut = os.path.join(os.path.expanduser("~"), ".shared-memory", "vaults", base)
        if _est_clone(defaut) and _origin(defaut) == url:
            return defaut
    return None


def _depots(clone, entrees):
    r = _real(clone)
    return sorted({p["project_dir"] for p in entrees
                   if isinstance(p.get("project_dir"), str) and p["project_dir"]
                   and isinstance(p.get("clone"), str) and p["clone"] and _real(p["clone"]) == r})


def _vault(nom, url, clone, entrees):
    return {"nom": nom or os.path.basename(clone.rstrip("/")), "url": url, "clone": clone,
            "depots": _depots(clone, entrees)}


def _declares(racine_projet):
    """[(nom, url)] de la déclaration, vault par défaut en tête. [] si absente ou inutilisable."""
    found = sm_paths._find_decl(racine_projet)
    if not found:
        return []
    try:
        with open(found[0], encoding="utf-8") as f:
            decl = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(decl, dict):
        return []
    if isinstance(decl.get("vault"), str) and decl["vault"]:
        return [(None, decl["vault"])]
    liste = decl.get("vaults")
    if not isinstance(liste, list):
        return []
    vaults = [v for v in liste if isinstance(v, dict) and isinstance(v.get("url"), str) and v["url"]]
    defaut = [v for v in vaults if v.get("defaut") is True][:1]
    ordre = defaut + [v for v in vaults if not (defaut and v is defaut[0])]
    return [(v.get("nom") if isinstance(v.get("nom"), str) and v["nom"] else None, v["url"])
            for v in ordre]


def vaults_du_projet(project_dir, registry=None):
    try:
        return _vaults_du_projet(project_dir, registry)
    except Exception:
        return []


def _vaults_du_projet(project_dir, registry):
    entrees = _entrees(registry)
    resultat, vus = [], set()

    def ajouter(nom, url, clone):
        if clone and _real(clone) not in vus:
            vus.add(_real(clone))
            resultat.append(_vault(nom, url, clone, entrees))

    if project_dir is None:
        for p in entrees:
            if _est_clone(p.get("clone")):
                ajouter(None, p.get("vault") or "", p["clone"])
        return resultat

    racine = sm_paths.memory_root(project_dir)
    for nom, url in _declares(racine):
        ajouter(nom, url, _clone_pour_url(url, entrees))
    if resultat:
        return resultat
    clone = sm_paths.vault_clone_for_dir(racine, registry=registry or sm_paths.registry_path())
    if _est_clone(clone):
        url = next((p.get("vault") or "" for p in entrees if p.get("clone") == clone), "")
        ajouter(None, url, clone)
    return resultat


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: vue_vaults.py <dossier>")
    print(json.dumps(vaults_du_projet(sys.argv[1]), ensure_ascii=False, indent=2))
