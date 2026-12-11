"""Bounded, ephemeral GIF extraction using gifgrep and Hermes' native vision tool."""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from io import BytesIO
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import threading
import time

from .client import GifError, KEYS, media_url, provider_key, run_bounded

DEFAULT_DOWNLOAD_MIB = 15
MAX_DOWNLOAD_MIB = 20  # gifgrep v0.4.6 encoded input cap
MAX_GIF_BYTES = DEFAULT_DOWNLOAD_MIB * 1024 * 1024
MAX_BATCH = 4
MAX_PNG_BYTES = 8 * 1024 * 1024
MAX_DECODE_PIXELS = 32_000_000
MAX_SHEET_PIXELS = 8_000_000
MAX_EDGE = 1024
MAX_FRAMES = 512
_PREVIEWS = threading.BoundedSemaphore(2)
_BATCHES = threading.BoundedSemaphore(1)


def download_limit(mib):
    if type(mib) is not int or not 1 <= mib <= MAX_DOWNLOAD_MIB:
        raise GifError("Preview download limit must be an integer between 1 and 20 MiB.")
    return mib * 1024 * 1024


def _gif_info(data, max_bytes=MAX_GIF_BYTES):
    """Scan GIF blocks before Go decodes/composites every source frame."""
    if not isinstance(data, bytes) or len(data) > max_bytes or len(data) < 14 or data[:6] not in (b"GIF87a", b"GIF89a"):
        raise GifError(f"Expected a GIF no larger than {max_bytes // (1024 * 1024)} MiB.")
    width, height, flags = struct.unpack_from("<HHB", data, 6)
    if not 1 <= width <= MAX_EDGE or not 1 <= height <= MAX_EDGE:
        raise GifError("GIF dimensions exceed the preview limit (1024 pixels per edge).")
    pos = 13 + (3 * (2 ** ((flags & 7) + 1)) if flags & 128 else 0)
    count = 0

    def skip_blocks(offset):
        while offset < len(data):
            size = data[offset]
            offset += 1
            if not size:
                return offset
            offset += size
        raise GifError("Truncated GIF data.")

    while pos < len(data):
        tag = data[pos]
        pos += 1
        if tag == 0x3B:
            if count:
                return width, height, count
            break
        if tag == 0x21:
            if pos >= len(data):
                break
            pos = skip_blocks(pos + 1)
        elif tag == 0x2C:
            if pos + 9 > len(data):
                break
            left, top, w, h, packed = struct.unpack_from("<HHHHB", data, pos)
            if not w or not h or left + w > width or top + h > height:
                raise GifError("Invalid GIF frame dimensions.")
            count += 1
            if count > MAX_FRAMES or width * height * count > MAX_DECODE_PIXELS:
                raise GifError("GIF exceeds the preview frame/pixel budget.")
            pos += 9 + (3 * (2 ** ((packed & 7) + 1)) if packed & 128 else 0)
            if pos >= len(data):
                break
            pos = skip_blocks(pos + 1)  # LZW minimum code size, then data sub-blocks.
        else:
            break
    raise GifError("Invalid or truncated GIF.")


def _provider_for(url):
    for provider in (*KEYS, "gifukai", "nekos_best"):
        if media_url(url, provider):
            key = provider_key(provider)
            if key and key in url:
                raise GifError("Unexpected credential in media URL.")
            return provider
    raise GifError("Use an HTTPS GIF URL from a supported provider's media CDN.")


def _download(url, max_bytes=MAX_GIF_BYTES):
    # Reuse Hermes' connect-time SSRF protection and website policy; never follow
    # redirects or pass provider credentials, ambient proxies, or cookies.
    try:
        from tools.url_safety import create_ssrf_safe_client
        from tools.website_policy import check_website_access
    except ImportError:
        raise GifError("This Hermes version does not expose the required safe media download helpers.") from None
    _provider_for(url)
    if check_website_access(url):
        raise GifError("GIF URL blocked by Hermes website policy.")
    deadline = time.monotonic() + 20
    try:
        with create_ssrf_safe_client(timeout=10, follow_redirects=False, trust_env=False,
                                     headers={"Accept": "image/gif", "Accept-Encoding": "identity", "User-Agent": "hermes-gifgrep/1"}) as client:
            with client.stream("GET", url) as response:
                if response.status_code != 200:
                    raise GifError(f"GIF media returned HTTP {response.status_code}.")
                size = response.headers.get("content-length")
                if size and int(size) > max_bytes:
                    raise GifError(f"GIF exceeds the {max_bytes // (1024 * 1024)} MiB download limit.")
                data = bytearray()
                # Let HTTPX yield transport chunks immediately. Rebuffering into
                # fixed 64 KiB blocks can hide a slow trickle from our deadline.
                for chunk in response.iter_raw():
                    if time.monotonic() > deadline:
                        raise GifError("GIF download timed out.")
                    data.extend(chunk)
                    if len(data) > max_bytes:
                        raise GifError(f"GIF exceeds the {max_bytes // (1024 * 1024)} MiB download limit.")
                if time.monotonic() > deadline:
                    raise GifError("GIF download timed out.")
                return bytes(data)
    except GifError:
        raise
    except Exception:
        raise GifError("GIF download failed.") from None


def _local(path, task_id):
    # Do not read arbitrary host files directly: Hermes resolves local/container
    # media with its existing sandbox boundary and credential-read protection.
    try:
        from tools.context import run_async
        from tools.image_source import ResolveContext, resolve_image_source
    except ImportError:
        raise GifError("This Hermes version does not expose the required safe local media resolver.") from None
    if not isinstance(path, str) or not path or len(path) > 4096 or not path.lower().endswith(".gif"):
        raise GifError("Expected a local .gif path.")
    if "://" in path or path.startswith("data:") or any(ord(c) < 32 for c in path):
        raise GifError("Expected a local .gif path, not a URL.")
    try:
        resolved = run_async(resolve_image_source(path, ResolveContext(task_id=task_id)))
    except Exception:
        raise GifError("Hermes could not read the local GIF.") from None
    return resolved.data


def _validate_options(mode, at, frames, cols):
    if mode not in ("still", "sheet"):
        raise GifError("Invalid preview mode.")
    if mode == "still" and (type(at) not in (float, int) or not 0 <= at <= 300):
        raise GifError("Timestamp must be between 0 and 300 seconds.")
    if mode == "sheet":
        if type(frames) is not int or not 2 <= frames <= 12:
            raise GifError("Sheet requires 2–12 frames.")
        if cols is None:
            cols = min(3, frames)
        if type(cols) is not int or not 1 <= cols <= min(4, frames):
            raise GifError("Sheet columns must be between 1 and min(4, frames).")
    return cols


def _validate_png(png, max_width, max_height):
    """Check the CLI result before vision or Pillow can decode it."""
    if len(png) < 33 or len(png) > MAX_PNG_BYTES or png[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR":
        raise GifError("GIF extraction produced an invalid or oversized PNG.")
    width, height = struct.unpack_from(">II", png, 16)
    if not 1 <= width <= max_width or not 1 <= height <= max_height or width * height > MAX_SHEET_PIXELS:
        raise GifError("GIF extraction exceeded the expected image dimensions.")
    from PIL import Image
    try:
        with Image.open(BytesIO(png), formats=["PNG"]) as image:
            image.verify()
        with Image.open(BytesIO(png), formats=["PNG"]) as image:
            image.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise GifError("GIF extraction produced a damaged PNG.") from None


def extract_png(data, mode, *, at=0.0, frames=9, cols=None, max_bytes=MAX_GIF_BYTES):
    """Extract a PNG from validated bytes without letting the CLI fetch a URL."""
    cols = _validate_options(mode, at, frames, cols)
    width, height, count = _gif_info(data, max_bytes)
    max_width, max_height = width, height
    if mode == "sheet":
        rows = math.ceil(min(frames, count) / cols)
        max_width = width * cols + 2 * (cols - 1)
        max_height = height * rows + 2 * (rows - 1)
        if max_width * max_height > MAX_SHEET_PIXELS:
            raise GifError("Sheet exceeds the preview pixel budget; request fewer frames.")
    binary = shutil.which("gifgrep")
    if not binary:
        raise GifError("Install gifgrep to use frame extraction.")
    flags = ["--at", f"{at:.9f}s"] if mode == "still" else ["--frames", str(frames), "--cols", str(cols), "--padding", "2"]
    # Input only exists inside the private temporary directory for this call.
    with tempfile.TemporaryDirectory(prefix="hermes-gifgrep-") as directory:
        path = Path(directory) / "input.gif"
        path.write_bytes(data)
        env = {k: os.environ[k] for k in ("PATH", "LANG", "SYSTEMROOT", "WINDIR") if k in os.environ}
        env["HOME"] = directory
        env["TMPDIR"] = directory
        try:
            result = run_bounded([binary, mode, str(path), *flags, "-o", "-"],
                                 cwd=directory, env=env, timeout=20, stdout_limit=MAX_PNG_BYTES)
        except (OSError, subprocess.TimeoutExpired):
            raise GifError("GIF frame extraction failed or timed out.") from None
        png = result.stdout
        if result.returncode:
            raise GifError("GIF frame extraction failed.")
        _validate_png(png, max_width, max_height)
        return png


def _vision_available():
    # Use the documented public registry, including its exact per-tool check.
    # The vision toolset also contains video tools; a toolset check is too broad.
    from tools.registry import registry
    return bool(registry.get_definitions({"vision_analyze"}, quiet=True))


def inspect(ctx, mode, *, url=None, path=None, question=None, at=0.0, frames=9, cols=None, task_id=None, parent_agent=None, max_download_mib=DEFAULT_DOWNLOAD_MIB):
    if (url is None) == (path is None):
        raise GifError("Supply exactly one provider URL or local GIF path.")
    if question is not None and (not isinstance(question, str) or len(question) > 500 or not question.strip()):
        raise GifError("Question must contain 1–500 characters.")
    max_bytes = download_limit(max_download_mib)
    cols = _validate_options(mode, at, frames, cols)
    if not shutil.which("gifgrep"):
        raise GifError("Install gifgrep to use frame extraction.")
    if not _vision_available():
        raise GifError("Hermes vision is unavailable. Configure a vision-capable model.")
    if not _PREVIEWS.acquire(blocking=False):
        raise GifError("GIF preview capacity reached; try again later.")
    try:
        data = _download(url, max_bytes) if url is not None else _local(path, task_id)
        png = extract_png(data, mode, at=at, frames=frames, cols=cols, max_bytes=max_bytes)
        prompt = ("Describe the selected GIF frame." if mode == "still" else
                  "Describe the GIF reaction and visible movement. Frames are sampled chronologically, left to right and top to bottom.")
        if question:
            prompt += " " + question
        # No PNG file is kept. The existing vision tool owns model routing, resizing,
        # multimodal results and auxiliary-model calls. Its normal history policy applies.
        context = {"task_id": task_id}
        if parent_agent is not None:
            context["parent_agent"] = parent_agent
        return ctx.dispatch_tool("vision_analyze",
                                 {"image_url": "data:image/png;base64," + base64.b64encode(png).decode("ascii"),
                                  "question": prompt}, **context)
    finally:
        _PREVIEWS.release()


def _comparison_png(panels):
    """Compose labeled, bounded panels using Pillow already bundled with Hermes."""
    from PIL import Image, ImageDraw, ImageFont
    # Two 720px-wide cells stay below Hermes' 1568px native vision edge budget.
    cell_w, cell_h, label_h = 720, 720, 32
    columns = min(2, len(panels))
    rows = math.ceil(len(panels) / columns)
    with Image.new("RGB", (cell_w * columns, cell_h * rows), "white") as canvas:
        draw = ImageDraw.Draw(canvas)
        for pos, (index, png) in enumerate(panels):
            x, y = pos % columns * cell_w, pos // columns * cell_h
            draw.text((x + 12, y + 2), f"Candidate {index}", fill="black", font=ImageFont.load_default(size=24))
            with Image.open(BytesIO(png)) as source:
                source.thumbnail((cell_w - 16, cell_h - label_h - 8), Image.Resampling.LANCZOS)
                with source.convert("RGBA") as rgba:
                    canvas.paste(rgba, (x + (cell_w - rgba.width) // 2,
                                        y + label_h + (cell_h - label_h - rgba.height) // 2), rgba)
        out = BytesIO()
        canvas.save(out, format="PNG")
        if out.tell() > MAX_PNG_BYTES:
            raise GifError("Comparison image exceeds the preview output limit.")
        return out.getvalue()


def inspect_batch(ctx, *, urls, question=None, frames=4, task_id=None, parent_agent=None,
                  max_download_mib=DEFAULT_DOWNLOAD_MIB, cross_enabled=False, cross_providers=()):
    """Prepare at most four candidates in parallel; dispatch vision exactly once."""
    max_bytes = download_limit(max_download_mib)
    if not isinstance(urls, list) or not 1 <= len(urls) <= MAX_BATCH:
        raise GifError("Batch requires 1–4 candidate GIF URLs.")
    providers = [_provider_for(url) for url in urls]
    if len(set(urls)) != len(urls):
        raise GifError("Batch candidates must be distinct.")
    if len(set(providers)) > 1 and (cross_enabled is not True or
            not isinstance(cross_providers, (list, tuple)) or
            any(p not in cross_providers for p in providers)):
        raise GifError("Multi-provider inspection requires the existing cross-search opt-in for all participants.")
    if question is not None and (not isinstance(question, str) or not question.strip() or len(question) > 500):
        raise GifError("Question must contain 1–500 characters.")
    _validate_options("sheet", 0, frames, 2)
    if not shutil.which("gifgrep") or not _vision_available():
        raise GifError("gifgrep and configured Hermes vision are required.")
    if not _BATCHES.acquire(blocking=False):
        raise GifError("GIF batch capacity reached; try again later.")
    try:
        def worker(index, url):
            status = {"candidate": index, "provider": providers[index - 1]}
            if not _PREVIEWS.acquire(blocking=False):
                return {**status, "status": "error", "error": "Preview capacity reached."}, None
            try:
                png = extract_png(_download(url, max_bytes), "sheet", frames=frames, cols=2,
                                  max_bytes=max_bytes)
                return {**status, "status": "ok"}, png
            except GifError as exc:
                return {**status, "status": "error", "error": str(exc)}, None
            finally:
                _PREVIEWS.release()

        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="gifgrep-preview") as pool:
            futures = [pool.submit(copy_context().run, worker, i, url)
                       for i, url in enumerate(urls, 1)]
            outcomes = [future.result() for future in futures]
        statuses = [status for status, _ in outcomes]
        panels = [(status["candidate"], png) for status, png in outcomes if png is not None]
        if not panels:
            return json.dumps({"success": False, "candidates": statuses, "error": "No candidates could be inspected."})
        png = _comparison_png(panels)
        prompt = ("Compare the labeled GIF candidates. Each panel is a chronological contact sheet. "
                  "Describe each visible candidate by its number and identify the best match for the question. "
                  "Do not infer unseen frames; candidates without a panel could not be inspected.")
        if question:
            prompt += " Question: " + question
        context = {"task_id": task_id}
        if parent_agent is not None:
            context["parent_agent"] = parent_agent
        result = ctx.dispatch_tool("vision_analyze",
            {"image_url": "data:image/png;base64," + base64.b64encode(png).decode("ascii"),
             "question": prompt}, **context)
        # Keep native image results intact. Attach the preparation statuses to the text
        # part; native and auxiliary vision share the same candidate numbering.
        summary = "GIF candidate preparation: " + json.dumps(statuses, ensure_ascii=False)
        def unexpected():
            return json.dumps({"success": False, "candidates": statuses, "error": "Unexpected vision response."})

        if isinstance(result, dict) and result.get("_multimodal") is True:
            content = result.get("content")
            if not isinstance(content, list) or not content or any(not isinstance(part, dict) for part in content):
                return unexpected()
            original_summary = result.get("text_summary")
            return {**result, "content": [{"type": "text", "text": summary}, *content],
                    "text_summary": summary + (" " + original_summary if isinstance(original_summary, str) else "")}
        try:
            parsed = result if isinstance(result, dict) else json.loads(result)
        except (TypeError, ValueError):
            return unexpected()
        if not isinstance(parsed, dict):
            return unexpected()
        return json.dumps({**parsed, "candidates": statuses}, ensure_ascii=False)
    finally:
        _BATCHES.release()
