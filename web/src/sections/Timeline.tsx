import type { Graveyard } from "../types";

// Placeholder; task 4.1 fills in the stage timeline (Req 3.4).
export default function Timeline({ doc }: { doc: Graveyard }) {
  return (
    <section id="timeline" className="py-6">
      <h2 className="text-xl font-semibold">Stages</h2>
      <p>{doc.exhume.captures} captures</p>
    </section>
  );
}
