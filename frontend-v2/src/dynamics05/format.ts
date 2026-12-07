import { useEffect, useState } from "react";

/** Display rules (the verifier codes the same rules independently). */
export const MINUS = "−";
export const signed = (s: string) => s.replace(/^-/, MINUS);
export const fixed = (v: number, d: number) => signed(v.toFixed(d));
/** Four significant digits, never in exponent notation for the magnitudes shown here. */
export const sig = (v: number, digits = 4) => {
  if (v === 0) return "0";
  const mag = Math.floor(Math.log10(Math.abs(v)));
  const decimals = Math.max(0, digits - 1 - mag);
  return signed(v.toFixed(decimals));
};
export const pct = (v: number, d = 1) => `${(v * 100).toFixed(d)}%`;

export function useReducedMotion() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const q = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => setReduced(q.matches);
    sync();
    q.addEventListener("change", sync);
    return () => q.removeEventListener("change", sync);
  }, []);
  return reduced;
}

/** Linear scale helper for the SVG charts. */
export function scale(d0: number, d1: number, r0: number, r1: number) {
  const k = d1 === d0 ? 0 : (r1 - r0) / (d1 - d0);
  return (v: number) => r0 + (v - d0) * k;
}

/** Nice round tick marks across [lo, hi]: scale marks, not data values. */
export function ticks(lo: number, hi: number, count = 5): number[] {
  const span = hi - lo;
  if (!(span > 0)) return [lo];
  const step0 = span / count;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0) ?? 10 * mag;
  const out: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-12; v += step)
    out.push(Number(v.toPrecision(12)));
  return out;
}

export function tickLabel(v: number) {
  const a = Math.abs(v);
  if (a === 0) return "0";
  return signed(
    a >= 100
      ? v.toFixed(0)
      : a >= 1
        ? String(Number(v.toFixed(2)))
        : String(Number(v.toPrecision(2))),
  );
}

/** An SVG line path from points. */
export function path(xs: number[], ys: number[]) {
  return xs.map((x, i) => `${i ? "L" : "M"}${x.toFixed(1)},${ys[i].toFixed(1)}`).join("");
}
