---
name: memory-doctor
description: This skill should be used when the user asks to "diagnostiquer la mémoire", "la mémoire d'équipe ne marche pas", "souci de configuration mémoire", "vérifier le branchement du vault", "vérifier la recherche mémoire", "activer la recherche sémantique", "pourquoi search_memory est en grep", "memory doctor", or "/memory-doctor", or when the session start reports a configuration problem. It checks the project's vault link (clone, memory symlink, remote access) then the search_memory prerequisites, and proposes fixes (the user validates; nothing is installed or changed without consent).
argument-hint: ""
allowed-tools: Bash, Read, AskUserQuestion
version: 0.1.0
---

# memory-doctor : Diagnostiquer le branchement et la recherche mémoire

**Repère visible.** Ta première ligne affichée à l'utilisateur est `` `[shared-memory]` /memory-doctor : démarrage. `` et ta dernière `` `[shared-memory]` /memory-doctor : terminé. ``, suivie d'une phrase de bilan. Garde les accents graves autour de `[shared-memory]` : Claude Code l'affiche alors en couleur. Préfixe de la même façon chaque question de confirmation, et mets en gras ce qui vient de la mémoire (noms et nombres de faits). Pas d'emoji ni de tiret cadratin dans ce que tu affiches.

Vérifie d'abord le **branchement** du projet sur son vault (clone, lien mémoire, accès au dépôt
distant), puis les prérequis de `search_memory` (recherche vectorielle locale), et **propose** les
correctifs manquants. **N'installe jamais rien sans l'accord** de l'utilisateur. Sans
prérequis, `search_memory` reste fonctionnel en **fallback grep** : la véracité est garantie
(le fait est toujours lu).

## Procédure

1. **Diagnostiquer le branchement** (lecture seule, aucun fetch) :

   ```bash
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/doctor-link.sh"
   ```

   Chaque ligne `KO` porte son **remède** (le plus souvent `/memory-setup`, ou `/memory-unsetup`
   puis `/memory-setup`). Les présenter, puis **proposer** de lancer le skill indiqué. Ne rien
   modifier sans l'accord de l'utilisateur.

2. **Diagnostiquer la recherche** :

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/doctor.py"
   ```

3. **Présenter le rapport** ligne à ligne (OK / manquant). Pour chaque manque, montrer le
   **remède** indiqué par le doctor.

4. **Proposer les installs manquantes** : typiquement fastembed (recherche sémantique, elle
   économise des tokens car Claude trouve le bon fait sans parcourir les index). **Demander
   l'accord** via AskUserQuestion avant toute commande qui installe, ne rien exécuter sinon.
   Si l'utilisateur accepte, lancer **la commande exacte du remède** donné par le doctor. Elle
   s'adapte au poste : `pip install fastembed` en général, et
   `python3 -m pip install --user --break-system-packages fastembed` quand le Python est géré
   par le système (PEP 668). Cette dernière n'installe que dans le dossier utilisateur.

   Puis (optionnel) précharger le modèle du plugin (~225 Mo, multilingue, rangé dans
   `~/.shared-memory/models`) avec la commande du remède « modèle d'embeddings ». Elle passe
   par `embed.load_fastembed_embed_fn()` : le modèle par défaut de fastembed n'est pas celui
   du plugin.

5. **Re-vérifier** : relancer le diagnostic concerné pour confirmer que tout est OK.

## Points d'attention

- **Pas de dégradation silencieuse** : si `search_memory` renvoie `vector_inactive: true`,
  c'est que la sémantique est inactive (fastembed absent), le signaler et proposer ce skill.
- **Local & privé** : fastembed embedde en local (ONNX), aucun appel réseau aux faits.
- **Consentement** : Claude n'installe rien sans validation explicite de l'utilisateur.

## Ressources

- **`${CLAUDE_PLUGIN_ROOT}/scripts/doctor-link.sh`** : diagnostic du branchement (clone, lien, dépôt distant).
- **`${CLAUDE_PLUGIN_ROOT}/scripts/doctor.py`** : diagnostic de la recherche + remèdes.
- **`${CLAUDE_PLUGIN_ROOT}/docs/ARCHITECTURE.md`** (section 12, `search_memory` et `/memory-doctor`) :
  conception, seuils et mesure.
