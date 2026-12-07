import type { D05Load, SeriesId } from "./contracts";
import { SERIES_SHORT } from "./contracts";
import { Panel, T, V } from "./shared";
import { fixed } from "./format";

/** Header copy bound to the exported spec value, so a spec change cannot leave a stale label. */
const pctLabel = (x: number) => `${Math.round(x * 100)}%`;

/** Holdout scoreboard for one published series, read from the frozen holdout files via the export. */
export function Scoreboard({ load, sid }: { load: D05Load; sid: SeriesId }) {
  const { view } = load;
  const sb = view.scoreboard.series[sid];
  const base = `/scoreboard/series/${sid}`;
  const agree = view.local_only_replication.series[sid];
  return (
    <div className="d05-stack" data-testid="d05-scoreboard" data-series={sid}>
      <Panel
        title={`Verdict · ${SERIES_SHORT[sid]}`}
        code={
          <>
            holdout · block{" "}
            <V
              load={load}
              ptr="/scoreboard/block"
              v={view.scoreboard.block}
              fmt="int"
              label="Decisive bootstrap block"
            />
          </>
        }
      >
        <div className="d05-verdict">
          <div className="d05-verdict-label" data-label={sb.label}>
            <T load={load} ptr={`${base}/label`} t={sb.label} label="Verdict" check="label" />
            <span className="d05-tag" data-testid="d05-verdict-exploratory">
              EXPLORATORY
            </span>
          </div>
          <dl className="d05-grid4">
            <div>
              <dt>SPA p (consistent)</dt>
              <dd>
                <V
                  load={load}
                  ptr={`${base}/spa_p`}
                  v={sb.spa_p}
                  label="SPA consistent p"
                  display={fixed(sb.spa_p, 4)}
                  check="spa_p"
                />
              </dd>
            </div>
            <div>
              <dt>SPA p, Holm</dt>
              <dd>
                <V
                  load={load}
                  ptr={`${base}/spa_p_holm`}
                  v={sb.spa_p_holm}
                  label="SPA p, Holm-adjusted across series"
                  display={fixed(sb.spa_p_holm, 4)}
                  check="spa_p_holm"
                />
              </dd>
            </div>
            <div>
              <dt>Benchmark MCS p</dt>
              <dd>
                <V
                  load={load}
                  ptr={`${base}/benchmark_mcs_p`}
                  v={sb.benchmark_mcs_p}
                  label="Benchmark MCS p"
                  display={fixed(sb.benchmark_mcs_p, 4)}
                  check="benchmark_mcs_p"
                />
              </dd>
            </div>
            <div>
              <dt>Benchmark MCS p, Holm</dt>
              <dd>
                <V
                  load={load}
                  ptr={`${base}/benchmark_mcs_p_holm`}
                  v={sb.benchmark_mcs_p_holm}
                  label="Benchmark MCS p, Holm-adjusted"
                  display={fixed(sb.benchmark_mcs_p_holm, 4)}
                  check="benchmark_mcs_p_holm"
                />
              </dd>
            </div>
          </dl>
          <p className="d05-note">
            Benchmark:{" "}
            <span data-num-exempt="id">
              <code>{sb.benchmark}</code>
            </span>
            . General label (published scope):{" "}
            <T
              load={load}
              ptr="/scoreboard/general"
              t={view.scoreboard.general}
              label="General label"
              check="general"
            />
          </p>
          <p className="d05-note">
            Rule:{" "}
            <T
              load={load}
              ptr="/scoreboard/general_rule"
              t={view.scoreboard.general_rule}
              label="General rule"
            />
          </p>
          <p className="d05-note">
            Theory versus HAR:{" "}
            <T
              load={load}
              ptr={`${base}/theory_vs_har`}
              t={sb.theory_vs_har}
              label="Theory versus HAR"
              check="theory_vs_har"
            />
            . Local-only replication (labels only):{" "}
            <span data-testid="d05-local-only" data-agreement={agree}>
              <T
                load={load}
                ptr={`/local_only_replication/series/${sid}`}
                t={agree}
                label="Local-only replication agreement"
                check="local_only"
              />
            </span>
          </p>
          <p className="d05-note">
            <T
              load={load}
              ptr="/local_only_replication/note"
              t={view.local_only_replication.note}
              label="Local-only note"
            />
          </p>
        </div>
      </Panel>

      <Panel
        title="Holdout finalists"
        code={
          <>
            <V
              load={load}
              ptr={`${base}/rows/0/n`}
              v={sb.rows[0].n}
              fmt="int"
              label="Holdout origins scored"
            />{" "}
            origins · sorted by QLIKE
          </>
        }
      >
        <div className="d05-scroll" tabIndex={0} role="region" aria-label="Holdout finalists table">
          <table className="d05-table" data-testid="d05-score-table">
            <thead data-num-exempt="copy">
              <tr>
                <th scope="col">Configuration</th>
                <th scope="col">Role</th>
                <th scope="col">QLIKE</th>
                <th scope="col">Dev QLIKE</th>
                <th scope="col">RMSE (vol)</th>
                <th scope="col">
                  {pctLabel(view.scoreboard.nominal_coverage)} coverage [
                  {pctLabel(view.scoreboard.coverage_ci)} CI]
                </th>
                <th scope="col">Calibration</th>
                <th scope="col">MCS p</th>
                <th scope="col">In {pctLabel(1 - view.scoreboard.mcs_alpha)} MCS</th>
                <th scope="col">Stability</th>
              </tr>
            </thead>
            <tbody>
              {sb.rows.map((row, i) => {
                const p = `${base}/rows/${i}`;
                return (
                  <tr key={row.config} data-config={row.config}>
                    <th scope="row" data-num-exempt="id">
                      <code>{row.config}</code>
                    </th>
                    <td data-num-exempt="id">{row.roles.join(" + ")}</td>
                    <td>
                      <V
                        load={load}
                        ptr={`${p}/qlike`}
                        v={row.qlike}
                        label={`${row.config} holdout QLIKE`}
                        display={fixed(row.qlike, 4)}
                        check="qlike"
                      />
                    </td>
                    <td>
                      <V
                        load={load}
                        ptr={`${p}/dev_qlike`}
                        v={row.dev_qlike}
                        label={`${row.config} pooled development QLIKE`}
                        display={fixed(row.dev_qlike, 4)}
                        check="dev_qlike"
                      />
                    </td>
                    <td>
                      <V
                        load={load}
                        ptr={`${p}/rmse_vol`}
                        v={row.rmse_vol}
                        label={`${row.config} RMSE (vol)`}
                        display={fixed(row.rmse_vol, 4)}
                        check="rmse_vol"
                      />
                    </td>
                    <td>
                      <V
                        load={load}
                        ptr={`${p}/coverage`}
                        v={row.coverage}
                        label={`${row.config} empirical coverage`}
                        display={fixed(row.coverage, 3)}
                        check="coverage"
                      />{" "}
                      [
                      <V
                        load={load}
                        ptr={`${p}/coverage_ci/0`}
                        v={row.coverage_ci[0]}
                        label={`${row.config} coverage CI low`}
                        display={fixed(row.coverage_ci[0], 3)}
                        check="ci_lo"
                      />
                      ,{" "}
                      <V
                        load={load}
                        ptr={`${p}/coverage_ci/1`}
                        v={row.coverage_ci[1]}
                        label={`${row.config} coverage CI high`}
                        display={fixed(row.coverage_ci[1], 3)}
                        check="ci_hi"
                      />
                      ]
                    </td>
                    <td>
                      <T
                        load={load}
                        ptr={`${p}/calibration`}
                        t={row.calibration}
                        label={`${row.config} calibration`}
                        check="calibration"
                      />
                    </td>
                    <td>
                      <V
                        load={load}
                        ptr={`${p}/mcs_p`}
                        v={row.mcs_p}
                        label={`${row.config} MCS p (block 60)`}
                        display={fixed(row.mcs_p, 4)}
                        check="mcs_p"
                      />
                    </td>
                    <td data-check="in_mcs">{row.in_mcs ? "yes" : "no"}</td>
                    <td>
                      <T
                        load={load}
                        ptr={`${p}/stability`}
                        t={row.stability}
                        label={`${row.config} stability`}
                        check="stability"
                      />{" "}
                      (
                      <V
                        load={load}
                        ptr={`${p}/beats_benchmark_folds`}
                        v={row.beats_benchmark_folds}
                        fmt="int"
                        label={`${row.config} folds beating the benchmark`}
                        check="folds_beat"
                      />
                      /
                      <V
                        load={load}
                        ptr={`${p}/folds`}
                        v={row.folds}
                        fmt="int"
                        label="Development folds"
                      />
                      )
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="d05-note">
          <T
            load={load}
            ptr={`${base}/stability_note`}
            t={sb.stability_note}
            label="Stability note"
          />
        </p>
        <p className="d05-note">
          <T
            load={load}
            ptr={`${base}/superior_set_basis`}
            t={sb.superior_set_basis}
            label="Superior set basis"
          />
        </p>
      </Panel>

      <Panel title="Bootstrap block sensitivity" code="reported, never decisive">
        <div className="d05-scroll" tabIndex={0} role="region" aria-label="Block sensitivity table">
          <table className="d05-table" data-testid="d05-sensitivity">
            <thead data-num-exempt="copy">
              <tr>
                <th scope="col">Mean block</th>
                <th scope="col">SPA p</th>
                <th scope="col">Benchmark MCS p</th>
                <th scope="col">MCS excludes</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(sb.sensitivity)
                .sort((a, b) => Number(a[0]) - Number(b[0]))
                .map(([block, s]) => {
                  const p = `${base}/sensitivity/${block}`;
                  return (
                    <tr key={block} data-block={block}>
                      <th scope="row">
                        <V
                          load={load}
                          ptr={p}
                          v={Number(block)}
                          fmt="int"
                          label="Bootstrap mean block"
                          formula="the member name of this sensitivity entry"
                        />
                        {s.decisive ? " (decisive)" : ""}
                      </th>
                      <td>
                        <V
                          load={load}
                          ptr={`${p}/spa_p`}
                          v={s.spa_p}
                          label={`SPA p at block ${block}`}
                          display={fixed(s.spa_p, 4)}
                          check="spa_p"
                        />
                      </td>
                      <td>
                        <V
                          load={load}
                          ptr={`${p}/benchmark_mcs_p`}
                          v={s.benchmark_mcs_p}
                          label={`Benchmark MCS p at block ${block}`}
                          display={fixed(s.benchmark_mcs_p, 4)}
                          check="mcs_p"
                        />
                      </td>
                      <td data-num-exempt="id" data-check="excluded">
                        {s.mcs_excluded.length ? s.mcs_excluded.join(", ") : "none"}
                      </td>
                    </tr>
                  );
                })}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
