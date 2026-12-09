#!/usr/bin/env bash
# Lance (ou réutilise) la vue locale de la mémoire pour le projet courant et affiche son lien.
# Le serveur propose tous les vaults du projet. Il n'ouvre jamais de navigateur.
# Usage:
#   view.sh [vault-dir]            lance la vue, affiche le lien
#   view.sh --build-only [vault]   rien à régénérer (le serveur lit le vault à chaque requête)
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "$HERE/lib.sh"

BUILD_ONLY=0
if [ "${1:-}" = "--build-only" ]; then BUILD_ONLY=1; shift; fi

PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$PWD}"
SLUG="$(sm_slug "$PROJECT_DIR")"

VAULT="${1:-}"
if [ -z "$VAULT" ]; then
  VAULT="$(sm_vault_clone_for_slug "$SLUG" || true)"
fi
if [ -z "$VAULT" ] || [ ! -d "$VAULT" ]; then
  # Fallback : résoudre le symlink du dossier mémoire.
  MEM="$(sm_memory_dir "$PROJECT_DIR")"
  if [ -e "$MEM" ]; then VAULT="$(cd "$MEM" && pwd -P)"; fi
fi
[ -d "$VAULT" ] || { echo "Vault introuvable. Lance d'abord /memory-setup."; exit 1; }

# Mode normal : récupère les faits arrivés entre-temps (best-effort, ne clobbe rien), comme le hook
# de démarrage. Seul un fetch en échec vaut une synchro en échec. Sans amont : rien à synchroniser,
# rien n'est inscrit. Délais bornés et aucune invite : le lancement n'est jamais bloqué.
sync_journal() {
  sm_timeout 5 python3 "$HERE/journal.py" ajouter "$VAULT" SYNC "$@" >/dev/null 2>&1 || true
}
avance_rapide() { sm_timeout 5 git -C "$VAULT" merge -q --ff-only '@{u}' >/dev/null 2>&1; }
if [ "$BUILD_ONLY" = 0 ] && [ -d "$VAULT/.git" ] \
   && git -C "$VAULT" rev-parse -q --verify '@{u}' >/dev/null 2>&1; then
  if GIT_TERMINAL_PROMPT=0 sm_timeout 5 git -C "$VAULT" fetch -q >/dev/null 2>&1; then
    # Faits promus puis fusionnés encore en brouillon ici : les copies identiques à la version de
    # l'équipe sont retirées (comme le hook), puis l'avance rapide est retentée.
    if avance_rapide || { sm_clear_promoted_copies "$VAULT" >/dev/null 2>&1 || true; avance_rapide; }; then
      sync_journal "au lancement de la vue" --ok
    else
      # Brouillons différents de la version de l'équipe : le hook de démarrage les met de côté.
      # Le dépôt a répondu, ce n'est pas un échec de synchro.
      sync_journal "au lancement de la vue, avance rapide en attente (brouillons différents de la version de l'équipe)"
    fi
  else
    sync_journal "au lancement de la vue, le dépôt de l'équipe n'a pas répondu" --ko
  fi
fi

ASSETS="$HERE/../assets/viewer"
STATE="${TMPDIR:-/tmp}/shared-memory-serve-$SLUG.port"

# Le serveur lit le vault à chaque requête : rien à « régénérer », recharger l'onglet suffit.
if [ "$BUILD_ONLY" = 1 ]; then
  echo "Viewer servi : recharge l'onglet (F5) pour voir les changements."
  exit 0
fi

# Fichier d'état : « pid:port:version du plugin ». Un serveur d'une autre version (ou d'une
# version qui ne l'inscrivait pas) sert d'anciens fichiers : il est arrêté puis relancé.
VERSION="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["version"])' \
  "$HERE/../.claude-plugin/plugin.json" 2>/dev/null || true)"
etat_pid() { cut -d: -f1 "$STATE" 2>/dev/null; }
# Vrai si le PID est bien le serveur de la vue de CE projet : on n'arrête ni ne réutilise jamais
# un autre processus (PID réattribué après un redémarrage, autre projet).
est_serveur_vue() {
  local args
  args="$(ps -ww -o args= -p "$1" 2>/dev/null)" || return 1
  grep -q 'serve-viewer\.py' <<<"$args" && grep -qF -- "$PROJECT_DIR" <<<"$args"
}
alive() { [ -f "$STATE" ] && kill -0 "$(etat_pid)" 2>/dev/null && est_serveur_vue "$(etat_pid)"; }
# Sortie du serveur, gardée pour expliquer un échec au démarrage.
LOG="${STATE%.port}.log"

if alive && [ "$(cut -d: -f3 "$STATE" 2>/dev/null)" != "$VERSION" ]; then
  ancien="$(etat_pid)"
  if est_serveur_vue "$ancien"; then
    kill "$ancien" 2>/dev/null || true
    for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$ancien" 2>/dev/null || break; sleep 0.2; done
  fi
  rm -f "$STATE"
fi

# Réutilise un serveur déjà lancé pour ce vault, sinon en démarre un (port libre choisi par l'OS).
if ! alive; then
  PORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')"
  nohup python3 "$HERE/serve-viewer.py" --projet "$PROJECT_DIR" "$ASSETS" "$PORT" >"$LOG" 2>&1 &
  echo "$!:$PORT:$VERSION" > "$STATE"
  sleep 1
  if ! alive; then
    rm -f "$STATE"
    echo "La vue n'a pas pu démarrer (aucun vault branché sur ce projet ?). Lance /memory-setup."
    if [ -s "$LOG" ]; then
      echo "Message du serveur :"
      tail -n 5 "$LOG"
    fi
    exit 1
  fi
fi
PORT="$(cut -d: -f2 "$STATE")"

echo "Vault : $VAULT"
echo "LIEN À COMMUNIQUER (clique pour ouvrir) : http://127.0.0.1:$PORT/"
