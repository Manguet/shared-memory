"""Front de la vue locale (assets/viewer/) : syntaxe, échappement, palette, commandes, réseau."""
import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
import urllib.request
try:
    from tests._outils import BASH
except ImportError:                      # découverte lancée depuis tests/
    from _outils import BASH

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
VIEWER = os.path.join(ROOT, "assets", "viewer")
NODE = shutil.which("node")

PALETTE = ("#06060c", "#0e0c1a", "#141126", "#231d3d", "#e6ecff", "#7d89a8",
           "#a855f7", "#2dd4bf", "#34d399", "#fbbf24", "#f87171")

# Charge app.js dans un contexte minimal (ni document ni navigateur) puis rend une interpolation
# hostile, une valeur brut() et un gabarit imbriqué.
_NODE_ECHAPPEMENT = r"""
const fs = require('fs'), vm = require('vm');
const ctx = {window: {}, console: console};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx, {filename: 'app.js'});
const SM = ctx.window.SM;
const hostile = '<img src=x onerror=alert(1)>';
const sortie = {
  simple: String(SM.html`<b>${hostile}</b>`),
  attribut: String(SM.html`<i title="${'" onmouseover="x'}">t</i>`),
  liste: String(SM.html`<ul>${[hostile, 'a&b'].map(x => SM.html`<li>${x}</li>`)}</ul>`),
  brut: String(SM.html`<p>${SM.brut('<em>ok</em>')}</p>`),
};
process.stdout.write(JSON.stringify(sortie));
"""

# Tableau du journal partagé (SM.tableauJournal) : regroupement par jour, légende des étiquettes.
_NODE_JOURNAL = r"""
const fs = require('fs'), vm = require('vm');
const ctx = {window: {}, console: console};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx, {filename: 'app.js'});
const SM = ctx.window.SM;
const maintenant = new Date();
const hier = new Date(maintenant); hier.setDate(hier.getDate() - 1);
const vieux = new Date(2026, 0, 5, 9, 30);
const iso = d => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19);
const entrees = [
  {date: iso(maintenant), type: 'SYNC', message: 'au lancement de la vue', ok: true},
  {date: iso(maintenant), type: 'FUS', message: 'Fusion par Alice : a'},
  {date: iso(hier), type: 'PROM', message: 'Proposition de Alice : a'},
  {date: iso(vieux), type: 'COMMIT', message: 'Commit de Alice : init'},
  {date: iso(vieux), type: 'INCONNU', message: 'autre'},
];
process.stdout.write(JSON.stringify({
  tout: String(SM.tableauJournal(entrees)),
  limite: String(SM.tableauJournal(entrees, 2)),
}));
"""

ECRANS = ("accueil", "faits", "brouillons", "reverifier", "propositions", "activite", "commandes")
NOUVEAUX = ("ecran-faits.js", "ecran-brouillons.js", "ecran-reverifier.js",
            "ecran-propositions.js", "ecran-activite.js")

# Charge app.js puis chaque écran dans un contexte minimal, et liste les écrans enregistrés.
_NODE_ENREGISTREMENT = r"""
const fs = require('fs'), vm = require('vm');
const ctx = {window: {}, console: console};
vm.createContext(ctx);
for (const f of process.argv.slice(1)) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx, {filename: f});
const e = ctx.window.SM.ecrans;
process.stdout.write(JSON.stringify(Object.keys(e).filter(k => e[k] && typeof e[k].rendre === 'function')));
"""

# Rend chaque nouvel écran avec des données hostiles (SM.api simulé, DOM factice), ouvre un fait
# et une comparaison par un clic simulé, puis renvoie tout le HTML produit.
_NODE_HOSTILE = r"""
const fs = require('fs'), vm = require('vm');
const H = '<img src=x onerror=alert(1)>';
const sorties = [];
function element() {
  const ecouteurs = {};
  return {
    ecouteurs, isConnected: true, dataset: {}, value: '', checked: false,
    set innerHTML(v) { sorties.push(String(v)); }, get innerHTML() { return ''; },
    addEventListener(type, f) { (ecouteurs[type] = ecouteurs[type] || []).push(f); },
    removeEventListener() {}, querySelector() { return element(); },
    querySelectorAll() { return []; }, focus() {}, closest() { return null; },
    classList: {add() {}, remove() {}, toggle() {}},
  };
}
const ctx = {window: {}, console, setTimeout, clearTimeout, Promise, URLSearchParams,
             encodeURIComponent, decodeURIComponent};
vm.createContext(ctx);
for (const f of process.argv.slice(1)) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx, {filename: f});
const SM = ctx.window.SM;
const fait = {file: 'd/' + H + '.md', name: H, description: H, type: 'project', reviewed: '2020-01-01',
              local: false, domain: H, path: [H]};
const reponses = {
  '/api/faits': [fait, Object.assign({}, fait, {file: 'x.md', type: H, reviewed: H, local: true})],
  '/api/brouillons': {brouillons: [{file: H, statut: H}],
                      mises_de_cote: [{file: H, date: H, autres: 2, supprime: false},
                                      {file: H + '2', date: H, autres: 0, supprime: true}]},
  '/api/comparer': {mienne: H + '\nligne', equipe: H},
  '/api/a-reverifier': {perimes: [fait], code_disparu: [{file: H, chemin: H}]},
  '/api/qualite': [{file: H, rule: H, severity: H, fixable: true, message: H}],
  '/api/propositions': [{branche: 'promote/' + H, auteur: H, date: H, faits: [{file: H, statut: H}]}],
  '/api/activite': [{date: '2026-12-08T10:00:00', type: H, message: H},
                    {date: H, type: 'SYNC', ok: false, message: H}],
  '/search': [fait],
  '/api/similar': {similar: [{file: H, name: H, score: 0.9}]},
};
const appels = [];
SM.api = async (methode, chemin, corps) => {
  appels.push(methode + ' ' + chemin);
  const cle = Object.keys(reponses).find(k => chemin === k || chemin.startsWith(k + '?'));
  if (!cle) throw new Error('route inattendue ' + chemin);
  return JSON.parse(JSON.stringify(reponses[cle]));
};
SM.texte = async () => H + '\n### ' + H + '\n`' + H + '` **' + H + '**';
SM.resume = async () => ({a_faire: [], chiffres: {}});
SM.confirmer = async () => false;
const attendre = () => new Promise(r => setTimeout(r, 30));
function clic(conteneur, donnees) {
  const cible = Object.assign(element(), {dataset: donnees});
  const ev = {target: {closest: () => cible}, preventDefault() {}};
  for (const f of conteneur.ecouteurs.click || []) f(ev);
}
(async () => {
  for (const nom of ['faits', 'brouillons', 'reverifier', 'propositions', 'activite']) {
    const c = element();
    await SM.ecrans[nom].rendre(c);
    await attendre();
    if (nom === 'faits') {
      clic(c, {action: 'ouvrir', file: fait.file});
      await attendre();
      clic(c, {action: 'modifier'});
      await attendre();
      clic(c, {action: 'nouveau'});
      await attendre();
    }
    if (nom === 'brouillons') {
      clic(c, {action: 'comparer', file: H});
      await attendre();
    }
  }
  process.stdout.write(JSON.stringify({sorties, appels}));
})().catch(e => { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
"""

# Écran Faits : Modifier ne doit jamais envoyer un PUT tant que le corps du fait n'est pas lu
# (lecture en cours ou en échec), et le corps est relu à chaque rendu de l'écran.
_NODE_CORPS = r"""
const fs = require('fs'), vm = require('vm');
function element() {
  const ecouteurs = {};
  return {
    ecouteurs, isConnected: true, dataset: {}, value: '', checked: false,
    set innerHTML(v) {}, get innerHTML() { return ''; },
    addEventListener(type, f) { (ecouteurs[type] = ecouteurs[type] || []).push(f); },
    removeEventListener() {}, querySelector() { return element(); },
    querySelectorAll() { return []; }, focus() {}, closest() { return null; },
    classList: {add() {}, remove() {}, toggle() {}},
  };
}
const attendre = () => new Promise(r => setTimeout(r, 30));
function clic(c, donnees) {
  const cible = Object.assign(element(), {dataset: donnees});
  for (const f of c.ecouteurs.click || []) f({target: {closest: () => cible}, preventDefault() {}});
}
const fait = {file: 'd/a.md', name: 'a', description: 'd', type: 'project', reviewed: '2026-12-01',
              local: false, domain: 'd', path: ['d']};
async function scenario(fichiers, texte) {
  const ctx = {window: {}, console, setTimeout, clearTimeout, Promise, encodeURIComponent};
  vm.createContext(ctx);
  for (const f of fichiers) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx, {filename: f});
  const SM = ctx.window.SM;
  const appels = [];
  let lectures = 0;
  SM.api = async (m, chemin) => { appels.push(m + ' ' + chemin); return m === 'GET' ? [fait] : {}; };
  SM.texte = () => { lectures++; return texte(); };
  SM.confirmer = async () => true;
  SM.notifier = () => {};
  SM.rafraichir = () => {};
  const c = element();
  await SM.ecrans.faits.rendre(c);
  clic(c, {action: 'ouvrir', file: fait.file});
  await attendre();
  const avant = lectures;
  SM.ecrans.faits.rendre(element()).catch(() => {});   // pas d'await : /fact peut ne jamais répondre
  await attendre();
  const relu = lectures > avant;
  clic(c, {action: 'modifier'});
  await attendre();
  clic(c, {action: 'enregistrer'});
  await attendre();
  return {puts: appels.filter(a => a.startsWith('PUT')).length, relu};
}
(async () => {
  const f = process.argv.slice(1);
  const out = {
    en_cours: await scenario(f, () => new Promise(() => {})),
    echec: await scenario(f, () => Promise.reject(new Error('illisible'))),
    lu: await scenario(f, () => Promise.resolve('corps')),
  };
  process.stdout.write(JSON.stringify(out));
})().catch(e => { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
"""


# Écran Faits : la case « J'ai vérifié ce fait contre le code » du formulaire Modifier, décochée
# par défaut, est la seule à demander le re-tampon (verifie: true). Déplacer ne le demande jamais.
_NODE_VERIFIE = r"""
const fs = require('fs'), vm = require('vm');
const champs = {};
const rendus = [];
function element() {
  const ecouteurs = {};
  return {
    ecouteurs, isConnected: true, dataset: {}, value: '', checked: false,
    set innerHTML(v) { rendus.push(String(v)); }, get innerHTML() { return ''; },
    addEventListener(type, f) { (ecouteurs[type] = ecouteurs[type] || []).push(f); },
    removeEventListener() {},
    querySelector(sel) { return champs[sel] || (champs[sel] = element()); },
    querySelectorAll() { return []; }, focus() {}, closest() { return null; },
    classList: {add() {}, remove() {}, toggle() {}},
  };
}
const attendre = () => new Promise(r => setTimeout(r, 30));
function clic(c, donnees) {
  const cible = Object.assign(element(), {dataset: donnees});
  for (const f of c.ecouteurs.click || []) f({target: {closest: () => cible}, preventDefault() {}});
}
const fait = {file: 'd/a.md', name: 'a', description: 'd', type: 'project', reviewed: '2020-01-01',
              local: false, domain: 'd', path: ['d']};
(async () => {
  const ctx = {window: {}, console, setTimeout, clearTimeout, Promise, encodeURIComponent};
  vm.createContext(ctx);
  for (const f of process.argv.slice(1)) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx, {filename: f});
  const SM = ctx.window.SM;
  const puts = [];
  SM.api = async (m, chemin, corps) => { if (m === 'PUT') puts.push(corps); return m === 'GET' ? [fait] : {}; };
  SM.texte = async () => 'corps';
  SM.confirmer = async () => true;
  SM.notifier = () => {};
  SM.rafraichir = () => {};
  champs['[name="name"]'] = Object.assign(element(), {value: 'a'});
  champs['[name="type"]'] = Object.assign(element(), {value: 'project'});
  champs['[name="domain"]'] = Object.assign(element(), {value: 'd'});
  const c = element();
  await SM.ecrans.faits.rendre(c);
  clic(c, {action: 'ouvrir', file: fait.file});
  await attendre();
  clic(c, {action: 'modifier'});
  await attendre();
  const formulaire = rendus.filter(h => h.indexOf('Modifier a') >= 0 && h.indexOf('name="body"') >= 0).pop() || '';
  clic(c, {action: 'enregistrer'});                      // case décochée
  await attendre();
  clic(c, {action: 'modifier'});
  await attendre();
  champs['[name="verifie"]'] = Object.assign(element(), {checked: true});
  clic(c, {action: 'enregistrer'});                      // case cochée
  await attendre();
  champs['[name="verifie"]'] = Object.assign(element(), {checked: true});   // reste d'un formulaire
  clic(c, {action: 'ouvrir', file: fait.file});          // relit le corps, comme après rafraîchir
  await attendre();
  clic(c, {action: 'deplacer'});
  await attendre();
  champs['[name="domain"]'] = Object.assign(element(), {value: 'autre'});
  clic(c, {action: 'valider-deplacement'});
  await attendre();
  const caseHtml = (formulaire.match(/<input[^>]*name="verifie"[^>]*>/) || [''])[0];
  process.stdout.write(JSON.stringify({caseHtml, verifies: puts.map(p => p.verifie === true),
                                       domaines: puts.map(p => p.domain)}));
})().catch(e => { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
"""


# Écran Brouillons : un 409 sur « Garder la suppression » explique et propose d'écraser après une
# seconde confirmation, comme « Garder la mienne ».
_NODE_SUPPRESSION_409 = r"""
const fs = require('fs'), vm = require('vm');
function element() {
  const ecouteurs = {};
  return {
    ecouteurs, isConnected: true, dataset: {}, value: '', checked: false,
    set innerHTML(v) {}, get innerHTML() { return ''; },
    addEventListener(type, f) { (ecouteurs[type] = ecouteurs[type] || []).push(f); },
    removeEventListener() {}, querySelector() { return element(); },
    querySelectorAll() { return []; }, focus() {}, closest() { return null; },
    classList: {add() {}, remove() {}, toggle() {}},
  };
}
const attendre = () => new Promise(r => setTimeout(r, 30));
async function scenario(fichiers, accepteEcraser) {
  const ctx = {window: {}, console, setTimeout, clearTimeout, Promise, encodeURIComponent};
  vm.createContext(ctx);
  for (const f of fichiers) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx, {filename: f});
  const SM = ctx.window.SM;
  const posts = [];
  const questions = [];
  SM.api = async (m, chemin, corps) => {
    if (m === 'GET') return {brouillons: [], mises_de_cote: [{file: 'd/a.md', date: '2026-12-01', autres: 0, supprime: true}]};
    posts.push(Object.assign({route: chemin}, corps));
    if (!corps.ecraser) { const e = new Error('modifié'); e.status = 409; throw e; }
    return {ok: true};
  };
  SM.confirmer = async (q) => { questions.push(q); return questions.length === 1 || accepteEcraser; };
  SM.notifier = () => {};
  SM.rafraichir = () => {};
  const c = element();
  await SM.ecrans.brouillons.rendre(c);
  const cible = Object.assign(element(), {dataset: {action: 'garder-suppression', file: 'd/a.md'}});
  for (const f of c.ecouteurs.click || []) f({target: {closest: () => cible}, preventDefault() {}});
  await attendre();
  return {posts, questions: questions.length};
}
(async () => {
  const f = process.argv.slice(1);
  process.stdout.write(JSON.stringify({oui: await scenario(f, true), non: await scenario(f, false)}));
})().catch(e => { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
"""


# Écran Faits : après une lecture du corps en échec, Modifier affiche l'erreur et propose de
# réessayer ou de revenir à la lecture, au lieu de rester sur « Lecture du fait en cours ».
_NODE_MODIFIER_ECHEC = r"""
const fs = require('fs'), vm = require('vm');
const rendus = [];
function element() {
  const ecouteurs = {};
  return {
    ecouteurs, isConnected: true, dataset: {}, value: '', checked: false,
    set innerHTML(v) { rendus.push(String(v)); }, get innerHTML() { return ''; },
    addEventListener(type, f) { (ecouteurs[type] = ecouteurs[type] || []).push(f); },
    removeEventListener() {}, querySelector() { return element(); },
    querySelectorAll() { return []; }, focus() {}, closest() { return null; },
    classList: {add() {}, remove() {}, toggle() {}},
  };
}
const attendre = () => new Promise(r => setTimeout(r, 30));
function clic(c, donnees) {
  const cible = Object.assign(element(), {dataset: donnees});
  for (const f of c.ecouteurs.click || []) f({target: {closest: () => cible}, preventDefault() {}});
}
const fait = {file: 'd/a.md', name: 'a', description: 'd', type: 'project', reviewed: '2026-12-01',
              local: false, domain: 'd', path: ['d']};
const panneau = h => h.indexOf('data-zone="message"') >= 0;
(async () => {
  const ctx = {window: {}, console, setTimeout, clearTimeout, Promise, encodeURIComponent};
  vm.createContext(ctx);
  for (const f of process.argv.slice(1)) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx, {filename: f});
  const SM = ctx.window.SM;
  let lectures = 0;
  SM.api = async (m) => (m === 'GET' ? [fait] : {});
  SM.texte = async () => { lectures++; if (lectures === 1) throw new Error('disque indisponible'); return 'corps relu'; };
  SM.confirmer = async () => true;
  SM.notifier = () => {};
  SM.rafraichir = () => {};
  const c = element();
  await SM.ecrans.faits.rendre(c);
  clic(c, {action: 'ouvrir', file: fait.file});
  await attendre();
  clic(c, {action: 'modifier'});
  await attendre();
  const apresEchec = rendus.filter(panneau).pop() || '';
  clic(c, {action: 'relire'});
  await attendre();
  await attendre();
  const apresRelecture = rendus.filter(panneau).pop() || '';
  process.stdout.write(JSON.stringify({apresEchec, apresRelecture, lectures}));
})().catch(e => { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
"""


def _fichiers(*exts):
    return sorted(p for ext in exts for p in glob.glob(os.path.join(VIEWER, "*" + ext)))


def _lire(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class ViewerFrontTest(unittest.TestCase):
    def test_js_files_parse(self):
        js = _fichiers(".js")
        noms = {os.path.basename(p) for p in js}
        for attendu in ("app.js", "ecran-accueil.js", "ecran-commandes.js"):
            self.assertIn(attendu, noms)
        if NODE is None:
            self.skipTest("node absent")
        for p in js:
            r = subprocess.run([NODE, "--check", p], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 0, "%s : %s" % (os.path.basename(p), r.stderr))

    def test_html_escapes_interpolations(self):
        app = os.path.join(VIEWER, "app.js")
        self.assertTrue(os.path.isfile(app), "app.js absent")
        if NODE is None:
            self.skipTest("node absent")
        r = subprocess.run([NODE, "-e", _NODE_ECHAPPEMENT, app], capture_output=True, text=True,
                           timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        import json
        out = json.loads(r.stdout)
        self.assertNotIn("<img", out["simple"])
        self.assertIn("&lt;img", out["simple"])
        self.assertTrue(out["simple"].startswith("<b>") and out["simple"].endswith("</b>"))
        self.assertNotIn('" onmouseover', out["attribut"])
        self.assertNotIn("<img", out["liste"])
        self.assertIn("<li>", out["liste"])          # un gabarit imbriqué n'est pas ré-échappé
        self.assertIn("a&amp;b", out["liste"])
        self.assertEqual(out["brut"], "<p><em>ok</em></p>")

    def test_journal_grouped_by_day_with_legend(self):
        if NODE is None:
            self.skipTest("node absent")
        r = subprocess.run([NODE, "-e", _NODE_JOURNAL, os.path.join(VIEWER, "app.js")],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        tout = out["tout"]
        # Un en-tête par jour, dans l'ordre.
        i, j, k = tout.find("Aujourd&#39;hui"), tout.find("Hier"), tout.find("05/01/2026")
        self.assertTrue(0 <= i < j < k, tout)
        self.assertEqual(tout.count('class="jour"'), 3)
        # Légende au survol de chaque étiquette connue, COMMIT neutre.
        self.assertIn('title="Synchro', tout)
        self.assertIn('title="Fusion', tout)
        self.assertIn('title="Proposition', tout)
        self.assertRegex(tout, r'class="tag mono neutre"[^>]*title="Commit direct')
        self.assertIn(">COMMIT<", tout)
        self.assertIn(">INCONNU<", tout)
        # Une limite ne garde que les premières entrées (et leurs jours).
        limite = out["limite"]
        self.assertIn("Fusion par Alice", limite)
        self.assertNotIn("Proposition de Alice", limite)
        self.assertEqual(limite.count('class="jour"'), 1)

    def test_each_screen_has_an_h1(self):
        # Lecteurs d'écran : chaque écran s'annonce par un titre de niveau 1.
        for nom in ECRANS:
            src = _lire(os.path.join(VIEWER, "ecran-%s.js" % nom))
            self.assertRegex(src, r"<h1[ >]", "ecran-%s.js sans h1" % nom)

    def test_nav_counters_have_spoken_labels(self):
        # « Faits4 » lu d'une traite : le bouton porte un libellé « Faits, 4 ».
        app = _lire(os.path.join(VIEWER, "app.js"))
        self.assertRegex(app, r'aria-label="\$\{[^}]*\}"')
        css = _lire(os.path.join(VIEWER, "style.css"))
        self.assertIn(".visuellement-cache", css)

    def test_freshness_threshold_comes_from_server(self):
        # Le seuil vit dans stale.STALE_DAYS : le front ne l'écrit pas en dur.
        for nom in ("ecran-accueil.js", "ecran-reverifier.js", "ecran-commandes.js"):
            self.assertNotIn("90 jours", _lire(os.path.join(VIEWER, nom)), nom)

    def test_ring_does_not_reuse_empty_card_class(self):
        self.assertNotIn(".anneau.vide", _lire(os.path.join(VIEWER, "style.css")))
        self.assertNotIn("'vide'", _lire(os.path.join(VIEWER, "ecran-accueil.js")))

    def test_screens_table_has_no_prototype(self):
        # #constructor dans l'adresse ne doit pas désigner un « écran » hérité d'Object.
        if NODE is None:
            self.skipTest("node absent")
        code = ("const fs=require('fs'),vm=require('vm');const ctx={window:{},console};"
                "vm.createContext(ctx);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),ctx);"
                "process.stdout.write(String(Object.getPrototypeOf(ctx.window.SM.ecrans)))")
        r = subprocess.run([NODE, "-e", code, os.path.join(VIEWER, "app.js")],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.stdout, "null", r.stderr)

    def test_only_app_js_assigns_innerhtml(self):
        js = _fichiers(".js")
        self.assertTrue(js, "aucun fichier js")
        motif = re.compile(r"\.(innerHTML|outerHTML)\s*\+?=|insertAdjacentHTML|document\.write")
        for p in js:
            if os.path.basename(p) == "app.js":
                self.assertRegex(_lire(p), r"\.innerHTML\s*=")
                continue
            self.assertIsNone(motif.search(_lire(p)),
                              "%s écrit du HTML sans passer par app.js" % os.path.basename(p))

    def test_palette_values_present(self):
        css = os.path.join(VIEWER, "style.css")
        self.assertTrue(os.path.isfile(css), "style.css absent")
        contenu = _lire(css).lower()
        for couleur in PALETTE:
            self.assertIn(couleur, contenu, "couleur %s absente de style.css" % couleur)

    def test_every_skill_in_commandes(self):
        """Garde-fou anti-dérive : l'écran Commandes cite chaque skill memory-*."""
        skills_dir = os.path.join(ROOT, "skills")
        skills = sorted(d for d in os.listdir(skills_dir)
                        if d.startswith("memory-") and os.path.isdir(os.path.join(skills_dir, d)))
        self.assertEqual(len(skills), 13)   # filet : si on ajoute un skill, penser à Commandes
        ecran = os.path.join(VIEWER, "ecran-commandes.js")
        self.assertTrue(os.path.isfile(ecran), "ecran-commandes.js absent")
        contenu = _lire(ecran)
        for name in skills:
            self.assertRegex(contenu, r"/%s\b" % re.escape(name),
                             "L'écran Commandes ne mentionne pas /%s" % name)

    def test_no_network_calls_to_other_hosts(self):
        fichiers = _fichiers(".js", ".css", ".html")
        self.assertTrue(os.path.isfile(os.path.join(VIEWER, "index.html")), "index.html absent")
        for p in fichiers:
            contenu = _lire(p).lower()
            for motif in ("http://", "https://", "//fonts.", "@import"):
                self.assertNotIn(motif, contenu, "%s contient %s" % (os.path.basename(p), motif))

    def test_favicon_svg_declared_and_self_contained(self):
        index = _lire(os.path.join(VIEWER, "index.html"))
        self.assertRegex(index, r'<link rel="icon" type="image/svg\+xml" href="/assets/favicon\.svg">')
        svg = _lire(os.path.join(VIEWER, "favicon.svg"))
        self.assertTrue(svg.lstrip().startswith("<svg"))
        # Seul l'identifiant de namespace SVG est permis, aucune ressource externe.
        sans_ns = svg.replace('xmlns="http://www.w3.org/2000/svg"', "")
        for motif in ("http://", "https://", "href=", "<script", "@import"):
            self.assertNotIn(motif, sans_ns.lower())
        for couleur in ("#a855f7", "#2dd4bf"):
            self.assertIn(couleur, svg)

    def _ecrans_js(self):
        return [os.path.join(VIEWER, "app.js")] + sorted(
            p for p in glob.glob(os.path.join(VIEWER, "ecran-*.js")))

    def test_each_screen_registers(self):
        for nom in NOUVEAUX:
            self.assertTrue(os.path.isfile(os.path.join(VIEWER, nom)), "%s absent" % nom)
        if NODE is None:
            self.skipTest("node absent")
        r = subprocess.run([NODE, "-e", _NODE_ENREGISTREMENT] + self._ecrans_js(),
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        import json
        self.assertEqual(sorted(json.loads(r.stdout)), sorted(ECRANS))
        # Les clés sont celles de la barre latérale déclarée dans app.js.
        app = _lire(os.path.join(VIEWER, "app.js"))
        for nom in ECRANS:
            self.assertIn("nom: '%s'" % nom, app)

    def test_screens_call_only_known_routes(self):
        serveur = _lire(os.path.join(ROOT, "scripts", "serve-viewer.py"))
        actions = re.search(r"^ACTIONS = \(([^)]*)\)", serveur, re.M).group(1)
        cites = set()
        for p in _fichiers(".js"):
            cites.update(re.findall(r"""['"`](/(?:api/[a-z/-]*|fact|search))""", _lire(p)))
        self.assertTrue(any(c.startswith("/api/action/") for c in cites), cites)
        for chemin in sorted(cites):
            if chemin.startswith("/api/action/"):
                nom = chemin[len("/api/action/"):]
                self.assertIn('"%s"' % nom, actions, chemin)
            elif re.search(r"""u\.path == ["']%s["']""" % re.escape(chemin), serveur):
                continue
            else:
                self.assertTrue(chemin.startswith("/api/"), chemin)
                nom = chemin[len("/api/"):]
                self.assertRegex(nom, r"^[a-z-]+$", chemin)
                self.assertIn('name == "%s"' % nom, serveur, "route inconnue %s" % chemin)

    def test_mark_reviewed_asks_confirmation(self):
        chemin = os.path.join(VIEWER, "ecran-reverifier.js")
        self.assertTrue(os.path.isfile(chemin), "ecran-reverifier.js absent")
        contenu = _lire(chemin)
        question = contenu.find("SM.confirmer(\"As-tu vérifié ce fait contre le code ?\"")
        appel = contenu.find("'/api/action/revu'")
        self.assertGreaterEqual(question, 0, "confirmation absente")
        self.assertGreaterEqual(appel, 0, "appel à /api/action/revu absent")
        self.assertLess(question, appel)
        self.assertRegex(contenu[question:appel], r"return")

    def test_screens_escape_hostile_data(self):
        for nom in NOUVEAUX:
            self.assertTrue(os.path.isfile(os.path.join(VIEWER, nom)), "%s absent" % nom)
        if NODE is None:
            self.skipTest("node absent")
        r = subprocess.run([NODE, "-e", _NODE_HOSTILE] + self._ecrans_js(),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        import json
        out = json.loads(r.stdout)
        tout = "\n".join(out["sorties"])
        self.assertIn("&lt;img", tout)               # les données hostiles sont bien rendues
        self.assertNotIn("<img", tout)
        self.assertNotIn("onerror=alert(1)>", tout)
        for route in ("/api/faits", "/api/brouillons", "/api/comparer", "/api/a-reverifier",
                      "/api/qualite", "/api/propositions", "/api/activite"):
            self.assertTrue(any(route in a for a in out["appels"]), route)

    def test_edit_requires_loaded_and_fresh_body(self):
        if NODE is None:
            self.skipTest("node absent")
        r = subprocess.run([NODE, "-e", _NODE_CORPS] + self._ecrans_js(),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        import json
        out = json.loads(r.stdout)
        self.assertEqual(out["en_cours"]["puts"], 0, "PUT envoyé pendant la lecture du corps")
        self.assertEqual(out["echec"]["puts"], 0, "PUT envoyé après une lecture en échec")
        self.assertEqual(out["lu"]["puts"], 1, "témoin : corps lu, le PUT part")
        for cas in ("en_cours", "echec", "lu"):
            self.assertTrue(out[cas]["relu"], "corps non relu au rendu suivant (%s)" % cas)

    def test_edit_restamps_only_when_verified_checkbox(self):
        if NODE is None:
            self.skipTest("node absent")
        r = subprocess.run([NODE, "-e", _NODE_VERIFIE] + self._ecrans_js(),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertTrue(out["caseHtml"], "case « J'ai vérifié ce fait contre le code » absente")
        self.assertIn('type="checkbox"', out["caseHtml"])
        self.assertNotIn("checked", out["caseHtml"], "la case doit être décochée par défaut")
        self.assertEqual(out["domaines"], ["d", "d", "autre"])
        self.assertEqual(out["verifies"], [False, True, False])

    def test_edit_form_labels_verified_checkbox(self):
        self.assertIn("J'ai vérifié ce fait contre le code",
                      _lire(os.path.join(VIEWER, "ecran-faits.js")))

    def test_keep_deletion_409_asks_then_overwrites(self):
        if NODE is None:
            self.skipTest("node absent")
        r = subprocess.run([NODE, "-e", _NODE_SUPPRESSION_409] + self._ecrans_js(),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out["oui"]["questions"], 2)
        self.assertEqual([p.get("ecraser") for p in out["oui"]["posts"]], [None, True])
        self.assertTrue(all(p["route"] == "/api/action/garder-suppression"
                            for p in out["oui"]["posts"]))
        self.assertEqual(len(out["non"]["posts"]), 1, "rien n'est écrasé sans confirmation")

    def test_edit_after_failed_read_offers_retry(self):
        if NODE is None:
            self.skipTest("node absent")
        r = subprocess.run([NODE, "-e", _NODE_MODIFIER_ECHEC] + self._ecrans_js(),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertNotIn("Lecture du fait en cours", out["apresEchec"])
        self.assertIn("disque indisponible", out["apresEchec"])
        self.assertIn('data-action="relire"', out["apresEchec"])
        self.assertIn('data-action="annuler"', out["apresEchec"])
        self.assertEqual(out["lectures"], 2)
        self.assertIn('name="body"', out["apresRelecture"], "formulaire attendu après relecture")
        self.assertIn("corps relu", out["apresRelecture"])


class ViewShLancementTest(unittest.TestCase):
    """view.sh démarre le serveur multi-vaults pour le projet courant, sans réseau ni navigateur."""

    def _git(self, *args, cwd=None):
        subprocess.run(["git"] + list(args), cwd=cwd, check=True, capture_output=True,
                       env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                                GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))

    def test_view_sh_starts_project_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = os.path.realpath(tmp)
            home = os.path.join(tmp, "home")
            projet = os.path.join(tmp, "projet")
            bare = os.path.join(tmp, "vault.git")
            clone = os.path.join(home, ".shared-memory", "vaults", "vault")
            etat = os.path.join(tmp, "tmpdir")
            for d in (home, projet, etat):
                os.makedirs(d)
            self._git("init", "-q", "--bare", "-b", "main", bare)
            self._git("clone", "-q", bare, clone)
            os.makedirs(os.path.join(clone, "outillage"))
            with open(os.path.join(clone, "outillage", "a.md"), "w", encoding="utf-8") as f:
                f.write("---\nname: a\ndescription: d\nmetadata:\n  type: project\n---\ncorps\n")
            self._git("add", "-A", cwd=clone)
            self._git("commit", "-q", "-m", "init", cwd=clone)
            self._git("push", "-q", "origin", "HEAD:main", cwd=clone)
            self._git("branch", "-u", "origin/main", cwd=clone)
            slug = re.sub(r"[^a-zA-Z0-9]", "-", projet)
            reg = os.path.join(home, ".config", "shared-memory", "registry.json")
            os.makedirs(os.path.dirname(reg))
            with open(reg, "w", encoding="utf-8") as f:
                json.dump({"projets": [{"slug": slug, "project_dir": projet, "vault": bare,
                                        "clone": clone, "symlink": ""}]}, f)
            env = dict(os.environ, HOME=home, CLAUDE_PROJECT_DIR=projet, TMPDIR=etat)
            for k in ("SM_CONFIG_DIR", "SM_REGISTRY"):
                env.pop(k, None)
            pid = None
            try:
                r = subprocess.run([BASH, os.path.join(ROOT, "scripts", "view.sh")], env=env,
                                   capture_output=True, text=True, timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr)
                m = re.search(r"LIEN À COMMUNIQUER[^:]*: (http://127\.0\.0\.1:(\d+)/)", r.stdout)
                self.assertTrue(m, r.stdout)
                with open(os.path.join(etat, "shared-memory-serve-%s.port" % slug)) as f:
                    pid = int(f.read().split(":")[0])
                html = None
                for _ in range(30):
                    try:
                        html = urllib.request.urlopen(m.group(1), timeout=3).read().decode("utf-8")
                        break
                    except OSError:
                        time.sleep(0.3)
                self.assertIsNotNone(html, "page injoignable")
                data = json.loads(re.search(r"const DATA = (.*?);</script>", html, re.S).group(1))
                self.assertTrue(data["vaults"])
                self.assertNotIn(clone, html)
                jr = os.path.join(home, ".shared-memory", "journal",
                                  re.sub(r"[^a-zA-Z0-9]", "-", clone) + ".jsonl")
                with open(jr, encoding="utf-8") as f:
                    lignes = [json.loads(x) for x in f if x.strip()]
                sync = [x for x in lignes if x["type"] == "SYNC"]
                self.assertTrue(sync, lignes)
                self.assertIn("au lancement de la vue", sync[0]["message"])
                self.assertIs(sync[0].get("ok"), True)
            finally:
                if pid is None:          # échec avant la lecture : le serveur tourne peut-être
                    try:
                        with open(os.path.join(etat, "shared-memory-serve-%s.port" % slug)) as f:
                            pid = int(f.read().split(":")[0])
                    except (OSError, ValueError):
                        pid = None
                if pid:
                    try:
                        os.kill(pid, 15)
                    except OSError:
                        pass


if __name__ == "__main__":
    unittest.main()
