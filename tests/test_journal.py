import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(__file__)
SCRIPT = os.path.join(HERE, "..", "scripts", "journal.py")
SPEC = importlib.util.spec_from_file_location("journal", SCRIPT)
journal = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(journal)


class JournalTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.home = os.path.join(self._t.name, "home")
        os.makedirs(self.home)
        self.clone = os.path.join(self._t.name, "clone")
        os.makedirs(self.clone)
        self._old = os.environ.get("HOME")
        os.environ["HOME"] = self.home

    def tearDown(self):
        os.environ["HOME"] = self._old
        self._t.cleanup()

    def test_append_then_read_newest_first(self):
        journal.append(self.clone, "SYNC", "1 fait reçu")
        journal.append(self.clone, "BROU", "1 brouillon laissé")
        r = journal.read(self.clone)
        self.assertEqual([e["type"] for e in r], ["BROU", "SYNC"])
        self.assertTrue(journal.journal_path(self.clone).startswith(
            os.path.join(self.home, ".shared-memory", "journal")))

    def test_entry_has_iso_date_and_optional_ok(self):
        journal.append(self.clone, "SYNC", "échec", ok=False)
        journal.append(self.clone, "SYNC", "bon", ok=True)
        journal.append(self.clone, "BROU", "x")
        r = journal.read(self.clone)
        self.assertEqual([e.get("ok") for e in r], [None, True, False])
        self.assertNotIn("ok", r[0])
        self.assertRegex(r[0]["date"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")

    def test_trim_keeps_last_lines(self):
        for i in range(510):
            journal.append(self.clone, "SYNC", str(i))
        journal.trim(self.clone, keep=500)
        r = journal.read(self.clone, limit=1000)
        self.assertEqual((len(r), r[0]["message"], r[-1]["message"]), (500, "509", "10"))

    def test_trim_drops_broken_lines_first(self):
        for i in range(500):
            journal.append(self.clone, "SYNC", str(i))
        with open(journal.journal_path(self.clone), "a") as f:
            f.write("pas du json\n" * 50)              # à la fin : dans les 500 dernières lignes
        journal.trim(self.clone, keep=500)
        self.assertEqual(len(journal.read(self.clone, limit=1000)), 500)
        with open(journal.journal_path(self.clone)) as f:
            self.assertNotIn("pas du json", f.read())

    def test_broken_lines_ignored(self):
        os.makedirs(os.path.dirname(journal.journal_path(self.clone)), exist_ok=True)
        with open(journal.journal_path(self.clone), "a") as f:
            f.write("pas du json\n")
        journal.append(self.clone, "SYNC", "ok")
        self.assertEqual(len(journal.read(self.clone)), 1)

    def test_read_missing_is_empty(self):
        self.assertEqual(journal.read(self.clone), [])

    def test_cli_add_and_trim(self):
        env = dict(os.environ, HOME=self.home)
        r = subprocess.run([sys.executable, SCRIPT, "ajouter", self.clone, "COTE", "1 fait", "--ok"],
                           env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = subprocess.run([sys.executable, SCRIPT, "raccourcir", self.clone], env=env)
        self.assertEqual(r.returncode, 0)
        e = journal.read(self.clone)
        self.assertEqual((e[0]["type"], e[0]["message"], e[0]["ok"]), ("COTE", "1 fait", True))


if __name__ == "__main__":
    unittest.main()
