# Day 1 — Foundation and FRED ingestion

## What we built

Day 1 does not estimate GDP yet. It builds the plumbing every later model will sit on:

1. A Python package (`src/nowcast/`) with a real install path, linting, tests, and CI.
2. A YAML catalog of the macro series the nowcaster will use.
3. A downloader that talks to FRED, the St. Louis Fed’s public data service.
4. A local cache so we do not re-download the same history on every run.
5. A small CLI: `nowcast catalog`, `nowcast fetch`, `nowcast show`, `nowcast status`.

If you can run `nowcast fetch UNRATE` and then `nowcast show UNRATE`, Day 1 works.

## Why this comes first

A nowcast is only as good as the information set it sees. Before any Kalman filter or regression, we need to answer boring but fatal questions:

- Which series are we using, and at what frequency?
- How do we download them the same way every time?
- What did the data look like *on the day we pretend we are forecasting*?
- How do we avoid hammering FRED and how do tests run without the network?

Getting those wrong produces a model that looks accurate only because it accidentally used revised data from the future.

## Key concepts

### FRED vs ALFRED

**FRED** (Federal Reserve Economic Data) publishes the *latest* version of each series. If the Bureau of Labor Statistics revises last month’s payrolls, FRED’s current PAYEMS history changes.

**ALFRED** (ArchivaL FRED) stores **vintages**: the numbers as they stood on a particular calendar date. A vintage is a snapshot of the information set.

That distinction matters because a nowcast made on 3 April 2020 could only use data released by 3 April 2020. If a backtest trains on today’s revised history, it cheats. Day 1 can already download a vintage (`nowcast fetch PAYEMS --vintage 2020-04-03`). Day 2 will turn vintages into a full real-time panel.

### Two download paths

The official FRED API needs a free key in `FRED_API_KEY`. With a key we get JSON observations, series metadata, and the list of vintage dates.

The project still has to run for someone who has not created a key. FRED’s website also exposes CSV downloads that need no key:

- current data: `fredgraph.csv?id=UNRATE`
- one vintage: ALFRED’s `alfredgraph.csv?id=UNRATE&vintage_date=2020-04-03`

The client uses the API when a key is present and falls back to CSV otherwise. If a key is set but rejected, it also falls back, so a typo does not brick the demo.

### Publication lag and the ragged edge

Not every series is updated on the same day. Weekly jobless claims arrive within days. Payrolls arrive in the first week of the next month. GDP arrives about 30 days after the quarter ends.

`publication_lag_days` in the catalog is a typical delay, not a legal calendar. Later stages use it to reason about the **ragged edge**: at any moment, some series have June values, some still stop in May, and GDP for the current quarter is missing entirely. Nowcasting is the art of using the series that *have* arrived to fill in the ones that have not.

### Transforms (recorded, not applied yet)

The catalog already says *how* each series should enter a model:

- `log_diff` for payrolls, industrial production, CPI — growth rates.
- `diff` for the unemployment rate — a change in percentage points.
- `pca` for real GDP — quarterly growth at an annualized rate, the number GDPNow reports.
- `level` for diffusion indexes such as the Philly Fed survey, which are already “change vs last month.”

Day 2 will actually compute those transforms. Recording them now keeps the modeling days from hard-coding one-off rules.

### Cache design

Each series is stored as a **parquet** file: a compact columnar format pandas reads quickly. A **SQLite** database records when we fetched it, from which source, how many observations arrived, and how many were missing.

Current vintages expire after a TTL (default 12 hours) because FRED’s “latest” print can change. Historical vintage files do not expire: the 3 April 2020 snapshot of unemployment does not get rewritten.

### Why tests mock HTTP

CI should not depend on FRED being up, and it should not download 30 full histories on every pull request. The tests feed the parser and client canned CSV/JSON through `respx`, which intercepts `httpx` calls. That lets us check missing-value handling, API-key routing, retries, and cache hits deterministically.

## How to run it

```bash
pip install -e ".[dev]"
nowcast catalog
nowcast fetch UNRATE ICSA
nowcast show UNRATE
pytest
```

## Interview questions

### 1. Why cache FRED data locally instead of downloading on every request?

FRED is a public service with rate limits, and a nowcast dashboard may refresh often. A local parquet cache makes reads cheap and keeps the app usable if FRED is briefly down. The SQLite log also gives us provenance: which source we used, when, and whether the last attempt failed. The TTL is the compromise between freshness and politeness.

### 2. What is a vintage, and why would a backtest be invalid without one?

A vintage is the dataset as published on a given date. Macro series are revised: payrolls, GDP, and retail sales all get updated after the first print. If a historical nowcast is scored using today’s revised values, the model sees information that did not exist at the time. That look-ahead bias makes RMSE look better than a live system could achieve. ALFRED exists so we can reconstruct the information set.

### 3. Why support a no-API-key CSV fallback?

A recruiter or classmate should be able to clone the repo and run it. The official API is better — structured JSON, vintages, metadata — but it requires signup. The public CSV endpoints are the same files behind FRED’s download button. The fallback is a reliability and onboarding feature; the API remains the preferred path when `FRED_API_KEY` is set.

### 4. Why store series metadata in YAML instead of hard-coding it in Python?

The catalog is data, not logic. Frequency, transform, and publication lag will be read by the Day 2 pipeline, the models, and later the dashboard. YAML keeps those facts in one reviewable file, and the loader validates ids, frequencies, and transforms so a typo fails fast. Adding a series should not require editing the downloader.

### 5. What does a missing value in a FRED file mean, and how do we treat it?

FRED marks missing observations with `.` or an empty cell. That can mean “not released yet,” “holiday,” or “this series did not exist.” On Day 1 we keep the timestamp and store the value as NaN rather than dropping the row or filling it. Dropping would hide the ragged edge; filling would invent data. Later, the Kalman filter in the dynamic factor model is specifically designed to handle those missing entries.

## What Day 2 will add

Transformations, mixed-frequency alignment, ragged-edge flags, and a real-time vintage panel built on the cache and ALFRED support landed today.
