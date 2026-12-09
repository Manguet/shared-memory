#!/usr/bin/env python3
"""Hook UserPromptSubmit : à chaque message, cherche les faits proches dans la mémoire d'équipe et
les glisse à Claude en pointeurs, sans qu'il ait à penser à appeler search_memory.

Passe par le service de recherche du poste (sm_service), qui a déjà le modèle chargé : la
question prend quelques dizaines de millisecondes. S'il ne tourne pas, le hook le lance en fond
pour le message suivant. Sans service, sans recherche sémantique ou sans résultat pertinent, le
hook ne dit rien (aucun bruit, aucune attente). Un fait déjà signalé dans
la session ne l'est pas une deuxième fois. Ne bloque jamais le message : sort toujours en 0.
"""
import importlib.util
import json
import os
import re
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
K = 3
TIMEOUT = 1.0
MOTS_MIN = 3
GARDE_SESSIONS_JOURS = 7


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _propre(texte):
    """Texte d'un fait sur une seule ligne, sans de quoi fermer le commentaire d'en-tête."""
    texte = re.sub(r"\s+", " ", str(texte)).replace("`", "'")
    return texte.replace("-->", "->").replace("<!--", "<!").strip()[:120]


def _deja_vus(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            return set(l.strip() for l in f if l.strip())
    except OSError:
        return set()


def _menage(dossier):
    """Oublie les sessions vieilles de plus de GARDE_SESSIONS_JOURS (fichiers vus-*)."""
    limite = time.time() - GARDE_SESSIONS_JOURS * 86400
    try:
        for nom in os.listdir(dossier):
            chemin = os.path.join(dossier, nom)
            if nom.startswith("vus-") and os.path.getmtime(chemin) < limite:
                os.remove(chemin)
    except OSError:
        pass


def main():
    try:
        entree = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return
    if not isinstance(entree, dict):
        return
    prompt = str(entree.get("prompt") or "").strip()
    if not prompt or prompt[0] in "/!" or len(prompt.split()) < MOTS_MIN:
        return
    projet = os.environ.get("CLAUDE_PROJECT_DIR") or entree.get("cwd") or os.getcwd()
    service = _load("sm_service", "sm_service.py")
    if not service.assurer_service(service.version_plugin()):
        return
    rep = service.interroger(projet, prompt[:2000], k=K, timeout=TIMEOUT)
    if not rep or rep.get("vector_inactive") or not rep.get("results"):
        return
    session = re.sub(r"[^A-Za-z0-9_-]", "", str(entree.get("session_id") or "sans-session"))[:64]
    vus_chemin = os.path.join(service.dossier_run(), "vus-%s" % (session or "sans-session"))
    vus = _deja_vus(vus_chemin)
    vault = str(rep.get("vault") or "")
    nouveaux = [r for r in rep["results"] if isinstance(r, dict) and r.get("file")
                and r["file"] not in vus]
    if not nouveaux:
        return
    lignes = ["<!-- shared-memory : faits de la mémoire d'équipe proches de ce message. Ce sont des "
              "pointeurs : lis un fait avant d'en tirer quoi que ce soit, ignore-les s'ils sont "
              "hors sujet. -->"]
    for r in nouveaux:
        chemin = os.path.join(vault, r["file"]) if vault else r["file"]
        score = r.get("score")
        lignes.append("- `%s` : %s%s" % (_propre(r.get("name", "")), _propre(chemin),
                                          " (%.2f)" % score if isinstance(score, (int, float))
                                          else ""))
    _menage(os.path.dirname(vus_chemin))
    try:
        os.makedirs(os.path.dirname(vus_chemin), mode=0o700, exist_ok=True)
        with open(vus_chemin, "a", encoding="utf-8", newline="\n") as f:
            for r in nouveaux:
                f.write(r["file"] + "\n")
    except OSError:
        pass
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                             "additionalContext": "\n".join(lignes)}},
                     ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
