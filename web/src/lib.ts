import type { BeatView, PropertyView } from "./types";

const fmt = (n: number): string => String(Math.round(n * 100) / 100);

/** Horizontal distance in px between consecutive Beats on the heart monitor (Req 3.10: at least 10). */
export const BEAT_STEP = 12;

/**
 * SVG path data for the heart monitor (Req 3.9, 3.10). `line` is one continuous path along a
 * flat baseline at `height / 2`; each Beat, in Beat order, owns a `step`-wide slot holding a
 * narrow sharp spike in its middle: upward for status 200, downward for any other integer
 * status, none (baseline only) for null. `amber` repeats only the downward spikes, with the
 * same coordinates, so it lies exactly on `line`. `width` is `beats.length * step`.
 */
export function ecgPath(
  beats: BeatView[],
  step: number,
  height: number,
): { line: string; amber: string; width: number } {
  const width = beats.length * step;
  if (beats.length === 0) return { line: "", amber: "", width };
  const mid = fmt(height / 2);
  const amp = height * 0.4;
  const line: string[] = [`M0 ${mid}`];
  const amber: string[] = [];
  beats.forEach((beat, i) => {
    if (beat.status_code === null) return;
    const x0 = i * step;
    const up = beat.status_code === 200;
    const a = fmt(x0 + step * 0.3);
    const p = fmt(x0 + step * 0.5);
    const b = fmt(x0 + step * 0.7);
    const peak = fmt(height / 2 + (up ? -amp : amp));
    line.push(`L${a} ${mid}L${p} ${peak}L${b} ${mid}`);
    if (!up) amber.push(`M${a} ${mid}L${p} ${peak}L${b} ${mid}`);
  });
  line.push(`L${fmt(width)} ${mid}`);
  return { line: line.join(""), amber: amber.join(""), width };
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
 * Split a victim-log `call` directly after each comma (Req 3.16). Each segment keeps its
 * trailing comma, so `parts.join("") === call`. The page puts a `<wbr />` between segments,
 * the only places the call text may break.
 */
export function callParts(call: string): string[] {
  return call.split(/(?<=,)/);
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
