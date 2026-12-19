// Dynamics D1–D4: densities, an early-warning test, information flow and equation discovery.
import { useEffect, useState } from "react";
import { Chart } from "@/dynamics05/Chart";
import { fixed, signed, useReducedMotion } from "@/dynamics05/format";
import { Panel, TableAlt } from "@/dynamics05/shared";
import "@/dynamics05/d05.css";
import { Num, ProvenanceProvider, Src } from "@/visual/Num";
import { num, svgProv } from "@/visual/origins";
import { pinnedOrigin, usePinned, type Pinned } from "@/visual/pinned";
import { D1_PIN } from "./d1-pin.generated";
import "./d1.css";

type Model = { label: string; gain_over_normal: number; p_holm: number };
type Predictor = { label: string; coefficient: number; log_loss: number; p_holm: number };
type Edge = {
  source: string;
  target: string;
  te_bits: number;
  surrogate_mean: number;
  p: number;
  p_holm: number;
};
const LOSSES = ["sindy", "garch", "har", "naive"] as const;
type D1View = {
  schema: "dynamics-d1-view/1";
  status: "EXPLORATORY";
  not_measured: Record<string, string>;
  densities: {
    n_scored: number;
    models: Record<string, Model>;
    dates: string[];
    running_gain: Record<string, number[]>;
    evolution: {
      model: string;
      origin: string;
      frames: { sessions: number; x: number[]; density: number[] }[];
    };
  };
  ising: {
    predictors: Record<string, Predictor>;
    baseline_log_loss: number;
    n_test: number;
    event_clusters_in_test: number;
    path: { date: string[]; chi: number[]; coupling: number[] };
  };
  information: { n_pairs: number; n_discovered: number; n_confirmed: number; edges: Edge[] };
  equations: {
    industry: string;
    verdict: string;
    coefficients: number[];
    n_origins: number;
    loss: Record<(typeof LOSSES)[number], number>;
  }[];
};
type Source = Pinned<D1View>;

const MODEL_NAME: Record<string, string> = {
  heston: "Heston, random volatility",
  merton: "Merton, with jumps",
  merton_scaled: "Merton, matched to current volatility",
};
const MODEL_CLS: Record<string, string> = {
  heston: "c-p10",
  merton: "c-p90",
  merton_scaled: "c-p50",
};
const PREDICTOR_NAME: Record<string, string> = {
  log_chi: "Susceptibility",
  coupling: "Mean coupling",
  abs_m: "Magnetisation",
};
const LOSS_NAME = {
  sindy: "Equation",
  garch: "GARCH",
  har: "HAR",
  naive: "Last 20 sessions",
} as const;

function parse(value: unknown): D1View {
  const v = value as D1View;
  if (v?.schema !== "dynamics-d1-view/1") throw new Error("D1 view refused: unknown schema");
  if (v.status !== "EXPLORATORY")
    throw new Error("D1 view refused: the EXPLORATORY label is missing");
  return v;
}

const origin = (load: Source, ptr: string) =>
  pinnedOrigin(
    load,
    "src/dynamics1/d1-pin.generated.ts",
    ptr,
    "Dynamics D1 report (eval/dynamics_d1/report.json), checked against its pinned SHA-256 on load.",
  );

/** A number of the pinned view at ``ptr``. */
function N({
  load,
  ptr,
  v,
  label,
  digits,
}: {
  load: Source;
  ptr: string;
  v: number;
  label: string;
  digits?: number;
}) {
  return (
    <Num
      n={num(origin(load, ptr), v, digits === undefined ? "int" : "x")}
      label={label}
      display={digits === undefined ? undefined : fixed(v, digits)}
      className="vx-inherit"
    />
  );
}

/** A p-value, never shown as zero. */
function P({ load, ptr, v }: { load: Source; ptr: string; v: number }) {
  return (
    <Num
      n={num(origin(load, ptr), v, "x")}
      label="p after Holm correction"
      display={v < 0.001 ? "<0.001" : v.toFixed(3)}
      className="vx-inherit"
    />
  );
}

const year = (date: string) => Number(date.slice(0, 4)) + (Number(date.slice(5, 7)) - 1) / 12;

function Densities({ load }: { load: Source }) {
  const d = load.body.densities;
  const frames = d.evolution.frames;
  const [at, setAt] = useState(0);
  const [playing, setPlaying] = useState(false);
  const reduced = useReducedMotion();
  const last = frames.length - 1;
  useEffect(() => {
    if (!playing || reduced) return;
    if (at >= last) return setPlaying(false);
    const id = window.setTimeout(() => setAt(at + 1), 800);
    return () => window.clearTimeout(id);
  }, [playing, reduced, at, last]);
  const widest = frames[last].x;
  const frame = frames[at];
  const years = d.dates.map(year);
  const gains = Object.values(d.running_gain).flat();
  return (
    <Panel title="Do better models of chance forecast returns better?" testid="d1-densities">
      <p className="d05-lede" data-testid="d1-density-verdict">
        One does. Over{" "}
        <N load={load} ptr="/densities/n_scored" v={d.n_scored} label="Origins scored" /> separate
        twenty-session forecasts of the US market, a model with random volatility scored better than
        a plain normal curve. Adding jumps did not help.
      </p>
      <Chart
        title="Running total of log score above the normal curve, by model"
        testid="d1-gain"
        height={240}
        xDomain={[Math.floor(years[0]), Math.ceil(years[years.length - 1])]}
        yDomain={[Math.min(0, ...gains), Math.max(0, ...gains)]}
        xLabel="forecast made"
        yLabel="score above normal"
        curves={[
          {
            xs: [years[0], years[years.length - 1]],
            ys: [0, 0],
            cls: "c-stationary",
            label: "normal",
          },
          ...Object.entries(d.running_gain).map(([m, ys]) => ({
            xs: years,
            ys,
            cls: MODEL_CLS[m],
            label: MODEL_NAME[m],
          })),
        ]}
      />
      <div className="d05-table-wrap">
        <table className="d05-table" data-testid="d1-models">
          <thead>
            <tr>
              <th scope="col">Model</th>
              <th scope="col">Gain per forecast</th>
              <th scope="col">p, corrected</th>
              <th scope="col">Result</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(d.models).map(([m, row]) => (
              <tr key={m} data-model={m}>
                <th scope="row">
                  <span className="d05-dot" data-c={MODEL_CLS[m].slice(2)} /> {MODEL_NAME[m]}
                </th>
                <td>
                  <N
                    load={load}
                    ptr={`/densities/models/${m}/gain_over_normal`}
                    v={row.gain_over_normal}
                    label="Mean log score above the normal curve"
                    digits={3}
                  />
                </td>
                <td>
                  <P load={load} ptr={`/densities/models/${m}/p_holm`} v={row.p_holm} />
                </td>
                <td>{row.label === "BEATS_NORMAL" ? "Beats the normal curve" : "No evidence"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h4 className="d1-h4">How a forecast spreads out</h4>
      <div className="d05-controls">
        <label htmlFor="d1-frame">
          <N
            load={load}
            ptr={`/densities/evolution/frames/${at}/sessions`}
            v={frame.sessions}
            label="Sessions ahead"
          />{" "}
          {frame.sessions === 1 ? "session" : "sessions"} ahead
        </label>
        <input
          id="d1-frame"
          type="range"
          min={0}
          max={last}
          value={at}
          aria-valuetext={`${frame.sessions} sessions ahead`}
          data-testid="d1-slider"
          onChange={(e) => {
            setPlaying(false);
            setAt(Number(e.target.value));
          }}
        />
        {!reduced && (
          <button
            type="button"
            data-testid="d1-play"
            onClick={() => {
              if (at >= last) setAt(0);
              setPlaying((p) => !p);
            }}
          >
            {playing ? "Pause" : "Play"}
          </button>
        )}
      </div>
      <Chart
        title={`Forecast density of the log return, ${frame.sessions} sessions ahead`}
        testid="d1-density"
        height={240}
        xDomain={[widest[0], widest[widest.length - 1]]}
        yDomain={[0, Math.max(...frames[0].density)]}
        xLabel="log return"
        yLabel="density"
        curves={[{ xs: frame.x, ys: frame.density, cls: "c-p50", label: "forecast density" }]}
      />
      <p className="d05-note">
        The Fokker–Planck equation with jumps, solved forward from the fit of{" "}
        <Src
          t={{ ...origin(load, "/densities/evolution/origin"), t: d.evolution.origin }}
          label="Forecast origin"
        />
        . This is the volatility-matched jump model, which did not beat the normal curve.
      </p>
    </Panel>
  );
}

function Warning({ load }: { load: Source }) {
  const d = load.body.ising;
  const years = d.path.date.map(year);
  return (
    <Panel title="Does the market show strain before a broad sell-off?" testid="d1-ising">
      <p className="d05-lede" data-testid="d1-ising-verdict">
        Not in the way physics suggests. Near a tipping point, susceptibility should rise. Here,
        higher susceptibility came before <em>fewer</em> days on which nine of ten industries fell
        hard together. The test was registered for a rise, so the result is no evidence.
      </p>
      <Chart
        title="Susceptibility of ten US industries over time"
        testid="d1-chi"
        height={220}
        xDomain={[Math.floor(years[0]), Math.ceil(years[years.length - 1])]}
        yDomain={[0, Math.max(...d.path.chi)]}
        xLabel="session"
        yLabel="susceptibility χ"
        curves={[{ xs: years, ys: d.path.chi, cls: "c-p50", label: "susceptibility" }]}
      />
      <div className="d05-table-wrap">
        <table className="d05-table" data-testid="d1-predictors">
          <thead>
            <tr>
              <th scope="col">Added to a volatility baseline</th>
              <th scope="col">Coefficient</th>
              <th scope="col">Log loss</th>
              <th scope="col">p, corrected</th>
              <th scope="col">Registered result</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">Nothing</th>
              <td>none</td>
              <td>
                <N
                  load={load}
                  ptr="/ising/baseline_log_loss"
                  v={d.baseline_log_loss}
                  label="Baseline log loss"
                  digits={3}
                />
              </td>
              <td>none</td>
              <td>Baseline</td>
            </tr>
            {Object.entries(d.predictors).map(([k, row]) => (
              <tr key={k} data-predictor={k}>
                <th scope="row">{PREDICTOR_NAME[k]}</th>
                <td>
                  <N
                    load={load}
                    ptr={`/ising/predictors/${k}/coefficient`}
                    v={row.coefficient}
                    label="Coefficient, fitted on the first part"
                    digits={2}
                  />
                </td>
                <td>
                  <N
                    load={load}
                    ptr={`/ising/predictors/${k}/log_loss`}
                    v={row.log_loss}
                    label="Log loss on the last part"
                    digits={3}
                  />
                </td>
                <td>
                  <P load={load} ptr={`/ising/predictors/${k}/p_holm`} v={row.p_holm} />
                </td>
                <td>{row.label === "NO_EVIDENCE" ? "No evidence" : "Rises before"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="d05-note">
        Tested once on <N load={load} ptr="/ising/n_test" v={d.n_test} label="Test sessions" />{" "}
        later sessions with{" "}
        <N
          load={load}
          ptr="/ising/event_clusters_in_test"
          v={d.event_clusters_in_test}
          label="Separate event clusters"
        />{" "}
        separate events. A small p with a negative coefficient means the predictor helps in the
        other direction. That was seen after the fact and needs its own test on new data.
      </p>
    </Panel>
  );
}

function Information({ load }: { load: Source }) {
  const d = load.body.information;
  const names = [...new Set(d.edges.map((e) => e.source))];
  const most = Math.max(...d.edges.map((e) => Math.max(0, e.te_bits - e.surrogate_mean)));
  return (
    <Panel
      title="Does one industry's day tell you about another's tomorrow?"
      testid="d1-information"
    >
      <p className="d05-lede" data-testid="d1-information-verdict">
        No link survived. Of{" "}
        <N load={load} ptr="/information/n_pairs" v={d.n_pairs} label="Pairs tested" /> ordered
        pairs of US industries,{" "}
        <N
          load={load}
          ptr="/information/n_discovered"
          v={d.n_discovered}
          label="Pairs discovered"
        />{" "}
        passed against shuffled copies of the same data, so there is no graph to draw.
      </p>
      <div className="d05-table-wrap">
        <table className="d1-grid" data-testid="d1-edges">
          <caption className="d05-note">
            Transfer entropy above its shuffled average. Dark means none. No cell passes once the
            number of pairs is accounted for.
          </caption>
          <thead>
            <tr>
              <th scope="col">From, to</th>
              {names.map((n) => (
                <th key={n} scope="col">
                  {n}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {names.map((from) => (
              <tr key={from}>
                <th scope="row">{from}</th>
                {names.map((to) => {
                  const i = d.edges.findIndex((e) => e.source === from && e.target === to);
                  if (i < 0) return <td key={to} aria-label="same industry" />;
                  const e = d.edges[i];
                  const { attrs, title } = svgProv(
                    origin(load, `/information/edges/${i}/te_bits`),
                    `${from} to ${to}: p ${e.p.toFixed(3)} alone, ${e.p_holm.toFixed(2)} corrected; transfer entropy in bits`,
                    e.te_bits.toFixed(5),
                  );
                  const above = Math.max(0, e.te_bits - e.surrogate_mean) / most;
                  return (
                    <td key={to} {...attrs} title={title} data-edge={`${from}:${to}`}>
                      <span style={{ opacity: above }} />
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <TableAlt summary="The ten strongest pairs as numbers">
        {() => (
          <table className="d05-table">
            <thead>
              <tr>
                <th scope="col">From</th>
                <th scope="col">To</th>
                <th scope="col">Bits</th>
                <th scope="col">p, corrected</th>
              </tr>
            </thead>
            <tbody>
              {d.edges
                .map((e, i) => ({ e, i }))
                .sort((a, b) => a.e.p - b.e.p)
                .slice(0, 10)
                .map(({ e, i }) => (
                  <tr key={i}>
                    <td>{e.source}</td>
                    <td>{e.target}</td>
                    <td>
                      <N
                        load={load}
                        ptr={`/information/edges/${i}/te_bits`}
                        v={e.te_bits}
                        label="Transfer entropy in bits"
                        digits={5}
                      />
                    </td>
                    <td>
                      <P load={load} ptr={`/information/edges/${i}/p_holm`} v={e.p_holm} />
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        )}
      </TableAlt>
    </Panel>
  );
}

const TERMS = ["", " x", " x²"];
const equation = (c: number[]) =>
  "next x = " +
  signed(
    c
      .map((v, i) => (v === 0 ? "" : `${v < 0 ? "- " : "+ "}${Math.abs(v).toFixed(2)}${TERMS[i]}`))
      .filter(Boolean)
      .join(" ")
      .replace(/^\+ /, ""),
  );

function Equations({ load }: { load: Source }) {
  const rows = load.body.equations;
  return (
    <Panel title="Do equations found by machine hold up elsewhere?" testid="d1-equations">
      <p className="d05-lede" data-testid="d1-equations-verdict">
        No. The recipe that did best on the US market was run unchanged on nine industries it had
        never seen. The verifier network rejected every one, because a standard GARCH model
        forecasts better each time.
      </p>
      <div className="d05-table-wrap">
        <table className="d05-table" data-testid="d1-equation-table">
          <thead>
            <tr>
              <th scope="col">Industry</th>
              <th scope="col">Equation found</th>
              {LOSSES.map((k) => (
                <th key={k} scope="col" data-num-exempt="key-label">
                  {LOSS_NAME[k]}
                </th>
              ))}
              <th scope="col">Verdict</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => {
              const best = Math.min(...LOSSES.map((k) => r.loss[k]));
              return (
                <tr key={r.industry} data-industry={r.industry}>
                  <th scope="row">{r.industry}</th>
                  <td>
                    <Src
                      t={{
                        ...origin(load, `/equations/${i}/coefficients`),
                        t: equation(r.coefficients),
                      }}
                      label="Equation for standardised log variance"
                    />
                  </td>
                  {LOSSES.map((k) => (
                    <td key={k} data-best={r.loss[k] === best || undefined}>
                      <N
                        load={load}
                        ptr={`/equations/${i}/loss/${k}`}
                        v={r.loss[k]}
                        label={`Mean QLIKE loss, ${LOSS_NAME[k]}`}
                        digits={3}
                      />
                    </td>
                  ))}
                  <td>{r.verdict === "REJECTED" ? "Rejected" : r.verdict}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="d05-note">
        Columns show mean forecast loss; lower is better and the best is bright. x is the log
        variance of the last twenty sessions, standardised; next x is that of the coming twenty.
      </p>
    </Panel>
  );
}

function Loaded({ load }: { load: Source }) {
  return (
    <ProvenanceProvider>
      <div className="d05-banner" role="note" data-testid="d1-exploratory">
        <strong>
          <Src t={{ ...origin(load, "/status"), t: load.body.status }} label="Evidence status" />
        </strong>{" "}
        All of this is public history, so even a positive result here is a lead, not proof. The
        questions, models and tests were frozen before the one run.
      </div>
      <div className="d05-stack">
        <Densities load={load} />
        <Warning load={load} />
        <Information load={load} />
        <Equations load={load} />
        <Panel title="Not measured" testid="d1-not-measured">
          <ul className="d1-missing">
            {Object.entries(load.body.not_measured).map(([k, why]) => (
              <li key={k}>
                <strong>{k}</strong>:{" "}
                <Src t={{ ...origin(load, `/not_measured/${k}`), t: why }} label="Reason" />
              </li>
            ))}
          </ul>
        </Panel>
      </div>
    </ProvenanceProvider>
  );
}

export default function D1Lab() {
  const load = usePinned(D1_PIN, parse);
  return (
    <article className="d05-root" data-d1-root aria-labelledby="d1-title">
      <header className="d05-header">
        <div className="d05-eyebrow" data-num-exempt="id">
          D1–D4 / Physics of markets · frozen dynamics-d1
        </div>
        <h2 id="d1-title">Four ideas from physics, tested once</h2>
      </header>
      {load.status === "loading" ? (
        <p className="d05-note" role="status">
          Loading the pinned report…
        </p>
      ) : load.status === "unavailable" ? (
        <section className="d05-unavailable-panel" role="alert">
          <strong>UNAVAILABLE</strong>
          <p>{load.reason}</p>
        </section>
      ) : (
        <Loaded load={load} />
      )}
    </article>
  );
}
