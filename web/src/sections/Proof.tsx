import { Fragment } from "react";
import { Bolt } from "../icons";
import { callParts } from "../lib";
import type { Graveyard, VictimLogView } from "../types";

// Proof (Req 3.15-3.17, 3.23): the Design_Reference's DEAD card, bolt connector and ALIVE card,
// in three columns from 768 px, stacked with the Dead_Log first below that (only the bolt svg
// rotates). Amber for the DEAD tag and Dead_Log status, green for the ALIVE tag, dot and
// Alive_Log status (Req 3.16, 5.1). Long values scroll inside their own dd (Req 5.2).
const COLUMNS = ["Open", "High", "Low", "Close", "Volume", "Adj Close"] as const;

type Field = keyof Omit<VictimLogView, "sample">;
type Tone = "dead" | "alive";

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

const TONE_TEXT: Record<Tone, string> = { dead: "text-pumpkin", alive: "text-ecto" };

const CARD: Record<Tone, string> = {
  dead: "border-pumpkin/25 bg-linear-to-b from-pumpkin/5 to-transparent saturate-[.8]",
  alive:
    "border-ecto/35 bg-linear-to-b from-ecto/[0.07] to-transparent shadow-[0_0_40px_-12px_var(--color-ecto-glow)]",
};

function show(value: string | number | boolean | null | undefined): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "boolean") return value ? "yes" : "no";
  return String(value);
}

// The call may break only directly after a comma or a "." before the first "(" (Req 3.16):
// each segment is a nowrap span, so it never breaks inside, and a `<wbr />` between segments
// is the only break opportunity.
// A segment wider than the dd scrolls the dd horizontally, not the page (Req 5.2).
function CallText({ call }: { call: string }) {
  const parts = callParts(call);
  return (
    <>
      {parts.map((part, i) => (
        <Fragment key={i}>
          <span className="whitespace-nowrap">{part}</span>
          {i < parts.length - 1 && <wbr />}
        </Fragment>
      ))}
    </>
  );
}

function Value({ field, log, tone }: { field: Field; log: VictimLogView; tone: Tone }) {
  const value = log[field];
  if (field === "call" && typeof value === "string") return <CallText call={value} />;
  if (field === "status" && value !== null) {
    return <span className={`font-semibold ${TONE_TEXT[tone]}`}>{show(value)}</span>;
  }
  // The timestamp never breaks at its hyphens (Req 3.15); the dd scrolls if ever too narrow.
  if (field === "ran_at_utc") return <span className="whitespace-nowrap">{show(value)}</span>;
  return <span className="break-words whitespace-pre-wrap">{show(value)}</span>;
}

function LogCard({ title, log, tone }: { title: string; log: VictimLogView; tone: Tone }) {
  return (
    <article className={`min-w-0 rounded-[14px] border p-5 ${CARD[tone]}`}>
      <p
        className={`m-0 inline-flex items-center gap-2 font-mono text-[13px] leading-none font-bold tracking-[.16em] ${TONE_TEXT[tone]}`}
      >
        {tone === "dead" ? (
          <span aria-hidden="true">✝</span>
        ) : (
          <span
            aria-hidden="true"
            className="dot h-[9px] w-[9px] shrink-0 rounded-full bg-ecto shadow-[0_0_12px_var(--color-ecto)]"
          />
        )}
        {show(log.status)}
      </p>
      <h3 className="mt-3 mb-3.5 font-display text-lg leading-[1.2] font-bold tracking-[.04em]">{title}</h3>
      {/* Below 768 px each label sits above its value (one column); from 768 px, two columns. */}
      <dl className="m-0 grid grid-cols-1 gap-y-0.5 text-sm md:grid-cols-[auto_minmax(0,1fr)] md:gap-x-4 md:gap-y-2">
        {FIELDS.map((field) => (
          <Fragment key={field}>
            <dt className="text-[13px] text-faint max-md:not-first:mt-2">{LABELS[field]}</dt>
            <dd className="m-0 min-w-0 overflow-x-auto font-mono text-[13px]">
              <Value field={field} log={log} tone={tone} />
            </dd>
          </Fragment>
        ))}
      </dl>
    </article>
  );
}

function SampleTable({ sample, library }: { sample: Record<string, Record<string, string>>; library: string }) {
  const dates = Object.keys(sample);
  const cell = "border-b border-line px-3 py-2.5 whitespace-nowrap";
  return (
    <div tabIndex={0} className="mt-[22px] min-w-0 overflow-x-auto rounded-xl border border-line">
      <table className="w-full border-collapse font-mono text-[13px] leading-none">
        <caption className="sr-only">Rows returned to {library} after Revenant</caption>
        <thead>
          <tr>
            <th scope="col" className={`${cell} text-left font-semibold text-faint`}>
              Date
            </th>
            {COLUMNS.map((col) => (
              <th key={col} scope="col" className={`${cell} text-right font-semibold text-faint`}>
                {col}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {dates.map((date) => (
            <tr key={date} className="[&:last-child>*]:border-b-0">
              <th scope="row" className={`${cell} text-left font-normal`}>
                {date}
              </th>
              {COLUMNS.map((col) => (
                <td key={col} className={`${cell} text-right`}>
                  {sample[date][col] ?? "—"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Proof({ doc }: { doc: Graveyard }) {
  const { dead, alive } = doc.haunt;
  const library = alive.library ?? "—";
  const unmodified = alive.library_unmodified === true ? ", byte-for-byte unmodified" : "";
  return (
    <section id="proof" className="pt-0 pb-12 md:pb-[72px]">
      <div className="mx-auto max-w-[1120px] px-5">
        <p className="m-0 font-mono text-xs leading-none font-semibold tracking-[.22em] text-ghost uppercase">
          Proof of life
        </p>
        <h2 className="mt-2.5 mb-3 font-display text-[clamp(26px,3.2vw,36px)] leading-[1.15] font-bold tracking-[.04em]">
          Same client. Before and after.
        </h2>
        <p className="m-0 max-w-[640px] text-muted">
          {library} from 2013{unmodified}, run once against the dead hostname and once through Revenant.
        </p>

        <div className="mt-8 grid grid-cols-1 items-stretch gap-[18px] md:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
          <LogCard title="Before Revenant" log={dead} tone="dead" />
          <div className="self-center text-center font-mono text-xs leading-[1.3] font-semibold tracking-[.1em] text-muted">
            <Bolt strokeWidth={1.6} className="mx-auto mb-1.5 block h-[46px] w-[46px] text-ghost max-md:rotate-90" />
            REVENANT
          </div>
          <LogCard title="After Revenant" log={alive} tone="alive" />
        </div>

        {alive.sample !== null && Object.keys(alive.sample).length > 0 && (
          <SampleTable sample={alive.sample} library={library} />
        )}
      </div>
    </section>
  );
}
