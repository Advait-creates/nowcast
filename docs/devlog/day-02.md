# Day 2 — Data pipeline: transforms, mixed frequency, vintages

## What we built

Day 1 downloaded raw FRED series. Day 2 turns those raw levels into a modeling panel:

1. **Transforms** from the catalog: differences, log differences, and annualized GDP growth.
2. **Mixed-frequency alignment**: weekly claims and daily oil become monthly, then quarterly, so they can sit next to GDP.
3. **Ragged-edge handling**: as of any date, series that have not printed yet stay missing instead of being filled with future data.
4. **Real-time vintages**: a historical as-of date loads the ALFRED snapshot for that day, without needing an API key.

The new commands are:

```bash
nowcast transform UNRATE --as-of 2020-04-03
nowcast panel --as-of 2020-04-03 --freq quarterly --used-for gdp
nowcast ragged --as-of 2020-04-03 --used-for gdp
```

If the cache is empty, the panel builder downloads what it needs. Historical as-of dates use ALFRED CSV, so the project still runs without `FRED_API_KEY`.

## Why this matters

A nowcast is a statement about *today* using only the data that exist *today*. Three things break that if we are careless:

- Payrolls are a level; models want growth rates.
- GDP is quarterly; claims are weekly.
- On April 3, 2020, March unemployment existed, April unemployment did not, and Q1 GDP did not.

If a backtest uses today's revised payroll history, or fills the missing April print with a later download, the model looks smarter than it could have been in real time. That mistake is called **look-ahead leakage**.

## Key concepts

### Transforms

Most macro models do not use raw levels. A payroll *level* of 151 million is hard to compare with an unemployment *rate* of 4.4%. Day 2 applies the transform recorded in `configs/series.yaml`:

- `diff`: unemployment went from 3.5 to 4.4, a change of +0.9 percentage points.
- `log_diff`: 100 × Δ log, a monthly percent growth rate. Payrolls and CPI use this.
- `pca`: compounded annualized growth, the GDP convention. A 1% quarterly rise is about 4.1% at an annual rate.
- `level` / `log`: keep surveys and claims in a stable unit.

The first growth observation is missing because there is no previous period. Non-positive values cannot be logged and stay missing.

### Mixed frequency

FRED stamps monthly data on the first of the month and quarterly data on the first of the quarter. Alignment follows that calendar:

- Weekly claims → average within the month.
- Monthly indicators → average within the quarter.
- A quarter with only January and February still gets a value, flagged `complete=False`. That incomplete quarter *is* the nowcast problem.

Quarterly GDP can also be placed on a monthly panel, but only on the quarter-start month. Day 2 does not interpolate February GDP; that would invent a print.

### Ragged edge

The **ragged edge** is the uneven end of the dataset. Weekly claims may already include last week, while PCE still stops two months ago.

When we have an ALFRED vintage, that file *is* the information set. When we only have today's FRED download and someone asks for a past as-of date, the pipeline falls back to `publication_lag_days`: hide a print until period-end plus the typical lag. The lag is an approximation. The March 2020 jobs report came out on April 3, while a 7-day lag would have waited until April 7. That is why vintages beat rules of thumb.

### Standardization without peeking

Factor models and elastic nets work better when series are on a common scale. A z-score subtracts the mean and divides by the standard deviation. If those moments are computed on the *full* sample, 2024 data leak into a 2010 nowcast. Day 2 uses an **expanding window**: the z-score at date *t* uses only observations up to *t*. Changing a future value cannot change a past z-score. The tests check that.

### Vintages and revisions

A vintage is the dataset as published on one calendar day. The April 3, 2020 payroll vintage ends in March. The May 8 vintage adds April and revises March. Day 2 tests that:

- an earlier vintage never contains a later period,
- overlapping months can differ because of revisions,
- transforms computed on the early vintage do not use the later revision.

## Interview questions

### 1. Why transform GDP with annualized growth instead of a raw level?

Real GDP is a trending level. Quarterly nowcasts are judged against the official growth print, which BEA reports as a seasonally adjusted annual rate. The `pca` transform, `100 * ((x_t / x_{t-1})^4 - 1)`, puts the target in those units. Using the raw level would make a 0.5% miss look tiny next to a $20 trillion economy.

### 2. Why average monthly data into quarters instead of using only the last month?

GDP is a quarterly flow. Averaging January–March uses all the information in the quarter and matches how bridge equations are usually specified. Using only March would throw away two months of data and make the nowcast jump when the third month arrives. Incomplete quarters still get the average of the months that exist, which is exactly the ragged-edge case.

### 3. What is look-ahead leakage in a macro backtest?

Leakage is any use of information that was not available on the forecast date. Examples: today's revised payrolls, a CPI print released next week, or a full-sample mean used to standardize 2010 data. Leakage makes historical RMSE look better than a live system can achieve. Vintages, as-of masks, and expanding z-scores are the Day 2 defenses.

### 4. Why can publication lags disagree with ALFRED vintages?

The catalog lag is a typical delay, not the official calendar. Jobs reports move around holidays, shutdowns, and the weekday of month-end. ALFRED records what was actually published. When a vintage is available, the pipeline trusts it. Lags are the fallback when we only have the current FRED file and need a pseudo-real-time mask.

### 5. Why not interpolate quarterly GDP onto every month?

Interpolation would create February and March GDP numbers that BEA never published. Those fake months would look like extra information to a monthly model. Stamping the quarterly print on the quarter-start month keeps the missingness honest. Mixed-frequency models on Days 3–4 are supposed to handle that missingness, not hide it.

## What Day 3 will add

A bridge-equation baseline and the start of the dynamic factor model, both trained on the quarterly panels built here.
