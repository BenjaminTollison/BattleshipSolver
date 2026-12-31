// Runs the Blood engine that is embedded in dashboard.html, using the page's own worker code.
// stdin: a JSON list of [export name, request]. stdout: the JSON list of replies.
import fs from "node:fs";
import vm from "node:vm";

const page = fs.readFileSync(new URL("../dashboard.html", import.meta.url), "utf8");
const wasm = Buffer.from(page.match(/^const BLOOD_WASM = "(.*)";$/m)[1], "base64");
const source = page.slice(page.indexOf("function bloodWorker()"), page.indexOf("function startBlood()"));

let onReply;
const worker = vm.createContext({ postMessage: message => onReply(message),
                                  WebAssembly, TextEncoder, TextDecoder, performance });
vm.runInContext(`(${source})()`, worker);
const ask = data => new Promise(done => { onReply = done; worker.onmessage({ data }); });

const ready = await ask({ wasm });
if (!ready.ready) throw new Error(ready.failed);
const replies = [];
for (const [name, request] of JSON.parse(fs.readFileSync(0, "utf8"))) {
  const { reply, failed } = await ask({ id: 1, name, text: JSON.stringify(request) });
  if (failed) throw new Error(`${name} trapped: ${failed} on ${JSON.stringify(request)}`);
  replies.push(JSON.parse(reply));
}
process.stdout.write(JSON.stringify(replies));
