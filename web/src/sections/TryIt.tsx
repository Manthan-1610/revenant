import { useRef, useState } from "react";
import { buildQuery, clampDate } from "../lib";
import type { DonorRange, Graveyard } from "../types";

// Try it (Req 4): build the old Yahoo query from a symbol and two dates, show the Dead_URL
// and the Live_URL together, and call the Live_URL on this page's own origin (Req 5.5).
// Every response body is rendered as React text inside <pre>, never as HTML (Req 4.5).
// Styled as the Design_Reference's terminal panel; long strings wrap or scroll inside their
// own boxes (Req 5.2). Green: Send, the ALIVE label, a 2xx status line; amber: the DEAD label
// and strike line, a non-2xx status line (Req 5.1).
const DEAD_BASE = "http://ichart.yahoo.com/table.csv?";
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

type Result =
  | { kind: "none" }
  | { kind: "pending" }
  | { kind: "response"; status: number; contentType: string | null; text: string }
  | { kind: "error"; message: string };

const LABEL = "mb-1.5 block font-mono text-[11px] leading-none font-semibold tracking-[.12em] text-faint uppercase";
const FIELD =
  "w-full min-w-0 rounded-lg border border-line-2 bg-night px-3 py-2.5 font-mono text-sm leading-[1.2] font-medium text-text";
const URL_ROW =
  "grid grid-cols-1 items-start gap-0.5 font-mono text-[13px] leading-[1.55] min-[600px]:grid-cols-[88px_1fr] min-[600px]:gap-3";
const URL_KEY = "pt-0.5 font-semibold tracking-[.08em]";

function clampInto(date: string, range: DonorRange | undefined): string {
  return range ? clampDate(date, range.first_date, range.last_date) : date;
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
      next = {
        kind: "response",
        status: res.status,
        contentType: res.headers.get("content-type"),
        text: await res.text(),
      };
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

  const ok = result.kind === "response" && result.status >= 200 && result.status < 300;
  const mediaType = result.kind === "response" ? result.contentType?.split(";")[0].trim() : undefined;

  return (
    <section id="try-it" className="pt-0 pb-12 md:pb-[72px]">
      <div className="mx-auto max-w-[1120px] px-5">
        <p className="m-0 font-mono text-xs leading-none font-semibold tracking-[.22em] text-ghost uppercase">
          Séance
        </p>
        <h2 className="mt-2.5 mb-3 font-display text-[clamp(26px,3.2vw,36px)] leading-[1.15] font-bold tracking-[.04em]">
          Call the resurrected API
        </h2>
        <p className="m-0 max-w-[640px] text-muted">
          The old URL shape, unchanged. Only the scheme and host differ from the dead one.
        </p>

        <div className="mt-8 overflow-hidden rounded-[14px] border border-line-2 bg-night-2 shadow-[0_30px_80px_-30px_rgba(124,58,237,.35)]">
          <div className="flex items-center gap-2 border-b border-line bg-surface px-3.5 py-3">
            <i aria-hidden="true" className="inline-block h-[11px] w-[11px] rounded-full bg-faint/40" />
            <i aria-hidden="true" className="inline-block h-[11px] w-[11px] rounded-full bg-faint/40" />
            <i aria-hidden="true" className="inline-block h-[11px] w-[11px] rounded-full bg-faint/40" />
            <span className="ml-2 font-mono text-xs leading-none font-medium text-faint">GET /table.csv</span>
          </div>

          <div className="p-[18px]">
            <div className="grid grid-cols-2 items-end gap-3 md:grid-cols-[1fr_1fr_1fr_auto]">
              <label className="col-span-2 min-w-0 md:col-span-1">
                <span className={LABEL}>Symbol</span>
                <select value={symbol} onChange={(e) => changeSymbol(e.target.value)} className={FIELD}>
                  {symbols.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </label>
              <label className="min-w-0">
                <span className={LABEL}>Start</span>
                <input
                  type="date"
                  value={start}
                  min={range?.first_date}
                  max={range?.last_date}
                  onChange={(e) => changeDate(setStart, e.target.value)}
                  className={FIELD}
                />
              </label>
              <label className="min-w-0">
                <span className={LABEL}>End</span>
                <input
                  type="date"
                  value={end}
                  min={range?.first_date}
                  max={range?.last_date}
                  onChange={(e) => changeDate(setEnd, e.target.value)}
                  className={FIELD}
                />
              </label>
              <button
                type="button"
                onClick={send}
                disabled={result.kind === "pending"}
                className="col-span-2 inline-flex cursor-pointer items-center justify-center gap-2 rounded-[10px] border border-transparent bg-ecto px-[18px] py-3 text-[15px] leading-none font-semibold text-[#05200f] shadow-[inset_0_0_0_1px_#6ee7a0,0_8px_30px_-8px_var(--color-ecto-glow)] disabled:cursor-wait disabled:opacity-60 md:col-span-1"
              >
                {result.kind === "pending" ? "Sending…" : "Send"}
                {result.kind !== "pending" && <span aria-hidden="true">▶</span>}
              </button>
            </div>
            {range && (
              <p className="mt-2 mb-0 font-mono text-xs text-faint">
                Donor data for {symbol}: {range.first_date} to {range.last_date}
              </p>
            )}

            <dl className="mt-[18px] mb-0 grid gap-2.5">
              <div className={URL_ROW}>
                <dt className={`${URL_KEY} text-pumpkin`}>DEAD</dt>
                <dd className="m-0 min-w-0 break-all text-faint line-through decoration-pumpkin/60">{deadUrl}</dd>
              </div>
              <div className={URL_ROW}>
                <dt className={`${URL_KEY} text-ecto`}>ALIVE</dt>
                <dd className="m-0 min-w-0 break-all text-text">{liveUrl}</dd>
              </div>
            </dl>

            <div className="mt-3.5 flex min-w-0 items-center gap-2.5 font-mono text-[12.5px] leading-[1.4] text-muted">
              <code
                tabIndex={0}
                className="min-w-0 flex-1 overflow-x-auto rounded-lg border border-dashed border-line-2 px-3 py-2.5 whitespace-nowrap"
              >
                {curlLine}
              </code>
              <button
                type="button"
                onClick={copy}
                className="shrink-0 cursor-pointer rounded-[10px] border border-line-2 bg-ghost/[0.06] px-3 py-[9px] font-sans text-[13px] leading-none font-semibold text-text"
              >
                {copied === "copied" ? "Copied" : copied === "failed" ? "Copy failed" : "Copy"}
              </button>
            </div>

            {result.kind === "response" && (
              <div className="mt-4 min-w-0 border-t border-line pt-3.5" aria-live="polite">
                <p
                  className={`m-0 font-mono text-xs leading-none font-semibold tracking-[.08em] ${ok ? "text-ecto" : "text-pumpkin"}`}
                >
                  HTTP {result.status}
                  {mediaType ? ` · ${mediaType}` : ""}
                </p>
                <pre
                  tabIndex={0}
                  className="mt-2.5 mb-0 max-h-[260px] overflow-auto font-mono text-[13px] leading-[1.6] break-all whitespace-pre-wrap text-text"
                >
                  {result.text}
                </pre>
              </div>
            )}
            {result.kind === "error" && (
              <div className="mt-4 min-w-0 border-t border-line pt-3.5" aria-live="polite">
                <pre
                  role="alert"
                  tabIndex={0}
                  className="m-0 max-h-[260px] overflow-auto font-mono text-[13px] leading-[1.6] break-all whitespace-pre-wrap text-text"
                >
                  {result.message}
                </pre>
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
