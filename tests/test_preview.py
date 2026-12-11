"""Synthetic GIFs, no provider credentials or external model calls."""
import base64
import importlib.util
from io import BytesIO
from PIL import Image
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("gifgrep_preview_test", ROOT / "__init__.py",
                                               submodule_search_locations=[str(ROOT)])
plugin = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = plugin
SPEC.loader.exec_module(plugin)
preview = sys.modules[SPEC.name + ".preview"]
GifError = preview.GifError


def gif(count=2, width=1, height=1):
    header = b"GIF89a" + struct.pack("<HHBBB", width, height, 0x80, 0, 0) + b"\x00\x00\x00\xff\xff\xff"
    descriptor = b"\x2c" + struct.pack("<HHHHB", 0, 0, 1, 1, 0)
    frames = b"".join(b"\x21\xf9\x04\x00\x0a\x00\x00\x00" + descriptor +
                      b"\x02\x02" + (b"\x44\x01" if i % 2 == 0 else b"\x4c\x01") + b"\x00"
                      for i in range(count))
    return header + frames + b"\x3b"


def png_fixture(size=(4, 1)):
    buffer = BytesIO()
    with Image.new("RGB", size, "red") as image:
        image.save(buffer, format="PNG")
    return buffer.getvalue()


def vision_modules(available=True):
    tools = types.ModuleType("tools")
    tools.__path__ = []
    registry_module = types.ModuleType("tools.registry")
    registry_module.registry = Mock()
    registry_module.registry.get_definitions.return_value = ([{"type": "function", "function": {"name": "vision_analyze"}}] if available else [])
    return {"tools": tools, "tools.registry": registry_module}


class PreviewTest(unittest.TestCase):
    def test_gif_info(self):
        self.assertEqual(preview._gif_info(gif()), (1, 1, 2))
        for data in (b"not gif", gif()[:-1], gif(0), gif(width=1025), gif(513),
                     gif(33, width=1024, height=1024), gif() + b"x" * preview.MAX_GIF_BYTES):
            with self.assertRaises(GifError):
                preview._gif_info(data)

    def test_download_checks_deadline_on_transport_chunks(self):
        tools = types.ModuleType("tools")
        tools.__path__ = []
        url_safety = types.ModuleType("tools.url_safety")
        website_policy = types.ModuleType("tools.website_policy")
        website_policy.check_website_access = Mock(return_value=None)
        response = Mock(status_code=200, headers={})
        response.iter_raw.return_value = iter([b"a", b"b"])
        client = Mock()
        client.stream.return_value = Mock()
        client.stream.return_value.__enter__ = Mock(return_value=response)
        client.stream.return_value.__exit__ = Mock(return_value=False)
        wrapper = Mock()
        wrapper.__enter__ = Mock(return_value=client)
        wrapper.__exit__ = Mock(return_value=False)
        url_safety.create_ssrf_safe_client = Mock(return_value=wrapper)
        with patch.dict(sys.modules, {"tools": tools, "tools.url_safety": url_safety,
                                     "tools.website_policy": website_policy}), \
             patch.object(preview.time, "monotonic", side_effect=[0, 1, 21]):
            with self.assertRaisesRegex(GifError, "timed out"):
                preview._download("https://media.giphy.com/a.gif")
        response.iter_raw.assert_called_once_with()
        self.assertFalse(url_safety.create_ssrf_safe_client.call_args.kwargs["follow_redirects"])
        self.assertFalse(url_safety.create_ssrf_safe_client.call_args.kwargs["trust_env"])

    def test_missing_private_safety_helpers_fail_closed(self):
        modules = {"tools.website_policy": None, "tools.image_source": None, "tools.context": None}
        with patch.dict(sys.modules, modules):
            with self.assertRaisesRegex(GifError, "safe media download helpers"):
                preview._download("https://media.giphy.com/a.gif")
            with self.assertRaisesRegex(GifError, "safe local media resolver"):
                preview._local("/tmp/example.gif", None)

    def test_input_limits_before_io(self):
        with patch.dict(sys.modules, vision_modules()), patch.object(preview, "_download") as get:
            for kwargs in ({"at": -1}, {"at": float("nan")}, {"at": True}, {"at": 10**1000}, {"question": "x"*501}):
                with self.assertRaises(GifError):
                    preview.inspect(Mock(), "still", url="https://media.giphy.com/a.gif", **kwargs)
            get.assert_not_called()

    def test_url_allowlist(self):
        for url in ("https://media.giphy.com/a.gif", "https://static.klipy.com/a.gif",
                    "https://media.gifs.so/assets/" + "a"*64 + ".gif"):
            self.assertIn(preview._provider_for(url), preview.KEYS)
        for url in ("http://media.giphy.com/a.gif", "https://localhost/a.gif",
                    "https://media.giphy.com.evil.example/a.gif", "file:///etc/passwd",
                    "https://media.giphy.com@127.0.0.1/a.gif"):
            with self.assertRaises(GifError):
                preview._provider_for(url)

    def test_extract_args_and_cleanup(self):
        with patch.object(preview.shutil, "which", return_value="/bin/gifgrep"), \
             patch.object(preview, "run_bounded") as run:
            run.return_value = subprocess.CompletedProcess([], 0, png_fixture(), b"")
            preview.extract_png(gif(), "sheet", frames=2, cols=2)
            args = run.call_args.args[0]
            self.assertEqual(args[1], "sheet")
            self.assertEqual(args[3:], ["--frames", "2", "--cols", "2", "--padding", "2", "-o", "-"])
            self.assertFalse(Path(args[2]).exists())
            self.assertEqual(run.call_args.kwargs["timeout"], 20)
            self.assertNotIn("GIPHY_API_KEY", run.call_args.kwargs["env"])
            run.side_effect = subprocess.TimeoutExpired(args, 20)
            with self.assertRaises(GifError):
                preview.extract_png(gif(), "still")
            self.assertFalse(Path(run.call_args.args[0][2]).exists())

    def test_cli_rejects_corrupt_and_unexpected_png(self):
        valid = png_fixture()
        with patch.object(preview.shutil, "which", return_value="/bin/gifgrep"), patch.object(preview, "run_bounded") as run:
            for invalid in (valid[:8], valid[:40], png_fixture((5, 1)), png_fixture((1, 2))):
                with self.subTest(size=len(invalid)):
                    run.return_value = subprocess.CompletedProcess([], 0, invalid, b"")
                    with self.assertRaises(GifError):
                        preview.extract_png(gif(), "sheet", frames=2, cols=2)
            run.return_value = subprocess.CompletedProcess([], 0, valid, b"")
            self.assertEqual(preview.extract_png(gif(), "sheet", frames=2, cols=2), valid)

    def test_native_vision_dispatch(self):
        with patch.dict(sys.modules, vision_modules()), patch.object(preview.shutil, "which", return_value="/bin/gifgrep"), \
             patch.object(preview, "_download", return_value=gif()), patch.object(preview, "extract_png", return_value=b"png"):
            ctx = Mock()
            result = {"_multimodal": True, "content": [{"type": "text", "text": "visible"}]}
            ctx.dispatch_tool.return_value = result
            self.assertEqual(preview.inspect(ctx, "sheet", url="https://media.giphy.com/a.gif", task_id="test"), result)
            args = ctx.dispatch_tool.call_args.args
            self.assertEqual(args[0], "vision_analyze")
            self.assertEqual(base64.b64decode(args[1]["image_url"].split(",")[1]), b"png")
            self.assertEqual(ctx.dispatch_tool.call_args.kwargs["task_id"], "test")

    def test_exact_public_vision_availability(self):
        modules = vision_modules()
        with patch.dict(sys.modules, modules):
            self.assertTrue(preview._vision_available())
            modules["tools.registry"].registry.get_definitions.assert_called_once_with({"vision_analyze"}, quiet=True)

    def test_unavailable_vision(self):
        with patch.dict(sys.modules, vision_modules(False)), patch.object(preview.shutil, "which", return_value="/bin/gifgrep"), \
             patch.object(preview, "_download") as get:
            with self.assertRaisesRegex(GifError, "vision is unavailable"):
                preview.inspect(Mock(), "still", url="https://media.giphy.com/a.gif")
            get.assert_not_called()

    @unittest.skipUnless(shutil.which("gifgrep"), "gifgrep binary not installed")
    def test_real_cli_still_and_sheet(self):
        still = preview.extract_png(gif(), "still", at=0.1)
        sheet = preview.extract_png(gif(), "sheet", frames=2, cols=2)
        self.assertEqual(struct.unpack_from(">II", still, 16), (1, 1))
        self.assertEqual(struct.unpack_from(">II", sheet, 16), (4, 1))

    @unittest.skipUnless(shutil.which("gifgrep"), "gifgrep binary not installed")
    def test_real_cli_two_frames_default_columns_and_tiny_timestamp(self):
        sheet = preview.extract_png(gif(), "sheet", frames=2)
        self.assertEqual(struct.unpack_from(">II", sheet, 16), (4, 1))
        for at in (1e-6, 1e-12):
            with self.subTest(at=at):
                still = preview.extract_png(gif(), "still", at=at)
                self.assertEqual(struct.unpack_from(">II", still, 16), (1, 1))

    def test_sheet_column_default_and_explicit_validation(self):
        self.assertEqual(preview._validate_options("sheet", 0, 2, None), 2)
        self.assertEqual(preview._validate_options("sheet", 0, 9, None), 3)
        for cols in (0, 3, True, "2"):
            with self.assertRaises(GifError):
                preview._validate_options("sheet", 0, 2, cols)

    def test_registered_preview_handlers(self):
        ctx = Mock()
        plugin.register(ctx)
        tools = {call.kwargs["name"]: call.kwargs for call in ctx.register_tool.call_args_list}
        with patch.object(plugin, "inspect_gif", return_value='{"analysis":"laughing"}') as inspect:
            for tool, mode in (("gif_still", "still"), ("gif_sheet", "sheet")):
                self.assertEqual(tools[tool]["handler"]({"path": "/tmp/fixture.gif"}, task_id="test"), '{"analysis":"laughing"}')
                self.assertEqual(inspect.call_args.args, (ctx, mode))

    def test_15_mib_default_and_configured_boundary(self):
        data = gif()
        padded = data + b"\x00" * (15 * 1024 * 1024 - len(data))
        self.assertEqual(preview._gif_info(padded), (1, 1, 2))
        with self.assertRaises(GifError):
            preview._gif_info(padded + b"\x00")
        self.assertEqual(preview._gif_info(padded + b"\x00", preview.download_limit(20)), (1, 1, 2))
        with self.assertRaises(GifError):
            preview._gif_info(padded, preview.download_limit(8))
