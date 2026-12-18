// U8 fork tree: the frozen SYNTHETIC demo tree, read as a SHA-pinned static file.
import { useEffect, useState } from "react";
import type { Origin } from "@/visual/Num";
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

export type ForkLoad =
  | { status: "loading" }
  | { status: "unavailable"; reason: string }
  | { status: "ok"; tree: ForkTree; url: string; sha256: string };

/** A value read from the pinned demo tree: the page refuses bytes that do not hash to the pin. */
export function forkOrigin(
  load: { url: string; sha256: string },
  ptr: string,
  extra: Partial<Origin> = {},
): Origin {
  return {
    kind: "replay",
    src: load.url,
    sha256: load.sha256,
    shaNamedBy: "src/forge2/worlds/worlds-pin.generated.ts",
    ptr,
    note: "Frozen SYNTHETIC fork-demo tree (eval/world_forks/demo-tree.json), checked against its pinned SHA-256 on load.",
    ...extra,
  };
}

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

async function sha256Hex(bytes: ArrayBuffer) {
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}

export async function loadForkTree(): Promise<ForkLoad> {
  const { url, sha256, bytes: expected, maxBytes } = WORLD_FORKS_PIN;
  try {
    if (!globalThis.crypto?.subtle)
      return {
        status: "unavailable",
        reason: "Web Crypto is unavailable to verify the fork tree.",
      };
    const response = await fetch(url, { credentials: "omit", cache: "no-cache" });
    if (!response.ok)
      return { status: "unavailable", reason: `${url} returned HTTP ${response.status}` };
    const bytes = await response.arrayBuffer();
    if (bytes.byteLength > maxBytes)
      return { status: "unavailable", reason: `Oversized: ${bytes.byteLength} bytes.` };
    if (bytes.byteLength !== expected)
      return {
        status: "unavailable",
        reason: `Length mismatch: expected ${expected} bytes, received ${bytes.byteLength}.`,
      };
    const digest = await sha256Hex(bytes);
    if (digest !== sha256)
      return {
        status: "unavailable",
        reason: `SHA-256 mismatch: expected ${sha256.slice(0, 16)}…, received ${digest.slice(0, 16)}….`,
      };
    const tree = parse(JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes)));
    return { status: "ok", tree, url, sha256: digest };
  } catch (error) {
    return {
      status: "unavailable",
      reason: `Could not verify ${url}: ${error instanceof Error ? error.message : String(error)}`,
    };
  }
}

export function useForkTree(): ForkLoad {
  const [state, setState] = useState<ForkLoad>({ status: "loading" });
  useEffect(() => {
    let alive = true;
    void loadForkTree().then((s) => alive && setState(s));
    return () => {
      alive = false;
    };
  }, []);
  return state;
}
