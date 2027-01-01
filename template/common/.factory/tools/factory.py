#!/usr/bin/env python3
"""Project-local entry point for the installed software factory."""

from pathlib import Path

from sw_factory.cli import main


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parents[2]
    raise SystemExit(main(project_root=project_root))
