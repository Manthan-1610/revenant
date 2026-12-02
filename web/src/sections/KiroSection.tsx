import type { Graveyard } from "../types";

// Kiro section (Req 3.18): the fixed list of how Kiro built Revenant, with the Reanimate
// Kiro version and build seconds from the Graveyard_Document, and a plain link to the specs
// (no third-party request from the page itself, Req 5.5). Neutral colours only (Req 5.1).
const SPECS_URL = "https://github.com/Manthan-1610/revenant/tree/main/.kiro/specs";

export default function KiroSection({ doc }: { doc: Graveyard }) {
  const { kiro_version, build_seconds } = doc.reanimate;
  return (
    <section id="kiro">
      <h2 className="text-2xl font-semibold">How Kiro built this</h2>
      <ul className="mt-4 list-disc space-y-1 pl-5">
        <li>
          spec-driven stages in <code className="font-mono">.kiro/specs</code> (exhume, autopsy,
          reanimate, haunt, pulse, graveyard)
        </li>
        <li>
          steering docs in <code className="font-mono">.kiro/steering</code>
        </li>
        <li>agent hooks</li>
        <li>
          the Reanimate stage built headless by <span className="font-mono">{kiro_version}</span> in{" "}
          {build_seconds} s
        </li>
      </ul>
      <p className="mt-4 break-all">
        <a className="underline underline-offset-2 hover:text-text/80" href={SPECS_URL}>
          {SPECS_URL}
        </a>
      </p>
    </section>
  );
}
