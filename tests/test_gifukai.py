import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("gifgrep_gifukai_test", ROOT / "__init__.py",
                                               submodule_search_locations=[str(ROOT)])
plugin = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = plugin
SPEC.loader.exec_module(plugin)
gifukai = sys.modules[SPEC.name + ".gifukai"]
client = sys.modules[SPEC.name + ".client"]
preview = sys.modules[SPEC.name + ".preview"]
URL = "https://cdn.gifukai.com/hug/4153fc98-80d6-4526-b5e1-61986ebfb3b9.gif"
ROW = {"action": "hug", "pairing": "fm", "anime": "Example Anime", "url": URL,
       "content_type": "image/gif", "size_bytes": 1000}


def opener(row):
    result = Mock()
    result.open.return_value = io.BytesIO(json.dumps(row).encode())
    return result


class GifukaiTest(unittest.TestCase):
    def test_request_and_source(self):
        with patch.object(gifukai, "build_opener", return_value=opener(ROW)) as build:
            result = gifukai.reaction("hug", "fm")
            request = build.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, "https://api.gifukai.com/v1/hug?pairing=fm")
            self.assertNotIn("Authorization", request.headers)
            self.assertEqual(result["markdown"], f"![GIF]({URL})\nAnime: Example Anime")
            self.assertEqual(result["provider"], "gifukai")
            self.assertEqual(preview._provider_for(URL), "gifukai")
            with self.assertRaises(client.GifError):
                client.prepare(URL, "gifukai")

    def test_reject_invalid_input_before_request(self):
        with patch.object(gifukai, "build_opener") as build:
            for action, pairing in (("../hug", None), ("hug", "../x"), ("arbitrary", None)):
                with self.assertRaises(client.GifError):
                    gifukai.reaction(action, pairing)
            build.assert_not_called()

    def test_malformed_data(self):
        for changes in ({"url": "https://evil.example/a.gif"}, {"url": URL.replace("/hug/", "/pat/")},
                        {"anime": ""}, {"pairing": "mm"}, {"action": "pat"}, {"content_type": "image/webp"}):
            with patch.object(gifukai, "build_opener", return_value=opener({**ROW, **changes})):
                with self.assertRaises(client.GifError):
                    gifukai.reaction("hug", "fm")

    def test_http_errors_no_retry(self):
        for status in (404, 403, 429, 503):
            with patch.object(gifukai, "build_opener") as build:
                build.return_value.open.side_effect = HTTPError("https://api.gifukai.com/v1/hug", status, "private", {}, None)
                expected = client.ProviderUnavailable if status in (429, 503) else client.GifError
                with self.assertRaises(expected):
                    gifukai.reaction("hug")
                build.return_value.open.assert_called_once()

    def test_attribution_markup_escaped(self):
        with patch.object(gifukai, "build_opener", return_value=opener({**ROW, "anime": "[click](https://bad.test) @everyone"})):
            result = gifukai.reaction("hug")
        self.assertIn("\\[click\\]", result["attribution"])
        self.assertNotIn("@everyone", result["attribution"])

    def test_native_registration_and_disable(self):
        ctx = Mock()
        settings = {}
        ctx.get_config.side_effect = lambda key, default: settings.get(key, default)
        plugin.register(ctx)
        tools = {call.kwargs["name"]: call.kwargs for call in ctx.register_tool.call_args_list}
        tool = tools["gif_react"]
        self.assertTrue(tool["check_fn"]())
        with patch.object(plugin, "reaction", return_value={"provider": "gifukai"}) as react:
            self.assertTrue(json.loads(tool["handler"]({"action": "laugh"}))["success"])
            settings["gifukai_enabled"] = False
            settings["nekos_best_enabled"] = False
            self.assertFalse(tool["check_fn"]())
            self.assertFalse(json.loads(tool["handler"]({"action": "laugh"}))["success"])
            react.assert_called_once_with(action="laugh")
