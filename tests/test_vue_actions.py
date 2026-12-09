"""vue_actions.py : actions directes de la vue (versions mises de côté, fait revu, lint)."""
import datetime
import importlib.util
import os
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "vue_actions.py")

FACT = "---\nname: %s\ndescription: une description assez longue pour le lint\nmetadata:\n  type: project\n  reviewed: %s\n---\ncorps %s\n"
FLAT = "---\nname: plat\ndescription: une description assez longue pour le lint\ntype: project\nreviewed: 2026-01-01\n---\ncorps\n"


def fact(name="x", reviewed="2026-01-01", corps=""):
    return FACT % (name, reviewed, corps)


class Base(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.home = os.path.realpath(self._t.name)
        self._old_home = os.environ.get("HOME")
        os.environ["HOME"] = self.home
        spec = importlib.util.spec_from_file_location("vue_actions", SCRIPT)
        self.a = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.a)
        self.bare = os.path.join(self.home, "origin.git")
        self.clone = os.path.join(self.home, "vault")
        self.env = dict(os.environ, GIT_AUTHOR_NAME="Alice", GIT_AUTHOR_EMAIL="a@x.fr",
                        GIT_COMMITTER_NAME="Alice", GIT_COMMITTER_EMAIL="a@x.fr")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.bare], check=True)
        subprocess.run(["git", "clone", "-q", self.bare, self.clone], check=True,
                       capture_output=True)
        self.git("checkout", "-q", "-B", "main")
        self.write(self.clone, "MEMORY.md", "# carte\n")
        self.write(self.clone, "dom/base.md", fact("base"))
        self.write(self.clone, "outillage/été 2026.md", fact("ete"))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")
        self.git("push", "-q", "-u", "origin", "main")

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._old_home
        self._t.cleanup()

    def git(self, *args):
        return subprocess.run(["git", "-C", self.clone, *args], check=True, capture_output=True,
                              text=True, env=self.env).stdout

    def write(self, repo, rel, text):
        p = os.path.join(repo, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)

    def read(self, *parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()

    def conflits(self, *parts):
        return os.path.join(self.home, ".shared-memory", "conflits", "vault", *parts)

    def cote(self, jour, rel, text):
        p = self.conflits(jour, rel)
        self.write(self.conflits(jour), rel, text)
        return p

    def supprime(self, jour, rel):
        os.makedirs(self.conflits(jour), exist_ok=True)
        with open(self.conflits(jour, "supprimes.txt"), "a", encoding="utf-8") as f:
            f.write(rel + "\n")

    def journal(self):
        jr = importlib.util.spec_from_file_location(
            "journal", os.path.join(HERE, "..", "scripts", "journal.py"))
        m = importlib.util.module_from_spec(jr)
        jr.loader.exec_module(m)
        return m.read(self.clone)

    def traites(self):
        out = []
        base = self.conflits("traites")
        for cur, _d, files in os.walk(base):
            out += [os.path.relpath(os.path.join(cur, f), base) for f in files]
        return out


class TestActions(Base):
    def test_keep_mine_restores_copy_as_draft(self):
        self.cote("2026-12-01_100000", "dom/base.md", fact("base", corps="mienne"))
        r = self.a.garder_mienne(self.clone, "dom/base.md")
        self.assertTrue(r["ok"])
        self.assertIn("mienne", self.read(self.clone, "dom/base.md"))
        self.assertFalse(os.path.exists(self.conflits("2026-12-01_100000", "dom/base.md")))
        self.assertEqual(len(self.traites()), 1)
        self.assertIn("dom/base.md", self.git("status", "--porcelain"))

    def test_keep_mine_refuses_to_overwrite_newer_draft(self):
        self.cote("2026-12-01_100000", "dom/base.md", fact("base", corps="mienne"))
        self.write(self.clone, "dom/base.md", fact("base", corps="plus recent"))
        with self.assertRaises(self.a.ActionError) as cm:
            self.a.garder_mienne(self.clone, "dom/base.md")
        self.assertEqual(cm.exception.status, 409)
        self.assertIn("plus recent", self.read(self.clone, "dom/base.md"))
        self.assertTrue(os.path.exists(self.conflits("2026-12-01_100000", "dom/base.md")))
        self.assertEqual(self.journal(), [])
        self.a.garder_mienne(self.clone, "dom/base.md", ecraser=True)
        self.assertIn("mienne", self.read(self.clone, "dom/base.md"))

    def bloquer_journal(self):
        d = os.path.join(self.home, ".shared-memory")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "journal"), "w") as f:   # un fichier à la place du dossier
            f.write("occupé")

    def test_actions_succeed_when_journal_unwritable(self):
        self.bloquer_journal()
        self.cote("2026-12-01_100000", "dom/base.md", fact("base", corps="mienne"))
        self.assertTrue(self.a.garder_mienne(self.clone, "dom/base.md")["ok"])
        self.assertIn("mienne", self.read(self.clone, "dom/base.md"))
        self.cote("2026-12-02_100000", "dom/base.md", fact("base", corps="v2"))
        self.assertTrue(self.a.garder_equipe(self.clone, "dom/base.md")["ok"])
        self.assertTrue(self.a.marquer_revu(self.clone, "dom/base.md")["ok"])
        self.supprime("2026-12-03_100000", "dom/base.md")
        self.assertTrue(self.a.garder_suppression(self.clone, "dom/base.md", ecraser=True)["ok"])
        self.assertIn("corriges", self.a.corriger_lint(self.clone))

    def test_keep_mine_without_copy_is_404(self):
        with self.assertRaises(self.a.ActionError) as cm:
            self.a.garder_mienne(self.clone, "dom/base.md")
        self.assertEqual(cm.exception.status, 404)

    def test_keep_team_moves_copies_to_traites(self):
        self.cote("2026-12-01_100000", "dom/base.md", fact("base", corps="v1"))
        self.cote("2026-12-02_100000", "dom/base.md", fact("base", corps="v2"))
        before = self.read(self.clone, "dom/base.md")
        r = self.a.garder_equipe(self.clone, "dom/base.md")
        self.assertTrue(r["ok"])
        self.assertEqual(self.read(self.clone, "dom/base.md"), before)
        self.assertEqual(len(self.traites()), 2)
        contenus = sorted(self.read(self.conflits("traites"), t) for t in self.traites())
        self.assertIn("v1", contenus[0])
        self.assertIn("v2", contenus[1])
        self.assertFalse(os.path.exists(self.conflits("2026-12-01_100000", "dom/base.md")))
        self.assertEqual(self.a.vue_etat.mises_de_cote(self.clone), [])

    def test_keep_team_without_entry_is_404(self):
        with self.assertRaises(self.a.ActionError) as cm:
            self.a.garder_equipe(self.clone, "dom/base.md")
        self.assertEqual(cm.exception.status, 404)

    def test_keep_deletion(self):
        self.supprime("2026-12-01_100000", "dom/base.md")
        self.supprime("2026-12-01_100000", "dom/autre.md")
        r = self.a.garder_suppression(self.clone, "dom/base.md")
        self.assertTrue(r["ok"])
        self.assertFalse(os.path.exists(os.path.join(self.clone, "dom/base.md")))
        self.assertIn(" D dom/base.md", self.git("status", "--porcelain"))
        self.assertEqual(self.read(self.conflits("2026-12-01_100000", "supprimes.txt")).split(),
                         ["dom/autre.md"])
        with self.assertRaises(self.a.ActionError) as cm:
            self.a.garder_suppression(self.clone, "dom/zzz.md")
        self.assertEqual(cm.exception.status, 404)

    def test_mark_reviewed_stamps_today(self):
        self.a.marquer_revu(self.clone, "dom/base.md")
        self.assertIn("reviewed: %s" % datetime.date.today().isoformat(),
                      self.read(self.clone, "dom/base.md"))
        self.a.marquer_revu(self.clone, "dom/base.md", today=datetime.date(2026, 3, 4))
        self.assertIn("reviewed: 2026-03-04", self.read(self.clone, "dom/base.md"))
        with self.assertRaises(self.a.ActionError) as cm:
            self.a.marquer_revu(self.clone, "dom/absent.md")
        self.assertEqual(cm.exception.status, 404)

    def test_mark_reviewed_keeps_non_utf8_bytes(self):
        p = os.path.join(self.clone, "dom", "latin.md")
        with open(p, "wb") as fh:
            fh.write("---\nname: latin\ndescription: d\nmetadata:\n  type: project\n---\nété\n"
                     .encode("latin-1"))
        self.a.marquer_revu(self.clone, "dom/latin.md", today=datetime.date(2026, 3, 4))
        with open(p, "rb") as fh:
            out = fh.read()
        self.assertIn(b"reviewed: 2026-03-04", out)
        self.assertIn("été".encode("latin-1"), out)

    def test_ranger_copies_validates_path(self):
        with self.assertRaises(self.a.ActionError):
            self.a.ranger_copies(self.clone, "../../etc/x.md")

    def test_emptied_deletion_list_is_archived(self):
        self.supprime("2026-12-01_100000", "dom/base.md")
        self.a.garder_equipe(self.clone, "dom/base.md")
        self.assertFalse(os.path.exists(self.conflits("2026-12-01_100000", "supprimes.txt")))
        traces = [os.path.join(r, f) for r, _d, fs in os.walk(self.conflits("traites"))
                  for f in fs if f == "supprimes.txt"]
        self.assertEqual(len(traces), 1)

    def test_lint_fix_counts(self):
        self.write(self.clone, "dom/plat.md", FLAT)
        r = self.a.corriger_lint(self.clone)
        self.assertEqual(r, {"corriges": 1})
        self.assertIn("metadata:", self.read(self.clone, "dom/plat.md"))
        self.assertEqual(self.a.corriger_lint(self.clone), {"corriges": 0})

    def test_actions_reject_outside_paths(self):
        self.write(self.home, "x.md", "x")
        os.symlink(self.home, os.path.join(self.clone, "lien"))
        for rel in ("../x.md", "/etc/passwd", "a.txt", "", None, ".git/config.md",
                    "dom/../../x.md", "lien/x.md"):
            for fn in (lambda r: self.a.garder_mienne(self.clone, r),
                       lambda r: self.a.garder_equipe(self.clone, r),
                       lambda r: self.a.garder_suppression(self.clone, r),
                       lambda r: self.a.marquer_revu(self.clone, r)):
                with self.assertRaises(self.a.ActionError) as cm:
                    fn(rel)
                self.assertEqual(cm.exception.status, 404, rel)
        self.assertEqual(self.journal(), [])

    def test_keep_mine_with_accented_path(self):
        rel = "outillage/été 2026.md"
        self.cote("2026-12-01_100000", rel, fact("ete", corps="mienne"))
        self.a.garder_mienne(self.clone, rel)
        self.assertIn("mienne", self.read(self.clone, rel))
        self.assertEqual(len(self.traites()), 1)

    def test_traites_collision_keeps_both(self):
        self.cote("2026-12-01_100000", "dom/base.md", fact("base", corps="v1"))
        self.cote("2026-12-02_100000", "dom/base.md", fact("base", corps="v2"))
        self.assertEqual(self.a.ranger_copies(self.clone, "dom/base.md"), 2)
        self.assertEqual(len(self.traites()), 2)

    def test_every_action_writes_journal(self):
        self.cote("2026-12-01_100000", "dom/base.md", fact("base", corps="mienne"))
        self.a.garder_mienne(self.clone, "dom/base.md")
        self.cote("2026-12-02_100000", "outillage/été 2026.md", fact("ete", corps="z"))
        self.a.garder_equipe(self.clone, "outillage/été 2026.md")
        self.supprime("2026-12-03_100000", "dom/base.md")
        self.a.garder_suppression(self.clone, "dom/base.md", ecraser=True)
        self.a.marquer_revu(self.clone, "outillage/été 2026.md")
        self.write(self.clone, "dom/plat.md", FLAT)
        self.a.corriger_lint(self.clone)
        entrees = list(reversed(self.journal()))   # journal.read : le plus récent d'abord
        types = [e["type"] for e in entrees]
        self.assertEqual(types, ["COTE", "COTE", "COTE", "REVU", "LINT"])
        msgs = [e["message"] for e in entrees]
        self.assertEqual(msgs[0], "garder la mienne : dom/base.md")
        self.assertIn("outillage/été 2026.md", msgs[1])


class TestConflitsReference(Base):
    """garder_suppression et garder_mienne : 409 si le fait a changé depuis la référence."""

    def test_keep_deletion_refuses_modified_draft(self):
        self.supprime("2026-12-01_100000", "dom/base.md")
        self.write(self.clone, "dom/base.md", fact("base", corps="modifie ici"))
        with self.assertRaises(self.a.ActionError) as cm:
            self.a.garder_suppression(self.clone, "dom/base.md")
        self.assertEqual(cm.exception.status, 409)
        self.assertIn("modifie ici", self.read(self.clone, "dom/base.md"))
        self.assertEqual(self.journal(), [])
        self.assertTrue(self.a.vue_etat.mises_de_cote(self.clone))
        self.assertTrue(self.a.garder_suppression(self.clone, "dom/base.md", ecraser=True)["ok"])
        self.assertFalse(os.path.exists(os.path.join(self.clone, "dom/base.md")))

    def test_keep_deletion_of_unchanged_fact_is_direct(self):
        self.supprime("2026-12-01_100000", "dom/base.md")
        self.assertTrue(self.a.garder_suppression(self.clone, "dom/base.md")["ok"])

    def test_local_commit_absent_from_origin_main_compares_with_head(self):
        """Fait committé ici, pas encore dans origin/main : référence = HEAD local."""
        self.write(self.clone, "dom/neuf.md", fact("neuf", corps="local"))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "local")
        self.cote("2026-12-01_100000", "dom/neuf.md", fact("neuf", corps="mienne"))
        self.assertTrue(self.a.garder_mienne(self.clone, "dom/neuf.md")["ok"])
        self.supprime("2026-12-02_100000", "dom/neuf.md")
        self.write(self.clone, "dom/neuf.md", fact("neuf", corps="local"))
        self.assertTrue(self.a.garder_suppression(self.clone, "dom/neuf.md")["ok"])

    def test_local_commit_modified_since_head_is_409(self):
        self.write(self.clone, "dom/neuf.md", fact("neuf", corps="local"))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "local")
        self.write(self.clone, "dom/neuf.md", fact("neuf", corps="retouche"))
        self.supprime("2026-12-02_100000", "dom/neuf.md")
        with self.assertRaises(self.a.ActionError) as cm:
            self.a.garder_suppression(self.clone, "dom/neuf.md")
        self.assertEqual(cm.exception.status, 409)

    def test_no_reference_at_all_is_no_conflict(self):
        """Fait jamais committé (ni origin/main ni HEAD) : pas de conflit."""
        self.write(self.clone, "dom/brouillon.md", fact("brouillon", corps="neuf"))
        self.cote("2026-12-01_100000", "dom/brouillon.md", fact("brouillon", corps="mienne"))
        self.assertTrue(self.a.garder_mienne(self.clone, "dom/brouillon.md")["ok"])
        self.supprime("2026-12-02_100000", "dom/brouillon.md")
        self.assertTrue(self.a.garder_suppression(self.clone, "dom/brouillon.md")["ok"])


class TestVaultSansCommit(unittest.TestCase):
    def test_empty_repo_is_no_conflict(self):
        with tempfile.TemporaryDirectory() as t:
            t = os.path.realpath(t)
            old = os.environ.get("HOME")
            os.environ["HOME"] = t
            try:
                spec = importlib.util.spec_from_file_location("vue_actions", SCRIPT)
                a = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(a)
                clone = os.path.join(t, "vault")
                subprocess.run(["git", "init", "-q", clone], check=True)
                os.makedirs(os.path.join(clone, "dom"))
                with open(os.path.join(clone, "dom", "x.md"), "w", encoding="utf-8") as f:
                    f.write(fact("x", corps="ici"))
                cote = os.path.join(t, ".shared-memory", "conflits", "vault", "2026-12-01_100000")
                os.makedirs(cote)
                with open(os.path.join(cote, "supprimes.txt"), "w", encoding="utf-8") as f:
                    f.write("dom/x.md\n")
                self.assertTrue(a.garder_suppression(clone, "dom/x.md")["ok"])
            finally:
                if old is None:
                    os.environ.pop("HOME", None)
                else:
                    os.environ["HOME"] = old


if __name__ == "__main__":
    unittest.main()
