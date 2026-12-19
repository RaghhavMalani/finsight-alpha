// How far until a thesis breaks: one shock at a time, then two together.
import { useState } from "react";
import { Num, Src } from "@/visual/Num";
import { num } from "@/visual/origins";
import {
  InstrumentPanel,
  LoadingState,
  StatusMark,
  UnavailableState,
} from "@/forge2/shared/SurfacePrimitives";
import { BreakingMapChart } from "./BreakingMapChart";
import {
  breakingOrigin,
  useBreaking,
  type Axis,
  type Breaking,
  type Direction,
} from "./breaking-view";
import "./worlds.css";

/** A shock size: relative shocks read as a percentage, additive ones in the column's own units. */
function Shock({
  load,
  axis,
  ptr,
  v,
  label,
}: {
  load: Breaking;
  axis: Axis;
  ptr: string;
  v: number | null;
  label: string;
}) {
  const relative = axis.operation === "multiply";
  return (
    <>
      <Num
        n={num(breakingOrigin(load, ptr), v, relative ? "ret" : "x", "no break in the range")}
        label={label}
      />
      {relative || v === null ? null : " points"}
    </>
  );
}

function Break({
  load,
  axis,
  ptr,
  d,
}: {
  load: Breaking;
  axis: Axis;
  ptr: string;
  d: Direction | null;
}) {
  if (!d) return <span className="agents-muted">not searched</span>;
  if (d.breaks_at === null)
    return (
      <span className="agents-muted">
        holds to{" "}
        <Shock
          load={load}
          axis={axis}
          ptr={`${ptr}/searched_to`}
          v={d.searched_to}
          label={`${axis.label}: end of the search`}
        />
      </span>
    );
  return (
    <>
      <Shock
        load={load}
        axis={axis}
        ptr={`${ptr}/breaks_at`}
        v={d.breaks_at}
        label={`${axis.label}: first shock that changes the decision`}
      />
      {d.returns ? <span className="agents-muted"> · changes again further out</span> : null}
    </>
  );
}

function Points({ load, thesis }: { load: Breaking; thesis: string }) {
  const { points } = load.body.theses[thesis];
  return (
    <div className="agents-scroll" role="region" aria-label="Breaking points" tabIndex={0}>
      <table className="agents-table worlds-breaks" data-testid="breaking-points">
        <thead>
          <tr>
            <th scope="col">One shock</th>
            <th scope="col">Where the decision changes</th>
            <th scope="col">Nearest, in typical moves</th>
          </tr>
        </thead>
        <tbody>
          {points.map((p, i) => {
            const axis = load.body.axes[p.axis];
            const ptr = `/theses/${thesis}/points/${i}`;
            return (
              <tr key={p.axis} data-axis={p.axis} data-status={p.status}>
                <th scope="row">{axis.label}</th>
                <td>
                  <div>
                    down: <Break load={load} axis={axis} ptr={`${ptr}/down`} d={p.down} />
                  </div>
                  <div>
                    up: <Break load={load} axis={axis} ptr={`${ptr}/up`} d={p.up} />
                  </div>
                </td>
                <td>
                  {p.nearest === null ? (
                    <span className="agents-muted">no break</span>
                  ) : (
                    <>
                      <Num
                        n={num(
                          breakingOrigin(load, `${ptr}/nearest_in_typical_moves`),
                          p.nearest_in_typical_moves,
                          "x",
                          "too few past moves to set a scale",
                        )}
                        label={`${axis.label}: nearest break over the column's own one-step volatility`}
                      />
                      {p.nearest_in_typical_moves === null ? null : " moves"}
                    </>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Together({ load, thesis }: { load: Breaking; thesis: string }) {
  const { map, points } = load.body.theses[thesis];
  const [ax, ay] = [load.body.axes[map.x], load.body.axes[map.y]];
  const joint = map.nearest_joint;
  const base = `/theses/${thesis}/map`;
  const alone = points.some((p) => (p.axis === map.x || p.axis === map.y) && p.nearest !== null);
  return (
    <div className="worlds-split">
      <BreakingMapChart load={load} thesis={thesis} />
      <div data-testid="breaking-joint" data-only-together={Boolean(joint) && !alone}>
        <p className="m-0">
          <strong>
            {map.share_holding === null
              ? "Nothing is decided here, so nothing can break."
              : !joint
                ? "Holds everywhere on this map."
                : alone
                  ? "One of these shocks is enough."
                  : "Neither shock breaks it alone. Together they do."}
          </strong>
        </p>
        <p className="agents-muted mt-2 mb-0">
          The decision holds on{" "}
          <Num
            n={num(breakingOrigin(load, `${base}/share_holding`), map.share_holding, "rate")}
            display={
              map.share_holding === null ? undefined : `${Math.round(map.share_holding * 100)}%`
            }
            label="Share of the grid where the decision holds"
          />{" "}
          of the grid.
        </p>
        {joint ? (
          <p className="agents-muted mt-2 mb-0">
            Nearest cell that changes it: {ax.label}{" "}
            <Shock
              load={load}
              axis={ax}
              ptr={`${base}/nearest_joint/x`}
              v={joint.x}
              label={`${ax.label} at the nearest break`}
            />{" "}
            with {ay.label}{" "}
            <Shock
              load={load}
              axis={ay}
              ptr={`${base}/nearest_joint/y`}
              v={joint.y}
              label={`${ay.label} at the nearest break`}
            />
            , where the decision becomes {joint.to}.
          </p>
        ) : null}
        <p className="agents-muted mt-2 mb-0">
          <i className="worlds-key" data-holds="true" /> keeps the unshocked decision,{" "}
          <i className="worlds-key" /> changes it. The dot is the unshocked world; the ring is the
          nearest cell that changes it, measured as a share of each axis's range. The cells are
          coarse, so a smaller shock between two of them can also change it.
        </p>
      </div>
    </div>
  );
}

export function BreakingPanel() {
  const state = useBreaking();
  const [picked, setPicked] = useState<string | null>(null);
  if (state.status === "loading") return <LoadingState label="breaking points" />;
  if (state.status === "unavailable")
    return <UnavailableState title="Breaking points unavailable" error={new Error(state.reason)} />;
  const load: Breaking = state;
  const names = Object.keys(load.body.theses);
  const thesis = picked ?? names[0];
  const t = load.body.theses[thesis];
  const o = (ptr: string) => breakingOrigin(load, ptr);
  return (
    <div data-testid="breaking" data-label={load.body.label}>
      <InstrumentPanel
        title={
          <>
            How far until it breaks?{" "}
            <span className="agents-status" data-status="INFO">
              SYNTHETIC
            </span>
          </>
        }
      >
        <div className="agents-tabs" role="group" aria-label="Thesis">
          {names.map((n) => (
            <button
              key={n}
              type="button"
              aria-pressed={n === thesis}
              onClick={() => setPicked(n)}
              data-num-exempt="id"
            >
              {n}
            </button>
          ))}
        </div>
        <p className="agents-muted m-0 px-4 py-2">
          <Src t={{ ...o(`/theses/${thesis}/rule`), t: t.rule }} label={`${thesis} rule`} />{" "}
          <StatusMark status="INFO" label={`unshocked: ${t.base_decision}`} />
        </p>
        <Points load={load} thesis={thesis} />
        <Together load={load} thesis={thesis} />
        <div className="agents-card-foot">
          <div>
            <Src t={{ ...o("/note"), t: load.body.note }} label="What this shows" /> Each direction
            is tried at{" "}
            <Num
              n={num(
                o("/generator/steps_per_direction"),
                load.body.generator.steps_per_direction,
                "int",
              )}
              label="Shock sizes tried per direction"
            />{" "}
            sizes, so a change that starts and ends between two of them is missed. A typical move is
            one standard deviation of the column's own past one-step changes.
          </div>
        </div>
      </InstrumentPanel>
    </div>
  );
}
