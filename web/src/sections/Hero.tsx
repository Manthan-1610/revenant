import type { Graveyard } from "../types";

// Tombstone hero (Req 3.3): name, "died <died>", every host in tombstone order, and the
// oldest and newest capture dates (already YYYY-MM-DD in the document).
export default function Hero({ doc }: { doc: Graveyard }) {
  const { tombstone, exhume } = doc;
  return (
    <section id="hero" className="py-8">
      <div className="mx-auto max-w-xl rounded-t-[10rem] border border-text/20 bg-text/[0.03] px-6 pb-8 pt-14 text-center">
        <p className="font-mono text-xs uppercase tracking-[0.3em] text-text/70">Here lies</p>
        <h1 className="mt-3 text-3xl font-semibold break-words sm:text-4xl">{tombstone.name}</h1>
        <p className="mt-2 font-mono text-lg">died {tombstone.died}</p>
        <ul className="mt-6 space-y-1 font-mono text-sm break-all">
          {tombstone.hosts.map((host) => (
            <li key={host}>{host}</li>
          ))}
        </ul>
        <p className="mt-6 text-sm text-text/75">
          Archived captures from <span className="font-mono">{exhume.oldest}</span> to{" "}
          <span className="font-mono">{exhume.newest}</span>
        </p>
      </div>
    </section>
  );
}
