import { Chart, type Curve, type Dot } from "./Chart";
import type { D05Load, SeriesId } from "./contracts";
import { SERIES_SHORT } from "./contracts";
import { Panel, T, TableAlt, V } from "./shared";
import { fixed, pct, sig } from "./format";

export function RegimeSweepView({ load, sid }: { load: D05Load; sid: SeriesId }) {
  const g = load.view.regime[sid];
  const base = `/regime/${sid}`;
  const xs = g.sweep.map((s) => s.c1);
  const dots: Dot[] = g.sweep.flatMap((s) =>
    s.fixed_points
      .filter((f) => f.in_support)
      .map((f) => ({
        x: s.c1,
        y: f.z,
        cls: f.stable ? "d-stable" : "d-unstable",
        hollow: !f.stable,
        label: `${f.stable ? "stable" : "unstable"} fixed point`,
      })),
  );
  const branches = Math.max(...g.sweep.map((s) => s.fixed_points.length));
  const curves: Curve[] = [
    { xs, ys: xs.map(() => g.zmin), cls: "c-support", label: "fitted support, lower edge" },
    { xs, ys: xs.map(() => g.zmax), cls: "c-support", label: "fitted support, upper edge" },
    ...Array.from({ length: branches }, (_, j) => ({
      xs,
      ys: g.sweep.map((s) => {
        const f = s.fixed_points[j];
        return f && f.in_support ? f.z : null;
      }),
      cls: "c-branch",
      label: `fixed-point branch ${j + 1} inside the support`,
    })),
  ];
  const pad = (g.zmax - g.zmin) * 0.06;
  return (
    <div className="d05-stack" data-testid="d05-regime">
      <Panel
        title={`Regime-instability sweep · ${SERIES_SHORT[sid]}`}
        code={<span data-num-exempt="id">{g.config}</span>}
      >
        <p className="d05-lede">
          Map: <T load={load} ptr={`${base}/map`} t={g.map} label="Map" />
        </p>
        <p className="d05-lede">
          Fixed points solve p(z*) = z*; a fixed point is stable when |p′(z*)| &lt; 1. The sweep
          varies the persistence coefficient c₁; only the fitted point is estimated, and the rest of
          the sweep is a counterfactual. Interval:{" "}
          <T load={load} ptr={`${base}/interval_rule`} t={g.interval_rule} label="Interval rule" />
        </p>
        <p
          className="d05-statement"
          data-testid="d05-regime-statement"
          data-bifurcation={String(g.bifurcation_in_interval)}
          data-linear={String(g.linear)}
        >
          <T
            load={load}
            ptr={`${base}/statement`}
            t={g.statement}
            label="Sweep statement"
            check="statement"
          />
        </p>
        <Chart
          title="Fixed points inside the fitted support as the persistence coefficient varies"
          height={260}
          xDomain={[xs[0], xs[xs.length - 1]]}
          yDomain={[g.zmin - pad, g.zmax + pad]}
          xLabel="c₁ (persistence coefficient)"
          yLabel="z* (standardised)"
          curves={curves}
          dots={dots}
          markers={[{ x: g.c1, cls: "m-fit", label: "fitted c1 (the only estimated point)" }]}
        />
        <div className="d05-legend" aria-hidden="true">
          <span className="d05-dot" data-c="stable" /> stable fixed point
          <span className="d05-dot" data-c="unstable" /> unstable fixed point
          <span className="d05-dot" data-c="support" /> fitted support
          <span className="d05-dot" data-c="fit" /> fitted c₁
        </div>
        <dl className="d05-grid4">
          <div>
            <dt>Fitted c₁</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/c1`}
                v={g.c1}
                label="Fitted c1"
                display={fixed(g.c1, 4)}
                check="c1"
              />
            </dd>
          </div>
          <div>
            <dt>HAC SE</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/c1_se_hac`}
                v={g.c1_se_hac}
                label="HAC SE used for the sweep"
                display={fixed(g.c1_se_hac, 4)}
                check="se"
              />
            </dd>
          </div>
          <div>
            <dt>Sweep interval</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/interval/0`}
                v={g.interval[0]}
                label="Sweep low"
                display={fixed(g.interval[0], 4)}
                formula="c1 - 1.96 SE"
                check="lo"
              />{" "}
              to{" "}
              <V
                load={load}
                ptr={`${base}/interval/1`}
                v={g.interval[1]}
                label="Sweep high"
                display={fixed(g.interval[1], 4)}
                formula="c1 + 1.96 SE"
                check="hi"
              />
            </dd>
          </div>
          <div>
            <dt>Fitted support z</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/zmin`}
                v={g.zmin}
                label="zmin"
                display={fixed(g.zmin, 3)}
              />{" "}
              to{" "}
              <V
                load={load}
                ptr={`${base}/zmax`}
                v={g.zmax}
                label="zmax"
                display={fixed(g.zmax, 3)}
              />
            </dd>
          </div>
        </dl>
        <p className="d05-note">
          Coefficients (<span data-num-exempt="id">{g.feature_names.join(", ")}</span>):{" "}
          {g.coefficients.map((c, i) => (
            <span key={i}>
              {i ? ", " : ""}
              <V
                load={load}
                ptr={`${base}/coefficients/${i}`}
                v={c}
                label={`Coefficient ${g.feature_names[i]}`}
                display={sig(c)}
                check={`coef-${i}`}
              />
            </span>
          ))}
          . SE basis: <T load={load} ptr={`${base}/se_basis`} t={g.se_basis} label="SE basis" />.
        </p>
      </Panel>
      <Panel title="Fixed points of the fitted map" code="estimated point only">
        <div
          className="d05-scroll"
          tabIndex={0}
          role="region"
          aria-label="Fixed points of the fitted map"
        >
          <table className="d05-table" data-testid="d05-fixed-points">
            <thead data-num-exempt="copy">
              <tr>
                <th scope="col">z*</th>
                <th scope="col">ln v*</th>
                <th scope="col">vol*</th>
                <th scope="col">p′(z*)</th>
                <th scope="col">Stability</th>
                <th scope="col">Where</th>
              </tr>
            </thead>
            <tbody>
              {g.fitted_fixed_points.map((f, i) => {
                const p = `${base}/fitted_fixed_points/${i}`;
                return (
                  <tr
                    key={i}
                    data-fixed-point={i}
                    data-stable={String(f.stable)}
                    data-in-support={String(f.in_support)}
                  >
                    <td>
                      <V
                        load={load}
                        ptr={`${p}/z`}
                        v={f.z}
                        label="Fixed point z*"
                        display={fixed(f.z, 4)}
                        check="z"
                      />
                    </td>
                    <td>
                      <V
                        load={load}
                        ptr={`${p}/log_var`}
                        v={f.log_var}
                        label="Fixed point ln v"
                        display={fixed(f.log_var, 4)}
                        formula="m + s z*"
                      />
                    </td>
                    <td>
                      <V
                        load={load}
                        ptr={`${p}/vol`}
                        v={f.vol}
                        label="Fixed point annualized vol"
                        display={pct(f.vol)}
                        formula="exp((m + s z*) / 2)"
                      />
                    </td>
                    <td>
                      <V
                        load={load}
                        ptr={`${p}/slope`}
                        v={f.slope}
                        label="Map slope at the fixed point"
                        display={fixed(f.slope, 4)}
                        check="slope"
                      />
                    </td>
                    <td data-check="stability">{f.stable ? "stable" : "unstable"}</td>
                    <td data-check="where">
                      {f.in_support
                        ? "inside the fitted support"
                        : f.in_clip
                          ? "outside the fitted support (not drawn)"
                          : "outside the support and beyond the clip: not a fixed point of the fitted, clipped map"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Panel>
      <TableAlt summary="Data table: the whole sweep" testid="d05-regime-table">
        {() => (
          <table className="d05-table">
            <thead data-num-exempt="copy">
              <tr>
                <th scope="col">c₁</th>
                <th scope="col">Fixed points z* (stability, where)</th>
              </tr>
            </thead>
            <tbody>
              {g.sweep.map((s, i) => (
                <tr key={i}>
                  <td>
                    <V
                      load={load}
                      ptr={`${base}/sweep/${i}/c1`}
                      v={s.c1}
                      label="c1"
                      display={fixed(s.c1, 4)}
                    />
                  </td>
                  <td>
                    {s.fixed_points.map((f, j) => (
                      <span key={j}>
                        {j ? "; " : ""}
                        <V
                          load={load}
                          ptr={`${base}/sweep/${i}/fixed_points/${j}/z`}
                          v={f.z}
                          label="z*"
                          display={fixed(f.z, 4)}
                        />{" "}
                        ({f.stable ? "stable" : "unstable"},{" "}
                        {f.in_support ? "in support" : "outside support"})
                      </span>
                    ))}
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
