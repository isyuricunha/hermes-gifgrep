"""Recognize historical managed GIF attachments without retaining chat content."""
import hashlib
import json
import re
from urllib.parse import urlsplit, urlunsplit

from .client import ATTRIBUTION, media_url, source_url_valid, delivery_markdown

PROVIDERS = ("gifukai", "nekos_best", "giphy", "klipy", "gifs_so")
MAX_HISTORY_MESSAGES = 512
MAX_HISTORY_CHARS = 131072
MAX_HISTORY_ASSETS = 256
MAX_TOOL_RESULT_CHARS = 512000
DELIVERY_TOOLS = {"gif_react", "gif_prepare"}
HISTORY_TOOLS = DELIVERY_TOOLS | {"gif_search"}
# Match the documented Markdown media contract and the current Hermes HTML
# compatibility form. Do not match ordinary links, local files, or other CDNs.
TAG = re.compile(r'!\[([^\]]*)\]\((https?://[^\s\)]+)\)|<img\s+src=["\']?(https?://[^\s"\'<>]+)["\']?\s*/?>(?:\s*</img>)?')
SEND_URL = re.compile(r"(?:(?:por favor[, ]+|please[, ]+|(?:pode|poderia|consegue|can you|could you)\s+)?(?:reenvia(?:r|e)?|reenvie|manda(?:r)?|mande|envia(?:r)?|envie|send|resend|re-send|show)\s+(?:(?:o|esse|este|aquele|the|this|that)\s+)?(?:gif\s+)?)(https?://[^\s<>()\[\]]+)[.!?\s]*", re.I)
# Deliberately conservative: a direct, affirmative request for the same/last
# GIF, not an arbitrary mention of "again" or an inferred emotional reaction.
RESEND = re.compile(
    r"(?:(?:por favor[, ]+|please[, ]+|(?:pode|poderia|consegue|can you|could you)\s+)?"
    r"(?:reenvia(?:r|e)?|reenvie|manda(?:r)?|mande|envia(?:r)?|envie|send|resend|re-send|show)\s+"
    r"(?:(?:o|the|that|this)\s+)?"
    r"(?:(?:mesmo|último|ultimo|anterior|same|last|previous|esse|este|aquele)\s+)?gif"
    r"(?:\s+(?:anterior|de novo|novamente|outra vez|again|back))?"
    r"(?:[, ]+por favor|[, ]+please)?[.!?\s]*"
    r"|(?:manda|mande|envia|envie|reenvia|reenvie|send|resend)\s+"
    r"(?:esse|este|aquele|that|it)\s+(?:de novo|novamente|outra vez|again)[.!?\s]*)",
    re.I,
)
GENERIC_AGAIN = re.compile(r"(?:^|\s)(?:manda(?:r)?|mande|envia(?:r)?|envie|send|show)\s+gif\s+(?:de novo|novamente|outra vez|again)[.!?\s]*$", re.I)
REUSE_WORD = re.compile(r"\b(?:reenvia\w*|reenvie|resend|re-send|mesmo|último|ultimo|anterior|same|last|previous|de novo|novamente|outra vez|again|back)\b", re.I)


def exact_fingerprint(url):
    """Authorization is exact and only for validated provider URLs."""
    if not any(media_url(url, provider) for provider in PROVIDERS):
        return None
    return hashlib.sha256(url.encode("ascii")).digest()


def fingerprint(url):
    """Asset identity for filtering only; never use it to authorize a URL.

    Known providers serve immutable GIF paths. Query parameters can change
    tracking or representation but cannot bypass stale/duplicate filtering.
    A query on a strict provider URL is recognized for suppression, not trusted
    as a deliverable URL. Keep host/path distinct; never rewrite a media URL.
    """
    if not isinstance(url, str) or len(url) > 4096 or any(
        ord(c) <= 32 or ord(c) >= 127 or c in '<>()\\' for c in url
    ):
        return None
    try:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.username is not None or parts.password is not None or parts.port not in (None, 443) or parts.fragment:
            return None
        base = urlunsplit(("https", parts.hostname or "", parts.path, "", ""))
        if not any(media_url(base, provider) for provider in PROVIDERS):
            return None
        return hashlib.sha256(base.encode("ascii")).digest()
    except ValueError:
        return None


def candidate_from_result(tool_name, result):
    if not isinstance(result, str) or len(result) > 16384:
        return None
    try:
        data = json.loads(result)
        if not isinstance(data, dict) or data.get("success") is not True:
            return None
        url, provider = data.get("url"), data.get("provider")
        if not isinstance(provider, str) or not media_url(url, provider):
            return None
        if tool_name == "gif_react" and provider not in {"gifukai", "nekos_best"}:
            return None
        if tool_name == "gif_prepare" and provider not in {"giphy", "klipy", "gifs_so"}:
            return None
        credit = data.get("attribution")
        source = data.get("source_url")
        if not isinstance(credit, str) or (source is not None and
                (provider != "gifs_so" or not source_url_valid(source))):
            return None
        if provider in ATTRIBUTION and credit not in ({ATTRIBUTION[provider], ""} if provider == "klipy" else {ATTRIBUTION[provider]}):
            return None
        if provider == "nekos_best" and credit:
            return None
        if provider == "gifukai" and (not credit.startswith("Anime: ") or re.search(r"(?i)(?:media|https?):", credit)):
            return None
        markdown = delivery_markdown(url, credit, source)
        if markdown != data.get("markdown"):
            return None
        return url, markdown
    except (ValueError, TypeError, RecursionError, UnicodeError):
        return None


def tag_url(match):
    return match.group(2) or match.group(3)


def text_content(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(p["text"] for p in value if isinstance(p, dict)
                         and p.get("type") == "text" and isinstance(p.get("text"), str))
    return ""


def history_tool_names(messages):
    """Match native tool result names to assistant call IDs where available."""
    mapping = {}
    for msg in messages:
        if not isinstance(msg, dict) or msg.get("role") != "assistant":
            continue
        calls = msg.get("tool_calls")
        if not isinstance(calls, list):
            continue
        for call in calls[:MAX_HISTORY_ASSETS]:
            if not isinstance(call, dict):
                continue
            fn = call.get("function")
            cid = call.get("id") or call.get("call_id")
            name = fn.get("name") if isinstance(fn, dict) else call.get("name")
            if isinstance(cid, str) and isinstance(name, str):
                mapping[cid] = name
    return mapping


def history_tool_urls(message, names):
    """Read only recognized structured results, never arbitrary tool prose."""
    cid = message.get("tool_call_id") or message.get("call_id")
    declared = message.get("name") or message.get("tool_name")
    mapped = names.get(cid) if isinstance(cid, str) else None
    if mapped and declared and mapped != declared:
        return
    name = mapped or declared
    if not isinstance(name, str) or name not in HISTORY_TOOLS:
        return
    content = text_content(message.get("content"))
    if len(content) > MAX_TOOL_RESULT_CHARS:
        return
    if name in DELIVERY_TOOLS:
        selected = candidate_from_result(name, content)
        if selected:
            yield selected[0]
        return
    try:
        data = json.loads(content)
    except (ValueError, TypeError, RecursionError):
        return
    if not isinstance(data, dict) or data.get("success") is not True:
        return
    groups = data.get("groups")
    buckets = [data.get("results")]
    if isinstance(groups, list):
        buckets.extend(g.get("results") for g in groups[:3]
                       if isinstance(g, dict) and g.get("status") == "ok")
    for rows in buckets:
        if not isinstance(rows, list):
            continue
        for row in rows[:50]:
            if not isinstance(row, dict):
                continue
            provider, url = row.get("provider"), row.get("url")
            if isinstance(provider, str) and provider in {"giphy", "klipy", "gifs_so"} and media_url(url, provider):
                yield url


def resend_request(user_message, historical=()):
    """A narrow affirmative resend request, not a request for a fresh GIF."""
    user = text_content(user_message).strip()
    if len(user) > 4096:
        return False
    return bool(RESEND.fullmatch(user) and REUSE_WORD.search(user)
                and not GENERIC_AGAIN.search(user)
                and (historical or re.search(r"\bgif\b", user, re.I)))


def history_snapshot(history, user_message):
    """Bounded known asset hashes and exact, explicitly authorized resend hashes."""
    known = set()
    latest = {}
    if isinstance(history, (list, tuple)):
        messages = history[-MAX_HISTORY_MESSAGES:]
        names = history_tool_names(messages)
        for message in reversed(messages):
            if not isinstance(message, dict):
                continue
            role = message.get("role")
            current = {}
            if role == "assistant":
                text = text_content(message.get("content"))[:MAX_HISTORY_CHARS]
                urls = (tag_url(match) for match in TAG.finditer(text))
            elif role in ("tool", "function"):
                urls = history_tool_urls(message, names)
            else:
                continue
            for index, url in enumerate(urls):
                if index >= MAX_HISTORY_ASSETS:
                    break
                key, exact = fingerprint(url), exact_fingerprint(url)
                if key is not None:
                    current.setdefault(key, set()).add(exact)
                    if len(current) >= MAX_HISTORY_ASSETS:
                        break
            # Only the prior assistant attachment, not a search result or a
            # preparation never sent, is eligible for "the last GIF".
            if role == "assistant" and current and not latest:
                latest = current
            for key in current:
                if len(known) >= MAX_HISTORY_ASSETS:
                    break
                known.add(key)
            if len(known) >= MAX_HISTORY_ASSETS and latest:
                break
    user = text_content(user_message).strip()
    allowed = {}
    if len(user) > 4096:
        return known, allowed
    if resend_request(user, known) and len(latest) == 1:
        key, exacts = next(iter(latest.items()))
        allowed[key] = exacts - {None}
    explicit_url = SEND_URL.fullmatch(user)
    if explicit_url:
        url = explicit_url.group(1).rstrip(".,;!?")
        key, exact = fingerprint(url), exact_fingerprint(url)
        if key in known and exact is not None:
            allowed.setdefault(key, set()).add(exact)
    return known, allowed


def strip_stale(text, historical, authorized, denied=(), *, block_all=False):
    """Remove stale, opted-out, or repeated managed tags; retain other media.

    First eligible occurrence wins; authorization is exact, while duplicate
    and denial checks use the canonical asset identity.
    """
    removed = 0
    seen = set()

    def replace(match):
        nonlocal removed
        url = tag_url(match)
        key = fingerprint(url)
        if key is None:
            return match.group(0)
        exact = exact_fingerprint(url)
        restricted = key in denied or key in historical or key in authorized
        if block_all or key in seen or (restricted and exact not in authorized.get(key, ())):
            removed += 1
            return ""
        seen.add(key)
        return match.group(0)

    cleaned = TAG.sub(replace, text)
    if removed:
        cleaned = re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", cleaned).strip()
    return cleaned, removed
