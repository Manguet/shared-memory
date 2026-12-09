#!/usr/bin/env python3
"""Proposition de découpage d'un espace de travail en vaults de mémoire d'équipe.

Lecture seule, aucun réseau. Les auteurs des commits ne servent qu'à mesurer qui travaille avec qui :
leurs e-mails sont hachés avec un sel tiré à chaque lancement et ne sortent jamais du script.

Règles :
  - un dépôt « projet » est sur le même hôte que la racine, a un remote et des commits récents.
    Les autres (tiers, sans remote, dormants) sont proposés en exclus.
  - la racine et les dépôts qui en contiennent d'autres ne sont ni exclus ni regroupés : ils vont
    au vault par défaut, même si leurs auteurs sont d'autres personnes.
  - les namespaces (groupes GitLab) des dépôts projet sont regroupés quand le recoupement de leurs
    auteurs (Jaccard), majoré de 0.2 s'ils dépendent l'un de l'autre, atteint le seuil.
  - un domaine est le 2e segment du namespace (dev/compta/api -> compta), sinon le 1er.
  - le vault par défaut est le groupe qui a le plus de dépôts actifs.

CLI :
  plan-vaults.py <racine> [--seuil 0.3] [--jours 180] [--resume]
  plan-vaults.py --candidats <dossier>
  plan-vaults.py --ecrire <racine> [--remplacer] < plan_valide.json
      Racine qui est un dépôt : écrit <racine>/.shared-memory.json (format étendu).
      Sinon : écrit une déclaration dans chaque dépôt couvert, avec les exclusions des dépôts
      qu'il contient. Rien n'est écrit dans un dépôt exclu ou non couvert : l'exclusion est notée
      sur le poste. N'exécute aucune commande git. Refuse un plan invalide ou un fichier existant.
      Supprime le brouillon de cette racine une fois le découpage écrit.
  plan-vaults.py --brouillon <racine> < plan.json   garde un plan validé sans URL (sur le poste)
  plan-vaults.py --reprendre <racine>                imprime ce brouillon, ou rien
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import unicodedata

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ws = _load("sm_workspace", "sm_workspace.py")
sm_paths = _load("sm_paths", "sm_paths.py")

SEUIL = 0.3
JOURS = 180
BONUS_DEPENDANCE = 0.2


def _git(repo, *args):
    try:
        r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, timeout=20, encoding="utf-8")
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def _packages(repo):
    """(nom de paquet, paquets requis) d'après composer.json et package.json."""
    name, requires = None, []
    for fname, req_keys in (("composer.json", ("require", "require-dev")),
                            ("package.json", ("dependencies", "devDependencies"))):
        try:
            with open(os.path.join(repo, fname), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        if isinstance(data.get("name"), str) and not name:
            name = data["name"]
        for k in req_keys:
            if isinstance(data.get(k), dict):
                requires.extend(x for x in data[k] if isinstance(x, str))
    return name, sorted(set(requires))


def domain(namespace):
    segs = [s for s in (namespace or "").split("/") if s]
    if not segs:
        return ""
    return segs[1] if len(segs) >= 2 else segs[0]


def inventory(root, days=JOURS, salt=None):
    """Un dict par dépôt sous root. `_auteurs` (empreintes salées) est à retirer avant toute sortie."""
    root = os.path.realpath(root)
    salt = salt if salt is not None else os.urandom(16)
    repos = ws.iter_repos(root)
    infos = {r: ws.remote_info(r) for r in repos}
    root_info = infos.get(root)
    if root_info is not None:
        root_host = root_info[0]
    else:
        hosts = [i[0] for i in infos.values() if i]
        root_host = max(set(hosts), key=hosts.count) if hosts else None
    out = []
    for r in repos:
        rel = os.path.relpath(r, root).replace(os.sep, "/")
        rel = "" if rel == "." else rel
        info = infos[r]
        emails = _git(r, "log", "--since=%d days ago" % days, "--format=%ae").splitlines()
        auteurs = {hashlib.sha256(salt + e.strip().lower().encode()).hexdigest()
                   for e in emails if e.strip()}
        if info is None:
            statut = "sans_remote"
        elif info[0] != root_host:
            statut = "tiers"
        elif not emails:
            statut = "dormant"
        else:
            statut = "projet"
        paquet, requiert = _packages(r)
        out.append({"chemin": rel, "hote": info[0] if info else None,
                    "namespace": info[1] if info else None, "statut": statut,
                    "commits": len(emails), "dernier": _git(r, "log", "-1", "--format=%cs") or None,
                    "paquet": paquet, "requiert": requiert, "_auteurs": auteurs})
    return out


def _under(prefix, rel):
    return prefix == "" or rel == prefix or rel.startswith(prefix + "/")


def _containers(inv):
    """Racine et dépôts qui en contiennent d'autres : jamais exclus, ils vont au vault par défaut."""
    chemins = [d["chemin"] for d in inv]
    return {c for c in chemins if c == "" or any(o != c and _under(c, o) for o in chemins)}


def _jaccard(a, b):
    return len(a & b) / len(a | b) if (a or b) else 0.0


def _slug(texte):
    """Nom de dépôt utilisable : « Mon été » -> « mon-ete »."""
    t = unicodedata.normalize("NFKD", texte)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "projet"


def _dossiers(group_paths, inv, neutral, containers=()):
    """Dossiers les plus hauts dont tous les dépôts non neutres appartiennent au groupe. On ne monte
    jamais sur le dossier d'un dépôt conteneur : il appartient au vault par défaut."""
    picked = set()
    for rel in group_paths:
        if rel == "":
            continue
        best, parent = rel, os.path.dirname(rel)
        while parent and parent not in containers:
            dedans = [d["chemin"] for d in inv
                      if _under(parent, d["chemin"]) and d["chemin"] not in neutral]
            if not all(p in group_paths for p in dedans):
                break
            best, parent = parent, os.path.dirname(parent)
        picked.add(best)
    return sorted(p for p in picked if not any(o != p and _under(o, p) for o in picked))


def propose(root, seuil=SEUIL, days=JOURS):
    root = os.path.realpath(root)
    inv = inventory(root, days=days)
    containers = _containers(inv)
    exclus = sorted(d["chemin"] for d in inv if d["statut"] != "projet" and d["chemin"] not in containers)
    projets = [d for d in inv if d["statut"] == "projet" and d["chemin"] not in containers]
    nom_racine = _slug(os.path.basename(root)) + "-memory"

    if len(inv) <= 1:
        ns = projets[0]["namespace"] if projets else (inv[0]["namespace"] if inv else None)
        vault = {"nom": nom_racine, "dossiers": [], "domaines": [domain(ns)] if ns else [],
                 "defaut": True, "depots": [d["chemin"] for d in inv],
                 "personnes": len(set().union(*[d["_auteurs"] for d in inv])) if inv else 0,
                 "raisons": {"depots": len(inv), "commits": sum(d["commits"] for d in inv),
                             "personnes": 0, "recoupement_max": 0, "dependances_sortantes": 0}}
        vault["raisons"]["personnes"] = vault["personnes"]
        return {"racine": root, "depots": _public(inv), "vaults": [vault], "exclus": exclus,
                "recoupements": []}

    by_ns = {}
    for d in projets:
        by_ns.setdefault(d["namespace"], []).append(d)
    names = sorted(by_ns)
    auteurs = {n: set().union(*[d["_auteurs"] for d in by_ns[n]]) for n in names}
    paquets = {n: {d["paquet"] for d in by_ns[n] if d["paquet"]} for n in names}
    requis = {n: set().union(*[set(d["requiert"]) for d in by_ns[n]]) for n in names}

    def depend(a, b):
        return bool(requis[a] & paquets[b]) or bool(requis[b] & paquets[a])

    parent = {n: n for n in names}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, a in enumerate(names):
        for b in names[i + 1:]:
            sim = _jaccard(auteurs[a], auteurs[b]) + (BONUS_DEPENDANCE if depend(a, b) else 0)
            if sim >= seuil:
                parent[find(a)] = find(b)
    groups = {}
    for n in names:
        groups.setdefault(find(n), []).append(n)
    groups = list(groups.values())

    neutral = set(exclus) | containers
    vaults = []
    for g in groups:
        repos = [d for n in g for d in by_ns[n]]
        paths = {d["chemin"] for d in repos}
        pers = set().union(*[auteurs[n] for n in g])
        commits_dom = {}
        for d in repos:
            commits_dom[domain(d["namespace"])] = commits_dom.get(domain(d["namespace"]), 0) + d["commits"]
        vaults.append({"_ns": g, "_auteurs": pers, "dossiers": _dossiers(paths, inv, neutral, containers),
                       "domaines": sorted(commits_dom),
                       "_principal": max(sorted(commits_dom), key=lambda k: commits_dom[k]),
                       "depots": sorted(paths), "personnes": len(pers),
                       "commits": sum(d["commits"] for d in repos)})
    if not vaults:                                # aucun dépôt actif hors racine et conteneurs
        vaults.append({"_ns": [], "_auteurs": set(), "dossiers": [], "domaines": [],
                       "_principal": "", "depots": [], "personnes": 0, "commits": 0})
    defaut = max(vaults, key=lambda v: (len(v["depots"]), v["commits"]))
    # Racine et conteneurs : rattachés au vault par défaut (la résolution les y envoie).
    for d in inv:
        if d["chemin"] in containers:
            defaut["depots"] = sorted(set(defaut["depots"]) | {d["chemin"]})
            defaut["_auteurs"] = defaut["_auteurs"] | d["_auteurs"]
            defaut["commits"] += d["commits"]
    defaut["personnes"] = len(defaut["_auteurs"])
    noms = set()
    for v in vaults:
        v["defaut"] = v is defaut
        nom = nom_racine if v["defaut"] else _slug(v["_principal"]) + "-memory"
        base, k = nom, 2
        while nom in noms:
            nom, k = "%s-%d" % (base[:-len("-memory")], k) + "-memory", k + 1
        noms.add(nom)
        v["nom"] = nom

    recoupements = []
    for i, a in enumerate(vaults):
        for b in vaults[i + 1:]:
            n = len(a["_auteurs"] & b["_auteurs"])
            if n:
                recoupements.append({"a": a["nom"], "b": b["nom"], "personnes": n})
    for v in vaults:
        others = [o for o in vaults if o is not v]
        sortantes = sum(1 for n in v["_ns"] for o in others for m in o["_ns"] if depend(n, m))
        v["raisons"] = {"depots": len(v["depots"]), "commits": v["commits"], "personnes": v["personnes"],
                        "recoupement_max": max([len(v["_auteurs"] & o["_auteurs"]) for o in others] or [0]),
                        "dependances_sortantes": sortantes}
    vaults.sort(key=lambda v: (not v["defaut"], v["nom"]))
    clean = [{k: v[k] for k in ("nom", "dossiers", "domaines", "defaut", "depots", "personnes", "raisons")}
             for v in vaults]
    return {"racine": root, "depots": _public(inv), "vaults": clean, "exclus": exclus,
            "recoupements": recoupements}


def _public(inv):
    return [{k: v for k, v in d.items() if k != "_auteurs"} for d in inv]


def resume(prop):
    lignes = ["Racine : %s" % prop["racine"], "", "Vaults proposés :"]
    for v in prop["vaults"]:
        r = v["raisons"]
        lignes.append("- %s%s : %d dépôt(s), %d commit(s) sur la période, %d personne(s), domaines %s"
                      % (v["nom"], " (par défaut)" if v["defaut"] else "", r["depots"], r["commits"],
                         r["personnes"], ", ".join(v["domaines"]) or "aucun"))
        if v["dossiers"]:
            lignes.append("  dossiers : %s" % ", ".join(v["dossiers"]))
        lignes.append("  personnes en commun avec un autre vault (au plus) : %d, dépendances vers les "
                      "autres vaults : %d" % (r["recoupement_max"], r["dependances_sortantes"]))
    statuts = {d["chemin"]: d["statut"] for d in prop["depots"]}
    if prop["exclus"]:
        lignes += ["", "Exclus proposés :"]
        for st, label in (("dormant", "sans commit récent"), ("tiers", "autre serveur git"),
                          ("sans_remote", "sans remote")):
            chemins = [c for c in prop["exclus"] if statuts.get(c) == st]
            if chemins:
                lignes.append("- %s (%d) : %s" % (label, len(chemins), ", ".join(chemins)))
    if prop["recoupements"]:
        lignes += ["", "Personnes en commun entre vaults :"]
        for x in prop["recoupements"]:
            lignes.append("- %s et %s : %d" % (x["a"], x["b"], x["personnes"]))
    return "\n".join(lignes)


class PlanInvalide(Exception):
    pass


def _check_paths(paths, quoi):
    """Chemins relatifs à la racine, normalisés (« ./a/ » -> « a »). Lève PlanInvalide."""
    if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
        raise PlanInvalide("%s doit être une liste de chemins" % quoi)
    out = []
    for p in paths:
        if os.path.isabs(p) or ".." in p.replace("\\", "/").split("/"):
            raise PlanInvalide("chemin refusé dans %s : %s (relatif à la racine, sans « .. »)" % (quoi, p))
        n = sm_paths.norm_prefix(p)
        if not n:
            raise PlanInvalide("chemin vide dans %s : %r (le vault par défaut couvre déjà la racine)"
                               % (quoi, p))
        out.append(n)
    return out


def validate_plan(plan):
    """Plan validé par l'utilisateur, normalisé au format du fichier. Lève PlanInvalide."""
    if not isinstance(plan, dict) or not isinstance(plan.get("vaults"), list) or not plan["vaults"]:
        raise PlanInvalide("le plan ne contient aucun vault")
    vaults = []
    for v in plan["vaults"]:
        if not isinstance(v, dict) or not isinstance(v.get("url"), str) or not v["url"].strip():
            raise PlanInvalide("un vault n'a pas d'URL")
        out = {"url": v["url"].strip(), "dossiers": _check_paths(v.get("dossiers", []), "dossiers")}
        if isinstance(v.get("nom"), str) and v["nom"].strip():
            out = dict({"nom": v["nom"].strip()}, **out)
        if v.get("domaines"):
            out["domaines"] = v["domaines"]
        if v.get("defaut") is True:
            out["defaut"] = True
        vaults.append(out)
    if sum(1 for v in vaults if v.get("defaut")) > 1:
        raise PlanInvalide("plus d'un vault par défaut")
    exclus = _check_paths(plan.get("exclus", []), "exclus")
    return {"vaults": vaults, "exclus": exclus}


def write_plan(root, plan, replace=False):
    """Écrit le découpage validé. Renvoie la liste des fichiers écrits."""
    root = os.path.realpath(root)
    decl = validate_plan(plan)
    exclus_poste = []
    if os.path.exists(os.path.join(root, ".git")):
        cibles = {os.path.join(root, sm_paths.DECL_FILE): decl}
    else:
        cibles, exclus_poste = _per_repo(root, decl)
    if not cibles:
        raise PlanInvalide("aucun dépôt couvert par ce plan")
    existants = [c for c in cibles if os.path.exists(c)]
    if existants and not replace:
        raise PlanInvalide("fichier déjà présent : %s (relance avec --remplacer)" % ", ".join(existants))
    for chemin, contenu in cibles.items():
        try:
            with open(chemin, "w", encoding="utf-8", newline="\n") as f:
                json.dump(contenu, f, ensure_ascii=False, indent=2)
                f.write("\n")
        except OSError as e:
            raise PlanInvalide("impossible d'écrire %s (%s)" % (chemin, e.strerror or e))
    for repo in exclus_poste:
        sm_paths.exclude_locally(repo)
    try:
        os.remove(sm_paths.draft_path(root))
    except OSError:
        pass
    return sorted(cibles)


def _per_repo(root, decl):
    """Racine qui n'est pas un dépôt : une déclaration par dépôt couvert le plus haut, au format
    étendu (domaines conservés), avec les dépôts qu'il contient et qui vont ailleurs. Les dépôts
    exclus ou non couverts qui ne sont dans aucun dépôt couvert sont renvoyés à part."""
    repos = sorted(ws.iter_repos(root))
    rels = {r: os.path.relpath(r, root).replace(os.sep, "/") for r in repos}
    res = {r: sm_paths.resolve_decl(decl, root, rels[r]) for r in repos}

    def inside(r, top):
        return r != top and r.startswith(top.rstrip(os.sep) + os.sep)

    cibles, exclus_poste = {}, []
    for r in repos:
        porteur = [t for t in repos if inside(r, t) and res[t]["etat"] == "vault"]
        if porteur:
            continue                                   # décrit par la déclaration de son porteur
        if res[r]["etat"] != "vault":
            exclus_poste.append(r)
            continue
        mien = res[r]
        principal = {"url": mien["url"], "defaut": True}
        if mien.get("nom"):
            principal = dict({"nom": mien["nom"]}, **principal)
        if mien.get("domaines"):
            principal["domaines"] = mien["domaines"]
        autres, exclus = {}, []
        for n in repos:
            if not inside(n, r):
                continue
            sous = os.path.relpath(n, r).replace(os.sep, "/")
            if res[n]["etat"] == "vault" and res[n]["url"] != mien["url"]:
                v = autres.setdefault(res[n]["url"], {"url": res[n]["url"], "dossiers": []})
                if res[n].get("nom"):
                    v["nom"] = res[n]["nom"]
                v["dossiers"].append(sous)
                if res[n].get("domaines"):
                    v["domaines"] = res[n]["domaines"]
            elif res[n]["etat"] != "vault":
                exclus.append(sous)
        contenu = {"vaults": [principal] + list(autres.values())}
        if exclus:
            contenu["exclus"] = exclus
        cibles[os.path.join(r, sm_paths.DECL_FILE)] = contenu
    return cibles, exclus_poste


def save_draft(root, plan):
    """Garde sur le poste un plan validé dont les URL manquent encore. Renvoie le chemin."""
    if not isinstance(plan, dict) or not isinstance(plan.get("vaults"), list) or not plan["vaults"]:
        raise PlanInvalide("le brouillon ne contient aucun vault")
    chemin = sm_paths.draft_path(root)
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8", newline="\n") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return chemin


def load_draft(root):
    try:
        with open(sm_paths.draft_path(root), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def main(argv):
    ap = argparse.ArgumentParser(description="Proposition de découpage en vaults (lecture seule).")
    ap.add_argument("racine", nargs="?")
    ap.add_argument("--seuil", type=float, default=SEUIL)
    ap.add_argument("--jours", type=int, default=JOURS)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--candidats", metavar="DOSSIER")
    ap.add_argument("--ecrire", metavar="RACINE")
    ap.add_argument("--remplacer", action="store_true")
    ap.add_argument("--brouillon", metavar="RACINE")
    ap.add_argument("--reprendre", metavar="RACINE")
    a = ap.parse_args(argv)
    if a.brouillon:
        try:
            print(save_draft(a.brouillon, json.load(sys.stdin)))
        except ValueError:
            print("`[shared-memory]` Brouillon illisible : JSON attendu sur l'entrée standard.", file=sys.stderr)
            return 1
        except PlanInvalide as e:
            print("`[shared-memory]` Brouillon non enregistré : %s." % e, file=sys.stderr)
            return 1
        return 0
    if a.reprendre:
        d = load_draft(a.reprendre)
        if d is not None:
            print(json.dumps(d, ensure_ascii=False, indent=1))
        return 0
    if a.ecrire:
        try:
            plan = json.load(sys.stdin)
            ecrits = write_plan(a.ecrire, plan, replace=a.remplacer)
        except ValueError:
            print("`[shared-memory]` Plan illisible : JSON attendu sur l'entrée standard.", file=sys.stderr)
            return 1
        except PlanInvalide as e:
            print("`[shared-memory]` Découpage non écrit : %s." % e, file=sys.stderr)
            return 1
        for c in ecrits:
            print(c)
        return 0
    if a.candidats:
        print(json.dumps(ws.candidate_roots(a.candidats), ensure_ascii=False))
        return 0
    if not a.racine:
        ap.error("racine requise")
    prop = propose(a.racine, seuil=a.seuil, days=a.jours)
    print(resume(prop) if a.resume else json.dumps(prop, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
