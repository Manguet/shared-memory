# Contribuer à shared-memory

Merci de ton intérêt. Le dépôt n'accepte les changements que par pull request, relue par le
mainteneur avant fusion dans `main`.

## Avant de commencer

- Une faille de sécurité ne se signale pas dans une issue : suis [`SECURITY.md`](SECURITY.md).
- Pour un bug ou une idée, ouvre d'abord une issue avec le modèle adapté. On s'accorde sur le
  besoin avant d'écrire le code.

## Environnement

- `git`, `python3` (3.8 ou plus), `bash`. Aucune dépendance obligatoire : tout est en bibliothèque
  standard.
- Optionnel : `fastembed` pour tester la recherche sémantique, `node` pour les tests du front de la
  vue (ils sont sautés sans lui).

Lance la suite complète depuis la racine, avec un `HOME` temporaire pour ne rien écrire dans ton
vrai `~/.shared-memory` :

```bash
HOME="$(mktemp -d)" python3 -m unittest discover -s tests
```

## Règles du projet

- **Test d'abord.** Chaque changement de comportement arrive avec un test qui échouait avant.
- **Documentation avec le code.** Un changement visible met à jour le README, `docs/ARCHITECTURE.md`
  ou le skill concerné dans la même pull request.
- **Textes en français**, sans emoji ni tiret cadratin (vérifié par `tests/test_no_emoji.py`).
- **Messages de commit** courts, en français, qui disent ce qui change.
- **Pas de dépendance** ajoutée sans en discuter dans l'issue.
- **Sécurité de la vue locale.** Tout texte venu d'un fait, d'une branche ou d'un auteur est
  échappé. Le serveur écoute `127.0.0.1` seulement et exige le jeton pour toute écriture.

## Pull request

1. Crée une branche depuis `main`.
2. Fais passer la suite complète.
3. Ouvre la pull request en remplissant le modèle. La CI relance les tests.
