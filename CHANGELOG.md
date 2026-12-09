# Changelog

Les changements notables de shared-memory, du plus récent au plus ancien. Les versions suivent
le [versionnage sémantique](https://semver.org/lang/fr/).

## 2.1.0

### Ajouté

- **Un seul service de recherche par poste**, partagé par toutes les sessions Claude Code et tous
  les projets. Le modèle d'embeddings (environ 700 Mo) n'est plus chargé qu'une fois. Le service
  écoute `127.0.0.1` avec un jeton lisible par l'utilisateur seul, démarre à la demande et s'arrête
  après 30 minutes sans requête. `SHARED_MEMORY_SERVICE=0` le désactive sur un poste.
- **Script d'installation de la recherche sémantique** (`scripts/installer-recherche.py`), pour
  Linux, macOS et Windows. Il choisit la bonne commande pip (dossier utilisateur quand le Python
  est géré par le système) et télécharge le modèle du plugin. `/memory-doctor` le propose.
- **`ACCESSIBILITY.md`** : engagement, ce qui est en place dans la vue, limites connues.
- **CI sur Linux, macOS et Windows**, tests en parallèle (moins d'une minute sur Linux). Les trois
  systèmes tournent sur chaque pull request et sur `main`.

### Changé

- **macOS** : `timeout` remplacé par une limite en bash pur, `~` affiché sans `\` (bash 3.2).
- **Windows** : Python forcé en UTF-8 et fins de ligne LF dans tous les scripts. Un poste Windows
  ne peut plus abîmer les accents ni passer les faits du vault en CRLF. L'usage recommandé est WSL
  (voir `INSTALL.md`). Claude Code lancé directement sous Windows n'est pas encore pris en charge.
- **Vue locale** : seuil de fraîcheur fourni par le serveur, titre de niveau 1 sur l'accueil,
  compteurs du menu lus avec leur libellé, page ouverte même avec un `?v=` périmé.
- **Lancement de la vue** : le serveur est reconnu par son projet (un PID réattribué n'est jamais
  réutilisé ni arrêté) et son erreur s'affiche s'il ne démarre pas.

### Corrigé

- **Sécurité** : un seul contrôle de chemin dans le serveur de la vue, et le dossier `.git` du vault
  n'est plus jamais lu, modifié ni supprimé (alertes CodeQL « path injection »).
- Un lint en échec n'est plus présenté comme « aucun constat ».
- Une version mise de côté illisible est montrée au lieu d'être cachée.
- Les propositions sont triées par leur date réelle, fuseaux horaires compris.
- Une liste de suppressions vidée est archivée sous `traites/`, jamais effacée.
- Le raccourcissement du journal ne compte plus les lignes abîmées.

## 2.0.0

Reprise du dépôt à zéro, licence MIT.

### Ajouté

- **Nouvelle vue locale** (`/memory-ui`), style néon violet et menthe : accueil (état, à faire,
  fraîcheur, faits par domaine, journal), écrans Faits, Brouillons, À revérifier, Propositions,
  Activité et Commandes, sélecteur de vault.
- **Actions directes dans la vue**, toujours confirmées : garder sa version ou celle de l'équipe,
  marquer un fait comme revu, corriger automatiquement le format des faits. Aucune ne commit ni ne
  pousse.
- **Journal lisible** : phrases avec auteur et faits (« Proposition de Alice : export-comptable »),
  regroupé par jour, légende des étiquettes.
- **Recherche automatique à chaque message** : un hook glisse à Claude les faits pertinents pas
  encore vus, sans qu'il ait à les chercher.
- **Note au démarrage** quand la recherche sémantique est inactive, avec renvoi vers
  `/memory-doctor`.
- `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, modèles d'issue et de pull request.

### Changé

- `search_memory` renvoie au plus 5 pointeurs compacts et écarte les résultats peu pertinents.
  Sans fastembed, le repli cherche les mots de la question au lieu de la phrase entière. Mesure
  sur une mémoire réelle : environ deux fois moins de tokens pour trouver le bon fait.
- Modifier ou déplacer un fait garde sa date de revue, sauf si la case « J'ai vérifié ce fait
  contre le code » est cochée.

### Corrigé

- Faits mal encodés : leurs octets sont conservés au reshard, au re-tampon et au renommage de
  domaine.
- La vue ne s'ouvre plus en rouge à tort sur un vault sans dépôt distant ou juste après une
  fusion.
