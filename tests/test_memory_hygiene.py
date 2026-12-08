"""Hygiène face à l'écriture native de Claude Code (constatée sur 2.1.339 : une ligne par fait
ajoutée dans MEMORY.md, champs de session dans le frontmatter)."""
import importlib.util
import os
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(__file__)
SPEC = importlib.util.spec_from_file_location(
    "memory_hygiene", os.path.join(HERE, "..", "scripts", "memory-hygiene.py"))
mh = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mh)

CARTE = ("# Mémoire d'équipe\n\n## Domaines\n"
         "- mailing (3 faits) → index/mailing.md\n"
         "- [Guide](reference/guide.md) — pointeur curé, committé\n\n"
         "## Patterns & Conventions\n- toujours relire le fait\n")


def git(cwd, *args):
    subprocess.run(["git", "-C", cwd, *args], capture_output=True, check=True)


class StripPointersTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.c = self._t.name
        git(self.c, "init", "-q")
        git(self.c, "config", "user.email", "t@t")
        git(self.c, "config", "user.name", "t")
        self.path = os.path.join(self.c, "MEMORY.md")
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(CARTE)
        git(self.c, "add", "-A")
        git(self.c, "commit", "-qm", "carte")

    def tearDown(self):
        self._t.cleanup()

    def _set(self, text):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(text)

    def _get(self):
        with open(self.path, encoding="utf-8") as f:
            return f.read()

    def test_native_pointer_lines_removed_file_back_to_head(self):
        # Exactement ce qu'a écrit Claude Code dans le bac à sable.
        self._set(CARTE + "- [Réponses courtes](user_reponses_courtes.md) — préférence perso\n"
                  "- [Tests](outillage/test-runner.md) — make test\n")
        self.assertEqual(mh.strip_pointers(self.c), 2)
        self.assertEqual(self._get(), CARTE)
        st = subprocess.run(["git", "-C", self.c, "status", "--porcelain"], capture_output=True, text=True)
        self.assertEqual(st.stdout, "")                  # plus rien ne bloque la synchro

    def test_pointer_inserted_mid_file_removed(self):
        self._set(CARTE.replace("## Patterns", "- [X](x.md) — inséré au milieu\n## Patterns"))
        self.assertEqual(mh.strip_pointers(self.c), 1)
        self.assertEqual(self._get(), CARTE)

    def test_committed_pointer_kept(self):
        self._set(CARTE + "- [Nouveau](n.md) — ajout natif\n")
        mh.strip_pointers(self.c)
        self.assertIn("[Guide](reference/guide.md)", self._get())

    def test_other_human_edits_kept(self):
        edited = CARTE + "- relire avant d'affirmer (ajout humain)\n- [Nouveau](n.md) — ajout natif\n"
        self._set(edited)
        self.assertEqual(mh.strip_pointers(self.c), 1)
        self.assertIn("relire avant d'affirmer (ajout humain)", self._get())
        self.assertNotIn("[Nouveau](n.md)", self._get())

    def test_generated_domain_line_removed_curated_kept(self):
        self._set(CARTE.replace("## Patterns", "- conventions → index/conventions.md\n"
                                "- **ventes** — factures clients → index/ventes.md\n## Patterns"))
        self.assertEqual(mh.strip_pointers(self.c), 1)
        out = self._get()
        self.assertNotIn("- conventions → index/conventions.md", out)
        self.assertIn("**ventes** — factures clients", out)       # ligne curée : jamais retirée

    def test_index_links_kept(self):
        self._set(CARTE + "- [Mailing](index/mailing.md) — sous-index\n")
        self.assertEqual(mh.strip_pointers(self.c), 0)
        self.assertIn("index/mailing.md) — sous-index", self._get())

    def test_unchanged_file_untouched(self):
        self.assertEqual(mh.strip_pointers(self.c), 0)
        self.assertEqual(self._get(), CARTE)

    def test_no_head_never_guesses(self):
        with tempfile.TemporaryDirectory() as d:
            git(d, "init", "-q")
            p = os.path.join(d, "MEMORY.md")
            with open(p, "w", encoding="utf-8") as f:
                f.write("- [X](x.md) — d\n")
            self.assertEqual(mh.strip_pointers(d), 0)
            with open(p, encoding="utf-8") as f:
                self.assertEqual(f.read(), "- [X](x.md) — d\n")


NATIVE = ("---\nname: reponses-courtes\ndescription: \"L'utilisateur préfère des réponses courtes\"\n"
          "metadata:\n  node_type: memory\n  type: user\n  local: true\n  reviewed: 2026-12-08\n"
          "  originSessionId: aee50563-0ecf-4c59-9be9-2e55f6a7b915\n"
          "  modified: 2026-12-08T09:34:39.842Z\n---\n\nCorps.\nmodified: dans le corps, gardé\n")


class CleanFrontmatterTest(unittest.TestCase):
    def test_session_fields_removed_rest_kept(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "f.md")
            with open(p, "w", encoding="utf-8") as f:
                f.write(NATIVE)
            self.assertTrue(mh.clean_frontmatter(p))
            with open(p, encoding="utf-8") as f:
                out = f.read()
            for gone in ("originSessionId", "node_type", "2026-12-08T09:34"):
                self.assertNotIn(gone, out)
            for kept in ("name: reponses-courtes", "type: user", "local: true", "reviewed: 2026-12-08",
                         "modified: dans le corps, gardé"):
                self.assertIn(kept, out)
            self.assertFalse(mh.clean_frontmatter(p))   # idempotent

    def test_no_frontmatter_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "f.md")
            with open(p, "w", encoding="utf-8") as f:
                f.write("modified: x\n")
            self.assertFalse(mh.clean_frontmatter(p))


if __name__ == "__main__":
    unittest.main()
