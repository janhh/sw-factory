#!/usr/bin/env python3
"""Project-local entry point for trusted verification profiles."""

from pathlib import Path

from sw_factory.verification import main


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parents[2]
    raise SystemExit(main(project_root=project_root))
