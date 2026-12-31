"""
The Blood engine (blood/, compiled to WebAssembly inside dashboard.html) against engine.py.

Exact answers must match engine.py bit for bit. Sampled answers can't, so they are compared
statistically. For each square, z is the difference between the two engines' probabilities divided
by its standard error, sqrt(p(1-p) (1/ESS_python + 1/ESS_blood)). Two correct samplers give z's
spread roughly like a standard normal, so over a few thousand squares:
  * no |z| may exceed Z_MAX = 6, and
  * the mean of z squared must be near 1 (below MEAN_Z2_MAX), which catches a small bias that is
    spread over many squares and never shows in one.
For weighted sampling the ESS formula is only an approximation, because a layout's weight can depend
on which squares it covers. So test_weighted_sampling_is_unbiased_over_many_runs doesn't use it: it
compares the average of RUNS independent runs with the exact answer, and measures the error from how
much those runs differ. It allows T_MAX = 6 standard errors (Student's t, RUNS - 1 degrees of freedom:
odds near 1 in 2 million per square).
All seeds are fixed, so the result doesn't change from run to run.
"""
import importlib.util
import json
import math
import random
import shutil
import statistics
import subprocess
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

import engine as e
import server
from test_simulation import exact_probabilities

ROOT = Path(__file__).resolve().parents[1]
Z_MAX = 6.0
MEAN_Z2_MAX = 1.25
SAMPLES = 20000
RUNS, T_MAX = 40, 6.0

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js to run WebAssembly")


def run(calls):
    done = subprocess.run(["node", str(ROOT / "tests/blood_runner.mjs")], input=json.dumps(calls),
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def analyze(payloads):
    replies = run([["solver_analyze", {"seed": 1000 + i, **p}] for i, p in enumerate(payloads)])
    assert all(r["ok"] for r in replies), [r for r in replies if not r["ok"]][:3]
    return [r["data"] for r in replies]


def as_json(answer):
    return json.loads(json.dumps(answer))


def python_answer(args):
    payload, seed = args
    simulate = e.simulate
    try:        # server.analyze has no seed setting; fix it so the test never changes its mind
        e.simulate = lambda *a, **k: simulate(*a, **{**k, "seed": seed, "time_limit": 120.0})
        return as_json(server.analyze(payload))
    finally:
        e.simulate = simulate


def random_board(rng, size, fleet, no_touch=False, shots=None, sink_chance=0.6, spoil=False):
    """A position from a real game: a legal hidden fleet and some random shots at it."""
    layout = e.random_layout(size, fleet, rng, no_touch)
    grid, sunk = [0] * size * size, []
    occupied = {i for _, p in layout for i in p.cells}
    for i in rng.sample(range(size * size), rng.randrange(size * size // 2) if shots is None else shots):
        grid[i] = e.HIT if i in occupied else e.MISS
    for name, p in layout:
        if all(grid[i] == e.HIT for i in p.cells) or (any(grid[i] == e.HIT for i in p.cells)
                                                      and rng.random() < sink_chance):
            sunk.append(name)
            for i in p.cells:
                grid[i] = e.SUNK
    if spoil:       # a mistaken entry, which often leaves no legal layout
        for i in rng.sample(range(size * size), min(size, 4)):
            grid[i] = rng.choice([e.HIT, e.HIT, e.MISS])
    return {"size": size, "grid": grid, "fleet": [list(s) for s in fleet], "sunk": sunk,
            "no_touch": no_touch, "samples": SAMPLES}


def small_boards():
    rng = random.Random(20261230)
    out = []
    for k in range(120):
        size = rng.choice([2, 3, 4, 5])
        fleet = [(f"S{i}", rng.randint(1, min(size, 3))) for i in range(rng.randint(1, 3 if size > 2 else 1))]
        out.append(random_board(rng, size, fleet, no_touch=size > 3 and k % 3 == 0 and len(fleet) < 3,
                                spoil=k % 4 == 0))
    return out


def named(size=10, hits=(), misses=(), sunk=(), **extra):
    grid = [0] * size * size
    for state, squares in ((e.HIT, hits), (e.MISS, misses)):
        for t in squares:
            r, c = e.parse_coord(t, size)
            grid[r * size + c] = state
    for name, squares in sunk:
        for t in squares:
            r, c = e.parse_coord(t, size)
            grid[r * size + c] = e.SUNK
    return {"size": size, "grid": grid, "sunk": [n for n, _ in sunk], "samples": SAMPLES, **extra}


MIDGAME = ["A1", "C3", "E5", "G7", "I9", "B6", "D8", "F2", "H4", "J6", "A9", "C7", "E1", "G3", "I5"]


def large_boards():
    rng = random.Random(42)
    out = [
        named(), named(no_touch=True), named(parity=False),
        named(misses=MIDGAME, sunk=[("Destroyer", ["J9", "J10"])]),
        named(hits=["E5"], misses=["E6"]), named(hits=["E5"], misses=["E6"], no_touch=True),
        named(hits=["E5", "E6"], misses=["E7", "D5"]),
        named(hits=["C3", "C4", "H8", "E9"]),
        named(hits=["B2", "B3", "F6", "G6", "J1", "D9"], misses=["B4", "B1", "E6"]),
        named(size=8), named(size=11, hits=["K11"]), named(size=12), named(size=12, hits=["F6", "L1"]),
        named(size=26, fleet=[["Long", 26], ["Mid", 9], ["Tiny", 1]]),
        named(size=17, hits=["Q17", "A1"], fleet=[["A", 6], ["B", 6], ["C", 2]]),
        named(fleet=[["Twin", 3], ["Twin", 3], ["One", 1], ["One", 1]], hits=["A10"]),
    ]
    for k in range(60):
        size = [10, 10, 9, 12][k % 4]
        out.append(random_board(rng, size, e.DEFAULT_FLEET, no_touch=k % 5 == 0, shots=rng.randrange(5, 45),
                                sink_chance=0.7))
    return out


@pytest.fixture(scope="module")
def sampled():
    payloads = large_boards()
    with ProcessPoolExecutor(4) as pool:
        python = list(pool.map(python_answer, [(p, 500 + i) for i, p in enumerate(payloads)]))
    return list(zip(payloads, python, analyze(payloads)))


def same_exact(python, blood):
    ignored = {"seconds"}
    assert {k: v for k, v in python.items() if k not in ignored} == \
           {k: v for k, v in blood.items() if k not in ignored}


@needs_node
def test_small_boards_match_python_and_brute_force_exactly():
    payloads = [{**p, "method": "exact"} for p in small_boards()]
    impossible = 0
    for p, blood in zip(payloads, analyze(payloads)):
        same_exact(as_json(server.analyze(p)), blood)
        expected, layouts = exact_probabilities(server.board_from(p))
        if blood["remaining"]:
            assert blood["samples"] == layouts and blood["probs"] == pytest.approx(expected, abs=1e-12)
            impossible += layouts == 0
    assert impossible >= 5          # the spoiled boards did their job


@needs_node
def test_sampled_probabilities_agree_with_python(sampled):
    zs = []
    for payload, python, blood in sampled:
        assert blood.keys() == python.keys()
        assert blood["fits"] == python["fits"] and blood["remaining"] == python["remaining"]
        assert blood["warnings"] == python["warnings"] and blood["consistent"] == python["consistent"]
        if python["exact"] and blood["exact"]:
            same_exact(python, blood)
            continue
        # The random pilot can lead one engine to enumerate a board the other samples.
        for answer in (python, blood):
            assert answer["exact"] or answer["samples"] == payload["samples"]
        for p, q in zip(python["probs"], blood["probs"]):
            pooled = (p + q) / 2
            if 0 < pooled < 1:
                variance = pooled * (1 - pooled) * ((0 if python["exact"] else 1 / python["ess"])
                                                    + (0 if blood["exact"] else 1 / blood["ess"]))
                zs.append((p - q) / math.sqrt(variance))
            else:
                assert p == q
    assert len(zs) > 1500
    worst, mean_square = max(map(abs, zs)), sum(z * z for z in zs) / len(zs)
    print(f"{len(zs)} squares: largest |z| {worst:.2f}, mean z^2 {mean_square:.3f}")
    assert worst < Z_MAX and mean_square < MEAN_Z2_MAX


@needs_node
def test_same_recommendation_when_the_gap_beats_the_noise(sampled):
    compared = 0
    for payload, python, blood in sampled:
        ranked = python["rec"]["ranked"]
        assert blood["rec"]["mode"] == python["rec"]["mode"]
        if len(ranked) < 2 or python["exact"] or blood["exact"]:
            continue
        p, q = ranked[0]["p"], ranked[1]["p"]
        noise = math.sqrt((p * (1 - p) + q * (1 - q)) * (1 / python["ess"] + 1 / blood["ess"]))
        if blood["rec"]["parity"] == python["rec"]["parity"] and p - q > 4 * noise:
            assert blood["rec"]["best"] == python["rec"]["best"]
            compared += 1
    print(f"{compared} boards with a clear best shot")
    assert compared >= 15


@needs_node
def test_recommendation_rules_match_python_exactly(sampled):
    # Give engine.recommend the heat map Blood computed: every field of the advice must be equal.
    for payload, _, blood in sampled:
        board = server.board_from(payload)
        sim = e.SimResult(blood["probs"], [], blood["samples"], blood["attempts"], 0.0, blood["fits"],
                          blood["consistent"])
        assert blood["rec"] == e.recommend(board, sim, use_parity=payload.get("parity", True))


@needs_node
@pytest.mark.parametrize("method", ["rejection", "weighted"])
def test_each_sampler_agrees_with_enumeration(method):
    boards = [{**p, "method": method, "samples": 50000} for p in small_boards()]
    zs = []
    for p, blood in zip(boards, analyze(boards)):
        expected, layouts = exact_probabilities(server.board_from(p))
        if not blood["remaining"]:
            continue
        assert blood["consistent"] == (layouts > 0)
        for want, got in zip(expected, blood["probs"]):
            if 0 < want < 1 - 1e-9:
                zs.append((got - want) / math.sqrt(want * (1 - want) / blood["ess"]))
            else:
                assert got == pytest.approx(want, abs=1e-9)
        if layouts:
            assert blood["total_layouts"] == pytest.approx(layouts, rel=0.1)
    assert len(zs) > 300
    assert max(map(abs, zs)) < Z_MAX and sum(z * z for z in zs) / len(zs) < MEAN_Z2_MAX


@needs_node
def test_weighted_sampling_is_unbiased_over_many_runs(sampled):
    # Real 10x10 positions with open hits, few enough layouts to enumerate.
    boards = [(p, python) for p, python, _ in sampled
              if python["exact"] and python["consistent"] and python["rec"]["mode"] == "target"
              and p["size"] >= 9 and python["samples"] > 50][:8]
    assert len(boards) >= 5
    answers = iter(analyze([{**p, "method": "weighted", "samples": 5000} for p, _ in boards for _ in range(RUNS)]))
    worst = squares = 0
    for _, truth in boards:
        runs = [next(answers)["probs"] for _ in range(RUNS)]
        for want, got in zip(truth["probs"], zip(*runs)):
            error = statistics.mean(got) - want
            spread = statistics.stdev(got) / math.sqrt(RUNS)
            if want in (0, 1) or spread < 1e-9:
                assert abs(error) < 1e-6
            elif min(want, 1 - want) * 5000 > 20:      # rarer squares are too skewed for a t test
                worst, squares = max(worst, abs(error) / spread), squares + 1
    print(f"{len(boards)} boards, {squares} squares: largest |t| {worst:.2f}")
    assert squares > 100 and worst < T_MAX


@needs_node
def test_sinking_a_ship_matches_python():
    rng = random.Random(7)
    calls = []
    for _ in range(400):
        size = rng.randint(2, 7)
        fleet = [["A", rng.randint(1, size)], ["B", rng.randint(1, size)], ["it's", rng.randint(1, size)]]
        calls.append({"size": size, "fleet": fleet, "sunk": rng.sample(["A", "B"], rng.randrange(2)),
                      "grid": [rng.choice([0, 1, 2, 2, 2, 3]) for _ in range(size * size)],
                      "ship": rng.choice(["A", "B", "it's", "nobody"]),
                      "last": rng.choice([None, *range(size * size), -1, size * size])})
    converted = 0
    for call, reply in zip(calls, run([["solver_sink", c] for c in calls])):
        try:
            expected = {"ok": True, "data": server.sink(call)}
            converted += bool(expected["data"]["converted"])
        except ValueError as exc:
            expected = {"ok": False, "data": {"error": str(exc)}}
        assert reply == expected
    assert converted > 30


@needs_node
def test_bad_requests_get_pythons_message():
    bad = [{"size": 0}, {"size": 27}, {"size": 4, "grid": [0]}, {"size": 2, "grid": [0, 0, 0, 9]},
           {"grid": 5}, {"fleet": 5}, {"fleet": [["A"]]}, {"fleet": [[" ", 2]]}, {"fleet": [["A", 11]]},
           {"fleet": [["A", 0]]}, {"fleet": [["A", 2], ["A", 3]]}, {"sunk": ["Nobody"]}, {"sunk": "Carrier"},
           {"sunk": ["Carrier", "Carrier"]}, {"size": 27, "grid": [0]}, {"fleet": [["\u00a0\u3000", 1]]},
           {"sunk": ["a\tb\n\x01\x7f\u00a0\u2028\\ it's"]}, {"sunk": ["it's \"x\""]}]
    for request, reply in zip(bad, run([["solver_analyze", b] for b in bad])):
        with pytest.raises(ValueError) as error:
            server.analyze(request)
        assert reply == {"ok": False, "data": {"error": str(error.value)}}


@needs_node
def test_names_survive_and_the_app_limits_hold():
    fleet = [['Ünï "q" \\ \n', 3], ["鯨", 2]]
    low, high = analyze([{"fleet": fleet, "samples": 1}, {"samples": 10**9, "size": 6,
                                                         "fleet": [["A", 2]], "method": "rejection"}])
    assert low["remaining"] == fleet and low["samples"] == 200
    assert high["samples"] == server.MAX_SAMPLES


def test_committed_wasm_matches_its_sources():
    # `python blood/build.py --check` also rebuilds it; this part needs no Blood compiler.
    spec = importlib.util.spec_from_file_location("blood_build", ROOT / "blood/build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    wasm = build.WASM.read_bytes()
    assert build.embedded() == wasm
    assert build.STAMP.read_text() == build.stamp(wasm)
