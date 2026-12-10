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
        self.assertEqual(set(tools), {"gif_search", "gif_prepare"})
        ctx.register_skill.assert_called_once()
        self.assertTrue(ctx.register_skill.call_args.args[1].is_file())
        search = tools["gif_search"]
        self.assertEqual(search["schema"]["parameters"]["properties"]["provider"]["default"], "auto")
        with patch.object(plugin, "search", return_value=[]) as mocked:
            self.assertTrue(json.loads(search["handler"]({"query": "cat"}))["success"])
            mocked.assert_called_once_with(query="cat", primary_provider="giphy", fallback_enabled=True, default_limit=10, max_results=50, gifs_so_anonymous=False)
            mocked.reset_mock()
            settings.update(primary_provider="klipy", fallback_enabled=False, default_limit=10, max_results=50, gifs_so_anonymous=False)
            self.assertTrue(json.loads(search["handler"]({"query": "cat", "provider": "giphy"}))["success"])
            mocked.assert_called_once_with(query="cat", provider="giphy", primary_provider="klipy",
                                           fallback_enabled=False, default_limit=10, max_results=50, gifs_so_anonymous=False)

    def test_safe_errors(self):
        with patch.object(plugin, "search", side_effect=plugin.GifError("safe error")):
            self.assertEqual(json.loads(plugin.search_handler({"query": "cat"})),
                             {"success": False, "error": "safe error"})
