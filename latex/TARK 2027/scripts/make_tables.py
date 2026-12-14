"""Generate the two tables of Section 4 (Experiment and Results) and the numbers quoted in its text.

Robin Engelhardt (RE), 11 Dec 2026. DTU1 and DTU2 only.

Where the code comes from
-------------------------
The experiments were run in 2019. RE wrote the original analysis code by hand; it is in this
repository under software/python/ (first committed 24 Nov 2020) and python/ (revised 29 Nov 2024):

    software/python/prepData_DTU1.py, prepData_DTU2.py   made the anonymous data files from the oTree export
    software/python/table1.py, python/table.ipynb        Table 1 of the earlier versions of the paper
    software/python/fig3_miscoordinations.ipynb          outcome of a round by the two arrival times
    software/python/fig6_cutoff.py                       the two post-game questions
    software/python/fig1_logit.ipynb, fig2_certainties.ipynb   canteen share and certainty by arrival time

Those scripts pooled Mechanical Turk with DTU1 and DTU2. The TARK 2027 paper reports DTU1 and DTU2
only, so the numbers had to be recomputed. This script does that and reuses RE's original code
wherever it applies. Each block below says which of three kinds it is:

    [RE original]   RE's code from the files above, kept as it was except for the changes listed there
    [RE adapted]    RE's code with a correction or an adaptation, which is described
    [new 2026]      written in Nov-Dec 2026 by RE with the AI assistant Claude (Anthropic) for the
                    reanalysis by knowledge level; where an older hand-written version of the same
                    quantity exists, it is named

The blocks marked [new 2026] are: the checks on how the data files are coded (load), the knowledge
levels computed from the model, Table 2 with its intervals from resampling pairs, the numbers by
thirds of the game, and the writing of the LaTeX and JSON files. The original scripts printed
LaTeX with the package tabulate, to be copied into the paper by hand.

Run from this folder with Python containing numpy and pandas:

    python make_tables.py

Reads (read only), the same two files as make_dtu_knowledge_curve.py:
    Data/DTU1_anonymous.csv, Data/DTU2_anonymous.csv
RE's original scripts read Data/DTU1_anonymous.xlsx and DTU2_anonymous.xlsx; the csv files hold
the same rows and columns (compared cell by cell on 11 Dec 2026).

Writes into ../plots/:
    table_samples.tex     Table 1: students, pairs, choices, rounds per pair, final balance
    table_knowledge.tex   Table 2: choices, certainty and outcome by what the player knows about p
    tables_numbers.json   every number quoted in the text of Section 4, for checking against the prose

body.tex reads the two .tex files with \\input; the captions are in body.tex.

How the data are read (each point is checked by an assert in load()):
    one row per player and round
    arrival    8.0 = 8:00, 8.1 = 8:10, ..., 8.5 = 8:50, 9.0 = 9:00, 9.1 = 9:10
    choice     1 = canteen, 0 = office (checked against the penalties: at the highest certainty,
               1 and 1 before 9:00 costs 0.01, 0 and 0 costs 0.02, different choices cost 9.21)
    certainty  stated certainty that the colleague makes the same choice (0.5, 0.625, 0.75, 0.875, 0.99)
    bonus      the penalty of the round (negative); payoff = final balance = max(0, 30 + sum of penalties)
    pair       session + group: the same two players in every round, arriving 10 minutes apart
    cutoff     post-game question "a point in time where it is safe to go to the canteen":
               6 = "I don't know", 7 = "There is no such time", otherwise the time (coded as arrival)
    simple     post-game question "is it common knowledge at 8:10": 1 = Yes, 2 = No, 3 = Don't know

What a player knows about p ("both players arrive before 9:00") at each arrival time is computed
from the model of the game (knowledge_levels), not typed in.

Intervals: 95 % percentile intervals from 2000 resamples of the 61 pairs (all choices of a drawn
pair are kept together), fixed seed, so a rerun gives the same numbers.
"""

from pathlib import Path
import json

import numpy as np
import pandas as pd


TARK = Path(__file__).resolve().parents[1]
REPO = TARK.parents[1]
PLOTS = TARK / "plots"
ARRIVALS = [8.0, 8.1, 8.2, 8.3, 8.4, 8.5, 9.0, 9.1]
LABELS = ["8:00", "8:10", "8:20", "8:30", "8:40", "8:50", "9:00", "9:10"]
CUTOFF = 6                      # index of 9:00 in ARRIVALS
# arrival times shown in Table 2. RE, 14 Dec 2026: 8:00 and 9:10 added (they were left out on 11 Dec),
# so that the choices in the table add up to the 3,172 of Table 1 and Fig. 1.
ROWS = ["8:00", "8:10", "8:20", "8:30", "8:40", "8:50", "9:00", "9:10"]
ENDOWMENT = 30
SEED = 20261119                 # same seed and procedure as the tables of 13 Nov 2026
N_BOOT = 2000
NOT_P, UNKNOWN = -2, -1


# --------------------------------------------------------------------------------------
# What a player knows about p, from the model                                  [new 2026]
# No older version: the earlier versions of the paper analysed choices by arrival time,
# not by knowledge level.
# --------------------------------------------------------------------------------------
def knowledge_levels(lo, hi, deadline):
    """Positions lo..hi; p = both positions below deadline. Returns {position: level}, where
    NOT_P = the player knows p is false, UNKNOWN = she does not know whether p holds,
    0 = she knows p (private knowledge), n >= 1 = she knows E^n p and not E^(n+1) p."""
    worlds = [(a, b) for a in range(lo, hi + 1) for b in range(lo, hi + 1) if abs(a - b) == 1]

    def K(i, S):                                    # worlds in which player i knows S
        return {w for w in worlds if all(v in S for v in worlds if v[i] == w[i])}

    def E(S):                                       # everybody knows S
        return K(0, S) & K(1, S)

    p = {w for w in worlds if w[0] < deadline and w[1] < deadline}
    not_p = set(worlds) - p
    tower = [p]                                     # tower[n] = E^n p
    for _ in range(hi - lo + 3):
        tower.append(E(tower[-1]))
    levels = {}
    for x in range(lo, hi + 1):
        mine = [w for w in worlds if w[0] == x]
        if all(w in K(0, not_p) for w in mine):
            levels[x] = NOT_P
            continue
        known = [n for n in range(len(tower)) if all(w in K(0, tower[n]) for w in mine)]
        levels[x] = max(known) if known else UNKNOWN
    return levels


def level_tex(n):
    if n == NOT_P:
        return "knows that $p$ is false"
    if n == UNKNOWN:
        return "does not know $p$"
    if n == 0:
        return "knows $p$"
    if n == 1:
        return "knows $Ep$"
    return f"knows $E^{n}p$"


# --------------------------------------------------------------------------------------
# Data                                                                          [new 2026]
# RE's original scripts read the three xlsx files with pd.read_excel and concatenated them
# (software/python/cd_data.py, and the first cells of every notebook). The reading is the same
# here, for the two DTU files; the asserts on the coding are new.
# --------------------------------------------------------------------------------------
def load():
    frames = []
    for experiment, (expected_n, expected_players) in {"DTU1": (2160, 80), "DTU2": (1012, 42)}.items():
        data = pd.read_csv(REPO / "Data" / f"{experiment}_anonymous.csv", index_col=0)
        need = ["session", "group", "id_in_group", "round", "code", "arrival", "choice", "certainty", "bonus", "payoff"]
        assert not data[need].isna().any().any()
        assert len(data) == expected_n and data.code.nunique() == expected_players
        assert set(data.arrival) == set(ARRIVALS) and set(data.choice) == {0, 1}
        assert set(data.certainty) == {0.5, 0.625, 0.75, 0.875, 0.99}
        assert data["round"].between(1, 30).all()
        data["experiment"] = experiment
        frames.append(data)
    d = pd.concat(frames, ignore_index=True)
    d["choice"] = d["choice"].astype(int)
    d["pos"] = d["arrival"].map(dict(zip(ARRIVALS, range(8))))
    d["pair"] = d["experiment"] + "_" + d["session"].astype(str) + "_" + d["group"].astype(str)
    d["game"] = d["pair"] + "_r" + d["round"].astype(str)

    # one player code per row, two players per pair, the same two in every round
    assert (d.groupby("pair").code.nunique() == 2).all()
    assert (d.groupby("game").size() == 2).all() and (d.groupby("game").code.nunique() == 2).all()
    assert (d.groupby("code").pair.nunique() == 1).all()

    # attach the colleague's choice and arrival time
    other = d[["game", "code", "choice", "pos"]].rename(columns={"code": "code_o", "choice": "choice_o", "pos": "pos_o"})
    d = d.merge(other, on="game")
    d = d[d.code != d.code_o].reset_index(drop=True)
    assert len(d) == 3172
    assert ((d.pos - d.pos_o).abs() == 1).all()                     # always 10 minutes apart
    d["match"] = (d.choice == d.choice_o).astype(int)

    # choice 1 = canteen: check against the penalties at the highest certainty
    top = d[d.certainty == 0.99]
    both_early = (top.pos < CUTOFF) & (top.pos_o < CUTOFF)
    assert set(top[(top.choice == 1) & (top.choice_o == 1) & both_early].bonus) == {-0.01}
    assert set(top[(top.choice == 0) & (top.choice_o == 0)].bonus) == {-0.02}
    assert set(top[top.choice != top.choice_o].bonus) == {-9.21}
    assert set(top[(top.choice == 1) & (top.choice_o == 1) & ~both_early].bonus) == {-9.21}

    # payoff = final balance
    per_player = d.groupby("code").agg(payoff=("payoff", "first"), k=("payoff", "nunique"), penalties=("bonus", "sum"))
    assert (per_player.k == 1).all()
    assert np.allclose(per_player.payoff, np.maximum(0, ENDOWMENT + per_player.penalties), atol=0.006)

    assert d.groupby("pos").size().tolist() == [133, 384, 536, 530, 515, 543, 402, 129]
    assert d.pair.nunique() == 61 and d.code.nunique() == 122
    return d


# --------------------------------------------------------------------------------------
# Table 2 and its intervals                                                     [new 2026]
# Older hand-written versions of two of its columns exist:
#   canteen share by arrival time    software/python/fig1_logit.ipynb (RE): seaborn lmplot with
#                                    x_estimator=np.mean and n_boot=10000, resampling single choices
#   certainty by arrival time        software/python/fig2_certainties.ipynb (RE): violin plot
# They are not reused here because the table needs (a) the comparison of the stated certainty with
# how often the two players in fact made the same choice, which the old scripts did not compute,
# and (b) intervals that resample pairs of players: the choices of a pair are not independent,
# so resampling single choices gives intervals that are too narrow.
# --------------------------------------------------------------------------------------
def by_position(cells):
    """cells: (..., 8 positions, 4) with columns n, canteen, certainty sum, match sum."""
    with np.errstate(invalid="ignore", divide="ignore"):
        n = cells[..., 0]
        canteen = cells[..., 1] / n
        certainty = cells[..., 2] / n
        coordinated = cells[..., 3] / n
    return canteen, certainty, coordinated


def knowledge_table(d):
    pairs = sorted(d.pair.unique())
    cells = np.zeros((len(pairs), 8, 4))
    for i, (_, g) in enumerate(d.groupby("pair")):                  # groupby sorts by pair, as in `pairs`
        s = g.groupby("pos").agg(n=("choice", "size"), canteen=("choice", "sum"),
                                 certainty=("certainty", "sum"), match=("match", "sum")).reindex(range(8), fill_value=0)
        cells[i] = s.to_numpy()
    total = cells.sum(0)
    assert total[:, 0].sum() == len(d)
    canteen, certainty, coordinated = by_position(total)

    rng = np.random.RandomState(SEED)
    boot = np.zeros((N_BOOT, 8, 4))
    for b in range(N_BOOT):
        draw = rng.choice(len(pairs), size=len(pairs), replace=True)
        boot[b] = cells[draw].sum(0)
    b_canteen, b_certainty, b_coordinated = by_position(boot)
    q = lambda x: (float(np.nanpercentile(x, 2.5)), float(np.nanpercentile(x, 97.5)))

    levels = knowledge_levels(0, 7, CUTOFF)
    rows = []
    for i, label in enumerate(LABELS):
        rows.append({
            "arrival": label, "level": levels[i], "choices": int(total[i, 0]),
            "canteen": float(canteen[i]), "canteen_ci": q(b_canteen[:, i]),
            "certainty": float(certainty[i]), "coordinated": float(coordinated[i]),
            "difference": float(certainty[i] - coordinated[i]),
            "difference_ci": q(b_certainty[:, i] - b_coordinated[:, i]),
        })
    i50, i40, i30, i20 = (LABELS.index(t) for t in ["8:50", "8:40", "8:30", "8:20"])
    steps = {
        "from 8:50 (does not know p) to 8:40 (knows p)":
            {"points": float(canteen[i40] - canteen[i50]), "ci": q(b_canteen[:, i40] - b_canteen[:, i50])},
        "from 8:40 (knows p) to 8:30 (knows Ep)":
            {"points": float(canteen[i30] - canteen[i40]), "ci": q(b_canteen[:, i30] - b_canteen[:, i40])},
        "from 8:30 (knows Ep) to 8:20 (knows E^2p)":
            {"points": float(canteen[i20] - canteen[i30]), "ci": q(b_canteen[:, i20] - b_canteen[:, i30])},
    }
    return rows, steps


def pct(v):
    return f"{100 * v:.0f}"


def signed(v):
    s = f"{v:+.2f}"
    if s in ("+0.00", "-0.00"):
        return "0.00"
    return f"${s}$"


def plain(v):
    s = f"{v:.2f}"
    if s == "-0.00":
        return "0.00"
    return f"${s}$" if s.startswith("-") else s


def write_knowledge_table(rows):
    lines = ["% Generated by scripts/make_tables.py. Do not edit by hand; rerun the script.",
             r"\begin{tabular}{llrrrrr}", r"\hline",
             r"Arrival & The player & Choices & Canteen & Certainty & Coordinated & Difference \\", r"\hline"]
    for r in rows:
        if r["arrival"] not in ROWS:
            continue
        canteen = rf"{pct(r['canteen'])}\,\% [{pct(r['canteen_ci'][0])}, {pct(r['canteen_ci'][1])}]"
        diff = f"{signed(r['difference'])} [{plain(r['difference_ci'][0])}, {plain(r['difference_ci'][1])}]"
        lines.append(f"{r['arrival']} & {level_tex(r['level'])} & {r['choices']} & {canteen} & "
                     f"{r['certainty']:.2f} & {r['coordinated']:.2f} & {diff} \\\\")
    lines += [r"\hline", r"\end{tabular}"]
    (PLOTS / "table_knowledge.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------------------
# Table 1                                                                 [RE original]
# tabulated_stats is RE's function from software/python/table1.py (2020), in its version of
# python/table.ipynb (29 Nov 2024, "Code written by Robin Engelhardt"), which added the number
# of choices. Changes, each marked "# changed" or "# added" on its line:
#   - the list of experiments is DTU1 and DTU2 (the original had AMT, DTU1, DTU2);
#   - the numbers are kept unrounded (the original rounded them to two decimals with np.around);
#     they are rounded when the table is written;
#   - the number of ruined players and the mean final balance in dollars are kept as well
#     (the original kept only the percentages).
# The docstring is RE's, from the original script.
# --------------------------------------------------------------------------------------
def tabulated_stats(experiments, names, max_rounds):                # changed: names and max_rounds are arguments
    """
    Table 1: Exp. = experiment; N = number of subjects; R = maximum number of rounds;
    r_mean = average number of rounds played; Ruin = percentage of participants loosing all their
    bonus before (or in) the last round; ToEnd = percentage of participants having a bonus
    left after last round; AvgBonus = average bonus earned (percentages relate to the to the
    initial bonus given); s_mean = average penality per player per round. Please note that `Ruin'
    and `ToEnd' not add up to unity because those players who were paired with ruined players
    were stopped prematurely but still received what was left of their bonus.
    """
    table = pd.DataFrame()
    participants = []
    avg_rounds = []
    number_of_choices = []
    avg_penalty = []
    ruined = []
    ruined_n = []                                                   # added
    payout_a = []
    for idx, experiment in enumerate(experiments):
        participants.append(len(experiment.code.unique()))  # total number of participants
        players = experiment.code.unique()
        ruin = 0
        money_left = 0
        pay_a = []
        for player in players:
            pay_a.append(experiment[experiment.code == player]['payoff'].unique().item())    # summing all payoffs
            if experiment[experiment.code == player]['payoff'].unique().item() == 0:
                ruin += 1
            else:
                money_left += 1

        avg_rounds.append(len(experiment)/len(experiment.code.unique()))
        ruined.append(100*ruin/len(experiment.code.unique()))
        ruined_n.append(ruin)                                       # added
        payout_a.append(sum(pay_a)/len(pay_a))
        avg_penalty.append(experiment.bonus.mean())
        number_of_choices.append(len(experiment))

    table['Treatment'] = names                                      # changed: was ['AMT', 'DTU1', 'DTU2']
    table['N'] = participants
    table['MaxRounds'] = max_rounds
    table['avg. rounds'] = avg_rounds                               # changed: unrounded
    table['n'] = number_of_choices
    table['Ruin'] = ruined                                          # changed: unrounded
    # per cent of the endowment retained; the endowment was one dollar per round (30 dollars, 30 rounds)
    table['payoff'] = 100*np.array(payout_a)/np.array(max_rounds)   # changed: unrounded
    table['Avg penalty'] = avg_penalty                              # changed: unrounded
    table['ruined players'] = ruined_n                              # added
    table['avg. payoff'] = payout_a                                 # added: mean final balance in dollars

    return table


def samples_table(d):
    """[new 2026] Turns RE's table into the entries of Table 1 and adds the number of pairs,
    which the original table did not have. Two checks tie RE's numbers to the pair-level data."""
    names = ["DTU1", "DTU2"]
    table = tabulated_stats([d[d.experiment == name] for name in names], names, [30, 30])
    out = {}
    for _, row in table.iterrows():
        g = d[d.experiment == row["Treatment"]]
        rounds = g.groupby("pair")["round"].max()
        # RE's average number of rounds per player equals the mean number of rounds per pair
        assert abs(row["avg. rounds"] - rounds.mean()) < 1e-9
        # RE's count of ruined players: final balance zero
        assert row["ruined players"] == (g.groupby("code").payoff.first() <= 0).sum()
        out[row["Treatment"]] = {
            "students": int(row["N"]), "pairs": int(g.pair.nunique()), "choices": int(row["n"]),
            "rounds per pair (mean)": float(row["avg. rounds"]),
            "pairs that stopped before round 30": int((rounds < 30).sum()),
            "final balance (mean over students)": float(row["avg. payoff"]),
            "share of the endowment retained": float(row["payoff"] / 100),
            "students who lost the whole endowment": int(row["ruined players"]),
            "share of students who lost the whole endowment": float(row["Ruin"] / 100),
            "mean penalty per choice": float(-row["Avg penalty"]),
        }
    return out


def write_samples_table(s):
    """[new 2026] Writes Table 1 as a LaTeX file. RE's original script printed the table with
    tabulate(table, tablefmt="latex_raw"), to be copied into the paper."""
    lines = ["% Generated by scripts/make_tables.py. Do not edit by hand; rerun the script.",
             r"\begin{tabular}{lrrrrr}", r"\hline",
             r" & Students & Pairs & Choices & Rounds per pair & Final balance \\", r"\hline"]
    for experiment in ["DTU1", "DTU2"]:
        r = s[experiment]
        lines.append(f"{experiment} & {r['students']} & {r['pairs']} & {r['choices']} & "
                     f"{r['rounds per pair (mean)']:.1f} & \\${r['final balance (mean over students)']:.2f} \\\\")
    lines += [r"\hline", r"\end{tabular}"]
    (PLOTS / "table_samples.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------------------
# Numbers quoted in the text
# Two blocks are RE's original code (outcome by arrival combination; post-game questions);
# the rest is [new 2026]. Each block is marked.
# --------------------------------------------------------------------------------------
def text_numbers(d):
    R = {}
    levels = knowledge_levels(0, 7, CUTOFF)
    d = d.assign(level=d.pos.map(levels))

    # [new 2026] students who never chose the office at an arrival time where they knew p
    knows = d[d.level >= 0]
    office = knows[knows.choice == 0]
    R["students"] = int(d.code.nunique())
    R["students who never chose the office while knowing p"] = int(d.code.nunique() - office.code.nunique())

    # [new 2026] over the rounds, by thirds of the game. RE's hand-written analysis of the rounds is
    # python/fig4.ipynb (share per round with a weighted line); it is reused in make_rounds_figure.py.
    third = pd.cut(d["round"], [0, 10, 20, 30], labels=["rounds 1-10", "rounds 11-20", "rounds 21-30"])
    R["canteen share by third of the game"] = {
        t: {str(k): {"choices": int(len(g)), "canteen": round(float(g.choice.mean()), 3)}
            for k, g in d[d.pos == LABELS.index(t)].groupby(third[d.pos == LABELS.index(t)], observed=True)}
        for t in ["8:40", "8:50"]}

    # [new 2026] (14 Dec) what a player does the next time they arrive at 8:50, by whether the last
    # round in which they arrived at 8:50 was coordinated or not. "Switch" = the choice differs from
    # the choice of that last round. Interval of the difference: the 61 pairs resampled, as in Table 2.
    s = d[d.pos == LABELS.index("8:50")].sort_values(["code", "round"])
    s = s.assign(last_choice=s.groupby("code").choice.shift(1), last_match=s.groupby("code").match.shift(1))
    s = s.dropna(subset=["last_choice"])
    s = s.assign(switch=(s.choice != s.last_choice).astype(int), miss=(s.last_match == 0).astype(int))
    assert s.groupby("code")["round"].apply(lambda x: x.is_monotonic_increasing).all()
    rate = lambda x: float(x.switch.sum() / len(x))
    after_miss, after_coord = s[s.miss == 1], s[s.miss == 0]
    pairs = sorted(d.pair.unique())
    cells = np.zeros((len(pairs), 4))                      # per pair: switches and cases, after a miss / after coordination
    for i, p in enumerate(pairs):
        x = s[s.pair == p]
        cells[i] = [x[x.miss == 1].switch.sum(), (x.miss == 1).sum(), x[x.miss == 0].switch.sum(), (x.miss == 0).sum()]
    assert cells[:, 1].sum() == len(after_miss) and cells[:, 3].sum() == len(after_coord)
    rng = np.random.RandomState(SEED)
    b = np.array([cells[rng.choice(len(pairs), size=len(pairs), replace=True)].sum(0) for _ in range(N_BOOT)])
    b_diff = b[:, 0] / b[:, 1] - b[:, 2] / b[:, 3]
    R["next choice at 8:50, by the outcome of the last round at 8:50"] = {
        "after a miscoordination": {"cases": int(len(after_miss)), "switches": int(after_miss.switch.sum()),
                                    "share": round(rate(after_miss), 3)},
        "after a coordination": {"cases": int(len(after_coord)), "switches": int(after_coord.switch.sum()),
                                 "share": round(rate(after_coord), 3)},
        "difference": round(rate(after_miss) - rate(after_coord), 3),
        "difference_ci": [round(float(np.percentile(b_diff, 2.5)), 3), round(float(np.percentile(b_diff, 97.5)), 3)],
        "after a miscoordination, by the last choice": {
            name: {"cases": int(len(x)), "switches": int(x.switch.sum()), "share": round(rate(x), 3)}
            for name, x in (("canteen, then office", after_miss[after_miss.last_choice == 1]),
                            ("office, then canteen", after_miss[after_miss.last_choice == 0]))}}

    # [RE original] outcome of each round of each pair, by the two arrival times.
    # From software/python/fig3_miscoordinations.ipynb (RE, 2020), cells 3 and 5: the two rows of a
    # round are averaged, so that the mean choice is 0 (both office), 0.5 (miscoordination) or
    # 1 (both canteen), and the mean arrival identifies the two arrival times (8.05 = 8:00/8:10).
    # Changed: 'experiment' is added to the grouping, and the data are DTU1 and DTU2 only.
    df_all = d[["experiment", "session", "group", "round", "arrival", "choice"]]
    df = df_all.groupby(['experiment', 'session', 'group', 'round'], as_index=False)[['arrival', 'choice']].agg(lambda x: np.mean(x))
    office = []
    mis = []
    canteen = []
    for arrival in sorted(df.arrival.unique()):
        office.append(len([1 for i in df[df.arrival == arrival].choice.values if i == 0.]))
        mis.append(len([1 for i in df[df.arrival == arrival].choice.values if i == 0.5]))
        canteen.append(len([1 for i in df[df.arrival == arrival].choice.values if i == 1.]))
    names = ('8:00/8:10','8:10/8:20','8:20/8:30','8:30/8:40','8:40/8:50', '8:50/9:00', '9:00/9:10')
    #normalizing
    y1 = np.array(office)
    y2 = np.array(mis)
    y3 = np.array(canteen)
    snum = y1 + y2 + y3
    # (end of RE's code; his notebook went on to draw the stacked bars of the old Figure 3)

    # [new 2026] check of RE's counts against a second computation from the positions of the two players
    g = d.groupby("game").agg(lo=("pos", "min"), hi=("pos", "max"), canteen=("choice", "sum"))
    assert len(names) == len(snum) == 7 and snum.sum() == len(g) == len(d) // 2
    for k in range(7):
        x = g[(g.lo == k) & (g.hi == k + 1)]
        assert names[k] == f"{LABELS[k]}/{LABELS[k + 1]}"
        assert (y1[k], y2[k], y3[k]) == ((x.canteen == 0).sum(), (x.canteen == 1).sum(), (x.canteen == 2).sum())
    R["outcome by arrival combination"] = {
        names[k]: {"rounds": int(snum[k]), "both canteen": round(float(y3[k] / snum[k]), 3),
                   "both office": round(float(y1[k] / snum[k]), 3),
                   "miscoordination": round(float(y2[k] / snum[k]), 3)}
        for k in range(7)}
    # [new 2026] two summaries of RE's counts that are quoted in the text
    early = slice(0, LABELS.index("8:50") - 1)             # combinations in which both arrive before 8:50
    R["both arrive before 8:50"] = {"rounds": int(snum[early].sum()),
                                    "both canteen": round(float(y3[early].sum() / snum[early].sum()), 3)}
    around = [names.index("8:40/8:50"), names.index("8:50/9:00")]
    R["miscoordinations"] = {"all": int(y2.sum()),
                             "at 8:40/8:50 and 8:50/9:00": int(y2[around].sum()),
                             "share": round(float(y2[around].sum() / y2.sum()), 3)}

    # [RE adapted] post-game questions. From software/python/fig6_cutoff.py (RE, 2020), function
    # cutoff_and_common_knowledge: the rows with an answer are selected with np.isfinite and the
    # answers counted with np.unique(..., return_counts=True); the labels are RE's.
    # Correction: np.unique returns only the answers that occur. In the pooled data all ten
    # occurred, so the counts lined up with the ten labels. Among the DTU students nobody
    # answered 8:10, so the counts are here placed by their code (6, 7, 8.0, ..., 9.1).
    df = d[np.isfinite(d['cutoff'])]
    y = df.cutoff.values
    codes0, counts = np.unique(y, return_counts=True)                       # changed: the codes are kept
    labels0 = ['I don\'t know',  'There is no such time',  '8:00', '8:10', '8:20', '8:30', '8:40', '8:50', '9:00', '9:10']
    all_codes = [6.0, 7.0] + ARRIVALS                                       # added
    assert set(np.round(codes0, 1)) <= set(all_codes)                       # added
    counts0 = np.array([counts[np.round(codes0, 1) == code].sum() for code in all_codes])   # added
    assert counts0.sum() == len(y) and df.code.nunique() == len(y)          # added: one answer per player
    count = dict(zip(labels0, counts0))
    R["question: safe time"] = {
        "answers": int(len(y)), "counts": {k: int(count[k]) for k in labels0},
        "8:30 to 8:50": int(sum(count[k] for k in ["8:30", "8:40", "8:50"])),
        "8:30 to 8:50, share": round(float(sum(count[k] for k in ["8:30", "8:40", "8:50"]) / len(y)), 3),
        "There is no such time, share": round(float(count["There is no such time"] / len(y)), 3)}
    # second question; as in RE's function, among the players who answered the first
    df = df[np.isfinite(df['simple'])]
    y = df.simple.values
    codes1, counts = np.unique(y, return_counts=True)
    labels1 = ['Yes',  'No',  'Don\'t know']
    assert list(codes1) == [1, 2, 3]                                        # added: all three answers occur
    R["question: common knowledge at 8:10"] = {
        "answers": int(len(y)), **{k: int(v) for k, v in zip(labels1, counts)},
        "Yes, share": round(float(counts[0] / len(y)), 3),
        "what a player at 8:10 knows, from the model": f"E^{levels[LABELS.index('8:10')]} p"}
    return R


def main():
    d = load()
    rows, steps = knowledge_table(d)
    samples = samples_table(d)

    # Independent reference: the hand-typed tables of 11 Dec 2026 and the 13 Nov scripts
    # (meeting_prep_20261119/scripts, which read Data/data.csv).
    r850 = next(r for r in rows if r["arrival"] == "8:50")
    assert abs(r850["canteen"] - 0.497) < 0.001 and abs(r850["canteen_ci"][0] - 0.407) < 0.001
    assert abs(r850["canteen_ci"][1] - 0.585) < 0.001 and abs(r850["difference"] - 0.184) < 0.001
    assert abs(samples["DTU1"]["final balance (mean over students)"] - 8.11) < 0.005
    assert abs(samples["DTU2"]["final balance (mean over students)"] - 7.23) < 0.005

    write_samples_table(samples)
    write_knowledge_table(rows)
    numbers = {
        "source": "Data/DTU1_anonymous.csv and Data/DTU2_anonymous.csv; intervals from "
                  f"{N_BOOT} resamples of the 61 pairs, seed {SEED}",
        "table 1": samples,
        "table 2, all eight arrival times": [
            {**r, "level": level_tex(r["level"]).replace("$", "")} for r in rows],
        "steps in the canteen share": steps,
        "text": text_numbers(d),
    }
    (PLOTS / "tables_numbers.json").write_text(json.dumps(numbers, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    print((PLOTS / "table_samples.tex").read_text(encoding="utf-8"))
    print((PLOTS / "table_knowledge.tex").read_text(encoding="utf-8"))
    for k, v in steps.items():
        print(f"step {k}: {100 * v['points']:+.0f} points [{100 * v['ci'][0]:.0f}, {100 * v['ci'][1]:.0f}]")
    print("written:", PLOTS / "table_samples.tex", PLOTS / "table_knowledge.tex", PLOTS / "tables_numbers.json")


if __name__ == "__main__":
    main()
