import { Fragment } from "react";
import { callParts } from "../lib";
import type { Graveyard, VictimLogView } from "../types";

// Proof (Req 3.15-3.17): the Dead_Log and the Alive_Log side by side from 768 px (`md:`),
// stacked with the Dead_Log first below that. Accents only on the status text: amber for the
// Dead_Log, green for the Alive_Log (Req 3.16, 5.1). Long strings stay inside their own box
// (Req 5.2).
const COLUMNS = ["Open", "High", "Low", "Close", "Volume", "Adj Close"] as const;

type Field = keyof Omit<VictimLogView, "sample">;

// Display label for each shown field, in display order (Req 3.15).
const LABELS: Record<Field, string> = {
  status: "Status",
  call: "Call",
  library: "Library",
  library_unmodified: "Library unmodified",
  rows: "Rows returned",
  error: "Error",
  ran_at_utc: "Ran at (UTC)",
};

const FIELDS = Object.keys(LABELS) as Field[];

function show(value: string | number | boolean | null | undefined): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "boolean") return value ? "yes" : "no";
  return String(value);
}

// The call may break only directly after a comma (Req 3.16): each segment is a nowrap span,
// so it never breaks inside, and a `<wbr />` after each comma is the only break opportunity.
// A segment wider than the box scrolls the box horizontally, not the page (Req 5.2).
function CallText({ call }: { call: string }) {
  const parts = callParts(call);
  return (
    <div className="overflow-x-auto break-normal">
      {parts.map((part, i) => (
        <Fragment key={i}>
          <span className="whitespace-nowrap">{part}</span>
          {i < parts.length - 1 && <wbr />}
        </Fragment>
      ))}
    </div>
  );
}

function Value({ field, log, tone }: { field: Field; log: VictimLogView; tone: string }) {
  const value = log[field];
  if (field === "call" && typeof value === "string") return <CallText call={value} />;
  if (field === "status" && value !== null) {
    return <span className={`font-semibold ${tone}`}>{show(value)}</span>;
  }
  return <span className="break-words whitespace-pre-wrap">{show(value)}</span>;
}

function LogCard({ title, log, tone }: { title: string; log: VictimLogView; tone: string }) {
  return (
    <article className="min-w-0 rounded border border-text/15 p-4">
      <h3 className="text-lg font-semibold">{title}</h3>
      <dl className="mt-3 space-y-3">
        {FIELDS.map((field) => (
          <div key={field} className="min-w-0">
            <dt className="text-sm text-text/70">{LABELS[field]}</dt>
            <dd className="min-w-0 font-mono">
              <Value field={field} log={log} tone={tone} />
            </dd>
          </div>
        ))}
      </dl>
    </article>
  );
}

function SampleTable({ sample }: { sample: Record<string, Record<string, string>> }) {
  const dates = Object.keys(sample);
  return (
    <div className="mt-6 min-w-0">
      <h3 className="text-lg font-semibold">Sample rows from the after run</h3>
      <div className="mt-2 max-w-full overflow-x-auto rounded border border-text/15">
        <table className="w-full font-mono">
          <thead>
            <tr className="border-b border-text/15 text-left text-text/70">
              <th scope="col" className="px-3 py-2 font-normal">
                Date
              </th>
              {COLUMNS.map((col) => (
                <th key={col} scope="col" className="px-3 py-2 text-right font-normal whitespace-nowrap">
                  {col}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {dates.map((date) => (
              <tr key={date} className="border-b border-text/10 last:border-b-0">
                <th scope="row" className="px-3 py-2 text-left font-normal whitespace-nowrap">
                  {date}
                </th>
                {COLUMNS.map((col) => (
                  <td key={col} className="px-3 py-2 text-right whitespace-nowrap">
                    {sample[date][col] ?? "—"}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function Proof({ doc }: { doc: Graveyard }) {
  const { dead, alive } = doc.haunt;
  return (
    <section id="proof">
      <h2 className="text-2xl font-semibold">Proof</h2>
      <p className="mt-2 text-text/75">
        The same unmodified client, before and after the resurrection.
      </p>
      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <LogCard title="Before Revenant" log={dead} tone="text-amber" />
        <LogCard title="After Revenant" log={alive} tone="text-ecg" />
      </div>
      {alive.sample !== null && Object.keys(alive.sample).length > 0 && (
        <SampleTable sample={alive.sample} />
      )}
    </section>
  );
}
