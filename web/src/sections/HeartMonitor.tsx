import type { Graveyard } from "../types";

// Placeholder; task 4.1 fills in the heart monitor (Req 3.5, 3.6).
export default function HeartMonitor({ doc }: { doc: Graveyard }) {
  return (
    <section id="heart-monitor" className="py-6">
      <h2 className="text-xl font-semibold">Pulse check</h2>
      <p>{doc.pulse.beats.length} beats</p>
    </section>
  );
}
