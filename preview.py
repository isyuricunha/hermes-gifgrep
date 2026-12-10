"""Bounded, ephemeral GIF extraction using gifgrep and Hermes' native vision tool."""
import base64
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import threading
import time

from .client import GifError, KEYS, media_url

MAX_GIF_BYTES = 8 * 1024 * 1024
MAX_PNG_BYTES = 8 * 1024 * 1024
MAX_DECODE_PIXELS = 32_000_000
MAX_SHEET_PIXELS = 8_000_000
MAX_EDGE = 1024
MAX_FRAMES = 512
_PREVIEWS = threading.BoundedSemaphore(2)


def _gif_info(data):
    """Scan GIF blocks before Go decodes/composites every source frame."""
    if not isinstance(data, bytes) or len(data) > MAX_GIF_BYTES or len(data) < 14 or data[:6] not in (b"GIF87a", b"GIF89a"):
        raise GifError("Expected a GIF no larger than 8 MiB.")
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
    for provider in KEYS:
        if media_url(url, provider):
            key = os.environ.get(KEYS[provider], "").strip()
            if key and key in url:
                raise GifError("Unexpected credential in media URL.")
            return provider
    raise GifError("Use an HTTPS GIF URL from a supported provider's media CDN.")


def _download(url):
    # Reuse Hermes' connect-time SSRF protection and website policy; never follow
    # redirects or pass provider credentials, ambient proxies, or cookies.
    from tools.url_safety import create_ssrf_safe_client
    from tools.website_policy import check_website_access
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
                if size and int(size) > MAX_GIF_BYTES:
                    raise GifError("GIF exceeds the 8 MiB download limit.")
                data = bytearray()
                for chunk in response.iter_raw(chunk_size=65536):
                    if time.monotonic() > deadline:
                        raise GifError("GIF download timed out.")
                    data.extend(chunk)
                    if len(data) > MAX_GIF_BYTES:
                        raise GifError("GIF exceeds the 8 MiB download limit.")
                return bytes(data)
    except GifError:
        raise
    except Exception:
        raise GifError("GIF download failed.") from None


def _local(path, task_id):
    # Do not read arbitrary host files directly: Hermes resolves local/container
    # media with its existing sandbox boundary and credential-read protection.
    from tools.context import run_async
    from tools.image_source import ResolveContext, resolve_image_source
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
    if mode == "sheet" and (type(frames) is not int or not 2 <= frames <= 12
                            or type(cols) is not int or not 1 <= cols <= min(4, frames)):
        raise GifError("Sheet requires 2–12 frames and 1–4 columns.")


def extract_png(data, mode, *, at=0.0, frames=9, cols=3):
    """Extract a PNG from validated bytes without letting the CLI fetch a URL."""
    _validate_options(mode, at, frames, cols)
    width, height, count = _gif_info(data)
    if mode == "sheet":
        rows = math.ceil(min(frames, count) / cols)
        if (width * cols + 2 * (cols - 1)) * (height * rows + 2 * (rows - 1)) > MAX_SHEET_PIXELS:
            raise GifError("Sheet exceeds the preview pixel budget; request fewer frames.")
    binary = shutil.which("gifgrep")
    if not binary:
        raise GifError("Install gifgrep to use frame extraction.")
    flags = ["--at", f"{at}s"] if mode == "still" else ["--frames", str(frames), "--cols", str(cols), "--padding", "2"]
    # Input only exists inside the private temporary directory for this call.
    with tempfile.TemporaryDirectory(prefix="hermes-gifgrep-") as directory:
        path = Path(directory) / "input.gif"
        path.write_bytes(data)
        env = {k: os.environ[k] for k in ("PATH", "LANG", "SYSTEMROOT", "WINDIR") if k in os.environ}
        env["HOME"] = directory
        env["TMPDIR"] = directory
        try:
            result = subprocess.run([binary, mode, str(path), *flags, "-o", "-"],
                                    cwd=directory, env=env, capture_output=True, check=False, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            raise GifError("GIF frame extraction failed or timed out.") from None
        png = result.stdout
        if result.returncode or not png.startswith(b"\x89PNG\r\n\x1a\n") or len(png) > MAX_PNG_BYTES:
            raise GifError("GIF extraction failed or produced an oversized image.")
        return png


def inspect(ctx, mode, *, url=None, path=None, question=None, at=0.0, frames=9, cols=3, task_id=None, parent_agent=None):
    from tools.vision_tools import check_vision_requirements
    if (url is None) == (path is None):
        raise GifError("Supply exactly one provider URL or local GIF path.")
    if question is not None and (not isinstance(question, str) or len(question) > 500 or not question.strip()):
        raise GifError("Question must contain 1–500 characters.")
    _validate_options(mode, at, frames, cols)
    if not shutil.which("gifgrep"):
        raise GifError("Install gifgrep to use frame extraction.")
    if not check_vision_requirements():
        raise GifError("Hermes vision is unavailable. Configure a vision-capable model.")
    if not _PREVIEWS.acquire(blocking=False):
        raise GifError("GIF preview capacity reached; try again later.")
    try:
        data = _download(url) if url is not None else _local(path, task_id)
        png = extract_png(data, mode, at=at, frames=frames, cols=cols)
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
