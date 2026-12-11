"""Exercise the registered tool handlers, including live settings reads."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("gifgrep_test_plugin", ROOT / "__init__.py",
                                               submodule_search_locations=[str(ROOT)])
plugin = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = plugin
SPEC.loader.exec_module(plugin)


class PluginTest(unittest.TestCase):
    def test_registration_and_dynamic_settings(self):
        settings = {}
        ctx = Mock()
        ctx.get_config.side_effect = lambda key, default: settings.get(key, default)
        plugin.register(ctx)
        tools = {call.kwargs["name"]: call.kwargs for call in ctx.register_tool.call_args_list}
        self.assertEqual(set(tools), {"gif_search", "gif_prepare", "gif_still", "gif_sheet", "gif_inspect_batch", "gif_react"})
        ctx.register_skill.assert_called_once()
        self.assertTrue(ctx.register_skill.call_args.args[1].is_file())
        search = tools["gif_search"]
        self.assertNotIn("default", search["schema"]["parameters"]["properties"]["provider"])
        self.assertIn("cross", search["schema"]["parameters"]["properties"]["provider"]["enum"])
        with patch.object(plugin, "search", return_value=[]) as mocked:
            self.assertTrue(json.loads(search["handler"]({"query": "cat"}))["success"])
            mocked.assert_called_once_with(query="cat", primary_provider="giphy", fallback_enabled=True, default_limit=10, max_results=50, gifs_so_anonymous=False, default_mode="auto", cross_enabled=False, cross_providers=[])
            mocked.reset_mock()
            settings.update(primary_provider="klipy", fallback_enabled=False, default_limit=10, max_results=50, gifs_so_anonymous=False, default_mode="auto", cross_enabled=False, cross_providers=[])
            self.assertTrue(json.loads(search["handler"]({"query": "cat", "provider": "giphy"}))["success"])
            mocked.assert_called_once_with(query="cat", provider="giphy", primary_provider="klipy",
                                           fallback_enabled=False, default_limit=10, max_results=50, gifs_so_anonymous=False, default_mode="auto", cross_enabled=False, cross_providers=[])

    def test_delivery_tools_and_skill_require_final_block(self):
        ctx = Mock()
        plugin.register(ctx)
        tools = {call.kwargs["name"]: call.kwargs for call in ctx.register_tool.call_args_list}
        for name in ("gif_prepare", "gif_react"):
            description = tools[name]["schema"]["description"]
            self.assertIn("as the final block", description)
            self.assertIn("before writing any user-visible reply text", description)
            self.assertIn("emit only the tool call and wait for its result", description)
            self.assertIn("After all tools finish", description)
            self.assertIn("Do not write anything after it", description)
        self.assertIn("before writing any user-visible reply text", tools["gif_search"]["schema"]["description"])
        skill = (ROOT / "skills/gifgrep/SKILL.md").read_text()
        self.assertIn("Tools first, reply last.", skill)
        self.assertIn("emit tool calls only", skill)
        self.assertIn("After the last tool result", skill)
        self.assertIn("Do not extract the credit into the conversational text", skill)
        self.assertIn("This rule applies equally to gif_react and gif_prepare", skill)

    def test_safe_errors(self):
        with patch.object(plugin, "search", side_effect=plugin.GifError("safe error")):
            self.assertEqual(json.loads(plugin.search_handler({"query": "cat"})),
                             {"success": False, "error": "safe error"})

    def test_cross_response_and_config(self):
        ctx = Mock()
        settings = {"default_mode": "cross", "cross_enabled": True,
                    "cross_providers": ["giphy", "gifs_so"]}
        ctx.get_config.side_effect = lambda key, default: settings.get(key, default)
        plugin.register(ctx)
        handler = ctx.register_tool.call_args_list[0].kwargs["handler"]
        for status, success in (("ok", True), ("empty", True), ("error", False), ("not_configured", False)):
            data = {"mode": "cross", "groups": [{"provider": "giphy", "status": status, "results": []}]}
            with patch.object(plugin, "search", return_value=data) as mocked:
                self.assertEqual(json.loads(handler({"query": "cat"})), {"success": success, **data})
                self.assertEqual(mocked.call_args.kwargs["default_mode"], "cross")
                self.assertTrue(mocked.call_args.kwargs["cross_enabled"])
                self.assertEqual(mocked.call_args.kwargs["cross_providers"], ["giphy", "gifs_so"])

    def test_klipy_footer_setting(self):
        ctx = Mock()
        settings = {}
        ctx.get_config.side_effect = lambda key, default: settings.get(key, default)
        plugin.register(ctx)
        tools = {call.kwargs["name"]: call.kwargs for call in ctx.register_tool.call_args_list}
        handler = tools["gif_prepare"]["handler"]
        url = "https://static.klipy.com/a.gif"
        args = {"url": url, "provider": "klipy"}
        result = json.loads(handler(args))
        self.assertTrue(result["success"])
        self.assertEqual(result["markdown"], f"![]({url})")
        settings["klipy_message_attribution"] = True
        self.assertIn("Powered by KLIPY", json.loads(handler(args))["markdown"])
        settings["klipy_message_attribution"] = "false"
        self.assertFalse(json.loads(handler(args))["success"])

    def test_prepare_available_without_search_credentials(self):
        ctx = Mock()
        ctx.get_config.side_effect = lambda key, default: default
        plugin.register(ctx)
        tools = {call.kwargs["name"]: call.kwargs for call in ctx.register_tool.call_args_list}
        self.assertNotIn("check_fn", tools["gif_prepare"])
        self.assertNotIn("default", tools["gif_prepare"]["schema"]["parameters"]["properties"]["provider"])
        with patch.object(plugin, "available", return_value=False):
            result = json.loads(tools["gif_prepare"]["handler"]({"url": "https://media.giphy.com/a.gif"}))
        self.assertTrue(result["success"])
        self.assertEqual(result["provider"], "giphy")
        self.assertIn("Powered by GIPHY", result["markdown"])
