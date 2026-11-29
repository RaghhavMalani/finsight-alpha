import { createFileRoute } from "@tanstack/react-router";
import { RunObserver } from "@/forge2/runs/RunObserver";

type Tab = "action" | "turns" | "checks";
const TABS = new Set(["action", "turns", "checks"]);

/** A recorded sequence is a non-negative integer; anything else is not a step. */
function stepParam(value: unknown): number | undefined {
  const n = typeof value === "string" && /^\d+$/.test(value) ? Number(value) : value;
  return typeof n === "number" && Number.isInteger(n) && n >= 0 ? n : undefined;
}

/** A step parameter as given: its sequence when valid, else the text written (for the notice). */
function asGiven(value: unknown): number | string | undefined {
  return value === undefined || value === null ? undefined : (stepParam(value) ?? String(value));
}

export const Route = createFileRoute("/runs/$runId")({
  head: () => ({
    meta: [{ title: "Run Observer — FinSight Forge" }, { name: "robots", content: "noindex" }],
  }),
  // `step` is the selected action's recorded sequence (U4). `node` is its pre-U4 name: the frozen
  // v1 UI (src/forge) still links with it, so it is read when `step` is absent or invalid
  // (`?step=abc&node=3` selects 3). An invalid value stays as the text written, so the page can say
  // it was not used; nothing else in the query can raise that notice. Every key is returned (the
  // router keeps a raw key a validator omits) and the result is stable under re-validation.
  validateSearch: (
    search: Record<string, unknown>,
  ): { step?: number | string; node?: number | string; tab: Tab } => ({
    step: asGiven(search.step),
    node: asGiven(search.node),
    tab: typeof search.tab === "string" && TABS.has(search.tab) ? (search.tab as Tab) : "action",
  }),
  component: RunRoute,
});

function RunRoute() {
  const { runId } = Route.useParams();
  const { step, node, tab } = Route.useSearch();
  const chosen = typeof step === "number" ? step : typeof node === "number" ? node : undefined;
  const requested =
    chosen !== undefined
      ? String(chosen)
      : typeof step === "string"
        ? step
        : typeof node === "string"
          ? node
          : undefined;
  return <RunObserver runId={runId} step={chosen ?? 1} requested={requested} tab={tab} />;
}
