"""Allow `python -m nowcast`."""

from nowcast.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
