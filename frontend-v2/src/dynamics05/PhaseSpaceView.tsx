import { Component, lazy, Suspense, useState, type ReactNode } from "react";
import type { D05Load, SeriesId } from "./contracts";
import { Pager, Panel, T, TableAlt, V } from "./shared";
import { fixed, useReducedMotion } from "./format";

// three.js and react-three load only when this view mounts.
const PhaseSpace3D = lazy(() => import("./PhaseSpace3D"));

class WebGLBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (this.state.failed)
      return (
        <p className="d05-unavailable" role="status">
          3D rendering is UNAVAILABLE in this browser (no WebGL). The data table below holds every
          drawn point.
        </p>
      );
    return this.props.children;
  }
}

const PAGE = 50;

export function PhaseSpaceView({ load, sid }: { load: D05Load; sid: SeriesId }) {
  const { view } = load;
  const ph = view.phase.series[sid];
  const base = `/phase/series/${sid}`;
  const reduced = useReducedMotion();
  const [page, setPage] = useState(0);
  return (
    <div className="d05-stack" data-testid="d05-phase">
      <Panel title="Realized-volatility phase space" code="delay embedding · data, not a model">
        <p className="d05-lede">
          Embedding:{" "}
          <T
            load={load}
            ptr="/phase/definition"
            t={view.phase.definition}
            label="Embedding definition"
          />
        </p>
        <p className="d05-lede">
          <T load={load} ptr="/phase/caveat" t={view.phase.caveat} label="Caveat" />
        </p>
        <div className="d05-legend" aria-hidden="true">
          <span className="d05-dot" data-c="dev" /> development
          <span className="d05-dot" data-c="hold" /> holdout
        </div>
        <div
          className="d05-canvas"
          role="img"
          aria-label="Three-dimensional scatter of the delay embedding; the data table below lists every point"
        >
          <WebGLBoundary>
            <Suspense fallback={<p className="d05-note">Loading the 3D view…</p>}>
              <PhaseSpace3D phase={ph} reducedMotion={reduced} />
            </Suspense>
          </WebGLBoundary>
        </div>
        <dl className="d05-grid4">
          <div>
            <dt>Development origins (drawn / all)</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/shown_development`}
                v={ph.shown_development}
                fmt="int"
                label="Development points drawn"
                check="shown_dev"
              />{" "}
              /{" "}
              <V
                load={load}
                ptr={`${base}/n_development`}
                v={ph.n_development}
                fmt="int"
                label="Development origins"
                check="n_dev"
              />
            </dd>
          </div>
          <div>
            <dt>Holdout origins (drawn / all)</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/shown_holdout`}
                v={ph.shown_holdout}
                fmt="int"
                label="Holdout points drawn"
                check="shown_hold"
              />{" "}
              /{" "}
              <V
                load={load}
                ptr={`${base}/n_holdout`}
                v={ph.n_holdout}
                fmt="int"
                label="Holdout origins"
                check="n_hold"
              />
            </dd>
          </div>
          <div>
            <dt>Purge/embargo gap (not drawn)</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/n_gap`}
                v={ph.n_gap}
                fmt="int"
                label="Gap origins in neither class"
                check="n_gap"
              />
            </dd>
          </div>
          <div>
            <dt>Origins</dt>
            <dd>
              <T
                load={load}
                ptr={`${base}/first_origin`}
                t={ph.first_origin}
                label="First admissible origin"
              />{" "}
              →{" "}
              <T
                load={load}
                ptr={`${base}/last_origin`}
                t={ph.last_origin}
                label="Last admissible origin"
              />
            </dd>
          </div>
        </dl>
        <p className="d05-note">
          Thinning:{" "}
          <T load={load} ptr="/phase/thinning" t={view.phase.thinning} label="Thinning rule" />
        </p>
        <p className="d05-note">
          Classes:{" "}
          <T load={load} ptr="/phase/class_rule" t={view.phase.class_rule} label="Class rule" />
        </p>
      </Panel>
      <TableAlt summary="Data table: every drawn point" testid="d05-phase-table">
        {() => (
          <>
            <Pager
              total={ph.points.length}
              page={page}
              size={PAGE}
              onPage={setPage}
              load={load}
              countPtr={`${base}/points`}
              label="Points drawn"
            />
            <table className="d05-table">
              <thead data-num-exempt="copy">
                <tr>
                  <th scope="col">Origin</th>
                  <th scope="col">x(t)</th>
                  <th scope="col">x(t−20)</th>
                  <th scope="col">x(t−40)</th>
                  <th scope="col">Class</th>
                </tr>
              </thead>
              <tbody>
                {ph.points.slice(page * PAGE, (page + 1) * PAGE).map((p, j) => {
                  const i = page * PAGE + j;
                  const q = `${base}/points/${i}`;
                  return (
                    <tr key={i}>
                      <th scope="row">
                        <T load={load} ptr={`${q}/0`} t={p[0]} label="Origin date" />
                      </th>
                      {[1, 2, 3].map((k) => (
                        <td key={k}>
                          <V
                            load={load}
                            ptr={`${q}/${k}`}
                            v={p[k] as number}
                            label={`ln RV20 coordinate ${k}`}
                            display={fixed(p[k] as number, 4)}
                          />
                        </td>
                      ))}
                      <td>{p[4] === 1 ? "holdout" : "development"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </>
        )}
      </TableAlt>
    </div>
  );
}
