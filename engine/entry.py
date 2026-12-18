"""Standalone entrypoint for PyInstaller single-file packaging."""
import sys

from engine.__main__ import main


if __name__ == "__main__":
    raise SystemExit(main())
