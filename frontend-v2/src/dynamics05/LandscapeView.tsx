import { Chart } from "./Chart";
import type { D05Load, LandscapeModel, SeriesId } from "./contracts";
import { Panel, T, TableAlt, V } from "./shared";
import { fixed, sig } from "./format";

type Key = "ou" | "sindy" | "heston";
const TITLES: Record<Key, string> = {
  ou: "OU finalist · log-variance drift",
  sindy: "SINDy finalist · map increment per step (standardised)",
  heston: "Heston finalist · CIR mean drift",
};
const X_LABEL: Record<Key, string> = {
  ou: "x = ln v (annualized variance)",
  sindy: "z = (ln v − m) / s",
  heston: "v (annualized variance)",
};

function ModelPanel({
  load,
  sid,
  k,
  stableZ,
}: {
  load: D05Load;
  sid: SeriesId;
  k: Key;
  stableZ: number | null;
}) {
  const m: LandscapeModel = load.view.landscape.series[sid][k];
  const base = `/landscape/series/${sid}/${k}`;
  const g = m.grid;
  const umax = Math.max(...g.u);
  const minX = k === "sindy" ? stableZ : (m.minimum ?? null);
  return (
    <Panel
      title={TITLES[k]}
      code={<span data-num-exempt="id">{m.config}</span>}
      testid={`d05-landscape-${k}`}
    >
      <Chart
        title={`Potential U of the ${k} finalist inside its support`}
        xDomain={[g.x[0], g.x[g.x.length - 1]]}
        yDomain={[0, umax * 1.05 || 1]}
        xLabel={X_LABEL[k]}
        yLabel="U (relative)"
        curves={[{ xs: g.x, ys: g.u, cls: "c-model", label: "U, defined up to a constant" }]}
        markers={
          minX != null ? [{ x: minX, cls: "m-eq", label: "minimum of U (stable equilibrium)" }] : []
        }
      />
      <dl className="d05-kv-list">
        <div>
          <dt>Support drawn</dt>
          <dd>
            <V
              load={load}
              ptr={`${base}/support/0`}
              v={m.support[0]}
              label="Support low"
              display={sig(m.support[0])}
              check="support_lo"
            />{" "}
            to{" "}
            <V
              load={load}
              ptr={`${base}/support/1`}
              v={m.support[1]}
              label="Support high"
              display={sig(m.support[1])}
              check="support_hi"
            />
          </dd>
        </div>
        <div>
          <dt>Support rule</dt>
          <dd>
            <T load={load} ptr={`${base}/support_rule`} t={m.support_rule} label="Support rule" />
          </dd>
        </div>
        <div>
          <dt>Drift</dt>
          <dd>
            <T load={load} ptr={`${base}/drift`} t={m.drift} label="Drift" />
          </dd>
        </div>
        <div>
          <dt>Potential</dt>
          <dd>
            <T load={load} ptr={`${base}/potential`} t={m.potential} label="Potential" />
          </dd>
        </div>
        {k === "ou" && (
          <div>
            <dt>Fitted θ, μ, σ (per session)</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/theta`}
                v={m.theta}
                label="OU theta"
                display={sig(m.theta!)}
                check="theta"
              />
              ,{" "}
              <V
                load={load}
                ptr={`${base}/mu`}
                v={m.mu}
                label="OU mu"
                display={sig(m.mu!)}
                check="mu"
              />
              ,{" "}
              <V
                load={load}
                ptr={`${base}/sigma`}
                v={m.sigma}
                label="OU sigma"
                display={sig(m.sigma!)}
                check="sigma"
              />
            </dd>
          </div>
        )}
        {k === "heston" && (
          <div>
            <dt>Fitted κ (per year), θ (annualized variance)</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/kappa`}
                v={m.kappa}
                label="Heston kappa"
                display={sig(m.kappa!)}
                check="kappa"
              />
              ,{" "}
              <V
                load={load}
                ptr={`${base}/theta`}
                v={m.theta}
                label="Heston theta"
                display={sig(m.theta!)}
                check="theta"
              />
            </dd>
          </div>
        )}
        {k === "sindy" && (
          <div>
            <dt>Coefficients c₀…</dt>
            <dd>
              {m.coefficients!.map((c, i) => (
                <span key={i}>
                  {i ? ", " : ""}
                  <V
                    load={load}
                    ptr={`${base}/coefficients/${i}`}
                    v={c}
                    label={`SINDy coefficient ${i}`}
                    display={sig(c)}
                    check={`c${i}`}
                  />
                </span>
              ))}{" "}
              — <T load={load} ptr={`${base}/shape`} t={m.shape} label="Shape" check="shape" />
            </dd>
          </div>
        )}
      </dl>
      <TableAlt summary={`Data table: U on the ${k} grid`} testid={`d05-landscape-${k}-table`}>
        {() => (
          <table className="d05-table">
            <thead data-num-exempt="copy">
              <tr>
                <th scope="col">{k === "sindy" ? "z" : k === "ou" ? "x = ln v" : "v"}</th>
                <th scope="col">U (relative)</th>
                <th scope="col">Drift</th>
              </tr>
            </thead>
            <tbody>
              {g.x.map((x, i) => (
                <tr key={i}>
                  <td>
                    <V
                      load={load}
                      ptr={`${base}/grid/x/${i}`}
                      v={x}
                      label="Grid state"
                      display={fixed(x, 4)}
                    />
                  </td>
                  <td>
                    <V
                      load={load}
                      ptr={`${base}/grid/u/${i}`}
                      v={g.u[i]}
                      label="Potential"
                      display={sig(g.u[i])}
                    />
                  </td>
                  <td>
                    <V
                      load={load}
                      ptr={`${base}/grid/drift/${i}`}
                      v={g.drift[i]}
                      label="Drift"
                      display={sig(g.drift[i])}
                    />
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

export function LandscapeView({ load, sid }: { load: D05Load; sid: SeriesId }) {
  const reg = load.view.regime[sid];
  const stable = reg.fitted_fixed_points.find((f) => f.in_support && f.stable);
  const linear = load.view.landscape.series[sid].sindy.linear;
  return (
    <div className="d05-stack" data-testid="d05-landscape">
      <p className="d05-lede">
        U(x) = −∫ drift dx for each fitted finalist.{" "}
        <T
          load={load}
          ptr="/landscape/caveat"
          t={load.view.landscape.caveat}
          label="Landscape caveat"
        />{" "}
        Each model has its own state variable and time unit, so the three panels are not on a common
        axis.
        {linear && (
          <span data-testid="d05-landscape-linear">
            {" "}
            This series' SINDy finalist is linear AR(1), so its potential is a parabola.
          </span>
        )}
      </p>
      <div className="d05-grid3">
        {(["ou", "sindy", "heston"] as const).map((k) => (
          <ModelPanel key={k} load={load} sid={sid} k={k} stableZ={stable?.z ?? null} />
        ))}
      </div>
    </div>
  );
}
