#!/usr/bin/env python3
"""Chemins & résolution vault : miroir Python de lib.sh (slug, registre, store d'embeddings)."""
import json
import posixpath
import os
import re
import shutil
import subprocess


def bash_exe(env=None, which=shutil.which, nt=(os.name == "nt"), existe=os.path.isfile):
    """Chemin de bash à lancer depuis Python.

    Sous Windows, CreateProcess cherche dans System32 avant le PATH : `bash` y désigne le lanceur
    WSL, pas Git Bash. On prend donc, dans l'ordre : la variable de Claude Code
    CLAUDE_CODE_GIT_BASH_PATH, le bash du PATH s'il n'est pas le lanceur WSL, puis les
    emplacements d'installation de Git. Ailleurs, le bash du PATH."""
    env = os.environ if env is None else env
    choisi = env.get("CLAUDE_CODE_GIT_BASH_PATH")
    if choisi and existe(choisi):
        return choisi
    trouve = which("bash")
    if not nt:
        return trouve or "bash"
    bas = (trouve or "").lower().replace("/", "\\")
    if trouve and "\\system32\\" not in bas and "\\windowsapps\\" not in bas:
        return trouve
    racines = [env.get("ProgramFiles"), env.get("ProgramW6432"), env.get("ProgramFiles(x86)")]
    if env.get("LOCALAPPDATA"):
        racines.append(os.path.join(env["LOCALAPPDATA"], "Programs"))
    for racine in racines:
        if not racine:
            continue
        for rel in (("Git", "bin", "bash.exe"), ("Git", "usr", "bin", "bash.exe")):
            candidat = os.path.join(racine, *rel)
            if existe(candidat):
                return candidat
    return trouve or "bash"


def slug(directory):
    """Chaque caractère non alphanumérique -> '-' (identique à sm_slug de lib.sh et à Claude Code :
    /x/.cfg -> -x--cfg)."""
    return re.sub(r"[^a-zA-Z0-9]", "-", directory)


def config_dir():
    return os.environ.get(
        "SM_CONFIG_DIR",
        os.path.join(os.path.expanduser("~"), ".config", "shared-memory"))


def registry_path():
    return os.environ.get("SM_REGISTRY", os.path.join(config_dir(), "registry.json"))


def vault_clone_for_slug(s, registry=None):
    """Chemin du clone pour un slug, lu dans le registre. None si introuvable."""
    path = registry or registry_path()
    try:
        with open(path, encoding="utf-8") as f:
            reg = json.load(f)
    except (OSError, ValueError):
        return None
    for p in reg.get("projets", []):
        if p.get("slug") == s:
            return p.get("clone") or None
    return None


def memory_root(directory):
    """Racine du dépôt git principal (mémoire partagée par sous-dossiers et worktrees), sinon le
    dossier lui-même. Miroir de sm_memory_root."""
    def git(*args):
        try:
            r = subprocess.run(["git", "-C", directory, *args], capture_output=True, text=True,
                               timeout=5, encoding="utf-8")
        except (OSError, subprocess.SubprocessError):
            return ""
        return r.stdout.strip() if r.returncode == 0 else ""
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir")
    if common.endswith("/.git"):
        return common[:-len("/.git")]
    return git("rev-parse", "--show-toplevel") or directory


def vault_clone_for_dir(directory, registry=None):
    """Clone pour un dossier de projet : par chemin (dossier ou racine du dépôt), puis par slug.
    Miroir de sm_vault_clone_for_dir. None si introuvable."""
    path = registry or registry_path()
    try:
        with open(path, encoding="utf-8") as f:
            reg = json.load(f)
    except (OSError, ValueError):
        return None
    root = memory_root(directory)
    dirs = {directory.rstrip("/"), root.rstrip("/")}
    for p in reg.get("projets", []):
        if (p.get("project_dir") or "").rstrip("/") in dirs:
            return p.get("clone") or None
    return (vault_clone_for_slug(slug(root), registry=path)
            or vault_clone_for_slug(slug(directory), registry=path))


def embeddings_root():
    return os.environ.get(
        "SM_EMBEDDINGS_DIR",
        os.path.join(os.path.expanduser("~"), ".shared-memory", "embeddings"))


def store_path_for_slug(s):
    """Store d'embeddings HORS vault, reconstructible : ~/.shared-memory/embeddings/<slug>/index.json."""
    return os.path.join(embeddings_root(), s, "index.json")


# ---------- Déclaration de vault du projet (.shared-memory.json) ----------

DECL_FILE = ".shared-memory.json"


def _find_decl(directory):
    """Premier .shared-memory.json en remontant depuis directory : (chemin, dossier) ou None."""
    d = os.path.realpath(directory)
    while True:
        p = os.path.join(d, DECL_FILE)
        if os.path.isfile(p):
            return p, d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def norm_prefix(p):
    """Préfixe de dossier normalisé : « ./a//b/ » -> « a/b ». « », « . » et « / » -> « »."""
    p = posixpath.normpath(p.strip().replace("\\", "/").strip("/")) if p.strip() else ""
    return "" if p in (".", "/") else p


def _covers(prefix, rel):
    """Préfixe par segments : « a/b » couvre « a/b » et « a/b/c », pas « a/bc ». « » couvre tout."""
    prefix = norm_prefix(prefix)
    return prefix == "" or rel == prefix or rel.startswith(prefix + "/")


def project_decl(directory):
    """Vault déclaré pour le dépôt de directory.
    {"etat": "vault", "url", "racine", "nom", "domaines"} | {"etat": "exclu", "racine"}
    | {"etat": "hors", "racine"} (découpage valide qui ne couvre pas ce dépôt)
    | {"etat": "invalide", "racine", "fichier"} (fichier trouvé mais inutilisable) | {"etat": "aucun"}.
    Ancien format {"vault": url} : tout le projet. Format étendu : plus long préfixe parmi
    vaults[].dossiers et exclus (à égalité exclus gagne), sinon le premier vault « defaut »."""
    found = _find_decl(directory)
    if not found:
        return {"etat": "aucun"}
    path, racine = found
    invalide = {"etat": "invalide", "racine": racine, "fichier": path}
    try:
        with open(path, encoding="utf-8") as f:
            decl = json.load(f)
    except (OSError, ValueError):
        return invalide
    rel = os.path.relpath(os.path.realpath(memory_root(directory)), racine)
    if rel == "." or rel.startswith(".."):
        rel = "" if rel == "." else os.path.relpath(os.path.realpath(directory), racine)
    r = resolve_decl(decl, racine, rel.replace(os.sep, "/"))
    return invalide if r["etat"] == "aucun" else r


def resolve_decl(decl, racine, rel):
    """Règle de résolution d'une déclaration (dict) pour un chemin relatif à son dossier."""
    if not isinstance(decl, dict):
        return {"etat": "aucun"}

    def vault(v):
        doms = v.get("domaines")
        return {"etat": "vault", "url": v["url"], "racine": racine, "nom": v.get("nom"),
                "domaines": doms if isinstance(doms, list) else []}

    if isinstance(decl.get("vault"), str) and decl["vault"]:
        return vault({"url": decl["vault"]})
    vaults = [v for v in decl.get("vaults") or [] if isinstance(v, dict)
              and isinstance(v.get("url"), str) and v["url"]] if isinstance(decl.get("vaults"), list) else []
    if not vaults:
        return {"etat": "aucun"}

    best = None                                   # (longueur, priorité, résultat) ; exclus prioritaire
    exclus = decl.get("exclus") if isinstance(decl.get("exclus"), list) else []
    for e in exclus:
        if isinstance(e, str) and norm_prefix(e) and _covers(e, rel):
            cand = (len(norm_prefix(e)), 1, {"etat": "exclu", "racine": racine})
            best = max(best, cand, key=lambda c: c[:2]) if best else cand
    for v in vaults:
        doss = v.get("dossiers") if isinstance(v.get("dossiers"), list) else []
        for p in doss:
            if isinstance(p, str) and norm_prefix(p) and _covers(p, rel):
                cand = (len(norm_prefix(p)), 0, vault(v))
                best = max(best, cand, key=lambda c: c[:2]) if best else cand
    if best:
        return best[2]
    for v in vaults:
        if v.get("defaut") is True:
            return vault(v)
    # Découpage bien formé qui ne couvre pas ce dépôt : il existe, on ne repropose rien. Mal formé :
    # traité comme une absence de déclaration.
    bien_forme = (len(vaults) == len(decl["vaults"])
                  and all(isinstance(v.get("dossiers", []), list) for v in vaults)
                  and isinstance(decl.get("exclus", []), list))
    return {"etat": "hors", "racine": racine} if bien_forme else {"etat": "aucun"}


# ---------- Proposition de découpage : état local et contrôle du démarrage ----------

def plan_state_path():
    return os.path.join(config_dir(), "plan-state.json")


def _read_state():
    try:
        with open(plan_state_path(), encoding="utf-8") as f:
            st = json.load(f)
        return st if isinstance(st, dict) else {}
    except (OSError, ValueError):
        return {}


def _note(key, path):
    st = _read_state()
    liste = [r for r in st.get(key, []) if isinstance(r, str)] if isinstance(st.get(key), list) else []
    path = os.path.realpath(path)
    if path not in liste:
        liste.append(path)
    st[key] = liste
    os.makedirs(config_dir(), exist_ok=True)
    with open(plan_state_path(), "w", encoding="utf-8", newline="\n") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)


def _noted(key):
    v = _read_state().get(key)
    return [r for r in v if isinstance(r, str)] if isinstance(v, list) else []


def defer(root):
    """Note « plus tard » pour cette racine : le démarrage ne repropose plus le découpage."""
    _note("reportes", root)


def is_deferred(root):
    """Vrai si root, ou un dossier qui la contient (racine choisie dans /memory-plan), est reporté."""
    root = os.path.realpath(root)
    return any(root == r or root.startswith(r.rstrip(os.sep) + os.sep) for r in _noted("reportes"))


def exclude_locally(repo):
    """Dépôt exclu d'un découpage écrit dépôt par dépôt : rien n'est écrit dans le dépôt (souvent un
    clone tiers), l'exclusion est notée sur le poste pour que le démarrage n'en reparle pas."""
    _note("exclus", repo)


def is_excluded_locally(repo):
    return os.path.realpath(repo) in _noted("exclus")


def draft_path(root):
    """Brouillon d'un découpage validé dont les URL des vaults ne sont pas encore connues."""
    return os.path.join(config_dir(), "brouillons", slug(os.path.realpath(root)) + ".json")


def _in_git_repo(directory):
    try:
        r = subprocess.run(["git", "-C", directory, "rev-parse", "--show-toplevel"],
                           capture_output=True, text=True, timeout=5, encoding="utf-8")
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and bool(r.stdout.strip())


def start_check(directory):
    """Que faire au démarrage d'une session sans vault branché :
    {"action": "rien"} (déclaré, exclu, ou hors dépôt git), {"action": "invalide", "racine",
    "fichier"} (déclaration illisible : /memory-doctor), sinon
    {"action": "reporte" | "proposer", "racine", "brouillon": bool}."""
    if not _in_git_repo(directory):
        return {"action": "rien"}
    d = project_decl(directory)
    if d["etat"] == "invalide":
        return {"action": "invalide", "racine": d["racine"], "fichier": d["fichier"]}
    if d["etat"] != "aucun":
        return {"action": "rien"}
    if is_excluded_locally(memory_root(directory)):
        return {"action": "rien"}
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "sm_workspace", os.path.join(os.path.dirname(os.path.abspath(__file__)), "sm_workspace.py"))
    ws = importlib.util.module_from_spec(spec)          # import tardif : sm_workspace importe sm_paths
    spec.loader.exec_module(ws)
    root = ws.enclosing_root(directory)
    return {"action": "reporte" if is_deferred(root) else "proposer", "racine": root,
            "brouillon": os.path.isfile(draft_path(root))}


def _main(argv):
    import sys
    if len(argv) == 3 and argv[1] == "decl":
        print(json.dumps(project_decl(argv[2]), ensure_ascii=False))
        return 0
    if len(argv) == 3 and argv[1] == "decl-tsv":            # pour lib.sh : « url<TAB>racine » ou rien
        d = project_decl(argv[2])
        if d["etat"] == "vault":
            print("%s\t%s" % (d["url"], d["racine"]))
        return 0
    if len(argv) == 3 and argv[1] == "start-check":
        print(json.dumps(start_check(argv[2]), ensure_ascii=False))
        return 0
    if len(argv) == 3 and argv[1] == "reporter":
        defer(argv[2])
        return 0
    sys.stderr.write("usage : sm_paths.py decl|decl-tsv|start-check <dossier> | reporter <racine>\n")
    return 2


if __name__ == "__main__":
    import sys
    sys.exit(_main(sys.argv))
