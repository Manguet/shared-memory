"""vue_etat.py : brouillons, mises de côté, propositions, activité, fraîcheur."""
import datetime
import importlib.util
import os
import re
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "vue_etat.py")

FACT = "---\nname: %s\ndescription: une description assez longue pour le lint\nmetadata:\n  type: %s\n  reviewed: %s\n%s---\ncorps\n"


def fact(name="x", type_="project", reviewed=None, local=False):
    reviewed = reviewed or datetime.date.today().isoformat()
    return FACT % (name, type_, reviewed, "  local: true\n" if local else "")


class Base(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.home = os.path.realpath(self._t.name)
        self._old_home = os.environ.get("HOME")
        os.environ["HOME"] = self.home
        spec = importlib.util.spec_from_file_location("vue_etat", SCRIPT)
        self.v = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.v)
        self.bare = os.path.join(self.home, "origin.git")
        self.clone = os.path.join(self.home, "vault")
        self.env = dict(os.environ, GIT_AUTHOR_NAME="Alice", GIT_AUTHOR_EMAIL="a@x.fr",
                        GIT_COMMITTER_NAME="Alice", GIT_COMMITTER_EMAIL="a@x.fr")

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._old_home
        self._t.cleanup()

    def git(self, repo, *args, env=None):
        return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True,
                              text=True, env=env or self.env).stdout

    def write(self, repo, rel, text):
        p = os.path.join(repo, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)

    def commit(self, repo, msg, date=None):
        env = dict(self.env)
        if date:
            env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = date
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", msg, env=env)

    def bench(self):
        """bare + clone avec un premier commit poussé sur main."""
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.bare], check=True)
        subprocess.run(["git", "clone", "-q", self.bare, self.clone], check=True,
                       capture_output=True)
        self.git(self.clone, "checkout", "-q", "-B", "main")
        self.write(self.clone, "MEMORY.md", "# carte\n")
        self.write(self.clone, "dom/base.md", fact("base"))
        self.commit(self.clone, "init", "2026-01-01T10:00:00")
        self.git(self.clone, "push", "-q", "-u", "origin", "main")

    def conflit(self, jour, rel, text):
        p = os.path.join(self.home, ".shared-memory", "conflits", "vault", jour, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p


class TestBrouillons(Base):
    def test_brouillons_exclude_personal(self):
        self.bench()
        self.write(self.clone, "dom/nouveau.md", fact("n"))
        self.write(self.clone, "dom/base.md", fact("base") + "plus\n")
        self.write(self.clone, "dom/user_moi.md", fact("u"))
        self.write(self.clone, "dom/perso.md", fact("p", type_="user"))
        self.write(self.clone, "dom/loc.md", fact("l", local=True))
        self.write(self.clone, "index/dom.md", "x")
        self.write(self.clone, "MEMORY.md", "# change\n")
        self.write(self.clone, "dom/notes.txt", "x")
        res = {b["file"]: b["statut"] for b in self.v.brouillons(self.clone)}
        self.assertEqual(res, {"dom/nouveau.md": "nouveau", "dom/base.md": "modifie"})

    def test_brouillons_deleted_and_renamed(self):
        self.bench()
        self.git(self.clone, "mv", "dom/base.md", "dom/autre.md")
        res = {b["file"]: b["statut"] for b in self.v.brouillons(self.clone)}
        self.assertEqual(list(res), ["dom/autre.md"])
        os.remove(os.path.join(self.clone, "dom", "autre.md"))
        self.git(self.clone, "reset", "-q")
        res = {b["file"]: b["statut"] for b in self.v.brouillons(self.clone)}
        self.assertEqual(res, {"dom/base.md": "supprime"})


class TestMisesDeCote(Base):
    def test_mises_de_cote_latest_copy_and_count(self):
        self.bench()
        self.conflit("2026-02-01_100000", "dom/base.md", "vieille")
        recent = self.conflit("2026-03-01_100000", "dom/base.md", "recente")
        res = self.v.mises_de_cote(self.clone)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0], {"file": "dom/base.md", "copie": recent,
                                  "date": "2026-03-01_100000", "autres": 1, "supprime": False})

    def test_mises_de_cote_identical_to_team_is_hidden(self):
        self.bench()
        self.conflit("2026-02-01_100000", "dom/base.md", fact("base"))
        self.conflit("2026-02-01_100000", "dom/autre.md", "differente")
        res = self.v.mises_de_cote(self.clone)
        self.assertEqual([m["file"] for m in res], ["dom/autre.md"])

    def test_mises_de_cote_deleted_fact_from_supprimes_txt(self):
        self.bench()
        d = os.path.join(self.home, ".shared-memory", "conflits", "vault", "2026-02-01_100000")
        os.makedirs(d)
        with open(os.path.join(d, "supprimes.txt"), "w", encoding="utf-8") as f:
            f.write("outillage/été 2026.md\n")
        res = self.v.mises_de_cote(self.clone)
        self.assertEqual(res, [{"file": "outillage/été 2026.md", "copie": None,
                                "date": "2026-02-01_100000", "autres": 0, "supprime": True}])

    def test_crlf_copy_equal_to_team_is_hidden(self):
        self.bench()
        self.conflit("2026-02-01_100000", "dom/base.md", fact("base").replace("\n", "\r\n"))
        self.assertEqual(self.v.mises_de_cote(self.clone), [])

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                     "droits de lecture non appliqués")
    def test_unreadable_copy_is_still_listed(self):
        self.bench()
        p = self.conflit("2026-02-01_100000", "dom/base.md", "ma version")
        os.chmod(p, 0)                                # illisible : à montrer, pas à cacher
        try:
            self.assertEqual([m["file"] for m in self.v.mises_de_cote(self.clone)],
                             ["dom/base.md"])
        finally:
            os.chmod(p, 0o644)

    def test_traites_folder_ignored(self):
        self.bench()
        self.conflit("traites/2026-02-01_100000", "dom/base.md", "traitee")
        self.assertEqual(self.v.mises_de_cote(self.clone), [])


class TestPropositions(Base):
    def test_propositions_sorted_by_real_date(self):
        self.bench()
        for nom, date in (("a", "2026-02-01T10:00:00+05:00"), ("b", "2026-02-01T08:00:00+00:00")):
            self.git(self.clone, "checkout", "-q", "-b", "promote/" + nom, "main")
            self.write(self.clone, "dom/%s.md" % nom, fact(nom))
            self.commit(self.clone, nom, date)
            self.git(self.clone, "push", "-q", "origin", "promote/" + nom)
            self.git(self.clone, "checkout", "-q", "main")
        self.git(self.clone, "fetch", "-q")
        # a : 05:00 UTC, b : 08:00 UTC. Trier les chaînes mettrait a (« 10:00 ») devant.
        self.assertEqual([p["branche"] for p in self.v.propositions(self.clone)],
                         ["promote/b", "promote/a"])

    def test_propositions_pending_only(self):
        self.bench()
        for nom in ("a", "b"):
            self.git(self.clone, "checkout", "-q", "-b", "promote/" + nom, "main")
            self.write(self.clone, "dom/%s.md" % nom, fact(nom))
            self.write(self.clone, "dom/base.md", fact("base") + nom + "\n")
            self.write(self.clone, "index/dom.md", nom)
            self.commit(self.clone, "prop " + nom, "2026-02-01T10:00:00")
            self.git(self.clone, "push", "-q", "origin", "promote/" + nom)
            self.git(self.clone, "checkout", "-q", "main")
        self.git(self.clone, "merge", "-q", "--no-ff", "-m", "fusion a", "promote/a")
        self.git(self.clone, "push", "-q", "origin", "main")
        self.git(self.clone, "fetch", "-q", "--prune")
        res = self.v.propositions(self.clone)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["branche"], "promote/b")
        self.assertEqual(res[0]["auteur"], "Alice")
        self.assertTrue(res[0]["date"].startswith("2026-02-01T10:00:00"))
        self.assertEqual(sorted((f["file"], f["statut"]) for f in res[0]["faits"]),
                         [("dom/b.md", "nouveau"), ("dom/base.md", "modifie")])


class TestActivite(Base):
    def test_activite_merges_journal_and_merge_commits(self):
        self.bench()
        self.git(self.clone, "checkout", "-q", "-b", "promote/a", "main")
        self.write(self.clone, "dom/a.md", fact("a"))
        self.commit(self.clone, "ajout a", "2026-02-01T10:00:00")
        self.git(self.clone, "checkout", "-q", "main")
        self.write(self.clone, "dom/c.md", fact("c"))
        self.commit(self.clone, "ajout c", "2026-02-02T10:00:00")
        self.git(self.clone, "merge", "-q", "--no-ff", "-m", "Fusion promote/a", "promote/a",
                 env=dict(self.env, GIT_COMMITTER_DATE="2026-02-03T10:00:00"))
        self.git(self.clone, "push", "-q", "origin", "main")
        self.v.journal.append(self.clone, "SYNC", "tire",
                              when=datetime.datetime(2026, 2, 2, 12, 0, 0), ok=True)
        res = self.v.activite(self.clone)
        self.assertEqual([(e["type"], e["message"]) for e in res],
                         [("FUS", "Fusion par Alice : a"), ("SYNC", "tire"),
                          ("COMMIT", "Commit de Alice : ajout c"),
                          ("PROM", "Proposition de Alice : a"),
                          ("COMMIT", "Commit de Alice : init")])
        fus = res[0]
        self.assertEqual(fus["auteur"], "Alice")
        self.assertEqual(fus["faits"], ["a"])
        self.assertEqual(fus["sujet"], "Fusion promote/a")
        self.assertEqual(len(self.v.activite(self.clone, limit=2)), 2)

    def test_activite_lists_at_most_three_facts(self):
        self.bench()
        self.git(self.clone, "checkout", "-q", "-b", "promote/x", "main")
        for n in ("f1", "f2", "f3", "f4", "f5"):
            self.write(self.clone, "dom/%s.md" % n, fact(n))
        self.write(self.clone, "index/dom.md", "index")
        self.write(self.clone, "MEMORY.md", "racine")
        self.commit(self.clone, "lot", "2026-02-01T10:00:00")
        self.git(self.clone, "checkout", "-q", "main")
        self.git(self.clone, "merge", "-q", "--no-ff", "-m", "merge", "promote/x",
                 env=dict(self.env, GIT_COMMITTER_DATE="2026-02-03T10:00:00"))
        self.git(self.clone, "push", "-q", "origin", "main")
        res = self.v.activite(self.clone)
        self.assertEqual(res[0]["type"], "FUS")
        self.assertEqual(res[0]["faits"], ["f1", "f2", "f3", "f4", "f5"])
        self.assertEqual(res[0]["message"], "Fusion par Alice : f1, f2, f3 et 2 autres")
        self.assertEqual(res[1]["message"], "Proposition de Alice : f1, f2, f3 et 2 autres")

    def test_activite_without_fact_keeps_subject(self):
        self.bench()
        self.git(self.clone, "checkout", "-q", "-b", "promote/y", "main")
        self.write(self.clone, "MEMORY.md", "racine seulement")
        self.commit(self.clone, "range la racine", "2026-02-01T10:00:00")
        self.git(self.clone, "checkout", "-q", "main")
        self.git(self.clone, "merge", "-q", "--no-ff", "-m", "merge", "promote/y",
                 env=dict(self.env, GIT_COMMITTER_DATE="2026-02-03T10:00:00"))
        self.git(self.clone, "push", "-q", "origin", "main")
        res = self.v.activite(self.clone)
        self.assertEqual(res[0]["message"], "Fusion par Alice")
        self.assertEqual(res[1]["message"], "Proposition de Alice : range la racine")


class TestFraicheur(Base):
    def test_fraicheur_counts_team_facts(self):
        self.bench()
        vieux = (datetime.date.today() - datetime.timedelta(days=120)).isoformat()
        self.write(self.clone, "dom/vieux.md", fact("v", reviewed=vieux))
        self.write(self.clone, "dom/perso.md", fact("p", type_="user", reviewed=vieux))
        self.write(self.clone, "dom/loc.md", fact("l", local=True, reviewed=vieux))
        self.assertEqual(self.v.fraicheur(self.clone),
                         {"total": 2, "a_jour": 1, "seuil_jours": self.v.stale.STALE_DAYS})


class TestSansRemote(Base):
    def test_resume_on_bare_local_clone(self):
        os.makedirs(self.clone)
        subprocess.run(["git", "init", "-q", self.clone], check=True)
        v, c = self.v, self.clone
        self.assertEqual(v.brouillons(c), [])
        self.assertIsNone(v.fin_de_session(c))
        self.assertIsNone(v.version_equipe(c, "dom/base.md"))
        self.assertEqual(v.mises_de_cote(c), [])
        self.assertEqual(v.propositions(c), [])
        self.assertEqual(v.activite(c), [])
        self.assertEqual(v.fraicheur(c), {"total": 0, "a_jour": 0, "seuil_jours": 90})

    def test_local_commit_without_origin(self):
        os.makedirs(self.clone)
        subprocess.run(["git", "init", "-q", self.clone], check=True)
        self.write(self.clone, "dom/a.md", fact("a"))
        self.commit(self.clone, "premier")
        self.assertEqual(self.v.version_equipe(self.clone, "dom/a.md"), fact("a"))
        self.assertEqual([e["message"] for e in self.v.activite(self.clone)], ["Commit de Alice : premier"])
        self.assertEqual(self.v.propositions(self.clone), [])

    def test_fin_de_session(self):
        os.makedirs(self.clone)
        slug = self.v.sm_paths.slug(os.path.abspath(self.clone))
        d = os.path.join(self.home, ".shared-memory", "fin-de-session")
        os.makedirs(d)
        with open(os.path.join(d, slug), "w") as f:
            f.write("2026-05-04\t3\n")
        self.assertEqual(self.v.fin_de_session(self.clone), "2026-05-04")

    def test_missing_clone_dir(self):
        gone = os.path.join(self.home, "absent")
        self.assertEqual(self.v.brouillons(gone), [])
        self.assertEqual(self.v.fraicheur(gone), {"total": 0, "a_jour": 0, "seuil_jours": 90})
        self.assertEqual(self.v.activite(gone), [])


class TestResume(Base):
    def test_resume_never_raises(self):
        self.bench()
        orig = self.v.brouillons
        self.v.brouillons = lambda clone: 1 / 0
        try:
            r = self.v.resume(self.clone, [])
        finally:
            self.v.brouillons = orig
        self.assertEqual(r["etat"]["niveau"], "probleme")
        self.assertIn("a_faire", r)

    def test_qualite_reports_lint_crash_instead_of_nothing(self):
        self.bench()
        orig = self.v.lint.lint_vault
        self.v.lint.lint_vault = lambda clone: 1 / 0
        try:
            self.assertIsNone(self.v.qualite(self.clone))
            r = self.v.resume(self.clone, [])
        finally:
            self.v.lint.lint_vault = orig
        self.assertEqual(r["etat"]["niveau"], "probleme")

    def depot(self, lie=True):
        """Dépôt de code factice, avec (ou sans) le lien mémoire vers le clone."""
        d = os.path.join(self.home, "code")
        os.makedirs(d, exist_ok=True)
        if lie:
            slug = re.sub(r"[^a-zA-Z0-9]", "-", d)
            mem = os.path.join(self.home, ".claude", "projects", slug, "memory")
            os.makedirs(os.path.dirname(mem), exist_ok=True)
            os.symlink(self.clone, mem)
        return d

    def test_resume_sain(self):
        self.bench()
        r = self.v.resume(self.clone, [self.depot()])
        self.assertEqual(r["etat"], {"niveau": "sain", "a_faire": 0, "problemes": []})
        self.assertEqual(r["a_faire"], [])
        self.assertEqual(r["chiffres"], {"faits": 1, "domaines": 1, "brouillons": 0})
        self.assertEqual(r["par_domaine"], {"dom": 1})
        self.assertEqual(r["fraicheur"], {"total": 1, "a_jour": 1, "seuil_jours": 90})
        self.assertIsNone(r["synchro"])

    def test_resume_a_faire_counts_lines(self):
        self.bench()
        vieux = (datetime.date.today() - datetime.timedelta(days=120)).isoformat()
        self.write(self.clone, "dom/vieux.md", fact("v", reviewed=vieux))
        self.commit(self.clone, "vieux")
        self.git(self.clone, "push", "-q", "origin", "main")
        self.write(self.clone, "dom/nouveau.md", fact("n"))
        r = self.v.resume(self.clone, [self.depot()])
        self.assertEqual(r["etat"]["niveau"], "a_faire")
        self.assertEqual(r["etat"]["a_faire"], 2)
        self.assertEqual([l["type"] for l in r["a_faire"]], ["brouillons", "a_reverifier"])

    def test_resume_probleme_wins(self):
        self.bench()
        self.write(self.clone, "dom/nouveau.md", fact("n"))
        r = self.v.resume(self.clone, [self.depot(lie=False)])
        self.assertEqual(r["etat"]["niveau"], "probleme")
        self.assertTrue(r["etat"]["problemes"])
        self.assertEqual(r["a_faire"][0]["type"], "sante")
        self.assertEqual(r["a_faire"][0]["commande"], "/memory-doctor")

    def test_failed_sync_is_a_problem(self):
        self.bench()
        self.v.journal.append(self.clone, "SYNC", "ok", when=datetime.datetime(2026, 2, 1), ok=True)
        self.v.journal.append(self.clone, "SYNC", "ko", when=datetime.datetime(2026, 2, 2), ok=False)
        depot = self.depot()
        self.assertIn("dernière synchro en échec", self.v.sante(self.clone, [depot]))
        r = self.v.resume(self.clone, [depot])
        self.assertEqual(r["synchro"]["ok"], False)
        self.assertTrue(r["synchro"]["date"].startswith("2026-02-02"))
        self.v.journal.append(self.clone, "SYNC", "ok", when=datetime.datetime(2026, 2, 3), ok=True)
        self.assertEqual(self.v.sante(self.clone, [depot]), [])

    def test_sante_without_git_and_dedupe(self):
        self.assertEqual(len(self.v.sante(os.path.join(self.home, "absent"), [])), 1)
        self.bench()
        d1 = self.depot(lie=False)
        d2 = os.path.join(self.home, "code2")
        os.makedirs(d2)
        res = self.v.sante(self.clone, [d1, d2, d1])
        self.assertEqual(len(res), len(set(res)))
        self.assertEqual(self.v.sante(self.clone, []), [])

    def test_code_disparu_finds_missing_paths_only(self):
        self.bench()
        d = self.depot()
        self.write(d, "src/B.php", "x")
        corps = ("`src/A.php` `src/B.php` `/home/x/y.php` `~/z.php` `C:\\w\\v.php` `C:/w/v.php` "
                 "`src/A.php` `README` `src/c.txt`")
        self.write(self.clone, "dom/code.md", fact("c").replace("corps", corps))
        self.write(self.clone, "dom/perso.md", fact("p", type_="user").replace("corps", "`src/P.php`"))
        res = self.v.code_disparu(self.clone, [d])
        self.assertEqual(res, [{"file": "dom/code.md", "chemin": "src/A.php"}])
        # présent dans un autre dépôt : plus signalé
        d2 = os.path.join(self.home, "code2")
        self.write(d2, "src/A.php", "x")
        self.assertEqual(self.v.code_disparu(self.clone, [d, d2]), [])

    def test_code_disparu_ignores_patterns_and_bare_names(self):
        """Motifs (`src/*.php`, `<name>.php`) et noms sans dossier (`SKILL.md`) : pas des chemins."""
        self.bench()
        d = self.depot()
        corps = ("`src/*.php` `<name>.php` `SKILL.md` `src/{a,b}.php` `src/[ab].php` "
                 "`src/a?.php` `dom/<x>/y.md` `src/Vrai.php`")
        self.write(self.clone, "dom/code.md", fact("c").replace("corps", corps))
        res = self.v.code_disparu(self.clone, [d])
        self.assertEqual(res, [{"file": "dom/code.md", "chemin": "src/Vrai.php"}])

    def test_code_disparu_empty_without_repos(self):
        self.bench()
        self.write(self.clone, "dom/code.md", fact("c").replace("corps", "`src/A.php`"))
        self.assertEqual(self.v.code_disparu(self.clone, []), [])

    def test_a_faire_lines_carry_command(self):
        self.bench()
        self.git(self.clone, "checkout", "-q", "-b", "promote/a", "main")
        self.write(self.clone, "dom/a.md", fact("a"))
        self.commit(self.clone, "prop", "2026-02-01T10:00:00")
        self.git(self.clone, "push", "-q", "origin", "promote/a")
        self.git(self.clone, "checkout", "-q", "main")
        self.git(self.clone, "fetch", "-q")
        self.write(self.clone, "dom/nouveau.md", fact("n"))
        d = os.path.join(self.home, ".shared-memory", "fin-de-session")
        os.makedirs(d)
        with open(os.path.join(d, self.v.sm_paths.slug(os.path.abspath(self.clone))), "w") as f:
            f.write("2026-12-08\t1\n")
        self.conflit("2026-02-01_100000", "dom/autre.md", "differente")
        r = self.v.resume(self.clone, [self.depot()])
        lignes = {l["type"]: l for l in r["a_faire"]}
        self.assertEqual([l["type"] for l in r["a_faire"]],
                         ["brouillons", "mises_de_cote", "propositions"])
        self.assertEqual(lignes["brouillons"]["commande"], "/memory-promote")
        self.assertEqual(lignes["brouillons"]["ecran"], "brouillons")
        self.assertEqual(lignes["brouillons"]["texte"],
                         "1 brouillon laissé à la fin de ta session du 08/12/2026")
        self.assertIsNone(lignes["mises_de_cote"]["commande"])
        self.assertEqual(lignes["propositions"]["commande"], "/memory-review")
        self.assertEqual(lignes["propositions"]["ecran"], "propositions")
        for l in r["a_faire"]:
            self.assertEqual(set(l), {"type", "texte", "nombre", "commande", "ecran"})
            self.assertNotIn(";", l["texte"])

    def test_resume_never_raises_on_bare_clone(self):
        os.makedirs(self.clone)
        subprocess.run(["git", "init", "-q", self.clone], check=True)
        r = self.v.resume(self.clone, [])
        self.assertEqual(r["etat"]["niveau"], "sain")
        r = self.v.resume(os.path.join(self.home, "absent"), [self.home])
        self.assertEqual(r["etat"]["niveau"], "probleme")


if __name__ == "__main__":
    unittest.main()


class GitSansVerrouTest(unittest.TestCase):
    """Les lectures git de la vue n'écrivent aucun verrou optionnel (GIT_OPTIONAL_LOCKS=0)."""

    def test_git_reads_disable_optional_locks(self):
        spec = importlib.util.spec_from_file_location("vue_etat_verrou", SCRIPT)
        v = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(v)
        vus = []
        vrai_run = v.subprocess.run

        class Faux:
            def __getattr__(self, nom):
                return getattr(subprocess, nom)

            @staticmethod
            def run(cmd, **kw):
                if cmd and cmd[0] == "git":
                    vus.append((cmd, (kw.get("env") or {}).get("GIT_OPTIONAL_LOCKS")))
                return vrai_run(cmd, **kw)

        v.subprocess = Faux()
        with tempfile.TemporaryDirectory() as t:
            v._git(t, "status", "--porcelain")
            v.version_equipe(t, "x.md")
        self.assertTrue(vus)
        for cmd, val in vus:
            self.assertEqual(val, "0", cmd)
