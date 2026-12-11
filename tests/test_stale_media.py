import json
from importlib import import_module
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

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
        return self.guard.begin(**self.key, user_message=user,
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

    def test_deduplication_preserves_first_eligible_tag_and_other_media(self):
        self.begin(history=[])
        self.select(URL)
        text = TEXT + "\n\n" + OLD + '\n<img src="' + URL + '">' + "\n\n![](https://example.test/image.png)"
        self.assertEqual(self.final(text), TEXT + "\n\n" + OLD + "\n\n![](https://example.test/image.png)")
        self.begin("manda o mesmo GIF de novo")
        self.assertEqual(self.final(TEXT + "\n\n" + OLD + "\n\n" + OLD), TEXT + "\n\n" + OLD)

    def test_distinct_gifs_and_other_images_are_not_deduplicated(self):
        self.begin(history=[])
        other = client.delivery_markdown(URL2)
        image = "![](https://example.test/image.png)"
        text = TEXT + "\n\n" + OLD + "\n" + other + "\n" + image + "\n" + image
        self.assertIsNone(self.final(text))

    def test_current_fresh_optout_blocks_manual_embedding_and_aliases(self):
        for url in (URL, GIFUKAI_URL):
            with self.subTest(url=url):
                self.begin(history=[])
                if url == URL:
                    tag = self.select(url, attach=False)
                else:
                    tag = OLD2
                    data = dict(success=True, provider="gifukai", url=url, attribution="Anime: Example Anime", markdown=tag)
                    self.guard.after_tool(**self.key, tool_name="gif_react", args={"attach_to_reply": False},
                                          result=json.dumps(data), status="ok")
                self.assertEqual(self.final(TEXT + "\n\n" + tag + "\n![](" + url + "?variant=1)"), TEXT)

    def test_optout_then_reselect_and_exact_url_authorization(self):
        self.begin(history=[])
        self.select(URL + "?variant=1")
        self.select(URL, attach=False)
        self.select(URL + "?variant=2")
        tag = client.delivery_markdown(URL + "?variant=2", "Powered by GIPHY")
        self.assertEqual(self.final(TEXT + "\n\n" + OLD + "\n\n" +
                                    client.delivery_markdown(URL + "?variant=1") + "\n\n" + tag),
                         TEXT + "\n\n" + tag)

    def test_query_variants_for_all_providers_and_exact_resend(self):
        urls = (URL, "https://static.klipy.com/a.gif", "https://media.gifs.so/assets/" + "a"*64 + ".gif",
                GIFUKAI_URL, "https://nekos.best/api/v2/hug/4153fc98-80d6-4526-b5e1-61986ebfb3b9.gif")
        for url in urls:
            with self.subTest(url=url):
                tag = client.delivery_markdown(url)
                variant = client.delivery_markdown(url + "?tracking=1")
                self.assertEqual(stale.fingerprint(url), stale.fingerprint(url + "?tracking=1"))
                self.begin(history=[{"role": "assistant", "content": tag}])
                self.assertEqual(self.final(TEXT + "\n\n" + variant), TEXT)
                self.begin("manda o mesmo GIF de novo", history=[{"role": "assistant", "content": tag}])
                self.assertEqual(self.final(TEXT + "\n\n" + variant + "\n\n" + tag), TEXT + "\n\n" + tag)

    def test_query_variants_do_not_merge_distinct_assets_or_hosts(self):
        self.assertNotEqual(stale.fingerprint(URL), stale.fingerprint(URL2))
        self.assertNotEqual(stale.fingerprint(URL), stale.fingerprint("https://media1.giphy.com/a.gif"))
        for bad in ("http://media.giphy.com/a.gif", "https://media.giphy.com.evil.test/a.gif",
                    "https://user@media.giphy.com/a.gif", "https://media.giphy.com:444/a.gif",
                    "https://media.giphy.com/a.gif#fragment"):
            self.assertIsNone(stale.fingerprint(bad))
        self.begin()
        tag = client.delivery_markdown(URL + "?new=1", "Powered by GIPHY")
        self.select(URL + "?new=1")
        self.assertIsNone(self.final(TEXT + "\n\n" + tag))

    def test_named_tool_only_history_and_explicit_url_reselection(self):
        data = dict(success=True, **client.prepare(URL))
        h = [{"role": "tool", "name": "gif_prepare", "content": json.dumps(data)}]
        self.begin(history=h)
        self.assertEqual(self.final(TEXT + "\n\n" + OLD), TEXT)
        self.begin("manda o último GIF", history=h)
        self.assertEqual(self.final(TEXT + "\n\n" + OLD), TEXT)
        self.begin("envie " + URL, history=h)
        self.assertIsNone(self.final(TEXT + "\n\n" + OLD))
        self.begin(history=h)
        self.select(URL)
        self.assertIsNone(self.final(TEXT + "\n\n" + OLD))

    def test_call_id_tool_history_and_malformed_or_unrelated_results(self):
        data = dict(success=True, **client.prepare(URL))
        call = {"role": "assistant", "tool_calls": [{"id": "x", "function": {"name": "gif_prepare"}}]}
        result = {"role": "tool", "tool_call_id": "x", "content": json.dumps(data)}
        self.begin(history=[call, result])
        self.assertEqual(self.final(TEXT + "\n\n" + OLD), TEXT)
        for h in ([{**result, "name": "terminal"}, call], [dict(result, content="bad JSON"), call],
                  [{"role": "tool", "name": "terminal", "content": json.dumps(data)}],
                  [{"role": "tool", "name": "gif_prepare", "content": json.dumps(dict(data, success=False))}],
                  [{"role": "tool", "name": "gif_prepare", "content": json.dumps(dict(data, markdown="invalid"))}]):
            self.begin(history=h)
            self.assertIsNone(self.final(TEXT + "\n\n" + OLD))

    def test_search_history_flat_and_cross_not_resend_target(self):
        result = {"success": True, "results": [{"provider": "giphy", "url": URL}]}
        cross = {"success": True, "groups": [{"provider": "giphy", "status": "ok", "results": result["results"]},
                    {"provider": "klipy", "status": "error", "results": [{"provider": "klipy", "url": "https://static.klipy.com/a.gif"}]}]}
        for data in (result, cross):
            h = [{"role": "tool", "tool_name": "gif_search", "content": json.dumps(data)}]
            self.begin("manda o último GIF", history=h)
            self.assertEqual(self.final(TEXT + "\n\n" + OLD), TEXT)
            self.begin(history=h + [{"role": "assistant", "content": OLD2}])
            self.assertEqual(self.final(TEXT + "\n\n" + OLD + "\n\n" + OLD2), TEXT)
            self.begin("manda o último GIF", history=[{"role": "assistant", "content": OLD2}] + h)
            self.assertEqual(self.final(TEXT + "\n\n" + OLD + "\n\n" + OLD2), TEXT + "\n\n" + OLD2)

    def test_unresolved_resend_blocks_even_new_selection_and_adds_context(self):
        data = dict(success=True, **client.prepare(URL))
        histories = ([], [{"role": "tool", "name": "gif_prepare", "content": json.dumps(data)}],
                     [{"role": "assistant", "content": OLD + "\n" + OLD2}])
        for history in histories:
            for user in ("manda o último GIF", "reenvia o último GIF", "send the last GIF again"):
                with self.subTest(history=history, user=user):
                    context = self.begin(user, history)
                    self.assertIn("Ask which GIF", context["context"])
                    new = self.select(URL2)
                    self.assertEqual(self.final(TEXT + "\n\n" + new), TEXT)
                    self.begin(user, history)
                    self.select(URL2)
                    self.assertIsNone(self.final(TEXT))

    def test_new_or_exact_resend_remains_available(self):
        self.assertIsNone(self.begin("manda o mesmo GIF de novo"))
        self.assertIsNone(self.final(TEXT + "\n\n" + OLD))
        self.assertIsNone(self.begin("manda um GIF de novo", history=[]))
        new = self.select(URL2)
        self.assertEqual(self.final(TEXT), TEXT + "\n\n" + new)
        self.assertIsNone(self.begin("manda esse de novo", history=[]))
        self.assertIsNone(self.final(TEXT))

    def test_selection_overflow_fails_closed_and_preserves_other_media(self):
        self.begin(history=[])
        with patch.object(attachment, "MAX_TURN_SELECTIONS", 2):
            self.select(URL)
            self.select(URL2, attach=False)
            self.select(URL)
        image = "![](https://example.test/image.png)"
        self.assertEqual(self.final(TEXT + "\n\n" + OLD + "\n\n" + image), TEXT + "\n\n" + image)

    def test_multimodal_history_and_bounds(self):
        known, _ = stale.history_snapshot([{"role": "assistant",
                 "content": [{"type": "text", "text": OLD}]}], "")
        self.assertEqual(known, {stale.fingerprint(URL)})
        huge = [{"role": "assistant", "content": client.delivery_markdown(f"https://media.giphy.com/{i}.gif")}
                for i in range(1000)]
        known, _ = stale.history_snapshot(huge, "")
        self.assertLessEqual(len(known), stale.MAX_HISTORY_ASSETS)
        self.assertNotIn(stale.fingerprint("https://media.giphy.com/0.gif"), known)
