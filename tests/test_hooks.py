import glob
import json
import os
import re
import subprocess
import tempfile
import time
import unittest
try:
    from tests._outils import BASH
except ImportError:                      # découverte lancée depuis tests/
    from _outils import BASH

HERE = os.path.dirname(__file__)
LIB = os.path.join(HERE, "..", "scripts", "lib.sh")
HOOK = os.path.join(HERE, "..", "scripts", "hook-memory.sh")

FACT = "---\nname: %s\ndescription: d\nmetadata:\n  type: %s\n---\nx\n"


def git(clone, *args):
    subprocess.run(["git", "-C", clone, *args], capture_output=True, check=True)


def write(clone, rel, content):
    p = os.path.join(clone, rel)
    os.makedirs(os.path.dirname(p) or clone, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(content)


def init_repo(clone):
    git(clone, "init", "-q")
    git(clone, "config", "user.email", "t@t")
    git(clone, "config", "user.name", "t")


def count_unpromoted(clone):
    r = subprocess.run([BASH, "-c", 'source "$1"; sm_count_unpromoted "$2"', "_", LIB, clone],
                       capture_output=True, text=True)
    return r.stdout.strip()


def health_issues(clone, project_dir, pull_failed="0", home=None):
    env = dict(os.environ)
    if home:
        env["HOME"] = home
    r = subprocess.run(
        [BASH, "-c", 'source "$1"; sm_health_issues "$2" "$3" "$4"',
         "_", LIB, clone, project_dir, pull_failed],
        capture_output=True, text=True, env=env)
    return r.returncode, r.stdout.strip()


class CountUnpromotedTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.c = self._t.name
        init_repo(self.c)
        write(self.c, "mailing/a.md", FACT % ("a", "project"))
        git(self.c, "add", "-A")
        git(self.c, "commit", "-qm", "base")

    def tearDown(self):
        self._t.cleanup()

    def test_counts_new_shareable_fact(self):
        write(self.c, "mailing/b.md", FACT % ("b", "project"))
        self.assertEqual(count_unpromoted(self.c), "1")

    def test_modified_shareable_counts(self):
        write(self.c, "mailing/a.md", FACT % ("a", "project") + "modifié\n")
        self.assertEqual(count_unpromoted(self.c), "1")

    def test_excludes_personal_index_memory(self):
        write(self.c, "user_x.md", FACT % ("ux", "project"))   # nommé user_* : perso quel que soit le type
        write(self.c, "ui/perso.md", FACT % ("p", "user"))
        write(self.c, "index/mailing.md", "- a\n")
        write(self.c, "MEMORY.md", "# carte\n")
        self.assertEqual(count_unpromoted(self.c), "0")

    def test_feedback_counts_as_shareable(self):
        # Les feedback sont souvent des conventions d'équipe : /memory-promote doit les proposer.
        write(self.c, "feedback_tables.md", FACT % ("tables", "feedback"))
        self.assertEqual(count_unpromoted(self.c), "1")

    def test_feedback_kept_local_not_counted(self):
        write(self.c, "feedback_perso.md",
              "---\nname: perso\ndescription: d\nmetadata:\n  type: feedback\n  local: true\n---\nx\n")
        self.assertEqual(count_unpromoted(self.c), "0")

    def test_counts_fact_in_new_domain(self):
        # Domaine neuf : sans -uall, git status ne liste que « nouveau/ » et le fait était ignoré.
        write(self.c, "nouveau/c.md", FACT % ("c", "project"))
        self.assertEqual(count_unpromoted(self.c), "1")

    def test_no_repo_returns_zero(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(count_unpromoted(d), "0")

    def test_counts_accented_and_spaced_names(self):
        write(self.c, "mailing/modèle.md", FACT % ("modele", "project"))
        write(self.c, "mailing/résumé été.md", FACT % ("resume", "project"))
        self.assertEqual(count_unpromoted(self.c), "2")

    def test_counts_staged_rename_once(self):
        git(self.c, "mv", "mailing/a.md", "mailing/a2.md")
        self.assertEqual(count_unpromoted(self.c), "1")

    def test_local_fact_not_counted(self):
        write(self.c, "mailing/loc.md",
              "---\nname: loc\ndescription: d\nmetadata:\n  type: project\n  local: true\n---\nx\n")
        self.assertEqual(count_unpromoted(self.c), "0")

    def test_non_local_project_still_counted(self):
        write(self.c, "mailing/shared.md", FACT % ("shared", "project"))
        self.assertEqual(count_unpromoted(self.c), "1")


def run_hook(mode, project_dir, registry, home=None, **extra):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=project_dir, SM_REGISTRY=registry, **extra)
    if "SHARED_MEMORY_SYSTEM_MESSAGE" not in extra:
        env.pop("SHARED_MEMORY_SYSTEM_MESSAGE", None)   # le mode texte reste le défaut testé
    if home:
        env["HOME"] = home
    r = subprocess.run([BASH, HOOK, mode], input="", capture_output=True, text=True, env=env)
    return r.returncode, r.stdout.strip()


def read_journal(home, clone):
    """Entrées du journal d'un clone (ordre du fichier), sans passer par journal.py."""
    slug = re.sub(r"[^a-zA-Z0-9]", "-", clone)
    path = os.path.join(home, ".shared-memory", "journal", slug + ".jsonl")
    try:
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except OSError:
        return []


class HookScriptTest(unittest.TestCase):
    def test_noop_when_not_branched(self):
        with tempfile.TemporaryDirectory() as d:
            reg = os.path.join(d, "registry.json")
            with open(reg, "w") as f:
                f.write('{"projets": []}')
            rc, out = run_hook("start", "/no/such/project", reg)
            self.assertEqual(rc, 0)
            self.assertEqual(out, "")

    def test_start_emits_digest_with_fact_description(self):
        with tempfile.TemporaryDirectory() as d:
            clone = os.path.join(d, "clone")
            os.makedirs(clone)
            init_repo(clone)
            write(clone, "mailing/relance.md",
                  "---\nname: relance\ndescription: Relancer apres trois jours\n"
                  "metadata:\n  type: project\n  reviewed: 2026-06-01\n---\nx\n")
            git(clone, "add", "-A")
            git(clone, "commit", "-qm", "base")
            reg = os.path.join(d, "registry.json")
            with open(reg, "w") as f:
                json.dump({"projets": [{"slug": "-tmp-proj", "clone": clone}]}, f)
            rc, out = run_hook("start", "/tmp/proj", reg)
            self.assertEqual(rc, 0)
            self.assertIn("Relancer apres trois jours", out)
            self.assertIn("Mémoire d'équipe", out)

    def test_end_silent_when_clean(self):
        with tempfile.TemporaryDirectory() as d:
            clone = os.path.join(d, "clone")
            os.makedirs(clone)
            init_repo(clone)
            write(clone, "mailing/a.md", FACT % ("a", "project"))
            git(clone, "add", "-A")
            git(clone, "commit", "-qm", "base")
            reg = os.path.join(d, "registry.json")
            with open(reg, "w") as f:
                json.dump({"projets": [{"slug": "-tmp-proj", "clone": clone}]}, f)
            rc, out = run_hook("end", "/tmp/proj", reg, home=os.path.join(d, "home"))
            self.assertEqual(rc, 0)
            self.assertEqual(out, "")


class EndOfSessionTest(unittest.TestCase):
    """SessionEnd n'affiche rien (Claude Code ne le montre pas) : il note les brouillons laissés,
    et le démarrage suivant le dit."""

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.d = self._t.name
        self.clone = os.path.join(self.d, "clone")
        os.makedirs(self.clone)
        init_repo(self.clone)
        write(self.clone, "mailing/a.md", FACT % ("a", "project"))
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "base")
        self.reg = os.path.join(self.d, "registry.json")
        with open(self.reg, "w") as f:
            json.dump({"projets": [{"slug": "-tmp-proj", "clone": self.clone}]}, f)
        self.home = os.path.join(self.d, "home")
        mem = os.path.join(self.home, ".claude", "projects", "-tmp-proj")
        os.makedirs(mem)
        os.symlink(self.clone, os.path.join(mem, "memory"))

    def tearDown(self):
        self._t.cleanup()

    def draft(self):
        write(self.clone, "mailing/b.md", FACT % ("b", "project"))

    def test_end_is_silent_and_next_start_mentions_drafts(self):
        self.draft()
        rc, out = run_hook("end", "/tmp/proj", self.reg, home=self.home)
        self.assertEqual((rc, out), (0, ""))
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home)
        self.assertIn("laissés en brouillon à la fin de ta session du", out)
        self.assertIn("/memory-promote", out)

    def test_end_writes_brou_entry(self):
        self.draft()
        run_hook("end", "/tmp/proj", self.reg, home=self.home)
        e = read_journal(self.home, self.clone)
        self.assertEqual([x["type"] for x in e], ["BROU"])
        self.assertIn("1", e[0]["message"])

    def test_clean_end_writes_no_entry(self):
        run_hook("end", "/tmp/proj", self.reg, home=self.home)
        self.assertEqual(read_journal(self.home, self.clone), [])

    def test_clean_end_forgets_previous_drafts(self):
        self.draft()
        run_hook("end", "/tmp/proj", self.reg, home=self.home)
        os.remove(os.path.join(self.clone, "mailing", "b.md"))
        run_hook("end", "/tmp/proj", self.reg, home=self.home)
        self.draft()                                   # nouveau brouillon, mais pas d'une session passée
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home)
        self.assertNotIn("fin de ta session", out)

    def test_no_mention_once_promoted(self):
        self.draft()
        run_hook("end", "/tmp/proj", self.reg, home=self.home)
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "promu")
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home)
        self.assertNotIn("fin de ta session", out)


class PluginHooksTest(unittest.TestCase):
    def test_plugin_declares_session_hooks(self):
        with open(os.path.join(HERE, "..", ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        hooks = cfg.get("hooks", {})
        start = json.dumps(hooks.get("SessionStart"))
        end = json.dumps(hooks.get("SessionEnd"))
        self.assertIn("hook-memory.sh", start)
        self.assertIn("start", start)
        self.assertIn("hook-memory.sh", end)
        self.assertIn("end", end)
        self.assertIn("CLAUDE_PLUGIN_ROOT", start)


class HealthIssuesTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.d = self._t.name
        self.clone = os.path.join(self.d, "clone")
        os.makedirs(self.clone)
        init_repo(self.clone)
        self.home = os.path.join(self.d, "home")
        self.memdir = os.path.join(self.home, ".claude", "projects", "-tmp-proj")
        os.makedirs(self.memdir)

    def tearDown(self):
        self._t.cleanup()

    def _wire_link(self):
        os.symlink(self.clone, os.path.join(self.memdir, "memory"))

    def test_silent_when_healthy(self):
        self._wire_link()
        rc, out = health_issues(self.clone, "/tmp/proj", "0", home=self.home)
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")

    def test_flags_missing_clone(self):
        self._wire_link()
        rc, out = health_issues(os.path.join(self.d, "nope"), "/tmp/proj", "0", home=self.home)
        self.assertNotEqual(out, "")

    def test_flags_unwired_memory_link(self):
        rc, out = health_issues(self.clone, "/tmp/proj", "0", home=self.home)
        self.assertNotEqual(out, "")

    def test_flags_pull_failure(self):
        self._wire_link()
        rc, out = health_issues(self.clone, "/tmp/proj", "1", home=self.home)
        self.assertNotEqual(out, "")

    def test_flags_broken_symlink(self):
        # symlink créé puis cible supprimée -> lien cassé -> signalé
        import shutil
        target = os.path.join(self.d, "disparu")
        os.makedirs(target)
        os.symlink(target, os.path.join(self.memdir, "memory"))
        shutil.rmtree(target)
        rc, out = health_issues(self.clone, "/tmp/proj", "0", home=self.home)
        self.assertEqual(rc, 0)
        self.assertNotEqual(out, "")


class StartRecallTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.d = self._t.name
        self.clone = os.path.join(self.d, "clone")
        os.makedirs(self.clone)
        init_repo(self.clone)
        write(self.clone, "mailing/relance.md",
              "---\nname: relance\ndescription: Relancer apres trois jours\n"
              "metadata:\n  type: project\n  reviewed: 2026-06-01\n---\nx\n")
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "base")
        self.reg = os.path.join(self.d, "registry.json")
        with open(self.reg, "w") as f:
            json.dump({"projets": [{"slug": "-tmp-proj", "clone": self.clone}]}, f)
        self.home = os.path.join(self.d, "home")
        self.memdir = os.path.join(self.home, ".claude", "projects", "-tmp-proj")
        os.makedirs(self.memdir)

    def tearDown(self):
        self._t.cleanup()

    def _wire_link(self):
        os.symlink(self.clone, os.path.join(self.memdir, "memory"))

    def test_emits_display_instruction(self):
        self._wire_link()
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home)
        self.assertEqual(rc, 0)
        self.assertIn("affiche", out.lower())

    def test_notes_missing_fastembed(self):
        # HOME temporaire : le site utilisateur réel (et son fastembed) est hors de portée.
        self._wire_link()
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home, PYTHONNOUSERSITE="1")
        self.assertEqual(rc, 0)
        ligne = [l for l in out.splitlines() if "fastembed" in l]
        self.assertEqual(len(ligne), 1, out)
        self.assertIn("/memory-doctor", ligne[0])
        self.assertIn("token", ligne[0])

    def test_no_note_when_fastembed_present(self):
        self._wire_link()
        faux = os.path.join(self.d, "site")
        write(faux, "fastembed/__init__.py", "")
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home, PYTHONPATH=faux)
        self.assertEqual(rc, 0)
        self.assertNotIn("fastembed", out)

    def test_no_fastembed_note_when_not_branched(self):
        rc, out = run_hook("start", "/tmp/autre", self.reg, home=self.home, PYTHONNOUSERSITE="1")
        self.assertEqual(rc, 0)
        self.assertNotIn("fastembed", out)

    def test_rules_ask_to_search_before_reading(self):
        # Économie de tokens : Claude passe par search_memory avant d'ouvrir index et faits.
        self._wire_link()
        for extra in ({}, {"SHARED_MEMORY_SYSTEM_MESSAGE": "1"}):
            rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home, **extra)
            self.assertEqual(rc, 0)
            regle = [l for l in out.replace("\\n", "\n").splitlines() if "search_memory" in l]
            self.assertTrue(regle, out)
            self.assertIn("avant", regle[0])

    def test_promote_nudge_when_unpromoted(self):
        self._wire_link()
        # fait non commité -> unpromoted = 1 -> le rappel doit pousser /memory-promote
        write(self.clone, "mailing/nouveau.md",
              "---\nname: nouveau\ndescription: Un fait non promu\n"
              "metadata:\n  type: project\n  reviewed: 2026-06-01\n---\nx\n")
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home)
        self.assertEqual(rc, 0)
        self.assertIn("/memory-promote", out)

    def test_compact_recall_present(self):
        self._wire_link()
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home)
        self.assertIn("Mémoire d'équipe", out)
        self.assertIn("mailing", out)

    def test_full_digest_still_in_context(self):
        self._wire_link()
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home)
        self.assertIn("Relancer apres trois jours", out)

    def test_doctor_nudge_when_link_broken(self):
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home)
        self.assertEqual(rc, 0)
        self.assertIn("Lance /memory-doctor.", out)             # pas /doctor (celui de Claude Code)
        self.assertIn("souci de configuration : lien mémoire absent", out)   # le problème est nommé

    def test_no_doctor_nudge_when_healthy(self):
        self._wire_link()
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home)
        self.assertNotIn("/doctor", out)

    def test_no_ahead_line_without_remote(self):
        self._wire_link()
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home)
        self.assertEqual(rc, 0)
        self.assertNotIn("à récupérer", out)   # vault local sans remote -> pas de ligne amont

    def test_marker_in_code_and_memory_in_bold(self):
        # Entre accents graves, Claude Code affiche le repère en couleur.
        self._wire_link()
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home)
        self.assertIn("`[shared-memory]` Mémoire d'équipe : **1 fait (mailing)**", out)
        self.assertNotIn("\n[shared-memory]", "\n" + out)        # jamais le repère nu

    def test_rules_ask_to_flag_cited_facts(self):
        self._wire_link()
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home)
        self.assertIn("Quand tu cites à l'utilisateur un fait de cette mémoire", out)
        self.assertIn("`[shared-memory]` (entre accents graves)", out)
        self.assertIn("Ne compte jamais les faits perso comme mémoire d'équipe", out)

    def test_system_message_mode_emits_json(self):
        self._wire_link()
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home,
                           SHARED_MEMORY_SYSTEM_MESSAGE="1")
        self.assertEqual(rc, 0)
        d = json.loads(out)
        self.assertIn("[shared-memory] Mémoire d'équipe : 1 fait (mailing)", d["systemMessage"])
        self.assertNotIn("**", d["systemMessage"])
        ctx = d["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(d["hookSpecificOutput"]["hookEventName"], "SessionStart")
        self.assertIn("Relancer apres trois jours", ctx)            # digest toujours en contexte
        self.assertIn("ne le réaffiche pas", ctx)


class PromotedSyncTest(unittest.TestCase):
    """Cycle réel : l'auteur promeut un brouillon, un collègue le fusionne, la session suivante de
    l'auteur doit se synchroniser sans intervention (les brouillons déjà canoniques cèdent la place)."""

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.d = self._t.name
        self.origin = os.path.join(self.d, "origin.git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.origin], check=True)
        seed = os.path.join(self.d, "seed")
        subprocess.run(["git", "clone", "-q", self.origin, seed], check=True, capture_output=True)
        init_repo(seed)
        git(seed, "checkout", "-q", "-b", "main")
        write(seed, "MEMORY.md", "# carte\n")
        write(seed, "mailing/a.md", FACT % ("a", "project"))
        git(seed, "add", "-A")
        git(seed, "commit", "-qm", "base")
        git(seed, "push", "-q", "origin", "main")
        self.author = self._clone("author")
        self.colleague = self._clone("colleague")
        self.reg = os.path.join(self.d, "registry.json")
        with open(self.reg, "w") as f:
            json.dump({"projets": [{"slug": "-tmp-proj", "clone": self.author}]}, f)
        self.home = os.path.join(self.d, "home")
        memdir = os.path.join(self.home, ".claude", "projects", "-tmp-proj")
        os.makedirs(memdir)
        os.symlink(self.author, os.path.join(memdir, "memory"))

    def tearDown(self):
        self._t.cleanup()

    def _clone(self, name):
        path = os.path.join(self.d, name)
        subprocess.run(["git", "clone", "-q", self.origin, path], check=True, capture_output=True)
        init_repo_config = ("config", "user.email", "t@t")
        git(path, *init_repo_config)
        git(path, "config", "user.name", "t")
        return path

    def _merge_upstream(self, files):
        """Le collègue fusionne la proposition : mêmes fichiers, mêmes contenus, poussés sur main."""
        for rel, content in files.items():
            write(self.colleague, rel, content)
        git(self.colleague, "add", "-A")
        git(self.colleague, "commit", "-qm", "merge promote")
        git(self.colleague, "push", "-q", "origin", "main")

    def _start(self):
        rc, out = run_hook("start", "/tmp/proj", self.reg, home=self.home)
        self.assertEqual(rc, 0)
        return out

    def _head_is_upstream(self):
        h = subprocess.run(["git", "-C", self.author, "rev-parse", "HEAD", "origin/main"],
                           capture_output=True, text=True).stdout.split()
        return h[0] == h[1]

    def test_promoted_new_domain_syncs(self):
        fact = FACT % ("b", "project")
        idx = "- b\n"
        write(self.author, "outillage/b.md", fact)          # brouillon dans un domaine neuf
        write(self.author, "index/outillage.md", idx)
        self._merge_upstream({"outillage/b.md": fact, "index/outillage.md": idx})
        out = self._start()
        self.assertTrue(self._head_is_upstream())
        self.assertNotIn("/doctor", out)
        self.assertNotIn("synchro bloquée", out)
        self.assertEqual(count_unpromoted(self.author), "0")
        self.assertIn("0 non promu", out)                   # compteur calculé après la synchro

    def test_promoted_edit_of_existing_fact_syncs(self):
        edited = FACT % ("a", "project") + "précision\n"
        write(self.author, "mailing/a.md", edited)
        self._merge_upstream({"mailing/a.md": edited})
        out = self._start()
        self.assertTrue(self._head_is_upstream())
        self.assertNotIn("/doctor", out)

    def test_fact_changed_after_promotion_is_set_aside_and_sync_passes(self):
        # Constaté au banc à deux auteurs : un seul fait en désaccord privait l'auteur de tout le reste.
        promoted = FACT % ("b", "project")
        changed = promoted + "retouche locale après promotion\n"
        write(self.author, "outillage/b.md", changed)
        self._merge_upstream({"outillage/b.md": promoted, "mailing/autre.md": FACT % ("autre", "project")})
        out = self._start()
        self.assertTrue(self._head_is_upstream())                  # la synchro est passée
        self.assertTrue(os.path.exists(os.path.join(self.author, "mailing/autre.md")))
        with open(os.path.join(self.author, "outillage/b.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), promoted)                   # version de l'équipe en place
        aside = glob.glob(os.path.join(self.home, ".shared-memory", "conflits", "author", "*", "outillage", "b.md"))
        self.assertEqual(len(aside), 1)
        with open(aside[0], encoding="utf-8") as f:
            self.assertEqual(f.read(), changed)                    # jamais de perte de donnée
        self.assertIn("ta version de 1 fait(s) différait de celle de l'équipe (outillage/b.md)", out)
        self.assertIn("version de l'utilisateur " + aside[0], out)  # Claude sait où comparer
        self.assertNotIn("synchro bloquée", out)
        self.assertNotIn("souci de configuration", out)

    def test_start_writes_sync_entry(self):
        self._merge_upstream({"mailing/autre.md": FACT % ("autre", "project")})
        self._start()
        e = [x for x in read_journal(self.home, self.author) if x["type"] == "SYNC"]
        self.assertEqual(len(e), 1)
        self.assertIs(e[0]["ok"], True)
        self.assertIn("1 fait", e[0]["message"])
        self.assertRegex(e[0]["date"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")

    def test_start_writes_failed_sync_entry(self):
        git(self.author, "remote", "set-url", "origin", os.path.join(self.d, "absent.git"))
        self._start()
        e = [x for x in read_journal(self.home, self.author) if x["type"] == "SYNC"]
        self.assertEqual(len(e), 1)
        self.assertIs(e[0]["ok"], False)

    def test_start_trims_journal(self):
        jdir = os.path.join(self.home, ".shared-memory", "journal")
        os.makedirs(jdir)
        slug = re.sub(r"[^a-zA-Z0-9]", "-", self.author)
        with open(os.path.join(jdir, slug + ".jsonl"), "w") as f:
            for i in range(600):
                f.write(json.dumps({"date": "2026-01-01T00:00:00", "type": "SYNC", "message": str(i)}) + "\n")
        self._start()
        self.assertLessEqual(len(read_journal(self.home, self.author)), 501)

    def test_start_prunes_deleted_promote_branch(self):
        git(self.colleague, "push", "-q", "origin", "HEAD:refs/heads/promote/x")
        git(self.author, "fetch", "-q", "origin")
        refs = lambda: subprocess.run(["git", "-C", self.author, "branch", "-r"],
                                      capture_output=True, text=True).stdout
        self.assertIn("origin/promote/x", refs())
        git(self.origin, "branch", "-D", "promote/x")
        self._start()
        self.assertNotIn("origin/promote/x", refs())

    def test_set_aside_deletion_recorded(self):
        os.remove(os.path.join(self.author, "mailing/a.md"))              # supprimé localement
        self._merge_upstream({"mailing/a.md": FACT % ("a", "project") + "version équipe\n"})
        self._start()
        lists = glob.glob(os.path.join(self.home, ".shared-memory", "conflits", "author", "*", "supprimes.txt"))
        self.assertEqual(len(lists), 1)
        with open(lists[0], encoding="utf-8") as f:
            self.assertEqual(f.read().splitlines(), ["mailing/a.md"])
        self.assertTrue(os.path.exists(os.path.join(self.author, "mailing/a.md")))   # remis
        cote = [x for x in read_journal(self.home, self.author) if x["type"] == "COTE"]
        self.assertEqual(len(cote), 1)
        self.assertIn("mailing/a.md", cote[0]["message"])

    def test_set_aside_failure_keeps_draft_and_blocks(self):
        # Copie impossible (~/.shared-memory est un fichier) : on ne touche à rien.
        os.makedirs(self.home, exist_ok=True)
        with open(os.path.join(self.home, ".shared-memory"), "w") as f:
            f.write("pas un dossier\n")
        promoted = FACT % ("b", "project")
        changed = promoted + "retouche\n"
        write(self.author, "outillage/b.md", changed)
        self._merge_upstream({"outillage/b.md": promoted})
        out = self._start()
        self.assertIn("synchro bloquée", out)
        with open(os.path.join(self.author, "outillage/b.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), changed)

    def test_tracked_fact_edited_on_both_sides_is_set_aside(self):
        mine = FACT % ("a", "project") + "ma version\n"
        write(self.author, "mailing/a.md", mine)
        self._merge_upstream({"mailing/a.md": FACT % ("a", "project") + "version équipe\n"})
        out = self._start()
        self.assertTrue(self._head_is_upstream())
        aside = glob.glob(os.path.join(self.home, ".shared-memory", "conflits", "author", "*", "mailing", "a.md"))
        with open(aside[0], encoding="utf-8") as f:
            self.assertEqual(f.read(), mine)
        self.assertEqual(count_unpromoted(self.author), "0")

    def test_promoted_fact_moved_or_renamed_is_cleaned(self):
        # Écrit nativement à la racine (project_x.md), rangé en domaine et renommé à la promotion.
        fact = FACT % ("x", "feedback")
        write(self.author, "feedback_x.md", fact)
        self._merge_upstream({"conventions/x.md": fact})
        out = self._start()
        self.assertTrue(self._head_is_upstream())
        self.assertFalse(os.path.exists(os.path.join(self.author, "feedback_x.md")))
        self.assertTrue(os.path.exists(os.path.join(self.author, "conventions/x.md")))
        self.assertIn("0 non promu", out)

    def test_native_memory_md_pointer_does_not_block_sync(self):
        # Claude Code ajoute une ligne par fait dans MEMORY.md, puis un collègue ajoute un domaine.
        with open(os.path.join(self.author, "MEMORY.md"), "a", encoding="utf-8") as f:
            f.write("- [Réponses courtes](user_reponses_courtes.md) — préférence perso\n")
        self._merge_upstream({"MEMORY.md": "# carte\n- outillage (1 faits) → index/outillage.md\n"})
        out = self._start()
        self.assertTrue(self._head_is_upstream())
        self.assertNotIn("synchro bloquée", out)
        self.assertNotIn("/doctor", out)
        with open(os.path.join(self.author, "MEMORY.md"), encoding="utf-8") as f:
            carte = f.read()
        self.assertIn("index/outillage.md", carte)
        self.assertNotIn("user_reponses_courtes", carte)

    def test_writing_rules_given_to_claude(self):
        out = self._start()
        self.assertIn("Ne modifie jamais MEMORY.md", out)
        self.assertIn("<domaine>/<name>.md", out)

    def test_draft_whose_content_differs_is_never_removed(self):
        write(self.author, "feedback_y.md", FACT % ("y", "feedback") + "version locale\n")
        self._merge_upstream({"conventions/y.md": FACT % ("y", "feedback")})
        self._start()
        self.assertTrue(os.path.exists(os.path.join(self.author, "feedback_y.md")))

    def test_unrelated_draft_untouched(self):
        draft = FACT % ("c", "project")
        write(self.author, "mailing/c.md", draft)            # brouillon pas encore promu
        self._merge_upstream({"outillage/b.md": FACT % ("b", "project")})
        self._start()
        self.assertTrue(self._head_is_upstream())
        with open(os.path.join(self.author, "mailing/c.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), draft)
        self.assertEqual(count_unpromoted(self.author), "1")

    def test_promoted_deletion_syncs(self):
        os.remove(os.path.join(self.author, "mailing/a.md"))
        git(self.colleague, "rm", "-q", "mailing/a.md")
        git(self.colleague, "commit", "-qm", "retrait")
        git(self.colleague, "push", "-q", "origin", "main")
        out = self._start()
        self.assertTrue(self._head_is_upstream())
        self.assertNotIn("/doctor", out)



class PlanProposalTest(unittest.TestCase):
    """Première session dans un projet sans mémoire d'équipe : proposer /memory-plan, une fois."""

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.home = os.path.realpath(self._t.name)
        self.ws = self.repo(os.path.join(self.home, "projets", "ws"), "git@h.ex:deployment/ws.git")
        self.rib = self.repo(os.path.join(self.ws, "apis", "commun", "rib", "v1"), "git@h.ex:dev/commun/api/rib.git")
        self.tdb = self.repo(os.path.join(self.ws, "apis", "commun", "tdb", "v1"), "git@h.ex:dev/commun/api/tdb.git")

    def tearDown(self):
        self._t.cleanup()

    def repo(self, path, remote):
        os.makedirs(path, exist_ok=True)
        subprocess.run(["git", "init", "-q", path], check=True)
        subprocess.run(["git", "-C", path, "remote", "add", "origin", remote], check=True)
        return path

    def hook(self, project):
        env = dict(os.environ, HOME=self.home, CLAUDE_PROJECT_DIR=project,
                   SM_CONFIG_DIR=os.path.join(self.home, ".config", "shared-memory"),
                   SM_REGISTRY=os.path.join(self.home, ".config", "shared-memory", "registry.json"))
        env.pop("SHARED_MEMORY_SYSTEM_MESSAGE", None)
        r = subprocess.run([BASH, HOOK, "start"], input="", capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0)
        return r.stdout

    def defer(self, root):
        env = dict(os.environ, HOME=self.home, SM_CONFIG_DIR=os.path.join(self.home, ".config", "shared-memory"))
        subprocess.run(["python3", os.path.join(os.path.dirname(HOOK), "sm_paths.py"), "reporter", root],
                       check=True, env=env)

    def test_invalid_declaration_points_to_doctor(self):
        with open(os.path.join(self.ws, ".shared-memory.json"), "w", encoding="utf-8") as f:
            f.write("{pas du json")
        out = self.hook(self.rib)
        self.assertIn("/memory-doctor", out)
        self.assertNotIn("/memory-plan pour une proposition", out)

    def test_reporter_command_is_shell_quoted(self):
        bizarre = self.repo(os.path.join(self.home, 'pro"jet $(echo x)'), "git@h.ex:g/p.git")
        out = self.hook(bizarre)
        ligne = next(l for l in out.splitlines() if "reporter" in l)
        cmd = ligne.split("lance : ", 1)[1].split(" (la question", 1)[0]
        r = subprocess.run([BASH, "-c", "printf '%s\\n' " + cmd.split(" reporter ", 1)[1]],
                           capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), bizarre)

    def test_pending_draft_mentioned_instead_of_proposal(self):
        cfg = os.path.join(self.home, ".config", "shared-memory", "brouillons")
        os.makedirs(cfg)
        slug = "".join(ch if ch.isalnum() else "-" for ch in self.ws)
        with open(os.path.join(cfg, slug + ".json"), "w", encoding="utf-8") as f:
            json.dump({"vaults": [{"nom": "ws-memory", "url": ""}]}, f)
        out = self.hook(self.rib)
        self.assertIn("Découpage en attente des URL des vaults", out)
        self.assertIn("/memory-plan", out)

    def test_proposal_shown_when_nothing_declared(self):
        out = self.hook(self.rib)
        self.assertIn("`[shared-memory]` Pas encore de mémoire d'équipe pour ce projet (~/projets/ws). "
                      "Lance /memory-plan pour une proposition de découpage, ou réponds « plus tard ».", out)
        self.assertIn("reporter", out)                       # Claude sait comment noter « plus tard »

    def test_silent_after_defer(self):
        self.defer(self.ws)
        self.assertNotIn("/memory-plan", self.hook(self.rib))

    def test_defer_covers_whole_root(self):
        self.defer(self.ws)
        self.assertNotIn("/memory-plan", self.hook(self.tdb))

    def test_silent_for_excluded_repo(self):
        with open(os.path.join(self.ws, ".shared-memory.json"), "w") as f:
            json.dump({"vaults": [{"url": "U1", "dossiers": ["apis/commun/tdb"]}],
                       "exclus": ["apis/commun/rib"]}, f)
        self.assertEqual(self.hook(self.rib).strip(), "")

    def test_declared_repo_keeps_current_behaviour(self):
        with open(os.path.join(self.ws, ".shared-memory.json"), "w") as f:
            json.dump({"vaults": [{"url": "U1", "defaut": True, "dossiers": []}]}, f)
        out = self.hook(self.rib)
        self.assertIn("pas encore clonée sur ce poste", out)
        self.assertNotIn("/memory-plan", out)

    def test_not_a_git_repo_stays_silent(self):
        plain = os.path.join(self.home, "notes")
        os.makedirs(plain)
        self.assertEqual(self.hook(plain).strip(), "")

    def test_hook_stays_fast(self):
        for i in range(40):
            self.repo(os.path.join(self.ws, "apis", "x%d" % i), "git@h.ex:dev/x/api/x%d.git" % i)
        t0 = time.time()
        self.hook(self.rib)
        self.assertLess(time.time() - t0, 3)


if __name__ == "__main__":
    unittest.main()
