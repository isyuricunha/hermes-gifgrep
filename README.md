# Hermes GIFgrep

A native [Hermes Agent](https://github.com/NousResearch/hermes-agent) plugin and skill for searching and sharing animated reaction GIFs in chat. It connects GIPHY, KLIPY and GIFs.so through two native tools, with configurable automatic fallback and optional federated search. No extra server, MCP service, container, Python dependency or changes to Hermes core.

[![CI](https://github.com/isyuricunha/hermes-gifgrep/actions/workflows/ci.yml/badge.svg)](https://github.com/isyuricunha/hermes-gifgrep/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/isyuricunha/hermes-gifgrep)](https://github.com/isyuricunha/hermes-gifgrep/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

## Features

- Native Hermes plugin and bundled skill for natural GIF reactions.
- GIPHY and KLIPY via [gifgrep](https://github.com/steipete/gifgrep); GIFs.so through its REST API.
- Sequential provider fallback, explicit provider selection and opt-in parallel cross-search.
- Configurable result limits, provider priority and default search mode.
- GIF URL validation, provider attribution and native chat delivery without rehosting.
- Optional anonymous GIFs.so access, with no account or API key required where supported.

## Use cases

Give a personal assistant a more expressive way to respond in casual conversations, celebrate a successful task, or find a specific reaction GIF on request. For example:

| User request | Agent behavior |
| --- | --- |
| Send me a laughing anime GIF. | Search using the operator's default mode, select a relevant GIF and reply with the animation. |
| Find a celebration GIF using KLIPY. | Search only KLIPY, without fallback. |
| Search for a happy cat GIF across providers. | Use opt-in cross-search when authorized; inspect separate provider results and send one appropriate reaction. |

Hermes handles delivery to the current conversation. Telegram animation delivery has been tested with all three providers; Discord delivery has not yet been verified.

## Origin and credits

This project was inspired by the [gifgrep skill in OpenClaw](https://github.com/openclaw/openclaw/blob/main/skills/gifgrep/SKILL.md) and Peter Steinberger's [gifgrep CLI](https://github.com/steipete/gifgrep) ([website](https://gifgrep.com/)). Rather than requiring agents to invoke a shell command themselves, Hermes GIFgrep adapts that workflow to the native plugin and skill interfaces of [Hermes Agent](https://github.com/NousResearch/hermes-agent), adding configurable routing, safe media preparation and a direct GIFs.so adapter. It is an independent community project, not an official extension of OpenClaw, Nous Research or the media providers.

## Requirements

- Hermes Agent 1.0.0 or a compatible later release.
- gifgrep 0.4.6 or later on the Hermes process PATH for GIPHY and KLIPY. GIFs.so does not require the CLI.
- Credentials where required, and applicable provider permission. GIPHY requires client-side requests unless otherwise agreed; KLIPY requires prior approval for server-side integrations. Review the [GIPHY API documentation](https://developers.giphy.com/docs/api/), [GIPHY API terms](https://support.giphy.com/hc/en-us/articles/360028134111-GIPHY-API-Terms-of-Service), and [KLIPY integration requirements](https://docs.klipy.com/) before enabling those providers.

## Installation

For GIPHY and KLIPY, install gifgrep using its [official installation instructions](https://gifgrep.com/install.html). On Linux, use the matching architecture archive and verify the published SHA256SUMS. Check `gifgrep --version`.

```bash
hermes plugins install isyuricunha/hermes-gifgrep
hermes plugins show gifgrep
hermes plugins config gifgrep
```

Configure the keys locally in the Hermes environment (`~/.hermes/.env` for the default profile), only for providers you have permission to use:

| Provider | Environment variable | Documentation / key |
| --- | --- | --- |
| GIPHY | `GIPHY_API_KEY` | [Developer dashboard](https://developers.giphy.com/dashboard/) |
| KLIPY | `KLIPY_API_KEY` | [Partner dashboard](https://partner.klipy.com/) |
| GIFs.so | `GIFS_API_KEY` (optional) | [API documentation](https://gifs.so/docs) |

Never paste keys into agent messages. Ensure the gateway has the CLI on its PATH if needed. Disable the obsolete Tenor skill through Hermes' skill configuration if it competes with this plugin.

To update, run `hermes plugins update gifgrep` and start a new agent session if Hermes reports deferred tool registration.

## Search modes

| Provider argument | Behavior |
| --- | --- |
| Omitted | Use the configured default mode (`auto` by default). |
| `auto` | Sequential priority and fallback, even if cross is the configured default. |
| `cross` | Parallel searches of explicitly opted-in providers. Disabled by default. |
| `giphy`, `klipy`, `gifs_so` | Search only the named provider. Never fall back. |

### Automatic fallback

Automatic searches prefer GIPHY, then KLIPY, then GIFs.so. Only configured credentials or opted-in GIFs.so anonymous access are used. Results come from a single provider in their original order.

Fallback occurs on empty usable results, HTTP 429/5xx or recognized transient network errors and timeouts. Authentication, authorization, other HTTP client errors, malformed responses and unknown failures stop sequential search rather than silently switching providers.

```bash
hermes config set plugins.entries.gifgrep.settings.primary_provider klipy
hermes config set plugins.entries.gifgrep.settings.fallback_enabled false
```

Valid primary providers are `giphy`, `klipy` and `gifs_so`. The remaining providers retain their relative default priority. Fallback is enabled by default. Remove credentials for integrations that are not authorized.

### Cross-search (opt-in)

> [!WARNING]
> GIPHY and KLIPY prohibit combining search results from other providers without explicit written approval. See the [GIPHY API terms](https://support.giphy.com/hc/en-us/articles/360028134111-GIPHY-API-Terms-of-Service) and [KLIPY API terms](https://klipy.com/support/api-terms). Separate groups alone do not establish permission for federated agent selection. Obtain applicable written approvals, including server-side use, and check the other participating provider's terms **before** enabling this feature. The setting is an operator attestation, not verification of provider approval.

Cross-search makes one independent request per opted-in provider concurrently. It returns separate ordered groups with their own provider, status and results. It does not merge, rerank or deduplicate across providers. A failed or unconfigured provider is reported independently; a successful group remains available without retrying the failed provider. If all requests fail, the tool reports failure.

After obtaining the required permissions, use the native settings interface (`hermes plugins config gifgrep`) or edit the plugin's settings in Hermes configuration. Example:

```yaml
plugins:
  entries:
    gifgrep:
      settings:
        cross_enabled: true
        cross_providers: [giphy, klipy, gifs_so]
        default_mode: cross
```

`cross_providers` must contain two or three distinct, approved provider identifiers. It defaults to an empty list. Set `default_mode: auto` to retain the usual sequential behavior while allowing explicit cross requests. To turn off cross-search, set the default mode back to `auto` and set `cross_enabled: false`.

Limits apply **per provider**: with the default limit of 10, three providers may return up to 30 candidates from three requests. At the maximum of 50, up to 150 candidates are possible. This increases quota usage, context size and exposure of the generic query to participating providers. The plugin preserves group order, regardless of completion order; total latency depends on the slowest request. Each CLI invocation has a 20-second timeout; GIFs.so uses a 15-second HTTP socket timeout.

### GIFs.so

Set `GIFS_API_KEY` if you want authenticated access, or explicitly enable anonymous mode:

```bash
hermes config set plugins.entries.gifgrep.settings.gifs_so_anonymous true
```

See [API documentation](https://gifs.so/docs) and [pricing](https://gifs.so/pricing) for current limits. No registration or paid upgrade is performed automatically. The REST adapter uses a fixed HTTPS endpoint, identifies the application, validates CDN URLs and does not retry authenticated failures anonymously. Recognized source links are preserved when available. Sponsor entries are not organic results; this plugin sends single reactions instead of rendering a browsing picker. Review the applicable sponsor, attribution and content requirements.

### Result limits

```bash
hermes config set plugins.entries.gifgrep.settings.default_limit 10
hermes config set plugins.entries.gifgrep.settings.max_results 50
```

Both values must be integers from 1 to 50, with the default no greater than the maximum. Requests above the configured maximum are rejected. Results are not padded or paginated automatically.

## Native tools

| Tool | Purpose |
| --- | --- |
| `gif_search` | Search with the selected mode, optionally specifying a per-provider limit. |
| `gif_prepare` | Validate the chosen GIF URL and its actual provider and return attributed Markdown for native delivery. |

Sequential and explicit search return `results`. Cross-search returns `mode: cross` and `groups`; each group has `provider`, `status`, `results` and, when relevant, a sanitized `error`. Statuses are `ok`, `empty`, `unavailable`, `error` and `not_configured`.

The plugin does not download, proxy, rehost, cache or directly send messages. Hermes handles delivery. Follow all provider branding, reporting and delivery requirements, including any requirements beyond the text attribution supplied by this plugin. Send only generic public search terms, not private messages. GIPHY uses rating G; KLIPY's upstream CLI uses its low content filter; GIFs.so does not expose an equivalent rating filter. Results are not independently moderated.

## Development and validation

```bash
python -m unittest discover -s tests -v
hermes plugins validate .
hermes plugins doctor --ci .
```

The standard-library adapters use bounded responses, timeouts, CDN allowlists and sanitized errors. CI tests Python 3.11–3.14 on Linux and publishes releases via Semantic Release.

Individual authenticated GIPHY/KLIPY and anonymous GIFs.so searches and Telegram delivery have been tested. Cross-search concurrency, independent failures and routing are tested offline; live federated requests require applicable provider approvals and have not been performed. Discord delivery, provider production approvals and broader GIFs.so source-link compatibility remain unverified.

## License

[MIT](LICENSE) for this plugin. gifgrep and media remain subject to their own licenses and provider terms.
