import type { ReactNode } from "react";
import { pulseSummary } from "../lib";
import type { Graveyard } from "../types";

type StageName = "Exhume" | "Autopsy" | "Reanimate" | "Pulse" | "Haunt";
type Stage = { name: StageName; body: ReactNode };

// The fixed verb phrase each stage card shows above its figures (Req 3.7).
const STAGE_VERBS: Record<StageName, string> = {
  Exhume: "dug up archived responses from the Wayback Machine",
  Autopsy: "inferred the contract and its quirks",
  Reanimate: "Kiro CLI rebuilt the server, headless",
  Pulse: "property-based tests against an independent oracle",
  Haunt: "the old client, pointed back at the dead hostname",
};

// Thin neutral-grey arrow in the gap after a card, shown only from 1024 px (`lg:`) where the
// cards sit in one row (Req 3.8). Neither accent colour: those have fixed roles (Req 5.1).
function Connector() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 12"
      className="absolute top-1/2 -right-6 hidden h-3 w-6 -translate-y-1/2 text-text/35 lg:block"
    >
      <path d="M2 6H21M17 2.5L21 6L17 9.5" fill="none" stroke="currentColor" strokeWidth="1.25" />
    </svg>
  );
}

// Stage timeline (Req 3.7): Exhume, Autopsy, Reanimate, Pulse, Haunt, in that order, each
// with its verb phrase and its figures from the Graveyard_Document. Cards stack below 1024 px.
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
    <section id="timeline">
      <h2 className="text-2xl font-semibold">Five stages</h2>
      <ol className="mt-4 grid gap-4 lg:grid-cols-5 lg:gap-6">
        {stages.map((stage, i) => (
          <li
            key={stage.name}
            className="relative min-w-0 rounded border border-text/15 p-4 break-words lg:p-3"
          >
            <p className="font-mono text-sm text-text/70">{String(i + 1).padStart(2, "0")}</p>
            <h3 className="text-lg font-semibold">{stage.name}</h3>
            <p className="mt-1 mb-3 border-b border-text/10 pb-3 text-text/75 italic">
              {STAGE_VERBS[stage.name]}
            </p>
            {stage.body}
            {i < stages.length - 1 && <Connector />}
          </li>
        ))}
      </ol>
    </section>
  );
}
