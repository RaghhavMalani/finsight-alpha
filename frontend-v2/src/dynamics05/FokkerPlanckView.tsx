import { useEffect, useMemo, useState } from "react";
import { Chart } from "./Chart";
import type { D05Load, SeriesId } from "./contracts";
import { Panel, T, TableAlt, V } from "./shared";
import { fixed, pct, sig, useReducedMotion } from "./format";

const PATH_CLS = ["c-p10", "c-p50", "c-p90"];

export function FokkerPlanckView({ load, sid }: { load: D05Load; sid: SeriesId }) {
  const fp = load.view.fokker_planck.series[sid];
  const base = `/fokker_planck/series/${sid}`;
  const reduced = useReducedMotion();
  const [idx, setIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const last = fp.frames.length - 1;
  useEffect(() => {
    if (!playing || reduced) return;
    const id = window.setInterval(() => {
      setIdx((i) => {
        if (i >= last) {
          setPlaying(false);
          return i;
        }
        return i + 1;
      });
    }, 700);
    return () => window.clearInterval(id);
  }, [playing, reduced, last]);
  useEffect(() => {
    if (reduced) setPlaying(false);
  }, [reduced]);
  const frame = fp.frames[idx];
  const yMax = useMemo(() => {
    const all = fp.frames.flatMap((f) => f.paths.flatMap((p) => p.density ?? []));
    return Math.max(...all, ...fp.holdout_histogram.density, ...fp.stationary.density) * 1.05;
  }, [fp]);
  const h = fp.holdout_histogram;
  return (
    <div className="d05-stack" data-testid="d05-fokker">
      <Panel
        title="Fokker–Planck: OU transition density"
        code={<span data-num-exempt="id">{fp.config}</span>}
      >
        <p className="d05-lede">
          <T
            load={load}
            ptr="/fokker_planck/model"
            t={load.view.fokker_planck.model}
            label="Density model"
          />
          .{" "}
          <T
            load={load}
            ptr="/fokker_planck/caveat"
            t={load.view.fokker_planck.caveat}
            label="Caveat"
          />{" "}
          The grey histogram is the real holdout realisations, so a miscalibrated fit shows.
        </p>
        <div className="d05-controls">
          <label htmlFor={`d05-fp-${sid}`}>
            Time since x₀:{" "}
            <span data-check="fp-t">
              <V
                load={load}
                ptr={`${base}/frames/${idx}/t`}
                v={frame.t}
                fmt="int"
                label="Sessions since x0"
              />
            </span>{" "}
            sessions
          </label>
          <input
            id={`d05-fp-${sid}`}
            type="range"
            min={0}
            max={last}
            step={1}
            value={idx}
            onChange={(e) => {
              setPlaying(false);
              setIdx(Number(e.target.value));
            }}
            aria-valuetext={`${frame.t} sessions`}
            data-testid="d05-fp-slider"
          />
          {reduced ? (
            <span className="d05-note" data-testid="d05-fp-reduced">
              Reduced motion: step with the slider.
            </span>
          ) : (
            <button
              type="button"
              data-testid="d05-fp-play"
              onClick={() => {
                if (idx >= last) setIdx(0);
                setPlaying((p) => !p);
              }}
            >
              {playing ? "Pause" : "Play"}
            </button>
          )}
        </div>
        <Chart
          title="OU transition densities at the selected time, the stationary density and the holdout histogram"
          testid="d05-fp-chart"
          height={260}
          xDomain={[fp.grid[0], fp.grid[fp.grid.length - 1]]}
          yDomain={[0, yMax]}
          xLabel="x = ln v (annualized variance)"
          yLabel="density"
          bars={h.density.map((d, i) => ({ x0: h.edges[i], x1: h.edges[i + 1], y: d }))}
          curves={[
            {
              xs: fp.grid,
              ys: fp.stationary.density,
              cls: "c-stationary",
              label: "stationary density",
            },
            ...frame.paths
              .map((p, j) => ({
                xs: fp.grid,
                ys: p.density ?? [],
                cls: PATH_CLS[j],
                label: `density from x0 percentile ${fp.x0_percentiles[j]}`,
              }))
              .filter((c) => c.ys.length),
          ]}
          markers={fp.x0.map((x, j) => ({
            x,
            cls: PATH_CLS[j],
            label: `x0 at percentile ${fp.x0_percentiles[j]}`,
          }))}
        />
        <div className="d05-legend" aria-hidden="true">
          {fp.x0_percentiles.map((q, j) => (
            <span key={j}>
              <span className="d05-dot" data-c={PATH_CLS[j].slice(2)} /> from p
              <V
                load={load}
                ptr={`${base}/x0_percentiles/${j}`}
                v={q}
                fmt="int"
                label="Percentile of x0"
              />
            </span>
          ))}
          <span className="d05-dot" data-c="stationary" /> stationary
          <span className="d05-dot" data-c="hist" /> holdout realisations
        </div>
        {frame.t === 0 && (
          <p className="d05-note" data-testid="d05-fp-point-mass">
            At t = 0 each density is a point mass at its x₀ (variance 0); no curve is drawn.
          </p>
        )}
        <div
          className="d05-scroll"
          tabIndex={0}
          role="region"
          aria-label="Density moments at the selected time"
        >
          <table className="d05-table" data-testid="d05-fp-moments">
            <thead data-num-exempt="copy">
              <tr>
                <th scope="col">Start</th>
                <th scope="col">x₀ = ln v</th>
                <th scope="col">x₀ as vol</th>
                <th scope="col">Mean at t</th>
                <th scope="col">Variance at t</th>
              </tr>
            </thead>
            <tbody>
              {frame.paths.map((p, j) => (
                <tr key={j} data-path={j}>
                  <th scope="row">
                    p
                    <V
                      load={load}
                      ptr={`${base}/x0_percentiles/${j}`}
                      v={fp.x0_percentiles[j]}
                      fmt="int"
                      label="Percentile of x0"
                    />
                  </th>
                  <td>
                    <V
                      load={load}
                      ptr={`${base}/x0/${j}`}
                      v={fp.x0[j]}
                      label="x0"
                      display={fixed(fp.x0[j], 4)}
                      check={`fp-x0-${j}`}
                    />
                  </td>
                  <td>
                    <V
                      load={load}
                      ptr={`${base}/x0_vol/${j}`}
                      v={fp.x0_vol[j]}
                      label="x0 as annualized vol"
                      display={pct(fp.x0_vol[j])}
                    />
                  </td>
                  <td>
                    <V
                      load={load}
                      ptr={`${base}/frames/${idx}/paths/${j}/mean`}
                      v={p.mean}
                      label="Model mean at t"
                      display={fixed(p.mean, 4)}
                      formula="mu + (x0 - mu) exp(-theta t)"
                      check={`fp-mean-${j}`}
                    />
                  </td>
                  <td>
                    <V
                      load={load}
                      ptr={`${base}/frames/${idx}/paths/${j}/var`}
                      v={p.var}
                      label="Model variance at t"
                      display={fixed(p.var, 4)}
                      formula="sigma^2 (1 - exp(-2 theta t)) / (2 theta)"
                      check={`fp-var-${j}`}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <dl className="d05-kv-list">
          <div>
            <dt>Fitted θ, μ, σ (per session)</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/theta`}
                v={fp.theta}
                label="theta"
                display={sig(fp.theta)}
                check="theta"
              />
              ,{" "}
              <V
                load={load}
                ptr={`${base}/mu`}
                v={fp.mu}
                label="mu"
                display={sig(fp.mu)}
                check="mu"
              />
              ,{" "}
              <V
                load={load}
                ptr={`${base}/sigma`}
                v={fp.sigma}
                label="sigma"
                display={sig(fp.sigma)}
                check="sigma"
              />
            </dd>
          </div>
          <div>
            <dt>Stationary mean, variance</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/stationary/mean`}
                v={fp.stationary.mean}
                label="Stationary mean"
                display={fixed(fp.stationary.mean, 4)}
              />
              ,{" "}
              <V
                load={load}
                ptr={`${base}/stationary/var`}
                v={fp.stationary.var}
                label="Stationary variance"
                display={fixed(fp.stationary.var, 4)}
                formula="sigma^2 / (2 theta)"
              />
            </dd>
          </div>
          <div>
            <dt>Holdout realisations</dt>
            <dd>
              <V
                load={load}
                ptr={`${base}/holdout_histogram/n`}
                v={h.n}
                fmt="int"
                label="Holdout realisations"
                check="hist_n"
              />{" "}
              —{" "}
              <T
                load={load}
                ptr={`${base}/holdout_histogram/what`}
                t={h.what}
                label="What the histogram is"
              />
            </dd>
          </div>
          <div>
            <dt>x₀ rule</dt>
            <dd>
              <T load={load} ptr={`${base}/x0_rule`} t={fp.x0_rule} label="x0 rule" />
            </dd>
          </div>
        </dl>
      </Panel>
      <TableAlt
        summary="Data table: mean and variance at every frame, and the holdout histogram"
        testid="d05-fp-table"
      >
        {() => (
          <>
            <table className="d05-table">
              <thead data-num-exempt="copy">
                <tr>
                  <th scope="col">t (sessions)</th>
                  <th scope="col">Start</th>
                  <th scope="col">Mean</th>
                  <th scope="col">Variance</th>
                </tr>
              </thead>
              <tbody>
                {fp.frames.flatMap((f, i) =>
                  f.paths.map((p, j) => (
                    <tr key={`${i}-${j}`}>
                      <td>
                        <V load={load} ptr={`${base}/frames/${i}/t`} v={f.t} fmt="int" label="t" />
                      </td>
                      <td>
                        p
                        <V
                          load={load}
                          ptr={`${base}/x0_percentiles/${j}`}
                          v={fp.x0_percentiles[j]}
                          fmt="int"
                          label="Percentile"
                        />
                      </td>
                      <td>
                        <V
                          load={load}
                          ptr={`${base}/frames/${i}/paths/${j}/mean`}
                          v={p.mean}
                          label="Mean"
                          display={fixed(p.mean, 4)}
                        />
                      </td>
                      <td>
                        <V
                          load={load}
                          ptr={`${base}/frames/${i}/paths/${j}/var`}
                          v={p.var}
                          label="Variance"
                          display={fixed(p.var, 4)}
                        />
                      </td>
                    </tr>
                  )),
                )}
              </tbody>
            </table>
            <table className="d05-table">
              <thead data-num-exempt="copy">
                <tr>
                  <th scope="col">Bin from</th>
                  <th scope="col">Bin to</th>
                  <th scope="col">Count</th>
                  <th scope="col">Density</th>
                </tr>
              </thead>
              <tbody>
                {h.counts.map((c, i) => (
                  <tr key={i}>
                    <td>
                      <V
                        load={load}
                        ptr={`${base}/holdout_histogram/edges/${i}`}
                        v={h.edges[i]}
                        label="Bin from"
                        display={fixed(h.edges[i], 3)}
                      />
                    </td>
                    <td>
                      <V
                        load={load}
                        ptr={`${base}/holdout_histogram/edges/${i + 1}`}
                        v={h.edges[i + 1]}
                        label="Bin to"
                        display={fixed(h.edges[i + 1], 3)}
                      />
                    </td>
                    <td>
                      <V
                        load={load}
                        ptr={`${base}/holdout_histogram/counts/${i}`}
                        v={c}
                        fmt="int"
                        label="Count"
                      />
                    </td>
                    <td>
                      <V
                        load={load}
                        ptr={`${base}/holdout_histogram/density/${i}`}
                        v={h.density[i]}
                        label="Density"
                        display={fixed(h.density[i], 4)}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </TableAlt>
    </div>
  );
}
