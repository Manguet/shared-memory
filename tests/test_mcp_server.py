import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(__file__)
SPEC = importlib.util.spec_from_file_location(
    "mcp_server", os.path.join(HERE, "..", "scripts", "mcp-server.py"))
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def fake_runner(query, k):
    return {"results": [{"file": "d/a.md", "name": "a", "path": ["d"], "score": 0.5}],
            "vector_inactive": False, "echo": [query, k]}


class HandleRequestTest(unittest.TestCase):
    def test_initialize_echoes_protocol_and_serverinfo(self):
        req = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
               "params": {"protocolVersion": "2025-06-18"}}
        resp = M.handle_request(req, fake_runner)
        self.assertEqual(resp["id"], 1)
        self.assertEqual(resp["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(resp["result"]["serverInfo"]["name"], "shared-memory")
        self.assertIn("tools", resp["result"]["capabilities"])

    def test_initialized_notification_returns_none(self):
        self.assertIsNone(M.handle_request(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}, fake_runner))

    def test_tools_list_exposes_search_memory(self):
        resp = M.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, fake_runner)
        names = [t["name"] for t in resp["result"]["tools"]]
        self.assertEqual(names, ["search_memory"])
        self.assertIn("query", resp["result"]["tools"][0]["inputSchema"]["properties"])

    def test_tools_call_runs_search_and_wraps_text(self):
        req = {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
               "params": {"name": "search_memory", "arguments": {"query": "relance", "k": 5}}}
        resp = M.handle_request(req, fake_runner)
        payload = json.loads(resp["result"]["content"][0]["text"])
        self.assertEqual(payload["echo"], ["relance", 5])
        self.assertEqual(payload["results"][0]["file"], "d/a.md")
        self.assertNotIn("body", payload["results"][0])

    def test_unknown_tool_is_error(self):
        req = {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
               "params": {"name": "nope", "arguments": {}}}
        resp = M.handle_request(req, fake_runner)
        self.assertIn("error", resp)

    def test_unknown_method_is_error(self):
        resp = M.handle_request({"jsonrpc": "2.0", "id": 5, "method": "foo/bar"}, fake_runner)
        self.assertEqual(resp["error"]["code"], -32601)


class ContextTest(unittest.TestCase):
    def test_build_context_errors_when_vault_unresolved(self):
        with tempfile.TemporaryDirectory() as d:
            os.environ["SM_REGISTRY"] = os.path.join(d, "registry.json")  # absent
            os.environ["CLAUDE_PROJECT_DIR"] = "/no/such/project"
            try:
                ctx = M.build_context()
            finally:
                os.environ.pop("SM_REGISTRY", None)
                os.environ.pop("CLAUDE_PROJECT_DIR", None)
            self.assertIn("error", ctx)

    def test_run_search_grep_fallback_returns_pointers(self):
        orig = M.embed.load_fastembed_embed_fn
        M.embed.load_fastembed_embed_fn = lambda: None   # force le fallback grep (indép. de fastembed installé)
        try:
            with tempfile.TemporaryDirectory() as d:
                vault = os.path.join(d, "vault", "mailing")
                os.makedirs(vault)
                with open(os.path.join(vault, "a.md"), "w", encoding="utf-8") as f:
                    f.write("---\nname: relance-j3\ndescription: relance paniers 72h\n"
                            "metadata:\n  type: project\n---\ncorps relance")
                ctx = {"slug": "-t", "vault": os.path.join(d, "vault")}
                out = M.run_search(ctx, "relance", 8)
        finally:
            M.embed.load_fastembed_embed_fn = orig
        files = [r["file"] for r in out["results"]]
        self.assertIn(os.path.join("mailing", "a.md"), files)
        self.assertTrue(all("body" not in r for r in out["results"]))
        self.assertTrue(out["vector_inactive"])


class McpJsonTest(unittest.TestCase):
    def test_mcp_json_declares_server_with_plugin_root(self):
        path = os.path.join(HERE, "..", ".mcp.json")
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
        srv = cfg["mcpServers"]["shared-memory"]
        self.assertEqual(srv["command"], "bash")             # py.sh choisit python3/python/py
        self.assertTrue(srv["args"][0].endswith("scripts/py.sh"))
        self.assertTrue(any("${CLAUDE_PLUGIN_ROOT}" in a and a.endswith("mcp-server.py")
                            for a in srv["args"]))


class RobustnessTest(unittest.TestCase):
    def test_runner_exception_returns_jsonrpc_error(self):
        def boom(query, k):
            raise RuntimeError("embedding planté")
        req = {"jsonrpc": "2.0", "id": 9, "method": "tools/call",
               "params": {"name": "search_memory", "arguments": {"query": "x"}}}
        resp = M.handle_request(req, boom)
        self.assertEqual(resp["id"], 9)
        self.assertEqual(resp["error"]["code"], -32603)

    def test_default_k_is_five(self):
        seen = {}
        def runner(query, k):
            seen["k"] = k
            return {"results": [], "vector_inactive": False}
        req = {"jsonrpc": "2.0", "id": 11, "method": "tools/call",
               "params": {"name": "search_memory", "arguments": {"query": "x"}}}
        M.handle_request(req, runner)
        self.assertEqual(seen["k"], 5)
        props = M.TOOL["inputSchema"]["properties"]
        self.assertEqual(props["k"]["default"], 5)

    def test_description_points_to_memory_doctor(self):
        desc = M.TOOL["description"]
        self.assertIn("/memory-doctor", desc)
        self.assertNotIn("pip install", desc)
        self.assertNotIn("path", desc)

    def test_negative_k_clamped_to_at_least_one(self):
        seen = {}
        def runner(query, k):
            seen["k"] = k
            return {"results": [], "vector_inactive": False}
        req = {"jsonrpc": "2.0", "id": 10, "method": "tools/call",
               "params": {"name": "search_memory", "arguments": {"query": "x", "k": -5}}}
        M.handle_request(req, runner)
        self.assertGreaterEqual(seen["k"], 1)

    def test_local_search_never_loads_the_model(self):
        # Repli local (service absent) : mots-clés seulement, pas 700 Mo par session.
        orig = M.embed.load_fastembed_embed_fn
        appels = []
        M.embed.load_fastembed_embed_fn = lambda: appels.append(1)
        try:
            with tempfile.TemporaryDirectory() as d:
                vd = os.path.join(d, "vault", "mailing")
                os.makedirs(vd)
                with open(os.path.join(vd, "a.md"), "w", encoding="utf-8") as f:
                    f.write("---\nname: relance-j3\ndescription: relance paniers 72h\n"
                            "metadata:\n  type: project\n---\ncorps relance")
                out = M.run_search({"slug": "-t", "vault": os.path.join(d, "vault")},
                                   "relance", 8)
        finally:
            M.embed.load_fastembed_embed_fn = orig
        self.assertEqual(appels, [])
        self.assertTrue(out["vector_inactive"])
        self.assertTrue(any(r["file"].endswith("a.md") for r in out["results"]))


class FauxService:
    def __init__(self, reponses, pret_apres=0):
        self.reponses = list(reponses)
        self.pret_apres = pret_apres
        self.pings = 0
        self.questions = []

    def assurer_service(self, version, lancer=None):
        return self.pret_apres == 0

    def ping(self, timeout=0.5):
        self.pings += 1
        return self.pings > self.pret_apres

    def interroger(self, projet, query, k=3, timeout=1.0):
        self.questions.append((projet, query, k))
        return self.reponses.pop(0) if self.reponses else None


class RechercheViaServiceTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        vd = os.path.join(self._t.name, "vault", "mailing")
        os.makedirs(vd)
        with open(os.path.join(vd, "a.md"), "w", encoding="utf-8") as f:
            f.write("---\nname: relance-j3\ndescription: relance paniers 72h\n"
                    "metadata:\n  type: project\n---\ncorps relance")
        self.ctx = {"slug": "-t", "vault": os.path.join(self._t.name, "vault"),
                    "projet": "/p/projet"}

    def tearDown(self):
        self._t.cleanup()

    def test_uses_the_shared_service(self):
        svc = FauxService([{"results": [{"file": "x.md", "name": "x", "score": 0.7}],
                            "vector_inactive": False, "vault": "/v"}])
        out = M.recherche(self.ctx, "relance", 5, service=svc)
        self.assertEqual(out["results"][0]["file"], "x.md")
        self.assertEqual(svc.questions, [("/p/projet", "relance", 5)])

    def test_waits_for_a_starting_service(self):
        svc = FauxService([{"results": [], "vector_inactive": False}], pret_apres=2)
        out = M.recherche(self.ctx, "relance", 5, service=svc, attente=5, pas=0.01)
        self.assertFalse(out["vector_inactive"])
        self.assertEqual(len(svc.questions), 1)

    def test_falls_back_to_keywords_when_service_is_down(self):
        svc = FauxService([], pret_apres=10 ** 9)
        out = M.recherche(self.ctx, "relance", 5, service=svc, attente=0.05, pas=0.01)
        self.assertTrue(out["vector_inactive"])
        self.assertTrue(any(r["file"].endswith("a.md") for r in out["results"]))

    def test_error_context_is_reported(self):
        out = M.recherche({"error": "vault introuvable"}, "x", 5, service=FauxService([]))
        self.assertEqual(out["results"], [])
        self.assertIn("error", out)


if __name__ == "__main__":
    unittest.main()
