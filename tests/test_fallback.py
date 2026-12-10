import json
import os
import subprocess
import unittest
from unittest.mock import patch
import client

GIPHY = "https://media2.giphy.com/a.gif"
KLIPY = "https://static.klipy.com/a.gif"


def success(url=None):
    return subprocess.CompletedProcess([], 0, json.dumps([{"url": url}] if url else []).encode(), b"")


def failure(message):
    return subprocess.CompletedProcess([], 1, b"", message.encode())


@patch("client.shutil.which", return_value="/usr/bin/gifgrep")
@patch.dict(os.environ, {"GIPHY_API_KEY": "giphy-test-key", "KLIPY_API_KEY": "klipy-test-key"}, clear=True)
@patch("client.subprocess.run")
class FallbackTest(unittest.TestCase):
    def providers(self, run):
        return [call.args[0][2] for call in run.call_args_list]

    def test_default(self, run, which):
        run.return_value = success(GIPHY)
        self.assertEqual(client.search("cat")[0]["provider"], "giphy")
        self.assertEqual(self.providers(run), ["giphy"])
        self.assertNotIn("KLIPY_API_KEY", run.call_args.kwargs["env"])

    def test_reverse_priority(self, run, which):
        run.return_value = success(KLIPY)
        self.assertEqual(client.search("cat", primary_provider="klipy")[0]["provider"], "klipy")
        self.assertEqual(self.providers(run), ["klipy"])

    def test_empty_and_rate_limit_fallback(self, run, which):
        for first in (success(), failure("http 429"), failure("http 503"),
                      failure("dial tcp: connection refused"), subprocess.TimeoutExpired([], 20)):
            with self.subTest(first=first):
                run.reset_mock()
                run.side_effect = [first, success(KLIPY)]
                rows = client.search("cat")
                self.assertEqual(rows, [{"provider": "klipy", "url": KLIPY, "title": ""}])
                self.assertEqual(self.providers(run), ["giphy", "klipy"])
                self.assertNotIn("GIPHY_API_KEY", run.call_args.kwargs["env"])

    def test_explicit_never_falls_back(self, run, which):
        run.return_value = failure("http 429")
        with self.assertRaises(client.ProviderUnavailable):
            client.search("cat", "giphy")
        self.assertEqual(self.providers(run), ["giphy"])

    def test_nonretryable_stops(self, run, which):
        for error in ("http 401", "http 403", "http 400", "http 404", "unrecognized failure"):
            run.reset_mock()
            run.return_value = failure(error)
            with self.assertRaises(client.GifError):
                client.search("cat")
            self.assertEqual(self.providers(run), ["giphy"])

    def test_malformed_stops(self, run, which):
        run.return_value = subprocess.CompletedProcess([], 0, b"not json", b"")
        with self.assertRaises(client.GifError):
            client.search("cat")
        self.assertEqual(self.providers(run), ["giphy"])

    def test_fallback_disabled(self, run, which):
        run.return_value = success()
        self.assertEqual(client.search("cat", fallback_enabled=False), [])
        self.assertEqual(self.providers(run), ["giphy"])

    def test_missing_primary_key(self, run, which):
        with patch.dict(os.environ, {"GIPHY_API_KEY": ""}):
            run.return_value = success(KLIPY)
            self.assertEqual(client.search("cat")[0]["provider"], "klipy")
            self.assertEqual(self.providers(run), ["klipy"])

    def test_missing_primary_disabled(self, run, which):
        with patch.dict(os.environ, {"GIPHY_API_KEY": ""}):
            with self.assertRaises(client.GifError):
                client.search("cat", fallback_enabled=False)
            run.assert_not_called()

    def test_both_unavailable(self, run, which):
        run.side_effect = [failure("http 429"), failure("http 503")]
        with self.assertRaises(client.ProviderUnavailable):
            client.search("cat")
        self.assertEqual(self.providers(run), ["giphy", "klipy"])

    def test_both_empty(self, run, which):
        run.side_effect = [success(), success()]
        self.assertEqual(client.search("cat"), [])
        self.assertEqual(self.providers(run), ["giphy", "klipy"])

    def test_invalid_settings(self, run, which):
        for settings in ({"primary_provider": "tenor"}, {"fallback_enabled": "false"}):
            with self.assertRaises(client.GifError):
                client.search("cat", **settings)
        run.assert_not_called()

    def test_actual_provider_attribution(self, run, which):
        run.side_effect = [success(), success(KLIPY)]
        row = client.search("cat")[0]
        self.assertEqual(client.prepare(row["url"], row["provider"])["provider"], "klipy")
        self.assertEqual(client.prepare(row["url"], row["provider"])["attribution"], "")
        with self.assertRaises(client.GifError):
            client.prepare(row["url"], "giphy")

    def test_empty_and_unavailable(self, run, which):
        for outcomes in ([success(), failure("http 503")], [failure("http 429"), success()]):
            run.reset_mock()
            run.side_effect = outcomes
            with self.assertRaises(client.ProviderUnavailable):
                client.search("cat")
            self.assertEqual(self.providers(run), ["giphy", "klipy"])

    def test_explicit_ignores_automatic_settings(self, run, which):
        run.return_value = success(KLIPY)
        self.assertEqual(client.search("cat", "klipy", primary_provider="bad")[0]["provider"], "klipy")
        self.assertEqual(self.providers(run), ["klipy"])
