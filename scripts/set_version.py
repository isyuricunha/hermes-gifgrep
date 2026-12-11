"""Synchronize release versions only after both manifests validate."""
import pathlib
import re
import sys

VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
MANIFESTS = ("plugin.yaml", "skills/gifgrep/SKILL.md")


def set_version(version, root=pathlib.Path(".")):
    if not VERSION.fullmatch(version):
        raise ValueError("Invalid stable version")
    updates = []
    previous = []
    for name in MANIFESTS:
        path = root / name
        original = path.read_text()
        matches = re.findall(r"(?m)^version: ([^\n]+)$", original)
        if len(matches) != 1 or not VERSION.fullmatch(matches[0]):
            raise ValueError(f"Expected one stable version in {name}")
        previous.append(matches[0])
        updates.append((path, re.sub(r"(?m)^version: [^\n]+$", f"version: {version}", original)))
    if len(set(previous)) != 1:
        raise ValueError("Manifest versions differ; reconcile before releasing")
    for path, updated in updates:
        path.write_text(updated)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: set_version.py X.Y.Z")
    try:
        set_version(sys.argv[1])
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
