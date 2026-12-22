// Drives Expenses in an isolated Docker stack through headless Chrome (raw CDP;
// needs Node >= 22 for the built-in WebSocket, and no npm packages).
//   node driver.mjs up | seed | smoke | run | py | logs | down
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "../../..");
const WEB = "http://localhost:15173";
const API = "http://localhost:18000";
const SHOTS = process.env.SHOTS ?? path.join(os.tmpdir(), "expenses-drive");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function compose(args, opts = {}) {
  const r = spawnSync(
    "docker",
    ["compose", "-f", path.join(HERE, "compose.yml"), "--project-directory", ROOT, ...args],
    { stdio: "inherit", ...opts }
  );
  if (r.error) throw r.error;
  if (r.status) throw new Error(`docker compose ${args[0]} exited ${r.status}`);
}

async function poll(what, fn, ms) {
  const end = Date.now() + ms;
  for (;;) {
    if (await Promise.resolve().then(fn).catch(() => false)) return;
    if (Date.now() > end) throw new Error(`timed out after ${ms}ms: ${what}`);
    await sleep(150);
  }
}

const seed = () =>
  compose(["exec", "-T", "backend", "python", "-"], {
    input: fs.readFileSync(path.join(HERE, "seed.py")),
    stdio: ["pipe", "inherit", "inherit"],
  });

async function up() {
  compose(["up", "-d", "--build"]);
  // Go through the Vite proxy: proves frontend, backend and encrypted DB at once.
  await poll("stack healthy (see `logs`)", async () => {
    const r = await fetch(`${WEB}/api/health`);
    return (await r.json()).database.encrypted;
  }, 90_000);
  seed();
  console.log(`ready: ${WEB} (API ${API}/docs)`);
}

function findChrome() {
  const found = [
    process.env.CHROME,
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    "/usr/bin/google-chrome", "/usr/bin/chromium",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  ].find((p) => p && fs.existsSync(p));
  if (!found) throw new Error("no Chrome/Edge found; set CHROME=/path/to/browser");
  return found;
}

// Runs in the page. `text` matches the innermost visible element; a CSS
// selector is used when the target starts with "css=".
const FIND = `(t) => {
  const vis = (e) => e.getClientRects().length > 0;
  if (t.startsWith("css=")) return [...document.querySelectorAll(t.slice(4))].find(vis);
  const own = (e) => (e.innerText ?? "").trim();
  const all = [...document.querySelectorAll("body *")].filter(vis);
  const clickable = all.filter((e) => e.matches("button,a"));
  return clickable.find((e) => own(e) === t) ?? all.filter((e) => own(e).includes(t)).at(-1);
}`;

async function openBrowser() {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "expenses-chrome-"));
  const proc = spawn(findChrome(), [
    "--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`,
    "--no-first-run", "--window-size=1280,900", "about:blank",
    ...(process.platform === "linux" ? ["--no-sandbox"] : []),
  ], { stdio: "ignore" });
  const portFile = path.join(profile, "DevToolsActivePort");
  await poll("Chrome start", () => fs.existsSync(portFile) && fs.statSync(portFile).size > 0, 20_000);
  const port = fs.readFileSync(portFile, "utf8").split("\n")[0].trim();
  let target;
  await poll("Chrome tab", async () => {
    const list = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
    return (target = list.find((t) => t.type === "page"));
  }, 10_000);
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = no; });

  let id = 0;
  const waiting = new Map();
  const errors = [];
  ws.onmessage = ({ data }) => {
    const m = JSON.parse(data);
    if (m.id) {
      const p = waiting.get(m.id);
      waiting.delete(m.id);
      return m.error ? p.no(new Error(m.error.message)) : p.ok(m.result);
    }
    const p = m.params;
    if (m.method === "Runtime.exceptionThrown")
      errors.push(p.exceptionDetails.exception?.description ?? p.exceptionDetails.text);
    if (m.method === "Runtime.consoleAPICalled" && p.type === "error")
      errors.push(p.args.map((a) => a.value ?? a.description).join(" "));
    if (m.method === "Network.responseReceived" && p.response.status >= 400 && !p.response.url.endsWith("/favicon.ico"))
      errors.push(`HTTP ${p.response.status} ${p.response.url}`);
  };
  const send = (method, params = {}) => new Promise((ok, no) => {
    waiting.set(++id, { ok, no });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const js = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails)
      throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text);
    return r.result.value;
  };
  for (const d of ["Page", "Runtime", "Network"]) await send(`${d}.enable`);

  const close = async () => {
    await send("Browser.close").catch(() => {});
    if (proc.exitCode === null)
      await Promise.race([new Promise((r) => proc.once("exit", r)), sleep(5000)]);
    // Chrome's children can hold the profile briefly on Windows.
    try { fs.rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 }); } catch {}
  };
  return { send, js, errors, close };
}

function commands({ send, js, errors }) {
  let width = 1280;
  const find = (t) => `(${FIND})(${JSON.stringify(t)})`;
  const wait = (t) => poll(`"${t}" visible`, () => js(`!!${find(t)}`), 15_000);
  const click = async (t) => {
    await wait(t);
    const [x, y] = await js(`(() => { const e = ${find(t)};
      e.scrollIntoView({ block: "center" });
      const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()`);
    for (const type of ["mousePressed", "mouseReleased"])
      await send("Input.dispatchMouseEvent", { type, x, y, button: "left", clickCount: 1 });
  };
  const split = (s) => {
    const i = s.indexOf(" => ");
    if (i < 0) throw new Error(`expected "<target> => <value>", got "${s}"`);
    return [s.slice(0, i).trim(), s.slice(i + 4)];
  };
  return {
    nav: async (p) => {
      // Via about:blank: going from /#a to /#b alone would not reload the page.
      await send("Page.navigate", { url: "about:blank" });
      await send("Page.navigate", { url: `${WEB}/${p}` });
      await wait("css=main h1");
    },
    viewport: async (w) => {
      width = Number(w) || 1280;
      await send("Emulation.setDeviceMetricsOverride", { width, height: 900, deviceScaleFactor: 1, mobile: width < 700 });
    },
    wait,
    gone: (t) => poll(`"${t}" gone`, async () => !(await js(`!!${find(t)}`)), 15_000),
    expect: (code) => poll(`js: ${code}`, () => js(code), 15_000),
    click,
    fill: async (s) => {
      const [t, v] = split(s);
      await click(t);
      await js(`${find(t)}.select?.()`);
      await send("Input.insertText", { text: v }); // real input, so React sees it
    },
    select: async (s) => {
      const [t, v] = split(s);
      await wait(t);
      await js(`(() => { const e = ${find(t)}, v = ${JSON.stringify(v)};
        const o = [...e.options].find((o) => o.text === v);
        if (!o) throw new Error("no option " + v);
        e.value = o.value; e.dispatchEvent(new Event("change", { bubbles: true })); })()`);
    },
    ss: async (name) => {
      // Grow the viewport first, then settle: resizing restarts Recharts'
      // 1.5s animation, so captureBeyondViewport alone yields empty charts.
      const height = Math.ceil(await js("document.documentElement.scrollHeight"));
      await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: width < 700 });
      await sleep(2200);
      const blank = await js(`[...document.querySelectorAll(".recharts-wrapper")]
        .filter((c) => !c.querySelector(".recharts-sector, .recharts-bar-rectangle path")).length`);
      const { data } = await send("Page.captureScreenshot");
      await send("Emulation.setDeviceMetricsOverride", { width, height: 900, deviceScaleFactor: 1, mobile: width < 700 });
      fs.mkdirSync(SHOTS, { recursive: true });
      const file = path.join(SHOTS, `${name || "shot"}.png`);
      fs.writeFileSync(file, Buffer.from(data, "base64"));
      console.log(`screenshot ${file}`);
      if (blank) throw new Error(`${blank} chart(s) not drawn in ${file}`);
    },
    text: async (t) => console.log(await js(`${find(t || "css=main")}?.innerText`)),
    eval: async (code) => console.log(JSON.stringify(await js(code))),
    errors: async () => {
      if (errors.length) throw new Error(`browser errors:\n${errors.join("\n")}`);
      console.log("no browser errors");
    },
  };
}

async function run(script) {
  const browser = await openBrowser();
  const cmds = commands(browser);
  try {
    for (const line of script.split(/\r?\n/).map((l) => l.trim())) {
      if (!line || line.startsWith("#")) continue;
      const [, name, arg] = line.match(/^(\S+)\s*(.*)$/);
      if (!Object.hasOwn(cmds, name)) throw new Error(`unknown command "${name}"`);
      console.log(`> ${line}`);
      try {
        await cmds[name](arg);
      } catch (e) {
        await cmds.ss("failure").catch(() => {});
        throw e;
      }
    }
  } finally {
    await browser.close();
  }
}

// One real flow: every view renders, manual entry works, a category correction
// is learned by the next entry, delete works, review clears, a budget saves, the
// phone layout doesn't overflow, and nothing errored in the browser.
const ADD = (amount) => `click Add transaction
fill css=dialog input[maxlength="256"] => Drive Cafe One
fill css=dialog input[type="number"] => ${amount}
click css=dialog button.btn-primary
wait MYR ${amount}`;
const FIRST = `document.querySelector('main li:has([aria-label="Edit Drive Cafe One"]) select').value`;
const SMOKE = `
nav
wait Where it went
ss overview
click Review
wait Mystery Kiosk
ss review
click css=[aria-label="Mystery Kiosk: looks right"]
gone Mystery Kiosk
nav #transactions
${ADD("12.34")}
select css=[aria-label="Category for Drive Cafe One"] => Travel
expect ${FIRST} === "Travel"
${ADD("5.67")}
expect ${FIRST} === "Travel"
ss transactions
click css=[aria-label="Edit Drive Cafe One"]
click css=dialog button[type="button"].text-danger
click Yes, delete it
gone css=dialog
expect document.querySelectorAll('[aria-label="Edit Drive Cafe One"]').length === 1
nav #plan
click Add budget
fill css=dialog input[type="number"] => 400
click css=dialog button.btn-primary
gone css=dialog
ss plan
nav #settings
wait Connect Gmail
ss settings
viewport 390
nav
expect document.documentElement.scrollWidth <= 390
ss phone-overview
nav #transactions
expect document.documentElement.scrollWidth <= 390
errors
`;

async function smoke() {
  seed();
  await run(SMOKE);
  const rows = await (await fetch(`${API}/api/transactions`)).json();
  const mine = rows.filter((r) => r.merchant === "Drive Cafe One");
  if (mine.length !== 1 || mine[0].category !== "Travel")
    throw new Error(`UI changes did not reach the API: ${JSON.stringify(mine)}`);
  for (const f of ["transactions.csv", "summary.pdf"]) {
    const r = await fetch(`${API}/api/export/${f}`);
    if (!r.ok) throw new Error(`export ${f}: HTTP ${r.status}`);
  }
  console.log("smoke OK");
}

const actions = {
  up, seed, smoke,
  run: () => run(fs.readFileSync(0, "utf8")),
  py: () => compose(["exec", "-T", "backend", "python", "-"]),
  logs: () => compose(["logs", "--tail=60"]),
  down: () => compose(["down", "-v"]),
};
const action = process.argv[2];
if (!Object.hasOwn(actions, action ?? "")) {
  console.error(`usage: node driver.mjs ${Object.keys(actions).join(" | ")}`);
  process.exit(2);
}
try {
  await actions[action]();
} catch (e) {
  console.error(`FAILED: ${e.message}`);
  process.exitCode = 1;
}
