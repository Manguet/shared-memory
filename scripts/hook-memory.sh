#!/usr/bin/env bash
# Hook mémoire shared-memory : synchro au démarrage + rappel visible + rappel de promotion.
# Usage : hook-memory.sh start|end
# BEST-EFFORT : ne bloque jamais la session, silencieux en cas d'échec, sort toujours 0.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
source "$HERE/lib.sh" 2>/dev/null || exit 0
set +e +u +o pipefail            # relâche le set -euo de lib.sh : un hook ne doit jamais aborter

MODE="${1:-start}"
# Repère visible : entre accents graves, Claude Code l'affiche dans la couleur du code de son thème.
TAG='`[shared-memory]`'
# Essai : SHARED_MEMORY_SYSTEM_MESSAGE=1 fait afficher le rappel par Claude Code lui-même
# (champ systemMessage du JSON de hook) au lieu de demander à Claude de le recopier.
SYSMSG="${SHARED_MEMORY_SYSTEM_MESSAGE:-0}"
PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$PWD}"

# Dossier mémoire de cette session : celui de la racine du dépôt git principal (cf. sm_memory_root).
# transcript_path ne convient PAS : la transcription est rangée par dossier de lancement.
MEM_ROOT="$(sm_memory_root "$PROJECT_DIR")"
MEM_DIR="$(sm_memory_dir "$PROJECT_DIR")"
SLUG="$(sm_slug "$MEM_ROOT")"

clone="$(sm_vault_clone_for_dir "$PROJECT_DIR" 2>/dev/null)"
notice=""

# Journal des événements (~/.shared-memory/journal, lu par la vue locale). Best-effort : jamais
# bloquant, jamais bavard. Usage : journal_add <clone> <TYPE> <message> [--ok|--ko]
journal_add() { sm_timeout 5 python3 "$HERE/journal.py" ajouter "$@" >/dev/null 2>&1; return 0; }
# Nom affichable d'un dossier dans le journal : « ~ » pour $HOME, sinon son seul nom, jamais un
# chemin absolu (le journal est lu par la vue).
nom_dossier() { if [ "$1" = "$HOME" ]; then printf '~'; else basename -- "$1"; fi; }

# ---------- Branchement automatique (SessionStart) ----------
# Le projet déclare son vault dans un .shared-memory.json committé (même fichier sur tous les
# postes, quel que soit l'endroit où le projet est installé). Si un clone de ce vault existe déjà
# sur ce poste et que le dossier mémoire de cette session est vide, on branche sans rien demander :
# rien ne peut être perdu. Sinon on se contente de suggérer /memory-setup.
if [ "$MODE" = "start" ]; then
  decl="$(sm_project_vault_decl "$PROJECT_DIR" 2>/dev/null)"
  decl_url="${decl%%$'\t'*}"
  if [ -n "$decl_url" ]; then
    [ -n "$clone" ] && [ -d "$clone" ] || clone="$(sm_clone_for_vault "$decl_url" 2>/dev/null)"
    mem_real="$(cd "$MEM_DIR" 2>/dev/null && pwd -P)"
    clone_real="$(cd "$clone" 2>/dev/null && pwd -P)"
    if [ -z "$clone" ] || [ ! -d "$clone" ]; then
      printf '%s\n' "${TAG} Au début de ta toute première réponse de cette session, affiche tel quel à l'utilisateur (accents graves compris) :"
      printf '%s\n' "${TAG} Ce projet partage sa mémoire d'équipe (${decl_url}), pas encore clonée sur ce poste. Lance /memory-setup."
      exit 0
    elif [ -n "$mem_real" ] && [ "$mem_real" = "$clone_real" ]; then
      :                                                    # déjà branché
    elif [ ! -e "$MEM_DIR" ] || { [ -d "$MEM_DIR" ] && [ ! -L "$MEM_DIR" ] && [ -z "$(ls -A "$MEM_DIR" 2>/dev/null)" ]; }; then
      mkdir -p "$(dirname "$MEM_DIR")" && { [ ! -d "$MEM_DIR" ] || rmdir "$MEM_DIR"; } && \
        ln -s "$clone" "$MEM_DIR" && \
        sm_register "$SLUG" "$MEM_ROOT" "$decl_url" "$clone" "$MEM_DIR" 2>/dev/null && \
        notice="${TAG} Mémoire d'équipe branchée automatiquement pour ce dépôt." && \
        journal_add "$clone" BRANCH "Mémoire branchée automatiquement pour $(nom_dossier "$MEM_ROOT")"
    else
      printf '%s\n' "${TAG} Au début de ta toute première réponse de cette session, affiche tel quel à l'utilisateur (accents graves compris) :"
      printf '%s\n' "${TAG} Ce projet partage sa mémoire d'équipe, mais ce dépôt a déjà une mémoire locale. Lance /memory-setup (elle sera sauvegardée, rien n'est perdu)."
      exit 0
    fi
  elif [ -z "$clone" ]; then
    # Aucun vault déclaré ni branché : première fois dans ce projet ? On propose un découpage, une
    # seule fois par racine (« plus tard » est noté sur le poste). L'analyse se fait dans /memory-plan.
    check="$(sm_timeout 5 python3 "$HERE/sm_paths.py" start-check "$PROJECT_DIR" 2>/dev/null)"
    champ() { printf '%s' "$check" | python3 -c 'import json,sys; print(json.load(sys.stdin).get(sys.argv[1], ""))' "$1" 2>/dev/null; }
    case "$check" in
      *'"action": "invalide"'*)
        fichier="$(champ fichier)"
        if [ -n "$fichier" ]; then
          printf '%s\n' "${TAG} Au début de ta toute première réponse de cette session, affiche tel quel à l'utilisateur (accents graves compris) :"
          printf '%s\n' "${TAG} Le fichier de découpage de ce projet ($(sm_tilde "$fichier")) est illisible ou incomplet. Lance /memory-doctor."
          exit 0
        fi ;;
      *'"action": "proposer"'*)
        racine="$(champ racine)"
        if [ -n "$racine" ]; then
          printf '%s\n' "${TAG} Au début de ta toute première réponse de cette session, affiche tel quel à l'utilisateur (accents graves compris) :"
          case "$check" in
            *'"brouillon": true'*)
              printf '%s\n' "${TAG} Découpage en attente des URL des vaults pour ce projet ($(sm_tilde "$racine")). Lance /memory-plan pour le reprendre, ou réponds « plus tard »." ;;
            *)
              printf '%s\n' "${TAG} Pas encore de mémoire d'équipe pour ce projet ($(sm_tilde "$racine")). Lance /memory-plan pour une proposition de découpage, ou réponds « plus tard »." ;;
          esac
          printf '%s\n' "<!-- Si l'utilisateur répond « plus tard », lance : python3 $(printf '%q' "$HERE/sm_paths.py") reporter $(printf '%q' "$racine") (la question ne sera plus posée pour ce projet). -->"
          exit 0
        fi ;;
    esac
  fi
fi

[ -n "$clone" ] && [ -d "$clone" ] || exit 0
sm_ensure_personal_ignore "$clone" 2>/dev/null     # idempotent, migre aussi l'ancien motif feedback_*

# Fin de session notée sur le poste : Claude Code n'affiche pas la sortie de SessionEnd, le
# démarrage suivant dit donc lui-même que des brouillons ont été laissés.
fin_file="$HOME/.shared-memory/fin-de-session/$(sm_slug "$clone")"

# ---------- SessionEnd : noter les brouillons laissés (rien d'affiché) ----------
if [ "$MODE" = "end" ]; then
  unpromoted="$(sm_count_unpromoted "$clone")"
  if [ "${unpromoted:-0}" -gt 0 ] 2>/dev/null; then
    mkdir -p "$(dirname "$fin_file")" && printf '%s\t%s\n' "$(date +%Y-%m-%d)" "$unpromoted" > "$fin_file"
    journal_add "$clone" BROU "${unpromoted} brouillon(s) laissé(s) à la fin de session"
  else
    rm -f "$fin_file"
  fi
  exit 0
fi

# ---------- SessionStart : synchro + rappel visible ----------
pull_failed=0
has_remote=0
ahead=0
blocked=""
aside=""
sync_msg=""
sync_ok=1
head_before="$(git -C "$clone" rev-parse -q --verify HEAD 2>/dev/null)"
# Claude Code ajoute une ligne par fait dans MEMORY.md en mémorisant. On les retire (le fait garde
# son contenu et sa description) : la carte reste bornée et ne bloque pas la synchro.
sm_timeout 5 python3 "$HERE/memory-hygiene.py" strip-pointers "$clone" >/dev/null 2>&1
if git -C "$clone" remote get-url origin >/dev/null 2>&1; then     # ne synchronise / compte l'amont QUE si un remote existe
  has_remote=1
  if GIT_TERMINAL_PROMPT=0 sm_timeout 5 git -C "$clone" fetch --prune -q origin >/dev/null 2>&1; then
    # Les faits promus puis fusionnés sont encore en brouillon ici. On retire les copies identiques
    # au canonique, sinon l'avance rapide échoue. `blocked` = faits modifiés depuis leur promotion.
    blocked="$(sm_clear_promoted_copies "$clone" 2>/dev/null)"
    # Ce qui bloque encore = une version locale différente de celle de l'équipe. On la met de
    # côté (copie vérifiée) pour que la synchro passe, et on le dit à l'utilisateur.
    if [ -n "$blocked" ]; then
      aside_dir="$HOME/.shared-memory/conflits/$(basename "$clone")/$(date +%Y-%m-%d_%H%M%S)"
      aside="$(printf '%s\n' "$blocked" | sm_set_aside "$clone" "$aside_dir" 2>/dev/null)"
      blocked="$(comm -23 <(printf '%s\n' "$blocked" | sort) <(printf '%s\n' "$aside" | cut -f1 | sort) | grep .)"
    fi
    if git -C "$clone" rev-parse -q --verify '@{u}' >/dev/null 2>&1; then
      sm_timeout 5 git -C "$clone" merge -q --ff-only '@{u}' >/dev/null 2>&1 || { pull_failed=1; sync_msg="Synchro impossible : l'avance rapide vers la version de l'équipe a échoué"; }
    fi
  else
    pull_failed=1
    sync_msg="Synchro impossible : le dépôt de l'équipe n'a pas répondu"
  fi
  if [ -z "$sync_msg" ]; then
    # Faits arrivés avec la synchro : fichiers .md ajoutés, modifiés ou renommés (hors carte et index).
    nb_recus="$(git -C "$clone" diff --name-only --diff-filter=AMR "${head_before:-HEAD}" HEAD 2>/dev/null \
      | grep '\.md$' | grep -vE '^(MEMORY\.md|index/)' | grep -c .)"
    if [ "${nb_recus:-0}" -gt 0 ] 2>/dev/null; then sync_msg="${nb_recus} fait(s) reçu(s) de l'équipe"; else sync_msg="Mémoire à jour, rien de nouveau"; fi
  else
    sync_ok=0
  fi
  journal_add "$clone" SYNC "$sync_msg" "$([ "$sync_ok" = 1 ] && printf %s --ok || printf %s --ko)"
  ahead="$(git -C "$clone" rev-list --count HEAD..origin/HEAD 2>/dev/null || printf 0)"
  # Échec expliqué par des faits identifiés : message précis plutôt que le renvoi générique vers /doctor.
  [ "$pull_failed" = "1" ] && [ -n "$blocked" ] && pull_failed=0
fi

# Index et domaines de la carte régénérés : ceux reçus ignorent les brouillons locaux, et le
# nettoyage a retiré les lignes de domaine locales (reshard les remet, sans toucher au reste).
sm_timeout 5 python3 "$HERE/reshard.py" "$clone" >/dev/null 2>&1
unpromoted="$(sm_count_unpromoted "$clone")"     # APRÈS la synchro : les faits promus et fusionnés ne comptent plus
summary="$(sm_timeout 5 python3 "$HERE/digest.py" --summary "$clone" 2>/dev/null)"
digest="$(sm_timeout 5 python3 "$HERE/digest.py" "$clone" 2>/dev/null)"
issues="$(sm_health_issues "$clone" "$PROJECT_DIR" "$pull_failed" "$MEM_DIR" 2>/dev/null)"

# Rappel compact (ce que l'utilisateur verra).
recall=""
[ -n "$notice" ] && recall+="${notice}"$'\n'
[ -n "$summary" ] && recall+="${TAG} Mémoire d'équipe : **${summary}**"$'\n'
status="${unpromoted:-0} non promu"
[ "$has_remote" = "1" ] && status="${ahead:-0} à récupérer, ${status}"   # « à récupérer » n'a de sens qu'avec un remote
recall+="${TAG} **${status}**."
fin_date=""
[ "${unpromoted:-0}" -gt 0 ] 2>/dev/null && [ -f "$fin_file" ] && \
  fin_date="$(cut -f1 "$fin_file" 2>/dev/null | sed -n 's/^\([0-9]\{4\}\)-\([0-9]\{2\}\)-\([0-9]\{2\}\)$/\3\/\2\/\1/p')"
if [ -n "$fin_date" ]; then
  recall+=" Faits laissés en brouillon à la fin de ta session du ${fin_date} : lance /memory-promote pour les partager."
elif [ "${unpromoted:-0}" -gt 0 ] 2>/dev/null; then
  recall+=" Pense à /memory-promote avant de fermer."
fi
if [ -n "$aside" ]; then
  nb_aside="$(printf '%s\n' "$aside" | grep -c .)"
  liste_aside="$(printf '%s\n' "$aside" | cut -f1 | paste -sd ',' - | sed 's/,/, /g')"
  recall+=$'\n'"${TAG} Attention, ta version de ${nb_aside} fait(s) différait de celle de l'équipe (${liste_aside}). Elle est mise de côté dans $(sm_tilde "$aside_dir"), ta mémoire suit maintenant la version de l'équipe. Pour comparer et garder la bonne, demande « compare mes versions mises de côté »."
fi
if [ -n "$blocked" ]; then
  nb_blocked="$(printf '%s\n' "$blocked" | grep -c .)"
  liste="$(printf '%s\n' "$blocked" | paste -sd ',' - | sed 's/,/, /g')"
  recall+=$'\n'"${TAG} Attention, synchro bloquée : ${nb_blocked} fait(s) modifié(s) ici depuis leur promotion (${liste}). Compare-les à la version de l'équipe (git diff @{u} dans le vault) et garde la bonne."
fi
if [ -n "$issues" ]; then
  # On nomme le problème tout de suite, /memory-doctor donne le détail et le remède.
  # (Pas /doctor : c'est le diagnostic de Claude Code, il ne connaît pas le vault.)
  probleme="$(printf '%s\n' "$issues" | paste -sd ',' - | sed 's/,/, /g')"
  recall+=$'\n'"${TAG} Attention, souci de configuration : ${probleme}. Lance /memory-doctor."
fi
# Recherche sémantique de search_memory : sans fastembed, l'outil retombe sur le grep et Claude lit
# plus d'index pour trouver un fait. find_spec ne charge pas le module (rapide).
if ! sm_timeout 5 python3 -c 'import importlib.util, sys; sys.exit(0 if importlib.util.find_spec("fastembed") else 1)' >/dev/null 2>&1; then
  recall+=$'\n'"${TAG} Recherche sémantique inactive (fastembed absent) : la recherche dans la mémoire retombe sur le grep et coûte plus de tokens. Lance /memory-doctor pour l'installer."
fi

if [ -n "$aside" ]; then
  digest+=$'\n\n'"<!-- Versions mises de côté à la synchro (pour comparer si l'utilisateur le demande) -->"
  while IFS=$'\t' read -r rel copie; do
    [ -n "$rel" ] || continue
    if [ "$copie" = "-" ]; then
      digest+=$'\n'"- ${rel} : supprimé localement, remis dans la version de l'équipe (${clone}/${rel})."
    else
      digest+=$'\n'"- ${rel} : version de l'utilisateur ${copie}, version de l'équipe ${clone}/${rel}."
    fi
  done <<<"$aside"
  digest+=$'\n'"Pour comparer, montre les différences de contenu. Si l'utilisateur garde sa version, recopie-la à la place de celle de l'équipe : elle redevient un brouillon, à proposer par /memory-promote. Sinon, la copie mise de côté peut être supprimée."
fi

if [ -n "$aside" ]; then
  while IFS=$'\t' read -r rel copie; do
    [ -n "$rel" ] || continue
    if [ "$copie" = "-" ]; then
      journal_add "$clone" COTE "${rel} : supprimé localement, remis dans la version de l'équipe"
    else
      journal_add "$clone" COTE "${rel} : ta version est mise de côté, la mémoire suit l'équipe"
    fi
  done <<<"$aside"
fi
sm_timeout 5 python3 "$HERE/journal.py" raccourcir "$clone" >/dev/null 2>&1     # seul le démarrage raccourcit

rules="<!-- Règles de lecture et d'écriture de la mémoire (vault d'équipe) -->
- Pour trouver un fait, appelle l'outil search_memory avant d'ouvrir l'index ou les faits, puis lis seulement les faits qu'il pointe. N'ouvre l'index que s'il ne renvoie rien de pertinent.
- Fait partageable (project, reference, feedback) : écris-le dans <domaine>/<name>.md, en réutilisant un domaine existant de préférence.
- Fait perso (user) : user_<name>.md à la racine, avec metadata.local: true.
- Ne modifie jamais MEMORY.md ni index/ : la carte des domaines et les index sont gérés par l'outil.
- Quand tu cites à l'utilisateur un fait de cette mémoire, signale-le : écris \`[shared-memory]\` (entre accents graves) en tête du passage, ou le nom du fait entre accents graves.
- Sépare les faits d'équipe des faits perso (type user ou metadata.local: true). Ne compte jamais les faits perso comme mémoire d'équipe."

if [ "$SYSMSG" = "1" ]; then
  # Claude Code affiche systemMessage tel quel. Le digest et les règles vont en contexte silencieux.
  ctx="<!-- Rappel déjà affiché à l'utilisateur par le hook (ne le réaffiche pas) -->"$'\n'"$recall"
  [ -n "$digest" ] && ctx+=$'\n\n'"<!-- Contexte mémoire d'équipe -->"$'\n'"$digest"
  ctx+=$'\n\n'"$rules"
  RECALL="${recall//\*\*/}" CTX="$ctx" python3 -c '
import json, os
print(json.dumps({"systemMessage": os.environ["RECALL"].replace("`", ""),
                  "hookSpecificOutput": {"hookEventName": "SessionStart",
                                         "additionalContext": os.environ["CTX"]}}, ensure_ascii=False))
' 2>/dev/null && exit 0
fi

# Instruction au modèle : afficher le rappel à l'utilisateur, puis le digest en contexte silencieux.
printf '%s\n' "${TAG} Au début de ta toute première réponse de cette session, affiche tel quel à l'utilisateur le rappel ci-dessous (accents graves et gras compris), puis réponds normalement :"
printf '%s\n' "$recall"

if [ -n "$digest" ]; then
  printf '\n%s\n' "<!-- Contexte mémoire d'équipe (pour ton usage : ne le réaffiche pas, il est déjà résumé ci-dessus) -->"
  printf '%s\n' "$digest"
fi

# Ta mémoire est ce vault partagé : sa structure diffère de la mémoire native (carte de domaines).
printf '\n%s\n' "$rules"
exit 0
