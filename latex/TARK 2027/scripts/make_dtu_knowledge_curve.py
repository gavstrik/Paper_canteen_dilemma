"""Generate the pooled DTU1+DTU2 arrival-time curve for the knowledge diagram.

Run with Python containing numpy and pandas. Original CSV files are read only.
The confidence band uses 10,000 nonparametric resamples of individual choices,
matching the bootstrap unit in the original figure notebooks.

RE, 7 Dec 2026: the band now resamples the 61 pairs of players, not single choices
(see the marked block in main()). The fitted curve itself is unchanged.

RE, 10 Dec 2026: the DIS results (Consecutive Number Game) are added to the same
drawing as black points, one per card number (see the second marked block in main()).
The DTU curve and its band are not touched by this; the DIS data are not used in the fit.
Needs openpyxl in addition, to read Data/DIS.xlsx.

RE, 11 Dec 2026, on where the analysis comes from: the "original figure notebooks" above are
RE's hand-written software/python/fig1_logit.ipynb (first committed 24 Nov 2020) and
python/fig1.ipynb (revised 29 Nov 2024): a logistic regression of the choice on the arrival time
with a 95 % band from 10,000 bootstrap resamples (seaborn lmplot, logistic=True, n_boot=10000),
for Mechanical Turk, DTU1 and DTU2. This script is the version for the TARK 2027 paper (DTU1 and
DTU2 pooled, drawn as a TikZ curve); it was first committed by Thomas Bolander on 2 Dec 2026 and
changed by RE on 7 and 10 Dec 2026 with the AI assistant Claude (Anthropic), as marked in main().
"""

from pathlib import Path
import json

import numpy as np
import pandas as pd

from make_dis_knowledge_curve import fit_grouped
from make_dis_knowledge_curve import SOURCE as DIS_SOURCE   # RE, 10 Dec 2026: Data/DIS.xlsx, for the DIS points


TARK = Path(__file__).resolve().parents[1]
REPO = TARK.parents[1]
ARRIVALS = [8.0, 8.1, 8.2, 8.3, 8.4, 8.5, 9.0, 9.1]
LABELS = ["8:00", "8:10", "8:20", "8:30", "8:40", "8:50", "9:00", "9:10"]
VALUES = np.arange(8)
CENTER = 3.5
SEED = 1
N_BOOT = 10_000


def main():
    frames = []
    source_counts = {}
    reference = {"DTU1": (2160, 80, 11.330, -0.2343), "DTU2": (1012, 42, 11.046, -0.2129)}
    for experiment, (expected_n, expected_players, ref_intercept, ref_slope) in reference.items():
        data = pd.read_csv(REPO / "Data" / f"{experiment}_anonymous.csv", index_col=0)
        assert not data[["arrival", "choice", "code"]].isna().any().any()
        assert set(data.arrival) == set(ARRIVALS) and set(data.choice) == {0, 1}
        assert len(data) == expected_n and data.code.nunique() == expected_players
        data["arrival_index"] = data.arrival.map(dict(zip(ARRIVALS, VALUES)))
        pairs = data.pivot(index=["session", "group", "round"], columns="id_in_group", values="arrival_index")
        assert pairs.shape == (len(data) // 2, 2) and not pairs.isna().any().any()
        assert ((pairs.iloc[:, 0] - pairs.iloc[:, 1]).abs() == 1).all()
        observed_pairs = set(zip(pairs.iloc[:, 0], pairs.iloc[:, 1]))
        possible_pairs = {(a, b) for a in VALUES for b in VALUES if abs(a-b) == 1}
        assert observed_pairs <= possible_pairs
        assert {tuple(sorted(pair)) for pair in observed_pairs} == {(a, a+1) for a in range(7)}

        totals = data.groupby("arrival_index").size().reindex(VALUES).to_numpy()
        canteen = data.groupby("arrival_index").choice.sum().reindex(VALUES).to_numpy()
        beta, valid = fit_grouped(totals, canteen, VALUES, CENTER)
        assert valid[0]
        intercept = float(beta[0, 0] - CENTER * beta[0, 1])
        minute_slope = float(beta[0, 1] / 10)
        # Independent reference: existing tark2027/plots/tark_stats.txt.
        assert abs(intercept - ref_intercept) < 0.001 and abs(minute_slope - ref_slope) < 0.0001
        source_counts[experiment] = {
            "choices": len(data), "participants": int(data.code.nunique()),
            "observed_ordered_arrival_pairs": len(observed_pairs),
            "unobserved_rule_allowed_pairs": [[LABELS[a], LABELS[b]] for a, b in sorted(possible_pairs-observed_pairs)],
        }
        data["experiment"] = experiment   # RE, 7 Dec 2026: needed to identify the pairs below
        frames.append(data)

    data = pd.concat(frames, ignore_index=True)
    totals = data.groupby("arrival_index").size().reindex(VALUES).to_numpy()
    canteen = data.groupby("arrival_index").choice.sum().reindex(VALUES).to_numpy()
    assert len(data) == 3172 and totals.tolist() == [133, 384, 536, 530, 515, 543, 402, 129]
    beta, valid = fit_grouped(totals, canteen, VALUES, CENTER)
    assert valid[0]
    intercept = float(beta[0, 0] - CENTER * beta[0, 1])
    slope = float(beta[0, 1])
    fitted = 1 / (1 + np.exp(-(intercept + slope * VALUES)))
    score = np.array([(canteen-totals*fitted).sum(), ((canteen-totals*fitted)*VALUES).sum()])
    assert np.max(np.abs(score)) < 1e-7

    # --- RE, 7 Dec 2026: bootstrap over pairs instead of over single choices -------------
    # The 3,172 choices are not independent observations: they come from 61 fixed pairs
    # who played up to 30 rounds each, and a pair that hesitates at 8:50 does so round
    # after round. Resampling single choices therefore gives a band that is too narrow
    # (about 6 points wide at 8:50; with pairs it is about 16 points). The original lines:
    #
    # cells = np.column_stack((totals - canteen, canteen))
    # draws = np.random.default_rng(SEED).multinomial(len(data), cells.ravel() / len(data), N_BOOT)
    # draws = draws.reshape(N_BOOT, len(VALUES), 2)
    #
    # Now: one table of counts (arrival time x office/canteen) per pair; in each resample
    # 61 pairs are drawn with replacement and their tables are added up. The fit and
    # everything after it are unchanged.
    data["pair"] = data["experiment"] + "_" + data["session"].astype(str) + "_" + data["group"].astype(str)
    pair_cells = np.stack([
        np.column_stack(((1 - g.choice).groupby(g.arrival_index).sum().reindex(VALUES, fill_value=0).to_numpy(),
                         g.choice.groupby(g.arrival_index).sum().reindex(VALUES, fill_value=0).to_numpy()))
        for _, g in data.groupby("pair")])                      # shape: pairs x 8 arrival times x 2
    n_pairs = len(pair_cells)
    assert n_pairs == 61 and pair_cells.sum() == len(data)
    assert (pair_cells.sum(0) == np.column_stack((totals - canteen, canteen))).all()
    drawn = np.random.default_rng(SEED).integers(0, n_pairs, size=(N_BOOT, n_pairs))
    draws = np.zeros((N_BOOT, len(VALUES), 2))
    for j in range(n_pairs):                                    # add up the drawn pairs, one draw at a time
        draws += pair_cells[drawn[:, j]]
    # --- end of change ---------------------------------------------------------------
    boot, valid_boot = fit_grouped(draws.sum(2), draws[:, :, 1], VALUES, CENTER)
    assert valid_boot.mean() > 0.99
    grid = np.linspace(0, 7, 161)
    p = 1 / (1 + np.exp(-(intercept + slope * grid)))
    boot_p = 1 / (1 + np.exp(-np.clip(boot[valid_boot, :1] + boot[valid_boot, 1:] * (grid-CENTER), -700, 700)))
    low, high = np.percentile(boot_p, [2.5, 97.5], axis=0)
    assert np.isfinite(p).all() and np.isfinite(boot_p).all() and (low <= high).all()

    # The pooled-data band is narrow: a thick fitted line obscures it.
    # Keep the statistical bounds unchanged and give the fill more contrast.
    band_opacity = 0.45
    curve_width_pt = 0.75

    def coordinates(xs, probabilities):
        # Columns 2..9 represent 8:00..9:10. Probability 0..1 maps to
        # y=-1.25..0.75, inset from the arrival rows at y=-1.5 and y=1.
        return "\n".join(f"({x+2:.4f},{2 * value - 1.25:.6f})" for x, value in zip(xs, probabilities))

    # --- RE, 10 Dec 2026: DIS results added as points ------------------------------------
    # TB asked (mail of 9 Dec) for the DIS results to be shown in this figure and not
    # discussed further in the text. What is drawn: for each card number, the share of
    # white stones among all choices made with that card, as one black point.
    #
    # Where a card is placed: in DIS the proposition p is "both numbers are below 9", in
    # the canteen game it is "both arrive before 9:00". A player with card 9 knows that p
    # is false, like a player arriving at 9:00; a player with card 8 does not know whether
    # p holds, like 8:50; card 7 knows p but not that the other knows it, like 8:40; and
    # so on. So card c goes in the column of the arrival time 8:00 + 10 minutes * (c - 3):
    # card 3 at 8:00, ..., card 8 at 8:50, card 9 at 9:00, card 10 at 9:10.
    #
    # Card 2 has no column: it is one step earlier than 8:00, which the canteen game does
    # not have. It is left out of the drawing (10 choices, all white) and this is said in
    # the caption. Nothing else is left out.
    #
    # No band and no fitted curve for DIS: there are only 6 pairs (tables), so a band from
    # resampling pairs would be very wide, and a band from resampling the 180 choices
    # would be too narrow for the same reason as explained above for DTU.
    #
    # Table 7 is excluded as everywhere else (Robin played there with a student).
    dis = pd.read_excel(DIS_SOURCE)[["table", "r", "player", "card", "choice"]]
    dis = dis[dis.table != 7].copy()
    assert len(dis) == 180 and not dis.isna().any().any()
    assert dis.table.nunique() == 6 and dis[["table", "player"]].drop_duplicates().shape[0] == 12
    assert set(dis.card) == set(range(2, 11)) and set(dis.choice) == {0, 1}   # 1 = white stone
    dis_cards = np.arange(2, 11)
    dis_totals = dis.groupby("card").size().reindex(dis_cards).to_numpy()
    dis_whites = dis.groupby("card").choice.sum().reindex(dis_cards).to_numpy()
    assert dis_totals.tolist() == [10, 22, 29, 27, 21, 24, 20, 17, 10]
    assert dis_whites.tolist() == [10, 22, 29, 27, 21, 18, 4, 1, 0]
    dis_share = dis_whites / dis_totals
    dis_index = dis_cards - 3                    # same scale as VALUES: 0 = 8:00, ..., 7 = 9:10
    shown = dis_index >= 0                       # drops card 2 only
    assert dis_cards[~shown].tolist() == [2] and dis_index[shown].tolist() == VALUES.tolist()
    dis_point_radius_pt = 1.7
    dis_points = "".join(
        f"\\fill[black] {coordinates([x], [share])} circle ({dis_point_radius_pt}pt);"
        f" % card {card}: {w} white of {n}\n"
        for x, share, card, w, n in zip(dis_index[shown], dis_share[shown], dis_cards[shown],
                                        dis_whites[shown], dis_totals[shown]))
    # --- end of addition (the points are appended to the tex below, and to the json) ------

    band = coordinates(grid, low) + "\n" + coordinates(grid[::-1], high[::-1])
    tex = ("% Generated by scripts/make_dtu_knowledge_curve.py.\n"
           # RE, 7 Dec 2026: was "10,000 choice bootstraps"
           "% DTU1 + DTU2: 3,172 choices, 122 participants, 61 pairs; seed 1; 10,000 bootstraps over pairs.\n"
           "\\definecolor{dtucurve}{RGB}{31,119,180}\n"
           "\\definecolor{dtuband}{RGB}{230,159,0}\n"
           f"\\path[fill=dtuband,fill opacity={band_opacity},draw=none] plot coordinates {{\n" + band + "\n} -- cycle;\n"
           f"\\draw[draw=dtucurve,line width={curve_width_pt}pt,line cap=round] plot coordinates {{\n" + coordinates(grid, p) + "\n};\n"
           # RE, 10 Dec 2026: the DIS points, drawn last so that they lie on top of the curve
           "% RE, 10 Dec 2026: DIS (Data/DIS.xlsx, table 7 excluded), share of white stones per card,\n"
           "% card c in the column of 8:00 + 10 min * (c - 3); card 2 (10 white of 10) has no column and is not drawn.\n"
           + dis_points)
    out = TARK / "plots"
    (out / "dtu_knowledge_curve.tex").write_text(tex)
    summary = {
        "sources": [f"Data/{experiment}_anonymous.csv" for experiment in reference],
        "source_counts": source_counts, "choices": len(data), "participants": 122,
        "arrival_range": [LABELS[0], LABELS[-1]], "possible_ordered_arrival_pairs": 14,
        "model": "logit P(canteen) = intercept + slope * minutes after 8:00",
        "intercept": intercept, "slope_per_minute": slope/10,
        "half_probability_minutes_after_8": -10*intercept/slope,
        "bootstrap_unit": "pair of players (61 pairs)",   # RE, 7 Dec 2026: was "individual choice"
        "bootstrap_seed": SEED,
        "bootstrap_resamples": N_BOOT, "converged_bootstrap_fits": int(valid_boot.sum()),
        "confidence_level": 0.95, "confidence_band": "pointwise percentile (2.5th and 97.5th percentiles)",
        "confidence_bounds_by_arrival": {
            label: {"lower": float(lo), "upper": float(hi)}
            for label, lo, hi in zip(LABELS, *np.percentile(
                1 / (1 + np.exp(-np.clip(boot[valid_boot, :1] + boot[valid_boot, 1:] * (VALUES-CENTER), -700, 700))),
                [2.5, 97.5], axis=0))
        },
        "counts_by_arrival": {label: {"total": int(n), "canteen": int(c)} for label, n, c in zip(LABELS, totals, canteen)},
        # RE, 10 Dec 2026: the DIS points
        "dis_points": {
            "source": "Data/DIS.xlsx", "excluded_table": 7, "choices": int(len(dis)), "students": 12, "tables": 6,
            "not_drawn": "card 2 (no corresponding arrival time)",
            "by_card": {int(card): {"drawn_at": LABELS[i] if i >= 0 else None, "total": int(n), "white": int(w)}
                        for card, i, n, w in zip(dis_cards, dis_index, dis_totals, dis_whites)},
        },
    }
    (out / "dtu_knowledge_fit.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({key: value for key, value in summary.items() if key not in ("counts_by_arrival", "dis_points")}, indent=2))


if __name__ == "__main__":
    main()
