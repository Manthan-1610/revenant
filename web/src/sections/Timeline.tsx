import type { ReactNode } from "react";
import { pulseSummary } from "../lib";
import type { Graveyard } from "../types";

type Stage = { name: string; body: ReactNode };

// Stage timeline (Req 3.4): Exhume, Autopsy, Reanimate, Pulse, Haunt, in that order, each
// with its figures from the Graveyard_Document.
export default function Timeline({ doc }: { doc: Graveyard }) {
  const { exhume, autopsy, reanimate, pulse, haunt } = doc;
  const passing = pulseSummary(pulse.properties);
  const stages: Stage[] = [
    {
      name: "Exhume",
      body: (
        <p>
          {exhume.captures} captures from {exhume.hosts} hosts
        </p>
      ),
    },
    {
      name: "Autopsy",
      body: (
        <>
          <p>{autopsy.documented_parameters} documented parameters</p>
          <ul className="mt-2 list-disc space-y-0.5 pl-5">
            {autopsy.quirks.map((quirk) => (
              <li key={quirk}>{quirk}</li>
            ))}
          </ul>
        </>
      ),
    },
    {
      name: "Reanimate",
      body: (
        <>
          <p className="font-mono">{reanimate.kiro_version}</p>
          <p>built in {reanimate.build_seconds} s</p>
          <p>
            checks passed: {reanimate.checks_passed} of {reanimate.checks_total}
          </p>
        </>
      ),
    },
    {
      name: "Pulse",
      body: (
        <>
          <p>
            passing: <span className="font-mono">{passing || "none"}</span>
          </p>
          <p>{pulse.replay_text}</p>
        </>
      ),
    },
    {
      name: "Haunt",
      body: (
        <>
          <p className="font-mono">
            {haunt.dead.status ?? "—"} → {haunt.alive.status ?? "—"}
          </p>
          {haunt.alive.library_unmodified === true && <p>library unmodified</p>}
        </>
      ),
    },
  ];

  return (
    <section id="timeline" className="py-8">
      <h2 className="text-xl font-semibold">Five stages</h2>
      <ol className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {stages.map((stage, i) => (
          <li key={stage.name} className="min-w-0 rounded border border-text/15 p-4 text-sm break-words">
            <p className="font-mono text-xs text-text/70">{String(i + 1).padStart(2, "0")}</p>
            <h3 className="mb-2 text-base font-semibold">{stage.name}</h3>
            {stage.body}
          </li>
        ))}
      </ol>
    </section>
  );
}
