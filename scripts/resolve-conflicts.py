#!/usr/bin/env python3
"""Résolution des conflits de merge d'un vault mémoire.

`classify_conflicts(paths)` partitionne les chemins en conflit : index/** (dérivé, régénérable),
MEMORY.md (carte curée), autres .md (faits, humain), reste (humain). La CLI résout
automatiquement les index/** en régénérant via reshard.py, et la carte quand ses conflits ne
portent que sur des lignes de domaine (`- … → index/<d>.md`) : deux auteurs qui créent chacun un
domaine. Elle garde alors l'union des lignes. Sinon elle liste ce que l'humain doit arbitrer et
s'arrête (le merge n'est jamais complété à l'aveugle).

CLI : python3 resolve-conflicts.py <clone>
  sortie 0 : rien à résoudre, ou index régénérés et stagés (prêt à committer)
  sortie 1 : de vrais conflits (faits/carte/autres) restent, ou reshard a échoué
  sortie 2 : erreur git (ex. <clone> invalide ou pas un dépôt)
"""
import os
import re
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_RESHARD = os.path.join(_HERE, "reshard.py")


def classify_conflicts(paths):
    """Partitionne des chemins (relatifs au vault, séparés par '/') en derived/map/facts/other."""
    out = {"derived": [], "map": [], "facts": [], "other": []}
    for p in paths:
        if p.split("/")[0] == "index":
            out["derived"].append(p)
        elif p == "MEMORY.md":
            out["map"].append(p)
        elif p.endswith(".md"):
            out["facts"].append(p)
        else:
            out["other"].append(p)
    return out


# Ligne de domaine de la carte : générée (« - ventes → index/ventes.md ») ou curée
# (« - **ventes** : factures → index/ventes.md »). Une ligne vide est neutre.
_DOMAIN_LINE = re.compile(r"^- .*→ `?index/([^`\s]+\.md)`?.*$")


def union_map_conflicts(text):
    """Résout les blocs de conflit de MEMORY.md qui ne contiennent que des lignes de domaine :
    garde les lignes des deux côtés, sans doublon (même cible index/). Renvoie le texte résolu,
    ou None si un bloc touche autre chose (titre, convention, description) : à l'humain."""
    out, i, lines = [], 0, text.splitlines()
    while i < len(lines):
        if not lines[i].startswith("<<<<<<<"):
            out.append(lines[i])
            i += 1
            continue
        ours, theirs, side, i = [], [], "ours", i + 1
        while i < len(lines) and not lines[i].startswith(">>>>>>>"):
            l = lines[i]
            if l.startswith("|||||||"):
                side = "base"
            elif l.startswith("======="):
                side = "theirs"
            elif side == "ours":
                ours.append(l)
            elif side == "theirs":
                theirs.append(l)
            i += 1
        if i >= len(lines):
            return None                                  # bloc non fermé : on ne devine pas
        i += 1
        for l in ours + theirs:
            if l.strip() and not _DOMAIN_LINE.match(l):
                return None
        seen = {m.group(1) for l in out if (m := _DOMAIN_LINE.match(l))}
        for l in ours + theirs:
            m = _DOMAIN_LINE.match(l)
            if m and m.group(1) not in seen:
                seen.add(m.group(1))
                out.append(l)
    return "\n".join(out) + "\n"


def _git(clone, *args):
    return subprocess.run(["git", "-C", clone, *args], capture_output=True, text=True, encoding="utf-8")


def _conflicted_paths(clone):
    r = _git(clone, "diff", "--name-only", "--diff-filter=U")
    if r.returncode != 0:
        sys.stderr.write(r.stderr or "git diff a échoué\n")
        sys.exit(2)
    return [ln for ln in r.stdout.splitlines() if ln.strip()]


def main(clone):
    paths = _conflicted_paths(clone)
    if not paths:
        print("Aucun conflit à résoudre.")
        return 0
    c = classify_conflicts(paths)
    auto_map = False
    if c["map"]:
        path = os.path.join(clone, "MEMORY.md")
        with open(path, encoding="utf-8") as f:
            resolved = union_map_conflicts(f.read())
        if resolved is not None:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(resolved)
            _git(clone, "add", "MEMORY.md")
            c["map"], auto_map = [], True
            print("[ok] Carte MEMORY.md : domaines des deux côtés conservés.")
    human = c["facts"] + c["map"] + c["other"]
    if human:
        print("Conflits à arbitrer à la main (%d) :" % len(human))
        if c["facts"]:
            print("\n  Faits (contenu : choisis la bonne version, c'est un jugement) :")
            for p in c["facts"]:
                print("    - %s" % p)
        if c["map"]:
            print("\n  Carte MEMORY.md (garde l'union des domaines ; vérifie les doublons) :")
            for p in c["map"]:
                print("    - %s" % p)
        if c["other"]:
            print("\n  Autres :")
            for p in c["other"]:
                print("    - %s" % p)
        print("\nRésous-les, fais `git -C <clone> add <fichier>`, puis relance cet outil.")
        if c["derived"]:
            print("(%d index/** seront régénérés automatiquement au prochain passage.)"
                  % len(c["derived"]))
        return 1
    if not c["derived"]:
        print("Prêt : termine par `git commit`.")
        return 0
    # uniquement des index/** -> régénération mécanique
    r = subprocess.run([sys.executable, _RESHARD, clone], capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        sys.stderr.write(r.stderr)
        print("Échec de reshard ; rien n'a été stagé.")
        return 1
    _git(clone, "add", "-A", "index/")
    if auto_map:
        _git(clone, "add", "MEMORY.md")
    if _conflicted_paths(clone):
        print("Des conflits subsistent après régénération, à vérifier à la main.")
        return 1
    print("[ok] %d index régénéré(s) et résolu(s). Termine par `git commit`." % len(c["derived"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "."))
