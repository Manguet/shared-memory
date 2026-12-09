/* Écran « Faits » : tableau filtrable, panneau de lecture, modifier, déplacer, supprimer,
 * renommer un domaine, nouveau fait avec détection de doublons (/api/similar).
 * Reprend la logique de l'ancien viewer. Toute donnée d'un fait est interpolée
 * dans SM.html, donc échappée.
 */
(function (SM) {
  'use strict';
  const {html, brut} = SM;

  const SEUIL_JOURS = 90;          // stale.STALE_DAYS
  const LIGNES_MAX = 200;
  const TYPES = [
    {valeur: 'project', libelle: 'projet', couleur: 'violet'},
    {valeur: 'reference', libelle: 'référence', couleur: 'menthe'},
    {valeur: 'feedback', libelle: 'consigne', couleur: 'warn'},
    {valeur: 'user', libelle: 'perso', couleur: 'neutre'},
  ];

  const FILTRES_VIDES = {texte: '', domaine: '', type: '', portee: '', fraicheur: ''};
  const etat = {
    vault: null,
    filtres: Object.assign({}, FILTRES_VIDES),
    contenu: null,        // {q, fichiers} : résultat de la recherche dans le contenu (/search)
    selection: null,      // chemin relatif du fait ouvert
    mode: 'vide',         // vide | lire | modifier | deplacer | nouveau | renommer
    corps: null,          // {file, texte} : corps du fait ouvert
    saisie: null,         // valeurs du formulaire « Nouveau fait »
  };
  let faits = [];

  // --- outils -----------------------------------------------------------------------------

  function slugifier(s) {
    return String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '')
      .toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '');
  }

  function slugifierDomaine(s) {
    return String(s || '').split('/').map(slugifier).join('/').replace(/\/{2,}/g, '/');
  }

  function nettoyerDomaine(s) {
    return String(s || '').trim().replace(/^\/+|\/+$/g, '');
  }

  function estPartie(segment) { return /^part-\d+$/.test(segment); }

  function segments(f) {
    return (Array.isArray(f.path) ? f.path : []).filter(s => !estPartie(s));
  }

  function domaineAffiche(f) {
    return segments(f).join(' / ') || 'général';
  }

  function domaineSemantique(f) {
    return segments(f).join('/');
  }

  /** Domaines de premier niveau (ceux qu'on peut renommer), plus « général ». */
  function domaines() {
    return Array.from(new Set(faits.map(f => f.domain).filter(d => typeof d === 'string' && d))).sort();
  }

  /** Tous les chemins de domaines, pour la liste de suggestions du formulaire. */
  function cheminsDomaines() {
    const ens = new Set();
    for (const f of faits) {
      const s = segments(f);
      for (let i = 1; i <= s.length; i++) ens.add(s.slice(0, i).join('/'));
    }
    return Array.from(ens).sort();
  }

  function infoType(valeur) {
    return TYPES.find(t => t.valeur === valeur) || {valeur, libelle: String(valeur || ''), couleur: 'neutre'};
  }

  function estPerso(f) { return f.type === 'user' || f.local === true; }

  function age(f) {
    const d = Date.parse(f.reviewed || '');
    if (isNaN(d)) return Infinity;
    return Math.max(0, Math.floor((Date.now() - d) / 86400000));
  }

  function estPerime(f) { return age(f) >= SEUIL_JOURS; }

  function etiquetteType(f) {
    const t = infoType(f.type);
    return html`<span class="tag ${t.couleur}">${t.libelle}</span>`;
  }

  function etiquetteFraicheur(f) {
    const j = age(f);
    if (j === Infinity) return html`<span class="tag warn">jamais revu</span>`;
    if (j >= SEUIL_JOURS) return html`<span class="tag warn" title="revu le ${SM.dateCourte(f.reviewed)}">à revérifier</span>`;
    return html`<span class="tag ok" title="revu le ${SM.dateCourte(f.reviewed)}">revu il y a ${j} j</span>`;
  }

  function etiquetteLocal(f) {
    return f.local ? html`<span class="tag neutre" title="Fait privé au poste, jamais partagé">local</span>` : '';
  }

  function cheminPour(nom, domaine, type) {
    return (domaine && type !== 'user') ? domaine + '/' + nom + '.md' : nom + '.md';
  }

  function faitCourant() {
    return faits.find(f => f.file === etat.selection) || null;
  }

  /** Le corps de f est lu, sans erreur : seule base acceptée pour modifier ou déplacer. */
  function corpsPret(f) {
    return !!(f && etat.corps && etat.corps.file === f.file && !etat.corps.chargement && !etat.corps.erreur);
  }

  function zone(conteneur, nom) {
    return conteneur.querySelector('[data-zone="' + nom + '"]');
  }

  function message(conteneur, texte, erreur) {
    const el = zone(conteneur, 'message');
    if (el) SM.remplir(el, html`<div class="message ${erreur ? 'bad' : 'ok'}">${texte}</div>`);
  }

  // --- corps d'un fait (rendu minimal et échappé) -------------------------------------------

  /** `code` et **gras** dans une ligne : chaque morceau passe par html, donc reste échappé. */
  function enLigne(texte) {
    const morceaux = [];
    const motif = /`([^`]+)`|\*\*([^*]+)\*\*/g;
    let dernier = 0;
    let m;
    while ((m = motif.exec(texte))) {
      if (m.index > dernier) morceaux.push(texte.slice(dernier, m.index));
      morceaux.push(m[1] !== undefined ? html`<code>${m[1]}</code>` : html`<strong>${m[2]}</strong>`);
      dernier = motif.lastIndex;
    }
    morceaux.push(texte.slice(dernier));
    return morceaux;
  }

  function corpsHtml(texte) {
    return String(texte || '').replace(/^---\n[\s\S]*?\n---\n?/, '').trim().split('\n').map(ligne => {
      const titre = /^#{1,6} (.*)$/.exec(ligne);
      if (titre) return html`<h4>${enLigne(titre[1])}</h4>`;
      if (!ligne.trim()) return html`<div class="espace"></div>`;
      return html`<div>${enLigne(ligne)}</div>`;
    });
  }

  // --- liste --------------------------------------------------------------------------------

  function correspond(f) {
    const F = etat.filtres;
    if (F.domaine && f.domain !== F.domaine) return false;
    if (F.type && f.type !== F.type) return false;
    if (F.portee === 'equipe' && estPerso(f)) return false;
    if (F.portee === 'perso' && !estPerso(f)) return false;
    if (F.fraicheur === 'a_jour' && estPerime(f)) return false;
    if (F.fraicheur === 'perimes' && !estPerime(f)) return false;
    const q = F.texte.trim().toLowerCase();
    if (!q) return true;
    if ((String(f.name) + ' ' + String(f.description)).toLowerCase().indexOf(q) >= 0) return true;
    return !!(etat.contenu && etat.contenu.q === q && etat.contenu.fichiers.indexOf(f.file) >= 0);
  }

  function dessinerListe(conteneur) {
    const el = zone(conteneur, 'liste');
    if (!el) return;
    const visibles = faits.filter(correspond);
    const montres = visibles.slice(0, LIGNES_MAX);
    const q = etat.filtres.texte.trim();
    const dom = etat.filtres.domaine;
    const entete = html`<div class="liste-entete">
      <span class="mut">${SM.pluriel(visibles.length, 'fait', 'faits')} sur ${faits.length}</span>
      ${q && !(etat.contenu && etat.contenu.q === q.toLowerCase())
        ? html`<button type="button" class="bouton" data-action="contenu">Chercher « ${q} » dans le contenu</button>` : ''}
      ${dom && dom !== 'général'
        ? html`<button type="button" class="bouton" data-action="renommer">Renommer le domaine ${dom}</button>` : ''}
    </div>`;
    let corps;
    if (!faits.length) {
      corps = html`<div class="vide"><b>Aucun fait pour l'instant</b>Crée le premier avec « Nouveau fait ».</div>`;
    } else if (!visibles.length) {
      corps = html`<div class="vide"><b>Aucun fait ne correspond</b>Élargis les filtres.</div>`;
    } else {
      corps = html`<table class="table-faits">
        <tr><th>Fait</th><th>Domaine</th><th>Type</th><th>Fraîcheur</th></tr>
        ${montres.map(f => html`<tr class="${f.file === etat.selection ? 'actif' : ''}">
          <td><button type="button" class="lien-fait" data-action="ouvrir" data-file="${f.file}">${f.name}</button>
            ${f.description ? html`<div class="mut resume-fait">${f.description}</div>` : ''}</td>
          <td class="mut etroit">${domaineAffiche(f)}</td>
          <td class="etroit">${etiquetteType(f)} ${etiquetteLocal(f)}</td>
          <td class="etroit">${etiquetteFraicheur(f)}</td></tr>`)}
      </table>
      ${visibles.length > montres.length
        ? html`<div class="mut note">${LIGNES_MAX} faits affichés, affine les filtres pour voir les autres.</div>` : ''}`;
    }
    SM.remplir(el, html`${entete}${corps}`);
  }

  // --- panneau ------------------------------------------------------------------------------

  function optionsTypes(choisi) {
    return TYPES.map(t => html`<option value="${t.valeur}" ${t.valeur === choisi ? brut('selected') : ''}>${t.libelle} (${t.valeur})</option>`);
  }

  function formulaire(v, titre, libelleAction, action) {
    return html`<h2>${titre}</h2>
      <div class="formulaire">
        <label>Nom (slug)<input name="name" data-slug="nom" value="${v.name}" autocomplete="off" spellcheck="false"></label>
        <label>Description<input name="description" value="${v.description}" autocomplete="off"></label>
        <label>Type<select name="type">${optionsTypes(v.type)}</select></label>
        <label>Domaine<input name="domain" data-slug="domaine" value="${v.domain}" list="faits-domaines"
          placeholder="vide pour général" autocomplete="off" spellcheck="false"></label>
        <datalist id="faits-domaines">${cheminsDomaines().map(d => html`<option value="${d}"></option>`)}</datalist>
        <label class="case"><input type="checkbox" name="local" ${v.local ? brut('checked') : ''}> Fait local, à ne pas partager</label>
        <label>Contenu<textarea name="body" rows="12" spellcheck="false">${v.body}</textarea></label>
        ${action === 'enregistrer' ? html`<label class="case"><input type="checkbox" name="verifie"> J'ai vérifié ce fait contre le code</label>
        <p class="mut note">Cochée, la date de revue passe à aujourd'hui. Sinon elle reste celle d'origine.</p>` : ''}
      </div>
      <div data-zone="similaires"></div>
      <div class="actions">
        <button type="button" class="bouton" data-action="annuler">Annuler</button>
        <button type="button" class="bouton principal-action" data-action="${action}">${libelleAction}</button>
      </div>`;
  }

  function lireFormulaire(conteneur) {
    const panneau = zone(conteneur, 'panneau');
    const champ = n => panneau && panneau.querySelector('[name="' + n + '"]');
    const valeur = n => { const c = champ(n); return c && typeof c.value === 'string' ? c.value : ''; };
    const local = champ('local');
    return {
      name: valeur('name').trim(),
      description: valeur('description').trim(),
      type: valeur('type') || 'project',
      domain: nettoyerDomaine(valeur('domain')),
      local: !!(local && local.checked),
      body: valeur('body'),
    };
  }

  function valeursDe(f) {
    const texte = etat.corps && etat.corps.file === f.file ? etat.corps.texte : '';
    return {
      name: f.name, description: f.description || '', type: f.type, domain: domaineSemantique(f),
      local: !!f.local, body: String(texte).replace(/^---\n[\s\S]*?\n---\n?/, '').trim(),
    };
  }

  function panneauLecture(f) {
    const corps = etat.corps && etat.corps.file === f.file && !etat.corps.chargement
      ? (etat.corps.erreur ? html`<div class="bad">${etat.corps.erreur}</div>` : corpsHtml(etat.corps.texte))
      : html`<div class="chargement">Chargement</div>`;
    return html`<h2 class="nom-fait">${f.name}</h2>
      <div class="etiquettes">${etiquetteType(f)} ${etiquetteFraicheur(f)} ${etiquetteLocal(f)}
        <span class="tag neutre">${domaineAffiche(f)}</span></div>
      ${f.description ? html`<p class="description-fait">${f.description}</p>` : ''}
      <div class="corps-fait">${corps}</div>
      <div class="mono mut chemin-fait">${f.file}</div>
      <div class="actions">
        <button type="button" class="bouton" data-action="modifier">Modifier</button>
        <button type="button" class="bouton" data-action="deplacer">Déplacer</button>
        <button type="button" class="bouton danger" data-action="supprimer">Supprimer</button>
      </div>`;
  }

  function panneauDeplacer(f) {
    return html`<h2>Déplacer ${f.name}</h2>
      <p class="mut">Domaine actuel : ${domaineAffiche(f)}</p>
      <div class="formulaire">
        <label>Nouveau domaine<input name="domain" data-slug="domaine" value="${domaineSemantique(f)}" list="faits-domaines"
          placeholder="vide pour général" autocomplete="off" spellcheck="false"></label>
        <datalist id="faits-domaines">${cheminsDomaines().map(d => html`<option value="${d}"></option>`)}</datalist>
      </div>
      <div class="actions">
        <button type="button" class="bouton" data-action="annuler">Annuler</button>
        <button type="button" class="bouton principal-action" data-action="valider-deplacement">Déplacer</button>
      </div>`;
  }

  function panneauRenommer(dom) {
    return html`<h2>Renommer le domaine ${dom}</h2>
      <p class="mut">Le dossier du domaine est renommé dans ta copie de travail, avec tous ses faits.</p>
      <div class="formulaire">
        <label>Nouveau nom (slug)<input name="nouveau" data-slug="nom" value="${dom}" autocomplete="off" spellcheck="false"></label>
      </div>
      <div class="actions">
        <button type="button" class="bouton" data-action="annuler">Annuler</button>
        <button type="button" class="bouton principal-action" data-action="valider-renommage">Renommer</button>
      </div>`;
  }

  function contenuPanneau() {
    const f = faitCourant();
    if (etat.mode === 'nouveau') {
      const v = etat.saisie || {name: '', description: '', type: 'project', domain: etat.filtres.domaine && etat.filtres.domaine !== 'général' ? etat.filtres.domaine : '', local: false, body: ''};
      return html`${formulaire(v, 'Nouveau fait', 'Créer le fait', 'creer')}
        <p class="mut note">Le fait est écrit dans ta copie de travail. Il reste un brouillon jusqu'à <span class="mono">/memory-promote</span>.</p>`;
    }
    if (etat.mode === 'renommer' && etat.filtres.domaine) return panneauRenommer(etat.filtres.domaine);
    if (!f) {
      return html`<div class="vide"><b>Aucun fait ouvert</b>Choisis un fait dans le tableau pour le lire.</div>`;
    }
    if (etat.mode === 'modifier') {
      // Le formulaire n'apparaît qu'une fois le corps lu : jamais de corps vide à enregistrer.
      // Lecture en échec : l'erreur, et de quoi réessayer ou revenir à la lecture.
      if (etat.corps && etat.corps.file === f.file && etat.corps.erreur) {
        return html`<h2>Modifier ${f.name}</h2><div class="bad">${etat.corps.erreur}</div>
          <div class="actions">
            <button type="button" class="bouton" data-action="annuler">Revenir à la lecture</button>
            <button type="button" class="bouton principal-action" data-action="relire">Réessayer la lecture</button>
          </div>`;
      }
      if (!corpsPret(f)) return html`<h2>Modifier ${f.name}</h2><div class="chargement">Lecture du fait en cours</div>`;
      return formulaire(valeursDe(f), 'Modifier ' + f.name, 'Enregistrer', 'enregistrer');
    }
    if (etat.mode === 'deplacer') return panneauDeplacer(f);
    return panneauLecture(f);
  }

  async function dessinerPanneau(conteneur) {
    const el = zone(conteneur, 'panneau');
    if (!el) return;
    SM.remplir(el, html`${contenuPanneau()}<div data-zone="message"></div>`);
    const f = faitCourant();
    const besoinCorps = f && ['lire', 'modifier'].indexOf(etat.mode) >= 0;
    // Une lecture en cours ou en échec n'est pas relancée ici (le rendu suivant de l'écran la relance).
    if (!besoinCorps || (etat.corps && etat.corps.file === f.file)) return;
    const fichier = f.file;
    const demande = {file: fichier, chargement: true};
    etat.corps = demande;
    let lu;
    try {
      lu = {file: fichier, texte: await SM.texte('/fact?f=' + encodeURIComponent(fichier))};
    } catch (e) {
      lu = {file: fichier, texte: '', erreur: 'Contenu illisible : ' + e.message};
    }
    if (etat.corps !== demande) return;   // rendu plus récent ou autre fait : réponse périmée
    etat.corps = lu;
    // Le formulaire n'est jamais affiché avant la lecture : redessiner n'efface aucune saisie.
    if (etat.selection === fichier && conteneur.isConnected) dessinerPanneau(conteneur);
  }

  // --- actions ------------------------------------------------------------------------------

  async function executer(conteneur, appel, succes) {
    try {
      await appel();
    } catch (e) {
      message(conteneur, e && e.message ? e.message : String(e), true);
      return;
    }
    SM.notifier(succes);
    SM.rafraichir();
  }

  async function supprimer(conteneur) {
    const f = faitCourant();
    if (!f) return;
    if (!await SM.confirmer('Supprimer le fait « ' + f.name + ' » de ta copie de travail ?\nIl reste récupérable avec git tant que la suppression n\'est pas promue.',
      {danger: true, libelle: 'Supprimer'})) return;
    await executer(conteneur, async () => {
      await SM.api('DELETE', '/api/fact?f=' + encodeURIComponent(f.file));
      etat.selection = null;
      etat.mode = 'vide';
    }, 'Fait supprimé');
  }

  async function enregistrer(conteneur, donnees, question) {
    const f = faitCourant();
    if (!f) return;
    if (!await SM.confirmer(question)) return;
    await executer(conteneur, async () => {
      await SM.api('PUT', '/api/fact?f=' + encodeURIComponent(f.file), donnees);
      etat.selection = cheminPour(donnees.name, donnees.domain, donnees.type);
      etat.mode = 'lire';
      etat.corps = null;
    }, 'Fait enregistré');
  }

  function modifier(conteneur) {
    const f = faitCourant();
    if (!f) return;
    if (!corpsPret(f)) {
      message(conteneur, 'Le contenu du fait n\'est pas lu, rien n\'est enregistré.', true);
      return;
    }
    const donnees = lireFormulaire(conteneur);
    // Re-tampon de la date de revue seulement si la case « J'ai vérifié » est cochée.
    const panneau = zone(conteneur, 'panneau');
    const caseVerifie = panneau && panneau.querySelector('[name="verifie"]');
    donnees.verifie = !!(caseVerifie && caseVerifie.checked);
    enregistrer(conteneur, donnees, 'Enregistrer les modifications du fait « ' + f.name + ' » ?');
  }

  function deplacer(conteneur) {
    const f = faitCourant();
    if (!f) return;
    const v = valeursDe(f);
    const champ = zone(conteneur, 'panneau').querySelector('[name="domain"]');
    v.domain = nettoyerDomaine(champ ? champ.value : '');
    if (v.domain === domaineSemantique(f)) { etat.mode = 'lire'; dessinerPanneau(conteneur); return; }
    if (!corpsPret(f)) {
      message(conteneur, 'Le contenu du fait n\'est pas encore lu, réessaie dans un instant.', true);
      return;
    }
    enregistrer(conteneur, v, 'Déplacer le fait « ' + f.name + ' » vers ' + (v.domain || 'général') + ' ?');
  }

  function similaires(conteneur, liste) {
    const el = zone(conteneur, 'similaires');
    if (!el) return;
    SM.remplir(el, html`<div class="carte alerte-doublon">
      <b class="warn">Ce fait ressemble à un fait existant.</b>
      <div class="mut">Mieux vaut mettre à jour l'existant que d'empiler un doublon.</div>
      <table>${liste.map(s => html`<tr>
        <td><button type="button" class="lien-fait" data-action="ouvrir" data-file="${s.file}">${s.name}</button></td>
        <td class="droite mono mut">${Math.round((Number(s.score) || 0) * 100)} %</td></tr>`)}</table>
      <button type="button" class="bouton" data-action="creer-quand-meme">Créer quand même</button>
    </div>`);
  }

  async function creer(conteneur, forcer) {
    const v = lireFormulaire(conteneur);
    etat.saisie = v;
    if (!v.name) { message(conteneur, 'Donne un nom au fait.', true); return; }
    if (!forcer) {
      let sim = null;
      try {
        sim = await SM.api('POST', '/api/similar', {name: v.name, description: v.description, body: v.body});
      } catch (e) {
        sim = null;   // détection indisponible : la création reste possible
      }
      if (sim && Array.isArray(sim.similar) && sim.similar.length) {
        similaires(conteneur, sim.similar);
        return;
      }
    }
    if (!await SM.confirmer('Créer le fait « ' + v.name + ' » dans ta copie de travail ?')) return;
    await executer(conteneur, async () => {
      await SM.api('POST', '/api/fact', v);
      etat.selection = cheminPour(v.name, v.domain, v.type);
      etat.mode = 'lire';
      etat.saisie = null;
      etat.corps = null;
    }, 'Fait créé');
  }

  async function renommer(conteneur) {
    const ancien = etat.filtres.domaine;
    const champ = zone(conteneur, 'panneau').querySelector('[name="nouveau"]');
    const nouveau = slugifier(champ ? champ.value : '');
    if (!ancien || !nouveau || nouveau === ancien) { message(conteneur, 'Choisis un nouveau nom.', true); return; }
    if (!await SM.confirmer('Renommer le domaine « ' + ancien + ' » en « ' + nouveau + ' » ?\nSes faits sont déplacés dans le dossier du nouveau domaine.')) return;
    await executer(conteneur, async () => {
      await SM.api('POST', '/api/rename-domain', {old: ancien, new: nouveau});
      etat.filtres.domaine = nouveau;
      etat.mode = 'vide';
      etat.selection = null;
    }, 'Domaine renommé');
  }

  async function chercherContenu(conteneur) {
    const q = etat.filtres.texte.trim();
    if (!q) return;
    try {
      const res = await SM.api('GET', '/search?q=' + encodeURIComponent(q));
      etat.contenu = {q: q.toLowerCase(), fichiers: (Array.isArray(res) ? res : []).map(f => f.file)};
    } catch (e) {
      SM.notifier('Recherche dans le contenu indisponible : ' + e.message, true);
      return;
    }
    dessinerListe(conteneur);
  }

  // --- événements ---------------------------------------------------------------------------

  function surClic(conteneur, e) {
    const cible = e.target && e.target.closest ? e.target.closest('[data-action]') : null;
    if (!cible) return;
    const action = cible.dataset.action;
    if (action === 'ouvrir') {
      etat.selection = cible.dataset.file;
      etat.mode = 'lire';
      dessinerListe(conteneur);
      dessinerPanneau(conteneur);
    } else if (action === 'nouveau') {
      etat.mode = 'nouveau';
      etat.saisie = null;
      dessinerPanneau(conteneur);
    } else if (action === 'modifier' || action === 'deplacer' || action === 'renommer') {
      etat.mode = action;
      dessinerPanneau(conteneur);
    } else if (action === 'annuler') {
      etat.mode = faitCourant() ? 'lire' : 'vide';
      etat.saisie = null;
      dessinerPanneau(conteneur);
    } else if (action === 'relire') {
      etat.corps = null;   // nouvelle lecture du corps, le formulaire suit si elle réussit
      dessinerPanneau(conteneur);
    } else if (action === 'supprimer') {
      supprimer(conteneur);
    } else if (action === 'enregistrer') {
      modifier(conteneur);
    } else if (action === 'valider-deplacement') {
      deplacer(conteneur);
    } else if (action === 'creer') {
      creer(conteneur, false);
    } else if (action === 'creer-quand-meme') {
      creer(conteneur, true);
    } else if (action === 'valider-renommage') {
      renommer(conteneur);
    } else if (action === 'contenu') {
      chercherContenu(conteneur);
    } else if (action === 'effacer') {
      etat.filtres = Object.assign({}, FILTRES_VIDES);
      etat.contenu = null;
      SM.rafraichir();
    }
  }

  function surSaisie(conteneur, e) {
    const champ = e.target;
    if (!champ || !champ.dataset) return;
    // Saisie modifiée : l'alerte de doublon ne vaut plus, la prochaine création revérifie.
    const doublons = zone(conteneur, 'similaires');
    if (doublons && doublons.firstChild && e.type === 'input') SM.remplir(doublons, SM.html``);
    if (champ.dataset.slug === 'nom' && e.type === 'input') {
      const v = slugifier(champ.value);
      if (v !== champ.value && !/-$/.test(champ.value)) champ.value = v;
    } else if (champ.dataset.slug === 'domaine' && e.type === 'input') {
      const v = slugifierDomaine(champ.value);
      if (v !== champ.value && !/[-/]$/.test(champ.value)) champ.value = v;
    }
    const filtre = champ.dataset.filtre;
    if (!filtre || !(filtre in etat.filtres)) return;
    if (etat.filtres[filtre] === champ.value) return;
    etat.filtres[filtre] = champ.value;
    if (filtre === 'texte') etat.contenu = null;
    if (filtre === 'domaine' && etat.mode === 'renommer') {
      etat.mode = faitCourant() ? 'lire' : 'vide';
      dessinerPanneau(conteneur);
    }
    dessinerListe(conteneur);
  }

  // --- écran --------------------------------------------------------------------------------

  function choix(filtre, libelle, options) {
    const courant = etat.filtres[filtre];
    return html`<select class="champ" data-filtre="${filtre}" aria-label="${libelle}">
      ${options.map(o => html`<option value="${o.valeur}" ${o.valeur === courant ? brut('selected') : ''}>${o.libelle}</option>`)}
    </select>`;
  }

  async function rendre(conteneur) {
    if (etat.vault !== SM.vaultCourant) {
      etat.vault = SM.vaultCourant;
      etat.filtres = Object.assign({}, FILTRES_VIDES);
      etat.contenu = null;
      etat.selection = null;
      etat.mode = 'vide';
      etat.corps = null;
      etat.saisie = null;
    }
    etat.corps = null;   // relu à chaque rendu : le fait a pu changer depuis la dernière lecture
    const reponse = await SM.api('GET', '/api/faits');
    faits = Array.isArray(reponse) ? reponse : [];
    if (etat.selection && !faitCourant()) {
      etat.selection = null;
      if (etat.mode !== 'nouveau') etat.mode = 'vide';
    }
    const liste = domaines();
    if (etat.filtres.domaine && liste.indexOf(etat.filtres.domaine) < 0) etat.filtres.domaine = '';
    if (etat.mode === 'renommer' && !etat.filtres.domaine) etat.mode = 'vide';

    SM.remplir(conteneur, html`
      <div class="titre-ligne">
        <h1 class="ecran-titre">Faits</h1>
        <button type="button" class="bouton principal-action" data-action="nouveau">Nouveau fait</button>
      </div>
      <div class="barre-outils">
        <input class="champ recherche" type="search" data-filtre="texte" value="${etat.filtres.texte}"
          placeholder="Chercher dans les noms et descriptions" aria-label="Chercher" autocomplete="off" spellcheck="false">
        ${choix('domaine', 'Domaine', [{valeur: '', libelle: 'Tous les domaines'}].concat(liste.map(d => ({valeur: d, libelle: d}))))}
        ${choix('type', 'Type', [{valeur: '', libelle: 'Tous les types'}].concat(TYPES.map(t => ({valeur: t.valeur, libelle: t.libelle}))))}
        ${choix('portee', 'Équipe ou perso', [{valeur: '', libelle: 'Équipe et perso'}, {valeur: 'equipe', libelle: "Faits d'équipe"}, {valeur: 'perso', libelle: 'Faits perso ou locaux'}])}
        ${choix('fraicheur', 'Fraîcheur', [{valeur: '', libelle: 'Toute fraîcheur'}, {valeur: 'a_jour', libelle: 'À jour'}, {valeur: 'perimes', libelle: 'À revérifier'}])}
        <button type="button" class="lien" data-action="effacer">Effacer les filtres</button>
      </div>
      <div class="faits-disposition">
        <div class="carte" data-zone="liste"></div>
        <aside class="carte faits-panneau" data-zone="panneau" aria-label="Fait ouvert"></aside>
      </div>`);
    conteneur.addEventListener('click', e => surClic(conteneur, e));
    conteneur.addEventListener('input', e => surSaisie(conteneur, e));
    conteneur.addEventListener('change', e => surSaisie(conteneur, e));
    dessinerListe(conteneur);
    await dessinerPanneau(conteneur);
  }

  SM.ecrans.faits = {titre: 'Faits', icone: 'faits', rendre};
})(window.SM);
