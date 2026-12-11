import base64
import contextvars
from io import BytesIO
import json
import threading
import unittest
from unittest.mock import Mock, patch
import sys
from PIL import Image
from test_preview import preview, GifError, vision_modules

URLS = ["https://media.giphy.com/a.gif", "https://media.giphy.com/b.gif",
        "https://media.giphy.com/c.gif", "https://media.giphy.com/d.gif"]


def png():
    buffer = BytesIO()
    with Image.new("RGB", (100, 50), "red") as image:
        image.save(buffer, format="PNG")
    return buffer.getvalue()


class BatchTest(unittest.TestCase):
    def test_limits(self):
        self.assertEqual(preview.MAX_GIF_BYTES, 15 * 1024 * 1024)
        self.assertEqual(preview.download_limit(20), 20 * 1024 * 1024)
        for invalid in (0, 21, True, "15", 15.5):
            with self.assertRaises(GifError):
                preview.download_limit(invalid)

    def test_parallel_preparation_and_one_dispatch(self):
        tag = contextvars.ContextVar("tag", default="missing")
        tag.set("scope")
        barrier = threading.Barrier(2, timeout=4)
        def download(url, max_bytes):
            self.assertEqual(tag.get(), "scope")
            self.assertEqual(max_bytes, 15 * 1024 * 1024)
            barrier.wait()
            return b"fixture"
        with patch.dict(sys.modules, vision_modules()), patch.object(preview.shutil, "which", return_value="/bin/gifgrep"), \
             patch.object(preview, "_download", side_effect=download), patch.object(preview, "extract_png", return_value=png()):
            ctx = Mock()
            ctx.dispatch_tool.return_value = {"_multimodal": True, "content": [{"type": "text", "text": "image"}]}
            result = preview.inspect_batch(ctx, urls=URLS)
            self.assertTrue(result["_multimodal"])
            ctx.dispatch_tool.assert_called_once()
            payload = ctx.dispatch_tool.call_args.args[1]["image_url"]
            with Image.open(BytesIO(base64.b64decode(payload.split(",")[1]))) as image:
                self.assertEqual(image.size, (1440, 1440))
            self.assertIn('"candidate": 4', result["content"][0]["text"])

    def test_partial_and_all_failures(self):
        with patch.dict(sys.modules, vision_modules()), patch.object(preview.shutil, "which", return_value="/bin/gifgrep"), \
             patch.object(preview, "_download", side_effect=lambda url, _: (_ for _ in ()).throw(GifError("too big")) if url == URLS[0] else b"fixture"), \
             patch.object(preview, "extract_png", return_value=png()):
            ctx = Mock()
            ctx.dispatch_tool.return_value = '{"analysis":"candidate 2"}'
            data = json.loads(preview.inspect_batch(ctx, urls=URLS[:2]))
            self.assertEqual([r["status"] for r in data["candidates"]], ["error", "ok"])
            self.assertEqual(data["analysis"], "candidate 2")
        with patch.dict(sys.modules, vision_modules()), patch.object(preview.shutil, "which", return_value="/bin/gifgrep"), \
             patch.object(preview, "_download", side_effect=GifError("too big")):
            ctx = Mock()
            data = json.loads(preview.inspect_batch(ctx, urls=URLS[:2]))
            self.assertFalse(data["success"])
            ctx.dispatch_tool.assert_not_called()

    def test_malformed_and_cross_gates(self):
        with patch.dict(sys.modules, vision_modules()), patch.object(preview, "_download") as download:
            for urls in ([], URLS + ["https://media.giphy.com/e.gif"], [URLS[0]]*2,
                         ["https://evil.example/a.gif"], [URLS[0], "https://static.klipy.com/a.gif"]):
                with self.assertRaises(GifError):
                    preview.inspect_batch(Mock(), urls=urls)
            download.assert_not_called()

    def test_configured_limit_forwarding(self):
        with patch.dict(sys.modules, vision_modules()), patch.object(preview.shutil, "which", return_value="/bin/gifgrep"), \
             patch.object(preview, "_download", return_value=b"fixture") as download, \
             patch.object(preview, "extract_png", return_value=png()):
            ctx = Mock()
            ctx.dispatch_tool.return_value = '{"analysis":"ok"}'
            preview.inspect_batch(ctx, urls=URLS[:1], max_download_mib=20)
            download.assert_called_once_with(URLS[0], 20 * 1024 * 1024)

    def test_vision_response_contract_errors_keep_candidate_statuses(self):
        with patch.dict(sys.modules, vision_modules()), patch.object(preview.shutil, "which", return_value="/bin/gifgrep"), \
             patch.object(preview, "_download", return_value=b"fixture"), patch.object(preview, "extract_png", return_value=png()):
            ctx = Mock()
            for invalid in (None, "not JSON", "[]", {"_multimodal": True}, {"_multimodal": True, "content": "invalid"}):
                ctx.dispatch_tool.return_value = invalid
                result = json.loads(preview.inspect_batch(ctx, urls=URLS[:1]))
                self.assertFalse(result["success"])
                self.assertEqual(result["candidates"][0]["status"], "ok")
            ctx.dispatch_tool.return_value = {"success": False, "error": "vision unavailable"}
            result = json.loads(preview.inspect_batch(ctx, urls=URLS[:1]))
            self.assertEqual(result["error"], "vision unavailable")
            ctx.dispatch_tool.return_value = {"_multimodal": True, "content": [{"type": "text", "text": "visible"}], "text_summary": None}
            result = preview.inspect_batch(ctx, urls=URLS[:1])
            self.assertTrue(result["_multimodal"])
            self.assertIn("GIF candidate preparation", result["text_summary"])

    def test_cross_opt_in(self):
        urls = [URLS[0], "https://static.klipy.com/a.gif"]
        with patch.dict(sys.modules, vision_modules()), patch.object(preview.shutil, "which", return_value="/bin/gifgrep"), \
             patch.object(preview, "_download", return_value=b"fixture"), patch.object(preview, "extract_png", return_value=png()):
            ctx = Mock()
            ctx.dispatch_tool.return_value = '{"analysis":"candidate 2"}'
            result = json.loads(preview.inspect_batch(ctx, urls=urls, cross_enabled=True,
                                                      cross_providers=["giphy", "klipy"]))
            self.assertEqual([r["provider"] for r in result["candidates"]], ["giphy", "klipy"])
            ctx.dispatch_tool.assert_called_once()
