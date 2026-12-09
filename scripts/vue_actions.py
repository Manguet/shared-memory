#!/usr/bin/env python3
"""Actions directes de la vue locale : exécutées par le serveur à un clic, sans Claude.

garder_mienne, garder_equipe, garder_suppression, marquer_revu, corriger_lint, ranger_copies.
Elles n'écrivent que dans la copie de travail du vault ou sous ~/.shared-memory/, jamais de
commit, de push ni de réseau. Une copie traitée est déplacée sous conflits/<clone>/traites/,
jamais supprimée. Chaque action réussie ajoute une ligne au journal, un échec n'en ajoute pas.
Stdlib seule.
"""
import datetime
import importlib.util
import os
import shutil
import subprocess

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vue_etat = _load("vue_etat", "vue_etat.py")
stale = vue_etat.stale
lint = vue_etat.lint
journal = vue_etat.journal


def _journal(clone, type_, message):
    """Journal best effort : l'action a déjà eu lieu, un journal illisible ne la fait pas échouer."""
    try:
        journal.append(clone, type_, message)
    except OSError:
        pass


class ActionError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def _path(clone, rel):
    """Valide rel (fait .md relatif, dans le clone, hors .git) et renvoie son chemin complet."""
    if not isinstance(rel, str) or not rel or "\0" in rel:
        raise ActionError(404, "Chemin de fait invalide.")
    if os.path.isabs(rel) or not rel.endswith(".md"):
        raise ActionError(404, "Chemin de fait invalide : %s" % rel)
    parts = rel.replace("\\", "/").split("/")
    if ".." in parts or parts[0] == ".git":
        raise ActionError(404, "Chemin de fait invalide : %s" % rel)
    root = os.path.realpath(clone)
    full = os.path.realpath(os.path.join(root, rel))
    if not full.startswith(root + os.sep):
        raise ActionError(404, "Chemin hors du vault : %s" % rel)
    if os.path.relpath(full, root).split(os.sep)[0] == ".git":
        raise ActionError(404, "Chemin de fait invalide : %s" % rel)
    return full


def _base(clone):
    return os.path.join(os.path.expanduser("~"), ".shared-memory", "conflits",
                        os.path.basename(os.path.abspath(clone)))


def _entree(clone, rel):
    for e in vue_etat.mises_de_cote(clone):
        if e["file"] == rel:
            return e
    return None


def _libre(path):
    """path, ou path avec un suffixe numérique s'il existe déjà."""
    if not os.path.lexists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.lexists("%s-%d%s" % (base, n, ext)):
        n += 1
    return "%s-%d%s" % (base, n, ext)


def ranger_copies(clone, rel):
    """Déplace toutes les copies de rel vers traites/<date>/rel et retire rel des supprimes.txt.

    Renvoie le nombre de copies déplacées plus le nombre de lignes de suppression retirées.
    """
    _path(clone, rel)
    base = _base(clone)
    try:
        dossiers = sorted(d for d in os.listdir(base)
                          if d != "traites" and os.path.isdir(os.path.join(base, d)))
    except OSError:
        return 0
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    n = 0
    for d in dossiers:
        root = os.path.join(base, d)
        src = os.path.join(root, rel)
        if os.path.isfile(src):
            dest = _libre(os.path.join(base, "traites", stamp, rel))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(src, dest)
            n += 1
        sup = os.path.join(root, "supprimes.txt")
        try:
            with open(sup, encoding="utf-8", errors="replace") as f:
                lignes = f.read().splitlines()
        except OSError:
            continue
        restes = [l for l in lignes if l.strip() != rel]
        if len(restes) != len(lignes):
            n += len(lignes) - len(restes)
            if any(l.strip() for l in restes):
                with open(sup, "w", encoding="utf-8", newline="\n") as f:
                    f.write("\n".join(restes) + "\n")
            else:                        # liste vidée : archivée, comme les copies, jamais effacée
                dest = _libre(os.path.join(base, "traites", stamp, "supprimes.txt"))
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.move(sup, dest)
    return n


def _version_head(clone, rel):
    """Contenu de rel au HEAD local, ou None (pas de commit, fait absent)."""
    try:
        r = subprocess.run(["git", "-C", clone, "show", "HEAD:%s" % rel], capture_output=True,
                           timeout=5, env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return r.stdout.decode("utf-8", errors="replace")


def _modifie_depuis_reference(clone, rel, full):
    """Vrai si le fait du clone diffère de sa référence : la version de l'équipe, sinon celle du
    HEAD local. Sans aucune référence (fait jamais committé, vault sans commit), pas de conflit."""
    if not os.path.isfile(full):
        return False
    ref = vue_etat.version_equipe(clone, rel)
    if ref is None:
        ref = _version_head(clone, rel)
    if ref is None:
        return False
    try:
        with open(full, encoding="utf-8", errors="replace") as f:
            return f.read() != ref
    except OSError:
        return True


def garder_mienne(clone, rel, ecraser=False):
    full = _path(clone, rel)
    e = _entree(clone, rel)
    if e is None or e["copie"] is None:
        raise ActionError(404, "Aucune copie mise de côté pour ce fait.")
    if not ecraser and _modifie_depuis_reference(clone, rel, full):
        raise ActionError(409, "Ce fait a été modifié depuis la mise de côté. "
                               "Confirmez pour écraser la version actuelle par votre copie.")
    os.makedirs(os.path.dirname(full), exist_ok=True)
    shutil.copyfile(e["copie"], full)
    n = ranger_copies(clone, rel)
    _journal(clone, "COTE", "garder la mienne : %s" % rel)
    return {"ok": True, "file": rel, "ranges": n}


def garder_equipe(clone, rel):
    _path(clone, rel)
    if _entree(clone, rel) is None:
        raise ActionError(404, "Aucune version mise de côté pour ce fait.")
    n = ranger_copies(clone, rel)
    _journal(clone, "COTE", "garder la version de l'équipe : %s" % rel)
    return {"ok": True, "file": rel, "ranges": n}


def garder_suppression(clone, rel, ecraser=False):
    full = _path(clone, rel)
    e = _entree(clone, rel)
    if e is None or not e["supprime"]:
        raise ActionError(404, "Aucune suppression mise de côté pour ce fait.")
    if not ecraser and _modifie_depuis_reference(clone, rel, full):
        raise ActionError(409, "Ce fait a été modifié depuis la mise de côté. "
                               "Confirmez pour le supprimer quand même.")
    if os.path.isfile(full):
        os.remove(full)
    n = ranger_copies(clone, rel)
    _journal(clone, "COTE", "garder la suppression : %s" % rel)
    return {"ok": True, "file": rel, "ranges": n}


def marquer_revu(clone, rel, today=None):
    full = _path(clone, rel)
    if not os.path.isfile(full):
        raise ActionError(404, "Fait introuvable : %s" % rel)
    date = (today or datetime.date.today()).isoformat()
    # surrogateescape : un fait mal encodé garde ses octets d'origine, seule la date change.
    with open(full, encoding="utf-8", errors="surrogateescape") as f:
        text = f.read()
    with open(full, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as f:
        f.write(stale.set_reviewed(text, date))
    _journal(clone, "REVU", "revu : %s" % rel)
    return {"ok": True, "file": rel, "reviewed": date}


def corriger_lint(clone):
    n = lint.apply_fixes(clone, lint.lint_vault(clone))
    _journal(clone, "LINT", "%d fait(s) corrigé(s)" % n)
    return {"corriges": n}
