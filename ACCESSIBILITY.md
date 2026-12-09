# Accessibilité

## Engagement

shared-memory doit pouvoir être utilisé par toute l'équipe, y compris au clavier seul, avec un
lecteur d'écran ou avec une sensibilité au mouvement. La cible est le niveau AA des WCAG 2.1 pour
la vue locale.

## Périmètre

- **La vue locale** (`/memory-ui`) : une page web servie sur `127.0.0.1`. C'est la seule interface
  graphique du plugin, et l'objet de ce document.
- **Les messages dans Claude Code** (rappel de début de session, réponses des skills) sont du texte
  dans le terminal. Ils suivent l'accessibilité du terminal et de Claude Code. Le repère
  `[shared-memory]` est textuel, il ne repose jamais sur une couleur ou un emoji.

## Ce qui est en place dans la vue

- **Contrastes** mesurés sur toute la palette : 4,7:1 au plus bas (violet sur panneau clair),
  5,3:1 pour le texte secondaire, plus de 15:1 pour le texte principal.
- **Clavier** : toutes les actions sont des boutons, champs ou listes natifs. Le focus est visible
  (contour violet). La boîte de confirmation garde le focus, se ferme avec Échap et rend le focus à
  l'élément d'origine.
- **Lecteurs d'écran** : page déclarée en français, un titre de niveau 1 par écran, écran courant
  signalé dans la navigation (`aria-current`), compteurs lus avec leur libellé (« Faits, 4 »),
  icônes décoratives masquées, anneau de fraîcheur décrit (« 80 % à jour »), notifications
  annoncées (zone `aria-live`).
- **Couleur jamais seule** : chaque état coloré a aussi un texte (« Sain », « 2 à faire »,
  « Problème », « (échec) »). Les étiquettes du journal ont leur légende au survol.
- **Mouvement** : la seule animation (apparition des notifications) est coupée quand le système
  demande de réduire les animations.

## Environnements

Navigateurs récents sur ordinateur (Firefox, Chrome, Edge, Safari), sous Linux, macOS et Windows.
La vue n'est pas conçue pour le téléphone.

## Limites connues

- Pas encore de test complet avec un lecteur d'écran (NVDA, VoiceOver, Orca) par une personne qui
  l'utilise au quotidien. Les contrôles faits sont automatiques (noms accessibles, structure des
  titres, contrastes).
- Thème sombre uniquement, pas de thème clair ni de mode contraste élevé dédié.
- Les légendes des étiquettes du journal et le détail des problèmes de l'état passent par une
  infobulle (`title`), peu accessible au clavier. Le détail des problèmes est aussi écrit sous la
  ligne « À faire ».

## Signaler un obstacle

Ouvre une issue avec le modèle « Idée ou amélioration » en décrivant l'écran, ce que tu cherchais
à faire, ton navigateur et ton aide technique (lecteur d'écran, zoom, clavier seul). Un obstacle
d'accessibilité est traité comme un bug.
