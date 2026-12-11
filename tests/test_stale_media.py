import json
from importlib import import_module
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from test_gifukai import plugin, client, URL as GIFUKAI_URL

attachment = import_module(plugin.__name__ + ".attachment")
stale = import_module(plugin.__name__ + ".stale_media")
URL = "https://media.giphy.com/a.gif"
URL2 = "https://media.giphy.com/b.gif"
OLD = client.delivery_markdown(URL, "Powered by GIPHY")
OLD2 = client.delivery_markdown(GIFUKAI_URL, "Anime: Example Anime")
TEXT = "Que bom! Obrigada pelo elogio."


class StaleGuardTest(TestCase):
    def setUp(self):
        self.ctx = Mock()
        self.settings = {"stale_gif_guard_enabled": True, "auto_attach_enabled": True}
        self.ctx.get_config.side_effect = lambda k, d: self.settings.get(k, d)
        self.guard = attachment.AttachmentRecovery(self.ctx)
        self.key = dict(session_id="s", turn_id="t", platform="telegram")
        self.history = [{"role": "assistant", "content": "Previous reply\n\n" + OLD}]

    def begin(self, user="Gostei do GIF", history=None, **extra):
        self.guard.begin(**self.key, user_message=user,
                         conversation_history=self.history if history is None else history, **extra)

    def final(self, text):
        self.guard.after_api(**self.key, finish_reason="stop", assistant_tool_call_count=0,
                             assistant_message=SimpleNamespace(content=text))
        return self.guard.transform(**self.key, response_text=text)

    def select(self, url=URL2, attach=True):
        data = {"success": True, **client.prepare(url)}
        self.guard.after_tool(**self.key, tool_name="gif_prepare", args={"attach_to_reply": attach},
                              result=json.dumps(data), status="ok")
        return data["markdown"]

    def test_original_no_tool_replay(self):
        self.begin()
        self.assertEqual(self.final(TEXT + "\n\n" + OLD), TEXT)
        self.assertFalse(self.guard.turns)

    def test_react_history_from_all_managed_providers(self):
        for url in (URL, "https://static.klipy.com/a.gif",
                    "https://media.gifs.so/assets/" + "a"*64 + ".gif",
                    GIFUKAI_URL, "https://nekos.best/api/v2/hug/4153fc98-80d6-4526-b5e1-61986ebfb3b9.gif"):
            with self.subTest(url=url):
                tag = client.delivery_markdown(url)
                self.begin(history=[{"role": "assistant", "content": tag}])
                self.assertEqual(self.final(TEXT + "\n\n" + tag), TEXT)

    def test_current_selection_authorizes_same_url(self):
        self.begin()
        self.select(URL)
        self.assertIsNone(self.final(TEXT + "\n\n" + OLD))

    def test_stale_removed_and_new_selection_recovered(self):
        self.begin()
        new = self.select()
        self.assertEqual(self.final(TEXT + "\n\n" + OLD), TEXT + "\n\n" + new)
        self.begin()
        new = self.select()
        self.assertEqual(self.final(OLD), new)

    def test_new_and_other_media_untouched(self):
        self.begin()
        other = client.delivery_markdown(URL2) + "\n![](https://example.test/file.png)"
        self.assertIsNone(self.final(TEXT + "\n\n" + other))
        self.begin()
        self.assertEqual(self.final(TEXT + "\n\n" + OLD + "\n\n" + other),
                         TEXT + "\n\n" + other)

    def test_resend_requests_and_negative_controls(self):
        for request in ("manda o mesmo GIF de novo", "manda o mesmo GIF de novo, por favor?", "reenvia o último gif",
                        "pode mandar o gif anterior?", "send the same GIF again",
                        "resend the last gif", "manda esse de novo", "envie " + URL):
            with self.subTest(request=request):
                self.begin(request)
                self.assertIsNone(self.final(TEXT + "\n\n" + OLD))
        for request in ("Não manda o mesmo GIF de novo", "gostei do GIF anterior",
                        "manda um gif", "manda um GIF de novo", "manda gif de novo", "send a gif again", "envie um novo GIF", "analise " + URL,
                        URL, "o que significa 'manda o mesmo GIF de novo'?"):
            with self.subTest(request=request):
                self.begin(request)
                self.assertEqual(self.final(TEXT + "\n\n" + OLD), TEXT)

    def test_ambiguous_resend_does_not_select_arbitrarily(self):
        self.begin("manda o mesmo GIF de novo",
                   history=[{"role": "assistant", "content": OLD + "\n" + OLD2}])
        self.assertEqual(self.final(TEXT + "\n\n" + OLD + "\n" + OLD2), TEXT)

    def test_recent_last_gif_not_arbitrary_older_gif(self):
        history = self.history + [{"role": "assistant", "content": OLD2}]
        self.begin("manda o último GIF", history)
        self.assertEqual(self.final(TEXT + "\n\n" + OLD + "\n\n" + OLD2),
                         TEXT + "\n\n" + OLD2)

    def test_html_and_ordinary_link(self):
        self.begin()
        text = TEXT + " [link](" + URL + ")"
        self.assertEqual(self.final(text + '\n<img src="' + URL + '">'), text)

    def test_disabled_recovery_independent_guard_and_opt_out(self):
        self.settings["auto_attach_enabled"] = False
        self.begin()
        self.assertEqual(self.final(TEXT + "\n\n" + OLD), TEXT)
        self.begin()
        self.select(URL)
        self.select(URL, attach=False)
        self.assertEqual(self.final(TEXT + "\n\n" + OLD), TEXT)
        self.settings["stale_gif_guard_enabled"] = False
        self.begin()
        self.assertIsNone(self.final(TEXT + "\n\n" + OLD))

    def test_non_assistant_history_and_missing_context_not_blocked(self):
        self.begin(history=[{"role": "user", "content": OLD}, {"role": "tool", "content": OLD}])
        self.assertIsNone(self.final(TEXT + "\n\n" + OLD))

    def test_stale_only_final_nonempty(self):
        self.begin()
        self.assertEqual(self.final(OLD), "No new GIF was selected.")

    def test_multimodal_history_and_bounds(self):
        known, _ = stale.history_snapshot([{"role": "assistant",
                 "content": [{"type": "text", "text": OLD}]}], "")
        self.assertEqual(known, {stale.fingerprint(URL)})
        huge = [{"role": "assistant", "content": client.delivery_markdown(f"https://media.giphy.com/{i}.gif")}
                for i in range(1000)]
        known, _ = stale.history_snapshot(huge, "")
        self.assertLessEqual(len(known), stale.MAX_HISTORY_ASSETS)
        self.assertNotIn(stale.fingerprint("https://media.giphy.com/0.gif"), known)
