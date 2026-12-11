"""Set the standards-version field in a YAML-frontmatter file (SKILL.md, .mdc).

Usage: python add_frontmatter.py <file_path> <new_version>

Thin CLI over ``drift_check.signals.write_signal``, which places the signal
exactly where the drift checker reads it (inside the first ``---`` block of SKILL.md / .mdc), keeping a leading BOM
and the file's line endings. After writing, the file is re-read with
``detect_signal``; if the checker would still not see the new version the
script exits 1, so ``--fix`` never counts a file as fixed when it is not.
Exits 0 on success, 1 on any failure.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from drift_check.signals import detect_signal, write_signal  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(f"usage: {argv[0]} <file_path> <new_version>", file=sys.stderr)
        return 1

    path = Path(argv[1])
    new_version = argv[2]

    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"error: cannot read {path}: {exc}", file=sys.stderr)
        return 1

    try:
        updated = write_signal(path, text, new_version)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    data = updated.encode("utf-8")
    result = detect_signal(path, data)
    if result is None or result.malformed or result.raw_value != new_version:
        print(f"error: {path} would still not carry standards-version {new_version}", file=sys.stderr)
        return 1

    path.write_bytes(data)
    print(f"updated {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
