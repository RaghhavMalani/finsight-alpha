// Records the ~2½-minute FinSight Forge demo as an H.264 MP4 with Playwright.
//
//   node scripts/record-demo.mjs [--url https://finsight-alpha-web.vercel.app] [--out ../docs/demo]
//
// It drives the public Replay site through the seven-workspace tour. The captions are an overlay
// added for the recording only: they narrate what is on screen and are never part of the app.
// Every number shown comes from the app itself; the script does not inject data.
// Playwright records WebM; scripts/webm-to-mp4.mjs re-encodes it to H.264 MP4 in branded Chrome
// (LinkedIn does not accept WebM). Pass --keep-webm to keep the intermediate recording too.
import { createRequire } from "node:module";
import { mkdirSync, renameSync, rmSync } from "node:fs";
import { webmToMp4 } from "./webm-to-mp4.mjs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const arg = (name, fallback) => {
  const i = process.argv.indexOf(name);
  return i > 0 ? process.argv[i + 1] : fallback;
};
const base = arg("--url", "https://finsight-alpha-web.vercel.app").replace(/\/$/, "");
const outDir = resolve(arg("--out", fileURLToPath(new URL("../../docs/demo", import.meta.url))));
const size = { width: 1280, height: 720 };
const tmp = resolve(outDir, ".recording");
const stillsArg = arg("--stills", null);
const stills = stillsArg ? resolve(stillsArg) : null;
if (stills) mkdirSync(stills, { recursive: true });
let still = 0;
let first = 0; // seconds into the recording at the first caption; what comes before is loading
mkdirSync(tmp, { recursive: true });

// Real GPU when the machine has one (smoother WebGL in the recording), software GL otherwise.
const browser = await chromium.launch({
  args: process.env.DEMO_SOFTWARE_GL
    ? ["--enable-unsafe-swiftshader", "--use-angle=swiftshader"]
    : [
        "--enable-unsafe-swiftshader",
        "--ignore-gpu-blocklist",
        "--use-angle=d3d11",
        "--enable-gpu",
      ],
});
const context = await browser.newContext({
  viewport: size,
  recordVideo: { dir: tmp, size },
  colorScheme: "dark",
});
const page = await context.newPage();
const started = Date.now();
const log = (s) => console.log(`${((Date.now() - started) / 1000).toFixed(1).padStart(6)}s  ${s}`);

/** Shows a narration caption at the bottom of the frame for `ms`. */
async function say(text, ms, at = "bottom") {
  await page.evaluate(
    ([t, where]) => {
      let el = document.getElementById("__demo_caption");
      if (!el) {
        el = document.createElement("div");
        el.id = "__demo_caption";
        el.setAttribute("aria-hidden", "true");
        Object.assign(el.style, {
          position: "fixed",
          left: "50%",
          bottom: "28px",
          transform: "translateX(-50%)",
          maxWidth: "980px",
          padding: "10px 18px",
          background: "rgba(5,8,12,0.92)",
          border: "1px solid rgba(240,169,41,0.55)",
          borderLeft: "3px solid #f0a929",
          color: "#e7eaec",
          font: "500 17px/1.45 Inter, system-ui, sans-serif",
          zIndex: "2147483647",
          pointerEvents: "none",
          textAlign: "center",
        });
        document.body.appendChild(el);
      }
      el.textContent = t;
      el.style.top = where === "top" ? "238px" : "auto";
      el.style.bottom = where === "top" ? "auto" : "28px";
    },
    [text, at],
  );
  log(text);
  first ||= (Date.now() - started) / 1000;
  // Optional stills for reviewing the cut without a video decoder.
  if (stills) {
    await page.waitForTimeout(Math.min(1500, ms));
    await page.screenshot({ path: resolve(stills, `${String(++still).padStart(2, "0")}.png`) });
    await page.waitForTimeout(Math.max(0, ms - 1500));
  } else await page.waitForTimeout(ms);
}
async function go(path, ready) {
  await page.goto(base + path, { waitUntil: "networkidle", timeout: 60000 });
  if (ready) await page.locator(ready).first().waitFor({ timeout: 30000 });
  await page.waitForTimeout(1200);
}
async function openOrigin(locator) {
  await locator.scrollIntoViewIfNeeded();
  await locator.focus();
  await page.keyboard.press("Enter");
  await page.locator("[data-origin-popover]").waitFor({ timeout: 10000 });
}
async function closeOrigin() {
  await page.keyboard.press("Escape");
  await page
    .locator("[data-origin-popover]")
    .waitFor({ state: "hidden" })
    .catch(() => {});
}

try {
  // 1. F1 Command.
  await go("/", ".cmd");
  await say(
    "FinSight Forge: an evidence-first research terminal. A plausible answer is not a result until code can reproduce it.",
    6500,
  );
  await say(
    "This public demo replays checked, hash-verified artifacts. No live feeds, no backend, nothing is executed.",
    6500,
  );
  await say(
    "Seven workspaces along the top. F1 Command says it plainly: live data is local only; this public build replays.",
    6000,
  );

  // 2. F2 Research.
  await go("/research", '[data-node-id="R:US:PRIMARY"]');
  await say(
    "F2 Research: a sealed study replayed as an evidence graph. Each trial's distance from the hypothesis is its t-statistic.",
    8000,
  );
  await page.locator('[data-node-id="R:US:PRIMARY"]').focus();
  await page.keyboard.press("Enter");
  await page.locator('[data-hud="R:US:PRIMARY"]').waitFor();
  await say(
    "Every state comes from a sealed field or a preregistered rule, shown with its inputs.",
    6500,
  );
  await openOrigin(page.locator('[data-hud] [data-prov="num"]').first());
  await say(
    "Click any number: it names the sealed file, the JSON pointer and the SHA-256 it was read from.",
    7000,
  );
  await closeOrigin();
  await page.keyboard.press("Escape");

  // 3. F5 Dynamics: the D0.5 theory tournament, read first.
  await go("/dynamics?program=theory-tournament&milestone=d0.5", '[data-testid="d05-read-first"]');
  await page.locator("[data-d05-root]").evaluate((el) => el.scrollIntoView({ block: "start" }));
  await say(
    "Alt 5 Dynamics, D0.5: a frozen theory tournament between market-dynamics models. Every verdict is labelled exploratory.",
    7000,
  );
  await page
    .locator('[data-testid="d05-near-threshold"][data-near="true"]')
    .scrollIntoViewIfNeeded();
  await say(
    "Read first, above the verdicts: the US result clears its threshold by a hair, and its replication disagrees.",
    8000,
  );
  await page.locator('[data-testid="d05-scoreboard"]').first().scrollIntoViewIfNeeded();
  await say(
    "The scoreboard reads only the frozen D0.5 artifact. Each value names the file and pointer it came from.",
    7000,
  );
  // The physics lab sits behind the D0.5 view tabs.
  const tab = page.getByRole("tab", { name: "Potential landscape", exact: true });
  if (await tab.count()) {
    await tab.scrollIntoViewIfNeeded();
    await tab.click();
    await page.waitForTimeout(1500);
  }
  const lab = page.locator('[data-testid="d05-landscape"], [data-testid="d05-fokker"]').first();
  if (await lab.count()) {
    await lab.scrollIntoViewIfNeeded();
    await say(
      "The physics lab draws only computed output from the same artifact; nothing is illustrative.",
      7000,
    );
  }

  // 4. F3 Global Eye.
  await go("/globe", "[data-geo-propagation]");
  await say(
    "F3 Global Eye: events propagate through a knowledge graph where every edge cites its source.",
    6500,
  );
  const scenario = page.locator('[data-geo-scenario="scenario:taiwan-m6.8"]');
  if (await scenario.count()) {
    await scenario.focus();
    await page.keyboard.press("Enter");
    await say(
      "A labelled hypothetical: an M6.8 quake in eastern Taiwan reaches TSM, NVDA, AMD and AAPL through cited edges.",
      8500,
    );
  }
  const choice = page.locator("[data-geo-choice]");
  if (await choice.count()) {
    const javaSea = await choice
      .locator("option")
      // The M6.5 of 2026-09-11 in the Java Sea; the picker labels it by the USGS place name.
      .evaluateAll(
        (os) =>
          os.find((o) => /M6\.5 · 2026-09-11 .*Teluknaga/i.test(o.textContent ?? ""))?.value ??
          null,
      );
    if (javaSea) {
      await choice.selectOption(javaSea);
      const atTime = page.getByRole("radio", { name: "At event time", exact: true });
      if (await atTime.count()) {
        await atTime.focus();
        await page.keyboard.press("Enter");
      }
      await say(
        "A recorded quake at event time, using only what was known then: M6.5 near Teluknaga, Indonesia reaches 7203 (Toyota).",
        8000,
        "top",
      );
    }
  }

  // 5. F6 Markets.
  await go("/markets", 'button[data-num][data-origin-kind="replay"]');
  await say(
    "F6 Markets, here US-MKT. Click a value and it names the checked Replay artifact it came from.",
    5500,
  );
  await openOrigin(
    page
      .locator('button[data-num][data-origin-kind="replay"]:not([data-src$="manifest.json"])')
      .first(),
  );
  await say(
    "Replay values say so: the artifact and the digest the Replay manifest names. Never called a seal.",
    7000,
  );
  await closeOrigin();

  // 6. Alt 7 Risk.
  await go("/risk", '[data-testid="risk-issue-select"]');
  await say(
    "Alt 7 Risk: checks over feeds and artifacts. Coverage is reported as partial, and no unmeasured check is assumed clear.",
    6000,
  );
  await page.locator('[data-testid="risk-issue-select"]').first().click();
  await page.waitForTimeout(800);
  await say("Missing data reads 'unavailable', never zero.", 5000);

  // 7. F4 Forge.
  await go("/runs");
  await say("F4 Forge: recorded coding-agent runs, each with its verifier grade.", 6500);
  await say("Code, verifiers and sealed evidence: github.com/RaghhavMalani/finsight-alpha", 6000);
  // Only a tour that reached its end replaces the published video.
  await context.close();
  const webm = resolve(outDir, "finsight-forge-demo.webm");
  renameSync(await page.video().path(), webm);
  const mp4 = resolve(outDir, "finsight-forge-demo.mp4");
  log("re-encoding to H.264 MP4 (real time)");
  const out = await webmToMp4(webm, mp4, first);
  log(`saved ${mp4}: ${JSON.stringify(out)}`);
  if (!process.argv.includes("--keep-webm")) rmSync(webm, { force: true });
} finally {
  await browser.close();
  try {
    rmSync(tmp, { recursive: true, force: true, maxRetries: 5, retryDelay: 400 });
  } catch (e) {
    log(`could not remove ${tmp}: ${e.message}`); // never hide the tour's own error
  }
}
