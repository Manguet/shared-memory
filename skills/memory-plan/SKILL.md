---
name: memory-plan
description: This skill should be used when the user asks to "proposer un découpage de la mémoire", "découper la mémoire d'équipe", "combien de vaults pour ce projet", "organiser les vaults", "plan memory vaults", "split team memory", or "/memory-plan", or when the session start says the project has no team memory yet and suggests /memory-plan. It finds the project root, analyses its git repositories locally (read only, anonymised authors) and proposes how to split them into vaults and domains, then writes the validated split to .shared-memory.json after explicit approval.
argument-hint: ""
allowed-tools: Bash, Read, Write, AskUserQuestion
version: 0.1.0
---

# memory-plan : Proposer un découpage de la mémoire d'équipe

**Repère visible.** Ta première ligne affichée à l'utilisateur est `` `[shared-memory]` /memory-plan : démarrage. `` et ta dernière `` `[shared-memory]` /memory-plan : terminé. ``, suivie d'une phrase de bilan. Garde les accents graves autour de `[shared-memory]` : Claude Code l'affiche alors en couleur. Préfixe de la même façon chaque question de confirmation, et mets en gras ce qui vient de la mémoire (noms et nombres de faits). Pas d'emoji ni de tiret cadratin dans ce que tu affiches.

Claude Code range sa mémoire **par dépôt git**. Brancher un projet sur la mémoire d'équipe revient
donc à décider quels dépôts partagent quel vault. Ce skill analyse le projet **en lecture seule et
en local** (aucun réseau, auteurs anonymisés) et propose un découpage argumenté, que
l'utilisateur ajuste. **Rien n'est écrit sans son accord explicite.**

## Procédure

1. **Trouver la racine du projet.**

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/sm_workspace.py" racine "${CLAUDE_PROJECT_DIR:-$PWD}"
   ```

   C'est le dépôt englobant le plus haut sur le même serveur git (par exemple `mc3-local` depuis
   n'importe quel dépôt qu'il contient). Si la racine est le dépôt de la session lui-même, lister
   les autres possibilités :

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/sm_workspace.py" candidats "${CLAUDE_PROJECT_DIR:-$PWD}"
   ```

   S'il existe un dossier parent avec plusieurs dépôts, présenter les candidats avec leur nombre
   de dépôts et faire choisir. Dans tous les cas, **faire confirmer la racine** avant d'analyser.

   Un brouillon existe peut-être déjà pour cette racine (plan validé, URL manquantes) :

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan-vaults.py" --reprendre "<racine>"
   ```

   S'il imprime un plan, le présenter et reprendre directement à l'étape 4.

2. **Analyser.** Résumé lisible pour présenter, JSON pour travailler :

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan-vaults.py" "<racine>" --resume
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan-vaults.py" "<racine>"
   ```

   Présenter chaque vault proposé avec ses raisons : nombre de dépôts, activité, personnes,
   personnes en commun avec les autres vaults, dépendances qui traversent la frontière. Expliquer
   le critère : les personnes qui travaillent ensemble fixent les frontières des vaults, les
   groupes GitLab deviennent les domaines. Dire que la racine et les dépôts intermédiaires vont au
   **vault par défaut**. Présenter les exclus (sans commit récent, autre serveur, sans remote).

3. **Ajuster avec l'utilisateur** : fusionner ou séparer des vaults, renommer, réintégrer un
   exclu, changer le vault par défaut. Pour explorer un autre seuil de regroupement, relancer
   l'analyse avec `--seuil` (0.3 par défaut, plus haut = plus de vaults).

4. **Vaults à créer.** Donner la liste des dépôts de vault à créer sur le serveur git (nom
   conseillé `<projet>-memory`, privé, accès pour l'équipe) et demander leurs URL. Si
   l'utilisateur ne les a pas encore, garder le plan validé en brouillon sur le poste (URL vides)
   et s'arrêter là :

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan-vaults.py" --brouillon "<racine>" < plan.json
   ```

   Le démarrage rappellera que le découpage attend ses URL, et `/memory-plan` le reprendra.

5. **Écrire, après validation.** Construire le plan final au format :

   ```json
   {"vaults": [{"nom": "...", "url": "...", "dossiers": ["..."], "domaines": ["..."], "defaut": true}],
    "exclus": ["..."]}
   ```

   Montrer à l'utilisateur ce qui sera écrit et où, **demander validation**, puis :

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan-vaults.py" --ecrire "<racine>" < plan.json
   ```

   Racine qui est un dépôt : un seul `.shared-memory.json` à la racine. Sinon : un fichier simple
   dans chaque dépôt couvert. Le script refuse un plan invalide ou un fichier existant
   (`--remplacer` seulement si l'utilisateur le demande). Les dépôts exclus ne sont jamais
   modifiés. Quand la racine n'est pas un dépôt, leur exclusion est notée sur le poste. Le
   brouillon éventuel est supprimé.

6. **Partager.** Proposer de commiter le ou les fichiers écrits, sans le faire soi-même. Une fois
   poussés, les collègues sont branchés automatiquement au démarrage, depuis n'importe quel dépôt
   couvert. Pour soi-même, enchaîner avec `/memory-setup`.

7. **« Plus tard »**, à n'importe quelle étape :

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/sm_paths.py" reporter "<racine>"
   ```

   Passer la racine confirmée à l'étape 1 : si c'est un dossier parent, tous ses dépôts sont
   concernés. Le démarrage ne reposera plus la question pour ce projet. `/memory-plan` reste lançable.

## Points d'attention

- **Lecture seule** jusqu'à l'étape 5. Aucune commande git qui écrit, aucun réseau.
- **Personnes** : l'analyse ne sort que des effectifs. Ne jamais chercher à retrouver qui est qui.
- **Un seul dépôt** : la proposition se réduit à un vault, ou à rejoindre un vault existant
  (catalogue `${CLAUDE_PLUGIN_ROOT}/skills/memory-setup/references/vaults.md`).

## Ressources

- **`${CLAUDE_PLUGIN_ROOT}/scripts/sm_workspace.py`** : racine du projet, candidats.
- **`${CLAUDE_PLUGIN_ROOT}/scripts/plan-vaults.py`** : analyse, résumé, écriture du découpage.
- **`${CLAUDE_PLUGIN_ROOT}/scripts/sm_paths.py`** : lecture de la déclaration (`decl`), « plus tard » (`reporter`).
- **`${CLAUDE_PLUGIN_ROOT}/docs/ARCHITECTURE.md`** (section 20, découpage en vaults) : conception.
