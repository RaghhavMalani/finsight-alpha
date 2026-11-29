// Forge v2 successor of frontend-v2/src/forge/runs/RunObserver.tsx.
// Kept separate because v1 is frozen phase evidence (scripts/research_archive.py SHARED_PATHS).
import { useCallback } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { HashValue } from "@/epistemic/EpistemicValue";
import { ClassChips, MetricCell } from "@/forge2/shared/MetricCell";
import type { RunDetail } from "@/forge/contracts/observer";
import { runQuery } from "@/forge/data/forge-queries";
import { AgentsShell } from "@/forge2/shared/AgentsShell";
import { TrajectoryEvidenceInspector } from "@/forge2/runs/TrajectoryEvidenceInspector";
import { TrajectoryExplorer } from "@/forge2/runs/TrajectoryExplorer";
import { TrajectoryStepper } from "@/forge2/runs/TrajectoryStepper";
import { buildTrajectoryViewModel } from "@/forge2/runs/trajectory-model";
import { useForgeProv, type ForgeProv } from "@/forge2/shared/forge-prov";
import {
  InstrumentPanel,
  LoadingState,
  StatusMark,
  SurfaceHeader,
  UnavailableState,
} from "@/forge2/shared/SurfacePrimitives";

type ObserverTab = "action" | "turns" | "checks";

export function RunObserver({
  runId,
  step,
  requested,
  tab,
}: {
  runId: string;
  step: number;
  /** The step the URL asked for, as written, when it named one. */
  requested?: string;
  tab: ObserverTab;
}) {
  const query = useQuery(runQuery(runId));
  const navigate = useNavigate();
  const X = useForgeProv(`/forge/runs/${runId}`);
  // Stepping replaces the history entry: the URL always deep-links the selected step, and a
  // replayed or keyboard-stepped walk does not flood the back button.
  const selectNode = useCallback(
    (sequence: number) => {
      void navigate({
        to: "/runs/$runId",
        params: { runId },
        search: { step: sequence, tab },
        replace: true,
      });
    },
    [navigate, runId, tab],
  );

  if (query.isPending) {
    return (
      <AgentsShell>
        <LoadingState label="run observer" />
      </AgentsShell>
    );
  }
  if (query.error || !query.data) {
    return (
      <AgentsShell>
        <UnavailableState
          title="Run projection could not be validated"
          error={query.error}
          retry={() => void query.refetch()}
        />
      </AgentsShell>
    );
  }

  const run = query.data;
  const trajectory = buildTrajectoryViewModel(run);
  const found = trajectory.nodes.find((item) => item.sequence === step);
  const selectedNode = found ?? trajectory.nodes[0];
  // A requested step that is not in this run is said so, never silently replaced.
  const missing = requested !== undefined && (!found || String(step) !== requested);

  if (!selectedNode) {
    return (
      <AgentsShell>
        <UnavailableState
          title="Run has no observable actions"
          error={new Error("The frozen trajectory action list is empty.")}
        />
      </AgentsShell>
    );
  }

  const selectedIndex = trajectory.nodes.indexOf(selectedNode);

  return (
    <AgentsShell>
      <SurfaceHeader
        eyebrow={
          <span data-num-exempt="id">{`Run · ${run.taskId} · ${run.taskClass.replaceAll("_", " ")}`}</span>
        }
        title={`${run.model.replace("gpt-5.6-", "")} · ${run.decision?.verdict ?? "trajectory"}`}
        description={run.hypothesis ?? "No hypothesis was projected from this frozen trajectory."}
        meta={
          <div className="flex flex-wrap gap-2">
            <StatusMark status={verdictStatus(run.decision?.verdict)} />
            <StatusMark
              status={run.verifiedResearchSuccess ? "PASS" : "INFO"}
              label={run.verifiedResearchSuccess ? "VERIFIED RESEARCH" : "OBSERVED"}
            />
          </div>
        }
      />

      <div className="mt-3 flex flex-wrap gap-x-5 gap-y-2 border border-[#1D232B] bg-[#0B0E11] px-3 py-2.5">
        <HashValue label="trajectory" value={run.runId} />
        <HashValue label="world" value={run.worldHash} />
        <HashValue label="task" value={run.taskHash} />
      </div>

      {missing && selectedNode ? (
        <p className="f2-notice mt-3" role="status" data-testid="step-notice">
          Step <span data-num-exempt="input">{requested}</span> is not in this run; showing step{" "}
          {X.N(
            `/run/actions/${selectedIndex}/sequence`,
            selectedNode.sequence,
            "Action sequence",
            String(selectedNode.sequence).padStart(2, "0"),
          )}
          .
        </p>
      ) : null}

      <div className="f2-debugger mt-3">
        <InstrumentPanel
          title="Trajectory"
          code={
            <>
              {X.N("/run/actions", run.actions.length, "Actions", String(run.actions.length), {
                formula: "count of /run/actions",
              })}{" "}
              ACTIONS
            </>
          }
        >
          <TrajectoryStepper
            model={trajectory}
            selectedSequence={selectedNode.sequence}
            onStep={selectNode}
            P={X}
          />
          <div className="f2-subhead">
            Run totals
            <ClassChips metrics={[run.usage.tokens, run.usage.cost, run.usage.wallSeconds]} />
          </div>
          <div className="grid grid-cols-3 gap-px bg-[#1D232B]">
            {[run.usage.tokens, run.usage.cost, run.usage.wallSeconds].map((metric) => (
              <MetricCell key={metric.id} metric={metric} value={X.M(metric)} />
            ))}
          </div>
        </InstrumentPanel>

        <InstrumentPanel
          title={
            <>
              Selected action ·{" "}
              {X.N(
                `/run/actions/${selectedIndex}/sequence`,
                selectedNode.sequence,
                "Action sequence",
                String(selectedNode.sequence).padStart(2, "0"),
              )}
            </>
          }
          code={tab.toUpperCase()}
        >
          <nav aria-label="Run observer views" className="flex border-b border-[#1D232B]">
            {(["action", "turns", "checks"] as const).map((item) => (
              <Link
                key={item}
                to="/runs/$runId"
                params={{ runId }}
                search={{ step: selectedNode.sequence, tab: item }}
                aria-current={tab === item ? "page" : undefined}
                className={`border-r border-[#1D232B] px-3 py-2.5 font-mono text-[8px] uppercase tracking-[0.1em] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#FFB000] ${
                  tab === item
                    ? "bg-[#111820] text-[#FFB000]"
                    : "text-[#8b949e] hover:text-[#dce0e4]"
                }`}
              >
                {item}
              </Link>
            ))}
          </nav>
          {tab === "action" ? (
            <TrajectoryEvidenceInspector run={run} node={selectedNode} compact />
          ) : null}
          {tab === "turns" ? <TurnInspector run={run} X={X} /> : null}
          {tab === "checks" ? <CheckInspector run={run} /> : null}
        </InstrumentPanel>
      </div>

      <div className="agents-card mt-3">
        <TrajectoryExplorer
          runId={runId}
          model={trajectory}
          selectedSequence={selectedNode.sequence}
          onSelect={selectNode}
        />
      </div>

      <section className="mt-3 grid gap-3 border border-[#1D232B] bg-[#0B0E11] p-3 lg:grid-cols-[1fr_auto] lg:items-center">
        <div>
          <div className="font-mono text-[8px] uppercase tracking-[0.12em] text-[#65707c]">
            Finding
          </div>
          <p className="mt-1.5 text-sm leading-6 text-[#cbd1d6]">
            {run.decision
              ? X.T("/run/decision/reason", run.decision.reason, "Recorded decision reason")
              : "No decision is bound to this trajectory."}
          </p>
        </div>
        <StatusMark status={verdictStatus(run.decision?.verdict)} />
      </section>
    </AgentsShell>
  );
}

function TurnInspector({ run, X }: { run: RunDetail; X: ForgeProv }) {
  return (
    <ol className="max-h-[610px] divide-y divide-[#171d23] overflow-y-auto">
      {run.turns.map((turn, i) => (
        <li key={turn.sequence} className="p-3">
          <div className="font-mono text-[8px] uppercase tracking-[0.12em] text-[#65707c]">
            Model turn{" "}
            {X.N(`/model_turns/${i}/sequence`, turn.sequence, "Model turn", String(turn.sequence))}
          </div>
          <p className="mt-2 whitespace-pre-wrap break-words text-[11px] leading-5 text-[#c3cad0]">
            {X.T(`/model_turns/${i}/text`, turn.text, "Model turn text")}
          </p>
          <div className="f2-subhead mt-3">
            Usage
            <ClassChips metrics={[turn.inputTokens, turn.outputTokens, turn.cost, turn.latency]} />
          </div>
          <div className="grid grid-cols-2 gap-px bg-[#1D232B]">
            {[turn.inputTokens, turn.outputTokens, turn.cost, turn.latency].map((metric) => (
              <MetricCell key={metric.id} metric={metric} value={X.M(metric)} />
            ))}
          </div>
        </li>
      ))}
    </ol>
  );
}

function CheckInspector({ run }: { run: RunDetail }) {
  return (
    <div className="p-3">
      <ul className="grid gap-1.5">
        {Object.entries(run.verificationChecks).map(([name, passed]) => (
          <li
            key={name}
            className="flex items-center justify-between gap-3 border border-[#1D232B] px-2.5 py-2"
          >
            <span className="font-mono text-[8px] uppercase tracking-[0.06em] text-[#b8c0c7]">
              {name.replaceAll("_", " ")}
            </span>
            <span className={passed ? "text-[#35C78A]" : "text-[#FF5A57]"}>
              {passed ? "◆" : "×"}
            </span>
          </li>
        ))}
      </ul>
      <div className="mt-3 border border-[#28323b] bg-[#0a1015] p-3 text-[10px] leading-5 text-[#8b949e]">
        Projected from the frozen verification record. The browser does not rerun or reinterpret
        checks.
      </div>
    </div>
  );
}

function verdictStatus(verdict?: string): "ACCEPT" | "REJECT" | "ABSTAIN" {
  if (verdict === "ACCEPT") return "ACCEPT";
  if (verdict === "REJECT") return "REJECT";
  return "ABSTAIN";
}
