# Hermes GIFgrep

A native [Hermes Agent](https://github.com/NousResearch/hermes-agent) plugin and skill for searching and sharing animated reaction GIFs in chat. It connects GIPHY, KLIPY, GIFs.so, Gifukai and Nekos.best through six native tools, with configurable automatic fallback, optional federated search and visual GIF inspection. No extra server, MCP service, container, Python dependency or changes to Hermes core.

[![CI](https://github.com/isyuricunha/hermes-gifgrep/actions/workflows/ci.yml/badge.svg)](https://github.com/isyuricunha/hermes-gifgrep/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/isyuricunha/hermes-gifgrep)](https://github.com/isyuricunha/hermes-gifgrep/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> [!IMPORTANT]
> Each media provider has its own terms, attribution requirements and restrictions. In particular, Nekos.best prohibits commercial use and downloading media assets; Gifukai prohibits dataset collection and AI training. Read [third-party provider policies](#third-party-provider-policies) before enabling integrations or using visual inspection. This project's MIT license covers its own code, not third-party GIFs or API usage rights.

## Features

- Native Hermes plugin and bundled skill for natural GIF reactions.
- GIPHY and KLIPY via [gifgrep](https://github.com/steipete/gifgrep); GIFs.so through its REST API.
- Sequential provider fallback, explicit provider selection and opt-in parallel cross-search.
- Configurable result limits, provider priority and default search mode.
- GIF URL validation, provider attribution and native chat delivery without rehosting.
- Optional batched visual comparison and metadata relevance hints, using native gifgrep [still](https://gifgrep.com/still.html) and [sheet](https://gifgrep.com/sheet.html) commands with Hermes vision.
- Optional anonymous GIFs.so access, with no account or API key required where supported.

## Use cases

Give a personal assistant a more expressive way to respond in casual conversations, celebrate a successful task, or find a specific reaction GIF on request. For example:

| User request | Agent behavior |
| --- | --- |
| Send me a laughing anime GIF. | Search using the operator's default mode, select a relevant GIF and reply with the animation. |
| Find a celebration GIF using KLIPY. | Search only KLIPY, without fallback. |
| Search for a happy cat GIF across providers. | Use opt-in cross-search when authorized; inspect separate provider results and send one appropriate reaction. |
| Find a chibi laugh GIF and check what actually happens before sending it. | Search, inspect the chosen candidate with a contact sheet, and send the original animation. |
| What happens in this local animated GIF? | Sample its frames and use Hermes vision to describe the visible reaction. |

Hermes handles delivery to the current conversation. Telegram animation delivery has been tested with GIPHY, KLIPY, GIFs.so and Gifukai. A further isolated Gifukai check used the Hermes 1.0.1 native Markdown extraction and Telegram adapter, with a real Bot API animation acknowledgment and source credit, without a local media download or a second gateway. Native delivery with Nekos.best and Discord delivery have not yet been verified.

## Origin and credits

This project was inspired by the [gifgrep skill in OpenClaw](https://github.com/openclaw/openclaw/blob/main/skills/gifgrep/SKILL.md) and Peter Steinberger's [gifgrep CLI](https://github.com/steipete/gifgrep) ([website](https://gifgrep.com/)). Rather than requiring agents to invoke a shell command themselves, Hermes GIFgrep adapts that workflow to the native plugin and skill interfaces of [Hermes Agent](https://github.com/NousResearch/hermes-agent), adding configurable routing, safe media preparation and a direct GIFs.so adapter. It is an independent community project, not an official extension of OpenClaw, Nous Research or the media providers.

## Requirements

- Hermes Agent 1.0.0 or a compatible later release.
- gifgrep 0.4.6 or later on the Hermes process PATH for GIPHY and KLIPY. GIFs.so search and Gifukai/Nekos.best reactions do not require the CLI, but visual inspection does.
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

## Keyless anime reactions: Gifukai

[Gifukai](https://gifukai.com/) provides a free category-based anime reaction API for chat bots, without registration, API keys or prepaid credits. The public API has no published rate limit, but the service can apply abuse controls and its terms may change. See the [API documentation](https://gifukai.com/docs) and [terms](https://gifukai.com/legal/terms).

Use the native `gif_react` tool for a spontaneous anime reaction, for example:

```json
{"action":"laugh","pairing":"f"}
```

It requests one random GIF from the selected action and returns a validated media URL and ready-to-send Markdown preserving the original anime title. Pairing is optional: `f` and `m` select solo characters; `ff`, `fm`, `mf` and `mm` select actor/recipient pairings. A simple laugh, hug, blush, smile or celebration can be sent without a separate preparation call. A selected GIF may be inspected with the existing vision tools when necessary. The API is not a full-text search engine, so Gifukai does not participate in automatic search fallback or cross-search; those modes retain their existing three search providers. No scraping, bulk downloads, library archiving or training datasets are supported.

Enabled by default. Disable if desired:

```bash
hermes config set plugins.entries.gifgrep.settings.gifukai_enabled false
```

Gifukai is operated by [lucialv](https://github.com/lucialv); this integration is independently implemented against the public API, not copied from the service's [source repository](https://github.com/lucialv/gifukai-api). Media rights remain with the original owners.

Gifukai may reuse the same media across reactions (for example, a greeting can use an asset stored under the wave category). The adapter verifies the returned action and pairing independently of the CDN storage path, while strictly validating the HTTPS media URL.

## Keyless anime reactions: Nekos.best

[Nekos.best](https://nekos.best/) provides 59 anime GIF categories without registration, API keys, paid tiers or credits. Select it explicitly with the same native reaction tool:

```json
{"provider":"nekos_best","action":"laugh"}
```

The adapter requests one result from the documented v2 API, preserves its original URL and anime metadata, and returns Markdown for native animated delivery. The FAQ does not require a provider branding footer; existing creator/source credits must not be obscured. Pairing filters remain exclusive to Gifukai. When no provider is specified, the tool selects an enabled provider that supports the requested action (preferring Gifukai). For implicit reactions, `fallback_enabled` also permits one attempt with another compatible enabled reaction provider after a transient failure or no match. Pairing is never discarded; explicit provider selection, access errors and malformed responses never fall back. Nekos.best is intended for personal, noncommercial use. Read the [provider policy notice below](#third-party-provider-policies), especially the restrictions on downloading and temporary visual inspection.

Enabled by default. Disable with:

```bash
hermes config set plugins.entries.gifgrep.settings.nekos_best_enabled false
```

Nekos.best reactions are separate from the three general-purpose search providers; mixed-provider search and preview opt-in rules remain unchanged.

## Third-party provider policies

**Independent integration.** Hermes GIFgrep is not affiliated with or endorsed by the media providers. The project license applies only to this project's code. Provider terms and the original creators' rights govern access to and use of media. The availability of a tool is not proof of permission.

| Provider | Official policies |
| --- | --- |
| GIPHY | [API terms](https://support.giphy.com/hc/en-us/articles/360028134111-GIPHY-API-Terms-of-Service), [API documentation](https://developers.giphy.com/docs/api/) |
| KLIPY | [API terms](https://klipy.com/support/api-terms), [integration documentation](https://docs.klipy.com/) |
| GIFs.so | [API documentation](https://gifs.so/docs), [pricing](https://gifs.so/pricing) |
| Gifukai | [Terms of service](https://gifukai.com/legal/terms) |
| Nekos.best | [Terms of service](https://docs.nekos.best/legal/tos), [FAQ](https://docs.nekos.best/getting-started/faq) |

### Gifukai and Nekos.best

Policy review: December 10, 2026. The official documents take precedence over this summary.

- **Gifukai:** permits use in applications and bots, including commercial use under its conditions. Preserve supplied source attribution. Do not collect its library, redistribute it as a dataset or competing service, or use its media for model training or fine-tuning.
- **Nekos.best:** noncommercial use only. Its terms prohibit rehosting, monetization, obscuring credits, automated extraction and training-data collection. The FAQ explicitly extends its media restrictions to downloading and caching actual GIF/image assets; it does not state an exception for temporary downloads. Private caching of JSON API responses is distinct from caching media. Provider branding is optional, and creator credits are encouraged.
- **Both providers:** retain original ownership rights, prohibit AI training/data collection with their media, and may enforce traffic and abuse restrictions. Free access is not a guarantee of unlimited availability.

### Media delivery and visual inspection

The reaction adapters request metadata and return the provider's original media URL in Markdown. Hermes, rather than this plugin, handles the chat platform's native animation delivery. Depending on the gateway and platform, this may involve fetching, transferring or retaining media on platform infrastructure.

Optional vision tools fetch GIF bytes, generate temporary frames/contact sheets and pass those images to Hermes' configured vision system for inference. They are not designed to create datasets or train models. Temporary plugin files are removed, but normal Hermes, model-provider and messaging-platform retention may still apply. This is not a claim that temporary processing is permitted under every provider's terms.

> [!WARNING]
> Nekos.best's FAQ expressly prohibits downloading media, and its terms prohibit automated extraction. We have not obtained a provider determination that temporary frame extraction, external vision inference or native delivery involving media transfers is permitted. Do not use those workflows with Nekos.best unless the relevant use is confirmed permissible. Use only the original URL where permitted, preserve existing credits, and disable the provider if your intended workflow cannot comply.

To disable Nekos.best entirely:

```bash
hermes config set plugins.entries.gifgrep.settings.nekos_best_enabled false
```

Do not bypass provider safeguards or access denials. Obtain any necessary approvals before server-side integration, cross-search or other restricted usage. See the [cross-search warning](#cross-search-opt-in) and [provider attribution guidance](#provider-attribution). Review current provider policies before use.

## Search modes

| Provider argument | Behavior |
| --- | --- |
| Omitted | Use the configured default mode (`auto` by default). |
| `auto` | Sequential priority and fallback, even if cross is the configured default. |
| `cross` | Parallel searches of explicitly opted-in providers. Disabled by default. |
| `giphy`, `klipy`, `gifs_so` | Search only the named provider. Never fall back. |

### Automatic fallback

Automatic searches prefer GIPHY, then KLIPY, then GIFs.so. Only configured credentials or opted-in GIFs.so anonymous access are used. Automatic fallback skips CLI-backed providers if gifgrep is unavailable and a REST provider is configured. Explicit provider selection and disabled fallback do not switch providers. Results come from a single provider in their original order.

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

See [API documentation](https://gifs.so/docs) and [pricing](https://gifs.so/pricing) for current limits. No registration or paid upgrade is performed automatically. The REST adapter uses a fixed HTTPS endpoint, identifies the application, validates CDN URLs and does not retry authenticated failures anonymously. Recognized original Tenor links and GIFs.so source pages are preserved when available. Pass the selected result's `source_url` to `gif_prepare` to include it in the returned Markdown. Arbitrary third-party links are not accepted. Sponsor entries are not organic results; this plugin sends single reactions instead of rendering a browsing picker. Review the applicable sponsor, attribution and content requirements.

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
| `gif_prepare` | Validate a chosen search GIF URL and return Markdown with provider-specific message attribution. Omit the provider to infer it from the known CDN; explicit mismatches are rejected. No API request or key is required for preparation. |
| `gif_still` | Extract one frame at a timestamp and inspect it through Hermes vision. |
| `gif_sheet` | Inspect a contact sheet of chronologically sampled GIF frames using Hermes vision. |
| `gif_inspect_batch` | Compare up to four candidates in one labeled image and one native vision dispatch. |
| `gif_react` | Retrieve one keyless anime reaction from Gifukai or Nekos.best, with source metadata and ready-to-send Markdown. |

Sequential and explicit search return `results`. Cross-search returns `mode: cross` and `groups`; each group has `provider`, `status`, `results` and, when relevant, a sanitized `error`. Statuses are `ok`, `empty`, `unavailable`, `error` and `not_configured`.

Search and preparation do not download, proxy, rehost, cache or directly send messages. Optional visual inspection temporarily processes GIF bytes; Hermes handles delivery of the original animation. Follow all provider branding, reporting and delivery requirements, including any requirements beyond the text attribution supplied by this plugin. Send only generic public search terms, not private messages. GIPHY uses rating G; KLIPY's upstream CLI uses its low content filter; GIFs.so does not expose an equivalent rating filter. Results are not independently moderated.

### Optional automatic attachment recovery

Enable with `hermes config set plugins.entries.gifgrep.settings.auto_attach_enabled true`. The native `transform_llm_output` hook appends a single successfully prepared GIF when the final Telegram reply omits it. It is scoped to the exact top-level session and turn; it never downloads media, sends directly, or makes another model call. Only a normal completed final model response qualifies. Multiple different candidates, existing media, silent replies, failed or opted-out preparation and missing turn identities are not automatically attached. Use `attach_to_reply=false` for tests or preparation without delivery; the historical GIF guard also suppresses manual embedding of that opted-out asset in the same turn. State is bounded and in memory only. Other platforms keep the explicit Markdown workflow. Streaming is not held. Hermes uses the first nonempty output transform; other rewriting plugins may take precedence, and actual platform delivery is still subject to its own errors.

### Optional historical GIF guard

Enable with `hermes config set plugins.entries.gifgrep.settings.stale_gif_guard_enabled true`. On Telegram, the final-response hook removes duplicate managed GIF tags, current-turn opted-out assets, and managed GIFs copied from earlier assistant replies or recognized successful GIF tool results unless that exact URL was successfully selected for delivery in the current turn, explicitly requested for delivery by its URL in the current user message, or explicitly requested as a resend of the last unambiguous GIF. Ordinary links, other media, and newly selected GIFs are preserved. Asset matching uses the validated provider host and path without query parameters, but authorization requires the exact validated URL, and the original URL and caption are never rewritten. A later successful selection can authorize the opted-out asset again. The per-turn selection budget is bounded to 256 tool calls; if exceeded, managed GIF attachments are suppressed rather than retaining unbounded state. The last-GIF resend target is drawn only from prior assistant attachments, not unsent search or preparation results. A narrow explicit resend with no unambiguous target receives a turn-local clarification hint; managed attachments and automatic recovery are suppressed for that turn even if the model tries a new selection. Other media and normal new requests remain unaffected. The guard uses bounded fingerprints of recent assistant history available to the native hook, not a separate message database or persistent media cache. Older history excluded by compaction or truncation is not covered. It uses a deliberately narrow affirmative resend grammar (English and Brazilian Portuguese); if a request is ambiguous, prepare/select the GIF again. This is a final-response guard, not a filter for arbitrary messages sent directly by other tools or already-delivered interim messages.

### Provider attribution

For GIF delivery, finish all tool calls before emitting conversational text. A tool call accompanied by assistant text can create an interim message in Hermes. After the last tool result, compose one final conversational reply (including any follow-up questions) and append the tool's entire returned Markdown block. This ordering is an agent instruction, not a modification to the Hermes gateway or its interim-message settings. The image tag carries attribution and any validated source URL as plain caption text in its alt field. Hermes forwards this field to the native media caption on Telegram. Do not append further conversational text or duplicate credits. The gateway delivers the animation after the text. Attribution-free results use empty alt text, avoiding a redundant GIF label. The source URL remains unchanged and visible in the caption; rendering and link behavior depend on the platform. Other platforms may render captions differently.

This integration uses [KLIPY](https://klipy.com/), [GIPHY](https://giphy.com/) and [GIFs.so](https://gifs.so/).

KLIPY's [API attribution guidelines](https://docs.klipy.com/gif-api/gifs-search-api) make the shared-content watermark and per-content “Powered by KLIPY” mark optional. The plugin omits that message footer by default; the provider remains identified in tool results and the plugin description. Operators must still provide visible application-level branding and any supplied creator/source attribution under the [KLIPY API terms](https://klipy.com/support/api-terms). A README credit alone is not a substitute for required user-facing branding. To restore the optional message footer:

```bash
hermes config set plugins.entries.gifgrep.settings.klipy_message_attribution true
```

GIPHY's [API attribution requirements](https://developers.giphy.com/docs/api/) require visible branding where its API is used; its message text remains unchanged. Operators are responsible for any required official marks and creator/source credits. GIFs.so attribution text remains unchanged, and source links should be preserved when available. The KLIPY setting does not affect either provider.

## Visual inspection

The bundled skill uses visual inspection on request or when a candidate's title is ambiguous. Ordinary reactions do not require an additional vision call. Both tools accept exactly one supported provider GIF URL or a local `.gif` path, plus an optional visual question. Examples:

```json
{"url":"<GIF URL returned by gif_search>","frames":9,"cols":3,"question":"Is the character laughing or crying?"}
```

For `gif_still`, use `at` in seconds (0–300) instead of `frames` and `cols`. The contact sheet uses 9 frames and up to 3 columns by default (2 columns when only 2 frames are requested), with 2–12 sampled frames and 1–4 columns. Explicit columns cannot exceed frames. The CLI may return fewer distinct frames when the source is short. Sample order is chronological, not a full video analysis.

The implementation delegates to Hermes' existing `vision_analyze` tool through its native plugin dispatch interface. It uses the configured main model's native vision or auxiliary vision model, rather than a separate inference client. Visual calls may consume model tokens or provider quota. The model can infer motion from sampled frames, but cannot see every moment or hear audio.

Remote GIFs are limited to the supported provider CDNs and downloaded using Hermes' SSRF-protected HTTP client, with no redirects or provider credentials. Local paths use the Hermes media resolver and its filesystem restrictions. Processing is bounded to 15 MiB of GIF input by default (configurable between 1 and 20 MiB), 1024 pixels per edge, 512 source frames, 32 million cumulative decoded canvas pixels, 8 million sheet pixels and 8 MiB of PNG output. At most two extractions per plugin process can run concurrently; extraction has a 20-second subprocess timeout. Oversized or unsupported GIFs can still be sent through the original search/prepare workflow without inspection.

Temporary input is removed automatically on completion or error. The preview itself is not saved or rehosted by this plugin; normal Hermes model/history retention still applies. Review the applicable media processing, provider and model terms. A successful preview does not mean the GIF has been delivered to chat.

Compatibility: visual inspection uses Hermes' documented tool dispatcher and SSRF client, and the public registry for vision availability, plus currently internal helpers for media resolution and website policy. Those internal helpers may change in future Hermes releases. If they disappear, preview operations fail closed with an actionable compatibility error; the plugin never substitutes unrestricted file reads or network access. Hermes 1.0.0 is the verified baseline; search and preparation do not depend on the preview helpers at import time.

### Batch inspection and metadata relevance

`gif_search` now returns an advisory `metadata_relevance` score from 0 to 100, calculated from normalized query terms matching titles (weight 3), tags (weight 2) or descriptions (weight 1), when available. The score is lexical, not a confidence score or a visual judgment. Provider ordering and separate cross-search groups are preserved; missing metadata is not invented. GIFs.so exposes tags and descriptions; gifgrep supplies titles and any available tags.

Use `gif_inspect_batch` for two or more promising candidates instead of repeated vision calls:

```json
{"urls":["<first GIF URL>","<second GIF URL>"],"question":"Which GIF best shows a laughing cat?","frames":4}
```

Each batch accepts 1–4 distinct URLs and prepares up to two candidates concurrently. The default is four chronological samples per GIF (2–12 configurable). Candidate numbers match input order; failed candidates remain explicitly identified. Successful panels form one labeled image up to 1440×1440 pixels using Pillow already bundled with Hermes. The plugin dispatches vision once per successful batch; actual model latency and token use depend on Hermes and its configured provider. Multi-provider batches respect the existing cross-search opt-in and participant list. If all candidates fail, no vision call is made.

The administrator may configure the input limit without changing code:

```bash
hermes config set plugins.entries.gifgrep.settings.preview_download_mib 15
```

The default is 15 MiB; values 1–20 are supported, matching gifgrep's encoded-input ceiling of 20 MiB. The existing dimension, frame and decoded-pixel budgets still apply. This setting controls visual inspection, not search or final GIF delivery. For local files, Hermes resolves the source before the plugin applies its encoded-input limit; the plugin does not replace Hermes’ sandbox and credential-read protection with direct filesystem access.

## Development and validation

```bash
python -m unittest discover -s tests -v
hermes plugins validate .
hermes plugins doctor --ci .
```

The standard-library adapters use bounded responses, timeouts, CDN allowlists and sanitized errors. CI tests Python 3.11–3.14 on Linux AMD64 and Python 3.14 on Linux ARM64, exercises real gifgrep extraction with architecture-matched checksum-verified binaries, and publishes releases via Semantic Release. GitHub Actions are pinned to verified stable release commits.

For an explicit live metadata check, run:

```bash
python -B scripts/smoke_public.py
```

This sends a small number of anonymous/keyless requests to GIFs.so, Gifukai and Nekos.best, validates media URL and Markdown contracts, and checks returned GIFs.so source credits. It uses no operator credentials, downloads no GIFs and calls no models. The script is not executed by CI.

Individual authenticated GIPHY/KLIPY and anonymous GIFs.so searches and Telegram delivery have been tested. Visual extraction has been tested with synthetic GIFs and real GIFs.so media on Linux ARM64, including Hermes local resolution and native multimodal image preparation. Individual still/sheet and federated search were validated through real Telegram conversations. Batch preparation, concurrent extraction and native multimodal dispatch are tested. A synthetic two-candidate vision check through Hermes image preparation and SenseNova Flash Lite correctly selected the blue candidate with a sufficient completion budget; this does not establish accuracy on arbitrary animated GIFs. A separate live tool-selection check selected Gifukai and preserved its delivery Markdown and source attribution. These model tests did not send Telegram messages. Cross-search concurrency, independent failures and routing are tested offline; live federated use remains subject to applicable provider approvals. Original Tenor source links from GIFs.so have been observed and validated. Discord delivery, Nekos.best animation delivery and provider production approvals remain unverified.

### Release verification

The release job validates both manifest versions, the published tag, the Semantic Release Git note and the stable GitHub Release. Run `bash scripts/verify_release.sh` with authenticated Git and GitHub CLI access to verify publication independently. If publication stops after pushing a tag, inspect the existing commit, tag, notes and release before attempting recovery; do not delete published tags or rewrite history. The version-update script checks both manifest versions before writing either file. Release tooling runs on Node 26 LTS (26.13 or newer), with the official composable Semantic Release core 1.0.0, with lockfile-based installation and lifecycle scripts disabled; these development dependencies are not part of the installed Python plugin. The core composition excludes the unused npm publishing adapter and uses the stable official Git/GitHub plugins. Legacy peer resolution avoids installing the full CLI solely to satisfy historical peer declarations. CI audits all locked dependencies and fails on any advisory.

## License

[MIT](LICENSE) for this plugin. gifgrep and media remain subject to their own licenses and provider terms.
