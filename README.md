# nowcast

Live U.S. macroeconomic nowcasting: estimate current-quarter real GDP growth and current-month inflation **before** the official releases, then score those estimates against the actual prints and against the Atlanta Fed GDPNow and New York Fed Staff Nowcast.

This repository is being built as a flagship data-science project. Days 1–2 built ingestion and the real-time panel. Day 3 adds the first GDP nowcasts: a bridge-equation baseline and a dynamic factor model.

## Why this exists

Official GDP is quarterly and arrives about a month after the quarter ends. CPI and PCE arrive with a lag too. Markets, policymakers, and firms still need a read on the present. A **nowcast** fills that gap by combining timely monthly and weekly indicators — payrolls, unemployment, industrial production, retail sales, housing starts, jobless claims, regional Fed surveys, CPI/PCE components — into an estimate of the number that has not been published yet.

The end state of this project is a small platform that:

1. Pulls real U.S. data from FRED and ALFRED (including historical vintages).
2. Aligns mixed-frequency, ragged-edge series onto a quarterly GDP problem and a monthly inflation problem.
3. Estimates a dynamic factor model for GDP, plus bridge-equation and machine-learning benchmarks.
4. Nowcasts CPI and PCE inflation.
5. Backtests in pseudo-real time and compares RMSE against a naive AR benchmark and the Fed nowcasts.
6. Decomposes each data release into “news”: how much the nowcast moved, and why.
7. Serves the results through a FastAPI backend and a Next.js dashboard.

## Current status

**Day 3 — GDP models.** You can build the real-time panel and nowcast current-quarter real GDP growth.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

nowcast catalog
nowcast fetch                 # uses FRED_API_KEY if set, otherwise public CSV
nowcast fetch UNRATE PAYEMS
nowcast show UNRATE
nowcast status
nowcast transform UNRATE --as-of 2020-04-03
nowcast panel --as-of 2020-04-03 --freq quarterly --used-for gdp
nowcast ragged --as-of 2020-04-03 --used-for gdp
nowcast gdp
nowcast gdp --as-of 2020-04-03 --model both
```

Optional API key (recommended for ALFRED vintage *lists* and official JSON):

```bash
cp .env.example .env
# then put your key in FRED_API_KEY
# free key: https://fred.stlouisfed.org/docs/api/api_key.html
```

Without a key the client uses:

- current data: `https://fred.stlouisfed.org/graph/fredgraph.csv?id=SERIES_ID`
- a single historical vintage: `https://alfred.stlouisfed.org/graph/alfredgraph.csv?id=SERIES_ID&vintage_date=YYYY-MM-DD`

## Repository layout

```
configs/series.yaml     series metadata: frequency, transform, publication lag
src/nowcast/            Python package
  catalog.py            load and validate the YAML catalog
  ingest/fred.py        FRED API + CSV/ALFRED fallback
  ingest/cache.py       parquet files + SQLite fetch log
  ingest/pipeline.py    catalog → download → cache
  features/             transforms, alignment, vintages, panels
  estimate/             bridge equation and DynamicFactorMQ
  cli.py                `nowcast` command
tests/                  pytest suite with mocked HTTP
docs/devlog/            daily explainers and interview questions
```

Downloaded data is cached under `data/cache/` (gitignored):

- `series/<ID>.parquet` — latest vintage
- `vintages/<ID>/<YYYY-MM-DD>.parquet` — ALFRED snapshot
- `nowcast.sqlite` — fetch log and series metadata

## Development

```bash
pip install -e ".[dev]"
ruff check src tests
black --check src tests
pytest
```

GitHub Actions runs the same lint and test commands on Python 3.11 and 3.12.

## Roadmap

See [ROADMAP.md](ROADMAP.md) for the 13-day checklist. Daily notes live in [`docs/devlog/`](docs/devlog/).

| Day | Focus |
| --- | --- |
| 1 | Foundation, FRED ingestion, cache, CI |
| 2 | Transformations, mixed frequency, vintages |
| 3–4 | Dynamic factor model + bridge equations |
| 5 | Elastic net / gradient boosting benchmarks |
| 6 | Inflation nowcast |
| 7 | Pseudo-real-time backtest vs GDPNow / NY Fed |
| 8 | FastAPI backend |
| 9–10 | Next.js dashboard |
| 11 | News decomposition |
| 12 | Docker, scheduled refresh, broader tests |
| 13 | Docs, screenshots, v1.0.0 |

## Data sources and disclaimer

Series come from [FRED](https://fred.stlouisfed.org/) and [ALFRED](https://alfred.stlouisfed.org/), Federal Reserve Bank of St. Louis. This project is for research and education. It is not investment advice, and it is not affiliated with the Federal Reserve.

## License

MIT. See [LICENSE](LICENSE).
