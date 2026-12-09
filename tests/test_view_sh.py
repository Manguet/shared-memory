"""scripts/view.sh : synchro au lancement (journal SYNC) et réutilisation du serveur selon la version.

Chaque test a son HOME, son TMPDIR et ses dépôts dans un dossier temporaire. Aucun réseau : le
« remote » est un dépôt nu local. Les serveurs lancés par view.sh sont arrêtés en fin de test.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
try:
    from tests._outils import BASH
except ImportError:                      # découverte lancée depuis tests/
    from _outils import BASH

ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
VIEW_SH = os.path.join(ROOT, "scripts", "view.sh")
SERVE = os.path.join(ROOT, "scripts", "serve-viewer.py")
ASSETS = os.path.join(ROOT, "assets", "viewer")

FAIT = "---\nname: %s\ndescription: d\nmetadata:\n  type: project\n  reviewed: 2026-12-01\n---\n%s\n"

GIT_ENV = dict(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t", GIT_CONFIG_NOSYSTEM="1")


def _version_plugin():
    with open(os.path.join(ROOT, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
        return json.load(f)["version"]


def _ecrire(path, texte):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(texte)


class ViewShBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = os.path.realpath(self._tmp.name)
        self.home = os.path.join(self.tmp, "home")
        self.projet = os.path.join(self.tmp, "projet")
        self.etat = os.path.join(self.tmp, "tmpdir")
        self.bare = os.path.join(self.tmp, "vault.git")
        self.clone = os.path.join(self.home, ".shared-memory", "vaults", "vault")
        for d in (self.home, self.projet, self.etat):
            os.makedirs(d)
        self.slug = re.sub(r"[^a-zA-Z0-9]", "-", self.projet)
        self.pids = []

    def tearDown(self):
        for pid in self.pids + [self._pid_etat()]:
            if pid:
                try:
                    os.kill(pid, 15)
                except OSError:
                    pass
        self._tmp.cleanup()

    def git(self, *args, cwd=None, check=True):
        return subprocess.run(["git"] + list(args), cwd=cwd, check=check, capture_output=True,
                              text=True, env=dict(os.environ, HOME=self.home, **GIT_ENV))

    def enregistrer(self, vault_url=""):
        reg = os.path.join(self.home, ".config", "shared-memory", "registry.json")
        mem = os.path.join(self.home, ".claude", "projects", self.slug, "memory")
        _ecrire(reg, json.dumps({"projets": [{"slug": self.slug, "project_dir": self.projet,
                                              "vault": vault_url or self.bare,
                                              "clone": self.clone, "symlink": mem}]}))
        os.makedirs(os.path.dirname(mem))
        os.symlink(self.clone, mem)                          # projet câblé : vue saine

    def vault_avec_remote(self):
        """Dépôt nu + clone suivi (main -> origin/main) avec un fait committé."""
        self.git("init", "-q", "--bare", "-b", "main", self.bare)
        self.git("clone", "-q", self.bare, self.clone)
        _ecrire(os.path.join(self.clone, "outillage", "a.md"), FAIT % ("a", "corps"))
        self.git("add", "-A", cwd=self.clone)
        self.git("commit", "-q", "-m", "init", cwd=self.clone)
        self.git("push", "-q", "origin", "HEAD:main", cwd=self.clone)
        self.git("branch", "-u", "origin/main", cwd=self.clone)
        self.enregistrer()

    def vault_sans_remote(self):
        os.makedirs(self.clone)
        self.git("init", "-q", "-b", "main", self.clone)
        _ecrire(os.path.join(self.clone, "outillage", "a.md"), FAIT % ("a", "corps"))
        self.git("add", "-A", cwd=self.clone)
        self.git("commit", "-q", "-m", "init", cwd=self.clone)
        self.enregistrer(vault_url="git@exemple.invalid:vault.git")

    def collegue_pousse(self, rel, texte):
        """Un autre clone ajoute un fait et le pousse sur le dépôt nu."""
        autre = os.path.join(self.tmp, "collegue")
        self.git("clone", "-q", self.bare, autre)
        _ecrire(os.path.join(autre, rel), texte)
        self.git("add", "-A", cwd=autre)
        self.git("commit", "-q", "-m", "fait du collegue", cwd=autre)
        self.git("push", "-q", "origin", "HEAD:main", cwd=autre)

    def env(self):
        env = dict(os.environ, HOME=self.home, CLAUDE_PROJECT_DIR=self.projet, TMPDIR=self.etat,
                   **GIT_ENV)
        for k in ("SM_CONFIG_DIR", "SM_REGISTRY"):
            env.pop(k, None)
        return env

    def etat_path(self):
        return os.path.join(self.etat, "shared-memory-serve-%s.port" % self.slug)

    def _pid_etat(self):
        try:
            with open(self.etat_path()) as f:
                return int(f.read().split(":")[0])
        except (OSError, ValueError):
            return None

    def lancer(self):
        debut = time.monotonic()
        r = subprocess.run([BASH, VIEW_SH], env=self.env(), capture_output=True, text=True,
                           timeout=60)
        self.duree = time.monotonic() - debut
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        m = re.search(r"LIEN À COMMUNIQUER[^:]*: (http://127\.0\.0\.1:(\d+)/)", r.stdout)
        self.assertTrue(m, r.stdout)
        return m.group(1)

    def journal(self):
        jr = os.path.join(self.home, ".shared-memory", "journal",
                          re.sub(r"[^a-zA-Z0-9]", "-", self.clone) + ".jsonl")
        if not os.path.exists(jr):
            return []
        with open(jr, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]

    def sync(self):
        return [x for x in self.journal() if x["type"] == "SYNC"]

    def resume(self, lien):
        for _ in range(30):
            try:
                with urllib.request.urlopen(lien + "api/resume", timeout=5) as r:
                    return json.loads(r.read().decode("utf-8"))
            except OSError:
                time.sleep(0.3)
        self.fail("serveur injoignable")


class SynchroAuLancementTest(ViewShBase):
    def test_sans_remote_aucune_synchro_et_vue_non_rouge(self):
        self.vault_sans_remote()
        lien = self.lancer()
        self.assertEqual(self.sync(), [], "aucune entrée SYNC attendue sans amont")
        etat = self.resume(lien)["etat"]
        self.assertNotEqual(etat["niveau"], "probleme", etat)
        self.assertNotIn("dernière synchro en échec", etat["problemes"])

    def test_remote_a_jour_inscrit_ok(self):
        self.vault_avec_remote()
        self.lancer()
        sync = self.sync()
        self.assertEqual(len(sync), 1, sync)
        self.assertIs(sync[0].get("ok"), True)

    def test_brouillons_identiques_a_l_equipe_avance_rapide(self):
        """Faits promus puis fusionnés encore en brouillon ici : nettoyés, l'avance passe."""
        self.vault_avec_remote()
        texte = FAIT % ("b", "promu puis fusionne")
        self.collegue_pousse("outillage/b.md", texte)
        _ecrire(os.path.join(self.clone, "outillage", "b.md"), texte)   # brouillon identique
        lien = self.lancer()
        sync = self.sync()
        self.assertEqual(len(sync), 1, sync)
        self.assertIs(sync[0].get("ok"), True, sync)
        head = self.git("rev-parse", "HEAD", cwd=self.clone).stdout.strip()
        amont = self.git("rev-parse", "origin/main", cwd=self.clone).stdout.strip()
        self.assertEqual(head, amont)
        self.assertNotEqual(self.resume(lien)["etat"]["niveau"], "probleme")

    def test_avance_refusee_par_brouillon_different_pas_d_echec(self):
        self.vault_avec_remote()
        self.collegue_pousse("outillage/b.md", FAIT % ("b", "version equipe"))
        _ecrire(os.path.join(self.clone, "outillage", "b.md"), FAIT % ("b", "ma version"))
        lien = self.lancer()
        self.assertFalse([s for s in self.sync() if s.get("ok") is False], self.sync())
        with open(os.path.join(self.clone, "outillage", "b.md"), encoding="utf-8") as f:
            self.assertIn("ma version", f.read(), "le brouillon local ne doit pas être touché")
        self.assertNotEqual(self.resume(lien)["etat"]["niveau"], "probleme")

    def test_remote_injoignable_inscrit_ko_sans_bloquer(self):
        self.vault_avec_remote()
        self.git("remote", "set-url", "origin", os.path.join(self.tmp, "absent.git"),
                 cwd=self.clone)
        self.lancer()
        sync = self.sync()
        self.assertEqual(len(sync), 1, sync)
        self.assertIs(sync[0].get("ok"), False)
        self.assertLess(self.duree, 30)


class VersionServeurTest(ViewShBase):
    def _serveur_ancien(self):
        """Serveur serve-viewer.py lancé par le test, comme par une ancienne version du plugin."""
        p = subprocess.Popen([sys.executable, "-u", SERVE, "--projet", self.projet, ASSETS, "0"],
                             env=self.env(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             text=True)
        self.pids.append(p.pid)
        port = re.search(r":(\d+)", p.stdout.readline()).group(1)
        return p, port

    def test_etat_porte_la_version(self):
        self.vault_avec_remote()
        self.lancer()
        with open(self.etat_path()) as f:
            champs = f.read().strip().split(":")
        self.assertEqual(champs[2:], [_version_plugin()])

    def test_ancien_serveur_sans_version_remplace(self):
        self.vault_avec_remote()
        p, port = self._serveur_ancien()
        _ecrire(self.etat_path(), "%d:%s\n" % (p.pid, port))
        lien = self.lancer()
        p.wait(timeout=10)                                  # l'ancien serveur est arrêté
        self.assertNotIn(":%s/" % port, lien)
        with open(self.etat_path()) as f:
            self.assertTrue(f.read().strip().endswith(":" + _version_plugin()))

    def test_autre_version_remplacee(self):
        self.vault_avec_remote()
        p, port = self._serveur_ancien()
        _ecrire(self.etat_path(), "%d:%s:0.0.1\n" % (p.pid, port))
        self.lancer()
        p.wait(timeout=10)

    def test_ancien_serveur_reconnu_meme_avec_colonnes_etroites(self):
        # ps tronque la ligne de commande à COLUMNS : avec un chemin de Python long, le nom
        # serve-viewer.py disparaissait et l'ancien serveur n'était plus arrêté.
        self.vault_avec_remote()
        p, port = self._serveur_ancien()
        _ecrire(self.etat_path(), "%d:%s:0.0.1\n" % (p.pid, port))
        env = dict(self.env(), COLUMNS="20")
        r = subprocess.run([BASH, VIEW_SH], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        p.wait(timeout=10)

    def test_meme_version_reutilise(self):
        self.vault_avec_remote()
        p, port = self._serveur_ancien()
        _ecrire(self.etat_path(), "%d:%s:%s\n" % (p.pid, port, _version_plugin()))
        lien = self.lancer()
        self.assertIn(":%s/" % port, lien)
        self.assertIsNone(p.poll())

    def test_pid_etranger_jamais_arrete(self):
        """Le PID du fichier d'état n'est pas un serve-viewer.py : on ne le tue pas."""
        self.vault_avec_remote()
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.pids.append(p.pid)
        _ecrire(self.etat_path(), "%d:1:0.0.1\n" % p.pid)
        self.lancer()
        self.assertIsNone(p.poll(), "un processus étranger a été arrêté")
        self.assertNotEqual(self._pid_etat(), p.pid)


    def test_pid_etranger_meme_version_pas_reutilise(self):
        """Même version, mais le PID n'est plus un serveur de la vue (PID réattribué) : on ne
        renvoie pas un lien mort, on relance un serveur."""
        self.vault_avec_remote()
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.pids.append(p.pid)
        _ecrire(self.etat_path(), "%d:1:%s\n" % (p.pid, _version_plugin()))
        lien = self.lancer()
        self.assertNotIn(":1/", lien)
        self.assertIsNone(p.poll())
        self.assertNotEqual(self._pid_etat(), p.pid)

    def test_erreur_du_serveur_affichee(self):
        """Le serveur meurt au démarrage : sa propre erreur est montrée, pas seulement un
        message générique."""
        self.vault_avec_remote()
        autre = os.path.join(self.tmp, "non-branche")
        os.makedirs(autre)
        env = dict(self.env(), CLAUDE_PROJECT_DIR=autre)
        r = subprocess.run([BASH, VIEW_SH, self.clone], env=env, capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(r.returncode, 1)
        self.assertIn("aucun vault pour ce projet", r.stdout + r.stderr)   # message du serveur

if __name__ == "__main__":
    unittest.main()
