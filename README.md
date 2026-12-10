# Hermes GIFgrep

Native Hermes Agent plugin for finding and sharing animated reaction GIFs. Uses the upstream [gifgrep](https://github.com/steipete/gifgrep) CLI for KLIPY and GIPHY, plus the native GIFs.so REST API. No additional server, MCP, container, or Hermes core modifications.

## Requirements

- Hermes Agent 1.0.0 or a compatible later release.
- gifgrep 0.4.6 or later on the Hermes process PATH for GIPHY and KLIPY. GIFs.so does not require the CLI.
- A provider API key and permission for your integration. KLIPY requires prior approval for server-side integrations; GIPHY requires client-side requests unless otherwise agreed. Obtain the applicable approval before enabling server-side searches. See [KLIPY integration requirements](https://docs.klipy.com/) and [GIPHY API documentation](https://developers.giphy.com/docs/api/).

## Install

Install gifgrep using its [official installation instructions](https://gifgrep.com/install.html). For Linux, download the matching architecture archive and verify the published SHA256SUMS before installing. Check `gifgrep --version`.

```bash
hermes plugins install isyuricunha/hermes-gifgrep
```

Configure the selected provider key locally in Hermes' environment configuration (`KLIPY_API_KEY` or `GIPHY_API_KEY`). The manifest exposes these as optional secret settings. Never paste credentials into agent messages. Ensure the gateway has the binary on its PATH and reload Hermes as appropriate.

Use `hermes plugins show gifgrep` to check registration and `hermes plugins update gifgrep` for updates. Disable the obsolete Tenor skill through Hermes' skill configuration if it competes with this plugin.

## Use

Ask your agent for a celebration GIF or a reaction. The bundled skill guides appropriate usage.

| Tool | Purpose |
| --- | --- |
| `gif_search` | Search 10 GIFs by default, up to a configurable maximum of 50, using automatic or explicit provider selection. |
| `gif_prepare` | Validate a selected provider CDN URL and produce an attributed Markdown image for the final reply. |

The plugin does not download, proxy, rehost, cache, mix provider results, or send messages by itself. Hermes' gateway handles Markdown image delivery. On supported platforms animated GIF URLs may be sent as animations. Where embedding is unavailable, use the attributed link. Follow all provider branding, reporting and delivery requirements, including any requirements beyond the text attribution supplied by this plugin.

Search queries are sent to the chosen provider. Use generic search terms, not private messages. KLIPY's upstream CLI uses its low content filter; GIPHY uses rating G. Results are not independently moderated.

## Provider selection

Automatic searches prefer GIPHY, then KLIPY, then GIFs.so. Only configured keys for approved integrations are used, except for explicitly enabled GIFs.so anonymous mode. Results always come from a single provider, in its original order. The selected result includes its actual provider for attribution.

Automatic fallback occurs on empty usable results, HTTP 429/5xx, or recognized transient network errors and timeouts. Explicit provider requests never fall back. Authentication, authorization, other HTTP client errors, malformed responses and unknown failures stop the search rather than silently switching providers.

Configure priority and fallback through the native plugin settings:

```bash
hermes plugins config gifgrep
hermes config set plugins.entries.gifgrep.settings.primary_provider klipy
hermes config set plugins.entries.gifgrep.settings.fallback_enabled false
```

Valid primary providers are `giphy`, `klipy`, and `gifs_so`. Remaining providers keep their relative default priority. Default priority is GIPHY; fallback is enabled by default. Remove credentials for providers not authorized for your integration. Do not use fallback to circumvent content restrictions. Each search makes at most one attempt per configured provider, with a 20-second CLI subprocess timeout or a 15-second HTTP socket timeout for GIFs.so. A failed authenticated GIFs.so request never retries anonymously.

### GIFs.so

Set `GIFS_API_KEY` in the Hermes environment using a key from [GIFs.so](https://gifs.so/). For anonymous testing, explicitly opt in through the plugin settings:

```bash
hermes config set plugins.entries.gifgrep.settings.gifs_so_anonymous true
```

The [current API reference](https://gifs.so/docs) lists 30 requests/minute, 300/day anonymously or 500/day with a free key; quotas can change. No automatic registration or paid upgrade is performed. This adapter supports search through the documented REST endpoint and validates exact GIF CDN URLs. Source links are preserved when available. Sponsor entries are not organic GIFs; this plugin sends single reactions rather than rendering a browsing picker. Check applicable sponsor, attribution, and content requirements before using the service. GIFs.so has no equivalent content-rating filter in this API; review results before sharing.

### Result limits

```bash
hermes config set plugins.entries.gifgrep.settings.default_limit 10
hermes config set plugins.entries.gifgrep.settings.max_results 50
```

Both values must be integers from 1 to 50, and the default must not exceed the maximum. Explicit requests above the operator limit are rejected. Search returns at most the requested number of usable GIFs; results are not padded or paginated automatically.

## Development

```bash
python -m unittest discover -s tests -v
hermes plugins validate .
hermes plugins doctor --ci .
```

The standard-library adapter uses configurable provider selection, structured JSON, timeouts, CDN allowlists, and redacted errors. No Python dependencies are required. CI tests Python 3.11–3.14 on Linux and runs Semantic Release on main.

Validated: Hermes 1.0.0 plugin discovery and registration, native validator, ARM64 upstream binary checksum and execution, and offline unit tests. Both providers have been tested end-to-end on Telegram with test keys. Discord delivery and production provider approval remain unverified. GIFs.so's REST contract is covered by offline tests; live anonymous access returned HTTP 403 on the test host. Authenticated GIFs.so access and delivery remain unverified. This is an independent community plugin, not affiliated with Nous Research or the media providers.

## License

MIT for this plugin. gifgrep and media remain subject to their own licenses and provider terms.
