// U13: can a router learn which experiment to run next? Every number comes from the pinned router view.
import { useState } from "react";
import { InstrumentPanel, LoadingState, UnavailableState } from "@/forge2/shared/SurfacePrimitives";
import { Num, type NumFormat } from "@/visual/Num";
import { num, svgProv } from "@/visual/origins";
import { pinnedOrigin, usePinned, type Pinned } from "@/visual/pinned";
import { ROUTER_PIN } from "./router-pin.generated";

type Interval = [number, number];
type RouterView = {
  schema: "router-view/1";
  policies: {
    id: string;
    name: string;
    runs: number;
    verified: number;
    oracle_minimal: number;
    false_accepts: number;
    mean_regret: number;
    mean_regret_95: Interval;
  }[];
  learned_vs_logged: { ci95: Interval; regret_reduction: number };
  tasks: {
    id: string;
    cheapest_valid: string[];
    paths: Record<string, string[]>;
    estimated: number;
    exact: number;
    supported: boolean;
  }[];
};
type Source = Pinned<RouterView>;

const LEARNED = "learned_from_logs";
const VERDICTS = new Set(["ACCEPT", "REJECT", "ABSTAIN", "NOT_COMPARABLE"]);

function parse(value: unknown): RouterView {
  const v = value as RouterView;
  if (v?.schema !== "router-view/1") throw new Error("Router view refused: unknown schema");
  if (!v.policies.some((p) => p.id === LEARNED))
    throw new Error("Router view refused: the learned router's result is missing");
  return v;
}

const origin = (load: Source, ptr: string) =>
  pinnedOrigin(
    load,
    "src/forge2/learn/router-pin.generated.ts",
    ptr,
    "Router report (eval/router/report.json), checked against its pinned SHA-256 on load.",
  );

function Path({ steps }: { steps: string[] }) {
  return (
    <ol className="router-path">
      {steps.map((s, i) => (
        <li key={i} data-verdict={VERDICTS.has(s) || undefined}>
          {s.replace(/_/g, " ").toLowerCase()}
        </li>
      ))}
    </ol>
  );
}

const MOST = 1.25;
const x = (v: number) => (Math.min(v, MOST) / MOST) * 100;

function Regret({ load, at }: { load: Source; at: number }) {
  const p = load.body.policies[at];
  const { attrs, title } = svgProv(
    origin(load, `/policies/${at}/mean_regret`),
    `Mean regret, 95% interval ${p.mean_regret_95[0].toFixed(3)} to ${p.mean_regret_95[1].toFixed(3)}`,
    p.mean_regret.toFixed(3),
  );
  return (
    <svg className="router-bar" viewBox="-2 0 104 12" preserveAspectRatio="none" {...attrs}>
      <title>{title}</title>
      <line x1={x(0)} x2={x(MOST)} y1="6" y2="6" className="router-bar-track" />
      <line x1={x(p.mean_regret_95[0])} x2={x(p.mean_regret_95[1])} y1="6" y2="6" />
      <line x1={x(p.mean_regret)} x2={x(p.mean_regret)} y1="1" y2="11" />
    </svg>
  );
}

function Router({ load }: { load: Source }) {
  const { policies, tasks, learned_vs_logged: gap } = load.body;
  const [sel, setSel] = useState(LEARNED);
  const cell = (ptr: string, v: number, label: string, fmt: NumFormat) => (
    <Num n={num(origin(load, ptr), v, fmt)} label={label} />
  );
  const at = policies.findIndex((p) => p.id === LEARNED);
  const unsupported = tasks.filter((t) => !t.supported).length;
  return (
    <>
      <p className="router-lead" data-testid="router-verdict">
        No. Trained on logged runs, the router verified{" "}
        {cell(`/policies/${at}/verified`, policies[at].verified, "Verified", "int")} of{" "}
        {cell(`/policies/${at}/runs`, policies[at].runs, "Tasks", "int")} tasks, and its regret was{" "}
        {cell("/learned_vs_logged/regret_reduction", -gap.regret_reduction, "Added regret", "x")}{" "}
        worse than that of the models it learned from (95% interval{" "}
        {cell("/learned_vs_logged/ci95/1", -gap.ci95[1], "Lower limit", "x")} to{" "}
        {cell("/learned_vs_logged/ci95/0", -gap.ci95[0], "Upper limit", "x")}). It is not used
        anywhere.
      </p>
      <div className="agents-scroll" role="region" aria-label="Routing policies" tabIndex={0}>
        <table className="agents-table" data-testid="router-policies">
          <thead>
            <tr>
              <th scope="col">Policy</th>
              <th scope="col" className="agents-num">
                Verified
              </th>
              <th scope="col" className="agents-num">
                On the cheapest path
              </th>
              <th scope="col" className="agents-num">
                Mean regret
              </th>
              <th scope="col" data-num-exempt="key-label">
                95% interval
              </th>
            </tr>
          </thead>
          <tbody>
            {policies.map((p, i) => (
              <tr key={p.id} data-policy={p.id} data-selected={p.id === LEARNED}>
                <th scope="row">{p.name}</th>
                <td className="agents-num">
                  {cell(`/policies/${i}/verified`, p.verified, "Verified", "int")} of{" "}
                  {cell(`/policies/${i}/runs`, p.runs, "Runs", "int")}
                </td>
                <td className="agents-num">
                  {cell(`/policies/${i}/oracle_minimal`, p.oracle_minimal, "Cheapest path", "int")}
                </td>
                <td className="agents-num">
                  {cell(`/policies/${i}/mean_regret`, p.mean_regret, "Mean regret", "x")}
                </td>
                <td>
                  <Regret load={load} at={i} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="learn-tabs" role="group" aria-label="Show the decisions of">
        {policies
          .filter((p) => p.id in tasks[0].paths)
          .map((p) => (
            <button
              key={p.id}
              type="button"
              aria-pressed={sel === p.id}
              onClick={() => setSel(p.id)}
            >
              {p.name}
            </button>
          ))}
      </div>
      <div className="agents-scroll" role="region" aria-label="Routing decisions" tabIndex={0}>
        <table className="agents-table" data-testid="router-decisions">
          <thead>
            <tr>
              <th scope="col">Held-out task</th>
              <th scope="col">Cheapest valid path</th>
              <th scope="col">What this policy did</th>
              {sel === LEARNED && (
                <>
                  <th scope="col" className="agents-num">
                    Estimated from logs
                  </th>
                  <th scope="col" className="agents-num">
                    Exact
                  </th>
                </>
              )}
            </tr>
          </thead>
          <tbody>
            {tasks.map((t, i) => (
              <tr key={t.id} data-task={t.id}>
                <th scope="row" className="agents-mono" data-num-exempt="id">
                  {t.id.replace("v0251_", "")}
                </th>
                <td>
                  <Path steps={t.cheapest_valid} />
                </td>
                <td>
                  <Path steps={t.paths[sel]} />
                </td>
                {sel === LEARNED && (
                  <>
                    <td className="agents-num">
                      {cell(`/tasks/${i}/estimated`, t.estimated, "Estimated utility", "x")}
                    </td>
                    <td className="agents-num">
                      {cell(`/tasks/${i}/exact`, t.exact, "Exact utility", "x")}
                    </td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="agents-card-foot">
        Offline estimates said this router would do well; replaying it on the frozen evidence shows
        it does not, because a verdict counts only with the evidence behind it.{" "}
        {unsupported === tasks.length
          ? "No logged run follows its path on any task, so the one estimator that needs overlap had nothing to report. "
          : ""}
        These tasks were written by hand and are few, so nothing here speaks for new kinds of task.
      </div>
    </>
  );
}

export function RouterPanel() {
  const load = usePinned(ROUTER_PIN, parse);
  return (
    <InstrumentPanel title="Can a router learn which experiment to run next?">
      {load.status === "loading" ? (
        <LoadingState label="router report" />
      ) : load.status === "unavailable" ? (
        <UnavailableState title="Router report unavailable" error={new Error(load.reason)} />
      ) : (
        <Router load={load} />
      )}
    </InstrumentPanel>
  );
}
