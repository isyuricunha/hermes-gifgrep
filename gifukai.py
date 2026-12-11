"""Single random anime reaction through Gifukai's public v1 API."""
import json
import socket
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, ProxyHandler, build_opener

from .client import GifError, ProviderUnavailable, _NoRedirect, clean_text, media_url

ENDPOINT = "https://api.gifukai.com/v1/"
# Canonical actions verified against /v1/actions; no arbitrary URL segments.
ACTIONS = (
    "angry", "bite", "bleh", "blowkiss", "blush", "bonk", "bored", "bye",
    "carry", "clap", "confused", "cry", "cuddle", "dance", "eat", "facepalm",
    "feed", "handhold", "handshake", "happy", "hi", "highfive", "hug", "kick",
    "kill", "kiss", "lappillow", "laugh", "lick", "nod", "nope", "nya", "pat",
    "peek", "poke", "pout", "punch", "run", "salute", "scared", "shake",
    "shocked", "shoot", "shrug", "shy", "sing", "sip", "slap", "sleep",
    "smile", "smug", "sorry", "spin", "stare", "surprised", "taunt", "teehee",
    "think", "thumbsup", "tickle", "tired", "wag", "wallslam", "wave", "wink",
    "yawn", "yay", "yeet",
)
PAIRINGS = ("f", "m", "ff", "fm", "mf", "mm")
MAX_RESPONSE = 16_384


def reaction(action, pairing=None):
    if action not in ACTIONS:
        raise GifError("Select a supported Gifukai reaction action.")
    if pairing is not None and pairing not in PAIRINGS:
        raise GifError("Invalid Gifukai pairing.")
    url = ENDPOINT + action
    if pairing is not None:
        url += "?" + urlencode({"pairing": pairing})
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "hermes-gifgrep/1"})
    try:
        with build_opener(ProxyHandler({}), _NoRedirect()).open(request, timeout=10) as response:
            raw = response.read(MAX_RESPONSE + 1)
    except HTTPError as exc:
        if exc.code == 429 or 500 <= exc.code <= 599:
            raise ProviderUnavailable("Gifukai is temporarily unavailable or rate limited.") from None
        if exc.code == 404:
            raise GifError("No Gifukai reaction available for the requested action/pairing.") from None
        raise GifError(f"Gifukai returned HTTP {exc.code}.") from None
    except URLError as exc:
        if isinstance(exc.reason, ssl.SSLError):
            raise GifError("Gifukai TLS verification failed.") from None
        if isinstance(exc.reason, (TimeoutError, ConnectionError, socket.gaierror)):
            raise ProviderUnavailable("Gifukai network request failed.") from None
        raise GifError("Gifukai connection failed.") from None
    except (TimeoutError, ConnectionError, socket.gaierror):
        raise ProviderUnavailable("Gifukai network request failed.") from None
    except (OSError, ValueError):
        raise GifError("Gifukai request failed.") from None
    if len(raw) > MAX_RESPONSE:
        raise GifError("Gifukai response exceeded its size limit.")
    try:
        row = json.loads(raw)
    except (ValueError, UnicodeError):
        raise GifError("Gifukai returned invalid JSON.") from None
    if not isinstance(row, dict):
        raise GifError("Gifukai returned an invalid reaction object.")
    if row.get("action") != action:
        raise GifError("Gifukai returned a different reaction action.")
    if row.get("content_type") != "image/gif":
        raise GifError("Gifukai did not return a GIF.")
    if row.get("pairing") not in PAIRINGS or (pairing is not None and row.get("pairing") != pairing):
        raise GifError("Gifukai returned an invalid or mismatched pairing.")
    # The API action describes the reaction, not the asset's storage directory.
    # Shared assets can live under a different category (e.g. hi -> wave).
    # Keep strict HTTPS/CDN/UUID validation without guessing storage mappings.
    if not media_url(row.get("url"), "gifukai"):
        raise GifError("Gifukai returned an invalid GIF URL.")
    anime = clean_text(row.get("anime"), 300).strip()
    if not anime:
        raise GifError("Gifukai did not supply the source anime.")
    # Preserve the anime credit, but prevent markup, link and mention injection.
    # Backslash escapes are valid in Markdown; neutralize mentions separately.
    escaped = "".join("\\" + c if c in "\\`*_{}[]()<>#+-.!|~" else c for c in anime)
    escaped = escaped.replace("@", "@\u200b")
    media = row["url"]
    attribution = "Anime: " + escaped
    result = {"provider": "gifukai", "action": action, "pairing": row["pairing"],
              "source_anime": anime, "url": media, "attribution": attribution,
              "markdown": f"![GIF]({media})\n{attribution}"}
    size = row.get("size_bytes")
    if type(size) is int and size > 0:
        result["size_bytes"] = size
    return result
