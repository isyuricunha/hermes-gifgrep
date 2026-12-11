"""Recognize historical managed GIF attachments without retaining chat content."""
import hashlib
import re

from .client import media_url

PROVIDERS = ("gifukai", "nekos_best", "giphy", "klipy", "gifs_so")
MAX_HISTORY_MESSAGES = 512
MAX_HISTORY_CHARS = 131072
MAX_HISTORY_ASSETS = 256
# Match the documented Markdown media contract and the current Hermes HTML
# compatibility form. Do not match ordinary links, local files, or other CDNs.
TAG = re.compile(r'!\[([^\]]*)\]\((https?://[^\s\)]+)\)|<img\s+src=["\']?(https?://[^\s"\'<>]+)["\']?\s*/?>\s*(?:</img>)?')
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


def fingerprint(url):
    if not any(media_url(url, provider) for provider in PROVIDERS):
        return None
    return hashlib.sha256(url.encode("ascii")).digest()


def tag_url(match):
    return match.group(2) or match.group(3)


def text_content(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(p["text"] for p in value if isinstance(p, dict)
                         and p.get("type") == "text" and isinstance(p.get("text"), str))
    return ""


def history_snapshot(history, user_message):
    """Bounded prior assistant attachment fingerprints and explicit resend target."""
    known = set()
    latest = set()
    if isinstance(history, (list, tuple)):
        for message in reversed(history[-MAX_HISTORY_MESSAGES:]):
            if not isinstance(message, dict) or message.get("role") != "assistant":
                continue
            text = text_content(message.get("content"))[:MAX_HISTORY_CHARS]
            current = set()
            for match in TAG.finditer(text):
                key = fingerprint(tag_url(match))
                if key is not None:
                    current.add(key)
                    if len(current) >= MAX_HISTORY_ASSETS:
                        break
            if current and not latest:
                latest = current
            for key in current:
                if len(known) >= MAX_HISTORY_ASSETS:
                    break
                known.add(key)
            if len(known) >= MAX_HISTORY_ASSETS:
                # A bounded set of recent assets is sufficient; do not persist
                # URLs or inspect other sessions or a database.
                break
    user = text_content(user_message).strip()[:4096]
    allowed = set()
    if RESEND.fullmatch(user) and REUSE_WORD.search(user) and not GENERIC_AGAIN.search(user) and len(latest) == 1:
        allowed = latest.copy()
    # A URL alone, or a request to analyze it, is not permission to resend.
    explicit_url = SEND_URL.fullmatch(user)
    if explicit_url:
        key = fingerprint(explicit_url.group(1).rstrip(".,;!?"))
        if key in known:
            allowed.add(key)
    return known, allowed


def strip_stale(text, historical, authorized):
    """Remove only historical managed attachment tags; keep ordinary links/text."""
    removed = 0

    def replace(match):
        nonlocal removed
        key = fingerprint(tag_url(match))
        if key is not None and key in historical and key not in authorized:
            removed += 1
            return ""
        return match.group(0)

    cleaned = TAG.sub(replace, text)
    if removed:
        cleaned = re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", cleaned).strip()
    return cleaned, removed
