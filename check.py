"""Run every local check. CI runs the same command."""

import subprocess
import sys

COMMANDS = [
    ["ruff", "format", "--check", "."],
    ["ruff", "check", "."],
    ["mypy"],
    ["pytest", "-q"],
]


def main() -> int:
    failed = []
    for command in COMMANDS:
        print(f"\n> {' '.join(command)}", flush=True)
        if subprocess.run([sys.executable, "-m", *command]).returncode:  # noqa: S603
            failed.append(command[0])
    print(f"\nFailed: {', '.join(failed)}" if failed else "\nAll checks passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
