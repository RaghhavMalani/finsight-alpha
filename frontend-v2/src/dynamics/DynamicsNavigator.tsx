import { WorkspaceSubnav } from "@/app/shell/WorkspaceSubnav";
import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useEffect, useState, type MouseEvent, type ReactNode } from "react";
import { ForgeShell } from "@/app/shell/ForgeShell";
import { FactorRegimeEvidence } from "@/replay/FactorRegimeEvidence";
import { RegimeIntelligence } from "@/regimes/RegimeIntelligence";
import {
  evidenceCompleteReplicationQuery,
  failureDecompositionQuery,
  generalizationAutopsyQuery,
  hawkesCertificationQuery,
  hawkesIdentifiabilityQuery,
  hawkesBoundaryQuery,
  identifiabilityQuery,
  nonlinearDynamicsQuery,
  targetedRecoveryQuery,
  tournamentQuery,
} from "@/dynamics/query";
import { LoadingState, StatusMark, UnavailableState } from "@/forge/shared/SurfacePrimitives";

const BoundaryStructureMicroscope = lazy(() =>
  import("@/dynamics/BoundaryStructureMicroscope").then((module) => ({
    default: module.BoundaryStructureMicroscope,
  })),
);

const MarketRegimeLab = lazy(() =>
  import("@/dynamics/MarketRegimeLab").then((module) => ({ default: module.MarketRegimeLab })),
);
const RegimeProduct = lazy(() =>
  import("@/dynamics/RegimeProduct").then((module) => ({ default: module.RegimeProduct })),
);
// Lineage milestones are secondary evidence: each loads on demand, so the default product
// view stays inside the /dynamics initial-JS budget.
const DynamicsLab = lazy(() =>
  import("@/dynamics/DynamicsLab").then((module) => ({ default: module.DynamicsLab })),
);
const FailureMicroscope = lazy(() =>
  import("@/dynamics/FailureMicroscope").then((module) => ({ default: module.FailureMicroscope })),
);
const EventDynamicsWorkbench = lazy(() =>
  import("@/dynamics/EventDynamicsWorkbench").then((module) => ({
    default: module.EventDynamicsWorkbench,
  })),
);
const EventIdentifiabilityObservatory = lazy(() =>
  import("@/dynamics/EventIdentifiabilityObservatory").then((module) => ({
    default: module.EventIdentifiabilityObservatory,
  })),
);
const GeneralizationAutopsy = lazy(() =>
  import("@/dynamics/GeneralizationAutopsy").then((module) => ({
    default: module.GeneralizationAutopsy,
  })),
);
const NonlinearWorkbench = lazy(() =>
  import("@/dynamics/NonlinearWorkbench").then((module) => ({
    default: module.NonlinearWorkbench,
  })),
);
const PowerObservatory = lazy(() =>
  import("@/dynamics/PowerObservatory").then((module) => ({ default: module.PowerObservatory })),
);
const RepairMicroscope = lazy(() =>
  import("@/dynamics/RepairMicroscope").then((module) => ({ default: module.RepairMicroscope })),
);
const ReplicationConsole = lazy(() =>
  import("@/dynamics/ReplicationConsole").then((module) => ({
    default: module.ReplicationConsole,
  })),
);
const TournamentObservatory = lazy(() =>
  import("@/dynamics/TournamentObservatory").then((module) => ({
    default: module.TournamentObservatory,
  })),
);

// D0.5 Theory Tournament: its own folder and chunk; three.js loads only inside its 3D view.
const TheoryTournamentLab = lazy(() => import("@/dynamics05/TheoryTournamentLab"));
const D1Lab = lazy(() => import("@/dynamics1/D1Lab"));

type ProgramKey =
  | "mean-reversion"
  | "nonlinear"
  | "event-dynamics"
  | "market-regime"
  | "theory-tournament"
  | "market-physics";
type MilestoneKey =
  | "v1"
  | "d0.2.1"
  | "d0.3"
  | "d0.3.1"
  | "d0.3.2"
  | "d0.3.2.1"
  | "d0.3.3"
  | "d0.3.3.1"
  | "d0.3.3.2"
  | "d0.3.4"
  | "d0.4"
  | "d0.4.1"
  | "d0.4.1.1"
  | "d0.4.2"
  | "d0.5"
  | "d1";

type Selection = { program: ProgramKey; milestone: MilestoneKey };

const PROGRAMS: Array<{
  key: ProgramKey;
  label: string;
  summary: string;
  milestones: Array<{ key: MilestoneKey; label: string; result: string }>;
}> = [
  {
    key: "market-regime",
    label: "Market regime intelligence",
    summary: "Integrated PIT product analytics",
    milestones: [
      { key: "v1", label: "V1", result: "NOW / REPLAY / COMPARE" },
      { key: "d0.4.2", label: "D0.4.2", result: "Frozen integrated analytics" },
    ],
  },
  {
    key: "mean-reversion",
    label: "Mean reversion",
    summary: "Selection-aware OU certification",
    milestones: [{ key: "d0.2.1", label: "D0.2.1", result: "Reference freeze" }],
  },
  {
    key: "nonlinear",
    label: "Nonlinear SDE",
    summary: "Identifiability and topology program",
    milestones: [
      { key: "d0.3", label: "D0.3", result: "Reference world" },
      { key: "d0.3.1", label: "D0.3.1", result: "Power frontier" },
      { key: "d0.3.2", label: "D0.3.2", result: "Estimator tournament" },
      { key: "d0.3.2.1", label: "D0.3.2.1", result: "Failure decomposition" },
      { key: "d0.3.3", label: "D0.3.3", result: "Targeted recovery" },
      { key: "d0.3.3.1", label: "D0.3.3.1", result: "Generalization autopsy" },
      { key: "d0.3.3.2", label: "D0.3.3.2", result: "Evidence contract" },
      { key: "d0.3.4", label: "D0.3.4", result: "Evidence-complete replication" },
    ],
  },
  {
    key: "event-dynamics",
    label: "Event dynamics",
    summary: "Excitation versus ordinary clustering",
    milestones: [
      { key: "d0.4", label: "D0.4", result: "Hawkes certification" },
      { key: "d0.4.1", label: "D0.4.1", result: "Uncertainty & edge identifiability" },
      { key: "d0.4.1.1", label: "D0.4.1.1", result: "Boundary & structure microscope" },
    ],
  },
  {
    key: "theory-tournament",
    label: "Theory tournament",
    summary: "Preregistered real-market volatility tournament",
    milestones: [{ key: "d0.5", label: "D0.5", result: "Scoreboard & physics lab" }],
  },
  {
    key: "market-physics",
    label: "Market physics",
    summary: "Densities, strain, information flow, equations",
    milestones: [{ key: "d1", label: "D1–D4", result: "Four preregistered tests" }],
  },
];

const DEFAULT_SELECTION: Selection = { program: "market-regime", milestone: "v1" };

function validSelection(program: string | null, milestone: string | null): Selection {
  const match = PROGRAMS.find((candidate) => candidate.key === program);
  const selected = match?.milestones.find((candidate) => candidate.key === milestone);
  if (!match || !selected) return DEFAULT_SELECTION;
  return { program: match.key, milestone: selected.key };
}

function readSelection(): Selection {
  if (typeof window === "undefined") return DEFAULT_SELECTION;
  const params = new URLSearchParams(window.location.search);
  return validSelection(params.get("program"), params.get("milestone"));
}

function selectionHref(selection: Selection): string {
  const params = new URLSearchParams();
  params.set("program", selection.program);
  params.set("milestone", selection.milestone);
  return `/dynamics?${params.toString()}`;
}

export function DynamicsNavigator() {
  const [selection, setSelection] = useState<Selection>(DEFAULT_SELECTION);

  useEffect(() => {
    const sync = () => setSelection(readSelection());
    sync();
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);

  const choose = (next: Selection) => {
    const params = new URLSearchParams(window.location.search);
    params.set("program", next.program);
    params.set("milestone", next.milestone);
    window.history.pushState({}, "", `${window.location.pathname}?${params.toString()}`);
    setSelection(next);
  };

  const followMilestone = (event: MouseEvent<HTMLAnchorElement>, next: Selection) => {
    if (
      event.defaultPrevented ||
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey
    ) {
      return;
    }
    event.preventDefault();
    choose(next);
  };

  return (
    <ForgeShell>
      <WorkspaceSubnav inline />
      {selection.program === "market-regime" && (
        <>
          <RegimeIntelligence />
          <FactorRegimeEvidence />
        </>
      )}
      <header className="border border-[#25313A] bg-[#090D10] px-4 py-4 sm:px-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="font-mono text-[8px] font-semibold uppercase tracking-[0.16em] text-[#9BAAB5]">
              FinSight Forge / Market Regime Intelligence
            </div>
            <h1 className="mt-2 max-w-4xl text-balance text-2xl font-semibold tracking-[-0.03em] text-[#E8ECEF] sm:text-3xl">
              Markets as published. History as known.
            </h1>
            <p
              className="mt-2 max-w-3xl text-[11px] leading-5 text-[#7D8992]"
              data-num-exempt="copy"
            >
              Publication-aware asset analytics, historical replay and snapshot comparison. Frozen
              D0.4.2 instruments power the product; the complete research lineage remains in the
              secondary evidence drawer. Experimental composites are not market or causal
              certification.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <StatusMark status="INFO" label="READ-ONLY EVIDENCE" />
            <StatusMark status="ABSTAIN" label="MARKET ABSTAIN" />
          </div>
        </div>
      </header>

      <div className="mt-3 space-y-3">
        <button
          className="border border-[#5A6B77] px-3 py-2 text-xs text-[#D7E0E6]"
          onClick={() => choose(DEFAULT_SELECTION)}
        >
          Open current product
        </button>
        <details className="border border-[#25313A] p-3">
          <summary className="cursor-pointer text-xs text-[#B7C6D0]" data-num-exempt="id">
            Frozen research evidence / D0–D4 lineage
          </summary>
          <aside
            className="mt-3 min-w-0 border border-[#25313A] bg-[#090D10]"
            aria-label="Dynamics milestones"
          >
            <div className="border-b border-[#25313A] px-3 py-3 font-mono text-[8px] font-semibold uppercase tracking-[0.14em] text-[#9BAAB5]">
              Program ledger
            </div>
            <div className="max-h-[36rem] overflow-x-auto lg:max-h-none lg:overflow-visible">
              <div className="flex min-w-max gap-px bg-[#202930] lg:block lg:min-w-0">
                {PROGRAMS.map((program) => (
                  <section key={program.key} className="w-64 bg-[#090D10] lg:w-auto">
                    <div className="border-b border-[#1B232A] px-3 py-3">
                      <h2 className="text-[11px] font-semibold text-[#C9D0D5]">{program.label}</h2>
                      <p className="mt-1 text-[8px] leading-4 text-[#9BAAB5]">{program.summary}</p>
                    </div>
                    <div className="p-1.5">
                      {program.milestones.map((milestone) => {
                        const active =
                          selection.program === program.key &&
                          selection.milestone === milestone.key;
                        const next = { program: program.key, milestone: milestone.key };
                        return (
                          <a
                            key={milestone.key}
                            href={selectionHref(next)}
                            aria-current={active ? "page" : undefined}
                            onClick={(event) => followMilestone(event, next)}
                            className={`mb-1 grid w-full grid-cols-[4.2rem_1fr] items-center gap-2 border px-2.5 py-2 text-left transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#FFB000] ${
                              active
                                ? "border-[#80631F] bg-[#171309] text-[#F1D18B]"
                                : "border-transparent text-[#7A8790] hover:border-[#28343D] hover:bg-[#0D1317] hover:text-[#C7CFD5]"
                            }`}
                          >
                            <span className="font-mono text-[9px] font-semibold">
                              {milestone.label}
                            </span>
                            <span className="text-[8px] leading-3">{milestone.result}</span>
                          </a>
                        );
                      })}
                    </div>
                  </section>
                ))}
              </div>
            </div>
          </aside>
        </details>

        <section
          id="dynamics-milestone"
          className="min-w-0"
          aria-label="Dynamics product and evidence"
          aria-live="polite"
        >
          <Suspense fallback={<LoadingState label="Dynamics evidence" />}>
            <MilestoneSurface selection={selection} />
          </Suspense>
        </section>
      </div>
    </ForgeShell>
  );
}

function MilestoneSurface({ selection }: { selection: Selection }) {
  const is = (milestone: MilestoneKey) => selection.milestone === milestone;
  const nonlinear = useQuery({ ...nonlinearDynamicsQuery, enabled: is("d0.3") });
  const identifiability = useQuery({ ...identifiabilityQuery, enabled: is("d0.3.1") });
  const tournament = useQuery({ ...tournamentQuery, enabled: is("d0.3.2") });
  const failure = useQuery({ ...failureDecompositionQuery, enabled: is("d0.3.2.1") });
  const recovery = useQuery({ ...targetedRecoveryQuery, enabled: is("d0.3.3") });
  const autopsy = useQuery({ ...generalizationAutopsyQuery, enabled: is("d0.3.3.1") });
  const replication = useQuery({
    ...evidenceCompleteReplicationQuery,
    enabled: is("d0.3.4"),
  });
  const hawkes = useQuery({
    ...hawkesCertificationQuery,
    enabled: is("d0.4"),
  });
  const hawkesIdentifiability = useQuery({ ...hawkesIdentifiabilityQuery, enabled: is("d0.4.1") });
  const hawkesBoundary = useQuery({ ...hawkesBoundaryQuery, enabled: is("d0.4.1.1") });

  if (selection.program === "market-regime") {
    return (
      <Suspense fallback={<LoadingState label="Market Regime Intelligence" />}>
        {is("v1") ? <RegimeProduct /> : <MarketRegimeLab />}
      </Suspense>
    );
  }

  if (selection.program === "theory-tournament") {
    return (
      <Suspense fallback={<LoadingState label="D0.5 Theory Tournament" />}>
        <TheoryTournamentLab />
      </Suspense>
    );
  }

  if (selection.program === "market-physics") {
    return (
      <Suspense fallback={<LoadingState label="Market physics" />}>
        <D1Lab />
      </Suspense>
    );
  }

  if (selection.program === "mean-reversion") {
    return <DynamicsLab baseOnly embedded />;
  }
  if (selection.program === "event-dynamics") {
    if (is("d0.4.1.1")) {
      return querySurface(hawkesBoundary, "D0.4.1.1 boundary diagnostics", (data) => (
        <Suspense fallback={<LoadingState label="Boundary / Structure Microscope" />}>
          <BoundaryStructureMicroscope artifact={data} />
        </Suspense>
      ));
    }
    if (is("d0.4.1")) {
      return querySurface(hawkesIdentifiability, "D0.4.1 Hawkes identifiability", (data) => (
        <EventIdentifiabilityObservatory artifact={data} />
      ));
    }
    return querySurface(hawkes, "D0.4 Hawkes event-process certification", (data) => (
      <EventDynamicsWorkbench artifact={data} />
    ));
  }
  if (is("d0.3.3.2")) return <EvidenceContractBoundary />;
  if (is("d0.3")) {
    return querySurface(nonlinear, "D0.3 nonlinear reference world", (data) => (
      <NonlinearWorkbench payload={data} />
    ));
  }
  if (is("d0.3.1")) {
    return querySurface(identifiability, "D0.3.1 identifiability frontier", (data) => (
      <PowerObservatory artifact={data} />
    ));
  }
  if (is("d0.3.2")) {
    return querySurface(tournament, "D0.3.2 estimator tournament", (data) => (
      <TournamentObservatory artifact={data} />
    ));
  }
  if (is("d0.3.2.1")) {
    return querySurface(failure, "D0.3.2.1 failure decomposition", (data) => (
      <FailureMicroscope artifact={data} />
    ));
  }
  if (is("d0.3.3")) {
    return querySurface(recovery, "D0.3.3 targeted recovery", (data) => (
      <RepairMicroscope artifact={data} />
    ));
  }
  if (is("d0.3.3.1")) {
    return querySurface(autopsy, "D0.3.3.1 generalization autopsy", (data) => (
      <GeneralizationAutopsy artifact={data} />
    ));
  }
  return querySurface(replication, "D0.3.4 evidence-complete replication", (data) => (
    <ReplicationConsole artifact={data} />
  ));
}

function querySurface<T>(
  query: { isPending: boolean; error: Error | null; data?: T; refetch: () => unknown },
  label: string,
  render: (data: T) => ReactNode,
): ReactNode {
  if (query.isPending) return <LoadingState label={label} />;
  if (query.error || !query.data) {
    return (
      <UnavailableState
        title={`${label} failed closed`}
        error={query.error}
        retry={() => void query.refetch()}
      />
    );
  }
  return render(query.data);
}

function EvidenceContractBoundary() {
  return (
    <article
      className="border border-[#25313A] bg-[#090D10]"
      aria-labelledby="evidence-contract-title"
    >
      <header className="border-b border-[#25313A] px-4 py-5 sm:px-5">
        <div className="font-mono text-[8px] font-semibold uppercase tracking-[0.16em] text-[#7D8992]">
          D0.3.3.2 / Evidence contract
        </div>
        <h2 id="evidence-contract-title" className="mt-2 text-xl font-semibold text-[#E5E9EC]">
          Instrumentation was frozen before replication.
        </h2>
        <p className="mt-2 max-w-3xl text-[10px] leading-5 text-[#77838C]">
          This milestone added observability, not scientific evidence. It defined the per-world
          coefficient, support, topology, and diffusion records required to make D0.3.4 auditable.
        </p>
      </header>
      <div className="grid gap-px bg-[#25313A] sm:grid-cols-3">
        <BoundaryMetric label="Scientific worlds" value="0" />
        <BoundaryMetric label="Threshold changes" value="0" />
        <BoundaryMetric label="Market reruns" value="0" />
      </div>
      <section className="border-t border-[#25313A] bg-[#151108] px-4 py-4 sm:px-5">
        <div className="font-mono text-[8px] font-semibold uppercase tracking-[0.14em] text-[#9B7C37]">
          Claim boundary
        </div>
        <p className="mt-2 max-w-3xl text-[10px] leading-5 text-[#D8BE82]">
          No performance number belongs to D0.3.3.2. Its output is a fail-closed evidence schema and
          verifier contract; the 400-world outcome belongs exclusively to D0.3.4.
        </p>
      </section>
    </article>
  );
}

function BoundaryMetric({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-[#0A0E11] px-4 py-4">
      <div className="font-mono text-[8px] uppercase tracking-[0.12em] text-[#66727B]">{label}</div>
      <div className="mt-2 font-mono text-2xl font-semibold tabular-nums text-[#DCE2E6]">
        {value}
      </div>
    </div>
  );
}
