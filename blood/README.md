# Blood engine (beta)

The baseline solver from `engine.py`, written in [Blood](https://github.com/anomalyco/blood) and
compiled to WebAssembly. It runs inside `dashboard.html`, so it works offline on the desktop and
in the Android app.

**It is only available in the pre-release (beta) version.** The latest stable release, v1.2.0,
uses Python. Blood is an early pre-alpha language, and `engine.py` remains the reference: where
the two disagree, Blood is wrong.

| Path | What it is |
|---|---|
| `solver/` | The engine: board rules, samplers, recommendation, JSON replies, and its tests |
| `web/` | The functions the page calls |
| `solver.wasm` | The compiled engine; `dashboard.html` holds the same bytes |
| `solver.wasm.sources` | Hashes of the sources it was built from |
| `build.py` | Rebuilds it, or checks it with `--check` |

## Change it

You need Blood 0.0.28 (`workspace.blood` pins it), clang 16 or newer, and `wasm-ld`.

```bash
cd blood && blood check && blood test solver && cd ..
python blood/build.py             # rebuild, and put the result in dashboard.html
python blood/build.py --check     # do the committed files match the sources?
python -m pytest tests/test_blood_engine.py tests/test_dashboard_browser.py
```

`--check` compares bytes, so use the clang version named in `build.py`. The tests need Node.js,
and Chromium for the browser test.

## How it differs from engine.py

- It has its own random number generator, so sampled results agree within sampling error and not
  digit for digit. Exact enumeration gives identical numbers.
- Only the baseline strategy is here. The page uses Python for the others, for opponent learning
  and for saved games.
- If the engine fails to load or stops with an error, the page asks Python instead and says so
  under the heat map. After an error it starts a fresh copy of the engine.
