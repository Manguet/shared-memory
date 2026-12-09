"""Portabilité des scripts shell : macOS (pas de `timeout`), Windows (pas de `python3`)."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, "..", "scripts", "lib.sh")
PY_SH = os.path.join(HERE, "..", "scripts", "py.sh")
BASH = shutil.which("bash")


@unittest.skipIf(os.name == "nt" or BASH is None, "PATH réduit simulé sous Unix seulement")
class PathReduitTest(unittest.TestCase):
    """Un PATH réduit à quelques outils, pour simuler un poste sans `timeout` ou sans `python3`."""

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.bin = self._t.name

    def tearDown(self):
        self._t.cleanup()

    def outil(self, nom, cible=None):
        os.symlink(cible or shutil.which(nom), os.path.join(self.bin, nom))

    def script(self, nom, contenu):
        p = os.path.join(self.bin, nom)
        with open(p, "w") as f:
            f.write("#!%s\n%s\n" % (BASH, contenu))
        os.chmod(p, 0o755)

    def bash(self, code, timeout=20):
        env = {"PATH": self.bin, "HOME": self._t.name}
        return subprocess.run([BASH, "-c", 'source "%s"; %s' % (LIB, code)], capture_output=True,
                              text=True, env=env, timeout=timeout)

    def test_sm_timeout_without_system_timeout(self):
        for o in ("sleep", "sed"):
            self.outil(o)
        self.outil("python3", sys.executable)
        t = time.time()
        r = self.bash("sm_timeout 1 sleep 8; echo code=$?")
        self.assertLess(time.time() - t, 5, r.stderr)
        self.assertNotIn("code=0", r.stdout)

    def test_sm_timeout_passes_output_and_code_without_waiting(self):
        for o in ("sleep", "sed"):
            self.outil(o)
        self.outil("python3", sys.executable)
        t = time.time()
        r = self.bash('f() { echo ok; return 3; }; code=0; out="$(sm_timeout 5 f)" || code=$?; echo "$out code=$code"')
        self.assertIn("ok code=3", r.stdout, r.stderr)
        self.assertLess(time.time() - t, 3)

    def test_python3_falls_back_to_python(self):
        self.outil("sed")
        self.outil("python", sys.executable)
        r = self.bash('python3 -c "print(40 + 2)"')
        self.assertEqual(r.stdout.strip(), "42", r.stderr)

    def test_broken_python3_stub_is_skipped(self):
        # Alias du Microsoft Store : python3 existe mais ne lance rien.
        self.outil("sed")
        self.script("python3", "echo 'Python est introuvable' >&2; exit 9009")
        self.outil("python", sys.executable)
        r = self.bash('python3 -c "print(7)"')
        self.assertEqual(r.stdout.strip(), "7", r.stderr)

    def test_timeout_runs_python_function(self):
        for o in ("sleep", "sed"):
            self.outil(o)
        self.outil("python", sys.executable)
        r = self.bash('sm_timeout 5 python3 -c "print(5)"')
        self.assertEqual(r.stdout.strip(), "5", r.stderr)

    def test_py_sh_launcher(self):
        self.outil("sed")
        self.outil("python", sys.executable)
        env = {"PATH": self.bin, "HOME": self._t.name}
        prog = os.path.join(self._t.name, "p.py")
        with open(prog, "w") as f:
            f.write("import sys; print('arg', sys.argv[1])")
        r = subprocess.run([BASH, PY_SH, prog, "x"], capture_output=True, text=True, env=env,
                           timeout=20)
        self.assertEqual(r.stdout.strip(), "arg x", r.stderr)


class LancementsDeclaresTest(unittest.TestCase):
    """Hooks et serveur MCP passent par py.sh, jamais par `python3` directement."""

    def test_plugin_hooks_and_mcp_use_launcher(self):
        import json
        racine = os.path.join(HERE, "..")
        with open(os.path.join(racine, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            hooks = json.dumps(json.load(f)["hooks"])
        with open(os.path.join(racine, ".mcp.json"), encoding="utf-8") as f:
            mcp = json.load(f)["mcpServers"]["shared-memory"]
        self.assertNotIn("python3 ", hooks)
        self.assertIn("py.sh", hooks)
        self.assertEqual(mcp["command"], "bash")
        self.assertTrue(mcp["args"][0].endswith("py.sh"))


if __name__ == "__main__":
    unittest.main()
