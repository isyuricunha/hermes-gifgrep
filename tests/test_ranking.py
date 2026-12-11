import importlib.util
from pathlib import Path
import sys
import unittest
import os
from unittest.mock import patch

import client

spec = importlib.util.spec_from_file_location("gifgrep_ranking", Path(__file__).resolve().parents[1] / "ranking.py")
ranking = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ranking)


class RankingTest(unittest.TestCase):
    def test_scores_and_order(self):
        rows = [{"title": "Sleeping dog"}, {"title": "Cats laughing"},
                {"title": "Cat", "tags": ["laugh"]},
                {"title": "Reaction", "description": "cat laugh"}]
        ranked = ranking.annotate("cat laughing GIF", rows)
        self.assertEqual([r["title"] for r in ranked], [r["title"] for r in rows])
        self.assertEqual([r["metadata_relevance"] for r in ranked], [0, 100, 83, 33])
        self.assertNotIn("metadata_relevance", rows[0])

    def test_unicode_empty_and_no_metadata(self):
        self.assertEqual(ranking.relevance("ação", {"title": "ACAO"}), 100)
        self.assertEqual(ranking.relevance("gif", {}), 0)
        self.assertEqual(ranking.relevance("cat", {}), 0)

    def test_common_reaction_inflections(self):
        for base, inflected in (("wave", "waving"), ("smile", "smiling"), ("hug", "hugging"),
                                ("cry", "cries"), ("celebrate", "celebrating"), ("run", "running"),
                                ("dance", "dancing"), ("kiss", "kisses"), ("cry", "cried")):
            with self.subTest(base=base, inflected=inflected):
                self.assertEqual(ranking.relevance(base, {"title": inflected}), 100)
                self.assertEqual(ranking.relevance(inflected, {"title": base}), 100)
        self.assertEqual(ranking.relevance("rat", {"title": "rate"}), 0)
        self.assertEqual(ranking.relevance("laugh", {"title": "cry"}), 0)

    def test_metadata_sanitization(self):
        key = "private-test-key"
        with patch.dict(os.environ, {"GIPHY_API_KEY": key}):
            row = client._normalize([{"url": "https://media.giphy.com/a.gif", "title": "cat",
                                     "description": "x"*315 + key, "tags": ["cat", key, "cat", 5]}],
                                    "giphy", 10, key)[0]
        self.assertEqual(row["tags"], ["cat", "[redacted]"])
        self.assertNotIn(key, row["description"])
        self.assertLessEqual(len(row["description"]), 320)
