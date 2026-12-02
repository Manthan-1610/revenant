import type { ReactNode } from "react";
import { Bolt, Ghost, Heartbeat, Scalpel, Shovel } from "../icons";
import { pulseSummary } from "../lib";
import type { Graveyard } from "../types";

type StageName = "Exhume" | "Autopsy" | "Reanimate" | "Pulse" | "Haunt";
type Stage = { name: StageName; icon: ReactNode; body: ReactNode };

// The fixed verb phrase each stage card shows above its figures (Req 3.7).
const STAGE_VERBS: Record<StageName, string> = {
  Exhume: "dug up archived responses from the Wayback Machine",
  Autopsy: "inferred the contract and its quirks",
  Reanimate: "Kiro CLI rebuilt the server, headless",
  Pulse: "property-based tests against an independent oracle",
  Haunt: "the old client, pointed back at the dead hostname",
};

const ICON = "h-5 w-5";

function Big({ children }: { children: ReactNode }) {
  return <span className="mb-1 block text-[22px] leading-[1.1] font-bold">{children}</span>;
}

// The ritual (Req 3.7, 3.8, 3.23): five stage cards, Exhume to Haunt, each with its icon, number,
// fixed verb phrase and figures from the Graveyard_Document. 5 columns with the gradient
// connector from 1024 px, 2 columns from 600 px, 1 below. Icons stay purple (Req 5.1).
export default function Ritual({ doc }: { doc: Graveyard }) {
  const { exhume, autopsy, reanimate, pulse, haunt } = doc;
  const passing = pulseSummary(pulse.properties);
  const stages: Stage[] = [
    {
      name: "Exhume",
      icon: <Shovel className={ICON} />,
      body: (
        <>
          <Big>{exhume.captures}</Big>
          captures from {exhume.hosts} hosts
        </>
      ),
    },
    {
      name: "Autopsy",
      icon: <Scalpel className={ICON} />,
      body: (
        <>
          <Big>{autopsy.documented_parameters}</Big>
          documented parameters
          <ul className="mt-1.5 list-disc pl-4 text-[13px] text-muted">
            {autopsy.quirks.map((quirk) => (
              <li key={quirk}>{quirk}</li>
            ))}
          </ul>
        </>
      ),
    },
    {
      name: "Reanimate",
      icon: <Bolt className={ICON} />,
      body: (
        <>
          <Big>{reanimate.build_seconds} s</Big>
          <span className="font-mono">{reanimate.kiro_version}</span>
          <br />
          checks passed: {reanimate.checks_passed} of {reanimate.checks_total}
        </>
      ),
    },
    {
      name: "Pulse",
      icon: <Heartbeat className={ICON} />,
      body: (
        <>
          <Big>{passing || "none"}</Big>
          pass · {pulse.replay_text}
        </>
      ),
    },
    {
      name: "Haunt",
      icon: <Ghost className={ICON} />,
      body: (
        <>
          <Big>
            {haunt.dead.status ?? "—"} → {haunt.alive.status ?? "—"}
          </Big>
          {haunt.alive.library_unmodified === true && "library unmodified"}
        </>
      ),
    },
  ];

  return (
    <section id="ritual" className="pt-0 pb-12 md:pb-[72px]">
      <div className="mx-auto max-w-[1120px] px-5">
        <p className="m-0 font-mono text-xs leading-none font-semibold tracking-[.22em] text-ghost uppercase">
          The ritual
        </p>
        <h2 className="mt-2.5 mb-3 font-display text-[clamp(26px,3.2vw,36px)] leading-[1.15] font-bold tracking-[.04em]">
          Five stages, from grave to pulse
        </h2>
        <p className="m-0 max-w-[640px] text-muted">
          Every number below comes from a file committed in the repository.
        </p>
        <div className="relative mt-9">
          {/* Gradient connector behind the icon tiles, one row only (Req 3.8). */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute top-[35px] right-[4%] left-[4%] hidden h-px opacity-50 lg:block"
            style={{
              backgroundImage:
                "linear-gradient(90deg, transparent, var(--color-ghost), var(--color-ecto), transparent)",
            }}
          />
          <ol className="m-0 grid list-none grid-cols-1 gap-3.5 p-0 min-[600px]:grid-cols-2 lg:grid-cols-5">
          {stages.map((stage, i) => (
            <li
              key={stage.name}
              className="lift relative min-w-0 rounded-[14px] border border-line bg-linear-to-b from-surface to-night-2 p-[18px] break-words hover:border-line-2"
            >
              <div className="relative z-[1] grid h-10 w-10 place-items-center rounded-[10px] border border-line-2 bg-ghost/10 text-ghost">
                {stage.icon}
              </div>
              <p className="m-0 mt-4 font-mono text-[11px] leading-none font-semibold tracking-[.14em] text-faint">
                {String(i + 1).padStart(2, "0")}
              </p>
              <h3 className="my-1.5 font-display text-lg leading-[1.2] font-bold tracking-[.05em]">
                {stage.name}
              </h3>
              <p className="m-0 mb-3 text-[13.5px] text-muted lg:min-h-[42px]">
                {STAGE_VERBS[stage.name]}
              </p>
              <div className="border-t border-line pt-3 text-sm">{stage.body}</div>
            </li>
          ))}
          </ol>
        </div>
      </div>
    </section>
  );
}
