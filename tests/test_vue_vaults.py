"""Vaults du projet ouvert dans la vue (vue_vaults.py)."""
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "vue_vaults.py")

U1 = "git@h.ex:dev/mc3.git"
U2 = "git@h.ex:dev/paie.git"


def load():
    spec = importlib.util.spec_from_file_location("vue_vaults", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_repo(path, remote=None):
    os.makedirs(path, exist_ok=True)
    subprocess.run(["git", "init", "-q", path], check=True)
    if remote:
        subprocess.run(["git", "-C", path, "remote", "add", "origin", remote], check=True)
    return path


class VueVaultsTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.home = os.path.realpath(self._t.name)
        self._old = {k: os.environ.get(k) for k in ("HOME", "SM_REGISTRY", "SM_CONFIG_DIR")}
        os.environ["HOME"] = self.home
        os.environ.pop("SM_REGISTRY", None)
        os.environ["SM_CONFIG_DIR"] = os.path.join(self.home, "cfg")
        self.v = load()
        self.ws = make_repo(os.path.join(self.home, "ws"))
        self.sous_depot = make_repo(os.path.join(self.ws, "ng", "api"))
        self.autre = make_repo(os.path.join(self.ws, "paie", "dsn"))
        self.clone1 = make_repo(os.path.join(self.home, "vaults", "mc3"), U1)
        self.clone2 = make_repo(os.path.join(self.home, "vaults", "paie"), U2)
        self.reg = os.path.join(self.home, "registry.json")

    def tearDown(self):
        for k, val in self._old.items():
            if val is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = val
        self._t.cleanup()

    def registre(self, *entrees):
        with open(self.reg, "w", encoding="utf-8") as f:
            json.dump({"projets": [{"slug": "s%d" % i, "project_dir": d, "vault": u, "clone": c}
                                   for i, (d, u, c) in enumerate(entrees)]}, f)

    def decl(self, contenu):
        with open(os.path.join(self.ws, ".shared-memory.json"), "w", encoding="utf-8") as f:
            json.dump(contenu, f)

    def etendue(self):
        # Le vault par défaut est déclaré en second pour vérifier qu'il passe devant.
        self.decl({"vaults": [{"nom": "paie", "url": U2, "dossiers": ["paie"]},
                              {"nom": "mc3", "url": U1, "defaut": True}]})

    def test_extended_declaration_lists_its_vaults_default_first(self):
        self.etendue()
        self.registre((self.sous_depot, U1, self.clone1), (self.autre, U2, self.clone2))
        v = self.v.vaults_du_projet(self.sous_depot, self.reg)
        self.assertEqual([x["nom"] for x in v], ["mc3", "paie"])
        self.assertEqual(v[0]["clone"], self.clone1)
        self.assertEqual(v[0]["url"], U1)
        self.assertIn(self.sous_depot, v[0]["depots"])
        self.assertEqual(v[1]["depots"], [self.autre])

    def test_old_format_gives_one_vault(self):
        self.decl({"vault": U1})
        self.registre((self.sous_depot, U1, self.clone1))
        v = self.v.vaults_du_projet(self.sous_depot, self.reg)
        self.assertEqual(len(v), 1)
        self.assertEqual(v[0]["url"], U1)
        self.assertEqual(v[0]["nom"], "mc3")

    def test_no_declaration_uses_linked_clone(self):
        self.registre((self.ws, U1, self.clone1), (self.autre, U2, self.clone2))
        v = self.v.vaults_du_projet(self.ws, self.reg)
        self.assertEqual([x["clone"] for x in v], [self.clone1])
        self.assertEqual(v[0]["depots"], [self.ws])

    def test_no_declaration_and_no_link_is_empty(self):
        self.registre()
        self.assertEqual(self.v.vaults_du_projet(self.ws, self.reg), [])

    def test_outside_any_project_lists_all_registry_clones_once(self):
        self.registre((self.ws, U1, self.clone1), (self.sous_depot, U1, self.clone1),
                      (self.autre, U2, self.clone2))
        v = self.v.vaults_du_projet(None, self.reg)
        self.assertEqual(sorted(x["nom"] for x in v), ["mc3", "paie"])
        mc3 = [x for x in v if x["nom"] == "mc3"][0]
        self.assertEqual(mc3["depots"], sorted([self.ws, self.sous_depot]))

    def test_declared_vault_without_clone_is_skipped(self):
        self.etendue()
        self.registre((self.sous_depot, U1, self.clone1))
        v = self.v.vaults_du_projet(self.sous_depot, self.reg)
        self.assertEqual([x["nom"] for x in v], ["mc3"])

    def test_name_falls_back_to_clone_basename(self):
        self.decl({"vaults": [{"url": U2, "defaut": True}]})
        self.registre((self.autre, U2, self.clone2))
        v = self.v.vaults_du_projet(self.autre, self.reg)
        self.assertEqual(v[0]["nom"], "paie")

    def test_default_location_clone_found_without_registry_entry(self):
        defaut = make_repo(os.path.join(self.home, ".shared-memory", "vaults", "mc3"), U1)
        self.decl({"vault": U1})
        self.registre()
        v = self.v.vaults_du_projet(self.ws, self.reg)
        self.assertEqual(v[0]["clone"], defaut)
        self.assertEqual(v[0]["depots"], [])

    def test_invalid_declaration_falls_back(self):
        with open(os.path.join(self.ws, ".shared-memory.json"), "w") as f:
            f.write("{pas du json")
        self.registre((self.ws, U1, self.clone1))
        v = self.v.vaults_du_projet(self.ws, self.reg)
        self.assertEqual([x["clone"] for x in v], [self.clone1])

    def test_missing_registry_never_raises(self):
        self.assertEqual(self.v.vaults_du_projet(None, os.path.join(self.home, "absent.json")), [])


if __name__ == "__main__":
    unittest.main()
