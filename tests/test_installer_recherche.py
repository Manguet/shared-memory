"""Script d'installation de la recherche sémantique (fastembed + modèle du plugin)."""
import importlib.util
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(__file__)
SCRIPT = os.path.join(HERE, "..", "scripts", "installer-recherche.py")
SPEC = importlib.util.spec_from_file_location("installer_recherche", SCRIPT)
I = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(I)


class CommandePipTest(unittest.TestCase):
    def test_plain_python_installs_normally(self):
        cmd = I.commande_pip(gere_par_systeme=False, dans_venv=False, python="/usr/bin/py")
        self.assertEqual(cmd, ["/usr/bin/py", "-m", "pip", "install", "fastembed"])

    def test_system_managed_python_installs_in_user_site(self):
        cmd = I.commande_pip(gere_par_systeme=True, dans_venv=False, python="/usr/bin/py")
        self.assertEqual(cmd, ["/usr/bin/py", "-m", "pip", "install", "--user",
                               "--break-system-packages", "fastembed"])

    def test_virtualenv_installs_in_the_venv(self):
        cmd = I.commande_pip(gere_par_systeme=True, dans_venv=True, python="/v/bin/python")
        self.assertEqual(cmd, ["/v/bin/python", "-m", "pip", "install", "fastembed"])


class CliTest(unittest.TestCase):
    def test_dry_run_prints_plan_and_installs_nothing(self):
        r = subprocess.run([sys.executable, SCRIPT, "--a-blanc"], capture_output=True,
                           text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(sys.executable, r.stdout)
        self.assertIn("rien n'est installé", r.stdout)
        if importlib.util.find_spec("fastembed") is None:
            self.assertIn("-m pip install", r.stdout)

    def test_already_installed_is_reported(self):
        r = subprocess.run([sys.executable, SCRIPT, "--a-blanc"], capture_output=True,
                           text=True, timeout=60)
        deja = importlib.util.find_spec("fastembed") is not None
        self.assertEqual("déjà installé" in r.stdout, deja)


if __name__ == "__main__":
    unittest.main()
