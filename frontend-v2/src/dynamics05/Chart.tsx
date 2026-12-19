import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { path, scale, tickLabel, ticks } from "./format";

/** An SVG chart drawn at the container's pixel width, so its text stays at its stated size. */
export type Curve = {
  xs: number[];
  ys: (number | null)[];
  cls: string;
  label: string;
  end?: string;
};
export type Bar = { x0: number; x1: number; y: number };
export type Marker = { x: number; cls: string; label: string };
export type Dot = { x: number; y: number; cls: string; label: string; hollow?: boolean };

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(600);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const sync = () => setW(Math.max(240, Math.floor(el.getBoundingClientRect().width)));
    sync();
    const ro = new ResizeObserver(sync);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return { ref, w };
}

export function Chart({
  curves = [],
  bars = [],
  markers = [],
  dots = [],
  xDomain,
  yDomain,
  xLabel,
  yLabel,
  height = 240,
  title,
  testid,
  overlay,
}: {
  curves?: Curve[];
  bars?: Bar[];
  markers?: Marker[];
  dots?: Dot[];
  xDomain: [number, number];
  yDomain: [number, number];
  xLabel: string;
  yLabel: string;
  height?: number;
  title: string;
  testid?: string;
  overlay?: ReactNode;
}) {
  const { ref, w } = useWidth();
  const pad = { l: 68, r: curves.some((c) => c.end) ? 64 : 14, t: 12, b: 40 };
  const sx = scale(xDomain[0], xDomain[1], pad.l, w - pad.r);
  const sy = scale(yDomain[0], yDomain[1], height - pad.b, pad.t);
  const xt = ticks(xDomain[0], xDomain[1], w < 420 ? 4 : 6);
  const yt = ticks(yDomain[0], yDomain[1], 4);
  const clampY = (y: number) => Math.max(pad.t, Math.min(height - pad.b, sy(y)));
  return (
    <div className="d05-chart" ref={ref} data-testid={testid}>
      <svg width={w} height={height} viewBox={`0 0 ${w} ${height}`} role="img" aria-label={title}>
        <title>{title}</title>
        <g data-num-exempt="axis" className="d05-axis">
          {xt.map((t) => (
            <g key={`x${t}`}>
              <line x1={sx(t)} x2={sx(t)} y1={pad.t} y2={height - pad.b} className="d05-gridline" />
              <text x={sx(t)} y={height - pad.b + 15} textAnchor="middle">
                {tickLabel(t)}
              </text>
            </g>
          ))}
          {yt.map((t) => (
            <g key={`y${t}`}>
              <line x1={pad.l} x2={w - pad.r} y1={sy(t)} y2={sy(t)} className="d05-gridline" />
              <text x={pad.l - 6} y={sy(t) + 4} textAnchor="end">
                {tickLabel(t)}
              </text>
            </g>
          ))}
          <text
            x={(pad.l + w - pad.r) / 2}
            y={height - 6}
            textAnchor="middle"
            className="d05-axis-title"
          >
            {xLabel}
          </text>
          <text
            x={12}
            y={(pad.t + height - pad.b) / 2}
            textAnchor="middle"
            transform={`rotate(-90 12 ${(pad.t + height - pad.b) / 2})`}
            className="d05-axis-title"
          >
            {yLabel}
          </text>
        </g>
        {bars.map((b, i) => (
          <rect
            key={i}
            x={sx(b.x0)}
            width={Math.max(0, sx(b.x1) - sx(b.x0) - 1)}
            y={clampY(b.y)}
            height={Math.max(0, height - pad.b - clampY(b.y))}
            className="d05-bar"
          />
        ))}
        {markers.map((m, i) => (
          <line
            key={i}
            x1={sx(m.x)}
            x2={sx(m.x)}
            y1={pad.t}
            y2={height - pad.b}
            className={`d05-marker ${m.cls}`}
          >
            <title>{m.label}</title>
          </line>
        ))}
        {curves.map((c, i) => {
          // Break the line wherever a value is absent (outside a support, or not a root).
          const segs: { xs: number[]; ys: number[] }[] = [];
          let cur: { xs: number[]; ys: number[] } | null = null;
          c.xs.forEach((x, j) => {
            const y = c.ys[j];
            if (y == null || !Number.isFinite(y)) {
              cur = null;
              return;
            }
            if (!cur) {
              cur = { xs: [], ys: [] };
              segs.push(cur);
            }
            cur.xs.push(sx(x));
            cur.ys.push(clampY(y));
          });
          return (
            <g key={i} className={`d05-curve ${c.cls}`}>
              <title>{c.label}</title>
              {segs.map((s, k) => (
                <path key={k} d={path(s.xs, s.ys)} />
              ))}
              {c.end && segs.length > 0 && (
                <text
                  x={w - pad.r + 6}
                  y={segs[segs.length - 1].ys.at(-1)! + 4}
                  className="d05-end"
                >
                  {c.end}
                </text>
              )}
            </g>
          );
        })}
        {dots.map((d, i) => (
          <circle
            key={i}
            cx={sx(d.x)}
            cy={clampY(d.y)}
            r={4.5}
            className={`d05-pt ${d.cls} ${d.hollow ? "hollow" : ""}`}
          >
            <title>{d.label}</title>
          </circle>
        ))}
      </svg>
      {overlay}
    </div>
  );
}
