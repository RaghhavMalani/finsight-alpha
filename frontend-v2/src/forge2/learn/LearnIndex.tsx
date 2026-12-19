// U9 Learn: what was predicted, what is still open, and how calibrated each component is.
import { useState } from "react";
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
const STATE_LABEL: Record<string, string> = { NOT_DUE: "Not due yet" };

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
  return (
    <>
      <div className="learn-tabs" role="group" aria-label="Group predictions by">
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
        aria-label="Reliability by component"
        tabIndex={0}
      >
        <table className="agents-table" data-testid={`reliability-${part}`}>
          <thead>
            <tr>
              <th scope="col">{DIMENSION_LABEL[by]}</th>
              <th scope="col" className="agents-num">
                Predictions
              </th>
              <th scope="col" className="agents-num">
                Resolved
              </th>
              <th scope="col" className="agents-num">
                Brier
              </th>
              <th scope="col" className="agents-num">
                Log score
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
                  {cell(`${base}/${i}/mean_brier`, c.mean_brier, "Mean Brier score", "x", none)}
                </td>
                <td className="agents-num">
                  {cell(`${base}/${i}/mean_log`, c.mean_log, "Mean log score", "x", none)}
                </td>
                <td className="agents-num">
                  {cell(`${base}/${i}/label/hits`, c.label.hits, "Labels hit", "int", none)}
                  {c.label.hits !== null && (
                    <> of {cell(`${base}/${i}/label/n`, c.label.n, "Resolved labels", "int")}</>
                  )}
                </td>
                <td className="agents-num">
                  {cell(
                    `${base}/${i}/interval/covered`,
                    c.interval.covered,
                    "Intervals covering",
                    "int",
                    none,
                  )}
                  {c.interval.covered !== null && (
                    <>
                      {" "}
                      of{" "}
                      {cell(`${base}/${i}/interval/n`, c.interval.n, "Resolved intervals", "int")}
                    </>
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
        No calibration curve for <span data-num-exempt="id">{c.component}</span>:{" "}
        {c.resolved === 0
          ? "none of its predictions has an outcome yet."
          : "none of its resolved predictions stated a probability."}
      </p>
    );
  return (
    <div className="learn-split">
      <CalibrationChart load={load} component={c} ptr={ptr} />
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

function OpenPredictions({ load }: { load: LearnSource }) {
  const { seed } = load.body;
  const at = (ptr: string) => learnOrigin(load, ptr);
  return (
    <div className="agents-scroll" role="region" aria-label="Open predictions" tabIndex={0}>
      <table className="agents-table" data-testid="open-predictions">
        <thead>
          <tr>
            <th scope="col">Prediction</th>
            <th scope="col">Expected</th>
            <th scope="col">Probability</th>
            <th scope="col">Written down</th>
            <th scope="col">Target time</th>
            <th scope="col">State</th>
            <th scope="col">Id</th>
          </tr>
        </thead>
        <tbody>
          {seed.records.map((r, i) => {
            const p = `/seed/records/${i}`;
            return (
              <tr key={r.prediction_id} data-prediction={r.prediction_id}>
                <td>
                  <Src t={{ ...at(`${p}/claim`), t: r.claim }} label="Claim" />
                </td>
                <td className="agents-mono" data-num-exempt="id">
                  {r.forecast.expected}
                </td>
                <td>
                  <span className="agents-muted" title={r.note}>
                    {r.forecast.probability === null ? "none declared" : ""}
                  </span>
                  {r.forecast.probability !== null && (
                    <Num
                      n={num(at(`${p}/forecast/probability`), r.forecast.probability, "x")}
                      label="Declared probability"
                    />
                  )}
                </td>
                <td>
                  <Stamp s={ref(at(`${p}/issued_at`), r.issued_at)} label="Written down" />
                </td>
                <td>
                  <Stamp s={ref(at(`${p}/valid_at`), r.valid_at)} label="Target time" />
                </td>
                <td>
                  <StatusMark status="INFO" label={STATE_LABEL[r.state] ?? r.state} />
                </td>
                <td>
                  <Hash
                    h={ref(at(`${p}/prediction_id`), r.prediction_id)}
                    label="Prediction id (content address)"
                  />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Learn({ load }: { load: LearnSource }) {
  const { seed, synthetic_demo: demo } = load.body;
  const cell = useCell(load);
  return (
    <>
      <InstrumentPanel
        title="Open predictions"
        code={
          <>
            <StatusMark status="INFO" label="EXPLORATORY" />{" "}
            {cell("/seed/pending", seed.pending, "Open predictions", "int")} open ·{" "}
            {cell("/seed/resolved", seed.resolved, "Resolved predictions", "int")} resolved · ledger{" "}
            <Hash h={ref(learnOrigin(load, "/seed/head"), seed.head)} label="Ledger head" />
          </>
        }
      >
        <OpenPredictions load={load} />
        <div className="agents-card-foot">
          <p>
            Each one carries a published <span data-num-exempt="id">D0.5</span> holdout result
            forward to the registered prospective window. The registration declared no probability,
            so these score as hit or miss, with no Brier score.
          </p>
        </div>
      </InstrumentPanel>
      <InstrumentPanel title="Reliability by component">
        <Reliability load={load} part="seed" />
        <div className="agents-card-foot">
          A component with no outcome has no score. Unavailable is not zero.
        </div>
      </InstrumentPanel>
      <InstrumentPanel
        title="What a filled ledger looks like"
        code={
          <>
            <StatusMark status="INFO" label="SYNTHETIC" />{" "}
            {cell("/synthetic_demo/resolved", demo.resolved, "Resolved synthetic", "int")} of{" "}
            {cell("/synthetic_demo/predictions", demo.predictions, "Synthetic predictions", "int")}{" "}
            resolved
          </>
        }
      >
        <p className="agents-muted px-4 pt-3" data-num-exempt="copy">
          {demo.note}
        </p>
        <Reliability load={load} part="synthetic_demo" />
      </InstrumentPanel>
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
