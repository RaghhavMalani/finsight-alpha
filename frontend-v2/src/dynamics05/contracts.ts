import type { Origin } from "@/visual/Num";
import { D05_VIEW_PIN } from "./d05-pin.generated";

/**
 * The D0.5 Theory Tournament view, as scripts/export_dynamics_d05_view.py writes it. The page reads
 * only this pinned, content-addressed export (never the API): its file name and SHA-256 are compiled
 * in by d05-pin.generated.ts, and loadD05View refuses any other bytes.
 */
export type SeriesId = "us_market" | "in_market";
export type ClaimFlags = Record<string, boolean>;

export type ScoreRow = {
  config: string;
  family: string;
  roles: string[];
  qlike: number;
  rmse_vol: number;
  mcs_p: number;
  in_mcs: boolean;
  coverage: number;
  coverage_ci: [number, number];
  calibration: string;
  stability: string;
  beats_benchmark_folds: number;
  folds: number;
  dev_qlike: number;
  n: number;
};
export type SeriesScore = {
  label: string;
  spa_p: number;
  spa_p_holm: number;
  benchmark_mcs_p: number;
  benchmark_mcs_p_holm: number;
  benchmark: string;
  superior_set_basis: string;
  theory_vs_har: string;
  stability_note: string;
  rows: ScoreRow[];
  sensitivity: Record<
    string,
    { decisive: boolean; spa_p: number; benchmark_mcs_p: number; mcs_excluded: string[] }
  >;
};
export type NearThreshold = {
  alpha: number;
  spa_p: number;
  spa_p_holm: number;
  holm_multiplier: number;
  reps: number;
  count: number;
  count_cut: number;
  margin: number;
  mc_se: number;
  mc_se_holm: number;
  near: boolean;
};
export type Grid = { x: number[]; u: number[]; drift: number[] };
export type LandscapeModel = {
  config: string;
  state: string;
  drift: string;
  potential: string;
  support: [number, number];
  support_rule: string;
  grid: Grid;
  minimum?: number;
  minimum_in_support?: boolean;
  theta?: number;
  mu?: number;
  sigma?: number;
  kappa?: number;
  persistence?: number;
  coefficients?: number[];
  m?: number;
  s?: number;
  linear?: boolean;
  shape?: string;
};
export type FixedPoint = {
  z: number;
  log_var: number;
  vol: number;
  slope: number;
  abs_slope: number;
  stable: boolean;
  in_support: boolean;
  in_clip: boolean;
};
export type RegimeSeries = {
  config: string;
  map: string;
  state: string;
  coefficients: number[];
  feature_names: string[];
  m: number;
  s: number;
  zmin: number;
  zmax: number;
  c1: number;
  c1_se_hac: number;
  se_basis: string;
  interval: [number, number];
  interval_rule: string;
  linear: boolean;
  nonlinear_terms: number;
  fitted_fixed_points: FixedPoint[];
  sweep: { c1: number; fixed_points: FixedPoint[] }[];
  bifurcation_in_interval: boolean;
  statement: string;
};
export type HawkesSeries = {
  config: string;
  mu: number;
  alpha: number;
  beta: number;
  branching: number;
  threshold_abs_log_return: number;
  quantile: number;
  cascade_size: number;
  stationary_rate: number;
  half_life_sessions: number;
  kernel: { t: number[]; phi: number[] };
  offspring: { k: number[]; n_k: number[] };
  beta_lower_bound: number;
  beta_at_lower_bound: boolean;
  decay_identified: boolean;
  decay_note: string;
};
export type FokkerSeries = {
  config: string;
  theta: number;
  mu: number;
  sigma: number;
  state: string;
  x0_percentiles: number[];
  x0: number[];
  x0_vol: number[];
  x0_rule: string;
  grid: number[];
  frames: { t: number; paths: { mean: number; var: number; density: number[] | null }[] }[];
  stationary: { mean: number; var: number; density: number[] };
  holdout_histogram: {
    edges: number[];
    counts: number[];
    density: number[];
    n: number;
    what: string;
  };
};
export type PhaseSeries = {
  points: [string, number, number, number, 0 | 1][];
  n_development: number;
  n_holdout: number;
  n_gap: number;
  shown_development: number;
  shown_holdout: number;
  first_origin: string;
  last_origin: string;
};
export type D05View = {
  schema: "dynamics-d05-view/1";
  version: string;
  status: { label: string; why: string; source: string };
  evidence: {
    verifier: string;
    verified: boolean;
    anchored: boolean;
    freeze_sha256: string;
    seal_sha256: string;
    spec_sha256: string;
    preregistration_sha256: string;
    registration_sha256: string;
    files: Record<string, string>;
  };
  claim_flags: ClaimFlags;
  series_order: SeriesId[];
  series: Record<
    SeriesId,
    {
      label: string;
      proxy_for: string;
      proxy_note: string;
      definition: string;
      licence: {
        dataset_key: string;
        status: string;
        permitted_uses: string[];
        attribution: string | null;
        terms_url: string | null;
      };
    }
  >;
  scoreboard: {
    general: string;
    general_rule: string;
    block: number;
    mcs_alpha: number;
    spa_alpha: number;
    reps: number;
    nominal_coverage: number;
    coverage_ci: number;
    series: Record<SeriesId, SeriesScore>;
  };
  near_threshold: {
    rule: string;
    source: string;
    series: Record<SeriesId, NearThreshold>;
  };
  local_only_replication: {
    series: Record<SeriesId, "AGREE" | "DISAGREE">;
    source: string;
    comparison: Record<SeriesId, string>;
    note: string;
  };
  phase: {
    definition: string;
    class_rule: string;
    thinning: string;
    caveat: string;
    series: Record<SeriesId, PhaseSeries>;
  };
  landscape: {
    caveat: string;
    series: Record<SeriesId, { ou: LandscapeModel; sindy: LandscapeModel; heston: LandscapeModel }>;
  };
  fokker_planck: {
    model: string;
    times: number[];
    caveat: string;
    series: Record<SeriesId, FokkerSeries>;
  };
  hawkes: {
    units: Record<string, string>;
    events: string;
    model: string;
    series: Record<SeriesId, HawkesSeries>;
    cross_edges: { from: SeriesId; to: SeriesId; status: string }[];
    cross_note: string;
  };
  regime: Record<SeriesId, RegimeSeries>;
  export_sha256: string;
};

export type D05Load = { view: D05View; url: string; sha256: string };

class Malformed extends Error {}
const fail = (why: string): never => {
  throw new Malformed(`D0.5 view export refused: ${why}`);
};

async function sha256Hex(bytes: ArrayBuffer) {
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}

const SERIES: SeriesId[] = ["us_market", "in_market"];

/** Structural checks: the page draws nothing from a view it cannot read completely. */
export function parseD05View(value: unknown): D05View {
  const v = value as D05View;
  if (!v || typeof v !== "object" || v.schema !== "dynamics-d05-view/1") fail("unknown schema");
  if (v.status?.label !== "EXPLORATORY") fail("the EXPLORATORY status is missing");
  if (!v.claim_flags || Object.values(v.claim_flags).some((f) => f !== false))
    fail("a claim flag is not false");
  if (JSON.stringify(v.series_order) !== JSON.stringify(SERIES)) fail("unexpected series");
  for (const k of ["mcs_alpha", "spa_alpha", "nominal_coverage", "coverage_ci"] as const) {
    const x = v.scoreboard?.[k];
    if (typeof x !== "number" || !(x > 0 && x < 1))
      fail(`scoreboard ${k} missing or out of (0, 1)`);
  }
  for (const sid of SERIES) {
    if (!v.scoreboard?.series?.[sid]?.rows?.length) fail(`no scoreboard for ${sid}`);
    if (typeof v.near_threshold?.series?.[sid]?.near !== "boolean")
      fail(`no near-threshold note for ${sid}`);
    if (!v.phase?.series?.[sid]?.points?.length) fail(`no phase points for ${sid}`);
    if (!v.landscape?.series?.[sid]?.ou?.grid) fail(`no landscape for ${sid}`);
    if (!v.fokker_planck?.series?.[sid]?.frames?.length) fail(`no density frames for ${sid}`);
    if (!v.hawkes?.series?.[sid]) fail(`no Hawkes fit for ${sid}`);
    if (!v.regime?.[sid]?.sweep?.length) fail(`no regime sweep for ${sid}`);
    const lic = v.series?.[sid]?.licence;
    if (lic?.status !== "ACTIVE" || !lic.permitted_uses?.includes("publish_derived"))
      fail(`${sid} is not licensed for derived publication`);
  }
  return v;
}

/**
 * Fetch the pinned export (same origin) and refuse it unless its SHA-256 equals the compiled pin.
 * Every failure throws with its reason; the page then shows UNAVAILABLE, never a number.
 */
export async function loadD05View(): Promise<D05Load> {
  const { url, sha256, maxBytes } = D05_VIEW_PIN;
  if (!globalThis.crypto?.subtle)
    throw new Error(
      "Web Crypto is unavailable (a secure context is required) to verify the export.",
    );
  const response = await fetch(url, { credentials: "omit", cache: "no-cache" });
  if (!response.ok) throw new Error(`${url} returned HTTP ${response.status}`);
  const bytes = await response.arrayBuffer();
  if (bytes.byteLength > maxBytes)
    throw new Error(`Oversized: ${bytes.byteLength} bytes, over the ${maxBytes} limit.`);
  const digest = await sha256Hex(bytes);
  if (digest !== sha256)
    throw new Error(`SHA-256 ${digest} does not match the pinned ${sha256}; nothing is drawn.`);
  const view = parseD05View(JSON.parse(new TextDecoder().decode(bytes)));
  return { view, url, sha256 };
}

/** A value read from the pinned export; the pointer addresses the export JSON (RFC 6901). */
export function d05Origin(load: D05Load, ptr: string, extra: Partial<Origin> = {}): Origin {
  return {
    kind: "replay",
    src: load.url,
    sha256: load.sha256,
    shaNamedBy: "src/dynamics05/d05-pin.generated.ts",
    ptr,
    note: "Pinned D0.5 view export (scripts/export_dynamics_d05_view.py from the frozen dynamics-d0.5 evidence), checked against its compiled SHA-256 on load.",
    ...extra,
  };
}

export const SERIES_SHORT: Record<SeriesId, string> = {
  us_market: "US market factor",
  in_market: "India market factor",
};
