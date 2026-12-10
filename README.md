# Hermes GIFgrep

A lightweight Agent Skill for Hermes Agent that uses the upstream [gifgrep](https://github.com/steipete/gifgrep) CLI for reaction GIF search. No MCP server, daemon, container or Hermes core patch.

## Status

Initial development. The skill uses the documented gifgrep CLI and Hermes media conventions. Authenticated search, installation through the native Skills Hub and end-to-end gateway delivery must be validated before a stable release.

## Requirements

- [Hermes Agent](https://hermesagent.com/)
- gifgrep 0.4.6 or later, with KLIPY support
- A provider API key approved for the intended integration. [KLIPY](https://partner.klipy.com/) is the initial provider; GIPHY is optional subject to its integration terms.

Install gifgrep from its [official releases](https://github.com/steipete/gifgrep/releases) for your architecture and verify the archive against the published SHA256SUMS. Ensure the binary is on the Hermes terminal PATH.

## Development and planned installation

The skill lives in `skills/gifgrep/SKILL.md`. Use the Hermes native skill installer once the repository is accessible to your Skills Hub:

```bash
hermes skills install isyuricunha/hermes-gifgrep/skills/gifgrep
hermes skills config gifgrep
```

The exact repository identifier and authenticated private repository support must be verified on the target Hermes version before deployment. Configure credentials through Hermes locally; never paste API keys in agent conversations. For optional GIPHY usage, configure its key and terminal environment passthrough using Hermes' supported configuration.

## Validation checklist

- [ ] Native install, configuration and update
- [ ] Authenticated KLIPY search and result quality
- [ ] Optional GIPHY search where permitted
- [ ] Safe, bounded media download and attribution
- [ ] Telegram and Discord native animated delivery
- [ ] Missing credentials, empty results, timeout and quota behavior
- [ ] No conflict with the old Tenor skill

## References

- [Hermes skill authoring](https://hermesagent.com/docs/developer-guide/creating-skills)
- [gifgrep documentation](https://gifgrep.com/)
- [Tenor deprecation issue](https://github.com/NousResearch/hermes-agent/issues/4181)
