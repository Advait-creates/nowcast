"""Command-line interface for catalog inspection and FRED ingestion."""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date

from nowcast import __version__
from nowcast.catalog import catalog_by_id, load_catalog
from nowcast.exceptions import NowcastError
from nowcast.ingest.cache import SeriesCache
from nowcast.ingest.fred import FredClient
from nowcast.ingest.pipeline import ingest_catalog
from nowcast.settings import load_settings


def _configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    if not verbose:
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    return date.fromisoformat(value)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nowcast",
        description="Live U.S. macroeconomic nowcasting platform",
    )
    parser.add_argument("--version", action="version", version=f"nowcast {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    catalog = sub.add_parser("catalog", help="list configured FRED series")
    catalog.add_argument("--category", help="filter by category, e.g. labor")
    catalog.add_argument(
        "--used-for", dest="used_for", help="filter by gdp/inflation/target"
    )

    fetch = sub.add_parser("fetch", help="download series into the local cache")
    fetch.add_argument("series_ids", nargs="*", help="optional subset of FRED ids")
    fetch.add_argument("--force", action="store_true", help="ignore cache TTL")
    fetch.add_argument("--vintage", help="ALFRED vintage date YYYY-MM-DD")

    show = sub.add_parser("show", help="print the tail of a cached series")
    show.add_argument("series_id")
    show.add_argument("--vintage", help="ALFRED vintage date YYYY-MM-DD")
    show.add_argument("-n", "--rows", type=int, default=8, help="rows to print")

    vintages = sub.add_parser(
        "vintages", help="list ALFRED vintage dates (needs API key)"
    )
    vintages.add_argument("series_id")

    sub.add_parser("status", help="show cache summary and data-source mode")
    return parser


def cmd_catalog(args: argparse.Namespace) -> int:
    settings = load_settings()
    specs = load_catalog(settings.catalog_path)
    if args.category:
        specs = [spec for spec in specs if spec.category == args.category.lower()]
    if args.used_for:
        needle = args.used_for.lower()
        specs = [spec for spec in specs if needle in spec.used_for]
    print(f"{'ID':<22} {'FREQ':<10} {'TRANSFORM':<10} {'LAG':>4}  NAME")
    for spec in specs:
        print(
            f"{spec.id:<22} {spec.frequency:<10} {spec.transform:<10} "
            f"{spec.publication_lag_days:>4}  {spec.name}"
        )
    print(f"\n{len(specs)} series")
    return 0


def cmd_fetch(args: argparse.Namespace) -> int:
    settings = load_settings()
    specs = load_catalog(settings.catalog_path)
    cache = SeriesCache(settings.cache_dir, ttl_hours=settings.cache_ttl_hours)
    mode = (
        "FRED API" if settings.has_api_key else "public CSV fallback (no FRED_API_KEY)"
    )
    print(f"Data source: {mode}")
    print(f"Cache: {settings.cache_dir}")
    with FredClient(
        api_key=settings.fred_api_key,
        timeout=settings.request_timeout,
        user_agent=settings.user_agent,
    ) as client:
        results = ingest_catalog(
            specs,
            client,
            cache,
            force=args.force,
            vintage_date=_parse_date(args.vintage),
            series_ids=args.series_ids or None,
        )
    print(f"{'ID':<22} {'SOURCE':<12} {'OBS':>6} {'MISS':>5}  LAST DATE  CACHE")
    for result in results:
        flag = "hit" if result.from_cache else "get"
        last = result.observation_end.isoformat() if result.observation_end else "-"
        print(
            f"{result.series_id:<22} {result.source:<12} {result.n_obs:>6} "
            f"{result.missing_values:>5}  {last:<10} {flag}"
        )
    print(f"\n{len(results)} series ready")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    settings = load_settings()
    specs = catalog_by_id(load_catalog(settings.catalog_path))
    series_id = args.series_id.upper()
    cache = SeriesCache(settings.cache_dir, ttl_hours=settings.cache_ttl_hours)
    vintage = _parse_date(args.vintage)
    frame = cache.read(series_id, vintage)
    if frame is None:
        spec = specs.get(series_id)
        if spec is None:
            raise NowcastError(
                f"{series_id} is not in the catalog; fetch it first or add it"
            )
        with FredClient(
            api_key=settings.fred_api_key,
            timeout=settings.request_timeout,
        ) as client:
            ingest_catalog(
                [spec],
                client,
                cache,
                vintage_date=vintage,
                series_ids=[series_id],
            )
        frame = cache.read(series_id, vintage)
    if frame is None or frame.empty:
        raise NowcastError(f"No observations available for {series_id}")
    spec = specs.get(series_id)
    title = spec.name if spec else series_id
    print(f"{series_id}: {title}")
    tail = frame.tail(args.rows).copy()
    tail["date"] = tail["date"].dt.date
    print(tail.to_string(index=False))
    return 0


def cmd_vintages(args: argparse.Namespace) -> int:
    settings = load_settings()
    with FredClient(
        api_key=settings.fred_api_key, timeout=settings.request_timeout
    ) as client:
        dates = client.fetch_vintage_dates(args.series_id)
    for item in dates:
        print(item.isoformat())
    print(f"\n{len(dates)} vintage dates")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    del args
    settings = load_settings()
    cache = SeriesCache(settings.cache_dir, ttl_hours=settings.cache_ttl_hours)
    mode = "official FRED API" if settings.has_api_key else "public CSV fallback"
    print(f"nowcast {__version__}")
    print(f"project root : {settings.project_root}")
    print(f"catalog      : {settings.catalog_path}")
    print(f"cache        : {settings.cache_dir}")
    print(f"data source  : {mode}")
    print(f"cache TTL    : {settings.cache_ttl_hours:g} hours")
    summary = cache.summary()
    if summary.empty:
        print("\nCache is empty. Run `nowcast fetch`.")
        return 0
    print()
    print(summary.to_string(index=False))
    return 0


COMMANDS = {
    "catalog": cmd_catalog,
    "fetch": cmd_fetch,
    "show": cmd_show,
    "vintages": cmd_vintages,
    "status": cmd_status,
}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _configure_logging(args.verbose)
    try:
        return COMMANDS[args.command](args)
    except NowcastError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
