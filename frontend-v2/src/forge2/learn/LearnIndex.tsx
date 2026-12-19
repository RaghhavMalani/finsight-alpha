// U9 Learn: what was predicted, what is still open, and how calibrated each component is.
import { useState, type ReactNode } from "react";
import { AgentsShell } from "@/forge2/shared/AgentsShell";
import {
  InstrumentPanel,
  LoadingState,
  StatusMark,
  SurfaceHeader,
  UnavailableState,
} from "@/forge2/shared/SurfacePrimitives";
import { Hash, Num, Src, Stamp, type NumFormat } from "@/visual/Num";
import { num, ref } from "@/visual/origins";
import { CalibrationChart } from "./CalibrationChart";
import { RouterPanel } from "./RouterPanel";
import {
  DIMENSIONS,
  learnOrigin,
  useLearnView,
  type Dimension,
  type LearnSource,
  type Part,
} from "./learn-view";
import "./learn.css";

const DIMENSION_LABEL: Record<Dimension, string> = {
  model: "Model",
  agent_architecture: "Agent",
  tool: "Tool",
  source: "Source",
};
const SERIES_LABEL: Record<string, string> = { us_market: "US market", in_market: "India market" };
const PART_LABEL: Record<Part, string> = { seed: "open predictions", synthetic_demo: "SYNTHETIC" };

function useCell(load: LearnSource) {
  return (
    ptr: string,
    v: number | null | undefined,
    label: string,
    fmt: NumFormat,
    why?: string,
  ) => <Num n={num(learnOrigin(load, ptr), v, fmt, why)} label={label} />;
}

function Reliability({ load, part }: { load: LearnSource; part: Part }) {
  const [by, setBy] = useState<Dimension>("model");
  const [sel, setSel] = useState(0);
  const cell = useCell(load);
  const rows = load.body[part].by[by];
  const at = Math.min(sel, rows.length - 1);
  const picked = rows[at];
  const base = `/${part}/by/${by}`;
  const none = "no resolved prediction of this kind";
  /** A score that does not apply to this kind of forecast is a dash; one still to come is unavailable. */
  const scored = (
    i: number,
    path: string,
    v: number | null,
    label: string,
    fmt: NumFormat,
    after?: ReactNode,
  ) =>
    v === null && rows[i].resolved > 0 ? (
      <span className="agents-muted" aria-label={`${label}: does not apply to these forecasts`}>
        —
      </span>
    ) : (
      <>
        {cell(`${base}/${i}/${path}`, v, label, fmt, none)}
        {v !== null && after}
      </>
    );
  return (
    <>
      <div
        className="agents-tabs"
        role="group"
        aria-label={`Group predictions by, ${PART_LABEL[part]}`}
      >
        {DIMENSIONS.map((d) => (
          <button
            key={d}
            type="button"
            aria-pressed={by === d}
            onClick={() => {
              setBy(d);
              setSel(0);
            }}
          >
            {DIMENSION_LABEL[d]}
          </button>
        ))}
      </div>
      <div
        className="agents-scroll"
        role="region"
        aria-label={`Reliability by component, ${PART_LABEL[part]}`}
        tabIndex={0}
      >
        <table className="agents-table learn-pinned" data-testid={`reliability-${part}`}>
          <thead>
            <tr>
              <th scope="col">
                {DIMENSION_LABEL[by]}
                {part === "synthetic_demo" && " · synthetic"}
              </th>
              <th scope="col" className="agents-num">
                Predictions
              </th>
              <th scope="col" className="agents-num">
                Resolved
              </th>
              <th scope="col" className="agents-num">
                Brier, lower is better
              </th>
              <th scope="col" className="agents-num">
                Log score, lower is better
              </th>
              <th scope="col" className="agents-num">
                Labels hit
              </th>
              <th scope="col" className="agents-num">
                Intervals covering
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((c, i) => (
              <tr key={c.component} data-component={c.component} data-selected={i === at}>
                <th scope="row">
                  <button
                    type="button"
                    className="agents-link"
                    aria-pressed={i === at}
                    data-num-exempt="id"
                    onClick={() => setSel(i)}
                  >
                    {c.component}
                  </button>
                </th>
                <td className="agents-num">{cell(`${base}/${i}/n`, c.n, "Predictions", "int")}</td>
                <td className="agents-num">
                  {cell(`${base}/${i}/resolved`, c.resolved, "Resolved predictions", "int")}
                </td>
                <td className="agents-num">
                  {scored(i, "mean_brier", c.mean_brier, "Mean Brier score", "x")}
                </td>
                <td className="agents-num">
                  {scored(i, "mean_log", c.mean_log, "Mean log score", "x")}
                </td>
                <td className="agents-num">
                  {scored(
                    i,
                    "label/hits",
                    c.label.hits,
                    "Labels hit",
                    "int",
                    <> of {cell(`${base}/${i}/label/n`, c.label.n, "Resolved labels", "int")}</>,
                  )}
                </td>
                <td className="agents-num">
                  {scored(
                    i,
                    "interval/covered",
                    c.interval.covered,
                    "Intervals covering",
                    "int",
                    <>
                      {" of "}
                      {cell(`${base}/${i}/interval/n`, c.interval.n, "Resolved intervals", "int")},
                      target{" "}
                      {cell(
                        `${base}/${i}/interval/nominal/0`,
                        c.interval.nominal?.[0],
                        "Declared coverage",
                        "x",
                      )}
                    </>,
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {picked && <Calibration load={load} ptr={`${base}/${at}`} part={part} by={by} at={at} />}
    </>
  );
}

function Calibration({
  load,
  ptr,
  part,
  by,
  at,
}: {
  load: LearnSource;
  ptr: string;
  part: Part;
  by: Dimension;
  at: number;
}) {
  const c = load.body[part].by[by][at];
  const cell = useCell(load);
  const bins = c.curve.map((b, i) => ({ b, i })).filter(({ b }) => b.n > 0);
  if (!bins.length)
    return (
      <p className="agents-muted px-4 py-4" data-testid={`no-curve-${part}`}>
        <span data-num-exempt="id">{c.component}</span> has no calibration curve:{" "}
        {c.resolved === 0
          ? "none of its predictions has an outcome yet."
          : "a curve needs forecasts that state a probability, and these do not."}
      </p>
    );
  return (
    <div className="learn-split">
      <CalibrationChart load={load} component={c} ptr={ptr} synthetic={part === "synthetic_demo"} />
      <div className="agents-scroll" role="region" aria-label="Calibration bins" tabIndex={0}>
        <table className="agents-table">
          <thead>
            <tr>
              <th scope="col" className="agents-num">
                Mean forecast
              </th>
              <th scope="col" className="agents-num">
                Observed
              </th>
              <th scope="col" className="agents-num">
                Wilson interval
              </th>
              <th scope="col" className="agents-num">
                Count
              </th>
            </tr>
          </thead>
          <tbody>
            {bins.map(({ b, i }) => (
              <tr key={i}>
                <td className="agents-num">
                  {cell(`${ptr}/curve/${i}/mean_p`, b.mean_p, "Mean forecast probability", "x")}
                </td>
                <td className="agents-num">
                  {cell(`${ptr}/curve/${i}/observed`, b.observed, "Observed frequency", "x")}
                </td>
                <td className="agents-num">
                  {cell(
                    `${ptr}/curve/${i}/observed_ci95/0`,
                    b.observed_ci95?.[0],
                    "Lower limit, 95%",
                    "x",
                  )}{" "}
                  to{" "}
                  {cell(
                    `${ptr}/curve/${i}/observed_ci95/1`,
                    b.observed_ci95?.[1],
                    "Upper limit, 95%",
                    "x",
                  )}
                </td>
                <td className="agents-num">
                  {cell(`${ptr}/curve/${i}/n`, b.n, "Predictions in this bin", "int")}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="agents-muted mt-3">
          On the dashed line, events happen as often as forecast. Points below it on the right and
          above it on the left mean overconfidence.
        </p>
      </div>
    </div>
  );
}

function OpenPredictions({ load, series }: { load: LearnSource; series: string }) {
  const at = (ptr: string) => learnOrigin(load, ptr);
  const rows = load.body.seed.records
    .map((r, i) => ({ r, p: `/seed/records/${i}` }))
    .filter(({ r }) => r.target.series === series);
  const { r: one, p: first } = rows[0];
  return (
    <section className="learn-series" aria-label={SERIES_LABEL[series] ?? series}>
      <h3>{SERIES_LABEL[series] ?? series}</h3>
      <p className="agents-muted">
        Scored from:{" "}
        <Src
          t={{ ...at(`${first}/target/vintage_rule`), t: one.target.vintage_rule }}
          label="Registered scoring rule"
        />
      </p>
      <table className="agents-table learn-open" data-testid={`open-predictions-${series}`}>
        <thead>
          <tr>
            <th scope="col">Model</th>
            <th scope="col">Predicts</th>
            <th scope="col">Id</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ r, p }) => (
            <tr key={r.prediction_id} data-prediction={r.prediction_id}>
              <th scope="row">
                {r.target.config_id ? (
                  <Src
                    t={{ ...at(`${p}/target/config_id`), t: r.target.config_id }}
                    label="Model"
                  />
                ) : (
                  "All models together"
                )}
              </th>
              <td>
                {r.target.quantity === "verdict" ? (
                  <>
                    Same verdict as before:{" "}
                    <Src
                      t={{ ...at(`${p}/forecast/expected`), t: r.forecast.expected }}
                      label="Expected verdict"
                    />
                  </>
                ) : (
                  <>
                    {r.forecast.expected === "LOWER_LOSS"
                      ? "Lower loss than "
                      : "No lower loss than "}
                    <Src
                      t={{ ...at(`${p}/target/benchmark`), t: r.target.benchmark ?? null }}
                      label="Benchmark"
                    />
                  </>
                )}
              </td>
              <td>
                <Hash
                  h={ref(at(`${p}/prediction_id`), r.prediction_id)}
                  label="Prediction id (content address)"
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Learn({ load }: { load: LearnSource }) {
  const { seed, synthetic_demo: demo } = load.body;
  const cell = useCell(load);
  const series = [...new Set(seed.records.map((r) => r.target.series))].sort().reverse();
  const first = seed.records[0];
  return (
    <>
      <InstrumentPanel
        title={
          <>
            Open predictions <StatusMark status="INFO" label="EXPLORATORY" />
          </>
        }
        code={
          <>
            ledger <Hash h={ref(learnOrigin(load, "/seed/head"), seed.head)} label="Ledger head" />
          </>
        }
      >
        <div className="learn-lead">
          <p className="learn-state" data-testid="learn-state">
            {cell("/seed/pending", seed.pending, "Open predictions", "int")} open,{" "}
            {cell("/seed/resolved", seed.resolved, "Resolved predictions", "int")} resolved.
          </p>
          <p>
            Each repeats a result published in <span data-num-exempt="id">D0.5</span>, our test of
            volatility models, for a later window. They were written down on{" "}
            <Stamp
              s={ref(learnOrigin(load, "/seed/records/0/issued_at"), first.issued_at)}
              label="Written down"
            />{" "}
            and cover returns up to{" "}
            <Stamp
              s={ref(learnOrigin(load, "/seed/records/0/valid_at"), first.valid_at)}
              label="Target time"
            />
            . That window opened on <span data-num-exempt="date">30 November 2026</span>, before
            they were written, but no result in it had been computed. First scores are expected
            around <span data-num-exempt="date">February 2028</span> for the US and not before{" "}
            <span data-num-exempt="date">late 2028</span> for India.
          </p>
          <p>
            Persistence, the model called naive, says the last month’s volatility will simply
            continue. Loss is QLIKE, the size of the forecast error. Predicting a lower loss is not
            a claim that the difference is significant. No probability was declared, so these will
            score as hit or miss and will never have a calibration curve. The models of one market
            share the same days, so they will tend to be right or wrong together. They are not
            independent tests.
          </p>
        </div>
        {series.map((id) => (
          <OpenPredictions key={id} load={load} series={id} />
        ))}
      </InstrumentPanel>
      {seed.resolved > 0 && (
        <InstrumentPanel title="Reliability by component">
          <Reliability load={load} part="seed" />
        </InstrumentPanel>
      )}
      <div className="learn-synthetic">
        <InstrumentPanel
          title={
            <>
              What a filled ledger looks like <StatusMark status="INFO" label="SYNTHETIC" />
            </>
          }
          code={
            <>
              {cell("/synthetic_demo/resolved", demo.resolved, "Resolved synthetic", "int")} of{" "}
              {cell(
                "/synthetic_demo/predictions",
                demo.predictions,
                "Synthetic predictions",
                "int",
              )}{" "}
              resolved
            </>
          }
        >
          <p className="agents-muted px-4 pt-3" data-num-exempt="copy">
            {demo.note} The predictions above will fill only the “Labels hit” column.
          </p>
          <Reliability load={load} part="synthetic_demo" />
        </InstrumentPanel>
      </div>
    </>
  );
}

export function LearnIndex() {
  const load = useLearnView();
  return (
    <AgentsShell evidence="learn">
      <SurfaceHeader
        eyebrow="Agents · outcome ledger"
        title="Learn"
        description={
          <span data-num-exempt="copy">
            Predictions are written down before the fact, resolved when their outcome is published,
            and scored with proper rules. The record is append-only and hash-chained.
          </span>
        }
      />
      {load.status === "loading" ? (
        <LoadingState label="outcome ledger" />
      ) : load.status === "unavailable" ? (
        <UnavailableState title="Outcome ledger unavailable" error={new Error(load.reason)} />
      ) : (
        <Learn load={load} />
      )}
      <RouterPanel />
    </AgentsShell>
  );
}
