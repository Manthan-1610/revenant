import type { Graveyard } from "../types";

// Placeholder; task 4.1 fills in the gaps with their captions (Req 3.7).
export default function Gaps({ doc }: { doc: Graveyard }) {
  return (
    <section id="gaps" className="py-6">
      <h2 className="text-xl font-semibold">Gaps</h2>
      <p>{doc.pulse.gaps.join(", ")}</p>
    </section>
  );
}
