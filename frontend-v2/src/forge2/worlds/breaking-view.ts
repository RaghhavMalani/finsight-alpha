// Breaking points of the demo theses, read as a SHA-pinned static file.
import type { Origin } from "@/visual/Num";
import { pinnedOrigin, usePinned, type Pinned } from "@/visual/pinned";
import { BREAKING_PIN } from "./breaking-pin.generated";

export type Decision = "ACCEPT" | "REJECT" | "ABSTAIN";
export type Axis = {
  key: string;
  label: string;
  operation: "add" | "multiply";
  low: number;
  high: number;
};
export type Direction = { breaks_at: number | null; searched_to: number; returns: boolean };
export type Point = {
  axis: string;
  status: "BREAKS" | "HOLDS_IN_RANGE" | "NOTHING_DECIDED";
  down: Direction | null;
  up: Direction | null;
  nearest: number | null;
  nearest_in_typical_moves: number | null;
};
export type BreakingMap = {
  x: string;
  y: string;
  xs: number[];
  ys: number[];
  grid: Decision[][];
  base_decision: Decision;
  share_holding: number | null;
  nearest_joint: { x: number; y: number; to: Decision; share_of_range: number } | null;
};
export type BreakingView = {
  schema: "world-fork-breaking/1";
  label: "SYNTHETIC";
  note: string;
  generator: { steps_per_direction: number };
  axes: Record<string, Axis>;
  theses: Record<
    string,
    { rule: string; base_decision: Decision; points: Point[]; map: BreakingMap }
  >;
};
export type Breaking = Pinned<BreakingView>;

export const breakingOrigin = (
  load: { url: string; sha256: string },
  ptr: string,
  extra: Partial<Origin> = {},
): Origin =>
  pinnedOrigin(
    load,
    "src/forge2/worlds/breaking-pin.generated.ts",
    ptr,
    "Frozen SYNTHETIC breaking points (eval/world_forks/breaking-points.json), checked against their pinned SHA-256 on load.",
    extra,
  );

function parse(value: unknown): BreakingView {
  const v = value as BreakingView;
  const fail = (why: string): never => {
    throw new Error(`breaking points refused: ${why}`);
  };
  if (!v || v.schema !== "world-fork-breaking/1") fail("unknown schema");
  if (v.label !== "SYNTHETIC") fail("the SYNTHETIC label is missing");
  for (const [name, t] of Object.entries(v.theses)) {
    const { x, y, xs, ys, grid } = t.map;
    if ([x, y, ...t.points.map((p) => p.axis)].some((k) => !v.axes[k]))
      fail(`${name} names an undeclared axis`);
    if (grid.length !== ys.length || grid.some((r) => r.length !== xs.length))
      fail(`${name}'s map is not a full grid`);
  }
  return v;
}

export const useBreaking = () => usePinned(BREAKING_PIN, parse);
