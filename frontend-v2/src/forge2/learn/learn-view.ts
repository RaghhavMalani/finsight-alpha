// U9 Learn view: the Outcome Ledger as a SHA-pinned static file.
import { pinnedOrigin, usePinned, type Pinned, type PinnedLoad } from "@/visual/pinned";
import { LEARN_PIN } from "./learn-pin.generated";

export const DIMENSIONS = ["model", "agent_architecture", "tool", "source"] as const;
export type Dimension = (typeof DIMENSIONS)[number];

export type Bin = {
  bin: [number, number];
  n: number;
  mean_p: number | null;
  observed: number | null;
  observed_ci95: [number, number] | null;
};

export type Component = {
  component: string;
  n: number;
  resolved: number;
  pending: number;
  mean_brier: number | null;
  mean_log: number | null;
  mean_pinball: number | null;
  label: { n: number; hits: number | null; hit_ci95: [number, number] | null };
  interval: {
    n: number;
    covered: number | null;
    nominal: number[] | null;
    coverage_ci95: [number, number] | null;
  };
  curve: Bin[];
};

export type Tables = {
  label: string;
  predictions: number;
  resolved: number;
  pending: number;
  by: Record<Dimension, Component[]>;
};

export type SeedRecord = {
  prediction_id: string;
  claim: string;
  issued_at: string;
  valid_at: string;
  forecast: { kind: "label"; expected: string; probability: number | null };
  target: {
    series: string;
    quantity: string;
    vintage_rule: string;
    config_id?: string;
    benchmark?: string;
  };
  model: string;
  state: string;
  note: string;
};

export type LearnView = {
  schema: "outcome-ledger-view/1";
  note: string;
  seed: Tables & { label: "EXPLORATORY"; head: string; issued_at: string; records: SeedRecord[] };
  synthetic_demo: Tables & { label: "SYNTHETIC"; note: string };
};

export type LearnSource = Pinned<LearnView>;
export type Part = "seed" | "synthetic_demo";

function parse(value: unknown): LearnView {
  const v = value as LearnView;
  const fail = (why: string): never => {
    throw new Error(`Learn view refused: ${why}`);
  };
  if (!v || v.schema !== "outcome-ledger-view/1") fail("unknown schema");
  if (v.synthetic_demo?.label !== "SYNTHETIC") fail("the SYNTHETIC label is missing");
  if (v.seed?.label !== "EXPLORATORY") fail("the EXPLORATORY label is missing");
  for (const part of [v.seed, v.synthetic_demo])
    for (const d of DIMENSIONS)
      for (const c of part.by[d]) {
        if (c.resolved + c.pending !== c.n) fail(`counts of ${c.component} do not add up`);
        if (c.resolved === 0 && c.mean_brier !== null)
          fail(`${c.component} has a score but no resolved prediction`);
      }
  return v;
}

export const learnOrigin = (load: LearnSource, ptr: string) =>
  pinnedOrigin(
    load,
    "src/forge2/learn/learn-pin.generated.ts",
    ptr,
    "Outcome Ledger view (eval/outcome_ledger/learn-view.json), checked against its pinned SHA-256 on load.",
  );

export const useLearnView = (): PinnedLoad<LearnView> => usePinned(LEARN_PIN, parse);
