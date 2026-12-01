import type { Graveyard } from "../types";

// Placeholder; task 4.2 fills in the DEAD and ALIVE victim logs (Req 3.8, 3.9).
export default function Proof({ doc }: { doc: Graveyard }) {
  return (
    <section id="proof" className="py-6">
      <h2 className="text-xl font-semibold">Proof</h2>
      <p>
        {doc.haunt.dead.status ?? "—"} → {doc.haunt.alive.status ?? "—"}
      </p>
    </section>
  );
}
