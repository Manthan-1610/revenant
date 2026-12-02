import type { Graveyard } from "../types";

// Status banner (Req 3.5, 3.6). Alive only when the Haunt status is `alive` and the Alive_Log
// status is `ALIVE`: a green dot that pulses unless the visitor prefers reduced motion
// (`motion-safe:`, Req 5.3, 5.4), "ALIVE again" in green, and the sentence built from the
// Alive_Log. Otherwise only the Haunt status text, in amber, with no dot (Req 5.1).
export default function StatusBanner({ doc }: { doc: Graveyard }) {
  const { haunt, tombstone } = doc;
  const { alive } = haunt;
  const isAlive = haunt.status === "alive" && alive.status === "ALIVE";

  if (!isAlive) {
    return (
      <section id="status" aria-live="polite" className="rounded border border-text/15 px-4 py-3">
        <p className="font-mono text-lg font-semibold text-amber">{haunt.status}</p>
      </section>
    );
  }

  const unmodified = alive.library_unmodified === true ? "unmodified " : "";
  return (
    <section
      id="status"
      aria-live="polite"
      className="flex flex-col gap-3 rounded border border-text/15 px-4 py-3 sm:flex-row sm:items-center"
    >
      <p className="flex shrink-0 items-center gap-3">
        <span aria-hidden="true" className="inline-block h-3 w-3 rounded-full bg-ecg motion-safe:animate-pulse" />
        <span className="font-mono text-lg font-semibold text-ecg">ALIVE again</span>
      </p>
      <p className="min-w-0 flex-1 break-words">
        The {unmodified}
        <span className="font-mono">{alive.library ?? "—"}</span> client got{" "}
        <span className="font-mono">{alive.rows ?? "—"}</span> rows back from{" "}
        <span className="font-mono break-all">{tombstone.hosts[0]}</span>.
      </p>
      <a href="#try-it" className="shrink-0 underline underline-offset-2 hover:text-text/80">
        Try it ↓
      </a>
    </section>
  );
}
