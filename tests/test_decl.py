"""Déclaration étendue : vaults par dossiers, exclus, vault par défaut (sm_paths.project_decl)."""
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

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
spec = importlib.util.spec_from_file_location("sm_paths", os.path.join(SCRIPTS, "sm_paths.py"))
paths = importlib.util.module_from_spec(spec)
spec.loader.exec_module(paths)

DECL = {"vaults": [
    {"nom": "mc3", "url": "U1", "defaut": True, "dossiers": ["ng/apis", "deployment"],
     "domaines": ["compta"]},
    {"nom": "paie", "url": "U2", "dossiers": ["ng/paie"]}],
    "exclus": ["ng/apis/compta/imports/tiers", "ng/mobile"]}


def make_repo(path):
    os.makedirs(path, exist_ok=True)
    subprocess.run(["git", "init", "-q", path], check=True)
    return path


class DeclTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.d = os.path.realpath(self._t.name)
        self._cfg = os.environ.get("SM_CONFIG_DIR")
        os.environ["SM_CONFIG_DIR"] = os.path.join(self.d, "cfg")
        self.build(os.path.join(self.d, "ws"))

    def build(self, ws):
        self.ws = make_repo(ws)
        self.ng = make_repo(os.path.join(ws, "ng"))
        self.imports = make_repo(os.path.join(ws, "ng", "apis", "compta", "imports", "v1"))
        self.tiers = make_repo(os.path.join(ws, "ng", "apis", "compta", "imports", "tiers"))
        self.dsn = make_repo(os.path.join(ws, "ng", "paie", "dsn"))
        self.write(DECL)

    def write(self, decl, raw=None):
        with open(os.path.join(self.ws, ".shared-memory.json"), "w", encoding="utf-8") as f:
            f.write(raw if raw is not None else json.dumps(decl))

    def tearDown(self):
        if self._cfg is None:
            os.environ.pop("SM_CONFIG_DIR", None)
        else:
            os.environ["SM_CONFIG_DIR"] = self._cfg
        self._t.cleanup()

    def test_longest_prefix(self):
        self.assertEqual(paths.project_decl(self.dsn)["url"], "U2")
        self.assertEqual(paths.project_decl(self.imports)["url"], "U1")
        self.assertEqual(paths.project_decl(self.imports)["domaines"], ["compta"])
        self.assertEqual(paths.project_decl(self.dsn)["racine"], self.ws)

    def test_subdirectory_of_repo_uses_repo(self):
        src = os.path.join(self.dsn, "src")
        os.makedirs(src)
        self.assertEqual(paths.project_decl(src)["url"], "U2")

    def test_exclus_wins_inside_vault(self):
        self.assertEqual(paths.project_decl(self.tiers)["etat"], "exclu")

    def test_root_and_intermediate_go_to_default(self):
        self.assertEqual(paths.project_decl(self.ws)["url"], "U1")
        self.assertEqual(paths.project_decl(self.ng)["url"], "U1")

    def test_segment_prefix_not_string_prefix(self):
        apisx = make_repo(os.path.join(self.ws, "ng", "apisx", "y"))
        d = dict(DECL)
        d["vaults"] = [dict(DECL["vaults"][0], defaut=False), DECL["vaults"][1]]
        self.write(d)
        self.assertEqual(paths.project_decl(apisx)["etat"], "hors")

    def test_equal_length_exclus_wins(self):
        d = dict(DECL, exclus=["ng/paie"])
        self.write(d)
        self.assertEqual(paths.project_decl(self.dsn)["etat"], "exclu")

    def test_uncovered_without_default_is_hors(self):
        # Découpage valide sans vault par défaut : un dépôt non couvert n'est rattaché à rien,
        # et le démarrage ne propose pas de découpage (il y en a déjà un).
        d = dict(DECL)
        d["vaults"] = [dict(DECL["vaults"][0], defaut=False), DECL["vaults"][1]]
        self.write(d)
        self.assertEqual(paths.project_decl(self.ng), {"etat": "hors", "racine": self.ws})
        self.assertEqual(paths.start_check(self.ng), {"action": "rien"})
        r = subprocess.run(["python3", os.path.join(SCRIPTS, "sm_paths.py"), "decl-tsv", self.ng],
                           capture_output=True, text=True)
        self.assertEqual(r.stdout, "")

    def test_old_format_still_works(self):
        self.write({"vault": "U0"})
        r = paths.project_decl(self.tiers)
        self.assertEqual((r["etat"], r["url"], r["racine"]), ("vault", "U0", self.ws))

    def test_invalid_files_never_raise(self):
        fichier = os.path.join(self.ws, ".shared-memory.json")
        invalide = {"etat": "invalide", "racine": self.ws, "fichier": fichier}
        for raw in ("{pas du json", '{"vaults": []}', '{"vault": ""}', "[1, 2]",
                    '{"vaults": [{"url": "A", "dossiers": "pas une liste"}], "exclus": 3}'):
            self.write(None, raw=raw)
            self.assertEqual(paths.project_decl(self.dsn), invalide, raw)
        self.write({"vaults": [{"url": "A", "defaut": True}, {"url": "B", "defaut": True}]})
        self.assertEqual(paths.project_decl(self.dsn)["url"], "A")

    def test_invalid_file_points_to_doctor_not_plan(self):
        self.write(None, raw="{pas du json")
        r = paths.start_check(self.dsn)
        self.assertEqual(r["action"], "invalide")
        self.assertEqual(r["fichier"], os.path.join(self.ws, ".shared-memory.json"))

    def test_prefix_spelling_normalised(self):
        d = {"vaults": [{"url": "U1", "defaut": True}, {"url": "U2", "dossiers": ["./ng/paie/"]}],
             "exclus": ["ng//apis/compta/imports/tiers"]}
        self.write(d)
        self.assertEqual(paths.project_decl(self.dsn)["url"], "U2")
        self.assertEqual(paths.project_decl(self.tiers)["etat"], "exclu")

    def test_no_file_means_aucun(self):
        os.remove(os.path.join(self.ws, ".shared-memory.json"))
        self.assertEqual(paths.project_decl(self.dsn), {"etat": "aucun"})

    def test_lib_wrapper_output(self):
        def lib(target):
            return subprocess.run(
                [BASH, "-c", 'source "$1"; sm_project_vault_decl "$2"', "_",
                 os.path.join(SCRIPTS, "lib.sh"), target],
                capture_output=True, text=True).stdout.strip()
        self.assertEqual(lib(self.dsn), "U2\t" + self.ws)
        self.assertEqual(lib(self.tiers), "")                    # exclu : rien

    def test_cli_json(self):
        r = subprocess.run(["python3", os.path.join(SCRIPTS, "sm_paths.py"), "decl", self.dsn],
                           capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout)["url"], "U2")

    def test_spaces_and_accents(self):
        self.build(os.path.join(self.d, "Mon été", "ws"))
        self.assertEqual(paths.project_decl(self.dsn)["url"], "U2")



class DeferTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.d = os.path.realpath(self._t.name)
        self._cfg = os.environ.get("SM_CONFIG_DIR")
        os.environ["SM_CONFIG_DIR"] = os.path.join(self.d, "cfg")

    def tearDown(self):
        if self._cfg is None:
            os.environ.pop("SM_CONFIG_DIR", None)
        else:
            os.environ["SM_CONFIG_DIR"] = self._cfg
        self._t.cleanup()

    def test_deferring_a_chosen_parent_covers_its_repos(self):
        # /memory-plan a fait choisir un dossier parent comme racine : « plus tard » sur ce parent
        # doit aussi faire taire le démarrage dans chacun de ses dépôts.
        parent = os.path.join(self.d, "projets")
        paths.defer(parent)
        self.assertTrue(paths.is_deferred(os.path.join(parent, "a")))
        self.assertTrue(paths.is_deferred(parent))
        self.assertFalse(paths.is_deferred(os.path.join(self.d, "projets-bis")))
        self.assertFalse(paths.is_deferred(self.d))


if __name__ == "__main__":
    unittest.main()
