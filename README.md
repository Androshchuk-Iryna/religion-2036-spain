# Religion in Spain in 2036: believing, belonging, practice

Sociology HW 5 (KSE): what will religion in a European country look like in 2036? Who will **believe**, **belong** and **practice**?
Country: **Spain**. Data: **World Values Survey Trend File 1981–2022, v4.1** (Spain: 5 waves, 1990, 1995, 2000, 2007, 2011; N = 6,319).

## What is where

| File | What |
|---|---|
| [`religion_2036_spain.ipynb`](religion_2036_spain.ipynb) | The full analysis, executed, with tables and figures inline |
| [`religion2036.py`](religion2036.py) | Functions used by the notebook (loading, recoding, models, forecast, back-cast, figures) |
| [`outputs/tables/`](outputs/tables) | All result tables as CSV (by wave, cohort × wave, forecast, back-cast) |
| [`outputs/figures/`](outputs/figures) | The three figures |
| [`SCENARIO_2036.md`](SCENARIO_2036.md) | One-page scenario for a general reader |
| [`MY_FORECAST.md`](MY_FORECAST.md) | My own forecast in my own words |
| [`AI_log.md`](AI_log.md) | AI-use log |

## Measures

| Dimension | WVS variable | = 1 if |
|---|---|---|
| Believing | F050 Believe in God | Yes |
| Belonging | F025 Religious denomination (+ F025_WVS detailed codes) | any denomination |
| Practice | F028 Attendance at religious services | at least once a month |

Weighted (S017); don't know / no answer treated as missing. Data gap: belief in God was not asked in 2007.
Data fix: in 2000 the harmonised F025 codes 188 "Non-religious" respondents as Roman Catholic. The detailed variable F025_WVS and the original national file ([IHSN catalog/9155](https://catalog.ihsn.org/catalog/9155), "None" = 188) show they do not belong, so they are recoded as not belonging.

## Results

**By cohort and wave** ([fig 1](outputs/figures/fig1_cohort_by_wave.png)): each birth cohort is less religious than the one before. Belonging is mostly cohort-driven but also declines somewhat within cohorts (e.g. born in the 1940s: 89% in 1990 → 83% in 2011). Practice clearly falls *within* cohorts after 2000 (born in the 1950s: 34% in 1995 → 17% in 2011). At the young edge, decade cohorts change composition between waves (the "1970s" cohort in 1990 is only people aged 18–20), so those points are partly life-course effects.

![Cohort by wave](outputs/figures/fig1_cohort_by_wave.png)

**Forecast for 2036** ([fig 2](outputs/figures/fig2_trend_and_forecast_2036.png)): the range spans three variants (A: new cohorts frozen at the youngest observed level; B: cohort replacement continues; C: replacement plus continued within-cohort change), each with a 90% bootstrap interval.

| | 2011 observed | 2036 range | central variant B (cohort replacement) |
|---|---|---|---|
| Believing | 75.9% | 46.0–68.6% | 58.3% |
| Belonging | 76.3% | 58.8–72.4% | 65.1% |
| Practice | 19.5% | 5.0–11.1% | 8.9% |

Variant B is the central value of the model, not a claim about what is most likely (see the self-check below).

![Forecast](outputs/figures/fig2_trend_and_forecast_2036.png)

**Self-check** ([fig 3](outputs/figures/fig3_backcast_check.png)): with 2011 hidden, the cohort model (B) predicts it within 1.1 (believing), 2.6 (belonging) and 4.7 (practice) percentage points. Back-casting 1990 from the later waves misses by 2.5 / 2.5 / 0.9 pp. Mean absolute error over both checks: B 2.4 pp, naive straight-line trend 6.2 pp. But all misses for 2011 are over-predictions: religion fell faster than the model expected. For practice, variant C (+3.5 pp) and even the naive trend (+2.7 pp) did better than B (+4.7 pp), so for practice C (6.2% in 2036) is the more credible central value. These tests span 4–5 years; the forecast spans 25. Later CIS data (about 55% Catholic in 2025, [Funcas 2025](https://www.funcas.es/wp-content/uploads/2025/05/Notas-de-Coyuntura-Social_mayo-20251.pdf)) point the same way, so the lower half of each range is more likely.

![Back-cast](outputs/figures/fig3_backcast_check.png)

## Method in brief

Weighted logistic regression of each outcome on birth year (piecewise-linear spline, knots 1930/1950/1970; linear beyond the youngest cohort), plus a linear survey-year term in variant C. The 2036 adult population keeps the 2011 age structure, shifted forward 25 years (48% of 2036 adults were born after the youngest surveyed respondent). Bootstrap: 300 resamples of respondents within waves. Limitations (age–period–cohort identification, constant age structure, migration, a 25-year horizon) are at the end of the notebook.

## Reproduce

```bash
pip install -r requirements.txt
# download WVS_Trend_1981_2022_v4.1 Stata from https://www.worldvaluessurvey.org/WVSEVStrend.jsp into ./data/
jupyter nbconvert --to notebook --execute --inplace religion_2036_spain.ipynb
```

The microdata are not included (WVS conditions of use). Only aggregated tables are published here.

**Data citation:** Haerpfer, C., Inglehart, R., Moreno, A., Welzel, C., Kizilova, K., Diez-Medrano, J., Lagos, M., Norris, P., Ponarin, E. & Puranen, B. et al. (eds.). 2022. World Values Survey Trend File (1981–2022) Cross-National Data-Set. Madrid, Spain & Vienna, Austria: JD Systems Institute & WVSA Secretariat. Data File Version 4.1.0. doi:10.14281/18241.27.
