import { Fragment } from "react";
import { BEAT_STEP, ECG_HEIGHT, beatReadout, ecgPath, pulseLead, pulseSummary } from "../lib";
import type { BeatView, Graveyard } from "../types";

// Fixed captions for the known gaps (Req 3.14); any other gap id shows its property title.
const GAP_CAPTIONS: Record<string, string> = {
  PL7: "weekly and monthly intervals (g=w, g=m) not resurrected",
  PL8: "lowercase symbols return 404; the dead API accepted them",
};

const GRID_MINOR = 12;
const GRID_MAJOR = 60;

/** Beat counts behind the Req 3.12 readout: the same rules as `beatReadout` in lib.ts. */
function beatCounts(beats: BeatView[]): { ok: number; other: number; codes: string } {
  let ok = 0;
  let other = 0;
  const codes = new Set<number>();
  for (const beat of beats) {
    if (beat.status_code === null) continue;
    if (beat.status_code === 200) {
      ok += 1;
    } else {
      other += 1;
      codes.add(beat.status_code);
    }
  }
  return { ok, other, codes: [...codes].sort((x, y) => x - y).join(", ") };
}

// The readout, one nowrap span per " · "-separated group so lines break only at the separators,
// with the non-200 count and codes in amber (Req 3.12, 5.1). The separators sit outside the
// spans; the text content equals beatReadout(beats, summary).
function Readout({ beats, summary }: { beats: BeatView[]; summary: string }) {
  const { ok, other, codes } = beatCounts(beats);
  const groups: { text: string; amber: boolean }[] = [
    { text: `${beats.length} requests`, amber: false },
    { text: `${ok} × 200`, amber: false },
    ...(other > 0 ? [{ text: `${other} × ${codes}`, amber: true }] : []),
    { text: `${summary} pass`, amber: false },
  ];
  return (
    <span className="min-w-0 text-ecto">
      {groups.map((g, i) => (
        <Fragment key={i}>
          {i > 0 && " · "}
          <span className={`whitespace-nowrap${g.amber ? " text-pumpkin" : ""}`}>{g.text}</span>
        </Fragment>
      ))}
    </span>
  );
}

// The heart monitor trace (Req 3.9-3.11, 5.3, 5.4): ecgPath's continuous green line with a glow,
// the amber downward spikes on top, over a faint green ECG-paper grid. Both paths sit in a
// clipPath whose rect sweeps left to right once (`.sweep` in index.css, off under reduced motion).
function Ecg({ beats, label }: { beats: BeatView[]; label: string }) {
  const { line, amber, width } = ecgPath(beats, BEAT_STEP, ECG_HEIGHT);
  const minor = Array.from({ length: GRID_MAJOR / GRID_MINOR }, (_, i) => {
    const o = i * GRID_MINOR;
    return `M${o} 0V${GRID_MAJOR}M0 ${o}H${GRID_MAJOR}`;
  }).join("");
  return (
    <div
      className="overflow-x-auto"
      tabIndex={0}
      role="region"
      aria-label="Heart monitor trace, scrolls horizontally"
    >
      <svg
        width={width}
        height={ECG_HEIGHT}
        viewBox={`0 0 ${width} ${ECG_HEIGHT}`}
        className="block"
        role="img"
        aria-label={label}
      >
        <title>{label}</title>
        <defs>
          <pattern
            id="pulse-ecg-grid"
            width={GRID_MAJOR}
            height={GRID_MAJOR}
            patternUnits="userSpaceOnUse"
          >
            <path d={minor} fill="none" stroke="rgba(74,222,128,.06)" strokeWidth={1} />
            <path
              d={`M0.5 0V${GRID_MAJOR}M0 0.5H${GRID_MAJOR}`}
              fill="none"
              stroke="rgba(74,222,128,.12)"
              strokeWidth={1}
            />
          </pattern>
          <filter id="pulse-ecg-glow" x="-1%" y="-20%" width="102%" height="140%">
            <feGaussianBlur stdDeviation={2.2} result="b" />
            <feMerge>
              <feMergeNode in="b" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
          <clipPath id="pulse-ecg-clip" clipPathUnits="userSpaceOnUse">
            <rect className="sweep" x={0} y={0} width={width} height={ECG_HEIGHT} />
          </clipPath>
        </defs>
        <rect x={0} y={0} width={width} height={ECG_HEIGHT} fill="url(#pulse-ecg-grid)" />
        <g clipPath="url(#pulse-ecg-clip)" fill="none" strokeLinejoin="round">
          <path d={line} stroke="#4ade80" strokeWidth={1.8} filter="url(#pulse-ecg-glow)" />
          <path d={amber} stroke="#f59e0b" strokeWidth={1.8} />
        </g>
      </svg>
    </div>
  );
}

function Pill({ status }: { status: string }) {
  const tone =
    status === "pass"
      ? "border-ecto/35 bg-ecto/10 text-ecto"
      : status === "gap"
        ? "border-pumpkin/35 bg-pumpkin/10 text-pumpkin"
        : "border-line-2 text-muted";
  return (
    <span
      className={`shrink-0 rounded-md border px-[9px] py-1.5 font-mono text-[11px] leading-none font-bold tracking-[.1em] uppercase ${tone}`}
    >
      {status}
    </span>
  );
}

// The pulse section (Req 3.9-3.14, 3.23): heart monitor with its readout, the property grid and
// the "Honest gaps" callout. Every figure comes from the Graveyard_Document.
export default function Pulse({ doc }: { doc: Graveyard }) {
  const { beats, properties, gaps } = doc.pulse;
  const summary = pulseSummary(properties);
  const readout = beatReadout(beats, summary);
  const caption = (id: string): string =>
    GAP_CAPTIONS[id] ?? properties.find((p) => p.id === id)?.title ?? id;

  return (
    <section id="pulse" className="pt-0 pb-12 md:pb-[72px]">
      <div className="mx-auto max-w-[1120px] px-5">
        <p className="m-0 font-mono text-xs leading-none font-semibold tracking-[.22em] text-ghost uppercase">
          Vital signs
        </p>
        <h2 className="mt-2.5 mb-3 font-display text-[clamp(26px,3.2vw,36px)] leading-[1.15] font-bold tracking-[.04em]">
          The pulse check
        </h2>
        <p className="m-0 max-w-[640px] text-muted">{pulseLead(beats)}</p>

        <div className="mt-8 rounded-[18px] bg-linear-to-b from-[#2a2438] to-[#110e19] p-[3px]">
          <div className="overflow-hidden rounded-[15px] border border-[#0f2a1a] bg-[#050806]">
            <div className="flex items-center gap-2 border-b border-[#0f2a1a] px-4 py-3 font-mono text-xs leading-[1.3] font-semibold tracking-[.06em]">
              <span aria-hidden="true" className="dot h-2 w-2 shrink-0 rounded-full bg-ecto" />
              <Readout beats={beats} summary={summary} />
            </div>
            <Ecg beats={beats} label={`Heart monitor: ${readout}`} />
          </div>
        </div>

        <ul className="m-0 mt-[22px] grid list-none grid-cols-1 gap-x-7 gap-y-2.5 p-0 md:grid-cols-2">
          {properties.map((prop) => (
            <li
              key={prop.id}
              className="flex min-w-0 items-center gap-3 border-b border-dashed border-line py-2.5"
            >
              <span className="w-[34px] shrink-0 font-mono text-xs leading-none font-semibold text-faint">
                {prop.id}
              </span>
              <span className="min-w-0 flex-1 break-words">{prop.title}</span>
              <Pill status={prop.status} />
            </li>
          ))}
        </ul>

        {gaps.length > 0 && (
          <div className="mt-[22px] rounded-xl border border-pumpkin/25 bg-pumpkin/5 px-[18px] py-4">
            <h3 className="m-0 mb-2 font-mono text-[13px] leading-none font-bold tracking-[.12em] text-pumpkin uppercase">
              Honest gaps
            </h3>
            {gaps.map((id) => (
              <p key={id} className="my-1.5 text-sm break-words text-[#e8dcc4]">
                <code className="font-mono text-pumpkin">{id}</code> {caption(id)}
              </p>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
