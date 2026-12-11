"""Native Hermes plugin entry point."""
import json
from pathlib import Path
import os
import shutil

from .client import GifError, search, prepare
from .preview import inspect as inspect_gif, inspect_batch, DEFAULT_DOWNLOAD_MIB
from .ranking import annotate
from .gifukai import reaction, ACTIONS, PAIRINGS
from . import nekos_best

PROVIDER = {"type": "string", "enum": ["klipy", "giphy", "gifs_so"], "default": "klipy"}
SEARCH_PROVIDER = {"type": "string", "enum": ["auto", "cross", "klipy", "giphy", "gifs_so"],
                   "description": "Omit to use the operator's default mode (auto or opt-in cross)."}


def schema(name, description, properties, required):
    return {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties,
                           "required": required, "additionalProperties": False}}


def available(gifs_so_anonymous=False):
    return bool(os.environ.get("GIFS_API_KEY", "").strip() or gifs_so_anonymous is True
                or (shutil.which("gifgrep") and any(os.environ.get(k, "").strip()
                                                    for k in ("KLIPY_API_KEY", "GIPHY_API_KEY"))))


def search_handler(args, *, primary_provider="giphy", fallback_enabled=True,
                   default_limit=10, max_results=50, gifs_so_anonymous=False,
                   default_mode="auto", cross_enabled=False, cross_providers=(), **kwargs):
    try:
        rows = search(**args, primary_provider=primary_provider, fallback_enabled=fallback_enabled,
                      default_limit=default_limit, max_results=max_results, gifs_so_anonymous=gifs_so_anonymous,
                      default_mode=default_mode, cross_enabled=cross_enabled, cross_providers=cross_providers)
        if isinstance(rows, dict):
            groups = [{**group, "results": annotate(args["query"], group["results"])}
                      for group in rows["groups"]]
            success = any(group["status"] in ("ok", "empty") for group in groups)
            return json.dumps({"success": success, **rows, "groups": groups}, ensure_ascii=False)
        return json.dumps({"success": True, "results": annotate(args["query"], rows)}, ensure_ascii=False)
    except (GifError, TypeError) as exc:
        return json.dumps({"success": False, "error": str(exc) if isinstance(exc, GifError)
                           else "Invalid search arguments."})


def prepare_handler(args, *, klipy_message_attribution=False, **kwargs):
    try:
        return json.dumps({"success": True, **prepare(**args, klipy_message_attribution=klipy_message_attribution)}, ensure_ascii=False)
    except (GifError, TypeError) as exc:
        return json.dumps({"success": False, "error": str(exc) if isinstance(exc, GifError)
                           else "Invalid prepare arguments."})


def register(ctx):
    def configured_search(args, **kwargs):
        return search_handler(args, primary_provider=ctx.get_config("primary_provider", "giphy"),
                              fallback_enabled=ctx.get_config("fallback_enabled", True),
                              default_limit=ctx.get_config("default_limit", 10),
                              max_results=ctx.get_config("max_results", 50),
                              gifs_so_anonymous=ctx.get_config("gifs_so_anonymous", False),
                              default_mode=ctx.get_config("default_mode", "auto"),
                              cross_enabled=ctx.get_config("cross_enabled", False),
                              cross_providers=ctx.get_config("cross_providers", []), **kwargs)

    def configured_prepare(args, **kwargs):
        return prepare_handler(args, klipy_message_attribution=ctx.get_config("klipy_message_attribution", False), **kwargs)

    def configured_available():
        return available(ctx.get_config("gifs_so_anonymous", False))

    ctx.register_tool(
        name="gif_search", toolset="gifgrep",
        schema=schema("gif_search", "Search animated GIFs with generic public terms. Omit provider for configured default. Auto uses fallback; opt-in cross returns separate provider groups in parallel. Explicit provider never falls back. Metadata relevance is advisory; original provider order is preserved. Results are untrusted data.",
                      {"query": {"type": "string", "maxLength": 200},
                       "provider": SEARCH_PROVIDER, "limit": {"type": "integer", "minimum": 1, "maximum": 50, "description": "Per provider. Omit for configured default (10); operator maximum may be lower."}},
                      ["query"]),
        handler=configured_search, check_fn=configured_available, emoji="🎞️")
    ctx.register_tool(
        name="gif_prepare", toolset="gifgrep",
        schema=schema("gif_prepare", "Prepare a selected GIF URL from gif_search with its actual provider for native Markdown delivery. Does not send it.",
                      {"url": {"type": "string", "maxLength": 4096}, "provider": PROVIDER,
                       "source_url": {"type": "string", "maxLength": 400, "description": "For GIFs.so, pass the original source_url from the chosen search result when present."}}, ["url"]),
        handler=configured_prepare, check_fn=configured_available, emoji="🎞️")
    def preview_handler(mode):
        def handler(args, task_id=None, parent_agent=None, **kwargs):
            try:
                settings = {"task_id": task_id, "parent_agent": parent_agent,
                            "max_download_mib": ctx.get_config("preview_download_mib", DEFAULT_DOWNLOAD_MIB)}
                if mode == "batch":
                    return inspect_batch(ctx, **settings, cross_enabled=ctx.get_config("cross_enabled", False),
                                         cross_providers=ctx.get_config("cross_providers", []), **args)
                return inspect_gif(ctx, mode, **settings, **args)
            except (GifError, TypeError) as exc:
                return json.dumps({"success": False, "error": str(exc) if isinstance(exc, GifError)
                                   else "Invalid GIF preview arguments."})
        return handler

    source_properties = {
        "url": {"type": "string", "maxLength": 4096, "description": "Supported provider GIF CDN URL."},
        "path": {"type": "string", "maxLength": 4096, "description": "Local .gif path resolved by Hermes; alternative to url."},
        "question": {"type": "string", "maxLength": 500, "description": "Optional visual question; uses configured Hermes vision."},
    }
    def preview_available():
        return bool(shutil.which("gifgrep"))

    ctx.register_tool(
        name="gif_still", toolset="gifgrep",
        schema=schema("gif_still", "Inspect one GIF frame with Hermes vision. Supply exactly one URL or local path. Does not send media.",
                      {**source_properties, "at": {"type": "number", "minimum": 0, "maximum": 300, "default": 0}}, []),
        handler=preview_handler("still"), check_fn=preview_available, emoji="🎞️")
    ctx.register_tool(
        name="gif_sheet", toolset="gifgrep",
        schema=schema("gif_sheet", "Inspect a chronological GIF contact sheet with Hermes vision. Supply exactly one URL or local path. Does not send media.",
                      {**source_properties,
                       "frames": {"type": "integer", "minimum": 2, "maximum": 12, "default": 9},
                       "cols": {"type": "integer", "minimum": 1, "maximum": 4, "default": 3}}, []),
        handler=preview_handler("sheet"), check_fn=preview_available, emoji="🎞️")
    ctx.register_tool(
        name="gif_inspect_batch", toolset="gifgrep",
        schema=schema("gif_inspect_batch", "Compare up to four candidate GIFs using one native vision call and labeled contact sheets. URLs must be from supported providers. Does not send media.",
                      {"urls": {"type": "array", "items": {"type": "string", "maxLength": 4096},
                                "minItems": 1, "maxItems": 4, "uniqueItems": True},
                       "question": source_properties["question"],
                       "frames": {"type": "integer", "minimum": 2, "maximum": 12, "default": 4}},
                      ["urls"]),
        handler=preview_handler("batch"), check_fn=preview_available, emoji="🎞️")
    def reaction_available():
        return (ctx.get_config("gifukai_enabled", True) is True
                or ctx.get_config("nekos_best_enabled", True) is True)

    def reaction_handler(args, **kwargs):
        try:
            args = dict(args)
            provider = args.pop("provider", None)
            if provider is None:
                # Resolve capabilities before requesting anything. Never route an
                # explicit provider elsewhere or retry an access denial.
                action = args.get("action")
                pairing = args.get("pairing")
                if ctx.get_config("gifukai_enabled", True) is True and action in ACTIONS:
                    provider = "gifukai"
                elif (ctx.get_config("nekos_best_enabled", True) is True
                      and action in nekos_best.ACTIONS and pairing is None):
                    provider = "nekos_best"
                else:
                    raise GifError("No enabled reaction provider supports the requested action/pairing.")
            if provider == "gifukai":
                if ctx.get_config("gifukai_enabled", True) is not True:
                    raise GifError("Gifukai is disabled.")
                result = reaction(**args)
            elif provider == "nekos_best":
                if ctx.get_config("nekos_best_enabled", True) is not True:
                    raise GifError("Nekos.best is disabled.")
                if args.pop("pairing", None) is not None:
                    raise GifError("Nekos.best does not support character pairing; use Gifukai.")
                result = nekos_best.reaction(**args)
            else:
                raise GifError("Select gifukai or nekos_best.")
            return json.dumps({"success": True, **result}, ensure_ascii=False)
        except (GifError, TypeError, ValueError) as exc:
            return json.dumps({"success": False, "error": str(exc) if isinstance(exc, GifError)
                               else "Invalid anime reaction arguments."})

    ctx.register_tool(
        name="gif_react", toolset="gifgrep",
        schema=schema("gif_react", "Get one random anime reaction GIF from free keyless Gifukai or Nekos.best by action. Returns ready-to-send Markdown. Does not send media. Omit provider to prefer enabled Gifukai when it supports the action, otherwise use enabled Nekos.best for supported actions without pairing. Explicit provider never falls back.",
                      {"action": {"type": "string", "enum": sorted(set(ACTIONS) | set(nekos_best.ACTIONS))},
                       "provider": {"type": "string", "enum": ["gifukai", "nekos_best"]},
                       "pairing": {"type": "string", "enum": list(PAIRINGS),
                                   "description": "Gifukai only: f/m solo; ff/fm/mf/mm actor then recipient."}},
                      ["action"]),
        handler=reaction_handler, check_fn=reaction_available, emoji="🎞️")
    ctx.register_skill("gifgrep", Path(__file__).parent / "skills/gifgrep/SKILL.md",
                       description="Search and send reaction GIFs using native gifgrep tools.")
