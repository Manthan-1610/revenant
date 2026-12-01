import Badge from "../Badge";
import { ecgPath } from "../lib";
import type { Graveyard } from "../types";

const WIDTH = 1200;
const HEIGHT = 160;

// Heart monitor (Req 3.5, 3.6, 5.1, 5.3, 5.4). One segment per Beat via ecgPath: green for
// 200 spikes and null flats, amber for downward spikes. The trace is revealed left to right
// by a mask stroke animated with stroke-dashoffset (`.ecg-reveal` in index.css); under
// prefers-reduced-motion the animation is off and the trace is drawn complete.
export default function HeartMonitor({ doc }: { doc: Graveyard }) {
  const { beats, properties } = doc.pulse;
  const { green, amber } = ecgPath(beats, WIDTH, HEIGHT);
  const ok = beats.filter((b) => b.status_code === 200).length;
  const label = `Heart monitor: ${beats.length} pulse-check requests, ${ok} answered 200`;

  return (
    <section id="heart-monitor" className="py-8">
      <h2 className="text-xl font-semibold">Pulse check</h2>
      <div className="mt-4 overflow-hidden rounded border border-text/15 bg-black/40 p-2">
        <svg
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          preserveAspectRatio="none"
          className="block h-32 w-full sm:h-40"
          role="img"
          aria-label={label}
        >
          <title>{label}</title>
          <defs>
            <mask id="ecg-reveal-mask" maskUnits="userSpaceOnUse" x="0" y="0" width={WIDTH} height={HEIGHT}>
              <path
                className="ecg-reveal"
                d={`M0 ${HEIGHT / 2}L${WIDTH} ${HEIGHT / 2}`}
                pathLength={1}
                stroke="white"
                strokeWidth={HEIGHT}
                fill="none"
              />
            </mask>
          </defs>
          <g mask="url(#ecg-reveal-mask)" fill="none" strokeWidth={1.5} strokeLinejoin="round">
            <path d={green} className="stroke-ecg" vectorEffect="non-scaling-stroke" />
            <path d={amber} className="stroke-amber" vectorEffect="non-scaling-stroke" />
          </g>
        </svg>
      </div>
      <ul className="mt-4 grid gap-2 sm:grid-cols-2">
        {properties.map((prop) => (
          <li key={prop.id} className="flex min-w-0 items-center gap-3 text-sm">
            <span className="w-10 shrink-0 font-mono">{prop.id}</span>
            <span className="min-w-0 flex-1 break-words">{prop.title}</span>
            <Badge status={prop.status} />
          </li>
        ))}
      </ul>
    </section>
  );
}
