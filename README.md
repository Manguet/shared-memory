# shared-memory

[![tests](https://github.com/Manguet/shared-memory/actions/workflows/tests.yml/badge.svg)](https://github.com/Manguet/shared-memory/actions/workflows/tests.yml)

> **Une mémoire d'équipe partagée par projet, pour Claude Code.**
> Ce que tu apprends à Claude ne reste plus prisonnier de ta machine : toute l'équipe, devs **et**
> vibe coders, partage **une seule source de vérité** par projet, sans application séparée.

---

## Le problème

La mémoire native de Claude Code vit dans `~/.claude/projects/<slug>/memory/` : **locale à chaque
machine**, hors du dépôt, **jamais synchronisée**. Chaque Claude construit son savoir en silo. Les
décisions, conventions et chantiers découverts ne circulent pas dans l'équipe.

**`shared-memory`** branche cette mémoire native, par un simple **symlink**, sur un **vault git
privé** (un par équipe). Dès lors, lire et écrire de la mémoire passe par une source commune,
gouvernée par revue de branche git, le tout **dans Claude Code**, que tout le monde a déjà.

## Comment ça marche

```mermaid
flowchart LR
  PLUGIN["Plugin shared-memory<br/>(public, aucun secret)"] -. installé une fois .-> CC
  subgraph poste["Poste de chaque membre"]
    CC["Claude Code<br/>skills /memory-*"] --> MEM["~/.claude/projects/&lt;slug&gt;/memory"]
    MEM -. symlink .-> CLONE["clone local du vault"]
  end
  CLONE <-->|git pull / push validé| VAULT[("Vault git privé<br/>un par projet, privé à l'équipe")]
```

| Repo | Contenu | Visibilité |
|------|---------|------------|
| **plugin** (ce repo) | l'outil : skills, viewer, scripts | **public** (aucun secret) |
| **vault** (un par équipe) | la mémoire : `MEMORY.md` + faits `.md` | **privé** à l'équipe |

La mémoire reste de simples **fichiers `.md`** (frontmatter + corps + liens `[[wikilink]]`), c'est
ce qui rend le partage possible : **git** fait la synchro, l'historique et les conflits ; on ne
réécrit aucun outil de sync.

## Ce qui est automatique (zéro effort au quotidien)

L'outil est conçu pour **ne pas être chronophage** : tu écris la mémoire, le reste se déclenche
tout seul.

- **Rappel au démarrage (digest)** : à l'ouverture d'une session, Claude reçoit un **résumé
  d'une ligne par fait** (groupé par domaine). Il **sait** ce que l'équipe a appris et relit le
  fait quand le sujet arrive, **sans que tu aies à le lui demander**. Borné : sur un gros vault, le
  digest retombe sur la carte des domaines + la recherche.
- **Synchro au démarrage** : le vault est mis à jour (`git pull`) automatiquement ; tu repars
  toujours du savoir le plus récent de l'équipe. Tes faits promus puis fusionnés cèdent la place à
  la version de l'équipe sans intervention. Un fait retouché depuis sa promotion n'est jamais
  écrasé : le rappel le signale.
- **Rappel de promotion** : au démarrage, Claude te signale les faits locaux non encore partagés,
  et précise s'ils ont été laissés à la fin d'une session précédente, pour lancer `/memory-promote`
  au bon moment.
- **Fraîcheur signalée** : les faits trop vieux (≥ 90 j) sont marqués **« à revérifier »** : la confiance ne
  s'érode pas en silence.

**Véracité préservée :** le digest et la recherche **aiguillent** ; Claude **relit toujours le
fait** (la source) avant d'affirmer. Le gain de temps ne se paie pas en approximations.

### Et côté tokens ?

Ce coût est **payé une fois au démarrage** et il est **borné**. Par message, seul le hook de recherche
automatique ajoute quelques lignes quand un fait pertinent et pas encore signalé existe (voir plus bas). Mesure
réelle sur un vault de **9 faits / 5 domaines** (tokenizer `cl100k` en proxy, ordre de grandeur
représentatif) :

| Artefact injecté au démarrage | tokens |
|---|---:|
| Digest des faits (~30–60 / fait selon la verbosité des descriptions) | ~520 |
| Schéma de l'outil `search_memory` (MCP, **fixe**) | ~185 |
| Rappels hook (synchro / promotion) | ~55 |
| Carte `MEMORY.md` | ~375 *(déjà chargée nativement)* |
| **Surcoût réel vs mémoire native** (digest + MCP + hook) | **~760** |
| **Coût par message** | **0**, ou ~20 à 60 si un fait pertinent nouveau est signalé |

Le **plafond** (`max_lines = 120` faits) garde le démarrage borné : au-delà, le digest bascule en
mode **dégradé** (domaines + comptes + renvoi vers la recherche), et `MEMORY.md` ne liste que des
**domaines** : le coût **ne croît pas** avec la taille du vault. Les corps de faits ne sont **jamais**
chargés en masse : Claude lit un fait (~100–500 tokens) **seulement quand le sujet tombe**.

En face, ce surcoût remplace des dépenses **récurrentes et bien plus lourdes** : ré-expliquer le
contexte à chaque session, faire re-découvrir à Claude ce que l'équipe sait déjà, corriger des
affirmations sans source. Le rapport est favorable dès qu'une session réutilise **un seul** fait.

> Astuce coût : des **descriptions d'une ligne** (≈ 15 mots) gardent le digest léger. La
> `description` est l'aiguillage, pas un résumé du fait.

## La boucle de gouvernance (deux étages)

Rien ne devient « officiel » sans une **revue par un référent** : la garantie qualité, surtout avec
des contributeurs nombreux.

```mermaid
flowchart TD
  A["Claude / humain écrit un fait<br/>(import · CRUD viewer · seed)"] --> B["Étage 1 : brouillon LOCAL<br/>working copy, non poussé"]
  B -->|/memory-promote| C["branche promote/*<br/>poussée sur le vault"]
  C -->|/memory-review<br/>par un référent ≠ auteur| D["Étage 2 : CANONIQUE<br/>main du vault, partagé"]
  D -->|git pull au démarrage de session<br/>hook SessionStart| A
```

- **Étage 1 : local** : Claude (et toi) écrivez librement, sans friction. Les faits perso
  (`type: user`) restent locaux, jamais partagés. Les consignes (`type: feedback`) sont souvent des
  conventions d'équipe : `/memory-promote` demande, pour chacune, « partager ou garder pour moi ? ».
- **Étage 2 : canonique** : seul un **référent** fusionne dans `main` (`/memory-review`). La
  promotion est explicite (`/memory-promote`), jamais automatique.

## Les fonctionnalités

### Skills (à lancer dans Claude Code)

| Skill | Rôle |
|-------|------|
| `/memory-plan` | **propose un découpage** du projet en vaults et domaines (projet à plusieurs dépôts), écrit `.shared-memory.json` après accord |
| `/memory-setup` | branche le projet sur le vault (clone + symlink + registre) |
| `/memory-unsetup` | **débrancher** le projet (retire symlink + registre, garde le clone), inverse de `/memory-setup` |
| `/memory-seed` | **amorce** un vault vide depuis tes sources (CLAUDE.md, doc) → brouillons |
| `/memory-import` | normalise un doc brut en **faits atomiques** (+ dédup) |
| `/memory-list` | consulter / chercher dans la mémoire (conversationnel) |
| `/memory-ui` | **vue web** locale : accueil (santé, brouillons, propositions, fraîcheur), faits, journal, sélecteur de vault, commandes à copier et actions directes avec confirmation |
| `/memory-lint` | **valider/nettoyer** les faits : rapport des problèmes de format + correction mécanique du frontmatter à plat (opt-in) |
| `/memory-refresh` | **re-vérifier les faits périmés** (≥ 90 j) contre le code : re-stamper / corriger / retirer |
| `/memory-eval` | **mesurer le rappel** : le bon fait remonte-t-il (recall@k, MRR) pour des requêtes réalistes |
| `/memory-promote` | proposer ses faits à l'équipe (vérifie le code, pousse une branche) |
| `/memory-review` | relire et fusionner les propositions (git seul) |
| `/memory-doctor` | diagnostiquer le branchement du vault et la recherche sémantique, proposer les remèdes |

### Sous le capot

- **Recherche sémantique** : l'outil MCP **`search_memory`** (vectoriel local via *fastembed*,
  **repli par mots-clés** si absent) renvoie au plus 5 **pointeurs** de faits, jamais le contenu :
  *l'index aiguille, le fait est la source*. Claude relit le fait avant d'affirmer.
- **Recherche automatique à chaque message** : un hook `UserPromptSubmit` pose ton message au
  service de recherche du poste (environ 60 ms) et glisse à Claude les faits pertinents qu'il n'a
  pas encore vus, sans que tu aies à le demander. Rien n'est ajouté si rien n'est pertinent, si la
  recherche sémantique est inactive, ou pour une commande `/`.
- **Un seul service de recherche par poste** : le modèle (~700 Mo) est chargé une fois pour
  toutes les sessions, sur `127.0.0.1` avec un jeton, et s'arrête seul après 30 minutes sans
  usage. `SHARED_MEMORY_SERVICE=0` le désactive (repli par mots-clés).
- **Sharding par domaine** : la carte `MEMORY.md` (chargée au démarrage) ne liste que des
  **domaines** ; les faits sont rangés par domaine avec des **sous-index compacts** lus à la demande
  → coût tokens de démarrage **borné** quelle que soit la taille. `reshard.py` redécoupe
  récursivement un domaine trop gros en sous-domaines (prouvé à **9 300 faits**).
- **Vue locale** (`/memory-ui`) : un mini-serveur sur `127.0.0.1`, avec un sélecteur de vault. Un accueil
  (santé du branchement, brouillons, propositions, fraîcheur, journal) et des écrans Faits, Brouillons,
  À revérifier, Propositions, Activité et Commandes. Niveau 1 : copier une commande à coller dans Claude
  Code. Niveau 2 : actions directes avec confirmation (CRUD des faits, garder une version mise de côté,
  marquer un fait revu, correction mécanique du lint). Elles n'écrivent que dans la copie de travail et
  sous `~/.shared-memory/`, ne commitent ni ne poussent. Le journal tient la trace de chaque action.
- **Boucle vivante (hooks)** : au **démarrage de session** : **digest** des faits (rappel
  automatique, cf. ci-dessus) + synchro automatique du vault + rappel des faits non promus ;
  la fin de session note les brouillons laissés, rappelés au démarrage suivant. Best-effort,
  jamais bloquant.
- **Fraîcheur** : chaque fait porte une date `reviewed` ; le viewer signale les faits **périmés**
  (≥ 90 j ou jamais vérifiés) → la confiance ne s'érode pas en silence.
- **Dédup sémantique** : à la création, un fait trop proche d'un existant (cosine ≥ 0.80) est
  **signalé** : on met à jour plutôt qu'empiler un doublon.
- **Lint des faits** : `/memory-lint` détecte les dérives de format (champs requis, type valide,
  `name` unique, date bien formée, wikilinks cassés) et **normalise** le frontmatter à plat vers le
  bloc `metadata:` canonique. Rapport d'abord ; **correction opt-in**, jamais silencieuse.
- **Re-vérification (`/memory-refresh`)** : la fraîcheur ne fait pas que signaler : `/memory-refresh`
  liste les faits périmés (≥ 90 j ou jamais vérifiés), les **confronte au code actuel**, et
  **re-stampe** ceux encore vrais, **corrige** ou **retire** les autres. La confiance ne s'érode pas.
- **Éval du rappel (`/memory-eval`)** : mesure si le bon fait remonte au bon moment (`recall@k`,
  `MRR`, discriminabilité) via le vrai chemin de recherche. Les ratés orientent la remédiation
  (description, dédup, fastembed). On **mesure** la valeur, on ne la suppose pas.
- **Sûreté** : faits perso `gitignore`és (jamais poussés), serveur lié à `127.0.0.1` + contrôle
  de l'en-tête `Host` (anti DNS rebinding) + jeton same-origin, validation anti-traversal, CI sur
  chaque push.

## Recherche & rappel : comment un fait remonte

```mermaid
flowchart LR
  Q["Sujet en cours"] --> MAP["MEMORY.md<br/>carte des domaines<br/>(chargée au démarrage)"]
  Q --> SM["search_memory (MCP)<br/>vectoriel local · repli grep"]
  MAP --> IDX["index/&lt;domaine&gt;.md<br/>(sous-index compact)"]
  IDX --> FACT["&lt;domaine&gt;/&lt;fait&gt;.md<br/><b>la source</b>"]
  SM -->|pointeurs| FACT
```

## Installation

**Guide complet pas-à-pas (devs + non-devs)** : [`INSTALL.md`](INSTALL.md).

Systèmes : Linux et macOS. Sous Windows, passe par WSL (voir `INSTALL.md`, section « Systèmes ») :
Claude Code lancé directement sous Windows n'est pas encore pris en charge.

Le repo plugin est **public** (aucun secret). Installation par script, **locale**, sans publication
dans aucun catalogue :

```bash
curl -fsSL https://raw.githubusercontent.com/Manguet/shared-memory/main/install.sh | bash
```

Le script vérifie les prérequis, clone le plugin dans `~/.shared-memory/plugin`, et affiche les
commandes `/plugin` à coller dans Claude Code (ajout par **chemin local**, puis `/reload-plugins`).

## Démarrage

Nouveau dans l'équipe ? Commence par **[`ONBOARDING.md`](ONBOARDING.md)** (une page). En bref :

```bash
# Dans un projet déjà ouvert dans Claude Code :
/memory-setup git@github.com:<org>/<projet>-memory.git   # brancher le vault
/memory-seed                                             # amorcer depuis CLAUDE.md + doc
/memory-ui                                               # vue locale : état, faits, propositions, journal
# … travail … puis en fin de session :
/memory-promote                                          # proposer ses faits (branche git)
```

## Projets installés à des endroits différents

Chacun installe ses projets où il veut et lance Claude depuis le dossier de son choix. Le projet
déclare son vault dans un fichier **committé** `.shared-memory.json` (une URL, aucun chemin).
Claude Code range la mémoire par dépôt git : sous-dossiers et worktrees partagent celle du dépôt.
Au démarrage, le hook branche seul chaque sous-dépôt du projet dès que le vault est cloné sur le
poste, et rappelle `/memory-setup` sinon. Les faits partagés ne doivent pas contenir
de chemins de poste (`/home/…`, `~/…`) : le lint les signale. Détails : `docs/ARCHITECTURE.md` §18.

Un projet à plusieurs dépôts (comme un espace qui englobe des dizaines d'API) n'a pas toujours
besoin d'un seul vault. La première fois qu'on y ouvre une session, le démarrage propose
`/memory-plan` : l'outil trouve la racine du projet depuis n'importe quel sous-dépôt, mesure en
local qui travaille avec qui (auteurs anonymisés) et propose des vaults et des domaines, que
l'équipe ajuste. Le découpage validé tient dans le même `.shared-memory.json`. Détails :
`docs/ARCHITECTURE.md` §20.

Claude Code, en mémorisant, ajoute une ligne par fait dans `MEMORY.md`. Le hook de démarrage la
retire (le fait reste intact) et rappelle à Claude où écrire, pour que la carte des domaines reste
courte et ne bloque pas la synchro. Détails : `docs/ARCHITECTURE.md` §19.

## Prérequis

- `git` authentifié (accès au vault privé), `python3`.
- **Optionnel mais conseillé** : `fastembed` pour la recherche sémantique, qui économise des
  tokens (Claude trouve le bon fait sans parcourir les index). Sans lui, **repli automatique sur
  grep**, et le démarrage de session le signale en proposant `/memory-doctor`, qui donne la
  `scripts/installer-recherche.py` (Linux, macOS, Windows).

## Structure du repo

```
shared-memory/
├── .claude-plugin/         plugin.json, marketplace.json
├── .mcp.json               déclare le serveur MCP (search_memory)
├── .github/workflows/      CI (unittest au push)
├── skills/                 setup · unsetup · seed · import · list · ui · promote · review · lint · refresh · eval · doctor
├── scripts/
│   ├── lib.sh, setup-vault.sh, unlink-vault.sh, uninstall.sh        bash : setup, débranchement, désinstallation
│   ├── view.sh, doctor.sh, hook-memory.sh                           bash : viewer, prérequis, hooks de session
│   ├── build-viewer.py, serve-viewer.py                             viewer : serveur http multi-vaults, routes d'état et d'action
│   ├── vue_vaults.py, vue_etat.py, vue_actions.py, journal.py       vue : vaults, état, actions, journal
│   ├── sm_paths.py, embed.py, mcp-server.py, doctor.py, similar.py  recherche : embeddings, MCP, dédup
│   ├── reshard.py, gen-synth-vault.py, verify-scale.py              sharding récursif + vérif à l'échelle
│   ├── digest.py                                                    digest au démarrage (rappel automatique)
│   └── lint.py, stale.py, resolve-conflicts.py, eval-recall.py      qualité : lint, fraîcheur, conflits, éval
├── assets/                 viewer/ (vue néon : index.html, style.css, un script par écran), fact-template.md
├── tests/                  unittest (viewer, embeddings, MCP, doctor, reshard, hooks, dédup, …)
└── docs/                   ARCHITECTURE.md, domain-convention.md, superpowers/ (specs & plans)
```

## Documentation

- [`ONBOARDING.md`](ONBOARDING.md) : **démarrage équipe en une page** (rôles, premiers pas, le
  quotidien, gouvernance), le meilleur point d'entrée pour un nouveau membre.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) : la conception complète (principes, deux étages,
  multi-vault, viewer, recherche, hooks, fraîcheur, dédup, amorçage).
- [`docs/domain-convention.md`](docs/domain-convention.md) : la convention de sharding : carte,
  sous-index compacts, profondeur récursive, `reviewed`, garde-fous.
- [`INSTALL.md`](INSTALL.md) : installation pas-à-pas (admin + chaque membre).
- [`CHANGELOG.md`](CHANGELOG.md) : ce qui change d'une version à l'autre.

## Licence

MIT, voir [`LICENSE`](LICENSE). Tu peux utiliser, adapter et redistribuer le plugin en gardant la
mention de copyright. Les modifications du dépôt lui-même passent par une pull request.
