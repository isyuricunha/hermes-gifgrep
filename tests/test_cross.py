import os
import threading
import unittest
from unittest.mock import patch

import client

PROVIDERS = ["giphy", "klipy", "gifs_so"]
KEYS = {key: "fake-" + provider for provider, key in client.KEYS.items()}


@patch.dict(os.environ, KEYS, clear=True)
class CrossTest(unittest.TestCase):
    def test_opt_in_required(self):
        with patch.object(client, "_search_provider") as cli, patch.object(client, "_search_gifs_so") as rest:
            for kwargs in ({"provider": "cross"}, {"default_mode": "cross"},
                           {"provider": "cross", "cross_enabled": "true", "cross_providers": PROVIDERS}):
                with self.assertRaises(client.GifError):
                    client.search("cat", **kwargs)
            cli.assert_not_called()
            rest.assert_not_called()

    def test_invalid_participants(self):
        for selection in ([], ["giphy"], ["giphy", "giphy"], ["giphy", "bad"], "giphy,klipy",
                          ["giphy", {}], [*PROVIDERS, "giphy"]):
            with self.subTest(selection=selection), self.assertRaises(client.GifError):
                client.search("cat", "cross", cross_enabled=True, cross_providers=selection)

    def test_parallel_grouped_and_ordered(self):
        barrier = threading.Barrier(3, timeout=3)

        def result(provider, limit):
            barrier.wait()
            return [{"provider": provider, "title": str(i)} for i in range(limit)]

        with patch.object(client.shutil, "which", return_value="/bin/gifgrep"), \
             patch.object(client, "_search_provider", side_effect=lambda binary, query, provider, limit: result(provider, limit)) as cli, \
             patch.object(client, "_search_gifs_so", side_effect=lambda query, limit, **kw: result("gifs_so", limit)) as rest:
            order = ["gifs_so", "klipy", "giphy"]
            data = client.search("cat", default_mode="cross", cross_enabled=True,
                                 cross_providers=order, limit=3)
            self.assertEqual(data["mode"], "cross")
            self.assertNotIn("results", data)
            self.assertEqual([g["provider"] for g in data["groups"]], order)
            for group in data["groups"]:
                self.assertEqual(group["status"], "ok")
                self.assertEqual([row["title"] for row in group["results"]], ["0", "1", "2"])
            self.assertEqual(cli.call_count, 2)
            rest.assert_called_once()

    @patch.object(client, "_search_provider")
    @patch.object(client, "_search_gifs_so")
    @patch.object(client.shutil, "which", return_value="/bin/gifgrep")
    def test_partial_and_hard_errors(self, which, rest, cli):
        def get(binary, query, provider, limit):
            if provider == "giphy":
                raise client.GifError("Access denied")
            raise client.ProviderUnavailable("Temporary")
        cli.side_effect = get
        rest.return_value = [{"provider": "gifs_so"}]
        data = client.search("cat", "cross", cross_enabled=True, cross_providers=PROVIDERS)
        self.assertEqual([g["status"] for g in data["groups"]], ["error", "unavailable", "ok"])
        self.assertEqual(cli.call_count, 2)
        rest.assert_called_once()

    @patch.dict(os.environ, {"GIPHY_API_KEY": "", "KLIPY_API_KEY": "", "GIFS_API_KEY": ""})
    @patch.object(client, "_search_gifs_so", return_value=[])
    def test_missing_credentials_and_anonymous(self, rest):
        data = client.search("cat", "cross", cross_enabled=True, cross_providers=PROVIDERS,
                             gifs_so_anonymous=True)
        self.assertEqual([g["status"] for g in data["groups"]], ["not_configured", "not_configured", "empty"])
        rest.assert_called_once()

    @patch.object(client.shutil, "which", return_value="/bin/gifgrep")
    @patch.object(client, "_search_provider")
    @patch.object(client, "_search_gifs_so")
    def test_explicit_provider_and_auto_override_default(self, rest, cli, which):
        cli.return_value = [{"provider": "giphy"}]
        for provider in ("giphy", "auto"):
            rows = client.search("cat", provider, default_mode="cross", cross_enabled=True,
                                 cross_providers=PROVIDERS)
            self.assertEqual(rows, [{"provider": "giphy"}])
        self.assertEqual(cli.call_count, 2)
        rest.assert_not_called()

    def test_invalid_default_mode(self):
        with self.assertRaises(client.GifError):
            client.search("cat", default_mode="giphy")
