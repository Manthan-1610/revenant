import type { ReactNode } from "react";
import { parseReplay } from "../lib";
import type { Graveyard } from "../types";

// Border layout per cell: 4 columns from 768 px (right border except the last), 2×2 below
// (right border on the left column, bottom border on the top row).
const CELL = [
  "border-r border-b md:border-b-0",
  "border-b md:border-b-0 md:border-r",
  "border-r",
  "",
];

const SMALL = "text-[18px] font-semibold text-muted";

// Stats strip (Req 3.21, 3.22): four figures, every number from the Graveyard_Document.
export function StatsStrip({ doc }: { doc: Graveyard }) {
  const { exhume, autopsy, reanimate, pulse } = doc;
  const replay = parseReplay(pulse.replay_text);

  const stats: Array<[figure: ReactNode, label: string]> = [
    [exhume.captures, `archived responses exhumed from ${exhume.hosts} hosts`],
    [
      <>
        {autopsy.documented_parameters} <small className={SMALL}>+ {autopsy.quirks.length} quirks</small>
      </>,
      "parameters recovered by autopsy",
    ],
    [
      <>
        {reanimate.build_seconds}
        <small className={SMALL}> s</small>
      </>,
      `headless rebuild by ${reanimate.kiro_version}`,
    ],
    [
      replay ? (
        <>
          {replay.n}
          <small className={SMALL}> / {replay.t}</small>
        </>
      ) : (
        <span className="text-[18px] break-words">{pulse.replay_text}</span>
      ),
      "archived responses replayed exactly",
    ],
  ];

  return (
    <section aria-label="Key figures" className="py-12 md:py-[72px]">
      <div className="mx-auto max-w-[1120px] px-5">
        <div className="grid grid-cols-2 overflow-hidden rounded-2xl border border-line bg-night-2 md:grid-cols-4">
          {stats.map(([figure, label], i) => (
            <div key={label} className={`min-w-0 border-line p-[22px] ${CELL[i]}`}>
              <div className="text-[28px] leading-none font-bold tracking-[-0.02em] tabular-nums md:text-[36px]">
                {figure}
              </div>
              <div className="mt-2 text-sm text-muted">{label}</div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

export default StatsStrip;
