"""Canal local entre le serveur MCP (modèle chargé) et le hook de message (socket Unix)."""
import importlib.util
import os
import socket
import stat
import tempfile
import time
import unittest

HERE = os.path.dirname(__file__)
SPEC = importlib.util.spec_from_file_location(
    "sm_canal", os.path.join(HERE, "..", "scripts", "sm_canal.py"))
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)


class CanalTest(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self._old = os.environ.get("HOME")
        os.environ["HOME"] = self._t.name
        self.appels = []

    def tearDown(self):
        if self._old is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._old
        self._t.cleanup()

    def runner(self, query, k):
        self.appels.append((query, k))
        return {"results": [{"file": "d/a.md", "name": "a", "score": 0.6}],
                "vector_inactive": False}

    def test_roundtrip(self):
        stop = C.demarrer("-tmp-proj", self.runner, vault="/v")
        try:
            r = C.interroger("-tmp-proj", "comment relancer", k=3)
        finally:
            stop()
        self.assertEqual(r["results"][0]["file"], "d/a.md")
        self.assertEqual(r["vault"], "/v")
        self.assertEqual(self.appels, [("comment relancer", 3)])

    def test_socket_private_to_user(self):
        stop = C.demarrer("-tmp-proj", self.runner, vault="/v")
        try:
            dossier = C.dossier("-tmp-proj")
            self.assertEqual(stat.S_IMODE(os.stat(dossier).st_mode), 0o700)
            socks = [f for f in os.listdir(dossier) if f.endswith(".sock")]
            self.assertEqual(len(socks), 1)
            mode = stat.S_IMODE(os.stat(os.path.join(dossier, socks[0])).st_mode)
            self.assertEqual(mode & 0o077, 0)
        finally:
            stop()

    def test_stop_removes_socket(self):
        stop = C.demarrer("-tmp-proj", self.runner, vault="/v")
        stop()
        dossier = C.dossier("-tmp-proj")
        self.assertEqual([f for f in os.listdir(dossier) if f.endswith(".sock")], [])

    def test_no_server_is_none_and_fast(self):
        t = time.time()
        self.assertIsNone(C.interroger("-tmp-proj", "x y z", k=3, timeout=0.5))
        self.assertLess(time.time() - t, 1.0)

    def test_stale_socket_file_is_skipped(self):
        dossier = C.dossier("-tmp-proj")
        os.makedirs(dossier, mode=0o700, exist_ok=True)
        mort = os.path.join(dossier, "999999.sock")
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(mort)
        s.close()                                  # fichier présent, personne n'écoute
        t = time.time()
        self.assertIsNone(C.interroger("-tmp-proj", "x y z", k=3, timeout=0.5))
        self.assertLess(time.time() - t, 1.0)

    def test_malformed_request_keeps_server_alive(self):
        stop = C.demarrer("-tmp-proj", self.runner, vault="/v")
        try:
            dossier = C.dossier("-tmp-proj")
            chemin = os.path.join(dossier, [f for f in os.listdir(dossier)
                                            if f.endswith(".sock")][0])
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(chemin)
            s.sendall(b"pas du json\n")
            s.recv(1024)
            s.close()
            self.assertEqual(C.interroger("-tmp-proj", "encore", k=2)["results"][0]["name"], "a")
        finally:
            stop()

    def test_runner_error_returns_none(self):
        def boom(query, k):
            raise RuntimeError("planté")
        stop = C.demarrer("-tmp-proj", boom, vault="/v")
        try:
            self.assertIsNone(C.interroger("-tmp-proj", "x y z", k=3))
        finally:
            stop()

    def test_long_slug_keeps_short_socket_path(self):
        slug = "-" + "tres-long-chemin-de-projet" * 10
        stop = C.demarrer(slug, self.runner, vault="/v")
        try:
            self.assertIsNotNone(C.interroger(slug, "x y z", k=1))
        finally:
            stop()


if __name__ == "__main__":
    unittest.main()
