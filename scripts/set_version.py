"""Synchronize release versions in the two manifests."""
import pathlib
import re
import sys

version = sys.argv[1]
if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
    raise SystemExit("Invalid stable version")
for name in ("plugin.yaml", "skills/gifgrep/SKILL.md"):
    path = pathlib.Path(name)
    updated, count = re.subn(r"(?m)^version: [^\n]+$", f"version: {version}", path.read_text())
    if count != 1:
        raise SystemExit(f"Expected one version in {name}")
    path.write_text(updated)
