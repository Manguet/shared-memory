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
        self.assertEqual(srv["command"], "python3")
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

    def test_run_search_degrades_to_grep_when_embedding_raises(self):
        import tempfile
        orig = M.embed.load_fastembed_embed_fn
        def raising(texts):
            raise RuntimeError("modèle corrompu")
        M.embed.load_fastembed_embed_fn = lambda: raising
        try:
            with tempfile.TemporaryDirectory() as d:
                os.environ["SM_EMBEDDINGS_DIR"] = os.path.join(d, "emb")   # store isolé (pas de fuite inter-tests)
                vd = os.path.join(d, "vault", "mailing")
                os.makedirs(vd)
                with open(os.path.join(vd, "a.md"), "w", encoding="utf-8") as f:
                    f.write("---\nname: relance-j3\ndescription: relance paniers 72h\n"
                            "metadata:\n  type: project\n---\ncorps relance")
                ctx = {"slug": "-t", "vault": os.path.join(d, "vault")}
                out = M.run_search(ctx, "relance", 8)
        finally:
            M.embed.load_fastembed_embed_fn = orig
            os.environ.pop("SM_EMBEDDINGS_DIR", None)
        self.assertTrue(out["vector_inactive"])
        self.assertTrue(any(r["file"].endswith("a.md") for r in out["results"]))


class ModeleChargeUneFoisTest(unittest.TestCase):
    """Le modèle (1,8 s à charger) est chargé une seule fois par serveur, pas à chaque recherche."""

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self._old = os.environ.get("HOME")
        os.environ["HOME"] = self._t.name
        vault = os.path.join(self._t.name, "vault", "mailing")
        os.makedirs(vault)
        with open(os.path.join(vault, "a.md"), "w", encoding="utf-8") as f:
            f.write("---\nname: relance-j3\ndescription: relance paniers 72h\n"
                    "metadata:\n  type: project\n---\ncorps relance")
        self.ctx = {"slug": "-tmp-proj-mcp", "vault": os.path.join(self._t.name, "vault")}
        self.chargements = 0
        self._orig = M.embed.load_fastembed_embed_fn

        def charger():
            self.chargements += 1
            return lambda textes: [[1.0, float(len(t))] for t in textes]
        M.embed.load_fastembed_embed_fn = charger
        M._MODELE.clear()

    def tearDown(self):
        M.embed.load_fastembed_embed_fn = self._orig
        M._MODELE.clear()
        if self._old is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._old
        self._t.cleanup()

    def test_two_searches_load_model_once(self):
        M.run_search(self.ctx, "relance", 5)
        M.run_search(self.ctx, "paniers", 5)
        self.assertEqual(self.chargements, 1)

    def test_canal_serves_searches_of_the_session(self):
        canal = M._load("sm_canal", "sm_canal.py")
        stop = M.demarrer_canal(self.ctx)
        try:
            rep = canal.interroger("-tmp-proj-mcp", "relance", k=3)
        finally:
            stop()
        self.assertEqual(rep["vault"], self.ctx["vault"])
        self.assertTrue(any(r["file"].endswith("a.md") for r in rep["results"]))

    def test_no_canal_without_vault(self):
        self.assertIsNone(M.demarrer_canal({"error": "vault introuvable"}))


if __name__ == "__main__":
    unittest.main()
