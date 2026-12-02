import type { ReactNode } from "react";
import { Clock, Doc, Loop, Prompt } from "../icons";
import type { Graveyard } from "../types";

// Kiro section (Req 3.18, 3.23): four text-only cards (no Kiro logo or other trademarked artwork)
// with the Reanimate Kiro version and build seconds from the Graveyard_Document, and a plain link
// to the specs (no third-party request from the page itself, Req 5.5). 4 / 2 / 1 columns at
// >= 1024 / 600-1023 / < 600 px.
const SPECS_URL = "https://github.com/Manthan-1610/revenant/tree/main/.kiro/specs";
const ICON = "h-5 w-5";
const CODE = "font-mono text-[12.5px] text-text";

const CARD_BG =
  "bg-[radial-gradient(120%_80%_at_0%_0%,rgba(124,58,237,.14),transparent_60%),var(--color-night-2)]";

export default function KiroSection({ doc }: { doc: Graveyard }) {
  const { kiro_version, build_seconds } = doc.reanimate;
  const cards: Array<{ title: string; icon: ReactNode; body: ReactNode }> = [
    {
      title: "Spec-driven stages",
      icon: <Doc className={ICON} />,
      body: (
        <>
          Stages specified in <code className={CODE}>.kiro/specs</code>: exhume, autopsy, reanimate, haunt,
          pulse, graveyard.
        </>
      ),
    },
    {
      title: "Steering",
      icon: <Clock className={ICON} />,
      body: (
        <>
          Steering docs in <code className={CODE}>.kiro/steering</code>.
        </>
      ),
    },
    {
      title: "Agent hooks",
      icon: <Loop className={ICON} />,
      body: (
        <>
          Hooks in <code className={CODE}>.kiro/hooks</code> re-run a stage's tests when its code is saved
          and re-hash the evidence when it changes.
        </>
      ),
    },
    {
      title: "Headless rebuild",
      icon: <Prompt className={ICON} />,
      body: (
        <>
          The Reanimate stage built headless by <code className={CODE}>{kiro_version}</code> in{" "}
          {build_seconds} s.
        </>
      ),
    },
  ];

  return (
    <section id="kiro" className="pt-0 pb-12 md:pb-[72px]">
      <div className="mx-auto max-w-[1120px] px-5">
        <p className="m-0 font-mono text-xs leading-none font-semibold tracking-[.22em] text-ghost uppercase">
          Built with Kiro
        </p>
        <h2 className="mt-2.5 mb-3 font-display text-[clamp(26px,3.2vw,36px)] leading-[1.15] font-bold tracking-[.04em]">
          How Kiro raised the dead
        </h2>
        <ul className="m-0 mt-8 grid list-none grid-cols-1 gap-3.5 p-0 min-[600px]:grid-cols-2 lg:grid-cols-4">
          {cards.map((card) => (
            <li key={card.title} className={`min-w-0 rounded-[14px] border border-line p-5 break-words ${CARD_BG}`}>
              <div className="grid h-10 w-10 place-items-center rounded-[10px] border border-line-2 bg-ghost/10 text-ghost">
                {card.icon}
              </div>
              <h3 className="mt-3.5 mb-1.5 font-sans text-base leading-[1.2] font-bold">{card.title}</h3>
              <p className="m-0 text-sm text-muted">{card.body}</p>
            </li>
          ))}
        </ul>
        <p className="mt-6 mb-0 text-sm">
          <a href={SPECS_URL} className="text-ghost underline-offset-2 hover:underline">
            Read the Kiro specs on GitHub ↗
          </a>
        </p>
      </div>
    </section>
  );
}
