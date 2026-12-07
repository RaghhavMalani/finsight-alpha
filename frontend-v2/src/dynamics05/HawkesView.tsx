import { Chart } from "./Chart";
import type { D05Load, SeriesId } from "./contracts";
import { SERIES_SHORT } from "./contracts";
import { Panel, T, TableAlt, V } from "./shared";
import { fixed, sig } from "./format";

function Network({ load }: { load: D05Load }) {
  const { view } = load;
  const [a, b] = view.series_order;
  return (
    <div className="d05-network" data-testid="d05-hawkes-network">
      <svg
        viewBox="0 0 360 170"
        role="img"
        aria-label="Excitation network: self-loops only; cross-series edges not estimated"
      >
        <title>Excitation network: one univariate fit per series; cross edges not estimated</title>
        <defs>
          <marker
            id="d05-arrow"
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M0,0 L10,5 L0,10 z" className="d05-arrowhead" />
          </marker>
        </defs>
        <path
          d="M118,78 C160,52 200,52 242,78"
          className="d05-edge-missing"
          markerEnd="url(#d05-arrow)"
        />
        <path
          d="M242,98 C200,124 160,124 118,98"
          className="d05-edge-missing"
          markerEnd="url(#d05-arrow)"
        />
        <text x="180" y="48" textAnchor="middle" className="d05-edge-label">
          not estimated
        </text>
        <text x="180" y="140" textAnchor="middle" className="d05-edge-label">
          not estimated
        </text>
        <path
          d="M70,62 C40,10 110,10 88,60"
          className="d05-edge-self"
          markerEnd="url(#d05-arrow)"
        />
        <path
          d="M272,62 C250,10 320,10 290,60"
          className="d05-edge-self"
          markerEnd="url(#d05-arrow)"
        />
        <circle cx="80" cy="88" r="30" className="d05-node" />
        <circle cx="280" cy="88" r="30" className="d05-node" />
        <text x="80" y="92" textAnchor="middle" className="d05-node-label">
          US
        </text>
        <text x="280" y="92" textAnchor="middle" className="d05-node-label">
          India
        </text>
      </svg>
      <ul className="d05-edges">
        {[a, b].map((sid) => {
          const h = view.hawkes.series[sid];
          return (
            <li key={sid} data-edge={`${sid}->${sid}`}>
              {SERIES_SHORT[sid]} → itself: branching ratio n ={" "}
              <V
                load={load}
                ptr={`/hawkes/series/${sid}/branching`}
                v={h.branching}
                label={`${sid} branching ratio`}
                display={fixed(h.branching, 4)}
                formula="alpha / beta"
                check={`n-${sid}`}
              />
            </li>
          );
        })}
        {view.hawkes.cross_edges.map((e, i) => (
          <li key={i} data-edge={`${e.from}->${e.to}`} data-testid="d05-cross-edge">
            {SERIES_SHORT[e.from]} → {SERIES_SHORT[e.to]}:{" "}
            <strong>
              <T
                load={load}
                ptr={`/hawkes/cross_edges/${i}/status`}
                t={e.status}
                label="Cross-series edge"
                check="cross-status"
              />
            </strong>
          </li>
        ))}
      </ul>
      <p className="d05-note" data-testid="d05-cross-note">
        <T
          load={load}
          ptr="/hawkes/cross_note"
          t={view.hawkes.cross_note}
          label="Cross-series note"
        />
      </p>
    </div>
  );
}

export function HawkesView({ load, sid }: { load: D05Load; sid: SeriesId }) {
  const hk = load.view.hawkes;
  const h = hk.series[sid];
  const base = `/hawkes/series/${sid}`;
  return (
    <div className="d05-stack" data-testid="d05-hawkes">
      <Panel title="Excitation network" code="univariate fits">
        <Network load={load} />
      </Panel>
      <Panel
        title={`Kernel φ(t) = α e^(−βt) · ${SERIES_SHORT[sid]}`}
        code={<span data-num-exempt="id">{h.config}</span>}
      >
        <div
          className="d05-flag"
          data-testid="d05-decay-flag"
          data-identified={String(h.decay_identified)}
        >
          {h.decay_identified ? "decay identified" : "decay not identified"} ·{" "}
          <T load={load} ptr={`${base}/decay_note`} t={h.decay_note} label="Decay note" />
        </div>
        <Chart
          title="Exponential excitation kernel over sessions since an exceedance"
          xDomain={[h.kernel.t[0], h.kernel.t[h.kernel.t.length - 1]]}
          yDomain={[0, h.alpha * 1.08]}
          xLabel="sessions since an exceedance"
          yLabel="φ(t), events / session"
          curves={[
            {
              xs: h.kernel.t,
              ys: h.kernel.phi,
              cls: h.decay_identified ? "c-model" : "c-model c-unidentified",
              label: "phi(t) at the bound-constrained beta",
            },
          ]}
          overlay={
            !h.decay_identified ? (
              <span className="d05-chart-tag" data-testid="d05-kernel-unidentified">
                β at its lower bound: decay not identified
              </span>
            ) : null
          }
        />
        <dl className="d05-grid4">
          <div>
            <dt>μ (events / session)</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/mu`}
                v={h.mu}
                label="Baseline mu"
                display={sig(h.mu)}
                check="mu"
              />
            </dd>
          </div>
          <div>
            <dt>α</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/alpha`}
                v={h.alpha}
                label="Excitation alpha"
                display={sig(h.alpha)}
                check="alpha"
              />
            </dd>
          </div>
          <div>
            <dt>β (per session)</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/beta`}
                v={h.beta}
                label="Decay beta"
                display={sig(h.beta)}
                check="beta"
              />{" "}
              (bound{" "}
              <V
                load={load}
                ptr={`${base}/beta_lower_bound`}
                v={h.beta_lower_bound}
                label="Estimator lower bound exp(-2.3)"
                display={sig(h.beta_lower_bound)}
                formula="exp(-2.3)"
              />
              )
            </dd>
          </div>
          <div>
            <dt>Branching ratio n = α/β</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/branching`}
                v={h.branching}
                label="Branching ratio"
                display={fixed(h.branching, 4)}
                formula="alpha / beta"
                check="n"
              />
            </dd>
          </div>
          <div>
            <dt>Expected cascade size 1/(1−n)</dt>
            <dd data-testid="d05-cascade">
              <V
                load={load}
                ptr={`${base}/cascade_size`}
                v={h.cascade_size}
                label="Expected cascade size"
                display={fixed(h.cascade_size, 3)}
                formula="1 / (1 - alpha / beta)"
                check="cascade"
              />
            </dd>
          </div>
          <div>
            <dt>Stationary rate μ/(1−n)</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/stationary_rate`}
                v={h.stationary_rate}
                label="Stationary event rate"
                display={sig(h.stationary_rate)}
                formula="mu / (1 - n)"
                check="rate"
              />
            </dd>
          </div>
          <div>
            <dt>Kernel half-life (sessions)</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/half_life_sessions`}
                v={h.half_life_sessions}
                label="Kernel half-life"
                display={sig(h.half_life_sessions)}
                formula="ln 2 / beta"
                check="half_life"
              />
            </dd>
          </div>
          <div>
            <dt>Event threshold |r|</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/threshold_abs_log_return`}
                v={h.threshold_abs_log_return}
                label="Exceedance threshold (|log return|)"
                display={sig(h.threshold_abs_log_return)}
              />{" "}
              (training quantile{" "}
              <V
                load={load}
                ptr={`${base}/quantile`}
                v={h.quantile}
                label="Threshold quantile"
                display={String(h.quantile)}
              />
              )
            </dd>
          </div>
        </dl>
        <p className="d05-note">
          <T load={load} ptr="/hawkes/events" t={hk.events} label="Events" />.{" "}
          <T load={load} ptr="/hawkes/model" t={hk.model} label="Model" />.
        </p>
      </Panel>
      <Panel
        title="Expected offspring per generation, nᵏ"
        code="computed at the bound-constrained β"
      >
        <div
          className="d05-scroll"
          tabIndex={0}
          role="region"
          aria-label="Offspring per generation"
        >
          <table className="d05-table" data-testid="d05-offspring">
            <thead data-num-exempt="copy">
              <tr>
                <th scope="col">Generation k</th>
                <th scope="col">nᵏ</th>
              </tr>
            </thead>
            <tbody>
              {h.offspring.k.map((k, i) => (
                <tr key={k}>
                  <td>
                    <V
                      load={load}
                      ptr={`${base}/offspring/k/${i}`}
                      v={k}
                      fmt="int"
                      label="Generation"
                    />
                  </td>
                  <td>
                    <V
                      load={load}
                      ptr={`${base}/offspring/n_k/${i}`}
                      v={h.offspring.n_k[i]}
                      label="Expected offspring in generation k"
                      display={fixed(h.offspring.n_k[i], 4)}
                      formula="n^k"
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      <TableAlt summary="Data table: kernel values φ(t)" testid="d05-hawkes-table">
        {() => (
          <table className="d05-table">
            <thead data-num-exempt="copy">
              <tr>
                <th scope="col">t (sessions)</th>
                <th scope="col">φ(t)</th>
              </tr>
            </thead>
            <tbody>
              {h.kernel.t.map((t, i) => (
                <tr key={t}>
                  <td>
                    <V load={load} ptr={`${base}/kernel/t/${i}`} v={t} fmt="int" label="t" />
                  </td>
                  <td>
                    <V
                      load={load}
                      ptr={`${base}/kernel/phi/${i}`}
                      v={h.kernel.phi[i]}
                      label="phi(t)"
                      display={sig(h.kernel.phi[i])}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </TableAlt>
    </div>
  );
}
