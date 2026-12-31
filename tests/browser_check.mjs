// Drives the real dashboard in headless Chromium and prints what happened as JSON.
// usage: node tests/browser_check.mjs <chromium> <dashboard url> [screenshot folder]
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const [, , chromium, url, shots] = process.argv;
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "solver-browser-"));
const browser = spawn(chromium, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`,
  "--no-first-run", "--disable-gpu",
  "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--window-size=1400,1000", "about:blank"], { stdio: "ignore" });
const out = {};
const pause = ms => new Promise(done => setTimeout(done, ms));

async function main() {
  const portFile = path.join(profile, "DevToolsActivePort");
  for (let i = 0; !fs.existsSync(portFile) || !fs.readFileSync(portFile, "utf8").includes("\n"); i++) {
    if (i > 100) throw new Error("Chromium didn't start");
    await pause(100);
  }
  const port = fs.readFileSync(portFile, "utf8").split("\n")[0];
  const target = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(t => t.type === "page");
  const socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise(done => socket.onopen = done);
  let last = 0;
  const waiting = {}, errors = [];
  socket.onmessage = ({ data }) => {
    const m = JSON.parse(data);
    if (m.id) waiting[m.id](m);
    if (m.method === "Runtime.exceptionThrown") errors.push(m.params.exceptionDetails.text);
  };
  const send = (method, params = {}) => new Promise(done => {
    waiting[++last] = done;
    socket.send(JSON.stringify({ id: last, method, params }));
  });
  const page = async code => {
    const { result } = await send("Runtime.evaluate", { expression: `(async () => { ${code} })()`,
                                                        awaitPromise: true, returnByValue: true });
    if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails));
    return result.result.value;
  };
  const shot = async name => shots && fs.writeFileSync(path.join(shots, name + ".png"),
    Buffer.from((await send("Page.captureScreenshot")).result.data, "base64"));
  await send("Runtime.enable");
  await send("Page.enable");
  await send("Page.navigate", { url });
  await pause(500);
  // Count requests to the Python engine, and wait for an analysis to finish.
  const helpers = `
    if (!window.pythonCalls) { window.pythonCalls = []; const f = window.fetch;
      window.fetch = (p, o) => { pythonCalls.push(p); return f(p, o); }; }
    const settle = async () => { for (let i = 0; i < 600; i++) { await new Promise(r => setTimeout(r, 50));
      if (!busy && !pending) return; } throw new Error("analysis never finished"); };
    const look = () => ({ status: $("status").textContent, best: $("rec-name").textContent,
      python: pythonCalls.filter(p => /analyze|sink/.test(p)).length });
    const choose = async (id, value) => { $(id).value = value; $(id).onchange(); await settle(); };`;
  const run = code => page(helpers + code);

  out.start = await run(`await settle(); return look();`);
  await shot("blood");
  out.sink = await run(`S.grid[0] = S.grid[1] = 2; S.lastHit = 1; await sinkShip("Destroyer"); await settle();
    return { ...look(), grid: S.grid.slice(0, 3), sunk: S.sunk };`);
  // A long analysis holds the sink request back, so the player can mark squares before its answer.
  out.sinkRace = await run(`$("samples").value = "500000"; S = freshState(10); changed();
    setCell(0, 2); setCell(1, 2); changed();
    const sinking = sinkShip("Destroyer"); await new Promise(r => setTimeout(r, 30));
    const early = S.sunk.length; setCell(55, 1); changed();
    await sinking; await settle();
    const kept = { early, squares: [S.grid[0], S.grid[1], S.grid[55]], sunk: S.sunk };
    undo(); kept.undone = [S.grid[0], S.grid[1], S.grid[55]];
    analyze(); const late = sinkShip("Destroyer"); $("newgame").onclick(); await late; await settle();
    kept.newGame = { sunk: S.sunk, marked: S.grid.some(Boolean), message: $("cmd-msg").textContent };
    $("samples").value = "20000"; return kept;`);
  out.busy = await run(`let worst = 0, was = performance.now();
    const beat = setInterval(() => { const now = performance.now(); worst = Math.max(worst, now - was); was = now; }, 5);
    await choose("samples", "500000"); clearInterval(beat); const seen = look();
    await choose("samples", "20000"); return { ...seen, worst };`);
  out.experimental = await run(`await choose("strategy", "adaptive_parity"); const seen = look();
    await choose("strategy", "control"); return seen;`);
  // A real trap: Blood stops when it's given a null buffer.
  out.trap = await run(`const real = bloodWorker, before = pythonCalls.length;
    blood.worker.terminate(); blood = null;
    bloodWorker = eval("(" + String(real).replace("engine[name](at,", "engine[name](0,") + ")");
    analyze(); await settle(); const seen = look(); bloodWorker = real; return { ...seen, before, dropped: blood === null };`);
  out.sinkTrap = await run(`const real = bloodWorker; if (blood) blood.worker.terminate(); blood = null;
    bloodWorker = eval("(" + String(real).replace("engine[name](at,", "engine[name](0,") + ")");
    const sinking = sinkShip("Cruiser"); await Promise.resolve(); bloodWorker = real; await sinking; await settle();
    return { message: $("cmd-msg").textContent, sunk: S.sunk };`);
  await shot("trap");
  out.recovered = await run(`analyze(); await settle(); return look();`);
  out.python = await run(`await choose("engine", "python"); const seen = look(); return seen;`);
  // A browser that can't load the engine stays on Python without trying again.
  out.unloadable = await run(`const real = bloodWorker; blood.worker.terminate(); blood = null;
    bloodWorker = function bloodWorker() { onmessage = () => postMessage({ failed: "no WebAssembly here" }); };
    await choose("engine", "blood"); bloodWorker = real; analyze(); await settle();
    return { ...look(), started: blood !== null };`);
  out.errors = errors;
  console.log(JSON.stringify(out));
}
main().then(() => 0, e => { console.error(e, JSON.stringify(out)); return 1; }).then(async code => {
  const gone = new Promise(done => browser.on("exit", done));
  browser.kill();
  await gone;
  fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5 });
  process.exit(code);
});
