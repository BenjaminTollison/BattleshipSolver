"""
Python engine against the Blood engine: time to simulate and recommend a move.

    python benchmarks/benchmark_blood.py run empty      # one board at a time: empty, midgame,
    python benchmarks/benchmark_blood.py run midgame    # one_hit, two_hits
    python benchmarks/benchmark_blood.py chart          # redraw the README graph from the results

Both engines run on one thread, on the same CPU cores, one after the other. Python is timed
around engine.simulate + engine.recommend, after a warm-up that builds its tables. Blood is timed as shipped: the WebAssembly inside
dashboard.html, in a Worker in headless Chromium, from request to parsed reply, after a warm-up
that lets the browser optimize it. The app gives a simulation 8 seconds and allows 500,000 samples; the benchmark raises both limits, for
both engines alike, and refuses to record a run that fell short of its sample count.

Needs Chromium. Results go to benchmarks/results/blood_vs_python.json.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import engine as e  # noqa: E402

RESULTS = ROOT / "benchmarks/results/blood_vs_python.json"
CHART = ROOT / "docs/images"
SAMPLES = 1_000_000                  # the graph
DEFAULT_SAMPLES = 20_000             # the app's default: raw results only
TIME_LIMIT = 600.0                   # seconds
MIDGAME = ["A1", "C3", "E5", "G7", "I9", "B6", "D8", "F2", "H4", "J6", "A9", "C7", "E1", "G3", "I5"]
BOARDS = {
    "empty": ("Empty board", [], [], []),
    "midgame": ("Midgame, hunting", [], MIDGAME, ["J9", "J10"]),
    "one_hit": ("One open hit", ["E5"], ["E6"], []),
    "two_hits": ("Two open hits", ["E5", "E6"], ["E7", "D5"], []),
}


def request(board):
    _, hits, misses, destroyer = BOARDS[board]
    grid = [e.UNKNOWN] * 100
    for state, squares in ((e.HIT, hits), (e.MISS, misses), (e.SUNK, destroyer)):
        for name in squares:
            r, c = e.parse_coord(name)
            grid[r * 10 + c] = state
    return {"size": 10, "grid": grid, "fleet": e.DEFAULT_FLEET,
            "sunk": ["Destroyer"] if destroyer else []}


def time_python(board, samples, runs):
    req = request(board)
    b = e.Board(grid=req["grid"], fleet=req["fleet"], sunk_ships=req["sunk"])
    e.recommend(b, e.simulate(b, 2000, seed=0))      # warm up: builds the placement tables
    out = []
    for seed in range(1, runs + 1):
        start = time.perf_counter()
        sim = e.simulate(b, samples, seed=seed, time_limit=TIME_LIMIT)
        rec = e.recommend(b, sim)
        out.append({"seconds": time.perf_counter() - start, "samples": sim.samples, "method": sim.method,
                    "attempts": sim.attempts, "best": rec["best_name"], "p": rec["ranked"][0]["p"]})
        print(f"  Python {samples:,}: {out[-1]['seconds']:.3f} s  {sim.method}  {rec['best_name']}", flush=True)
    return out


PAGE = """<!doctype html><script>
const worker = new Worker(URL.createObjectURL(new Blob([`onmessage = async ({ data: { wasm, jobs, limit } }) => {
  const engine = (await WebAssembly.instantiate(wasm, { env: { now_ms: () => performance.now() } })).instance.exports;
  if (engine.__wasm_call_ctors) engine.__wasm_call_ctors();
  const call = job => {
    const input = new TextEncoder().encode(JSON.stringify(job)), room = 65536;
    const at = engine.blood_alloc(input.length, 16) >>> 0, out = engine.blood_alloc(room, 16) >>> 0;
    new Uint8Array(engine.memory.buffer, at, input.length).set(input);
    const n = Number(engine.solver_analyze_limits(at, input.length, job.samples, limit, out, room));
    const reply = JSON.parse(new TextDecoder().decode(new Uint8Array(engine.memory.buffer, out, n)));
    engine.blood_free(at, input.length); engine.blood_free(out, room);
    return reply;
  };
  for (let i = 0; i < 20; i++) call({ ...jobs[0], samples: 20000 });   // warm up: V8 compiles hot wasm twice
  postMessage(jobs.map(job => {
    const start = performance.now(), reply = call(job), seconds = (performance.now() - start) / 1000;
    if (!reply.ok) throw new Error(reply.data.error);
    const d = reply.data;
    return { seconds, samples: d.samples, method: d.method, attempts: d.attempts, best: d.rec.best_name, p: d.rec.ranked[0].p };
  }));
}`])));
const done = body => fetch("/done", { method: "POST", body: JSON.stringify(body) });
worker.onmessage = ({ data }) => done({ runs: data, browser: navigator.userAgent, isolated: crossOriginIsolated });
worker.onerror = e => done({ error: e.message });
(async () => worker.postMessage({ wasm: await (await fetch("/wasm")).arrayBuffer(), ...await (await fetch("/jobs")).json() }))();
</script>"""


def time_blood(board, plan):
    """plan: [(samples, runs)]. Returns {samples: runs} from one browser session."""
    import base64
    page = (ROOT / "dashboard.html").read_text(encoding="utf-8")
    wasm = base64.b64decode(re.search(r'^const BLOOD_WASM = "(.+)";$', page, re.M).group(1))
    jobs = [{**request(board), "samples": n, "seed": seed} for n, runs in plan for seed in range(1, runs + 1)]
    replies = {"/": ("text/html", PAGE.encode()), "/wasm": ("application/wasm", wasm),
               "/jobs": ("application/json", json.dumps({"jobs": jobs, "limit": TIME_LIMIT * 1000}).encode())}
    answer, finished = {}, threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            kind, body = replies.get(self.path, ("text/plain", b""))
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", kind)
            # An isolated page gets a finer clock: 5 microseconds instead of 100.
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            answer.update(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(204)
            self.end_headers()
            finished.set()

    chromium = next(filter(None, map(shutil.which, ("chromium", "chromium-browser", "google-chrome"))), None)
    if not chromium:
        sys.exit("The Blood side needs Chromium.")
    web = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        browser = subprocess.Popen([chromium, "--headless=new", f"--user-data-dir={profile}", "--no-first-run",
                                    "--disable-gpu", "--disable-background-timer-throttling",
                                    "--disable-renderer-backgrounding", f"http://127.0.0.1:{web.server_port}/"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            if not finished.wait(600):
                sys.exit("Chromium didn't answer.")
        finally:
            browser.terminate()
            browser.wait()
            web.shutdown()
    if "error" in answer:
        sys.exit(f"Blood failed: {answer['error']}")
    version = subprocess.run([chromium, "--version"], capture_output=True, text=True).stdout.strip()
    out, runs = {}, iter(answer["runs"])
    for n, count in plan:
        out[n] = [next(runs) for _ in range(count)]
        times = [r["seconds"] for r in out[n]]
        print(f"  Blood {n:,}: median {statistics.median(times):.4f} s of {count}  {out[n][0]['method']}  "
              f"{out[n][0]['best']}", flush=True)
    return out, version


def pin_to_fast_cores():
    """On CPUs with fast and slow cores, keeps both engines on the fast ones."""
    try:
        text = Path("/sys/devices/cpu_core/cpus").read_text().strip()
        cores = {c for part in text.split(",") for c in range(int(part.split("-")[0]), int(part.split("-")[-1]) + 1)}
        os.sched_setaffinity(0, cores)
        return f"performance cores only (CPUs {text})"
    except (OSError, AttributeError):
        return "all cores"


def cpu_name():
    try:
        return re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text()).group(1)
    except (OSError, AttributeError):
        return platform.processor()


def run(board, python_runs, blood_runs):
    print(BOARDS[board][0])
    cores = pin_to_fast_cores()
    load = os.getloadavg()[0]
    plan = [(DEFAULT_SAMPLES, 30), (SAMPLES, blood_runs)]
    blood, browser = time_blood(board, plan)
    python = {DEFAULT_SAMPLES: time_python(board, DEFAULT_SAMPLES, 10),
              SAMPLES: time_python(board, SAMPLES, python_runs)}
    for n in (DEFAULT_SAMPLES, SAMPLES):
        for r in python[n] + blood[n]:
            if r["samples"] != n:
                sys.exit(f"A run got {r['samples']:,} samples instead of {n:,}; not recorded.")
        if len({r["method"] for r in python[n] + blood[n]}) != 1:
            sys.exit(f"The engines used different methods at {n:,} samples; not recorded.")
    data = json.loads(RESULTS.read_text()) if RESULTS.exists() else {"boards": {}}
    data["boards"][board] = {
        "name": BOARDS[board][0], "date": date.today().isoformat(), "load_average_at_start": round(load, 2),
        "cpu": cpu_name(), "cores": cores, "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(), "browser": browser, "blood": "0.0.28",
        "wasm_sha256": hashlib.sha256((ROOT / "blood/solver.wasm").read_bytes()).hexdigest(),
        "time_limit_seconds": TIME_LIMIT,
        "runs": {str(n): {"python": python[n], "blood": blood[n]} for n in (DEFAULT_SAMPLES, SAMPLES)}}
    data["boards"] = {k: data["boards"][k] for k in BOARDS if k in data["boards"]}
    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(json.dumps(data, indent=1) + "\n")


def summary(data, samples):
    """[(name, method, {engine: (median, fastest, slowest, runs)})]"""
    rows = []
    for b in data["boards"].values():
        runs = b["runs"][str(samples)]
        stats = {}
        for name in ("python", "blood"):
            t = [r["seconds"] for r in runs[name]]
            stats[name] = (statistics.median(t), min(t), max(t), len(t))
        rows.append((b["name"], runs["python"][0]["method"], stats))
    return rows


def table(data, samples):
    digits = 1 if samples == SAMPLES else 3
    lines = [f"| Board | Python 3.14 | Blood (beta) | Python / Blood |", "|---|---:|---:|---:|"]
    for name, _, s in summary(data, samples):
        cell = [f"{s[k][0]:.{digits + (k == 'blood')}f} s ({s[k][1]:.{digits + (k == 'blood')}f}–"
                f"{s[k][2]:.{digits + (k == 'blood')}f}, {s[k][3]} runs)" for k in ("python", "blood")]
        lines.append(f"| {name} | {cell[0]} | {cell[1]} | {s['python'][0] / s['blood'][0]:.0f}× |")
    return "\n".join(lines)


THEMES = {"light": {"surface": "#ffffff", "ink": "#191919", "muted": "#666666", "grid": "#e4e4e4",
                    "python": "#257de0", "blood": "#f47230"},
          "dark": {"surface": "#0d1117", "ink": "#efefef", "muted": "#9c9c9c", "grid": "#2b3138",
                   "python": "#338ced", "blood": "#e76624"}}


def draw(rows, theme):
    c, left, right, top, group, bar = THEMES[theme], 150, 70, 92, 62, 18
    width, plot = 760, 760 - left - right
    longest = max(s["python"][0] for _, _, s in rows)
    step = next(k for k in (0.5, 1, 2, 5, 10, 20, 50, 100, 200) if longest / k <= 6)
    end = step * -(-longest // step)
    bottom = top + group * len(rows)
    height = bottom + 62
    x = lambda v: left + plot * v / end                                        # noqa: E731
    font = "font-family=\"-apple-system,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif\""
    text = lambda px, py, s, ink="ink", size=13, more="": (                     # noqa: E731
        f'<text x="{px:.1f}" y="{py:.1f}" fill="{c[ink]}" font-size="{size}" {more}>{s}</text>')
    alt = "; ".join(f"{n}: Python {s['python'][0]:.1f} s, Blood {s['blood'][0]:.2f} s" for n, _, s in rows)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
           f'height="{height}" role="img" {font}>',
           f"<title>Seconds for {SAMPLES:,} simulations and a recommended move. {alt}</title>",
           f'<rect width="{width}" height="{height}" fill="{c["surface"]}"/>',
           text(16, 28, f"Time for {SAMPLES:,} simulations and the recommended move", size=16,
                more='font-weight="600"'),
           text(16, 48, "Median, in seconds. Shorter is faster. Blood is only in the pre-release (beta).", "muted")]
    for k, (key, label) in enumerate((("python", "Python 3.14"), ("blood", "Blood (beta), WebAssembly"))):
        out.append(f'<rect x="{left + 130 * k}" y="62" width="12" height="12" rx="3" fill="{c[key]}"/>')
        out.append(text(left + 130 * k + 18, 72.5, label))
    v = 0
    while v <= end + 1e-9:
        out.append(f'<line x1="{x(v):.1f}" x2="{x(v):.1f}" y1="{top}" y2="{bottom}" stroke="{c["grid"]}"/>')
        out.append(text(x(v), bottom + 18, f"{v:g}", "muted", 12, 'text-anchor="middle"'))
        v += step
    out.append(text(left + plot / 2, bottom + 42, "Seconds (linear scale)", "muted", 12, 'text-anchor="middle"'))
    for k, (name, _, s) in enumerate(rows):
        y = top + group * k + (group - 2 * bar - 2) / 2
        out.append(text(left - 12, y + bar + 5, name, more='text-anchor="end"'))
        for j, key in enumerate(("python", "blood")):
            w, by, value = x(s[key][0]) - left, y + j * (bar + 2), s[key][0]
            r = min(4, w)
            out.append(f'<path d="M{left} {by}h{w - r:.1f}a{r} {r} 0 0 1 {r} {r}v{bar - 2 * r}a{r} {r} 0 0 1 -{r} {r}'
                       f'h-{w - r:.1f}z" fill="{c[key]}"/>')
            out.append(text(left + w + 7, by + 13.5, f"{value:.1f} s" if key == "python" else f"{value:.2f} s",
                            more='font-weight="600"'))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def chart():
    data = json.loads(RESULTS.read_text())
    rows = summary(data, SAMPLES)
    if len(rows) != len(BOARDS):
        sys.exit("Run every board first.")
    CHART.mkdir(parents=True, exist_ok=True)
    for theme in THEMES:
        (CHART / f"blood_vs_python_{theme}.svg").write_text(draw(rows, theme), encoding="utf-8")
    for n in (SAMPLES, DEFAULT_SAMPLES):
        print(f"\n{n:,} simulations, method {', '.join(sorted({m for _, m, _ in summary(data, n)}))}\n\n{table(data, n)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    one = sub.add_parser("run", help="time one board and record the result")
    one.add_argument("board", choices=BOARDS)
    one.add_argument("--python-runs", type=int, default=3)
    one.add_argument("--blood-runs", type=int, default=15)
    sub.add_parser("chart", help="draw the graph from the recorded results")
    args = ap.parse_args()
    chart() if args.command == "chart" else run(args.board, args.python_runs, args.blood_runs)
