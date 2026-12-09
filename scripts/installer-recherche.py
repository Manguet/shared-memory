#!/usr/bin/env python3
"""Installe la recherche sémantique de search_memory : fastembed, puis le modèle du plugin.

Linux, macOS et Windows. Utilise l'interpréteur qui lance le script (python3, python ou py),
celui que le serveur MCP du plugin utilisera aussi. Ne fait rien d'autre qu'un pip install et le
téléchargement du modèle (~225 Mo, dans ~/.shared-memory/models).

Usage :
  python3 installer-recherche.py            installe
  python3 installer-recherche.py --a-blanc  montre ce qui serait fait, n'installe rien
"""
import importlib.util
import os
import subprocess
import sys
import sysconfig

_HERE = os.path.dirname(os.path.abspath(__file__))


def _gere_par_systeme():
    """PEP 668 : Python du système qui refuse pip hors environnement virtuel."""
    return os.path.isfile(os.path.join(sysconfig.get_path("stdlib"), "EXTERNALLY-MANAGED"))


def _dans_venv():
    return sys.prefix != sys.base_prefix


def commande_pip(gere_par_systeme, dans_venv, python):
    """Commande pip adaptée au poste. Python géré par le système et hors venv : installation
    dans le dossier utilisateur seulement, sans toucher aux paquets du système."""
    cmd = [python, "-m", "pip", "install"]
    if gere_par_systeme and not dans_venv:
        cmd += ["--user", "--break-system-packages"]
    return cmd + ["fastembed"]


def _precharger_modele():
    sys.path.insert(0, _HERE)
    import embed  # noqa: E402  (module du plugin, à côté de ce script)
    return embed.load_fastembed_embed_fn() is not None


def main(argv):
    a_blanc = "--a-blanc" in argv
    deja = importlib.util.find_spec("fastembed") is not None
    cmd = commande_pip(_gere_par_systeme(), _dans_venv(), sys.executable)
    if deja:
        print("fastembed est déjà installé pour %s." % sys.executable)
    else:
        print("Installation de fastembed : %s" % " ".join(cmd))
    print("Puis téléchargement du modèle du plugin (~225 Mo) dans ~/.shared-memory/models.")
    if a_blanc:
        print("Mode à blanc : rien n'est installé.")
        return 0
    if not deja:
        r = subprocess.run(cmd)
        if r.returncode != 0:
            print("L'installation de fastembed a échoué (code %d)." % r.returncode, file=sys.stderr)
            return 1
        importlib.invalidate_caches()
    if not _precharger_modele():
        print("fastembed est installé mais le modèle n'a pas pu être chargé. "
              "Relance /memory-doctor pour le détail.", file=sys.stderr)
        return 1
    print("Recherche sémantique prête. Relance Claude Code pour qu'elle soit utilisée.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
