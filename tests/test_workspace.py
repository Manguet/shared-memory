"""Racine du projet et inventaire des dépôts (sm_workspace.py)."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "sm_workspace.py")


def load():
    spec = importlib.util.spec_from_file_location("sm_workspace", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_repo(path, remote=None):
    os.makedirs(path, exist_ok=True)
    subprocess.run(["git", "init", "-q", path], check=True)
    if remote:
        subprocess.run(["git", "-C", path, "remote", "add", "origin", remote], check=True)
    return path


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.home = os.path.realpath(self._t.name)
        self._old_home = os.environ.get("HOME")
        os.environ["HOME"] = self.home
        self.w = load()
        # Forme de mc3-local : un dépôt englobant, des dépôts profonds, un clone tiers.
        self.ws = make_repo(os.path.join(self.home, "projets", "ws"), "git@h.ex:deployment/ws.git")
        self.ng = make_repo(os.path.join(self.ws, "ng"), "git@h.ex:dev/ng.git")
        self.imports = make_repo(os.path.join(self.ng, "apis", "compta", "imports", "v1"),
                                 "git@h.ex:dev/compta/api/imports.git")
        self.dsn = make_repo(os.path.join(self.ng, "paie", "dsn"), "git@h.ex:dev/paie/dsn.git")
        self.tiers = make_repo(os.path.join(self.ng, "apis", "compta", "imports", "tiers"),
                               "https://github.com/Friends/x.git")

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._old_home
        self._t.cleanup()

    def test_remote_info_forms(self):
        cas = [
            ("git@gitlab.ex.fr:dev/compta/api/imports.git", ("gitlab.ex.fr", "dev/compta/api")),
            ("ssh://git@gitlab.ex.fr/dev/x.git", ("gitlab.ex.fr", "dev")),
            ("https://bob:glpat-SECRET@gitlab.ex.fr/dev/a/b.git", ("gitlab.ex.fr", "dev/a")),
            ("file:///tmp/v.git", ("", "tmp")),
        ]
        for i, (url, attendu) in enumerate(cas):
            repo = make_repo(os.path.join(self.home, "r%d" % i), url)
            self.assertEqual(self.w.remote_info(repo), attendu, url)
        self.assertNotIn("SECRET", repr(self.w.remote_info(os.path.join(self.home, "r2"))))
        self.assertIsNone(self.w.remote_info(make_repo(os.path.join(self.home, "sans"))))

    def test_enclosing_root_mc3_shape(self):
        self.assertEqual(self.w.enclosing_root(self.imports), self.ws)
        src = os.path.join(self.imports, "src")
        os.makedirs(src)
        self.assertEqual(self.w.enclosing_root(src), self.ws)
        self.assertEqual(self.w.enclosing_root(self.dsn), self.ws)
        self.assertEqual(self.w.enclosing_root(self.ws), self.ws)
        self.assertEqual(self.w.enclosing_root(self.tiers), self.tiers)   # autre hôte : pas englobé
        self.assertFalse(hasattr(self.w, "has_enclosing"))

    def test_no_enclosing_returns_repo(self):
        a = make_repo(os.path.join(self.home, "autres", "a"), "git@h1.ex:g/a.git")
        make_repo(os.path.join(self.home, "autres", "b"), "https://github.com/x/b.git")
        self.assertEqual(self.w.enclosing_root(a), a)

    def test_never_above_home(self):
        # HOME est lui-même un dépôt sur le même hôte : il ne doit jamais être retenu.
        make_repo(self.home, "git@h.ex:perso/home.git")
        self.assertEqual(self.w.enclosing_root(self.dsn), self.ws)

    def test_iter_repos_skips_vendor_and_symlink_loop(self):
        make_repo(os.path.join(self.ws, "vendor", "pkg"), "git@h.ex:dev/pkg.git")
        make_repo(os.path.join(self.ws, "node_modules", "x"), "git@h.ex:dev/x.git")
        os.symlink(self.ws, os.path.join(self.ng, "boucle"))
        self.assertEqual(sorted(self.w.iter_repos(self.ws)),
                         sorted([self.ws, self.ng, self.imports, self.dsn, self.tiers]))

    def test_iter_repos_skips_worktrees_keeps_repos_named_var(self):
        subprocess.run(["git", "-C", self.dsn, "commit", "-q", "--allow-empty", "-m", "x"],
                       check=True, env=dict(os.environ, GIT_AUTHOR_NAME="a", GIT_AUTHOR_EMAIL="a@a",
                                            GIT_COMMITTER_NAME="a", GIT_COMMITTER_EMAIL="a@a"))
        wt = os.path.join(self.ng, ".worktrees", "essai")
        subprocess.run(["git", "-C", self.dsn, "worktree", "add", "-q", "--detach", wt], check=True)
        var = make_repo(os.path.join(self.ng, "apis", "var"), "git@h.ex:dev/var.git")
        repos = self.w.iter_repos(self.ws)
        self.assertNotIn(wt, repos)
        self.assertIn(var, repos)
        self.assertNotIn(os.path.join(self.ws, "var", "x"),            # dossier var/ ordinaire : sauté
                         self.w.iter_repos(self.ws))

    def test_candidate_roots_walks_each_folder_once(self):
        autres = os.path.join(self.home, "niveau", "autres")
        a = make_repo(os.path.join(autres, "a"), "git@h1.ex:g/a.git")
        vus = []
        vrai = self.w.os.walk

        def espion(top, *args, **kw):
            for item in vrai(top, *args, **kw):
                vus.append(item[0])
                yield item
        self.w.os.walk = espion
        try:
            c = self.w.candidate_roots(a)
        finally:
            self.w.os.walk = vrai
        self.assertEqual(c[0], {"racine": autres, "depots": 1})
        self.assertEqual(c[1], {"racine": os.path.dirname(autres), "depots": 1})
        self.assertEqual(len(set(vus)), len(vus))          # chaque dossier parcouru une seule fois

    def test_candidate_roots_counts(self):
        autres = os.path.join(self.home, "autres")
        a = make_repo(os.path.join(autres, "a"), "git@h1.ex:g/a.git")
        make_repo(os.path.join(autres, "b"), "https://github.com/x/b.git")
        c = self.w.candidate_roots(a)
        self.assertEqual(c[0], {"racine": autres, "depots": 2})
        self.assertNotIn(self.home, [x["racine"] for x in c])            # jamais HOME lui-même

    def test_paths_with_spaces_and_accents(self):
        ws = make_repo(os.path.join(self.home, "Mon été", "ws"), "git@h.ex:deployment/ws.git")
        api = make_repo(os.path.join(ws, "mon api"), "git@h.ex:dev/api.git")
        self.assertEqual(self.w.enclosing_root(api), ws)

    def test_cli(self):
        env = dict(os.environ, HOME=self.home)
        r = subprocess.run([sys.executable, SCRIPT, "racine", self.dsn], capture_output=True,
                           text=True, env=env)
        self.assertEqual(r.stdout.strip(), self.ws)
        r = subprocess.run([sys.executable, SCRIPT, "candidats", self.dsn], capture_output=True,
                           text=True, env=env)
        self.assertIsInstance(json.loads(r.stdout), list)


if __name__ == "__main__":
    unittest.main()
