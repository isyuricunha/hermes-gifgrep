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


class ProviderUnavailable(GifError):
    """Transient provider failure; safe to try a configured alternative."""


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


def search(query, provider="auto", limit=5, *, primary_provider="giphy", fallback_enabled=True):
    if provider not in ("auto", *KEYS):
        raise GifError("Select auto, klipy or giphy.")
    if not isinstance(query, str) or not query.strip() or len(query) > 200:
        raise GifError("Query must contain 1–200 characters.")
    if any(not c.isprintable() for c in query):
        raise GifError("Query contains control characters.")
    if type(limit) is not int or not 1 <= limit <= 10:
        raise GifError("Limit must be an integer between 1 and 10.")
    if provider == "auto" and (primary_provider not in KEYS or type(fallback_enabled) is not bool):
        raise GifError("Invalid GIF provider settings.")
    binary = shutil.which("gifgrep")
    if not binary:
        raise GifError("gifgrep is not installed or is not on PATH.")
    if provider != "auto":
        return _search_provider(binary, query, provider, limit)
    order = [primary_provider]
    if fallback_enabled:
        order.extend(p for p in KEYS if p != primary_provider)
    configured = [p for p in order if os.environ.get(KEYS[p], "").strip()]
    if not configured:
        raise GifError("Configure an approved GIF provider API key in Hermes.")
    had_unavailable = False
    for candidate in configured:
        try:
            rows = _search_provider(binary, query, candidate, limit)
        except ProviderUnavailable:
            if len(configured) == 1:
                raise
            had_unavailable = True
            continue
        if rows:
            return rows
    if had_unavailable:
        raise ProviderUnavailable("No GIFs returned; at least one configured provider is temporarily unavailable.")
    return []


def _search_provider(binary, query, provider, limit):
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
        raise ProviderUnavailable("GIF search timed out.") from None
    except OSError:
        raise GifError("Could not execute gifgrep.") from None
    if result.returncode:
        # Raw stderr can contain provider URLs, credentials or untrusted text.
        error = result.stderr.decode("utf-8", errors="replace").lower()
        # gifgrep v0.4.6 emits "http <status>" for HTTP failures.
        # Do not bypass authorization, moderation or unknown errors.
        statuses = re.findall(r"\bhttp\s+(\d{3})\b", error)
        if statuses:
            retryable = all(code == "429" or code.startswith("5") for code in statuses)
        else:
            retryable = any(marker in error for marker in (
                "connection refused", "connection reset", "i/o timeout",
                "context deadline exceeded", "temporary failure in name resolution",
                "no such host", "network is unreachable", "tls handshake timeout",
            ))
        if retryable:
            raise ProviderUnavailable("GIF provider is temporarily unavailable or rate limited.")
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
