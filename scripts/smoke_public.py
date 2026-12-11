"""Opt-in live metadata smoke checks; no media downloads or model calls."""
import importlib.util
from pathlib import Path
import sys
from unittest.mock import patch


def main():
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("gifgrep_smoke", root / "__init__.py",
                                                  submodule_search_locations=[str(root)])
    plugin = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = plugin
    spec.loader.exec_module(plugin)
    client = sys.modules[spec.name + ".client"]
    # Keep the smoke test anonymous even when an operator has keys configured.
    with patch.object(client, "provider_key", return_value=""):
        rows = plugin.search("cat laughing", provider="gifs_so", limit=3, gifs_so_anonymous=True)
        if not rows:
            raise client.GifError("GIFs.so returned no smoke-test candidates.")
        for row in rows:
            result = plugin.prepare(row["url"], source_url=row.get("source_url"))
            if result["provider"] != "gifs_so" or row["url"] not in result["markdown"]:
                raise client.GifError("GIFs.so preparation contract failed.")
            if row.get("source_url") and row["source_url"] not in result["markdown"]:
                raise client.GifError("GIFs.so source credit was lost.")
        print(f"PASS GIFs.so: {len(rows)} anonymous candidates, source and preparation checks")
        for provider, adapter in (("gifukai", plugin.reaction), ("nekos_best", plugin.nekos_best.reaction)):
            result = adapter("wave")
            if result["provider"] != provider or result["action"] != "wave" or not client.media_url(result["url"], provider):
                raise client.GifError(f"{provider} reaction contract failed.")
            if result["url"] not in result["markdown"]:
                raise client.GifError(f"{provider} preparation contract failed.")
            print(f"PASS {provider}: one keyless reaction, validated media URL and Markdown")
    print("Metadata smoke checks completed; no media or model calls made.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Do not print raw exception data, URLs, keys or provider response bodies.
        print(f"Smoke check failed: {type(exc).__name__}", file=sys.stderr)
        raise SystemExit(1) from None
