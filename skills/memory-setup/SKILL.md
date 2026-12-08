---
name: memory-setup
description: This skill should be used when the user asks to "configurer la mémoire partagée", "brancher le vault", "connecter la mémoire d'équipe", "set up shared memory", "/memory-setup", or wants to link this project's Claude memory to a shared team vault. It clones a private git vault and symlinks it into the native memory directory.
argument-hint: "[url-du-vault] [chemin-de-clone]"
allowed-tools: Bash, Read, AskUserQuestion
version: 0.1.0
---

# memory-setup : Brancher la mémoire du projet sur le vault d'équipe

**Repère visible.** Ta première ligne affichée à l'utilisateur est `` `[shared-memory]` /memory-setup : démarrage. `` et ta dernière `` `[shared-memory]` /memory-setup : terminé. ``, suivie d'une phrase de bilan. Garde les accents graves autour de `[shared-memory]` : Claude Code l'affiche alors en couleur. Préfixe de la même façon chaque question de confirmation, et mets en gras ce qui vient de la mémoire (noms et nombres de faits). Pas d'emoji ni de tiret cadratin dans ce que tu affiches.

Branche la mémoire native de Claude Code (`~/.claude/projects/<slug>/memory/`) du projet
courant sur un **vault git privé partagé**, via un symlink, et enregistre le mapping dans le
registre local (`~/.config/shared-memory/registry.json`).

## Contexte

La mémoire native est un dossier local par-machine, donc non partagée. Ce skill la remplace
par un **symlink vers un clone d'un vault git** : dès lors, lecture et écriture de mémoire
passent par le vault, partagé avec l'équipe. Voir `references/concepts.md` pour le modèle
complet (deux étages, multi-vault, gouvernance par revue de branche git).

## Procédure

1. **Déterminer le vault.** Si l'utilisateur a fourni une URL en argument, l'utiliser. Sinon,
   chercher la déclaration du projet :

   ```bash
   bash -c 'source "${CLAUDE_PLUGIN_ROOT}/scripts/lib.sh"; sm_project_vault_decl "${CLAUDE_PROJECT_DIR:-$PWD}"'
   ```

   Elle imprime `url<TAB>racine` si un `.shared-memory.json` existe dans le projet ou un dossier
   parent. Sinon, si le projet contient plusieurs dépôts git (ou s'il est contenu dans un dépôt
   qui en contient d'autres), proposer d'abord `/memory-plan`, qui propose un découpage en vaults.
   Pour un dépôt seul, demander l'URL du vault (convention : `<projet>-memory`).

2. **Confirmer l'emplacement du clone** (optionnel). Par défaut le vault est cloné dans
   `~/.shared-memory/vaults/<nom>`. Proposer de changer si l'utilisateur le souhaite : l'emplacement est libre.

3. **Lancer le script de setup** depuis la racine du projet courant :

   ```bash
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/setup-vault.sh" "<vault-url>" "[clone-path]"
   ```

   Avec un `.shared-memory.json`, l'URL peut être passée vide (`""`) : le script la lit dans le
   fichier. Le script : clone (ou pull) le vault, **sauvegarde** toute mémoire locale existante
   sans la détruire, crée le symlink, et met à jour le registre.

3b. **Déclarer le vault dans le projet** si aucun `.shared-memory.json` n'existe. Proposer de le
   créer **à la racine du repo du code** et de le committer :

   ```json
   { "vault": "<vault-url>" }
   ```

   Ensuite, sur tous les postes, le hook de démarrage branche seul les sous-dépôts du projet
   (sous-dossiers et worktrees partagent déjà la mémoire du dépôt), et rappelle `/memory-setup` aux
   collègues qui n'ont pas encore cloné le vault. Ne
   jamais créer ni committer ce fichier sans l'accord de l'utilisateur.

4. **Vérifier la sortie.** Confirmer à l'utilisateur que le symlink pointe bien vers le clone
   et que le registre est à jour. Si une sauvegarde `memory.local-backup-*` a été créée,
   prévenir que ses faits utiles devront être promus via `/memory-promote`.

5. **Annoncer d'emblée les prérequis de recherche.** Lancer le doctor pour signaler tout de
   suite ce qui manque (sans rien installer) :

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/doctor.py"
   ```

   Si fastembed manque, l'indiquer : `search_memory` tournera en **fallback grep** en attendant,
   et `/memory-doctor` propose d'activer la recherche sémantique (`pip install fastembed`).

## Points d'attention

- **Ne jamais détruire une mémoire locale existante** : le script la déplace en sauvegarde.
  Si le script signale une sauvegarde, le mentionner explicitement.
- **Dossier mémoire** : Claude Code range la mémoire par **dépôt git** (racine du dépôt principal),
  pas par dossier de lancement. Le script calcule cette racine lui-même (`sm_memory_root`). Slug =
  chemin de cette racine où **chaque** caractère non alphanumérique devient `-` (`/x/.cfg` →
  `-x--cfg`).
- **Chemins** : le projet peut être installé n'importe où sur chaque poste. Le registre est local,
  seul `.shared-memory.json` (une URL, aucun chemin) est partagé.
- **Prérequis** : `git` authentifié (SSH/token) avec accès au repo privé du vault, et `python3`.

## Prochaine étape (guider l'utilisateur)

Terminer en indiquant explicitement les commandes utiles maintenant que le vault est branché :
`/memory-ui` (visualiser), `/memory-list <terme>` (chercher), `/memory-import` (ajouter).
Donner les commandes mot pour mot, c'est ce qui guide les non-devs.

## Ressources

- **`references/concepts.md`** : modèle architectural (étages, multi-vault, gouvernance).
- **`references/vaults.md`** : catalogue des vaults disponibles (à compléter par l'équipe).
- **`${CLAUDE_PLUGIN_ROOT}/scripts/setup-vault.sh`** : clone + symlink + registre.
- **`${CLAUDE_PLUGIN_ROOT}/scripts/doctor.py`** : diagnostic des prérequis de `search_memory`
  (lancé en fin de configuration ; détail via `/memory-doctor`).
