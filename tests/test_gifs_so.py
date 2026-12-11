import io
import json
import os
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import urlsplit, parse_qs
import client

URL = "https://media.gifs.so/assets/" + "a" * 64 + ".gif"
SOURCE = "https://gifs.so/g/cat-laugh"
ITEM = {"gifUrl": URL, "title": "Cat", "width": 480, "height": 360, "sourceUrl": SOURCE}


def response(items=None):
    stream = io.BytesIO(json.dumps({"items": [ITEM] if items is None else items,
                                    "sponsors": [{"gifUrl": URL, "title": "Sponsored"}]}).encode())
    opener = Mock()
    opener.open.return_value = stream
    return opener


@patch.dict(os.environ, {}, clear=True)
class GifsSoTest(unittest.TestCase):
    @patch("client.build_opener")
    def test_anonymous_opt_in_and_default_limit(self, build):
        build.return_value = opener = response()
        with self.assertRaises(client.GifError):
            client.search("cat", "gifs_so")
        build.assert_not_called()
        rows = client.search("cat", "gifs_so", gifs_so_anonymous=True)
        req = opener.open.call_args.args[0]
        self.assertEqual(parse_qs(urlsplit(req.full_url).query), {"query": ["cat"], "limit": ["10"]})
        self.assertIsNone(req.get_header("X-api-key"))
        self.assertEqual(rows, [{"provider": "gifs_so", "title": "Cat", "url": URL,
                                 "width": 480, "height": 360, "source_url": SOURCE}])
        self.assertIn("Powered by GIFs.so", client.prepare(URL, "gifs_so")["markdown"])

    @patch("client.shutil.which", return_value=None)
    @patch("client.build_opener")
    @patch.dict(os.environ, {"GIFS_API_KEY": "test-gifs-key"})
    def test_key_without_cli(self, build, which):
        build.return_value = opener = response()
        rows = client.search("cat", limit=50)
        req = opener.open.call_args.args[0]
        self.assertEqual(req.get_header("X-api-key"), "test-gifs-key")
        self.assertNotIn("test-gifs-key", req.full_url)
        self.assertEqual(parse_qs(urlsplit(req.full_url).query)["limit"], ["50"])
        self.assertEqual(rows[0]["provider"], "gifs_so")
        which.assert_not_called()

    @patch("client.build_opener")
    def test_http_failures(self, build):
        opener = build.return_value
        for status in (401, 403, 302, 429, 503):
            opener.reset_mock()
            opener.open.side_effect = HTTPError("https://gifs.so", status, "private", {}, None)
            expected = client.ProviderUnavailable if status in (429, 503) else client.GifError
            with self.assertRaises(expected) as error:
                client.search("cat", "gifs_so", gifs_so_anonymous=True)
            self.assertNotIn("private", str(error.exception))
            self.assertEqual(opener.open.call_count, 1)
            if status not in (429, 503):
                self.assertNotIsInstance(error.exception, client.ProviderUnavailable)

    @patch("client.build_opener")
    def test_empty_and_invalid_media(self, build):
        build.return_value = response([{"gifUrl": "https://evil.example/a.gif"}, {"gifUrl": URL}, {"gifUrl": URL}])
        self.assertEqual(len(client.search("cat", "gifs_so", gifs_so_anonymous=True)), 1)
        build.return_value = response([])
        self.assertEqual(client.search("cat", "gifs_so", gifs_so_anonymous=True), [])

    def test_strict_cdn(self):
        self.assertTrue(client.media_url(URL, "gifs_so"))
        for bad in (URL+"?x=1", URL.replace(".gif", ".mp4"), URL.replace("media.gifs.so", "evil.example"),
                    "https://media.gifs.so/assets/a.gif"):
            self.assertFalse(client.media_url(bad, "gifs_so"))

    @patch("client._search_provider")
    @patch("client.shutil.which", return_value="/usr/bin/gifgrep")
    @patch("client._search_gifs_so")
    @patch.dict(os.environ, {"GIPHY_API_KEY": "a-key", "KLIPY_API_KEY": "b-key", "GIFS_API_KEY": "c-key"})
    def test_third_fallback(self, direct, which, cli):
        cli.side_effect = [[], client.ProviderUnavailable("temporary")]
        direct.return_value = [{"provider": "gifs_so", "url": URL}]
        self.assertEqual(client.search("cat")[0]["provider"], "gifs_so")
        self.assertEqual([c.args[2] for c in cli.call_args_list], ["giphy", "klipy"])
        direct.assert_called_once_with("cat", 10, anonymous=False)

    @patch("client._search_gifs_so")
    def test_configured_limits(self, direct):
        direct.return_value = []
        client.search("cat", "gifs_so", default_limit=3, max_results=5, gifs_so_anonymous=True)
        direct.assert_called_once_with("cat", 3, anonymous=True)
        for kwargs in ({"limit": 6, "max_results": 5, "default_limit": 3},
                       {"limit": 51}, {"default_limit": 51}, {"max_results": True}):
            with self.assertRaises(client.GifError):
                client.search("cat", "gifs_so", gifs_so_anonymous=True, **kwargs)

    @patch("client.build_opener")
    def test_original_source_credit_survives_search_and_prepare(self, build):
        source = "https://tenor.com/view/cat-insult-gif-14907073188805141121"
        build.return_value = response([{**ITEM, "sourceUrl": source}])
        row = client.search("cat", "gifs_so", gifs_so_anonymous=True)[0]
        self.assertEqual(row["source_url"], source)
        result = client.prepare(row["url"], row["provider"], source_url=row["source_url"])
        self.assertEqual(result["source_url"], source)
        self.assertEqual(result["markdown"], f"Powered by GIFs.so\n[Source]({source})\n![GIF]({row['url']})")

    def test_source_url_rejects_injection_and_arbitrary_hosts(self):
        for source in ("https://tenor.com.evil.test/view/cat", "https://tenor.com@evil.test/view/cat",
                       "https://tenor.com/view/cat?redirect=bad", "https://tenor.com/view/../cat",
                       "https://gifs.so/g/cat)\n[x](https://evil.test", "http://tenor.com/view/cat"):
            with self.subTest(source=source):
                self.assertNotIn("source_url", client._normalize([{"url": URL, "source_url": source}], "gifs_so", 1, "")[0])
                with self.assertRaises(client.GifError):
                    client.prepare(URL, "gifs_so", source_url=source)
        with self.assertRaises(client.GifError):
            client.prepare("https://media.giphy.com/a.gif", "giphy", source_url=SOURCE)

    @patch("client.shutil.which", return_value=None)
    @patch("client._search_gifs_so", return_value=[{"provider": "gifs_so"}])
    @patch.dict(os.environ, {"GIPHY_API_KEY": "fake-giphy", "GIFS_API_KEY": "fake-rest"})
    def test_missing_cli_does_not_block_rest_auto(self, rest, which):
        self.assertEqual(client.search("cat"), [{"provider": "gifs_so"}])
        rest.assert_called_once_with("cat", 10, anonymous=False)
        rest.reset_mock()
        for kwargs in ({"provider": "giphy"}, {"fallback_enabled": False}):
            with self.assertRaisesRegex(client.GifError, "not installed"):
                client.search("cat", **kwargs)
        rest.assert_not_called()
        groups = client.search("cat", "cross", cross_enabled=True, cross_providers=["giphy", "gifs_so"])["groups"]
        self.assertEqual([g["status"] for g in groups], ["not_configured", "ok"])
        rest.assert_called_once()
