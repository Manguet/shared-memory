#!/usr/bin/env python3
"""Hygiène du vault face à l'écriture NATIVE de Claude Code.

Claude Code, en mémorisant, ajoute une ligne par fait dans MEMORY.md et des champs de session au
frontmatter. Dans un vault partagé, MEMORY.md est la carte des DOMAINES (cf. domain-convention) :
ces lignes la font grossir sans borne et bloquent la synchro dès qu'un collègue la modifie.

Usage:
  memory-hygiene.py strip-pointers <clone>       retire de MEMORY.md les lignes « fait » ajoutées
                                                 depuis HEAD (le reste du fichier est conservé)
  memory-hygiene.py clean-frontmatter <fait.md>…  retire les champs de session du frontmatter
Imprime le nombre de lignes retirées / de fichiers allégés. Sort 0 (best-effort).
"""
import difflib
import os
import re
import subprocess
import sys

# « - [Titre](fichier.md) — … » : pointeur vers un fait (écriture native). Les liens markdown vers
# index/ ne sont jamais touchés.
POINTER_RE = re.compile(r"^\s*[-*]\s*\[[^\]]*\]\(\s*([^)\s]+\.md)\s*\)")
# Ligne de domaine au format généré par reshard (« - conventions → index/conventions.md », avec ou
# sans « (N faits) »). Une ligne curée (gras, description) ne correspond pas et n'est jamais retirée.
DOMAIN_LINE_RE = re.compile(r"^- ([a-z0-9-]+(?:/[a-z0-9-]+)*)(?: \(\d+ faits?\))? → index/\1\.md\s*$")
SESSION_KEYS = {"originSessionId", "modified", "node_type"}
KEY_RE = re.compile(r"^\s*([A-Za-z_][\w-]*)\s*:")


def _is_fact_pointer(line):
    m = POINTER_RE.match(line)
    return bool(m) and not m.group(1).lstrip("./").startswith("index/")


def _is_removable(line):
    """Ligne ajoutée localement que l'outil sait régénérer : pointeur de fait (écriture native de
    Claude Code) ou ligne de domaine au format reshard (reshard la remet après la synchro)."""
    return _is_fact_pointer(line) or bool(DOMAIN_LINE_RE.match(line))


def strip_pointers(clone):
    """Retire de MEMORY.md les lignes « pointeur de fait » et « domaine généré » AJOUTÉES par
    rapport à HEAD (reshard remet les secondes après la synchro).
    Une ligne déjà présente dans HEAD (curation humaine committée) n'est jamais retirée, ni aucune
    autre modification locale. Renvoie le nombre de lignes retirées."""
    path = os.path.join(clone, "MEMORY.md")
    if not os.path.isfile(path):
        return 0
    r = subprocess.run(["git", "-C", clone, "show", "HEAD:MEMORY.md"], capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        return 0                                   # pas de référence committée : on ne devine pas
    head = r.stdout.splitlines(keepends=True)
    with open(path, encoding="utf-8") as f:
        cur = f.read().splitlines(keepends=True)
    out, removed = [], 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=head, b=cur, autojunk=False).get_opcodes():
        for line in cur[j1:j2]:
            if tag in ("insert", "replace") and _is_removable(line):
                removed += 1
                continue
            out.append(line)
    if removed:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("".join(out))
    return removed


def clean_frontmatter(path):
    """Retire originSessionId / modified / node_type du frontmatter. Renvoie True si modifié."""
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return False
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return False
    kept = [l for l in lines[1:end]
            if not (KEY_RE.match(l) and KEY_RE.match(l).group(1) in SESSION_KEYS)]
    if len(kept) == end - 1:
        return False
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("".join([lines[0]] + kept + lines[end:]))
    return True


def main(argv):
    if len(argv) < 3:
        print(__doc__, file=sys.stderr)
        return 0
    cmd, args = argv[1], argv[2:]
    try:
        if cmd == "strip-pointers":
            print(strip_pointers(args[0]))
        elif cmd == "clean-frontmatter":
            print(sum(1 for p in args if clean_frontmatter(p)))
    except (OSError, ValueError) as e:
        print("memory-hygiene: %s" % e, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
