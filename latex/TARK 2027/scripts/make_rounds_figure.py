"""Canteen choices over the rounds, DTU1 and DTU2 only (appendix figure of the TARK 2027 paper).

Robin Engelhardt (RE), 11 Dec 2026.

Where the code comes from
-------------------------
The figure is RE's Figure 4 of the earlier versions of the paper, redrawn for DTU1 and DTU2 alone.
RE wrote the original by hand:

    software/python/fig4_timeseries.ipynb    first committed 24 Nov 2020
    python/fig4.ipynb                        revised 29 Nov 2024 and 14 Mar 2025

The computation of the shares, the drawing of the points and the fitted lines below are the cells
of python/fig4.ipynb. Each block says which of three kinds it is:

    [RE original]   RE's code from the notebook, kept as it was except for the changes listed there
    [RE adapted]    RE's code with a correction or an adaptation, which is described
    [new 2026]      written in Dec 2026 by RE with the AI assistant Claude (Anthropic)

What is changed with respect to the notebook, and why:
  1. Sample. The notebook pooled Mechanical Turk (at most 10 rounds) with DTU1 and DTU2 (at most
     30). The paper now reports DTU only. In the pooled figure the line for 9:00 fell mostly
     because the Mechanical Turk players, who went to the canteen more often at 9:00, are
     absent after round 10.
  2. Position of the points. The notebook drew the points at x = 0..29 and the lines at
     x+1 = 1..30, so the points sat one round to the left of the lines. Both are now at the round.
  3. Empty cells. In the data every round has choices at every arrival time, so the fit of the
     line is the notebook's without change. In a resample of the pairs, however, a round can be
     left without a choice at some arrival time; the share is then undefined and np.polyfit
     would fail, so such rounds are left out of the fit for that resample.
  4. Size of the points. The notebook used the number of choices as the area. DTU has far fewer
     choices per round than the pooled data, so the area is multiplied by 6.
  5. seaborn is no longer needed (the notebook used it only for the style of the axes).

The fitted line is unchanged: np.polyfit(rounds, share, 1, w=sqrt(number of choices)). numpy
applies w to the unsquared residuals, so the squared residuals are weighted by the number of
choices, which is inverse-variance weighting for a share of n choices. It is the same line as an
ordinary regression of the single choices (0 or 1) on the round; the script checks that.

New in 2026 ([new 2026] below): the interval of each slope, from 2000 resamples of the 61 pairs
(all choices of a drawn pair kept together, because the choices of a pair in different rounds are
not independent); the slopes among the pairs that played all 30 rounds (a game ended when a player
had lost everything, so later rounds have fewer pairs); the comparison of weighting methods; and
the file rounds_numbers.json.

Run from this folder with Python containing numpy, pandas and matplotlib:

    python make_rounds_figure.py

Reads (read only): Data/DTU1_anonymous.csv, Data/DTU2_anonymous.csv, through make_tables.load(),
which checks how the files are coded. (The notebook read the xlsx files of the same name; the csv
files hold the same rows and columns.)

Writes into ../plots/:
    fig_rounds_DTU.pdf     the figure
    rounds_numbers.json    slopes with intervals, and the comparison of weighting methods
"""

import sys
sys.dont_write_bytecode = True      # no __pycache__ folder from importing make_tables

from pathlib import Path
import json

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from make_tables import load, LABELS, SEED, N_BOOT


TARK = Path(__file__).resolve().parents[1]
PLOTS_DIR = TARK / "plots"                  # the notebook: PLOTS_DIR = '../plots'
FITTED = [8.4, 8.5, 9.0]                    # arrival times with a line, as in the notebook
ARRIVAL_LABEL = {8.0: '8:00', 8.1: '8:10', 8.2: '8:20', 8.3: '8:30', 8.4: '8:40', 8.5: '8:50', 9.0: '9:00', 9.1: '9:10'}
# colors taken from https://gist.github.com/thriveth/8560036   (RE's comment and colours, python/fig4.ipynb)
COLOR = {8.0: '#377eb8', 8.1: '#ff7f00', 8.2: '#4daf4a', 8.3: '#f781bf', 8.4: '#a65628', 8.5: '#984ea3',
         9.0: '#999999', 9.1: '#e41a1c'}


# --------------------------------------------------------------------------------------
# [RE original] share of canteen choices for each arrival time and round
# python/fig4.ipynb, cells 3 to 9, with RE's comments (the notebook's markdown cells).
# Changed: the last table is called `share` (the notebook reused the name df).
# --------------------------------------------------------------------------------------
def shares_per_round(df_all):
    df_all = df_all[['round', 'arrival', 'choice']]

    # get the total number of choices for each arrival time each round:
    df_tot = df_all.groupby(['arrival', 'round'])['choice'].size().unstack(level=0).fillna(0)

    # and also get the number of canteen/office choices for each arrival time and round:
    df1 = df_all.groupby(['arrival', 'round'])['choice'].value_counts().unstack(level=0).fillna(0)

    # select only the canteen choices:
    dfc = df1.iloc[df1.index.get_level_values(1) == 1.0].droplevel(level=1)  # these are the canteen choices

    # Now we get the frequency of going to the canteen for each arrival time/round by simply dividing dfc with df_tot:
    share = dfc/df_tot
    return df_tot, dfc, share


# --------------------------------------------------------------------------------------
# [RE adapted] the fitted line. The notebook's line was
#     np.poly1d(np.polyfit(x+1, df[8.5].values, 1, w=np.sqrt(df_tot[8.5].values)))(x+1)
# The call and the weights are the same here. Added: rounds without a choice at this arrival
# time are left out (only in resamples, change 3 above), and the weights can be switched for
# the comparison of weighting methods.
# --------------------------------------------------------------------------------------
def fitted_line(rounds, share, n, weights="sqrt"):
    """Slope and intercept. weights: "sqrt" (RE's, as in the notebook), or for comparison "none"
    and "n" (numpy weight n, i.e. squared residuals weighted by n squared)."""
    rounds, share, n = (np.asarray(v, dtype=float) for v in (rounds, share, n))
    ok = n > 0
    w = {"sqrt": np.sqrt(n[ok]), "none": np.ones(ok.sum()), "n": n[ok]}[weights]
    slope, intercept = np.polyfit(rounds[ok], share[ok], 1, w=w)
    return float(slope), float(intercept)


# --------------------------------------------------------------------------------------
# [new 2026] counts per pair, for resampling pairs and for the pairs that played all 30 rounds
# --------------------------------------------------------------------------------------
def counts_per_pair(d):
    """Array pairs x 8 arrival times x 30 rounds x 2 (number of choices, number of canteen choices)."""
    pairs = sorted(d.pair.unique())
    index = {p: i for i, p in enumerate(pairs)}
    cells = np.zeros((len(pairs), 8, 30, 2))
    np.add.at(cells, (d.pair.map(index).to_numpy(), d.pos.to_numpy(), d["round"].to_numpy() - 1, 0), 1)
    np.add.at(cells, (d.pair.map(index).to_numpy(), d.pos.to_numpy(), d["round"].to_numpy() - 1, 1), d.choice.to_numpy())
    assert cells[..., 0].sum() == len(d) and cells[..., 1].sum() == d.choice.sum()
    return pairs, cells


def slope_from_counts(counts, weights="sqrt"):
    """counts: 30 rounds x 2 (choices, canteen choices). RE's line, from summed counts."""
    n, canteen = counts[:, 0], counts[:, 1]
    with np.errstate(invalid="ignore", divide="ignore"):
        share = canteen / n
    return fitted_line(np.arange(1, 31), share, n, weights)[0]


def main():
    d = load()
    df_tot, dfc, share = shares_per_round(d)
    rounds = df_tot.index.to_numpy()
    assert list(rounds) == list(range(1, 31)) and list(dfc.index) == list(rounds)

    # ---- [new 2026] slopes with intervals, weighting methods, pairs that played all rounds ----
    pairs, cells = counts_per_pair(d)
    last_round = d.groupby("pair")["round"].max().reindex(pairs).to_numpy()
    full = last_round == 30
    full_idx = np.flatnonzero(full)
    rng = np.random.RandomState(SEED)
    draws = [rng.choice(len(pairs), size=len(pairs), replace=True) for _ in range(N_BOOT)]
    rng_full = np.random.RandomState(SEED)
    draws_full = [rng_full.choice(full_idx, size=len(full_idx), replace=True) for _ in range(N_BOOT)]

    R = {"source": "Data/DTU1_anonymous.csv and Data/DTU2_anonymous.csv",
         "pairs": len(pairs), "pairs that played all 30 rounds": int(full.sum()),
         "pairs still playing in round": {str(r): int((last_round >= r).sum()) for r in [1, 10, 20, 30]},
         "unit": "slopes are in percentage points of canteen choices per 10 rounds",
         "intervals": f"95 % percentile intervals, {N_BOOT} resamples of the pairs, seed {SEED}",
         "arrival times": {}}
    lines = {}
    per10 = lambda v: round(1000 * float(v), 1)
    for arrival in FITTED:
        label, i = ARRIVAL_LABEL[arrival], LABELS.index(ARRIVAL_LABEL[arrival])
        n = df_tot[arrival].values
        slope, intercept = fitted_line(rounds, share[arrival].values, n)        # RE's line
        lines[arrival] = (slope, intercept)

        # RE's tables agree with the counts per pair
        assert np.array_equal(cells[:, i, :, 0].sum(0), n) and np.array_equal(cells[:, i, :, 1].sum(0), dfc[arrival].values)
        # the same line from the single choices: ordinary regression of choice (0/1) on round
        x = d[d.arrival == arrival]
        s_single, i_single = np.polyfit(x["round"], x.choice, 1)
        assert abs(s_single - slope) < 1e-10 and abs(i_single - intercept) < 1e-10

        boot = np.array([slope_from_counts(cells[dr, i].sum(0)) for dr in draws])
        boot_full = np.array([slope_from_counts(cells[dr, i].sum(0)) for dr in draws_full])
        R["arrival times"][label] = {
            "choices": int(n.sum()),
            "share of canteen choices, all rounds": round(float(dfc[arrival].sum() / n.sum()), 3),
            "slope, weights sqrt(n) as in the original (= regression on single choices)": per10(slope),
            "  95 % interval": [per10(np.percentile(boot, 2.5)), per10(np.percentile(boot, 97.5))],
            "slope, no weights (every round counts the same)": per10(fitted_line(rounds, share[arrival].values, n, "none")[0]),
            "slope, numpy weights n (squared residuals weighted by n squared)": per10(fitted_line(rounds, share[arrival].values, n, "n")[0]),
            "slope, only pairs that played all 30 rounds": per10(slope_from_counts(cells[full, i].sum(0))),
            "  95 % interval (those pairs resampled)": [per10(np.percentile(boot_full, 2.5)), per10(np.percentile(boot_full, 97.5))],
            "choices per round, first and last": [int(n[0]), int(n[-1])],
        }

    # ---- [RE adapted] the figure: python/fig4.ipynb, cell 10 ----
    # RE's design: one scatter per arrival time with the number of choices as point size, his
    # colours, a line for 8:40, 8:50 and 9:00, legend outside to the right with title 'arrival time',
    # grid. Changed: points at the round (change 2), area times 6 (change 4), the eight scatter calls
    # written as a loop, y label 'share' for 'frequency', and smaller fonts for the width of the page.
    x = rounds
    fig, ax = plt.subplots(figsize=(8, 4.6))                    # notebook: figsize=(8,5)
    for arrival in share.columns:
        ax.scatter(x, share[arrival], s=6*df_tot[arrival].values, marker='o', color=COLOR[arrival],
                   label=ARRIVAL_LABEL[arrival], alpha=0.85, linewidths=0, zorder=3)
    for arrival, (slope, intercept) in lines.items():
        ax.plot(x, np.poly1d([slope, intercept])(x), color=COLOR[arrival], lw=1.6, zorder=2)

    plt.ylabel('share of canteen choices', fontsize=13)         # notebook: 'frequency of canteen choice'
    plt.xlabel('round', fontsize=13)
    ax.set_xlim(0, 31)
    ax.set_ylim(-0.04, 1.04)
    plt.xticks([1, 5, 10, 15, 20, 25, 30], fontsize=11)
    plt.yticks(fontsize=11)
    lgd = ax.legend(title='arrival time', fontsize=10, title_fontsize=10, bbox_to_anchor=(1.01, 1), loc='upper left',
                    frameon=False)
    for handle in lgd.legend_handles:
        handle.set_sizes([50])
    plt.grid(color='0.85', lw=0.6, zorder=0)
    for side in ['top', 'right']:                               # notebook: sns.despine()
        ax.spines[side].set_visible(False)
    plt.savefig(PLOTS_DIR / 'fig_rounds_DTU.pdf', bbox_extra_artists=(lgd,), bbox_inches='tight')
    plt.close(fig)

    (PLOTS_DIR / "rounds_numbers.json").write_text(json.dumps(R, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(R, indent=1, ensure_ascii=False))
    print("written:", PLOTS_DIR / "fig_rounds_DTU.pdf", PLOTS_DIR / "rounds_numbers.json")


if __name__ == "__main__":
    main()
