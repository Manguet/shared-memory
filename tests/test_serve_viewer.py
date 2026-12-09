import importlib.util
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import HTTPServer
from pathlib import Path


def _token_of(base_get):
    """Extrait le jeton CSRF injecté dans la page (DATA.token)."""
    html = base_get
    data = json.loads(html[html.index("<x>") + 3: html.index("</x>")])
    return data.get("token")


def write_req(port, method, path, body=None, token="SKIP"):
    url = "http://127.0.0.1:%d%s" % (port, path)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token != "SKIP":
        req.add_header("X-SM-Token", token)
    return urllib.request.urlopen(req)

HERE = os.path.dirname(__file__)
SPEC = importlib.util.spec_from_file_location(
    "serve_viewer", os.path.join(HERE, "..", "scripts", "serve-viewer.py"))
sv = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sv)


def _restore_home(old):
    if old is None:
        os.environ.pop("HOME", None)
    else:
        os.environ["HOME"] = old


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


class ServerTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self._old_home = os.environ.get("HOME")
        os.environ["HOME"] = os.path.join(self.root, "home")   # le journal ne sort pas du test
        self.vault = os.path.join(self.root, "vault")
        write(os.path.join(self.vault, "mailing", "audit.md"),
              "---\nname: audit\ndescription: desc audit\nmetadata:\n  type: project\n---\nle corps secret du fait")
        self.tmpl = os.path.join(self.root, "tmpl.html")
        write(self.tmpl, "<x>/*__DATA__*/</x>")
        self.httpd = HTTPServer(("127.0.0.1", 0), sv.make_handler(self.vault, self.tmpl))
        self.port = self.httpd.server_address[1]
        self.t = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.t.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        _restore_home(self._old_home)
        self._tmp.cleanup()

    def get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}") as r:
            return r.status, r.read().decode("utf-8")


class IndexRouteTest(ServerTestBase):
    def test_root_injects_only_vaults_and_token(self):
        """Le front ne lit que vaults et token : ni faits, ni carte, ni corps dans la page."""
        status, html = self.get("/")
        self.assertEqual(status, 200)
        data = json.loads(html[html.index("<x>") + 3: html.index("</x>")])
        self.assertEqual(set(data), {"vaults", "token"})
        self.assertNotIn("le corps secret du fait", html)
        self.assertNotIn("desc audit", html)

    def test_facts_metadata_come_from_api(self):
        status, body = self.get("/api/faits")
        self.assertEqual(status, 200)
        faits = json.loads(body)
        self.assertEqual(faits[0]["name"], "audit")
        self.assertEqual(faits[0]["path"], ["mailing"])
        self.assertNotIn("body", faits[0])


class FactRouteTest(ServerTestBase):
    def test_fact_returns_body(self):
        status, body = self.get("/fact?f=mailing/audit.md")
        self.assertEqual(status, 200)
        self.assertIn("le corps secret du fait", body)

    def test_fact_rejects_traversal(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.get("/fact?f=../../../../etc/passwd")
        self.assertEqual(cm.exception.code, 404)

    def test_fact_missing_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.get("/fact?f=mailing/nope.md")
        self.assertEqual(cm.exception.code, 404)


class SearchRouteTest(ServerTestBase):
    def test_search_matches_body(self):
        status, payload = self.get("/search?q=corps%20secret")
        self.assertEqual(status, 200)
        res = json.loads(payload)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["name"], "audit")
        self.assertNotIn("body", res[0])

    def test_search_no_match_is_empty(self):
        status, payload = self.get("/search?q=zzzznotfound")
        self.assertEqual(json.loads(payload), [])

    def test_search_returns_local_flag(self):
        sv.create_fact(self.vault, {"name": "locflag", "description": "fait local recherchable",
                                    "type": "project", "domain": "mailing", "local": True,
                                    "body": "contenu zzlocalzz unique"})
        status, payload = self.get("/search?q=zzlocalzz")
        self.assertEqual(status, 200)
        res = json.loads(payload)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["name"], "locflag")
        self.assertIs(res[0]["local"], True)
        # le fait non-local du baseline expose local: False
        status, payload = self.get("/search?q=corps%20secret")
        self.assertIs(json.loads(payload)[0]["local"], False)


class CreateTest(ServerTestBase):
    def _token(self):
        _, html = self.get("/")
        return _token_of(html)

    def test_get_injects_token(self):
        self.assertTrue(self._token())

    def test_create_without_token_is_403(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            write_req(self.port, "POST", "/api/fact",
                      {"name": "x", "type": "project", "description": "d", "body": "b", "domain": "mailing"})
        self.assertEqual(cm.exception.code, 403)

    def test_create_writes_fact_and_index(self):
        r = write_req(self.port, "POST", "/api/fact",
                      {"name": "relance", "type": "project", "description": "relance 72h",
                       "body": "corps", "domain": "mailing"}, token=self._token())
        self.assertEqual(r.status, 200)
        self.assertTrue(os.path.isfile(os.path.join(self.vault, "mailing", "relance.md")))
        self.assertIn("relance", Path(os.path.join(self.vault, "index", "mailing.md")).read_text(encoding="utf-8"))

    def test_create_personal_goes_to_root_not_indexed(self):
        write_req(self.port, "POST", "/api/fact",
                  {"name": "note-perso", "type": "user", "description": "d", "body": "b", "domain": "mailing"},
                  token=self._token())
        self.assertTrue(os.path.isfile(os.path.join(self.vault, "note-perso.md")))
        self.assertFalse(os.path.isfile(os.path.join(self.vault, "mailing", "note-perso.md")))

    def test_create_feedback_keeps_its_domain(self):
        write_req(self.port, "POST", "/api/fact",
                  {"name": "tables-prefixees", "type": "feedback", "description": "d", "body": "b",
                   "domain": "conventions"}, token=self._token())
        self.assertTrue(os.path.isfile(os.path.join(self.vault, "conventions", "tables-prefixees.md")))

    def test_create_invalid_slug_is_400(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            write_req(self.port, "POST", "/api/fact",
                      {"name": "Pas Valide", "type": "project", "description": "d", "body": "b", "domain": "mailing"},
                      token=self._token())
        self.assertEqual(cm.exception.code, 400)

    def test_create_in_subdomain_stays(self):
        r = write_req(self.port, "POST", "/api/fact",
                      {"name": "relances", "type": "project", "description": "relances paniers",
                       "body": "corps", "domain": "mailing/transactionnel"}, token=self._token())
        self.assertEqual(r.status, 200)
        self.assertTrue(os.path.isfile(
            os.path.join(self.vault, "mailing", "transactionnel", "relances.md")))

    def test_create_invalid_domain_is_400(self):
        for bad in ("mailing/Pas-Bon", "mailing//x", "mailing/../x", "mailing/part-01"):
            with self.assertRaises(urllib.error.HTTPError) as cm:
                write_req(self.port, "POST", "/api/fact",
                          {"name": "x", "type": "project", "description": "d", "body": "b", "domain": bad},
                          token=self._token())
            self.assertEqual(cm.exception.code, 400, "domaine accepté à tort : %s" % bad)

    def test_create_duplicate_is_400(self):
        body = {"name": "audit", "type": "project", "description": "d", "body": "b", "domain": "mailing"}
        with self.assertRaises(urllib.error.HTTPError) as cm:
            write_req(self.port, "POST", "/api/fact", body, token=self._token())
        self.assertEqual(cm.exception.code, 400)


class UpdateTest(ServerTestBase):
    def _token(self):
        _, html = self.get("/"); return _token_of(html)

    def test_update_changes_fields(self):
        write_req(self.port, "PUT", "/api/fact?f=mailing/audit.md",
                  {"name": "audit", "type": "reference", "description": "maj", "body": "neuf", "domain": "mailing"},
                  token=self._token())
        txt = Path(os.path.join(self.vault, "mailing", "audit.md")).read_text(encoding="utf-8")
        self.assertIn("type: reference", txt)
        self.assertIn("neuf", txt)

    def test_update_rename_moves_file(self):
        write_req(self.port, "PUT", "/api/fact?f=mailing/audit.md",
                  {"name": "audit-2", "type": "project", "description": "d", "body": "b", "domain": "mailing"},
                  token=self._token())
        self.assertFalse(os.path.isfile(os.path.join(self.vault, "mailing", "audit.md")))
        self.assertTrue(os.path.isfile(os.path.join(self.vault, "mailing", "audit-2.md")))

    def test_update_change_domain_relocates(self):
        write_req(self.port, "PUT", "/api/fact?f=mailing/audit.md",
                  {"name": "audit", "type": "project", "description": "d", "body": "b", "domain": "ui"},
                  token=self._token())
        self.assertFalse(os.path.isfile(os.path.join(self.vault, "mailing", "audit.md")))
        self.assertTrue(os.path.isfile(os.path.join(self.vault, "ui", "audit.md")))

    def test_update_missing_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            write_req(self.port, "PUT", "/api/fact?f=mailing/nope.md",
                      {"name": "nope", "type": "project", "description": "d", "body": "b", "domain": "mailing"},
                      token=self._token())
        self.assertEqual(cm.exception.code, 404)


class DeleteTest(ServerTestBase):
    def _token(self):
        _, html = self.get("/"); return _token_of(html)

    def test_delete_removes_fact(self):
        write_req(self.port, "DELETE", "/api/fact?f=mailing/audit.md", token=self._token())
        self.assertFalse(os.path.isfile(os.path.join(self.vault, "mailing", "audit.md")))

    def test_delete_missing_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            write_req(self.port, "DELETE", "/api/fact?f=mailing/nope.md", token=self._token())
        self.assertEqual(cm.exception.code, 404)

    def test_delete_traversal_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            write_req(self.port, "DELETE", "/api/fact?f=../../../etc/passwd", token=self._token())
        self.assertEqual(cm.exception.code, 404)


class GitDirTest(ServerTestBase):
    """Le dossier .git du vault n'est jamais lu, modifié ni supprimé par la vue."""

    def setUp(self):
        super().setUp()
        self.piege = os.path.join(self.vault, ".git", "notes.md")
        write(self.piege, "---\nname: notes\ndescription: d\nmetadata:\n  type: project\n---\ninterne")

    def _token(self):
        _, html = self.get("/"); return _token_of(html)

    def test_fact_route_refuses_git_dir(self):
        for f in (".git/notes.md", "mailing/../.git/notes.md"):
            with self.assertRaises(urllib.error.HTTPError) as cm:
                self.get("/fact?f=" + f)
            self.assertEqual(cm.exception.code, 404, f)

    def test_delete_refuses_git_dir(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            write_req(self.port, "DELETE", "/api/fact?f=.git/notes.md", token=self._token())
        self.assertEqual(cm.exception.code, 404)
        self.assertTrue(os.path.isfile(self.piege))

    def test_update_refuses_git_dir(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            write_req(self.port, "PUT", "/api/fact?f=.git/notes.md",
                      {"name": "notes", "type": "project", "description": "d", "body": "x",
                       "domain": "mailing"}, token=self._token())
        self.assertEqual(cm.exception.code, 404)
        self.assertTrue(os.path.isfile(self.piege))


class RenameDomainTest(ServerTestBase):
    def _token(self):
        _, html = self.get("/"); return _token_of(html)

    def test_rename_moves_folder(self):
        write_req(self.port, "POST", "/api/rename-domain", {"old": "mailing", "new": "emailing"},
                  token=self._token())
        self.assertFalse(os.path.isdir(os.path.join(self.vault, "mailing")))
        self.assertTrue(os.path.isfile(os.path.join(self.vault, "emailing", "audit.md")))

    def test_rename_patches_memory(self):
        with open(os.path.join(self.vault, "MEMORY.md"), "w", encoding="utf-8") as f:
            f.write("# Carte\n\n## Domaines\n- **mailing** (1) → `index/mailing.md` : emails\n")
        write_req(self.port, "POST", "/api/rename-domain", {"old": "mailing", "new": "emailing"},
                  token=self._token())
        mem = Path(os.path.join(self.vault, "MEMORY.md")).read_text(encoding="utf-8")
        self.assertIn("index/emailing.md", mem)
        self.assertNotIn("index/mailing.md", mem)

    def test_rename_to_existing_is_400(self):
        os.makedirs(os.path.join(self.vault, "ui"), exist_ok=True)
        with self.assertRaises(urllib.error.HTTPError) as cm:
            write_req(self.port, "POST", "/api/rename-domain", {"old": "mailing", "new": "ui"},
                      token=self._token())
        self.assertEqual(cm.exception.code, 400)

    def test_rename_missing_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            write_req(self.port, "POST", "/api/rename-domain", {"old": "nope", "new": "x"},
                      token=self._token())
        self.assertEqual(cm.exception.code, 404)


class HardeningTest(ServerTestBase):
    def _token(self):
        _, html = self.get("/"); return _token_of(html)

    def test_description_newline_is_flattened(self):
        write_req(self.port, "POST", "/api/fact",
                  {"name": "nl", "type": "project", "description": "ligne1\nligne2", "body": "corps", "domain": "mailing"},
                  token=self._token())
        fm = Path(os.path.join(self.vault, "mailing", "nl.md")).read_text(encoding="utf-8").split("---")[1]
        self.assertIn("description: ligne1 ligne2", fm)
        self.assertNotIn("ligne1\nligne2", fm)

    def test_rename_domain_preserves_prose(self):
        with open(os.path.join(self.vault, "MEMORY.md"), "w", encoding="utf-8") as f:
            f.write("# Carte\n\n## Domaines\n- **mailing** (1) → `index/mailing.md`\n\n"
                    "## Notes\n- La stratégie **mailing** est centrale.\n")
        write_req(self.port, "POST", "/api/rename-domain", {"old": "mailing", "new": "emailing"}, token=self._token())
        mem = Path(os.path.join(self.vault, "MEMORY.md")).read_text(encoding="utf-8")
        self.assertIn("`index/emailing.md`", mem)
        self.assertIn("La stratégie **mailing** est centrale.", mem)


import datetime as _dt


class ReviewedStampTest(ServerTestBase):
    def _token(self):
        _, html = self.get("/"); return _token_of(html)

    def test_create_stamps_reviewed_today(self):
        write_req(self.port, "POST", "/api/fact",
                  {"name": "r", "type": "project", "description": "d", "body": "b", "domain": "mailing"},
                  token=self._token())
        txt = Path(os.path.join(self.vault, "mailing", "r.md")).read_text(encoding="utf-8")
        self.assertIn("reviewed: %s" % _dt.date.today().isoformat(), txt)

    def _avec_date(self, reviewed):
        ligne = "  reviewed: %s\n" % reviewed if reviewed is not None else ""
        write(os.path.join(self.vault, "mailing", "audit.md"),
              "---\nname: audit\ndescription: d\nmetadata:\n  type: project\n%s---\ncorps\n" % ligne)

    def _put(self, **extra):
        corps = {"name": "audit", "type": "project", "description": "d", "body": "b",
                 "domain": "mailing"}
        corps.update(extra)
        write_req(self.port, "PUT", "/api/fact?f=mailing/audit.md", corps, token=self._token())
        dom = corps["domain"]
        return Path(os.path.join(self.vault, dom, "audit.md")).read_text(encoding="utf-8")

    def test_update_restamps_reviewed_today_only_when_verified(self):
        self._avec_date("2020-01-01")
        txt = self._put(verifie=True)
        self.assertIn("reviewed: %s" % _dt.date.today().isoformat(), txt)

    def test_update_keeps_original_reviewed_by_default(self):
        self._avec_date("2020-01-01")
        txt = self._put()
        self.assertIn("reviewed: 2020-01-01", txt)
        self.assertNotIn(_dt.date.today().isoformat(), txt)

    def test_update_verifie_must_be_true_boolean(self):
        self._avec_date("2020-01-01")
        self.assertIn("reviewed: 2020-01-01", self._put(verifie="oui"))

    def test_move_keeps_original_reviewed(self):
        self._avec_date("2020-01-01")
        txt = self._put(domain="outillage")
        self.assertIn("reviewed: 2020-01-01", txt)
        self.assertFalse(os.path.exists(os.path.join(self.vault, "mailing", "audit.md")))

    def test_update_never_reviewed_stays_never_reviewed(self):
        self._avec_date(None)
        self.assertNotIn("reviewed:", self._put())

    def test_update_invalid_original_date_not_kept_nor_restamped(self):
        for mauvaise in ("hier", "2020-13-45", "2020-01-01T10:00"):
            self._avec_date(mauvaise)
            txt = self._put()
            self.assertNotIn("reviewed:", txt, mauvaise)


class SimilarEndpointTest(ServerTestBase):
    def _fake(self):
        return lambda texts: [[1.0, 0.0] if "grp1" in t else [0.0, 1.0] for t in texts]

    def test_similar_returns_near_dup(self):
        write(os.path.join(self.vault, "mailing", "x.md"),
              "---\nname: x\ndescription: grp1 alpha\nmetadata:\n  type: project\n---\ncorps")
        orig = sv.embed.load_fastembed_embed_fn
        sv.embed.load_fastembed_embed_fn = self._fake
        try:
            r = write_req(self.port, "POST", "/api/similar",
                          {"name": "y", "description": "grp1 beta", "body": "z"})
            res = json.loads(r.read().decode("utf-8"))
        finally:
            sv.embed.load_fastembed_embed_fn = orig
        self.assertFalse(res["vector_inactive"])
        self.assertIn("mailing/x.md", [s["file"] for s in res["similar"]])

    def test_similar_inactive_without_fastembed(self):
        orig = sv.embed.load_fastembed_embed_fn
        sv.embed.load_fastembed_embed_fn = lambda: None
        try:
            r = write_req(self.port, "POST", "/api/similar",
                          {"name": "y", "description": "d", "body": "z"})
            res = json.loads(r.read().decode("utf-8"))
        finally:
            sv.embed.load_fastembed_embed_fn = orig
        self.assertTrue(res["vector_inactive"])


class LocalFlagTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vault = os.path.join(self._tmp.name, "vault")
        os.makedirs(self.vault)
        self._old_home = os.environ.get("HOME")
        os.environ["HOME"] = os.path.join(self._tmp.name, "home")

    def tearDown(self):
        _restore_home(self._old_home)
        self._tmp.cleanup()

    def test_create_local_writes_flag(self):
        sv.create_fact(self.vault, {"name": "loc", "description": "fait local du viewer",
                                    "type": "project", "domain": "mailing", "local": True, "body": "x"})
        with open(os.path.join(self.vault, "mailing", "loc.md"), encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("local: true", txt)

    def test_create_without_local_has_no_flag(self):
        sv.create_fact(self.vault, {"name": "norm", "description": "fait normal du viewer",
                                    "type": "project", "domain": "mailing", "body": "x"})
        with open(os.path.join(self.vault, "mailing", "norm.md"), encoding="utf-8") as f:
            txt = f.read()
        self.assertNotIn("local:", txt)

    def test_local_fact_absent_from_index(self):
        sv.create_fact(self.vault, {"name": "loc2", "description": "local hors index",
                                    "type": "project", "domain": "mailing", "local": True, "body": "x"})
        sv.create_fact(self.vault, {"name": "pub", "description": "partage donc indexe",
                                    "type": "project", "domain": "mailing", "body": "x"})
        idx_path = os.path.join(self.vault, "index", "mailing.md")
        self.assertTrue(os.path.isfile(idx_path), "l'index mailing doit exister après création de pub")
        with open(idx_path, encoding="utf-8") as fh:
            idx = fh.read()
        self.assertIn("pub", idx)
        self.assertNotIn("loc2", idx)

    def test_create_local_false_string_no_flag(self):
        sv.create_fact(self.vault, {"name": "ff", "description": "chaine false explicite",
                                    "type": "project", "domain": "mailing", "local": "false", "body": "x"})
        with open(os.path.join(self.vault, "mailing", "ff.md"), encoding="utf-8") as f:
            txt = f.read()
        self.assertNotIn("local:", txt)


class HostHeaderTest(ServerTestBase):
    """Anti DNS rebinding : un domaine tiers résolu vers 127.0.0.1 garde son nom dans Host."""

    def _req(self, method, path, host, token="SKIP", body=None):
        url = "http://127.0.0.1:%d%s" % (self.port, path)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Host", host)
        if token != "SKIP":
            req.add_header("X-SM-Token", token)
        return urllib.request.urlopen(req)

    def test_foreign_host_cannot_read_index_or_token(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self._req("GET", "/", "attaquant.example:%d" % self.port)
        self.assertEqual(cm.exception.code, 403)

    def test_foreign_host_cannot_read_fact(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self._req("GET", "/fact?f=mailing/audit.md", "attaquant.example:%d" % self.port)
        self.assertEqual(cm.exception.code, 403)

    def test_foreign_host_cannot_write_even_with_token(self):
        _, html = self.get("/")
        token = _token_of(html)
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self._req("DELETE", "/api/fact?f=mailing/audit.md",
                      "attaquant.example:%d" % self.port, token=token)
        self.assertEqual(cm.exception.code, 403)
        self.assertTrue(os.path.exists(os.path.join(self.vault, "mailing", "audit.md")))

    def test_foreign_host_cannot_call_similar(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self._req("POST", "/api/similar", "attaquant.example:%d" % self.port, body={"name": "x"})
        self.assertEqual(cm.exception.code, 403)

    def test_other_port_is_refused(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self._req("GET", "/", "127.0.0.1:%d" % (self.port + 1))
        self.assertEqual(cm.exception.code, 403)

    def test_localhost_name_is_accepted(self):
        with self._req("GET", "/", "localhost:%d" % self.port) as r:
            self.assertEqual(r.status, 200)



# --- Tâche 6 : multi-vaults, fichiers statiques, routes d'état et d'action ---------------

import subprocess  # noqa: E402


def _git(cwd, *args):
    subprocess.run(["git", "-C", cwd] + list(args), check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                            GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))


FACT_MD = "---\nname: %s\ndescription: desc %s\nmetadata:\n  type: project\n  reviewed: 2026-01-01\n---\ncorps\n"


class MultiVaultBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self._tmp.name)
        self._old_home = os.environ.get("HOME")
        os.environ["HOME"] = os.path.join(self.root, "home")
        os.makedirs(os.environ["HOME"])
        self.v0 = os.path.join(self.root, "vault-un")
        self.v1 = os.path.join(self.root, "vault-deux")
        write(os.path.join(self.v0, "mailing", "alpha.md"), FACT_MD % ("alpha", "alpha"))
        write(os.path.join(self.v1, "outillage", "beta.md"), FACT_MD % ("beta", "beta"))
        for v in (self.v0, self.v1):
            subprocess.run(["git", "init", "-q", v], check=True, capture_output=True)
            _git(v, "add", "-A")
            _git(v, "commit", "-q", "-m", "init")
        self.assets = os.path.join(self.root, "assets")
        write(os.path.join(self.assets, "vue.js"), "var a = 1;")
        write(os.path.join(self.assets, "vue.css"), "body{}")
        write(os.path.join(self.assets, "notes.txt"), "pas servi")
        self.tmpl = os.path.join(self.root, "tmpl.html")
        write(self.tmpl, "<x>/*__DATA__*/</x>")
        self.vaults = [
            {"nom": "un", "url": "git@h:un.git", "clone": self.v0, "depots": []},
            {"nom": "deux", "url": "git@h:deux.git", "clone": self.v1, "depots": []},
        ]
        self.httpd = HTTPServer(("127.0.0.1", 0),
                                sv.make_handler(self.vaults, self.tmpl, self.assets))
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        if self._old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._old_home
        self._tmp.cleanup()

    def raw(self, path, method="GET", body=None, token=None, host=None):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), method=method,
                                     data=json.dumps(body).encode() if body is not None else None)
        if token:
            req.add_header("X-SM-Token", token)
        if host:
            req.add_header("Host", host)
        try:
            r = urllib.request.urlopen(req)
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type"), e.read().decode("utf-8")
        return r.status, r.headers.get("Content-Type"), r.read().decode("utf-8")

    def data(self):
        _, _, html = self.raw("/")
        return json.loads(html[html.index("<x>") + 3: html.index("</x>")])


class MultiVaultTest(MultiVaultBase):
    def test_vault_selector_data_injected(self):
        d = self.data()
        self.assertEqual([v["nom"] for v in d["vaults"]], ["un", "deux"])
        for v in d["vaults"]:
            self.assertEqual(set(v), {"nom", "url"})
        self.assertNotIn(self.v1, json.dumps(d["vaults"]))
        self.assertEqual(set(d), {"vaults", "token"})
        self.assertTrue(d["token"])

    def test_v_param_switches_vault(self):
        _, _, b0 = self.raw("/api/faits")
        _, _, b1 = self.raw("/api/faits?v=1")
        self.assertEqual([f["name"] for f in json.loads(b0)], ["alpha"])
        self.assertEqual([f["name"] for f in json.loads(b1)], ["beta"])
        s, _, body = self.raw("/fact?f=outillage/beta.md&v=1")
        self.assertEqual((s, body.strip()), (200, "corps"))

    def test_unknown_v_is_404(self):
        for v in ("9", "-1", "abc", ""):
            s, ct, _ = self.raw("/api/faits?v=" + v)
            self.assertEqual(s, 404, v)
            self.assertIn("application/json", ct)

    def test_static_serves_whitelisted_file(self):
        s, ct, body = self.raw("/assets/vue.js")
        self.assertEqual(s, 200)
        self.assertTrue(ct.startswith("text/javascript") or ct.startswith("application/javascript"))
        self.assertEqual(body, "var a = 1;")
        s, ct, _ = self.raw("/assets/vue.css")
        self.assertEqual((s, ct.split(";")[0]), (200, "text/css"))
        self.assertEqual(self.raw("/assets/notes.txt")[0], 404)

    def test_static_rejects_traversal(self):
        for p in ("/assets/../scripts/lib.sh", "/assets/%2e%2e/x", "/assets/absent.js",
                  "/assets/..%2fvue.js", "/assets/sub/vue.js"):
            self.assertEqual(self.raw(p)[0], 404, p)

    def test_static_requires_local_host(self):
        self.assertEqual(self.raw("/assets/vue.js", host="evil.example:80")[0], 403)

    def test_action_without_token_is_403(self):
        s, _, _ = self.raw("/api/action/revu?v=0", "POST", {"file": "mailing/alpha.md"})
        self.assertEqual(s, 403)
        s, _, _ = self.raw("/api/action/revu?v=0", "POST", {"file": "mailing/alpha.md"},
                           token="faux")
        self.assertEqual(s, 403)

    def test_action_conflict_is_409(self):
        home = os.environ["HOME"]
        copie = os.path.join(home, ".shared-memory", "conflits", "vault-un", "2026-12-01",
                             "mailing", "alpha.md")
        write(copie, FACT_MD % ("alpha", "ma version"))
        write(os.path.join(self.v0, "mailing", "alpha.md"), FACT_MD % ("alpha", "plus recent"))
        tok = self.data()["token"]
        s, ct, body = self.raw("/api/action/garder-mienne?v=0", "POST",
                               {"file": "mailing/alpha.md"}, token=tok)
        self.assertEqual(s, 409)
        self.assertIn("application/json", ct)
        self.assertIn("plus recent", Path(self.v0, "mailing", "alpha.md").read_text())
        s, _, _ = self.raw("/api/action/garder-mienne?v=0", "POST",
                           {"file": "mailing/alpha.md", "ecraser": True}, token=tok)
        self.assertEqual(s, 200)
        # comparer : plus de copie mise de côté, 404
        self.assertEqual(self.raw("/api/comparer?v=0&f=mailing/alpha.md")[0], 404)

    def test_resume_route_shape(self):
        s, ct, body = self.raw("/api/resume?v=1")
        self.assertEqual(s, 200)
        self.assertIn("application/json", ct)
        self.assertNotIn(self.v1, body)
        self.assertNotIn(self.root, body)
        for route in ("activite", "propositions", "brouillons", "a-reverifier"):
            s, ct, body = self.raw("/api/%s?v=1" % route)
            self.assertEqual(s, 200, route)
            self.assertIn("application/json", ct)
            self.assertNotIn(self.root, body)
        rev = json.loads(self.raw("/api/a-reverifier?v=0")[2])
        self.assertEqual(set(rev), {"perimes", "code_disparu", "seuil_jours"})
        self.assertEqual([f["name"] for f in rev["perimes"]], ["alpha"])

    def test_existing_crud_writes_journal(self):
        tok = self.data()["token"]
        s, _, _ = self.raw("/api/fact?v=1", "POST",
                           {"name": "gamma", "type": "project", "domain": "outillage",
                            "description": "d", "body": "b"}, token=tok)
        self.assertEqual(s, 200)
        s, _, body = self.raw("/api/activite?v=1")
        entrees = json.loads(body)
        self.assertTrue(any(e.get("type") == "FAIT" and "outillage/gamma.md" in e["message"]
                            for e in entrees), body)
        s, _, _ = self.raw("/api/activite?v=0")
        self.assertFalse(any(e.get("type") == "FAIT" for e in json.loads(self.raw("/api/activite?v=0")[2])))

    def test_static_and_api_never_return_html_of_fact(self):
        write(os.path.join(self.v0, "mailing", "<script>x.md"), FACT_MD % ("x", "x"))
        for route in ("faits", "resume", "activite", "propositions", "brouillons", "a-reverifier"):
            s, ct, body = self.raw("/api/%s?v=0" % route)
            self.assertEqual(s, 200, route)
            self.assertIn("application/json", ct, route)
            self.assertFalse(body.lstrip().startswith("<"), route)
        s, ct, _ = self.raw("/api/comparer?v=0&f=%3Cscript%3Ex.md")
        self.assertEqual(s, 404)
        self.assertIn("application/json", ct)
        s, ct, _ = self.raw("/assets/%3Cscript%3E.js")
        self.assertEqual(s, 404)


class ProjetTemplateTest(unittest.TestCase):
    def test_project_mode_template_is_index_html(self):
        self.assertEqual(sv.projet_template("/x/assets/viewer"), "/x/assets/viewer/index.html")


class SansCheminTest(MultiVaultBase):
    def _tok(self):
        return self.data()["token"]

    def test_brouillons_has_no_absolute_path(self):
        copie = os.path.join(os.environ["HOME"], ".shared-memory", "conflits", "vault-un",
                             "2026-12-01", "mailing", "alpha.md")
        write(copie, FACT_MD % ("alpha", "ma version"))
        s, _, body = self.raw("/api/brouillons?v=0")
        self.assertEqual(s, 200)
        d = json.loads(body)
        self.assertEqual([m["file"] for m in d["mises_de_cote"]], ["mailing/alpha.md"])
        self.assertNotIn("copie", d["mises_de_cote"][0])
        self.assertNotIn(self.root, body)
        self.assertNotIn(os.environ["HOME"], body)

    def test_oserror_message_has_no_path(self):
        tok = self._tok()
        orig = sv.reshard.reshard

        def boom(v):
            raise OSError(13, "Permission denied", os.path.join(v, "secret.md"))
        sv.reshard.reshard = boom
        try:
            s, _, body = self.raw("/api/fact?v=0", "POST",
                                  {"name": "nv", "type": "project", "domain": "mailing",
                                   "description": "d", "body": "b"}, token=tok)
        finally:
            sv.reshard.reshard = orig
        self.assertEqual(s, 400)
        self.assertNotIn(self.root, body)
        self.assertNotIn("secret.md", body)

    def test_journal_failure_does_not_fail_action(self):
        tok = self._tok()
        write(os.path.join(os.environ["HOME"], ".shared-memory"), "fichier, pas un dossier")
        s, _, _ = self.raw("/api/fact?v=0", "POST",
                           {"name": "nv", "type": "project", "domain": "mailing",
                            "description": "d", "body": "b"}, token=tok)
        self.assertEqual(s, 200)
        self.assertTrue(os.path.isfile(os.path.join(self.v0, "mailing", "nv.md")))

    def test_missing_template_is_clean_error(self):
        h = HTTPServer(("127.0.0.1", 0), sv.make_handler(
            self.vaults, os.path.join(self.root, "absent", "index.html"), self.assets))
        threading.Thread(target=h.serve_forever, daemon=True).start()
        try:
            req = urllib.request.Request("http://127.0.0.1:%d/" % h.server_address[1])
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(req)
            body = cm.exception.read().decode("utf-8")
            self.assertIn(cm.exception.code, (404, 500))
            self.assertNotIn(self.root, body)
            cm.exception.close()
        finally:
            h.shutdown()
            h.server_close()


class ActionJournalHttpTest(MultiVaultBase):
    def test_action_succeeds_when_journal_unwritable(self):
        d = os.path.join(os.environ["HOME"], ".shared-memory")
        os.makedirs(d, exist_ok=True)
        write(os.path.join(d, "journal"), "occupé")
        copie = os.path.join(d, "conflits", "vault-un", "2026-12-01", "mailing", "alpha.md")
        write(copie, FACT_MD % ("alpha", "ma version"))
        write(os.path.join(self.v0, "mailing", "alpha.md"), FACT_MD % ("alpha", "plus recent"))
        s, _, _ = self.raw("/api/action/garder-mienne?v=0", "POST",
                           {"file": "mailing/alpha.md", "ecraser": True}, token=self.data()["token"])
        self.assertEqual(s, 200)
        self.assertIn("ma version", Path(self.v0, "mailing", "alpha.md").read_text())


class DataInjectionTest(MultiVaultBase):
    def test_injected_data_cannot_close_the_script(self):
        """Une description hostile ne referme pas le <script> qui reçoit DATA dans index.html."""
        hostile = "</script><img src=x onerror=alert(1)>"
        write(os.path.join(self.v0, "mailing", "alpha.md"), FACT_MD % ("alpha", hostile))
        _, _, html = self.raw("/")
        self.assertNotIn("</script>", html)
        self.assertNotIn("<img", html)
        _, _, faits = self.raw("/api/faits?v=0")
        self.assertIn("desc " + hostile, [f["description"] for f in json.loads(faits)])


class DataSansCheminTest(MultiVaultBase):
    def test_root_body_does_not_leak_clone_path(self):
        _, _, html = self.raw("/")
        self.assertNotIn(self.v0, html)
        self.assertNotIn(self.v1, html)
        self.assertNotIn("vault-un", html)


class QualiteRouteTest(MultiVaultBase):
    def test_qualite_lists_lint_findings_without_absolute_path(self):
        """Constats du lint pour l'écran À revérifier : chemins relatifs, drapeau fixable."""
        write(os.path.join(self.v0, "mailing", "plat.md"),
              "---\nname: plat\ndescription: d\ntype: project\n---\ncorps\n")
        s, ct, body = self.raw("/api/qualite?v=0")
        self.assertEqual(s, 200)
        self.assertIn("application/json", ct)
        self.assertNotIn(self.root, body)
        constats = json.loads(body)
        plats = [c for c in constats if c["file"] == "mailing/plat.md"]
        self.assertTrue(plats, body)
        self.assertTrue(any(c["fixable"] for c in plats), body)
        for c in constats:
            self.assertEqual(set(c), {"file", "rule", "severity", "fixable", "message"})
        s, _, body = self.raw("/api/qualite?v=1")
        self.assertEqual(s, 200)
        self.assertNotIn("mailing/plat.md", body)      # chaque vault a ses propres constats


class FaitNonUtf8Test(MultiVaultBase):
    """Un fait en latin-1 ne coupe aucune route : il est lu avec remplacement."""

    def setUp(self):
        super().setUp()
        with open(os.path.join(self.v0, "mailing", "latin.md"), "wb") as f:
            f.write(b"---\nname: latin\ndescription: caf\xe9\nmetadata:\n  type: project\n"
                    b"  reviewed: 2020-01-01\n---\ncorps \xe9t\xe9 `src/A.php`\n")

    def test_routes_repondent_200(self):
        for route in ("/", "/api/faits", "/search?q=corps", "/api/a-reverifier", "/api/resume",
                      "/api/qualite", "/fact?f=mailing/latin.md"):
            s, _, body = self.raw(route)
            self.assertEqual(s, 200, route + " " + body[:200])
        _, _, body = self.raw("/api/faits")
        self.assertIn("latin", [f["name"] for f in json.loads(body)])

    def test_ecritures_repondent_200_sans_alterer_le_fait(self):
        p = os.path.join(self.v0, "mailing", "latin.md")
        token = self.data()["token"]
        s, _, body = self.raw("/api/fact", "POST", {"name": "neuf", "type": "project",
                                                    "description": "nouveau fait",
                                                    "body": "corps", "domain": "mailing"},
                              token=token)
        self.assertEqual(s, 200, body)
        s, _, body = self.raw("/api/action/revu", "POST", {"file": "mailing/latin.md"},
                              token=token)
        self.assertEqual(s, 200, body)
        with open(p, "rb") as f:
            apres = f.read()
        self.assertIn(b"corps \xe9t\xe9", apres)
        self.assertIn(b"caf\xe9", apres)
        self.assertNotIn(b"reviewed: 2020-01-01", apres)   # seule la date de revue a changé


class ErreurInterneTest(MultiVaultBase):
    """Une exception imprévue renvoie 500 « erreur interne », JSON sous /api/, sans chemin."""

    def _casser(self, nom):
        orig = getattr(sv.bv, nom)

        def boom(*a, **k):
            raise RuntimeError("boum " + self.root)
        setattr(sv.bv, nom, boom)
        self.addCleanup(setattr, sv.bv, nom, orig)

    def test_get_api_et_page(self):
        self._casser("collect_facts")
        for route, json_attendu in (("/api/faits", True), ("/search?q=a", False)):
            s, ct, body = self.raw(route)
            self.assertEqual(s, 500, route)
            self.assertIn("erreur interne", body)
            self.assertNotIn(self.root, body)
            self.assertEqual("application/json" in ct, json_attendu, route)

    def test_page(self):
        """GET / ne lit plus les faits : on casse l'encodage JSON de DATA."""
        racine = self.root

        class JsonCasse:
            @staticmethod
            def dumps(*a, **k):
                raise RuntimeError("boum " + racine)
        orig = sv.json
        sv.json = JsonCasse
        self.addCleanup(setattr, sv, "json", orig)
        s, ct, body = self.raw("/")
        self.assertEqual(s, 500)
        self.assertIn("erreur interne", body)
        self.assertNotIn(self.root, body)

    def test_post_put_delete(self):
        tok = self.data()["token"]
        self._casser("collect_facts")
        for methode, route, corps in (
                ("POST", "/api/fact", {"name": "nv", "type": "project", "domain": "mailing"}),
                ("PUT", "/api/fact?f=mailing/alpha.md",
                 {"name": "alpha", "type": "project", "domain": "mailing"}),
                ("DELETE", "/api/fact?f=mailing/alpha.md", None)):
            s, ct, body = self.raw(route, methode, corps, token=tok)
            self.assertEqual(s, 500, methode)
            self.assertIn("application/json", ct)
            self.assertEqual(json.loads(body), {"erreur": "erreur interne"})


class GarderSuppressionHttpTest(MultiVaultBase):
    def test_409_then_ecraser(self):
        tok = self.data()["token"]
        d = os.path.join(os.environ["HOME"], ".shared-memory", "conflits", "vault-un", "2026-12-01")
        write(os.path.join(d, "supprimes.txt"), "mailing/alpha.md\n")
        write(os.path.join(self.v0, "mailing", "alpha.md"), FACT_MD % ("alpha", "modifie ici"))
        s, ct, body = self.raw("/api/action/garder-suppression?v=0", "POST",
                               {"file": "mailing/alpha.md"}, token=tok)
        self.assertEqual(s, 409, body)
        self.assertIn("application/json", ct)
        self.assertTrue(os.path.isfile(os.path.join(self.v0, "mailing", "alpha.md")))
        s, _, _ = self.raw("/api/action/garder-suppression?v=0", "POST",
                           {"file": "mailing/alpha.md", "ecraser": True}, token=tok)
        self.assertEqual(s, 200)
        self.assertFalse(os.path.exists(os.path.join(self.v0, "mailing", "alpha.md")))


class MineursServeurTest(MultiVaultBase):
    def test_root_page_opens_with_invalid_v(self):
        # La page ne dépend pas du vault : un ?v= périmé ne doit pas donner une page 404.
        s, ct, body = self.raw("/?v=99")
        self.assertEqual(s, 200)
        self.assertIn("text/html", ct)

    def test_static_without_assets_dir_is_404(self):
        h = HTTPServer(("127.0.0.1", 0), sv.make_handler(self.vaults, self.tmpl, None))
        t = threading.Thread(target=h.serve_forever, daemon=True)
        t.start()
        try:
            port = h.server_address[1]
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen("http://127.0.0.1:%d/assets/app.js" % port)
            self.assertEqual(cm.exception.code, 404)
        finally:
            h.shutdown()
            h.server_close()

    def test_read_error_message_is_not_page_unavailable(self):
        orig = sv.bv.collect_facts

        def boom(*a, **k):
            raise PermissionError(13, "Permission denied")
        sv.bv.collect_facts = boom
        try:
            s, ct, body = self.raw("/api/faits?v=0")
        finally:
            sv.bv.collect_facts = orig
        self.assertEqual(s, 500)
        self.assertIn("application/json", ct)
        self.assertNotIn("page indisponible", body)

    def test_other_actions_over_http(self):
        tok = self.data()["token"]
        copie = os.path.join(os.environ["HOME"], ".shared-memory", "conflits", "vault-un",
                             "2026-12-01", "mailing", "alpha.md")
        write(copie, FACT_MD % ("alpha", "ma version"))
        s, _, body = self.raw("/api/action/garder-equipe?v=0", "POST", {"file": "mailing/alpha.md"},
                              token=tok)
        self.assertEqual(s, 200, body)
        self.assertFalse(os.path.exists(copie))
        s, _, body = self.raw("/api/action/revu?v=0", "POST", {"file": "mailing/alpha.md"},
                              token=tok)
        self.assertEqual(s, 200, body)
        s, _, body = self.raw("/api/action/corriger-lint?v=0", "POST", {}, token=tok)
        self.assertEqual(s, 200, body)
        self.assertIn("corriges", json.loads(body))


if __name__ == "__main__":
    unittest.main()
