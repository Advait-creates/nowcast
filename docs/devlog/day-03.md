# Day 3 — Bridge equations and a first dynamic factor model

## What we built

Day 3 produces the first real GDP nowcasts. Two models run from the Day 2 real-time panel:

1. **Bridge equation.** An OLS regression of quarterly GDP growth on quarterly averages of a small set of indicators: payrolls, unemployment, industrial production, retail sales, housing starts, jobless claims, and the Chicago Fed activity index.
2. **Dynamic factor model, version 1.** `statsmodels` `DynamicFactorMQ` with one factor, estimated by EM, using monthly indicators plus quarterly GDP.

```bash
nowcast gdp
nowcast gdp --as-of 2020-04-03 --model both
```

The command builds the panels if needed, so it still runs without a FRED API key.

On 1 January 2027 the live run nowcast 2026Q4, because the last official GDP print was 2026Q3 at 4.30% SAAR. The bridge equation and the factor model will not agree exactly; that disagreement is useful, and Day 5 will score them.

## Why two models

A nowcast needs a baseline a recruiter can audit with a pencil. The bridge equation is that baseline: each coefficient is the historical association between an indicator and GDP growth.

The dynamic factor model is the workhorse of professional nowcasting, including the New York Fed staff nowcast tradition. Many noisy indicators share a common business-cycle factor. The model estimates that factor and maps it into GDP, even when some monthly prints for the current quarter are still missing. Day 3 gets the model fitting and producing a number. Day 4 will finish the ragged-edge Kalman details and add uncertainty bands.

## Key concepts

### Bridge equation

GDP is quarterly. Payrolls are monthly. A bridge equation first turns the monthly indicators into quarterly values — Day 2 already does that by averaging the months in the quarter — then estimates

`GDP growth = a + b1 * payrolls + b2 * industrial production + ... + error`

For the current quarter, some months may already be in. The equation uses whatever quarterly aggregate exists and ignores indicators that are still entirely missing. Training uses only quarters whose GDP print has already been released. The unpublished quarter is never on the left-hand side.

The Day 3 bridge uses a short indicator list on purpose. Throwing twenty series into OLS with only a few dozen quarters inflates in-sample R² and makes the nowcast fragile.

### Dynamic factor model

A factor model says the co-movement in payrolls, production, sales, and claims is driven by a small number of unobserved factors:

`indicator_t = loading * factor_t + idiosyncratic noise`

The factor itself follows an autoregression, so today's factor depends on last month's factor. That dynamic piece is why it is a *dynamic* factor model.

`DynamicFactorMQ` is the mixed-frequency version. Monthly indicators enter at monthly frequency. Quarterly GDP growth enters through the Mariano-Murasawa approximation: observed quarterly growth is treated as a weighted average of unobserved monthly growth. The Kalman filter / smoother then fills in the missing GDP quarter from the monthly data.

Day 3 uses one global factor and reads the smoothed GDP path. Identification of the factor's sign is not required for the GDP nowcast.

### Look-ahead control

The models inherit Day 2's as-of panel. Extra guards:

- GDP prints dated after the as-of date are discarded.
- Training for the bridge stops before the nowcast quarter.
- The DFM hides the nowcast quarter and any later GDP values before fitting.
- Tests add a fake future GDP print and check that the nowcast does not move.

### What Day 3 does not do yet

- No confidence interval around the nowcast.
- No news decomposition when a new payroll number arrives.
- No pseudo-real-time RMSE against GDPNow.
- The DFM still uses smoothed estimates; Day 4 will make the missing-data and uncertainty story complete.

## Interview questions

### 1. What is a bridge equation, and why is it a useful baseline?

It "bridges" monthly indicators to quarterly GDP with a linear regression. It is transparent: you can see which indicators have weight, and it is cheap to re-estimate when a new month arrives. If a fancy factor model cannot beat a well-specified bridge, the extra complexity is not earning its keep.

### 2. Why not put every available series into the bridge equation?

OLS with many regressors and a short quarterly sample overfits. Coefficients become unstable, and the nowcast can swing wildly when one series is revised. A short list of timely, economically central indicators is a stronger baseline.

### 3. What does the Kalman filter do in a dynamic factor model?

The factor is unobserved. The Kalman filter walks forward through time, predicting the factor from its autoregression and then updating that prediction when a new indicator arrives. Missing observations are skipped rather than imputed by hand. The smoother later revises earlier factor estimates using the whole sample. Day 4 will lean on that machinery for ragged edges and uncertainty.

### 4. Why does the DFM keep monthly data instead of averaging everything to quarters first?

Averaging throws away the within-quarter path. January payrolls and March payrolls are different news. A mixed-frequency DFM can update the GDP nowcast in February, when only one month of the quarter exists. That is the point of nowcasting.

### 5. How do you stop the GDP model from seeing the answer?

The target quarter's GDP is missing by construction. Training uses only earlier released prints. The as-of date also blocks later indicator revisions when a vintage is available. If a test injects a future GDP value, the nowcast quarter and the estimate should stay the same.

## What Day 4 will add

Finish the DFM: fuller handling of missing and ragged observations, and uncertainty estimates around the GDP nowcast.
