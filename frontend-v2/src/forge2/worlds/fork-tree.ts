// U8 fork tree: the frozen SYNTHETIC demo tree, read as a SHA-pinned static file.
import type { Origin } from "@/visual/Num";
import { pinnedOrigin, usePinned, type PinnedLoad } from "@/visual/pinned";
import { WORLD_FORKS_PIN } from "./worlds-pin.generated";

export type Shock = {
  dataset: string;
  column: string;
  operation: "add" | "multiply" | "replace";
  value: number;
  scope?: "all" | "last";
};

export type ForkNode = {
  world_id: string;
  name: string;
  parent_world_id: string | null;
  depth: number;
  as_of: string;
  interventions: Shock[];
  datasets: Record<string, string>;
};

export type ColumnDiff = {
  status: "changed" | "only_in_a" | "only_in_b";
  changed_rows?: number;
  missing_flips?: number;
  max_abs_delta?: number | null;
  first_changed_row?: number;
};

export type WorldDiff = {
  a: string;
  b: string;
  relation: string;
  interventions_only_in_a: Shock[];
  interventions_only_in_b: Shock[];
  datasets: {
    name: string;
    status: string;
    visible_rows?: [number, number];
    columns?: Record<string, ColumnDiff>;
  }[];
};

export type ThesisSurvival = {
  rule: string;
  root_decision: string;
  survives: boolean | null; // null: the root world abstains, so there is nothing to survive
  flipped: string[];
  n_flipped: number;
  worlds: Record<
    string,
    { decision: "ACCEPT" | "REJECT" | "ABSTAIN"; metrics: Record<string, number>; reason: string }
  >;
};

export type ForkTree = {
  schema: "world-fork-demo/1";
  label: "SYNTHETIC";
  note: string;
  root: string;
  n_forks: number;
  nodes: ForkNode[];
  diffs: WorldDiff[];
  theses: Record<string, ThesisSurvival>;
  generator: { script: string; seed: number; as_of: string };
};

export type ForkLoad = PinnedLoad<ForkTree>;

/** A value read from the pinned demo tree: the page refuses bytes that do not hash to the pin. */
export const forkOrigin = (
  load: { url: string; sha256: string },
  ptr: string,
  extra: Partial<Origin> = {},
): Origin =>
  pinnedOrigin(
    load,
    "src/forge2/worlds/worlds-pin.generated.ts",
    ptr,
    "Frozen SYNTHETIC fork-demo tree (eval/world_forks/demo-tree.json), checked against its pinned SHA-256 on load.",
    extra,
  );

function parse(value: unknown): ForkTree {
  const t = value as ForkTree;
  const fail = (why: string): never => {
    throw new Error(`fork tree refused: ${why}`);
  };
  if (!t || t.schema !== "world-fork-demo/1") fail("unknown schema");
  if (t.label !== "SYNTHETIC") fail("the SYNTHETIC label is missing");
  const ids = new Set(t.nodes.map((n) => n.world_id));
  if (!ids.has(t.root)) fail("the root is not a node");
  for (const n of t.nodes)
    if (n.parent_world_id !== null && !ids.has(n.parent_world_id)) fail(`orphan node ${n.name}`);
  for (const d of t.diffs)
    if (!ids.has(d.a) || !ids.has(d.b)) fail("a diff names an unknown world");
  return t;
}

export const useForkTree = (): ForkLoad => usePinned(WORLD_FORKS_PIN, parse);
