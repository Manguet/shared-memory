"""Service de recherche partagé par toutes les sessions du poste (127.0.0.1 + jeton)."""
import importlib.util
import json
import os
import socket
import stat
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(__file__)
SPEC = importlib.util.spec_from_file_location(
    "sm_service", os.path.join(HERE, "..", "scripts", "sm_service.py"))
S = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(S)


class Base(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self._old = {k: os.environ.get(k) for k in ("HOME", "USERPROFILE")}
        os.environ["HOME"] = os.environ["USERPROFILE"] = self._t.name
        self.appels = []
        self.services = []

    def tearDown(self):
        for s in self.services:
            s.arreter()
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._t.cleanup()

    def chercher(self, projet, query, k):
        self.appels.append((projet, query, k))
        return {"results": [{"file": "d/a.md", "name": "a", "score": 0.6}],
                "vector_inactive": False, "vault": "/v"}

    def service(self, version="1.0", inactivite=60):
        s = S.Service(self.chercher, version=version, inactivite=inactivite)
        self.services.append(s)
        return s


class ServiceTest(Base):
    def test_roundtrip_by_project(self):
        self.assertTrue(self.service().demarrer())
        r = S.interroger("/p/projet", "comment relancer", k=3)
        self.assertEqual(r["results"][0]["file"], "d/a.md")
        self.assertEqual(self.appels, [("/p/projet", "comment relancer", 3)])

    def test_listens_on_localhost_only(self):
        s = self.service()
        s.demarrer()
        self.assertEqual(s.adresse()[0], "127.0.0.1")

    def test_state_file_private_with_token(self):
        self.service(version="2.0").demarrer()
        etat = S.lire_etat()
        self.assertEqual(set(etat), {"port", "jeton", "pid", "version"})
        self.assertEqual(etat["version"], "2.0")
        self.assertGreaterEqual(len(etat["jeton"]), 32)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(os.stat(S.chemin_etat()).st_mode) & 0o077, 0)

    def test_wrong_token_is_refused(self):
        self.service().demarrer()
        etat = S.lire_etat()
        with socket.create_connection(("127.0.0.1", etat["port"]), timeout=2) as c:
            c.sendall(json.dumps({"jeton": "faux", "action": "chercher", "projet": "/p",
                                  "query": "x", "k": 1}).encode() + b"\n")
            rep = json.loads(c.makefile().readline())
        self.assertIn("erreur", rep)
        self.assertEqual(self.appels, [])

    def test_second_service_does_not_start_while_first_is_alive(self):
        self.assertTrue(self.service().demarrer())
        avant = S.lire_etat()
        self.assertFalse(self.service().demarrer())
        self.assertEqual(S.lire_etat(), avant)

    def test_stale_state_is_replaced(self):
        os.makedirs(os.path.dirname(S.chemin_etat()), exist_ok=True)
        with open(S.chemin_etat(), "w") as f:
            json.dump({"port": 1, "jeton": "x" * 32, "pid": 999999, "version": "0"}, f)
        self.assertTrue(self.service().demarrer())
        self.assertIsNotNone(S.interroger("/p", "x y z", k=1))

    def test_no_service_is_none_and_fast(self):
        t = time.time()
        self.assertIsNone(S.interroger("/p", "x y z", k=1, timeout=0.5))
        os.makedirs(os.path.dirname(S.chemin_etat()), exist_ok=True)
        with open(S.chemin_etat(), "w") as f:
            json.dump({"port": 1, "jeton": "x" * 32, "pid": 1, "version": "0"}, f)
        self.assertIsNone(S.interroger("/p", "x y z", k=1, timeout=0.5))
        self.assertLess(time.time() - t, 2)

    def test_idle_service_stops_and_cleans_up(self):
        s = self.service(inactivite=0.5)
        s.demarrer()
        fin = time.time() + 5
        while os.path.exists(S.chemin_etat()) and time.time() < fin:
            time.sleep(0.1)
        self.assertFalse(os.path.exists(S.chemin_etat()))
        self.assertFalse(S.ping())

    def test_stop_request_needs_token(self):
        self.service().demarrer()
        self.assertTrue(S.ping())
        self.assertTrue(S.demander_arret())
        fin = time.time() + 3
        while S.ping() and time.time() < fin:
            time.sleep(0.05)
        self.assertFalse(S.ping())
        self.assertFalse(os.path.exists(S.chemin_etat()))

    def test_wait_returns_only_after_cleanup(self):
        # Le processus du service sort dès que attendre() rend la main : le fichier d'état doit
        # déjà être retiré, sinon il reste derrière lui.
        s = self.service()
        s.demarrer()
        lire = S.lire_etat

        def lente():
            time.sleep(0.3)
            return lire()
        S.lire_etat = lente
        try:
            import threading
            threading.Thread(target=s.arreter, daemon=True).start()
            s.attendre()
            self.assertFalse(os.path.exists(S.chemin_etat()))
        finally:
            S.lire_etat = lire

    def test_search_error_returns_none(self):
        def boom(projet, query, k):
            raise RuntimeError("planté")
        s = S.Service(boom, version="1.0", inactivite=60)
        self.services.append(s)
        s.demarrer()
        self.assertIsNone(S.interroger("/p", "x y z", k=1))
        self.assertTrue(S.ping())                    # le service survit


class DesactivationTest(Base):
    def test_switch_off_disables_launch_and_queries(self):
        self.service().demarrer()
        os.environ["SHARED_MEMORY_SERVICE"] = "0"
        try:
            lances = []
            self.assertFalse(S.assurer_service("1.0", lancer=lambda: lances.append(1)))
            self.assertEqual(lances, [])
            self.assertIsNone(S.interroger("/p", "x y z", k=1))
        finally:
            os.environ.pop("SHARED_MEMORY_SERVICE", None)
        self.assertIsNotNone(S.interroger("/p", "x y z", k=1))


class AssurerServiceTest(Base):
    def setUp(self):
        super().setUp()
        self.lancements = 0

    def lancer(self):
        self.lancements += 1

    def test_starts_one_when_none(self):
        self.assertFalse(S.assurer_service("1.0", lancer=self.lancer))
        self.assertEqual(self.lancements, 1)

    def test_keeps_running_service_of_same_version(self):
        self.service(version="1.0").demarrer()
        self.assertTrue(S.assurer_service("1.0", lancer=self.lancer))
        self.assertEqual(self.lancements, 0)

    def test_replaces_service_of_other_version(self):
        self.service(version="0.9").demarrer()
        self.assertFalse(S.assurer_service("1.0", lancer=self.lancer))
        self.assertEqual(self.lancements, 1)
        fin = time.time() + 3
        while S.ping() and time.time() < fin:
            time.sleep(0.05)
        self.assertFalse(S.ping())

    def test_launch_is_rate_limited(self):
        # Pas de rafale de lancements si le service met du temps à démarrer.
        S.assurer_service("1.0", lancer=self.lancer)
        S.assurer_service("1.0", lancer=self.lancer)
        self.assertEqual(self.lancements, 1)


if __name__ == "__main__":
    unittest.main()
