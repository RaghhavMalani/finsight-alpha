import { useState, type ReactNode } from "react";
import { Num, Src } from "@/visual/Num";
import { num } from "@/visual/origins";
import type { NumFormat } from "@/visual/Num";
import { d05Origin, type D05Load } from "./contracts";

/** A number from the pinned export, with its pointer and the page's own formatting. */
export function V({
  load,
  ptr,
  v,
  label,
  display,
  fmt = "x",
  formula,
  note,
  check,
}: {
  load: D05Load;
  ptr: string;
  v: number | null | undefined;
  label: string;
  display?: string;
  fmt?: NumFormat;
  formula?: string;
  note?: string;
  /** A stable key the independent verifier reads. */
  check?: string;
}) {
  const n = num(d05Origin(load, ptr, { formula, ...(note ? { note } : {}) }), v, fmt);
  return (
    <span data-check={check}>
      <Num n={n} label={label} display={display} className="vx-inherit" />
    </span>
  );
}

/** Text recorded in the export (a label, a date, a rule), with its origin. */
export function T({
  load,
  ptr,
  t,
  label,
  check,
}: {
  load: D05Load;
  ptr: string;
  t: string | null | undefined;
  label: string;
  check?: string;
}) {
  return (
    <span data-check={check}>
      <Src
        t={{
          ...d05Origin(load, ptr),
          t: t ?? null,
          reason: t == null ? "not in the export" : undefined,
        }}
        label={label}
      />
    </span>
  );
}

export function Panel({
  title,
  code,
  children,
  testid,
}: {
  title: string;
  code?: ReactNode;
  children: ReactNode;
  testid?: string;
}) {
  return (
    <section className="d05-panel" id={testid} data-testid={testid}>
      <header className="d05-panel-head">
        <h3>{title}</h3>
        {code && <span className="d05-code">{code}</span>}
      </header>
      <div className="d05-panel-body">{children}</div>
    </section>
  );
}

/** The data-table alternative of a chart: a disclosure, keyboard-operable, rendered when opened. */
export function TableAlt({
  summary,
  children,
  testid,
}: {
  summary: string;
  children: () => ReactNode;
  testid?: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="d05-table-alt"
      data-testid={testid}
      onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}
    >
      <summary>{summary}</summary>
      {open && <div className="d05-table-wrap">{children()}</div>}
    </details>
  );
}

/** Paged rows for long tables; the page position is the reader's own choice. */
export function Pager({
  total,
  page,
  size,
  onPage,
  load,
  countPtr,
  label,
}: {
  total: number;
  page: number;
  size: number;
  onPage: (p: number) => void;
  load: D05Load;
  countPtr: string;
  label: string;
}) {
  const pages = Math.max(1, Math.ceil(total / size));
  const first = page * size + 1;
  const last = Math.min(total, (page + 1) * size);
  return (
    <div className="d05-pager">
      <button type="button" onClick={() => onPage(page - 1)} disabled={page === 0}>
        Previous
      </button>
      <span>
        <span data-num-exempt="input">
          Rows {first}–{last}
        </span>{" "}
        of{" "}
        <V
          load={load}
          ptr={countPtr}
          v={total}
          fmt="int"
          label={label}
          formula={`count of ${countPtr}`}
        />
      </span>
      <button type="button" onClick={() => onPage(page + 1)} disabled={page >= pages - 1}>
        Next
      </button>
    </div>
  );
}

export function ClaimLine({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="d05-kv">
      <span>{label}</span>
      <span>{value}</span>
    </div>
  );
}
