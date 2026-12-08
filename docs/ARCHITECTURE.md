# Mémoire d'équipe partagée : Architecture

> Outil de mémoire centralisée pour équipes utilisant Claude Code.
> Objectif : que chaque membre (dev **et** non-dev / vibe coder) partage **une seule
> source de vérité** par projet, puisse la consulter, y contribuer, et valider
> collectivement ce qui devient canonique.

---

## 1. Le problème

La mémoire native de Claude Code vit dans `~/.claude/projects/<slug>/memory/` :

- **locale à chaque machine** (home de l'utilisateur),
- **hors du dépôt git** du projet,
- donc **jamais synchronisée** entre coéquipiers.

Résultat : chaque Claude construit sa mémoire en silo. Les connaissances vivantes
(chantiers, décisions, conventions découvertes) ne circulent pas dans l'équipe.

Le seul « cerveau commun » existant aujourd'hui est `CLAUDE.md`, parce qu'il est
versionné. Tout le reste est privé à chaque poste.

---

## 2. Faits techniques sur la mémoire native (fondations)

- La mémoire = **des fichiers `.md` plats** (frontmatter YAML + corps + liens `[[wikilink]]`).
  Pas de base de données. **C'est ce qui rend le partage possible.**
- `<slug>` est **dérivé du chemin absolu du projet** (`/var/www/projetA` → `-var-www-projetA`).
  → La mémoire est donc **déjà par-projet**.
- **Lecture** : `MEMORY.md` (l'index) est injecté au démarrage de session ; le contenu
  complet d'un fait est injecté à la demande (recall) quand le sujet devient pertinent.
- **Écriture** : Claude écrit des fichiers (`Write`). Un humain peut éditer les mêmes
  fichiers à la main → **mémoire bidirectionnelle humain ⇄ Claude**.

**Conséquence clé :** le seul verrou pour partager, c'est de faire pointer
`~/.claude/projects/<slug>/memory/` de chaque poste vers une **source commune**.

---

## 3. Principes de conception

1. **Substrat = fichiers + git.** Le stockage et la synchro ne sont **pas** réécrits :
   git fait collecte / comparaison / conflits / historique / redistribution. La source
   de vérité reste des fichiers `.md` (Claude ne sait lire que ça).
2. **Source unique, pas réconciliation de copies.** Tout le monde lit/écrit **une**
   copie partagée → on supprime la divergence à la racine au lieu de la réparer en boucle.
3. **Deux étages.** Mémoire locale libre (brouillon, perso) vs mémoire canonique
   gouvernée (validée, partagée).
4. **Outil ≠ contenu.** Le **plugin** (générique, partageable) est distinct des
   **vaults** (privés, par équipe).
5. **Multi-vault.** Un vault par projet/équipe ; le plugin est unique ; un registre
   par-utilisateur relie les deux.
6. **Léger et sans install.** L'outil vit **dans** Claude Code (que tout le monde a déjà),
   pas dans une application séparée.

---

## 4. Les deux étages de mémoire

```
ÉTAGE 1 : LOCAL (libre, non gouverné)
  • Claude écrit librement, sans friction
  • type: user  → reste local (perso), jamais partagé
  • type: feedback  → consigne : partagée OU gardée (metadata.local: true), choix au promote
  • brouillons / observations à chaud
  = working copy non commitée + .gitignore sur les fichiers perso

          │  promotion EXPLICITE (fin de session de travail)
          ▼

ÉTAGE 2 : CANONIQUE (gouverné, source de vérité)
  • type: project | reference | feedback partagé (convention d'équipe)
  • entre via une étape de validation (branche promote/* → fusion dans main)
  • main du vault = LA vérité, identique pour tous (git pull)
```

git sépare gratuitement les deux étages :
- **working copy non commitée** = étage 1 (brouillon local) ;
- **branche `main` mergée** = étage 2 (canonique) ;
- exclusion locale `user_*.md` (`.git/info/exclude`) + filtre `type: user` / `metadata.local: true`
  au promote → le perso ne fuite jamais.

**Pourquoi `feedback` n'est pas perso par défaut.** Dans la mémoire native, `feedback` = consigne
donnée à Claude sur sa façon de travailler. Une bonne part sont des règles d'équipe (préfixe des
tables, un fichier `.http` par endpoint, doc livrée avec le code), d'autres des habitudes
personnelles. Le type ne suffit pas à trancher : `/memory-promote` pose la question fait par fait,
et « garder » pose `metadata.local: true` (la question ne revient plus). L'ancien motif d'exclusion
`feedback_*.md` est retiré automatiquement des clones existants (il écartait en silence les
`feedback` promus, le worktree de promotion partageant ce fichier d'exclusion).

---

## 5. Multi-vault : « chaque équipe son vault »

La mémoire étant déjà par-projet (slug), chaque projet pointe vers le vault de son équipe.

```
Projet A (équipe 1)  /var/www/projetA   → slug -var-www-projetA  → memory → symlink → Vault A
Projet B (équipe 2)  /home/x/projetB    → slug -home-x-projetB   → memory → symlink → Vault B
```

Trois niveaux distincts :

| Niveau | Cardinalité | Visibilité | Contenu |
|--------|-------------|------------|---------|
| **Plugin (outil)** | 1, global | public (aucun secret) | skills, viewer, scripts |
| **Vault (mémoire)** | N, un par équipe/projet | privé à l'équipe | `MEMORY.md` + faits `.md` |
| **Registre (config)** | 1 par utilisateur | local, non versionné | mapping projet → vault → symlink |

### Registre par-utilisateur : **JSON local** (pas de BDD)

Une BDD centrale réintroduit un serveur à héberger → contraire à « simple, sans install ».
On utilise un **JSON local par machine** (ex. `~/.config/shared-memory/registry.json`),
non versionné, car les chemins/slugs diffèrent sur chaque poste.

```jsonc
// ~/.config/shared-memory/registry.json
{
  "projets": [
    {
      "slug": "-var-www-projetA",
      "vault": "git@github.com:equipe1/projetA-memory.git",
      "clone": "~/vaults/projetA-memory",
      "symlink": "~/.claude/projects/-var-www-projetA/memory"
    }
  ]
}
```

Le registre a **deux moitiés** : la partie **chemins** (locale, par machine : l'utilisateur
clone le vault **où il veut**) et un **catalogue de vaults disponibles** (partagé : nom → URL),
pour qu'un membre n'ait qu'à **choisir** son vault au setup. `/memory-setup` propose le
catalogue et/ou accepte une URL explicite, clone à l'emplacement choisi, crée le symlink,
écrit l'entrée locale.

### Nommage des vaults : `<projet>-memory` (convention recommandée)

Privés. Convention **recommandée** (pas imposée) : `negocian` → `negocian-memory`, rattaché
au **projet** (pas à une personne ni une équipe). L'**emplacement et l'hébergement du vault
sont libres** (chaque équipe le met où elle veut) ; le **catalogue** liste les vaults
disponibles pour le setup.

---

## 6. Le plugin Claude Code

L'outil n'est **pas** une application séparée : c'est un **plugin Claude Code**, installable
depuis un dépôt GitHub (marketplace), donc **zéro install supplémentaire** : tout le monde
a déjà Claude Code (les non-devs vibe codent avec).

**Distribution publique, installation locale.** Le repo plugin est **public**
(`github.com/Manguet/shared-memory`), il ne contient aucun secret, juste l'outil. Le
`marketplace.json` n'est **pas** un catalogue public : rien n'est listé ni découvrable
ailleurs, c'est seulement le descripteur d'installation. L'install se fait par **script**
(`install.sh`) qui clone le plugin en local puis l'active par **chemin local**
(`/plugin marketplace add ~/.shared-memory/plugin`), donc jamais référencé comme une
marketplace GitHub publique. Le repo étant public, le `git clone` ne demande **pas** d'auth.

### Pourquoi « dans Claude Code » et pas une app desktop

- **Interface = la conversation**, que les vibe coders maîtrisent déjà.
- **Git invisible** : les skills exécutent `clone`/`pull`/`commit`/`push`.
- **WSL2 neutralisé** : Claude tourne dans WSL2, le vault et le symlink sont dans le
  système de fichiers Linux de WSL2 → **aucune traversée de frontière Windows↔WSL2**
  (la source de galères des apps natives Windows : symlinks instables, git lent sur
  `/mnt/c`, file-watching défaillant).

### Skills livrées

**Livré** : 13 skills, plan, setup, unsetup, seed, import, list, ui, promote, review, lint, refresh, eval, doctor.

| Skill | Rôle | Étape |
|-------|------|-------|
| `/memory-plan` | propose un découpage du projet en vaults et domaines, écrit `.shared-memory.json` après accord | install |
| `/memory-setup` | clone le vault du projet + crée le symlink (registre) | install |
| `/memory-unsetup` | débranche le projet (retire symlink + registre, garde le clone) | install |
| `/memory-seed` | amorce un vault vide depuis les sources humaines (CLAUDE.md, doc) | écriture |
| `/memory-import` | **normaliser** un doc brut → faits au format mémoire | écriture |
| `/memory-list` | consulter / chercher dans la mémoire | lecture |
| `/memory-ui` | ouvrir l'interface visuelle (mini-serveur local) | visualisation |
| `/memory-promote` | proposer mes faits locaux → branche `promote/*` (vérif contre le code) | écriture |
| `/memory-review` | un référent **fusionne la branche dans `main`** (canonique) | gouvernance |
| `/memory-lint` | valider / nettoyer le format des faits (rapport + fix opt-in) | qualité |
| `/memory-refresh` | re-vérifier les faits périmés contre le code (re-stamp / corrige / retire) | qualité |
| `/memory-eval` | mesurer la qualité du rappel (recall@k, MRR) | qualité |
| `/memory-doctor` | diagnostiquer le branchement (clone, lien, dépôt distant) et la recherche sémantique, proposer les remèdes | diagnostic |

> **Normaliser, pas importer-sync.** `/memory-import` transforme de la doc brute en
> faits atomiques (frontmatter + 1 fait/fichier + ligne d'index). Le transport, c'est git.

---

## 7. Gouvernance = revue de branche (git seul)

La validation se fait **en git**, sans `gh`. `/memory-promote` pousse une **branche de
proposition** (`promote/…`) ; un **référent** la relit et la **fusionne dans `main`** via
`/memory-review`. Traçabilité et historique restent assurés par git.

Un fait peut être **gardé en local** via `metadata.local: true` (jamais promu, hors index, hors
compteur) ; `/memory-promote` propose une exclusion **ponctuelle** (cette fois) ou **durable** (pose
le drapeau) et construit sa branche dans un **worktree propre depuis `origin/main`** pour que l'index
poussé ne référence que les faits choisis.

```
/memory-promote  →  branche promote/<…> + commit + push
                       │
                       ▼
   Un RÉFÉRENT (≠ auteur) relit via /memory-review :
     git diff origin/main...origin/<branche>
                       │
              approuve │ refuse
                       ▼
     git merge --no-ff + git push origin main   →  canonique pour tous
```

### Règle de fusion (barrière)

**Protection de branche** sur `main` du vault (GitLab : Settings → Repository → Protected branches,
GitHub : Settings → Branches) : seuls les **référents** poussent sur `main`.

Ainsi un vibe coder ne pousse que des branches `promote/*` ; seul un référent fusionne. Pas
d'auto-validation (le référent n'est pas l'auteur). La validation compte **plus** avec des
vibe coders (ils produisent beaucoup de faits, dont des bancals).

---

## 8. Interface visuelle (en deux temps)

Claude Code ne **dessine pas** d'UI custom (c'est un terminal). Mais une commande peut
**lancer une interface externe** : un serveur local dont elle donne le lien, que l'utilisateur
clique pour ouvrir la page dans son navigateur. Pattern : l'IA **demande confirmation** avant de
lancer le serveur, puis relaie le lien sans rien ouvrir elle-même.

**Mise en œuvre actuelle : un mini-serveur local multi-vaults.** Le viewer est un petit serveur
`serve-viewer.py` (`http.server`, bind `127.0.0.1`) lancé par `/memory-ui` / `view.sh`, qui l'appelle
avec `--projet <dossier> <assets/viewer> <port>` et le réutilise s'il tourne déjà (fichier d'état
`pid:port:version` par slug de projet). Un serveur d'une autre version du plugin, ou d'une version qui
n'inscrivait pas la sienne, est arrêté (seulement si son PID est bien un `serve-viewer.py`) puis
relancé. Le serveur reçoit les vaults du projet (registre, `vue_vaults.py`) et chaque requête précise
le vault (`?v=<index>`, défaut 0). Au lancement, `view.sh` synchronise comme le hook de démarrage :
sans amont, rien n'est fait ni inscrit. Sinon `fetch` puis `merge --ff-only`, avec retrait des copies
déjà promues et nouvel essai si l'avance rapide est refusée. Seul un `fetch` en échec est inscrit
`SYNC` en échec. Une avance rapide refusée par des brouillons différents ne l'est pas (le hook les
met de côté). Délais bornés, `GIT_TERMINAL_PROMPT=0` : le lancement n'est jamais bloqué. Aucun accès
réseau côté serveur ni côté page, aucun navigateur ouvert par le script.

- **Front** : `assets/viewer/` (HTML, CSS, un script par écran, zéro dépendance, aucune étape de
  compilation), servi par `GET /assets/<nom>` (liste fermée, anti-traversal). Écrans : accueil (santé,
  brouillons, propositions, versions mises de côté, fraîcheur, journal), Faits, Brouillons, À
  revérifier, Propositions, Activité, Commandes, plus un sélecteur de vault. Tout texte venu d'un fait,
  d'une branche ou d'un auteur est affiché échappé.
- **Routes** : `GET /` (page et `DATA` injecté, sans chemin du clone), `GET /fact`, `GET /search`,
  `GET /api/faits|resume|activite|propositions|brouillons|a-reverifier|qualite|comparer`,
  `POST/PUT/DELETE /api/fact`, `POST /api/rename-domain`, `POST /api/similar` (lecture),
  `POST /api/action/<garder-mienne|garder-equipe|garder-suppression|revu|corriger-lint>`.
- **Actions de niveau 1** : copier une commande (`/memory-promote`, `/memory-review`,
  `/memory-refresh`, `/memory-doctor`, `/memory-plan`, `/memory-setup`, `/memory-lint`) pour tout ce
  qui demande Claude.
- **Actions de niveau 2** : actions directes du serveur pour ce qui ne demande pas de jugement (CRUD
  local, garder la version mise de côté, marquer un fait revu, correction mécanique du lint), chacune
  confirmée dans la page. Les versions traitées sont déplacées dans
  `~/.shared-memory/conflits/<clone>/traites/`, jamais supprimées.
- **Journal** : `~/.shared-memory/journal/<slug du clone>.jsonl`, une ligne JSON `{date, type,
  message}` (types `SYNC PROM FUS BROU COTE LINT REVU FAIT BRANCH`), écrit par les hooks, `view.sh` et
  le serveur, raccourci aux 500 dernières lignes par le seul hook de démarrage (`journal.py`).
  L'écran Activité y ajoute l'historique git de la branche d'équipe, en phrases lisibles
  (`vue_etat._historique`) : `FUS` pour une fusion (« Fusion par Alice : faits apportés »), `PROM`
  pour un commit arrivé par une fusion (« Proposition de Alice : faits »), `COMMIT` pour un commit
  fait directement sur la branche d'équipe. Les entrées sont regroupées par jour et chaque
  étiquette a sa légende au survol.
- **Sécurité** : localhost uniquement, validation anti-traversal (`realpath` dans le vault), ne
  sert que des `.md`, et **anti DNS rebinding** : toute requête dont l'en-tête `Host` n'est pas
  `127.0.0.1:<port>` ou `localhost:<port>` reçoit un 403 (sinon un site tiers résolu vers
  127.0.0.1 pourrait lire le vault et le jeton d'écriture servi par `GET /`).

`http://localhost:PORT` est plus fiable que `file://wsl.localhost` sous WSL2.

**Écriture LOCALE (étage 1), jamais vers le canonique.** La vue expose un **CRUD local** :
créer / éditer / supprimer / déplacer un fait, renommer un domaine, via des routes `/api/*`
(`POST`/`PUT`/`DELETE`) qui écrivent **uniquement dans le clone** (working copy, brouillons), puis
appellent `reshard`. Un `PUT` garde la date `reviewed` d'origine (seulement si c'est une date
`AAAA-MM-JJ` valide) et ne la passe à aujourd'hui que sur demande explicite (`"verifie": true`, case
« J'ai vérifié ce fait contre le code » du formulaire Modifier, décochée par défaut). Un déplacement
ne la change jamais. Sécurité : bind `127.0.0.1`, contrôle de l'en-tête `Host` sur toutes les
routes, **jeton same-origin** (`X-SM-Token`) exigé sur les écritures, anti-traversal. **Rien n'est poussé** : le canonique passe toujours par
`/memory-promote` → `/memory-review` (revue de branche). Donc **aucun git dans l'UI, aucune
écriture vers le canonique** : la barrière de gouvernance tient. Un chat-agent embarqué reste
écarté, le « chat connecté à Claude », c'est Claude Code lui-même.

La vue n'ouvre aucun navigateur : `view.sh` affiche un lien `http://127.0.0.1:PORT/` et l'utilisateur
le clique. Un serveur localhost lancé dans WSL2 est joignable depuis le navigateur Windows (forwarding
automatique).

---

## 9. Schéma d'ensemble

```
╔═══════════════════════════════════════════════════════════════════════╗
║  REPO PLUGIN (outil, PUBLIC)        REPOS VAULT (mémoire, privés, N)   ║
║  • skills /memory-*                 • Vault équipe 1 (projet A)        ║
║  • viewer (mini-serveur local)      • Vault équipe 2 (projet B)        ║
║  • scripts git/symlink/open         • … (MEMORY.md + faits .md)        ║
╚═══════════════════════════════════════════════════════════════════════╝
        │ installé une fois              ▲ pull (lecture) / push validé (écriture)
        ▼                                │
   ┌─────────────────────── poste utilisateur (dans WSL2 / macOS) ──────────────────┐
   │  Claude Code  ──exécute──►  skills mémoire                                      │
   │  registre par-user : slug → vault → clone → symlink                            │
   │  ~/.claude/projects/<slug>/memory  ──symlink──►  clone du vault du projet      │
   └────────────────────────────────────────────────────────────────────────────────┘
```

---

## 10. Risques (non techniques, décisifs)

- **Discipline.** Si personne ne lance `/memory-promote` ni `/memory-review`, le canonique se fige
  et devient obsolète. **Atténué** par les **hooks de session** (§12 « Boucle vivante ») : synchro
  automatique au démarrage + rappel de promotion au démarrage. Reste à trancher côté
  équipe : qui est référent, à quelle fréquence valide-t-il.
- **Versionnage du plugin.** Une mise à jour de l'outil doit être re-pull par chacun.
- **Confiance.** Le repo plugin est **public** et exécute git, lance un serveur local et
  des scripts → garder le code lisible et **sans aucun secret**.
- **Vault privé.** Ne jamais committer le contenu mémoire dans le repo public du plugin.

---

## 11. Décidé / à décider

**Décidé :**
- Substrat = fichiers + git (pas d'outil de sync maison).
- Outil = plugin Claude Code (pas d'app desktop séparée).
- Multi-vault : un vault privé par équipe/projet, plugin unique, registre par-user.
- Deux étages (local libre / canonique gouverné).
- **Gouvernance = revue de branche git** (sans `gh`) : `/memory-promote` pousse une branche,
  `/memory-review` la fusionne ; `main` protégée (push restreint aux référents).
- **Registre = JSON local** par machine (pas de BDD).
- **Nommage vault = `<projet>-memory`**, privé, dans le groupe (GitLab) ou l'organisation (GitHub) de l'équipe.
- **Distribution du plugin = repo public**, install **locale** par script `install.sh`
  (clone + activation par chemin local). `marketplace.json` ≠ catalogue public (aucun
  listing). Vaults restent privés.
- Interface : **mini-serveur local** (`serve-viewer.py`, `http://localhost`), le mode HTML statique
  `file://` a été **retiré**. **CRUD local des faits** dans l'UI (créer/éditer/supprimer/déplacer,
  renommer un domaine) écrivant **uniquement dans le clone** (étage 1, jeton same-origin) ; **aucune
  écriture vers le canonique, aucun git dans l'UI** : la promotion reste `/memory-promote` →
  `/memory-review`. Pas de chat embarqué. Voir §8 et §12.
- **Sharding par domaine** (carte + sous-index compacts) + **`reshard.py`** (redécoupage récursif) ;
  **recherche sémantique `search_memory`** (serveur MCP, fastembed optionnel, repli grep) +
  **`/memory-doctor`** pour les prérequis. Voir §12.

- Repo plugin : `github.com/Manguet/shared-memory` (public).
- Vault : emplacement/hébergement libres ; **catalogue de vaults disponibles** pour le setup.
- Promotion = faits `type: project`, `reference` et `feedback` choisis par l'auteur (jamais `user` ni `local: true`).
- **Catalogue de vaults** = `skills/memory-setup/references/vaults.md` (dans le repo plugin).
- **Déclencheur de promotion** = rappel au démarrage (brouillons laissés par la session précédente) / `/memory-promote` explicite.

**À décider :**
- Nombre d'approbations requis pour merger (1 par défaut, ou 2 pour plus de rigueur).

---

## 12. Sous-systèmes livrés (sharding, recherche, reshard, doctor)

Ces couches ont été ajoutées **après** la conception initiale ci-dessus ; elles n'en changent pas
les principes (substrat fichiers + git, deux étages, gouvernance par branche). Elles optimisent la
**lecture** et le **passage à l'échelle**.

### Sharding par domaine
Le vault n'est plus plat : `MEMORY.md` est une **carte de domaines** (chargée au démarrage, bornée
en taille) ; chaque domaine a un **sous-index compact** `index/<domaine>.md` (1 ligne/fait, lu à la
demande) ; les faits vivent dans `<domaine>/<fait>.md`. Détail et format :
[`docs/domain-convention.md`](domain-convention.md).

### `search_memory` : recherche sémantique (MCP)
Un **serveur MCP** (`scripts/mcp-server.py`, déclaré dans `.mcp.json`) expose l'outil
`search_memory(query, k)` que Claude appelle en session. **Embeddings locaux optionnels** (fastembed,
modèle **multilingue**) avec **store hors vault** (`~/.shared-memory/embeddings/`) à fraîcheur lazy
par hash ; **repli par mots-clés** automatique si fastembed est absent (drapeau `vector_inactive`) :
les mots de la question, sans accents ni mots vides, réduits à leur racine, classent les faits.
L'outil renvoie au plus 5 **pointeurs** compacts `{file, name, score}`, **jamais le corps** :
*l'index aiguille, le fait reste la source*, Claude relit le fait avant d'affirmer. Sont écartés
les résultats à plus de 0,10 du meilleur score, et tout si le meilleur est sous 0,20 (seuils
calibrés sur une mémoire réelle). Le démarrage de session demande à Claude de passer par
`search_memory` avant d'ouvrir l'index, et signale l'absence de fastembed.

**Service de recherche du poste.** Le modèle (1,8 s et ~700 Mo à froid) est chargé **une seule
fois par poste**, dans un processus partagé par toutes les sessions et tous les projets
(`scripts/sm_service.py`). Il écoute `127.0.0.1` sur un port libre (Linux, macOS et Windows), et
chaque requête porte un jeton aléatoire rangé avec le port dans `~/.shared-memory/run/service.json`
(lisible par l'utilisateur seul) : un autre compte du poste ne peut pas interroger la mémoire.
Chaque requête porte le dossier du projet, le service retrouve le vault. Il est lancé en fond à la
demande (ouverture d'une session, premier message), au plus une tentative toutes les 15 s, et
s'arrête seul après 30 minutes sans requête. Un service d'une autre version du plugin est arrêté puis
remplacé. `search_memory` l'attend jusqu'à 10 s au premier appel, et se replie sinon sur les
mots-clés en local, sans jamais charger le modèle dans la session. `SHARED_MEMORY_SERVICE=0`
désactive le service sur un poste (aucun modèle en mémoire).

**Recherche automatique à chaque message.** Le hook `UserPromptSubmit` (`scripts/hook-prompt.py`)
pose le message de l'utilisateur au service et reçoit 3 pointeurs au plus en 50 à 70 ms, qu'il
glisse à Claude en contexte, avec les chemins absolus des faits et la consigne de les lire avant
d'affirmer. Si le service ne tourne pas, il le lance pour le message suivant. Il se tait sans service, sans
recherche sémantique (le repli par mots-clés injecterait du bruit), sans résultat au-dessus des
seuils, pour une commande `/` ou `!`, ou pour un message de moins de 3 mots. Un fait déjà signalé
dans la session ne l'est plus (`vus-<session>`, oubliés après 7 jours). Le hook ne bloque jamais le
message : délai d'une seconde au plus, sortie toujours en succès.

Mesure du 08/12/2026 sur 20 faits réels et 20 questions reformulées : le bon fait arrive en tête
18 fois sur 20 en sémantique, contre 11 fois sur 20 en lisant les faits guidé par l'index, pour
environ 38 % de tokens en moins en moyenne. L'ancien repli grep, qui cherchait la phrase entière,
ne trouvait rien. Le nouveau repli par mots-clés trouve le bon fait 18 fois sur 20 (9 fois en tête).

### `reshard.py` : redécoupage récursif
Maintient l'invariant « ≤ ~150 faits directs et ≤ ~150 sous-dossiers par dossier » : un domaine trop
gros est scindé récursivement en sous-domaines (`part-xx`), tous les `index/**` sont régénérés.
**Idempotent** et **préserve** la carte `MEMORY.md` curée (intro, « Patterns & Conventions ») :
il n'y ajoute qu'une ligne par domaine manquant, sans rien modifier ni retirer.
Appelé par `/memory-import` et `/memory-promote` (filet de sécurité de lisibilité).

**Sous-domaines sémantiques** : `reshard` reconnaît les dossiers nommés par l'humain
(`mailing/transactionnel`) et les **préserve** ; il n'applique le découpage mécanique `part-NN` que
sur les **faits directs** d'un dossier qui dépassent le seuil (hybride). `part-NN` est un nom réservé.
Le domaine d'un fait = son chemin moins les segments `part-NN`. Le formulaire du viewer propose les
sous-domaines existants (combobox autocomplete) et permet d'en créer ; un fait homonyme d'un
sous-domaine frère est refusé.

### `/memory-doctor` : pas de dégradation silencieuse
`scripts/doctor.py` diagnostique les prérequis de la recherche (python, `fastembed`, modèle,
`.mcp.json`) avec un **remède** par manque ; le skill présente le diagnostic et **propose** les
installs (l'utilisateur valide). Sans fastembed, la recherche tourne en grep **et le signale** :
jamais de dégradation invisible.

Avant la recherche, `scripts/doctor-link.sh` vérifie le **branchement** du projet : vault déclaré
et cloné, lien mémoire vers le clone, dépôt distant joignable (`git ls-remote`, sans fetch), clone
qui suit bien le vault déclaré. Chaque `KO` porte son remède (`/memory-setup`, ou `/memory-unsetup`
puis `/memory-setup`). Le hook de démarrage nomme le problème et renvoie vers `/memory-doctor`, et
non vers `/doctor`, qui est le diagnostic de Claude Code et ne connaît pas le vault.

> Note d'échelle : prouvé sur un vault synthétique (9 300 faits), récupération top-5 = 100 %,
> latence de recherche < 10 ms à taille réelle (≤ 100 faits).

### Boucle vivante : hooks de session
Deux **hooks plugin** referment la boucle sans discipline manuelle. `SessionStart` : synchro
**best-effort** (time-boxée, non destructive, et **seulement si un remote `origin` existe**) pour ne
pas travailler sur une mémoire périmée : `git fetch`, puis `git merge --ff-only @{u}`.

**Brouillons déjà canoniques.** Après `/memory-promote` puis la fusion par un référent, les faits
promus sont encore dans la working copy de l'auteur (non suivis, ou modifiés s'il s'agissait d'une
édition). Ils bloqueraient l'avance rapide (« fichiers non suivis seraient effacés »). Entre le
fetch et la fusion, `sm_clear_promoted_copies` (`scripts/lib.sh`) retire donc les copies **identiques
octet pour octet** à la version de l'amont, ainsi que les `index/**` (dérivés). Un fait dont la
**version locale diffère de celle de l'équipe** (retouché depuis sa promotion, ou proposition
refusée au profit d'une autre) est **mis de côté** (`sm_set_aside`) : copié dans
`~/.shared-memory/conflits/<vault>/<date>/<chemin>`, copie vérifiée, puis remis dans la version de
HEAD. La synchro passe alors et l'auteur reçoit le reste des faits de l'équipe. Au banc à deux
auteurs, un seul fait en désaccord bloquait sinon toute la synchro (« 14 à récupérer »). Le rappel
nomme les faits et le dossier, et le contexte donne à Claude les deux chemins pour comparer quand
l'utilisateur le demande. Si la copie échoue, rien n'est touché et l'ancien message « synchro
bloquée » s'affiche. Aucune donnée n'est perdue. Si HEAD a avancé, `reshard` régénère les index pour y réintégrer les brouillons restants, et
le compteur « non promu » est calculé **après** la synchro. Une copie locale dont le contenu exact
vient d'arriver **à un autre chemin** est aussi retirée : à la promotion, un fait écrit à la racine
est rangé dans un domaine et renommé en `<name>.md` par `reshard`. Comme la sortie d'un hook `SessionStart` n'est **pas
affichée** dans le terminal (elle n'alimente que le contexte du modèle), le hook la formule en
**instruction** : Claude **affiche en première réponse** un **rappel compact** : résumé du vault
(`digest.py --summary` : « N faits (domaines…) »), nombre de faits à récupérer / non promus
(« pense à `/memory-promote` »), et un **nudge `/doctor`** si une **vérif santé** légère
(`sm_health_issues` : git/python présents, clone du vault versionné, lien mémoire câblé, synchro
réussie) remonte un problème. Un échec de synchro déjà expliqué par des faits bloquants ne déclenche
pas ce renvoi générique. Le **digest complet** suit en contexte silencieux pour amorcer le modèle.
`SessionEnd` : Claude Code n'affiche pas sa sortie (constaté). Le hook note donc sur le poste la date
et le nombre de brouillons laissés (`~/.shared-memory/fin-de-session/`), et le démarrage suivant
le dit : « Faits laissés en brouillon à la fin de ta session du <date> ». Tout est silencieux si le projet n'est pas branché ou en
cas d'échec (jamais bloquant). Script : `scripts/hook-memory.sh`.

### Fraîcheur (anti-péremption)
Chaque fait porte `metadata.reviewed` (date de dernière vérification). Stampée à la création, à
la promotion et à la revue. Dans la vue, modifier ou déplacer un fait garde sa date d'origine, sauf
si la case « J'ai vérifié ce fait contre le code » est cochée. Un fait non vérifié depuis ≥ 90 j (ou sans date) est signalé « à
revérifier » (badge + vue dédiée dans le viewer, surface dans `/memory-list`). Le but : la confiance
ne s'érode pas en silence, un fait périmé est visible.

### Dédup sémantique (anti-doublon)
À la création d'un fait (`/memory-import`, CRUD du viewer), `embed.find_similar` signale les
quasi-doublons (cosine ≥ 0.80, fastembed optionnel) → l'humain met à jour le fait existant plutôt
que d'empiler. On **signale, jamais on ne fusionne** (gouvernance). Scan global d'un vault déjà
peuplé : hors scope (évolution).

### Amorçage à froid (`/memory-seed`)
Un vault vide n'a aucune valeur. `/memory-seed` le **peuple** depuis les sources humaines du projet
(CLAUDE.md, doc) : extraction de faits atomiques (conventions d'import), **dédup** contre l'existant
(`similar.py`), **confirmation** avant écriture, brouillons (étage 1) → `/memory-promote`. Pas de
scan de code (les faits restent humains et vérifiables).

### Digest au démarrage (rappel automatique)

Nativement, seule la **carte** `MEMORY.md` (les domaines) est chargée au `SessionStart` :
**pas le contenu des faits**. Le **digest** comble ce trou : `scripts/digest.py`
(`build_digest(vault, max_lines=120)`) lit le vault (réutilise `collect_facts`) et émet, via
`hook-memory.sh start`, **une description d'une ligne par fait, groupée par domaine**, avant le
rappel synchro/promote. Claude **sait** alors ce qui existe et lit le fait quand le sujet arrive,
**sans qu'on le lui demande** : le rappel devient quasi mains-libres.

C'est **borné** (principe du sharding) : sous `max_lines` (120), digest complet ; un fait périmé
(`reviewed` ≥ 90 j ou absent, cf. fraîcheur SP2) porte la mention **« (à revérifier) »** ; la section
« Patterns & Conventions » de `MEMORY.md` est jointe. Au-dessus du budget → digest **dégradé**
(domaines + comptes + renvoi `search_memory`/`/memory-list`). **Pur lecture de fichiers, aucun
fastembed** : marche toujours, coût borné (~2 k tokens au pire), zéro coût par message.

## 13. Lint & normalisation des faits

Le format d'un fait peut **dériver** dans le temps (frontmatter à plat hérité, champ requis oublié,
date mal formée, `name` en double). `/memory-lint` (moteur `scripts/lint.py`) **détecte** ces
problèmes et **corrige mécaniquement** la seule dérive sûre : un frontmatter à plat
(`type:`/`reviewed:` de premier niveau) est réécrit sous un bloc **`metadata:`** canonique.

- **`lint_vault(vault)`** renvoie une liste de *findings* `{file, rule, severity, fixable, message}`
  (6 règles `error`, 9 `warn` dont une seule `fixable`, parmi lesquelles `machine_path`, cf. §18). **`apply_fixes`** n'applique que les
  findings `fixable=True` (`flat_frontmatter`), de façon **idempotente**.
- **Rapport + fix opt-in** : le skill montre le rapport, applique la correction mécanique **après
  confirmation**, puis régénère les index (`reshard.py`). Le reste (`name` non-slug, doublons,
  description courte, wikilinks cassés, perso mal placé) est **signalé**, jamais réécrit, renommer
  ou déplacer casserait les pointeurs.
- **Garde-fou promote** : `/memory-promote` lance le lint avant le push et signale les erreurs
  (advisory, sans blocage dur).

Le format **canonique** d'un fait est le bloc `metadata:` imbriqué (cf. `assets/fact-template.md`,
`docs/domain-convention.md`). Le lint converge vers ce format ; il n'invente jamais de date
`reviewed` (dater reste un jugement, fait par `/memory-promote` à la vérification).

## 14. Résolution de conflits

La mémoire canonique se met à jour par `git merge` (revue). En concurrence, deux propositions
peuvent entrer en conflit. La clé : `index/**` est **dérivé** (régénérable par `reshard.py`),
`<domaine>/<fait>.md` est la **source**, `MEMORY.md` la **carte curée**.

`scripts/resolve-conflicts.py` (`classify_conflicts` + CLI) partitionne les fichiers en conflit :
- **`index/**`** → régénéré automatiquement (reshard) et stagé ;
- **`MEMORY.md`** → union automatique quand les conflits ne portent que sur des lignes de domaine
  (deux auteurs créent chacun un domaine, cas constaté au banc à deux auteurs). Toute autre
  retouche de la carte reste à l'humain.
- **faits** → arbitrage humain (véracité).

**Flux en deux temps** : l'outil ne régénère les index que lorsqu'il ne reste aucun conflit de
fait/carte (reshard ne lit jamais de marqueurs de conflit) ; sinon il les liste et sort en code 1.
Intégré à `/memory-review` (étape de fusion), avec `git merge --abort` comme échappatoire sûr.
La fusion se fait dans un **worktree temporaire** de `origin/main`, jamais dans le clone du
référent : ses brouillons et ses index régénérés y faisaient refuser la fusion. Le lint tourne sur
le résultat avant le push, ce qui révèle les doublons de `name` entre deux propositions.
Aucune fusion automatique du **contenu** d'un fait : choisir entre deux versions reste un jugement.

## 15. Cycle de vie des faits / re-vérification

La fraîcheur **signale** (« à revérifier » si `reviewed` ≥ 90 j ou absent), mais signaler ne suffit pas : sans
remédiation, la mention s'accumule. `scripts/stale.py` est la **source unique** de la règle de péremption
(`is_stale`, `days_old`, `STALE_DAYS = 90`), réutilisée par `digest.py` (DRY), et liste les faits
périmés (`stale_facts`, triés du plus vieux au plus récent).

`/memory-refresh` **ferme la boucle** : il liste les périmés, **confronte chaque fait
project/reference au code actuel**, puis **re-stampe** (`set_reviewed` → `reviewed = aujourd'hui`)
ceux encore vrais, **corrige** ou **retire** les autres. Les faits perso (`user`) sont
listés à juger (pas de code à vérifier). Tout est **brouillon (étage 1)** → `/memory-promote`.

Principe : **re-stamper signifie « vérifié », pas « existe »** : jamais de re-stampage en masse à
l'aveugle ; pas d'archivage automatique (retirer un fait est une décision humaine).

## 16. Mise à jour & désinstallation

Le **setup** crée, par projet, un **symlink** (`~/.claude/projects/<slug>/memory → clone`) et une
**entrée de registre** ; par machine, l'installateur crée `~/.shared-memory/{plugin,vaults,models,embeddings}`.
La désinstallation en est l'**inverse exact**, en **conservant les données** par défaut :

- **Par projet** : `/memory-unsetup` (→ `scripts/unlink-vault.sh`) : retire le symlink et l'entrée
  de registre, **garde le clone**. Un dossier mémoire n'est retiré que **si c'est un symlink**
  (`[ -L ]`), jamais une vraie mémoire locale.
- **Machine** : `scripts/uninstall.sh [--purge]` : débranche tous les projets, retire le plugin et
  les caches. Les clones de vault sont **gardés** sauf `--purge` (qui supprime aussi les données et
  d'éventuels brouillons non promus). Un script ne peut pas lancer `/plugin uninstall` → on guide.

**Mise à jour** : `install.sh` fait déjà un `git pull` du plugin s'il est déjà cloné, « update » =
relancer l'installateur + `/reload-plugins`. Les fonctions registre (`sm_symlink_for_slug`,
`sm_registry_slugs`, `sm_unregister`) sont partagées par les deux scripts et testées.

## 17. Évaluation du rappel

Tout vise à ce que **le bon fait remonte au bon moment** ; `scripts/eval-recall.py` le **mesure**.
Pour des cas `{query, expect}`, il interroge le **vrai** chemin de recherche (`embed.search`, comme
`search_memory`) et calcule **`recall@k`** (le fait attendu est-il dans le top-k ?), **`MRR`** (à
quelle hauteur ?) et **`rang #1`** (discriminabilité : un fait souvent masqué par un autre = descriptions
confusables).

- **`auto_cases`** : éval automatique (chaque description sert de requête → son fait doit ressortir),
  repère la retrievabilité et les doublons.
- **`/memory-eval`** : Claude génère des **requêtes réalistes** par fait (pas la description brute) →
  éval → **ratés** + pistes de remédiation (`/memory-lint` pour les descriptions, dédup pour les
  confusables, `/memory-doctor` pour activer fastembed, `/memory-refresh` pour les faits périmés).

L'éval est **diagnostique** (pas de seuil/gating) et **honnête** : en repli **grep** (sans fastembed),
le recall est un proxy lexical faible, signalé dans le rapport. Le moteur est **lecture seule**.

## 18. Portabilité entre postes

Chacun installe ses projets où il veut, et lance Claude Code depuis le dossier de son choix (racine
du projet, sous-dossier d'une API, worktree). La mémoire native est rangée **par dépôt git** :
constaté sur Claude Code 2.1.339, une session lancée dans `<repo>/.test__slug` utilise
`~/.claude/projects/<slug de repo>/memory`, alors que sa transcription est rangée sous le slug du
dossier de lancement. Les sous-dossiers et les worktrees d'un dépôt partagent donc sa mémoire, mais
chaque **sous-dépôt** (les API de mc3-local, par exemple) a la sienne. `sm_memory_root` reproduit la
règle : racine du dépôt git principal (via `--git-common-dir`, pour les worktrees), sinon le dossier
lui-même. Trois mécanismes rendent le branchement indépendant du poste.

**Le projet déclare son vault.** Un fichier `.shared-memory.json` **committé dans le repo du code**
porte l'URL du vault :

```json
{ "vault": "git@gitlab.exemple.fr:equipe/projet-memory.git" }
```

Il est identique sur tous les postes. L'identité du projet voyage avec le code, pas avec un chemin.
Il remplace le catalogue `references/vaults.md` du plugin public, qui ne doit pas lister d'URL
internes. `sm_project_vault_decl` le cherche en remontant depuis le dossier de lancement, donc un
sous-dossier ou un worktree le trouvent aussi. `setup-vault.sh` lit l'URL dans ce fichier quand on
ne la lui donne pas.

**Le hook branche les nouveaux dépôts.** Au `SessionStart`, si le projet déclare un vault :

| Situation sur ce poste | Action du hook |
|---|---|
| Vault jamais cloné | rien, rappel « lance `/memory-setup` » (le premier clone reste volontaire) |
| Clone présent, dossier mémoire de la session absent ou vide | lien créé + entrée de registre, rappel « branchée automatiquement » |
| Clone présent, mémoire locale non vide | rien, rappel « lance `/memory-setup` » (qui la sauvegarde) |
| Déjà branché | rien |

Le clone est retrouvé par l'URL (registre, puis emplacement par défaut si son remote correspond).
Rien n'est jamais déplacé ni supprimé : seul un dossier vide est remplacé par le lien.

**Le registre est indexé par racine de dépôt.** Le registre enregistre la racine du dépôt
(`project_dir`). Les skills et le serveur MCP retrouvent le clone par chemin, depuis n'importe quel
sous-dossier (`sm_vault_clone_for_dir`, `vault_clone_for_dir`), le slug ne servant plus que de
repli. Le slug remplace **chaque** caractère non alphanumérique par `-` (`/x/.cfg` → `-x--cfg`),
comme Claude Code. Le chemin de transcription (`transcript_path`) ne doit pas servir à trouver la
mémoire : il suit le dossier de lancement, pas le dépôt.

**Les faits ne contiennent pas de chemins de poste.** La règle de lint `machine_path` signale, dans
les faits partagés (ni `user` ni `local: true`), les chemins `/home/…`, `/Users/…`, `~/…` et
`C:\…`. `/memory-promote` les réécrit relativement à la racine du projet quand ils sont dans le
projet, et propose de garder le fait en local quand ils pointent ailleurs.

## 19. Cohabitation avec l'écriture native de Claude Code

Claude Code ne connaît pas la structure du vault. Observé sur 2.1.339 (bac à sable, demande
« retiens que… ») : il écrit le fait **à la racine** (`user_reponses_courtes.md`), ajoute **une
ligne par fait dans `MEMORY.md`** (`- [Réponses courtes](user_reponses_courtes.md) …`) et des
champs de session au frontmatter (`originSessionId`, `modified`, `node_type`). Point positif : le
digest du démarrage lui a fait reconnaître deux faits déjà connus de l'équipe, qu'il n'a pas
réécrits.

Laissées telles quelles, ces lignes font grossir la carte sans borne (le coût du démarrage n'est
plus plafonné) et **bloquent la synchro** : `MEMORY.md` est suivi par git, donc la première
modification d'un collègue (un nouveau domaine) empêche l'avance rapide.

Trois parades, de la prévention au rattrapage :

- **Consigne au démarrage.** Après le digest, le hook rappelle à Claude les règles d'écriture :
  fait partageable dans `<domaine>/<name>.md`, fait perso en `user_<name>.md` avec
  `metadata.local: true`, jamais de modification de `MEMORY.md` ni de `index/`.
- **Nettoyage de la carte.** Avant la synchro, `memory-hygiene.py strip-pointers` retire de
  `MEMORY.md` les lignes « pointeur de fait » **ajoutées depuis HEAD**. Rien n'est perdu : le fait
  garde son contenu et sa description. Une ligne déjà committée (curation humaine), un lien vers
  `index/` ou toute autre modification locale sont conservés. Sans version committée, rien n'est
  touché.
- **Frontmatter allégé à la promotion.** `/memory-promote` lance `memory-hygiene.py
  clean-frontmatter` sur la copie locale **avant** de la recopier dans le worktree : la version
  promue et la copie locale restent identiques, donc la synchro après fusion les reconnaît.

**Domaines de la carte.** Un domaine créé par Claude ou par le viewer n'apparaissait jamais dans la
carte (seul un humain l'y ajoutait). `reshard` ajoute désormais une ligne `- <domaine> →
index/<domaine>.md` pour chaque domaine absent, sans toucher au reste. Le nettoyage du démarrage
retire aussi ces lignes générées quand elles sont ajoutées localement depuis HEAD, et le hook lance
`reshard` après chaque synchro pour les remettre : la carte locale est complète et ne bloque
jamais l'avance rapide. Sur `main`, ces lignes arrivent par la promotion (reshard dans le worktree).

**Résumé du démarrage.** Les faits `user` et `local: true` ne sont pas comptés comme faits
d'équipe : « 4 faits d'équipe (conventions, outillage), 3 perso ».

**Chemin du plugin dans les skills.** Claude Code remplace `${CLAUDE_PLUGIN_ROOT}` dans le texte
d'un skill par le chemin du plugin, mais pas une variante avec modificateur shell (`%/` pour ôter
une barre finale, par exemple), qui
arrivait littéralement dans les commandes (la variable n'existe pas dans le Bash de la session).
Les skills utilisent donc uniquement la forme exacte, entre guillemets.


**Repère textuel, sans emoji.** Les messages du hook et des skills commencent par `[shared-memory]`
pour qu'on voie quand le plugin parle ou quand un skill tourne (`[shared-memory] /memory-promote :
démarrage.` puis `... : terminé.`). Ils ne contiennent ni emoji ni tiret cadratin : un fait périmé
porte « (à revérifier) », une alerte commence par « Attention ». Le test `test_no_emoji.py` le
vérifie. Seuls les fixtures qui reproduisent l'écriture native de Claude Code gardent son tiret.

**Couleur.** Le texte du hook passe par Claude, qui le recopie : des codes couleur n'y survivraient
pas. Le repère est donc écrit entre accents graves (`` `[shared-memory]` ``), que Claude Code
affiche dans la couleur du code de son thème, et ce qui vient de la mémoire est en gras. Essai :
avec `SHARED_MEMORY_SYSTEM_MESSAGE=1`, le hook répond en JSON. Claude Code affiche alors lui-même
le rappel (champ `systemMessage`, sans markdown), et le digest passe en `additionalContext`.
Comparé dans le bac à sable : l'option par défaut (accents graves) reste la seule en couleur,
l'essai `systemMessage` s'affiche dès l'ouverture mais en gris, précédé de « SessionStart:startup
says: ». Le défaut est conservé.

**Faits cités.** Les règles d'écriture du démarrage demandent aussi à Claude de signaler un fait de
la mémoire quand il le cite (repère ou nom du fait entre accents graves) et de ne jamais compter
les faits perso comme mémoire d'équipe (constaté : « 7 faits dans la mémoire d'équipe » pour 4
faits d'équipe et 3 perso).

---

## 20. Découpage en vaults (`/memory-plan`)

Le bon découpage dépend du projet : un dépôt seul n'a besoin que d'un vault, un espace qui en
englobe des dizaines (mc3-local : 149 dépôts, une équipe principale, la paie à part) en demande
souvent plusieurs. Rien n'est donc écrit en dur : l'outil propose, l'équipe décide.

**Racine du projet** (`scripts/sm_workspace.py`). Depuis n'importe quel dépôt, la racine est le
dépôt englobant le plus haut **sur le même serveur git**, jamais au-dessus de HOME (un dépôt sans
remote est rattaché à l'espace qui l'englobe). Ouvrir `compta/rib` ou `commun/tableau-de-bord`
mène donc à la même racine. Si le dépôt n'est englobé par aucun autre, `/memory-plan` liste les
dossiers parents et leur nombre de dépôts, et l'utilisateur choisit.

**Parcours.** Les worktrees liés ne comptent pas comme des dépôts, les dossiers `vendor`,
`node_modules`, `var`, `cache` sont sautés sauf s'ils sont eux-mêmes des dépôts, et la recherche des
racines candidates ne parcourt chaque dossier qu'une fois.

**Analyse** (`scripts/plan-vaults.py`, lecture seule, sans réseau). Pour chaque dépôt : hôte et
groupe du remote, activité sur 180 jours, paquet et dépendances (composer, npm). Les auteurs sont
hachés avec un sel tiré au hasard à chaque exécution : seuls des effectifs sortent. Les groupes
dont les équipes se recoupent (Jaccard ≥ 0,3, bonus si un groupe dépend de l'autre) forment un
vault, les groupes deviennent ses domaines. Les dépôts d'un autre serveur, sans remote ou sans
commit récent sont proposés en exclus. La racine et les dépôts qui en contiennent d'autres ne sont
jamais exclus ni regroupés : ils vont au vault par défaut, et aucun autre vault ne monte sur leur
dossier. Les noms proposés sont utilisables tels quels comme noms de dépôt (`Mon été` donne
`mon-ete-memory`).

**Déclaration étendue** (`.shared-memory.json` à la racine, committé) :

```json
{"vaults": [{"nom": "mc3-memory", "url": "…", "defaut": true, "dossiers": ["ng/apis"], "domaines": ["compta"]},
            {"nom": "paie-memory", "url": "…", "dossiers": ["ng/paie"]}],
 "exclus": ["ng/mobile"]}
```

Le préfixe de dossier le plus long gagne (par segments, `apis` ne couvre pas `apisx`), `exclus`
l'emporte à longueur égale, le vault `defaut` reçoit le reste. Sans vault `defaut`, un dépôt non
couvert n'est rattaché à rien et le démarrage n'en parle pas (le découpage existe). L'ancien format
`{"vault": url}` reste lu tel quel. Les préfixes sont normalisés (`./a/` vaut `a`). Un fichier
illisible ou sans vault utilisable ne lève jamais d'erreur : le démarrage renvoie vers
`/memory-doctor`, qui le signale, au lieu de reproposer un découpage.

**Racine qui n'est pas un dépôt** (dossier de projets) : `--ecrire` dépose une déclaration dans
chaque dépôt couvert, avec les dépôts qu'il contient et qui vont ailleurs ou sont exclus. Rien
n'est écrit dans un dépôt exclu (souvent un clone tiers) : son exclusion est notée sur le poste
(`plan-state.json`).

**Brouillon.** Un découpage validé dont les URL des vaults manquent est gardé sur le poste
(`--brouillon`, dans `brouillons/<slug de la racine>.json`). Le démarrage dit alors « Découpage en
attente des URL des vaults » au lieu de reproposer une analyse, `/memory-plan` le reprend
(`--reprendre`), et `--ecrire` le supprime.

**Démarrage.** Sans vault déclaré ni branché, dans un dépôt git, le hook propose `/memory-plan`
une fois par racine. « Plus tard » est noté sur le poste (`plan-state.json`), et vaut aussi pour
les dépôts d'un dossier parent choisi comme racine. Une fois la
déclaration poussée, chaque dépôt couvert se branche seul sur le clone du vault, et plusieurs
dépôts d'un même vault partagent le même clone. `/memory-promote` propose en premier les domaines
déclarés pour le dépôt.
