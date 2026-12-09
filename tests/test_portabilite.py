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


def _sm_paths():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "sm_paths_bash", os.path.join(HERE, "..", "scripts", "sm_paths.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class BashExeTest(unittest.TestCase):
    """Sous Windows, `bash` lancé depuis Python est le lanceur WSL (System32 passe avant le PATH) :
    il faut le chemin de Git Bash, celui qu'utilise Claude Code."""

    def setUp(self):
        self.P = _sm_paths()

    def test_claude_code_variable_wins(self):
        env = {"CLAUDE_CODE_GIT_BASH_PATH": r"D:\outils\Git\bin\bash.exe"}
        self.assertEqual(self.P.bash_exe(env=env, which=lambda n: "/x/bash", nt=True,
                                         existe=lambda p: True), r"D:\outils\Git\bin\bash.exe")

    def test_windows_skips_wsl_launcher(self):
        env = {"ProgramFiles": r"C:\Program Files"}
        attendu = os.path.join(r"C:\Program Files", "Git", "bin", "bash.exe")
        r = self.P.bash_exe(env=env, which=lambda n: r"C:\Windows\System32\bash.exe", nt=True,
                            existe=lambda p: p == attendu)
        self.assertEqual(r, attendu)

    def test_windows_keeps_git_bash_from_path(self):
        r = self.P.bash_exe(env={}, which=lambda n: r"C:\Program Files\Git\usr\bin\bash.exe",
                            nt=True, existe=lambda p: False)
        self.assertEqual(r, r"C:\Program Files\Git\usr\bin\bash.exe")

    def test_unix_uses_path(self):
        self.assertEqual(self.P.bash_exe(env={}, which=lambda n: "/usr/bin/bash", nt=False,
                                         existe=lambda p: False), "/usr/bin/bash")
        self.assertEqual(self.P.bash_exe(env={}, which=lambda n: None, nt=False,
                                         existe=lambda p: False), "bash")


class AucunBashNuTest(unittest.TestCase):
    """Ni les scripts ni les tests ne lancent `bash` par son nom nu depuis Python."""

    def test_no_bare_bash_in_subprocess_lists(self):
        import glob
        import re
        motif = re.compile(r'\[\s*"bash"\s*,')
        for p in glob.glob(os.path.join(HERE, "..", "scripts", "*.py")) + \
                glob.glob(os.path.join(HERE, "*.py")):
            if os.path.basename(p) == "test_portabilite.py":
                continue
            with open(p, encoding="utf-8") as f:
                self.assertIsNone(motif.search(f.read()), os.path.basename(p))


@unittest.skipIf(BASH is None, "bash absent")
class TildeTest(unittest.TestCase):
    """macOS (bash 3.2) laisse le \\ de ${p/#$HOME/\\~} : sm_tilde ne dépend pas de la version."""

    def tilde(self, chemin, home="/home/alice"):
        r = subprocess.run([BASH, "-c", 'source "$1"; sm_tilde "$2"', "_", LIB, chemin],
                           capture_output=True, text=True, env=dict(os.environ, HOME=home))
        return r.stdout

    def test_home_prefix_becomes_tilde(self):
        self.assertEqual(self.tilde("/home/alice/projets/ws"), "~/projets/ws")
        self.assertEqual(self.tilde("/home/alice"), "~")

    def test_other_paths_unchanged(self):
        self.assertEqual(self.tilde("/home/alicette/x"), "/home/alicette/x")
        self.assertEqual(self.tilde("/srv/x"), "/srv/x")

    def test_hook_uses_sm_tilde(self):
        with open(os.path.join(HERE, "..", "scripts", "hook-memory.sh"), encoding="utf-8") as f:
            self.assertNotIn("/\\~}", f.read())


def _appels(nom_fichier):
    import ast
    with open(nom_fichier, encoding="utf-8") as f:
        arbre = ast.parse(f.read())
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Call):
            fn = noeud.func
            nom = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
            yield nom, noeud


class EcrituresTexteTest(unittest.TestCase):
    """Windows : un fichier texte écrit sans newline= part en CRLF (le vault git verrait chaque
    fait réécrit comme modifié), et la sortie d'une commande lue sans encoding= est décodée en
    cp1252 au lieu d'UTF-8."""

    def scripts(self):
        import glob
        return sorted(glob.glob(os.path.join(HERE, "..", "scripts", "*.py")))

    def test_text_writes_set_newline(self):
        import ast
        manquants = []
        for p in self.scripts():
            for nom, appel in _appels(p):
                if nom not in ("open", "fdopen"):
                    continue
                mode = appel.args[1] if len(appel.args) > 1 else next(
                    (k.value for k in appel.keywords if k.arg == "mode"), None)
                if not (isinstance(mode, ast.Constant) and isinstance(mode.value, str)):
                    continue
                if ("w" in mode.value or "a" in mode.value) and "b" not in mode.value:
                    if not any(k.arg == "newline" for k in appel.keywords):
                        manquants.append("%s:%d" % (os.path.basename(p), appel.lineno))
        self.assertEqual(manquants, [])

    def test_subprocess_text_sets_encoding(self):
        manquants = []
        for p in self.scripts():
            for nom, appel in _appels(p):
                if nom not in ("run", "Popen", "check_output"):
                    continue
                cles = {k.arg for k in appel.keywords}
                if "text" in cles and "encoding" not in cles:
                    manquants.append("%s:%d" % (os.path.basename(p), appel.lineno))
        self.assertEqual(manquants, [])

    def test_lib_sh_forces_utf8_python(self):
        with open(LIB, encoding="utf-8") as f:
            contenu = f.read()
        for ligne in ("export PYTHONUTF8=1", "export PYTHONIOENCODING=utf-8"):
            self.assertTrue(ligne in contenu, "lib.sh doit contenir : " + ligne)
