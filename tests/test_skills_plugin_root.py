"""Claude Code ne remplace, dans le texte d'un skill, que la forme exacte ${CLAUDE_PLUGIN_ROOT}.
Une variante (${CLAUDE_PLUGIN_ROOT%/}, ${CLAUDE_PLUGIN_ROOT:-…}) arrive littéralement dans les
commandes, où la variable n'existe pas (constaté sur Claude Code 2.1.339)."""
import glob
import os
import re
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
VARIANT_RE = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT[^}]")


class SkillsPluginRootTest(unittest.TestCase):
    def test_only_exact_form_in_skills_and_docs(self):
        files = glob.glob(os.path.join(ROOT, "skills", "**", "*.md"), recursive=True)
        files += glob.glob(os.path.join(ROOT, "docs", "*.md"))
        bad = [os.path.relpath(p, ROOT) for p in files
               if VARIANT_RE.search(open(p, encoding="utf-8").read())]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
