import Badge from "../Badge";
import type { Graveyard } from "../types";

// Fixed captions for the known gaps (Req 3.7); any other gap id shows its property title.
const CAPTIONS: Record<string, string> = {
  PL7: "weekly and monthly intervals (g=w, g=m) not resurrected",
  PL8: "lowercase symbols return 404; the dead API accepted them",
};

export default function Gaps({ doc }: { doc: Graveyard }) {
  const { gaps, properties } = doc.pulse;
  const caption = (id: string): string =>
    CAPTIONS[id] ?? properties.find((p) => p.id === id)?.title ?? id;

  return (
    <section id="gaps" className="py-8">
      <h2 className="text-xl font-semibold">Gaps</h2>
      {gaps.length === 0 ? (
        <p className="mt-4 text-sm">No gaps.</p>
      ) : (
        <ul className="mt-4 space-y-2">
          {gaps.map((id) => (
            <li key={id} className="flex min-w-0 items-start gap-3 text-sm">
              <Badge status="gap" />
              <span className="w-10 shrink-0 font-mono">{id}</span>
              <span className="min-w-0 flex-1 break-words">{caption(id)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
