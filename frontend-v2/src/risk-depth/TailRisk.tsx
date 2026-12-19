// U14: the tail risk of a labelled example portfolio, read from one pinned report.
import type { ReactNode } from "react";
import { industry } from "@/dynamics1/industries";
import { Hash, Num, Src, type NumFormat } from "@/visual/Num";
import { num, ref } from "@/visual/origins";
import { pinnedOrigin, usePinned, type Pinned } from "@/visual/pinned";
import { RISK_DEPTH_PIN } from "./risk-depth-pin.generated";

type Tail = { var: number; es: number };
type Backtest = {
  breaches: number;
  expected: number;
  p_coverage: number;
  p_independence: number;
  shortfall: { p: number };
};
type Report = {
  schema: "risk-depth/1";
  status: "EXAMPLE_PORTFOLIO";
  portfolio: string;
  data: { first: string; last: string };
  industries: string[];
  tails: { recent: Tail; extreme_value_99_9: Tail };
  backtest: Record<string, Backtest | number>;
  drawdown: { probabilities: { loss: number; p: number }[] };
  episodes: Record<string, { max_drawdown: number }>;
  forks: Record<string, Tail & { world_id: string }>;
  joint_tails: {
    mean_tail_dependence: number;
    tail_dependence: number[][];
    all_history: { mean_tail_dependence: number };
  };
  factors: { factor_share: number[]; specific_share: number };
  liquidity: { cost: number | null; missing: string[] };
};
type Source = Pinned<Report>;

function parse(value: unknown): Report {
  const r = value as Report;
  if (r?.schema !== "risk-depth/1") throw new Error("Tail risk refused: unknown schema");
  if (r.status !== "EXAMPLE_PORTFOLIO")
    throw new Error("Tail risk refused: the example label is missing");
  return r;
}
const origin = (load: Source, ptr: string) =>
  pinnedOrigin(
    load,
    "src/risk-depth/risk-depth-pin.generated.ts",
    ptr,
    "Tail-risk report (eval/risk_depth/report.json), checked against its pinned SHA-256 on load.",
  );

const FORECAST: Record<string, string> = {
  "normal with moving volatility": "Normal curve, moving volatility",
  "last 1,000 days": "The last thousand days",
  "past shocks at today's volatility": "Past shocks at today’s volatility",
};
const MISSING: Record<string, string> = {
  half_spread: "bid-ask spread",
  daily_volume_value: "traded volume",
};
/** The report's numbers for this read as a pass at the usual 5% level. */
const OK = 0.05;

function Block({
  title,
  lead,
  children,
}: {
  title: string;
  lead: ReactNode;
  children?: ReactNode;
}) {
  return (
    <section aria-label={title} className="border border-divider">
      <header className="border-b border-divider bg-raised p-4">
        <h2 className="text-[15px] font-medium">{title}</h2>
      </header>
      <div className="space-y-4 p-4">
        <p className="max-w-3xl text-[13px] leading-relaxed">{lead}</p>
        {children}
      </div>
    </section>
  );
}

function Bar({ share, tone = "bg-primary" }: { share: number; tone?: string }) {
  return (
    <div aria-hidden className="h-2 min-w-16 bg-divider/50">
      <div className={`h-2 ${tone}`} style={{ width: `${Math.min(1, share) * 100}%` }} />
    </div>
  );
}

const TH = "py-2 pr-4 text-left text-[11px] font-normal text-muted-foreground";
const TD = "border-t border-divider py-2 pr-4 align-middle";
// On a phone a row of the forecast table becomes a labelled block, so no verdict is off screen.
const ROW = "max-lg:block max-lg:border-t max-lg:border-divider max-lg:py-2";
const CELL = "max-lg:block max-lg:border-0 max-lg:py-1";
const LABEL =
  "max-lg:before:mr-2 max-lg:before:text-muted-foreground max-lg:before:content-[attr(data-label)]";

function Report({ load }: { load: Source }) {
  const r = load.body;
  const n = (ptr: string, v: number | null | undefined, label: string, fmt: NumFormat = "ret") => (
    <Num n={num(origin(load, ptr), v, fmt)} label={label} />
  );
  const forecasts = Object.entries(r.backtest).filter(
    (e): e is [string, Backtest] => typeof e[1] !== "number",
  );
  const verdict = (ptr: string, p: number, good: string, bad: string, label: string) => (
    <>
      <span className={p >= OK ? "text-up" : "text-down"}>{p >= OK ? good : bad}</span>{" "}
      <span className="text-muted-foreground">
        (p{" "}
        <Num
          n={num(origin(load, ptr), p, "p")}
          label={label}
          display={p < 0.001 ? "<0.001" : p.toFixed(3)}
        />
        )
      </span>
    </>
  );
  const worst = Math.max(...Object.values(r.forks).map((f) => f.es));
  const depth = r.joint_tails.tail_dependence;
  const pair = (i: number, j: number) => (
    <Num
      n={num(origin(load, `/joint_tails/tail_dependence/${i}/${j}`), depth[i][j], "ret")}
      label={`${industry(r.industries[i])} and ${industry(r.industries[j])}, recent`}
      display={`${Math.round(depth[i][j] * 100)}%`}
    />
  );
  const top = Math.max(...depth.flatMap((row, i) => row.filter((_, j) => i !== j)));
  const row = depth.findIndex((line, i) => line.some((v, j) => i !== j && v === top));
  const strongest = [row, depth[row].findIndex((v, j) => j !== row && v === top)];
  return (
    <div className="space-y-4" data-testid="tail-risk">
      <div className="border-l-4 border-primary bg-primary/5 p-4" data-testid="tail-risk-label">
        <p className="text-[13px]">
          <strong className="text-primary">EXAMPLE PORTFOLIO</strong> · Equal weights in ten US
          industries, not anyone’s holdings and not advice. Daily returns from{" "}
          <Src t={{ ...origin(load, "/data/first"), t: r.data.first }} label="First session" /> to{" "}
          <Src t={{ ...origin(load, "/data/last"), t: r.data.last }} label="Last session" />.
        </p>
      </div>

      <Block
        title="How bad is a bad day?"
        lead={
          <>
            One day in forty loses{" "}
            {n("/tails/recent/var", r.tails.recent.var, "VaR, one day in forty")} or more; when it
            does, the average loss is{" "}
            {n("/tails/recent/es", r.tails.recent.es, "Expected shortfall")}. One day in a thousand
            loses{" "}
            {n(
              "/tails/extreme_value_99_9/var",
              r.tails.extreme_value_99_9.var,
              "VaR, one day in a thousand",
            )}{" "}
            or more, with an average of{" "}
            {n(
              "/tails/extreme_value_99_9/es",
              r.tails.extreme_value_99_9.es,
              "Shortfall beyond it",
            )}
            .
          </>
        }
      >
        <p className="max-w-3xl text-[12px] text-muted-foreground">
          The first pair comes from the last thousand sessions. The second is fitted to the tail of
          the whole history, because such days are too rare to count directly.
        </p>
      </Block>

      <Block
        title="Which forecast of a bad day holds up?"
        lead="Each method forecast tomorrow’s one-in-forty loss, every day. A good one is broken as often as it says, by as much as it says, and at random. Only the last gets the first two right, and even its breaks come in clusters."
      >
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Forecast checks">
          <table
            role="table"
            className="w-full text-[12.5px] max-lg:block lg:min-w-[680px]"
            data-testid="tail-backtest"
          >
            <thead role="rowgroup" className="max-lg:sr-only">
              <tr role="row">
                <th role="columnheader" scope="col" className={TH}>
                  Forecast
                </th>
                <th role="columnheader" scope="col" className={TH}>
                  Breaks
                </th>
                <th role="columnheader" scope="col" className={TH}>
                  How often
                </th>
                <th role="columnheader" scope="col" className={TH}>
                  How often and how large
                </th>
                <th role="columnheader" scope="col" className={TH}>
                  At random
                </th>
              </tr>
            </thead>
            <tbody role="rowgroup" className="max-lg:block">
              {forecasts.map(([name, b]) => {
                const p = `/backtest/${name}`;
                return (
                  <tr role="row" key={name} className={ROW}>
                    <th
                      role="rowheader"
                      scope="row"
                      className={`${TD} ${CELL} text-left font-medium`}
                    >
                      {FORECAST[name] ?? name}
                    </th>
                    <td role="cell" data-label="Breaks" className={`${TD} ${CELL} ${LABEL}`}>
                      {n(`${p}/breaches`, b.breaches, "Breaks", "int")}, expected{" "}
                      {n(`${p}/expected`, b.expected, "Breaks expected", "int")}
                    </td>
                    <td role="cell" data-label="How often" className={`${TD} ${CELL} ${LABEL}`}>
                      {verdict(
                        `${p}/p_coverage`,
                        b.p_coverage,
                        "as forecast",
                        b.breaches > b.expected ? "too often" : "too rarely",
                        "Kupiec test",
                      )}
                    </td>
                    <td
                      role="cell"
                      data-label="How often and how large"
                      className={`${TD} ${CELL} ${LABEL}`}
                    >
                      {verdict(
                        `${p}/shortfall/p`,
                        b.shortfall.p,
                        "as forecast",
                        "larger than forecast",
                        "Acerbi–Székely test",
                      )}
                    </td>
                    <td role="cell" data-label="At random" className={`${TD} ${CELL} ${LABEL}`}>
                      {verdict(
                        `${p}/p_independence`,
                        b.p_independence,
                        "yes",
                        "clustered",
                        "Christoffersen test",
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="text-[12px] text-muted-foreground">
          “As forecast” means the test found no fault at the usual level. It is not proof.
        </p>
      </Block>

      <div className="grid gap-4 *:min-w-0 xl:grid-cols-2">
        <Block
          title="How deep could a year go?"
          lead="The chance of a fall of at least this much within the next year, if that year is made of months like the past ones."
        >
          <table className="w-full text-[12.5px]" data-testid="tail-drawdown">
            <thead>
              <tr>
                <th scope="col" className={TH}>
                  Fall of at least
                </th>
                <th scope="col" className={TH} colSpan={2}>
                  Chance
                </th>
              </tr>
            </thead>
            <tbody>
              {r.drawdown.probabilities.map((d, i) => (
                <tr key={d.loss}>
                  <th scope="row" className={`${TD} text-left font-medium`}>
                    {n(`/drawdown/probabilities/${i}/loss`, d.loss, "Fall of at least")}
                  </th>
                  <td className={`${TD} w-1/2`}>
                    <Bar share={d.p} />
                  </td>
                  <td className={TD}>
                    {n(`/drawdown/probabilities/${i}/p`, d.p, "Chance within a year")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-[12px] text-muted-foreground">
            Past falls of the same portfolio, some lasting longer than a year:{" "}
            {Object.entries(r.episodes).map(([name, e], i, all) => (
              <span key={name}>
                {i > 0 && (i === all.length - 1 ? " and " : ", ")}
                {n(`/episodes/${name}/max_drawdown`, e.max_drawdown, `Deepest fall, ${name}`)} (
                <span data-num-exempt="copy">{name}</span>)
              </span>
            ))}
            .
          </p>
        </Block>

        <Block
          title="What if?"
          lead="The average loss on a one-in-forty day, measured again after changing one thing."
        >
          <table className="w-full text-[12.5px]" data-testid="tail-forks">
            <thead>
              <tr>
                <th scope="col" className={TH}>
                  Change
                </th>
                <th scope="col" className={TH}>
                  Average loss on a bad day
                </th>
                <th scope="col" className={TH}>
                  Record
                </th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(r.forks).map(([name, f]) => (
                <tr key={name}>
                  <th scope="row" className={`${TD} text-left font-medium`} data-num-exempt="copy">
                    {name}
                  </th>
                  <td className={TD}>
                    {n(`/forks/${name}/es`, f.es, "Expected shortfall")}
                    <Bar share={f.es / worst} />
                  </td>
                  <td className={TD}>
                    <Hash
                      h={ref(origin(load, `/forks/${name}/world_id`), f.world_id)}
                      label="World id"
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Block>
      </div>

      <div className="grid gap-4 *:min-w-0 xl:grid-cols-2">
        <Block
          title="Do industries crash together?"
          lead={
            <>
              When one industry crashes, a fitted model puts the chance that any one other does too,
              on the most extreme days, at{" "}
              {n(
                "/joint_tails/all_history/mean_tail_dependence",
                r.joint_tails.all_history.mean_tail_dependence,
                "Tail dependence, whole history",
              )}{" "}
              over the whole history, and at{" "}
              {n(
                "/joint_tails/mean_tail_dependence",
                r.joint_tails.mean_tail_dependence,
                "Tail dependence, recent",
              )}{" "}
              over the last thousand sessions. A bell-curve model says that chance fades to nothing.
            </>
          }
        >
          <p className="text-[12px] text-muted-foreground sm:hidden">Scroll the grid sideways →</p>
          <div
            className="overflow-x-auto"
            tabIndex={0}
            role="region"
            aria-label="Joint crashes by industry pair"
          >
            <table className="text-[11px]" data-testid="tail-joint">
              <thead>
                <tr>
                  <td className="sticky left-0 z-10 bg-background" />
                  {r.industries.map((name) => (
                    <th
                      key={name}
                      scope="col"
                      className="px-1 pb-1 font-normal text-muted-foreground"
                    >
                      <abbr title={industry(name)} className="no-underline">
                        {name}
                      </abbr>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {depth.map((row, i) => (
                  <tr key={r.industries[i]}>
                    <th
                      scope="row"
                      className="sticky left-0 z-10 bg-background pr-2 text-left font-normal text-muted-foreground"
                    >
                      {industry(r.industries[i])}
                    </th>
                    {row.map((v, j) => (
                      <td
                        key={r.industries[j]}
                        className="p-0.5 text-center"
                        style={
                          i === j
                            ? undefined
                            : {
                                background: `color-mix(in oklab, var(--primary) ${(v / top) * 55}%, transparent)`,
                              }
                        }
                      >
                        {i !== j && pair(i, j)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-[12px] text-muted-foreground">
            The fitted chance for each pair over the last thousand sessions. Shading runs from none
            to the strongest pair, {pair(strongest[0], strongest[1])}.
          </p>
        </Block>

        <Block
          title="What drives it, and what is missing"
          lead={
            <>
              Over the last thousand sessions, the market itself explains{" "}
              {n(
                "/factors/factor_share/0",
                r.factors.factor_share[0],
                "Share of variance from the market",
              )}{" "}
              of the variance. Spreading across industries removes little of that.
            </>
          }
        >
          <div className="flex h-5" aria-hidden>
            <div className="bg-primary" style={{ width: `${r.factors.factor_share[0] * 100}%` }} />
            <div className="flex-1 bg-divider" />
          </div>
          <dl className="space-y-3 text-[12.5px]">
            <div>
              <dt className="font-medium">Cost of selling: not measured</dt>
              <dd className="text-muted-foreground">
                This data has no {r.liquidity.missing.map((m) => MISSING[m] ?? m).join(" and no ")},
                so there is no estimate.
              </dd>
            </div>
            <div>
              <dt className="font-medium">Contagion: not measured</dt>
              <dd className="text-muted-foreground">
                The model exists, but our test of information flow between these industries found no
                links, so there is no real network to run it on.
              </dd>
            </div>
          </dl>
        </Block>
      </div>
    </div>
  );
}

export default function TailRisk() {
  const load = usePinned(RISK_DEPTH_PIN, parse);
  if (load.status === "loading")
    return (
      <p role="status" className="border border-divider p-6 text-muted-foreground">
        Checking the tail-risk report…
      </p>
    );
  if (load.status === "unavailable")
    return (
      <p role="alert" className="border border-down/40 p-4 text-down">
        TAIL RISK UNAVAILABLE · {load.reason}
      </p>
    );
  return <Report load={load} />;
}
