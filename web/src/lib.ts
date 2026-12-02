import type { BeatView, Graveyard, PropertyView } from "./types";

const fmt = (n: number): string => String(Math.round(n * 100) / 100);

/** Horizontal distance in px between consecutive Beats on the heart monitor (Req 3.10: at least 10). */
export const BEAT_STEP = 12;
/** Heart monitor SVG height and baseline y, as in the Design_Reference. */
export const ECG_HEIGHT = 150;
export const ECG_BASELINE = 82;
/** Distance of the upward peak from the top edge and of the downward peak from the bottom edge. */
const ECG_TOP = 14;
const ECG_BOTTOM = 12;

/**
 * SVG path data for the heart monitor (Req 3.9, 3.10), in the Design_Reference's ECG shape.
 * `line` is one continuous path along a flat baseline at `baseline`; each Beat, in Beat order,
 * owns a `step`-wide slot holding one narrow sharp spike: upward (a small dip, then a peak
 * `ECG_TOP` px from the top) for status 200, downward (a small blip, then a trough `ECG_BOTTOM`
 * px from the bottom) for any other integer status, none (baseline only) for null. Unlike the
 * mock, the green line is never broken at non-200 Beats; `amber` repeats only the downward
 * spikes with the same coordinates, so it lies exactly on `line`. `width` is
 * `beats.length * step`.
 */
export function ecgPath(
  beats: BeatView[],
  step: number = BEAT_STEP,
  height: number = ECG_HEIGHT,
  baseline: number = ECG_BASELINE,
): { line: string; amber: string; width: number } {
  const width = beats.length * step;
  if (beats.length === 0) return { line: "", amber: "", width };
  const base = fmt(baseline);
  const line: string[] = [`M0 ${base}`];
  const amber: string[] = [];
  beats.forEach((beat, i) => {
    if (beat.status_code === null) return;
    const x = (f: number): string => fmt(i * step + step * f);
    if (beat.status_code === 200) {
      line.push(
        `L${x(0.25)} ${base}L${x(0.375)} ${fmt(baseline + 6)}L${x(0.5)} ${fmt(ECG_TOP)}` +
          `L${x(0.625)} ${fmt(baseline + 12)}L${x(0.75)} ${base}`,
      );
    } else {
      const spike =
        `${x(0.25)} ${base}L${x(5 / 12)} ${fmt(baseline - 8)}` +
        `L${x(6.5 / 12)} ${fmt(height - ECG_BOTTOM)}L${x(8 / 12)} ${base}`;
      line.push(`L${spike}`);
      amber.push(`M${spike}`);
    }
  });
  line.push(`L${fmt(width)} ${base}`);
  return { line: line.join(""), amber: amber.join(""), width };
}

/** Distinct non-200 integer status codes of the Beats, ascending. */
function otherCodes(beats: BeatView[]): number[] {
  const codes = new Set<number>();
  for (const beat of beats) {
    if (beat.status_code !== null && beat.status_code !== 200) codes.add(beat.status_code);
  }
  return [...codes].sort((x, y) => x - y);
}

/** Parse the PL6 replay text "replayed N of T" (Req 3.21); null when it has another form (Req 3.22). */
export function parseReplay(text: string): { n: number; t: number } | null {
  const m = /^replayed (\d+) of (\d+)$/.exec(text);
  return m ? { n: Number(m[1]), t: Number(m[2]) } : null;
}

/** The hero sub-copy (Req 3.20); ", unmodified" only when the Alive_Log library is unmodified. */
export function heroSub(doc: Graveyard): string {
  const unmodified = doc.haunt.alive.library_unmodified === true ? ", unmodified" : "";
  return (
    `Revenant dug up ${doc.exhume.captures} Wayback Machine captures of Yahoo Finance's CSV API, ` +
    `killed in ${doc.tombstone.died.slice(0, 4)}, rebuilt it with Kiro, and proved it with ` +
    `property-based tests. A 2013 client works again${unmodified}.`
  );
}

/** The pulse section lead line (Req 3.23). */
export function pulseLead(beats: BeatView[]): string {
  const codes = otherCodes(beats);
  const head =
    `${beats.length} requests from Hypothesis, judged against an oracle built from the archive. ` +
    `Green spikes are 200s`;
  return codes.length === 0 ? `${head}.` : `${head}; orange ones are the honest ${codes.join(", ")}s.`;
}

/**
 * The heart monitor readout (Req 3.12): "<n> requests · <c200> × 200 · <cother> × <codes> ·
 * <passSummary> pass", where codes are the distinct non-200 integer codes in ascending order,
 * joined by ", ". The "<cother> × <codes> · " part is left out when cother is 0. Null codes
 * count toward n only.
 */
export function beatReadout(beats: BeatView[], passSummary: string): string {
  let ok = 0;
  let other = 0;
  const codes = new Set<number>();
  for (const beat of beats) {
    if (beat.status_code === null) continue;
    if (beat.status_code === 200) {
      ok += 1;
    } else {
      other += 1;
      codes.add(beat.status_code);
    }
  }
  const parts = [`${beats.length} requests`, `${ok} × 200`];
  if (other > 0) {
    const sorted = [...codes].sort((x, y) => x - y).join(", ");
    parts.push(`${other} × ${sorted}`);
  }
  parts.push(`${passSummary} pass`);
  return parts.join(" · ");
}

/**
 * Ids of the properties with status `pass`, in document order, joined with ", ". A run of two
 * or more consecutively numbered ids with the same prefix becomes a range: "PL1–PL6" (Req 3.4).
 */
export function pulseSummary(properties: PropertyView[]): string {
  type Run = { prefix: string | null; last: number; firstId: string; lastId: string };
  const runs: Run[] = [];
  for (const prop of properties) {
    if (prop.status !== "pass") continue;
    const m = /^(.*?)(\d+)$/.exec(prop.id);
    const prefix = m ? m[1] : null;
    const num = m ? Number(m[2]) : NaN;
    const prev = runs[runs.length - 1];
    if (prev && prefix !== null && prev.prefix === prefix && prev.last + 1 === num) {
      prev.last = num;
      prev.lastId = prop.id;
    } else {
      runs.push({ prefix, last: num, firstId: prop.id, lastId: prop.id });
    }
  }
  return runs
    .map((r) => (r.firstId === r.lastId ? r.firstId : `${r.firstId}–${r.lastId}`))
    .join(", ");
}

/**
 * Split a victim-log `call` directly after each comma and directly after each "." that comes
 * before the first "(" (Req 3.16), so "ystockquote.get_historical_prices('AAPL', ...)" breaks
 * after "ystockquote." but never inside an argument. Without a "(" only commas count. Each
 * segment keeps its characters (trailing separator, leading spaces), so `parts.join("") ===
 * call`. The page puts a `<wbr />` between segments, the only places the call text may break.
 */
export function callParts(call: string): string[] {
  const paren = call.indexOf("(");
  const parts: string[] = [];
  let start = 0;
  for (let i = 0; i < call.length; i++) {
    if (call[i] === "," || (call[i] === "." && i < paren)) {
      parts.push(call.slice(start, i + 1));
      start = i + 1;
    }
  }
  if (start < call.length || parts.length === 0) parts.push(call.slice(start));
  return parts;
}

/** Split a `YYYY-MM-DD` string into integers, without `Date` (no timezone shifts). */
function ymd(date: string): [number, number, number] {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date);
  if (!m) throw new Error(`bad date ${JSON.stringify(date)}`);
  return [Number(m[1]), Number(m[2]), Number(m[3])];
}

/**
 * The Try_Query (Req 4.4, 4.8): 0-indexed months, integers without leading zeros, and the
 * symbol percent-encoded (`^` becomes `%5E`). AAPL 2016-01-04..2016-01-08 gives
 * `s=AAPL&a=0&b=4&c=2016&d=0&e=8&f=2016&g=d&ignore=.csv`.
 */
export function buildQuery(symbol: string, start: string, end: string): string {
  const [sy, sm, sd] = ymd(start);
  const [ey, em, ed] = ymd(end);
  return (
    `s=${encodeURIComponent(symbol)}` +
    `&a=${sm - 1}&b=${sd}&c=${sy}` +
    `&d=${em - 1}&e=${ed}&f=${ey}` +
    `&g=d&ignore=.csv`
  );
}

/** Clamp a `YYYY-MM-DD` date into [first, last]; fixed-width ISO dates compare as strings (Req 4.2, 4.3). */
export function clampDate(date: string, first: string, last: string): string {
  if (date < first) return first;
  if (date > last) return last;
  return date;
}
