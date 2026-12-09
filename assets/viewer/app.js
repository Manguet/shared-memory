/* Vue locale de la mémoire d'équipe : coquille, outils communs et navigation.
 *
 * Expose window.SM. Chaque ecran-*.js s'enregistre dans SM.ecrans sous son nom :
 *   SM.ecrans.<nom> = {titre, icone, rendre(conteneur)}
 * rendre peut être asynchrone. Il écrit son contenu avec SM.remplir(conteneur, SM.html`...`) :
 * seul ce fichier assigne innerHTML, et toujours à partir d'un résultat de SM.html.
 *
 * Rien ne touche au DOM au chargement : le démarrage attend DOMContentLoaded.
 */
(function (racine) {
  'use strict';

  // --- gabarit échappé --------------------------------------------------------------------

  /** Morceau de HTML sûr : produit par html`...` ou brut(). */
  class Fragment {
    constructor(s) { this.s = s; }
    toString() { return this.s; }
  }

  const ENTITES = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;', '`': '&#96;'};

  function echapper(v) {
    return String(v).replace(/[&<>"'`]/g, c => ENTITES[c]);
  }

  /** Marque une chaîne comme HTML de confiance (icônes, constantes du code, jamais une donnée). */
  function brut(chaine) {
    return new Fragment(String(chaine));
  }

  function morceau(v) {
    if (v instanceof Fragment) return v.s;
    if (Array.isArray(v)) return v.map(morceau).join('');
    if (v === null || v === undefined || v === false) return '';
    return echapper(v);
  }

  /** Gabarit étiqueté : toute interpolation est échappée, sauf un Fragment (html imbriqué, brut). */
  function html(chaines, ...valeurs) {
    let s = chaines[0];
    for (let i = 0; i < valeurs.length; i++) s += morceau(valeurs[i]) + chaines[i + 1];
    return new Fragment(s);
  }

  /** Seule écriture de HTML de la page. */
  function remplir(conteneur, fragment) {
    if (!(fragment instanceof Fragment)) throw new TypeError('remplir attend un résultat de html');
    conteneur.innerHTML = fragment.s;
  }

  // --- icônes (SVG en ligne, constantes) --------------------------------------------------

  const TRACES = {
    grille: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    faits: '<path d="M5 4h14v16H5z"/><path d="M9 8h6M9 12h6M9 16h4"/>',
    crayon: '<path d="M4 20h4L19 9l-4-4L4 16z"/>',
    horloge: '<circle cx="12" cy="12" r="8"/><path d="M12 8v5l3 2"/>',
    branche: '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="7" r="2"/><path d="M6 7v10"/><path d="M18 9c0 5-6 4-11.5 8.5"/>',
    pouls: '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
    lignes: '<path d="M4 6h16M4 12h16M4 18h10"/>',
    bouclier: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
    alerte: '<path d="M12 3l9 16H3z"/><path d="M12 10v4M12 17v.5"/>',
    dossier: '<path d="M3 7h7l2 2h9v10H3z"/>',
    copier: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
    fleche: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    rafraichir: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
  };

  function icone(nom) {
    return brut('<svg viewBox="0 0 24 24" aria-hidden="true">' + (TRACES[nom] || '') + '</svg>');
  }

  // --- textes et dates --------------------------------------------------------------------

  function pluriel(n, singulier, plurielTexte) {
    return n + ' ' + (n === 1 ? singulier : plurielTexte);
  }

  function lireDate(iso) {
    if (typeof iso !== 'string' || !iso) return null;
    const d = new Date(iso);
    return isNaN(d.getTime()) ? null : d;
  }

  function deuxChiffres(n) { return String(n).padStart(2, '0'); }

  /** 08/12/2026 */
  function dateCourte(iso) {
    const d = lireDate(iso);
    if (!d) return '';
    return deuxChiffres(d.getDate()) + '/' + deuxChiffres(d.getMonth() + 1) + '/' + d.getFullYear();
  }

  function memeJour(a, b) {
    return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
  }

  /** Heure pour aujourd'hui, « hier », sinon la date courte. */
  function quand(iso) {
    const d = lireDate(iso);
    if (!d) return '';
    const maintenant = new Date();
    if (memeJour(d, maintenant)) return deuxChiffres(d.getHours()) + ':' + deuxChiffres(d.getMinutes());
    const hier = new Date(maintenant);
    hier.setDate(hier.getDate() - 1);
    if (memeJour(d, hier)) return 'hier';
    return dateCourte(iso);
  }

  /** « il y a 4 min », « il y a 2 h », « il y a 3 j ». */
  function ilYa(iso) {
    const d = lireDate(iso);
    if (!d) return '';
    const minutes = Math.max(0, Math.floor((Date.now() - d.getTime()) / 60000));
    if (minutes < 1) return "à l'instant";
    if (minutes < 60) return 'il y a ' + minutes + ' min';
    const heures = Math.floor(minutes / 60);
    if (heures < 24) return 'il y a ' + heures + ' h';
    return 'il y a ' + Math.floor(heures / 24) + ' j';
  }

  /** Couleur d'une étiquette de journal (classe .tag). */
  const COULEURS_JOURNAL = {
    SYNC: 'ok', PROM: 'violet', FUS: 'menthe', BROU: 'warn', COTE: 'warn',
    LINT: 'menthe', REVU: 'ok', FAIT: 'violet', BRANCH: 'menthe',
  };

  function couleurJournal(entree) {
    if (entree && entree.type === 'SYNC' && entree.ok === false) return 'bad';
    return COULEURS_JOURNAL[entree && entree.type] || 'neutre';
  }

  /** Légende des étiquettes du journal, affichée au survol et dans le filtre de l'écran Activité. */
  const LEGENDE_JOURNAL = {
    SYNC: 'Synchro : récupération des nouveautés de l\'équipe',
    PROM: 'Proposition : un fait proposé à l\'équipe',
    FUS: 'Fusion : une proposition validée et ajoutée à la mémoire d\'équipe',
    COMMIT: 'Commit direct sur la mémoire d\'équipe, hors proposition',
    BROU: 'Brouillons laissés en fin de session',
    COTE: 'Version mise de côté pendant une synchro',
    LINT: 'Correction automatique du format des faits',
    REVU: 'Fait marqué comme revu',
    FAIT: 'Fait créé, modifié ou supprimé depuis la vue',
    BRANCH: 'Branchement d\'un projet sur le vault',
  };

  function legendeJournal(type) { return LEGENDE_JOURNAL[type] || ''; }

  function enteteJour(iso) {
    const d = lireDate(iso);
    if (!d) return 'Date inconnue';
    const maintenant = new Date();
    if (memeJour(d, maintenant)) return 'Aujourd\'hui';
    const hier = new Date(maintenant);
    hier.setDate(hier.getDate() - 1);
    if (memeJour(d, hier)) return 'Hier';
    return dateCourte(iso);
  }

  function heure(iso) {
    const d = lireDate(iso);
    return d ? deuxChiffres(d.getHours()) + ':' + deuxChiffres(d.getMinutes()) : '';
  }

  /** Tableau du journal, regroupé par jour (Aujourd'hui, Hier, date), au plus `maximum` lignes. */
  function tableauJournal(entrees, maximum) {
    const lignes = typeof maximum === 'number' ? entrees.slice(0, maximum) : entrees;
    const rangs = [];
    let jour = null;
    for (const e of lignes) {
      const j = enteteJour(e.date);
      if (j !== jour) {
        jour = j;
        rangs.push(html`<tr class="jour"><td colspan="3">${j}</td></tr>`);
      }
      const legende = legendeJournal(e.type);
      rangs.push(html`<tr>
        <td class="mono mut etroit">${heure(e.date)}</td>
        <td class="etroit"><span class="tag mono ${couleurJournal(e)}"${legende ? html` title="${legende}"` : ''}>${e.type}</span></td>
        <td>${e.message}${e.type === 'SYNC' && e.ok === false ? html` <span class="bad">(échec)</span>` : ''}</td></tr>`);
    }
    return html`<table class="journal">${rangs}</table>`;
  }

  // --- état de la page --------------------------------------------------------------------

  const NAVIGATION = [
    {nom: 'accueil', titre: "Vue d'ensemble", icone: 'grille'},
    {nom: 'faits', titre: 'Faits', icone: 'faits'},
    {nom: 'brouillons', titre: 'Brouillons', icone: 'crayon'},
    {nom: 'reverifier', titre: 'À revérifier', icone: 'horloge'},
    {nom: 'propositions', titre: 'Propositions', icone: 'branche'},
    {nom: 'activite', titre: 'Activité', icone: 'pouls'},
    {nom: 'commandes', titre: 'Commandes', icone: 'lignes'},
  ];

  // Sans prototype : un écran ne peut pas être « constructor » ou « toString » hérité d'Object.
  const ecrans = Object.create(null);
  const etat = {vault: 0, ecran: 'accueil', resume: null, minuterie: null};

  function donnees() {
    // DATA est déclaré par index.html (const DATA = ...), absent sous test.
    return (typeof DATA !== 'undefined' && DATA) ? DATA : {vaults: [], token: ''};
  }

  function vaults() {
    const v = donnees().vaults;
    return Array.isArray(v) ? v : [];
  }

  // --- API --------------------------------------------------------------------------------

  function avecVault(chemin) {
    return chemin + (chemin.indexOf('?') >= 0 ? '&' : '?') + 'v=' + encodeURIComponent(etat.vault);
  }

  /** Erreur portant le message du serveur et le code HTTP (e.status, par exemple 409). */
  function erreurServeur(message, status) {
    const e = new Error(message);
    e.status = status;
    return e;
  }

  /** Requête vers le serveur local : ajoute v= et X-SM-Token, lève le message d'erreur du serveur. */
  async function api(methode, chemin, corps) {
    const url = avecVault(chemin);
    const options = {method: methode, headers: {'X-SM-Token': donnees().token || ''}};
    if (corps !== undefined) {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(corps);
    }
    const reponse = await fetch(url, options);
    let contenu = null;
    try { contenu = await reponse.json(); } catch (e) { contenu = null; }
    if (!reponse.ok) {
      const message = contenu && typeof contenu.erreur === 'string' ? contenu.erreur : 'erreur ' + reponse.status;
      throw erreurServeur(message, reponse.status);
    }
    return contenu;
  }

  /** GET d'une route qui répond en texte (/fact) : renvoie le texte, lève sur un code d'erreur. */
  async function texte(chemin) {
    const reponse = await fetch(avecVault(chemin));
    const contenu = await reponse.text();
    if (!reponse.ok) throw erreurServeur(contenu || 'erreur ' + reponse.status, reponse.status);
    return contenu;
  }

  /** Résumé du vault courant (/api/resume), gardé jusqu'au prochain rafraîchissement. */
  function resume() {
    if (!etat.resume) {
      // N'oublie que sa propre demande : celle d'un autre vault, lancée entre-temps, reste.
      const demande = api('GET', '/api/resume').catch(e => {
        if (etat.resume === demande) etat.resume = null;
        throw e;
      });
      etat.resume = demande;
    }
    return etat.resume;
  }

  // --- notification, copie, confirmation --------------------------------------------------

  function notifier(texte, erreur) {
    const el = document.getElementById('notification');
    if (!el) return;
    el.textContent = texte;
    el.classList.toggle('bad', !!erreur);
    el.classList.add('visible');
    clearTimeout(etat.minuterie);
    etat.minuterie = setTimeout(() => el.classList.remove('visible'), 2800);
  }

  function copierAncien(texte) {
    const zone = document.createElement('textarea');
    zone.value = texte;
    zone.setAttribute('readonly', '');
    zone.style.position = 'fixed';
    zone.style.opacity = '0';
    document.body.appendChild(zone);
    zone.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    zone.remove();
    return ok;
  }

  /** Copie la commande et le dit. Renvoie true si la copie a réussi. */
  async function copier(commande) {
    let ok = false;
    try {
      if (navigator.clipboard && racine.isSecureContext) {
        await navigator.clipboard.writeText(commande);
        ok = true;
      }
    } catch (e) {
      ok = false;
    }
    if (!ok) ok = copierAncien(commande);
    notifier(ok ? 'Copié, colle-la dans Claude Code' : 'Copie impossible, recopie la commande ' + commande, !ok);
    return ok;
  }

  /** Boîte de confirmation dans la page. Résout true si l'utilisateur confirme. */
  function confirmer(texte, options) {
    const opts = options || {};
    return new Promise(resoudre => {
      const avant = document.activeElement;
      const voile = document.createElement('div');
      voile.className = 'voile';
      remplir(voile, html`
        <div class="carte dialogue" role="dialog" aria-modal="true" aria-labelledby="dialogue-texte">
          <p id="dialogue-texte">${texte}</p>
          <div class="actions">
            <button type="button" class="bouton" data-reponse="non">Annuler</button>
            <button type="button" class="bouton ${opts.danger ? 'danger' : 'principal-action'}" data-reponse="oui">${opts.libelle || 'Confirmer'}</button>
          </div>
        </div>`);
      function fermer(reponse) {
        document.removeEventListener('keydown', clavier, true);
        voile.remove();
        if (avant && typeof avant.focus === 'function') avant.focus();
        resoudre(reponse);
      }
      function clavier(e) {
        if (e.key === 'Escape') { e.preventDefault(); fermer(false); return; }
        if (e.key !== 'Tab') return;
        // Piège de focus minimal : Tab reste sur les deux boutons de la boîte.
        const boutons = voile.querySelectorAll('button');
        const premier = boutons[0], dernier = boutons[boutons.length - 1];
        if (e.shiftKey && document.activeElement === premier) { e.preventDefault(); dernier.focus(); }
        else if (!e.shiftKey && document.activeElement === dernier) { e.preventDefault(); premier.focus(); }
        else if (!voile.contains(document.activeElement)) { e.preventDefault(); premier.focus(); }
      }
      voile.addEventListener('click', e => {
        const b = e.target.closest('[data-reponse]');
        if (b) fermer(b.dataset.reponse === 'oui');
        else if (e.target === voile) fermer(false);
      });
      document.addEventListener('keydown', clavier, true);
      document.body.appendChild(voile);
      voile.querySelector('[data-reponse="oui"]').focus();
    });
  }

  // --- barre du haut et navigation --------------------------------------------------------

  function majEntete() {
    const liste = vaults();
    const courant = liste[etat.vault];
    document.getElementById('nom-vault').textContent = courant ? '| ' + courant.nom : '';
    const sel = document.getElementById('selecteur-vault');
    sel.hidden = liste.length < 2;
    if (!sel.hidden) {
      remplir(sel, html`${liste.map((v, i) => html`<option value="${i}">${v.nom}</option>`)}`);
      sel.value = String(etat.vault);
    }
    document.title = (courant ? courant.nom + ' | ' : '') + 'shared-memory';
  }

  function majSynchro(r) {
    const el = document.getElementById('synchro');
    const s = r && r.synchro;
    let classe = '', texte = 'Synchro inconnue', titre = '';
    if (s && s.ok) {
      classe = 'ok';
      texte = 'Synchronisé ' + (ilYa(s.date) || '');
      titre = 'Dernière synchro le ' + dateCourte(s.date) + ' à ' + quand(s.date);
    } else if (s) {
      classe = 'warn';
      texte = 'Dernière synchro en échec';
      titre = dateCourte(s.date);
    }
    el.title = titre;
    remplir(el, html`<span class="point ${classe}"></span><span>${texte.trim()}</span>`);
  }

  function nombreLignes(r, types) {
    return (r.a_faire || []).filter(l => types.indexOf(l.type) >= 0)
      .reduce((total, l) => total + (Number(l.nombre) || 0), 0);
  }

  function compteurs(r) {
    if (!r) return {};
    return {
      faits: {n: r.chiffres ? r.chiffres.faits : 0, alerte: false},
      brouillons: {n: nombreLignes(r, ['brouillons', 'mises_de_cote']), alerte: true},
      reverifier: {n: nombreLignes(r, ['a_reverifier', 'qualite', 'code_disparu']), alerte: true},
      propositions: {n: nombreLignes(r, ['propositions']), alerte: true},
    };
  }

  function majNavigation(r) {
    const nav = document.getElementById('navigation');
    const c = compteurs(r === undefined ? etat.dernierResume : r);
    remplir(nav, html`${NAVIGATION.map(e => {
      const k = c[e.nom];
      const badge = k ? html`<span class="n ${k.alerte && k.n > 0 ? 'warn' : ''}">${k.n}</span>` : '';
      return html`<button type="button" class="entree ${e.nom === etat.ecran ? 'actif' : ''}" data-aller="${e.nom}"
        ${e.nom === etat.ecran ? brut('aria-current="page"') : ''} title="${e.titre}"
        aria-label="${k ? e.titre + ', ' + k.n : e.titre}">${icone(e.icone)}<span class="libelle">${e.titre}</span>${badge}</button>`;
    })}`);
  }

  /** Recharge le résumé puis met à jour la synchro et les compteurs. */
  function majBarre() {
    const vaultDemande = etat.vault;
    resume().then(r => {
      if (vaultDemande !== etat.vault) return;
      etat.dernierResume = r;
      majSynchro(r);
      majNavigation(r);
    }).catch(() => {
      if (vaultDemande !== etat.vault) return;
      etat.dernierResume = null;
      majSynchro(null);
      majNavigation(null);
    });
  }

  function erreurHtml(e) {
    return html`<div class="carte erreur"><b>Impossible d'afficher cet écran.</b> ${e && e.message ? e.message : String(e)}</div>`;
  }

  function afficher() {
    const principal = document.getElementById('principal');
    const conteneur = document.createElement('div');
    principal.replaceChildren(conteneur);
    principal.scrollTop = 0;
    majNavigation();
    const entree = NAVIGATION.find(e => e.nom === etat.ecran) || NAVIGATION[0];
    const ecran = ecrans[etat.ecran];
    if (!ecran) {
      remplir(conteneur, html`<h1 class="ecran-titre">${entree.titre}</h1>
        <div class="carte vide"><b>Écran en préparation</b>Il arrive dans une prochaine version de la vue.</div>`);
      return;
    }
    remplir(conteneur, html`<div class="chargement">Chargement</div>`);
    Promise.resolve()
      .then(() => ecran.rendre(conteneur))
      .catch(e => { if (conteneur.isConnected) remplir(conteneur, erreurHtml(e)); });
  }

  function lireEcran() {
    const nom = decodeURIComponent((racine.location.hash || '').replace(/^#/, ''));
    return NAVIGATION.some(e => e.nom === nom) || ecrans[nom] ? nom : 'accueil';
  }

  /** Va à un écran (le hash garde l'écran au rechargement de la page). */
  function aller(nom) {
    if (racine.location.hash === '#' + nom) {
      etat.ecran = lireEcran();
      afficher();
    } else {
      racine.location.hash = nom;
    }
  }

  function changerVault(i) {
    const n = Number(i);
    if (!Number.isInteger(n) || n < 0 || n >= vaults().length || n === etat.vault) return;
    etat.vault = n;
    etat.resume = null;
    etat.dernierResume = null;
    const params = new URLSearchParams(racine.location.search);
    params.set('v', String(n));
    racine.history.replaceState(null, '', '?' + params.toString() + racine.location.hash);
    majEntete();
    majBarre();
    afficher();
  }

  /** Oublie les données gardées, puis redessine la barre et l'écran courant. */
  function rafraichir() {
    etat.resume = null;
    majBarre();
    afficher();
  }

  function demarrer() {
    const v = Number(new URLSearchParams(racine.location.search).get('v') || 0);
    etat.vault = Number.isInteger(v) && v >= 0 && v < vaults().length ? v : 0;
    etat.ecran = lireEcran();
    majEntete();
    remplir(document.getElementById('rafraichir'), icone('rafraichir'));

    document.getElementById('selecteur-vault').addEventListener('change', e => changerVault(e.target.value));
    document.getElementById('rafraichir').addEventListener('click', rafraichir);
    racine.addEventListener('hashchange', () => { etat.ecran = lireEcran(); afficher(); });
    // Délégation : tout élément data-copier copie sa commande, data-aller change d'écran.
    document.addEventListener('click', e => {
      const cible = e.target.closest('[data-copier], [data-aller]');
      if (!cible) return;
      if (cible.dataset.copier) copier(cible.dataset.copier);
      else aller(cible.dataset.aller);
    });

    majBarre();
    afficher();
  }

  racine.SM = {
    html, brut, remplir, icone, api, texte, resume, ecrans, copier, confirmer, notifier, aller, rafraichir,
    pluriel, dateCourte, quand, ilYa, couleurJournal, legendeJournal, tableauJournal,
    get vaultCourant() { return etat.vault; },
    get vaults() { return vaults(); },
  };

  if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded', demarrer);
})(typeof window !== 'undefined' ? window : globalThis);
