import { useRef, useState } from "react";
import { buildQuery, clampDate } from "../lib";
import type { DonorRange, Graveyard } from "../types";

// Try it (Req 4): build the old Yahoo query from a symbol and two dates, show the Dead_URL
// and the Live_URL together, and call the Live_URL on this page's own origin (Req 5.5).
// Every response body is rendered as React text inside <pre>, never as HTML (Req 4.5).
// Green is used only for the primary Send button (Req 5.1); long strings wrap or scroll
// inside their own boxes (Req 5.2).
const DEAD_BASE = "http://ichart.yahoo.com/table.csv?";
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

type Result =
  | { kind: "none" }
  | { kind: "pending" }
  | { kind: "response"; status: number; text: string }
  | { kind: "error"; message: string };

function clampInto(date: string, range: DonorRange | undefined): string {
  return range ? clampDate(date, range.first_date, range.last_date) : date;
}

function UrlLine({ label, url }: { label: string; url: string }) {
  return (
    <div className="min-w-0">
      <dt className="font-mono text-xs text-text/70">{label}</dt>
      <dd className="mt-1 rounded border border-text/15 px-3 py-2 font-mono text-sm break-all">
        {url}
      </dd>
    </div>
  );
}

export default function TryIt({ doc }: { doc: Graveyard }) {
  const symbols = doc.tombstone.donor_symbols;
  const [coverStart, coverEnd] = doc.tombstone.donor_cover;
  const firstRange = doc.donors[symbols[0]];

  const [symbol, setSymbol] = useState(symbols[0]);
  const [start, setStart] = useState(() => clampInto(coverStart, firstRange));
  const [end, setEnd] = useState(() => clampInto(coverEnd, firstRange));
  const [result, setResult] = useState<Result>({ kind: "none" });
  const [copied, setCopied] = useState<"idle" | "copied" | "failed">("idle");
  const sendId = useRef(0);

  const range = doc.donors[symbol];
  const query = buildQuery(symbol, start, end);
  const deadUrl = DEAD_BASE + query;
  const liveUrl = `${window.location.origin}/table.csv?${query}`;
  const curlLine = `curl "${liveUrl}"`;

  function changeSymbol(next: string) {
    const nextRange = doc.donors[next];
    setSymbol(next);
    setStart((d) => clampInto(d, nextRange));
    setEnd((d) => clampInto(d, nextRange));
    setCopied("idle");
  }

  // A cleared or half-typed date input reports "" or garbage; keep the last valid date.
  function changeDate(set: (d: string) => void, value: string) {
    if (!ISO_DATE.test(value)) return;
    set(value);
    setCopied("idle");
  }

  async function send() {
    const id = ++sendId.current;
    setResult({ kind: "pending" });
    let next: Result;
    try {
      const res = await fetch(liveUrl);
      next = { kind: "response", status: res.status, text: await res.text() };
    } catch (err) {
      next = { kind: "error", message: err instanceof Error ? err.message : String(err) };
    }
    if (id === sendId.current) setResult(next);
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(curlLine);
      setCopied("copied");
    } catch {
      setCopied("failed");
    }
  }

  return (
    <section id="try-it" className="py-8">
      <h2 className="text-xl font-semibold">Try it</h2>
      <p className="mt-2 text-sm text-text/75">
        Build a request in the old Yahoo URL shape and send it to the revenant on this page's
        own host. Only the scheme and host differ from the dead URL.
      </p>

      <div className="mt-4 grid gap-4 sm:grid-cols-3">
        <label className="flex min-w-0 flex-col gap-1 text-sm">
          <span className="font-mono text-xs text-text/70">Symbol</span>
          <select
            value={symbol}
            onChange={(e) => changeSymbol(e.target.value)}
            className="rounded border border-text/25 bg-bg px-2 py-1.5 font-mono"
          >
            {symbols.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <label className="flex min-w-0 flex-col gap-1 text-sm">
          <span className="font-mono text-xs text-text/70">Start date</span>
          <input
            type="date"
            value={start}
            min={range?.first_date}
            max={range?.last_date}
            onChange={(e) => changeDate(setStart, e.target.value)}
            className="rounded border border-text/25 bg-bg px-2 py-1.5 font-mono"
          />
        </label>
        <label className="flex min-w-0 flex-col gap-1 text-sm">
          <span className="font-mono text-xs text-text/70">End date</span>
          <input
            type="date"
            value={end}
            min={range?.first_date}
            max={range?.last_date}
            onChange={(e) => changeDate(setEnd, e.target.value)}
            className="rounded border border-text/25 bg-bg px-2 py-1.5 font-mono"
          />
        </label>
      </div>
      {range && (
        <p className="mt-2 font-mono text-xs text-text/70">
          Donor data for {symbol}: {range.first_date} to {range.last_date}
        </p>
      )}

      <dl className="mt-4 space-y-3">
        <UrlLine label="Dead URL (DNS no longer resolves)" url={deadUrl} />
        <UrlLine label="Live URL (this revenant)" url={liveUrl} />
      </dl>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={send}
          disabled={result.kind === "pending"}
          className="rounded bg-ecg px-4 py-1.5 font-semibold text-bg disabled:opacity-60"
        >
          {result.kind === "pending" ? "Sending…" : "Send"}
        </button>
      </div>

      <div className="mt-4 flex min-w-0 items-start gap-2">
        <pre className="min-w-0 flex-1 overflow-x-auto rounded border border-text/15 px-3 py-2 font-mono text-sm">
          {curlLine}
        </pre>
        <button
          type="button"
          onClick={copy}
          className="shrink-0 rounded border border-text/30 px-3 py-1.5 text-sm"
        >
          {copied === "copied" ? "Copied" : copied === "failed" ? "Copy failed" : "Copy"}
        </button>
      </div>

      {result.kind === "response" && (
        <div className="mt-4 min-w-0" aria-live="polite">
          <p className="font-mono text-sm">HTTP {result.status}</p>
          <pre className="mt-2 max-h-96 overflow-auto rounded border border-text/15 px-3 py-2 font-mono text-xs break-all whitespace-pre-wrap sm:text-sm">
            {result.text}
          </pre>
        </div>
      )}
      {result.kind === "error" && (
        <div className="mt-4 min-w-0" aria-live="polite">
          <pre
            role="alert"
            className="max-h-96 overflow-auto rounded border border-text/15 px-3 py-2 font-mono text-sm break-all whitespace-pre-wrap"
          >
            {result.message}
          </pre>
        </div>
      )}
    </section>
  );
}
