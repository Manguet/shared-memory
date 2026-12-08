#!/usr/bin/env bash
# Branche la mémoire native du projet courant sur un vault git partagé.
# Usage: setup-vault.sh [vault-git-url] [clone-path] [project-dir]
# Sans URL (ou URL vide), elle est lue dans le .shared-memory.json du projet (remonte l'arborescence).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "$HERE/lib.sh"

PROJECT_DIR="${3:-${CLAUDE_PROJECT_DIR:-$PWD}}"
VAULT_URL="${1:-}"
if [ -z "$VAULT_URL" ]; then
  VAULT_URL="$(sm_project_vault_decl "$PROJECT_DIR" | cut -f1)"
  [ -n "$VAULT_URL" ] && echo "Vault lu dans .shared-memory.json du projet."
fi
: "${VAULT_URL:?URL du vault git requise (argument, ou .shared-memory.json dans le projet)}"
MEM_ROOT="$(sm_memory_root "$PROJECT_DIR")"     # racine du dépôt git : la mémoire y est rangée
SLUG="$(sm_slug "$MEM_ROOT")"
DEFAULT_CLONE="$HOME/.shared-memory/vaults/$(basename "${VAULT_URL%.git}")"
CLONE_PATH="${2:-$DEFAULT_CLONE}"
MEMORY_DIR="$(sm_memory_dir "$PROJECT_DIR")"

echo "Projet   : $PROJECT_DIR"
echo "Slug     : $SLUG"
echo "Vault    : $VAULT_URL"
echo "Clone    : $CLONE_PATH"
echo "Mémoire  : $MEMORY_DIR"
echo

# 1. Cloner le vault (ou pull s'il existe déjà).
if [ -d "$CLONE_PATH/.git" ]; then
  echo "Vault déjà cloné, pull…"
  git -C "$CLONE_PATH" pull --ff-only || echo "Attention : pull non fast-forward : à régler manuellement"
else
  mkdir -p "$(dirname "$CLONE_PATH")"
  git clone "$VAULT_URL" "$CLONE_PATH"
fi

# 1b. Ignorer localement les faits perso (jamais partagés ; par-machine).
sm_ensure_personal_ignore "$CLONE_PATH"
echo "Faits perso (user_*) ignorés localement (.git/info/exclude)."

# 2. Préparer le parent du dossier mémoire.
mkdir -p "$(dirname "$MEMORY_DIR")"

# 3. Gérer un dossier mémoire existant (ne jamais détruire une mémoire locale).
if [ -L "$MEMORY_DIR" ]; then
  echo "Symlink déjà présent, remplacement."
  rm "$MEMORY_DIR"
elif [ -d "$MEMORY_DIR" ]; then
  BACKUP="$MEMORY_DIR.local-backup-$(date +%Y%m%d-%H%M%S)"
  echo "Attention : Mémoire locale existante → sauvegarde dans : $BACKUP"
  mv "$MEMORY_DIR" "$BACKUP"
  echo "  (Promeus manuellement les faits utiles de cette sauvegarde via /memory-promote.)"
fi

# 4. Créer le symlink mémoire -> clone du vault.
ln -s "$CLONE_PATH" "$MEMORY_DIR"
echo "Symlink créé : $MEMORY_DIR → $CLONE_PATH"

# 5. Enregistrer dans le registre local (JSON, par-machine).
sm_register "$SLUG" "$MEM_ROOT" "$VAULT_URL" "$CLONE_PATH" "$MEMORY_DIR"
echo "Registre mis à jour : $SM_REGISTRY"

echo
echo "Terminé. La mémoire de ce projet est désormais partagée via le vault."
