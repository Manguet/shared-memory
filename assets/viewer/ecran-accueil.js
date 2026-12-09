/* Écran « Vue d'ensemble » : quatre chiffres, À faire, fraîcheur, faits par domaine, journal. */
(function (SM) {
  'use strict';
  const {html, icone, pluriel} = SM;

  const NIVEAUX = {
    sain: {classe: 'ok', icone: 'bouclier'},
    a_faire: {classe: 'warn', icone: 'horloge'},
    probleme: {classe: 'bad', icone: 'alerte'},
  };

  const MAX_DOMAINES = 8;
  const LIGNES_JOURNAL = 10;

  function chiffre(libelle, valeur, couleur, nomIcone, options) {
    const o = options || {};
    return html`<div class="carte chiffre ${o.halo ? 'halo-' + o.halo : ''}" ${o.titre ? html`title="${o.titre}"` : ''}>
      <div class="ic ${couleur}">${icone(nomIcone)}</div>
      <div><small>${libelle}</small><b class="${o.classeValeur || ''}">${valeur}</b></div>
    </div>`;
  }

  function carteEtat(etat) {
    const e = etat || {niveau: 'sain'};
    const n = NIVEAUX[e.niveau] || NIVEAUX.sain;
    let valeur = 'Sain';
    if (e.niveau === 'a_faire') valeur = e.a_faire + ' à faire';
    if (e.niveau === 'probleme') valeur = 'Problème';
    return chiffre('État', valeur, n.classe, n.icone,
      {halo: n.classe, classeValeur: 'etat ' + n.classe, titre: (e.problemes || []).join('\n')});
  }

  /** « 3 brouillons laissés... » : le nombre en couleur, le reste du texte normal. */
  function texteLigne(ligne, classe) {
    const debut = String(ligne.nombre) + ' ';
    if (typeof ligne.texte === 'string' && ligne.texte.indexOf(debut) === 0) {
      const reste = ligne.texte.slice(debut.length);
      const mot = reste.split(' ')[0];
      return html`<span class="${classe}">${ligne.nombre} ${mot}</span> ${reste.slice(mot.length + 1)}`;
    }
    return html`<span class="${classe}">${ligne.texte}</span>`;
  }

  function boutonLigne(ligne) {
    if (ligne.commande) {
      return html`<button type="button" class="bouton" data-copier="${ligne.commande}" title="Copier la commande">
        ${icone('copier')}<span class="cmd">${ligne.commande}</span>Copier</button>`;
    }
    return html`<button type="button" class="bouton" data-aller="${ligne.ecran}">Voir ${icone('fleche')}</button>`;
  }

  const RASSURANCES = [
    {type: 'brouillons', texte: 'Aucun brouillon en attente'},
    {type: 'mises_de_cote', texte: 'Aucune version mise de côté'},
    {type: 'a_reverifier', texte: 'Rien à revérifier'},
  ];

  function carteAFaire(r) {
    const lignes = r.a_faire || [];
    const problemes = (r.etat && r.etat.problemes) || [];
    const presents = lignes.map(l => l.type);
    const rangs = lignes.map(l => {
      const classe = l.type === 'sante' ? 'bad' : 'warn';
      const detail = l.type === 'sante'
        ? problemes.map(p => html`<div class="mut">${p}</div>`) : '';
      return html`<tr><td>${texteLigne(l, classe)}${detail}</td><td class="droite">${boutonLigne(l)}</td></tr>`;
    });
    const calmes = RASSURANCES.filter(x => presents.indexOf(x.type) < 0)
      .map(x => html`<tr><td><span class="ok">${x.texte}</span></td><td></td></tr>`);
    return html`<div class="carte">
      <h2>À faire</h2>
      <table>${rangs}${calmes}</table>
    </div>`;
  }

  function carteFraicheur(f) {
    const total = (f && f.total) || 0;
    const aJour = (f && f.a_jour) || 0;
    const part = total ? Math.round(aJour * 100 / total) : 0;
    const seuil = (f && f.seuil_jours) || 90;
    const classe = !total ? 'sans-fait' : part >= 80 ? '' : part >= 50 ? 'warn' : 'bad';
    const texte = total
      ? aJour + ' ' + (aJour === 1 ? 'fait' : 'faits') + ' sur ' + total + ' ' + (aJour === 1 ? 'revu' : 'revus') +
        ' il y a moins de ' + seuil + ' jours'
      : "Aucun fait d'équipe pour l'instant";
    return html`<div class="carte fraicheur">
      <div class="anneau ${classe}" style="--part:${part}%" role="img" aria-label="${part} % à jour"><div>${total ? part + ' %' : '0'}</div></div>
      <div><h2>Fraîcheur</h2><div class="mut">${texte}</div></div>
    </div>`;
  }

  function carteDomaines(parDomaine) {
    const entrees = Object.entries(parDomaine || {}).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    if (!entrees.length) {
      return html`<div class="carte"><h2>Faits par domaine</h2><div class="mut">Aucun domaine pour l'instant</div></div>`;
    }
    const max = entrees[0][1] || 1;
    const visibles = entrees.slice(0, MAX_DOMAINES);
    const autres = entrees.length - visibles.length;
    return html`<div class="carte">
      <h2>Faits par domaine</h2>
      <div class="barres">${visibles.map(([nom, n]) => html`<div class="barre-ligne">
        <span class="barre-nom" title="${nom || 'sans domaine'}">${nom || 'sans domaine'}</span>
        <div class="barre-piste"><div class="barre" style="width:${Math.round(n * 100 / max)}%"></div></div>
        <span class="barre-n">${n}</span></div>`)}</div>
      ${autres > 0 ? html`<div class="mut" style="margin-top:8px">et ${pluriel(autres, 'autre domaine', 'autres domaines')}</div>` : ''}
    </div>`;
  }

  function carteJournal(entrees) {
    let contenu;
    if (entrees === null) {
      contenu = html`<div class="bad">Journal illisible pour l'instant.</div>`;
    } else if (!entrees.length) {
      contenu = html`<div class="mut">Aucun événement pour l'instant.</div>`;
    } else {
      contenu = SM.tableauJournal(entrees, LIGNES_JOURNAL);
    }
    return html`<div class="carte">
      <h2>Journal <button type="button" class="lien suite" data-aller="activite">Tout voir</button></h2>
      ${contenu}
    </div>`;
  }

  async function rendre(conteneur) {
    const [r, activite] = await Promise.all([
      SM.resume(),
      SM.api('GET', '/api/activite').catch(() => null),
    ]);
    const c = r.chiffres || {};
    const brouillons = c.brouillons || 0;
    SM.remplir(conteneur, html`
      <h1 class="visuellement-cache">Vue d'ensemble</h1>
      <div class="chiffres">
        ${carteEtat(r.etat)}
        ${chiffre("Faits d'équipe", c.faits || 0, 'violet', 'faits')}
        ${chiffre('Domaines', c.domaines || 0, 'menthe', 'dossier')}
        ${chiffre('Brouillons non promus', brouillons, brouillons ? 'warn' : 'neutre', 'crayon',
          {halo: brouillons ? 'warn' : '', classeValeur: brouillons ? 'warn' : ''})}
      </div>
      <div class="grille">
        ${carteAFaire(r)}
        <div class="pile">${carteFraicheur(r.fraicheur)}${carteDomaines(r.par_domaine)}</div>
      </div>
      ${carteJournal(Array.isArray(activite) ? activite : null)}`);
  }

  SM.ecrans.accueil = {titre: "Vue d'ensemble", icone: 'grille', rendre};
})(window.SM);
