import Badge from "../Badge";
import { BEAT_STEP, ECG_HEIGHT, beatReadout, ecgPath, pulseSummary } from "../lib";
import type { Graveyard } from "../types";

const HEIGHT = ECG_HEIGHT;
const GRID_MINOR = BEAT_STEP;
const GRID_MAJOR = BEAT_STEP * 5;

// Heart monitor (Req 3.9-3.13, 5.1-5.4). One continuous green trace from ecgPath with a spike
// per Beat, BEAT_STEP px apart, so the SVG is `beats.length * BEAT_STEP` px wide and scrolls
// inside its own box. The amber path repeats the downward spikes on top of the trace. A faint
// grey grid sits behind; the glow is a blurred copy of the green trace only, masked away around
// the amber spikes so no green halo touches them. Trace and glow sit in one clipPath whose rect
// sweeps left to right once (`.ecg-sweep` in index.css); under prefers-reduced-motion the rect
// has no animation and no transform, so the trace is drawn complete and static.
export default function HeartMonitor({ doc }: { doc: Graveyard }) {
  const { beats, properties } = doc.pulse;
  const { line, amber, width } = ecgPath(beats, BEAT_STEP, HEIGHT);
  const readout = beatReadout(beats, pulseSummary(properties));

  return (
    <section id="heart-monitor">
      <h2 className="text-2xl font-semibold">Pulse check</h2>
      <p className="mt-4 font-mono text-sm break-words">{readout}</p>
      <div
        className="mt-2 overflow-x-auto rounded border border-text/15 bg-black/40 focus-visible:outline focus-visible:outline-text/60"
        tabIndex={0}
        aria-label="Heart monitor trace, scrolls horizontally"
      >
        <svg
          width={width}
          height={HEIGHT}
          viewBox={`0 0 ${width} ${HEIGHT}`}
          className="block"
          role="img"
          aria-label={`Heart monitor: ${readout}`}
        >
          <title>{`Heart monitor: ${readout}`}</title>
          <defs>
            <pattern
              id="ecg-grid"
              width={GRID_MAJOR}
              height={GRID_MAJOR}
              patternUnits="userSpaceOnUse"
            >
              <path
                d={Array.from({ length: GRID_MAJOR / GRID_MINOR }, (_, i) => {
                  const o = i * GRID_MINOR;
                  return `M${o} 0V${GRID_MAJOR}M0 ${o}H${GRID_MAJOR}`;
                }).join("")}
                fill="none"
                stroke="#9aa39e"
                strokeOpacity={0.08}
                strokeWidth={1}
              />
              <path
                d={`M0 0V${GRID_MAJOR}M0 0H${GRID_MAJOR}`}
                fill="none"
                stroke="#9aa39e"
                strokeOpacity={0.18}
                strokeWidth={1}
              />
            </pattern>
            <filter id="ecg-glow" x="-1%" y="-20%" width="102%" height="140%">
              <feGaussianBlur stdDeviation={2.5} />
            </filter>
            <mask id="ecg-no-amber" maskUnits="userSpaceOnUse" x={0} y={0} width={width} height={HEIGHT}>
              <rect x={0} y={0} width={width} height={HEIGHT} fill="white" />
              <path d={amber} fill="none" stroke="black" strokeWidth={8} strokeLinejoin="round" />
            </mask>
            <clipPath id="ecg-sweep-clip" clipPathUnits="userSpaceOnUse">
              <rect className="ecg-sweep" x={0} y={0} width={width} height={HEIGHT} />
            </clipPath>
          </defs>
          <rect x={0} y={0} width={width} height={HEIGHT} fill="url(#ecg-grid)" />
          <g clipPath="url(#ecg-sweep-clip)" fill="none" strokeLinejoin="round" strokeLinecap="round">
            <path
              d={line}
              className="stroke-ecg"
              strokeWidth={3}
              strokeOpacity={0.7}
              filter="url(#ecg-glow)"
              mask="url(#ecg-no-amber)"
            />
            <path d={line} className="stroke-ecg" strokeWidth={1.5} />
            <path d={amber} className="stroke-amber" strokeWidth={2} />
          </g>
        </svg>
      </div>
      <ul className="mt-4 grid gap-2 sm:grid-cols-2">
        {properties.map((prop) => (
          <li key={prop.id} className="flex min-w-0 items-center gap-3">
            <span className="w-10 shrink-0 font-mono">{prop.id}</span>
            <span className="min-w-0 flex-1 break-words">{prop.title}</span>
            <Badge status={prop.status} />
          </li>
        ))}
      </ul>
    </section>
  );
}
