"""Banc à deux auteurs (Alice, Bob) et un référent (Rémi) sur un vault file:// local.

Rejoue à la lettre les commandes de /memory-promote (étapes 6-7) et de /memory-review (étape 4,
fusion dans un worktree), et le hook de démarrage de chacun. Chaque test part d'un vault neuf."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
try:
    from tests._outils import BASH
except ImportError:                      # découverte lancée depuis tests/
    from _outils import BASH

HERE = os.path.dirname(os.path.abspath(__file__))
S = os.path.join(HERE, "..", "scripts")
FACT = "conventions/commit-fr.md"


def sh(cmd, check=True, env=None):
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if check and r.returncode:
        raise RuntimeError("%s\n%s%s" % (cmd, r.stdout, r.stderr))
    return r


def git(c, *a, check=True):
    return sh(["git", "-C", c, *a], check=check)


def write(c, rel, name, desc, typ="project"):
    p = os.path.join(c, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write("---\nname: %s\ndescription: %s\nmetadata:\n  type: %s\n  reviewed: 2026-12-08\n---\n\nx\n"
                % (name, desc, typ))


def read(c, rel):
    with open(os.path.join(c, rel), encoding="utf-8") as f:
        return f.read()


class Banc:
    def __init__(self, base):
        self.base = base
        bare = os.path.join(base, "vault.git")
        sh(["git", "init", "-q", "--bare", "-b", "main", bare])
        seed = os.path.join(base, "seed")
        sh(["git", "clone", "-q", bare, seed])
        git(seed, "config", "user.email", "s@s")
        git(seed, "config", "user.name", "seed")
        write(seed, FACT, "commit-fr", "Messages de commit en français")
        sh(["python3", os.path.join(S, "reshard.py"), seed])
        git(seed, "add", "-A")
        git(seed, "commit", "-qm", "base")
        git(seed, "push", "-q", "origin", "HEAD:main")
        self.u = {}
        for name in ("alice", "bob", "remi"):
            home = os.path.join(base, name, "home")
            proj = os.path.join(base, name, "projet")
            clone = os.path.join(base, name, "vault")
            os.makedirs(proj)
            sh(["git", "clone", "-q", bare, clone])
            git(clone, "config", "user.email", name + "@x")
            git(clone, "config", "user.name", name)
            slug = "".join(ch if ch.isalnum() else "-" for ch in proj)
            mem = os.path.join(home, ".claude", "projects", slug, "memory")
            os.makedirs(os.path.dirname(mem))
            os.symlink(clone, mem)
            reg = os.path.join(base, name, "registry.json")
            with open(reg, "w") as f:
                json.dump({"projets": [{"slug": slug, "project_dir": proj, "clone": clone}]}, f)
            self.u[name] = dict(home=home, proj=proj, clone=clone, reg=reg)
        for name in self.u:
            self.start(name)

    def clone(self, name):
        return self.u[name]["clone"]

    def start(self, name):
        x = self.u[name]
        env = dict(os.environ, HOME=x["home"], CLAUDE_PROJECT_DIR=x["proj"], SM_REGISTRY=x["reg"])
        env.pop("SHARED_MEMORY_SYSTEM_MESSAGE", None)
        return sh([BASH, os.path.join(S, "hook-memory.sh"), "start"], env=env).stdout

    def promote(self, name, rels, branch):
        c = self.clone(name)
        sh(["python3", os.path.join(S, "reshard.py"), c])
        tmp = tempfile.mkdtemp(dir=self.base)
        os.rmdir(tmp)
        git(c, "fetch", "-q", "origin")
        git(c, "worktree", "add", "-q", "--detach", tmp, "origin/main")
        for r in rels:
            os.makedirs(os.path.dirname(os.path.join(tmp, r)), exist_ok=True)
            shutil.copy(os.path.join(c, r), os.path.join(tmp, r))
        sh(["python3", os.path.join(S, "reshard.py"), tmp])
        git(tmp, "checkout", "-q", "-b", branch)
        git(tmp, "add", "-A")
        git(tmp, "commit", "-qm", "memory: " + branch)
        git(tmp, "push", "-q", "-u", "origin", "HEAD")
        git(c, "worktree", "remove", tmp)
        git(c, "worktree", "prune")

    def review(self, branch, name="remi"):
        """Renvoie (statut, sortie de resolve-conflicts, erreurs duplicate_name du lint)."""
        c = self.clone(name)
        tmp = tempfile.mkdtemp(dir=self.base)
        os.rmdir(tmp)
        git(c, "fetch", "-q", "--prune", "origin")
        git(c, "worktree", "add", "-q", "--detach", tmp, "origin/main")
        try:
            m = git(tmp, "merge", "--no-ff", "origin/" + branch, "-m", "memory: " + branch, check=False)
            status, detail = "direct", ""
            if m.returncode:
                rc = sh(["python3", os.path.join(S, "resolve-conflicts.py"), tmp], check=False)
                detail = rc.stdout
                if rc.returncode != 0:
                    git(tmp, "merge", "--abort", check=False)
                    return "conflit", detail, []
                git(tmp, "commit", "-qm", "memory: " + branch)
                status = "auto"
            lint = sh(["python3", os.path.join(S, "lint.py"), tmp], check=False).stdout
            dups = [l for l in lint.splitlines() if "duplicate_name" in l]
            git(tmp, "push", "-q", "origin", "HEAD:main")
            git(c, "push", "-q", "origin", "--delete", branch)
            return status, detail, dups
        finally:
            git(c, "worktree", "remove", "--force", tmp, check=False)
            git(c, "worktree", "prune")


class DeuxAuteursTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.b = Banc(os.path.realpath(self._t.name))

    def tearDown(self):
        self._t.cleanup()

    def test_meme_fait_modifie_des_deux_cotes(self):
        b = self.b
        write(b.clone("alice"), FACT, "commit-fr", "Messages de commit en français, à l'impératif")
        write(b.clone("bob"), FACT, "commit-fr", "Messages de commit en français, préfixés du ticket")
        b.promote("alice", [FACT], "promote/alice")
        b.promote("bob", [FACT], "promote/bob")
        self.assertEqual(b.review("promote/alice")[0], "direct")
        status, detail, _ = b.review("promote/bob")
        self.assertEqual(status, "conflit")                       # jugement humain
        self.assertIn(FACT, detail)
        # Bob démarre : sa version est mise de côté, il reçoit celle de l'équipe.
        out = b.start("bob")
        self.assertIn("ta version de 1 fait(s) différait", out)
        self.assertIn("**0 à récupérer, 0 non promu**", out)
        self.assertIn("à l'impératif", read(b.clone("bob"), FACT))
        conflits = os.path.join(b.u["bob"]["home"], ".shared-memory", "conflits")
        copies = [read(r, f) for r, _, fs in os.walk(conflits) for f in fs]
        self.assertEqual(len(copies), 1)
        self.assertIn("préfixés du ticket", copies[0])            # sa version, intacte
        # Alice, dont la version a été fusionnée, n'a plus rien en attente.
        self.assertIn("**0 à récupérer, 0 non promu**", b.start("alice"))
        self.assertEqual(git(b.clone("alice"), "status", "--porcelain").stdout, "")

    def test_meme_nouveau_domaine_faits_differents(self):
        b = self.b
        write(b.clone("alice"), "ventes/remise.md", "remise", "Remise max 10 pourcent sans validation")
        write(b.clone("bob"), "ventes/acompte.md", "acompte", "Acompte de 30 pourcent à la commande")
        b.promote("alice", ["ventes/remise.md"], "promote/alice")
        b.promote("bob", ["ventes/acompte.md"], "promote/bob")
        self.assertEqual(b.review("promote/alice")[0], "direct")
        self.assertEqual(b.review("promote/bob")[0], "auto")      # index régénéré
        b.start("remi")
        idx = read(b.clone("remi"), "index/ventes.md")
        self.assertIn("remise", idx)
        self.assertIn("acompte", idx)

    def test_deux_nouveaux_domaines(self):
        b = self.b
        write(b.clone("alice"), "achats/fournisseur.md", "fournisseur", "Fournisseurs référencés par la compta")
        write(b.clone("bob"), "paie/bulletin.md", "bulletin", "Bulletins de paie générés le 25 du mois")
        b.promote("alice", ["achats/fournisseur.md"], "promote/alice")
        b.promote("bob", ["paie/bulletin.md"], "promote/bob")
        self.assertEqual(b.review("promote/alice")[0], "direct")
        status, detail, _ = b.review("promote/bob")
        self.assertEqual(status, "auto")                          # carte : union des domaines
        self.assertIn("Carte MEMORY.md", detail)
        b.start("remi")
        lines = read(b.clone("remi"), "MEMORY.md").splitlines()
        domaines = lines.index("## Domaines")
        for d in ("achats", "paie", "conventions"):
            ligne = next(i for i, l in enumerate(lines) if "index/%s.md" % d in l)
            self.assertGreater(ligne, domaines)                   # dans la section, pas sous le titre

    def test_meme_nom_dans_deux_domaines_vu_par_le_lint(self):
        b = self.b
        write(b.clone("alice"), "outillage/deploiement.md", "deploiement", "Déploiement par make deploy en local")
        write(b.clone("bob"), "infra/deploiement.md", "deploiement", "Déploiement par la CI GitLab sur staging")
        b.promote("alice", ["outillage/deploiement.md"], "promote/alice")
        b.promote("bob", ["infra/deploiement.md"], "promote/bob")
        self.assertEqual(b.review("promote/alice")[2], [])
        dups = b.review("promote/bob")[2]
        self.assertEqual(len(dups), 2)                            # vu avant le push

    def test_brouillon_du_referent_ne_bloque_pas_la_revue(self):
        b = self.b
        write(b.clone("remi"), "conventions/tests.md", "tests", "Tests lancés par make test")
        write(b.clone("alice"), "conventions/tests.md", "tests", "Tests lancés par make test-all")
        b.promote("alice", ["conventions/tests.md"], "promote/alice")
        self.assertEqual(b.review("promote/alice")[0], "direct")
        self.assertIn("make test\n", read(b.clone("remi"), "conventions/tests.md").replace("x\n", ""))
        out = b.start("remi")                                     # puis Rémi se synchronise
        self.assertIn("ta version de 1 fait(s) différait", out)
        self.assertIn("make test-all", read(b.clone("remi"), "conventions/tests.md"))


class DeuxDepotsMemeVaultTest(unittest.TestCase):
    """Découpage : deux dépôts couverts par le même vault partagent LE MÊME clone sur le poste."""

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.base = os.path.realpath(self._t.name)

    def tearDown(self):
        self._t.cleanup()

    def test_deux_depots_meme_vault_meme_clone(self):
        b = self.base
        bare = os.path.join(b, "ws-memory.git")
        sh(["git", "init", "-q", "--bare", "-b", "main", bare])
        home = os.path.join(b, "home")
        clone = os.path.join(home, ".shared-memory", "vaults", "ws-memory")
        sh(["git", "clone", "-q", bare, clone])            # clone déjà présent (emplacement par défaut)
        ws = os.path.join(b, "ws")
        for d in (ws, os.path.join(ws, "api", "a"), os.path.join(ws, "api", "b")):
            os.makedirs(d, exist_ok=True)
            sh(["git", "init", "-q", d])
        with open(os.path.join(ws, ".shared-memory.json"), "w", encoding="utf-8") as f:
            json.dump({"vaults": [{"nom": "ws-memory", "url": bare, "defaut": True,
                                   "dossiers": ["api"], "domaines": ["api"]}]}, f)
        reg = os.path.join(b, "registry.json")
        mems = []
        for repo in ("a", "b"):
            proj = os.path.join(ws, "api", repo)
            env = dict(os.environ, HOME=home, CLAUDE_PROJECT_DIR=proj, SM_REGISTRY=reg)
            env.pop("SHARED_MEMORY_SYSTEM_MESSAGE", None)
            out = sh([BASH, os.path.join(S, "hook-memory.sh"), "start"], env=env).stdout
            self.assertIn("branchée automatiquement", out)
            slug = "".join(ch if ch.isalnum() else "-" for ch in proj)
            mems.append(os.path.join(home, ".claude", "projects", slug, "memory"))
        self.assertEqual(os.path.realpath(mems[0]), os.path.realpath(clone))
        self.assertEqual(os.path.realpath(mems[1]), os.path.realpath(clone))
        write(mems[0], "api/depuis-a.md", "depuis-a", "Fait écrit depuis le dépôt a")
        self.assertIn("depuis le dépôt a", read(mems[1], "api/depuis-a.md"))


if __name__ == "__main__":
    unittest.main()
