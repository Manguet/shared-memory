"""Diagnostic du branchement (doctor-link.sh) : lecture seule, un remède par problème."""
import json
import os
import subprocess
import tempfile
import unittest
try:
    from tests._outils import BASH
except ImportError:                      # découverte lancée depuis tests/
    from _outils import BASH

HERE = os.path.dirname(__file__)
SCRIPT = os.path.join(HERE, "..", "scripts", "doctor-link.sh")


def git(cwd, *args):
    subprocess.run(["git", "-C", cwd, *args], capture_output=True, check=True)


class DoctorLinkTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.d = os.path.realpath(self._t.name)
        self.home = os.path.join(self.d, "home")
        self.proj = os.path.join(self.d, "proj")
        os.makedirs(self.proj)
        self.clone = os.path.join(self.d, "clone")
        os.makedirs(self.clone)
        git(self.clone, "init", "-q")
        self.reg = os.path.join(self.d, "registry.json")
        slug = self.proj.replace("/", "-").replace(".", "-").replace("_", "-")
        self.memdir = os.path.join(self.home, ".claude", "projects", slug, "memory")

    def tearDown(self):
        self._t.cleanup()

    def _register(self):
        with open(self.reg, "w") as f:
            json.dump({"projets": [{"slug": os.path.basename(os.path.dirname(self.memdir)),
                                    "project_dir": self.proj, "clone": self.clone}]}, f)

    def run_doctor(self):
        env = dict(os.environ, HOME=self.home, SM_REGISTRY=self.reg)
        env.pop("CLAUDE_PROJECT_DIR", None)
        r = subprocess.run([BASH, SCRIPT, self.proj], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0)
        return r.stdout

    def test_not_linked_suggests_setup(self):
        out = self.run_doctor()
        self.assertIn("KO  projet non branché", out)
        self.assertIn("Remède : /memory-setup", out)
        self.assertIn("Bilan : 1 problème(s)", out)

    def test_declared_vault_not_cloned(self):
        with open(os.path.join(self.proj, ".shared-memory.json"), "w") as f:
            json.dump({"vault": "git@exemple:equipe/vault.git"}, f)
        out = self.run_doctor()
        self.assertIn("vault déclaré mais pas cloné", out)

    def test_linked_and_local_is_correct(self):
        self._register()
        os.makedirs(os.path.dirname(self.memdir))
        os.symlink(self.clone, self.memdir)
        out = self.run_doctor()
        self.assertIn("OK  lien mémoire vers le clone", out)
        self.assertIn("vault sans dépôt distant", out)
        self.assertIn("Bilan : branchement correct", out)

    def test_link_elsewhere_suggests_unsetup_setup(self):
        self._register()
        ailleurs = os.path.join(self.d, "ailleurs")
        os.makedirs(ailleurs)
        os.makedirs(os.path.dirname(self.memdir))
        os.symlink(ailleurs, self.memdir)
        out = self.run_doctor()
        self.assertIn("lien mémoire vers un autre dossier", out)
        self.assertIn("/memory-unsetup puis /memory-setup", out)

    def test_existing_local_memory_is_not_touched(self):
        self._register()
        os.makedirs(self.memdir)
        with open(os.path.join(self.memdir, "x.md"), "w") as f:
            f.write("perso\n")
        out = self.run_doctor()
        self.assertIn("mémoire locale existante", out)
        self.assertTrue(os.path.isfile(os.path.join(self.memdir, "x.md")))   # lecture seule

    def test_unreachable_remote_reported(self):
        self._register()
        os.makedirs(os.path.dirname(self.memdir))
        os.symlink(self.clone, self.memdir)
        git(self.clone, "remote", "add", "origin", "file://" + os.path.join(self.d, "absent.git"))
        out = self.run_doctor()
        self.assertIn("KO  dépôt distant injoignable", out)



class DoctorInvalidDeclTest(DoctorLinkTest):
    def test_invalid_declaration_reported(self):
        with open(os.path.join(self.proj, ".shared-memory.json"), "w") as f:
            f.write("{pas du json")
        out = self.run_doctor()
        self.assertIn("KO  .shared-memory.json illisible ou incomplet", out)
        self.assertIn("/memory-plan", out)


if __name__ == "__main__":
    unittest.main()
