"""Ni emoji ni tiret cadratin dans ce que le plugin affiche ou documente, repère [shared-memory] à la place."""
import glob
import os
import re
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
INTERDIT = re.compile("[—☀-➿⏰-⏿\U0001F300-\U0001FAFF]")
# Fixtures qui reproduisent l'écriture native de Claude Code (« - [Titre](f.md) — desc »).
EXEMPTS = {"tests/test_memory_hygiene.py", "tests/test_hooks.py", "scripts/memory-hygiene.py",
           "tests/test_no_emoji.py"}
# Glyphes d'interface du viewer, ni emoji ni tiret.
GLYPHES = {"❯", "✎"}


def _fichiers():
    motifs = ["scripts/*", "skills/**/*.md", "assets/**/*", "tests/*.py", "docs/*.md", "*.md", "install.sh"]
    for m in motifs:
        for p in glob.glob(os.path.join(ROOT, m), recursive=True):
            rel = os.path.relpath(p, ROOT)
            if os.path.isfile(p) and rel not in EXEMPTS:
                yield rel, p


class NoEmojiTest(unittest.TestCase):
    def test_aucun_emoji_ni_tiret_cadratin(self):
        trouves = []
        for rel, p in _fichiers():
            with open(p, encoding="utf-8", errors="ignore") as f:
                for n, line in enumerate(f, 1):
                    if any(c not in GLYPHES for c in INTERDIT.findall(line)):
                        trouves.append("%s:%d" % (rel, n))
        self.assertEqual(trouves, [])

    def test_chaque_skill_annonce_son_lancement(self):
        for p in glob.glob(os.path.join(ROOT, "skills", "*", "SKILL.md")):
            nom = os.path.basename(os.path.dirname(p))
            with open(p, encoding="utf-8") as f:
                s = f.read()
            self.assertIn("`[shared-memory]` /%s : démarrage." % nom, s)
            self.assertIn("`[shared-memory]` /%s : terminé." % nom, s)


if __name__ == "__main__":
    unittest.main()
