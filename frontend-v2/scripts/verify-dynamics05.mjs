// Usage: node scripts/verify-dynamics05.mjs [--url http://127.0.0.1:4174] [--screenshots]
// U6 stage 3 (F5 D0.5 Theory Tournament lab): independent checks of the D0.5 scoreboard and the
// five physics views. This checker does not import the dynamics05 code. It reads the pinned export
// itself (file and SHA-256 from src/dynamics05/d05-pin.generated.ts), recomputes what the views
// must say from the raw fitted parameters, and then compares every rendered value with the export.
//
// Static stage (always):
//   - the export bytes hash to the pin, and the file name is their content address;
//   - recomputation from raw parameters: Holm adjustments, MCS membership, Hawkes n, cascade size,
//     stationary rate, half-life, kernel and offspring; the OU transition and stationary densities;
//     the potentials; the SINDy fixed points, their stability and the sweep statement; the delay
//     embedding's lag structure;
//   - honesty invariants: EXPLORATORY, claim flags false, cross edges "not estimated", decay not
//     identified at the estimator's lower bound, ACTIVE publish_derived licences;
//   - sabotage: a tampered copy (re-hashed) fails the recomputation.
// Browser stage (--url): Chromium against a preview build, at 1440 and 390 px:
//   - every <Num>/<Src> value inside the D0.5 root names the pinned export and SHA-256, its pointer
//     resolves in the export, and its display is a correct rounding of the value there;
//   - the spec's named checks against the recomputation (scoreboard, OU moments at every slider
//     step, cascade size, fixed points and stability, banner, cross edges, decay flag);
//   - tabs (keyboard, ?view= deep link, reload, invalid view), table alternatives, reduced motion
//     (slider only) and motion allowed (play), no horizontal scroll, text >= 11 px (SVG via CTM);
//   - initial JS of /dynamics <= 260 KB gzip, three.js absent from it, and loaded by the 3D view;
//   - sabotage: a tampered export re-pinned into the served chunk must fail the comparison, and a
//     tampered export without the re-pin must render UNAVAILABLE.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";

const sha256 = (b) => createHash("sha256").update(b).digest("hex");
const pinText = readFileSync(
  new URL("../src/dynamics05/d05-pin.generated.ts", import.meta.url),
  "utf8",
);
const PIN = {
  file: /file:\s*"(d05-view\.[0-9a-f]{16}\.json)"/.exec(pinText)[1],
  sha256: /sha256:\s*"([0-9a-f]{64})"/.exec(pinText)[1],
  maxBytes: Number(/maxBytes:\s*(\d+)/.exec(pinText)[1]),
};
const exportBytes = readFileSync(new URL(`../src/dynamics05/data/${PIN.file}`, import.meta.url));
assert.equal(sha256(exportBytes), PIN.sha256, "the export does not hash to its pin");
assert.ok(PIN.file.includes(PIN.sha256.slice(0, 16)), "the export name is not its content address");
assert.ok(exportBytes.length <= PIN.maxBytes, "the export is over its size limit");
const VIEW = JSON.parse(exportBytes);
const SERIES = VIEW.series_order;
const BUDGET_BYTES = 260_000; // 260 KB gzip, decimal (the stricter reading of the spec's "KB")
const LOWER_BOUND_BETA = Math.exp(-2.3); // src/dynamics/hawkes_identifiability.py log-beta box

// ------------------------------------------------------------------------- independent math
const near = (a, b, rel = 1e-8, abs = 1e-12) =>
  Number.isFinite(a) &&
  Number.isFinite(b) &&
  Math.abs(a - b) <= abs + rel * Math.max(Math.abs(a), Math.abs(b));
const pdf = (x, m, v) => Math.exp(-((x - m) ** 2) / (2 * v)) / Math.sqrt(2 * Math.PI * v);
/** Holm step-down adjustment of a family of p-values (order preserved). */
function holm(ps) {
  const idx = ps.map((p, i) => [p, i]).sort((a, b) => a[0] - b[0]);
  const out = new Array(ps.length);
  let run = 0;
  idx.forEach(([p, i], k) => {
    run = Math.max(run, Math.min(1, (ps.length - k) * p));
    out[i] = run;
  });
  return out;
}
/** Real roots of a polynomial given low-to-high coefficients (Durand–Kerner on the monic form). */
function realRoots(coef) {
  const g = [...coef];
  while (g.length > 1 && g.at(-1) === 0) g.pop();
  const n = g.length - 1;
  if (n < 1) return [];
  if (n === 1) return [-g[0] / g[1]];
  if (n === 2) {
    const [c, b, a] = g;
    const d = b * b - 4 * a * c;
    if (d < 0) return [];
    const q = -0.5 * (b + Math.sign(b || 1) * Math.sqrt(d));
    return [q / a, c / q].sort((x, y) => x - y);
  }
  const lead = g[n];
  const a = g.map((x) => x / lead);
  let z = Array.from({ length: n }, (_, k) => [
    0.4 * Math.cos((2 * Math.PI * k) / n + 0.3),
    0.9 * Math.sin((2 * Math.PI * k) / n + 0.3),
  ]);
  const mul = (p, q) => [p[0] * q[0] - p[1] * q[1], p[0] * q[1] + p[1] * q[0]];
  const div = (p, q) => {
    const d = q[0] * q[0] + q[1] * q[1];
    return [(p[0] * q[0] + p[1] * q[1]) / d, (p[1] * q[0] - p[0] * q[1]) / d];
  };
  const ev = (x) => a.reduceRight((acc, c) => [mul(acc, x)[0] + c, mul(acc, x)[1]], [0, 0]);
  for (let it = 0; it < 500; it++)
    z = z.map((zi, i) => {
      let den = [1, 0];
      z.forEach((zj, j) => {
        if (j !== i) den = mul(den, [zi[0] - zj[0], zi[1] - zj[1]]);
      });
      const step = div(ev(zi), den);
      return [zi[0] - step[0], zi[1] - step[1]];
    });
  return z
    .filter((r) => Math.abs(r[1]) < 1e-9)
    .map((r) => r[0])
    .sort((x, y) => x - y);
}
const polyAt = (c, z) => c.reduce((s, ck, k) => s + ck * z ** k, 0);
const dpolyAt = (c, z) => c.reduce((s, ck, k) => (k ? s + k * ck * z ** (k - 1) : s), 0);
/** The SINDy map's fixed points, from the coefficients alone. */
function fixedPoints(c, zmin, zmax, m, s) {
  const g = [...c];
  g[1] -= 1;
  return realRoots(g).map((z) => {
    const slope = dpolyAt(c, z);
    const logVar = m + s * z;
    return {
      z,
      slope,
      stable: Math.abs(slope) < 1,
      in_support: zmin <= z && z <= zmax,
      in_clip: zmin - 0.5 <= z && z <= zmax + 0.5,
      log_var: logVar,
      vol: Math.exp(logVar / 2),
    };
  });
}
const STATEMENT = {
  linear:
    "The selected map is linear AR(1): exactly one fixed point, so no bifurcation is possible.",
  bif: "The number or stability of fixed points inside the fitted support changes within the interval.",
  none: "Inside the fitted support the number and stability of fixed points do not change across the interval.",
};
/** Everything a view must say, recomputed from the export's raw fitted parameters. */
function expected(V) {
  const out = {};
  for (const sid of V.series_order) {
    const h = V.hawkes.series[sid];
    const n = h.alpha / h.beta;
    const g = V.regime[sid];
    const fitted = fixedPoints(g.coefficients, g.zmin, g.zmax, g.m, g.s);
    const lo = g.c1 - 1.96 * g.c1_se_hac;
    const hi = g.c1 + 1.96 * g.c1_se_hac;
    const sweep = Array.from({ length: g.sweep.length }, (_, i) => {
      const c1 = lo + ((hi - lo) * i) / (g.sweep.length - 1);
      const c = [...g.coefficients];
      c[1] = c1;
      return { c1, fixed: fixedPoints(c, g.zmin, g.zmax, g.m, g.s) };
    });
    const sig = (row) => JSON.stringify(row.fixed.filter((f) => f.in_support).map((f) => f.stable));
    const bif = new Set(sweep.map(sig)).size > 1;
    const linear = g.coefficients.slice(2).every((c) => c === 0);
    const fp = V.fokker_planck.series[sid];
    out[sid] = {
      hawkes: {
        n,
        cascade: 1 / (1 - n),
        rate: h.mu / (1 - n),
        halfLife: Math.LN2 / h.beta,
        atBound: near(h.beta, LOWER_BOUND_BETA, 1e-8),
      },
      regime: {
        fitted,
        lo,
        hi,
        sweep,
        bif,
        linear,
        statement: linear ? STATEMENT.linear : bif ? STATEMENT.bif : STATEMENT.none,
      },
      fp: V.fokker_planck.times.map((t) =>
        fp.x0.map((x0) => ({
          t,
          mean: fp.mu + (x0 - fp.mu) * Math.exp(-fp.theta * t),
          var: (fp.sigma ** 2 * (1 - Math.exp(-2 * fp.theta * t))) / (2 * fp.theta),
        })),
      ),
      holm: {
        spa: holm(V.series_order.map((s) => V.scoreboard.series[s].spa_p))[
          V.series_order.indexOf(sid)
        ],
        mcs: holm(V.series_order.map((s) => V.scoreboard.series[s].benchmark_mcs_p))[
          V.series_order.indexOf(sid)
        ],
      },
    };
  }
  return out;
}

/** Static recomputation: the export's derived numbers against the raw parameters. */
function staticProblems(V) {
  const bad = [];
  const want = (ok, what) => {
    if (!ok) bad.push(what);
  };
  const E = expected(V);
  want(V.status?.label === "EXPLORATORY", "status is not EXPLORATORY");
  for (const [k, v] of Object.entries(V.claim_flags)) want(v === false, `claim flag ${k} is ${v}`);
  want(Object.keys(V.claim_flags).length >= 4, "claim flags missing");
  for (const sid of SERIES) {
    const lic = V.series[sid].licence;
    want(
      lic.status === "ACTIVE" && lic.permitted_uses.includes("publish_derived"),
      `${sid}: licence not ACTIVE publish_derived`,
    );
    // Scoreboard
    const sb = V.scoreboard.series[sid];
    const q = sb.rows.map((r) => r.qlike);
    want(
      q.every((x, i) => !i || q[i - 1] <= x),
      `${sid}: rows not sorted by QLIKE`,
    );
    for (const r of sb.rows)
      want(
        r.in_mcs === r.mcs_p >= V.scoreboard.mcs_alpha,
        `${sid}: ${r.config} MCS membership vs p`,
      );
    const dec = sb.sensitivity[String(V.scoreboard.block)];
    want(dec?.decisive === true, `${sid}: decisive block entry`);
    want(
      Object.values(sb.sensitivity).filter((s) => s.decisive).length === 1,
      `${sid}: one decisive block`,
    );
    want(
      near(dec.spa_p, sb.spa_p) && near(dec.benchmark_mcs_p, sb.benchmark_mcs_p),
      `${sid}: decisive p-values`,
    );
    want(
      near(E[sid].holm.spa, sb.spa_p_holm, 0, 1e-4),
      `${sid}: SPA Holm ${sb.spa_p_holm} != ${E[sid].holm.spa}`,
    );
    want(
      near(E[sid].holm.mcs, sb.benchmark_mcs_p_holm, 0, 1e-4),
      `${sid}: MCS Holm ${sb.benchmark_mcs_p_holm} != ${E[sid].holm.mcs}`,
    );
    want(
      ["AGREE", "DISAGREE"].includes(V.local_only_replication.series[sid]),
      `${sid}: local-only label`,
    );
    // Near-threshold note: recomputed from the raw SPA p, alpha, reps and the Holm step-down rank.
    {
      const nt = V.near_threshold?.series?.[sid];
      const raws = V.series_order.map((k) => V.scoreboard.series[k].spa_p);
      const rank = [...raws].sort((a, b) => a - b).indexOf(sb.spa_p);
      const mult = raws.length - rank;
      const reps = V.scoreboard.reps;
      const alpha = V.scoreboard.spa_alpha;
      const se = Math.sqrt((sb.spa_p * (1 - sb.spa_p)) / reps);
      const margin = alpha - sb.spa_p_holm;
      want(!!nt, `${sid}: near-threshold note missing`);
      if (nt) {
        want(
          nt.holm_multiplier === mult,
          `${sid}: Holm multiplier ${nt.holm_multiplier} != ${mult}`,
        );
        want(near(nt.spa_p_holm, sb.spa_p_holm) && near(nt.alpha, alpha), `${sid}: NT p/alpha`);
        // The Holm SE is mult x SE(raw p) only when this series sets its own Holm value.
        want(
          near(sb.spa_p_holm, Math.round(Math.min(1, mult * sb.spa_p) * 1e4) / 1e4, 0, 1e-9),
          `${sid}: Holm p ${sb.spa_p_holm} is not its own step-down product; the SE would be mislabelled`,
        );
        want(near(nt.margin, margin, 1e-8, 1e-12), `${sid}: NT margin ${nt.margin} != ${margin}`);
        want(near(nt.mc_se_holm, mult * se), `${sid}: NT Holm SE ${nt.mc_se_holm} != ${mult * se}`);
        want(nt.count === Math.round(sb.spa_p * reps), `${sid}: NT count ${nt.count}`);
        want(nt.count_cut === Math.round((alpha / mult) * reps), `${sid}: NT cut ${nt.count_cut}`);
        want(
          nt.near === Math.abs(margin) <= 2 * mult * se,
          `${sid}: NT near flag ${nt.near} disagrees with |margin| <= 2 SE`,
        );
      }
    }
    // Hawkes
    const h = V.hawkes.series[sid];
    const eh = E[sid].hawkes;
    want(near(h.branching, eh.n), `${sid}: branching ${h.branching} != alpha/beta ${eh.n}`);
    want(
      near(h.cascade_size, eh.cascade),
      `${sid}: cascade ${h.cascade_size} != 1/(1-n) ${eh.cascade}`,
    );
    want(near(h.stationary_rate, eh.rate), `${sid}: stationary rate`);
    want(near(h.half_life_sessions, eh.halfLife), `${sid}: half-life`);
    h.kernel.t.forEach((t, i) =>
      want(near(h.kernel.phi[i], h.alpha * Math.exp(-h.beta * t)), `${sid}: phi(${t})`),
    );
    h.offspring.k.forEach((k, i) =>
      want(near(h.offspring.n_k[i], eh.n ** k, 1e-7), `${sid}: n^${k}`),
    );
    want(h.beta_at_lower_bound === eh.atBound, `${sid}: beta_at_lower_bound`);
    if (eh.atBound)
      want(h.decay_identified === false, `${sid}: decay at the bound claimed identified`);
    // Fokker–Planck
    const fp = V.fokker_planck.series[sid];
    fp.x0.forEach((x, j) => want(near(fp.x0_vol[j], Math.exp(x / 2), 1e-8), `${sid}: x0 vol ${j}`));
    want(
      near(fp.stationary.mean, fp.mu) && near(fp.stationary.var, fp.sigma ** 2 / (2 * fp.theta)),
      `${sid}: stationary moments`,
    );
    fp.grid.forEach((x, i) =>
      want(
        near(fp.stationary.density[i], pdf(x, fp.mu, fp.sigma ** 2 / (2 * fp.theta)), 2e-5, 1e-9),
        `${sid}: stationary density at ${i}`,
      ),
    );
    fp.frames.forEach((f, k) => {
      want(f.t === V.fokker_planck.times[k], `${sid}: frame ${k} time`);
      f.paths.forEach((p, j) => {
        const e = E[sid].fp[k][j];
        want(
          near(p.mean, e.mean, 1e-8) && near(p.var, e.var, 1e-8, 1e-12),
          `${sid}: OU moments t=${f.t} p${j}`,
        );
        if (f.t === 0) want(p.density === null, `${sid}: a density drawn at t=0`);
        else
          fp.grid.forEach((x, i) =>
            want(
              near(p.density[i], pdf(x, e.mean, e.var), 2e-5, 1e-9),
              `${sid}: density t=${f.t} p${j} at ${i}`,
            ),
          );
      });
    });
    const hist = fp.holdout_histogram;
    const width = hist.edges[1] - hist.edges[0];
    want(hist.counts.reduce((a, b) => a + b, 0) === hist.n, `${sid}: histogram counts != n`);
    hist.counts.forEach((c, i) =>
      want(
        near(hist.density[i], c / (hist.n * width), 2e-5, 1e-9),
        `${sid}: histogram density ${i}`,
      ),
    );
    // Potential landscape
    const L = V.landscape.series[sid];
    const checkGrid = (m, U, D, what) => {
      const u = m.grid.x.map(U);
      const min = Math.min(...u);
      const span = Math.max(...u) - min || 1;
      want(
        near(m.grid.x[0], m.support[0]) && near(m.grid.x.at(-1), m.support[1]),
        `${sid}: ${what} grid is not the support`,
      );
      m.grid.x.forEach((x, i) => {
        want(
          Math.abs(m.grid.u[i] - (u[i] - min)) <= 1e-8 * span + 1e-12,
          `${sid}: ${what} U at ${i}`,
        );
        want(near(m.grid.drift[i], D(x), 1e-8, 1e-10), `${sid}: ${what} drift at ${i}`);
      });
    };
    checkGrid(
      L.ou,
      (x) => (L.ou.theta * (x - L.ou.mu) ** 2) / 2,
      (x) => L.ou.theta * (L.ou.mu - x),
      "OU",
    );
    checkGrid(
      L.heston,
      (v) => (L.heston.kappa * (v - L.heston.theta) ** 2) / 2,
      (v) => L.heston.kappa * (L.heston.theta - v),
      "Heston",
    );
    const c = L.sindy.coefficients;
    checkGrid(
      L.sindy,
      (z) => -(c.reduce((s, ck, k) => s + (ck * z ** (k + 1)) / (k + 1), 0) - (z * z) / 2),
      (z) => polyAt(c, z) - z,
      "SINDy",
    );
    want(L.sindy.linear === E[sid].regime.linear, `${sid}: SINDy linear flag`);
    // Regime sweep
    const g = V.regime[sid];
    const er = E[sid].regime;
    want(
      near(g.interval[0], er.lo) && near(g.interval[1], er.hi),
      `${sid}: sweep interval != c1 +/- 1.96 SE`,
    );
    want(
      g.linear === er.linear && g.bifurcation_in_interval === er.bif,
      `${sid}: linear/bifurcation flags`,
    );
    want(g.statement === er.statement, `${sid}: statement "${g.statement}"`);
    want(
      g.fitted_fixed_points.length === er.fitted.length,
      `${sid}: fixed point count ${g.fitted_fixed_points.length} != ${er.fitted.length}`,
    );
    er.fitted.forEach((f, i) => {
      const x = g.fitted_fixed_points[i] ?? {};
      want(
        near(x.z, f.z, 1e-7, 1e-9) && near(x.slope, f.slope, 1e-7, 1e-9),
        `${sid}: fixed point ${i} z/slope`,
      );
      want(
        x.stable === f.stable && x.in_support === f.in_support && x.in_clip === f.in_clip,
        `${sid}: fixed point ${i} flags`,
      );
      want(
        near(x.log_var, f.log_var, 1e-7) && near(x.vol, f.vol, 1e-7),
        `${sid}: fixed point ${i} ln v / vol`,
      );
    });
    er.sweep.forEach((row, i) => {
      const x = g.sweep[i];
      want(near(x.c1, row.c1, 1e-8), `${sid}: sweep c1 ${i}`);
      want(x.fixed_points.length === row.fixed.length, `${sid}: sweep ${i} root count`);
      row.fixed.forEach((f, j) =>
        want(
          near(x.fixed_points[j]?.z, f.z, 1e-7, 1e-9) && x.fixed_points[j]?.stable === f.stable,
          `${sid}: sweep ${i} root ${j}`,
        ),
      );
    });
    // Delay embedding: x(t-20) of a development point is x(t) four drawn points earlier (every 5th
    // origin, contiguous within development), and x(t-40) eight points earlier.
    const ph = V.phase.series[sid];
    want(ph.points.length === ph.shown_development + ph.shown_holdout, `${sid}: drawn point count`);
    want(ph.points.filter((p) => p[4] === 1).length === ph.shown_holdout, `${sid}: holdout count`);
    want(
      ph.points.every((p, i) => !i || ph.points[i - 1][0] < p[0]),
      `${sid}: origins not increasing`,
    );
    for (let i = 8; i < ph.shown_development; i++) {
      want(ph.points[i][2] === ph.points[i - 4][1], `${sid}: lag-20 coordinate at ${i}`);
      want(ph.points[i][3] === ph.points[i - 8][1], `${sid}: lag-40 coordinate at ${i}`);
    }
  }
  want(
    V.hawkes.cross_edges.length === 2 &&
      V.hawkes.cross_edges.every((e) => e.status === "not estimated"),
    "cross edges not 'not estimated'",
  );
  return bad;
}

let checks = 0;
{
  const bad = staticProblems(VIEW);
  assert.deepEqual(bad, [], "static recomputation:\n" + bad.slice(0, 20).join("\n"));
  checks++;
  // Static sabotage: one tampered value in a re-hashed copy must fail the recomputation.
  const tampered = structuredClone(VIEW);
  tampered.hawkes.series[SERIES[0]].alpha *= 1.01;
  const tBytes = Buffer.from(JSON.stringify(tampered));
  assert.notEqual(sha256(tBytes), PIN.sha256);
  assert.ok(
    staticProblems(tampered).some((b) => b.includes("cascade")),
    "static sabotage: a tampered alpha was not detected",
  );
  const t2 = structuredClone(VIEW);
  t2.regime[SERIES[0]].fitted_fixed_points[0].stable =
    !t2.regime[SERIES[0]].fitted_fixed_points[0].stable;
  assert.ok(
    staticProblems(t2).some((b) => b.includes("fixed point 0 flags")),
    "static sabotage: stability flip not detected",
  );
  const t3 = structuredClone(VIEW);
  t3.hawkes.cross_edges[0].status = "estimated";
  assert.ok(staticProblems(t3).length > 0, "static sabotage: an estimated cross edge not detected");
  // A hidden near-threshold note (near flipped to false) must fail the recomputation.
  const t4 = structuredClone(VIEW);
  for (const sid of SERIES) t4.near_threshold.series[sid].near = false;
  assert.ok(
    staticProblems(t4).some((b) => b.includes("near flag")),
    "static sabotage: a hidden near-threshold note was not detected",
  );
  checks += 4;
}
console.log(
  `Dynamics05: export ${PIN.file} matches its pin; ${checks} static recomputation and sabotage checks passed.`,
);

// ------------------------------------------------------------------------------ browser stage
const flag = process.argv.indexOf("--url");
if (flag < 0) {
  console.log("verify-dynamics05: PASS (static only; pass --url for the browser stage)");
  process.exit(0);
}
const base = process.argv[flag + 1].replace(/\/$/, "");
const origin = new URL(base).origin;
const screenshots = process.argv.includes("--screenshots");
const shotDir = new URL("../../docs/screenshots/", import.meta.url);
if (screenshots) mkdirSync(shotDir, { recursive: true });
const { chromium } = await import("playwright");
// Software WebGL so the 3D view renders headless; the view's own fallback covers its absence.
const browser = await chromium.launch({
  headless: true,
  args: ["--no-proxy-server", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
});
const errors = [];
const EXP = expected(VIEW);
const D05 = "/dynamics?program=theory-tournament&milestone=d0.5";
const VIEWS = ["scoreboard", "phase", "landscape", "fokker-planck", "hawkes", "regime"];
const VIEW_TESTID = {
  scoreboard: "d05-scoreboard",
  phase: "d05-phase",
  landscape: "d05-landscape",
  "fokker-planck": "d05-fokker",
  hawkes: "d05-hawkes",
  regime: "d05-regime",
};
const norm = (s) => s.replace(/\s+/g, " ").trim();
const num = (text) => {
  const t = text.trim().replace(/−/g, "-").replace(/,/g, "");
  const pct = t.endsWith("%");
  const body = pct ? t.slice(0, -1) : t;
  if (!/^-?\d+(\.\d+)?$/.test(body)) return null;
  const decimals = body.includes(".") ? body.split(".")[1].length : 0;
  return { value: Number(body) / (pct ? 100 : 1), half: (0.5 * 10 ** -decimals) / (pct ? 100 : 1) };
};
/** The display is a correct rounding of `v` (half a unit in the last shown digit). */
const shows = (text, v) => {
  const p = num(text);
  return !!p && Number.isFinite(v) && Math.abs(p.value - v) <= p.half * (1 + 1e-9) + 1e-12;
};
const resolve = (doc, ptr) => {
  let at = doc;
  for (const seg of ptr.slice(1).split("/")) {
    const k = seg.replace(/~1/g, "/").replace(/~0/g, "~");
    if (at === null || typeof at !== "object" || !Object.hasOwn(at, k)) return { ok: false };
    at = at[k];
  }
  return { ok: true, v: at };
};

async function newContext(opts = {}, tamper = null) {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1000 },
    reducedMotion: "reduce",
    ...opts,
  });
  context.on("page", (p) => p.on("pageerror", (e) => errors.push(e.message)));
  await context.route(
    (u) => u.origin !== origin,
    (r) => r.abort("connectionrefused"),
  );
  if (tamper) {
    // Serve a tampered export at the pinned asset URL; when re-pinning, rewrite the pinned digest
    // inside whichever served chunk carries it, so the page accepts and draws the tampered bytes.
    await context.route(/\/d05-view\.[0-9a-f]{16}[^/]*\.json$/, (r) =>
      r.fulfill({ status: 200, contentType: "application/json", body: tamper.body }),
    );
    if (tamper.repin)
      await context.route(/\/assets\/.*\.js$/, async (r) => {
        const res = await r.fetch();
        const text = await res.text();
        if (!text.includes(PIN.sha256)) return r.fulfill({ response: res });
        r.fulfill({ response: res, body: text.split(PIN.sha256).join(tamper.sha) });
      });
  }
  return context;
}
const ready = async (page) => {
  await page.locator("[data-d05-root]").waitFor({ timeout: 30000 });
  await page.waitForFunction(
    () =>
      document.querySelector('[data-d05-root] [data-testid="d05-exploratory"]') ||
      document.querySelector('[data-d05-root] [data-testid="d05-unavailable"]'),
    null,
    { polling: 100, timeout: 30000 },
  );
};
const gotoView = async (page, view, sid, extra = "") => {
  await page.goto(`${base}${D05}&view=${view}&series=${sid}${extra}`, { waitUntil: "networkidle" });
  await ready(page);
  await page.getByTestId(VIEW_TESTID[view]).waitFor();
};
/** Every provenance element inside the D0.5 root, with its check key. */
const collect = (page) =>
  page.locator("[data-d05-root]").evaluate((root) =>
    [...root.querySelectorAll("[data-num]")]
      .filter((el) => el.getClientRects().length > 0)
      .map((el) => ({
        prov: el.getAttribute("data-prov"),
        kind: el.getAttribute("data-origin-kind"),
        src: el.getAttribute("data-src"),
        sha: el.getAttribute("data-sha"),
        ptr: el.getAttribute("data-ptr"),
        text: el.textContent.replace(/\s+/g, " ").trim(),
        check: el.closest("[data-check]")?.getAttribute("data-check") ?? null,
      })),
  );
/** Rendered values against the genuine export: digest, source, pointer, rounding. */
function mismatches(items, exportUrl) {
  const bad = [];
  for (const x of items) {
    const where = `${x.ptr} "${x.text}"`;
    if (x.kind !== "replay") bad.push(`${where}: origin kind ${x.kind}`);
    if (x.sha !== PIN.sha256) bad.push(`${where}: SHA ${x.sha} is not the pin`);
    if (exportUrl && x.src !== exportUrl) bad.push(`${where}: source ${x.src}`);
    const r = x.ptr?.startsWith("/") ? resolve(VIEW, x.ptr) : { ok: false };
    if (!r.ok) {
      bad.push(`${where}: pointer does not resolve`);
      continue;
    }
    const v = r.v;
    if (x.prov === "text") {
      if (String(v) !== x.text) bad.push(`${where}: text != ${JSON.stringify(v)}`);
    } else if (x.prov === "hash") {
      if (typeof v !== "string" || !v.startsWith(x.text.replace(/…$/, "")))
        bad.push(`${where}: hash != ${v}`);
    } else if (v === null) {
      if (x.text !== "unavailable") bad.push(`${where}: a null value not shown as unavailable`);
    } else {
      // A count names its array, and a block-size row names its member; anything else is a number.
      const target = Array.isArray(v)
        ? v.length
        : typeof v === "object"
          ? Number(x.ptr.split("/").pop())
          : v;
      if (!shows(x.text, target)) bad.push(`${where}: does not round from ${target}`);
    }
  }
  return bad;
}
async function layout(page, where) {
  assert.equal(
    await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1),
    false,
    "horizontal scroll: " + where,
  );
  const small = await page.locator("[data-d05-root]").evaluate((root) => {
    const out = [];
    const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (walk.nextNode()) {
      const n = walk.currentNode;
      const p = n.parentElement;
      if (!n.textContent.trim() || !p || p.closest(".sr-only, title, desc")) continue;
      const s = getComputedStyle(p);
      const r = p.getBoundingClientRect();
      if (!r.width || !r.height || s.visibility === "hidden") continue;
      let px = parseFloat(s.fontSize);
      if (p instanceof SVGElement && p.getScreenCTM) {
        const m = p.getScreenCTM();
        if (m) px *= Math.hypot(m.a, m.b);
      }
      if (px < 10.95) out.push(`${n.textContent.trim().slice(0, 30)} (${px.toFixed(1)}px)`);
    }
    return out;
  });
  assert.deepEqual(small, [], "text under 11px on " + where + ": " + small.join(", "));
}
const checkText = async (page, sel) =>
  page
    .locator(`[data-d05-root] ${sel}`)
    .evaluateAll((els) => els.map((e) => e.textContent.replace(/\s+/g, " ").trim()));
const near4 = (text, v, what) =>
  assert.ok(shows(text, v), `${what}: "${text}" does not round from ${v}`);

/** View-specific checks against the recomputation. */
async function named(page, view, sid) {
  const root = page.locator("[data-d05-root]");
  const byCheck = async (scope, key) =>
    norm(await scope.locator(`[data-check="${key}"]`).first().innerText());
  // The read-first strip is on every view, above the view tabs, and says what the export says.
  {
    const rf = page.getByTestId("d05-read-first");
    assert.ok(await rf.isVisible(), `${view}/${sid}: read-first strip not visible`);
    const rfBox = await rf.boundingBox();
    const tabBox = await page.locator('[data-d05-root] [role="tablist"]').boundingBox();
    assert.ok(
      rfBox && tabBox && rfBox.y < tabBox.y,
      `${view}/${sid}: read-first strip below the tabs`,
    );
    for (const s of VIEW.series_order) {
      const nt = VIEW.near_threshold.series[s];
      const li = rf.locator(`[data-testid="d05-near-threshold"][data-series="${s}"]`);
      assert.equal(await li.getAttribute("data-near"), String(nt.near), `${s}: data-near`);
      const txt = norm(await li.innerText());
      assert.ok(
        txt.startsWith(nt.near ? "NEAR THRESHOLD" : "CLEAR OF THRESHOLD"),
        `${s}: near-threshold tag "${txt.slice(0, 40)}"`,
      );
      const chk = async (k) => norm(await li.locator(`[data-check="${k}"]`).first().innerText());
      assert.equal(await chk("nt-label"), VIEW.scoreboard.series[s].label, `${s}: NT label`);
      near4(await chk("nt-p"), nt.spa_p_holm, `${s} NT p`);
      near4(await chk("nt-margin"), nt.margin, `${s} NT margin`);
      near4(await chk("nt-se"), nt.mc_se_holm, `${s} NT SE`);
      assert.equal(Number((await chk("nt-count")).replace(/,/g, "")), nt.count, `${s}: NT count`);
      assert.equal(Number((await chk("nt-cut")).replace(/,/g, "")), nt.count_cut, `${s}: NT cut`);
      const rep = rf.locator(`[data-testid="d05-replication"][data-series="${s}"]`);
      const a = VIEW.local_only_replication.series[s];
      assert.equal(await rep.getAttribute("data-agreement"), a, `${s}: replication attribute`);
      assert.equal(
        norm(await rep.locator('[data-check="rep-agreement"]').innerText()),
        a,
        `${s}: replication text`,
      );
      assert.ok(
        norm(await rep.innerText()).startsWith(`REPLICATION ${a}`),
        `${s}: replication tag`,
      );
    }
  }
  if (view === "scoreboard") {
    const sb = VIEW.scoreboard.series[sid];
    assert.equal(await byCheck(root, "label"), sb.label);
    assert.equal(await byCheck(root, "local_only"), VIEW.local_only_replication.series[sid]);
    near4(await byCheck(root, "spa_p_holm"), EXP[sid].holm.spa, `${sid} SPA Holm`);
    near4(await byCheck(root, "benchmark_mcs_p_holm"), EXP[sid].holm.mcs, `${sid} MCS Holm`);
    const order = [...sb.rows].sort((a, b) => a.qlike - b.qlike).map((r) => r.config);
    const shown = await page
      .locator('[data-testid="d05-score-table"] tbody tr')
      .evaluateAll((rs) => rs.map((r) => r.getAttribute("data-config")));
    assert.deepEqual(shown, order, `${sid}: scoreboard order`);
    for (const r of sb.rows) {
      const row = page.locator(`[data-testid="d05-score-table"] tr[data-config="${r.config}"]`);
      for (const [k, v] of [
        ["qlike", r.qlike],
        ["dev_qlike", r.dev_qlike],
        ["rmse_vol", r.rmse_vol],
        ["coverage", r.coverage],
        ["ci_lo", r.coverage_ci[0]],
        ["ci_hi", r.coverage_ci[1]],
        ["mcs_p", r.mcs_p],
      ])
        near4(await byCheck(row, k), v, `${sid} ${r.config} ${k}`);
      assert.equal(
        await byCheck(row, "in_mcs"),
        r.mcs_p >= VIEW.scoreboard.mcs_alpha ? "yes" : "no",
        `${r.config} in MCS`,
      );
      assert.equal(await byCheck(row, "calibration"), r.calibration);
      assert.equal(await byCheck(row, "stability"), r.stability);
    }
    assert.match(await page.getByTestId("d05-verdict-exploratory").innerText(), /EXPLORATORY/);
    // The fixed header copy states the preregistered levels the export records.
    const head = norm(await page.locator('[data-testid="d05-score-table"] thead').innerText());
    const pc = (x) => `${Math.round(x * 100)}%`;
    assert.ok(
      head.includes(
        `${pc(VIEW.scoreboard.nominal_coverage)} coverage [${pc(VIEW.scoreboard.coverage_ci)} CI]`,
      ) && head.includes(`In ${pc(1 - VIEW.scoreboard.mcs_alpha)} MCS`),
      `scoreboard header levels: ${head}`,
    );
  }
  if (view === "fokker-planck") {
    const slider = page.getByTestId("d05-fp-slider");
    await slider.focus();
    await page.keyboard.press("Home");
    for (let k = 0; k < VIEW.fokker_planck.times.length; k++) {
      const t = VIEW.fokker_planck.times[k];
      await page.waitForFunction(
        (want) =>
          document.querySelector('[data-check="fp-t"]')?.textContent.trim() === String(want),
        t,
        { polling: 50, timeout: 5000 },
      );
      for (let j = 0; j < 3; j++) {
        near4(
          await byCheck(root, `fp-mean-${j}`),
          EXP[sid].fp[k][j].mean,
          `${sid} OU mean t=${t} p${j}`,
        );
        near4(
          await byCheck(root, `fp-var-${j}`),
          EXP[sid].fp[k][j].var,
          `${sid} OU var t=${t} p${j}`,
        );
      }
      assert.equal(
        await page.getByTestId("d05-fp-point-mass").count(),
        t === 0 ? 1 : 0,
        "t=0 point-mass note",
      );
      await page.keyboard.press("ArrowRight");
    }
  }
  if (view === "hawkes") {
    const e = EXP[sid].hawkes;
    near4(await byCheck(root, "cascade"), e.cascade, `${sid} cascade`);
    near4(await byCheck(root, "n"), e.n, `${sid} branching`);
    near4(await byCheck(root, "rate"), e.rate, `${sid} stationary rate`);
    near4(await byCheck(root, "half_life"), e.halfLife, `${sid} half-life`);
    near4(await byCheck(root, "beta"), LOWER_BOUND_BETA, `${sid} beta at its bound`);
    const edges = await checkText(page, '[data-testid="d05-cross-edge"]');
    assert.equal(edges.length, 2, "cross edges listed");
    for (const t of edges) assert.match(t, /not estimated$/, "cross edge status");
    const svg = await page
      .locator('[data-testid="d05-hawkes-network"] svg text.d05-edge-label')
      .allTextContents();
    assert.deepEqual(svg.map(norm), ["not estimated", "not estimated"], "network cross labels");
    const flagEl = page.getByTestId("d05-decay-flag");
    assert.equal(await flagEl.getAttribute("data-identified"), "false");
    assert.match(await flagEl.innerText(), /decay not identified/);
    assert.match(await page.getByTestId("d05-kernel-unidentified").innerText(), /not identified/);
  }
  if (view === "regime") {
    const er = EXP[sid].regime;
    const st = page.getByTestId("d05-regime-statement");
    assert.equal(norm(await st.innerText()), er.statement, `${sid} statement`);
    assert.equal(await st.getAttribute("data-bifurcation"), String(er.bif));
    assert.equal(await st.getAttribute("data-linear"), String(er.linear));
    if (er.linear) assert.equal(er.fitted.length, 1, `${sid}: a linear map has one fixed point`);
    near4(await byCheck(root, "lo"), er.lo, `${sid} sweep low`);
    near4(await byCheck(root, "hi"), er.hi, `${sid} sweep high`);
    const rows = page.locator('[data-testid="d05-fixed-points"] tbody tr');
    assert.equal(await rows.count(), er.fitted.length, `${sid}: fixed points listed`);
    for (let i = 0; i < er.fitted.length; i++) {
      const f = er.fitted[i];
      const row = rows.nth(i);
      near4(await byCheck(row, "z"), f.z, `${sid} z*${i}`);
      near4(await byCheck(row, "slope"), f.slope, `${sid} p'(z*)${i}`);
      assert.equal(await byCheck(row, "stability"), f.stable ? "stable" : "unstable");
      assert.equal(await row.getAttribute("data-in-support"), String(f.in_support));
      if (!f.in_clip)
        assert.match(await byCheck(row, "where"), /beyond the clip: not a fixed point/);
    }
  }
  if (view === "landscape") {
    const linear = EXP[sid].regime.linear;
    assert.equal(
      await page.getByTestId("d05-landscape-linear").count(),
      linear ? 1 : 0,
      `${sid} linear note`,
    );
    for (const k of ["ou", "sindy", "heston"])
      assert.equal(await page.getByTestId(`d05-landscape-${k}`).count(), 1, `${k} panel`);
  }
  if (view === "phase") {
    const ph = VIEW.phase.series[sid];
    for (const [k, v] of [
      ["shown_dev", ph.shown_development],
      ["n_dev", ph.n_development],
      ["shown_hold", ph.shown_holdout],
      ["n_hold", ph.n_holdout],
      ["n_gap", ph.n_gap],
    ])
      near4(await byCheck(root, k), v, `${sid} ${k}`);
    // Either the WebGL canvas or the stated UNAVAILABLE fallback, never a blank.
    await page.waitForFunction(
      () =>
        document.querySelector("[data-d05-root] .d05-canvas canvas") ||
        document.querySelector("[data-d05-root] .d05-unavailable"),
      null,
      { polling: 100, timeout: 20000 },
    );
    // When the canvas draws, all three embedding axes are labelled.
    if (await page.locator("[data-d05-root] .d05-canvas canvas").count())
      await page.waitForFunction(
        () =>
          [...document.querySelectorAll("[data-d05-root] .d05-axis3d")]
            .map((e) => e.textContent)
            .sort()
            .join("|") === "x(t)|x(t−20)|x(t−40)",
        null,
        { polling: 100, timeout: 10000 },
      );
  }
}
/** Each view's data-table alternative opens from the keyboard and lists rows. */
async function tables(page, view) {
  if (view === "scoreboard") {
    // The scoreboard is itself tabular: its finalists and sensitivity tables are the view.
    for (const id of ["d05-score-table", "d05-sensitivity"])
      assert.ok((await page.locator(`[data-testid="${id}"] tbody tr`).count()) > 0, `${id} rows`);
    return;
  }
  const alts = page.locator("[data-d05-root] details.d05-table-alt");
  const n = await alts.count();
  assert.ok(n >= 1, `${view}: no data-table alternative`);
  for (let i = 0; i < n; i++) {
    await alts.nth(i).locator("summary").focus();
    await page.keyboard.press("Enter");
    await alts.nth(i).locator("table tbody tr").first().waitFor({ timeout: 5000 });
  }
}

let exportUrl = null;
let views = 0;
let compared = 0;
try {
  // Initial JS budget and lazy three.js: a fresh context, every same-origin JS body gzipped.
  const budget = {};
  for (const [name, path] of [
    ["/dynamics", "/dynamics"],
    ["D0.5 deep link", D05],
  ]) {
    const ctx = await newContext({ reducedMotion: "reduce" });
    const page = await ctx.newPage();
    const bodies = new Map();
    const pending = [];
    page.on("response", (res) =>
      pending.push(
        (async () => {
          const u = new URL(res.url());
          if (u.origin !== origin || !/\.m?js$/.test(u.pathname)) return;
          const b = await res.body().catch(() => null);
          if (b) bodies.set(u.pathname, b);
        })(),
      ),
    );
    await page.goto(base + path, { waitUntil: "networkidle" });
    if (path === D05) await ready(page);
    await page.waitForTimeout(1500);
    await Promise.all(pending);
    const gz = [...bodies.values()].reduce((a, b) => a + gzipSync(b, { level: 9 }).length, 0);
    budget[name] = { bytes: gz, files: bodies.size };
    assert.ok(gz <= BUDGET_BYTES, `${name}: initial JS ${gz} B gzip exceeds ${BUDGET_BYTES}`);
    assert.equal(
      await page.evaluate(() => typeof window.__THREE__),
      "undefined",
      `${name}: three.js initialised on load`,
    );
    for (const [p, b] of bodies)
      assert.ok(
        !b.toString("latin1").includes("__THREE__"),
        `${name}: three.js in initial chunk ${p}`,
      );
    if (path === D05) {
      // Positive control: the 3D view loads three.js, in a chunk of its own.
      const before = new Set(bodies.keys());
      await page.locator('[role="tab"][data-view="phase"]').click();
      await page.waitForFunction(() => typeof window.__THREE__ === "string", null, {
        polling: 100,
        timeout: 30000,
      });
      await Promise.all(pending);
      assert.ok(
        [...bodies].some(([p, b]) => !before.has(p) && b.toString("latin1").includes("__THREE__")),
        "the 3D view did not lazy-load three.js",
      );
    }
    await ctx.close();
  }
  console.log(
    `Dynamics05: initial JS ${Object.entries(budget)
      .map(
        ([k, v]) => `${k} ${v.bytes} B gzip (${(v.bytes / 1024).toFixed(1)} KiB, ${v.files} files)`,
      )
      .join("; ")} <= ${BUDGET_BYTES} B; three.js absent until the 3D view mounts.`,
  );

  for (const width of [1440, 390]) {
    const ctx = await newContext({ viewport: { width, height: 1000 }, reducedMotion: "reduce" });
    const page = await ctx.newPage();
    page.on("response", (res) => {
      if (/\/d05-view\.[0-9a-f]{16}[^/]*\.json$/.test(new URL(res.url()).pathname))
        exportUrl = new URL(res.url()).pathname;
    });
    // Banner, claim flags, and the export the page fetched (its bytes must be the pinned ones).
    await page.goto(base + D05, { waitUntil: "networkidle" });
    await ready(page);
    assert.ok(exportUrl, "the page did not fetch the pinned export");
    const served = await (await ctx.request.get(base + exportUrl)).body();
    assert.equal(sha256(served), PIN.sha256, "served export bytes differ from the pin");
    assert.equal(
      norm(await page.getByTestId("d05-exploratory").innerText()),
      norm(`${VIEW.status.label} ${VIEW.status.why}`),
    );
    const flags = await page
      .locator('[data-testid="d05-claim-flags"] [data-flag]')
      .evaluateAll((els) =>
        els.map((e) => [
          e.getAttribute("data-flag"),
          e.getAttribute("data-value"),
          e.textContent.replace(/\s+/g, " ").trim(),
        ]),
      );
    assert.deepEqual(
      flags.map((f) => f[0]).sort(),
      Object.keys(VIEW.claim_flags).sort(),
      "claim flags shown",
    );
    for (const [k, v, t] of flags)
      assert.ok(v === "false" && t.endsWith("false"), `claim flag ${k} not shown false`);
    // Keyboard tabs: arrows, Home/End, the URL follows, and focus moves with the selection.
    const tabSel = '[data-d05-root] [role="tab"]';
    await page.locator(`${tabSel}[aria-selected="true"]`).focus();
    const expectTab = async (view) => {
      await page.waitForFunction(
        (v) =>
          document.activeElement?.getAttribute("data-view") === v &&
          document.activeElement.getAttribute("aria-selected") === "true",
        view,
        { polling: 50, timeout: 5000 },
      );
      assert.equal(new URL(page.url()).searchParams.get("view"), view);
      await page.getByTestId(VIEW_TESTID[view]).waitFor();
    };
    await page.keyboard.press("ArrowRight");
    await expectTab(VIEWS[1]);
    await page.keyboard.press("End");
    await expectTab(VIEWS.at(-1));
    await page.keyboard.press("ArrowRight");
    await expectTab(VIEWS[0]);
    await page.keyboard.press("ArrowLeft");
    await expectTab(VIEWS.at(-1));
    await page.keyboard.press("Home");
    await expectTab(VIEWS[0]);
    assert.equal(await page.locator(tabSel).count(), VIEWS.length);
    // Deep link and reload keep the view; an unknown view says so and falls back.
    await gotoView(page, "hawkes", "in_market");
    await page.reload({ waitUntil: "networkidle" });
    await ready(page);
    await page.getByTestId("d05-hawkes").waitFor();
    assert.equal(await page.locator('[data-series="in_market"][aria-pressed="true"]').count(), 1);
    await page.goto(`${base}${D05}&view=nope`, { waitUntil: "networkidle" });
    await ready(page);
    assert.match(await page.getByTestId("d05-notice").innerText(), /"nope" is not in D0\.5/);
    await page.getByTestId("d05-scoreboard").waitFor();

    for (const sid of SERIES)
      for (const view of VIEWS) {
        await gotoView(page, view, sid);
        if (view === "fokker-planck") {
          assert.equal(
            await page.getByTestId("d05-fp-reduced").count(),
            1,
            "reduced motion: slider note",
          );
          assert.equal(await page.getByTestId("d05-fp-play").count(), 0, "reduced motion: no play");
        }
        await named(page, view, sid);
        await tables(page, view);
        const items = await collect(page);
        assert.ok(items.length >= 10, `${view} ${sid}: only ${items.length} provenanced values`);
        compared += items.length;
        const bad = mismatches(items, exportUrl);
        assert.deepEqual(bad, [], `${view} ${sid} @${width}:\n${bad.slice(0, 15).join("\n")}`);
        await layout(page, `${view} ${sid} @${width}`);
        if (screenshots && sid === SERIES[0]) {
          await gotoView(page, view, sid);
          if (view === "phase") await page.waitForTimeout(1500);
          // The D0.5 root in page coordinates, captured full-page so the sticky shell bar and
          // a focus ring do not land on it.
          await page.evaluate(() => document.activeElement?.blur());
          const clip = await page.locator("[data-d05-root]").evaluate((el) => {
            const r = el.getBoundingClientRect();
            return { x: r.x + scrollX, y: r.y + scrollY, width: r.width, height: r.height };
          });
          await page.screenshot({
            path: fileURLToPath(new URL(`u6-f5-${view}-${width}.png`, shotDir)),
            fullPage: true,
            clip,
          });
        }
        views++;
      }
    await ctx.close();
  }
  // Motion allowed: the density plays on its own.
  {
    const ctx = await newContext({ reducedMotion: "no-preference" });
    const page = await ctx.newPage();
    await gotoView(page, "fokker-planck", SERIES[0]);
    assert.equal(await page.getByTestId("d05-fp-reduced").count(), 0);
    await page.getByTestId("d05-fp-play").click();
    await page.waitForFunction(
      () => Number(document.querySelector('[data-testid="d05-fp-slider"]').value) >= 2,
      null,
      { polling: 100, timeout: 10000 },
    );
    await ctx.close();
  }
  console.log(
    `Dynamics05: ${views} view/series renders at 1440/390 passed (${compared} rendered values against the pinned export, scoreboard, OU moments at all ${VIEW.fokker_planck.times.length} slider steps, cascade, fixed points and stability, EXPLORATORY banner, claim flags false, cross edges not estimated, decay not identified, keyboard tabs, ?view deep link and reload, invalid view notice, table alternatives, reduced motion slider-only, playback when allowed, no horizontal scroll, text >= 11px).`,
  );

  // Sabotage (b): one tampered value, re-hashed and re-pinned into the served chunk, so the page
  // draws it; the comparison with the genuine export must fail on exactly that value.
  const sab = [];
  {
    const t = structuredClone(VIEW);
    const sid = SERIES[0];
    t.hawkes.series[sid].cascade_size += 0.5;
    const body = JSON.stringify(t);
    const sha = sha256(body);
    const ctx = await newContext({}, { body, sha, repin: true });
    const page = await ctx.newPage();
    await gotoView(page, "hawkes", sid);
    assert.equal(
      await page.getByTestId("d05-unavailable").count(),
      0,
      "sabotage: the re-pinned export was refused",
    );
    const bad = mismatches(await collect(page), null);
    assert.ok(
      bad.some(
        (b) => b.includes(`/hawkes/series/${sid}/cascade_size`) && b.includes("does not round"),
      ),
      "sabotage: tampered cascade not detected",
    );
    assert.ok(
      bad.some((b) => b.includes("is not the pin")),
      "sabotage: re-pinned SHA not detected",
    );
    await assert.rejects(
      named(page, "hawkes", sid),
      /cascade/,
      "sabotage: named cascade check passed",
    );
    sab.push("re-pinned cascade size");
    await ctx.close();
  }
  {
    const t = structuredClone(VIEW);
    const sid = SERIES[0];
    t.scoreboard.series[sid].rows[0].qlike += 0.01;
    const body = JSON.stringify(t);
    const ctx = await newContext({}, { body, sha: sha256(body), repin: true });
    const page = await ctx.newPage();
    await gotoView(page, "scoreboard", sid);
    const bad = mismatches(await collect(page), null);
    assert.ok(
      bad.some((b) => b.includes(`/scoreboard/series/${sid}/rows/0/qlike`)),
      "sabotage: tampered QLIKE not detected",
    );
    sab.push("re-pinned scoreboard QLIKE");
    await ctx.close();
  }
  // Sabotage (c): the same tampered bytes without the re-pin are refused and nothing is drawn.
  {
    const t = structuredClone(VIEW);
    t.hawkes.series[SERIES[0]].cascade_size += 0.5;
    const ctx = await newContext({}, { body: JSON.stringify(t), sha: null, repin: false });
    const page = await ctx.newPage();
    await page.goto(`${base}${D05}&view=hawkes`, { waitUntil: "networkidle" });
    await ready(page);
    assert.match(
      await page.getByTestId("d05-unavailable").innerText(),
      /UNAVAILABLE[\s\S]*does not match the pinned/,
    );
    assert.equal(
      await page.locator("[data-d05-root] [data-num]").count(),
      0,
      "a refused export drew values",
    );
    sab.push("unpinned tamper refused (UNAVAILABLE)");
    await ctx.close();
  }
  assert.deepEqual([...new Set(errors)], [], "page errors");
  console.log(`Dynamics05: SABOTAGE detected for ${sab.join(", ")}.`);
} finally {
  await browser.close();
}
console.log("verify-dynamics05: PASS");
