// Forge v2 successor of frontend-v2/src/forge/shared/AgentsShell.tsx.
// Kept separate because v1 is frozen phase evidence (scripts/research_archive.py SHARED_PATHS).
import type { ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import { ForgeShell } from "@/app/shell/ForgeShell";
import { useDataMode } from "@/replay/mode";
import { ProvenanceProvider } from "@/visual/Num";
import "./agents.css";
import "./u4.css";

export function AgentsShell({
  children,
  evidence = "real-api",
}: {
  children: ReactNode;
  evidence?: "real-api" | "synthetic" | "worlds" | "catalog" | "learn";
}) {
  const mode = useDataMode();
  const label = {
    "real-api": "Real API execution · synthetic research tasks",
    synthetic: "Synthetic reference experiment · not market evidence",
    worlds: "Synthetic task worlds · standalone manifests unavailable",
    catalog: "Artifact catalog · real API runs and synthetic reference experiments",
    learn: "Outcome ledger · exploratory predictions and a synthetic example",
  }[evidence];
  return (
    <ForgeShell>
      <div className="agents-page" data-evidence={evidence} data-transport={mode}>
        <aside className="agents-state" aria-label="Agents evidence boundary">
          <span className="agents-transport">
            {mode === "replay" ? "Replay · recorded artifacts" : "Local Live API · frozen records"}
          </span>
          <span>{label}</span>
          <span className="agents-muted">Read only · no model execution</span>
          {/* ForgeShell's section tabs are frozen phase evidence, so Learn is linked from here. */}
          <Link
            to="/learn"
            className="ml-auto inline-flex min-h-6 items-center underline underline-offset-4 aria-[current=page]:text-foreground aria-[current=page]:no-underline"
            aria-current={evidence === "learn" ? "page" : undefined}
          >
            Learn · outcome ledger
          </Link>
        </aside>
        <ProvenanceProvider>{children}</ProvenanceProvider>
      </div>
    </ForgeShell>
  );
}
