#!/usr/bin/env bash
# Helpers communs aux skills shared-memory.
set -euo pipefail

# --- Portabilité Linux, macOS, Windows (Git Bash) ----------------------------------------

# Python en UTF-8 partout : sous Windows il lit et écrit en cp1252 par défaut, et les messages
# (« Mémoire d'équipe ») comme les faits accentués arriveraient abîmés.
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

# Python : `python3` s'il marche, sinon `python` ou `py -3` (Windows, où `python3` est souvent
# absent ou n'est qu'un raccourci vers le Microsoft Store). Les scripts appellent `python3`.
_sm_python_ok() { "$@" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; }
if ! _sm_python_ok python3; then
  if _sm_python_ok python; then
    python3() { python "$@"; }
  elif _sm_python_ok py -3; then
    python3() { py -3 "$@"; }
  fi
fi

# Limite de durée : `timeout` s'il existe (Linux, Git Bash), sinon en bash pur (macOS n'a pas
# `timeout`). Accepte aussi une fonction shell (comme python3 ci-dessus). Code de sortie et sortie
# de la commande conservés. Le garde n'écrit nulle part : `$(sm_timeout ...)` n'attend pas le délai.
sm_timeout() {
  local delai="$1" pid garde rc=0
  shift
  if [ "$(type -t "$1")" = file ] && command -v timeout >/dev/null 2>&1; then
    timeout "$delai" "$@"
    return
  fi
  "$@" &
  pid=$!
  ( sleep "$delai"; kill -TERM "$pid" 2>/dev/null ) >/dev/null 2>&1 &
  garde=$!
  wait "$pid" || rc=$?
  kill "$garde" 2>/dev/null || true
  wait "$garde" 2>/dev/null || true
  return "$rc"
}

# Chemin affiché avec ~ pour le dossier personnel. ${p/#$HOME/\~} laisse le \ sous bash 3.2
# (macOS), d'où cette fonction.
sm_tilde() {
  local p="$1"
  case "$p" in
    "$HOME") printf '~' ;;
    "$HOME"/*) printf '~%s' "${p#"$HOME"}" ;;
    *) printf '%s' "$p" ;;
  esac
}

SM_CONFIG_DIR="${SM_CONFIG_DIR:-$HOME/.config/shared-memory}"
SM_REGISTRY="${SM_REGISTRY:-$SM_CONFIG_DIR/registry.json}"

# Slug projet, tel que dérivé par Claude Code : CHAQUE caractère non alphanumérique -> '-'
# (pas les suites : /x/.cfg -> -x--cfg, vérifié sur Claude Code 2.1.339).
# Ex: /var/www/newnegocian-workspace -> -var-www-newnegocian-workspace
sm_slug() {
  local dir="${1:-$PWD}"
  printf '%s' "$dir" | sed -E 's#[^a-zA-Z0-9]#-#g'
}

# Dossier dont Claude Code dérive la mémoire d'une session lancée dans $1 : la racine du dépôt git
# PRINCIPAL (sous-dossiers et worktrees d'un même dépôt partagent une mémoire), sinon $1 lui-même.
# Constaté sur Claude Code 2.1.339 : session lancée dans <repo>/.test__slug -> mémoire de <repo>,
# alors que la transcription est rangée sous le slug du dossier de lancement.
sm_memory_root() {
  local dir="${1:-$PWD}" common top
  common="$(git -C "$dir" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"   # hors git : set -e
  case "$common" in
    */.git) printf '%s' "${common%/.git}"; return 0 ;;
  esac
  top="$(git -C "$dir" rev-parse --show-toplevel 2>/dev/null || true)"
  printf '%s' "${top:-$dir}"
}

# Dossier mémoire natif de Claude Code pour une session lancée dans $1.
sm_memory_dir() {
  local slug
  slug="$(sm_slug "$(sm_memory_root "${1:-$PWD}")")"
  printf '%s' "$HOME/.claude/projects/$slug/memory"
}

# Problèmes de configuration d'un projet branché (best-effort, lecture seule).
# Args: $1=clone  $2=project_dir  $3=pull_failed(0|1)  $4=dossier mémoire (optionnel, sinon
# sm_memory_dir du projet)
# Imprime un libellé de problème par ligne ; rien si tout va bien. Sort toujours 0.
sm_health_issues() {
  local clone="$1" project_dir="$2" pull_failed="${3:-0}" mem_given="${4:-}"
  command -v git     >/dev/null 2>&1 || printf '%s\n' "git introuvable dans le PATH"
  command -v python3 >/dev/null 2>&1 || printf '%s\n' "python3 introuvable dans le PATH"

  if [ -z "$clone" ] || [ ! -d "$clone/.git" ]; then
    printf '%s\n' "clone du vault introuvable ou non versionné (git)"
  else
    local mem real_mem real_clone
    mem="${mem_given:-$(sm_memory_dir "$project_dir")}"
    if [ ! -e "$mem" ]; then
      printf '%s\n' "lien mémoire absent (projet non câblé)"
    else
      real_mem="$(cd "$mem" 2>/dev/null && pwd -P)"
      real_clone="$(cd "$clone" 2>/dev/null && pwd -P)"
      if [ -z "$real_mem" ] || [ -z "$real_clone" ]; then
        printf '%s\n' "lien mémoire ne pointe pas vers le clone du vault"
      else
        case "$real_mem" in
          "$real_clone"|"$real_clone"/*) : ;;
          *) printf '%s\n' "lien mémoire ne pointe pas vers le clone du vault" ;;
        esac
      fi
    fi
  fi

  if [ "$pull_failed" = "1" ]; then
    printf '%s\n' "échec de la synchro git (pull)"
  fi
  return 0
}

# Ouvre une URL ou un fichier dans le navigateur (mac, WSL2, Linux). Silencieux si aucun
# ouvreur n'est dispo (renvoie 1), l'appelant affiche alors un lien cliquable.
sm_open() {
  local target="$1"
  if grep -qi microsoft /proc/version 2>/dev/null; then
    # WSL2 : seul wslview ouvre le navigateur Windows ; xdg-open n'aide pas.
    command -v wslview >/dev/null 2>&1 && { wslview "$target"; return; }
    return 1
  fi
  if command -v open >/dev/null 2>&1; then
    open "$target"
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$target"
  else
    return 1
  fi
}

# Construit une URL file:// cliquable pour un fichier local (convertit le chemin sous WSL2).
sm_fileurl() {
  local f="$1" w
  if grep -qi microsoft /proc/version 2>/dev/null && command -v wslpath >/dev/null 2>&1; then
    w="$(wslpath -w "$f" 2>/dev/null)"
    if [ -n "$w" ]; then
      w="${w//\\//}"                       # backslashes -> slashes
      case "$w" in
        //*) printf 'file:%s' "$w" ;;      # UNC \\wsl.localhost\... -> file://wsl.localhost/...
        *)   printf 'file:///%s' "$w" ;;   # C:\... -> file:///C:/...
      esac
      return
    fi
  fi
  printf 'file://%s' "$f"
}

# Affiche un lien cliquable (séquence OSC 8) ; les terminaux qui ne la gèrent pas montrent l'URL.
sm_hyperlink() {
  local url="$1" label="${2:-$1}"
  printf '\033]8;;%s\033\\%s\033]8;;\033\\\n' "$url" "$label"
}

# Chemin du clone (vault) pour un slug, lu depuis le registre local.
sm_vault_clone_for_slug() {
  local slug="$1"
  [ -f "$SM_REGISTRY" ] || return 1
  python3 - "$SM_REGISTRY" "$slug" <<'PY'
import json, sys
try:
    reg = json.load(open(sys.argv[1]))
except Exception:
    sys.exit(1)
slug = sys.argv[2]
for p in reg.get("projets", []):
    if p.get("slug") == slug:
        print(p.get("clone", ""))
        break
PY
}

# Chemin du clone pour un dossier de projet. Cherche d'abord par chemin exact (project_dir),
# puis par slug : les skills ne dépendent ainsi pas du calcul du slug (cf. sm_slug).
sm_vault_clone_for_dir() {
  local dir="$1" root
  [ -f "$SM_REGISTRY" ] || return 1
  root="$(sm_memory_root "$dir")"
  python3 - "$SM_REGISTRY" "$dir" "$root" "$(sm_slug "$root")" "$(sm_slug "$dir")" <<'PY'
import json, sys
try:
    reg = json.load(open(sys.argv[1]))
except Exception:
    sys.exit(1)
dirs = [a.rstrip("/") for a in sys.argv[2:4]]
slugs = sys.argv[4:6]
projets = reg.get("projets", [])
for p in projets:
    if (p.get("project_dir") or "").rstrip("/") in dirs:
        print(p.get("clone", "")); sys.exit(0)
for p in projets:
    if p.get("slug") in slugs:
        print(p.get("clone", "")); sys.exit(0)
PY
}

# Clone déjà présent sur ce poste pour une URL de vault (registre, puis emplacement par défaut si
# son remote correspond). Vide si aucun : le premier clone reste un /memory-setup volontaire.
sm_clone_for_vault() {
  local url="$1" def
  if [ -f "$SM_REGISTRY" ]; then
    python3 - "$SM_REGISTRY" "$url" <<'PY' && return 0
import json, os, sys
try:
    reg = json.load(open(sys.argv[1]))
except Exception:
    sys.exit(1)
for p in reg.get("projets", []):
    c = p.get("clone") or ""
    if p.get("vault") == sys.argv[2] and os.path.isdir(os.path.join(c, ".git")):
        print(c); sys.exit(0)
sys.exit(1)
PY
  fi
  def="$HOME/.shared-memory/vaults/$(basename "${url%.git}")"
  if [ -d "$def/.git" ] && [ "$(git -C "$def" remote get-url origin 2>/dev/null)" = "$url" ]; then
    printf '%s\n' "$def"
  fi
}

# URL de vault déclarée par le projet : remonte depuis $1 jusqu'au premier .shared-memory.json
# (fichier committé dans le repo du code, identique sur tous les postes).
sm_project_vault_decl() {
  # Résolution déléguée à sm_paths.py (format simple ou étendu : dossiers, exclus, vault par défaut).
  # Imprime « url<TAB>dossier_du_fichier » si un vault couvre ce dépôt, rien sinon.
  local dir="${1:-$PWD}"
  python3 "$(dirname "${BASH_SOURCE[0]}")/sm_paths.py" decl-tsv "$dir" 2>/dev/null
  return 0
}

# Enregistre (ou remplace, par slug) une entrée du registre local.
# Args: slug project_dir vault clone symlink
sm_register() {
  mkdir -p "$(dirname "$SM_REGISTRY")"
  python3 - "$SM_REGISTRY" "$@" <<'PY'
import json, os, sys
path, slug, proj, vault, clone, symlink = sys.argv[1:7]
reg = {"projets": []}
if os.path.exists(path):
    try:
        reg = json.load(open(path))
    except Exception:
        pass
reg.setdefault("projets", [])
reg["projets"] = [p for p in reg["projets"] if p.get("slug") != slug]
reg["projets"].append({"slug": slug, "project_dir": proj, "vault": vault,
                       "clone": clone, "symlink": symlink})
json.dump(reg, open(path, "w"), indent=2, ensure_ascii=False)
PY
}

# Chemin du symlink mémoire enregistré pour un slug (vide si absent).
sm_symlink_for_slug() {
  local slug="$1"
  [ -f "$SM_REGISTRY" ] || return 1
  python3 - "$SM_REGISTRY" "$slug" <<'PY'
import json, sys
try:
    reg = json.load(open(sys.argv[1]))
except Exception:
    sys.exit(1)
slug = sys.argv[2]
for p in reg.get("projets", []):
    if p.get("slug") == slug:
        print(p.get("symlink", ""))
        break
PY
}

# Liste tous les slugs enregistrés (un par ligne ; vide si pas de registre).
sm_registry_slugs() {
  [ -f "$SM_REGISTRY" ] || return 0
  python3 - "$SM_REGISTRY" <<'PY'
import json, sys
try:
    reg = json.load(open(sys.argv[1]))
except Exception:
    sys.exit(0)
for p in reg.get("projets", []):
    s = p.get("slug")
    if s:
        print(s)
PY
}

# Retire l'entrée de registre d'un slug (idempotent, best-effort).
sm_unregister() {
  local slug="$1"
  [ -f "$SM_REGISTRY" ] || return 0
  python3 - "$SM_REGISTRY" "$slug" <<'PY'
import json, sys
path, slug = sys.argv[1], sys.argv[2]
try:
    reg = json.load(open(path))
except Exception:
    sys.exit(0)
reg["projets"] = [p for p in reg.get("projets", []) if p.get("slug") != slug]
json.dump(reg, open(path, "w"), indent=2, ensure_ascii=False)
PY
}

# Compte les faits .md partageables modifiés/ajoutés/supprimés dans la working copy d'un clone
# (modifs NON COMMITÉES = brouillons étage 1), hors MEMORY.md, index/**, faits perso (user_* ou
# frontmatter type: user) et faits gardés en local (metadata.local: true). Les `feedback` comptent :
# ce sont souvent des conventions d'équipe, et /memory-promote demande « partager ou garder ». Renvoie un entier sur stdout. Best-effort : 0 si
# pas un dépôt git. Utilise `status --porcelain -z` (NUL-séparé, SANS quoting) pour gérer
# correctement les noms accentués / avec espaces / les renommages.
sm_count_unpromoted() {
  local clone="$1" n=0 rec st path type loc _old
  [ -d "$clone" ] || { printf '0'; return 0; }
  while IFS= read -r -d '' rec; do
    st="${rec:0:2}"
    path="${rec:3}"
    case "$st" in R*|C*|*R*|*C*) IFS= read -r -d '' _old ;; esac   # renommage/copie : consomme l'ancien chemin
    case "$path" in *.md) ;; *) continue ;; esac
    case "$path" in
      MEMORY.md|index/*) continue ;;
      user_*|*/user_*) continue ;;
    esac
    type="$(sed -n 's/^[[:space:]]*type:[[:space:]]*//p' "$clone/$path" 2>/dev/null | head -1)"
    case "$type" in user) continue ;; esac
    loc="$(sed -n 's/^[[:space:]]*local:[[:space:]]*//p' "$clone/$path" 2>/dev/null | head -1)"
    case "$loc" in true|True|TRUE) continue ;; esac
    n=$((n + 1))
  done < <(git -C "$clone" status --porcelain -z -uall 2>/dev/null)   # -uall : un domaine neuf liste ses fichiers, pas « dossier/ »
  printf '%s' "$n"
}

# Vrai si la copie de travail de $3 peut céder la place à la version de l'amont $2 sans rien perdre :
# soit c'est un index dérivé (index/**, régénéré par reshard), soit le contenu est identique à l'amont.
_sm_same_as_upstream() {
  local clone="$1" up="$2" rel="$3" local_blob up_blob
  case "$rel" in index/*) return 0 ;; esac
  up_blob="$(git -C "$clone" rev-parse -q --verify "$up:$rel" 2>/dev/null)" || return 1
  local_blob="$(git -C "$clone" hash-object -- "$clone/$rel" 2>/dev/null)" || return 1
  [ "$local_blob" = "$up_blob" ]
}

# Prépare l'avance rapide vers l'amont (@{u}, déjà récupéré par fetch) en retirant les brouillons
# DÉJÀ canoniques. Après /memory-promote puis fusion, les faits promus sont encore dans la working
# copy (non suivis ou modifiés) et bloqueraient `git merge --ff-only`. Seules les copies identiques
# à l'amont, ou les index dérivés, sont retirées : aucune donnée n'est perdue.
# Imprime, un par ligne, les chemins qui bloquent toujours (modifiés localement depuis la promotion).
# Sort toujours 0. Ne fait rien sans amont.
sm_clear_promoted_copies() {
  local clone="$1" up rel head_blob up_blob new_blobs
  up="$(git -C "$clone" rev-parse -q --verify '@{u}' 2>/dev/null)" || return 0
  # Contenus (blobs) arrivés avec l'amont : présents dans @{u}, absents de HEAD.
  new_blobs="$(comm -13 <(git -C "$clone" ls-tree -r HEAD 2>/dev/null | awk '{print $3}' | sort -u) \
                        <(git -C "$clone" ls-tree -r "$up" 2>/dev/null | awk '{print $3}' | sort -u))"

  # 1. Non suivis que l'amont apporte (faits promus puis fusionnés).
  while IFS= read -r -d '' rel; do
    if git -C "$clone" cat-file -e "$up:$rel" 2>/dev/null; then
      if _sm_same_as_upstream "$clone" "$up" "$rel"; then
        rm -f -- "${clone:?}/$rel"
      else
        printf '%s\n' "$rel"
      fi
    else
      # Même contenu arrivé à un AUTRE chemin : le fait a été rangé ou renommé à la promotion
      # (domaine choisi, fichier renommé en <name>.md par reshard). La copie locale est un doublon.
      case "$rel" in *.md) ;; *) continue ;; esac
      [ -n "$new_blobs" ] || continue
      grep -qxF "$(git -C "$clone" hash-object -- "$clone/$rel" 2>/dev/null)" <<<"$new_blobs" && \
        rm -f -- "${clone:?}/$rel"
    fi
  done < <(git -C "$clone" ls-files --others --exclude-standard -z 2>/dev/null)

  # 2. Suivis modifiés ici et changés aussi dans l'amont (édition d'un fait existant, promue).
  while IFS= read -r -d '' rel; do
    head_blob="$(git -C "$clone" rev-parse -q --verify "HEAD:$rel" 2>/dev/null)"
    up_blob="$(git -C "$clone" rev-parse -q --verify "$up:$rel" 2>/dev/null)"
    [ "$head_blob" = "$up_blob" ] && continue          # l'amont n'y touche pas : le brouillon reste
    if [ -f "$clone/$rel" ] && _sm_same_as_upstream "$clone" "$up" "$rel"; then
      git -C "$clone" checkout -q -- "$rel" 2>/dev/null || printf '%s\n' "$rel"
    elif [ ! -e "$clone/$rel" ] && [ -z "$up_blob" ]; then
      git -C "$clone" checkout -q -- "$rel" 2>/dev/null   # supprimé ici et dans l'amont : l'avance rapide le supprimera
    else
      printf '%s\n' "$rel"
    fi
  done < <(git -C "$clone" diff --name-only -z HEAD 2>/dev/null)
  return 0
}

# Met de côté les brouillons qui bloquent l'avance rapide (version locale différente de celle de
# l'équipe) pour que la synchro passe quand même : un seul fait en désaccord ne doit pas priver
# l'auteur de tout le reste. Chaque fichier est copié dans <dest>/<chemin>, la copie est vérifiée,
# puis le fichier est remis comme dans HEAD (retiré s'il est non suivi).
# Args : $1=clone  $2=dossier de destination. Chemins relatifs sur stdin, un par ligne.
# Imprime « chemin<TAB>copie » par fichier mis de côté (« chemin<TAB>- » s'il avait été supprimé
# ici : il est simplement remis). Un fichier dont la copie échoue n'est pas touché : il reste
# bloquant, rien n'est perdu. Sort toujours 0.
sm_set_aside() {
  local clone="$1" dest="$2" rel
  while IFS= read -r rel; do
    [ -n "$rel" ] || continue
    case "$rel" in /*|../*|*/../*) continue ;; esac
    if [ -e "$clone/$rel" ]; then
      mkdir -p "$(dirname "$dest/$rel")" 2>/dev/null && cp -p -- "$clone/$rel" "$dest/$rel" 2>/dev/null \
        && cmp -s -- "$clone/$rel" "$dest/$rel" || continue
      if git -C "$clone" ls-files --error-unmatch -- "$rel" >/dev/null 2>&1; then
        git -C "$clone" checkout -q -- "$rel" 2>/dev/null || continue
      else
        rm -f -- "${clone:?}/$rel"
      fi
      printf '%s\t%s\n' "$rel" "$dest/$rel"
    else
      if git -C "$clone" checkout -q -- "$rel" 2>/dev/null; then
        # Suppression locale remise : on la note pour que la vue la propose (best-effort).
        { mkdir -p "$dest" && printf '%s\n' "$rel" >> "$dest/supprimes.txt"; } 2>/dev/null
        printf '%s\t-\n' "$rel"
      fi
    fi
  done
  return 0
}

# Ignore localement (par-clone, jamais committé) les faits perso d'un clone de vault.
# Ajoute le motif `user_*.md` à .git/info/exclude (idempotent). Best-effort.
# Migration : retire l'ancien motif `feedback_*.md`, qui écartait en silence les `feedback` promus
# (le worktree de /memory-promote partage ce fichier d'exclusion).
sm_ensure_personal_ignore() {
  local clone="$1" excl="$1/.git/info/exclude" pat="user_*.md" tmp
  [ -d "$clone/.git" ] || return 0
  mkdir -p "$(dirname "$excl")"
  if grep -qxF "feedback_*.md" "$excl" 2>/dev/null; then
    tmp="$(grep -vxF "feedback_*.md" "$excl")"
    printf '%s\n' "$tmp" > "$excl"
  fi
  grep -qxF "$pat" "$excl" 2>/dev/null || printf '%s\n' "$pat" >> "$excl"
}
