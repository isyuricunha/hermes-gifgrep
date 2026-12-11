"""Bounded, keyless anime reaction adapter for the NEKOSBEST v2 API."""
from urllib.request import Request, ProxyHandler, build_opener

from .client import GifError, _NoRedirect, clean_text, media_url, request_json, ReactionNotFound, delivery_markdown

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
    data = request_json(request, opener=build_opener(ProxyHandler({}), _NoRedirect()),
                        provider="Nekos.best", timeout=10, max_bytes=MAX_RESPONSE)
    rows = data.get("results") if isinstance(data, dict) else None
    if rows == []:
        raise ReactionNotFound("No Nekos.best reaction available for the requested action.")
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise GifError("Nekos.best returned an unexpected reaction format.")
    row = rows[0]
    url = row.get("url")
    if not media_url(url, "nekos_best") or not url.startswith(ENDPOINT + action + "/"):
        raise GifError("Nekos.best returned an invalid GIF URL.")
    result = {"provider": "nekos_best", "action": action, "url": url,
              "source_anime": clean_text(row.get("anime_name"), 300),
              "attribution": "", "markdown": delivery_markdown(url)}
    dimensions = row.get("dimensions")
    if isinstance(dimensions, dict):
        for key in ("width", "height"):
            if type(dimensions.get(key)) is int and 0 < dimensions[key] <= 10000:
                result[key] = dimensions[key]
    return result
