---
name: memory-review
description: This skill should be used when the user asks to "valider la mémoire", "relire les propositions de mémoire", "fusionner une branche mémoire", "review memory", "valider une proposition", or "/memory-review". It reviews proposed memory branches in the vault with git (diff against main) and, once approved, merges them into main, using git only (no GitHub or GitLab CLI).
argument-hint: "[nom-de-branche]"
allowed-tools: Bash, Read
version: 0.2.0
---

# memory-review : Valider les propositions de mémoire (git seul)

**Repère visible.** Ta première ligne affichée à l'utilisateur est `` `[shared-memory]` /memory-review : démarrage. `` et ta dernière `` `[shared-memory]` /memory-review : terminé. ``, suivie d'une phrase de bilan. Garde les accents graves autour de `[shared-memory]` : Claude Code l'affiche alors en couleur. Préfixe de la même façon chaque question de confirmation, et mets en gras ce qui vient de la mémoire (noms et nombres de faits). Pas d'emoji ni de tiret cadratin dans ce que tu affiches.

Relit les **branches de proposition** (`promote/…`) poussées sur le vault, montre leur diff
par rapport à `main`, et, une fois approuvées, les **fusionne dans `main`**. Tout en **git**,
sans `gh`. La mémoire canonique ne change que par cette revue
(voir `${CLAUDE_PLUGIN_ROOT}/skills/memory-promote/references/governance.md`).

## Pré-requis

- `git` authentifié avec accès en **écriture** sur `main` du vault (rôle référent).

## Procédure

1. **Localiser le clone du vault** :

   ```bash
   bash -c 'source "${CLAUDE_PLUGIN_ROOT}/scripts/lib.sh"; sm_vault_clone_for_dir "${CLAUDE_PROJECT_DIR:-$PWD}"'
   ```

2. **Récupérer et lister les propositions** :

   ```bash
   git -C "<clone>" fetch --prune origin
   git -C "<clone>" branch -r --list 'origin/promote/*'
   ```

3. **Afficher le diff** de la branche choisie vs `main` (faits markdown, lisibles) :

   ```bash
   git -C "<clone>" diff origin/main...origin/<branche>
   ```

   Lire chaque fait et, si besoin, le **confronter au code actuel** pour juger s'il est vrai
   et non contradictoire avec le canonique.

   **Vérifier les domaines** (→ `${CLAUDE_PLUGIN_ROOT}/docs/domain-convention.md`) : si la
   proposition crée un **nouveau domaine** (dossier `<domaine>/` + `index/<domaine>.md` + ligne
   dans la carte), s'assurer qu'il ne **double pas** un domaine proche existant (`mailing` vs
   `emails`), sinon demander à l'auteur de **fusionner/renommer**. Valider aussi tout
   **découpage** de domaine proposé (sous-domaines).
   Les sous-index sont **compacts** (une ligne par fait) et peuvent être **scindés** en
   `index/<domaine>/<sous>.md` quand ils débordent ~150 lignes : valider que le découpage proposé
   est cohérent et que les pointeurs restent relatifs à la racine du vault.

4. **Décision** :
   - **Approuver et fusionner**, dans une **copie propre et temporaire** de `main` (worktree). On
     ne fusionne jamais dans le clone lui-même : c'est la mémoire de travail du référent, ses
     brouillons et ses index régénérés y feraient échouer la fusion.

     ```bash
     tmp="$(mktemp -d)" && rmdir "$tmp"
     git -C "<clone>" fetch --prune origin
     git -C "<clone>" worktree add --detach "$tmp" origin/main
     git -C "$tmp" merge --no-ff origin/<branche> -m "memory: <résumé>"
     ```

     **Si `git merge` signale un conflit**, lancer l'outil de résolution sur la copie :

     ```bash
     python3 "${CLAUDE_PLUGIN_ROOT}/scripts/resolve-conflicts.py" "$tmp"
     ```

     - **Sortie 0** : seuls des éléments générés étaient en conflit (`index/**`, ou lignes de
       domaine de la carte quand deux auteurs ont chacun créé un domaine). Ils sont résolus et
       stagés. Finaliser : `git -C "$tmp" commit -m "memory: <résumé>"`.
     - **Sortie 1** : de vrais conflits restent (un même fait modifié des deux côtés, ou une
       carte retouchée à la main). Montrer les deux versions au référent, écrire celle qu'il
       choisit dans `$tmp`, `git -C "$tmp" add <fichier>`, puis **relancer** l'outil.
     - **Sortie 2** : erreur git (chemin invalide, ou git a échoué) : vérifier les chemins.
     - **Échappatoire** : `git -C "$tmp" merge --abort`, puis supprimer la copie (dernière
       commande ci-dessous). Rien n'est poussé, la branche `promote/*` reste intacte.

     **Lint du résultat avant de pousser** : il voit ce que chaque proposition seule ne voyait pas,
     par exemple deux auteurs qui ont créé un fait de même `name` dans deux domaines.

     ```bash
     python3 "${CLAUDE_PLUGIN_ROOT}/scripts/lint.py" "$tmp"
     ```

     S'il signale des **erreurs** (`duplicate_name` surtout), les montrer et demander au
     référent s'il pousse quand même ou s'il demande une correction à l'auteur. Les
     avertissements sont informatifs.

     Puis pousser et nettoyer :

     ```bash
     git -C "$tmp" push origin HEAD:main
     git -C "<clone>" push origin --delete <branche>     # nettoyage de la branche
     git -C "<clone>" worktree remove --force "$tmp" && git -C "<clone>" worktree prune
     ```

     Si le push est refusé parce que `main` a bougé entre-temps, supprimer la copie et
     recommencer l'étape 4 depuis le début. La mémoire du référent lui-même se met à jour au
     prochain démarrage de session, comme pour tout le monde.

   - **Refuser / demander des corrections** : ne pas fusionner ; communiquer à l'auteur le
     fait à corriger, il relancera `/memory-promote`.

## Points d'attention

- **Ne pas valider sa propre proposition** : le référent ≠ l'auteur.
- **Cohérence des domaines** : la carte `MEMORY.md` ne liste que des domaines (jamais un fait par
  ligne) ; chaque sous-index `index/<domaine>.md` reste sous ~150 lignes.
- **`main` protégée** : seuls les référents poussent sur `main` (GitLab : *Protected branches*,
  push réservé aux Maintainers, GitHub : *Restrict who can push to matching branches*). Les autres
  ne poussent que des `promote/*`.

## Prochaine étape (guider l'utilisateur)

Après une fusion, indiquer mot pour mot : « C'est canonique. Chacun, toi compris, récupérera ce
fait au prochain démarrage de session. »

## Ressources

- **`${CLAUDE_PLUGIN_ROOT}/docs/domain-convention.md`** : domaines, sous-index, carte, seuil.
- **`${CLAUDE_PLUGIN_ROOT}/skills/memory-promote/references/governance.md`** : revue de branche,
  protection de `main`.
- **`${CLAUDE_PLUGIN_ROOT}/scripts/lib.sh`** : localisation du vault.
