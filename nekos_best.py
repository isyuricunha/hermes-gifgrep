"""Bounded, keyless anime reaction adapter for the NEKOSBEST v2 API."""
import json
import socket
import ssl
from urllib.error import HTTPError, URLError
from urllib.request import Request, ProxyHandler, build_opener

from .client import GifError, ProviderUnavailable, _NoRedirect, clean_text, media_url

ENDPOINT = "https://nekos.best/api/v2/"
USER_AGENT = "hermes-gifgrep/1 (https://github.com/isyuricunha/hermes-gifgrep)"
ACTIONS = tuple("""angry baka bite bleh blowkiss blush bonk bored carry clap confused cry
cuddle dance facepalm feed handhold handshake happy highfive hug kabedon kick kiss
lappillow laugh lurk nod nom nope nya pat peck poke pout punch run salute shake
shocked shoot shrug sip slap sleep smile smug spin stare tableflip teehee think
thumbsup tickle wag wave wink yawn yeet""".split())
MAX_RESPONSE = 16_384


def reaction(action):
    if action not in ACTIONS:
        raise GifError("Select a supported Nekos.best reaction action.")
    request = Request(ENDPOINT + action + "?amount=1",
                      headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    try:
        with build_opener(ProxyHandler({}), _NoRedirect()).open(request, timeout=10) as response:
            raw = response.read(MAX_RESPONSE + 1)
    except HTTPError as exc:
        if exc.code == 429 or 500 <= exc.code <= 599:
            raise ProviderUnavailable("Nekos.best is temporarily unavailable or rate limited.") from None
        raise GifError(f"Nekos.best returned HTTP {exc.code}.") from None
    except URLError as exc:
        if isinstance(exc.reason, ssl.SSLError):
            raise GifError("Nekos.best TLS verification failed.") from None
        if isinstance(exc.reason, (TimeoutError, ConnectionError, socket.gaierror)):
            raise ProviderUnavailable("Nekos.best network request failed.") from None
        raise GifError("Nekos.best connection failed.") from None
    except (TimeoutError, ConnectionError, socket.gaierror):
        raise ProviderUnavailable("Nekos.best network request failed.") from None
    except (OSError, ValueError):
        raise GifError("Nekos.best request failed.") from None
    if len(raw) > MAX_RESPONSE:
        raise GifError("Nekos.best response exceeded its size limit.")
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError):
        raise GifError("Nekos.best returned invalid JSON.") from None
    rows = data.get("results") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise GifError("Nekos.best returned an unexpected reaction format.")
    row = rows[0]
    url = row.get("url")
    if not media_url(url, "nekos_best") or not url.startswith(ENDPOINT + action + "/"):
        raise GifError("Nekos.best returned an invalid GIF URL.")
    result = {"provider": "nekos_best", "action": action, "url": url,
              "source_anime": clean_text(row.get("anime_name"), 300),
              "attribution": "", "markdown": f"![GIF]({url})"}
    dimensions = row.get("dimensions")
    if isinstance(dimensions, dict):
        for key in ("width", "height"):
            if type(dimensions.get(key)) is int and 0 < dimensions[key] <= 10000:
                result[key] = dimensions[key]
    return result
