# Battleship Assistant

A local, browser-based Battleship helper. Record shots as hits or misses, mark
ships as sunk, and use a probability heat map to choose your next shot.

The default **baseline** combines a Monte Carlo model of legal ship placements
with checkerboard hunting. Experimental strategies are available in the dashboard,
but the baseline remains the default.

## Quick start

Requires Python 3.9 or newer. The application uses the Python standard library.

```bash
python server.py                          # open http://localhost:8765
python server.py --port 9000 --no-browser # optional: start without opening a browser
```

Use the suggested shot, record whether it was a **hit** or **miss**, and mark a
ship **sunk** when your opponent announces it. The dashboard recomputes the heat
map after changes and saves the current game in your browser. You can undo with
`Ctrl+Z`. The **Settings** sidebar holds everything that changes the heat map: the
fleet, board size, no-touch house rule, simulations and strategy. The **Opponent**
sidebar holds opponent memory and saved games.

## Android app

The same solver and dashboard, running offline on an Android phone (Android 7 or
newer, 64-bit). It asks for no permissions.

Download the `.apk` from the
[Releases](https://github.com/BenjaminTollison/BattleshipSolver/releases) page on
your phone and open it. Android will ask you to allow installs from your browser
or file manager the first time. To build it yourself, see
[`android/README.md`](android/README.md).

## What it models

- Standard 10 × 10 board and five ships (lengths **5, 4, 3, 3, 2**), with
  configurable board sizes and fleets.
- Legal horizontal or vertical placements, excluding previous misses and sunk
  ships and covering all unresolved hits.
- An automatic solver using uniform rejection sampling, exact enumeration on
  manageable positions, or importance-weighted sampling on constrained boards.
- **HUNT:** checkerboard searches. **TARGET:** probability-guided shots near hits.
- Consistency warnings when recorded information cannot be fitted to a fleet.

The model assumes possible ship arrangements are initially equally likely. It
cannot guarantee a win in a fixed number of shots, and a real opponent may not
place ships randomly.

## Python and Blood run times

> [!IMPORTANT]
> The Blood engine is **only available in the pre-release (beta) version**, `v1.3.0-beta.1`, on the
> [Releases](https://github.com/BenjaminTollison/BattleshipSolver/releases) page. The latest stable release, v1.2.0, uses Python.

The beta can calculate the heat map with an engine written in
[Blood](https://github.com/anomalyco/blood), an early pre-alpha language, and compiled to WebAssembly.
This graph compares how long each engine takes to run **1,000,000 simulations** and recommend a move.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/blood_vs_python_dark.svg">
  <img src="docs/images/blood_vs_python_light.svg" width="760" alt="Bar chart of median seconds for 1,000,000 simulations and the recommended move. Empty board: Python 37.8, Blood 1.95. Midgame hunting: Python 16.0, Blood 0.78. One open hit: Python 34.6, Blood 1.81. Two open hits: Python 31.0, Blood 1.48.">
</picture>

| Board | Python 3.14 | Blood (beta only) | Python time ÷ Blood time |
|---|---:|---:|---:|
| Empty board | 37.8 s (37.1–37.9) | 1.95 s (1.88–2.24) | 19 |
| Midgame, hunting | 16.0 s (15.5–16.3) | 0.78 s (0.74–0.94) | 21 |
| One open hit | 34.6 s (34.5–35.4) | 1.81 s (1.76–2.22) | 19 |
| Two open hits | 31.0 s (30.8–31.0) | 1.48 s (1.47–1.78) | 21 |

Medians, with the fastest and slowest run in brackets: 3 runs for Python, 15 for Blood.

**These aren't the times you'll see in the app.** It runs 20,000 simulations by default, which is much
quicker with either engine, and it has an 8-second sampling budget. The benchmark raised that budget
for both engines so that every run finished all 1,000,000 simulations. Both used the same sampling method
(weighted) on the same boards, after a warm-up. Blood's time also includes reading the request and
writing the reply.

Measured on 30 December 2026 on an Intel Core i3-1315U laptop running Linux, one thread each: Python
3.14.10, and Blood 0.0.28 as WebAssembly in Chromium 159. Other machines and phones will differ. To repeat
it, get the beta's source code, then run each board and draw the graph:

```bash
python benchmarks/benchmark_blood.py run empty      # then midgame, one_hit and two_hits
python benchmarks/benchmark_blood.py chart
```

The beta's source has the [script](https://github.com/BenjaminTollison/BattleshipSolver/blob/v1.3.0-beta.1/benchmarks/benchmark_blood.py),
the [raw results](https://github.com/BenjaminTollison/BattleshipSolver/blob/v1.3.0-beta.1/benchmarks/results/blood_vs_python.json)
and the [engine](https://github.com/BenjaminTollison/BattleshipSolver/tree/v1.3.0-beta.1/blood).

## Current strategy status

The benchmark is **shots needed to sink the entire fleet** (lower is better).
Paired comparisons use identical hidden fleets for each strategy.

| Strategy | Evaluation | Mean shots | Status |
|---|---|---:|---|
| Baseline (`control`) | 1,600 development games | 44.54 | Default |
| Baseline (`control`) | 3,200 held-out games | 44.83 | Reference |
| Adaptive parity (`margin=0.4`) | Same 3,200 held-out games | 44.67 | Small validated improvement |
| Fast adaptive sampling (`eps=0.01`) | Same 3,200 held-out games | 44.75 | Faster; shot advantage unconfirmed |

On held-out fleets, adaptive parity improved the paired average by **0.16 shots**;
its multiple-comparison-corrected confidence interval was **−0.24 to −0.08**.
That is evidence of a *small* improvement in this benchmark, not a promise for
individual games. The fast adaptive mode averaged **0.32 s/game** versus
**0.46 s/game** for the baseline, without a statistically established shot gain.

The dashboard retains the conservative baseline default. Select other strategies
under **Settings → Strategy**. See [current status](docs/STATUS.md),
[strategy research](docs/STRATEGIES.md), and [recorded results](docs/reports/README.md).

The dashboard uses the Plus Jakarta Sans typeface, under the SIL Open Font License in
`docs/licenses/PlusJakartaSans-OFL.txt`.

## Development and testing

```bash
python -m pip install pytest
python -m pytest -rx -q

# Quick probability-accuracy and speed benchmark
python benchmarks/benchmark_sampling.py accuracy speed

# Paired strategy comparison with live progress bar and resume support
python benchmarks/benchmark_strategies.py --games 100 --jobs 8 \
  --csv runs/local_100.csv --out runs/local_100.md

# Adversarial placement: which placement rulesets cost the solver the most shots?
python benchmarks/adversary_search.py --jobs 8 --out runs/adversary_standard.md
python benchmarks/adversary_search.py --no-touch --jobs 8 --out runs/adversary_no_touch.md
```

For larger experiments, use separate result files and held-out fleet seeds.
Benchmark runs include a configuration fingerprint so incompatible results
cannot be silently resumed. Read [testing details](docs/TESTING.md) before
changing the sampler or interpreting statistical differences.

## Opponent memory (experimental)

Open the **Opponent** sidebar in the dashboard and enter an opponent name.
Choose **Won**, **Lost**, or **Unfinished**, then save the observed board. You can
reload it later. **Unknown squares in a lost game stay unknown**: the tool never
fabricates hidden ship positions. Games remain in local `data/games.json` (ignored
by Git). Profiles are separated by opponent, board, fleet and touching rule.
The new **Bayesian** strategy reweights legal fleets based on observed placement
preferences. It remains experimental and is not known to outperform the control.
See [opponent-learning details](docs/OPPONENT_LEARNING.md).

```bash
python benchmarks/benchmark_opponent_learning.py --games 100 --history-games 20 \
  --samples 1000 --jobs 8 --out runs/opponent_learning.md
```

## Repository map

| Location | Purpose |
|---|---|
| `engine.py` | Fleet rules, placement probabilities, recommendations |
| `strategies.py` | Baseline and experimental shot-selection policies |
| `opponent_learning.py`, `game_history.py` | Bayesian placement prior and local game archive |
| `benchmarks/benchmark_opponent_learning.py` | Paired uniform/adversarial opponent-learning test |
| `server.py`, `dashboard.html` | Local API and interactive dashboard |
| `android/` | Android app that bundles the solver and dashboard |
| `tests/`, `test_engine.py` | Regression and statistical tests |
| `benchmarks/` | Sampling and paired self-play runners; adversarial placement search |
| `adversary.py` | Adversarial placement rulesets (see [docs/ADVERSARY.md](docs/ADVERSARY.md)) |
| [`docs/`](docs/STATUS.md) | Status, methodology, and historical research reports |
| `runs/` | Benchmark CSVs and provenance metadata; new local runs go here |
| `archive/` | Obsolete installation notes, previous patches, and legacy data |

Older published benchmark reports have been preserved in `docs/reports/` rather
than rewritten. Existing commands for `server.py` and `benchmarks/` are unchanged.
