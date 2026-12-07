import type { D05Load, SeriesId } from "./contracts";
import { SERIES_SHORT } from "./contracts";
import { T, V } from "./shared";
import { fixed } from "./format";

const SERIES: SeriesId[] = ["us_market", "in_market"];

/**
 * What a reader must see before any verdict: how close each Holm-adjusted SPA p sits to alpha
 * against its own bootstrap noise, and whether the local-only replication agrees. Shown on every
 * view; every figure is a pointer into the pinned export, and the preregistered labels stand.
 */
export function ReadFirst({ load }: { load: D05Load }) {
  const { view } = load;
  const nt = view.near_threshold;
  const rep = view.local_only_replication;
  return (
    <section className="d05-readfirst" data-testid="d05-read-first" aria-labelledby="d05-rf-title">
      <h3 id="d05-rf-title">Read before the verdicts</h3>
      <ul>
        {SERIES.map((sid) => {
          const s = nt.series[sid];
          const b = `/near_threshold/series/${sid}`;
          const label = view.scoreboard.series[sid].label;
          return (
            <li
              key={`nt-${sid}`}
              data-testid="d05-near-threshold"
              data-series={sid}
              data-near={String(s.near)}
              className={s.near ? "d05-rf-alert" : undefined}
            >
              <span className="d05-rf-tag">{s.near ? "NEAR THRESHOLD" : "CLEAR OF THRESHOLD"}</span>
              <span>
                <strong>{SERIES_SHORT[sid]}</strong> ·{" "}
                <T
                  load={load}
                  ptr={`/scoreboard/series/${sid}/label`}
                  t={label}
                  label="Verdict"
                  check="nt-label"
                />
                : Holm SPA p{" "}
                <V
                  load={load}
                  ptr={`${b}/spa_p_holm`}
                  v={s.spa_p_holm}
                  label="SPA p, Holm-adjusted"
                  display={fixed(s.spa_p_holm, 4)}
                  check="nt-p"
                />{" "}
                against α{" "}
                <V
                  load={load}
                  ptr={`${b}/alpha`}
                  v={s.alpha}
                  label="SPA alpha"
                  display={fixed(s.alpha, 2)}
                  check="nt-alpha"
                />
                , a margin of{" "}
                <V
                  load={load}
                  ptr={`${b}/margin`}
                  v={s.margin}
                  label="alpha minus Holm SPA p"
                  display={fixed(s.margin, 4)}
                  formula="alpha − spa_p_holm"
                  check="nt-margin"
                />
                ; one Monte Carlo SE of the Holm p is{" "}
                <V
                  load={load}
                  ptr={`${b}/mc_se_holm`}
                  v={s.mc_se_holm}
                  label="Monte Carlo SE of the Holm-adjusted SPA p"
                  display={fixed(s.mc_se_holm, 4)}
                  formula="holm_multiplier × sqrt(spa_p (1 − spa_p) / reps)"
                  check="nt-se"
                />
                . Raw{" "}
                <V
                  load={load}
                  ptr={`${b}/count`}
                  v={s.count}
                  fmt="int"
                  label="Bootstrap draws at or beyond the statistic"
                  formula="spa_p × reps"
                  check="nt-count"
                />{" "}
                of{" "}
                <V
                  load={load}
                  ptr={`${b}/reps`}
                  v={s.reps}
                  fmt="int"
                  label="Bootstrap replications"
                />{" "}
                draws against a cut at{" "}
                <V
                  load={load}
                  ptr={`${b}/count_cut`}
                  v={s.count_cut}
                  fmt="int"
                  label="Draw count at which the Holm p reaches alpha"
                  formula="alpha / holm_multiplier × reps"
                  check="nt-cut"
                />
                .{" "}
                {s.near
                  ? "Another bootstrap seed could plausibly give the other label. The seed was fixed in advance and is not changed; the label stands and stays exploratory."
                  : "The margin is more than two Monte Carlo SEs, so bootstrap noise alone is unlikely to flip this label."}
              </span>
            </li>
          );
        })}
        {SERIES.map((sid) => {
          const a = rep.series[sid];
          return (
            <li
              key={`rep-${sid}`}
              data-testid="d05-replication"
              data-series={sid}
              data-agreement={a}
              className={a === "DISAGREE" ? "d05-rf-alert" : undefined}
            >
              <span className="d05-rf-tag">REPLICATION {a}</span>
              <span>
                <strong>{SERIES_SHORT[sid]}</strong> versus{" "}
                <T
                  load={load}
                  ptr={`/local_only_replication/comparison/${sid}`}
                  t={rep.comparison[sid]}
                  label="Local-only comparison series"
                />
                : labels{" "}
                <T
                  load={load}
                  ptr={`/local_only_replication/series/${sid}`}
                  t={a}
                  label="Local-only replication agreement"
                  check="rep-agreement"
                />
                .{" "}
                {a === "DISAGREE"
                  ? "The published verdict does not carry over to the local-only proxy."
                  : null}
              </span>
            </li>
          );
        })}
      </ul>
      <p className="d05-note">
        <T load={load} ptr="/near_threshold/rule" t={nt.rule} label="Near-threshold rule" />
      </p>
      <p className="d05-note">
        <T load={load} ptr="/local_only_replication/note" t={rep.note} label="Local-only note" />
      </p>
    </section>
  );
}
