import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from test_gifukai import plugin, client
from importlib import import_module

mod = import_module(plugin.__name__ + ".attachment")
URL = "https://media.giphy.com/a.gif"
URL2 = "https://media.giphy.com/b.gif"
TEXT = "Boa madrugada! Como você está?"


class AttachmentTest(TestCase):
    def setUp(self):
        self.ctx = Mock()
        self.enabled = True
        self.ctx.get_config.side_effect = lambda k, d: self.enabled if k == "auto_attach_enabled" else d
        self.recovery = mod.AttachmentRecovery(self.ctx)
        self.key = {"session_id": "session-a", "turn_id": "turn-a", "platform": "telegram"}
        self.recovery.begin(**self.key)

    def prepare(self, url=URL, key=None, args=None, status="ok", data=None):
        if data is None:
            data = {"success": True, **client.prepare(url)}
        self.recovery.after_tool(tool_name="gif_prepare", args={} if args is None else args,
                                 result=json.dumps(data), status=status, **(key or self.key))
        return data

    def final(self, text=TEXT, key=None, reason="stop", tools=0):
        key = key or self.key
        self.recovery.after_api(assistant_message=SimpleNamespace(content=text),
                                finish_reason=reason, assistant_tool_call_count=tools, **key)
        return self.recovery.transform(response_text=text, **key)

    def test_recover_exact_caption_only_once(self):
        data = self.prepare()
        self.assertEqual(self.final(), TEXT + "\n\n" + data["markdown"])
        self.assertIsNone(self.final())
        self.assertFalse(self.recovery.turns)

    def test_failed_first_call_then_success(self):
        self.prepare(status="error", data={"success": False})
        data = self.prepare()
        self.assertEqual(self.final(), TEXT + "\n\n" + data["markdown"])

    def test_no_duplicate_or_override_existing_media(self):
        for text in (TEXT + "\n" + client.prepare(URL)["markdown"], TEXT + " " + URL,
                     TEXT + "\n![](https://example.test/other.png)", TEXT + "\nMEDIA:/tmp/file.png"):
            with self.subTest(text=text):
                self.recovery.begin(**self.key)
                self.prepare()
                self.assertIsNone(self.final(text))

    def test_distinct_candidates_ambiguous_but_repeat_same_ok(self):
        self.prepare()
        self.prepare(URL2)
        self.assertIsNone(self.final())
        self.recovery.begin(**self.key)
        data = self.prepare()
        self.prepare()
        self.assertEqual(self.final(), TEXT + "\n\n" + data["markdown"])

    def test_distinct_successes_remain_ambiguous_across_a_failure(self):
        self.prepare()
        self.prepare(status="error", data={"success": False})
        self.prepare(URL2)
        self.assertIsNone(self.final())

    def test_distinct_turns_in_one_session_cannot_overwrite_each_other(self):
        data = self.prepare()
        other = {**self.key, "turn_id": "turn-b"}
        self.recovery.begin(**other)
        second = self.prepare(URL2, key=other)
        self.assertEqual(self.final(), TEXT + "\n\n" + data["markdown"])
        self.assertEqual(self.final(key=other), TEXT + "\n\n" + second["markdown"])

    def test_opt_out_failure_disabled_and_inspection(self):
        self.prepare()
        self.prepare(args={"attach_to_reply": False})
        self.assertIsNone(self.final())
        self.recovery.begin(**self.key)
        self.prepare()
        self.prepare(status="error", data={"success": False})
        self.assertIsNone(self.final())
        self.recovery.begin(**self.key)
        self.recovery.after_tool(tool_name="gif_search", args={}, status="ok",
                                 result=json.dumps({"success": True, **client.prepare(URL)}), **self.key)
        self.assertIsNone(self.final())
        self.recovery.begin(**self.key)
        self.prepare()
        self.enabled = False
        self.assertIsNone(self.final())

    def test_abnormal_empty_or_silent_final(self):
        for text, reason, tools in ((TEXT, "length", 0), (TEXT, "stop", 1), ("", "stop", 0),
                                    ("NO_REPLY", "stop", 0), ("[静默]", "stop", 0),
                                    ("[SILENT]", "stop", 0), ("(empty)", "stop", 0)):
            with self.subTest(text=text, reason=reason, tools=tools):
                self.recovery.begin(**self.key)
                self.prepare()
                self.assertIsNone(self.final(text, reason=reason, tools=tools))

    def test_mismatched_or_recovered_error_text(self):
        self.prepare()
        self.recovery.after_api(assistant_message=SimpleNamespace(content=TEXT),
                                finish_reason="stop", assistant_tool_call_count=0, **self.key)
        self.assertIsNone(self.recovery.transform(response_text="Provider failed", **self.key))
        self.recovery.begin(**self.key)
        self.prepare()
        self.recovery.after_api(assistant_message=SimpleNamespace(content=TEXT),
                                finish_reason="stop", assistant_tool_call_count=0, **self.key)
        self.recovery.before_api(**self.key)
        self.assertIsNone(self.recovery.transform(response_text=TEXT, **self.key))

    def test_missing_id_subagent_and_other_surface(self):
        for key, extra in (
            ({**self.key, "turn_id": ""}, {}),
            ({**self.key, "session_id": "child"}, {"parent_session_id": "parent"}),
            ({**self.key, "session_id": "discord", "platform": "discord"}, {}),
        ):
            self.recovery.begin(**key, **extra)
            self.prepare(key=key)
            self.assertIsNone(self.final(key=key))

    def test_parallel_turns_are_isolated(self):
        def work(i):
            key = {"session_id": f"s-{i}", "turn_id": f"t-{i}", "platform": "telegram"}
            self.recovery.begin(**key)
            data = self.prepare(f"https://media.giphy.com/{i}.gif", key=key)
            return self.final(key=key) == TEXT + "\n\n" + data["markdown"]
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertTrue(all(pool.map(work, range(40))))
        self.assertEqual(len(self.recovery.turns), 1)

    def test_cleanup_expiry_and_bounds(self):
        self.prepare()
        self.recovery.end(**self.key)
        self.assertIsNone(self.final())
        self.recovery.begin(**self.key)
        self.prepare()
        self.recovery.finalize(session_id=self.key["session_id"])
        self.assertIsNone(self.final())
        self.recovery.begin(**self.key)
        self.prepare()
        with patch.object(mod, "monotonic", return_value=mod.monotonic() + mod.TTL + 1):
            self.assertIsNone(self.final())
        with patch.object(mod, "MAX_TURNS", 3):
            for i in range(7):
                self.recovery.begin(session_id=str(i), turn_id="t", platform="telegram")
            self.assertEqual(len(self.recovery.turns), 3)

    def test_malformed_tool_result_and_interim_media(self):
        data = self.prepare()
        self.prepare(data={**data, "markdown": "![](https://evil.test/a.gif)"})
        self.assertIsNone(self.final())
        self.recovery.begin(**self.key)
        self.prepare()
        self.recovery.interim(text=data["markdown"], **self.key)
        self.assertIsNone(self.final())

    def test_registered_hook_contract_and_tool_opt_out(self):
        ctx = Mock()
        ctx.get_config.side_effect = lambda k,d: d
        plugin.register(ctx)
        hooks = {c.args[0]: c.args[1] for c in ctx.register_hook.call_args_list}
        self.assertEqual(set(hooks), {"pre_llm_call", "pre_api_request", "post_api_request",
                                     "api_request_error", "post_tool_call", "on_interim_message",
                                     "transform_llm_output", "on_session_end", "on_session_finalize"})
        self.assertTrue(all(not c.kwargs.get("hold_stream") for c in ctx.register_hook.call_args_list))
        tools = {c.kwargs["name"]: c.kwargs for c in ctx.register_tool.call_args_list}
        for name in ("gif_prepare", "gif_react"):
            self.assertIn("attach_to_reply", tools[name]["schema"]["parameters"]["properties"])
        handler = tools["gif_prepare"]["handler"]
        self.assertTrue(json.loads(handler({"url": URL, "attach_to_reply": False}))["success"])
        self.assertFalse(json.loads(handler({"url": URL, "attach_to_reply": "false"}))["success"])
