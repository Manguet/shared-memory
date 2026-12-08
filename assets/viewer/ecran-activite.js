/* Écran « Activité » : le journal complet (hook, vue, historique git du vault), avec étiquettes. */
(function (SM) {
  'use strict';
  const {html, brut} = SM;

  // Ordre du filtre. Les types absents de cette liste (journal d'une autre version) suivent.
  const ORDRE = ['SYNC', 'PROM', 'FUS', 'COMMIT', 'BROU', 'COTE', 'LINT', 'REVU', 'FAIT', 'BRANCH'];

  const etat = {filtre: ''};

  function tableau(entrees) {
    const visibles = etat.filtre ? entrees.filter(e => e.type === etat.filtre) : entrees;
    if (!visibles.length) {
      return html`<div class="vide"><b>Aucun événement</b>${etat.filtre ? 'Aucun événement de ce type.' : "Le journal est vide pour l'instant."}</div>`;
    }
    return SM.tableauJournal(visibles);
  }

  function typesPresents(entrees) {
    const presents = [...new Set(entrees.map(e => e.type).filter(t => typeof t === 'string'))];
    const rang = t => (ORDRE.indexOf(t) === -1 ? ORDRE.length : ORDRE.indexOf(t));
    return presents.sort((a, b) => rang(a) - rang(b) || a.localeCompare(b));
  }

  async function rendre(conteneur) {
    const r = await SM.api('GET', '/api/activite');
    const entrees = Array.isArray(r) ? r : [];
    const presents = typesPresents(entrees);
    if (etat.filtre && !presents.includes(etat.filtre)) etat.filtre = '';
    SM.remplir(conteneur, html`
      <div class="titre-ligne">
        <h1 class="ecran-titre">Activité</h1>
        <select class="champ" data-filtre="type" aria-label="Type d'événement">
          <option value="">Tous les événements</option>
          ${presents.map(t => html`<option value="${t}" ${t === etat.filtre ? brut('selected') : ''}>${SM.legendeJournal(t) || t}</option>`)}
        </select>
      </div>
      <p class="ecran-intro">Ce qui est arrivé à la mémoire d'équipe : propositions, fusions et synchros, plus les actions faites depuis cette vue. Les plus récents d'abord. Survole une étiquette pour son sens.</p>
      <div class="carte" data-zone="journal">${tableau(entrees)}</div>`);
    conteneur.addEventListener('change', e => {
      if (!e.target || !e.target.dataset || e.target.dataset.filtre !== 'type') return;
      etat.filtre = e.target.value;
      const zone = conteneur.querySelector('[data-zone="journal"]');
      if (zone) SM.remplir(zone, tableau(entrees));
    });
  }

  SM.ecrans.activite = {titre: 'Activité', icone: 'pouls', rendre};
})(window.SM);
