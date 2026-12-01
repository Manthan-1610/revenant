import type { Graveyard } from "../types";

// Placeholder; task 5.1 fills in the Try it section (Req 4).
export default function TryIt({ doc }: { doc: Graveyard }) {
  return (
    <section id="try-it" className="py-6">
      <h2 className="text-xl font-semibold">Try it</h2>
      <p>{doc.tombstone.donor_symbols.join(", ")}</p>
    </section>
  );
}
