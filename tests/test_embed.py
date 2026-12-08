import importlib.util
import os
import tempfile
import unittest

HERE = os.path.dirname(__file__)
SPEC = importlib.util.spec_from_file_location(
    "embed", os.path.join(HERE, "..", "scripts", "embed.py"))
E = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(E)


def fake_embed_fn(texts):
    """Vecteur déterministe 3D : longueur, nb 'a', nb 'e'. Suffisant pour la plomberie."""
    return [[float(len(t)), float(t.count("a")), float(t.count("e"))] for t in texts]


def fact(file, name, desc, body):
    return {"file": file, "name": name, "description": desc, "body": body, "path": file.split("/")[:-1]}


class StoreFreshnessTest(unittest.TestCase):
    def test_refresh_embeds_all_first_time(self):
        facts = [fact("d/a.md", "a", "da", "corps a"), fact("d/b.md", "b", "db", "corps b")]
        store = E.refresh_store(facts, {}, fake_embed_fn)
        self.assertEqual(set(store), {"d/a.md", "d/b.md"})
        self.assertIn("vec", store["d/a.md"])
        self.assertIn("hash", store["d/a.md"])

    def test_unchanged_fact_is_not_reembedded(self):
        facts = [fact("d/a.md", "a", "da", "corps a")]
        store = E.refresh_store(facts, {}, fake_embed_fn)
        calls = []
        def counting(texts):
            calls.append(texts); return fake_embed_fn(texts)
        store2 = E.refresh_store(facts, store, counting)
        self.assertEqual(calls, [])
        self.assertEqual(store2, store)

    def test_changed_body_triggers_reembed(self):
        facts = [fact("d/a.md", "a", "da", "corps a")]
        store = E.refresh_store(facts, {}, fake_embed_fn)
        facts[0]["body"] = "corps a modifié"
        store2 = E.refresh_store(facts, store, fake_embed_fn)
        self.assertNotEqual(store2["d/a.md"]["hash"], store["d/a.md"]["hash"])

    def test_deleted_fact_drops_from_store(self):
        facts = [fact("d/a.md", "a", "da", "x"), fact("d/b.md", "b", "db", "y")]
        store = E.refresh_store(facts, {}, fake_embed_fn)
        store2 = E.refresh_store(facts[:1], store, fake_embed_fn)
        self.assertEqual(set(store2), {"d/a.md"})

    def test_save_then_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "sub", "index.json")
            store = {"d/a.md": {"hash": "h", "vec": [1.0, 2.0]}}
            E.save_store(path, store)
            self.assertEqual(E.load_store(path), store)

    def test_load_missing_store_is_empty(self):
        self.assertEqual(E.load_store("/no/such/store.json"), {})


class CosineTopkTest(unittest.TestCase):
    def test_cosine_identical_is_one(self):
        self.assertAlmostEqual(E.cosine([1.0, 2.0, 3.0], [1.0, 2.0, 3.0]), 1.0, places=6)

    def test_cosine_orthogonal_is_zero(self):
        self.assertAlmostEqual(E.cosine([1.0, 0.0], [0.0, 1.0]), 0.0, places=6)

    def test_cosine_zero_vector_is_zero(self):
        self.assertEqual(E.cosine([0.0, 0.0], [1.0, 1.0]), 0.0)

    def test_topk_orders_by_score_and_limits(self):
        store = {
            "a": {"vec": [1.0, 0.0]},
            "b": {"vec": [0.9, 0.1]},
            "c": {"vec": [0.0, 1.0]},
        }
        top = E.semantic_topk([1.0, 0.0], store, k=2)
        self.assertEqual([f for f, _ in top], ["a", "b"])
        self.assertEqual(len(top), 2)


class SearchHybridTest(unittest.TestCase):
    def _facts(self):
        return [
            fact("mailing/a.md", "relance-j3", "relance paniers 72h", "corps relance"),
            fact("mailing/b.md", "objet-ab", "ab test objets", "corps objet"),
            fact("ecommerce/c.md", "tva", "taux tva", "corps fiscal"),
        ]

    def test_grep_only_when_embed_fn_none(self):
        facts = self._facts()
        out = E.search("relance", facts, store={}, embed_fn=None, k=8)
        self.assertTrue(out["vector_inactive"])
        files = [r["file"] for r in out["results"]]
        self.assertIn("mailing/a.md", files)
        self.assertTrue(all("body" not in r for r in out["results"]))
        self.assertEqual(set(out["results"][0]), {"file", "name", "score"})

    def test_hybrid_unions_semantic_and_grep(self):
        facts = self._facts()
        store = E.refresh_store(facts, {}, fake_embed_fn)
        out = E.search("tva", facts, store, embed_fn=fake_embed_fn, k=8)
        self.assertFalse(out["vector_inactive"])
        files = [r["file"] for r in out["results"]]
        self.assertIn("ecommerce/c.md", files)
        self.assertEqual(len(files), len(set(files)))

    def test_results_are_compact_pointers(self):
        # Pas de path (déductible du fichier) : chaque appel coûte moins de tokens.
        facts = self._facts()
        out = E.search("relance", facts, store={}, embed_fn=None, k=8)
        r = next(r for r in out["results"] if r["file"] == "mailing/a.md")
        self.assertEqual(r, {"file": "mailing/a.md", "name": "relance-j3", "score": None})


class SearchCompactTest(unittest.TestCase):
    """Réponse courte : 5 pointeurs par défaut, rien de loin derrière le meilleur ni sous le plancher."""

    def _facts(self, n):
        return [fact("d/f%d.md" % i, "f%d" % i, "desc %d" % i, "corps %d" % i) for i in range(n)]

    def _store(self, scores):
        # Vecteurs 2D choisis pour que le cosinus avec la requête [1, 0] vaille le score voulu.
        import math
        return {"d/f%d.md" % i: {"vec": [s, math.sqrt(max(0.0, 1 - s * s))]}
                for i, s in enumerate(scores)}

    def _q(self, texts):
        return [[1.0, 0.0] for _ in texts]

    def test_default_k_is_five(self):
        facts = self._facts(9)
        store = self._store([0.9] * 9)
        out = E.search("zzz", facts, store, self._q)
        self.assertEqual(len(out["results"]), 5)

    def test_drops_results_far_below_best(self):
        facts = self._facts(4)
        store = self._store([0.60, 0.55, 0.49, 0.30])
        out = E.search("zzz", facts, store, self._q, k=8)
        self.assertEqual([r["file"] for r in out["results"]], ["d/f0.md", "d/f1.md"])
        self.assertEqual(out["results"][0]["score"], 0.6)

    def test_nothing_when_best_is_below_floor(self):
        facts = self._facts(3)
        store = self._store([0.15, 0.12, 0.10])
        out = E.search("zzz", facts, store, self._q, k=8)
        self.assertEqual(out["results"], [])
        self.assertFalse(out["vector_inactive"])

    def test_exact_grep_hit_is_kept_even_below_floor(self):
        facts = self._facts(3)
        store = self._store([0.15, 0.12, 0.10])
        out = E.search("corps 2", facts, store, self._q, k=8)
        self.assertEqual([r["file"] for r in out["results"]], ["d/f2.md"])


class GrepKeywordFallbackTest(unittest.TestCase):
    """Sans fastembed : on cherche les mots de la question, pas la phrase entière."""

    def _facts(self):
        return [
            fact("mailing/a.md", "relance-j3", "relance des paniers abandonnés après 72h", "x"),
            fact("mailing/b.md", "objet-ab", "test A/B des objets de mail", "x"),
            fact("ecommerce/c.md", "tva", "taux de TVA par pays", "panier"),
        ]

    def test_question_finds_fact_by_its_words(self):
        out = E.search("comment relancer les paniers abandonnés ?", self._facts(), {}, None)
        self.assertTrue(out["vector_inactive"])
        self.assertEqual(out["results"][0]["file"], "mailing/a.md")

    def test_ranked_by_number_of_words_found(self):
        out = E.search("paniers abandonnés", self._facts(), {}, None)
        self.assertEqual([r["file"] for r in out["results"]], ["mailing/a.md", "ecommerce/c.md"])

    def test_stop_words_alone_find_nothing(self):
        out = E.search("comment est-ce que on le fait ?", self._facts(), {}, None)
        self.assertEqual(out["results"], [])

    def test_fallback_limited_to_k(self):
        facts = [fact("d/f%d.md" % i, "f%d" % i, "relance %d" % i, "x") for i in range(9)]
        self.assertEqual(len(E.search("relance", facts, {}, None)["results"]), 5)


class FastembedLoaderTest(unittest.TestCase):
    def test_loader_returns_callable_or_none_never_raises(self):
        fn = E.load_fastembed_embed_fn()
        self.assertTrue(fn is None or callable(fn))


class FindSimilarTest(unittest.TestCase):
    def _fe(self, texts):
        return [[1.0, 0.0] if "grp1" in t else [0.0, 1.0] for t in texts]

    def test_above_threshold_excludes_self(self):
        facts = [fact("d/a.md", "a", "grp1 alpha", "x"),
                 fact("d/b.md", "b", "grp1 beta", "y"),
                 fact("d/c.md", "c", "grp2 gamma", "z")]
        store = E.refresh_store(facts, {}, self._fe)
        res = E.find_similar("grp1 nouveau", facts, store, self._fe, threshold=0.85, k=3, exclude="d/a.md")
        files = [r["file"] for r in res["similar"]]
        self.assertEqual(files, ["d/b.md"])
        self.assertNotIn("body", res["similar"][0])
        self.assertFalse(res["vector_inactive"])

    def test_no_embed_fn_inactive(self):
        res = E.find_similar("x", [], {}, None)
        self.assertTrue(res["vector_inactive"])
        self.assertEqual(res["similar"], [])


if __name__ == "__main__":
    unittest.main()
