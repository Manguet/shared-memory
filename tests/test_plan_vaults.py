"""Proposition de découpage en vaults (plan-vaults.py) : analyse locale et anonyme."""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "plan-vaults.py")


def load():
    spec = importlib.util.spec_from_file_location("plan_vaults", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_repo(path, remote=None):
    os.makedirs(path, exist_ok=True)
    subprocess.run(["git", "init", "-q", path], check=True)
    if remote:
        subprocess.run(["git", "-C", path, "remote", "add", "origin", remote], check=True)
    return path


def commit(repo, email, jours_avant=1):
    date = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - jours_avant * 86400))
    env = dict(os.environ, GIT_AUTHOR_EMAIL=email, GIT_AUTHOR_NAME=email.split("@")[0],
               GIT_COMMITTER_EMAIL=email, GIT_COMMITTER_NAME=email.split("@")[0],
               GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    subprocess.run(["git", "-C", repo, "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=env)


def write(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


class Base(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.home = os.path.realpath(self._t.name)
        self._old_home = os.environ.get("HOME")
        os.environ["HOME"] = self.home
        self.p = load()

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._old_home
        self._t.cleanup()

    def team_workspace(self):
        """Deux équipes : compta + commun (mêmes personnes), paie (autres personnes)."""
        ws = make_repo(os.path.join(self.home, "ws"), "git@h.ex:deployment/ws.git")
        a = make_repo(os.path.join(ws, "ng", "apis", "compta", "a"), "git@h.ex:dev/compta/api/a.git")
        b = make_repo(os.path.join(ws, "ng", "apis", "compta", "b"), "git@h.ex:dev/compta/api/b.git")
        c = make_repo(os.path.join(ws, "ng", "apis", "commun", "c"), "git@h.ex:dev/commun/api/c.git")
        p = make_repo(os.path.join(ws, "ng", "paie", "p"), "git@h.ex:dev/paie/api/p.git")
        for repo, gens in ((a, "alice bob carol"), (b, "alice bob"), (c, "alice bob"), (p, "dan eve")):
            for g in gens.split():
                commit(repo, g + "@ex.fr")
        return ws


class ProposeTest(Base):
    def test_two_disjoint_teams_two_vaults(self):
        ws = self.team_workspace()
        prop = self.p.propose(ws)
        self.assertEqual(len(prop["vaults"]), 2)
        paie = next(v for v in prop["vaults"] if "paie" in v["domaines"])
        self.assertFalse(paie["defaut"])
        self.assertEqual(paie["nom"], "paie-memory")
        defaut = next(v for v in prop["vaults"] if v["defaut"])
        self.assertEqual(sorted(defaut["domaines"]), ["commun", "compta"])
        self.assertEqual(defaut["nom"], "ws-memory")
        self.assertEqual(defaut["raisons"]["personnes"], 3)
        self.assertEqual(paie["raisons"]["recoupement_max"], 0)

    def test_dossiers_are_highest_unmixed_folders(self):
        ws = self.team_workspace()
        prop = self.p.propose(ws)
        defaut = next(v for v in prop["vaults"] if v["defaut"])
        paie = next(v for v in prop["vaults"] if not v["defaut"])
        self.assertEqual(defaut["dossiers"], ["ng/apis"])
        self.assertEqual(paie["dossiers"], ["ng/paie"])

    def test_dormant_tiers_and_no_remote_excluded(self):
        ws = self.team_workspace()
        vieux = make_repo(os.path.join(ws, "ng", "apis", "vieux"), "git@h.ex:dev/compta/api/vieux.git")
        commit(vieux, "alice@ex.fr", jours_avant=400)
        tiers = make_repo(os.path.join(ws, "ng", "apis", "compta", "a", "tiers"), "https://github.com/F/x.git")
        commit(tiers, "zed@ex.fr")
        local = make_repo(os.path.join(ws, "outils"))
        commit(local, "alice@ex.fr")
        prop = self.p.propose(ws)
        self.assertEqual(sorted(prop["exclus"]),
                         ["ng/apis/compta/a/tiers", "ng/apis/vieux", "outils"])
        statuts = {d["chemin"]: d["statut"] for d in prop["depots"]}
        self.assertEqual(statuts["ng/apis/vieux"], "dormant")
        self.assertEqual(statuts["ng/apis/compta/a/tiers"], "tiers")
        self.assertEqual(statuts["outils"], "sans_remote")
        self.assertNotIn("", prop["exclus"])                       # la racine n'est jamais exclue

    def test_intermediate_repo_never_excluded(self):
        ws = self.team_workspace()
        make_repo(os.path.join(ws, "ng"), "git@h.ex:dev/ng.git")  # dépôt intermédiaire, sans commit
        prop = self.p.propose(ws)
        self.assertNotIn("ng", prop["exclus"])                    # il revient au vault par défaut

    def test_empty_repo_is_dormant(self):
        ws = self.team_workspace()
        make_repo(os.path.join(ws, "ng", "paie", "vide"), "git@h.ex:dev/paie/api/vide.git")
        prop = self.p.propose(ws)
        statuts = {d["chemin"]: d["statut"] for d in prop["depots"]}
        self.assertEqual(statuts["ng/paie/vide"], "dormant")

    def test_dependency_link_merges_close_teams(self):
        ws = make_repo(os.path.join(self.home, "ws2"), "git@h.ex:deployment/ws2.git")
        r1 = make_repo(os.path.join(ws, "x"), "git@h.ex:dev/x/api/r1.git")
        r2 = make_repo(os.path.join(ws, "y"), "git@h.ex:dev/y/api/r2.git")
        for g in "a b c d".split():
            commit(r1, g + "@ex.fr")
        for g in "d e f g".split():
            commit(r2, g + "@ex.fr")
        self.assertEqual(len(self.p.propose(ws)["vaults"]), 2)    # jaccard 1/7 : séparés
        write(os.path.join(r1, "composer.json"), {"name": "acme/r1", "require": {"acme/r2": "*"}})
        write(os.path.join(r2, "composer.json"), {"name": "acme/r2"})
        self.assertEqual(len(self.p.propose(ws)["vaults"]), 1)    # + dépendance : fusionnés

    def test_active_root_with_its_own_team_goes_to_default(self):
        # La racine a sa propre équipe : elle ne doit pas former un vault qui ne couvre rien.
        ws = make_repo(os.path.join(self.home, "ws"), "git@h.ex:deployment/ws.git")
        commit(ws, "ops@ex.fr")
        a = make_repo(os.path.join(ws, "ng", "a"), "git@h.ex:dev/compta/api/a.git")
        b = make_repo(os.path.join(ws, "ng", "b"), "git@h.ex:dev/compta/api/b.git")
        for repo in (a, b):
            commit(repo, "alice@ex.fr")
        prop = self.p.propose(ws)
        self.assertEqual(len(prop["vaults"]), 1, prop["vaults"])
        v = prop["vaults"][0]
        self.assertTrue(v["defaut"])
        self.assertIn("", v["depots"])                     # la racine est rattachée au vault par défaut
        for v in prop["vaults"]:
            self.assertTrue(v["defaut"] or v["dossiers"], v)

    def test_vault_names_are_slugs(self):
        ws = make_repo(os.path.join(self.home, "Mon été"), "git@h.ex:deployment/ws.git")
        a = make_repo(os.path.join(ws, "a"), "git@h.ex:dev/compta/api/a.git")
        commit(a, "alice@ex.fr")
        prop = self.p.propose(ws)
        self.assertEqual(prop["vaults"][0]["nom"], "mon-ete-memory")

    def test_container_never_lands_in_a_non_default_vault(self):
        ws = make_repo(os.path.join(self.home, "ws"), "git@h.ex:deployment/ws.git")
        paie = make_repo(os.path.join(ws, "paie"), "git@h.ex:dev/paie/wrapper.git")   # conteneur
        p1 = make_repo(os.path.join(paie, "p1"), "git@h.ex:dev/paie/api/p1.git")
        a = make_repo(os.path.join(ws, "compta", "a"), "git@h.ex:dev/compta/api/a.git")
        b = make_repo(os.path.join(ws, "compta", "b"), "git@h.ex:dev/compta/api/b.git")
        commit(p1, "dan@ex.fr")
        for r in (a, b):
            commit(r, "alice@ex.fr")
        prop = self.p.propose(ws)
        autre = next(v for v in prop["vaults"] if not v["defaut"])
        self.assertNotIn("paie", autre["dossiers"])
        self.assertIn("paie/p1", autre["dossiers"])

    def test_single_repo(self):
        solo = make_repo(os.path.join(self.home, "solo"), "git@h.ex:dev/solo.git")
        commit(solo, "alice@ex.fr")
        prop = self.p.propose(solo)
        self.assertEqual(len(prop["vaults"]), 1)
        self.assertTrue(prop["vaults"][0]["defaut"])
        self.assertEqual(prop["vaults"][0]["dossiers"], [])
        self.assertEqual(prop["vaults"][0]["nom"], "solo-memory")


class CliTest(Base):
    def run_cli(self, *args):
        env = dict(os.environ, HOME=self.home)
        r = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_output_is_anonymous(self):
        ws = self.team_workspace()
        out = self.run_cli(ws)
        for secret in ("alice@", "bob@", "dan@", "_auteurs"):
            self.assertNotIn(secret, out)
        self.assertIsNone(re.search(r"\b[0-9a-f]{8,}\b", out))   # aucune empreinte
        json.loads(out)

    def test_resume_is_readable_and_clean(self):
        ws = self.team_workspace()
        out = self.run_cli(ws, "--resume")
        self.assertIn("ws-memory", out)
        self.assertIn("paie-memory", out)
        self.assertIsNone(re.search("[\\u2014\\u2600-\\u27BF\\U0001F300-\\U0001FAFF]", out))
        self.assertNotIn("alice", out)

    def test_candidats_cli(self):
        autres = os.path.join(self.home, "autres")
        a = make_repo(os.path.join(autres, "a"), "git@h1.ex:g/a.git")
        make_repo(os.path.join(autres, "b"), "https://github.com/x/b.git")
        self.assertEqual(json.loads(self.run_cli("--candidats", a))[0],
                         {"racine": autres, "depots": 2})



SPEC_DECL = importlib.util.spec_from_file_location(
    "sm_paths", os.path.join(HERE, "..", "scripts", "sm_paths.py"))
paths = importlib.util.module_from_spec(SPEC_DECL)
SPEC_DECL.loader.exec_module(paths)

PLAN = {"vaults": [
    {"nom": "ws-memory", "url": "U1", "defaut": True, "dossiers": ["ng/apis"], "domaines": ["compta", "commun"]},
    {"nom": "paie-memory", "url": "U2", "dossiers": ["ng/paie"], "domaines": ["paie"]}],
    "exclus": ["outils"]}


class EcrireTest(Base):
    def ecrire(self, racine, plan, *extra):
        env = dict(os.environ, HOME=self.home)
        return subprocess.run([sys.executable, SCRIPT, "--ecrire", racine, *extra],
                              input=json.dumps(plan), capture_output=True, text=True, env=env)

    def test_ecrire_root_file_then_decl_resolves(self):
        ws = self.team_workspace()
        r = self.ecrire(ws, PLAN)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(os.path.join(ws, ".shared-memory.json"), r.stdout)
        self.assertEqual(paths.project_decl(os.path.join(ws, "ng", "paie", "p"))["url"], "U2")
        self.assertEqual(paths.project_decl(ws)["url"], "U1")

    def test_ecrire_refuses_existing_without_remplacer(self):
        ws = self.team_workspace()
        self.assertEqual(self.ecrire(ws, PLAN).returncode, 0)
        r = self.ecrire(ws, PLAN)
        self.assertEqual(r.returncode, 1)
        self.assertIn("`[shared-memory]`", r.stdout + r.stderr)
        self.assertEqual(self.ecrire(ws, PLAN, "--remplacer").returncode, 0)

    def test_ecrire_rejects_bad_plans(self):
        ws = self.team_workspace()
        mauvais = [
            {"vaults": [dict(PLAN["vaults"][0], url="")]},
            {"vaults": [PLAN["vaults"][0], dict(PLAN["vaults"][1], defaut=True)]},
            {"vaults": [dict(PLAN["vaults"][0], dossiers=["../x"])]},
            {"vaults": [dict(PLAN["vaults"][0], dossiers=["/abs"])]},
            {"vaults": []},
        ]
        for plan in mauvais:
            r = self.ecrire(ws, plan)
            self.assertEqual(r.returncode, 1, plan)
            self.assertFalse(os.path.exists(os.path.join(ws, ".shared-memory.json")), plan)

    def test_ecrire_without_enclosing_writes_per_repo(self):
        projets = os.path.join(self.home, "projets")
        a = make_repo(os.path.join(projets, "a"), "git@h.ex:dev/a.git")
        b = make_repo(os.path.join(projets, "b"), "git@h.ex:dev/b.git")
        c = make_repo(os.path.join(projets, "c"), "git@h.ex:dev/c.git")
        plan = {"vaults": [{"nom": "x-memory", "url": "UX", "dossiers": ["a", "b"],
                            "domaines": ["compta"]}], "exclus": ["c"]}
        r = self.ecrire(projets, plan)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for repo in (a, b):
            self.assertTrue(os.path.exists(os.path.join(repo, ".shared-memory.json")))
            d = paths.project_decl(repo)
            self.assertEqual((d["etat"], d["url"], d["domaines"]), ("vault", "UX", ["compta"]))
        self.assertFalse(os.path.exists(os.path.join(c, ".shared-memory.json")))
        self.assertFalse(os.path.exists(os.path.join(projets, ".shared-memory.json")))
        # c est exclu : noté sur le poste, le démarrage ne repropose plus de découpage
        self.assertEqual(paths.start_check(c), {"action": "rien"})

    def test_ecrire_without_enclosing_keeps_nested_exclusion(self):
        projets = os.path.join(self.home, "projets")
        app = make_repo(os.path.join(projets, "app"), "git@h.ex:dev/app.git")
        lib = make_repo(os.path.join(app, "vendor2", "lib"), "git@github.com:tiers/lib.git")
        plan = {"vaults": [{"url": "U", "dossiers": ["app"]}], "exclus": ["app/vendor2/lib"]}
        r = self.ecrire(projets, plan)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(paths.project_decl(app)["url"], "U")
        self.assertEqual(paths.project_decl(lib)["etat"], "exclu")
        self.assertFalse(os.path.exists(os.path.join(lib, ".shared-memory.json")))

    def test_ecrire_normalises_and_rejects_paths(self):
        ws = self.team_workspace()
        for mauvais in ("", ".", "./"):
            r = self.ecrire(ws, {"vaults": [dict(PLAN["vaults"][0], dossiers=[mauvais])]})
            self.assertEqual(r.returncode, 1, mauvais)
        plan = {"vaults": [{"url": "U1", "defaut": True},
                           {"url": "U2", "dossiers": ["./ng/paie/"]}]}
        self.assertEqual(self.ecrire(ws, plan).returncode, 0)
        with open(os.path.join(ws, ".shared-memory.json"), encoding="utf-8") as f:
            ecrit = json.load(f)
        self.assertEqual(ecrit["vaults"][1]["dossiers"], ["ng/paie"])
        self.assertNotIn("nom", ecrit["vaults"][0])                    # pas de « nom: null »

    def test_ecrire_unwritable_gives_clean_message(self):
        ws = self.team_workspace()
        os.chmod(ws, 0o555)
        try:
            r = self.ecrire(ws, PLAN)
        finally:
            os.chmod(ws, 0o755)
        self.assertEqual(r.returncode, 1)
        self.assertIn("`[shared-memory]` Découpage non écrit", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_ecrire_runs_no_git_commit(self):
        ws = self.team_workspace()
        avant = subprocess.run(["git", "-C", ws, "rev-list", "--all", "--count"],
                               capture_output=True, text=True).stdout
        self.ecrire(ws, PLAN)
        apres = subprocess.run(["git", "-C", ws, "rev-list", "--all", "--count"],
                               capture_output=True, text=True).stdout
        self.assertEqual(avant, apres)
        st = subprocess.run(["git", "-C", ws, "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertIn("?? .shared-memory.json", st)



class BrouillonTest(Base):
    """Plan validé sans les URL des vaults : gardé en brouillon sur le poste, repris plus tard."""

    def run_cli(self, *args, stdin=""):
        env = dict(os.environ, HOME=self.home)
        env.pop("SM_CONFIG_DIR", None)
        return subprocess.run([sys.executable, SCRIPT, *args], input=stdin,
                              capture_output=True, text=True, env=env)

    def test_brouillon_roundtrip_then_removed_by_ecrire(self):
        ws = self.team_workspace()
        brouillon = {"vaults": [dict(v, url="") for v in PLAN["vaults"]], "exclus": PLAN["exclus"]}
        r = self.run_cli("--brouillon", ws, stdin=json.dumps(brouillon))
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.run_cli("--reprendre", ws)
        self.assertEqual(json.loads(r.stdout)["vaults"][1]["nom"], "paie-memory")
        self.assertEqual(paths.start_check(os.path.join(ws, "ng", "paie", "p"))["brouillon"], True)
        self.assertEqual(self.run_cli("--ecrire", ws, stdin=json.dumps(PLAN)).returncode, 0)
        self.assertEqual(self.run_cli("--reprendre", ws).stdout, "")

    def test_reprendre_without_draft_is_empty(self):
        ws = self.team_workspace()
        r = self.run_cli("--reprendre", ws)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_brouillon_rejects_non_plan(self):
        ws = self.team_workspace()
        r = self.run_cli("--brouillon", ws, stdin="[1, 2]")
        self.assertEqual(r.returncode, 1)
        self.assertIn("`[shared-memory]`", r.stderr)


if __name__ == "__main__":
    unittest.main()
