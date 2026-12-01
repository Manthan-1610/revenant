import type { Graveyard } from "../types";

// Placeholder; task 4.1 fills in the tombstone hero (Req 3.3).
export default function Hero({ doc }: { doc: Graveyard }) {
  return (
    <section id="hero" className="py-6">
      <h1 className="text-2xl font-semibold">{doc.tombstone.name}</h1>
    </section>
  );
}
