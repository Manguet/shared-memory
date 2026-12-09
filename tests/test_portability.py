"""Portabilité entre postes : le projet déclare son vault (.shared-memory.json committé), chaque
poste branche ses propres dossiers, quel que soit l'endroit où le projet est installé."""
import importlib.util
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
LIB = os.path.join(HERE, "..", "scripts", "lib.sh")
HOOK = os.path.join(HERE, "..", "scripts", "hook-memory.sh")
SETUP = os.path.join(HERE, "..", "scripts", "setup-vault.sh")


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, "..", "scripts", filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


paths = _load("sm_paths", "sm_paths.py")
lint = _load("lint", "lint.py")


def git(cwd, *args):
    subprocess.run(["git", "-C", cwd, *args], capture_output=True, check=True)


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def lib(fn, *args, env=None):
    r = subprocess.run([BASH, "-c", 'source "$1"; shift; "$@"', "_", LIB, fn, *args],
                       capture_output=True, text=True, env=env)
    return r.stdout.strip()


class Base(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.d = self._t.name
        self.home = os.path.join(self.d, "home")
        os.makedirs(self.home)
        self.reg = os.path.join(self.d, "registry.json")
        self.env = dict(os.environ, HOME=self.home, SM_REGISTRY=self.reg)
        # Vault « distant » + un clone déjà présent sur le poste (fait par un /memory-setup antérieur).
        self.remote = os.path.join(self.d, "vault.git")
        seed = os.path.join(self.d, "seed")
        os.makedirs(seed)
        git(seed, "init", "-q")
        git(seed, "symbolic-ref", "HEAD", "refs/heads/main")
        git(seed, "config", "user.email", "t@t")
        git(seed, "config", "user.name", "t")
        write(os.path.join(seed, "MEMORY.md"), "# carte\n")
        write(os.path.join(seed, "mailing", "relance.md"),
              "---\nname: relance\ndescription: Relancer apres trois jours\n"
              "metadata:\n  type: project\n  reviewed: 2026-12-01\n---\nx\n")
        git(seed, "add", "-A")
        git(seed, "commit", "-qm", "seed")
        git(seed, "clone", "-q", "--bare", seed, self.remote)
        self.clone = os.path.join(self.d, "clone")
        subprocess.run(["git", "clone", "-q", self.remote, self.clone], check=True, capture_output=True)
        # Projet installé à un endroit quelconque, qui déclare son vault à sa racine.
        self.project = os.path.join(self.d, "ailleurs", "mon.projet")
        # Le projet est un dépôt git. Il contient un sous-dossier simple et un sous-dépôt (comme les
        # API de mc3-local, chacune son propre dépôt, donc sa propre mémoire chez Claude Code).
        os.makedirs(self.project)
        git(self.project, "init", "-q")
        self.plain = os.path.join(self.project, "docs")
        os.makedirs(self.plain)
        self.sub = os.path.join(self.project, "apis", "imports_v1")
        os.makedirs(self.sub)
        git(self.sub, "init", "-q")
        write(os.path.join(self.project, ".shared-memory.json"), json.dumps({"vault": self.remote}))

    def tearDown(self):
        self._t.cleanup()

    def register(self, slug, project_dir):
        with open(self.reg, "w") as f:
            json.dump({"projets": [{"slug": slug, "project_dir": project_dir, "vault": self.remote,
                                    "clone": self.clone, "symlink": "x"}]}, f)

    def mem_of(self, root):
        return os.path.join(self.home, ".claude", "projects", lib("sm_slug", root), "memory")

    def hook(self, project_dir, mode="start"):
        env = dict(self.env, CLAUDE_PROJECT_DIR=project_dir)
        r = subprocess.run([BASH, HOOK, mode], input="", capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0)
        return r.stdout


class LookupTest(Base):
    def test_clone_found_by_project_dir_even_if_slug_differs(self):
        self.register("slug-calcule-autrement", self.project)
        self.assertEqual(lib("sm_vault_clone_for_dir", self.project, env=self.env), self.clone)
        self.assertEqual(paths.vault_clone_for_dir(self.project, registry=self.reg), self.clone)

    def test_clone_found_by_slug_fallback(self):
        slug = lib("sm_slug", self.project)
        self.register(slug, "/autre/chemin")
        self.assertEqual(lib("sm_vault_clone_for_dir", self.project, env=self.env), self.clone)
        self.assertEqual(paths.vault_clone_for_dir(self.project, registry=self.reg), self.clone)

    def test_decl_found_from_subdirectory(self):
        out = lib("sm_project_vault_decl", self.sub, env=self.env)
        # Le dossier du fichier est résolu (macOS : /var -> /private/var).
        url, dossier = out.split("\t")
        self.assertEqual(url, self.remote)
        self.assertEqual(os.path.realpath(dossier), os.path.realpath(self.project))

    def test_no_decl_is_empty(self):
        self.assertEqual(lib("sm_project_vault_decl", self.home, env=self.env), "")

    def test_clone_for_vault_via_registry(self):
        self.register("s", self.project)
        self.assertEqual(lib("sm_clone_for_vault", self.remote, env=self.env), self.clone)

    def test_clone_for_vault_unknown_is_empty(self):
        self.assertEqual(lib("sm_clone_for_vault", self.remote, env=self.env), "")


class MemoryRootTest(Base):
    """Constaté sur Claude Code 2.1.339 : la mémoire est rangée par dépôt git, pas par dossier."""

    def test_plain_subdir_shares_repo_memory(self):
        self.assertEqual(lib("sm_memory_root", self.plain), os.path.realpath(self.project))

    def test_subrepo_has_its_own_memory(self):
        self.assertEqual(lib("sm_memory_root", self.sub), os.path.realpath(self.sub))

    def test_worktree_shares_main_repo_memory(self):
        git(self.project, "config", "user.email", "t@t")
        git(self.project, "config", "user.name", "t")
        git(self.project, "commit", "-q", "--allow-empty", "-m", "init")
        wt = os.path.join(self.d, "worktree-ailleurs")
        git(self.project, "worktree", "add", "-q", wt)
        self.assertEqual(lib("sm_memory_root", wt), os.path.realpath(self.project))
        self.assertEqual(paths.memory_root(wt), os.path.realpath(self.project))

    def test_not_a_repo_is_the_dir_itself(self):
        d = os.path.join(self.d, "hors-git")
        os.makedirs(d)
        self.assertEqual(lib("sm_memory_root", d), d)
        self.assertEqual(paths.memory_root(d), d)

    def test_lookup_from_subdir_finds_repo_registration(self):
        root = os.path.realpath(self.project)
        self.register("x", root)
        self.assertEqual(lib("sm_vault_clone_for_dir", self.plain, env=self.env), self.clone)
        self.assertEqual(paths.vault_clone_for_dir(self.plain, registry=self.reg), self.clone)


class AutoLinkTest(Base):
    def setUp(self):
        super().setUp()
        self.root = os.path.realpath(self.project)
        self.subroot = os.path.realpath(self.sub)

    def test_subrepo_is_linked_automatically(self):
        self.register("racine", self.root)                  # le projet a déjà été branché à sa racine
        out = self.hook(self.sub)
        mem = self.mem_of(self.subroot)
        self.assertTrue(os.path.islink(mem))
        self.assertEqual(os.path.realpath(mem), os.path.realpath(self.clone))
        self.assertIn("branchée automatiquement", out)
        self.assertIn("Relancer apres trois jours", out)     # le digest suit, comme une session branchée
        with open(self.reg) as f:
            dirs = [p["project_dir"] for p in json.load(f)["projets"]]
        self.assertIn(self.subroot, dirs)

    def test_branch_journal_has_no_absolute_path(self):
        """Projet hors de $HOME : le message BRANCH ne cite que le nom du dossier."""
        self.register("racine", self.root)
        self.hook(self.sub)
        jdir = os.path.join(self.home, ".shared-memory", "journal")
        lignes = []
        for n in os.listdir(jdir):
            with open(os.path.join(jdir, n), encoding="utf-8") as f:
                lignes += [json.loads(x) for x in f if x.strip()]
        branch = [x["message"] for x in lignes if x["type"] == "BRANCH"]
        self.assertTrue(branch, lignes)
        self.assertNotIn(self.d, branch[0])
        self.assertNotIn("/", branch[0])
        self.assertIn("imports_v1", branch[0])

    def test_plain_subdir_uses_repo_memory_no_new_link(self):
        self.register("racine", self.root)
        os.makedirs(os.path.dirname(self.mem_of(self.root)))
        os.symlink(self.clone, self.mem_of(self.root))
        out = self.hook(self.plain)
        self.assertFalse(os.path.exists(self.mem_of(self.plain)))
        self.assertNotIn("branchée automatiquement", out)
        self.assertNotIn("/doctor", out)
        self.assertIn("Relancer apres trois jours", out)

    def test_second_start_is_quiet(self):
        self.register("racine", self.root)
        self.hook(self.sub)
        out = self.hook(self.sub)
        self.assertNotIn("branchée automatiquement", out)
        self.assertNotIn("/doctor", out)

    def test_empty_memory_dir_is_replaced(self):
        self.register("racine", self.root)
        os.makedirs(self.mem_of(self.subroot))
        self.hook(self.sub)
        self.assertTrue(os.path.islink(self.mem_of(self.subroot)))

    def test_existing_local_memory_is_never_touched(self):
        self.register("racine", self.root)
        mem = self.mem_of(self.subroot)
        write(os.path.join(mem, "MEMORY.md"), "- mes faits\n")
        out = self.hook(self.sub)
        self.assertFalse(os.path.islink(mem))
        with open(os.path.join(mem, "MEMORY.md")) as f:
            self.assertEqual(f.read(), "- mes faits\n")
        self.assertIn("/memory-setup", out)

    def test_vault_not_cloned_on_this_machine_suggests_setup(self):
        out = self.hook(self.sub)                            # registre vide, pas de clone par défaut
        self.assertFalse(os.path.exists(self.mem_of(self.subroot)))
        self.assertIn("/memory-setup", out)
        self.assertIn(self.remote, out)

    def test_default_clone_location_is_reused(self):
        default = os.path.join(self.home, ".shared-memory", "vaults", "vault")
        os.makedirs(os.path.dirname(default))
        subprocess.run(["git", "clone", "-q", self.remote, default], check=True, capture_output=True)
        self.hook(self.sub)
        self.assertEqual(os.path.realpath(self.mem_of(self.subroot)), os.path.realpath(default))

    def test_project_without_decl_stays_silent(self):
        other = os.path.join(self.d, "autre")
        os.makedirs(other)
        out = self.hook(other)
        self.assertEqual(out.strip(), "")
        self.assertFalse(os.path.exists(self.mem_of(other)))

    def test_session_end_never_links(self):
        self.register("racine", self.root)
        self.hook(self.sub, mode="end")
        self.assertFalse(os.path.exists(self.mem_of(self.subroot)))


class SetupFromDeclTest(Base):
    def test_setup_reads_url_from_project_file(self):
        clone2 = os.path.join(self.d, "clone2")
        env = dict(self.env)
        r = subprocess.run([BASH, SETUP, "", clone2, self.sub], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(".shared-memory.json", r.stdout)
        self.assertTrue(os.path.isdir(os.path.join(clone2, ".git")))

    def test_setup_without_url_nor_file_fails_clearly(self):
        nowhere = os.path.join(self.d, "sans-decl")
        os.makedirs(nowhere)
        r = subprocess.run([BASH, SETUP, "", "", nowhere], capture_output=True, text=True, env=self.env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(".shared-memory.json", r.stderr)


FACT = "---\nname: f\ndescription: une description assez longue pour passer\nmetadata:\n  type: %s\n  reviewed: 2026-12-01\n%s---\n%s\n"


class MachinePathLintTest(unittest.TestCase):
    def rules(self, typ, body, extra=""):
        with tempfile.TemporaryDirectory() as v:
            write(os.path.join(v, "outillage", "f.md"), FACT % (typ, extra, body))
            return [f["rule"] for f in lint.lint_vault(v)]

    def test_home_path_flagged(self):
        self.assertIn("machine_path", self.rules("project", "Le classeur est dans /home/bob/Documents/x.xlsx"))

    def test_tilde_and_macos_and_windows_flagged(self):
        for body in ("voir ~/Documents/a", "voir /Users/alice/a", "voir C:\\Projets\\a"):
            self.assertIn("machine_path", self.rules("feedback", body), body)

    def test_relative_project_path_ok(self):
        self.assertNotIn("machine_path", self.rules("project", "Voir `apis/code/compta/imports/v1/src/Import.php`"))

    def test_url_not_flagged(self):
        self.assertNotIn("machine_path", self.rules("reference", "https://exemple.fr/home/doc"))

    def test_local_and_user_facts_not_flagged(self):
        self.assertNotIn("machine_path", self.rules("project", "dans /home/bob/x", "  local: true\n"))
        self.assertNotIn("machine_path", self.rules("user", "dans /home/bob/x"))


if __name__ == "__main__":
    unittest.main()
