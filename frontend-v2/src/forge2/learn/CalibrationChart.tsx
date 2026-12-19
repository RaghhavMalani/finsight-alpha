// Reliability diagram: forecast probability against observed frequency, with Wilson 95% intervals.
import { svgProv } from "@/visual/origins";
import { learnOrigin, type Component, type LearnSource } from "./learn-view";

const W = 420;
const H = 380;
const M = { l: 46, r: 14, t: 12, b: 42 };
const x = (p: number) => M.l + p * (W - M.l - M.r);
const y = (p: number) => H - M.b - p * (H - M.t - M.b);
const TICKS = [0, 0.25, 0.5, 0.75, 1];

export function CalibrationChart({
  load,
  component,
  ptr,
  synthetic,
}: {
  load: LearnSource;
  component: Component;
  ptr: string;
  synthetic: boolean;
}) {
  const filled = component.curve.flatMap((b, i) =>
    b.mean_p !== null && b.observed !== null && b.observed_ci95
      ? [{ i, n: b.n, p: b.mean_p, o: b.observed, ci: b.observed_ci95 }]
      : [],
  );
  const most = Math.max(1, ...filled.map((b) => b.n));
  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      className="learn-chart"
      role="img"
      aria-label={`${synthetic ? "Synthetic example. " : ""}Calibration of ${component.component}: observed frequency against forecast probability. The table beside it holds the same values.`}
      data-testid="calibration-chart"
      data-points={filled.length}
    >
      <g data-num-exempt="axis" className="learn-axis">
        {TICKS.map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1={y(0)} y2={y(1)} />
            <line x1={x(0)} x2={x(1)} y1={y(t)} y2={y(t)} />
            <text x={x(t)} y={H - M.b + 16} textAnchor="middle">
              {t}
            </text>
            <text x={M.l - 8} y={y(t) + 4} textAnchor="end">
              {t}
            </text>
          </g>
        ))}
      </g>
      {synthetic && (
        <text x={x(0) + 8} y={y(1) + 16} className="learn-axis-title">
          SYNTHETIC
        </text>
      )}
      <text x={x(0.5)} y={H - 6} textAnchor="middle" className="learn-axis-title">
        forecast probability
      </text>
      <text
        transform={`translate(12 ${y(0.5)}) rotate(-90)`}
        textAnchor="middle"
        className="learn-axis-title"
      >
        observed frequency
      </text>
      <line x1={x(0)} y1={y(0)} x2={x(1)} y2={y(1)} className="learn-ideal" />
      <polyline
        points={filled.map((b) => `${x(b.p)},${y(b.o)}`).join(" ")}
        className="learn-line"
      />
      {filled.map((b) => {
        const { attrs, title } = svgProv(
          learnOrigin(load, `${ptr}/curve/${b.i}/observed`),
          `Forecast ${b.p.toFixed(3)}, observed in ${b.n}`,
          b.o.toFixed(3),
        );
        return (
          <g key={b.i} {...attrs} className="learn-point">
            <title>{title}</title>
            <line x1={x(b.p)} x2={x(b.p)} y1={y(b.ci[0])} y2={y(b.ci[1])} />
            <circle cx={x(b.p)} cy={y(b.o)} r={3 + 6 * Math.sqrt(b.n / most)} />
          </g>
        );
      })}
    </svg>
  );
}
