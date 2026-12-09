#!/usr/bin/env python3
"""État d'un vault pour la vue locale : données seules, sans HTTP, lecture seule.

brouillons, fin_de_session, version_equipe, mises_de_cote, propositions, activite, fraicheur,
sante, qualite, code_disparu, resume.
Aucune fonction ne lève d'exception : un clone sans commit, sans remote, sans origin/main ou
sans dossier ~/.shared-memory renvoie des valeurs vides ou nulles. Git est lu avec un délai de
5 s et jamais en écriture. Stdlib seule.
"""
import datetime
import importlib.util
import os
import re
import subprocess

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sm_paths = _load("sm_paths", "sm_paths.py")
journal = _load("journal", "journal.py")
bv = _load("build_viewer", "build-viewer.py")
stale = _load("stale", "stale.py")
lint = _load("lint", "lint.py")


def _home_dir(*parts):
    return os.path.join(os.path.expanduser("~"), ".shared-memory", *parts)


# --- git (lecture seule) -------------------------------------------------------------------

def _git_env():
    """Environnement des lectures git : aucun verrou optionnel (git status ne réécrit pas
    l'index pendant qu'un hook ou l'utilisateur travaille dans le clone)."""
    return dict(os.environ, GIT_OPTIONAL_LOCKS="0")


def _git(clone, *args, strip=True):
    try:
        r = subprocess.run(["git", "-C", clone, *args], capture_output=True, text=True,
                           timeout=5, errors="replace", env=_git_env(), encoding="utf-8")
    except (OSError, subprocess.SubprocessError):
        return ""
    if r.returncode != 0:
        return ""
    return r.stdout.strip() if strip else r.stdout


def _has_ref(clone, ref):
    return bool(_git(clone, "rev-parse", "-q", "--verify", ref + "^{commit}"))


def _team_ref(clone):
    """origin/main s'il existe, sinon HEAD, sinon None."""
    if _has_ref(clone, "refs/remotes/origin/main"):
        return "refs/remotes/origin/main"
    if _has_ref(clone, "HEAD"):
        return "HEAD"
    return None


# --- règles de fait personnel --------------------------------------------------------------

_MD_SKIP_RE = re.compile(r"^(MEMORY\.md|index/.*|user_.*|.*/user_.*)$")


def _field(text, name):
    m = re.search(r"^[ \t]*%s:[ \t]*(.*)$" % name, text, re.M)
    return m.group(1).strip() if m else ""


def _is_draft_candidate(clone, rel):
    """Miroir de sm_count_unpromoted : .md hors MEMORY.md, index/, user_*, type user, local."""
    if not rel.endswith(".md") or _MD_SKIP_RE.match(rel):
        return False
    try:
        with open(os.path.join(clone, rel), encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        text = ""
    if _field(text, "type") == "user":
        return False
    if _field(text, "local").lower() == "true":
        return False
    return True


def brouillons(clone):
    """[{"file", "statut"}] statut nouveau|modifie|supprime, d'après git status."""
    try:
        raw = _git(clone, "status", "--porcelain", "-z", "-uall", strip=False)
        recs = raw.split("\0")
        out, i = [], 0
        while i < len(recs):
            rec = recs[i]
            i += 1
            if len(rec) < 4:
                continue
            st, rel = rec[:2], rec[3:]
            if "R" in st or "C" in st:
                i += 1   # l'ancien chemin
            if not _is_draft_candidate(clone, rel):
                continue
            if "D" in st:
                statut = "supprime"
            elif st == "??" or "A" in st:
                statut = "nouveau"
            else:
                statut = "modifie"
            out.append({"file": rel, "statut": statut})
        return out
    except Exception:
        return []


def fin_de_session(clone):
    try:
        path = _home_dir("fin-de-session", sm_paths.slug(os.path.abspath(clone)))
        with open(path, encoding="utf-8") as f:
            first = f.read().split("\t")[0].strip()
        return first or None
    except Exception:
        return None


def version_equipe(clone, rel):
    """Contenu de rel dans origin/main, sinon HEAD, sinon None."""
    try:
        ref = _team_ref(clone)
        if ref is None:
            return None
        try:
            r = subprocess.run(["git", "-C", clone, "show", "%s:%s" % (ref, rel)],
                               capture_output=True, timeout=5, env=_git_env())
        except (OSError, subprocess.SubprocessError):
            return None
        if r.returncode != 0:
            return None
        return r.stdout.decode("utf-8", errors="replace")
    except Exception:
        return None


# --- mises de côté -------------------------------------------------------------------------

def _read_text(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def mises_de_cote(clone):
    try:
        base = _home_dir("conflits", os.path.basename(os.path.abspath(clone)))
        dossiers = sorted(d for d in os.listdir(base)
                          if d != "traites" and os.path.isdir(os.path.join(base, d)))
    except OSError:
        return []
    par_fait = {}   # rel -> [(dossier, chemin de copie ou None)] du plus ancien au plus récent
    for d in dossiers:
        root = os.path.join(base, d)
        vus = {}
        for cur, _dirs, files in os.walk(root):
            for fn in files:
                full = os.path.join(cur, fn)
                rel = os.path.relpath(full, root).replace(os.sep, "/")
                if rel == "supprimes.txt":
                    continue
                vus[rel] = full
        try:
            for line in _read_text(os.path.join(root, "supprimes.txt")).splitlines():
                line = line.strip()
                if line and line not in vus:
                    vus[line] = None
        except OSError:
            pass
        for rel, copie in vus.items():
            par_fait.setdefault(rel, []).append((d, copie))
    out = []
    for rel, versions in sorted(par_fait.items()):
        dossier, copie = versions[-1]
        if copie is not None:
            try:
                if _read_text(copie) == version_equipe(clone, rel):
                    continue
            except OSError:
                pass                     # copie illisible : la montrer plutôt que la cacher
        out.append({"file": rel, "copie": copie, "date": dossier,
                    "autres": len(versions) - 1, "supprime": copie is None})
    return out


# --- propositions --------------------------------------------------------------------------

_STATUT = {"A": "nouveau", "M": "modifie", "D": "supprime"}


def _faits_de_branche(clone, ref):
    raw = _git(clone, "diff", "--name-status", "--no-renames", "-z",
               "refs/remotes/origin/main...%s" % ref, strip=False)
    parts = raw.split("\0")
    faits = []
    for i in range(0, len(parts) - 1, 2):
        st, rel = parts[i][:1], parts[i + 1]
        if st not in _STATUT or not rel.endswith(".md"):
            continue
        if rel == "MEMORY.md" or rel.startswith("index/"):
            continue
        faits.append({"file": rel, "statut": _STATUT[st]})
    return faits


def propositions(clone):
    try:
        if not _has_ref(clone, "refs/remotes/origin/main"):
            return []
        raw = _git(clone, "for-each-ref", "--no-merged=refs/remotes/origin/main",
                   "--format=%(refname)%1f%(authorname)%1f%(committerdate:iso-strict)",
                   "refs/remotes/origin/promote/")
        out = []
        for line in raw.splitlines():
            ref, auteur, date = (line.split("\x1f") + ["", ""])[:3]
            if not ref:
                continue
            out.append({"branche": ref[len("refs/remotes/origin/"):], "auteur": auteur,
                        "date": date, "faits": _faits_de_branche(clone, ref)})
        out.sort(key=_cle_date, reverse=True)       # instant réel, fuseaux compris
        return out
    except Exception:
        return []


# --- activité ------------------------------------------------------------------------------

def activite(clone, limit=100):
    try:
        entrees = []
        try:
            entrees = [e for e in journal.read(clone, limit=limit)
                       if isinstance(e.get("date"), str)]
        except Exception:
            entrees = []
        ref = _team_ref(clone)
        if ref:
            entrees.extend(_historique(clone, ref, limit))
        entrees.sort(key=_cle_date, reverse=True)
        return entrees[:limit]
    except Exception:
        return []


def _nom_de_fait(chemin):
    """Nom du fait pour un chemin du vault, ou None pour la racine et les index."""
    if not chemin.endswith(".md") or chemin == "MEMORY.md" or chemin.startswith("index/"):
        return None
    if any(part.startswith(".") for part in chemin.split("/")):
        return None
    return os.path.splitext(os.path.basename(chemin))[0]


def _liste_faits(faits, maximum=3):
    if len(faits) <= maximum:
        return ", ".join(faits)
    reste = len(faits) - maximum
    return "%s et %d %s" % (", ".join(faits[:maximum]), reste,
                            "autre" if reste == 1 else "autres")


def _historique(clone, ref, limit):
    """Commits de la branche d'équipe, en phrases lisibles.

    FUS : commit de fusion. PROM : commit arrivé par une fusion (une proposition).
    COMMIT : commit fait directement sur la branche d'équipe (création du vault, etc.).
    Les fusions listent les faits qu'elles apportent par rapport au premier parent."""
    n = str(int(limit))
    directs = set(_git(clone, "rev-list", "--first-parent", "-n", n, ref).split())
    raw = _git(clone, "log", "-n", n, "--diff-merges=first-parent", "--name-only",
               "--format=%x1e%H%x1f%P%x1f%cI%x1f%an%x1f%s", ref, strip=False)
    entrees = []
    for rec in raw.split("\x1e"):
        if not rec.strip():
            continue
        tete, _, fichiers = rec.partition("\n")
        sha, parents, date, auteur, sujet = (tete.split("\x1f") + [""] * 5)[:5]
        faits = []
        for ligne in fichiers.splitlines():
            nom = _nom_de_fait(ligne.strip())
            if nom and nom not in faits:
                faits.append(nom)
        auteur = auteur or "inconnu"
        if len(parents.split()) > 1:
            type_ = "FUS"
            message = "Fusion par %s" % auteur
            if faits:
                message += " : " + _liste_faits(faits)
        elif sha in directs:
            type_ = "COMMIT"
            message = "Commit de %s : %s" % (auteur, sujet)
        else:
            type_ = "PROM"
            message = "Proposition de %s : %s" % (auteur, _liste_faits(faits) if faits else sujet)
        entrees.append({"date": date, "type": type_, "message": message,
                        "auteur": auteur, "faits": faits, "sujet": sujet})
    return entrees


def _cle_date(entree):
    """Instant UTC de l'entrée, pour trier ensemble des dates avec ou sans fuseau."""
    try:
        d = datetime.datetime.fromisoformat(entree["date"])
    except (ValueError, KeyError, TypeError):
        return 0.0
    try:
        return d.timestamp()   # naïf = heure locale, avec fuseau = absolu
    except (OverflowError, OSError, ValueError):
        return 0.0


# --- fraîcheur -----------------------------------------------------------------------------

def fraicheur(clone):
    try:
        today = datetime.date.today()
        facts, _ = bv.collect_facts(clone, include_body=False)
        equipe = [f for f in facts if f["type"] != "user" and not f["local"]]
        a_jour = sum(1 for f in equipe if not stale.is_stale(f["reviewed"], today))
        return {"total": len(equipe), "a_jour": a_jour, "seuil_jours": stale.STALE_DAYS}
    except Exception:
        return {"total": 0, "a_jour": 0, "seuil_jours": stale.STALE_DAYS}


# --- santé, qualité, code disparu ----------------------------------------------------------

_LIB_SH = os.path.join(_HERE, "lib.sh")


def _derniere_synchro(clone):
    """Dernière entrée SYNC du journal (la plus récente), ou None."""
    try:
        for e in journal.read(clone, limit=500):
            if e.get("type") == "SYNC":
                return e
    except Exception:
        pass
    return None


def sante(clone, depots):
    try:
        problemes = []

        def ajoute(p):
            if p and p not in problemes:
                problemes.append(p)

        if not os.path.isdir(os.path.join(clone, ".git")):
            ajoute("clone du vault introuvable ou non versionné (git)")
        for depot in depots or []:
            try:
                r = subprocess.run(
                    [sm_paths.bash_exe(), "-c", 'source "$1"; sm_health_issues "$2" "$3" 0', "_",
                     _LIB_SH, clone, depot],
                    capture_output=True, text=True, timeout=5, errors="replace", encoding="utf-8")
            except (OSError, subprocess.SubprocessError):
                continue
            for ligne in r.stdout.splitlines():
                ajoute(ligne.strip())
        derniere = _derniere_synchro(clone)
        if derniere is not None and derniere.get("ok") is False:
            ajoute("dernière synchro en échec")
        return problemes
    except Exception:
        return []


def qualite(clone):
    """Constats du lint, ou None si le lint n'a pas pu tourner (à ne pas confondre avec « aucun
    constat »)."""
    try:
        return list(lint.lint_vault(clone))
    except Exception:
        return None


CODE_EXT = ("php", "py", "js", "ts", "tsx", "jsx", "vue", "sh", "json", "yml", "yaml", "sql",
            "go", "rb", "java", "kt", "twig", "xml", "css", "html", "md")
_CHEMIN_RE = re.compile(r"`([^`\n]{1,200}\.(?:%s))`" % "|".join(CODE_EXT))
_MAX_CHEMINS_PAR_FAIT = 50


def _chemin_relatif(c):
    """Chemin relatif avec au moins un dossier, sans espace ni caractère de motif. Un nom seul
    (`SKILL.md`) ou un motif (`src/*.php`, `<name>.php`) n'est pas un chemin à vérifier."""
    if not c or c[0] in "/~" or re.match(r"^[A-Za-z]:[\\/]", c):
        return False
    if "/" not in c or any(ch in "*?<>{}[]" for ch in c):
        return False
    return not any(ch.isspace() for ch in c)


def code_disparu(clone, depots):
    try:
        depots = [d for d in (depots or []) if d]
        if not depots:
            return []
        facts, _ = bv.collect_facts(clone, include_body=True)
        out = []
        for f in facts:
            if f["type"] == "user" or f["local"]:
                continue
            vus = []
            for c in _CHEMIN_RE.findall(f.get("body") or ""):
                if c in vus or not _chemin_relatif(c):
                    continue
                vus.append(c)
                if len(vus) >= _MAX_CHEMINS_PAR_FAIT:
                    break
            for c in vus:
                if not any(os.path.exists(os.path.join(d, c)) for d in depots):
                    out.append({"file": f["file"], "chemin": c})
        return out
    except Exception:
        return []


# --- résumé --------------------------------------------------------------------------------

def _pluriel(n, singulier, pluriel):
    return "%d %s" % (n, singulier if n == 1 else pluriel)


def _date_fr(iso):
    try:
        return datetime.date.fromisoformat(iso[:10]).strftime("%d/%m/%Y")
    except (ValueError, TypeError):
        return None


def _ligne(type_, nombre, texte, commande, ecran):
    return {"type": type_, "texte": texte, "nombre": nombre, "commande": commande, "ecran": ecran}


def resume(clone, depots):
    """Résumé de l'accueil. Ne lève jamais : un vault illisible donne un état « problème »."""
    try:
        return _resume(clone, depots)
    except Exception:
        return {"etat": {"niveau": "probleme", "a_faire": 0,
                         "problemes": ["état du vault illisible"]},
                "chiffres": {"faits": 0, "domaines": 0, "brouillons": 0}, "a_faire": [],
                "fraicheur": {"total": 0, "a_jour": 0}, "par_domaine": {}, "synchro": None}


def _resume(clone, depots):
    problemes = sante(clone, depots)
    try:
        facts, _ = bv.collect_facts(clone, include_body=False)
    except Exception:
        facts = []
    equipe = [f for f in facts if f["type"] != "user" and not f["local"]]
    par_domaine = {}
    for f in equipe:
        par_domaine[f["domain"]] = par_domaine.get(f["domain"], 0) + 1
    today = datetime.date.today()
    perimes = sum(1 for f in equipe if stale.is_stale(f["reviewed"], today))
    brou = brouillons(clone)
    cote = mises_de_cote(clone)
    props = propositions(clone)
    qual = qualite(clone)
    if qual is None:
        problemes.append("contrôle de qualité (lint) impossible")
        qual = []
    disparus = code_disparu(clone, depots)

    lignes = []
    n = len(problemes)
    if n:
        lignes.append(_ligne("sante", n, _pluriel(n, "problème de branchement",
                                                  "problèmes de branchement"),
                             "/memory-doctor", "commandes"))
    n = len(brou)
    if n:
        texte = _pluriel(n, "brouillon", "brouillons")
        date = _date_fr(fin_de_session(clone) or "")
        if date:
            texte += " laissé à la fin de ta session du " if n == 1 else \
                " laissés à la fin de ta session du "
            texte += date
        else:
            texte += " à promouvoir"
        lignes.append(_ligne("brouillons", n, texte, "/memory-promote", "brouillons"))
    n = len(cote)
    if n:
        lignes.append(_ligne("mises_de_cote", n, _pluriel(n, "version mise de côté à examiner",
                                                          "versions mises de côté à examiner"),
                             None, "brouillons"))
    n = len(props)
    if n:
        lignes.append(_ligne("propositions", n, _pluriel(n, "proposition à relire",
                                                         "propositions à relire"),
                             "/memory-review", "propositions"))
    if perimes:
        lignes.append(_ligne("a_reverifier", perimes,
                             _pluriel(perimes, "fait à revérifier", "faits à revérifier"),
                             "/memory-refresh", "reverifier"))
    n = len(qual)
    if n:
        lignes.append(_ligne("qualite", n, _pluriel(n, "point de qualité à corriger",
                                                    "points de qualité à corriger"),
                             "/memory-lint", "reverifier"))
    n = len(disparus)
    if n:
        lignes.append(_ligne("code_disparu", n, _pluriel(n, "référence à du code disparu",
                                                         "références à du code disparu"),
                             None, "reverifier"))

    derniere = _derniere_synchro(clone)
    synchro = None
    if derniere is not None:
        synchro = {"date": derniere.get("date"), "ok": derniere.get("ok") is not False}
    niveau = "probleme" if problemes else ("a_faire" if lignes else "sain")
    return {
        "etat": {"niveau": niveau, "a_faire": len(lignes), "problemes": problemes},
        "chiffres": {"faits": len(equipe), "domaines": len(par_domaine), "brouillons": len(brou)},
        "a_faire": lignes,
        "fraicheur": fraicheur(clone),
        "par_domaine": par_domaine,
        "synchro": synchro,
    }
