"""Bounded gifgrep adapter. No network or filesystem writes on import."""
import json
import os
import re
import shutil
import subprocess
from urllib.parse import urlsplit

KEYS = {"klipy": "KLIPY_API_KEY", "giphy": "GIPHY_API_KEY"}
ATTRIBUTION = {"klipy": "Powered by KLIPY", "giphy": "Powered by GIPHY"}
KLIPY_HOSTS = {"static.klipy.com", "static1.klipy.com", "static2.klipy.com"}


class GifError(ValueError):
    """Safe, user-facing error."""


def media_url(value, provider):
    if not isinstance(value, str) or len(value) > 4096:
        return False
    if any(ord(c) <= 32 or ord(c) >= 127 or c in '<>()\\' for c in value):
        return False
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        if (parsed.scheme != "https" or parsed.username is not None
                or parsed.password is not None or parsed.port not in (None, 443)
                or parsed.fragment or not parsed.path.lower().endswith(".gif")):
            return False
        return (host in KLIPY_HOSTS if provider == "klipy" else
                bool(re.fullmatch(r"media[0-9]*\.giphy\.com", host))
                if provider == "giphy" else False)
    except ValueError:
        return False


def clean_text(value, limit):
    if not isinstance(value, str):
        return ""
    return "".join(c for c in value if c.isprintable())[:limit]


def search(query, provider="klipy", limit=5):
    if provider not in KEYS:
        raise GifError("Select klipy or giphy.")
    if not isinstance(query, str) or not query.strip() or len(query) > 200:
        raise GifError("Query must contain 1–200 characters.")
    if any(not c.isprintable() for c in query):
        raise GifError("Query contains control characters.")
    if type(limit) is not int or not 1 <= limit <= 10:
        raise GifError("Limit must be an integer between 1 and 10.")
    binary = shutil.which("gifgrep")
    if not binary:
        raise GifError("gifgrep is not installed or is not on PATH.")
    key = os.environ.get(KEYS[provider], "").strip()
    if not key:
        raise GifError(f"Configure {KEYS[provider]} in Hermes.")
    # Do not pass unrelated credentials, proxy overrides or cache configuration.
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "SYSTEMROOT", "WINDIR",
                                     "TMPDIR", "TEMP", "TMP", "SSL_CERT_FILE", "SSL_CERT_DIR")
           if k in os.environ}
    env[KEYS[provider]] = key
    try:
        result = subprocess.run(
            [binary, "--source", provider, "--max", str(limit), "--json", "--", query.strip()],
            env=env, capture_output=True, timeout=20, check=False,
        )
    except subprocess.TimeoutExpired:
        raise GifError("GIF search timed out.") from None
    except OSError:
        raise GifError("Could not execute gifgrep.") from None
    if result.returncode:
        # Raw stderr can contain provider URLs, credentials or untrusted text.
        raise GifError("GIF search failed. Check provider credentials, quota and connectivity.")
    if len(result.stdout) > 256_000:
        raise GifError("GIF search response exceeded the size limit.")
    try:
        rows = json.loads(result.stdout)
    except (ValueError, UnicodeError):
        raise GifError("gifgrep returned invalid JSON.") from None
    if not isinstance(rows, list):
        raise GifError("gifgrep returned an unexpected result format.")
    output = []
    seen = set()
    for row in rows[:limit]:
        if not isinstance(row, dict):
            continue
        url = row.get("url")
        if not media_url(url, provider) or url in seen or key in url:
            continue
        seen.add(url)
        def safe_text(value, size):
            return clean_text(value, size).replace(key, "[redacted]")
        item = {"provider": provider, "url": url, "title": safe_text(row.get("title"), 160)}
        preview = row.get("preview_url")
        if media_url(preview, provider) and key not in preview:
            item["preview_url"] = preview
        for field in ("width", "height"):
            value = row.get(field)
            if type(value) is int and 0 < value <= 10000:
                item[field] = value
        output.append(item)
    return output


def prepare(url, provider="klipy"):
    if not media_url(url, provider):
        raise GifError("Expected an HTTPS GIF URL from the selected provider's media CDN.")
    key = os.environ.get(KEYS[provider], "").strip()
    if key and key in url:
        raise GifError("Unexpected credential in media URL.")
    # No rehosting, downloads, caching, or direct gateway calls.
    return {"provider": provider, "url": url, "attribution": ATTRIBUTION[provider],
            "markdown": f"![GIF]({url})\n{ATTRIBUTION[provider]}"}
