import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Hash, ProvenanceProvider } from "@/visual/Num";
import { ref } from "@/visual/origins";
import { d05Origin, loadD05View, SERIES_SHORT, type D05Load, type SeriesId } from "./contracts";
import { D05_VIEW_PIN } from "./d05-pin.generated";
import { FokkerPlanckView } from "./FokkerPlanckView";
import { HawkesView } from "./HawkesView";
import { LandscapeView } from "./LandscapeView";
import { PhaseSpaceView } from "./PhaseSpaceView";
import { ReadFirst } from "./ReadFirst";
import { RegimeSweepView } from "./RegimeSweepView";
import { Scoreboard } from "./Scoreboard";
import { T } from "./shared";
import "./d05.css";

export const VIEWS = [
  { key: "scoreboard", label: "Scoreboard" },
  { key: "phase", label: "Phase space" },
  { key: "landscape", label: "Potential landscape" },
  { key: "fokker-planck", label: "Fokker–Planck" },
  { key: "hawkes", label: "Hawkes excitation" },
  { key: "regime", label: "Regime sweep" },
] as const;
type ViewKey = (typeof VIEWS)[number]["key"];
const SERIES: SeriesId[] = ["us_market", "in_market"];

function readParams() {
  const p = new URLSearchParams(window.location.search);
  const rawView = p.get("view");
  const rawSeries = p.get("series");
  const view = VIEWS.find((v) => v.key === rawView)?.key ?? "scoreboard";
  const series = SERIES.find((s) => s === rawSeries) ?? "us_market";
  return {
    view,
    series,
    notice:
      rawView && view !== rawView
        ? `View "${rawView}" is not in D0.5; showing the scoreboard.`
        : rawSeries && series !== rawSeries
          ? `Series "${rawSeries}" is not published; showing the US market factor.`
          : null,
  };
}

function writeParams(view: ViewKey, series: SeriesId) {
  const p = new URLSearchParams(window.location.search);
  p.set("view", view);
  p.set("series", series);
  window.history.pushState({}, "", `${window.location.pathname}?${p.toString()}`);
}

const viewQuery = {
  queryKey: ["dynamics05", "view", D05_VIEW_PIN.sha256],
  queryFn: loadD05View,
  staleTime: Number.POSITIVE_INFINITY,
  retry: false,
} as const;

export default function TheoryTournamentLab() {
  const query = useQuery(viewQuery);
  const [state, setState] = useState<{ view: ViewKey; series: SeriesId; notice: string | null }>({
    view: "scoreboard",
    series: "us_market",
    notice: null,
  });
  useEffect(() => {
    const sync = () => setState(readParams());
    sync();
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);
  const choose = useCallback((view: ViewKey, series: SeriesId) => {
    writeParams(view, series);
    setState({ view, series, notice: null });
  }, []);

  return (
    <article className="d05-root" data-d05-root aria-labelledby="d05-title">
      <header className="d05-header">
        <div className="d05-eyebrow" data-num-exempt="id">
          D0.5 / Theory Tournament · frozen dynamics-d0.5
        </div>
        <h2 id="d05-title">Scoreboard and physics lab</h2>
        <p className="d05-lede">
          Two published research proxies, eight preregistered model families, one holdout opening.
          Every number below is read from the frozen evidence through one pinned export. Views of
          fitted dynamics show what each model says, not what the market does.
        </p>
      </header>
      {query.isPending && (
        <p className="d05-note" role="status">
          Loading the pinned D0.5 export…
        </p>
      )}
      {query.error && (
        <section className="d05-unavailable-panel" role="alert" data-testid="d05-unavailable">
          <strong>UNAVAILABLE</strong>
          <p>
            {query.error instanceof Error ? query.error.message : "The export could not be read."}
          </p>
        </section>
      )}
      {query.data && <Loaded load={query.data} state={state} choose={choose} />}
    </article>
  );
}

function Loaded({
  load,
  state,
  choose,
}: {
  load: D05Load;
  state: { view: ViewKey; series: SeriesId; notice: string | null };
  choose: (view: ViewKey, series: SeriesId) => void;
}) {
  const { view } = load;
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const onKey = (e: KeyboardEvent<HTMLButtonElement>, i: number) => {
    const n = VIEWS.length;
    const next =
      e.key === "ArrowRight"
        ? (i + 1) % n
        : e.key === "ArrowLeft"
          ? (i - 1 + n) % n
          : e.key === "Home"
            ? 0
            : e.key === "End"
              ? n - 1
              : null;
    if (next == null) return;
    e.preventDefault();
    choose(VIEWS[next].key, state.series);
    tabs.current[next]?.focus();
  };
  return (
    <ProvenanceProvider>
      <div className="d05-banner" role="note" data-testid="d05-exploratory">
        <strong>
          <T load={load} ptr="/status/label" t={view.status.label} label="Evidence status" />
        </strong>{" "}
        <T load={load} ptr="/status/why" t={view.status.why} label="Why exploratory" />
      </div>
      <div className="d05-claims" data-testid="d05-claim-flags">
        <span className="d05-claims-title">Claim flags</span>
        {Object.entries(view.claim_flags).map(([k, v]) => (
          <span key={k} className="d05-claim" data-flag={k} data-value={String(v)}>
            <span data-num-exempt="id">{k}</span>:{" "}
            <T load={load} ptr={`/claim_flags/${k}`} t={String(v)} label={`Claim flag ${k}`} />
          </span>
        ))}
      </div>
      <ReadFirst load={load} />
      <div className="d05-toolbar">
        <div role="group" aria-label="Published series" className="d05-series">
          {SERIES.map((sid) => (
            <button
              key={sid}
              type="button"
              aria-pressed={state.series === sid}
              data-series={sid}
              onClick={() => choose(state.view, sid)}
            >
              {SERIES_SHORT[sid]}
            </button>
          ))}
        </div>
        <span className="d05-note">
          <T
            load={load}
            ptr={`/series/${state.series}/label`}
            t={view.series[state.series].label}
            label="Series label"
          />
        </span>
      </div>
      {state.notice && (
        <p className="d05-notice" role="status" data-testid="d05-notice">
          {state.notice}
        </p>
      )}
      <div role="tablist" aria-label="D0.5 views" className="d05-tabs">
        {VIEWS.map((v, i) => {
          const selected = state.view === v.key;
          return (
            <button
              key={v.key}
              ref={(el) => {
                tabs.current[i] = el;
              }}
              type="button"
              role="tab"
              id={`d05-tab-${v.key}`}
              aria-selected={selected}
              aria-controls="d05-panel"
              tabIndex={selected ? 0 : -1}
              data-view={v.key}
              onClick={() => choose(v.key, state.series)}
              onKeyDown={(e) => onKey(e, i)}
            >
              {v.label}
            </button>
          );
        })}
      </div>
      <section
        id="d05-panel"
        role="tabpanel"
        aria-labelledby={`d05-tab-${state.view}`}
        className="d05-tabpanel"
        data-view={state.view}
        data-series={state.series}
        tabIndex={0}
      >
        {state.view === "scoreboard" && <Scoreboard load={load} sid={state.series} />}
        {state.view === "phase" && <PhaseSpaceView load={load} sid={state.series} />}
        {state.view === "landscape" && <LandscapeView load={load} sid={state.series} />}
        {state.view === "fokker-planck" && <FokkerPlanckView load={load} sid={state.series} />}
        {state.view === "hawkes" && <HawkesView load={load} sid={state.series} />}
        {state.view === "regime" && <RegimeSweepView load={load} sid={state.series} />}
      </section>
      <footer className="d05-footer">
        <div>
          Freeze{" "}
          <Hash
            h={ref(d05Origin(load, "/evidence/freeze_sha256"), view.evidence.freeze_sha256)}
            label="Freeze SHA-256"
          />{" "}
          · seal{" "}
          <Hash
            h={ref(d05Origin(load, "/evidence/seal_sha256"), view.evidence.seal_sha256)}
            label="Seal SHA-256"
          />{" "}
          · export{" "}
          <Hash
            h={ref(d05Origin(load, "/export_sha256"), view.export_sha256)}
            label="Export body SHA-256"
          />{" "}
          · verified by <span data-num-exempt="id">{view.evidence.verifier}</span> (anchored).
        </div>
        {SERIES.map((sid) => (
          <div key={sid}>
            <span data-num-exempt="id">{view.series[sid].licence.dataset_key}</span> ·{" "}
            <T
              load={load}
              ptr={`/series/${sid}/licence/status`}
              t={view.series[sid].licence.status}
              label="Licence status"
            />{" "}
            ·{" "}
            <T
              load={load}
              ptr={`/series/${sid}/licence/attribution`}
              t={view.series[sid].licence.attribution}
              label="Attribution"
            />
          </div>
        ))}
        <div>
          No raw returns are published; realized-volatility quantities are derived under each
          licence's publish_derived grant.
        </div>
      </footer>
    </ProvenanceProvider>
  );
}
