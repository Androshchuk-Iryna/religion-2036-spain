"""
Religion in Spain in 2036: believing, belonging and practice
by birth cohort and survey wave, with a cohort-replacement forecast.

Data: WVS Trend File 1981-2022 (v4.1), World Values Survey Association,
doi:10.14281/18241.27 (the WVS half of the Integrated Values Surveys; the
EVS Trend File ZA7503 has the same variable names and also works here).
The microdata may not be redistributed, so they are NOT in this repository.
Download the Stata file and put the .dta (or the .zip) into ./data/.

All functions are used step by step in religion_2036_spain.ipynb.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pyreadstat
import statsmodels.api as sm

# ----------------------------------------------------------------- settings
COUNTRY_CODE = 724          # Spain, ISO 3166-1 numeric (variable S003)
COUNTRY_NAME = "Spain"
TARGET_YEAR = 2036
MIN_AGE = 18
N_BOOT = 300
ENCODING = "latin1"         # the WVS trend .dta has non-UTF-8 labels
SOURCE = "WVS Trend File 1981-2022 (v4.1)"
SEED = 2036

VARS = {
    "country": "S003",   # country
    "year": "S020",      # year of survey
    "wave": "S002VS",    # chronology of EVS-WVS waves (S002EVS in the EVS file)
    "birth": "X002",     # year of birth
    "weight": "S017",    # original weight
    "believe": "F050",   # believe in: God
    "belong": "F024",    # belong to a religious denomination
    "denom": "F025",     # religious denomination, major groups (harmonised)
    "denom_detail": "F025_WVS",  # religious denomination, detailed WVS codes
    "attend": "F028",    # how often attend religious services
}

DIMENSIONS = {
    "believe": "Believing: believes in God",
    "belong": "Belonging: belongs to a religious denomination",
    "practice": "Practice: attends services at least monthly",
}

# Birth-year spline: piecewise linear, knots in decades around 1950.
# Piecewise LINEAR on purpose: beyond the youngest observed cohort the
# cohort trend continues along the last segment instead of exploding.
KNOTS = (1930, 1950, 1970)


# --------------------------------------------------------------- 1. loading
def find_data_file(data_dir: str | Path = "data") -> Path:
    """Return the trend-file .dta in data_dir, unzipping it first if needed."""
    data_dir = Path(data_dir)
    dtas = sorted(data_dir.glob("**/*.dta"))
    if not dtas:
        for z in sorted(data_dir.glob("*.zip")):
            with zipfile.ZipFile(z) as zf:
                members = [m for m in zf.namelist() if m.lower().endswith(".dta")]
                zf.extractall(data_dir, members=members)
        dtas = sorted(data_dir.glob("**/*.dta"))
    if not dtas:
        raise FileNotFoundError(
            "No .dta file in ./data. Download the WVS Trend File 1981-2022 (Stata) "
            "from https://www.worldvaluessurvey.org/WVSEVStrend.jsp and put it there."
        )
    return dtas[0]


def load_country(path: str | Path, country: int = COUNTRY_CODE):
    """Read only the needed columns, only for one country (chunked, low memory).

    Returns (df, value_labels) where value_labels maps variable -> {code: label}.
    """
    path = str(path)
    _, meta = pyreadstat.read_dta(path, metadataonly=True, encoding=ENCODING)
    available = set(meta.column_names)
    cols = [v for v in VARS.values() if v in available]
    missing = [v for v in VARS.values() if v not in available]
    if missing:
        print("Not in this file (will use fallbacks where possible):", missing)

    parts, step = [], 50_000
    for offset in range(0, meta.number_rows, step):
        chunk, _ = pyreadstat.read_dta(path, usecols=cols, encoding=ENCODING,
                                       row_offset=offset, row_limit=step)
        parts.append(chunk[chunk[VARS["country"]] == country])
    df = pd.concat(parts, ignore_index=True)

    labels = {}
    for col in cols:
        lab_name = meta.variable_to_label.get(col)
        if lab_name:
            labels[col] = meta.value_labels.get(lab_name, {})
    return df, labels


def show_labels(labels: dict, cols=("F050", "F024", "F025", "F028")) -> None:
    """Print value labels so the recoding below can be checked by eye."""
    for c in cols:
        if c in labels:
            print(f"\n{c}:")
            for k, v in sorted(labels[c].items()):
                print(f"  {k:>4}  {v}")


# ------------------------------------------------------------- 2. recoding
def _codes_matching(labels: dict, pattern: str, exclude: str | None = None) -> set:
    rx = re.compile(pattern, re.I)
    ex = re.compile(exclude, re.I) if exclude else None
    return {
        k for k, v in labels.items()
        if k >= 0 and rx.search(str(v)) and not (ex and ex.search(str(v)))
    }


def _binary(series: pd.Series, yes_codes: set) -> pd.Series:
    """1 if code in yes_codes, 0 if another valid (>=0) code, NaN if missing (<0)."""
    s = series.where(series >= 0)
    out = s.isin(yes_codes).astype(float)
    return out.where(s.notna())


def recode(raw: pd.DataFrame, labels: dict) -> pd.DataFrame:
    """Build the analysis file: year, birth, age, cohort, weight, 3 outcomes.

    Negative codes (don't know, no answer, not asked, ...) are treated as missing.
    """
    v = VARS
    df = pd.DataFrame({
        "year": raw[v["year"]].astype(float),
        "birth": raw[v["birth"]].where(raw[v["birth"]] > 1850).astype(float),
    })
    df["weight"] = raw[v["weight"]].where(raw[v["weight"]] > 0) if v["weight"] in raw else 1.0
    df["weight"] = df["weight"].fillna(1.0)
    df["age"] = df["year"] - df["birth"]
    if v["wave"] in raw:
        df["wave"] = raw[v["wave"]]

    # Believing: "Yes" on believe in God
    yes = _codes_matching(labels.get(v["believe"], {1: "yes", 0: "no"}), r"^\s*yes")
    df["believe"] = _binary(raw[v["believe"]], yes or {1})

    # Belonging: any denomination. Non-belonging = F025 "Do not belong to a
    # denomination" OR, in the detailed WVS variable F025_WVS, a secular code
    # (non-religious / agnostic / atheist). The second condition matters for
    # Spain 2000: there the harmonised F025 codes all 188 "Non-religious"
    # respondents as Roman Catholic (a harmonisation artefact; the national
    # file in the IHSN catalogue lists "None" = 188). In every other Spanish
    # wave both variables agree exactly.
    # F024 (yes/no) is not used: in the WVS file it was asked only in 1990.
    s = raw[v["denom"]].where(raw[v["denom"]] >= 0)
    none = _codes_matching(labels.get(v["denom"], {}), r"do not belong|^\s*none|no denomination") or {0}
    non_belong = s.isin(none)
    if v["denom_detail"] in raw:
        secular = _codes_matching(labels.get(v["denom_detail"], {}),
                                  r"non.?religious|agnostic|atheist|secular") or {100000020}
        fixed = raw[v["denom_detail"]].isin(secular) & ~non_belong & s.notna()
        if fixed.any():
            print("Recoded to 'does not belong' via F025_WVS (secular code but a "
                  "denomination in F025):",
                  {int(k): int(n) for k, n in fixed.groupby(raw[v["year"]]).sum().items() if n})
        non_belong = non_belong | fixed
    df["belong"] = (~non_belong).astype(float).where(s.notna())
    if v["belong"] in raw:
        f24 = raw[v["belong"]].where(raw[v["belong"]] >= 0)
        both = f24.notna() & df["belong"].notna()
        if both.any():
            agree = float((f24[both] == df.loc[both, "belong"]).mean())
            print(f"Check: F024 and F025-based belonging agree for {agree:.1%} "
                  f"of the {int(both.sum())} respondents asked both")

    # Practice: attends at least once a month
    monthly = _codes_matching(
        labels.get(v["attend"], {}),
        r"more than once a week|once a week|once a month",
        exclude=r"less",
    )
    df["practice"] = _binary(raw[v["attend"]], monthly or {1, 2, 3})

    df = df[(df["age"] >= MIN_AGE) & df["birth"].notna() & df["year"].notna()]
    df["cohort"] = (df["birth"] // 10 * 10).astype(int)
    return df.reset_index(drop=True)


# ------------------------------------------------------- 3. descriptives
def wmean(x: pd.Series, w: pd.Series) -> float:
    m = x.notna()
    return float(np.average(x[m], weights=w[m])) if m.any() else np.nan


def shares_by_wave(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for yr, g in df.groupby("year"):
        row = {"year": int(yr), "n": len(g)}
        for d in DIMENSIONS:
            row[d] = wmean(g[d], g["weight"])
        rows.append(row)
    return pd.DataFrame(rows)


def shares_by_cohort_wave(df: pd.DataFrame, min_n: int = 30) -> pd.DataFrame:
    """Long table: one row per (cohort, wave) with weighted shares and n.

    Cells with fewer than min_n respondents are kept but flagged small=True.
    """
    rows = []
    for (c, yr), g in df.groupby(["cohort", "year"]):
        row = {"cohort": int(c), "year": int(yr), "n": len(g), "small": len(g) < min_n}
        for d in DIMENSIONS:
            row[d] = wmean(g[d], g["weight"])
        rows.append(row)
    return pd.DataFrame(rows)


def wide_table(long: pd.DataFrame, dim: str) -> pd.DataFrame:
    """Cohort x wave table (percent) for one dimension, small cells blanked."""
    t = long[~long["small"]].pivot(index="cohort", columns="year", values=dim) * 100
    t.index = [f"{c}s" for c in t.index]
    t.index.name = "birth cohort"
    return t.round(1)


# ------------------------------------------------------------- 4. models
def design(birth, year) -> np.ndarray:
    """Columns: const, cohort spline (4), period (1)."""
    b = (np.asarray(birth, float) - 1950) / 10
    cols = [np.ones_like(b), b]
    for k in KNOTS:
        cols.append(np.maximum(b - (k - 1950) / 10, 0))
    cols.append((np.asarray(year, float) - 2000) / 10)
    return np.column_stack(cols)


def fit(df: pd.DataFrame, dim: str, period: bool):
    d = df[df[dim].notna()]
    X = design(d["birth"], d["year"])
    if not period:
        X = X[:, :-1]
    res = sm.GLM(d[dim].values, X, family=sm.families.Binomial(),
                 var_weights=d["weight"].values).fit()
    return res


def predict_share(res, birth, year, weight, period: bool) -> float:
    X = design(birth, year)
    if not period:
        X = X[:, :-1]
    p = res.predict(X)
    return float(np.average(p, weights=weight))


VARIANTS = {
    "A_cohorts_frozen": "New cohorts as religious as the youngest observed one; no further change within cohorts",
    "B_replacement": "Cohort trend continues for new cohorts; no further change within cohorts",
    "C_replacement_plus_drift": "Cohort trend continues AND within-cohort change of past waves continues",
}


def variant_share(df_fit, dim, target, target_year, max_obs_birth, variant):
    """Predicted population share for a target population under one variant.

    target: DataFrame with columns birth, weight (the population to predict for).
    In A and B the period term is held at the latest year in which `dim` was
    observed (the cohort-only models ignore it anyway); in C it moves to target_year.
    """
    birth = target["birth"].values
    last_obs_year = df_fit.loc[df_fit[dim].notna(), "year"].max()
    if variant == "A_cohorts_frozen":
        birth = np.minimum(birth, max_obs_birth)
    period = variant == "C_replacement_plus_drift"
    res = fit(df_fit, dim, period=period)
    year = np.full(len(birth), target_year if period else last_obs_year)
    return predict_share(res, birth, year, target["weight"].values, period)


def target_population(df: pd.DataFrame, target_year: int) -> pd.DataFrame:
    """Adult population of target_year.

    Simplification: the age structure of the latest wave is kept and shifted
    forward, i.e. a 40-year-old in the last survey stands for a 40-year-old in
    target_year (born target_year - 40). Spain is ageing, so this slightly
    over-weights the young; discussed in the scenario.
    """
    last = df[df["year"] == df["year"].max()]
    return pd.DataFrame({"birth": target_year - last["age"].values,
                         "weight": last["weight"].values})


def forecast(df: pd.DataFrame, target_year: int = TARGET_YEAR,
             n_boot: int = N_BOOT, seed: int = SEED) -> pd.DataFrame:
    """Point estimate + bootstrap 90% interval for every dimension x variant."""
    rng = np.random.default_rng(seed)
    max_birth = df["birth"].max()
    pop = target_population(df, target_year)

    # bootstrap samples: resample respondents within each wave
    groups = [g.index.values for _, g in df.groupby("year")]
    samples = []
    for _ in range(n_boot):
        idx = np.concatenate([rng.choice(g, size=len(g), replace=True) for g in groups])
        samples.append(df.loc[idx])

    rows = []
    for dim in DIMENSIONS:
        for var in VARIANTS:
            point = variant_share(df, dim, pop, target_year, max_birth, var)
            boots = [variant_share(bs, dim, pop, target_year,
                                   bs["birth"].max(), var) for bs in samples]
            lo, hi = np.percentile(boots, [5, 95])
            rows.append({"dimension": dim, "variant": var,
                         "point": point, "lo90": lo, "hi90": hi})
    return pd.DataFrame(rows)


def forecast_range(fc: pd.DataFrame) -> pd.DataFrame:
    """One line per dimension: the reported 2036 range.

    low  = lowest 5th percentile across variants
    high = highest 95th percentile across variants
    central = variant B (pure cohort replacement) point estimate
    """
    out = []
    for dim, g in fc.groupby("dimension", sort=False):
        out.append({
            "dimension": dim,
            "low": g["lo90"].min(),
            "central_B": g.loc[g["variant"] == "B_replacement", "point"].iloc[0],
            "high": g["hi90"].max(),
            "A_point": g.loc[g["variant"] == "A_cohorts_frozen", "point"].iloc[0],
            "C_point": g.loc[g["variant"] == "C_replacement_plus_drift", "point"].iloc[0],
        })
    return pd.DataFrame(out)


# ---------------------------------------------------- 5. self-check
def naive_trend(train_shares: pd.DataFrame, dim: str, year: float) -> float:
    """Benchmark: straight line through the aggregate shares of training waves."""
    t = train_shares[train_shares[dim].notna()]
    b = np.polyfit(t["year"], t[dim], 1)
    return float(np.clip(np.polyval(b, year), 0, 1))


def backcast(df: pd.DataFrame) -> pd.DataFrame:
    """Hide one wave, fit on the rest, predict the hidden wave.

    Two checks: (1) hide the LAST wave = a real out-of-sample forecast;
    (2) hide the FIRST wave = a true back-cast into the past.
    The hidden wave's real respondents (their birth years and weights)
    are the target population, so only the model is being tested.
    """
    years = sorted(df["year"].unique())
    rows = []
    for label, hold in (("forecast_last_wave", years[-1]), ("backcast_first_wave", years[0])):
        train = df[df["year"] != hold]
        test = df[df["year"] == hold]
        train_sh = shares_by_wave(train)
        ref_year = train["year"].max() if hold > train["year"].max() else train["year"].min()
        for dim in DIMENSIONS:
            t = test[test[dim].notna()]
            obs = wmean(t[dim], t["weight"])
            row = {"check": label, "held_out_wave": int(hold), "dimension": dim, "observed": obs}
            for var in VARIANTS:
                if var == "A_cohorts_frozen":
                    # freeze at the boundary cohort seen in training
                    births = t["birth"].clip(train["birth"].min(), train["birth"].max())
                    pred = predict_share(fit(train, dim, False), births,
                                         np.full(len(t), ref_year), t["weight"], False)
                elif var == "B_replacement":
                    pred = predict_share(fit(train, dim, False), t["birth"],
                                         np.full(len(t), ref_year), t["weight"], False)
                else:
                    pred = predict_share(fit(train, dim, True), t["birth"],
                                         np.full(len(t), hold), t["weight"], True)
                row[var] = pred
            row["naive_trend"] = naive_trend(train_sh, dim, hold)
            rows.append(row)
    out = pd.DataFrame(rows)
    for c in list(VARIANTS) + ["naive_trend"]:
        out[f"err_{c}_pp"] = (out[c] - out["observed"]) * 100
    return out


# ------------------------------------------------------------- 6. figures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

INK = "#1f1f1f"
INK2 = "#6b6b6b"
GRID = "#e6e6e6"
WAVE_RAMP = ["#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0f4a96", "#0e3d7e"]
VARIANT_COLORS = {"A_cohorts_frozen": "#00b894",      # aqua
                  "B_replacement": "#257de0",         # blue
                  "C_replacement_plus_drift": "#f47230"}  # orange
SHORT = {"believe": "Believing", "belong": "Belonging", "practice": "Practice"}


def _style(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_ylim(0, 100)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")


def plot_cohort_by_wave(long: pd.DataFrame, path: str | Path) -> None:
    """x = birth cohort, one line per survey wave (the 'each next cohort is
    slightly less religious' picture from the lecture)."""
    d = long[~long["small"]]
    years = sorted(d["year"].unique())
    ramp = ["#84b9f3", "#519ced", "#2370cd", "#1757ac", "#0e3d7e"]
    colors = [ramp[int(round(i))] for i in np.linspace(0, len(ramp) - 1, len(years))]
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2), sharey=True)
    for ax, dim in zip(axes, DIMENSIONS):
        for yr, col in zip(years, colors):
            g = d[d["year"] == yr].sort_values("cohort")
            ax.plot(g["cohort"], g[dim] * 100, color=col, lw=2, marker="o", ms=4,
                    mec="white", mew=1, label=str(yr))
        ax.set_title(SHORT[dim], loc="left", fontsize=12, color=INK, fontweight="bold")
        ax.set_xlabel("Birth cohort (decade)", color=INK2, fontsize=9)
        _style(ax)
    axes[0].set_ylabel("Share of adults", color=INK2, fontsize=9)
    handles, labs = axes[0].get_legend_handles_labels()
    fig.legend(handles, labs, title="Survey wave", frameon=False, fontsize=9,
               title_fontsize=9, loc="lower center", ncol=len(years),
               bbox_to_anchor=(0.5, -0.1))
    fig.suptitle(f"{COUNTRY_NAME}: religion by birth cohort, each line = one survey wave",
                 x=0.01, ha="left", fontsize=13, color=INK)
    fig.text(0.01, -0.16, f"Source: {SOURCE}. Weighted. "
             "Cohort-wave cells with n < 30 are not shown.", fontsize=8, color=INK2)
    fig.tight_layout()
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def plot_trend_and_forecast(by_wave: pd.DataFrame, fc: pd.DataFrame,
                            path: str | Path, target_year: int = TARGET_YEAR) -> None:
    """Observed aggregate share per wave + 2036 variants with 90% intervals."""
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2), sharey=True)
    offsets = {"A_cohorts_frozen": -1.6, "B_replacement": 0, "C_replacement_plus_drift": 1.6}
    for ax, dim in zip(axes, DIMENSIONS):
        obs = by_wave[by_wave[dim].notna()]
        ax.plot(obs["year"], obs[dim] * 100, color=INK, lw=2, marker="o",
                ms=6, mec="white", mew=1.2, label="Observed")
        last = obs.iloc[-1]
        ax.annotate(f"{last[dim]*100:.0f}%", (last["year"], last[dim] * 100),
                    xytext=(7, -3), textcoords="offset points", fontsize=9, color=INK,
                    ha="left", va="center")
        g = fc[fc["dimension"] == dim]
        for _, r in g.iterrows():
            x = target_year + offsets[r["variant"]]
            col = VARIANT_COLORS[r["variant"]]
            ax.plot([x, x], [r["lo90"] * 100, r["hi90"] * 100], color=col, lw=2,
                    solid_capstyle="round")
            ax.plot(x, r["point"] * 100, "o", color=col, ms=6, mec="white", mew=1.2,
                    label=r["variant"].split("_", 1)[0] + ": " +
                    {"A": "cohorts frozen", "B": "cohort replacement",
                     "C": "replacement + within-cohort drift"}[r["variant"][0]])
        ax.axvspan(by_wave["year"].max() + 1, target_year + 4, color="#f5f5f5", zorder=0)
        ax.text(target_year, 97, "2036", ha="center", fontsize=9, color=INK2)
        ax.set_title(SHORT[dim], loc="left", fontsize=12, color=INK, fontweight="bold")
        ax.set_xlim(by_wave["year"].min() - 3, target_year + 4)
        _style(ax)
    axes[0].set_ylabel("Share of adults", color=INK2, fontsize=9)
    axes[0].legend(frameon=False, fontsize=8, loc="lower left")
    fig.suptitle(f"{COUNTRY_NAME}: observed waves and the 2036 forecast (dots = point "
                 "estimate, bars = 90% bootstrap interval)", x=0.01, ha="left",
                 fontsize=13, color=INK)
    fig.text(0.01, -0.02, f"Source: {SOURCE}; own projection. Believing was not asked "
             "in 2007, so that point is skipped. For practice the 90% intervals are "
             "narrow and partly hidden behind the dots (see forecast table).",
             fontsize=8, color=INK2)
    fig.tight_layout()
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def plot_backcast(bc: pd.DataFrame, path: str | Path) -> None:
    """Observed vs predicted share for the held-out waves."""
    methods = list(VARIANTS) + ["naive_trend"]
    cols = [VARIANT_COLORS[m] for m in VARIANTS] + ["#9c9c9c"]
    names = ["A: cohorts frozen", "B: cohort replacement",
             "C: replacement + drift", "Naive straight-line trend"]
    checks = list(bc["check"].unique())
    fig, axes = plt.subplots(1, len(checks), figsize=(12, 4.2), sharey=True)
    for ax, chk in zip(np.atleast_1d(axes), checks):
        g = bc[bc["check"] == chk].reset_index(drop=True)
        x = np.arange(len(g))
        ax.bar(x, g["observed"] * 100, width=0.6, color="#e9e9e9", edgecolor="none",
               label="Observed")
        for i, (m, c, n) in enumerate(zip(methods, cols, names)):
            ax.plot(x - 0.21 + i * 0.14, g[m] * 100, "o", color=c, ms=8,
                    mec="white", mew=1.5, label=n)
        for xi, ob in zip(x, g["observed"]):
            ax.text(xi, ob * 100 - 7, f"observed\n{ob*100:.0f}%", ha="center", va="top",
                    fontsize=8, color=INK)
        ax.set_xticks(x, [SHORT[d] for d in g["dimension"]])
        ax.set_title(("Hold out last wave " if "last" in chk else "Back-cast first wave ")
                     + f"({g['held_out_wave'].iloc[0]})", loc="left", fontsize=12,
                     color=INK, fontweight="bold")
        _style(ax)
    np.atleast_1d(axes)[0].set_ylabel("Share of adults", color=INK2, fontsize=9)
    handles, labels_ = np.atleast_1d(axes)[0].get_legend_handles_labels()
    fig.legend(handles, labels_, frameon=False, fontsize=9, loc="lower center",
               ncol=5, bbox_to_anchor=(0.5, -0.08))
    fig.suptitle("Self-check: model fitted without one wave, then asked to predict it",
                 x=0.01, ha="left", fontsize=13, color=INK)
    fig.tight_layout()
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)
