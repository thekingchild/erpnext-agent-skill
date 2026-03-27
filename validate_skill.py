#!/usr/bin/env python3
"""Local manifest validator for this skill package.

This validates the baseline fields across:
- skill.json
- openclaw.skill.json
- copaw.skill.json
"""

import json
import sys
from pathlib import Path


REQUIRED = ["name", "display_name", "version", "entrypoint", "description", "requires"]


def validate_manifest(path: Path) -> list[str]:
    errors: list[str] = []
    if not path.exists():
        return [f"Missing file: {path}"]

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"Invalid JSON in {path}: {exc}"]

    for key in REQUIRED:
        if key not in data:
            errors.append(f"{path}: missing required key '{key}'")

    entrypoint = data.get("entrypoint")
    if isinstance(entrypoint, str) and not Path(entrypoint).exists():
        errors.append(f"{path}: entrypoint does not exist: {entrypoint}")

    intents = data.get("intents")
    if intents is not None and not isinstance(intents, list):
        errors.append(f"{path}: intents must be a list")

    return errors


def main() -> int:
    files = [
        Path("skill.json"),
        Path("openclaw.skill.json"),
        Path("copaw.skill.json"),
    ]
    all_errors: list[str] = []
    for f in files:
        all_errors.extend(validate_manifest(f))

    if all_errors:
        print("Manifest validation failed:")
        for err in all_errors:
            print(f"- {err}")
        return 1

    print("All manifests are valid.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
