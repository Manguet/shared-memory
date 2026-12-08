---
name: memory-ui
description: This skill should be used when the user asks to "ouvrir la mémoire", "voir la mémoire d'équipe", "visualiser la mémoire", "afficher le vault", "show team memory", "memory ui", or "/memory-ui". It launches a local server (127.0.0.1 only, writes only to the vault working copy and under ~/.shared-memory, never commits or pushes) for the project's memory vault and gives an http link to open in the browser, after confirmation.
argument-hint: ""
allowed-tools: Bash
version: 0.3.0
---

# memory-ui : Visualiser la mémoire d'équipe (vue locale)

**Repère visible.** Ta première ligne affichée à l'utilisateur est `` `[shared-memory]` /memory-ui : démarrage. `` et ta dernière `` `[shared-memory]` /memory-ui : terminé. ``, suivie d'une phrase de bilan. Garde les accents graves autour de `[shared-memory]` : Claude Code l'affiche alors en couleur. Préfixe de la même façon chaque question de confirmation, et mets en gras ce qui vient de la mémoire (noms et nombres de faits). Pas d'emoji ni de tiret cadratin dans ce que tu affiches.

Lance un **petit serveur local** qui sert la vue du projet courant : un écran d'accueil (santé,
brouillons, propositions, fraîcheur, journal) et des écrans **Faits**, **Brouillons**, **À revérifier**,
**Propositions**, **Activité** et **Commandes**. Un **sélecteur de vault** en haut permet de passer d'un
vault du projet à l'autre. Le serveur écoute sur `127.0.0.1` uniquement et se **réutilise** s'il tourne
déjà. Il lit le vault à chaque requête et n'accède jamais au réseau.

## Procédure

1. **Demander confirmation avant de lancer la vue.** Indiquer que la commande démarre un serveur
   local sur 127.0.0.1, qui n'écrit que dans la copie de travail du vault et sous ~/.shared-memory
   et ne commit ni ne pousse, et qu'elle fournit un **lien `http://` cliquable**, puis attendre
   l'accord. La commande **n'ouvre rien automatiquement**, elle donne un lien.

2. **Lancer la vue** :

   ```bash
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/view.sh"
   ```

   Le script localise le vault, récupère les faits de l'équipe s'il a un amont (avance rapide
   best-effort, inscrite au journal en `SYNC`, « au lancement de la vue », sans jamais bloquer le
   lancement, seul un dépôt injoignable compte comme un échec), démarre (ou réutilise) le serveur
   et affiche un lien `http://127.0.0.1:PORT/`. Il **n'ouvre aucun navigateur**.

3. **Relayer uniquement le lien** de la ligne « LIEN À COMMUNIQUER », tel quel
   (`http://127.0.0.1:PORT/`), pour que l'utilisateur **clique**.

   **Interdiction absolue** : ne lancer AUCUNE commande d'ouverture toi-même (`xdg-open`,
   `wslview`, `open`, `explorer.exe`, `cmd.exe`…). L'ouverture = le clic de l'utilisateur.

## Points d'attention

- **Vault requis** : si le script renvoie « Vault introuvable », lancer `/memory-setup` d'abord.
- **`http://` sous WSL2** : `http://127.0.0.1:PORT` est accessible depuis le navigateur Windows
  (forwarding WSL2), plus fiable que les anciens liens `file://`.
- **Serveur réutilisé** : un seul serveur par projet, les appels suivants gardent le même port.
  Après une mise à jour du plugin, l'ancien serveur est arrêté et relancé automatiquement.
  Après un `/memory-import` ou un `git pull`, **recharger l'onglet (F5)** suffit (rien à régénérer).
- **Deux niveaux d'actions.**
  - Niveau 1, **copier une commande** : pour ce qui demande Claude (`/memory-promote`, `/memory-review`,
    `/memory-refresh`, `/memory-doctor`, `/memory-plan`, `/memory-setup`, `/memory-lint`). Un clic copie
    la commande, à coller dans Claude Code.
  - Niveau 2, **action directe avec confirmation** dans la page : créer, modifier, déplacer ou supprimer
    un fait, renommer un domaine, garder la version mise de côté (la mienne ou celle de l'équipe),
    marquer un fait comme revu, appliquer la correction mécanique du lint. Ces actions exigent la clé
    de la page et n'écrivent que dans la copie de travail du vault ou sous `~/.shared-memory/`.
    Modifier ou déplacer un fait garde sa date de revue. Seule la case « J'ai vérifié ce fait contre
    le code », cochée dans le formulaire Modifier, la passe à aujourd'hui.
    **Aucune ne commit ni ne pousse** : le canonique passe toujours par `/memory-promote` puis
    `/memory-review`.
- **Journal** : chaque action et chaque synchro sont inscrites dans
  `~/.shared-memory/journal/<clone>.jsonl`, lu par l'écran Activité.

## Ressources

- **`${CLAUDE_PLUGIN_ROOT}/scripts/view.sh`** : lance/réutilise le serveur, donne le lien.
- **`${CLAUDE_PLUGIN_ROOT}/scripts/serve-viewer.py`** : serveur (`--projet`, pages, `/api/*`, `/assets/*`).
- **`${CLAUDE_PLUGIN_ROOT}/assets/viewer/`** : front (index.html, style.css, un script par écran).
