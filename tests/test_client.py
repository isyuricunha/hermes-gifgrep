import json
import os
import subprocess
import unittest
from unittest.mock import patch
import client

URL = "https://static.klipy.com/ii/cat.gif?tracking=1"


class ClientTest(unittest.TestCase):
    def test_valid_url(self):
        self.assertTrue(client.media_url(URL, "klipy"))
        self.assertTrue(client.media_url("https://media2.giphy.com/a.gif", "giphy"))

    def test_reject_unsafe_urls(self):
        for url in ("http://static.klipy.com/a.gif", "https://static.klipy.com.evil.test/a.gif",
                    "https://static.klipy.com@evil.test/a.gif", "https://127.0.0.1/a.gif",
                    "https://static.klipy.com:444/a.gif", "https://static.klipy.com/a.png",
                    "https://static.klipy.com/a.gif?x=)", "https://static.klipy.com/a.gif#frag"):
            with self.subTest(url=url):
                self.assertFalse(client.media_url(url, "klipy"))

    def test_caption_bounds_and_empty_caption(self):
        self.assertEqual(client.delivery_markdown(URL), f"![]({URL})")
        self.assertEqual(client.delivery_markdown(URL, "😀" * 512), f"![{'😀' * 512}]({URL})")
        for caption in ("😀" * 513, "a]b", "a<b", "a\nb"):
            with self.assertRaises(client.GifError):
                client.delivery_markdown(URL, caption)

    def test_prepare_preserves_url(self):
        self.assertIn(URL, client.prepare(URL)["markdown"])
        self.assertEqual(client.prepare(URL)["markdown"], f"![]({URL})")
        self.assertEqual(client.prepare(URL)["attribution"], "")
        self.assertEqual(client.prepare(URL)["provider"], "klipy")

    def test_klipy_optional_message_attribution(self):
        self.assertEqual(client.prepare(URL, klipy_message_attribution=True)["markdown"], f"![Powered by KLIPY]({URL})")
        with self.assertRaises(client.GifError):
            client.prepare(URL, klipy_message_attribution="false")

    def test_giphy_message_attribution_unchanged(self):
        url = "https://media2.giphy.com/a.gif"
        for enabled in (False, True):
            result = client.prepare(url, "giphy", klipy_message_attribution=enabled)
            self.assertEqual(result["attribution"], "Powered by GIPHY")
            self.assertEqual(result["markdown"], f"![Powered by GIPHY]({url})")

    @patch("client.shutil.which", return_value="/usr/bin/gifgrep")
    @patch.dict(os.environ, {"KLIPY_API_KEY": "test-key", "OTHER_SECRET": "private"}, clear=True)
    @patch("client.run_bounded")
    def test_search(self, run, which):
        run.return_value = subprocess.CompletedProcess([], 0, json.dumps([
            {"url": URL, "title": "test-key\nCat"},
            {"url": URL}, {"url": "https://evil.test/a.gif"}
        ]).encode(), b"")
        rows = client.search("-cat", limit=3)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "[redacted]Cat")
        self.assertEqual(run.call_args.args[0][-2:], ["--", "-cat"])
        self.assertNotIn("OTHER_SECRET", run.call_args.kwargs["env"])
        self.assertEqual(run.call_args.kwargs["timeout"], 20)

    @patch("client.shutil.which", return_value="/usr/bin/gifgrep")
    @patch.dict(os.environ, {}, clear=True)
    def test_missing_key(self, which):
        with self.assertRaisesRegex(client.GifError, "KLIPY_API_KEY"):
            client.search("cat", "klipy")

    @patch("client.shutil.which", return_value="/usr/bin/gifgrep")
    @patch.dict(os.environ, {"KLIPY_API_KEY": "test-key"}, clear=True)
    @patch("client.run_bounded")
    def test_failure_redacts_stderr(self, run, which):
        run.return_value = subprocess.CompletedProcess([], 1, b"", b"test-key")
        with self.assertRaises(client.GifError) as ctx:
            client.search("cat", "klipy")
        self.assertNotIn("test-key", str(ctx.exception))

    def test_input_validation(self):
        for query, provider, limit in [("", "klipy", 5), ("cat", "tenor", 5),
                                      ("cat", "klipy", True), ("cat", "klipy", 51),
                                      ("cat\n", "klipy", 5)]:
            with self.assertRaises(client.GifError):
                client.search(query, provider, limit)

    def test_prepare_infers_provider_but_respects_explicit_selection(self):
        urls = {"klipy": URL, "giphy": "https://media2.giphy.com/a.gif",
                "gifs_so": "https://media.gifs.so/assets/" + "a"*64 + ".gif"}
        for provider, url in urls.items():
            with self.subTest(provider=provider):
                result = client.prepare(url)
                self.assertEqual(result["provider"], provider)
                self.assertEqual(result, client.prepare(url, provider))
                for wrong in set(urls) - {provider}:
                    with self.assertRaises(client.GifError):
                        client.prepare(url, wrong)
        for url in ("https://evil.test/a.gif", "https://cdn.gifukai.com/hi/4153fc98-80d6-4526-b5e1-61986ebfb3b9.gif"):
            with self.assertRaises(client.GifError):
                client.prepare(url)


if __name__ == "__main__":
    unittest.main()
