# Sécurité

## Signaler une faille

Merci de ne pas ouvrir d'issue publique pour une faille de sécurité.

Utilise le signalement privé de GitHub : onglet **Security** du dépôt, puis **Report a
vulnerability**. Le signalement n'est visible que par le mainteneur.

Indique si possible la version du plugin (`.claude-plugin/plugin.json`), les étapes pour
reproduire et l'impact constaté. Tu recevras une première réponse dès que possible.

## Périmètre

Le plugin tourne entièrement sur le poste de l'utilisateur :

- la vue locale (`/memory-ui`) écoute uniquement `127.0.0.1`, refuse tout en-tête `Host` étranger
  et exige un jeton pour toute écriture.
- le canal entre le hook de message et le serveur `search_memory` est un socket Unix lisible par
  l'utilisateur seul.
- la recherche sémantique (fastembed) calcule les embeddings en local, aucun fait n'est envoyé à un
  service tiers.
- les seuls échanges réseau sont les `git fetch` et `git push` vers le dépôt du vault configuré par
  l'équipe.

Sont notamment dans le périmètre : lecture ou écriture de fichiers hors du vault, exécution de code
via un fait ou un nom de branche, fuite du contenu du vault ou de chemins locaux, contournement du
jeton ou du contrôle `Host`.
