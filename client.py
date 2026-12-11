"""Bounded gifgrep adapter. No network or filesystem writes on import."""
import json
from http.client import HTTPException, IncompleteRead
import os
import re
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from urllib.parse import urlsplit, urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from urllib.error import HTTPError, URLError
import ssl
import socket
import time

KEYS = {"giphy": "GIPHY_API_KEY", "klipy": "KLIPY_API_KEY", "gifs_so": "GIFS_API_KEY"}
DEFAULT_ORDER = tuple(KEYS)
GIFS_ENDPOINT = "https://gifs.so/api/rest/gifs"
MAX_RESPONSE = 512_000
ATTRIBUTION = {"klipy": "Powered by KLIPY", "giphy": "Powered by GIPHY", "gifs_so": "Powered by GIFs.so"}
KLIPY_HOSTS = {"static.klipy.com", "static1.klipy.com", "static2.klipy.com"}


class GifError(ValueError):
    """Safe, user-facing error."""


class ProviderUnavailable(GifError):
    """Transient provider failure; safe to try a configured alternative."""


def provider_key(provider):
    """Resolve only this provider's credential in the active Hermes profile."""
    name = KEYS.get(provider)
    if name is None:
        return ""
    try:
        from agent.secret_scope import get_secret
    except ModuleNotFoundError as exc:
        # The standalone unit tests do not install Hermes. Never fall back on
        # a broken installed secret resolver or an unscoped multiplexed task.
        if exc.name not in ("agent", "agent.secret_scope"):
            raise
        return os.environ.get(name, "").strip()
    return (get_secret(name) or "").strip()


def media_url(value, provider):
    if not isinstance(value, str) or len(value) > 4096:
        return False
    if any(ord(c) <= 32 or ord(c) >= 127 or c in '<>()\\' for c in value):
        return False
    if provider == "nekos_best":
        return bool(re.fullmatch(r"https://nekos\.best/api/v2/[a-z]+/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.gif", value))
    if provider == "gifukai":
        return bool(re.fullmatch(r"https://cdn\.gifukai\.com/[a-z]+/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.gif", value))
    if provider == "gifs_so":
        return bool(re.fullmatch(r"https://media\.gifs\.so/assets/[a-f0-9]{64}\.gif", value))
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


def source_url_valid(value):
    # The documented gifs.so page and observed original Tenor links are not
    # media fetch targets. Do not accept arbitrary link hosts or URL parameters.
    return isinstance(value, str) and bool(re.fullmatch(
        r"https://(?:gifs\.so/g|tenor\.com/view)/[A-Za-z0-9_-]{1,300}", value))


def clean_text(value, limit):
    if not isinstance(value, str):
        return ""
    return "".join(c for c in value if c.isprintable())[:limit]


def search(query, provider=None, limit=None, *, primary_provider="giphy", fallback_enabled=True,
           default_limit=10, max_results=50, gifs_so_anonymous=False,
           default_mode="auto", cross_enabled=False, cross_providers=()):
    if provider is None:
        provider = default_mode
        if provider not in ("auto", "cross"):
            raise GifError("Invalid default GIF search mode.")
    if provider not in ("auto", "cross", *KEYS):
        raise GifError("Select auto, cross, giphy, klipy or gifs_so.")
    if not isinstance(query, str) or not query.strip() or len(query) > 200:
        raise GifError("Query must contain 1–200 characters.")
    if any(not c.isprintable() for c in query):
        raise GifError("Query contains control characters.")
    if (type(max_results) is not int or not 1 <= max_results <= 50 or
            type(default_limit) is not int or not 1 <= default_limit <= max_results or
            type(gifs_so_anonymous) is not bool):
        raise GifError("Invalid GIF search settings.")
    if limit is None:
        limit = default_limit
    if type(limit) is not int or not 1 <= limit <= max_results:
        raise GifError(f"Limit must be an integer between 1 and {max_results}.")
    if provider == "auto" and (primary_provider not in KEYS or type(fallback_enabled) is not bool):
        raise GifError("Invalid GIF provider settings.")
    def dispatch(candidate):
        if candidate == "gifs_so":
            return _search_gifs_so(query, limit, anonymous=gifs_so_anonymous)
        binary = shutil.which("gifgrep")
        if not binary:
            raise GifError("gifgrep is not installed or is not on PATH.")
        return _search_provider(binary, query, candidate, limit)
    if provider == "cross":
        if cross_enabled is not True:
            raise GifError("Cross-search is disabled. Enable it only after obtaining all applicable provider approvals.")
        if (not isinstance(cross_providers, (list, tuple)) or not 2 <= len(cross_providers) <= len(KEYS)
                or any(not isinstance(p, str) or p not in KEYS for p in cross_providers)
                or len(set(cross_providers)) != len(cross_providers)):
            raise GifError("Cross-search requires an explicit list of two or three distinct approved providers.")
        return _cross_search(cross_providers, dispatch, gifs_so_anonymous)
    if provider != "auto":
        return dispatch(provider)
    order = [primary_provider]
    if fallback_enabled:
        order.extend(p for p in DEFAULT_ORDER if p != primary_provider)
    configured = [p for p in order if provider_key(p)
                  or (p == "gifs_so" and gifs_so_anonymous)]
    if not configured:
        raise GifError("Configure an approved GIF provider API key in Hermes.")
    # A missing executable is a local capability issue, not a remote access
    # failure. REST-only installations must still use their configured backend.
    if any(p != "gifs_so" for p in configured) and not shutil.which("gifgrep"):
        configured = [p for p in configured if p == "gifs_so"]
        if not configured:
            raise GifError("gifgrep is not installed or is not on PATH.")
    had_unavailable = False
    for candidate in configured:
        try:
            rows = dispatch(candidate)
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


def _cross_search(providers, dispatch, anonymous):
    """One independent request per opted-in provider; never flatten or rerank."""
    def run(provider):
        if not provider_key(provider) and not (provider == "gifs_so" and anonymous):
            return {"provider": provider, "status": "not_configured", "results": []}
        if provider != "gifs_so" and not shutil.which("gifgrep"):
            return {"provider": provider, "status": "not_configured", "results": [],
                    "error": "gifgrep is not installed or is not on PATH."}
        try:
            rows = dispatch(provider)
        except ProviderUnavailable as exc:
            return {"provider": provider, "status": "unavailable", "results": [], "error": str(exc)}
        except GifError as exc:
            return {"provider": provider, "status": "error", "results": [], "error": str(exc)}
        return {"provider": provider, "status": "ok" if rows else "empty", "results": rows}
    # Executor.map preserves the configured provider order regardless of completion order.
    with ThreadPoolExecutor(max_workers=len(providers), thread_name_prefix="gifgrep-cross") as pool:
        futures = [pool.submit(copy_context().run, run, provider) for provider in providers]
        groups = [future.result() for future in futures]
    return {"mode": "cross", "groups": groups}


def run_bounded(argv, *, env, timeout, stdout_limit, stderr_limit=65536, cwd=None):
    """Run the trusted CLI with bounded pipes, not unbounded capture_output."""
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, env=env, cwd=cwd, bufsize=0)
    outputs = [bytearray(), bytearray()]
    exceeded = threading.Event()
    read_failed = threading.Event()
    deadline = time.monotonic() + timeout

    def stop():
        if process.poll() is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass

    def drain(pipe, buffer, cap):
        try:
            while True:
                chunk = pipe.read(min(65536, cap + 1 - len(buffer)))
                if not chunk:
                    break
                if len(buffer) + len(chunk) > cap:
                    exceeded.set()
                    stop()
                    break
                buffer.extend(chunk)
        except OSError:
            read_failed.set()
            stop()

    readers = [threading.Thread(target=drain, args=(pipe, buffer, cap), daemon=True)
               for pipe, buffer, cap in zip((process.stdout, process.stderr), outputs,
                                            (stdout_limit, stderr_limit))]
    try:
        for reader in readers:
            reader.start()
        process.wait(timeout=max(0, deadline - time.monotonic()))
        for reader in readers:
            reader.join(timeout=max(0, deadline - time.monotonic()))
        if any(reader.is_alive() for reader in readers):
            raise subprocess.TimeoutExpired(argv, timeout)
        if exceeded.is_set():
            raise GifError("gifgrep output exceeded its size limit.")
        if read_failed.is_set():
            raise GifError("Could not read gifgrep output.")
        return subprocess.CompletedProcess(argv, process.returncode, bytes(outputs[0]), bytes(outputs[1]))
    finally:
        stop()
        process.wait()
        # A killed gifgrep closes both pipes. Bound cleanup even if a child
        # unexpectedly inherited a pipe; never retain buffers beyond their caps.
        for reader in readers:
            if reader.ident is not None:
                reader.join(timeout=1)
        process.stdout.close()
        process.stderr.close()


def _search_provider(binary, query, provider, limit):
    key = provider_key(provider)
    if not key:
        raise GifError(f"Configure {KEYS[provider]} in Hermes.")
    # Do not pass unrelated credentials, proxy overrides or cache configuration.
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "SYSTEMROOT", "WINDIR",
                                     "TMPDIR", "TEMP", "TMP", "SSL_CERT_FILE", "SSL_CERT_DIR")
           if k in os.environ}
    env[KEYS[provider]] = key
    try:
        result = run_bounded(
            [binary, "--source", provider, "--max", str(limit), "--json", "--", query.strip()],
            env=env, timeout=20, stdout_limit=MAX_RESPONSE,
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
    if len(result.stdout) > MAX_RESPONSE:
        raise GifError("GIF search response exceeded the size limit.")
    rows = decode_json(result.stdout, "gifgrep")
    if not isinstance(rows, list):
        raise GifError("gifgrep returned an unexpected result format.")
    return _normalize(rows, provider, limit, key)


def _normalize(rows, provider, limit, key):
    output = []
    seen = set()
    for row in rows[:limit]:
        if not isinstance(row, dict):
            continue
        url = row.get("url")
        if not media_url(url, provider) or url in seen or (key and key in url):
            continue
        seen.add(url)
        def safe_text(value, size):
            if not isinstance(value, str):
                return ""
            if key:
                value = value.replace(key, "[redacted]")
            return clean_text(value, size)
        item = {"provider": provider, "url": url, "title": safe_text(row.get("title"), 160)}
        description = safe_text(row.get("description"), 320)
        if description:
            item["description"] = description
        tags = row.get("tags")
        if isinstance(tags, list):
            clean_tags = list(dict.fromkeys(safe_text(tag, 64) for tag in tags[:12]))
            if any(clean_tags):
                item["tags"] = [tag for tag in clean_tags if tag]
        preview = row.get("preview_url")
        if media_url(preview, provider) and (not key or key not in preview):
            item["preview_url"] = preview
        for field in ("width", "height"):
            value = row.get(field)
            if type(value) is int and 0 < value <= 10000:
                item[field] = value
        if provider == "gifs_so":
            source = row.get("source_url")
            if source_url_valid(source) and (not key or key not in source):
                item["source_url"] = source
        output.append(item)
    return output



class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ReactionNotFound(GifError):
    """A valid reaction request has no matching result."""


def decode_json(raw, provider):
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError, RecursionError):
        raise GifError(f"{provider} returned invalid JSON.") from None

    def check_depth(value, depth=0):
        if isinstance(value, (dict, list)):
            if depth >= 32:
                raise GifError(f"{provider} returned excessively nested JSON.")
            for child in value.values() if isinstance(value, dict) else value:
                check_depth(child, depth + 1)
    check_depth(data)
    return data


def request_json(request, *, opener, provider, timeout, max_bytes, not_found=None):
    """Read bounded JSON without redirects or exposing provider response bodies."""
    deadline = time.monotonic() + timeout
    try:
        with opener.open(request, timeout=timeout) as response:
            # HTTPResponse.read1() may return EOF without raising IncompleteRead.
            # Capture the original framing length before it is decremented.
            length = getattr(response, "length", None)
            if type(length) is int and length > max_bytes:
                raise GifError(f"{provider} response exceeded the size limit.")
            raw = bytearray()
            # HTTPResponse.read1 returns available bytes instead of waiting for an
            # entire buffer, so a slow trickle cannot extend the deadline forever.
            while True:
                if time.monotonic() > deadline:
                    raise ProviderUnavailable(f"{provider} response timed out.")
                chunk = response.read1(min(65536, max_bytes + 1 - len(raw)))
                if not chunk:
                    break
                raw.extend(chunk)
                if len(raw) > max_bytes:
                    raise GifError(f"{provider} response exceeded the size limit.")
            if time.monotonic() > deadline:
                raise ProviderUnavailable(f"{provider} response timed out.")
            if type(length) is int and len(raw) != length:
                raise ProviderUnavailable(f"{provider} returned an incomplete response.")
    except GifError:
        raise
    except HTTPError as exc:
        if exc.code == 429 or 500 <= exc.code <= 599:
            raise ProviderUnavailable(f"{provider} is temporarily unavailable or rate limited.") from None
        if exc.code == 404 and not_found:
            raise ReactionNotFound(not_found) from None
        raise GifError(f"{provider} returned HTTP {exc.code}.") from None
    except URLError as exc:
        if isinstance(exc.reason, ssl.SSLError):
            raise GifError(f"{provider} TLS verification failed.") from None
        if isinstance(exc.reason, (TimeoutError, ConnectionError, socket.gaierror, IncompleteRead)):
            raise ProviderUnavailable(f"{provider} network request failed.") from None
        raise GifError(f"{provider} connection failed.") from None
    except ssl.SSLError:
        raise GifError(f"{provider} TLS verification failed.") from None
    except (TimeoutError, ConnectionError, socket.gaierror, IncompleteRead):
        raise ProviderUnavailable(f"{provider} network request failed.") from None
    except (HTTPException, OSError, ValueError):
        raise GifError(f"{provider} request failed.") from None
    return decode_json(raw, provider)


def _search_gifs_so(query, limit, *, anonymous=False):
    key = provider_key("gifs_so")
    if not key and not anonymous:
        raise GifError("Configure GIFS_API_KEY or explicitly enable GIFs.so anonymous access.")
    headers = {"Accept": "application/json", "User-Agent": "hermes-gifgrep/1"}
    if key:
        headers["x-api-key"] = key
    request = Request(GIFS_ENDPOINT + "?" + urlencode({"query": query.strip(), "limit": limit}),
                      headers=headers)
    # Fixed HTTPS endpoint, no credential forwarding on redirects, no ambient proxy configuration.
    data = request_json(request, opener=build_opener(ProxyHandler({}), _NoRedirect()),
                        provider="GIFs.so", timeout=15, max_bytes=MAX_RESPONSE)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise GifError("GIFs.so returned an unexpected result format.")
    # Sponsor cards are not GIF search results. This integration is a single-reaction
    # bot, not a browsing picker; do not insert promotional entries into organic results.
    rows = [{"url": row.get("gifUrl"), "title": row.get("title"),
             "width": row.get("width"), "height": row.get("height"),
             "source_url": row.get("sourceUrl"), "description": row.get("description"),
             "tags": row.get("tags")}
            for row in data["items"][:limit] if isinstance(row, dict)]
    return _normalize(rows, "gifs_so", limit, key)

def delivery_markdown(url, attribution="", source_url=None):
    """Render the validated delivery data as one native image/caption block.

    Hermes extracts the alt text literally, rather than parsing Markdown inside
    it. Keep the validated source URL as plain text, not a nested Markdown link.
    Empty alt text deliberately produces no redundant Telegram caption.
    """
    caption = attribution
    if source_url:
        caption += (" | " if caption else "") + "Source: " + source_url
    if len(caption.encode("utf-16-le")) // 2 > 1024 or any(c in caption for c in "[]<>\n\r"):
        raise GifError("Invalid GIF delivery caption.")
    return f"![{caption}]({url})"


def prepare(url, provider=None, *, source_url=None, klipy_message_attribution=False):
    if provider is None:
        # The three search CDNs are disjoint. Avoid a misleading KLIPY
        # default when an agent omits the provider, without accepting new hosts.
        provider = next((p for p in KEYS if media_url(url, p)), None)
    if provider not in KEYS or not media_url(url, provider):
        raise GifError("Expected an HTTPS GIF URL from the selected search provider's media CDN.")
    key = provider_key(provider)
    if key and key in url:
        raise GifError("Unexpected credential in media URL.")
    # KLIPY explicitly makes per-message branding optional. Keep provider identity
    # and application-level attribution; do not change other providers' footers.
    if type(klipy_message_attribution) is not bool:
        raise GifError("Invalid KLIPY message attribution setting.")
    attribution = "" if provider == "klipy" and not klipy_message_attribution else ATTRIBUTION[provider]
    result = {"provider": provider, "url": url, "attribution": attribution}
    if source_url is not None:
        if provider != "gifs_so" or not source_url_valid(source_url) or (key and key in source_url):
            raise GifError("Expected a recognized GIFs.so source URL.")
        result["source_url"] = source_url
    result["markdown"] = delivery_markdown(url, attribution, source_url)
    return result
