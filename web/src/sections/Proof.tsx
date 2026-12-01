import type { Graveyard, VictimLogView } from "../types";

// Proof (Req 3.8, 3.9): the Dead_Log and the Alive_Log side by side from 768 px (`md:`),
// stacked with the Dead_Log first below that. Neutral colours only: neither accent has a
// role here (Req 5.1). Long strings wrap inside their own box (Req 5.2).
const COLUMNS = ["Open", "High", "Low", "Close", "Volume", "Adj Close"] as const;

const FIELDS: (keyof Omit<VictimLogView, "sample">)[] = [
  "status",
  "call",
  "library",
  "library_unmodified",
  "rows",
  "error",
  "ran_at_utc",
];

function show(value: string | number | boolean | null): string {
  return value === null || value === undefined ? "—" : String(value);
}

function LogCard({ title, log }: { title: string; log: VictimLogView }) {
  return (
    <article className="min-w-0 rounded border border-text/15 p-4">
      <h3 className="text-base font-semibold">{title}</h3>
      <dl className="mt-3 space-y-2 text-sm">
        {FIELDS.map((field) => (
          <div key={field} className="min-w-0">
            <dt className="font-mono text-xs text-text/70">{field}</dt>
            <dd className="font-mono break-all whitespace-pre-wrap">{show(log[field])}</dd>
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
      <h3 className="text-base font-semibold">Sample rows from the after run</h3>
      <div className="mt-2 max-w-full overflow-x-auto rounded border border-text/15">
        <table className="w-full font-mono text-xs sm:text-sm">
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
    <section id="proof" className="py-8">
      <h2 className="text-xl font-semibold">Proof</h2>
      <p className="mt-2 text-sm text-text/75">
        The same unmodified client, before and after the resurrection.
      </p>
      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <LogCard title="Before Revenant" log={dead} />
        <LogCard title="After Revenant" log={alive} />
      </div>
      {alive.sample !== null && Object.keys(alive.sample).length > 0 && (
        <SampleTable sample={alive.sample} />
      )}
    </section>
  );
}
