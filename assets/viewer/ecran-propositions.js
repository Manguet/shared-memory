/* Écran « Propositions » : branches promote/* en attente (références locales du clone, aucun
 * réseau), avec auteur tel qu'il est dans git, date et faits ajoutés, modifiés ou supprimés.
 */
(function (SM) {
  'use strict';
  const {html, icone} = SM;

  const STATUTS = {
    nouveau: {libelle: 'ajouté', couleur: 'menthe'},
    modifie: {libelle: 'modifié', couleur: 'warn'},
    supprime: {libelle: 'supprimé', couleur: 'bad'},
  };

  function etiquetteStatut(statut) {
    const s = STATUTS[statut] || {libelle: String(statut || ''), couleur: 'neutre'};
    return html`<span class="tag ${s.couleur}">${s.libelle}</span>`;
  }

  function quandComplet(iso) {
    const d = SM.dateCourte(iso);
    if (!d) return String(iso || '');
    const q = SM.quand(iso);
    return q === d ? d : d + ' (' + q + ')';
  }

  function proposition(p) {
    const faits = Array.isArray(p.faits) ? p.faits : [];
    return html`<div class="carte proposition">
      <div class="proposition-entete">
        <span class="tag violet mono">${p.branche}</span>
        <span>${p.auteur || 'auteur inconnu'}</span>
        <span class="mut">${quandComplet(p.date)}</span>
        <span class="mut suite">${SM.pluriel(faits.length, 'fait', 'faits')}</span>
      </div>
      ${faits.length
        ? html`<table>${faits.map(f => html`<tr><td class="etroit">${etiquetteStatut(f.statut)}</td><td class="mono">${f.file}</td></tr>`)}</table>`
        : html`<div class="mut">Aucun fait modifié par rapport à main.</div>`}
    </div>`;
  }

  async function rendre(conteneur) {
    const r = await SM.api('GET', '/api/propositions');
    const liste = Array.isArray(r) ? r : [];
    SM.remplir(conteneur, html`
      <div class="titre-ligne">
        <h1 class="ecran-titre">Propositions</h1>
        <button type="button" class="bouton" data-copier="/memory-review" title="Copier la commande">
          ${icone('copier')}<span class="cmd">/memory-review</span>Copier</button>
      </div>
      <p class="ecran-intro">Branches proposées à l'équipe et pas encore fusionnées dans main, telles que la dernière synchro les a reçues. <span class="mono">/memory-review</span> les relit et fusionne celles qui sont justes.</p>
      ${liste.length
        ? html`<div class="pile">${liste.map(proposition)}</div>`
        : html`<div class="carte vide"><b>Aucune proposition en attente</b>Rien à relire pour l'instant.</div>`}`);
  }

  SM.ecrans.propositions = {titre: 'Propositions', icone: 'branche', rendre};
})(window.SM);
