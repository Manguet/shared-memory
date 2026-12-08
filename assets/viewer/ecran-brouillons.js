/* Écran « Brouillons » : faits non promus, versions mises de côté avec comparaison côte à côte
 * (/api/comparer) et choix « Garder la mienne », « Garder celle de l'équipe », « Garder la
 * suppression ». Un 409 sur « Garder la mienne » ou « Garder la suppression » explique et propose
 * d'écraser après confirmation.
 */
(function (SM) {
  'use strict';
  const {html, icone} = SM;

  const STATUTS = {
    nouveau: {libelle: 'nouveau', couleur: 'menthe'},
    modifie: {libelle: 'modifié', couleur: 'warn'},
    supprime: {libelle: 'supprimé', couleur: 'bad'},
  };

  const etat = {donnees: null, comparaisons: {}};

  function etiquetteStatut(statut) {
    const s = STATUTS[statut] || {libelle: String(statut || ''), couleur: 'neutre'};
    return html`<span class="tag ${s.couleur}">${s.libelle}</span>`;
  }

  /** « 2026-12-01_103000 » ou « 2026-12-01 » vers « 01/12/2026 », sinon le nom du dossier tel quel. */
  function dateDossier(nom) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(nom || ''));
    return m ? m[3] + '/' + m[2] + '/' + m[1] : String(nom || '');
  }

  function carteBrouillons(liste) {
    const entete = html`<h2>Brouillons non promus
      <button type="button" class="bouton suite" data-copier="/memory-promote" title="Copier la commande">
        ${icone('copier')}<span class="cmd">/memory-promote</span>Copier</button></h2>`;
    if (!liste.length) {
      return html`<div class="carte">${entete}<div class="ok">Aucun brouillon en attente.</div></div>`;
    }
    return html`<div class="carte">${entete}
      <p class="mut note">Ces faits sont modifiés dans ta copie de travail et pas encore proposés à l'équipe.</p>
      <table>
        <tr><th>Fait</th><th>État</th></tr>
        ${liste.map(b => html`<tr><td class="mono">${b.file}</td><td class="etroit">${etiquetteStatut(b.statut)}</td></tr>`)}
      </table>
    </div>`;
  }

  /** Lignes d'un texte, marquées si elles manquent dans l'autre version. */
  function lignesMarquees(texte, autre, classe) {
    const ailleurs = new Set(String(autre === null || autre === undefined ? '' : autre).split('\n'));
    return String(texte).split('\n').map(l => html`<span class="${ailleurs.has(l) ? '' : classe}">${l || ' '}</span>\n`);
  }

  function comparaison(c) {
    if (!c) return '';
    if (c.chargement) return html`<div class="chargement">Chargement de la comparaison</div>`;
    if (c.erreur) return html`<div class="bad">${c.erreur}</div>`;
    const equipe = c.equipe === null || c.equipe === undefined
      ? html`<div class="mut">Ce fait est absent de la version de l'équipe.</div>`
      : html`<pre class="texte-comparaison">${lignesMarquees(c.equipe, c.mienne, 'diff-equipe')}</pre>`;
    return html`<div class="comparaison">
      <div><h3>Ta version mise de côté</h3><pre class="texte-comparaison">${lignesMarquees(c.mienne, c.equipe, 'diff-mienne')}</pre></div>
      <div><h3>Version de l'équipe</h3>${equipe}</div>
    </div>`;
  }

  function miseDeCote(m) {
    const c = etat.comparaisons[m.file];
    const autres = Number(m.autres) || 0;
    const boutons = m.supprime
      ? html`<button type="button" class="bouton" data-action="garder-suppression" data-file="${m.file}">Garder la suppression</button>
        <button type="button" class="bouton" data-action="garder-equipe" data-file="${m.file}">Garder celle de l'équipe</button>`
      : html`<button type="button" class="bouton" data-action="comparer" data-file="${m.file}">${c ? 'Masquer la comparaison' : 'Comparer'}</button>
        <button type="button" class="bouton" data-action="garder-mienne" data-file="${m.file}">Garder la mienne</button>
        <button type="button" class="bouton" data-action="garder-equipe" data-file="${m.file}">Garder celle de l'équipe</button>`;
    return html`<div class="mise-de-cote">
      <div class="mise-de-cote-entete">
        <div>
          <div class="mono">${m.file}</div>
          <div class="mut">
            ${m.supprime ? 'Tu avais supprimé ce fait, la synchro l\'a remis.' : 'Ta version a été mise de côté par la synchro.'}
            Mise de côté le ${dateDossier(m.date)}.
            ${autres > 0 ? SM.pluriel(autres, 'copie plus ancienne existe aussi.', 'copies plus anciennes existent aussi.') : ''}
          </div>
        </div>
        <div class="actions">${boutons}</div>
      </div>
      ${comparaison(c)}
    </div>`;
  }

  function carteMisesDeCote(liste) {
    if (!liste.length) {
      return html`<div class="carte"><h2>Versions mises de côté</h2><div class="ok">Aucune version mise de côté.</div></div>`;
    }
    return html`<div class="carte"><h2>Versions mises de côté</h2>
      <p class="mut note">Quand la synchro reçoit une version de l'équipe qui touche un de tes brouillons, ta version est gardée à part. Choisis laquelle garder. La copie écartée est rangée dans un dossier des versions traitées, jamais supprimée.</p>
      ${liste.map(miseDeCote)}
    </div>`;
  }

  function dessiner(conteneur) {
    const d = etat.donnees || {brouillons: [], mises_de_cote: []};
    SM.remplir(conteneur, html`
      <h1 class="ecran-titre">Brouillons</h1>
      ${carteMisesDeCote(Array.isArray(d.mises_de_cote) ? d.mises_de_cote : [])}
      ${carteBrouillons(Array.isArray(d.brouillons) ? d.brouillons : [])}`);
  }

  // --- actions ------------------------------------------------------------------------------

  async function comparer(conteneur, file) {
    if (etat.comparaisons[file]) {
      delete etat.comparaisons[file];
      dessiner(conteneur);
      return;
    }
    etat.comparaisons[file] = {chargement: true};
    dessiner(conteneur);
    let c;
    try {
      const r = await SM.api('GET', '/api/comparer?f=' + encodeURIComponent(file));
      c = {mienne: r && typeof r.mienne === 'string' ? r.mienne : '', equipe: r ? r.equipe : null};
    } catch (e) {
      c = {erreur: 'Comparaison impossible : ' + e.message};
    }
    if (!etat.comparaisons[file]) return;
    etat.comparaisons[file] = c;
    if (conteneur.isConnected) dessiner(conteneur);
  }

  async function agir(route, corps, succes) {
    try {
      await SM.api('POST', route, corps);
    } catch (e) {
      return e;
    }
    SM.notifier(succes);
    SM.rafraichir();
    return null;
  }

  function signaler(e) {
    SM.notifier(e && e.message ? e.message : String(e), true);
  }

  async function garderMienne(file) {
    if (!await SM.confirmer('Remplacer le fait ' + file + ' de ta copie de travail par ta version mise de côté ?\nIl redevient un brouillon.',
      {libelle: 'Garder la mienne'})) return;
    const e = await agir('/api/action/garder-mienne', {file}, 'Ta version est gardée');
    if (!e) return;
    if (e.status !== 409) { signaler(e); return; }
    if (!await SM.confirmer('Le brouillon de ' + file + ' a changé depuis la mise de côté.\n' +
      'Si tu continues, ces modifications récentes seront remplacées par ta version mise de côté. Écraser le brouillon ?',
      {danger: true, libelle: 'Écraser le brouillon'})) return;
    const e2 = await agir('/api/action/garder-mienne', {file, ecraser: true}, 'Ta version est gardée');
    if (e2) signaler(e2);
  }

  async function garderEquipe(file) {
    if (!await SM.confirmer('Garder la version de l\'équipe pour ' + file + ' ?\nTa copie mise de côté sera rangée dans les versions traitées, pas supprimée.',
      {libelle: "Garder celle de l'équipe"})) return;
    const e = await agir('/api/action/garder-equipe', {file}, "La version de l'équipe est gardée");
    if (e) signaler(e);
  }

  async function garderSuppression(file) {
    if (!await SM.confirmer('Supprimer à nouveau ' + file + ' de ta copie de travail ?\nLa suppression redevient un brouillon à promouvoir.',
      {danger: true, libelle: 'Garder la suppression'})) return;
    const e = await agir('/api/action/garder-suppression', {file}, 'La suppression est gardée');
    if (!e) return;
    if (e.status !== 409) { signaler(e); return; }
    if (!await SM.confirmer('Le fait ' + file + ' a changé depuis la mise de côté.\n' +
      'Si tu continues, ces modifications récentes seront supprimées avec lui. Supprimer quand même ?',
      {danger: true, libelle: 'Supprimer quand même'})) return;
    const e2 = await agir('/api/action/garder-suppression', {file, ecraser: true}, 'La suppression est gardée');
    if (e2) signaler(e2);
  }

  function surClic(conteneur, e) {
    const cible = e.target && e.target.closest ? e.target.closest('[data-action]') : null;
    if (!cible) return;
    const file = cible.dataset.file;
    const action = cible.dataset.action;
    if (action === 'comparer') comparer(conteneur, file);
    else if (action === 'garder-mienne') garderMienne(file);
    else if (action === 'garder-equipe') garderEquipe(file);
    else if (action === 'garder-suppression') garderSuppression(file);
  }

  async function rendre(conteneur) {
    etat.donnees = await SM.api('GET', '/api/brouillons');
    etat.comparaisons = {};   // relues à la demande : une copie a pu changer depuis
    dessiner(conteneur);
    conteneur.addEventListener('click', e => surClic(conteneur, e));
  }

  SM.ecrans.brouillons = {titre: 'Brouillons', icone: 'crayon', rendre};
})(window.SM);
