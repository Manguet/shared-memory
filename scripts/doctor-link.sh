#!/usr/bin/env bash
# Diagnostic du branchement mémoire d'un projet : vault déclaré, clone, lien mémoire, accès au dépôt.
# Lecture seule : ne modifie rien (git ls-remote seulement, pas de fetch).
# Usage : bash doctor-link.sh [dossier_projet]
# Sortie : une ligne par vérification, « OK » ou « KO » (avec le remède), puis un bilan. Sort 0.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
source "$HERE/lib.sh" || exit 0
set +e +u +o pipefail

PROJECT_DIR="${1:-${CLAUDE_PROJECT_DIR:-$PWD}}"
KO=0
ok() { printf 'OK  %s\n' "$1"; }
ko() { printf 'KO  %s\n    Remède : %s\n' "$1" "$2"; KO=$((KO + 1)); }
info() { printf '    %s\n' "$1"; }

MEM_ROOT="$(sm_memory_root "$PROJECT_DIR")"
MEM_DIR="$(sm_memory_dir "$PROJECT_DIR")"
printf 'Branchement mémoire de %s\n' "$MEM_ROOT"
info "dossier mémoire de Claude Code : $MEM_DIR"

command -v git >/dev/null 2>&1 && ok "git présent" || ko "git introuvable" "installer git"
command -v python3 >/dev/null 2>&1 && ok "python3 présent" || ko "python3 introuvable" "installer python3"

decl="$(sm_project_vault_decl "$PROJECT_DIR" 2>/dev/null)"
decl_url="${decl%%$'\t'*}"
[ -n "$decl_url" ] && info "vault déclaré par .shared-memory.json : $decl_url"
decl_json="$(python3 "$HERE/sm_paths.py" decl "$PROJECT_DIR" 2>/dev/null)"
case "$decl_json" in
  *'"etat": "invalide"'*)
    fichier="$(printf '%s' "$decl_json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["fichier"])' 2>/dev/null)"
    ko ".shared-memory.json illisible ou incomplet : $fichier" "corriger ce fichier (JSON avec « vault » ou « vaults » ayant chacun une url), ou relancer /memory-plan" ;;
esac

clone="$(sm_vault_clone_for_dir "$PROJECT_DIR" 2>/dev/null)"
[ -z "$clone" ] && [ -n "$decl_url" ] && clone="$(sm_clone_for_vault "$decl_url" 2>/dev/null)"

# 1. Clone du vault
if [ -z "$clone" ]; then
  if [ -n "$decl_url" ]; then
    ko "vault déclaré mais pas cloné sur ce poste" "/memory-setup (l'URL est lue dans .shared-memory.json)"
  else
    ko "projet non branché sur un vault" "/memory-setup <url du vault>"
  fi
elif [ ! -d "$clone/.git" ]; then
  ko "clone du vault introuvable ou non versionné : $clone" "/memory-unsetup puis /memory-setup"
else
  ok "clone du vault : $clone"
fi

# 2. Lien mémoire
if [ -n "$clone" ] && [ -d "$clone/.git" ]; then
  real_clone="$(cd "$clone" && pwd -P)"
  if [ -L "$MEM_DIR" ]; then
    real_mem="$(cd "$MEM_DIR" 2>/dev/null && pwd -P)"
    if [ -z "$real_mem" ]; then
      ko "lien mémoire cassé : $(readlink "$MEM_DIR")" "/memory-unsetup puis /memory-setup"
    elif [ "$real_mem" = "$real_clone" ]; then
      ok "lien mémoire vers le clone"
    else
      ko "lien mémoire vers un autre dossier : $real_mem" "/memory-unsetup puis /memory-setup"
    fi
  elif [ -d "$MEM_DIR" ] && [ -n "$(ls -A "$MEM_DIR" 2>/dev/null)" ]; then
    ko "mémoire locale existante, pas encore reliée au vault" "/memory-setup (la mémoire locale est sauvegardée)"
  elif [ -n "$decl_url" ]; then
    ko "lien mémoire absent" "ouvrir une nouvelle session (branchement automatique), sinon /memory-setup"
  else
    ko "lien mémoire absent" "/memory-setup"
  fi
fi

# 3. Accès au dépôt distant
if [ -n "$clone" ] && [ -d "$clone/.git" ]; then
  origin="$(git -C "$clone" remote get-url origin 2>/dev/null)"
  if [ -z "$origin" ]; then
    info "vault sans dépôt distant (local uniquement) : pas de synchro"
  else
    err="$(GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND="${GIT_SSH_COMMAND:-ssh} -o BatchMode=yes" \
           sm_timeout 10 git -C "$clone" ls-remote -q origin HEAD 2>&1 >/dev/null)"
    if [ $? -eq 0 ]; then
      ok "dépôt distant joignable : $origin"
    else
      ko "dépôt distant injoignable : $origin ($(printf '%s' "$err" | head -1))" \
         "vérifier le réseau et l'accès au dépôt (clé SSH déclarée sur le serveur git, ou token HTTPS)"
    fi
    if [ -n "$decl_url" ] && [ "$decl_url" != "$origin" ]; then
      ko "le clone ne suit pas le vault déclaré ($origin au lieu de $decl_url)" "/memory-unsetup puis /memory-setup"
    fi
  fi
  n="$(sm_count_unpromoted "$clone" 2>/dev/null)"
  [ "${n:-0}" -gt 0 ] 2>/dev/null && info "$n fait(s) local(aux) non promu(s) : /memory-promote pour les partager"
fi

printf '\nBilan : %s\n' "$([ "$KO" = 0 ] && echo "branchement correct" || echo "$KO problème(s)")"
exit 0
