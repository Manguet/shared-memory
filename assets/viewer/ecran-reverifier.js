/* Écran « À revérifier » : faits revus trop anciennement (seuil du serveur) ou jamais, faits citant du code
 * disparu, constats du lint (correction automatique de ce qui est mécanique).
 */
(function (SM) {
  'use strict';
  const {html, icone} = SM;

  const GRAVITES = {error: {libelle: 'erreur', couleur: 'bad'}, warn: {libelle: 'attention', couleur: 'warn'}};

  function boutonCopier(commande) {
    return html`<button type="button" class="bouton suite" data-copier="${commande}" title="Copier la commande">
      ${icone('copier')}<span class="cmd">${commande}</span>Copier</button>`;
  }

  function nomDomaine(f) {
    const s = (Array.isArray(f.path) ? f.path : []).filter(x => !/^part-\d+$/.test(x));
    return s.join(' / ') || 'général';
  }

  function dateRevue(f) {
    const d = SM.dateCourte(f.reviewed);
    return d ? html`<span class="warn">revu le ${d}</span>` : html`<span class="warn">jamais revu</span>`;
  }

  function cartePerimes(liste, seuil) {
    const entete = html`<h2>Faits à revérifier ${boutonCopier('/memory-refresh')}</h2>`;
    if (!liste.length) {
      return html`<div class="carte">${entete}<div class="ok">Rien à revérifier, tous les faits ont été revus il y a moins de ${seuil} jours.</div></div>`;
    }
    return html`<div class="carte">${entete}
      <p class="mut note">Revus il y a ${seuil} jours ou plus, ou jamais. <span class="mono">/memory-refresh</span> les revérifie contre le code avec Claude. Si tu l'as déjà fait toi-même, marque le fait comme revu.</p>
      <table>
        <tr><th>Fait</th><th>Domaine</th><th>Dernière revue</th><th></th></tr>
        ${liste.map(f => html`<tr>
          <td>${f.name}<div class="mono mut">${f.file}</div></td>
          <td class="mut etroit">${nomDomaine(f)}</td>
          <td class="etroit">${dateRevue(f)}</td>
          <td class="droite"><button type="button" class="bouton" data-action="revu" data-file="${f.file}" data-nom="${f.name}">Marquer comme revu</button></td>
        </tr>`)}
      </table>
    </div>`;
  }

  function carteCodeDisparu(liste) {
    if (!liste.length) {
      return html`<div class="carte"><h2>Code disparu</h2><div class="ok">Aucun fait ne cite de fichier introuvable dans les dépôts branchés.</div></div>`;
    }
    return html`<div class="carte"><h2>Code disparu ${boutonCopier('/memory-refresh')}</h2>
      <p class="mut note">Ces faits citent un fichier introuvable dans les dépôts du projet branchés sur ce vault. Le fichier a pu être renommé ou supprimé.</p>
      <table>
        <tr><th>Fait</th><th>Fichier cité</th></tr>
        ${liste.map(c => html`<tr><td class="mono">${c.file}</td><td class="mono bad">${c.chemin}</td></tr>`)}
      </table>
    </div>`;
  }

  function carteQualite(liste) {
    if (liste === null) {
      return html`<div class="carte"><h2>Qualité des faits</h2><div class="bad">Constats du lint illisibles pour l'instant.</div></div>`;
    }
    if (!liste.length) {
      return html`<div class="carte"><h2>Qualité des faits ${boutonCopier('/memory-lint')}</h2><div class="ok">Aucun constat du lint.</div></div>`;
    }
    const corrigeables = liste.filter(c => c.fixable === true).length;
    return html`<div class="carte"><h2>Qualité des faits ${boutonCopier('/memory-lint')}</h2>
      ${corrigeables
        ? html`<div class="barre-action"><span class="mut">${SM.pluriel(corrigeables, 'constat se corrige', 'constats se corrigent')} automatiquement.</span>
          <button type="button" class="bouton principal-action" data-action="corriger" data-n="${corrigeables}">Corriger automatiquement</button></div>`
        : html`<p class="mut note">Aucun constat ne se corrige automatiquement, <span class="mono">/memory-lint</span> aide à les traiter.</p>`}
      <table>
        <tr><th>Gravité</th><th>Fait</th><th>Constat</th></tr>
        ${liste.map(c => {
          const g = GRAVITES[c.severity] || {libelle: String(c.severity || ''), couleur: 'neutre'};
          return html`<tr>
            <td class="etroit"><span class="tag ${g.couleur}">${g.libelle}</span></td>
            <td class="mono">${c.file}</td>
            <td>${c.message}${c.fixable === true ? html` <span class="tag menthe">corrigeable</span>` : ''}</td></tr>`;
        })}
      </table>
    </div>`;
  }

  // --- actions ------------------------------------------------------------------------------

  async function marquerRevu(file, nom) {
    if (!await SM.confirmer("As-tu vérifié ce fait contre le code ?", {libelle: 'Oui, marquer comme revu'})) return;
    try {
      await SM.api('POST', '/api/action/revu', {file});
    } catch (e) {
      SM.notifier(e.message, true);
      return;
    }
    SM.notifier((nom || file) + ' est marqué comme revu');
    SM.rafraichir();
  }

  async function corriger(n) {
    if (!await SM.confirmer('Corriger automatiquement ' + SM.pluriel(Number(n) || 0, 'constat', 'constats') + ' ?\n' +
      'Seul le format du frontmatter est réécrit, dans ta copie de travail.', {libelle: 'Corriger'})) return;
    let r;
    try {
      r = await SM.api('POST', '/api/action/corriger-lint', {});
    } catch (e) {
      SM.notifier(e.message, true);
      return;
    }
    SM.notifier(SM.pluriel(Number(r && r.corriges) || 0, 'fait corrigé', 'faits corrigés'));
    SM.rafraichir();
  }

  function surClic(e) {
    const cible = e.target && e.target.closest ? e.target.closest('[data-action]') : null;
    if (!cible) return;
    if (cible.dataset.action === 'revu') marquerRevu(cible.dataset.file, cible.dataset.nom);
    else if (cible.dataset.action === 'corriger') corriger(cible.dataset.n);
  }

  async function rendre(conteneur) {
    const [r, qualite] = await Promise.all([
      SM.api('GET', '/api/a-reverifier'),
      SM.api('GET', '/api/qualite').catch(() => null),
    ]);
    const perimes = r && Array.isArray(r.perimes) ? r.perimes : [];
    const disparus = r && Array.isArray(r.code_disparu) ? r.code_disparu : [];
    SM.remplir(conteneur, html`
      <h1 class="ecran-titre">À revérifier</h1>
      ${cartePerimes(perimes, (r && r.seuil_jours) || 90)}
      ${carteCodeDisparu(disparus)}
      ${carteQualite(Array.isArray(qualite) ? qualite : null)}`);
    conteneur.addEventListener('click', surClic);
  }

  SM.ecrans.reverifier = {titre: 'À revérifier', icone: 'horloge', rendre};
})(window.SM);
