import io
import json
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from test_gifukai import plugin, client, preview

nb = plugin.nekos_best
URL = "https://nekos.best/api/v2/laugh/54e76d10-9688-4edc-8d43-d8e3c65e1718.gif"
ROW = {"anime_name": "Zombie Land Saga", "url": URL, "dimensions": {"width": 540, "height": 318}}


class NekosBestTest(unittest.TestCase):
    def test_reaction(self):
        with patch.object(nb, "build_opener") as build:
            build.return_value.open.return_value = io.BytesIO(json.dumps({"results": [ROW]}).encode())
            result = nb.reaction("laugh")
            req = build.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url, nb.ENDPOINT + "laugh?amount=1")
            self.assertNotIn("Authorization", req.headers)
            self.assertEqual(result["markdown"], f"![GIF]({URL})")
            self.assertEqual(result["source_anime"], "Zombie Land Saga")
            self.assertEqual(result["width"], 540)
            self.assertEqual(preview._provider_for(URL), "nekos_best")

    def test_invalid_action(self):
        with patch.object(nb, "build_opener") as build:
            for action in ("../laugh", "waifu", "arbitrary"):
                with self.assertRaises(client.GifError):
                    nb.reaction(action)
            build.assert_not_called()

    def test_invalid_response(self):
        for data in ([], {"results": []}, {"results": [ROW, ROW]},
                     {"results": [{**ROW, "url": URL.replace("/laugh/", "/hug/")}]},
                     {"results": [{**ROW, "url": "https://evil.test/a.gif"}]}):
            with patch.object(nb, "build_opener") as build:
                build.return_value.open.return_value = io.BytesIO(json.dumps(data).encode())
                with self.assertRaises(client.GifError):
                    nb.reaction("laugh")

    def test_no_retry(self):
        for code in (403, 429, 503):
            with patch.object(nb, "build_opener") as build:
                build.return_value.open.side_effect = HTTPError(nb.ENDPOINT, code, "private", {}, None)
                with self.assertRaises(client.GifError):
                    nb.reaction("laugh")
                build.return_value.open.assert_called_once()

    def test_provider_dispatch(self):
        ctx = Mock()
        settings = {}
        ctx.get_config.side_effect = lambda key, default: settings.get(key, default)
        plugin.register(ctx)
        handler = next(c.kwargs["handler"] for c in ctx.register_tool.call_args_list if c.kwargs["name"] == "gif_react")
        with patch.object(nb, "reaction", return_value={"provider": "nekos_best"}) as react:
            self.assertTrue(json.loads(handler({"provider": "nekos_best", "action": "laugh"}))["success"])
            self.assertFalse(json.loads(handler({"provider": "nekos_best", "action": "laugh", "pairing": "f"}))["success"])
            settings["nekos_best_enabled"] = False
            self.assertFalse(json.loads(handler({"provider": "nekos_best", "action": "laugh"}))["success"])
            react.assert_called_once_with(action="laugh")
