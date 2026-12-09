/* Écran « Commandes » : les skills memory-* à copier, et comment marche la mémoire d'équipe. */
(function (SM) {
  'use strict';
  const {html, icone} = SM;

  // Chaque skill memory-* doit figurer ici (tests/test_viewer_front.py le vérifie).
  const GROUPES = [
    {titre: 'Brancher', commandes: [
      {nom: '/memory-plan', texte: 'Proposer le découpage du projet en vaults et en domaines.'},
      {nom: '/memory-setup', arg: '<url>', texte: "Brancher ce projet sur le vault de l'équipe, une fois par poste."},
      {nom: '/memory-unsetup', texte: 'Débrancher le projet. Le clone du vault est gardé.'},
      {nom: '/memory-doctor', texte: 'Diagnostiquer le branchement et la recherche dans la mémoire.'},
    ]},
    {titre: 'Remplir', commandes: [
      {nom: '/memory-seed', texte: 'Amorcer un vault vide à partir de CLAUDE.md et de la documentation.'},
      {nom: '/memory-import', texte: 'Transformer un document en faits courts, prêts à proposer.'},
      {nom: '/memory-promote', texte: "Proposer tes brouillons à l'équipe sur une branche du vault."},
    ]},
    {titre: 'Relire et entretenir', commandes: [
      {nom: '/memory-review', texte: 'Relire les propositions et fusionner celles qui sont justes.'},
      {nom: '/memory-refresh', texte: 'Revérifier contre le code les faits qui n\'ont pas été revus depuis longtemps.'},
      {nom: '/memory-lint', texte: 'Signaler les défauts de format et corriger ce qui est mécanique.'},
      {nom: '/memory-eval', texte: 'Mesurer si le bon fait remonte pour des questions réalistes.'},
    ]},
    {titre: 'Consulter', commandes: [
      {nom: '/memory-list', arg: '<terme>', texte: 'Chercher dans la mémoire depuis Claude Code.'},
      {nom: '/memory-ui', texte: 'Ouvrir cette vue.'},
    ]},
  ];

  function groupe(g) {
    return html`<div class="carte">
      <h2>${g.titre}</h2>
      <table class="commande">${g.commandes.map(c => html`<tr>
        <td><span class="nom">${c.nom}</span>${c.arg ? html` <span class="arg mono">${c.arg}</span>` : ''}</td>
        <td>${c.texte}</td>
        <td class="droite"><button type="button" class="bouton" data-copier="${c.nom}" title="Copier ${c.nom}">${icone('copier')}Copier</button></td>
      </tr>`)}</table>
    </div>`;
  }

  function rendre(conteneur) {
    SM.remplir(conteneur, html`
      <h1 class="ecran-titre">Commandes</h1>
      <p class="ecran-intro">À lancer dans Claude Code. Le bouton copie la commande, il reste à la coller.</p>
      <div class="groupes">${GROUPES.map(groupe)}</div>
      <div class="carte">
        <h2>Comment ça marche</h2>
        <ol class="etapes">
          <li>Tu écris des faits sur ton poste, ils restent des brouillons.</li>
          <li><code>/memory-promote</code> les propose à l'équipe sur une branche du vault.</li>
          <li>Un référent les relit et les fusionne avec <code>/memory-review</code>.</li>
          <li>Au démarrage d'une session, ta copie du vault se met à jour.</li>
          <li>Claude consulte la mémoire quand elle sert la tâche en cours.</li>
          <li>Cette vue ne fait aucun commit et ne pousse rien.</li>
        </ol>
      </div>`);
  }

  SM.ecrans.commandes = {titre: 'Commandes', icone: 'lignes', rendre};
})(window.SM);
