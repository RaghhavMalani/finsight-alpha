// U8 fork tree, diff and thesis survival, drawn only from the pinned SYNTHETIC demo tree.
import { useState } from "react";
import { Hash, Num, Src } from "@/visual/Num";
import { num, ref } from "@/visual/origins";
import {
  InstrumentPanel,
  LoadingState,
  StatusMark,
  UnavailableState,
} from "@/forge2/shared/SurfacePrimitives";
import type { Pinned } from "@/visual/pinned";
import { forkOrigin, useForkTree, type ForkTree } from "./fork-tree";

type Loaded = Pinned<ForkTree>;

const OP = { add: "+", multiply: "×", replace: "=" } as const;

function Interventions({ load, i }: { load: Loaded; i: number }) {
  const node = load.body.nodes[i];
  if (!node.interventions.length)
    return <span className="agents-muted">root: no intervention</span>;
  return (
    <ul className="m-0 list-none p-0" data-testid="fork-interventions">
      {node.interventions.map((s, k) => (
        <li key={k} className="agents-mono">
          <span data-num-exempt="id">
            {s.dataset}.{s.column} {OP[s.operation]}{" "}
          </span>
          <Num
            n={num(forkOrigin(load, `/nodes/${i}/interventions/${k}/value`), s.value, "x")}
            label={`${s.dataset}.${s.column} shock`}
          />
          <span className="agents-muted">
            {" "}
            · {s.scope === "all" ? "every visible row" : "latest visible time"}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** A world's declared name, with its source (names hold numbers such as "-50 bp"). */
function WorldName({ load, i }: { load: Loaded; i: number }) {
  return (
    <Src
      t={{ ...forkOrigin(load, `/nodes/${i}/name`), t: load.body.nodes[i].name }}
      label="World"
    />
  );
}

function DiffView({ load, nodeIndex }: { load: Loaded; nodeIndex: number }) {
  const node = load.body.nodes[nodeIndex];
  const j = load.body.diffs.findIndex((d) => d.b === node.world_id);
  if (j < 0)
    return <p className="agents-muted m-0 px-4 py-2">The root has no parent to diff against.</p>;
  const d = load.body.diffs[j];
  const rows = d.datasets.flatMap((ds, di) =>
    Object.entries(ds.columns ?? {}).map(([col, c]) => ({ ds, di, col, c })),
  );
  return (
    <div data-testid="fork-diff" data-world={node.world_id}>
      <p className="agents-muted m-0 px-4 py-2">
        Child of <Hash h={ref(forkOrigin(load, `/diffs/${j}/a`), d.a)} label="Parent world id" /> ·
        what differs is listed below.
      </p>
      <div
        className="agents-scroll"
        role="region"
        aria-label="Diff against the parent world"
        tabIndex={0}
      >
        <table className="agents-table">
          <thead>
            <tr>
              <th scope="col">Dataset.column</th>
              <th scope="col" className="agents-num">
                Changed rows
              </th>
              <th scope="col" className="agents-num">
                First changed row
              </th>
              <th scope="col" className="agents-num">
                Missing ↔ present
              </th>
              <th scope="col" className="agents-num">
                Max |Δ|
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ ds, di, col, c }) => {
              const p = `/diffs/${j}/datasets/${di}/columns/${col}`;
              return (
                <tr key={`${ds.name}.${col}`}>
                  <td className="agents-mono" data-num-exempt="id">
                    {ds.name}.{col}
                  </td>
                  <td className="agents-num">
                    <Num
                      n={num(forkOrigin(load, `${p}/changed_rows`), c.changed_rows, "int")}
                      label="Changed rows"
                    />
                  </td>
                  <td className="agents-num">
                    <Num
                      n={num(
                        forkOrigin(load, `${p}/first_changed_row`),
                        c.first_changed_row,
                        "int",
                      )}
                      label="First changed visible row"
                    />
                  </td>
                  <td className="agents-num">
                    <Num
                      n={num(forkOrigin(load, `${p}/missing_flips`), c.missing_flips, "int")}
                      label="Rows that went missing or appeared"
                    />
                  </td>
                  <td className="agents-num">
                    <Num
                      n={num(forkOrigin(load, `${p}/max_abs_delta`), c.max_abs_delta, "x")}
                      label="Max absolute change"
                    />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Survival({ load }: { load: Loaded }) {
  const tree = load.body;
  const names = Object.keys(tree.theses);
  return (
    <div className="agents-scroll" role="region" aria-label="Thesis survival" tabIndex={0}>
      <table className="agents-table" data-testid="fork-survival">
        <thead>
          <tr>
            <th scope="col">World</th>
            {names.map((t) => (
              <th scope="col" key={t} data-num-exempt="id">
                {t}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {tree.nodes.map((n, i) => (
            <tr key={n.world_id} data-world={n.world_id}>
              <th scope="row" style={{ paddingLeft: `${0.75 + n.depth * 1.25}rem` }}>
                <WorldName load={load} i={i} />
              </th>
              {names.map((t) => {
                const w = tree.theses[t].worlds[n.world_id];
                const flipped = tree.theses[t].flipped.includes(n.world_id);
                return (
                  <td key={t} data-thesis={t} data-decision={w.decision} data-flipped={flipped}>
                    <StatusMark
                      status={w.decision}
                      label={flipped ? `${w.decision} · flipped` : w.decision}
                    />
                    <div className="agents-muted">
                      {Object.entries(w.metrics).map(([k, v]) => (
                        <span key={k} className="mr-3">
                          <span data-num-exempt="id">{k} </span>
                          <Num
                            n={num(
                              forkOrigin(load, `/theses/${t}/worlds/${n.world_id}/metrics/${k}`),
                              v,
                              "x",
                            )}
                            label={`${t} ${k}`}
                          />
                        </span>
                      ))}
                    </div>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ForkTreePanel() {
  const state = useForkTree();
  const [sel, setSel] = useState(1);
  if (state.status === "loading") return <LoadingState label="fork tree" />;
  if (state.status === "unavailable")
    return <UnavailableState title="Fork tree unavailable" error={new Error(state.reason)} />;
  const load: Loaded = state;
  const tree = load.body;
  const o = (ptr: string) => forkOrigin(load, ptr);
  return (
    <div data-testid="fork-tree" data-label={tree.label}>
      <InstrumentPanel
        title={
          <>
            Fork tree{" "}
            <span className="agents-status" data-status="INFO">
              SYNTHETIC
            </span>
          </>
        }
        code={
          <>
            {"root "}
            <Hash h={ref(o("/root"), tree.root)} label="Root world id" />
          </>
        }
      >
        <p className="agents-muted m-0 px-4 py-2" data-testid="fork-note">
          <Src t={{ ...o("/note"), t: tree.note }} label="What this tree is" />
        </p>
        <div className="agents-scroll" role="region" aria-label="Fork tree worlds" tabIndex={0}>
          <table className="agents-table" data-testid="fork-nodes">
            <thead>
              <tr>
                <th scope="col">World</th>
                <th scope="col">World id</th>
                <th scope="col">Declared shocks (assumptions, not forecasts)</th>
                <th scope="col">Diff</th>
              </tr>
            </thead>
            <tbody>
              {tree.nodes.map((n, i) => (
                <tr key={n.world_id} data-world={n.world_id} data-depth={n.depth}>
                  <th scope="row" style={{ paddingLeft: `${0.75 + n.depth * 1.25}rem` }}>
                    {n.depth > 0 ? "└ " : ""}
                    <WorldName load={load} i={i} />
                  </th>
                  <td>
                    <Hash
                      h={ref(o(`/nodes/${i}/world_id`), n.world_id)}
                      label="World id (content address)"
                    />
                  </td>
                  <td>
                    <Interventions load={load} i={i} />
                  </td>
                  <td>
                    {n.parent_world_id ? (
                      <button
                        type="button"
                        className="agents-link"
                        aria-pressed={sel === i}
                        onClick={() => setSel(i)}
                      >
                        vs parent
                      </button>
                    ) : (
                      <span className="agents-muted">root</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </InstrumentPanel>
      <InstrumentPanel
        title={
          <>
            Diff vs parent · <WorldName load={load} i={sel} />
          </>
        }
      >
        <DiffView load={load} nodeIndex={sel} />
      </InstrumentPanel>
      <InstrumentPanel title="Does the thesis survive the forks?">
        <ul className="agents-muted m-0 list-none px-4 py-2" data-testid="fork-thesis-rules">
          {Object.entries(tree.theses).map(([t, s]) => (
            <li key={t} data-thesis={t} data-survives={String(s.survives)}>
              <span data-num-exempt="id">{t}: </span>
              <Src t={{ ...o(`/theses/${t}/rule`), t: s.rule }} label={`${t} rule`} />{" "}
              <StatusMark
                status="INFO"
                label={
                  s.survives === null
                    ? "root abstains: nothing was decided that could survive"
                    : s.survives
                      ? `${s.root_decision} in every fork: stable under these shocks`
                      : `root ${s.root_decision}: fragile`
                }
              />{" "}
              · flipped in{" "}
              <Num
                n={num(o(`/theses/${t}/n_flipped`), s.n_flipped, "int")}
                label="Forks that flip"
              />{" "}
              of <Num n={num(o("/n_forks"), tree.n_forks, "int")} label="Forks in the tree" /> forks
            </li>
          ))}
        </ul>
        <Survival load={load} />
        <div className="agents-card-foot">
          Synthetic worlds and declared shocks show how forking works. A thesis that flips under a
          declared shock is fragile to that assumption; neither outcome is a market claim.
        </div>
      </InstrumentPanel>
    </div>
  );
}
