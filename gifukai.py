"""Single random anime reaction through Gifukai's public v1 API."""
import re
from urllib.parse import urlencode
from urllib.request import Request, ProxyHandler, build_opener

from .client import GifError, _NoRedirect, clean_text, media_url, request_json, delivery_markdown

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
    row = request_json(request, opener=build_opener(ProxyHandler({}), _NoRedirect()),
                       provider="Gifukai", timeout=10, max_bytes=MAX_RESPONSE,
                       not_found="No Gifukai reaction available for the requested action/pairing.")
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
    # Hermes reads alt text literally, including backslashes. Its image regex
    # cannot escape a closing bracket; use visibly equivalent fullwidth
    # delimiters and neutralize untrusted mentions and delivery directives.
    caption_title = anime.translate(str.maketrans({"[": "［", "]": "］", "<": "＜", ">": "＞", "@": "@\u200b"}))
    caption_title = re.sub(r"(?i)(media|https?):", r"\1：", caption_title)
    media = row["url"]
    attribution = "Anime: " + caption_title
    result = {"provider": "gifukai", "action": action, "pairing": row["pairing"],
              "source_anime": anime, "url": media, "attribution": attribution,
              "markdown": delivery_markdown(media, attribution)}
    size = row.get("size_bytes")
    if type(size) is int and size > 0:
        result["size_bytes"] = size
    return result
