# Roadmap

Target: a fully runnable v1.0.0 by **11 January 2027**. Each day lands as its own pull request.

## Day 1 — Foundation

- [x] Python package layout (`src/nowcast/`)
- [x] `pyproject.toml`, ruff, black, pytest
- [x] GitHub Actions CI (lint + tests)
- [x] FRED ingestion with `FRED_API_KEY` and public CSV fallback
- [x] ALFRED vintage download (API when keyed, CSV otherwise)
- [x] Series catalog with frequency, transform, publication lag
- [x] Local parquet + SQLite cache
- [x] Tests with mocked HTTP
- [x] README skeleton, `.env.example`, Day 1 devlog

## Day 2 — Data pipeline

- [x] Transformations: log-diffs, annualized growth, standardization
- [x] Mixed-frequency alignment (monthly/weekly → quarterly)
- [x] Ragged-edge handling
- [x] Real-time vintage panel construction
- [x] Look-ahead tests: earlier vintages exclude later observations and revisions
- [x] Day 2 devlog

## Days 3–4 — Core GDP model

- [x] Bridge-equation baseline
- [x] Dynamic factor model (`statsmodels` DynamicFactorMQ), first version
- [ ] Kalman filter for missing / ragged observations
- [ ] DFM uncertainty estimates
- [x] Day 3 CLI (`nowcast gdp`) and devlog

## Day 5 — ML benchmarks

- [ ] Elastic net
- [ ] Gradient boosting
- [ ] Model comparison table

## Day 6 — Inflation nowcast

- [ ] CPI nowcast
- [ ] PCE nowcast
- [ ] Component-level inputs (shelter, gasoline, PPI)

## Day 7 — Backtesting

- [ ] Pseudo-real-time harness
- [ ] RMSE vs naive AR benchmark
- [ ] Comparison against GDPNow / NY Fed history where obtainable

## Day 8 — API

- [ ] FastAPI: nowcasts, history, accuracy, news

## Days 9–10 — Dashboard

- [ ] Next.js + Tailwind
- [ ] Nowcast path over the quarter
- [ ] Contributions chart
- [ ] Accuracy table
- [ ] Comparison vs Fed nowcasts

## Day 11 — News decomposition

- [ ] Attribute nowcast revisions to individual releases

## Day 12 — Packaging

- [ ] Docker / docker-compose one-command run
- [ ] Scheduled GitHub Action to refresh data
- [ ] Broader tests

## Day 13 — Polish

- [ ] Full README with screenshots
- [ ] Methodology document
- [ ] Deployment instructions
- [ ] v1.0.0 release
