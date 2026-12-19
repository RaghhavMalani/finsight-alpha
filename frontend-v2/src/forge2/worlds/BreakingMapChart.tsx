// The decision on a grid of two simultaneous shocks. Every cell is one evaluated fork.
import { svgProv } from "@/visual/origins";
import { breakingOrigin, type Axis, type Breaking } from "./breaking-view";

const S = 420;
const M = { l: 62, r: 10, t: 10, b: 48 };
const W = S - M.l - M.r;
const H = S - M.t - M.b;
const tick = (a: Axis, v: number) =>
  a.operation === "multiply" ? `${Math.round(v * 100)}%` : `${v}`;

export function BreakingMapChart({ load, thesis }: { load: Breaking; thesis: string }) {
  const { map } = load.body.theses[thesis];
  const [ax, ay] = [load.body.axes[map.x], load.body.axes[map.y]];
  const n = map.xs.length;
  const [cw, ch] = [W / n, H / n];
  const cx = (i: number) => M.l + (i + 0.5) * cw;
  const cy = (j: number) => S - M.b - (j + 0.5) * ch;
  const mid = (n - 1) / 2;
  const joint = map.nearest_joint;
  const { attrs, title } = svgProv(
    breakingOrigin(load, `/theses/${thesis}/map/share_holding`),
    "Share of the grid where the decision holds",
    map.share_holding?.toFixed(2) ?? "nothing decided",
  );
  const unit = (a: Axis) => (a.operation === "multiply" ? "shock, %" : "shock, points");
  return (
    <svg
      viewBox={`0 0 ${S} ${S}`}
      className="worlds-map"
      role="img"
      aria-label={`${thesis}: where the ${map.base_decision} decision holds when ${ax.label} and ${ay.label} are shocked together. The facts beside it give the nearest break.`}
      data-testid="breaking-map"
      data-cells={n * n}
    >
      <g {...attrs}>
        <title>{title}</title>
        {map.grid.map((row, j) =>
          row.map((d, i) => (
            <rect
              key={`${i}-${j}`}
              x={M.l + i * cw}
              y={S - M.b - (j + 1) * ch}
              width={cw - 1}
              height={ch - 1}
              className="worlds-cell"
              data-decision={d}
              data-holds={d === map.base_decision}
            />
          )),
        )}
      </g>
      <circle cx={cx(mid)} cy={cy(mid)} r={4.5} className="worlds-base" />
      {joint
        ? ["worlds-joint-edge", "worlds-joint"].map((c) => (
            <circle
              key={c}
              cx={cx(map.xs.indexOf(joint.x))}
              cy={cy(map.ys.indexOf(joint.y))}
              r={6}
              className={c}
            />
          ))
        : null}
      <g data-num-exempt="axis" className="worlds-axis">
        {[0, mid, n - 1].map((k) => (
          <g key={k}>
            <text x={cx(k)} y={S - M.b + 18} textAnchor="middle">
              {tick(ax, map.xs[k])}
            </text>
            <text x={M.l - 6} y={cy(k) + 4} textAnchor="end">
              {tick(ay, map.ys[k])}
            </text>
          </g>
        ))}
      </g>
      <text x={M.l + W / 2} y={S - 8} textAnchor="middle" className="worlds-axis-title">
        {ax.label} {unit(ax)}
      </text>
      <text
        transform={`translate(13 ${M.t + H / 2}) rotate(-90)`}
        textAnchor="middle"
        className="worlds-axis-title"
      >
        {ay.label} {unit(ay)}
      </text>
    </svg>
  );
}
