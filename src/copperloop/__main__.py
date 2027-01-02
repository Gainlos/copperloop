"""Permit isolated stdio clients to use the same interpreter as their host."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
