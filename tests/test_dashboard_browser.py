"""The dashboard in a real browser: which engine answers, and what happens when Blood breaks."""
import json
import os
import shutil
import subprocess
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

import server

CHROMIUM = next(filter(None, map(shutil.which, ("chromium", "chromium-browser", "google-chrome"))), None)


@pytest.mark.skipif(not (CHROMIUM and shutil.which("node")), reason="needs Node.js and Chromium")
def test_engine_choice_and_fallback(monkeypatch, tmp_path):
    monkeypatch.setenv("BATTLESHIP_GAME_HISTORY", str(tmp_path / "games.json"))
    web = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    try:
        done = subprocess.run(["node", str(Path(__file__).with_name("browser_check.mjs")), CHROMIUM,
                               f"http://127.0.0.1:{web.server_port}/", *filter(None, [os.environ.get("SHOTS")])],
                              capture_output=True, text=True, timeout=150)
    finally:
        web.shutdown()
        web.server_close()
    assert done.returncode == 0, done.stderr
    seen = json.loads(done.stdout)
    print(json.dumps(seen, indent=1))
    beta, failed = "Blood engine (beta)", "Python engine, because Blood failed: "
    assert seen["errors"] == []
    assert seen["start"]["status"].endswith(beta) and seen["start"]["best"] != "–"
    assert seen["sink"]["sunk"] == ["Destroyer"] and seen["sink"]["grid"] == [3, 3, 0]
    race = seen["sinkRace"]
    assert race["early"] == 0                                   # the square was marked mid-request
    assert race["squares"] == [3, 3, 1] and race["sunk"] == ["Destroyer"]
    assert race["undone"] == [2, 2, 1]
    assert race["newGame"]["sunk"] == [] and not race["newGame"]["marked"]
    assert "wasn't marked sunk" in race["newGame"]["message"]
    assert "Cruiser" in seen["sinkTrap"]["sunk"] and failed in seen["sinkTrap"]["message"]
    assert "500,000" in seen["busy"]["status"] and seen["busy"]["worst"] < 250    # the page kept running
    assert seen["busy"]["python"] == 0                                           # all of it on Blood
    assert "Python engine (Blood only runs the baseline" in seen["experimental"]["status"]
    assert failed in seen["trap"]["status"] and seen["trap"]["dropped"]
    assert seen["trap"]["best"] != "—"
    assert seen["recovered"]["status"].endswith(beta)
    assert "Blood" not in seen["python"]["status"]
    assert failed + "no WebAssembly here" in seen["unloadable"]["status"]
    assert not seen["unloadable"]["started"]
